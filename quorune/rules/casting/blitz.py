from __future__ import annotations

"""Quote and validate a paid battlefield Blitz grant through ordinary casting."""

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from math import ceil

from ...ability_fragments import (
    CURRENT_ABILITY_FRAGMENT_COVERAGE, StaticComponentSpec, ability_fragment_to_dict, canonical_ability_fragments,
)
from ...cast_lifecycles import FIXED_CAST_LIFECYCLE_CONTEXT_FIELD, FixedCastLifecycleKind
from ...commander_cast_counts import controller_commander_cast_count
from ...continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
from ...continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect
from ...errors import GameRuleError
from ...selection.exile_cast import mana_value_of_cost
from ...semantic_runtime.battlefield_blitz import (
    BLITZ_CAST_COST_EVENT,
    BattlefieldBlitzHandler,
    BattlefieldBlitzKind,
    CurrentBlitzSource,
    GRANTED_BLITZ_FIELD,
    current_battlefield_blitz_sources,
)
from ...semantic_runtime.current_ability_components import program_has_current_ability_fragments
from ...util import parse_mana_symbols
from .face_queries import current_printed_cast_mana_cost
from .turn_cast_grants import underlying_cast_cost_option_id


@dataclass(frozen=True, slots=True)
class GrantedBlitzPrice:
    source: str
    program: str
    option: str
    threshold: int
    minimum_x: int
    priced_x: int
    schema_version: int = 1

    def __post_init__(self) -> None:
        if (type(self.schema_version) is not int or self.schema_version != 1
                or any(type(value) is not str or not value for value in (self.source, self.program, self.option))
                or type(self.threshold) is not int or self.threshold < 1
                or type(self.minimum_x) is not int or self.minimum_x < 0
                or type(self.priced_x) is not int or self.priced_x < self.minimum_x):
            raise ValueError("Granted Blitz requires a closed cast-price receipt")

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != set(cls.__dataclass_fields__):
            raise ValueError("Granted Blitz requires a closed cast-price receipt")
        return cls(**value)

    @property
    def draw_fragment(self) -> StaticComponentSpec:
        return StaticComponentSpec("cast.lifecycle.blitz.draw.v1:" + self.program)


def _creature_mana_cost(host, card, cast_type_line):
    record = host.card_record(card)
    if record is None:
        return ""
    if cast_type_line is None:
        cast_type_line = str(host._effective_card_data(card).get("type_line") or "")
    types, _, _ = host._type_parts(cast_type_line)
    return current_printed_cast_mana_cost(host, card, record) if "creature" in types else ""


def _minimum_x(mana_cost, threshold):
    base = mana_value_of_cost(mana_cost)
    if base >= threshold:
        return 0
    units = parse_mana_symbols(mana_cost).count("X")
    return ceil((threshold - base) / units) if units else None


def _eligible_blitz_grants(host, seat, mana_cost) -> tuple[tuple[CurrentBlitzSource, int], ...]:
    return tuple(
        (source, minimum)
        for source in current_battlefield_blitz_sources(host, seat)
        if source.spec.kind is BattlefieldBlitzKind.PRINTED_COST_GRANT
        and (minimum := _minimum_x(mana_cost, source.spec.amount)) is not None
    )


def granted_blitz_base_options(
    host, seat, card, *, ordinary, printed, enabled, cast_type_line, x_value, hint, existing_ids,
):
    """Add an alternate price only when the same ordinary cast is authorized."""
    if (not enabled or not host.semantics.programs_for_event(BLITZ_CAST_COST_EVENT)
            or not any(option in ordinary for option in printed)):
        return ()
    mana_cost = _creature_mana_cost(host, card, cast_type_line)
    if not mana_cost.strip():
        return ()
    grants = _eligible_blitz_grants(host, seat, mana_cost)
    if not grants:
        return ()
    source, minimum = min(grants, key=lambda value: (value[1], value[0].program_key, value[0].logical_object_id))
    if x_value is None and not hint and minimum:
        return ()
    chosen_x = minimum if x_value is None else x_value
    if type(chosen_x) is not int or chosen_x < minimum:
        return ()
    prices = printed
    if x_value is None and minimum:
        prices, _ = host._compiled_printed_cost_options(seat, card, x_value=minimum, hint=True)
    variants = len(prices) > 1
    prefix = "blitz-granted" if "blitz" in existing_ids or variants else "blitz"
    result = []
    for raw in prices:
        option_id = prefix + ":" + raw["id"] if variants else prefix
        receipt = GrantedBlitzPrice(source.logical_object_id, source.program_key, option_id,
                                  source.spec.amount, minimum, chosen_x)
        result.append({**raw, "id": option_id, "kind": "alternate", "label": "Blitz",
                       GRANTED_BLITZ_FIELD: asdict(receipt)})
    return tuple(result)


def validate_granted_blitz_option(host, seat, card, option, *, cast_type_line, x_value):
    raw = option.get(GRANTED_BLITZ_FIELD)
    if raw is None:
        return
    receipt = GrantedBlitzPrice.from_dict(raw)
    mana_cost = _creature_mana_cost(host, card, cast_type_line)
    effective_id = underlying_cast_cost_option_id(option)
    if (not mana_cost or receipt.option != option.get("base_cost_option", effective_id)
            or receipt.priced_x != (0 if x_value is None else x_value)
            or not any(
                (source.logical_object_id, source.program_key, source.spec.amount, minimum)
                == (receipt.source, receipt.program, receipt.threshold, receipt.minimum_x)
                for source, minimum in _eligible_blitz_grants(host, seat, mana_cost)
            )):
        raise ValueError("The battlefield Blitz grant changed before cost lock")


def battlefield_blitz_reduction(host, seat, option) -> int:
    lifecycle = option.get(FIXED_CAST_LIFECYCLE_CONTEXT_FIELD)
    if (GRANTED_BLITZ_FIELD not in option
            and not (isinstance(lifecycle, Mapping) and lifecycle.get("kind") == FixedCastLifecycleKind.BLITZ.value)):
        return 0
    count = controller_commander_cast_count(host.state, seat)
    if not count:
        return 0
    return count * sum(
        source.spec.amount
        for source in current_battlefield_blitz_sources(host, seat)
        if source.spec.kind is BattlefieldBlitzKind.COMMANDER_HISTORY_REDUCTION
    )


def grant_paid_battlefield_blitz(host, item, card) -> str:
    """Bind the selected instance's noncopiable layer-six effects."""
    receipt = GrantedBlitzPrice.from_dict(item.context[GRANTED_BLITZ_FIELD])
    handler = BattlefieldBlitzHandler(BattlefieldBlitzKind.PRINTED_COST_GRANT)
    program = host.semantics.get(receipt.program)
    if program is None or not any(
        descriptor.get("handler_id") == handler.handler_id
        and handler.validate(descriptor).amount == receipt.threshold
        for descriptor in program.handlers
    ):
        raise GameRuleError("The resolved Blitz payment lacks its registered grant")
    effect = create_resolution_continuous_effect(
        host,
        source=ResolutionEffectSource(
            stack_ref=item.ref, object_id=card.object_id, logical_object_id=card.logical_object_id, card_ref=card.ref,
        ),
        targets=(card,),
        layer=Layer.ABILITY,
        sublayer="6",
        operations=(
            ContinuousOperation("add_ability", "haste"),
            ContinuousOperation("add_ability_fragment", ability_fragment_to_dict(receipt.draw_fragment)),
        ),
        duration=ContinuousEffectDuration.ZONE_OBJECT,
    )
    if effect is None:
        raise GameRuleError("A paid battlefield Blitz grant requires continuous-effect state")
    return receipt.draw_fragment.semantic_key


def granted_blitz_stack_grant_applies(host, item, card) -> bool:
    raw = item.context.get(GRANTED_BLITZ_FIELD)
    if raw is None or card is None or card.zone != "stack":
        return False
    receipt = GrantedBlitzPrice.from_dict(raw)
    mana_cost = _creature_mana_cost(host, card, cast_type_line=None)
    return bool(mana_cost) and any(
        source.logical_object_id == receipt.source and source.program_key == receipt.program
        and source.spec.amount == receipt.threshold and minimum <= (item.x_value or 0)
        for source, minimum in _eligible_blitz_grants(host, item.controller, mana_cost)
    )


def blitz_draw_ability_is_current(host, source, schema_version, ability_key, characteristics):
    if type(ability_key) is not str:
        return False
    if schema_version == 3:
        return bool(ability_key.startswith("cast.lifecycle.blitz.draw.v1:")) and (
            StaticComponentSpec(ability_key) in canonical_ability_fragments(characteristics.get("ability_fragments", ()))
        )
    program = host.semantics.get(ability_key)
    return (
        schema_version == 2
        and program is not None
        and program.oracle_id == source.oracle_id
        and CURRENT_ABILITY_FRAGMENT_COVERAGE in program.coverage
        and program_has_current_ability_fragments(program, characteristics)
    )
