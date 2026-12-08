"""Own graveyard play with a current-turn card destination replacement."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..continuous_effect_state import ResolutionEffectSource
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..replacement.model import ReplacementClass, ReplacementEffect
from ..replacement.operations import SetField
from ..shared_type_doors import DOOR_UNLOCKED_EVENT, ROOM_UNLOCK_EVENT_CAPABILITY, SHARED_TYPE_FORM_CAPABILITY
from .activation.paid_characteristic_price import source_tap_exile_price_is_closed
from .effect_shape_walkers import nested_effect_operations


OPERATION = "grant_owned_graveyard_turn_play"
CAPABILITY = "casting.permission.owned_graveyard_until_cleanup_with_exile"
MECHANIC = "owned-graveyard-play-exile-turn"
STATS_FIELD = "owned_graveyard_turn_play"
TEMPLATE = "owned-graveyard-play-exile-turn-v1"
INSTRUCTION = FrozenMap({"op": OPERATION, "schema_version": 1, "player": "$controller"})
ROOM_CAST_CAPABILITY = "casting.permission.own_room_door_graveyard_cast_with_exile"
ROOM_CAST_TEMPLATE = "room-door-graveyard-cast-exile-turn-v1"
ROOM_CAST_INSTRUCTION = FrozenMap({"op": OPERATION, "schema_version": 2, "player": "$controller"})
ROOM_CAST_DEPENDENCIES = (ROOM_CAST_CAPABILITY, CAPABILITY, ROOM_UNLOCK_EVENT_CAPABILITY,
                         SHARED_TYPE_FORM_CAPABILITY, "zone.change.destination_replacement")
ACTIVATED_CAPABILITY = "casting.permission.activated_self_exile_graveyard_until_cleanup"
ACTIVATED_TEMPLATE = "activated-self-exile-graveyard-play-turn-v3"
ACTIVATED_INSTRUCTION = FrozenMap({"op": OPERATION, "schema_version": 3, "player": "$controller"})
LEGENDARY_INCARNATIONS_VERSION = 4
ACTIVATED_DEPENDENCIES = (ACTIVATED_CAPABILITY, CAPABILITY, "activation.source_zone_change.fixed",
                          "zone.change.destination_replacement")


@dataclass(frozen=True, slots=True)
class GraveyardTurnPlay:
    source: ResolutionEffectSource
    program_key: str
    controller: str
    turn_sequence: int

    def __post_init__(self):
        if (not isinstance(self.source, ResolutionEffectSource) or type(self.program_key) is not str
                or not self.program_key or type(self.controller) is not str or not self.controller
                or type(self.turn_sequence) is not int or self.turn_sequence < 0):
            raise ValueError("Graveyard turn play must retain its source, controller and turn")

    def to_dict(self):
        return {"schema_version": 1, "source": self.source.to_dict(), "program_key": self.program_key,
                "controller": self.controller, "turn_sequence": self.turn_sequence}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping)
                or set(value) != {"schema_version", "source", "program_key", "controller", "turn_sequence"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1):
            raise ValueError("Graveyard turn play has a closed persisted scope")
        return cls(ResolutionEffectSource.from_effect({"_runtime_source": value["source"]}),
                   value["program_key"], value["controller"], value["turn_sequence"])

    def replacement(self):
        return ReplacementEffect(
            effect_id=f"{OPERATION}:{self.source.stack_ref}:{self.controller}", source_id=self.source.stack_ref,
            event_kind="zone.change", replacement_class=ReplacementClass.OTHER,
            conditions={"owner": {"eq": self.controller}, "destination": {"eq": "graveyard"},
                        "object_kind": {"eq": "card"}},
            operations=(SetField("destination", "exile"),),
            label=f"Exile a card that would enter {self.controller}'s graveyard instead",
        )


def validate_graveyard_turn_instruction(effect, *, actor="$controller"):
    version = effect.get("schema_version") if isinstance(effect, Mapping) else None
    if type(version) is not int:
        raise ValueError("Graveyard turn play requires its exact player and coupled replacement")
    if version == LEGENDARY_INCARNATIONS_VERSION:
        from .legendary_graveyard_turn_play import validate_effect

        validate_effect(effect, actor=actor)
        return version
    instruction = {2: ROOM_CAST_INSTRUCTION, 3: ACTIVATED_INSTRUCTION}.get(version, INSTRUCTION)
    expected = {**instruction, "player": actor}
    if FrozenMap(effect) != FrozenMap(expected):
        raise ValueError("Graveyard turn play requires its exact player and coupled replacement")
    return version


def graveyard_turn_play_node_capabilities(effects, target_schema, mechanics):
    if target_schema is not None or MECHANIC not in mechanics or len(effects) != 1:
        return ()
    try:
        version = validate_graveyard_turn_instruction(effects[0])
    except (TypeError, ValueError):
        return ()
    if version == 2:
        return ROOM_CAST_DEPENDENCIES
    if version == 3:
        return ()
    return (CAPABILITY, "zone.change.destination_replacement")


def activated_graveyard_turn_play_node_capabilities(
    *, effects, target_schema, mechanics, active_zone, cost_schema,
):
    if (
        tuple(effects) != (ACTIVATED_INSTRUCTION,) or type(effects[0]["schema_version"]) is not int
        or target_schema is not None or MECHANIC not in mechanics or active_zone != "battlefield"
        or not source_tap_exile_price_is_closed(cost_schema)
    ):
        return ()
    return ACTIVATED_DEPENDENCIES


def _activated_graveyard_turn_play_program(program):
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    required = activated_graveyard_turn_play_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanics=program.coverage,
        active_zone=program.active_zone, cost_schema=program.cost_schema,
    )
    if (
        not required or program.event != "activate" or program.destination is not None
        or program.event_condition is not None or program.trigger_limit is not None
        or len(program.handlers) != 1
    ):
        raise ValueError("Graveyard play needs its one paid tap-and-self-exile activation")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (
        program.ability_id != f"ability:{ability.ability_id}" or not ability.compiled_cost
        or ability.mana_ability or ability.sorcery_speed or ability.zones != ("battlefield",)
        or not ability.tap_source or not ability.exile_source or ability.target_schema is not None
        or ability.cost_text != program.cost_schema["text"] or dict(ability.mana) != program.cost_schema["mana"]
    ):
        raise ValueError("Graveyard play lost its original verified activation catalog")
    return required


def graveyard_turn_play_runtime_dependencies(program):
    from .legendary_graveyard_turn_play import CAPABILITY as LEGENDARY_CAPABILITY, runtime_dependencies

    if (LEGENDARY_CAPABILITY in program.capability_dependencies
            or (program.effects and program.effects[0].get("op") == OPERATION
                and program.effects[0].get("schema_version") == LEGENDARY_INCARNATIONS_VERSION)):
        return runtime_dependencies(program)
    if OPERATION not in nested_effect_operations((program.effects, program.handlers)):
        return ()
    if program.effects and program.effects[0].get("schema_version") == 3:
        return _activated_graveyard_turn_play_program(program)
    required = graveyard_turn_play_node_capabilities(program.effects, program.target_schema, program.coverage)
    if not required or program.handlers or program.cost_schema is not None or program.trigger_limit is not None:
        raise ValueError("Graveyard turn play requires its original complete resolving program")
    if ROOM_CAST_CAPABILITY in required:
        from .room_unlock import room_runtime_dependencies

        if ((program.event, program.active_zone, program.destination) != (DOOR_UNLOCKED_EVENT, "battlefield", None)
                or ROOM_UNLOCK_EVENT_CAPABILITY not in room_runtime_dependencies(program)):
            raise ValueError("Spell-only graveyard play requires its exact own-door trigger")
    elif ((program.event, program.active_zone, program.destination) != ("resolve", "stack", "graveyard")
            or not program.ability_id.startswith("spell:") or program.event_condition is not None):
        raise ValueError("Graveyard turn play requires the complete resolving spell")
    return required


def is_closed_graveyard_turn_play_program(program):
    try:
        required = graveyard_turn_play_runtime_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)


def current_graveyard_turn_play_grants(host, seat, *, for_land=False):
    player = host.state.players.get(seat)
    if player is None or not player.in_game:
        return ()
    rows = player.stats.get(STATS_FIELD, ())
    if not isinstance(rows, (list, tuple)):
        return ()
    grants = []
    for raw in rows:
        try:
            grant = GraveyardTurnPlay.from_dict(raw)
        except (TypeError, ValueError, KeyError):
            continue
        if grant.controller == seat and grant.turn_sequence == host.state.turn_sequence:
            program = host.semantics.get(grant.program_key)
            if (program is not None and host.semantic_program_is_current_trusted(program)
                    and is_closed_graveyard_turn_play_program(program)
                    and (not for_land or program.effects[0]["schema_version"] in {1, 3})):
                grants.append(grant)
    return tuple(grants)


def owned_graveyard_turn_play_permission(host, seat, card, *, for_land=False):
    if card.owner != seat or card.zone != "graveyard" or not card.is_card_object:
        return False
    from .legendary_graveyard_turn_play import permitted

    return permitted(host, seat, card) or bool(current_graveyard_turn_play_grants(host, seat, for_land=for_land))


def owned_graveyard_turn_play_replacements(host, active_seats):
    return tuple(grant.replacement() for seat in active_seats for grant in current_graveyard_turn_play_grants(host, seat))


def _is_bound_room_unlock(item, program):
    context = item.context
    return (item.kind == "triggered_ability" and context.get("event") == DOOR_UNLOCKED_EVENT
            and context.get("door") == program.provenance.get("face_id")
            and context.get("card_object_id") == item.source_object_id
            and type(context.get("logical_object_id")) is str
            and context["logical_object_id"] == context.get("source_logical_object_id"))


def _paid_graveyard_activation_source(item, source):
    # The committed ability retains its pre-payment source even when that
    # object has already left the battlefield or a token source has ceased.
    logical = item.context.get("source_logical_object_id")
    if (
        item.kind != "activated_ability" or item.card_object_id is not None
        or type(item.source_object_id) is not str or not item.source_object_id
        or type(logical) is not str or not logical
        or source.object_id not in {None, item.source_object_id}
        or source.logical_object_id not in {None, logical}
    ):
        raise ValueError("Graveyard play lost its committed activation source")
    return ResolutionEffectSource(source.stack_ref, item.source_object_id, logical, source.card_ref)


def apply_owned_graveyard_turn_play(host, effect, *, actor, operation, reason):
    try:
        visible = {key: value for key, value in thaw_value(effect).items() if key not in {"reason", "_runtime_source"}}
        version = validate_graveyard_turn_instruction(visible, actor=actor)
        if version == LEGENDARY_INCARNATIONS_VERSION:
            from .legendary_graveyard_turn_play import grant

            return grant(host, effect, actor=actor, reason=reason)
        source = ResolutionEffectSource.from_effect(effect)
        item = next((row for row in host.state.stack if row.ref == source.stack_ref), None)
        if (item is None or item.controller != actor or item.context.get("currently_resolving") is not True or item.targets):
            raise ValueError("Graveyard play requires its original untargeted stack object")
        program = host.semantics.get(item.semantic_key)
        if (program is None or not host.semantic_program_is_current_trusted(program)
                or not is_closed_graveyard_turn_play_program(program)
                or program.effects[0]["schema_version"] != version):
            raise ValueError("Graveyard play requires its admitted resolving program")
        if version == 2 and not _is_bound_room_unlock(item, program):
            raise ValueError("Graveyard casting lost its original Room unlock occurrence")
        if version == 1 and item.kind not in {"spell", "spell_copy"}:
            raise ValueError("Graveyard play requires its original resolving spell")
        if version == 3:
            source = _paid_graveyard_activation_source(item, source)
        grant = GraveyardTurnPlay(source, program.key, actor, host.state.turn_sequence)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    stats = host.state.players[actor].stats
    stats[STATS_FIELD] = [*stats.get(STATS_FIELD, ()), grant.to_dict()]
    granted = "casting" if version == 2 else "play"
    host._log(actor, "permission.owned_graveyard_turn_play", f"Granted graveyard {granted} and card exile for this turn.",
              {"source": source.stack_ref}, changed_players=[actor])
    return True
