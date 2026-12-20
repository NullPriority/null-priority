"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-225``
(``p2-b5-45``).

1. ``CombustionManChoiceHandler`` — Attack trigger target selection: chooses a
   permanent on the battlefield, then prepends ``p2_b5_45_combustion_man_decide``
   so that permanent's controller chooses whether to take damage equal to
   Combustion Man's power or have it destroyed.
2. ``CombustionManDecideChoiceHandler`` — Punisher decision by the target
   permanent's controller (``take_damage`` vs ``destroy``).
3. ``JooDeeOneOfManyChoiceHandler`` — Surveil 1 choice for Joo Dee, One of Many:
   puts the top card of controller's library either on ``top`` or into
   ``graveyard``, executes ``JooDeeSurveilCopyIntent`` (surveil 1 + create token
   copy of Joo Dee), and prepends ``p2_b5_45_joo_dee_sacrifice``.
4. ``JooDeeSacrificeChoiceHandler`` — Chooses an artifact or creature controlled
   by the activator to sacrifice (may include the newly created token copy).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_45_runtime import (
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
