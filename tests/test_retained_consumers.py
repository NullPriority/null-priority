import scenario_protocol_fixture as scenario
from dataclasses import replace
import unittest

from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from test_qualified_zone_event_queries import query_record


class RetainedConsumers(unittest.TestCase):
    def check_print(self, data, expected):
        record = replace(query_record(data["oracle_text"]), **data)
        ir = compile_oracle_card(record, capability_registry=load_default_capability_registry(),
                                 capability_profile="commander_review")
        self.assertEqual(ir.status == "exact", expected, ir.material_residuals)

    def test_klauth(self):
        data = {"oracle_id":"8cefa5d6-5151-4e75-8b72-f210a4c751ea","name":"Klauth, Unrivaled Ancient","type_line":"Legendary Creature — Dragon","mana_cost":"{5}{R}{G}","power":"4","toughness":"4","oracle_text":"Flying, haste\nWhenever Klauth attacks, add X mana in any combination of colors, where X is the total power of attacking creatures. Spend this mana only to cast spells. Until end of turn, you don't lose this mana as steps and phases end.","mana_value":7}
        self.check_print(dict(data, oracle_text=data["oracle_text"].replace(
            "Until end of turn", "Until your next upkeep")), False)
        self.check_print(data, True)

    def test_neheb(self):
        data = {"oracle_id":"ed8e9a2e-5fb8-4f39-b954-dbcbc96d909f","name":"Neheb, Dreadhorde Champion","type_line":"Legendary Creature — Zombie Minotaur Warrior","mana_cost":"{2}{R}{R}","power":"5","toughness":"4","oracle_text":"Trample\nWhenever Neheb deals combat damage to a player or planeswalker, you may discard any number of cards. If you do, draw that many cards and add that much {R}. Until end of turn, you don't lose this mana as steps and phases end.","mana_value":4}
        self.check_print(dict(data, oracle_text=data["oracle_text"].replace(
            "Until end of turn", "Until your next upkeep")), False)
        self.check_print(data, True)

    def test_tanuki(self):
        data = {"oracle_id":"4d1c7f42-19ef-405e-9edc-50a81b78f97c","name":"Tanuki Transplanter","type_line":"Artifact Creature — Equipment Dog","mana_cost":"{3}{G}","power":"2","toughness":"4","oracle_text":"Whenever this creature or equipped creature attacks, add an amount of {G} equal to its power. Until end of turn, you don't lose this mana as steps and phases end.\nReconfigure {3} ({3}: Attach to target creature you control; or unattach from a creature. Reconfigure only as a sorcery. While attached, this isn't a creature.)","mana_value":4}
        self.check_print(dict(data, oracle_text=data["oracle_text"].replace(
            "Until end of turn", "Until your next upkeep")), False)
        self.check_print(data, True)


from pathlib import Path
from tempfile import TemporaryDirectory
from common import ROOT
import mana_composition_fixture as fixtures
from quorune.record import authoritative_state_hash
from quorune.mana_provenance import mana_provenance_lots
from quorune.card_programs.binding import bind_semantic_program_runtime


class RetainedRuntime(fixtures.ManaCompositionFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "attack-turn-retained-mana.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/mana-component-composition-cards.json",
            ROOT / "tests/fixtures/fixed-qualified-stack-copy-cards.json",
            ROOT / "tests/fixtures/activation-paid-result-slot-cards.json",
            ROOT / "tests/fixtures/precons-finish-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Attack mana", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def place_attacker(self, game, *, name="Savage Ventmaw"):
        source = self.add(game.engine, name)
        source.acquired_control_turn_count = -1
        return source

    def start(self, name, capability, seed, second=False):
        game = self.session(seed)
        source = self.place_attacker(game, name=name)
        self.assert_closed(game, source)
        program, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if capability in p.capability_dependencies]
        deps = tuple(d for d in program.capability_dependencies if d != capability)
        for changed in (replace(program, event_condition=None),
                        replace(program, capability_dependencies=deps,
                                capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())):
            bound = bind_semantic_program_runtime(changed, capability_registry=self.registry,
                                                  profile="commander_review")
            self.assertFalse(bound["strict"], bound)
        assignments = [(source, "B")]
        if second:
            assignments.append((self.place_attacker(game, name="Grizzly Bears"), "C"))
        self.prepare(game)
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        self.attack(game, assignments)
        return game

    def reject(self, game, actor, **payload):
        before = authoritative_state_hash(game.state)
        result = scenario.rejected_action_without_message(self, game.act, actor, {"action_id": "choose", **payload})
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_klauth_split_and_replay(self):
        from quorune.mana_restriction_model import canonical_mana_spend_restriction

        game = self.start("Klauth, Unrivaled Ancient", "mana.production.retained_attacking_power", 50810731, True)
        self.assertEqual(self.resolve(game).kind, "semantic.choice")
        self.reject(game, "pilot:B", mana={"R": 6})
        self.reject(game, "pilot:A", mana={"G": 7})
        self.reject(game, "pilot:A", mana={"G": 2, "R": 3})
        game = self.replay(game, load=True)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "mana": {"G": 2, "R": 4}})
        self.settle(game)
        player = game.state.players["A"]
        self.assertEqual((2, 4), (player.mana_pool["G"], player.mana_pool["R"]))
        self.assertEqual({("end_of_turn", canonical_mana_spend_restriction((("spell", "any", ()),)))},
                         {(lot.retention, lot.restriction) for lot in mana_provenance_lots(player)})
        self.replay(game, load=True)

    def test_tanuki_attack_and_replay(self):
        game = self.start("Tanuki Transplanter", "mana.production.retained_attacker_power", 50810732, True)
        self.assertEqual(game.state.players["A"].mana_pool["G"], 0)
        self.settle(game)
        self.assertEqual(game.state.players["A"].mana_pool["G"], 2)
        self.assertEqual({lot.retention for lot in mana_provenance_lots(game.state.players["A"])}, {"end_of_turn"})
        self.replay(game, load=True)

    def test_neheb_discard_and_replay(self):
        game = self.start("Neheb, Dreadhorde Champion", "mana.production.retained_discard_count", 50810733)
        self.until(game, lambda s: s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "semantic.choice")
        hand = game.state.players["A"].zones["hand"]
        refs = [game.state.cards[key].ref for key in hand[:2]]
        self.assertEqual(len(refs), 2)
        self.reject(game, "pilot:B", cards=refs)
        self.reject(game, "pilot:A", cards=refs[:1] * 2)
        game = self.replay(game, load=True)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "cards": refs})
        self.settle(game)
        player = game.state.players["A"]
        self.assertEqual(player.mana_pool["R"], 2)
        self.assertEqual(len(hand), len(player.zones["hand"]))
        self.assertEqual({lot.retention for lot in mana_provenance_lots(player)}, {"end_of_turn"})
        self.replay(game, load=True)
