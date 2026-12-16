from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
import test_reanimation_followup as linked
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.native_rules import native
from quorune.record import authoritative_state_hash
from quorune.rules.reanimation_followup import QUALITY_CAPABILITY

SPELLS = ("Grave Upheaval", "Rise from the Grave", "Fated Return")


class ReturnedCreatureTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = linked.ReanimationFollowupNativeTests.session
    add = linked.ReanimationFollowupNativeTests.add
    checkpoint = linked.ReanimationFollowupNativeTests.checkpoint
    resolve = linked.ReanimationFollowupNativeTests.resolve
    replay = linked.ReanimationFollowupNativeTests.replay
    prepare = linked.ReanimationFollowupNativeTests.prepare
    cast = linked.ReanimationFollowupNativeTests.cast
    assert_closed = linked.ReanimationFollowupNativeTests.assert_closed
    reject = linked.ReanimationFollowupNativeTests.reject

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        path = Path(cls.temporary.name) / "qualities.sqlite3"
        linked.build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "reanimation-followup-cards.json",
            "precons-wave2-cards.json",
        )], path)
        cls.db = linked.CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = linked.load_default_capability_registry()
        cls.deck = linked.DeckDefinition("Returned creature", [
            linked.DeckEntry("Generic Bound Commander", 1, "commander"),
            linked.DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def setup_return(self, name, *, active="A"):
        game = self.session(81510 + SPELLS.index(name))
        spell = self.add(game.engine, name, zone="hand")
        target = self.add(game.engine, "Generic Bound Body", zone="graveyard", seat="B")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        self.assert_closed(game, spell)
        self.prepare(game, actor="A", active=active, mana={"B": 3, "C": 4, "R": 1, "W": 1})
        self.checkpoint(game)
        return game, spell, target, blink

    def test_raise_normal_action(self):
        for name in SPELLS:
            with self.subTest(name=name):
                game, spell, target, blink = self.setup_return(name)
                original = game.engine._effective_card_data(target)
                self.cast(game, "A", spell, [target.ref])
                choice = self.resolve(game)
                current = game.state.cards[target.object_id]
                self.assertEqual(("battlefield", "A"), (current.zone, current.controller))
                self.assertFalse(game.state.delayed_triggers)
                if name == "Rise from the Grave":
                    data = game.engine._effective_card_data(current)
                    self.assertIn("Zombie", data["type_line"])
                    self.assertTrue(set(original["type_line"].split()) <= set(data["type_line"].split()))
                    self.assertEqual((set(original.get("colors") or ()) - {"C"}) | {"B"}, set(data["colors"]))
                else:
                    keyword = "haste" if name == "Grave Upheaval" else "indestructible"
                    self.assertIn(keyword, game.engine._combat_keywords(current))
                if name == "Fated Return":
                    self.assertEqual("semantic.choice", choice.kind)
                    continue
                self.assertIsNone(choice)
                self.cast(game, "A", blink, [current.ref])
                self.assertIsNone(self.resolve(game))
                current = game.state.cards[target.object_id]
                self.assertNotIn("haste", game.engine._combat_keywords(current))
                self.assertNotIn("Zombie", game.engine._effective_card_data(current)["type_line"])
                self.replay(game, load=True)

    def test_raise_rejection(self):
        for name in SPELLS:
            with self.subTest(name=name):
                game, spell, _, blink = self.setup_return(name)
                before = authoritative_state_hash(game.state)
                self.reject(game, "A", action_id=f"cast:{spell.ref}", pay="auto", targets=[blink.ref])
                self.assertEqual(before, authoritative_state_hash(game.state))

    def test_raise_rollback_replay(self):
        game, spell, target, _ = self.setup_return("Fated Return")
        self.cast(game, "A", spell, [target.ref])
        decision = self.resolve(game)
        first, second = decision.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["legal_refs"]
        game = self.replay(game, load=True)
        for seat in "BCD":
            for ref in (first, second):
                self.assertNotIn(ref, json.dumps(game.packet(f"pilot:{seat}", full=True)))
        command = {"action_id": "choose", "cards": {"top": [second], "bottom": [first]}}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertFalse(game.act("pilot:A", {**command, "cards": {"top": [second], "bottom": [second]}}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertTrue(game.act("pilot:A", command).ok)
        self.assertEqual(first, game.state.cards[game.state.players["A"].zones["library"][0]].ref)
        self.replay(game, load=True)
        game, spell, target, _ = self.setup_return("Fated Return", active="B")
        self.cast(game, "A", spell, [target.ref])
        self.assertIsNone(self.resolve(game))
        self.assertIn("indestructible", game.engine._combat_keywords(game.state.cards[target.object_id]))
        self.replay(game, load=True)

    def test_raise_withdrawal(self):
        for name in SPELLS:
            game, spell, _, _ = self.setup_return(name)
            program, = [p for p in game.engine.semantics.programs_for_oracle(spell.oracle_id) if p.event == "resolve"]
            self.assertIn(QUALITY_CAPABILITY, program.capability_dependencies)
            deps = tuple(k for k in program.capability_dependencies if k != QUALITY_CAPABILITY)
            mutant = replace(program, capability_dependencies=deps,
                             capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
            binding = bind_semantic_program_runtime(mutant, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(binding["strict"])
            self.assertIn(f"capability:undeclared_runtime_dependency:{QUALITY_CAPABILITY}", binding["blockers"])

    def test_raise_mutation(self):
        from quorune.compiler import resolution_effect_templates as owner
        text = "Put target creature card from a graveyard onto the battlefield under your control. It gains haste."
        card = linked.record(text, "Sorcery")
        self.assertEqual("exact", linked.compile_oracle_card(
            card, capability_registry=self.registry, capability_profile="commander_review").status)
        compilers = tuple(fn for fn in owner._DIRECT_RESOLUTION_EFFECT_COMPILERS
                          if fn is not owner.fixed_reanimation_followup_template)
        with patch.object(owner, "_DIRECT_RESOLUTION_EFFECT_COMPILERS", compilers):
            self.assertNotEqual("exact", linked.compile_oracle_card(
                card, capability_registry=self.registry, capability_profile="commander_review").status)
        self.assertIsNone(owner.fixed_reanimation_followup_template(text.replace("haste.", "haste until end of turn.")))

    def test_raise_native_parity(self):
        plan = native.reanimation_qualities
        self.assertEqual(("Haste", 0), plan("haste", True, False, 2, 3, True))
        rider = "indestructible_own_turn_scry"
        self.assertEqual(("Indestructible", 0), plan(rider, True, False, 2, 3, False))
        self.assertEqual((None, 2), plan(rider, False, False, 2, 3, True))
        self.assertEqual((None, 2), plan(rider, True, False, 2, 5, True))
        with self.assertRaises(ValueError):
            plan("temporary", True, False, 2, 3, True)
