"""A legal opposing target loses life before the physical spell suspends."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase, CardRecord
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.cast_spell_suspend import (
    SELF_SUSPEND_CAPABILITY, cast_spell_suspend_node_capabilities, current_cast_suspended_exile,
)
from quorune.target_controller_reference import TARGET_CONTROLLER_INFORMATION_CAPABILITY
from scripts.build_test_database import build_fixture_database


CARD = "Suspended Sentence"
COMMANDER = "Generic Bound Commander"
BODY = (
    "Destroy target creature an opponent controls. That player loses 3 life. "
    "Exile Generic Terminal Suspend Fixture with three time counters on it."
)


class SuspendedSentenceCompilerTests(unittest.TestCase):
    def test_composition_requires_its_opposing_target_and_physical_source(self):
        record = CardRecord(
            oracle_id="fixture:targeted-terminal-suspend", name="Generic Terminal Suspend Fixture",
            mana_cost="{3}{B}", mana_value=4, type_line="Instant", oracle_text=BODY,
            power=None, toughness=None, loyalty=None, defense=None,
            colors=("B",), color_identity=("B",), keywords=(), produced_mana=(),
            layout="normal", released_at="2026-01-01", legalities={"commander": "legal"},
            faces=(), raw={},
        )
        options = {
            "capability_registry": load_default_capability_registry(), "capability_profile": "commander_review",
        }
        compiled = compile_oracle_card(record, **options)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        node, = compiled.faces[0].nodes
        self.assertEqual(("destroy", "lose_life", "exile"), tuple(effect["op"] for effect in node.effects))
        self.assertEqual("opponent", node.target_schema["controller_relation"])
        self.assertTrue({SELF_SUSPEND_CAPABILITY, TARGET_CONTROLLER_INFORMATION_CAPABILITY}
                        <= set(node.capability_dependencies))

        for unsupported in (
            BODY.replace("an opponent controls", "you control"),
            BODY.replace("That player", "Target opponent"),
            BODY.replace("Generic Terminal Suspend Fixture", "target spell"),
            BODY.replace("three time counters", "two time counters"),
        ):
            with self.subTest(oracle=unsupported):
                self.assertNotEqual("exact", compile_oracle_card(replace(record, oracle_text=unsupported), **options).status)
        first, life, terminal = node.effects
        for forged in ((first, {**life, "player": "$controller"}, terminal), (terminal, life, first)):
            self.assertEqual((), cast_spell_suspend_node_capabilities(
                effects=forged, target_schema=node.target_schema, mechanics=node.mechanics,
            ))


class SuspendedSentenceNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "suspended-sentence.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", fixtures / "suspended-sentence-cards.json",
        ], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            CARD, [DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30)], [COMMANDER],
        )

    def _scene(self, seed, victim_name, *, bounce=False):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, CARD, zone="hand", ref="sentence-source")
        own_creature = self.add(game.engine, "Generic Bound Body", ref="sentence-own-creature")
        victim = self.add(game.engine, victim_name, seat="B", ref="sentence-opposing-creature")
        self.assert_closed(game, spell)
        response = None
        if bounce:
            response = self.add(game.engine, "Unsummon", seat="B", zone="hand")
            self.assert_closed(game, response)
        self.prepare(game, mana={"C": 3, "B": 1})
        if bounce:
            game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        self.priority(game, "A")
        offered = self.action(game, "A", spell)
        self.assertIn(victim.ref, offered["target_schema"]["legal_refs"])
        self.assertNotIn(own_creature.ref, offered["target_schema"]["legal_refs"])
        before = authoritative_state_hash(game.state)
        rejected = game.act("pilot:A", {"action_id": offered["id"], "targets": [own_creature.ref], "pay": "auto"})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast_for(game, "A", spell, [victim.ref])
        return game, spell, victim, response

    def test_opposing_target_loses_life_and_physical_spell_suspends_even_if_destruction_fails(self):
        for index, (name, victim_zone) in enumerate((
            ("Generic Bound Body", "graveyard"), ("Darksteel Myr", "battlefield"),
        )):
            with self.subTest(victim=name):
                game, spell, victim, _ = self._scene(50260820 + index, name)
                original = game.state.cards[spell.object_id].logical_object_id
                life = {seat: game.state.players[seat].life for seat in "ABCD"}
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                live = game.state.cards[spell.object_id]
                self.assertEqual(("exile", 3, False), (live.zone, live.counters.get("time"), live.face_down))
                self.assertNotEqual(original, live.logical_object_id)
                self.assertIsNone(current_cast_suspended_exile(live))
                self.assertEqual(victim_zone, game.state.cards[victim.object_id].zone)
                life["B"] -= 3
                self.assertEqual(life, {seat: game.state.players[seat].life for seat in "ABCD"})
                self.replay(game, load=True)

    def test_wholly_illegal_target_skips_life_loss_and_self_exile(self):
        game, spell, victim, response = self._scene(50260822, "Generic Bound Body", bounce=True)
        life = game.state.players["B"].life
        self.cast_for(game, "B", response, [victim.ref])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[victim.object_id].zone)
        live = game.state.cards[spell.object_id]
        self.assertEqual("graveyard", live.zone)
        self.assertNotIn("time", live.counters)
        self.assertEqual(life, game.state.players["B"].life)
        self.replay(game, load=True)
