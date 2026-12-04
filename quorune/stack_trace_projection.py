"""Curated public trace facts from live stack identities and committed events."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TypedDict

from .mana import MANA_COLORS
from .model import CardInstance, Event, GameState, StackItem


class _PublicStackPayment(TypedDict, total=False):
    mana: dict[str, int]
    life: int
    energy: int
    objects: int
    taps: int
    counters_removed: int


class _PublicStackSource(TypedDict):
    ref: str
    label: str


class PublicStackTrace(TypedDict, total=False):
    source: _PublicStackSource
    origin: str
    paid: _PublicStackPayment
    copied: bool


_STACK_COMMIT_CODES = {"spell": "stack.cast", "activated_ability": "stack.activate"}
_PUBLIC_STACK_ORIGINS = frozenset({"battlefield", "command", "exile", "graveyard", "hand", "library", "stack"})


def _committed_payment(event: Event) -> _PublicStackPayment:
    details = event.details
    paid: _PublicStackPayment = {}
    mana = details.get("payment")
    if isinstance(mana, Mapping) and all(
        symbol in MANA_COLORS and type(amount) is int and amount >= 0
        for symbol, amount in mana.items()
    ):
        paid["mana"] = {symbol: mana[symbol] for symbol in MANA_COLORS if mana.get(symbol)}
    life = details.get("life_paid")
    if type(life) is int and life > 0:
        paid["life"] = life
    energy = details.get("energy_paid")
    if type(energy) is int and energy > 0:
        paid["energy"] = energy
    objects = details.get("additional_cost_objects" if event.code == "stack.cast" else "cost_objects")
    if isinstance(objects, list) and objects and all(isinstance(ref, str) for ref in objects):
        paid["objects"] = len(objects)
    taps = details.get("tap_cost_objects")
    if isinstance(taps, list) and taps and all(isinstance(ref, str) for ref in taps):
        paid["taps"] = len(taps)
    counters = details.get("source_counter_cost")
    if isinstance(counters, Mapping) and counters.get("schema_version") in (1, 2):
        amount = counters.get("amount")
        if type(amount) is int and amount > 0:
            paid["counters_removed"] = amount
    return paid


def _matching_commits(
    state: GameState, is_public: Callable[[Event | StackItem], bool],
) -> dict[str, Event]:
    pending = {
        item.ref: _STACK_COMMIT_CODES[item.kind]
        for item in state.stack
        if item.kind in _STACK_COMMIT_CODES and not item.context.get("copied_from_stack")
    }
    commits: dict[str, Event] = {}
    for event in reversed(state.events):
        if not pending:
            break
        if event.code not in _STACK_COMMIT_CODES.values():
            continue
        ref = event.details.get("stack")
        if not isinstance(ref, str) or pending.get(ref) != event.code:
            continue
        if is_public(event):
            commits[ref] = event
        del pending[ref]
    return commits


def _live_source(
    state: GameState, item: StackItem, public_card: Callable[[CardInstance], bool],
    card_label: Callable[[CardInstance], object],
) -> _PublicStackSource | None:
    source = state.cards.get(item.source_object_id or "")
    logical_id = item.context.get("source_logical_object_id")
    if (
        source is None or not isinstance(logical_id, str) or not logical_id
        or logical_id != source.logical_object_id
        or source.face_down or source.phased_out or not public_card(source)
    ):
        return None
    name = card_label(source)
    return {"ref": source.ref, "label": name} if isinstance(name, str) else None


def build_public_stack_traces(
    state: GameState, *,
    is_public: Callable[[Event | StackItem], bool],
    public_card: Callable[[CardInstance], bool],
    card_label: Callable[[CardInstance], object],
) -> dict[str, PublicStackTrace]:
    if not state.stack:
        return {}
    commits = _matching_commits(state, is_public)
    stack_by_ref = {item.ref: item for item in state.stack}

    def can_trace(item: StackItem) -> bool:
        card = state.cards.get(item.card_object_id or "")
        return is_public(item) and (card is None or (not card.face_down and public_card(card)))

    result: dict[str, PublicStackTrace] = {}
    for item in state.stack:
        if not can_trace(item):
            continue
        trace: PublicStackTrace = {}
        copied_ref = item.context.get("copied_from_stack")
        if item.kind == "spell_copy" or isinstance(copied_ref, str):
            trace["copied"] = True
        elif (event := commits.get(item.ref)) is not None:
            origin = event.details.get("from")
            if isinstance(origin, str) and origin in _PUBLIC_STACK_ORIGINS:
                trace["origin"] = origin
            paid = _committed_payment(event)
            if paid:
                trace["paid"] = paid
        if source := _live_source(state, item, public_card, card_label):
            trace["source"] = source
        elif item.kind == "spell_copy" and isinstance(copied_ref, str):
            original = stack_by_ref.get(copied_ref)
            if original is not None and can_trace(original):
                original_card = state.cards.get(original.card_object_id or "")
                name = card_label(original_card) if original_card is not None else None
                if isinstance(name, str):
                    trace["source"] = {"ref": copied_ref, "label": name}
        if trace:
            result[item.ref] = trace
    return result
