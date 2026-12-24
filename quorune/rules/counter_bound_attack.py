"""Commit a counter-bound combat rule and bind current declaration options."""

from ..continuous_effect_model import ContinuousObjectIdentity
from ..continuous_effect_state import commit_continuous_effect
from ..counter_bound_attack_model import CounterBoundAttackRestrictionIntent, ResolvedCounterBoundAttackRestriction
from ..maximum_hand_size import collect_game_rule_effects


def apply_counter_bound_attack_restriction(host, intent: CounterBoundAttackRestrictionIntent):
    candidates = {card.ref: card for card in host.state.cards.values() if card.zone == "battlefield"}
    result = []
    for ref, logical_id in intent.subjects:
        card = candidates.get(ref)
        if (card is None or card.phased_out or card.logical_object_id != logical_id
                or card.counters.get(intent.counter_name, 0) <= 0):
            continue
        identity = ContinuousObjectIdentity(card.object_id, logical_id)
        effect = ResolvedCounterBoundAttackRestriction(
            host._next_ref("CE"), intent.source_id, host._next_zone_timestamp(),
            identity, intent.actor, intent.counter_name,
        )
        commit_continuous_effect(host.state, effect)
        result.append(effect.effect_id)
        host._log(
            intent.actor, "combat.declaration_restriction",
            f"{card.printed_name} cannot attack {intent.actor} or their planeswalkers while marked.",
            {"card": ref, "protected_player": intent.actor, "counter": intent.counter_name},
            importance=1, changed_objects=[ref],
        )
    return tuple(result)


def counter_bound_attack_options(state, attacker, defenders, planeswalkers):
    entries = [
        entry.spec
        for entry in collect_game_rule_effects(state.continuous_effects or ())
        if entry.kind == "counter_bound_attack_restriction" and entry.spec.applies(attacker)
    ]
    if not entries:
        return tuple(defenders)
    protected = {spec.protected_player for spec in entries}
    duty_protected = {spec.protected_player for spec in entries if spec.counter_name == "duty"}
    prohibited = protected | {row["id"] for row in planeswalkers if row["controller"] in protected}
    if duty_protected:
        for card in state.cards.values():
            if (
                card.zone == "battlefield"
                and not card.phased_out
                and not card.face_down
                and card.controller in duty_protected
                and "battle" in str(getattr(card.initial_identity, "type_line", "") or "").casefold()
            ):
                prohibited.add(card.ref)
    return tuple(reference for reference in defenders if reference not in prohibited)
