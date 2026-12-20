from __future__ import annotations

"""Combat attack offer construction and declaration payment coordination extracted from CommanderEngine."""

from typing import TYPE_CHECKING, Any, Callable, Mapping, Sequence

from .. import haste
from ..combat_constraints import DeclarationProblem
from ..combat_relationship_state import eligible_combat_role
from ..declaration_costs import DeclarationCost, declaration_payment_order, execute_declaration_payments
from ..errors import GameRuleError
from .banding import banding_offer
from .enlist import commit_enlist_costs, enlist_offer_rows
from .exert import commit_exert_costs, exert_offer_rows
from .protected_attack_payments import (
    LockedDeclarationPayment,
    commit_declaration_life_payment,
    offered_attack_declaration_costs,
    pay_locked_declaration,
)

if TYPE_CHECKING:
    from ..model import StackItem


def required_attacker_cards(engine: Any, sides: Any) -> list[Any]:
    """CR 506.7. Snapshot effects after payment, independent of legality."""
    return [
        card
        for _, card in sides.controllers(engine, sides.attacking)
        if eligible_combat_role(engine, card) and engine._current_attack_requirements(card)
    ]


def required_attack_override_refs(problem: DeclarationProblem) -> tuple[str, ...]:
    """Return candidate refs strictly required regardless of defender choice."""
    if not problem.requirements or problem.restrictions:
        return ()
    costed = problem.costed_options
    required = {
        req.variable
        for req in problem.requirements
        if req.kind == "choose"
        and req.variable in problem.domains
        and any((req.variable, opt) not in costed for opt in problem.domains[req.variable])
    }
    return tuple(sorted(required))


def build_attack_offer(
    engine: Any,
    seat: str,
    sides: Any,
    problem: DeclarationProblem,
    costs: Sequence[DeclarationCost],
    *,
    candidate_refs: set[str] | None = None,
) -> dict[str, Any]:
    cards = {card.ref: card for _, card in sides.controllers(engine, (seat,))}
    candidates = [
        {
            "id": ref,
            "name": engine.display_name(card.object_id),
            "sick": haste.is_summoning_sick(engine, card),
            "haste": haste.has_effective_haste(engine, card),
        }
        for ref in problem.domains
        if (candidate_refs is None or ref in candidate_refs)
        and (card := cards.get(ref)) is not None
    ]
    planeswalkers, battles, defenders = engine._combat_targets(seat, sides)
    defender_refs = set(defenders)
    attack_banding = banding_offer(engine, candidates)
    own_costs = tuple(
        cost
        for cost in costs
        if cost.payer == seat and (candidate_refs is None or cost.variable in candidate_refs)
    )
    return {
        "candidates": candidates,
        **({"banding": attack_banding} if attack_banding else {}),
        **({"enlist": rows} if (rows := enlist_offer_rows(engine, seat, candidates)) else {}),
        **({"exert": rows} if (rows := exert_offer_rows(engine, seat, candidates)) else {}),
        "defenders": defenders,
        "planeswalker_defenders": [row for row in planeswalkers if row["id"] in defender_refs],
        "battle_defenders": [row for row in battles if row["id"] in defender_refs],
        "declaration_constraints": problem.projection(),
        "declaration_costs": offered_attack_declaration_costs(engine, seat, own_costs),
        "payment": {
            "default": "auto",
            "manual_fields": ["mana", "payment"],
            "spend_context": "combat_declaration",
        },
        **({"restart_team_declaration": True} if len(sides.attacking) > 1 else {}),
    }


def execute_declaration_payment_steps(
    engine: Any,
    *,
    locked: LockedDeclarationPayment,
    response: Mapping[str, Any],
    enlist: Sequence[Any] = (),
    exert: Sequence[Any] = (),
    trigger_batch: list[StackItem] | None = None,
    nonmana_steps: Mapping[str, Callable[[], Any]] | None = None,
) -> dict[str, Any]:
    """Execute mana, life, enlist, exert, and custom non-mana declaration costs in player order."""
    has_mana = any(amount for _, amount in locked.mana)
    has_life = bool(locked.life)
    response_without_order = (
        {key: value for key, value in response.items() if key != "declaration_payment_order"}
        if "declaration_payment_order" in response
        else response
    )
    staged_triggers: list[StackItem] = []
    steps: dict[str, Callable[[], Any]] = {}

    if enlist:
        steps["enlist"] = lambda: commit_enlist_costs(engine, enlist)
    if exert:
        steps["exert"] = lambda: commit_exert_costs(engine, exert, trigger_batch=staged_triggers)

    mana_life_receipt: dict[str, Any] = {}
    if has_mana:
        steps["mana"] = lambda: None
    if has_life:
        steps["life"] = lambda: None

    if nonmana_steps is not None:
        if not isinstance(nonmana_steps, Mapping):
            raise GameRuleError("Non-mana declaration payment steps must be a mapping")
        for step_id, step_fn in nonmana_steps.items():
            if type(step_id) is not str or not step_id.strip():
                raise GameRuleError("Declaration payment id must be a non-empty string")
            if step_id in steps:
                raise GameRuleError(f"Duplicate declaration payment id {step_id!r}")
            if not callable(step_fn):
                raise GameRuleError(f"Declaration payment handler for {step_id!r} is not callable")
            steps[step_id] = step_fn

    resolved_order = declaration_payment_order(response, required=tuple(steps))

    if has_mana and has_life:
        mana_idx = resolved_order.index("mana")
        life_idx = resolved_order.index("life")
        if abs(mana_idx - life_idx) == 1:
            pair_order = [
                kind for kind in resolved_order if kind in ("mana", "life")
            ]
            pair_response = {**response_without_order, "declaration_payment_order": pair_order}

            def _pay_pair() -> dict[str, Any]:
                receipt = pay_locked_declaration(engine, locked, pair_response)
                mana_life_receipt.update(receipt)
                return receipt

            first_key, second_key = pair_order[0], pair_order[1]
            steps[first_key] = _pay_pair
            steps[second_key] = lambda: None
        else:
            mana_only_plan = LockedDeclarationPayment(
                locked.payer, locked.mana, locked.selected, 0, locked.methods,
            )

            def _pay_split_life() -> None:
                commit_declaration_life_payment(engine, locked.payer, locked.life)
                if locked.methods:
                    mana_life_receipt["phyrexian_payments"] = dict(locked.methods)
                    mana_life_receipt["life_payment"] = locked.life

            def _pay_split_mana() -> dict[str, Any]:
                receipt = pay_locked_declaration(engine, mana_only_plan, response_without_order)
                mana_life_receipt.update(receipt)
                return receipt

            steps["life"] = _pay_split_life
            steps["mana"] = _pay_split_mana
    elif has_mana or has_life:
        key = "mana" if has_mana else "life"

        def _pay_single() -> dict[str, Any]:
            receipt = pay_locked_declaration(engine, locked, response_without_order)
            mana_life_receipt.update(receipt)
            return receipt

        steps[key] = _pay_single

    execute_declaration_payments(engine, steps, order=resolved_order)

    if not has_mana and not has_life:
        receipt = pay_locked_declaration(engine, locked, response_without_order)
    else:
        receipt = {
            "costs": [cost.cost_id for cost in locked.selected],
            "requirements": {key: value for key, value in dict(locked.mana).items() if value},
            "payment": {},
            "mana_sources": [],
            **mana_life_receipt,
        }
        if locked.methods:
            receipt["phyrexian_payments"] = dict(locked.methods)
            receipt["life_payment"] = locked.life

    if "declaration_payment_order" in response:
        receipt["declaration_payment_order"] = list(resolved_order)
    else:
        receipt.pop("declaration_payment_order", None)
    if trigger_batch is not None and staged_triggers:
        trigger_batch.extend(staged_triggers)
    return receipt
