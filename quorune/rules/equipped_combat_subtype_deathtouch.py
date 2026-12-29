"""Neutral runtime and capability owners for equipped-creature subtype deathtouch
and combat-damage dynamic creature token triggers.

CR 111.1, 111.3, 120.1, 205.3m, 400.7, 508.1, 509.1, 603.2, 608.2h, 611.2c,
613.1f, 614.1, 702.2:

1. ``Whenever equipped creature attacks or blocks, it and <Subtypes> you control
   gain deathtouch until end of turn.``
   - Multi-event subscription over ``creature.attacks`` and ``creature.blocks``
     scoped to ``source_attachment_target_ref == $context.card``.
   - On resolution, locks the recipient set per CR 611.2c: the original equipped
     creature (iff still on the battlefield with matching incarnation identity,
     CR 400.7) plus every permanent currently on the battlefield controlled by
     the trigger's controller that has the canonical creature subtype. Recipients
     are deduplicated so an equipped creature that also has the subtype receives
     one Layer 6 ``add_ability("Deathtouch")`` continuous effect lasting until
     end of turn. Permanents entering later in the turn are unaffected.
   - If the equipped creature leaves the battlefield before resolution, it is
     skipped while controlled permanents of the subtype still gain deathtouch.

2. ``Whenever equipped creature deals combat damage to a player, create that
   many <P>/<T> <color> <Subtype> creature tokens.``
   - Triggered on ``damage.dealt`` with ``equipped_creature_combat_damage_a_player``
     filtering for ``source_attachment_target_ref == $context.source``,
     ``target_kind == "player"``, ``combat`` truthy, and ``creature`` in
     ``source_types``.
   - Emits a canonical ``create_token`` instruction with
     ``quantity = ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT)`` and
     ``fixed_creature_token_characteristics``, preserving token replacement
     effects when committed through ``host.create_token``.

Zero new capability IDs required: both shapes reuse trusted capabilities.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_effects import ContinuousOperation, Layer
from ..continuous_effect_state import (
    ContinuousEffectDuration,
    ContinuousEffectStateError,
    ResolutionContinuousComponent,
    create_resolution_continuous_effect_components,
    resolution_effect_source,
)
from ..creature_subtypes import canonical_creature_subtype
from ..errors import GameRuleError
from ..fixed_token_production import (
    FIXED_TOKEN_PRODUCTION_MECHANIC_ID,
    TOKEN_LITERAL_NAME_VERSION_FIELD,
    fixed_creature_token_characteristics,
    fixed_ordinary_token_name,
)
from ..keyword_capability_model import FIXED_KEYWORD_CAPABILITIES
from ..replacement.immutable import FrozenMap, thaw_value
from ..scalar_effect_amount_model import (
    SCALAR_AMOUNT_CAPABILITY,
    SCALAR_AMOUNT_MECHANIC,
    ScalarAmountOrigin,
    ScalarEffectAmountSpec,
)
from .effect_shape_walkers import contains_nested_key
from .event_subscriptions import (
    FixedEventSubscription,
    fixed_event_subscription_condition,
)
from .rdup_5_common import is_closed_native_program


ACTIVE_ZONE = "battlefield"

# ---------------------------------------------------------------------------
# Owner 1: Equipped creature attacks or blocks -> it & <Subtypes> gain deathtouch
# ---------------------------------------------------------------------------

ATTACK_BLOCK_EVENT = "creature.attacks"
ATTACK_BLOCK_VARIANT = "equipped_creature_attacks_or_blocks"
ATTACK_BLOCK_TEMPLATE = "equipped-attacks-or-blocks-subtype-deathtouch-v1"
ATTACK_BLOCK_OPERATION = "grant_equipped_and_controlled_subtype_keyword_eot"
ATTACK_BLOCK_FIELD = "equipped_combat_subtype_deathtouch_version"
ATTACK_BLOCK_VERSION = 1
ATTACK_BLOCK_MECHANIC = "equipped-combat-subtype-deathtouch"
GRANTED_KEYWORD = "Deathtouch"

ATTACK_BLOCK_CORE_MECHANICS: tuple[str, ...] = (
    "cr-603-handling-triggered-abilities",
    "cr-611-continuous-effects",
    ATTACK_BLOCK_MECHANIC,
)

ATTACK_BLOCK_DEPENDENCIES: tuple[str, ...] = (
    "attachment.reference.current_or_lki",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "resolution.event_object.fixed_result",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "trigger.subscription.fixed_multi_event",
    *FIXED_KEYWORD_CAPABILITIES[GRANTED_KEYWORD],
)

_ALLOWED_ATTACK_BLOCK_KEYS = frozenset(
    {"op", "card", "controller", "subtype", "keyword", "duration", ATTACK_BLOCK_FIELD}
)
_DISALLOWED_COVERAGE = frozenset({"one_or_more_event_batch", "intervening_condition"})


# ---------------------------------------------------------------------------
# Owner 2: Equipped creature deals combat damage to player -> create that many tokens
# ---------------------------------------------------------------------------

COMBAT_DAMAGE_EVENT = "damage.dealt"
COMBAT_DAMAGE_VARIANT = "equipped_creature_combat_damage_a_player"
COMBAT_DAMAGE_TOKEN_TEMPLATE = "equipped-combat-damage-creature-tokens-v1"
COMBAT_DAMAGE_TOKEN_MECHANIC = "equipped-combat-damage-creature-tokens"

COMBAT_DAMAGE_TOKEN_CORE_MECHANICS: tuple[str, ...] = (
    "cr-111-tokens",
    FIXED_TOKEN_PRODUCTION_MECHANIC_ID,
    SCALAR_AMOUNT_MECHANIC,
    COMBAT_DAMAGE_TOKEN_MECHANIC,
)

COMBAT_DAMAGE_TOKEN_DEPENDENCIES: tuple[str, ...] = (
    "attachment.reference.current_or_lki",
    SCALAR_AMOUNT_CAPABILITY,
    "token.creation.fixed_definition",
    "token.creation.quantity_replacement",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
)

_ALLOWED_TOKEN_EFFECT_KEYS = frozenset(
    {"op", "controller", "name", "quantity", "characteristics"}
)
_OPTIONAL_TOKEN_EFFECT_KEYS = _ALLOWED_TOKEN_EFFECT_KEYS | frozenset({"tapped"})
_ALLOWED_COLOR_CODES = frozenset({"W", "U", "B", "R", "G"})
_COLOR_ORDER = ("W", "U", "B", "R", "G")
_ALLOWED_CARD_TYPES = frozenset({"Artifact", "Creature", "Enchantment", "Land"})


@dataclass(frozen=True, slots=True)
class SubtypeDeathtouchGrantResult:
    """Outcome of committing one equipped-and-subtype EOT deathtouch grant."""

    controller: str
    subtype: str
    keyword: str
    equipped_included: bool
    recipient_refs: tuple[str, ...]


# ---------------------------------------------------------------------------
# Shared condition builders
# ---------------------------------------------------------------------------


def equipped_attack_block_condition() -> dict[str, Any]:
    """Return the closed multi-event condition for equipped creature attacks or blocks."""
    attached = {
        "field": "source_attachment_target_ref",
        "op": "eq",
        "value": "$context.card",
    }
    return fixed_event_subscription_condition(
        (
            FixedEventSubscription("creature.attacks", attached),
            FixedEventSubscription("creature.blocks", attached),
        )
    )


def equipped_player_combat_damage_condition() -> dict[str, Any]:
    """Return the closed condition for equipped creature combat damage to a player."""
    return {
        "all": [
            {
                "field": "source_attachment_target_ref",
                "op": "eq",
                "value": "$context.source",
            },
            {"field": "target_kind", "op": "eq", "value": "player"},
            {"field": "combat", "op": "truthy", "value": True},
            {"field": "source_types", "op": "contains_any", "value": ["creature"]},
        ]
    }


# ---------------------------------------------------------------------------
# Owner 1 builders, validators, and resolution helper
# ---------------------------------------------------------------------------


def equipped_subtype_deathtouch_effect(subtype: str) -> dict[str, Any]:
    """Build the closed EOT grant instruction for the equipped creature and a subtype."""
    canonical = canonical_creature_subtype(subtype)
    if canonical is None:
        raise ValueError(f"Unsupported creature subtype: {subtype!r}")
    return {
        "op": ATTACK_BLOCK_OPERATION,
        "card": "$event.permanent_object",
        "controller": "$controller",
        "subtype": canonical,
        "keyword": GRANTED_KEYWORD,
        "duration": "until_end_of_turn",
        ATTACK_BLOCK_FIELD: ATTACK_BLOCK_VERSION,
    }


def _matches_attack_block_effect(effect: Any) -> str | None:
    if not isinstance(effect, Mapping):
        return None
    raw = thaw_value(effect)
    if not isinstance(raw, Mapping) or set(raw) != _ALLOWED_ATTACK_BLOCK_KEYS:
        return None
    version = raw.get(ATTACK_BLOCK_FIELD)
    if type(version) is not int or version != ATTACK_BLOCK_VERSION:
        return None
    subtype = raw.get("subtype")
    if type(subtype) is not str:
        return None
    canonical = canonical_creature_subtype(subtype)
    if canonical is None or subtype != canonical:
        return None
    try:
        expected = equipped_subtype_deathtouch_effect(canonical)
    except ValueError:
        return None
    return canonical if dict(raw) == expected else None


def equipped_subtype_deathtouch_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return reused capability dependencies iff node shape and mechanics match."""
    if (
        target_schema is not None
        or cost_schema is not None
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
    ):
        return ()
    if _matches_attack_block_effect(effects[0]) is None:
        return ()
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if not set(ATTACK_BLOCK_CORE_MECHANICS).issubset(mechanics):
        return ()
    return ATTACK_BLOCK_DEPENDENCIES


def equipped_subtype_deathtouch_program_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return capability dependencies for an attacks-or-blocks grant trigger."""
    if program is None:
        return ()
    effects = getattr(program, "effects", ())
    secondary = (
        getattr(program, "target_schema", None),
        getattr(program, "handlers", ()),
        getattr(program, "cost_schema", None),
        getattr(program, "event_condition", None),
    )
    provenance = getattr(program, "provenance", None) or {}
    claims_owner = (
        provenance.get("template_id") == ATTACK_BLOCK_TEMPLATE
        or contains_nested_key((effects, *secondary), ATTACK_BLOCK_FIELD)
    )
    if not claims_owner:
        return ()

    coverage = set(getattr(program, "coverage", ()) or ())
    valid = (
        getattr(program, "event", None) == ATTACK_BLOCK_EVENT
        and getattr(program, "active_zone", None) == ACTIVE_ZONE
        and FrozenMap(thaw_value(getattr(program, "event_condition", None)) or {})
        == FrozenMap(equipped_attack_block_condition())
        and getattr(program, "target_schema", None) is None
        and getattr(program, "cost_schema", None) is None
        and not getattr(program, "handlers", ())
        and getattr(program, "trigger_limit", None) is None
        and getattr(program, "destination", None) is None
        and not contains_nested_key(secondary, ATTACK_BLOCK_FIELD)
        and CURRENT_ABILITY_FRAGMENT_COVERAGE in coverage
        and not _DISALLOWED_COVERAGE.intersection(coverage)
        and isinstance(effects, (list, tuple))
        and len(effects) == 1
        and _matches_attack_block_effect(effects[0]) is not None
    )
    if not valid:
        raise ValueError(
            "Equipped attacks-or-blocks subtype deathtouch trigger requires its exact "
            "untargeted multi-event battlefield program"
        )
    return ATTACK_BLOCK_DEPENDENCIES


def is_equipped_subtype_deathtouch_program(program: Any) -> bool:
    """True iff ``program`` is a valid equipped attacks-or-blocks subtype deathtouch trigger."""
    try:
        return bool(equipped_subtype_deathtouch_program_dependencies(program))
    except ValueError:
        return False


def is_closed_equipped_subtype_deathtouch_program(program: Any) -> bool:
    """True iff ``program`` carries every required capability dependency."""
    return is_closed_native_program(
        equipped_subtype_deathtouch_program_dependencies,
        program,
    )


def _card_has_subtype(host: Any, card: Any, subtype: str) -> bool:
    """True iff ``card`` currently has canonical creature subtype ``subtype``."""
    data = host._effective_card_data(card)
    if not isinstance(data, Mapping):
        return False
    _, subtypes, _ = host._type_parts(str(data.get("type_line") or ""))
    target = subtype.casefold()
    return any(
        (canonical_creature_subtype(str(entry)) or str(entry).casefold()) == target
        for entry in subtypes
    )


def resolve_equipped_subtype_deathtouch(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    equipped_ref: str | None = None,
    reason: str = "equipped_subtype_deathtouch",
    fallback_card: Any = None,
) -> SubtypeDeathtouchGrantResult:
    """Commit one CR 611.2c locked Layer 6 Deathtouch grant until end of turn.

    Recipients are locked at resolution time:
    - The original equipped creature (resolved by ``equipped_ref`` or
      ``effect["card"]``) if it is still on the battlefield. If it left the
      battlefield or changed zones before resolution, it is skipped while
      controlled subtype permanents still gain deathtouch.
    - Every battlefield permanent currently controlled by ``actor`` that has
      the canonical subtype ``effect["subtype"]``.
    Recipients are deduplicated by ``object_id``.
    """
    subtype = _matches_attack_block_effect(effect)
    if subtype is None:
        raise GameRuleError("Equipped subtype deathtouch effect shape is invalid")
    if type(actor) is not str or not actor:
        raise GameRuleError("Equipped subtype deathtouch requires a nonempty controller seat")

    recipients: list[Any] = []
    seen_object_ids: set[str] = set()
    equipped_included = False

    candidate_ref = equipped_ref if equipped_ref is not None else effect.get("card")
    if isinstance(candidate_ref, str) and candidate_ref and not candidate_ref.startswith("$"):
        try:
            equipped_card = host._resolve_object(actor, candidate_ref, zones={"battlefield"})
        except GameRuleError:
            equipped_card = None
        if equipped_card is not None:
            recipients.append(equipped_card)
            seen_object_ids.add(str(equipped_card.object_id))
            equipped_included = True

    player = host.state.players.get(actor)
    battlefield = getattr(player, "battlefield", ()) if player is not None else ()
    for permanent in battlefield:
        object_id = str(permanent.object_id)
        if object_id in seen_object_ids:
            continue
        if _card_has_subtype(host, permanent, subtype):
            recipients.append(permanent)
            seen_object_ids.add(object_id)

    if recipients:
        source = resolution_effect_source(
            host,
            effect,
            fallback_card=fallback_card if fallback_card is not None else recipients[0],
        )
        component = ResolutionContinuousComponent(
            Layer.ABILITY,
            "6",
            (ContinuousOperation("add_ability", GRANTED_KEYWORD),),
        )
        try:
            create_resolution_continuous_effect_components(
                host,
                source=source,
                targets=tuple(recipients),
                components=(component,),
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            )
        except ContinuousEffectStateError as exc:
            raise GameRuleError(str(exc)) from exc
        host._log(
            actor,
            "permanent.characteristics",
            f"{len(recipients)} permanent(s) gained {GRANTED_KEYWORD} until end of turn.",
            {
                "objects": [card.ref for card in recipients],
                "keyword": GRANTED_KEYWORD,
                "subtype": subtype,
                "reason": reason,
            },
            importance=1,
            changed_objects=[card.object_id for card in recipients],
        )

    return SubtypeDeathtouchGrantResult(
        controller=actor,
        subtype=subtype,
        keyword=GRANTED_KEYWORD,
        equipped_included=equipped_included,
        recipient_refs=tuple(card.ref for card in recipients),
    )


# ---------------------------------------------------------------------------
# Owner 2 builders, validators, and resolution helper
# ---------------------------------------------------------------------------


def _canonical_colors(colors: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    for code in colors:
        if type(code) is not str or code not in _ALLOWED_COLOR_CODES:
            raise ValueError(f"Unsupported token color code: {code!r}")
        seen.add(code)
    return [code for code in _COLOR_ORDER if code in seen]


def _canonical_card_types(card_types: Iterable[str]) -> tuple[str, ...]:
    values = tuple(card_types)
    if not values or "Creature" not in values:
        raise ValueError("Creature token card types must include 'Creature'")
    for item in values:
        if type(item) is not str or item not in _ALLOWED_CARD_TYPES:
            raise ValueError(f"Unsupported token card type: {item!r}")
    return values


def _event_amount_quantity() -> dict[str, Any]:
    return ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT).to_dict()


def equipped_combat_damage_token_effect(
    *,
    power: str,
    toughness: str,
    colors: Iterable[str],
    subtypes: str,
    tapped: bool = False,
    card_types: Iterable[str] = ("Creature",),
) -> dict[str, Any]:
    """Build the canonical ``create_token`` effect for 'create that many' creature tokens."""
    if type(power) is not str or not power.isdigit():
        raise ValueError(f"Token power must be a nonnegative digit string: {power!r}")
    if type(toughness) is not str or not toughness.isdigit():
        raise ValueError(f"Token toughness must be a nonnegative digit string: {toughness!r}")
    if type(tapped) is not bool:
        raise ValueError("Token tapped flag must be a bool")
    if type(subtypes) is not str or not subtypes.strip():
        raise ValueError("Token subtypes must be a nonempty string")
    normalized_subtypes = []
    for part in subtypes.split():
        canonical = canonical_creature_subtype(part)
        if canonical is None:
            raise ValueError(f"Unsupported token creature subtype: {part!r}")
        normalized_subtypes.append(canonical.title())
    subtype_label = " ".join(normalized_subtypes)
    types_tuple = _canonical_card_types(card_types)
    color_list = _canonical_colors(colors)
    effect: dict[str, Any] = {
        "op": "create_token",
        "controller": "$controller",
        "name": fixed_ordinary_token_name(subtype_label),
        "quantity": _event_amount_quantity(),
        "characteristics": fixed_creature_token_characteristics(
            types_tuple,
            subtype_label,
            color_list,
            power,
            toughness,
        ),
    }
    if tapped:
        effect["tapped"] = True
    return effect


def _matches_combat_damage_token_effect(effect: Any) -> bool:
    if not isinstance(effect, Mapping):
        return False
    raw = thaw_value(effect)
    if not isinstance(raw, Mapping):
        return False
    keys = set(raw)
    if keys not in (_ALLOWED_TOKEN_EFFECT_KEYS, _OPTIONAL_TOKEN_EFFECT_KEYS):
        return False
    if raw.get("op") != "create_token" or raw.get("controller") != "$controller":
        return False
    if "tapped" in raw and raw["tapped"] is not True:
        return False
    quantity = raw.get("quantity")
    if not isinstance(quantity, Mapping):
        return False
    try:
        if ScalarEffectAmountSpec.from_dict(quantity) != ScalarEffectAmountSpec(
            ScalarAmountOrigin.EVENT_AMOUNT
        ):
            return False
    except (TypeError, ValueError):
        return False
    chars = raw.get("characteristics")
    if not isinstance(chars, Mapping):
        return False
    if (
        type(chars.get(TOKEN_LITERAL_NAME_VERSION_FIELD)) is not int
        or chars.get(TOKEN_LITERAL_NAME_VERSION_FIELD) != 1
    ):
        return False
    type_line = chars.get("type_line")
    if type(type_line) is not str or not type_line.startswith("Token ") or " — " not in type_line:
        return False
    type_part, subtype_part = type_line[len("Token ") :].split(" — ", 1)
    card_types = tuple(type_part.split())
    colors = chars.get("colors")
    if not isinstance(colors, list):
        return False
    try:
        expected = equipped_combat_damage_token_effect(
            power=chars.get("power"),
            toughness=chars.get("toughness"),
            colors=colors,
            subtypes=subtype_part,
            tapped=bool(raw.get("tapped", False)),
            card_types=card_types,
        )
    except ValueError:
        return False
    return dict(raw) == expected


def equipped_combat_damage_token_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return reused capability dependencies iff token node shape and mechanics match."""
    if (
        target_schema is not None
        or cost_schema is not None
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
    ):
        return ()
    if not _matches_combat_damage_token_effect(effects[0]):
        return ()
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if not set(COMBAT_DAMAGE_TOKEN_CORE_MECHANICS).issubset(mechanics):
        return ()
    return COMBAT_DAMAGE_TOKEN_DEPENDENCIES


def equipped_combat_damage_token_program_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return capability dependencies for combat-damage dynamic token trigger."""
    if program is None:
        return ()
    effects = getattr(program, "effects", ())
    provenance = getattr(program, "provenance", None) or {}
    claims_owner = provenance.get("template_id") == COMBAT_DAMAGE_TOKEN_TEMPLATE or (
        isinstance(effects, (list, tuple))
        and len(effects) == 1
        and _matches_combat_damage_token_effect(effects[0])
        and getattr(program, "event", None) == COMBAT_DAMAGE_EVENT
        and FrozenMap(thaw_value(getattr(program, "event_condition", None)) or {})
        == FrozenMap(equipped_player_combat_damage_condition())
    )
    if not claims_owner:
        return ()

    coverage = set(getattr(program, "coverage", ()) or ())
    valid = (
        getattr(program, "event", None) == COMBAT_DAMAGE_EVENT
        and getattr(program, "active_zone", None) == ACTIVE_ZONE
        and FrozenMap(thaw_value(getattr(program, "event_condition", None)) or {})
        == FrozenMap(equipped_player_combat_damage_condition())
        and getattr(program, "target_schema", None) is None
        and getattr(program, "cost_schema", None) is None
        and not getattr(program, "handlers", ())
        and getattr(program, "trigger_limit", None) is None
        and getattr(program, "destination", None) is None
        and CURRENT_ABILITY_FRAGMENT_COVERAGE in coverage
        and not _DISALLOWED_COVERAGE.intersection(coverage)
        and isinstance(effects, (list, tuple))
        and len(effects) == 1
        and _matches_combat_damage_token_effect(effects[0])
    )
    if not valid:
        raise ValueError(
            "Equipped combat-damage token trigger requires its exact untargeted "
            "combat-damage-to-player battlefield program"
        )
    return COMBAT_DAMAGE_TOKEN_DEPENDENCIES


def is_equipped_combat_damage_token_program(program: Any) -> bool:
    """True iff ``program`` is a valid equipped combat-damage dynamic token trigger."""
    try:
        return bool(equipped_combat_damage_token_program_dependencies(program))
    except ValueError:
        return False


def is_closed_equipped_combat_damage_token_program(program: Any) -> bool:
    """True iff ``program`` carries every required capability dependency."""
    return is_closed_native_program(
        equipped_combat_damage_token_program_dependencies,
        program,
    )


def bind_equipped_combat_damage_token_quantity(
    raw_effect: Mapping[str, Any],
    context: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Bind ``committed_event_amount`` from trigger context into a concrete ``create_token``.

    Returns ``None`` when the committed damage amount is zero (no tokens created).
    Raises ``ValueError`` on malformed effects, missing/non-integer/bool/negative
    damage amounts, or non-combat/non-player event contexts.
    """
    if not _matches_combat_damage_token_effect(raw_effect):
        raise ValueError("Effect is not a valid equipped combat-damage token instruction")
    if not isinstance(context, Mapping):
        raise ValueError("Combat-damage token binding requires a mapping context")
    if context.get("combat") is not True:
        raise ValueError("Combat-damage token trigger requires combat damage")
    if context.get("target_kind") != "player":
        raise ValueError("Combat-damage token trigger requires player recipient")
    amount = context.get("amount")
    if type(amount) is not int or amount < 0:
        raise ValueError(f"Committed combat damage amount must be a nonnegative int: {amount!r}")
    if amount == 0:
        return None
    resolved = dict(thaw_value(raw_effect))
    resolved["quantity"] = amount
    return resolved


__all__ = [
    "ACTIVE_ZONE",
    "ATTACK_BLOCK_CORE_MECHANICS",
    "ATTACK_BLOCK_DEPENDENCIES",
    "ATTACK_BLOCK_EVENT",
    "ATTACK_BLOCK_FIELD",
    "ATTACK_BLOCK_MECHANIC",
    "ATTACK_BLOCK_OPERATION",
    "ATTACK_BLOCK_TEMPLATE",
    "ATTACK_BLOCK_VARIANT",
    "ATTACK_BLOCK_VERSION",
    "COMBAT_DAMAGE_EVENT",
    "COMBAT_DAMAGE_TOKEN_CORE_MECHANICS",
    "COMBAT_DAMAGE_TOKEN_DEPENDENCIES",
    "COMBAT_DAMAGE_TOKEN_MECHANIC",
    "COMBAT_DAMAGE_TOKEN_TEMPLATE",
    "COMBAT_DAMAGE_VARIANT",
    "GRANTED_KEYWORD",
    "SubtypeDeathtouchGrantResult",
    "bind_equipped_combat_damage_token_quantity",
    "equipped_attack_block_condition",
    "equipped_combat_damage_token_effect",
    "equipped_combat_damage_token_node_capabilities",
    "equipped_combat_damage_token_program_dependencies",
    "equipped_player_combat_damage_condition",
    "equipped_subtype_deathtouch_effect",
    "equipped_subtype_deathtouch_node_capabilities",
    "equipped_subtype_deathtouch_program_dependencies",
    "is_closed_equipped_combat_damage_token_program",
    "is_closed_equipped_subtype_deathtouch_program",
    "is_equipped_combat_damage_token_program",
    "is_equipped_subtype_deathtouch_program",
    "resolve_equipped_subtype_deathtouch",
]
