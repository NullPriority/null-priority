"""Bind optional own-library access to one committed, controlled noncombat hit."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..impulse_access_model import CONTROLLED_NONCOMBAT_IMPULSE_VERSION, ImpulseAccessDuration
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects


EVENT = "damage.dealt"
VARIANT = "controlled_noncombat_player_impulse"
CAPABILITY = "zone.impulse_access.controlled_noncombat_damage"
RECEIPT = "controlled_noncombat_impulse_receipt"
COUNT_FIELD = "controlled_noncombat_impulse_amount"
COUNT_REFERENCE = "$context." + COUNT_FIELD
TEMPLATE = "controlled-noncombat-damage-optional-impulse-v1"
CONDITION = FrozenMap({"all": (
    {"field": "source_controller", "op": "eq", "value": "$source.controller"},
    {"field": "target_kind", "op": "eq", "value": "player"},
    {"field": "target", "op": "ne", "value": "$source.controller"},
    {"field": "combat", "op": "falsy", "value": True},
)})
DEPENDENCIES = (
    CAPABILITY, "zone.impulse_access.fixed", "zone.change.destination_replacement",
    "effect.choice.optional_fixed", "trigger.event.normalized_damage", "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)


def _leaf(*, player="$controller", count=COUNT_REFERENCE):
    return {
        "op": "fixed_impulse_access", "schema_version": CONTROLLED_NONCOMBAT_IMPULSE_VERSION,
        "player": player, "count": count, "duration": ImpulseAccessDuration.END_OF_TURN.value,
    }


def optional_effect():
    return {"op": "offer_optional_effect", "player": "$controller", "effects": [_leaf()]}


def uses_leaf(effect):
    return (isinstance(effect, Mapping) and effect.get("op") == "fixed_impulse_access"
            and (effect.get("schema_version") == CONTROLLED_NONCOMBAT_IMPULSE_VERSION
                 or effect.get("count") == COUNT_REFERENCE))


def validate_leaf(effect, *, actor=None):
    if not uses_leaf(effect) or type(effect.get("schema_version")) is not int:
        raise ValueError("Noncombat damage impulse access needs its exact version")
    count = effect.get("count")
    if actor is not None and (type(count) is not int or count <= 0 or type(actor) is not str
                              or not actor or actor.startswith("$")):
        raise ValueError("Noncombat damage impulse access requires the bound controller and positive committed amount")
    expected = _leaf() if actor is None else _leaf(player=actor, count=count)
    if FrozenMap(effect) != FrozenMap(expected):
        raise ValueError("Noncombat damage impulse access cannot change its supplier, amount or duration")
    return count


def program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not any(uses_leaf(leaf) for leaf in nested_effects(
                (program.effects, program.handlers, program.target_schema, program.cost_schema),
            ))):
        return ()
    if ((program.event, program.active_zone) != (EVENT, "battlefield")
            or not program.ability_id.startswith("trigger:") or program.handlers or program.target_schema is not None
            or program.cost_schema is not None or program.trigger_limit is not None or program.destination is not None
            or FrozenMap(program.event_condition or {}) != CONDITION
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or "one_or_more_event_batch" in program.coverage
            or len(program.effects) != 1 or FrozenMap(program.effects[0]) != FrozenMap(optional_effect())):
        raise ValueError("Noncombat damage impulse access requires one exact original controller damage subscription and optional result")
    validate_leaf(program.effects[0]["effects"][0])
    return DEPENDENCIES


def _committed_hit(context, *, controller, seats):
    if (context.get("source_controller") != controller or context.get("combat") is not False
            or context.get("target_kind") != "player" or context.get("target") != context.get("player")
            or context.get("target") == controller or context.get("target") not in seats
            or type(context.get("amount")) is not int or context["amount"] <= 0
            or context.get("source") != context.get("card")):
        raise ValueError("Noncombat damage impulse access requires one positive committed hit to an opposing player")
    fields = ("event_id", "source", "source_object_id", "source_identity_key", "source_controller", "target")
    if any(type(context.get(field)) is not str or not context[field] for field in fields):
        raise ValueError("Noncombat damage impulse access lost its committed event or dealer identity")
    logical, separator, zone = context["source_identity_key"].rpartition("|")
    physical, incarnation_separator, counter = logical.rpartition("@")
    if (not separator or not zone or not incarnation_separator or physical != context["source_object_id"]
            or not counter.isascii() or not counter.isdecimal() or len(counter) > 1 and counter.startswith("0")):
        raise ValueError("Noncombat damage impulse access changed the dealer's committed incarnation")
    return {**{key: context[key] for key in fields}, "source_logical_object_id": logical, "amount": context["amount"]}


def capture_impulse_receipt(host, source, program, event, context, *, trigger_ref):
    if CAPABILITY not in program.capability_dependencies:
        return {}
    if event != EVENT or not program_dependencies(program):
        raise ValueError("Noncombat damage impulse access requires its original event")
    hit = _committed_hit(context, controller=source.controller, seats=host.state.players)
    if context["source_identity_key"] != f'{context.get("source_logical_object_id")}|{context.get("source_zone")}':
        raise ValueError("Noncombat damage impulse access requires the originally published dealer identity")
    return {
        RECEIPT: {"schema_version": 1, "trigger": trigger_ref, "observer": source.object_id,
                  "observer_logical_object_id": source.logical_object_id, "hit": hit},
        COUNT_FIELD: hit["amount"],
    }


def require_original_impulse_choice(host, item, actor, effect):
    """Reauthenticate before the offer and resume, with no library observation."""
    claimed = any(uses_leaf(leaf) for leaf in nested_effects(effect))
    if not claimed and (item is None or effect.get("op") != "offer_optional_effect" or item.context.get("event") != EVENT):
        return False
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if not claimed and (program is None or CAPABILITY not in program.capability_dependencies) and RECEIPT not in item.context:
        return False
    if (item is None or program is None or item.kind != "triggered_ability" or item.controller != actor
            or item.context.get("event") != EVENT or item.context.get("currently_resolving") is not True
            or item.targets or CAPABILITY not in program.capability_dependencies
            or not host.semantic_program_is_current_trusted(program) or not program_dependencies(program)):
        raise ValueError("Noncombat damage impulse access requires its original trusted resolving trigger")
    hit = _committed_hit(item.context, controller=actor, seats=host.state.players)
    receipt = item.context.get(RECEIPT)
    # Trigger normalization reuses the flat logical ID for the observer.
    # The committed dealer identity survives in its separate source identity key.
    observer = item.context.get("source_logical_object_id")
    expected = {"schema_version": 1, "trigger": item.ref, "observer": item.source_object_id,
                "observer_logical_object_id": observer, "hit": hit}
    if (not isinstance(receipt, Mapping) or type(receipt.get("schema_version")) is not int
            or not isinstance(receipt.get("hit"), Mapping) or type(receipt["hit"].get("amount")) is not int
            or type(observer) is not str or not observer
            or FrozenMap(receipt) != FrozenMap(expected)
            or type(item.context.get(COUNT_FIELD)) is not int or item.context[COUNT_FIELD] != hit["amount"]):
        raise ValueError("Noncombat damage impulse access lost the original committed damage receipt")
    shape = {"op": "offer_optional_effect", "player": actor,
             "effects": [_leaf(player=actor, count=hit["amount"])]}
    if FrozenMap(effect) != FrozenMap(shape):
        raise ValueError("Noncombat damage impulse access changed the sealed controller or dealt amount")
    validate_leaf(effect["effects"][0], actor=actor)
    return True


def require_original_impulse_intent(host, intent):
    """Reauthenticate after the optional response or any replacement continuation."""
    item = host.state.stack[-1] if host.state.stack else None
    child = _leaf(player=intent.player, count=intent.count)
    child["duration"] = intent.duration.value if isinstance(intent.duration, ImpulseAccessDuration) else None
    if not require_original_impulse_choice(
        host, item, intent.actor, {"op": "offer_optional_effect", "player": intent.actor, "effects": [child]},
    ):
        raise ValueError("Noncombat damage impulse access lost its owned accepted choice")
