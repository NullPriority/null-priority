"""Atomic face-status changes and physical face changes for composed permanents."""
from .errors import GameRuleError
from .rules.composition_faces import PreparedCompositionTransform,prepare_composition_transform


def commit_composition_transform(owner,prepared):
    if not isinstance(prepared,PreparedCompositionTransform):
        raise GameRuleError('Physical transform preparation is missing')
    with owner.host.transaction():
        try:
            current=prepare_composition_transform(owner.host,prepared.object_identity,
                expected_transform_count=prepared.root_state.get('transform_count',0))
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
        if current!=prepared:
            raise GameRuleError('Physical transform preparation is stale or changed')
        root=owner.state.cards[prepared.object_identity.object_id]
        root.permanent_composition=prepared.after
        root.transform_count+=1
        prepared.after.validate_carrier(root)
        from .characteristic_read_frames import invalidate_characteristic_reads
        invalidate_characteristic_reads(owner.host)
        return prepared.after


def prepare_composition_transform_instruction(host,card,*,expected_transform_count,day_night_instruction):
    from .composition_characteristics import composition_day_night_bound_modes
    from .continuous_effect_model import ContinuousObjectIdentity
    if day_night_instruction or composition_day_night_bound_modes(host,card):
        return None
    return prepare_composition_transform(host,
        ContinuousObjectIdentity(card.object_id,card.logical_object_id),
        expected_transform_count=expected_transform_count)


def current_face_up_subject(state, card):
    """Bind payment and prospective resolution to the same physical permanent."""
    from .replacement.face_status_copy import face_up_copy_subject
    from copy import deepcopy
    from .manifest import CLOAK_MARKER, MANIFEST_MARKER
    from .morph import (EFFECT_FACE_DOWN_ANNOTATION, MORPH_FACE_DOWN_ANNOTATION,
                        MORPH_METHOD_ANNOTATION, MorphError, validate_retained_face_down_status)

    if (state.cards.get(card.object_id) is not card or card.zone != "battlefield"
            or card.phased_out is not False):
        raise GameRuleError("Face-up subject changed before commitment")
    try:
        validate_retained_face_down_status(card)
        keys = (CLOAK_MARKER, MANIFEST_MARKER, EFFECT_FACE_DOWN_ANNOTATION,
                MORPH_FACE_DOWN_ANNOTATION, MORPH_METHOD_ANNOTATION, "copy_overrides")
        status = tuple((key, deepcopy(card.annotations[key])) for key in keys if key in card.annotations)
        return (face_up_copy_subject(card), status, card.printed_name, card.object_id, card.oracle_id, card.owner,
                card.active_face, card.object_kind, card.is_token, card.permanent_composition,
                tuple(card.known_to), tuple(card.revealed_to), card.transform_count, card.shared_type_doors)
    except (MorphError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc


def commit_face_up_status(owner,card,*,viewers,copy_selections=(),prospective_composition=None):
    from .entry_results import begin_face_status_copy
    from .errors import StateInvariantError
    from .face_status_timestamp_model import planned_face_up_timestamp
    from .model import CardInstance
    from .semantic_runtime.entry_copy import resolve_face_up_copy
    from .zone_object_state import turn_card_face_up

    if not isinstance(card, CardInstance):
        raise GameRuleError('Turning face up requires its exact current object')
    try:
        timestamp=planned_face_up_timestamp(owner.state)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    # A pending replacement may suspend. Project the actual status transition
    # on detached annotations without spending a timestamp or disclosing live data.
    from copy import deepcopy
    subject = current_face_up_subject(owner.state, card)
    viewers = tuple(viewers)
    before = deepcopy(card.annotations)
    # Keep mutable disclosure lists and counters private to the preview.
    preview = deepcopy(card, {id(card.permanent_composition): card.permanent_composition})
    preview.permanent_composition = prospective_composition
    turn_card_face_up(preview, viewers=viewers)
    result=resolve_face_up_copy(owner.host,card,preview=preview,selections=copy_selections)
    if (current_face_up_subject(owner.state, card) != subject or card.annotations != before
            or planned_face_up_timestamp(owner.state) != timestamp):
        raise GameRuleError("Face-up replacement subject changed before commitment")
    turn_card_face_up(card,viewers=viewers,timestamp=timestamp)
    from .semantic_runtime.p2_bounce_exile_03_runtime import expire_cybership_cyberman_effect
    expire_cybership_cyberman_effect(owner.state, card)
    if timestamp is not None and owner.next_timestamp()!=timestamp:
        raise StateInvariantError('Face-up timestamp changed during commitment')
    if result is not None and result.values is not None:
        begin_face_status_copy(card, result.values)


def commit_composition_face_up(owner,prepared,*,copy_selections=()):
    from .rules.composition_faces import PreparedCompositionFaceUp,prepare_composition_face_up
    if not isinstance(prepared,PreparedCompositionFaceUp):
        raise GameRuleError('Physical face-up preparation is missing')
    with owner.host.transaction():
        try:current=prepare_composition_face_up(owner.host,prepared.object_identity)
        except ValueError as exc:raise GameRuleError(str(exc)) from exc
        if current!=prepared:raise GameRuleError('Physical face-up preparation is stale or changed')
        root=owner.state.cards[prepared.object_identity.object_id]
        if not prepared.can_turn_face_up:
            from dataclasses import replace
            from .replacement.immutable import FrozenMap
            parts=[];disclosed=[]
            for part in prepared.before.parts:
                if not part.card_state['face_down']:parts.append(part);continue
                card=part.detached_card()
                card.known_to=sorted(set(card.known_to).union(prepared.viewers))
                parts.append(replace(part,card_state=FrozenMap(card.to_dict())))
                disclosed.append({'object':card.ref,'oracle_id':card.oracle_id,'card':card.printed_name})
            root.permanent_composition=replace(prepared.before,parts=tuple(parts))
            owner.reveal_face_up_refusal(root,viewers=prepared.viewers,components=tuple(disclosed))
            root.permanent_composition.validate_carrier(root)
            return root.permanent_composition
        owner._turn_face_up_status(root,viewers=prepared.viewers,copy_selections=copy_selections,
                                   prospective_composition=prepared.after)
        root.permanent_composition=prepared.after
        prepared.after.validate_carrier(root)
        return prepared.after


def commit_face_down_status(owner, card):
    """Resolve the complete physical face-down change at the canonical timestamp."""
    from dataclasses import replace
    from .errors import StateInvariantError
    from .face_status_timestamp_model import planned_face_up_timestamp
    from .model import CardInstance
    from .replacement.immutable import FrozenMap
    from .rules.composition_faces import _component_characteristic_view, validate_component_status
    from .zone_object_state import turn_card_face_down

    if not isinstance(card, CardInstance) or owner.state.cards.get(card.object_id) is not card:
        raise GameRuleError("Turning face down requires its exact current object")
    if card.zone != "battlefield" or card.phased_out:
        return False
    composition = card.permanent_composition
    if composition is not None:
        try:
            validate_component_status(card, composition)
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
    if card.face_down:
        return False
    if composition is not None:
        # A retained meld may be underneath later merges or copy effects.
        # Its validated physical pair already establishes the CR 713.7 veto.
        if composition.melded_face is not None:
            return False
        parts = tuple(
            (snapshot.detached_card(), component.is_token)
            for snapshot, component in zip(composition.parts, composition.topology.components, strict=True)
        )
    else:
        parts = ((card, card.is_token),)
    if any(_prevents_turn_face_down(owner.host, physical, token=token) for physical, token in parts):
        return False
    after = None
    if composition is not None:
        changed = []
        for snapshot, (physical, token) in zip(composition.parts, parts, strict=True):
            if physical.face_down:
                changed.append(snapshot)
                continue
            view = replace(physical, zone="battlefield")
            turn_card_face_down(view)
            stored = replace(view, zone=physical.zone)
            values = owner.host._copyable_characteristics(_component_characteristic_view(view,is_token=token))
            changed.append(replace(snapshot, card_state=FrozenMap(stored.to_dict()),copiable_values=FrozenMap(values)))
        after = replace(composition, parts=tuple(changed))
    timestamp = planned_face_up_timestamp(owner.state)
    with owner.host.transaction():
        turn_card_face_down(card, timestamp=timestamp)
        if after is not None:
            card.permanent_composition = after
            after.validate_carrier(card)
        if timestamp is not None and owner.next_timestamp()!=timestamp:
            raise StateInvariantError("Face-down timestamp changed during commitment")
    return True


def _prevents_turn_face_down(host, physical, *, token: bool) -> bool:
    """Check physical construction only. Meld fronts are distinct from DFCs (CR 713.1)."""
    from .carddb import PhysicalLayout
    from .rules.composition_faces import physical_face_record, physical_token_faces

    try:
        if token:
            return physical_token_faces(host, physical) is not None
        record = physical_face_record(host, physical.oracle_id)
    except KeyError as exc:
        raise GameRuleError("Physical face definition is absent from the pinned database") from exc
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    return PhysicalLayout.read(record.layout).full_or_partial_reverse or record.layout == "reversible_card"
