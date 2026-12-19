from __future__ import annotations

"""Typed Manifest state and ordinary printed-mana turn-up authority."""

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
