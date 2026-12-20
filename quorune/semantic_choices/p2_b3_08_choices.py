"""Stage B semantic choice handlers for P2 Bundle ``p2-b3-08`` (``p2-sb-68``).

1. ``DesecrateRealityExileChoiceHandler`` — sequential APNAP per-opponent
   selection of up to one target permanent with an even mana value to exile
   (zero is even; CR 115, 202.3, 608.2b, 701.10a).
2. ``DesecrateRealityAdamantChoiceHandler`` — if at least three colorless mana
   was spent to cast Desecrate Reality, selects one permanent card with an odd
   mana value from the caster's graveyard to return to the battlefield
   (CR 107.4e, 202.3, 608.2c).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_08_runtime import (
    DESECRATE_ADAMANT_DEPS,
    DESECRATE_ADAMANT_HANDLER_ID,
    DESECRATE_ADAMANT_OP,
    DESECRATE_EXILE_DEPS,
    DESECRATE_EXILE_HANDLER_ID,
    DESECRATE_EXILE_OP,
    DESECRATE_REALITY_NAME,
    DesecrateRealityAdamantReturnIntent,
    DesecrateRealityExileIntent,
    PERMANENT_TYPES,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _row_mana_value(row: Any) -> int | None:
    raw = getattr(row, "mana_value", None)
    if raw is None:
        raw = getattr(row, "cmc", None)
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if raw >= 0 else None
    if isinstance(raw, float) and raw.is_integer():
        val = int(raw)
        return val if val >= 0 else None
    return None


def _legal_opponent_even_mv_rows(query: Any, opponent: str) -> list[Any]:
    rows = query.objects(zones=("battlefield",), controller=opponent)
    legal: list[Any] = []
    for row in rows:
        if getattr(row, "phased_out", False):
            continue
        mv = _row_mana_value(row)
        if mv is None or mv % 2 != 0:
            continue
        keywords = {str(k).casefold() for k in (getattr(row, "keywords", ()) or ())}
        if "shroud" in keywords or "hexproof" in keywords:
            continue
        legal.append(row)
    return sorted(legal, key=lambda r: r.ref)


def _legal_graveyard_odd_mv_permanent_rows(query: Any, actor: str) -> list[Any]:
    rows = query.objects(zones=("graveyard",), owner=actor)
    legal: list[Any] = []
    for row in rows:
        types = {str(t).casefold() for t in (getattr(row, "types", ()) or ())}
        if not PERMANENT_TYPES.intersection(types):
            continue
        mv = _row_mana_value(row)
        if mv is None or mv % 2 != 1:
            continue
        legal.append(row)
    return sorted(legal, key=lambda r: r.ref)


def _parse_selected_triples(raw: Any) -> list[tuple[str, str, str]]:
    out: list[tuple[str, str, str]] = []
    for item in raw or ():
        if isinstance(item, (tuple, list)) and len(item) == 3:
            out.append((str(item[0]), str(item[1]), str(item[2])))
    return out


@dataclass(frozen=True, slots=True)
class DesecrateRealityExileChoiceHandler:
    requires_round_responder: bool = False
    operation: str = DESECRATE_EXILE_OP
    handler_id: str = DESECRATE_EXILE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("115.1", "202.3", "608.2b", "701.10a")
    capability_dependencies: tuple[str, ...] = DESECRATE_EXILE_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_08_version",
        "controller",
        "stack_ref",
        "remaining_opponents",
        "current_opponent",
        "selected_targets",
        "_candidate_pairs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("DesecrateRealityExileIntent",)
    replay_fixture: str = "desecrate-reality-exile"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_68",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        stack_ref = str(effect.get("stack_ref") or "")
        if not controller or not stack_ref:
            raise SemanticChoiceError("Desecrate Reality exile effect missing controller or stack_ref")
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the spell controller chooses Desecrate Reality targets")

        selected = _parse_selected_triples(effect.get("selected_targets"))
        if "remaining_opponents" not in effect:
            remaining = tuple(
                p for p in context.query.apnap_order
                if p != controller and p in context.query.active_seats
            )
        else:
            remaining = tuple(str(p) for p in (effect.get("remaining_opponents") or ()))

        while remaining:
            opp = remaining[0]
            rest = remaining[1:]
            if opp not in context.query.active_seats:
                remaining = rest
                continue
            rows = _legal_opponent_even_mv_rows(context.query, opp)
            if not rows:
                remaining = rest
                continue
            candidate_pairs = tuple((r.ref, str(r.logical_object_id)) for r in rows)
            cont = FrozenMap({
                "op": self.operation,
                "p2_b3_08_version": 1,
                "controller": controller,
                "stack_ref": stack_ref,
                "remaining_opponents": rest,
                "current_opponent": opp,
                "selected_targets": tuple(selected),
                "_candidate_pairs": candidate_pairs,
            })
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{DESECRATE_REALITY_NAME}: Exile up to one target permanent "
                        f"controlled by {opp} with an even mana value."
                    ),
                    choice=ObjectChoice(
                        "cards",
                        tuple(ref for ref, _ in candidate_pairs),
                        ("battlefield",),
                        minimum=0,
                        maximum=1,
                        optional=True,
                        visibility="public",
                        owner_relation="opponent",
                    ),
                ),
                continuation_effect=cont,
            )

        intents = (
            (DesecrateRealityExileIntent(actor=controller, stack_ref=stack_ref, targets=tuple(selected)),)
            if selected
            else ()
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap({
                **dict(effect),
                "controller": controller,
                "stack_ref": stack_ref,
                "selected_targets": tuple(selected),
            }),
            auto_continue=AutoContinue(reason="All opponents resolved for Desecrate Reality."),
            preparation_intents=intents,
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        current_opponent = str(effect["current_opponent"])
        candidate_map = {str(ref): str(lid) for ref, lid in (effect.get("_candidate_pairs") or ())}
        selected = _parse_selected_triples(effect.get("selected_targets"))

        chosen_raw = response.get("cards")
        if chosen_raw is None:
            chosen_raw = response.get("refs")
        if chosen_raw is None:
            chosen_raw = ()
        if not isinstance(chosen_raw, (list, tuple)):
            raise SemanticChoiceError("Desecrate Reality target response must be a sequence")
        if len(chosen_raw) > 1:
            raise SemanticChoiceError("Desecrate Reality allows at most one target per opponent")
        for ref in chosen_raw:
            ref_s = str(ref)
            if ref_s not in candidate_map:
                raise SemanticChoiceError(f"Illegal Desecrate Reality target: {ref_s}")
            selected.append((current_opponent, ref_s, candidate_map[ref_s]))

        remaining = tuple(str(p) for p in (effect.get("remaining_opponents") or ()))
        if not remaining:
            intents = (
                (
                    DesecrateRealityExileIntent(
                        actor=str(effect["controller"]),
                        stack_ref=str(effect["stack_ref"]),
                        targets=tuple(selected),
                    ),
                )
                if selected
                else ()
            )
            return SemanticChoiceCompletion(intents=intents)

        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap({
                    "op": self.operation,
                    "p2_b3_08_version": 1,
                    "controller": str(effect["controller"]),
                    "stack_ref": str(effect["stack_ref"]),
                    "remaining_opponents": remaining,
                    "selected_targets": tuple(selected),
                }),
            )
        )


@dataclass(frozen=True, slots=True)
class DesecrateRealityAdamantChoiceHandler:
    requires_round_responder: bool = False
    operation: str = DESECRATE_ADAMANT_OP
    handler_id: str = DESECRATE_ADAMANT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("107.4e", "202.3", "608.2c", "400.7")
    capability_dependencies: tuple[str, ...] = DESECRATE_ADAMANT_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_08_version",
        "controller",
        "stack_ref",
        "colorless_spent",
        "_candidate_pairs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("DesecrateRealityAdamantReturnIntent",)
    replay_fixture: str = "desecrate-reality-adamant"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_68",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        stack_ref = str(effect.get("stack_ref") or "")
        colorless_spent = int(effect.get("colorless_spent", 0))
        if not controller or not stack_ref:
            raise SemanticChoiceError("Desecrate Reality Adamant effect missing controller or stack_ref")
        if colorless_spent < 3:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller}),
                auto_continue=AutoContinue(reason="Adamant not met (fewer than 3 colorless mana spent)."),
                preparation_intents=(),
            )
        rows = _legal_graveyard_odd_mv_permanent_rows(context.query, controller)
        if not rows:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller}),
                auto_continue=AutoContinue(reason="No odd mana value permanent cards in graveyard."),
                preparation_intents=(),
            )
        candidate_pairs = tuple((r.ref, str(r.logical_object_id)) for r in rows)
        cont = FrozenMap({
            "op": self.operation,
            "p2_b3_08_version": 1,
            "controller": controller,
            "stack_ref": stack_ref,
            "colorless_spent": colorless_spent,
            "_candidate_pairs": candidate_pairs,
        })
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{DESECRATE_REALITY_NAME} (Adamant): Return a permanent card with "
                    f"an odd mana value from your graveyard to the battlefield."
                ),
                choice=ObjectChoice(
                    "cards",
                    tuple(ref for ref, _ in candidate_pairs),
                    ("graveyard",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                    visibility="public",
                    owner_relation="self",
                ),
            ),
            continuation_effect=cont,
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        candidate_map = {str(ref): str(lid) for ref, lid in (effect.get("_candidate_pairs") or ())}
        chosen_raw = response.get("cards")
        if chosen_raw is None:
            chosen_raw = response.get("refs")
        if not isinstance(chosen_raw, (list, tuple)) or len(chosen_raw) != 1:
            raise SemanticChoiceError("Must select exactly one permanent card with odd mana value")
        ref_s = str(chosen_raw[0])
        if ref_s not in candidate_map:
            raise SemanticChoiceError(f"Illegal Desecrate Reality Adamant card: {ref_s}")
        return SemanticChoiceCompletion(
            intents=(
                DesecrateRealityAdamantReturnIntent(
                    actor=str(effect["controller"]),
                    stack_ref=str(effect["stack_ref"]),
                    card_ref=ref_s,
                    expected_logical_object_id=candidate_map[ref_s],
                ),
            )
        )


P2_B3_08_CHOICE_HANDLERS: tuple[Any, ...] = (
    DesecrateRealityExileChoiceHandler(),
    DesecrateRealityAdamantChoiceHandler(),
)
