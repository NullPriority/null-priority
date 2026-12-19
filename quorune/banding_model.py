from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Mapping


BANDING_CAPABILITY = 'combat.banding'
LEGENDARY_BANDING_CAPABILITY = "combat.banding.with_legendary"
LEGENDARY_BANDING_KEYWORD = "Bands With Other Legendary Creatures"
LEGENDARY_BANDING = LEGENDARY_BANDING_KEYWORD.casefold()


def entry_attack_publication_version(value):
    if value is not None and (type(value) is not int or value not in (1, 2)):
        raise ValueError("Unsupported attacking entry publication version")
    return value


def ninjutsu_band_retention_version(value: int | None) -> int | None:
    if value is not None and (type(value) is not int or value != 1):
        raise ValueError('Unsupported Ninjutsu band retention version')
    return value


@dataclass(frozen=True, slots=True)
class AttackBand:
    """One declared CR702.22c band of current physical incarnations."""
    members: tuple[tuple[str, str], ...]

    def __post_init__(self):
        if not isinstance(self.members, (list, tuple)) or not self.members:
            raise ValueError('Attack band requires a nonempty member array')
        if any(not isinstance(value, (list, tuple)) for value in self.members):
            raise ValueError('Attack band members require identity pairs')
        values = tuple(tuple(value) for value in self.members)
        if any(len(value) != 2 or any(type(part) is not str or not part for part in value) for value in values):
            raise ValueError('Attack band members require physical and logical identity')
        if len({value[0] for value in values}) != len(values):
            raise ValueError('Attack band members must be distinct')
        object.__setattr__(self, 'members', tuple(sorted(values)))

    def to_dict(self):
        return {'members': [{'object_id': oid, 'logical_object_id': logical} for oid, logical in self.members]}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {'members'} or not isinstance(value['members'], (list, tuple)):
            raise ValueError('Attack band fields are closed')
        if any(not isinstance(row, Mapping) or set(row) != {'object_id', 'logical_object_id'} for row in value['members']):
            raise ValueError('Attack band member fields are closed')
        return cls(tuple((row['object_id'], row['logical_object_id']) for row in value['members']))


def normalize_attack_bands(values):
    if not isinstance(values, (list, tuple)):
        raise ValueError('Attack bands must be an array')
    bands = tuple(value if isinstance(value, AttackBand) else AttackBand.from_dict(value) for value in values)
    members = [oid for band in bands for oid, _logical in band.members]
    if len(members) != len(set(members)):
        raise ValueError('An attacker cannot belong to two bands')
    return tuple(sorted(bands, key=lambda band: band.members))


def _current_members(band: AttackBand, combat, cards) -> tuple[str, ...]:
    return tuple(
        oid for oid, logical in band.members
        if oid in combat.attackers and oid in cards and cards[oid].logical_object_id == logical
    )


def band_member_ids(combat, cards, object_id):
    for band in combat.attack_bands:
        current = _current_members(band, combat, cards)
        if object_id in current:
            return current
    return (object_id,)


# Closed vocabulary of qualities derivable from both live combat views.
# This does not authorize any new compiler templates or card capabilities.
_NONLEGENDARY_BAND = "bands with other nonlegendary creatures"


_BAND_COLORS = dict(zip("WUBRG", ("white", "blue", "black", "red", "green"), strict=True))
_BAND_PREFIX = "bands with other "


def _subtype_band(keyword: str) -> str | None:
    if not keyword.startswith(_BAND_PREFIX):
        return None
    from .creature_subtypes import canonical_creature_subtype_surface

    return canonical_creature_subtype_surface(keyword.removeprefix(_BAND_PREFIX).removesuffix(" creatures"))


def _matching_keyword_bands(keywords: frozenset[str]):
    # The fixed keyword table imports the legendary band constants above.
    # Resolve it here to avoid a cycle and keep one vocabulary. Match exact
    # names only, never free text, fragments or parametrized keyword prefixes.
    from .keyword_capability_model import FIXED_KEYWORD_CAPABILITIES

    for keyword in keywords:
        if keyword.startswith("bands with other "):
            continue
        label = keyword.title()
        if label in FIXED_KEYWORD_CAPABILITIES and label.casefold() == keyword:
            yield f"bands with other creatures with {keyword}"


@dataclass(frozen=True, slots=True)
class BandEligibility:
    ordinary: bool
    matches: frozenset[str]
    leads: frozenset[str]

    @staticmethod
    def requires_legendary_status(keywords: frozenset[str]) -> bool:
        return LEGENDARY_BANDING in keywords or _NONLEGENDARY_BAND in keywords

    @classmethod
    def requires_characteristics(cls, keywords: frozenset[str]) -> bool:
        return cls.requires_legendary_status(keywords) or any(
            key.startswith(_BAND_PREFIX) and (
                key in {f"{_BAND_PREFIX}{name} creatures" for name in _BAND_COLORS.values()}
                or _subtype_band(key) is not None
            ) for key in keywords
        )

    @classmethod
    def current(cls, keywords: frozenset[str], *, legendary: bool,
                colors=(), subtypes=()) -> BandEligibility:
        from .creature_subtypes import canonical_creature_subtype

        qualities = {LEGENDARY_BANDING if legendary else _NONLEGENDARY_BAND}
        qualities.update(_matching_keyword_bands(keywords))
        qualities.update(f"{_BAND_PREFIX}{_BAND_COLORS[color]} creatures"
                         for color in colors if color in _BAND_COLORS)
        # Use one canonical singular for plural grants such as "Elves".
        types = {value for subtype in subtypes if (value := canonical_creature_subtype(subtype))}
        qualities.update(_BAND_PREFIX + value for value in types)
        leads = qualities.intersection(keywords)
        if types:
            leads.update(_BAND_PREFIX + value for key in keywords
                         if (value := _subtype_band(key)) in types)
        return cls("banding" in keywords, frozenset(qualities), frozenset(leads))

    @property
    def can_lead(self) -> bool:
        return self.ordinary or bool(self.leads)

    def may_lead_group(self, members: tuple[BandEligibility, ...]) -> bool:
        if self.ordinary and sum(not member.ordinary for member in members) <= 1:
            return True
        # One and the same quality must cover the whole declared group.
        return any(all(key in member.matches for member in members) for key in self.leads)

    def may_lead(self, other: BandEligibility) -> bool:
        return self.may_lead_group((self, other))


def _has_assignment_choice(group) -> bool:
    # Damage uses current relationships, even without a declared attack band.
    facts = {
        member.object_id: BandEligibility.current(
            member.keywords, legendary=member.legendary,
            colors=getattr(member, "colors", ()), subtypes=getattr(member, "subtypes", ()),
        )
        for member in group
    }
    for oid, leader in facts.items():
        if leader.ordinary:
            return True
        if leader.leads and any(
            oid != other_id and leader.may_lead(other)
            for other_id, other in facts.items()
        ):
            return True
    return False


def combat_assignment_actor(snapshot, participant, participants, attacks, blockers, blocked_attackers):
    """CR 702.22j/k changes the chooser, never the damage source controller."""
    source = participant.object_id
    if source in attacks:
        if _has_assignment_choice(participants[oid] for oid in blockers[source]):
            recipient = attacks[source].recipient
            # The protector of a battle can differ from its controller.
            # The snapshot also resolves the successor under CR 800.4h.
            return (getattr(recipient, "defending_choice_player", None)
                    or getattr(recipient, "defending_player", None)
                    or recipient.controller)
    elif _has_assignment_choice(participants[oid] for oid in blocked_attackers[source]):
        return snapshot.active_player
    return participant.controller


def projected_attack_bands(combat, cards):
    return [[cards[oid].ref for oid in _current_members(band, combat, cards)]
            for band in combat.attack_bands]
