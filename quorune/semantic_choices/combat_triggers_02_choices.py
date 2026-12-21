"""Consolidated P2 Stage B choices module: combat_triggers_02_choices.

Bundles: p2_b3_47_choices, p2_b4_37_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.combat_triggers_04_runtime import (
    JAILBREAK_CAPABILITY,
    JAILBREAK_HANDLER_ID,
    JAILBREAK_NAME,
    JAILBREAK_OP,
    JAILBREAK_REFLEXIVE_HANDLER_ID,
    JAILBREAK_REFLEXIVE_OP,
    KAMIZ_ATTACK_HANDLER_ID,
    KAMIZ_ATTACK_OP,
    KAMIZ_CAPABILITY,
    KAMIZ_CONNIVE_DISCARD_HANDLER_ID,
    KAMIZ_CONNIVE_DISCARD_OP,
    KAMIZ_DOUBLE_STRIKE_HANDLER_ID,
    KAMIZ_DOUBLE_STRIKE_OP,
    KAMIZ_NAME,
    JailbreakOpponentReturnIntent,
    JailbreakReflexiveReturnIntent,
    KamizConniveDiscardIntent,
    KamizDoubleStrikeIntent,
    KamizUnblockableAndDrawIntent,
    _card_by_ref,
    _card_mana_value,
    _is_on_battlefield,
    legal_attacking_creature_refs,
    legal_controller_graveyard_permanent_refs,
    legal_hand_card_refs,
    legal_lesser_power_attacking_creature_refs,
    legal_opponent_graveyard_permanent_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.combat_triggers_07_runtime import (
    ARAHBO_ATTACK_CAPABILITY,
    ARAHBO_ATTACK_HANDLER_ID,
    ARAHBO_ATTACK_OP,
    ARAHBO_EMINENCE_CAPABILITY,
    ARAHBO_EMINENCE_HANDLER_ID,
    ARAHBO_EMINENCE_OP,
    ARAHBO_NAME,
    PREDICT_CAPABILITY,
    PREDICT_HANDLER_ID,
    PREDICT_NAME,
    PREDICT_OP,
    ArahboAttackIntent,
    ArahboEminenceIntent,
    PredictIntent,
    _current_turn_sequence,
    _player_in_game,
    arahbo_eminence_condition_met,
    can_pay_1gw,
    legal_cats_for_arahbo_eminence,
    legal_players_for_predict,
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


# === p2_b3_47_choices ===
def _extract_selected_refs(response: Mapping[str, Any], field_name: str) -> tuple[str, ...]:
    raw = response.get(field_name)
    if raw is None:
        return ()
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if isinstance(raw, (list, tuple)):
        return tuple(str(v) for v in raw if isinstance(v, str) and v)
    raise SemanticChoiceError(f"Invalid selection payload for {field_name!r}: {raw!r}")


# ---------------------------------------------------------------------------
# 1. Jailbreak — opponent graveyard target selection
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class JailbreakChoiceHandler:
    operation: str = JAILBREAK_OP
    handler_id: str = JAILBREAK_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.opponent_reanimate_reflexive_return"
    rule_references: tuple[str, ...] = ("110.4a", "603.12")
    capability_dependencies: tuple[str, ...] = (JAILBREAK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_47_version",
        "_actor",
        "_source_ref",
        "_legal_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "legal_refs")
    mutation_path: tuple[str, ...] = ("zones", "battlefield")
    replay_fixture: str = "jailbreak-opponent-return"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_107",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_47_version") != 1:
            raise SemanticChoiceError("Jailbreak effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Jailbreak requires a valid actor")
        source_ref = effect.get("_source_ref") or ""
        query = getattr(context, "query", None) or context
        legal_refs = legal_opponent_graveyard_permanent_refs(query, actor)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{JAILBREAK_NAME}: no legal permanent cards in opponents' graveyards.",
                    choice=AutoContinue(reason="no_legal_opponent_graveyard_permanent"),
                    public_context=FrozenMap(
                        {
                            "card_name": JAILBREAK_NAME,
                            "source_ref": source_ref,
                            "legal_refs": (),
                        }
                    ),
                ),
                continuation_effect=FrozenMap(
                    {
                        **dict(effect),
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_legal_refs": (),
                    }
                ),
            )
        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_legal_refs": legal_refs,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{JAILBREAK_NAME}: Choose target permanent card in an opponent's "
                    "graveyard to return to the battlefield under their control."
                ),
                choice=ObjectChoice(
                    field_name="target_ref",
                    legal_refs=legal_refs,
                    zones=("graveyard",),
                    visibility="public",
                    minimum=1,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": JAILBREAK_NAME,
                        "source_ref": source_ref,
                        "legal_refs": legal_refs,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        actor = effect.get("_actor")
        source_ref = effect.get("_source_ref") or ""
        legal_refs = tuple(effect.get("_legal_refs") or ())
        if effect.get("p2_b3_47_version") != 1 or type(actor) is not str or not actor:
            raise SemanticChoiceError("Jailbreak continuation is invalid")
        if not legal_refs:
            return SemanticChoiceCompletion(intents=(), prepend_effects=())

        selected = _extract_selected_refs(response, "target_ref")
        if len(selected) != 1 or selected[0] not in legal_refs:
            raise SemanticChoiceError(
                f"Invalid Jailbreak target {selected!r}; must choose one of {legal_refs}"
            )
        target_ref = selected[0]
        return SemanticChoiceCompletion(
            intents=(
                JailbreakOpponentReturnIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    reason=JAILBREAK_NAME,
                ),
            ),
            prepend_effects=(
                FrozenMap(
                    {
                        "op": JAILBREAK_REFLEXIVE_OP,
                        "p2_b3_47_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_entered_ref": target_ref,
                    }
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 2. Jailbreak — reflexive controller graveyard return ("up to one")
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class JailbreakReflexiveChoiceHandler:
    operation: str = JAILBREAK_REFLEXIVE_OP
    handler_id: str = JAILBREAK_REFLEXIVE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.jailbreak_reflexive_return"
    rule_references: tuple[str, ...] = ("110.4a", "603.12")
    capability_dependencies: tuple[str, ...] = (JAILBREAK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_47_version",
        "_actor",
        "_source_ref",
        "_entered_ref",
        "_max_mana_value",
        "_legal_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "entered_ref",
        "max_mana_value",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("zones", "battlefield")
    replay_fixture: str = "jailbreak-reflexive-return"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_107",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_47_version") != 1:
            raise SemanticChoiceError("Jailbreak reflexive effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        entered_ref = effect.get("_entered_ref")
        source_ref = effect.get("_source_ref") or ""
        if type(actor) is not str or not actor or type(entered_ref) is not str or not entered_ref:
            raise SemanticChoiceError("Jailbreak reflexive requires valid actor and entered_ref")
        query = getattr(context, "query", None) or context
        state = getattr(query, "state", None)
        entered_card = _card_by_ref(query, entered_ref)
        if entered_card is None or state is None or not _is_on_battlefield(state, entered_card):
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{JAILBREAK_NAME}: opponent permanent did not enter; reflexive trigger skipped.",
                    choice=AutoContinue(reason="entered_permanent_missing"),
                    public_context=FrozenMap(
                        {
                            "card_name": JAILBREAK_NAME,
                            "source_ref": source_ref,
                            "entered_ref": entered_ref,
                            "max_mana_value": 0,
                            "legal_refs": (),
                        }
                    ),
                ),
                continuation_effect=FrozenMap(
                    {
                        **dict(effect),
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_entered_ref": entered_ref,
                        "_max_mana_value": 0,
                        "_legal_refs": (),
                    }
                ),
            )

        max_mv = effect.get("_max_mana_value")
        if not isinstance(max_mv, int) or isinstance(max_mv, bool):
            max_mv = _card_mana_value(query, entered_card)
        legal_refs = legal_controller_graveyard_permanent_refs(query, actor, max_mv)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{JAILBREAK_NAME}: no permanent cards in your graveyard "
                        f"with mana value {max_mv} or less."
                    ),
                    choice=AutoContinue(reason="no_legal_controller_graveyard_permanent"),
                    public_context=FrozenMap(
                        {
                            "card_name": JAILBREAK_NAME,
                            "source_ref": source_ref,
                            "entered_ref": entered_ref,
                            "max_mana_value": max_mv,
                            "legal_refs": (),
                        }
                    ),
                ),
                continuation_effect=FrozenMap(
                    {
                        **dict(effect),
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_entered_ref": entered_ref,
                        "_max_mana_value": max_mv,
                        "_legal_refs": (),
                    }
                ),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_entered_ref": entered_ref,
                "_max_mana_value": max_mv,
                "_legal_refs": legal_refs,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{JAILBREAK_NAME}: Return up to one permanent card with mana value "
                    f"{max_mv} or less from your graveyard to the battlefield."
                ),
                choice=ObjectChoice(
                    field_name="target_ref",
                    legal_refs=legal_refs,
                    zones=("graveyard",),
                    visibility="public",
                    minimum=0,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": JAILBREAK_NAME,
                        "source_ref": source_ref,
                        "entered_ref": entered_ref,
                        "max_mana_value": max_mv,
                        "legal_refs": legal_refs,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        actor = effect.get("_actor")
        source_ref = effect.get("_source_ref") or ""
        entered_ref = effect.get("_entered_ref")
        max_mv = effect.get("_max_mana_value")
        legal_refs = tuple(effect.get("_legal_refs") or ())
        if (
            effect.get("p2_b3_47_version") != 1
            or type(actor) is not str
            or not actor
            or type(entered_ref) is not str
            or not entered_ref
            or not isinstance(max_mv, int)
        ):
            raise SemanticChoiceError("Jailbreak reflexive continuation is invalid")
        if not legal_refs:
            return SemanticChoiceCompletion(intents=(), prepend_effects=())

        selected = _extract_selected_refs(response, "target_ref")
        if not selected:
            return SemanticChoiceCompletion(intents=(), prepend_effects=())
        if len(selected) != 1 or selected[0] not in legal_refs:
            raise SemanticChoiceError(
                f"Invalid Jailbreak reflexive target {selected!r}; must choose up to one of {legal_refs}"
            )
        return SemanticChoiceCompletion(
            intents=(
                JailbreakReflexiveReturnIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_ref=selected[0],
                    entered_ref=entered_ref,
                    max_mana_value=max_mv,
                    reason=JAILBREAK_NAME,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Kamiz, Obscura Oculus — attack trigger: target attacking creature
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class KamizAttackChoiceHandler:
    operation: str = KAMIZ_ATTACK_OP
    handler_id: str = KAMIZ_ATTACK_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack_unblockable_connive_double_strike"
    rule_references: tuple[str, ...] = ("508.3d", "701.50", "702.4")
    capability_dependencies: tuple[str, ...] = (KAMIZ_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_47_version",
        "_actor",
        "_source_ref",
        "_attacking_refs",
        "_legal_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "legal_refs")
    mutation_path: tuple[str, ...] = ("annotations", "zones")
    replay_fixture: str = "kamiz-attack-trigger"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_107",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_47_version") != 1:
            raise SemanticChoiceError("Kamiz attack trigger effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Kamiz attack trigger requires a valid actor")
        source_ref = effect.get("_source_ref") or ""
        explicit_attackers = effect.get("_attacking_refs")
        if "_announced_attacker" in effect:
            from ..connive import FixedConniveSpec, connive_effect

            ref = effect["_announced_attacker"]
            if actor != context.stack_controller or effect["_conniving_player"] not in context.query.active_seats:
                raise SemanticChoiceError("Invalid controller for the declared attacker")
            return SemanticChoicePreparation(
                request=None, continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(
                    reason="The announced attacker cannot be blocked, then connives.",
                    prepend_effects=(
                        FrozenMap({"op": "grant_declaration_restriction_until_end_of_turn",
                                   "card": ref, "restriction": "unblockable"}),
                        FrozenMap(connive_effect(FixedConniveSpec(), card=ref, player=effect["_conniving_player"])),
                        FrozenMap({"op": KAMIZ_DOUBLE_STRIKE_OP, "p2_b3_47_version": 1,
                                   "player": actor, "_connive_target_ref": ref}),
                    ),
                ),
            )
        query = getattr(context, "query", None) or context
        legal_refs = legal_attacking_creature_refs(query, explicit_refs=explicit_attackers)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{KAMIZ_NAME}: no legal attacking creatures.",
                    choice=AutoContinue(reason="no_legal_attacking_creatures"),
                    public_context=FrozenMap(
                        {
                            "card_name": KAMIZ_NAME,
                            "source_ref": source_ref,
                            "legal_refs": (),
                        }
                    ),
                ),
                continuation_effect=FrozenMap(
                    {
                        **dict(effect),
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_legal_refs": (),
                    }
                ),
            )
        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_legal_refs": legal_refs,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{KAMIZ_NAME}: Choose target attacking creature. "
                    "It can't be blocked this turn and it connives."
                ),
                choice=ObjectChoice(
                    field_name="target_ref",
                    legal_refs=legal_refs,
                    zones=("battlefield",),
                    visibility="public",
                    minimum=1,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": KAMIZ_NAME,
                        "source_ref": source_ref,
                        "legal_refs": legal_refs,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        actor = effect.get("_actor")
        source_ref = effect.get("_source_ref") or ""
        explicit_attackers = effect.get("_attacking_refs")
        legal_refs = tuple(effect.get("_legal_refs") or ())
        if effect.get("p2_b3_47_version") != 1 or type(actor) is not str or not actor:
            raise SemanticChoiceError("Kamiz attack continuation is invalid")
        if not legal_refs:
            return SemanticChoiceCompletion(intents=(), prepend_effects=())

        selected = _extract_selected_refs(response, "target_ref")
        if len(selected) != 1 or selected[0] not in legal_refs:
            raise SemanticChoiceError(
                f"Invalid Kamiz target {selected!r}; must choose one of {legal_refs}"
            )
        target_ref = selected[0]
        follow_base: dict[str, Any] = {
            "p2_b3_47_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
            "_connive_target_ref": target_ref,
        }
        if explicit_attackers:
            follow_base["_attacking_refs"] = tuple(explicit_attackers)
        return SemanticChoiceCompletion(
            intents=(
                KamizUnblockableAndDrawIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    reason=KAMIZ_NAME,
                ),
            ),
            prepend_effects=(
                FrozenMap({**follow_base, "op": KAMIZ_CONNIVE_DISCARD_OP}),
                FrozenMap({**follow_base, "op": KAMIZ_DOUBLE_STRIKE_OP}),
            ),
        )


# ---------------------------------------------------------------------------
# 4. Kamiz, Obscura Oculus — connive discard step (private hand choice)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class KamizConniveDiscardChoiceHandler:
    operation: str = KAMIZ_CONNIVE_DISCARD_OP
    handler_id: str = KAMIZ_CONNIVE_DISCARD_HANDLER_ID
    schema_version: int = 1
    family: str = "keyword.connive_discard"
    rule_references: tuple[str, ...] = ("701.50",)
    capability_dependencies: tuple[str, ...] = (KAMIZ_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_47_version",
        "_actor",
        "_source_ref",
        "_connive_target_ref",
        "_legal_refs",
    )
    private_data: tuple[str, ...] = ("hand",)
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "connive_target_ref")
    mutation_path: tuple[str, ...] = ("zones", "counters")
    replay_fixture: str = "kamiz-connive-discard"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_107",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_47_version") != 1:
            raise SemanticChoiceError("Kamiz connive discard effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        connive_target_ref = effect.get("_connive_target_ref")
        source_ref = effect.get("_source_ref") or ""
        if (
            type(actor) is not str
            or not actor
            or type(connive_target_ref) is not str
            or not connive_target_ref
        ):
            raise SemanticChoiceError("Kamiz connive discard requires valid actor and target")
        query = getattr(context, "query", None) or context
        hand_refs = legal_hand_card_refs(query, actor)
        if not hand_refs:
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{KAMIZ_NAME}: your hand is empty; cannot discard to connive.",
                    choice=AutoContinue(reason="empty_hand_connive_discard"),
                    public_context=FrozenMap(
                        {
                            "card_name": KAMIZ_NAME,
                            "source_ref": source_ref,
                            "connive_target_ref": connive_target_ref,
                        }
                    ),
                ),
                continuation_effect=FrozenMap(
                    {
                        **dict(effect),
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_connive_target_ref": connive_target_ref,
                        "_legal_refs": (),
                    }
                ),
            )
        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_connive_target_ref": connive_target_ref,
                "_legal_refs": hand_refs,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{KAMIZ_NAME}: Discard a card to finish conniving. "
                    "If it's a nonland card, put a +1/+1 counter on the attacking creature."
                ),
                choice=ObjectChoice(
                    field_name="discard_ref",
                    legal_refs=hand_refs,
                    zones=("hand",),
                    visibility="actor_private",
                    minimum=1,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": KAMIZ_NAME,
                        "source_ref": source_ref,
                        "connive_target_ref": connive_target_ref,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        actor = effect.get("_actor")
        source_ref = effect.get("_source_ref") or ""
        connive_target_ref = effect.get("_connive_target_ref")
        legal_refs = tuple(effect.get("_legal_refs") or ())
        if (
            effect.get("p2_b3_47_version") != 1
            or type(actor) is not str
            or not actor
            or type(connive_target_ref) is not str
            or not connive_target_ref
        ):
            raise SemanticChoiceError("Kamiz connive discard continuation is invalid")
        if not legal_refs:
            return SemanticChoiceCompletion(intents=(), prepend_effects=())

        selected = _extract_selected_refs(response, "discard_ref")
        if len(selected) != 1 or selected[0] not in legal_refs:
            raise SemanticChoiceError(
                f"Invalid connive discard choice {selected!r}; must choose one card from hand"
            )
        return SemanticChoiceCompletion(
            intents=(
                KamizConniveDiscardIntent(
                    actor=actor,
                    source_ref=source_ref,
                    connive_target_ref=connive_target_ref,
                    discard_ref=selected[0],
                    reason=KAMIZ_NAME,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 5. Kamiz, Obscura Oculus — another attacking creature with lesser power
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class KamizDoubleStrikeChoiceHandler:
    operation: str = KAMIZ_DOUBLE_STRIKE_OP
    handler_id: str = KAMIZ_DOUBLE_STRIKE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.kamiz_double_strike_choice"
    rule_references: tuple[str, ...] = ("701.50", "702.4")
    capability_dependencies: tuple[str, ...] = (KAMIZ_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_47_version",
        "_actor",
        "_source_ref",
        "_connive_target_ref",
        "_attacking_refs",
        "_legal_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "connive_target_ref",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("annotations",)
    replay_fixture: str = "kamiz-double-strike"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_107",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_47_version") != 1:
            raise SemanticChoiceError("Kamiz double strike effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        connive_target_ref = effect.get("_connive_target_ref")
        source_ref = effect.get("_source_ref") or ""
        explicit_attackers = effect.get("_attacking_refs")
        if (
            type(actor) is not str
            or not actor
            or type(connive_target_ref) is not str
            or not connive_target_ref
        ):
            raise SemanticChoiceError("Kamiz double strike requires valid actor and connive target")
        query = getattr(context, "query", None) or context
        if "_lesser_attackers" in effect:
            legal_refs = tuple(effect["_lesser_attackers"])
            if not legal_refs:
                return SemanticChoicePreparation(request=None, continuation_effect=FrozenMap(effect),
                    auto_continue=AutoContinue(reason="No other attacking creature has lesser power."))
        else:
            legal_refs = legal_lesser_power_attacking_creature_refs(
                query, connive_target_ref, explicit_refs=explicit_attackers,
            )
        if not legal_refs:
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{KAMIZ_NAME}: no other attacking creature with lesser power "
                        "to gain double strike."
                    ),
                    choice=AutoContinue(reason="no_lesser_power_attacking_creature"),
                    public_context=FrozenMap(
                        {
                            "card_name": KAMIZ_NAME,
                            "source_ref": source_ref,
                            "connive_target_ref": connive_target_ref,
                            "legal_refs": (),
                        }
                    ),
                ),
                continuation_effect=FrozenMap(
                    {
                        **dict(effect),
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_connive_target_ref": connive_target_ref,
                        "_legal_refs": (),
                    }
                ),
            )
        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_connive_target_ref": connive_target_ref,
                "_legal_refs": legal_refs,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{KAMIZ_NAME}: Choose another attacking creature with lesser power. "
                    "It gains double strike until end of turn."
                ),
                choice=ObjectChoice(
                    field_name="second_target_ref",
                    legal_refs=legal_refs,
                    zones=("battlefield",),
                    visibility="public",
                    minimum=1,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": KAMIZ_NAME,
                        "source_ref": source_ref,
                        "connive_target_ref": connive_target_ref,
                        "legal_refs": legal_refs,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        actor = effect.get("_actor")
        source_ref = effect.get("_source_ref") or ""
        legal_refs = tuple(effect.get("_legal_refs") or ())
        if effect.get("p2_b3_47_version") != 1 or type(actor) is not str or not actor:
            raise SemanticChoiceError("Kamiz double strike continuation is invalid")
        if not legal_refs:
            return SemanticChoiceCompletion(intents=(), prepend_effects=())

        selected = _extract_selected_refs(response, "second_target_ref")
        if len(selected) != 1 or selected[0] not in legal_refs:
            raise SemanticChoiceError(
                f"Invalid Kamiz double strike target {selected!r}; must choose one of {legal_refs}"
            )
        if "_lesser_attackers" in effect:
            if actor != continuation.semantic_frame.controller:
                raise SemanticChoiceError("Only the resolving controller chooses the lesser attacker")
            return SemanticChoiceCompletion(prepend_effects=(FrozenMap({
                "op": "grant_keyword_until_end_of_turn", "card": selected[0], "keyword": "Double strike",
            }),))
        return SemanticChoiceCompletion(
            intents=(
                KamizDoubleStrikeIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_ref=selected[0],
                    reason=KAMIZ_NAME,
                ),
            ),
            prepend_effects=(),
        )


P2_B3_47_CHOICE_HANDLERS: tuple[Any, ...] = (
    JailbreakChoiceHandler(),
    JailbreakReflexiveChoiceHandler(),
    KamizAttackChoiceHandler(),
    KamizConniveDiscardChoiceHandler(),
    KamizDoubleStrikeChoiceHandler(),
)


# === p2_b4_37_choices ===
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
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_chosen_name(response: Any) -> str:
    if isinstance(response, str):
        name = response.strip()
        if not name:
            raise SemanticChoiceError(f"{PREDICT_NAME} requires a nonempty card name")
        return name
    if isinstance(response, Mapping):
        for key in ("chosen_name", "card_name", "name", "value"):
            if key in response and response[key] is not None:
                return _extract_chosen_name(response[key])
    raise SemanticChoiceError(f"{PREDICT_NAME} requires a nonempty card name")


def _extract_pay_bool(response: Any) -> bool:
    if isinstance(response, bool):
        return response
    if isinstance(response, str):
        low = response.strip().lower()
        if low in ("pay", "yes", "true", "1"):
            return True
        if low in ("decline", "no", "false", "0", "skip"):
            return False
    if isinstance(response, Mapping):
        for key in ("pay_mana", "pay", "value", "choice"):
            if key in response:
                return _extract_pay_bool(response[key])
        if response.get("decline") is True or response.get("skip") is True:
            return False
    raise SemanticChoiceError(f"Unsupported payment response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Predict — choose a card name, mill target player, conditional draw
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PredictChoiceHandler:
    operation: str = PREDICT_OP
    handler_id: str = PREDICT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.choose_name_mill_conditional_draw"
    rule_references: tuple[str, ...] = (
        "121.2",
        "201.4",
        "608.2b",
        "608.2c",
        "701.13",
    )
    capability_dependencies: tuple[str, ...] = (PREDICT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_37_version",
        "_actor",
        "_source_ref",
        "target_player",
        "chosen_name",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "target_player",
        "legal_players",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.graveyard",
        "players.zones.hand",
        "players.stats",
    )
    replay_fixture: str = "predict_choose_name_mill_draw"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_37_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b4_37_version for {PREDICT_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_players = legal_players_for_predict(context)
        target_player = str(effect.get("target_player") or "")
        if not target_player:
            target_player = actor if actor in legal_players else (legal_players[0] if legal_players else "")

        if "chosen_name" in effect and effect.get("chosen_name"):
            chosen_name = _extract_chosen_name(effect["chosen_name"])
            if not target_player or not _player_in_game(context, target_player):
                raise SemanticChoiceError(
                    f"Illegal target player for {PREDICT_NAME}: {target_player!r}"
                )
            intent = PredictIntent(
                actor=actor,
                source_ref=source_ref,
                target_player=target_player,
                chosen_name=chosen_name,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": PREDICT_OP,
                        "p2_b4_37_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_player": target_player,
                        "chosen_name": chosen_name,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_card_name",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose a card name for {PREDICT_NAME}.",
            choice=ScalarChoice(
                field_name="chosen_name",
                value_type="string",
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": PREDICT_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "target_player": target_player,
                    "legal_players": legal_players,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": PREDICT_OP,
                    "p2_b4_37_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "target_player": target_player,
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
        if effect.get("p2_b4_37_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b4_37_version for {PREDICT_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_player = str(effect.get("target_player") or "")
        if isinstance(response, Mapping) and response.get("target_player"):
            target_player = str(response["target_player"])
        if not target_player or not _player_in_game(context, target_player):
            raise SemanticChoiceError(
                f"Illegal target player for {PREDICT_NAME}: {target_player!r}"
            )
        chosen_name = _extract_chosen_name(response)
        turn_seq = _current_turn_sequence(context)
        intent = PredictIntent(
            actor=actor,
            source_ref=source_ref,
            target_player=target_player,
            chosen_name=chosen_name,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Arahbo, Roar of the World — Eminence beginning of combat +3/+3
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ArahboEminenceChoiceHandler:
    operation: str = ARAHBO_EMINENCE_OP
    handler_id: str = ARAHBO_EMINENCE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.eminence.begin_combat_cat_pump"
    rule_references: tuple[str, ...] = (
        "400.7",
        "507.1",
        "603.2",
        "603.4",
        "613.4c",
        "903.3",
    )
    capability_dependencies: tuple[str, ...] = (ARAHBO_EMINENCE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_37_version",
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
    mutation_path: tuple[str, ...] = ("state.annotations", "players.stats")
    replay_fixture: str = "arahbo_eminence_begin_combat_pump"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_37_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_37_version for {ARAHBO_NAME} (Eminence)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        if not arahbo_eminence_condition_met(context, source_ref):
            intent = ArahboEminenceIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ARAHBO_EMINENCE_OP,
                        "p2_b4_37_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="intervening_if_not_met",
                    prepend_effects=(),
                ),
            )

        legal = legal_cats_for_arahbo_eminence(context, actor, source_ref)
        if "target_ref" in effect:
            raw_target = effect.get("target_ref")
            target_ref = str(raw_target) if raw_target else None
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal Cat target for {ARAHBO_NAME} (Eminence): {target_ref}"
                )
            intent = ArahboEminenceIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ARAHBO_EMINENCE_OP,
                        "p2_b4_37_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = ArahboEminenceIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ARAHBO_EMINENCE_OP,
                        "p2_b4_37_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_cat_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose another target Cat you control to get +3/+3 until end "
                f"of turn ({ARAHBO_NAME} Eminence)."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": ARAHBO_NAME,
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
                    "op": ARAHBO_EMINENCE_OP,
                    "p2_b4_37_version": 1,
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
        if effect.get("p2_b4_37_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_37_version for {ARAHBO_NAME} (Eminence)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_cats_for_arahbo_eminence(context, actor, source_ref)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal Cat target for {ARAHBO_NAME} (Eminence): {target_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = ArahboEminenceIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Arahbo, Roar of the World — attack trigger pay {1}{G}{W} for +X/+X trample
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ArahboAttackChoiceHandler:
    operation: str = ARAHBO_ATTACK_OP
    handler_id: str = ARAHBO_ATTACK_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attacks.pay_double_power_and_trample"
    rule_references: tuple[str, ...] = (
        "400.7",
        "603.2",
        "603.12",
        "608.2h",
        "613.1f",
        "613.4c",
        "702.19",
    )
    capability_dependencies: tuple[str, ...] = (ARAHBO_ATTACK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_37_version",
        "_actor",
        "_source_ref",
        "attacker_ref",
        "pay_mana",
        "mana_already_paid",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "attacker_ref",
        "cost",
        "can_pay",
    )
    mutation_path: tuple[str, ...] = (
        "players.mana_pool",
        "state.annotations",
        "players.stats",
    )
    replay_fixture: str = "arahbo_attack_pay_double_power_trample"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_37_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_37_version for {ARAHBO_NAME} (attack)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        attacker_ref = str(effect.get("attacker_ref") or "")
        mana_already_paid = bool(effect.get("mana_already_paid", False))
        turn_seq = _current_turn_sequence(context)

        if "pay_mana" in effect:
            pay_mana = bool(effect.get("pay_mana"))
            intent = ArahboAttackIntent(
                actor=actor,
                source_ref=source_ref,
                attacker_ref=attacker_ref,
                pay_mana=pay_mana,
                mana_already_paid=mana_already_paid,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ARAHBO_ATTACK_OP,
                        "p2_b4_37_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "attacker_ref": attacker_ref,
                        "pay_mana": pay_mana,
                        "mana_already_paid": mana_already_paid,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_payment_choice",
                    prepend_effects=(),
                ),
            )

        affordable = mana_already_paid or can_pay_1gw(context, actor)
        if not affordable:
            intent = ArahboAttackIntent(
                actor=actor,
                source_ref=source_ref,
                attacker_ref=attacker_ref,
                pay_mana=False,
                mana_already_paid=False,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ARAHBO_ATTACK_OP,
                        "p2_b4_37_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "attacker_ref": attacker_ref,
                        "pay_mana": False,
                        "mana_already_paid": False,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="cannot_pay_1gw",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"You may pay {{1}}{{G}}{{W}} for {ARAHBO_NAME} to give "
                f"{attacker_ref} trample and +X/+X until end of turn."
            ),
            choice=ScalarChoice(
                field_name="pay_mana",
                legal_values=(True, False),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ARAHBO_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "attacker_ref": attacker_ref,
                    "cost": "{1}{G}{W}",
                    "can_pay": affordable,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": ARAHBO_ATTACK_OP,
                    "p2_b4_37_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "attacker_ref": attacker_ref,
                    "mana_already_paid": mana_already_paid,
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
        if effect.get("p2_b4_37_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_37_version for {ARAHBO_NAME} (attack)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        attacker_ref = str(effect.get("attacker_ref") or "")
        mana_already_paid = bool(effect.get("mana_already_paid", False))
        pay_mana = _extract_pay_bool(response)
        turn_seq = _current_turn_sequence(context)
        intent = ArahboAttackIntent(
            actor=actor,
            source_ref=source_ref,
            attacker_ref=attacker_ref,
            pay_mana=pay_mana,
            mana_already_paid=mana_already_paid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_37_CHOICE_HANDLERS = (
    PredictChoiceHandler(),
    ArahboEminenceChoiceHandler(),
    ArahboAttackChoiceHandler(),
)
