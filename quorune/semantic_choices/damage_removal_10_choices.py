"""Consolidated P2 Stage B choices module: damage_removal_10_choices.

Bundles: p2_b5_45_choices, p2_b6_22_choices, p2_b7_18_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.damage_removal_combustion_joo_runtime import (
    COMBUSTION_MAN_BASE_POWER,
    COMBUSTION_MAN_CAPABILITY,
    COMBUSTION_MAN_DECIDE_HANDLER_ID,
    COMBUSTION_MAN_DECIDE_OP,
    COMBUSTION_MAN_DECISIONS,
    COMBUSTION_MAN_HANDLER_ID,
    COMBUSTION_MAN_NAME,
    COMBUSTION_MAN_OP,
    JD_SURVEIL_NONE,
    JOO_DEE_CAPABILITY,
    JOO_DEE_HANDLER_ID,
    JOO_DEE_NAME,
    JOO_DEE_OP,
    JOO_DEE_SACRIFICE_HANDLER_ID,
    JOO_DEE_SACRIFICE_OP,
    JOO_DEE_SURVEIL_CHOICES,
    CombustionManIntent,
    JooDeeSacrificeIntent,
    JooDeeSurveilCopyIntent,
    _card_by_object_id_or_ref,
    _card_controller,
    _current_turn_sequence,
    combustion_man_damage_amount,
    controller_has_library_card,
    legal_battlefield_permanent_refs,
    legal_sacrifice_refs,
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
from ..semantic_runtime.damage_removal_thunder_auditore_runtime import (
    AUDITORE_AMBUSH_BOUNCE_HANDLER_ID,
    AUDITORE_AMBUSH_BOUNCE_OP,
    AUDITORE_AMBUSH_CAPABILITY,
    AUDITORE_AMBUSH_MODE_HANDLER_ID,
    AUDITORE_AMBUSH_NAME,
    AUDITORE_AMBUSH_OP,
    AUDITORE_AMBUSH_PLAYER_HANDLER_ID,
    AUDITORE_AMBUSH_PLAYER_OP,
    AUDITORE_AMBUSH_SEARCH_HANDLER_ID,
    AUDITORE_AMBUSH_SEARCH_OP,
    AUDITORE_AMBUSH_ZONES_HANDLER_ID,
    AUDITORE_AMBUSH_ZONES_OP,
    AUDITORE_MODE_BOTH,
    AUDITORE_MODE_BOUNCE,
    AUDITORE_MODE_SEARCH,
    AUDITORE_OPTION_DECLINE,
    AUDITORE_ZONE_BOTH,
    AUDITORE_ZONE_GRAVEYARD,
    AUDITORE_ZONE_LIBRARY,
    EZIO_BLADE_OF_VENGEANCE_NAME,
    THUNDER_SALVO_CAPABILITY,
    THUNDER_SALVO_HANDLER_ID,
    THUNDER_SALVO_NAME,
    THUNDER_SALVO_OP,
    AuditoreAmbushBounceIntent,
    AuditoreAmbushSearchIntent,
    ThunderSalvoIntent,
    compute_thunder_salvo_damage,
    legal_auditore_modes,
    legal_battlefield_creatures,
    legal_ezio_candidates,
    legal_in_game_players,
)
from ..semantic_runtime.damage_removal_10_runtime import (
    BACK_FOR_MORE_CAPABILITY,
    BACK_FOR_MORE_FIGHT_HANDLER_ID,
    BACK_FOR_MORE_FIGHT_OP,
    BACK_FOR_MORE_HANDLER_ID,
    BACK_FOR_MORE_NAME,
    BACK_FOR_MORE_OP,
    TAVERN_SWINDLER_CAPABILITY,
    TAVERN_SWINDLER_HANDLER_ID,
    TAVERN_SWINDLER_NAME,
    TAVERN_SWINDLER_OP,
    BackForMoreFightIntent,
    BackForMoreIntent,
    TavernSwindlerIntent,
    legal_back_for_more_fight_refs,
    legal_back_for_more_graveyard_refs,
    tavern_swindler_flip_coin,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# === p2_b5_45_choices ===
# ---------------------------------------------------------------------------
# 1. Combustion Man — choose target permanent
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CombustionManChoiceHandler:
    operation: str = COMBUSTION_MAN_OP
    handler_id: str = COMBUSTION_MAN_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attacks_punisher"
    rule_references: tuple[str, ...] = ("115.1", "120.3", "508.1m", "603.2", "608.2", "701.7")
    capability_dependencies: tuple[str, ...] = (COMBUSTION_MAN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_45_version",
        "_actor",
        "_source_ref",
        "damage_amount",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield",)
    replay_fixture: str = "combustion_man_attack_trigger"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_45_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_45_version for {COMBUSTION_MAN_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        raw_damage = effect.get("damage_amount")
        damage_amount = (
            int(raw_damage)
            if isinstance(raw_damage, (int, float)) and not isinstance(raw_damage, bool)
            else combustion_man_damage_amount(context, source_ref)
        )
        raw_targets = effect.get("legal_target_refs")
        if raw_targets is not None:
            legal_targets = tuple(str(r) for r in raw_targets if r)
        else:
            legal_targets = legal_battlefield_permanent_refs(context)

        continuation = FrozenMap(
            {
                "op": COMBUSTION_MAN_OP,
                "p2_b5_45_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "damage_amount": damage_amount,
            }
        )

        if not legal_targets:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                auto_continue=AutoContinue(
                    reason="no_legal_permanents",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target permanent for {COMBUSTION_MAN_NAME}.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_targets,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": COMBUSTION_MAN_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "damage_amount": damage_amount,
                    "legal_target_refs": legal_targets,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_45_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_45_version for {COMBUSTION_MAN_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        raw_damage = effect.get("damage_amount")
        damage_amount = (
            int(raw_damage)
            if isinstance(raw_damage, (int, float)) and not isinstance(raw_damage, bool)
            else combustion_man_damage_amount(context, source_ref)
        )
        legal_targets = set(
            effect.get("legal_target_refs") or legal_battlefield_permanent_refs(context)
        )

        if not isinstance(response, Mapping):
            raise SemanticChoiceError(
                f"{COMBUSTION_MAN_NAME}: expected mapping response, got {type(response).__name__}"
            )

        target_ref = str(response.get("target_ref") or "")
        if not target_ref or target_ref not in legal_targets:
            raise SemanticChoiceError(
                f"{COMBUSTION_MAN_NAME}: illegal target permanent {target_ref!r}"
            )

        target_card = _card_by_object_id_or_ref(context, target_ref)
        target_controller = _card_controller(target_card) if target_card is not None else actor

        decide_effect = FrozenMap(
            {
                "op": COMBUSTION_MAN_DECIDE_OP,
                "p2_b5_45_version": 1,
                "_actor": target_controller,
                "controller": actor,
                "_source_ref": source_ref,
                "target_ref": target_ref,
                "target_controller": target_controller,
                "damage_amount": damage_amount,
            }
        )
        return SemanticChoiceCompletion(intents=(), prepend_effects=(decide_effect,))


# ---------------------------------------------------------------------------
# 2. Combustion Man — target controller decides take_damage vs destroy
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CombustionManDecideChoiceHandler:
    operation: str = COMBUSTION_MAN_DECIDE_OP
    handler_id: str = COMBUSTION_MAN_DECIDE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attacks_punisher"
    rule_references: tuple[str, ...] = ("120.3", "608.2", "701.7")
    capability_dependencies: tuple[str, ...] = (COMBUSTION_MAN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_45_version",
        "_actor",
        "controller",
        "_source_ref",
        "target_ref",
        "target_controller",
        "damage_amount",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield", "players.life")
    replay_fixture: str = "combustion_man_punisher_decision"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_45_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_45_version for {COMBUSTION_MAN_NAME} decision"
            )
        controller = str(effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        target_ref = str(effect.get("target_ref") or "")
        target_controller = str(effect.get("target_controller") or effect.get("_actor") or controller)
        raw_damage = effect.get("damage_amount")
        damage_amount = (
            int(raw_damage)
            if isinstance(raw_damage, (int, float)) and not isinstance(raw_damage, bool)
            else combustion_man_damage_amount(context, source_ref)
        )

        continuation = FrozenMap(
            {
                "op": COMBUSTION_MAN_DECIDE_OP,
                "p2_b5_45_version": 1,
                "_actor": target_controller,
                "controller": controller,
                "_source_ref": source_ref,
                "target_ref": target_ref,
                "target_controller": target_controller,
                "damage_amount": damage_amount,
            }
        )

        request = SemanticChoiceRequest(
            prompt=(
                f"{COMBUSTION_MAN_NAME}: take {damage_amount} damage to save {target_ref}, "
                "or let it be destroyed?"
            ),
            choice=ScalarChoice(
                field_name="decision",
                legal_values=COMBUSTION_MAN_DECISIONS,
            ),
            public_context=FrozenMap(
                {
                    "card_name": COMBUSTION_MAN_NAME,
                    "source_ref": source_ref,
                    "controller": controller,
                    "target_ref": target_ref,
                    "target_controller": target_controller,
                    "damage_amount": damage_amount,
                    "legal_decisions": COMBUSTION_MAN_DECISIONS,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_45_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_45_version for {COMBUSTION_MAN_NAME} decision"
            )
        controller = str(effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        target_ref = str(effect.get("target_ref") or "")
        target_controller = str(effect.get("target_controller") or effect.get("_actor") or controller)
        raw_damage = effect.get("damage_amount")
        damage_amount = (
            int(raw_damage)
            if isinstance(raw_damage, (int, float)) and not isinstance(raw_damage, bool)
            else COMBUSTION_MAN_BASE_POWER
        )
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))

        if not isinstance(response, Mapping):
            raise SemanticChoiceError(
                f"{COMBUSTION_MAN_NAME}: expected mapping response, got {type(response).__name__}"
            )

        decision = str(response.get("decision") or "")
        if decision not in COMBUSTION_MAN_DECISIONS:
            raise SemanticChoiceError(
                f"{COMBUSTION_MAN_NAME}: illegal decision {decision!r}"
            )

        intent = CombustionManIntent(
            source_ref=source_ref,
            controller=controller,
            target_ref=target_ref,
            target_controller=target_controller,
            decision=decision,
            damage_amount=damage_amount,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Joo Dee, One of Many — surveil 1 + create token copy
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class JooDeeOneOfManyChoiceHandler:
    operation: str = JOO_DEE_OP
    handler_id: str = JOO_DEE_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.surveil_copy_sacrifice"
    rule_references: tuple[str, ...] = ("307.5", "602.2", "701.17", "701.42", "707.2")
    capability_dependencies: tuple[str, ...] = (JOO_DEE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_45_version",
        "_actor",
        "_source_ref",
    )
    reads_paths: tuple[str, ...] = ("players.zones.library", "players.zones.battlefield")
    replay_fixture: str = "joo_dee_one_of_many_surveil_copy"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_45_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_45_version for {JOO_DEE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        raw_has_lib = effect.get("has_library_card")
        has_library_card = (
            bool(raw_has_lib)
            if raw_has_lib is not None
            else controller_has_library_card(context, actor)
        )

        continuation = FrozenMap(
            {
                "op": JOO_DEE_OP,
                "p2_b5_45_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
            }
        )

        sacrifice_effect = FrozenMap(
            {
                "op": JOO_DEE_SACRIFICE_OP,
                "p2_b5_45_version": 1,
                "_actor": actor,
                "controller": actor,
                "_source_ref": source_ref,
            }
        )

        if not has_library_card:
            intent = JooDeeSurveilCopyIntent(
                source_ref=source_ref,
                controller=actor,
                surveil_destination=JD_SURVEIL_NONE,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="empty_library_skip_surveil",
                    prepend_effects=(sacrifice_effect,),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Surveil 1 for {JOO_DEE_NAME}: leave top card on top or put it into your graveyard?",
            choice=ScalarChoice(
                field_name="surveil_destination",
                legal_values=JOO_DEE_SURVEIL_CHOICES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": JOO_DEE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_destinations": JOO_DEE_SURVEIL_CHOICES,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_45_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_45_version for {JOO_DEE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))

        if not isinstance(response, Mapping):
            raise SemanticChoiceError(
                f"{JOO_DEE_NAME}: expected mapping response, got {type(response).__name__}"
            )

        dest = str(response.get("surveil_destination") or "")
        if dest not in JOO_DEE_SURVEIL_CHOICES:
            raise SemanticChoiceError(
                f"{JOO_DEE_NAME}: illegal surveil_destination {dest!r}"
            )

        intent = JooDeeSurveilCopyIntent(
            source_ref=source_ref,
            controller=actor,
            surveil_destination=dest,
            turn_sequence=turn_seq,
        )
        sacrifice_effect = FrozenMap(
            {
                "op": JOO_DEE_SACRIFICE_OP,
                "p2_b5_45_version": 1,
                "_actor": actor,
                "controller": actor,
                "_source_ref": source_ref,
            }
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=(sacrifice_effect,))


# ---------------------------------------------------------------------------
# 4. Joo Dee, One of Many — sacrifice an artifact or creature
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class JooDeeSacrificeChoiceHandler:
    operation: str = JOO_DEE_SACRIFICE_OP
    handler_id: str = JOO_DEE_SACRIFICE_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.surveil_copy_sacrifice"
    rule_references: tuple[str, ...] = ("701.17",)
    capability_dependencies: tuple[str, ...] = (JOO_DEE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_45_version",
        "_actor",
        "_source_ref",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield",)
    replay_fixture: str = "joo_dee_one_of_many_sacrifice"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_45_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_45_version for {JOO_DEE_NAME} sacrifice"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        raw_refs = effect.get("legal_sacrifice_refs")
        if raw_refs is not None:
            legal_refs = tuple(str(r) for r in raw_refs if r)
        else:
            legal_refs = legal_sacrifice_refs(context, actor)

        continuation = FrozenMap(
            {
                "op": JOO_DEE_SACRIFICE_OP,
                "p2_b5_45_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
            }
        )

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                auto_continue=AutoContinue(
                    reason="no_artifact_or_creature_to_sacrifice",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Sacrifice an artifact or creature for {JOO_DEE_NAME}.",
            choice=ObjectChoice(
                field_name="sacrifice_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": JOO_DEE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_sacrifice_refs": legal_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_45_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_45_version for {JOO_DEE_NAME} sacrifice"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal_refs = set(
            effect.get("legal_sacrifice_refs") or legal_sacrifice_refs(context, actor)
        )

        if not isinstance(response, Mapping):
            raise SemanticChoiceError(
                f"{JOO_DEE_NAME}: expected mapping response, got {type(response).__name__}"
            )

        sacrifice_ref = str(response.get("sacrifice_ref") or "")
        if not sacrifice_ref or sacrifice_ref not in legal_refs:
            raise SemanticChoiceError(
                f"{JOO_DEE_NAME}: illegal sacrifice target {sacrifice_ref!r}"
            )

        intent = JooDeeSacrificeIntent(
            source_ref=source_ref,
            controller=actor,
            sacrifice_ref=sacrifice_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_45_CHOICE_HANDLERS: tuple[Any, ...] = (
    CombustionManChoiceHandler(),
    CombustionManDecideChoiceHandler(),
    JooDeeOneOfManyChoiceHandler(),
    JooDeeSacrificeChoiceHandler(),
)


# === p2_b6_22_choices ===
def _extract_single_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_creature_ref",
            "target_player",
            "selected_card_ref",
            "search_zones",
            "mode",
            "target_ref",
            "object_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_value(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-value response: {type(response).__name__}")


@dataclass(frozen=True)
class ThunderSalvoChoiceHandler:
    handler_id: str = THUNDER_SALVO_HANDLER_ID
    operation: str = THUNDER_SALVO_OP
    capability: str = THUNDER_SALVO_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.1", "CR 608.2h")
    capability_dependencies: tuple[str, ...] = (THUNDER_SALVO_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        creatures = legal_battlefield_creatures(host_or_query)
        if not creatures:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creature_target"),
                continuation_effect=FrozenMap({}),
            )
        damage = compute_thunder_salvo_damage(
            host_or_query,
            controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
        )
        request = SemanticChoiceRequest(
            prompt=f"{THUNDER_SALVO_NAME}: Choose target creature to deal {damage} damage.",
            choice=ObjectChoice(
                field_name="target_creature_ref",
                legal_refs=creatures,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(creatures)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": THUNDER_SALVO_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "damage": damage,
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
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        target_ref = _extract_single_value(response, "target_creature_ref")
        legal = set(legal_battlefield_creatures(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal Thunder Salvo target: {target_ref}")
        damage = compute_thunder_salvo_damage(
            host_or_query,
            controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
        )
        return SemanticChoiceCompletion(
            intents=(
                ThunderSalvoIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_creature_ref=target_ref,
                    damage=damage,
                ),
            )
        )


@dataclass(frozen=True)
class AuditoreAmbushModeChoiceHandler:
    handler_id: str = AUDITORE_AMBUSH_MODE_HANDLER_ID
    operation: str = AUDITORE_AMBUSH_OP
    capability: str = AUDITORE_AMBUSH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2c", "CR 700.2")
    capability_dependencies: tuple[str, ...] = (AUDITORE_AMBUSH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        modes = legal_auditore_modes(host_or_query)
        if not modes:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_modes"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{AUDITORE_AMBUSH_NAME}: Choose one or both modes.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=modes,
            ),
            public_context=FrozenMap(
                {
                    "card_name": AUDITORE_AMBUSH_NAME,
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
        mode = _extract_single_value(response, "mode")
        legal = set(legal_auditore_modes(host_or_query))
        if mode not in legal:
            raise SemanticChoiceError(f"Illegal Auditore Ambush mode: {mode}")
        prepend: list[FrozenMap] = []
        if mode in (AUDITORE_MODE_BOUNCE, AUDITORE_MODE_BOTH):
            prepend.append(
                FrozenMap(
                    {
                        "op": AUDITORE_AMBUSH_BOUNCE_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                    }
                )
            )
        if mode in (AUDITORE_MODE_SEARCH, AUDITORE_MODE_BOTH):
            prepend.append(
                FrozenMap(
                    {
                        "op": AUDITORE_AMBUSH_PLAYER_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                    }
                )
            )
        return SemanticChoiceCompletion(prepend_effects=tuple(prepend))


@dataclass(frozen=True)
class AuditoreAmbushBounceChoiceHandler:
    handler_id: str = AUDITORE_AMBUSH_BOUNCE_HANDLER_ID
    operation: str = AUDITORE_AMBUSH_BOUNCE_OP
    capability: str = AUDITORE_AMBUSH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.3", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (AUDITORE_AMBUSH_CAPABILITY,)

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
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{AUDITORE_AMBUSH_NAME}: Choose target creature to return to its owner's hand.",
            choice=ObjectChoice(
                field_name="target_creature_ref",
                legal_refs=creatures,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(creatures)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": AUDITORE_AMBUSH_NAME,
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
        target_ref = _extract_single_value(response, "target_creature_ref")
        legal = set(legal_battlefield_creatures(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal Auditore Ambush creature target: {target_ref}")
        return SemanticChoiceCompletion(
            intents=(
                AuditoreAmbushBounceIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_creature_ref=target_ref,
                ),
            )
        )


@dataclass(frozen=True)
class AuditoreAmbushPlayerChoiceHandler:
    handler_id: str = AUDITORE_AMBUSH_PLAYER_HANDLER_ID
    operation: str = AUDITORE_AMBUSH_PLAYER_OP
    capability: str = AUDITORE_AMBUSH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2b", "CR 701.19")
    capability_dependencies: tuple[str, ...] = (AUDITORE_AMBUSH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        players = legal_in_game_players(host_or_query)
        if not players:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_player_target"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{AUDITORE_AMBUSH_NAME}: Choose target player to search for {EZIO_BLADE_OF_VENGEANCE_NAME}.",
            choice=ScalarChoice(
                field_name="target_player",
                legal_values=players,
            ),
            public_context=FrozenMap(
                {
                    "card_name": AUDITORE_AMBUSH_NAME,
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
        target_player = _extract_single_value(response, "target_player")
        legal = set(legal_in_game_players(host_or_query))
        if target_player not in legal:
            raise SemanticChoiceError(f"Illegal Auditore Ambush player target: {target_player}")
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap(
                    {
                        "op": AUDITORE_AMBUSH_ZONES_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "target_player": target_player,
                    }
                ),
            )
        )


@dataclass(frozen=True)
class AuditoreAmbushZonesChoiceHandler:
    handler_id: str = AUDITORE_AMBUSH_ZONES_HANDLER_ID
    operation: str = AUDITORE_AMBUSH_ZONES_OP
    capability: str = AUDITORE_AMBUSH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.19", "CR 701.20")
    capability_dependencies: tuple[str, ...] = (AUDITORE_AMBUSH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_player = str(effect.get("target_player") or "")
        request = SemanticChoiceRequest(
            prompt=f"{AUDITORE_AMBUSH_NAME}: {target_player}, choose zone(s) to search for {EZIO_BLADE_OF_VENGEANCE_NAME}.",
            choice=ScalarChoice(
                field_name="search_zones",
                legal_values=(AUDITORE_ZONE_LIBRARY, AUDITORE_ZONE_GRAVEYARD, AUDITORE_ZONE_BOTH),
            ),
            public_context=FrozenMap(
                {
                    "card_name": AUDITORE_AMBUSH_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_player": target_player,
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
        target_player = str(effect.get("target_player") or "")
        search_zones = _extract_single_value(response, "search_zones")
        if search_zones not in (AUDITORE_ZONE_LIBRARY, AUDITORE_ZONE_GRAVEYARD, AUDITORE_ZONE_BOTH):
            raise SemanticChoiceError(f"Illegal Auditore Ambush search zones: {search_zones}")
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap(
                    {
                        "op": AUDITORE_AMBUSH_SEARCH_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "target_player": target_player,
                        "search_zones": search_zones,
                    }
                ),
            )
        )


@dataclass(frozen=True)
class AuditoreAmbushSearchChoiceHandler:
    handler_id: str = AUDITORE_AMBUSH_SEARCH_HANDLER_ID
    operation: str = AUDITORE_AMBUSH_SEARCH_OP
    capability: str = AUDITORE_AMBUSH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.19", "CR 701.20")
    capability_dependencies: tuple[str, ...] = (AUDITORE_AMBUSH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_player = str(effect.get("target_player") or "")
        search_zones = str(effect.get("search_zones") or AUDITORE_ZONE_BOTH)
        candidates = legal_ezio_candidates(host_or_query, target_player, search_zones)
        request = SemanticChoiceRequest(
            prompt=f"{AUDITORE_AMBUSH_NAME}: {target_player}, choose a card named {EZIO_BLADE_OF_VENGEANCE_NAME} (or decline).",
            choice=ScalarChoice(
                field_name="selected_card_ref",
                legal_values=(AUDITORE_OPTION_DECLINE, *candidates),
            ),
            public_context=FrozenMap(
                {
                    "card_name": AUDITORE_AMBUSH_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_player": target_player,
                    "search_zones": search_zones,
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
        target_player = str(effect.get("target_player") or "")
        search_zones = str(effect.get("search_zones") or AUDITORE_ZONE_BOTH)
        raw_choice = _extract_single_value(response, "selected_card_ref")
        if raw_choice == AUDITORE_OPTION_DECLINE or raw_choice == "":
            return SemanticChoiceCompletion(
                intents=(
                    AuditoreAmbushSearchIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_player=target_player,
                        search_zones=search_zones,
                        selected_card_ref="",
                    ),
                )
            )
        legal = set(legal_ezio_candidates(host_or_query, target_player, search_zones))
        if raw_choice not in legal:
            raise SemanticChoiceError(
                f"Illegal Auditore Ambush search selection: {raw_choice}"
            )
        return SemanticChoiceCompletion(
            intents=(
                AuditoreAmbushSearchIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_player=target_player,
                    search_zones=search_zones,
                    selected_card_ref=raw_choice,
                ),
            )
        )


P2_B6_22_CHOICE_HANDLERS: tuple[Any, ...] = (
    ThunderSalvoChoiceHandler(),
    AuditoreAmbushModeChoiceHandler(),
    AuditoreAmbushBounceChoiceHandler(),
    AuditoreAmbushPlayerChoiceHandler(),
    AuditoreAmbushZonesChoiceHandler(),
    AuditoreAmbushSearchChoiceHandler(),
)


# === p2_b7_18_choices ===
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


def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        if len(response) == 0:
            return None
        if len(response) == 1 and isinstance(response[0], str):
            return response[0] or None
    if isinstance(response, Mapping):
        if field_name in response:
            return _extract_optional_ref(response[field_name], field_name)
        for key in ("selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(
        f"Expected optional object ref for '{field_name}', got {response!r}"
    )


@dataclass(frozen=True)
class TavernSwindlerChoiceHandler:
    handler_id: str = TAVERN_SWINDLER_HANDLER_ID
    operation: str = TAVERN_SWINDLER_OP
    capability: str = TAVERN_SWINDLER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 119.3",
        "CR 602.2",
        "CR 705.1",
        "CR 705.2",
    )
    capability_dependencies: tuple[str, ...] = (TAVERN_SWINDLER_CAPABILITY,)

    def _resolve_flip(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        controller: str,
        source_ref: str,
    ) -> bool:
        override = effect.get("coin_flip_won_override")
        if override is None:
            item_ctx = getattr(item, "context", None)
            if isinstance(item_ctx, Mapping):
                override = item_ctx.get("coin_flip_won_override")
        if override is not None:
            if not isinstance(override, bool):
                raise SemanticChoiceError(
                    f"{TAVERN_SWINDLER_NAME} coin_flip_won_override must be bool, got {override!r}"
                )
            return override
        stack_ref = str(getattr(item, "ref", "") or "")
        return tavern_swindler_flip_coin(
            host_or_query,
            actor=controller,
            source_ref=source_ref,
            stack_ref=stack_ref,
        )

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        won = self._resolve_flip(host_or_query, item, effect, controller, source_ref)
        intent = TavernSwindlerIntent(
            controller=controller,
            source_ref=source_ref,
            won_flip=won,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason="tavern_swindler_coin_won" if won else "tavern_swindler_coin_lost"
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
            f"{TAVERN_SWINDLER_NAME} has no interactive choice to complete"
        )


@dataclass(frozen=True)
class BackForMoreChoiceHandler:
    handler_id: str = BACK_FOR_MORE_HANDLER_ID
    operation: str = BACK_FOR_MORE_OP
    capability: str = BACK_FOR_MORE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 400.7",
        "CR 603.12",
        "CR 608.2b",
        "CR 701.12",
    )
    capability_dependencies: tuple[str, ...] = (BACK_FOR_MORE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_gy = legal_back_for_more_graveyard_refs(host_or_query, controller)
        if not legal_gy:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="back_for_more_no_legal_graveyard_creature"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    BackForMoreIntent(
                        controller=controller,
                        source_ref=source_ref,
                        reanimated_ref="",
                    ),
                ),
            )

        preselected = effect.get("reanimated_ref")
        if preselected and str(preselected) in legal_gy:
            fight_target = effect.get("fight_target_ref")
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="back_for_more_reanimate_preselected"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    BackForMoreIntent(
                        controller=controller,
                        source_ref=source_ref,
                        reanimated_ref=str(preselected),
                        fight_target_ref=str(fight_target) if fight_target else None,
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        request = SemanticChoiceRequest(
            prompt=(
                f"{BACK_FOR_MORE_NAME}: Choose target creature card in your graveyard "
                "to return to the battlefield."
            ),
            choice=ObjectChoice(
                field_name="reanimated_ref",
                zones=("graveyard",),
                legal_refs=legal_gy,
                minimum=1,
                maximum=min(1, len(legal_gy)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": BACK_FOR_MORE_NAME,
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
        reanimated_ref = _extract_single_ref(response, "reanimated_ref")
        if reanimated_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal graveyard creature target for {BACK_FOR_MORE_NAME}: {reanimated_ref!r}"
            )
        fight_target_ref = None
        if isinstance(response, Mapping) and "fight_target_ref" in response:
            fight_target_ref = _extract_optional_ref(response, "fight_target_ref")
        elif effect.get("fight_target_ref"):
            fight_target_ref = str(effect["fight_target_ref"])
        return SemanticChoiceCompletion(
            intents=(
                BackForMoreIntent(
                    controller=controller,
                    source_ref=source_ref,
                    reanimated_ref=reanimated_ref,
                    fight_target_ref=fight_target_ref,
                ),
            ),
        )


@dataclass(frozen=True)
class BackForMoreFightChoiceHandler:
    handler_id: str = BACK_FOR_MORE_FIGHT_HANDLER_ID
    operation: str = BACK_FOR_MORE_FIGHT_OP
    capability: str = BACK_FOR_MORE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 603.12",
        "CR 701.12",
    )
    capability_dependencies: tuple[str, ...] = (BACK_FOR_MORE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        reanimated_ref = str(effect.get("reanimated_ref") or "")
        legal_opp = legal_back_for_more_fight_refs(
            host_or_query, controller, exclude_ref=reanimated_ref
        )
        if not reanimated_ref or not legal_opp:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="back_for_more_no_legal_fight_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    BackForMoreFightIntent(
                        controller=controller,
                        source_ref=source_ref,
                        reanimated_ref=reanimated_ref,
                        fight_target_ref=None,
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["reanimated_ref"] = reanimated_ref
        request = SemanticChoiceRequest(
            prompt=(
                f"{BACK_FOR_MORE_NAME}: Choose up to one target creature you don't "
                "control for the returned creature to fight."
            ),
            choice=ObjectChoice(
                field_name="fight_target_ref",
                zones=("battlefield",),
                legal_refs=legal_opp,
                minimum=0,
                maximum=min(1, len(legal_opp)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": BACK_FOR_MORE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "reanimated_ref": reanimated_ref,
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
        reanimated_ref = str(effect.get("reanimated_ref") or "")
        fight_target_ref = _extract_optional_ref(response, "fight_target_ref")
        if fight_target_ref is not None and fight_target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal fight target for {BACK_FOR_MORE_NAME}: {fight_target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                BackForMoreFightIntent(
                    controller=controller,
                    source_ref=source_ref,
                    reanimated_ref=reanimated_ref,
                    fight_target_ref=fight_target_ref,
                ),
            ),
        )


P2_B7_18_CHOICE_HANDLERS = (
    TavernSwindlerChoiceHandler(),
    BackForMoreChoiceHandler(),
    BackForMoreFightChoiceHandler(),
)
