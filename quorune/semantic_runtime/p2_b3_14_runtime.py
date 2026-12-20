"""Stage B real runtime handlers, binders, intents, and helpers for P2 spoke ``p2-sb-74`` (``p2-b3-14``).

Cards covered:
1. ``Galadriel, Elven-Queen`` (``b97a11c2-7119-4399-9565-bf69520d3988``)
   - Will of the council — At the beginning of combat on your turn, if another
     Elf entered the battlefield under your control this turn, starting with you,
     each player votes for dominion or guidance. If dominion gets more votes,
     the Ring tempts you, then you put a +1/+1 counter on your Ring-bearer. If
     guidance gets more votes or the vote is tied, draw a card.
     (CR 507.1 / 603.2 / 603.4 / 608.2c / 701.38 / 701.54; Scryfall #58553-#58561).
2. ``Gandalf, Westward Voyager`` (``4563ae4b-6226-4cc9-abde-582d0ab83433``)
   - Whenever you cast a spell with mana value 5 or greater, each opponent
     reveals the top card of their library. If any of those cards shares a card
     type with that spell, copy that spell, you may choose new targets for the
     copy, and each opponent draws a card. Otherwise, you draw a card.
     (A copy of a permanent spell becomes a token.)
     (CR 601.2 / 603.2 / 608.2c / 707.10 / 707.10f; Scryfall #22021-#22032).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from ..model import StackItem
from ..ring_state import commit_ring_bearer_choice, prepare_ring_temptation
from ..ring_model import RING_TEMPTED_EVENT, RingBearerChoicePlan
from ..rules.p2_common import non_empty_str
from ..trigger_batches import create_pending_trigger_batch
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

# ---------------------------------------------------------------------------
# Card, oracle, template, op, handler, and capability constants
# ---------------------------------------------------------------------------

GALADRIEL_NAME = "Galadriel, Elven-Queen"
GALADRIEL_ORACLE_ID = "b97a11c2-7119-4399-9565-bf69520d3988"
GALADRIEL_TEMPLATE_ID = "p2-b3-14-galadriel-will-of-the-council-v1"
GALADRIEL_OP = "p2_b3_14_galadriel_vote"
GALADRIEL_HANDLER_ID = "choice.p2-b3-14.galadriel-will-of-the-council.v1"
GALADRIEL_CAPABILITY = "trigger.beginning_of_combat.galadriel_will_of_the_council"
GALADRIEL_DEPS: tuple[str, ...] = (
    "designation.ring.temptation",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "zone.draw.library_to_hand",
)
GALADRIEL_VOTE_OPTIONS: tuple[str, str] = ("dominion", "guidance")

GANDALF_NAME = "Gandalf, Westward Voyager"
GANDALF_ORACLE_ID = "4563ae4b-6226-4cc9-abde-582d0ab83433"
GANDALF_TEMPLATE_ID = "p2-b3-14-gandalf-westward-voyager-v1"
GANDALF_OP = "p2_b3_14_gandalf_reveal_copy"
GANDALF_HANDLER_ID = "trigger.p2-b3-14.gandalf-westward-voyager.v1"
GANDALF_CAPABILITY = "trigger.cast.gandalf_reveal_shared_type_copy"
GANDALF_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
    "zone.draw.library_to_hand",
)

P2_B3_14_OPS: frozenset[str] = frozenset({
    GALADRIEL_OP,
    GANDALF_OP,
})

P2_B3_14_CAPABILITIES: tuple[str, ...] = (
    GALADRIEL_CAPABILITY,
    GANDALF_CAPABILITY,
)

P2_B3_14_ORACLE_IDS: dict[str, str] = {
    GALADRIEL_NAME: GALADRIEL_ORACLE_ID,
    GANDALF_NAME: GANDALF_ORACLE_ID,
}

_PERMANENT_CARD_TYPES: frozenset[str] = frozenset({
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "land",
    "planeswalker",
})


# ---------------------------------------------------------------------------
# Pure rules helpers (shared between runtime, choices, and tests)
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


def card_type_line(card: Any, card_db: Any = None) -> str:
    """Resolve a card's type line from catalog or annotations (no ``CardInstance.type_line``)."""
    rec = _card_record(card_db, card)
    if rec is not None and getattr(rec, "type_line", None):
        return str(rec.type_line)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("type_line"):
        return str(ann["type_line"])
    return ""


def card_types_from_type_line(type_line: str) -> frozenset[str]:
    """Return lowercase CR 300.1 card types using ``type_parts(tl) -> (types, subtypes, supertypes)``."""
    if not type_line:
        return frozenset()
    try:
        types, _subtypes, _supertypes = type_parts(type_line)
        return frozenset(str(t).casefold() for t in types)
    except Exception:
        return frozenset()


def card_subtypes_from_type_line(type_line: str) -> frozenset[str]:
    """Return lowercase subtypes using ``type_parts(tl) -> (types, subtypes, supertypes)``."""
    if not type_line:
        return frozenset()
    try:
        _types, subtypes, _supertypes = type_parts(type_line)
        return frozenset(str(s).casefold() for s in subtypes)
    except Exception:
        return frozenset()


def is_elf_type_line(type_line: str) -> bool:
    """Return True if the type line includes the Elf subtype."""
    return "elf" in card_subtypes_from_type_line(type_line)


def is_permanent_card_types(types: frozenset[str]) -> bool:
    """Return True if the card type set includes a permanent card type."""
    return bool(types & _PERMANENT_CARD_TYPES)


def apnap_order(seats: Sequence[str], active_seat: str) -> tuple[str, ...]:
    """Return active seats rotated so ``active_seat`` is first."""
    seat_tuple = tuple(seats)
    if not seat_tuple:
        return ()
    if active_seat not in seat_tuple:
        return seat_tuple
    idx = seat_tuple.index(active_seat)
    return seat_tuple[idx:] + seat_tuple[:idx]


def tally_galadriel_votes(ballots: Sequence[tuple[str, str]]) -> dict[str, int]:
    """Count ``dominion`` and ``guidance`` votes from ordered ``(seat, choice)`` pairs."""
    counts = {"dominion": 0, "guidance": 0}
    for _seat, choice in ballots:
        key = str(choice).casefold()
        if key not in counts:
            raise ValueError(f"Invalid Galadriel vote choice: {choice!r}")
        counts[key] += 1
    return counts


def galadriel_outcome(ballots: Sequence[tuple[str, str]]) -> str:
    """Return ``'dominion'`` iff dominion strictly leads; otherwise ``'guidance'`` (ties draw)."""
    counts = tally_galadriel_votes(ballots)
    return "dominion" if counts["dominion"] > counts["guidance"] else "guidance"


def _active_seats(state: Any) -> tuple[str, ...]:
    seats = tuple(getattr(state, "turn_order", ())) or tuple(state.players.keys())
    return tuple(s for s in seats if s in state.players and not getattr(state.players[s], "lost", False))


def _elf_entered_this_turn_for(
    state: Any,
    card_db: Any,
    *,
    controller: str,
    exclude_object_id: str | None = None,
) -> bool:
    """Check whether another Elf entered the battlefield under ``controller``'s control this turn.

    Inspects ``state.events`` for ETB records matching the current turn number,
    and also checks permanent annotations stamped with ``entered_turn`` as a
    secondary source of truth for direct state setups.
    """
    current_turn = int(getattr(state, "turn", 0) or 0)
    for ev in reversed(getattr(state, "events", ()) or ()):
        ev_turn = getattr(ev, "turn", None)
        if ev_turn is not None and int(ev_turn) != current_turn:
            continue
        kind = str(getattr(ev, "kind", "") or getattr(ev, "event_type", "") or "").casefold()
        if kind not in {
            "etb",
            "entered_battlefield",
            "permanent.entered",
            "card.entered_battlefield",
            "zone.move",
            "zone_change",
        }:
            continue
        details = getattr(ev, "details", None) or getattr(ev, "payload", None) or {}
        if not isinstance(details, Mapping):
            continue
        if kind in {"zone.move", "zone_change"}:
            to_zone = str(details.get("to_zone") or details.get("destination") or "").casefold()
            if to_zone != "battlefield":
                continue
        ev_controller = str(
            details.get("controller")
            or details.get("player")
            or getattr(ev, "actor", "")
            or ""
        )
        if ev_controller != controller:
            continue
        obj_id = str(details.get("object_id") or details.get("card_object_id") or "")
        if exclude_object_id and obj_id and obj_id == exclude_object_id:
            continue
        tl = str(details.get("type_line") or "")
        if not tl and obj_id and obj_id in state.cards:
            tl = card_type_line(state.cards[obj_id], card_db)
        if is_elf_type_line(tl):
            return True

    # Secondary check: battlefield permanents currently marked with entered_turn == current_turn
    player_state = state.players.get(controller)
    if player_state is not None:
        for oid in player_state.zones.get("battlefield", ()):
            if exclude_object_id and oid == exclude_object_id:
                continue
            card = state.cards.get(oid)
            if card is None:
                continue
            ann = getattr(card, "annotations", None) or {}
            if not isinstance(ann, Mapping):
                continue
            entered_turn = ann.get("entered_turn")
            if entered_turn is not None and int(entered_turn) == current_turn:
                tl = card_type_line(card, card_db)
                if is_elf_type_line(tl):
                    return True
    return False


def _find_card_by_ref(state: Any, ref: str) -> Any | None:
    for card in state.cards.values():
        if getattr(card, "ref", None) == ref:
            return card
    return None


def _share_card_type(types_a: frozenset[str], types_b: frozenset[str]) -> bool:
    return bool(types_a & types_b)


def _spell_types_from_context(state: Any, card_db: Any, item: StackItem | None, ctx: Mapping[str, Any]) -> frozenset[str]:
    tl = str(ctx.get("cast_spell_type_line") or ctx.get("spell_type_line") or "")
    if not tl:
        spell_oid = str(ctx.get("cast_spell_object_id") or ctx.get("spell_object_id") or "")
        if spell_oid and spell_oid in state.cards:
            tl = card_type_line(state.cards[spell_oid], card_db)
    if not tl and item is not None:
        spell_ref = str(ctx.get("cast_spell_ref") or ctx.get("spell_ref") or "")
        if spell_ref:
            found = _find_card_by_ref(state, spell_ref)
            if found is not None:
                tl = card_type_line(found, card_db)
    return card_types_from_type_line(tl)


def _draw_one_card(sink: Any, player: str, *, reason: str) -> str | None:
    """Draw a single card for ``player`` using engine draw if available, else zone move."""
    if hasattr(sink, "draw_cards"):
        try:
            sink.draw_cards(player, 1, reason=reason)
            return None
        except TypeError:
            sink.draw_cards(player, 1)
            return None
    pstate = sink.state.players[player]
    lib = pstate.zones["library"]
    if not lib:
        return None
    oid = lib.pop(0)
    card = sink.state.cards[oid]
    card.zone = "hand"
    pstate.zones["hand"].append(oid)
    known = list(getattr(card, "known_to", ()))
    if player not in known:
        known.append(player)
    card.known_to = known
    return card.ref


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GaladrielVoteNoopIntent:
    """Intervening-if failed at resolution; record skipped vote cleanly."""
    actor: str
    stack_ref: str
    reason: str = GALADRIEL_NAME


@dataclass(frozen=True, slots=True)
class GaladrielDrawIntent:
    """Guidance won or tied: controller draws a card."""
    actor: str
    stack_ref: str
    dominion_votes: int
    guidance_votes: int
    reason: str = GALADRIEL_NAME


@dataclass(frozen=True, slots=True)
class GaladrielDominionCompleteIntent:
    """Dominion won: commit Ring-bearer choice and put a +1/+1 counter on it."""
    actor: str
    stack_ref: str
    plan: RingBearerChoicePlan
    selected_ref: str | None
    dominion_votes: int
    guidance_votes: int
    reason: str = GALADRIEL_NAME


@dataclass(frozen=True, slots=True)
class GandalfRevealCopyIntent:
    """Resolve Gandalf, Westward Voyager's cast trigger."""
    actor: str
    stack_ref: str
    spell_ref: str
    spell_object_id: str
    spell_label: str
    spell_type_line: str
    spell_mana_value: int
    spell_targets: tuple[str, ...]
    spell_card_oracle_id: str | None
    reason: str = GANDALF_NAME


P2_B3_14_INTENT_TYPES = (
    GaladrielVoteNoopIntent,
    GaladrielDrawIntent,
    GaladrielDominionCompleteIntent,
    GandalfRevealCopyIntent,
)


# ---------------------------------------------------------------------------
# Trigger queueing helpers (used by engine / E2E tests)
# ---------------------------------------------------------------------------


def queue_galadriel_beginning_of_combat_trigger(
    sink: Any,
    source_card: Any,
    *,
    active_seat: str | None = None,
) -> StackItem | None:
    """Queue Galadriel, Elven-Queen's beginning-of-combat trigger if intervening-if holds."""
    state = sink.state
    controller = str(source_card.controller)
    turn_player = active_seat or (state.turn_order[state.active_player_idx] if hasattr(state, "active_player_idx") else controller)
    if turn_player != controller:
        return None
    if not _elf_entered_this_turn_for(
        state,
        sink.card_db,
        controller=controller,
        exclude_object_id=source_card.object_id,
    ):
        return None
    stack_id = f"stk:{state.next_stack_id}"
    state.next_stack_id += 1
    item = StackItem(
        stack_id=stack_id,
        ref=f"s:{state.next_stack_id}",
        kind="trigger",
        controller=controller,
        owner=controller,
        card_object_id=None,
        label=f"{GALADRIEL_NAME} — Will of the council",
        source_object_id=source_card.object_id,
        source_logical_object_id=source_card.logical_object_id,
        context={
            "op": GALADRIEL_OP,
            "p2_b3_14_version": 1,
            "controller": controller,
            "source_object_id": source_card.object_id,
            "source_logical_object_id": source_card.logical_object_id,
            "source_ref": source_card.ref,
            "template_id": GALADRIEL_TEMPLATE_ID,
        },
    )
    state.stack.append(item)
    return item


def queue_gandalf_cast_trigger(
    sink: Any,
    source_card: Any,
    cast_spell_item: StackItem,
) -> StackItem | None:
    """Queue Gandalf, Westward Voyager's trigger when controller casts MV >= 5 spell."""
    state = sink.state
    controller = str(source_card.controller)
    if str(cast_spell_item.controller) != controller:
        return None
    spell_card = state.cards.get(cast_spell_item.card_object_id) if cast_spell_item.card_object_id else None
    rec = _card_record(sink.card_db, spell_card) if spell_card is not None else None
    mv = int(
        getattr(rec, "mana_value", None)
        or (cast_spell_item.context or {}).get("mana_value", 0)
        or 0
    )
    if mv < 5:
        return None
    tl = card_type_line(spell_card, sink.card_db) if spell_card is not None else str((cast_spell_item.context or {}).get("type_line") or "")
    targets = tuple(str(t) for t in (getattr(cast_spell_item, "targets", ()) or ()))
    stack_id = f"stk:{state.next_stack_id}"
    state.next_stack_id += 1
    item = StackItem(
        stack_id=stack_id,
        ref=f"s:{state.next_stack_id}",
        kind="trigger",
        controller=controller,
        owner=controller,
        card_object_id=None,
        label=f"{GANDALF_NAME} — reveal top & copy",
        source_object_id=source_card.object_id,
        source_logical_object_id=source_card.logical_object_id,
        context={
            "op": GANDALF_OP,
            "p2_b3_14_version": 1,
            "controller": controller,
            "source_object_id": source_card.object_id,
            "source_logical_object_id": source_card.logical_object_id,
            "spell_ref": cast_spell_item.ref,
            "spell_object_id": cast_spell_item.card_object_id or "",
            "spell_label": cast_spell_item.label,
            "spell_type_line": tl,
            "spell_mana_value": mv,
            "spell_targets": targets,
            "spell_card_oracle_id": getattr(spell_card, "oracle_id", None) if spell_card is not None else None,
            "template_id": GANDALF_TEMPLATE_ID,
        },
    )
    state.stack.append(item)
    return item


# ---------------------------------------------------------------------------
# Effect binding
# ---------------------------------------------------------------------------


def bind_p2_b3_14_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    """Bind raw wire-spec effects for ``p2-b3-14`` to concrete runtime payloads."""
    op = str(raw_effect.get("op") or "")
    if op not in P2_B3_14_OPS:
        return None
    controller = non_empty_str(
        raw_effect.get("controller") if raw_effect.get("controller") not in (None, "$controller") else item.controller,
        field="controller",
    )
    ctx = getattr(item, "context", None) or {}
    if op == GALADRIEL_OP:
        return {
            "op": GALADRIEL_OP,
            "p2_b3_14_version": 1,
            "controller": controller,
            "stack_ref": str(item.ref),
            "source_object_id": str(ctx.get("source_object_id") or getattr(item, "source_object_id", "") or ""),
            "source_logical_object_id": str(
                ctx.get("source_logical_object_id") or getattr(item, "source_logical_object_id", "") or ""
            ),
        }
    if op == GANDALF_OP:
        return {
            "op": GANDALF_OP,
            "p2_b3_14_version": 1,
            "controller": controller,
            "stack_ref": str(item.ref),
            "source_object_id": str(ctx.get("source_object_id") or getattr(item, "source_object_id", "") or ""),
            "source_logical_object_id": str(
                ctx.get("source_logical_object_id") or getattr(item, "source_logical_object_id", "") or ""
            ),
            "spell_ref": str(ctx.get("spell_ref") or ""),
            "spell_object_id": str(ctx.get("spell_object_id") or ""),
            "spell_label": str(ctx.get("spell_label") or ""),
            "spell_type_line": str(ctx.get("spell_type_line") or ""),
            "spell_mana_value": int(ctx.get("spell_mana_value") or 0),
            "spell_targets": tuple(str(t) for t in (ctx.get("spell_targets") or ())),
            "spell_card_oracle_id": ctx.get("spell_card_oracle_id"),
        }
    return None


# ---------------------------------------------------------------------------
# Semantic runtime handler for Gandalf (non-choice trigger)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GandalfWestwardVoyagerHandler:
    family: str = "trigger.cast"
    event: str = "spell.cast"
    operation: str = GANDALF_OP
    handler_id: str = GANDALF_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("601.2", "603.2", "608.2c", "707.10", "707.10f")
    capability_dependencies: tuple[str, ...] = GANDALF_DEPS

    def describe(self, effect: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return {
            "handler_id": self.handler_id,
            "operation": self.operation,
            "family": self.family,
            "event": self.event,
            "schema_version": self.schema_version,
            "capability_dependencies": list(self.capability_dependencies),
        }

    def compile(self, effect: Mapping[str, Any], ctx: ReadOnlyHandlerContext) -> IntentPlan:
        controller = non_empty_str(effect.get("controller") or ctx.controller, field="controller")
        stack_ref = non_empty_str(effect.get("stack_ref") or ctx.stack_ref, field="stack_ref")
        return IntentPlan(
            intents=(
                GandalfRevealCopyIntent(
                    actor=controller,
                    stack_ref=stack_ref,
                    spell_ref=str(effect.get("spell_ref") or ""),
                    spell_object_id=str(effect.get("spell_object_id") or ""),
                    spell_label=str(effect.get("spell_label") or ""),
                    spell_type_line=str(effect.get("spell_type_line") or ""),
                    spell_mana_value=int(effect.get("spell_mana_value") or 0),
                    spell_targets=tuple(str(t) for t in (effect.get("spell_targets") or ())),
                    spell_card_oracle_id=effect.get("spell_card_oracle_id"),
                    reason=GANDALF_NAME,
                ),
            ),
            summary=f"{GANDALF_NAME}: reveal each opponent's top card and copy if type matches",
        )


P2_B3_14_HANDLERS = (
    GandalfWestwardVoyagerHandler(),
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def execute_p2_b3_14_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    """Execute typed intents for ``Galadriel, Elven-Queen`` and ``Gandalf, Westward Voyager``."""
    if isinstance(intent, GaladrielVoteNoopIntent):
        if hasattr(sink, "_log"):
            sink._log(
                intent.actor,
                "galadriel.vote.skipped",
                f"{GALADRIEL_NAME}: intervening-if false on resolution; no vote occurs.",
                {"stack": intent.stack_ref, "reason": intent.reason},
                importance=1,
                changed_players=[intent.actor],
            )
        return intent.actor, {"outcome": "skipped"}

    if isinstance(intent, GaladrielDrawIntent):
        drawn_ref = _draw_one_card(sink, intent.actor, reason=intent.reason)
        details = {
            "stack": intent.stack_ref,
            "outcome": "guidance",
            "dominion_votes": intent.dominion_votes,
            "guidance_votes": intent.guidance_votes,
            "drawn_ref": drawn_ref,
        }
        if hasattr(sink, "_log"):
            sink._log(
                intent.actor,
                "galadriel.vote.guidance",
                f"{GALADRIEL_NAME}: guidance wins or ties ({intent.guidance_votes}-{intent.dominion_votes}); drew a card.",
                details,
                importance=1,
                changed_players=[intent.actor],
            )
        return intent.actor, details

    if isinstance(intent, GaladrielDominionCompleteIntent):
        result = commit_ring_bearer_choice(sink, intent.plan, intent.selected_ref)
        chosen = result.chosen_bearer.identity if result.creature_chosen else None
        bearer = result.state.bearer.identity if result.state.bearer is not None else None
        counter_placed = False
        bearer_ref: str | None = None
        if chosen is not None and chosen.object_id in sink.state.cards:
            bearer_card = sink.state.cards[chosen.object_id]
            bearer_card.counters["+1/+1"] = int(bearer_card.counters.get("+1/+1", 0)) + 1
            counter_placed = True
            bearer_ref = bearer_card.ref
        ring_details = {
            "player": intent.actor,
            "emblem": result.state.emblem.object_ref,
            "emblem_object_id": result.state.emblem.object_id,
            "emblem_logical_object_id": result.state.emblem.logical_object_id,
            "temptation_count": result.state.temptation_count,
            "creature_chosen": result.creature_chosen,
            "ring_bearer": bearer.object_ref if bearer is not None else None,
            "ring_bearer_object_id": bearer.object_id if bearer is not None else None,
            "ring_bearer_logical_object_id": bearer.logical_object_id if bearer is not None else None,
            "chosen_bearer": chosen.object_ref if chosen is not None else None,
            "chosen_bearer_object_id": chosen.object_id if chosen is not None else None,
            "chosen_bearer_logical_object_id": chosen.logical_object_id if chosen is not None else None,
            "reason": intent.reason,
        }
        if hasattr(sink, "_dispatch_semantic_event"):
            sink._dispatch_semantic_event(RING_TEMPTED_EVENT, ring_details)
        summary = {
            "stack": intent.stack_ref,
            "outcome": "dominion",
            "dominion_votes": intent.dominion_votes,
            "guidance_votes": intent.guidance_votes,
            "temptation_count": result.state.temptation_count,
            "ring_bearer_ref": bearer_ref,
            "counter_placed": counter_placed,
        }
        if hasattr(sink, "_log"):
            sink._log(
                intent.actor,
                "galadriel.vote.dominion",
                f"{GALADRIEL_NAME}: dominion wins ({intent.dominion_votes}-{intent.guidance_votes}); Ring tempts you.",
                summary,
                importance=1,
                changed_players=[intent.actor],
            )
        return intent.actor, summary

    if isinstance(intent, GandalfRevealCopyIntent):
        state = sink.state
        card_db = sink.card_db
        seats = _active_seats(state)
        ordered = apnap_order(seats, intent.actor)
        opponents = tuple(s for s in ordered if s != intent.actor)

        spell_types = card_types_from_type_line(intent.spell_type_line)
        if not spell_types and intent.spell_object_id in state.cards:
            spell_types = card_types_from_type_line(card_type_line(state.cards[intent.spell_object_id], card_db))

        revealed: list[dict[str, Any]] = []
        matched = False
        for opp in opponents:
            pstate = state.players.get(opp)
            if pstate is None:
                continue
            lib = pstate.zones.get("library", [])
            if not lib:
                revealed.append({"seat": opp, "card_ref": None, "types": [], "matched": False})
                continue
            top_oid = lib[0]
            top_card = state.cards[top_oid]
            # Public reveal: update revealed_to and known_to as list[str]
            rev_to = list(getattr(top_card, "revealed_to", ()))
            known_to = list(getattr(top_card, "known_to", ()))
            for s in seats:
                if s not in rev_to:
                    rev_to.append(s)
                if s not in known_to:
                    known_to.append(s)
            top_card.revealed_to = rev_to
            top_card.known_to = known_to

            top_tl = card_type_line(top_card, card_db)
            top_types = card_types_from_type_line(top_tl)
            shares = _share_card_type(spell_types, top_types)
            if shares:
                matched = True
            revealed.append({
                "seat": opp,
                "card_ref": top_card.ref,
                "types": sorted(top_types),
                "matched": shares,
            })

        copied_ref: str | None = None
        if matched:
            # Copy the spell ONCE regardless of how many opponents matched (Scryfall #22028)
            is_permanent = is_permanent_card_types(spell_types)
            stack_id = f"stk:{state.next_stack_id}"
            state.next_stack_id += 1
            copied_ref = f"s:{state.next_stack_id}"
            copy_item = StackItem(
                stack_id=stack_id,
                ref=copied_ref,
                kind="spell_copy",
                controller=intent.actor,
                owner=intent.actor,
                card_object_id=None,
                label=f"{intent.spell_label or 'Spell'} (copy)",
                targets=list(intent.spell_targets),
                context={
                    "is_copy": True,
                    "becomes_token_on_resolve": is_permanent,
                    "copied_from_spell_ref": intent.spell_ref,
                    "copied_from_object_id": intent.spell_object_id,
                    "copied_oracle_id": intent.spell_card_oracle_id,
                    "spell_type_line": intent.spell_type_line,
                    "mana_value": intent.spell_mana_value,
                    "may_choose_new_targets": True,
                    "created_by": GANDALF_NAME,
                },
            )
            state.stack.append(copy_item)
            for opp in opponents:
                _draw_one_card(sink, opp, reason=intent.reason)
            details = {
                "stack": intent.stack_ref,
                "matched": True,
                "copied_ref": copied_ref,
                "becomes_token_on_resolve": is_permanent,
                "opponents_drew": list(opponents),
                "revealed": revealed,
            }
            if hasattr(sink, "_log"):
                sink._log(
                    intent.actor,
                    "gandalf.reveal.matched_copy",
                    f"{GANDALF_NAME}: shared card type revealed; copied spell and each opponent drew a card.",
                    details,
                    importance=1,
                    changed_players=list(seats),
                )
            return intent.actor, details

        # Otherwise: controller draws a card
        drawn_ref = _draw_one_card(sink, intent.actor, reason=intent.reason)
        details = {
            "stack": intent.stack_ref,
            "matched": False,
            "copied_ref": None,
            "drawn_ref": drawn_ref,
            "revealed": revealed,
        }
        if hasattr(sink, "_log"):
            sink._log(
                intent.actor,
                "gandalf.reveal.no_match_draw",
                f"{GANDALF_NAME}: no shared card type revealed; controller drew a card.",
                details,
                importance=1,
                changed_players=[intent.actor],
            )
        return intent.actor, details

    raise SemanticNodeError(f"Unsupported p2-b3-14 intent: {type(intent).__name__}")


__all__ = [
    "GALADRIEL_CAPABILITY",
    "GALADRIEL_DEPS",
    "GALADRIEL_HANDLER_ID",
    "GALADRIEL_NAME",
    "GALADRIEL_OP",
    "GALADRIEL_ORACLE_ID",
    "GALADRIEL_TEMPLATE_ID",
    "GALADRIEL_VOTE_OPTIONS",
    "GANDALF_CAPABILITY",
    "GANDALF_DEPS",
    "GANDALF_HANDLER_ID",
    "GANDALF_NAME",
    "GANDALF_OP",
    "GANDALF_ORACLE_ID",
    "GANDALF_TEMPLATE_ID",
    "GandalfRevealCopyIntent",
    "GandalfWestwardVoyagerHandler",
    "GaladrielDominionCompleteIntent",
    "GaladrielDrawIntent",
    "GaladrielVoteNoopIntent",
    "P2_B3_14_CAPABILITIES",
    "P2_B3_14_HANDLERS",
    "P2_B3_14_INTENT_TYPES",
    "P2_B3_14_OPS",
    "P2_B3_14_ORACLE_IDS",
    "apnap_order",
    "bind_p2_b3_14_effect",
    "card_subtypes_from_type_line",
    "card_type_line",
    "card_types_from_type_line",
    "execute_p2_b3_14_intent",
    "galadriel_outcome",
    "is_elf_type_line",
    "is_permanent_card_types",
    "queue_galadriel_beginning_of_combat_trigger",
    "queue_gandalf_cast_trigger",
    "tally_galadriel_votes",
]
