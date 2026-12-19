"""Isolated Transfigure keyword owner (CR 702.71a).

CR 702.71a: Transfigure is an activated ability. "Transfigure [cost]" means
"[Cost], Sacrifice this permanent: Search your library for a creature card with
the same mana value as this permanent and put it onto the battlefield. Then
shuffle your library. Activate only as a sorcery."
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import re

from ..fixed_mana_model import FIXED_MANA_COST_PATTERN, fixed_mana_variants
from ..model import StackItem
from ..util import pay_mana_from_pool
from .keyword_meta import KeywordCostSpec, extract_keyword_variable_cost

TRANSFIGURE_MECHANIC = "transfigure"
TRANSFIGURE_HANDLER_ID = "ability.activated.transfigure.v1"
TRANSFIGURE_CAPABILITY = "ability.activated.transfigure.fixed_mana"

_TRANSFIGURE_LINE = re.compile(
    rf"Transfigure\s+(?P<cost>{FIXED_MANA_COST_PATTERN})\.?",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class TransfigureSpec:
    """Typed fixed-mana Transfigure cost descriptor (CR 702.71a)."""

    mana_cost: str
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("Unsupported Transfigure descriptor revision")
        if (
            type(self.mana_cost) is not str
            or "/" in self.mana_cost
            or re.fullmatch(FIXED_MANA_COST_PATTERN, self.mana_cost) is None
        ):
            raise ValueError("Transfigure requires a fixed ordinary mana cost")

    @property
    def mana_requirements(self):
        return fixed_mana_variants(self.mana_cost)[0]

    @property
    def variable_cost_spec(self) -> KeywordCostSpec:
        """Return the CR 702.1a variable-only Transfigure cost excluding sacrifice."""
        return extract_keyword_variable_cost(
            TRANSFIGURE_MECHANIC,
            variable_cost=self.mana_cost,
            source_text=f"Transfigure {self.mana_cost}",
        )

    def to_descriptor(self) -> dict[str, object]:
        return {
            "handler_id": TRANSFIGURE_HANDLER_ID,
            "schema_version": self.schema_version,
            "cost": {"mana": self.mana_cost, "sacrifice_self": True},
            "sorcery_speed_only": True,
            "effect": "search_creature_same_mana_value_to_battlefield_and_shuffle",
            "rule_references": ["702.71a"],
        }


def parse_transfigure_line(material_line: str) -> TransfigureSpec | None:
    """Parse ``Transfigure [cost]`` for a closed fixed ordinary mana cost."""
    normalized = " ".join(material_line.strip().split())
    match = _TRANSFIGURE_LINE.fullmatch(normalized)
    if match is None or "/" in match["cost"]:
        return None
    return TransfigureSpec(match["cost"].upper())


def _card_mana_value(host, card) -> int | None:
    data = host._effective_card_data(card)
    mv = data.get("mana_value")
    if mv is None:
        mv = data.get("cmc")
    if isinstance(mv, bool) or mv is None:
        return None
    if isinstance(mv, int):
        return mv
    if isinstance(mv, float) and mv.is_integer():
        return int(mv)
    return None


def _is_creature_card(host, card) -> bool:
    type_line = str(host._effective_card_data(card).get("type_line") or "")
    tokens = {tok.casefold() for tok in type_line.replace("—", " ").split()}
    return "creature" in tokens


def can_activate_transfigure(host, actor: str, source_object_id: str) -> bool:
    """Enforce CR 702.71a sorcery-speed and battlefield control requirements."""
    state = host.state
    if actor not in host.active_seats:
        return False
    source = state.cards.get(source_object_id)
    if source is None or source.zone != "battlefield" or source.controller != actor or source.phased_out:
        return False
    if state.active_player != actor or state.priority_player != actor or state.stack:
        return False
    if (state.phase, state.step) not in {("precombat_main", "main"), ("postcombat_main", "main")}:
        return False
    return True


def transfigure_candidate_ids(host, actor: str, mana_value: int) -> tuple[str, ...]:
    """Return creature cards in ``actor``'s library matching ``mana_value`` (CR 702.71a)."""
    if actor not in host.active_seats or type(mana_value) is not int or mana_value < 0:
        return ()
    candidates = []
    for oid in host.state.players[actor].zones["library"]:
        card = host.state.cards.get(oid)
        if card is None or card.zone != "library" or card.owner != actor or not card.is_card_object:
            continue
        if not _is_creature_card(host, card):
            continue
        if _card_mana_value(host, card) == mana_value:
            candidates.append(oid)
    return tuple(candidates)


def resolve_transfigure(
    host,
    actor: str,
    source_object_id: str,
    selected_library_object_id: str | None,
    *,
    reason: str = "transfigure",
) -> str | None:
    """Sacrifice ``source``, put a same-MV creature from library onto the battlefield, and shuffle.

    Enforces CR 702.71a sorcery-speed activation, snapshots mana value prior to
    sacrifice, supports fail-to-find (``selected_library_object_id=None`` still
    sacrifices and shuffles), and rejects illegal selections atomically before
    mutating state.
    """
    if not can_activate_transfigure(host, actor, source_object_id):
        return None
    source = host.state.cards[source_object_id]
    mv = _card_mana_value(host, source)
    if mv is None:
        return None
    legal = transfigure_candidate_ids(host, actor, mv)
    if selected_library_object_id is not None and selected_library_object_id not in legal:
        return None

    with host.transaction():
        host.move_card(source.object_id, "graveyard", reason=reason, semantic_events=True)
        entered_id: str | None = None
        if selected_library_object_id is not None:
            host.move_card(selected_library_object_id, "battlefield", reason=reason, semantic_events=True)
            entered_id = selected_library_object_id
        host.shuffle_library(actor, reason=reason)
    return entered_id


def transfigure_variable_cost(spec: TransfigureSpec) -> KeywordCostSpec:
    """Return the CR 702.1a variable-only cost for a Transfigure ability."""
    return spec.variable_cost_spec


def build_transfigure_activation_spec(material_line: str) -> dict[str, object] | None:
    """Return a compiler-ready activation descriptor for ``Transfigure [cost]``."""
    spec = parse_transfigure_line(material_line)
    if spec is None:
        return None
    return {
        **spec.to_descriptor(),
        "capability_id": TRANSFIGURE_CAPABILITY,
        "mechanic": TRANSFIGURE_MECHANIC,
    }


def can_pay_transfigure_cost(host, actor: str, spec: TransfigureSpec) -> bool:
    """Return ``True`` when ``actor``'s current mana pool can pay ``spec.mana_cost``."""
    player = host.state.players.get(actor)
    if player is None:
        return False
    try:
        pay_mana_from_pool(player.mana_pool, spec.mana_requirements)
    except ValueError:
        return False
    return True


def dispatch_transfigure(
    host,
    actor: str,
    source_object_id: str,
    selected_library_object_id: str | None,
    *,
    spec: TransfigureSpec | None = None,
    payment: Mapping[str, int] | None = None,
    reason: str = "transfigure",
) -> tuple[bool, str | None]:
    """Activate, pay costs, push/resolve stack item, and execute Transfigure (CR 702.71a).

    Enforces sorcery-speed timing, snapshots mana value prior to sacrifice,
    validates mana cost (when ``spec`` is supplied) and library selection before
    mutating state, then atomically sacrifices ``source``, puts the selected
    creature onto the battlefield (or fails to find), and shuffles ``actor``'s
    library. Returns ``(committed, entered_object_id)``.
    """
    if not can_activate_transfigure(host, actor, source_object_id):
        return False, None
    state = host.state
    source = state.cards[source_object_id]
    mv = _card_mana_value(host, source)
    if mv is None:
        return False, None
    legal = transfigure_candidate_ids(host, actor, mv)
    if selected_library_object_id is not None and selected_library_object_id not in legal:
        return False, None
    new_pool: dict[str, int] | None = None
    if spec is not None:
        player = state.players.get(actor)
        if player is None:
            return False, None
        try:
            new_pool, _spent = pay_mana_from_pool(
                player.mana_pool,
                spec.mana_requirements,
                payment=payment,
            )
        except ValueError:
            return False, None

    stack_ref = f"stack:transfigure:{len(state.stack) + 1}:{source.object_id}"
    item = StackItem(
        stack_id=stack_ref,
        ref=stack_ref,
        kind="activated_ability",
        controller=actor,
        label="Transfigure",
        source_object_id=source.object_id,
        semantic_key=TRANSFIGURE_HANDLER_ID,
        context={
            "currently_resolving": True,
            "mana_value": mv,
            "selected_library_object_id": selected_library_object_id,
        },
    )
    with host.transaction():
        if new_pool is not None:
            state.players[actor].mana_pool = new_pool
        host.move_card(source.object_id, "graveyard", reason=reason, semantic_events=True)
        state.stack.append(item)
        entered_id: str | None = None
        try:
            if selected_library_object_id is not None:
                host.move_card(selected_library_object_id, "battlefield", reason=reason, semantic_events=True)
                entered_id = selected_library_object_id
            host.shuffle_library(actor, reason=reason)
        finally:
            if state.stack and state.stack[-1] is item:
                state.stack.pop()
            elif item in state.stack:
                state.stack.remove(item)
    return True, entered_id


__all__ = [
    "TRANSFIGURE_CAPABILITY",
    "TRANSFIGURE_HANDLER_ID",
    "TRANSFIGURE_MECHANIC",
    "TransfigureSpec",
    "build_transfigure_activation_spec",
    "can_activate_transfigure",
    "can_pay_transfigure_cost",
    "dispatch_transfigure",
    "parse_transfigure_line",
    "resolve_transfigure",
    "transfigure_candidate_ids",
    "transfigure_variable_cost",
]
