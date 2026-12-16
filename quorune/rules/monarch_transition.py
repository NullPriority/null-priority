"""A committed change of monarch can trigger a controller-owned player choice."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap


MONARCH_BECAME_EVENT = "monarch.became"
MONARCH_BECAME_CAPABILITY = "trigger.event.normalized_monarch_change"
MONARCH_BECAME_TEMPLATE = "controller-became-monarch-player-sacrifice-v1"
MONARCH_BECAME_VARIANT = "controller_became_monarch"
MONARCH_CONTROLLER_CONDITION = FrozenMap({"field": "player", "op": "eq", "value": "$source.controller"})


def retain_monarch_exile(host, actor, objects):
    from ..linked_exile_return_model import ExiledObjectIdentity

    if not objects:
        return
    if len(objects) != 1 or actor not in host.active_seats:
        raise GameRuleError("Monarch exile requires one creature and a resolving controller")
    identity = ExiledObjectIdentity.from_dict(objects[0])
    if identity.matches_exiled_card(host.state.cards.get(identity.object_id)):
        host.state.monarch_exiles.append({"actor": actor, "identity": identity.to_dict()})


def _release_monarch_exiles(host, player):
    from ..linked_exile_return import ZoneTransitionOwner, _eligible_exiled

    pending = host.state.monarch_exiles
    if any(set(row) != {"actor", "identity"} or row["actor"] not in host.state.players for row in pending):
        raise GameRuleError("Invalid monarch exile binding")
    due = [row for row in pending if row["actor"] != player]
    due = [row for row in due if _eligible_exiled(host, [row["identity"]])]
    cards = _eligible_exiled(host, [row["identity"] for row in due])
    pending[:] = [row for row in pending if row["actor"] == player]
    if cards:
        actors = {row["identity"]["object_id"]: row["actor"] for row in due}
        ZoneTransitionOwner(host).move_cards_simultaneously(
            tuple((card.object_id, "battlefield") for card in cards),
            reason="An opponent became the monarch",
            destination_controllers={card.object_id: card.owner for card in cards},
            putting_players={card.object_id: actors[card.object_id] for card in cards},
        )



def dispatch_committed_monarch_transition(host, player, previous):
    listening = host.semantics.programs_for_event(MONARCH_BECAME_EVENT)
    if not listening and not host.state.monarch_exiles:
        return
    if player == previous or host.state.monarch != player or player not in host.active_seats:
        raise GameRuleError("A monarch transition requires its newly committed active player")
    if previous is not None and previous not in host.state.players:
        raise GameRuleError("A monarch transition has an unknown previous player")
    if listening:
        host._dispatch_semantic_event(MONARCH_BECAME_EVENT, {"player": player, "previous": previous})
    if host.state.monarch_exiles:
        _release_monarch_exiles(host, player)


def monarch_became_runtime_dependencies(program):
    if program.event != MONARCH_BECAME_EVENT and MONARCH_BECAME_CAPABILITY not in program.capability_dependencies:
        return ()
    from ..compiler.affected_player_sacrifice_templates import (
        FIXED_AFFECTED_PLAYER_SACRIFICE_CAPABILITY, fixed_affected_player_sacrifice_effect_template,
    )

    template = fixed_affected_player_sacrifice_effect_template("Target player sacrifices a creature of their choice.")
    if ((program.event, program.active_zone) != (MONARCH_BECAME_EVENT, "battlefield")
            or not program.ability_id.startswith("trigger:") or program.cost_schema is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage or program.handlers or FrozenMap(program.event_condition or {}) != MONARCH_CONTROLLER_CONDITION
            or program.target_schema is None or FrozenMap(program.target_schema) != FrozenMap(template.target_schema)
            or type(program.target_schema["count"]) is not int
            or len(program.effects) != 1 or FrozenMap(program.effects[0]) != FrozenMap(template.effects[0])
            or type(program.effects[0]["count"]) is not int):
        raise ValueError("A monarch-triggered sacrifice requires the committed controller and one ordinary player target")
    return (MONARCH_BECAME_CAPABILITY, FIXED_AFFECTED_PLAYER_SACRIFICE_CAPABILITY,
            "trigger.placement.apnap", "target.revalidate_resolution", "zone.change.destination_replacement")
