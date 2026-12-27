from __future__ import annotations

"""Fixed scheduled skips with explicit recipient and occurrence scope."""

from . import regex_working_set as re

from ..turn_skip_model import (
    MAX_PRINTED_SKIP_COUNT, TURN_SKIP_MECHANIC, TURN_SKIP_OPERATION,
    TARGET_PLAYER_UNTAP_SKIP_TAP_MECHANIC, TargetPlayerUntapSkipTapSpec,
    TurnBoundary, TurnSkipScope, TurnSkipSpec,
)
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number


_SUBJECT = re.compile(
    r"(?P<subject>You skip|Skip|Target player skips|Target opponent skips"
    r"|Each opponent skips) (?P<body>.+?)\.?",
    re.IGNORECASE,
)
_TURN_COUNT = re.compile(rf"next (?:(?P<count>{FIXED_COUNT_PATTERN}) )?turn(?P<plural>s)?", re.I)
_STEP = re.compile(r"next (?P<step>untap|upkeep|draw) step", re.I)


def _skip_spec(body: str) -> TurnSkipSpec | None:
    if match := _TURN_COUNT.fullmatch(body):
        count = fixed_number(match["count"]) if match["count"] else 1
        if not 1 <= count <= MAX_PRINTED_SKIP_COUNT or bool(match["plural"]) != (count != 1):
            return None
        return TurnSkipSpec(TurnBoundary.TURN, count=count)
    if match := _STEP.fullmatch(body):
        return TurnSkipSpec(TurnBoundary(match["step"].casefold()))
    scopes = {
        "next combat phase": TurnSkipScope.NEXT,
        "next combat phase this turn": TurnSkipScope.THIS_TURN,
    }
    scope = scopes.get(body.casefold())
    return TurnSkipSpec(TurnBoundary.COMBAT, scope) if scope is not None else None


def scheduled_turn_skip_effect_template(text: str):
    match = _SUBJECT.fullmatch(" ".join(text.strip().split()))
    if match is None:
        return None
    body, subject = match["body"].casefold(), match["subject"].casefold()
    possessive = "your" if subject in {"you skip", "skip"} else "their"
    if body == f"all combat phases of {possessive} next turn":
        spec = TurnSkipSpec(TurnBoundary.COMBAT, TurnSkipScope.ALL_OF_NEXT_TURN)
    elif body.startswith(f"{possessive} "):
        spec = _skip_spec(body.removeprefix(f"{possessive} "))
    else:
        return None
    if spec is None:
        return None
    targeted = subject.startswith("target ")
    effect = {"op": TURN_SKIP_OPERATION, "spec": spec.to_dict()}
    schema = None
    if targeted:
        schema = {"zones": ["player"], "categories": ["player"], "count": 1,
                  "player_relation": "opponent" if subject == "target opponent skips" else "any"}
        effect["player"] = "$target.0"
    elif subject == "each opponent skips":
        effect["players"] = "opponents"
    else:
        effect["player"] = "$controller"
    mechanics = (TURN_SKIP_MECHANIC, *(("cr-115-targets",) if targeted else ()))
    return "fixed-scheduled-turn-skip-v1", (effect,), schema, mechanics


_SELF_DESTROY_THEN_SKIP = re.compile(
    r"Destroy this (?P<noun>permanent|artifact|creature|enchantment|land|planeswalker)\. "
    r"(?P<skip>You skip .+\.)",
    re.IGNORECASE,
)


def self_destroy_then_turn_skip_template(text: str, *, type_line: str):
    """Compile 'Destroy this <type>. You skip <boundary>.' using source incarnation."""
    normalized = " ".join(text.strip().split())
    match = _SELF_DESTROY_THEN_SKIP.fullmatch(normalized)
    if match is None:
        return None
    noun = match["noun"].casefold()
    source_types = set(type_line.casefold().partition("—")[0].split())
    if noun != "permanent" and noun not in source_types:
        return None
    compiled_skip = scheduled_turn_skip_effect_template(match["skip"])
    if compiled_skip is None:
        return None
    _, (skip_effect,), skip_target_schema, skip_mechanics = compiled_skip
    if skip_target_schema is not None or skip_effect.get("player") != "$controller":
        return None
    return (
        "self-destroy-then-scheduled-turn-skip-v1",
        ({"op": "destroy", "card": "$source.zone_object"}, skip_effect),
        None,
        ("destroy", *skip_mechanics),
    )


def resolving_skip_spell_effects(text: str):
    """Produce arbiter resolution instructions without admitting a card descriptor."""
    from ..turn_skip_model import decode_resolving_turn_skip

    text = " ".join(text.split())
    prefix = "Target player skips their next turn. That player skips "
    mixed = text.casefold().startswith(prefix.casefold())
    if mixed:
        text = "Target player skips " + text[len(prefix):]
    match = re.fullmatch(
        rf"(?P<skip>Skip your next turn|Target player skips their next turn), "
        rf"then (?P<verb>lose|loses) (?P<amount>{FIXED_COUNT_PATTERN}) life\.?",
        " ".join(text.split()), re.I,
    )
    if match is None:
        return None
    _, (effect,), targets, _ = scheduled_turn_skip_effect_template(match["skip"])
    if match["verb"].casefold() != ("loses" if targets else "lose"):
        return None
    rider = {**effect, "then_lose_life": fixed_number(match["amount"].casefold())}
    try:
        decode_resolving_turn_skip(rider)
    except ValueError:
        return None
    return (effect, rider) if mixed else (rider,)


def target_player_untap_skip_tap_template(text: str):
    match = re.fullmatch(
        r"Target player skips their next untap step\. Tap up to "
        rf"(?P<count>{FIXED_COUNT_PATTERN}) target permanents that player controls\.?",
        " ".join(text.split()), re.IGNORECASE,
    )
    if match is None:
        return None
    maximum = fixed_number(match["count"])
    if not 1 <= maximum <= 6:
        return None
    from .fixed_homogeneous_target_sets import FIXED_HOMOGENEOUS_TARGET_SET_MECHANIC

    spec = TargetPlayerUntapSkipTapSpec(maximum)
    return ("target-player-untap-skip-and-tap-v1", spec.effects(), spec.target_schema(),
            (TARGET_PLAYER_UNTAP_SKIP_TAP_MECHANIC, TURN_SKIP_MECHANIC,
             FIXED_HOMOGENEOUS_TARGET_SET_MECHANIC, "tap-and-untap", "cr-115-targets"))


def opponent_upkeep_skip_result(binding, body: str):
    """The upkeep participant chooses on resolution, with no announced target."""
    if (binding.variant != "each_opponent_upkeep" or binding.event.value != "step.begin"
            or binding.active_zone != "battlefield" or body != binding.body
            or binding.public_state_condition is not None
            or " ".join(body.casefold().split()) != (
                "that player chooses draw step, main phase, or combat phase. "
                "the player skips each instance of the chosen step or phase this turn."
            )):
        return None
    from ..replacement.immutable import FrozenMap
    from ..rules.condition_schema_common import opponent_step_condition
    from ..turn_skip_model import upkeep_skip_choice

    if FrozenMap(binding.event_condition or {}) != FrozenMap(opponent_step_condition("upkeep")):
        return None
    return ("opponent-upkeep-boundary-choice-v1", (upkeep_skip_choice(),), None, (TURN_SKIP_MECHANIC,)), True


def damage_player_turn_skip_result(binding, body: str):
    match = re.fullmatch(r"(?:That player skips|They skip) (?P<body>their .+)", body, re.I)
    if match is None:
        return None
    from .event_player_results import _event_player

    if _event_player(binding, "that player") != "$context.target":
        return None
    compiled = scheduled_turn_skip_effect_template(f"Target player skips {match['body']}")
    if compiled is None:
        return None
    effect, = compiled[1]
    return ("fixed-damage-player-turn-skip-v1", ({**effect, "player": "$context.target"},),
            None, (TURN_SKIP_MECHANIC,)), False
