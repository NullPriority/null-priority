"""Independent occurrence, zone and timing checks for CR 702."""
import json
from pathlib import Path
import unittest

from common import ROOT
from quorune.carddb import CardDatabase
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database
from tests import test_announced_reinforce as reinforce
from tests import test_gravestorm as storm
from tests import test_leveler_bands as leveler


class KeywordWindows(unittest.TestCase):
    def fixture(self, case):
        class LocalFixture(case):
            pass

        LocalFixture.setUpClass()
        self.addCleanup(LocalFixture.tearDownClass)
        return LocalFixture()

    def test_level_up_cannot_respond_even_to_itself(self):
        f = self.fixture(leveler.LevelerBandRuntimeTests)
        game = f.session(2688701, players=4)
        mage = f.add_card(game, name="Brimstone Mage", ref="mage")
        f.prepare_priority(game)
        ability, = (a for a in game.engine._activated_abilities(mage)
                    if "level counter" in a.effect_text)
        command = {"action_id": f"activate:{mage.ref}:{ability.ability_id}"}
        for previous in (0, 1):
            result = game.act("pilot:A", command)
            self.assertTrue(result.ok, result.summary)
            f.pass_until(game, lambda: tuple(game.pending_principals()) == ("pilot:A",))
            self.assertEqual(1, len(game.state.stack))
            self.assertEqual(previous, game.state.cards[mage.object_id].counters.get("level", 0))
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:A", command).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            f.pass_until(game, lambda: not game.state.stack)
            self.assertEqual(previous + 1, game.state.cards[mage.object_id].counters["level"])

    def test_reinforce_hydra_only_from_hand_with_mana_available(self):
        f = self.fixture(reinforce.AnnouncedReinforceTests)
        game = f.session(2687701)
        hydras = {zone: f.add(game.engine, reinforce.NAMES[1], zone=zone, ref="hydra-" + zone)
                  for zone in ("hand", "battlefield", "graveyard", "exile")}
        hydras["battlefield"].counters["+1/+1"] = 3
        bear = f.add(game.engine, "Grizzly Bears", seat="D")
        f.prepare(game, mana={"C": 2, "G": 2})
        f.checkpoint(game)
        hand = hydras["hand"]
        offer = f.offer(game, hand)
        legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        for zone in ("battlefield", "graveyard", "exile"):
            card = game.state.cards[hydras[zone].object_id]
            self.assertEqual(zone, card.zone)
            forged = offer["id"].replace("activate:" + hand.ref + ":", "activate:" + card.ref + ":")
            self.assertNotIn(forged, {row["id"] for row in legal})
            f.reject(game, "A", {"action_id": forged, "x": 2, "targets": [bear.ref], "pay": "auto"})
        f.activate(game, hand, 2, bear)
        self.assertIsNone(f.resolve(game))
        self.assertEqual(2, game.state.cards[bear.object_id].counters["+1/+1"])
        self.assertEqual("graveyard", game.state.cards[hand.object_id].zone)
        f.replay(game, load=True)

    def test_two_printed_gravestorm_triggers_recount_or_counter_independently(self):
        f = self.fixture(storm.GravestormNativeTests)
        # Rebuild only the fixture database. The second keyword goes through
        # ordinary compilation, trigger discovery, ordering and payment.
        folder = Path(f.temporary.name)
        from scripts.compact_ci_dependencies import read_card_fixture
        data = read_card_fixture(ROOT / "tests/fixtures/gravestorm-cards.json")
        source = next(row for row in data["cards"] if row["name"] == "Follow the Bodies")
        source["name"] = "Twin Investigation"
        source["oracle_id"] = "00000000-0000-4000-8000-000026869001"
        source["oracle_text"] = "Gravestorm\nGravestorm\nInvestigate."
        path = folder / "twins.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        database = folder / "twins.sqlite3"
        build_fixture_database([folder / "base.json", path], database)
        f.db = CardDatabase(database)
        self.addCleanup(f.db.close)
        for branch, expected in (("ordinary", 6), ("stifle", 3), ("late", 7)):
            with self.subTest(branch=branch):
                game = f.session(2686901)
                spell = f.add(game.engine, "Twin Investigation", zone="hand")
                wrath = f.add(game.engine, "Wrath of God", zone="hand")
                response = f.add(game.engine, "Stifle", seat="B", zone="hand")
                shatter = f.add(game.engine, "Shatter", seat="C", zone="hand")
                ring = f.add(game.engine, "Sol Ring", seat="D")
                secret = f.add(game.engine, "Counterspell", seat="D", zone="hand", ref="private-fourth")
                bears = [f.add(game.engine, "Grizzly Bears", seat=seat, ref="bear-" + seat)
                         for seat in "BCD"]
                f.assert_closed(game, spell)
                f.prepare(game, mana={"C": 4, "W": 2, "U": 1})
                game.state.players["B"].mana_pool.update({"U": 1})
                game.state.players["C"].mana_pool.update({"C": 1, "R": 1})
                f.checkpoint(game)
                f.cast_for(game, "A", wrath, reserve={"C": 2, "U": 1})
                self.assertIsNone(f.resolve(game))
                self.assertTrue(all(game.state.cards[c.object_id].zone == "graveyard" for c in bears))
                f.cast_for(game, "A", spell)
                self.assertEqual("trigger.order", game.state.pending_decision.kind)
                batch, = game.state.pending_trigger_batches
                refs = [item.ref for item in batch.items]
                self.assertEqual(2, len(set(refs)))
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {"action_id": "order", "triggers": refs[:1] * 2}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", {"action_id": "order", "triggers": refs})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(2, f.trigger_count(game, spell))
                if branch == "stifle":
                    f.cast_for(game, "B", response, [game.state.stack[-1].ref])
                    f.resolve_top(game)
                    self.assertEqual(1, f.trigger_count(game, spell))
                f.resolve_top(game)
                self.assertEqual(3, sum(i.kind == "spell_copy" for i in game.state.stack))
                for _ in range(3):
                    f.resolve_top(game)
                self.assertEqual(3, len(f.clues(game, "A")))
                if branch == "late":
                    f.cast_for(game, "C", shatter, [ring.ref])
                    f.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[ring.object_id].zone)
                game = f.replay(game, load=True)
                if branch != "stifle":
                    f.resolve_top(game)
                    self.assertEqual(expected - 3, sum(i.kind == "spell_copy" for i in game.state.stack))
                self.assertIsNone(f.resolve(game))
                self.assertEqual(expected + 1, len(f.clues(game, "A")))
                for seat in "ABC":
                    self.assertNotIn(secret.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
                f.replay(game, load=True)

    def test_rebound_rejects_substituted_cost_without_consuming_offer(self):
        from tests import test_grouped_choose_one_modes as modal

        f = self.fixture(modal.GroupedChooseOneNativeTests)
        game, spell, first, second, extras, _ = f.scene("It's Clobberin' Time!")
        f.cast_mode(game, spell, "mode_1", [first.ref, second.ref])
        self.assertIsNone(f.resolve(game))
        for _ in range(4):
            f.finish_turn(game)
        self.assertEqual("selection.exile_cast", f.resolve(game).kind)
        row = next(r for r in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal_actions"]
                   if r.get("choice") == "cast")
        command = {"action_id": row["id"], "choice": "cast", "modes": ["mode_2"],
                   "targets": [extras["artifact"].ref]}
        for option in ("flashback", "overload"):
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:A", dict(command, cost_option=option)).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        game = f.replay(game, load=True)
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(0, game.state.stack[-1].context["mana_spent_total"])
        self.assertIsNone(f.resolve(game))
        self.assertEqual("graveyard", game.state.cards[extras["artifact"].object_id].zone)
        f.replay(game, load=True)
