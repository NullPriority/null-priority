"""Neutral runtime and capability owner for active-opponent graveyard entry.

CR 102.2, 110.2, 115.1, 400.7, 603.3d, 603.7, 608.2b, 608.2h, 611.2a, 614.6, 701.15:
"Target opponent whose turn it is puts target [non<supertype>] <permanent-type(s)>
card from your graveyard onto the battlefield under their control. It gains haste.
Goad it. At the beginning of the next end step, exile it."

Reuses canonical engine owners:
- ``host.move_card`` (preserving ``owner``, setting ``controller=opponent`` and
  ``putting_player=opponent``, honoring replacements and CR 400.7 incarnation IDs)
- ``quorune.rules.reanimation_followup.commit_battlefield_entry_followup`` with
  ``BattlefieldEntryFollowup("zone_object", "exile", "next")`` for indefinite
  ``Haste`` (CR 611.2a) and the owner-controlled one-shot delayed next-end-step exile
- ``quorune.effect_runtime.state_and_permissions._apply_goad`` for the canonical
  CR 701.15 goad designation expiring at the actor's next turn
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..continuous_effect_state import ResolutionEffectSource
from ..errors import GameRuleError
from ..external_entry_state_model import PERMANENT_CARD_TYPES
from ..replacement.immutable import thaw_value
from ..semantic_runtime.combat_metadata import active_goading_players
from .reanimation_followup import BattlefieldEntryFollowup, commit_battlefield_entry_followup


FIELD = "active_opponent_graveyard_entry_version"
VERSION = 1
OPERATION = "active_opponent_graveyard_entry"
MECHANIC = "active-opponent-graveyard-entry"
TEMPLATE = "active-opponent-graveyard-entry-v1"

OPPONENT_GROUP_ID = "target_0"
CARD_GROUP_ID = "target_1"
OPPONENT_REF = f"$target_group.{OPPONENT_GROUP_ID}.0"
CARD_REF = f"$target_group.{CARD_GROUP_ID}.0"

# CR 611.2a: "It gains haste." states no duration, so it lasts for the zone object.
# "At the beginning of the next end step, exile it." schedules a one-shot delayed
# exile trigger controlled by the ability's controller against that exact ZCC.
FOLLOWUP = BattlefieldEntryFollowup("zone_object", "exile", "next")

SUPPORTED_PERMANENT_TYPES = PERMANENT_CARD_TYPES
SUPPORTED_EXCLUDED_SUPERTYPES = frozenset({"basic", "legendary", "snow"})

# All 11 capabilities are already trusted in traditional, commander_duel, and
# commander_review. No new capability ID is required (0-cap).
DEPENDENCIES = (
    "activation.tap_untap_cost.haste",
    "combat.attack.haste",
    "combat.goad.fixed_instruction",
    "continuous.resolution.fixed_keyword_zone_object",
    "permanent.exile.effect",
    "target.revalidate_resolution",
    "trigger.delayed.fixed_object_action",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "zone.reanimate.fixed_haste_and_departure",
    "zone.reanimate.fixed_target",
)

_ALLOWED_EFFECT_KEYS = frozenset(
    {
        "op",
        FIELD,
        "controller",
        "opponent",
        "card",
        "tapped",
        "grant_haste",
        "goad",
        "exile_at_next_end_step",
    }
)
_RUNTIME_EFFECT_KEYS = frozenset(
    {"_runtime_source", "_replacement_selections", "_aura_target_ref", "reason"}
)
_ALLOWED_OPPONENT_GROUP_KEYS = frozenset(
    {"id", "zones", "categories", "controller_relation", "player_relation", "count"}
)
_ALLOWED_CARD_GROUP_KEYS = frozenset(
    {"id", "zones", "categories", "owner_relation", "types_any", "supertypes_none", "count"}
)
_REQUIRED_CARD_GROUP_KEYS = _ALLOWED_CARD_GROUP_KEYS - {"supertypes_none"}


@dataclass(frozen=True, slots=True)
class ActiveOpponentGraveyardEntrySpec:
    """Closed specification for active-opponent graveyard entry with haste, goad, and exile."""

    controller: str = "$controller"
    opponent: str = OPPONENT_REF
    card: str = CARD_REF
    tapped: bool = False
    grant_haste: bool = True
    goad: bool = True
    exile_at_next_end_step: bool = True

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("Active-opponent graveyard entry controller must be a nonempty string")
        if type(self.opponent) is not str or self.opponent != OPPONENT_REF:
            raise ValueError(f"Active-opponent graveyard entry opponent must be {OPPONENT_REF!r}")
        if type(self.card) is not str or self.card != CARD_REF:
            raise ValueError(f"Active-opponent graveyard entry card must be {CARD_REF!r}")
        if self.tapped is not False:
            raise ValueError("Active-opponent graveyard entry requires tapped=False")
        if self.grant_haste is not True:
            raise ValueError("Active-opponent graveyard entry requires grant_haste=True")
        if self.goad is not True:
            raise ValueError("Active-opponent graveyard entry requires goad=True")
        if self.exile_at_next_end_step is not True:
            raise ValueError("Active-opponent graveyard entry requires exile_at_next_end_step=True")

    def to_dict(self) -> dict[str, Any]:
        return {
            "op": OPERATION,
            FIELD: VERSION,
            "controller": self.controller,
            "opponent": self.opponent,
            "card": self.card,
            "tapped": self.tapped,
            "grant_haste": self.grant_haste,
            "goad": self.goad,
            "exile_at_next_end_step": self.exile_at_next_end_step,
        }


@dataclass(frozen=True, slots=True)
class ActiveOpponentGraveyardEntryResult:
    """Committed outcome of resolving one active-opponent graveyard entry instruction."""

    opponent: str | None
    target_card_ref: str | None
    object_id: str | None
    previous_logical_object_id: str | None
    new_logical_object_id: str | None
    owner: str | None
    controller: str | None
    destination: str | None
    entered: bool
    haste_granted: bool
    goaded: bool
    goad_prevented: bool
    delayed_exile_scheduled: bool
    fizzled: bool
    fizzle_reason: str | None


def canonical_types_any(types_any: Iterable[str]) -> tuple[str, ...]:
    """Validate and canonically sort a nonempty set of permanent card types."""
    if isinstance(types_any, (str, bytes)) or not isinstance(types_any, Iterable):
        raise ValueError("types_any must be a nonempty iterable of permanent card type names")
    seen: set[str] = set()
    for raw in types_any:
        if type(raw) is not str:
            raise ValueError("Permanent card type entries must be strings")
        value = raw.strip().casefold()
        if value not in SUPPORTED_PERMANENT_TYPES:
            raise ValueError(f"Unsupported permanent card type: {raw!r}")
        if value in seen:
            raise ValueError(f"Duplicate permanent card type: {raw!r}")
        seen.add(value)
    if not seen:
        raise ValueError("types_any must contain at least one permanent card type")
    return tuple(sorted(seen))


def canonical_excluded_supertypes(supertypes_none: Iterable[str]) -> tuple[str, ...]:
    """Validate and canonically sort excluded card supertypes (may be empty)."""
    if isinstance(supertypes_none, (str, bytes)) or not isinstance(supertypes_none, Iterable):
        raise ValueError("supertypes_none must be an iterable of supertype names")
    seen: set[str] = set()
    for raw in supertypes_none:
        if type(raw) is not str:
            raise ValueError("Excluded supertype entries must be strings")
        value = raw.strip().casefold()
        if value not in SUPPORTED_EXCLUDED_SUPERTYPES:
            raise ValueError(f"Unsupported excluded supertype: {raw!r}")
        if value in seen:
            raise ValueError(f"Duplicate excluded supertype: {raw!r}")
        seen.add(value)
    return tuple(sorted(seen))


def active_opponent_graveyard_entry_target_schema(
    *,
    types_any: Iterable[str] = ("creature",),
    supertypes_none: Iterable[str] = ("legendary",),
) -> dict[str, Any]:
    """Return the closed two-group target schema.

    Group ``target_0`` targets the opponent whose turn it is.
    Group ``target_1`` targets a qualifying card in the controller's graveyard.
    """
    canonical_types = canonical_types_any(types_any)
    canonical_excluded = canonical_excluded_supertypes(supertypes_none)
    card_group: dict[str, Any] = {
        "id": CARD_GROUP_ID,
        "zones": ["graveyard"],
        "categories": ["card"],
        "owner_relation": "you",
        "types_any": list(canonical_types),
        "count": 1,
    }
    if canonical_excluded:
        card_group["supertypes_none"] = list(canonical_excluded)
    return {
        "groups": [
            {
                "id": OPPONENT_GROUP_ID,
                "zones": ["player"],
                "categories": ["player"],
                "controller_relation": "active_player",
                "player_relation": "opponent",
                "count": 1,
            },
            card_group,
        ]
    }


def active_opponent_graveyard_entry_effect() -> dict[str, Any]:
    """Return the canonical effect dict for active-opponent graveyard entry."""
    return ActiveOpponentGraveyardEntrySpec().to_dict()


def is_active_opponent_graveyard_entry_effect(effect: Any) -> bool:
    """Return True when ``effect`` belongs to this mechanic owner."""
    return isinstance(effect, Mapping) and (
        effect.get("op") == OPERATION or FIELD in effect
    )


def _validate_target_schema(target_schema: Any) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Validate exact two-group schema and return ``(types_any, supertypes_none)``."""
    if not isinstance(target_schema, Mapping):
        raise ValueError("Target schema must be a mapping")
    raw = thaw_value(target_schema)
    if not isinstance(raw, Mapping) or set(raw) != {"groups"}:
        raise ValueError("Target schema must contain only 'groups'")
    groups = raw["groups"]
    if not isinstance(groups, list) or len(groups) != 2:
        raise ValueError("Target schema must contain exactly two target groups")
    opponent_group, card_group = groups
    if not isinstance(opponent_group, Mapping) or not isinstance(card_group, Mapping):
        raise ValueError("Target groups must be mappings")
    if (
        set(opponent_group) != _ALLOWED_OPPONENT_GROUP_KEYS
        or opponent_group.get("id") != OPPONENT_GROUP_ID
        or opponent_group.get("zones") != ["player"]
        or opponent_group.get("categories") != ["player"]
        or opponent_group.get("controller_relation") != "active_player"
        or opponent_group.get("player_relation") != "opponent"
        or type(opponent_group.get("count")) is not int
        or opponent_group.get("count") != 1
    ):
        raise ValueError("Opponent target group must target one active opponent")
    card_keys = set(card_group)
    if (
        not _REQUIRED_CARD_GROUP_KEYS <= card_keys <= _ALLOWED_CARD_GROUP_KEYS
        or card_group.get("id") != CARD_GROUP_ID
        or card_group.get("zones") != ["graveyard"]
        or card_group.get("categories") != ["card"]
        or card_group.get("owner_relation") != "you"
        or type(card_group.get("count")) is not int
        or card_group.get("count") != 1
    ):
        raise ValueError("Card target group must target one qualifying card in your graveyard")
    raw_types = card_group.get("types_any")
    if not isinstance(raw_types, list):
        raise ValueError("Card target group types_any must be a list")
    types_any = canonical_types_any(raw_types)
    if raw_types != list(types_any):
        raise ValueError("Card target group types_any must be canonically sorted and lowercase")
    if "supertypes_none" in card_group:
        raw_excluded = card_group["supertypes_none"]
        if not isinstance(raw_excluded, list) or not raw_excluded:
            raise ValueError("Card target group supertypes_none must be a nonempty list when present")
        supertypes_none = canonical_excluded_supertypes(raw_excluded)
        if raw_excluded != list(supertypes_none):
            raise ValueError("Card target group supertypes_none must be canonically sorted and lowercase")
    else:
        supertypes_none = ()
    return types_any, supertypes_none


def is_closed_target_schema(target_schema: Any) -> bool:
    """Return True iff ``target_schema`` is a closed schema owned by this module."""
    try:
        _validate_target_schema(target_schema)
    except ValueError:
        return False
    return True


def _validate_effect_payload(effect: Any, *, resolved: bool) -> dict[str, Any]:
    if not isinstance(effect, Mapping):
        raise ValueError("Active-opponent graveyard entry effect must be a mapping")
    raw = thaw_value(effect)
    if not isinstance(raw, Mapping):
        raise ValueError("Active-opponent graveyard entry effect must thaw to a mapping")
    allowed = _ALLOWED_EFFECT_KEYS | (_RUNTIME_EFFECT_KEYS if resolved else frozenset())
    if not _ALLOWED_EFFECT_KEYS <= set(raw) <= allowed:
        raise ValueError("Active-opponent graveyard entry effect has invalid keys")
    if raw["op"] != OPERATION:
        raise ValueError(f"Expected operation {OPERATION!r}")
    if type(raw[FIELD]) is not int or raw[FIELD] != VERSION:
        raise ValueError(f"Expected {FIELD}={VERSION}")
    if raw["tapped"] is not False:
        raise ValueError("Active-opponent graveyard entry requires tapped=False")
    if raw["grant_haste"] is not True:
        raise ValueError("Active-opponent graveyard entry requires grant_haste=True")
    if raw["goad"] is not True:
        raise ValueError("Active-opponent graveyard entry requires goad=True")
    if raw["exile_at_next_end_step"] is not True:
        raise ValueError("Active-opponent graveyard entry requires exile_at_next_end_step=True")
    if resolved:
        controller = raw["controller"]
        if type(controller) is not str or not controller or controller.startswith("$"):
            raise ValueError("Resolved controller must be a concrete seat identifier")
        opponent = raw["opponent"]
        if opponent is not None and (type(opponent) is not str or not opponent or opponent.startswith("$")):
            raise ValueError("Resolved opponent must be a concrete seat identifier or None")
        card_ref = raw["card"]
        if card_ref is not None and (type(card_ref) is not str or not card_ref or card_ref.startswith("$")):
            raise ValueError("Resolved card reference must be a concrete object ref or None")
        selections = raw.get("_replacement_selections", ())
        if not isinstance(selections, (list, tuple)):
            raise ValueError("Replacement selections must be a sequence")
        aura_target = raw.get("_aura_target_ref")
        if aura_target is not None and (type(aura_target) is not str or not aura_target):
            raise ValueError("Aura target reference must be a nonempty string or None")
    else:
        ActiveOpponentGraveyardEntrySpec(
            controller=raw["controller"],
            opponent=raw["opponent"],
            card=raw["card"],
            tapped=raw["tapped"],
            grant_haste=raw["grant_haste"],
            goad=raw["goad"],
            exile_at_next_end_step=raw["exile_at_next_end_step"],
        )
    return dict(raw)


def _matches_exact_effect(effect: Any) -> bool:
    try:
        raw = _validate_effect_payload(effect, resolved=False)
    except ValueError:
        return False
    return raw["controller"] == "$controller"


def active_opponent_graveyard_entry_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return trusted capability dependencies iff effects and target schema match exactly."""
    if (
        not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not _matches_exact_effect(effects[0])
        or not is_closed_target_schema(target_schema)
    ):
        return ()
    return DEPENDENCIES


def active_opponent_graveyard_entry_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return runtime capabilities for a matching battlefield activated program."""
    effects = getattr(program, "effects", ()) or ()
    marked = any(is_active_opponent_graveyard_entry_effect(eff) for eff in effects)
    if not marked:
        return ()
    schema = getattr(program, "target_schema", None)
    required = active_opponent_graveyard_entry_node_capabilities(effects, schema)
    if (
        not required
        or (getattr(program, "event", None), getattr(program, "active_zone", None))
        != ("activate", "battlefield")
        or getattr(program, "event_condition", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or not isinstance(getattr(program, "cost_schema", None), Mapping)
    ):
        raise ValueError(
            "Active-opponent graveyard entry requires its exact battlefield activated ability program"
        )
    return required


def is_closed_active_opponent_entry(program: Any) -> bool:
    """Require an authenticated tap activation with the same targets and complete effect."""
    from ..compiler.activated_costs import activated_ability_cost, plain_tap_activation_price_is_closed
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
    from ..semantic_runtime.context import SemanticNodeError
    from ..util import stable_json

    try:
        required = active_opponent_graveyard_entry_runtime_dependencies(program)
        if (
            not required or not set(required).issubset(program.capability_dependencies)
            or program.destination is not None or len(program.handlers) != 1
            or not plain_tap_activation_price_is_closed(program.cost_schema)
        ):
            return False
        ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
        return (
            program.ability_id == f"ability:{ability.ability_id}"
            and ability.builtin_semantic_key == program.key
            and ability.zones == ("battlefield",)
            and not ability.mana_ability and not ability.sorcery_speed
            and not ability.activation_conditions and ability.activation_limit is None
            and plain_tap_activation_price_is_closed(activated_ability_cost(ability))
            and stable_json(thaw_value(ability.target_schema)) == stable_json(thaw_value(program.target_schema))
        )
    except (KeyError, TypeError, ValueError, SemanticNodeError):
        return False


def _card_characteristics(host: Any, card: Any) -> tuple[set[str], set[str]]:
    data = host._effective_card_data(card)
    if not isinstance(data, Mapping):
        raise ValueError("Effective card characteristics must be a mapping")
    type_line = str(data.get("type_line") or "")
    card_types, _, supertypes = host._type_parts(type_line)
    return (
        {str(value).casefold() for value in card_types},
        {str(value).casefold() for value in supertypes},
    )


def _schema_from_live_stack(host: Any, source: ResolutionEffectSource) -> Mapping[str, Any] | None:
    stack = getattr(getattr(host, "state", None), "stack", None) or ()
    item = next((entry for entry in stack if getattr(entry, "ref", None) == source.stack_ref), None)
    if item is None:
        return None
    program = host.semantics.get(item.semantic_key)
    if not is_closed_active_opponent_entry(program) or not host.semantic_program_is_current_trusted(program):
        raise GameRuleError("Active-opponent entry needs its trusted resolving activation")
    return program.target_schema


def _fizzle(
    *,
    opponent: str | None = None,
    target_card_ref: str | None = None,
    reason: str,
) -> ActiveOpponentGraveyardEntryResult:
    return ActiveOpponentGraveyardEntryResult(
        opponent=opponent,
        target_card_ref=target_card_ref,
        object_id=None,
        previous_logical_object_id=None,
        new_logical_object_id=None,
        owner=None,
        controller=None,
        destination=None,
        entered=False,
        haste_granted=False,
        goaded=False,
        goad_prevented=False,
        delayed_exile_scheduled=False,
        fizzled=True,
        fizzle_reason=reason,
    )


def resolve_active_opponent_graveyard_entry(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    reason: str = "",
    target_schema: Mapping[str, Any] | None = None,
) -> ActiveOpponentGraveyardEntryResult:
    """Resolve one active-opponent graveyard entry effect authoritatively and fail-closed.

    1. Revalidates the resolving effect payload, ``_runtime_source``, active actor,
       active opponent target (must be an active opponent whose turn it is), and
       graveyard card target (must be a live non-token card owned by ``actor`` in
       ``actor``'s graveyard matching the schema's ``types_any`` and
       ``supertypes_none``).
    2. If either target is missing/illegal at resolution (CR 608.2b), nothing moves,
       no haste or goad is applied, and no delayed exile trigger is scheduled.
    3. Moves the card via ``host.move_card`` with ``controller=opponent`` and
       ``putting_player=opponent``, preserving ``owner == actor``.
    4. If the card actually entered the battlefield as the expected new incarnation
       (CR 400.7, CR 614.6), commits indefinite ``Haste`` (CR 611.2a) and schedules
       the actor-controlled one-shot delayed next-end-step exile trigger via
       ``commit_battlefield_entry_followup``, then goads it (CR 701.15) via
       ``_apply_goad`` if it is a creature on the battlefield.
    """
    try:
        raw = _validate_effect_payload(effect, resolved=True)
        source = ResolutionEffectSource.from_effect(raw)
    except (KeyError, TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc

    host._require_seat(actor, in_game=True)
    if raw["controller"] != actor:
        raise GameRuleError("Active-opponent graveyard entry controller must match resolving actor")

    effective_schema = target_schema if target_schema is not None else _schema_from_live_stack(host, source)
    if effective_schema is not None:
        try:
            types_any, supertypes_none = _validate_target_schema(effective_schema)
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
    else:
        types_any, supertypes_none = ("creature",), ("legendary",)

    opponent = raw["opponent"]
    card_ref = raw["card"]

    # Validate target opponent whose turn it is.
    if opponent is None:
        return _fizzle(opponent=None, target_card_ref=card_ref, reason="no_legal_opponent")
    if opponent not in host.active_seats:
        return _fizzle(opponent=opponent, target_card_ref=card_ref, reason="opponent_inactive")
    if opponent == actor:
        return _fizzle(opponent=opponent, target_card_ref=card_ref, reason="opponent_is_actor")
    if opponent != host.state.active_player:
        return _fizzle(opponent=opponent, target_card_ref=card_ref, reason="opponent_not_active_player")

    # Validate target card in controller's graveyard.
    if card_ref is None:
        return _fizzle(opponent=opponent, target_card_ref=None, reason="no_legal_card")
    try:
        card = host._resolve_object(actor, card_ref, zones={"graveyard"})
    except GameRuleError:
        return _fizzle(opponent=opponent, target_card_ref=card_ref, reason="card_not_in_graveyard")
    if card is None or card.zone != "graveyard":
        return _fizzle(opponent=opponent, target_card_ref=card_ref, reason="card_not_in_graveyard")
    if not card.is_card_object:
        return _fizzle(opponent=opponent, target_card_ref=card_ref, reason="target_not_card_object")
    if card.owner != actor:
        return _fizzle(opponent=opponent, target_card_ref=card_ref, reason="card_not_owned_by_actor")

    try:
        card_types, supertypes = _card_characteristics(host, card)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    if not card_types.intersection(types_any):
        return _fizzle(opponent=opponent, target_card_ref=card_ref, reason="card_type_mismatch")
    if supertypes_none and supertypes.intersection(supertypes_none):
        return _fizzle(opponent=opponent, target_card_ref=card_ref, reason="card_excluded_supertype")

    owner_before = card.owner
    previous_logical_object_id = card.logical_object_id
    previous_zone_counter = card.zone_change_counter
    selections: Sequence[Any] = tuple(raw.get("_replacement_selections", ()))
    aura_target_ref = raw.get("_aura_target_ref")
    effective_reason = reason or str(raw.get("reason") or "active_opponent_graveyard_entry")

    entered = host.move_card(
        card.object_id,
        "battlefield",
        controller=opponent,
        putting_player=opponent,
        tapped=False,
        reason=effective_reason,
        semantic_events=True,
        replacement_selections=selections,
        aura_target_ref=aura_target_ref,
    )
    if entered is not None and entered.owner != owner_before:
        raise GameRuleError("Owner must be preserved when entering under an opponent's control")

    did_enter = (
        entered is not None
        and entered.zone == "battlefield"
        and not entered.phased_out
        and entered.zone_change_counter == previous_zone_counter + 1
    )
    if not did_enter:
        return ActiveOpponentGraveyardEntryResult(
            opponent=opponent,
            target_card_ref=card_ref,
            object_id=entered.object_id if entered is not None else card.object_id,
            previous_logical_object_id=previous_logical_object_id,
            new_logical_object_id=entered.logical_object_id if entered is not None else None,
            owner=entered.owner if entered is not None else owner_before,
            controller=entered.controller if entered is not None else None,
            destination=entered.zone if entered is not None else None,
            entered=False,
            haste_granted=False,
            goaded=False,
            goad_prevented=False,
            delayed_exile_scheduled=False,
            fizzled=False,
            fizzle_reason="replaced_non_battlefield_entry",
        )

    # Grants zone-object Haste and schedules the actor-controlled one-shot delayed
    # exile trigger for the next end step bound to entered.zone_change_counter.
    commit_battlefield_entry_followup(
        host,
        entered,
        previous_zone_counter=previous_zone_counter,
        actor=actor,
        source=source,
        followup=FOLLOWUP,
        schedule_without_arrival=False,
    )

    entered_types, _ = _card_characteristics(host, entered)
    goaded = False
    goad_prevented = False
    if "creature" in entered_types:
        from ..effect_runtime.state_and_permissions import _apply_goad

        _apply_goad(
            host,
            {"op": "goad", "card": entered.ref},
            actor=actor,
            operation="goad",
            reason=effective_reason,
        )
        if actor in active_goading_players(host, entered):
            goaded = True
        else:
            goad_prevented = True

    return ActiveOpponentGraveyardEntryResult(
        opponent=opponent,
        target_card_ref=card_ref,
        object_id=entered.object_id,
        previous_logical_object_id=previous_logical_object_id,
        new_logical_object_id=entered.logical_object_id,
        owner=entered.owner,
        controller=entered.controller,
        destination=entered.zone,
        entered=True,
        haste_granted=True,
        goaded=goaded,
        goad_prevented=goad_prevented,
        delayed_exile_scheduled=True,
        fizzled=False,
        fizzle_reason=None,
    )


__all__ = [
    "ActiveOpponentGraveyardEntryResult",
    "ActiveOpponentGraveyardEntrySpec",
    "CARD_GROUP_ID",
    "CARD_REF",
    "DEPENDENCIES",
    "FIELD",
    "FOLLOWUP",
    "MECHANIC",
    "OPERATION",
    "OPPONENT_GROUP_ID",
    "OPPONENT_REF",
    "SUPPORTED_EXCLUDED_SUPERTYPES",
    "SUPPORTED_PERMANENT_TYPES",
    "TEMPLATE",
    "VERSION",
    "active_opponent_graveyard_entry_effect",
    "active_opponent_graveyard_entry_node_capabilities",
    "active_opponent_graveyard_entry_runtime_dependencies",
    "active_opponent_graveyard_entry_target_schema",
    "canonical_excluded_supertypes",
    "canonical_types_any",
    "is_active_opponent_graveyard_entry_effect",
    "is_closed_target_schema",
    "resolve_active_opponent_graveyard_entry",
]
