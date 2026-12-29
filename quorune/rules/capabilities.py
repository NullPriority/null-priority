from __future__ import annotations
from ..value_codec import record_to_dict as _value_record_to_dict
from .library_result_capability_shapes import LIBRARY_RESULT_MECHANICS

from .tap_additional_cost import PAYMENT_COMPOSITION_CAPABILITY,PAYMENT_COMPOSITION_MECHANIC
from .casting_additional_cost_groups import fixed_additional_cost_node_capabilities
from ..landwalk import QUALIFIED_LANDWALK_KEYWORDS
from .counter_placement_capability_shapes import counter_placement_covered_mechanics
from .control_capability_shapes import control_covered_mechanics, fixed_control_node_capabilities
from .fixed_rule_action_coverage import FIXED_RULE_ACTION_CAPABILITIES
from .destruction_regeneration_capability_shapes import regeneration_covered_mechanics as _regeneration_covered_mechanics
from .whole_hand_discard_shapes import unchosen_hand_discard_node_capabilities, DISCARD_FAMILY_CAPABILITIES, DISCARD_FAMILY_SHAPE_GATED_MECHANICS
from .endure_model import ENDURE_CAPABILITY, ENDURE_MECHANIC
from .blight_model import BLIGHT_CAPABILITY, BLIGHT_MECHANIC
from .opponent_blight import OPPONENT_BLIGHT_CAPABILITY, OPPONENT_BLIGHT_MECHANIC
from ..qualified_hexproof import QUALIFIED_HEXPROOF_KEYWORDS,QUALIFIED_HEXPROOF_CAPABILITY
from ..face_up_effect_model import FACE_UP_EFFECT_CAPABILITY,FACE_UP_EFFECT_MECHANIC
from .source_references import CYCLED_SOURCE_DAMAGE_COVERAGE
from .spell_self_exile import TERMINAL_SPELL_MOVE_CAPABILITIES
from .affected_player_choice_coverage import (
    affected_player_choice_covered_mechanics as _affected_player_choice_covered_mechanics,
)

from dataclasses import dataclass
import hashlib
import json
import marshal
from pathlib import Path, PurePosixPath
import re
from types import MappingProxyType
from typing import Any, Iterable, Mapping, Sequence

from ..native_rules import native as _quorune_rules_native

from ..fixed_token_production import AFTERLIFE_CAPABILITY_ID, AFTERLIFE_MECHANIC_ID, INVESTIGATE_CAPABILITY_ID, INVESTIGATE_MECHANIC_ID
from ..class_levels import CLASS_LIFECYCLE_CAPABILITY_ID, CLASS_MECHANIC_ID
from .capability_graph import (
    AGGREGATE_FIELDS as _AGGREGATE_FIELDS, APPLICABILITY_FIELDS as _APPLICABILITY_FIELDS,
    CAPABILITY_FIELDS as _CAPABILITY_FIELDS, REGISTRY_FIELDS as _REGISTRY_FIELDS,
    DETACH_CAPABILITY_ROWS as _DETACH_CAPABILITY_ROWS, NATIVE_CAPABILITY_GRAPHS as _NATIVE_CAPABILITY_GRAPHS,
    _NormalizedRegistryBacking, capability_copy_policy as _capability_copy_policy,
    make_capability_graph as _make_capability_graph, normalized_registry_backing, resolve_native_capability_members,
    require_exact_capability_fields, validate_capability_graph, validate_trusted_capability,
)
from .component_resolution import _component_source_snapshot, implementation_component_resolves
from .effect_shape_walkers import (
    contains_aftermath_kind as _contains_aftermath_kind,
    contains_nested_key as _contains_nested_key,
    nested_effect_operations as _nested_effect_operations,
)
from .attachment_action_capability_shapes import (
    attachment_action_covered_mechanics,
    fixed_attachment_action_node_capabilities,
)
from .creature_power_damage_capability_shapes import fixed_creature_power_damage_covered_mechanics, fixed_creature_power_damage_node_capabilities
from .prepared_creature_power_damage_shapes import PREPARED_POWER_DAMAGE_CAPABILITY, PREPARED_POWER_DAMAGE_MECHANIC
from ..preparation_model import PREPARATION_RESULT_CAPABILITY, PREPARATION_RESULT_MECHANIC
from .crew_capability_shapes import ordinary_crew_node_capabilities, ordinary_saddle_node_capabilities
from .station_capability_shapes import ordinary_station_node_capabilities
from .public_zone_move_capability_shapes import (
    TRIGGERED_SOURCE_EXILE_MECHANIC,
    fixed_owner_zone_move_covered_mechanics, fixed_owner_zone_move_node_capabilities,
    fixed_public_zone_move_set_node_capabilities,
    public_graveyard_card_exile_node_capabilities,
)
from .reanimation_capability_shapes import fixed_target_reanimation_covered_mechanics, fixed_target_reanimation_node_capabilities
from .reanimation_followup import REANIMATION_FOLLOWUP_CAPABILITY, REANIMATION_FOLLOWUP_MECHANIC
from ..resolution_characteristic_model import FIXED_TARGET_COLOR_CAPABILITY, FIXED_TARGET_COLOR_MECHANIC
from ..block_capacity_rule_model import REQUIRED_BLOCK_CAPACITY, REQUIRED_BLOCK_CAPACITY_MECHANIC
from ..fixed_top_exile import FIXED_TOP_EXILE_MECHANIC_CAPABILITIES
from .departing_x_reflexive import (
    COUNTER_CAPABILITY as PAID_COUNTER_CAPABILITY, COUNTER_MECHANIC as PAID_COUNTER_MECHANIC,
    CAPABILITY as DEPARTURE_X_CAPABILITY, MECHANIC as DEPARTURE_X_MECHANIC,
    RED_DEATH_CAPABILITY, RED_DEATH_MECHANIC,
)
from .departing_x_reflexive import CAPABILITY as DEPARTURE_X_CAPABILITY, MECHANIC as DEPARTURE_X_MECHANIC
from .name_stickers import CAPABILITY as NAME_STICKER_CAPABILITY, MECHANIC as NAME_STICKER_MECHANIC
from ..resolving_cast_budget_model import CAPABILITY as BUDGETED_CAST_CAPABILITY, MECHANIC as BUDGETED_CAST_MECHANIC
from .controller_private_top_exile_model import (
    CONTROLLER_PRIVATE_TOP_EXILE_CAPABILITY, CONTROLLER_PRIVATE_TOP_EXILE_MECHANIC,
)
from ..cast_lifecycles import FIXED_CAST_LIFECYCLE_MECHANICS as _FIXED_CAST_LIFECYCLE_MECHANICS
from ..landwalk_vocabulary import BASIC_LANDWALK_TYPES
_BASIC_LANDWALK_MECHANICS = tuple(keyword for keyword, _ in BASIC_LANDWALK_TYPES)
from .counter_removal_capabilities import (
    all_counter_removal_node_capabilities,
    fixed_counter_removal_node_capabilities,
)
from .entry_permanent_results import (
    ENTRY_PERMANENT_RESULT_CAPABILITY,
    ENTRY_PERMANENT_RESULT_MECHANIC,
)
from .target_characteristic_sets import RESOLUTION_STAT_MECHANIC_CAPABILITIES
from .node_capability_shapes import (
    FIXED_SOURCE_CHARACTERISTIC_CAPABILITY,
    FIXED_SOURCE_CHARACTERISTIC_MECHANIC,
    fixed_counter_placement_batch_node_capabilities,
    fixed_counter_placement_node_capabilities,
    fixed_counter_placement_set_node_capabilities,
    fixed_counter_placement_target_set_node_capabilities,
    fixed_target_effect_sequence_node_capabilities,
    fixed_source_effect_sequence_node_capabilities,
    fixed_source_characteristics_node_capabilities,
    fixed_target_characteristics_node_capabilities,
    temporary_declaration_restriction_node_capabilities,
    fixed_player_counter_placement_node_capabilities,
    fixed_damage_node_capabilities,
    mass_destruction_node_capabilities,
    fixed_draw_node_capabilities,
    fixed_scry_node_capabilities,
    single_explore_node_capabilities,
    single_proliferate_node_capabilities,
    self_regeneration_node_capabilities,
    fixed_self_counter_keyword_action_node_capabilities,
    fixed_bolster_node_capabilities,
    fixed_amass_node_capabilities,
    targeted_counter_node_capabilities,
    stack_counter_covered_mechanics,
    targeted_destruction_node_capabilities,
    targeted_exile_node_capabilities,
    targeted_return_to_hand_node_capabilities,
    targeted_tap_state_node_capabilities,
)
from .token_creation_capability_shapes import (
    fixed_token_creation_covered_mechanics,
    fixed_token_creation_node_capabilities,
)
from .event_player_result_shapes import fixed_mill_node_capabilities,fixed_event_player_result_node_capabilities,fixed_event_player_result_covered_mechanics
from .monarch_capability_shapes import (
    MONARCH_DESIGNATION_CAPABILITY,
    fixed_monarch_node_capabilities,
)
from .transform_capability_shapes import (
    TRIGGERED_SOURCE_TRANSFORM_MECHANIC,
    source_transform_node_capabilities,
)
from .library_search_capability_shapes import (
    PARTNER_WITH_SEARCH_MECHANIC_ID,
    fixed_library_search_covered_mechanics, fixed_library_search_node_capabilities,
    fixed_type_to_hand_search_node_capabilities, partner_with_search_node_capabilities,
)
from .fixed_effect_clause_shapes import (
    FIXED_EFFECT_CLAUSE_SEQUENCE_CAPABILITY,
    FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC,
    fixed_effect_clause_sequence_node_capabilities,
    fixed_optional_mana_payment_node_capabilities,
    fixed_optional_effect_node_capabilities,
)
from ..compiler.optional_effect_templates import (
    FIXED_OPTIONAL_EFFECT_CAPABILITY,
    FIXED_OPTIONAL_EFFECT_MECHANIC,
)
from ..compiler.optional_payment_templates import (
    FIXED_OPTIONAL_MANA_PAYMENT_CAPABILITY,
    FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC,
)
from ..compiler import fixed_entry_return_requirements as _entry
from ..compiler import public_query_effect_amounts as _query
from ..compiler.fixed_library_selection_templates import (
    FIXED_LIBRARY_SELECTION_MECHANIC,
)
from .closed_effect_program_shapes import CLOSED_EFFECT_PROGRAM_MECHANIC, closed_effect_program_node_capabilities
from .modal_node_capabilities import fixed_modal_capability_dependencies as _fixed_modal_capability_dependencies
from .special_node_shapes import SAGA_CHAPTER_GRANT_MECHANIC_DEPENDENCIES
from ..compiler.modal_templates import (
    FIXED_CHOOSE_ONE_MODAL_CAPABILITY,
    FIXED_CHOOSE_ONE_MODAL_MECHANIC,
    FIXED_NONREPEATING_MODAL_CAPABILITY,
    FIXED_NONREPEATING_MODAL_MECHANIC,
)
from ..compiler.delayed_draw_templates import (
    FIXED_NEXT_TURN_DRAW_CAPABILITY,
    FIXED_NEXT_TURN_DRAW_MECHANIC,
)
from ..delayed_object_model import DELAYED_OBJECT_CAPABILITY,DELAYED_OBJECT_MECHANIC
from ..compiler.monarch_templates import MONARCH_MECHANIC
from ..ring_model import RING_MECHANIC, RING_TEMPTATION_CAPABILITY
from ..champion_model import CHAMPION_MECHANIC, CHAMPION_CAPABILITY
from ..compiler.event_player_choice_templates import (
    EVENT_PLAYER_CHOICE_CAPABILITY, EVENT_PLAYER_CHOICE_MECHANIC, SPELL_CASTER_LAND_RETURN_MECHANIC,
)
from ..self_zone_move_followups import FIXED_SELF_RETURN_MECHANIC, SELF_ZONE_MOVE_MECHANIC_CAPABILITIES, SELF_ZONE_MOVE_SHAPE_GATED_MECHANICS
from ..compiler.impulse_access_templates import (
    IMPULSE_ACCESS_CAPABILITY_ID,
    IMPULSE_ACCESS_MECHANIC_ID,
)

from ..util import stable_json
from .. import util
from . import component_resolution
from .capability_mechanic_gates import (
    additional_cost_covered_mechanics,
    _shape_gated_covered_mechanics,
    _fixed_modal_covered_mechanics,
    _return_to_hand_covered_mechanics,
    CLOSED_CARD_MECHANIC_DEPENDENCIES, _CREW_MECHANIC,
    _STATION_MECHANIC,
    _ECHO_MECHANIC,
    _EXILE_MECHANIC,
    _FIXED_TARGET_SEQUENCE_MECHANIC,
    _FIXED_SOURCE_SEQUENCE_MECHANIC,
    _FIXED_CONTROLLER_SEQUENCE_MECHANIC,
    _FIXED_COUNTER_CONTROLLER_SEQUENCE_MECHANIC,
    _SHAPE_GATED_MECHANICS,
)


CAPABILITY_REGISTRY_SCHEMA_VERSION = 1
from .capability_registry_storage import (
    CAPABILITY_REGISTRY_SHARD_FORMAT,
    DEFAULT_CAPABILITY_REGISTRY_SHARD_COUNT,
    _CAPABILITY_REGISTRY_MANIFEST_META_FIELDS,
    _CAPABILITY_REGISTRY_MANIFEST_FIELDS,
    _CAPABILITY_REGISTRY_SHARD_ENTRY_FIELDS,
    CapabilityRegistryError,
    _resolve_registry_shard_path,
    _parse_capability_registry_manifest,
    _read_capability_registry_bundle,
    _decode_capability_registry_bundle,
    read_capability_registry_document,
    write_capability_registry_document,
)
from .mechanic_capability_dependencies import MECHANIC_CAPABILITY_DEPENDENCIES
from .capability_coverage import capability_covered_mechanics
CAPABILITY_STATUSES = {
    "unclassified",
    "specified",
    "implemented",
    "tested",
    "interaction_tested",
    "trusted",
    "blocked",
    "not_applicable",
    "non_rules_governed",
}
DEPENDENCY_FAIL_CLOSED_STATUSES = {
    "not_run",
    "passed",
    "failed",
    "not_applicable",
}
IMPLEMENTATION_MUTATION_STATUSES = {
    "not_run",
    "killed",
    "survived",
    "not_applicable",
}
EVIDENCE_FIELDS = {
    "positive": "positive_tests",
    "negative": "negative_tests",
    "interaction": "interaction_tests",
    "multiplayer": "multiplayer_tests",
    "privacy": "privacy_tests",
    "replay": "replay_tests",
}
MINIMUM_TRUSTED_REGISTRY_EVIDENCE = frozenset(
    {"positive", "negative", "replay"}
)
_CAPABILITY_ID = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)+$")
_EFFECTIVE_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DEFAULT_CAPABILITY_REGISTRY = (
    Path(__file__).resolve().with_name("capability-registry.json")
)


def _validate_trusted_capability(
    capability_id: str, row: Mapping[str, Any], *,
    dependency_status: str, implementation_mutation_status: str,
) -> None:
    validate_trusted_capability(
        capability_id, row, dependency_status=dependency_status,
        implementation_mutation_status=implementation_mutation_status,
        resolve_component=implementation_component_resolves, error_type=CapabilityRegistryError,
        minimum_evidence=MINIMUM_TRUSTED_REGISTRY_EVIDENCE, evidence_fields=EVIDENCE_FIELDS,
    )


def _require_exact_fields(value: Mapping[str, Any], expected: set[str], *, field: str) -> None:
    require_exact_capability_fields(value, expected, field=field, error_type=CapabilityRegistryError)


def _strings(
    value: Any,
    *,
    field: str,
    required: bool = False,
) -> tuple[str, ...]:
    if type(value) is list:
        length = len(value)
        if not length:
            if required:
                raise CapabilityRegistryError(f"{field} must not be empty")
            return ()
        if length == 1:
            item = value[0]
            if type(item) is str and item.strip():
                return (item,)
        else:
            valid = True
            for item in value:
                if type(item) is not str or not item.strip():
                    valid = False
                    break
            if valid:
                if len(set(value)) != length:
                    raise CapabilityRegistryError(f"{field} must contain unique values")
                return tuple(value)
    try:
        valid = isinstance(value, list) and all(map(str.strip, value))
    except TypeError:
        valid = False
    if not valid:
        raise CapabilityRegistryError(
            f"{field} must be a list of nonempty strings"
        )
    result = tuple(map(str, value))
    if required and not result:
        raise CapabilityRegistryError(f"{field} must not be empty")
    if len(result) != len(set(result)):
        raise CapabilityRegistryError(f"{field} must contain unique values")
    return result


def _hash(value: Any) -> str:
    return hashlib.sha256(stable_json(value).encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class CapabilityClosure:
    requested: tuple[str, ...]
    reachable: tuple[str, ...]
    profile: str
    trusted: bool
    blockers: tuple[str, ...]
    registry_fingerprint: str
    evidence_fingerprint: str
    fingerprint: str

    def to_dict(self) -> dict[str, Any]:
        return _value_record_to_dict(
            self, __class__,
            convert={'requested': 'list', 'reachable': 'list', 'blockers': 'list'},
        )


_STOCK_NATIVE_CAPABILITY_GRAPH = getattr(_quorune_rules_native, "CapabilityGraph", None)
_STOCK_CAPABILITY_ENCODER = json._default_encoder
_STOCK_CAPABILITY_ENCODER_MODULE = json.encoder
_STOCK_CAPABILITY_COPY_POLICY = _capability_copy_policy()


def _owns_capability_rows(registry) -> bool:
    return (type(registry) is CapabilityRegistry
            and vars(CapabilityRegistry).get("_capabilities") is _STOCK_CAPABILITY_ROWS_PROPERTY)


class CapabilityRegistry:
    """Validated immutable view of fine-grained rules capabilities.

    The registry deliberately contains metadata, not mutable game state. A
    closure is a deterministic statement about exactly which bounded promises
    a program requests for one rules profile. Broad mechanic aggregates remain
    available for migration reporting, but they do not gate a smaller closure.
    """

    @_component_source_snapshot()
    def __init__(
        self, value: Mapping[str, Any], *, _owns_document: bool = False
    ):
        raw = dict(value)
        if not _owns_document:
            raw = json.loads(json.dumps(raw))
        # Both paths own their decoded document, including nested applicability.
        _require_exact_fields(raw, _REGISTRY_FIELDS, field="registry")
        schema_version = raw.get("schema_version")
        if type(schema_version) is not int or schema_version != CAPABILITY_REGISTRY_SCHEMA_VERSION:
            raise CapabilityRegistryError(
                "Unsupported capability registry schema_version"
            )
        if (
            type(raw.get("registry_version")) is not int
            or raw["registry_version"] < 1
        ):
            raise CapabilityRegistryError(
                "registry_version must be positive"
            )
        if _EFFECTIVE_DATE.fullmatch(str(raw["effective_date"])) is None:
            raise CapabilityRegistryError(
                "effective_date must use YYYY-MM-DD"
            )
        source_hash = str(raw["source_sha256"])
        if re.fullmatch(r"[0-9a-f]{64}", source_hash) is None:
            raise CapabilityRegistryError(
                "source_sha256 must be a lowercase SHA-256"
            )
        self._profiles = _strings(
            raw.get("profiles"), field="profiles", required=True
        )
        capability_rows = raw.get("capabilities")
        if not isinstance(capability_rows, list):
            raise CapabilityRegistryError("capabilities must be a list")
        capabilities: dict[str, dict[str, Any]] = {}
        if _owns_capability_rows(self):
            self._capability_rows = capabilities
            validate = self._validate_capability
            if (getattr(validate, "__func__", None) is not _STOCK_CAPABILITY_ROW_VALIDATOR
                    or validate.__code__ is not _STOCK_CAPABILITY_ROW_VALIDATOR_CODE):
                self._capability_rows_exposed = True
        else:
            self._capabilities = capabilities
        target_rows = self._registry_rows()
        verified_rows = None
        verified_manifest = None
        manifest_checked: bool | None = None
        active_sources = component_resolution._COMPONENT_SOURCES.get()
        if (len(capability_rows) >= 64
                and _owns_capability_rows(self)
                and not vars(self).get("_capability_rows_exposed")
                and (active_sources is None
                     or not (active_sources.modules or active_sources.exports
                             or active_sources.files or active_sources.containing_directories))
                and _registry_preparation_policy() == _STOCK_REGISTRY_PREPARATION_POLICY):
            from . import evidence as _evidence

            if (_evidence._SOURCE_MANIFEST_TYPE is not None
                    and getattr(_quorune_rules_native, "CapabilitySourceManifest", None) is _evidence._SOURCE_MANIFEST_TYPE
                    and _evidence._SOURCE_MANIFEST_TYPE.matches is _evidence._SOURCE_MANIFEST_MATCHES):
                entry = _evidence._DEFAULT_REGISTRY_BACKING_CACHE._entry
                if (entry is not None
                        and entry.verified_rows is not None
                        and entry.backing.profiles == self._profiles
                        and entry.root == component_resolution.component_source_root()):
                    verified_rows = entry.verified_rows
                    verified_manifest = entry.manifest
        dumps_marshal = marshal.dumps
        for index, candidate in enumerate(capability_rows):
            if not isinstance(candidate, Mapping):
                raise CapabilityRegistryError(
                    f"capabilities[{index}] must be an object"
                )
            if verified_rows is not None and type(candidate) is dict:
                candidate_id = candidate.get("id")
                expected_stamp = verified_rows.get(candidate_id) if type(candidate_id) is str else None
                if expected_stamp is not None:
                    if manifest_checked is None:
                        manifest_checked = bool(verified_manifest.matches())
                        if not manifest_checked:
                            verified_rows = None
                    if manifest_checked:
                        try:
                            matches_verified = dumps_marshal(candidate, 4) == expected_stamp
                        except (TypeError, ValueError):
                            matches_verified = False
                        if matches_verified:
                            if candidate_id in target_rows:
                                raise CapabilityRegistryError(
                                    f"Duplicate capability id: {candidate_id}"
                                )
                            target_rows[candidate_id] = dict(candidate)
                            continue
            row = self._validate_capability(dict(candidate), index=index)
            capability_id = str(row["id"])
            if capability_id in target_rows:
                raise CapabilityRegistryError(
                    f"Duplicate capability id: {capability_id}"
                )
            target_rows[capability_id] = row

        self._aggregates: dict[str, tuple[str, ...]] = {}
        aggregate_rows = raw.get("aggregates")
        if not isinstance(aggregate_rows, list):
            raise CapabilityRegistryError("aggregates must be a list")
        for index, candidate in enumerate(aggregate_rows):
            if not isinstance(candidate, Mapping):
                raise CapabilityRegistryError(
                    f"aggregates[{index}] must be an object"
                )
            _require_exact_fields(
                candidate,
                _AGGREGATE_FIELDS,
                field=f"aggregates[{index}]",
            )
            mechanic_id = str(candidate.get("mechanic_id") or "").strip()
            if not mechanic_id:
                raise CapabilityRegistryError(
                    f"aggregates[{index}].mechanic_id is required"
                )
            if mechanic_id in self._aggregates:
                raise CapabilityRegistryError(
                    f"Duplicate aggregate mechanic: {mechanic_id}"
                )
            self._aggregates[mechanic_id] = _strings(
                candidate.get("capabilities"),
                field=f"aggregates[{index}].capabilities",
                required=True,
            )

        validate_capability_graph(self._registry_rows(), self._aggregates, CapabilityRegistryError)
        self._fingerprint = _hash(raw)
        self._evidence_fingerprint: str | None = None

    def _validate_capability(
        self,
        row: dict[str, Any],
        *,
        index: int,
    ) -> dict[str, Any]:
        prefix = f"capabilities[{index}]"
        _require_exact_fields(row, _CAPABILITY_FIELDS, field=prefix)
        capability_id = str(row.get("id") or "")
        if _CAPABILITY_ID.fullmatch(capability_id) is None:
            raise CapabilityRegistryError(
                f"{prefix}.id is not a stable capability id"
            )
        if type(row.get("version")) is not int or row["version"] < 1:
            raise CapabilityRegistryError(
                f"{prefix}.version must be positive"
            )
        status = str(row.get("status") or "")
        if status not in CAPABILITY_STATUSES:
            raise CapabilityRegistryError(
                f"{prefix}.status is unknown: {status!r}"
            )
        dependency_status = str(
            row.get("dependency_fail_closed_status") or ""
        )
        if dependency_status not in DEPENDENCY_FAIL_CLOSED_STATUSES:
            raise CapabilityRegistryError(
                f"{prefix}.dependency_fail_closed_status is unknown: "
                f"{dependency_status!r}"
            )
        implementation_mutation_status = str(
            row.get("implementation_mutation_status") or ""
        )
        if (
            implementation_mutation_status
            not in IMPLEMENTATION_MUTATION_STATUSES
        ):
            raise CapabilityRegistryError(
                f"{prefix}.implementation_mutation_status is unknown: "
                f"{implementation_mutation_status!r}"
            )
        for field in (
            "dependency_fail_closed_rationale",
            "implementation_mutation_rationale",
        ):
            if not isinstance(row.get(field), str):
                raise CapabilityRegistryError(
                    f"{prefix}.{field} must be a string"
                )
        if dependency_status == "not_applicable":
            if not row["dependency_fail_closed_rationale"].strip():
                raise CapabilityRegistryError(
                    f"{prefix}.dependency_fail_closed_rationale is required "
                    "when dependency fail-closed testing is not applicable"
                )
            if row.get("dependencies"):
                raise CapabilityRegistryError(
                    f"{prefix}.dependency_fail_closed_status cannot be "
                    "not_applicable when dependencies exist"
                )
        if implementation_mutation_status == "not_applicable" and not row[
            "implementation_mutation_rationale"
        ].strip():
            raise CapabilityRegistryError(
                f"{prefix}.implementation_mutation_rationale is required "
                "when implementation mutation testing is not applicable"
            )
        for field, required in (
            ("official_rules", True),
            ("supported_profiles", True),
            ("dependencies", False),
            ("implementation_components", False),
            ("positive_tests", False),
            ("negative_tests", False),
            ("interaction_tests", False),
            ("multiplayer_tests", False),
            ("privacy_tests", False),
            ("replay_tests", False),
            ("required_evidence", False),
            ("blockers", False),
        ):
            row[field] = list(
                _strings(
                    row.get(field),
                    field=f"{prefix}.{field}",
                    required=required,
                )
            )
        unsupported_profiles = sorted(
            set(row["supported_profiles"]) - set(self._profiles)
        )
        if unsupported_profiles:
            raise CapabilityRegistryError(
                f"{prefix} uses unknown profile(s): "
                + ", ".join(unsupported_profiles)
            )
        unknown_evidence = sorted(
            set(row["required_evidence"]) - EVIDENCE_FIELDS.keys()
        )
        if unknown_evidence:
            raise CapabilityRegistryError(
                f"{prefix} uses unknown evidence class(es): "
                + ", ".join(unknown_evidence)
            )
        applicability = row.get("applicability")
        if not isinstance(applicability, Mapping):
            raise CapabilityRegistryError(
                f"{prefix}.applicability must be an object"
            )
        _require_exact_fields(
            applicability,
            _APPLICABILITY_FIELDS,
            field=f"{prefix}.applicability",
        )
        for field in ("summary", "inputs", "outputs", "exclusions"):
            if field == "summary":
                if not str(applicability.get(field) or "").strip():
                    raise CapabilityRegistryError(
                        f"{prefix}.applicability.summary is required"
                    )
            else:
                _strings(
                    applicability.get(field),
                    field=f"{prefix}.applicability.{field}",
                )
        if status == "trusted":
            _validate_trusted_capability(
                capability_id,
                row,
                dependency_status=dependency_status,
                implementation_mutation_status=(
                    implementation_mutation_status
                ),
            )
        return row

    @classmethod
    def from_path(cls, path: str | Path) -> "CapabilityRegistry":
        value = read_capability_registry_document(path)
        if cls is CapabilityRegistry:
            return cls(value, _owns_document=True)
        return cls(value)

    @classmethod
    def _from_registry_bundle(
        cls,
        manifest_bytes: bytes,
        shard_entries: tuple[tuple[str, bytes], ...],
    ) -> "CapabilityRegistry":
        value = _decode_capability_registry_bundle(manifest_bytes, shard_entries)
        if cls is CapabilityRegistry:
            return cls(value, _owns_document=True)
        return cls(value)

    @classmethod
    def _from_registry_text(cls, text: str) -> "CapabilityRegistry":
        value = json.loads(text)
        if cls is CapabilityRegistry:
            # JSON decoding produced fresh data owned by this registry.
            return cls(value, _owns_document=True)
        return cls(value)

    def _normalized_backing(self) -> _NormalizedRegistryBacking:
        return normalized_registry_backing(
            self._profiles, self._fingerprint, self._registry_rows(), self._aggregates,
            graph_type=_STOCK_NATIVE_CAPABILITY_GRAPH, build_graph=_make_capability_graph,
        )

    @classmethod
    def _from_normalized_backing(cls, backing: _NormalizedRegistryBacking) -> "CapabilityRegistry":
        registry = object.__new__(cls)
        registry._profiles, registry._fingerprint = backing.profiles, backing.fingerprint
        registry._verified_backing = backing
        registry._evidence_fingerprint = None
        return registry

    def _detach_normalized_backing(self) -> None:
        state = vars(self)
        backing = state.get("_verified_backing")
        if backing is not None and ("_capability_rows" not in state or "_aggregates" not in state):
            capabilities, aggregates = _DETACH_CAPABILITY_ROWS(backing.rows)
            state.setdefault("_capability_rows", capabilities)
            state.setdefault("_aggregates", aggregates)

    def _expose_capability_rows(self) -> None:
        self._detach_normalized_backing()
        state = vars(self)
        state.pop("_verified_backing", None)
        if state.get("_capability_rows_exposed"):
            return
        state["_capability_rows_exposed"] = True
        if type(self) is CapabilityRegistry:
            _NATIVE_CAPABILITY_GRAPHS.pop(self, None)

    @property
    def _capabilities(self) -> dict[str, dict[str, Any]]:
        self._expose_capability_rows()
        return self._capability_rows

    @_capabilities.setter
    def _capabilities(self, rows):
        self._expose_capability_rows()
        vars(self).pop("_capabilities", None)
        self._capability_rows = rows

    @_capabilities.deleter
    def _capabilities(self):
        self._expose_capability_rows()
        if "_capabilities" in vars(self):
            del vars(self)["_capabilities"]
            return
        del self._capability_rows

    def __getattr__(self, name):
        if name in ("_capability_rows", "_aggregates"):
            self._detach_normalized_backing()
            state = vars(self)
            if name == "_capability_rows" and "_capabilities" in state:
                state[name] = state.pop("_capabilities")  # Older pickle state.
                state["_capability_rows_exposed"] = True
            if name in state:
                return state[name]
        raise AttributeError(f"{type(self).__name__!r} object has no attribute {name!r}", name=name, obj=self)

    def __delattr__(self, name):
        if name == "_aggregates":
            self._detach_normalized_backing()
            vars(self).pop("_verified_backing", None)
        object.__delattr__(self, name)

    def __getstate__(self):
        # A shallow copy can retain these same mutable rows.
        self._expose_capability_rows()
        return object.__getstate__(self)

    def _registry_rows(self):
        return self._capability_rows if _owns_capability_rows(self) else self._capabilities

    def _stock_defensive_capability_copies(self) -> bool:
        return (_owns_capability_rows(self) and json._default_encoder is _STOCK_CAPABILITY_ENCODER
                and json.encoder is _STOCK_CAPABILITY_ENCODER_MODULE
                and _capability_copy_policy() == _STOCK_CAPABILITY_COPY_POLICY)

    def _unexposed_backing(self) -> _NormalizedRegistryBacking | None:
        return vars(self).get("_verified_backing")

    @property
    def fingerprint(self) -> str:
        return self._fingerprint

    @property
    def profiles(self) -> tuple[str, ...]:
        return self._profiles

    @property
    def evidence_fingerprint(self) -> str | None:
        return self._evidence_fingerprint

    def mark_evidence_verified(self, fingerprint: str) -> None:
        if re.fullmatch(r"[0-9a-f]{64}", str(fingerprint)) is None:
            raise CapabilityRegistryError(
                "Capability evidence fingerprint must be a lowercase SHA-256"
            )
        self._evidence_fingerprint = str(fingerprint)

    def capability(self, capability_id: str) -> dict[str, Any] | None:
        rows = self._capability_rows if self._stock_defensive_capability_copies() else self._capabilities
        row = rows.get(capability_id)
        return json.loads(json.dumps(row)) if row is not None else None

    def capabilities(self) -> list[dict[str, Any]]:
        if self._stock_defensive_capability_copies():
            rows = self._capability_rows
            read = rows.__getitem__
        else:
            rows = self._capabilities
            read = lambda capability_id: self._capabilities[capability_id]
        return [json.loads(json.dumps(read(capability_id))) for capability_id in sorted(rows)]

    def aggregate_dependencies(self, mechanic_id: str) -> tuple[str, ...]:
        return self._aggregates.get(mechanic_id, ())

    def closure(
        self,
        requested: Iterable[str],
        *,
        profile: str,
    ) -> CapabilityClosure:
        if profile not in self._profiles:
            raise CapabilityRegistryError(
                f"Unknown capability profile: {profile}"
            )
        requested_ids = tuple(sorted(set(str(value) for value in requested)))
        verified_evidence = self._evidence_fingerprint
        evidence_fingerprint = verified_evidence or _hash(
            {"capability_evidence": "unverified"}
        )
        members = None
        state = vars(self)
        if (_owns_capability_rows(self) and type(profile) is str
                and not state.get("_capability_rows_exposed") and "_capabilities" not in state):
            members = resolve_native_capability_members(
                self, requested_ids, profile, native_runtime=_quorune_rules_native,
                stock_graph_type=_STOCK_NATIVE_CAPABILITY_GRAPH, build_graph=_make_capability_graph,
            )
        reachable_ids, blocker_ids = members if members is not None else self._reference_members(requested_ids, profile)
        if verified_evidence is None:
            blocker_ids = tuple(sorted((*blocker_ids, "evidence_index:unverified")))
        backing = self._unexposed_backing()
        if backing is None:
            rows = (self._registry_rows()[capability_id] for capability_id in reachable_ids)
            fields = ((row["version"], row["status"]) for row in rows)
        else:
            fields = (backing.closure_fields[capability_id] for capability_id in reachable_ids)
        closure_payload = {
            "requested": requested_ids,
            "reachable": [
                {"id": capability_id, "version": version, "status": status}
                for capability_id, (version, status) in zip(reachable_ids, fields, strict=True)
            ],
            "missing": sorted(
                blocker.removeprefix("missing:")
                for blocker in blocker_ids
                if blocker.startswith("missing:")
            ),
            "profile": profile,
            "registry_fingerprint": self._fingerprint,
            "evidence_fingerprint": evidence_fingerprint,
        }
        return CapabilityClosure(
            requested=requested_ids,
            reachable=reachable_ids,
            profile=profile,
            trusted=not blocker_ids,
            blockers=blocker_ids,
            registry_fingerprint=self._fingerprint,
            evidence_fingerprint=evidence_fingerprint,
            fingerprint=_hash(closure_payload),
        )

    def _reference_members(
        self, requested_ids: tuple[str, ...], profile: str
    ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        reachable: set[str] = set()
        blockers: set[str] = set()

        pending = [iter(requested_ids)]
        while pending:
            try:
                dependency = next(pending[-1])
            except StopIteration:
                pending.pop()
                continue
            capability_id = str(dependency)
            if capability_id in reachable:
                continue
            row = self._registry_rows().get(capability_id)
            if row is None:
                blockers.add(f"missing:{capability_id}")
                continue
            reachable.add(capability_id)
            if profile not in row["supported_profiles"]:
                blockers.add(f"profile:{capability_id}:{profile}")
            if row["status"] != "trusted":
                blockers.add(f"status:{capability_id}:{row['status']}")
            blockers.update(
                f"blocker:{capability_id}:{blocker}"
                for blocker in row["blockers"]
            )
            pending.append(iter(row["dependencies"]))
        return tuple(sorted(reachable)), tuple(sorted(blockers))

    def aggregate_closure(
        self,
        mechanic_id: str,
        *,
        profile: str,
    ) -> CapabilityClosure:
        if mechanic_id not in self._aggregates:
            raise CapabilityRegistryError(
                f"Unknown mechanic aggregate: {mechanic_id}"
            )
        return self.closure(
            self._aggregates[mechanic_id], profile=profile
        )


_STOCK_CAPABILITY_ROWS_PROPERTY = CapabilityRegistry._capabilities
_STOCK_CAPABILITY_ROW_VALIDATOR = CapabilityRegistry._validate_capability
_STOCK_CAPABILITY_ROW_VALIDATOR_CODE = _STOCK_CAPABILITY_ROW_VALIDATOR.__code__


def load_default_capability_registry() -> CapabilityRegistry:
    from .evidence import _load_verified_default_capability_registry

    return _load_verified_default_capability_registry(DEFAULT_CAPABILITY_REGISTRY)


def _json_decoder_policy():
    decoder = json._default_decoder
    decode = getattr(decoder, "decode", None)
    raw_decode = getattr(decoder, "raw_decode", None)
    functions = (json.loads, json.dumps, json.JSONDecoder,
                 getattr(decode, "__func__", decode), getattr(raw_decode, "__func__", raw_decode))
    return (tuple((function, getattr(function, "__code__", None)) for function in functions),
            decoder, getattr(decoder, "scan_once", None))


def _registry_preparation_policy():
    functions = (
        getattr(CapabilityRegistry.from_path, "__func__", CapabilityRegistry.from_path),
        getattr(CapabilityRegistry._from_registry_bundle, "__func__", CapabilityRegistry._from_registry_bundle),
        getattr(CapabilityRegistry._from_registry_text, "__func__", CapabilityRegistry._from_registry_text),
        read_capability_registry_document, _read_capability_registry_bundle,
        _decode_capability_registry_bundle, _parse_capability_registry_manifest,
        _resolve_registry_shard_path,
        CapabilityRegistry.__init__, getattr(CapabilityRegistry.__init__, "__wrapped__", None),
        CapabilityRegistry._validate_capability, CapabilityRegistry._normalized_backing,
        getattr(CapabilityRegistry._from_normalized_backing, "__func__", CapabilityRegistry._from_normalized_backing),
        CapabilityRegistry._detach_normalized_backing, CapabilityRegistry._unexposed_backing,
        CapabilityRegistry._expose_capability_rows, CapabilityRegistry._registry_rows, _capability_copy_policy,
        _owns_capability_rows,
        CapabilityRegistry.__getattr__, _make_capability_graph, _NormalizedRegistryBacking, normalized_registry_backing,
        getattr(_quorune_rules_native, "CapabilityGraph", None), MappingProxyType, _DETACH_CAPABILITY_ROWS,
        _component_source_snapshot, _validate_trusted_capability, _require_exact_fields, _strings, _hash,
        require_exact_capability_fields, validate_capability_graph, validate_trusted_capability,
        implementation_component_resolves, stable_json, util._python_stable_json,
        getattr(util.native_rules.native, "canonical_json", None),
        re.fullmatch, hashlib.sha256, marshal.dumps, marshal.loads,
    )
    return (
        tuple((function, getattr(function, "__code__", None)) for function in functions),
        CapabilityRegistry, vars(CapabilityRegistry).get("_capabilities"),
        CapabilityRegistryError, Mapping, _CAPABILITY_ID, _EFFECTIVE_DATE,
        CAPABILITY_REGISTRY_SCHEMA_VERSION, frozenset(CAPABILITY_STATUSES),
        frozenset(DEPENDENCY_FAIL_CLOSED_STATUSES), frozenset(IMPLEMENTATION_MUTATION_STATUSES),
        frozenset(EVIDENCE_FIELDS.items()), frozenset(MINIMUM_TRUSTED_REGISTRY_EVIDENCE),
        frozenset(_REGISTRY_FIELDS), frozenset(_AGGREGATE_FIELDS),
        frozenset(_CAPABILITY_FIELDS), frozenset(_APPLICABILITY_FIELDS),
        _json_decoder_policy(),
        component_resolution.component_resolution_policy(),
    )


_STOCK_REGISTRY_PREPARATION_POLICY = _registry_preparation_policy()


def _compound_damage_or_destroy_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_values: tuple[str, ...],
    cost_schema: Mapping[str, Any] | None,
) -> tuple[str, ...] | None:
    if cost_schema is not None or target_schema is None:
        return None
    if (
        len(effects) == 2
        and effects[0].get("op") == "destroy"
        and effects[1].get("op") == "damage_fixed_set"
    ):
        first = capability_dependencies_for_node(
            effects=(effects[0],), target_schema=target_schema, mechanic_ids=mechanic_values,
        )
        second = capability_dependencies_for_node(
            effects=(effects[1],), target_schema=None, mechanic_ids=mechanic_values,
        )
        if first and second:
            pair = {*first, *second}
            if FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC in mechanic_values:
                pair.add(FIXED_EFFECT_CLAUSE_SEQUENCE_CAPABILITY)
            return tuple(sorted(pair))
        return None
    if (
        len(effects) == 2
        and effects[0].get("op") == "damage"
        and effects[1].get("op") == "damage"
        and effects[0].get("source") == "$source"
        and effects[1].get("source") == "$source"
        and effects[0].get("target") == "$target.0"
        and effects[1].get("target") == "$target.current_controller.0"
        and type(effects[1].get("amount")) is int
        and effects[1]["amount"] > 0
        and set(effects[1]) == {"op", "source", "target", "amount"}
    ):
        first = capability_dependencies_for_node(
            effects=(effects[0],), target_schema=target_schema, mechanic_ids=mechanic_values,
        )
        return tuple(sorted({*first, "damage.result.player_life"})) if first else None
    if (
        len(effects) == 1
        and effects[0].get("op") == "damage"
        and effects[0].get("source") == "$source"
        and effects[0].get("unpreventable") is True
    ):
        inner = {key: value for key, value in effects[0].items() if key != "unpreventable"}
        closed = capability_dependencies_for_node(
            effects=(inner,), target_schema=target_schema, mechanic_ids=mechanic_values,
        )
        return closed or None
    return None


def capability_dependencies_for_node(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
    cost_schema: Mapping[str, Any] | None = None,
) -> tuple[str, ...]:
    """Return reviewed fine-grained dependencies for recognized node shapes.

    This bridge is intentionally narrow. Unknown operations return no mapping
    and continue through the legacy broad-contract gate until their capability
    declarations are reviewed.
    """

    mechanic_values = tuple(str(value).casefold() for value in mechanic_ids)
    mechanics = set(mechanic_values)
    from .special_node_shapes import special_or_modal_node_capabilities
    special = special_or_modal_node_capabilities(
        effects=effects, target_schema=target_schema, mechanics=mechanics,
        mechanic_values=mechanic_values, cost_schema=cost_schema,
        modal_mechanics=(FIXED_CHOOSE_ONE_MODAL_MECHANIC, FIXED_NONREPEATING_MODAL_MECHANIC),
        modal_resolver=_fixed_modal_capability_dependencies,
    )
    if special is not None:
        return special

    from .paired_token_creators import paired_token_node_capabilities, uses_paired_token_creators
    if any(uses_paired_token_creators(effect) for effect in effects):
        return paired_token_node_capabilities(effects, target_schema, cost_schema)

    compound = _compound_damage_or_destroy_capabilities(
        effects=effects, target_schema=target_schema,
        mechanic_values=mechanic_values, cost_schema=cost_schema,
    )
    if compound is not None:
        return compound

    all_operations = _nested_effect_operations(effects)
    if (shape_context := _query.public_query_amount_shape_context(effects, mechanics,target_schema=target_schema)) is None: return ()
    shape_effects, shape_mechanics = shape_context
    dependencies: set[str] = _query.declared_amount_dependencies(mechanics, effects=effects)
    from .additional_end_step import ADDITIONAL_END_STEP_MECHANIC, end_step_blink_capabilities

    if ADDITIONAL_END_STEP_MECHANIC in mechanics:
        end_step = end_step_blink_capabilities(effects, target_schema)
        if not end_step:
            return ()
        dependencies.update(end_step)
    from ..scalar_effect_amount_model import SCALAR_AMOUNT_MECHANIC, scalar_amount_specs
    if SCALAR_AMOUNT_MECHANIC in mechanics:
        for spec in scalar_amount_specs(effects):
            dependencies.update(spec.referenced_quantity_capabilities)
    from .random_discard_additional_cost import random_spell_cost_dependencies
    dependencies.update(random_spell_cost_dependencies(cost_schema))
    from ..waterbend import WATERBEND_COMPOSITION_CAPABILITY,WATERBEND_COMPOSITION_MECHANIC
    if WATERBEND_COMPOSITION_MECHANIC in mechanics:dependencies.add(WATERBEND_COMPOSITION_CAPABILITY)
    if PAYMENT_COMPOSITION_MECHANIC in mechanics:dependencies.add(PAYMENT_COMPOSITION_CAPABILITY)
    dependencies.update(fixed_additional_cost_node_capabilities(cost_schema=cost_schema))
    from .linked_death_exile_life import DEATH_EXILE_RETURN_MECHANIC, death_exile_return_node_capabilities

    if DEATH_EXILE_RETURN_MECHANIC in mechanics:
        linked = death_exile_return_node_capabilities(effects, target_schema, cost_schema)
        if not linked:
            return ()
        dependencies.update(linked)
    from ..waterbend import waterbend_node_capabilities
    dependencies.update(waterbend_node_capabilities(cost_schema=cost_schema))
    dependencies.update(
        ordinary_crew_node_capabilities(
            effects=effects,
            target_schema=target_schema,
            mechanic_ids=mechanics,
            cost_schema=cost_schema,
        )
    )
    dependencies.update(
        ordinary_station_node_capabilities(
            effects=effects,
            target_schema=target_schema,
            mechanic_ids=mechanics,
            cost_schema=cost_schema,
        )
    )
    dependencies.update(ordinary_saddle_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema,
    ))
    for mechanic in mechanics:
        if mechanic not in _SHAPE_GATED_MECHANICS:
            dependencies.update(
                MECHANIC_CAPABILITY_DEPENDENCIES.get(mechanic, ())
            )
    if (
        "cr-603-handling-triggered-abilities" in mechanics
        and bool(effects)
    ):
        dependencies.add("trigger.placement.apnap")
    if (
        "cr-611-continuous-effects" in mechanics
        and all_operations.intersection(
            {
                "add_subtype_until_end_of_turn",
                "add_type_until_end_of_turn",
                "add_types_until_end_of_turn",
                "grant_keyword_until_end_of_turn",
                "modify_stats_until_end_of_turn",
                "pump_controlled_creatures",
            }
        )
    ):
        dependencies.add(
            "continuous.resolution.fixed_characteristics_until_end_of_turn"
        )
    from .effect_node_capabilities import effect_node_capabilities

    schema = dict(target_schema or {})
    dependencies.update(effect_node_capabilities(effects=shape_effects, target_schema=target_schema, mechanics=shape_mechanics))
    if (
        "create_damage_prevention_shield" in all_operations
        and "cr-615-prevention-effects" in mechanics
    ):
        dependencies.add("damage.prevention.persistent_amount")
        if target_schema is not None:
            dependencies.add("target.revalidate_resolution")
            from .damage_capability_shapes import damageable_target_schema

            if schema == damageable_target_schema():
                dependencies.add(
                    "target.public.player_or_damageable_permanent"
                )
        if "cr-122-counters" in mechanics:
            dependencies.add("counter.placement.quantity_replacement")
        if _contains_aftermath_kind(effects, "deal_damage"):
            dependencies.add("damage.prevention.aftermath.damage")
    prevention_triggered = _contains_nested_key(effects, "triggered_ability") or (
        "cr-615-prevention-effects" in mechanics
        and "cr-603-handling-triggered-abilities" in mechanics
        and bool(all_operations.intersection({"counter", "damage", "draw"}))
    )
    if prevention_triggered:
        dependencies.add("damage.prevention.triggered_results")
        if _contains_aftermath_kind(effects, "draw_cards") or "draw" in all_operations:
            dependencies.add("zone.draw.library_to_hand")
        if _contains_aftermath_kind(effects, "deal_damage") or "damage" in all_operations:
            dependencies.update(
                {"damage.amount.positive", "damage.result.player_life"}
            )
        if _contains_aftermath_kind(effects, "place_counters") or "counter" in all_operations:
            dependencies.add("counter.placement.quantity_replacement")
    return tuple(sorted(dependencies))

# Top-level assignments preserve static AST exports for capability resolution.
from .capability_coverage import capability_covered_mechanics as _cap_export_capability_covered_mechanics
capability_covered_mechanics = _cap_export_capability_covered_mechanics

