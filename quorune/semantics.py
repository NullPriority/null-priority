from __future__ import annotations

from copy import deepcopy, _keep_alive as _deepcopy_keep_alive
from operator import attrgetter
import json
import hashlib
import marshal
from weakref import WeakKeyDictionary
from dataclasses import dataclass, field, fields
from pathlib import Path
from types import MemberDescriptorType, MethodType
from typing import Any, Iterable, Mapping, TYPE_CHECKING

from .characteristic_read_frames import (
    _ORACLE_SCOPE_READERS, _STOCK_NATIVE_ORACLE_SELECTOR, read_oracle_program_candidates,
)
from .native_rules import native as _native
from .creature_power_damage_model import CREATURE_POWER_DAMAGE_OPERATION
from .rules.event_subscriptions import FixedEventSubscriptionSet
from .semantic_runtime import (
    is_structural_activated_ability_catalog_program,
    validate_runtime_handler_descriptors,
)
from .util import stable_json

if TYPE_CHECKING:
    from .card_programs.model import CardProgram

TRUST_LEVELS = {
    "trusted",
    "provisional",
    "unresolved",
    "intentionally_ignored",
}
SEMANTIC_SCHEMA_VERSION = 3
BUILTIN_PACK_DIRECTORY = Path(__file__).resolve().parent / "semantic_packs"
VALID_EFFECT_OPERATIONS = {
    'require_blocking_this_combat',
    'extort',
    "amass",
    "apply_source_characteristics_until_end_of_turn",
    "add_counter_selected",
    "place_counters",
    "place_counter_batch",
    "place_counters_on_set",
    "place_counters_on_targets",
    "place_player_counters",
    "remove_counters",
    "remove_chosen_counter",
    "remove_all_counters",
    "add_type",
    "add_subtype",
    "add_type_until_end_of_turn",
    "add_types_until_end_of_turn",
    "add_subtype_until_end_of_turn",
    "prepare_graveyard_creature_aura",
    "reanimate_attached_creature_aura",
    "attach",
    "unattach",
    "create_attached_token",
    "bounce",
    "return_permanent_targets_to_owner_hand",
    "return_graveyard_card_to_owner_hand",
    "return_graveyard_targets_to_owner_hand",
    "change_control",
    "change_control_until_end_of_turn",
    "gain_control",
    "gain_control_set",
    "linked_exile_return",
    "return_linked_exiled_objects",
    "choose_card_name",
    "look_random_hand_card",
    "grant_announced_unblockable_power2_eot",
    "damage_target_creature_and_controller_draw_x",
    "schedule_turn_opponent_graveyard_life_loss",
    "goad_target_draw_and_add_red",
    "roll_d4_treasures_and_pass_control_right",
    "target_creature_become_prepared",
    "create_multi_zone_artifact_token_copies",
    "exile_graveyard_card_for_ghost_vacuum",
    "return_ghost_vacuum_creatures_as_spirits",
    "sacrifice_other_creatures_then_return_prior_graveyard",
    "grant_graveyard_adventure_permission",
    "choose_creature_type",
    "choose_objects",
    "choose_option",
    "choose_cards_apnap",
    "choose_damage_source",
    "choose_attacking_token_destinations",
    "choose_fixed_attacking_token_destinations",
    "choose_myriad_token_destinations",
    "choose_mana",
    "copy_all_tokens",
    "copy_stack_item",
    "copy_until_end_of_turn",
    "attack_copy_attacking_modified_creatures",
    "attack_look_top_power_permanent",
    "choose_modified_token_copy",
    "counter",
    "counter_all_subtype",
    "counter_or_destroy_blue",
    "counter_stack",
    "counter_stack_target",
    "counter_unless_pay",
    "ward_counter_unless_pay",
    "cumulative_upkeep",
    "cumulative_upkeep_life",
    "death_return_with_counter",
    "create_token",
    "create_token_batch",
    "create_token_copy_with_haste_and_delayed_sac_unless_pay",
    "create_token_if_no_controlled_subtype",
    "create_treasure",
    "create_modified_token_copy",
    "create_token_copy_if_controlled_count",
    "create_token_if_distinct_controlled_names",
    "create_damage_prevention_shield",
    "create_damage_redirection",
    "damage",
    CREATURE_POWER_DAMAGE_OPERATION,
    "damage_each_opponent",
    "damage_fixed_set",
    "delayed_mana",
    "delayed_pact_payment",
    "delayed_trigger",
    "destroy",
    "destroy_targets",
    "destroy_all",
    "destroy_selected",
    "discard",
    "drain_opponent",
    "drain_each_opponent",
    "draw",
    "draw_each_player",
    "draw_with_actions",
    "draw_if_opponent_cast_colors_this_turn",
    "draw_optional_land",
    "offer_draw",
    "end_turn",
    "encore_tokens",
    "etb_mana_spent_graveyard_return",
    "explore",
    "fabricate",
    "fixed_self_counter_keyword_action",
    "fixed_bolster",
    "fixed_impulse_access",
    "gain_class_level",
    "energy",
    "exile",
    "exile_permanent",
    "exile_permanent_targets",
    "exile_all",
    "exile_graveyard",
    "exile_opponent_graveyards",
    "exile_top_library_card",
    "exile_public_graveyard_card",
    "exile_public_graveyard_targets",
    "extra_turn",
    "grant_ability_marker",
    "grant_ability_fragment",
    "grant_zone_object_keyword",
    "fomori_vault",
    "life",
    "lose_life",
    "lose_life_each_opponent",
    "lose_life_equal_mana_value",
    "look_top",
    "look_reorder_top",
    "move",
    "move_if_in_zone",
    "move_public_zone_set",
    "modify_stats_until_end_of_turn",
    "mana",
    "mill",
    "ninjutsu_entry",
    "grant_next_spell_payment",
    "grant_cast_cascade",
    "next_spell_improvise",
    "next_spell_uncounterable",
    "note",
    "reorder_top",
    "reveal_top_permanent",
    "search",
    "scry",
    "surveil",
    "sylvan_library_settle",
    "springheart_landfall",
    "station",
    "bestow_prepare",
    "become_monarch",
    "increase_speed",
    "shuffle_into_library",
    "shuffle_graveyard_bottom_random",
    "sacrifice",
    "sacrifice_if_present",
    "tap",
    "tap_targets",
    "modify_all_matching_permanents_until_end_of_turn",
    "untap",
    "untap_targets",
    "set_public_tap_state",
    "untap_all_creatures",
    "unearth",
    "self_zone_move",
    "exchange_artifact_zones",
    "veil_of_summer",
    "pay_or_lose",
    "player_draw_mana_tax",
    "populate_with_haste",
    "put_land_from_hand",
    "protection_from_everything_until_next_turn",
    "proliferate",
    "regenerate",
    "pump_controlled_creatures",
    "reanimate",
    "retarget_stack_item",
    "remora_tax",
    "grant_keyword_until_end_of_turn",
    "grant_uncounterable_hexproof_from_colors_until_end",
    "goad",
    "grant_cast_permission",
    "grant_declaration_restriction_until_end_of_turn",
    "grant_play_without_mana_cost",
    "put_artifact_from_hand",
    "put_card_from_hand",
    "control_next_turn",
    "create_emblem",
    "create_compiled_emblem",
    "daretti_exchange",
    "destroy_selected_and_reward_source",
    "discard_draw_up_to",
    "return_transformed",
    "transmute_artifact",
    "transform",
    "unbound_flourishing_copy_x_object",
    "unbound_flourishing_double_x",
}


def _is_supported_effect_operation(operation: str, *, program: SemanticProgram) -> bool:
    if operation.startswith("sector_"):
        from .semantic_choices.sector_selection import supports_sector_operation

        return supports_sector_operation(program, operation)
    if operation in {"store_dice", "reroll_stored_dice"}:
        from .rules.stored_dice import valid_linked_descriptor
        return valid_linked_descriptor(program, operation)
    if operation in VALID_EFFECT_OPERATIONS:
        return True
    from .semantic_runtime import default_semantic_handler_registry
    from .semantic_choices.defaults import default_semantic_choice_registry

    if (
        default_semantic_handler_registry().describe(operation)
        or operation in default_semantic_choice_registry().operations
    ):
        return True
    from .compiler.attraction_templates import ATTRACTION_OPERATION, provisional_attraction_program
    if operation == ATTRACTION_OPERATION:
        return provisional_attraction_program(program)

    from .rules.legendary_hand_reveal import supports_legendary_hand_reveal_operation
    from .rules.linked_death_token_copy import supports_linked_death_token_copy_operation
    from .rules import contract_aura_token, player_turn_life_repeat, postcombat_damage_life_draw, sorcerer_class_cast_damage
    from .rules import possibility_storm, combat_damage_zones, cast_random_damage, paired_damage_loss, dragon_attack_hand_entry

    return (supports_legendary_hand_reveal_operation(program, operation)
            or supports_linked_death_token_copy_operation(program, operation)
            or any(operation == owner.OPERATION and owner.is_closed(program) for owner in (
                possibility_storm, combat_damage_zones, cast_random_damage, paired_damage_loss, contract_aura_token, dragon_attack_hand_entry, player_turn_life_repeat,
                postcombat_damage_life_draw, sorcerer_class_cast_damage,
            )))


def _validate_program_event_subscriptions(
    event: str,
    condition: Mapping[str, Any] | None,
) -> None:
    subscriptions = FixedEventSubscriptionSet.from_condition(condition)
    if (
        subscriptions is not None
        and event != subscriptions.subscriptions[0].event
    ):
        raise ValueError(
            "A multi-event program's primary event must match its first "
            "subscription"
        )


_PROGRAM_WIRE_FIELDS = (
    "key", "label", "effects", "destination", "requires_arbiter", "notes", "version",
    "oracle_id", "ability_id", "active_zone", "event", "semantic_schema_version",
    "trust_level", "provenance", "tests", "handlers", "target_schema", "cost_schema",
    "event_condition", "coverage",
)
_PROGRAM_OPTIONAL_FIELDS = ("trigger_limit", "capability_dependencies", "capability_closure")
_PROGRAM_WIRE_VALUES = attrgetter(*_PROGRAM_WIRE_FIELDS)
_PROGRAM_WIRE_DICT = dict
_PROGRAM_WIRE_ZIP = zip
_PROGRAM_CANONICAL_FIELDS = tuple(sorted((*_PROGRAM_WIRE_FIELDS, *_PROGRAM_OPTIONAL_FIELDS)))
_PROGRAM_CANONICAL_VALUES = attrgetter(*_PROGRAM_CANONICAL_FIELDS)
_PROGRAM_OPTIONAL_POSITIONS = tuple(_PROGRAM_CANONICAL_FIELDS.index(name) for name in _PROGRAM_OPTIONAL_FIELDS)


@dataclass(slots=True)
class SemanticProgram:
    key: str
    label: str
    effects: list[dict[str, Any]] = field(default_factory=list)
    destination: str | None = None
    requires_arbiter: bool = False
    notes: str = ""
    version: int = 1
    oracle_id: str | None = None
    ability_id: str = "spell:front"
    active_zone: str = "stack"
    event: str = "resolve"
    semantic_schema_version: int = SEMANTIC_SCHEMA_VERSION
    trust_level: str = "provisional"
    provenance: dict[str, Any] = field(default_factory=dict)
    tests: list[str] = field(default_factory=list)
    handlers: list[dict[str, Any]] = field(default_factory=list)
    target_schema: dict[str, Any] | None = None
    cost_schema: dict[str, Any] | None = None
    event_condition: dict[str, Any] | None = None
    trigger_limit: dict[str, Any] | None = None
    coverage: list[str] = field(default_factory=list)
    capability_dependencies: list[str] = field(default_factory=list)
    capability_closure: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.trust_level not in TRUST_LEVELS:
            raise ValueError(f"Unknown semantic trust level {self.trust_level!r}")
        if self.version < 1 or self.semantic_schema_version < 1:
            raise ValueError("Semantic versions must be positive")
        if any(
            not isinstance(value, str) or not value.strip()
            for value in self.capability_dependencies
        ):
            raise ValueError(
                "Capability dependencies must be nonempty strings"
            )
        if len(self.capability_dependencies) != len(
            set(self.capability_dependencies)
        ):
            raise ValueError("Capability dependencies must be unique")
        validate_runtime_handler_descriptors(self.handlers)
        from .rules.trigger_limits import validate_program_trigger_limit
        validate_program_trigger_limit(self)
        _validate_program_event_subscriptions(
            self.event,
            self.event_condition,
        )
        for handler in self.handlers:
            if handler.get("event") != self.event:
                raise ValueError(
                    "Runtime handler event must match its semantic program"
                )
        if self.capability_dependencies and self.capability_closure is None:
            raise ValueError(
                "Capability dependencies require their resolved closure"
            )
        if self.capability_closure is not None:
            if not self.capability_dependencies:
                raise ValueError(
                    "A capability closure requires direct dependencies"
                )
            if not str(
                self.capability_closure.get("fingerprint") or ""
            ).strip():
                raise ValueError(
                    "A capability closure requires a fingerprint"
                )
            requested = self.capability_closure.get("requested")
            if (
                not isinstance(requested, list)
                or any(not isinstance(value, str) for value in requested)
                or sorted(requested)
                != sorted(self.capability_dependencies)
            ):
                raise ValueError(
                    "Capability closure requested IDs must match direct "
                    "dependencies"
                )
            for field in (
                "reachable",
                "profile",
                "trusted",
                "blockers",
                "registry_fingerprint",
                "evidence_fingerprint",
            ):
                if field not in self.capability_closure:
                    raise ValueError(
                        f"Capability closure requires {field}"
                    )
            if not isinstance(
                self.capability_closure.get("reachable"), list
            ) or not isinstance(
                self.capability_closure.get("blockers"), list
            ):
                raise ValueError(
                    "Capability closure reachability and blockers must be "
                    "lists"
                )
            if not isinstance(
                self.capability_closure.get("trusted"), bool
            ):
                raise ValueError(
                    "Capability closure trusted must be boolean"
                )
            if not str(self.capability_closure.get("profile") or "").strip():
                raise ValueError("Capability closure requires a profile")
            for field in (
                "registry_fingerprint",
                "evidence_fingerprint",
                "fingerprint",
            ):
                fingerprint = str(
                    self.capability_closure.get(field) or ""
                )
                if len(fingerprint) != 64 or any(
                    character not in "0123456789abcdef"
                    for character in fingerprint
                ):
                    raise ValueError(
                        f"Capability closure {field} must be a lowercase "
                        "SHA-256"
                    )
            if self.trust_level == "trusted" and (
                self.capability_closure.get("trusted") is not True
                or self.capability_closure.get("blockers") != []
            ):
                raise ValueError(
                    "Trusted semantics require a trusted unblocked "
                    "capability closure"
                )
        effects_to_validate = list(self.effects)
        mode_definitions = (
            self.target_schema.get("modes")
            if isinstance(self.target_schema, Mapping)
            else None
        )
        if isinstance(mode_definitions, Mapping):
            for definition in mode_definitions.values():
                if isinstance(definition, Mapping):
                    effects_to_validate.extend(
                        effect
                        for effect in definition.get("effects", [])
                        if isinstance(effect, Mapping)
                    )
        for effect in effects_to_validate:
            operation = str(effect.get("op") or "")
            if not _is_supported_effect_operation(operation, program=self):
                raise ValueError(
                    f"Unsupported semantic effect operation {operation!r}"
                )
        if self.trust_level == "trusted":
            if not self.oracle_id:
                raise ValueError("Trusted semantics require an oracle_id")
            required_provenance = {
                "source_oracle_hash",
                "source_rulings_hash",
                "authored_by",
                "review_status",
            }
            missing = sorted(
                key
                for key in required_provenance
                if not self.provenance.get(key)
            )
            if missing:
                raise ValueError(
                    "Trusted semantics require provenance fields: "
                    + ", ".join(missing)
                )
            if not self.tests:
                raise ValueError("Trusted semantics require characterization tests")

    def to_dict(self) -> dict[str, Any]:
        value = _PROGRAM_WIRE_DICT(_PROGRAM_WIRE_ZIP(_PROGRAM_WIRE_FIELDS, _PROGRAM_WIRE_VALUES(self)))
        if self.trigger_limit is not None:
            value["trigger_limit"] = dict(self.trigger_limit)
        if self.capability_dependencies:
            value["capability_dependencies"] = (
                self.capability_dependencies
            )
            value["capability_closure"] = self.capability_closure
        return value

    def __deepcopy__(self, memo: dict[int, Any]) -> "SemanticProgram":
        cls = type(self)
        copied = object.__new__(cls)
        memo[id(self)] = copied
        if cls is SemanticProgram:
            for name in _PROGRAM_CANONICAL_FIELDS:
                setattr(copied, name, _deepcopy_json_value(getattr(self, name), memo))
            return copied
        for item in fields(cls):
            setattr(copied, item.name, deepcopy(getattr(self, item.name), memo))
        return copied

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SemanticProgram":
        if data.get("trigger_limit") is not None and not isinstance(data["trigger_limit"], Mapping):
            raise ValueError("Trigger limit must be an object or null")
        return cls(
            key=str(data["key"]),
            label=str(data.get("label") or data["key"]),
            effects=[dict(effect) for effect in data.get("effects", [])],
            destination=data.get("destination"),
            requires_arbiter=bool(data.get("requires_arbiter", False)),
            notes=str(data.get("notes") or ""),
            version=int(data.get("version", 1)),
            oracle_id=data.get("oracle_id"),
            ability_id=str(data.get("ability_id") or "spell:front"),
            active_zone=str(data.get("active_zone") or "stack"),
            event=str(data.get("event") or "resolve"),
            semantic_schema_version=int(
                data.get("semantic_schema_version", SEMANTIC_SCHEMA_VERSION)
            ),
            trust_level=str(data.get("trust_level") or "provisional"),
            provenance=dict(data.get("provenance") or {}),
            tests=[str(value) for value in data.get("tests", [])],
            handlers=[dict(value) for value in data.get("handlers", [])],
            target_schema=(
                dict(data["target_schema"])
                if isinstance(data.get("target_schema"), Mapping)
                else None
            ),
            cost_schema=(
                dict(data["cost_schema"])
                if isinstance(data.get("cost_schema"), Mapping)
                else None
            ),
            event_condition=(
                dict(data["event_condition"])
                if isinstance(data.get("event_condition"), Mapping)
                else None
            ),
            trigger_limit=(
                dict(data["trigger_limit"])
                if isinstance(data.get("trigger_limit"), Mapping)
                else None
            ),
            coverage=[str(value) for value in data.get("coverage", [])],
            capability_dependencies=[
                str(value)
                for value in data.get("capability_dependencies", [])
            ],
            capability_closure=(
                dict(data["capability_closure"])
                if isinstance(data.get("capability_closure"), Mapping)
                else None
            ),
        )


_NATIVE_SEMANTIC_SNAPSHOT_ROWS = getattr(_native, "prepare_semantic_snapshot_rows", None)
_NATIVE_ORDERED_RECORD_JSON = getattr(_native, "ordered_record_json_bytes", None)
_NATIVE_SEMANTIC_SNAPSHOT_PROOF = getattr(_native, "SemanticSnapshotProof", None)
_STOCK_RECORD_JSON = json.dumps
_STOCK_RECORD_JSON_CODE = json.dumps.__code__


def has_stock_slots(model, namespace, names):
    for name in names:
        if type(name) is not str:
            return False
        member = namespace.get(name)
        if (type(member) is not MemberDescriptorType
                or member.__objclass__ is not model or member.__name__ != name):
            return False
    return True


def _stock_snapshot_slots(model: type, names: tuple[str, ...]) -> bool:
    namespace = vars(model)
    if (model.__bases__ != (object,) or "__getattribute__" in namespace or "__getattr__" in namespace):
        return False
    return has_stock_slots(model, namespace, names)


def _record_snapshot_rows(
    programs: list[tuple[str, SemanticProgram]], card_programs: list[Any],
):
    from .card_programs.model import CardProgram, CardProgramFace

    ability_fields = tuple(item.name for item in fields(SemanticProgram))
    card_fields = tuple(item.name for item in fields(CardProgram) if item.name not in {"faces", "abilities"})
    face_fields = tuple(item.name for item in fields(CardProgramFace))
    layouts = ((SemanticProgram, ability_fields), (CardProgram, card_fields), (CardProgramFace, face_fields))

    try:
        rows = None
        if (_NATIVE_SEMANTIC_SNAPSHOT_ROWS is not None
                and _stock_snapshot_slots(SemanticProgram, ability_fields)
                and _stock_snapshot_slots(CardProgram, (*card_fields, "faces", "abilities"))
                and _stock_snapshot_slots(CardProgramFace, face_fields)):
            rows = _NATIVE_SEMANTIC_SNAPSHOT_ROWS(programs, card_programs, layouts)
        if rows is not None:
            return rows, True
        return _ordered_snapshot_rows(programs, card_programs, layouts), False
    except (TypeError, ValueError):
        return None, False


def _marshal_snapshot_key(rows) -> bytes | None:
    if rows is None:
        return None
    try:
        return hashlib.sha256(marshal.dumps(rows, 2)).digest()
    except (TypeError, ValueError):
        return None


def _record_snapshot_inputs(
    programs: list[tuple[str, SemanticProgram]], card_programs: list[Any],
) -> bytes | None:
    rows, _stock = _record_snapshot_rows(programs, card_programs)
    return _marshal_snapshot_key(rows)


def _read_matching_record_snapshot(path: Path, expected_digest: bytes) -> bytes | None:
    """Read a snapshot only when its bytes match the retained save digest."""
    try:
        current = path.read_bytes()
    except OSError:
        return None
    # A failed record transaction may have restored an older file.
    return current if hashlib.sha256(current).digest() == expected_digest else None


def _ordered_snapshot_rows(programs, card_programs, layouts):
    ability_layout, card_layout, face_layout = layouts

    def values(value, layout):
        expected_type, names = layout
        if type(value) is not expected_type:
            raise TypeError("Cannot fingerprint a custom program type")
        return tuple(getattr(value, name) for name in names)

    program_rows = tuple(
        (key, values(ability, ability_layout)) for key, ability in programs
    )
    card_rows = tuple(
        (
            values(card, card_layout),
            tuple(values(face, face_layout) for face in card.faces),
            tuple(values(ability, ability_layout) for ability in card.abilities),
        )
        for card in card_programs
    )
    return program_rows, card_rows


@dataclass(frozen=True, slots=True)
class PreparedOraclePrograms:
    programs: tuple[SemanticProgram, ...]
    card_program: CardProgram | None


class SemanticRegistry:
    """
    Cache of card/ability semantics expressed in the engine's generic effect DSL.

    The registry is deliberately outside the rules kernel.  A rules model can
    compile an Oracle ability once, store it here, and all later simulations can
    resolve the same object without another LLM call.  A production client may
    replace this JSON registry with generated code or a database without changing
    pilot permissions or the command protocol.
    """

    def __init__(
        self,
        path: str | Path | None = None,
        *,
        pack_paths: Iterable[str | Path] = (),
        include_builtin_packs: bool = True,
    ):
        self.path = Path(path) if path else None
        self._programs: dict[str, SemanticProgram] = {}
        self._event_program_cache: dict[str, tuple[SemanticProgram, ...]] | None = None
        self._handler_program_cache: dict[str, tuple[SemanticProgram, ...]] | None = None
        self._oracle_lookup_identity = object()
        self._card_program_cache: dict[str, Any] | None = None
        self._record_snapshot: tuple[Any, bytes] | None = None
        self._empty_card_programs: dict[str, Any] = {}
        self._runtime_handler_compatibility: dict[
            tuple[str, str, str], tuple[SemanticProgram, ...]
        ] = {}
        self._runtime_handler_compatibility_enabled = False
        self.loaded_packs: list[dict[str, Any]] = []
        if include_builtin_packs and BUILTIN_PACK_DIRECTORY.exists():
            self.load_packs([BUILTIN_PACK_DIRECTORY])
            grouped: dict[tuple[str, str, str], list[SemanticProgram]] = {}
            for program in self._programs.values():
                if program.oracle_id and program.handlers:
                    grouped.setdefault(
                        (
                            program.oracle_id,
                            program.active_zone,
                            program.event,
                        ),
                        [],
                    ).append(program)
            self._runtime_handler_compatibility = {
                key: tuple(sorted(programs, key=lambda value: value.key))
                for key, programs in grouped.items()
            }
        if pack_paths:
            self.load_packs(pack_paths)
        if self.path and self.path.exists():
            self.load()

    def _invalidate_program_read_indexes(self) -> None:
        self._event_program_cache = None
        self._handler_program_cache = None
        self._oracle_lookup_identity = object()

    @classmethod
    def from_record_snapshot(cls, path: Path, document: Mapping[str, Any]) -> "SemanticRegistry":
        if (document.get("include_builtin_packs") is not False
                or document.get("runtime_handler_compatibility_enabled") is not False):
            raise ValueError("A detached record snapshot must explicitly contain all rules")
        registry = cls(include_builtin_packs=False)
        registry.path = path
        registry._load_document(document)
        return registry

    def load(self) -> None:
        if self.path:
            self._load_document(json.loads(self.path.read_text(encoding="utf-8")))

    def _load_document(self, raw: Mapping[str, Any]) -> None:
        self._invalidate_program_read_indexes()
        if raw.get("include_builtin_packs") is False:
            # A saved game carries a complete registry snapshot. Clearing the
            # runtime built-ins prevents a newer package from silently changing
            # the semantics used to replay an older accepted-command prefix.
            self._programs.clear()
            self._empty_card_programs.clear()
            self._card_program_cache = None
            # Historical Game Record v3 registries predate the explicit flag,
            # so absence retains their replay-only Oracle compatibility path.
            # Current registries write ``False`` and must never acquire legacy
            # runtime interpretation merely because they were serialized.
            self._runtime_handler_compatibility_enabled = bool(
                raw.get("runtime_handler_compatibility_enabled", True)
            )
        serialized_card_programs = raw.get("card_programs")
        if serialized_card_programs is not None:
            if raw.get("card_program_schema_version") != 2:
                raise ValueError(
                    "card_programs require card_program_schema_version 2"
                )
            if not isinstance(serialized_card_programs, Mapping):
                raise ValueError("card_programs must be an object")
            from .card_programs import CardProgram
            from .card_programs.descriptor_requirements import descriptor_requirement_snapshot
            from .card_programs.runtime_requirements import deck_requirement_snapshot
            from .rules.effect_shape_walkers import decoded_effect_shapes

            parsed = {}
            with descriptor_requirement_snapshot(), deck_requirement_snapshot():
                for oracle_id, value in serialized_card_programs.items():
                    with decoded_effect_shapes():
                        parsed[str(oracle_id)] = CardProgram.from_dict(value)
            for oracle_id, card_program in parsed.items():
                if oracle_id != card_program.oracle_id:
                    raise ValueError(
                        "CardProgram registry key does not match oracle_id"
                    )
                for program in card_program.abilities:
                    self._programs[program.key] = program
            self._empty_card_programs.update(
                (oracle_id, program) for oracle_id, program in parsed.items()
                if not program.abilities and not program.residuals and program.trust_closure["trust_basis"] == "capability_closed"
            )
            self._card_program_cache = parsed
        programs = raw.get("programs", raw)
        if not isinstance(programs, Mapping):
            raise ValueError("programs must be an object")
        for key, value in programs.items():
            program = SemanticProgram.from_dict(value)
            existing = self._programs.get(str(key))
            if existing is not None and existing.to_dict() != program.to_dict():
                raise ValueError(
                    "CardProgram and legacy semantic program views disagree "
                    f"for {key}"
                )
            self._programs[str(key)] = program
            self._empty_card_programs.pop(program.oracle_id, None)
        if serialized_card_programs is None:
            self._card_program_cache = None

    @staticmethod
    def builtin_pack_fingerprints() -> tuple[tuple[str, str], ...]:
        return tuple(
            (str(path), hashlib.sha256(path.read_bytes()).hexdigest())
            for path in sorted(BUILTIN_PACK_DIRECTORY.glob("*.json"))
        )

    def load_packs(self, paths: Iterable[str | Path]) -> None:
        """Load declarative semantic packs without coupling them to the kernel."""

        self._invalidate_program_read_indexes()
        candidates: list[Path] = []
        for raw in paths:
            path = Path(raw)
            if path.is_dir():
                candidates.extend(sorted(path.glob("*.json")))
            elif path.exists():
                candidates.append(path)
        for path in candidates:
            source = path.read_bytes()
            raw = json.loads(source.decode("utf-8"))
            if int(raw.get("schema_version", 0)) != SEMANTIC_SCHEMA_VERSION:
                raise ValueError(
                    f"{path} must use semantic pack schema "
                    f"{SEMANTIC_SCHEMA_VERSION}"
                )
            programs = raw.get("programs", [])
            if isinstance(programs, Mapping):
                items = [
                    {"key": key, **dict(value)}
                    for key, value in programs.items()
                ]
            else:
                items = [dict(value) for value in programs]
            for value in items:
                program = SemanticProgram.from_dict(value)
                self._programs[program.key] = program
                self._empty_card_programs.pop(program.oracle_id, None)
            self._card_program_cache = None
            self.loaded_packs.append(
                {
                    "name": str(raw.get("name") or path.stem),
                    "path": str(path),
                    "schema_version": int(raw.get("schema_version", 1)),
                    "hash": hashlib.sha256(source).hexdigest(),
                    "program_count": len(items),
                }
            )

    def save(self, *, return_payload: bool = False, reuse_unchanged: bool = False) -> dict[str, Any] | None:
        if not self.path:
            return None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        card_programs = self.card_programs()
        programs = sorted(self._programs.items())
        prior = self._record_snapshot
        inputs = None
        if reuse_unchanged:
            rows, stock = _record_snapshot_rows(programs, card_programs)
            proof = _NATIVE_SEMANTIC_SNAPSHOT_PROOF
            if stock and proof is not None:
                if prior is not None and type(prior[0]) is proof and prior[0].matches(rows):
                    inputs = prior[0]
                else:
                    inputs = proof.capture(rows)
            if inputs is None:
                inputs = _marshal_snapshot_key(rows)
        if inputs is not None and prior is not None and inputs == prior[0]:
            existing = _read_matching_record_snapshot(self.path, prior[1])
            if existing is not None:
                return json.loads(existing) if return_payload else None
        payload = {
            "schema_version": SEMANTIC_SCHEMA_VERSION,
            "card_program_schema_version": 2,
            "include_builtin_packs": False,
            "runtime_handler_compatibility_enabled": False,
            "card_programs": {
                program.oracle_id: program.to_dict()
                for program in card_programs
            },
            "programs": {
                key: program.to_dict() for key, program in programs
            },
        }
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        # Mode maps carry printed order; fingerprint canonicalization is separate.
        encoded = (
            _NATIVE_ORDERED_RECORD_JSON(payload)
            if (_NATIVE_ORDERED_RECORD_JSON is not None and json.dumps is _STOCK_RECORD_JSON
                and json.dumps.__code__ is _STOCK_RECORD_JSON_CODE)
            else None
        )
        if encoded is None:
            encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        temporary.write_bytes(encoded)
        temporary.replace(self.path)
        self._record_snapshot = (inputs, hashlib.sha256(encoded).digest()) if inputs is not None else None
        return payload if return_payload else None

    @property
    def record_snapshot_digest(self) -> bytes | None:
        """Digest of the snapshot attested by the last reusable save."""
        return self._record_snapshot[1] if self._record_snapshot is not None else None

    def get(self, key: str | None) -> SemanticProgram | None:
        if not key:
            return None
        return self._programs.get(key)

    def put(self, program: SemanticProgram | Mapping[str, Any]) -> SemanticProgram:
        if not isinstance(program, SemanticProgram):
            program = SemanticProgram.from_dict(program)
        self._programs[program.key] = program
        self._empty_card_programs.pop(program.oracle_id, None)
        self._card_program_cache = None
        self._invalidate_program_read_indexes()
        self.save()
        return program

    def remove(self, key: str) -> None:
        self._programs.pop(key, None)
        self._card_program_cache = None
        self._invalidate_program_read_indexes()
        self.save()

    def keys(self) -> list[str]:
        return sorted(self._programs)

    def programs_for_event(self, event: str) -> tuple[SemanticProgram, ...]:
        """Read one derived index of this registry's current programs."""
        if self._event_program_cache is None:
            grouped: dict[str, list[SemanticProgram]] = {}
            for program in sorted(self._programs.values(),key=lambda p:p.key):
                grouped.setdefault(program.event,[]).append(program)
            self._event_program_cache={key:tuple(values) for key,values in grouped.items()}
        return self._event_program_cache.get(event,())

    def programs_for_handler(self, handler_id: str) -> tuple[SemanticProgram, ...]:
        """Read programs by handler without scanning the registry during rules checks."""
        if self._handler_program_cache is None:
            grouped: dict[str, list[SemanticProgram]] = {}
            for program in self.programs():
                for key in {key for handler in program.handlers if isinstance(key := handler.get("handler_id"), str)}:
                    grouped.setdefault(key, []).append(program)
            self._handler_program_cache = {key: tuple(programs) for key, programs in grouped.items()}
        return self._handler_program_cache.get(handler_id, ())

    def indexed_program_identity(self, program: SemanticProgram) -> object | None:
        """Identify a current registry member without rebuilding its Oracle group."""
        read = self.programs_for_oracle
        if (type(self) is SemanticRegistry
                and _native.select_oracle_programs is _STOCK_NATIVE_ORACLE_SELECTOR
                and type(read) is MethodType and read.__func__ is _STANDARD_ORACLE_READ
                and read.__func__.__code__ is _STANDARD_ORACLE_READ_CODE
                and _uses_stock_candidate_reader(self, self._oracle_candidates)
                and self._programs.get(program.key) is program and isinstance(program.oracle_id, str)):
            return self._oracle_lookup_identity
        return None

    def programs_for_oracle(
        self,
        oracle_id: str,
        *,
        active_zone: str | None = None,
        event: str | None = None,
    ) -> list[SemanticProgram]:
        select = _native.select_oracle_programs
        read = self._oracle_candidates
        if select is _STOCK_NATIVE_ORACLE_SELECTOR and _uses_stock_candidate_reader(self, read):
            return _SELECT_SCOPED_ORACLE_PROGRAMS(self, oracle_id, active_zone, event, None, _ORACLE_SCOPE_READERS)
        return select(read(oracle_id), oracle_id, active_zone, event)

    _oracle_candidates = read_oracle_program_candidates

    def runtime_handler_programs_for_oracle(
        self,
        oracle_id: str,
        *,
        active_zone: str,
        event: str,
    ) -> list[SemanticProgram]:
        program_read = self.programs_for_oracle
        if (type(program_read) is MethodType and program_read.__self__ is self
                and program_read.__func__ is _STANDARD_ORACLE_READ
                and program_read.__func__.__code__ is _STANDARD_ORACLE_READ_CODE):
            read = self._oracle_candidates
            if _uses_stock_candidate_reader(self, read):
                current = _SELECT_SCOPED_ORACLE_PROGRAMS(
                    self, oracle_id, active_zone, event, _PROGRAM_KEY, _ORACLE_SCOPE_READERS, _native,
                )
            else:
                candidates = read(oracle_id)
                current = [] if type(candidates) is tuple and not candidates else _native.select_oracle_programs(
                    candidates, oracle_id, active_zone, event, _PROGRAM_KEY,
                )
        else:
            current = sorted(
                (program for program in program_read(oracle_id, active_zone=active_zone, event=event)
                 if program.handlers),
                key=_PROGRAM_KEY,
            )
        if current or not self._runtime_handler_compatibility_enabled:
            return current
        return list(self._runtime_handler_compatibility.get((oracle_id, active_zone, event), ()))

    def is_runtime_handler_compatibility_program(
        self,
        program: SemanticProgram,
    ) -> bool:
        if not self._runtime_handler_compatibility_enabled:
            return False
        candidates = self._runtime_handler_compatibility.get(
            (program.oracle_id, program.active_zone, program.event), ()
        )
        return any(
            candidate.to_dict() == program.to_dict()
            for candidate in candidates
        )

    @property
    def runtime_handler_compatibility_enabled(self) -> bool:
        """Whether this registry is replaying a historical v3 snapshot."""

        return self._runtime_handler_compatibility_enabled

    def trust_for_oracle(self, oracle_id: str) -> str:
        programs = tuple(
            program
            for program in self.programs_for_oracle(oracle_id)
            if not is_structural_activated_ability_catalog_program(program)
        )
        if not programs:
            return "unresolved"
        levels = {program.trust_level for program in programs}
        if "unresolved" in levels:
            return "unresolved"
        if "provisional" in levels:
            return "provisional"
        if levels == {"intentionally_ignored"}:
            return "intentionally_ignored"
        return "trusted"

    def programs(self) -> list[SemanticProgram]:
        return [self._programs[key] for key in sorted(self._programs)]

    def retain_empty_card_program(self, program: Any) -> None:
        """Preserve compiled completeness for a card with no executable abilities."""
        from .card_programs import CardProgram

        if (
            not isinstance(program, CardProgram)
            or program.abilities
            or program.residuals
            or program.trust_closure["trust_basis"] != "capability_closed"
            or self.programs_for_oracle(program.oracle_id)
        ):
            raise ValueError("An empty CardProgram must be complete and own no semantic abilities")
        self._empty_card_programs[program.oracle_id] = program
        self._card_program_cache = None
        self._invalidate_program_read_indexes()
        self.save()

    def install_prepared_oracle_programs(
        self, batches: Iterable[Mapping[str, PreparedOraclePrograms]],
    ) -> bool:
        """Assemble checked Oracle groups in a new in-memory session registry."""
        if self.path is not None:
            return False
        batches = tuple(batches)
        selected = {oracle_id: group for batch in batches for oracle_id, group in batch.items()}
        if any(selected[oracle_id] != group for batch in batches for oracle_id, group in batch.items()):
            return False
        # Generated keys are namespaced by their Oracle ID. A retained key
        # occupying another selected Oracle's namespace can change precedence.
        for key, program in self._programs.items():
            prefix = key.partition(":")[0]
            if prefix in selected and program.oracle_id != prefix:
                return False
        inherited = {key: program for key, program in self._programs.items() if program.oracle_id not in selected}
        programs = inherited.copy()
        checked = {}
        empty = {oracle_id: program for oracle_id, program in self._empty_card_programs.items() if oracle_id not in selected}
        for oracle_id, group in deepcopy(selected).items():
            card_program = group.card_program
            if card_program is None and group.programs:
                return False
            if card_program is not None:
                if card_program.oracle_id != oracle_id or bool(card_program.abilities) != bool(group.programs):
                    return False
                checked[oracle_id] = card_program
                if not group.programs:
                    empty[oracle_id] = card_program
            for program in group.programs:
                prior = self._programs.get(program.key)
                if program.oracle_id != oracle_id or program.key in programs or (
                    prior.oracle_id != oracle_id if prior is not None else not program.key.startswith(f"{oracle_id}:")
                ):
                    return False
                programs[program.key] = program
        from .card_programs.adapters import card_programs_from_semantic_programs

        remaining = card_programs_from_semantic_programs(inherited.values())
        self._programs = programs
        self._empty_card_programs = empty
        self._card_program_cache = empty | remaining | checked
        self._invalidate_program_read_indexes()
        return True

    def card_programs(self) -> list[Any]:
        """Return deterministic CardProgram V2 groups used by this registry."""

        if self._card_program_cache is None:
            from .card_programs.adapters import (
                card_programs_from_semantic_programs,
            )

            self._card_program_cache = self._empty_card_programs | card_programs_from_semantic_programs(
                self._programs.values()
            )
        return [
            self._card_program_cache[oracle_id]
            for oracle_id in sorted(self._card_program_cache)
        ]

    def card_program_for_oracle(self, oracle_id: str) -> Any | None:
        if self._card_program_cache is not None:
            return self._card_program_cache.get(oracle_id)

        # Runtime trust checks are scoped to one physical card's Oracle
        # program.  Building every compatibility group here lets an unrelated
        # provisional or malformed group prevent otherwise valid cards from
        # evaluating their pinned handlers.  Keep the all-card adapter strict
        # for snapshots and audits, but isolate the ordinary point lookup.
        programs = self.programs_for_oracle(oracle_id)
        if not programs:
            return self._empty_card_programs.get(oracle_id)
        from .card_programs.adapters import (
            card_program_from_semantic_programs,
        )

        return card_program_from_semantic_programs(programs)

    def card_program_fingerprints(self) -> dict[str, str]:
        return {
            program.oracle_id: program.fingerprint
            for program in self.card_programs()
        }

    def card_program_fingerprints_for_keys(
        self,
        semantic_keys: Iterable[str],
    ) -> dict[str, str]:
        requested = set(semantic_keys)
        return {
            program.oracle_id: program.fingerprint
            for program in self.card_programs()
            if any(
                ability.key in requested for ability in program.abilities
            )
        }

    def __deepcopy__(self, memo: dict[int, Any]) -> "SemanticRegistry":
        cls = type(self)
        if cls is not SemanticRegistry:
            copied = object.__new__(cls)
            memo[id(self)] = copied
            copied.__dict__.update(deepcopy(self.__dict__, memo))
            return copied
        copied = object.__new__(cls)
        memo[id(self)] = copied
        copied.path = deepcopy(self.path, memo)
        copied._programs = _deepcopy_program_map(self._programs, memo)
        copied._event_program_cache = None
        copied._handler_program_cache = None
        copied._oracle_lookup_identity = object()
        copied._card_program_cache = None
        copied._record_snapshot = deepcopy(self._record_snapshot, memo)
        copied._empty_card_programs = deepcopy(self._empty_card_programs, memo)
        copied._runtime_handler_compatibility = deepcopy(self._runtime_handler_compatibility, memo)
        copied._runtime_handler_compatibility_enabled = self._runtime_handler_compatibility_enabled
        copied.loaded_packs = _deepcopy_json_value(self.loaded_packs, memo)
        return copied


_STANDARD_ORACLE_READ = SemanticRegistry.programs_for_oracle
_STANDARD_ORACLE_READ_CODE = _STANDARD_ORACLE_READ.__code__
_STANDARD_ORACLE_CANDIDATE_CODE = read_oracle_program_candidates.__code__
_SELECT_SCOPED_ORACLE_PROGRAMS = getattr(_native, "select_scoped_oracle_programs", None)


def _uses_stock_candidate_reader(registry, read):
    return (_SELECT_SCOPED_ORACLE_PROGRAMS is not None and type(registry) is SemanticRegistry
            and SemanticRegistry.__getattribute__ is object.__getattribute__
            and type(read) is MethodType and read.__self__ is registry
            and read.__func__ is read_oracle_program_candidates
            and read.__func__.__code__ is _STANDARD_ORACLE_CANDIDATE_CODE)
_PROGRAM_KEY = attrgetter("key")

_NATIVE_SEMANTIC_PROGRAM_MAP = getattr(_native, "canonical_semantic_program_map", None)
_STOCK_REGISTRY_SORT = sorted
_STOCK_PROGRAM_FIELDS = _PROGRAM_WIRE_FIELDS
_STOCK_PROGRAM_VALUES = _PROGRAM_WIRE_VALUES
_STOCK_FINGERPRINT_READERS = tuple(
    (model, method.__name__, method, method.__code__)
    for model, method in (
        (SemanticRegistry, SemanticRegistry.keys),
        (SemanticRegistry, SemanticRegistry.get),
        (SemanticProgram, SemanticProgram.to_dict),
    )
)


_JSON_ATOM_TYPES = (str, int, float, bool, bytes, type(None))


def _deepcopy_json_value(value: Any, memo: dict[int, Any]) -> Any:
    kind = type(value)
    if kind in _JSON_ATOM_TYPES:
        return value
    obj_id = id(value)
    existing = memo.get(obj_id)
    if existing is not None:
        return existing
    if kind is dict:
        out: dict[Any, Any] = {}
        memo[obj_id] = out
        _deepcopy_keep_alive(value, memo)
        for k, v in value.items():
            out[k if type(k) in _JSON_ATOM_TYPES else _deepcopy_json_value(k, memo)] = (
                v if type(v) in _JSON_ATOM_TYPES else _deepcopy_json_value(v, memo)
            )
        return out
    if kind is list:
        out_list: list[Any] = []
        memo[obj_id] = out_list
        _deepcopy_keep_alive(value, memo)
        append = out_list.append
        for item in value:
            append(item if type(item) in _JSON_ATOM_TYPES else _deepcopy_json_value(item, memo))
        return out_list
    if kind is tuple:
        if not value:
            return value
        copied = tuple(
            item if type(item) in _JSON_ATOM_TYPES else _deepcopy_json_value(item, memo)
            for item in value
        )
        memo[obj_id] = copied
        _deepcopy_keep_alive(value, memo)
        return copied
    return deepcopy(value, memo)


def _deepcopy_program_map(programs: Any, memo: dict[int, Any]) -> Any:
    if type(programs) is not dict:
        return deepcopy(programs, memo)
    obj_id = id(programs)
    existing = memo.get(obj_id)
    if existing is not None:
        return existing
    out: dict[Any, Any] = {}
    memo[obj_id] = out
    _deepcopy_keep_alive(programs, memo)
    for key, program in programs.items():
        if type(key) is str and type(program) is SemanticProgram:
            copied = memo.get(id(program))
            if copied is None:
                copied = program.__deepcopy__(memo)
            out[key] = copied
        else:
            out[deepcopy(key, memo)] = deepcopy(program, memo)
    return out


_CANONICAL_PROGRAM_MAP_CACHE: WeakKeyDictionary[SemanticRegistry, tuple[int, Any, bytes, str]] = WeakKeyDictionary()
_STOCK_SNAPSHOT_PROOF_CAPTURE = getattr(_NATIVE_SEMANTIC_SNAPSHOT_PROOF, "capture", None)
_STOCK_SNAPSHOT_PROOF_MATCHES = getattr(_NATIVE_SEMANTIC_SNAPSHOT_PROOF, "matches", None)
_ONLY_STR_TYPES = frozenset((str,))
_PROGRAM_VALUE_TYPES = frozenset((SemanticProgram,))
_PROGRAM_OR_NONE_TYPES = frozenset((SemanticProgram, type(None)))
_SNAPSHOT_PROOF_CHUNK_SIZE = 512


def _stock_semantic_snapshot_proof_type():
    proof_type = _NATIVE_SEMANTIC_SNAPSHOT_PROOF
    if (proof_type is None
            or getattr(_native, "SemanticSnapshotProof", None) is not proof_type
            or proof_type.capture is not _STOCK_SNAPSHOT_PROOF_CAPTURE
            or proof_type.matches is not _STOCK_SNAPSHOT_PROOF_MATCHES):
        return None
    return proof_type


def _canonical_program_map_rows(programs: Any) -> tuple[list[str], tuple[tuple[Any, ...] | None, ...], bool] | None:
    if type(programs) is not dict:
        return None
    keys = list(programs)
    if keys and set(map(type, keys)) != _ONLY_STR_TYPES:
        return None
    values = tuple(programs.values())
    if not values:
        return keys, (), False
    value_types = set(map(type, values))
    if value_types == _PROGRAM_VALUE_TYPES:
        return keys, tuple(map(_PROGRAM_CANONICAL_VALUES, values)), False
    if value_types <= _PROGRAM_OR_NONE_TYPES:
        read_values = _PROGRAM_CANONICAL_VALUES
        return keys, tuple(None if program is None else read_values(program) for program in values), True
    return None


def _capture_program_map_proof(proof_type, rows: tuple[tuple[Any, ...] | None, ...]):
    proof = proof_type.capture((rows, ()))
    if proof is not None:
        return (proof,)
    chunk_size = _SNAPSHOT_PROOF_CHUNK_SIZE
    if len(rows) <= chunk_size:
        return None
    chunks = []
    for start in range(0, len(rows), chunk_size):
        chunk = proof_type.capture((rows[start:start + chunk_size], ()))
        if chunk is None:
            return None
        chunks.append(chunk)
    return tuple(chunks)


def _matches_program_map_proof(proofs: tuple[Any, ...], rows: tuple[tuple[Any, ...] | None, ...]) -> bool:
    if len(proofs) == 1:
        return bool(proofs[0].matches((rows, ())))
    chunk_size = _SNAPSHOT_PROOF_CHUNK_SIZE
    return all(
        proof.matches((rows[idx * chunk_size:(idx + 1) * chunk_size], ()))
        for idx, proof in enumerate(proofs)
    )


def _program_map_marshal_stamp(programs: Any) -> bytes | None:
    if type(programs) is not dict:
        return None
    read_values = _PROGRAM_CANONICAL_VALUES
    program_type = SemanticProgram
    rows: list[tuple[str, tuple[Any, ...]] | tuple[str, None]] = []
    append = rows.append
    for key, program in programs.items():
        if type(key) is not str:
            return None
        if program is None:
            append((key, None))
        elif type(program) is program_type:
            append((key, read_values(program)))
        else:
            return None
    try:
        return marshal.dumps(rows, 4)
    except (TypeError, ValueError):
        return None


def _canonical_registry_program_entry(registry, schema_version) -> tuple[bytes, str] | None:
    if (_NATIVE_SEMANTIC_PROGRAM_MAP is None or type(registry) is not SemanticRegistry
            or SemanticRegistry.__bases__ != (object,)
            or sorted is not _STOCK_REGISTRY_SORT or dict is not _PROGRAM_WIRE_DICT
            or _PROGRAM_WIRE_FIELDS is not _STOCK_PROGRAM_FIELDS
            or _PROGRAM_WIRE_VALUES is not _STOCK_PROGRAM_VALUES):
        return None
    model = vars(SemanticRegistry)
    if "__getattribute__" in model or "__getattr__" in model or "_programs" in model:
        return None
    namespace = vars(registry)
    if (not all(type(key) is str for key in namespace) or "keys" in namespace or "get" in namespace
            or any(vars(owner).get(name) is not method or method.__code__ is not code
                   for owner, name, method, code in _STOCK_FINGERPRINT_READERS)
            or not _stock_snapshot_slots(SemanticProgram, _PROGRAM_CANONICAL_FIELDS)):
        return None
    programs = namespace.get("_programs")
    proof_type = _stock_semantic_snapshot_proof_type()
    if proof_type is not None:
        prepared = _canonical_program_map_rows(programs)
        if prepared is not None:
            keys, rows, has_none = prepared
            cached = _CANONICAL_PROGRAM_MAP_CACHE.get(registry)
            if (cached is not None and type(cached[0]) is type(schema_version) and cached[0] == schema_version
                    and type(cached[1]) is tuple and len(cached[1]) == 3):
                cached_keys, cached_has_none, cached_proofs = cached[1]
                if (cached_has_none == has_none and cached_keys == keys
                        and _matches_program_map_proof(cached_proofs, rows)):
                    return cached[2], cached[3]
            encoded = _NATIVE_SEMANTIC_PROGRAM_MAP(
                programs, SemanticProgram, _PROGRAM_CANONICAL_VALUES,
                _PROGRAM_CANONICAL_FIELDS, _PROGRAM_OPTIONAL_POSITIONS, schema_version,
            )
            if encoded is None:
                _CANONICAL_PROGRAM_MAP_CACHE.pop(registry, None)
                return None
            digest = hashlib.sha256(encoded).hexdigest()
            proofs = _capture_program_map_proof(proof_type, rows)
            if proofs is not None:
                _CANONICAL_PROGRAM_MAP_CACHE[registry] = (schema_version, (keys, has_none, proofs), encoded, digest)
            return encoded, digest
    stamp = _program_map_marshal_stamp(programs)
    if stamp is not None:
        cached = _CANONICAL_PROGRAM_MAP_CACHE.get(registry)
        if (cached is not None and type(cached[0]) is type(schema_version) and cached[0] == schema_version
                and type(cached[1]) is bytes and cached[1] == stamp):
            return cached[2], cached[3]
    encoded = _NATIVE_SEMANTIC_PROGRAM_MAP(
        programs, SemanticProgram, _PROGRAM_CANONICAL_VALUES,
        _PROGRAM_CANONICAL_FIELDS, _PROGRAM_OPTIONAL_POSITIONS, schema_version,
    )
    if encoded is None:
        _CANONICAL_PROGRAM_MAP_CACHE.pop(registry, None)
        return None
    digest = hashlib.sha256(encoded).hexdigest()
    if stamp is not None:
        _CANONICAL_PROGRAM_MAP_CACHE[registry] = (schema_version, stamp, encoded, digest)
    return encoded, digest


def canonical_registry_program_bytes(registry, schema_version):
    """Encode stock declarations without building a wire dictionary for each program."""
    entry = _canonical_registry_program_entry(registry, schema_version)
    return None if entry is None else entry[0]


def canonical_registry_program_digest(registry, schema_version) -> str | None:
    """Return the cached SHA-256 hex digest of stock canonical declarations."""
    entry = _canonical_registry_program_entry(registry, schema_version)
    return None if entry is None else entry[1]
