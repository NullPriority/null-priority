"""Plunge into Darkness: modal Entwine instant (sacrifice/gain life or pay life/look/pick/exile)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from ..entwine_model import ENTWINE_FIXED_CAPABILITY, ENTWINE_FIXED_MECHANIC, EntwineModeCost
from ..errors import GameRuleError
from ..life_state import LifeStateError, pay_life_cost
from ..util import mana_cost_to_vector
from .rdup_6_common import controlled_battlefield_creatures, validate_unique_ref_selection


CAPABILITY = "spell.modal.entwine_plunge_into_darkness"
SAC_GAIN_CAPABILITY = "effect.sacrifice_any_creatures_gain_life_each"
PAY_LOOK_CAPABILITY = "effect.pay_any_life_look_pick_exile_rest"
SAC_GAIN_OPERATION = "plunge_sacrifice_creatures_gain_life"
PAY_LOOK_OPERATION = "plunge_pay_life_look_pick_exile"
SAC_GAIN_HANDLER_ID = "choice.spell.plunge-sacrifice-gain-life.v1"
PAY_LOOK_HANDLER_ID = "choice.spell.plunge-pay-life-look-pick.v1"
SAC_GAIN_MECHANIC = "plunge-sacrifice-any-creatures-gain-3-life-each"
PAY_LOOK_MECHANIC = "plunge-pay-any-life-look-pick-exile-rest"
LIFE_PER_CREATURE = 3

DEPENDENCIES = (
    CAPABILITY,
    SAC_GAIN_CAPABILITY,
    PAY_LOOK_CAPABILITY,
    ENTWINE_FIXED_CAPABILITY,
    "choice.modal.fixed_nonrepeating",
    "life.change.effect",
    "permanent.exile.effect",
    "zone.change.destination_replacement",
)


def entwine_cost() -> EntwineModeCost:
    vector, complex_symbols = mana_cost_to_vector("{B}")
    if complex_symbols:
        raise RuntimeError("Plunge into Darkness entwine cost must be fixed mana")
    return EntwineModeCost(("mode_1", "mode_2"), vector)


def sac_gain_effect_spec(*, life_per_creature: int = LIFE_PER_CREATURE) -> dict[str, object]:
    return {
        "op": SAC_GAIN_OPERATION,
        "schema_version": 1,
        "player": "$controller",
        "controller": "$controller",
        "life_per_creature": life_per_creature,
        "stage": "choose",
    }


def pay_look_effect_spec() -> dict[str, object]:
    return {
        "op": PAY_LOOK_OPERATION,
        "schema_version": 1,
        "player": "$controller",
        "controller": "$controller",
        "stage": "pay_life",
    }


def cost_schema() -> dict[str, object]:
    return {"entwine": entwine_cost().to_dict()}


def target_schema() -> dict[str, object]:
    return {
        "mode_count": 1,
        "min_modes": 1,
        "max_modes": 2,
        "modes": {
            "mode_1": {
                "groups": [],
                "effects": [sac_gain_effect_spec()],
                "mechanics": [SAC_GAIN_MECHANIC],
            },
            "mode_2": {
                "groups": [],
                "effects": [pay_look_effect_spec()],
                "mechanics": [PAY_LOOK_MECHANIC],
            },
        },
    }


def modal_dependencies(schema):
    """Validate both ordered instructions, including amounts, controller and entry stages."""
    from ..replacement.immutable import thaw_value
    from ..util import stable_json

    if not isinstance(schema, Mapping) or not isinstance(schema.get("modes"), Mapping):
        return ()
    modes = schema["modes"]
    if not any(isinstance(mode, Mapping) and isinstance(mode.get("effects"), (tuple, list))
               and any(isinstance(effect, Mapping) and effect.get("op") in (SAC_GAIN_OPERATION, PAY_LOOK_OPERATION)
                       for effect in mode["effects"]) for mode in modes.values()):
        return ()
    if stable_json(thaw_value(schema)) != stable_json(target_schema()):
        raise ValueError("Expected both complete sacrifice and private look instructions")
    entwine_cost().validate_schema(schema)
    return DEPENDENCIES


def program_dependencies(program):
    required = modal_dependencies(program.target_schema)
    if not required and CAPABILITY not in program.capability_dependencies:
        return ()
    if (not required or program.effects or program.handlers or program.event_condition is not None
            or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:")
            or not {SAC_GAIN_MECHANIC, PAY_LOOK_MECHANIC, ENTWINE_FIXED_MECHANIC} <= set(program.coverage)
            or not isinstance(program.cost_schema, Mapping) or set(program.cost_schema) != {"entwine"}
            or EntwineModeCost.from_dict(program.cost_schema["entwine"]) != entwine_cost()):
        raise ValueError("The two modes require the printed Entwine price and untargeted spell")
    return required


def validate_sacrifice_selection(
    selected_raw: Any,
    *,
    controlled_creatures: Sequence[str],
) -> tuple[str, ...]:
    return validate_unique_ref_selection(
        selected_raw,
        allowed_refs=controlled_creatures,
        allow_none=True,
        sequence_error="Sacrifice selection must be a list of creature refs",
        item_error="Each sacrificed creature must be a canonical ref",
        duplicate_template="Duplicate creature ref in sacrifice selection: {ref}",
        disallowed_template="Creature is not a controlled creature on the battlefield: {ref}",
    )


def validate_life_payment_amount(amount_raw: Any, *, max_payable: int) -> int:
    if type(amount_raw) is not int or amount_raw < 0:
        raise ValueError("Life payment must be a nonnegative integer")
    if amount_raw > max_payable:
        raise ValueError(f"Cannot pay {amount_raw} life when at most {max_payable} life is payable")
    return amount_raw


def validate_look_pick(pick_raw: Any, *, cohort_refs: Sequence[str]) -> str:
    if type(pick_raw) is not str or not pick_raw:
        raise ValueError("Must choose exactly one looked-at card to put into hand")
    if pick_raw not in set(cohort_refs):
        raise ValueError(f"Chosen card is not among the looked-at cards: {pick_raw}")
    return pick_raw


def execute_plunge_sacrifice(
    host,
    actor: str,
    selected_refs: Sequence[str],
    *,
    life_per_creature: int = LIFE_PER_CREATURE,
    source_ref: str | None = None,
) -> dict[str, Any]:
    """Sacrifice chosen controlled creatures simultaneously and gain 3 life for each sacrificed."""
    if type(life_per_creature) is not int or life_per_creature < 0:
        raise GameRuleError("Invalid life per sacrificed creature")
    creatures = controlled_battlefield_creatures(host, actor)
    controlled = [card.ref for card in creatures]
    by_ref = {card.ref: card for card in creatures}
    chosen = validate_sacrifice_selection(list(selected_refs), controlled_creatures=controlled)
    if not chosen:
        return {"sacrificed": (), "life_gained": 0}
    from ..zone_transitions import ZoneTransitionOwner

    pairs = [(by_ref[ref].object_id, "graveyard") for ref in chosen]
    # Preserve pre-move logical identities so replacements (e.g. Rest in Peace -> exile)
    # still count as sacrificed creatures (CR 701.17a / 608.2h).
    ZoneTransitionOwner(host).move_cards_simultaneously(
        pairs,
        reason="sacrifice (Plunge into Darkness)",
    )
    sacrificed = tuple(
        ref for ref in chosen
        if host.state.cards.get(by_ref[ref].object_id) is None
        or host.state.cards[by_ref[ref].object_id].zone != "battlefield"
    )
    life_gained = 0
    if sacrificed and life_per_creature > 0:
        amount = len(sacrificed) * life_per_creature
        from ..life_state import LifeChange, commit_life_changes, plan_life_changes

        plan = plan_life_changes(host, (LifeChange(player=actor, amount=amount),))
        transitions = commit_life_changes(host, plan)
        life_gained = sum(max(0, t.after - t.before) for t in transitions)
    return {"sacrificed": sacrificed, "life_gained": life_gained}


def execute_plunge_pay_life_and_reveal(
    host,
    actor: str,
    amount: int,
    *,
    source_ref: str | None = None,
) -> tuple[str, ...]:
    """Pay chosen life through canonical life payment owner, return top min(amount, lib) refs (top-first)."""
    current_life = int(host.state.players[actor].life)
    max_payable = max(0, current_life)
    paid = validate_life_payment_amount(amount, max_payable=max_payable)
    if paid == 0:
        return ()
    try:
        pay_life_cost(host, actor, paid, source_ref=source_ref)
    except LifeStateError as exc:
        raise GameRuleError(str(exc)) from exc
    library = host.state.players[actor].zones["library"]
    if not library:
        return ()
    take = min(paid, len(library))
    top_oids = list(reversed(library[-take:]))
    cohort: list[str] = []
    for oid in top_oids:
        card = host.state.cards.get(oid)
        if card is not None:
            if actor not in card.known_to:
                card.known_to.append(actor)
            cohort.append(card.ref)
    return tuple(cohort)


def execute_plunge_pick_and_exile(
    host,
    actor: str,
    cohort_refs: Sequence[str],
    pick_ref: str,
    *,
    source_ref: str | None = None,
) -> dict[str, Any]:
    """Put the chosen looked-at card into hand (private) and exile the rest."""
    if not cohort_refs:
        return {"hand": None, "exiled": ()}
    chosen = validate_look_pick(pick_ref, cohort_refs=cohort_refs)
    by_ref = {
        c.ref: c for c in host.state.cards.values()
        if c.ref in set(cohort_refs) and c.zone == "library" and c.owner == actor
    }
    if chosen not in by_ref:
        raise GameRuleError(f"Chosen card is no longer in library: {chosen}")
    from ..zone_transitions import ZoneTransitionOwner

    owner = ZoneTransitionOwner(host)
    chosen_card = by_ref[chosen]
    owner.move_card(chosen_card.object_id, "hand", reason="Plunge into Darkness")
    rest_pairs = [
        (by_ref[ref].object_id, "exile")
        for ref in cohort_refs
        if ref != chosen and ref in by_ref
    ]
    if rest_pairs:
        owner.move_cards_simultaneously(rest_pairs, reason="Plunge into Darkness")
    exiled = tuple(
        ref for ref in cohort_refs
        if ref != chosen and ref in by_ref
        and host.state.cards[by_ref[ref].object_id].zone == "exile"
    )
    # Keep chosen card private to actor in hand; exiled cards are public.
    hand_card = host.state.cards.get(chosen_card.object_id)
    if hand_card is not None and hand_card.zone == "hand":
        hand_card.known_to = [actor]
        hand_card.revealed_to = [actor]
    return {"hand": chosen, "exiled": exiled}
