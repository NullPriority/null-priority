from __future__ import annotations

from dataclasses import dataclass
from . import regex_working_set as re
from .descriptor_template_common import descriptor_envelope
from typing import Any, Mapping


_CAPABILITY = "counter.placement.quantity_replacement"
_HANDLER_ID = "replacement.counter.quantity.v2"
_COUNTER_NAME_ANY = "counters"
_COUNTER_TARGET_GOBLIN = "goblin"
_COUNTER_TARGET_VEHICLE = "vehicle"
_SINGLE_SEAT_TEAM_PROFILES = frozenset(("traditional", "commander_duel", "commander_review"))
_TEAM_PERMANENT = "a permanent your team controls"
_TEAM_COUNTER_INCREMENT = (
    "if one or more counters would be put on a permanent your team controls, "
    "that many plus one of each of those kinds of counters are put on that permanent instead."
)
_CONTROLLER_COUNTER_DOUBLING_TEXT = (
    "if you would put one or more counters on a permanent or player, "
    "put twice that many of each of those kinds of counters on that permanent or player instead."
)


@dataclass(frozen=True, slots=True)
class CounterReplacementTarget:
    target_kinds: tuple[str, ...]
    target_controller_relation: str
    target_types_all: tuple[str, ...] = ()
    target_types_any: tuple[str, ...] = ()


_TARGETS = {
    "a permanent you control": CounterReplacementTarget(
        ("permanent",), "source_controller"
    ),
    "a creature you control": CounterReplacementTarget(
        ("permanent",), "source_controller", ("creature",)
    ),
    "an artifact you control": CounterReplacementTarget(
        ("permanent",), "source_controller", ("artifact",)
    ),
    "a creature": CounterReplacementTarget(
        ("permanent",), "any", ("creature",)
    ),
    "an artifact or creature you control": CounterReplacementTarget(
        ("permanent",),
        "source_controller",
        target_types_any=("artifact", "creature"),
    ),
    "a creature or vehicle you control": CounterReplacementTarget(
        ("permanent",),
        "source_controller",
        target_types_any=("creature", _COUNTER_TARGET_VEHICLE),
    ),
    "a creature, spacecraft, or planet you control": CounterReplacementTarget(
        ("permanent",),
        "source_controller",
        target_types_any=("creature", "planet", "spacecraft"),
    ),
    "an army, goblin, or orc you control": CounterReplacementTarget(
        ("permanent",),
        "source_controller",
        target_types_any=("army", _COUNTER_TARGET_GOBLIN, "orc"),
    ),
    "a permanent or player": CounterReplacementTarget(
        ("permanent", "player"), "any"
    ),
}


_MIXED_CONTROLLED_COUNTER_RECIPIENTS = re.compile(
    r"If you would put one or more counters on a creature or planeswalker you control or on yourself, "
    r"put that many plus one of each of those kinds of counters on that permanent or player instead\.",
    re.I,
)

_OPPONENT_HALVES = re.compile(
    r"If an opponent would put one or more counters on a permanent or player, "
    r"they put half that many of each of those kinds of counters on that permanent or player instead, rounded down\.",
    re.I,
)


_DIRECT = re.compile(
    r"^If (?P<actor>an effect|you) would put one or more "
    r"(?P<counters>counters|\+1/\+1 counters) on (?P<target>.+?), "
    r"(?:(?:it )?puts?) (?P<quantity>twice that many|that many plus one) "
    r"(?:of those counters|(?:of each of )?those kinds of counters|\+1/\+1 counters) on "
    r"(?:that permanent|that creature|that permanent or player|it) instead\.$",
    re.IGNORECASE,
)
_PASSIVE = re.compile(
    r"^If one or more (?P<counters>counters|\+1/\+1 counters|charge counters) would be put "
    r"on (?P<target>.+?), (?P<quantity>twice that many|that many plus one) "
    r"(?:(?:of each of )?those kinds of counters|(?P=counters)) "
    r"(?:are put on (?:that permanent|that creature|it)|are put on it) instead\.$",
    re.IGNORECASE,
)


def _descriptor(
    *,
    effect_scope: str,
    placing_player_relation: str,
    target: CounterReplacementTarget,
    counters: str,
    quantity: str,
) -> Mapping[str, Any]:
    multiplier = 2 if quantity.casefold() == "twice that many" else 1
    additional = {"twice that many": 0, "that many plus one": 1, "that many minus one": -1}[quantity.casefold()]
    return descriptor_envelope(
        _HANDLER_ID,
        "counter.place",
        schema_version=2,
        condition={
            "effect_scope": effect_scope,
            "placing_player_relation": placing_player_relation,
            "target_controller_relation": target.target_controller_relation,
            "target_kinds": list(target.target_kinds),
            "counter_names": (
                [] if counters.casefold() == _COUNTER_NAME_ANY else [counters.split()[0]]
            ),
            "target_types_all": list(target.target_types_all),
            "target_types_any": list(target.target_types_any),
        },
        modification={
            "multiplier": multiplier,
            "additional": additional,
        },
    )


def static_counter_quantity_replacement_handler(
    text: str, *, source_is_class: bool = False, capability_profile: str | None = None,
    source_name: str | None = None,
) -> tuple[str, Mapping[str, Any], str] | None:
    """Lower the closed ordinary counter-quantity replacement grammar."""

    normalized = " ".join(text.casefold().split())
    if source_is_class and normalized != _CONTROLLER_COUNTER_DOUBLING_TEXT:
        return None
    if source_name and "one or more +1/+1 counters would be put on " in normalized:
        from ..rules.source_references import SourceReferenceSpec
        from ..semantic_runtime.counter_replacements import ONLY_QUANTITY_REPLACEMENT_SOURCE_FIELD

        self_match = re.fullmatch(
            r"if one or more \+1/\+1 counters would be put on (?P<source>[^,]+), "
            r"that many plus one \+1/\+1 counters are put on it instead\.",
            normalized,
        )
        if self_match is not None and (
            self_match["source"] in {"this creature", "this permanent"}
            or SourceReferenceSpec(source_name).matches(self_match["source"])
        ):
            descriptor = _descriptor(
                effect_scope="any", placing_player_relation="any",
                target=_TARGETS["a creature you control"], counters="+1/+1 counters", quantity="that many plus one",
            )
            return ("static-self-counter-plus-one-v2",
                    {**descriptor, ONLY_QUANTITY_REPLACEMENT_SOURCE_FIELD: True}, _CAPABILITY)
    if "on another creature you control" in normalized:
        from ..native_rules import native
        native_other_controlled_creature_counter_increment = native.native_other_controlled_creature_counter_increment
        from ..semantic_runtime.counter_replacements import EXCLUDE_QUANTITY_REPLACEMENT_SOURCE_FIELD

        if native_other_controlled_creature_counter_increment(text):
            descriptor = _descriptor(effect_scope="any", placing_player_relation="any",
                target=_TARGETS["a creature you control"], counters="+1/+1 counters", quantity="that many plus one")
            return ("static-other-controlled-creature-counter-plus-one-v2",
                    {**descriptor, EXCLUDE_QUANTITY_REPLACEMENT_SOURCE_FIELD: True}, _CAPABILITY)
    if normalized == (
        "if you would get one or more counters, you get that many plus one "
        "of each of those kinds of counters instead."
    ):
        return (
            "static-controller-received-counter-plus-one-v2",
            _descriptor(
                effect_scope="any", placing_player_relation="any",
                target=CounterReplacementTarget(("player",), "source_controller"),
                counters="counters", quantity="that many plus one",
            ),
            _CAPABILITY,
        )
    if _MIXED_CONTROLLED_COUNTER_RECIPIENTS.fullmatch(text):
        from ..semantic_runtime.counter_replacements import (
            MIXED_CONTROLLED_COUNTER_RECIPIENT_CAPABILITY, MIXED_CONTROLLED_COUNTER_RECIPIENT_HANDLER_ID,
        )

        return (
            "static-mixed-controlled-counter-recipients-plus-one-v1",
            descriptor_envelope(MIXED_CONTROLLED_COUNTER_RECIPIENT_HANDLER_ID, "counter.place"),
            MIXED_CONTROLLED_COUNTER_RECIPIENT_CAPABILITY,
        )
    if normalized == (
        "if one or more -1/-1 counters would be put on a creature you control, "
        "that many -1/-1 counters minus one are put on it instead."
    ):
        return (
            "static-controlled-creature-negative-counter-minus-one-v2",
            _descriptor(
                effect_scope="any", placing_player_relation="any",
                target=_TARGETS["a creature you control"], counters="-1/-1 counters",
                quantity="that many minus one",
            ),
            _CAPABILITY,
        )
    if _OPPONENT_HALVES.fullmatch(text):
        from ..semantic_runtime.counter_replacements import OPPONENT_COUNTER_HALVING_HANDLER_ID

        return (
            "static-opponent-counter-halving-v1",
            descriptor_envelope(OPPONENT_COUNTER_HALVING_HANDLER_ID, "counter.place"),
            _CAPABILITY,
        )
    match = _DIRECT.fullmatch(text)
    if match is not None:
        actor = match.group("actor").casefold()
        target = _TARGETS.get(match.group("target").casefold())
        if target is None:
            return None
        return (
            "class-controller-counter-doubling-v1" if source_is_class else "static-counter-quantity-replacement-v2",
            _descriptor(
                effect_scope=("effect_only" if actor == "an effect" else "any"),
                placing_player_relation=(
                    "any" if actor == "an effect" else "source_controller"
                ),
                target=target,
                counters=match.group(_COUNTER_NAME_ANY),
                quantity=match.group("quantity"),
            ),
            _CAPABILITY,
        )
    match = _PASSIVE.fullmatch(text)
    if match is None:
        return None
    target_text = match.group("target").casefold()
    grouped = target_text == _TEAM_PERMANENT
    if grouped:
        if capability_profile not in _SINGLE_SEAT_TEAM_PROFILES or normalized != _TEAM_COUNTER_INCREMENT:
            return None
        target_text = "a permanent you control"
    target = _TARGETS.get(target_text)
    if target is None:
        return None
    descriptor = _descriptor(
        effect_scope="any", placing_player_relation="any", target=target,
        counters=match.group(_COUNTER_NAME_ANY), quantity=match.group("quantity"),
    )
    if grouped:
        from ..replacement.model import COUNTER_INSTRUCTION_ORDER_FIELD

        descriptor = {**descriptor, COUNTER_INSTRUCTION_ORDER_FIELD: 1}
    return "static-counter-quantity-replacement-v2", descriptor, _CAPABILITY


__all__ = ["static_counter_quantity_replacement_handler"]
