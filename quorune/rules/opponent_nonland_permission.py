"""Bind a targeted first-nonland scan and grant its exact committed card."""
from collections.abc import Mapping

from ..native_rules import native
native_opponent_nonland_free_cast_body = native.native_opponent_nonland_free_cast_body

from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap


SCOPE = "target_opponent_nonland_end_turn_free_cast"
CAPABILITY = "zone.exile.opponent_nonland_end_turn_free_cast"
MECHANIC = "target-opponent-nonland-end-turn-free-cast"
GRANT = "opponent_nonland_cast_receipt"
DEPENDENCIES = (
    CAPABILITY,
    "zone.exile.fixed_top_resolving_cast",
    "zone.change.destination_replacement",
    "zone.impulse_access.fixed",
    "target.revalidate_resolution",
)
_TARGET = {"zones": ["player"], "categories": ["player"], "count": 1, "player_relation": "opponent"}


def instruction(player="$controller", supplier="$target.0"):
    from ..fixed_top_exile import FIXED_TOP_EXILE_OPERATION

    return {"op": FIXED_TOP_EXILE_OPERATION, "schema_version": 1, "scope": SCOPE,
            "player": player, "supplier": supplier}


def template(text):
    if native_opponent_nonland_free_cast_body(" ".join(text.split())):
        return ("opponent-first-nonland-turn-free-cast-v1", (instruction(),),
                {key: value.copy() if isinstance(value, list) else value for key, value in _TARGET.items()},
                (MECHANIC, "cr-115-targets"))
    return None


def validate_instruction(effect, *, resolved=False):
    expected = instruction()
    if resolved:
        player, supplier = effect.get("player"), effect.get("supplier")
        if (player == supplier or any(type(seat) is not str or not seat or seat.startswith("$")
                                     for seat in (player, supplier))):
            raise ValueError("The targeted exile scan requires its controller and original opponent")
        expected = instruction(player, supplier)
    if type(effect.get("schema_version")) is not int or FrozenMap(effect) != FrozenMap(expected):
        raise ValueError("The targeted exile scan requires its exact instruction")
    return SCOPE


def node_capabilities(effects, schema, mechanics):
    if (len(effects) != 1 or MECHANIC not in mechanics or not isinstance(schema, Mapping)
            or type(schema.get("count")) is not int or FrozenMap(schema) != FrozenMap(_TARGET)):
        return ()
    validate_instruction(effects[0])
    return DEPENDENCIES


def runtime_dependencies(program):
    if not any(effect.get("scope") == SCOPE for effect in program.effects):
        if CAPABILITY in program.capability_dependencies:
            raise ValueError("The targeted exile capability requires its original instruction")
        return ()
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    required = node_capabilities(program.effects, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ("activate", "battlefield")
            or program.cost_schema is None or len(program.handlers) != 1
            or program.handlers[0].get("handler_id") != "activation.catalog.pinned.v1"):
        raise ValueError("The targeted exile scan requires its original activated ability")
    abilities = activated_abilities_from_descriptors(program.handlers)
    if len(abilities) != 1 or abilities[0].builtin_semantic_key != program.key:
        raise ValueError("The targeted exile scan lost its activation catalog binding")
    return required


def require_scan_source(host, effect):
    validate_instruction(effect, resolved=True)
    item = host.state.stack[-1] if host.state.stack else None
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (item is None or item.kind not in {"activated_ability", "activated_ability_copy"}
            or item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True
            or item.controller != effect["player"] or tuple(item.targets) != (effect["supplier"],)
            or program is None or not host.semantic_program_is_current_trusted(program)):
        raise GameRuleError("The targeted exile scan lost its original resolving activation")
    required = runtime_dependencies(program)
    if not required or not set(required).issubset(program.capability_dependencies):
        raise GameRuleError("The targeted exile scan lost its runtime authority")
    return item


def grant_effect(instruction, identity):
    return {"op": "grant_cast_permission", "player": instruction["player"],
            GRANT: {"instruction": instruction, "identity": identity.to_dict()}}


def grant(host, effect, *, actor, reason):
    from ..impulse_access import grant_temporary_cast_permission
    from ..impulse_access_model import ImpulseAccessDuration, TemporaryCastPermissionGrant
    from .library_selection import LibrarySelectionObjectIdentity

    receipt = effect[GRANT]
    if not isinstance(receipt, Mapping) or set(receipt) != {"instruction", "identity"}:
        raise GameRuleError("The targeted exile cast requires one committed result")
    instruction = receipt["instruction"]
    item = require_scan_source(host, instruction)
    source = effect.get("_runtime_source") or {}
    if item.controller != actor or source.get("stack_ref") != item.ref:
        raise GameRuleError("Only the resolving controller receives the cast permission")
    identity = LibrarySelectionObjectIdentity.from_dict(receipt["identity"])
    card = host.state.cards.get(identity.object_id)
    if (card is None or card.zone != "exile" or card.face_down or not card.is_card_object
            or card.owner != instruction["supplier"] or card.ref != identity.ref
            or card.logical_object_id != identity.logical_object_id):
        return None
    types, _, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
    if "land" in types:
        raise GameRuleError("Only the first exiled nonland receives the cast permission")
    permission = TemporaryCastPermissionGrant(actor, ImpulseAccessDuration.END_OF_TURN, None, True, item.ref)
    return grant_temporary_cast_permission(
        host, card=card, grant=permission, reason=reason,
        exclusive_free_cast=True, exile_incarnation=identity.logical_object_id,
    )
