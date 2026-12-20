"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-211``
(``p2-b5-31``).

1. ``PowerfulBrokerChoiceHandler`` — Targets a permanent on the battlefield
   or an in-game player and adds one additional counter of each kind already on
   that target.
2. ``RhinosRampageChoiceHandler`` — Selects target creature you control
   (gets +1/+0 until end of turn) and prepends rival selection.
3. ``RhinosRampageRivalChoiceHandler`` — Selects target creature an opponent
   controls, executes the +1/+0 pump + fight, and when excess damage is dealt
   to the opponent's creature prepends the optional artifact-destroy reflexive
   effect.
4. ``RhinosRampageDestroyArtifactChoiceHandler`` — Reflexive optional target:
   destroy up to one target noncreature artifact with mana value 3 or less.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_31_runtime import (
    POWERFUL_BROKER_CAPABILITY,
    POWERFUL_BROKER_HANDLER_ID,
    POWERFUL_BROKER_NAME,
    POWERFUL_BROKER_OP,
    RHINOS_OPTION_DECLINE,
    RHINOS_RAMPAGE_CAPABILITY,
    RHINOS_RAMPAGE_DESTROY_HANDLER_ID,
    RHINOS_RAMPAGE_DESTROY_OP,
    RHINOS_RAMPAGE_HANDLER_ID,
    RHINOS_RAMPAGE_NAME,
    RHINOS_RAMPAGE_OP,
    RHINOS_RAMPAGE_RIVAL_HANDLER_ID,
    RHINOS_RAMPAGE_RIVAL_OP,
    PowerfulBrokerIntent,
    RhinosRampageDestroyArtifactIntent,
    RhinosRampageIntent,
    _current_turn_sequence,
    compute_rhinos_rampage_excess,
    legal_broker_targets,
    legal_noncreature_artifacts_mv_le_3,
    legal_opponent_creatures,
    legal_own_creatures,
    parse_broker_target,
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


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "object_ref",
            "artifact_ref",
            "creature_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-ref response: {type(response).__name__}")


@dataclass(frozen=True)
class PowerfulBrokerChoiceHandler:
    handler_id: str = POWERFUL_BROKER_HANDLER_ID
    operation: str = POWERFUL_BROKER_OP
    capability: str = POWERFUL_BROKER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 307.5", "CR 602.2", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (POWERFUL_BROKER_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = legal_broker_targets(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            request_id=f"{self.handler_id}:{source_ref}",
            actor=controller,
            source_ref=source_ref,
            handler_id=self.handler_id,
            operation=self.operation,
            prompt=f"{POWERFUL_BROKER_NAME}: Choose target permanent or player.",
            choice=ScalarChoice(
                key="target",
                legal_values=targets,
                prompt="Choose a permanent on the battlefield or a player in the game.",
            ),
            metadata=FrozenMap(
                {
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(request=request)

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
        raw_target = _extract_single_ref(response, "target")
        legal = set(legal_broker_targets(host_or_query))
        target_kind, target_id = parse_broker_target(host_or_query, raw_target)
        if raw_target not in legal and f"player:{target_id}" not in legal:
            raise SemanticChoiceError(f"Illegal Powerful Broker target: {raw_target}")
        intent = PowerfulBrokerIntent(
            controller=controller,
            source_ref=source_ref,
            target_kind=target_kind,
            target_id=target_id,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class RhinosRampageChoiceHandler:
    handler_id: str = RHINOS_RAMPAGE_HANDLER_ID
    operation: str = RHINOS_RAMPAGE_OP
    capability: str = RHINOS_RAMPAGE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2", "CR 613.4c", "CR 701.12")
    capability_dependencies: tuple[str, ...] = (RHINOS_RAMPAGE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        own_refs = legal_own_creatures(host_or_query, controller)
        opp_refs = legal_opponent_creatures(host_or_query, controller)
        if not own_refs or not opp_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="missing_legal_fight_targets"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            request_id=f"{self.handler_id}:{source_ref}",
            actor=controller,
            source_ref=source_ref,
            handler_id=self.handler_id,
            operation=self.operation,
            prompt=f"{RHINOS_RAMPAGE_NAME}: Choose target creature you control.",
            choice=ObjectChoice(
                key="own_creature_ref",
                candidate_refs=own_refs,
                min_count=1,
                max_count=1,
            ),
            metadata=FrozenMap(
                {
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(request=request)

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
        own_ref = _extract_single_ref(response, "own_creature_ref")
        legal = set(legal_own_creatures(host_or_query, controller))
        if own_ref not in legal:
            raise SemanticChoiceError(f"Illegal own creature target for Rhino's Rampage: {own_ref}")
        next_effect = FrozenMap(
            {
                "op": RHINOS_RAMPAGE_RIVAL_OP,
                "controller": controller,
                "source_ref": source_ref,
                "own_creature_ref": own_ref,
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True)
class RhinosRampageRivalChoiceHandler:
    handler_id: str = RHINOS_RAMPAGE_RIVAL_HANDLER_ID
    operation: str = RHINOS_RAMPAGE_RIVAL_OP
    capability: str = RHINOS_RAMPAGE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.4a", "CR 603.12", "CR 701.12")
    capability_dependencies: tuple[str, ...] = (RHINOS_RAMPAGE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        own_ref = str(effect.get("own_creature_ref") or "")
        opp_refs = legal_opponent_creatures(host_or_query, controller)
        if not opp_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_opponent_creature"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            request_id=f"{self.handler_id}:{source_ref}",
            actor=controller,
            source_ref=source_ref,
            handler_id=self.handler_id,
            operation=self.operation,
            prompt=f"{RHINOS_RAMPAGE_NAME}: Choose target creature an opponent controls to fight.",
            choice=ObjectChoice(
                key="opponent_creature_ref",
                candidate_refs=opp_refs,
                min_count=1,
                max_count=1,
            ),
            metadata=FrozenMap(
                {
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "own_creature_ref": own_ref,
                }
            ),
        )
        return SemanticChoicePreparation(request=request)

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
        own_ref = str(effect.get("own_creature_ref") or "")
        opp_ref = _extract_single_ref(response, "opponent_creature_ref")
        legal = set(legal_opponent_creatures(host_or_query, controller))
        if opp_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal opponent creature target for Rhino's Rampage: {opp_ref}"
            )
        turn_seq = _current_turn_sequence(host_or_query)
        excess = compute_rhinos_rampage_excess(host_or_query, controller, own_ref, opp_ref)
        intent = RhinosRampageIntent(
            controller=controller,
            source_ref=source_ref,
            own_creature_ref=own_ref,
            opponent_creature_ref=opp_ref,
            turn_sequence=turn_seq,
        )
        prepend: tuple[Any, ...] = ()
        if excess > 0:
            prepend = (
                FrozenMap(
                    {
                        "op": RHINOS_RAMPAGE_DESTROY_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "excess_damage": excess,
                    }
                ),
            )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=prepend)


@dataclass(frozen=True)
class RhinosRampageDestroyArtifactChoiceHandler:
    handler_id: str = RHINOS_RAMPAGE_DESTROY_HANDLER_ID
    operation: str = RHINOS_RAMPAGE_DESTROY_OP
    capability: str = RHINOS_RAMPAGE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 603.12", "CR 701.7")
    capability_dependencies: tuple[str, ...] = (RHINOS_RAMPAGE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        excess = int(effect.get("excess_damage", 0) or 0)
        if excess <= 0:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_excess_damage"),
                continuation_effect=None,
            )
        candidates = legal_noncreature_artifacts_mv_le_3(host_or_query)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_noncreature_artifact_mv_le_3"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            request_id=f"{self.handler_id}:{source_ref}",
            actor=controller,
            source_ref=source_ref,
            handler_id=self.handler_id,
            operation=self.operation,
            prompt=f"{RHINOS_RAMPAGE_NAME}: Destroy up to one target noncreature artifact with mana value 3 or less.",
            choice=ScalarChoice(
                key="artifact_ref",
                legal_values=(RHINOS_OPTION_DECLINE, *candidates),
                prompt="Choose a noncreature artifact with mana value 3 or less to destroy, or decline.",
            ),
            metadata=FrozenMap(
                {
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "excess_damage": excess,
                }
            ),
        )
        return SemanticChoicePreparation(request=request)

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
        raw_choice = _extract_single_ref(response, "artifact_ref")
        if raw_choice == RHINOS_OPTION_DECLINE or raw_choice == "":
            return SemanticChoiceCompletion(
                intents=(
                    RhinosRampageDestroyArtifactIntent(
                        controller=controller,
                        source_ref=source_ref,
                        artifact_ref="",
                    ),
                )
            )
        legal = set(legal_noncreature_artifacts_mv_le_3(host_or_query))
        if raw_choice not in legal:
            raise SemanticChoiceError(
                f"Illegal artifact target for Rhino's Rampage: {raw_choice}"
            )
        return SemanticChoiceCompletion(
            intents=(
                RhinosRampageDestroyArtifactIntent(
                    controller=controller,
                    source_ref=source_ref,
                    artifact_ref=raw_choice,
                ),
            )
        )


P2_B5_31_CHOICE_HANDLERS: tuple[Any, ...] = (
    PowerfulBrokerChoiceHandler(),
    RhinosRampageChoiceHandler(),
    RhinosRampageRivalChoiceHandler(),
    RhinosRampageDestroyArtifactChoiceHandler(),
)
