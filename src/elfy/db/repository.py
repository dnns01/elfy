"""All database queries. A repository instance lives for exactly one transaction."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from elfy.db.models import (
    Contact,
    Event,
    Exclusion,
    Information,
    MessageLog,
    Participation,
    Relationship,
    utc_now,
)
from elfy.domain.enums import ExclusionReason, GiftType, State
from elfy.domain.event import WichtelEvent


@dataclass(frozen=True)
class GiftTypeStatistics:
    analogue_giver: int = 0
    digital_giver: int = 0
    all_giver: int = 0
    analogue_taker: int = 0
    digital_taker: int = 0
    all_taker: int = 0


def _from_unix(value: int) -> datetime:
    return datetime.fromtimestamp(value, tz=UTC)


def _to_unix(value: datetime | None) -> int | None:
    return None if value is None else int(value.timestamp())


class Repository:
    def __init__(self, session: AsyncSession):
        self.session = session

    # --- Events ---

    async def get_latest_event(self) -> Event | None:
        """The current event is always the most recently created one."""
        return await self.session.scalar(select(Event).order_by(Event.id.desc()).limit(1))

    async def create_event(self, name: str, registration: int, assignment: int) -> Event:
        event = Event(name=name)
        self._set_event_times(event, registration, assignment)
        self.session.add(event)
        await self.session.flush()
        return event

    async def update_event(self, event: Event, name: str, registration: int, assignment: int) -> None:
        event.name = name
        self._set_event_times(event, registration, assignment)
        await self.session.flush()

    @staticmethod
    def _set_event_times(event: Event, registration: int, assignment: int) -> None:
        event.registration_at = _from_unix(registration)
        event.assignment_at = _from_unix(assignment)

    @staticmethod
    def to_wichtel_event(event: Event) -> WichtelEvent:
        return WichtelEvent(
            id=event.id,
            name=event.name,
            registration=int(event.registration_at.timestamp()),
            assignment=int(event.assignment_at.timestamp()),
            registration_closed=_to_unix(event.registration_closed_at),
            ended=_to_unix(event.ended_at),
        )

    async def get_event_by_name(self, name: str) -> Event | None:
        return await self.session.scalar(select(Event).where(Event.name == name))

    # --- Contacts ---

    async def upsert_contact(self, contact_id: int, username: str, display_name: str) -> Contact:
        contact = await self.session.get(Contact, contact_id)
        if contact is None:
            contact = Contact(id=contact_id, username=username, display_name=display_name)
            self.session.add(contact)
        else:
            if contact.username != username:
                contact.username = username
            if contact.display_name != display_name:
                contact.display_name = display_name
        await self.session.flush()
        return contact

    async def get_contact(self, contact_id: int) -> Contact | None:
        return await self.session.get(Contact, contact_id)

    async def find_contact_by_username(self, username: str) -> Contact | None:
        return await self.session.scalar(select(Contact).where(func.lower(Contact.username) == username.casefold()).limit(1))

    async def get_contacts(self, contact_ids: Iterable[int]) -> dict[int, Contact]:
        ids = list(contact_ids)
        if not ids:
            return {}
        result = await self.session.scalars(select(Contact).where(Contact.id.in_(ids)))
        return {contact.id: contact for contact in result}

    # --- Information ---

    async def get_information(self, contact_id: int) -> Information | None:
        return await self.session.get(Information, contact_id)

    async def get_or_create_information(self, contact_id: int) -> Information:
        information = await self.get_information(contact_id)
        if information is None:
            information = Information(contact_id=contact_id)
            self.session.add(information)
            await self.session.flush()
        return information

    async def get_informations(self, contact_ids: Iterable[int]) -> dict[int, Information]:
        ids = list(contact_ids)
        if not ids:
            return {}
        result = await self.session.scalars(select(Information).where(Information.contact_id.in_(ids)))
        return {information.contact_id: information for information in result}

    # --- Participations ---

    async def get_participation(self, event_id: int, contact_id: int) -> Participation | None:
        return await self.session.scalar(
            select(Participation)
            .options(joinedload(Participation.contact))
            .where(Participation.event_id == event_id, Participation.contact_id == contact_id)
        )

    async def create_participation(self, event_id: int, contact_id: int, state: State) -> Participation:
        participation = Participation(event_id=event_id, contact_id=contact_id, state=state)
        self.session.add(participation)
        await self.session.flush()
        # Load the contact relationship for later use:
        await self.session.refresh(participation, ["contact"])
        return participation

    async def get_participations(
        self, event_id: int, *, registered: bool | None = None, states: Iterable[State] | None = None
    ) -> list[Participation]:
        query = (
            select(Participation)
            .options(joinedload(Participation.contact))
            .where(Participation.event_id == event_id)
            .order_by(Participation.id)
        )
        if registered is True:
            query = query.where(Participation.registered_at.is_not(None))
        elif registered is False:
            query = query.where(Participation.registered_at.is_(None))
        if states is not None:
            query = query.where(Participation.state.in_(list(states)))
        return list(await self.session.scalars(query))

    async def count_participations(self, event_id: int, *, registered: bool | None = None) -> int:
        query = select(func.count()).select_from(Participation).where(Participation.event_id == event_id)
        if registered is True:
            query = query.where(Participation.registered_at.is_not(None))
        return int(await self.session.scalar(query) or 0)

    async def gift_type_statistics(self, event_id: int) -> GiftTypeStatistics:
        rows = await self.session.execute(
            select(Information.gift_type_as_giver, Information.gift_type_as_taker)
            .join(Participation, Participation.contact_id == Information.contact_id)
            .where(Participation.event_id == event_id, Participation.registered_at.is_not(None))
        )
        counts = {f"{kind}_{role}": 0 for kind in ("analogue", "digital", "all") for role in ("giver", "taker")}
        names = {GiftType.ANALOGUE: "analogue", GiftType.DIGITAL: "digital", GiftType.ALL: "all"}
        for giver_type, taker_type in rows:
            if giver_type is not None:
                counts[f"{names[giver_type]}_giver"] += 1
            if taker_type is not None:
                counts[f"{names[taker_type]}_taker"] += 1
        return GiftTypeStatistics(**counts)

    async def set_states(self, participations: Iterable[Participation], state: State) -> None:
        for participation in participations:
            participation.state = state
            participation.single_edit = False
        await self.session.flush()

    # --- Relationships ---

    async def has_relationships(self, event_id: int) -> bool:
        count = await self.session.scalar(select(func.count()).select_from(Relationship).where(Relationship.event_id == event_id))
        return bool(count)

    async def get_relationships(self, event_id: int) -> list[Relationship]:
        return list(
            await self.session.scalars(select(Relationship).where(Relationship.event_id == event_id).order_by(Relationship.id))
        )

    async def add_relationships(self, event_id: int, pairs: Iterable[tuple[int, int]]) -> None:
        self.session.add_all(Relationship(event_id=event_id, giver_id=g, taker_id=t) for g, t in pairs)
        await self.session.flush()

    async def get_relationship_as_giver(self, event_id: int, contact_id: int) -> Relationship | None:
        return await self.session.scalar(
            select(Relationship).where(Relationship.event_id == event_id, Relationship.giver_id == contact_id)
        )

    async def get_relationship_as_taker(self, event_id: int, contact_id: int) -> Relationship | None:
        return await self.session.scalar(
            select(Relationship).where(Relationship.event_id == event_id, Relationship.taker_id == contact_id)
        )

    async def get_past_pairs(self, event_id: int) -> list[tuple[int, int]]:
        """All (giver, taker) pairs from other events than the given one."""
        rows = await self.session.execute(
            select(Relationship.giver_id, Relationship.taker_id).where(Relationship.event_id != event_id)
        )
        return [(giver, taker) for giver, taker in rows]

    # --- Exclusions ---

    async def get_exclusions(self, event_id: int) -> list[Exclusion]:
        return list(
            await self.session.scalars(select(Exclusion).where(or_(Exclusion.event_id == event_id, Exclusion.event_id.is_(None))))
        )

    async def replace_wish_exclusions(self, event_id: int, pairs: Iterable[tuple[int, int]]) -> None:
        await self.session.execute(
            delete(Exclusion).where(Exclusion.event_id == event_id, Exclusion.reason == ExclusionReason.WISH)
        )
        self.session.add_all(
            Exclusion(event_id=event_id, giver_id=g, taker_id=t, reason=ExclusionReason.WISH) for g, t in set(pairs)
        )
        await self.session.flush()

    # --- Log ---

    async def log_message(self, contact_id: int, username: str, content: str, channel_id: int | None = None) -> None:
        self.session.add(
            MessageLog(contact_id=contact_id, username=username, content=content, channel_id=channel_id, created_at=utc_now())
        )
