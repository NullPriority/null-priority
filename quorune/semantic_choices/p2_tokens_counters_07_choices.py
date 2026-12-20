"""Consolidated P2 Stage B choices module: p2_tokens_counters_07_choices.

Bundles: p2_b3_06_choices, p2_b4_17_choices, p2_b5_52_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_tokens_counters_17_runtime import (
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
from ..semantic_runtime.p2_tokens_counters_06_runtime import (
    RIDE_THE_AVALANCHE_HANDLER_ID,
    RIDE_THE_AVALANCHE_NAME,
    RIDE_THE_AVALANCHE_OP,
    RIDE_THE_AVALANCHE_TRIGGER_HANDLER_ID,
    RIDE_THE_AVALANCHE_TRIGGER_OP,
    RideTheAvalancheIntent,
    RideTheAvalancheTriggerIntent,
    SONG_OF_INSPIRATION_HANDLER_ID,
    SONG_OF_INSPIRATION_NAME,
    SONG_OF_INSPIRATION_OP,
    SongOfInspirationIntent,
    battlefield_creature_refs,
    deterministic_d20_roll,
    graveyard_permanent_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.p2_tokens_counters_08_runtime import (
    ANIMAL_ATTENDANT_CAPABILITY,
    ANIMAL_ATTENDANT_HANDLER_ID,
    ANIMAL_ATTENDANT_NAME,
    ANIMAL_ATTENDANT_OP,
    ANIMAL_ATTENDANT_SPEND_HANDLER_ID,
    ANIMAL_ATTENDANT_SPEND_OP,
    MANA_COLOR_OPTIONS,
    THE_BLUE_SPIRIT_DRAW_CAPABILITY,
    THE_BLUE_SPIRIT_DRAW_HANDLER_ID,
    THE_BLUE_SPIRIT_DRAW_OP,
    THE_BLUE_SPIRIT_FLASH_CAPABILITY,
    THE_BLUE_SPIRIT_FLASH_HANDLER_ID,
    THE_BLUE_SPIRIT_FLASH_OP,
    THE_BLUE_SPIRIT_NAME,
    AnimalAttendantManaIntent,
    AnimalAttendantSpendIntent,
    TheBlueSpiritDrawIntent,
    TheBlueSpiritFlashIntent,
    _card_by_object_id_or_ref,
    _card_controller,
    _current_turn_sequence,
    can_cast_creature_as_though_flash,
    creature_spells_cast_this_turn,
    is_combat_phase,
    is_nontoken_creature,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .p2_choice_helpers_1 import shared_extract_str_01e289f5 as _extract_str


# === p2_b3_06_choices ===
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


# === p2_b4_17_choices ===
def _extract_actor_and_ids(effect: Mapping[str, Any], card_name: str) -> tuple[str, str, str]:
    actor = effect.get("_actor") or effect.get("player")
    if type(actor) is not str or not actor:
        raise SemanticChoiceError(f"{card_name} requires a valid controller")
    source_object_id = str(
        effect.get("_source_object_id")
        or effect.get("_stack_ref")
        or card_name.lower().replace(" ", "-")
    )
    stack_ref = str(effect.get("_stack_ref") or source_object_id)
    return actor, source_object_id, stack_ref


def _extract_d20_roll(
    effect: Mapping[str, Any],
    context: Any,
    *,
    source_object_id: str,
    stack_ref: str,
) -> int:
    override = effect.get("_d20_override")
    if override is not None:
        if type(override) is not int or not (1 <= override <= 20):
            raise SemanticChoiceError(
                "Song of Inspiration _d20_override must be an integer between 1 and 20"
            )
        return override
    query = getattr(context, "query", context)
    return deterministic_d20_roll(
        query,
        source_object_id=source_object_id,
        stack_ref=stack_ref,
    )


def _unwrap_continuation_effect(continuation: Any) -> Mapping[str, Any]:
    return continuation.effect if hasattr(continuation, "effect") else continuation


# ---------------------------------------------------------------------------
# 1a. Ride the Avalanche (spell resolution)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RideTheAvalancheChoiceHandler:
    operation: str = RIDE_THE_AVALANCHE_OP
    handler_id: str = RIDE_THE_AVALANCHE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("400.7", "603.7", "603.7a", "702.8")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "p2_b4_17_version",
        "player",
        "_actor",
        "_source_object_id",
        "_stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt",)
    mutation_path: tuple[str, ...] = ("RideTheAvalancheIntent",)
    replay_fixture: str = "ride-the-avalanche"
    test_modules: tuple[str, ...] = ()

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_17_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_17_version for Ride the Avalanche")
        actor, source_object_id, stack_ref = _extract_actor_and_ids(effect, RIDE_THE_AVALANCHE_NAME)
        cont = dict(effect)
        cont["_actor"] = actor
        cont["_source_object_id"] = source_object_id
        cont["_stack_ref"] = stack_ref
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{RIDE_THE_AVALANCHE_NAME}: Confirm resolving (your next spell this turn "
                    "can be cast as though it had flash and triggers +X/+X counters)."
                ),
                choice=ScalarChoice(
                    field_name="confirm",
                    legal_values=("resolve",),
                    value_type="string",
                ),
                public_context=FrozenMap(
                    {
                        "card_name": RIDE_THE_AVALANCHE_NAME,
                        "actor": actor,
                        "source_object_id": source_object_id,
                        "stack_ref": stack_ref,
                    }
                ),
            ),
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        if response.get("confirm") != "resolve":
            raise SemanticChoiceError("Ride the Avalanche confirmation requires confirm='resolve'")
        effect = _unwrap_continuation_effect(continuation)
        actor, source_object_id, stack_ref = _extract_actor_and_ids(effect, RIDE_THE_AVALANCHE_NAME)
        intent = RideTheAvalancheIntent(
            actor=actor,
            source_object_id=source_object_id,
            stack_ref=stack_ref,
            reason=f"{RIDE_THE_AVALANCHE_NAME} resolution",
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 1b. Ride the Avalanche (delayed trigger)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RideTheAvalancheTriggerChoiceHandler:
    operation: str = RIDE_THE_AVALANCHE_TRIGGER_OP
    handler_id: str = RIDE_THE_AVALANCHE_TRIGGER_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.7", "603.7a", "122.1a")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "p2_b4_17_version",
        "player",
        "_actor",
        "_source_object_id",
        "_stack_ref",
        "_spell_object_id",
        "_mana_value",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "current_player",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("RideTheAvalancheTriggerIntent",)
    replay_fixture: str = "ride-the-avalanche-trigger"
    test_modules: tuple[str, ...] = ()

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_17_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_17_version for Ride the Avalanche trigger")
        actor, source_object_id, stack_ref = _extract_actor_and_ids(effect, RIDE_THE_AVALANCHE_NAME)
        mana_value = effect.get("_mana_value", 0)
        if type(mana_value) is not int or mana_value < 0:
            raise SemanticChoiceError(
                "Ride the Avalanche trigger _mana_value must be a nonnegative integer"
            )

        query = getattr(context, "query", context)
        candidates = battlefield_creature_refs(query)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="No creatures on the battlefield for Ride the Avalanche delayed trigger",
                    prepend_effects=(),
                ),
                continuation_effect=None,
            )

        cont = dict(effect)
        cont["_actor"] = actor
        cont["_source_object_id"] = source_object_id
        cont["_stack_ref"] = stack_ref
        cont["_mana_value"] = mana_value
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{RIDE_THE_AVALANCHE_NAME}: Choose up to one target creature "
                    f"to get {mana_value} +1/+1 counter(s)."
                ),
                choice=ObjectChoice(
                    field_name="target_refs",
                    legal_refs=candidates,
                    zones=("battlefield",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    distinct=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": RIDE_THE_AVALANCHE_NAME,
                        "actor": actor,
                        "source_object_id": source_object_id,
                        "stack_ref": stack_ref,
                        "mana_value": mana_value,
                    }
                ),
            ),
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = _unwrap_continuation_effect(continuation)
        actor, source_object_id, stack_ref = _extract_actor_and_ids(effect, RIDE_THE_AVALANCHE_NAME)
        mana_value = effect.get("_mana_value", 0)
        if type(mana_value) is not int or mana_value < 0:
            raise SemanticChoiceError(
                "Ride the Avalanche trigger _mana_value must be a nonnegative integer"
            )

        raw_refs = response.get("target_refs")
        if raw_refs is None:
            chosen: tuple[str, ...] = ()
        elif isinstance(raw_refs, str):
            chosen = (raw_refs,) if raw_refs else ()
        elif isinstance(raw_refs, (list, tuple)):
            chosen = tuple(str(r) for r in raw_refs if r)
        else:
            raise SemanticChoiceError("Ride the Avalanche trigger response target_refs is malformed")

        if len(chosen) > 1:
            raise SemanticChoiceError("Ride the Avalanche trigger allows at most one target creature")
        legal = set(battlefield_creature_refs(query))
        for ref in chosen:
            if ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal creature target {ref!r} for Ride the Avalanche trigger"
                )

        intent = RideTheAvalancheTriggerIntent(
            actor=actor,
            source_object_id=source_object_id,
            stack_ref=stack_ref,
            target_ref=chosen[0] if chosen else None,
            mana_value=mana_value,
            reason=f"{RIDE_THE_AVALANCHE_NAME} delayed trigger",
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. Song of Inspiration
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SongOfInspirationChoiceHandler:
    operation: str = SONG_OF_INSPIRATION_OP
    handler_id: str = SONG_OF_INSPIRATION_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("110.4a", "608.2b", "706.1", "706.2")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "p2_b4_17_version",
        "player",
        "_actor",
        "_source_object_id",
        "_stack_ref",
        "_target_refs",
        "_d20_roll",
        "_d20_override",
        "_mode",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "current_player",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("SongOfInspirationIntent",)
    replay_fixture: str = "song-of-inspiration"
    test_modules: tuple[str, ...] = ()

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_17_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_17_version for Song of Inspiration")
        actor, source_object_id, stack_ref = _extract_actor_and_ids(effect, SONG_OF_INSPIRATION_NAME)
        d20_roll = _extract_d20_roll(
            effect,
            context,
            source_object_id=source_object_id,
            stack_ref=stack_ref,
        )

        query = getattr(context, "query", context)
        prebound = effect.get("_target_refs")
        if prebound is not None:
            if not isinstance(prebound, (list, tuple)) or len(prebound) > 2:
                raise SemanticChoiceError("Song of Inspiration prebound _target_refs is malformed")
            refs = tuple(str(r) for r in prebound if r)
            cont = dict(effect)
            cont["_actor"] = actor
            cont["_source_object_id"] = source_object_id
            cont["_stack_ref"] = stack_ref
            cont["_target_refs"] = refs
            cont["_d20_roll"] = d20_roll
            cont["_mode"] = "confirm"
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{SONG_OF_INSPIRATION_NAME}: Confirm resolving with {len(refs)} "
                        "targeted permanent card(s) in your graveyard."
                    ),
                    choice=ScalarChoice(
                        field_name="confirm",
                        legal_values=("resolve",),
                        value_type="string",
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": SONG_OF_INSPIRATION_NAME,
                            "actor": actor,
                            "source_object_id": source_object_id,
                            "stack_ref": stack_ref,
                            "target_refs": refs,
                        }
                    ),
                ),
                continuation_effect=FrozenMap(cont),
            )

        candidates = graveyard_permanent_refs(query, actor)
        if not candidates:
            cont = dict(effect)
            cont["_actor"] = actor
            cont["_source_object_id"] = source_object_id
            cont["_stack_ref"] = stack_ref
            cont["_target_refs"] = ()
            cont["_d20_roll"] = d20_roll
            cont["_mode"] = "confirm"
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{SONG_OF_INSPIRATION_NAME}: No permanent cards in your graveyard; "
                        "confirm rolling a d20."
                    ),
                    choice=ScalarChoice(
                        field_name="confirm",
                        legal_values=("resolve",),
                        value_type="string",
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": SONG_OF_INSPIRATION_NAME,
                            "actor": actor,
                            "source_object_id": source_object_id,
                            "stack_ref": stack_ref,
                            "target_refs": (),
                        }
                    ),
                ),
                continuation_effect=FrozenMap(cont),
            )

        cont = dict(effect)
        cont["_actor"] = actor
        cont["_source_object_id"] = source_object_id
        cont["_stack_ref"] = stack_ref
        cont["_d20_roll"] = d20_roll
        cont["_mode"] = "select"
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{SONG_OF_INSPIRATION_NAME}: Choose up to two target permanent cards "
                    "in your graveyard."
                ),
                choice=ObjectChoice(
                    field_name="target_refs",
                    legal_refs=candidates,
                    zones=("graveyard",),
                    minimum=0,
                    maximum=min(2, len(candidates)),
                    optional=True,
                    distinct=True,
                    owner_relation="self",
                ),
                public_context=FrozenMap(
                    {
                        "card_name": SONG_OF_INSPIRATION_NAME,
                        "actor": actor,
                        "source_object_id": source_object_id,
                        "stack_ref": stack_ref,
                    }
                ),
            ),
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = _unwrap_continuation_effect(continuation)
        actor, source_object_id, stack_ref = _extract_actor_and_ids(effect, SONG_OF_INSPIRATION_NAME)
        d20_roll = effect.get("_d20_roll")
        if type(d20_roll) is not int or not (1 <= d20_roll <= 20):
            d20_roll = _extract_d20_roll(
                effect,
                query,
                source_object_id=source_object_id,
                stack_ref=stack_ref,
            )

        mode = effect.get("_mode")
        if mode == "confirm":
            if response.get("confirm") != "resolve":
                raise SemanticChoiceError("Song of Inspiration confirmation requires confirm='resolve'")
            raw_pre = effect.get("_target_refs", ())
            chosen = tuple(str(r) for r in raw_pre if r)
        else:
            raw_refs = response.get("target_refs")
            if raw_refs is None:
                chosen = ()
            elif isinstance(raw_refs, str):
                chosen = (raw_refs,) if raw_refs else ()
            elif isinstance(raw_refs, (list, tuple)):
                chosen = tuple(str(r) for r in raw_refs if r)
            else:
                raise SemanticChoiceError("Song of Inspiration response target_refs is malformed")

            if len(chosen) > 2:
                raise SemanticChoiceError(
                    "Song of Inspiration allows at most two target permanent cards"
                )
            if len(chosen) != len(set(chosen)):
                raise SemanticChoiceError("Song of Inspiration targets must be distinct")
            legal = set(graveyard_permanent_refs(query, actor))
            for ref in chosen:
                if ref not in legal:
                    raise SemanticChoiceError(
                        f"Illegal graveyard permanent target {ref!r} for Song of Inspiration"
                    )

        intent = SongOfInspirationIntent(
            actor=actor,
            source_object_id=source_object_id,
            stack_ref=stack_ref,
            target_refs=chosen,
            d20_roll=d20_roll,
            reason=f"{SONG_OF_INSPIRATION_NAME} resolution",
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B4_17_CHOICE_HANDLERS: tuple[Any, ...] = (
    RideTheAvalancheChoiceHandler(),
    RideTheAvalancheTriggerChoiceHandler(),
    SongOfInspirationChoiceHandler(),
)


# === p2_b5_52_choices ===
def _validate_color(value: str) -> str:
    normalized = value.strip().upper()
    if normalized not in MANA_COLOR_OPTIONS:
        raise SemanticChoiceError(
            f"Illegal mana color for {ANIMAL_ATTENDANT_NAME}: {value!r} "
            f"(expected one of {', '.join(MANA_COLOR_OPTIONS)})"
        )
    return normalized


# ---------------------------------------------------------------------------
# 1. The Blue Spirit — first creature spell as though it had flash
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TheBlueSpiritFlashChoiceHandler:
    operation: str = THE_BLUE_SPIRIT_FLASH_OP
    handler_id: str = THE_BLUE_SPIRIT_FLASH_HANDLER_ID
    schema_version: int = 1
    family: str = "static.cast_first_creature_spell_as_though_flash"
    rule_references: tuple[str, ...] = ("601.3b", "604.2", "702.8")
    capability_dependencies: tuple[str, ...] = (THE_BLUE_SPIRIT_FLASH_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_52_version",
        "_actor",
        "_source_ref",
        "creature_spells_cast",
        "granted",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "granted",
        "creature_spells_cast",
    )
    mutation_path: tuple[str, ...] = ("players.stats",)
    replay_fixture: str = "the_blue_spirit_flash_permission"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_52_version for {THE_BLUE_SPIRIT_NAME} (flash)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        if "creature_spells_cast" in effect:
            cast_count = int(effect["creature_spells_cast"])
        else:
            cast_count = creature_spells_cast_this_turn(context, actor, turn_sequence=turn_seq)
        granted = can_cast_creature_as_though_flash(
            context,
            actor,
            creature_spells_cast=cast_count,
            turn_sequence=turn_seq,
        )
        intent = TheBlueSpiritFlashIntent(
            actor=actor,
            source_ref=source_ref,
            granted=granted,
            creature_spells_cast=cast_count,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": THE_BLUE_SPIRIT_FLASH_OP,
                    "p2_b5_52_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "creature_spells_cast": cast_count,
                    "granted": granted,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="static_first_creature_flash_evaluated",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_52_version for {THE_BLUE_SPIRIT_NAME} (flash)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        cast_count = int(
            effect.get(
                "creature_spells_cast",
                creature_spells_cast_this_turn(context, actor, turn_sequence=turn_seq),
            )
        )
        granted = can_cast_creature_as_though_flash(
            context,
            actor,
            creature_spells_cast=cast_count,
            turn_sequence=turn_seq,
        )
        intent = TheBlueSpiritFlashIntent(
            actor=actor,
            source_ref=source_ref,
            granted=granted,
            creature_spells_cast=cast_count,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. The Blue Spirit — draw on nontoken creature ETB during combat
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TheBlueSpiritDrawChoiceHandler:
    operation: str = THE_BLUE_SPIRIT_DRAW_OP
    handler_id: str = THE_BLUE_SPIRIT_DRAW_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.etb.nontoken_creature_during_combat_draw"
    rule_references: tuple[str, ...] = ("111.6", "121.1", "506.1", "603.2")
    capability_dependencies: tuple[str, ...] = (THE_BLUE_SPIRIT_DRAW_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_52_version",
        "_actor",
        "_source_ref",
        "entering_ref",
        "is_combat",
        "is_nontoken",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "entering_ref",
        "is_combat",
        "is_nontoken",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.hand",
    )
    replay_fixture: str = "the_blue_spirit_combat_etb_draw"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_52_version for {THE_BLUE_SPIRIT_NAME} (draw)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        entering_ref = str(effect.get("entering_ref") or "")
        turn_seq = _current_turn_sequence(context)

        in_combat = (
            bool(effect["is_combat"])
            if "is_combat" in effect
            else is_combat_phase(context)
        )
        nontoken = (
            bool(effect["is_nontoken"])
            if "is_nontoken" in effect
            else True
        )
        if entering_ref and "is_nontoken" not in effect:
            card = _card_by_object_id_or_ref(context, entering_ref)
            if card is not None:
                nontoken = (
                    _card_controller(card) == actor
                    and is_nontoken_creature(context, card)
                )

        intent = TheBlueSpiritDrawIntent(
            actor=actor,
            source_ref=source_ref,
            entering_ref=entering_ref,
            is_combat=in_combat,
            is_nontoken=nontoken,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": THE_BLUE_SPIRIT_DRAW_OP,
                    "p2_b5_52_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "entering_ref": entering_ref,
                    "is_combat": in_combat,
                    "is_nontoken": nontoken,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="combat_nontoken_etb_draw_resolved",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_52_version for {THE_BLUE_SPIRIT_NAME} (draw)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        entering_ref = str(effect.get("entering_ref") or "")
        turn_seq = _current_turn_sequence(context)
        in_combat = (
            bool(effect["is_combat"])
            if "is_combat" in effect
            else is_combat_phase(context)
        )
        nontoken = (
            bool(effect["is_nontoken"])
            if "is_nontoken" in effect
            else True
        )
        intent = TheBlueSpiritDrawIntent(
            actor=actor,
            source_ref=source_ref,
            entering_ref=entering_ref,
            is_combat=in_combat,
            is_nontoken=nontoken,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Animal Attendant — {T}: add one mana of any color with rider
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AnimalAttendantChoiceHandler:
    operation: str = ANIMAL_ATTENDANT_OP
    handler_id: str = ANIMAL_ATTENDANT_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.mana.any_color_non_human_creature_plus_one_counter"
    rule_references: tuple[str, ...] = ("106.1", "122.1a", "400.7", "605.1a", "614.1c")
    capability_dependencies: tuple[str, ...] = (ANIMAL_ATTENDANT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_52_version",
        "_actor",
        "_source_ref",
        "color",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_colors",
    )
    mutation_path: tuple[str, ...] = (
        "cards.tapped",
        "players.mana_pool",
        "players.stats",
    )
    replay_fixture: str = "animal_attendant_add_mana"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_52_version for {ANIMAL_ATTENDANT_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        if "color" in effect:
            color = _validate_color(_extract_str(effect, "color"))
            intent = AnimalAttendantManaIntent(
                actor=actor,
                source_ref=source_ref,
                color=color,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ANIMAL_ATTENDANT_OP,
                        "p2_b5_52_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "color": color,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_mana_color",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose a color of mana to add ({ANIMAL_ATTENDANT_NAME}).",
            choice=ScalarChoice(
                field_name="color",
                legal_values=MANA_COLOR_OPTIONS,
                optional=False,
            ),
            public_context=FrozenMap(
                {
                    "card_name": ANIMAL_ATTENDANT_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_colors": MANA_COLOR_OPTIONS,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": ANIMAL_ATTENDANT_OP,
                    "p2_b5_52_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_52_version for {ANIMAL_ATTENDANT_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        color = _validate_color(_extract_str(response, "color", "value"))
        intent = AnimalAttendantManaIntent(
            actor=actor,
            source_ref=source_ref,
            color=color,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 4. Animal Attendant — spend rider on non-Human creature spell
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AnimalAttendantSpendChoiceHandler:
    operation: str = ANIMAL_ATTENDANT_SPEND_OP
    handler_id: str = ANIMAL_ATTENDANT_SPEND_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.mana.any_color_non_human_creature_plus_one_counter"
    rule_references: tuple[str, ...] = ("122.1a", "400.7", "614.1c")
    capability_dependencies: tuple[str, ...] = (ANIMAL_ATTENDANT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_52_version",
        "_actor",
        "_source_ref",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "target_ref",
    )
    mutation_path: tuple[str, ...] = (
        "cards.counters",
        "players.stats",
    )
    replay_fixture: str = "animal_attendant_spend_rider"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_52_version for {ANIMAL_ATTENDANT_NAME} (spend)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = str(effect.get("target_ref") or "")
        turn_seq = _current_turn_sequence(context)
        intent = AnimalAttendantSpendIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": ANIMAL_ATTENDANT_SPEND_OP,
                    "p2_b5_52_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "target_ref": target_ref,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="animal_attendant_rider_evaluated",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_52_version for {ANIMAL_ATTENDANT_NAME} (spend)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = _extract_str(response, "target_ref") or str(effect.get("target_ref") or "")
        turn_seq = _current_turn_sequence(context)
        intent = AnimalAttendantSpendIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_52_CHOICE_HANDLERS = (
    TheBlueSpiritFlashChoiceHandler(),
    TheBlueSpiritDrawChoiceHandler(),
    AnimalAttendantChoiceHandler(),
    AnimalAttendantSpendChoiceHandler(),
)
