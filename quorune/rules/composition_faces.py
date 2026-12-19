from __future__ import annotations

"""Read-only physical face preparation for one retained composition."""

from collections.abc import Mapping
from dataclasses import dataclass,replace

from ..carddb import PhysicalLayout
from ..composition_storage import PermanentCompositionStorage
from ..continuous_effect_model import ContinuousObjectIdentity
from ..defined_token_faces import DefinedTransformingToken, defined_token_definition
from ..model import CardInstance
from ..permanent_composition import _validate_identity
from ..replacement.immutable import FrozenMap,thaw_value


def _retained_root(identity,root_state,before,after):
    if (not isinstance(identity,ContinuousObjectIdentity) or not isinstance(root_state,FrozenMap)
            or not isinstance(before,PermanentCompositionStorage) or not isinstance(after,PermanentCompositionStorage)
            or before.topology!=after.topology or before.merges!=after.merges
            or identity!=before.topology.object_identity):
        raise ValueError('Physical face preparation requires its exact retained topology')
    root=CardInstance.from_dict(thaw_value(root_state))
    if FrozenMap(root.to_dict())!=root_state or root.permanent_composition!=before:
        raise ValueError('Physical face preparation does not match its current root')
    validate_component_status(root, before)
    return root


def validate_component_status(root: CardInstance, storage: PermanentCompositionStorage) -> None:
    storage.validate_carrier(root)
    from ..morph import validate_retained_face_down_status

    for snapshot in storage.parts:
        if snapshot.card_state["face_down"]:
            validate_retained_face_down_status(snapshot.detached_card())
    if root.face_down is not storage.parts[0].card_state['face_down']:
        raise ValueError('A retained composition has the face status of its top component')


@dataclass(frozen=True,slots=True)
class PreparedCompositionTransform:
    object_identity: ContinuousObjectIdentity
    root_state: FrozenMap
    before: PermanentCompositionStorage
    after: PermanentCompositionStorage
    changed_refs: tuple[str,...]

    def __post_init__(self):
        _retained_root(self.object_identity,self.root_state,self.before,self.after)
        if (not isinstance(self.changed_refs,tuple) or not self.changed_refs
                or any(type(value) is not str or not value for value in self.changed_refs)
                or len(self.changed_refs)!=len(set(self.changed_refs))):
            raise ValueError('A composition transform requires its exact retained topology and changed physical faces')
        actual=tuple(first.card_state['ref'] for first,second in zip(self.before.parts,self.after.parts) if first!=second)
        if actual!=self.changed_refs:raise ValueError('Composition transform changes do not match its physical snapshots')
        for first,second in zip(self.before.parts,self.after.parts):
            if first==second:continue
            original=thaw_value(first.card_state);updated=thaw_value(second.card_state)
            previous=original.pop('active_face',None);current=updated.pop('active_face',None)
            if (original!=updated or type(current) is not str or not current or current==previous
                    or replace(second,card_state=first.card_state,copiable_values=first.copiable_values)!=first):
                raise ValueError('A physical transform changes only its face and derived copiable values')


def _component_characteristic_view(card,*,is_token):
    # A retained component contributes battlefield characteristics even
    # when the detached snapshot remembers its departure zone for replay.
    if card.zone != "battlefield":
        card = replace(card, zone="battlefield")
    if is_token and card.object_kind in {'card_copy','spell_copy'}:
        return replace(card,is_token=True,object_kind='token')
    return card


def allows_transform_destination(host, type_line: str) -> bool:
    """Shared destination check for ordinary and retained physical faces."""
    types, _, _ = host._type_parts(type_line)
    return not {"instant", "sorcery"}.intersection(types)


def allows_token_transform(host, definition: DefinedTransformingToken) -> bool:
    # Version 1 already rejects nonpermanent faces when decoding the definition.
    return definition.schema_version == 1 or all(
        allows_transform_destination(host, face.type_line)
        for face in (definition.front, definition.back)
    )


def physical_token_faces(host, card: CardInstance) -> DefinedTransformingToken | None:
    """Use the same token creation identity for transform and turn-down."""
    definition = defined_token_definition(_component_characteristic_view(card, is_token=True))
    if definition is None and card.object_kind in {"card_copy", "spell_copy"}:
        record = host.card_db.by_oracle_id(card.oracle_id)
        if record is not None and len(record.faces) > 1:
            raise ValueError("Copied-spell double faces require their explicit physical token definition")
    return definition


def physical_face_record(host, oracle_id: str):
    record = host.card_db.by_oracle_id(oracle_id)
    if record is None:
        raise ValueError("Physical face definition is absent from the pinned database")
    return record


def _next_physical_face(host,card,*,is_token):
    if card.face_down:return None
    if is_token:
        definition = physical_token_faces(host, card)
        if definition is None:
            return None
        current=definition.current_face(card.active_face)
        other=definition.other_face(current.name)
        if not allows_token_transform(host, definition):
            return None
        return other.name
    record=host.card_db.by_oracle_id(card.oracle_id)
    faces = physical_card_transform_faces(host, card, record)
    return faces[1] if faces else None


def is_double_faced_layout(layout: str) -> bool:
    """Full sides only. A meld card has a partial reverse."""
    return PhysicalLayout.read(layout).double_faced


def _printed_pair(faces) -> tuple[tuple[str, str], tuple[str, str]]:
    """Read two pinned identities, whether opposite sides or flip halves."""
    def identity(face):
        if not isinstance(face, Mapping):
            raise ValueError("Printed face must be a mapping")
        name, types = face.get("name"), face.get("type_line")
        if any(not isinstance(value, str) or not value.strip() or value != value.strip()
               for value in (name, types)):
            raise ValueError("Turn-up front-face identity and types must be pinned")
        return name, types

    front, back = map(identity, faces)
    if front[0] == back[0]:
        raise ValueError("Stored physical face does not match the pinned card definition")
    return front, back


@dataclass(frozen=True, slots=True)
class _PhysicalSides:
    """Two full physical sides, independent of current copy values and visibility."""

    front: tuple[str, str]
    back: tuple[str, str]

    @classmethod
    def read(cls, record, *, require_pair=False) -> _PhysicalSides | None:
        if record is None or not is_double_faced_layout(record.layout):
            return None
        if len(record.faces) != 2:
            if require_pair:
                raise ValueError("Turn-up double faces require their pinned front face")
            return None
        return cls(*_printed_pair(record.faces))


def has_full_printed_sides(record) -> bool:
    """Only complete, distinguishable physical sides qualify for DFC searches."""
    try:
        return _PhysicalSides.read(record) is not None
    except ValueError:
        return False


def physical_card_transform_faces(host, card, record):
    """Read the actual card orientation independently of copied characteristics."""
    if card.face_down:
        return None
    sides = _PhysicalSides.read(record)
    if sides is None:
        return None
    current = card.active_face or sides.front[0]
    if current not in (sides.front[0], sides.back[0]):
        raise ValueError("Stored physical face does not match the pinned card definition")
    destination, types = sides.back if current == sides.front[0] else sides.front
    if not allows_transform_destination(host, types):
        return None
    return current, destination


def prepare_composition_transform(host,identity,*,expected_transform_count):
    _validate_identity(identity)
    if type(expected_transform_count) is not int or expected_transform_count<0:
        raise ValueError('A composition transform requires its source count snapshot')
    root=host.state.cards.get(identity.object_id)
    if (root is None or root.logical_object_id!=identity.logical_object_id or root.zone!='battlefield'
            or root.permanent_composition is None):
        raise ValueError('A composition transform requires its retained current battlefield carrier')
    from ..permanent_transform import _has_live_transform_prohibition
    if type(root.transform_count) is not int or root.transform_count < 0:
        raise ValueError("Malformed composition transform count")
    if (root.phased_out or root.face_down or root.transform_count != expected_transform_count
            or _has_live_transform_prohibition(host, root)):
        return None
    storage=root.permanent_composition;storage.validate_carrier(root)
    updated=[];changed=[]
    for snapshot,component in zip(storage.parts,storage.topology.components):
        card=snapshot.detached_card()
        face=_next_physical_face(host,card,is_token=component.is_token)
        if face is None:updated.append(snapshot);continue
        card.active_face=face
        values=host._copyable_characteristics(_component_characteristic_view(card,is_token=component.is_token))
        updated.append(replace(snapshot,card_state=FrozenMap(card.to_dict()),copiable_values=FrozenMap(values)))
        changed.append(card.ref)
    if not changed:return None
    return PreparedCompositionTransform(identity,FrozenMap(root.to_dict()),storage,
        replace(storage,parts=tuple(updated)),tuple(changed))


def _turned_up_snapshot_card(snapshot,viewers):
    from ..zone_object_state import turn_card_face_up
    original=snapshot.detached_card()
    card=replace(original,zone='battlefield')
    turn_card_face_up(card,viewers=viewers)
    return replace(card,zone=original.zone)


@dataclass(frozen=True,slots=True)
class PreparedCompositionFaceUp:
    object_identity: ContinuousObjectIdentity
    root_state: FrozenMap
    before: PermanentCompositionStorage
    after: PermanentCompositionStorage
    viewers: tuple[str,...]
    blocked_refs: tuple[str,...]=()

    def __post_init__(self):
        root=_retained_root(self.object_identity,self.root_state,self.before,self.after)
        if (not root.face_down or not isinstance(self.viewers,tuple) or not self.viewers
                or any(type(value) is not str or not value for value in self.viewers)
                or len(self.viewers)!=len(set(self.viewers))
                or not isinstance(self.blocked_refs,tuple)
                or any(type(value) is not str for value in self.blocked_refs)
                or len(self.blocked_refs)!=len(set(self.blocked_refs))
                or set(self.blocked_refs)-{part.card_state['ref'] for part in self.before.parts}):
            raise ValueError('Face-up preparation requires its face-down root, viewers and physical refusal scope')
        if self.blocked_refs:
            if self.after!=self.before:raise ValueError('A refused turn-up cannot change any physical part')
            return
        for first,second in zip(self.before.parts,self.after.parts):
            if not first.card_state['face_down']:
                if first!=second:raise ValueError('Turning up cannot change an already face-up component')
                continue
            expected=_turned_up_snapshot_card(first,self.viewers)
            expected.active_face=second.card_state['active_face']
            if (FrozenMap(expected.to_dict())!=second.card_state
                    or replace(second,card_state=first.card_state,copiable_values=first.copiable_values)!=first):
                raise ValueError('Turning up changes only face status, reveal metadata and derived copiable values')

    @property
    def can_turn_face_up(self):return not self.blocked_refs


def _flip_half(record, flipped: bool) -> tuple[str, str]:
    if type(flipped) is not bool or len(record.faces) != 2:
        raise ValueError("Flip components require two halves and a retained boolean status")
    return _printed_pair(record.faces)[int(flipped)]


def _flip_values(host, card, flipped: bool):
    from .copied_flip_faces import FLIPPED_STATUS

    # A stack snapshot keeps its original zone for departure and replay.
    view = replace(card, zone="battlefield", annotations={**card.annotations, FLIPPED_STATUS: flipped})
    return FrozenMap(host._copyable_characteristics(view))


def project_flip_component(host, snapshot, *, flipped: bool):
    if (snapshot.card_state["face_down"] or snapshot.stack_kind == "spell_copy"
            or snapshot.card_state["is_token"] or snapshot.card_state["object_kind"] in {"spell_copy", "card_copy"}):
        return snapshot
    card = snapshot.detached_card()
    record = physical_face_record(host, card.oracle_id)
    if record.layout != "flip":
        return snapshot
    card.active_face, _ = _flip_half(record, flipped)
    return replace(snapshot, card_state=FrozenMap(card.to_dict()),
                   copiable_values=_flip_values(host, card, flipped))


def project_flipped_components(host, storage: PermanentCompositionStorage, *,
                               flipped: bool) -> PermanentCompositionStorage:
    """Rebuild visible flip halves without revealing buried face-down cards."""
    if type(flipped) is not bool:
        raise ValueError("Composition flip status must be boolean")
    return replace(storage, parts=tuple(
        project_flip_component(host, snapshot, flipped=flipped)
        for snapshot in storage.parts
    ))


def retained_flip_status(host, root: CardInstance) -> bool:
    from .copied_flip_faces import FLIPPED_STATUS, current_flipped_status

    # A carrier can retain the Oracle id of a buried token.
    if FLIPPED_STATUS not in root.annotations and root.active_face is None:
        return False
    return current_flipped_status(host, root)


def _physical_turn_up_face(host,card,*,is_token,flipped=None,record=None):
    if is_token:
        if not card.face_down:return card.active_face,''
        definition=defined_token_definition(_component_characteristic_view(card,is_token=True))
        if definition is None:
            if not card.is_token:raise ValueError('Turning up a captured copied spell requires its represented physical creation faces')
            return card.active_face,''
        return definition.front.name,definition.front.type_line
    if record is None:record=physical_face_record(host, card.oracle_id)
    sides = _PhysicalSides.read(record, require_pair=True)
    if sides is not None:
        return sides.front
    if record.layout=='flip':return _flip_half(record, flipped)
    return card.active_face,record.type_line


def prepare_composition_face_up(host,identity):
    _validate_identity(identity)
    root=host.state.cards.get(identity.object_id)
    if (root is None or root.logical_object_id!=identity.logical_object_id or root.zone!='battlefield'
            or root.permanent_composition is None):
        raise ValueError('Face-up preparation requires its retained current battlefield carrier')
    if root.phased_out or not root.face_down:return None
    storage=root.permanent_composition;validate_component_status(root, storage)
    viewers=tuple(host.seats)
    flipped=retained_flip_status(host,root)
    parts=tuple(zip(storage.parts,storage.topology.components,strict=True))
    records=tuple(None if component.is_token else physical_face_record(host, snapshot.card_state["oracle_id"])
                  for snapshot,component in parts)
    physical=tuple(_physical_turn_up_face(host,snapshot.detached_card(),is_token=component.is_token,
                                          flipped=flipped,record=record)
                   for (snapshot,component),record in zip(parts,records,strict=True))
    blocked=tuple(snapshot.card_state['ref'] for snapshot,component,(_face,type_line)
        in zip(storage.parts,storage.topology.components,physical)
        if not component.is_token and {'instant','sorcery'}.intersection(host._type_parts(type_line)[0]))
    if blocked:return PreparedCompositionFaceUp(identity,FrozenMap(root.to_dict()),storage,storage,viewers,blocked)
    updated=[]
    for (snapshot,component),(face,_type_line),record in zip(parts,physical,records,strict=True):
        if not snapshot.card_state['face_down']:updated.append(snapshot);continue
        card=_turned_up_snapshot_card(snapshot,viewers);card.active_face=face
        if record is not None and record.layout == "flip":
            values = _flip_values(host, card, flipped)
        else:
            values = FrozenMap(host._copyable_characteristics(
                _component_characteristic_view(card,is_token=component.is_token)))
        updated.append(replace(snapshot,card_state=FrozenMap(card.to_dict()),copiable_values=values))
    return PreparedCompositionFaceUp(identity,FrozenMap(root.to_dict()),storage,
        replace(storage,parts=tuple(updated)),viewers)
