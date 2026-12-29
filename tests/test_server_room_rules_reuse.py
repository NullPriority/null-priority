"""Exact-source rematch reuse with fresh room membership and normal per-game copies."""
import asyncio
import json
import unittest
from threading import Event, Lock
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from quorune.deck import DeckDefinition, parse_deck_text
from quorune.record import database_fingerprint
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession, PreparedDeckRules, PreparedSessionRules
from server.room_rules import BROWSER_REVIEW_PROFILE, RoomRulesWarmup


class ColdRoomSeedTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "catalog"
        path.write_bytes(b"synthetic catalog pin")
        self.metadata = {"source": "synthetic-one"}
        self.db = SimpleNamespace(path=path, connection=SimpleNamespace(in_transaction=False),
                                  metadata=lambda: dict(self.metadata))
        self.capabilities = ("registry-one", "evidence-one")
        self.packs = (("pack", "digest-one"),)
        self.enterContext(patch("server.room_rules.current_runtime_capability_fingerprints",
                                side_effect=lambda: self.capabilities))
        self.enterContext(patch.object(SemanticRegistry, "builtin_pack_fingerprints", side_effect=lambda: self.packs))
        self.warmer = RoomRulesWarmup(SimpleNamespace(), self.db)
        self.addAsyncCleanup(self.warmer.close)
        self.deck = DeckDefinition.from_dict({"name": "Synthetic deck", "commanders": [], "entries": [
            {"name": "Synthetic card", "quantity": 1, "board": "mainboard", "tags": []},
        ]})
        self.spec = SimpleNamespace(roster=(("A", "guest-one", "deck-one", 1),), decks={"A": self.deck})
        self.compiles = self.enterContext(patch.object(CommanderSession, "prepare_rules", side_effect=self.build))

    def build(self, db, decks, *, review_profile, submitted_decks):
        names = tuple(tuple(e.name for e in d.entries if e.board in {"mainboard", "commander"})
                      for d in decks.values())
        return PreparedSessionRules(db, database_fingerprint(db)["metadata_hash"], names, review_profile,
                                    self.capabilities, self.packs, SemanticRegistry(include_builtin_packs=False))

    def warm(self):
        return self.warmer._prepare("room-one", "guest-one", self.spec.roster, self.spec, None)

    def preset(self, *, broken_first=False):
        # Exercise the real review cache against synthetic provenance. Loading
        # all shipped program packs adds nothing to this controlled fixture.
        class FixtureRegistry(SemanticRegistry):
            def __init__(self):
                super().__init__(include_builtin_packs=False)

        self.enterContext(patch("server.room_rules.SemanticRegistry", FixtureRegistry))
        row = {"list": "1 Synthetic card", "name": "Public deck", "commander": "Synthetic commander"}
        self.db.lookup = lambda name, **kwargs: SimpleNamespace(name=name, oracle_id=name)
        manifest = self.db.path.with_name("presets.json")
        manifest.write_text(json.dumps([{}, row] if broken_first else [row]), encoding="utf-8")
        self.deck = parse_deck_text(row["list"], name=row["name"], commander=row["commander"],
                                    source="browser-upload", card_db=self.db)
        self.spec.decks = {"A": self.deck}
        prepared = PreparedDeckRules(
            self.db, database_fingerprint(self.db)["metadata_hash"], tuple(e.name for e in self.deck.entries),
            BROWSER_REVIEW_PROFILE, self.capabilities, self.packs, {},
        )
        self.enterContext(patch.object(PreparedDeckRules, "from_preflight", return_value=prepared))
        return manifest

    async def test_campaign_review_stays_with_one_chapter_deck_and_current_roster(self):
        self.preset()
        with patch("server.room_rules.assess_deck", return_value={"cards": ["public"]}) as assess:
            report, _ = await self.warmer.review_submission(
                self.deck, retained_snapshots=tuple, campaign_id="one",
            )
            report["cards"].clear()
            rules = self.warm()
            def read(chapter, deck=None, roster=None):
                return self.warmer.current_preset_report(
                    self.db, deck or self.deck, rules, roster or self.spec.decks, campaign_id=chapter,
                )
            self.assertEqual(["public"], read("one")["cards"])
            self.assertIsNone(read(None))
            self.assertIsNone(read("two"))
            from copy import deepcopy
            edited = deepcopy(self.deck)
            edited.name += " edited"
            self.assertIsNone(read("one", edited))
            self.assertIsNone(read("one", roster={"A": self.deck, "B": edited}))
            self.db.connection.in_transaction = True
            self.assertIsNone(read("one"))
            self.db.connection.in_transaction = False
            await self.warmer.review_submission(self.deck, retained_snapshots=tuple, campaign_id="one")
            self.assertEqual(1, assess.call_count)
            self.capabilities = ("changed", "proof")
            self.assertIsNone(read("one"))
            await self.warmer.review_submission(self.deck, retained_snapshots=tuple, campaign_id="one")
            self.assertEqual(2, assess.call_count)
            with self.assertRaises(ValueError):
                await self.warmer.review_submission(self.deck, retained_snapshots=tuple, campaign_id="one",
                                                    checked_revision=("other", "deck"))

    async def test_only_exact_public_list_reuses_the_review_and_stale_rules_still_require_assessment(self):
        manifest = self.preset(broken_first=True)
        with patch("server.room_rules.assess_deck", return_value={"ok": True, "cards": ["visible"]}) as assess:
            with self.assertLogs("server.room_rules", level="WARNING"):
                await self.warmer.warm_local_presets(manifest)
            rules = self.warm()

            def read(deck=None, roster=None):
                return self.warmer.current_preset_report(self.db, deck or self.deck, rules, roster or self.spec.decks)

            report, _ = await self.warmer.review_submission(self.deck, retained_snapshots=tuple)
            report["cards"].clear()
            self.assertEqual(["visible"], read()["cards"])
            self.assertEqual(1, assess.call_count)
            # An edited copy with the same name and program names must be reviewed.
            changed = DeckDefinition.from_dict(self.deck.to_dict())
            changed.entries[0].quantity += 1
            self.assertIsNone(read(changed))
            await self.warmer.review_submission(changed, retained_snapshots=tuple)
            await self.warmer.review_submission(self.deck, retained_snapshots=tuple, checked_revision=("someone", "own"))
            self.assertEqual(3, assess.call_count)
            self.assertIsNone(read(roster={"A": self.deck, "B": self.deck}))
            with patch.object(self.db.connection, "in_transaction", True):
                self.assertIsNone(read())
            with patch.object(self, "capabilities", ("registry-one", "new evidence")):
                self.assertIsNone(read())
            with patch.object(self, "packs", (("pack", "changed"),)):
                self.assertIsNone(read())
            with patch.object(self, "metadata", {"source": "changed"}):
                self.assertIsNone(read())
            self.db.path.with_name("catalog-wal").write_bytes(b"new transaction")
            self.assertIsNone(read())

    async def test_submit_joins_an_inflight_public_preset_check_and_recovers_a_failed_warmup(self):
        manifest = self.preset()
        started, release = Event(), Event()

        def initial(*args, **kwargs):
            if not started.is_set():
                started.set()
                if not release.wait(8):
                    raise AssertionError("Warmup did not resume")
                raise ValueError("Injected failure of optional warmup")
            return {"ok": True}

        with patch("server.room_rules.assess_deck", side_effect=initial) as assess:
            with self.assertLogs("server.room_rules", level="WARNING"):
                warming = asyncio.create_task(self.warmer.warm_local_presets(manifest))
                try:
                    self.assertTrue(await asyncio.to_thread(started.wait, 4))
                    submission = asyncio.create_task(self.warmer.review_submission(self.deck, retained_snapshots=tuple))
                    await asyncio.sleep(0)
                    self.assertFalse(submission.done())
                    self.assertEqual(1, assess.call_count)
                finally:
                    release.set()
                await warming
            report, _ = await submission
            self.assertTrue(report["ok"])
            self.assertEqual(2, assess.call_count)

    async def test_immediate_submit_shares_work_before_preset_catalog_resolution_finishes(self):
        manifest = self.preset()
        started, release = Event(), Event()

        def resolve(_deck):
            started.set()
            if not release.wait(30):
                raise AssertionError("Warmup blocked an independent room submission")

        with (patch("server.room_rules.DeckLoader.resolve_names", side_effect=resolve),
              patch("server.room_rules.assess_deck", return_value={"ok": True}) as assess,
              self.assertNoLogs("server.room_rules", level="WARNING")):
            warming = asyncio.create_task(self.warmer.warm_local_presets(manifest))
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 4))
                report, _ = await self.warmer.review_submission(self.deck, retained_snapshots=tuple)
                self.assertTrue(report["ok"])
                self.assertFalse(warming.done())
            finally:
                release.set()
            await warming
            self.assertEqual(1, assess.call_count)

    async def test_new_room_reuses_rules_and_gets_independent_mutable_registries(self):
        seed = self.warm()
        second = SimpleNamespace(roster=(("A", "guest-two", "deck-two", 1),), decks=self.spec.decks)
        copied_seeds = await asyncio.gather(
            self.warmer.for_start("room-two", second), self.warmer.for_start("room-three", second),
        )
        self.assertTrue(all(item is seed for item in copied_seeds))
        self.assertEqual(1, self.compiles.call_count)
        cap = SimpleNamespace(fingerprint=self.capabilities[0], evidence_fingerprint=self.capabilities[1])
        left = seed._copy_for(self.db, second.decks, cap, BROWSER_REVIEW_PROFILE)
        right = seed._copy_for(self.db, second.decks, cap, BROWSER_REVIEW_PROFILE)
        self.assertIsNot(left, right)
        self.assertIsNot(left, seed._semantics)

    async def test_public_matchup_reuses_only_the_same_checked_groups_and_current_inputs(self):
        manifest = self.preset()
        with patch("server.room_rules.assess_deck", return_value={"ok": True}):
            await self.warmer.warm_local_presets(manifest)
            _, group = await self.warmer.review_submission(self.deck, retained_snapshots=tuple)
        self.warmer.remember_deck("deck-one", group)
        seed = await self.warmer.for_start("one", self.spec)
        self.assertIsNotNone(seed)
        self.warmer.remember_deck("deck-two", group)
        other = SimpleNamespace(roster=(("A", "guest-two", "deck-two", 1),), decks=self.spec.decks)
        self.assertIs(seed, await self.warmer.for_start("two", other))
        self.assertEqual(1, self.compiles.call_count)
        # A private or subsequently checked submission cannot borrow the
        # public seed, even if it would compile exactly the same card names.
        self.warmer.remember_deck("deck-two", object())
        self.assertIsNot(seed, await self.warmer.for_start("other-review", other))
        self.warmer.remember_deck("deck-two", group)
        changed = DeckDefinition.from_dict(self.deck.to_dict())
        changed.entries[0].quantity += 1
        with patch.object(other, "decks", {"A": changed}):
            self.assertIsNot(seed, await self.warmer.for_start("edited", other))
        with patch.object(self.db.connection, "in_transaction", True):
            self.assertIsNot(seed, await self.warmer.for_start("in-write", other))
        with patch.object(self, "packs", (("pack", "new"),)):
            self.assertIsNot(seed, await self.warmer.for_start("new-pack", other))
        self.assertEqual(5, self.compiles.call_count)

    async def test_every_runtime_pin_is_rechecked(self):
        self.assertIsNotNone(self.warm())
        spec = self.spec
        for field, change in (("capabilities", ("registry-two", "evidence-one")),
                              ("capabilities", ("registry-one", "evidence-two")),
                              ("capabilities", ("registry-one", None)),
                              ("packs", (("pack", "digest-two"),)),
                              ("metadata", {"source": "synthetic-two"})):
            with self.subTest(field=field, change=change), patch.object(self, field, change):
                self.assertIsNone(await self.warmer.for_start("another-room", spec))
        altered = DeckDefinition.from_dict({**self.deck.to_dict(), "entries":[]})
        self.assertIsNone(await self.warmer.for_start("another-room", SimpleNamespace(roster=spec.roster, decks={"A":altered})))
        with patch.object(self.db.connection, "in_transaction", True):
            self.assertIsNone(await self.warmer.for_start("another-room", spec))
        self.db.path.with_name(self.db.path.name+"-wal").write_bytes(b"uncommitted fixture")
        self.assertIsNone(await self.warmer.for_start("another-room", spec))
        self.assertEqual(1, self.compiles.call_count)

    async def test_submitted_rules_and_changed_rosters_have_their_own_authority(self):
        seed = self.warm()
        checked = object()
        self.warmer.remember_deck("deck-one", checked)
        result = await self.warmer.for_start("another-room", self.spec)
        self.assertIsNot(seed, result)
        self.assertEqual((checked,), self.compiles.call_args.kwargs["submitted_decks"])
        self.assertIsNone(self.warmer._prepare("room-one", "guest-one", (), self.spec, None))
        self.assertEqual(2, self.compiles.call_count)

    async def test_optional_seed_lookup_failure_leaves_ordinary_creation_available(self):
        self.warm()
        with patch("server.room_rules.current_runtime_capability_fingerprints", side_effect=OSError("fixture unavailable")):
            self.assertIsNone(await self.warmer.for_start("another-room", self.spec))

    async def test_transactional_preparation_is_never_retained_for_another_room(self):
        with patch.object(self.db.connection, "in_transaction", True):
            self.assertIsNotNone(self.warm())
        self.assertIsNone(await self.warmer.for_start("another-room", self.spec))

    async def test_catalog_change_during_validation_and_eviction(self):
        first = self.warm()
        original_pin = self.warmer._active_catalog_pin
        with patch("server.room_rules._catalog_file_pin", side_effect=(original_pin, None)):
            self.assertIsNone(await self.warmer.for_start("another-room", self.spec))
        changed_deck = DeckDefinition.from_dict({**self.deck.to_dict(), "entries": []})
        other = SimpleNamespace(roster=(("A", "other-owner", "other-deck", 1),), decks={"A": changed_deck})
        second = self.warmer._prepare("second-room", "other-owner", other.roster, other, None)
        self.assertIsNot(first, second)
        self.assertIsNone(await self.warmer.for_start("another-room", self.spec))
        self.assertIs(second, await self.warmer.for_start("third-room", other))

    async def test_five_full_tables_start_from_their_own_prepared_rosters(self):
        rooms = []
        for i in range(5):
            roster = tuple((seat, f"owner{i}{seat}", f"deck{i}{seat}", 1) for seat in "ABCD")
            for _, _, checked, _ in roster:
                self.warmer.remember_deck(checked, checked)
            rooms.append(SimpleNamespace(roster=roster, decks={seat: self.deck for seat in "ABCD"}))

        results = await asyncio.gather(*(self.warmer.for_start(str(i), room) for i, room in enumerate(rooms)))
        self.assertTrue(all(isinstance(seed, PreparedSessionRules) for seed in results))
        self.assertCountEqual(
            [tuple(row[2] for row in room.roster) for room in rooms],
            [call.kwargs["submitted_decks"] for call in self.compiles.call_args_list],
        )

    async def test_poll_and_start_share_only_the_exact_room_without_blocking_other_rooms(self):
        entered, release = Event(), Event()
        self.warmer._store.start_spec = lambda room_id, owner: self.spec
        self.warmer.remember_deck("deck-one", object())
        self.spec.roster += (("B", "guest-two", "deck-two", 1),)
        room = dict(room_id="slow", owner_guest_id="host", status="open", spectator=False, seat_count=2,
                    seats=[dict(seat=seat, guest_id=guest, ready=True, deck={"deck_id": deck})
                           for seat, guest, deck, _ in self.spec.roster])
        self.warmer.remember_deck("deck-two", object())

        def slow_first(*args, **kwargs):
            if not entered.is_set():
                entered.set()
                if not release.wait(8):
                    raise AssertionError("Second room did not progress")
            return self.build(*args, **kwargs)

        self.compiles.side_effect = slow_first
        self.warmer.schedule(room)
        try:
            self.assertTrue(await asyncio.to_thread(entered.wait, 3))
            first = asyncio.create_task(self.warmer.for_start("slow", self.spec))
            self.warmer.schedule(room)
            self.assertIsNotNone(await asyncio.wait_for(self.warmer.for_start("fast", self.spec), 3))
            self.assertFalse(first.done())
        finally:
            release.set()
        self.assertIsNotNone(await first)
        self.warmer.schedule(room)
        await self.warmer.close()
        self.assertEqual(2, self.compiles.call_count)

    async def test_duplicate_owned_submissions_share_work_only_while_valid_and_never_share_reports(self):
        started, release = Event(), Event()
        source = SimpleNamespace(capability_fingerprints=self.capabilities, matches_runtime_inputs=lambda *_: True)

        def review(*args, **kwargs):
            if not started.is_set():
                started.set()
                if not release.wait(8):
                    raise AssertionError("Independent submission did not progress")
            return {"cards": [{"name": "fixture"}]}, source

        async def submit(owner, deck=None):
            return await self.warmer.review_submission(
                deck or self.deck, retained_snapshots=tuple, checked_revision=(owner, "one"),
            )

        with patch.object(self.warmer, "review_deck", side_effect=review) as reviews:
            a = asyncio.create_task(submit("a"))
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 3))
                duplicate = asyncio.create_task(submit("a"))
                changed = DeckDefinition.from_dict({**self.deck.to_dict(), "name": "new"})
                await asyncio.wait_for(asyncio.gather(submit("b"), submit("a", changed)), 3)
                self.assertFalse(duplicate.done())
                self.assertEqual(3, reviews.call_count)
            finally:
                release.set()
            (left, _), (right, _) = await asyncio.gather(a, duplicate)
            left["cards"].clear()
            self.assertEqual([{"name": "fixture"}], right["cards"])
            self.assertEqual(3, reviews.call_count)
            await submit("a")
            self.assertEqual(4, reviews.call_count)

    async def test_cancelled_review_keeps_its_worker_and_exact_waiter_rechecks_catalog(self):
        started, release = Event(), Event()
        source = SimpleNamespace(capability_fingerprints=self.capabilities, matches_runtime_inputs=lambda *_: True)

        def review(*args, **kwargs):
            if not started.is_set():
                started.set()
                if not release.wait(8):
                    raise AssertionError("Review not released")
            return {"ok": True}, source

        async def submit():
            return await self.warmer.review_submission(
                self.deck, retained_snapshots=tuple, checked_revision=("host", "one"),
            )

        with patch.object(self.warmer, "review_deck", side_effect=review) as jobs:
            first = asyncio.create_task(submit())
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 3))
                follower = asyncio.create_task(submit())
                await asyncio.sleep(0)
                first.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await first
                self.assertFalse(follower.done())
                self.db.path.with_name("catalog-wal").write_bytes(b"changed")
            finally:
                release.set()
            self.assertEqual({"ok": True}, (await follower)[0])
            self.assertEqual(2, jobs.call_count)

    async def test_busy_reviews_yield_worker_capacity_and_drain_on_shutdown(self):
        from server.room_rules import MAX_PARALLEL_REVIEWS
        entered, release, lock = Event(), Event(), Lock()
        running = 0
        peak = 0

        def review(*args, **kwargs):
            nonlocal running, peak
            with lock:
                running += 1
                peak = max(peak, running)
                if running == MAX_PARALLEL_REVIEWS:
                    entered.set()
            try:
                if not release.wait(8):
                    raise AssertionError("Review workers were not released")
                return {}, None
            finally:
                with lock:
                    running -= 1

        with patch.object(self.warmer, "review_deck", side_effect=review):
            jobs = [asyncio.create_task(self.warmer.review_submission(self.deck, retained_snapshots=tuple))
                    for _ in range(20)]
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait, 3))
                self.assertTrue(await asyncio.wait_for(asyncio.to_thread(lambda: True), 2))
                draining = asyncio.create_task(self.warmer.close())
                await asyncio.sleep(0)
                self.assertFalse(draining.done())
            finally:
                release.set()
            await draining
            self.assertEqual([({}, None)] * 20, await asyncio.gather(*jobs))
            self.assertEqual(MAX_PARALLEL_REVIEWS, peak)
            self.assertEqual(0, running)
            self.assertFalse(self.warmer._reviews)
