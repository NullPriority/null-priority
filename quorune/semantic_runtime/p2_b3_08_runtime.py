"""Stage B runtime handlers, binders, and intents for P2 Bundle ``p2-b3-08`` (``p2-sb-68``).

Covers 2 cards:
1. Umbra Mystic (``c0a4f47c-c7f9-4b95-aa1b-30580e4cf030``, ``{2}{W}``)
   - Static ability: Auras attached to permanents you control have umbra armor.
     (CR 702.89a, 613.1f: grants one instance of umbra armor per phased-in
     battlefield Umbra Mystic you control to each Aura attached to a permanent
     you control, even if an opponent controls the Aura.)
2. Desecrate Reality (``c9cd57f6-1f69-4ea1-9672-ca944759c7e8``, ``{7}``)
   - Spell ability 1: For each opponent, exile up to one target permanent that
     player controls with an even mana value. (Zero is even.)
     (CR 115, 202.3, 608.2b, 701.10a.)
   - Spell ability 2 (Adamant): If at least three colorless mana was spent to
     cast this spell, return a permanent card with an odd mana value from your
     graveyard to the battlefield.
     (CR 107.4e, 202.3, 608.2c; reads ``StackItem.mana_spent_counts``.)
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Card & capability metadata
# ---------------------------------------------------------------------------

UMBRA_MYSTIC_NAME = "Umbra Mystic"
UMBRA_MYSTIC_ORACLE_ID = "c0a4f47c-c7f9-4b95-aa1b-30580e4cf030"
UMBRA_MYSTIC_OP = "p2_b3_08_umbra_mystic_grant"
UMBRA_MYSTIC_CAPABILITY = "static.continuous.umbra_mystic_grant_umbra_armor"
UMBRA_MYSTIC_TEMPLATE_ID = "p2-b3-08-umbra-mystic-grant-v1"
UMBRA_MYSTIC_DEPS: tuple[str, ...] = (
    "permanent.destroy.umbra_armor",
    "ability.umbra_armor.fragment",
)

DESECRATE_REALITY_NAME = "Desecrate Reality"
DESECRATE_REALITY_ORACLE_ID = "c9cd57f6-1f69-4ea1-9672-ca944759c7e8"

DESECRATE_EXILE_OP = "p2_b3_08_desecrate_reality_exile"
DESECRATE_EXILE_HANDLER_ID = "choice.p2-b3-08.desecrate-reality-exile.v1"
DESECRATE_EXILE_CAPABILITY = "spell.resolution.desecrate_reality_even_mv_exile"
DESECRATE_EXILE_TEMPLATE_ID = "p2-b3-08-desecrate-reality-exile-v1"
DESECRATE_EXILE_DEPS: tuple[str, ...] = (
    "target.cardinality.any_number",
    "target.set.one_per_player",
    "target.revalidate_resolution",
)

DESECRATE_ADAMANT_OP = "p2_b3_08_desecrate_reality_adamant"
DESECRATE_ADAMANT_HANDLER_ID = "choice.p2-b3-08.desecrate-reality-adamant.v1"
DESECRATE_ADAMANT_CAPABILITY = "spell.resolution.desecrate_reality_adamant_return"
DESECRATE_ADAMANT_TEMPLATE_ID = "p2-b3-08-desecrate-reality-adamant-v1"
DESECRATE_ADAMANT_DEPS: tuple[str, ...] = (
    "casting.payment.mana_unit_counts",
)

P2_B3_08_OPS = frozenset({
    UMBRA_MYSTIC_OP,
    DESECRATE_EXILE_OP,
    DESECRATE_ADAMANT_OP,
})

P2_B3_08_CAPABILITIES: tuple[str, ...] = (
    UMBRA_MYSTIC_CAPABILITY,
    DESECRATE_EXILE_CAPABILITY,
    DESECRATE_ADAMANT_CAPABILITY,
)

P2_B3_08_ORACLE_IDS: dict[str, str] = {
    UMBRA_MYSTIC_NAME: UMBRA_MYSTIC_ORACLE_ID,
    DESECRATE_REALITY_NAME: DESECRATE_REALITY_ORACLE_ID,
}

PERMANENT_TYPES = frozenset({
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "land",
    "planeswalker",
})


# ---------------------------------------------------------------------------
# Umbra Mystic static ability helper (called from quorune/umbra_armor.py)
# ---------------------------------------------------------------------------

def umbra_mystic_bonus_instances(host: Any, recipient_controller: str) -> int:
    """Return how many phased-in battlefield Umbra Mystics ``recipient_controller`` controls.

    Each such Umbra Mystic grants one instance of umbra armor to every Aura
    attached to a permanent that player controls (CR 702.89a, 613.1f).
    """
    bonus = 0
    for key, card in host.state.cards.items():
        if key != card.object_id:
            continue
        if card.zone != "battlefield" or card.phased_out:
            continue
        if card.controller != recipient_controller:
            continue
        if getattr(card, "face_down", False):
            continue
        data = host._effective_card_data(card)
        name = data.get("name") or getattr(card, "printed_name", "")
        if name != UMBRA_MYSTIC_NAME:
            continue
        bonus += 1
    return bonus


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _current_resolving_item(sink: Any, stack_ref: str, actor: str, allowed_kinds: frozenset[str]) -> Any:
    for item in reversed(sink.state.stack):
        if item.ref == stack_ref:
            if item.controller != actor:
                raise SemanticNodeError("Stack item controller does not match actor")
            if item.kind not in allowed_kinds:
                raise SemanticNodeError(f"Unexpected stack item kind {item.kind!r}")
            return item
    raise SemanticNodeError(f"Resolving stack item {stack_ref!r} not found")


def _card_mana_value(host: Any, card: Any) -> int | None:
    """Return exact integer mana value of ``card``, or ``None`` if unavailable."""
    eff = host._effective_card_data(card)
    raw = eff.get("mana_value")
    if raw is None:
        raw = eff.get("cmc")
    if raw is None:
        rec = host.card_record(card) if callable(getattr(host, "card_record", None)) else None
        if rec is not None:
            raw = getattr(rec, "mana_value", None)
            if raw is None:
                raw = getattr(rec, "cmc", None)
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if raw >= 0 else None
    if isinstance(raw, float) and raw.is_integer():
        val = int(raw)
        return val if val >= 0 else None
    return None


def _is_permanent_card(host: Any, card: Any) -> bool:
    eff = host._effective_card_data(card)
    types, _, _ = host._type_parts(str(eff.get("type_line") or ""))
    return bool(PERMANENT_TYPES.intersection(t.casefold() for t in types))


def is_legal_desecrate_exile_target(host: Any, card: Any | None, actor: str, opponent: str) -> bool:
    """Return True if ``card`` is a legal Desecrate Reality exile target for ``opponent``."""
    if card is None or card.zone != "battlefield" or card.phased_out:
        return False
    if card.controller != opponent or opponent == actor:
        return False
    if opponent not in host.active_seats:
        return False
    mv = _card_mana_value(host, card)
    if mv is None or mv % 2 != 0:
        return False
    eff = host._effective_card_data(card)
    keywords = {str(k).casefold() for k in (eff.get("keywords") or ())}
    if "shroud" in keywords or "hexproof" in keywords:
        return False
    return True


def is_legal_desecrate_adamant_card(host: Any, card: Any | None, actor: str) -> bool:
    """Return True if ``card`` is a permanent card with odd mana value in ``actor``'s graveyard."""
    if card is None or card.zone != "graveyard":
        return False
    if card.owner != actor:
        return False
    if not _is_permanent_card(host, card):
        return False
    mv = _card_mana_value(host, card)
    return mv is not None and mv % 2 == 1


def colorless_mana_spent_for_item(host: Any, item: Any) -> int:
    """Return exact colorless mana spent to cast ``item`` (0 for copies / non-casts)."""
    counts = getattr(item, "mana_spent_counts", None)
    if counts is None or not getattr(item, "card_object_id", None):
        return 0
    card = host.state.cards.get(item.card_object_id)
    if card is None:
        return 0
    try:
        return int(counts.count_for(card, "C"))
    except ValueError:
        return 0


def _move_to_zone(
    sink: Any,
    card: Any,
    *,
    destination: str,
    controller: str | None = None,
    cause: str,
    actor: str,
) -> None:
    del actor
    from ..zone_transitions import ZoneTransitionOwner
    ZoneTransitionOwner(sink).move_card(
        card.object_id,
        destination,
        controller=controller,
        reason=cause,
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DesecrateRealityExileIntent:
    actor: str
    stack_ref: str
    targets: tuple[tuple[str, str, str], ...]
    reason: str = DESECRATE_REALITY_NAME


@dataclass(frozen=True, slots=True)
class DesecrateRealityAdamantReturnIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    reason: str = DESECRATE_REALITY_NAME


P2_B3_08_INTENT_TYPES = (
    DesecrateRealityExileIntent,
    DesecrateRealityAdamantReturnIntent,
)


# ---------------------------------------------------------------------------
# Occurrence binders (invoked from stack_effect_binding.py)
# ---------------------------------------------------------------------------

def bind_p2_b3_08_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == DESECRATE_EXILE_OP:
        # Short-circuit multi-step prepend_effects continuation dicts
        if "remaining_opponents" in raw_effect or "selected_targets" in raw_effect:
            return dict(raw_effect)
        return {
            "op": DESECRATE_EXILE_OP,
            "p2_b3_08_version": 1,
            "controller": item.controller,
            "stack_ref": item.ref,
        }
    if op == DESECRATE_ADAMANT_OP:
        return {
            "op": DESECRATE_ADAMANT_OP,
            "p2_b3_08_version": 1,
            "controller": item.controller,
            "stack_ref": item.ref,
            "colorless_spent": colorless_mana_spent_for_item(host, item),
        }
    return None


# ---------------------------------------------------------------------------
# Intent executors (invoked from creation_execution.py)
# ---------------------------------------------------------------------------

def execute_p2_b3_08_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, DesecrateRealityExileIntent):
        _current_resolving_item(sink, intent.stack_ref, intent.actor, frozenset({"spell"}))
        to_exile: list[Any] = []
        seen_opponents: set[str] = set()
        for opponent, target_ref, expected_logical in intent.targets:
            if opponent in seen_opponents:
                raise SemanticNodeError("Duplicate opponent in Desecrate Reality targets")
            seen_opponents.add(opponent)
            card = next(
                (c for c in sink.state.cards.values() if c.ref == target_ref),
                None,
            )
            if card is None or card.logical_object_id != expected_logical:
                continue
            if not is_legal_desecrate_exile_target(sink, card, intent.actor, opponent):
                continue
            to_exile.append(card)
        exiled_refs: list[str] = []
        if to_exile:
            from ..zone_transition_model import ZoneTransitionKind
            from ..zone_transitions import ZoneTransitionOwner
            ZoneTransitionOwner(sink).move_cards_simultaneously(
                [(card.object_id, "exile") for card in to_exile],
                reason=DESECRATE_REALITY_NAME,
                transition_kinds={card.object_id: ZoneTransitionKind.ORDINARY for card in to_exile},
                exiling_controllers={card.object_id: intent.actor for card in to_exile},
            )
            exiled_refs = [card.ref for card in to_exile]
        sink.state.log.append(
            f"{intent.actor}: {DESECRATE_REALITY_NAME} exiled {len(exiled_refs)} permanent(s)."
        )
        return intent.actor, tuple(exiled_refs)

    if isinstance(intent, DesecrateRealityAdamantReturnIntent):
        item = _current_resolving_item(sink, intent.stack_ref, intent.actor, frozenset({"spell"}))
        if colorless_mana_spent_for_item(sink, item) < 3:
            raise SemanticNodeError("Desecrate Reality Adamant requires at least 3 colorless mana spent")
        card = next(
            (c for c in sink.state.cards.values() if c.ref == intent.card_ref),
            None,
        )
        if card is None or card.logical_object_id != intent.expected_logical_object_id:
            return intent.actor, None
        if not is_legal_desecrate_adamant_card(sink, card, intent.actor):
            return intent.actor, None
        _move_to_zone(
            sink,
            card,
            destination="battlefield",
            controller=intent.actor,
            cause=DESECRATE_REALITY_NAME,
            actor=intent.actor,
        )
        sink.state.log.append(
            f"{intent.actor}: {DESECRATE_REALITY_NAME} (Adamant) returned {card.printed_name} to the battlefield."
        )
        return intent.actor, card.ref

    raise SemanticNodeError(f"Unsupported p2_b3_08 intent: {type(intent).__name__}")
