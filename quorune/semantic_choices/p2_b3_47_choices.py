"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-107``
(``p2-b3-47``).

1. ``JailbreakChoiceHandler`` — Prompts controller to choose a permanent card
   in an opponent's graveyard. Returns it to the battlefield under its owner's
   control, then prepends ``p2_b3_47_jailbreak_reflexive``.
2. ``JailbreakReflexiveChoiceHandler`` — Checks whether the opponent's
   permanent actually entered and computes its mana value, then prompts
   controller to choose up to one permanent card with equal or lesser mana
   value from their own graveyard to return to the battlefield.
3. ``KamizAttackChoiceHandler`` — Prompts controller to choose a target
   attacking creature; makes it unblockable this turn, draws a card (step 1 of
   connive), then prepends ``p2_b3_47_kamiz_connive_discard`` and
   ``p2_b3_47_kamiz_double_strike``.
4. ``KamizConniveDiscardChoiceHandler`` — Prompts controller privately to
   discard a card from hand; if nonland, puts a +1/+1 counter on the conniving
   creature.
5. ``KamizDoubleStrikeChoiceHandler`` — After conniving, checks the conniving
   creature's current effective power and prompts controller to choose another
   attacking creature with strictly lesser power to gain double strike until
   end of turn.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_47_runtime import (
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
        legal_refs = legal_lesser_power_attacking_creature_refs(
            query,
            connive_target_ref,
            explicit_refs=explicit_attackers,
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
