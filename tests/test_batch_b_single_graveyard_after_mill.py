"""Original mill sequence, public selection, provenance and replay witnesses."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.public_zone_moves import PublicBattlefieldController
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.graveyard_return_choices import EACH_GRAVEYARD_RETURN_FIELD
from quorune.semantic_runtime.zone_move_intent import MultiownerFrontFaceGraveyardReturnIntent
from scripts.build_test_database import build_fixture_database


class SingleGraveyardAfterMillWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "tidal-forager.json"
        common = {"mana_cost": "{1}", "cmc": 1, "colors": [], "color_identity": [],
                  "layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"}}
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000901189", "name": "Tidepool Recovery",
             "type_line": "Sorcery", "oracle_text": "Each player mills a card. Then you put one creature card from a graveyard onto the battlefield under your control."},
            {"oracle_id": "00000000-0000-4000-8000-000000901190", "name": "Mudflat Grazer",
             "type_line": "Creature — Goat", "power": "2", "toughness": "2", "oracle_text": ""},
            {"oracle_id": "00000000-0000-4000-8000-000000901191", "name": "Foundry Landmark",
             "type_line": "Artifact", "oracle_text": ""},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [],
                                       "cards": [{**common, **row} for row in cards]}), encoding="utf-8")
        path = folder / "tidepool.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Tidepool Recovery", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def _begin(self, seed, *, eligible=True):
        game = self.session(seed)
        spell = self.add(game.engine, "Tidepool Recovery", zone="hand")
        self.assert_closed(game, spell)
        unrelated = self.add(game.engine, "Foundry Landmark", seat="D", zone="graveyard", ref="TIDE-ARTIFACT")
        old = self.add(game.engine, "Mudflat Grazer", seat="C", zone="graveyard", ref="TIDE-OLD") if eligible else None
        new = self.add(game.engine, "Mudflat Grazer", seat="B", zone="library", ref="TIDE-FRESH") if eligible else None
        if new:
            self.assertEqual(new.object_id, game.state.players["B"].zones["library"][-1])
        scenario.prepare_checkpoint(self, game, mana={"C": 1})
        before = {seat: len(game.state.players[seat].zones["library"]) for seat in "ABCD"}
        self.cast(game, "A", spell)
        result = self.resolve(game)
        for seat, total in before.items():
            self.assertEqual(total - 1, len(game.state.players[seat].zones["library"]))
        return game, result, old, new, unrelated

    def test_one_total_after_mill_includes_old_and_fresh_rows_and_preserves_replay(self):
        for choose_old in (False, True):
            with self.subTest(choose_old=choose_old):
                game, choice, old, new, unrelated = self._begin(901189 + choose_old)
                self.assertEqual("semantic.choice", choice.kind)
                self.assertEqual(["pilot:A"], game.pending_principals())
                self.assertEqual("graveyard", game.state.cards[new.object_id].zone)
                self.assertEqual({old.ref, new.ref}, {card["id"] for card in game.packet("pilot:A", full=True)["decision"]["ctx"]["objects"]})
                packet = game.packet("pilot:A", full=True)["decision"]["ctx"]
                self.assertNotIn("graveyard_groups", packet)
                self.assertNotIn(unrelated.ref, {card["id"] for card in packet["objects"]})
                game = self.replay(game, load=True)
                selected, left = (old, new) if choose_old else (new, old)
                before = authoritative_state_hash(game.state)
                for actor, picks in (("A", []), ("A", [old.ref, new.ref]), ("A", [unrelated.ref]), ("B", [selected.ref])):
                    result = game.act("pilot:" + actor, {"action_id": "choose", "cards": picks})
                    self.assertFalse(result.ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                accepted = game.act("pilot:A", {"action_id": "choose", "cards": [selected.ref]})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertIsNone(self.resolve(game))
                card = game.state.cards[selected.object_id]
                self.assertEqual(("battlefield", selected.owner, "A"), (card.zone, card.owner, card.controller))
                self.assertEqual("graveyard", game.state.cards[left.object_id].zone)
                self.replay(game, load=True)

    def test_mill_without_a_creature_resolves_without_a_choice(self):
        game, choice, _, _, unrelated = self._begin(901191, eligible=False)
        self.assertIsNone(choice)
        self.assertEqual("graveyard", game.state.cards[unrelated.object_id].zone)
        self.replay(game, load=True)

    def test_malformed_program_and_stale_snapshot_cannot_choose(self):
        game = self.session(901192)
        spell = self.add(game.engine, "Tidepool Recovery", zone="hand")
        ir = compile_oracle_card(self.db.lookup("Tidepool Recovery"), capability_registry=self.registry,
            capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assert_closed(game, spell)
        program, = game.engine.semantics.programs_for_oracle(spell.oracle_id)
        mill, choice = program.effects
        self.assertEqual(("all_active_players", 2), (mill["scope"], choice[EACH_GRAVEYARD_RETURN_FIELD]))
        for effects in ((choice,), (choice, mill), ({**mill, "scope": "opponents"}, choice),
                        (mill, {**choice, EACH_GRAVEYARD_RETURN_FIELD: True}), (mill, {**choice, "player": "B"})):
            changed = replace(program, effects=effects)
            binding = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(binding["strict"], effects)

        game, _, old, _, _ = self._begin(901193)
        moved = game.state.cards[old.object_id]
        moved.zone_change_counter += 1
        before = authoritative_state_hash(game.state)
        rejected = game.act("pilot:A", {"action_id": "choose", "cards": [old.ref]})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual("graveyard", game.state.cards[old.object_id].zone)

    def test_actor_controller_mutant_is_observable(self):
        from quorune.semantic_choices.graveyard_return import complete_each_graveyard_return

        game, _, old, _, _ = self._begin(901194)

        def wrong_controller(continuation, response, query):
            result = complete_each_graveyard_return(continuation, response, query)
            intent, = result.intents
            self.assertIsInstance(intent, MultiownerFrontFaceGraveyardReturnIntent)
            return replace(result, intents=(replace(intent, battlefield_controller=PublicBattlefieldController.OWNER),))

        with patch("quorune.semantic_choices.graveyard_return.complete_each_graveyard_return", side_effect=wrong_controller) as changed:
            accepted = game.act("pilot:A", {"action_id": "choose", "cards": [old.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        changed.assert_called_once()
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("battlefield", "C"), (game.state.cards[old.object_id].zone, game.state.cards[old.object_id].controller))
