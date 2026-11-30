from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import TURN_STEPS
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.saga_progression import dispatch_saga_chapters
from quorune.trigger_processing import enqueue_trigger_batch
from scripts.build_test_database import build_fixture_database


CARD = "Summon: Knights of Round"


class CreatureSagaStatCounterSetTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "creature-saga-stat-counter.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([fixtures / name for name in (
            "bound-effect-program-cards.json", "creature-saga-stat-counter-set-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Final Saga creature set", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def arrange_final_chapter(self, seed, *, prevent=False, exile=False):
        game = self.session(seed)
        engine = game.engine
        source = self.add(engine, CARD)
        yours = self.add(engine, "Generic Bound Body", ref="chapter-creature")
        shroud = self.add(engine, "Simic Sky Swallower")
        foreign = self.add(engine, "Generic Bound Body", seat="C", ref="opposing-creature")
        hidden = self.add(engine, "Unsummon", seat="D", zone="hand", ref="hidden-saga-control")
        answer = None
        if prevent:
            self.add(engine, "Solemnity", seat="B")
        if exile:
            answer = self.add(engine, "Swords to Plowshares", seat="B", zone="hand")
            self.add(engine, "Generic Bound Plains", seat="B", ref="swords-mana")
        self.assert_closed(game, source)
        self.prepare(game)
        source.counters["lore"] = 5 if prevent else 4
        if prevent:
            pending = []
            dispatch_saga_chapters(engine, source, previous_lore=4, trigger_batch=pending)
            self.assertEqual(1, len(pending))
            enqueue_trigger_batch(engine, pending)
        else:
            step_index, = (index for index, (_, step) in enumerate(TURN_STEPS) if step == "draw")
            game.state.phase_index = step_index
            game.state.phase, game.state.step = TURN_STEPS[step_index]
        engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.priority_player = None
        game.state.priority_passes = []
        engine._grant_priority("A")
        engine.pump()
        self.checkpoint(game)
        self.until(game, lambda current: any(item.context.get("event") == "saga.chapter.5" for item in current.state.stack))
        self.assertEqual("priority", game.state.pending_decision.kind)
        return game, source, yours, shroud, foreign, hidden, answer

    def test_original_final_chapter_affects_one_untargeted_other_creature_set(self):
        game, source, yours, shroud, foreign, hidden, _ = self.arrange_final_chapter(648101)
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(4, game.engine._numeric_stat(yours.object_id, "power"))
        self.assertEqual(8, game.engine._numeric_stat(shroud.object_id, "power"))
        self.assertEqual(2, game.engine._numeric_stat(foreign.object_id, "power"))
        for card in (yours, shroud):
            self.assertEqual(1, game.state.cards[card.object_id].counters["indestructible"])
        self.assertNotIn("indestructible", game.state.cards[foreign.object_id].counters)
        self.until(game, lambda current: current.state.active_player != "A")
        self.assertEqual(2, game.engine._numeric_stat(yours.object_id, "power"))
        self.assertEqual(1, game.state.cards[yours.object_id].counters["indestructible"])
        self.replay(game, load=True)

    def test_original_final_result_survives_source_exile_and_counter_prevention_is_independent(self):
        for index, prevent in enumerate((False, True)):
            with self.subTest(prevent=prevent):
                game, source, yours, shroud, _, _, answer = self.arrange_final_chapter(648102 + index,
                    prevent=prevent, exile=not prevent)
                if answer is not None:
                    self.cast(game, "B", answer, (source.ref,))
                    self.resolve_top(game)
                    self.assertEqual("exile", game.state.cards[source.object_id].zone)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(4, game.engine._numeric_stat(yours.object_id, "power"))
                for card in (yours, shroud):
                    self.assertEqual(int(not prevent), game.state.cards[card.object_id].counters.get("indestructible", 0))
                self.replay(game, load=True)

    def test_original_first_chapter_uses_the_existing_knight_creation_owner(self):
        game = self.session(648105)
        card = self.add(game.engine, CARD, zone="hand")
        self.assert_closed(game, card)
        self.prepare(game, mana={"C": 12, "W": 3})
        self.checkpoint(game)
        self.cast(game, "A", card)
        self.assertIsNone(self.resolve(game))
        knights = [token for token in game.state.cards.values() if token.is_token and token.controller == "A"]
        self.assertEqual(3, len(knights))
        for token in knights:
            types, subtypes, _ = game.engine._effective_type_parts(token)
            self.assertIn("creature", types)
            self.assertIn("knight", subtypes)
            self.assertEqual(2, game.engine._numeric_stat(token.object_id, "power"))
        self.replay(game, load=True)

    def test_original_chapter_does_not_admit_unrepresented_scope_or_counter(self):
        card = self.db.lookup(CARD, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        self.assertEqual("exact", compile_oracle_card(card, **options).status)
        for source, mutated in (("Other creatures", "All creatures"), ("indestructible counter", "lifelink counter")):
            with self.subTest(source=source):
                changed = replace(card, oracle_text=card.oracle_text.replace(source, mutated))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)
