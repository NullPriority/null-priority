"""One private draw follows each committed scry or surveil by Matoya's controller."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.event_subscriptions import FixedEventSubscriptionSet
from scripts.build_test_database import build_fixture_database


MATOYA = "Matoya, Archon Elder"
COMMANDER = "Isamaru, Hound of Konda"


class MatoyaArchonElderTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {COMMANDER},
            "shared-card-records.json": {"Consider", "Opt"},
        }
        files = [ROOT / "tests/fixtures/matoya-archon-elder-cards.json"]
        for basename, names in support.items():
            data = json.loads((ROOT / "tests/fixtures" / basename).read_bytes())
            records = data["cards"]
            if isinstance(records, dict):
                records = records.values()
            cards = [row for row in records if row.get("name") in names]
            assert names == {row["name"] for row in cards}
            ids = {row["oracle_id"] for row in cards}
            data["cards"] = cards
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            path = folder / basename
            path.write_text(json.dumps(data), encoding="utf-8")
            files.append(path)
        db = folder / "matoya-archon-elder.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(MATOYA, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def test_matoya_draws_after_each_controller_choice_without_leaking_the_looked_card(self):
        game = self.session(9173260)
        source = self.add(game.engine, MATOYA, ref="matoya-observer")
        opt = self.add(game.engine, "Opt", zone="hand", ref="matoya-controller-scry")
        consider = self.add(game.engine, "Consider", zone="hand", ref="matoya-controller-surveil")
        foreign = self.add(game.engine, "Opt", seat="B", zone="hand", ref="matoya-other-scry")
        self.assert_closed(game, source)
        self.prepare(game, mana={"U": 2})
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        for spell, actor, other_partition, reserve in (
            (opt, "A", "bottom", {"U": 1}),
            (consider, "A", "graveyard", None),
            (foreign, "B", "bottom", None),
        ):
            self.cast_for(game, actor, spell, reserve=reserve)
            before_hand = len(game.state.players[actor].zones["hand"])
            decision = self.resolve(game)
            self.assertEqual(("semantic.choice", [actor]), (decision.kind, decision.actors))
            self.assertEqual(0, self.trigger_count(game, source))
            choose, = (item for item in decision.payload_by_actor[actor]["legal_actions"] if item["id"] == "choose")
            looked, = choose["choice_schema"]["legal_refs"]
            for seat in set("ABCD") - {actor}:
                packet = game.packet("pilot:" + seat, full=True)
                self.assertIsNone(packet["decision"])
                self.assertNotIn(looked, json.dumps(packet))
            command = {"action_id": "choose", "cards": {"top": [looked], other_partition: []}}
            unchanged = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:D", command).ok)
            self.assertEqual(unchanged, authoritative_state_hash(game.state))
            game = self.replay(game, load=True)
            result = game.act("pilot:" + actor, command)
            self.assertTrue(result.ok, result.summary)
            self.assertEqual(int(actor == "A"), self.trigger_count(game, source))
            self.settle(game)
            self.assertEqual(before_hand + 1 + int(actor == "A"), len(game.state.players[actor].zones["hand"]))
        self.replay(game, load=True)

    def test_matoya_uses_both_original_controller_library_occurrences_and_exact_draw(self):
        import _quorune_rules_native as native

        card = self.db.lookup(MATOYA, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = ir.faces[0].nodes
        subscriptions = FixedEventSubscriptionSet.from_condition(trigger.event_condition)
        self.assertEqual(("player.scried", "player.surveilled"),
                         tuple(entry.event for entry in subscriptions.subscriptions))
        for entry in subscriptions.subscriptions:
            self.assertEqual({"field": "player", "op": "eq", "value": "$source.controller"}, entry.condition)
        self.assertEqual(({"op": "draw", "player": "$controller", "count": 1, "private": True},), trigger.effects)
        matcher = native.native_controller_scry_or_surveil_draw
        self.assertFalse(matcher("Whenever a player scries or surveils, draw a card."))
        with patch.object(native, "native_controller_scry_or_surveil_draw", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
