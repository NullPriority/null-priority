"""CR 701.59. Server-side selection and payment for trusted instructions.

The caller supplies the effective exile permission at both offer and payment.
Only refs come from a choice response. Keep the offer on the server.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from typing import Callable

from .game_numbers import nonnegative_integer
from ..errors import GameRuleError
from ..model import CardInstance, StackItem
from ..zone_transitions import ZoneTransitionOwner

_FIELD = "collect_evidence_payment"
OPTIONAL_COLLECT_EVIDENCE_SCHEMA_VERSION = 1
OPTIONAL_COLLECT_EVIDENCE_COST_KIND = "optional_collect_evidence"
OPTIONAL_COLLECT_EVIDENCE_CHOICE_FIELD = "collect_evidence_cards"
OPTIONAL_COLLECT_EVIDENCE_MECHANIC = "cr-701-59-collect-evidence"
Permission = Callable[[CardInstance], bool]


@dataclass(frozen=True, slots=True)
class EvidenceCost:
    minimum: int
    link: str

    def __post_init__(self):
        if not nonnegative_integer(self.minimum):
            raise GameRuleError("Invalid evidence amount")
        if type(self.link) is not str or not self.link.strip():
            raise GameRuleError("Missing evidence ability link")


@dataclass(frozen=True, slots=True)
class EvidenceCard:
    object_id: str
    logical_object_id: str
    ref: str
    value: int


@dataclass(frozen=True, slots=True)
class EvidenceSelection:
    payer: str
    cost: EvidenceCost
    cards: tuple[EvidenceCard, ...]
    stack_id: str | None
    spell_id: str | None
    spell_incarnation: str | None = None

    stack_ref: str | None = None

    def choice_schema(self, viewer: str) -> dict:
        """Only the payer receives the reference array for this server offer."""
        if viewer != self.payer:
            return {}
        return {
            "type": "object_ref_array",
            "zone": "graveyard",
            "destination": "exile",
            "minimum": int(self.cost.minimum > 0),
            "maximum": len(self.cards),
            "minimum_mana_value": self.cost.minimum,
            "legal_refs": [row.ref for row in self.cards],
        }

    def submit(self, host, actor: str, refs: list[str], *, can_exile: Permission,
               replacement_selections=()) -> EvidencePaymentReceipt | None:
        """Resolve a payer's wire response against the original server offer."""
        if actor != self.payer or type(refs) is not list:
            raise GameRuleError("Invalid evidence response")
        selection = self.choose(tuple(refs))
        spell = None
        if self.stack_id is not None:
            spell = next((item for item in host.state.stack if item.stack_id == self.stack_id), None)
            if spell is None:
                raise GameRuleError("Evidence spell left the stack")
        return collect_evidence(
            host, actor, self.cost, selection, can_exile=can_exile, spell=spell,
            replacement_selections=replacement_selections,
        )

    def choose(self, refs: tuple[str, ...]) -> EvidenceSelection:
        if type(refs) is not tuple or any(type(ref) is not str for ref in refs):
            raise GameRuleError("Invalid evidence references")
        wanted = set(refs)
        # Preserve graveyard order independent of click order.
        cards = tuple(card for card in self.cards if card.ref in wanted)
        if (len(wanted) != len(refs) or len(cards) != len(refs)
                or sum(card.value for card in cards) < self.cost.minimum):
            raise GameRuleError("Invalid or insufficient evidence")
        return replace(self, cards=cards)


@dataclass(frozen=True, slots=True)
class EvidencePaymentReceipt:
    stack_id: str
    spell_id: str
    cost: EvidenceCost

    stack_ref: str | None = None

    def bind(self, item: StackItem) -> None:
        """Install after payment or after cast finalization rebuilds context."""
        if not self.matches(item) or _FIELD in item.context:
            raise GameRuleError("Invalid evidence receipt destination")
        item.context[_FIELD] = asdict(replace(self, stack_ref=item.ref))

    def matches(self, item: StackItem) -> bool:
        return (type(self.cost) is EvidenceCost
                and type(self.stack_id) is str and bool(self.stack_id)
                and type(self.spell_id) is str and bool(self.spell_id)
                and type(item.ref) is str and bool(item.ref)
                and (self.stack_ref is None or self.stack_ref == item.ref)
                and item.kind == "spell" and item.stack_id == self.stack_id
                and item.card_object_id == self.spell_id)


def evidence_collected(item: StackItem, cost: EvidenceCost) -> bool:
    """Read only the committed linked fact, even after a controller change."""
    raw = item.context.get(_FIELD)
    if type(cost) is not EvidenceCost or type(raw) is not dict or set(raw) != {"stack_id", "spell_id", "cost", "stack_ref"}:
        return False
    descriptor = raw["cost"]
    if (type(raw["stack_ref"]) is not str or type(descriptor) is not dict or set(descriptor) != {"minimum", "link"}
            or type(descriptor["minimum"]) is not int or type(descriptor["link"]) is not str
            or descriptor != asdict(cost)):
        return False
    return EvidencePaymentReceipt(raw["stack_id"], raw["spell_id"], cost, raw["stack_ref"]).matches(item)


def _live_spell(host, spell: StackItem, payer: str) -> str | None:
    """The proposal must still designate exactly one live stack incarnation."""
    if (spell.kind != "spell" or spell.controller != payer
            or type(spell.ref) is not str or not spell.ref
            or type(spell.stack_id) is not str or not spell.stack_id
            or type(spell.card_object_id) is not str or not spell.card_object_id
            or _FIELD in spell.context):
        return None
    matching = [item for item in host.state.stack if item.stack_id == spell.stack_id or item.ref == spell.ref]
    if (len(matching) != 1 or matching[0] is not spell
            or any(item is not spell and item.kind == "spell"
                   and item.card_object_id == spell.card_object_id for item in host.state.stack)):
        return None
    source = host.state.cards.get(spell.card_object_id)
    if (source is None or source.zone != "stack" or source.object_id != spell.card_object_id
            or not _exclusive_zone(host, source.owner, "stack", source.object_id)):
        return None
    return source.logical_object_id


def _exclusive_zone(host, payer, zone, key):
    """Check for conflicting zone membership before and after the batch."""
    # Ability sources can legitimately leave the battlefield. Only a spell
    # represents the card itself on the stack.
    # A second registry key or a second physical card with the same
    # wire reference makes the private answer ambiguous even when that
    # other row is not itself exilable.
    card = host.state.cards[key]
    if any(other_key != key and (
            other.object_id == key or other.ref == card.ref
            or other.logical_object_id == card.logical_object_id)
            for other_key, other in host.state.cards.items()):
        return False
    if zone != "stack" and any(
        item.kind == "spell" and item.card_object_id == key for item in host.state.stack
    ):
        return False
    return all(
        key not in entries
        for seat, player in host.state.players.items()
        for name, entries in player.zones.items()
        if (seat, name) != (payer, zone)
    )


def offer_evidence(host, payer: str, cost: EvidenceCost, *,
                   can_exile: Permission, spell: StackItem | None = None) -> EvidenceSelection | None:
    """For an unlinked choice omit spell. No prior choices enter public state."""
    from ..public_quantity_reductions import public_mana_value

    if type(cost) is not EvidenceCost or type(payer) is not str or not callable(can_exile):
        raise GameRuleError("Malformed evidence instruction")
    if payer not in host.active_seats:
        return None
    incarnation = _live_spell(host, spell, payer) if spell is not None else None
    if spell is not None and incarnation is None:
        return None
    cards = []
    seen = set()
    for key in host.state.players[payer].zones["graveyard"]:
        card = host.state.cards.get(key)
        if card is None or key != card.object_id or key in seen:
            raise GameRuleError("Ambiguous evidence candidate")
        seen.add(key)
        if (card.owner != payer or card.zone != "graveyard" or card.is_token
                or not card.is_card_object or can_exile(card) is not True):
            continue
        if (type(card.ref) is not str or not card.ref
                or not _exclusive_zone(host, payer, "graveyard", key)):
            raise GameRuleError("Ambiguous evidence candidate")
        if host.card_record(card) is None:
            raise GameRuleError("Cannot determine evidence mana value")
        try:
            value = public_mana_value(host._effective_card_data(card))
        except (ValueError, OverflowError) as exc:
            raise GameRuleError("Cannot determine evidence mana value") from exc
        cards.append(EvidenceCard(key, card.logical_object_id, card.ref, value))
    if sum(card.value for card in cards) < cost.minimum:
        return None
    return EvidenceSelection(payer, cost, tuple(cards),
                             spell.stack_id if spell else None,
                             spell.card_object_id if spell else None, incarnation,
                             spell.ref if spell else None)


def collect_evidence(host, payer: str, cost: EvidenceCost, selection: EvidenceSelection, *,
                     can_exile: Permission, spell: StackItem | None = None,
                     replacement_selections=()) -> EvidencePaymentReceipt | None:
    """Commit one simultaneous batch, rolling back partial or redirected exile."""
    if type(selection) is not EvidenceSelection or type(selection.cards) is not tuple or any(
        type(card) is not EvidenceCard or not nonnegative_integer(card.value) for card in selection.cards
    ):
        raise GameRuleError("Malformed evidence selection")
    live = offer_evidence(host, payer, cost, can_exile=can_exile, spell=spell)
    if live is None or live.choose(tuple(row.ref for row in selection.cards)) != selection:
        raise GameRuleError("Evidence selection is stale")
    changes = tuple((row.object_id, "exile") for row in selection.cards)
    receipt = None
    with host.transaction():
        if changes:
            moved = ZoneTransitionOwner(host).move_cards_simultaneously(
                changes, reason="Collect evidence", replacement_selections=replacement_selections,
            )
            original = {row.object_id: row.logical_object_id for row in selection.cards}
            if (len(moved) != len(original) or {card.object_id for card in moved} != set(original)
                    or any(host.state.cards.get(card.object_id) is not card
                           or card.owner != payer or card.zone != "exile"
                           or card.logical_object_id == original[card.object_id]
                           or host.state.players[payer].zones["exile"].count(card.object_id) != 1
                           or not _exclusive_zone(host, payer, "exile", card.object_id)
                           for card in moved)):
                raise GameRuleError("Evidence did not reach exile")
        if spell is not None:
            if (not selection.stack_id or not selection.spell_id
                    or not selection.spell_incarnation
                    or spell.ref != selection.stack_ref
                    or _live_spell(host, spell, payer) != selection.spell_incarnation):
                raise GameRuleError("Evidence spell left the stack")
            receipt = EvidencePaymentReceipt(selection.stack_id, selection.spell_id, cost, selection.stack_ref)
            receipt.bind(spell)
    return receipt


@dataclass(frozen=True, slots=True)
class OptionalEvidenceOffer:
    """Server-held offer for an optional collect-evidence casting cost (CR 701.59a)."""

    payer: str
    cost: EvidenceCost
    selection: EvidenceSelection | None

    @property
    def can_pay(self) -> bool:
        return self.selection is not None

    def choice_schema(self, viewer: str) -> dict:
        """Non-payers receive no offer metadata or legal graveyard refs."""
        if viewer != self.payer:
            return {}
        if self.selection is None:
            return {
                "optional": True,
                "can_collect_evidence": False,
                "minimum_mana_value": self.cost.minimum,
                "zone": "graveyard",
                "destination": "exile",
                "legal_refs": [],
            }
        return {
            **self.selection.choice_schema(viewer),
            "optional": True,
            "can_collect_evidence": True,
        }

    def submit(
        self,
        host,
        actor: str,
        *,
        collect: bool,
        refs: list[str] | None = None,
        can_exile: Permission,
        replacement_selections=(),
    ) -> EvidencePaymentReceipt | None:
        """Resolve an optional decline or delegate payment to collect_evidence."""
        if actor != self.payer or type(collect) is not bool:
            raise GameRuleError("Invalid optional evidence response")
        if not collect:
            if refs is not None and refs != []:
                raise GameRuleError("Cannot supply evidence cards when declining")
            return None
        if self.selection is None or type(refs) is not list:
            raise GameRuleError("Invalid or insufficient evidence")
        return self.selection.submit(
            host,
            actor,
            refs,
            can_exile=can_exile,
            replacement_selections=replacement_selections,
        )


def offer_optional_evidence(
    host,
    payer: str,
    cost: EvidenceCost,
    *,
    can_exile: Permission,
    spell: StackItem | None = None,
) -> OptionalEvidenceOffer | None:
    """Build an optional collect-evidence offer; decline stays legal when unpayable."""
    if type(cost) is not EvidenceCost or type(payer) is not str or not callable(can_exile):
        raise GameRuleError("Malformed evidence instruction")
    if payer not in host.active_seats:
        return None
    if spell is not None and _live_spell(host, spell, payer) is None:
        return None
    selection = offer_evidence(host, payer, cost, can_exile=can_exile, spell=spell)
    return OptionalEvidenceOffer(payer, cost, selection)
