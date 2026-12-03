"""Witness current rules names through a live land-count characteristic."""

from common import fixture_card_named

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.engine import CommanderEngine, TURN_STEPS
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.upkeep_game_win import distinct_subtype_names_win_condition, upkeep_game_win_condition
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.characteristic_fragments import (
    CharacteristicFragmentError, CharacteristicQuantityScope, DISTINCT_PUBLIC_NAMES_CAPABILITY,
    characteristic_quantity_capabilities,
)
from quorune.compiler.query_characteristic_templates import query_characteristic_value
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.distinct_public_names import distinct_public_name_count
from quorune.rules.evidence import _capability_validation_snapshot, validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests


class DistinctLandNamesTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "distinct-land-names.sqlite3"
        build_fixture_database(ROOT / "tests/fixtures/distinct-land-names-cards.json", path)
        cls.use_database(path)

    @classmethod
    def use_database(cls, path):
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Land name witnesses", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def play_land(self, game, land, seat="A"):
        self.priority(game, seat)
        actions = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next(row for row in actions if row.get("card") == land.ref and row.get("kind") != "cast")
        result = game.act("pilot:" + seat, {"action_id": offer["id"]})
        self.assertTrue(result.ok, result.summary)

    def zombies(self, game):
        return sum(game.state.cards[object_id].printed_name == "Zombie Token"
                   for object_id in game.state.players["A"].zones["battlefield"])

    def test_actual_amalgam_counts_unique_controlled_names_in_hand_and_in_play(self):
        game = self.session(2010021)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Awakened Amalgam", zone="hand")
        self.add(game.engine, "Plains", ref="first-plains")
        self.add(game.engine, "Plains", ref="second-plains")
        self.add(game.engine, "Island")
        self.add(game.engine, "Forest", seat="B")
        mountain = self.add(game.engine, "Mountain", zone="hand")
        donate = self.add(game.engine, "Donate", zone="hand")
        for card in (source, mountain, donate):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 6, "U": 1})
        self.checkpoint(game)

        def stats(session):
            return tuple(session.engine._numeric_stat(source.object_id, stat) for stat in ("power", "toughness"))

        self.assertEqual((2, 2), stats(game))
        self.cast_for(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((2, 2), stats(game))
        self.play_land(game, mountain)
        self.assertEqual((3, 3), stats(game))
        self.cast_for(game, "A", donate, ["B", game.state.cards[mountain.object_id].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((2, 2), stats(game))
        self.replay(game, load=True)

    def test_actual_field_counts_its_own_entry_and_rechecks_seven_controlled_names(self):
        for index, mode in enumerate(("self", "duplicate", "recheck", "foreign")):
            with self.subTest(mode=mode):
                game = self.session(2010040 + index)
                game.state.config.semantic_policy = "trusted_only"
                field = self.add(game.engine, "Field of the Dead", zone="hand" if mode == "self" else "battlefield")
                lands = [self.add(game.engine, name) for name in ("Plains", "Island", "Swamp", "Mountain", "Forest")]
                land = field
                if mode in ("self", "foreign"):
                    self.add(game.engine, "Wastes")
                    if mode == "foreign":
                        land = self.add(game.engine, "Wastes", seat="B", zone="hand", ref="foreign-wastes")
                else:
                    land = self.add(game.engine, "Plains" if mode == "duplicate" else "Wastes", zone="hand", ref="entering-land")
                if mode == "recheck":
                    answer = self.add(game.engine, "Beast Within", seat="B", zone="hand")
                    self.assert_closed(game, answer)
                    game.state.players["B"].mana_pool.update({"C": 2, "G": 1})
                self.assert_closed(game, field)
                seat = "B" if mode == "foreign" else "A"
                self.prepare(game, actor=seat, active=seat)
                self.checkpoint(game)
                self.play_land(game, land, seat)
                self.assertEqual(1 if mode in ("self", "recheck") else 0, self.trigger_count(game, field))
                if mode == "self":
                    self.assertTrue(game.state.cards[field.object_id].tapped)
                if mode == "recheck":
                    self.cast_for(game, "B", answer, [lands[1].ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[lands[1].object_id].zone)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(1 if mode == "self" else 0, self.zombies(game))
                self.replay(game, load=True)

    def test_actual_field_places_both_triggers_after_a_group_of_distinct_lands_enters(self):
        game = self.session(2010050)
        game.state.config.semantic_policy = "trusted_only"
        field = self.add(game.engine, "Field of the Dead")
        reclaim = self.add(game.engine, "Splendid Reclamation", zone="hand")
        for name in ("Plains", "Island", "Swamp", "Mountain", "Forest"):
            self.add(game.engine, name)
        for name in ("Wastes", "Terramorphic Expanse"):
            self.add(game.engine, name, zone="graveyard")
        for card in (field, reclaim):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 3, "G": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", reclaim)
        ordering = self.resolve(game)
        self.assertIsNotNone(ordering)
        self.assertEqual("trigger.order", ordering.kind)
        refs = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
        self.assertEqual(2, len(refs))
        result = game.act("pilot:A", {"action_id": "order", "triggers": refs})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(2, self.trigger_count(game, field))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, self.zombies(game))
        self.replay(game, load=True)

    def test_shared_names_do_not_count_multiple_objects_or_an_unnamed_object(self):
        self.assertEqual(3, distinct_public_name_count([
            (), ("Plains",), ("Plains",), ("Island", "Room"), ("Island",), ("Forest",),
        ]))
        self.assertEqual(2, distinct_public_name_count([("A", "B"), ("B", "C"), ("C", "D")]))
        self.assertEqual(1, distinct_public_name_count([("A", "B"), ("B", "C"), ("C", "A")]))

    def test_distinct_names_query_refuses_a_different_scope_and_its_withdrawal_is_residual(self):
        quantity = query_characteristic_value("the number of differently named lands you control", source_name="Awakened Amalgam")
        self.assertIn(DISTINCT_PUBLIC_NAMES_CAPABILITY, characteristic_quantity_capabilities(quantity))
        with self.assertRaises(CharacteristicFragmentError):
            replace(quantity, scope=CharacteristicQuantityScope.OPPONENT_ZONES)
        source = self.db.lookup("Awakened Amalgam", fuzzy=False)
        document = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
        next(row for row in document["capabilities"] if row["id"] == DISTINCT_PUBLIC_NAMES_CAPABILITY).update(
            status="blocked", blockers=["Withdraw the current public name reduction"],
        )
        registry = CapabilityRegistry(document)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        evidence = build_index(registry_value=document, declaration_source=declarations,
                               discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(evidence, registry=registry))
        self.assertNotEqual("exact", compile_oracle_card(
            source, capability_registry=registry, capability_profile="commander_review",
        ).status)
        with patch("quorune.compiler.query_characteristic_templates._unadjusted_characteristic_value", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(
                source, capability_registry=self.registry, capability_profile="commander_review",
            ).status)


DISTINCT_UPKEEP_PROFILE = "commander_review"
DISTINCT_UPKEEP_SOURCE = "Dawn Assembly Census"
DISTINCT_UPKEEP_RESPONSE = "Scrape the Glaze"
DISTINCT_UPKEEP_BODY = "At the beginning of your upkeep, if you control three or more Golems with different names, you win the game."
DISTINCT_UPKEEP_CARDS = (
    (DISTINCT_UPKEEP_SOURCE, "Enchantment", DISTINCT_UPKEEP_BODY),
    (DISTINCT_UPKEEP_RESPONSE, "Instant", "Destroy target enchantment."),
    ("Listening Kiln", "Artifact Creature — Golem", ""),
    ("Lacquered Emissary", "Artifact Creature — Golem", ""),
    ("Persistent Mosaic", "Kindred Enchantment — Golem", ""),
    ("Sleeping Curator", "Artifact Creature — Golem", ""),
    ("Marble Antlers", "Kindred Enchantment — Elk", ""),
    ("Temporary Impress", "Kindred Instant — Golem", ""),
)


def _distinct_upkeep_fixture(folder):
    cards = []
    for index, (name, type_line, rules) in enumerate(DISTINCT_UPKEEP_CARDS, 1):
        stats = {"power": "2", "toughness": "3"} if "Creature" in type_line else {}
        cards.append({"oracle_id": f"260982fb-c92c-482f-9933-67a28250{index:04d}", "name": name,
                      "type_line": type_line, "oracle_text": rules, "colors": [], "color_identity": [],
                      "keywords": [], "mana_cost": "{0}", "cmc": 0, "layout": "normal",
                      "legalities": {"commander": "legal"}, **stats})
    source = folder / "synthetic-catalog.json"
    source.write_text(json.dumps({"schema_version": 1, "rulings": [], "cards": cards}, ensure_ascii=False),
                      encoding="utf-8")
    output = folder / "synthetic-catalog.sqlite3"
    build_fixture_database(source, output)
    return output


def _distinct_upkeep_controls(db, registry):
    card = fixture_card_named(db, DISTINCT_UPKEEP_SOURCE)
    ir = compile_oracle_card(card, capability_registry=registry, capability_profile=DISTINCT_UPKEEP_PROFILE)
    assert ir.status == "exact" and not ir.material_residuals
    node, = ir.faces[0].nodes
    assert node.event_condition == upkeep_game_win_condition(distinct_subtype_names_win_condition("golem", 3))
    assert DISTINCT_PUBLIC_NAMES_CAPABILITY in node.capability_dependencies
    for malformed in (
        DISTINCT_UPKEEP_BODY.replace("Golems", "Golem creatures"),
        DISTINCT_UPKEEP_BODY.replace("Golems", "Shovels"),
        DISTINCT_UPKEEP_BODY.replace("your upkeep", "your draw step"),
        DISTINCT_UPKEEP_BODY.replace("three or more", "one or more"),
        DISTINCT_UPKEEP_BODY.replace("different names", "shared names"),
    ):
        assert malformed != DISTINCT_UPKEEP_BODY
        ir = compile_oracle_card(replace(card, oracle_text=malformed), capability_registry=registry,
                                 capability_profile=DISTINCT_UPKEEP_PROFILE)
        assert ir.status != "exact", malformed
    groups = [("Lumen", "Shade"), ("Shade", "Spark"), ("Lumen", "Spark"), (), ("Clay",)]
    assert distinct_public_name_count(groups) == 2


def _distinct_upkeep_setup(db, registry, scene):
    semantics = SemanticRegistry(include_builtin_packs=False)
    register_generated_programs(
        db, semantics, (fixture_card_named(db, DISTINCT_UPKEEP_SOURCE), fixture_card_named(db, DISTINCT_UPKEEP_RESPONSE)), capability_registry=registry,
        capability_profile=DISTINCT_UPKEEP_PROFILE, trust_level="provisional", promote_exact_runtime_handlers=True,
        promote_exact_trigger_programs=True, promote_exact_effect_programs=True,
        promote_exact_capability_declarations=True,
    )
    players = {seat: PlayerState(seat, seat) for seat in "ABC"}
    placements = [
        ("source", "R1", DISTINCT_UPKEEP_SOURCE, "C", "A", "battlefield"),
        ("response", "R2", DISTINCT_UPKEEP_RESPONSE, "B", "B", "hand"),
        ("first", "R3", "Listening Kiln", "A", "A", "battlefield"),
        ("second", "R4", "Lacquered Emissary", "A", "A", "battlefield"),
        ("foreign", "R6", "Sleeping Curator", "C", "C", "battlefield"),
        ("other_kindred", "R7", "Marble Antlers", "A", "A", "battlefield"),
        ("nonpermanent", "R8", "Temporary Impress", "A", "A", "graveyard"),
    ]
    placements.append(("third", "R5", "Listening Kiln" if scene == "name_collision" else "Persistent Mosaic",
                       "B", "A", "battlefield"))
    cards = {}
    for oid, ref, name, owner, controller, zone in placements:
        printed = fixture_card_named(db, name)
        cards[oid] = CardInstance(oid, ref, printed.oracle_id, printed.name, owner, controller, zone)
        players[controller if zone == "battlefield" else owner].zones[zone].append(oid)
    state = GameState(
        game_id=f"original-public-name-subtype-upkeep-{scene}",
        config=GameConfig(auto_draw=False, auto_pass_empty_priority=False, semantic_policy="trusted_only",
                          review_profile=DISTINCT_UPKEEP_PROFILE),
        players=players, cards=cards, deck_names={}, commander_oracle_ids={}, turn_order=list(players),
        current_turn=TurnEntry("previous-turn", "C", False),
        active_player="C", last_normal_turn_player="C", turn_sequence=1, started=True, phase="ending", step="end_step",
        phase_index=TURN_STEPS.index(("ending", "end_step")),
    )
    engine = CommanderEngine(db, state, semantics)
    program, = (row for row in semantics.programs_for_oracle(cards["source"].oracle_id) if row.event == "step.begin")
    binding = bind_semantic_program_runtime(program, capability_registry=registry, profile=DISTINCT_UPKEEP_PROFILE)
    assert binding["strict"] and engine.semantic_program_is_current_trusted(program), binding
    engine._grant_priority("C")
    engine.pump()
    return CommanderSession(db, engine, StateProjector(db, state), initial_checkpoint=checkpoint_envelope(state))


def _distinct_upkeep_act(game, seat, payload):
    result = game.act(f"pilot:{seat}", payload)
    assert result.ok, result.summary


def _distinct_upkeep_advance(game, until):
    for _ in range(40):
        if until(game.state):
            return
        pending = game.state.pending_decision
        assert pending and pending.kind == "priority", pending
        principal, = game.pending_principals()
        _distinct_upkeep_act(game, principal.rsplit(":", 1)[-1], {"action_id": "pass"})
    raise AssertionError("Requested normal phase transition did not occur")


def _distinct_upkeep_run_case(db, registry, folder, scene):
    game = _distinct_upkeep_setup(db, registry, scene)
    _distinct_upkeep_advance(game, lambda state: state.step == "upkeep" and state.active_player == "A")
    matches = [item for item in game.state.stack if item.source_object_id == "source"]
    assert len(matches) == (0 if scene == "name_collision" else 1)
    assert game.state.winner is None
    assert game.state.cards["source"].owner == "C" and game.state.cards["source"].controller == "A"
    if matches:
        item, = matches
        assert item.controller == "A" and item.targets == []
        assert game.state.cards["third"].owner == "B" and game.state.cards["third"].controller == "A"
        effective = game.engine._effective_card_data(game.state.cards["third"])
        assert "Kindred" in effective["type_line"] and "Creature" not in effective["type_line"]
        projection = game.packet("pilot:B", full=True)
        assert "Persistent Mosaic" in json.dumps(projection, ensure_ascii=False)
        assert game.state.cards["third"].logical_object_id not in json.dumps(projection, ensure_ascii=False)
    original = authoritative_state_hash(game.state)
    pending = folder / (scene + "-pending")
    game.save(pending, include_review=False)
    game = CommanderSession.load(db, pending, verify_rules=True)
    assert authoritative_state_hash(game.state) == original

    if scene == "removed_before_resolution":
        _distinct_upkeep_advance(game, lambda state: state.priority_player == "B")
        _distinct_upkeep_act(game, "B", {"action_id": "cast:R2", "pay": "auto", "targets": ["R5"]})
        response_ref = game.state.stack[-1].ref
        _distinct_upkeep_advance(game, lambda state: all(item.ref != response_ref for item in state.stack))
        assert game.state.cards["third"].zone == "graveyard"
    if matches:
        _distinct_upkeep_advance(game, lambda state: all(item.ref != matches[0].ref for item in state.stack) or state.game_over)
    expected = "A" if scene == "kindred_counts" else None
    assert game.state.winner == expected and game.state.game_over == bool(expected)

    final = folder / scene
    game.save(final, include_review=False)
    replay = replay_record(final, db, verify=True)
    assert replay["ok"] and replay["final_state_hash"] == authoritative_state_hash(game.state), replay
    return {"winning_seat": expected, "triggered": bool(matches), "replay": replay}

class DistinctSubtypeUpkeepTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.output = Path(cls.temporary.name)
        cls.db = CardDatabase(_distinct_upkeep_fixture(cls.output))
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()

    def test_controlled_kindred_permanent_enables_the_public_upkeep_win(self):
        _distinct_upkeep_controls(self.db, self.registry)
        self._proof("kindred_counts", 6, "8ebec94148760ad4028dc0c33cdb6fc52da7486a193d60aa94e9ff1b1559529b")

    def test_distinct_names_reject_collisions_and_nonmatching_objects(self):
        self._proof("name_collision", 3, "f07be5cac780eaa775700f21e0ed42f0855c0a2fedbc138b2bf83d2525b5e68e")

    def test_distinct_name_condition_is_rechecked_after_a_response(self):
        self._proof("removed_before_resolution", 11, "8d02def4454bd70c0166dfbffd2596f8aeab3bf33fe2bbb98a0d24473043a19e")

    def _proof(self, scene, commands, digest):
        with _capability_validation_snapshot():
            replay = _distinct_upkeep_run_case(self.db, self.registry, self.output, scene)["replay"]
        self.assertTrue(replay["ok"])
        self.assertEqual(replay["commands"], commands)
        self.assertEqual(replay["final_state_hash"], digest)
