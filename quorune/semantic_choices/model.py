from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Literal, Mapping, Mapping as TypingMapping, NoReturn

from ..replacement.immutable import FrozenMap, freeze_value, thaw_value
from ..discard_result_model import IntentResultPlayerDraws


class SemanticChoiceError(ValueError):
    """A semantic-choice request, continuation, or response is malformed."""


Visibility = Literal["public", "actor_private"]
_ORDER_SCHEMA_KEY = "order"


def _require_exact_fields(
    value: Mapping[str, Any],
    *,
    required: Iterable[str],
    optional: Iterable[str] = (),
    label: str,
) -> None:
    required_fields = frozenset(required)
    allowed = required_fields | frozenset(optional)
    missing = sorted(required_fields - value.keys())
    unknown = sorted(value.keys() - allowed)
    if missing:
        raise SemanticChoiceError(
            f"{label} is missing required fields: {', '.join(missing)}"
        )
    if unknown:
        raise SemanticChoiceError(
            f"{label} contains unknown fields: {', '.join(unknown)}"
        )


def _string(value: Any, *, field_name: str, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or (not allow_empty and not value):
        suffix = "a string" if allow_empty else "a nonempty string"
        raise SemanticChoiceError(f"{field_name} must be {suffix}")
    return value


def _optional_string(value: Any, *, field_name: str) -> str | None:
    if value is None:
        return None
    return _string(value, field_name=field_name, allow_empty=True)


def _integer(value: Any, *, field_name: str, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise SemanticChoiceError(
            f"{field_name} must be an integer of at least {minimum}"
        )
    return value


@dataclass(frozen=True, slots=True)
class ScalarChoice:
    field_name: str
    legal_values: tuple[Any, ...] = ()
    value_type: str | None = None
    optional: bool = False
    nonempty: bool = False
    max_length: int | None = None
    minimum: int | None = None
    maximum: int | None = None

    def __post_init__(self) -> None:
        _string(self.field_name, field_name="scalar field_name")
        if not self.legal_values and self.value_type is None:
            raise SemanticChoiceError(
                "A scalar choice requires legal values or a value type"
            )
        if self.max_length is not None:
            _integer(
                self.max_length,
                field_name="scalar max_length",
                minimum=1,
            )
        if self.minimum is not None or self.maximum is not None:
            if (self.value_type != "integer" or self.legal_values
                    or type(self.minimum) is not int or type(self.maximum) is not int
                    or self.minimum < 0 or self.maximum < self.minimum):
                raise SemanticChoiceError("Integer choices require ordered nonnegative bounds")
        object.__setattr__(
            self,
            "legal_values",
            tuple(freeze_value(value) for value in self.legal_values),
        )

    def choice_schema(self) -> dict[str, Any]:
        result: dict[str, Any] = {"field": self.field_name}
        if self.legal_values:
            result["legal_values"] = thaw_value(self.legal_values)
        if self.value_type is not None:
            result["type"] = self.value_type
        if self.optional:
            result["optional"] = True
        if self.nonempty:
            result["nonempty"] = True
        if self.max_length is not None:
            result["max_length"] = self.max_length
        if self.minimum is not None:
            result.update(minimum=self.minimum, maximum=self.maximum, default=self.minimum)
        return result


@dataclass(frozen=True, slots=True)
class CastOrDeclineChoice:
    cast_options: tuple[FrozenMap, ...]
    allow_decline: bool = True
    selection: str = "cast"

    def __post_init__(self):
        options = tuple(option if isinstance(option, FrozenMap) else FrozenMap(option)
                        for option in self.cast_options)
        ids = [option.get('id') for option in options]
        if (type(self.allow_decline) is not bool or not self.allow_decline and not options
                or type(self.selection) is not str or self.selection not in {"cast", "play"}
                or any(type(value) is not str or not value for value in ids)
                or len(ids) != len(set(ids))):
            raise SemanticChoiceError('Resolving cast options require unique current IDs')
        object.__setattr__(self, 'cast_options', options)

    def choice_schema(self):
        legal_values = [self.selection] if self.cast_options else []
        if self.allow_decline:
            legal_values.append('decline')
        return {'field':'choice','legal_values':legal_values,
                'cast_options':[thaw_value(option) for option in self.cast_options],
                'cast_options_when':{'field':'choice','value':self.selection}}


@dataclass(frozen=True, slots=True)
class ObjectChoice:
    field_name: str
    legal_refs: tuple[str, ...]
    zones: tuple[str, ...]
    minimum: int = 1
    maximum: int = 1
    optional: bool = False
    distinct: bool = True
    visibility: Visibility = "public"
    owner_relation: str = "any"
    controller_relation: str = "any"
    predicates: FrozenMap = field(default_factory=FrozenMap)
    schema_extras: FrozenMap = field(default_factory=FrozenMap)
    allowed_cardinalities: tuple[int, ...] | None = None

    def __post_init__(self) -> None:
        _string(self.field_name, field_name="object field_name")
        if not self.zones or any(not zone for zone in self.zones):
            raise SemanticChoiceError("An object choice requires named zones")
        if len(self.legal_refs) != len(set(self.legal_refs)):
            raise SemanticChoiceError("Object choice legal refs must be unique")
        _integer(self.minimum, field_name="object minimum")
        _integer(self.maximum, field_name="object maximum")
        if self.minimum > self.maximum:
            raise SemanticChoiceError("Object choice minimum exceeds maximum")
        if self.maximum > len(self.legal_refs):
            raise SemanticChoiceError(
                "Object choice maximum exceeds the legal-ref count"
            )
        if self.optional and self.minimum != 0:
            raise SemanticChoiceError(
                "An optional object choice must have a zero minimum"
            )
        if self.allowed_cardinalities is not None:
            counts = self.allowed_cardinalities
            if (
                not isinstance(counts, tuple)
                or not counts
                or any(type(count) is not int for count in counts)
                or counts != tuple(sorted(set(counts)))
                or counts[0] != self.minimum
                or counts[-1] != self.maximum
            ):
                raise SemanticChoiceError(
                    "Object choice cardinalities must be sorted unique integers spanning its bounds"
                )
        if self.visibility not in {"public", "actor_private"}:
            raise SemanticChoiceError("Unknown object-choice visibility")
        if not isinstance(self.predicates, FrozenMap):
            object.__setattr__(self, "predicates", FrozenMap(self.predicates))
        if not isinstance(self.schema_extras, FrozenMap):
            object.__setattr__(
                self,
                "schema_extras",
                FrozenMap(self.schema_extras),
            )

    def choice_schema(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "field": self.field_name,
            "legal_refs": list(self.legal_refs),
        }
        if self.minimum != 1 or self.maximum != 1:
            result.update(
                {
                    "minimum": self.minimum,
                    "maximum": self.maximum,
                    "distinct": self.distinct,
                }
            )
        if self.optional:
            result["optional"] = True
        if self.allowed_cardinalities is not None:
            result["allowed_cardinalities"] = list(self.allowed_cardinalities)
        result.update(thaw_value(self.schema_extras))
        return result


@dataclass(frozen=True, slots=True)
class TargetAssignmentChoice:
    target_schema: FrozenMap
    default_targets: tuple[str, ...] = ()
    optional: bool = True
    may_retain_each_default: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.target_schema, FrozenMap):
            object.__setattr__(
                self,
                "target_schema",
                FrozenMap(self.target_schema),
            )

    def choice_schema(self) -> dict[str, Any]:
        return {
            "field": "targets",
            "optional": self.optional,
            "default": list(self.default_targets),
            "target_schema": thaw_value(self.target_schema),
            **({"may_retain_each_default": True} if self.may_retain_each_default else {}),
        }


@dataclass(frozen=True, slots=True)
class OrderingChoice:
    field_name: str
    legal_refs: tuple[str, ...]
    complete_permutation: bool = True
    visibility: Visibility = "public"
    schema_extras: FrozenMap = field(default_factory=FrozenMap)

    def __post_init__(self) -> None:
        _string(self.field_name, field_name="ordering field_name")
        if len(self.legal_refs) != len(set(self.legal_refs)):
            raise SemanticChoiceError("Ordering refs must be unique")
        if self.visibility not in {"public", "actor_private"}:
            raise SemanticChoiceError("Unknown ordering visibility")
        if not isinstance(self.schema_extras, FrozenMap):
            object.__setattr__(
                self,
                "schema_extras",
                FrozenMap(self.schema_extras),
            )

    def choice_schema(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "field": self.field_name,
            "legal_refs": list(self.legal_refs),
            "distinct": True,
            "order": "as_selected",
        }
        if self.complete_permutation:
            result["minimum"] = len(self.legal_refs)
            result["maximum"] = len(self.legal_refs)
        result.update(thaw_value(self.schema_extras))
        return result


@dataclass(frozen=True, slots=True)
class LibraryPartitionChoice:
    """Order one private set into two complete destination groups."""

    field_name: str
    legal_refs: tuple[str, ...]
    visibility: Visibility = "actor_private"
    partitions: FrozenMap = field(
        default_factory=lambda: FrozenMap(
            {
                "top": {
                    _ORDER_SCHEMA_KEY: "top_to_bottom",
                    "label": "Top of library",
                },
                "bottom": {
                    _ORDER_SCHEMA_KEY: "bottom_to_top",
                    "label": "Bottom of library",
                },
            }
        )
    )
    legacy_destination: str | None = "library_bottom"

    def __post_init__(self) -> None:
        _string(self.field_name, field_name="library partition field_name")
        if not self.legal_refs:
            raise SemanticChoiceError(
                "A library partition choice requires at least one reference"
            )
        if len(self.legal_refs) != len(set(self.legal_refs)) or any(
            not ref for ref in self.legal_refs
        ):
            raise SemanticChoiceError(
                "Library partition refs must be nonempty and unique"
            )
        if self.visibility not in {"public", "actor_private"}:
            raise SemanticChoiceError("Unknown library-partition visibility")
        if not isinstance(self.partitions, FrozenMap):
            object.__setattr__(self, "partitions", FrozenMap(self.partitions))
        if len(self.partitions) != 2:
            raise SemanticChoiceError(
                "A library partition choice requires exactly two groups"
            )
        for name, descriptor in self.partitions.items():
            _string(name, field_name="library partition group")
            if not isinstance(descriptor, Mapping) or not isinstance(
                descriptor.get(_ORDER_SCHEMA_KEY), str
            ):
                raise SemanticChoiceError(
                    "Library partition groups require an ordering"
                )
        if self.legacy_destination is not None:
            _string(
                self.legacy_destination,
                field_name="library partition legacy destination",
            )

    def choice_schema(self) -> dict[str, Any]:
        result = {
            "field": self.field_name,
            "shape": "ordered_partition",
            "legal_refs": list(self.legal_refs),
            "partitions": thaw_value(self.partitions),
            "complete": True,
            "distinct": True,
        }
        if self.legacy_destination is not None:
            result["destination"] = self.legacy_destination
        return result


@dataclass(frozen=True, slots=True)
class SearchChoice:
    field_name: str
    legal_refs: tuple[str, ...]
    searched_zone: str
    destination: str
    minimum: int
    maximum: int
    may_fail_to_find: bool
    reveal: bool
    shuffle: bool
    predicates: FrozenMap = field(default_factory=FrozenMap)

    def __post_init__(self) -> None:
        _string(self.field_name, field_name="search field_name")
        _string(self.searched_zone, field_name="searched_zone")
        _string(self.destination, field_name="search destination")
        _integer(self.minimum, field_name="search minimum")
        _integer(self.maximum, field_name="search maximum")
        if self.minimum > self.maximum or self.maximum > len(self.legal_refs):
            raise SemanticChoiceError("Invalid search selection bounds")
        if not isinstance(self.predicates, FrozenMap):
            object.__setattr__(self, "predicates", FrozenMap(self.predicates))


@dataclass(frozen=True, slots=True)
class ManaBundleChoice:
    field_name: str
    colors: tuple[str, ...]
    amount: int
    schema_version: int = 1

    def __post_init__(self):
        object.__setattr__(self,'colors',tuple(self.colors))
        _string(self.field_name,field_name='mana field_name')
        if (not self.colors or len(set(self.colors))!=len(self.colors)
                or any(type(color) is not str or color not in ('W','U','B','R','G') for color in self.colors)
                or type(self.schema_version) is not int or self.schema_version not in {1,2}
                or type(self.amount) is not int or self.amount<1 or self.schema_version==1 and self.amount>10):
            raise SemanticChoiceError('Mana bundle choice requires fixed positive output in colors')

    def choice_schema(self):
        return {'field':self.field_name,'type':'mana_bundle','allowed_colors':list(self.colors),
            'total':self.amount,'single_color':False}


@dataclass(frozen=True, slots=True)
class DistributionChoice:
    field_name: str
    legal_refs: tuple[str, ...]
    exact_total: int | None = None
    minimum_each: int = 0
    maximum_each: int | None = None
    maximum_total: int | None = None

    def __post_init__(self) -> None:
        _string(self.field_name, field_name="distribution field_name")
        if (self.exact_total is None) == (self.maximum_total is None):
            raise SemanticChoiceError("A distribution needs one exact or maximum total")
        budget = self.exact_total if self.maximum_total is None else self.maximum_total
        _integer(budget, field_name="distribution total")
        if any(type(ref) is not str or not ref for ref in self.legal_refs) or len(set(self.legal_refs)) != len(self.legal_refs):
            raise SemanticChoiceError("Distribution recipients must be distinct nonempty references")
        _integer(self.minimum_each, field_name="distribution minimum")
        if self.maximum_each is not None:
            _integer(
                self.maximum_each,
                field_name="distribution maximum",
            )
            if self.minimum_each > self.maximum_each:
                raise SemanticChoiceError(
                    "Distribution minimum exceeds maximum"
                )

    def choice_schema(self) -> dict[str, Any]:
        bound = {"exact_total": self.exact_total} if self.maximum_total is None else {"maximum_total": self.maximum_total}
        return {
            "field": self.field_name, "shape": "quantity_map", "legal_refs": list(self.legal_refs),
            "minimum_each": self.minimum_each, "maximum_each": self.maximum_each, **bound,
        }


@dataclass(frozen=True, slots=True)
class DecisionMapChoice:
    field_name: str
    legal_refs: tuple[str, ...]
    required: int
    legal_values: tuple[str, ...]
    companion_schema: FrozenMap = field(default_factory=FrozenMap)

    def __post_init__(self) -> None:
        _string(self.field_name, field_name="decision-map field_name")
        _integer(self.required, field_name="decision-map required")
        if self.required > len(self.legal_refs):
            raise SemanticChoiceError(
                "Decision-map required count exceeds legal refs"
            )
        if not self.legal_values:
            raise SemanticChoiceError(
                "Decision-map choices require legal values"
            )
        if not isinstance(self.companion_schema, FrozenMap):
            object.__setattr__(
                self,
                "companion_schema",
                FrozenMap(self.companion_schema),
            )

    def choice_schema(self) -> dict[str, Any]:
        result = {
            "field": self.field_name,
            "shape": "object_map",
            "legal_refs": list(self.legal_refs),
            "required": self.required,
            "legal_values": list(self.legal_values),
        }
        result.update(thaw_value(self.companion_schema))
        return result


@dataclass(frozen=True, slots=True)
class ReferenceSetChoice:
    field_name: str
    legal_refs: tuple[str, ...]
    minimum: int = 0
    maximum: int | None = None
    distinct: bool = True

    def __post_init__(self) -> None:
        _string(self.field_name, field_name="reference-set field_name")
        if len(self.legal_refs) != len(set(self.legal_refs)):
            raise SemanticChoiceError("Reference-set legal refs must be unique")
        _integer(self.minimum, field_name="reference-set minimum")
        maximum = len(self.legal_refs) if self.maximum is None else self.maximum
        _integer(maximum, field_name="reference-set maximum")
        if self.minimum > maximum or maximum > len(self.legal_refs):
            raise SemanticChoiceError("Invalid reference-set bounds")
        object.__setattr__(self, "maximum", maximum)

    def choice_schema(self) -> dict[str, Any]:
        return {
            "field": self.field_name,
            "legal_refs": list(self.legal_refs),
            "minimum": self.minimum,
            "maximum": self.maximum,
            "distinct": self.distinct,
        }


@dataclass(frozen=True, slots=True)
class OptionalVariableManaChoice:
    maximum: int

    def __post_init__(self):
        if type(self.maximum) is not int or self.maximum < 0:
            raise SemanticChoiceError("Optional mana requires a nonnegative payable bound")

    def choice_schema(self):
        return {
            "pay": {"type": "boolean", "label": "Pay the optional mana cost", "default": False},
            "x": {"type": "integer", "label": "X (mana to pay)", "minimum": 0,
                  "maximum": self.maximum, "default": 0},
        }


ChoiceModel = (
    ScalarChoice
    | OptionalVariableManaChoice
    | CastOrDeclineChoice
    | ObjectChoice
    | TargetAssignmentChoice
    | OrderingChoice
    | LibraryPartitionChoice
    | SearchChoice
    | DistributionChoice
    | ManaBundleChoice
    | DecisionMapChoice
    | ReferenceSetChoice
)


@dataclass(frozen=True, slots=True)
class SemanticChoiceRequest:
    prompt: str
    choice: ChoiceModel
    public_context: FrozenMap = field(default_factory=FrozenMap)
    simultaneous_actors: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _string(self.prompt, field_name="choice prompt")
        if (not isinstance(self.simultaneous_actors, tuple)
                or any(type(actor) is not str or not actor for actor in self.simultaneous_actors)
                or len(set(self.simultaneous_actors)) != len(self.simultaneous_actors)):
            raise SemanticChoiceError("Simultaneous choices require distinct participant seats")
        if not isinstance(self.public_context, FrozenMap):
            object.__setattr__(
                self,
                "public_context",
                FrozenMap(self.public_context),
            )

    def payload(self) -> dict[str, Any]:
        context = thaw_value(self.public_context)
        schema = self.choice.choice_schema()
        context.update(
            {
                "prompt": self.prompt,
                "legal_actions": [
                    {
                        "id": "choose",
                        "action": "choose",
                        "choice_schema": schema,
                    }
                ],
            }
        )
        return context


@dataclass(frozen=True, slots=True)
class SemanticChoiceFrame:
    semantic_program_id: str
    semantic_program_version: int | None
    stack_object: str
    instruction_pointer: int
    controller: str
    locals: FrozenMap = field(default_factory=FrozenMap)
    pending_choice_id: str | None = None
    schema_version: int = 2

    def __post_init__(self) -> None:
        if self.schema_version not in {1, 2}:
            raise SemanticChoiceError("Unsupported semantic frame version")
        _string(
            self.semantic_program_id,
            field_name="semantic_program_id",
            allow_empty=True,
        )
        _string(self.stack_object, field_name="stack_object")
        _integer(
            self.instruction_pointer,
            field_name="instruction_pointer",
        )
        _string(self.controller, field_name="controller")
        if self.semantic_program_version is not None:
            _integer(
                self.semantic_program_version,
                field_name="semantic_program_version",
                minimum=1,
            )
        if not isinstance(self.locals, FrozenMap):
            object.__setattr__(self, "locals", FrozenMap(self.locals))

    def with_pending_choice(self, decision_id: str) -> "SemanticChoiceFrame":
        return SemanticChoiceFrame(
            semantic_program_id=self.semantic_program_id,
            semantic_program_version=self.semantic_program_version,
            stack_object=self.stack_object,
            instruction_pointer=self.instruction_pointer,
            controller=self.controller,
            locals=self.locals,
            pending_choice_id=_string(
                decision_id,
                field_name="pending_choice_id",
            ),
            schema_version=self.schema_version,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "semantic_program_id": self.semantic_program_id,
            "semantic_program_version": self.semantic_program_version,
            "stack_object": self.stack_object,
            "instruction_pointer": self.instruction_pointer,
            "locals": thaw_value(self.locals),
            "controller": self.controller,
            "pending_choice_id": self.pending_choice_id,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "SemanticChoiceFrame":
        _require_exact_fields(
            value,
            required=(
                "schema_version",
                "semantic_program_id",
                "semantic_program_version",
                "stack_object",
                "instruction_pointer",
                "locals",
                "controller",
                "pending_choice_id",
            ),
            label="semantic frame",
        )
        locals_value = value["locals"]
        if not isinstance(locals_value, Mapping):
            raise SemanticChoiceError("semantic frame locals must be a mapping")
        return cls(
            schema_version=_integer(
                value["schema_version"],
                field_name="semantic frame schema_version",
                minimum=1,
            ),
            semantic_program_id=_string(
                value["semantic_program_id"],
                field_name="semantic_program_id",
                allow_empty=True,
            ),
            semantic_program_version=value["semantic_program_version"],
            stack_object=_string(
                value["stack_object"],
                field_name="stack_object",
            ),
            instruction_pointer=_integer(
                value["instruction_pointer"],
                field_name="instruction_pointer",
            ),
            locals=FrozenMap(locals_value),
            controller=_string(value["controller"], field_name="controller"),
            pending_choice_id=_optional_string(
                value["pending_choice_id"],
                field_name="pending_choice_id",
            ),
        )


@dataclass(frozen=True, slots=True)
class SemanticChoiceContinuation:
    handler_id: str
    handler_version: int
    stack_ref: str
    effect: FrozenMap
    remaining: tuple[FrozenMap, ...]
    destination: str | None
    note: str
    semantic_frame: SemanticChoiceFrame
    schema_version: int = 2

    def __post_init__(self) -> None:
        if self.schema_version != 2:
            raise SemanticChoiceError(
                "New semantic choice continuations require schema version 2"
            )
        _string(self.handler_id, field_name="handler_id")
        _integer(self.handler_version, field_name="handler_version", minimum=1)
        _string(self.stack_ref, field_name="stack_ref")
        if not isinstance(self.effect, FrozenMap):
            object.__setattr__(self, "effect", FrozenMap(self.effect))
        frozen_remaining: list[FrozenMap] = []
        for index, effect in enumerate(self.remaining):
            if not isinstance(effect, Mapping):
                raise SemanticChoiceError(
                    f"remaining[{index}] must be a mapping"
                )
            frozen_remaining.append(
                effect if isinstance(effect, FrozenMap) else FrozenMap(effect)
            )
        object.__setattr__(self, "remaining", tuple(frozen_remaining))

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "handler_id": self.handler_id,
            "handler_version": self.handler_version,
            "stack_ref": self.stack_ref,
            "effect": thaw_value(self.effect),
            "remaining": [thaw_value(effect) for effect in self.remaining],
            "destination": self.destination,
            "note": self.note,
            "semantic_frame": self.semantic_frame.to_dict(),
        }

    def with_pending_choice(self, decision_id: str) -> "SemanticChoiceContinuation":
        return SemanticChoiceContinuation(
            handler_id=self.handler_id,
            handler_version=self.handler_version,
            stack_ref=self.stack_ref,
            effect=self.effect,
            remaining=self.remaining,
            destination=self.destination,
            note=self.note,
            semantic_frame=self.semantic_frame.with_pending_choice(decision_id),
        )

    @classmethod
    def from_dict(
        cls,
        value: Mapping[str, Any],
        *,
        legacy_handler_id: str | None = None,
        legacy_handler_version: int | None = None,
    ) -> "SemanticChoiceContinuation":
        if value.get("schema_version") == 2:
            _require_exact_fields(
                value,
                required=(
                    "schema_version",
                    "handler_id",
                    "handler_version",
                    "stack_ref",
                    "effect",
                    "remaining",
                    "destination",
                    "note",
                    "semantic_frame",
                ),
                label="semantic choice continuation",
            )
            handler_id = _string(value["handler_id"], field_name="handler_id")
            handler_version = _integer(
                value["handler_version"],
                field_name="handler_version",
                minimum=1,
            )
        else:
            _require_exact_fields(
                value,
                required=(
                    "stack_ref",
                    "effect",
                    "remaining",
                    "destination",
                    "note",
                    "semantic_frame",
                ),
                label="legacy semantic choice continuation",
            )
            if legacy_handler_id is None or legacy_handler_version is None:
                raise SemanticChoiceError(
                    "Legacy continuation decoding requires a pinned handler"
                )
            handler_id = legacy_handler_id
            handler_version = legacy_handler_version
        effect = value["effect"]
        remaining = value["remaining"]
        frame = value["semantic_frame"]
        if not isinstance(effect, Mapping):
            raise SemanticChoiceError("continuation effect must be a mapping")
        if not isinstance(remaining, list) or any(
            not isinstance(item, Mapping) for item in remaining
        ):
            raise SemanticChoiceError(
                "continuation remaining effects must be a list of mappings"
            )
        if not isinstance(frame, Mapping):
            raise SemanticChoiceError(
                "continuation semantic_frame must be a mapping"
            )
        return cls(
            handler_id=handler_id,
            handler_version=handler_version,
            stack_ref=_string(value["stack_ref"], field_name="stack_ref"),
            effect=FrozenMap(effect),
            remaining=tuple(FrozenMap(item) for item in remaining),
            destination=_optional_string(
                value["destination"],
                field_name="destination",
            ),
            note=_string(value["note"], field_name="note", allow_empty=True),
            semantic_frame=SemanticChoiceFrame.from_dict(frame),
        )


@dataclass(frozen=True,slots=True)
class IntentResultAmount:
    intent_index: int
    effect_index: int
    field_name: str

    def __post_init__(self):
        _integer(self.intent_index,field_name='result intent index')
        _integer(self.effect_index,field_name='result effect index')
        if self.field_name not in {'amount','count','quantity','delta'}:raise SemanticChoiceError('Intent result amount field is unsupported')


@dataclass(frozen=True,slots=True)
class IntentResultObjects:
    intent_index: int
    effect_index: int
    field_name: str = 'cards'

    def __post_init__(self):
        _integer(self.intent_index,field_name='object result intent index')
        _integer(self.effect_index,field_name='object result effect index')
        if self.field_name!='cards':raise SemanticChoiceError('Object results bind only an explicit object collection')


@dataclass(frozen=True, slots=True)
class AutoContinue:
    reason: str
    prepend_effects: tuple[FrozenMap, ...] = ()
    amount_from_result: IntentResultAmount | None = None
    objects_from_result: IntentResultObjects | None = None
    player_draws_from_result: IntentResultPlayerDraws | None = None
    draw_after_life_from_result: bool = False
    committed_effects_from_result: int | None = None

    def __post_init__(self) -> None:
        _string(self.reason, field_name="auto-continue reason")
        if self.player_draws_from_result is not None and not isinstance(self.player_draws_from_result, IntentResultPlayerDraws):raise SemanticChoiceError('Player result drawing must be typed')
        if self.amount_from_result is not None and not isinstance(self.amount_from_result,IntentResultAmount):raise SemanticChoiceError('Automatic result amount binding must be typed')
        if self.objects_from_result is not None and not isinstance(self.objects_from_result,IntentResultObjects):raise SemanticChoiceError('Automatic object result binding must be typed')
        if type(self.draw_after_life_from_result) is not bool or self.draw_after_life_from_result and (
            self.amount_from_result != IntentResultAmount(0, 0, "delta")
            or len(self.prepend_effects) != 1
            or self.objects_from_result is not None or self.player_draws_from_result is not None
        ):
            raise SemanticChoiceError("A committed life and draw result needs exactly one shared amount")
        if self.committed_effects_from_result is not None and (
            type(self.committed_effects_from_result) is not int or self.committed_effects_from_result < 0
            or self.amount_from_result is not None or self.objects_from_result is not None
            or self.player_draws_from_result is not None or self.draw_after_life_from_result
        ):
            raise SemanticChoiceError("Committed effects require one exclusive result index")
        object.__setattr__(
            self,
            "prepend_effects",
            tuple(
                effect
                if isinstance(effect, FrozenMap)
                else FrozenMap(effect)
                for effect in self.prepend_effects
            ),
        )


    def resolved_effects(self,results):
        if self.committed_effects_from_result is not None:
            from ..rules.committed_quantity_followups import CommittedQuantityFollowup

            result = results.get(self.committed_effects_from_result)
            if not isinstance(result, CommittedQuantityFollowup):
                raise SemanticChoiceError("Automatic continuation requires its committed effects")
            return (*result.effects, *self.prepend_effects)
        if self.player_draws_from_result is not None:
            if self.amount_from_result is not None or self.objects_from_result is not None:raise SemanticChoiceError('Player draw results cannot share a scalar result binding')
            try:return (*self.player_draws_from_result.resolved_effects(results.get(self.player_draws_from_result.intent_index)), *self.prepend_effects)
            except ValueError as exc:raise SemanticChoiceError(str(exc)) from exc
        if self.amount_from_result is None and self.objects_from_result is None:
            return self.prepend_effects
        effects=list(self.prepend_effects)
        if self.objects_from_result is not None:
            spec=self.objects_from_result;refs=results.get(spec.intent_index)
            if not isinstance(refs,(list,tuple)) or any(type(ref) is not str or not ref for ref in refs) or len(set(refs))!=len(refs):
                raise SemanticChoiceError('Automatic object result is missing or malformed')
            if spec.effect_index>=len(effects) or spec.field_name not in effects[spec.effect_index]:raise SemanticChoiceError('Automatic object result destination is missing')
            effects[spec.effect_index]=FrozenMap({**dict(effects[spec.effect_index]),spec.field_name:list(refs)})
        if self.amount_from_result is None:return tuple(effects)
        spec=self.amount_from_result;amount=results.get(spec.intent_index)
        from ..counter_removal import AllCounterRemovalResult
        if isinstance(amount, AllCounterRemovalResult):
            if (spec != IntentResultAmount(0, 0, "count") or len(effects) != 1
                    or effects[0].get("op") != "draw" or effects[0].get("private") is not True):
                raise SemanticChoiceError("Counter removal must feed one private draw")
            amount = amount.total_removed
            if amount == 0:return ()
        if type(amount) is not int or amount<0:
            raise SemanticChoiceError('Automatic result amount is missing or malformed')
        if spec.effect_index>=len(self.prepend_effects) or spec.field_name not in self.prepend_effects[spec.effect_index]:
            raise SemanticChoiceError('Automatic result destination is missing')
        result_effect = effects[spec.effect_index]
        if spec.field_name == "delta":
            delta = result_effect["delta"]
            if (
                set(result_effect) != {"op", "player", "delta"} or result_effect.get("op") != "life"
                or type(delta) is not int or delta != 1
            ):
                raise SemanticChoiceError("A committed life amount requires its exact positive life instruction")
            if amount == 0:
                del effects[spec.effect_index]
                return tuple(effects)
        effects[spec.effect_index]=FrozenMap({**dict(result_effect),spec.field_name:amount})
        if self.draw_after_life_from_result:
            effects.append(FrozenMap({"op": "draw", "player": result_effect["player"], "count": amount, "private": True}))
        return tuple(effects)


@dataclass(frozen=True, slots=True)
class SemanticChoicePreparation:
    request: SemanticChoiceRequest | None
    continuation_effect: FrozenMap
    preparation_intents: tuple[Any, ...] = ()
    auto_continue: AutoContinue | None = None

    def __post_init__(self) -> None:
        if (self.request is None) == (self.auto_continue is None):
            raise SemanticChoiceError(
                "Preparation must issue a request or explicitly auto-continue"
            )
        if self.request is not None and self.request.simultaneous_actors and self.preparation_intents:
            raise SemanticChoiceError("Simultaneous choices must begin before any preparation commits")
        if not isinstance(self.continuation_effect, FrozenMap):
            object.__setattr__(
                self,
                "continuation_effect",
                FrozenMap(self.continuation_effect),
            )


def require_choice_version(effect: Mapping[str, Any], field: str, message: str) -> None:
    """Require the established version-one value without changing comparison rules."""
    if effect.get(field) != 1:
        raise SemanticChoiceError(message)


def choice_source_binding(effect: Mapping[str, Any], item: Any) -> tuple[str, str]:
    """Read the public controller and source fallbacks in their established order."""
    controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
    source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
    return controller, source_ref


def capability_choice_context(
    card_name: Any, capability: Any, controller: Any, source_ref: Any,
) -> FrozenMap:
    """Freeze the common public source fields for a capability-backed choice."""
    return FrozenMap({
        "card_name": card_name,
        "capability": capability,
        "controller": controller,
        "source_ref": source_ref,
    })


def legal_refs_choice_context(
    card_name: Any, source_ref: Any, controller: Any, legal_refs: Any,
) -> FrozenMap:
    """Freeze the common public source fields that expose legal references."""
    return FrozenMap({
        "card_name": card_name,
        "source_ref": source_ref,
        "controller": controller,
        "legal_refs": legal_refs,
    })


def prepare_choice_request(
    effect: Mapping[str, Any],
    *,
    prompt: str,
    choice: ChoiceModel,
    public_context: FrozenMap,
) -> SemanticChoicePreparation:
    """Build a requested preparation, then snapshot its continuation effect."""
    request = SemanticChoiceRequest(
        prompt=prompt,
        choice=choice,
        public_context=public_context,
    )
    return SemanticChoicePreparation(
        request=request,
        continuation_effect=FrozenMap(dict(effect)),
    )


@dataclass(frozen=True, slots=True)
class SemanticChoiceCompletion:
    intents: tuple[Any, ...] = ()
    prepend_effects: tuple[FrozenMap, ...] = ()
    repeat_effect: FrozenMap | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "prepend_effects",
            tuple(
                effect
                if isinstance(effect, FrozenMap)
                else FrozenMap(effect)
                for effect in self.prepend_effects
            ),
        )
        if self.repeat_effect is not None and not isinstance(
            self.repeat_effect, FrozenMap
        ):
            object.__setattr__(
                self,
                "repeat_effect",
                FrozenMap(self.repeat_effect),
            )


@dataclass(frozen=True, slots=True)
class SemanticChoiceResult:
    issued_decision_id: str | None = None
    auto_continued: bool = False

    def __post_init__(self) -> None:
        if bool(self.issued_decision_id) == self.auto_continued:
            raise SemanticChoiceError(
                "A choice result must issue one decision or auto-continue"
            )


_NO_PREPARATION_INTENT = object()


def automatic_preparation(
    *,
    reason: str,
    continuation_effect: Mapping[str, Any] | None = None,
    intent: Any = _NO_PREPARATION_INTENT,
    intents: tuple[Any, ...] = (),
    prepend_effects: tuple[FrozenMap, ...] = (),
    amount_from_result: IntentResultAmount | None = None,
    objects_from_result: IntentResultObjects | None = None,
    player_draws_from_result: IntentResultPlayerDraws | None = None,
    draw_after_life_from_result: bool = False,
    committed_effects_from_result: int | None = None,
) -> SemanticChoicePreparation:
    """Prepare a closed automatic step without repeating the choice envelope.

    Result bindings remain an AutoContinue contract. A singular intent keeps
    its identity; plural intents retain their supplied tuple and order. Empty
    continuation state is created independently for each preparation.
    """
    if intent is not _NO_PREPARATION_INTENT:
        if intents:
            raise SemanticChoiceError("Specify a singular intent or an intent tuple")
        intents = (intent,)
    automatic = AutoContinue(
        reason=reason,
        prepend_effects=prepend_effects,
        amount_from_result=amount_from_result,
        objects_from_result=objects_from_result,
        player_draws_from_result=player_draws_from_result,
        draw_after_life_from_result=draw_after_life_from_result,
        committed_effects_from_result=committed_effects_from_result,
    )
    return SemanticChoicePreparation(
        request=None,
        continuation_effect=FrozenMap() if continuation_effect is None else continuation_effect,
        preparation_intents=intents,
        auto_continue=automatic,
    )


def requested_preparation(
    *,
    prompt: str,
    choice: ChoiceModel,
    continuation_effect: Mapping[str, Any],
    public_context: FrozenMap | None = None,
    simultaneous_actors: tuple[str, ...] = (),
    preparation_intents: tuple[Any, ...] = (),
) -> SemanticChoicePreparation:
    """Issue one typed request with its explicit continuation and intent data."""
    request = SemanticChoiceRequest(
        prompt=prompt,
        choice=choice,
        public_context=FrozenMap() if public_context is None else public_context,
        simultaneous_actors=simultaneous_actors,
    )
    return SemanticChoicePreparation(
        request=request,
        continuation_effect=continuation_effect,
        preparation_intents=preparation_intents,
    )


def intent_completion(
    intent: Any,
    *,
    prepend_effects: tuple[FrozenMap, ...] = (),
    repeat_effect: FrozenMap | None = None,
) -> SemanticChoiceCompletion:
    """Complete a choice with one typed intent and explicit follow-up effects."""
    return SemanticChoiceCompletion(
        intents=(intent,),
        prepend_effects=prepend_effects,
        repeat_effect=repeat_effect,
    )


def _shared_actor_and_source_ref(
    effect: TypingMapping[str, Any],
    context: Any,
) -> tuple[str, str]:
    actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
    source_ref = str(effect.get("_source_ref") or "")
    return actor, source_ref


def shared_actor_source_fallback(
    effect: TypingMapping[str, Any],
    context: Any,
) -> tuple[str, str]:
    actor = str(
        effect.get("_actor")
        or effect.get("controller")
        or getattr(context, "actor", "")
        or ""
    )
    source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
    return actor, source_ref


def shared_actor_source_oid(
    effect: TypingMapping[str, Any],
    context: Any,
) -> tuple[str, str, str]:
    actor, source_ref = _shared_actor_and_source_ref(effect, context)
    source_oid = str(effect.get("_source_object_id") or "")
    return actor, source_ref, source_oid


def shared_continuation_phase_controller_source(
    continuation_effect: TypingMapping[str, Any],
) -> tuple[str, str, str]:
    phase = str(continuation_effect.get("phase") or "")
    controller = str(continuation_effect.get("controller") or "")
    source_ref = str(continuation_effect.get("source_ref") or "")
    return phase, controller, source_ref


def shared_target_resolution_flags(
    effect: TypingMapping[str, Any],
) -> tuple[str, bool, bool]:
    target_ref = str(effect.get("target_ref") or "")
    had_target = bool(effect.get("had_target", True))
    target_illegal = bool(effect.get("target_illegal", False))
    return target_ref, had_target, target_illegal


def shared_require_version_actor_source(
    effect: TypingMapping[str, Any],
    context: Any,
    version_key: str,
    version_error: str,
) -> tuple[str, str]:
    require_choice_version(effect, version_key, version_error)
    return _shared_actor_and_source_ref(effect, context)


def shared_actor_source_turn_seq(
    effect: TypingMapping[str, Any],
    context: Any,
    turn_seq_fn: Callable[[Any], int],
) -> tuple[str, str, int]:
    actor, source_ref = _shared_actor_and_source_ref(effect, context)
    return actor, source_ref, turn_seq_fn(context)


def shared_require_version_actor_source_turn_seq(
    effect: TypingMapping[str, Any],
    context: Any,
    version_key: str,
    version_error: str,
    turn_seq_fn: Callable[[Any], int],
) -> tuple[str, str, int]:
    require_choice_version(effect, version_key, version_error)
    return shared_actor_source_turn_seq(effect, context, turn_seq_fn)


def shared_validate_version_and_actor(
    effect: TypingMapping[str, Any],
    context: Any,
    version_key: str,
    version_error: str,
    actor_error: str,
    *,
    expected_version: int = 1,
) -> str:
    if effect.get(version_key) != expected_version:
        raise SemanticChoiceError(version_error)
    actor = effect.get("_actor") or getattr(context, "actor", None)
    if type(actor) is not str or not actor:
        raise SemanticChoiceError(actor_error)
    return actor


def shared_bind_continuation_source(
    effect: TypingMapping[str, Any],
    controller: Any,
    source_ref: Any,
    *,
    source_object_id: Any = None,
) -> dict[str, Any]:
    continuation = dict(effect)
    continuation["controller"] = controller
    continuation["source_ref"] = source_ref
    if source_object_id:
        continuation["source_object_id"] = source_object_id
    return continuation


def shared_unpack_continuation_actor(
    continuation: Any,
    query: Any = None,
) -> tuple[Any, Any]:
    del query
    effect = continuation.effect
    return effect, effect.get("_actor")


def shared_unpack_continuation_player_candidates(
    continuation: Any,
) -> tuple[Any, Any, Any]:
    effect = continuation.effect
    return effect, effect.get("player"), effect.get("_candidates")


def shared_selected_max_one(
    response: TypingMapping[str, Any],
    error_message: str,
    *,
    key: str = "cards",
) -> Any:
    selected = response.get(key, ())
    if not isinstance(selected, (list, tuple)) or len(selected) > 1:
        raise SemanticChoiceError(error_message)
    return selected


def shared_choice_source_binding_and_target(
    effect: TypingMapping[str, Any],
    item: Any,
    resolve_target_ref: Callable[[Any, Any], str],
) -> tuple[Any, str, str, str]:
    controller, source_ref = choice_source_binding(effect, item)
    source_object_id = str(
        effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
    )
    target_ref = str(effect.get("target_ref") or resolve_target_ref(effect, item))
    return controller, source_ref, source_object_id, target_ref


def shared_resolve_source_ref(effect: TypingMapping[str, Any], item: Any) -> str:
    return str(effect.get("source_ref") or getattr(item, "ref", "") or "")


def shared_continuation_reason(continuation: Any, default: str) -> str:
    frame = getattr(continuation, "semantic_frame", None)
    label = getattr(frame, "label", None)
    return str(label) if isinstance(label, str) and label else default


def shared_automatic_preparation(
    effect: TypingMapping[str, Any],
    reason: str,
    *,
    intents: Sequence[Any] = (),
    prepend_effects: Sequence[Any] = (),
    freeze_prepend: bool = False,
) -> Any:
    prepended = tuple(FrozenMap(step) for step in prepend_effects) if freeze_prepend else prepend_effects
    return automatic_preparation(
        continuation_effect=FrozenMap(effect),
        intents=intents,
        reason=reason,
        prepend_effects=prepended,
    )


def reject_auto_continue_response(message: str) -> NoReturn:
    raise SemanticChoiceError(message)


def build_auto_prepare_with_source(
    effect: TypingMapping[str, Any],
    item: Any,
    *,
    reason: str,
    target_ref: str | None = None,
) -> Any:
    controller, source_ref = choice_source_binding(effect, item)
    source_object_id = str(
        effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
    )
    cont = dict(effect)
    cont["controller"] = controller
    cont["source_ref"] = source_ref
    if source_object_id:
        cont["source_object_id"] = source_object_id
    if target_ref is not None:
        cont["target_ref"] = target_ref
    return automatic_preparation(reason=reason, continuation_effect=FrozenMap(cont))


def shared_resolve_actor_d65c6cbd(effect: Mapping[str, Any], context: Any) -> str:
    actor = str(effect.get("_actor") or effect.get("player") or getattr(context, "actor", "") or "")
    if actor == "$controller":
        return str(getattr(context, "actor", "") or "")
    return actor

def shared_resolve_controller_from_effect_or_item(effect: Mapping[str, Any], item: Any) -> str:
    raw = str(effect.get("controller") or getattr(item, "controller", "") or "")
    if raw == "$controller":
        return str(getattr(item, "controller", "") or "")
    return raw

def shared_require_continuation_player_and_candidates(
    continuation: Any,
    query: Any,
    *,
    error_message: str,
    candidates_key: str = "_candidates",
    error_cls: type[Exception] = SemanticChoiceError,
) -> tuple[TypingMapping[str, Any], str, TypingMapping[str, Any]]:
    effect = continuation.effect
    player = effect.get("player")
    candidates = effect.get(candidates_key)
    if (
        type(player) is not str
        or player not in query.active_seats
        or not isinstance(candidates, TypingMapping)
    ):
        raise error_cls(error_message)
    return effect, player, candidates

def shared_extract_single_candidate_card_ref(
    response: TypingMapping[str, Any],
    candidates: TypingMapping[str, Any],
    *,
    count_message: str,
    illegal_message_fmt: str,
    error_cls: type[Exception] = SemanticChoiceError,
) -> tuple[str, Any]:
    selected = response.get("cards", ())
    if not isinstance(selected, (list, tuple)) or len(selected) != 1:
        raise error_cls(count_message)
    ref = selected[0]
    if type(ref) is not str or ref not in candidates:
        raise error_cls(illegal_message_fmt.format(ref=ref))
    return ref, candidates[ref]

def shared_validate_frozen_instruction_optional_single_card(
    effect: TypingMapping[str, Any],
    base: TypingMapping[str, Any],
    player: str,
    query: Any,
    response: TypingMapping[str, Any],
    *,
    instruction_fn: Callable[[str], TypingMapping[str, Any]],
    frozen_map_cls: type[Any] = FrozenMap,
    unavailable_message: str,
    count_message: str,
    illegal_message: str,
    error_cls: type[Exception] = SemanticChoiceError,
) -> str | None:
    if (
        "candidates" not in effect
        or type(base.get("schema_version")) is not int
        or base != frozen_map_cls(instruction_fn(player))
        or player not in query.active_seats
    ):
        raise error_cls(unavailable_message)
    selected = response.get("cards")
    if not isinstance(selected, (list, tuple)) or len(selected) > 1:
        raise error_cls(count_message)
    if not selected:
        return None
    ref, = selected
    if type(ref) is not str or ref not in effect["candidates"]:
        raise error_cls(illegal_message)
    return ref
