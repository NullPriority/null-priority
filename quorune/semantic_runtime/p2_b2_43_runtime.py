"""Stage B runtime handlers, binders, intents, and helpers for P2 Bundles ``p2-b2-43`` & ``p2-b2-44`` (``p2-sb-55``).

Covers 2 single-card bundles:
1. Bygone Marvels (``494dc919-e429-491b-b19b-5037499e2dd6``, ``{G}{G}``, Sorcery)
   - Descend 8 — When you cast this spell, if there are eight or more permanent cards
     in your graveyard, copy this spell twice. You may choose new targets for the copies.
   - Return target permanent card from your graveyard to your hand. Exile Bygone Marvels.
   (CR 207.2c, 603.4 intervening "if", 608.2b target revalidation, 608.2n, 707.10/707.10c;
    Scryfall 2023-11-10: intervening "if" checked at trigger and resolution; if the
    original spell is countered in response to its cast trigger, still copy twice via LKI.)
2. Adipose Offspring (``1e21e57e-3bc9-41a8-9746-57b583a5ad63``, ``{3}{W}``, Creature — Alien, 2/2)
   - Emerge {5}{W} (CR 702.119a/b/c: sacrifice a creature and pay {5}{W} reduced by
     its mana value; generic mana reduced only, {W} never reduced.)
   - When this creature enters, create a 2/2 white Alien creature token. If this
     creature's emerge cost was paid, instead create X of those tokens, where X is
     the sacrificed creature's toughness.
   (CR 111.1, 111.4, 111.7, 400.7, 601.2b/f/h, 603.3, 608.2c, 702.119.)
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from ..emerge_model import FixedManaEmergeSpec
from ..model import CardInstance, StackItem
from ..replacement.immutable import FrozenMap
from ..rules.p2_common import PERMANENT_TYPES, is_permanent_type_line
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

# ---------------------------------------------------------------------------
# Card & capability metadata
# ---------------------------------------------------------------------------

BYGONE_NAME = "Bygone Marvels"
BYGONE_ORACLE_ID = "494dc919-e429-491b-b19b-5037499e2dd6"
BYGONE_DESCEND_COPY_OP = "p2_b2_43_bygone_marvels_descend_copy"
BYGONE_DESCEND_COPY_HANDLER_ID = "choice.p2-b2-43.bygone-marvels-copy-targets.v1"
BYGONE_DESCEND_COPY_CAPABILITY = "trigger.cast.descend_copy_spell_twice"
BYGONE_DESCEND_COPY_TEMPLATE_ID = "p2-b2-43-bygone-marvels-descend-copy-v1"
BYGONE_DESCEND_COPY_DEPS: tuple[str, ...] = (
    "card.return.own_graveyard_to_owner_hand",
    "target.revalidate_resolution",
    "zone.exile.resolving_spell",
)
BYGONE_DESCEND_THRESHOLD = 8

ADIPOSE_NAME = "Adipose Offspring"
ADIPOSE_ORACLE_ID = "1e21e57e-3bc9-41a8-9746-57b583a5ad63"
ADIPOSE_ETB_OP = "p2_b2_43_adipose_offspring_etb"
ADIPOSE_ETB_HANDLER_ID = "trigger.p2-b2-43.adipose-offspring-etb.v1"
ADIPOSE_ETB_CAPABILITY = "trigger.etb.adipose_offspring_alien_tokens"
ADIPOSE_ETB_TEMPLATE_ID = "p2-b2-43-adipose-offspring-etb-v1"
ADIPOSE_ETB_DEPS: tuple[str, ...] = (
    "casting.alternative_cost.emerge_fixed_mana",
    "token.creation.fixed_definition",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
ADIPOSE_EMERGE_SPEC = FixedManaEmergeSpec(
    instance_id="front:emerge:line:1",
    requirements=FrozenMap({
        "GENERIC": 5,
        "W": 1,
        "U": 0,
        "B": 0,
        "R": 0,
        "G": 0,
        "C": 0,
    }),
)
_POOL_PAYMENT_ORDER: tuple[str, ...] = ("C", "W", "U", "B", "R", "G")

P2_B2_43_OPS = frozenset({
    BYGONE_DESCEND_COPY_OP,
    ADIPOSE_ETB_OP,
})

P2_B2_43_CAPABILITIES: tuple[str, ...] = (
    BYGONE_DESCEND_COPY_CAPABILITY,
    ADIPOSE_ETB_CAPABILITY,
)

P2_B2_43_ORACLE_IDS: dict[str, str] = {
    BYGONE_NAME: BYGONE_ORACLE_ID,
    ADIPOSE_NAME: ADIPOSE_ORACLE_ID,
}


# ---------------------------------------------------------------------------
# Internal helpers (aligned to real quorune.model.GameState / CardInstance)
# ---------------------------------------------------------------------------

def _card_record(card_db: Any, card: Any) -> Any | None:
    if card_db is None:
        return None
    oid = getattr(card, "oracle_id", None)
    if not oid:
        return None
    try:
        return card_db.by_oracle_id(oid)
    except Exception:
        return None


def _card_type_line(card: Any, card_db: Any = None) -> str:
    rec = _card_record(card_db, card)
    if rec is not None and getattr(rec, "type_line", None):
        return str(rec.type_line)
    ann = getattr(card, "annotations", None) or {}
    if isinstance(ann, Mapping) and ann.get("type_line"):
        return str(ann["type_line"])
    return str(getattr(card, "type_line", "") or "")


def _card_is_permanent_card(card: Any, card_db: Any = None) -> bool:
    type_line = _card_type_line(card, card_db)
    if type_line:
        if is_permanent_type_line(type_line):
            return True
        parsed = type_parts(type_line)
        if any(t.casefold() in PERMANENT_TYPES for t in parsed[0]):
            return True
    raw_types = getattr(card, "types", None)
    if raw_types:
        tokens = {str(t).strip().casefold() for t in raw_types if str(t).strip()}
        if tokens & PERMANENT_TYPES:
            return True
    return False


def _card_is_creature(card: Any, card_db: Any = None) -> bool:
    type_line = _card_type_line(card, card_db)
    if type_line:
        parsed = type_parts(type_line)
        if "creature" in {t.casefold() for t in parsed[0]}:
            return True
    raw_types = getattr(card, "types", None)
    if raw_types and "creature" in {str(t).strip().casefold() for t in raw_types}:
        return True
    return False


def _card_mana_value(card: Any, card_db: Any = None) -> int:
    rec = _card_record(card_db, card)
    if rec is not None:
        mv = getattr(rec, "mana_value", None)
        if isinstance(mv, (int, float)) and not isinstance(mv, bool):
            return max(0, int(mv))
    ann = getattr(card, "annotations", None) or {}
    if isinstance(ann, Mapping) and isinstance(ann.get("mana_value"), (int, float)):
        return max(0, int(ann["mana_value"]))
    return 0


def _card_toughness(card: Any, card_db: Any = None) -> int:
    ann = getattr(card, "annotations", None) or {}
    if isinstance(ann, Mapping) and "toughness_override" in ann:
        try:
            return int(ann["toughness_override"])
        except (TypeError, ValueError):
            pass
    rec = _card_record(card_db, card)
    if rec is not None:
        raw = getattr(rec, "toughness", None)
        if isinstance(raw, int) and not isinstance(raw, bool):
            return raw
        if isinstance(raw, str):
            try:
                return int(raw.strip())
            except ValueError:
                return 0
    return 0


def _find_card_by_ref_or_id(state: Any, token: str) -> CardInstance | None:
    if not token:
        return None
    card = state.cards.get(token)
    if card is not None:
        return card
    for c in state.cards.values():
        if c.ref == token:
            return c
    return None


def _player_zone_list(state: Any, seat: str, zone: str) -> list[str]:
    player = state.players.get(seat)
    if player is None:
        return []
    zones = getattr(player, "zones", None)
    if isinstance(zones, dict):
        return zones.setdefault(zone, [])
    return []


def _player_graveyard_cards(state: Any, seat: str) -> tuple[CardInstance, ...]:
    cards: list[CardInstance] = []
    for oid in tuple(_player_zone_list(state, seat, "graveyard")):
        card = state.cards.get(oid)
        if card is not None:
            cards.append(card)
    return tuple(cards)


def _sink_card_db(sink: Any) -> Any | None:
    return getattr(sink, "card_db", None)


# ---------------------------------------------------------------------------
# Public Bygone Marvels helpers
# ---------------------------------------------------------------------------

def bygone_marvels_permanent_cards_in_graveyard(
    state: Any,
    seat: str,
    *,
    card_db: Any = None,
) -> tuple[CardInstance, ...]:
    """Return permanent cards currently in ``seat``'s graveyard."""
    return tuple(c for c in _player_graveyard_cards(state, seat) if _card_is_permanent_card(c, card_db))


def bygone_marvels_descend_8_met(
    state: Any,
    seat: str,
    *,
    card_db: Any = None,
) -> bool:
    """Return True iff ``seat`` has 8 or more permanent cards in their graveyard."""
    return len(bygone_marvels_permanent_cards_in_graveyard(state, seat, card_db=card_db)) >= BYGONE_DESCEND_THRESHOLD


def is_legal_bygone_marvels_target(
    state: Any,
    controller: str,
    target_ref_or_id: str,
    *,
    card_db: Any = None,
) -> bool:
    """Return True iff ``target_ref_or_id`` is a permanent card in ``controller``'s graveyard."""
    card = _find_card_by_ref_or_id(state, target_ref_or_id)
    if card is None:
        return False
    gy = _player_zone_list(state, controller, "graveyard")
    if card.object_id not in gy:
        return False
    return card.owner == controller and _card_is_permanent_card(card, card_db)


def resolve_bygone_marvels_spell_item(sink: Any, item: StackItem) -> dict[str, Any]:
    """Resolve Bygone Marvels (or a copy of it) with CR 608.2b target revalidation.

    - Legal target: return target permanent card from controller's graveyard to owner's hand;
      if original spell, exile it; if a copy, it ceases to exist on the stack.
    - Illegal target (fizzle): move original spell to owner's graveyard (NOT exile);
      if a copy, it ceases to exist.
    """
    state = sink.state
    card_db = _sink_card_db(sink)
    controller = item.controller
    is_copy = bool((item.context or {}).get("is_copy", False))
    target_token = str(item.targets[0]) if item.targets else ""

    if target_token and is_legal_bygone_marvels_target(state, controller, target_token, card_db=card_db):
        target_card = _find_card_by_ref_or_id(state, target_token)
        assert target_card is not None
        owner = target_card.owner
        gy = _player_zone_list(state, owner, "graveyard")
        if target_card.object_id in gy:
            gy.remove(target_card.object_id)
        hand = _player_zone_list(state, owner, "hand")
        hand.append(target_card.object_id)
        target_card.zone = "hand"
        target_card.controller = owner
        target_card.zone_change_counter = int(target_card.zone_change_counter) + 1

        destination = "ceased_to_exist"
        if not is_copy and item.card_object_id:
            spell_card = state.cards.get(item.card_object_id)
            if spell_card is not None:
                stack_zone = _player_zone_list(state, spell_card.owner, "stack")
                if spell_card.object_id in stack_zone:
                    stack_zone.remove(spell_card.object_id)
                _player_zone_list(state, spell_card.owner, "exile").append(spell_card.object_id)
                spell_card.zone = "exile"
                spell_card.zone_change_counter = int(spell_card.zone_change_counter) + 1
                destination = "exile"

        if item in state.stack:
            state.stack.remove(item)
        sink._log(
            controller,
            "bygone_marvels.resolved",
            f"Bygone Marvels returned {target_card.printed_name} to {owner}'s hand ({destination}).",
            {
                "stack_ref": item.ref,
                "target": target_card.ref,
                "is_copy": is_copy,
                "destination": destination,
            },
            importance=1,
            changed_objects=[target_card.ref],
        )
        return {
            "resolved": True,
            "fizzled": False,
            "is_copy": is_copy,
            "returned": target_card.object_id,
            "destination": destination,
        }

    # CR 608.2b: illegal target — fizzles. Original goes to graveyard, NOT exile.
    destination = "ceased_to_exist"
    if not is_copy and item.card_object_id:
        spell_card = state.cards.get(item.card_object_id)
        if spell_card is not None:
            stack_zone = _player_zone_list(state, spell_card.owner, "stack")
            if spell_card.object_id in stack_zone:
                stack_zone.remove(spell_card.object_id)
            _player_zone_list(state, spell_card.owner, "graveyard").append(spell_card.object_id)
            spell_card.zone = "graveyard"
            spell_card.zone_change_counter = int(spell_card.zone_change_counter) + 1
            destination = "graveyard"
    if item in state.stack:
        state.stack.remove(item)
    sink._log(
        controller,
        "bygone_marvels.fizzled",
        f"Bygone Marvels fizzled because target {target_token!r} is no longer legal ({destination}).",
        {
            "stack_ref": item.ref,
            "target": target_token,
            "is_copy": is_copy,
            "destination": destination,
        },
        importance=1,
    )
    return {
        "resolved": False,
        "fizzled": True,
        "is_copy": is_copy,
        "returned": None,
        "destination": destination,
    }


# ---------------------------------------------------------------------------
# Public Adipose Offspring helpers
# ---------------------------------------------------------------------------

def adipose_offspring_emerge_cost(
    state: Any,
    controller: str,
    sacrifice_ref_or_id: str,
    *,
    card_db: Any = None,
) -> dict[str, int]:
    """Compute the fixed Emerge {5}{W} total cost reduced by ``sacrifice_ref_or_id``'s mana value.

    Generic mana is reduced (floor 0); ``{W}`` is never reduced (CR 702.119a).
    """
    card = _find_card_by_ref_or_id(state, sacrifice_ref_or_id)
    if (
        card is None
        or card.zone != "battlefield"
        or card.controller != controller
        or card.phased_out
        or not _card_is_creature(card, card_db)
    ):
        raise ValueError(
            f"Emerge sacrifice must be a creature controlled by {controller}: {sacrifice_ref_or_id!r}"
        )
    return ADIPOSE_EMERGE_SPEC.reduce_total(ADIPOSE_EMERGE_SPEC.requirements, _card_mana_value(card, card_db))


def _can_pay_mana_cost(pool: Mapping[str, int], cost: Mapping[str, int]) -> bool:
    remaining = {k: int(pool.get(k, 0)) for k in _POOL_PAYMENT_ORDER}
    for color in _POOL_PAYMENT_ORDER:
        needed = int(cost.get(color, 0))
        if remaining[color] < needed:
            return False
        remaining[color] -= needed
    generic_needed = int(cost.get("GENERIC", 0))
    return sum(remaining.values()) >= generic_needed


def _deduct_mana_cost(pool: dict[str, int], cost: Mapping[str, int]) -> None:
    if not _can_pay_mana_cost(pool, cost):
        raise ValueError(f"Insufficient mana to pay emerge cost {dict(cost)} from pool {dict(pool)}")
    for color in _POOL_PAYMENT_ORDER:
        needed = int(cost.get(color, 0))
        if needed:
            pool[color] = int(pool.get(color, 0)) - needed
    generic_needed = int(cost.get("GENERIC", 0))
    for color in _POOL_PAYMENT_ORDER:
        if generic_needed <= 0:
            break
        avail = int(pool.get(color, 0))
        if avail > 0:
            take = min(avail, generic_needed)
            pool[color] = avail - take
            generic_needed -= take


def pay_adipose_offspring_emerge_cost(
    engine: Any,
    controller: str,
    *,
    card_ref: str,
    sacrifice_ref: str,
) -> dict[str, Any]:
    """Cast Adipose Offspring using Emerge {5}{W} by sacrificing ``sacrifice_ref``.

    Records LKI sacrificed toughness and mana value in the cast spell context so
    when Adipose Offspring enters the battlefield its ETB trigger creates X
    2/2 white Alien creature tokens instead of 1.
    """
    state = engine.state
    card_db = _sink_card_db(engine)
    player = state.players.get(controller)
    if player is None:
        raise ValueError(f"Unknown seat: {controller!r}")
    spell_card = _find_card_by_ref_or_id(state, card_ref)
    hand = _player_zone_list(state, controller, "hand")
    if spell_card is None or spell_card.object_id not in hand:
        raise ValueError(f"Adipose Offspring card {card_ref!r} must be in {controller}'s hand")
    if spell_card.printed_name != ADIPOSE_NAME:
        raise ValueError(f"Expected {ADIPOSE_NAME}, got {spell_card.printed_name!r}")

    cost = adipose_offspring_emerge_cost(state, controller, sacrifice_ref, card_db=card_db)
    _deduct_mana_cost(player.mana_pool, cost)

    sac_card = _find_card_by_ref_or_id(state, sacrifice_ref)
    assert sac_card is not None
    sac_mv = _card_mana_value(sac_card, card_db)
    sac_toughness = _card_toughness(sac_card, card_db)

    # Move sacrificed creature from battlefield to owner's graveyard (CR 601.2h).
    bf = _player_zone_list(state, sac_card.controller, "battlefield")
    if sac_card.object_id in bf:
        bf.remove(sac_card.object_id)
    sac_card.zone = "graveyard"
    sac_card.controller = sac_card.owner
    sac_card.zone_change_counter = int(sac_card.zone_change_counter) + 1
    _player_zone_list(state, sac_card.owner, "graveyard").append(sac_card.object_id)

    # Move Adipose Offspring from hand onto the stack with emerge provenance.
    hand.remove(spell_card.object_id)
    spell_card.zone = "stack"
    spell_card.controller = controller
    spell_card.zone_change_counter = int(spell_card.zone_change_counter) + 1
    _player_zone_list(state, controller, "stack").append(spell_card.object_id)
    stack_id = f"stack-{len(state.stack) + 1}-{spell_card.ref}"
    stack_item = StackItem(
        stack_id=stack_id,
        ref=stack_id,
        kind="spell",
        controller=controller,
        label=ADIPOSE_NAME,
        card_object_id=spell_card.object_id,
        source_object_id=spell_card.object_id,
        context={
            "emerge_paid": True,
            "emerge_sacrificed_ref": sac_card.ref,
            "emerge_sacrificed_mana_value": sac_mv,
            "emerge_sacrificed_toughness": sac_toughness,
            "emerge_cost_paid": dict(cost),
        },
    )
    state.stack.append(stack_item)
    engine._log(
        controller,
        "adipose_offspring.emerge_cast",
        f"{controller} cast Adipose Offspring via Emerge sacrificing {sac_card.printed_name} (toughness {sac_toughness}).",
        {
            "card_ref": spell_card.ref,
            "stack_ref": stack_id,
            "sacrificed_ref": sac_card.ref,
            "sacrificed_mana_value": sac_mv,
            "sacrificed_toughness": sac_toughness,
            "cost_paid": dict(cost),
        },
        importance=1,
        changed_objects=[spell_card.ref, sac_card.ref],
    )
    return {
        "stack_ref": stack_id,
        "sacrificed_ref": sac_card.ref,
        "sacrificed_mana_value": sac_mv,
        "sacrificed_toughness": sac_toughness,
        "cost_paid": dict(cost),
    }


def resolve_adipose_offspring_spell_item(sink: Any, item: StackItem) -> CardInstance | None:
    """Resolve an Adipose Offspring spell onto the battlefield preserving emerge provenance."""
    state = sink.state
    if not item.card_object_id:
        return None
    card = state.cards.get(item.card_object_id)
    if card is None:
        return None
    ctx = dict(item.context or {})
    stack_zone = _player_zone_list(state, card.owner, "stack")
    if card.object_id in stack_zone:
        stack_zone.remove(card.object_id)
    card.zone = "battlefield"
    card.controller = item.controller
    card.zone_change_counter = int(card.zone_change_counter) + 1
    _player_zone_list(state, item.controller, "battlefield").append(card.object_id)
    if ctx.get("emerge_paid"):
        card.annotations["emerge_paid"] = True
        card.annotations["emerge_sacrificed_toughness"] = int(ctx.get("emerge_sacrificed_toughness", 0))
    if item in state.stack:
        state.stack.remove(item)
    return card


def _parse_emerge_provenance(source_card: Any, stack_item: StackItem | None) -> tuple[bool, int]:
    """Return ``(emerge_paid, sacrificed_toughness)`` from stack context or card annotations."""
    if stack_item is not None and isinstance(stack_item.context, Mapping):
        if stack_item.context.get("emerge_paid"):
            return True, int(stack_item.context.get("emerge_sacrificed_toughness", 0))
    if source_card is not None:
        ann = getattr(source_card, "annotations", None) or {}
        if isinstance(ann, Mapping) and ann.get("emerge_paid"):
            return True, int(ann.get("emerge_sacrificed_toughness", 0))
    return False, 0


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BygoneMarvelsDescendCopyIntent:
    actor: str
    stack_ref: str
    source_stack_ref: str
    original_targets: tuple[str, ...]
    copy_targets: tuple[str, ...]
    original_oracle_id: str = BYGONE_ORACLE_ID
    original_card_name: str = BYGONE_NAME
    reason: str = BYGONE_NAME


@dataclass(frozen=True, slots=True)
class AdiposeOffspringEtbIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    emerge_paid: bool
    sacrificed_toughness: int
    reason: str = ADIPOSE_NAME


P2_B2_43_INTENT_TYPES = (
    BygoneMarvelsDescendCopyIntent,
    AdiposeOffspringEtbIntent,
)


# ---------------------------------------------------------------------------
# Semantic runtime handlers
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BygoneMarvelsDescendCopyHandler:
    operation: str = BYGONE_DESCEND_COPY_OP
    handler_id: str = "trigger.p2-b2-43.bygone-marvels-descend-copy.v1"
    schema_version: int = 1
    family: str = "trigger.cast.descend_copy_spell_twice"
    event: str = "spell.cast"
    rule_references: tuple[str, ...] = ("207.2c", "603.4", "608.2b", "608.2n", "707.10", "707.10c")
    capability_dependencies: tuple[str, ...] = BYGONE_DESCEND_COPY_DEPS

    def validate(self, descriptor: Mapping[str, Any]) -> None:
        if descriptor.get("op") != self.operation or descriptor.get("player") != "$controller":
            raise SemanticNodeError("Bygone Marvels descend copy effect is malformed")

    def lower(self, descriptor: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        self.validate(descriptor)
        return IntentPlan((), reason=BYGONE_NAME)


@dataclass(frozen=True, slots=True)
class AdiposeOffspringEtbHandler:
    operation: str = ADIPOSE_ETB_OP
    handler_id: str = ADIPOSE_ETB_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.etb.adipose_offspring_alien_tokens"
    event: str = "permanent.enter.self"
    rule_references: tuple[str, ...] = ("111.1", "111.4", "111.7", "400.7", "603.3", "608.2c", "702.119")
    capability_dependencies: tuple[str, ...] = ADIPOSE_ETB_DEPS

    def validate(self, descriptor: Mapping[str, Any]) -> None:
        if descriptor.get("op") != self.operation or descriptor.get("player") != "$controller":
            raise SemanticNodeError("Adipose Offspring ETB effect is malformed")

    def lower(self, descriptor: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        self.validate(descriptor)
        controller = str(descriptor.get("controller") or getattr(context, "actor", "") or "")
        stack_ref = str(descriptor.get("stack_ref") or getattr(context, "stack_ref", "") or "")
        source_object_id = str(descriptor.get("source_object_id") or "")
        emerge_paid = bool(descriptor.get("emerge_paid", False))
        sac_toughness = int(descriptor.get("sacrificed_toughness", 0))
        if not controller:
            return IntentPlan((), reason=ADIPOSE_NAME)
        return IntentPlan(
            (
                AdiposeOffspringEtbIntent(
                    actor=controller,
                    stack_ref=stack_ref,
                    source_object_id=source_object_id,
                    emerge_paid=emerge_paid,
                    sacrificed_toughness=sac_toughness,
                    reason=ADIPOSE_NAME,
                ),
            ),
            reason=ADIPOSE_NAME,
        )


P2_B2_43_HANDLERS = (
    BygoneMarvelsDescendCopyHandler(),
    AdiposeOffspringEtbHandler(),
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b2_43_effect(host: Any, item: StackItem, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    ctx = dict(item.context or {})
    if op == BYGONE_DESCEND_COPY_OP:
        return {
            **dict(raw_effect),
            "controller": item.controller,
            "stack_ref": item.ref,
            "source_stack_ref": str(ctx.get("source_stack_ref") or ""),
            "original_targets": tuple(str(t) for t in (ctx.get("original_targets") or item.targets or ())),
            "original_oracle_id": str(ctx.get("original_oracle_id") or BYGONE_ORACLE_ID),
            "original_card_name": str(ctx.get("original_card_name") or BYGONE_NAME),
        }
    if op == ADIPOSE_ETB_OP:
        source_obj_id = str(item.source_object_id or ctx.get("source_object_id") or "")
        source_card = host.state.cards.get(source_obj_id) if source_obj_id else None
        emerge_paid, sac_toughness = _parse_emerge_provenance(source_card, item)
        return {
            **dict(raw_effect),
            "controller": item.controller,
            "stack_ref": item.ref,
            "source_object_id": source_obj_id,
            "emerge_paid": emerge_paid,
            "sacrificed_toughness": sac_toughness,
        }
    return None


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def execute_p2_b2_43_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, BygoneMarvelsDescendCopyIntent):
        return intent.actor, _execute_bygone_marvels_descend_copy(sink, intent)
    if isinstance(intent, AdiposeOffspringEtbIntent):
        return intent.actor, _execute_adipose_offspring_etb(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b2_43 intent: {type(intent).__name__}")


def _execute_bygone_marvels_descend_copy(sink: Any, intent: BygoneMarvelsDescendCopyIntent) -> dict[str, Any]:
    state = sink.state
    card_db = _sink_card_db(sink)
    # CR 603.4: re-check intervening "if" clause on resolution.
    if not bygone_marvels_descend_8_met(state, intent.actor, card_db=card_db):
        sink._log(
            intent.actor,
            "bygone_marvels.descend_failed",
            "Bygone Marvels descend 8 trigger did not resolve (fewer than 8 permanent cards in graveyard).",
            {
                "stack_ref": intent.stack_ref,
                "permanent_count": len(
                    bygone_marvels_permanent_cards_in_graveyard(state, intent.actor, card_db=card_db)
                ),
            },
            importance=1,
        )
        return {"copied": 0, "copy_refs": (), "reason": "descend_8_not_met"}

    # Locate original spell if still on the stack, else use LKI snapshot (Scryfall 2023-11-10).
    orig_item = next(
        (s for s in state.stack if s.ref == intent.source_stack_ref),
        None,
    )
    fallback_targets = tuple(str(t) for t in (orig_item.targets if orig_item else intent.original_targets))
    default_target = fallback_targets[0] if fallback_targets else ""
    label = orig_item.label if orig_item else intent.original_card_name
    semantic_key = orig_item.semantic_key if orig_item else None

    chosen = list(intent.copy_targets)
    while len(chosen) < 2:
        chosen.append(default_target)
    chosen = chosen[:2]

    copy_refs: list[str] = []
    for idx, target_ref in enumerate(chosen, start=1):
        effective_target = target_ref or default_target
        copy_id = f"copy-{intent.stack_ref}-{idx}"
        copy_item = StackItem(
            stack_id=copy_id,
            ref=copy_id,
            kind="spell",
            controller=intent.actor,
            label=f"{label} (copy {idx})",
            card_object_id=None,
            source_object_id=orig_item.source_object_id if orig_item else None,
            semantic_key=semantic_key,
            targets=[effective_target] if effective_target else [],
            context={
                "is_copy": True,
                "copy_of": intent.source_stack_ref,
                "oracle_id": intent.original_oracle_id,
                "card_name": label,
            },
        )
        state.stack.append(copy_item)
        copy_refs.append(copy_id)

    sink._log(
        intent.actor,
        "bygone_marvels.copied_twice",
        f"Bygone Marvels copied twice onto the stack ({len(copy_refs)} copies).",
        {
            "stack_ref": intent.stack_ref,
            "source_stack_ref": intent.source_stack_ref,
            "original_still_on_stack": orig_item is not None,
            "copy_refs": copy_refs,
            "copy_targets": chosen,
        },
        importance=1,
    )
    return {
        "copied": len(copy_refs),
        "copy_refs": tuple(copy_refs),
        "copy_targets": tuple(chosen),
        "original_still_on_stack": orig_item is not None,
    }


def _execute_adipose_offspring_etb(sink: Any, intent: AdiposeOffspringEtbIntent) -> dict[str, Any]:
    from ..token_creation import create_distributed_tokens

    token_count = max(0, int(intent.sacrificed_toughness)) if intent.emerge_paid else 1
    if token_count <= 0:
        sink._log(
            intent.actor,
            "adipose_offspring.etb_tokens",
            "Adipose Offspring created 0 Alien tokens (emerge sacrificed toughness <= 0).",
            {
                "stack_ref": intent.stack_ref,
                "emerge_paid": intent.emerge_paid,
                "sacrificed_toughness": intent.sacrificed_toughness,
                "token_count": 0,
            },
            importance=1,
        )
        return {
            "token_count": 0,
            "token_refs": (),
            "emerge_paid": intent.emerge_paid,
        }

    token_spec = {
        "name": "Alien",
        "quantity": token_count,
        "characteristics": {
            "type_line": "Token Creature — Alien",
            "colors": ["W"],
            "power": "2",
            "toughness": "2",
        },
    }
    created = create_distributed_tokens(
        sink,
        (intent.actor,),
        token=token_spec,
        stack_ref=f"{intent.stack_ref}:adipose-etb",
        reason=intent.reason,
        creator_quantities=(token_count,),
    )
    sink._log(
        intent.actor,
        "adipose_offspring.etb_tokens",
        f"Adipose Offspring created {len(created)} 2/2 white Alien creature token(s).",
        {
            "stack_ref": intent.stack_ref,
            "emerge_paid": intent.emerge_paid,
            "sacrificed_toughness": intent.sacrificed_toughness,
            "token_count": len(created),
            "token_refs": list(created),
        },
        importance=1,
        changed_objects=list(created),
    )
    return {
        "token_count": len(created),
        "token_refs": tuple(created),
        "emerge_paid": intent.emerge_paid,
    }


__all__ = [
    "ADIPOSE_EMERGE_SPEC",
    "ADIPOSE_ETB_CAPABILITY",
    "ADIPOSE_ETB_DEPS",
    "ADIPOSE_ETB_HANDLER_ID",
    "ADIPOSE_ETB_OP",
    "ADIPOSE_ETB_TEMPLATE_ID",
    "ADIPOSE_NAME",
    "ADIPOSE_ORACLE_ID",
    "AdiposeOffspringEtbHandler",
    "AdiposeOffspringEtbIntent",
    "BYGONE_DESCEND_COPY_CAPABILITY",
    "BYGONE_DESCEND_COPY_DEPS",
    "BYGONE_DESCEND_COPY_HANDLER_ID",
    "BYGONE_DESCEND_COPY_OP",
    "BYGONE_DESCEND_COPY_TEMPLATE_ID",
    "BYGONE_DESCEND_THRESHOLD",
    "BYGONE_NAME",
    "BYGONE_ORACLE_ID",
    "BygoneMarvelsDescendCopyHandler",
    "BygoneMarvelsDescendCopyIntent",
    "P2_B2_43_CAPABILITIES",
    "P2_B2_43_HANDLERS",
    "P2_B2_43_INTENT_TYPES",
    "P2_B2_43_OPS",
    "P2_B2_43_ORACLE_IDS",
    "adipose_offspring_emerge_cost",
    "bind_p2_b2_43_effect",
    "bygone_marvels_descend_8_met",
    "bygone_marvels_permanent_cards_in_graveyard",
    "execute_p2_b2_43_intent",
    "is_legal_bygone_marvels_target",
    "pay_adipose_offspring_emerge_cost",
    "resolve_adipose_offspring_spell_item",
    "resolve_bygone_marvels_spell_item",
]
