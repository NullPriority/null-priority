from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.query_effect_amount_model import CastXAmountSpec
from quorune.record import authoritative_state_hash
from quorune.rules.announced_x_modal import (
    COMMANDER_CAST_X_DRAW_MILL_CAPABILITY, commander_cast_x_draw_mill_matches,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.modal_selection import COMMANDER_CAST_BOTH_MODES_CAPABILITY
from scripts.build_test_database import build_fixture_database

CARD = "Drown in Dreams"
PROFILE = "commander_review"
BOTH = ["mode_1", "mode_2"]


class CommanderCastXDrawMillModeTests(InheritedNativeFixture, TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "commander-cast-x-draw-mill.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([fixtures / name for name in (
            "drown-in-dreams-cards.json", "commander-cast-both-modes-cards.json", "ability-source-counter-cards.json",
        )], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Commander X draw and mill", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def commander(self, game, owner):
        card, = (card for card in game.state.cards.values() if card.owner == owner and card.is_commander)
        return card

    def lend_commander(self, game, owner="B"):
        commander = self.commander(game, owner)
        return game.engine.move_card(commander.object_id, "battlefield", controller="A", log=False)

    def start(self, game, spell, x, *, white=0):
        self.assert_closed(game, spell)
        self.prepare(game, mana={"C": 2 + x, "U": 1, **({"W": white} if white else {})})

    def offer(self, game, spell):
        self.priority(game, "A")
        return self.action(game, "A", spell)

    def announce(self, offer, x, modes, targets):
        return {"action_id": offer["id"], "modes": modes, "x": x, "targets": targets, "pay": "auto"}

    def reject(self, game, command, *, seat="A"):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def cast_modes(self, game, command):
        receipt = game.act("pilot:A", command)
        self.assertTrue(receipt.ok, receipt.summary)
        return game.state.stack[-1]

    def top(self, game, seat, count):
        return tuple(reversed(game.state.players[seat].zones["library"][-count:]))

    def locations(self, game, objects):
        return [game.state.cards[object_id].zone for object_id in objects]

    def test_actual_borrowed_commander_locks_both_modes_and_same_player_draws_before_milling(self):
        game = self.session(2050101)
        host = game.engine
        spell = self.add(host, CARD, zone="hand")
        response = self.add(host, "Act of Aggression", seat="B", zone="hand")
        self.assert_closed(game, response)
        commander = self.lend_commander(game)
        self.assertEqual(("B", "A", "battlefield"), (commander.owner, commander.controller, commander.zone))
        self.start(game, spell, 2)
        game.state.players["B"].mana_pool["R"] = 5
        cards = self.top(game, "B", 7)
        drawn = [game.state.cards[object_id].ref for object_id in cards[:2]]
        self.checkpoint(game)

        offer = self.offer(game, spell)
        self.assertEqual(2, offer["target_schema"]["max_modes"])
        command = self.announce(offer, 2, ["mode_2", "mode_1"], ["B", "B"])
        self.reject(game, {**command, "targets": ["B"]})
        self.reject(game, command, seat="C")
        original = self.cast_modes(game, command)
        self.assertEqual((BOTH, 2, ["B", "B"]), (original.modes, original.x_value, original.targets))
        self.priority(game, "B")
        offer = self.action(game, "B", response)
        mana_only, = (item for item in offer["cost_options"] if not item.get("additional_life"))
        retaliation = game.act("pilot:B", {
            "action_id": offer["id"], "cost_option": mana_only["id"], "pay": "auto", "targets": [commander.ref],
        })
        self.assertTrue(retaliation.ok, retaliation.summary)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[commander.object_id].controller)
        self.assertEqual((BOTH, 2), (game.state.stack[-1].modes, game.state.stack[-1].x_value))
        self.resolve_top(game)

        self.assertEqual(["hand"] * 2 + ["graveyard"] * 4 + ["library"], self.locations(game, cards))
        for seat in "ACD":
            view = str(game.packet("pilot:" + seat, full=True))
            for reference in drawn:
                self.assertNotIn(reference, view)
        self.replay(game, load=True)

    def test_actual_copy_retains_paid_x_and_both_modes_with_independent_new_players(self):
        game = self.session(2050102)
        host = game.engine
        spell = self.add(host, CARD, zone="hand")
        copier = self.add(host, "Twincast", seat="D", zone="hand")
        self.assert_closed(game, copier)
        self.lend_commander(game, owner="A")
        self.assertEqual("command", self.commander(game, "D").zone)
        self.start(game, spell, 3)
        game.state.players["D"].mana_pool["U"] = 2
        b = self.top(game, "B", 4)
        c = self.top(game, "C", 10)
        d = self.top(game, "D", 7)
        self.checkpoint(game)
        original = self.cast_modes(game, self.announce(self.offer(game, spell), 3, BOTH, ["B", "C"]))
        self.cast_for(game, "D", copier, [original.ref])
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["D"]), (decision.kind, decision.actors))
        game = self.replay(game, load=True)
        retargeted = game.act("pilot:D", {"action_id": "choose", "targets": ["C", "D"]})
        self.assertTrue(retargeted.ok, retargeted.summary)
        copy = game.state.stack[-1]
        self.assertEqual(("spell_copy", "D", BOTH, 3, ["C", "D"]),
                         (copy.kind, copy.controller, copy.modes, copy.x_value, copy.targets))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.resolve_top(game)
        self.assertEqual(["hand"] * 3 + ["library"], self.locations(game, b))
        self.assertEqual(["hand"] * 3 + ["graveyard"] * 6 + ["library"], self.locations(game, c))
        self.assertEqual(["graveyard"] * 6 + ["library"], self.locations(game, d))
        self.replay(game, load=True)

    def test_commander_spell_on_stack_keeps_one_mode_and_zero_x_keeps_target(self):
        game = self.session(2050103)
        spell = self.add(game.engine, CARD, zone="hand")
        commander = self.commander(game, "A")
        self.start(game, spell, 0, white=1)
        cards = self.top(game, "B", 3)
        self.checkpoint(game)
        offer = self.offer(game, spell)
        self.assertEqual(1, offer["target_schema"]["max_modes"])
        self.reject(game, self.announce(offer, 0, BOTH, ["B", "C"]))
        self.cast_for(game, "A", commander)
        self.assertEqual("stack", game.state.cards[commander.object_id].zone)
        offer = self.offer(game, spell)
        self.assertEqual(1, offer["target_schema"]["max_modes"])
        self.reject(game, self.announce(offer, 0, BOTH, ["B", "C"]))
        self.reject(game, self.announce(offer, 0, ["mode_2"], []))
        original = self.cast_modes(game, self.announce(offer, 0, ["mode_2"], ["B"]))
        self.assertEqual((0, ["B"]), (original.x_value, original.targets))
        self.resolve_top(game)
        self.assertEqual(["library"] * 3, self.locations(game, cards))
        self.assertEqual("stack", game.state.cards[commander.object_id].zone)
        self.replay(game, load=True)

    def test_illegal_draw_target_keeps_the_independent_mill_target_and_twice_x(self):
        game = self.session(2050104)
        spell = self.add(game.engine, CARD, zone="hand")
        self.lend_commander(game, owner="A")
        self.start(game, spell, 2)
        cards = self.top(game, "C", 5)
        self.checkpoint(game)
        self.cast_modes(game, self.announce(self.offer(game, spell), 2, BOTH, ["B", "C"]))
        self.priority(game, "B")
        conceded = game.act("pilot:B", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertTrue(conceded.ok, conceded.summary)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(["graveyard"] * 4 + ["library"], self.locations(game, cards))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def test_exact_mode_scope_and_runtime_dependency_fail_closed(self):
        game = self.session(2050105)
        spell = self.add(game.engine, CARD, zone="hand")
        self.assert_closed(game, spell)
        card = self.db.by_oracle_id(spell.oracle_id)

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)

        ir = compile_card(card)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(card.oracle_text, card.oracle_text[node.span.start:node.span.end])
        self.assertTrue(commander_cast_x_draw_mill_matches(node.target_schema))
        self.assertIn(COMMANDER_CAST_X_DRAW_MILL_CAPABILITY, node.capability_dependencies)
        self.assertIn(COMMANDER_CAST_BOTH_MODES_CAPABILITY, node.capability_dependencies)
        modes = node.target_schema["modes"]
        self.assertEqual(CastXAmountSpec(), CastXAmountSpec.from_dict(modes["mode_1"]["effects"][0]["count"]))
        self.assertEqual(CastXAmountSpec(coefficient=2, schema_version=2),
                         CastXAmountSpec.from_dict(modes["mode_2"]["effects"][0]["count"]))
        for old, new in (
            ("Target player draws", "Target opponent draws"),
            ("twice X", "three times X"),
            ("you control a commander", "you control a legendary creature"),
        ):
            with self.subTest(variant=new):
                candidate = replace(card, oracle_text=card.oracle_text.replace(old, new))
                self.assertTrue(compile_card(candidate).material_residuals)

        program, = game.engine.semantics.programs_for_oracle(spell.oracle_id)
        altered = deepcopy(program.target_schema)
        altered["modes"]["mode_2"]["effects"][0]["count"]["coefficient"] = 3
        deps = tuple(item for item in program.capability_dependencies if item != COMMANDER_CAST_X_DRAW_MILL_CAPABILITY)
        omitted = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        verdict = bind_semantic_program_runtime(omitted, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(verdict["strict"], verdict)
        self.assertIn(f"capability:undeclared_runtime_dependency:{COMMANDER_CAST_X_DRAW_MILL_CAPABILITY}",
                      verdict["blockers"])
        verdict = bind_semantic_program_runtime(replace(program, target_schema=altered),
                                               capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(verdict["strict"], verdict)
        with patch("quorune.compiler.whole_modal_templates.commander_cast_x_draw_mill_matches", return_value=False):
            self.assertTrue(compile_card(card).material_residuals)
