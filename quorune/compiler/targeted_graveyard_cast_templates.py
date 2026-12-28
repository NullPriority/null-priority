from __future__ import annotations

"""Lower one complete optional resolving cast and its destination rider."""

import json as _json
from pathlib import Path as _Path

from . import regex_working_set as re

from ..rules.graveyard_card_targets import targeted_graveyard_cast_instruction_schema
from ..rules.source_references import matches_source_power_reference
from ..replacement.immutable import thaw_value
from ..rules.target_graveyard_flashback import (
    GRAVEYARD_FLASHBACK_MECHANIC, GRAVEYARD_FLASHBACK_SET_INSTRUCTION, GRAVEYARD_FLASHBACK_SET_MECHANIC,
    INSTRUCTION, TARGET_SCHEMA,
)
from ..targeted_graveyard_cast_model import (
    GRAVEYARD_CAST_MECHANIC,
    GRAVEYARD_CAST_OPERATION, paid_relative_cast_effect,
    any_type_paid_graveyard_cast_effect, owned_entry_instant_cast_effect,
    surveil_graveyard_cast_effects,
)

_SPEC = _json.loads(
    (_Path(__file__).resolve().parent / "specs" / "cdata_2.json").read_text(encoding="utf-8")
)["targeted_graveyard_cast_templates"]
_TEXTS = _SPEC["texts"]
_INSTRUCTION = re.compile(_SPEC["regexes"]["instruction"], re.IGNORECASE)
_SOURCE_POWER_INSTRUCTION = re.compile(_SPEC["regexes"]["source_power_instruction"], re.IGNORECASE)
_PAID_POWER_CAST_WITH_COUNTER = re.compile(
    r"You may cast target instant or sorcery card with mana value less than or equal to "
    r"(?:his|her|its|their|(?P<power_source>.+?)['’]s) power from your graveyard\. "
    r"If that spell would be put into your graveyard, exile it instead\. "
    r"If you cast a spell this way, put a \+1/\+1 counter on (?P<recipient>.+?)\.",
    re.IGNORECASE,
)
_SURVEIL_AND_CAST = re.compile(_SPEC["regexes"]["surveil_and_cast"], re.IGNORECASE)
_FLASHBACK_GRANT = re.compile(_SPEC["regexes"]["flashback_grant"], re.IGNORECASE)


def equipped_surveil_graveyard_cast_template(binding, body):
    if ((binding.event.value, binding.variant, binding.active_zone)
            == ("damage.dealt", "equipped_creature_combat_damage_a_player", "battlefield")
            and body == binding.body and _SURVEIL_AND_CAST.fullmatch(" ".join(body.split()))):
        return ("equipped-surveil-graveyard-cast-v1", surveil_graveyard_cast_effects(),
                None, ("surveil", GRAVEYARD_CAST_MECHANIC))
    return None


def relative_graveyard_cast_template(text, *, card_name):
    if not text.casefold().startswith("you may cast target "):
        return None
    normalized = " ".join(text.split())
    if paid := _PAID_POWER_CAST_WITH_COUNTER.fullmatch(normalized):
        if (not matches_source_power_reference(paid["recipient"], card_name)
                or paid["power_source"] and not matches_source_power_reference(paid["power_source"], card_name)):
            return None
        return ("attack-paid-relative-graveyard-cast-counter-v1", (paid_relative_cast_effect(),),
                targeted_graveyard_cast_instruction_schema("you"), (GRAVEYARD_CAST_MECHANIC, "cr-115-targets"))
    match = _SOURCE_POWER_INSTRUCTION.fullmatch(normalized)
    if match is None or not matches_source_power_reference(match["source"], card_name):
        return None
    return _cast_result("you", True)


def source_entry_paid_graveyard_cast_template(text):
    normalized = " ".join(text.casefold().split()).replace("\u2019", "'")
    if normalized == _TEXTS["opponent_spell_set"]:
        from ..rules.opponent_graveyard_trigger_return import opponent_spell_target_schema
        from ..targeted_graveyard_cast_model import opponent_cast_effect

        return ("entry-opponent-graveyard-spell-set-v1", (opponent_cast_effect(),),
                opponent_spell_target_schema(), (GRAVEYARD_CAST_MECHANIC, "cr-115-targets"))
    if normalized == _TEXTS["opponent_exile_cast"]:
        from ..rules.opponents_graveyards_exile_cast import MECHANIC, TARGET_INSTRUCTION, TARGET_TEMPLATE

        return (TARGET_TEMPLATE, (thaw_value(TARGET_INSTRUCTION),),
                targeted_graveyard_cast_instruction_schema("opponent"), (MECHANIC, "cr-115-targets"))
    if normalized != _TEXTS["any_paid_graveyard_cast"]:
        return None
    return ("source-entry-targeted-paid-graveyard-cast-v1", (any_type_paid_graveyard_cast_effect(),),
            targeted_graveyard_cast_instruction_schema("any"), (GRAVEYARD_CAST_MECHANIC, "cr-115-targets"))


def owned_trigger_cast_template(text):
    from ..native_rules import native
    native_owned_trigger_cast_scope = native.native_owned_trigger_cast_scope
    from ..targeted_graveyard_cast_model import (
        OWNED_TRIGGER_CAST_FIELD, owned_trigger_cast_schema,
    )

    scope = native_owned_trigger_cast_scope(text)
    if not scope:
        return None
    effect = {"op": GRAVEYARD_CAST_OPERATION, "player": "$controller", "card": "$target.0",
              "owner_relation": "you", "exile_on_graveyard": True, OWNED_TRIGGER_CAST_FIELD: scope}
    return ("trigger-free-owned-graveyard-cast-v1", (effect,), owned_trigger_cast_schema(scope),
            (GRAVEYARD_CAST_MECHANIC, "cr-115-targets"))


def targeted_graveyard_cast_template(text):
    if text.casefold().lstrip().startswith("you may cast target "):
        if triggered := owned_trigger_cast_template(text):
            return triggered
    if text.casefold().lstrip().startswith("you may cast target instant card from your graveyard"):
        from ..native_rules import native
        native_owned_entry_instant_cast_text = native.native_owned_entry_instant_cast_text

        if native_owned_entry_instant_cast_text(text):
            return ("entry-owned-instant-graveyard-cast-v1", (owned_entry_instant_cast_effect(),),
                    targeted_graveyard_cast_instruction_schema("you", owned_instant=True),
                    (GRAVEYARD_CAST_MECHANIC, "cr-115-targets"))
    match = _INSTRUCTION.fullmatch(" ".join(text.split()))
    if match is None:
        return None
    relation = "any" if match["owner"].casefold() == "a" else "opponent"
    rider = match["rider"]
    if relation == "any" and rider is not None and "their graveyard" in rider.casefold():
        return None
    return _cast_result(relation, rider is not None)


def targeted_graveyard_flashback_template(text):
    if _FLASHBACK_GRANT.fullmatch(" ".join(text.split())) is None:
        return None
    return ("target-graveyard-printed-price-flashback-v1", (thaw_value(INSTRUCTION),), thaw_value(TARGET_SCHEMA),
            (GRAVEYARD_FLASHBACK_MECHANIC, "cr-115-targets"))


def graveyard_flashback_set_template(text):
    if " ".join(text.casefold().split()) != _TEXTS["graveyard_flashback_set"]:
        return None
    return ("graveyard-spell-set-printed-price-flashback-v1",
            (thaw_value(GRAVEYARD_FLASHBACK_SET_INSTRUCTION),), None, (GRAVEYARD_FLASHBACK_SET_MECHANIC,))


def _cast_result(relation, exile_on_graveyard):
    return "targeted-resolving-graveyard-cast-v1", ({
        "op": GRAVEYARD_CAST_OPERATION, "player": "$controller", "card": "$target.0",
        "owner_relation": relation, "exile_on_graveyard": exile_on_graveyard,
    },), targeted_graveyard_cast_instruction_schema(relation), (GRAVEYARD_CAST_MECHANIC, "cr-115-targets")
