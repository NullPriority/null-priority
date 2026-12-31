from __future__ import annotations

"""Typed Manifest state and ordinary printed-mana turn-up authority."""

from contextvars import ContextVar
from dataclasses import dataclass
import re
from typing import Any, Mapping

from .activation_mana_cost import ActivationManaCostOption, fixed_complex_activation_mana_options
from .morph import (
    CLOAK_CHARACTERISTIC_METHOD,
    MORPH_FACE_DOWN_ANNOTATION,
    MORPH_CAST_METHOD,
    face_down_characteristics,
)
from .util import mana_cost_to_vector

MANIFEST_CAPABILITY = 'keyword_action.manifest.card'
MANIFEST_DREAD_CAPABILITY = 'keyword_action.manifest_dread'
MANIFEST_ATTACHMENT_CAPABILITY = "keyword_action.manifest_dread.attach_equipment"
MANIFEST_ATTACHMENT_VERSION = "manifest_attachment_version"
MANIFEST_AURA_VERSION = "manifest_aura_version"
MANIFEST_AURA_CAPABILITY = "keyword_action.manifest.attach_aura"
MANIFEST_AURA_RESULT = "manifested_aura_binding"
MANIFEST_AURA_MARKER = "manifest_aura_incarnation"


def is_manifest_aura(card):
    return (MANIFEST_AURA_MARKER in card.annotations and card.zone == "battlefield"
            and card.annotations[MANIFEST_AURA_MARKER] == card.logical_object_id)


def commit_manifest_aura(cards, effect):
    source = effect.get("source")
    binding = effect.get(MANIFEST_AURA_RESULT)
    identity = binding.get("source") if isinstance(binding, Mapping) else None
    if (type(source) is not str or not source or type(identity) is not str
            or identity.rpartition("@")[0] != source or not identity.rpartition("@")[2].isdecimal()
            or effect != {"op": "attach", "attachment_kind": "aura", "source": source,
                          MANIFEST_AURA_RESULT: {"source": identity}}):
        raise ValueError("Manifest Aura requires the original source incarnation")
    card = cards.get(source)
    if card and card.logical_object_id == identity and card.zone == "battlefield" and not card.phased_out:
        card.annotations[MANIFEST_AURA_MARKER] = identity


MANIFEST_ATTACHMENT_RESULT = "manifested_equipment_binding"
MANIFEST_COUNTERS_FIELD = "manifest_result_counters"
MANIFEST_COUNTERS_OPERATION = "place_manifest_result_counters"
MANIFEST_COUNTERS_CAPABILITY = "keyword_action.manifest.result_counters"
MANIFEST_TOP_TWO_CAPABILITY = "keyword_action.manifest.top_two"
MANIFEST_HAND_CAPABILITY = "keyword_action.manifest.current_controller_hand"
MANIFEST_MARKER = 'manifested_card'
CLOAK_MARKER = 'cloaked_card'


@dataclass(frozen=True, slots=True)
class ManifestTurnUpSpec:
    cost_text: str
    requirements_dict: Mapping[str, int]
    method: str = 'manifest'
    mana_cost_options: tuple[ActivationManaCostOption, ...] = ()
    printed_cost: str = ""


def manifest_characteristics():
    # Manifest uses the plain mask, with no cast marker or ward (CR 701.40a).
    return face_down_characteristics(MORPH_CAST_METHOD)


def library_face_down_annotations(*, cloaked: bool) -> dict[str, Any]:
    marker = CLOAK_MARKER if cloaked else MANIFEST_MARKER
    characteristics = cloak_characteristics() if cloaked else manifest_characteristics()
    return {marker: {"schema_version": 1}, MORPH_FACE_DOWN_ANNOTATION: characteristics}


def _shuffle_exiled_members(host, members):
    from .rules.engine_exile_piles import exile_pile_rng_state, persist_exile_pile_rng_state
    from .rules.exile_piles import ExilePileRngState

    if len(members) > 1:
        stream = "shuffled_manifest"
        state = exile_pile_rng_state(host, stream_key=stream) or ExilePileRngState.from_seed(
            host.state.config.seed, instruction_key="exile_pile_rng:" + stream, seat="engine",
        )
        rng = state.to_random()
        rng.shuffle(members)
        persist_exile_pile_rng_state(host, stream_key=stream, rng_state=ExilePileRngState.from_random(rng))
    # Issue public markers in shuffled order, independent of origin or owner.
    occupied = {card.ref for card in host.state.cards.values()}
    for card, _ in members:
        ref = host._next_ref("manifest")
        while ref in occupied:
            ref = host._next_ref("manifest")
        card.ref = ref
        occupied.add(ref)


@dataclass(slots=True)
class _ExileCommit:
    batch: ManifestExileBatch
    expected: dict[str, int]
    committed: dict[str, str]
    originals: dict[str, Any]


_pile_commit: ContextVar[_ExileCommit | None] = ContextVar("manifest_pile_commit", default=None)
_pile_entry = ContextVar("manifest_pile_entry", default=None)


def authorized_manifest_exile_entry(card, controller):
    """Only a live member within its own synchronous entry transaction."""
    claim = _pile_entry.get()
    return (claim is not None and card.zone == "exile" and card.face_down
            and card.object_kind == "card" and not card.is_token
            and claim == (card.object_id, card.logical_object_id, controller))


@dataclass(frozen=True, slots=True)
class ManifestExileBatch:
    stack_ref: str
    actor: str
    source_identity: str

    def resolving_item(self, host):
        from .errors import GameRuleError
        from .rules.manifest_shapes import shuffled_pile_effect, validate_manifest_result_envelope

        item = next((row for row in host.state.stack if row.ref == self.stack_ref), None)
        if item is None or item.controller != self.actor or self.actor not in host.active_seats:
            raise GameRuleError("Shuffled manifest lost its resolving controller")
        context = item.context
        program = host.semantics.get(item.semantic_key)
        if (item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.targets
                or context.get("currently_resolving") is not True or context.get("event") != "damage.dealt"
                or context.get("target_kind") != "player" or context.get("combat") is not True
                or type(context.get("amount")) is not int or context["amount"] <= 0
                or context.get("source_zone") != "battlefield" or not item.source_object_id
                or context.get("source_object_id") != item.source_object_id
                or context.get("source_logical_object_id") != self.source_identity
                or not isinstance(self.source_identity, str)
                or self.source_identity.rpartition("@")[0] != item.source_object_id
                or not self.source_identity.rpartition("@")[2].isdecimal()
                or program is None or not host.semantic_program_is_current_trusted(program)
                or tuple(program.effects) != (shuffled_pile_effect(),)):
            raise GameRuleError("Shuffled manifest requires its trusted combat damage occurrence")
        validate_manifest_result_envelope(program)
        return item

    def changes(self, host):
        from .errors import GameRuleError

        item = self.resolving_item(host)
        source = host.state.cards.get(item.source_object_id)
        changes = []
        if (source is not None and source.zone == "battlefield" and not source.phased_out
                and source.logical_object_id == self.source_identity):
            changes.append((source.object_id, "exile"))
        library = host.state.players[self.actor].zones["library"]
        if library:
            top = host.state.cards[library[-1]]
            if top.zone != "library" or top.owner != self.actor or top.object_kind != "card":
                raise GameRuleError("Shuffled manifest requires the actual top library card")
            changes.append((top.object_id, "exile"))
        return tuple(changes)

    def validate(self, host, changes):
        from .errors import GameRuleError

        if not changes or tuple(changes) != self.changes(host):
            raise GameRuleError("Shuffled manifest membership changed")

    def authorizes_departure(self, card):
        commit = _pile_commit.get()
        return (commit is not None and commit.batch is self and commit.originals.get(card.object_id) is card
                and commit.expected.get(card.object_id) == card.zone_change_counter + 1
                and card.object_id not in commit.committed and card.zone in {"battlefield", "library"})

    def grant_committed(self, card):
        from .errors import GameRuleError
        from .zone_object_state import mark_library_card_exiled_face_down

        commit = _pile_commit.get()
        if (commit is None or commit.batch is not self or commit.originals.get(card.object_id) is not card
                or commit.expected.pop(card.object_id, None) != card.zone_change_counter):
            raise GameRuleError("Unexpected or duplicate shuffled exile movement")
        if card.zone == "exile" and card.object_kind == "card" and not card.is_token:
            mark_library_card_exiled_face_down(card, viewer=None)
            commit.committed[card.object_id] = card.logical_object_id

    def resolve(self, host, *, pending=None, selection=None):
        from .errors import GameRuleError
        from .replacement.immutable import immutable_fingerprint
        from .replacement_effects import ReplacementChoiceRequired
        from .zone_transitions import ZoneTransitionOwner

        item = self.resolving_item(host)
        receipt = item.context.get(PILE_ORDER)
        if pending is None:
            if receipt is not None or selection is not None:
                raise GameRuleError("A pending manifest replacement cannot restart the pile")
        elif (not isinstance(pending, Mapping) or selection is None
              or receipt != immutable_fingerprint(pending)
              or pending.get("origin") != [self.stack_ref, self.actor, self.source_identity]):
            raise GameRuleError("Shuffled manifest lost its bound replacement receipt")
        else:
            del item.context[PILE_ORDER]
        if pending is None or pending["stage"] == "exile":
            changes = self.changes(host)
            cards = [host.state.cards[oid] for oid, _ in changes]
            if pending is not None and pending["members"] != _member_snapshots(cards):
                raise GameRuleError("The cards awaiting simultaneous exile changed")
            if not changes:
                return
            arrivals = {card.object_id: card.zone_change_counter + 1 for card in cards}
            originals = {card.object_id: card for card in cards}
            committed = {}
            token = _pile_commit.set(_ExileCommit(self, arrivals, committed, originals))
            try:
                try:
                    ZoneTransitionOwner(host).move_cards_simultaneously(
                        changes, reason="Exile a face-down pile", private_top_exile=self, log=False,
                        replacement_selections=_pile_selections(pending, selection),
                    )
                except ReplacementChoiceRequired as required:
                    raise ManifestOrderRequired(required, "exile", cards, pending, selection) from required
            finally:
                _pile_commit.reset(token)
            members = [(host.state.cards[oid], identity) for oid, identity in committed.items()]
            _shuffle_exiled_members(host, members)
            cards = [card for card, _ in members]
            pending = selection = None
        else:
            cards = [host.state.cards.get(row["object"]) for row in pending["members"]]
            if (pending["stage"] != "entry" or not 1 <= len(cards) <= 2 or any(
                    card is None or card.zone != "exile" or not card.face_down for card in cards)
                    or len({card.object_id for card in cards}) != len(cards)
                    or pending["members"] != _member_snapshots(cards)):
                raise GameRuleError("The shuffled exile members changed")
            committed = {card.object_id: card.logical_object_id for card in cards}

        originals = {card.object_id: card for card in cards}
        token = _pile_commit.set(_ExileCommit(self, {}, committed, originals))
        try:
            for index, card in enumerate(cards):
                try:
                    self.enter(host, card, committed[card.object_id], *_pile_selections(pending, selection))
                except ReplacementChoiceRequired as required:
                    raise ManifestOrderRequired(required, "entry", cards[index:], pending, selection) from required
                pending = selection = None
        finally:
            _pile_commit.reset(token)

    def enter(self, host, card, identity, *selections):
        from .errors import GameRuleError
        from .zone_transitions import ZoneTransitionOwner

        commit = _pile_commit.get()
        if (commit is None or commit.batch is not self or commit.expected
                or host.state.cards.get(card.object_id) is not card
                or commit.committed.pop(card.object_id, None) != identity):
            raise GameRuleError("Shuffled manifest requires a single committed exile")
        token = _pile_entry.set((card.object_id, identity, self.actor))
        try:
            if not authorized_manifest_exile_entry(card, self.actor):
                raise GameRuleError("Shuffled manifest lost its exiled incarnation")
            ZoneTransitionOwner(host).move_card(
                card.object_id, "battlefield", controller=self.actor, manifest_entry=True,
                semantic_events=True, log=False, reason="Manifest a shuffled card", replacement_selections=selections,
            )
        finally:
            _pile_entry.reset(token)


PILE_ORDER = "_manifest_pending_order"


def _member_snapshots(cards):
    return [{"object": card.object_id, "identity": card.logical_object_id, "ref": card.ref,
             "owner": card.owner, "zone": card.zone, "stamp": card.zone_timestamp, "oracle": card.oracle_id}
            for card in cards]


def _pile_selections(pending, selection):
    return () if pending is None else (*pending["selections"], selection)


class ManifestOrderRequired(Exception):
    """Only the unresolved suffix and the current member's prior answers survive suspension."""

    def __init__(self, required, stage, cards, pending, selection):
        super().__init__(str(required))
        self.required = required
        self.checkpoint = {"stage": stage, "members": _member_snapshots(cards),
                           "selections": list(_pile_selections(pending, selection))}


def face_down_entry_source_zone(zone: str, *, cloaked: bool) -> bool:
    from .native_rules import native

    return native.EntryCharacteristicPlans.face_down_entry_source_zone(zone, cloaked)


def prepare_manifest_entry_replacement(host, card, *, controller, characteristics, selections, cloaked=False):
    from copy import deepcopy
    from .semantic_runtime.zone_replacements import capture_zone_change_replacement_snapshot, prepare_zone_change_replacement_snapshot
    from .zone_trigger_events import ZoneTransitionKind
    prospective = deepcopy(card)
    prospective.face_down = True
    prospective.annotations.update(library_face_down_annotations(cloaked=cloaked))
    if card.zone == "graveyard" and not cloaked:
        prospective.annotations.pop(MANIFEST_MARKER, None)
    snapshot = capture_zone_change_replacement_snapshot(host, ((card.object_id, 'battlefield'),),
        destination_controllers={card.object_id: controller}, entry_characteristics={card.object_id: characteristics},
        face_down_entry_objects={card.object_id: prospective}, requested_tapped={card.object_id: False},
        entry_pay_life={card.object_id: False}, transition_kinds={card.object_id: ZoneTransitionKind.ORDINARY})
    return prepare_zone_change_replacement_snapshot(snapshot, selections=selections)[card.object_id]


def cloak_characteristics():
    return face_down_characteristics(CLOAK_CHARACTERISTIC_METHOD)


def _has_library_mask(card: Any, marker: str) -> bool:
    from .morph import MorphError, validated_face_down_mask

    if not isinstance(card.annotations, Mapping) or marker not in card.annotations:
        return False
    try:
        validated_face_down_mask(card)
    except MorphError:
        return False
    return True


def has_cloak_mask(card: Any) -> bool:
    return _has_library_mask(card, CLOAK_MARKER)


def is_cloaked(card: Any) -> bool:
    return card.zone == "battlefield" and has_cloak_mask(card)


def is_manifested(card: Any) -> bool:
    return card.zone == "battlefield" and _has_library_mask(card, MANIFEST_MARKER)


def manifest_turn_up_spec(host: Any, seat: str, card: Any):
    return _library_turn_up_spec(host, seat, card, method="manifest")


def cloak_turn_up_spec(host: Any, seat: str, card: Any):
    return _library_turn_up_spec(host, seat, card, method="cloak")


def _library_turn_up_spec(host, seat, card, *, method):
    from .morph import public_face_down_method

    if (card.zone != "battlefield" or card.controller != seat or card.phased_out is not False
            or public_face_down_method(card) != method):
        return None
    cards = getattr(getattr(host, "state", None), "cards", None)
    if isinstance(cards, Mapping) and cards.get(card.object_id) is not card:
        return None
    return physical_manifest_turn_up_spec(host, card, method=method)


def _printed_creature_price(type_line: str, cost: str, *, type_parts, method: str) -> ManifestTurnUpSpec | None:
    """Quote the physical card using the same payment alternatives for either mask."""
    if method not in {"manifest", "cloak"} or "creature" not in type_parts(type_line)[0]:
        return None
    if not cost or not re.fullmatch(r"(?:\{[A-Z0-9/]+\})+", cost, re.ASCII | re.I):
        return None
    # Outside the stack X contributes zero (CR 107.3g). No mana cost is distinct from {0}.
    ordinary = cost.upper().replace("{X}", "{0}")
    requirements, symbols = mana_cost_to_vector(ordinary)
    options = fixed_complex_activation_mana_options(requirements, symbols)
    if symbols and not options:
        return None
    return ManifestTurnUpSpec(ordinary, requirements, method, options, cost)


def _manifest_source_is_complete(host,oracle_id):
    from .card_programs import bind_card_program_runtime
    from .rules.capabilities import load_default_capability_registry
    registry = load_default_capability_registry()
    program = host.semantics.card_program_for_oracle(oracle_id)
    if program is None:
        return False
    return bind_card_program_runtime(program,capability_registry=registry,
        profile=host.state.config.review_profile)['strict_capability_ready']


def physical_manifest_turn_up_spec(host, card, *, method="manifest") -> ManifestTurnUpSpec | None:
    """Read the physical creature card's printed front, independently of copy/type effects."""
    from .morph import physical_face_down_record

    record = physical_face_down_record(host, card)
    if record is None:
        return None
    if record.faces:
        if record.layout not in {"transform", "modal_dfc", "adventure"} or len(record.faces) != 2:
            return None
        face = record.faces[0]
        if not isinstance(face, Mapping):
            return None
        type_line = face.get("type_line")
        cost = face.get("mana_cost")
    else:
        if record.layout != "normal":
            return None
        type_line = record.type_line
        cost = record.mana_cost or ""
    if type(type_line) is not str or type(cost) is not str:
        return None
    spec = _printed_creature_price(type_line, cost, type_parts=host._type_parts, method=method)
    return spec if spec is not None and _manifest_source_is_complete(host, record.oracle_id) else None


__all__ = ['MANIFEST_CAPABILITY', 'MANIFEST_DREAD_CAPABILITY', 'MANIFEST_MARKER',
    'manifest_characteristics', 'is_manifested', 'manifest_turn_up_spec']
