from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.end_step_draw_then_damage import CAPABILITY, runtime_dependencies
from scripts.build_test_database import build_fixture_database


class EndStepDrawThenDamageTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "end-step-draw-then-damage.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/end-step-draw-then-damage-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Original end-step player's draw and damage", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_native_original_requires_the_draw_before_its_exact_damage_result(self):
        game = self.session(37620001)
        source = self.add(game.engine, "Fevered Visions")
        record = self.db.lookup(source.printed_name, fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = (node for node in ir.faces[0].nodes if node.event == "step.begin")
                self.assertIn(CAPABILITY, node.capability_dependencies)
                with patch("quorune.native_rules.native.is_end_step_draw_then_opponent_hand_damage_text", return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)
        program, = (program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if program.event == "step.begin")
        with self.assertRaisesRegex(ValueError, "complete ordered effects"):
            runtime_dependencies(replace(program, effects=tuple(reversed(program.effects))))

    def test_actual_end_step_checks_hand_after_draw_even_when_enchantment_has_left(self):
        cases = (("A", 4, False, 0), ("D", 2, False, 0), ("D", 4, True, 2))
        for index, (seat, size, remove, expected_damage) in enumerate(cases):
            with self.subTest(seat=seat, size=size, remove=remove):
                game = self.session(37620010 + index)
                source = self.add(game.engine, "Fevered Visions")
                removal = self.add(game.engine, "Disenchant", seat=seat, zone="hand") if remove else None
                if remove:
                    for land_index in range(2):
                        self.add(game.engine, "Plains", seat=seat, ref=f"visions-removal-mana-{land_index}")
                hand = game.state.players[seat].zones["hand"]
                spare = [object_id for object_id in hand if removal is None or object_id != removal.object_id]
                for object_id in spare[:len(hand) - size]:
                    game.engine.move_card(object_id, "library", position="bottom", log=False, semantic_events=False)
                self.assert_closed(game, source)
                self.prepare(game, actor=seat, active=seat)
                game.state.last_normal_turn_player = seat
                self.checkpoint(game)
                life = game.state.players[seat].life

                self.until(game, lambda current: self.trigger_count(current, source) == 1)
                if removal is not None:
                    self.cast_for(game, seat, removal, [source.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                self.assertEqual(size - int(remove), len(game.state.players[seat].zones["hand"]))
                self.assertEqual(life, game.state.players[seat].life)

                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual(size - int(remove) + 1, len(game.state.players[seat].zones["hand"]))
                self.assertEqual(life - expected_damage, game.state.players[seat].life)
                self.replay(game, load=True)
