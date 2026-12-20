"""Shared typed owner for the 5-card Khans/Dragons Siege designation cycle.

All five Tarkir Siege enchantments share the same intrinsic battlefield-entry
replacement designation (`EntryDesignationKind.KHANS_DRAGONS_FACTION`, stored
under `source_annotation.chosen_faction`) and both public designation
capabilities (`zone.entry.public_designation`, `zone.entry.faction_designation`).

`Outpost Siege` is already lowered end-to-end by
`quorune.rules.khans_dragons_faction` / `_quorune_rules_native`; this module
delegates `Outpost Siege` directly to `khans_dragons_branch` and
`khans_dragons_runtime_dependencies` so there is zero drift between the
existing native owner and the full 5-card cycle spec.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from typing import Literal

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..entry_designations import (
    ENTRY_DESIGNATION_CAPABILITY,
    ENTRY_DESIGNATION_HANDLER_ID,
    ENTRY_FACTION_CAPABILITY,
    KHANS_DRAGONS_FACTIONS,
    EntryDesignationKind,
    validate_designation,
)
from ..replacement.immutable import thaw_value
from ..util import stable_json
from .faction_trigger_model import FACTION_CONDITION_FIELD
from .khans_dragons_faction import (
    FACTION_COVERAGE,
    khans_dragons_branch,
    khans_dragons_runtime_dependencies,
)


SIEGE_ENTRY_LINE = "as this enchantment enters, choose khans or dragons."
SIEGE_ENTRY_TEMPLATE = "intrinsic-entry-faction-v1"
SIEGE_ENTRY_CAPABILITIES = (ENTRY_DESIGNATION_CAPABILITY, ENTRY_FACTION_CAPABILITY)
SIEGE_CYCLE_NAMES = (
    "Citadel Siege",
    "Frontier Siege",
    "Monastery Siege",
    "Outpost Siege",
    "Palace Siege",
)

_COMMON_TRIGGER_DEPS = (
    ENTRY_DESIGNATION_CAPABILITY,
    ENTRY_FACTION_CAPABILITY,
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)


def _normalize_line(line: str) -> str:
    return " ".join(line.casefold().split())


def _faction_clause(faction: Literal["Khans", "Dragons"]) -> dict[str, str]:
    validate_siege_faction_choice(faction)
    return {"field": FACTION_CONDITION_FIELD, "op": "eq", "value": faction}


def validate_siege_faction_choice(value: object) -> str:
    """Validate a submitted faction value strictly against Khans or Dragons."""
    return validate_designation(EntryDesignationKind.KHANS_DRAGONS_FACTION, value)


def siege_entry_descriptor() -> dict[str, object]:
    """Canonical intrinsic entry replacement handler descriptor shared by all 5 Sieges."""
    return {
        "handler_id": ENTRY_DESIGNATION_HANDLER_ID,
        "schema_version": 1,
        "event": "zone.change",
        "designation": EntryDesignationKind.KHANS_DRAGONS_FACTION.value,
    }


def siege_entry_annotation_state(annotations: Mapping[str, object], *, zone: str) -> str | None:
    """Return the active Khans/Dragons designation only while on the battlefield.

    Per CR 400.7, a designation chosen as a permanent enters the battlefield
    applies only to that battlefield incarnation and never leaks from hidden
    or non-battlefield zones.
    """
    if zone != "battlefield":
        return None
    raw = annotations.get(EntryDesignationKind.KHANS_DRAGONS_FACTION.annotation)
    if raw is None:
        return None
    return validate_siege_faction_choice(raw)


def siege_decision_privacy_projection(
    *,
    actor: str,
    viewer: str,
    chosen_faction: str | None = None,
    zone: str = "stack",
    options: tuple[str, ...] = KHANS_DRAGONS_FACTIONS,
) -> dict[str, object]:
    """Project the entry decision and committed public designation for a viewer.

    While the replacement choice is pending, only the controller (`actor`)
    receives the decision packet. Once committed on the battlefield, the
    chosen faction is public information visible to all seats.
    """
    committed = None
    if chosen_faction is not None and zone == "battlefield":
        committed = validate_siege_faction_choice(chosen_faction)
    pending = None
    if committed is None and viewer == actor:
        pending = {
            "kind": "replacement.order",
            "actor": actor,
            "options": list(options),
        }
    return {
        "viewer": viewer,
        "decision": pending,
        "public_chosen_faction": committed,
    }


@dataclass(frozen=True, slots=True)
class SiegeBranchSpec:
    """Closed typed specification for one Khans or Dragons branch on a Siege."""

    card_name: str
    faction: Literal["Khans", "Dragons"]
    ability_kind: Literal["triggered_ability", "static_ability"]
    event: str
    template_id: str
    active_zone: str
    event_condition: dict[str, object] | None
    effects: tuple[dict[str, object], ...]
    target_schema: dict[str, object] | None
    handlers: tuple[dict[str, object], ...]
    mechanics: tuple[str, ...]
    capability_dependencies: tuple[str, ...]
    printed_line: str
    optional: bool = False

    def __post_init__(self) -> None:
        validate_siege_faction_choice(self.faction)
        if self.ability_kind not in {"triggered_ability", "static_ability"}:
            raise ValueError(f"Unsupported Siege ability kind: {self.ability_kind!r}")
        if self.active_zone != "battlefield":
            raise ValueError("Siege branches are active only on the battlefield")
        if self.ability_kind == "triggered_ability":
            if not self.effects:
                raise ValueError("Triggered Siege branches require at least one typed effect")
            if self.event_condition is None:
                raise ValueError("Triggered Siege branches require a faction-gated condition")
            if not _mentions_khans_dragons_condition(self.event_condition):
                raise ValueError("Triggered Siege condition must bind source_annotation.chosen_faction")
        else:
            if not self.handlers:
                raise ValueError("Static Siege branches require a typed handler descriptor")
        object.__setattr__(self, "printed_line", _normalize_line(self.printed_line))

    def canonical_dict(self) -> dict[str, object]:
        return {
            "card_name": self.card_name,
            "faction": self.faction,
            "ability_kind": self.ability_kind,
            "event": self.event,
            "template_id": self.template_id,
            "active_zone": self.active_zone,
            "event_condition": self.event_condition,
            "effects": list(self.effects),
            "target_schema": self.target_schema,
            "handlers": list(self.handlers),
            "mechanics": list(self.mechanics),
            "capability_dependencies": list(self.capability_dependencies),
            "printed_line": self.printed_line,
            "optional": self.optional,
        }


@dataclass(frozen=True, slots=True)
class SiegeCardSpec:
    """Closed typed specification for one enchantment in the 5-card Siege cycle."""

    card_name: str
    mana_cost: str
    type_line: str
    khans: SiegeBranchSpec
    dragons: SiegeBranchSpec
    implemented_in_native: bool = False
    entry_line: str = SIEGE_ENTRY_LINE

    def __post_init__(self) -> None:
        if self.khans.faction != "Khans" or self.dragons.faction != "Dragons":
            raise ValueError("Siege cards must pair a Khans branch with a Dragons branch")
        if self.khans.card_name != self.card_name or self.dragons.card_name != self.card_name:
            raise ValueError("Both branches must belong to the enclosing Siege card")
        object.__setattr__(self, "entry_line", _normalize_line(self.entry_line))

    def branch(self, faction: str) -> SiegeBranchSpec:
        choice = validate_siege_faction_choice(faction)
        return self.khans if choice == "Khans" else self.dragons

    def entry_descriptor(self) -> dict[str, object]:
        return siege_entry_descriptor()

    def entry_dependencies(self) -> tuple[str, ...]:
        return SIEGE_ENTRY_CAPABILITIES

    def expected_lines(self) -> tuple[str, str, str]:
        return (self.entry_line, self.khans.printed_line, self.dragons.printed_line)

    def matches_oracle_text(self, oracle_text: str) -> bool:
        lines = parse_siege_oracle_lines(oracle_text)
        return lines == self.expected_lines()

    def all_capabilities(self) -> tuple[str, ...]:
        return tuple(
            sorted(
                {
                    *SIEGE_ENTRY_CAPABILITIES,
                    *self.khans.capability_dependencies,
                    *self.dragons.capability_dependencies,
                }
            )
        )


def parse_siege_oracle_lines(oracle_text: str) -> tuple[str, ...]:
    """Normalize non-empty printed Oracle lines for strict Siege matching."""
    if type(oracle_text) is not str:
        return ()
    return tuple(
        _normalize_line(line)
        for line in oracle_text.splitlines()
        if line.strip()
    )


def _mentions_khans_dragons_condition(value: object) -> bool:
    if isinstance(value, Mapping):
        return (
            value.get("field") == FACTION_CONDITION_FIELD
            and value.get("value") in KHANS_DRAGONS_FACTIONS
            or any(_mentions_khans_dragons_condition(child) for child in value.values())
        )
    return isinstance(value, (tuple, list)) and any(
        _mentions_khans_dragons_condition(child) for child in value
    )


def _build_outpost_siege() -> SiegeCardSpec:
    khans_event, khans_tpl, khans_cond, khans_eff, khans_tgt, khans_mech, khans_caps = khans_dragons_branch("Khans")
    drag_event, drag_tpl, drag_cond, drag_eff, drag_tgt, drag_mech, drag_caps = khans_dragons_branch("Dragons")
    return SiegeCardSpec(
        card_name="Outpost Siege",
        mana_cost="{3}{R}",
        type_line="Enchantment",
        implemented_in_native=True,
        khans=SiegeBranchSpec(
            card_name="Outpost Siege",
            faction="Khans",
            ability_kind="triggered_ability",
            event=khans_event,
            template_id=khans_tpl,
            active_zone="battlefield",
            event_condition=khans_cond,
            effects=khans_eff,
            target_schema=khans_tgt,
            handlers=(),
            mechanics=khans_mech,
            capability_dependencies=khans_caps,
            printed_line=(
                "• Khans — At the beginning of your upkeep, exile the top card of your library. "
                "Until end of turn, you may play that card."
            ),
        ),
        dragons=SiegeBranchSpec(
            card_name="Outpost Siege",
            faction="Dragons",
            ability_kind="triggered_ability",
            event=drag_event,
            template_id=drag_tpl,
            active_zone="battlefield",
            event_condition=drag_cond,
            effects=drag_eff,
            target_schema=drag_tgt,
            handlers=(),
            mechanics=drag_mech,
            capability_dependencies=drag_caps,
            printed_line=(
                "• Dragons — Whenever a creature you control leaves the battlefield, "
                "this enchantment deals 1 damage to any target."
            ),
        ),
    )


def _build_citadel_siege() -> SiegeCardSpec:
    return SiegeCardSpec(
        card_name="Citadel Siege",
        mana_cost="{2}{W}{W}",
        type_line="Enchantment",
        khans=SiegeBranchSpec(
            card_name="Citadel Siege",
            faction="Khans",
            ability_kind="triggered_ability",
            event="step.begin",
            template_id="fixed-typed-effect-step-trigger-v1",
            active_zone="battlefield",
            event_condition={
                "all": [
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "step", "op": "eq", "value": "beginning_of_combat"},
                    _faction_clause("Khans"),
                ]
            },
            effects=(
                {
                    "op": "put_counters",
                    "target": "$target.0",
                    "counter_type": "+1/+1",
                    "amount": 2,
                },
            ),
            target_schema={
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_all": ["creature"],
                "controller_relation": "controller",
                "count": 1,
            },
            handlers=(),
            mechanics=("cr-603-handling-triggered-abilities", "cr-122-counters", "cr-115-targets"),
            capability_dependencies=(
                *_COMMON_TRIGGER_DEPS,
                "counter.producer.fixed_effect",
                "target.revalidate_resolution",
            ),
            printed_line=(
                "• Khans — At the beginning of combat on your turn, "
                "put two +1/+1 counters on target creature you control."
            ),
        ),
        dragons=SiegeBranchSpec(
            card_name="Citadel Siege",
            faction="Dragons",
            ability_kind="triggered_ability",
            event="step.begin",
            template_id="fixed-typed-effect-step-trigger-v1",
            active_zone="battlefield",
            event_condition={
                "all": [
                    {"field": "player", "op": "neq", "value": "$source.controller"},
                    {"field": "step", "op": "eq", "value": "beginning_of_combat"},
                    _faction_clause("Dragons"),
                ]
            },
            effects=(
                {
                    "op": "tap_permanent",
                    "target": "$target.0",
                },
            ),
            target_schema={
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_all": ["creature"],
                "controller_relation": "active_player",
                "count": 1,
            },
            handlers=(),
            mechanics=("cr-603-handling-triggered-abilities", "cr-701-21-tap", "cr-115-targets"),
            capability_dependencies=(
                *_COMMON_TRIGGER_DEPS,
                "permanent.tap.effect",
                "target.revalidate_resolution",
            ),
            printed_line=(
                "• Dragons — At the beginning of combat on each opponent's turn, "
                "tap target creature that player controls."
            ),
        ),
    )


def _build_frontier_siege() -> SiegeCardSpec:
    return SiegeCardSpec(
        card_name="Frontier Siege",
        mana_cost="{3}{G}",
        type_line="Enchantment",
        khans=SiegeBranchSpec(
            card_name="Frontier Siege",
            faction="Khans",
            ability_kind="triggered_ability",
            event="phase.begin",
            template_id="fixed-typed-effect-phase-trigger-v1",
            active_zone="battlefield",
            event_condition={
                "all": [
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "phase", "op": "in", "value": ["precombat_main", "postcombat_main"]},
                    _faction_clause("Khans"),
                ]
            },
            effects=(
                {
                    "op": "add_mana",
                    "player": "$controller",
                    "mana": {"G": 2},
                },
            ),
            target_schema=None,
            handlers=(),
            mechanics=("cr-603-handling-triggered-abilities", "cr-106-mana"),
            capability_dependencies=(
                *_COMMON_TRIGGER_DEPS,
                "mana.production.fixed_resolution",
            ),
            printed_line=(
                "• Khans — At the beginning of each of your main phases, add {G}{G}."
            ),
        ),
        dragons=SiegeBranchSpec(
            card_name="Frontier Siege",
            faction="Dragons",
            ability_kind="triggered_ability",
            event="permanent.enter",
            template_id="fixed-typed-effect-public-zone-trigger-v1",
            active_zone="battlefield",
            event_condition={
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "keywords", "op": "contains_any", "value": ["flying"]},
                    _faction_clause("Dragons"),
                ]
            },
            effects=(
                {
                    "op": "optional_fight",
                    "attacker": "$event.object_id",
                    "defender": "$target.0",
                },
            ),
            target_schema={
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_all": ["creature"],
                "controller_relation": "opponent",
                "count": 1,
            },
            handlers=(),
            mechanics=(
                "cr-603-handling-triggered-abilities",
                "trigger-event-normalized-zone-change",
                "cr-701-12-fight",
                "cr-115-targets",
            ),
            capability_dependencies=(
                *_COMMON_TRIGGER_DEPS,
                "trigger.event.normalized_zone_change",
                "trigger.event.qualified_zone_change",
                "target.revalidate_resolution",
            ),
            printed_line=(
                "• Dragons — Whenever a creature you control with flying enters, "
                "you may have it fight target creature you don't control."
            ),
            optional=True,
        ),
    )


def _build_monastery_siege() -> SiegeCardSpec:
    return SiegeCardSpec(
        card_name="Monastery Siege",
        mana_cost="{2}{U}",
        type_line="Enchantment",
        khans=SiegeBranchSpec(
            card_name="Monastery Siege",
            faction="Khans",
            ability_kind="triggered_ability",
            event="step.begin",
            template_id="fixed-typed-effect-step-trigger-v1",
            active_zone="battlefield",
            event_condition={
                "all": [
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "step", "op": "eq", "value": "draw"},
                    _faction_clause("Khans"),
                ]
            },
            effects=(
                {"op": "draw", "player": "$controller", "count": 1, "private": True},
                {"op": "discard", "player": "$controller", "count": 1},
            ),
            target_schema=None,
            handlers=(),
            mechanics=("cr-603-handling-triggered-abilities", "cr-121-drawing-a-card", "cr-701-8-discard"),
            capability_dependencies=(
                *_COMMON_TRIGGER_DEPS,
                "zone.draw.library_to_hand",
                "choice.affected_player.fixed_discard",
            ),
            printed_line=(
                "• Khans — At the beginning of your draw step, "
                "draw an additional card, then discard a card."
            ),
        ),
        dragons=SiegeBranchSpec(
            card_name="Monastery Siege",
            faction="Dragons",
            ability_kind="static_ability",
            event="continuous",
            template_id="static-opponent-targeting-spell-tax-v1",
            active_zone="battlefield",
            event_condition=None,
            effects=(),
            target_schema=None,
            handlers=(
                {
                    "handler_id": "continuous.casting.opponent-targeting-tax.v1",
                    "schema_version": 1,
                    "event": "continuous",
                    "required_faction": "Dragons",
                    "cost_increase": {"generic": 2},
                    "target_scope": "controller_or_controlled_permanent",
                    "caster_relation": "opponent",
                },
            ),
            mechanics=("cr-601-2f-total-cost", "cr-604-static-abilities"),
            capability_dependencies=(
                ENTRY_DESIGNATION_CAPABILITY,
                ENTRY_FACTION_CAPABILITY,
            ),
            printed_line=(
                "• Dragons — Spells your opponents cast that target you or "
                "a permanent you control cost {2} more to cast."
            ),
        ),
    )


def _build_palace_siege() -> SiegeCardSpec:
    return SiegeCardSpec(
        card_name="Palace Siege",
        mana_cost="{3}{B}{B}",
        type_line="Enchantment",
        khans=SiegeBranchSpec(
            card_name="Palace Siege",
            faction="Khans",
            ability_kind="triggered_ability",
            event="step.begin",
            template_id="fixed-typed-effect-step-trigger-v1",
            active_zone="battlefield",
            event_condition={
                "all": [
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "step", "op": "eq", "value": "upkeep"},
                    _faction_clause("Khans"),
                ]
            },
            effects=(
                {
                    "op": "return_to_hand",
                    "target": "$target.0",
                    "from_zone": "graveyard",
                    "to_zone": "hand",
                },
            ),
            target_schema={
                "zones": ["graveyard"],
                "categories": ["card"],
                "types_all": ["creature"],
                "owner_relation": "controller",
                "count": 1,
            },
            handlers=(),
            mechanics=("cr-603-handling-triggered-abilities", "cr-115-targets"),
            capability_dependencies=(
                *_COMMON_TRIGGER_DEPS,
                "card.return.own_graveyard_to_owner_hand",
                "target.revalidate_resolution",
            ),
            printed_line=(
                "• Khans — At the beginning of your upkeep, "
                "return target creature card from your graveyard to your hand."
            ),
        ),
        dragons=SiegeBranchSpec(
            card_name="Palace Siege",
            faction="Dragons",
            ability_kind="triggered_ability",
            event="step.begin",
            template_id="fixed-typed-effect-step-trigger-v1",
            active_zone="battlefield",
            event_condition={
                "all": [
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "step", "op": "eq", "value": "upkeep"},
                    _faction_clause("Dragons"),
                ]
            },
            effects=(
                {"op": "lose_life", "player": "$opponents", "amount": 2},
                {"op": "gain_life", "player": "$controller", "amount": 2},
            ),
            target_schema=None,
            handlers=(),
            mechanics=("cr-603-handling-triggered-abilities", "cr-119-life"),
            capability_dependencies=(
                *_COMMON_TRIGGER_DEPS,
                "life.gain.fixed_public_scope",
            ),
            printed_line=(
                "• Dragons — At the beginning of your upkeep, "
                "each opponent loses 2 life and you gain 2 life."
            ),
        ),
    )


SIEGE_CYCLE: dict[str, SiegeCardSpec] = {
    spec.card_name: spec
    for spec in (
        _build_citadel_siege(),
        _build_frontier_siege(),
        _build_monastery_siege(),
        _build_outpost_siege(),
        _build_palace_siege(),
    )
}


def match_siege_card(name: str, oracle_text: str) -> SiegeCardSpec | None:
    """Strictly match a card name and printed Oracle text to the 5-card Siege cycle."""
    spec = SIEGE_CYCLE.get(name)
    if spec is None:
        return None
    if not spec.matches_oracle_text(oracle_text):
        return None
    return spec


def _eval_clause(clause: Mapping[str, object], *, controller: str, chosen_faction: str | None, context: Mapping[str, object]) -> bool:
    field = clause["field"]
    op = clause["op"]
    expected = clause["value"]
    if expected == "$source.controller":
        expected = controller
    actual = chosen_faction if field == FACTION_CONDITION_FIELD else context.get(field)
    if op == "eq":
        return actual == expected
    if op == "neq":
        return actual is not None and actual != expected
    if op == "in":
        return actual in expected
    if op == "contains_any":
        if not isinstance(actual, (list, tuple, set, frozenset)):
            return False
        actual_lower = {str(v).casefold() for v in actual}
        return any(str(v).casefold() in actual_lower for v in expected)
    raise ValueError(f"Unsupported Siege condition op: {op!r}")


def siege_branch_condition_matches(
    branch: SiegeBranchSpec,
    *,
    controller: str,
    chosen_faction: str | None,
    event: str,
    context: Mapping[str, object],
    active_zone: str = "battlefield",
) -> bool:
    """Evaluate whether a Siege branch is eligible for an event on the battlefield."""
    if active_zone != "battlefield" or chosen_faction != branch.faction:
        return False
    if event != branch.event:
        return False
    if branch.event_condition is None:
        return True
    clauses = branch.event_condition.get("all", ())
    return all(
        _eval_clause(clause, controller=controller, chosen_faction=chosen_faction, context=context)
        for clause in clauses
    )


def siege_runtime_dependencies(program) -> tuple[str, ...]:
    """Validate and return capability dependencies for any of the 5 Siege branches.

    Delegates Outpost Siege directly to `khans_dragons_runtime_dependencies`.
    Raises `ValueError` if a Siege-tagged program alters its faction gate,
    zone, event, effect, handler, target schema, cost schema, or trigger limit.
    """
    condition = thaw_value(program.event_condition)
    handlers = tuple(thaw_value(h) for h in program.handlers)
    has_khans_dragons = (
        FACTION_COVERAGE in program.coverage
        or _mentions_khans_dragons_condition(condition)
        or any(h.get("required_faction") in KHANS_DRAGONS_FACTIONS for h in handlers if isinstance(h, Mapping))
    )
    if not has_khans_dragons:
        return ()

    # First check native Outpost Siege owner.
    try:
        native_deps = khans_dragons_runtime_dependencies(program)
        if native_deps:
            return native_deps
    except ValueError:
        pass

    if (
        program.active_zone != "battlefield"
        or program.cost_schema is not None
        or program.trigger_limit is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
    ):
        raise ValueError("Siege branches require battlefield scope with no extra cost or trigger limit")

    actual_effects = tuple(thaw_value(e) for e in program.effects)
    actual_targets = thaw_value(program.target_schema)
    for spec in SIEGE_CYCLE.values():
        if spec.implemented_in_native:
            continue
        for branch in (spec.khans, spec.dragons):
            if (
                program.event == branch.event
                and condition == branch.event_condition
                and actual_effects == branch.effects
                and actual_targets == branch.target_schema
                and handlers == branch.handlers
            ):
                return branch.capability_dependencies

    raise ValueError("Khans/Dragons Siege branch requires its exact chosen faction, event, targets, and result")


def siege_cycle_capability_gaps(registry) -> dict[str, object]:
    """Audit all capabilities referenced by the 5-card Siege cycle against a registry."""
    per_card: dict[str, dict[str, object]] = {}
    all_missing: set[str] = set()
    for name in SIEGE_CYCLE_NAMES:
        spec = SIEGE_CYCLE[name]
        caps = spec.all_capabilities()
        missing: list[str] = []
        untrusted: list[str] = []
        for cap in caps:
            try:
                entry = registry.capability(cap)
            except KeyError:
                missing.append(cap)
                continue
            if entry["status"] != "trusted":
                untrusted.append(cap)
        all_missing.update(missing)
        per_card[name] = {
            "implemented_in_native": spec.implemented_in_native,
            "capabilities": list(caps),
            "missing": sorted(missing),
            "untrusted": sorted(untrusted),
        }
    return {
        "cycle": list(SIEGE_CYCLE_NAMES),
        "entry_capabilities": list(SIEGE_ENTRY_CAPABILITIES),
        "missing_capabilities": sorted(all_missing),
        "cards": per_card,
    }


def siege_state_digest(
    spec: SiegeCardSpec,
    *,
    chosen_faction: str,
    controller: str,
    active_zone: str = "battlefield",
    seat_order: tuple[str, ...] = ("A", "B", "C", "D"),
) -> str:
    """Compute a deterministic SHA-256 digest of a Siege designation state."""
    branch = spec.branch(chosen_faction)
    active_branch = branch.canonical_dict() if active_zone == "battlefield" else None
    payload = {
        "card_name": spec.card_name,
        "controller": controller,
        "seat_order": list(seat_order),
        "zone": active_zone,
        "chosen_faction": validate_siege_faction_choice(chosen_faction) if active_zone == "battlefield" else None,
        "active_branch": active_branch,
    }
    return sha256(stable_json(payload).encode("utf-8")).hexdigest()


__all__ = [
    "SIEGE_CYCLE",
    "SIEGE_CYCLE_NAMES",
    "SIEGE_ENTRY_CAPABILITIES",
    "SIEGE_ENTRY_LINE",
    "SIEGE_ENTRY_TEMPLATE",
    "SiegeBranchSpec",
    "SiegeCardSpec",
    "match_siege_card",
    "parse_siege_oracle_lines",
    "siege_branch_condition_matches",
    "siege_cycle_capability_gaps",
    "siege_decision_privacy_projection",
    "siege_entry_annotation_state",
    "siege_entry_descriptor",
    "siege_runtime_dependencies",
    "siege_state_digest",
    "validate_siege_faction_choice",
]
