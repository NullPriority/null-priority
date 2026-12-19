"""B1-w12 live conformance tests for CR 603.6c, 603.10a (partial witness), 701.18b, and 701.18c.

Every test method uses a globally unique `test_b1w12_*` name.
"""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from common import find_fixture_card, keep_all, load_assets, make_session
from quorune.model import CardInstance
from quorune.oracle_ir import register_generated_programs
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.sacrifice_battlefield_return import SacrificedCardArrival
from quorune.semantics import SemanticProgram
from quorune.zone_trigger_events import ZoneTransitionKind, normalized_zone_trigger_events
from tests.test_zone_trigger_events import occurrence


class B1w12TriggerAndPlayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _session(self, seed: int, *, players: int = 4):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.stack.clear()
        session.commands.clear()
        session.decisions.clear()
        return session

    def _add_card(
        self,
        session,
        *,
        seat: str,
        name: str,
        ref: str,
        zone: str,
        public: bool = False,
    ) -> CardInstance:
        engine = session.engine
        record = self.db.lookup(name)
        viewers = list(engine.seats) if public else []
        card = CardInstance(
            object_id=f"b1w12:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine.state.event_sequence + 1,
            acquired_control_turn_count=-1,
            known_to=viewers,
            revealed_to=list(viewers),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            trust_level="provisional",
            capability_registry=self.capabilities,
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_capability_declarations=True,
        )
        return card

    def _prepare_main(self, session, seat: str, *, mana: dict[str, int] | None = None) -> None:
        engine = session.engine
        engine.state.active_player = seat
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.started = True
        engine.state.players[seat].land_plays_remaining = 1
        if mana:
            engine.state.players[seat].mana_pool.update(mana)
        engine._grant_priority(seat)
        engine.pump()

    @staticmethod
    def _register_trigger(engine, card: CardInstance, *, suffix: str, active_zone: str, event: str) -> str:
        key = f"{card.oracle_id}:b1w12:{suffix}"
        engine.semantics.put(
            SemanticProgram(
                key=key,
                label=key,
                oracle_id=card.oracle_id,
                ability_id=f"b1w12:{suffix}",
                active_zone=active_zone,
                event=event,
                effects=[],
            )
        )
        return key

    @staticmethod
    def _queued_triggers(engine, label: str):
        return [
            item
            for batch in engine.state.pending_trigger_batches
            for item in batch.items
            if item.label == label
        ]

    # --- CR 603.6c: Leaves-the-battlefield abilities ---

    def test_b1w12_603_6c_phased_in_owner_departure_triggers_ltb_not_phased_out(self) -> None:
        session = self._session(60306301, players=4)
        engine = session.engine
        self.assertEqual(1, engine.state.elimination_event_publication_version)

        observer = self._add_card(
            session, seat="A", name="Sol Ring", ref="b1w12-observer", zone="battlefield", public=True
        )
        phased_in = self._add_card(
            session, seat="B", name="Sol Ring", ref="b1w12-b-phased-in", zone="battlefield", public=True
        )
        phased_out = self._add_card(
            session, seat="B", name="Sensei's Divining Top", ref="b1w12-b-phased-out", zone="battlefield", public=True
        )
        phased_out.phased_out = True

        # Register LTB observer and a negative dies/graveyard observer.
        ltb_label = self._register_trigger(
            engine, observer, suffix="ltb", active_zone="battlefield", event="permanent.leave"
        )
        graveyard_label = self._register_trigger(
            engine, observer, suffix="gy", active_zone="battlefield", event="permanent.graveyard"
        )

        # Eliminate seat B in a 4-player game (3 survivors remain).
        engine._eliminate_players(["B"], reason="conceded")

        ltb_items = self._queued_triggers(engine, ltb_label)
        self.assertEqual(1, len(ltb_items))
        ctx = ltb_items[0]["context"]
        self.assertEqual(phased_in.ref, ctx["card"])
        self.assertEqual("battlefield", ctx["from"])
        self.assertEqual("outside", ctx["to"])
        self.assertEqual("B", ctx["previous_controller"])
        # Phased-out permanent must NOT trigger LTB when its owner leaves the game.
        self.assertNotIn(phased_out.ref, {item["context"]["card"] for item in ltb_items})
        # Leaving the game goes to "outside", never "graveyard".
        self.assertEqual([], self._queued_triggers(engine, graveyard_label))

    def test_b1w12_603_6c_from_anywhere_not_ltb_and_first_destination_only(self) -> None:
        session = self._session(60306302, players=2)
        engine = session.engine

        # Permanent with a "from anywhere" graveyard trigger on the battlefield must NOT
        # look back in time to trigger on itself leaving the battlefield to the graveyard.
        self_gy = self._add_card(
            session, seat="A", name="Sol Ring", ref="b1w12-self-gy", zone="battlefield", public=True
        )
        other_watcher = self._add_card(
            session, seat="A", name="Sensei's Divining Top", ref="b1w12-other-watcher", zone="battlefield", public=True
        )
        anywhere_label = self._register_trigger(
            engine, self_gy, suffix="anywhere-gy", active_zone="battlefield", event="card.enter_graveyard"
        )
        ltb_label = self._register_trigger(
            engine, other_watcher, suffix="other-ltb", active_zone="battlefield", event="permanent.leave"
        )

        # Move non-battlefield card (hand -> graveyard): must NOT trigger LTB,
        # and DOES fire self_gy's "from anywhere" graveyard trigger while self_gy is on battlefield.
        hand_card = self._add_card(
            session, seat="B", name="Sol Ring", ref="b1w12-hand-card", zone="hand"
        )
        engine.move_card(hand_card.object_id, "graveyard", controller="B", semantic_events=True)
        self.assertEqual([], self._queued_triggers(engine, ltb_label))
        self.assertEqual(
            [hand_card.ref],
            [item["context"]["card"] for item in self._queued_triggers(engine, anywhere_label)],
        )

        # Now move self_gy from battlefield -> graveyard: LTB fires on other_watcher,
        # while self_gy's active_zone="battlefield" card.enter_graveyard does NOT look back
        # on its own departure to the graveyard.
        engine.move_card(self_gy.object_id, "graveyard", controller="A", semantic_events=True)
        self.assertEqual(1, len(self._queued_triggers(engine, ltb_label)))
        self.assertEqual(
            [hand_card.ref],
            [item["context"]["card"] for item in self._queued_triggers(engine, anywhere_label)],
        )

        # First-destination-only: SacrificedCardArrival binds exact logical_object_id and zone.
        arrival = SacrificedCardArrival(
            object_id=self_gy.object_id,
            reference=self_gy.ref,
            logical_object_id=self_gy.logical_object_id,
            zone="graveyard",
        )
        self.assertTrue(arrival.matches(self_gy))
        # Leave graveyard to exile, then return to graveyard: new incarnation must NOT match.
        engine.move_card(self_gy.object_id, "exile", controller="A", log=False)
        self.assertFalse(arrival.matches(self_gy))
        engine.move_card(self_gy.object_id, "graveyard", controller="A", log=False)
        self.assertFalse(arrival.matches(self_gy))

        # Hidden-zone privacy: moving a card to library must not expose its ref in
        # opponent state, and a hidden card placed directly into B's library must
        # not appear anywhere in A's packet.
        engine.move_card(hand_card.object_id, "library", controller="B", log=False)
        secret = self._add_card(session, seat="B", name="Sol Ring", ref="b1w12-secret-lib", zone="library")
        opponent_packet = session.packet("pilot:A", full=True)
        opponent_b_state = json.dumps(opponent_packet["state"]["players"]["B"], sort_keys=True)
        self.assertNotIn(hand_card.ref, opponent_b_state)
        self.assertNotIn(secret.ref, json.dumps(opponent_packet, sort_keys=True))

    # --- CR 603.10a: Partial look-back witness (rule remains blocked pending visible-to-hand/library) ---

    def test_b1w12_603_10a_partial_lookback_ltb_sacrifice_and_graveyard_departure(self) -> None:
        # Pure normalized event timing witness for the three implemented 603.10a categories.
        for label, occ, kind in (
            (
                "ltb",
                occurrence(origin="battlefield", destination="exile", previous_controller="B", current_controller="A"),
                "permanent.leave",
            ),
            (
                "sacrifice",
                occurrence(
                    origin="battlefield",
                    destination="graveyard",
                    previous_controller="B",
                    current_controller="A",
                    transition_kind=ZoneTransitionKind.SACRIFICE,
                ),
                "permanent.sacrificed",
            ),
            (
                "leave_graveyard",
                occurrence(origin="graveyard", destination="exile", previous_controller="A", current_controller="A"),
                "card.leave_graveyard",
            ),
        ):
            with self.subTest(category=label):
                events = {e.kind: e for e in normalized_zone_trigger_events(occ)}
                self.assertIn(kind, events)
                self.assertEqual("before", events[kind].source_timing)
                self.assertEqual(occ.previous_logical_object_id, events[kind].context["card_object_identity"])

        # Negative timing witness: battlefield entry and graveyard arrival are post-event ("after").
        entry = {e.kind: e for e in normalized_zone_trigger_events(occurrence(origin="hand", destination="battlefield"))}
        self.assertEqual("after", entry["permanent.enter"].source_timing)
        gy_in = {e.kind: e for e in normalized_zone_trigger_events(occurrence(origin="library", destination="graveyard"))}
        self.assertEqual("after", gy_in["card.enter_graveyard"].source_timing)

    # --- CR 701.18b: Play a card (as a land or cast as a spell, whichever is appropriate) ---

    def test_b1w12_701_18b_play_card_offers_land_or_cast_from_hand_and_library_top(self) -> None:
        # Part 1: Top-of-library land is offered ONLY as play_land (no stack, spends quota),
        # and casting it is rejected with unchanged state hash.
        land_session = self._session(70118201, players=4)
        self._add_card(
            land_session,
            seat="A",
            name="Generic Library Action Permission",
            ref="b1w12-lib-perm-land",
            zone="battlefield",
            public=True,
        )
        top_land = self._add_card(
            land_session, seat="A", name="Mountain", ref="b1w12-top-land", zone="library"
        )
        self._prepare_main(land_session, "A")
        owner_actions = land_session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action_ids = {row["id"] for row in owner_actions}
        play_id = f"play-land:{top_land.ref}"
        wrong_cast_id = f"cast:{top_land.ref}"
        self.assertIn(play_id, action_ids)
        self.assertNotIn(wrong_cast_id, action_ids)

        before = authoritative_state_hash(land_session.state)
        self.assertFalse(land_session.act("pilot:A", {"action_id": wrong_cast_id}).ok)
        self.assertEqual(before, authoritative_state_hash(land_session.state))

        land_session.initial_checkpoint = checkpoint_envelope(land_session.state)
        land_session.commands.clear()
        land_session.decisions.clear()
        res = land_session.act("pilot:A", {"action_id": play_id})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual("battlefield", land_session.state.cards[top_land.object_id].zone)
        self.assertFalse(land_session.state.stack)
        self.assertEqual(0, land_session.state.players["A"].land_plays_remaining)
        with tempfile.TemporaryDirectory() as tmp:
            rec = Path(tmp) / "b1w12-lib-land"
            land_session.save(rec)
            self.assertTrue(replay_record(rec, self.db, verify=True)["ok"])

        # Part 2: Top-of-library creature is offered ONLY as cast (uses stack),
        # and playing it as a land is rejected with unchanged state hash.
        spell_session = self._session(70118202, players=4)
        self._add_card(
            spell_session,
            seat="A",
            name="Generic Library Action Permission",
            ref="b1w12-lib-perm-spell",
            zone="battlefield",
            public=True,
        )
        top_spell = self._add_card(
            spell_session,
            seat="A",
            name="Generic Library-Top Creature",
            ref="b1w12-top-spell",
            zone="library",
        )
        self._prepare_main(spell_session, "A", mana={"G": 1, "C": 2})
        spell_actions = spell_session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        spell_action_ids = {row["id"] for row in spell_actions}
        cast_id = f"cast:{top_spell.ref}"
        wrong_land_id = f"play-land:{top_spell.ref}"
        self.assertIn(cast_id, spell_action_ids)
        self.assertNotIn(wrong_land_id, spell_action_ids)

        before_spell = authoritative_state_hash(spell_session.state)
        self.assertFalse(spell_session.act("pilot:A", {"action_id": wrong_land_id}).ok)
        self.assertEqual(before_spell, authoritative_state_hash(spell_session.state))

        spell_res = spell_session.act("pilot:A", {"action_id": cast_id, "pay": "auto"})
        self.assertTrue(spell_res.ok, spell_res.summary)
        self.assertEqual("stack", spell_session.state.cards[top_spell.object_id].zone)
        self.assertEqual(1, len(spell_session.state.stack))
        # Land quota is NOT consumed by casting a spell.
        self.assertEqual(1, spell_session.state.players["A"].land_plays_remaining)

    # --- CR 701.18c: "Play with ..." continuous game modification ---

    def test_b1w12_701_18c_play_with_top_card_revealed_applies_live_and_stops_on_departure(self) -> None:
        session = self._session(70118301, players=4)
        engine = session.engine
        source = self._add_card(
            session,
            seat="C",
            name="Generic Library Reveal Permission",
            ref="b1w12-reveal-perm",
            zone="battlefield",
            public=True,
        )
        first_top = self._add_card(
            session,
            seat="A",
            name="Generic Library-Top Creature",
            ref="b1w12-top-1",
            zone="library",
        )
        second_top = self._add_card(
            session,
            seat="A",
            name="Mountain",
            ref="b1w12-top-2",
            zone="library",
        )
        principals = ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator")

        # second_top is on top right now: every seated player and spectator sees it.
        for principal in principals:
            pkt = session.packet(principal, full=True)["state"]["players"]["A"]
            self.assertIs(pkt["public_top"], True)
            self.assertEqual([second_top.ref], [row["id"] for row in pkt["known_top"]])

        # Move second_top away: the "play with" modifier dynamically reveals first_top.
        engine.move_card(second_top.object_id, "hand", controller="A", log=False)
        for principal in principals:
            pkt = session.packet(principal, full=True)["state"]["players"]["A"]
            self.assertIs(pkt["public_top"], True)
            self.assertEqual([first_top.ref], [row["id"] for row in pkt["known_top"]])

        # Remove the source permanent: top-card reveal immediately ceases for all viewers.
        engine.move_card(source.object_id, "graveyard", controller="C", log=False)
        for principal in principals:
            pkt = session.packet(principal, full=True)["state"]["players"]["A"]
            self.assertNotIn("known_top", pkt)

    def test_b1w12_701_18c_play_with_hands_revealed_respects_scope_and_removal(self) -> None:
        session = self._session(70118302, players=4)
        engine = session.engine
        telepathy = self._add_card(
            session,
            seat="A",
            name="Telepathy",
            ref="b1w12-telepathy",
            zone="battlefield",
            public=True,
        )
        a_hand = self._add_card(session, seat="A", name="Mountain", ref="b1w12-a-priv", zone="hand")
        b_hand = self._add_card(session, seat="B", name="Mountain", ref="b1w12-b-pub", zone="hand")

        # Telepathy: "Your opponents play with their hands revealed."
        # B's hand is visible to A, C, D, and spectator; A's own hand remains private to A.
        for viewer in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            rendered = json.dumps(session.packet(viewer, full=True), sort_keys=True)
            self.assertIn(b_hand.ref, rendered)
            if viewer == "pilot:A":
                self.assertIn(a_hand.ref, rendered)
            else:
                self.assertNotIn(a_hand.ref, rendered)
        # B sees both their own hand and NOT A's hand.
        b_rendered = json.dumps(session.packet("pilot:B", full=True), sort_keys=True)
        self.assertIn(b_hand.ref, b_rendered)
        self.assertNotIn(a_hand.ref, b_rendered)

        # Removing Telepathy stops exposing newly drawn cards in B's hand.
        engine.move_card(telepathy.object_id, "graveyard", controller="A", log=False)
        b_new = self._add_card(session, seat="B", name="Sol Ring", ref="b1w12-b-new-priv", zone="hand")
        for viewer in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            rendered = json.dumps(session.packet(viewer, full=True), sort_keys=True)
            self.assertNotIn(b_new.ref, rendered)
        self.assertIn(b_new.ref, json.dumps(session.packet("pilot:B", full=True), sort_keys=True))


if __name__ == "__main__":
    unittest.main()
