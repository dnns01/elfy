"""Moderation actions (slash commands in the moderation channel)."""

from __future__ import annotations

import asyncio
import logging
import random
import re

from elfy.core.context import Core, DeliveryError
from elfy.core.dialog import UNFINISHED_STATES, DialogService
from elfy.core.profile import profile_fields
from elfy.core.questionnaire import is_valid_steam_friendship_code, missing_questions
from elfy.core.replies import Reply
from elfy.db.models import Event, Information, Participation, utc_now
from elfy.domain.assignment import AssignmentError, Participant, assign
from elfy.domain.enums import ExclusionReason, State
from elfy.domain.event import EventPhase
from elfy.domain.verification import Verification, verify
from elfy.texts import render

log = logging.getLogger(__name__)

# Registered participants in these states are moved into the assignment when the registration is closed:
_OPEN_STATES = {State.WAITING, State.CHANGE_SELECTION, State.CONFIRM_DEREGISTRATION} | {
    state for state in State if state.value.startswith("information")
}


# Upper bound of words looked at, so a long free text cannot cause hundreds of lookups:
_MAX_EXCLUSION_CANDIDATES = 30


def parse_user_exclusions(text: str | None) -> list[str]:
    """Extract possible Discord user names from the free text answer (each word is a candidate)."""
    if not text:
        return []
    names: list[str] = []
    for token in re.split(r"[\s,;]+", text):
        name = token.strip().lstrip("@").removesuffix("#0").casefold()
        if name and name != "-" and name not in names:
            names.append(name)
        if len(names) >= _MAX_EXCLUSION_CANDIDATES:
            break
    return names


class ModerationService:
    def __init__(self, core: Core, dialog: DialogService, rng: random.Random | None = None):
        self.core = core
        self.dialog = dialog
        self.texts = core.texts
        self.rng = rng

    def _event_values(self, event: Event) -> dict[str, str]:
        return {"currentEventName": event.name}

    # ------------------------------------------------------------------ status

    async def status(self) -> Reply:
        config = self.core.config
        event_config = self.core.event
        phase = event_config.phase
        phase_names = {
            EventPhase.WAITING: self.texts.wichtelEventPhaseWaiting,
            EventPhase.REGISTRATION: self.texts.wichtelEventPhaseRegistration,
            EventPhase.WICHTELN: self.texts.wichtelEventPhaseWichteln,
            EventPhase.ENDED: self.texts.wichtelEventPhaseEnded,
        }
        next_phase = {
            EventPhase.WAITING: (EventPhase.REGISTRATION, event_config.registration),
            EventPhase.REGISTRATION: (EventPhase.WICHTELN, event_config.assignment),
        }.get(phase)

        if next_phase is None:
            phase_string = render(self.texts.moderationStatusEventPhase, currentEventPhase=phase_names[phase])
        else:
            phase_string = render(
                self.texts.moderationStatusEventPhaseWithNextPhase,
                currentEventPhase=phase_names[phase],
                nextEventPhase=phase_names[next_phase[0]],
                **DialogService._date_values(config.to_datetime(next_phase[1])),
            )

        async with self.core.database.transaction() as repo:
            event_id = self.core.current_event_id
            contact_count = await repo.count_participations(event_id)
            registered_count = await repo.count_participations(event_id, registered=True)
            stats = await repo.gift_type_statistics(event_id)

        return Reply(
            render(
                self.texts.moderationStatus,
                currentEventName=event_config.name,
                eventPhaseString=phase_string,
                contactCount=contact_count,
                waitingMemberCount=registered_count,
                analogueGiverCount=stats.analogue_giver,
                digitalGiverCount=stats.digital_giver,
                allGiverCount=stats.all_giver,
                analogueTakerCount=stats.analogue_taker,
                digitalTakerCount=stats.digital_taker,
                allTakerCount=stats.all_taker,
            )
        )

    # ------------------------------------------------------------------ close the registration

    async def end_registration(self) -> list[Reply]:
        """Close the registration, move all registered participants into the assignment and resolve the
        user exclusions they wished for. Can be run again (e.g. after fixing exclusions)."""

        async with self.core.write_lock, self.core.database.transaction() as repo:
            event = await repo.session.get(Event, self.core.current_event_id)
            assert event is not None
            first_close = event.registration_closed_at is None
            if first_close:
                event.registration_closed_at = utc_now()
                self.core.set_event(event)
            # Whoever has not completed the registration by now is out; they are told once, when it is closed:
            unfinished = (
                await repo.get_participations(event.id, registered=False, states=UNFINISHED_STATES) if first_close else []
            )

            participations = await repo.get_participations(event.id, registered=True)
            await repo.set_states([p for p in participations if p.state in _OPEN_STATES], State.ASSIGNMENT)

            informations = await repo.get_informations(p.contact_id for p in participations)
            incomplete = [
                f"{p.contact.display_name} ({p.contact.username})"
                for p in participations
                if informations.get(p.contact_id) is None or missing_questions(informations[p.contact_id])
            ]
            pairs, unresolved = await self._resolve_wish_exclusions(repo, participations, informations)

            await repo.replace_wish_exclusions(event.id, pairs)

        replies = [
            Reply(
                render(
                    self.texts.moderationRegistrationEnded,
                    waitingMemberCount=len(participations),
                    exclusionCount=len(set(pairs)),
                )
            )
        ]
        if unresolved:
            replies.append(Reply(render(self.texts.moderationUnresolvedExclusions, unresolved="\n".join(unresolved))))
        if incomplete:
            replies.append(Reply(render(self.texts.moderationIncompleteMembers, names=", ".join(incomplete))))

        if unfinished:
            contacts = {p.contact_id: p.contact for p in unfinished}
            messages = [
                (
                    contact.id,
                    Reply(
                        render(
                            self.texts.registrationClosedUnfinished,
                            contact=Core.contact_values(contact),
                            currentEventName=event.name,
                        )
                    ),
                )
                for contact in contacts.values()
            ]
            delivered, failed = await self._send_all(messages, contacts)
            replies.extend(
                self.distribution_replies(render(self.texts.moderationUnfinishedNotified, unfinishedCount=len(delivered)), failed)
            )
        return replies

    # ------------------------------------------------------------------ assignment

    async def _resolve_wish_exclusions(
        self, repo, participations: list[Participation], informations: dict[int, Information]
    ) -> tuple[list[tuple[int, int]], list[str]]:
        """The (giver, excluded taker) pairs from the user exclusion answers, and the names that are unknown."""
        pairs: list[tuple[int, int]] = []
        unresolved: list[str] = []
        for participation in participations:
            contact = participation.contact
            info = informations.get(contact.id)
            if info is None:
                continue
            # Only names that belong to a known user count towards the limit, so filler words like in
            # "bitte nicht max123" do not push the actual name out.
            resolved = 0
            for name in parse_user_exclusions(info.user_exclusion):
                if resolved >= self.core.config.max_user_exclusions:
                    break
                excluded = await repo.find_contact_by_username(name)
                if excluded is None and name.rstrip(".,!?:") != name:
                    # Punctuation of the sentence ("… und otto."), unless the user name really ends like that:
                    excluded = await repo.find_contact_by_username(name.rstrip(".,!?:"))
                if excluded is None:
                    unresolved.append(f"{contact.display_name} ({contact.username}): {name}")
                elif excluded.id != contact.id:
                    pairs.append((contact.id, excluded.id))
                    resolved += 1
        return pairs, unresolved

    async def _assignment_input(self, repo, participations: list[Participation]) -> tuple[list[Participant], list[str]]:
        """The participants for the solver, and the names of those who lack the needed answers."""
        informations = await repo.get_informations(p.contact_id for p in participations)
        participants: list[Participant] = []
        unusable: list[str] = []
        for participation in participations:
            contact = participation.contact
            info = informations.get(contact.id)
            if info is None or info.gift_type_as_giver is None or info.gift_type_as_taker is None:
                unusable.append(contact.display_name)
                continue
            participants.append(
                Participant(
                    id=contact.id,
                    name=contact.display_name,
                    gift_type_as_giver=info.gift_type_as_giver,
                    gift_type_as_taker=info.gift_type_as_taker,
                    country=info.country,
                    international_allowed=bool(info.international_allowed),
                )
            )
        return participants, unusable

    def _statistics(self, verification: Verification) -> str:
        return render(
            self.texts.assignmentStatistics,
            pairCount=verification.participants,
            exactGiftTypeCount=verification.exact_gift_type,
            sameCountryCount=verification.same_country,
            internationalCount=verification.international,
            digitalOnlyCount=verification.digital_only,
            pastPairCount=verification.past_pairs,
        )

    async def run_assignment(self) -> Reply:
        async with self.core.write_lock, self.core.database.transaction() as repo:
            event = await repo.session.get(Event, self.core.current_event_id)
            assert event is not None

            if await repo.has_relationships(event.id):
                return Reply(render(self.texts.assignmentAlreadyDone, **self._event_values(event)))

            participations = await repo.get_participations(event.id, registered=True, states=[State.ASSIGNMENT])
            participants, unusable = await self._assignment_input(repo, participations)
            if unusable:
                reason = render(self.texts.assignmentNoCandidates, names=", ".join(unusable))
                return Reply(render(self.texts.assignmentError, reason=reason))

            exclusions = {(e.giver_id, e.taker_id) for e in await repo.get_exclusions(event.id)}
            past_pairs = set(await repo.get_past_pairs(event.id))

            try:
                result = await asyncio.to_thread(assign, participants, exclusions, past_pairs, rng=self.rng)
            except AssignmentError as error:
                return Reply(render(self.texts.assignmentError, reason=self._assignment_error_reason(error)))

            # Checked independently of the solver before anything is stored:
            verification = verify(participants, result.pairs, exclusions, past_pairs)
            if not verification.valid:
                log.error("The assignment violates rules and was not stored: %s", verification.violations)
                return Reply(render(self.texts.assignmentVerificationFailed, violations="\n".join(verification.violations)))

            await repo.add_relationships(event.id, result.pairs.items())

        return Reply(
            render(
                self.texts.assignmentSuccessful,
                wichtelCount=len(result.pairs),
                score=result.score,
                statistics=self._statistics(verification),
            )
        )

    async def simulate_assignment(self) -> Reply:
        """A trial run with the current registrations: nothing is stored and the pairs are not shown."""
        async with self.core.database.transaction() as repo:
            event = await repo.session.get(Event, self.core.current_event_id)
            assert event is not None

            if await repo.has_relationships(event.id):
                return Reply(render(self.texts.assignmentAlreadyDone, **self._event_values(event)))

            exclusions = await repo.get_exclusions(event.id)
            if event.registration_closed_at is not None:
                # Exactly the input of the real assignment:
                participations = await repo.get_participations(event.id, registered=True, states=[State.ASSIGNMENT])
                excluded = {(e.giver_id, e.taker_id) for e in exclusions}
                note = ""
            else:
                # Still open: everybody registered so far, with the wish exclusions resolved like at the closing.
                participations = await repo.get_participations(event.id, registered=True)
                informations = await repo.get_informations(p.contact_id for p in participations)
                wishes, unresolved = await self._resolve_wish_exclusions(repo, participations, informations)
                excluded = {(e.giver_id, e.taker_id) for e in exclusions if e.reason is not ExclusionReason.WISH}
                excluded |= set(wishes)
                note = render(self.texts.simulationRegistrationOpen, unresolvedCount=len(unresolved))

            participants, unusable = await self._assignment_input(repo, participations)
            past_pairs = set(await repo.get_past_pairs(event.id))

        if unusable:
            reason = render(self.texts.assignmentNoCandidates, names=", ".join(unusable))
            return Reply(render(self.texts.simulationFailed, reason=reason, note=note))
        try:
            result = await asyncio.to_thread(assign, participants, excluded, past_pairs, rng=self.rng)
        except AssignmentError as error:
            return Reply(render(self.texts.simulationFailed, reason=self._assignment_error_reason(error), note=note))

        verification = verify(participants, result.pairs, excluded, past_pairs)
        if not verification.valid:
            log.error("The trial assignment violates rules: %s", verification.violations)
            return Reply(render(self.texts.assignmentVerificationFailed, violations="\n".join(verification.violations)))

        return Reply(
            render(
                self.texts.simulationSuccessful,
                wichtelCount=len(result.pairs),
                score=result.score,
                statistics=self._statistics(verification),
                note=note,
            )
        )

    def _assignment_error_reason(self, error: AssignmentError) -> str:
        match error.reason:
            case "not_enough_participants":
                return render(self.texts.assignmentNotEnoughMembers, memberCount=len(error.participants))
            case "no_candidates":
                return render(self.texts.assignmentNoCandidates, names=", ".join(p.name for p in error.participants))
            case _:
                return self.texts.assignmentNoSolution

    async def list_assignments(self) -> Reply:
        async with self.core.database.transaction() as repo:
            event = await repo.session.get(Event, self.core.current_event_id)
            assert event is not None
            relationships = await repo.get_relationships(event.id)
            contacts = await repo.get_contacts({r.giver_id for r in relationships} | {r.taker_id for r in relationships})

        if not relationships:
            return Reply(self.texts.assignmentListEmpty)

        def describe(contact_id: int) -> str:
            contact = contacts[contact_id]
            return f"{contact.display_name} ({contact.username})"

        lines = [f"{describe(r.giver_id)} → {describe(r.taker_id)}" for r in relationships]
        return Reply(render(self.texts.assignmentList, **self._event_values(event), assignments="\n".join(lines)))

    # ------------------------------------------------------------------ distribution

    async def distribute_profiles(self) -> list[Reply]:
        """Send every gift giver the profile of their taker (once; already informed givers are skipped)."""
        async with self.core.database.transaction() as repo:
            event_id = self.core.current_event_id
            relationships = await repo.get_relationships(event_id)
            participations = {p.contact_id: p for p in await repo.get_participations(event_id, states=[State.ASSIGNMENT])}
            contacts = await repo.get_contacts({r.giver_id for r in relationships} | {r.taker_id for r in relationships})
            informations = await repo.get_informations(r.taker_id for r in relationships)

        messages: list[tuple[int, Reply]] = []
        for relationship in relationships:
            if relationship.giver_id not in participations:
                continue  # Already received the profile.
            giver, taker = contacts[relationship.giver_id], contacts[relationship.taker_id]
            messages.append(
                (
                    giver.id,
                    Reply(
                        render(self.texts.wichtelProfileDistribution, contact=Core.contact_values(giver)),
                        fields=profile_fields(self.core.texts, taker, informations[taker.id], full=False),
                        buttons=self.dialog.wichtel_menu(with_taker_profile=False),
                    ),
                )
            )

        delivered, failed = await self._send_all(messages, contacts)

        async with self.core.write_lock, self.core.database.transaction() as repo:
            delivered_participations = [
                p
                for p in await repo.get_participations(self.core.current_event_id, states=[State.ASSIGNMENT])
                if p.contact_id in delivered
            ]
            await repo.set_states(delivered_participations, State.WICHTELING)

        return self.distribution_replies(render(self.texts.moderationProfilesDistributed, profileCount=len(delivered)), failed)

    async def distribute_steam_friendship_codes(self) -> list[Reply]:
        async with self.core.database.transaction() as repo:
            relationships = await repo.get_relationships(self.core.current_event_id)
            wichtel_ids = [r.giver_id for r in relationships]
            contacts = await repo.get_contacts(wichtel_ids)
            informations = await repo.get_informations(wichtel_ids)

        codes = []
        for wichtel_id in wichtel_ids:
            code = (informations[wichtel_id].steam_friendship_code or "").strip()
            if is_valid_steam_friendship_code(code):
                codes.append(f"{code} ({contacts[wichtel_id].display_name})")
        codes_text = "\n".join(codes)

        messages = [
            (
                wichtel_id,
                Reply(
                    render(
                        self.texts.steamFriendshipCodeDistribution,
                        contact=Core.contact_values(contacts[wichtel_id]),
                        steamFriendshipCodes=codes_text,
                    )
                ),
            )
            for wichtel_id in wichtel_ids
        ]
        delivered, failed = await self._send_all(messages, contacts)

        return self.distribution_replies(
            render(self.texts.moderationSteamFriendshipCodesDistributed, codeCount=len(codes), receiverCount=len(delivered)),
            failed,
        )

    async def _send_all(self, messages: list[tuple[int, Reply]], contacts: dict) -> tuple[set[int], list[str]]:
        delivered: set[int] = set()
        failed: list[str] = []
        for user_id, reply in messages:
            try:
                await self.core.gateway.send_direct(user_id, reply)
                delivered.add(user_id)
            except DeliveryError:
                contact = contacts[user_id]
                failed.append(f"{contact.display_name} ({contact.username})")
        return delivered, failed

    def distribution_replies(self, summary: str, failed: list[str]) -> list[Reply]:
        replies = [Reply(summary)]
        if failed:
            replies.append(Reply(render(self.texts.moderationDeliveryFailed, names=", ".join(failed))))
        return replies
