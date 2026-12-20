"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-117``
(``p2-b3-57``).

1. ``MoggAssassinChoiceHandler`` — Two-step target selection: controller
   chooses target creature an opponent controls via ``ObjectChoice``, then
   that opponent chooses target creature on the battlefield via
   ``ObjectChoice``, then emits ``MoggAssassinIntent`` to flip a coin and
   destroy the chosen creature matching the outcome (CR 608.2b / CR 705.1).
2. ``PlanarChaosUpkeepChoiceHandler`` — Auto-continues to emit
   ``PlanarChaosUpkeepIntent`` flipping a coin for controller and sacrificing
   Planar Chaos on loss.
3. ``PlanarChaosCastChoiceHandler`` — Auto-continues to emit
   ``PlanarChaosCastIntent`` flipping a coin for the spell's caster and
   countering that spell on loss.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_57_runtime import (
    MOGG_ASSASSIN_CAPABILITY,
    MOGG_ASSASSIN_HANDLER_ID,
    MOGG_ASSASSIN_NAME,
    MOGG_ASSASSIN_OP,
    PLANAR_CHAOS_CAST_CAPABILITY,
    PLANAR_CHAOS_CAST_HANDLER_ID,
    PLANAR_CHAOS_CAST_OP,
    PLANAR_CHAOS_NAME,
    PLANAR_CHAOS_UPKEEP_CAPABILITY,
    PLANAR_CHAOS_UPKEEP_HANDLER_ID,
    PLANAR_CHAOS_UPKEEP_OP,
    MoggAssassinIntent,
    PlanarChaosCastIntent,
    PlanarChaosUpkeepIntent,
    legal_all_creature_refs,
    legal_opponent_creature_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _card_by_ref(context: Any, ref: str) -> Any | None:
    if not ref:
        return None
    return next(
        (card for card in context.state.cards.values() if card.ref == ref),
        None,
    )


# ---------------------------------------------------------------------------
# 1. Mogg Assassin — two-step targeting + coin flip destroy
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MoggAssassinChoiceHandler:
    operation: str = MOGG_ASSASSIN_OP
    handler_id: str = MOGG_ASSASSIN_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.coin_flip_destroy"
    rule_references: tuple[str, ...] = ("602.2", "608.2b", "701.7", "705.1")
    capability_dependencies: tuple[str, ...] = (MOGG_ASSASSIN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_57_version",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "controller_target_ref",
        "opponent_actor",
        "opponent_target_ref",
        "won_override",
        "_step",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "step",
        "controller_target_ref",
        "opponent_actor",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("zones", "graveyard")
    replay_fixture: str = "mogg-assassin"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_117",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_57_version") != 1:
            raise SemanticChoiceError("Mogg Assassin effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Mogg Assassin requires a valid actor")
        source_ref = effect.get("_source_ref") or ""
        stack_ref = effect.get("_stack_ref") or ""
        ctrl_target_ref = effect.get("controller_target_ref") or ""
        opp_actor = effect.get("opponent_actor") or ""
        opp_target_ref = effect.get("opponent_target_ref") or ""
        won_override = effect.get("won_override")
        if won_override is not None and not isinstance(won_override, bool):
            raise SemanticChoiceError("Mogg Assassin won_override must be a bool or None")

        if ctrl_target_ref and opp_target_ref:
            if not opp_actor:
                c_card = _card_by_ref(context, ctrl_target_ref)
                opp_actor = c_card.controller if c_card is not None else ""
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(
                    MoggAssassinIntent(
                        actor=actor,
                        source_ref=source_ref,
                        stack_ref=stack_ref,
                        controller_target_ref=ctrl_target_ref,
                        opponent_actor=opp_actor,
                        opponent_target_ref=opp_target_ref,
                        won_override=won_override,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{MOGG_ASSASSIN_NAME} resolves coin flip with both targets selected",
                ),
            )

        if not ctrl_target_ref:
            legal = legal_opponent_creature_refs(context, actor)
            if not legal:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=None,
                    preparation_intents=(),
                    auto_continue=AutoContinue(
                        reason=f"{MOGG_ASSASSIN_NAME} has no legal opponent-controlled creature targets",
                    ),
                )
            continuation = FrozenMap(
                {
                    **dict(effect),
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_stack_ref": stack_ref,
                    "_step": "controller_target",
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{MOGG_ASSASSIN_NAME}: Choose target creature an opponent controls.",
                    choice=ObjectChoice(
                        field_name="controller_target_ref",
                        legal_refs=legal,
                        zones=("battlefield",),
                        visibility="actor_private",
                        minimum=1,
                        maximum=1,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": MOGG_ASSASSIN_NAME,
                            "actor": actor,
                            "source_ref": source_ref,
                            "step": "controller_target",
                            "legal_refs": legal,
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        # ctrl_target_ref is set, opponent must choose target creature
        if not opp_actor:
            c_card = _card_by_ref(context, ctrl_target_ref)
            if c_card is None:
                raise SemanticChoiceError(
                    f"{MOGG_ASSASSIN_NAME}: controller target {ctrl_target_ref!r} not found"
                )
            opp_actor = c_card.controller

        legal_opp = legal_all_creature_refs(context)
        if not legal_opp:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(
                    MoggAssassinIntent(
                        actor=actor,
                        source_ref=source_ref,
                        stack_ref=stack_ref,
                        controller_target_ref=ctrl_target_ref,
                        opponent_actor=opp_actor,
                        opponent_target_ref="",
                        won_override=won_override,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{MOGG_ASSASSIN_NAME} has no legal creatures for opponent to choose",
                ),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_stack_ref": stack_ref,
                "controller_target_ref": ctrl_target_ref,
                "opponent_actor": opp_actor,
                "_step": "opponent_target",
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{MOGG_ASSASSIN_NAME}: Opponent ({opp_actor}) chooses target creature.",
                choice=ObjectChoice(
                    field_name="opponent_target_ref",
                    legal_refs=legal_opp,
                    zones=("battlefield",),
                    visibility="actor_private",
                    minimum=1,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": MOGG_ASSASSIN_NAME,
                        "actor": opp_actor,
                        "source_ref": source_ref,
                        "step": "opponent_target",
                        "controller_target_ref": ctrl_target_ref,
                        "opponent_actor": opp_actor,
                        "legal_refs": legal_opp,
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
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Mogg Assassin selection must be a mapping")
        cont = getattr(continuation, "effect", continuation)
        actor = cont.get("_actor")
        source_ref = cont.get("_source_ref") or ""
        stack_ref = cont.get("_stack_ref") or ""
        won_override = cont.get("won_override")
        step = cont.get("_step") or ("opponent_target" if cont.get("controller_target_ref") else "controller_target")
        field = "controller_target_ref" if step == "controller_target" else "opponent_target_ref"

        chosen = response.get(field)
        if isinstance(chosen, (list, tuple)):
            if len(chosen) != 1 or not isinstance(chosen[0], str):
                raise SemanticChoiceError(f"{field} requires exactly one target ref")
            chosen_ref = chosen[0]
        elif isinstance(chosen, str) and chosen:
            chosen_ref = chosen
        else:
            raise SemanticChoiceError(f"Missing target ref for {field}")

        if field == "controller_target_ref":
            legal = legal_opponent_creature_refs(query, actor)
            if chosen_ref not in legal:
                raise SemanticChoiceError(f"Illegal target ref {chosen_ref!r} for {field}")
            c_card = _card_by_ref(query, chosen_ref)
            if c_card is None:
                raise SemanticChoiceError(f"Target {chosen_ref!r} not found")
            next_effect = FrozenMap(
                {
                    **dict(cont),
                    "controller_target_ref": chosen_ref,
                    "opponent_actor": c_card.controller,
                    "_step": "opponent_target",
                }
            )
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(next_effect,),
            )

        if field == "opponent_target_ref":
            legal_opp = legal_all_creature_refs(query)
            if chosen_ref not in legal_opp:
                raise SemanticChoiceError(f"Illegal target ref {chosen_ref!r} for {field}")
            ctrl_target_ref = cont.get("controller_target_ref") or ""
            opp_actor = cont.get("opponent_actor") or ""
            return SemanticChoiceCompletion(
                intents=(
                    MoggAssassinIntent(
                        actor=actor,
                        source_ref=source_ref,
                        stack_ref=stack_ref,
                        controller_target_ref=ctrl_target_ref,
                        opponent_actor=opp_actor,
                        opponent_target_ref=chosen_ref,
                        won_override=won_override,
                    ),
                ),
                prepend_effects=(),
            )

        raise SemanticChoiceError(f"Unexpected choice field {field!r} for Mogg Assassin")


# ---------------------------------------------------------------------------
# 2. Planar Chaos — upkeep coin flip / sacrifice
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PlanarChaosUpkeepChoiceHandler:
    operation: str = PLANAR_CHAOS_UPKEEP_OP
    handler_id: str = PLANAR_CHAOS_UPKEEP_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.upkeep_coin_sacrifice"
    rule_references: tuple[str, ...] = ("603.2", "701.17", "705.1")
    capability_dependencies: tuple[str, ...] = (PLANAR_CHAOS_UPKEEP_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_57_version",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "won_override",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("zones", "graveyard")
    replay_fixture: str = "planar-chaos-upkeep"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_117",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        del context
        if effect.get("p2_b3_57_version") != 1:
            raise SemanticChoiceError("Planar Chaos upkeep effect version is invalid")
        actor = effect.get("_actor")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Planar Chaos upkeep requires a valid actor")
        source_ref = effect.get("_source_ref") or ""
        stack_ref = effect.get("_stack_ref") or ""
        won_override = effect.get("won_override")
        if won_override is not None and not isinstance(won_override, bool):
            raise SemanticChoiceError("Planar Chaos upkeep won_override must be a bool or None")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(
                PlanarChaosUpkeepIntent(
                    actor=actor,
                    source_ref=source_ref,
                    stack_ref=stack_ref,
                    won_override=won_override,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{PLANAR_CHAOS_NAME} upkeep trigger flips a coin",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        raise SemanticChoiceError("Planar Chaos upkeep trigger does not accept choices")


# ---------------------------------------------------------------------------
# 3. Planar Chaos — spell cast coin flip / counter
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PlanarChaosCastChoiceHandler:
    operation: str = PLANAR_CHAOS_CAST_OP
    handler_id: str = PLANAR_CHAOS_CAST_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.cast_coin_counter"
    rule_references: tuple[str, ...] = ("603.2", "701.5", "705.1")
    capability_dependencies: tuple[str, ...] = (PLANAR_CHAOS_CAST_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_57_version",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_caster",
        "_spell_stack_ref",
        "won_override",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "caster", "spell_stack_ref")
    mutation_path: tuple[str, ...] = ("stack", "graveyard")
    replay_fixture: str = "planar-chaos-cast"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_117",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        del context
        if effect.get("p2_b3_57_version") != 1:
            raise SemanticChoiceError("Planar Chaos cast effect version is invalid")
        actor = effect.get("_actor")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Planar Chaos cast requires a valid actor")
        source_ref = effect.get("_source_ref") or ""
        stack_ref = effect.get("_stack_ref") or ""
        caster = effect.get("_caster") or actor
        spell_stack_ref = effect.get("_spell_stack_ref") or ""
        won_override = effect.get("won_override")
        if won_override is not None and not isinstance(won_override, bool):
            raise SemanticChoiceError("Planar Chaos cast won_override must be a bool or None")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(
                PlanarChaosCastIntent(
                    actor=actor,
                    source_ref=source_ref,
                    stack_ref=stack_ref,
                    caster=caster,
                    spell_stack_ref=spell_stack_ref,
                    won_override=won_override,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{PLANAR_CHAOS_NAME} cast trigger flips a coin for {caster}",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        raise SemanticChoiceError("Planar Chaos cast trigger does not accept choices")


P2_B3_57_CHOICE_HANDLERS: tuple[Any, ...] = (
    MoggAssassinChoiceHandler(),
    PlanarChaosUpkeepChoiceHandler(),
    PlanarChaosCastChoiceHandler(),
)
