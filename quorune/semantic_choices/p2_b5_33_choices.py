"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-213``
(``p2-b5-33``).

1. ``StunningShotChoiceHandler`` — Selects up to one target creature you
   control to receive two +1/+1 counters, then prepends the opponent-creature
   follow-up.
2. ``StunningShotTapStunChoiceHandler`` — Selects up to one target creature an
   opponent controls to tap and put a stun counter on.
3. ``TeamTacticsKeywordChoiceHandler`` — Registration handler for the
   ``Teamwork 1`` keyword node (actual declaration/payment reuses
   ``TeamworkDeclaration``).
4. ``TeamTacticsChoiceHandler`` — Selects target creature to gain double strike
   until end of turn (and trample until end of turn if cast using teamwork).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_33_runtime import (
    STUNNING_SHOT_CAPABILITY,
    STUNNING_SHOT_HANDLER_ID,
    STUNNING_SHOT_NAME,
    STUNNING_SHOT_OP,
    STUNNING_SHOT_TAP_STUN_HANDLER_ID,
    STUNNING_SHOT_TAP_STUN_OP,
    TEAM_TACTICS_CAPABILITY,
    TEAM_TACTICS_HANDLER_ID,
    TEAM_TACTICS_KEYWORD_CAPABILITY,
    TEAM_TACTICS_KEYWORD_HANDLER_ID,
    TEAM_TACTICS_KEYWORD_OP,
    TEAM_TACTICS_NAME,
    TEAM_TACTICS_OP,
    TEAM_TACTICS_THRESHOLD,
    StunningShotCountersIntent,
    StunningShotTapStunIntent,
    TeamTacticsIntent,
    _card_by_object_id_or_ref,
    _card_controller,
    _current_turn_sequence,
    _is_legal_battlefield_creature,
    legal_controlled_creatures,
    legal_creatures_on_battlefield,
    legal_opponent_creatures,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_optional_ref(response: Any, *field_names: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response if response else None
    if isinstance(response, (list, tuple)):
        if len(response) > 1:
            raise SemanticChoiceError(
                f"Expected at most 1 target ref, got {len(response)}"
            )
        return str(response[0]) if response and response[0] else None
    if isinstance(response, Mapping):
        for key in field_names:
            if key in response:
                return _extract_optional_ref(response[key], *field_names)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_str_tuple(raw: Any) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if isinstance(raw, (list, tuple)):
        return tuple(str(x) for x in raw if x is not None and str(x))
    return ()


def _stunning_shot_tap_stun_followup(
    *,
    actor: str,
    source_ref: str,
    effect: Mapping[str, Any],
) -> dict[str, Any]:
    followup: dict[str, Any] = {
        "op": STUNNING_SHOT_TAP_STUN_OP,
        "p2_b5_33_version": 1,
        "_actor": actor,
        "_source_ref": source_ref,
    }
    if "opponent_target_ref" in effect:
        followup["opponent_target_ref"] = effect.get("opponent_target_ref")
    elif "opponent_target_refs" in effect:
        followup["opponent_target_refs"] = list(_extract_str_tuple(effect.get("opponent_target_refs")))
    return followup


# ---------------------------------------------------------------------------
# 1. Stunning Shot — up to one creature you control (+2/+2 counters)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class StunningShotChoiceHandler:
    operation: str = STUNNING_SHOT_OP
    handler_id: str = STUNNING_SHOT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.plus_counters_and_tap_stun"
    rule_references: tuple[str, ...] = ("115.1", "122.1a", "122.1d", "608.2b", "701.21")
    capability_dependencies: tuple[str, ...] = (STUNNING_SHOT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_33_version",
        "_actor",
        "_source_ref",
        "ally_target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("cards.counters",)
    replay_fixture: str = "stunning_shot_ally_counters"

    def _validate_ally_target(self, context: Any, actor: str, ref: str | None) -> None:
        if not ref:
            return
        card = _card_by_object_id_or_ref(context, ref)
        if not _is_legal_battlefield_creature(context, card) or _card_controller(card) != actor:
            raise SemanticChoiceError(
                f"Illegal ally target for {STUNNING_SHOT_NAME}: {ref}"
            )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_33_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_33_version for {STUNNING_SHOT_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        followup = _stunning_shot_tap_stun_followup(
            actor=actor,
            source_ref=source_ref,
            effect=effect,
        )

        if "ally_target_ref" in effect or "ally_target_refs" in effect:
            raw = (
                effect.get("ally_target_ref")
                if "ally_target_ref" in effect
                else effect.get("ally_target_refs")
            )
            ally_ref = _extract_optional_ref(raw, "ally_target_ref", "ally_target_refs")
            self._validate_ally_target(context, actor, ally_ref)
            intent = StunningShotCountersIntent(
                actor=actor,
                source_ref=source_ref,
                ally_target_ref=ally_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": STUNNING_SHOT_OP,
                        "p2_b5_33_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "ally_target_ref": ally_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_ally_target",
                    prepend_effects=(followup,),
                ),
            )

        legal = legal_controlled_creatures(context, actor)
        if not legal:
            intent = StunningShotCountersIntent(
                actor=actor,
                source_ref=source_ref,
                ally_target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": STUNNING_SHOT_OP,
                        "p2_b5_33_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "ally_target_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_ally_targets",
                    prepend_effects=(followup,),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose up to one target creature you control to put two +1/+1 counters on "
                f"({STUNNING_SHOT_NAME})."
            ),
            choice=ObjectChoice(
                field_name="ally_target_refs",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=0,
                maximum=1,
                optional=True,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": STUNNING_SHOT_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": STUNNING_SHOT_OP,
                    "p2_b5_33_version": 1,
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
        if effect.get("p2_b5_33_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_33_version for {STUNNING_SHOT_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        ally_ref = _extract_optional_ref(
            response,
            "ally_target_ref",
            "ally_target_refs",
            "target_ref",
            "target_refs",
            "selected_refs",
        )
        self._validate_ally_target(context, actor, ally_ref)
        followup = _stunning_shot_tap_stun_followup(
            actor=actor,
            source_ref=source_ref,
            effect=effect,
        )
        intent = StunningShotCountersIntent(
            actor=actor,
            source_ref=source_ref,
            ally_target_ref=ally_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=(followup,))


# ---------------------------------------------------------------------------
# 2. Stunning Shot — up to one opponent creature (tap + stun counter)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class StunningShotTapStunChoiceHandler:
    operation: str = STUNNING_SHOT_TAP_STUN_OP
    handler_id: str = STUNNING_SHOT_TAP_STUN_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.tap_and_stun_counter"
    rule_references: tuple[str, ...] = ("115.1", "122.1d", "608.2b", "701.21")
    capability_dependencies: tuple[str, ...] = (STUNNING_SHOT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_33_version",
        "_actor",
        "_source_ref",
        "opponent_target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("cards.tapped", "cards.counters")
    replay_fixture: str = "stunning_shot_opponent_tap_stun"

    def _validate_opponent_target(self, context: Any, actor: str, ref: str | None) -> None:
        if not ref:
            return
        card = _card_by_object_id_or_ref(context, ref)
        if (
            not _is_legal_battlefield_creature(context, card)
            or not _card_controller(card)
            or _card_controller(card) == actor
        ):
            raise SemanticChoiceError(
                f"Illegal opponent target for {STUNNING_SHOT_NAME}: {ref}"
            )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_33_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_33_version for {STUNNING_SHOT_NAME} (tap/stun)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        if "opponent_target_ref" in effect or "opponent_target_refs" in effect:
            raw = (
                effect.get("opponent_target_ref")
                if "opponent_target_ref" in effect
                else effect.get("opponent_target_refs")
            )
            opp_ref = _extract_optional_ref(raw, "opponent_target_ref", "opponent_target_refs")
            self._validate_opponent_target(context, actor, opp_ref)
            intent = StunningShotTapStunIntent(
                actor=actor,
                source_ref=source_ref,
                opponent_target_ref=opp_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": STUNNING_SHOT_TAP_STUN_OP,
                        "p2_b5_33_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "opponent_target_ref": opp_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_opponent_target",
                    prepend_effects=(),
                ),
            )

        legal = legal_opponent_creatures(context, actor)
        if not legal:
            intent = StunningShotTapStunIntent(
                actor=actor,
                source_ref=source_ref,
                opponent_target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": STUNNING_SHOT_TAP_STUN_OP,
                        "p2_b5_33_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "opponent_target_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_opponent_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose up to one target creature an opponent controls to tap and put a stun counter on "
                f"({STUNNING_SHOT_NAME})."
            ),
            choice=ObjectChoice(
                field_name="opponent_target_refs",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=0,
                maximum=1,
                optional=True,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": STUNNING_SHOT_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": STUNNING_SHOT_TAP_STUN_OP,
                    "p2_b5_33_version": 1,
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
        if effect.get("p2_b5_33_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_33_version for {STUNNING_SHOT_NAME} (tap/stun)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        opp_ref = _extract_optional_ref(
            response,
            "opponent_target_ref",
            "opponent_target_refs",
            "target_ref",
            "target_refs",
            "selected_refs",
        )
        self._validate_opponent_target(context, actor, opp_ref)
        intent = StunningShotTapStunIntent(
            actor=actor,
            source_ref=source_ref,
            opponent_target_ref=opp_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Team Tactics — Teamwork 1 keyword registration
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TeamTacticsKeywordChoiceHandler:
    operation: str = TEAM_TACTICS_KEYWORD_OP
    handler_id: str = TEAM_TACTICS_KEYWORD_HANDLER_ID
    schema_version: int = 1
    family: str = "keyword.teamwork.additional_tap_cost"
    rule_references: tuple[str, ...] = ("702.194",)
    capability_dependencies: tuple[str, ...] = (TEAM_TACTICS_KEYWORD_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_33_version",
        "_actor",
        "_source_ref",
        "threshold",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "threshold",
    )
    mutation_path: tuple[str, ...] = ()
    replay_fixture: str = "team_tactics_teamwork_keyword"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_33_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_33_version for {TEAM_TACTICS_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        threshold = int(effect.get("threshold", TEAM_TACTICS_THRESHOLD))
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": TEAM_TACTICS_KEYWORD_OP,
                    "p2_b5_33_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "threshold": threshold,
                }
            ),
            auto_continue=AutoContinue(
                reason="teamwork_keyword_registered",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion(intents=(), prepend_effects=())


# ---------------------------------------------------------------------------
# 4. Team Tactics — target creature gains double strike (+ trample if teamwork)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TeamTacticsChoiceHandler:
    operation: str = TEAM_TACTICS_OP
    handler_id: str = TEAM_TACTICS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.target_double_strike_teamwork_trample"
    rule_references: tuple[str, ...] = ("608.2b", "613.1f", "702.4", "702.19", "702.194")
    capability_dependencies: tuple[str, ...] = (TEAM_TACTICS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_33_version",
        "_actor",
        "_source_ref",
        "target_ref",
        "used_teamwork",
        "threshold",
        "teamwork_refs",
        "teamwork_already_paid",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
        "used_teamwork",
    )
    mutation_path: tuple[str, ...] = ("players.stats", "state.annotations")
    replay_fixture: str = "team_tactics_grant_keywords"

    def _build_intent(
        self,
        effect: Mapping[str, Any],
        context: Any,
        target_ref: str,
    ) -> TeamTacticsIntent:
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        threshold = int(effect.get("threshold", TEAM_TACTICS_THRESHOLD))
        used_tw = bool(effect.get("used_teamwork", False))
        tw_refs = _extract_str_tuple(effect.get("teamwork_refs"))
        already_paid = bool(effect.get("teamwork_already_paid", False))
        return TeamTacticsIntent(
            controller=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            used_teamwork=used_tw,
            teamwork_threshold=threshold,
            teamwork_refs=tw_refs,
            teamwork_already_paid=already_paid,
            turn_sequence=_current_turn_sequence(context),
        )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_33_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_33_version for {TEAM_TACTICS_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        threshold = int(effect.get("threshold", TEAM_TACTICS_THRESHOLD))
        used_tw = bool(effect.get("used_teamwork", False))
        tw_refs = _extract_str_tuple(effect.get("teamwork_refs"))
        already_paid = bool(effect.get("teamwork_already_paid", False))

        if "target_ref" in effect and effect.get("target_ref"):
            target_ref = str(effect.get("target_ref"))
            card = _card_by_object_id_or_ref(context, target_ref)
            if not _is_legal_battlefield_creature(context, card):
                raise SemanticChoiceError(
                    f"Illegal target for {TEAM_TACTICS_NAME}: {target_ref}"
                )
            intent = self._build_intent(effect, context, target_ref)
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": TEAM_TACTICS_OP,
                        "p2_b5_33_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                        "used_teamwork": used_tw,
                        "threshold": threshold,
                        "teamwork_refs": tw_refs,
                        "teamwork_already_paid": already_paid,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=(),
                ),
            )

        legal = legal_creatures_on_battlefield(context)
        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": TEAM_TACTICS_OP,
                        "p2_b5_33_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "used_teamwork": used_tw,
                        "threshold": threshold,
                        "teamwork_refs": tw_refs,
                        "teamwork_already_paid": already_paid,
                    }
                ),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose a target creature ({TEAM_TACTICS_NAME}).",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                optional=False,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": TEAM_TACTICS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                    "used_teamwork": used_tw,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": TEAM_TACTICS_OP,
                    "p2_b5_33_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "used_teamwork": used_tw,
                    "threshold": threshold,
                    "teamwork_refs": tw_refs,
                    "teamwork_already_paid": already_paid,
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
        if effect.get("p2_b5_33_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_33_version for {TEAM_TACTICS_NAME}")
        target_ref = _extract_optional_ref(
            response, "target_ref", "target_refs", "selected_refs"
        )
        if not target_ref:
            raise SemanticChoiceError(f"{TEAM_TACTICS_NAME} requires a target creature")
        card = _card_by_object_id_or_ref(context, target_ref)
        if not _is_legal_battlefield_creature(context, card):
            raise SemanticChoiceError(
                f"Illegal target for {TEAM_TACTICS_NAME}: {target_ref}"
            )
        intent = self._build_intent(effect, context, target_ref)
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_33_CHOICE_HANDLERS = (
    StunningShotChoiceHandler(),
    StunningShotTapStunChoiceHandler(),
    TeamTacticsKeywordChoiceHandler(),
    TeamTacticsChoiceHandler(),
)
