"""Consolidated P2 Stage B choices module: static_control_06_choices.

Bundles: p2_b2_26_choices, p2_b3_34_choices, p2_b3_57_choices, p2_b5_39_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.static_control_06_runtime import (
    DALEK_CHOICE_HANDLER_ID,
    DALEK_CHOICE_OP,
    DALEK_NAME,
    DALEK_RUNTIME_DEPS,
    DALEK_SACRIFICE_HANDLER_ID,
    DALEK_SACRIFICE_OP,
    DALEK_TOKEN_NAME,
    DalekEmperorCreateTokenIntent,
    DalekEmperorSacrificeIntent,
    dalek_token_characteristics,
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
from ..semantic_runtime.static_control_10_runtime import (
    NECRON_OVERLORD_CAPABILITY,
    NECRON_OVERLORD_HANDLER_ID,
    NECRON_OVERLORD_NAME,
    NECRON_OVERLORD_OP,
    activate_necron_overlord_ability,
    legal_necron_overlord_artifact_candidates,
    legal_necron_overlord_opponents,
)
from .model import (
    AutoContinue,
    SemanticChoiceError,
    SemanticChoiceRequest,
)
from ..semantic_runtime.static_control_mogg_planar_runtime import (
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
from ..semantic_runtime.static_control_12_runtime import (
    DONNIE_APRIL_CAPABILITY,
    DONNIE_APRIL_HANDLER_ID,
    DONNIE_APRIL_MODE_DRAW,
    DONNIE_APRIL_MODE_RETURN,
    DONNIE_APRIL_MODES,
    DONNIE_APRIL_NAME,
    DONNIE_APRIL_OP,
    DONNIE_APRIL_RETURN_HANDLER_ID,
    DONNIE_APRIL_RETURN_OP,
    LEOS_GUIDANCE_CAPABILITY,
    LEOS_GUIDANCE_HANDLER_ID,
    LEOS_GUIDANCE_MAX_TARGETS,
    LEOS_GUIDANCE_NAME,
    LEOS_GUIDANCE_OP,
    DonnieAprilDrawIntent,
    DonnieAprilReturnIntent,
    LeosGuidanceIntent,
    _current_turn_sequence,
    legal_creature_refs,
    legal_player_seats,
    legal_returnable_graveyard_refs,
    validate_donnie_april_modes,
    validate_leos_guidance_targets,
)
from .semantic_choice_helpers_01 import shared_extract_optional_str_ba64c083 as _extract_optional_str


# === p2_b2_26_choices ===
def _dalek_options(stack_ref: str, opponent: str, controller: str) -> tuple[str, str]:
    return (
        f"A. Sacrifice a creature of your choice ({stack_ref}/{opponent})",
        f"B. {controller} creates a 3/3 black Dalek artifact creature token with menace ({stack_ref}/{opponent})",
    )


def _controlled_creatures(query: Any, player: str) -> dict[str, str]:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",), controller=player):
        types = {str(t).casefold() for t in row.types}
        if "creature" in types:
            rows[row.ref] = row.logical_object_id
    return rows


@dataclass(frozen=True, slots=True)
class DalekEmperorVillainousChoiceHandler:
    requires_round_responder: bool = True
    operation: str = DALEK_CHOICE_OP
    handler_id: str = DALEK_CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("111.1", "507.1", "701.21", "701.55a", "701.55b")
    capability_dependencies: tuple[str, ...] = DALEK_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_26_version",
        "player",
        "controller",
        "order",
        "current_player",
        "stack_ref",
        "_controller",
        "_stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = (
        "DalekEmperorSacrificeIntent",
        "DalekEmperorCreateTokenIntent",
    )
    replay_fixture: str = "the-dalek-emperor"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_43",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = context.stack_controller
        if "order" not in effect:
            if context.actor != controller or controller not in context.query.active_seats:
                raise SemanticChoiceError("Only The Dalek Emperor's controller starts the villainous choice")
            opponents = tuple(p for p in context.query.apnap_order if p != controller)
            if not opponents:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(reason="No opponents face a villainous choice."),
                )
            first = FrozenMap({
                **dict(effect),
                "controller": controller,
                "order": opponents,
                "current_player": opponents[0],
                "player": opponents[0],
                "stack_ref": context.stack_ref,
            })
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Order The Dalek Emperor villainous choices",
                    prepend_effects=(first,),
                ),
            )

        order = tuple(effect["order"])
        current_player = str(effect["current_player"])
        if (
            not order
            or current_player not in order
            or effect.get("stack_ref") != context.stack_ref
            or context.actor != current_player
        ):
            raise SemanticChoiceError("Wrong actor for The Dalek Emperor villainous choice")

        if current_player not in context.query.active_seats:
            remaining = tuple(
                p for p in order[order.index(current_player) + 1:] if p in context.query.active_seats
            )
            next_effects = (
                (
                    FrozenMap({
                        **dict(effect),
                        "order": remaining,
                        "current_player": remaining[0],
                        "player": remaining[0],
                    }),
                )
                if remaining
                else ()
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Skip departed opponent",
                    prepend_effects=next_effects,
                ),
            )

        options = _dalek_options(context.stack_ref, current_player, str(effect["controller"]))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{DALEK_NAME}: Face a villainous choice — sacrifice a creature of your choice, "
                    f"or {effect['controller']} creates a 3/3 black Dalek artifact creature token with menace."
                ),
                choice=ScalarChoice("value", options),
                public_context=FrozenMap({"opponent": current_player, "stack_ref": context.stack_ref}),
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
        controller = str(effect["controller"])
        order = tuple(effect["order"])
        current_player = str(effect["current_player"])
        stack_ref = str(effect["stack_ref"])
        options = _dalek_options(stack_ref, current_player, controller)
        choice = response.get("value")
        if choice not in options:
            raise SemanticChoiceError("Choose one of the two Dalek Emperor villainous options")

        idx = order.index(current_player)
        remaining = tuple(p for p in order[idx + 1:] if p in query.active_seats)
        intents: list[Any] = []
        prepended: list[FrozenMap] = []

        if choice == options[0]:
            creatures = _controlled_creatures(query, current_player)
            if len(creatures) == 1:
                only_ref, only_logical = next(iter(creatures.items()))
                intents.append(
                    DalekEmperorSacrificeIntent(
                        actor=controller,
                        opponent=current_player,
                        stack_ref=stack_ref,
                        card_ref=only_ref,
                        expected_logical_object_id=only_logical,
                        reason=DALEK_NAME,
                    )
                )
            elif len(creatures) >= 2:
                prepended.append(
                    FrozenMap({
                        "op": DALEK_SACRIFICE_OP,
                        "p2_b2_26_version": 1,
                        "player": current_player,
                        "controller": controller,
                        "opponent": current_player,
                        "stack_ref": stack_ref,
                    })
                )
        else:
            intents.append(
                DalekEmperorCreateTokenIntent(
                    actor=controller,
                    stack_ref=stack_ref,
                    opponent=current_player,
                    name=DALEK_TOKEN_NAME,
                    characteristics=dalek_token_characteristics(),
                    reason=DALEK_NAME,
                )
            )

        if remaining:
            prepended.append(
                FrozenMap({
                    **dict(effect),
                    "order": remaining,
                    "current_player": remaining[0],
                    "player": remaining[0],
                })
            )
        return SemanticChoiceCompletion(intents=tuple(intents), prepend_effects=tuple(prepended))


@dataclass(frozen=True, slots=True)
class DalekEmperorSacrificeChoiceHandler:
    requires_round_responder: bool = True
    operation: str = DALEK_SACRIFICE_OP
    handler_id: str = DALEK_SACRIFICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("701.21", "701.55a", "701.55b")
    capability_dependencies: tuple[str, ...] = DALEK_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_26_version",
        "player",
        "controller",
        "opponent",
        "stack_ref",
        "_candidates",
        "_controller",
        "_stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("DalekEmperorSacrificeIntent",)
    replay_fixture: str = "the-dalek-emperor"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_43",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        opponent = str(effect.get("opponent") or effect.get("player") or "")
        controller = str(effect.get("controller") or context.stack_controller)
        if not opponent or context.actor != opponent:
            raise SemanticChoiceError("Only the chosen opponent selects which creature to sacrifice")
        if opponent not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="Opponent departed before sacrificing a creature."),
            )
        candidates = _controlled_creatures(context.query, opponent)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No creature to sacrifice."),
            )
        if len(candidates) == 1:
            only_ref, only_logical = next(iter(candidates.items()))
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "_candidates": FrozenMap(candidates)}),
                auto_continue=AutoContinue(reason="Only one creature available to sacrifice."),
                preparation_intents=(
                    DalekEmperorSacrificeIntent(
                        actor=controller,
                        opponent=opponent,
                        stack_ref=str(effect["stack_ref"]),
                        card_ref=only_ref,
                        expected_logical_object_id=only_logical,
                        reason=DALEK_NAME,
                    ),
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{DALEK_NAME}: Choose a creature you control to sacrifice.",
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({"opponent": opponent, "stack_ref": context.stack_ref}),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": FrozenMap(candidates)}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        controller = str(effect["controller"])
        opponent = str(effect["opponent"])
        stack_ref = str(effect["stack_ref"])
        candidates = effect.get("_candidates") or {}
        selected = response.get("cards")
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one creature to sacrifice")
        card_ref = str(selected[0])
        if card_ref not in candidates:
            raise SemanticChoiceError("Selected creature is not a legal sacrifice choice")
        return SemanticChoiceCompletion(
            intents=(
                DalekEmperorSacrificeIntent(
                    actor=controller,
                    opponent=opponent,
                    stack_ref=stack_ref,
                    card_ref=card_ref,
                    expected_logical_object_id=str(candidates[card_ref]),
                    reason=DALEK_NAME,
                ),
            ),
        )


P2_B2_26_CHOICE_HANDLERS: tuple[Any, ...] = (
    DalekEmperorVillainousChoiceHandler(),
    DalekEmperorSacrificeChoiceHandler(),
)


# === p2_b3_34_choices ===
class NecronOverlordChoiceHandler:
    """Choice handler for activating Necron Overlord's Relentless March."""

    handler_id = NECRON_OVERLORD_HANDLER_ID
    operation = NECRON_OVERLORD_OP
    op = NECRON_OVERLORD_OP
    schema_version = 1
    rule_references = ("CR 107.3", "CR 119.3", "CR 602.2", "CR 608.2b")
    capability_dependencies = (NECRON_OVERLORD_CAPABILITY,)

    def prepare(self, host: Any, context: Mapping[str, Any]) -> SemanticChoiceRequest | AutoContinue:
        controller = str(context.get("controller") or "")
        source_id = str(context.get("source_id") or "")
        candidates = legal_necron_overlord_artifact_candidates(host, controller, source_id)
        opponents = legal_necron_overlord_opponents(host, controller)
        if not opponents:
            raise SemanticChoiceError(
                f"No legal target opponents for {NECRON_OVERLORD_NAME}."
            )
        return SemanticChoiceRequest(
            handler_id=self.handler_id,
            actor=controller,
            prompt=(
                f"Choose X, X other untapped artifacts to tap, and a target opponent "
                f"for {NECRON_OVERLORD_NAME}."
            ),
            options=tuple(c.object_id for c in candidates),
            metadata={
                "source_id": source_id,
                "controller": controller,
                "legal_artifact_ids": [c.object_id for c in candidates],
                "legal_opponents": list(opponents),
                "max_x": len(candidates),
            },
        )

    def complete(
        self,
        host: Any,
        context: Mapping[str, Any],
        choice: Mapping[str, Any],
    ) -> Any:
        controller = str(context.get("controller") or "")
        source_id = str(context.get("source_id") or "")
        x_value = int(choice.get("x_value", 0))
        artifact_ids = tuple(choice.get("artifact_ids") or ())
        target_opponent = str(choice.get("target_opponent") or "")
        pay_mana = bool(choice.get("pay_mana", True))
        check_sick = bool(choice.get("check_summoning_sickness", True))
        return activate_necron_overlord_ability(
            host,
            controller,
            source_id,
            x_value,
            artifact_ids,
            target_opponent,
            pay_mana=pay_mana,
            check_summoning_sickness=check_sick,
        )


P2_B3_34_CHOICE_HANDLERS: tuple[Any, ...] = (NecronOverlordChoiceHandler(),)


# === p2_b3_57_choices ===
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


# === p2_b5_39_choices ===
def _extract_str_tuple(response: Any, *field_names: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        return tuple(str(x) for x in response if x is not None and str(x))
    if isinstance(response, Mapping):
        for key in field_names:
            if key in response:
                return _extract_str_tuple(response[key], *field_names)
        return ()
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")




def _donnie_april_return_followup(
    *,
    actor: str,
    source_ref: str,
    target_player: str,
    return_card_ref: str | None = None,
) -> dict[str, Any]:
    followup: dict[str, Any] = {
        "op": DONNIE_APRIL_RETURN_OP,
        "p2_b5_39_version": 1,
        "_actor": target_player,
        "_source_ref": source_ref,
        "target_player": target_player,
    }
    if return_card_ref is not None:
        followup["return_card_ref"] = return_card_ref
    return followup


# ---------------------------------------------------------------------------
# 1. Donnie & April, Adorkable Duo — modal ETB trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DonnieAprilChoiceHandler:
    operation: str = DONNIE_APRIL_OP
    handler_id: str = DONNIE_APRIL_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.etb.modal_different_players"
    rule_references: tuple[str, ...] = ("115.1", "121.1", "404.1", "603.2", "608.2b", "700.2")
    capability_dependencies: tuple[str, ...] = (DONNIE_APRIL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_39_version",
        "_actor",
        "_source_ref",
        "modes",
        "draw_target",
        "return_target",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_modes",
        "legal_players",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.hand",
    )
    replay_fixture: str = "donnie_april_etb_modal_choice"

    def _build_resolution(
        self,
        *,
        context: Any,
        actor: str,
        source_ref: str,
        modes: tuple[str, ...],
        draw_target: str | None,
        return_target: str | None,
        return_card_ref: str | None,
    ) -> tuple[tuple[Any, ...], tuple[dict[str, Any], ...]]:
        ok, reason = validate_donnie_april_modes(context, modes, draw_target, return_target)
        if not ok:
            raise SemanticChoiceError(reason)

        turn_seq = _current_turn_sequence(context)
        intents: list[Any] = []
        if DONNIE_APRIL_MODE_DRAW in modes and draw_target:
            intents.append(
                DonnieAprilDrawIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_player=draw_target,
                    modes=modes,
                    turn_sequence=turn_seq,
                )
            )
        prepend: tuple[dict[str, Any], ...] = ()
        if DONNIE_APRIL_MODE_RETURN in modes and return_target:
            prepend = (
                _donnie_april_return_followup(
                    actor=actor,
                    source_ref=source_ref,
                    target_player=return_target,
                    return_card_ref=return_card_ref,
                ),
            )
        return tuple(intents), prepend

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_39_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_39_version for {DONNIE_APRIL_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")

        if "modes" in effect:
            modes = _extract_str_tuple(effect.get("modes"), "modes")
            draw_target = _extract_optional_str(effect.get("draw_target"), "draw_target")
            return_target = _extract_optional_str(effect.get("return_target"), "return_target")
            return_card_ref = _extract_optional_str(effect.get("return_card_ref"), "return_card_ref")
            intents, prepend = self._build_resolution(
                context=context,
                actor=actor,
                source_ref=source_ref,
                modes=modes,
                draw_target=draw_target,
                return_target=return_target,
                return_card_ref=return_card_ref,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DONNIE_APRIL_OP,
                        "p2_b5_39_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "modes": modes,
                        "draw_target": draw_target,
                        "return_target": return_target,
                    }
                ),
                preparation_intents=intents,
                auto_continue=AutoContinue(
                    reason="presupplied_modes",
                    prepend_effects=prepend,
                ),
            )

        seats = legal_player_seats(context)
        request = SemanticChoiceRequest(
            prompt=(
                f"Choose one or both modes for {DONNIE_APRIL_NAME} "
                f"({', '.join(DONNIE_APRIL_MODES)}). Each mode must target a different player."
            ),
            choice=ScalarChoice(
                field_name="modes",
                legal_values=DONNIE_APRIL_MODES,
                optional=False,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DONNIE_APRIL_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_modes": DONNIE_APRIL_MODES,
                    "legal_players": seats,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": DONNIE_APRIL_OP,
                    "p2_b5_39_version": 1,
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
        if effect.get("p2_b5_39_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_39_version for {DONNIE_APRIL_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")

        modes = _extract_str_tuple(response, "modes", "mode")
        draw_target = _extract_optional_str(response, "draw_target")
        return_target = _extract_optional_str(response, "return_target")
        return_card_ref = _extract_optional_str(response, "return_card_ref")
        intents, prepend = self._build_resolution(
            context=context,
            actor=actor,
            source_ref=source_ref,
            modes=modes,
            draw_target=draw_target,
            return_target=return_target,
            return_card_ref=return_card_ref,
        )
        return SemanticChoiceCompletion(intents=intents, prepend_effects=prepend)


# ---------------------------------------------------------------------------
# 2. Donnie & April — target player returns artifact/instant/sorcery from graveyard
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DonnieAprilReturnChoiceHandler:
    operation: str = DONNIE_APRIL_RETURN_OP
    handler_id: str = DONNIE_APRIL_RETURN_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.etb.target_player_return_graveyard_card"
    rule_references: tuple[str, ...] = ("115.1", "404.1", "608.2b")
    capability_dependencies: tuple[str, ...] = (DONNIE_APRIL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_39_version",
        "_actor",
        "_source_ref",
        "target_player",
        "return_card_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "target_player",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.graveyard",
        "players.zones.hand",
    )
    replay_fixture: str = "donnie_april_return_graveyard_card"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_39_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_39_version for {DONNIE_APRIL_NAME} (return)"
            )
        target_player = str(
            effect.get("target_player")
            or effect.get("_actor")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_returnable_graveyard_refs(context, target_player)

        if "return_card_ref" in effect:
            card_ref = _extract_optional_str(effect.get("return_card_ref"), "return_card_ref")
            if card_ref is not None and card_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal graveyard card ref for {DONNIE_APRIL_NAME}: {card_ref}"
                )
            intent = DonnieAprilReturnIntent(
                actor=target_player,
                source_ref=source_ref,
                target_player=target_player,
                card_ref=card_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DONNIE_APRIL_RETURN_OP,
                        "p2_b5_39_version": 1,
                        "_actor": target_player,
                        "_source_ref": source_ref,
                        "target_player": target_player,
                        "return_card_ref": card_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_card",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = DonnieAprilReturnIntent(
                actor=target_player,
                source_ref=source_ref,
                target_player=target_player,
                card_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DONNIE_APRIL_RETURN_OP,
                        "p2_b5_39_version": 1,
                        "_actor": target_player,
                        "_source_ref": source_ref,
                        "target_player": target_player,
                        "return_card_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Return an artifact, instant, or sorcery card from your graveyard "
                f"to your hand ({DONNIE_APRIL_NAME})."
            ),
            choice=ObjectChoice(
                field_name="return_card_ref",
                legal_refs=legal,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
                optional=False,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DONNIE_APRIL_NAME,
                    "source_ref": source_ref,
                    "target_player": target_player,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": DONNIE_APRIL_RETURN_OP,
                    "p2_b5_39_version": 1,
                    "_actor": target_player,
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
        if effect.get("p2_b5_39_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_39_version for {DONNIE_APRIL_NAME} (return)"
            )
        target_player = str(
            effect.get("target_player")
            or effect.get("_actor")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_returnable_graveyard_refs(context, target_player)
        card_ref = _extract_optional_str(
            response, "return_card_ref", "card_ref", "target_ref", "selected_ref"
        )
        if not card_ref or card_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal graveyard card ref for {DONNIE_APRIL_NAME}: {card_ref!r}"
            )
        intent = DonnieAprilReturnIntent(
            actor=target_player,
            source_ref=source_ref,
            target_player=target_player,
            card_ref=card_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Leo's Guidance — +1/+1 counter and untap up to three target creatures
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LeosGuidanceChoiceHandler:
    operation: str = LEOS_GUIDANCE_OP
    handler_id: str = LEOS_GUIDANCE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.counters_and_untap_up_to_three"
    rule_references: tuple[str, ...] = ("115.1", "122.1a", "608.2b", "701.21b")
    capability_dependencies: tuple[str, ...] = (LEOS_GUIDANCE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_39_version",
        "_actor",
        "_source_ref",
        "target_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.counters",
        "cards.tapped",
    )
    replay_fixture: str = "leos_guidance_counters_and_untap"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_39_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_39_version for {LEOS_GUIDANCE_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_creature_refs(context)

        if "target_refs" in effect:
            target_refs = _extract_str_tuple(effect.get("target_refs"), "target_refs")
            ok, reason = validate_leos_guidance_targets(context, target_refs)
            if not ok:
                raise SemanticChoiceError(reason)
            intent = LeosGuidanceIntent(
                actor=actor,
                source_ref=source_ref,
                target_refs=target_refs,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": LEOS_GUIDANCE_OP,
                        "p2_b5_39_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_refs": target_refs,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_targets",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = LeosGuidanceIntent(
                actor=actor,
                source_ref=source_ref,
                target_refs=(),
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": LEOS_GUIDANCE_OP,
                        "p2_b5_39_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_refs": (),
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose up to {LEOS_GUIDANCE_MAX_TARGETS} target creatures to put "
                f"a +1/+1 counter on and untap ({LEOS_GUIDANCE_NAME})."
            ),
            choice=ObjectChoice(
                field_name="target_refs",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=0,
                maximum=min(LEOS_GUIDANCE_MAX_TARGETS, len(legal)),
                optional=True,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": LEOS_GUIDANCE_NAME,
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
                    "op": LEOS_GUIDANCE_OP,
                    "p2_b5_39_version": 1,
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
        if effect.get("p2_b5_39_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_39_version for {LEOS_GUIDANCE_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        target_refs = _extract_str_tuple(
            response, "target_refs", "selected_refs", "refs"
        )
        ok, reason = validate_leos_guidance_targets(context, target_refs)
        if not ok:
            raise SemanticChoiceError(reason)
        intent = LeosGuidanceIntent(
            actor=actor,
            source_ref=source_ref,
            target_refs=target_refs,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_39_CHOICE_HANDLERS = (
    DonnieAprilChoiceHandler(),
    DonnieAprilReturnChoiceHandler(),
    LeosGuidanceChoiceHandler(),
)


__all__ = [
    "DalekEmperorSacrificeChoiceHandler",
    "DalekEmperorVillainousChoiceHandler",
    "P2_B2_26_CHOICE_HANDLERS",
]
