"""Consolidated P2 Stage B choices module: combat_triggers_07_choices.

Bundles: p2_b1_w02_choices, p2_b1_w06_choices, p2_b4_22_choices, p2_b5_24_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..rules.p2_b1_w02 import (
    FATHOM_CAPTAIN_ATTACK_HANDLER_ID,
    FATHOM_CAPTAIN_ATTACK_OP,
    FATHOM_CAPTAIN_RUNTIME_DEPS,
    FATHOM_CAPTAIN_TOKEN_OP,
    HAVOC_EATER_ETB_HANDLER_ID,
    HAVOC_EATER_ETB_OP,
    HAVOC_EATER_RUNTIME_DEPS,
)
from ..semantic_runtime.intents import PayManaCostIntent
from ..semantic_runtime.combat_triggers_14_runtime import HavocEaterEtbIntent
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import shared_is_targetable_by_9f2f4d26 as _is_targetable_by
from ..rules.p2_b1_w06 import (
    MIRKO_END_STEP_HANDLER_ID,
    MIRKO_END_STEP_OP,
    MIRKO_RUNTIME_DEPS,
    YAO_GUAI_ETB_HANDLER_ID,
    YAO_GUAI_ETB_OP,
    YAO_GUAI_RUNTIME_DEPS,
)
from ..semantic_runtime.combat_triggers_01_runtime import MirkoEndStepReanimateIntent
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import shared_row_mana_value_01e1a63a as _row_mana_value
from ..semantic_runtime.combat_triggers_revival_ruxa_runtime import (
    PERMANENT_TYPE_ORDER,
    REVIVAL_EXPERIMENT_HANDLER_ID,
    REVIVAL_EXPERIMENT_NAME,
    REVIVAL_EXPERIMENT_OP,
    RUXA_NAME,
    RUXA_RETURN_HANDLER_ID,
    RUXA_RETURN_OP,
    RevivalExperimentIntent,
    RuxaReturnIntent,
    graveyard_cards_of_permanent_type,
    graveyard_vanilla_creature_refs,
)
from ..semantic_runtime.combat_triggers_11_runtime import (
    THWIP_CAPABILITY,
    THWIP_HANDLER_ID,
    THWIP_NAME,
    THWIP_OP,
    TIMELINE_INQUIRY_CAPABILITY,
    TIMELINE_INQUIRY_DISCARD_HANDLER_ID,
    TIMELINE_INQUIRY_DISCARD_OP,
    TIMELINE_INQUIRY_HANDLER_ID,
    TIMELINE_INQUIRY_NAME,
    TIMELINE_INQUIRY_OP,
    ThwipIntent,
    TimelineInquiryDiscardIntent,
    TimelineInquiryIntent,
    _current_turn_sequence,
    legal_creatures_for_thwip,
    legal_hand_cards_for_actor,
)


# === p2_b1_w02_choices ===
def _is_creature_row(row: Any) -> bool:
    return "creature" in {str(t).casefold() for t in row.types}


def _is_pirate_row(row: Any) -> bool:
    return "pirate" in {str(s).casefold() for s in row.subtypes}




def _eligible_havoc_eater_targets(
    query: Any,
    actor: str,
    opponents: tuple[str, ...],
) -> tuple[FrozenMap, dict[str, list[str]]]:
    opp_set = set(opponents)
    # ref -> (controller, logical_object_id)
    candidates: dict[str, tuple[str, str]] = {}
    by_opponent: dict[str, list[str]] = {opp: [] for opp in opponents}
    for row in query.objects(zones=("battlefield",)):
        if row.phased_out or not _is_creature_row(row):
            continue
        if row.controller not in opp_set:
            continue
        if not _is_targetable_by(row, actor):
            continue
        candidates[row.ref] = (row.controller, row.logical_object_id)
        by_opponent[row.controller].append(row.ref)
    for opp in by_opponent:
        by_opponent[opp].sort()
    return FrozenMap(candidates), by_opponent


@dataclass(frozen=True, slots=True)
class HavocEaterEtbChoiceHandler:
    operation: str = HAVOC_EATER_ETB_OP
    handler_id: str = HAVOC_EATER_ETB_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("107.1b", "603.2", "701.38")
    capability_dependencies: tuple[str, ...] = HAVOC_EATER_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_w02_version",
        "player",
        "source_ref",
        "source_object_id",
        "source_logical_object_id",
        "opponents",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "opponents",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("HavocEaterEtbIntent",)
    replay_fixture: str = "havoc-eater"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_05",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        raw_opponents = effect.get("opponents")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or not isinstance(raw_opponents, (list, tuple))
        ):
            raise SemanticChoiceError("Havoc Eater ETB effect is malformed")
        opponents = tuple(
            opp for opp in dict.fromkeys(raw_opponents) if isinstance(opp, str) and opp != player and opp in context.query.active_seats
        )
        candidates, by_opponent = _eligible_havoc_eater_targets(context.query, player, opponents)
        opponents_with_targets = [opp for opp in opponents if by_opponent.get(opp)]
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No opponent controls a legal target creature to goad.",
                ),
            )
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "For each opponent, goad up to one target creature that opponent controls. "
                    "Put X +1/+1 counters on Havoc Eater, where X is the total power of creatures goaded this way."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("battlefield",),
                    minimum=0,
                    maximum=len(opponents_with_targets),
                    optional=True,
                ),
                public_context=FrozenMap(
                    {
                        "opponents": list(opponents),
                        "targets_by_opponent": {opp: list(refs) for opp, refs in by_opponent.items() if refs},
                    }
                ),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": candidates}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        candidates = effect.get("_candidates")
        if type(player) is not str or player not in query.active_seats or not isinstance(candidates, Mapping):
            raise SemanticChoiceError("Havoc Eater ETB continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)):
            raise SemanticChoiceError("Selected Havoc Eater targets must be a sequence of card refs")
        seen_refs: set[str] = set()
        seen_opponents: set[str] = set()
        targets: list[tuple[str, str, str]] = []
        for ref in selected:
            if type(ref) is not str or not ref:
                raise SemanticChoiceError("Every selected target must be a nonempty ref string")
            if ref in seen_refs:
                raise SemanticChoiceError(f"Duplicate target {ref!r}")
            seen_refs.add(ref)
            if ref not in candidates:
                raise SemanticChoiceError(f"Target {ref!r} is not a legal Havoc Eater target")
            opp, expected_logical = candidates[ref]
            if opp in seen_opponents:
                raise SemanticChoiceError(f"Havoc Eater allows at most one target creature for opponent {opp!r}")
            seen_opponents.add(opp)
            row = query.object(ref, zones=("battlefield",))
            if (
                row is None
                or row.phased_out
                or row.controller != opp
                or row.logical_object_id != expected_logical
                or not _is_creature_row(row)
                or not _is_targetable_by(row, player)
            ):
                continue
            targets.append((opp, ref, expected_logical))
        intent = HavocEaterEtbIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            source_object_id=effect.get("source_object_id"),
            source_logical_object_id=effect.get("source_logical_object_id"),
            targets=tuple(targets),
            reason=str(
                continuation.semantic_frame.label
                if hasattr(continuation.semantic_frame, "label")
                else "Havoc Eater"
            ),
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# Fathom Fleet Captain — intervening-if + optional pay {2} once
# ---------------------------------------------------------------------------

_FATHOM_PRICE = {"GENERIC": 2}


def _controls_another_nontoken_pirate(query: Any, player: str, source_object_id: str | None) -> bool:
    for row in query.objects(zones=("battlefield",), controller=player):
        if row.phased_out or row.token:
            continue
        if source_object_id is not None and row.object_id == source_object_id:
            continue
        if _is_pirate_row(row):
            return True
    return False


@dataclass(frozen=True, slots=True)
class FathomFleetCaptainAttackChoiceHandler:
    operation: str = FATHOM_CAPTAIN_ATTACK_OP
    handler_id: str = FATHOM_CAPTAIN_ATTACK_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.4", "508.1", "702.111")
    capability_dependencies: tuple[str, ...] = FATHOM_CAPTAIN_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_w02_version",
        "player",
        "source_ref",
        "source_object_id",
        "cost",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "payable")
    mutation_path: tuple[str, ...] = ("PayManaCostIntent", FATHOM_CAPTAIN_TOKEN_OP)
    replay_fixture: str = "fathom-fleet-captain"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_05",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        source_object_id = effect.get("source_object_id")
        if type(player) is not str or player != context.actor or player not in context.query.active_seats:
            raise SemanticChoiceError("Fathom Fleet Captain attack effect is malformed")
        # CR 603.4 / Scryfall Ruling 39165: re-check intervening-if on resolution.
        if not _controls_another_nontoken_pirate(context.query, player, source_object_id):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Intervening-if condition not met: you no longer control another nontoken Pirate.",
                ),
            )
        payable = context.query.cost_is_affordable(player, _FATHOM_PRICE)
        choice = ScalarChoice("pay", legal_values=(False, True) if payable else (False,), value_type="boolean")
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Pay {2} to create a 2/2 black Pirate creature token with menace?",
                choice=choice,
                public_context=FrozenMap(
                    {
                        "stack": context.stack_ref,
                        "operation": FATHOM_CAPTAIN_ATTACK_OP,
                        "payment_kind": "mana",
                        "cost": {"GENERIC": 2},
                        "payable": payable,
                    }
                ),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        source_object_id = effect.get("source_object_id")
        if type(player) is not str or player not in query.active_seats:
            raise SemanticChoiceError("Fathom Fleet Captain continuation is invalid")
        pay = response.get("pay")
        if type(pay) is not bool:
            raise SemanticChoiceError("Choose whether to pay {2} (boolean)")
        if not pay:
            return SemanticChoiceCompletion()
        if not _controls_another_nontoken_pirate(query, player, source_object_id):
            return SemanticChoiceCompletion()
        if not query.cost_is_affordable(player, _FATHOM_PRICE):
            raise SemanticChoiceError("Mana {2} is unavailable to pay for Fathom Fleet Captain")
        pay_intent = PayManaCostIntent(
            actor=player,
            player=player,
            requirements=FrozenMap(_FATHOM_PRICE),
            reason=str(
                continuation.semantic_frame.label
                if hasattr(continuation.semantic_frame, "label")
                else "Fathom Fleet Captain"
            ),
            event_code="optional_cost.paid",
            message=f"{player} paid {{2}} for Fathom Fleet Captain.",
            details=FrozenMap({"stack": continuation.stack_ref, "cost": _FATHOM_PRICE}),
        )
        token_effect = FrozenMap({"op": FATHOM_CAPTAIN_TOKEN_OP, "p2_b1_w02_version": 1, "player": player})
        return SemanticChoiceCompletion(intents=(pay_intent,), prepend_effects=(token_effect,))


# === p2_b1_w06_choices ===
def _is_artifact_or_enchantment_row(row: Any) -> bool:
    types = {str(t).casefold() for t in row.types}
    return "artifact" in types or "enchantment" in types




def _eligible_yao_guai_targets(query: Any, cast_x: int) -> FrozenMap:
    rows: dict[str, tuple[str, int]] = {}
    for row in query.objects(zones=("battlefield",)):
        if row.phased_out or not _is_artifact_or_enchantment_row(row):
            continue
        mv = _row_mana_value(row)
        if mv <= cast_x:
            rows[row.ref] = (row.logical_object_id, mv)
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class YaoGuaiEtbDestroyChoiceHandler:
    operation: str = YAO_GUAI_ETB_OP
    handler_id: str = YAO_GUAI_ETB_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("107.3", "202.3e", "603.2", "701.8")
    capability_dependencies: tuple[str, ...] = YAO_GUAI_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_w06_version",
        "player",
        "cast_x",
        "target_types",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "cast_x",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("destroy",)
    replay_fixture: str = "rampaging-yao-guai"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_01",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        cast_x = effect.get("cast_x")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or type(cast_x) is not int
            or cast_x < 0
        ):
            raise SemanticChoiceError("Rampaging Yao Guai ETB effect is malformed")
        candidates = _eligible_yao_guai_targets(context.query, cast_x)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason=f"No legal artifact or enchantment with mana value {cast_x} or less to destroy.",
                ),
            )
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"Destroy any number of target artifacts and/or enchantments "
                    f"with total mana value {cast_x} or less."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("battlefield",),
                    minimum=0,
                    maximum=len(legal_refs),
                    optional=True,
                ),
                public_context=FrozenMap({"cast_x": cast_x}),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": candidates}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        cast_x = effect.get("cast_x")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or type(cast_x) is not int
            or cast_x < 0
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Rampaging Yao Guai continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)):
            raise SemanticChoiceError("Selected targets must be a sequence of card refs")
        seen: set[str] = set()
        total_mv = 0
        destroy_effects: list[FrozenMap] = []
        for ref in selected:
            if type(ref) is not str or not ref:
                raise SemanticChoiceError("Every selected target must be a nonempty ref string")
            if ref in seen:
                raise SemanticChoiceError(f"Duplicate target {ref!r}")
            seen.add(ref)
            if ref not in candidates:
                raise SemanticChoiceError(f"Target {ref!r} is not a legal artifact or enchantment candidate")
            row = query.object(ref, zones=("battlefield",))
            if row is None or row.phased_out or not _is_artifact_or_enchantment_row(row):
                continue
            expected_logical, _ = candidates[ref]
            if row.logical_object_id != expected_logical:
                continue
            total_mv += _row_mana_value(row)
            destroy_effects.append(FrozenMap({"op": "destroy", "card": ref}))
        if total_mv > cast_x:
            raise SemanticChoiceError(
                f"Selected targets have total mana value {total_mv}, exceeding X={cast_x}"
            )
        if not destroy_effects:
            return SemanticChoiceCompletion()
        return SemanticChoiceCompletion(prepend_effects=tuple(destroy_effects))


def _eligible_mirko_candidates(query: Any, player: str, mirko_power: int) -> FrozenMap:
    rows: dict[str, tuple[str, int]] = {}
    for row in query.objects(zones=("graveyard",), owner=player):
        types = {str(t).casefold() for t in row.types}
        if "creature" not in types:
            continue
        power = row.effective_power
        if type(power) is not int:
            continue
        if power < mirko_power:
            rows[row.ref] = (row.logical_object_id, power)
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class MirkoEndStepReanimateChoiceHandler:
    operation: str = MIRKO_END_STEP_OP
    handler_id: str = MIRKO_END_STEP_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.1h", "603.2", "608.2h")
    capability_dependencies: tuple[str, ...] = MIRKO_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_w06_version",
        "player",
        "mirko_power",
        "optional",
        "counter",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "mirko_power",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("ZoneMoveIntent with EffectEntryCounter(finality)",)
    replay_fixture: str = "mirko-obsessive-theorist"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_01",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        mirko_power = effect.get("mirko_power")
        counter = str(effect.get("counter") or "finality")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or type(mirko_power) is not int
            or counter != "finality"
        ):
            raise SemanticChoiceError("Mirko end-step effect is malformed")
        candidates = _eligible_mirko_candidates(context.query, player, mirko_power)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason=f"No creature card in your graveyard has power less than {mirko_power}.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"You may return target creature card with power less than {mirko_power} "
                    f"from your graveyard to the battlefield with a finality counter on it."
                ),
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("graveyard",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                ),
                public_context=FrozenMap({"mirko_power": mirko_power}),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": candidates}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        mirko_power = effect.get("mirko_power")
        counter = str(effect.get("counter") or "finality")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or type(mirko_power) is not int
            or counter != "finality"
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Mirko end-step continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose at most one creature card from your graveyard")
        if not selected:
            return SemanticChoiceCompletion()
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal Mirko reanimation target")
        expected_logical, _ = candidates[ref]
        row = query.object(ref, zones=("graveyard",))
        if (
            row is None
            or row.owner != player
            or row.logical_object_id != expected_logical
            or "creature" not in {str(t).casefold() for t in row.types}
            or type(row.effective_power) is not int
            or row.effective_power >= mirko_power
        ):
            return SemanticChoiceCompletion()
        intent = MirkoEndStepReanimateIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            card_ref=ref,
            expected_logical_object_id=expected_logical,
            counter=counter,
            reason=str(
                continuation.semantic_frame.label
                if hasattr(continuation.semantic_frame, "label")
                else "Mirko, Obsessive Theorist"
            ),
        )
        return SemanticChoiceCompletion(intents=(intent,))


# === p2_b4_22_choices ===
# ---------------------------------------------------------------------------
# 1. Revival Experiment
# ---------------------------------------------------------------------------

def _revival_state(
    effect: Mapping[str, Any],
) -> tuple[str, str, tuple[str, ...], tuple[str, ...]]:
    actor = effect.get("_actor") or effect.get("player")
    if type(actor) is not str or not actor:
        raise SemanticChoiceError("Revival Experiment requires a valid controller")
    source_ref = effect.get("_source_ref") or effect.get("_stack_ref") or "revival-experiment"
    raw_processed = effect.get("_processed_types", ())
    raw_chosen = effect.get("_chosen_refs", ())
    if not isinstance(raw_processed, (list, tuple)) or not isinstance(raw_chosen, (list, tuple)):
        raise SemanticChoiceError("Revival Experiment continuation state is malformed")
    return (
        actor,
        str(source_ref),
        tuple(str(t) for t in raw_processed),
        tuple(str(r) for r in raw_chosen),
    )


def _has_future_type_candidates(
    query: Any,
    actor: str,
    processed: set[str],
    chosen: tuple[str, ...],
) -> bool:
    for ptype in PERMANENT_TYPE_ORDER:
        if ptype in processed:
            continue
        if graveyard_cards_of_permanent_type(query, actor, ptype, exclude_refs=chosen):
            return True
    return False


def _extract_selected_refs(response: Mapping[str, Any], field_name: str) -> tuple[str, ...]:
    raw = response.get(field_name)
    if raw is None:
        return ()
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if isinstance(raw, (list, tuple)):
        return tuple(str(r) for r in raw if isinstance(r, str) and r)
    raise SemanticChoiceError(f"Invalid selection payload for {field_name}")


@dataclass(frozen=True, slots=True)
class RevivalExperimentChoiceHandler:
    operation: str = REVIVAL_EXPERIMENT_OP
    handler_id: str = REVIVAL_EXPERIMENT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("110.4a", "119.3", "608.2", "701.10")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "p2_b4_22_version",
        "player",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_processed_types",
        "_chosen_refs",
        "_current_type",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "current_type",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("RevivalExperimentIntent",)
    replay_fixture: str = "revival-experiment"
    test_modules: tuple[str, ...] = ()

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_22_version") != 1:
            raise SemanticChoiceError("Revival Experiment requires p2_b4_22_version == 1")
        actor, source_ref, processed, chosen = _revival_state(effect)
        processed_set = set(processed)
        new_processed = list(processed)

        for ptype in PERMANENT_TYPE_ORDER:
            if ptype in processed_set:
                continue
            candidates = graveyard_cards_of_permanent_type(
                context.query,
                actor,
                ptype,
                exclude_refs=chosen,
            )
            if not candidates:
                new_processed.append(ptype)
                processed_set.add(ptype)
                continue
            cont = dict(effect)
            cont["_actor"] = actor
            cont["_source_ref"] = source_ref
            cont["_processed_types"] = tuple(new_processed)
            cont["_chosen_refs"] = chosen
            cont["_current_type"] = ptype
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{REVIVAL_EXPERIMENT_NAME}: Choose up to one {ptype} card in "
                        f"your graveyard to return to the battlefield."
                    ),
                    choice=ObjectChoice(
                        field_name="card_refs",
                        legal_refs=candidates,
                        zones=("graveyard",),
                        minimum=0,
                        maximum=1,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": REVIVAL_EXPERIMENT_NAME,
                            "current_type": ptype,
                            "source_ref": source_ref,
                            "chosen_count": len(chosen),
                        }
                    ),
                ),
                continuation_effect=FrozenMap(cont),
            )

        # Even if no cards are in the graveyard (or all types processed),
        # execute the intent so Revival Experiment still exiles itself.
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            auto_continue=AutoContinue(
                reason=f"{REVIVAL_EXPERIMENT_NAME}: no matching permanent cards remaining; executing exile.",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect if hasattr(continuation, "effect") else continuation
        actor, source_ref, processed, chosen = _revival_state(effect)
        current_type = effect.get("_current_type")
        if type(current_type) is not str or current_type not in PERMANENT_TYPE_ORDER:
            raise SemanticChoiceError("Revival Experiment continuation missing valid _current_type")

        legal = graveyard_cards_of_permanent_type(
            query,
            actor,
            current_type,
            exclude_refs=chosen,
        )
        selected = _extract_selected_refs(response, "card_refs")
        if len(selected) > 1:
            raise SemanticChoiceError(
                f"{REVIVAL_EXPERIMENT_NAME}: choose at most one {current_type} card"
            )
        if selected and selected[0] not in legal:
            raise SemanticChoiceError(
                f"{REVIVAL_EXPERIMENT_NAME}: selected ref {selected[0]} is not a legal {current_type} card"
            )

        updated_chosen = chosen + selected
        updated_processed = processed + (current_type,)
        if _has_future_type_candidates(query, actor, set(updated_processed), updated_chosen):
            next_effect = dict(effect)
            next_effect["_actor"] = actor
            next_effect["_source_ref"] = source_ref
            next_effect["_processed_types"] = updated_processed
            next_effect["_chosen_refs"] = updated_chosen
            next_effect.pop("_current_type", None)
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(FrozenMap(next_effect),),
            )

        intent = RevivalExperimentIntent(
            actor=actor,
            source_ref=source_ref,
            chosen_refs=updated_chosen,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Ruxa, Patient Professor
# ---------------------------------------------------------------------------

def _ruxa_state(effect: Mapping[str, Any]) -> tuple[str, str, str]:
    actor = effect.get("_actor") or effect.get("player")
    if type(actor) is not str or not actor:
        raise SemanticChoiceError("Ruxa, Patient Professor requires a valid controller")
    source_ref = effect.get("_source_ref") or effect.get("_stack_ref") or "ruxa-patient-professor"
    target_ref = str(effect.get("_target_ref") or "")
    return actor, str(source_ref), target_ref


@dataclass(frozen=True, slots=True)
class RuxaReturnChoiceHandler:
    operation: str = RUXA_RETURN_OP
    handler_id: str = RUXA_RETURN_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("113.1", "603.2")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "p2_b4_22_version",
        "player",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("RuxaReturnIntent",)
    replay_fixture: str = "ruxa-patient-professor"
    test_modules: tuple[str, ...] = ()

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_22_version") != 1:
            raise SemanticChoiceError("Ruxa, Patient Professor requires p2_b4_22_version == 1")
        actor, source_ref, target_ref = _ruxa_state(effect)
        candidates = graveyard_vanilla_creature_refs(context.query, actor)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason=f"{RUXA_NAME}: no creature cards with no abilities in {actor}'s graveyard.",
                    prepend_effects=(),
                ),
            )
        if target_ref and target_ref in candidates:
            legal = (target_ref,)
        else:
            legal = candidates
        cont = dict(effect)
        cont["_actor"] = actor
        cont["_source_ref"] = source_ref
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{RUXA_NAME}: Choose target creature card with no abilities "
                    f"in your graveyard to return to your hand."
                ),
                choice=ObjectChoice(
                    field_name="card_ref",
                    legal_refs=legal,
                    zones=("graveyard",),
                    minimum=1,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": RUXA_NAME,
                        "source_ref": source_ref,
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
        effect = continuation.effect if hasattr(continuation, "effect") else continuation
        actor, source_ref, _target_ref = _ruxa_state(effect)
        legal = graveyard_vanilla_creature_refs(query, actor)
        selected = _extract_selected_refs(response, "card_ref")
        if len(selected) != 1:
            raise SemanticChoiceError(
                f"{RUXA_NAME}: must choose exactly one creature card with no abilities"
            )
        if selected[0] not in legal:
            raise SemanticChoiceError(
                f"{RUXA_NAME}: selected ref {selected[0]} is not a legal vanilla creature card in graveyard"
            )
        return SemanticChoiceCompletion(
            intents=(
                RuxaReturnIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_ref=selected[0],
                ),
            ),
            prepend_effects=(),
        )


P2_B4_22_CHOICE_HANDLERS: tuple[Any, ...] = (
    RevivalExperimentChoiceHandler(),
    RuxaReturnChoiceHandler(),
)


# === p2_b5_24_choices ===
def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
        return None
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_refs",
            "target_refs",
            "refs",
            "target_ref",
            "discard_ref",
            "card_ref",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_teamwork_refs(raw: Any) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if isinstance(raw, (list, tuple)):
        return tuple(str(x) for x in raw if x)
    return ()


# ---------------------------------------------------------------------------
# 1. Thwip! — target creature +2/+2 and flying; if Spider, gain 2 life
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ThwipChoiceHandler:
    operation: str = THWIP_OP
    handler_id: str = THWIP_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.pump_flying_spider_gain_life"
    rule_references: tuple[str, ...] = ("608.2c", "613.1f", "613.4c", "119.3")
    capability_dependencies: tuple[str, ...] = (THWIP_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_24_version",
        "_actor",
        "_source_ref",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.annotations",
        "players.life",
    )
    replay_fixture: str = "thwip_pump_flying_spider_life"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_24_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_24_version for {THWIP_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_creatures_for_thwip(context)
        preset_target = effect.get("target_ref")
        if preset_target is not None:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="target_preset",
                    prepend_effects=(),
                ),
                continuation_effect=None,
            )
        if not legal:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="no_legal_creature_target",
                    prepend_effects=(),
                ),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{THWIP_NAME}: choose target creature (+2/+2 and flying until end of turn; gain 2 life if Spider).",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
                visibility="public",
            ),
            public_context=FrozenMap(
                {
                    "card_name": THWIP_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        continuation = {
            "op": THWIP_OP,
            "p2_b5_24_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
        }
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=continuation,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any = None,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_24_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_24_version for {THWIP_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        target_ref = effect.get("target_ref")
        if target_ref is None and response is not None:
            target_ref = _extract_optional_ref(response, "target_ref")
        if not target_ref:
            return SemanticChoiceCompletion(intents=(), prepend_effects=())
        legal = legal_creatures_for_thwip(context)
        if legal and str(target_ref) not in legal:
            raise SemanticChoiceError(
                f"Illegal target creature for {THWIP_NAME}: {target_ref}"
            )
        return SemanticChoiceCompletion(
            intents=(
                ThwipIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_ref=str(target_ref),
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Timeline Inquiry — Teamwork 2, draw 3, discard 1 unless teamwork
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TimelineInquiryChoiceHandler:
    operation: str = TIMELINE_INQUIRY_OP
    handler_id: str = TIMELINE_INQUIRY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.teamwork_draw_three_or_discard"
    rule_references: tuple[str, ...] = (
        "121.1",
        "601.2b",
        "601.2h",
        "701.9",
    )
    capability_dependencies: tuple[str, ...] = (TIMELINE_INQUIRY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_24_version",
        "_actor",
        "_source_ref",
        "used_teamwork",
        "teamwork_refs",
        "tap_teamwork_creatures",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "used_teamwork",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.hand",
        "cards.tapped",
    )
    replay_fixture: str = "timeline_inquiry_teamwork_draw_discard"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_24_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_24_version for {TIMELINE_INQUIRY_NAME}"
            )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason="resolve_timeline_inquiry_draw",
                prepend_effects=(),
            ),
            continuation_effect=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any = None,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_24_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_24_version for {TIMELINE_INQUIRY_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        used_teamwork = bool(effect.get("used_teamwork", False))
        teamwork_refs = _extract_teamwork_refs(effect.get("teamwork_refs"))
        tap_teamwork = bool(effect.get("tap_teamwork_creatures", True))
        if not used_teamwork and isinstance(response, Mapping):
            if response.get("used_teamwork"):
                used_teamwork = True
            if not teamwork_refs and response.get("teamwork_refs"):
                teamwork_refs = _extract_teamwork_refs(response.get("teamwork_refs"))

        intent = TimelineInquiryIntent(
            actor=actor,
            source_ref=source_ref,
            used_teamwork=used_teamwork,
            teamwork_refs=teamwork_refs,
            tap_teamwork_creatures=tap_teamwork,
            turn_sequence=turn_seq,
        )
        prepend: tuple[dict[str, Any], ...] = ()
        if not used_teamwork:
            prepend = (
                {
                    "op": TIMELINE_INQUIRY_DISCARD_OP,
                    "p2_b5_24_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                },
            )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=prepend,
        )


# ---------------------------------------------------------------------------
# 3. Timeline Inquiry discard follow-up
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TimelineInquiryDiscardChoiceHandler:
    operation: str = TIMELINE_INQUIRY_DISCARD_OP
    handler_id: str = TIMELINE_INQUIRY_DISCARD_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.teamwork_discard_followup"
    rule_references: tuple[str, ...] = ("701.9",)
    capability_dependencies: tuple[str, ...] = (TIMELINE_INQUIRY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_24_version",
        "_actor",
        "_source_ref",
        "discard_ref",
    )
    private_data: tuple[str, ...] = ("hand",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.hand",
        "players.zones.graveyard",
    )
    replay_fixture: str = "timeline_inquiry_discard_followup"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_24_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_24_version for {TIMELINE_INQUIRY_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_hand_cards_for_actor(context, actor)
        if not legal:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="empty_hand_no_discard",
                    prepend_effects=(),
                ),
                continuation_effect=None,
            )
        preset = effect.get("discard_ref")
        if preset is not None:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="discard_preset",
                    prepend_effects=(),
                ),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{TIMELINE_INQUIRY_NAME}: discard a card from your hand.",
            choice=ObjectChoice(
                field_name="discard_ref",
                legal_refs=legal,
                zones=("hand",),
                minimum=1,
                maximum=1,
                distinct=True,
                visibility="actor_private",
            ),
            public_context=FrozenMap(
                {
                    "card_name": TIMELINE_INQUIRY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        continuation = {
            "op": TIMELINE_INQUIRY_DISCARD_OP,
            "p2_b5_24_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
        }
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=continuation,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any = None,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_24_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_24_version for {TIMELINE_INQUIRY_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        discard_ref = effect.get("discard_ref")
        if discard_ref is None and response is not None:
            discard_ref = _extract_optional_ref(response, "discard_ref")
        if not discard_ref:
            return SemanticChoiceCompletion(intents=(), prepend_effects=())
        legal = legal_hand_cards_for_actor(context, actor)
        if legal and str(discard_ref) not in legal:
            raise SemanticChoiceError(
                f"Illegal discard choice for {TIMELINE_INQUIRY_NAME}: {discard_ref}"
            )
        return SemanticChoiceCompletion(
            intents=(
                TimelineInquiryDiscardIntent(
                    actor=actor,
                    source_ref=source_ref,
                    discard_ref=str(discard_ref),
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


P2_B5_24_CHOICE_HANDLERS = (
    ThwipChoiceHandler(),
    TimelineInquiryChoiceHandler(),
    TimelineInquiryDiscardChoiceHandler(),
)


__all__ = [
    "FathomFleetCaptainAttackChoiceHandler",
    "HavocEaterEtbChoiceHandler",
    "MirkoEndStepReanimateChoiceHandler",
    "YaoGuaiEtbDestroyChoiceHandler",
]
