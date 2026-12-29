from __future__ import annotations

from ..announced_counter_allocation import BOUND_COUNTER_SHARES

"""Strict typed lowering for fixed counter-placement effects."""

from dataclasses import dataclass
from typing import Any, Mapping
from ..counter_names import EXISTING_COUNTER_AMOUNT, is_existing_counter_amount
from ..native_rules import native

from ..affected_permanents import (
    AffectedPermanentSetError,
    AffectedPermanentSetSpec,
    PermanentControllerRelation,
)
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .direct_target_fields import validate_direct_target_effect
from .intents import (
    CounterPlacementAmount,
    IntentPlan,
    PlaceCounterBatchIntent,
    PlaceCountersIntent,
    PlaceCountersOnSetIntent,
    PlaceCountersOnTargetsIntent,
    PlacePlayerCountersIntent,
)


from .all_kind_counters import AllKindCounterDoublingHandler, PlayerAllKindCounterDoublingHandler

TARGET_EACH_KIND_INCREMENT_OP = "increment_each_counter_kind_on_target"
TARGET_EACH_KIND_INCREMENT_AMOUNT = "each_existing_counter_kind_plus_one"
TARGET_EACH_KIND_INCREMENT_CAPABILITY = "counter.producer.target_each_kind_increment"
TARGET_EACH_KIND_INCREMENT_MECHANIC = "target-each-kind-counter-increment"
TARGET_EACH_KIND_INCREMENT_TEMPLATE_ID = "target-each-kind-counter-increment-v1"
_TARGET_EACH_KIND_FIELDS = frozenset({"op", "schema_version", "target", "source"})
_TARGET_EACH_KIND_TARGET_SCHEMA = {
    "zones": ("player", "battlefield"),
    "categories": ("player", "permanent"),
    "count": 1,
}


def target_each_kind_increment_target_schema() -> dict[str, Any]:
    return {
        "zones": list(_TARGET_EACH_KIND_TARGET_SCHEMA["zones"]),
        "categories": list(_TARGET_EACH_KIND_TARGET_SCHEMA["categories"]),
        "count": _TARGET_EACH_KIND_TARGET_SCHEMA["count"],
    }


def target_each_kind_increment_effect() -> dict[str, Any]:
    return {
        "op": TARGET_EACH_KIND_INCREMENT_OP,
        "schema_version": 1,
        "target": "$target.0",
        "source": "$source",
    }


def decode_target_each_kind_increment(
    effect: Mapping[str, Any],
    *,
    bound: bool = False,
) -> tuple[str | None, str]:
    if not isinstance(effect, Mapping):
        raise ValueError("Each-kind counter increment effect must be a mapping")
    allowed = (
        _TARGET_EACH_KIND_FIELDS | {_REASON_FIELD, "_replacement_selections"}
        if bound
        else _TARGET_EACH_KIND_FIELDS
    )
    unknown = sorted(set(effect) - allowed)
    missing = sorted(_TARGET_EACH_KIND_FIELDS - set(effect))
    if unknown or missing:
        raise ValueError("Each-kind counter increment fields are malformed")
    if (
        effect["op"] != TARGET_EACH_KIND_INCREMENT_OP
        or type(effect["schema_version"]) is not int
        or effect["schema_version"] != 1
    ):
        raise ValueError("Each-kind counter increment requires its closed instruction")
    target = effect["target"]
    source = effect["source"]
    if bound:
        if target is not None and (type(target) is not str or not target or target.startswith("$")):
            raise ValueError("Each-kind counter increment requires a resolved target reference")
        if type(source) is not str or not source or source.startswith("$"):
            raise ValueError("Each-kind counter increment requires a resolved source reference")
    else:
        if dict(effect) != target_each_kind_increment_effect():
            raise ValueError("Each-kind counter increment requires the original target and source")
    return target, source


def target_each_kind_increment_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Any,
    cost_schema: Any = None,
) -> tuple[str, ...]:
    del cost_schema
    if (
        TARGET_EACH_KIND_INCREMENT_MECHANIC not in mechanic_ids
        or len(effects) != 1
        or not isinstance(target_schema, Mapping)
    ):
        return ()
    from ..replacement.immutable import thaw_value
    expected_schema = target_each_kind_increment_target_schema()
    if (
        type(target_schema.get("count")) is not int
        or thaw_value(target_schema) != expected_schema
        or not {"cr-115-targets", "cr-122-counters"}.issubset(mechanic_ids)
    ):
        return ()
    try:
        decode_target_each_kind_increment(effects[0])
    except (TypeError, ValueError):
        return ()
    caps = [
        TARGET_EACH_KIND_INCREMENT_CAPABILITY,
        "counter.producer.fixed_effect",
        "counter.placement.quantity_replacement",
        "target.revalidate_resolution",
    ]
    if "cr-603-handling-triggered-abilities" in mechanic_ids:
        caps.append("trigger.placement.apnap")
    return tuple(sorted(set(caps)))

_REASON_FIELD = "reason"


def _placement_amount(value, *, allow_zero=False):
    if is_existing_counter_amount(value):
        return EXISTING_COUNTER_AMOUNT
    if type(value) is not int or value < (0 if allow_zero else 1):
        raise SemanticNodeError("Counter placement amount must be an exact integer or a closed named-counter amount")
    return value


def _fixed_counter_group_intent(
    effect: Mapping[str, Any],
    context: ReadOnlyHandlerContext,
) -> PlaceCountersIntent:
    from ..rules.counter_marked_keep import COUNTER_NAME, KEEP_COUNTER_FIELD

    allowed = {
        "op",
        "cards",
        KEEP_COUNTER_FIELD,
        "counter",
        "amount",
        "source",
        _REASON_FIELD,
        "_replacement_selections",
    }
    unknown = sorted(set(effect) - allowed)
    if unknown:
        raise SemanticNodeError(
            "Counter placement group has unknown fields: "
            + ", ".join(unknown)
        )
    missing = sorted(
        {"op", "cards", "counter", "amount", "source"} - set(effect)
    )
    if missing:
        raise SemanticNodeError(
            "Counter placement group is missing fields: "
            + ", ".join(missing)
        )
    if effect.get("op") != "place_counters":
        raise SemanticNodeError("Counter placement group operation is unsupported")
    raw_cards = effect.get("cards")
    sealed = KEEP_COUNTER_FIELD in effect
    if sealed and (
        type(effect.get(KEEP_COUNTER_FIELD)) is not int or effect[KEEP_COUNTER_FIELD] != 1
        or effect.get("counter") != COUNTER_NAME or type(effect.get("amount")) is not int or effect["amount"] != 1
        or not isinstance(raw_cards, (list, tuple))
        or any(type(ref) is not str or not ref for ref in raw_cards) or len(set(raw_cards)) != len(raw_cards)
    ):
        raise SemanticNodeError("Counter-marked retention requires its distinct literal chosen recipients")
    maximum = len(context.query.active_seats) if sealed else 3
    if not isinstance(raw_cards, (list, tuple)) or not 2 <= len(raw_cards) <= maximum:
        raise SemanticNodeError("Counter placement group has an unsupported subject count")
    if any(
        value is not None and (type(value) is not str or not value)
        for value in raw_cards
    ):
        raise SemanticNodeError(
            "Counter placement group subjects must be public refs or unavailable"
        )
    counter_name = effect.get("counter")
    if type(counter_name) is not str or not counter_name.strip():
        raise SemanticNodeError(
            "Counter placement group requires one nonempty counter name"
        )
    amount = effect.get("amount")
    if type(amount) is not int or amount <= 0:
        raise SemanticNodeError(
            "Counter placement group amount must be a positive exact integer"
        )
    source_ref = effect.get("source")
    if type(source_ref) is not str or not source_ref:
        raise SemanticNodeError(
            "Counter placement group requires one nonempty source reference"
        )
    reason = effect.get(_REASON_FIELD, context.default_reason)
    if type(reason) is not str or not reason:
        raise SemanticNodeError("Counter placement group reason must be nonempty")
    raw_selections = effect.get("_replacement_selections", ())
    if raw_selections is None:
        raw_selections = ()
    if not isinstance(raw_selections, (list, tuple)):
        raise SemanticNodeError(
            "Counter placement group replacement selections must be an array"
        )
    try:
        return PlaceCountersIntent(
            actor=context.actor,
            object_refs=tuple(
                value for value in raw_cards if value is not None
            ),
            counter_name=" ".join(counter_name.casefold().split()),
            amount=amount,
            reason=reason,
            source_ref=source_ref,
            replacement_selections=tuple(raw_selections),
        )
    except (TypeError, ValueError) as exc:
        raise SemanticNodeError(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class FixedCounterPlacementHandler:
    handler_id: str = "generic.fixed-counter-placement.v1"
    schema_version: int = 1
    family: str = "effect.counter-placement"
    operation: str = "place_counters"
    rule_references: tuple[str, ...] = (
        "115.3",
        "115.6",
        "122.1",
        "122.1a",
        "122.6",
        "608.2c",
        "608.2f",
        "608.2h",
        "614.16",
        "616.1",
    )
    capability_dependencies: tuple[str, ...] = (
        "counter.producer.fixed_effect",
    )

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        from ..reflexive_trigger_model import SOURCE_COUNTER_REFLEXIVE_FIELD
        from ..rules.noted_mana import NOTED_MANA_EFFECT_FIELD, lower_noted_mana_charge

        from ..rules.controller_top_exile_activation import PAID_TOP_EXILE_EFFECT_FIELD, lower_paid_top_exile_counters

        if PAID_TOP_EXILE_EFFECT_FIELD in effect:
            return lower_paid_top_exile_counters(self, effect, context)
        if NOTED_MANA_EFFECT_FIELD in effect:
            return lower_noted_mana_charge(self, effect, context)

        if SOURCE_COUNTER_REFLEXIVE_FIELD in effect:
            from .source_counter_reflexive_intent import lower_source_counter_reflexive

            return lower_source_counter_reflexive(effect, context, handler_id=self.handler_id)
        if effect.get('card', '') is None:
            if 'cards' in effect:
                raise SemanticNodeError('Counter placement cannot combine single and group subjects')
            # Resolved source-incarnation references can be unavailable. The
            # existing group validator already validates and omits those rows.
            grouped = {key: value for key, value in effect.items() if key != 'card'}
            grouped['cards'] = [None, None]
            return self.lower(grouped, context)
        if "cards" in effect:
            return IntentPlan(
                operation=self.operation,
                handler_id=self.handler_id,
                intents=(_fixed_counter_group_intent(effect, context),),
            )
        fields = validate_direct_target_effect(
            effect,
            context,
            operation=self.operation,
            reference_field="card",
            family_label="Counter placement",
            allow_replacement_selections=True,
            additional_allowed_fields=("counter", "amount", "source"),
        )
        counter_name = effect.get("counter")
        if type(counter_name) is not str or not counter_name.strip():
            raise SemanticNodeError(
                "Counter placement requires one nonempty counter name"
            )
        amount = _placement_amount(effect.get("amount"), allow_zero=True)
        source_ref = effect.get("source")
        if type(source_ref) is not str or not source_ref:
            raise SemanticNodeError(
                "Counter placement requires one nonempty source reference"
            )
        if amount == 0:
            return IntentPlan(
                operation=self.operation,
                handler_id=self.handler_id,
                intents=(),
                result_shape="by_player",
            )
        return IntentPlan(
            operation=self.operation,
            handler_id=self.handler_id,
            intents=(
                PlaceCountersIntent(
                    actor=context.actor,
                    object_refs=(fields.object_ref,),
                    counter_name=" ".join(counter_name.casefold().split()),
                    amount=amount,
                    reason=fields.reason,
                    source_ref=source_ref,
                    replacement_selections=fields.replacement_selections,
                ),
            ),
        )


@dataclass(frozen=True, slots=True)
class FixedCounterPlacementBatchHandler:
    handler_id: str = "generic.fixed-counter-placement-batch.v1"
    schema_version: int = 1
    family: str = "effect.counter-placement-batch"
    operation: str = "place_counter_batch"
    rule_references: tuple[str, ...] = (
        "122.1",
        "122.1a",
        "122.6",
        "608.2c",
        "608.2h",
    )
    capability_dependencies: tuple[str, ...] = (
        "counter.producer.fixed_multikind_effect",
    )

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        from ..rules.death_counter_shuffle import DEATH_COUNTER_PLACEMENT_FIELD, DEATH_COUNTER_SHUFFLE_FIELD
        from ..counter_placement_sets import (
            SOURCE_TARGET_COUNTER_BATCH_CARD_FIELD, source_target_counter_batch_projection,
            uses_source_target_counter_batch,
        )

        from ..rules.departure_counter_copy import departure_counter_copy_intent, uses_departure_counter_copy

        if uses_departure_counter_copy(effect):
            intent = departure_counter_copy_intent(effect, context)
            return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(() if intent is None else (intent,)))
        placement_identity = effect.get("placement_source_identity")
        if "placement_source_identity" in effect:
            if (type(placement_identity) is not str or not placement_identity
                    or context.source is None or context.source.logical_object_id != placement_identity
                    or context.source.card_ref != effect.get("card")
                    or effect.get("card") != effect.get("source")
                    or set(effect) - {"reason", "_replacement_selections"} != {
                        "op", "card", "source", "placements", "placement_source_identity",
                    }):
                raise SemanticNodeError("A placement copy requires its original source")
            effect = {key: value for key, value in effect.items() if key != "placement_source_identity"}
        paired_source = None
        if uses_source_target_counter_batch(effect):
            try:
                paired_source = effect[SOURCE_TARGET_COUNTER_BATCH_CARD_FIELD]
                effect = source_target_counter_batch_projection(effect, bound=True)
            except (TypeError, ValueError, KeyError) as exc:
                raise SemanticNodeError(str(exc)) from exc
        from ..rules.graveyard_counter_batch import FIELD as GRAVEYARD_COST_BATCH, exact_batch

        graveyard_cost = GRAVEYARD_COST_BATCH in effect
        if graveyard_cost:
            body = {key: value for key, value in effect.items() if key not in {"reason", "_replacement_selections"}}
            if not exact_batch(body, card=effect.get("card"), source=effect.get("source")):
                raise SemanticNodeError("Malformed fixed graveyard-cost counter placements")
            effect = {key: value for key, value in effect.items() if key != GRAVEYARD_COST_BATCH}
        departure_fields = {DEATH_COUNTER_SHUFFLE_FIELD, DEATH_COUNTER_PLACEMENT_FIELD}.intersection(effect)
        departure = bool(departure_fields)
        if departure:
            if len(departure_fields) != 1:
                raise SemanticNodeError("Departure counter placement requires one result marker")
            field, = departure_fields
            marker = effect[field]
            if type(marker) is not int or marker != 1:
                raise SemanticNodeError("Unsupported departure counter-placement version")
            effect = {key: value for key, value in effect.items() if key != field}
        fields = validate_direct_target_effect(
            effect,
            context,
            operation=self.operation,
            reference_field="card",
            family_label="Counter batch placement",
            allow_replacement_selections=True,
            additional_allowed_fields=("placements", "source"),
        )
        raw_placements = effect.get("placements")
        if not isinstance(raw_placements, (list, tuple)) or (
            placement_identity is None and not departure and not graveyard_cost and not 2 <= len(raw_placements) <= 3
        ):
            raise SemanticNodeError(
                "Counter batch placement requires two or three entries"
            )
        placements: list[CounterPlacementAmount] = []
        for index, raw in enumerate(raw_placements):
            if not isinstance(raw, Mapping) or set(raw) != {
                "counter",
                "amount",
            }:
                raise SemanticNodeError(
                    f"Counter batch placement entry {index} is malformed"
                )
            try:
                placements.append(
                    CounterPlacementAmount(
                        counter_name=raw.get("counter"),
                        amount=raw.get("amount"),
                    )
                )
            except (TypeError, ValueError) as exc:
                raise SemanticNodeError(str(exc)) from exc
        source_ref = effect.get("source")
        if type(source_ref) is not str or not source_ref:
            raise SemanticNodeError(
                "Counter batch placement requires one nonempty source reference"
            )
        if departure and not placements:
            if fields.replacement_selections:
                raise SemanticNodeError("An empty departure snapshot has no counter placement to replace")
            return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(), result_shape="by_player")
        try:
            intent = PlaceCounterBatchIntent(
                actor=context.actor,
                object_ref=fields.object_ref,
                placements=tuple(placements),
                reason=fields.reason,
                source_ref=source_ref,
                replacement_selections=fields.replacement_selections,
                paired_source_ref=paired_source,
                recipient_identity=placement_identity,
                source_departure=departure,
                graveyard_cost=graveyard_cost,
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(
            operation=self.operation,
            handler_id=self.handler_id,
            intents=(intent,),
        )


@dataclass(frozen=True, slots=True)
class FixedCounterPlacementSetHandler:
    handler_id: str = "generic.fixed-counter-placement-set.v1"
    schema_version: int = 1
    family: str = "effect.counter-placement-set"
    operation: str = "place_counters_on_set"
    rule_references: tuple[str, ...] = (
        "122.1",
        "122.1a",
        "122.6",
        "608.2c",
        "608.2h",
        "614.16",
        "616.1",
    )
    capability_dependencies: tuple[str, ...] = (
        "counter.producer.fixed_permanent_set_effect",
    )

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        from ..counter_placement_sets import (
            PAIRED_PLANESWALKER_LOYALTY_FIELD, SOURCE_AND_CONTROLLED_SUBTYPE_FIELD,
            paired_planeswalker_loyalty_includes_source, source_and_controlled_subtype_dependencies,
        )

        from ..rules.attack_batches import (
            DECLARED_ATTACK_COUNTER_FIELD, declared_attack_counter_set, resolved_declared_attack_counter_effect,
        )

        from ..rules.modal_selection import PLAYER_PAIR_FIELD, player_pair_counter_actor

        placing_player = context.actor
        try:
            if "resolved_creature_name" in effect:
                if (type(effect["resolved_creature_name"]) is not str or PLAYER_PAIR_FIELD in effect
                        or context.source is None or not context.source.stack_ref):
                    raise ValueError("Named placement requires its original source")
            if PLAYER_PAIR_FIELD in effect:
                placing_player = player_pair_counter_actor(effect, context)
                effect = {key: value for key, value in effect.items() if key != PLAYER_PAIR_FIELD}
            native.validate_counter_set_header(effect, self.operation, (
                "resolved_creature_name",
                PAIRED_PLANESWALKER_LOYALTY_FIELD, SOURCE_AND_CONTROLLED_SUBTYPE_FIELD, DECLARED_ATTACK_COUNTER_FIELD,
            ))
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
        try:
            if DECLARED_ATTACK_COUNTER_FIELD in effect:
                spec = declared_attack_counter_set()
            else:
                spec = AffectedPermanentSetSpec.from_dict(effect.get("set"))
        except (AffectedPermanentSetError, TypeError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        if spec.controller_relation is PermanentControllerRelation.TARGET_PLAYER:
            context.query.require_active_seat(
                str(spec.target_controller or "")
            )
        counter_name = effect.get("counter")
        if type(counter_name) is not str or not counter_name.strip():
            raise SemanticNodeError(
                "Counter-set placement requires one nonempty counter name"
            )
        amount = _placement_amount(effect.get("amount"))
        source_ref = effect.get("source")
        raw_reason = effect.get(_REASON_FIELD)
        raw_selections = effect.get("_replacement_selections")
        if raw_selections is None:
            raw_selections = ()
        try:
            native.validate_counter_set_resolved_fields(source_ref, raw_reason, raw_selections)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
        try:
            paired_loyalty_source = None
            paired_loyalty_includes_source = False
            source_and_subtype_identity = None
            declared_attack_members = None
            if DECLARED_ATTACK_COUNTER_FIELD in effect:
                instruction = {key: value for key, value in effect.items()
                               if key not in {_REASON_FIELD, "_replacement_selections"}}
                declared_attack_members = resolved_declared_attack_counter_effect(instruction, source_ref=source_ref)
            if SOURCE_AND_CONTROLLED_SUBTYPE_FIELD in effect:
                instruction = {key: value for key, value in effect.items()
                               if key not in {_REASON_FIELD, "_replacement_selections"}}
                source_and_controlled_subtype_dependencies(instruction, source_ref=source_ref)
                source_and_subtype_identity = native.retained_counter_set_origin(
                    context.source, source_ref, "Source and subtype counters",
                )
            if PAIRED_PLANESWALKER_LOYALTY_FIELD in effect:
                instruction = {key: value for key, value in effect.items()
                               if key not in {_REASON_FIELD, "_replacement_selections"}}
                paired_loyalty_includes_source = paired_planeswalker_loyalty_includes_source(
                    instruction, source_ref=source_ref,
                )
                paired_loyalty_source = native.retained_counter_set_origin(context.source, source_ref, "Paired loyalty")
            intent = PlaceCountersOnSetIntent(
                actor=placing_player,
                spec=spec,
                counter_name=counter_name,
                amount=amount,
                reason=raw_reason or context.default_reason,
                source_ref=source_ref,
                replacement_selections=tuple(raw_selections),
                paired_loyalty_source=paired_loyalty_source,
                paired_loyalty_includes_source=paired_loyalty_includes_source,
                source_and_subtype_identity=source_and_subtype_identity,
                rules_name=effect.get("resolved_creature_name"),
                declared_attack_members=declared_attack_members,
            )
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(
            operation=self.operation,
            handler_id=self.handler_id,
            intents=(intent,),
        )


@dataclass(frozen=True, slots=True)
class FixedCounterPlacementTargetSetHandler:
    handler_id: str = "generic.fixed-counter-placement-target-set.v1"
    schema_version: int = 1
    family: str = "effect.counter-placement-target-set"
    operation: str = "place_counters_on_targets"
    rule_references: tuple[str, ...] = (
        "115.1",
        "115.3",
        "115.6",
        "122.1",
        "122.1a",
        "122.6",
        "608.2b",
        "614.16",
        "616.1",
    )
    capability_dependencies: tuple[str, ...] = (
        "counter.producer.fixed_permanent_target_set_effect",
    )

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        versioned='schema_version' in effect
        if versioned:
            from ..rules.counter_target_set_shapes import validate_quantified_counter_target_effect
            try:variable,_relative=validate_quantified_counter_target_effect(effect,resolved=True)
            except (ValueError,TypeError) as exc:raise SemanticNodeError(str(exc)) from exc
        else:variable=False
        allowed = {
            "op",
            "cards",
            "maximum_targets",
            "counter",
            "amount",
            "source",
            _REASON_FIELD,
            "_replacement_selections",
        }
        if versioned:allowed.update(('schema_version','announced_target_count',BOUND_COUNTER_SHARES))
        if versioned and variable and BOUND_COUNTER_SHARES in effect:
            allowed.add("resolution_allocation_version")
        unknown = sorted(set(effect) - allowed)
        if unknown:
            raise SemanticNodeError(
                "Counter-target effect has unknown fields: "
                + ", ".join(unknown)
            )
        missing = sorted(
            {
                "op",
                "cards",
                "maximum_targets",
                "counter",
                "amount",
                "source",
            }
            - set(effect)
        )
        if missing:
            raise SemanticNodeError(
                "Counter-target effect is missing fields: "
                + ", ".join(missing)
            )
        if effect.get("op") != self.operation:
            raise SemanticNodeError("Counter-target operation is unsupported")
        raw_cards = effect.get("cards")
        if not isinstance(raw_cards, (list, tuple)):
            raise SemanticNodeError(
                "Counter-target placement requires an array of targets"
            )
        cards = tuple(raw_cards)
        maximum = effect.get("maximum_targets")
        if (
            type(maximum) is not int
            or (maximum < 0 if variable else maximum <= 0)
            or len(cards) > maximum
            or any(type(card) is not str or not card for card in cards)
            or len(cards) != len(set(cards))
        ):
            raise SemanticNodeError(
                "Counter-target placement requires unique targets within a positive maximum"
            )
        counter_name = effect.get("counter")
        if type(counter_name) is not str or not counter_name.strip():
            raise SemanticNodeError(
                "Counter-target placement requires one nonempty counter name"
            )
        amount = effect.get("amount")
        if versioned:amount=_placement_amount(amount)
        if ((not versioned or amount != EXISTING_COUNTER_AMOUNT)
                and (type(amount) is not int or amount <= 0)):
            raise SemanticNodeError(
                "Counter-target amount must be a positive exact integer"
            )
        source_ref = effect.get("source")
        if type(source_ref) is not str or not source_ref:
            raise SemanticNodeError(
                "Counter-target placement requires one nonempty source reference"
            )
        raw_reason = effect.get(_REASON_FIELD)
        if raw_reason is not None and (
            type(raw_reason) is not str or not raw_reason
        ):
            raise SemanticNodeError(
                "Counter-target reason must be a nonempty string"
            )
        raw_selections = effect.get("_replacement_selections")
        if raw_selections is None:
            raw_selections = ()
        if not isinstance(raw_selections, (list, tuple)):
            raise SemanticNodeError(
                "Counter-target replacement selections must be an array"
            )
        if versioned and not cards:
            return IntentPlan(operation=self.operation,handler_id=self.handler_id,intents=(),result_shape='by_player')
        try:
            intent = PlaceCountersOnTargetsIntent(
                actor=context.actor,
                object_refs=cards,
                maximum_targets=maximum,
                counter_name=counter_name,
                amount=amount,
                reason=raw_reason or context.default_reason,
                source_ref=source_ref,
                replacement_selections=tuple(raw_selections),
                target_shares=effect.get(BOUND_COUNTER_SHARES),
                resolution_allocation_version=effect.get("resolution_allocation_version"),
            )
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(
            operation=self.operation,
            handler_id=self.handler_id,
            intents=(intent,),
        )


@dataclass(frozen=True, slots=True)
class FixedPlayerCounterPlacementHandler:
    handler_id: str = "generic.fixed-player-counter-placement.v1"
    schema_version: int = 1
    family: str = "effect.player-counter-placement"
    operation: str = "place_player_counters"
    rule_references: tuple[str, ...] = (
        "101.4",
        "107.14",
        "107.17",
        "115.1",
        "122.1",
        "608.2b",
        "608.2c",
    )
    capability_dependencies: tuple[str, ...] = (
        "counter.producer.fixed_player_effect",
    )

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        subject = effect.get("subjects")
        base_fields = {
            "op",
            "subjects",
            "counter",
            "amount",
            "source",
            _REASON_FIELD,
            "_replacement_selections",
        }
        allowed = base_fields | ({"target"} if subject == "target" else set())
        from ..rad_counter_model import RAD_PRODUCER_FIELD, versioned_rad_player_counter_effect

        try:
            if versioned_rad_player_counter_effect(effect):
                allowed.add(RAD_PRODUCER_FIELD)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
        if 'zero_is_noop' in effect:
            if effect['zero_is_noop'] is not True or subject != 'controller' or effect.get('counter') not in {'energy', 'experience'}:
                raise SemanticNodeError('Only supported counted controller counters permit a zero result')
            allowed.add('zero_is_noop')
        unknown = sorted(set(effect) - allowed)
        if unknown:
            raise SemanticNodeError(
                "Player counter effect has unknown fields: "
                + ", ".join(unknown)
            )
        if effect.get("op") != self.operation or subject not in {
            "controller",
            "target",
            "each-player",
            "each-opponent",
        }:
            raise SemanticNodeError(
                "Player counter placement subject is unsupported"
            )
        counter_name = effect.get("counter")
        if type(counter_name) is not str or not counter_name.strip():
            raise SemanticNodeError(
                "Player counter placement requires one nonempty counter name"
            )
        amount = effect.get("amount")
        if type(amount) is not int or amount < 0 or (amount == 0 and 'zero_is_noop' not in effect):
            raise SemanticNodeError(
                "Player counter amount must be a positive exact integer"
            )
        source_ref = effect.get("source")
        if type(source_ref) is not str or not source_ref:
            raise SemanticNodeError(
                "Player counter placement requires one nonempty source reference"
            )
        reason = effect.get(_REASON_FIELD, context.default_reason)
        if type(reason) is not str or not reason:
            raise SemanticNodeError(
                "Player counter placement reason must be nonempty"
            )
        raw_selections = effect.get("_replacement_selections", ())
        if raw_selections is None:
            raw_selections = ()
        if not isinstance(raw_selections, (list, tuple)):
            raise SemanticNodeError(
                "Player counter replacement selections must be an array"
            )
        if subject == "controller":
            players = (context.query.require_active_seat(context.actor),)
        elif subject == "target":
            target = effect.get("target")
            if type(target) is not str or not target:
                raise SemanticNodeError(
                    "Targeted player counter placement requires one target"
                )
            players = (context.query.require_active_seat(target),)
        elif subject == "each-player":
            players = context.query.apnap_order
        else:
            players = tuple(
                player
                for player in context.query.apnap_order
                if player != context.actor
            )
        if amount == 0:
            if raw_selections:
                raise SemanticNodeError('A zero player-counter result cannot select a replacement')
            return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(), result_shape='by_player')
        try:
            intent = PlacePlayerCountersIntent(
                actor=context.actor,
                player_ids=players,
                counter_name=counter_name,
                amount=amount,
                reason=reason,
                source_ref=source_ref,
                replacement_selections=tuple(raw_selections),
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(
            operation=self.operation,
            handler_id=self.handler_id,
            intents=(intent,),
        )


@dataclass(frozen=True, slots=True)
class TargetEachKindIncrementHandler:
    handler_id: str = "generic.target-each-kind-counter-increment.v1"
    schema_version: int = 1
    family: str = "effect.counter-target-each-kind-increment"
    operation: str = TARGET_EACH_KIND_INCREMENT_OP
    rule_references: tuple[str, ...] = ("115.3", "115.6", "122.1", "122.6", "608.2b", "616.1")
    capability_dependencies: tuple[str, ...] = (TARGET_EACH_KIND_INCREMENT_CAPABILITY,)

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        try:
            target, source_ref = decode_target_each_kind_increment(effect, bound=True)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        reason = effect.get(_REASON_FIELD, context.default_reason)
        if type(reason) is not str or not reason:
            raise SemanticNodeError("Each-kind counter increment reason must be nonempty")
        raw_selections = effect.get("_replacement_selections", ())
        if raw_selections is None:
            raw_selections = ()
        if not isinstance(raw_selections, (list, tuple)):
            raise SemanticNodeError("Each-kind counter increment replacement selections must be an array")
        if target is None:
            if raw_selections:
                raise SemanticNodeError("A fizzled each-kind counter increment cannot select a replacement")
            return IntentPlan(
                operation=self.operation,
                handler_id=self.handler_id,
                intents=(),
                result_shape="by_player",
            )
        try:
            intent = PlaceCountersIntent(
                actor=context.actor,
                object_refs=(target,),
                counter_name=None,
                amount=TARGET_EACH_KIND_INCREMENT_AMOUNT,
                reason=reason,
                source_ref=source_ref,
                replacement_selections=tuple(raw_selections),
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(
            operation=self.operation,
            handler_id=self.handler_id,
            intents=(intent,),
        )


COUNTER_PLACEMENT_HANDLERS = (
    FixedCounterPlacementHandler(),
    FixedCounterPlacementBatchHandler(),
    FixedCounterPlacementSetHandler(),
    FixedCounterPlacementTargetSetHandler(),
    FixedPlayerCounterPlacementHandler(),
    AllKindCounterDoublingHandler(),
    PlayerAllKindCounterDoublingHandler(),
    TargetEachKindIncrementHandler(),
)


__all__ = [
    "COUNTER_PLACEMENT_HANDLERS",
    "TARGET_EACH_KIND_INCREMENT_AMOUNT",
    "TARGET_EACH_KIND_INCREMENT_CAPABILITY",
    "TARGET_EACH_KIND_INCREMENT_MECHANIC",
    "TARGET_EACH_KIND_INCREMENT_OP",
    "TARGET_EACH_KIND_INCREMENT_TEMPLATE_ID",
    "FixedCounterPlacementHandler",
    "FixedCounterPlacementBatchHandler",
    "FixedCounterPlacementSetHandler",
    "FixedCounterPlacementTargetSetHandler",
    "FixedPlayerCounterPlacementHandler",
    "TargetEachKindIncrementHandler",
    "decode_target_each_kind_increment",
    "target_each_kind_increment_effect",
    "target_each_kind_increment_node_capabilities",
    "target_each_kind_increment_target_schema",
]
