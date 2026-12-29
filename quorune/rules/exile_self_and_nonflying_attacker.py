"""Neutral owner for activated self-exile and nonflying-attacker exile.

CR 115.1, 115.1c, 400.7, 406.1, 406.2, 602.2, 608.2b, 608.2c, 609.3, 701.13a:
"<cost>, {T}: Exile this creature and target creature without flying that's attacking you."

On activation, validates a single battlefield creature target without flying
that is currently attacking the activating player directly (not another player
and not a planeswalker). On resolution, revalidates the target (CR 608.2b); if
the target is no longer legal, the ability fizzles and the source is not exiled.
If the target is legal, exiles the exact original battlefield incarnation of
the source if it is still on the battlefield and not phased out (CR 400.7,
608.2c, 609.3), and always exiles the legal target through the canonical
zone-change destination replacement boundary.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..combat_relationship_state import CombatCounts, current_attacker
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from .rdup_5_common import is_closed_typed_program


MECHANIC = "exile-self-and-nonflying-attacker"
TEMPLATE = "activated-exile-self-and-nonflying-attacker-v1"
ACTIVE_ZONE = "battlefield"
OPERATION = "exile_self_and_nonflying_attacker"
VERSION_FIELD = "exile_self_and_nonflying_attacker_version"
VERSION = 1
SPEC_FIELD = "exile_self_and_nonflying_attacker"

CORE_MECHANICS: tuple[str, ...] = (
    "cr-115-targets",
    "exile",
    MECHANIC,
)

# Reuses existing trusted capabilities across traditional, commander_duel,
# and commander_review. Zero new capability IDs are introduced.
DEPENDENCIES: tuple[str, ...] = (
    "permanent.exile.effect",
    "target.revalidate_resolution",
    "zone.change.destination_replacement",
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", VERSION_FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset({"source", "target"})
_TARGET_SCHEMA_KEYS = frozenset(
    {"zone", "types_any", "keywords_none", "combat_state", "count"}
)


@dataclass(frozen=True, slots=True)
class ExileSelfAndNonflyingAttackerSpec:
    """Closed specification for exiling the source creature and one nonflying attacker."""

    source: str = "$source.zone_object"
    target: str = "$target.0"

    def __post_init__(self) -> None:
        if self.source != "$source.zone_object":
            raise ValueError(
                "Exile-self-and-nonflying-attacker source must be '$source.zone_object'"
            )
        if self.target != "$target.0":
            raise ValueError(
                "Exile-self-and-nonflying-attacker target must be '$target.0'"
            )

    def to_dict(self) -> dict[str, str]:
        return {"source": self.source, "target": self.target}

    @classmethod
    def from_dict(cls, raw: object) -> ExileSelfAndNonflyingAttackerSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Exile-self-and-nonflying-attacker spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Exile-self-and-nonflying-attacker spec keys are invalid")
        return cls(source=data["source"], target=data["target"])


@dataclass(frozen=True, slots=True)
class ExileSelfAndNonflyingAttackerResult:
    """Committed public outcome of resolving one self-and-attacker exile activation."""

    controller: str
    source_exiled_ref: str | None
    target_exiled_ref: str | None
    source_skipped: bool
    fizzled: bool
    destinations: tuple[tuple[str, str], ...]


def nonflying_attacker_target_schema() -> dict[str, Any]:
    """Return the canonical target schema for 'target creature without flying that's attacking you'."""
    return {
        "zone": "battlefield",
        "types_any": ("creature",),
        "keywords_none": ("flying",),
        "combat_state": "attacking_actor",
        "count": 1,
    }


def exile_self_and_nonflying_attacker_effect() -> dict[str, Any]:
    """Return the canonical closed effect descriptor."""
    return {
        "op": OPERATION,
        VERSION_FIELD: VERSION,
        SPEC_FIELD: ExileSelfAndNonflyingAttackerSpec().to_dict(),
    }


def _normalize_target_schema(schema: Any) -> dict[str, Any] | None:
    if not isinstance(schema, Mapping):
        return None
    raw = thaw_value(schema)
    if not isinstance(raw, Mapping) or set(raw) != _TARGET_SCHEMA_KEYS:
        return None
    types_any = raw.get("types_any")
    keywords_none = raw.get("keywords_none")
    if not isinstance(types_any, (list, tuple)) or not isinstance(
        keywords_none, (list, tuple)
    ):
        return None
    count = raw.get("count")
    if type(count) is not int or count != 1:
        return None
    return {
        "zone": raw.get("zone"),
        "types_any": tuple(types_any),
        "keywords_none": tuple(keywords_none),
        "combat_state": raw.get("combat_state"),
        "count": count,
    }


def _matches_exact_target_schema(schema: Any) -> bool:
    return _normalize_target_schema(schema) == nonflying_attacker_target_schema()


def _matches_exact_effect(effect: Any) -> bool:
    if not isinstance(effect, Mapping):
        return False
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(VERSION_FIELD)) is not int
        or raw.get(VERSION_FIELD) != VERSION
    ):
        return False
    try:
        ExileSelfAndNonflyingAttackerSpec.from_dict(raw.get(SPEC_FIELD))
    except ValueError:
        return False
    return True


def _card_types(host: Any, card: Any) -> frozenset[str]:
    resolver = getattr(host, "current_types", None)
    if callable(resolver):
        raw = resolver(card)
    elif callable(getattr(host, "_effective_type_parts", None)):
        raw = host._effective_type_parts(card)[0]
    else:
        raw = getattr(card, "types", ())
    if isinstance(raw, (list, tuple, set, frozenset)):
        return frozenset(str(value).casefold() for value in raw)
    return frozenset()


def _card_keywords(host: Any, card: Any) -> frozenset[str]:
    resolver = getattr(host, "current_keywords", None)
    if callable(resolver):
        raw = resolver(card)
    elif callable(getattr(host, "_combat_keywords", None)):
        raw = host._combat_keywords(card)
    elif callable(getattr(host, "_effective_card_data", None)):
        raw = host._effective_card_data(card).get("keywords", ())
    else:
        raw = getattr(card, "keywords", ())
    if isinstance(raw, (list, tuple, set, frozenset)):
        return frozenset(str(value).casefold() for value in raw)
    return frozenset()


def matches_nonflying_attacker_target(
    host: Any,
    card: Any,
    *,
    actor: str,
) -> bool:
    """True iff ``card`` is a legal creature without flying currently attacking ``actor`` directly."""
    if (
        card is None
        or getattr(card, "zone", None) != "battlefield"
        or bool(getattr(card, "phased_out", False))
    ):
        return False
    if "creature" not in _card_types(host, card):
        return False
    keywords = _card_keywords(host, card)
    if "flying" in keywords:
        return False
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and getattr(card, "controller", None) != actor:
        return False
    combat = getattr(getattr(host, "state", None), "combat", None)
    if combat is None or not current_attacker(combat, card):
        return False
    if getattr(card, "attacking", None) != actor:
        return False
    attack_context_map = getattr(combat, "attack_target_context", None)
    if isinstance(attack_context_map, Mapping):
        context = attack_context_map.get(card.object_id)
        if context is not None:
            if context.get("kind") != "player":
                return False
            if CombatCounts.live(combat).direct_count(actor) <= 0:
                return False
    return True


def exile_self_and_nonflying_attacker_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return capability dependencies iff effects and target schema match this closed owner."""
    del mechanic_ids, cost_schema
    if (
        not _matches_exact_target_schema(target_schema)
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not _matches_exact_effect(effects[0])
    ):
        return ()
    return DEPENDENCIES


def exile_self_and_nonflying_attacker_program_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return capability dependencies for this activated exile ability."""
    if program is None:
        return ()
    provenance = getattr(program, "provenance", None) or {}
    template_id = provenance.get("template_id")
    effects = getattr(program, "effects", ())
    matches_effect = len(effects) == 1 and _matches_exact_effect(effects[0])
    has_marker = any(
        isinstance(effect, Mapping)
        and (effect.get("op") == OPERATION or VERSION_FIELD in effect)
        for effect in effects
    )
    if template_id != TEMPLATE and not matches_effect and not has_marker:
        return ()

    handlers = tuple(getattr(program, "handlers", ()) or ())
    valid = (
        getattr(program, "active_zone", None) == ACTIVE_ZONE
        and _matches_exact_target_schema(getattr(program, "target_schema", None))
        and all(isinstance(h, Mapping) and h.get("handler_id") == "activation.catalog.pinned.v1" for h in handlers)
        and getattr(program, "destination", None) is None
        and matches_effect
    )
    if not valid:
        raise ValueError(
            "Exile-self-and-nonflying-attacker requires a battlefield activated "
            "ability with the exact nonflying-attacker target schema and closed effect"
        )
    return DEPENDENCIES


def is_exile_self_and_nonflying_attacker_program(program: Any) -> bool:
    """True iff ``program`` matches this closed activated exile ability."""
    if program is None:
        return False
    provenance = getattr(program, "provenance", None) or {}
    effects = getattr(program, "effects", ())
    if provenance.get("template_id") != TEMPLATE and not (
        len(effects) == 1 and _matches_exact_effect(effects[0])
    ):
        return False
    try:
        return bool(exile_self_and_nonflying_attacker_program_dependencies(program))
    except ValueError:
        return False


def is_closed_exile_self_and_nonflying_attacker_program(program: Any) -> bool:
    """True iff ``program`` carries every required capability dependency."""
    return is_closed_typed_program(
        exile_self_and_nonflying_attacker_program_dependencies,
        program,
    )


def _find_card_by_ref(host: Any, ref: str) -> Any | None:
    cards = getattr(getattr(host, "state", None), "cards", None)
    if not isinstance(cards, Mapping):
        return None
    for card in cards.values():
        if getattr(card, "ref", None) == ref:
            return card
    return None


def _resolve_source_incarnation(
    host: Any,
    *,
    source_object_id: str | None,
    source_ref: str | None,
    source_zcc: int | None,
) -> Any | None:
    cards = getattr(getattr(host, "state", None), "cards", None)
    if not isinstance(cards, Mapping):
        return None
    card = None
    if source_object_id is not None:
        card = cards.get(source_object_id)
    elif source_ref is not None:
        card = _find_card_by_ref(host, source_ref)
    if (
        card is None
        or getattr(card, "zone", None) != "battlefield"
        or bool(getattr(card, "phased_out", False))
    ):
        return None
    if source_zcc is not None and getattr(card, "zone_change_counter", None) != source_zcc:
        return None
    return card


def resolve_exile_self_and_nonflying_attacker(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    target_ref: str,
    source_object_id: str | None = None,
    source_ref: str | None = None,
    source_zcc: int | None = None,
    reason: str = OPERATION,
    replacement_selections: Sequence[Any] = (),
) -> ExileSelfAndNonflyingAttackerResult:
    """Resolve one self-and-nonflying-attacker exile ability.

    Per CR 608.2b, the target is revalidated first; if it is no longer a legal
    creature without flying attacking ``actor``, the ability fizzles and the
    source is not exiled. Per CR 400.7, 608.2c, and 609.3, if the target is
    legal and the original source incarnation has already left the battlefield
    or changed incarnations, the source is skipped and the target is still exiled.
    """
    from ..zone_transitions import ZoneTransitionOwner

    active_seats = tuple(host.active_seats)
    if type(actor) is not str or actor not in active_seats:
        raise GameRuleError(
            "Exile-self-and-nonflying-attacker requires an active controller"
        )
    if not _matches_exact_effect(effect):
        raise GameRuleError(
            "Exile-self-and-nonflying-attacker effect instruction is malformed"
        )
    if type(target_ref) is not str or not target_ref.strip():
        raise GameRuleError(
            "Exile-self-and-nonflying-attacker requires a valid target reference"
        )
    if source_object_id is None and source_ref is None:
        raise GameRuleError(
            "Exile-self-and-nonflying-attacker requires a source identity"
        )

    target_card = _find_card_by_ref(host, target_ref)
    if not matches_nonflying_attacker_target(host, target_card, actor=actor):
        return ExileSelfAndNonflyingAttackerResult(
            controller=actor,
            source_exiled_ref=None,
            target_exiled_ref=None,
            source_skipped=False,
            fizzled=True,
            destinations=(),
        )

    source_card = _resolve_source_incarnation(
        host,
        source_object_id=source_object_id,
        source_ref=source_ref,
        source_zcc=source_zcc,
    )

    zone_owner = ZoneTransitionOwner(host)
    replacements = tuple(replacement_selections)
    destinations: list[tuple[str, str]] = []
    source_exiled_ref: str | None = None
    source_skipped = source_card is None

    if source_card is not None:
        moved_source = zone_owner.move_card(
            source_card.object_id,
            "exile",
            reason=reason,
            log=True,
            semantic_events=True,
            exiling_controller=actor,
            replacement_selections=replacements,
        )
        destinations.append((source_card.ref, moved_source.zone))
        if moved_source.zone == "exile":
            source_exiled_ref = moved_source.ref

    if source_card is not None and source_card.object_id == target_card.object_id:
        target_exiled_ref = source_exiled_ref
    else:
        moved_target = zone_owner.move_card(
            target_card.object_id,
            "exile",
            reason=reason,
            log=True,
            semantic_events=True,
            exiling_controller=actor,
            replacement_selections=replacements,
        )
        destinations.append((target_card.ref, moved_target.zone))
        target_exiled_ref = moved_target.ref if moved_target.zone == "exile" else None

    return ExileSelfAndNonflyingAttackerResult(
        controller=actor,
        source_exiled_ref=source_exiled_ref,
        target_exiled_ref=target_exiled_ref,
        source_skipped=source_skipped,
        fizzled=False,
        destinations=tuple(destinations),
    )


def exile_self_and_nonflying_attacker_capability_payload(
    program: Any,
) -> FrozenMap | None:
    """Return canonical immutable metadata when ``program`` matches this owner."""
    if not is_exile_self_and_nonflying_attacker_program(program):
        return None
    return FrozenMap(
        {
            "template": TEMPLATE,
            "operation": OPERATION,
            "dependencies": DEPENDENCIES,
            "mechanics": CORE_MECHANICS,
        }
    )


__all__ = [
    "ACTIVE_ZONE",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "ExileSelfAndNonflyingAttackerResult",
    "ExileSelfAndNonflyingAttackerSpec",
    "MECHANIC",
    "OPERATION",
    "SPEC_FIELD",
    "TEMPLATE",
    "VERSION",
    "VERSION_FIELD",
    "exile_self_and_nonflying_attacker_capability_payload",
    "exile_self_and_nonflying_attacker_effect",
    "exile_self_and_nonflying_attacker_node_capabilities",
    "exile_self_and_nonflying_attacker_program_dependencies",
    "is_closed_exile_self_and_nonflying_attacker_program",
    "is_exile_self_and_nonflying_attacker_program",
    "matches_nonflying_attacker_target",
    "nonflying_attacker_target_schema",
    "resolve_exile_self_and_nonflying_attacker",
]
