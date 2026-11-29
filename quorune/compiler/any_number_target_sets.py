from __future__ import annotations

"""Unrestricted cardinality over complete existing homogeneous result owners."""

from . import regex_working_set as re
from copy import deepcopy

from ..query_effect_amount_model import CONTROLLER_MAXIMUM_PERMANENT_MANA_AMOUNT
from ..target_cardinality import (
    AnnouncedTargetCardinality, SELECTED_PLAYER_RESULT_LAYOUTS,
    SELECTED_PLAYER_RESULT_MECHANIC, selected_target_count_descriptor,
)
from .affected_player_sacrifice_templates import fixed_affected_player_sacrifice_effect_template
from .draw_templates import fixed_draw_effect_template
from .fixed_resolution_mana import fixed_resolution_mana_effect_template
from .fixed_homogeneous_target_sets import fixed_homogeneous_target_set_effect_template
from .target_characteristic_sets import target_characteristic_set_template

ANY_NUMBER_TARGET_MECHANIC = "any-number-target-set"

_OPPONENT_CREATURE_TOKENS = re.compile(
    r"Choose any number of target opponents\. Create X (?P<definition>.+?) creature tokens, "
    r"where X is the number of creatures those opponents control\.",
    re.IGNORECASE,
)


def _opponent_creature_token_template(text):
    from .token_templates import fixed_token_creation_effect_template
    from ..rules.selected_opponent_creature_tokens import (
        counted_opponent_creature_tokens, opponent_creature_token_dependencies,
    )

    match = _OPPONENT_CREATURE_TOKENS.fullmatch(text)
    if match is None:
        return None
    prototype = fixed_token_creation_effect_template(f"Create a {match['definition']} creature token.")
    if prototype is None:
        return None
    effect, schema = counted_opponent_creature_tokens(prototype.effect)
    if not opponent_creature_token_dependencies((effect,), schema):
        return None
    return ("selected-opponent-creature-count-tokens-v1", (effect,), schema,
            (ANY_NUMBER_TARGET_MECHANIC, "cr-115-targets", *prototype.mechanics))



def any_number_target_set_template(text):
    from .fixed_control_templates import targeted_control_set_template

    if control := targeted_control_set_template(text):
        return control
    phasing = re.fullmatch(
        r"any number of (?P<subject>target nonland permanents you control|"
        r"other target creatures you control) phase out\.?",
        " ".join(text.strip().split()), flags=re.I,
    )
    if phasing is not None:
        from ..phasing_model import PHASE_OUT_MECHANIC, any_number_phase_out_effect, any_number_phase_out_schema

        schema = any_number_phase_out_schema(other_creatures=phasing["subject"].casefold().startswith("other"))
        return ("any-number-permanents-phase-out-v1", (any_number_phase_out_effect(),), schema,
                (PHASE_OUT_MECHANIC, ANY_NUMBER_TARGET_MECHANIC, "cr-115-targets"))
    if len(re.findall(r"\bany number of (?:other )?target\b", text, re.I)) != 1:
        return None
    prototype = re.sub(r"\bany number of (?P<other>other )?target\b",
        lambda match: "up to one " + (match["other"] or "") + "target", text, flags=re.I)
    template = fixed_homogeneous_target_set_effect_template(prototype)
    compiled = template.compiled() if template is not None else target_characteristic_set_template(prototype)
    if compiled is None or len(compiled[1]) != 1:
        return None
    effect = deepcopy(dict(compiled[1][0]))
    schema = deepcopy(dict(compiled[2]))
    if schema.pop("up_to", None) != 1 or effect.get("maximum_targets") != 1:
        return None
    schema["count_parameter"] = AnnouncedTargetCardinality(
        selection="up_to", parameter="any_number", schema_version=2).to_dict()
    effect.update(maximum_targets=selected_target_count_descriptor(), announced_target_count=True)
    return (compiled[0] + "-any-number-v1", (effect,), schema,
        tuple(dict.fromkeys((*compiled[3], ANY_NUMBER_TARGET_MECHANIC))))


_PLAYER_RESULT = re.compile(
    r"(?:(?P<prefix>Destroy all creatures), then )?Any number of target "
    r"(?P<subject>players|opponents) each (?P<body>.+?)\.?",
    re.IGNORECASE,
)
_SACRIFICE_MANA_DRAW = re.compile(
    r"(lose 2 life) and sacrifice a creature of their choice\. "
    r"You add \{B\}\{B\} and draw a card",
    re.IGNORECASE,
)
_SHARED_AMOUNT = re.compile(
    r"(?P<result>gain life|discard a number of cards) equal to "
    r"the greatest mana value among permanents you control",
    re.IGNORECASE,
)


def _selected_player_leaf(clause, compile_independent):
    if clause.casefold() == "mill cards equal to the number of cards in their graveyard":
        from ..selected_graveyard_mill_count import SelectedGraveyardMillCount

        return {"op": "mill", "players": "$targets", "count": SelectedGraveyardMillCount().to_dict()}, ("mill",)
    verbs = {"mill": "mills", "gain": "gains", "lose": "loses", "discard": "discards"}
    shared = _SHARED_AMOUNT.fullmatch(clause)
    if shared is not None:
        field = "delta" if shared["result"].casefold() == "gain life" else "count"
        clause = "gain 1 life" if field == "delta" else "discard a card"
    verb, _, rest = clause.partition(" ")
    if verb.casefold() == "draw":
        compiled = fixed_draw_effect_template(f"Each player draws {rest.rstrip('.')}.")
        if compiled is None or compiled[2] is not None or len(compiled[1]) != 1:
            return None
        draw = compiled[1][0]
        if draw.get("op") != "draw_each_player":
            return None
        return {**draw, "players": "$targets"}, compiled[3]
    plural = verbs.get(verb.casefold())
    if plural is None:
        return None
    compiled = compile_independent(f"Target player {plural} {rest.rstrip('.')}.")
    if compiled[0] is None or len(compiled[1]) != 1 or (compiled[2] or {}).get("count") != 1:
        return None
    effect = dict(compiled[1][0])
    if effect.get("op") in {"mill", "life", "lose_life"}:
        if effect.pop("player", None) != "$target.0":
            return None
    elif effect.get("op") == "choose_cards_apnap":
        if effect.pop("target", None) != "$target.0" or effect.get("players") != ["$target.0"]:
            return None
    elif effect.get("op") != "discard_whole_hands" or effect.get("players") != ["$target.0"]:
        return None
    if shared is not None:
        effect[field] = CONTROLLER_MAXIMUM_PERMANENT_MANA_AMOUNT.to_dict()
    return {**effect, "players": "$targets"}, compiled[3]


def any_number_player_result_template(text, *, compile_independent):
    normalized = " ".join(text.strip().split())
    if token_result := _opponent_creature_token_template(normalized):
        return token_result
    match = _PLAYER_RESULT.fullmatch(normalized)
    if match is None:
        return None
    body = match["body"]
    effects = []
    mechanics = [ANY_NUMBER_TARGET_MECHANIC, SELECTED_PLAYER_RESULT_MECHANIC, "cr-115-targets"]
    if match["prefix"]:
        prefix = compile_independent(match["prefix"] + ".")
        if prefix[0] is None or prefix[2] is not None or len(prefix[1]) != 1:
            return None
        effects.extend(prefix[1])
        mechanics.extend(prefix[3])
    mill_loss = re.fullmatch(r"(mill .+?) and (lose .+)", body, re.IGNORECASE)
    discard_draw = re.fullmatch(r"(discard their hands), then (draw .+)", body, re.IGNORECASE)
    sacrifice_mana_draw = None
    if match["prefix"] is None and match["subject"].casefold() == "players":
        sacrifice_mana_draw = _SACRIFICE_MANA_DRAW.fullmatch(body)
    composition = mill_loss or discard_draw or sacrifice_mana_draw
    clauses = composition.groups() if composition else (body,)
    for clause in clauses:
        selected = _selected_player_leaf(clause, compile_independent)
        if selected is None:
            return None
        effect, covered = selected
        effects.append(effect)
        mechanics.extend(covered)
    if sacrifice_mana_draw is not None:
        sacrifice = fixed_affected_player_sacrifice_effect_template("Target player sacrifices a creature.")
        if sacrifice is None:
            return None
        selected = dict(sacrifice.effects[0])
        del selected["target"]
        effects.append({**selected, "players": "$targets"})
        mechanics.extend(sacrifice.mechanics)
        for compiled in (fixed_resolution_mana_effect_template("Add {B}{B}."),
                         fixed_draw_effect_template("Draw a card.")):
            if compiled is None:
                return None
            effects.extend(compiled[1])
            mechanics.extend(compiled[3])
    operations = tuple(effect["op"] for effect in effects)
    if operations not in SELECTED_PLAYER_RESULT_LAYOUTS:
        return None
    schema = {"zones": ["player"], "categories": ["player"],
              "player_relation": "opponent" if match["subject"].casefold() == "opponents" else "any",
              "count_parameter": AnnouncedTargetCardinality(
                  selection="up_to", parameter="any_number", schema_version=2).to_dict()}
    return "selected-player-result-set-v1", tuple(effects), schema, tuple(dict.fromkeys(mechanics))
