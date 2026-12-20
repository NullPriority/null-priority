"""Consolidated P2 Stage B choices module: draw_library_07_choices.

Bundles: p2_b4_03_choices, p2_b6_05_choices, p2_b6_58_choices, p2_b7_06_choices, p2_b7_34_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.draw_library_03_runtime import (
    HAUNTING_IMITATION_CAPABILITY,
    HAUNTING_IMITATION_HANDLER_ID,
    HAUNTING_IMITATION_NAME,
    HAUNTING_IMITATION_OP,
    IMPOSING_GRANDEUR_CAPABILITY,
    IMPOSING_GRANDEUR_HANDLER_ID,
    IMPOSING_GRANDEUR_NAME,
    IMPOSING_GRANDEUR_OP,
    HauntingImitationIntent,
    ImposingGrandeurIntent,
    _active_seats_in_apnap_order,
    greatest_owned_commander_mv,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.draw_library_play_stolen_runtime import (
    PLAY_WITH_FIRE_CAPABILITY,
    PLAY_WITH_FIRE_DAMAGE,
    PLAY_WITH_FIRE_HANDLER_ID,
    PLAY_WITH_FIRE_NAME,
    PLAY_WITH_FIRE_OP,
    PLAY_WITH_FIRE_SCRY_HANDLER_ID,
    PLAY_WITH_FIRE_SCRY_OP,
    PLAYER_TARGET_PREFIX,
    SCRY_BOTTOM,
    SCRY_TOP,
    STOLEN_VITALITY_CAPABILITY,
    STOLEN_VITALITY_HANDLER_ID,
    STOLEN_VITALITY_NAME,
    STOLEN_VITALITY_OP,
    PlayWithFireIntent,
    PlayWithFireScryIntent,
    StolenVitalityIntent,
    can_scry_after_damage,
    legal_any_targets,
    legal_creatures,
    library_top_ref,
    parse_any_target,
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
from ..semantic_runtime.draw_library_09_runtime import (
    CASE_THE_JOINT_CAPABILITY,
    CASE_THE_JOINT_DRAW_COUNT,
    CASE_THE_JOINT_HANDLER_ID,
    CASE_THE_JOINT_NAME,
    CASE_THE_JOINT_OP,
    DEATHBONNET_BACK_FACE,
    DEATHBONNET_FRONT_FACE,
    DEATHBONNET_HULK_CAPABILITY,
    DEATHBONNET_HULK_HANDLER_ID,
    DEATHBONNET_HULK_OP,
    DEATHBONNET_SPROUT_CAPABILITY,
    DEATHBONNET_SPROUT_HANDLER_ID,
    DEATHBONNET_SPROUT_OP,
    CaseTheJointIntent,
    DeathbonnetHulkUpkeepIntent,
    DeathbonnetSproutUpkeepIntent,
    _graveyard_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.draw_library_02_runtime import (
    AEGAR_CAPABILITY,
    AEGAR_HANDLER_ID,
    AEGAR_NAME,
    AEGAR_OP,
    ARCANE_INVESTIGATOR_BRANCH_DRAW,
    ARCANE_INVESTIGATOR_CAPABILITY,
    ARCANE_INVESTIGATOR_HANDLER_ID,
    ARCANE_INVESTIGATOR_NAME,
    ARCANE_INVESTIGATOR_OP,
    AegarExcessDamageDrawIntent,
    ArcaneInvestigatorIntent,
    aegar_should_trigger,
    arcane_investigator_branch,
    arcane_investigator_roll,
    arcane_investigator_top_refs,
)
from ..semantic_runtime.draw_library_10_runtime import (
    INVENT_CAPABILITY,
    INVENT_FACE_NAME,
    INVENT_HANDLER_ID,
    INVENT_OP,
    INVERT_CAPABILITY,
    INVERT_FACE_NAME,
    INVERT_HANDLER_ID,
    INVERT_OP,
    RAKDOS_ROUSTABOUT_CAPABILITY,
    RAKDOS_ROUSTABOUT_HANDLER_ID,
    RAKDOS_ROUSTABOUT_NAME,
    RAKDOS_ROUSTABOUT_OP,
    InventIntent,
    InvertIntent,
    RakdosRoustaboutBlockedIntent,
    _resolve_combat_defender,
    is_valid_invent_selection,
    legal_creature_target_refs,
    legal_invent_library_refs,
)


# === p2_b4_03_choices ===
# ---------------------------------------------------------------------------
# 1. Haunting Imitation
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HauntingImitationChoiceHandler:
    operation: str = HAUNTING_IMITATION_OP
    handler_id: str = HAUNTING_IMITATION_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.reveal_top_copy_spirit_or_return"
    rule_references: tuple[str, ...] = ("111.10", "608.2", "707.9")
    capability_dependencies: tuple[str, ...] = (HAUNTING_IMITATION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_03_version",
        "_actor",
        "_stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "controller",
    )
    mutation_path: tuple[str, ...] = ("zones.battlefield", "zones.hand")
    replay_fixture: str = "haunting-imitation-resolve"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_123",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_03_version") != 1:
            raise SemanticChoiceError("Haunting Imitation effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Haunting Imitation requires a valid actor")
        stack_ref = effect.get("_stack_ref")
        if type(stack_ref) is not str or not stack_ref:
            raise SemanticChoiceError("Haunting Imitation requires a valid stack_ref")

        return AutoContinue(
            reason=f"{HAUNTING_IMITATION_NAME}: reveal top cards and create Spirit token copies or return to hand",
            prepend_effects=(
                FrozenMap(
                    {
                        "op": HAUNTING_IMITATION_OP,
                        "p2_b4_03_version": 1,
                        "_actor": actor,
                        "_stack_ref": stack_ref,
                        "_execute": True,
                    }
                ),
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Haunting Imitation does not accept interactive choice responses")


# ---------------------------------------------------------------------------
# 2. Imposing Grandeur
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ImposingGrandeurChoiceHandler:
    operation: str = IMPOSING_GRANDEUR_OP
    handler_id: str = IMPOSING_GRANDEUR_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.each_player_may_discard_draw_commander_mv"
    rule_references: tuple[str, ...] = ("101.4", "121.1", "608.2", "903.3")
    capability_dependencies: tuple[str, ...] = (IMPOSING_GRANDEUR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_03_version",
        "_actor",
        "_stack_ref",
        "_current_player",
        "_remaining_players",
        "_choosing_players",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "controller",
        "player",
        "commander_mv",
        "remaining_players",
        "choosing_players",
    )
    mutation_path: tuple[str, ...] = ("zones.hand", "zones.graveyard", "zones.library")
    replay_fixture: str = "imposing-grandeur-resolve"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_123",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_03_version") != 1:
            raise SemanticChoiceError("Imposing Grandeur effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Imposing Grandeur requires a valid actor")
        stack_ref = effect.get("_stack_ref")
        if type(stack_ref) is not str or not stack_ref:
            raise SemanticChoiceError("Imposing Grandeur requires a valid stack_ref")

        if "_remaining_players" in effect and effect.get("_remaining_players") is not None:
            players = tuple(effect["_remaining_players"])
        else:
            state = getattr(context, "state", context)
            active_player = getattr(state, "active_player", None) or actor
            players = _active_seats_in_apnap_order(context, active_player)

        choosing = tuple(effect.get("_choosing_players") or ())

        if not players:
            return AutoContinue(
                reason=f"{IMPOSING_GRANDEUR_NAME}: no remaining players to choose",
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": IMPOSING_GRANDEUR_OP,
                            "p2_b4_03_version": 1,
                            "_actor": actor,
                            "_stack_ref": stack_ref,
                            "_choosing_players": list(choosing),
                            "_execute": True,
                        }
                    ),
                ),
            )

        current_player = players[0]
        remaining = players[1:]
        commander_mv = greatest_owned_commander_mv(context, current_player)

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_stack_ref": stack_ref,
                "_current_player": current_player,
                "_remaining_players": list(remaining),
                "_choosing_players": list(choosing),
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{IMPOSING_GRANDEUR_NAME}: {current_player}, discard your hand and draw "
                    f"{commander_mv} card(s)?"
                ),
                choice=ScalarChoice(
                    field_name="discard_and_draw",
                    legal_values=("yes", "no"),
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": IMPOSING_GRANDEUR_NAME,
                        "controller": actor,
                        "player": current_player,
                        "commander_mv": commander_mv,
                        "remaining_players": list(remaining),
                        "choosing_players": list(choosing),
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
        if not isinstance(response, Mapping) or "discard_and_draw" not in response:
            raise SemanticChoiceError("Imposing Grandeur requires a 'discard_and_draw' response")
        decision = response["discard_and_draw"]
        if decision not in ("yes", "no"):
            raise SemanticChoiceError(
                f"Imposing Grandeur 'discard_and_draw' must be 'yes' or 'no', got {decision!r}"
            )

        actor = continuation["_actor"]
        stack_ref = continuation["_stack_ref"]
        current_player = continuation["_current_player"]
        remaining = tuple(continuation.get("_remaining_players") or ())
        choosing = list(continuation.get("_choosing_players") or ())
        if decision == "yes":
            choosing.append(current_player)
        choosing_tuple = tuple(choosing)

        if remaining:
            next_effect = FrozenMap(
                {
                    "op": IMPOSING_GRANDEUR_OP,
                    "p2_b4_03_version": 1,
                    "_actor": actor,
                    "_stack_ref": stack_ref,
                    "_remaining_players": list(remaining),
                    "_choosing_players": list(choosing_tuple),
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        intent = ImposingGrandeurIntent(
            actor=actor,
            stack_ref=stack_ref,
            choosing_players=choosing_tuple,
            reason=f"{IMPOSING_GRANDEUR_NAME} resolved",
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B4_03_CHOICE_HANDLERS: tuple[Any, ...] = (
    HauntingImitationChoiceHandler(),
    ImposingGrandeurChoiceHandler(),
)


# === p2_b6_05_choices ===
def _extract_single_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "target",
            "object_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "position",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_single_value(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-value response: {type(response).__name__}")


@dataclass(frozen=True)
class PlayWithFireChoiceHandler:
    handler_id: str = PLAY_WITH_FIRE_HANDLER_ID
    operation: str = PLAY_WITH_FIRE_OP
    capability: str = PLAY_WITH_FIRE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.4", "CR 120.3", "CR 608.2b", "CR 701.18")
    capability_dependencies: tuple[str, ...] = (PLAY_WITH_FIRE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = legal_any_targets(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{PLAY_WITH_FIRE_NAME}: Choose any target to deal 2 damage.",
            choice=ScalarChoice(
                field_name="target",
                legal_values=targets,
            ),
            public_context=FrozenMap(
                {
                    "card_name": PLAY_WITH_FIRE_NAME,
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
        raw_target = _extract_single_value(response, "target")
        legal = set(legal_any_targets(host_or_query))
        target_kind, target_id = parse_any_target(host_or_query, raw_target)
        if raw_target not in legal and f"{PLAYER_TARGET_PREFIX}{target_id}" not in legal:
            raise SemanticChoiceError(f"Illegal Play with Fire target: {raw_target}")

        damage = int(effect.get("damage", PLAY_WITH_FIRE_DAMAGE))
        intent = PlayWithFireIntent(
            controller=controller,
            source_ref=source_ref,
            target_kind=target_kind,
            target_id=target_id,
            damage=damage,
        )

        if can_scry_after_damage(host_or_query, controller, target_kind, damage):
            top_ref = library_top_ref(host_or_query, controller) or ""
            scry_effect = FrozenMap(
                {
                    "op": PLAY_WITH_FIRE_SCRY_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "card_ref": top_ref,
                }
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=(scry_effect,))
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class PlayWithFireScryChoiceHandler:
    handler_id: str = PLAY_WITH_FIRE_SCRY_HANDLER_ID
    operation: str = PLAY_WITH_FIRE_SCRY_OP
    capability: str = PLAY_WITH_FIRE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.18",)
    capability_dependencies: tuple[str, ...] = (PLAY_WITH_FIRE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        top_ref = library_top_ref(host_or_query, controller)
        if not top_ref:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="empty_library"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{PLAY_WITH_FIRE_NAME}: Scry 1 — keep top card on top or put it on the bottom?",
            choice=ScalarChoice(
                field_name="position",
                legal_values=(SCRY_TOP, SCRY_BOTTOM),
            ),
            public_context=FrozenMap(
                {
                    "card_name": PLAY_WITH_FIRE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "scry_count": 1,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap({**dict(effect), "card_ref": top_ref}),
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
        card_ref = str(effect.get("card_ref") or library_top_ref(host_or_query, controller) or "")
        position = _extract_single_value(response, "position").strip().lower()
        if position not in (SCRY_TOP, SCRY_BOTTOM):
            raise SemanticChoiceError(f"Illegal scry position for Play with Fire: {position}")
        intent = PlayWithFireScryIntent(
            controller=controller,
            source_ref=source_ref,
            card_ref=card_ref,
            position=position,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class StolenVitalityChoiceHandler:
    handler_id: str = STOLEN_VITALITY_HANDLER_ID
    operation: str = STOLEN_VITALITY_OP
    capability: str = STOLEN_VITALITY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1a", "CR 608.2b", "CR 613.1f", "CR 613.4c", "CR 702.7", "CR 702.19")
    capability_dependencies: tuple[str, ...] = (STOLEN_VITALITY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        refs = legal_creatures(host_or_query)
        if not refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creatures"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{STOLEN_VITALITY_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": STOLEN_VITALITY_NAME,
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
        legal = set(legal_creatures(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal target creature for Stolen Vitality: {target_ref}")
        intent = StolenVitalityIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_05_CHOICE_HANDLERS: tuple[Any, ...] = (
    PlayWithFireChoiceHandler(),
    PlayWithFireScryChoiceHandler(),
    StolenVitalityChoiceHandler(),
)


# === p2_b6_58_choices ===
def _extract_optional_ref(response: Any, field_name: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        if response.lower() in ("", "none", "decline"):
            return ""
        return response
    if isinstance(response, (list, tuple)):
        if not response:
            return ""
        if len(response) > 1 or not isinstance(response[0], str):
            raise SemanticChoiceError(
                f"Expected at most one ref string for '{field_name}'"
            )
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return ""
    raise SemanticChoiceError(
        f"Expected optional ref response for '{field_name}', got {type(response).__name__}"
    )


class CaseTheJointChoiceHandler:
    handler_id: str = CASE_THE_JOINT_HANDLER_ID
    operation: str = CASE_THE_JOINT_OP
    capability: str = CASE_THE_JOINT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 401.2",
        "CR 401.3",
        "CR 608.2",
        "CR 701.16",
    )
    capability_dependencies: tuple[str, ...] = (CASE_THE_JOINT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        intent = CaseTheJointIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            draw_count=CASE_THE_JOINT_DRAW_COUNT,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="case_the_joint_auto_resolve"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(intent,),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        return SemanticChoiceCompletion(
            intents=(
                CaseTheJointIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    draw_count=CASE_THE_JOINT_DRAW_COUNT,
                ),
            ),
            prepend_effects=(),
        )


class DeathbonnetSproutUpkeepHandler:
    handler_id: str = DEATHBONNET_SPROUT_HANDLER_ID
    operation: str = DEATHBONNET_SPROUT_OP
    capability: str = DEATHBONNET_SPROUT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 400.7",
        "CR 503.1",
        "CR 603.1",
        "CR 701.13",
        "CR 701.28",
        "CR 712.14",
    )
    capability_dependencies: tuple[str, ...] = (DEATHBONNET_SPROUT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        intent = DeathbonnetSproutUpkeepIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="deathbonnet_sprout_upkeep_auto_resolve"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(intent,),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        return SemanticChoiceCompletion(
            intents=(
                DeathbonnetSproutUpkeepIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                ),
            ),
            prepend_effects=(),
        )


class DeathbonnetHulkUpkeepHandler:
    handler_id: str = DEATHBONNET_HULK_HANDLER_ID
    operation: str = DEATHBONNET_HULK_OP
    capability: str = DEATHBONNET_HULK_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 122.1a",
        "CR 400.7",
        "CR 503.1",
        "CR 603.1",
        "CR 608.2h",
        "CR 701.10",
    )
    capability_dependencies: tuple[str, ...] = (DEATHBONNET_HULK_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        legal_refs = _graveyard_refs(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_cards_in_graveyards"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    DeathbonnetHulkUpkeepIntent(
                        controller=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        target_ref="",
                    ),
                ),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{DEATHBONNET_BACK_FACE}: You may exile a card from a graveyard. "
                "If a creature card is exiled this way, put a +1/+1 counter on this creature."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("graveyard",),
                minimum=0,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": DEATHBONNET_BACK_FACE,
                    "front_face": DEATHBONNET_FRONT_FACE,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap({}),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        chosen_ref = _extract_optional_ref(response, "target_ref")
        if chosen_ref:
            legal_refs = _graveyard_refs(host_or_query)
            if chosen_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Chosen card ref {chosen_ref!r} is not in any graveyard"
                )
        return SemanticChoiceCompletion(
            intents=(
                DeathbonnetHulkUpkeepIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    target_ref=chosen_ref,
                ),
            ),
            prepend_effects=(),
        )


P2_B6_58_CHOICE_HANDLERS: tuple[Any, ...] = (
    CaseTheJointChoiceHandler(),
    DeathbonnetSproutUpkeepHandler(),
    DeathbonnetHulkUpkeepHandler(),
)


# === p2_b7_06_choices ===
def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{field_name}', got {response!r}"
    )


def _extract_bottom_order(response: Any, fallback: tuple[str, ...]) -> tuple[str, ...]:
    if isinstance(response, Mapping):
        raw = response.get("bottom_order")
        if isinstance(raw, (list, tuple)) and all(isinstance(r, str) for r in raw):
            return tuple(raw)
    return fallback


@dataclass(frozen=True)
class AegarTheFreezingFlameChoiceHandler:
    handler_id: str = AEGAR_HANDLER_ID
    operation: str = AEGAR_OP
    capability: str = AEGAR_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 120.3",
        "CR 120.4a",
        "CR 121.1",
        "CR 603.2",
        "CR 603.4",
    )
    capability_dependencies: tuple[str, ...] = (AEGAR_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        victim_ref = str(effect.get("victim_ref") or "")
        excess_amount = int(effect.get("excess_amount", 0) or 0)

        if "qualifying_damage" in effect:
            qualifying = bool(effect["qualifying_damage"])
        elif victim_ref:
            qualifying = aegar_should_trigger(
                host_or_query,
                controller,
                victim_ref,
                victim_controller=effect.get("victim_controller"),
                victim_types=tuple(effect.get("victim_types") or ()),
                excess_amount=excess_amount,
                damage_source_ref=str(effect.get("damage_source_ref") or ""),
                damage_source_controller=str(effect.get("damage_source_controller") or ""),
                damage_source_is_spell=bool(effect.get("damage_source_is_spell", False)),
                damage_source_subtypes=tuple(effect.get("damage_source_subtypes") or ()),
            )
        else:
            qualifying = True

        intent = AegarExcessDamageDrawIntent(
            controller=controller,
            source_ref=source_ref,
            victim_ref=victim_ref,
            excess_amount=excess_amount,
            qualifying_damage=qualifying,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason="aegar_draw_card" if qualifying else "aegar_intervening_if_not_met"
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
            f"{AEGAR_NAME} has no interactive choice to complete"
        )


@dataclass(frozen=True)
class ArcaneInvestigatorChoiceHandler:
    handler_id: str = ARCANE_INVESTIGATOR_HANDLER_ID
    operation: str = ARCANE_INVESTIGATOR_OP
    capability: str = ARCANE_INVESTIGATOR_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 401.4",
        "CR 602.2",
        "CR 701.16",
        "CR 706.1",
        "CR 706.2",
    )
    capability_dependencies: tuple[str, ...] = (ARCANE_INVESTIGATOR_CAPABILITY,)

    def _resolve_roll(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        controller: str,
        source_ref: str,
    ) -> int:
        override = effect.get("d20_roll_override")
        if override is None:
            item_ctx = getattr(item, "context", None)
            if isinstance(item_ctx, Mapping):
                override = item_ctx.get("d20_roll_override")
        if override is not None:
            if type(override) is not int or not (1 <= override <= 20):
                raise SemanticChoiceError(
                    f"{ARCANE_INVESTIGATOR_NAME} d20_roll_override must be int in 1..20, got {override!r}"
                )
            return override
        stack_ref = str(getattr(item, "ref", "") or "")
        occ = arcane_investigator_roll(
            host_or_query,
            actor=controller,
            source_ref=source_ref,
            stack_ref=stack_ref,
        )
        return int(occ.results[0])

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        roll = self._resolve_roll(host_or_query, item, effect, controller, source_ref)
        branch = arcane_investigator_branch(roll)

        if branch == ARCANE_INVESTIGATOR_BRANCH_DRAW:
            intent = ArcaneInvestigatorIntent(
                controller=controller,
                source_ref=source_ref,
                d20_roll=roll,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="rolled_1_9_draw_card"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        top_refs = arcane_investigator_top_refs(host_or_query, controller, count=3)
        if not top_refs:
            intent = ArcaneInvestigatorIntent(
                controller=controller,
                source_ref=source_ref,
                d20_roll=roll,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="rolled_10_20_library_empty"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["_d20_roll"] = roll
        continuation["_looked_refs"] = top_refs

        # Hidden information: public_context omits looked-at card identities/refs (CR 401.4).
        request = SemanticChoiceRequest(
            prompt=(
                f"{ARCANE_INVESTIGATOR_NAME}: Rolled {roll} (10–20). "
                "Look at the top three cards of your library and choose one to put into your hand; "
                "the rest go on the bottom of your library in any order."
            ),
            choice=ObjectChoice(
                field_name="chosen_hand_ref",
                zones=("library",),
                legal_refs=top_refs,
                minimum=1,
                maximum=min(1, len(top_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ARCANE_INVESTIGATOR_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "d20_roll": roll,
                    "looked_count": len(top_refs),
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
        roll = int(effect.get("_d20_roll", 10))
        chosen_hand_ref = _extract_single_ref(response, "chosen_hand_ref")
        if chosen_hand_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal card choice for {ARCANE_INVESTIGATOR_NAME}: {chosen_hand_ref!r}"
            )
        remaining = tuple(r for r in request.choice.legal_refs if r != chosen_hand_ref)
        bottom_order = _extract_bottom_order(response, remaining)
        return SemanticChoiceCompletion(
            intents=(
                ArcaneInvestigatorIntent(
                    controller=controller,
                    source_ref=source_ref,
                    d20_roll=roll,
                    chosen_hand_ref=chosen_hand_ref,
                    bottom_order=bottom_order,
                ),
            ),
        )


P2_B7_06_CHOICE_HANDLERS = (
    AegarTheFreezingFlameChoiceHandler(),
    ArcaneInvestigatorChoiceHandler(),
)


# === p2_b7_34_choices ===
def _extract_selected_refs(response: Any, field_name: str, label: str) -> tuple[str, ...]:
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError(f"Expected list of refs for '{label}', got {response!r}")
        return tuple(response)
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "value", "choice"):
            if key in response:
                return _extract_selected_refs(response[key], field_name, label)
    raise SemanticChoiceError(f"Expected ref selection for '{label}', got {response!r}")


@dataclass(frozen=True)
class InvertChoiceHandler:
    handler_id: str = INVERT_HANDLER_ID
    operation: str = INVERT_OP
    capability: str = INVERT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 608.2",
        "CR 613.4d",
        "CR 709",
    )
    capability_dependencies: tuple[str, ...] = (INVERT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_creature_target_refs(host_or_query)

        explicit_targets = effect.get("target_refs")
        if isinstance(explicit_targets, (list, tuple)):
            chosen = tuple(str(r) for r in explicit_targets if isinstance(r, str) and r)
            if len(chosen) > 2:
                raise SemanticChoiceError(f"{INVERT_FACE_NAME} allows at most 2 targets")
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="invert_explicit_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    InvertIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_refs=chosen,
                    ),
                ),
            )

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="invert_no_legal_creature_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    InvertIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_refs=(),
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["legal_refs"] = legal_refs

        request = SemanticChoiceRequest(
            prompt=f"{INVERT_FACE_NAME}: Choose up to two target creatures to switch power and toughness until end of turn.",
            choice=ObjectChoice(
                field_name="target_refs",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=0,
                maximum=min(2, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": INVERT_FACE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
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
        legal_refs = set(effect.get("legal_refs") or legal_creature_target_refs(host_or_query))
        chosen = _extract_selected_refs(response, "target_refs", INVERT_FACE_NAME)
        if len(chosen) > 2:
            raise SemanticChoiceError(f"{INVERT_FACE_NAME} allows at most 2 target creatures")
        if len(set(chosen)) != len(chosen):
            raise SemanticChoiceError(f"{INVERT_FACE_NAME} targets must be distinct")
        if any(ref not in legal_refs for ref in chosen):
            raise SemanticChoiceError(f"{INVERT_FACE_NAME} illegal target selection: {chosen!r}")
        return SemanticChoiceCompletion(
            intents=(
                InvertIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_refs=chosen,
                ),
            ),
        )


@dataclass(frozen=True)
class InventChoiceHandler:
    handler_id: str = INVENT_HANDLER_ID
    operation: str = INVENT_OP
    capability: str = INVENT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 608.2",
        "CR 701.16",
        "CR 701.19",
        "CR 701.20",
        "CR 709",
    )
    capability_dependencies: tuple[str, ...] = (INVENT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_invent_library_refs(host_or_query, controller)

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="invent_no_legal_library_cards"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    InventIntent(
                        controller=controller,
                        source_ref=source_ref,
                        selected_refs=(),
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["legal_refs"] = legal_refs

        request = SemanticChoiceRequest(
            prompt=f"{INVENT_FACE_NAME}: Search your library for an instant card and/or a sorcery card.",
            choice=ObjectChoice(
                field_name="selected_refs",
                legal_refs=legal_refs,
                zones=("library",),
                minimum=0,
                maximum=min(2, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": INVENT_FACE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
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
        legal_refs = set(effect.get("legal_refs") or legal_invent_library_refs(host_or_query, controller))
        chosen = _extract_selected_refs(response, "selected_refs", INVENT_FACE_NAME)
        if len(chosen) > 2:
            raise SemanticChoiceError(f"{INVENT_FACE_NAME} allows at most 2 cards")
        if any(ref not in legal_refs for ref in chosen):
            raise SemanticChoiceError(f"{INVENT_FACE_NAME} illegal library selection: {chosen!r}")
        if not is_valid_invent_selection(host_or_query, chosen):
            raise SemanticChoiceError(
                f"{INVENT_FACE_NAME} requires an instant card and/or a sorcery card, got {chosen!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                InventIntent(
                    controller=controller,
                    source_ref=source_ref,
                    selected_refs=chosen,
                ),
            ),
        )


@dataclass(frozen=True)
class RakdosRoustaboutBlockedChoiceHandler:
    handler_id: str = RAKDOS_ROUSTABOUT_HANDLER_ID
    operation: str = RAKDOS_ROUSTABOUT_OP
    capability: str = RAKDOS_ROUSTABOUT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 120.3",
        "CR 509.1",
        "CR 509.5g",
        "CR 603.2",
    )
    capability_dependencies: tuple[str, ...] = (RAKDOS_ROUSTABOUT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        def_player, pw_ref = _resolve_combat_defender(host_or_query, source_ref, effect)
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason=(
                    "rakdos_roustabout_damage_planeswalker"
                    if pw_ref
                    else ("rakdos_roustabout_damage_player" if def_player else "rakdos_roustabout_missing_defender")
                )
            ),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                RakdosRoustaboutBlockedIntent(
                    controller=controller,
                    source_ref=source_ref,
                    defending_player=def_player,
                    defender_planeswalker_ref=pw_ref,
                    damage=1,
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
            f"{RAKDOS_ROUSTABOUT_NAME} has no interactive choice to complete"
        )


P2_B7_34_CHOICE_HANDLERS = (
    InvertChoiceHandler(),
    InventChoiceHandler(),
    RakdosRoustaboutBlockedChoiceHandler(),
)


__all__ = [
    "HAUNTING_IMITATION_HANDLER_ID",
    "IMPOSING_GRANDEUR_HANDLER_ID",
    "P2_B4_03_CHOICE_HANDLERS",
    "HauntingImitationChoiceHandler",
    "ImposingGrandeurChoiceHandler",
    "CASE_THE_JOINT_NAME",
    "CaseTheJointChoiceHandler",
    "DeathbonnetHulkUpkeepHandler",
    "DeathbonnetSproutUpkeepHandler",
    "P2_B6_58_CHOICE_HANDLERS",
]
