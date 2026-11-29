"""The conversation with participants in direct messages.

Every input (a direct message, a clicked button or a selected option) is turned into an ``Incoming`` and
processed in this order:

1. Answer components are only accepted if they belong to the current state (old buttons are rejected).
2. Menu components run an action (show/change information, write to the Wichtel, call the moderation, ...) if it
   is available in the current state.
3. A message with only an attachment gets a hint that files cannot be stored.
4. Text is the answer to the current free text question or the anonymous message. There are no typed commands
   (the original bot had natural language commands and small talk, which swallowed answers that happened to
   match). In all other states the bot sends the matching buttons again.
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime

from elfy.core.context import Core, DeliveryError, Outbox, OutgoingMessage, UserInfo
from elfy.core.profile import gift_type_label, profile_fields
from elfy.core.questionnaire import (
    QUESTIONS,
    QUESTIONS_BY_STATE,
    Kind,
    Question,
    missing_questions,
    next_question,
)
from elfy.core.replies import ButtonSpec, ButtonStyle, ProfileField, Reply, SelectSpec, answer_id, menu_id
from elfy.db.models import Contact, Event, Information, Participation, utc_now
from elfy.db.repository import Repository
from elfy.domain.enums import GiftType, State
from elfy.domain.event import EventPhase
from elfy.texts import render

log = logging.getLogger(__name__)

YES, NO, KEEP, ALL = "yes", "no", "keep", "all"

_QUESTION_STATES = frozenset(QUESTIONS_BY_STATE)
_TEXT_QUESTION_STATES = frozenset(q.state for q in QUESTIONS if q.kind is Kind.TEXT)
_MESSAGE_STATES = frozenset({State.MESSAGE_TO_GIFT_GIVER, State.MESSAGE_TO_GIFT_TAKER})
# Started, but not completed the registration (the reminder before the deadline goes to them):
UNFINISHED_STATES = frozenset({State.REGISTRATION} | _QUESTION_STATES)
# States in which a click is expected instead of text:
_COMPONENT_STATES = frozenset(
    {State.REGISTRATION, State.CONFIRM_DEREGISTRATION, State.CHANGE_SELECTION}
    | {q.state for q in QUESTIONS if q.kind is not Kind.TEXT}
)


@dataclass(frozen=True)
class Incoming:
    user: UserInfo
    text: str = ""
    """The message content, or the value of the used component."""
    answer_state: State | None = None
    """Set if the input comes from an answer component; the state the component was created for."""
    menu_action: str | None = None
    """Set if the input comes from a menu component; the action key."""
    attachment_only: bool = False
    """A direct message that only consists of an attachment (files cannot be stored)."""
    channel_id: int | None = None


@dataclass
class _Turn:
    """Everything belonging to the processing of one input."""

    repo: Repository
    event: Event
    contact: Contact
    participation: Participation
    outbox: Outbox
    replies: list[Reply] = field(default_factory=list)

    def say(self, *replies: Reply) -> None:
        self.replies.extend(replies)


Handler = Callable[[_Turn], Awaitable[None]]


@dataclass(frozen=True)
class _Action:
    key: str
    """The key in the custom ID of the menu button (``elfy:m:<key>``)."""
    handler: Handler
    available: Callable[[Participation], bool] = lambda _p: True


class DialogService:
    def __init__(self, core: Core, rng: random.Random | None = None):
        self.core = core
        self.texts = core.texts
        self.rng = rng or random.Random()
        self._user_locks: defaultdict[int, asyncio.Lock] = defaultdict(asyncio.Lock)

        registered = lambda p: p.is_registered  # noqa: E731
        self.state_actions: dict[State, list[_Action]] = {
            State.NEW: [_Action("registration", self._start_registration)],
            State.WAITING: [
                _Action("changeInformation", self._start_change),
                _Action("deregistration", self._ask_deregistration),
                _Action("showInformation", self._show_own_profile),
            ],
            State.CHANGE_SELECTION: [_Action("cancel", self._cancel_change)],
            State.ASSIGNMENT: [_Action("showInformation", self._show_own_profile)],
            State.WICHTELING: [
                _Action("writeOwnGiftGiver", self._start_message_to_giver),
                _Action("writeOwnGiftTaker", self._start_message_to_taker),
                _Action("showOwnTakerProfile", self._show_taker_profile),
                _Action("showInformation", self._show_own_profile),
            ],
            State.MESSAGE_TO_GIFT_GIVER: [_Action("cancel", self._cancel_message)],
            State.MESSAGE_TO_GIFT_TAKER: [_Action("cancel", self._cancel_message)],
        }
        for state in _QUESTION_STATES:
            # Changing answers can be cancelled; the first registration cannot (it can simply be paused).
            self.state_actions[state] = [_Action("cancel", self._cancel_change, available=registered)]

        # Available in every state, so somebody stuck (e.g. in the questionnaire) can always get help:
        self.global_actions: list[_Action] = [_Action("callMods", self._call_mods)]

    # ------------------------------------------------------------------ entry points

    async def contact_from_server(self, user: UserInfo, channel_id: int | None = None) -> str:
        """The public registration command (/wichteln). Returns the answer for the server channel."""
        async with self._user_locks[user.id]:
            async with self.core.write_lock, self.core.database.transaction() as repo:
                await repo.log_message(user.id, user.username, "/wichteln", channel_id)
                if not self.core.has_event:
                    return render(self.texts.noEvent, contact=Core.contact_values(user))
                contact = await repo.upsert_contact(user.id, user.username, user.display_name)
                direct_reply, response = await self._first_contact(repo, contact)

            if direct_reply is None:
                return response

            try:
                await self.core.gateway.send_direct(user.id, direct_reply)
            except DeliveryError:
                return render(self.texts.contactingFailedResponse, contact=Core.contact_values(user))
            return response

    async def handle(self, incoming: Incoming) -> None:
        """Process a direct message or a component interaction."""
        user = incoming.user
        async with self._user_locks[user.id]:
            outbox = Outbox()
            replies: list[Reply]

            async with self.core.write_lock, self.core.database.transaction() as repo:
                if incoming.attachment_only:
                    logged = "[attachment]"
                elif incoming.answer_state is None and incoming.menu_action is None:
                    logged = incoming.text
                else:
                    logged = f"[{incoming.menu_action or incoming.answer_state}] {incoming.text}"
                await repo.log_message(user.id, user.username, logged, incoming.channel_id)

                contact = await repo.upsert_contact(user.id, user.username, user.display_name)
                participation = None
                if self.core.has_event:
                    participation = await repo.get_participation(self.core.current_event_id, user.id)

                if not self.core.has_event:
                    replies = [Reply(render(self.texts.noEvent, contact=Core.contact_values(contact)))]
                elif participation is None:
                    direct_reply, response = await self._first_contact(repo, contact)
                    replies = [direct_reply] if direct_reply is not None else [Reply(response)]
                else:
                    event = await repo.session.get(Event, self.core.current_event_id)
                    assert event is not None
                    turn = _Turn(repo, event, contact, participation, outbox)
                    await self._dispatch(turn, incoming)
                    replies = turn.replies

            # The user's own replies first, then everything else (relays, moderation notifications):
            outbox.messages = [OutgoingMessage(reply, user.id) for reply in replies] + outbox.messages
            await outbox.flush(self.core.gateway)

    # ------------------------------------------------------------------ dispatching

    async def _dispatch(self, turn: _Turn, incoming: Incoming) -> None:
        participation = turn.participation

        if incoming.answer_state is not None:
            if incoming.answer_state != participation.state:
                turn.say(self._text("componentOutdated", turn))
                return
            if self._registration_closed_for(turn):
                turn.say(self._text("contactingTooLate", turn))
                return
            await self._answer(turn, incoming.text, from_component=True)
            return

        if incoming.menu_action is not None:
            action = self._find_action(participation, incoming.menu_action)
            if action is None:
                turn.say(self._text("componentOutdated", turn))
            else:
                await action.handler(turn)
            return

        if incoming.attachment_only:
            turn.say(self._text("fileReceived", turn))
            return

        text = incoming.text
        if len(text) > self.core.config.max_message_length:
            turn.say(self._too_long(turn, text, self.core.config.max_message_length))
            return

        if self._registration_closed_for(turn):
            turn.say(self._text("contactingTooLate", turn))
            return

        if participation.state in _TEXT_QUESTION_STATES or participation.state in _MESSAGE_STATES:
            await self._answer(turn, text, from_component=False)
        elif participation.state in _COMPONENT_STATES:
            turn.say(self._text("sentComponentText", turn))
            await self._repeat_prompt(turn)
        else:
            # No question open: show what can be done (the buttons of older messages may be far up).
            turn.say(Reply(self._render("useButtons", turn), buttons=self._menu_buttons(participation)))

    def _find_action(self, participation: Participation, key: str) -> _Action | None:
        for action in [*self.state_actions.get(participation.state, []), *self.global_actions]:
            if action.key == key and action.available(participation):
                return action
        return None

    def _registration_closed_for(self, turn: _Turn) -> bool:
        return turn.event.registration_closed_at is not None and not turn.participation.is_registered

    # ------------------------------------------------------------------ first contact & registration

    async def _first_contact(self, repo: Repository, contact: Contact) -> tuple[Reply | None, str]:
        """Returns the direct message to send (if any) and the short response for where the contact came from."""
        values = Core.contact_values(contact)
        phase = self.core.event.phase
        event = await repo.session.get(Event, self.core.current_event_id)
        assert event is not None

        if phase is EventPhase.WAITING:
            return None, render(self.texts.contactingTooEarly, contact=values, **self._fake_registration_date())

        participation = await repo.get_participation(event.id, contact.id)

        if phase is not EventPhase.REGISTRATION or event.registration_closed_at is not None:
            if participation is None or not participation.is_registered:
                return None, render(self.texts.contactingTooLate, contact=values)

        event_values = {"currentEventName": event.name}

        if participation is None:
            participation = await repo.create_participation(event.id, contact.id, State.NEW)

        if participation.state is State.NEW:
            text = render(self.texts.contactingRegistration, contact=values, **event_values)
            direct = Reply(text, buttons=self._menu_buttons(participation))
        elif participation.is_registered:
            text = render(self.texts.contactingAlreadyRegistered, contact=values, **event_values)
            direct = Reply(text, buttons=self._menu_buttons(participation))
        else:
            direct = Reply(render(self.texts.contactingWhileRegistration, contact=values))

        return direct, render(self.texts.contactingResponse, contact=values)

    def _fake_registration_date(self) -> dict[str, str]:
        """The original bot answers "too early" with a random date around the real one. Easter egg, kept as is."""
        now = time.time()
        until_registration = self.core.event.registration - now
        # Twice as long after the registration as until it, so the random dates "circle" around the real one:
        fake = now + self.rng.random() * until_registration * 3
        return self._date_values(self.core.config.to_datetime(int(fake)))

    @staticmethod
    def _date_values(moment: datetime) -> dict[str, str]:
        return {
            "year": str(moment.year),
            "month": str(moment.month),
            "day": str(moment.day),
            "hour": str(moment.hour),
            "minute": f"{moment.minute:02d}",
        }

    async def _start_registration(self, turn: _Turn) -> None:
        if self._registration_closed_for(turn) or self.core.event.phase is not EventPhase.REGISTRATION:
            turn.say(self._text("contactingTooLate", turn))
            return

        turn.participation.state = State.REGISTRATION
        turn.say(Reply(self._render("registration", turn), buttons=self._yes_no(State.REGISTRATION)))

    # ------------------------------------------------------------------ answers

    async def _answer(self, turn: _Turn, value: str, from_component: bool) -> None:
        state = turn.participation.state

        if state is State.REGISTRATION:
            if value == YES:
                await turn.repo.get_or_create_information(turn.contact.id)
                turn.participation.single_edit = False
                await self._advance(turn, after=None)
            elif value == NO:
                turn.participation.state = State.NEW
                turn.say(Reply(self._render("registrationCancelled", turn), buttons=self._menu_buttons(turn.participation)))
            return

        if state is State.CONFIRM_DEREGISTRATION:
            if value == YES:
                turn.participation.state = State.NEW
                turn.participation.registered_at = None
                turn.participation.single_edit = False
                turn.say(Reply(self._render("deregistration", turn), buttons=self._menu_buttons(turn.participation)))
            elif value == NO:
                turn.participation.state = State.WAITING
                turn.say(Reply(self._render("deregistrationCancelled", turn), buttons=self._menu_buttons(turn.participation)))
            return

        if state is State.CHANGE_SELECTION:
            await self._select_change(turn, value)
            return

        if state in _MESSAGE_STATES:
            await self._relay_message(turn, value)
            return

        question = QUESTIONS_BY_STATE.get(state)
        if question is None:
            turn.say(self._text("notUnderstood", turn))
            return

        info = await turn.repo.get_or_create_information(turn.contact.id)

        if from_component and value == KEEP:
            if getattr(info, question.field) is None:
                turn.say(self._text("componentOutdated", turn))
                return
        elif not await self._store_answer(turn, question, info, value, from_component):
            return

        await self._advance(turn, after=question.state)

    async def _store_answer(self, turn: _Turn, question: Question, info: Information, value: str, from_component: bool) -> bool:
        """Validate and store an answer. Returns False (after replying) if it is invalid."""
        match question.kind:
            case Kind.GIFT_TYPE:
                try:
                    setattr(info, question.field, GiftType(value))
                except ValueError:
                    turn.say(self._text("notUnderstood", turn))
                    return False

            case Kind.BOOL:
                if value not in (YES, NO):
                    turn.say(self._text("notUnderstood", turn))
                    return False
                setattr(info, question.field, value == YES)

            case Kind.COUNTRY:
                country = self.core.config.normalise_country(value)
                if country is None:
                    turn.say(self._text("notUnderstood", turn))
                    return False
                info.country = country

            case Kind.TEXT:
                if from_component:
                    turn.say(self._text("componentOutdated", turn))
                    return False

                text = value.strip()
                limit = self.core.config.max_short_message_length if question.short else self.core.config.max_message_length
                if len(text) > limit:
                    turn.say(self._too_long(turn, text, limit))
                    return False

                is_none_marker = text == self.texts.noneValue
                if question.validate is not None and not is_none_marker and not question.validate(text):
                    assert question.invalid_text_key is not None
                    turn.say(self._text(question.invalid_text_key, turn))
                    return False

                setattr(info, question.field, "" if is_none_marker else text)

        return True

    async def _advance(self, turn: _Turn, after: State | None) -> None:
        """Ask the next question or complete the questionnaire."""
        info = await turn.repo.get_or_create_information(turn.contact.id)
        question = next_question(info, after, only_missing=turn.participation.single_edit)

        if question is None:
            await self._complete(turn, info)
        else:
            turn.participation.state = question.state
            turn.say(*self._ask(turn, question, info))

    async def _complete(self, turn: _Turn, info: Information) -> None:
        participation = turn.participation
        event_values = {"currentEventName": turn.event.name}

        if participation.is_registered:
            text = render(self.texts.changedInformation, contact=self._values(turn), **event_values)
        elif turn.event.registration_closed_at is not None:
            participation.state = State.NEW
            turn.say(self._text("contactingTooLate", turn))
            return
        else:
            participation.registered_at = utc_now()
            text = render(self.texts.becameMember, contact=self._values(turn), **event_values)

        participation.state = State.WAITING
        participation.single_edit = False

        turn.say(Reply(text))
        turn.say(self._own_profile(turn, info, with_menu=True))

    # ------------------------------------------------------------------ prompts

    def _ask(self, turn: _Turn, question: Question, info: Information) -> list[Reply]:
        current = getattr(info, question.field)
        text = self._render(question.text_key, turn)
        extra_buttons: list[ButtonSpec] = []

        if current is not None:
            label = self.texts.buttonKeep
            if question.kind is not Kind.TEXT:
                label = f"{label} ({self._display_value(question, current)})"
            extra_buttons.append(ButtonSpec(label, answer_id(question.state, KEEP), ButtonStyle.SECONDARY))

        if turn.participation.is_registered:
            extra_buttons.append(ButtonSpec(self.texts.buttonCancel, menu_id("cancel"), ButtonStyle.SECONDARY))
        extra_buttons.append(self._call_mods_button())

        match question.kind:
            case Kind.GIFT_TYPE:
                buttons = [
                    ButtonSpec(self.texts.giftTypeAnalogue, answer_id(question.state, GiftType.ANALOGUE)),
                    ButtonSpec(self.texts.giftTypeDigital, answer_id(question.state, GiftType.DIGITAL)),
                    ButtonSpec(self.texts.giftTypeAll, answer_id(question.state, GiftType.ALL), ButtonStyle.SUCCESS),
                ]
                return [Reply(text, buttons=buttons + extra_buttons)]

            case Kind.BOOL:
                return [Reply(text, buttons=self._yes_no(question.state) + extra_buttons)]

            case Kind.COUNTRY:
                select = SelectSpec(
                    placeholder=self.texts.countrySelectPlaceholder,
                    custom_id=answer_id(question.state),
                    options=tuple((country, country) for country in self.core.config.allowed_countries),
                )
                return [Reply(text, select=select, buttons=extra_buttons)]

            case Kind.TEXT:
                if current:
                    old = render(self.texts.oldInformation, contact=self._values(turn), informationValue=current)
                    return [Reply(text), Reply(old, buttons=extra_buttons)]
                return [Reply(text, buttons=extra_buttons)]

        raise AssertionError(question.kind)

    def _display_value(self, question: Question, value: object) -> str:
        if question.kind is Kind.GIFT_TYPE:
            return gift_type_label(self.core.texts, value)  # type: ignore[arg-type]
        if question.kind is Kind.BOOL:
            return self.core.texts.bool_value(value)  # type: ignore[arg-type]
        return str(value)

    async def _repeat_prompt(self, turn: _Turn) -> None:
        """Send the prompt of the current state again (with fresh components)."""
        state = turn.participation.state
        if state is State.REGISTRATION:
            turn.say(Reply(self._render("registration", turn), buttons=self._yes_no(state)))
        elif state is State.CONFIRM_DEREGISTRATION:
            turn.say(Reply(self._render("confirmDeregistration", turn), buttons=self._yes_no(state)))
        elif state is State.CHANGE_SELECTION:
            turn.say(await self._change_prompt(turn))
        elif state in QUESTIONS_BY_STATE:
            info = await turn.repo.get_or_create_information(turn.contact.id)
            turn.say(*self._ask(turn, QUESTIONS_BY_STATE[state], info))

    def _yes_no(self, state: State) -> list[ButtonSpec]:
        return [
            ButtonSpec(self.texts.yes, answer_id(state, YES), ButtonStyle.SUCCESS),
            ButtonSpec(self.texts.no, answer_id(state, NO), ButtonStyle.DANGER),
        ]

    def _menu_buttons(self, participation: Participation, without: str | None = None) -> list[ButtonSpec]:
        """The menu for the participant's state. ``without``: an action not to offer (the one just shown)."""
        return [button for button in self._state_menu(participation) if button.custom_id != menu_id(without or "")]

    def _state_menu(self, participation: Participation) -> list[ButtonSpec]:
        texts = self.texts
        call_mods = self._call_mods_button()
        match participation.state:
            case State.NEW:
                return [ButtonSpec(texts.buttonRegister, menu_id("registration"), ButtonStyle.SUCCESS), call_mods]
            case State.WAITING:
                return [
                    ButtonSpec(texts.buttonShow, menu_id("showInformation")),
                    ButtonSpec(texts.buttonChange, menu_id("changeInformation")),
                    ButtonSpec(texts.buttonDeregister, menu_id("deregistration"), ButtonStyle.DANGER),
                    call_mods,
                ]
            case State.ASSIGNMENT:
                return [ButtonSpec(texts.buttonShow, menu_id("showInformation")), call_mods]
            case State.WICHTELING:
                return self.wichtel_menu()
            case _:
                return []

    def wichtel_menu(self, *, with_taker_profile: bool = True) -> list[ButtonSpec]:
        """``with_taker_profile=False`` for messages that already contain the profile of the Wichtelkind."""
        texts = self.texts
        taker_profile = [ButtonSpec(texts.buttonShowTakerProfile, menu_id("showOwnTakerProfile"))] if with_taker_profile else []
        return [
            *taker_profile,
            ButtonSpec(texts.buttonWriteGiftGiver, menu_id("writeOwnGiftGiver")),
            ButtonSpec(texts.buttonWriteGiftTaker, menu_id("writeOwnGiftTaker")),
            self._call_mods_button(),
        ]

    def _call_mods_button(self) -> ButtonSpec:
        return ButtonSpec(self.texts.buttonCallMods, menu_id("callMods"), ButtonStyle.SECONDARY)

    # ------------------------------------------------------------------ registered participants

    async def _show_own_profile(self, turn: _Turn) -> None:
        info = await turn.repo.get_or_create_information(turn.contact.id)
        turn.say(self._own_profile(turn, info, with_menu=True))

    def _own_profile(self, turn: _Turn, info: Information, with_menu: bool) -> Reply:
        return Reply(
            self._render("registrationProfileOverview", turn),
            fields=profile_fields(self.core.texts, turn.contact, info, full=True),
            buttons=self._menu_buttons(turn.participation, without="showInformation") if with_menu else [],
        )

    async def _start_change(self, turn: _Turn) -> None:
        turn.participation.state = State.CHANGE_SELECTION
        turn.say(await self._change_prompt(turn))

    async def _change_prompt(self, turn: _Turn) -> Reply:
        info = await turn.repo.get_or_create_information(turn.contact.id)
        options = [(self.texts[q.label_key], q.state.value) for q in QUESTIONS if q.needed(info)]
        options.append((self.texts.changeAll, ALL))
        select = SelectSpec(self.texts.changeSelectPlaceholder, answer_id(State.CHANGE_SELECTION), tuple(options))
        cancel = ButtonSpec(self.texts.buttonCancel, menu_id("cancel"), ButtonStyle.SECONDARY)
        return Reply(self._render("changeWhat", turn), select=select, buttons=[cancel])

    async def _select_change(self, turn: _Turn, value: str) -> None:
        info = await turn.repo.get_or_create_information(turn.contact.id)

        if value == ALL:
            turn.participation.single_edit = False
            await self._advance(turn, after=None)
            return

        try:
            question = QUESTIONS_BY_STATE[State(value)]
        except (ValueError, KeyError):
            turn.say(self._text("notUnderstood", turn))
            return

        if not question.needed(info):
            turn.say(self._text("componentOutdated", turn))
            return

        turn.participation.single_edit = True
        turn.participation.state = question.state
        turn.say(*self._ask(turn, question, info))

    async def _cancel_change(self, turn: _Turn) -> None:
        """Cancel changing answers. Answers that became necessary in the meantime must still be given."""
        info = await turn.repo.get_or_create_information(turn.contact.id)
        missing = missing_questions(info)

        if missing:
            turn.participation.single_edit = True
            turn.participation.state = missing[0].state
            turn.say(*self._ask(turn, missing[0], info))
            return

        turn.participation.state = State.WAITING
        turn.participation.single_edit = False
        turn.say(Reply(self._render("cancelled", turn), buttons=self._menu_buttons(turn.participation)))

    async def _ask_deregistration(self, turn: _Turn) -> None:
        turn.participation.state = State.CONFIRM_DEREGISTRATION
        turn.say(Reply(self._render("confirmDeregistration", turn), buttons=self._yes_no(State.CONFIRM_DEREGISTRATION)))

    # ------------------------------------------------------------------ Wichtels

    async def _show_taker_profile(self, turn: _Turn) -> None:
        relationship = await turn.repo.get_relationship_as_giver(turn.event.id, turn.contact.id)
        if relationship is None:
            turn.say(self._text("notUnderstood", turn))
            return

        taker = await turn.repo.get_contact(relationship.taker_id)
        info = await turn.repo.get_information(relationship.taker_id)
        assert taker is not None and info is not None

        turn.say(
            Reply(
                render(self.texts.ownTakerProfile, contact=Core.contact_values(taker)),
                fields=profile_fields(self.core.texts, taker, info, full=False),
                buttons=self.wichtel_menu(with_taker_profile=False),
            )
        )

    async def _start_message_to_giver(self, turn: _Turn) -> None:
        await self._start_message(turn, State.MESSAGE_TO_GIFT_GIVER, "writeOwnGiftGiver")

    async def _start_message_to_taker(self, turn: _Turn) -> None:
        await self._start_message(turn, State.MESSAGE_TO_GIFT_TAKER, "writeOwnGiftTaker")

    async def _start_message(self, turn: _Turn, state: State, text_key: str) -> None:
        turn.participation.state = state
        cancel = ButtonSpec(self.texts.buttonCancel, menu_id("cancel"), ButtonStyle.SECONDARY)
        turn.say(Reply(self._render(text_key, turn), buttons=[cancel]))

    async def _cancel_message(self, turn: _Turn) -> None:
        turn.participation.state = State.WICHTELING
        turn.say(Reply(self._render("cancelled", turn), buttons=self.wichtel_menu()))

    async def _relay_message(self, turn: _Turn, content: str) -> None:
        event_id, me = turn.event.id, turn.contact.id

        if turn.participation.state is State.MESSAGE_TO_GIFT_GIVER:
            relationship = await turn.repo.get_relationship_as_taker(event_id, me)
            recipient = relationship.giver_id if relationship else None
            headline = self.texts.messageFromGiftTakerHeadline
        else:
            relationship = await turn.repo.get_relationship_as_giver(event_id, me)
            recipient = relationship.taker_id if relationship else None
            headline = self.texts.messageFromGiftGiverHeadline

        turn.participation.state = State.WICHTELING

        if recipient is None:
            turn.say(self._text("notUnderstood", turn))
            return

        # With the menu, so the recipient can answer right away:
        relayed = Reply(
            self.texts.messageFromGiftGiverOrTaker,
            fields=[ProfileField(headline, content, compact=False)],
            buttons=self.wichtel_menu(),
        )
        turn.outbox.messages.append(
            OutgoingMessage(relayed, recipient, on_failure=self._text("relayFailed", turn), failure_recipient=me)
        )
        turn.say(Reply(self._render("messageToGiftGiverOrTakerSent", turn), buttons=self.wichtel_menu()))

    # ------------------------------------------------------------------ moderation

    async def _call_mods(self, turn: _Turn) -> None:
        notice = render(
            self.texts.moderationNeedHelp,
            contact=self._values(turn),
            moderationRoleId=self.core.config.moderation_role_id,
        )
        turn.outbox.messages.append(
            OutgoingMessage(
                Reply(notice, mention_roles=True),
                on_failure=self._text("modsCallFailed", turn),
                failure_recipient=turn.contact.id,
            )
        )
        turn.say(self._text("modsCalled", turn))

    # ------------------------------------------------------------------ reminders

    async def continue_prompt(
        self, repo: Repository, event: Event, participation: Participation, template: str, **values: object
    ) -> list[Reply]:
        """``template`` followed by the prompt of the participant's current state, so they can continue right there."""
        turn = _Turn(repo, event, participation.contact, participation, Outbox())
        turn.say(Reply(render(template, contact=self._values(turn), currentEventName=event.name, **values)))
        await self._repeat_prompt(turn)
        return turn.replies

    # ------------------------------------------------------------------ helpers

    def _values(self, turn: _Turn) -> dict[str, str]:
        return Core.contact_values(turn.contact)

    def _render(self, text_key: str, turn: _Turn, **extra: object) -> str:
        return render(self.texts[text_key], contact=self._values(turn), **self._config_values(), **extra)

    def _config_values(self) -> dict[str, str]:
        """Values from the config that every dialog text may use, so the texts need no server specific numbers."""
        config = self.core.config
        return {
            "allowedCountries": ", ".join(config.allowed_countries),
            "maxUserExclusions": str(config.max_user_exclusions),
            "maxMessageLength": str(config.max_message_length),
        }

    def _text(self, text_key: str, turn: _Turn) -> Reply:
        return Reply(self._render(text_key, turn))

    def _too_long(self, turn: _Turn, text: str, limit: int) -> Reply:
        return Reply(self._render("messageTooLong", turn, messageLength=len(text), maxLength=limit))
