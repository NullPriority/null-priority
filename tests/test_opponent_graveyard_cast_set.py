from dataclasses import replace
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_targeted_graveyard_cast as casts
from test_controller_creature_keyword_absence import register_card
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.targeted_graveyard_cast_model import OPPONENT_CAST_CAPABILITY
from scripts.build_test_database import build_fixture_database


class OpponentCastTests(InheritedNativeFixture, unittest.TestCase):
    _accept = casts.TargetedGraveyardCastRuntimeTests._accept
    _choice = casts.TargetedGraveyardCastRuntimeTests._choice
    name = "Diluvian Primordial"

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "opponent-casts.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "targeted-graveyard-cast-cards.json",
            "precons-finish-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Opponent spells", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_entry_cast_per_opponent(self):
        record = self.db.lookup(self.name, fuzzy=False)
        self.assertEqual("f21ce158-2925-4658-ab7b-b73718d31965", record.oracle_id)

        def compile_entry(card):
            return compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")

        self.assertEqual("exact", compile_entry(record).status)
        self.assertNotEqual("exact", compile_entry(replace(
            record, oracle_text=record.oracle_text.replace("one target", "two target"))).status)
        with patch("quorune.compiler.targeted_graveyard_cast_templates.source_entry_paid_graveyard_cast_template",
                   return_value=None):
            self.assertNotEqual("exact", compile_entry(record).status)
        report, semantics = register_card(self.db, self.registry, record.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = [row for row in semantics.programs_for_oracle(record.oracle_id)
                    if OPPONENT_CAST_CAPABILITY in row.capability_dependencies]
        remaining = tuple(dep for dep in program.capability_dependencies if dep != OPPONENT_CAST_CAPABILITY)
        closure = self.registry.closure(remaining, profile="commander_review").to_dict()
        withdrawn = replace(program, capability_dependencies=remaining, capability_closure=closure,
                            provenance={**program.provenance, "capability_closure_fingerprint": closure["fingerprint"]})
        for changed in (withdrawn, replace(program, event="resolve"),
                        replace(program, effects=[{**program.effects[0], "exile_on_graveyard": False}])):
            self.assertFalse(bind_semantic_program_runtime(
                changed, capability_registry=self.registry, profile="commander_review")["strict"])

    def test_order_rejection_replay(self):
        game = self.session(1408291)
        source = self.add(game.engine, self.name, zone="hand")
        self.assert_closed(game, source)
        b, c, other = [self.add(game.engine, "Concentrate", seat=seat, zone="graveyard", ref="loan-" + str(i))
                       for i, seat in enumerate("BCB")]
        self.prepare(game, mana={"U": 2, "C": 5})
        self.checkpoint(game)
        self.cast_for(game, "A", source)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        targets = [{"group": "seat_b", "ref": b.ref}, {"group": "seat_c", "ref": other.ref}]
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": targets}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        targets[1]["ref"] = c.ref
        self._accept(game, targets=targets)
        options = self._choice(game)
        self.assertEqual({b.ref, c.ref}, {row["card"] for row in options})
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "choice": "cast",
                                             "cast": {"card": other.ref}}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self._accept(game, choice="cast", cast={"card": c.ref})
        game = self.replay(game, load=True)
        option, = game.packet("pilot:A", full=True)["decision"]["ctx"]["cast_options"]
        self.assertEqual(b.ref, option["card"])
        self._accept(game, choice="cast", cast={"card": b.ref})
        self.assertEqual([c.object_id, b.object_id], [row.card_object_id for row in game.state.stack])
        for card in (b, c):
            self.resolve(game)
            self.assertEqual("exile", game.state.cards[card.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[other.object_id].zone)
        self.replay(game, load=True)
