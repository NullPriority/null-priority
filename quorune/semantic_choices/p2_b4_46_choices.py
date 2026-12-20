"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-166``
(``p2-b4-46``).

1. ``GigantoplasmCloneChoiceHandler`` — Prompts controller via optional
   ``ObjectChoice`` to pick any creature on the battlefield (non-targeting,
   CR 707.5) to enter as a copy of (with the copiable activated ability
   ``{X}: This creature has base power and toughness X/X.``), or
   auto-continues if declined / pre-supplied / no legal creatures exist.
2. ``GigantoplasmSetPtChoiceHandler`` — Auto-continues with
   ``GigantoplasmSetPtIntent`` setting Gigantoplasm's non-copiable base P/T
   to X/X indefinitely (CR 613.4b).
3. ``GravePerilEtbChoiceHandler`` — Mandatory triggered ability; auto-continues
   with ``GravePerilEtbIntent`` sacrificing Grave Peril and, if sacrificed,
   destroying the entering nonblack creature.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_46_runtime import (
    GIGANTOPLASM_CAPABILITY,
    GIGANTOPLASM_CLONE_HANDLER_ID,
    GIGANTOPLASM_CLONE_OP,
    GIGANTOPLASM_NAME,
    GIGANTOPLASM_SET_PT_HANDLER_ID,
    GIGANTOPLASM_SET_PT_OP,
    GRAVE_PERIL_CAPABILITY,
    GRAVE_PERIL_ETB_HANDLER_ID,
    GRAVE_PERIL_ETB_OP,
    GRAVE_PERIL_NAME,
    GigantoplasmCloneIntent,
    GigantoplasmSetPtIntent,
    GravePerilEtbIntent,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    legal_copy_targets_for_gigantoplasm,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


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
            "chosen_ref",
            "target_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        if response.get("decline") is True or response.get("skip") is True:
            return None
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _resolve_source_ids(effect: Mapping[str, Any], context: Any) -> tuple[str, str]:
    source_ref = str(effect.get("_source_ref") or "")
    source_oid = str(effect.get("_source_object_id") or "")
    if source_ref and not source_oid:
        card = _card_by_object_id_or_ref(context, source_ref)
        if card is not None:
            source_oid = str(getattr(card, "object_id", "") or "")
    elif source_oid and not source_ref:
        card = _card_by_object_id_or_ref(context, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    return source_oid, source_ref


def _resolve_actor(effect: Mapping[str, Any], context: Any) -> str:
    actor = str(effect.get("_actor") or effect.get("player") or getattr(context, "actor", "") or "")
    if actor == "$controller":
        return str(getattr(context, "actor", "") or "")
    return actor


# ---------------------------------------------------------------------------
# 1. Gigantoplasm — optional clone with copiable {X}: base P/T X/X
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GigantoplasmCloneChoiceHandler:
    operation: str = GIGANTOPLASM_CLONE_OP
    handler_id: str = GIGANTOPLASM_CLONE_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.copy_creature_with_x_base_pt"
    rule_references: tuple[str, ...] = (
        "400.7",
        "602.2",
        "613.4b",
        "614.1c",
        "614.12",
        "707.2",
        "707.5",
        "707.9b",
    )
    capability_dependencies: tuple[str, ...] = (GIGANTOPLASM_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_46_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "chosen_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("cards.annotations", "players.stats")
    replay_fixture: str = "gigantoplasm_clone"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_166",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_46_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_46_version for Gigantoplasm")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        turn_seq = _current_turn_sequence(context)

        if "chosen_ref" in effect:
            raw_chosen = effect.get("chosen_ref")
            chosen_ref = str(raw_chosen) if raw_chosen else None
            if chosen_ref is not None:
                legal = legal_copy_targets_for_gigantoplasm(context, source_ref)
                if chosen_ref not in legal:
                    raise SemanticChoiceError(
                        f"Illegal copy target for {GIGANTOPLASM_NAME}: {chosen_ref}"
                    )
            intent = GigantoplasmCloneIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                chosen_ref=chosen_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_choice",
                    prepend_effects=(),
                ),
            )

        legal = legal_copy_targets_for_gigantoplasm(context, source_ref)
        if not legal:
            intent = GigantoplasmCloneIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                chosen_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creatures_on_battlefield",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="chosen_ref",
            legal_refs=legal,
            min_count=0,
            max_count=1,
            prompt=f"Choose a creature for {GIGANTOPLASM_NAME} to enter as a copy of (or decline).",
        )
        request = SemanticChoiceRequest(
            request_id=f"{GIGANTOPLASM_CLONE_HANDLER_ID}:{source_oid or source_ref}:{turn_seq}",
            actor=actor,
            handler_id=self.handler_id,
            operation=self.operation,
            choices=(choice,),
            metadata=FrozenMap(
                {
                    "card_name": GIGANTOPLASM_NAME,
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
                    "op": GIGANTOPLASM_CLONE_OP,
                    "p2_b4_46_version": 1,
                    "_actor": actor,
                    "_source_object_id": source_oid,
                    "_source_ref": source_ref,
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        turn_seq = _current_turn_sequence(context)
        chosen_ref = _extract_optional_ref(response, "chosen_ref")
        if chosen_ref is not None:
            legal = legal_copy_targets_for_gigantoplasm(context, source_ref)
            if chosen_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal copy target for {GIGANTOPLASM_NAME}: {chosen_ref}"
                )
        intent = GigantoplasmCloneIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            chosen_ref=chosen_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            continuation_effect=FrozenMap(
                {
                    "op": GIGANTOPLASM_CLONE_OP,
                    "p2_b4_46_version": 1,
                    "_actor": actor,
                    "_source_object_id": source_oid,
                    "_source_ref": source_ref,
                    "chosen_ref": chosen_ref,
                }
            ),
            completion_intents=(intent,),
        )


# ---------------------------------------------------------------------------
# 2. Gigantoplasm — activated ability {X}: base P/T X/X
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GigantoplasmSetPtChoiceHandler:
    operation: str = GIGANTOPLASM_SET_PT_OP
    handler_id: str = GIGANTOPLASM_SET_PT_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.set_base_pt_x_x"
    rule_references: tuple[str, ...] = ("400.7", "602.2", "613.4b")
    capability_dependencies: tuple[str, ...] = (GIGANTOPLASM_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_46_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "x_value",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "x_value",
    )
    mutation_path: tuple[str, ...] = ("cards.annotations", "players.stats")
    replay_fixture: str = "gigantoplasm_set_pt"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_166",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_46_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_46_version for Gigantoplasm set P/T")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        x_value = max(0, int(effect.get("x_value", 0) or 0))
        turn_seq = _current_turn_sequence(context)
        intent = GigantoplasmSetPtIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            x_value=x_value,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="gigantoplasm_set_base_pt",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        x_value = max(0, int(effect.get("x_value", 0) or 0))
        turn_seq = _current_turn_sequence(context)
        intent = GigantoplasmSetPtIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            x_value=x_value,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            continuation_effect=None,
            completion_intents=(intent,),
        )


# ---------------------------------------------------------------------------
# 3. Grave Peril — mandatory ETB trigger (sacrifice, if you do destroy)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GravePerilEtbChoiceHandler:
    operation: str = GRAVE_PERIL_ETB_OP
    handler_id: str = GRAVE_PERIL_ETB_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.etb_sacrifice_destroy_nonblack"
    rule_references: tuple[str, ...] = (
        "400.7",
        "603.2",
        "603.6a",
        "701.7",
        "701.17",
    )
    capability_dependencies: tuple[str, ...] = (GRAVE_PERIL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_46_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "entering_object_id",
        "entering_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "entering_ref",
    )
    mutation_path: tuple[str, ...] = ("cards.zone", "players.stats")
    replay_fixture: str = "grave_peril_etb"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_166",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_46_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_46_version for Grave Peril")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        entering_oid = str(effect.get("entering_object_id") or "")
        entering_ref = str(effect.get("entering_ref") or "")
        if entering_ref and not entering_oid:
            card = _card_by_object_id_or_ref(context, entering_ref)
            if card is not None:
                entering_oid = str(getattr(card, "object_id", "") or "")
        elif entering_oid and not entering_ref:
            card = _card_by_object_id_or_ref(context, entering_oid)
            if card is not None:
                entering_ref = str(getattr(card, "ref", "") or "")
        turn_seq = _current_turn_sequence(context)
        intent = GravePerilEtbIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            entering_ref=entering_ref,
            entering_object_id=entering_oid,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="grave_peril_mandatory_trigger",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        entering_oid = str(effect.get("entering_object_id") or "")
        entering_ref = str(effect.get("entering_ref") or "")
        turn_seq = _current_turn_sequence(context)
        intent = GravePerilEtbIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            entering_ref=entering_ref,
            entering_object_id=entering_oid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            continuation_effect=None,
            completion_intents=(intent,),
        )


P2_B4_46_CHOICE_HANDLERS = (
    GigantoplasmCloneChoiceHandler(),
    GigantoplasmSetPtChoiceHandler(),
    GravePerilEtbChoiceHandler(),
)

__all__ = [
    "GigantoplasmCloneChoiceHandler",
    "GigantoplasmSetPtChoiceHandler",
    "GravePerilEtbChoiceHandler",
    "P2_B4_46_CHOICE_HANDLERS",
]
