"""Choose a card exiled with Currency Converter, return it to graveyard, create token."""

from __future__ import annotations

from dataclasses import dataclass

from ..continuous_effect_model import ContinuousObjectIdentity
from ..linked_exile_return_model import validate_linked_ability_binding
from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.currency_converter_linked import (
    LINKED_EXILE_TOKEN_CAPABILITY,
    SPEND_OP,
    decode_linked_exile_identities,
    rogue_token_effect,
    treasure_token_effect,
)
from ..semantic_runtime.intents import ZoneMoveIntent
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _eligible_row(query, identity):
    row = query.object(identity.ref, zones=("exile",))
    if (
        row is None
        or row.ref != identity.ref
        or row.object_id != identity.object_id
        or row.logical_object_id != identity.logical_object_id
        or row.zone != "exile"
        or not row.physical_card
        or row.token
        or row.face_down
    ):
        return None
    return row


def _parse_bound(effect, actor):
    fields = {"op", "schema_version", "binding_id", "player", "_source", "_eligible", "_parent"}
    if (
        set(effect) != fields
        or effect.get("op") != SPEND_OP
        or type(effect.get("schema_version")) is not int
        or effect["schema_version"] != 1
        or effect.get("player") != actor
    ):
        raise SemanticChoiceError("Linked exile token spend lost its bound context")
    try:
        binding = effect["binding_id"]
        validate_linked_ability_binding(binding)
        source = ContinuousObjectIdentity.from_dict(thaw_value(effect["_source"]))
        identities = decode_linked_exile_identities(effect["_eligible"])
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(f"Linked exile token spend is malformed: {exc}") from exc
    return binding, source, identities


@dataclass(frozen=True, slots=True)
class LinkedDiscardExileTokenChoiceHandler:
    operation: str = SPEND_OP
    handler_id: str = "choice.exile.linked-discard-token.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("400.7", "607.2", "608.2h")
    capability_dependencies: tuple[str, ...] = (LINKED_EXILE_TOKEN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "schema_version", "binding_id", "player", "_source", "_eligible", "_parent",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "objects", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("ZoneMoveIntent", "create_token")
    replay_fixture: str = "linked-discard-exile-token"
    test_modules: tuple[str, ...] = ("tests.test_p1_res2a_currency_converter",)

    def prepare(self, effect, context):
        binding, source, identities = _parse_bound(effect, context.actor)
        if (
            context.actor not in context.query.active_seats
            or context.actor != context.stack_controller
            or effect["_parent"] != context.stack_ref
            or source.logical_object_id != context.source_logical_object_id
            or (context.source_object_id is not None and source.object_id != context.source_object_id)
        ):
            raise SemanticChoiceError("Linked exile token spend source or controller changed")
        offered = [
            (identity, row)
            for identity in identities
            if (row := _eligible_row(context.query, identity)) is not None
        ]
        if not offered:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="No card is exiled with this artifact."),
            )
        sealed = FrozenMap({**effect, "_eligible": [identity.to_dict() for identity, _ in offered]})
        rows = [row for _, row in offered]
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Put a card exiled with this artifact into its owner's graveyard.",
                choice=ObjectChoice(
                    "card",
                    tuple(row.ref for row in rows),
                    ("exile",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                    visibility="public",
                ),
                public_context=FrozenMap({
                    "stack": context.stack_ref,
                    "operation": SPEND_OP,
                    "binding_id": binding,
                    "objects": [{"id": row.ref, "name": row.printed_name} for row in rows],
                }),
            ),
            continuation_effect=sealed,
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        actor = continuation.semantic_frame.controller
        _binding, source, identities = _parse_bound(effect, actor)
        if actor not in query.active_seats:
            raise SemanticChoiceError("Controller is no longer active")
        chosen_ref = response.get("card")
        match = next(
            (
                (identity, row)
                for identity in identities
                if identity.ref == chosen_ref and (row := _eligible_row(query, identity)) is not None
            ),
            None,
        )
        if match is None:
            raise SemanticChoiceError("Chosen card is not a linked card in exile")
        identity, row = match
        counter = int(identity.logical_object_id.rpartition("@")[2])
        move = ZoneMoveIntent(
            actor=actor,
            object_ref=row.ref,
            expected_zones=("exile",),
            destination="graveyard",
            reason="Linked exile return to owner's graveyard",
            semantic_events=True,
            optional_if_missing=False,
            expected_zone_change_counter=counter,
        )
        token = treasure_token_effect() if "land" in row.types else rogue_token_effect()
        return SemanticChoiceCompletion(
            intents=(move,),
            prepend_effects=(FrozenMap(token),),
        )
