"""Neutral shared runtime and capability owner for free graveyard spell casts with exile replacement.

Covers two closed ETB variants sharing ONE graveyard free-cast + exile-replacement helper:

1. Untargeted subtype-count bound (CR 107.3b, 400.7, 601.2, 608.2g, 614.1a):
   "When this creature enters, you may cast an instant or sorcery spell with mana value
   less than or equal to the number of <Subtypes> you control from a graveyard without
   paying its mana cost. If that spell would be put into a graveyard, exile it instead."

2. Reflexive optional {X} payment + targeted exact-MV cast (CR 107.3b, 115, 400.7, 601.2, 603.12, 614.1a):
   "When this creature enters, you may pay {X}. When you do, you may cast target instant
   or sorcery card with mana value X from a graveyard without paying its mana cost.
   If that spell would be put into a graveyard, exile it instead."
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import hashlib
from typing import Any

from ..cast_timing import type_line_has_card_type
from ..creature_subtypes import canonical_creature_subtype
from ..errors import GameRuleError, StateInvariantError
from ..fixed_effect_payment import FIXED_EFFECT_PAYMENT_CAPABILITY
from ..public_quantity_reductions import public_mana_value
from ..reflexive_trigger_model import (
    BOUND_REFLEXIVE_PROGRAM_VERSION,
    REFLEXIVE_PAYMENT_CAPABILITY,
    ReflexiveTriggerProgram,
)
from ..replacement.immutable import FrozenMap, thaw_value
from ..targeted_graveyard_cast_model import GRAVEYARD_CAST_CAPABILITY
from ..util import stable_json
from .cast_grant_riders import CAST_GRANT_RIDER_FIELD, CastGrantRiderBinding
from .casting.face_queries import offered_cast_methods, prospective_cast_card
from .casting.proposal import build_cast_offer
from .effect_shape_walkers import contains_nested_key
from .resolving_cast_payments import commit_resolving_cast


FIELD = "gy_free_spell_cast_exile_version"
VERSION = 1
SPEC_FIELD = "gy_free_spell_cast_exile"
PAYMENT_FIELD = "gy_free_spell_cast_exile_x_payment_version"
PAYMENT_VERSION = 1

OPERATION = "cast_gy_free_spell_exile"
PAYMENT_OPERATION = "offer_optional_mana_payment"

CAPABILITY = "casting.resolution.gy_free_spell_exile"
SUBTYPE_BOUND_CAPABILITY = "trigger.enter.gy_free_spell_exile_subtype_count"
REFLEXIVE_X_CAPABILITY = "trigger.enter.reflexive_pay_x_gy_free_spell_exile"

MECHANIC = "gy-free-spell-cast-exile"
SUBTYPE_BOUND_MECHANIC = "gy-free-spell-cast-exile-subtype-count"
REFLEXIVE_X_MECHANIC = "gy-free-spell-cast-exile-reflexive-x"

SUBTYPE_BOUND_TEMPLATE = "entry-gy-free-spell-cast-exile-subtype-count-v1"
REFLEXIVE_X_TEMPLATE = "entry-reflexive-pay-x-gy-free-spell-cast-exile-v1"

PAID_X_CONTEXT_FIELD = "gy_free_cast_paid_x"
PAID_X_TOKEN = "$context.paid_x"
ALLOWED_SPELL_TYPES = ("instant", "sorcery")
ALLOWED_OWNER_RELATIONS = frozenset({"any", "you", "opponent"})
ALLOWED_BOUND_KINDS = frozenset({"subtype_count_le", "exact_paid_x"})

SUBTYPE_BOUND_DEPENDENCIES = (
    CAPABILITY,
    SUBTYPE_BOUND_CAPABILITY,
    GRAVEYARD_CAST_CAPABILITY,
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)

REFLEXIVE_X_DEPENDENCIES = (
    CAPABILITY,
    REFLEXIVE_X_CAPABILITY,
    GRAVEYARD_CAST_CAPABILITY,
    FIXED_EFFECT_PAYMENT_CAPABILITY,
    REFLEXIVE_PAYMENT_CAPABILITY,
    "target.revalidate_resolution",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD, "player", "card", "exile_on_graveyard"})
_ALLOWED_SPEC_KEYS = frozenset({"bound_kind", "owner_relation", "types_any", "targeted", "subtype"})
_ALLOWED_PAYMENT_KEYS = frozenset({"op", "schema_version", PAYMENT_FIELD, "player", "reflexive_program"})
_CONTINUATION_FIELDS = ("_choice_actor", "_stack_label", "_bound_value", "_options_fingerprint", "_logical_object_id")
_PAYMENT_CONTINUATION_FIELDS = ("_choice_actor", "_stack_label", "_parent_stack_ref", "_payable_x")


@dataclass(frozen=True, slots=True)
class GyFreeSpellCastExileSpec:
    """Closed specification for one free graveyard instant/sorcery cast with exile replacement."""

    bound_kind: str
    owner_relation: str = "any"
    types_any: tuple[str, ...] = ALLOWED_SPELL_TYPES
    targeted: bool = False
    subtype: str | None = None

    def __post_init__(self) -> None:
        if type(self.bound_kind) is not str or self.bound_kind not in ALLOWED_BOUND_KINDS:
            raise ValueError(f"Unsupported graveyard free-cast bound kind: {self.bound_kind!r}")
        if type(self.owner_relation) is not str or self.owner_relation not in ALLOWED_OWNER_RELATIONS:
            raise ValueError(f"Unsupported graveyard owner relation: {self.owner_relation!r}")
        if not isinstance(self.types_any, (list, tuple)):
            raise ValueError("Graveyard free-cast types_any must be a sequence")
        normalized_types = tuple(sorted(str(t).casefold() for t in self.types_any))
        if (
            any(type(t) is not str or not t for t in self.types_any)
            or normalized_types != ALLOWED_SPELL_TYPES
        ):
            raise ValueError("Graveyard free-cast requires exact ('instant', 'sorcery') spell types")
        object.__setattr__(self, "types_any", normalized_types)
        if type(self.targeted) is not bool:
            raise ValueError("Graveyard free-cast targeted flag must be a boolean")
        if self.bound_kind == "subtype_count_le":
            if self.targeted:
                raise ValueError("Subtype-count graveyard free-cast must be untargeted")
            canonical = canonical_creature_subtype(self.subtype) if type(self.subtype) is str else None
            if canonical is None:
                raise ValueError(f"Subtype-count graveyard free-cast requires a canonical creature subtype: {self.subtype!r}")
            object.__setattr__(self, "subtype", canonical)
        else:
            if not self.targeted:
                raise ValueError("Exact paid-X graveyard free-cast must be targeted")
            if self.subtype is not None:
                raise ValueError("Exact paid-X graveyard free-cast must not carry a subtype")

    def to_dict(self) -> dict[str, Any]:
        return {
            "bound_kind": self.bound_kind,
            "owner_relation": self.owner_relation,
            "types_any": list(self.types_any),
            "targeted": self.targeted,
            "subtype": self.subtype,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> GyFreeSpellCastExileSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Graveyard free-cast spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Graveyard free-cast spec has invalid keys")
        return cls(
            bound_kind=data["bound_kind"],
            owner_relation=data["owner_relation"],
            types_any=data["types_any"],
            targeted=data["targeted"],
            subtype=data["subtype"],
        )


@dataclass(frozen=True, slots=True)
class GyFreeSpellCastExileResult:
    """Committed outcome of resolving one free graveyard spell cast + exile replacement."""

    cast: bool
    declined: bool
    no_eligible: bool
    card_ref: str | None
    card_owner: str | None
    spell_logical_object_id: str | None
    bound_value: int | None
    exile_rider_attached: bool


@dataclass(frozen=True, slots=True)
class OptionalXGyFreeCastPaymentResult:
    """Committed outcome of answering an optional {X} payment for the reflexive graveyard cast."""

    paid: bool
    paid_x: int | None
    mana_paid: int
    reflexive_queued: bool
    reflexive_ref: str | None
    target_ref: str | None
    no_legal_targets: bool


def gy_free_cast_options_fingerprint(options: Sequence[Mapping[str, Any]]) -> str:
    return hashlib.sha256(
        stable_json([thaw_value(option) for option in options]).encode("utf-8")
    ).hexdigest()


def subtype_count_free_cast_effect(
    subtype: str,
    *,
    owner_relation: str = "any",
    player: str = "$controller",
) -> dict[str, Any]:
    """Build the closed untargeted subtype-count-bounded graveyard free-cast effect."""
    spec = GyFreeSpellCastExileSpec(
        bound_kind="subtype_count_le",
        owner_relation=owner_relation,
        types_any=ALLOWED_SPELL_TYPES,
        targeted=False,
        subtype=subtype,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
        "player": player,
        "card": None,
        "exile_on_graveyard": True,
    }


def paid_x_free_cast_effect(
    *,
    owner_relation: str = "any",
    player: str = "$controller",
    card: str = "$target.0",
) -> dict[str, Any]:
    """Build the closed targeted exact-paid-X graveyard free-cast child effect."""
    spec = GyFreeSpellCastExileSpec(
        bound_kind="exact_paid_x",
        owner_relation=owner_relation,
        types_any=ALLOWED_SPELL_TYPES,
        targeted=True,
        subtype=None,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
        "player": player,
        "card": card,
        "exile_on_graveyard": True,
    }


def paid_x_target_schema(*, owner_relation: str = "any", mana_value: int | str = PAID_X_TOKEN) -> dict[str, Any]:
    """Build the target schema for the exact-MV reflexive graveyard card target."""
    if type(owner_relation) is not str or owner_relation not in ALLOWED_OWNER_RELATIONS:
        raise ValueError(f"Unsupported graveyard owner relation: {owner_relation!r}")
    if mana_value != PAID_X_TOKEN and (type(mana_value) is not int or mana_value < 0):
        raise ValueError("Target mana value must be '$context.paid_x' or a nonnegative integer")
    return {
        "zones": ["graveyard"],
        "categories": ["card"],
        "owner_relation": owner_relation,
        "types_any": list(ALLOWED_SPELL_TYPES),
        "count": 1,
        "mana_value_eq": mana_value,
    }


def bind_paid_x_target_schema(schema: Mapping[str, Any], paid_x: int) -> dict[str, Any]:
    """Replace ``$context.paid_x`` with the concrete committed nonnegative integer ``paid_x``."""
    if type(paid_x) is not int or paid_x < 0:
        raise ValueError("Paid X must be an exact nonnegative integer")
    raw = thaw_value(schema)
    if not isinstance(raw, Mapping) or raw.get("mana_value_eq") != PAID_X_TOKEN:
        raise ValueError("Target schema does not carry the expected $context.paid_x bound")
    return {**raw, "mana_value_eq": paid_x}


def reflexive_paid_x_child(*, owner_relation: str = "any") -> ReflexiveTriggerProgram:
    """Build the closed CR 603.12 reflexive child program for exact-paid-X graveyard cast."""
    return ReflexiveTriggerProgram(
        schema_version=BOUND_REFLEXIVE_PROGRAM_VERSION,
        effects=(paid_x_free_cast_effect(owner_relation=owner_relation),),
        target_schema=paid_x_target_schema(owner_relation=owner_relation, mana_value=PAID_X_TOKEN),
        mechanic_ids=("cr-115-targets", "cr-608-resolving-spells-and-abilities", "cr-614-replacement-effects", MECHANIC),
    )


def reflexive_paid_x_payment_effect(
    *,
    owner_relation: str = "any",
    player: str = "$controller",
) -> dict[str, Any]:
    """Build the closed optional-{X} reflexive payment parent effect."""
    if type(player) is not str or not player:
        raise ValueError("Reflexive payment player must be a nonempty string")
    return {
        "op": PAYMENT_OPERATION,
        "schema_version": 4,
        PAYMENT_FIELD: PAYMENT_VERSION,
        "player": player,
        "reflexive_program": reflexive_paid_x_child(owner_relation=owner_relation).to_dict(),
    }


def parse_gy_free_spell_cast_exile_effect(
    effect: Any,
    *,
    resolved: bool = False,
    expected_player: str | None = None,
) -> GyFreeSpellCastExileSpec:
    """Validate and decode one closed graveyard free-cast + exile effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Graveyard free-cast effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
        or raw.get("exile_on_graveyard") is not True
    ):
        raise ValueError("Graveyard free-cast effect has invalid shape, version, or exile rider")
    player = raw.get("player")
    if type(player) is not str or not player:
        raise ValueError("Graveyard free-cast player must be a nonempty string")
    if expected_player is not None and player != expected_player:
        raise ValueError("Graveyard free-cast player does not match expected controller")
    spec = GyFreeSpellCastExileSpec.from_dict(raw[SPEC_FIELD])
    card = raw.get("card")
    if spec.targeted:
        if resolved:
            if type(card) is not str or not card or card.startswith("$"):
                raise ValueError("Targeted graveyard free-cast requires a concrete card reference")
        elif card != "$target.0":
            raise ValueError("Targeted graveyard free-cast requires '$target.0'")
    else:
        if resolved:
            if card is not None and (type(card) is not str or not card or card.startswith("$")):
                raise ValueError("Untargeted graveyard free-cast selection must be None or a concrete ref")
        elif card is not None:
            raise ValueError("Untargeted graveyard free-cast must start with card=None")
    if resolved and player.startswith("$"):
        raise ValueError("Resolved graveyard free-cast requires a concrete player seat")
    return spec


def uses_reflexive_paid_x_gy_free_cast(effect: Any) -> bool:
    return (
        isinstance(effect, Mapping)
        and effect.get("op") == PAYMENT_OPERATION
        and PAYMENT_FIELD in effect
    )


def parse_reflexive_paid_x_gy_free_cast_effect(
    effect: Any,
    *,
    expected_player: str | None = "$controller",
) -> GyFreeSpellCastExileSpec:
    """Validate and decode one closed optional-{X} reflexive graveyard free-cast payment effect."""
    if not isinstance(effect, Mapping):
        raise ValueError("Reflexive graveyard free-cast payment must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_PAYMENT_KEYS
        or raw.get("op") != PAYMENT_OPERATION
        or type(raw.get("schema_version")) is not int
        or raw.get("schema_version") != 4
        or type(raw.get(PAYMENT_FIELD)) is not int
        or raw.get(PAYMENT_FIELD) != PAYMENT_VERSION
    ):
        raise ValueError("Reflexive graveyard free-cast payment has invalid shape or version")
    player = raw.get("player")
    if type(player) is not str or not player:
        raise ValueError("Reflexive graveyard free-cast payment player must be a nonempty string")
    if expected_player is not None and player != expected_player:
        raise ValueError("Reflexive graveyard free-cast payment player changed")
    program = ReflexiveTriggerProgram.from_dict(raw["reflexive_program"])
    if (
        program.schema_version != BOUND_REFLEXIVE_PROGRAM_VERSION
        or len(program.effects) != 1
        or not isinstance(program.target_schema, Mapping)
    ):
        raise ValueError("Reflexive graveyard free-cast child program is malformed")
    spec = parse_gy_free_spell_cast_exile_effect(program.effects[0], resolved=False, expected_player="$controller")
    if spec.bound_kind != "exact_paid_x" or not spec.targeted:
        raise ValueError("Reflexive graveyard free-cast child must use exact_paid_x targeted spec")
    expected_child = reflexive_paid_x_child(owner_relation=spec.owner_relation)
    if stable_json(program.to_dict()) != stable_json(expected_child.to_dict()):
        raise ValueError("Reflexive graveyard free-cast child program changed")
    return spec


def gy_free_spell_cast_exile_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Sequence[str] = (),
) -> tuple[str, ...]:
    """Return required capabilities when effects/target_schema match either closed variant."""
    if not isinstance(effects, (list, tuple)) or len(effects) != 1 or target_schema is not None:
        return ()
    effect = effects[0]
    if uses_reflexive_paid_x_gy_free_cast(effect):
        try:
            parse_reflexive_paid_x_gy_free_cast_effect(effect, expected_player="$controller")
        except (TypeError, ValueError, KeyError):
            return ()
        return REFLEXIVE_X_DEPENDENCIES
    try:
        spec = parse_gy_free_spell_cast_exile_effect(effect, resolved=False, expected_player="$controller")
    except (TypeError, ValueError, KeyError):
        return ()
    if spec.bound_kind != "subtype_count_le":
        return ()
    return SUBTYPE_BOUND_DEPENDENCIES


def _is_self_entry_trigger(program: Any) -> bool:
    return (
        (getattr(program, "event", None), getattr(program, "active_zone", None))
        == ("permanent.enter.self", "battlefield")
        and getattr(program, "event_condition", None) is None
        and getattr(program, "cost_schema", None) is None
        and getattr(program, "target_schema", None) is None
        and getattr(program, "trigger_limit", None) is None
        and not getattr(program, "handlers", ())
    )


def gy_free_spell_cast_exile_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching program."""
    deps = getattr(program, "capability_dependencies", ()) or ()
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    marker_present = (
        CAPABILITY in deps
        or SUBTYPE_BOUND_CAPABILITY in deps
        or REFLEXIVE_X_CAPABILITY in deps
        or contains_nested_key((effects, handlers), FIELD)
        or contains_nested_key((effects, handlers), PAYMENT_FIELD)
    )
    if not marker_present:
        return ()
    required = gy_free_spell_cast_exile_node_capabilities(
        effects=effects,
        target_schema=getattr(program, "target_schema", None),
        mechanic_ids=getattr(program, "coverage", ()),
    )
    if not required or not _is_self_entry_trigger(program):
        raise ValueError(
            "Graveyard free-spell-cast-exile requires its exact untargeted self-entry battlefield trigger"
        )
    return required


def is_instant_or_sorcery_type_line(type_line: str) -> bool:
    return any(type_line_has_card_type(type_line, t) for t in ALLOWED_SPELL_TYPES)


def mana_value_matches_bound(mana_value: int, bound_kind: str, bound_value: int) -> bool:
    """Compare a card's mana value against the active bound (<= for subtype count, == for paid X)."""
    if type(mana_value) is not int or mana_value < 0:
        raise ValueError("Mana value must be an exact nonnegative integer")
    if type(bound_value) is not int or bound_value < 0:
        raise ValueError("Mana value bound must be an exact nonnegative integer")
    if bound_kind == "subtype_count_le":
        return mana_value <= bound_value
    if bound_kind == "exact_paid_x":
        return mana_value == bound_value
    raise ValueError(f"Unsupported bound kind: {bound_kind!r}")


def count_controlled_subtype(host: Any, controller: str, subtype: str) -> int:
    """Count live, non-phased-out battlefield permanents controlled by ``controller`` with ``subtype``."""
    canonical = canonical_creature_subtype(subtype)
    if canonical is None:
        raise GameRuleError(f"Unsupported creature subtype: {subtype!r}")
    count = 0
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller != controller:
            continue
        effective = host._effective_card_data(card)
        type_line = str(effective.get("type_line") or "")
        _, subtypes, _ = host._type_parts(type_line)
        if canonical in {str(s).casefold() for s in subtypes}:
            count += 1
    return count


def owner_relation_matches(owner: str, actor: str, owner_relation: str) -> bool:
    if owner_relation == "any":
        return True
    if owner_relation == "you":
        return owner == actor
    if owner_relation == "opponent":
        return owner != actor
    return False


def _evaluate_bound_value(
    host: Any,
    *,
    actor: str,
    spec: GyFreeSpellCastExileSpec,
    bound_value: int | None,
) -> int:
    if spec.bound_kind == "subtype_count_le":
        if bound_value is not None:
            if type(bound_value) is not int or bound_value < 0:
                raise GameRuleError("Explicit subtype-count bound must be a nonnegative integer")
            return bound_value
        return count_controlled_subtype(host, actor, spec.subtype)
    if type(bound_value) is not int or bound_value < 0:
        raise GameRuleError("Exact paid-X graveyard cast requires an exact nonnegative integer paid X")
    return bound_value


def _card_is_eligible_graveyard_object(host: Any, card: Any, *, actor: str, owner_relation: str) -> bool:
    return (
        card is not None
        and card.zone == "graveyard"
        and bool(card.is_card_object)
        and not card.face_down
        and card.owner in host.active_seats
        and owner_relation_matches(card.owner, actor, owner_relation)
    )


def _card_free_cast_option_pairs(
    host: Any,
    *,
    actor: str,
    card: Any,
    spec: GyFreeSpellCastExileSpec,
    bound_value: int,
    include_card_ref: bool,
) -> tuple[tuple[dict[str, Any], dict[str, Any], Any], ...]:
    pairs: list[tuple[dict[str, Any], dict[str, Any], Any]] = []
    for method, face_name in offered_cast_methods(host, card):
        if method is not None:
            continue
        view = prospective_cast_card(host, card, face_name)
        effective = host._effective_card_data(view)
        type_line = str(effective.get("type_line") or "")
        if not is_instant_or_sorcery_type_line(type_line):
            continue
        try:
            mv = public_mana_value(effective)
        except ValueError:
            continue
        if not mana_value_matches_bound(mv, spec.bound_kind, bound_value):
            continue
        result = build_cast_offer(
            host,
            actor,
            card,
            face_name=face_name,
            resolving_payment="free",
            resolving_origin="graveyard",
        )
        if result.offer is None:
            continue
        offered = result.offer.to_dict(include_fingerprint=False)
        for price in offered["cost_options"]:
            canonical = {**price, "face": offered.get("face")}
            fingerprint = gy_free_cast_options_fingerprint(
                ({"incarnation": card.logical_object_id, "option": canonical},)
            )
            public = {**canonical, "id": f"gy-free-cast:{fingerprint}"}
            if include_card_ref:
                public["card"] = card.ref
            pairs.append((public, canonical, card))
    return tuple(pairs)


def eligible_gy_free_cast_options(
    host: Any,
    *,
    actor: str,
    spec: GyFreeSpellCastExileSpec,
    bound_value: int | None = None,
    target_card: Any | None = None,
) -> tuple[int, tuple[tuple[dict[str, Any], dict[str, Any], Any], ...]]:
    """Return ``(resolved_bound_value, option_pairs)`` for either variant via one shared path."""
    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Graveyard free-cast requires an active acting player")
    resolved_bound = _evaluate_bound_value(host, actor=actor, spec=spec, bound_value=bound_value)
    if spec.targeted:
        if target_card is None:
            raise GameRuleError("Targeted graveyard free-cast requires its announced target card")
        if not _card_is_eligible_graveyard_object(host, target_card, actor=actor, owner_relation=spec.owner_relation):
            return resolved_bound, ()
        pairs = _card_free_cast_option_pairs(
            host,
            actor=actor,
            card=target_card,
            spec=spec,
            bound_value=resolved_bound,
            include_card_ref=False,
        )
        return resolved_bound, pairs
    candidates = tuple(
        sorted(
            (
                card
                for card in host.state.cards.values()
                if _card_is_eligible_graveyard_object(host, card, actor=actor, owner_relation=spec.owner_relation)
            ),
            key=lambda card: (card.ref, card.object_id),
        )
    )
    pairs = tuple(
        pair
        for card in candidates
        for pair in _card_free_cast_option_pairs(
            host,
            actor=actor,
            card=card,
            spec=spec,
            bound_value=resolved_bound,
            include_card_ref=True,
        )
    )
    return resolved_bound, pairs


def eligible_exact_mv_graveyard_targets(
    host: Any,
    *,
    actor: str,
    paid_x: int,
    owner_relation: str = "any",
) -> tuple[Any, ...]:
    """Return live graveyard instant/sorcery cards whose effective mana value equals ``paid_x``."""
    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Target query requires an active acting player")
    if type(paid_x) is not int or paid_x < 0:
        raise GameRuleError("Paid X must be an exact nonnegative integer")
    if type(owner_relation) is not str or owner_relation not in ALLOWED_OWNER_RELATIONS:
        raise GameRuleError(f"Unsupported graveyard owner relation: {owner_relation!r}")
    eligible: list[Any] = []
    for card in host.state.cards.values():
        if not _card_is_eligible_graveyard_object(host, card, actor=actor, owner_relation=owner_relation):
            continue
        effective = host._effective_card_data(card)
        type_line = str(effective.get("type_line") or "")
        if not is_instant_or_sorcery_type_line(type_line):
            continue
        try:
            mv = public_mana_value(effective)
        except ValueError:
            continue
        if mv == paid_x:
            eligible.append(card)
    eligible.sort(key=lambda card: (card.ref, card.object_id))
    return tuple(eligible)


def attach_gy_free_cast_exile_rider(spell: Any, *, actor: str, source_ref: str) -> CastGrantRiderBinding:
    """Attach the canonical incarnation-bound graveyard->exile replacement rider.

    Uses ``owner=spell.owner`` so the replacement applies to spells cast from ANY graveyard
    (own or opponent's in multiplayer) whether the spell resolves OR is countered.
    """
    from ..zone_object_state import mark_cast_grant_rider

    binding = CastGrantRiderBinding(
        "graveyard_exile",
        spell.logical_object_id,
        actor,
        source_ref,
        owner=spell.owner,
    )
    mark_cast_grant_rider(spell, binding)
    return binding


def commit_gy_free_spell_cast_exile(
    host: Any,
    *,
    actor: str,
    source_ref: str,
    card: Any,
    logical_object_id: str,
    options_fingerprint: str,
    response: Mapping[str, Any],
    option_pairs: Sequence[tuple[Mapping[str, Any], Mapping[str, Any], Any]],
    replacement_selections: Sequence[str | Mapping[str, Any]] = (),
    payment_id_suffix: str = "gy-free-cast-exile",
) -> Any:
    """Shared atomic free-cast commit + exile-replacement attachment for BOTH variants.

    Enforces:
    - exact option fingerprint match
    - exact incarnation match (``card.logical_object_id == logical_object_id``)
    - X=0 on free cast (CR 107.3b; rejects positive/negative/bool X)
    - ignores timing restrictions during resolution
    - preserves additional costs via canonical ``commit_resolving_cast``
    - attaches incarnation-bound ``CastGrantRiderBinding(rider='graveyard_exile', owner=spell.owner)``
    """
    public_options = tuple(public for public, _, _ in option_pairs)
    if gy_free_cast_options_fingerprint(public_options) != options_fingerprint:
        raise GameRuleError("The current graveyard free-cast options changed")
    if card.logical_object_id != logical_object_id:
        raise GameRuleError("The selected graveyard card incarnation changed")

    submitted = dict(thaw_value(response))
    if any(type(key) is not str or key.startswith("_") for key in submitted):
        raise GameRuleError("Internal casting-payment fields cannot be submitted")
    if "x" in submitted and (type(submitted["x"]) is not int or submitted["x"] != 0):
        raise GameRuleError("Casting without paying mana cost requires X=0")
    if submitted.get("cast_method") is not None:
        raise GameRuleError("Free graveyard cast cannot override cast_method")
    if submitted.get("card", card.ref) != card.ref or submitted.get("from", "graveyard") != "graveyard":
        raise GameRuleError("Free graveyard cast changed card or origin zone")

    selected_option_id = submitted.get("cost_option")
    selected_face = submitted.get("face")
    matches = [
        (public, option)
        for public, option, pair_card in option_pairs
        if pair_card.object_id == card.object_id
        and (selected_option_id is None or selected_option_id == public["id"])
        and (selected_face is None or selected_face == public["face"])
    ]
    if len(matches) != 1:
        raise GameRuleError("Select exactly one currently legal free graveyard cast option")
    matched_public, matched_option = matches[0]

    submitted["card"] = card.ref
    submitted["from"] = "graveyard"
    submitted["cost_option"] = matched_option["id"]
    if "auto_pay" not in submitted and "pay" not in submitted:
        submitted["auto_pay"] = True
    if matched_option.get("face") is not None:
        submitted["face"] = matched_option["face"]

    commit_resolving_cast(
        host,
        actor=actor,
        response=submitted,
        origin="graveyard",
        payment_id=f"{source_ref}:{payment_id_suffix}:{logical_object_id}",
        replacement_selections=replacement_selections,
        force_without_mana_cost=True,
    )
    spell = host.state.cards[card.object_id]
    if (
        spell.zone != "stack"
        or spell.controller != actor
        or spell.logical_object_id == logical_object_id
        or not any(row.kind == "spell" and row.card_object_id == spell.object_id for row in host.state.stack)
    ):
        raise StateInvariantError("The graveyard free-cast created no spell on the stack")
    attach_gy_free_cast_exile_rider(spell, actor=actor, source_ref=source_ref)
    return spell


def resolve_gy_free_spell_cast_exile(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    selected_card_ref: str | None = None,
    response: Mapping[str, Any] | None = None,
    bound_value: int | None = None,
    stack_item: Any | None = None,
    source_ref: str | None = None,
    replacement_selections: Sequence[str | Mapping[str, Any]] = (),
    reason: str = OPERATION,
) -> GyFreeSpellCastExileResult:
    """Resolve one free graveyard spell cast + exile replacement for EITHER variant."""
    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Graveyard free-cast requires an active acting player")
    try:
        spec = parse_gy_free_spell_cast_exile_effect(effect, resolved=True)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if effect["player"] != actor:
        raise GameRuleError("Only the controlling player may resolve graveyard free-cast")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")

    effective_source_ref = source_ref or (getattr(stack_item, "ref", None) if stack_item is not None else None)
    if type(effective_source_ref) is not str or not effective_source_ref:
        raise GameRuleError("Graveyard free-cast requires a source stack reference")

    target_card = None
    if spec.targeted:
        target_ref = effect["card"]
        if stack_item is not None and tuple(getattr(stack_item, "targets", ())) != (target_ref,):
            raise GameRuleError("Targeted graveyard free-cast lost its announced target")
        if bound_value is None and stack_item is not None:
            ctx_x = getattr(stack_item, "context", {}).get(PAID_X_CONTEXT_FIELD)
            if type(ctx_x) is int and ctx_x >= 0:
                bound_value = ctx_x
        target_card = next(
            (c for c in host.state.cards.values() if c.ref == target_ref),
            None,
        )
        if selected_card_ref is not None and selected_card_ref != target_ref:
            raise GameRuleError("Selected card does not match the announced graveyard target")

    if response is not None and response.get("choice") == "decline":
        return GyFreeSpellCastExileResult(
            cast=False,
            declined=True,
            no_eligible=False,
            card_ref=None,
            card_owner=None,
            spell_logical_object_id=None,
            bound_value=None,
            exile_rider_attached=False,
        )

    with host.transaction():
        resolved_bound, pairs = eligible_gy_free_cast_options(
            host,
            actor=actor,
            spec=spec,
            bound_value=bound_value,
            target_card=target_card,
        )
        if not pairs:
            return GyFreeSpellCastExileResult(
                cast=False,
                declined=False,
                no_eligible=True,
                card_ref=None,
                card_owner=None,
                spell_logical_object_id=None,
                bound_value=resolved_bound,
                exile_rider_attached=False,
            )

        if response is None and selected_card_ref is None and not spec.targeted:
            return GyFreeSpellCastExileResult(
                cast=False,
                declined=True,
                no_eligible=False,
                card_ref=None,
                card_owner=None,
                spell_logical_object_id=None,
                bound_value=resolved_bound,
                exile_rider_attached=False,
            )

        chosen_ref = effect["card"] if spec.targeted else selected_card_ref
        if chosen_ref is None and response is not None:
            chosen_ref = response.get("card")
        if type(chosen_ref) is not str or not chosen_ref:
            raise GameRuleError("Select a legal graveyard card to cast")

        chosen_pairs = [pair for pair in pairs if pair[2].ref == chosen_ref]
        if not chosen_pairs:
            raise GameRuleError("Chosen card is not a legal free graveyard cast within the mana value bound")
        chosen_card = chosen_pairs[0][2]
        cast_response = dict(response or {})
        cast_response.pop("choice", None)
        cast_response.setdefault("card", chosen_card.ref)
        if cast_response.get("cost_option") is None and len(chosen_pairs) == 1:
            cast_response["cost_option"] = chosen_pairs[0][0]["id"]

        fingerprint = gy_free_cast_options_fingerprint(tuple(public for public, _, _ in pairs))
        spell = commit_gy_free_spell_cast_exile(
            host,
            actor=actor,
            source_ref=effective_source_ref,
            card=chosen_card,
            logical_object_id=chosen_card.logical_object_id,
            options_fingerprint=fingerprint,
            response=cast_response,
            option_pairs=pairs,
            replacement_selections=replacement_selections,
        )
        host._log(
            actor,
            "cast.gy_free_spell_exile",
            f"Cast {spell.ref} from graveyard without paying its mana cost (exile on graveyard).",
            {
                "card": spell.ref,
                "owner": spell.owner,
                "bound_kind": spec.bound_kind,
                "bound_value": resolved_bound,
                "source": effective_source_ref,
                "reason": reason,
            },
            changed_objects=[spell.object_id],
            changed_players=[actor],
        )
        return GyFreeSpellCastExileResult(
            cast=True,
            declined=False,
            no_eligible=False,
            card_ref=spell.ref,
            card_owner=spell.owner,
            spell_logical_object_id=spell.logical_object_id,
            bound_value=resolved_bound,
            exile_rider_attached=CAST_GRANT_RIDER_FIELD in spell.annotations,
        )


def maximum_payable_generic_x(host: Any, payer: str) -> int:
    """Compute the largest generic {X} mana cost ``payer`` can currently pay (including 0)."""
    payable, upper = 0, 1
    while host._cost_is_affordable(payer, {"GENERIC": upper}):
        payable, upper = upper, upper * 2
    while upper - payable > 1:
        candidate = (upper + payable) // 2
        if host._cost_is_affordable(payer, {"GENERIC": candidate}):
            payable = candidate
        else:
            upper = candidate
    return payable


def resolve_optional_x_gy_free_cast_payment(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    parent_stack_item: Any,
    pay: bool,
    x_amount: int | None = None,
    target_ref: str | None = None,
    reason: str = "Optional {X} payment for reflexive graveyard cast",
) -> OptionalXGyFreeCastPaymentResult:
    """Execute the optional {X} payment step of the reflexive variant and queue the CR 603.12 trigger.

    Rules enforced:
    - Decline (``pay=False``): ``x_amount`` must be ``None`` or ``0``; skips reflexive trigger completely.
    - Accept ``X=0`` (``pay=True, x_amount=0``): LEGAL; spends no mana and queues reflexive trigger with ``paid_x=0``.
    - Accept ``X=k`` (``pay=True, x_amount=k > 0``): pays ``{k}`` generic mana atomically and queues reflexive trigger.
    - Rejects negative X, non-int X (including ``bool``), unpayable X, wrong actor, or MV-mismatched target.
    - If no graveyard instant/sorcery card matches ``paid_x``, no targetable trigger is put on the stack (CR 603.3d).
    """
    from ..model import StackItem
    from ..trigger_processing import enqueue_trigger_batch

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Optional {X} payment requires an active acting player")
    if parent_stack_item is None or getattr(parent_stack_item, "controller", None) != actor:
        raise GameRuleError("Optional {X} payment requires its resolving controller's stack item")
    try:
        spec = parse_reflexive_paid_x_gy_free_cast_effect(effect, expected_player="$controller")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if type(pay) is not bool:
        raise GameRuleError("Choose explicitly whether to pay the optional {X} mana cost")

    if not pay:
        if x_amount is not None and (type(x_amount) is not int or x_amount != 0):
            raise GameRuleError("Declining the optional {X} payment cannot supply a positive X")
        return OptionalXGyFreeCastPaymentResult(
            paid=False,
            paid_x=None,
            mana_paid=0,
            reflexive_queued=False,
            reflexive_ref=None,
            target_ref=None,
            no_legal_targets=False,
        )

    if type(x_amount) is not int or x_amount < 0:
        raise GameRuleError("Optional {X} payment requires an exact nonnegative integer X")
    max_payable = maximum_payable_generic_x(host, actor)
    if x_amount > max_payable:
        raise GameRuleError(f"Cannot pay {{{x_amount}}}; maximum payable generic mana is {max_payable}")

    # Validate target BEFORE spending mana if a specific target_ref was supplied.
    legal_targets = eligible_exact_mv_graveyard_targets(
        host,
        actor=actor,
        paid_x=x_amount,
        owner_relation=spec.owner_relation,
    )
    chosen_target = None
    if target_ref is not None:
        chosen_target = next((card for card in legal_targets if card.ref == target_ref), None)
        if chosen_target is None:
            raise GameRuleError(
                f"Target {target_ref!r} is not an instant or sorcery card with mana value {x_amount} in an eligible graveyard"
            )
    elif len(legal_targets) == 1:
        chosen_target = legal_targets[0]
    elif len(legal_targets) > 1:
        raise GameRuleError("Multiple eligible graveyard targets match X; specify target_ref")

    with host.transaction():
        if x_amount > 0:
            requirements = host._mana_vector({"GENERIC": x_amount})
            if not host._cost_is_affordable(actor, requirements):
                raise GameRuleError(f"Cannot pay {{{x_amount}}}; mana cost is no longer payable")
            host._pay_for_cost(actor, requirements, {"pay": "auto"})
            host._log(
                actor,
                "optional_cost.paid",
                f"{actor} paid {{{x_amount}}} for reflexive graveyard cast.",
                {"cost": {"GENERIC": x_amount}, "stack": parent_stack_item.ref, "reason": reason},
                importance=2,
                changed_players=[actor],
            )
        if not legal_targets:
            return OptionalXGyFreeCastPaymentResult(
                paid=True,
                paid_x=x_amount,
                mana_paid=x_amount,
                reflexive_queued=False,
                reflexive_ref=None,
                target_ref=None,
                no_legal_targets=True,
            )

        consequence = reflexive_paid_x_child(owner_relation=spec.owner_relation)
        bound_schema = bind_paid_x_target_schema(consequence.target_schema, x_amount)
        child_effect = {
            **paid_x_free_cast_effect(
                owner_relation=spec.owner_relation,
                player=actor,
                card=chosen_target.ref,
            ),
        }
        target_snapshot = {
            chosen_target.ref: {
                "object_id": chosen_target.object_id,
                "logical_object_id": chosen_target.logical_object_id,
                "zone_change_counter": chosen_target.zone_change_counter,
                "owner": chosen_target.owner,
                "zone": "graveyard",
            }
        }
        ref = host._next_ref("S")
        reflexive_item = StackItem(
            stack_id=host._stable_runtime_id("stack", ref),
            ref=ref,
            kind="triggered_ability",
            controller=actor,
            label=f"{parent_stack_item.label} — reflexive",
            source_object_id=parent_stack_item.source_object_id or parent_stack_item.card_object_id,
            targets=[chosen_target.ref],
            visibility=list(host.seats),
            context={
                "event": "trigger.reflexive",
                "reflexive_parent": parent_stack_item.ref,
                PAID_X_CONTEXT_FIELD: x_amount,
                "target_schema_override": bound_schema,
                "target_snapshots": target_snapshot,
                "dynamic_effects": [child_effect],
            },
        )
        enqueue_trigger_batch(host, [reflexive_item])
        return OptionalXGyFreeCastPaymentResult(
            paid=True,
            paid_x=x_amount,
            mana_paid=x_amount,
            reflexive_queued=True,
            reflexive_ref=reflexive_item.ref,
            target_ref=chosen_target.ref,
            no_legal_targets=False,
        )


def prepare_gy_free_spell_cast_exile(effect: Mapping[str, Any], context: Any) -> Any:
    """Prepare the optional cast-or-decline choice for semantic choice dispatch."""
    from ..semantic_choices.model import (
        CastOrDeclineChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )

    try:
        spec = parse_gy_free_spell_cast_exile_effect(effect, resolved=True)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    if effect["player"] != context.actor or context.actor != context.stack_controller:
        raise SemanticChoiceError("Graveyard free-cast choice lost its resolving controller")
    options = tuple(context.query.authorized_cast_options())
    if not options:
        return automatic_preparation(
            continuation_effect=FrozenMap(dict(effect)),
            reason="No eligible instant or sorcery spell in graveyard within mana value bound",
        )
    logical_id = None
    if spec.targeted:
        card = context.query.object(effect["card"], zones=("graveyard",))
        if card is None or not card.logical_object_id:
            raise SemanticChoiceError("Targeted graveyard free-cast lost its target")
        logical_id = card.logical_object_id
    return requested_preparation(
        prompt="Cast an eligible instant or sorcery from a graveyard without paying its mana cost?",
        choice=CastOrDeclineChoice(options),
        public_context=FrozenMap({
            "stack": context.stack_ref,
            "operation": OPERATION,
            "cast_options": options,
            **({"card": effect["card"]} if spec.targeted else {}),
        }),
        continuation_effect=FrozenMap({
            **dict(effect),
            "_choice_actor": context.actor,
            "_stack_label": context.stack_label,
            "_bound_value": context.query.bound_value if hasattr(context.query, "bound_value") else None,
            "_options_fingerprint": gy_free_cast_options_fingerprint(options),
            "_logical_object_id": logical_id,
        }),
    )


def complete_gy_free_spell_cast_exile(continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
    """Validate the sealed cast-or-decline response and emit the atomic domain effect intent."""
    from ..semantic_choices.model import SemanticChoiceCompletion, SemanticChoiceError, intent_completion
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    effect = continuation.effect
    expected_keys = _ALLOWED_EFFECT_KEYS | set(_CONTINUATION_FIELDS)
    if set(effect) != expected_keys:
        raise SemanticChoiceError("Graveyard free-cast continuation fields changed")
    actor = effect["_choice_actor"]
    if actor not in query.active_seats:
        raise SemanticChoiceError("Graveyard free-cast actor is no longer active")
    raw_instruction = {key: effect[key] for key in _ALLOWED_EFFECT_KEYS}
    try:
        spec = parse_gy_free_spell_cast_exile_effect(raw_instruction, resolved=True, expected_player=actor)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc

    options = tuple(query.authorized_cast_options())
    if gy_free_cast_options_fingerprint(options) != effect["_options_fingerprint"]:
        raise SemanticChoiceError("Graveyard free-cast options changed")
    choice = response.get("choice")
    if choice == "decline":
        return SemanticChoiceCompletion()
    cast_payload = response.get("cast", {})
    if choice != "cast" or not options or not isinstance(cast_payload, Mapping):
        raise SemanticChoiceError("Select a current graveyard free-cast action or decline")
    submitted = {
        **cast_payload,
        **{k: v for k, v in response.items() if k not in {"action", "cast", "choice"}},
    }
    if "x" in submitted and (type(submitted["x"]) is not int or submitted["x"] != 0):
        raise SemanticChoiceError("Casting without paying mana cost requires X=0")
    if spec.targeted:
        selected_card = effect["card"]
    else:
        matches = [
            row
            for row in options
            if submitted.get("cost_option") in (None, row["id"])
            and submitted.get("card") in (None, row["card"])
            and submitted.get("face") in (None, row["face"])
        ]
        if len(matches) != 1:
            raise SemanticChoiceError("Select exactly one currently offered graveyard spell")
        selected_card = matches[0]["card"]
    return intent_completion(
        intent=DomainEffectIntent(
            actor=actor,
            operation=OPERATION,
            effect={
                **thaw_value(raw_instruction),
                "card": selected_card,
                "bound_value": effect["_bound_value"],
                "response": thaw_value(submitted),
            },
            reason=effect["_stack_label"],
        ),
    )


def prepare_optional_x_gy_free_cast_payment(effect: Mapping[str, Any], context: Any) -> Any:
    """Offer the optional {X} payment for the reflexive graveyard free-cast variant."""
    from ..semantic_choices.model import (
        OptionalVariableManaChoice,
        SemanticChoiceError,
        requested_preparation,
    )

    raw = {key: value for key, value in effect.items() if key not in _PAYMENT_CONTINUATION_FIELDS}
    try:
        parse_reflexive_paid_x_gy_free_cast_effect(raw, expected_player="$controller")
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    if context.actor != context.stack_controller or context.actor not in context.query.active_seats:
        raise SemanticChoiceError("Optional {X} payment requires its resolving controller")
    payable_x = effect.get("_payable_x")
    if type(payable_x) is not int or payable_x < 0:
        raise SemanticChoiceError("Optional {X} payment lacks its sealed payable generic mana bound")
    return requested_preparation(
        prompt="You may pay {X}. When you do, you may cast target instant or sorcery card with mana value X from a graveyard without paying its mana cost.",
        choice=OptionalVariableManaChoice(payable_x),
        public_context=FrozenMap({"stack": context.stack_ref, "payment_kind": "mana"}),
        continuation_effect=FrozenMap({
            **dict(raw),
            "_choice_actor": context.actor,
            "_stack_label": context.stack_label,
            "_parent_stack_ref": context.stack_ref,
            "_payable_x": payable_x,
        }),
    )


def complete_optional_x_gy_free_cast_payment(continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
    """Validate the optional {X} response (X=0 legal; decline skips reflexive trigger)."""
    from ..reflexive_trigger_model import QueueReflexiveTriggerIntent
    from ..semantic_choices.model import SemanticChoiceCompletion, SemanticChoiceError
    from ..semantic_runtime.intents import PayManaCostIntent

    effect = continuation.effect
    if set(effect) != _ALLOWED_PAYMENT_KEYS | set(_PAYMENT_CONTINUATION_FIELDS):
        raise SemanticChoiceError("Optional {X} payment continuation fields changed")
    actor = effect["_choice_actor"]
    if actor not in query.active_seats or effect["_parent_stack_ref"] != continuation.stack_ref:
        raise SemanticChoiceError("Optional {X} payment lost its resolving frame or controller")
    raw = {key: effect[key] for key in _ALLOWED_PAYMENT_KEYS}
    try:
        spec = parse_reflexive_paid_x_gy_free_cast_effect(raw, expected_player="$controller")
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    bound = effect["_payable_x"]
    if type(bound) is not int or bound < 0:
        raise SemanticChoiceError("Optional {X} payment lost its sealed payable mana bound")
    pay, amount = response.get("pay"), response.get("x")
    if type(pay) is not bool:
        raise SemanticChoiceError("Choose whether to pay the optional {X} mana cost")
    if not pay:
        if amount is not None and (type(amount) is not int or amount != 0):
            raise SemanticChoiceError("Declining the optional {X} payment cannot supply a positive X")
        return SemanticChoiceCompletion()
    if type(amount) is not int or not 0 <= amount <= bound:
        raise SemanticChoiceError("Choose a payable nonnegative integer X")
    requirements = FrozenMap({"GENERIC": amount})
    payment = (
        (
            PayManaCostIntent(
                actor=actor,
                player=actor,
                requirements=requirements,
                reason=effect["_stack_label"],
                event_code="optional_cost.paid",
                message=f"{actor} paid {{{amount}}} for reflexive graveyard cast.",
                details=FrozenMap({"cost": requirements, "stack": continuation.stack_ref}),
            ),
        )
        if amount > 0
        else ()
    )
    consequence = reflexive_paid_x_child(owner_relation=spec.owner_relation)
    return SemanticChoiceCompletion(
        intents=(
            *payment,
            QueueReflexiveTriggerIntent(
                controller=actor,
                parent_stack_ref=continuation.stack_ref,
                program=FrozenMap(consequence.to_dict()),
                paid_mana=amount,
                payment_receipts=QueueReflexiveTriggerIntent.entrant_receipts(continuation.stack_ref),
            ),
        )
    )


__all__ = [
    "ALLOWED_OWNER_RELATIONS",
    "ALLOWED_SPELL_TYPES",
    "CAPABILITY",
    "FIELD",
    "GyFreeSpellCastExileResult",
    "GyFreeSpellCastExileSpec",
    "MECHANIC",
    "OPERATION",
    "OptionalXGyFreeCastPaymentResult",
    "PAID_X_CONTEXT_FIELD",
    "PAID_X_TOKEN",
    "PAYMENT_FIELD",
    "PAYMENT_OPERATION",
    "PAYMENT_VERSION",
    "REFLEXIVE_X_CAPABILITY",
    "REFLEXIVE_X_DEPENDENCIES",
    "REFLEXIVE_X_MECHANIC",
    "REFLEXIVE_X_TEMPLATE",
    "SPEC_FIELD",
    "SUBTYPE_BOUND_CAPABILITY",
    "SUBTYPE_BOUND_DEPENDENCIES",
    "SUBTYPE_BOUND_MECHANIC",
    "SUBTYPE_BOUND_TEMPLATE",
    "VERSION",
    "attach_gy_free_cast_exile_rider",
    "bind_paid_x_target_schema",
    "commit_gy_free_spell_cast_exile",
    "complete_gy_free_spell_cast_exile",
    "complete_optional_x_gy_free_cast_payment",
    "count_controlled_subtype",
    "eligible_exact_mv_graveyard_targets",
    "eligible_gy_free_cast_options",
    "gy_free_cast_options_fingerprint",
    "gy_free_spell_cast_exile_node_capabilities",
    "gy_free_spell_cast_exile_runtime_dependencies",
    "is_instant_or_sorcery_type_line",
    "mana_value_matches_bound",
    "maximum_payable_generic_x",
    "owner_relation_matches",
    "paid_x_free_cast_effect",
    "paid_x_target_schema",
    "parse_gy_free_spell_cast_exile_effect",
    "parse_reflexive_paid_x_gy_free_cast_effect",
    "prepare_gy_free_spell_cast_exile",
    "prepare_optional_x_gy_free_cast_payment",
    "reflexive_paid_x_child",
    "reflexive_paid_x_payment_effect",
    "resolve_gy_free_spell_cast_exile",
    "resolve_optional_x_gy_free_cast_payment",
    "subtype_count_free_cast_effect",
    "uses_reflexive_paid_x_gy_free_cast",
]
