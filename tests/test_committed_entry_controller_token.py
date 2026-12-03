"""Original evidence for a token result owned by a committed public entry."""
from common import fixture_card_named

import json
import unittest
from copy import copy, deepcopy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.card_programs.validation import canonical_program_fingerprint, program_source_is_current
from quorune.carddb import CardDatabase, CardRecord
from quorune.engine import CommanderEngine, TURN_STEPS
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.event_player_result_shapes import (
    ENTRY_CONTROLLER_TOKEN_CAPABILITY,
    ENTRY_CONTROLLER_TOKEN_FIELD,
    ENTRY_CONTROLLER_TOKEN_RECEIPT,
    bind_entry_controller_token,
    entry_controller_token_source_condition,
)
from quorune.rules.evidence import _capability_validation_snapshot
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database


PROFILE = "commander_review"
WATCHER = "Workshop Visitor Signal"
ENTRANT = "Workshop Field Calibrator"
RESPONSE = "Workshop Stop Order"
CONDITION = "if this artifact is untapped, "
ABILITY = (
    "Whenever a nontoken creature enters, "
    + CONDITION
    + "that creature's controller creates two 2/3 green Insect creature tokens."
)


def _fixture_record(text):
    return CardRecord(
        oracle_id="11111111-0fa4-4119-a815-f815fb860001",
        name=WATCHER,
        mana_cost="{2}",
        mana_value=2,
        type_line="Artifact",
        oracle_text=text,
        power=None,
        toughness=None,
        loyalty=None,
        defense=None,
        colors=(),
        color_identity=(),
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="2026-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


def _fixture_database(directory, *, source_departure):
    def card(identity, name, type_line, oracle_text, cost, mana_value):
        return {
            "oracle_id": f"11111111-0fa4-4119-a815-f815fb86000{identity}",
            "name": name,
            "type_line": type_line,
            "oracle_text": oracle_text,
            "mana_cost": cost,
            "cmc": mana_value,
            "colors": ["B"] if name == RESPONSE else [],
            "color_identity": ["B"] if name == RESPONSE else [],
            "keywords": [],
            "layout": "normal",
            "legalities": {"commander": "legal"},
        }

    response_target = "artifact" if source_departure else "creature"
    cards = [
        card(1, WATCHER, "Artifact", ABILITY, "{2}", 2),
        {**card(2, ENTRANT, "Artifact Creature — Construct", "", "{0}", 0),
         "power": "2", "toughness": "4"},
        card(3, RESPONSE, "Instant", f"Destroy target {response_target}.", "{B}", 1),
    ]
    path = directory / "catalog.json"
    path.write_text(json.dumps({"schema_version": 1, "rulings": [], "cards": cards}), encoding="utf-8")
    output = directory / "catalog.sqlite3"
    build_fixture_database(path, output)
    return output


def _act(game, seat, command):
    result = game.act(f"pilot:{seat}", command)
    assert result.ok, result.summary
    return result


def _advance_until(game, predicate):
    for _ in range(12):
        if predicate(game.state):
            return
        decision = game.state.pending_decision
        assert decision is not None and decision.kind == "priority"
        seat = game.pending_principals()[0].removeprefix("pilot:")
        _act(game, seat, {"action_id": "pass"})
    raise AssertionError("Expected stack boundary not reached")


def _check_receipt_boundaries(checks, engine, item, effect):
    source = copy(engine.state.cards["watch"])
    entrant = copy(engine.state.cards["entrant"])
    entrant.controller = "A"
    detached_state = copy(engine.state)
    detached_state.cards = {**engine.state.cards, "watch": source, "entrant": entrant}
    detached = SimpleNamespace(
        state=detached_state,
        semantics=engine.semantics,
        active_seats=engine.active_seats,
        semantic_program_is_current_trusted=engine.semantic_program_is_current_trusted,
    )
    resolving = deepcopy(item)
    resolving.context["currently_resolving"] = True
    assert bind_entry_controller_token(detached, resolving, effect)["controller"] == "B"

    detached_state.players = {**engine.state.players, "C": PlayerState("C", "C")}
    detached.active_seats = [*engine.active_seats, "C"]
    copied = deepcopy(resolving)
    copied.kind = "triggered_ability_copy"
    copied.controller = "C"
    copied.ref = "synthetic-copy"
    with checks.assertRaisesRegex(ValueError, "original condition controller"):
        bind_entry_controller_token(detached, copied, effect)
    copied.context["copied_from_stack"] = item.ref
    assert bind_entry_controller_token(detached, copied, effect)["controller"] == "B"

    source.tapped = True
    assert bind_entry_controller_token(detached, resolving, effect) is None
    source.zone_change_counter += 1
    source.tapped = False
    with checks.assertRaises(ValueError):
        bind_entry_controller_token(detached, resolving, effect)
    tampered = deepcopy(resolving)
    tampered.context[ENTRY_CONTROLLER_TOKEN_RECEIPT]["controller"] = "A"
    with checks.assertRaisesRegex(ValueError, "original resolving entry receipt"):
        bind_entry_controller_token(engine, tampered, effect)


def _register(db, registry, names):
    semantics = SemanticRegistry(include_builtin_packs=False)
    register_generated_programs(
        db, semantics, tuple(fixture_card_named(db, name) for name in names),
        capability_registry=registry,
        capability_profile=PROFILE,
        trust_level="provisional",
        promote_exact_runtime_handlers=True,
        promote_exact_trigger_programs=True,
        promote_exact_effect_programs=True,
        promote_exact_capability_declarations=True,
    )
    program, = (row for row in semantics.programs_for_oracle(fixture_card_named(db, WATCHER).oracle_id) if row.effects)
    return semantics, program


def _play_entry_receiver(checks, db, registry, directory, *, source_departure):
    semantics, program = _register(db, registry, (WATCHER, ENTRANT, RESPONSE))
    binding = bind_semantic_program_runtime(program, capability_registry=registry, profile=PROFILE)
    assert binding["strict"], binding

    seats = ["A", "B"]
    configs = (
        ("watch", "R1", WATCHER, "A", "battlefield"),
        ("entrant", "R2", ENTRANT, "B", "hand"),
        ("response", "R3", RESPONSE, "A", "hand"),
    )
    cards = {}
    players = {seat: PlayerState(seat, seat) for seat in seats}
    for identity, ref, name, controller, zone in configs:
        printed = fixture_card_named(db, name)
        cards[identity] = CardInstance(identity, ref, printed.oracle_id, printed.name, controller, controller, zone)
        players[controller].zones[zone].append(identity)

    state = GameState(
        game_id="synthetic-committed-receiver",
        config=GameConfig(
            auto_draw=False, auto_pass_empty_priority=False,
            semantic_policy="trusted_only", review_profile=PROFILE,
        ),
        players=players,
        cards=cards,
        deck_names={},
        commander_oracle_ids={},
        turn_order=seats,
        current_turn=TurnEntry("fixture-turn", "B", False),
        last_normal_turn_player="B",
        active_player="B",
        turn_sequence=1,
        started=True,
        phase="precombat_main",
        step="main",
        phase_index=TURN_STEPS.index(("precombat_main", "main")),
    )
    engine = CommanderEngine(db, state, semantics)
    assert canonical_program_fingerprint(semantics, program)
    assert program_source_is_current(db, program)
    assert engine.semantic_program_is_current_trusted(program)
    engine._add_mana_to_pool("A", {"B": 1})
    engine._grant_priority("B")
    engine.pump()
    session = CommanderSession(db, engine, StateProjector(db, state), initial_checkpoint=checkpoint_envelope(state))

    cast_entrant = {"action_id": "cast:R2", "pay": "auto"}
    before = authoritative_state_hash(engine.state)
    assert not session.act("pilot:A", cast_entrant).ok
    assert authoritative_state_hash(engine.state) == before
    _act(session, "B", cast_entrant)
    _advance_until(session, lambda current: any(item.source_object_id == "watch" for item in current.stack))
    item, = (item for item in engine.state.stack if item.source_object_id == "watch")
    assert item.controller == "A" and not item.targets and not item.modes
    receipt = dict(item.context[ENTRY_CONTROLLER_TOKEN_RECEIPT])
    assert receipt["controller"] == "B"
    assert receipt["logical_object_id"] == engine.state.cards["entrant"].logical_object_id
    _check_receipt_boundaries(checks, engine, item, program.effects[0])

    _advance_until(session, lambda current: current.priority_player == "A")
    removed, target = ("watch", "R1") if source_departure else ("entrant", "R2")
    _act(session, "A", {"action_id": "cast:R3", "targets": [target], "pay": "auto"})
    _advance_until(session, lambda current: current.cards[removed].zone == "graveyard")
    if source_departure:
        pending, = (row for row in engine.state.stack if row.source_object_id == "watch")
        status = pending.context["original_source_tap_status"]
        assert status["departure_tapped"] is False
        assert status["source"]["logical_object_id"] == item.context["source_logical_object_id"]
    else:
        assert engine.state.cards["entrant"].logical_object_id != receipt["logical_object_id"]

    _advance_until(session, lambda current: not current.stack and current.pending_decision.kind == "priority")
    tokens = [card for card in engine.state.cards.values() if card.is_token]
    assert [(card.owner, card.controller, card.zone) for card in tokens] == [
        ("B", "B", "battlefield"), ("B", "B", "battlefield"),
    ], "Tokens must use the committed entry controller"
    assert all(card.printed_name == "Insect Token" for card in tokens)
    tape = directory / "synthetic-replay-record"
    session.save(tape, include_review=False)
    replay = replay_record(tape, db, verify=True)
    assert replay["ok"] and replay["commands"] == 9, replay
    assert replay["final_state_hash"] == authoritative_state_hash(engine.state), replay
    return program


class CommittedEntryControllerTokenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def compile(self, text):
        return compile_oracle_card(
            _fixture_record(text), capability_registry=self.registry, capability_profile=PROFILE,
        )

    def test_committed_entry_controller_token_compiles_closed_original_forms(self):
        for text, guarded in (
            (ABILITY, True),
            (ABILITY.replace("this artifact", WATCHER), True),
            (ABILITY.replace(CONDITION, ""), False),
        ):
            with self.subTest(guarded=guarded, text=text):
                ir = self.compile(text)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = (node for face in ir.faces for node in face.nodes if node.effects)
                self.assertEqual("creature.enter", node.event)
                self.assertIsNone(node.target_schema)
                self.assertEqual(1, node.effects[0][ENTRY_CONTROLLER_TOKEN_FIELD])
                self.assertIn(ENTRY_CONTROLLER_TOKEN_CAPABILITY, node.capability_dependencies)
                if guarded:
                    self.assertEqual(entry_controller_token_source_condition(), node.event_condition)
                    self.assertIn("trigger.condition.fixed_public_state", node.capability_dependencies)

    def test_committed_entry_controller_token_rejects_unrelated_events_and_source_selectors(self):
        for old, replacement in (
            ("a nontoken creature enters", "a creature dies"),
            ("a nontoken creature enters", "a creature enters"),
            ("this artifact is untapped", "this artifact is tapped"),
            ("this artifact is untapped", "another artifact is untapped"),
            ("that creature's controller creates", "you create"),
        ):
            with self.subTest(replacement=replacement):
                ir = self.compile(ABILITY.replace(old, replacement))
                self.assertFalse(any(
                    ENTRY_CONTROLLER_TOKEN_FIELD in effect
                    for face in ir.faces for node in face.nodes for effect in node.effects
                ))

    def test_committed_entry_controller_token_native_departures_replay_exactly(self):
        for source_departure in (False, True):
            with self.subTest(source_departure=source_departure), TemporaryDirectory() as temporary:
                directory = Path(temporary)
                database = _fixture_database(directory, source_departure=source_departure)
                with CardDatabase(database) as db, _capability_validation_snapshot():
                    program = _play_entry_receiver(
                        self, db, self.registry, directory, source_departure=source_departure,
                    )
                self.assertIn("trigger.condition.fixed_public_state", program.capability_dependencies)

    def test_committed_entry_controller_token_withheld_and_forged_authority_fail_closed(self):
        # Preserve the verified ordinary authority while withdrawing this exact
        # recipient row. The test registry is used only for this negative control.
        document = json.loads(Path("quorune/rules/capability-registry.json").read_text(encoding="utf-8"))
        document["capabilities"] = [
            row for row in document["capabilities"] if row["id"] != ENTRY_CONTROLLER_TOKEN_CAPABILITY
        ]
        withdrawn = CapabilityRegistry(document)
        withdrawn.mark_evidence_verified(self.registry.evidence_fingerprint)
        self.assertTrue(withdrawn.closure(("token.creation.fixed_definition",), profile=PROFILE).trusted)
        changed_code = compile_oracle_card(
            _fixture_record(ABILITY), capability_registry=withdrawn, capability_profile=PROFILE,
        )
        self.assertNotEqual("exact", changed_code.status)
        self.assertIn(
            "capability:missing:" + ENTRY_CONTROLLER_TOKEN_CAPABILITY,
            {blocker for residual in changed_code.material_residuals for blocker in residual.blockers},
        )
        with TemporaryDirectory() as temporary:
            database = _fixture_database(Path(temporary), source_departure=False)
            with CardDatabase(database) as db, _capability_validation_snapshot():
                _, program = _register(db, self.registry, (WATCHER,))
                effect, = program.effects
                for forged in (
                    replace(program, event="creature.dies"),
                    replace(program, effects=[{**effect, "controller": "$controller"}]),
                    replace(program, event_condition={**entry_controller_token_source_condition(), "unexpected": True}),
                ):
                    with self.subTest(event=forged.event, effect=forged.effects):
                        binding = bind_semantic_program_runtime(
                            forged, capability_registry=self.registry, profile=PROFILE,
                        )
                        self.assertFalse(binding["strict"], binding)
