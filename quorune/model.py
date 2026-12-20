from __future__ import annotations

from .ninjutsu_reveal_version import read_reveal_version, reveal_fields

import copy
import json
from collections.abc import Iterable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, Mapping

if TYPE_CHECKING:
    from .variant_setup import CommandZone
    from .planar import PlanarTable
    from .rules.influence_snapshot import InfluenceSnapshot
    from .rules.variant_spec import VariantSpec

from .card_printing import CardPrinting
from .designated_construction import IdentitySnapshot, registered_identity_version
from .commander_pairing_model import CommanderPairingKind, pairing_fields
from .composition_storage import PermanentCompositionStorage
from .dungeon_progress import DungeonJourney
from .creature_subtypes import canonical_creature_subtype
from .mandatory_loop_model import MandatoryLinkedLoopWatch
from .native_rules import native as _native
from .spell_resolution_name_model import SpellResolutionNameLedger
from .spell_resolution_name_codec import read_resolution_name_ledger, resolution_name_state_fields
from .sealed_journal import OpportunityJournal, SealedJournal, SealedJournalRow, seal_journal_row
from .transaction_snapshot import (
    borrow_checkpoint_card_batch,
    borrow_checkpoint_card_fields,
    copy_transaction_state,
    finish_checkpoint_card_rows,
)

from .library_search_model import (
    COMMITTED_LIBRARY_SEARCH_VERSION,
    FETCH_ENTRY_PLACEMENT_VERSION,
    committed_library_search_fields,
    fetch_entry_placement_fields,
    read_committed_library_search_version,
    read_fetch_entry_placement_version,
)
from .continuous_effect_model import (
    CONTINUOUS_DEPENDENCY_ORDER_VERSION,
    continuous_dependency_order_fields,
    read_continuous_dependency_order_version,
)
from .damage_modifier_state import (
    DamagePreventionShield,
    DamageRedirectionEffect,
    SHIELD_COUNTER_DAMAGE_VERSION_FIELD,
    read_shield_counter_damage_version,
)
from .permanent_event_state_model import BATTLEFIELD_ENTRY_PLAYER_VERSION_FIELD, read_battlefield_entry_player_version
from .turn_priority_model import (
    ELIMINATION_EVENT_VERSION_FIELD,
    PRIORITY_CONCESSION_RESUME_FIELD,
    PRIORITY_CONCESSION_STABILIZATION_VERSION_FIELD,
    POST_RESOLUTION_PRIORITY_SEAT_FIELD,
    POST_RESOLUTION_PRIORITY_VERSION_FIELD,
    read_elimination_event_version,
    read_post_resolution_priority_seat,
    read_post_resolution_priority_version,
    read_priority_concession_resume,
    read_priority_concession_stabilization_version,
)
from .damage_source import (
    DAMAGE_PREVENTION_RESULT_VERSION_FIELD,
    read_damage_prevention_result_version,
)
from .declaration_rule_effects import (
    ContinuousJournalEffect,
    continuous_journal_effect_from_dict,
)
from .trigger_batches import PendingTriggerBatch, TriggerBatchError
from .extra_combat_model import (
    EXTRA_COMBAT_PHASES_FIELD,
    INSERTED_MAIN_COUNT_FIELD,
    MAIN_PHASE_COMBATS_FIELD,
    MainPhaseCombatSchedule as LegacyMainPhaseCombatSchedule,
    decode_extra_combat_phases,
    decode_inserted_main_phase_count,
    decode_main_phase_combat_schedule as decode_legacy_main_phase_combat_schedule,
)
from .rules.main_phase_combat_model import (
    SCHEDULE_FIELD,
    MainPhaseCombatSchedule,
    decode_main_phase_combat_schedule,
)
from .additional_beginning_model import (
    ADDITIONAL_BEGINNING_FIELD, AdditionalBeginningPhases, decode_additional_beginning,
)
from .additional_end_step_model import ADDITIONAL_END_STEPS_FIELD, AdditionalEndSteps, decode_additional_end_steps
from .turn_skip_model import ScheduledTurnSkip, decode_scheduled_turn_skips
from .next_player_untap_model import NextPlayerUntapRestriction, decode_next_player_untap_restrictions
from .util import normalize_mana_bundle, stable_json
from .source_continuity import SourceContinuityHistory
from .soulbond_model import SoulbondPair, canonical_pair_book
from .spell_mana_counts import (
    SpellManaSpentCounts, normalize_stack_mana_counts, spell_mana_counts_version,
    TREASURE_MANA_ORIGIN_VERSION_FIELD, treasure_mana_origin_version,
)
from .mana_source_counter_payment_model import (
    LAND_MANA_TAP_VERSION, land_mana_tap_event_fields, read_land_mana_tap_event_version,
    MANA_AUTO_PAYMENT_PREFERENCE_VERSION, mana_auto_payment_preference_fields,
    read_mana_payment_state_versions, mana_source_counter_payment_fields, mana_cost_order_fields,
)
from .ability_source_information import (
    ABILITY_SOURCE_INFORMATION_VERSION,
    ability_source_information_version,
)
from .declare_attack_cast_model import DeclaredPlayerAttackFact, declare_attack_cast_version
from .qualified_attack_model import QUALIFIED_ATTACK_FULL_STATS_VERSION, qualified_attack_facts_version
from .permanent_event_state_model import ZONE_EVENT_NUMERICS_VERSION, permanent_event_state_version
from .battle_cry_resolution_model import battle_cry_resolution_version
from .block_characteristic_model import block_characteristics_version
from .unblocked_attacker_model import CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION, unblocked_attacker_event_version
from .cast_face_offers import (
    CURRENT_CAST_FACE_OFFERS_VERSION,
    cast_face_offers_version,
    omen_resolution_binding,
    selected_face_state_fields,
    split_permanent_face_values_version,
)
from .cast_event_type_model import (
    CURRENT_CAST_EVENT_TYPE_SNAPSHOT_VERSION,
    cast_event_type_snapshot_fields,
    cast_event_type_snapshot_version,
    read_cast_event_type_snapshot_version,
    CURRENT_CARD_PLAY_EVENT_FACT_VERSION,
    card_play_event_fact_state_fields,
    card_play_event_fact_version,
    read_card_play_event_fact_version,
    LEGENDARY_SORCERY_FIELD,
    legendary_sorcery_rule_version,
    read_legendary_sorcery_rule_version,
)
from .cast_source_placement_model import (
    cast_placement_state_fields, cast_source_placement_version, read_target_announcement_timing_version,
)
from .phasing_model import PREPARED_PHASE_IN_VERSION, PhasingRecord, phasing_lifecycle_version
from .printed_mana_cost_model import (
    CURRENT_PRINTED_MANA_COST_VERSION,
    MANA_ORIGIN_VERSION, mana_origin_fields, read_mana_origin_version,
    printed_mana_cost_format_fields,
    read_printed_mana_cost_version,
)
from .explore_action_model import explore_action_version
from . import discard_effect_origin as discard_provenance
from .evolve import EVOLVE_ENTRANT_LKI_VERSION, EVOLVE_ENTRANT_LKI_VERSION_FIELD, evolve_entrant_lki_fields, evolve_entrant_lki_version
from .transform_timestamp_model import (
    modal_dfc_transform_version, transform_event_characteristics_version, transform_timestamp_version,
)
from .face_status_timestamp_model import face_status_timestamp_version
from .shared_type_doors import SHARED_TYPE_DOORS_VERSION, SharedTypeDoors
from .face_down_characteristics_model import (
    FACE_DOWN_DEPARTURE_REVEAL_VERSION, face_down_characteristics_version, face_down_departure_reveal_version,
)
from .library_selection_knowledge_model import library_selection_knowledge_version
from .ability_fragment_primitives import SAGA_INTRINSIC_ABILITY_VERSION, saga_intrinsic_ability_version
from .rad_counter_model import RAD_TRIGGER_VERSION, RAD_VERSION_FIELD, rad_trigger_version, read_rad_trigger_version
from .life_payment_log_model import LIFE_PAYMENT_LOG_VERSION, life_payment_log_version
from .characteristic_query_boundary_model import BATTLEFIELD_FRONT_FACE_VERSION, characteristic_query_boundary_version
from .stack_resolution_authority_model import (
    COPIED_SPELL_ENTRY_AUTHORITY_VERSION,
    PERMANENT_ENTRY_IDENTITY_VERSION,
    permanent_entry_identity_version,
    read_permanent_entry_identity,
    stack_resolution_authority_version,
    ward_discard_order_version,
    ward_mana_offer_version,
)
from .state_based_legend_model import legend_rule_choice_version
from .token_copy_value_model import predefined_token_name_version, token_copy_value_version
from .blocking_requirement_model import ResolvedBlockingRequirement,normalize_blocking_requirements
from .continuous_effect_model import ContinuousObjectIdentity
from .temporary_attack_requirement_model import normalize_combat_attack_requirements
from .banding_model import entry_attack_publication_version, ninjutsu_band_retention_version, normalize_attack_bands
from .counter_placement_event_model import counter_quantity_provenance_version

CONTROL_HISTORY_VERSION = 2
_COLORED_MANA_SYMBOLS = tuple("WUBRG")

ZoneName = Literal[
    "library",
    "hand",
    "battlefield",
    "graveyard",
    "exile",
    "command",
    "stack",
    "outside",
]

ObjectKind = Literal[
    "card",
    "token",
    "spell_copy",
    "card_copy",
    "emblem",
    "dungeon",
]

PrincipalRole = Literal["pilot", "arbiter", "analyst", "spectator", "admin"]

# Public/checkpoint field for generic player counter state. The value is also
# an exact printed card name, so architecture analysis treats only this named
# structural constant as schema vocabulary rather than card dispatch.
PLAYER_COUNTERS_FIELD = "counters"

from .turn_history_model import (
    COMMITTED_OCCURRENCE_HISTORY_KINDS, PUBLIC_MOVEMENT_HISTORY_KINDS,
    TurnHistoryEventKind, TurnHistoryEvent, TurnHistory, _TURN_HISTORY_EVENT_FIELDS,
)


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
_CARD_MEMBERS = vars(CardInstance)
_CARD_MRO = CardInstance.__mro__
_CARD_CHECKPOINT_LAYOUT = tuple(
    (name, _CARD_MEMBERS[name], _CARD_WIRE_RULES.get(name, 0))
    for name in _CARD_INSTANCE_FIELDS
)
_CARD_TO_DICT = CardInstance.to_dict
_CARD_TO_DICT_CODE = _CARD_TO_DICT.__code__
_CARD_BORROW = borrow_checkpoint_card_fields
_CARD_BORROW_CODE = _CARD_BORROW.__code__
_IDENTITY_MEMBERS = vars(IdentitySnapshot)
_IDENTITY_MRO = IdentitySnapshot.__mro__
_IDENTITY_TO_DICT = IdentitySnapshot.to_dict
_IDENTITY_TO_DICT_CODE = _IDENTITY_TO_DICT.__code__


def _stock_identity_type():
    if (
        IdentitySnapshot.__mro__ is _IDENTITY_MRO
        and "__getattribute__" not in _IDENTITY_MEMBERS
        and "__getattr__" not in _IDENTITY_MEMBERS
        and _IDENTITY_MEMBERS.get("to_dict") is _IDENTITY_TO_DICT
        and _IDENTITY_TO_DICT.__code__ is _IDENTITY_TO_DICT_CODE
    ):
        return IdentitySnapshot
    return None


def _checkpoint_card_rows(cards, copy_payload):
    batch = None
    if (
        copy_payload is False
        and type(cards) is dict
        and CardInstance.__mro__ is _CARD_MRO
        and "__getattribute__" not in _CARD_MEMBERS
        and "__getattr__" not in _CARD_MEMBERS
        and _CARD_MEMBERS.get("to_dict") is _CARD_TO_DICT
        and _CARD_TO_DICT.__code__ is _CARD_TO_DICT_CODE
        and borrow_checkpoint_card_fields is _CARD_BORROW
        and _CARD_BORROW.__code__ is _CARD_BORROW_CODE
    ):
        batch = borrow_checkpoint_card_batch(
            cards, CardInstance, _CARD_MEMBERS, _CARD_CHECKPOINT_LAYOUT,
            identity_type=_stock_identity_type(),
        )
    return finish_checkpoint_card_rows(cards, CardInstance, copy_payload, batch)


_NATIVE_PLAYER_CHECKPOINT = getattr(_native, "copy_player_checkpoint_fields", None)
_STANDARD_DTO_ASDICT = asdict
_STANDARD_DTO_ASDICT_CODE = asdict.__code__
_DTO_ASDICT_GLOBALS = asdict.__globals__
_STANDARD_DTO_ASDICT_INNER = _DTO_ASDICT_GLOBALS.get("_asdict_inner")
_STANDARD_DTO_ASDICT_INNER_CODE = getattr(_STANDARD_DTO_ASDICT_INNER, "__code__", None)


def _checkpoint_dto_layout(model):
    members = vars(model)
    return (
        model.__mro__, members, model.__dataclass_fields__,
        tuple((entry.name, entry, members[entry.name], False) for entry in fields(model)),
    )


def _copy_checkpoint_dto(value, layout, nested=None):
    if (
        _NATIVE_PLAYER_CHECKPOINT is None
        or asdict is not _STANDARD_DTO_ASDICT
        or asdict.__code__ is not _STANDARD_DTO_ASDICT_CODE
        or asdict.__kwdefaults__ is None
        or asdict.__kwdefaults__.get("dict_factory") is not dict
        or _DTO_ASDICT_GLOBALS.get("fields") is not fields
        or _DTO_ASDICT_GLOBALS.get("_asdict_inner") is not _STANDARD_DTO_ASDICT_INNER
        or _STANDARD_DTO_ASDICT_INNER_CODE is None
        or _STANDARD_DTO_ASDICT_INNER.__code__ is not _STANDARD_DTO_ASDICT_INNER_CODE
    ):
        return None
    return _NATIVE_PLAYER_CHECKPOINT(value, layout, nested)


class OwnerControlledCommandCard(CardInstance):
    """Live Vanguard and Scheme projections (CR 109.4e-f)."""

    __slots__ = ()

    def to_dict(self, *, copy_payload: bool = True) -> dict[str, Any]:
        payload = super().to_dict(copy_payload=copy_payload)
        payload["owner_controlled_command_version"] = 1
        return payload


@dataclass(slots=True)
class YieldPolicy:
    mode: str = "none"
    created_revision: int = 0
    created_event_sequence: int = 0
    created_stack_change_epoch: int = 0
    created_public_change_epoch: int = 0
    created_draw_epoch: int = 0
    created_action_change_epoch: int = 0
    created_turn_sequence: int = 0
    created_priority_epoch: int = 0
    created_active_player: str | None = None
    created_phase: str | None = None
    created_step: str | None = None
    created_land_plays_remaining: int | None = None
    action_signature: str | None = None
    stack_signature: str | None = None
    expires_turn_sequence: int | None = None
    expires_on_stack_change: bool = True
    expires_on_hand_change: bool = True
    expires_on_battlefield_change: bool = True
    stop_phase: str | None = None
    stop_step: str | None = None
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        if type(self) is YieldPolicy:
            payload = _copy_checkpoint_dto(self, _YIELD_POLICY_LAYOUT)
            if payload is not None:
                return payload
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "YieldPolicy":
        return cls(**(data or {}))


@dataclass(slots=True)
class PlayerState:
    seat: str
    name: str
    life: int = 40
    poison: int = 0
    energy: int = 0
    # Poison and energy retain their historical first-class fields. Other
    # public counter kinds live here so CR 122/701.34 does not require a new
    # PlayerState attribute for every future card-defined counter name.
    counters: dict[str, int] = field(default_factory=dict)
    in_game: bool = True
    mana_pool: dict[str, int] = field(default_factory=lambda: normalize_mana_bundle(None))
    zones: dict[str, list[str]] = field(
        default_factory=lambda: {
            "library": [],
            "hand": [],
            "battlefield": [],
            "graveyard": [],
            "exile": [],
            "command": [],
            "outside": [],
        }
    )
    # CR 303.4c/701.3 reciprocal player-attachment sources. Empty is omitted
    # from Game Record v3 checkpoints for historical compatibility.
    attachments: list[str] = field(default_factory=list)
    commander_casts: dict[str, int] = field(default_factory=dict)
    commander_damage_received: dict[str, int] = field(default_factory=dict)
    turns_begun: int = 0
    last_upkeep_timestamp: int = 0
    land_plays_remaining: int = 1
    max_hand_size: int = 7
    mulligans_taken: int = 0
    mulligan_penalty: int = 0
    mulligan_status: str = "pending"  # pending, bottoming, kept
    kept_hand: bool = False
    attempted_empty_draw: bool = False
    draw_history: list[dict[str, Any]] = field(default_factory=list)
    decision_notes: list[dict[str, Any]] = field(default_factory=list)
    rules_seen: list[str] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)
    yield_policy: YieldPolicy = field(default_factory=YieldPolicy)
    dungeon_journey: DungeonJourney | None = None
    commander_pairing: CommanderPairingKind | None = None
    counter_timestamps: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.dungeon_journey is not None and not isinstance(self.dungeon_journey, DungeonJourney):
            raise ValueError("Player dungeon state requires a typed journey")
        if (
            type(self.last_upkeep_timestamp) is not int
            or self.last_upkeep_timestamp < 0
        ):
            raise ValueError(
                "Last-upkeep timestamp must be a nonnegative integer"
            )
        normalized: dict[str, int] = {}
        for raw_name, raw_amount in self.counters.items():
            name = " ".join(str(raw_name).casefold().split())
            if not name:
                raise ValueError("Player counters require a nonempty name")
            if name in {"poison", "energy"}:
                raise ValueError(
                    "Poison and energy use their compatibility state fields"
                )
            if type(raw_amount) is not int or raw_amount < 0:
                raise ValueError(
                    "Player counter amounts must be nonnegative integers"
                )
            if raw_amount:
                if name in normalized:
                    raise ValueError(
                        "Player counter names must remain unique after normalization"
                    )
                normalized[name] = raw_amount
        self.counters = normalized
        if self.counter_timestamps or not isinstance(self.counter_timestamps, dict):
            from .counter_state import player_counter_snapshot

            _validate_counter_stamps(self.counter_timestamps, player_counter_snapshot(self))
        if any(
            type(object_id) is not str or not object_id
            for object_id in self.attachments
        ) or len(self.attachments) != len(set(self.attachments)):
            raise ValueError(
                "Player attachment sources must be unique nonempty object IDs"
            )

    def to_dict(self) -> dict[str, Any]:
        payload = None
        if (
            type(self) is PlayerState
            and _YIELD_POLICY_LAYOUT[1].get("to_dict") is _YIELD_POLICY_TO_DICT
            and _YIELD_POLICY_TO_DICT.__code__ is _YIELD_POLICY_TO_DICT_CODE
        ):
            payload = _copy_checkpoint_dto(self, _PLAYER_CHECKPOINT_LAYOUT, _PLAYER_NESTED_LAYOUTS)
        if payload is None:
            payload = asdict(self)
            payload["yield_policy"] = self.yield_policy.to_dict()
        # Preserve historical v3 checkpoints by omitting empty optional fields.
        for key in (PLAYER_COUNTERS_FIELD, "last_upkeep_timestamp", "attachments", "counter_timestamps"):
            if not getattr(self, key):
                payload.pop(key)
        payload.pop("commander_pairing")
        payload.update(pairing_fields(self.commander_pairing))
        if payload.pop("dungeon_journey") is not None:
            payload["dungeon_journey"] = self.dungeon_journey.to_dict()
        return payload

    def __deepcopy__(self, memo: dict[int, Any]) -> "PlayerState":
        cls = type(self)
        if cls is not PlayerState:
            return _deepcopy_dataclass_slots(self, memo, _PLAYER_SLOT_NAMES)
        copied = object.__new__(cls)
        memo[id(self)] = copied
        for name in _PLAYER_SLOT_NAMES:
            setattr(copied, name, _deepcopy_model_value(getattr(self, name), memo))
        return copied

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PlayerState":
        payload = dict(data)
        payload["mana_pool"] = normalize_mana_bundle(payload.get("mana_pool"))
        payload["yield_policy"] = YieldPolicy.from_dict(payload.get("yield_policy"))
        if "commander_pairing" in payload:
            payload["commander_pairing"] = CommanderPairingKind(payload["commander_pairing"])
        if "dungeon_journey" in payload:
            payload["dungeon_journey"] = DungeonJourney.from_dict(payload["dungeon_journey"])
        return cls(**payload)


_YIELD_POLICY_LAYOUT = _checkpoint_dto_layout(YieldPolicy)
_YIELD_POLICY_TO_DICT = YieldPolicy.to_dict
_YIELD_POLICY_TO_DICT_CODE = _YIELD_POLICY_TO_DICT.__code__
_PLAYER_CHECKPOINT_LAYOUT = _checkpoint_dto_layout(PlayerState)
_PLAYER_NESTED_LAYOUTS = (_YIELD_POLICY_LAYOUT, _checkpoint_dto_layout(DungeonJourney))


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
class TurnEntry:
    turn_id: str
    player: str
    extra: bool = False
    source: str | None = None
    created_sequence: int = 0
    skip_steps: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TurnEntry":
        return cls(**data)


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
class CombatState:
    attackers_declared: bool = False
    blockers_declared: bool = False
    # Historical CR 508.8 predicate. It survives removal from combat.
    had_attacking_creature: bool = False
    declared_player_attacks: DeclaredPlayerAttackFact | None = None
    attackers: dict[str, str] = field(default_factory=dict)  # attacker object -> defender seat/object
    # The defending-player relationship and attacked-object kind are fixed
    # when an attacker is declared.  They remain available if an attacked
    # permanent later leaves combat, as required by CR 506.4c and 508.5.
    attack_target_context: dict[str, dict[str, str]] = field(
        default_factory=dict
    )
    # Every rules-defined defending player, including opponents not attacked.
    # Decision scheduling derives the actually attacked subset separately.
    defending_players: list[str] = field(default_factory=list)
    blocker_cursor: int = 0
    blockers: dict[str, list[str]] = field(default_factory=dict)  # attacker -> blocker object ids
    # These creatures still block after their former attack's row is replaced.
    # Absence in a checkpoint retains the historical combat representation.
    detached_blocker_ids: list[str] | None = field(default_factory=list)
    damage_assignments: list[dict[str, Any]] = field(default_factory=list)
    # Allocated once when this combat's first damage step is initialized.  The
    # same identity covers both first-strike and ordinary damage steps while a
    # later additional combat receives a distinct identity.
    damage_sequence_id: str | None = None
    damage_step_index: int = 0
    damage_step_initialized: bool = False
    first_strike_step: bool = False
    ordinary_second_damage_combatants: list[str] = field(
        default_factory=list
    )
    no_combat_damage_attackers: list[str] = field(default_factory=list)
    blocking_requirements:tuple[ResolvedBlockingRequirement,...]=()
    attack_bands: tuple = ()
    attack_requirements: tuple[ContinuousObjectIdentity, ...] = ()
    # CR 506.7: Declaration-time snapshot of creatures subject to an attack
    # requirement, independent of legality or later removal of the effect.
    required_attackers: tuple[str, ...] = ()
    required_attacker_identities: tuple[str, ...] = ()

    # CR 802.2a / 805.10e, independent of live damage destinations.
    last_attacks: dict[str, dict[str, str]] = field(default_factory=dict)

    def __post_init__(self):
        if isinstance(self.declared_player_attacks, Mapping):
            self.declared_player_attacks = DeclaredPlayerAttackFact.from_dict(self.declared_player_attacks)
        elif self.declared_player_attacks is not None and not isinstance(self.declared_player_attacks, DeclaredPlayerAttackFact):
            raise ValueError('Combat declaration facts require a typed snapshot')
        if not isinstance(self.last_attacks, dict):
            raise ValueError("Expected per-attacker combat history")
        for oid, row in self.last_attacks.items():
            from .combat_relationship_state import AttackDeclarationAssignment
            if not isinstance(row, dict) or type(row.get("attacker")) is not str or not row["attacker"]:
                raise ValueError("Expected attacker incarnation")
            checked = AttackDeclarationAssignment(
                oid, row.get("target"), row.get("kind"), row.get("defending_player"),
                row.get("logical_object_id"),
            )
            if row != {"attacker": row["attacker"], **checked.target_context}:
                raise ValueError("Malformed attack history")
        self.blocking_requirements=normalize_blocking_requirements(self.blocking_requirements)
        self.attack_requirements = normalize_combat_attack_requirements(self.attack_requirements)
        self.attack_bands=normalize_attack_bands(self.attack_bands)
        detached = self.detached_blocker_ids
        if detached is not None and (
            type(detached) is not list
            or any(type(object_id) is not str or not object_id for object_id in detached)
            or detached != sorted(set(detached))
        ):
            raise ValueError("Detached blockers require distinct object identities in canonical order")
        suppressed = self.no_combat_damage_attackers
        if (
            type(suppressed) is not list
            or any(type(object_id) is not str or not object_id for object_id in suppressed)
            or suppressed != sorted(set(suppressed))
        ):
            raise ValueError("No-combat-damage attackers require distinct logical identities in canonical order")
        for attr, label in (
            ("required_attackers", "Required attackers require distinct object refs in canonical order"),
            ("required_attacker_identities", "Required attacker identities require distinct logical identities in canonical order"),
        ):
            values = getattr(self, attr)
            if isinstance(values, list):
                values = tuple(values)
            if (
                type(values) is not tuple
                or any(type(value) is not str or not value for value in values)
                or values != tuple(sorted(set(values)))
            ):
                raise ValueError(label)
            setattr(self, attr, values)

    def had_to_attack(self, attacker: str) -> bool:
        """CR 506.7: whether the given ref or logical identity had to attack."""
        if type(attacker) is not str or not attacker:
            raise ValueError("had_to_attack requires a nonempty attacker identity")
        return attacker in self.required_attackers or attacker in self.required_attacker_identities

    def blocker_object_ids(self) -> Iterator[str]:
        """Read all blocking roles, including those without a current pair."""
        for assigned in self.blockers.values():
            yield from assigned
        yield from self.detached_blocker_ids or ()

    def fresh(
        self, *, damage_sequence_id: str | None = None, defending_players: Iterable[str] = (),
    ) -> "CombatState":
        """Reset phase-local facts while retaining the checkpoint's combat semantics."""
        return CombatState(
            damage_sequence_id=damage_sequence_id, defending_players=list(defending_players),
            detached_blocker_ids=None if self.detached_blocker_ids is None else [],
        )

    def __deepcopy__(self, memo: dict[int, Any]) -> "CombatState":
        return _deepcopy_dataclass_slots(self, memo, _COMBAT_STATE_SLOT_NAMES)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        if not self.last_attacks:
            payload.pop("last_attacks")
        # Historical Game Record v3 checkpoints predate this additive field.
        if self.declared_player_attacks is None:
            payload.pop('declared_player_attacks')
        else:
            payload['declared_player_attacks'] = self.declared_player_attacks.to_dict()
        # Omitting the empty value preserves their canonical serialization.
        if self.damage_sequence_id is None:
            payload.pop("damage_sequence_id")
        if self.detached_blocker_ids is None:
            payload.pop("detached_blocker_ids")
        if self.blocking_requirements:payload['blocking_requirements']=[v.to_dict() for v in self.blocking_requirements]
        else:payload.pop('blocking_requirements')
        if self.attack_requirements:
            payload["attack_requirements"] = [value.to_dict() for value in self.attack_requirements]
        else:
            payload.pop("attack_requirements")
        if self.attack_bands:payload['attack_bands']=[value.to_dict() for value in self.attack_bands]
        else:payload.pop('attack_bands')
        if not self.no_combat_damage_attackers:
            payload.pop("no_combat_damage_attackers")
        if self.required_attackers:
            payload["required_attackers"] = list(self.required_attackers)
        else:
            payload.pop("required_attackers")
        if self.required_attacker_identities:
            payload["required_attacker_identities"] = list(self.required_attacker_identities)
        else:
            payload.pop("required_attacker_identities")
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CombatState":
        fields = dict(data)
        if "detached_blocker_ids" in fields and fields["detached_blocker_ids"] is None:
            raise ValueError("A checkpoint's detached blockers must be a list")
        fields.setdefault("detached_blocker_ids", None)
        return cls(**fields)


@dataclass(slots=True)
class DecisionGroup:
    decision_id: str
    kind: str
    role: str
    actors: list[str]
    allowed_actions: list[str]
    payload_by_actor: dict[str, dict[str, Any]] = field(default_factory=dict)
    simultaneous: bool = False
    responses: dict[str, dict[str, Any]] = field(default_factory=dict)
    continuation: dict[str, Any] = field(default_factory=dict)
    created_revision: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def __deepcopy__(self, memo: dict[int, Any]) -> "DecisionGroup":
        return _deepcopy_dataclass_slots(self, memo, _DECISION_GROUP_SLOT_NAMES)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DecisionGroup":
        return cls(**data)


@dataclass(slots=True)
class Capability:
    token: str
    decision_id: str
    principal: str
    role: str
    actor: str | None
    allowed_actions: list[str]
    created_revision: int
    consumed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def __deepcopy__(self, memo: dict[int, Any]) -> "Capability":
        return _deepcopy_dataclass_slots(self, memo, _CAPABILITY_SLOT_NAMES)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Capability":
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


_EVENT_FIELDS = tuple(entry.name for entry in fields(Event))


class FinalizedEvent(Event):
    """An event owned by the browser journal, with all payloads detached."""

    __slots__ = ()

    def __setattr__(self, name, value):
        raise TypeError("A finalized event is immutable")

    def __delattr__(self, name):
        raise TypeError("A finalized event is immutable")

    def __eq__(self, other):
        if type(other) not in (Event, FinalizedEvent):
            return NotImplemented
        return all(getattr(self, name) == getattr(other, name) for name in _EVENT_FIELDS)

    def to_dict(self) -> dict[str, Any]:
        return copy.deepcopy({name: getattr(self, name) for name in _EVENT_FIELDS})

    def __deepcopy__(self, memo):
        result = object.__new__(Event)
        memo[id(self)] = result
        for name in _EVENT_FIELDS:
            setattr(result, name, copy.deepcopy(getattr(self, name), memo))
        return result


def _finalize_event(event):
    if type(event) is not Event:
        return event
    row = seal_journal_row({name: getattr(event, name) for name in _EVENT_FIELDS})
    if type(row) is not SealedJournalRow:
        return event
    result = object.__new__(FinalizedEvent)
    for name, value in row.items():
        object.__setattr__(result, name, value)
    return result


class EventJournal(SealedJournal):
    _sealed_type = FinalizedEvent
    _seal_entry = staticmethod(_finalize_event)

    def snapshot(self):
        result = EventJournal()
        list.extend(result, self)
        return result


_TRANSACTION_JOURNAL_TYPES = (
    SealedJournalRow, FinalizedEvent, OpportunityJournal, EventJournal, Event, TurnHistoryEvent,
    _EVENT_FIELDS, _TURN_HISTORY_EVENT_FIELDS, object.__setattr__,
)


_CONFIG_VERSION_ERRORS = {
    "priority_special_actions_version": "Unsupported priority special actions version",
    "identical_trigger_order_version": "Unsupported identical trigger order version",
    "token_attack_history_version": "Unsupported token attack history version",
    "connive_occurrence_type_version": "Unsupported Connive occurrence type version",
    "mulligan_bottom_on_keep_version": "Unsupported mulligan timing version",
    "opening_draw_step_version": "Unsupported opening draw step version",
}


@dataclass(slots=True)
class GameConfig:
    format_name: str = "commander"
    review_profile: str = "commander_review"
    profile: str = "auto"
    starting_life: int = 40
    poison_to_lose: int = 10
    commander_damage_to_lose: int = 21
    opening_hand_size: int = 7
    free_mulligans: int | None = None
    first_player_draws_on_turn_one: bool | None = None
    auto_untap: bool = True
    auto_draw: bool = True
    strict_timing: bool = True
    strict_mana: bool = True
    seed: int | None = None
    hidden_information_mode: str = "seat-projected"
    priority_optimization: str = "conservative-yield"
    auto_resolve_registered_semantics: bool = True
    semantic_policy: str = "arbitrate_or_pause"
    auto_pass_empty_priority: bool = True
    manual_active_main_phase: bool = False
    realistic_mulligan_guard: bool = True
    max_players: int = 6
    trace_level: str = "standard"
    priority_special_actions_version: int | None = 1
    identical_trigger_order_version: int | None = 2
    token_attack_history_version: int | None = 1
    connive_occurrence_type_version: int | None = 1
    mulligan_bottom_on_keep_version: int | None = None
    opening_draw_step_version: int | None = 1
    giant_teams: dict[str, str] | None = None
    vanguard_modifiers: dict[str, int] | None = None
    archenemy_seat: str | None = None
    multiplayer: VariantSpec | None = None

    giant_order: tuple[tuple[str, str], tuple[str, str]] | None = None

    def __post_init__(self) -> None:
        if self.giant_order is not None:
            from .team import TeamLedger

            if (self.multiplayer is not None or type(self.giant_teams) is not dict
                    or self.format_name.strip().casefold() != "two_headed_giant"):
                raise ValueError("Unexpected Giant seating")
            TeamLedger.from_config(self, self.giant_teams)

    def validate_seating(self, order, players):
        """A sealed ring permits rotation to the starter, never permutation."""
        spec = self.multiplayer
        if spec is None:
            return
        from .rules.influence_snapshot import InfluenceError
        from .rules.variant_spec import VariantSpec
        if (type(spec) is not VariantSpec or not isinstance(players, Mapping)
                or set(players) != set(spec.seats)):
            raise InfluenceError("Multiplayer setup disagrees with players")
        if any(hasattr(player, "seat") and player.seat != key for key, player in players.items()):
            raise InfluenceError("Multiplayer setup disagrees with player seat")
        if (type(order) not in (tuple, list) or not order or order[0] not in spec.seats
                or tuple(order) != SeatingPlan.rotate(spec.seats, order[0])):
            raise InfluenceError("Multiplayer seat order disagrees with setup")

    def multiplayer_fields(self):
        if self.multiplayer is None:
            return {}
        from .rules.influence_snapshot import encode_options
        return {"multiplayer": encode_options(self.multiplayer)}

    @staticmethod
    def commander_profile_for_count(player_count: int) -> str:
        return "commander_duel" if player_count == 2 else "commander_multiplayer"

    def effective_profile(self, player_count: int) -> str:
        if self.profile != "auto":
            return self.profile
        return self.commander_profile_for_count(player_count)

    def effective_free_mulligans(self, player_count: int) -> int:
        if self.free_mulligans is not None:
            return self.free_mulligans
        # CR 103.5c, 903.12g. Profile names may be stale after a seat change.
        return int(player_count >= 3 or self.format_name.strip().casefold() == "brawl")

    def effective_first_player_draws(self, player_count: int) -> bool:
        # CR 103.8b, 800.7. The first Giant team skips its draw step.
        if self.format_name.strip().casefold() == "two_headed_giant":
            return False
        if player_count >= 3:
            return True
        return self.first_player_draws_on_turn_one if self.first_player_draws_on_turn_one is not None else False

    def to_dict(self) -> dict[str, Any]:
        return {name: value for name, value in asdict(self).items()
                if value is not None or (name not in _CONFIG_VERSION_ERRORS and name not in
                                         {"giant_order", "giant_teams", "vanguard_modifiers", "archenemy_seat",
                                          "multiplayer"})} | self.multiplayer_fields()

    def __deepcopy__(self, memo: dict[int, Any]) -> "GameConfig":
        return _deepcopy_dataclass_slots(self, memo, _GAME_CONFIG_SLOT_NAMES)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "GameConfig":
        if "giant_order" in data:
            order = data["giant_order"]
            if type(order) not in (list, tuple) or any(type(pair) not in (list, tuple) for pair in order):
                raise ValueError("Invalid Giant seating checkpoint")
            data = data | {"giant_order": tuple(tuple(pair) for pair in order)}
        if "multiplayer" in data:
            from .rules.influence_snapshot import decode_options
            data = data | {"multiplayer": decode_options(data["multiplayer"])}
        for field_name, error in _CONFIG_VERSION_ERRORS.items():
            supported = (1, 2) if field_name == "identical_trigger_order_version" else (1,)
            if field_name in data and (type(data[field_name]) is not int or data[field_name] not in supported):
                raise ValueError(error)
        return cls(**({field_name: None for field_name in _CONFIG_VERSION_ERRORS} | data))


def read_enlist_offer_version(data: Mapping[str, Any]) -> int | None:
    if "enlist_offer_version" not in data:
        return None
    value = data["enlist_offer_version"]
    if type(value) is not int or value != 1:
        raise ValueError("Unsupported enlist offer version")
    return value


def enlist_offer_fields(state: Any) -> dict[str, int]:
    value = getattr(state, "enlist_offer_version", None)
    if value is None:
        return {}
    fields = {"enlist_offer_version": value}
    read_enlist_offer_version(fields)
    return fields


def keyword_counter_timestamp_version(value: Any) -> int | None:
    if value is not None and (type(value) is not int or value not in (1, 2)):
        raise ValueError("Invalid keyword counter timestamp version")
    return value


def read_evoke_resolution_version(data: Mapping[str, Any]) -> int | None:
    if "evoke_resolution_version" not in data:
        return None
    value = data["evoke_resolution_version"]
    if type(value) is not int or value != 3:
        raise ValueError("Unsupported Evoke resolution version")
    return value


def evoke_resolution_fields(state: Any) -> dict[str, int]:
    version = getattr(state, "evoke_resolution_version", None)
    if version is None:
        return {}
    fields = {"evoke_resolution_version": version}
    read_evoke_resolution_version(fields)
    return fields


def unearth_leave_replacement_version(value: Any) -> int | None:
    if value is not None and (type(value) is not int or value != 1):
        raise ValueError("Unsupported Unearth leave replacement version")
    return value



LAND_ENTRY_PAYMENT_VALIDATION_FIELD = "land_entry_affordability_version"


def _validate_counter_stamps(stamps, counters):
    if not isinstance(stamps, dict):
        raise ValueError("Malformed counter timestamps")
    for name, stamp in stamps.items():
        if (type(name) is not str or not name.strip() or type(stamp) is not int or stamp <= 0
                or type(counters.get(name)) is not int or counters[name] <= 0):
            raise ValueError("Invalid counter timestamp")


def _decode_cards_with_counter_times(data, players=None):
    from .keyword_counters import keyword_counter_abilities

    cards = {oid: CardInstance.from_dict(card) for oid, card in data["cards"].items()}
    version = keyword_counter_timestamp_version(data.get("keyword_counter_timestamp_version"))
    clock = data.get("timestamp_sequence", 0)
    for player in (players or {}).values():
        if player.counter_timestamps and (
            version != 2 or type(clock) is not int or max(player.counter_timestamps.values()) > clock
        ):
            raise ValueError("Player counter timestamps disagree with checkpoint clock")
    for card in cards.values():
        if version == 1 and any(
            not keyword_counter_abilities({name: card.counters[name]})
            for name in card.keyword_counter_timestamps
        ):
            raise ValueError("Invalid keyword counter timestamp")
        if card.keyword_counter_timestamps and (
            version is None or type(clock) is not int
            or max(card.keyword_counter_timestamps.values()) > clock
        ):
            raise ValueError("Keyword counter timestamps disagree with checkpoint clock")
    return cards


def land_entry_affordability_version(value: Any) -> int | None:
    if value is not None and (type(value) is not int or value != 1):
        raise ValueError("Unsupported land entry payment validation version")
    return value


def land_entry_payment_validation_fields(value: Any) -> dict[str, int]:
    version = land_entry_affordability_version(value)
    return {LAND_ENTRY_PAYMENT_VALIDATION_FIELD: version} if version is not None else {}


def upkeep_completion_version(value: bool | None) -> int | None:
    if value is not None and type(value) is not bool:
        raise ValueError("Upkeep completion must be a Boolean")
    return None if value is None else 1


def read_upkeep_completion(data: dict[str, Any]) -> bool | None:
    if "upkeep_completed" not in data:
        return None
    value = data["upkeep_completed"]
    if type(value) is not bool:
        raise ValueError("A recorded upkeep completion must be a Boolean")
    return value


def read_scheduled_turn_fields(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "extra_turns": [TurnEntry.from_dict(turn) for turn in data.get("extra_turns", [])],
        "extra_combat_phases": decode_extra_combat_phases(data),
        "main_phase_extra_combats": decode_legacy_main_phase_combat_schedule(data),
        "main_phase_combat_schedule": decode_main_phase_combat_schedule(data),
        INSERTED_MAIN_COUNT_FIELD: decode_inserted_main_phase_count(data),
        "additional_beginning_phases": decode_additional_beginning(data),
        "additional_end_steps": decode_additional_end_steps(data),
        "scheduled_turn_skips": decode_scheduled_turn_skips(
            data.get("scheduled_turn_skips", ()), data["players"],
            active_player=data.get("active_player"), turn_sequence=int(data.get("turn_sequence", 0)),
        ),
        "next_player_untap_restrictions": decode_next_player_untap_restrictions(
            data.get("next_player_untap_restrictions", ()), data["players"],
        ),
    }


def _read_damage_replacement_fields(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "shield_counter_damage_version": read_shield_counter_damage_version(data),
        "damage_prevention_result_version": read_damage_prevention_result_version(data),
        "damage_prevention_shields": [
            DamagePreventionShield.from_dict(item) for item in data.get("damage_prevention_shields", [])
        ],
        "damage_redirections": [
            DamageRedirectionEffect.from_dict(item) for item in data.get("damage_redirections", [])
        ],
    }


@dataclass(slots=True)
class GameState:
    game_id: str
    config: GameConfig
    players: dict[str, PlayerState]
    cards: dict[str, CardInstance]
    deck_names: dict[str, str]
    # Trusted private opening only. Never project hidden order into Game Records.
    _draft_colors: tuple = field(default=(), init=False, repr=False)
    _registered_reveals: tuple = field(default=(), init=False, repr=False)
    _scheme_registration: tuple[CommandZone, ...] | None = field(
        default=None, kw_only=True, repr=False,
    )
    commander_oracle_ids: dict[str, list[str]]
    turn_order: list[str]
    current_turn: TurnEntry | None
    last_normal_turn_player: str | None
    # ``None`` is the explicit historical Game Record v3 compatibility mode
    # whose commander-damage ledgers were keyed by Oracle ID. New games use
    # physical commander designation identity version 2.
    commander_damage_identity_version: int | None = None
    # ``None`` preserves historical Game Record v3 command hashes. New games
    # use version 1 upkeep-relative control-acquisition history.
    control_history_version: int | None = None
    tap_state_event_version: int | None = None
    # Absent until a Soulbond pair first exists; preserve historical hashes.
    soulbond_pairs: tuple[SoulbondPair, ...] | None = None
    extra_turns: list[TurnEntry] = field(default_factory=list)
    extra_combat_phases: int = field(default=0, kw_only=True)
    main_phase_extra_combats: LegacyMainPhaseCombatSchedule | None = field(default=None, kw_only=True)
    main_phase_combat_schedule: MainPhaseCombatSchedule | None = field(default=None, kw_only=True)
    inserted_main_phase_count: int = field(default=0, kw_only=True)
    additional_beginning_phases: AdditionalBeginningPhases | None = field(default=None, kw_only=True)
    additional_end_steps: AdditionalEndSteps | None = field(default=None, kw_only=True)
    scheduled_turn_skips: list[ScheduledTurnSkip] = field(default_factory=list)
    next_player_untap_restrictions: tuple[NextPlayerUntapRestriction, ...] = field(default=(), kw_only=True)
    active_player: str | None = None
    priority_player: str | None = None
    priority_passes: list[str] = field(default_factory=list)
    priority_epoch: int = 0
    turn_sequence: int = 0
    phase_index: int = 0
    phase: str = "setup"
    step: str = "mulligan"
    stack: list[StackItem] = field(default_factory=list)
    delayed_triggers: list[DelayedTrigger] = field(default_factory=list)
    # Additive Game Record v3 state for durable CR 609.7/614.9/615 effects.
    shield_counter_damage_version: int | None = 1
    damage_prevention_result_version: int | None = 1
    # Historical checkpoints omit both arrays and deserialize as empty.
    damage_prevention_shields: list[DamagePreventionShield] = field(
        default_factory=list
    )
    damage_redirections: list[DamageRedirectionEffect] = field(
        default_factory=list
    )
    # Additive Game Record v3 duration journal. ``None`` preserves historical
    # checkpoints whose temporary continuous effects used annotations.
    continuous_dependency_order_version: int | None = CONTINUOUS_DEPENDENCY_ORDER_VERSION
    evoke_resolution_version: int | None = 3
    fetch_entry_placement_version: int | None = FETCH_ENTRY_PLACEMENT_VERSION
    committed_library_search_version: int | None = COMMITTED_LIBRARY_SEARCH_VERSION
    continuous_effects: list[ContinuousJournalEffect] | None = field(
        default_factory=list
    )
    # Authoritative CR 608.2i look-back facts. ``None`` is reserved for legacy
    # Game Record v3 checkpoints created before this additive feature existed.
    turn_history: TurnHistory | None = field(default_factory=TurnHistory)
    # Missing lifetime history is unavailable, never implicitly known-empty.
    spell_resolution_name_ledger: SpellResolutionNameLedger | None = None
    # CR 725 designation. ``None`` means no player has become the monarch.
    monarch: str | None = None
    monarch_exiles: list[dict[str, Any]] = field(default_factory=list)
    initiative: str | None = None
    # CR 731 public game designation. ``None`` is the initial state and also
    # preserves historical Game Record v3 payloads that predate day/night.
    day_night: Literal["day", "night"] | None = None
    pending_trigger_batches: list[PendingTriggerBatch] = field(
        default_factory=list
    )
    combat: CombatState = field(default_factory=CombatState)
    events: list[Event] = field(default_factory=list)
    annotations: list[dict[str, Any]] = field(default_factory=list)
    action_opportunities: list[dict[str, Any]] = field(default_factory=list)
    opportunity_sequence: int = 0
    timestamp_sequence: int = 0
    pending_decision: DecisionGroup | None = None
    capabilities: dict[str, Capability] = field(default_factory=dict)
    started: bool = False
    game_over: bool = False
    winner: str | None = None
    draw: bool = False
    eliminated_players: list[str] = field(default_factory=list)
    revision: int = 0
    event_sequence: int = 0
    state_version: int = 3
    mulligan_round: int = 0
    ref_counters: dict[str, int] = field(default_factory=dict)
    spell_mana_counts_version: int | None = 1
    treasure_mana_origin_version: int | None = 1
    mana_origin_version: int | None = MANA_ORIGIN_VERSION
    mana_source_counter_payment_version: int | None = 1
    mana_cost_order_version: int | None = 1
    mana_auto_payment_preference_version: int | None = MANA_AUTO_PAYMENT_PREFERENCE_VERSION
    mana_undo_version: int | None = 2
    ability_source_information_version: int | None = ABILITY_SOURCE_INFORMATION_VERSION
    declare_attack_cast_version: int | None = 1
    upkeep_completed: bool | None = False
    cast_face_offers_version: int | None = CURRENT_CAST_FACE_OFFERS_VERSION
    legendary_sorcery_rule_version: int | None = 1
    cast_source_placement_version: int | None = 1
    target_announcement_timing_version: int | None = None
    ward_mana_offer_version: int | None = 1
    cast_event_type_snapshot_version: int | None = CURRENT_CAST_EVENT_TYPE_SNAPSHOT_VERSION
    card_play_event_fact_version: int | None = CURRENT_CARD_PLAY_EVENT_FACT_VERSION
    phasing_lifecycle_version: int | None = PREPARED_PHASE_IN_VERSION
    printed_mana_cost_version: int | None = CURRENT_PRINTED_MANA_COST_VERSION
    explore_action_version: int | None = 1
    evolve_entrant_lki_version: int | None = EVOLVE_ENTRANT_LKI_VERSION
    discard_effect_origin_version: int | None = discard_provenance.DISCARD_EFFECT_ORIGIN_VERSION
    # Absent on earlier v3 records, whose event sequence omits silent discard batches.
    discard_event_journal_version: int | None = discard_provenance.DISCARD_EVENT_JOURNAL_VERSION
    entry_timestamp_version: int | None = 1
    transform_timestamp_version: int | None = 1
    modal_dfc_transform_version: int | None = 1
    transform_event_characteristics_version: int | None = 1
    face_status_timestamp_version: int | None = 1
    keyword_counter_timestamp_version: int | None = 2
    registered_identity_version: int | None = 1
    split_permanent_face_values_version: int | None = SHARED_TYPE_DOORS_VERSION
    face_down_characteristics_version: int | None = 1
    face_down_departure_reveal_version: int | None = FACE_DOWN_DEPARTURE_REVEAL_VERSION
    library_selection_knowledge_version: int | None = 1
    land_mana_tap_event_version: int | None = LAND_MANA_TAP_VERSION
    saga_intrinsic_ability_version: int | None = SAGA_INTRINSIC_ABILITY_VERSION
    rad_trigger_version: int | None = RAD_TRIGGER_VERSION
    life_payment_log_version: int | None = LIFE_PAYMENT_LOG_VERSION
    characteristic_query_boundary_version: int | None = BATTLEFIELD_FRONT_FACE_VERSION
    ninjutsu_reveal_version: int | None = 1
    permanent_entry_identity_version: int | None = PERMANENT_ENTRY_IDENTITY_VERSION
    stack_resolution_authority_version: int | None = COPIED_SPELL_ENTRY_AUTHORITY_VERSION
    token_copy_value_version: int | None = 1
    predefined_token_name_version: int | None = 1
    qualified_attack_facts_version: int | None = QUALIFIED_ATTACK_FULL_STATS_VERSION
    permanent_event_state_version: int | None = ZONE_EVENT_NUMERICS_VERSION
    battle_cry_resolution_version: int | None = 1
    ninjutsu_band_retention_version: int | None = 1
    attacking_entry_publication_version: int | None = 2
    enlist_offer_version: int | None = 1
    ward_discard_order_version: int | None = 1
    block_characteristics_version: int | None = 1
    unblocked_attacker_event_version: int | None = CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION
    legend_rule_choice_version: int | None = 1
    effect_destruction_replacement_version: int | None = 1
    land_entry_affordability_version: int | None = 1
    battlefield_entry_player_version: int | None = 2
    priority_concession_stabilization_version: int | None = 1
    priority_concession_resume_from: str | None = None
    elimination_event_publication_version: int | None = 1
    post_resolution_priority_version: int | None = 1
    post_resolution_priority_seat: str | None = None
    unearth_leave_replacement_version: int | None = 1
    counter_quantity_provenance_version: int | None = 1
    departed_turn_boundary_version: int | None = None
    # Absence retains historical Game Record v3 behavior.
    mandatory_linked_loop: MandatoryLinkedLoopWatch | None = None
    influence_snapshot: InfluenceSnapshot | None = None
    planar_table: PlanarTable | None = field(default=None, repr=False)
    departed_life: dict[str, int] = field(default_factory=dict)

    @staticmethod
    def _life_history(values, players):
        if type(values) is not dict or any(
            type(key) is not str or key not in players or players[key].in_game or type(total) is not int
            for key, total in values.items()
        ):
            raise ValueError("Invalid departed life history")
        return dict(values)

    def __post_init__(self) -> None:
        if isinstance(self.config, GameConfig):
            self.config.validate_seating(self.turn_order, self.players)

    @staticmethod
    def _effect_destruction_replacement_version(value: Any) -> int | None:
        if value is not None and (type(value) is not int or value != 1):
            raise ValueError("Unsupported effect destruction replacement version")
        return value

    @staticmethod
    def _departed_turn_boundary_version(value: Any) -> int | None:
        if value is not None and (type(value) is not int or value != 1):
            raise ValueError("Unsupported departed-turn boundary version")
        return value

    def active_seats(self) -> list[str]:
        return [seat for seat in self.turn_order if self.players[seat].in_game]

    def _range_fields(self):
        from .rules.influence_snapshot import checkpoint_range

        return checkpoint_range(self)

    def _turn_schedule_fields(self) -> dict[str, Any]:
        saga_intrinsic_ability_version(self.saga_intrinsic_ability_version)
        rad_version = rad_trigger_version(self.rad_trigger_version)
        departed_turn_version = self._departed_turn_boundary_version(self.departed_turn_boundary_version)
        return {
            "turn_order": list(self.turn_order),
            "current_turn": self.current_turn.to_dict() if self.current_turn else None,
            "last_normal_turn_player": self.last_normal_turn_player,
            **({"saga_intrinsic_ability_version": self.saga_intrinsic_ability_version}
               if self.saga_intrinsic_ability_version is not None else {}),
            **({RAD_VERSION_FIELD: rad_version} if rad_version is not None else {}),
            **({"departed_turn_boundary_version": departed_turn_version} if departed_turn_version is not None else {}),
            **({PRIORITY_CONCESSION_RESUME_FIELD: self.priority_concession_resume_from}
               if self.priority_concession_resume_from is not None else {}),
            **({POST_RESOLUTION_PRIORITY_SEAT_FIELD: self.post_resolution_priority_seat}
               if self.post_resolution_priority_seat is not None else {}),
            "extra_turns": [turn.to_dict() for turn in self.extra_turns],
            **({EXTRA_COMBAT_PHASES_FIELD: self.extra_combat_phases} if self.extra_combat_phases else {}),
            **({INSERTED_MAIN_COUNT_FIELD: self.inserted_main_phase_count} if self.inserted_main_phase_count else {}),
            **({MAIN_PHASE_COMBATS_FIELD: self.main_phase_extra_combats.to_dict()}
               if self.main_phase_extra_combats is not None else {}),
            **({SCHEDULE_FIELD: self.main_phase_combat_schedule.to_dict()} if self.main_phase_combat_schedule else {}),
            **({ADDITIONAL_BEGINNING_FIELD: self.additional_beginning_phases.to_dict()}
               if self.additional_beginning_phases is not None else {}),
            **({ADDITIONAL_END_STEPS_FIELD: self.additional_end_steps.to_dict()}
               if self.additional_end_steps is not None else {}),
            **(
                {"scheduled_turn_skips": [grant.to_dict() for grant in self.scheduled_turn_skips]}
                if self.scheduled_turn_skips else {}
            ),
            **(
                {"next_player_untap_restrictions": [row.to_dict() for row in self.next_player_untap_restrictions]}
                if self.next_player_untap_restrictions else {}
            ),
        }

    def _record_version_fields(self) -> dict[str, int]:
        versions = {
            SHIELD_COUNTER_DAMAGE_VERSION_FIELD: self.shield_counter_damage_version,
            DAMAGE_PREVENTION_RESULT_VERSION_FIELD: self.damage_prevention_result_version,
            BATTLEFIELD_ENTRY_PLAYER_VERSION_FIELD: self.battlefield_entry_player_version,
            PRIORITY_CONCESSION_STABILIZATION_VERSION_FIELD: self.priority_concession_stabilization_version,
            ELIMINATION_EVENT_VERSION_FIELD: self.elimination_event_publication_version,
            POST_RESOLUTION_PRIORITY_VERSION_FIELD: self.post_resolution_priority_version,
            "qualified_attack_facts_version": qualified_attack_facts_version(self.qualified_attack_facts_version),
            "permanent_event_state_version": permanent_event_state_version(self.permanent_event_state_version),
            "battle_cry_resolution_version": battle_cry_resolution_version(self.battle_cry_resolution_version),
            "ninjutsu_band_retention_version": ninjutsu_band_retention_version(self.ninjutsu_band_retention_version),
            "attacking_entry_publication_version": entry_attack_publication_version(self.attacking_entry_publication_version),
            **enlist_offer_fields(self),
            "ward_discard_order_version": ward_discard_order_version(self.ward_discard_order_version),
            "unearth_leave_replacement_version": unearth_leave_replacement_version(self.unearth_leave_replacement_version),
            "block_characteristics_version": block_characteristics_version(self.block_characteristics_version),
            "unblocked_attacker_event_version": unblocked_attacker_event_version(self.unblocked_attacker_event_version),
            "ward_mana_offer_version": ward_mana_offer_version(self.ward_mana_offer_version),
            LEGENDARY_SORCERY_FIELD: legendary_sorcery_rule_version(self.legendary_sorcery_rule_version),
            "entry_timestamp_version": self.entry_timestamp_version,
            "transform_timestamp_version": self.transform_timestamp_version,
            "modal_dfc_transform_version": self.modal_dfc_transform_version,
            "transform_event_characteristics_version": self.transform_event_characteristics_version,
            "face_status_timestamp_version": self.face_status_timestamp_version,
            "keyword_counter_timestamp_version": keyword_counter_timestamp_version(self.keyword_counter_timestamp_version),
            "registered_identity_version": registered_identity_version(self.registered_identity_version),
            "face_down_characteristics_version": self.face_down_characteristics_version,
            "face_down_departure_reveal_version": self.face_down_departure_reveal_version,
            **reveal_fields(self),
            "permanent_entry_identity_version": permanent_entry_identity_version(self.permanent_entry_identity_version),
            "stack_resolution_authority_version": self.stack_resolution_authority_version,
            "life_payment_log_version": life_payment_log_version(self.life_payment_log_version),
        }
        present = {name: version for name, version in versions.items() if version is not None}
        read_shield_counter_damage_version(present)
        read_damage_prevention_result_version(present)
        read_battlefield_entry_player_version(present)
        read_priority_concession_stabilization_version(present)
        read_elimination_event_version(present)
        read_post_resolution_priority_version(present)
        present.update(continuous_dependency_order_fields(self.continuous_dependency_order_version))
        present.update(evoke_resolution_fields(self))
        present.update(fetch_entry_placement_fields(self.fetch_entry_placement_version))
        present.update(evolve_entrant_lki_fields(self.evolve_entrant_lki_version))
        present.update(discard_provenance.discard_state_fields(self))
        present.update(land_entry_payment_validation_fields(self.land_entry_affordability_version))
        return present

    def reset_upkeep_completion(self) -> None:
        if self.upkeep_completed is not None:
            self.upkeep_completed = False

    def record_additional_beginning_draw(self) -> None:
        extra = self.additional_beginning_phases
        if extra is not None and extra.active:
            self.additional_beginning_phases = extra.record_draw()

    def complete_upkeep(self) -> None:
        if self.upkeep_completed is not None:
            self.upkeep_completed = True

    def seal_journals(self) -> None:
        """Prepare append-only history for a session or private replay engine."""
        if type(self.events) is list:
            self.events = EventJournal(self.events)
        if type(self.action_opportunities) is list:
            self.action_opportunities = OpportunityJournal(self.action_opportunities)

    def transaction_snapshot(self) -> GameState:
        """Detach rollback state while preserving shared references within it."""
        return self._copy_transaction_state({})

    @contextmanager
    def rollback_snapshot(self) -> Iterator[GameState]:
        """Capture a private engine rollback point using finalized journal tails."""
        with ExitStack() as bookmarks:
            memo = {}
            for journal in (self.events, self.action_opportunities):
                if type(journal) in (EventJournal, OpportunityJournal) and journal.shareable:
                    bookmarks.enter_context(journal.rollback_tail())
                    memo[id(journal)] = journal
            yield self._copy_transaction_state(memo)

    def _copy_transaction_state(self, memo: dict[int, Any]) -> GameState:
        return copy_transaction_state(self, memo, GameState, CardInstance, _TRANSACTION_JOURNAL_TYPES)

    def _serialized_journal_and_decision(self, include_ephemeral: bool, copy_journal_context: bool) -> dict[str, Any]:
        return {
            "events": [event.to_dict() for event in self.events] if include_ephemeral else [],
            "annotations": copy.deepcopy(self.annotations) if copy_journal_context else self.annotations,
            "action_opportunities": (
                copy.deepcopy(self.action_opportunities) if copy_journal_context else self.action_opportunities
            ),
            "opportunity_sequence": self.opportunity_sequence,
            "timestamp_sequence": self.timestamp_sequence,
            "pending_decision": self.pending_decision.to_dict() if self.pending_decision else None,
            "capabilities": {token: cap.to_dict() for token, cap in self.capabilities.items()} if include_ephemeral else {},
        }

    def to_dict(
        self, *, include_ephemeral: bool = True, copy_journal_context: bool = True,
    ) -> dict[str, Any]:
        record_versions = self._record_version_fields()
        legend_rule_choice_version(self.legend_rule_choice_version)
        effect_destruction_version = self._effect_destruction_replacement_version(
            self.effect_destruction_replacement_version
        )
        counter_provenance_version = counter_quantity_provenance_version(
            self.counter_quantity_provenance_version
        )
        ability_source_information_version(self.ability_source_information_version)
        declare_attack_cast_version(self.declare_attack_cast_version)
        phasing_version = phasing_lifecycle_version(self.phasing_lifecycle_version)
        explore_action_version(self.explore_action_version)
        from .rules.batched_entry_choices import read_entry_timestamp_version
        read_entry_timestamp_version(record_versions)
        transform_timestamp_version(self.transform_timestamp_version)
        modal_dfc_transform_version(self.modal_dfc_transform_version)
        transform_event_characteristics_version(self.transform_event_characteristics_version)
        face_status_timestamp_version(self.face_status_timestamp_version)
        cast_event_type_snapshot_version(self.cast_event_type_snapshot_version)
        card_play_event_fact_version(self.card_play_event_fact_version)
        face_down_characteristics_version(self.face_down_characteristics_version)
        face_down_departure_reveal_version(self.face_down_departure_reveal_version)
        library_selection_knowledge_version(self.library_selection_knowledge_version)
        characteristic_query_boundary_version(self.characteristic_query_boundary_version)
        stack_resolution_authority_version(self.stack_resolution_authority_version)
        token_copy_value_version(self.token_copy_value_version)
        token_names = predefined_token_name_version(self.predefined_token_name_version)
        if self.tap_state_event_version is not None and (
            type(self.tap_state_event_version) is not int or self.tap_state_event_version != 1
        ):
            raise ValueError("Unsupported tap-state occurrence version")
        return {
            "game_id": self.game_id,
            "config": self.config.to_dict(),
            **({"departed_life": self._life_history(self.departed_life, self.players)}
               if self.departed_life else {}),
            **self._range_fields(),
            "players": {seat: player.to_dict() for seat, player in self.players.items()},
            "cards": _checkpoint_card_rows(self.cards, copy_journal_context),
            **({"tap_state_event_version": self.tap_state_event_version} if self.tap_state_event_version is not None else {}),
            **land_mana_tap_event_fields(self.land_mana_tap_event_version),
            **({"soulbond_pairs": [pair.to_dict() for pair in canonical_pair_book(self.soulbond_pairs)]}
               if self.soulbond_pairs is not None else {}),
            "deck_names": dict(self.deck_names),
            "commander_oracle_ids": {
                seat: list(ids) for seat, ids in self.commander_oracle_ids.items()
            },
            **(
                {
                    "commander_damage_identity_version": (
                        self.commander_damage_identity_version
                    )
                }
                if self.commander_damage_identity_version is not None
                else {}
            ),
            **(
                {"control_history_version": self.control_history_version}
                if self.control_history_version is not None
                else {}
            ),
            **({'spell_mana_counts_version':self.spell_mana_counts_version} if self.spell_mana_counts_version is not None else {}),
            **({TREASURE_MANA_ORIGIN_VERSION_FIELD: treasure_mana_origin_version(self.treasure_mana_origin_version)}
               if self.treasure_mana_origin_version is not None else {}),
            **mana_origin_fields(self.mana_origin_version),
            **mana_source_counter_payment_fields(self.mana_source_counter_payment_version),
            **mana_cost_order_fields(self.mana_cost_order_version),
            **mana_auto_payment_preference_fields(self.mana_auto_payment_preference_version),
            **({"mana_undo_version": self.mana_undo_version} if self.mana_undo_version is not None else {}),
            **({'ability_source_information_version':self.ability_source_information_version} if self.ability_source_information_version is not None else {}),
            **({'declare_attack_cast_version':self.declare_attack_cast_version} if self.declare_attack_cast_version is not None else {}),
            **({"upkeep_completed": self.upkeep_completed}
               if upkeep_completion_version(self.upkeep_completed) is not None else {}),
            **record_versions,
            **({'legend_rule_choice_version': self.legend_rule_choice_version} if self.legend_rule_choice_version is not None else {}),
            **(
                {"effect_destruction_replacement_version": effect_destruction_version}
                if effect_destruction_version is not None else {}
            ),
            **(
                {"counter_quantity_provenance_version": counter_provenance_version}
                if counter_provenance_version is not None else {}
            ),
            **selected_face_state_fields(self.cast_face_offers_version, self.split_permanent_face_values_version),
            **cast_placement_state_fields(self.cast_source_placement_version, self.target_announcement_timing_version),
            **cast_event_type_snapshot_fields(self.cast_event_type_snapshot_version),
            **card_play_event_fact_state_fields(self.card_play_event_fact_version),
            **({"phasing_lifecycle_version": phasing_version} if phasing_version is not None else {}),
            **printed_mana_cost_format_fields(self.printed_mana_cost_version),
            **({'explore_action_version':self.explore_action_version} if self.explore_action_version is not None else {}),
            **({'library_selection_knowledge_version':self.library_selection_knowledge_version} if self.library_selection_knowledge_version is not None else {}),
            **committed_library_search_fields(self.committed_library_search_version),
            **({'characteristic_query_boundary_version':self.characteristic_query_boundary_version} if self.characteristic_query_boundary_version is not None else {}),
            **({'token_copy_value_version':self.token_copy_value_version} if self.token_copy_value_version is not None else {}),
            **({"predefined_token_name_version": token_names} if token_names is not None else {}),
            **self._turn_schedule_fields(),
            **({"mandatory_linked_loop": self.mandatory_linked_loop.to_dict()} if self.mandatory_linked_loop is not None else {}),
            "active_player": self.active_player,
            "priority_player": self.priority_player,
            "priority_passes": list(self.priority_passes),
            "priority_epoch": self.priority_epoch,
            "turn_sequence": self.turn_sequence,
            "phase_index": self.phase_index,
            "phase": self.phase,
            "step": self.step,
            "stack": [item.to_dict() for item in self.stack],
            "delayed_triggers": [trigger.to_dict() for trigger in self.delayed_triggers],
            "damage_prevention_shields": [
                shield.to_dict() for shield in self.damage_prevention_shields
            ],
            "damage_redirections": [
                effect.to_dict() for effect in self.damage_redirections
            ],
            **(
                {
                    "continuous_effects": [
                        effect.to_dict() for effect in self.continuous_effects
                    ]
                }
                if self.continuous_effects is not None
                else {}
            ),
            **(
                {"turn_history": self.turn_history.to_dict()}
                if self.turn_history is not None
                else {}
            ),
            **resolution_name_state_fields(self.spell_resolution_name_ledger),
            "monarch": self.monarch,
            **({"monarch_exiles": copy.deepcopy(self.monarch_exiles)} if self.monarch_exiles else {}),
            **({"initiative": self.initiative} if self.initiative is not None else {}),
            **(
                {"day_night": self.day_night}
                if self.day_night is not None
                else {}
            ),
            "pending_trigger_batches": [
                batch.to_dict() for batch in self.pending_trigger_batches
            ],
            "combat": self.combat.to_dict(),
            **self._serialized_journal_and_decision(include_ephemeral, copy_journal_context),
            "started": self.started,
            "game_over": self.game_over,
            "winner": self.winner,
            "draw": self.draw,
            "eliminated_players": list(self.eliminated_players),
            "revision": self.revision,
            "event_sequence": self.event_sequence,
            "state_version": self.state_version,
            "mulligan_round": self.mulligan_round,
            "ref_counters": dict(self.ref_counters),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "GameState":
        from .mana_provenance import mana_origin_lots

        from .rules.batched_entry_choices import read_entry_timestamp_version
        origin_version = read_mana_origin_version(data)
        players = {seat: PlayerState.from_dict(player) for seat, player in data["players"].items()}
        for player in players.values():
            lots = mana_origin_lots(player)
            if origin_version is None and any(lot.source_ref is not None for lot in lots):
                raise ValueError("Attributed mana requires the mana origin version")
        state = cls(
            battlefield_entry_player_version=read_battlefield_entry_player_version(data),
            priority_concession_stabilization_version=read_priority_concession_stabilization_version(data),
            priority_concession_resume_from=read_priority_concession_resume(data),
            elimination_event_publication_version=read_elimination_event_version(data),
            post_resolution_priority_version=read_post_resolution_priority_version(data),
            post_resolution_priority_seat=read_post_resolution_priority_seat(data),
            land_entry_affordability_version=land_entry_affordability_version(
                data.get(LAND_ENTRY_PAYMENT_VALIDATION_FIELD)
            ),
            departed_life=cls._life_history(data.get("departed_life", {}), players),
            departed_turn_boundary_version=cls._departed_turn_boundary_version(data.get("departed_turn_boundary_version")),
            mandatory_linked_loop=(MandatoryLinkedLoopWatch.from_dict(data["mandatory_linked_loop"])
                                   if "mandatory_linked_loop" in data else None),
            legend_rule_choice_version=legend_rule_choice_version(data.get('legend_rule_choice_version')),
            effect_destruction_replacement_version=cls._effect_destruction_replacement_version(
                data.get("effect_destruction_replacement_version")
            ),
            unearth_leave_replacement_version=unearth_leave_replacement_version(
                data.get("unearth_leave_replacement_version")
            ),
            cast_source_placement_version=cast_source_placement_version(data.get('cast_source_placement_version')),
            target_announcement_timing_version=read_target_announcement_timing_version(data),
            ward_mana_offer_version=ward_mana_offer_version(data.get("ward_mana_offer_version")),
            cast_event_type_snapshot_version=read_cast_event_type_snapshot_version(data),
            card_play_event_fact_version=read_card_play_event_fact_version(data),
            phasing_lifecycle_version=phasing_lifecycle_version(data.get("phasing_lifecycle_version")),
            printed_mana_cost_version=read_printed_mana_cost_version(data),
            explore_action_version=explore_action_version(data.get('explore_action_version')),
            evolve_entrant_lki_version=evolve_entrant_lki_version(data.get(EVOLVE_ENTRANT_LKI_VERSION_FIELD)),
            **discard_provenance.read_discard_state_fields(data),
            entry_timestamp_version=read_entry_timestamp_version(data),
            transform_timestamp_version=transform_timestamp_version(data.get('transform_timestamp_version')),
            modal_dfc_transform_version=modal_dfc_transform_version(data.get("modal_dfc_transform_version")),
            transform_event_characteristics_version=transform_event_characteristics_version(
                data.get("transform_event_characteristics_version"),
            ),
            face_status_timestamp_version=face_status_timestamp_version(data.get('face_status_timestamp_version')),
            keyword_counter_timestamp_version=keyword_counter_timestamp_version(data.get('keyword_counter_timestamp_version')),
            registered_identity_version=registered_identity_version(data.get('registered_identity_version')),
            split_permanent_face_values_version=split_permanent_face_values_version(
                data.get("split_permanent_face_values_version"),
            ),
            face_down_characteristics_version=face_down_characteristics_version(data.get('face_down_characteristics_version')),
            face_down_departure_reveal_version=face_down_departure_reveal_version(
                data.get("face_down_departure_reveal_version"),
            ),
            library_selection_knowledge_version=library_selection_knowledge_version(data.get('library_selection_knowledge_version')),
            committed_library_search_version=read_committed_library_search_version(data),
            land_mana_tap_event_version=read_land_mana_tap_event_version(data),
            saga_intrinsic_ability_version=saga_intrinsic_ability_version(data.get("saga_intrinsic_ability_version")),
            rad_trigger_version=read_rad_trigger_version(data),
            life_payment_log_version=life_payment_log_version(data.get("life_payment_log_version")),
            characteristic_query_boundary_version=characteristic_query_boundary_version(data.get('characteristic_query_boundary_version')),
            ninjutsu_reveal_version=read_reveal_version(data),
            permanent_entry_identity_version=read_permanent_entry_identity(data),
            stack_resolution_authority_version=stack_resolution_authority_version(data.get("stack_resolution_authority_version")),
            token_copy_value_version=token_copy_value_version(data.get('token_copy_value_version')),
            predefined_token_name_version=predefined_token_name_version(data.get("predefined_token_name_version")),
            game_id=str(data["game_id"]),
            config=GameConfig.from_dict(data["config"]),
            players=players,
            cards=_decode_cards_with_counter_times(data, players),
            tap_state_event_version=data.get("tap_state_event_version"),
            soulbond_pairs=(cls._soulbond_pairs_from_dict(data["soulbond_pairs"])
                            if "soulbond_pairs" in data else None),
            deck_names=dict(data["deck_names"]),
            commander_oracle_ids={seat: list(ids) for seat, ids in data["commander_oracle_ids"].items()},
            turn_order=list(data["turn_order"]),
            current_turn=(TurnEntry.from_dict(data["current_turn"]) if data.get("current_turn") else None),
            last_normal_turn_player=data.get("last_normal_turn_player"),
            spell_mana_counts_version=spell_mana_counts_version(data.get('spell_mana_counts_version')),
            treasure_mana_origin_version=treasure_mana_origin_version(data.get(TREASURE_MANA_ORIGIN_VERSION_FIELD)),
            mana_origin_version=origin_version,
            **read_mana_payment_state_versions(data),
            mana_undo_version=data.get("mana_undo_version"),
            ability_source_information_version=ability_source_information_version(data.get('ability_source_information_version')),
            declare_attack_cast_version=declare_attack_cast_version(data.get('declare_attack_cast_version')),
            upkeep_completed=read_upkeep_completion(data),
            cast_face_offers_version=cast_face_offers_version(data.get('cast_face_offers_version')),
            legendary_sorcery_rule_version=read_legendary_sorcery_rule_version(data),
            qualified_attack_facts_version=qualified_attack_facts_version(data.get('qualified_attack_facts_version')),
            permanent_event_state_version=permanent_event_state_version(data.get('permanent_event_state_version')),
            battle_cry_resolution_version=battle_cry_resolution_version(data.get('battle_cry_resolution_version')),
            ninjutsu_band_retention_version=ninjutsu_band_retention_version(data.get('ninjutsu_band_retention_version')),
            attacking_entry_publication_version=entry_attack_publication_version(data.get('attacking_entry_publication_version')),
            enlist_offer_version=read_enlist_offer_version(data),
            ward_discard_order_version=ward_discard_order_version(data.get("ward_discard_order_version")),
            block_characteristics_version=block_characteristics_version(data.get('block_characteristics_version')),
            unblocked_attacker_event_version=unblocked_attacker_event_version(data.get('unblocked_attacker_event_version')),
            counter_quantity_provenance_version=counter_quantity_provenance_version(
                data.get("counter_quantity_provenance_version")
            ),
            commander_damage_identity_version=(
                int(data["commander_damage_identity_version"])
                if data.get("commander_damage_identity_version") is not None
                else None
            ),
            control_history_version=(
                cls._control_history_version_from_dict(data)
            ),
            **read_scheduled_turn_fields(data),
            active_player=data.get("active_player"),
            priority_player=data.get("priority_player"),
            priority_passes=list(data.get("priority_passes", [])),
            priority_epoch=int(data.get("priority_epoch", 0)),
            turn_sequence=int(data.get("turn_sequence", 0)),
            phase_index=int(data.get("phase_index", 0)),
            phase=str(data.get("phase", "setup")),
            step=str(data.get("step", "mulligan")),
            stack=[StackItem.from_dict(item) for item in data.get("stack", [])],
            delayed_triggers=[DelayedTrigger.from_dict(item) for item in data.get("delayed_triggers", [])],
            **_read_damage_replacement_fields(data),
            continuous_dependency_order_version=read_continuous_dependency_order_version(data),
            evoke_resolution_version=read_evoke_resolution_version(data),
            fetch_entry_placement_version=read_fetch_entry_placement_version(data),
            continuous_effects=(
                cls._continuous_effects_from_dict(data["continuous_effects"], data["players"])
                if "continuous_effects" in data
                else None
            ),
            turn_history=(
                TurnHistory.from_dict(data["turn_history"])
                if isinstance(data.get("turn_history"), dict)
                else None
            ),
            spell_resolution_name_ledger=read_resolution_name_ledger(data),
            monarch=data.get("monarch"),
            monarch_exiles=copy.deepcopy(data.get("monarch_exiles", [])),
            initiative=data.get("initiative"),
            day_night=data.get("day_night"),
            pending_trigger_batches=cls._pending_trigger_batches_from_dict(
                data.get("pending_trigger_batches", [])
            ),
            combat=CombatState.from_dict(data.get("combat", {})),
            events=[Event.from_dict(event) for event in data.get("events", [])],
            annotations=list(data.get("annotations", [])),
            action_opportunities=OpportunityJournal(data.get("action_opportunities", [])),
            opportunity_sequence=int(data.get("opportunity_sequence", 0)),
            timestamp_sequence=int(data.get("timestamp_sequence", 0)),
            pending_decision=(DecisionGroup.from_dict(data["pending_decision"]) if data.get("pending_decision") else None),
            capabilities={token: Capability.from_dict(cap) for token, cap in data.get("capabilities", {}).items()},
            started=bool(data.get("started", False)),
            game_over=bool(data.get("game_over", False)),
            winner=data.get("winner"),
            draw=bool(data.get("draw", False)),
            eliminated_players=list(data.get("eliminated_players", [])),
            revision=int(data.get("revision", 0)),
            event_sequence=int(data.get("event_sequence", 0)),
            state_version=int(data.get("state_version", 2)),
            mulligan_round=int(data.get("mulligan_round", 0)),
            ref_counters=dict(data.get("ref_counters", {})),
        )
        for item in state.stack:
            if item.controller not in players:
                raise ValueError("Stack object has an unknown controller")
        if state.config.multiplayer is not None:
            if (type(data["turn_order"]) is not list
                    or any(player.seat != key for key, player in players.items())):
                raise ValueError("Invalid multiplayer checkpoint roster")
        if state.config.multiplayer is not None or {"influence_seats", "influence_turn_marker", "influence_turn_version"}.intersection(data):
            from .rules.influence_snapshot import restore_range
            state.influence_snapshot = restore_range(state, data)
        return state

    @staticmethod
    def _soulbond_pairs_from_dict(value: Any) -> tuple[SoulbondPair, ...]:
        if type(value) is not list:
            raise ValueError("Retained Soulbond pairs must be an array")
        return canonical_pair_book(SoulbondPair.from_dict(row) for row in value)

    @staticmethod
    def _control_history_version_from_dict(data: Mapping[str, Any]) -> int | None:
        value = data.get("control_history_version")
        if value is None:
            return None
        if type(value) is not int:
            raise ValueError("Control-history version must be an integer")
        if value not in {1, CONTROL_HISTORY_VERSION}:
            raise ValueError("Unsupported control-history version")
        return value

    @staticmethod
    def _pending_trigger_batches_from_dict(
        data: Any,
    ) -> list[PendingTriggerBatch]:
        if not isinstance(data, list):
            raise TriggerBatchError(
                "pending_trigger_batches must be an array"
            )
        return [PendingTriggerBatch.from_dict(batch) for batch in data]

    @staticmethod
    def _continuous_effects_from_dict(
        data: Any, players: Mapping[str, Any],
    ) -> list[ContinuousJournalEffect]:
        from .all_player_turn_rule_model import ResolvedTurnLandManaTrigger
        from .game_hand_size_model import ResolvedNoMaximumHandSize
        from .next_turn_attack_restriction_model import ResolvedNextTurnAttackRestriction
        from .counter_bound_attack_model import ResolvedCounterBoundAttackRestriction
        from .turn_match_outcome_model import ResolvedTurnMatchOutcomeProtection

        if not isinstance(data, list):
            raise ValueError("continuous_effects must be an array")
        effects = [continuous_journal_effect_from_dict(effect) for effect in data]
        for effect in effects:
            expiry_player = getattr(effect, "expires_on_next_turn_of", None)
            if expiry_player is not None and expiry_player not in players:
                raise ValueError("Continuous effect names an unknown expiry player")
            if isinstance(effect, ResolvedTurnLandManaTrigger):
                provider = getattr(effect, "controller", None)
                if provider is not None and provider not in players:
                    raise ValueError("Turn mana trigger names an unknown controller")
            if isinstance(effect, ResolvedTurnMatchOutcomeProtection) and effect.controller not in players:
                raise ValueError("Turn outcome protection names an unknown resolving player")
            if isinstance(effect, ResolvedNoMaximumHandSize) and effect.controller not in players:
                raise ValueError("Game-duration hand-size rule names an unknown player")
            if isinstance(effect, (ResolvedNextTurnAttackRestriction, ResolvedCounterBoundAttackRestriction)):
                effect.validate_players(players)
        return effects

    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(stable_json(self.to_dict()), encoding="utf-8")
        temporary.replace(path)

    @classmethod
    def load(cls, path: str | Path) -> "GameState":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


@dataclass(frozen=True, slots=True)
class SeatingPlan:
    registered: tuple[str, ...]
    starter: str
    seed: int
    order: tuple[str, ...] = field(init=False)

    @staticmethod
    def rotate(seats: tuple[str, ...], starter: str) -> tuple[str, ...]:
        if (type(seats) is not tuple or type(starter) is not str
                or any(type(s) is not str or not s.strip() for s in seats)
                or len(set(seats)) != len(seats) or starter not in seats):
            raise ValueError("Invalid seat ring or starter")
        pivot = seats.index(starter)
        return seats[pivot:] + seats[:pivot]

    @classmethod
    def sample(cls, seats: tuple[str, ...], starter: str, seed: int) -> SeatingPlan:
        return cls(seats, starter, seed)

    def __post_init__(self) -> None:
        from random import Random

        self.rotate(self.registered, self.starter)
        if type(self.seed) is not int or len(self.registered) < 3:
            raise ValueError("Random seating requires a recorded integer seed and three seats")
        permutation = list(self.registered)
        Random(f"{self.seed}|seating|1").shuffle(permutation)
        object.__setattr__(self, "order", self.rotate(tuple(permutation), self.starter))


@dataclass(slots=True)
class MarkerTurn:
    holder: str
    active: bool = False
    sequence: int = 0
    removals: int = 0
    extra: bool = False
    waiting_extra: bool = False
    normal_due: bool = False
    priority: str | None = None
    stack: list[StackItem] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class ConfirmedSeating:
    order: tuple[str, ...]

    def __post_init__(self) -> None:
        if type(self.order) is not tuple or not self.order:
            raise ValueError("Expected confirmed seats")
        SeatingPlan.rotate(self.order, self.order[0])


@dataclass(slots=True)
class MarkerPlan:
    """Public Grand Melee planning state. Left is increasing ring index."""

    seating: SeatingPlan | ConfirmedSeating

    @classmethod
    def confirmed(cls, order: tuple[str, ...]) -> MarkerPlan:
        return cls(ConfirmedSeating(order))

    live: tuple[str, ...] = field(init=False)
    markers: dict[int, MarkerTurn] = field(init=False)
    deferred: dict[str, int] = field(init=False)
    range_ring: tuple[str, ...] = field(init=False)

    def __post_init__(self) -> None:
        self.live = self.seating.order
        if len(self.live) < 4:
            raise ValueError("No complete group of four")
        self.markers = {i + 1: MarkerTurn(self.live[4 * i])
                        for i in range(len(self.live) // 4)}
        self.deferred = dict.fromkeys(self.live, 0)
        self._start_ready()

    def validate(self) -> None:
        """Check a restored public scheduler before accepting turn operations."""
        order = self.seating.order
        for ring, parent in ((self.range_ring, order), (self.live, self.range_ring)):
            if type(ring) is not tuple or ring != tuple(s for s in parent if s in ring):
                raise ValueError("Invalid marker roster")
        if (tuple(self.deferred) != self.live or any(
                type(n) is not int or n < 0 for n in self.deferred.values())):
            raise ValueError("Invalid extra turn queue")
        ids = tuple(self.markers)
        if (any(type(i) is not int or not 1 <= i <= len(order) // 4 for i in ids)
                or ids != tuple(sorted(ids))):
            raise ValueError("Invalid marker numbers")
        stack_ids = set()
        for m in self.markers.values():
            if not m.active and (m.priority is not None or m.stack):
                raise ValueError("Waiting marker has no priority or stack")
            for item in m.stack:
                if (not isinstance(item, StackItem) or type(item.stack_id) is not str
                        or not item.stack_id or item.stack_id in stack_ids or item.controller not in self.live):
                    raise ValueError("Invalid marker stack")
                stack_ids.add(item.stack_id)
            if (m.holder not in order or type(m.sequence) is not int or m.sequence < 1
                    or type(m.removals) is not int or m.removals < 0
                    or any(type(v) is not bool for v in
                           (m.active, m.extra, m.normal_due, m.waiting_extra))
                    or (m.waiting_extra and (m.active or not m.extra))
                    or (m.normal_due and not m.extra)
                    or (not m.active and (m.removals or m.holder not in self.live
                                         or not self._near(m, 1)))):
                raise ValueError("Invalid marker turn")
            if m.active and m.priority is not None and not self._eligible(m, m.priority):
                raise ValueError("Active marker priority out of range")
        if len(ids) - sum(m.removals for m in self.markers.values()) != len(self.live) // 4:
            raise ValueError("Marker count disagrees with departures")

        # A player leaving mid-turn retains that marker to turn end.
        # Only a waiting marker can move before sequence two begins.
        for number, turn in self.markers.items():
            if turn.sequence != 1:
                continue
            origin = (number - 1) * 4
            if turn.active:
                if turn.holder != order[origin] or turn.extra:
                    raise ValueError("Invalid first marker assignment")
            elif turn.waiting_extra:
                if turn.holder != order[origin] or turn.normal_due:
                    raise ValueError("Invalid first extra turn")
            else:
                # A waiting recipient who departs passes immediately, so
                # skip exactly the eliminated seats in the original ring.
                successors = order[origin + 1:] + order[:origin]
                expected = next((s for s in successors if s in self.live), None)
                if turn.holder != expected or turn.extra:
                    raise ValueError("Invalid first marker pass")

    def live_holders(self) -> tuple[str, ...]:
        """Departed active players retain a marker but no planar authority."""
        self.validate()
        return tuple(turn.holder for turn in self.markers.values() if turn.holder in self.live)

    def _around(self, seat: str, direction: int) -> list[str]:
        ring = SeatingPlan.rotate(self.seating.order, seat)
        return [s for s in ring[1:] if s in self.live][::direction]

    def _near(self, marker: MarkerTurn, direction: int) -> bool:
        # A departing active player retains their marker until turn end.
        ring = SeatingPlan.rotate(self.seating.order, marker.holder)
        holders = {other.holder for other in self.markers.values() if other is not marker}
        distance = 0
        for seat in ring[1:][::direction]:
            if seat in holders:
                return True
            distance += seat in self.live
            if distance == 3:
                break
        return False

    def _start_ready(self) -> None:
        for turn in self.markers.values():
            if turn.active or self._near(turn, 1):
                continue
            self.range_ring = self.live
            turn.active = True
            turn.sequence += 1
            if turn.waiting_extra:
                turn.waiting_extra = False
                turn.extra = True
                continue
            turn.extra = bool(self.deferred[turn.holder])
            if turn.extra:
                self.deferred[turn.holder] -= 1
                turn.normal_due = True

    def _right(self, seat: str, ids: set[int]) -> int:
        ring = SeatingPlan.rotate(self.seating.order, seat)
        return min(ids, key=lambda i: (ring[::-1].index(self.markers[i].holder), i))

    def _remove(self, number: int) -> None:
        turn = self.markers.pop(number)
        if turn.removals > 1 and self.markers:
            right = self._right(turn.holder, set(self.markers))
            self.markers[right].removals += turn.removals - 1

    def _settle(self) -> None:
        while True:
            flagged = [i for i, m in self.markers.items() if m.removals and not m.active]
            if not flagged:
                break
            self._remove(min(flagged))
        for turn in self.markers.values():
            if not turn.active and turn.holder not in self.live:
                turn.waiting_extra = turn.normal_due = turn.extra = False
                turn.holder = self._around(turn.holder, 1)[0]
        self._start_ready()

    def depart(self, seats: tuple[str, ...]) -> None:
        self.validate()
        if (type(seats) is not tuple or not seats or any(s not in self.live for s in seats)
                or len(set(seats)) != len(seats)):
            raise ValueError("Expected distinct live departures")
        self.live = tuple(s for s in self.live if s not in seats)
        # Each pending designation eventually consumes one marker, including
        # surplus designations passed to the right at removal.
        excess = len(self.markers) - sum(m.removals for m in self.markers.values()) - len(self.live) // 4
        available = set(self.markers)
        for i, m in self.markers.items():
            for _ in range(m.removals):
                if available:
                    available.remove(i if i in available else self._right(m.holder, available))
        remaining = set(seats)
        for _ in range(excess):
            number, seat = min((self._right(s, available), s) for s in remaining)
            remaining.remove(seat)
            self.markers[number].removals += 1
        for seat in seats:
            del self.deferred[seat]
        for turn in self.markers.values():
            turn.stack[:] = [item for item in turn.stack if item.controller in self.live]
        self._settle()
        for turn in self.markers.values():
            if turn.priority is not None and not self._eligible(turn, turn.priority):
                turn.priority = next((seat for seat in self._around(turn.priority, 1)
                                      if self._eligible(turn, seat)), None)

    def grant_extra(self, seat: str) -> None:
        self.validate()
        if seat not in self.live:
            raise ValueError("Extra turn requires a live seat")
        self.deferred[seat] += 1

    def _active(self, number: int) -> MarkerTurn:
        if type(number) is not int or number not in self.markers or not self.markers[number].active:
            raise ValueError("Expected an active marker")
        return self.markers[number]

    def finish(self, number: int) -> None:
        self.validate()
        turn = self._active(number)
        if turn.stack:
            raise ValueError("Resolve marker stack first")
        turn.active = False
        turn.priority = None
        if turn.removals:
            self._remove(number)
        elif not self.live:
            self.markers.pop(number)
        elif turn.normal_due and turn.holder in self.live:
            turn.normal_due = False
        elif self.deferred.get(turn.holder) and not self._near(turn, -1):
            self.deferred[turn.holder] -= 1
            # _start_ready owns every start, including an immediate extra.
            turn.extra = turn.waiting_extra = True
        else:
            turn.extra = turn.normal_due = False
            turn.holder = self._around(turn.holder, 1)[0]
        self._settle()

    def _eligible(self, turn: MarkerTurn, seat: str) -> bool:
        from .rules.influence_snapshot import InfluenceSnapshot

        snapshot = InfluenceSnapshot(self.range_ring, (1,) * len(self.range_ring), grand_melee=True)
        origins = [turn.holder, *(item.controller for item in turn.stack)]
        return seat in self.live and any(
            origin in self.live and snapshot.reaches(seat, origin) for origin in origins
        )

    def give_priority(self, number: int, seat: str) -> None:
        self.validate()
        turn = self._active(number)
        if not self._eligible(turn, seat):
            raise ValueError("Stack out of range")
        turn.priority = seat

    def push(self, item: StackItem, *, choice: int | None = None,
             cause: str | None = None, targets: tuple[str, ...] = ()) -> None:
        self.validate()
        locations = {entry.stack_id: i for i, m in self.markers.items() for entry in m.stack}
        if (not isinstance(item, StackItem) or item.controller not in self.live
                or type(item.stack_id) is not str or not item.stack_id or item.stack_id in locations):
            raise ValueError("Invalid stack entry")
        if (type(targets) is not tuple
                or any(type(ref) is not str or not ref for ref in targets)
                or (cause is not None and (type(cause) is not str or not cause))):
            raise ValueError("Invalid stack reference")
        refs = targets if cause is None else (*targets, cause)
        if any(ref not in locations for ref in refs):
            raise ValueError("Missing stack reference")
        forced = {locations[ref] for ref in refs}
        eligible = {i for i, m in self.markers.items() if m.active and m.priority == item.controller
                    and self._eligible(m, item.controller)}
        if cause is None:
            eligible = eligible & forced if forced else eligible
        else:
            eligible = forced
        if len(forced) > 1 or (choice is None and len(eligible) != 1):
            raise ValueError("Choose one compatible marker stack")
        number = next(iter(eligible)) if choice is None else choice
        if number not in eligible:
            raise ValueError("Illegal stack selection")
        self._active(number).stack.append(copy.deepcopy(item))

    def resolve_top(self, number: int) -> StackItem:
        self.validate()
        turn = self._active(number)
        if not turn.stack:
            raise ValueError("Empty marker stack")
        item = turn.stack.pop()
        if turn.priority is not None and not self._eligible(turn, turn.priority):
            turn.priority = None
        return item


_MODEL_ATOM_TYPES = (str, int, float, bool, bytes, type(None))
_MODEL_KEEP_ALIVE = copy._keep_alive
_MODEL_DEEPCOPY = copy.deepcopy


def _deepcopy_model_value(value: Any, memo: dict[int, Any]) -> Any:
    kind = type(value)
    if kind in _MODEL_ATOM_TYPES:
        return value
    obj_id = id(value)
    existing = memo.get(obj_id)
    if existing is not None:
        return existing
    if kind is dict:
        out: dict[Any, Any] = {}
        memo[obj_id] = out
        _MODEL_KEEP_ALIVE(value, memo)
        for k, v in value.items():
            out[k if type(k) in _MODEL_ATOM_TYPES else _deepcopy_model_value(k, memo)] = (
                v if type(v) in _MODEL_ATOM_TYPES else _deepcopy_model_value(v, memo)
            )
        return out
    if kind is list:
        out_list: list[Any] = []
        memo[obj_id] = out_list
        _MODEL_KEEP_ALIVE(value, memo)
        append = out_list.append
        for item in value:
            append(item if type(item) in _MODEL_ATOM_TYPES else _deepcopy_model_value(item, memo))
        return out_list
    if kind is tuple:
        if not value:
            return value
        copied = tuple(
            item if type(item) in _MODEL_ATOM_TYPES else _deepcopy_model_value(item, memo)
            for item in value
        )
        memo[obj_id] = copied
        _MODEL_KEEP_ALIVE(value, memo)
        return copied
    if kind is YieldPolicy:
        return _deepcopy_dataclass_slots(value, memo, _YIELD_POLICY_SLOT_NAMES)
    return _MODEL_DEEPCOPY(value, memo)


def _deepcopy_dataclass_slots(obj: Any, memo: dict[int, Any], slot_names: tuple[str, ...]) -> Any:
    cls = type(obj)
    copied = object.__new__(cls)
    memo[id(obj)] = copied
    _MODEL_KEEP_ALIVE(obj, memo)
    for name in slot_names:
        setattr(copied, name, _deepcopy_model_value(getattr(obj, name), memo))
    if cls.__bases__ != (object,) or hasattr(obj, "__dict__"):
        for item in fields(cls):
            if item.name not in slot_names:
                setattr(copied, item.name, _MODEL_DEEPCOPY(getattr(obj, item.name), memo))
        if hasattr(obj, "__dict__"):
            copied.__dict__.update(_MODEL_DEEPCOPY(obj.__dict__, memo))
    return copied


_PLAYER_SLOT_NAMES = tuple(item.name for item in fields(PlayerState))
_COMBAT_STATE_SLOT_NAMES = tuple(item.name for item in fields(CombatState))
_DECISION_GROUP_SLOT_NAMES = tuple(item.name for item in fields(DecisionGroup))
_CAPABILITY_SLOT_NAMES = tuple(item.name for item in fields(Capability))
_GAME_CONFIG_SLOT_NAMES = tuple(item.name for item in fields(GameConfig))
_YIELD_POLICY_SLOT_NAMES = tuple(item.name for item in fields(YieldPolicy))
