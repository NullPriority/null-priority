"""Consolidated P2 Stage B choices module: damage_removal_09_choices.

Bundles: p2_b4_31_choices, p2_b6_11_choices, p2_b6_26_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.damage_removal_bane_boneyard_runtime import (
    BANE_MORPH_X_CAPABILITY,
    BANE_MORPH_X_HANDLER_ID,
    BANE_MORPH_X_OP,
    BANE_TRIGGER_CAPABILITY,
    BANE_TRIGGER_HANDLER_ID,
    BANE_TRIGGER_OP,
    BONEYARD_PARLEY_CAPABILITY,
    BONEYARD_PARLEY_HANDLER_ID,
    BONEYARD_PARLEY_MAX_TARGETS,
    BONEYARD_PARLEY_NAME,
    BONEYARD_PARLEY_OP,
    BONEYARD_PARLEY_PILE_CHOICES,
    BaneOfTheLivingMorphXIntent,
    BaneOfTheLivingTriggerIntent,
    BoneyardParleyExileIntent,
    BoneyardParleyIntent,
    graveyard_creature_refs,
    ordered_opponents,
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
from .semantic_choice_helpers_01 import shared_host_from_context_29cd3880 as _host_from_context
from ..semantic_runtime.damage_removal_whirlwind_flame_runtime import (
    FLAME_SPILL_CAPABILITY,
    FLAME_SPILL_DAMAGE,
    FLAME_SPILL_HANDLER_ID,
    FLAME_SPILL_NAME,
    FLAME_SPILL_OP,
    WHIRLWIND_DENIAL_CAPABILITY,
    WHIRLWIND_DENIAL_HANDLER_ID,
    WHIRLWIND_DENIAL_NAME,
    WHIRLWIND_DENIAL_OP,
    WHIRLWIND_DENIAL_TAX,
    WHIRLWIND_OPTION_DECLINE,
    WHIRLWIND_OPTION_PAY,
    FlameSpillIntent,
    WhirlwindDenialItemIntent,
    _stack_item_by_ref,
    can_pay_generic_mana,
    legal_battlefield_creatures,
    opponent_stack_item_refs,
)
from ..semantic_runtime.damage_removal_corporeal_covetous_runtime import (
    CORPOREAL_PROJECTION_CAPABILITY,
    CORPOREAL_PROJECTION_HANDLER_ID,
    CORPOREAL_PROJECTION_MODE_NORMAL,
    CORPOREAL_PROJECTION_MODE_OVERLOAD,
    CORPOREAL_PROJECTION_NAME,
    CORPOREAL_PROJECTION_OP,
    CORPOREAL_PROJECTION_TARGET_HANDLER_ID,
    CORPOREAL_PROJECTION_TARGET_OP,
    COVETOUS_ELEGY_CAPABILITY,
    COVETOUS_ELEGY_HANDLER_ID,
    COVETOUS_ELEGY_KEEP_MAX,
    COVETOUS_ELEGY_NAME,
    COVETOUS_ELEGY_OP,
    CorporealProjectionIntent,
    CovetousElegyIntent,
    _current_turn_sequence,
    _ordered_in_game_players,
    legal_controlled_creatures,
)


# === p2_b4_31_choices ===
def _normalize_ref_list(raw: Any, legal_set: set[str], *, field_name: str) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        items = [raw]
    elif isinstance(raw, (list, tuple)):
        items = list(raw)
    else:
        raise SemanticChoiceError(f"{field_name} must be a list or tuple of object refs")
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if type(item) is not str or not item:
            raise SemanticChoiceError(f"{field_name} entries must be non-empty strings")
        if item not in legal_set:
            raise SemanticChoiceError(f"Illegal ref {item!r} in {field_name}")
        if item in seen:
            raise SemanticChoiceError(f"Duplicate ref {item!r} in {field_name}")
        seen.add(item)
        result.append(item)
    return tuple(result)




# ---------------------------------------------------------------------------
# 1. Bane of the Living — Morph {X}{B}{B}
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BaneOfTheLivingMorphXChoiceHandler:
    operation: str = BANE_MORPH_X_OP
    handler_id: str = BANE_MORPH_X_HANDLER_ID
    schema_version: int = 1
    family: str = "keyword.morph.variable_x"
    rule_references: tuple[str, ...] = ("107.3c", "702.37", "702.37f")
    capability_dependencies: tuple[str, ...] = (BANE_MORPH_X_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_31_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "announced_x",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("announced_x",)
    mutation_path: tuple[str, ...] = ("cards",)
    replay_fixture: str = "bane_of_the_living_morph_x"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_151",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_31_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_31_version for Bane of the Living morph")
        controller = effect.get("_actor") or effect.get("player") or getattr(context, "actor", None)
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Bane of the Living morph requires a valid controller")
        announced_x = effect.get("announced_x", 0)
        if type(announced_x) is not int or announced_x < 0:
            raise SemanticChoiceError("announced_x must be a nonnegative integer")
        intent = BaneOfTheLivingMorphXIntent(
            controller=controller,
            source_ref=str(effect.get("_source_ref") or ""),
            source_object_id=str(effect.get("_source_object_id") or "") or None,
            announced_x=announced_x,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="bane_of_the_living_morph_x_recorded"),
            continuation_effect=None,
            preparation_intents=(intent,),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Bane of the Living morph handler does not expect a choice response")


# ---------------------------------------------------------------------------
# 2. Bane of the Living — Turn-face-up Trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BaneOfTheLivingTriggerChoiceHandler:
    operation: str = BANE_TRIGGER_OP
    handler_id: str = BANE_TRIGGER_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.morph_flip.all_creatures_minus_x"
    rule_references: tuple[str, ...] = ("107.3c", "603.2", "611.2c", "613.4c", "702.37f", "708.8")
    capability_dependencies: tuple[str, ...] = (BANE_TRIGGER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_31_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "_source_logical_object_id",
        "_source_stack_ref",
        "announced_x",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("announced_x",)
    mutation_path: tuple[str, ...] = ("continuous_effects",)
    replay_fixture: str = "bane_of_the_living_trigger"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_151",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_31_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_31_version for Bane of the Living trigger")
        controller = effect.get("_actor") or effect.get("player") or getattr(context, "actor", None)
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Bane of the Living trigger requires a valid controller")
        announced_x = effect.get("announced_x", 0)
        if type(announced_x) is not int or announced_x < 0:
            raise SemanticChoiceError("announced_x must be a nonnegative integer")
        intent = BaneOfTheLivingTriggerIntent(
            controller=controller,
            source_ref=str(effect.get("_source_ref") or ""),
            source_object_id=str(effect.get("_source_object_id") or "") or None,
            source_logical_object_id=str(effect.get("_source_logical_object_id") or "") or None,
            source_stack_ref=str(effect.get("_source_stack_ref") or "") or None,
            announced_x=announced_x,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="bane_of_the_living_trigger_resolved"),
            continuation_effect=None,
            preparation_intents=(intent,),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Bane of the Living trigger handler does not expect a choice response")


# ---------------------------------------------------------------------------
# 3. Boneyard Parley
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BoneyardParleyChoiceHandler:
    operation: str = BONEYARD_PARLEY_OP
    handler_id: str = BONEYARD_PARLEY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.exile_graveyard_piles"
    rule_references: tuple[str, ...] = ("115.1a", "400.7", "608.2c", "700.3")
    capability_dependencies: tuple[str, ...] = (BONEYARD_PARLEY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_31_version",
        "_actor",
        "_source_ref",
        "_phase",
        "_legal_targets",
        "_exiled_refs",
        "_opponents",
        "_opponent",
        "_pile_1",
        "_pile_2",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "phase",
        "legal_refs",
        "opponents",
        "opponent",
        "pile_1",
        "pile_2",
    )
    mutation_path: tuple[str, ...] = ("zones",)
    replay_fixture: str = "boneyard_parley_piles"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_151",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_31_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_31_version for Boneyard Parley")
        controller = effect.get("_actor") or effect.get("player") or getattr(context, "actor", None)
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Boneyard Parley requires a valid controller")

        phase = effect.get("_phase", "init")
        host = _host_from_context(context)

        if phase == "init":
            if host is None:
                raise SemanticChoiceError("Boneyard Parley init phase requires host context")
            legal_targets = graveyard_creature_refs(host)
            opponents = ordered_opponents(host, controller)
            if not legal_targets or not opponents:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="boneyard_parley_no_targets_or_opponents"),
                    continuation_effect=None,
                )
            continuation = FrozenMap(
                {
                    **dict(effect),
                    "player": controller,
                    "_actor": controller,
                    "_phase": "target",
                    "_legal_targets": legal_targets,
                    "_opponents": opponents,
                }
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="boneyard_parley_begin_targeting",
                    prepend_effects=(continuation,),
                ),
                continuation_effect=continuation,
            )

        if phase == "target":
            legal_targets = tuple(effect.get("_legal_targets") or ())
            if not legal_targets:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="boneyard_parley_no_targets"),
                    continuation_effect=None,
                )
            max_targets = min(BONEYARD_PARLEY_MAX_TARGETS, len(legal_targets))
            continuation = FrozenMap(
                {
                    **dict(effect),
                    "player": controller,
                    "_actor": controller,
                    "_phase": "target",
                    "_legal_targets": legal_targets,
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{BONEYARD_PARLEY_NAME}: Exile up to {max_targets} target creature card(s) "
                        "from graveyards."
                    ),
                    choice=ObjectChoice(
                        field_name="targets",
                        legal_refs=legal_targets,
                        zones=("graveyard",),
                        visibility="public",
                        minimum=0,
                        maximum=max_targets,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": BONEYARD_PARLEY_NAME,
                            "phase": "target",
                            "legal_refs": legal_targets,
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        if phase == "choose_opponent":
            opponents = tuple(effect.get("_opponents") or ())
            if not opponents:
                raise SemanticChoiceError("Boneyard Parley choose_opponent has no opponents")
            continuation = FrozenMap(
                {
                    **dict(effect),
                    "player": controller,
                    "_actor": controller,
                    "_phase": "choose_opponent",
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{BONEYARD_PARLEY_NAME}: Choose an opponent to separate the cards into two piles.",
                    choice=ScalarChoice(
                        field_name="opponent",
                        legal_values=opponents,
                        value_type="string",
                        nonempty=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": BONEYARD_PARLEY_NAME,
                            "phase": "choose_opponent",
                            "opponents": opponents,
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        if phase == "separate":
            exiled_refs = tuple(effect.get("_exiled_refs") or ())
            opp = effect.get("_opponent")
            if type(opp) is not str or not opp:
                raise SemanticChoiceError("Boneyard Parley separate phase requires an opponent")
            continuation = FrozenMap(
                {
                    **dict(effect),
                    "player": opp,
                    "_actor": controller,
                    "_phase": "separate",
                    "_opponent": opp,
                    "_exiled_refs": exiled_refs,
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{BONEYARD_PARLEY_NAME}: {opp}, select exiled cards to place in Pile 1 "
                        "(remaining cards go in Pile 2; piles can be empty)."
                    ),
                    choice=ObjectChoice(
                        field_name="pile_1",
                        legal_refs=exiled_refs,
                        zones=("exile",),
                        visibility="public",
                        minimum=0,
                        maximum=len(exiled_refs),
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": BONEYARD_PARLEY_NAME,
                            "phase": "separate",
                            "opponent": opp,
                            "legal_refs": exiled_refs,
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        if phase == "choose":
            pile_1 = tuple(effect.get("_pile_1") or ())
            pile_2 = tuple(effect.get("_pile_2") or ())
            opp = str(effect.get("_opponent") or "")
            continuation = FrozenMap(
                {
                    **dict(effect),
                    "player": controller,
                    "_actor": controller,
                    "_phase": "choose",
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{BONEYARD_PARLEY_NAME}: Choose a pile to put onto the battlefield "
                        "under your control (the other pile goes to owners' graveyards)."
                    ),
                    choice=ScalarChoice(
                        field_name="chosen_pile",
                        legal_values=BONEYARD_PARLEY_PILE_CHOICES,
                        value_type="string",
                        nonempty=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": BONEYARD_PARLEY_NAME,
                            "phase": "choose",
                            "opponent": opp,
                            "pile_1": pile_1,
                            "pile_2": pile_2,
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        raise SemanticChoiceError(f"Unknown Boneyard Parley phase: {phase!r}")

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Boneyard Parley response must be a mapping")
        controller = continuation.get("_actor") or continuation.get("player")
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Boneyard Parley continuation missing controller")
        phase = continuation.get("_phase")
        source_ref = str(continuation.get("_source_ref") or "")

        if phase == "target":
            legal_targets = tuple(continuation.get("_legal_targets") or ())
            chosen = _normalize_ref_list(
                response.get("targets"),
                set(legal_targets),
                field_name="targets",
            )
            if len(chosen) > BONEYARD_PARLEY_MAX_TARGETS:
                raise SemanticChoiceError(
                    f"Boneyard Parley can target at most {BONEYARD_PARLEY_MAX_TARGETS} creature cards"
                )
            if not chosen:
                return SemanticChoiceCompletion(intents=(), prepend_effects=())

            exile_intent = BoneyardParleyExileIntent(
                controller=controller,
                target_refs=chosen,
                source_ref=source_ref,
            )
            opponents = tuple(continuation.get("_opponents") or ())
            if len(opponents) == 1:
                opp = opponents[0]
                next_eff = FrozenMap(
                    {
                        **dict(continuation),
                        "player": opp,
                        "_actor": controller,
                        "_phase": "separate",
                        "_exiled_refs": chosen,
                        "_opponent": opp,
                    }
                )
            else:
                next_eff = FrozenMap(
                    {
                        **dict(continuation),
                        "player": controller,
                        "_actor": controller,
                        "_phase": "choose_opponent",
                        "_exiled_refs": chosen,
                    }
                )
            return SemanticChoiceCompletion(
                intents=(exile_intent,),
                prepend_effects=(next_eff,),
            )

        if phase == "choose_opponent":
            opponents = tuple(continuation.get("_opponents") or ())
            opp = response.get("opponent")
            if type(opp) is not str or opp not in opponents:
                raise SemanticChoiceError(
                    f"Invalid opponent {opp!r}; must be one of {opponents}"
                )
            next_eff = FrozenMap(
                {
                    **dict(continuation),
                    "player": opp,
                    "_actor": controller,
                    "_phase": "separate",
                    "_opponent": opp,
                }
            )
            return SemanticChoiceCompletion(intents=(), prepend_effects=(next_eff,))

        if phase == "separate":
            exiled_refs = tuple(continuation.get("_exiled_refs") or ())
            legal_set = set(exiled_refs)
            pile_1 = _normalize_ref_list(
                response.get("pile_1"),
                legal_set,
                field_name="pile_1",
            )
            if "pile_2" in response and response["pile_2"] is not None:
                pile_2 = _normalize_ref_list(
                    response.get("pile_2"),
                    legal_set,
                    field_name="pile_2",
                )
                if set(pile_1) & set(pile_2):
                    raise SemanticChoiceError("Cards cannot be placed in both piles")
                if set(pile_1) | set(pile_2) != legal_set:
                    raise SemanticChoiceError("Every exiled card must be placed into a pile")
            else:
                pile_1_set = set(pile_1)
                pile_2 = tuple(ref for ref in exiled_refs if ref not in pile_1_set)
            next_eff = FrozenMap(
                {
                    **dict(continuation),
                    "player": controller,
                    "_actor": controller,
                    "_phase": "choose",
                    "_pile_1": pile_1,
                    "_pile_2": pile_2,
                }
            )
            return SemanticChoiceCompletion(intents=(), prepend_effects=(next_eff,))

        if phase == "choose":
            chosen_pile = response.get("chosen_pile")
            if type(chosen_pile) is not str or chosen_pile not in BONEYARD_PARLEY_PILE_CHOICES:
                raise SemanticChoiceError(
                    f"Invalid chosen_pile {chosen_pile!r}; must be one of {BONEYARD_PARLEY_PILE_CHOICES}"
                )
            intent = BoneyardParleyIntent(
                controller=controller,
                opponent=str(continuation.get("_opponent") or ""),
                pile_1=tuple(continuation.get("_pile_1") or ()),
                pile_2=tuple(continuation.get("_pile_2") or ()),
                chosen_pile=chosen_pile,
                source_ref=source_ref,
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        raise SemanticChoiceError(f"Unknown Boneyard Parley phase: {phase!r}")


P2_B4_31_CHOICE_HANDLERS = (
    BaneOfTheLivingMorphXChoiceHandler(),
    BaneOfTheLivingTriggerChoiceHandler(),
    BoneyardParleyChoiceHandler(),
)


# === p2_b6_11_choices ===
def _extract_single_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "object_ref",
            "creature_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "decision",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_value(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-value response: {type(response).__name__}")


def _remaining_stack_refs(
    host_or_query: Any,
    controller: str,
    source_ref: str,
    effect: Mapping[str, Any],
) -> tuple[str, ...]:
    raw = effect.get("remaining_refs")
    if isinstance(raw, (list, tuple)):
        return tuple(
            str(ref)
            for ref in raw
            if ref and _stack_item_by_ref(host_or_query, str(ref)) is not None
        )
    return opponent_stack_item_refs(host_or_query, controller, source_ref)


@dataclass(frozen=True)
class WhirlwindDenialChoiceHandler:
    handler_id: str = WHIRLWIND_DENIAL_HANDLER_ID
    operation: str = WHIRLWIND_DENIAL_OP
    capability: str = WHIRLWIND_DENIAL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 101.4", "CR 608.2", "CR 701.5")
    capability_dependencies: tuple[str, ...] = (WHIRLWIND_DENIAL_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        remaining = _remaining_stack_refs(host_or_query, controller, source_ref, effect)
        if not remaining:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_opponent_stack_items"),
                continuation_effect=None,
            )
        target_ref = remaining[0]
        target_item = _stack_item_by_ref(host_or_query, target_ref)
        if target_item is None:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="stack_item_gone"),
                continuation_effect=None,
            )
        target_controller = str(getattr(target_item, "controller", "") or "")
        can_pay = can_pay_generic_mana(host_or_query, target_controller, WHIRLWIND_DENIAL_TAX)
        legal_values: tuple[str, ...] = (
            (WHIRLWIND_OPTION_PAY, WHIRLWIND_OPTION_DECLINE)
            if can_pay
            else (WHIRLWIND_OPTION_DECLINE,)
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{WHIRLWIND_DENIAL_NAME}: {target_controller}, pay {{{WHIRLWIND_DENIAL_TAX}}} "
                f"or {target_ref} is countered."
            ),
            choice=ScalarChoice(
                field_name="decision",
                legal_values=legal_values,
            ),
            public_context=FrozenMap(
                {
                    "card_name": WHIRLWIND_DENIAL_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_stack_ref": target_ref,
                    "target_controller": target_controller,
                    "cost_generic": WHIRLWIND_DENIAL_TAX,
                    "can_pay": can_pay,
                    "remaining_count": len(remaining),
                }
            ),
        )
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        cont["remaining_refs"] = remaining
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
        remaining = _remaining_stack_refs(host_or_query, controller, source_ref, effect)
        if not remaining:
            return SemanticChoiceCompletion(intents=())
        target_ref = remaining[0]
        target_item = _stack_item_by_ref(host_or_query, target_ref)
        target_controller = str(getattr(target_item, "controller", "") or "") if target_item is not None else ""
        decision = _extract_single_value(response, "decision")
        can_pay = can_pay_generic_mana(host_or_query, target_controller, WHIRLWIND_DENIAL_TAX)
        if decision == WHIRLWIND_OPTION_PAY and not can_pay:
            raise SemanticChoiceError(
                f"{target_controller} cannot pay {{{WHIRLWIND_DENIAL_TAX}}} for Whirlwind Denial"
            )
        if decision not in (WHIRLWIND_OPTION_PAY, WHIRLWIND_OPTION_DECLINE):
            raise SemanticChoiceError(f"Illegal Whirlwind Denial decision: {decision}")

        intent = WhirlwindDenialItemIntent(
            controller=controller,
            source_ref=source_ref,
            target_stack_ref=target_ref,
            target_controller=target_controller,
            paid=(decision == WHIRLWIND_OPTION_PAY),
            tax=WHIRLWIND_DENIAL_TAX,
        )
        tail = remaining[1:]
        prepend: tuple[Any, ...] = ()
        if tail:
            prepend = (
                FrozenMap(
                    {
                        "op": WHIRLWIND_DENIAL_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "remaining_refs": tail,
                    }
                ),
            )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=prepend)


@dataclass(frozen=True)
class FlameSpillChoiceHandler:
    handler_id: str = FLAME_SPILL_HANDLER_ID
    operation: str = FLAME_SPILL_OP
    capability: str = FLAME_SPILL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.4a", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (FLAME_SPILL_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        creatures = legal_battlefield_creatures(host_or_query)
        if not creatures:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creature_target"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{FLAME_SPILL_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=creatures,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                controller_relation="any",
            ),
            public_context=FrozenMap(
                {
                    "card_name": FLAME_SPILL_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "damage": FLAME_SPILL_DAMAGE,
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
        legal = set(legal_battlefield_creatures(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal target creature for Flame Spill: {target_ref}")
        intent = FlameSpillIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            damage=FLAME_SPILL_DAMAGE,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_11_CHOICE_HANDLERS: tuple[Any, ...] = (
    WhirlwindDenialChoiceHandler(),
    FlameSpillChoiceHandler(),
)


# === p2_b6_26_choices ===
def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "option", "mode"):
            if key in response:
                val = response[key]
                if isinstance(val, str):
                    return val
    raise SemanticChoiceError(
        f"Unsupported scalar response for {field_name}: {type(response).__name__}"
    )


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str) and response:
        return response
    if isinstance(response, (list, tuple)):
        if len(response) == 1 and isinstance(response[0], str) and response[0]:
            return response[0]
        raise SemanticChoiceError(
            f"Expected exactly 1 ref for {field_name}, got {len(response)}"
        )
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "object_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported single-ref response for {field_name}: {type(response).__name__}"
    )


def _extract_multi_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        out: list[str] = []
        for entry in response:
            if not isinstance(entry, str) or not entry:
                raise SemanticChoiceError(
                    f"Non-string ref in {field_name}: {entry!r}"
                )
            out.append(entry)
        return tuple(out)
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_refs",
            "kept_refs",
            "object_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_multi_refs(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported multi-ref response for {field_name}: {type(response).__name__}"
    )


def _decode_choices_by_player(raw: Any) -> dict[str, tuple[str, ...]]:
    out: dict[str, tuple[str, ...]] = {}
    if isinstance(raw, Mapping):
        for seat, refs in raw.items():
            if isinstance(refs, (list, tuple)):
                out[str(seat)] = tuple(str(r) for r in refs)
    return out


def _encode_choices_by_player(choices: Mapping[str, tuple[str, ...]]) -> dict[str, list[str]]:
    return {str(seat): list(refs) for seat, refs in choices.items()}


@dataclass(frozen=True)
class CorporealProjectionChoiceHandler:
    handler_id: str = CORPOREAL_PROJECTION_HANDLER_ID
    operation: str = CORPOREAL_PROJECTION_OP
    capability: str = CORPOREAL_PROJECTION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1", "CR 608.2b", "CR 702.96a", "CR 702.116a")
    capability_dependencies: tuple[str, ...] = (CORPOREAL_PROJECTION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        ctx = getattr(item, "context", None) or {}
        overloaded = effect.get("overloaded", ctx.get("overloaded", None))

        controlled = legal_controlled_creatures(host_or_query, controller)
        if not controlled:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_controlled_creatures"),
                continuation_effect=FrozenMap({}),
            )

        if overloaded is True:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="overload_already_chosen"),
                continuation_effect=FrozenMap(
                    {
                        **dict(effect),
                        "controller": controller,
                        "source_ref": source_ref,
                        "overloaded": True,
                    }
                ),
            )

        if overloaded is False:
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{CORPOREAL_PROJECTION_NAME}: Choose target creature "
                        "you control to gain myriad until end of turn."
                    ),
                    choice=ObjectChoice(
                        field_name="target_creature_ref",
                        legal_refs=controlled,
                        zones=("battlefield",),
                        minimum=1,
                        maximum=min(1, len(controlled)),
                        controller_relation="self",
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": CORPOREAL_PROJECTION_NAME,
                            "capability": self.capability,
                            "controller": controller,
                            "source_ref": source_ref,
                            "overloaded": False,
                        }
                    ),
                ),
                continuation_effect=FrozenMap(
                    {
                        **dict(effect),
                        "op": CORPOREAL_PROJECTION_TARGET_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "overloaded": False,
                    }
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{CORPOREAL_PROJECTION_NAME}: Cast normally (target creature "
                "you control) or overloaded (each creature you control)?"
            ),
            choice=ScalarChoice(
                field_name="cast_mode",
                legal_values=(
                    CORPOREAL_PROJECTION_MODE_NORMAL,
                    CORPOREAL_PROJECTION_MODE_OVERLOAD,
                ),
            ),
            public_context=FrozenMap(
                {
                    "card_name": CORPOREAL_PROJECTION_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "controlled_count": len(controlled),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {**dict(effect), "controller": controller, "source_ref": source_ref}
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
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        turn_seq = _current_turn_sequence(host_or_query)

        if isinstance(request.choice, ObjectChoice):
            target_ref = _extract_single_ref(response, "target_creature_ref")
            legal = set(legal_controlled_creatures(host_or_query, controller))
            if target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target creature for Corporeal Projection: {target_ref!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    CorporealProjectionIntent(
                        controller=controller,
                        source_ref=source_ref,
                        overloaded=False,
                        target_creature_refs=(target_ref,),
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        mode = _extract_scalar(response, "cast_mode")
        if mode == CORPOREAL_PROJECTION_MODE_OVERLOAD:
            controlled = legal_controlled_creatures(host_or_query, controller)
            return SemanticChoiceCompletion(
                intents=(
                    CorporealProjectionIntent(
                        controller=controller,
                        source_ref=source_ref,
                        overloaded=True,
                        target_creature_refs=controlled,
                        turn_sequence=turn_seq,
                    ),
                ),
            )
        if mode == CORPOREAL_PROJECTION_MODE_NORMAL:
            return SemanticChoiceCompletion(
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": CORPOREAL_PROJECTION_TARGET_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "overloaded": False,
                        }
                    ),
                ),
            )
        raise SemanticChoiceError(
            f"Illegal cast_mode for Corporeal Projection: {mode!r}"
        )


@dataclass(frozen=True)
class CorporealProjectionTargetChoiceHandler:
    handler_id: str = CORPOREAL_PROJECTION_TARGET_HANDLER_ID
    operation: str = CORPOREAL_PROJECTION_TARGET_OP
    capability: str = CORPOREAL_PROJECTION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1", "CR 608.2b", "CR 702.116a")
    capability_dependencies: tuple[str, ...] = (CORPOREAL_PROJECTION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        controlled = legal_controlled_creatures(host_or_query, controller)
        if not controlled:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_controlled_creatures"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{CORPOREAL_PROJECTION_NAME}: Choose target creature "
                "you control to gain myriad until end of turn."
            ),
            choice=ObjectChoice(
                field_name="target_creature_ref",
                legal_refs=controlled,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(controlled)),
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": CORPOREAL_PROJECTION_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "overloaded": False,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "controller": controller,
                    "source_ref": source_ref,
                    "overloaded": False,
                }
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
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = _extract_single_ref(response, "target_creature_ref")
        legal = set(legal_controlled_creatures(host_or_query, controller))
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target creature for Corporeal Projection: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                CorporealProjectionIntent(
                    controller=controller,
                    source_ref=source_ref,
                    overloaded=False,
                    target_creature_refs=(target_ref,),
                    turn_sequence=_current_turn_sequence(host_or_query),
                ),
            ),
        )


@dataclass(frozen=True)
class CovetousElegyChoiceHandler:
    handler_id: str = COVETOUS_ELEGY_HANDLER_ID
    operation: str = COVETOUS_ELEGY_OP
    capability: str = COVETOUS_ELEGY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 101.4",
        "CR 111.10a",
        "CR 608.2f",
        "CR 701.17a",
    )
    capability_dependencies: tuple[str, ...] = (COVETOUS_ELEGY_CAPABILITY,)

    def _remaining_players(
        self,
        host_or_query: Any,
        controller: str,
        chosen_by_player: Mapping[str, tuple[str, ...]],
    ) -> tuple[str, ...]:
        ordered = _ordered_in_game_players(host_or_query, controller)
        return tuple(seat for seat in ordered if seat not in chosen_by_player)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        chosen_by_player = _decode_choices_by_player(effect.get("choices_by_player"))
        remaining = list(
            self._remaining_players(host_or_query, controller, chosen_by_player)
        )

        # Skip players with zero creatures automatically.
        while remaining:
            seat = remaining[0]
            controlled = legal_controlled_creatures(host_or_query, seat)
            if controlled:
                max_keep = min(COVETOUS_ELEGY_KEEP_MAX, len(controlled))
                request = SemanticChoiceRequest(
                    prompt=(
                        f"{COVETOUS_ELEGY_NAME}: {seat}, choose up to "
                        f"{COVETOUS_ELEGY_KEEP_MAX} creatures you control to keep "
                        "(the rest will be sacrificed)."
                    ),
                    choice=ObjectChoice(
                        field_name="kept_creature_refs",
                        legal_refs=controlled,
                        zones=("battlefield",),
                        minimum=0,
                        maximum=max_keep,
                        controller_relation="self",
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": COVETOUS_ELEGY_NAME,
                            "capability": self.capability,
                            "controller": controller,
                            "source_ref": source_ref,
                            "choosing_player": seat,
                            "remaining_players": tuple(remaining),
                            "max_keep": max_keep,
                        }
                    ),
                )
                return SemanticChoicePreparation(
                    request=request,
                    continuation_effect=FrozenMap(
                        {
                            "op": COVETOUS_ELEGY_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "choosing_player": seat,
                            "choices_by_player": _encode_choices_by_player(
                                chosen_by_player
                            ),
                        }
                    ),
                )
            chosen_by_player[seat] = ()
            remaining.pop(0)

        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="no_players_with_creatures"),
            continuation_effect=FrozenMap(
                {
                    "op": COVETOUS_ELEGY_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "choices_by_player": _encode_choices_by_player(chosen_by_player),
                }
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
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        choosing_player = str(
            effect.get("choosing_player")
            or request.public_context.get("choosing_player")
            or ""
        )
        if not choosing_player:
            raise SemanticChoiceError("Missing choosing_player for Covetous Elegy")

        controlled = set(legal_controlled_creatures(host_or_query, choosing_player))
        raw_kept = _extract_multi_refs(response, "kept_creature_refs")
        if len(raw_kept) > COVETOUS_ELEGY_KEEP_MAX:
            raise SemanticChoiceError(
                f"Too many creatures chosen for Covetous Elegy: {len(raw_kept)} > {COVETOUS_ELEGY_KEEP_MAX}"
            )
        if len(set(raw_kept)) != len(raw_kept):
            raise SemanticChoiceError(
                f"Duplicate creature ref chosen for Covetous Elegy: {raw_kept!r}"
            )
        for ref in raw_kept:
            if ref not in controlled:
                raise SemanticChoiceError(
                    f"Illegal creature chosen by {choosing_player} for Covetous Elegy: {ref!r}"
                )

        chosen_by_player = _decode_choices_by_player(effect.get("choices_by_player"))
        chosen_by_player[choosing_player] = raw_kept

        remaining = list(
            self._remaining_players(host_or_query, controller, chosen_by_player)
        )
        while remaining:
            next_seat = remaining[0]
            if legal_controlled_creatures(host_or_query, next_seat):
                return SemanticChoiceCompletion(
                    prepend_effects=(
                        FrozenMap(
                            {
                                "op": COVETOUS_ELEGY_OP,
                                "controller": controller,
                                "source_ref": source_ref,
                                "choices_by_player": _encode_choices_by_player(
                                    chosen_by_player
                                ),
                            }
                        ),
                    ),
                )
            chosen_by_player[next_seat] = ()
            remaining.pop(0)

        kept_tuple = tuple(
            (seat, tuple(refs)) for seat, refs in chosen_by_player.items()
        )
        return SemanticChoiceCompletion(
            intents=(
                CovetousElegyIntent(
                    controller=controller,
                    source_ref=source_ref,
                    kept_by_player=kept_tuple,
                    turn_sequence=_current_turn_sequence(host_or_query),
                ),
            ),
        )


P2_B6_26_CHOICE_HANDLERS = (
    CorporealProjectionChoiceHandler(),
    CorporealProjectionTargetChoiceHandler(),
    CovetousElegyChoiceHandler(),
)
