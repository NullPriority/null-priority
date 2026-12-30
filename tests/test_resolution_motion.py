"""End-to-end public resolution cues with independent delivery cursors."""

import json
import unittest

from inherited_composition_fixture import SelectedCatalogFixture
from native_database_fixture import bound_native_database_setup
from quorune.client import ProjectedClientView
from quorune.model import Event, GameConfig, GameState, PlayerState
from quorune.event_motion_projection import PublicZonePosition
from quorune.record import authoritative_state_hash
from quorune.event_motion_projection import attach_resolution_motion


class ResolutionMotionTests(SelectedCatalogFixture, unittest.TestCase):
    setUpClass = bound_native_database_setup(
        filename="resolution-motion.sqlite3",
        sources=("bound-effect-program-cards.json", "declared-attack-recipient-damage-cards.json"),
        deck_name="Public outcomes",
    )

    def observe(self, game, launch):
        viewers = ("pilot:A", "pilot:B", "spectator")
        clients = {}
        for mode in ("coalesced", "observed"):
            if mode == "observed":
                launch()
            for principal in viewers:
                key = mode + principal
                clients[key] = ProjectedClientView(principal)
                clients[key].ingest(game.packet(principal, full=True, cursor_key=key))
        self.assertIsNone(self.resolve(game))
        digest = authoritative_state_hash(game.state)
        samples = {}
        for mode in ("coalesced", "observed"):
            for principal in viewers:
                key = mode + principal
                packet = game.packet(principal, cursor_key=key)
                self.assertEqual("delta", packet["mode"])
                clients[key].ingest(packet)
                reconnect = game.packet(principal, full=True, cursor_key="new-" + key)
                self.assertEqual(reconnect["view"], packet["view"])
                self.assertEqual(reconnect["state"], clients[key].state)
                self.assertFalse(any(row.get("motion", {}).get("source") for row in reconnect.get("events", ())))
                public = [row for row in packet["events"] if row.get("pub")]
                self.assertNotIn("fixture:", json.dumps(public))
                self.assertNotIn("unseen-card", json.dumps(public))
                self.assertEqual(samples.setdefault(mode, public), public)
                self.assertNotIn("events", game.packet(principal, cursor_key=key))
        self.assertEqual(digest, authoritative_state_hash(game.state))
        history = game.projector.event_page("spectator", newest=True)
        self.assertNotIn("damage_events", json.dumps(history))
        self.assertNotIn("departure_events", json.dumps(history))
        return samples

    def test_both_sides_and_observer_see_the_removal_and_replacement(self):
        self.use_selected_catalog()
        game = self.session(543762)
        spell = self.add(game.engine, "Beast Within", zone="hand", ref="A701")
        target = self.add(game.engine, "Grizzly Bears", seat="B", ref="B701")
        self.add(game.engine, "Counterspell", zone="hand", seat="C", ref="unseen-card")
        self.prepare(game, mana={"G": 1, "C": 2})
        self.checkpoint(game)
        samples = self.observe(game, lambda: self.cast_for(game, "A", spell, [target.ref]))
        for mode, rows in samples.items():
            removal, = [r for r in rows if r["c"] == "permanent.destroyed"]
            finished, = [r for r in rows if r["c"] == "stack.resolve"]
            self.assertEqual({"v": 1, "kind": "depart", "ref": target.ref, "to": "gy", "seat": "B"}, removal["motion"])
            self.assertEqual([removal["id"]], finished["motion"]["departure_events"])
            self.assertEqual({"ref": spell.ref, "kind": "spell", "seat": "A", "zone": "gy"}, finished["motion"]["source"])
            self.assertEqual(mode == "observed", "arrival" in finished["motion"])
            entry, = finished["entry_cues"]["cards"]
            self.assertEqual("B", entry["seat"])
            self.assertNotEqual(target.ref, entry["ref"])
        self.replay(game, load=True)

    def test_noncombat_wave_links_live_and_lethal_creatures_and_all_affected_players(self):
        self.use_selected_catalog()
        game = self.session(543763)
        spell = self.add(game.engine, "Earthquake", zone="hand", ref="A702")
        self.add(game.engine, "Grizzly Bears", seat="B", ref="B702")
        self.add(game.engine, "Llanowar Elves", seat="C", ref="C702")
        self.prepare(game, mana={"R": 1, "C": 1})
        self.checkpoint(game)

        def cast():
            action = self.action(game, "A", spell)
            result = game.act("pilot:A", {"action_id": action["id"], "x": 1, "pay": "auto", "targets": []})
            self.assertTrue(result.ok, result.summary)

        for rows in self.observe(game, cast).values():
            wave, = [r for r in rows if r["c"] == "effect.damage.fixed_set"]
            finished, = [r for r in rows if r["c"] == "stack.resolve"]
            self.assertEqual([wave["id"]], finished["motion"]["damage_events"])
            self.assertNotIn("departure_events", finished["motion"])  # State-based death, no destroy instruction.
            hits = wave["motion"]["hits"]
            self.assertCountEqual([(h["recipient"]["ref"], h["amount"]) for h in hits],
                                  [(ref, 1) for ref in ("A", "B", "C", "D", "B702", "C702")])
            self.assertNotIn("source", wave["motion"])

    def test_repeated_triggers_credit_only_their_own_hits_on_one_recipient(self):
        game = self.session(543764)
        source = self.add(game.engine, "Raid Bombardment", ref="A703")
        attackers = [self.add(game.engine, "Grizzly Bears", ref=ref) for ref in ("A704", "A705")]
        for card in attackers:
            card.acquired_control_turn_count = -1
        self.prepare(game)
        self.checkpoint(game)
        samples = self.observe(game, lambda: self.attack(game, [(card, "B") for card in attackers]))
        for rows in samples.values():
            damage = [row for row in rows if row["c"] == "effect.damage"]
            ends = [row["motion"] for row in rows if row["c"] == "stack.resolve"]
            self.assertEqual(2, len(damage))
            self.assertEqual(2, len({m["ref"] for m in ends}))
            self.assertEqual([[r["id"]] for r in damage], [m["damage_events"] for m in ends])
            for motion in ends:
                self.assertEqual({"ref": source.ref, "zone": "bf", "seat": "A", "kind": "ability"}, motion["source"])
                self.assertNotIn("arrival", motion)
            self.assertEqual(38, game.state.players["B"].life)

    def test_activated_source_marks_the_visible_creature(self):
        self.use_selected_catalog()
        game = self.session(543765)
        wizard = self.add(game.engine, "Prodigal Sorcerer", ref="A706")
        target = self.add(game.engine, "Grizzly Bears", seat="B", ref="B706")
        wizard.acquired_control_turn_count = -1
        self.prepare(game)
        self.checkpoint(game)

        def activate():
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            action = next(row for row in actions if row["id"].startswith("activate:" + wizard.ref + ":"))
            result = game.act("pilot:A", {"action_id": action["id"], "targets": [target.ref]})
            self.assertTrue(result.ok, result.summary)

        for rows in self.observe(game, activate).values():
            damage, = [row for row in rows if row["c"] == "effect.damage"]
            finished, = [row for row in rows if row["c"] == "stack.resolve"]
            self.assertEqual({"ref": wizard.ref, "zone": "bf", "seat": "A", "kind": "ability"}, finished["motion"]["source"])
            self.assertEqual([damage["id"]], finished["motion"]["damage_events"])
            self.assertEqual([{"recipient": {"kind": "card", "ref": target.ref}, "amount": 1}], damage["motion"]["hits"])


class ResolutionPrivacyTests(unittest.TestCase):
    def test_stale_private_or_unverified_ability_cannot_become_an_emitter(self):
        players = {seat: PlayerState(seat, seat) for seat in "AB"}
        public = ["A", "B", "spectator"]
        permanent = PublicZonePosition("A02", "A", "battlefield", 3)
        old = {"id": "S4", "kind": "activated_ability", "ctl": "A", "n": "Pinger",
               "trace": {"source": {"ref": "A02"}}}

        def read(*, visibility=public, previous=permanent, observed=old, incarnation="opaque@3", source="A02"):
            commit = Event(7, 3, 1, "A", "combat", "main", "A", "stack.activate", "Ability",
                           {"stack": "S4", "source": source}, changed_objects=["opaque"], visibility=visibility)
            hit = {"amount": 1, "source": "A02", "source_object_id": "opaque", "source_zone": "battlefield",
                   "source_logical_object_id": incarnation, "target_kind": "player", "player": "B", "target": "B",
                   "combat": False, "first_strike_step": False}
            damage = Event(11, 5, 1, "A", "combat", "main", "A", "effect.damage", "Damage",
                           {"damage_event": hit}, visibility=public, changed_players=["B"])
            end = Event(12, 5, 1, "A", "combat", "main", "A", "stack.resolve", "Resolved",
                        {"stack": "S4"}, visibility=public)
            state = GameState("proof", GameConfig(), players, {}, {}, {}, list(players), None, None,
                              turn_sequence=1, revision=5, events=[commit, damage, end], event_sequence=12)
            rows = [{"id": 11, "c": "effect.damage", "pub": True},
                    {"id": 12, "c": "stack.resolve", "pub": True, "motion": {"v": 1, "kind": "stack", "ref": "S4"}}]
            attach_resolution_motion(state, rows, {"opaque": previous}, {"opaque": permanent}, {},
                                     {"rev": 4, "stack": [observed]}, lambda *_: commit)
            self.assertNotIn("opaque", json.dumps(rows))
            return rows[1]["motion"]

        self.assertEqual([11], read()["damage_events"])
        self.assertNotIn("damage_events", read(incarnation="opaque@2"))
        for altered in (dict(visibility=["A"]), dict(previous=permanent._replace(counter=2)),
                        dict(source="hidden"), dict(observed={**old, "fd": 1}), dict(observed={**old, "trace": {}})):
            self.assertEqual({"v": 1, "kind": "stack", "ref": "S4"}, read(**altered))
