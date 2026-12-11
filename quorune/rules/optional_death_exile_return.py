"""Return a graveyard target only after the optional source exile commits."""

from collections.abc import Mapping

from ..errors import GameRuleError
from ..event_card_return import (
    DEATH_EXILE_ARRIVALS, DEATH_EXILE_VERSION, DEATH_OPTIONAL_EXILE_RETURN_CAPABILITY as CAPABILITY,
    apply_death_source_exile, death_land_exile_condition,
)
from ..replacement.immutable import FrozenMap
from .committed_quantity_followups import CommittedQuantityFollowup
from .effect_shape_walkers import contains_nested_key
from .graveyard_card_targets import GraveyardCardTargetKind, OwnGraveyardCardTargetSpec


FIELD = "optional_death_exile_owned_return_version"
TEMPLATE = "optional-death-exile-then-owned-return-v1"
DEPENDENCIES = (
    CAPABILITY, "effect.choice.optional_fixed", "card.exile.public_graveyard",
    "card.return.own_graveyard_to_owner_hand", "target.revalidate_resolution", "trigger.effect.fixed_event",
    "trigger.event.normalized_zone_change", "trigger.placement.apnap", "zone.change.destination_replacement",
)
_IDENTITY_FIELDS = {"object_id", "reference", "logical_object_id"}


def own_graveyard_target():
    return OwnGraveyardCardTargetSpec(GraveyardCardTargetKind.CARD).to_target_schema()


def effect():
    return {"op": "offer_optional_effect", "player": "$controller", "effects": [
        {"op": "move_if_in_zone", FIELD: 1, "card": "$target.0"},
    ]}


def uses_result(value):
    return (isinstance(value, Mapping) and value.get("op") == "offer_optional_effect"
            and contains_nested_key(value, FIELD))


def dependencies(effects, target_schema):
    return DEPENDENCIES if (
        len(effects) == 1 and FrozenMap(effects[0]) == FrozenMap(effect())
        and FrozenMap(target_schema or {}) == FrozenMap(own_graveyard_target())
    ) else ()


def program_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not contains_nested_key((program.effects, program.handlers), FIELD):
        return ()
    required = dependencies(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != ("creature.dies", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(death_land_exile_condition())
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None):
        raise ValueError("The optional death exile requires its original source death and own-graveyard target")
    return required


def _current_graveyard_card(host, identity):
    card = host.state.cards.get(identity["object_id"])
    if (card is not None and card.zone == "graveyard" and card.ref == identity["reference"]
            and card.logical_object_id == identity["logical_object_id"] and card.is_card_object and not card.is_token):
        return card
    return None


def _identity_is_closed(value, *, arrival=False):
    return (isinstance(value, Mapping) and set(value) == (_IDENTITY_FIELDS | ({"zone"} if arrival else set()))
            and all(type(item) is str and bool(item) for item in value.values())
            and (not arrival or value["zone"] == "graveyard"))


def validate_resolved(value):
    fields = {"op", FIELD, "card", "return_identity", DEATH_EXILE_ARRIVALS}
    target = value.get("return_identity")
    arrivals = value.get(DEATH_EXILE_ARRIVALS)
    if (not fields <= set(value) <= fields | {"_runtime_source", "_replacement_selections"}
            or value["op"] != "move_if_in_zone" or type(value[FIELD]) is not int or value[FIELD] != 1
            or not _identity_is_closed(target) or target["reference"] != value["card"]
            or not isinstance(arrivals, (tuple, list)) or not arrivals
            or any(not _identity_is_closed(row, arrival=True) for row in arrivals)
            or len({row["object_id"] for row in arrivals}) != len(arrivals)):
        raise ValueError("Optional death exile lost its exact public departure or target receipt")
    return target, arrivals


def bind(host, item, raw):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.context.get("currently_resolving") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not program_dependencies(program) or FrozenMap(raw) != FrozenMap(effect())
            or item.context.get("targets_revalidated") is not True or len(item.targets) != 1):
        raise ValueError("Optional death exile lost its original resolving trigger")
    ref, = item.targets
    if ref is None:
        return None
    snapshot = item.context.get("target_snapshots", {}).get(ref)
    from ..selection.target_query import target_identity_matches_snapshot

    if not isinstance(snapshot, Mapping) or not target_identity_matches_snapshot(host, ref, snapshot):
        return None
    target = host.state.cards.get(snapshot["object_id"])
    arrivals = tuple(row for row in item.context[DEATH_EXILE_ARRIVALS]
                     if row["zone"] == "graveyard" and _current_graveyard_card(host, row) is not None)
    if not arrivals or target is None:
        return None
    child = dict(raw["effects"][0])
    child.update(card=ref, return_identity={"object_id": target.object_id, "reference": ref,
                                           "logical_object_id": target.logical_object_id},
                 death_exile_arrivals=arrivals)
    validate_resolved(child)
    return {"op": "offer_optional_effect", "player": item.controller, "effects": [child]}


def _source_reached_exile(host, arrival):
    card = host.state.cards.get(arrival["object_id"])
    return (card is not None and card.zone == "exile" and card.ref == arrival["reference"]
            and card.logical_object_id != arrival["logical_object_id"])


def apply(host, resolved, *, actor, reason):
    try:
        target, arrivals = validate_resolved(resolved)
        current_rows = tuple(row for row in arrivals if _current_graveyard_card(host, row) is not None)
        if not current_rows:
            return CommittedQuantityFollowup(())
        apply_death_source_exile(host, {
            "op": "move_if_in_zone", DEATH_EXILE_VERSION: 1, DEATH_EXILE_ARRIVALS: current_rows,
            **({"_replacement_selections": resolved["_replacement_selections"]}
               if "_replacement_selections" in resolved else {}),
        }, actor=actor, reason=reason)
        card = _current_graveyard_card(host, target)
        if card is None or card.owner != actor or not any(_source_reached_exile(host, row) for row in current_rows):
            return CommittedQuantityFollowup(())
        return CommittedQuantityFollowup((FrozenMap({"op": "return_graveyard_card_to_owner_hand", "card": card.ref}),))
    except (KeyError, TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
