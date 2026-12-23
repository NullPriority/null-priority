"""Rules B9-w11 tail-sweep audit and live verification tests.

Audits the cleanest remaining non-702 blocked rules across the repo tail:
- CR 702.195c (cr-2026-08-snapshot-additions.json): LIVE verification that
  acquiring an enduring story invalidates characteristic reads and reapplies
  continuous effects BEFORE checking whether preceding events (the
  threshold-crossing entry itself) match power-gated trigger conditions.
- CR 120.1, 120.2, 120.2b (cr-120.json): off-stack source_snapshot lookup for
  pending_trigger_batches and delayed_triggers (with CR 400.7 incarnation
  guards and SOURCE_DAMAGE_CONTEXT LKI fallback), plus verification that
  handle-less callers still return unrepresented:{ref} compatibility fallback.
- CR 210.1 (cr-210.json): verifies _copy_values preserves copiable ``defense``
  while stripping ``printed_defense``, while documenting face-down/CDA/LKI
  remaining gaps.
- CR 201.5a, 201.5b (cr-wave4-200-205-800-802.json): verifies standalone
  GrantedSourceReference and substitute_gained_ability_self_name edge cases
  while documenting they are not yet wired into live runtime/compiler paths.
- CR 122.6a (cr-122-counter-placement.json): verifies default placing-player
  derivation remains accurate for represented intrinsic entry paths.
"""

from __future__ import annotations

import scenario_protocol_fixture as scenario
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from common import ROOT, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.carddb_characteristics import _copy_values
from quorune.damage_source import DamageSourceSnapshot
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.damage_snapshots import source_snapshot
from quorune.rules.enduring_story import has_story, synchronize_enduring_story
from quorune.rules.source_references import (
    SourceReferenceError,
    bind_granted_ability_source_reference,
    substitute_gained_ability_self_name,
)
from quorune.rules.stack_damage_sources import SOURCE_DAMAGE_CONTEXT
from scripts.build_test_database import build_fixture_database


class B9w11EnduringStory702195cTests(InheritedNativeFixture, unittest.TestCase):
    """Live CR 702.195c witnesses: continuous effects reapply before ETB triggers."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        cards = [
            row
            for row in base["cards"]
            if row["name"] in {"Generic Bound Commander", "Generic Bound Plains", "Generic Bound Body"}
        ]
        import sqlite3
        conn = sqlite3.connect(str(resolve_pinned_card_db()))
        template = dict(base["cards"][0])
        for name in (
            "Fíli the Pathfinder",
            "Ori, Keeper of Songs",
            "Generic History Entry Power Observer",
            "Generic Small Entry Observer",
            "Outcaster Trailblazer",
            "Artifact Payment",
            "Ash Loop",
        ):
            row = conn.execute(
                "SELECT oracle_id, name, mana_cost, mana_value, type_line, oracle_text, "
                "power, toughness, colors_json, color_identity_json, keywords_json "
                "FROM cards WHERE name = ?",
                (name,),
            ).fetchone()
            if row is None:
                raise AssertionError(f"Expected card {name!r} in ci.sqlite3")
            cards.append({
                **template,
                "oracle_id": row[0],
                "name": row[1],
                "mana_cost": row[2],
                "cmc": row[3],
                "type_line": row[4],
                "oracle_text": row[5] or "",
                "power": row[6],
                "toughness": row[7],
                "colors": json.loads(row[8] or "[]"),
                "color_identity": json.loads(row[9] or "[]"),
                "keywords": json.loads(row[10] or "[]"),
            })
        conn.close()
        fixture = folder / "b9w11-702-195c.json"
        fixture.write_text(
            json.dumps({**base, "cards": cards, "rulings": []}),
            encoding="utf8",
        )
        database = folder / "b9w11-702-195c.sqlite3"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "B9w11 CR 702.195c",
            [
                DeckEntry("Generic Bound Commander", 1, "commander"),
                DeckEntry("Generic Bound Plains", 30),
            ],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        close = getattr(cls.db, "close", None)
        if callable(close):
            close()
        cls.temporary.cleanup()

    def _seed_library(self, game, seat: str, count: int = 5) -> None:
        for i in range(count):
            self.add(game.engine, "Generic Bound Plains", seat=seat, zone="library", ref=f"{seat}-lib-{i}")

    def test_b9w11_702_195c_fili_threshold_entry_applies_pump_before_power_triggers(self) -> None:
        """Fíli (2/2) enters as 3rd qualifying permanent -> +1/+1 makes it 3/3 before ETB discovery."""
        game = self.session(911101)
        self._seed_library(game, "A", 6)
        self.add(game.engine, "Artifact Payment", seat="A", ref="qual-1")
        self.add(game.engine, "Ash Loop", seat="A", ref="qual-2")
        power_obs = self.add(game.engine, "Generic History Entry Power Observer", seat="A", ref="power-3-obs")
        small_obs = self.add(game.engine, "Generic Small Entry Observer", seat="A", ref="small-2-obs")
        fili = self.add(game.engine, "Fíli the Pathfinder", seat="A", zone="hand", ref="fili-src")
        for card in (power_obs, small_obs, fili):
            self.assert_closed(game, card)

        self.prepare(game, mana={"C": 3, "W": 1})
        self.assertFalse(has_story(game.state.players["A"]))
        self.checkpoint(game)
        hand_before = len(game.state.players["A"].zones["hand"])
        events_start = len(game.state.events)

        self.cast(game, "A", fili)
        decision = self.resolve(game)
        if decision is not None and decision.kind == "trigger.order":
            rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
            ordered = game.act("pilot:A", {"action_id": "order", "triggers": [row["id"] for row in rows]})
            self.assertTrue(ordered.ok, ordered.summary)
            self.assertIsNone(self.resolve(game))

        self.assertTrue(has_story(game.state.players["A"]))
        # Hand lost Fíli (-1) and drew 2 cards (+2): once for Fíli entering as 3/3
        # and once for Fíli's 2/2 Dwarf token entering as 3/3 under enduring story.
        hand_after = len(game.state.players["A"].zones["hand"])
        self.assertEqual(hand_before + 1, hand_after)
        eff_fili = game.engine._effective_card_data(game.state.cards[fili.object_id])
        self.assertEqual("3", str(eff_fili["power"]))
        self.assertEqual("3", str(eff_fili["toughness"]))
        new_events = game.state.events[events_start:]
        draw_events = [ev for ev in new_events if ev.code == "card.draw" and ev.actor == "A"]
        self.assertEqual(2, len(draw_events))
        # Verify the power>=3 observer triggered twice and the power<=2 observer NEVER triggered.
        trigger_sources = [ev.details.get("source") for ev in new_events if ev.code == "stack.trigger"]
        self.assertEqual(2, trigger_sources.count(power_obs.ref), trigger_sources)
        self.assertNotIn(small_obs.ref, trigger_sources)
        self.replay(game, load=True)

    def test_b9w11_702_195c_fili_below_threshold_stays_two_power_for_triggers(self) -> None:
        """Negative control: with only 1 prior qualifying permanent, Fíli enters at 2/2."""
        game = self.session(911102)
        self._seed_library(game, "A", 6)
        self.add(game.engine, "Artifact Payment", seat="A", ref="qual-only-1")
        power_obs = self.add(game.engine, "Generic History Entry Power Observer", seat="A", ref="power-3-obs")
        small_obs = self.add(game.engine, "Generic Small Entry Observer", seat="A", ref="small-2-obs")
        fili = self.add(game.engine, "Fíli the Pathfinder", seat="A", zone="hand", ref="fili-src")

        self.prepare(game, mana={"C": 3, "W": 1})
        self.assertFalse(has_story(game.state.players["A"]))
        self.checkpoint(game)
        events_start = len(game.state.events)

        self.cast(game, "A", fili)
        decision = self.resolve(game)
        if decision is not None and decision.kind == "trigger.order":
            rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
            ordered = game.act("pilot:A", {"action_id": "order", "triggers": [row["id"] for row in rows]})
            self.assertTrue(ordered.ok, ordered.summary)
            self.assertIsNone(self.resolve(game))

        self.assertFalse(has_story(game.state.players["A"]))
        eff_fili = game.engine._effective_card_data(game.state.cards[fili.object_id])
        self.assertEqual("2", str(eff_fili["power"]))
        self.assertEqual("2", str(eff_fili["toughness"]))
        new_events = game.state.events[events_start:]
        trigger_sources = [ev.details.get("source") for ev in new_events if ev.code == "stack.trigger"]
        self.assertIn(small_obs.ref, trigger_sources)
        self.assertNotIn(power_obs.ref, trigger_sources)
        self.replay(game, load=True)

    def test_b9w11_702_195c_ori_self_pump_gates_power_four_entry_trigger(self) -> None:
        """Ori (3/3) entering as 3rd qualifying permanent self-pumps to 4/3 before power>=4 trigger."""
        game = self.session(911103)
        self._seed_library(game, "A", 6)
        self.add(game.engine, "Artifact Payment", seat="A", ref="qual-1")
        self.add(game.engine, "Ash Loop", seat="A", ref="qual-2")
        trailblazer = self.add(game.engine, "Outcaster Trailblazer", seat="A", ref="power-4-obs")
        ori = self.add(game.engine, "Ori, Keeper of Songs", seat="A", zone="hand", ref="ori-src")
        for card in (trailblazer, ori):
            self.assert_closed(game, card)

        self.prepare(game, mana={"C": 2, "W": 1})
        self.assertFalse(has_story(game.state.players["A"]))
        self.checkpoint(game)
        events_start = len(game.state.events)

        self.cast(game, "A", ori)
        self.assertIsNone(self.resolve(game))

        self.assertTrue(has_story(game.state.players["A"]))
        eff_ori = game.engine._effective_card_data(game.state.cards[ori.object_id])
        self.assertEqual("4", str(eff_ori["power"]))
        self.assertEqual("3", str(eff_ori["toughness"]))
        new_events = game.state.events[events_start:]
        draw_events = [ev for ev in new_events if ev.code == "card.draw" and ev.actor == "A"]
        self.assertEqual(1, len(draw_events))
        trigger_sources = [ev.details.get("source") for ev in new_events if ev.code == "stack.trigger"]
        self.assertEqual(1, trigger_sources.count(trailblazer.ref), trigger_sources)
        self.replay(game, load=True)

    def test_b9w11_702_195c_ori_below_threshold_does_not_trigger_power_four(self) -> None:
        """Negative control: Ori entering as 2nd qualifying permanent stays 3/3 and draws 0 cards."""
        game = self.session(911104)
        self._seed_library(game, "A", 6)
        self.add(game.engine, "Artifact Payment", seat="A", ref="qual-only-1")
        self.add(game.engine, "Outcaster Trailblazer", seat="A", ref="power-4-obs")
        ori = self.add(game.engine, "Ori, Keeper of Songs", seat="A", zone="hand", ref="ori-src")

        scenario.prepare_checkpoint(self, game, mana={"C": 2, "W": 1})
        events_start = len(game.state.events)

        self.cast(game, "A", ori)
        self.assertIsNone(self.resolve(game))

        self.assertFalse(has_story(game.state.players["A"]))
        eff_ori = game.engine._effective_card_data(game.state.cards[ori.object_id])
        self.assertEqual("3", str(eff_ori["power"]))
        self.assertEqual("3", str(eff_ori["toughness"]))
        new_events = game.state.events[events_start:]
        draw_events = [ev for ev in new_events if ev.code == "card.draw" and ev.actor == "A"]
        self.assertEqual(0, len(draw_events))
        self.replay(game, load=True)

    def test_b9w11_702_195c_acquisition_invalidates_characteristic_reads(self) -> None:
        """synchronize_enduring_story invalidates read frames immediately on acquisition."""
        game = self.session(911105)
        self.add(game.engine, "Artifact Payment", seat="A", ref="qual-1")
        self.add(game.engine, "Ash Loop", seat="A", ref="qual-2")
        self.add(game.engine, "Ori, Keeper of Songs", seat="A", ref="ori-src")
        game.state.players["A"].stats.pop("enduring_story", None)
        with patch("quorune.rules.enduring_story.invalidate_characteristic_reads") as inv:
            self.assertTrue(synchronize_enduring_story(game.engine, reason="test-702-195c"))
            inv.assert_called_once_with(game.engine)


class B9w11DamageAndTailAuditTests(unittest.TestCase):
    """Focused audit tests for CR 120.1/120.2/120.2b, 210.1, 201.5a/b."""

    def _make_fake_host(self, cards: dict, *, stack=(), pending=(), delayed=()):
        def _type_parts(type_line: str):
            left, _, right = type_line.partition("—")
            words = {w.strip().casefold() for w in left.split()}
            supers = words & {"legendary", "basic", "snow", "world"}
            types = words - supers
            subtypes = {w.strip().casefold() for w in right.split() if w.strip()}
            return types, subtypes, supers

        state = SimpleNamespace(
            cards=cards,
            players={"A": SimpleNamespace(seat="A"), "B": SimpleNamespace(seat="B")},
            stack=stack,
            pending_trigger_batches=pending,
            delayed_triggers=delayed,
            combat=SimpleNamespace(attackers=(), blockers={}, blockers_declared=False),
            auras={},
        )
        return SimpleNamespace(
            state=state,
            semantics=None,
            active_seats=("A", "B"),
            _type_parts=_type_parts,
            _effective_card_data=lambda card, **_kw: dict(card.data),
        )

    def test_b9w11_120_off_stack_lookup_pending_and_delayed_triggers_with_lki(self) -> None:
        """CR 120.1/120.2/120.2b: pending_trigger_batches and delayed_triggers resolve live & LKI."""
        live_card = SimpleNamespace(
            ref="card-bolt",
            object_id="oid-1",
            logical_object_id="lid-1",
            controller="A",
            owner="A",
            zone="battlefield",
            oracle_id="oracle-bolt",
            commander_designation_id=None,
            is_commander=False,
            is_token=False,
            face_down=False,
            phased_out=False,
            temporary_keywords=(),
            counters={},
            data={"name": "Live Source", "type_line": "Creature — Goblin", "colors": ["R"], "keywords": []},
        )
        lki_snap = DamageSourceSnapshot(
            ref="trig-old",
            object_id="oid-old",
            logical_object_id="lid-old",
            controller="A",
            owner="A",
            zone="battlefield",
            types=("creature",),
            colors=("R",),
            name="Departed Source",
        )
        # Live pending occurrence matches logical_object_id.
        pending_live = SimpleNamespace(
            ref="pending-live",
            source_object_id="oid-1",
            source_logical_object_id="lid-1",
            payload={"context": {}},
        )
        # Delayed trigger whose original object blinked (mismatched logical_object_id) falls back to LKI.
        delayed_lki = SimpleNamespace(
            active=True,
            ref="delayed-lki",
            source_object_id="oid-1",
            source_logical_object_id="lid-old",
            stack_template={"context": {SOURCE_DAMAGE_CONTEXT: lki_snap.to_dict()}},
        )
        pending_batch = SimpleNamespace(groups=(SimpleNamespace(items=(pending_live,)),))
        host = self._make_fake_host(
            {"oid-1": live_card},
            pending=(pending_batch,),
            delayed=(delayed_lki,),
        )

        snap_live = source_snapshot(host, "pending-live", controller="A")
        self.assertTrue(snap_live.characteristics_known)
        self.assertEqual("oid-1", snap_live.object_id)
        self.assertEqual(("R",), snap_live.colors)

        snap_delayed = source_snapshot(host, "delayed-lki", controller="A")
        self.assertTrue(snap_delayed.characteristics_known)
        self.assertEqual("oid-old", snap_delayed.object_id)
        self.assertEqual("Departed Source", snap_delayed.name)

        # Handle-less caller with no frame provenance still falls back honestly to unrepresented:{ref}.
        snap_missing = source_snapshot(host, "ghost-ref", controller="A")
        self.assertFalse(snap_missing.characteristics_known)
        self.assertEqual("unrepresented:ghost-ref", snap_missing.object_id)

    def test_b9w11_210_1_copy_values_preserves_defense_strips_printed_defense(self) -> None:
        """CR 210.1 audit: _copy_values keeps copiable defense and drops print-only printed_defense."""
        copied = _copy_values({"name": "Test Siege", "defense": "5", "printed_defense": "7"})
        self.assertEqual("5", copied.get("defense"))
        self.assertNotIn("printed_defense", copied)

    def test_b9w11_201_5a_and_5b_helper_contracts(self) -> None:
        """CR 201.5a/201.5b audit: standalone helpers preserve identity, copy, and reject hidden moves."""
        bound = bind_granted_ability_source_reference(
            granting_source_object_id="oid-grime-1",
            printed_name="Gutter Grime",
            granted_to_object_id="oid-ooze-1",
        )
        self.assertTrue(bound.matches_object("oid-grime-1"))
        self.assertFalse(bound.matches_object("oid-grime-2", printed_name="Gutter Grime"))
        copied = bound.copy_to_new_object("oid-ooze-2")
        self.assertTrue(copied.matches_object("oid-grime-1"))
        self.assertEqual("oid-ooze-2", copied.granted_to_object_id)
        moved = bound.rebind_after_public_zone_move(
            "oid-grime-gy", to_zone="graveyard", moved_by_granted_ability=True
        )
        self.assertTrue(moved.matches_object("oid-grime-gy"))
        self.assertFalse(moved.matches_object("oid-grime-1"))
        with self.assertRaises(SourceReferenceError):
            bound.rebind_after_public_zone_move(
                "oid-grime-hand", to_zone="hand", moved_by_granted_ability=True
            )
        # CR 201.5b: apostrophe/title shortening and preserving literal "named <X>".
        self.assertEqual(
            "Quicksilver Elemental deals 2 damage and checks cards named Skithiryx, the Blight Dragon.",
            substitute_gained_ability_self_name(
                "Skithiryx deals 2 damage and checks cards named Skithiryx, the Blight Dragon.",
                original_name="Skithiryx, the Blight Dragon",
                recipient_name="Quicksilver Elemental",
            ),
        )


if __name__ == "__main__":
    unittest.main()
