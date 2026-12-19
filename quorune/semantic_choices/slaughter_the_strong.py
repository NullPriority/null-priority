"""Semantic choice handler for Slaughter the Strong (APNAP keep-total-power, then sacrifice rest)."""

from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.slaughter_the_strong import (
    CAPABILITY,
    HANDLER_ID,
    OPERATION,
    validate_keep_selection,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _creature_powers(query, seat: str) -> dict[str, int]:
    powers: dict[str, int] = {}
    for obj in query.objects(zones=("battlefield",), controller=seat):
        if "creature" not in {str(t).lower() for t in obj.types}:
            continue
        p = obj.effective_power
        powers[obj.ref] = 0 if p is None else int(p)
    return powers


def _next_effect(base: dict, remaining: list[str], to_sacrifice: list[list[str]]):
    return FrozenMap({
        **base,
        "player": remaining[0],
        "_remaining_seats": tuple(remaining),
        "_to_sacrifice": tuple(tuple(pair) for pair in to_sacrifice),
    })


@dataclass(frozen=True, slots=True)
class SlaughterTheStrongChoiceHandler:
    operation: str = OPERATION
    handler_id: str = HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("101.4", "608.2c", "701.14a")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "schema_version", "power_limit", "player", "_remaining_seats", "_to_sacrifice", "_creature_powers",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("power_limit", "creature_powers")
    mutation_path: tuple[str, ...] = ("sacrifice",)
    replay_fixture: str = "slaughter-the-strong"
    test_modules: tuple[str, ...] = ("tests.test_p1_wave12_heavyweights",)

    def prepare(self, effect, context):
        power_limit = effect.get("power_limit")
        if type(power_limit) is not int or power_limit < 0:
            raise SemanticChoiceError("Slaughter the Strong requires a nonnegative integer power limit")
        base = {"op": OPERATION, "schema_version": 1, "power_limit": power_limit}
        if "_remaining_seats" not in effect:
            active = tuple(context.query.active_seats)
            controller = context.stack_controller
            if controller in active:
                idx = active.index(controller)
                order = list(active[idx:] + active[:idx])
            else:
                order = list(active)
            to_sac: list[list[str]] = []
            while order and not _creature_powers(context.query, order[0]):
                order.pop(0)
            if not order:
                return SemanticChoicePreparation(
                    None, FrozenMap(base),
                    auto_continue=AutoContinue("No player controls a creature."),
                )
            if order[0] != context.actor:
                return SemanticChoicePreparation(
                    None, FrozenMap(base),
                    auto_continue=AutoContinue(
                        "Begin APNAP creature choices.",
                        prepend_effects=(_next_effect(base, order, to_sac),),
                    ),
                )
            remaining = tuple(order)
            to_sacrifice: tuple = ()
        else:
            remaining = tuple(effect["_remaining_seats"])
            to_sacrifice = tuple(effect.get("_to_sacrifice") or ())

        if not remaining:
            sac_effects = tuple(
                FrozenMap({"op": "sacrifice", "player": seat, "card": ref})
                for seat, ref in to_sacrifice
            )
            return SemanticChoicePreparation(
                None, FrozenMap(base),
                auto_continue=AutoContinue(
                    "Sacrifice all unchosen creatures.",
                    prepend_effects=sac_effects,
                ),
            )
        seat = remaining[0]
        powers = _creature_powers(context.query, seat)
        if not powers:
            rest = list(remaining[1:])
            sac_list = [list(p) for p in to_sacrifice]
            while rest and not _creature_powers(context.query, rest[0]):
                rest.pop(0)
            if not rest:
                sac_effects = tuple(
                    FrozenMap({"op": "sacrifice", "player": s, "card": r})
                    for s, r in sac_list
                )
                return SemanticChoicePreparation(
                    None, FrozenMap(base),
                    auto_continue=AutoContinue("Sacrifice all unchosen creatures.", prepend_effects=sac_effects),
                )
            return SemanticChoicePreparation(
                None, FrozenMap(base),
                auto_continue=AutoContinue(
                    "Advance to next player with creatures.",
                    prepend_effects=(_next_effect(base, rest, sac_list),),
                ),
            )
        continuation = FrozenMap({
            **base,
            "player": seat,
            "_remaining_seats": remaining,
            "_to_sacrifice": to_sacrifice,
            "_creature_powers": FrozenMap(powers),
        })
        request = SemanticChoiceRequest(
            prompt=f"Choose any number of creatures you control with total power {power_limit} or less to keep.",
            choice=ScalarChoice(field_name="keep", value_type="list", optional=True),
            public_context=FrozenMap({
                "power_limit": power_limit,
                "creature_powers": FrozenMap(powers),
            }),
        )
        return SemanticChoicePreparation(request, continuation)

    def complete(self, continuation, response, query):
        eff = continuation.effect
        power_limit = eff["power_limit"]
        seat = eff["player"]
        powers = {str(k): int(v) for k, v in dict(eff["_creature_powers"]).items()}
        keep_raw = response.get("keep")
        if keep_raw is None:
            keep_raw = []
        try:
            kept = set(validate_keep_selection(keep_raw, creature_powers=powers, power_limit=power_limit))
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        sac_list = [list(p) for p in (eff.get("_to_sacrifice") or ())]
        for ref in sorted(powers):
            if ref not in kept:
                sac_list.append([seat, ref])
        rest = list(eff["_remaining_seats"])[1:]
        while rest and not _creature_powers(query, rest[0]):
            rest.pop(0)
        if not rest:
            sac_effects = tuple(
                FrozenMap({"op": "sacrifice", "player": s, "card": r})
                for s, r in sac_list
            )
            return SemanticChoiceCompletion(prepend_effects=sac_effects)
        base = {"op": OPERATION, "schema_version": 1, "power_limit": power_limit}
        return SemanticChoiceCompletion(
            prepend_effects=(_next_effect(base, rest, sac_list),)
        )
