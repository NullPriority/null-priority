"""Original tests for a chosen public power cutoff and one destruction batch."""
from common import fixture_card_named

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.engine import CommanderEngine, TURN_STEPS
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.evidence import _capability_validation_snapshot
from quorune.rules.permanent_resolution_choices import POWER_THRESHOLD_DESTRUCTION_FIELD, PowerThresholdDestructionChoice
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database


PROFILE = "commander_review"
SWEEP = "Quarry Survey Shutdown"
GROWTH = "Harbor Surge"
HIGH = "Palisade Guard"
RISER = "Gully Runner"
LOW = "Silt Runner"
ZERO = "Lantern Caterpillar"
INDESTRUCTIBLE = "Basalt Keeper"
ARTIFACT = "Narrow Gate Latch"
BODY = "Choose a number between 0 and 6. Destroy all creatures with power at least the chosen number."


def fixture(folder):
    def card(index, name, types, rules="", keywords=(), **stats):
        return {"oracle_id": f"82719354-21b4-49bc-80ad-11173d59{index:04d}", "name": name,
                "type_line": types, "oracle_text": rules, "colors": [], "color_identity": [],
                "keywords": list(keywords), "mana_cost": "{0}", "cmc": 0, "layout": "normal",
                "legalities": {"commander": "legal"}, **stats}
    rows = [
        card(1, SWEEP, "Sorcery", BODY),
        card(2, GROWTH, "Instant", "Target creature gets +2/+2 until end of turn."),
        card(3, HIGH, "Creature — Human Scout", power="4", toughness="6"),
        card(4, RISER, "Creature — Bird Scout", power="2", toughness="4"),
        card(5, LOW, "Creature — Elf Scout", power="3", toughness="4"),
        card(6, ZERO, "Creature — Insect", power="0", toughness="5"),
        card(7, INDESTRUCTIBLE, "Creature — Golem", "Indestructible", ("Indestructible",), power="5", toughness="5"),
        card(8, ARTIFACT, "Artifact"),
    ]
    path = folder / "synthetic-catalog.json"
    path.write_text(json.dumps({"schema_version": 1, "rulings": [], "cards": rows},
                               ensure_ascii=False), encoding="utf-8")
    output = folder / "synthetic-catalog.sqlite3"
    build_fixture_database(path, output)
    return output


def controls(record, registry):
    ir = compile_oracle_card(record, capability_registry=registry, capability_profile=PROFILE)
    assert ir.status == "exact", ir.material_residuals
    node, = ir.faces[0].nodes
    assert node.effects == (PowerThresholdDestructionChoice(0, 6).effect(),) and node.target_schema is None
    for malformed in (
        BODY.replace("between 0 and 6", "between 8 and 6"),
        BODY.replace("between 0 and 6", "between 0 and 11"),
        BODY.replace("with power at least", "with toughness at least"),
        BODY.replace("Destroy all creatures", "Destroy target creature"),
    ):
        assert malformed != BODY
        check = compile_oracle_card(replace(record, oracle_text=malformed), capability_registry=registry,
                                    capability_profile=PROFILE)
        assert all(POWER_THRESHOLD_DESTRUCTION_FIELD not in effect
                   for face in check.faces for node in face.nodes for effect in node.effects)
    direct = compile_oracle_card(replace(record, oracle_text="Destroy target creature."),
                                 capability_registry=registry, capability_profile=PROFILE)
    assert direct.status == "exact" and direct.faces[0].nodes[0].target_schema is not None
    old = compile_oracle_card(replace(record, oracle_text="Choose artifact or enchantment. Destroy all permanents of the chosen type."),
                              capability_registry=registry, capability_profile=PROFILE)
    assert old.status == "exact" and old.faces[0].nodes[0].target_schema is None


def act(game, principal, command):
    outcome = game.act(principal, command)
    assert outcome.ok, outcome.summary


def advance(game, reached):
    for _ in range(48):
        if reached(game.state):
            return
        decision = game.state.pending_decision
        assert decision is not None and decision.kind == "priority", decision
        principal, = game.pending_principals()
        act(game, principal, {"action_id": "pass"})
    raise AssertionError("Priority did not reach the requested boundary")


def cast(game, seat, ref, targets=()):
    advance(game, lambda state: state.priority_player == seat)
    act(game, f"pilot:{seat}", {"action_id": f"cast:{ref}", "pay": "auto",
                                **({"targets": list(targets)} if targets else {})})
    return game.state.stack[-1].ref


def resolve(game, ref):
    advance(game, lambda state: all(item.ref != ref for item in state.stack))


def setup(db, registry, mode):
    semantics = SemanticRegistry(include_builtin_packs=False)
    names = (SWEEP, GROWTH, HIGH, RISER, LOW, ZERO, INDESTRUCTIBLE, ARTIFACT)
    register_generated_programs(
        db, semantics, tuple(fixture_card_named(db, name) for name in names), capability_registry=registry,
        capability_profile=PROFILE, trust_level="provisional", promote_exact_runtime_handlers=True,
        promote_exact_trigger_programs=True, promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
    )
    players = {seat: PlayerState(seat, seat) for seat in ("A", "B", "C")}
    placements = [
        ("sweep", "R1", SWEEP, "A", "hand"),
        ("growth", "R2", GROWTH, "B", "hand"),
        ("high", "R3", HIGH, "A", "battlefield"),
        ("riser", "R4", RISER, "C", "battlefield"),
        ("low", "R5", LOW, "B", "battlefield"),
        ("zero", "R6", ZERO, "A", "battlefield"),
        ("negative", "R7", ZERO, "B", "battlefield"),
        ("indestructible", "R8", INDESTRUCTIBLE, "B", "battlefield"),
        ("shield", "R9", HIGH, "C", "battlefield"),
        ("noncreature", "R10", ARTIFACT, "A", "battlefield"),
    ]
    cards = {}
    for oid, ref, name, seat, zone in placements:
        printed = fixture_card_named(db, name)
        cards[oid] = CardInstance(oid, ref, printed.oracle_id, printed.name, seat, seat, zone)
        players[seat].zones[zone].append(oid)
    cards["negative"].counters["-1/-1"] = 1
    cards["shield"].counters["shield"] = 1
    state = GameState(
        game_id=f"original-chosen-power-threshold-{mode}",
        config=GameConfig(auto_draw=False, auto_pass_empty_priority=False, semantic_policy="trusted_only",
                          review_profile=PROFILE),
        players=players, cards=cards, deck_names={}, commander_oracle_ids={}, turn_order=["A", "B", "C"],
        current_turn=TurnEntry("original-turn", "A", False), active_player="A", last_normal_turn_player="A",
        turn_sequence=1, started=True, phase="precombat_main", step="main",
        phase_index=TURN_STEPS.index(("precombat_main", "main")),
    )
    engine = CommanderEngine(db, state, semantics)
    program, = (row for row in semantics.programs_for_oracle(cards["sweep"].oracle_id)
                if row.event == "resolve")
    binding = bind_semantic_program_runtime(program, capability_registry=registry, profile=PROFILE)
    assert binding["strict"] and engine.semantic_program_is_current_trusted(program), binding
    engine._grant_priority("A")
    engine.pump()
    return CommanderSession(db, engine, StateProjector(db, state), initial_checkpoint=checkpoint_envelope(state))


def number_schema(value):
    if isinstance(value, dict):
        if value.get("field") == "number" and value.get("type") == "integer":
            return value
        children = value.values()
    elif isinstance(value, (list, tuple)):
        children = value
    else:
        return None
    for nested in children:
        if found := number_schema(nested):
            return found
    return None


def play(db, registry, folder, mode):
    game = setup(db, registry, mode)
    spell = cast(game, "A", "R1")
    if mode == "current_power":
        resolve(game, cast(game, "B", "R2", ("R4",)))
        assert int(game.engine._effective_card_data(game.state.cards["riser"])["power"]) == 4
    advance(game, lambda state: state.pending_decision is not None and state.pending_decision.kind == "semantic.choice")
    assert tuple(game.pending_principals()) == ("pilot:A",)
    packet = game.packet("pilot:A", full=True)
    schema = number_schema(packet["decision"])
    assert schema is not None and (schema["minimum"], schema["maximum"], schema["default"]) == (0, 6, 0)
    assert game.packet("pilot:B", full=True)["decision"] is None
    snapshot = authoritative_state_hash(game.state)
    for principal, command in (
        ("pilot:B", {"number": 4}),
        ("pilot:A", {"number": True}),
        ("pilot:A", {"number": "4"}),
        ("pilot:A", {"number": 4.0}),
        ("pilot:A", {"number": -1}),
        ("pilot:A", {"number": 7}),
        ("pilot:A", {"number": 4, "choice_schema": {**schema, "maximum": 7}}),
        ("pilot:A", {"number": 4, "targets": ["R5"]}),
    ):
        assert not game.act(principal, {"action_id": "choose", **command}).ok, command
        assert authoritative_state_hash(game.state) == snapshot

    pending = folder / f"{mode}-pending"
    game.save(pending, include_review=False)
    game = CommanderSession.load(db, pending, verify_rules=True)
    assert authoritative_state_hash(game.state) == snapshot
    victims = {"high", "riser"} if mode == "current_power" else {"high", "riser", "low", "zero"}
    victim_refs = {game.state.cards[key].ref for key in victims}
    dispatched = []
    dispatch = game.engine._dispatch_semantic_event

    def observe(event, context, **kwargs):
        if event == "creature.dies" and context.get("card") in victim_refs:
            assert all(game.state.cards[key].zone == "graveyard" for key in victims)
            dispatched.append(context["card"])
        return dispatch(event, context, **kwargs)

    threshold = 4 if mode == "current_power" else 0
    with patch.object(game.engine, "_dispatch_semantic_event", side_effect=observe):
        act(game, "pilot:A", {"action_id": "choose", "number": threshold})
        resolve(game, spell)
    assert set(dispatched) == victim_refs and len(dispatched) == len(victim_refs)
    assert all(game.state.cards[key].zone == "graveyard" for key in victims)
    assert game.state.cards["negative"].zone == "battlefield"
    assert game.state.cards["indestructible"].zone == "battlefield"
    assert game.state.cards["noncreature"].zone == "battlefield"
    assert game.state.cards["shield"].zone == "battlefield" and not game.state.cards["shield"].counters.get("shield")
    if mode == "current_power":
        assert game.state.cards["low"].zone == "battlefield" and game.state.cards["zero"].zone == "battlefield"
    complete = folder / mode
    game.save(complete, include_review=False)
    replay = replay_record(complete, db, verify=True)
    assert replay["ok"] and replay["final_state_hash"] == authoritative_state_hash(game.state), replay
    return {"threshold": threshold, "destroyed": sorted(victims),
            "committed_before_first_death_dispatch": True, "replay": replay}


class PowerThresholdDestructionTests(unittest.TestCase):
    def test_threshold_current_power_and_simultaneous_replay(self):
        self._case("current_power", 10, "0d1c991c3aaf48a9652842550040b06d8540e25a61963344cf585b473110d793")

    def test_threshold_inclusive_zero_and_replacement_replay(self):
        self._case("zero", 5, "9a50f5724cbe7ddb2dc3eb3254d974950c1540ad7c93ee7936893a07cd3f8d1b")

    def _case(self, mode, commands, digest):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            with CardDatabase(fixture(folder)) as db, _capability_validation_snapshot():
                registry = load_default_capability_registry()
                controls(fixture_card_named(db, SWEEP), registry)
                result = play(db, registry, folder, mode)
        self.assertTrue(result["committed_before_first_death_dispatch"])
        self.assertEqual(result["replay"]["commands"], commands)
        self.assertEqual(result["replay"]["final_state_hash"], digest)
