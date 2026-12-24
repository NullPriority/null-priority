"""ETB discard two, draw two, create 1/1 red Elemental per nonland discarded this way."""
from __future__ import annotations

import re

from ..replacement.immutable import FrozenMap, thaw_value

ACTION = "etb_discard_draw_nonland_tokens"
SCHEMA_VERSION = 43
TEMPLATE_ID = "etb-discard-two-draw-two-nonland-elementals-v1"
MECHANIC = "etb-discard-two-draw-two-nonland-elementals"
CAPABILITY = "trigger.etb.discard_two_draw_two_nonland_elementals"
ELEMENTAL_TOKEN_TEMPLATE = {
    "op": "create_token",
    "controller": "$controller",
    "name": "Elemental Token",
    "quantity": 1,
    "characteristics": {
        "type_line": "Token Creature — Elemental",
        "literal_token_name_version": 1,
        "colors": ["R"],
        "power": "1",
        "toughness": "1",
    },
}
DEPS = (
    CAPABILITY,
    "trigger.event.normalized_zone_change",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "zone.draw.library_to_hand",
    "token.creation.fixed_definition",
    "zone.change.destination_replacement",
)
_BODY_RE = re.compile(
    r"discard two cards, then draw two cards\. "
    r"for each nonland card discarded this way, create a 1/1 red elemental creature token\.?",
    re.I,
)
_SELF_ENTER_CONDITION = None
_LINE_RE = re.compile(
    r"When (?P<subject>.+?) enters, "
    r"discard two cards, then draw two cards\. "
    r"for each nonland card discarded this way, create a 1/1 red elemental creature token\.?",
    re.I,
)


def matches_line(material: str, *, card_name: str) -> bool:
    from .source_references import SourceReferenceSpec

    match = _LINE_RE.fullmatch(" ".join(material.split()))
    if match is None:
        return False
    subject = match["subject"].casefold()
    return subject == "this creature" or bool(card_name and SourceReferenceSpec(card_name).matches(match["subject"]))


def effects(player: str = "$controller") -> tuple[dict, ...]:
    return (
        {
            "op": "offer_optional_mana_payment",
            "schema_version": SCHEMA_VERSION,
            "action": ACTION,
            "player": player,
        },
    )


def closed(values) -> bool:
    return len(values) == 1 and FrozenMap(values[0]) == FrozenMap(effects()[0])


def compile_result(binding, body: str):
    if (
        binding.event.value not in ("permanent.enter", "creature.enter")
        or binding.active_zone != "battlefield"
        or thaw_value(binding.event_condition) != _SELF_ENTER_CONDITION
    ):
        return None
    if _BODY_RE.fullmatch(" ".join(body.strip().split())) is None:
        return None
    return (TEMPLATE_ID, effects(), None, (MECHANIC,)), True


def dependencies(program) -> tuple[str, ...]:
    if not any(isinstance(e, (dict, FrozenMap)) and e.get("action") == ACTION for e in program.effects):
        return ()
    if (
        not closed(program.effects)
        or program.event != "permanent.enter.self"
        or program.active_zone != "battlefield"
        or program.handlers
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.trigger_limit is not None
        or "intervening_condition" in program.coverage
        or program.event_condition is not None
    ):
        raise ValueError("Seasoned Pyromancer ETB requires its original self-ETB trigger")
    return DEPS


def is_closed_program(program) -> bool:
    try:
        required = dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def _private_cards(rows):
    return tuple(
        FrozenMap({
            "ref": row.ref,
            "name": row.name,
            "types": list(row.types),
        })
        for row in rows
    )


def _validate_wrapper(effect, actor: str, *, resumed: bool):
    from ..semantic_choices.model import SemanticChoiceError

    extra = {"_choice_actor", "_legal_refs", "_required_count", "_stack_label"} if resumed else set()
    if (
        not isinstance(actor, str)
        or not extra <= set(effect)
        or FrozenMap({k: v for k, v in effect.items() if k not in extra}) != FrozenMap(effects(actor)[0])
    ):
        raise SemanticChoiceError("Expected Seasoned Pyromancer discard/draw/token wrapper")


def prepare(effect, context):
    from ..semantic_choices.model import (
        AutoContinue,
        ObjectChoice,
        SemanticChoiceError,
        SemanticChoicePreparation,
        SemanticChoiceRequest,
    )

    if context.actor != context.stack_controller or context.actor not in context.query.active_seats:
        raise SemanticChoiceError("Discard/draw/token trigger lost its controller")
    _validate_wrapper(effect, context.actor, resumed=False)
    rows = tuple(sorted(context.query.objects(zones=("hand",), owner=context.actor), key=lambda row: row.ref))
    draw_two = FrozenMap({
        "op": "draw",
        "player": context.actor,
        "count": 2,
        "private": True,
        "reason": context.stack_label,
    })
    if not rows:
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(effect),
            auto_continue=AutoContinue(reason="no cards in hand to discard", prepend_effects=(draw_two,)),
        )
    required = min(2, len(rows))
    refs = tuple(row.ref for row in rows)
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt=f"Discard {required} card(s), then draw two cards and create a 1/1 red Elemental token for each nonland discarded.",
            choice=ObjectChoice(
                field_name="cards",
                legal_refs=refs,
                zones=("hand",),
                minimum=required,
                maximum=required,
                optional=False,
                visibility="actor_private",
                owner_relation="actor",
            ),
            public_context=FrozenMap({
                "stack": context.stack_ref,
                "operation": ACTION,
                "cards": _private_cards(rows),
            }),
        ),
        continuation_effect=FrozenMap({
            **dict(effect),
            "_choice_actor": context.actor,
            "_legal_refs": refs,
            "_required_count": required,
            "_stack_label": context.stack_label,
        }),
    )


def complete(continuation, response, query):
    from ..semantic_runtime.zone_move_intent import MoveObjectsSimultaneouslyIntent
    from ..semantic_choices.model import SemanticChoiceCompletion, SemanticChoiceError
    from ..zone_transitions import ZoneTransitionKind

    effect = continuation.effect
    actor = effect.get("_choice_actor")
    if actor != continuation.semantic_frame.controller or actor not in query.active_seats:
        raise SemanticChoiceError("Discard/draw/token continuation lost its controller")
    _validate_wrapper(effect, actor, resumed=True)
    required = int(effect["_required_count"])
    legal = {str(v) for v in effect["_legal_refs"]}
    raw_cards = response.get("cards", ())
    if not isinstance(raw_cards, (list, tuple)) or any(type(v) is not str for v in raw_cards):
        raise SemanticChoiceError("Discard selection must be card refs")
    selected = tuple(raw_cards)
    if len(selected) != len(set(selected)) or len(selected) != required or any(ref not in legal for ref in selected):
        raise SemanticChoiceError(f"Choose exactly {required} distinct card(s) to discard")
    nonland_count = 0
    for ref in selected:
        row = query.object(ref, zones=("hand",))
        if row is None:
            raise SemanticChoiceError("A selected hand card is no longer available")
        if "land" not in {str(t).casefold() for t in row.types}:
            nonland_count += 1
    intents = (
        MoveObjectsSimultaneouslyIntent(
            actor=actor,
            object_refs=selected,
            expected_zones=("hand",),
            destination="graveyard",
            reason=str(effect["_stack_label"]),
            transition_kind=ZoneTransitionKind.DISCARD,
            owned_only=True,
            discard_effect_origin=getattr(query, "discard_effect_origin", None),
        ),
    )
    prepend = [
        FrozenMap({
            "op": "draw",
            "player": actor,
            "count": 2,
            "private": True,
            "reason": str(effect["_stack_label"]),
        }),
    ]
    if nonland_count > 0:
        prepend.append(FrozenMap({
            **ELEMENTAL_TOKEN_TEMPLATE,
            "controller": actor,
            "quantity": nonland_count,
        }))
    return SemanticChoiceCompletion(intents=intents, prepend_effects=tuple(prepend))
