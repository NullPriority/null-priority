"""Pure game-entity value dataclasses extracted from ``quorune.model``.

Keeps ``GameState`` and engine/record orchestration inside ``quorune.model``
so ``quorune.semantic_runtime`` never imports ``quorune.model``.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from typing import Any, Literal
from .card_printing import CardPrinting
from .designated_construction import IdentitySnapshot
from .composition_storage import PermanentCompositionStorage
from .transaction_snapshot import borrow_checkpoint_card_fields
from .source_continuity import SourceContinuityHistory
from .spell_mana_counts import SpellManaSpentCounts, normalize_stack_mana_counts
from .cast_face_offers import omen_resolution_binding
from .phasing_model import PhasingRecord
from .shared_type_doors import SharedTypeDoors

_COLORED_MANA_SYMBOLS = tuple("WUBRG")

ObjectKind = Literal[
    "card",
    "token",
    "spell_copy",
    "card_copy",
    "emblem",
    "dungeon",
]

def _validate_counter_stamps(stamps, counters):
    if not isinstance(stamps, dict):
        raise ValueError("Malformed counter timestamps")
    for name, stamp in stamps.items():
        if (type(name) is not str or not name.strip() or type(stamp) is not int or stamp <= 0
                or type(counters.get(name)) is not int or counters[name] <= 0):
            raise ValueError("Invalid counter timestamp")



@dataclass(frozen=True, slots=True)
class GoadDesignation:
    """One player's noncopiable goad designation on one permanent.

    The subject owns this value by containment in ``CardInstance``. A zone
    change therefore removes it with the rest of the old object's state.
    ``expires_at_turns_begun`` is the goading player's next turn boundary,
    including an extra turn.
    """

    player: str
    expires_at_turns_begun: int
    created_turn_sequence: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "GoadDesignation":
        return cls(
            player=str(data["player"]),
            expires_at_turns_begun=int(data["expires_at_turns_begun"]),
            created_turn_sequence=int(data.get("created_turn_sequence", 0)),
        )


@dataclass(slots=True)
class CardInstance:
    object_id: str
    ref: str
    oracle_id: str
    printed_name: str
    owner: str
    controller: str
    zone: str
    printing: CardPrinting | None = field(default=None, kw_only=True)
    is_token: bool = False
    is_commander: bool = False
    # CR 903.3 designation belongs to this physical card, not its Oracle
    # identity or current logical incarnation. ``None`` is retained for
    # historical Game Record v3 checkpoints created before identity v2.
    initial_identity: IdentitySnapshot | None = field(default=None, kw_only=True)
    commander_designation_id: str | None = None
    # CR 903.9a offers one command-zone state action per graveyard/exile
    # incarnation. ``None`` preserves historical Game Record v3 payloads.
    commander_zone_choice_logical_id: str | None = None
    zone_change_counter: int = 0
    zone_timestamp: int = 0
    world_supertype_timestamp: int | None = None
    has_left_battlefield: bool = False
    tapped: bool = False
    face_down: bool = False
    active_face: str | None = None
    shared_type_doors: SharedTypeDoors | None = None
    # CR 701.27f pins activated/triggered transform instructions to the
    # number of face changes observed when the ability was put on the stack.
    # Zero is omitted from historical Game Record v3 payloads.
    transform_count: int = 0
    phased_out: bool = False
    phasing_record: PhasingRecord | None = None
    # Starts only when a new source-bound control ability participates. None
    # preserves historical record payloads and untracked source behavior.
    source_continuity: SourceContinuityHistory | None = None
    counters: dict[str, int] = field(default_factory=dict)
    marked_damage: int = 0
    deathtouch_damage: bool = False
    # CR 701.19a one-shot destruction replacement effects attached to this
    # logical object. Zero is omitted from Game Record v3 for checkpoint
    # compatibility.
    regeneration_shields: int = 0
    temporary_keywords: list[str] = field(default_factory=list)
    goaded_by: list[GoadDesignation] = field(default_factory=list)
    suspected_at: int | None = None
    # CR 701.37b noncopiable permanent designation. ``None`` means the
    # current logical object has not become monstrous.  The recorded value
    # supports rules text that later refers to the N used for monstrosity.
    monstrous_value: int | None = None
    # CR 702.112b public noncopiable designation for this logical object.
    # False is omitted from serialized state for historical replay parity.
    renowned: bool = False
    # CR 701.64 public designation. False is omitted from historical checkpoints.
    harnessed: bool = False
    # CR 716.2b public noncopiable Class level designation. ``None`` means
    # the permanent has no explicit designation and is treated as level 1.
    class_level: int | None = None
    # CR 702.84a creates one public noncopiable designation and leave-
    # battlefield replacement on the returned logical object.
    unearthed: bool = False
    annotations: dict[str, Any] = field(default_factory=dict)
    attached_to: str | None = None
    attachments: list[str] = field(default_factory=list)
    acquired_control_turn_count: int = 0
    acquired_control_timestamp: int = 0
    entered_battlefield_turn_sequence: int = 0
    revealed_to: list[str] = field(default_factory=list)
    known_to: list[str] = field(default_factory=list)
    attacking: str | None = None
    blocking: str | None = None
    battle_protector: str | None = None
    object_kind: ObjectKind = "card"
    permanent_composition: PermanentCompositionStorage | None = None
    keyword_counter_timestamps: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Keep legacy token state compatible with the typed object kind."""

        if not isinstance(self.keyword_counter_timestamps, dict):
            raise ValueError("Malformed keyword counter timestamps")
        if self.keyword_counter_timestamps:
            _validate_counter_stamps(self.keyword_counter_timestamps, self.counters)

        if self.is_token:
            self.object_kind = "token"
        elif self.object_kind == "token":
            self.is_token = True
        if self.object_kind not in {
            "card",
            "token",
            "spell_copy",
            "card_copy",
            "emblem",
            "dungeon",
        }:
            raise ValueError(
                f"Unsupported game object kind {self.object_kind!r}"
            )
        if self.object_kind == "dungeon" and (
            self.zone != "command" or self.owner != self.controller or self.is_commander
        ):
            raise ValueError("A dungeon is a nontraditional object owned in the command zone")
        if self.initial_identity is not None and (
            type(self.initial_identity) is not IdentitySnapshot
            or self.initial_identity.oracle_id != self.oracle_id
            or self.initial_identity.chosen is not None
        ):
            raise ValueError("Invalid physical identity binding")
        if self.commander_designation_id == "":
            raise ValueError("Commander designation IDs cannot be empty")
        if self.commander_designation_id is not None and not self.is_commander:
            raise ValueError(
                "Only a designated commander card may carry a commander ID"
            )
        if self.commander_zone_choice_logical_id == "":
            raise ValueError(
                "Commander zone-choice logical IDs cannot be empty"
            )
        if (
            self.commander_zone_choice_logical_id is not None
            and not self.is_commander
        ):
            raise ValueError(
                "Only a commander may carry zone-choice state"
            )
        if self.shared_type_doors is not None and (
            not isinstance(self.shared_type_doors, SharedTypeDoors) or self.zone != "battlefield"
        ):
            raise ValueError("Door designations require a battlefield object")
        if self.phasing_record is not None and (
            not isinstance(self.phasing_record, PhasingRecord) or self.phased_out is not True or self.zone != "battlefield"
        ):
            raise ValueError("Phasing records require their phased-out battlefield object")
        if type(self.deathtouch_damage) is not bool:
            raise ValueError("Deathtouch damage state must be a boolean")
        if self.source_continuity is not None and not isinstance(self.source_continuity, SourceContinuityHistory):
            raise ValueError("Duration source continuity requires typed retained history")
        if type(self.transform_count) is not int or self.transform_count < 0:
            raise ValueError("Transform count must be a nonnegative integer")
        if (
            type(self.regeneration_shields) is not int
            or self.regeneration_shields < 0
        ):
            raise ValueError(
                "Regeneration shield state must be a nonnegative integer"
            )
        if self.monstrous_value is not None and (
            type(self.monstrous_value) is not int
            or self.monstrous_value < 0
        ):
            raise ValueError(
                "A monstrous designation value must be a nonnegative integer"
            )
        if type(self.renowned) is not bool:
            raise ValueError("A renowned designation must be a boolean")
        if type(self.harnessed) is not bool or (self.harnessed and self.zone != "battlefield"):
            raise ValueError("Harnessed must be a boolean on the current battlefield permanent")
        if self.suspected_at is not None and (
            type(self.suspected_at) is not int or self.suspected_at < 0 or self.zone != "battlefield"
        ):
            raise ValueError("A suspected designation requires a battlefield timestamp")
        if self.class_level is not None and (
            type(self.class_level) is not int
            or self.class_level not in {2, 3}
        ):
            raise ValueError("A Class level designation must be 2 or 3")
        if type(self.unearthed) is not bool:
            raise ValueError("An unearthed designation must be a boolean")
        if (
            type(self.acquired_control_timestamp) is not int
            or self.acquired_control_timestamp < 0
        ):
            raise ValueError(
                "Control-acquisition timestamp must be a nonnegative integer"
            )
        if self.permanent_composition is not None:
            if not isinstance(self.permanent_composition,PermanentCompositionStorage):
                raise ValueError('Live permanent composition requires typed physical storage')
            self.permanent_composition.validate_carrier(self)

    @staticmethod
    def controller_in_zone(card, zone: str) -> str | None:
        """Storage can retain a seat after control has ended."""
        if zone == "command" and isinstance(card, OwnerControlledCommandCard):
            return card.owner
        if zone in ("battlefield", "stack") or (
            zone == "command" and getattr(card, "object_kind", None) == "emblem"
        ):
            return card.controller
        return None

    @staticmethod
    def outside_owner(*, involved: CardInstance | None = None,
                      sideboard_starter: str | None = None,
                      legal_owner: str | None = None) -> str:
        """CR 108.3b. An involved game's registration has precedence."""
        if involved is not None:
            if not isinstance(involved, CardInstance) or not involved.is_card_object:
                raise ValueError("Expected a registered physical card")
            seat = involved.owner
        else:
            seat = sideboard_starter if sideboard_starter is not None else legal_owner
        if type(seat) is not str or not seat.strip():
            raise ValueError("Missing outside owner")
        return seat

    @property
    def logical_object_id(self) -> str:
        """Authoritative identity for the object's current incarnation."""

        return f"{self.object_id}@{self.zone_change_counter}"

    @property
    def is_card_object(self) -> bool:
        return self.object_kind == "card"

    @property
    def is_spell_copy(self) -> bool:
        return self.object_kind == "spell_copy"

    @property
    def is_card_copy(self) -> bool:
        return self.object_kind == "card_copy"

    def to_dict(self, *, copy_payload: bool = True) -> dict[str, Any]:
        payload = None if copy_payload else borrow_checkpoint_card_fields(
            self, _CARD_INSTANCE_FIELDS, _CARD_SERIALIZED_FIELDS,
        )
        if payload is None:
            payload = asdict(self)
        for name, rule in _CARD_WIRE_RULES.items():
            omit = not getattr(self, name) if rule == _CARD_OMIT_FALSE else getattr(self, name) is None
            if omit:
                payload.pop(name)
            elif rule == _CARD_SERIALIZE:
                payload[name] = getattr(self, name).to_dict()
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CardInstance":
        payload = dict(data)
        if "owner_controlled_command_version" in payload:
            version = payload.pop("owner_controlled_command_version")
            if (type(version) is not int or version != 1 or payload.get("zone") != "command"
                    or payload.get("owner") != payload.get("controller")):
                raise ValueError("Invalid owner-controlled command projection")
            cls = OwnerControlledCommandCard
        if "initial_identity" in payload:
            payload["initial_identity"] = IdentitySnapshot.from_dict(payload["initial_identity"])
        if "printing" in payload:
            payload["printing"] = CardPrinting.from_dict(payload["printing"])
        if 'permanent_composition' in payload:
            payload['permanent_composition']=PermanentCompositionStorage.from_dict(payload['permanent_composition'])
        if "source_continuity" in payload:
            payload["source_continuity"] = SourceContinuityHistory.from_dict(payload["source_continuity"])
        if "shared_type_doors" in payload:
            payload["shared_type_doors"] = SharedTypeDoors.from_dict(payload["shared_type_doors"])
        if "phasing_record" in payload:
            payload["phasing_record"] = PhasingRecord.from_dict(payload["phasing_record"])
        payload["goaded_by"] = [
            GoadDesignation.from_dict(value)
            for value in payload.get("goaded_by", [])
        ]
        return cls(**payload)



_CARD_INSTANCE_FIELDS = tuple(field.name for field in fields(CardInstance))

# These exceptions retain Game Record v3 wire omissions. Keep their observation
# order for the explicit serializers and custom getters on the Python path.
_CARD_OMIT_NONE = 1
_CARD_OMIT_FALSE = 2
_CARD_SERIALIZE = 3
_CARD_WIRE_RULES = {
    "printing": _CARD_SERIALIZE,
    "initial_identity": _CARD_SERIALIZE,
    "permanent_composition": _CARD_SERIALIZE,
    "source_continuity": _CARD_OMIT_NONE,
    "phasing_record": _CARD_SERIALIZE,
    "commander_designation_id": _CARD_OMIT_NONE,
    "commander_zone_choice_logical_id": _CARD_OMIT_NONE,
    "monstrous_value": _CARD_OMIT_NONE,
    "suspected_at": _CARD_OMIT_NONE,
    "renowned": _CARD_OMIT_FALSE,
    "harnessed": _CARD_OMIT_FALSE,
    "class_level": _CARD_OMIT_NONE,
    "unearthed": _CARD_OMIT_FALSE,
    "regeneration_shields": _CARD_OMIT_FALSE,
    "acquired_control_timestamp": _CARD_OMIT_FALSE,
    "keyword_counter_timestamps": _CARD_OMIT_FALSE,
    "transform_count": _CARD_OMIT_FALSE,
    "shared_type_doors": _CARD_SERIALIZE,
}
_CARD_SERIALIZED_FIELDS = frozenset(name for name, rule in _CARD_WIRE_RULES.items() if rule == _CARD_SERIALIZE)


class OwnerControlledCommandCard(CardInstance):
    """Live Vanguard and Scheme projections (CR 109.4e-f)."""

    __slots__ = ()

    def to_dict(self, *, copy_payload: bool = True) -> dict[str, Any]:
        payload = super().to_dict(copy_payload=copy_payload)
        payload["owner_controlled_command_version"] = 1
        return payload



@dataclass(slots=True)
class StackItem:
    stack_id: str
    ref: str
    kind: str
    controller: str
    label: str
    card_object_id: str | None = None
    source_object_id: str | None = None
    semantic_key: str | None = None
    targets: list[Any] = field(default_factory=list)
    modes: list[str] = field(default_factory=list)
    x_value: int | None = None
    chosen_face: str | None = None
    notes: str = ""
    default_destination: str | None = None
    visibility: list[str] = field(default_factory=list)
    context: dict[str, Any] = field(default_factory=dict)
    # Immutable public cast-payment provenance used by typed rules such as
    # Sunburst.  This records distinct colors, not mana amounts, and remains
    # empty for stack copies because they were not cast.
    mana_colors_spent: tuple[str, ...] = ()
    # Public physical objects explicitly referred to by this stack object for
    # CR 609.7a source choices. This is deliberately separate from arbitrary
    # semantic context so private implementation data is never searched.
    referred_object_ids: list[str] = field(default_factory=list)
    mana_spent_counts: SpellManaSpentCounts | None = None
    y_value: int | None = None

    def _validate_variables(self) -> None:
        if self.y_value is not None and any(
            type(n) is not int or n < 0 for n in (self.x_value, self.y_value)
        ):
            raise ValueError("Y requires independent nonnegative X and Y values")

    def __post_init__(self) -> None:
        self._validate_variables()
        mana_colors = self.mana_colors_spent
        self.mana_spent_counts=normalize_stack_mana_counts(self.kind,self.card_object_id,self.mana_spent_counts)
        if not isinstance(mana_colors, (list, tuple)) or any(
            type(value) is not str or value not in _COLORED_MANA_SYMBOLS
            for value in mana_colors
        ):
            raise ValueError(
                "Stack mana colors spent must be WUBRG symbols"
            )
        if len(mana_colors) != len(set(mana_colors)):
            raise ValueError(
                "Stack mana colors spent cannot contain duplicates"
            )
        self.mana_colors_spent = tuple(
            color for color in _COLORED_MANA_SYMBOLS if color in mana_colors
        )
        values = self.referred_object_ids
        if not isinstance(values, (list, tuple)) or any(
            type(value) is not str or not value for value in values
        ):
            raise ValueError(
                "Stack referred-object IDs must be nonempty strings"
            )
        self.referred_object_ids = list(dict.fromkeys(values))

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        self._validate_variables()
        if self.y_value is None:
            payload.pop("y_value")
        if not self.mana_colors_spent:
            # Preserve historical Game Record v3 checkpoint payloads.
            payload.pop("mana_colors_spent")
        if not self.referred_object_ids:
            # Preserve historical Game Record v3 checkpoint payloads.
            payload.pop("referred_object_ids")
        if self.mana_spent_counts is None:payload.pop('mana_spent_counts')
        else:payload['mana_spent_counts']=self.mana_spent_counts.to_dict()
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "StackItem":
        item = cls(**data)
        omen_resolution_binding(item)
        return item



@dataclass(slots=True)
class DelayedTrigger:
    trigger_id: str
    ref: str
    controller: str
    label: str
    source_object_id: str | None
    event_kind: str
    condition: dict[str, Any]
    stack_template: dict[str, Any]
    source_logical_object_id: str | None = None
    once: bool = True
    created_turn_sequence: int = 0
    expires_turn_sequence: int | None = None
    active: bool = True
    # Objects explicitly referred to by the waiting delayed triggered ability.
    referred_object_ids: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        values = self.referred_object_ids
        if not isinstance(values, (list, tuple)) or any(
            type(value) is not str or not value for value in values
        ):
            raise ValueError(
                "Delayed-trigger referred-object IDs must be nonempty strings"
            )
        self.referred_object_ids = list(dict.fromkeys(values))
        from .received_damage_model import RECEIVED_DAMAGE_WATCH_FIELD, ReceivedDamageWatch

        if RECEIVED_DAMAGE_WATCH_FIELD in self.stack_template:
            ReceivedDamageWatch.from_trigger(self)
        if isinstance(self.condition, dict) and "next_cast_copy" in self.condition:
            from .event_spell_copy_model import next_cast_copy_trigger_spec

            next_cast_copy_trigger_spec(self)
        if isinstance(self.condition, dict) and "watched_attack_on_monarch" in self.condition:
            from .rules.delayed_counter_shapes import validate_monarch_attack_watch

            validate_monarch_attack_watch(self)
        if isinstance(self.condition, dict) and "declared_combat_counter" in self.condition:
            from .rules.delayed_counter_shapes import validate_combat_counter_trigger

            validate_combat_counter_trigger(self)
        from .rules.eot_subtype_combat_damage import FIELD as EOT_SUBTYPE_FIELD, validate_eot_subtype_combat_damage_trigger
        if isinstance(self.condition, dict) and EOT_SUBTYPE_FIELD in self.condition:
            validate_eot_subtype_combat_damage_trigger(self)
        if isinstance(self.condition, dict) and "watched_combat_damage_draw" in self.condition:
            from .delayed_combat_draw_model import validate_watched_combat_draw_trigger

            validate_watched_combat_draw_trigger(self)
        if isinstance(self.condition, dict) and "next_cast_library_access" in self.condition:
            from .next_cast_library_model import validate_next_cast_library_trigger

            validate_next_cast_library_trigger(self)
        from .turn_creature_cast_draw_model import TURN_CREATURE_CAST_DRAW_FIELD, validate_turn_creature_cast_draw_trigger

        if isinstance(self.condition, dict) and TURN_CREATURE_CAST_DRAW_FIELD in self.condition:
            validate_turn_creature_cast_draw_trigger(self)
        from .next_creature_cast_entry_model import FIELD as NEXT_CREATURE_CAST_ENTRY, validate_next_creature_cast_entry_trigger
        if isinstance(self.condition, dict) and NEXT_CREATURE_CAST_ENTRY in self.condition:
            validate_next_creature_cast_entry_trigger(self)
        from .rules.summon_brynhildr import BRYNHILDR_HASTE_FIELD, validate_next_creature_cast_haste_trigger
        if isinstance(self.condition, dict) and BRYNHILDR_HASTE_FIELD in self.condition:
            validate_next_creature_cast_haste_trigger(self)

        from .life_gain_watcher_model import validate_optional_watcher

        validate_optional_watcher(self)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        if self.source_logical_object_id is None:
            payload.pop("source_logical_object_id")
        if not self.referred_object_ids:
            payload.pop("referred_object_ids")
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DelayedTrigger":
        return cls(**data)



@dataclass(slots=True)
class Event:
    event_id: int
    revision: int
    turn_sequence: int
    active_player: str | None
    phase: str
    step: str
    actor: str | None
    code: str
    summary: str
    details: dict[str, Any] = field(default_factory=dict)
    visibility: list[str] = field(default_factory=list)
    importance: int = 1
    changed_objects: list[str] = field(default_factory=list)
    changed_players: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Event":
        return cls(**data)

