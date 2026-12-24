"""Unit, compiler-wiring, fail-closed, and ruling tests for **Indulge // Excess**."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
import json
from pathlib import Path
import sys
from typing import Any
import unittest

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from common import registry_without_capability, resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.damage_turn_history import COMBAT_DAMAGE_HISTORY_MARKER
from quorune.entity_models import CardInstance
from quorune.fixed_token_production import TREASURE_TOKEN_CHARACTERISTICS
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.casting.aftermath import (
    AFTERMATH_CAPABILITY,
    aftermath_cast_prohibition_reason,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.indulge_excess import (
    CITIZEN_TOKEN_NAME,
    EXCESS_CAPABILITY,
    EXCESS_FACE_NAME,
    EXCESS_OP,
    EXCESS_STATS_KEY,
    EXCESS_TEMPLATE_ID,
    INDULGE_CAPABILITY,
    INDULGE_DELAY_STATS_KEY,
    INDULGE_EXCESS_INTENT_TYPES,
    INDULGE_EXCESS_NAME,
    INDULGE_EXCESS_OPS,
    INDULGE_FACE_NAME,
    INDULGE_OP,
    INDULGE_TEMPLATE_ID,
    INDULGE_TOKEN_STATS_KEY,
    INDULGE_TRIGGER_OP,
    TREASURE_TOKEN_NAME,
    ExcessTreasureTokensIntent,
    IndulgeCitizenAttackTriggerIntent,
    IndulgeDelayedAttackIntent,
    bind_indulge_excess_effect,
    distinct_creatures_combat_damaged_player_this_turn,
    execute_indulge_excess_intent,
    make_citizen_token_characteristics,
    make_treasure_token_characteristics,
    resolve_indulge_defender_status,
    should_indulge_delay_trigger,
)
from quorune.turn_history_model import TurnHistory, TurnHistoryEvent

REPO_ROOT = TESTS_DIR.parent
FRAGMENT_PATH = TESTS_DIR / "fixtures" / "cap-fragments" / "indulge_excess.json"
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "indulge_excess.json"
RUNTIME_PATH = REPO_ROOT / "quorune" / "semantic_runtime" / "indulge_excess.py"
PROFILE = "commander_review"
INDULGE_EXCESS_ORACLE_ID = "abcb5b99-bf5e-402f-97a2-abb1ab39dd72"


def _registry_with_fragment_caps(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = read_capability_registry_document(
        REPO_ROOT / "quorune" / "rules" / "capability-registry.json"
    )
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = raw["capabilities"]
    entries = caps if isinstance(caps, list) else list(caps.values())
    template = next(c for c in entries if c.get("status") == "trusted")
    existing_ids = {c["id"] for c in entries}
    for cap in frag["capabilities"]:
        promoted = dict(template)
        promoted["id"] = cap["id"]
        promoted["version"] = cap["version"]
        promoted["status"] = "trusted"
        promoted["official_rules"] = list(cap["official_rules"])
        promoted["supported_profiles"] = list(cap["supported_profiles"])
        promoted["dependencies"] = list(cap["dependencies"])
        promoted["implementation_components"] = list(cap["implementation_components"])
        promoted["blockers"] = []
        tests = list(cap["tests"])
        for test_field in (
            "positive_tests",
            "negative_tests",
            "interaction_tests",
            "multiplayer_tests",
            "privacy_tests",
            "replay_tests",
        ):
            promoted[test_field] = tests
        if cap["id"] in existing_ids:
            for idx, entry in enumerate(entries):
                if entry["id"] == cap["id"]:
                    entries[idx] = promoted
                    break
        else:
            entries.append(promoted)
            existing_ids.add(cap["id"])
    raw["capabilities"] = entries
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


@dataclass
class _StubPlayer:
    seat: str
    in_game: bool = True
    zones: dict[str, list[str]] = field(
        default_factory=lambda: {"battlefield": [], "graveyard": [], "hand": [], "exile": [], "library": []}
    )
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class _StubState:
    players: dict[str, _StubPlayer]
    cards: dict[str, Any] = field(default_factory=dict)
    turn_sequence: int = 3
    turn_history: Any = None
    next_token_id: int = 1


@dataclass
class _StubDelayedTrigger:
    trigger_id: str
    ref: str
    controller: str
    label: str
    event_kind: str
    condition: dict[str, Any]
    stack_template: dict[str, Any]
    source_object_id: str | None
    source_logical_object_id: str | None
    once: bool
    expires_turn_sequence: int | None


@dataclass
class _StubStackItem:
    ref: str
    controller: str
    card_object_id: str | None = None
    context: dict[str, Any] = field(default_factory=dict)


class _StubHost:
    def __init__(self, state: _StubState, *, with_scheduler: bool = True) -> None:
        self.state = state
        self.logs: list[tuple[str, str, str, dict[str, Any]]] = []
        self.scheduled_triggers: list[_StubDelayedTrigger] = []
        self._with_scheduler = with_scheduler
        if with_scheduler:
            self.schedule_delayed_trigger = self._schedule_delayed_trigger  # type: ignore[method-assign]

    def _schedule_delayed_trigger(self, **kwargs: Any) -> _StubDelayedTrigger:
        idx = len(self.scheduled_triggers) + 1
        trigger = _StubDelayedTrigger(
            trigger_id=f"dt-{idx}",
            ref=f"DT{idx}",
            controller=kwargs["controller"],
            label=kwargs["label"],
            event_kind=kwargs["event_kind"],
            condition=dict(kwargs["condition"]),
            stack_template=dict(kwargs["stack_template"]),
            source_object_id=kwargs.get("source_object_id"),
            source_logical_object_id=kwargs.get("source_logical_object_id"),
            once=kwargs["once"],
            expires_turn_sequence=kwargs.get("expires_turn_sequence"),
        )
        self.scheduled_triggers.append(trigger)
        return trigger

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.logs.append((actor, code, summary, details))


def _make_host(
    seats: tuple[str, ...] = ("p1", "p2", "p3"),
    *,
    turn_sequence: int = 3,
    events: tuple[TurnHistoryEvent, ...] = (),
    with_scheduler: bool = True,
) -> _StubHost:
    players = {seat: _StubPlayer(seat=seat) for seat in seats}
    history = TurnHistory(turn_sequence=turn_sequence, events=list(events))
    return _StubHost(
        _StubState(players=players, turn_sequence=turn_sequence, turn_history=history),
        with_scheduler=with_scheduler,
    )


def _damage_event(
    *,
    seq: int = 1,
    actor: str = "p1",
    incarnation: str = "creature-1",
    target: str = "p2",
    target_kind: str = "player",
    amount: int = 2,
    types: tuple[str, ...] = ("Creature", "Human", COMBAT_DAMAGE_HISTORY_MARKER),
) -> TurnHistoryEvent:
    del seq
    return TurnHistoryEvent(
        kind="player_damaged" if target_kind == "player" else "permanent_damaged",
        actor=actor,
        object_incarnation=incarnation,
        target=target,
        target_kind=target_kind,
        types=types,
        amount=amount,
    )


class IndulgeExcessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.record = cls.db.lookup(INDULGE_EXCESS_NAME)
        cls.default_registry = load_default_capability_registry()
        cls.fragment_registry = _registry_with_fragment_caps(cls.default_registry)

    def test_fragment_and_wire_spec_metadata_and_no_model_import(self) -> None:
        frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(frag["cards"][0]["oracle_id"], INDULGE_EXCESS_ORACLE_ID)
        cap_ids = [c["id"] for c in frag["capabilities"]]
        self.assertEqual(cap_ids, [INDULGE_CAPABILITY, EXCESS_CAPABILITY])
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(
            [h["face_name"] for h in spec["handlers"]],
            [INDULGE_FACE_NAME, EXCESS_FACE_NAME],
        )
        # Ensure semantic_runtime module imports entity_models and never quorune.model.
        tree = ast.parse(RUNTIME_PATH.read_text(encoding="utf-8"))
        imports: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                imports.append(f"{'.' * node.level}{node.module or ''}")
            elif isinstance(node, ast.Import):
                imports.extend(alias.name for alias in node.names)
        self.assertTrue(any("entity_models" in imp for imp in imports))
        self.assertFalse(any(imp == "quorune.model" or imp.endswith(".model") for imp in imports))
        self.assertEqual(INDULGE_EXCESS_OPS, frozenset({INDULGE_OP, INDULGE_TRIGGER_OP, EXCESS_OP}))
        self.assertEqual(len(INDULGE_EXCESS_INTENT_TYPES), 3)

    def test_compile_oracle_card_fails_closed_without_fragment_caps(self) -> None:
        ir = compile_oracle_card(
            self.record,
            capability_registry=registry_without_capability(INDULGE_CAPABILITY, EXCESS_CAPABILITY),
            capability_profile=PROFILE,
        )
        self.assertEqual(len(ir.faces), 2)
        indulge_face, excess_face = ir.faces
        self.assertEqual(indulge_face.face_name, INDULGE_FACE_NAME)
        self.assertEqual(excess_face.face_name, EXCESS_FACE_NAME)
        self.assertFalse(indulge_face.nodes[0].exact)
        self.assertTrue(indulge_face.residuals)
        # Excess:n1 (Aftermath) MUST remain exact even without fragment caps.
        self.assertTrue(excess_face.nodes[0].exact)
        self.assertEqual(excess_face.nodes[0].template_id, "fixed-public-cast-lifecycle-v1")
        # Excess:n2 must remain non-exact without fragment caps.
        self.assertFalse(excess_face.nodes[1].exact)
        self.assertTrue(excess_face.residuals)

    def test_indulge_excess_compile_oracle_card_exact_under_fragment_cap(self) -> None:
        ir = compile_oracle_card(
            self.record,
            capability_registry=self.fragment_registry,
            capability_profile=PROFILE,
        )
        self.assertEqual(len(ir.faces), 2)
        indulge_face, excess_face = ir.faces

        # Face 1: Indulge
        self.assertEqual(indulge_face.face_name, INDULGE_FACE_NAME)
        self.assertEqual(len(indulge_face.nodes), 1)
        self.assertEqual(indulge_face.residuals, ())
        ind_node = indulge_face.nodes[0]
        self.assertTrue(ind_node.exact)
        self.assertFalse(ind_node.lowerable)
        self.assertIn("requires_effect_lowering", ind_node.runtime_coverage)
        self.assertEqual(ind_node.kind, "spell_ability")
        self.assertEqual(ind_node.active_zone, "stack")
        self.assertEqual(ind_node.event, "resolve")
        self.assertEqual(ind_node.template_id, INDULGE_TEMPLATE_ID)
        self.assertEqual(ind_node.effects[0]["op"], INDULGE_OP)

        # Face 2: Excess (Aftermath node preserved untouched + spell effect exact)
        self.assertEqual(excess_face.face_name, EXCESS_FACE_NAME)
        self.assertEqual(len(excess_face.nodes), 2)
        self.assertEqual(excess_face.residuals, ())
        aftermath_node, excess_node = excess_face.nodes
        self.assertTrue(aftermath_node.exact)
        self.assertTrue(aftermath_node.lowerable)
        self.assertEqual(aftermath_node.template_id, "fixed-public-cast-lifecycle-v1")
        self.assertEqual(aftermath_node.handlers[0]["handler_id"], "casting.lifecycle.fixed-public.v1")
        self.assertEqual(aftermath_node.handlers[0]["lifecycle"]["kind"], "aftermath")
        self.assertTrue(excess_node.exact)
        self.assertFalse(excess_node.lowerable)
        self.assertIn("requires_effect_lowering", excess_node.runtime_coverage)
        self.assertEqual(excess_node.kind, "spell_ability")
        self.assertEqual(excess_node.active_zone, "stack")
        self.assertEqual(excess_node.event, "resolve")
        self.assertEqual(excess_node.template_id, EXCESS_TEMPLATE_ID)
        self.assertEqual(excess_node.effects[0]["op"], EXCESS_OP)

    def test_indulge_schedules_repeatable_delay_and_creates_tapped_attacking_citizen(self) -> None:
        host = _make_host(seats=("p1", "p2", "p3"), turn_sequence=4)
        # Add a planeswalker defender controlled by p3 on the battlefield.
        pw = CardInstance(
            object_id="obj:pw1",
            ref="PW1",
            oracle_id="pw-oracle",
            printed_name="Example Planeswalker",
            owner="p3",
            controller="p3",
            zone="battlefield",
        )
        host.state.cards[pw.object_id] = pw
        # Attach type_line dynamically for stub lookup.
        host.state.players["p3"].zones["battlefield"].append(pw.object_id)

        sched = execute_indulge_excess_intent(
            host,
            IndulgeDelayedAttackIntent(
                controller="p1",
                source_ref="S1",
                turn_sequence=4,
                source_object_id="obj:indulge",
                source_logical_object_id="log:indulge",
            ),
        )
        self.assertTrue(sched["scheduled"])
        self.assertFalse(sched["once"])
        self.assertEqual(sched["expires_turn_sequence"], 4)
        self.assertTrue(sched["declared_only"])
        self.assertEqual(len(host.scheduled_triggers), 1)
        dt = host.scheduled_triggers[0]
        self.assertEqual(dt.event_kind, "attack_declared")
        self.assertFalse(dt.once)
        self.assertEqual(dt.expires_turn_sequence, 4)
        self.assertEqual(dt.controller, "p1")
        self.assertEqual(
            dt.stack_template["context"]["dynamic_effects"][0]["op"],
            INDULGE_TRIGGER_OP,
        )
        self.assertEqual(len(host.state.players["p1"].stats[INDULGE_DELAY_STATS_KEY]), 1)

        # Two attackers declared against p2 and p3 produce two 1/1 G/W tapped attacking Citizens.
        r1 = execute_indulge_excess_intent(
            host,
            IndulgeCitizenAttackTriggerIntent(
                controller="p1",
                source_ref="S1",
                attacking_creature_ref="C1",
                defender_ref="p2",
                turn_sequence=4,
                delay_id=dt.trigger_id,
                declared_attacker=True,
            ),
        )
        r2 = execute_indulge_excess_intent(
            host,
            IndulgeCitizenAttackTriggerIntent(
                controller="p1",
                source_ref="S1",
                attacking_creature_ref="C2",
                defender_ref="p3",
                turn_sequence=4,
                delay_id=dt.trigger_id,
                declared_attacker=True,
            ),
        )
        self.assertTrue(r1["resolved"])
        self.assertTrue(r1["tapped"])
        self.assertTrue(r1["attacking"])
        self.assertEqual(r1["defender_ref"], "p2")
        self.assertEqual(r1["token_name"], CITIZEN_TOKEN_NAME)
        self.assertEqual(r1["token_characteristics"], make_citizen_token_characteristics())
        self.assertEqual(r1["token_characteristics"]["colors"], ("G", "W"))
        self.assertEqual(r1["token_characteristics"]["power"], "1")
        self.assertEqual(r1["token_characteristics"]["toughness"], "1")
        self.assertEqual(r1["token_characteristics"]["type_line"], "Token Creature — Citizen")
        self.assertEqual(len(r1["created_refs"]), 1)

        self.assertTrue(r2["resolved"])
        self.assertEqual(r2["defender_ref"], "p3")
        self.assertTrue(r2["attacking"])
        self.assertEqual(len(host.state.players["p1"].stats[INDULGE_TOKEN_STATS_KEY]), 2)
        self.assertEqual(len(host.state.players["p1"].zones["battlefield"]), 2)
        for oid in host.state.players["p1"].zones["battlefield"]:
            tok = host.state.cards[oid]
            self.assertIsInstance(tok, CardInstance)
            self.assertTrue(tok.is_token)
            self.assertTrue(tok.tapped)
            self.assertEqual(tok.printed_name, CITIZEN_TOKEN_NAME)

    def test_indulge_ignores_non_declared_attackers_opponents_and_next_turn(self) -> None:
        host = _make_host(seats=("p1", "p2"), turn_sequence=4, with_scheduler=False)
        delay = execute_indulge_excess_intent(
            host,
            IndulgeDelayedAttackIntent(controller="p1", source_ref="S1", turn_sequence=4),
        )
        self.assertTrue(
            should_indulge_delay_trigger(
                delay,
                attacker_controller="p1",
                turn_sequence=4,
                declared_attacker=True,
            )
        )
        # Citizen token created tapped & attacking MUST NOT re-trigger Indulge (no infinite loop).
        self.assertFalse(
            should_indulge_delay_trigger(
                delay,
                attacker_controller="p1",
                turn_sequence=4,
                declared_attacker=False,
            )
        )
        # Opponent attacker does not trigger Indulge.
        self.assertFalse(
            should_indulge_delay_trigger(
                delay,
                attacker_controller="p2",
                turn_sequence=4,
                declared_attacker=True,
            )
        )
        # Next turn attacker does not trigger (expires at end of turn).
        self.assertFalse(
            should_indulge_delay_trigger(
                delay,
                attacker_controller="p1",
                turn_sequence=5,
                declared_attacker=True,
            )
        )
        # Duplicate event guard.
        self.assertFalse(
            should_indulge_delay_trigger(
                delay,
                attacker_controller="p1",
                turn_sequence=4,
                declared_attacker=True,
                already_triggered_for_attack_event=True,
            )
        )
        # Direct execution with declared_attacker=False creates no token.
        res = execute_indulge_excess_intent(
            host,
            IndulgeCitizenAttackTriggerIntent(
                controller="p1",
                source_ref="S1",
                attacking_creature_ref="TK1",
                defender_ref="p2",
                turn_sequence=4,
                delay_id=delay["delay_id"],
                declared_attacker=False,
            ),
        )
        self.assertFalse(res["resolved"])
        self.assertEqual(res["reason"], "not_declared_attacker")
        self.assertEqual(res["created_refs"], ())
        self.assertEqual(host.state.players["p1"].zones["battlefield"], [])

    def test_indulge_handles_unavailable_defender_enters_tapped_not_attacking(self) -> None:
        host = _make_host(seats=("p1", "p2", "p3"), turn_sequence=4)
        host.state.players["p2"].in_game = False

        # Eliminated player: token still enters tapped, not attacking.
        self.assertEqual(resolve_indulge_defender_status(host.state, "p2"), (None, False))
        res_dead = execute_indulge_excess_intent(
            host,
            IndulgeCitizenAttackTriggerIntent(
                controller="p1",
                source_ref="S1",
                attacking_creature_ref="C1",
                defender_ref="p2",
                turn_sequence=4,
                declared_attacker=True,
            ),
        )
        self.assertTrue(res_dead["resolved"])
        self.assertTrue(res_dead["tapped"])
        self.assertFalse(res_dead["attacking"])
        self.assertIsNone(res_dead["defender_ref"])
        self.assertEqual(len(res_dead["created_refs"]), 1)

        # Valid planeswalker defender on battlefield.
        @dataclass
        class _PWCard:
            object_id: str
            ref: str
            zone: str
            type_line: str
            phased_out: bool = False

        pw = _PWCard(object_id="obj:pw1", ref="PW1", zone="battlefield", type_line="Legendary Planeswalker — Jace")
        host.state.cards[pw.object_id] = pw
        self.assertEqual(resolve_indulge_defender_status(host.state, "PW1"), ("PW1", True))
        # Phased out or departed planeswalker is invalid -> enters tapped, not attacking.
        pw.phased_out = True
        self.assertEqual(resolve_indulge_defender_status(host.state, "PW1"), (None, False))
        pw.phased_out = False
        pw.zone = "graveyard"
        self.assertEqual(resolve_indulge_defender_status(host.state, "PW1"), (None, False))

        # Valid battle defender on battlefield.
        battle = _PWCard(object_id="obj:bat1", ref="BAT1", zone="battlefield", type_line="Battle — Siege")
        host.state.cards[battle.object_id] = battle
        self.assertEqual(resolve_indulge_defender_status(host.state, "BAT1"), ("BAT1", True))

        # Normal creature is NOT a valid attack defender.
        creature = _PWCard(object_id="obj:c9", ref="C9", zone="battlefield", type_line="Creature — Bear")
        host.state.cards[creature.object_id] = creature
        self.assertEqual(resolve_indulge_defender_status(host.state, "C9"), (None, False))

    def test_excess_counts_distinct_creatures_including_departed_and_double_strike(self) -> None:
        events = (
            # Creature A dealt combat damage twice (double strike) -> counts ONCE.
            _damage_event(seq=1, actor="p1", incarnation="log:A", target="p2", amount=3),
            _damage_event(seq=2, actor="p1", incarnation="log:A", target="p2", amount=3),
            # Creature B hit p2 then hit p3 in a second combat -> counts ONCE.
            _damage_event(seq=3, actor="p1", incarnation="log:B", target="p2", amount=2),
            _damage_event(seq=4, actor="p1", incarnation="log:B", target="p3", amount=2),
            # Creature C dealt combat damage then died / left battlefield (absent from state.cards) -> STILL counts!
            _damage_event(seq=5, actor="p1", incarnation="log:C-dead", target="p2", amount=1),
            # Flickered physical card: two distinct logical object IDs (CR 400.7) -> counts as TWO.
            _damage_event(seq=6, actor="p1", incarnation="log:D-v1", target="p2", amount=1),
            _damage_event(seq=7, actor="p1", incarnation="log:D-v2", target="p2", amount=1),
        )
        host = _make_host(seats=("p1", "p2", "p3"), turn_sequence=5, events=events)
        qualifying = distinct_creatures_combat_damaged_player_this_turn(
            host.state, "p1", turn_sequence=5
        )
        self.assertEqual(
            qualifying,
            ("log:A", "log:B", "log:C-dead", "log:D-v1", "log:D-v2"),
        )
        res = execute_indulge_excess_intent(
            host,
            ExcessTreasureTokensIntent(controller="p1", source_ref="S2", turn_sequence=5),
        )
        self.assertTrue(res["resolved"])
        self.assertEqual(res["count"], 5)
        self.assertEqual(len(res["created_refs"]), 5)
        self.assertEqual(res["token_name"], TREASURE_TOKEN_NAME)
        self.assertEqual(res["token_characteristics"], dict(TREASURE_TOKEN_CHARACTERISTICS))
        self.assertEqual(res["token_characteristics"], make_treasure_token_characteristics())
        self.assertEqual(len(host.state.players["p1"].zones["battlefield"]), 5)
        self.assertEqual(len(host.state.players["p1"].stats[EXCESS_STATS_KEY]), 1)

    def test_excess_excludes_noncombat_planeswalker_zero_opponent_and_noncreature(self) -> None:
        events = (
            # Noncombat damage (missing COMBAT_DAMAGE_HISTORY_MARKER).
            _damage_event(seq=1, actor="p1", incarnation="log:nc", target="p2", amount=3, types=("Creature",)),
            # Combat damage to planeswalker (not player).
            _damage_event(seq=2, actor="p1", incarnation="log:pw", target="PW1", target_kind="permanent", amount=4),
            # Zero / prevented combat damage.
            _damage_event(seq=3, actor="p1", incarnation="log:zero", target="p2", amount=0),
            # Opponent's creature dealt combat damage.
            _damage_event(seq=4, actor="p2", incarnation="log:opp", target="p1", amount=5),
            # Noncreature permanent dealt combat damage.
            _damage_event(seq=5, actor="p1", incarnation="log:noncr", target="p2", amount=2, types=("Artifact", "Vehicle", COMBAT_DAMAGE_HISTORY_MARKER)),
            # Unknown target seat.
            _damage_event(seq=6, actor="p1", incarnation="log:ghost", target="p9", amount=2),
        )
        host = _make_host(seats=("p1", "p2"), turn_sequence=5, events=events)
        self.assertEqual(
            distinct_creatures_combat_damaged_player_this_turn(host.state, "p1", turn_sequence=5),
            (),
        )
        res = execute_indulge_excess_intent(
            host,
            ExcessTreasureTokensIntent(controller="p1", source_ref="S2", turn_sequence=5),
        )
        self.assertTrue(res["resolved"])
        self.assertEqual(res["count"], 0)
        self.assertEqual(res["created_refs"], ())
        self.assertEqual(host.state.players["p1"].zones["battlefield"], [])

    def test_excess_aftermath_owner_and_stale_history_fail_closed(self) -> None:
        # Missing history fails closed.
        no_hist = _make_host(turn_sequence=2)
        no_hist.state.turn_history = None
        with self.assertRaises(SemanticNodeError):
            distinct_creatures_combat_damaged_player_this_turn(no_hist.state, "p1", turn_sequence=2)

        # Wrong turn_sequence fails closed.
        stale = _make_host(turn_sequence=4)
        stale.state.turn_history = TurnHistory(turn_sequence=3, events=[])
        with self.assertRaises(SemanticNodeError):
            distinct_creatures_combat_damaged_player_this_turn(stale.state, "p1", turn_sequence=4)

        # Existing Aftermath owner check: Excess cannot be cast from hand/exile/library.
        self.assertEqual(AFTERMATH_CAPABILITY, "casting.aftermath.selected_half")

        class _FakeSemantics:
            def __init__(self, programs: tuple[Any, ...]) -> None:
                self._programs = programs

            def runtime_handler_programs_for_oracle(self, oracle_id: str, **kwargs: Any) -> tuple[Any, ...]:
                return self._programs

        @dataclass
        class _FakeProg:
            handlers: tuple[dict[str, Any], ...]
            provenance: dict[str, Any] = field(default_factory=lambda: {"face_id": EXCESS_FACE_NAME})

        class _FakeAftermathHost:
            def __init__(self, record: Any) -> None:
                self._record = record
                self.semantics = _FakeSemantics(
                    (_FakeProg(handlers=({"lifecycle": {"kind": "aftermath"}},)),)
                )

            def card_record(self, card: Any) -> Any:
                return self._record

        fake_host = _FakeAftermathHost(self.record)
        for bad_zone in ("hand", "exile", "library"):
            card = CardInstance(
                object_id="obj:ie",
                ref="IE1",
                oracle_id=INDULGE_EXCESS_ORACLE_ID,
                printed_name=INDULGE_EXCESS_NAME,
                owner="p1",
                controller="p1",
                zone=bad_zone,
                active_face=EXCESS_FACE_NAME,
            )
            self.assertEqual(
                aftermath_cast_prohibition_reason(fake_host, card),
                "aftermath_graveyard_only",
            )

    def test_binder_and_wrong_intent_fail_closed(self) -> None:
        host = _make_host(seats=("p1", "p2"), turn_sequence=7)
        item = _StubStackItem(
            ref="ST1",
            controller="p1",
            card_object_id="obj:ie",
            context={"source_logical_object_id": "log:ie"},
        )
        bound_ind = bind_indulge_excess_effect(
            host, item, {"op": INDULGE_OP, "player": "$controller"}
        )
        self.assertEqual(bound_ind["controller"], "p1")
        self.assertEqual(bound_ind["source_ref"], "ST1")
        self.assertEqual(bound_ind["turn_sequence"], 7)
        self.assertEqual(bound_ind["source_object_id"], "obj:ie")
        self.assertEqual(bound_ind["source_logical_object_id"], "log:ie")

        bound_exc = bind_indulge_excess_effect(
            host, item, {"op": EXCESS_OP, "player": "$controller"}
        )
        self.assertEqual(bound_exc["op"], EXCESS_OP)
        self.assertEqual(bound_exc["controller"], "p1")
        self.assertEqual(bound_exc["turn_sequence"], 7)

        bound_trig = bind_indulge_excess_effect(
            host,
            item,
            {
                "op": INDULGE_TRIGGER_OP,
                "controller": "p1",
                "attacking_creature_ref": "C1",
                "defender_ref": "p2",
                "delay_id": "dt-1",
            },
        )
        self.assertEqual(bound_trig["attacking_creature_ref"], "C1")
        self.assertEqual(bound_trig["defender_ref"], "p2")
        self.assertTrue(bound_trig["declared_attacker"])

        with self.assertRaises(SemanticNodeError):
            bind_indulge_excess_effect(host, item, {"op": "unknown_op"})
        with self.assertRaises(SemanticNodeError):
            bind_indulge_excess_effect(host, item, {"op": INDULGE_TRIGGER_OP, "controller": "p1"})
        with self.assertRaises(SemanticNodeError):
            execute_indulge_excess_intent(host, object())


if __name__ == "__main__":
    unittest.main()
