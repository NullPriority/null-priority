"""Consolidated P2 Stage B choices module: tokens_counters_10_choices.

Bundles: p2_b2_23_choices, p2_b4_27_choices, p2_b6_37_choices, p2_b7_33_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.tokens_counters_07_runtime import (
    CHARNEL_REANIMATE_HANDLER_ID,
    CHARNEL_REANIMATE_OP,
    CHARNEL_RUNTIME_DEPS,
    CharnelSerenadeReanimateIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.tokens_counters_curious_decoy_runtime import (
    CURIOUS_HERD_CAPABILITY,
    CURIOUS_HERD_HANDLER_ID,
    CURIOUS_HERD_NAME,
    CURIOUS_HERD_OP,
    DECOY_GAMBIT_CAPABILITY,
    DECOY_GAMBIT_HANDLER_ID,
    DECOY_GAMBIT_NAME,
    DECOY_GAMBIT_OP,
    CuriousHerdIntent,
    DecoyGambitIntent,
    _card_controller,
    legal_opponent_creatures,
    legal_opponents,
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
from .semantic_choice_helpers_01 import shared_extract_selected_refs_0afef171 as _extract_selected_refs
from ..semantic_runtime.tokens_counters_16_runtime import (
    AXGARD_ARTISAN_CAPABILITY,
    AXGARD_ARTISAN_HANDLER_ID,
    AXGARD_ARTISAN_OP,
    ORACLE_LEGAL_MODES,
    ORACLE_MAX_SHUFFLE_TARGETS,
    ORACLE_MODE_LOOT,
    ORACLE_MODE_SHUFFLE_GY,
    ORACLE_OF_TRAGEDY_CAPABILITY,
    ORACLE_OF_TRAGEDY_DISCARD_HANDLER_ID,
    ORACLE_OF_TRAGEDY_DISCARD_OP,
    ORACLE_OF_TRAGEDY_HANDLER_ID,
    ORACLE_OF_TRAGEDY_NAME,
    ORACLE_OF_TRAGEDY_OP,
    ORACLE_OF_TRAGEDY_SHUFFLE_HANDLER_ID,
    ORACLE_OF_TRAGEDY_SHUFFLE_OP,
    AxgardArtisanCreateTreasureIntent,
    OracleOfTragedyDiscardIntent,
    OracleOfTragedyDrawIntent,
    OracleOfTragedyShuffleIntent,
    _current_turn_sequence,
    axgard_artisan_already_triggered_this_turn,
    legal_graveyard_mv3_cards,
    legal_hand_cards,
)
from ..semantic_runtime.tokens_counters_15_runtime import (
    BLOOD_FOR_BONES_CAPABILITY,
    BLOOD_FOR_BONES_COST_CAPABILITY,
    BLOOD_FOR_BONES_COST_HANDLER_ID,
    BLOOD_FOR_BONES_COST_OP,
    BLOOD_FOR_BONES_HANDLER_ID,
    BLOOD_FOR_BONES_NAME,
    BLOOD_FOR_BONES_OP,
    BLOOD_FOR_BONES_PHASE_RAISE_DEAD,
    BLOOD_FOR_BONES_PHASE_REANIMATE,
    COMBINE_GUILDMAGE_ETB_CAPABILITY,
    COMBINE_GUILDMAGE_ETB_HANDLER_ID,
    COMBINE_GUILDMAGE_ETB_OP,
    COMBINE_GUILDMAGE_MOVE_CAPABILITY,
    COMBINE_GUILDMAGE_MOVE_HANDLER_ID,
    COMBINE_GUILDMAGE_MOVE_OP,
    COMBINE_GUILDMAGE_NAME,
    BloodForBonesRaiseDeadIntent,
    BloodForBonesReanimateIntent,
    BloodForBonesSacrificeCostIntent,
    CombineGuildmageEtbCounterIntent,
    CombineGuildmageMoveCounterIntent,
    _card_by_ref,
    _is_creature_controlled_by,
    legal_graveyard_creature_refs,
    legal_sacrifice_creature_refs,
)


# === p2_b2_23_choices ===
def _eligible_charnel_candidates(query: Any, player: str) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("graveyard",), owner=player):
        types = {str(t).casefold() for t in row.types}
        if "creature" in types:
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class CharnelSerenadeReanimateChoiceHandler:
    operation: str = CHARNEL_REANIMATE_OP
    handler_id: str = CHARNEL_REANIMATE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.1h", "122.6a", "608.2c")
    capability_dependencies: tuple[str, ...] = CHARNEL_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_23_version",
        "player",
        "counter",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("ZoneMoveIntent with EffectEntryCounter(finality)",)
    replay_fixture: str = "charnel-serenade"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_36",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        counter = str(effect.get("counter") or "finality")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or counter != "finality"
        ):
            raise SemanticChoiceError("Charnel Serenade reanimate effect is malformed")
        candidates = _eligible_charnel_candidates(context.query, player)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No creature card in your graveyard to return.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Return a creature card from your graveyard to the battlefield "
                    "with a finality counter on it."
                ),
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("graveyard",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({}),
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
        counter = str(effect.get("counter") or "finality")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or counter != "finality"
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Charnel Serenade reanimate continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one creature card from your graveyard")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal Charnel Serenade reanimation choice")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("graveyard",))
        if (
            row is None
            or row.owner != player
            or row.logical_object_id != expected_logical
            or "creature" not in {str(t).casefold() for t in row.types}
        ):
            return SemanticChoiceCompletion()
        intent = CharnelSerenadeReanimateIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            card_ref=ref,
            expected_logical_object_id=expected_logical,
            counter=counter,
            reason=str(
                continuation.semantic_frame.label
                if hasattr(continuation.semantic_frame, "label")
                else "Charnel Serenade"
            ),
        )
        return SemanticChoiceCompletion(intents=(intent,))


# === p2_b4_27_choices ===
def _extract_selected_player(response: Any, field_name: str) -> str:
    if isinstance(response, Mapping):
        for key in (field_name, "target_opponent", "player", "seat", "selected_player"):
            val = response.get(key)
            if isinstance(val, str) and val:
                return val
        return ""
    if isinstance(response, str):
        return response
    if response is None:
        return ""
    raise SemanticChoiceError(f"Unsupported player choice response: {type(response).__name__}")


def _normalize_draw_choices(raw: Any) -> tuple[tuple[str, bool], ...]:
    if not raw:
        return ()
    if isinstance(raw, Mapping):
        return tuple(sorted((str(k), bool(v)) for k, v in raw.items()))
    if isinstance(raw, (list, tuple)):
        pairs: list[tuple[str, bool]] = []
        for item in raw:
            if isinstance(item, (list, tuple)) and len(item) == 2:
                pairs.append((str(item[0]), bool(item[1])))
        return tuple(sorted(pairs))
    return ()


# ---------------------------------------------------------------------------
# 1. Curious Herd
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CuriousHerdChoiceHandler:
    operation: str = CURIOUS_HERD_OP
    handler_id: str = CURIOUS_HERD_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.target_opponent_artifact_count_beast_tokens"
    rule_references: tuple[str, ...] = ("111.1", "115.1a", "608.2h")
    capability_dependencies: tuple[str, ...] = (CURIOUS_HERD_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_27_version",
        "_actor",
        "_source_ref",
        "target_opponent",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_opponents",
    )
    mutation_path: tuple[str, ...] = ("players.zones.battlefield", "players.stats")
    replay_fixture: str = "curious_herd_artifact_beast_tokens"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_147",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_27_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_27_version for Curious Herd"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        opponents = legal_opponents(context, actor)

        preset = str(effect.get("target_opponent") or "")
        if preset:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CURIOUS_HERD_OP,
                        "p2_b4_27_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_opponent": preset,
                    }
                ),
                preparation_intents=(
                    CuriousHerdIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_opponent=preset,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{CURIOUS_HERD_NAME}: target opponent pre-selected",
                    prepend_effects=(),
                ),
            )

        if not opponents:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CURIOUS_HERD_OP,
                        "p2_b4_27_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_opponent": "",
                    }
                ),
                preparation_intents=(
                    CuriousHerdIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_opponent="",
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{CURIOUS_HERD_NAME}: no legal opponents",
                    prepend_effects=(),
                ),
            )

        choice = ScalarChoice(
            field_name="target_opponent",
            legal_values=opponents,
            nonempty=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose target opponent for {CURIOUS_HERD_NAME}",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": CURIOUS_HERD_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_opponents": opponents,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CURIOUS_HERD_OP,
                    "p2_b4_27_version": 1,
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
        if effect.get("p2_b4_27_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_27_version for Curious Herd"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        selected = _extract_selected_player(response, "target_opponent")
        opponents = set(legal_opponents(context, actor))
        valid_target = selected if selected in opponents else ""
        return SemanticChoiceCompletion(
            intents=(
                CuriousHerdIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_opponent=valid_target,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Decoy Gambit
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DecoyGambitChoiceHandler:
    operation: str = DECOY_GAMBIT_OP
    handler_id: str = DECOY_GAMBIT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.per_opponent_bounce_unless_draw"
    rule_references: tuple[str, ...] = (
        "101.4",
        "115.1a",
        "118.12",
        "121.1",
        "701.17",
    )
    capability_dependencies: tuple[str, ...] = (DECOY_GAMBIT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_27_version",
        "_actor",
        "_source_ref",
        "target_refs",
        "controller_draw_choices",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "candidate_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.hand",
        "players.zones.library",
        "players.stats",
    )
    replay_fixture: str = "decoy_gambit_per_opponent_bounce_unless_draw"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_147",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_27_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_27_version for Decoy Gambit"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        draw_choices = _normalize_draw_choices(effect.get("controller_draw_choices"))

        if "target_refs" in effect and effect.get("target_refs") is not None:
            preset_refs = tuple(
                str(r) for r in (effect.get("target_refs") or ()) if r
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DECOY_GAMBIT_OP,
                        "p2_b4_27_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_refs": preset_refs,
                        "controller_draw_choices": FrozenMap(dict(draw_choices)),
                    }
                ),
                preparation_intents=(
                    DecoyGambitIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_refs=preset_refs,
                        controller_draw_choices=draw_choices,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{DECOY_GAMBIT_NAME}: targets pre-selected",
                    prepend_effects=(),
                ),
            )

        candidates = legal_opponent_creatures(context, actor)
        candidate_refs = tuple(str(c.ref) for c in candidates)
        if not candidate_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DECOY_GAMBIT_OP,
                        "p2_b4_27_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_refs": (),
                        "controller_draw_choices": FrozenMap(dict(draw_choices)),
                    }
                ),
                preparation_intents=(
                    DecoyGambitIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_refs=(),
                        controller_draw_choices=draw_choices,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{DECOY_GAMBIT_NAME}: no legal opponent creatures",
                    prepend_effects=(),
                ),
            )

        opponents_with_creatures = {_card_controller(c) for c in candidates}
        choice = ObjectChoice(
            field_name="target_refs",
            legal_refs=candidate_refs,
            zones=("battlefield",),
            minimum=0,
            maximum=len(opponents_with_creatures),
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose up to one target creature per opponent for {DECOY_GAMBIT_NAME}",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": DECOY_GAMBIT_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "candidate_refs": candidate_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": DECOY_GAMBIT_OP,
                    "p2_b4_27_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "controller_draw_choices": FrozenMap(dict(draw_choices)),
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
        if effect.get("p2_b4_27_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_27_version for Decoy Gambit"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        draw_choices = _normalize_draw_choices(effect.get("controller_draw_choices"))
        if isinstance(response, Mapping) and "controller_draw_choices" in response:
            draw_choices = _normalize_draw_choices(response.get("controller_draw_choices"))

        selected = _extract_selected_refs(response, "target_refs")
        candidates = {str(c.ref): c for c in legal_opponent_creatures(context, actor)}
        valid_unique: list[str] = []
        seen_opponents: set[str] = set()
        seen_refs: set[str] = set()
        for ref in selected:
            if ref in seen_refs or ref not in candidates:
                continue
            ctrl = _card_controller(candidates[ref])
            if ctrl in seen_opponents:
                continue
            seen_refs.add(ref)
            seen_opponents.add(ctrl)
            valid_unique.append(ref)

        return SemanticChoiceCompletion(
            intents=(
                DecoyGambitIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_refs=tuple(valid_unique),
                    controller_draw_choices=draw_choices,
                ),
            ),
            prepend_effects=(),
        )


P2_B4_27_CHOICE_HANDLERS = (
    CuriousHerdChoiceHandler(),
    DecoyGambitChoiceHandler(),
)


# === p2_b6_37_choices ===
def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "mode"):
            val = response.get(key)
            if isinstance(val, str):
                return val
    raise SemanticChoiceError(
        f"Expected scalar string response for '{field_name}', got {type(response).__name__}"
    )


def _extract_multi_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        if response.lower() in ("", "decline", "none"):
            return ()
        return (response,)
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError("Multi-ref response entries must be strings")
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_multi_refs(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported multi-ref response: {type(response).__name__}"
    )


# ---------------------------------------------------------------------------
# Axgard Artisan handler
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AxgardArtisanChoiceHandler:
    handler_id: str = AXGARD_ARTISAN_HANDLER_ID
    operation: str = AXGARD_ARTISAN_OP
    capability: str = AXGARD_ARTISAN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.10a", "CR 122.1", "CR 400.7", "CR 603.2")
    capability_dependencies: tuple[str, ...] = (AXGARD_ARTISAN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        counter_kind = str(effect.get("counter_kind", "+1/+1"))
        counter_amount = int(effect.get("counter_amount", 1) or 0)
        turn_seq = effect.get("turn_sequence")
        if not isinstance(turn_seq, int) or isinstance(turn_seq, bool):
            turn_seq = _current_turn_sequence(host_or_query)

        if counter_kind != "+1/+1" or counter_amount < 1:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="not_plus_one_counter"),
                continuation_effect=FrozenMap({}),
            )
        if axgard_artisan_already_triggered_this_turn(
            host_or_query, controller, source_object_id, turn_seq
        ):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="already_triggered_this_turn"),
                continuation_effect=FrozenMap({}),
            )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="create_treasure_token"),
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "controller": controller,
                    "source_object_id": source_object_id,
                    "counter_kind": counter_kind,
                    "counter_amount": counter_amount,
                    "turn_sequence": turn_seq,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        counter_kind = str(effect.get("counter_kind", "+1/+1"))
        counter_amount = int(effect.get("counter_amount", 1) or 0)
        turn_seq = effect.get("turn_sequence")
        if not isinstance(turn_seq, int) or isinstance(turn_seq, bool):
            turn_seq = _current_turn_sequence(host_or_query)

        return SemanticChoiceCompletion(
            intents=(
                AxgardArtisanCreateTreasureIntent(
                    controller=controller,
                    source_object_id=source_object_id,
                    source_ref=source_ref,
                    turn_sequence=turn_seq,
                    counter_kind=counter_kind,
                    counter_amount=counter_amount,
                ),
            )
        )


# ---------------------------------------------------------------------------
# Oracle of Tragedy handlers
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OracleOfTragedyChoiceHandler:
    handler_id: str = ORACLE_OF_TRAGEDY_HANDLER_ID
    operation: str = ORACLE_OF_TRAGEDY_OP
    capability: str = ORACLE_OF_TRAGEDY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 603.6a",
        "CR 603.6c",
        "CR 700.2",
        "CR 701.8",
        "CR 701.20",
    )
    capability_dependencies: tuple[str, ...] = (ORACLE_OF_TRAGEDY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        request = SemanticChoiceRequest(
            prompt=f"{ORACLE_OF_TRAGEDY_NAME}: Choose one mode.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=ORACLE_LEGAL_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": ORACLE_OF_TRAGEDY_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "modes": list(ORACLE_LEGAL_MODES),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        mode = _extract_scalar(response, "mode")
        if mode not in ORACLE_LEGAL_MODES:
            raise SemanticChoiceError(
                f"Illegal mode {mode!r} for {ORACLE_OF_TRAGEDY_NAME}; legal={ORACLE_LEGAL_MODES!r}"
            )
        if mode == ORACLE_MODE_LOOT:
            return SemanticChoiceCompletion(
                intents=(
                    OracleOfTragedyDrawIntent(
                        controller=controller,
                        source_ref=source_ref,
                        amount=1,
                    ),
                ),
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": ORACLE_OF_TRAGEDY_DISCARD_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                        }
                    ),
                ),
            )
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap(
                    {
                        "op": ORACLE_OF_TRAGEDY_SHUFFLE_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                    }
                ),
            ),
        )


@dataclass(frozen=True)
class OracleOfTragedyDiscardChoiceHandler:
    handler_id: str = ORACLE_OF_TRAGEDY_DISCARD_HANDLER_ID
    operation: str = ORACLE_OF_TRAGEDY_DISCARD_OP
    capability: str = ORACLE_OF_TRAGEDY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.8",)
    capability_dependencies: tuple[str, ...] = (ORACLE_OF_TRAGEDY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        hand_refs = legal_hand_cards(host_or_query, controller)
        if not hand_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="empty_hand_no_discard"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{ORACLE_OF_TRAGEDY_NAME}: Discard a card.",
            choice=ObjectChoice(
                field_name="card_ref",
                zones=("hand",),
                legal_refs=hand_refs,
                minimum=1,
                maximum=min(1, len(hand_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ORACLE_OF_TRAGEDY_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        refs = _extract_multi_refs(response, "card_ref")
        if len(refs) != 1 or refs[0] not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal discard target for {ORACLE_OF_TRAGEDY_NAME}: {refs!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                OracleOfTragedyDiscardIntent(
                    controller=controller,
                    source_ref=source_ref,
                    card_ref=refs[0],
                ),
            )
        )


@dataclass(frozen=True)
class OracleOfTragedyShuffleChoiceHandler:
    handler_id: str = ORACLE_OF_TRAGEDY_SHUFFLE_HANDLER_ID
    operation: str = ORACLE_OF_TRAGEDY_SHUFFLE_OP
    capability: str = ORACLE_OF_TRAGEDY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.20",)
    capability_dependencies: tuple[str, ...] = (ORACLE_OF_TRAGEDY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_graveyard_mv3_cards(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_graveyard_cards_mv_ge_3"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{ORACLE_OF_TRAGEDY_NAME}: Choose up to four target cards with mana value 3 "
                "or greater from your graveyard to shuffle into your library."
            ),
            choice=ObjectChoice(
                field_name="card_refs",
                zones=("graveyard",),
                legal_refs=legal_refs,
                minimum=0,
                maximum=min(ORACLE_MAX_SHUFFLE_TARGETS, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ORACLE_OF_TRAGEDY_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        refs = _extract_multi_refs(response, "card_refs")
        if len(refs) > ORACLE_MAX_SHUFFLE_TARGETS:
            raise SemanticChoiceError(
                f"{ORACLE_OF_TRAGEDY_NAME} allows at most {ORACLE_MAX_SHUFFLE_TARGETS} targets, got {len(refs)}"
            )
        if len(set(refs)) != len(refs):
            raise SemanticChoiceError(
                f"Duplicate targets are not allowed for {ORACLE_OF_TRAGEDY_NAME}: {refs!r}"
            )
        legal = set(request.choice.legal_refs)
        for ref in refs:
            if ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal graveyard target for {ORACLE_OF_TRAGEDY_NAME}: {ref!r}"
                )
        return SemanticChoiceCompletion(
            intents=(
                OracleOfTragedyShuffleIntent(
                    controller=controller,
                    source_ref=source_ref,
                    card_refs=refs,
                ),
            )
        )


P2_B6_37_CHOICE_HANDLERS: tuple[Any, ...] = (
    AxgardArtisanChoiceHandler(),
    OracleOfTragedyChoiceHandler(),
    OracleOfTragedyDiscardChoiceHandler(),
    OracleOfTragedyShuffleChoiceHandler(),
)


# === p2_b7_33_choices ===
def _extract_selected_ref(response: Any, field_name: str, card_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "ref", "refs", "value", "choice"):
            if key in response:
                return _extract_selected_ref(response[key], field_name, card_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{card_name}' ({field_name}), got {response!r}"
    )


@dataclass(frozen=True)
class BloodForBonesCostChoiceHandler:
    handler_id: str = BLOOD_FOR_BONES_COST_HANDLER_ID
    operation: str = BLOOD_FOR_BONES_COST_OP
    capability: str = BLOOD_FOR_BONES_COST_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 118.8",
        "CR 601.2h",
        "CR 701.17",
    )
    capability_dependencies: tuple[str, ...] = (BLOOD_FOR_BONES_COST_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        prebound = str(effect.get("sacrifice_ref") or "")
        legal_refs = legal_sacrifice_creature_refs(host_or_query, controller)

        if prebound and prebound in legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="blood_for_bones_cost_prebound"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    BloodForBonesSacrificeCostIntent(
                        controller=controller,
                        source_ref=source_ref,
                        sacrifice_ref=prebound,
                    ),
                ),
            )

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="blood_for_bones_no_creature_to_sacrifice"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        request = SemanticChoiceRequest(
            prompt=f"{BLOOD_FOR_BONES_NAME}: Sacrifice a creature you control as an additional cost.",
            choice=ObjectChoice(
                field_name="sacrifice_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": BLOOD_FOR_BONES_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "step": "additional_cost",
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        sac_ref = _extract_selected_ref(response, "sacrifice_ref", BLOOD_FOR_BONES_NAME)
        legal_refs = request.choice.legal_refs
        if sac_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal sacrifice choice for {BLOOD_FOR_BONES_NAME}: {sac_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                BloodForBonesSacrificeCostIntent(
                    controller=controller,
                    source_ref=source_ref,
                    sacrifice_ref=sac_ref,
                ),
            ),
        )


@dataclass(frozen=True)
class BloodForBonesChoiceHandler:
    handler_id: str = BLOOD_FOR_BONES_HANDLER_ID
    operation: str = BLOOD_FOR_BONES_OP
    capability: str = BLOOD_FOR_BONES_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 400.7",
        "CR 608.2",
        "CR 608.2c",
    )
    capability_dependencies: tuple[str, ...] = (BLOOD_FOR_BONES_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        phase = str(effect.get("phase") or BLOOD_FOR_BONES_PHASE_REANIMATE)

        if phase == BLOOD_FOR_BONES_PHASE_RAISE_DEAD:
            excluded_ref = str(effect.get("excluded_ref") or "")
            excluded = frozenset({excluded_ref}) if excluded_ref else frozenset()
            other_refs = legal_graveyard_creature_refs(
                host_or_query,
                controller,
                excluded_refs=excluded,
            )
            if not other_refs:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="blood_for_bones_no_other_creature_in_graveyard"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(),
                )
            continuation = dict(effect)
            continuation["controller"] = controller
            continuation["source_ref"] = source_ref
            continuation["phase"] = BLOOD_FOR_BONES_PHASE_RAISE_DEAD
            continuation["excluded_ref"] = excluded_ref
            request = SemanticChoiceRequest(
                prompt=(
                    f"{BLOOD_FOR_BONES_NAME}: Return another creature card from your "
                    f"graveyard to your hand."
                ),
                choice=ObjectChoice(
                    field_name="raise_ref",
                    zones=("graveyard",),
                    legal_refs=other_refs,
                    minimum=1,
                    maximum=min(1, len(other_refs)),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": BLOOD_FOR_BONES_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "source_ref": source_ref,
                        "phase": BLOOD_FOR_BONES_PHASE_RAISE_DEAD,
                        "excluded_ref": excluded_ref,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(continuation),
            )

        gy_refs = legal_graveyard_creature_refs(host_or_query, controller)
        if not gy_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="blood_for_bones_no_creatures_in_graveyard"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(),
            )
        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["phase"] = BLOOD_FOR_BONES_PHASE_REANIMATE
        request = SemanticChoiceRequest(
            prompt=(
                f"{BLOOD_FOR_BONES_NAME}: Return a creature card from your graveyard "
                f"to the battlefield."
            ),
            choice=ObjectChoice(
                field_name="reanimate_ref",
                zones=("graveyard",),
                legal_refs=gy_refs,
                minimum=1,
                maximum=min(1, len(gy_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": BLOOD_FOR_BONES_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "phase": BLOOD_FOR_BONES_PHASE_REANIMATE,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        phase = str(effect.get("phase") or BLOOD_FOR_BONES_PHASE_REANIMATE)

        if phase == BLOOD_FOR_BONES_PHASE_RAISE_DEAD:
            excluded_ref = str(effect.get("excluded_ref") or "")
            raise_ref = _extract_selected_ref(response, "raise_ref", BLOOD_FOR_BONES_NAME)
            if raise_ref not in request.choice.legal_refs or (
                excluded_ref and raise_ref == excluded_ref
            ):
                raise SemanticChoiceError(
                    f"Illegal raise_dead choice for {BLOOD_FOR_BONES_NAME}: {raise_ref!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    BloodForBonesRaiseDeadIntent(
                        controller=controller,
                        source_ref=source_ref,
                        raise_ref=raise_ref,
                        excluded_ref=excluded_ref,
                    ),
                ),
            )

        reanimate_ref = _extract_selected_ref(response, "reanimate_ref", BLOOD_FOR_BONES_NAME)
        if reanimate_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal reanimate choice for {BLOOD_FOR_BONES_NAME}: {reanimate_ref!r}"
            )
        remaining = legal_graveyard_creature_refs(
            host_or_query,
            controller,
            excluded_refs=frozenset({reanimate_ref}),
        )
        prepend: tuple[dict[str, Any], ...] = ()
        if remaining:
            prepend = (
                {
                    "op": BLOOD_FOR_BONES_OP,
                    "p2_b7_33_version": 1,
                    "controller": controller,
                    "source_ref": source_ref,
                    "phase": BLOOD_FOR_BONES_PHASE_RAISE_DEAD,
                    "excluded_ref": reanimate_ref,
                },
            )
        return SemanticChoiceCompletion(
            intents=(
                BloodForBonesReanimateIntent(
                    controller=controller,
                    source_ref=source_ref,
                    reanimate_ref=reanimate_ref,
                ),
            ),
            prepend_effects=prepend,
        )


@dataclass(frozen=True)
class CombineGuildmageEtbCounterChoiceHandler:
    handler_id: str = COMBINE_GUILDMAGE_ETB_HANDLER_ID
    operation: str = COMBINE_GUILDMAGE_ETB_OP
    capability: str = COMBINE_GUILDMAGE_ETB_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 122.1a",
        "CR 602.2",
        "CR 614.1c",
        "CR 614.12",
    )
    capability_dependencies: tuple[str, ...] = (COMBINE_GUILDMAGE_ETB_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="combine_guildmage_etb_bonus_applied"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                CombineGuildmageEtbCounterIntent(
                    controller=controller,
                    source_ref=source_ref,
                    bonus_counters=1,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            f"{COMBINE_GUILDMAGE_NAME} ETB counter ability has no interactive choice to complete"
        )


@dataclass(frozen=True)
class CombineGuildmageMoveCounterChoiceHandler:
    handler_id: str = COMBINE_GUILDMAGE_MOVE_HANDLER_ID
    operation: str = COMBINE_GUILDMAGE_MOVE_OP
    capability: str = COMBINE_GUILDMAGE_MOVE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1c",
        "CR 122.5",
        "CR 602.2",
        "CR 608.2b",
    )
    capability_dependencies: tuple[str, ...] = (COMBINE_GUILDMAGE_MOVE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        from_ref = str(effect.get("from_ref") or "")
        to_ref = str(effect.get("to_ref") or "")
        from_card = _card_by_ref(host_or_query, from_ref)
        to_card = _card_by_ref(host_or_query, to_ref)
        legal = (
            _is_creature_controlled_by(host_or_query, from_card, controller)
            and _is_creature_controlled_by(host_or_query, to_card, controller)
            and from_card is not None
            and to_card is not None
            and str(from_card.object_id) != str(to_card.object_id)
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason=(
                    "combine_guildmage_move_plus_one_counter"
                    if legal
                    else "combine_guildmage_illegal_or_missing_targets"
                )
            ),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                CombineGuildmageMoveCounterIntent(
                    controller=controller,
                    source_ref=source_ref,
                    from_ref=from_ref,
                    to_ref=to_ref,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            f"{COMBINE_GUILDMAGE_NAME} move counter ability has no interactive choice to complete"
        )


P2_B7_33_CHOICE_HANDLERS = (
    BloodForBonesCostChoiceHandler(),
    BloodForBonesChoiceHandler(),
    CombineGuildmageEtbCounterChoiceHandler(),
    CombineGuildmageMoveCounterChoiceHandler(),
)


__all__ = [
    "CharnelSerenadeReanimateChoiceHandler",
]
