"""Neutral owner for static hand-zone cycling grants.

CR 402.1, 602.1, 602.2, 611.3a, 611.3b, 613.1f, 702.29, 702.29a, 702.29b:
"Each <type> card in your hand has cycling <cost>."

Strictly grants a fixed ordinary-mana cycling activated ability to matching
cards in the source permanent's controller's hand while the source remains
on the battlefield (not phased out) with a current trusted static component.
Opponents' hands, non-matching card types, non-hand zones, and detached or
untrusted descriptors never receive the grant.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re
from typing import Any

from ..abilities import ActivatedAbility
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import thaw_value
from ..util import mana_cost_to_vector


HANDLER_ID = "continuous.ability.hand-zone-cycling-grant.v1"
SCHEMA_VERSION = 1
CAPABILITY_ID = "continuous.ability.hand_zone_cycling_grant"
TEMPLATE_ID = "fixed-hand-zone-cycling-grant-v1"
EVENT = "characteristics.evaluate"
GRANTED_CYCLING_ABILITY_PREFIX = "granted:cycling:"
GRANTED_CYCLING_EFFECT_KEY = "builtin:draw:1"
GRANTED_CYCLING_EFFECT_TEXT = "Draw a card."
GRANTED_CYCLING_LINE_INDEX_BASE = 26_000

RULE_REFERENCES: tuple[str, ...] = (
    "402.1",
    "602.1",
    "602.2",
    "611.3a",
    "611.3b",
    "613.1f",
    "702.29",
    "702.29a",
    "702.29b",
)

DEPENDENCIES: tuple[str, ...] = (
    "activation.cycling.hand",
    "zone.draw.library_to_hand",
    "continuous.characteristics.fixed_public_state",
)

FULL_DEPENDENCIES: tuple[str, ...] = (
    CAPABILITY_ID,
    *DEPENDENCIES,
)

MECHANICS: tuple[str, ...] = (
    "cycling",
    "cr-402-1-hand",
    "cr-613-1f-layer6-abilities",
    "cr-702-29a-cycling",
)

SUPPORTED_HAND_CARD_TYPES: frozenset[str] = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "instant",
        "land",
        "planeswalker",
        "sorcery",
    }
)

_ORDINARY_MANA_COST_RE = re.compile(
    r"^(?:\{(?:0|[1-9]\d*|[WUBRGC])\})+$",
    re.IGNORECASE,
)

_DESCRIPTOR_KEYS: frozenset[str] = frozenset(
    {
        "handler_id",
        "schema_version",
        "event",
        "predicate",
        "cost_text",
    }
)


def normalize_cycling_mana_cost(cost_text: str) -> tuple[str, dict[str, int]]:
    """Validate and normalize one fixed ordinary mana cycling cost."""
    if type(cost_text) is not str:
        raise ValueError("Hand-zone cycling grant cost_text must be a string")
    stripped = cost_text.strip()
    if _ORDINARY_MANA_COST_RE.fullmatch(stripped) is None:
        raise ValueError(
            "Hand-zone cycling grant requires a fixed ordinary mana cost"
        )
    canonical = stripped.upper()
    mana_vector, complex_symbols = mana_cost_to_vector(canonical)
    if complex_symbols:
        raise ValueError(
            "Hand-zone cycling grant rejects complex mana symbols"
        )
    return canonical, dict(mana_vector)


def build_hand_zone_cycling_predicate(card_type: str) -> ObjectQuerySpec:
    """Build the closed recipient predicate for one supported card type in hand."""
    if type(card_type) is not str:
        raise ValueError("Hand-zone cycling grant card_type must be a string")
    normalized = card_type.strip().casefold()
    if normalized not in SUPPORTED_HAND_CARD_TYPES:
        raise ValueError(
            f"Unsupported hand-zone cycling grant card type: {card_type!r}"
        )
    return ObjectQuerySpec(zones=("hand",), types_all=(normalized,))


def build_hand_zone_cycling_descriptor(
    *,
    card_type: str,
    cost_text: str,
) -> dict[str, Any]:
    """Build a canonical closed runtime descriptor for one hand-zone cycling grant."""
    predicate = build_hand_zone_cycling_predicate(card_type)
    canonical_cost, _ = normalize_cycling_mana_cost(cost_text)
    return {
        "handler_id": HANDLER_ID,
        "schema_version": SCHEMA_VERSION,
        "event": EVENT,
        "predicate": predicate.to_dict(),
        "cost_text": canonical_cost,
    }


def validate_hand_zone_cycling_descriptor(
    descriptor: Mapping[str, Any],
) -> tuple[ObjectQuerySpec, str]:
    """Validate one closed hand-zone cycling grant descriptor."""
    if not isinstance(descriptor, Mapping):
        raise ValueError("Hand-zone cycling grant descriptor must be a mapping")
    raw = thaw_value(descriptor)
    if not isinstance(raw, Mapping) or set(raw) != _DESCRIPTOR_KEYS:
        raise ValueError("Hand-zone cycling grant descriptor has invalid keys")
    if raw["handler_id"] != HANDLER_ID:
        raise ValueError("Hand-zone cycling grant descriptor has invalid handler_id")
    if type(raw["schema_version"]) is not int or raw["schema_version"] != SCHEMA_VERSION:
        raise ValueError("Hand-zone cycling grant descriptor has invalid schema_version")
    if raw["event"] != EVENT:
        raise ValueError("Hand-zone cycling grant descriptor has invalid event")
    raw_predicate = raw["predicate"]
    if not isinstance(raw_predicate, Mapping):
        raise ValueError("Hand-zone cycling grant predicate must be a mapping")
    query = ObjectQuerySpec.from_dict(raw_predicate)
    if query.zones != ("hand",):
        raise ValueError("Hand-zone cycling grant predicate must target only the hand zone")
    if len(query.types_all) != 1 or query.types_all[0] not in SUPPORTED_HAND_CARD_TYPES:
        raise ValueError("Hand-zone cycling grant predicate requires one supported card type")
    expected_query = ObjectQuerySpec(zones=("hand",), types_all=(query.types_all[0],))
    if query != expected_query:
        raise ValueError(
            "Hand-zone cycling grant predicate must not carry owner, controller, or extra filters"
        )
    canonical_cost, _ = normalize_cycling_mana_cost(raw["cost_text"])
    return expected_query, canonical_cost


@dataclass(frozen=True, slots=True)
class HandZoneCyclingGrantHandler:
    """Runtime continuous-layer component for controller-hand cycling grants."""

    handler_id: str = HANDLER_ID
    schema_version: int = SCHEMA_VERSION
    family: str = CAPABILITY_ID
    event: str = EVENT
    rule_references: tuple[str, ...] = RULE_REFERENCES
    capability_dependencies: tuple[str, ...] = FULL_DEPENDENCIES

    def validate(self, descriptor: Mapping[str, Any]) -> tuple[ObjectQuerySpec, str]:
        return validate_hand_zone_cycling_descriptor(descriptor)

    def may_affect_static_components(self, descriptor: Mapping[str, Any]) -> bool:
        self.validate(descriptor)
        return False

    def lower(self, descriptor: Mapping[str, Any], context: Any) -> tuple[Any, ...]:
        del context
        self.validate(descriptor)
        # Dynamic hand-zone cycling abilities are materialized directly in
        # activated-ability queries so grants bind strictly to the live
        # battlefield source incarnation and expire immediately when it leaves.
        return ()


def granted_cycling_activated_ability(
    *,
    ability_id: str,
    line_index: int,
    cost_text: str,
) -> ActivatedAbility:
    """Build the canonical hand-only cycling ActivatedAbility for a granted instance."""
    if type(ability_id) is not str or not ability_id.startswith(GRANTED_CYCLING_ABILITY_PREFIX):
        raise ValueError("Granted cycling ability_id must carry the canonical prefix")
    if type(line_index) is not int or line_index < 0:
        raise ValueError("Granted cycling line_index must be a nonnegative integer")
    canonical_cost, mana_vector = normalize_cycling_mana_cost(cost_text)
    return ActivatedAbility(
        ability_id=ability_id,
        line_index=line_index,
        oracle_line=f"Cycling {canonical_cost} ({canonical_cost}, Discard this card: Draw a card.)",
        cost_text=canonical_cost,
        effect_text=GRANTED_CYCLING_EFFECT_TEXT,
        zones=("hand",),
        mana=mana_vector,
        discard_source=True,
        builtin_semantic_key=GRANTED_CYCLING_EFFECT_KEY,
    )


def is_granted_hand_zone_cycling_ability(ability: Any) -> bool:
    """Return True iff ``ability`` is an unmodified granted hand-zone cycling activation."""
    if not isinstance(ability, ActivatedAbility):
        return False
    return (
        ability.ability_id.startswith(GRANTED_CYCLING_ABILITY_PREFIX)
        and ability.zones == ("hand",)
        and ability.discard_source is True
        and ability.effect_text == GRANTED_CYCLING_EFFECT_TEXT
        and ability.builtin_semantic_key == GRANTED_CYCLING_EFFECT_KEY
        and ability.mana_ability is False
        and ability.sorcery_speed is False
        and ability.tap_source is False
        and ability.untap_source is False
        and ability.sacrifice_source is False
        and ability.exile_source is False
        and ability.life_payment == 0
        and ability.energy_payment == 0
        and not ability.choices
        and not ability.mana_cost_options
        and not ability.complex_symbols
        and ability.announced_x_symbols is None
        and _ORDINARY_MANA_COST_RE.fullmatch(ability.cost_text) is not None
    )


def matches_hand_zone_cycling_recipient(
    host: Any,
    card: Any,
    data: Mapping[str, Any],
    predicate: ObjectQuerySpec,
) -> bool:
    """Return True iff ``card`` in hand currently matches ``predicate``."""
    if (
        getattr(card, "zone", None) != "hand"
        or getattr(card, "object_kind", None) != "card"
        or getattr(card, "is_token", False)
        or getattr(card, "face_down", False)
    ):
        return False
    types, _subtypes, _supertypes = host._type_parts(str(data.get("type_line") or ""))
    types_cf = {str(item).casefold() for item in types}
    return set(predicate.types_all) <= types_cf


def _semantics_has_handler(semantics: Any) -> bool:
    from . import cross_zone_characteristics

    present = cross_zone_characteristics._characteristic_eval_handler_ids(semantics)
    if present is not None:
        return HANDLER_ID in present
    for program in semantics.programs_for_event(EVENT):
        for descriptor in getattr(program, "handlers", ()):
            if isinstance(descriptor, Mapping) and descriptor.get("handler_id") == HANDLER_ID:
                return True
    return False


def granted_hand_zone_cycling_abilities(
    host: Any,
    card: Any,
) -> tuple[ActivatedAbility, ...]:
    """Return cycling abilities currently granted to ``card`` in its owner's hand.

    Strictly scoped to:
    - ``card.zone == "hand"``, non-token, face-up card objects
    - Live, unphased battlefield sources controlled by ``card.owner``
    - Current trusted ``characteristics.evaluate`` static component programs
    - Closed validated descriptors matching ``card``'s effective card types
    """
    if (
        getattr(card, "zone", None) != "hand"
        or getattr(card, "object_kind", None) != "card"
        or getattr(card, "is_token", False)
        or getattr(card, "face_down", False)
    ):
        return ()
    semantics = getattr(host, "semantics", None)
    if semantics is None or not _semantics_has_handler(semantics):
        return ()

    card_data: Mapping[str, Any] | None = None
    found: dict[str, ActivatedAbility] = {}
    for source in host._semantic_event_sources(zones={"battlefield"}):
        if source.controller != card.owner or getattr(source, "phased_out", False):
            continue
        source_keys = host._effective_static_component_keys(source)
        for key in source_keys:
            program = semantics.get(key)
            if (
                program is None
                or program.event != EVENT
                or not host.semantic_program_is_current_trusted(program)
            ):
                continue
            for descriptor in getattr(program, "handlers", ()):
                if not isinstance(descriptor, Mapping) or descriptor.get("handler_id") != HANDLER_ID:
                    continue
                try:
                    predicate, cost_text = validate_hand_zone_cycling_descriptor(descriptor)
                except (TypeError, ValueError):
                    continue
                if card_data is None:
                    card_data = host._effective_card_data(card)
                if not matches_hand_zone_cycling_recipient(host, card, card_data, predicate):
                    continue
                identity = f"{source.logical_object_id}:{key}:{predicate.types_all[0]}:{cost_text}"
                suffix = sha256(identity.encode("utf-8")).hexdigest()[:20]
                ability_id = f"{GRANTED_CYCLING_ABILITY_PREFIX}{suffix}"
                if ability_id in found:
                    continue
                found[ability_id] = granted_cycling_activated_ability(
                    ability_id=ability_id,
                    line_index=GRANTED_CYCLING_LINE_INDEX_BASE + len(found),
                    cost_text=cost_text,
                )
    return tuple(found[key] for key in sorted(found))


def granted_cycling_event_snapshot(
    host: Any,
    proposal: Any,
    source: Any,
    ability: Any,
) -> tuple[Any, Mapping[str, Any], str] | None:
    """Capture the ``card.cycled`` event snapshot for a granted hand-zone cycling activation."""
    import copy

    if not is_granted_hand_zone_cycling_ability(ability):
        return None
    if getattr(source, "zone", None) != "hand" or getattr(proposal, "source_zone", None) != "hand":
        return None
    return (
        copy.deepcopy(source),
        copy.deepcopy(host._effective_card_data(source)),
        "cycling",
    )


def hand_zone_cycling_grant_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching static program."""
    deps = tuple(getattr(program, "capability_dependencies", ()) or ())
    handlers = tuple(getattr(program, "handlers", ()) or ())
    mentions_handler = any(
        isinstance(descriptor, Mapping) and descriptor.get("handler_id") == HANDLER_ID
        for descriptor in handlers
    )
    mentions_historic = any(
        isinstance(descriptor, Mapping)
        and descriptor.get("handler_id") == "continuous.ability.hand-historic-cycling-grant.v1"
        for descriptor in handlers
    )
    if mentions_historic and not mentions_handler:
        return ()
    if CAPABILITY_ID not in deps and not mentions_handler:
        return ()
    if (
        getattr(program, "event", None) != EVENT
        or getattr(program, "active_zone", None) != "battlefield"
        or getattr(program, "target_schema", None) is not None
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "effects", ())
        or len(handlers) != 1
    ):
        raise ValueError(
            "Hand-zone cycling grant requires one battlefield characteristics.evaluate handler"
        )
    validate_hand_zone_cycling_descriptor(handlers[0])
    return FULL_DEPENDENCIES


__all__ = [
    "CAPABILITY_ID",
    "DEPENDENCIES",
    "EVENT",
    "FULL_DEPENDENCIES",
    "GRANTED_CYCLING_ABILITY_PREFIX",
    "GRANTED_CYCLING_EFFECT_KEY",
    "GRANTED_CYCLING_EFFECT_TEXT",
    "GRANTED_CYCLING_LINE_INDEX_BASE",
    "HANDLER_ID",
    "HandZoneCyclingGrantHandler",
    "MECHANICS",
    "RULE_REFERENCES",
    "SCHEMA_VERSION",
    "SUPPORTED_HAND_CARD_TYPES",
    "TEMPLATE_ID",
    "build_hand_zone_cycling_descriptor",
    "build_hand_zone_cycling_predicate",
    "granted_cycling_activated_ability",
    "granted_cycling_event_snapshot",
    "granted_hand_zone_cycling_abilities",
    "hand_zone_cycling_grant_runtime_dependencies",
    "is_granted_hand_zone_cycling_ability",
    "matches_hand_zone_cycling_recipient",
    "normalize_cycling_mana_cost",
    "validate_hand_zone_cycling_descriptor",
]
