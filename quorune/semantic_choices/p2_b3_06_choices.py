"""Stage B semantic choice handlers for P2 Bundle ``p2-b3-06`` (``p2-sb-66``).

1. ``WilfredMottUpkeepChoiceHandler`` — puts a time counter on Wilfred Mott
   (via ``WilfredMottAddCounterIntent``), privately peeks at the top X cards of
   the controller's library (where X is the committed time counter count, or LKI),
   offers an optional selection of one nonland permanent card with mana value 3
   or less, and emits ``WilfredMottResolveIntent`` to put the chosen card onto the
   battlefield and the rest on the bottom in a random order.
2. ``ZygonBodyPrintChoiceHandler`` — selects another target creature on the
   battlefield to tap, put a stun counter on, and copy for as long as it remains
   tapped (emits ``ZygonBodyPrintIntent``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_06_runtime import (
    WILFRED_NAME,
    WILFRED_TIME_COUNTER,
    WILFRED_UPKEEP_DEPS,
    WILFRED_UPKEEP_HANDLER_ID,
    WILFRED_UPKEEP_OP,
    WilfredMottAddCounterIntent,
    WilfredMottResolveIntent,
    ZYGON_BODY_PRINT_DEPS,
    ZYGON_BODY_PRINT_HANDLER_ID,
    ZYGON_BODY_PRINT_OP,
    ZYGON_NAME,
    ZygonBodyPrintIntent,
    is_wilfred_eligible_card,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _legal_zygon_target_rows(
    query: Any,
    *,
    actor: str,
    source_object_id: str,
) -> list[Any]:
    rows = query.objects(zones=("battlefield",))
    legal: list[Any] = []
    for row in rows:
        if getattr(row, "phased_out", False):
            continue
        if str(getattr(row, "object_id", "")) == source_object_id:
            continue
        types = {str(t).casefold() for t in (getattr(row, "types", ()) or ())}
        if "creature" not in types:
            continue
        keywords = {str(k).casefold() for k in (getattr(row, "keywords", ()) or ())}
        if "shroud" in keywords:
            continue
        if "hexproof" in keywords and getattr(row, "controller", None) != actor:
            continue
        legal.append(row)
    return sorted(legal, key=lambda r: r.ref)


def _row_type_line(row: Any) -> str:
    tl = getattr(row, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    types = getattr(row, "types", ()) or ()
    return " ".join(str(t) for t in types)


def _row_mana_value(row: Any) -> int | None:
    raw = getattr(row, "mana_value", None)
    if raw is None:
        raw = getattr(row, "cmc", None)
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        return int(raw)
    return None


# ---------------------------------------------------------------------------
# 1. Wilfred Mott upkeep choice handler
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WilfredMottUpkeepChoiceHandler:
    requires_round_responder: bool = False
    family: str = "triggered_ability"
    event: str = "step.begin"
    operation: str = WILFRED_UPKEEP_OP
    handler_id: str = WILFRED_UPKEEP_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.1", "603.2", "608.2h", "701.16")
    capability_dependencies: tuple[str, ...] = WILFRED_UPKEEP_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_06_version",
        "stage",
        "player",
        "controller",
        "stack_ref",
        "source_object_id",
        "source_logical_object_id",
        "source_ref",
        "lki_time_counters",
        "looked_refs",
        "candidate_refs",
    )
    private_data: tuple[str, ...] = ("looked_refs", "candidate_refs")
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("WilfredMottAddCounterIntent", "WilfredMottResolveIntent")
    replay_fixture: str = "wilfred-mott-upkeep"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_66",)

    def describe(self) -> dict[str, Any]:
        return {
            "handler_id": self.handler_id,
            "operation": self.operation,
            "family": self.family,
            "event": self.event,
            "schema_version": self.schema_version,
            "rule_references": list(self.rule_references),
            "capability_dependencies": list(self.capability_dependencies),
        }

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the trigger controller resolves Wilfred Mott's upkeep trigger")

        stage = str(effect.get("stage") or "init")
        source_oid = str(effect.get("source_object_id") or "")
        source_lid = str(effect.get("source_logical_object_id") or "")
        stack_ref = str(effect.get("stack_ref") or context.stack_ref)

        if stage == "init":
            src_row = next(
                (
                    r for r in context.query.objects(zones=("battlefield",))
                    if str(getattr(r, "object_id", "")) == source_oid
                    and not getattr(r, "phased_out", False)
                    and (not source_lid or str(getattr(r, "logical_object_id", "")) == source_lid)
                ),
                None,
            )
            cont = FrozenMap({
                **dict(effect),
                "controller": controller,
                "stack_ref": stack_ref,
                "stage": "choose",
            })
            intents: tuple[Any, ...] = ()
            if src_row is not None:
                intents = (
                    WilfredMottAddCounterIntent(
                        actor=controller,
                        stack_ref=stack_ref,
                        source_object_id=source_oid,
                        source_logical_object_id=source_lid,
                        reason=WILFRED_NAME,
                    ),
                )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason="Put a time counter on Wilfred Mott before looking at library."),
                preparation_intents=intents,
            )

        # Stage == "choose": determine X from committed time counters (or LKI).
        src_row = next(
            (
                r for r in context.query.objects(zones=("battlefield",))
                if str(getattr(r, "object_id", "")) == source_oid
                and not getattr(r, "phased_out", False)
                and (not source_lid or str(getattr(r, "logical_object_id", "")) == source_lid)
            ),
            None,
        )
        if src_row is not None:
            counters = getattr(src_row, "counters", None) or {}
            x_val = int(counters.get(WILFRED_TIME_COUNTER, 0) or 0)
        else:
            x_val = int(effect.get("lki_time_counters", 0) or 0)

        lib_rows = list(context.query.objects(zones=("library",), owner=controller))
        if x_val <= 0 or not lib_rows:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller, "stage": "done"}),
                auto_continue=AutoContinue(reason="No cards to look at for Wilfred Mott."),
                preparation_intents=(
                    WilfredMottResolveIntent(
                        actor=controller,
                        stack_ref=stack_ref,
                        looked_refs=(),
                        chosen_ref=None,
                        reason=WILFRED_NAME,
                    ),
                ),
            )

        # Top of library is the end of the library list in Quorune.
        top_rows = list(reversed(lib_rows[-x_val:]))
        looked_refs = tuple(r.ref for r in top_rows)
        cand_refs = sorted(
            r.ref
            for r in top_rows
            if is_wilfred_eligible_card(_row_type_line(r), _row_mana_value(r))
        )

        if not cand_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller, "stage": "done"}),
                auto_continue=AutoContinue(reason="No eligible nonland permanent card with mana value 3 or less among looked-at cards."),
                preparation_intents=(
                    WilfredMottResolveIntent(
                        actor=controller,
                        stack_ref=stack_ref,
                        looked_refs=looked_refs,
                        chosen_ref=None,
                        reason=WILFRED_NAME,
                    ),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Wilfred Mott — You may put a nonland permanent card with mana value 3 or less "
                f"from among the top {len(looked_refs)} card(s) of your library onto the battlefield."
            ),
            choice=ObjectChoice(
                field_name="selected_refs",
                legal_refs=tuple(cand_refs),
                zones=("library",),
                minimum=0,
                maximum=1,
                optional=True,
                visibility="actor_private",
            ),
            public_context=FrozenMap({
                "handler_id": self.handler_id,
                "card_name": WILFRED_NAME,
                "looked_count": len(looked_refs),
            }),
        )
        cont = FrozenMap({
            **dict(effect),
            "controller": controller,
            "stack_ref": stack_ref,
            "stage": "choose",
            "looked_refs": list(looked_refs),
            "candidate_refs": list(cand_refs),
        })
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=cont,
            auto_continue=None,
            preparation_intents=(),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or context.stack_controller)
        stack_ref = str(effect.get("stack_ref") or context.stack_ref)
        looked_refs = tuple(str(r) for r in (effect.get("looked_refs") or ()))
        cand_set = {str(r) for r in (effect.get("candidate_refs") or ())}

        raw_selected = response.get("selected_refs")
        if raw_selected is None:
            raw_selected = response.get("refs")
        if raw_selected is None and "ref" in response:
            raw_selected = [response["ref"]] if response["ref"] is not None else []
        selected = [str(r) for r in (raw_selected or ())]
        if len(selected) > 1:
            raise SemanticChoiceError("Choose at most one card for Wilfred Mott")
        chosen_ref: str | None = None
        if selected:
            if selected[0] not in cand_set or selected[0] not in looked_refs:
                raise SemanticChoiceError(f"Card {selected[0]!r} is not an eligible looked-at card for Wilfred Mott")
            chosen_ref = selected[0]

        return SemanticChoiceCompletion(
            intents=(
                WilfredMottResolveIntent(
                    actor=controller,
                    stack_ref=stack_ref,
                    looked_refs=looked_refs,
                    chosen_ref=chosen_ref,
                    reason=WILFRED_NAME,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 2. Zygon Infiltrator Body-print choice handler
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ZygonBodyPrintChoiceHandler:
    requires_round_responder: bool = False
    family: str = "activated_ability"
    event: str = "activate"
    operation: str = ZYGON_BODY_PRINT_OP
    handler_id: str = ZYGON_BODY_PRINT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.1d", "307.5", "602.2", "608.2b", "707.2")
    capability_dependencies: tuple[str, ...] = ZYGON_BODY_PRINT_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_06_version",
        "stage",
        "player",
        "controller",
        "stack_ref",
        "source_object_id",
        "source_logical_object_id",
        "source_ref",
        "prebound_target",
        "legal_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("ZygonBodyPrintIntent",)
    replay_fixture: str = "zygon-infiltrator-body-print"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_66",)

    def describe(self) -> dict[str, Any]:
        return {
            "handler_id": self.handler_id,
            "operation": self.operation,
            "family": self.family,
            "event": self.event,
            "schema_version": self.schema_version,
            "rule_references": list(self.rule_references),
            "capability_dependencies": list(self.capability_dependencies),
        }

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the ability controller chooses a target for Zygon Infiltrator")

        stack_ref = str(effect.get("stack_ref") or context.stack_ref)
        source_oid = str(effect.get("source_object_id") or "")
        source_lid = str(effect.get("source_logical_object_id") or "")

        prebound = effect.get("prebound_target")
        if prebound:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller, "stage": "done"}),
                auto_continue=AutoContinue(reason="Resolved Zygon Infiltrator pre-bound target."),
                preparation_intents=(
                    ZygonBodyPrintIntent(
                        actor=controller,
                        stack_ref=stack_ref,
                        source_object_id=source_oid,
                        source_logical_object_id=source_lid,
                        target_ref=str(prebound),
                        reason=ZYGON_NAME,
                    ),
                ),
            )

        legal_rows = _legal_zygon_target_rows(
            context.query,
            actor=controller,
            source_object_id=source_oid,
        )
        if not legal_rows:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller, "stage": "done"}),
                auto_continue=AutoContinue(reason="No other legal target creature for Zygon Infiltrator."),
                preparation_intents=(
                    ZygonBodyPrintIntent(
                        actor=controller,
                        stack_ref=stack_ref,
                        source_object_id=source_oid,
                        source_logical_object_id=source_lid,
                        target_ref=None,
                        reason=ZYGON_NAME,
                    ),
                ),
            )

        legal_refs = tuple(r.ref for r in legal_rows)
        request = SemanticChoiceRequest(
            prompt="Zygon Infiltrator — Choose another target creature to tap, put a stun counter on, and copy.",
            choice=ObjectChoice(
                field_name="selected_refs",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                optional=False,
                visibility="public",
            ),
            public_context=FrozenMap({
                "handler_id": self.handler_id,
                "card_name": ZYGON_NAME,
            }),
        )
        cont = FrozenMap({
            **dict(effect),
            "controller": controller,
            "stack_ref": stack_ref,
            "stage": "target",
            "legal_refs": list(legal_refs),
        })
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=cont,
            auto_continue=None,
            preparation_intents=(),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or context.stack_controller)
        stack_ref = str(effect.get("stack_ref") or context.stack_ref)
        source_oid = str(effect.get("source_object_id") or "")
        source_lid = str(effect.get("source_logical_object_id") or "")
        legal_set = {str(r) for r in (effect.get("legal_refs") or ())}

        raw_selected = response.get("selected_refs")
        if raw_selected is None:
            raw_selected = response.get("refs")
        if raw_selected is None and "ref" in response:
            raw_selected = [response["ref"]] if response["ref"] is not None else []
        selected = [str(r) for r in (raw_selected or ())]
        if len(selected) != 1 or selected[0] not in legal_set:
            raise SemanticChoiceError("Choose exactly one legal target creature for Zygon Infiltrator")

        return SemanticChoiceCompletion(
            intents=(
                ZygonBodyPrintIntent(
                    actor=controller,
                    stack_ref=stack_ref,
                    source_object_id=source_oid,
                    source_logical_object_id=source_lid,
                    target_ref=selected[0],
                    reason=ZYGON_NAME,
                ),
            ),
        )


P2_B3_06_CHOICE_HANDLERS = (
    WilfredMottUpkeepChoiceHandler(),
    ZygonBodyPrintChoiceHandler(),
)
