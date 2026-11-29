from __future__ import annotations

"""Canonical logical-object-aware CR 701.27 transform mutation."""

from dataclasses import dataclass,replace
from typing import Any, Mapping, Protocol, Sequence

from .card_program_faces import program_matches_face, selected_face_id
from .day_night_model import (
    DAYBOUND_TEMPLATE_ID,
    DayNightBoundMode,
    NIGHTBOUND_TEMPLATE_ID,
)
from .model import CardInstance, StackItem
from .trigger_processing import enqueue_trigger_batch
from .transform_timestamp_model import (
    TRANSFORM_EVENT, modal_dfc_transform_version, ordered_transform_cards, transform_timestamp_version,
)
from .defined_token_faces import defined_token_definition
from .rules.composition_faces import PreparedCompositionTransform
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


def _bound_program_mode(program: Any) -> DayNightBoundMode | None:
    provenance = getattr(program, "provenance", {})
    template = str(
        provenance.get("template_id")
        if isinstance(provenance, Mapping)
        else ""
    )
    if template == DAYBOUND_TEMPLATE_ID:
        return DayNightBoundMode.DAYBOUND
    if template == NIGHTBOUND_TEMPLATE_ID:
        return DayNightBoundMode.NIGHTBOUND
    return None


def current_day_night_bound_mode(
    host: PermanentTransformHost,
    card: CardInstance,
) -> DayNightBoundMode | None:
    """Return the eligible bound face of an ordinary double-faced card permanent."""

    if (
        card.zone != "battlefield"
        or card.phased_out
        or card.face_down
        or getattr(card,'permanent_composition',None) is not None
        or card.object_kind != "card"
        or card.annotations.get("copied_from") is not None
        or card.annotations.get("copy_overrides") is not None
    ):
        return None
    record = host.card_record(card)
    if (
        record is None
        or getattr(record, "layout", None) != "transform"
        or len(getattr(record, "faces", ())) != 2
    ):
        return None
    characteristics = host._effective_card_data(card)
    # Import lazily so the shared applicability query remains the sole
    # layer-6 parent/component boundary without creating an import cycle.
    from .semantic_runtime.current_ability_components import (
        program_has_current_ability_fragments,
    )

    found: list[DayNightBoundMode] = []
    for program in host.semantics.programs_for_oracle(
        record.oracle_id,
        active_zone="battlefield",
    ):
        mode = _bound_program_mode(program)
        if (
            mode is None
            or not program_matches_face(record, program, card)
            or not host.semantic_program_is_current_trusted(program)
            or not program_has_current_ability_fragments(
                program,
                characteristics,
            )
        ):
            continue
        found.append(mode)
    return found[0] if len(found) == 1 else None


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
        if _bound_program_mode(program) is DayNightBoundMode.DAYBOUND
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
        if definition.schema_version==2 and any({'instant','sorcery'}.intersection(host._type_parts(face.type_line)[0])
                for face in (definition.front,definition.back)):return None
        current = definition.current_face(card.active_face)
        return current.name, definition.other_face(current.name).name
    record = host.card_record(card)
    faces = tuple(getattr(record, "faces", ())) if record is not None else ()
    layout = getattr(record, "layout", None)
    if layout not in {"transform", "modal_dfc"} or len(faces) != 2:
        return None
    if layout == "modal_dfc" and (
        day_night_instruction
        or modal_dfc_transform_version(getattr(host.state, "modal_dfc_transform_version", None)) != 1
    ):
        return None
    names = tuple(str(face.get("name") or "") for face in faces)
    if any(not name for name in names) or names[0] == names[1]:
        raise PermanentTransformError("Transforming faces must have unique names")
    current = selected_face_id(record, card)
    if current not in names:
        raise PermanentTransformError("Active transform face is not in its card record")
    target_index = 1 if current == names[0] else 0
    target_types, _, _ = host._type_parts(
        str(faces[target_index].get("type_line") or "")
    )
    if target_types.intersection({"instant", "sorcery"}):
        return None
    return current, names[target_index]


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
    record = host.card_record(card)
    card.annotations[FLIPPED_STATUS] = True
    if record is not None and record.layout == "flip" and len(record.faces) == 2:
        card.active_face = record.faces[1]["name"]
    from .soulbond_state import reconcile_soulbond_pairs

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
    if (card.zone!='battlefield' or card.phased_out or card.face_down
            or expected_transform_count is not None and card.transform_count!=expected_transform_count):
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
    if (
        (card.object_kind != "card" and defined is None)
        or (card.annotations.get("copied_from") is not None and defined is None)
        or (card.annotations.get("copy_overrides") is not None and defined is None)
        or (
            not day_night_instruction
            and current_day_night_bound_mode(host, card) is not None
        )
    ):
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
    if card is None or card.ref != child["card"] or _prepared_transform_faces(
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
    eligible = tuple(cards)
    if timestamps or has_designations:
        plans={card.object_id:_prepared_transform_faces(host,card,expected_transform_count=expected.get(card.object_id),
            day_night_instruction=day_night_instruction) for card in cards}
        eligible=tuple(card for card in cards if plans[card.object_id] is not None)
        if len(eligible) > 1 and (timestamps or has_designations):
            eligible=ordered_transform_cards(eligible,host.apnap_order())
        if has_designations:
            choices = tuple(subject for card in eligible
                            if (subject := opponent_subject(host, card, plans[card.object_id])) is not None)
    if timestamps or choices:
        cards=eligible if timestamps else tuple(card for card in cards if plans[card.object_id] is not None)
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
        results=tuple(_commit_transform_faces(host,card,plans[card.object_id]) for card in cards)
        for card in cards:
            if card.object_id in designations:
                subject, opponent = designations[card.object_id]
                commit_opponent_designation(card, subject, opponent)
        results=tuple(replace(result,previous_face=composed_names[result.object_id],
            current_face=str(host._effective_card_data(host.state.cards[result.object_id]).get('name') or ''))
            if result.object_id in composed_names else result for result in results)
    else:
        results=tuple(result for card in cards if (result:=transform_permanent(host,card,
            expected_transform_count=expected.get(card.object_id),day_night_instruction=day_night_instruction)) is not None)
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
    "transform_permanent",
    "trusted_daybound_entry_face",
]
