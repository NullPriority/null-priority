"""Resolution, disclosure and shuffle boundaries for private library searches."""

import json
from pathlib import Path
import unittest
from unittest.mock import patch

import test_target_pair_private_search as targeted

from common import ROOT
import test_conditional_search_placement as repeat
import test_library_search_dispatch_native as coordinated
from quorune.carddb import CardDatabase
from quorune.record import authoritative_state_hash
from quorune.semantic_runtime.entry_admission import battlefield_entry_admission
from scripts.build_test_database import build_fixture_database


class SearchClosureTests(unittest.TestCase):
    def driver(self, case, *fixtures):
        case.setUpClass()
        self.addCleanup(case.tearDownClass)
        driver = case()
        if fixtures:
            path = Path(case.temporary.name) / "combined.sqlite3"
            build_fixture_database([ROOT / "tests/fixtures" / (name + "-cards.json") for name in fixtures], path)
            driver.db = CardDatabase(path)
            self.addCleanup(driver.db.close)
        return driver

    def reject(self, game, player, ref):
        before = authoritative_state_hash(game.state)
        response = game.act("pilot:" + player, {"action_id": "choose", "search_cards": [ref]})
        self.assertFalse(response.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def start_claim(self, driver, game, source):
        driver.prepare(game, mana={"C": 2, "W": 1})
        driver.checkpoint(game)
        driver.begin(game, source)
        driver.optional(game, accept=True)

    def test_repeated_claim_cannot_replenish_or_notify_twice(self):
        driver = self.driver(repeat.ClaimJumperNativeTests, "bound-effect-program", "dealt-damage-recipient",
                             "claim-jumper", "archivist-of-oghma")
        game, source, _, _ = driver.scene(70123002)
        for name in ("Aven Mindcensor", "Archivist of Oghma"):
            driver.assert_closed(game, driver.add(game.engine, name, seat="B"))
        for i in range(5):
            added = driver.add(game.engine, "Generic Bound Plains", zone="library", ref=f"claim-{i}")
            added.known_to = []
            added.revealed_to = []
        count = game.state.players["A"].stats.get("shuffle_count", 0)
        self.start_claim(driver, game, source)
        window = {f"claim-{i}" for i in range(1, 5)}
        view = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual(window, {row["id"] for row in view["search_window"]})
        driver.search(game, ref="claim-4")
        driver.optional(game, accept=True)
        game = driver.replay(game, load=True)
        self.assertEqual(count, game.state.players["A"].stats.get("shuffle_count", 0))
        view = game.packet("pilot:A", full=True)["decision"]["ctx"]
        for field in ("search_window", "search_cards"):
            self.assertEqual(window - {"claim-4"}, {row["id"] for row in view[field]})
        for seat in "ABCD":
            self.assertNotIn("claim-0", json.dumps(game.packet("pilot:" + seat, full=True)))
        self.reject(game, "A", "claim-0")
        self.reject(game, "A", "claim-4")
        driver.search(game, ref="claim-3")
        self.assertEqual(count + 1, game.state.players["A"].stats.get("shuffle_count", 0))
        self.assertEqual([("B", "A")], [(item.controller, item.context["player"])
                                        for item in game.state.stack if item.context.get("event") == "library.searched"])
        life = game.state.players["B"].life
        hand = len(game.state.players["B"].zones["hand"])
        self.assertIsNone(driver.resolve(game))
        self.assertEqual(life + 1, game.state.players["B"].life)
        self.assertEqual(hand + 1, len(game.state.players["B"].zones["hand"]))
        driver.replay(game, load=True)

    def offer(self, driver, game, participants):
        driver.outcome(game, "A", "semantic.search")
        driver.choose(game, "A", search_cards=[])
        for seat in "BCD":
            driver.outcome(game, seat, "choice.apnap")
            self.assertNotIn("parallel_search_views", game.packet("pilot:D", full=True))
            driver.choose(game, seat, choice="search" if seat in participants else "decline")

    def test_optional_search_survives_prohibited_creature_land_entry(self):
        driver = self.driver(coordinated.OpponentLandSearchNativeTests, "bound-effect-program",
                             "library-search-rules", "bargain", "entry-x-result", "external-entry-tapped",
                             "creature-card-entry-admission")
        for prohibited, accept in ((True, True), (True, False), (False, True)):
            with self.subTest(prohibited=prohibited, accept=accept):
                objects = [("B", "Dryad Arbor", "library", "hidden-dryad")]
                if prohibited:
                    objects.append(("C", "Grafdigger's Cage", "battlefield", "entry-lock"))
                game, cards = driver.prepare_discovery(70123003, objects=objects)
                land = cards["hidden-dryad"]
                admission = battlefield_entry_admission(game.engine, land, "battlefield")
                self.assertEqual(prohibited, admission.prohibited)
                before = driver.shuffle_counts(game)
                self.offer(driver, game, "B" if accept else "")
                if accept:
                    driver.outcome(game, "B", "semantic.search")
                    game = driver.replay(game, load=True)
                    options = driver.context(game, "B")["search_cards"]
                    self.assertIn(land.ref, {row["id"] for row in options})
                    for seat in "ACD":
                        self.assertNotIn(land.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
                    driver.reject(game, "C", search_cards=[land.ref])
                    driver.choose(game, "B", search_cards=[land.ref])
                    driver.outcome(game, "A", "semantic.search")
                    driver.choose(game, "A", search_cards=[])
                self.assertIsNone(driver.resolve(game))
                self.assertEqual("battlefield" if accept and not prohibited else "library",
                                 game.state.cards[land.object_id].zone)
                self.assertEqual(before["B"] + int(accept), driver.shuffle_counts(game)["B"])
                if prohibited:
                    for seat in "ACD":
                        self.assertNotIn(land.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
                driver.replay(game, load=True)

    def test_simultaneous_inspection_without_early_commit(self):
        driver = self.driver(coordinated.OpponentLandSearchNativeTests)
        game, cards = driver.prepare_discovery(70123004, objects=(
            ("A", "Aven Mindcensor", "battlefield", "limit"),
            *((seat, "Generic Bound Plains", "library", f"private-{seat}-{i}") for seat in "BCD" for i in range(5)),
        ))
        self.offer(driver, game, "BD")
        driver.outcome(game, "B", "semantic.search")
        game = driver.replay(game, load=True)
        self.assertEqual(["pilot:B"], game.pending_principals())
        for seat in "BD":
            packet = game.packet("pilot:" + seat, full=True)
            views = packet["parallel_search_views"]
            self.assertEqual({seat}, set(views))
            self.assertEqual({f"private-{seat}-{i}" for i in range(1, 5)}, {row["id"] for row in views[seat]})
            self.assertNotIn(f"private-{seat}-0", json.dumps(packet))
            for other in set("BCD") - {seat}:
                self.assertNotIn(f"private-{other}-", json.dumps(packet))
            if seat == "D":
                self.assertIsNone(packet["decision"])
                views[seat].clear()
                self.assertEqual(4, len(game.packet("pilot:D")["parallel_search_views"]["D"]))
        for viewer in ("pilot:A", "pilot:C", "spectator"):
            packet = game.packet(viewer, full=True)
            self.assertNotIn("parallel_search_views", packet)
            self.assertNotIn("private-D-", json.dumps(packet))
        driver.reject(game, "D", search_cards=["private-D-1"])
        driver.reject(game, "B", search_cards=["private-D-1"])
        driver.choose(game, "B", search_cards=["private-B-1"])
        driver.outcome(game, "D", "semantic.search")
        self.assertEqual("library", game.state.cards[cards["private-B-1"].object_id].zone)
        driver.reject(game, "D", search_cards=["private-D-0"])
        driver.choose(game, "D", search_cards=["private-D-1"])
        for _ in range(2):
            driver.outcome(game, "A", "semantic.search")
            for seat in "BD":
                self.assertEqual("battlefield", game.state.cards[cards[f"private-{seat}-1"].object_id].zone)
                self.assertNotIn("parallel_search_views", game.packet("pilot:" + seat))
            driver.choose(game, "A", search_cards=[])
        self.assertIsNone(driver.resolve(game))
        self.assertNotIn("private-D-2", json.dumps(game.packet("pilot:D", full=True)))
        driver.replay(game, load=True)

    def test_reversed_target_pair_can_inspect_before_apnap_find(self):
        driver = self.driver(targeted.TargetPairPrivateLibrarySearchTests)
        game, source, found = driver.scene(701232470)
        driver.prepare_cast(game)
        driver.cast_for(game, "A", source, ["D", "B"])
        driver.resolve(game)
        game = driver.replay(game, load=True)
        self.assertEqual(["pilot:B"], game.pending_principals())
        before = driver.snapshot(game)
        waiting = game.packet("pilot:D", full=True)
        self.assertIsNone(waiting["decision"])
        self.assertEqual({"D"}, set(waiting["parallel_search_views"]))
        rows = waiting["parallel_search_views"]["D"]
        expected = [game.state.cards[oid].ref for oid in before["D"][0]]
        self.assertEqual(expected, [row["id"] for row in rows])
        rows.clear()
        self.assertEqual(expected, [row["id"] for row in game.packet("pilot:D")["parallel_search_views"]["D"]])
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(found["D"].ref, json.dumps(game.packet(viewer, full=True)))
        self.reject(game, "D", found["D"].ref)
        self.reject(game, "B", found["D"].ref)
        driver.chooses(game, "B", [found["B"].ref])
        self.assertEqual(before, driver.snapshot(game))
        self.assertEqual(expected, driver.looks(game, actor="D"))
        self.assertNotIn(found["B"].ref, json.dumps(game.packet("pilot:D", full=True)))
        driver.chooses(game, "D", [found["D"].ref])
        for seat in "ABCD":
            self.assertNotIn("parallel_search_views", game.packet("pilot:" + seat))
        driver.check_top(driver.replay(game, load=True), {seat: found[seat] for seat in "BD"})

    def test_controlled_pair_only_search_controller_gets_both_views(self):
        driver = self.driver(targeted.TargetPairPrivateLibrarySearchTests)
        game, source, found = driver.scene(701232471)
        for card in found.values():
            card.known_to = []
            card.revealed_to = []
        agent = driver.add(game.engine, "Opposition Agent", seat="C")
        driver.assert_closed(game, agent)
        driver.prepare_cast(game)
        driver.cast_for(game, "A", source, ["D", "B"])
        driver.resolve(game)
        self.assertEqual(["pilot:C"], game.pending_principals())
        packet = game.packet("pilot:C", full=True)
        self.assertEqual("B", packet["decision"]["actor"])
        self.assertEqual({"B", "D"}, set(packet["parallel_search_views"]))
        for seat in "BD":
            self.assertIn(found[seat].ref, {row["id"] for row in packet["parallel_search_views"][seat]})
            for viewer in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
                self.assertNotIn(found[seat].ref, json.dumps(game.packet(viewer, full=True)))
        self.reject(game, "C", found["D"].ref)
        game = driver.replay(game, load=True)
        for seat in "BD":
            driver.chooses(game, "C", [found[seat].ref])
        self.assertTrue(all(game.state.cards[found[seat].object_id].zone == "exile" for seat in "BD"))
        driver.replay(game, load=True)

    def test_found_cards_remain_reserved_through_shuffle_dispatch(self):
        from quorune.rules.opponent_library_shuffle import dispatch_committed_library_shuffle

        driver = self.driver(targeted.TargetPairPrivateLibrarySearchTests, "target-pair-private-search",
                             "bargain", "psychic-surgery")
        game, source, found = driver.scene(701242472)
        watcher = driver.add(game.engine, "Psychic Surgery", seat="B")
        driver.assert_closed(game, watcher)
        for seat in "BD":
            driver.add(game.engine, "Plains", seat=seat, zone="library", ref="above-find-" + seat)
        driver.prepare_cast(game)
        driver.cast_for(game, "A", source, ["D", "B"])
        driver.resolve(game)
        before = driver.snapshot(game)
        observed = []

        def observe(host, seat, count):
            library = tuple(host.state.players[seat].zones["library"])
            chosen = found[seat]
            card = host.state.cards[chosen.object_id]
            observed.append((seat, count, library, card.zone, card.logical_object_id, card.ref))
            return dispatch_committed_library_shuffle(host, seat, count)

        with patch("quorune.rules.opponent_library_shuffle.dispatch_committed_library_shuffle", observe):
            driver.chooses(game, "B", [found["B"].ref])
            self.assertFalse(observed)
            driver.chooses(game, "D", [found["D"].ref])
        self.assertEqual(["B", "D"], [row[0] for row in observed])
        for seat, count, library, zone, logical, ref in observed:
            prior, previous_count = before[seat]
            chosen = found[seat]
            self.assertEqual(previous_count + 1, count)
            self.assertEqual(("library", chosen.logical_object_id, chosen.ref), (zone, logical, ref))
            self.assertNotEqual(prior[-1], chosen.object_id)
            self.assertEqual(prior.index(chosen.object_id), library.index(chosen.object_id))
            self.assertCountEqual(prior, library)
            self.assertNotEqual(prior, library)
            self.assertEqual([oid for oid in library if oid != chosen.object_id] + [chosen.object_id],
                             game.state.players[seat].zones["library"])
        driver.check_top(driver.replay(game, load=True), {seat: found[seat] for seat in "BD"})
        self.assertEqual(1, driver.trigger_count(game, watcher))
        trigger, = game.state.stack
        self.assertEqual(("D", before["D"][1] + 1), (trigger.context["player"], trigger.context["shuffle_count"]))
        self.assertEqual("semantic.choice", driver.resolve(game).kind)
        self.assertNotIn(found["D"].ref, json.dumps(game.packet("pilot:B", full=True)))
        choice = game.act("pilot:B", {"action_id": "choose", "choice": "look"})
        self.assertTrue(choice.ok, choice.summary)
        refs = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertEqual(found["D"].ref, refs[0])
        for observer in ("pilot:A", "pilot:C", "spectator"):
            self.assertNotIn(found["D"].ref, json.dumps(game.packet(observer, full=True)))
        order = game.act("pilot:B", {"action_id": "choose", "cards": {"top": refs, "exile": []}})
        self.assertTrue(order.ok, order.summary)
        driver.replay(game, load=True)

    def test_stale_search_control_withholds_pending_views(self):
        driver = self.driver(targeted.TargetPairPrivateLibrarySearchTests)
        game, source, found = driver.scene(701232473)
        for card in found.values():
            card.known_to = []
            card.revealed_to = []
        agent = driver.add(game.engine, "Opposition Agent", seat="C")
        driver.prepare_cast(game)
        driver.cast_for(game, "A", source, ["D", "B"])
        driver.resolve(game)
        self.assertIn("D", game.packet("pilot:C", full=True)["parallel_search_views"])
        game.state.cards[agent.object_id].phased_out = True
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = game.packet(viewer, full=True)
            self.assertNotIn("parallel_search_views", packet)
            self.assertNotIn(found["D"].ref, json.dumps(packet))
        self.reject(game, "C", found["B"].ref)

    def test_separate_claims_start_new_inspections_after_shuffle(self):
        driver = self.driver(repeat.ClaimJumperNativeTests, "bound-effect-program", "dealt-damage-recipient",
                             "claim-jumper", "archivist-of-oghma")
        game, first, _, _ = driver.scene(701232474)
        second = driver.add(game.engine, "Claim Jumper", zone="hand", ref="second-claim")
        watcher = driver.add(game.engine, "Archivist of Oghma", seat="B")
        driver.assert_closed(game, watcher)
        driver.prepare(game, mana={"C": 4, "W": 2})
        driver.checkpoint(game)
        initial = game.state.players["A"].stats.get("shuffle_count", 0)
        for index, source in enumerate((first, second), start=1):
            driver.begin(game, source)
            driver.optional(game, accept=True)
            current = [game.state.cards[oid].ref for oid in game.state.players["A"].zones["library"]]
            shown = game.packet("pilot:A", full=True)["decision"]["ctx"]["search_window"]
            self.assertEqual(current, [row["id"] for row in shown])
            driver.search(game)
            driver.optional(game, accept=False)
            self.assertEqual(initial + index, game.state.players["A"].stats["shuffle_count"])
            self.assertEqual(1, driver.trigger_count(game, watcher))
            self.assertIsNone(driver.resolve(game))
        driver.replay(game, load=True)
