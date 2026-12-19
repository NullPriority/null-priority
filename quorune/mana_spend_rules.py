from __future__ import annotations

"""Closed mana spending rules and their production-bound designations."""

from dataclasses import dataclass, replace
from enum import StrEnum
import json
from typing import ClassVar

from .mana_restriction_model import _token
from .qualified_hexproof import OBJECT_COLORS, object_colors


MANA_SPEND_RULE_CAPABILITY = "mana.activated.typed_spend_rules"
CHOSEN_SUBTYPE_MANA_CAPABILITY = "mana.activated.chosen_subtype_spending"
PAID_MANA_HASTE_CAPABILITY = "mana.spend.creature_haste"
CREATURE_ENTRY_COUNTER_MANA_CAPABILITY = "mana.spend.creature_entry_counters"
CREATURE_SPELL_OR_BATTLEFIELD_ABILITY_CAPABILITY = "mana.spend.creature_spell_or_battlefield_ability"
NONCAST_MANA_PAYMENT_CAPABILITY = "mana.spend.noncast_payment"
EXILE_CAST_MANA_CAPABILITY = "mana.spend.cast_from_exile"
PAID_MANA_PROTECTION_FIELD = "paid_mana_counter_protection"
_PAID_MANA_HASTE_FIELD = "paid_mana_haste"
MANA_SPEND_RULES = ("106.6", "601.2h", "605.1a", "605.3b", "701.6a", "707.2")
_PREFIX = "mana-spend-rule-v2|"
_COMMANDER_SCRY_PREFIX = "mana-cast-commander-scry-v1|"
_COMMANDER_SPEND_SCRY_PREFIX = "mana-cast-commander-spend-scry-v1|"
COMMANDER_SPEND_SCRY_CAPABILITY = "mana.spend.commander_spend_scry"
_COMMANDER_ENTRY_COUNTER_PREFIX = "mana-cast-commander-entry-counters-v1|"
_DRAGON_LIFE_GAIN_PREFIX = "mana-cast-dragon-life-gain-v1|"
_BARRACKS_GNOME_TRIGGER_PREFIX = "mana-cast-barracks-gnome-token-v1|"
DRAGON_LIFE_GAIN_MANA_CAPABILITY = "mana.spend.dragon_creature_life_gain"
COMMANDER_ENTRY_COUNTER_MANA_CAPABILITY = "mana.spend.commander_entry_counters"
COMMANDER_TYPE_SCRY_CAPABILITY = "mana.spend.commander_type_scry"


@dataclass(frozen=True, slots=True)
class _SourceBoundCastMana:
    """An unrestricted mana unit carrying its original ability source and controller."""

    prefix: ClassVar[str]
    label: ClassVar[str]
    controller: str
    source_object_id: str
    source_logical_object_id: str

    def __post_init__(self) -> None:
        if any(type(value) is not str or not value or value.strip() != value
               for value in (self.controller, self.source_object_id, self.source_logical_object_id)):
            raise ValueError(f"{self.label} mana requires its exact controller and source")

    def encode(self) -> str:
        identities = (self.controller, self.source_object_id, self.source_logical_object_id)
        return self.prefix + json.dumps(identities, ensure_ascii=True, separators=(",", ":"))

    @classmethod
    def decode(cls, value: object):
        if not isinstance(value, str) or not value.startswith(cls.prefix):
            return None
        try:
            raw = json.loads(value[len(cls.prefix):])
            if not isinstance(raw, list) or len(raw) != 3:
                raise ValueError(f"{cls.label} mana requires three source fields")
            unit = cls(*raw)
            if unit.encode() != value:
                raise ValueError(f"{cls.label} mana source fields are not canonical")
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{cls.label} mana has an invalid source binding") from exc
        return unit


class CommanderScryMana(_SourceBoundCastMana):
    __slots__ = ()
    prefix = _COMMANDER_SCRY_PREFIX
    label = "Commander Scry"


class CommanderSpendScryMana(_SourceBoundCastMana):
    __slots__ = ()
    prefix = _COMMANDER_SPEND_SCRY_PREFIX
    label = "Commander spend Scry"


class CommanderEntryCounterMana(_SourceBoundCastMana):
    __slots__ = ()
    prefix = _COMMANDER_ENTRY_COUNTER_PREFIX
    label = "Commander entry counter"


class DragonLifeGainMana(_SourceBoundCastMana):
    __slots__ = ()
    prefix = _DRAGON_LIFE_GAIN_PREFIX
    label = "Dragon cast life gain"


class BarracksGnomeTriggerMana(_SourceBoundCastMana):
    __slots__ = ()
    prefix = _BARRACKS_GNOME_TRIGGER_PREFIX
    label = "Gnome Soldier token on artifact or creature cast"


def is_source_bound_cast_mana(value: object) -> bool:
    return isinstance(value, str) and value.startswith(
        (
            _COMMANDER_SCRY_PREFIX,
            _COMMANDER_SPEND_SCRY_PREFIX,
            _COMMANDER_ENTRY_COUNTER_PREFIX,
            _DRAGON_LIFE_GAIN_PREFIX,
            _BARRACKS_GNOME_TRIGGER_PREFIX,
        )
    )


def decode_source_bound_cast_mana(value: object) -> _SourceBoundCastMana | None:
    return (
        CommanderScryMana.decode(value)
        or CommanderSpendScryMana.decode(value)
        or CommanderEntryCounterMana.decode(value)
        or DragonLifeGainMana.decode(value)
        or BarracksGnomeTriggerMana.decode(value)
    )


def is_commander_scry_mana(value: object) -> bool:
    return isinstance(value, str) and value.startswith(_COMMANDER_SCRY_PREFIX)


def decode_commander_scry_mana(value: object) -> CommanderScryMana | None:
    return CommanderScryMana.decode(value)


class ManaSpendRuleKind(StrEnum):
    NONCAST_PAYMENT = "noncast_payment"
    CAST_FROM_EXILE = "cast_from_exile"
    CHOSEN_MONOCOLORED_SPELL = "chosen_monocolored_spell"
    MULTICOLORED_SPELL = "multicolored_spell"
    CHOSEN_CREATURE = "chosen_creature"
    CHOSEN_CREATURE_OR_ABILITY = "chosen_creature_or_ability"
    CHOSEN_OR_LEGENDARY_CREATURE = "chosen_or_legendary_creature"
    CHOSEN_CREATURE_UNCOUNTERABLE = "chosen_creature_uncounterable"
    INSTANT_OR_SORCERY_UNCOUNTERABLE = "instant_or_sorcery_uncounterable"
    CHOSEN_SUBTYPE_SPELL_OR_ABILITY = "chosen_subtype_spell_or_ability"
    CREATURE_SPELL_OR_BATTLEFIELD_ABILITY = "creature_spell_or_battlefield_ability"
    CREATURE_HASTE = "creature_haste"
    CREATURE_TEMPORARY_HASTE = "creature_temporary_haste"
    DRAGON_CREATURE_TEMPORARY_HASTE = "dragon_creature_temporary_haste"
    CREATURE_ENTRY_COUNTER = "creature_entry_counter"
    DRAGON_CAST_LIFE_GAIN = "dragon_cast_life_gain"


class PaidManaHasteLifetime(StrEnum):
    ZONE_OBJECT = "zone_object"
    TURN = "until_end_of_turn"


_HASTE_LIFETIMES = {
    ManaSpendRuleKind.CREATURE_HASTE: PaidManaHasteLifetime.ZONE_OBJECT,
    ManaSpendRuleKind.CREATURE_TEMPORARY_HASTE: PaidManaHasteLifetime.TURN,
    ManaSpendRuleKind.DRAGON_CREATURE_TEMPORARY_HASTE: PaidManaHasteLifetime.TURN,
}


@dataclass(frozen=True, slots=True)
class ManaSpendRule:
    kind: ManaSpendRuleKind
    bound: bool = False
    chosen_type: str | None = None

    def __post_init__(self):
        if not isinstance(self.kind, ManaSpendRuleKind) or type(self.bound) is not bool:
            raise ValueError("Mana spending rule kind or binding is malformed")
        if self.kind is ManaSpendRuleKind.CHOSEN_MONOCOLORED_SPELL:
            if self.chosen_type is not None and (
                not self.bound or type(self.chosen_type) is not str or self.chosen_type not in OBJECT_COLORS
            ):
                raise ValueError("A monocolored mana lot binds one canonical chosen color")
        elif self.requires_choice:
            if self.chosen_type is not None:
                from .type_subtype_vocabulary import CREATURE_SUBTYPES

                if not self.bound:
                    raise ValueError("An unbound mana rule cannot carry a chosen type")
                if type(self.chosen_type) is not str or self.chosen_type not in CREATURE_SUBTYPES:
                    raise ValueError("The mana lot must bind a canonical creature subtype")
        elif self.bound or self.chosen_type is not None:
            raise ValueError("Unrestricted mana rider has no source designation")

    @property
    def requires_choice(self) -> bool:
        return self.kind not in {
            ManaSpendRuleKind.NONCAST_PAYMENT,
            ManaSpendRuleKind.MULTICOLORED_SPELL,
            ManaSpendRuleKind.CAST_FROM_EXILE,
            ManaSpendRuleKind.INSTANT_OR_SORCERY_UNCOUNTERABLE,
            ManaSpendRuleKind.CREATURE_SPELL_OR_BATTLEFIELD_ABILITY,
            ManaSpendRuleKind.CREATURE_ENTRY_COUNTER,
            ManaSpendRuleKind.DRAGON_CAST_LIFE_GAIN,
            *_HASTE_LIFETIMES,
        }

    @property
    def capability_dependencies(self) -> tuple[str, ...]:
        if self.kind is ManaSpendRuleKind.CHOSEN_MONOCOLORED_SPELL:
            return (MANA_SPEND_RULE_CAPABILITY, CHOSEN_MONOCOLORED_MANA_CAPABILITY)
        if self.kind is ManaSpendRuleKind.NONCAST_PAYMENT:
            return (MANA_SPEND_RULE_CAPABILITY, NONCAST_MANA_PAYMENT_CAPABILITY)
        if self.kind is ManaSpendRuleKind.CAST_FROM_EXILE:
            return (MANA_SPEND_RULE_CAPABILITY, EXILE_CAST_MANA_CAPABILITY)
        if self.kind is ManaSpendRuleKind.CREATURE_SPELL_OR_BATTLEFIELD_ABILITY:
            return (MANA_SPEND_RULE_CAPABILITY, CREATURE_SPELL_OR_BATTLEFIELD_ABILITY_CAPABILITY)
        if self.kind is ManaSpendRuleKind.DRAGON_CAST_LIFE_GAIN:
            return (MANA_SPEND_RULE_CAPABILITY, DRAGON_LIFE_GAIN_MANA_CAPABILITY, "life.change.effect",
                    "trigger.event.normalized_spell_cast", "trigger.placement.apnap")
        if self.kind is ManaSpendRuleKind.CREATURE_ENTRY_COUNTER:
            return (MANA_SPEND_RULE_CAPABILITY, CREATURE_ENTRY_COUNTER_MANA_CAPABILITY)
        if self.kind in _HASTE_LIFETIMES:
            return (MANA_SPEND_RULE_CAPABILITY, PAID_MANA_HASTE_CAPABILITY)
        if self.kind is ManaSpendRuleKind.CHOSEN_SUBTYPE_SPELL_OR_ABILITY:
            return (MANA_SPEND_RULE_CAPABILITY, CHOSEN_SUBTYPE_MANA_CAPABILITY)
        return (MANA_SPEND_RULE_CAPABILITY,)

    @property
    def is_template(self) -> bool:
        return self.requires_choice and not self.bound

    def encode(self) -> str:
        suffix = f"|{self.chosen_type or '-'}" if self.bound else ""
        return _PREFIX + self.kind.value + suffix

    def allows(self, action, types, subtypes, supertypes, *, battlefield_creature_ability=False,
               colors=(), spell_from_exile=False) -> bool:
        if self.kind is ManaSpendRuleKind.CAST_FROM_EXILE:
            return action == "spell" and spell_from_exile is True
        if self.kind is ManaSpendRuleKind.MULTICOLORED_SPELL:
            return action == "spell" and len(object_colors(colors)) >= 2
        if self.kind is ManaSpendRuleKind.CHOSEN_MONOCOLORED_SPELL:
            return (action == "spell" and self.bound and self.chosen_type is not None
                    and set(colors) == {self.chosen_type})
        if self.kind is ManaSpendRuleKind.NONCAST_PAYMENT:
            return action != "spell"
        if self.kind is ManaSpendRuleKind.CREATURE_SPELL_OR_BATTLEFIELD_ABILITY:
            return ((action == "spell" and "creature" in types)
                    or (action == "ability" and battlefield_creature_ability))
        if not self.requires_choice:
            return True
        if not self.bound:
            return False
        subtype_matches = self.chosen_type is not None and _token(self.chosen_type) in subtypes
        if self.kind is ManaSpendRuleKind.CHOSEN_SUBTYPE_SPELL_OR_ABILITY:
            return action in {"spell", "ability"} and subtype_matches
        if "creature" not in types:
            return False
        if action == "spell":
            if self.kind is ManaSpendRuleKind.CHOSEN_OR_LEGENDARY_CREATURE and "legendary" in supertypes:
                return True
        elif action != "ability" or self.kind is not ManaSpendRuleKind.CHOSEN_CREATURE_OR_ABILITY:
            return False
        return subtype_matches

    def haste_lifetime(self, action, types, subtypes) -> PaidManaHasteLifetime | None:
        if action != "spell" or "creature" not in types:
            return None
        if self.kind is ManaSpendRuleKind.DRAGON_CREATURE_TEMPORARY_HASTE and "dragon" not in subtypes:
            return None
        return _HASTE_LIFETIMES.get(self.kind)

    def protects(self, action, types, subtypes, supertypes) -> bool:
        if action != "spell":
            return False
        if self.kind is ManaSpendRuleKind.INSTANT_OR_SORCERY_UNCOUNTERABLE:
            return bool(types.intersection({"instant", "sorcery"}))
        return (self.kind is ManaSpendRuleKind.CHOSEN_CREATURE_UNCOUNTERABLE
                and self.allows(action, types, subtypes, supertypes))


NONCAST_MANA_PAYMENT_RESTRICTION = ManaSpendRule(ManaSpendRuleKind.NONCAST_PAYMENT).encode()
EXILE_CAST_MANA_RESTRICTION = ManaSpendRule(ManaSpendRuleKind.CAST_FROM_EXILE).encode()
CREATURE_ENTRY_COUNTER_MANA_RESTRICTION = ManaSpendRule(ManaSpendRuleKind.CREATURE_ENTRY_COUNTER).encode()
DRAGON_LIFE_GAIN_MANA_RESTRICTION = ManaSpendRule(ManaSpendRuleKind.DRAGON_CAST_LIFE_GAIN).encode()
CHOSEN_MONOCOLORED_RESTRICTION = ManaSpendRule(ManaSpendRuleKind.CHOSEN_MONOCOLORED_SPELL).encode()
MULTICOLORED_RESTRICTION = ManaSpendRule(ManaSpendRuleKind.MULTICOLORED_SPELL).encode()
CHOSEN_MONOCOLORED_MANA_CAPABILITY = "mana.spend.chosen_monocolored_spell"


def is_typed_mana_spend_rule(value) -> bool:
    return isinstance(value, str) and value.startswith(_PREFIX)


def decode_mana_spend_rule(value) -> ManaSpendRule | None:
    if not is_typed_mana_spend_rule(value):
        return None
    parts = value[len(_PREFIX):].split("|")
    if len(parts) not in (1, 2):
        raise ValueError("Mana spending rule fields are closed")
    chosen = parts[1] if len(parts) == 2 and parts[1] != "-" else None
    rule = ManaSpendRule(ManaSpendRuleKind(parts[0]), len(parts) == 2, chosen)
    if rule.encode() != value:
        raise ValueError("Mana spending rule encoding is not canonical")
    return rule


def bind_mana_spend_rule(value, source):
    """Seal a source-relative choice while its ability produces mana."""
    rule = decode_mana_spend_rule(value)
    if rule is None or not rule.is_template:
        return value
    key = "chosen_color" if rule.kind is ManaSpendRuleKind.CHOSEN_MONOCOLORED_SPELL else "chosen_creature_type"
    return replace(rule, bound=True, chosen_type=source.annotations.get(key)).encode()


def consume_paid_mana_protection(stats):
    if PAID_MANA_PROTECTION_FIELD not in stats:
        return {}
    version = stats.pop(PAID_MANA_PROTECTION_FIELD)
    if type(version) is not int or version != 1:
        raise ValueError("Paid mana counter protection is malformed")
    return {PAID_MANA_PROTECTION_FIELD: version}


def paid_mana_protects_cast(item) -> bool:
    if item.kind != "spell" or PAID_MANA_PROTECTION_FIELD not in item.context:
        return False
    version = item.context[PAID_MANA_PROTECTION_FIELD]
    if type(version) is not int or version != 1:
        raise ValueError("Paid mana counter protection is malformed")
    return True


def remember_paid_mana_haste(stats, lifetime: PaidManaHasteLifetime):
    previous = stats.get(_PAID_MANA_HASTE_FIELD)
    if previous is not None and PaidManaHasteLifetime(previous) is PaidManaHasteLifetime.ZONE_OBJECT:
        return
    stats[_PAID_MANA_HASTE_FIELD] = lifetime.value


def consume_paid_mana_haste(stats) -> PaidManaHasteLifetime | None:
    if _PAID_MANA_HASTE_FIELD not in stats:
        return None
    return PaidManaHasteLifetime(stats.pop(_PAID_MANA_HASTE_FIELD))


_COLOR_LABELS = {
    "W": "white",
    "U": "blue",
    "B": "black",
    "R": "red",
    "G": "green",
}

_SPEND_RULE_LABELS: dict[ManaSpendRuleKind, str] = {
    ManaSpendRuleKind.NONCAST_PAYMENT: "Non-cast payments only",
    ManaSpendRuleKind.CAST_FROM_EXILE: "Spells cast from exile only",
    ManaSpendRuleKind.MULTICOLORED_SPELL: "Multicolored spells only",
    ManaSpendRuleKind.INSTANT_OR_SORCERY_UNCOUNTERABLE: "Instant or sorcery (can't be countered)",
    ManaSpendRuleKind.CREATURE_SPELL_OR_BATTLEFIELD_ABILITY: "Creature spells or battlefield abilities only",
    ManaSpendRuleKind.CREATURE_HASTE: "Creature gains haste",
    ManaSpendRuleKind.CREATURE_TEMPORARY_HASTE: "Creature gains haste until end of turn",
    ManaSpendRuleKind.DRAGON_CREATURE_TEMPORARY_HASTE: "Dragon gains haste until end of turn",
    ManaSpendRuleKind.CREATURE_ENTRY_COUNTER: "Creature enters with a +1/+1 counter",
    ManaSpendRuleKind.DRAGON_CAST_LIFE_GAIN: "Gain life when casting a Dragon",
}


def public_mana_restriction_label(value: str | None) -> str | None:
    """Return a sanitized, public human-readable label for a mana lot restriction."""
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        return "Restricted mana"
    if is_source_bound_cast_mana(value):
        try:
            decoded = decode_source_bound_cast_mana(value)
        except ValueError:
            return "Restricted mana"
        return decoded.label if decoded is not None else "Restricted mana"
    if is_typed_mana_spend_rule(value):
        try:
            rule = decode_mana_spend_rule(value)
        except ValueError:
            return "Restricted mana"
        if rule is None:
            return "Restricted mana"
        if rule.kind in _SPEND_RULE_LABELS:
            return _SPEND_RULE_LABELS[rule.kind]
        if rule.kind is ManaSpendRuleKind.CHOSEN_MONOCOLORED_SPELL:
            color = _COLOR_LABELS.get(rule.chosen_type or "")
            return f"Monocolored {color} spells only" if color else "Chosen monocolored spells only"
        chosen = rule.chosen_type.replace("_", " ").capitalize() if rule.chosen_type else "Chosen"
        if rule.kind is ManaSpendRuleKind.CHOSEN_CREATURE:
            return f"{chosen} creature spells only"
        if rule.kind is ManaSpendRuleKind.CHOSEN_CREATURE_OR_ABILITY:
            return f"{chosen} creatures or abilities only"
        if rule.kind is ManaSpendRuleKind.CHOSEN_OR_LEGENDARY_CREATURE:
            return f"{chosen} or legendary creatures only"
        if rule.kind is ManaSpendRuleKind.CHOSEN_CREATURE_UNCOUNTERABLE:
            return f"{chosen} creature (can't be countered)"
        if rule.kind is ManaSpendRuleKind.CHOSEN_SUBTYPE_SPELL_OR_ABILITY:
            return f"{chosen} spells or abilities only"
        return "Restricted mana"
    if value.startswith("mana-restriction-v1|"):
        from .mana_restriction_model import _typed_restriction

        clauses = _typed_restriction(value)
        if not clauses:
            return "Restricted mana"
        parts: list[str] = []
        for kind, axis, values in clauses:
            joined = "/".join(sorted(v.replace("_", " ") for v in values))
            if axis == "any":
                parts.append(kind.replace("_", " "))
            elif axis.endswith("_none"):
                parts.append(f"non-{joined} {kind}")
            else:
                parts.append(f"{joined} {kind}")
        return (" or ".join(parts) + " only").capitalize()
    from .mana_restriction_model import _LEGACY_RESTRICTIONS

    if value in _LEGACY_RESTRICTIONS:
        return value.replace("_", " ").capitalize()
    return "Restricted mana"
