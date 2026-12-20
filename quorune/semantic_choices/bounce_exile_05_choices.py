"""Consolidated P2 Stage B choices module: bounce_exile_05_choices.

Bundles: p2_b3_51_choices, p2_b6_53_choices, p2_b7_20_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.bounce_exile_vivien_zndrsplt_runtime import (
    FRIEND_OR_FOE_CHOICES,
    VIVIEN_STAMPEDE_DELAYED_DRAW_CAPABILITY,
    VIVIEN_STAMPEDE_DELAYED_DRAW_HANDLER_ID,
    VIVIEN_STAMPEDE_DELAYED_DRAW_OP,
    VIVIEN_STAMPEDE_GRANT_CAPABILITY,
    VIVIEN_STAMPEDE_GRANT_HANDLER_ID,
    VIVIEN_STAMPEDE_GRANT_OP,
    VIVIEN_STAMPEDE_NAME,
    ZNDRSPLTS_JUDGMENT_CAPABILITY,
    ZNDRSPLTS_JUDGMENT_HANDLER_ID,
    ZNDRSPLTS_JUDGMENT_NAME,
    ZNDRSPLTS_JUDGMENT_OP,
    ViviensStampedeDelayedDrawIntent,
    ViviensStampedeGrantIntent,
    ZndrspltsJudgmentIntent,
    controlled_creature_refs,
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
from ..semantic_runtime.bounce_exile_04_runtime import (
    SPARK_CAPABILITY,
    SPARK_DECISION_HANDLER_ID,
    SPARK_DECISION_OP,
    SPARK_HANDLER_ID,
    SPARK_MODE_DEAL_DAMAGE,
    SPARK_MODE_PLAY_UNTIL_EOT,
    SPARK_NAME,
    SPARK_OP,
    TRAGIC_ACTION_DISCARD,
    TRAGIC_ACTION_RETURN_LAND,
    TRAGIC_CAPABILITY,
    TRAGIC_CHOOSE_HANDLER_ID,
    TRAGIC_CHOOSE_OP,
    TRAGIC_DISCARD_HANDLER_ID,
    TRAGIC_DISCARD_OP,
    TRAGIC_DRAW_HANDLER_ID,
    TRAGIC_DRAW_OP,
    TRAGIC_NAME,
    TRAGIC_RETURN_LAND_HANDLER_ID,
    TRAGIC_RETURN_LAND_OP,
    SparkOfCreativityExileIntent,
    SparkOfCreativityResolveIntent,
    TragicLessonDiscardIntent,
    TragicLessonDrawIntent,
    TragicLessonReturnLandIntent,
    _current_turn_sequence,
    latest_spark_exile_record,
    legal_battlefield_creatures,
    legal_controlled_lands,
    legal_hand_cards,
)
from ..semantic_runtime.bounce_exile_01_runtime import (
    AGONIZING_REMORSE_CAPABILITY,
    AGONIZING_REMORSE_HANDLER_ID,
    AGONIZING_REMORSE_LIFE_LOSS,
    AGONIZING_REMORSE_NAME,
    AGONIZING_REMORSE_OP,
    SERPENT_CAPABILITY,
    SERPENT_HANDLER_ID,
    SERPENT_NAME,
    SERPENT_OP,
    AgonizingRemorseIntent,
    SerpentOfYawningDepthsStaticIntent,
    agonizing_remorse_candidates,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# === p2_b3_51_choices ===
def _require_version_and_actor(effect: Mapping[str, Any], context: Any, label: str) -> str:
    if effect.get("p2_b3_51_version") != 1:
        raise SemanticChoiceError(f"{label} effect version is invalid")
    actor = effect.get("_actor") or getattr(context, "actor", None)
    if type(actor) is not str or not actor:
        raise SemanticChoiceError(f"{label} requires a valid actor")
    return actor


# ---------------------------------------------------------------------------
# 1. Vivien's Stampede — keyword grant + delayed draw scheduling
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ViviensStampedeGrantChoiceHandler:
    operation: str = VIVIEN_STAMPEDE_GRANT_OP
    handler_id: str = VIVIEN_STAMPEDE_GRANT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.keyword_grant"
    rule_references: tuple[str, ...] = ("611.2c", "702.19", "702.20", "702.121")
    capability_dependencies: tuple[str, ...] = (VIVIEN_STAMPEDE_GRANT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_51_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "keywords")
    mutation_path: tuple[str, ...] = ("annotations",)
    replay_fixture: str = "viviens-stampede-grant"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_111",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = _require_version_and_actor(effect, context, VIVIEN_STAMPEDE_NAME)
        source_ref = effect.get("_source_ref") or ""
        intent = ViviensStampedeGrantIntent(
            actor=actor,
            source_ref=str(source_ref),
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "_actor": actor,
                    "_source_ref": str(source_ref),
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{VIVIEN_STAMPEDE_NAME} grants vigilance, trample, and melee EOT",
            ),
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        answer: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(f"{VIVIEN_STAMPEDE_NAME} grant handler auto-continues")


# ---------------------------------------------------------------------------
# 2. Vivien's Stampede — delayed draw at beginning of next main phase
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ViviensStampedeDelayedDrawChoiceHandler:
    operation: str = VIVIEN_STAMPEDE_DELAYED_DRAW_OP
    handler_id: str = VIVIEN_STAMPEDE_DELAYED_DRAW_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.delayed"
    rule_references: tuple[str, ...] = ("603.7", "505.1", "121.1")
    capability_dependencies: tuple[str, ...] = (VIVIEN_STAMPEDE_DELAYED_DRAW_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_51_version",
        "_actor",
        "_source_ref",
        "_turn_sequence",
        "_damaged_player_ids",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("hand", "library")
    replay_fixture: str = "viviens-stampede-delayed-draw"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_111",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = _require_version_and_actor(
            effect, context, f"{VIVIEN_STAMPEDE_NAME} delayed draw"
        )
        source_ref = effect.get("_source_ref") or ""
        turn_seq = effect.get("_turn_sequence")
        damaged = effect.get("_damaged_player_ids") or ()
        damaged_tuple = tuple(str(pid) for pid in damaged if isinstance(pid, str) and pid)
        intent = ViviensStampedeDelayedDrawIntent(
            actor=actor,
            source_ref=str(source_ref),
            turn_sequence=int(turn_seq) if turn_seq is not None else None,
            damaged_player_ids=damaged_tuple,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "_actor": actor,
                    "_source_ref": str(source_ref),
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{VIVIEN_STAMPEDE_NAME} delayed draw trigger",
            ),
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        answer: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            f"{VIVIEN_STAMPEDE_NAME} delayed draw handler auto-continues"
        )


# ---------------------------------------------------------------------------
# 3. Zndrsplt's Judgment — friend or foe (copy for friends, then bounce foes)
# ---------------------------------------------------------------------------

def _resolve_players(effect: Mapping[str, Any], context: Any, actor: str) -> tuple[str, ...]:
    raw_players = effect.get("_players")
    if isinstance(raw_players, (list, tuple)) and raw_players:
        return tuple(str(p) for p in raw_players if isinstance(p, str) and p)
    state = getattr(context, "state", None)
    if state is not None and isinstance(getattr(state, "players", None), Mapping):
        players = list(state.players.keys())
        if actor in players:
            idx = players.index(actor)
            return tuple(players[idx:] + players[:idx])
        return tuple(players)
    return (actor,)


def _normalize_str_map(raw: Any) -> dict[str, str]:
    if not isinstance(raw, Mapping):
        return {}
    return {str(k): str(v) for k, v in raw.items() if isinstance(k, str) and isinstance(v, str)}


def _extract_choice_value(answer: Any, field_name: str) -> str:
    if isinstance(answer, Mapping):
        val = answer.get(field_name)
    else:
        val = answer
    if isinstance(val, (list, tuple)):
        if len(val) != 1:
            raise SemanticChoiceError(
                f"{ZNDRSPLTS_JUDGMENT_NAME} requires exactly 1 choice for {field_name}"
            )
        val = val[0]
    if type(val) is not str or not val:
        raise SemanticChoiceError(
            f"{ZNDRSPLTS_JUDGMENT_NAME} invalid answer for {field_name}: {answer!r}"
        )
    return val


@dataclass(frozen=True, slots=True)
class ZndrspltsJudgmentChoiceHandler:
    operation: str = ZNDRSPLTS_JUDGMENT_OP
    handler_id: str = ZNDRSPLTS_JUDGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.friend_or_foe"
    rule_references: tuple[str, ...] = ("111.2", "707.2", "701.1", "101.4")
    capability_dependencies: tuple[str, ...] = (ZNDRSPLTS_JUDGMENT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_51_version",
        "_actor",
        "_source_ref",
        "_players",
        "_player_choices",
        "_copy_choices",
        "_bounce_choices",
        "_phase",
        "_current_player",
        "_legal_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "phase",
        "target_player",
        "legal_refs",
        "legal_values",
    )
    mutation_path: tuple[str, ...] = ("battlefield", "hand")
    replay_fixture: str = "zndrsplts-judgment"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_111",)

    def _next_step(
        self,
        effect: Mapping[str, Any],
        context: Any,
        *,
        actor: str,
        players: tuple[str, ...],
        player_choices: dict[str, str],
        copy_choices: dict[str, str],
        bounce_choices: dict[str, str],
    ) -> SemanticChoicePreparation:
        query = getattr(context, "query", None)

        # Phase 1: choose friend or foe for each player in APNAP order.
        for pid in players:
            if pid not in player_choices:
                continuation = FrozenMap(
                    {
                        **dict(effect),
                        "_actor": actor,
                        "_players": players,
                        "_player_choices": FrozenMap(player_choices),
                        "_copy_choices": FrozenMap(copy_choices),
                        "_bounce_choices": FrozenMap(bounce_choices),
                        "_phase": "friend_or_foe",
                        "_current_player": pid,
                    }
                )
                return SemanticChoicePreparation(
                    request=SemanticChoiceRequest(
                        prompt=(
                            f"{ZNDRSPLTS_JUDGMENT_NAME}: Choose friend or foe "
                            f"for player {pid}."
                        ),
                        choice=ScalarChoice(
                            field_name="friend_or_foe",
                            legal_values=FRIEND_OR_FOE_CHOICES,
                        ),
                        public_context=FrozenMap(
                            {
                                "card_name": ZNDRSPLTS_JUDGMENT_NAME,
                                "phase": "friend_or_foe",
                                "target_player": pid,
                                "legal_values": list(FRIEND_OR_FOE_CHOICES),
                            }
                        ),
                    ),
                    continuation_effect=continuation,
                )

        friends = tuple(p for p in players if player_choices.get(p) == "friend")
        foes = tuple(p for p in players if player_choices.get(p) == "foe")

        # Phase 2: friends choose a creature they control to copy (BEFORE foes).
        if query is not None:
            for fid in friends:
                if fid in copy_choices:
                    continue
                legal_refs = controlled_creature_refs(query, fid)
                if not legal_refs:
                    continue
                continuation = FrozenMap(
                    {
                        **dict(effect),
                        "_actor": actor,
                        "_players": players,
                        "_player_choices": FrozenMap(player_choices),
                        "_copy_choices": FrozenMap(copy_choices),
                        "_bounce_choices": FrozenMap(bounce_choices),
                        "_phase": "friend_copy",
                        "_current_player": fid,
                        "_legal_refs": legal_refs,
                    }
                )
                return SemanticChoicePreparation(
                    request=SemanticChoiceRequest(
                        prompt=(
                            f"{ZNDRSPLTS_JUDGMENT_NAME}: Friend {fid}, choose a "
                            "creature you control to create a token copy of."
                        ),
                        choice=ObjectChoice(
                            field_name="copy_creature_ref",
                            legal_refs=legal_refs,
                            zones=("battlefield",),
                            visibility="actor_private",
                            minimum=1,
                            maximum=1,
                        ),
                        public_context=FrozenMap(
                            {
                                "card_name": ZNDRSPLTS_JUDGMENT_NAME,
                                "phase": "friend_copy",
                                "target_player": fid,
                                "legal_refs": list(legal_refs),
                            }
                        ),
                    ),
                    continuation_effect=continuation,
                )

            # Phase 3: foes choose a creature they control to return to owner's hand.
            for eid in foes:
                if eid in bounce_choices:
                    continue
                legal_refs = controlled_creature_refs(query, eid)
                if not legal_refs:
                    continue
                continuation = FrozenMap(
                    {
                        **dict(effect),
                        "_actor": actor,
                        "_players": players,
                        "_player_choices": FrozenMap(player_choices),
                        "_copy_choices": FrozenMap(copy_choices),
                        "_bounce_choices": FrozenMap(bounce_choices),
                        "_phase": "foe_bounce",
                        "_current_player": eid,
                        "_legal_refs": legal_refs,
                    }
                )
                return SemanticChoicePreparation(
                    request=SemanticChoiceRequest(
                        prompt=(
                            f"{ZNDRSPLTS_JUDGMENT_NAME}: Foe {eid}, choose a "
                            "creature you control to return to its owner's hand."
                        ),
                        choice=ObjectChoice(
                            field_name="bounce_creature_ref",
                            legal_refs=legal_refs,
                            zones=("battlefield",),
                            visibility="actor_private",
                            minimum=1,
                            maximum=1,
                        ),
                        public_context=FrozenMap(
                            {
                                "card_name": ZNDRSPLTS_JUDGMENT_NAME,
                                "phase": "foe_bounce",
                                "target_player": eid,
                                "legal_refs": list(legal_refs),
                            }
                        ),
                    ),
                    continuation_effect=continuation,
                )

        # All phases complete — emit intent (executes friends first, then foes).
        ordered_copies = tuple(
            (fid, copy_choices[fid]) for fid in friends if fid in copy_choices
        )
        ordered_bounces = tuple(
            (eid, bounce_choices[eid]) for eid in foes if eid in bounce_choices
        )
        intent = ZndrspltsJudgmentIntent(
            actor=actor,
            friends=friends,
            foes=foes,
            copy_choices=ordered_copies,
            bounce_choices=ordered_bounces,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "_actor": actor,
                    "_players": players,
                    "_player_choices": FrozenMap(player_choices),
                    "_copy_choices": FrozenMap(copy_choices),
                    "_bounce_choices": FrozenMap(bounce_choices),
                    "_phase": "complete",
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{ZNDRSPLTS_JUDGMENT_NAME} resolves friends then foes",
            ),
        )

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = _require_version_and_actor(effect, context, ZNDRSPLTS_JUDGMENT_NAME)
        players = _resolve_players(effect, context, actor)
        player_choices = _normalize_str_map(effect.get("_player_choices"))
        copy_choices = _normalize_str_map(effect.get("_copy_choices"))
        bounce_choices = _normalize_str_map(effect.get("_bounce_choices"))
        return self._next_step(
            effect,
            context,
            actor=actor,
            players=players,
            player_choices=player_choices,
            copy_choices=copy_choices,
            bounce_choices=bounce_choices,
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        answer: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = _require_version_and_actor(continuation, context, ZNDRSPLTS_JUDGMENT_NAME)
        players = _resolve_players(continuation, context, actor)
        phase = continuation.get("_phase")
        target_player = continuation.get("_current_player")
        if type(target_player) is not str or not target_player:
            raise SemanticChoiceError(f"{ZNDRSPLTS_JUDGMENT_NAME} missing _current_player")

        player_choices = _normalize_str_map(continuation.get("_player_choices"))
        copy_choices = _normalize_str_map(continuation.get("_copy_choices"))
        bounce_choices = _normalize_str_map(continuation.get("_bounce_choices"))

        if phase == "friend_or_foe":
            choice = _extract_choice_value(answer, "friend_or_foe")
            if choice not in FRIEND_OR_FOE_CHOICES:
                raise SemanticChoiceError(
                    f"{ZNDRSPLTS_JUDGMENT_NAME} invalid friend_or_foe value: {choice!r}"
                )
            player_choices[target_player] = choice
        elif phase == "friend_copy":
            legal_refs = tuple(continuation.get("_legal_refs") or ())
            chosen_ref = _extract_choice_value(answer, "copy_creature_ref")
            if chosen_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"{ZNDRSPLTS_JUDGMENT_NAME} copy choice {chosen_ref!r} is not legal"
                )
            copy_choices[target_player] = chosen_ref
        elif phase == "foe_bounce":
            legal_refs = tuple(continuation.get("_legal_refs") or ())
            chosen_ref = _extract_choice_value(answer, "bounce_creature_ref")
            if chosen_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"{ZNDRSPLTS_JUDGMENT_NAME} bounce choice {chosen_ref!r} is not legal"
                )
            bounce_choices[target_player] = chosen_ref
        else:
            raise SemanticChoiceError(f"{ZNDRSPLTS_JUDGMENT_NAME} invalid phase: {phase!r}")

        next_effect = dict(continuation)
        next_effect["_players"] = players
        next_effect["_player_choices"] = FrozenMap(player_choices)
        next_effect["_copy_choices"] = FrozenMap(copy_choices)
        next_effect["_bounce_choices"] = FrozenMap(bounce_choices)

        prep = self._next_step(
            next_effect,
            context,
            actor=actor,
            players=players,
            player_choices=player_choices,
            copy_choices=copy_choices,
            bounce_choices=bounce_choices,
        )
        if prep.auto_continue is not None:
            return SemanticChoiceCompletion(
                intents=prep.preparation_intents,
            )
        next_effect.update(dict(prep.continuation_effect))
        return SemanticChoiceCompletion(
            prepend_effects=(FrozenMap(next_effect),),
        )


P2_B3_51_CHOICE_HANDLERS = (
    ViviensStampedeGrantChoiceHandler(),
    ViviensStampedeDelayedDrawChoiceHandler(),
    ZndrspltsJudgmentChoiceHandler(),
)


# === p2_b6_53_choices ===
def _extract_single_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_value(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single value for '{field_name}', got {response!r}"
    )


@dataclass(frozen=True)
class SparkOfCreativityChoiceHandler:
    handler_id: str = SPARK_HANDLER_ID
    operation: str = SPARK_OP
    capability: str = SPARK_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1",
        "CR 120.3",
        "CR 202.3",
        "CR 400.7",
        "CR 406.1",
        "CR 608.2",
    )
    capability_dependencies: tuple[str, ...] = (SPARK_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_battlefield_creatures(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creatures"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{SPARK_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": SPARK_NAME,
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
        target_ref = _extract_single_value(response, "target_ref")
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal target creature for {SPARK_NAME}: {target_ref!r}"
            )
        decision_effect = FrozenMap(
            {
                "op": SPARK_DECISION_OP,
                "p2_b6_53_version": 1,
                "controller": controller,
                "source_ref": source_ref,
                "target_ref": target_ref,
            }
        )
        return SemanticChoiceCompletion(
            intents=(
                SparkOfCreativityExileIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            ),
            prepend_effects=(decision_effect,),
        )


@dataclass(frozen=True)
class SparkOfCreativityDecisionChoiceHandler:
    handler_id: str = SPARK_DECISION_HANDLER_ID
    operation: str = SPARK_DECISION_OP
    capability: str = SPARK_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 120.3",
        "CR 202.3",
        "CR 400.7",
        "CR 406.1",
        "CR 608.2",
    )
    capability_dependencies: tuple[str, ...] = (SPARK_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        exiled_ref = str(effect.get("exiled_ref") or "")
        mana_value = effect.get("mana_value")

        if not exiled_ref:
            record = latest_spark_exile_record(
                host_or_query, controller, source_ref, target_ref
            )
            if record is None or record.get("fizzled") or record.get("library_empty"):
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_exiled_card"),
                    continuation_effect=FrozenMap({}),
                )
            exiled_ref = str(record.get("exiled_ref") or "")
            mana_value = int(record.get("mana_value", 0) or 0)
            if not exiled_ref:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_exiled_card"),
                    continuation_effect=FrozenMap({}),
                )
        else:
            mana_value = int(mana_value or 0)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        cont["target_ref"] = target_ref
        cont["exiled_ref"] = exiled_ref
        cont["mana_value"] = max(0, int(mana_value))

        request = SemanticChoiceRequest(
            prompt=(
                f"{SPARK_NAME}: Choose whether to deal {cont['mana_value']} damage "
                f"to {target_ref} or play {exiled_ref} until end of turn."
            ),
            choice=ScalarChoice(
                field_name="decision",
                legal_values=(SPARK_MODE_DEAL_DAMAGE, SPARK_MODE_PLAY_UNTIL_EOT),
            ),
            public_context=FrozenMap(
                {
                    "card_name": SPARK_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "exiled_ref": exiled_ref,
                    "mana_value": cont["mana_value"],
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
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
        target_ref = str(effect.get("target_ref") or "")
        exiled_ref = str(effect.get("exiled_ref") or "")
        mana_value = max(0, int(effect.get("mana_value", 0) or 0))
        decision = _extract_single_value(response, "decision")
        if decision not in request.choice.legal_values:
            raise SemanticChoiceError(
                f"Illegal decision for {SPARK_NAME}: {decision!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                SparkOfCreativityResolveIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    exiled_ref=exiled_ref,
                    mana_value=mana_value,
                    mode=decision,
                    turn_sequence=_current_turn_sequence(host_or_query),
                ),
            ),
        )


@dataclass(frozen=True)
class TragicLessonDrawChoiceHandler:
    handler_id: str = TRAGIC_DRAW_HANDLER_ID
    operation: str = TRAGIC_DRAW_OP
    capability: str = TRAGIC_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 121.1", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (TRAGIC_CAPABILITY,)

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
            auto_continue=AutoContinue(reason="draw_two_cards"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                TragicLessonDrawIntent(
                    controller=controller,
                    source_ref=source_ref,
                    count=2,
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
        raise SemanticChoiceError(f"{TRAGIC_DRAW_OP} auto-continues and takes no response")


@dataclass(frozen=True)
class TragicLessonChooseHandler:
    handler_id: str = TRAGIC_CHOOSE_HANDLER_ID
    operation: str = TRAGIC_CHOOSE_OP
    capability: str = TRAGIC_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.3", "CR 608.2", "CR 701.8")
    capability_dependencies: tuple[str, ...] = (TRAGIC_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        lands = legal_controlled_lands(host_or_query, controller)
        hand = legal_hand_cards(host_or_query, controller)
        if not lands:
            if not hand:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_land_and_empty_hand"),
                    continuation_effect=FrozenMap({}),
                )
            request = SemanticChoiceRequest(
                prompt=f"{TRAGIC_NAME}: Choose a card in hand to discard.",
                choice=ObjectChoice(
                    field_name="card_ref",
                    zones=("hand",),
                    legal_refs=hand,
                    minimum=1,
                    maximum=min(1, len(hand)),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": TRAGIC_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "source_ref": source_ref,
                        "forced_discard": True,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(dict(effect)),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{TRAGIC_NAME}: Return a land you control to its owner's hand, "
                "or discard a card."
            ),
            choice=ScalarChoice(
                field_name="action",
                legal_values=(TRAGIC_ACTION_RETURN_LAND, TRAGIC_ACTION_DISCARD),
            ),
            public_context=FrozenMap(
                {
                    "card_name": TRAGIC_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "controlled_land_count": len(lands),
                    "hand_count": len(hand),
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
        if isinstance(request.choice, ObjectChoice):
            card_ref = _extract_single_value(response, "card_ref")
            if card_ref not in request.choice.legal_refs:
                raise SemanticChoiceError(
                    f"Illegal discard card for {TRAGIC_NAME}: {card_ref!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    TragicLessonDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        card_ref=card_ref,
                    ),
                ),
            )
        action = _extract_single_value(response, "action")
        if action not in request.choice.legal_values:
            raise SemanticChoiceError(
                f"Illegal action for {TRAGIC_NAME}: {action!r}"
            )
        follow_op = (
            TRAGIC_RETURN_LAND_OP
            if action == TRAGIC_ACTION_RETURN_LAND
            else TRAGIC_DISCARD_OP
        )
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap(
                    {
                        "op": follow_op,
                        "p2_b6_53_version": 1,
                        "controller": controller,
                        "source_ref": source_ref,
                    }
                ),
            ),
        )


@dataclass(frozen=True)
class TragicLessonReturnLandChoiceHandler:
    handler_id: str = TRAGIC_RETURN_LAND_HANDLER_ID
    operation: str = TRAGIC_RETURN_LAND_OP
    capability: str = TRAGIC_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.3", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (TRAGIC_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        lands = legal_controlled_lands(host_or_query, controller)
        if not lands:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_controlled_lands"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{TRAGIC_NAME}: Choose a land you control to return to its owner's hand.",
            choice=ObjectChoice(
                field_name="land_ref",
                zones=("battlefield",),
                legal_refs=lands,
                minimum=1,
                maximum=min(1, len(lands)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": TRAGIC_NAME,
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
        land_ref = _extract_single_value(response, "land_ref")
        if land_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal land to return for {TRAGIC_NAME}: {land_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                TragicLessonReturnLandIntent(
                    controller=controller,
                    source_ref=source_ref,
                    land_ref=land_ref,
                ),
            ),
        )


@dataclass(frozen=True)
class TragicLessonDiscardChoiceHandler:
    handler_id: str = TRAGIC_DISCARD_HANDLER_ID
    operation: str = TRAGIC_DISCARD_OP
    capability: str = TRAGIC_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2", "CR 701.8")
    capability_dependencies: tuple[str, ...] = (TRAGIC_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        hand = legal_hand_cards(host_or_query, controller)
        if not hand:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="empty_hand"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{TRAGIC_NAME}: Choose a card in hand to discard.",
            choice=ObjectChoice(
                field_name="card_ref",
                zones=("hand",),
                legal_refs=hand,
                minimum=1,
                maximum=min(1, len(hand)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": TRAGIC_NAME,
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
        card_ref = _extract_single_value(response, "card_ref")
        if card_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal discard card for {TRAGIC_NAME}: {card_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                TragicLessonDiscardIntent(
                    controller=controller,
                    source_ref=source_ref,
                    card_ref=card_ref,
                ),
            ),
        )


P2_B6_53_CHOICE_HANDLERS = (
    SparkOfCreativityChoiceHandler(),
    SparkOfCreativityDecisionChoiceHandler(),
    TragicLessonDrawChoiceHandler(),
    TragicLessonChooseHandler(),
    TragicLessonReturnLandChoiceHandler(),
    TragicLessonDiscardChoiceHandler(),
)


# === p2_b7_20_choices ===
def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if (
        isinstance(response, (list, tuple))
        and len(response) == 1
        and isinstance(response[0], str)
    ):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{field_name}', got {response!r}"
    )


@dataclass(frozen=True)
class SerpentOfYawningDepthsChoiceHandler:
    handler_id: str = SERPENT_HANDLER_ID
    operation: str = SERPENT_OP
    capability: str = SERPENT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 509.1b",
        "CR 604.1",
        "CR 611.3a",
    )
    capability_dependencies: tuple[str, ...] = (SERPENT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        intent = SerpentOfYawningDepthsStaticIntent(
            controller=controller,
            source_ref=source_ref,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason="serpent_of_yawning_depths_static_blocking_restriction"
            ),
            continuation_effect=FrozenMap({}),
            preparation_intents=(intent,),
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
            f"{SERPENT_NAME} has no interactive choice to complete"
        )


@dataclass(frozen=True)
class AgonizingRemorseChoiceHandler:
    handler_id: str = AGONIZING_REMORSE_HANDLER_ID
    operation: str = AGONIZING_REMORSE_OP
    capability: str = AGONIZING_REMORSE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 119.3",
        "CR 406.1",
        "CR 701.10",
        "CR 701.16",
        "CR 701.20",
    )
    capability_dependencies: tuple[str, ...] = (AGONIZING_REMORSE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_opponent = str(effect.get("target_opponent") or "")
        if not target_opponent:
            raise SemanticChoiceError(
                f"{AGONIZING_REMORSE_NAME} requires a target_opponent"
            )

        revealed_hand_refs, hand_nonland_refs, graveyard_refs, legal_refs = (
            agonizing_remorse_candidates(host_or_query, target_opponent)
        )

        if not legal_refs:
            intent = AgonizingRemorseIntent(
                controller=controller,
                source_ref=source_ref,
                target_opponent=target_opponent,
                chosen_ref=None,
                chosen_zone=None,
                revealed_hand_refs=revealed_hand_refs,
                life_loss=AGONIZING_REMORSE_LIFE_LOSS,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="agonizing_remorse_no_legal_card"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["target_opponent"] = target_opponent
        continuation["_revealed_hand_refs"] = revealed_hand_refs
        continuation["_hand_nonland_refs"] = hand_nonland_refs
        continuation["_graveyard_refs"] = graveyard_refs

        # The opponent reveals their hand publicly (CR 701.16).
        request = SemanticChoiceRequest(
            prompt=(
                f"{AGONIZING_REMORSE_NAME}: {target_opponent} reveals their hand. "
                "Choose a nonland card from their hand or a card from their graveyard "
                "to exile. You lose 1 life."
            ),
            choice=ObjectChoice(
                field_name="chosen_ref",
                zones=("hand", "graveyard"),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": AGONIZING_REMORSE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_opponent": target_opponent,
                    "revealed_hand_refs": revealed_hand_refs,
                    "hand_nonland_refs": hand_nonland_refs,
                    "graveyard_refs": graveyard_refs,
                    "life_loss": AGONIZING_REMORSE_LIFE_LOSS,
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
        target_opponent = str(effect.get("target_opponent") or "")
        chosen_ref = _extract_single_ref(response, "chosen_ref")
        if chosen_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal card choice for {AGONIZING_REMORSE_NAME}: {chosen_ref!r}"
            )
        hand_nonland_refs = set(effect.get("_hand_nonland_refs") or ())
        graveyard_refs = set(effect.get("_graveyard_refs") or ())
        if chosen_ref in hand_nonland_refs:
            chosen_zone = "hand"
        elif chosen_ref in graveyard_refs:
            chosen_zone = "graveyard"
        else:
            chosen_zone = None
        revealed_hand_refs = tuple(effect.get("_revealed_hand_refs") or ())
        return SemanticChoiceCompletion(
            intents=(
                AgonizingRemorseIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_opponent=target_opponent,
                    chosen_ref=chosen_ref,
                    chosen_zone=chosen_zone,
                    revealed_hand_refs=revealed_hand_refs,
                    life_loss=AGONIZING_REMORSE_LIFE_LOSS,
                ),
            ),
        )


P2_B7_20_CHOICE_HANDLERS = (
    SerpentOfYawningDepthsChoiceHandler(),
    AgonizingRemorseChoiceHandler(),
)
