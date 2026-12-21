from __future__ import annotations

"""CR 611.3 / 613.1f / 702.141a dynamic graveyard Encore {MV} grants."""

from dataclasses import dataclass, replace
from hashlib import sha256
import math
import re
from typing import Any, Mapping

from ..abilities import ActivatedAbility
from ..ability_fragments import canonical_ability_fragments
from ..card_programs.admission import program_has_complete_card_program_admission
from ..characteristic_evaluation import defines_all_creature_types
from ..combat_entry_activations import (
    ENCORE_EFFECT_OPERATION,
    FIXED_COMBAT_ENTRY_LIFECYCLE_CAPABILITY_ID,
    FixedEncoreSpec,
)
from ..entity_models import CardInstance
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from ..util import mana_cost_to_vector
from .combat_entry_activations import fixed_encore_specs_from_descriptors
from .component_registry import exact_fields
from .context import SemanticNodeError


GRAVEYARD_ENCORE_MV_GRANT_HANDLER = "continuous.ability.graveyard-encore-mv-grant.v1"
GRAVEYARD_ENCORE_MV_GRANT_CAPABILITY = "continuous.ability.graveyard_encore_mv_grant"
GRAVEYARD_ENCORE_MV_TEMPLATE_ID = "fixed-graveyard-encore-mv-grant-v1"
GRAVEYARD_ENCORE_MV_COST_SOURCE = "mana_value"
SLIVER_GRAVEYARD_CREATURE_PREDICATE = ObjectQuerySpec(
    zones=("graveyard",),
    types_all=("creature",),
    subtypes_all=("sliver",),
    token=False,
)
CLOSED_GRAVEYARD_ENCORE_MV_PREDICATES = (SLIVER_GRAVEYARD_CREATURE_PREDICATE,)
_CHILD_KEY_RE = re.compile(r"^[^:\s]+:ability:granted:[^:\s]+:n[1-9][0-9]*$")
_X_SYMBOL_RE = re.compile(r"\{X\}", re.IGNORECASE)


def card_graveyard_encore_mana_value(data: Mapping[str, Any]) -> int:
    """Compute a graveyard card's integer mana value (CR 202.3, CR 202.3e: X=0)."""
    if "mana_value" in data and data["mana_value"] is not None:
        raw_mv = data["mana_value"]
        if (
            isinstance(raw_mv, bool)
            or not isinstance(raw_mv, (int, float))
            or not math.isfinite(raw_mv)
            or raw_mv < 0
            or not float(raw_mv).is_integer()
        ):
            raise SemanticNodeError("Graveyard Encore requires a nonnegative integer mana value")
        return int(raw_mv)
    mana_cost = str(data.get("mana_cost") or "").strip()
    if not mana_cost:
        return 0
    normalized = _X_SYMBOL_RE.sub("{0}", mana_cost)
    vector, complex_symbols = mana_cost_to_vector(normalized)
    if complex_symbols:
        raise SemanticNodeError(
            "Graveyard Encore mana value fallback cannot parse complex mana symbols without mana_value"
        )
    return sum(int(amount) for amount in vector.values())


def _canonical_encore_mv_spec(mana_value: int) -> FixedEncoreSpec:
    if type(mana_value) is not int or mana_value < 0:
        raise SemanticNodeError("Graveyard Encore mana value must be a nonnegative integer")
    cost_text = f"{{{mana_value}}}"
    mana_cost, complex_symbols = mana_cost_to_vector(cost_text)
    if complex_symbols:
        raise SemanticNodeError("Graveyard Encore generic cost failed to normalize")
    return FixedEncoreSpec(
        ability_id="ab1",
        line_index=0,
        oracle_line=f"Encore {cost_text}",
        cost_text=cost_text,
        mana_cost=FrozenMap(mana_cost),
    )


@dataclass(frozen=True, slots=True)
class GraveyardEncoreGrantHandler:
    handler_id: str = GRAVEYARD_ENCORE_MV_GRANT_HANDLER
    schema_version: int = 1
    family: str = GRAVEYARD_ENCORE_MV_GRANT_CAPABILITY
    event: str = "characteristics.evaluate"
    rule_references: tuple[str, ...] = (
        "202.3",
        "202.3e",
        "602.2",
        "611.3a",
        "611.3b",
        "613.1f",
        "702.141a",
    )
    capability_dependencies: tuple[str, ...] = (
        GRAVEYARD_ENCORE_MV_GRANT_CAPABILITY,
        FIXED_COMBAT_ENTRY_LIFECYCLE_CAPABILITY_ID,
    )

    def validate(self, descriptor: Mapping[str, Any]) -> tuple[ObjectQuerySpec, str]:
        exact_fields(
            descriptor,
            {
                "handler_id",
                "schema_version",
                "event",
                "predicate",
                "cost_source",
                "child_semantic_key",
            },
            field="graveyard encore grant",
        )
        if (
            descriptor["handler_id"] != self.handler_id
            or descriptor["event"] != self.event
            or type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != self.schema_version
        ):
            raise SemanticNodeError("Graveyard Encore grant requires its closed handler and event")
        if descriptor["cost_source"] != GRAVEYARD_ENCORE_MV_COST_SOURCE:
            raise SemanticNodeError("Graveyard Encore grant requires mana_value cost derivation")
        child_key = descriptor["child_semantic_key"]
        if type(child_key) is not str or _CHILD_KEY_RE.fullmatch(child_key) is None:
            raise SemanticNodeError("Graveyard Encore grant requires a canonical granted child key")
        try:
            predicate = ObjectQuerySpec.from_dict(descriptor["predicate"])
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        if predicate not in CLOSED_GRAVEYARD_ENCORE_MV_PREDICATES:
            raise SemanticNodeError("Graveyard Encore grant predicate is outside closed scopes")
        return predicate, child_key

    def may_affect_static_components(self, descriptor: Mapping[str, Any]) -> bool:
        self.validate(descriptor)
        return False

    def lower(self, descriptor: Mapping[str, Any], context: Any):
        self.validate(descriptor)
        # Dynamic per-recipient cost ({X} = mana value) is materialized directly in
        # activated-ability queries so each graveyard card reflects its own current MV.
        return ()


def _matches_graveyard_encore_predicate(
    host: Any,
    card: CardInstance,
    data: Mapping[str, Any],
    predicate: ObjectQuerySpec,
) -> bool:
    if predicate.token is False and card.is_token:
        return False
    if predicate.token is True and not card.is_token:
        return False
    types, subtypes, _ = host._type_parts(str(data.get("type_line") or ""))
    types_cf = {t.casefold() for t in types}
    subtypes_cf = {s.casefold() for s in subtypes}
    if predicate.types_all and not set(predicate.types_all) <= types_cf:
        return False
    if predicate.subtypes_all:
        fragments = canonical_ability_fragments(data.get("ability_fragments", ()))
        is_changeling = "creature" in types_cf and defines_all_creature_types(fragments)
        if not is_changeling and not set(predicate.subtypes_all) <= subtypes_cf:
            return False
    return True


def _validated_granted_encore_child(host: Any, child_key: str):
    program = host.semantics.get(child_key)
    if (
        program is None
        or program.event != "activate"
        or program.active_zone != "graveyard"
        or program.provenance.get("granted_only") is not True
        or program.target_schema is not None
        or program.event_condition is not None
        or not any(effect.get("op") == ENCORE_EFFECT_OPERATION for effect in program.effects)
        or not program_has_complete_card_program_admission(program)
        or not host.semantic_program_is_current_trusted(program)
    ):
        return None
    try:
        specs = fixed_encore_specs_from_descriptors(program.handlers)
    except ValueError:
        return None
    if len(specs) != 1:
        return None
    return program


def granted_graveyard_encore_abilities(
    host: Any,
    card: CardInstance,
) -> tuple[ActivatedAbility, ...]:
    """Return dynamic Encore {MV} activations granted by live battlefield sources."""
    if card.zone != "graveyard" or card.object_kind != "card" or card.is_token or card.face_down:
        return ()
    semantics = getattr(host, "semantics", None)
    if semantics is None:
        return ()
    from ..rules import cross_zone_characteristics

    present = cross_zone_characteristics._characteristic_eval_handler_ids(semantics)
    if present is not None:
        if GRAVEYARD_ENCORE_MV_GRANT_HANDLER not in present:
            return ()
    elif not any(
        descriptor.get("handler_id") == GRAVEYARD_ENCORE_MV_GRANT_HANDLER
        for program in semantics.programs_for_event("characteristics.evaluate")
        for descriptor in program.handlers
    ):
        return ()

    handler = GraveyardEncoreGrantHandler()
    card_data: Mapping[str, Any] | None = None
    mana_value: int | None = None
    found: dict[str, ActivatedAbility] = {}
    for source in host._semantic_event_sources(zones={"battlefield"}):
        if source.controller != card.owner or getattr(source, "phased_out", False):
            continue
        source_keys = host._effective_static_component_keys(source)
        for key in source_keys:
            program = semantics.get(key)
            if (
                program is None
                or program.event != "characteristics.evaluate"
                or not host.semantic_program_is_current_trusted(program)
            ):
                continue
            for descriptor in program.handlers:
                if descriptor.get("handler_id") != GRAVEYARD_ENCORE_MV_GRANT_HANDLER:
                    continue
                predicate, child_key = handler.validate(descriptor)
                if child_key.partition(":")[0] != key.partition(":")[0]:
                    continue
                child_program = _validated_granted_encore_child(host, child_key)
                if child_program is None:
                    continue
                if card_data is None:
                    card_data = host._effective_card_data(card)
                if not _matches_graveyard_encore_predicate(host, card, card_data, predicate):
                    continue
                if mana_value is None:
                    mana_value = card_graveyard_encore_mana_value(card_data)
                suffix = sha256(source.logical_object_id.encode("utf-8")).hexdigest()[:20]
                ability_id = f"{child_program.ability_id}#encore-{suffix}"
                if ability_id in found:
                    continue
                base = _canonical_encore_mv_spec(mana_value).to_activated_ability()
                found[ability_id] = replace(
                    base,
                    ability_id=ability_id,
                    line_index=26_000 + len(found),
                    builtin_semantic_key=child_program.key,
                )
    return tuple(found.values())


__all__ = [
    "CLOSED_GRAVEYARD_ENCORE_MV_PREDICATES",
    "GRAVEYARD_ENCORE_MV_COST_SOURCE",
    "GRAVEYARD_ENCORE_MV_GRANT_CAPABILITY",
    "GRAVEYARD_ENCORE_MV_GRANT_HANDLER",
    "GRAVEYARD_ENCORE_MV_TEMPLATE_ID",
    "SLIVER_GRAVEYARD_CREATURE_PREDICATE",
    "GraveyardEncoreGrantHandler",
    "card_graveyard_encore_mana_value",
    "granted_graveyard_encore_abilities",
]
