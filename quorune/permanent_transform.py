from __future__ import annotations

"""Canonical logical-object-aware CR 701.27 transform mutation."""

from dataclasses import dataclass,replace
from typing import Any, Literal, Mapping, Protocol, Sequence

from .card_program_faces import program_matches_face
from .day_night_model import (
    bound_program_mode,
    DayNightBoundMode,
)
from .model import CardInstance, StackItem
from .trigger_processing import enqueue_trigger_batch
from .transform_timestamp_model import (
    TRANSFORM_EVENT, modal_dfc_transform_version, ordered_transform_cards, transform_timestamp_version,
)
from .defined_token_faces import defined_token_definition
from .rules.composition_faces import (
    PreparedCompositionTransform, allows_token_transform, physical_card_transform_faces,
)
from .rules.copied_flip_faces import FLIP_SOURCE_CAPABILITY, FLIP_SOURCE_OPERATION


TRANSFORM_OPERATION = "transform"


class PermanentTransformError(ValueError):
    """A transform request violates the closed typed boundary."""


class PermanentTransformHost(Protocol):
    state: Any
    seats: Sequence[str]
    semantics: Any

    def apnap_order(self) -> Sequence[str]: ...

    def card_record(self, card: CardInstance) -> Any: ...

    def _effective_card_data(
        self, card: CardInstance
    ) -> Mapping[str, Any]: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...

    def _semantic_event_sources(
        self, *, zones: set[str] | None = None
    ) -> list[CardInstance]: ...

    def _dispatch_semantic_event(
        self,
        event: str,
        context: Mapping[str, Any],
        *,
        sources: Sequence[CardInstance] | None = None,
        trigger_batch: list[StackItem] | None = None,
    ) -> list[str]: ...

    def _log(
        self,
        actor: str | None,
        code: str,
        message: str,
        details: Mapping[str, Any] | None = None,
        *,
        importance: int = 1,
        changed_objects: Sequence[str] = (),
        changed_players: Sequence[str] = (),
    ) -> Any: ...


@dataclass(frozen=True, slots=True)
class PermanentTransformResult:
    object_id: str
    card_ref: str
    logical_object_id: str
    previous_face: str
    current_face: str
    transform_count: int
    controller: str


def current_day_night_bound_mode(host, card, *, modes=None) -> DayNightBoundMode | None:
    """Only a current ability on the appropriate physical side can turn this object."""
    if (card.zone != "battlefield" or card.phased_out or card.face_down
            or card.permanent_composition is not None):
        return None
    if modes is None:
        from .day_night import _bound_ability_presence, _bound_programs
        modes = _bound_ability_presence(host, card, _bound_programs(host))
    if not modes:
        return None
    definition = defined_token_definition(card)
    if definition is not None:
        front = definition.front.name
    elif card.object_kind == "card" and not card.is_token:
        record = _physical_record(host, card)
        if record is None or record.layout not in {"transform", "modal_dfc"} or len(record.faces) != 2:
            return None
        front = record.faces[0]["name"]
    else:
        return None
    faces = _other_face(host, card, day_night_instruction=True)
    if faces is None:
        return None
    side = DayNightBoundMode.DAYBOUND if faces[0] == front else DayNightBoundMode.NIGHTBOUND
    return side if side in modes else None


def _physical_record(host, card):
    if getattr(card, "annotations", {}).get("copy_overrides") is not None:
        return host.card_db.by_oracle_id(card.oracle_id)
    return host.card_record(card)


def physical_entry_plan(
    host,
    card: CardInstance,
    face: str | None,
    *,
    entry_instruction: Literal["transformed", "converted"] | None = None,
):
    """Plan one face-up arrival before any replacement or departure capture."""
    from .entry_results import EntryFacePlan, plan_entry_face

    if entry_instruction is not None and entry_instruction not in ("transformed", "converted"):
        raise PermanentTransformError("Entry face instruction must be transformed or converted")
    if card.zone == "stack" and card.face_down:
        from .morph import validated_face_down_mask

        # No physical side can override a hidden spell during entry.
        validated_face_down_mask(card)
        return EntryFacePlan("battlefield")
    if entry_instruction is not None and card.zone == "stack" and face is not None:
        return EntryFacePlan(None)
    card_copy = getattr(card, "is_card_copy", False)
    if card.zone == "stack" and (card.is_token or card.is_spell_copy or card_copy):
        # A provisional token may still be a stack copy. Its two copiable
        # faces, when present, are authoritative even without a physical card.
        from types import SimpleNamespace
        from .defined_token_faces import (
            DEFINED_TOKEN_ACTIVE_FACE_FIELD, DEFINED_TOKEN_FACES_FIELD, DefinedTransformingToken,
        )

        values = card.annotations.get("copy_overrides") or {}
        if DEFINED_TOKEN_FACES_FIELD in values:
            definition = DefinedTransformingToken.from_dict(values[DEFINED_TOKEN_FACES_FIELD])
            if DEFINED_TOKEN_ACTIVE_FACE_FIELD in values:
                # Both transition paths must respect the copied spell's orientation.
                sealed = values[DEFINED_TOKEN_ACTIVE_FACE_FIELD]
                if type(sealed) is not str or (face is not None and face != sealed):
                    return EntryFacePlan(None)
                face = sealed
            elif face is None:
                # Older copy records can carry the selection on the object.
                face = getattr(card, "active_face", None)
                if face is None:
                    return EntryFacePlan(None)
            record = SimpleNamespace(layout="transform", faces=tuple(
                {"name": side.name, "type_line": side.type_line}
                for side in (definition.front, definition.back)
            ))
            if entry_instruction is not None:
                # CR 701.27j / 701.28h: only a front-face-up double-faced spell
                # enters transformed/converted; an instant/sorcery back face goes
                # to its owner's graveyard as an exception to CR 712.10.
                if face != definition.front.name:
                    return EntryFacePlan(None)
                return plan_entry_face(record, origin="stack", instruction=entry_instruction)
            return plan_entry_face(record, origin="stack", face=face)
    if card_copy:
        # Only a catalog-backed card copy carries a physical modal choice.
        # Never follow copied_from to an object that may have changed zones.
        if card.oracle_id.startswith("custom-copy:"):
            return EntryFacePlan(None) if entry_instruction is not None else EntryFacePlan("battlefield", face)
        record = _physical_record(host, card)
    elif not card.is_card_object or card.is_token:
        return EntryFacePlan(None) if entry_instruction is not None else EntryFacePlan("battlefield", face)
    else:
        record = _physical_record(host, card)
    if getattr(record, "layout", None) not in {"transform", "modal_dfc"}:
        return EntryFacePlan(None) if entry_instruction is not None else EntryFacePlan("battlefield", face)
    if entry_instruction is not None:
        if card.zone == "stack":
            faces = tuple(getattr(record, "faces", ()))
            if len(faces) != 2 or card.active_face != faces[0].get("name"):
                return EntryFacePlan(None)
        return plan_entry_face(record, origin=card.zone, instruction=entry_instruction)
    if card.zone == "stack" and card_copy:
        # Catalog copies have a cast selection, unlike a newly constructed
        # token. An arrival instruction cannot re-announce the other side.
        if face is not None and face != card.active_face:
            return EntryFacePlan(None)
    if card.zone == "stack" and face is None:
        face = card.active_face
        if face is None:
            # A missing selection cannot authorize a default front or a
            # daybound substitution on an unidentified spell.
            return EntryFacePlan(None)
    selected = plan_entry_face(record, origin=card.zone, face=face)
    if selected.destination != "battlefield":
        return selected
    day_face = trusted_daybound_entry_face(host, card, prospective_face=selected.face)
    if day_face == selected.face:
        return selected
    return plan_entry_face(record, origin=card.zone, face=day_face)


def trusted_daybound_entry_face(
    host: PermanentTransformHost,
    card: CardInstance,
    *,
    prospective_face: str | None,
) -> str | None:
    """Select the back face for one compiled Daybound night entry."""

    if (
        host.state.day_night != "night"
        or card.object_kind != "card"
        or card.face_down
        or card.annotations.get("copied_from") is not None
        or card.annotations.get("copy_overrides") is not None
    ):
        return prospective_face
    record = host.card_record(card)
    faces = tuple(getattr(record, "faces", ())) if record is not None else ()
    if getattr(record, "layout", None) != "transform" or len(faces) != 2:
        return prospective_face
    front_name = str(faces[0].get("name") or "")
    selected = prospective_face or front_name
    if selected != front_name:
        return prospective_face
    daybound = [
        program
        for program in host.semantics.programs_for_oracle(
            record.oracle_id,
            active_zone="battlefield",
        )
        if bound_program_mode(program) is DayNightBoundMode.DAYBOUND
        and program_matches_face(
            record,
            program,
            card,
            prospective_name=front_name,
        )
        and host.semantic_program_is_current_trusted(program)
    ]
    return str(faces[1].get("name") or "") if len(daybound) == 1 else prospective_face


def _other_face(
    host: PermanentTransformHost, card: CardInstance, *, day_night_instruction: bool,
) -> tuple[str, str] | None:
    definition = defined_token_definition(card)
    if definition is not None:
        if not allows_token_transform(host, definition):
            return None
        current = definition.current_face(card.active_face)
        return current.name, definition.other_face(current.name).name
    if card.is_token or card.object_kind != "card":
        return None
    record = _physical_record(host, card)
    if (getattr(record, "layout", None) == "modal_dfc"
            and modal_dfc_transform_version(getattr(host.state, "modal_dfc_transform_version", None)) != 1):
        return None
    try:
        return physical_card_transform_faces(host, card, record)
    except ValueError as exc:
        raise PermanentTransformError(str(exc)) from exc


def _source_can_flip(host, card, *, incarnation):
    from .rules.copied_flip_faces import current_flipped_status

    return (card is not None and card.logical_object_id == incarnation
            and card.zone == "battlefield" and not card.phased_out
            and not current_flipped_status(host, card))


def prepare_optional_counter_source_flip(host, item, raw_effect, effect):
    """Avoid a choice if the original permanent has already flipped or left."""
    from .rules.copied_flip_faces import FLIP_SOURCE_OPERATION

    children = raw_effect.get("effects", ())
    if (not isinstance(children, (list, tuple)) or len(children) != 1
            or not isinstance(children[0], Mapping) or children[0].get("op") != FLIP_SOURCE_OPERATION):
        return effect
    card = host.state.cards.get(item.source_object_id)
    return effect if _source_can_flip(host, card, incarnation=item.context.get("source_logical_object_id")) else None


def commit_source_flip(host, intent):
    """Change only the original permanent's flip status and active printed half."""
    from .rules.copied_flip_faces import FLIPPED_STATUS

    card = host.state.cards.get(intent.object_id)
    if card is None or card.ref != intent.card_ref or not _source_can_flip(host, card, incarnation=intent.incarnation):
        return None
    storage = card.permanent_composition
    if storage is not None:
        from .rules.composition_faces import project_flipped_components, validate_component_status

        # The carrier's printed id may belong to a buried component. Prepare
        # all visible halves before publishing either storage or root status.
        validate_component_status(card, storage)
        projected = project_flipped_components(host, storage, flipped=True)
        validate_component_status(card, projected)
        card.permanent_composition = projected
    else:
        record = host.card_record(card)
        if record is not None and record.layout == "flip" and len(record.faces) == 2:
            card.active_face = record.faces[1]["name"]
    card.annotations[FLIPPED_STATUS] = True
    from .soulbond_state import reconcile_soulbond_pairs

    from .characteristic_read_frames import invalidate_characteristic_reads

    invalidate_characteristic_reads(host)
    reconcile_soulbond_pairs(host)
    host._log(intent.actor, "permanent.flip", "A permanent flipped.",
              {"object": card.ref, "reason": intent.reason}, importance=2, changed_objects=[card.object_id])
    return card.ref


@dataclass(frozen=True, slots=True)
class FlipSourceHandler:
    operation: str = FLIP_SOURCE_OPERATION
    handler_id: str = "generic.flip-source-permanent.v1"
    schema_version: int = 1
    family: str = FLIP_SOURCE_CAPABILITY
    rule_references: tuple[str, ...] = ("110.5", "110.5c", "710.1b", "710.2", "710.4")
    capability_dependencies: tuple[str, ...] = (FLIP_SOURCE_CAPABILITY,)

    def lower(self, effect, context):
        from .semantic_runtime.context import SemanticNodeError
        from .semantic_runtime.intents import FlipSourcePermanentIntent, IntentPlan

        source = context.source
        if (set(effect) != {"op", "card"} or effect["op"] != self.operation
                or source is None or type(source.object_id) is not str or not source.object_id
                or type(source.logical_object_id) is not str or not source.logical_object_id
                or type(effect["card"]) is not str or not effect["card"] or effect["card"] != source.card_ref):
            raise SemanticNodeError("Flip requires the original resolving source")
        intent = FlipSourcePermanentIntent(
            context.query.require_active_seat(context.actor), source.object_id, source.logical_object_id,
            source.card_ref, context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


_TRANSFORM_PROHIBITIONS = "transform_prohibitions_v1"


def _transform_prohibitions(card: CardInstance) -> tuple[str, ...]:
    """CR 701.28g. A resolved prohibition follows one incarnation across both verbs."""
    from .continuous_effect_model import ContinuousObjectIdentity

    if _TRANSFORM_PROHIBITIONS not in card.annotations:
        return ()
    row = card.annotations[_TRANSFORM_PROHIBITIONS]
    if not isinstance(row, Mapping) or set(row) != {"identity", "effects"}:
        raise PermanentTransformError("Malformed transform prohibition")
    effects = row["effects"]
    if (not isinstance(effects, list) or not effects
            or any(type(key) is not str or not key.strip() for key in effects)
            or effects != sorted(set(effects))):
        raise PermanentTransformError("Expected distinct ordered transform prohibition IDs")
    target = ContinuousObjectIdentity.from_dict(row["identity"])
    if target != ContinuousObjectIdentity(card.object_id, card.logical_object_id):
        return ()
    return tuple(effects)


def set_transform_prohibition(card: CardInstance, *, effect_id: str, active: bool) -> None:
    """Install or expire one resolved effect. Independent effects may overlap."""
    from .continuous_effect_model import ContinuousObjectIdentity

    # New resolved restrictions cannot select absent permanents. Expiry
    # still runs while a previously affected object is phased out.
    if (card.zone != "battlefield" or type(active) is not bool
            or (active and card.phased_out)
            or type(effect_id) is not str or not effect_id.strip()):
        raise PermanentTransformError("Expected a battlefield target and a resolved effect ID")
    effects = set(_transform_prohibitions(card))
    if active:
        effects.add(effect_id)
    else:
        effects.discard(effect_id)
    if effects:
        card.annotations[_TRANSFORM_PROHIBITIONS] = {
            "identity": ContinuousObjectIdentity(card.object_id, card.logical_object_id).to_dict(),
            "effects": sorted(effects),
        }
    else:
        card.annotations.pop(_TRANSFORM_PROHIBITIONS, None)


def _has_live_transform_prohibition(
    host: PermanentTransformHost, card: CardInstance
) -> bool:
    """Return whether a resolved or attached static prohibition blocks transform."""

    if _transform_prohibitions(card):
        return True
    cards = getattr(host.state, "cards", None)
    if not isinstance(cards, Mapping):
        return False
    attached = [
        other
        for other in cards.values()
        if other.zone == "battlefield"
        and not other.phased_out
        and other.attached_to == card.object_id
    ]
    if not attached:
        return False
    from .ability_fragments import declaration_restriction_specs
    from .declaration_fragments import DeclarationRestrictionTemplate

    for source in attached:
        if any(
            isinstance(template, DeclarationRestrictionTemplate)
            and template.scope == "attached"
            and template.cant_transform
            for template in declaration_restriction_specs(
                host._effective_ability_fragments(source)
            )
        ):
            return True
    return False


def _prepared_transform_faces(
    host: PermanentTransformHost,
    card: CardInstance,
    *,
    expected_transform_count: int | None,
    day_night_instruction: bool,
) -> tuple[str,str] | PreparedCompositionTransform | None:
    """Validate one face change before any member of its batch commits."""

    timestamp_version=transform_timestamp_version(getattr(host.state,'transform_timestamp_version',None))

    if type(day_night_instruction) is not bool:
        raise PermanentTransformError("Transform instruction kind must be explicit")
    if not day_night_instruction and expected_transform_count is None:
        raise PermanentTransformError(
            "Activated or triggered transforms require a count snapshot"
        )
    if expected_transform_count is not None and (
        type(expected_transform_count) is not int
        or expected_transform_count < 0
    ):
        raise PermanentTransformError(
            "Expected transform count must be nonnegative or null"
        )
    if (card.zone != "battlefield" or card.phased_out or card.face_down
            or (hasattr(host.state, "cards") and host.state.cards.get(card.object_id) is not card)):
        return None
    if type(card.transform_count) is not int or card.transform_count < 0:
        raise PermanentTransformError("Malformed current transform count")
    if expected_transform_count is not None and card.transform_count != expected_transform_count:
        return None
    if _has_live_transform_prohibition(host, card):
        return None
    if card.permanent_composition is not None:
        from .composition_face_changes import prepare_composition_transform_instruction
        try:
            return prepare_composition_transform_instruction(host,card,expected_transform_count=expected_transform_count,
                day_night_instruction=day_night_instruction)
        except ValueError as exc:raise PermanentTransformError(str(exc)) from exc
    try:
        defined = defined_token_definition(card)
    except ValueError as exc:
        raise PermanentTransformError(str(exc)) from exc
    if defined is None and card.annotations.get("copied_from") is not None and not card.annotations.get("copy_overrides"):
        return None
    from .day_night import _bound_ability_presence, _bound_programs
    modes = _bound_ability_presence(host, card, _bound_programs(host))
    if day_night_instruction:
        mode = current_day_night_bound_mode(host, card, modes=modes)
        if mode is None or host.state.day_night != ("night" if mode is DayNightBoundMode.DAYBOUND else "day"):
            return None
    elif modes:
        return None
    return _other_face(host, card, day_night_instruction=day_night_instruction)


def _commit_transform_faces(host,card,faces):
    if isinstance(faces,PreparedCompositionTransform):
        from .zone_transitions import ZoneTransitionOwner
        before=str(host._effective_card_data(card).get('name') or '')
        ZoneTransitionOwner(host).commit_composition_transform(faces)
        after=str(host._effective_card_data(card).get('name') or '')
        return PermanentTransformResult(card.object_id,card.ref,card.logical_object_id,
            before,after,card.transform_count,card.controller)
    timestamp_version=transform_timestamp_version(getattr(host.state,'transform_timestamp_version',None))
    previous_face, current_face = faces
    if timestamp_version==1:
        from .zone_transitions import ZoneTransitionOwner
        card.zone_timestamp=ZoneTransitionOwner(host).next_timestamp()
    card.active_face = current_face
    card.transform_count += 1
    from .characteristic_read_frames import invalidate_characteristic_reads
    invalidate_characteristic_reads(host)
    return PermanentTransformResult(object_id=card.object_id,card_ref=card.ref,
        logical_object_id=card.logical_object_id,previous_face=previous_face,current_face=current_face,
        transform_count=card.transform_count,controller=card.controller)


def prepare_optional_source_transform(host, item, raw_effect, effect):
    """Keep historical wrappers and narrow only the versioned transform option."""
    from .rules.transform_capability_shapes import (
        OPTIONAL_SOURCE_TRANSFORM_VERSION, optional_source_transform_child,
    )

    if raw_effect.get("schema_version") != OPTIONAL_SOURCE_TRANSFORM_VERSION:
        return effect
    optional_source_transform_child(raw_effect, player="$controller")
    child = optional_source_transform_child(effect, player=item.controller, resolved=True)
    card = host.state.cards.get(item.source_object_id)
    if (card is None or card.ref != child["card"]
            or item.context.get("source_logical_object_id", card.logical_object_id) != card.logical_object_id):
        return None
    if _prepared_transform_faces(
        host, card, expected_transform_count=child["expected_transform_count"], day_night_instruction=False,
    ) is None:
        return None
    return {key: value for key, value in effect.items() if key != "schema_version"}


def transform_permanent(host,card,*,expected_transform_count,day_night_instruction):
    """Commit one face change while retaining the logical incarnation."""
    faces=_prepared_transform_faces(host,card,expected_transform_count=expected_transform_count,
        day_night_instruction=day_night_instruction)
    if faces is None:
        return None
    return _commit_transform_faces(host,card,faces)


def commit_transform_batch(
    host: PermanentTransformHost,
    cards: Sequence[CardInstance],
    *,
    reason: str,
    day_night_instruction: bool,
    expected_transform_counts: Mapping[str, int] | None = None,
    trigger_batch: list[StackItem] | None = None,
    conversion: bool = False,
) -> tuple[PermanentTransformResult, ...]:
    """Change a simultaneous set's faces, then expose normalized events."""

    if type(conversion) is not bool or conversion and day_night_instruction:
        raise PermanentTransformError("A conversion is distinct from day and night")
    if type(reason) is not str or not reason:
        raise PermanentTransformError("Transform reason must be nonempty")
    expected = dict(expected_transform_counts or {})
    object_ids = {card.object_id for card in cards}
    if len(object_ids) != len(cards):
        raise PermanentTransformError("Transform batch contains duplicates")
    if set(expected) - object_ids or (
        not day_night_instruction and set(expected) != object_ids
    ):
        raise PermanentTransformError(
            "Transform count snapshots must match the requested batch"
        )
    from .rules.transform_opponent_designation import EVENT as OPPONENT_EVENT, commit_opponent_designation, opponent_subject

    timestamps = transform_timestamp_version(getattr(host.state,'transform_timestamp_version',None)) == 1
    has_designations = bool(host.semantics.programs_for_event(OPPONENT_EVENT))
    choices = ()
    # A simultaneous batch must observe one pre-change state even on legacy replays.
    plans = {
        card.object_id: _prepared_transform_faces(
            host, card, expected_transform_count=expected.get(card.object_id),
            day_night_instruction=day_night_instruction,
        )
        for card in cards
    }
    cards = tuple(card for card in cards if plans[card.object_id] is not None)
    eligible = cards
    if len(cards) > 1 and (timestamps or has_designations):
        eligible = ordered_transform_cards(cards, host.apnap_order())
    if has_designations:
        choices = tuple(subject for card in eligible
                        if (subject := opponent_subject(host, card, plans[card.object_id])) is not None)
    if timestamps or choices:
        if timestamps:
            cards = eligible
        composed_names={card.object_id:str(host._effective_card_data(card).get('name') or '')
            for card in cards if isinstance(plans[card.object_id],PreparedCompositionTransform)}
        from .transform_timestamp_order import select_transform_timestamp_cards, selected_transform_opponents
        timestamped=tuple(card for card in cards if card.object_id not in composed_names) if timestamps else ()
        ordered=select_transform_timestamp_cards(host,timestamped,reason=reason,day_night_instruction=day_night_instruction,
            expected_counts=expected, opponent_choices=choices)
        designations = selected_transform_opponents(choices)
        if timestamps:
            remaining=iter(ordered)
            cards=tuple(card if card.object_id in composed_names else next(remaining) for card in cards)
    results = tuple(_commit_transform_faces(host, card, plans[card.object_id]) for card in cards)
    if timestamps or choices:
        for card in cards:
            if card.object_id in designations:
                subject, opponent = designations[card.object_id]
                commit_opponent_designation(card, subject, opponent)
        if designations:
            from .characteristic_read_frames import invalidate_characteristic_reads
            invalidate_characteristic_reads(host)
        results=tuple(replace(result,previous_face=composed_names[result.object_id],
            current_face=str(host._effective_card_data(host.state.cards[result.object_id]).get('name') or ''))
            if result.object_id in composed_names else result for result in results)
    if not results:
        return ()
    from .soulbond_state import reconcile_soulbond_pairs
    reconcile_soulbond_pairs(host)
    for result in results:
        host._log(
            result.controller,
            "permanent.convert" if conversion else "permanent.transform",
            f"{result.card_ref} {'converted' if conversion else 'transformed'} into {result.current_face}.",
            {
                "object": result.card_ref,
                "from_face": result.previous_face,
                "to_face": result.current_face,
                "transform_count": result.transform_count,
                "reason": reason,
            },
            importance=2,
            changed_objects=[result.object_id],
            changed_players=[result.controller],
        )
    owns_batch = trigger_batch is None
    waiting = trigger_batch if trigger_batch is not None else []
    sources = host._semantic_event_sources(zones={"battlefield"})
    characteristics = {}
    if getattr(host.state, "transform_event_characteristics_version", None) == 1:
        from .characteristic_evaluation import type_parts

        for result in results:
            data = host._effective_card_data(host.state.cards[result.object_id])
            types, subtypes, _ = type_parts(str(data.get("type_line") or ""))
            characteristics[result.object_id] = {
                "transformed_name": str(data.get("name") or ""),
                "types": sorted(types),
                "subtypes": sorted(subtypes),
            }
    for result in results:
        host._dispatch_semantic_event(
            TRANSFORM_EVENT,
            {
                "card": result.card_ref,
                "object_ref": result.card_ref,
                "object_id": result.object_id,
                "logical_object_id": result.logical_object_id,
                "controller": result.controller,
                "from_face": result.previous_face,
                "to_face": result.current_face,
                "transform_count": result.transform_count,
                "reason": reason,
                **({"conversion": True} if conversion else {}),
                **characteristics.get(result.object_id, {}),
            },
            sources=sources,
            trigger_batch=waiting,
        )
    if not day_night_instruction:
        # An ordinary transform or conversion can change the static abilities
        # of other permanents. Settle them before the next instruction, keeping
        # their triggers in this batch. Automatic waves already loop there.
        from .day_night import synchronize_day_night

        synchronize_day_night(host, reason="permanent face changed", trigger_batch=waiting)
    if owns_batch:
        enqueue_trigger_batch(host, waiting)
    return results


__all__ = [
    "PermanentTransformError",
    "PermanentTransformHost",
    "PermanentTransformResult",
    "TRANSFORM_EVENT",
    "TRANSFORM_OPERATION",
    "commit_transform_batch",
    "current_day_night_bound_mode",
    "set_transform_prohibition",
    "transform_permanent",
    "trusted_daybound_entry_face",
]
