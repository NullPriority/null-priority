"""Bilbo, Thief in the Night: typed attack-triggered graveyard cast + instant/sorcery exile rider.

The nonhand spell cost reduction ("Spells you cast from anywhere other than your hand cost {1} less
to cast.") is already lowered by ``public-fixed-spell-cost-modifier-v1``.

Exact locked-file hook required to activate live commits:
    File: quorune/rules/casting/commit.py (after line 1064, inside ``_build_stack_item``)
        from ..bilbo_thief_in_the_night import mark_bilbo_graveyard_cast
        mark_bilbo_graveyard_cast(card, proposal, selected_option)

No edit is required in ``quorune/replacement/application.py`` or
``quorune/semantic_runtime/zone_replacements.py`` because line 1117 of
``zone_replacements.py`` already collects ``cast_grant_rider_replacements(subject_cards, subjects)``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap
from ..replacement.model import ReplacementEffect
from .cast_grant_riders import (
    CAST_GRANT_RIDER_FIELD,
    CastGrantRiderBinding,
    cast_grant_rider_replacements,
)
from .p2_common import normalize_tokens, primary_types
from .rdup_1_common import GatedNodeSpec, compile_gated_faces

CAPABILITY = "trigger.attack.graveyard_cast_artifact_instant_sorcery_exile_rider"
SOURCE_NAME = "Bilbo, Thief in the Night"
NONHAND_COST_TEMPLATE = "public-fixed-spell-cost-modifier-v1"
BILBO_TEMPLATE_ID = "bilbo-thief-attack-graveyard-cast-v1"
BILBO_TRIGGER_TEXT = (
    "Whenever Bilbo attacks, you may cast an artifact, instant, or sorcery spell from your "
    "graveyard. If an instant or sorcery spell cast this way would be put into your graveyard, "
    "exile it instead."
)
OPTION_FIELD = "bilbo_graveyard_cast"
MARKER_FIELD = "bilbo_thief_attack_graveyard_cast_version"
OPERATION = "bilbo_attack_graveyard_cast"

BILBO_CAST_TYPES = frozenset({"artifact", "instant", "sorcery"})
BILBO_EXILE_TYPES = frozenset({"instant", "sorcery"})

DEPENDENCIES = (
    CAPABILITY,
    "casting.cost.modifier.fixed_query",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)

COMMIT_HOOK_SPEC = {
    "file": "quorune/rules/casting/commit.py",
    "after_line": 1064,
    "lines": (
        "from ..bilbo_thief_in_the_night import mark_bilbo_graveyard_cast",
        "mark_bilbo_graveyard_cast(card, proposal, selected_option)",
    ),
    "replacement_hook": (
        "None needed: quorune/semantic_runtime/zone_replacements.py:1117 already calls "
        "cast_grant_rider_replacements(subject_cards, subjects)."
    ),
}


def is_bilbo_castable_type(card_types: Iterable[str]) -> bool:
    """Return True if card types allow casting via Bilbo (artifact, instant, or sorcery)."""
    normalized = normalize_tokens(card_types)
    return "land" not in normalized and bool(normalized & BILBO_CAST_TYPES)


def is_bilbo_exile_type(card_types: Iterable[str]) -> bool:
    """Return True if a spell cast via Bilbo must be exiled instead of going to graveyard."""
    normalized = normalize_tokens(card_types)
    return bool(normalized & BILBO_EXILE_TYPES)


@dataclass(frozen=True, slots=True)
class BilboGraveyardCastPermission:
    """Closed, incarnation-bound marker for a spell cast via Bilbo's attack trigger."""

    controller: str
    source_ref: str
    logical_object_id: str
    card_ref: str
    card_types: tuple[str, ...]
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("BilboGraveyardCastPermission requires schema_version=1")
        for label, value in (
            ("controller", self.controller),
            ("source_ref", self.source_ref),
            ("logical_object_id", self.logical_object_id),
            ("card_ref", self.card_ref),
        ):
            if type(value) is not str or not value:
                raise ValueError(f"BilboGraveyardCastPermission requires non-empty {label}")
        normalized = tuple(sorted(normalize_tokens(self.card_types)))
        if not normalized or not is_bilbo_castable_type(normalized):
            raise ValueError(
                f"Bilbo graveyard cast requires artifact, instant, or sorcery types, got {self.card_types!r}"
            )
        object.__setattr__(self, "card_types", normalized)

    @property
    def requires_exile_replacement(self) -> bool:
        return is_bilbo_exile_type(self.card_types)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "controller": self.controller,
            "source_ref": self.source_ref,
            "logical_object_id": self.logical_object_id,
            "card_ref": self.card_ref,
            "card_types": list(self.card_types),
        }

    @classmethod
    def from_dict(cls, value: Any) -> BilboGraveyardCastPermission:
        expected = {
            "schema_version",
            "controller",
            "source_ref",
            "logical_object_id",
            "card_ref",
            "card_types",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("BilboGraveyardCastPermission fields are closed")
        raw_types = value["card_types"]
        if not isinstance(raw_types, (list, tuple)):
            raise ValueError("BilboGraveyardCastPermission card_types must be a sequence")
        return cls(
            schema_version=value["schema_version"],
            controller=value["controller"],
            source_ref=value["source_ref"],
            logical_object_id=value["logical_object_id"],
            card_ref=value["card_ref"],
            card_types=tuple(raw_types),
        )


def event_condition() -> dict[str, str]:
    return {"field": "card", "op": "eq", "value": "$source.ref"}


def effect_spec() -> dict[str, Any]:
    return {"op": OPERATION, MARKER_FIELD: 1}


def uses_bilbo_thief_in_the_night(effect: Any) -> bool:
    return isinstance(effect, Mapping) and MARKER_FIELD in effect


def bilbo_runtime_dependencies(program: Any) -> tuple[str, ...]:
    from .effect_shape_walkers import nested_effects

    if not any(uses_bilbo_thief_in_the_night(eff) for eff in nested_effects((program.effects, program.handlers))):
        return ()
    if (
        (program.event, program.active_zone) != ("creature.attacks", "battlefield")
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.handlers
        or FrozenMap(program.event_condition or {}) != FrozenMap(event_condition())
        or len(program.effects) != 1
        or FrozenMap(program.effects[0]) != FrozenMap(effect_spec())
    ):
        raise ValueError("Bilbo, Thief in the Night requires its exact attack trigger")
    return DEPENDENCIES


def eligible_bilbo_graveyard_cards(host: Any, controller: str) -> tuple[Any, ...]:
    """Return owned graveyard cards castable via Bilbo's attack trigger."""
    eligible = []
    for card in host.state.cards.values():
        if card.zone != "graveyard" or card.owner != controller:
            continue
        data = host._effective_card_data(card)
        types = primary_types(str(data.get("type_line") or ""))
        if is_bilbo_castable_type(types):
            eligible.append(card)
    return tuple(sorted(eligible, key=lambda c: (c.zone_timestamp, c.object_id)))


def build_bilbo_cast_option_marker(
    *,
    controller: str,
    source_ref: str,
    logical_object_id: str,
    card_ref: str,
    card_types: Iterable[str],
) -> dict[str, Any]:
    """Build the closed ``selected_option`` payload for a Bilbo graveyard cast."""
    permission = BilboGraveyardCastPermission(
        controller=controller,
        source_ref=source_ref,
        logical_object_id=logical_object_id,
        card_ref=card_ref,
        card_types=tuple(card_types),
    )
    return {OPTION_FIELD: permission.to_dict()}


def mark_bilbo_graveyard_cast(
    card: Any,
    proposal: Any,
    selected_option: Mapping[str, Any],
) -> CastGrantRiderBinding | None:
    """Exact commit hook for ``quorune/rules/casting/commit.py`` line 1064.

    Attaches ``CastGrantRiderBinding(rider='graveyard_exile', ...)`` when the spell
    cast through Bilbo's permission is an instant or sorcery. Pure artifact spells
    cast this way go to their owner's graveyard normally.
    """
    raw = selected_option.get(OPTION_FIELD) if isinstance(selected_option, Mapping) else None
    if raw is None:
        return None
    permission = BilboGraveyardCastPermission.from_dict(raw)
    if permission.controller != proposal.seat or permission.card_ref != card.ref:
        raise ValueError("Bilbo graveyard cast marker does not match the committed spell")
    proposal_types = primary_types(str(getattr(proposal, "type_line", "") or ""))
    effective_types = proposal_types or frozenset(permission.card_types)
    if not is_bilbo_castable_type(effective_types):
        raise ValueError("Bilbo graveyard cast committed spell is not an artifact, instant, or sorcery")
    if not is_bilbo_exile_type(effective_types):
        return None
    binding = CastGrantRiderBinding(
        rider="graveyard_exile",
        logical_object_id=card.logical_object_id,
        caster=proposal.seat,
        source_ref=permission.source_ref,
        owner=card.owner,
    )
    card.annotations[CAST_GRANT_RIDER_FIELD] = binding.to_dict()
    return binding


def bilbo_graveyard_exile_replacement(
    cards: Mapping[str, Any],
    subjects: Sequence[Any],
) -> tuple[ReplacementEffect, ...]:
    """Return active Bilbo graveyard-to-exile replacement effects for zone-move subjects."""
    return cast_grant_rider_replacements(cards, subjects)


def compile_bilbo_faces(
    faces: Sequence[Any],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[Any, ...]:
    """Lower Bilbo, Thief in the Night's attack-trigger node under strict capability gating."""
    return compile_gated_faces(
        faces,
        face_name=SOURCE_NAME,
        expected_node_count=2,
        require_clean_node_indices=(0,),
        dependencies=DEPENDENCIES,
        node_specs=(
            GatedNodeSpec(
                index=1,
                match_text=BILBO_TRIGGER_TEXT,
                kind="triggered_ability",
                active_zone="battlefield",
                event="creature.attacks",
                event_condition=event_condition(),
                # Dedicated attack-trigger / commit hook; op is not a generic SemanticProgram op.
                lowerable=False,
                template_id=BILBO_TEMPLATE_ID,
                effects=(effect_spec(),),
                mechanics=(
                    "bilbo-attack-graveyard-cast",
                    "cr-603-handling-triggered-abilities",
                    "cr-614-replacement-effects",
                ),
                blocked_reason=(
                    "Bilbo, Thief in the Night requires attack-triggered graveyard cast permission "
                    "for artifacts, instants, and sorceries with an instant/sorcery exile rider."
                ),
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
