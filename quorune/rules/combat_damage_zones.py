"""Resolve combat recipient library exile and graveyard counterattacks."""
from ..native_rules import native
native_closed_turn_result = native.native_closed_turn_result

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap
from .artifact_graveyard_cast_activation import artifact_graveyard_cast_effect, artifact_graveyard_cast_target

OPERATION = "combat_damage_zone_result"
COMMON = ("trigger.event.normalized_damage", "trigger.placement.apnap", "zone.change.destination_replacement")


class SourceCombatHit:
    event, zone = "damage.dealt.self", "battlefield"

    @staticmethod
    def condition():
        return {"all": [{"field": "target_kind", "op": "eq", "value": "player"},
                        {"field": "combat", "op": "truthy", "value": True},
                        {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"}]}


class ExileAndRecruit(SourceCombatHit):
    text = ("whenever this creature deals combat damage to a player, exile the top seven cards of "
            "that player's library, then put a creature card from among them onto the battlefield under your control")
    TEMPLATE = "combat-player-exile-seven-recruit-v1"
    DEPENDENCIES = (*COMMON, "trigger.effect.fixed_event")
    targets = None

    @staticmethod
    def effects():
        return ({"op": OPERATION, "action": "recruit", "count": 7},)


class ArtifactGraveyardCast(SourceCombatHit):
    text = ("whenever this creature deals combat damage to a player, choose target artifact card "
            "in your graveyard. you may cast that card this turn")
    TEMPLATE = "combat-player-graveyard-artifact-cast-turn-v1"
    DEPENDENCIES = ("combat.damage.player_target_graveyard_artifact_cast_turn",
                    "trigger.event.normalized_damage", "trigger.placement.apnap", "target.revalidate_resolution")
    targets = artifact_graveyard_cast_target()

    @staticmethod
    def effects():
        return ({"op": OPERATION, "action": "grant_artifact_cast"},)


class GraveyardRetaliation:
    text = ("whenever combat damage is dealt to you or a planeswalker you control, if this card is in your "
            "graveyard, destroy target attacking creature, then put this card on top of your library")
    TEMPLATE = "combat-received-graveyard-destroy-return-v1"
    event, zone = "combat.damage.received", "graveyard"
    DEPENDENCIES = (*COMMON, "target.revalidate_resolution", "trigger.event.normalized_received_damage")
    targets = {"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
               "types_any": ["creature"], "combat_state": "attacking"}

    @staticmethod
    def condition():
        return {"field": "combat_to_owner_or_walker", "op": "truthy", "value": True}

    @staticmethod
    def effects():
        return ({"op": OPERATION, "action": "destroy_attacker"}, {"op": OPERATION, "action": "return_source"})


FAMILIES = (ExileAndRecruit, GraveyardRetaliation, ArtifactGraveyardCast)


def runtime_dependencies(program):
    if not any(e.get("op") == OPERATION for e in program.effects) and not any(
            program.provenance.get("template_id") == family.TEMPLATE for family in FAMILIES):
        return ()
    for family in FAMILIES:
        # Older combat results predate strict template provenance.
        template = family.TEMPLATE if family is ArtifactGraveyardCast else None
        if native_closed_turn_result(program, ("trigger:", family.event, family.zone),
                (family.effects(), family.targets, family.condition()), (CURRENT_ABILITY_FRAGMENT_COVERAGE,), template):
            return family.DEPENDENCIES
    raise ValueError("Combat zone result lost its event, zone or ordered instructions")


def is_closed(program):
    try:
        required = runtime_dependencies(program)
        return bool(required) and set(required) <= set(program.capability_dependencies)
    except (TypeError, KeyError, ValueError):
        return False


def bind(host, item, raw):
    program = host.semantics.get(item.semantic_key)
    ctx = item.context
    if (program is None or not host.semantic_program_is_current_trusted(program) or not is_closed(program)
            or ctx.get("event") != program.event.removesuffix(".self") or ctx.get("currently_resolving") is not True
            or not any(FrozenMap(raw) == FrozenMap(row) for row in program.effects)):
        raise ValueError("Invalid combat damage result")
    if raw["action"] in ("recruit", "grant_artifact_cast"):
        if ctx.get("combat") is not True or ctx.get("target_kind") != "player":
            raise ValueError("Expected a damaged player")
        if raw["action"] == "grant_artifact_cast":
            # Use the original hit even if the source has left before resolution.
            if (len(item.targets) != 1 or not ctx.get("source") or not ctx.get("source_logical_object_id")
                    or ctx.get("source_object_id") != item.source_object_id):
                raise ValueError("Expected one announced artifact and the original combat source")
            return {**artifact_graveyard_cast_effect(), "card": item.targets[0], "source": ctx["source"]}
        return recruit(host, item, raw["count"])
    source = host.state.cards.get(item.source_object_id)
    if (source is None or source.zone != "graveyard" or source.owner != item.controller
            or source.logical_object_id != ctx.get("source_logical_object_id")):
        return None
    if raw["action"] == "destroy_attacker":
        return {"op": "destroy", "card": item.targets[0]}
    return {"op": "move_if_in_zone", "card": source.ref, "from": "graveyard",
            "destination": "library", "position": "top",
            "expected_object_identity": source.logical_object_id,
            "expected_zone_change_counter": source.zone_change_counter}


def recruit(host, item, count):
    seat = item.context["target"]
    if seat not in host.active_seats:
        return None
    library = host.state.players[seat].zones["library"]
    options, branches = [], {}
    for oid in reversed(tuple(library[-count:])):
        card = host.move_card(oid, "exile", reason=item.label, semantic_events=True)
        if card.zone != "exile" or "creature" not in host._type_parts(host._effective_card_data(card)["type_line"])[0]:
            continue
        options.append({"id": card.ref, "label": card.printed_name})
        branches[card.ref] = [{"op": "move_if_in_zone", "card": card.ref, "from": "exile",
            "expected_object_identity": card.logical_object_id,
            "expected_zone_change_counter": card.zone_change_counter,
            "destination": "battlefield", "controller": item.controller}]
    if not options:
        return None
    if len(options) == 1:
        return branches[options[0]["id"]][0]
    return {"op": "choose_option", "player": item.controller, "options": options,
            "then_by_choice": branches, "prompt": "Choose an exiled creature to put onto the battlefield."}
