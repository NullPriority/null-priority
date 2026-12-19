"""Optional sacrifice-another-creature on self-attack for combat-retained red mana."""
from __future__ import annotations

import re

from ..fixed_effect_payment import FixedEffectPaymentSpec
from ..object_predicate import ObjectQuerySpec
from ..optional_sacrifice_stat_model import RESOLUTION_PAID_STAT_CAPABILITY, ResolutionPaidCreatureStatSpec
from .optional_sacrifice_stats import OPTIONAL_SACRIFICE_STAT_MECHANIC
from ..replacement.immutable import FrozenMap, thaw_value
from ..scalar_effect_amount_model import PaidCreatureStatSnapshot

ACTION = "attack_sacrifice_combat_mana"
SCHEMA_VERSION = 42
TEMPLATE_ID = "attack-sacrifice-combat-retained-red-mana-v1"
MECHANIC = OPTIONAL_SACRIFICE_STAT_MECHANIC
ATTACK_CONDITION = {"field": "card", "op": "eq", "value": "$source.ref"}
DEPS = (
    "trigger.event.normalized_self_attack",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "effect.choice.optional_fixed_mana_payment",
    "choice.affected_player.fixed_sacrifice",
    "zone.change.destination_replacement",
    RESOLUTION_PAID_STAT_CAPABILITY,
    "mana.production.fixed_resolution",
    "mana.production.player_attack_combat_retained",
)
_BODY_RE = re.compile(
    r"You may sacrifice another creature\. "
    r"If you do, add an amount of \{R\} equal to the sacrificed creature['’]s power\. "
    r"Until end of combat, you don['’]t lose this mana as steps end\.?",
    re.I,
)
_STAT = ResolutionPaidCreatureStatSpec("power")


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
        binding.event.value != "creature.attacks"
        or getattr(binding, "variant", None) != "source_attacks"
        or binding.active_zone != "battlefield"
        or thaw_value(binding.event_condition) != ATTACK_CONDITION
    ):
        return None
    if _BODY_RE.fullmatch(" ".join(body.strip().split())) is None:
        return None
    return (TEMPLATE_ID, effects(), None, (MECHANIC,)), True


def dependencies(program) -> tuple[str, ...]:
    if not any(isinstance(e, dict) or hasattr(e, "get") and e.get("action") == ACTION for e in program.effects):
        return ()
    if not any(e.get("action") == ACTION for e in program.effects):
        return ()
    if (
        not closed(program.effects)
        or program.event != "creature.attacks"
        or program.active_zone != "battlefield"
        or program.handlers
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.trigger_limit is not None
        or "intervening_condition" in program.coverage
        or thaw_value(program.event_condition) != ATTACK_CONDITION
    ):
        raise ValueError("Attack sacrifice combat mana requires its original self-attack trigger")
    return DEPS


def is_closed_program(program) -> bool:
    try:
        required = dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def _payment_spec(actor: str) -> FixedEffectPaymentSpec:
    return FixedEffectPaymentSpec(
        "sacrifice",
        predicate=ObjectQuerySpec(
            zones=("battlefield",),
            controller=actor,
            types_all=("creature",),
        ),
    )


def _exclude_source_filter(source_ref: str | None):
    if source_ref is None:
        return None
    return lambda row: row.ref != source_ref


def _validate_wrapper(effect, actor: str, *, resumed: bool):
    from ..semantic_choices.model import SemanticChoiceError

    extra = {"_choice_actor", "_legal_objects", "_stack_label"} if resumed else set()
    if (
        not isinstance(actor, str)
        or not extra <= set(effect)
        or FrozenMap({k: v for k, v in effect.items() if k not in extra}) != FrozenMap(effects(actor)[0])
    ):
        raise SemanticChoiceError("Expected attack-sacrifice combat mana payment wrapper")


def prepare(effect, context):
    from ..semantic_choices.fixed_effect_payment import prepare_fixed_payment_cost
    from ..semantic_choices.model import SemanticChoiceError

    if context.actor != context.stack_controller or context.actor not in context.query.active_seats:
        raise SemanticChoiceError("Attack-sacrifice combat mana lost its controller")
    _validate_wrapper(effect, context.actor, resumed=False)
    spec = _payment_spec(context.actor)
    return prepare_fixed_payment_cost(
        spec, effect, context, object_filter=_exclude_source_filter(context.source_ref)
    )


def complete(continuation, response, query):
    from ..semantic_choices.fixed_effect_payment import complete_fixed_payment_cost
    from ..semantic_choices.model import SemanticChoiceCompletion, SemanticChoiceError

    effect = continuation.effect
    actor = effect.get("_choice_actor")
    if actor != continuation.semantic_frame.controller or actor not in query.active_seats:
        raise SemanticChoiceError("Attack-sacrifice combat mana continuation lost its controller")
    _validate_wrapper(effect, actor, resumed=True)
    source_ref = getattr(continuation.semantic_frame, "source_card_ref", None) or getattr(
        continuation.semantic_frame, "source_ref", None
    )
    spec = _payment_spec(actor)
    paid = complete_fixed_payment_cost(
        spec, effect, response, query, object_filter=_exclude_source_filter(source_ref)
    )
    if not paid.intents:
        return paid
    ref, = response["cards"]
    row = query.object(ref, zones=("battlefield",))
    legal = {r["ref"]: r["logical_object_id"] for r in effect["_legal_objects"]}
    if row is None or row.logical_object_id != legal.get(ref):
        raise SemanticChoiceError("Sacrificed creature changed incarnation before mana commitment")
    if source_ref is not None and ref == source_ref:
        raise SemanticChoiceError("Attack-sacrifice combat mana cannot sacrifice its own source")
    try:
        snapshot = PaidCreatureStatSnapshot(row.logical_object_id, row.effective_power, row.effective_toughness)
        amount = _STAT.amount(snapshot)
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    if amount <= 0:
        return SemanticChoiceCompletion(intents=paid.intents, prepend_effects=())
    mana = FrozenMap({
        "op": "mana",
        "player": actor,
        "color": "R",
        "amount": amount,
        "retain_until": "end_of_combat",
        "source": source_ref or "",
    })
    return SemanticChoiceCompletion(intents=paid.intents, prepend_effects=(mana,))
