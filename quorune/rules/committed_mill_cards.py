"""Resolve a public card subset from the exact committed Mill result."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..adventure import ADVENTURE_CAPABILITY, has_adventure_card_face
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap
from .committed_quantity_followups import CommittedQuantityFollowup
from .effect_shape_walkers import nested_effects


PUBLIC_MILLED_CARDS_CAPABILITY = "zone.mill.committed_public_cards"
MILL_ADVENTURES_TO_HAND_CAPABILITY = "zone.mill.committed_adventures_to_hand"
ADVENTURE_MILL_KIND = "all_adventure_to_hand"
ADVENTURE_MILL_COUNT = 7
MILL_MOVE_FIELD = "committed_mill_move"
MILLED_MANA_DAMAGE_KIND = "milled_public_mana_damage"
MILL_COMBAT_CREATURE_KIND = "choose_one_combat_milled_creature_to_hand"
MILL_COMBAT_CREATURE_CAPABILITY = "zone.mill.combat_damage_committed_creature_to_hand"
MILL_COMBAT_CREATURE_DEPENDENCIES = (
    "zone.mill.fixed", PUBLIC_MILLED_CARDS_CAPABILITY, MILL_COMBAT_CREATURE_CAPABILITY,
    "effect.choice.optional_fixed", "zone.change.destination_replacement",
    "trigger.event.normalized_damage", "trigger.effect.fixed_event", "trigger.placement.apnap",
)
MILL_TOWN_LAND_KIND = "choose_one_milled_land_to_hand_with_town_life"
MILL_TOWN_LAND_CAPABILITY = "zone.mill.committed_land_to_hand_with_town_life"
MILL_TOWN_LAND_COUNT = 4
MILL_TOWN_HAND_MOVE = "committed_mill_town_hand_move"
MILL_TOWN_LAND_DEPENDENCIES = (
    "zone.mill.fixed", PUBLIC_MILLED_CARDS_CAPABILITY, MILL_TOWN_LAND_CAPABILITY,
    "zone.change.destination_replacement", "life.change.effect", "trigger.event.normalized_zone_change",
    "trigger.effect.fixed_event", "trigger.placement.apnap",
)


@dataclass(frozen=True, slots=True)
class MillAdventuresToHand:
    """The mandatory all-Adventures result of a controller's fixed Mill."""

    def to_dict(self):
        return {"schema_version": 1, "kind": ADVENTURE_MILL_KIND}

    @classmethod
    def from_dict(cls, value):
        result = cls()
        if (
            not isinstance(value, Mapping)
            or type(value.get("schema_version")) is not int
            or dict(value) != result.to_dict()
        ):
            raise ValueError("A committed Mill Adventure result is malformed")
        return result

    def effect(self):
        return {
            "op": "mill", "player": "$controller", "count": ADVENTURE_MILL_COUNT,
            "followup": self.to_dict(),
        }

    @property
    def dependencies(self):
        return (
            "zone.mill.fixed", PUBLIC_MILLED_CARDS_CAPABILITY,
            MILL_ADVENTURES_TO_HAND_CAPABILITY, "zone.change.destination_replacement",
            ADVENTURE_CAPABILITY,
        )

    def from_committed_result(self, host, result):
        from ..milling import current_public_milled_cards

        cards = tuple(
            {
                "object_id": card.object_id, "logical_object_id": card.logical_object_id,
                "zone": card.zone,
            }
            for card in current_public_milled_cards(host, result)
            if has_adventure_card_face(host.card_record(card))
        )
        if not cards:
            return CommittedQuantityFollowup(())
        return CommittedQuantityFollowup((FrozenMap({
            "op": "move_if_in_zone",
            MILL_MOVE_FIELD: 1,
            "player": result.player,
            "cards": cards,
        }),))


@dataclass(frozen=True, slots=True)
class MillOneCreatureToHand:
    """One optional creature return from the actual public Mill movement."""

    def to_dict(self):
        return {"schema_version": 1, "kind": MILL_COMBAT_CREATURE_KIND}

    @classmethod
    def from_dict(cls, value):
        result = cls()
        if (not isinstance(value, Mapping) or type(value.get("schema_version")) is not int
                or dict(value) != result.to_dict()):
            raise ValueError("Combat Mill requires its exact public creature result")
        return result

    def effect(self):
        return {"op": "mill", "player": "$controller", "count": "$context.amount", "followup": self.to_dict()}

    def from_committed_result(self, host, result):
        return _choose_committed_milled_card_for_hand(host, result, card_type="creature")


@dataclass(frozen=True, slots=True)
class MillOneLandToHandWithTownLife:
    """One optional land return with life after an actual Town arrival."""

    def to_dict(self):
        return {"schema_version": 1, "kind": MILL_TOWN_LAND_KIND}

    @classmethod
    def from_dict(cls, value):
        result = cls()
        if (not isinstance(value, Mapping) or type(value.get("schema_version")) is not int
                or dict(value) != result.to_dict()):
            raise ValueError("Committed Town result requires an exact public land choice")
        return result

    def effect(self):
        return {"op": "mill", "player": "$controller", "count": MILL_TOWN_LAND_COUNT, "followup": self.to_dict()}

    def from_committed_result(self, host, result):
        return _choose_committed_milled_card_for_hand(
            host, result, card_type="land", move_fields={MILL_TOWN_HAND_MOVE: 1, "player": result.player},
        )


def _choose_committed_milled_card_for_hand(host, result, *, card_type, move_fields=None):
    from ..milling import current_public_milled_cards

    options = [{"id": "decline", "label": "Put nothing into your hand"}]
    branches = {"decline": []}
    for card in current_public_milled_cards(host, result):
        type_line = str(host._effective_card_data(card).get("type_line") or "")
        if card_type not in host._type_parts(type_line)[0]:
            continue
        key = f"card:{card.ref}"
        options.append({"id": key, "label": card.printed_name})
        branches[key] = [{
            "op": "move_if_in_zone", "card": card.ref, "from": card.zone,
            "expected_object_identity": card.logical_object_id,
            "expected_zone_change_counter": card.zone_change_counter, "destination": "hand",
            **(move_fields or {}),
        }]
    if len(options) == 1:
        return CommittedQuantityFollowup(())
    return CommittedQuantityFollowup((FrozenMap({
        "op": "choose_option", "player": result.player, "options": options, "then_by_choice": branches,
        "prompt": f"Put a {card_type} card milled this way into your hand.",
    }),))


def optional_combat_creature_mill_effect():
    return {"op": "offer_optional_effect", "player": "$controller", "effects": [MillOneCreatureToHand().effect()]}


def uses_combat_creature_mill(effect):
    followup = effect.get("followup")
    return isinstance(followup, Mapping) and followup.get("kind") == MILL_COMBAT_CREATURE_KIND


def uses_town_land_mill(effect):
    followup = effect.get("followup")
    return isinstance(followup, Mapping) and followup.get("kind") == MILL_TOWN_LAND_KIND


def uses_town_mill_hand_move(effect):
    return effect.get("op") == "move_if_in_zone" and MILL_TOWN_HAND_MOVE in effect


def public_milled_mana_value(host, result, *, require_record: bool = False) -> int:
    """Sum each current public arrival once, including replacement-expanded Mill."""
    from ..milling import current_public_milled_cards
    from ..public_quantity_reductions import public_mana_value

    total = 0
    for card in current_public_milled_cards(host, result):
        if require_record:
            # The custom-object evaluator can default a missing record to zero.
            record = host.card_record(card)
            public_mana_value({"mana_value": record.mana_value if record is not None else None})
        total += public_mana_value(host._effective_card_data(card))
    return total


@dataclass(frozen=True, slots=True)
class MilledManaDamage:
    """Use the exact committed public Mill set for one announced-opponent result."""

    opponent: str

    def to_dict(self):
        return {"schema_version": 1, "kind": MILLED_MANA_DAMAGE_KIND, "opponent": self.opponent}

    @classmethod
    def from_dict(cls, value):
        if (
            not isinstance(value, Mapping)
            or set(value) != {"schema_version", "kind", "opponent"}
            or type(value["schema_version"]) is not int or value["schema_version"] != 1
            or value["kind"] != MILLED_MANA_DAMAGE_KIND
            or type(value["opponent"]) is not str or not value["opponent"]
        ):
            raise ValueError("Milled mana-value damage requires one original opponent")
        return cls(value["opponent"])

    def bind_opponent(self, item):
        targets = tuple(item.targets)
        if (
            item.context.get("targets_revalidated") is not True or len(targets) != 1
            or type(targets[0]) is not str or not targets[0] or targets[0].startswith("$")
            or targets[0] == item.controller or self.opponent not in {"$target.0", targets[0]}
        ):
            raise ValueError("Milled mana-value damage lost its revalidated opponent")
        return MilledManaDamage(targets[0])

    def from_committed_result(self, host, result):
        if self.opponent == result.player or self.opponent not in host.active_seats:
            return CommittedQuantityFollowup(())
        amount = public_milled_mana_value(host, result)
        if not amount:
            return CommittedQuantityFollowup(())
        return CommittedQuantityFollowup((FrozenMap({
            "op": "damage", "source": "$source", "target": self.opponent, "amount": amount,
        }),))


def uses_milled_mana_damage(effect):
    followup = effect.get("followup")
    return isinstance(followup, Mapping) and followup.get("kind") == MILLED_MANA_DAMAGE_KIND


def uses_committed_mill_result(effect):
    followup = effect.get("followup")
    return isinstance(followup, Mapping) and followup.get("kind") in (
        ADVENTURE_MILL_KIND, MILL_COMBAT_CREATURE_KIND, MILL_TOWN_LAND_KIND,
    )


def committed_mill_card_node_capabilities(effects, target_schema):
    if len(effects) != 1 or target_schema is not None:
        return ()
    effect, = effects
    if uses_town_land_mill(effect):
        if (type(effect["followup"].get("schema_version")) is int and type(effect.get("count")) is int
                and FrozenMap(effect) == FrozenMap(MillOneLandToHandWithTownLife().effect())):
            return MILL_TOWN_LAND_DEPENDENCIES
        return ()
    if uses_combat_creature_mill(effect):
        expected = MillOneCreatureToHand().effect()
        if (type(effect["followup"].get("schema_version")) is int
                and FrozenMap(effect) == FrozenMap(expected)):
            return MILL_COMBAT_CREATURE_DEPENDENCIES
        return ()
    try:
        result = MillAdventuresToHand.from_dict(effect["followup"])
    except (TypeError, ValueError, KeyError):
        return ()
    if type(effect.get("count")) is not int or dict(effect) != result.effect():
        return ()
    return result.dependencies


def committed_mill_card_program_dependencies(program):
    marked = tuple(effect for effect in nested_effects((program.effects, program.handlers, program.target_schema))
                   if uses_committed_mill_result(effect) or MILL_MOVE_FIELD in effect or MILL_TOWN_HAND_MOVE in effect)
    if MILL_TOWN_LAND_CAPABILITY in program.capability_dependencies or any(
        uses_town_land_mill(effect) or MILL_TOWN_HAND_MOVE in effect for effect in marked
    ):
        if (marked != tuple(program.effects) or not _town_mill_program_matches(program)):
            raise ValueError("Committed Town Mill requires its complete original self-entry instruction")
        return MILL_TOWN_LAND_DEPENDENCIES
    if MILL_COMBAT_CREATURE_CAPABILITY in program.capability_dependencies or any(map(uses_combat_creature_mill, marked)):
        from .combat_damage_library_access import COMBAT_DAMAGE_LIBRARY_CONDITION

        if (len(marked) != 1 or not committed_mill_card_node_capabilities(marked, None)
                or FrozenMap({"effects": program.effects}) != FrozenMap({"effects": [optional_combat_creature_mill_effect()]})
                or (program.event, program.active_zone) != ("damage.dealt.self", "battlefield")
                or FrozenMap(program.event_condition or {}) != COMBAT_DAMAGE_LIBRARY_CONDITION
                or program.target_schema is not None or program.handlers or program.cost_schema is not None):
            raise ValueError("Combat Mill requires its complete optional result from the original player damage")
        return MILL_COMBAT_CREATURE_DEPENDENCIES
    if not marked and MILL_ADVENTURES_TO_HAND_CAPABILITY not in program.capability_dependencies:
        return ()
    required = committed_mill_card_node_capabilities(program.effects, program.target_schema)
    if (
        not required or marked != tuple(program.effects) or program.handlers or program.event_condition is not None
        or (program.event, program.active_zone) != ("resolve", "stack")
        or not program.ability_id.startswith("spell:")
    ):
        raise ValueError("Committed Mill Adventures require the exact original fixed-count spell")
    return required


def _town_mill_program_matches(program):
    return (
        (program.event, program.active_zone) == ("permanent.enter.self", "battlefield")
        and program.event_condition is None and program.target_schema is None and program.cost_schema is None
        and program.trigger_limit is None and not program.handlers
        and committed_mill_card_node_capabilities(program.effects, None) == MILL_TOWN_LAND_DEPENDENCIES
    )


def prepare_town_mill_hand_move(host, effect, *, actor):
    from ..zone_transition_model import PUBLIC_ZONES

    fields = {"op", MILL_TOWN_HAND_MOVE, "player", "card", "from", "destination",
              "expected_object_identity", "expected_zone_change_counter"}
    item = host.state.stack[-1] if host.state.stack else None
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (
        not fields <= set(effect) <= fields | {"reason", "_runtime_source", "_replacement_selections"}
        or type(effect[MILL_TOWN_HAND_MOVE]) is not int or effect[MILL_TOWN_HAND_MOVE] != 1
        or effect["player"] != actor or effect["destination"] != "hand" or effect["from"] not in PUBLIC_ZONES
        or type(effect["expected_zone_change_counter"]) is not int or effect["expected_zone_change_counter"] < 1
        or any(type(effect[key]) is not str or not effect[key] for key in ("card", "expected_object_identity"))
        or item is None or item.kind != "triggered_ability" or item.controller != actor
        or item.context.get("currently_resolving") is not True or program is None
        or not _town_mill_program_matches(program)
        or not set(MILL_TOWN_LAND_DEPENDENCIES) <= set(program.capability_dependencies)
    ):
        raise GameRuleError("Committed Town movement requires its original resolving land receipt")


def committed_town_mill_hand_life(host, effect, moved, *, actor):
    if (moved is None or moved.zone != "hand" or moved.owner != actor
            or moved.zone_change_counter != effect["expected_zone_change_counter"] + 1):
        return CommittedQuantityFollowup(())
    types, subtypes, _supertypes = host._type_parts(str(host._effective_card_data(moved).get("type_line") or ""))
    if "land" not in types or "town" not in subtypes:
        return CommittedQuantityFollowup(())
    return CommittedQuantityFollowup((FrozenMap({"op": "life", "player": actor, "delta": 2, "source": "$source"}),))


def is_closed_committed_mill_card_program(program):
    try:
        required = committed_mill_card_program_dependencies(program)
    except ValueError:
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)


def _current_mill_move_cards(host, snapshots, player):
    from ..zone_transition_model import PUBLIC_ZONES

    if not isinstance(snapshots, (list, tuple)) or not snapshots:
        raise GameRuleError("Committed Mill movement requires a nonempty identity group")
    result = []
    seen = set()
    for row in snapshots:
        if (
            not isinstance(row, Mapping) or set(row) != {"object_id", "logical_object_id", "zone"}
            or any(type(value) is not str or not value for value in row.values())
            or row["object_id"] in seen or row["zone"] not in PUBLIC_ZONES
        ):
            raise GameRuleError("Committed Mill movement has malformed public identities")
        object_id = row["object_id"]
        seen.add(object_id)
        card = host.state.cards.get(object_id)
        if (
            card is not None and card.zone == row["zone"] and card.owner == player
            and card.logical_object_id == row["logical_object_id"] and card.is_card_object
            and not card.face_down and has_adventure_card_face(host.card_record(card))
        ):
            result.append(card)
    return tuple(result)


def move_committed_mill_cards_to_hand(host, effect, *, actor, reason):
    """Resume the exact captured group through ordinary simultaneous movement."""

    from ..semantic_runtime.zone_move_intent import MoveObjectsSimultaneouslyIntent

    item = host.state.stack[-1] if host.state.stack else None
    selections = effect.get("_replacement_selections", ())
    if (
        set(effect) - {"op", MILL_MOVE_FIELD, "player", "cards", "reason", "_runtime_source", "_replacement_selections"}
        or type(effect.get(MILL_MOVE_FIELD)) is not int or effect[MILL_MOVE_FIELD] != 1
        or effect.get("player") != actor or not isinstance(selections, (list, tuple))
        or item is None or item.kind not in {"spell", "spell_copy"}
        or item.controller != actor or not item.context.get("currently_resolving")
    ):
        raise GameRuleError("Committed Mill movement requires its resolving controller")
    cards = _current_mill_move_cards(host, effect.get("cards"), actor)
    if not cards:
        return ()
    return host.move_objects_simultaneously_intent(MoveObjectsSimultaneouslyIntent(
        actor=actor, object_refs=tuple(card.ref for card in cards),
        expected_zones=tuple(dict.fromkeys(card.zone for card in cards)),
        destination="hand", reason=reason, owned_only=True,
        replacement_selections=tuple(selections),
    ))
