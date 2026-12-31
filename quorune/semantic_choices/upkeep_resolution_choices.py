"""Host-backed upkeep decisions for permanent changes, destruction and copying."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .context import shared_host_from_context_29cd3880
from .model import SemanticChoiceError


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
