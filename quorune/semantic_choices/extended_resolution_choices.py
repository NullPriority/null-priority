"""Fail-closed semantic choice handlers for extended resolution rule owners."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..rules.cycling_gy_batch_return import (
    DEPENDENCIES as CYCLING_GY_BATCH_RETURN_DEPS,
    FIELD as CYCLING_GY_BATCH_RETURN_FIELD,
    OPERATION as CYCLING_GY_BATCH_RETURN_OP,
    SPEC_FIELD as CYCLING_GY_BATCH_RETURN_SPEC_FIELD,
    complete_cycling_gy_batch_return,
    prepare_cycling_gy_batch_return,
)
from ..rules.dynamic_punisher_sacrifice import (
    DEPENDENCIES as DYNAMIC_PUNISHER_SACRIFICE_DEPS,
    FIELD as DYNAMIC_PUNISHER_SACRIFICE_FIELD,
    OPERATION as DYNAMIC_PUNISHER_SACRIFICE_OP,
    SPEC_FIELD as DYNAMIC_PUNISHER_SACRIFICE_SPEC_FIELD,
    complete_dynamic_punisher_sacrifice,
    prepare_dynamic_punisher_sacrifice,
)
from ..rules.enchanted_death_lesser_mv_hand import (
    DEPENDENCIES as ENCHANTED_DEATH_LESSER_MV_DEPS,
    FIELD as ENCHANTED_DEATH_LESSER_MV_FIELD,
    OPERATION as ENCHANTED_DEATH_LESSER_MV_OP,
    complete_enchanted_death_lesser_mv_hand,
    prepare_enchanted_death_lesser_mv_hand,
)
from ..rules.optional_pay_x_search import (
    DEPENDENCIES as OPTIONAL_PAY_X_SEARCH_DEPS,
    FIELD as OPTIONAL_PAY_X_SEARCH_FIELD,
    OPERATION as OPTIONAL_PAY_X_SEARCH_OP,
    SPEC_FIELD as OPTIONAL_PAY_X_SEARCH_SPEC_FIELD,
    complete_optional_pay_x_search,
    prepare_optional_pay_x_search,
)
from ..rules.turn_died_gy_batch_return import (
    DEPENDENCIES as TURN_DIED_GY_BATCH_RETURN_DEPS,
    FIELD as TURN_DIED_GY_BATCH_RETURN_FIELD,
    OPERATION as TURN_DIED_GY_BATCH_RETURN_OP,
    SPEC_FIELD as TURN_DIED_GY_BATCH_RETURN_SPEC_FIELD,
    complete_turn_died_gy_batch_return,
    prepare_turn_died_gy_batch_return,
)
from ..rules.unplayed_opponent_land_entry import (
    DEPENDENCIES as UNPLAYED_OPPONENT_LAND_ENTRY_DEPS,
    FIELD as UNPLAYED_OPPONENT_LAND_ENTRY_FIELD,
    OPERATION as UNPLAYED_OPPONENT_LAND_ENTRY_OP,
    SPEC_FIELD as UNPLAYED_OPPONENT_LAND_ENTRY_SPEC_FIELD,
    complete_unplayed_opponent_land_entry,
    prepare_unplayed_opponent_land_entry,
)
from .context import shared_host_from_context_29cd3880
from .model import SemanticChoiceError


def _call_prepare(fn, effect: Mapping[str, Any], context: Any) -> Any:
    if not isinstance(effect, Mapping):
        raise SemanticChoiceError("Semantic choice effect must be a mapping")
    try:
        return fn(effect, context)
    except SemanticChoiceError:
        raise
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc


def _call_complete(fn, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
    if not isinstance(response, Mapping):
        raise SemanticChoiceError("Semantic choice response must be a mapping")
    try:
        return fn(continuation, response, query)
    except SemanticChoiceError:
        raise
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class OptionalPayXSearchChoiceHandler:
    operation: str = OPTIONAL_PAY_X_SEARCH_OP
    handler_id: str = "choice.library.optional-pay-x-search.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 101.2", "CR 107.3", "CR 118.5", "CR 701.23a", "CR 701.23b")
    capability_dependencies: tuple[str, ...] = OPTIONAL_PAY_X_SEARCH_DEPS
    continuation_fields: tuple[str, ...] = (
        "op",
        OPTIONAL_PAY_X_SEARCH_FIELD,
        OPTIONAL_PAY_X_SEARCH_SPEC_FIELD,
        "_choice_actor",
        "_stack_label",
        "_source_ref",
        "_stage",
        "_maximum",
        "_x_value",
    )
    private_data: tuple[str, ...] = ("library search matches",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema",
        "stage",
        "subtype",
        "destination",
        "maximum",
        "x_value",
    )
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "resolve_optional_pay_x_search")
    replay_fixture: str = "optional-pay-x-subtype-search"
    test_modules: tuple[str, ...] = ("tests.test_optional_pay_x_search",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        return _call_prepare(prepare_optional_pay_x_search, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        return _call_complete(complete_optional_pay_x_search, continuation, response, query)


@dataclass(frozen=True, slots=True)
class DynamicPunisherSacrificeChoiceHandler:
    operation: str = DYNAMIC_PUNISHER_SACRIFICE_OP
    handler_id: str = "choice.sacrifice.dynamic-punisher.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 109.5", "CR 603.5", "CR 608.2c", "CR 701.17a")
    capability_dependencies: tuple[str, ...] = DYNAMIC_PUNISHER_SACRIFICE_DEPS
    continuation_fields: tuple[str, ...] = (
        "op",
        DYNAMIC_PUNISHER_SACRIFICE_FIELD,
        DYNAMIC_PUNISHER_SACRIFICE_SPEC_FIELD,
        "_choice_actor",
        "_affected_player",
        "_stack_label",
        "_permanent_count",
        "_sacrifice_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema",
        "affected_player",
        "permanent_count",
        "permanent_type",
    )
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "resolve_dynamic_punisher_sacrifice")
    replay_fixture: str = "dynamic-punisher-sacrifice"
    test_modules: tuple[str, ...] = ("tests.test_dynamic_punisher_sacrifice",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        return _call_prepare(prepare_dynamic_punisher_sacrifice, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        return _call_complete(complete_dynamic_punisher_sacrifice, continuation, response, query)


@dataclass(frozen=True, slots=True)
class TurnDiedGyBatchReturnChoiceHandler:
    operation: str = TURN_DIED_GY_BATCH_RETURN_OP
    handler_id: str = "choice.graveyard.turn-died-batch-return.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 603.5", "CR 608.2c")
    capability_dependencies: tuple[str, ...] = TURN_DIED_GY_BATCH_RETURN_DEPS
    continuation_fields: tuple[str, ...] = (
        "op",
        TURN_DIED_GY_BATCH_RETURN_FIELD,
        TURN_DIED_GY_BATCH_RETURN_SPEC_FIELD,
        "_choice_actor",
        "_stack_label",
        "_source_object_id",
        "_source_logical_object_id",
        "_eligible_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema", "eligible_count")
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "resolve_turn_died_gy_batch_return")
    replay_fixture: str = "turn-died-gy-batch-return"
    test_modules: tuple[str, ...] = ("tests.test_turn_died_gy_batch_return",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        return _call_prepare(prepare_turn_died_gy_batch_return, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        return _call_complete(complete_turn_died_gy_batch_return, continuation, response, query)


@dataclass(frozen=True, slots=True)
class CyclingGyBatchReturnChoiceHandler:
    operation: str = CYCLING_GY_BATCH_RETURN_OP
    handler_id: str = "choice.graveyard.cycling-batch-return.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 603.4", "CR 608.2b", "CR 702.29")
    capability_dependencies: tuple[str, ...] = CYCLING_GY_BATCH_RETURN_DEPS
    continuation_fields: tuple[str, ...] = (
        "op",
        CYCLING_GY_BATCH_RETURN_FIELD,
        CYCLING_GY_BATCH_RETURN_SPEC_FIELD,
        "_choice_actor",
        "_stack_label",
        "_source_object_id",
        "_source_logical_object_id",
        "_return_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "resolve_cycling_gy_batch_return")
    replay_fixture: str = "cycling-gy-batch-return"
    test_modules: tuple[str, ...] = ("tests.test_cycling_gy_batch_return",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        return _call_prepare(prepare_cycling_gy_batch_return, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        return _call_complete(complete_cycling_gy_batch_return, continuation, response, query)


@dataclass(frozen=True, slots=True)
class EnchantedDeathLesserMvHandChoiceHandler:
    operation: str = ENCHANTED_DEATH_LESSER_MV_OP
    handler_id: str = "choice.zone.enchanted-death-lesser-mv-hand.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 101.2",
        "CR 202.3",
        "CR 303.4f",
        "CR 400.7f",
        "CR 603.2",
        "CR 603.7",
        "CR 608.2b",
        "CR 903.3",
    )
    capability_dependencies: tuple[str, ...] = ENCHANTED_DEATH_LESSER_MV_DEPS
    continuation_fields: tuple[str, ...] = (
        "op",
        "player",
        ENCHANTED_DEATH_LESSER_MV_FIELD,
        "_choice_actor",
        "_death_mana_value",
        "_aura_source",
        "_options_fingerprint",
        "_legal_refs",
        "_legal_origins",
        "_legal_logical_ids",
        "_stack_label",
    )
    private_data: tuple[str, ...] = ("hand creature cards",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema",
        "death_mana_value",
        "origins",
    )
    mutation_path: tuple[str, ...] = (
        "DomainEffectIntent",
        "execute_enchanted_death_lesser_mv_hand",
    )
    replay_fixture: str = "enchanted-death-lesser-mv-hand"
    test_modules: tuple[str, ...] = ("tests.test_enchanted_death_lesser_mv_hand",)

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any) -> Any:
        if not isinstance(effect, Mapping):
            raise SemanticChoiceError("Semantic choice effect must be a mapping")
        try:
            return prepare_enchanted_death_lesser_mv_hand(host, effect, context)
        except SemanticChoiceError:
            raise
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc

    def complete_with_host(
        self,
        host: Any,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> Any:
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Semantic choice response must be a mapping")
        try:
            return complete_enchanted_death_lesser_mv_hand(host, continuation, response, query)
        except SemanticChoiceError:
            raise
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError(
                "Enchanted death lesser-MV choice requires a live host context"
            )
        return self.prepare_with_host(host, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError(
                "Enchanted death lesser-MV choice requires a live host context"
            )
        return self.complete_with_host(host, continuation, response, query)


@dataclass(frozen=True, slots=True)
class UnplayedOpponentLandEntryChoiceHandler:
    operation: str = UNPLAYED_OPPONENT_LAND_ENTRY_OP
    handler_id: str = "choice.library.unplayed-opponent-land-entry.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 101.2",
        "CR 205.3i",
        "CR 305.1",
        "CR 603.5",
        "CR 701.23a",
        "CR 701.23b",
    )
    capability_dependencies: tuple[str, ...] = UNPLAYED_OPPONENT_LAND_ENTRY_DEPS
    continuation_fields: tuple[str, ...] = (
        "op",
        UNPLAYED_OPPONENT_LAND_ENTRY_FIELD,
        UNPLAYED_OPPONENT_LAND_ENTRY_SPEC_FIELD,
        "_choice_actor",
        "_stack_label",
        "_source_logical_object_id",
        "_program_key",
        "_candidate_refs",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ("library search matches",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = (
        "DomainEffectIntent",
        "resolve_unplayed_opponent_land_entry",
    )
    replay_fixture: str = "unplayed-opponent-land-entry"
    test_modules: tuple[str, ...] = ("tests.test_unplayed_opponent_land_entry",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        return _call_prepare(prepare_unplayed_opponent_land_entry, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        return _call_complete(complete_unplayed_opponent_land_entry, continuation, response, query)


@dataclass(frozen=True, slots=True)
class SelfDeathNextUpkeepReturnChoiceHandler:
    operation: str = "schedule_self_death_next_upkeep_return"
    handler_id: str = "choice.zone.self-death-next-upkeep-return.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 603.3", "CR 603.7", "CR 608.2c")
    capability_dependencies: tuple[str, ...] = (
        "zone.return.self_death_optional_next_upkeep",
        "attachment.aura.typed_restriction",
        "effect.choice.optional_fixed",
        "trigger.delayed.fixed_object_action",
        "trigger.effect.fixed_event",
        "trigger.event.normalized_zone_change",
        "trigger.placement.apnap",
        "zone.change.destination_replacement",
        "zone.composition.destination_result",
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "self_death_next_upkeep_return",
        "_choice_actor",
        "_source_ref",
        "_owner",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = (
        "DomainEffectIntent",
        "schedule_self_death_next_upkeep_return",
    )
    replay_fixture: str = "self-death-next-upkeep-return"
    test_modules: tuple[str, ...] = ("tests.test_soulbond_death_return",)

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any) -> Any:
        from ..rules.soulbond_death_return import prepare_self_death_next_upkeep_return

        return prepare_self_death_next_upkeep_return(host, effect, context)

    def complete_with_host(
        self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any
    ) -> Any:
        from ..rules.soulbond_death_return import complete_self_death_next_upkeep_return

        return complete_self_death_next_upkeep_return(host, continuation, response, query)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError(
                "Self-death next-upkeep return choice requires a live host context"
            )
        return self.prepare_with_host(host, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError(
                "Self-death next-upkeep return choice requires a live host context"
            )
        return self.complete_with_host(host, continuation, response, query)


@dataclass(frozen=True, slots=True)
class PlaneswalkerEntryLoyaltyChoiceHandler:
    operation: str = "move_planeswalker_entry_loyalty_counter"
    handler_id: str = "choice.counter.planeswalker-entry-loyalty.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1b", "CR 400.7", "CR 603.4", "CR 608.2c")
    capability_dependencies: tuple[str, ...] = (
        "counter.movement.planeswalker_entry_loyalty",
        "counter.movement.fixed_single",
        "counter.producer.fixed_effect",
        "counter.placement.quantity_replacement",
        "trigger.effect.fixed_event",
        "trigger.placement.apnap",
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "planeswalker_entry_loyalty_counter_version",
        "_choice_actor",
        "_source_ref",
        "_source_identity",
        "_recipient_ref",
        "_recipient_identity",
        "_stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = (
        "DomainEffectIntent",
        "move_planeswalker_entry_loyalty_counter",
    )
    replay_fixture: str = "planeswalker-entry-loyalty-counter"
    test_modules: tuple[str, ...] = ("tests.test_planeswalker_entry_loyalty_counter",)

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any) -> Any:
        from ..replacement.immutable import FrozenMap
        from .model import ScalarChoice, requested_preparation

        src_ref = str(getattr(context, "source_ref", "") or effect.get("source_ref") or "")
        src_card = host.state.cards.get(getattr(context, "source_object_id", ""))
        src_id = str(getattr(src_card, "logical_object_id", "") or effect.get("source_identity") or "")
        rec_ref = str(effect.get("recipient_ref") or getattr(context, "event_object_ref", "") or "")
        rec_card = next((c for c in host.state.cards.values() if c.ref == rec_ref), None)
        rec_id = str(getattr(rec_card, "logical_object_id", "") or effect.get("recipient_identity") or "")
        if not src_ref or not src_id or not rec_ref or not rec_id:
            raise SemanticChoiceError("Planeswalker entry loyalty choice requires source and recipient identities")
        continuation = FrozenMap({
            "op": self.operation,
            "planeswalker_entry_loyalty_counter_version": 1,
            "_choice_actor": context.actor,
            "_source_ref": src_ref,
            "_source_identity": src_id,
            "_recipient_ref": rec_ref,
            "_recipient_identity": rec_id,
            "_stack_ref": str(getattr(context, "stack_ref", "") or ""),
        })
        return requested_preparation(
            prompt="Move a loyalty counter onto the entering planeswalker?",
            choice=ScalarChoice(field_name="choice", legal_values=("move", "decline"), optional=True),
            public_context=FrozenMap({
                "source_ref": src_ref,
                "recipient_ref": rec_ref,
                "operation": self.operation,
            }),
            continuation_effect=continuation,
        )

    def complete_with_host(self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        from ..semantic_runtime.domain_intent import DomainEffectIntent
        from .model import intent_completion

        del host, query
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Loyalty choice response must be a mapping")
        choice = str(response.get("choice") or "decline")
        if choice not in {"move", "decline"}:
            raise SemanticChoiceError(f"Unsupported loyalty movement choice: {choice!r}")
        eff = continuation.effect
        return intent_completion(
            intent=DomainEffectIntent(
                operation=self.operation,
                actor=str(eff["_choice_actor"]),
                effect={
                    "op": self.operation,
                    "source_ref": str(eff["_source_ref"]),
                    "source_identity": str(eff["_source_identity"]),
                    "recipient_ref": str(eff["_recipient_ref"]),
                    "recipient_identity": str(eff["_recipient_identity"]),
                    "choice": choice,
                    "stack_ref": str(eff["_stack_ref"]) or None,
                },
                reason=self.operation,
            )
        )

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError("Planeswalker entry loyalty choice requires a live host context")
        return self.prepare_with_host(host, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError("Planeswalker entry loyalty choice requires a live host context")
        return self.complete_with_host(host, continuation, response, query)


@dataclass(frozen=True, slots=True)
class RevealTopSplitHandGraveyardChoiceHandler:
    operation: str = "reveal_top_split_hand_graveyard"
    handler_id: str = "choice.library.reveal-top-split-hand-graveyard.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.2", "CR 400.3", "CR 608.2c", "CR 701.16")
    capability_dependencies: tuple[str, ...] = (
        "library.select.reveal_top_split_hand_graveyard_life",
        "library.select.fixed_controller",
        "zone.change.destination_replacement",
        "life.change.effect",
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "reveal_top_split_hand_graveyard_version",
        "reveal_top_split_hand_graveyard",
        "_choice_actor",
        "_candidate_refs",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = (
        "DomainEffectIntent",
        "reveal_top_split_hand_graveyard",
    )
    replay_fixture: str = "reveal-top-split-hand-graveyard"
    test_modules: tuple[str, ...] = ("tests.test_reveal_top_split_hand_graveyard",)

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any) -> Any:
        from ..replacement.immutable import FrozenMap
        from ..rules.reveal_top_split_hand_graveyard import SPEC_FIELD, parse_reveal_top_split_hand_graveyard_effect
        from .model import ScalarChoice, intent_completion, requested_preparation
        from ..semantic_runtime.domain_intent import DomainEffectIntent

        spec = parse_reveal_top_split_hand_graveyard_effect(effect)
        player = host.state.players.get(context.actor)
        lib = list(getattr(player, "zones", {}).get("library", ())) if player is not None else []
        top_ids = lib[-spec.look_count:] if spec.look_count > 0 else []
        top_refs = tuple(host.state.cards[oid].ref for oid in reversed(top_ids) if oid in host.state.cards)
        if len(top_refs) <= 1:
            selected = top_refs[0] if top_refs else None
            return intent_completion(
                intent=DomainEffectIntent(
                    operation=self.operation,
                    actor=context.actor,
                    effect={
                        **dict(effect),
                        "selected_hand_ref": selected,
                        "source_ref": getattr(context, "source_ref", None),
                    },
                    reason=self.operation,
                )
            )
        continuation = FrozenMap({
            "op": self.operation,
            "reveal_top_split_hand_graveyard_version": 1,
            SPEC_FIELD: effect[SPEC_FIELD],
            "_choice_actor": context.actor,
            "_candidate_refs": top_refs,
            "_source_ref": str(getattr(context, "source_ref", "") or ""),
        })
        return requested_preparation(
            prompt="Choose a revealed card to put into your hand.",
            choice=ScalarChoice(field_name="selected_hand_ref", legal_values=top_refs, optional=False),
            public_context=FrozenMap({
                "revealed_refs": list(top_refs),
                "operation": self.operation,
            }),
            continuation_effect=continuation,
        )

    def complete_with_host(self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        from ..rules.reveal_top_split_hand_graveyard import SPEC_FIELD
        from ..semantic_runtime.domain_intent import DomainEffectIntent
        from .model import intent_completion

        del host
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Reveal-top split response must be a mapping")
        eff = continuation.effect
        actor = str(eff["_choice_actor"])
        active_seats = getattr(query, "active_seats", None)
        if active_seats is not None and actor not in active_seats:
            raise SemanticChoiceError("Reveal-top split actor is no longer active")
        candidates = tuple(eff["_candidate_refs"])
        chosen = response.get("selected_hand_ref")
        if chosen not in candidates:
            raise SemanticChoiceError("Selected card must match one of the revealed top cards")
        return intent_completion(
            intent=DomainEffectIntent(
                operation=self.operation,
                actor=actor,
                effect={
                    "op": self.operation,
                    "reveal_top_split_hand_graveyard_version": 1,
                    SPEC_FIELD: eff[SPEC_FIELD],
                    "selected_hand_ref": chosen,
                    "source_ref": str(eff["_source_ref"]) or None,
                },
                reason=self.operation,
            )
        )

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError("Reveal-top split choice requires a live host context")
        return self.prepare_with_host(host, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError("Reveal-top split choice requires a live host context")
        return self.complete_with_host(host, continuation, response, query)


@dataclass(frozen=True, slots=True)
class EtbLookTopKeepOneMillRestChoiceHandler:
    operation: str = "etb_look_top_keep_one_mill_rest"
    handler_id: str = "choice.library.etb-look-top-keep-one-mill-rest.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.2", "CR 400.3", "CR 608.2c", "CR 701.13")
    capability_dependencies: tuple[str, ...] = (
        "library.select.fixed_controller",
        "zone.change.destination_replacement",
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "etb_look_top_keep_one_mill_rest_version",
        "etb_look_top_keep_one_mill_rest",
        "_choice_actor",
        "_candidate_refs",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ("looked_refs",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "etb_look_top_keep_one_mill_rest")
    replay_fixture: str = "etb-look-top-keep-one-mill-rest"
    test_modules: tuple[str, ...] = ("tests.test_etb_look_top_keep_one_mill_rest",)

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any) -> Any:
        from ..replacement.immutable import FrozenMap
        from ..rules.etb_look_top_keep_one_mill_rest import (
            FIELD,
            SPEC_FIELD,
            parse_etb_look_top_keep_one_mill_rest_effect,
        )
        from ..semantic_runtime.domain_intent import DomainEffectIntent
        from .model import ScalarChoice, intent_completion, requested_preparation

        spec = parse_etb_look_top_keep_one_mill_rest_effect(
            {k: v for k, v in effect.items() if k != "_runtime_source"}
        )
        player = host.state.players.get(context.actor)
        lib = list(getattr(player, "zones", {}).get("library", ())) if player is not None else []
        top_ids = lib[-spec.look_count:] if spec.look_count > 0 else []
        top_refs = tuple(host.state.cards[oid].ref for oid in reversed(top_ids) if oid in host.state.cards)
        if not top_refs:
            return intent_completion(
                intent=DomainEffectIntent(
                    operation=self.operation,
                    actor=context.actor,
                    effect={**dict(effect), "kept_ref": None},
                    reason=self.operation,
                )
            )
        continuation = FrozenMap({
            "op": self.operation,
            FIELD: effect[FIELD],
            SPEC_FIELD: effect[SPEC_FIELD],
            "_choice_actor": context.actor,
            "_candidate_refs": top_refs,
            "_source_ref": str(getattr(context, "source_ref", "") or ""),
        })
        return requested_preparation(
            prompt="Choose a looked-at card to keep on top of your library.",
            choice=ScalarChoice(field_name="kept_ref", legal_values=top_refs, optional=True),
            public_context=FrozenMap({"operation": self.operation}),
            continuation_effect=continuation,
        )

    def complete_with_host(self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        from ..rules.etb_look_top_keep_one_mill_rest import FIELD, SPEC_FIELD
        from ..semantic_runtime.domain_intent import DomainEffectIntent
        from .model import intent_completion

        del host
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Look-top keep-one response must be a mapping")
        eff = continuation.effect
        actor = str(eff["_choice_actor"])
        active_seats = getattr(query, "active_seats", None)
        if active_seats is not None and actor not in active_seats:
            raise SemanticChoiceError("Look-top keep-one actor is no longer active")
        candidates = tuple(eff["_candidate_refs"])
        chosen = response.get("kept_ref")
        if chosen is not None and chosen not in candidates:
            raise SemanticChoiceError("Kept card must match one of the looked-at top cards")
        return intent_completion(
            intent=DomainEffectIntent(
                operation=self.operation,
                actor=actor,
                effect={
                    "op": self.operation,
                    FIELD: eff[FIELD],
                    SPEC_FIELD: eff[SPEC_FIELD],
                    "kept_ref": chosen,
                },
                reason=self.operation,
            )
        )

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError("Look-top keep-one choice requires a live host context")
        return self.prepare_with_host(host, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError("Look-top keep-one choice requires a live host context")
        return self.complete_with_host(host, continuation, response, query)


@dataclass(frozen=True, slots=True)
class EtbOpponentSacrificeUnlessPayChoiceHandler:
    operation: str = "etb_opponent_sacrifice_unless_pay"
    handler_id: str = "choice.sacrifice.etb-opponent-unless-pay.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 101.4", "CR 118.12", "CR 603.2", "CR 608.2c", "CR 614.6", "CR 701.17a")
    capability_dependencies: tuple[str, ...] = (
        "choice.affected_player.fixed_sacrifice",
        "effect.choice.optional_fixed_mana_payment",
        "trigger.event.normalized_zone_change",
        "trigger.placement.apnap",
        "zone.change.destination_replacement",
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "etb_opponent_sacrifice_unless_pay_version",
        "etb_opponent_sacrifice_unless_pay",
        "player",
        "_controller",
        "_opponent_queue",
        "_decisions_acc",
        "_choice_actor",
        "_affected_player",
        "_stack_label",
        "_payable",
        "_sacrifice_candidates",
    )
    requires_round_responder: bool = True
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt", "legal_actions.choice_schema", "affected_player", "generic_mana_cost", "permanent_type", "payable",
    )
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "resolve_etb_opponent_sacrifice_unless_pay")
    replay_fixture: str = "etb-opponent-sacrifice-unless-pay"
    test_modules: tuple[str, ...] = ("tests.test_etb_opponent_sacrifice_unless_pay",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        from ..rules.etb_opponent_sacrifice_unless_pay import prepare_etb_opponent_sacrifice_unless_pay

        return _call_prepare(prepare_etb_opponent_sacrifice_unless_pay, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        from ..rules.etb_opponent_sacrifice_unless_pay import complete_etb_opponent_sacrifice_unless_pay

        return _call_complete(complete_etb_opponent_sacrifice_unless_pay, continuation, response, query)


@dataclass(frozen=True, slots=True)
class EtbHandExileUntilLtbChoiceHandler:
    operation: str = "etb_hand_exile_until_ltb"
    handler_id: str = "choice.exile.etb-hand-until-ltb.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 603.10", "CR 607.2a", "CR 608.2b", "CR 610.3")
    capability_dependencies: tuple[str, ...] = (
        "choice.target_hand.fixed_inspection_move",
        "zone.exile.linked_ability_pair",
        "zone.exile_until_source_departure.fixed",
        "target.revalidate_resolution",
        "trigger.event.normalized_zone_change",
        "trigger.effect.fixed_event",
        "trigger.placement.apnap",
        "zone.change.destination_replacement",
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "etb_hand_exile_until_ltb_version",
        "etb_hand_exile_until_ltb",
        "target",
        "_choice_actor",
        "_target_player",
        "_stack_label",
        "_source_object_id",
        "_source_logical_object_id",
        "_hand_incarnations",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema", "target_player", "objects")
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "resolve_etb_hand_exile")
    replay_fixture: str = "etb-hand-exile-until-ltb"
    test_modules: tuple[str, ...] = ("tests.test_etb_hand_exile_until_ltb",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        from ..rules.etb_hand_exile_until_ltb import prepare_etb_hand_exile

        return _call_prepare(prepare_etb_hand_exile, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        from ..rules.etb_hand_exile_until_ltb import complete_etb_hand_exile

        return _call_complete(complete_etb_hand_exile, continuation, response, query)


@dataclass(frozen=True, slots=True)
class EtbEachKindCounterAdjustChoiceHandler:
    operation: str = "adjust_each_counter_kind_on_target"
    handler_id: str = "choice.counter.etb-each-kind-adjust.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.3", "CR 115.6", "CR 122.1", "CR 122.6", "CR 603.2", "CR 608.2b", "CR 616.1")
    capability_dependencies: tuple[str, ...] = (
        "counter.placement.quantity_replacement",
        "counter.producer.fixed_effect",
        "counter.producer.target_each_kind_increment",
        "counter.removal.fixed_effect",
        "target.revalidate_resolution",
        "trigger.effect.fixed_event",
        "trigger.placement.apnap",
    )
    continuation_fields: tuple[str, ...] = (
        "op", "schema_version", "target", "source", "_choice_actor", "_reason", "_counter_kinds", "_replacement_selections",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema", "target", "counter_kinds")
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "resolve_etb_each_kind_counter_adjust")
    replay_fixture: str = "etb-each-kind-counter-adjust"
    test_modules: tuple[str, ...] = ("tests.test_etb_each_kind_counter_adjust",)

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any) -> Any:
        from ..rules.etb_each_kind_counter_adjust import prepare_etb_each_kind_counter_adjust
        clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
        return prepare_etb_each_kind_counter_adjust(host, clean, context)

    def complete_with_host(self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        from ..rules.etb_each_kind_counter_adjust import complete_etb_each_kind_counter_adjust
        return complete_etb_each_kind_counter_adjust(host, continuation, response, query)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError("Each-kind counter adjustment choice requires a live host context")
        return self.prepare_with_host(host, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError("Each-kind counter adjustment choice requires a live host context")
        return self.complete_with_host(host, continuation, response, query)


@dataclass(frozen=True, slots=True)
class EtbSacrificeUnlessRandomDiscardChoiceHandler:
    operation: str = "etb_sacrifice_unless_random_discard"
    handler_id: str = "choice.sacrifice.etb-unless-random-discard.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 118.12", "CR 400.7", "CR 603.3", "CR 608.2g", "CR 701.9", "CR 701.17a")
    capability_dependencies: tuple[str, ...] = (
        "zone.discard.fixed_random",
        "permanent.sacrifice.fixed_source",
        "choice.affected_player.fixed_sacrifice",
        "trigger.event.normalized_zone_change",
        "trigger.placement.apnap",
        "zone.change.destination_replacement",
    )
    continuation_fields: tuple[str, ...] = (
        "op", "etb_sacrifice_unless_random_discard_version", "etb_sacrifice_unless_random_discard",
        "_choice_actor", "_stack_label", "_source_object_id", "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ("actor hand cards",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "resolve_etb_sacrifice_unless_random_discard")
    replay_fixture: str = "etb-sacrifice-unless-random-discard"
    test_modules: tuple[str, ...] = ("tests.test_etb_sacrifice_unless_random_discard",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        from ..rules.etb_sacrifice_unless_random_discard import prepare_etb_sacrifice_unless_random_discard
        clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
        return _call_prepare(prepare_etb_sacrifice_unless_random_discard, clean, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        from ..rules.etb_sacrifice_unless_random_discard import complete_etb_sacrifice_unless_random_discard
        return _call_complete(complete_etb_sacrifice_unless_random_discard, continuation, response, query)


@dataclass(frozen=True, slots=True)
class EachPlayerDrawUpToOrGainLifeChoiceHandler:
    operation: str = "each_player_draw_up_to_or_gain_life"
    handler_id: str = "choice.draw.each-player-up-to-or-gain-life.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 101.4", "CR 119.1", "CR 121.4", "CR 608.2c", "CR 614.6")
    capability_dependencies: tuple[str, ...] = (
        "zone.draw.library_to_hand",
        "life.change.effect",
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "each_player_draw_up_to_or_gain_life_version",
        "each_player_draw_up_to_or_gain_life",
        "player",
        "_choice_controller",
        "_stack_label",
        "_source_ref",
        "_current_seat",
        "_remaining_seats",
        "_draw_counts_by_player",
    )
    requires_round_responder: bool = True
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema", "deciding_player", "max_draws", "life_per_skipped")
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "resolve_each_player_draw_up_to_or_gain_life")
    replay_fixture: str = "each-player-draw-up-to-or-gain-life"
    test_modules: tuple[str, ...] = ("tests.test_each_player_draw_up_to_or_gain_life",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        from ..rules.each_player_draw_up_to_or_gain_life import prepare_each_player_draw_up_to_or_gain_life
        clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
        return _call_prepare(prepare_each_player_draw_up_to_or_gain_life, clean, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        from ..rules.each_player_draw_up_to_or_gain_life import complete_each_player_draw_up_to_or_gain_life
        return _call_complete(complete_each_player_draw_up_to_or_gain_life, continuation, response, query)


@dataclass(frozen=True, slots=True)
class TapAnyNumberCreaturesGainLifeChoiceHandler:
    operation: str = "tap_any_number_creatures_gain_life"
    handler_id: str = "choice.permanent.tap-any-number-creatures-gain-life.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 119.1", "CR 302.1", "CR 608.2c", "CR 701.21a")
    capability_dependencies: tuple[str, ...] = (
        "permanent.tap.effect",
        "life.change.effect",
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "tap_any_number_creatures_gain_life_version",
        "tap_any_number_creatures_gain_life",
        "_choice_actor",
        "_reason",
        "_source_ref",
        "_candidate_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema", "life_per_creature")
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "resolve_tap_any_number_creatures_gain_life")
    replay_fixture: str = "tap-any-number-creatures-gain-life"
    test_modules: tuple[str, ...] = ("tests.test_tap_any_number_creatures_gain_life",)

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any) -> Any:
        from ..rules.tap_any_number_creatures_gain_life import prepare_tap_any_number_creatures_gain_life
        clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
        return prepare_tap_any_number_creatures_gain_life(host, clean, context)

    def complete_with_host(self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        from ..rules.tap_any_number_creatures_gain_life import complete_tap_any_number_creatures_gain_life
        return complete_tap_any_number_creatures_gain_life(host, continuation, response, query)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError("Tap-any-number-creatures choice requires a live host context")
        return self.prepare_with_host(host, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError("Tap-any-number-creatures choice requires a live host context")
        return self.complete_with_host(host, continuation, response, query)


@dataclass(frozen=True, slots=True)
class EtbAnyPlayerSacLandTopLibraryChoiceHandler:
    operation: str = "etb_any_player_sac_land_top_library"
    handler_id: str = "choice.sacrifice.etb-any-player-land-top-library.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 101.4", "CR 400.7", "CR 603.2", "CR 608.2c", "CR 701.17a")
    capability_dependencies: tuple[str, ...] = (
        "choice.affected_player.fixed_sacrifice",
        "trigger.event.normalized_zone_change",
        "trigger.placement.apnap",
        "zone.change.destination_replacement",
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "etb_any_player_sac_land_top_library_version",
        "etb_any_player_sac_land_top_library",
        "player",
        "_controller",
        "_player_queue",
        "_decisions_acc",
        "_stack_label",
        "_source_object_id",
        "_source_logical_object_id",
    )
    requires_round_responder: bool = True
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema", "player")
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "resolve_etb_any_player_sac_land_top_library")
    replay_fixture: str = "etb-any-player-sac-land-top-library"
    test_modules: tuple[str, ...] = ("tests.test_etb_any_player_sac_land_top_library",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        from ..rules.etb_any_player_sac_land_top_library import prepare_etb_any_player_sac_land_top_library
        clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
        return _call_prepare(prepare_etb_any_player_sac_land_top_library, clean, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        from ..rules.etb_any_player_sac_land_top_library import complete_etb_any_player_sac_land_top_library
        return _call_complete(complete_etb_any_player_sac_land_top_library, continuation, response, query)


@dataclass(frozen=True, slots=True)
class UpkeepDestroyLeastPowerChoiceHandler:
    operation: str = "upkeep_destroy_least_power_self_sac"
    handler_id: str = "choice.destroy.upkeep-least-power.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 603.2", "CR 608.2c", "CR 701.7a", "CR 702.12")
    capability_dependencies: tuple[str, ...] = (
        "permanent.destroy.effect",
        "permanent.destroy.fixed_set",
        "permanent.destroy.regeneration_prohibition",
        "trigger.effect.fixed_event",
        "trigger.placement.apnap",
        "zone.change.destination_replacement",
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "upkeep_destroy_least_power_self_sac_version",
        "upkeep_destroy_least_power_self_sac",
        "_choice_actor",
        "_reason",
        "_candidate_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "resolve_upkeep_destroy_least_power")
    replay_fixture: str = "upkeep-destroy-least-power-self-sac"
    test_modules: tuple[str, ...] = ("tests.test_upkeep_destroy_least_power_self_sac",)

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any) -> Any:
        from ..replacement.immutable import FrozenMap
        from ..rules.upkeep_destroy_least_power_self_sac import (
            FIELD,
            SPEC_FIELD,
            eligible_least_power_creatures,
        )
        from ..semantic_runtime.domain_intent import DomainEffectIntent
        from .model import ObjectChoice, automatic_preparation, requested_preparation

        clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
        base_effect = {"op": self.operation, FIELD: clean[FIELD], SPEC_FIELD: clean[SPEC_FIELD]}
        _least_power, tied = eligible_least_power_creatures(host)
        refs = tuple(str(card.ref) for card in tied)
        if len(refs) <= 1:
            return automatic_preparation(
                reason="zero or one eligible least-power creature",
                intent=DomainEffectIntent(
                    operation=self.operation,
                    actor=context.actor,
                    effect={**base_effect, "chosen_ref": refs[0] if refs else None},
                    reason=str(getattr(context, "stack_label", self.operation)),
                ),
            )
        return requested_preparation(
            prompt="Choose a creature with the least power to destroy (it can't be regenerated).",
            choice=ObjectChoice(field_name="objects", zones=("battlefield",), legal_refs=refs, minimum=1, maximum=1),
            public_context=FrozenMap({"operation": self.operation, "least_power": _least_power}),
            continuation_effect=FrozenMap({
                **base_effect,
                "_choice_actor": context.actor,
                "_reason": str(getattr(context, "stack_label", self.operation)),
                "_candidate_refs": refs,
            }),
        )

    def complete_with_host(self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        from ..rules.upkeep_destroy_least_power_self_sac import FIELD, SPEC_FIELD
        from ..semantic_runtime.domain_intent import DomainEffectIntent
        from .model import intent_completion

        del host
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Upkeep destroy least power response must be a mapping")
        eff = continuation.effect
        actor = str(eff["_choice_actor"])
        active_seats = getattr(query, "active_seats", None)
        if active_seats is not None and actor not in active_seats:
            raise SemanticChoiceError("Upkeep destroy least power actor is no longer active")
        candidates = tuple(str(r) for r in eff["_candidate_refs"])
        selected = response.get("objects")
        if not isinstance(selected, (list, tuple)) or len(selected) != 1 or str(selected[0]) not in candidates:
            raise SemanticChoiceError("Choose exactly one eligible least-power creature")
        return intent_completion(
            intent=DomainEffectIntent(
                operation=self.operation,
                actor=actor,
                effect={"op": self.operation, FIELD: eff[FIELD], SPEC_FIELD: eff[SPEC_FIELD], "chosen_ref": str(selected[0])},
                reason=str(eff["_reason"]),
            )
        )

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError("Upkeep destroy least power choice requires a live host context")
        return self.prepare_with_host(host, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError("Upkeep destroy least power choice requires a live host context")
        return self.complete_with_host(host, continuation, response, query)


@dataclass(frozen=True, slots=True)
class UpkeepCounterSetPtKeywordChoiceHandler:
    operation: str = "upkeep_counter_set_pt_keyword"
    handler_id: str = "choice.counter.upkeep-set-pt-keyword.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1d", "CR 122.1", "CR 603.2", "CR 603.5", "CR 608.2b", "CR 613.1f", "CR 613.4b")
    capability_dependencies: tuple[str, ...] = (
        "counter.producer.fixed_effect",
        "target.revalidate_resolution",
        "trigger.effect.fixed_event",
        "trigger.placement.apnap",
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "upkeep_counter_set_pt_keyword_version",
        "upkeep_counter_set_pt_keyword_spec",
        "target",
        "_choice_actor",
        "_source_id",
        "_reason",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "resolve_upkeep_counter_set_pt_keyword")
    replay_fixture: str = "upkeep-counter-set-pt-keyword"
    test_modules: tuple[str, ...] = ("tests.test_upkeep_counter_and_mill_copy_e2e",)

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any) -> Any:
        from ..replacement.immutable import FrozenMap
        from ..rules.upkeep_counter_and_mill_copy import (
            AVEN_FIELD,
            AVEN_SPEC_FIELD,
            UpkeepCounterSetPtKeywordSpec,
            _is_live_creature,
        )
        from ..semantic_runtime.domain_intent import DomainEffectIntent
        from .model import ScalarChoice, automatic_preparation, requested_preparation

        clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
        runtime_source = effect.get("_runtime_source") or {}
        source_id = str(
            clean.get("source_id")
            or runtime_source.get("object_id")
            or getattr(context, "source_object_id", "")
            or ""
        )
        target_ref = str(clean.get("target_ref") or clean.get("target") or "")
        if not source_id or not target_ref:
            raise SemanticChoiceError("Upkeep counter set P/T and keyword choice requires source and target")
        spec = UpkeepCounterSetPtKeywordSpec.from_dict(clean[AVEN_SPEC_FIELD])
        reason = str(getattr(context, "stack_label", self.operation))
        actor = str(getattr(context, "actor", "") or "")
        controller = str(getattr(context, "stack_controller", "") or actor)
        if not actor or actor != controller or actor not in host.active_seats:
            raise SemanticChoiceError("Only the controlling player may respond to upkeep counter choice")
        target = next((card for card in host.state.cards.values() if card.ref == target_ref), None)
        if (
            target is None
            or target.zone != "battlefield"
            or target.phased_out
            or not _is_live_creature(host, target)
        ):
            return automatic_preparation(
                reason="target is no longer a legal creature on the battlefield",
                intent=DomainEffectIntent(
                    operation=self.operation,
                    actor=actor,
                    effect={
                        "op": self.operation,
                        AVEN_FIELD: clean[AVEN_FIELD],
                        AVEN_SPEC_FIELD: clean[AVEN_SPEC_FIELD],
                        "target": target_ref,
                        "source_id": source_id,
                        "accept": False,
                    },
                    reason=reason,
                ),
            )
        if not spec.optional:
            return automatic_preparation(
                reason="mandatory upkeep counter placement",
                intent=DomainEffectIntent(
                    operation=self.operation,
                    actor=actor,
                    effect={
                        "op": self.operation,
                        AVEN_FIELD: clean[AVEN_FIELD],
                        AVEN_SPEC_FIELD: clean[AVEN_SPEC_FIELD],
                        "target": target.ref,
                        "source_id": source_id,
                        "accept": True,
                    },
                    reason=reason,
                ),
            )
        return requested_preparation(
            prompt=(
                f"Put a {spec.counter_name} counter on {target.ref} "
                f"(sets base P/T to {spec.base_power}/{spec.base_toughness} and grants {spec.keyword})?"
            ),
            choice=ScalarChoice(
                field_name="choice",
                legal_values=("accept", "decline"),
                optional=True,
            ),
            public_context=FrozenMap({
                "operation": self.operation,
                "source_ref": str(getattr(context, "source_ref", "") or ""),
                "target_ref": target.ref,
                "counter_name": spec.counter_name,
            }),
            continuation_effect=FrozenMap({
                "op": self.operation,
                AVEN_FIELD: clean[AVEN_FIELD],
                AVEN_SPEC_FIELD: clean[AVEN_SPEC_FIELD],
                "target": target.ref,
                "_choice_actor": actor,
                "_source_id": source_id,
                "_reason": reason,
            }),
        )

    def complete_with_host(self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        from ..rules.upkeep_counter_and_mill_copy import AVEN_FIELD, AVEN_SPEC_FIELD
        from ..semantic_runtime.domain_intent import DomainEffectIntent
        from .model import intent_completion

        del host
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Upkeep counter set P/T and keyword response must be a mapping")
        eff = continuation.effect
        actor = str(eff["_choice_actor"])
        active_seats = getattr(query, "active_seats", None)
        if active_seats is not None and actor not in active_seats:
            raise SemanticChoiceError("Upkeep counter set P/T and keyword actor is no longer active")
        raw_choice = response.get("choice")
        if raw_choice is None:
            choice = "decline"
        elif type(raw_choice) is str:
            choice = raw_choice or "decline"
        else:
            raise SemanticChoiceError(f"Unsupported upkeep counter choice: {raw_choice!r}")
        if choice not in {"accept", "decline"}:
            raise SemanticChoiceError(f"Unsupported upkeep counter choice: {choice!r}")
        return intent_completion(
            intent=DomainEffectIntent(
                operation=self.operation,
                actor=actor,
                effect={
                    "op": self.operation,
                    AVEN_FIELD: eff[AVEN_FIELD],
                    AVEN_SPEC_FIELD: eff[AVEN_SPEC_FIELD],
                    "target": str(eff["target"]),
                    "source_id": str(eff["_source_id"]),
                    "accept": choice == "accept",
                },
                reason=str(eff["_reason"]),
            )
        )

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError("Upkeep counter set P/T and keyword choice requires a live host context")
        return self.prepare_with_host(host, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError("Upkeep counter set P/T and keyword choice requires a live host context")
        return self.complete_with_host(host, continuation, response, query)


@dataclass(frozen=True, slots=True)
class UpkeepEachMillExileCopyChoiceHandler:
    operation: str = "upkeep_each_mill_exile_copy"
    handler_id: str = "choice.copy.upkeep-each-mill-exile.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 603.2", "CR 603.5", "CR 608.2b", "CR 701.13a", "CR 707.2", "CR 707.9a")
    capability_dependencies: tuple[str, ...] = (
        "continuous.resolution.graveyard_exile_self_copy",
        "trigger.effect.fixed_event",
        "trigger.placement.apnap",
        "zone.change.destination_replacement",
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "upkeep_each_mill_exile_copy_version",
        "upkeep_each_mill_exile_copy_spec",
        "_stage",
        "_choice_actor",
        "_source_id",
        "_source_logical_object_id",
        "_semantic_key",
        "_eligible_cards",
        "_stack_ref",
        "_reason",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "resolve_upkeep_each_mill_exile_copy")
    replay_fixture: str = "upkeep-each-mill-exile-copy"
    test_modules: tuple[str, ...] = ("tests.test_upkeep_counter_and_mill_copy_e2e",)

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any) -> Any:
        from ..replacement.immutable import FrozenMap
        from ..rules.upkeep_counter_and_mill_copy import (
            SHADOW_KIN_FIELD,
            SHADOW_KIN_SPEC_FIELD,
            UpkeepEachMillExileCopySpec,
            _live_eligible_from_snapshots,
        )
        from ..semantic_runtime.domain_intent import DomainEffectIntent
        from .model import ObjectChoice, automatic_preparation, requested_preparation

        if not isinstance(effect, Mapping):
            raise SemanticChoiceError("Upkeep each-player mill exile copy effect must be a mapping")
        stage = effect.get("_stage")
        if stage not in (None, "mill", "choose"):
            raise SemanticChoiceError(f"Unsupported upkeep each-player mill exile copy stage: {stage!r}")
        clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
        runtime_source = effect.get("_runtime_source") or {}
        base_effect = {
            "op": self.operation,
            SHADOW_KIN_FIELD: clean[SHADOW_KIN_FIELD],
            SHADOW_KIN_SPEC_FIELD: clean[SHADOW_KIN_SPEC_FIELD],
        }
        try:
            spec = UpkeepEachMillExileCopySpec.from_dict(base_effect[SHADOW_KIN_SPEC_FIELD])
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        controller = str(getattr(context, "stack_controller", "") or getattr(context, "actor", "") or "")
        responder = str(getattr(context, "actor", "") or controller)
        if not controller or controller not in host.active_seats or controller not in host.state.players:
            raise SemanticChoiceError("Upkeep each-player mill exile copy requires an active controller")
        if responder != controller:
            raise SemanticChoiceError("Only the controlling player may respond to upkeep mill exile copy")
        source_id = str(
            clean.get("_source_id")
            or clean.get("source_id")
            or runtime_source.get("object_id")
            or getattr(context, "source_object_id", "")
            or ""
        )
        source_logical_object_id = str(
            clean.get("_source_logical_object_id")
            or clean.get("source_logical_object_id")
            or runtime_source.get("logical_object_id")
            or getattr(context, "source_logical_object_id", "")
            or ""
        )
        semantic_key = str(
            clean.get("_semantic_key")
            or clean.get("semantic_key")
            or runtime_source.get("semantic_key")
            or getattr(context, "semantic_program_id", "")
            or self.operation
        )
        reason = str(clean.get("_reason") or getattr(context, "stack_label", self.operation))
        stack_ref = str(getattr(context, "stack_ref", "") or "")
        if not source_id or not source_logical_object_id or not semantic_key:
            raise SemanticChoiceError("Upkeep each-player mill exile copy requires source identity")
        if not stack_ref or not any(item.ref == stack_ref for item in host.state.stack):
            raise SemanticChoiceError("Upkeep each-player mill exile copy requires a live resolving stack ability")

        if stage in (None, "mill"):
            return automatic_preparation(
                reason="Each player mills cards before offering optional exile-and-copy choice.",
                continuation_effect=FrozenMap(effect),
                intent=DomainEffectIntent(
                    operation=self.operation,
                    actor=controller,
                    effect={
                        **base_effect,
                        "_stage": "mill",
                        "source_id": source_id,
                        "source_logical_object_id": source_logical_object_id,
                        "semantic_key": semantic_key,
                    },
                    reason=reason,
                ),
                committed_effects_from_result=0,
            )

        choice_actor = str(clean.get("_choice_actor") or "")
        if choice_actor != responder:
            raise SemanticChoiceError("Saved choice actor does not match responder")
        try:
            live_pairs = _live_eligible_from_snapshots(
                host,
                clean.get("_eligible_cards"),
                spec.card_type,
            )
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if not live_pairs:
            return automatic_preparation(
                reason="No eligible milled card remains to exile.",
                continuation_effect=FrozenMap(effect),
                intent=DomainEffectIntent(
                    operation=self.operation,
                    actor=choice_actor,
                    effect={
                        **base_effect,
                        "_stage": "commit",
                        "source_id": source_id,
                        "source_logical_object_id": source_logical_object_id,
                        "semantic_key": semantic_key,
                        "_eligible_cards": (),
                        "chosen_ref": None,
                    },
                    reason=reason,
                ),
            )
        live_refs = tuple(card.ref for card, _ in live_pairs)
        live_zones = tuple(dict.fromkeys(card.zone for card, _ in live_pairs))
        continuation_effect = FrozenMap({
            **base_effect,
            "_stage": "choose",
            "_choice_actor": choice_actor,
            "_source_id": source_id,
            "_source_logical_object_id": source_logical_object_id,
            "_semantic_key": semantic_key,
            "_eligible_cards": tuple(row for _, row in live_pairs),
            "_stack_ref": stack_ref,
            "_reason": reason,
        })
        return requested_preparation(
            prompt=(
                f"You may exile a {spec.card_type} card from among the cards milled this way. "
                "If you do, this creature becomes a copy of that card, except it has this ability."
            ),
            choice=ObjectChoice(
                field_name="chosen_ref",
                legal_refs=live_refs,
                zones=live_zones,
                minimum=0,
                maximum=1,
                optional=True,
                visibility="public",
            ),
            public_context=FrozenMap({
                "operation": self.operation,
                "card_type": spec.card_type,
                "source_ref": str(getattr(context, "source_ref", "") or ""),
            }),
            continuation_effect=continuation_effect,
        )

    def complete_with_host(self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        from ..rules.upkeep_counter_and_mill_copy import (
            SHADOW_KIN_FIELD,
            SHADOW_KIN_SPEC_FIELD,
            UpkeepEachMillExileCopySpec,
            _live_eligible_from_snapshots,
        )
        from ..semantic_runtime.domain_intent import DomainEffectIntent
        from .model import intent_completion

        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Upkeep each-player mill exile copy response must be a mapping")
        eff = continuation.effect
        actor = str(eff["_choice_actor"])
        active_seats = getattr(query, "active_seats", None)
        if active_seats is not None and actor not in active_seats:
            raise SemanticChoiceError("Upkeep each-player mill exile copy actor is no longer active")
        base_effect = {
            "op": self.operation,
            SHADOW_KIN_FIELD: eff[SHADOW_KIN_FIELD],
            SHADOW_KIN_SPEC_FIELD: eff[SHADOW_KIN_SPEC_FIELD],
        }
        try:
            spec = UpkeepEachMillExileCopySpec.from_dict(base_effect[SHADOW_KIN_SPEC_FIELD])
            live_pairs = _live_eligible_from_snapshots(
                host,
                eff.get("_eligible_cards"),
                spec.card_type,
            )
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        raw_chosen = response.get("chosen_ref")
        if raw_chosen is None or raw_chosen == "":
            chosen_ref: str | None = None
        elif type(raw_chosen) is str:
            chosen_ref = raw_chosen
        elif isinstance(raw_chosen, (list, tuple)):
            if len(raw_chosen) == 0:
                chosen_ref = None
            elif len(raw_chosen) == 1 and type(raw_chosen[0]) is str and raw_chosen[0]:
                chosen_ref = raw_chosen[0]
            else:
                raise SemanticChoiceError("chosen_ref must be omitted, empty, or one card ref")
        else:
            raise SemanticChoiceError("chosen_ref must be omitted, empty, or one card ref")
        if chosen_ref is not None and chosen_ref not in {card.ref for card, _ in live_pairs}:
            raise SemanticChoiceError("Selected card is not an eligible milled card")
        return intent_completion(
            intent=DomainEffectIntent(
                operation=self.operation,
                actor=actor,
                effect={
                    **base_effect,
                    "_stage": "commit",
                    "source_id": str(eff["_source_id"]),
                    "source_logical_object_id": str(eff["_source_logical_object_id"]),
                    "semantic_key": str(eff["_semantic_key"]),
                    "_eligible_cards": tuple(row for _, row in live_pairs),
                    "chosen_ref": chosen_ref,
                },
                reason=str(eff.get("_reason") or self.operation),
            )
        )

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError("Upkeep each-player mill exile copy choice requires a live host context")
        return self.prepare_with_host(host, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError("Upkeep each-player mill exile copy choice requires a live host context")
        return self.complete_with_host(host, continuation, response, query)


@dataclass(frozen=True, slots=True)
class OpponentChooseLoneBlockerChoiceHandler:
    operation: str = "opponent_choose_lone_blocker"
    handler_id: str = "choice.combat.opponent-choose-lone-blocker.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115", "CR 509.1b", "CR 608.2c", "CR 611.2c")
    capability_dependencies: tuple[str, ...] = (
        "continuous.resolution.declaration_rules_until_end_of_turn",
        "combat.declaration.typed_components",
        "target.revalidate_resolution",
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "player",
        "restriction",
        "opponent_choose_lone_blocker_version",
        "_choice_actor",
        "_opponent",
        "_candidate_refs",
        "_runtime_source",
    )
    requires_round_responder: bool = True
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema", "player")
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "apply_opponent_choose_lone_blocker")
    replay_fixture: str = "opponent-choose-lone-blocker"
    test_modules: tuple[str, ...] = ("tests.test_opponent_choose_lone_blocker",)

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any) -> Any:
        from ..replacement.immutable import FrozenMap
        from ..rules.opponent_choose_lone_blocker import (
            FIELD,
            RESTRICTION,
            opponent_controlled_creatures,
        )
        from ..semantic_runtime.domain_intent import DomainEffectIntent
        from .model import ObjectChoice, automatic_preparation, requested_preparation

        opponent = str(effect.get("player") or "")
        stack = getattr(context, "stack", None)
        caster = (
            getattr(context, "stack_controller", None)
            or getattr(stack, "controller", None)
            or context.actor
        )
        raw_src = effect.get("_runtime_source")
        if not isinstance(raw_src, Mapping) or not raw_src.get("stack_ref"):
            src_oid = getattr(context, "source_object_id", None)
            src_lid = getattr(context, "source_logical_object_id", None)
            src_ref = getattr(context, "source_ref", None)
            raw_src = {
                "stack_ref": getattr(context, "stack_ref", None) or getattr(stack, "ref", None),
                "object_id": src_oid,
                "logical_object_id": src_lid,
                "card_ref": src_ref,
            }
        else:
            raw_src = dict(raw_src)
        creatures = opponent_controlled_creatures(host, opponent)
        candidate_refs = tuple(card.ref for card in creatures)
        if len(candidate_refs) <= 1:
            return automatic_preparation(
                reason="zero or one eligible creature controlled by target opponent",
                intent=DomainEffectIntent(
                    operation=self.operation,
                    actor=caster,
                    effect={
                        "op": self.operation,
                        "player": opponent,
                        "restriction": RESTRICTION,
                        FIELD: 1,
                        "chosen_ref": candidate_refs[0] if candidate_refs else None,
                        "_runtime_source": raw_src,
                    },
                    reason=self.operation,
                ),
            )
        return requested_preparation(
            prompt="Choose a creature you control. Other creatures you control can't block this turn.",
            choice=ObjectChoice(
                field_name="chosen_ref",
                zones=("battlefield",),
                legal_refs=candidate_refs,
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap({"operation": self.operation, "player": opponent}),
            continuation_effect=FrozenMap({
                "op": self.operation,
                "player": opponent,
                "restriction": RESTRICTION,
                FIELD: 1,
                "_choice_actor": caster,
                "_opponent": opponent,
                "_candidate_refs": candidate_refs,
                "_runtime_source": FrozenMap(raw_src),
            }),
        )

    def complete_with_host(self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        from ..rules.opponent_choose_lone_blocker import FIELD, RESTRICTION
        from ..semantic_runtime.domain_intent import DomainEffectIntent
        from .model import intent_completion

        del host
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Lone-blocker choice response must be a mapping")
        eff = continuation.effect
        actor = str(eff["_choice_actor"])
        opponent = str(eff["_opponent"])
        active_seats = getattr(query, "active_seats", None)
        if active_seats is not None and (actor not in active_seats or opponent not in active_seats):
            raise SemanticChoiceError("Lone-blocker choice participant is no longer active")
        raw_choice = response.get("chosen_ref")
        if isinstance(raw_choice, (list, tuple)):
            if len(raw_choice) != 1:
                raise SemanticChoiceError("Opponent must choose exactly one creature")
            chosen = raw_choice[0]
        else:
            chosen = raw_choice
        candidates = tuple(eff["_candidate_refs"])
        if type(chosen) is not str or chosen not in candidates:
            raise SemanticChoiceError("Chosen creature must be one of the opponent's creatures")
        raw_src = eff.get("_runtime_source")
        src_dict = dict(raw_src) if isinstance(raw_src, Mapping) else None
        return intent_completion(
            intent=DomainEffectIntent(
                operation=self.operation,
                actor=actor,
                effect={
                    "op": self.operation,
                    "player": opponent,
                    "restriction": RESTRICTION,
                    FIELD: 1,
                    "chosen_ref": chosen,
                    "_runtime_source": src_dict,
                },
                reason=self.operation,
            )
        )

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError("Lone-blocker choice requires a live host context")
        return self.prepare_with_host(host, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError("Lone-blocker choice requires a live host context")
        return self.complete_with_host(host, continuation, response, query)


@dataclass(frozen=True, slots=True)
class SearchOppLibOntoBfChoiceHandler:
    operation: str = "search_opp_lib_onto_bf"
    handler_id: str = "choice.library.search-opp-lib-onto-bf.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 101.4", "CR 608.2b", "CR 701.19", "CR 701.20")
    capability_dependencies: tuple[str, ...] = (
        "library.search.fixed_to_battlefield",
        "library.search.opponent_control_and_exile",
        "library.shuffle.fixed_controller",
        "target.revalidate_resolution",
        "zone.change.destination_replacement",
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "search_opp_lib_onto_bf_version",
        "search_opp_lib_onto_bf",
        "_choice_actor",
        "_target_opponent",
        "_candidate_refs",
    )
    private_data: tuple[str, ...] = ("opponent library contents", "eligible_refs")
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "apply_search_opp_lib_onto_bf_host")
    replay_fixture: str = "search-opp-lib-onto-bf"
    test_modules: tuple[str, ...] = ("tests.test_search_opp_lib_onto_bf",)

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any) -> Any:
        from ..replacement.immutable import FrozenMap
        from ..rules.search_opp_lib_onto_bf import (
            FIELD,
            SPEC_FIELD,
            _row_matches_card_type,
            parse_search_opp_lib_onto_bf_effect,
        )
        from ..semantic_runtime.domain_intent import DomainEffectIntent
        from ..team import TeamLedger
        from .model import ScalarChoice, automatic_preparation, requested_preparation
        from ..rules.library_search_rules import library_search_constraint, library_search_object_ids

        clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
        spec = parse_search_opp_lib_onto_bf_effect(clean)
        actor = str(context.actor)
        stack_ref = getattr(context, "stack_ref", None)
        stack_item = next((s for s in host.state.stack if s.ref == stack_ref), None) if stack_ref else None
        targets = tuple(getattr(stack_item, "targets", ()) or ()) if stack_item is not None else tuple(getattr(getattr(context, "stack", None), "targets", ()) or ())
        target_opponent = str(targets[0]) if targets and targets[0] is not None else effect.get("target_opponent")
        if (
            type(target_opponent) is not str
            or target_opponent not in host.active_seats
            or not TeamLedger.read(host.state).are_opponents(actor, target_opponent)
        ):
            return automatic_preparation(
                reason="target opponent is illegal on resolution",
                intent=DomainEffectIntent(
                    operation=self.operation,
                    actor=actor,
                    effect={**clean, "target_opponent": None, "selected_ref": None},
                    reason=self.operation,
                ),
            )
        if library_search_constraint(host, actor, library_owner=target_opponent).prohibited:
            return automatic_preparation(
                reason="library searching is prohibited",
                intent=DomainEffectIntent(
                    operation=self.operation,
                    actor=actor,
                    effect={**clean, "target_opponent": target_opponent, "selected_ref": None},
                    reason=self.operation,
                ),
            )
        lib_ids = list(library_search_object_ids(host, target_opponent, "library", searching_player=actor))
        eligible_refs = tuple(
            host.state.cards[oid].ref
            for oid in reversed(lib_ids)
            if oid in host.state.cards and _row_matches_card_type(host.state.cards[oid], spec.card_type, host=host)
        )
        if not eligible_refs:
            return automatic_preparation(
                reason="no eligible card in target opponent library",
                intent=DomainEffectIntent(
                    operation=self.operation,
                    actor=actor,
                    effect={**clean, "target_opponent": target_opponent, "selected_ref": None},
                    reason=self.operation,
                ),
            )
        return requested_preparation(
            prompt=f"Search target opponent's library for a {spec.card_type} card to put onto the battlefield (or decline).",
            choice=ScalarChoice(field_name="selected_ref", legal_values=eligible_refs, optional=True),
            public_context=FrozenMap({
                "operation": self.operation,
                "target_opponent": target_opponent,
                "card_type": spec.card_type,
            }),
            continuation_effect=FrozenMap({
                "op": self.operation,
                FIELD: clean[FIELD],
                SPEC_FIELD: clean[SPEC_FIELD],
                "_choice_actor": actor,
                "_target_opponent": target_opponent,
                "_candidate_refs": eligible_refs,
            }),
        )

    def complete_with_host(self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        from ..rules.search_opp_lib_onto_bf import FIELD, SPEC_FIELD
        from ..semantic_runtime.domain_intent import DomainEffectIntent
        from .model import intent_completion

        del host
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Opponent-library search response must be a mapping")
        eff = continuation.effect
        actor = str(eff["_choice_actor"])
        active_seats = getattr(query, "active_seats", None)
        if active_seats is not None and actor not in active_seats:
            raise SemanticChoiceError("Opponent-library search actor is no longer active")
        candidates = tuple(eff["_candidate_refs"])
        chosen = response.get("selected_ref")
        if chosen is not None and (type(chosen) is not str or chosen not in candidates):
            raise SemanticChoiceError("Selected card is not eligible in the searched library window")
        return intent_completion(
            intent=DomainEffectIntent(
                operation=self.operation,
                actor=actor,
                effect={
                    "op": self.operation,
                    FIELD: eff[FIELD],
                    SPEC_FIELD: eff[SPEC_FIELD],
                    "target_opponent": str(eff["_target_opponent"]),
                    "selected_ref": chosen,
                },
                reason=self.operation,
            )
        )

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError("Opponent-library search choice requires a live host context")
        return self.prepare_with_host(host, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError("Opponent-library search choice requires a live host context")
        return self.complete_with_host(host, continuation, response, query)


@dataclass(frozen=True, slots=True)
class SearchLibAnyNumberExileChoiceHandler:
    operation: str = "search_lib_any_number_exile"
    handler_id: str = "choice.library.search-lib-any-number-exile.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 406.1", "CR 608.2c", "CR 701.23a", "CR 701.23b", "CR 701.23d")
    capability_dependencies: tuple[str, ...] = (
        "library.search.fixed_counted",
        "library.search.restriction.static",
        "library.shuffle.fixed_controller",
        "zone.change.destination_replacement",
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "search_lib_any_number_exile_version",
        "search_lib_any_number_exile",
        "_choice_actor",
        "_candidate_refs",
    )
    private_data: tuple[str, ...] = ("controller library contents", "eligible_refs")
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "resolve_search_lib_any_number_exile")
    replay_fixture: str = "search-lib-any-number-exile"
    test_modules: tuple[str, ...] = ("tests.test_search_lib_any_number_exile",)

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any) -> Any:
        from ..replacement.immutable import FrozenMap
        from ..rules.search_lib_any_number_exile import (
            FIELD,
            SPEC_FIELD,
            _search_prohibited,
            eligible_library_cards,
            parse_search_lib_any_number_exile_effect,
        )
        from ..semantic_runtime.domain_intent import DomainEffectIntent
        from .model import ObjectChoice, automatic_preparation, requested_preparation

        clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
        spec = parse_search_lib_any_number_exile_effect(clean)
        actor = str(context.actor)
        if _search_prohibited(host, actor):
            return automatic_preparation(
                reason="library searching is prohibited",
                intent=DomainEffectIntent(
                    operation=self.operation,
                    actor=actor,
                    effect={**clean, "selected_refs": ()},
                    reason=self.operation,
                ),
            )
        eligible = eligible_library_cards(host, actor, spec.card_filter)
        eligible_refs = tuple(card.ref for card in eligible)
        if not eligible_refs:
            return automatic_preparation(
                reason="no eligible card in controller library",
                intent=DomainEffectIntent(
                    operation=self.operation,
                    actor=actor,
                    effect={**clean, "selected_refs": ()},
                    reason=self.operation,
                ),
            )
        return requested_preparation(
            prompt=f"Search your library for any number of {spec.card_filter} cards to exile.",
            choice=ObjectChoice(
                field_name="selected_refs",
                zones=("library",),
                legal_refs=eligible_refs,
                minimum=0,
                maximum=len(eligible_refs),
                visibility="actor_private",
            ),
            public_context=FrozenMap({"operation": self.operation, "card_filter": spec.card_filter}),
            continuation_effect=FrozenMap({
                "op": self.operation,
                FIELD: clean[FIELD],
                SPEC_FIELD: clean[SPEC_FIELD],
                "_choice_actor": actor,
                "_candidate_refs": eligible_refs,
            }),
        )

    def complete_with_host(self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        from ..rules.search_lib_any_number_exile import FIELD, SPEC_FIELD
        from ..semantic_runtime.domain_intent import DomainEffectIntent
        from .model import intent_completion

        del host
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Search-lib-any-number-exile response must be a mapping")
        eff = continuation.effect
        actor = str(eff["_choice_actor"])
        active_seats = getattr(query, "active_seats", None)
        if active_seats is not None and actor not in active_seats:
            raise SemanticChoiceError("Search-lib-any-number-exile actor is no longer active")
        candidates = set(eff["_candidate_refs"])
        raw_selected = response.get("selected_refs", ())
        if raw_selected is None:
            selected: tuple[str, ...] = ()
        elif isinstance(raw_selected, (list, tuple)):
            if any(type(ref) is not str or ref not in candidates for ref in raw_selected):
                raise SemanticChoiceError("Selected card is not eligible in the searched library")
            if len(set(raw_selected)) != len(raw_selected):
                raise SemanticChoiceError("Selected card refs must be distinct")
            selected = tuple(raw_selected)
        else:
            raise SemanticChoiceError("selected_refs must be a list or tuple of strings")
        return intent_completion(
            intent=DomainEffectIntent(
                operation=self.operation,
                actor=actor,
                effect={
                    "op": self.operation,
                    FIELD: eff[FIELD],
                    SPEC_FIELD: eff[SPEC_FIELD],
                    "selected_refs": selected,
                },
                reason=self.operation,
            )
        )

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError("Search-lib-any-number-exile choice requires a live host context")
        return self.prepare_with_host(host, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError("Search-lib-any-number-exile choice requires a live host context")
        return self.complete_with_host(host, continuation, response, query)


from ..rules.etb_mill_return_type_or_counter import EtbMillReturnTypeOrCounterChoiceHandler
from ..rules.etb_each_may_discard_search_basic import EtbEachMayDiscardSearchBasicChoiceHandler
from ..rules.dies_distribute_source_counters import DiesDistributeSourceCountersChoiceHandler
from .verse_prevention_choice import VerseCounterSacrificeChoiceHandler
from .dies_create_token_triggers_choices import DiesCreateTokenTriggersAuraChoiceHandler
from ..rules.etb_if_madness_paid_return_gy import EtbIfMadnessPaidReturnGyChoiceHandler
from ..rules.adjust_time_counter_choice import AdjustTimeCounterChoiceChoiceHandler
from ..rules.combat_damage_remove_time_counters import CombatDamageRemoveTimeCountersChoiceHandler

EXTENDED_RESOLUTION_CHOICE_HANDLERS = (
    DiesDistributeSourceCountersChoiceHandler(),
    VerseCounterSacrificeChoiceHandler(),
    DiesCreateTokenTriggersAuraChoiceHandler(),
    EtbIfMadnessPaidReturnGyChoiceHandler(),
    AdjustTimeCounterChoiceChoiceHandler(),
    CombatDamageRemoveTimeCountersChoiceHandler(),
    OptionalPayXSearchChoiceHandler(),
    DynamicPunisherSacrificeChoiceHandler(),
    TurnDiedGyBatchReturnChoiceHandler(),
    CyclingGyBatchReturnChoiceHandler(),
    EnchantedDeathLesserMvHandChoiceHandler(),
    UnplayedOpponentLandEntryChoiceHandler(),
    SelfDeathNextUpkeepReturnChoiceHandler(),
    PlaneswalkerEntryLoyaltyChoiceHandler(),
    RevealTopSplitHandGraveyardChoiceHandler(),
    EtbLookTopKeepOneMillRestChoiceHandler(),
    EtbMillReturnTypeOrCounterChoiceHandler(),
    EtbOpponentSacrificeUnlessPayChoiceHandler(),
    EtbHandExileUntilLtbChoiceHandler(),
    EtbEachKindCounterAdjustChoiceHandler(),
    EtbSacrificeUnlessRandomDiscardChoiceHandler(),
    EachPlayerDrawUpToOrGainLifeChoiceHandler(),
    TapAnyNumberCreaturesGainLifeChoiceHandler(),
    EtbAnyPlayerSacLandTopLibraryChoiceHandler(),
    EtbEachMayDiscardSearchBasicChoiceHandler(),
    UpkeepDestroyLeastPowerChoiceHandler(),
    UpkeepCounterSetPtKeywordChoiceHandler(),
    UpkeepEachMillExileCopyChoiceHandler(),
    OpponentChooseLoneBlockerChoiceHandler(),
    SearchOppLibOntoBfChoiceHandler(),
    SearchLibAnyNumberExileChoiceHandler(),
)
from .etb_or_attack_choices import (
    EtbOrAttackDistinctPowersDoubleStrikeChoiceHandler,
    EtbOrAttackDrawExileForetellChoiceHandler,
)
EXTENDED_RESOLUTION_CHOICE_HANDLERS = (
    *EXTENDED_RESOLUTION_CHOICE_HANDLERS,
    EtbOrAttackDistinctPowersDoubleStrikeChoiceHandler(),
    EtbOrAttackDrawExileForetellChoiceHandler(),
)
