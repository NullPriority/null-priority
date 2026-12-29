"""Neutral owner for source-or-other nontoken subtype death or combat-damage token triggers.

CR 111.1, 111.3, 120.1, 205.3m, 400.7, 510.2, 603.2, 603.3, 603.10a, 700.7:
"Whenever <source> or another nontoken <Subtype> you control dies or deals combat
damage to a player, create <fixed token>."

Subscribes to both ``creature.dies`` and ``damage.dealt`` via one
``FixedEventSubscriptionSet``:
- Self branch (CR 603.10a, 700.7): matches the source incarnation by both ref and
  logical object ID even if it became a token copy or lost the printed subtype.
- Other branch: requires a distinct incarnation controlled by ``$source.controller``,
  explicitly nontoken (``token == False`` on ``creature.dies`` and
  ``source_is_creature_token == False`` on ``damage.dealt``), with type
  ``"creature"`` and the canonical CR 205.3m subtype.
- Combat damage branch: requires ``combat == True`` and ``target_kind == "player"``
  with positive dealt damage (enforced by ``damage.dealt`` trigger dispatch).
- No ``one_or_more_event_batch``: fires once per qualifying creature that dies or
  deals combat damage to a player.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..creature_subtypes import canonical_creature_subtype
from ..fixed_token_production import (
    fixed_creature_token_characteristics,
    fixed_ordinary_token_name,
)
from ..permanent_event_state_model import CREATURE_TOKEN_DAMAGE_FIELD
from ..replacement.immutable import FrozenMap, thaw_value
from .event_subscriptions import (
    FixedEventSubscription,
    FixedEventSubscriptionSet,
    fixed_event_subscription_condition,
)
from .rdup_5_common import is_closed_typed_program
from .token_creation_capability_shapes import token_definition_payload_dependencies


CAPABILITY_ID = "trigger.event.nontoken_subtype_death_or_combat_damage"
TEMPLATE = "nontoken-subtype-death-or-combat-damage-token-trigger-v1"
PRIMARY_EVENT = "creature.dies"
DEATH_EVENT = "creature.dies"
DAMAGE_EVENT = "damage.dealt"
ACTIVE_ZONE = "battlefield"
COVERAGE: tuple[str, ...] = (CURRENT_ABILITY_FRAGMENT_COVERAGE,)

CORE_MECHANICS: tuple[str, ...] = (
    "cr-603-handling-triggered-abilities",
    "trigger-event-normalized-zone-change",
    "cr-120-damage",
    "cr-111-tokens",
    "fixed-token-production",
)

DEPENDENCIES: tuple[str, ...] = (
    CAPABILITY_ID,
    "trigger.subscription.fixed_multi_event",
    "trigger.event.normalized_zone_change",
    "trigger.event.normalized_damage",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "token.creation.fixed_definition",
)

_EXPECTED_TOKEN_DEPENDENCIES = ("token.creation.fixed_definition",)
_DISALLOWED_COVERAGE = frozenset({"one_or_more_event_batch", "intervening_condition"})
_ALLOWED_TOKEN_KEYS = frozenset(
    {"op", "controller", "name", "quantity", "tapped", "characteristics"}
)


def _normalize_subtype(subtype: str) -> str:
    canonical = canonical_creature_subtype(subtype)
    if canonical is None:
        raise ValueError(f"Unsupported creature subtype: {subtype!r}")
    return canonical


def nontoken_subtype_death_condition(subtype: str) -> dict[str, Any]:
    """Return the canonical ``creature.dies`` condition for self or other nontoken subtype."""
    canonical = _normalize_subtype(subtype)
    return {
        "any": [
            {
                "all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {
                        "field": "card_object_identity",
                        "op": "eq",
                        "value": "$source.logical_object_id",
                    },
                ]
            },
            {
                "all": [
                    {"field": "card_object_identity", "op": "truthy", "value": True},
                    {
                        "field": "card_object_identity",
                        "op": "ne",
                        "value": "$source.logical_object_id",
                    },
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {
                        "field": "previous_controller",
                        "op": "eq",
                        "value": "$source.controller",
                    },
                    {"field": "token", "op": "eq", "value": False},
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "subtypes", "op": "contains_any", "value": [canonical]},
                ]
            },
        ]
    }


def nontoken_subtype_combat_damage_condition(subtype: str) -> dict[str, Any]:
    """Return the canonical ``damage.dealt`` condition for self or other nontoken subtype."""
    canonical = _normalize_subtype(subtype)
    return {
        "all": [
            {"field": "target_kind", "op": "eq", "value": "player"},
            {"field": "combat", "op": "truthy", "value": True},
            {
                "any": [
                    {
                        "all": [
                            {"field": "card", "op": "eq", "value": "$source.ref"},
                            {
                                "field": "source_logical_object_id",
                                "op": "eq",
                                "value": "$source.logical_object_id",
                            },
                        ]
                    },
                    {
                        "all": [
                            {
                                "field": "source_logical_object_id",
                                "op": "truthy",
                                "value": True,
                            },
                            {
                                "field": "source_logical_object_id",
                                "op": "ne",
                                "value": "$source.logical_object_id",
                            },
                            {"field": "card", "op": "ne", "value": "$source.ref"},
                            {
                                "field": "source_controller",
                                "op": "eq",
                                "value": "$source.controller",
                            },
                            {
                                "field": CREATURE_TOKEN_DAMAGE_FIELD,
                                "op": "eq",
                                "value": False,
                            },
                            {
                                "field": "source_types",
                                "op": "contains_any",
                                "value": ["creature"],
                            },
                            {
                                "field": "source_subtypes",
                                "op": "contains_any",
                                "value": [canonical],
                            },
                        ]
                    },
                ]
            },
        ]
    }


def nontoken_subtype_death_or_damage_subscriptions(
    subtype: str,
) -> tuple[FixedEventSubscription, FixedEventSubscription]:
    """Return the ordered ``(creature.dies, damage.dealt)`` subscription pair."""
    canonical = _normalize_subtype(subtype)
    return (
        FixedEventSubscription(DEATH_EVENT, nontoken_subtype_death_condition(canonical)),
        FixedEventSubscription(
            DAMAGE_EVENT, nontoken_subtype_combat_damage_condition(canonical)
        ),
    )


def nontoken_subtype_death_or_damage_condition(subtype: str) -> dict[str, Any]:
    """Return the canonical multi-event ``event_subscriptions`` condition dict."""
    return fixed_event_subscription_condition(
        nontoken_subtype_death_or_damage_subscriptions(subtype)
    )


def default_flying_token_effect(
    subtype: str = "spirit",
    *,
    colors: tuple[str, ...] = ("W",),
    power: str = "1",
    toughness: str = "1",
) -> dict[str, Any]:
    """Return a canonical untargeted fixed-definition flying creature token effect."""
    canonical = _normalize_subtype(subtype)
    title = canonical.title()
    characteristics = fixed_creature_token_characteristics(
        ("Creature",),
        title,
        list(colors),
        power,
        toughness,
    )
    characteristics["keywords"] = ["Flying"]
    return {
        "op": "create_token",
        "controller": "$controller",
        "name": fixed_ordinary_token_name(title),
        "quantity": 1,
        "characteristics": characteristics,
    }


def extract_nontoken_subtype_from_condition(condition: Any) -> str | None:
    """Recover the canonical subtype iff ``condition`` matches this exact multi-event shape."""
    if not isinstance(condition, Mapping):
        return None
    try:
        raw = thaw_value(condition)
        subscriptions = FixedEventSubscriptionSet.from_condition(raw)
    except (TypeError, ValueError):
        return None
    if subscriptions is None:
        return None
    rows = subscriptions.subscriptions
    if len(rows) != 2:
        return None
    if tuple(row.event for row in rows) != (DEATH_EVENT, DAMAGE_EVENT):
        return None
    death_cond = rows[0].condition
    if not isinstance(death_cond, Mapping):
        return None
    branches = death_cond.get("any")
    if not isinstance(branches, (list, tuple)) or len(branches) != 2:
        return None
    other_branch = branches[1]
    if not isinstance(other_branch, Mapping):
        return None
    terms = other_branch.get("all")
    if not isinstance(terms, (list, tuple)):
        return None
    subtype: str | None = None
    for term in terms:
        if (
            isinstance(term, Mapping)
            and term.get("field") == "subtypes"
            and term.get("op") == "contains_any"
            and isinstance(term.get("value"), (list, tuple))
            and len(term["value"]) == 1
        ):
            subtype = canonical_creature_subtype(term["value"][0])
            break
    if subtype is None:
        return None
    try:
        expected = FrozenMap(nontoken_subtype_death_or_damage_condition(subtype))
        actual = FrozenMap(raw)
    except (TypeError, ValueError):
        return None
    return subtype if actual == expected else None


def is_fixed_token_result_effect(effect: Any) -> bool:
    """True iff ``effect`` is one untargeted fixed-definition ``create_token`` instruction."""
    if not isinstance(effect, Mapping):
        return False
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or not set(raw).issubset(_ALLOWED_TOKEN_KEYS)
        or raw.get("op") != "create_token"
        or raw.get("controller") != "$controller"
        or type(raw.get("quantity")) is not int
        or raw["quantity"] <= 0
    ):
        return False
    if "tapped" in raw and type(raw["tapped"]) is not bool:
        return False
    if "target" in raw or "copy_spec" in raw:
        return False
    try:
        token_deps = token_definition_payload_dependencies(raw)
    except (TypeError, ValueError, KeyError):
        return False
    return tuple(token_deps) == _EXPECTED_TOKEN_DEPENDENCIES


def _has_tag(container: Any, expected: str) -> bool:
    if not isinstance(container, (list, tuple, set, frozenset)):
        return False
    return any(type(item) is str and item.casefold() == expected for item in container)


def matches_nontoken_subtype_death_or_damage_event(
    event: str,
    context: Mapping[str, Any],
    *,
    subtype: str,
    source_ref: str,
    source_logical_object_id: str,
    source_controller: str,
) -> bool:
    """Pure predicate mirroring both branches of the multi-event subscription."""
    canonical = canonical_creature_subtype(subtype)
    if (
        canonical is None
        or not isinstance(context, Mapping)
        or type(source_ref) is not str
        or not source_ref
        or type(source_logical_object_id) is not str
        or not source_logical_object_id
        or type(source_controller) is not str
        or not source_controller
    ):
        return False

    if event == DEATH_EVENT:
        card = context.get("card")
        identity = context.get("card_object_identity")
        if card == source_ref and identity == source_logical_object_id:
            return True
        return (
            type(identity) is str
            and bool(identity)
            and identity != source_logical_object_id
            and card != source_ref
            and context.get("previous_controller") == source_controller
            and context.get("token") is False
            and _has_tag(context.get("types"), "creature")
            and _has_tag(context.get("subtypes"), canonical)
        )

    if event == DAMAGE_EVENT:
        if context.get("target_kind") != "player" or context.get("combat") is not True:
            return False
        amount = context.get("amount")
        if type(amount) is not int or amount <= 0:
            return False
        card = context.get("card")
        identity = context.get("source_logical_object_id")
        if card == source_ref and identity == source_logical_object_id:
            return True
        return (
            type(identity) is str
            and bool(identity)
            and identity != source_logical_object_id
            and card != source_ref
            and context.get("source_controller") == source_controller
            and context.get(CREATURE_TOKEN_DAMAGE_FIELD) is False
            and _has_tag(context.get("source_types"), "creature")
            and _has_tag(context.get("source_subtypes"), canonical)
        )

    return False


def nontoken_subtype_death_or_damage_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Any = None,
    trigger_limit: Any = None,
    event_condition: Any = None,
) -> tuple[str, ...]:
    """Return required capabilities iff the node shape matches this owner exactly."""
    del mechanic_ids
    if (
        target_schema is not None
        or cost_schema is not None
        or trigger_limit is not None
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not is_fixed_token_result_effect(effects[0])
    ):
        return ()
    if extract_nontoken_subtype_from_condition(event_condition) is None:
        return ()
    return DEPENDENCIES


def nontoken_subtype_death_or_damage_program_dependencies(
    program: Any,
) -> tuple[str, ...]:
    """Validate and return capability dependencies for a matching compiled program."""
    if program is None:
        return ()
    provenance = getattr(program, "provenance", None) or {}
    template_id = provenance.get("template_id")
    declared = getattr(program, "capability_dependencies", ()) or ()
    subtype = extract_nontoken_subtype_from_condition(
        getattr(program, "event_condition", None)
    )
    if (
        template_id != TEMPLATE
        and CAPABILITY_ID not in declared
        and subtype is None
    ):
        return ()

    ability_id = str(getattr(program, "ability_id", "") or "")
    coverage = set(getattr(program, "coverage", ()) or ())
    effects = getattr(program, "effects", ())
    valid = (
        getattr(program, "event", None) == PRIMARY_EVENT
        and getattr(program, "active_zone", None) == ACTIVE_ZONE
        and ability_id.startswith("trigger:")
        and subtype is not None
        and getattr(program, "target_schema", None) is None
        and getattr(program, "cost_schema", None) is None
        and getattr(program, "trigger_limit", None) is None
        and not getattr(program, "handlers", ())
        and getattr(program, "destination", None) is None
        and CURRENT_ABILITY_FRAGMENT_COVERAGE in coverage
        and not _DISALLOWED_COVERAGE.intersection(coverage)
        and isinstance(effects, (list, tuple))
        and len(effects) == 1
        and is_fixed_token_result_effect(effects[0])
    )
    if not valid:
        raise ValueError(
            "Nontoken subtype death-or-combat-damage trigger requires an untargeted "
            "battlefield multi-event creature.dies/damage.dealt subscription with "
            "sealed source_is_creature_token, no batch/intervening coverage, no "
            "trigger limit, and one fixed token creation effect"
        )
    return DEPENDENCIES


def is_nontoken_subtype_death_or_damage_program(program: Any) -> bool:
    """True iff ``program`` matches this closed multi-event trigger contract."""
    if program is None:
        return False
    provenance = getattr(program, "provenance", None) or {}
    declared = getattr(program, "capability_dependencies", ()) or ()
    if (
        provenance.get("template_id") != TEMPLATE
        and CAPABILITY_ID not in declared
        and extract_nontoken_subtype_from_condition(
            getattr(program, "event_condition", None)
        )
        is None
    ):
        return False
    try:
        return bool(nontoken_subtype_death_or_damage_program_dependencies(program))
    except ValueError:
        return False


def is_closed_nontoken_subtype_death_or_damage_program(program: Any) -> bool:
    """True iff ``program`` carries every required trusted capability dependency."""
    return is_closed_typed_program(
        nontoken_subtype_death_or_damage_program_dependencies,
        program,
    )


__all__ = [
    "ACTIVE_ZONE",
    "CAPABILITY_ID",
    "CORE_MECHANICS",
    "COVERAGE",
    "DAMAGE_EVENT",
    "DEATH_EVENT",
    "DEPENDENCIES",
    "PRIMARY_EVENT",
    "TEMPLATE",
    "default_flying_token_effect",
    "extract_nontoken_subtype_from_condition",
    "is_closed_nontoken_subtype_death_or_damage_program",
    "is_fixed_token_result_effect",
    "is_nontoken_subtype_death_or_damage_program",
    "matches_nontoken_subtype_death_or_damage_event",
    "nontoken_subtype_combat_damage_condition",
    "nontoken_subtype_death_condition",
    "nontoken_subtype_death_or_damage_condition",
    "nontoken_subtype_death_or_damage_node_capabilities",
    "nontoken_subtype_death_or_damage_program_dependencies",
    "nontoken_subtype_death_or_damage_subscriptions",
]
