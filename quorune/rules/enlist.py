"""Enlist attack cost and reflexive trigger using canonical tap and scalar owners."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from ..entry_copy import copiable_oracle_id
from ..ability_fragments import canonical_ability_fragments
from ..enlist_model import EnlistSpec
from ..haste import summoning_sickness_prohibits_attack
from ..model import CardInstance, StackItem, enlist_offer_fields
from ..object_predicate import ObjectQuerySpec
from ..scalar_effect_amounts import _snapshot as _scalar_snapshot
from ..scalar_effect_amount_model import ScalarAmountOrigin, SCALAR_REFERENCE_CONTEXT
from ..errors import GameRuleError
from ..card_program_faces import program_matches_face
from .activation_costs import (
    FixedTapActivationCost, FixedTapCostPlan, commit_fixed_tap_cost, prepare_fixed_tap_cost,
)
from .enlist_shapes import ENLIST_OBSERVER_EVENT


@dataclass(frozen=True, slots=True)
class EnlistPlan:
    source: CardInstance
    donor: CardInstance
    tap: FixedTapCostPlan
    trigger_key: str
    donor_snapshot: Mapping[str, object]
    identify_donor: bool
    offered_keys: tuple[str, ...]

    def validate_for_commit(self, host) -> None:
        """Check all links before committing the first of several taps."""
        source = host.state.cards.get(self.tap.source_object_id)
        if (source is not self.source or source.zone != "battlefield"
                or source.logical_object_id != self.tap.source_logical_object_id
                or source.controller != self.tap.seat or source.phased_out):
            raise GameRuleError("Enlist attacker changed before payment")
        current_keys = _linked_trigger_keys(host, source)
        if self.trigger_key not in current_keys or self.offered_keys != current_keys:
            raise GameRuleError("Enlist trigger is no longer linked to this attacker")
        if self.tap.source_zone != "battlefield" or self.tap.cost != _EnlistChoice.fixed_tap_cost():
            raise GameRuleError("Invalid enlist tap cost")
        if len(self.tap.selected) != 1:
            raise GameRuleError("An enlist instance requires exactly one donor")
        candidate, = self.tap.selected
        donor = host.state.cards.get(candidate.object_id)
        if (donor is not self.donor or donor.ref != candidate.object_ref
                or donor.logical_object_id != candidate.logical_object_id
                or self.donor_snapshot["logical_object_id"] != candidate.logical_object_id
                or self.donor_snapshot["object_id"] != candidate.object_id
                or self.donor_snapshot["ref"] != candidate.object_ref
                or not _eligible_donor(host, self.tap.seat, donor)):
            raise GameRuleError("Enlist donor changed before payment")

    @property
    def link(self) -> tuple[str, str]:
        # Two attackers with the same printed ability each get a payment.
        return self.tap.source_logical_object_id, self.trigger_key


def _linked_trigger_keys(host, source: CardInstance) -> tuple[str, ...]:
    """Bind each payable printed instance before any donor is tapped."""
    count = enlist_count(host, source)
    if not count:
        return ()
    programs = host.semantics.programs_for_oracle(copiable_oracle_id(source))
    keys = [
        program.key
        for program in programs
        if program.provenance.get('template_id') == 'printed-enlist-reflexive-growth-v1'
        and host.semantic_program_is_current_trusted(program)
        and program_matches_face(host.card_record(source), program, source)
    ]
    # A partial binding would silently associate an instance with the
    # wrong program. Physical duplicates require distinct compiler keys.
    if len(keys) != count or any(type(key) is not str or not key for key in keys) or len(set(keys)) != count:
        return ()
    return tuple(sorted(keys))


def enlist_count(host, card: CardInstance) -> int:
    fragments = host._effective_card_data(card).get("ability_fragments", ())
    return sum(isinstance(spec, EnlistSpec) for spec in canonical_ability_fragments(fragments))


def _eligible_donor(host, seat: str, card: CardInstance) -> bool:
    """CR 702.154a. Attack-only permissions do not confer haste."""
    return (
        card.zone == "battlefield"
        and card.controller == seat
        and not card.tapped
        and not card.phased_out
        and card.attacking is None
        and "creature" in host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))[0]
        and not summoning_sickness_prohibits_attack(host, card)
    )


def enlist_candidates(host, seat):
    return tuple(card for card in host.state.cards.values() if _eligible_donor(host, seat, card))


def enlist_offer_rows(host, seat, candidates):
    cards = {card.ref: card for card in host.state.cards.values()}
    rows = []
    for candidate in candidates:
        ref = candidate["id"]
        keys = _linked_trigger_keys(host, cards[ref])
        if keys:
            row = {"value": str(ref), "label": str(candidate.get("name") or ref), "maximum": len(keys)}
            if len(keys) > 1 and enlist_offer_fields(host.state):
                row["instance_keys"] = list(keys)
            rows.append(row)
    if rows:
        legal = [card.ref for card in enlist_candidates(host, seat)]
        for row in rows:
            row["options"] = [{"value": ref, "label": ref} for ref in legal if ref != row["value"]]
    return rows


def _reserve_donor(card: CardInstance | None, unavailable: set[str]) -> CardInstance:
    """The declaration excludes every attacker and each already paid donor."""
    if card is None or card.object_id in unavailable:
        raise GameRuleError("Enlist requires a distinct eligible nonattacking creature")
    unavailable.add(card.object_id)
    return card


def _donor_snapshot(host, card: CardInstance):
    # Preserve the old zero default even for records containing cmc.
    data = host._effective_card_data(card)
    if "mana_value" not in data:
        data = {**data, "mana_value": 0}
    return _scalar_snapshot(host, card, characteristics=data)


@dataclass(frozen=True, slots=True)
class _EnlistAssignment:
    trigger_key: str
    donor_ref: str
    identify_donor: bool

    def __post_init__(self) -> None:
        if type(self.donor_ref) is not str or not self.donor_ref:
            raise GameRuleError("Enlist requires a distinct eligible nonattacking creature")


def _assignments(selection, keys: tuple[str, ...]) -> tuple[_EnlistAssignment, ...]:
    """Bind labels and links together before preparing any tap for this attacker."""
    if isinstance(selection, Mapping):
        if not selection or any(type(key) is not str or key not in keys for key in selection):
            raise GameRuleError("Enlist requires a current instance on this attacker")
        return tuple(_EnlistAssignment(key, selection[key], len(selection) > 1)
                     for key in keys if key in selection)
    refs = tuple(selection) if isinstance(selection, (list, tuple)) else (selection,)
    if not refs or len(refs) > len(keys):
        raise GameRuleError("Each enlist cost requires its own current trusted reflexive program")
    # Older commands hash unqualified labels even when two donors are paid.
    return tuple(_EnlistAssignment(key, ref, False)
                 for key, ref in zip(keys[:len(refs)], refs, strict=True))


class _EnlistChoice:
    @staticmethod
    def fixed_tap_cost() -> FixedTapActivationCost:
        return FixedTapActivationCost(
            count=1,
            another=True,
            predicate=ObjectQuerySpec(
                zones=("battlefield",), controller="$actor", types_all=("creature",),
                tapped=False, known_to_actor=True, exclude_ref="$source",
            ),
        )


def prepare_enlist_costs(host, seat, chosen, raw) -> tuple[EnlistPlan, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, Mapping) or any(type(ref) is not str or not ref for ref in raw):
        raise GameRuleError("Enlist must map attacking creature references to payments")
    attackers = {card.ref: card for card, _ in chosen}
    unavailable = {card.object_id for card in attackers.values()}
    eligible = {card.ref: card for card in enlist_candidates(host, seat)}
    offered = {}
    reservations: list[tuple[CardInstance, CardInstance, _EnlistAssignment]] = []
    for source_ref, selection in sorted(raw.items()):
        source = attackers.get(source_ref)
        if source is None:
            raise GameRuleError("Only a declared attacker may enlist")
        keys = _linked_trigger_keys(host, source)
        offered[source_ref] = keys
        for assignment in _assignments(selection, keys):
            donor = _reserve_donor(eligible.get(assignment.donor_ref), unavailable)
            reservations.append((source, donor, assignment))

    # A later duplicate or malformed payment invalidates the entire
    # declaration before any fixed tap plan or scalar snapshot is requested.
    plans = []
    for source, donor, assignment in reservations:
        tap = prepare_fixed_tap_cost(
            host, seat=seat, source=source, choice=_EnlistChoice(),
            response={"cost_cards": [assignment.donor_ref]},
        )
        snapshot = MappingProxyType(_donor_snapshot(host, donor))
        plans.append(EnlistPlan(source, donor, tap, assignment.trigger_key,
                                snapshot, assignment.identify_donor, offered[source.ref]))
    return tuple(plans)


def commit_enlist_costs(host, plans: tuple[EnlistPlan, ...]) -> None:
    # Each fixed-tap plan validates its own objects. Preflight the whole
    # declaration first so a stale later payment cannot tap an earlier donor.
    unavailable = {payment.tap.source_object_id for payment in plans}
    links = set()
    for payment in plans:
        payment.validate_for_commit(host)
        if payment.link in links:
            raise GameRuleError("An enlist instance cannot be paid twice")
        links.add(payment.link)
        _reserve_donor(payment.donor, unavailable)
    for payment in plans:
        commit_fixed_tap_cost(host, payment.tap)


def enlist_trigger_items(host, plans: tuple[EnlistPlan, ...]) -> list[StackItem]:
    result = []
    for payment in plans:
        source, card = payment.source, payment.donor
        seat, identity = payment.tap.seat, payment.tap.source_logical_object_id
        # Later declaration costs may have moved the donor. Never rebind
        # the scalar reference to a new incarnation of the same card.
        snapshot = dict(payment.donor_snapshot)
        if card.logical_object_id == snapshot["logical_object_id"] and card.zone == "battlefield":
            snapshot = _donor_snapshot(host, card)
        ref = host._next_ref("S")
        label = f"Enlist {source.ref}"
        if payment.identify_donor:
            label += f" with {snapshot['ref']}"
        result.append(StackItem(
            stack_id=host._stable_runtime_id("stack", ref),
            ref=ref,
            kind="triggered_ability",
            controller=seat,
            label=label,
            source_object_id=source.object_id,
            semantic_key=payment.trigger_key,
            visibility=list(host.seats),
            context={
                "source_logical_object_id": identity,
                "event": ENLIST_OBSERVER_EVENT,
                SCALAR_REFERENCE_CONTEXT: {ScalarAmountOrigin.EVENT_OBJECT.value: snapshot},
            },
        ))
        if host.semantics.programs_for_event(ENLIST_OBSERVER_EVENT):
            host._dispatch_semantic_event(
                ENLIST_OBSERVER_EVENT,
                {"card": source.ref, "controller": seat, "enlisted": snapshot["ref"]},
                sources=(source,), trigger_batch=result,
            )
    return result
