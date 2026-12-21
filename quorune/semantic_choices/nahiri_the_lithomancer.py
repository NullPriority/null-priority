"""Semantic choice handlers for Nahiri, the Lithomancer (C14 Forged in Stone)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.nahiri_the_lithomancer import (
    NAHIRI_MINUS_TEN_CAPABILITY,
    NAHIRI_MINUS_TEN_HANDLER_ID,
    NAHIRI_MINUS_TEN_OP,
    NAHIRI_MINUS_TWO_CAPABILITY,
    NAHIRI_MINUS_TWO_HANDLER_ID,
    NAHIRI_MINUS_TWO_OP,
    NAHIRI_NAME,
    NAHIRI_PLUS_TWO_CAPABILITY,
    NAHIRI_PLUS_TWO_HANDLER_ID,
    NAHIRI_PLUS_TWO_OP,
    NahiriAttachEquipmentIntent,
    NahiriCreateKorSoldierIntent,
    NahiriCreateStoneforgedBladeIntent,
    NahiriPutEquipmentIntent,
    controlled_attachable_equipment_refs,
    hand_or_graveyard_equipment_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_optional_single_ref(
    response: Mapping[str, Any] | None,
    field_name: str,
    *,
    label: str,
) -> str | None:
    if not isinstance(response, Mapping):
        raise SemanticChoiceError(f"{label}: expected response mapping")
    raw = response.get(field_name)
    if raw is None:
        return None
    if isinstance(raw, str):
        return raw if raw else None
    if isinstance(raw, (list, tuple)):
        if len(raw) == 0:
            return None
        if len(raw) != 1 or not isinstance(raw[0], str) or not raw[0]:
            raise SemanticChoiceError(
                f"{label}: expected zero or one object ref for {field_name!r}, got {raw!r}"
            )
        return raw[0]
    raise SemanticChoiceError(
        f"{label}: invalid value for {field_name!r}: {raw!r}"
    )


def _actor_from_context(effect: Mapping[str, Any], context: Any) -> str:
    actor = str(getattr(context, "actor", "") or effect.get("controller") or "")
    if not actor:
        raise SemanticChoiceError(f"{NAHIRI_NAME}: controller is required")
    return actor


def _source_from_context(effect: Mapping[str, Any], context: Any) -> str:
    return str(getattr(context, "source_ref", "") or effect.get("source_ref") or "")


@dataclass(frozen=True)
class NahiriKorSoldierAttachChoiceHandler:
    """``+2``: Create a 1/1 white Kor Soldier token, then optionally attach an Equipment."""

    operation: str = NAHIRI_PLUS_TWO_OP
    handler_id: str = NAHIRI_PLUS_TWO_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 111.3",
        "CR 301.5",
        "CR 606.4",
        "CR 608.2c",
        "CR 701.3",
    )
    capability_dependencies: tuple[str, ...] = (NAHIRI_PLUS_TWO_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "controller",
        "source_ref",
        "token_ref",
        "token_created",
        "legal_equipment_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = (
        "NahiriCreateKorSoldierIntent",
        "NahiriAttachEquipmentIntent",
    )
    replay_fixture: str = "nahiri-lithomancer-plus-two"
    test_modules: tuple[str, ...] = ("tests.test_nahiri_the_lithomancer",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        actor = _actor_from_context(effect, context)
        source_ref = _source_from_context(effect, context)
        query = getattr(context, "query", context)
        token_created = bool(effect.get("token_created", False))
        token_ref = str(effect.get("token_ref") or "")

        if not token_created:
            cont = {
                **dict(effect),
                "op": self.operation,
                "controller": actor,
                "source_ref": source_ref,
                "token_created": True,
            }
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(cont),
                preparation_intents=(
                    NahiriCreateKorSoldierIntent(
                        controller=actor,
                        source_ref=source_ref,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="Create the Kor Soldier token before offering optional Equipment attachment."
                ),
            )

        legal_equipment = (
            controlled_attachable_equipment_refs(query, actor, token_ref)
            if token_ref
            else ()
        )
        if not legal_equipment:
            cont = {
                **dict(effect),
                "op": self.operation,
                "controller": actor,
                "source_ref": source_ref,
                "token_ref": token_ref,
                "token_created": True,
                "legal_equipment_refs": (),
            }
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(cont),
                auto_continue=AutoContinue(
                    reason="No attachable Equipment controlled to attach to the Kor Soldier token."
                ),
            )

        cont = {
            **dict(effect),
            "op": self.operation,
            "controller": actor,
            "source_ref": source_ref,
            "token_ref": token_ref,
            "token_created": True,
            "legal_equipment_refs": legal_equipment,
        }
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{NAHIRI_NAME}: you may attach an Equipment you control "
                    f"to the Kor Soldier token."
                ),
                choice=ObjectChoice(
                    field_name="equipment_ref",
                    legal_refs=legal_equipment,
                    zones=("battlefield",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="public",
                    controller_relation="self",
                ),
                public_context=FrozenMap(
                    {
                        "operation": self.operation,
                        "source_ref": source_ref,
                        "token_ref": token_ref,
                    }
                ),
            ),
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        sealed = continuation.effect
        actor = str(
            sealed.get("controller")
            or getattr(getattr(continuation, "semantic_frame", None), "controller", "")
            or ""
        )
        source_ref = str(sealed.get("source_ref") or "")
        token_ref = str(sealed.get("token_ref") or "")
        legal_equipment = tuple(str(r) for r in (sealed.get("legal_equipment_refs") or ()))

        chosen = _extract_optional_single_ref(
            response, "equipment_ref", label=f"{NAHIRI_NAME} +2"
        )
        if chosen is None:
            return SemanticChoiceCompletion(
                intents=(
                    NahiriAttachEquipmentIntent(
                        controller=actor,
                        source_ref=source_ref,
                        token_ref=token_ref,
                        equipment_ref=None,
                    ),
                )
            )
        if chosen not in legal_equipment:
            raise SemanticChoiceError(
                f"{NAHIRI_NAME} +2: illegal Equipment ref {chosen!r} "
                f"(expected one of {legal_equipment!r})"
            )
        current_legal = controlled_attachable_equipment_refs(query, actor, token_ref)
        if chosen not in current_legal:
            raise SemanticChoiceError(
                f"{NAHIRI_NAME} +2: Equipment {chosen!r} is no longer legally attachable"
            )
        return SemanticChoiceCompletion(
            intents=(
                NahiriAttachEquipmentIntent(
                    controller=actor,
                    source_ref=source_ref,
                    token_ref=token_ref,
                    equipment_ref=chosen,
                ),
            )
        )


@dataclass(frozen=True)
class NahiriPutEquipmentChoiceHandler:
    """``−2``: Optionally put an Equipment card from hand or graveyard onto battlefield."""

    operation: str = NAHIRI_MINUS_TWO_OP
    handler_id: str = NAHIRI_MINUS_TWO_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 301.5b",
        "CR 400.7",
        "CR 606.4",
        "CR 608.2c",
    )
    capability_dependencies: tuple[str, ...] = (NAHIRI_MINUS_TWO_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "controller",
        "source_ref",
        "candidate_zones",
    )
    private_data: tuple[str, ...] = ("hand_equipment_candidates",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("NahiriPutEquipmentIntent",)
    replay_fixture: str = "nahiri-lithomancer-minus-two"
    test_modules: tuple[str, ...] = ("tests.test_nahiri_the_lithomancer",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        actor = _actor_from_context(effect, context)
        source_ref = _source_from_context(effect, context)
        query = getattr(context, "query", context)
        legal_refs = hand_or_graveyard_equipment_refs(query, actor)
        if not legal_refs:
            cont = {
                **dict(effect),
                "op": self.operation,
                "controller": actor,
                "source_ref": source_ref,
                "candidate_zones": {},
            }
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(cont),
                auto_continue=AutoContinue(
                    reason="No Equipment card in hand or graveyard."
                ),
            )

        state = getattr(query, "state", None)
        cards = getattr(state, "cards", None) or {}
        candidate_zones: dict[str, str] = {}
        for ref in legal_refs:
            card = cards.get(ref)
            if card is None:
                for obj in cards.values():
                    if getattr(obj, "ref", None) == ref:
                        card = obj
                        break
            if card is not None:
                candidate_zones[ref] = str(getattr(card, "zone", ""))

        cont = {
            **dict(effect),
            "op": self.operation,
            "controller": actor,
            "source_ref": source_ref,
            "candidate_zones": candidate_zones,
        }
        # Always mark actor_private so opponents never learn whether hand
        # contains Equipment cards or which cards were offered.
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{NAHIRI_NAME}: you may put an Equipment card from your "
                    f"hand or graveyard onto the battlefield."
                ),
                choice=ObjectChoice(
                    field_name="equipment_ref",
                    legal_refs=legal_refs,
                    zones=("hand", "graveyard"),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="actor_private",
                    owner_relation="self",
                ),
                public_context=FrozenMap(
                    {
                        "operation": self.operation,
                        "source_ref": source_ref,
                        "optional": True,
                    }
                ),
            ),
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        sealed = continuation.effect
        actor = str(
            sealed.get("controller")
            or getattr(getattr(continuation, "semantic_frame", None), "controller", "")
            or ""
        )
        source_ref = str(sealed.get("source_ref") or "")
        candidate_zones = dict(sealed.get("candidate_zones") or {})

        chosen = _extract_optional_single_ref(
            response, "equipment_ref", label=f"{NAHIRI_NAME} -2"
        )
        if chosen is None:
            return SemanticChoiceCompletion(
                intents=(
                    NahiriPutEquipmentIntent(
                        controller=actor,
                        source_ref=source_ref,
                        card_ref=None,
                    ),
                )
            )
        if chosen not in candidate_zones:
            raise SemanticChoiceError(
                f"{NAHIRI_NAME} -2: illegal Equipment card ref {chosen!r}"
            )
        current_legal = hand_or_graveyard_equipment_refs(query, actor)
        if chosen not in current_legal:
            raise SemanticChoiceError(
                f"{NAHIRI_NAME} -2: Equipment card {chosen!r} is no longer in hand or graveyard"
            )
        return SemanticChoiceCompletion(
            intents=(
                NahiriPutEquipmentIntent(
                    controller=actor,
                    source_ref=source_ref,
                    card_ref=chosen,
                    expected_from_zone=candidate_zones[chosen],
                ),
            )
        )


@dataclass(frozen=True)
class NahiriStoneforgedBladeChoiceHandler:
    """``−10``: Create the Stoneforged Blade Equipment token automatically."""

    operation: str = NAHIRI_MINUS_TEN_OP
    handler_id: str = NAHIRI_MINUS_TEN_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 111.3",
        "CR 301.5",
        "CR 606.4",
        "CR 702.4",
        "CR 702.6a",
        "CR 702.12",
    )
    capability_dependencies: tuple[str, ...] = (NAHIRI_MINUS_TEN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("controller", "source_ref")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("NahiriCreateStoneforgedBladeIntent",)
    replay_fixture: str = "nahiri-lithomancer-minus-ten"
    test_modules: tuple[str, ...] = ("tests.test_nahiri_the_lithomancer",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        actor = _actor_from_context(effect, context)
        source_ref = _source_from_context(effect, context)
        cont = {
            **dict(effect),
            "op": self.operation,
            "controller": actor,
            "source_ref": source_ref,
        }
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(cont),
            preparation_intents=(
                NahiriCreateStoneforgedBladeIntent(
                    controller=actor,
                    source_ref=source_ref,
                ),
            ),
            auto_continue=AutoContinue(
                reason="Created Stoneforged Blade Equipment token."
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            f"{NAHIRI_NAME} -10 does not accept a player-selected choice"
        )


NAHIRI_CHOICE_HANDLERS: tuple[Any, ...] = (
    NahiriKorSoldierAttachChoiceHandler(),
    NahiriPutEquipmentChoiceHandler(),
    NahiriStoneforgedBladeChoiceHandler(),
)
