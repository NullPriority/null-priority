from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..object_predicate import ObjectQuerySpec
from ..hand_entry_queries import (
    bind_attacking_creature_count_hand_query,
    bind_land_count_permanent_hand_query,
    decode_hand_entry_queries,
    hand_entry_matches,
    hand_entry_query_capabilities,
    uses_distinct_land_entry,
)
from ..semantic_runtime.intents import (
    LifeChangeIntent,
    RecordZoneMoveIntent,
    ZoneMoveIntent,
)
from .context import SemanticChoiceContext, SemanticChoiceQuery
from .model import (
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoicePreparation,
)
from .model import automatic_preparation, requested_preparation


@dataclass(frozen=True, slots=True)
class PutCardFromHandHandler:
    operation: str
    handler_id: str
    required_type: str
    prompt: str
    event_code: str
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 608.2d")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "player",
        "cave_life",
        "_choice_actor",
        "_legal_refs",
        "_stack_label",
    )
    private_data: tuple[str, ...] = ("actor hand",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "objects",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "ZoneMoveIntent",
        "CommanderEngine.move_object_intent",
    )
    replay_fixture: str = "semantic-choice-put-from-hand"
    test_modules: tuple[str, ...] = (
        "tests.test_semantic_choice_characterization",
        "tests.test_exact_zimone_closure",
    )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        options = tuple(
            row
            for row in context.query.objects(
                zones=("hand",),
                owner=context.actor,
            )
            if self.required_type in row.types
        )
        if not options:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason=f"no {self.required_type} card in hand",
            )
        legal_refs = tuple(row.ref for row in options)
        continuation_effect = FrozenMap(
            {
                **dict(effect),
                "_choice_actor": context.actor,
                "_legal_refs": legal_refs,
                "_stack_label": context.stack_label,
            }
        )
        return requested_preparation(
            prompt=str(effect.get("prompt") or self.prompt),
            choice=ObjectChoice(
                field_name="card",
                legal_refs=legal_refs,
                zones=("hand",),
                minimum=0,
                optional=True,
                visibility="actor_private",
                owner_relation="actor",
                predicates=FrozenMap({"types": [self.required_type]}),
            ),
            public_context=FrozenMap(
                {
                    "stack": context.stack_ref,
                    "operation": self.operation,
                    "objects": [
                        {"id": row.ref, "name": row.printed_name}
                        for row in options
                    ],
                }
            ),
            continuation_effect=continuation_effect,
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        selected = str(response.get("card") or "")
        legal = {
            str(value)
            for value in continuation.effect.get("_legal_refs", ())
        }
        if selected and selected not in legal:
            raise SemanticChoiceError(
                f"Selected card is not an authoritative {self.required_type} option"
            )
        if not selected:
            return SemanticChoiceCompletion()
        actor = str(continuation.effect["_choice_actor"])
        row = query.object(selected, zones=("hand",))
        if row is None or row.owner != actor or self.required_type not in row.types:
            raise SemanticChoiceError(
                f"Selected object is no longer a {self.required_type} card in hand"
            )
        label = str(continuation.effect["_stack_label"])
        move = ZoneMoveIntent(
            actor=actor,
            object_ref=selected,
            expected_zones=("hand",),
            destination="battlefield",
            reason=label,
            required_types=(self.required_type,),
            owned_only=True,
            new_controller=actor,
            tapped_policy=(
                "land_entry" if self.required_type == "land" else "preserve"
            ),
        )
        intents: list[Any] = [move]
        cave_life = int(continuation.effect.get("cave_life", 0))
        if self.required_type == "land" and "cave" in row.subtypes and cave_life:
            intents.append(
                LifeChangeIntent(
                    actor=actor,
                    player=actor,
                    amount=cave_life,
                    reason=label,
                )
            )
        message = (
            f"{actor} put {selected} onto the battlefield."
            if self.required_type == "land"
            else f"{actor} put {selected} onto the battlefield from hand."
        )
        details: dict[str, Any] = {
            "card": selected,
            "source": continuation.stack_ref,
        }
        if self.required_type == "land":
            details["include_tapped_state"] = True
        intents.append(
            RecordZoneMoveIntent(
                actor=actor,
                object_ref=selected,
                event_code=self.event_code,
                message=message,
                details=FrozenMap(details),
                changed_player=actor,
            )
        )
        return SemanticChoiceCompletion(intents=tuple(intents))


@dataclass(frozen=True, slots=True)
class PutTypedCardFromHandHandler:
    operation: str = "put_card_from_hand"
    handler_id: str = "choice.object.put-typed-card-from-hand.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 400.7",
        "CR 608.2c",
        "CR 608.2d",
    )
    capability_dependencies: tuple[str, ...] = (
        "zone.move.fixed_private_hand_choice",
        "zone.change.destination_replacement",
    )
    continuation_fields: tuple[str, ...] = (
        "player",
        "query",
        "tapped",
        "schema_version",
        "followup",
        "attacking_entry",
        "original_source_owner_hand_entry_version",
        "_choice_actor",
        "_choice_query",
        "_legal_refs",
        "_legal_logical_ids",
        "_stack_label",
    )
    private_data: tuple[str, ...] = ("actor hand", "eligible card identities")
    projected_fields: tuple[str, ...] = (
        "prompt",
        "objects",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "selected move effect",
        "CommanderEngine.move_card",
    )
    replay_fixture: str = "fixed-private-hand-entry"
    test_modules: tuple[str, ...] = (
        "tests.test_fixed_public_zone_moves",
        "tests.test_hand_entry_expansion",
    )

    @staticmethod
    def _query(
        effect: Mapping[str, Any],
        *,
        actor: str | None = None,
    ) -> tuple[ObjectQuerySpec, ...]:
        from ..rules.hand_entry_followup import VERSIONED_HAND_ENTRY_FIELDS, decode_hand_entry_followup
        from ..rules.ordered_source_owner_hand_entry import OWNER_HAND_MOVE, original_owner_hand_move_shape

        allowed = {"op", "player", "query", "tapped", "prompt", *VERSIONED_HAND_ENTRY_FIELDS}
        if uses_distinct_land_entry(effect.get("query")) and (
            effect.get("tapped") is not False or set(effect) != {"op", "player", "query", "tapped"}
        ):
            raise SemanticChoiceError("Conditional entry counters require the original private hand choice")
        if actor is not None and OWNER_HAND_MOVE in effect:
            if (VERSIONED_HAND_ENTRY_FIELDS.intersection(effect) or not original_owner_hand_move_shape(
                    effect[OWNER_HAND_MOVE], effect.get("query"), effect.get("tapped"))):
                raise SemanticChoiceError("Original source-owner hand entry has an invalid shape")
            allowed.add(OWNER_HAND_MOVE)
        if (
            set(effect) - allowed
            or set(effect).intersection({"op", "player", "query", "tapped"})
            != {"op", "player", "query", "tapped"}
            or effect.get("op") != "put_card_from_hand"
            or effect.get("player")
            != (actor if actor is not None else "$controller")
            or type(effect.get("tapped")) is not bool
        ):
            raise SemanticChoiceError(
                "Private hand-entry effect has an invalid shape"
            )
        try:
            decode_hand_entry_followup(effect)
            queries = decode_hand_entry_queries(effect["query"], resolved=actor is not None)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticChoiceError(
                "Private hand-entry query is malformed"
            ) from exc
        return queries

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        try:
            query = bind_land_count_permanent_hand_query(effect.get("query"), context.query, context.actor)
            query = bind_attacking_creature_count_hand_query(query, context.query, context.actor)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if query is not effect.get("query"):
            effect = {**effect, "query": query}
        queries = self._query(effect, actor=context.actor)
        options = tuple(
            sorted(
                (row for row in context.query.objects(zones=("hand",), owner=context.actor)
                    if hand_entry_matches(row, queries, descriptor=effect["query"])),
                key=lambda row: row.ref,
            )
        )
        if not options:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="no matching card in hand",
            )
        legal_refs = tuple(row.ref for row in options)
        continuation_effect = FrozenMap(
            {
                **dict(effect),
                "_choice_actor": context.actor,
                "_choice_query": effect['query'],
                "_legal_logical_ids": {row.ref:row.logical_object_id for row in options},
                "_legal_refs": legal_refs,
                "_stack_label": context.stack_label,
            }
        )
        return requested_preparation(
            prompt=str(
                effect.get("prompt")
                or "You may put a matching card from your hand onto the battlefield."
            ),
            choice=ObjectChoice(
                field_name="card",
                legal_refs=legal_refs,
                zones=("hand",),
                minimum=0,
                optional=True,
                visibility="actor_private",
                owner_relation="actor",
                predicates=FrozenMap(effect['query']),
            ),
            public_context=FrozenMap(
                {
                    "stack": context.stack_ref,
                    "operation": self.operation,
                    "objects": [
                        {"id": row.ref, "name": row.printed_name}
                        for row in options
                    ],
                }
            ),
            continuation_effect=continuation_effect,
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        from ..rules.hand_entry_followup import decode_hand_entry_followup
        from ..rules.attacking_card_entry import attacking_entry_choice, decode_hand_attacking_entry
        from ..rules.ordered_source_owner_hand_entry import OWNER_HAND_MOVE, original_owner_hand_move_shape

        if (uses_distinct_land_entry(continuation.effect.get("_choice_query"))
                or uses_distinct_land_entry(continuation.effect.get("query"))):
            if (set(response) - {"action", "action_id", "choice_schema", "card"}
                    or continuation.effect.get("query") != continuation.effect.get("_choice_query")
                    or continuation.effect.get("tapped") is not False
                    or continuation.effect.get("_choice_actor") != continuation.semantic_frame.controller
                    or continuation.effect.get("player") != continuation.semantic_frame.controller):
                raise SemanticChoiceError("Choose only one of the original hand cards or decline")
        try:
            followup = decode_hand_entry_followup(continuation.effect)
            attacking = decode_hand_attacking_entry(continuation.effect)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        selected = str(response.get("card") or "")
        legal = {
            str(value) for value in continuation.effect.get("_legal_refs", ())
        }
        if selected and selected not in legal:
            raise SemanticChoiceError(
                "Selected card is not an authoritative private hand-entry option"
            )
        if not selected:
            return SemanticChoiceCompletion()
        actor = str(continuation.effect["_choice_actor"])
        try:
            descriptor = continuation.effect["_choice_query"]
            predicates = decode_hand_entry_queries(descriptor, resolved=True)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticChoiceError(
                "Private hand-entry continuation query is malformed"
            ) from exc
        identities = continuation.effect.get('_legal_logical_ids')
        if (followup is not None or attacking or hand_entry_query_capabilities(continuation.effect["_choice_query"])) and identities is None:
            raise SemanticChoiceError('Versioned private hand entry requires the sealed hand incarnation')
        if identities is not None and (
            not isinstance(identities, Mapping)
            or set(identities) != legal
            or any(not isinstance(value, str) or not value for value in identities.values())
        ):
            raise SemanticChoiceError('Private hand-entry continuation identities are malformed')
        row = query.object(selected, zones=("hand",))
        if (
            row is None
            or row.owner != actor
            or not hand_entry_matches(row, predicates, descriptor=descriptor)
            or (identities is not None and row.logical_object_id != identities.get(selected))
        ):
            raise SemanticChoiceError(
                "Selected object no longer satisfies the private hand-entry query"
            )
        tapped = continuation.effect.get("tapped")
        if type(tapped) is not bool:
            raise SemanticChoiceError(
                "Private hand-entry tapped policy is malformed"
            )
        move = {
            'op': 'move', 'card': selected, 'from': 'hand',
            'destination': 'battlefield', 'controller': actor, 'tapped': tapped,
            'expected_object_identity': row.logical_object_id,
            'hand_entry_query': continuation.effect['_choice_query'],
        }
        if OWNER_HAND_MOVE in continuation.effect:
            marker = continuation.effect[OWNER_HAND_MOVE]
            if followup is not None or attacking or not original_owner_hand_move_shape(
                    marker, move["hand_entry_query"], tapped):
                raise SemanticChoiceError("Original source-owner hand continuation has an invalid shape")
            move[OWNER_HAND_MOVE] = marker
        if followup is not None:
            move.update(schema_version=continuation.effect["schema_version"], followup=followup.to_dict())
        if attacking:
            return SemanticChoiceCompletion(prepend_effects=(FrozenMap(attacking_entry_choice(move)),))
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap(move),))



OBJECT_SELECTION_HANDLERS = (
    PutTypedCardFromHandHandler(),
    PutCardFromHandHandler(
        operation="put_land_from_hand",
        handler_id="choice.object.put-land-from-hand.v1",
        required_type="land",
        prompt="You may put a land card from your hand onto the battlefield.",
        event_code="land.put",
    ),
    PutCardFromHandHandler(
        operation="put_artifact_from_hand",
        handler_id="choice.object.put-artifact-from-hand.v1",
        required_type="artifact",
        prompt=(
            "You may put an artifact card from your hand onto the battlefield."
        ),
        event_code="artifact.put",
    ),
)
