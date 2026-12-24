"""One combat-retained red bundle for a completed player attack declaration."""

from ..attack_transition_model import AttackTransitionEvent
from ..replacement.immutable import thaw_value


EVENT = "player.attacks"
CAPABILITY = "mana.production.player_attack_combat_retained"
TEMPLATE = "fixed-player-attack-combat-retained-mana-v1"
VARIANT = "any_player_attack_declaration_combat_mana"
DEPENDENCIES = (
    CAPABILITY, "mana.production.fixed_resolution", "trigger.event.normalized_public_action",
    "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def effect(amount):
    return {"op": "mana", "player": "$controller", "color": "R", "amount": amount,
            "retain_until": "end_of_combat", "source": "$source"}


def closed_effect(effects):
    if len(effects) != 1:
        return False
    amount = effects[0].get("amount")
    return (type(amount) is int and 1 <= amount <= 10
            and thaw_value(effects[0]) == effect(amount))


def program_dependencies(program):
    from .attack_declaration_thresholds import CAPABILITY as THRESHOLD_CAPABILITY
    from .attack_declaration_thresholds import program_dependencies as threshold_dependencies

    if THRESHOLD_CAPABILITY in program.capability_dependencies:
        return threshold_dependencies(program)
    marked = CAPABILITY in program.capability_dependencies
    if program.event != EVENT:
        if marked:
            # The self-attack sacrifice owner also uses combat mana retention.
            from .attack_sacrifice_combat_mana import is_closed_program

            if is_closed_program(program):
                return ()
            raise ValueError("Player-attack mana requires its declaration event")
        return ()
    # CR 508.3c-d shares this event with nonmana triggers. Detect the payload
    # independently of the declared capability so removing its marker still fails.
    from .effect_shape_walkers import nested_effects

    if (not marked and (getattr(program, "provenance", None) or {}).get("template_id") != TEMPLATE
            and not any(row.get("op") in {"mana", "choose_mana"} for row in nested_effects(program.effects))):
        return ()
    if (program.active_zone != "battlefield" or program.target_schema is not None
            or program.cost_schema is not None or program.event_condition is not None
            or program.handlers or program.trigger_limit is not None or not closed_effect(program.effects)):
        raise ValueError("Player-attack mana needs its complete untargeted declaration trigger")
    return DEPENDENCIES


def dispatch_player_attack_declaration(host, event, *, receivers, trigger_batch):
    from .attack_declaration_thresholds import CAPABILITY as THRESHOLD_CAPABILITY, COUNT_FIELD
    from .event_subscriptions import event_has_capability_subscriber

    if not event.assignments:
        return ()
    threshold_subscriber = event_has_capability_subscriber(host, EVENT, THRESHOLD_CAPABILITY)
    mana_subscriber = event_has_capability_subscriber(host, EVENT, CAPABILITY)
    semantics = getattr(host, "semantics", None)
    programs = tuple(semantics.programs_for_event(EVENT)) if semantics is not None else ()
    # General CR 508.3c / 508.3d subscribers outside the two closed legacy capabilities.
    general_subscriber = any(
        CAPABILITY not in program.capability_dependencies
        and THRESHOLD_CAPABILITY not in program.capability_dependencies
        for program in programs
    )
    if not (threshold_subscriber or mana_subscriber or general_subscriber):
        return ()
    context = {"event_id": event.transition_id, "player": event.active_player,
               "attack_transition": event.to_dict()}
    if threshold_subscriber:
        context[COUNT_FIELD] = len(event.assignments)
    if general_subscriber:
        participants_by_id = {p.object_id: p for p in getattr(event, "participants", ())}
        qualifying = tuple(
            (assignment, participant)
            for assignment in event.assignments
            if (participant := participants_by_id.get(assignment.attacker_object_id)) is not None
            and participant.is_creature
            and participant.controller == event.active_player
        )
        if not (threshold_subscriber or mana_subscriber) and not qualifying:
            return ()
        if not threshold_subscriber:
            context[COUNT_FIELD] = len(qualifying)
        context["attacker_refs"] = [p.reference for _assignment, p in qualifying]
        context["attack_types"] = ["creature"] if qualifying else []
        context["attack_keywords"] = sorted({kw for _assignment, p in qualifying for kw in p.keywords})
        context["defending_players"] = sorted({assignment.recipient.defending_player for assignment, _p in qualifying})
        context["recipient_kinds"] = sorted({assignment.recipient.kind.value for assignment, _p in qualifying})
    return host._dispatch_semantic_event(
        EVENT, context,
        sources=receivers, trigger_batch=trigger_batch,
    )


def validate_resolution(host, instruction, *, actor):
    from ..continuous_effect_state import ResolutionEffectSource

    item = host.state.stack[-1] if host.state.stack else None
    program = host.semantics.get(item.semantic_key) if item is not None else None
    if program is None or program.event != EVENT:
        return
    source = ResolutionEffectSource.from_effect(instruction)
    if (item.ref != source.stack_ref or item.kind != "triggered_ability" or item.controller != actor
            or item.context.get("currently_resolving") is not True
            or item.context.get("event") != EVENT or not host.semantic_program_is_current_trusted(program)):
        raise ValueError("Combat-retained declaration mana lost its resolving trigger")
    if program_dependencies(program) != DEPENDENCIES:
        raise ValueError("Only the retained-mana declaration may supply combat mana")
    event = AttackTransitionEvent.from_dict(item.context.get("attack_transition"))
    if not event.assignments or (event.transition_id, event.active_player) != (
            item.context.get("event_id"), item.context.get("player")):
        raise ValueError("Combat-retained mana requires a genuine nonempty attack declaration")
    if (instruction.get("player"), instruction.get("color"), instruction.get("amount"),
            instruction.get("spend_restriction")) != (actor, "R", program.effects[0]["amount"], None):
        raise ValueError("Combat-retained declaration mana changed its controller or bundle")
