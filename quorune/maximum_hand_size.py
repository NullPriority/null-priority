from __future__ import annotations

"""Typed current-ability queries for finite and unbounded cleanup limits."""

from dataclasses import dataclass
from typing import Any, Mapping, Protocol

from .ability_fragments import StaticComponentSpec
from .all_player_turn_rule_model import (
    ResolvedAllPlayerTurnRule,
    register_game_rule_effect_collector,
)
from .as_unblocked_rule import AsUnblockedAssignmentRule
from .block_capacity_rule_model import ResolvedBlockCapacityRule
from .characteristic_read_frames import characteristic_read_method
from .chosen_attack_turn_model import ResolvedChosenAttackTurn
from .composition_characteristics import copied_static_component_instances
from .counter_bound_attack_model import ResolvedCounterBoundAttackRestriction
from .damage_prevention_permission import ResolvedDamagePreventionProhibition
from .declaration_rule_effects import (
    ResolutionDeclarationRuleEffect,
    ResolvedActivationProhibition,
)
from .game_hand_size_model import ResolvedNoMaximumHandSize
from .library_search_model import ResolvedLibrarySearchProhibition
from .life_gain_permission import ResolvedLifeGainProhibition
from .next_spell_cost_model import ResolvedNextSpellCostReduction
from .next_turn_attack_restriction_model import (
    ResolvedDirectionalAttackRestriction,
    ResolvedNextTurnAttackRestriction,
)
from .protected_attack_payment_model import ResolvedProtectedAttackPayment
from .rules.linked_entry_opponent import current_linked_entry_opponent
from .sacrifice_prohibition_model import ResolvedSacrificeProhibition
from .source_block_pair_model import ResolvedSourceBlockPair
from .source_untap_rule_model import ResolvedSourceUntapRestraint
from .static_player_restriction_model import StaticPlayerRestrictionSpec
from .temporary_cast_rule_model import ResolvedCastRestriction, ResolvedNextTurnSorceryTiming
from .toughness_assignment_rule import ResolvedToughnessAssignmentRule
from .turn_match_outcome_model import ResolvedTurnMatchOutcomeProtection
from quorune.native_rules import translated_wire as _generated_decode



NO_MAXIMUM_HAND_SIZE_CAPABILITY_ID = "hand.cleanup.no_maximum"
NO_MAXIMUM_HAND_SIZE_HANDLER_ID = "rule.cleanup.no-maximum-hand-size.v1"
NO_MAXIMUM_HAND_SIZE_TEMPLATE_ID = "no-maximum-hand-size-v1"
GLOBAL_NO_MAXIMUM_HAND_SIZE_TEMPLATE_ID = "global-no-maximum-hand-size-v2"
HAND_SIZE_ADJUSTMENT_CAPABILITY_ID = "hand.cleanup.fixed_adjustment"
HAND_SIZE_ADJUSTMENT_HANDLER_ID = "rule.cleanup.fixed-hand-size-adjustment.v1"
HAND_SIZE_ADJUSTMENT_TEMPLATE_ID = "fixed-hand-size-adjustment-v1"
HAND_SIZE_SETTING_HANDLER_ID = "rule.cleanup.fixed-hand-size-setting.v1"
HAND_SIZE_SETTING_TEMPLATE_ID = "fixed-maximum-hand-size-setting-v1"


class MaximumHandSizeError(ValueError):
    """A maximum-hand-size descriptor or query is malformed."""


@dataclass(frozen=True, slots=True)
class NoMaximumHandSizeSpec:
    schema_version: int = 1
    player_scope: str = "controller"

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version not in (1, 2):
            raise MaximumHandSizeError("Unsupported no-maximum-hand-size schema version")
        expected = "controller" if self.schema_version == 1 else "all_players"
        if type(self.player_scope) is not str or self.player_scope != expected:
            raise MaximumHandSizeError("The no-maximum-hand-size player scope must match its version")

    def to_dict(self) -> dict[str, int | str]:
        return {
            "schema_version": self.schema_version,
            **({"player_scope": self.player_scope} if self.schema_version == 2 else {}),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "NoMaximumHandSizeSpec":
        expected = {"schema_version"}
        if isinstance(value, Mapping) and value.get("schema_version") == 2:
            expected.add("player_scope")
        if not isinstance(value, Mapping) or set(value) != expected:
            raise MaximumHandSizeError("No-maximum-hand-size specs use a closed schema")
        return cls(schema_version=value["schema_version"], player_scope=value.get("player_scope", "controller"))


@dataclass(frozen=True, slots=True)
class FixedHandSizeAdjustmentSpec:
    player_scope: str
    amount: int
    schema_version: int = 1

    def __post_init__(self):
        if (type(self.schema_version) is not int or self.schema_version != 1
                or type(self.player_scope) is not str or self.player_scope not in {'controller','opponents'}
                or type(self.amount) is not int or self.amount == 0):
            raise MaximumHandSizeError('Hand-size adjustments require a fixed signed amount and owned player relation')

    def to_dict(self):
        return {'schema_version':self.schema_version,'player_scope':self.player_scope,'amount':self.amount}

    @classmethod
    def from_dict(cls,value):
        if cls is FixedHandSizeAdjustmentSpec:
            native = _generated_decode("decode_fixed_hand_size_adjustment_spec", value)
            if native is not None:
                return cls(**native)
        if not isinstance(value,Mapping) or set(value)!={'schema_version','player_scope','amount'}:
            raise MaximumHandSizeError('Hand-size adjustment fields are incomplete or unknown')
        return cls(value['player_scope'],value['amount'],value['schema_version'])


@dataclass(frozen=True, slots=True)
class FixedHandSizeSettingSpec:
    amount: int
    schema_version: int = 1
    player_scope: str = "controller"

    def __post_init__(self) -> None:
        expected = {1: "controller", 2: "linked_opponent"}
        if (type(self.schema_version) is not int or self.schema_version not in expected
                or type(self.player_scope) is not str or self.player_scope != expected[self.schema_version]
                or type(self.amount) is not int or self.amount < 0):
            raise MaximumHandSizeError("Hand-size settings require a fixed nonnegative maximum and owned player scope")

    def to_dict(self) -> dict[str, int | str]:
        result = {"schema_version": self.schema_version, "amount": self.amount}
        if self.schema_version == 2:
            result["player_scope"] = self.player_scope
        return result

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> FixedHandSizeSettingSpec:
        expected = {"schema_version", "amount"}
        if isinstance(value, Mapping) and value.get("schema_version") == 2:
            expected.add("player_scope")
        if not isinstance(value, Mapping) or set(value) != expected:
            raise MaximumHandSizeError("Hand-size setting fields are incomplete or unknown")
        return cls(amount=value["amount"], schema_version=value["schema_version"],
                   player_scope=value.get("player_scope", "controller"))


def fixed_hand_size_setting_descriptor(spec: FixedHandSizeSettingSpec) -> dict[str, Any]:
    return {"handler_id": HAND_SIZE_SETTING_HANDLER_ID, "schema_version": 1,
            "event": "characteristics.evaluate", "spec": spec.to_dict()}


def fixed_hand_size_adjustment_descriptor(spec):
    if not isinstance(spec,FixedHandSizeAdjustmentSpec):
        raise MaximumHandSizeError('Hand-size component requires its typed adjustment')
    return {'handler_id':HAND_SIZE_ADJUSTMENT_HANDLER_ID,'schema_version':1,
        'event':'characteristics.evaluate','spec':spec.to_dict()}


def no_maximum_hand_size_handler_descriptor(
    spec: NoMaximumHandSizeSpec = NoMaximumHandSizeSpec(),
) -> dict[str, Any]:
    if not isinstance(spec, NoMaximumHandSizeSpec):
        raise MaximumHandSizeError("No-maximum-hand-size components require their typed player scope")
    return {
        "handler_id": NO_MAXIMUM_HAND_SIZE_HANDLER_ID,
        "schema_version": 1,
        "event": "characteristics.evaluate",
        "spec": spec.to_dict(),
    }


class MaximumHandSizeHost(Protocol):
    state: Any
    semantics: Any

    def _effective_ability_fragments(self, card: Any) -> tuple[Any, ...]: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...


_HAND_SIZE_SPECS = {
    NO_MAXIMUM_HAND_SIZE_HANDLER_ID: NoMaximumHandSizeSpec,
    HAND_SIZE_SETTING_HANDLER_ID: FixedHandSizeSettingSpec,
    HAND_SIZE_ADJUSTMENT_HANDLER_ID: FixedHandSizeAdjustmentSpec,
}

_GAME_RULE_EFFECT_SPEC_TYPES = {
    "hand_size_no_max": NoMaximumHandSizeSpec,
    "hand_size_setting": FixedHandSizeSettingSpec,
    "hand_size_adjustment": FixedHandSizeAdjustmentSpec,
    "player_restriction": StaticPlayerRestrictionSpec,
    "player_turn_rule": ResolvedAllPlayerTurnRule,
    "cast_restriction": ResolvedCastRestriction,
    "next_turn_sorcery_timing": ResolvedNextTurnSorceryTiming,
    "next_turn_attack_restriction": ResolvedNextTurnAttackRestriction,
    "directional_attack_restriction": ResolvedDirectionalAttackRestriction,
    "counter_bound_attack_restriction": ResolvedCounterBoundAttackRestriction,
    "protected_attack_payment": ResolvedProtectedAttackPayment,
    "toughness_assignment_rule": ResolvedToughnessAssignmentRule,
    "as_unblocked_rule": AsUnblockedAssignmentRule,
    "block_capacity_rule": ResolvedBlockCapacityRule,
    "library_search_prohibition": ResolvedLibrarySearchProhibition,
    "life_gain_prohibition": ResolvedLifeGainProhibition,
    "damage_prevention_prohibition": ResolvedDamagePreventionProhibition,
    "activation_prohibition": ResolvedActivationProhibition,
    "sacrifice_prohibition": ResolvedSacrificeProhibition,
    "source_untap_restraint": ResolvedSourceUntapRestraint,
    "source_block_pair": ResolvedSourceBlockPair,
    "turn_match_outcome_protection": ResolvedTurnMatchOutcomeProtection,
    "chosen_attack_turn": ResolvedChosenAttackTurn,
    "resolution_declaration_rule": ResolutionDeclarationRuleEffect,
}

_JOURNAL_GAME_RULE_KINDS = (
    (ResolvedAllPlayerTurnRule, "player_turn_rule"),
    (ResolvedCastRestriction, "cast_restriction"),
    (ResolvedNextTurnSorceryTiming, "next_turn_sorcery_timing"),
    (ResolvedNextTurnAttackRestriction, "next_turn_attack_restriction"),
    (ResolvedDirectionalAttackRestriction, "directional_attack_restriction"),
    (ResolvedCounterBoundAttackRestriction, "counter_bound_attack_restriction"),
    (ResolvedProtectedAttackPayment, "protected_attack_payment"),
    (ResolvedToughnessAssignmentRule, "toughness_assignment_rule"),
    (AsUnblockedAssignmentRule, "as_unblocked_rule"),
    (ResolvedBlockCapacityRule, "block_capacity_rule"),
    (ResolvedLibrarySearchProhibition, "library_search_prohibition"),
    (ResolvedLifeGainProhibition, "life_gain_prohibition"),
    (ResolvedDamagePreventionProhibition, "damage_prevention_prohibition"),
    (ResolvedActivationProhibition, "activation_prohibition"),
    (ResolvedSacrificeProhibition, "sacrifice_prohibition"),
    (ResolvedSourceUntapRestraint, "source_untap_restraint"),
    (ResolvedSourceBlockPair, "source_block_pair"),
    (ResolvedTurnMatchOutcomeProtection, "turn_match_outcome_protection"),
    (ResolvedChosenAttackTurn, "chosen_attack_turn"),
    (ResolutionDeclarationRuleEffect, "resolution_declaration_rule"),
)


def _hand_size_rule_kind(spec: Any) -> str:
    if isinstance(spec, NoMaximumHandSizeSpec):
        return "hand_size_no_max"
    if isinstance(spec, FixedHandSizeSettingSpec):
        return "hand_size_setting"
    if isinstance(spec, FixedHandSizeAdjustmentSpec):
        return "hand_size_adjustment"
    raise MaximumHandSizeError("Unsupported hand-size rule spec")


@dataclass(frozen=True, slots=True)
class GameRuleEffectEntry:
    """One timestamped CR 613.11 game-rule-modifying continuous effect entry."""

    kind: str
    timestamp: int
    spec: Any
    order_key: int = 0
    source_id: str | None = None

    def __post_init__(self) -> None:
        if self.kind == "cost_modification":
            raise MaximumHandSizeError(
                "CR 613.11 routes cost modifications through CR 601.2f, not timestamp order"
            )
        expected_type = _GAME_RULE_EFFECT_SPEC_TYPES.get(self.kind)
        if expected_type is None:
            raise MaximumHandSizeError(f"Unsupported CR 613.11 game-rule effect kind: {self.kind!r}")
        if type(self.timestamp) is not int or self.timestamp < 0:
            raise MaximumHandSizeError("CR 613.11 timestamps must be nonnegative integers")
        if type(self.order_key) is not int or self.order_key < 0:
            raise MaximumHandSizeError("CR 613.11 order keys must be nonnegative integers")
        if not isinstance(self.spec, expected_type):
            raise MaximumHandSizeError(
                f"CR 613.11 entry kind {self.kind!r} requires {expected_type.__name__}"
            )
        if self.source_id is not None and (type(self.source_id) is not str or not self.source_id):
            raise MaximumHandSizeError("CR 613.11 source_id must be a non-empty string when provided")
        spec_timestamp = getattr(self.spec, "timestamp", None)
        if spec_timestamp is not None and spec_timestamp != self.timestamp:
            raise MaximumHandSizeError(
                f"CR 613.11 entry timestamp {self.timestamp} must match {expected_type.__name__}.timestamp {spec_timestamp}"
            )
        spec_source_id = getattr(self.spec, "source_id", None)
        if self.source_id is not None and spec_source_id is not None and spec_source_id != self.source_id:
            raise MaximumHandSizeError(
                f"CR 613.11 entry source_id {self.source_id!r} must match {expected_type.__name__}.source_id {spec_source_id!r}"
            )


def game_rule_entry_from_effect(effect: Any, *, order_key: int = 0) -> GameRuleEffectEntry | None:
    """Adapt one typed journal game-rule continuous effect into a CR 613.11 entry.

    Returns ``None`` for non-game-rule journal records. Cost modifications fail
    closed because CR 613.11 routes them through CR 601.2f instead of timestamp order.
    """
    if type(order_key) is not int or order_key < 0:
        raise MaximumHandSizeError("CR 613.11 order keys must be nonnegative integers")
    if isinstance(effect, ResolvedNextSpellCostReduction):
        raise MaximumHandSizeError(
            "CR 613.11 routes cost modifications through CR 601.2f, not timestamp order"
        )
    if isinstance(effect, ResolvedNoMaximumHandSize):
        return GameRuleEffectEntry(
            kind="hand_size_no_max",
            timestamp=effect.timestamp,
            spec=NoMaximumHandSizeSpec(),
            order_key=order_key,
            source_id=effect.source_id,
        )
    for spec_type, kind in _JOURNAL_GAME_RULE_KINDS:
        if isinstance(effect, spec_type):
            return GameRuleEffectEntry(
                kind=kind,
                timestamp=effect.timestamp,
                spec=effect,
                order_key=order_key,
                source_id=effect.source_id,
            )
    return None


def collect_game_rule_effects(effects, *, static_entries=()) -> tuple[GameRuleEffectEntry, ...]:
    """Collect journal and static CR 613.11 entries in deterministic timestamp order.

    Cost-modification journal records are skipped because CR 613.11 routes them
    through CR 601.2f rather than timestamp order.
    """
    entries: list[GameRuleEffectEntry] = []
    for index, effect in enumerate(effects):
        if isinstance(effect, ResolvedNextSpellCostReduction):
            continue
        entry = game_rule_entry_from_effect(effect, order_key=index)
        if entry is not None:
            entries.append(entry)
    entries.extend(static_entries)
    return order_game_rule_effects(entries)


def order_game_rule_effects(entries) -> tuple[GameRuleEffectEntry, ...]:
    """Order CR 613.11 game-rule effects in strict timestamp (then order_key) order."""
    validated = []
    for entry in entries:
        if not isinstance(entry, GameRuleEffectEntry):
            raise MaximumHandSizeError("CR 613.11 queue accepts only GameRuleEffectEntry values")
        validated.append(entry)
    return tuple(sorted(validated, key=lambda entry: (entry.timestamp, entry.order_key)))


def apply_hand_size_queue(base: int, entries) -> int | None:
    """Apply hand-size entries from a timestamped CR 613.11 queue to a base maximum."""
    if type(base) is not int or base < 0:
        raise MaximumHandSizeError("Maximum hand size must be a nonnegative integer")
    value: int | None = base
    for entry in order_game_rule_effects(entries):
        spec = entry.spec
        if entry.kind == "hand_size_no_max":
            value = None
        elif entry.kind == "hand_size_setting":
            value = spec.amount
        elif entry.kind == "hand_size_adjustment" and value is not None:
            value += spec.amount
    return None if value is None else max(0, value)


def _hand_size_rule_applies(host, spec, source, seat: str) -> bool:
    source_controller = source.controller
    if isinstance(spec, FixedHandSizeSettingSpec) and spec.player_scope == "linked_opponent":
        return current_linked_entry_opponent(host, source) == seat
    if isinstance(spec, NoMaximumHandSizeSpec):
        return spec.player_scope == "all_players" or source_controller == seat
    if isinstance(spec, FixedHandSizeAdjustmentSpec):
        return (source_controller == seat) == (spec.player_scope == "controller")
    return source_controller == seat


@characteristic_read_method
def _current_hand_size_rules(host: MaximumHandSizeHost, seat: str):
    journal = tuple(host.state.continuous_effects or ())
    rows = [
        (entry.timestamp, entry.spec)
        for entry in collect_game_rule_effects(journal)
        if entry.kind == "hand_size_no_max"
        and entry.order_key < len(journal)
        and isinstance((raw := journal[entry.order_key]), ResolvedNoMaximumHandSize)
        and raw.controller == seat
    ]
    for source in host.state.cards.values():
        if source.zone != "battlefield" or source.phased_out:
            continue
        fragments = host._effective_ability_fragments(source)
        components = [fragment for fragment in fragments if isinstance(fragment, StaticComponentSpec)]
        copies = {}
        for key, timestamp in copied_static_component_instances(fragments, (fragment.semantic_key for fragment in components)):
            copies.setdefault(key, []).append(timestamp)
        local_rules = []
        for fragment in components:
            program = host.semantics.get(fragment.semantic_key)
            if program is None:
                continue
            handlers = [(spec_type, item["spec"]) for item in program.handlers
                        if (spec_type := _HAND_SIZE_SPECS.get(item.get("handler_id"))) is not None]
            if not handlers or not host.semantic_program_is_current_trusted(program):
                continue
            timestamps = copies.get(fragment.semantic_key)
            copied_at = timestamps.pop(0) if timestamps and fragment.schema_version == 1 else None
            created = max(fragment.grant_timestamp or 0, copied_at or 0)
            for spec_type, value in handlers:
                spec = spec_type.from_dict(value)
                if _hand_size_rule_applies(host, spec, source, seat):
                    local_rules.append((created, spec))
        # Renewing a host advances older grants together. Preserve their
        # original relative order inside that tie, including copied grants.
        for created, spec in sorted(local_rules, key=lambda row: row[0]):
            rows.append((max(source.zone_timestamp, created), spec))
    return tuple(rows)


def controller_has_no_maximum_hand_size(host: MaximumHandSizeHost, seat: str, rules=None) -> bool:
    """Query current unbounded permissions that apply to the requested player."""

    current = _current_hand_size_rules(host, seat) if rules is None else rules
    return any(isinstance(spec, NoMaximumHandSizeSpec) for _, spec in current)


def current_hand_size_adjustments(host: MaximumHandSizeHost, seat: str, rules=None) -> tuple[int, ...]:
    current = _current_hand_size_rules(host, seat) if rules is None else rules
    return tuple(spec.amount for _, spec in current if isinstance(spec, FixedHandSizeAdjustmentSpec))


def effective_maximum_hand_size(host: MaximumHandSizeHost, seat: str) -> int | None:
    rules = _current_hand_size_rules(host, seat)
    has_setting = any(isinstance(spec, FixedHandSizeSettingSpec) for _, spec in rules)
    if not has_setting and controller_has_no_maximum_hand_size(host, seat, rules):
        return None
    value = host.state.players[seat].max_hand_size
    if type(value) is not int or value < 0:
        raise MaximumHandSizeError("Maximum hand size must be a nonnegative integer")

    adjustment = getattr(type(host), "_scheme_hand_adjustment", None)
    if adjustment is not None:
        value += adjustment(host, seat)

    queue = tuple(
        GameRuleEffectEntry(
            kind=_hand_size_rule_kind(spec),
            timestamp=timestamp,
            spec=spec,
            order_key=index,
        )
        for index, (timestamp, spec) in enumerate(rules)
    )
    return apply_hand_size_queue(value, queue)


def linked_maximum_runtime_dependencies(program) -> tuple[str, ...]:
    from .entry_designations import ENTRY_DESIGNATION_CAPABILITY, LINKED_OPPONENT_MAXIMUM_TEMPLATE

    linked = [descriptor for descriptor in program.handlers
              if descriptor.get("handler_id") == HAND_SIZE_SETTING_HANDLER_ID
              and FixedHandSizeSettingSpec.from_dict(descriptor.get("spec")).player_scope == "linked_opponent"]
    if not linked and program.provenance.get("template_id") != LINKED_OPPONENT_MAXIMUM_TEMPLATE:
        return ()
    if (program.provenance.get("template_id") != LINKED_OPPONENT_MAXIMUM_TEMPLATE
            or (program.event, program.active_zone) != ("characteristics.evaluate", "battlefield")
            or len(linked) != 1 or len(program.handlers) != 1 or linked[0]["spec"]["amount"] != 4
            or program.target_schema is not None or program.cost_schema is not None or program.effects):
        raise MaximumHandSizeError("A chosen-player maximum requires its exact linked static program")
    return (ENTRY_DESIGNATION_CAPABILITY, HAND_SIZE_ADJUSTMENT_CAPABILITY_ID)


def _collect_game_rule_effects_dispatch(effects):
    return collect_game_rule_effects(effects)


register_game_rule_effect_collector(_collect_game_rule_effects_dispatch)


__all__ = [
    "HAND_SIZE_ADJUSTMENT_CAPABILITY_ID",
    "HAND_SIZE_SETTING_HANDLER_ID",
    "HAND_SIZE_SETTING_TEMPLATE_ID",
    "FixedHandSizeSettingSpec",
    "fixed_hand_size_setting_descriptor",
    "HAND_SIZE_ADJUSTMENT_HANDLER_ID",
    "HAND_SIZE_ADJUSTMENT_TEMPLATE_ID",
    "FixedHandSizeAdjustmentSpec",
    "current_hand_size_adjustments",
    "fixed_hand_size_adjustment_descriptor",
    "NO_MAXIMUM_HAND_SIZE_CAPABILITY_ID",
    "NO_MAXIMUM_HAND_SIZE_HANDLER_ID",
    "NO_MAXIMUM_HAND_SIZE_TEMPLATE_ID",
    "GLOBAL_NO_MAXIMUM_HAND_SIZE_TEMPLATE_ID",
    "GameRuleEffectEntry",
    "MaximumHandSizeError",
    "MaximumHandSizeHost",
    "NoMaximumHandSizeSpec",
    "apply_hand_size_queue",
    "collect_game_rule_effects",
    "controller_has_no_maximum_hand_size",
    "effective_maximum_hand_size",
    "game_rule_entry_from_effect",
    "no_maximum_hand_size_handler_descriptor",
    "order_game_rule_effects",
]
