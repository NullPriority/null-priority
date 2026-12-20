from __future__ import annotations

"""Compose a targeted return with one complete linked end-step instruction."""

from dataclasses import dataclass, replace
from . import regex_working_set as re

from ..rules.reanimation_followup import (
    BattlefieldEntryFollowup, REANIMATION_EXILE_REPLACEMENT_VERSION, REANIMATION_FOLLOWUP_MECHANIC,
    REANIMATION_FOLLOWUP_VERSION, REANIMATION_SACRIFICE_ONLY_VERSION, DelayedReanimationSacrifice,
)
from .reanimation_templates import FixedTargetReanimationTemplate, fixed_target_reanimation_effect_template


_HASTE = re.compile(r"(?P<subject>It|That creature|That artifact) (?P<boost>gets \+2/\+0 and )?gains haste"
    r"(?P<temporary> until end of turn)?", re.I)
_DEPARTURE = (r"(?P<action>exile it|sacrifice (?P<sacrificed>it|(?:the|that) (?:creature|artifact))"
    r"|return it to its owner['’]s hand)")
_END_STEP = r"(?P<timing>the|your) next end step"
_DELAYED = (
    re.compile(rf"At the beginning of {_END_STEP}, {_DEPARTURE}\.?", re.I),
    re.compile(rf"{_DEPARTURE} at the beginning of {_END_STEP}\.?", re.I),
)
_EXILE_ON_LEAVE = re.compile(
    r" If (?P<subject>it|that creature) would leave the battlefield, exile it instead of putting it anywhere else\.?$",
    re.I,
)


@dataclass(frozen=True, slots=True)
class FixedReanimationFollowupTemplate:
    base: FixedTargetReanimationTemplate
    followup: BattlefieldEntryFollowup | DelayedReanimationSacrifice

    def compiled(self):
        template, effects, schema, mechanics = self.base.compiled()
        if isinstance(self.followup, DelayedReanimationSacrifice):
            version = REANIMATION_SACRIFICE_ONLY_VERSION
            result = "sacrifice"
        else:
            version = REANIMATION_EXILE_REPLACEMENT_VERSION if self.followup.exile_on_leave else REANIMATION_FOLLOWUP_VERSION
            result = "haste-departure"
        effect = {**effects[0], "schema_version": version, "followup": self.followup.to_dict()}
        return (f"{template}-{result}-v{version}", (effect,), schema, (*mechanics, REANIMATION_FOLLOWUP_MECHANIC))


def fixed_battlefield_entry_followup(text, *, receiver_types):
    haste_text, separator, departure_text = text.partition(". ")
    haste = _HASTE.fullmatch(haste_text)
    if not separator or haste is None:
        return None
    delayed = _DELAYED[0].fullmatch(departure_text) or _DELAYED[1].fullmatch(departure_text)
    if delayed is None:
        return None
    for subject in (haste["subject"], delayed["sacrificed"]):
        if subject is not None and subject.casefold().split()[-1] not in {"it", *receiver_types}:
            return None
    action = delayed["action"].split()[0].casefold()
    try:
        return BattlefieldEntryFollowup(
            haste_duration="until_end_of_turn" if haste["temporary"] else "zone_object",
            departure="bounce" if action == "return" else action,
            end_step="controllers_next" if delayed["timing"].casefold() == "your" else "next",
            power_boost=2 if haste["boost"] else 0,
        )
    except ValueError:
        return None


@dataclass(frozen=True, slots=True)
class FixedReanimationEntrySubtypeTemplate:
    subtype: str
    own_graveyard: bool = False

    def compiled(self):
        from ..rules.reanimation_entry_subtype import (
            OWN_CREATURE_TARGET,
            TARGET,
            entry_subtype_reanimation_effect,
        )

        schema = dict(OWN_CREATURE_TARGET if self.own_graveyard else TARGET)
        return ("fixed-reanimation-entry-subtype-v1", (entry_subtype_reanimation_effect(self.subtype),), schema,
                ("fixed-target-reanimation", "cr-115-targets"))


def fixed_reanimation_entry_subtype_template(text):
    from ..creature_subtypes import canonical_creature_subtype

    base, _, tail = text.strip().partition(". ")
    subtype = re.fullmatch(r"It(?:'|\u2019)s an? (.+) in addition to its other types\.", tail, re.IGNORECASE)
    if subtype is None or (name := canonical_creature_subtype(subtype[1])) is None:
        return None
    normalized_base = base.casefold()
    if normalized_base == "put target creature card from a graveyard onto the battlefield under your control":
        return FixedReanimationEntrySubtypeTemplate(name)
    if normalized_base == "return target creature card from your graveyard to the battlefield":
        return FixedReanimationEntrySubtypeTemplate(name, own_graveyard=True)
    return None


@dataclass(frozen=True, slots=True)
class ReturnedCreatureTemplate:
    base: FixedTargetReanimationTemplate
    quality: str

    def compiled(self):
        from ..rules.reanimation_entry_subtype import black_zombie_reanimation_effect
        from ..rules.reanimation_followup import QUALITY_VERSION

        template, effects, schema, mechanics = self.base.compiled()
        if self.quality == "black_zombie":
            effect = black_zombie_reanimation_effect()
        else:
            effect = {**effects[0], "schema_version": QUALITY_VERSION, "followup": {"quality": self.quality}}
        return f"{template}-{self.quality}-v1", (effect,), schema, mechanics


@dataclass(frozen=True, slots=True)
class ReturnedCreatureSubtypeTokensTemplate:
    base: FixedTargetReanimationTemplate
    subtype: str = "elf"

    def compiled(self):
        from ..rules.reanimation_followup import (
            CONDITIONAL_ELF_WARRIORS_VERSION,
            ReturnedCreatureSubtypeTokens,
        )

        template, effects, schema, mechanics = self.base.compiled()
        spec = ReturnedCreatureSubtypeTokens(self.subtype)
        effect = {**effects[0], "schema_version": CONDITIONAL_ELF_WARRIORS_VERSION, "followup": spec.to_dict()}
        return f"{template}-{self.subtype}-tokens-v1", (effect,), schema, mechanics


class ReturnedFinalitySpiritTemplate:
    def compiled(self):
        from ..replacement.immutable import thaw_value
        from ..rules.reanimation_followup import (
            FINALITY_SPIRIT_TARGET_SCHEMA,
            REANIMATION_FINALITY_SPIRIT_VERSION,
            ReturnedFinalitySpirit,
        )

        effect = {
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "tapped": False,
            "schema_version": REANIMATION_FINALITY_SPIRIT_VERSION,
            "followup": ReturnedFinalitySpirit().to_dict(),
        }
        return (
            "reanimate-finality-1-1-spirit-flying-v1",
            (effect,),
            thaw_value(FINALITY_SPIRIT_TARGET_SCHEMA),
            ("fixed-target-reanimation", "cr-115-targets"),
        )


def fixed_reanimation_followup_template(text):
    base_text, separator, tail = text.strip().partition(". ")
    normalized_base = base_text.casefold()
    normalized_tail = tail.casefold().replace("’", "'")
    if (
        normalized_base == (
            "return up to one target artifact, creature, or non-aura enchantment card with mana value 3 or less "
            "from your graveyard to the battlefield with a finality counter on it"
        )
        and normalized_tail == "it's a 1/1 spirit creature with flying in addition to its other types."
    ):
        return ReturnedFinalitySpiritTemplate()
    if normalized_base == "return target creature card from your graveyard to the battlefield":
        if normalized_tail == "if it's an elf, create two 1/1 green elf warrior creature tokens.":
            base = fixed_target_reanimation_effect_template(base_text)
            return ReturnedCreatureSubtypeTokensTemplate(base, "elf") if base is not None else None
        subtype_counter = re.fullmatch(
            r"if it's an? (?P<subtype>[A-Za-z][A-Za-z'-]*), put "
            r"(?P<count>a|an|one|two|three|four|five|\d+) (?P<counter>\+1/\+1|-1/-1) counters? on it\.?",
            tail.replace("’", "'"),
            re.IGNORECASE,
        )
        if subtype_counter is not None:
            from ..creature_subtypes import canonical_creature_subtype
            from ..rules.reanimation_subtype_counters import (
                MECHANIC, OWN_CREATURE_TARGET, TEMPLATE, reanimation_subtype_counters_effect,
            )

            words = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
            raw_count = subtype_counter["count"].casefold()
            amount = words[raw_count] if raw_count in words else int(raw_count)
            subtype = canonical_creature_subtype(subtype_counter["subtype"])
            if subtype is not None and amount > 0:
                @dataclass(frozen=True, slots=True)
                class _SubtypeCounterTemplate:
                    _subtype: str
                    _amount: int
                    _counter: str

                    def compiled(self):
                        return (
                            TEMPLATE,
                            (reanimation_subtype_counters_effect(self._subtype, self._amount, counter=self._counter),),
                            dict(OWN_CREATURE_TARGET),
                            (MECHANIC, "cr-115-targets", "cr-122-counters"),
                        )

                return _SubtypeCounterTemplate(subtype, amount, subtype_counter["counter"])
    if normalized_base == "put target creature card from a graveyard onto the battlefield under your control":
        quality = {
            "it gains haste.": "haste",
            "it gains indestructible. if it's your turn, scry 2.": "indestructible_own_turn_scry",
            "that creature is a black zombie in addition to its other colors and types.": "black_zombie",
        }.get(tail.casefold().replace("’", "'"))
        if quality and (base := fixed_target_reanimation_effect_template(base_text)) is not None:
            return ReturnedCreatureTemplate(base, quality)
    if (
        base_text.casefold() == "return target creature card from your graveyard to the battlefield"
        and tail.casefold() == "sacrifice that creature at the beginning of the next end step."
    ):
        base = fixed_target_reanimation_effect_template(base_text)
        return FixedReanimationFollowupTemplate(base, DelayedReanimationSacrifice()) if base is not None else None
    if not separator or "haste" not in tail.casefold():
        return None
    base = fixed_target_reanimation_effect_template(base_text)
    if base is None:
        return None
    receiver_types = set(base.target_schema.get("types_all", ()))
    alternatives = base.target_schema.get("types_any", ())
    if len(alternatives) == 1:
        receiver_types.update(alternatives)
    replacement = _EXILE_ON_LEAVE.search(tail)
    if replacement:
        if ("min" in base.target_schema
                or replacement["subject"].casefold() == "that creature" and "creature" not in receiver_types):
            return None
        tail = tail[:replacement.start()]
    followup = fixed_battlefield_entry_followup(tail, receiver_types=receiver_types)
    if followup is None:
        return None
    if replacement:
        try:
            followup = replace(followup, exile_on_leave=True)
        except ValueError:
            return None
    return FixedReanimationFollowupTemplate(base, followup)
