from __future__ import annotations

"""Read-only life-result proof for closed nonlethal loop segments."""

from dataclasses import replace
from typing import Any

from .damage import PreparedDamageBatch
from .entry_copy import copiable_oracle_id
from .life_gain_permission import (
    ControllerLifeTotalProhibition, FixedLifeGainProhibitionSpec, LIFE_GAIN_PROHIBITION_EVENT,
)
from .replacement_effects import ReplacementEffect, replacement_tree_choice
from .semantic_runtime.damage_results import (
    DamageResultReplacementSourceContext, default_damage_result_replacement_registry,
)
from .semantic_runtime.life_replacements import LifeReplacementSourceContext, default_life_replacement_registry


def potential_life_result_effects(host: Any, target: str) -> tuple[ReplacementEffect, ...]:
    """Collect a superset without assuming current static abilities remain active.

    The caller must establish that only the existing loop object leaves and
    returns, ownership and control stay fixed, and no new copy or continuous
    rule can appear. Stationary sources may lose or gain use of their known
    handlers. The returning source may regain its printed characteristics.
    """
    current_seats = tuple(host.active_seats)
    registry = host.semantics
    damage = default_damage_result_replacement_registry()
    life = default_life_replacement_registry()
    program_kinds = (
        ("damage.results", damage, DamageResultReplacementSourceContext),
        ("life.change", life, LifeReplacementSourceContext),
        (LIFE_GAIN_PROHIBITION_EVENT, life, LifeReplacementSourceContext),
    )
    effects: dict[str, ReplacementEffect] = {}
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.controller not in current_seats:
            continue
        identities = tuple(dict.fromkeys((card.oracle_id, copiable_oracle_id(card))))
        for oracle_id in identities:
            for event, owner, context_type in program_kinds:
                programs = registry.runtime_handler_programs_for_oracle(oracle_id, active_zone="battlefield", event=event)
                for program in programs:
                    for index, descriptor in enumerate(program.handlers):
                        context = context_type(card.ref, card.controller, f"{program.key}:{index}")
                        if event == LIFE_GAIN_PROHIBITION_EVENT:
                            for permission in life.lower(descriptor, context):
                                if (not isinstance(permission, (FixedLifeGainProhibitionSpec, ControllerLifeTotalProhibition))
                                        or not permission.permissions(card.controller, current_seats).allows_loss(target)):
                                    raise ValueError("The life-result source could prohibit the approved loss.")
                            continue
                        effect = owner.replacement_effect(descriptor, context)
                        previous = effects.setdefault(effect.effect_id, effect)
                        if previous != effect:
                            raise ValueError("A possible life-result replacement has conflicting source bindings.")
    return tuple(effects.values())


def certify_unit_life_loss_range(
    damage: PreparedDamageBatch, *, target: str, life_before: int, repetitions: int,
    additional_effects: tuple[ReplacementEffect, ...] = (),
) -> None:
    """Prove no collected damage-result replacement can affect a unit ping.

    The native owner supplies the first unit result tree. Additional effects
    overapproximate eligibility of every source in a closed physical domain.
    The proof checks every life total and both possible creature-control values.
    """
    if type(life_before) is not int or type(repetitions) is not int or not 1 <= repetitions < life_before:
        raise ValueError("A fixed life-loss range must be positive and nonlethal.")
    if (len(damage.events) != 1 or damage.journal or damage.result_journal
            or damage.consumed_selections or len(damage.result_events) != 1):
        raise ValueError("The one-damage resource has a changed replacement or result.")
    ping = damage.events[0]
    if (ping.kind != "damage" or ping.affected_player != target
            or ping.affected_object is not None or ping.children or ping.applied_effects
            or ping.payload.get("target_kind") != "player" or ping.payload.get("combat") is not False
            or ping.payload.get("amount") != 1 or ping.payload.get("prevented") != 0):
        raise ValueError("The native damage event has a different target or amount.")
    aftermath, modifiers = damage.aftermath, damage.modifier_plan
    if (aftermath.applications or aftermath.instructions or aftermath.life_batch is not None
            or aftermath.counter_plan is not None or aftermath.counter_removals
            or modifiers.shield_remaining or modifiers.remove_shields or modifiers.remove_redirections):
        raise ValueError("The native damage event has prevention or modifier side effects.")
    root = damage.result_events[0]
    if (root.kind != "damage.results" or root.affected_player != target
            or root.affected_object is not None or root.applied_effects
            or root.payload.get("life_before") != life_before
            or root.payload.get("life_after_without_replacement") != life_before - 1
            or root.payload.get("life_gain_amount") != 0
            or root.payload.get("life_loss_amount") != 1 or len(root.children) != 1):
        raise ValueError("Native damage no longer gives the approved unit loss.")
    leaf = root.children[0]
    if (leaf.kind != "life.change" or leaf.affected_player != target
            or leaf.affected_object is not None or leaf.children or leaf.applied_effects
            or leaf.payload.get("cause") != "damage"
            or leaf.payload.get("direction") != "loss"
            or leaf.payload.get("amount") != 1 or leaf.payload.get("requested_amount") != 1):
        raise ValueError("The fixed unit loss has a different result leaf.")

    common_fields = {"kind", "chooser", "affected_player"}
    domains = {
        "damage.results": set(root.payload) | common_fields,
        "life.change": (set(leaf.payload) - {"damage_event_ids"}) | common_fields,
    }
    effects: dict[str, ReplacementEffect] = {}
    for effect in (*damage.result_effects, *additional_effects):
        fields = domains.get(effect.event_kind)
        if fields is None:
            # Neither the certified root nor its only life leaf is a counter
            # or any other unrelated replacement event.
            continue
        if not set(effect.conditions).issubset(fields):
            raise ValueError("A life-result replacement reads an unsealed field.")
        previous = effects.setdefault(effect.effect_id, effect)
        if previous != effect:
            raise ValueError("The life-result replacement identity has multiple meanings.")
    if not effects:
        return
    candidates = tuple(effects.values())
    for previous_life in range(life_before, life_before - repetitions, -1):
        for controls_creature in (False, True):
            event = replace(
                root, payload={
                    **root.payload,
                    "life_before": previous_life,
                    "life_after_without_replacement": previous_life - 1,
                    "controls_creature": controls_creature,
                },
            )
            if replacement_tree_choice(event, candidates) is not None:
                raise ValueError("A native damage-result replacement applies within the approved life range.")
