"""Resolution-time 'choose a source' semantic choice for Eye for an Eye (CR 609.7a)."""

from __future__ import annotations

from dataclasses import dataclass

from ..damage_source import REPRESENTED_DAMAGE_SOURCE_ZONES
from ..replacement.immutable import FrozenMap, immutable_fingerprint
from ..rules.combat_damage_reflection import (
    EYE_FOR_AN_EYE_CHOICE_OP,
    EYE_FOR_AN_EYE_DEPENDENCIES,
    eye_for_an_eye_commit_effect,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _eligible_sources(query):
    rows = query.objects(zones=REPRESENTED_DAMAGE_SOURCE_ZONES)
    return tuple(
        sorted(
            (
                row
                for row in rows
                if row.known_to_actor
                and not row.phased_out
                and (not row.face_down or row.zone in {"battlefield", "stack"})
            ),
            key=lambda row: row.ref,
        )
    )


def _source_identity(row) -> str:
    return immutable_fingerprint((row.ref, row.object_id, row.logical_object_id, row.zone))


@dataclass(frozen=True, slots=True)
class EyeForAnEyeSourceChoiceHandler:
    operation: str = EYE_FOR_AN_EYE_CHOICE_OP
    handler_id: str = "choice.damage.eye-for-an-eye-source.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("120.1", "609.7a", "614.1a", "614.6", "616.1")
    capability_dependencies: tuple[str, ...] = EYE_FOR_AN_EYE_DEPENDENCIES
    continuation_fields: tuple[str, ...] = ("schema_version", "_legal_refs", "_source_identities")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "objects", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("move_if_in_zone",)
    replay_fixture: str = "eye-for-an-eye-chosen-source"
    test_modules: tuple[str, ...] = ("tests.test_p1_w2_eye_mirror",)

    def prepare(self, effect, context):
        if (
            set(effect) != {"op", "schema_version"}
            or effect.get("op") != EYE_FOR_AN_EYE_CHOICE_OP
            or type(effect.get("schema_version")) is not int
            or effect["schema_version"] != 1
        ):
            raise SemanticChoiceError("Eye for an Eye source choice effect is malformed")
        if context.actor not in context.query.active_seats or context.actor != context.stack_controller:
            raise SemanticChoiceError("Only the resolving controller chooses the damage source")
        rows = _eligible_sources(context.query)
        if not rows:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**effect, "_legal_refs": [], "_source_identities": {}}),
                auto_continue=AutoContinue(reason="No legally known damage source is available to choose."),
            )
        legal_refs = tuple(row.ref for row in rows)
        if len(set(legal_refs)) != len(legal_refs):
            raise SemanticChoiceError("Ambiguous damage source reference")
        continuation = FrozenMap({
            **effect,
            "_legal_refs": list(legal_refs),
            "_source_identities": {row.ref: _source_identity(row) for row in rows},
        })
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose a source whose next damage to you this turn will also be dealt to its controller.",
                choice=ObjectChoice(
                    field_name="source",
                    legal_refs=legal_refs,
                    zones=REPRESENTED_DAMAGE_SOURCE_ZONES,
                    minimum=1,
                    maximum=1,
                    optional=False,
                    visibility="public",
                ),
                public_context=FrozenMap({
                    "stack": context.stack_ref,
                    "operation": EYE_FOR_AN_EYE_CHOICE_OP,
                    "objects": [
                        {
                            "id": row.ref,
                            "name": (
                                row.printed_name if not row.face_down
                                else "Face-down spell" if row.zone == "stack"
                                else "Face-down permanent"
                            ),
                            "zone": row.zone,
                        }
                        for row in rows
                    ],
                }),
            ),
            continuation_effect=continuation,
        )

    def complete(self, continuation, response, query):
        actor = continuation.semantic_frame.controller
        if actor not in query.active_seats:
            raise SemanticChoiceError("Controller is no longer active")
        selected = response.get("source")
        if not isinstance(selected, str) or not selected:
            raise SemanticChoiceError("A damage source selection is required")
        legal_refs = tuple(str(v) for v in continuation.effect.get("_legal_refs", ()))
        if selected not in legal_refs:
            raise SemanticChoiceError("The selected damage source was not offered to this seat")
        identities = continuation.effect.get("_source_identities")
        rows = _eligible_sources(query)
        row = next((r for r in rows if r.ref == selected), None)
        if row is None or not isinstance(identities, dict) and not hasattr(identities, "get"):
            raise SemanticChoiceError("The selected damage source is no longer a legal candidate")
        if identities.get(selected) != _source_identity(row):
            raise SemanticChoiceError("The selected damage source incarnation changed before completion")
        return SemanticChoiceCompletion(
            prepend_effects=(FrozenMap(eye_for_an_eye_commit_effect(row)),),
        )
