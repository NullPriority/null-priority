"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-111``
(``p2-b3-51``).

1. ``ViviensStampedeGrantChoiceHandler`` — Auto-continues to emit
   ``ViviensStampedeGrantIntent``, locking in the creatures currently
   controlled by the actor and granting them vigilance, trample, and melee
   until end of turn, while registering the delayed next-main-phase draw
   trigger.
2. ``ViviensStampedeDelayedDrawChoiceHandler`` — Auto-continues to emit
   ``ViviensStampedeDelayedDrawIntent``, drawing one card for each distinct
   player who was dealt combat damage this turn.
3. ``ZndrspltsJudgmentChoiceHandler`` — Prompts the spell's controller via
   ``ScalarChoice`` to choose ``"friend"`` or ``"foe"`` for each player in
   APNAP order; then for each friend (in APNAP order) who controls a creature,
   prompts via ``ObjectChoice`` to choose a creature to copy; then for each foe
   (in APNAP order) who controls a creature, prompts via ``ObjectChoice`` to
   choose a creature to return to its owner's hand; finally emits
   ``ZndrspltsJudgmentIntent`` (friends execute before foes per Scryfall
   2018-06-08 ruling).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_51_runtime import (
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
