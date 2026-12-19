from __future__ import annotations

"""Pinned CR205.3g subtype ownership used by copy type replacement."""

from collections.abc import Mapping
from dataclasses import dataclass

from .copiable_program_source import COPIABLE_ORACLE_FIELD
from .entry_designations import EntryDesignationKind, LINKED_ENTRY_OPPONENT_FIELD
from .replacement.immutable import FrozenMap, thaw_value

ARTIFACT_SUBTYPES=frozenset('''attraction blood bobblehead book clue contraption equipment food fortification gold incubator infinity junk lander map mutagen powerstone spacecraft stone treasure vehicle vibranium'''.split())


ENTRY_CHOICE_FIELDS = frozenset({
    "linked_entry_card_type", "linked_exile",
    *(kind.annotation for kind in EntryDesignationKind),
    "chosen_creature_type_adds_subtype", "chosen_card_name", LINKED_ENTRY_OPPONENT_FIELD,
})


def _entry_state_fields():
    from .linked_ability_exile_model import LINKED_ABILITY_EXILE_ANNOTATION
    from .rules.linked_graveyard_entry import (
        LINKED_GRAVEYARD_CHOICES_FIELD, LINKED_GRAVEYARD_RESULTS_FIELD,
        LINKED_GRAVEYARD_ENTRY_SOURCE_FIELD,
    )
    from .rules.linked_graveyard_aura import LINK_ANNOTATION
    from .rules.copied_flip_faces import FLIPPED_STATUS
    from .replacement.face_status_copy import COPY_HISTORY_FIELD, ENTRY_COPY_HISTORY_FIELD

    return ENTRY_CHOICE_FIELDS | {
        LINKED_ABILITY_EXILE_ANNOTATION, COPY_HISTORY_FIELD, ENTRY_COPY_HISTORY_FIELD,
        LINK_ANNOTATION, FLIPPED_STATUS, LINKED_GRAVEYARD_CHOICES_FIELD, LINKED_GRAVEYARD_RESULTS_FIELD,
        LINKED_GRAVEYARD_ENTRY_SOURCE_FIELD,
    }


def fresh_copy_annotations(card, values):
    """Keep entrant provenance but discard previous choices, links and scope."""
    excluded = _entry_state_fields() | {"copy_overrides"}
    return {**{k: v for k, v in card.annotations.items() if k not in excluded},
            "copy_overrides": CopySnapshot(values).materialize()}


def validate_copy_fields(values: Mapping) -> None:
    """Share state exclusions even for tokens without a printed program origin."""
    forbidden = _entry_state_fields() | {
        "ref", "is_commander", "commander_designation_id", "commander_zone_choice_logical_id",
        "initial_identity", "has_left_battlefield", "world_supertype_timestamp",
        "zone", "zone_timestamp", "is_token", "object_kind", "activated_ability_profile",
        "object_id", "logical_object_id", "zone_change_counter", "annotations",
        "owner", "controller", "known_to", "revealed_to", "attached_to",
        "tapped", "face_down", "phased_out", "phasing_record",
        "counters", "marked_damage", "stickers", "temporary_keywords",
        "transform_count", "deathtouch_damage", "regeneration_shields", "goaded_by",
        "suspected_at", "monstrous_value", "renowned", "harnessed", "class_level",
        "unearthed", "attachments", "attacking", "blocking", "battle_protector",
        "keyword_counter_timestamps", "source_continuity", "acquired_control_timestamp",
        "acquired_control_turn_count", "entered_battlefield_turn_sequence",
    }
    # The inactive side becomes live on transform. Check only characteristic
    # maps, never arbitrary ability operands which can legitimately name state.
    from .defined_token_faces import (
        DEFINED_TOKEN_FACES_FIELD, DEFINED_TOKEN_ACTIVE_FACE_FIELD,
        DEFINED_TOKEN_UNIFORM_COPY_FIELD, DefinedTransformingToken,
        validate_uniform_copy_values,
    )
    from .shared_type_doors import SHARED_TYPE_COPY_FIELD

    # These planes are also consumed as live values on recopy. Permit
    # the annotation envelope, never another envelope inside a projection.
    planes = ("copy_overrides", "object_characteristics", "token_characteristics")
    if not isinstance(values, Mapping):
        raise ValueError("Expected a copy projection")
    for key in planes:
        if key in values:
            nested = values[key]
            if not isinstance(nested, Mapping) or any(field in nested for field in planes):
                raise ValueError("Invalid nested copy projection")
            validate_copy_fields(nested)
    projections = [values]
    from .defined_token_faces import DEFINED_TOKEN_COPY_EXCEPTIONS_FIELD
    if DEFINED_TOKEN_FACES_FIELD not in values and any(key in values for key in (
            DEFINED_TOKEN_ACTIVE_FACE_FIELD, DEFINED_TOKEN_UNIFORM_COPY_FIELD,
            DEFINED_TOKEN_COPY_EXCEPTIONS_FIELD)):
        raise ValueError("Copied face metadata lost its physical pair")
    if DEFINED_TOKEN_FACES_FIELD in values:
        faces = DefinedTransformingToken.from_dict(values[DEFINED_TOKEN_FACES_FIELD])
        faces.current_face(values.get(DEFINED_TOKEN_ACTIVE_FACE_FIELD))
        # Replay will reapply these exceptions after either face becomes
        # active. Decode with the same typed recipe before freezing a copy.
        if DEFINED_TOKEN_COPY_EXCEPTIONS_FIELD in values:
            from .token_copy_recipes import TokenCopyExceptionSpec

            exceptions = values[DEFINED_TOKEN_COPY_EXCEPTIONS_FIELD]
            if not isinstance(exceptions, (list, tuple)):
                raise ValueError("Defined token copy exceptions must be an array")
            for raw in exceptions:
                if not isinstance(raw, Mapping):
                    raise ValueError("Invalid defined token copy exception")
                TokenCopyExceptionSpec.from_dict(thaw_value(raw))
        if faces.schema_version == 2:
            projections.extend((faces.front.values, faces.back.values))
    if DEFINED_TOKEN_UNIFORM_COPY_FIELD in values:
        projections.append(validate_uniform_copy_values(values[DEFINED_TOKEN_UNIFORM_COPY_FIELD]))
    if any(SHARED_TYPE_COPY_FIELD in projection for projection in projections):
        from .rules.room_copy_values import _copy_faces

        for projection in tuple(projections):
            if SHARED_TYPE_COPY_FIELD in projection:
                for door in _copy_faces(projection):
                    if SHARED_TYPE_COPY_FIELD in door.values:
                        raise ValueError("Copied doors cannot contain nested door definitions")
                    projections.append(door.values)
    from .rules.copied_flip_faces import COPIED_FLIP_FACES, CopiedFlipFaces

    for projection in tuple(projections):
        if COPIED_FLIP_FACES in projection:
            flip = CopiedFlipFaces.from_dict(projection[COPIED_FLIP_FACES])
            for side in (flip.normal, flip.alternative):
                if any(field in side for field in (
                        COPIED_FLIP_FACES, DEFINED_TOKEN_FACES_FIELD,
                        DEFINED_TOKEN_ACTIVE_FACE_FIELD, DEFINED_TOKEN_COPY_EXCEPTIONS_FIELD,
                        DEFINED_TOKEN_UNIFORM_COPY_FIELD, SHARED_TYPE_COPY_FIELD)):
                    raise ValueError("A flip side cannot define further copied faces")
                projections.append(side)
    if any(any(key in projection for key in planes) for projection in projections[1:]):
        raise ValueError("A copied face cannot carry an annotation envelope")
    if any(not forbidden.isdisjoint(projected) for projected in projections):
        raise ValueError("Copy contains noncopiable object state")


def require_copy_colors(values: Mapping) -> dict:
    """Recover only a missing printed color before exceptions or a recopy."""
    result = dict(values)
    if "colors" not in result and (result.get("color_indicator") is not None or result.get("mana_cost")):
        from .rules.face_characteristic_values import printed_face_colors

        if "Devoid" in (result.get("keywords") or ()):
            result["colors"] = []
        result["colors"] = printed_face_colors(result)
    return result


@dataclass(frozen=True, slots=True)
class CopySnapshot:
    """One detached layer-one result, after status projection and exceptions.

    Keep the projected program identity inside the values. In particular, never
    recover a missing origin from the physical card behind a face-down model.
    """

    values: Mapping

    def __post_init__(self):
        if not isinstance(self.values, Mapping):
            raise ValueError("Expected projected copy characteristics")
        origin = self.values.get(COPIABLE_ORACLE_FIELD)
        if type(origin) is not str or not origin.strip():
            raise ValueError("Copy snapshot requires retained program provenance")
        # Permanent snapshots feed both entry previews and resolving copies.
        # Reject a misrouted object or entry event before it can be persisted
        # or forwarded by a second copy. Spell decisions live on the stack.
        validate_copy_fields(self.values)
        if not isinstance(self.values, FrozenMap) or "colors" not in self.values:
            object.__setattr__(self, "values", FrozenMap(require_copy_colors(self.values)))

    def materialize(self) -> dict:
        """Each recipient owns a separate mutable tree in the existing wire shape."""
        return thaw_value(self.values)
