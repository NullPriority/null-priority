"""Focused B11-w5 session/engine conformance tests for CR 116/117/118 Wave 5 leftovers."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import (
    ROOT,
    find_fixture_card,
    keep_all,
    load_assets,
    make_session,
)
from quorune.abilities import parse_activated_abilities
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import TURN_STEPS
from quorune.errors import GameRuleError
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.room_unlock import build_room_unlock_offers, commit_room_unlock
from quorune.session import CommanderSession
from quorune.shared_type_doors import SharedTypeDoors
from quorune.trigger_batches import create_pending_trigger_batch
from quorune.trigger_processing import TriggerProcessingOwner
from scripts.build_test_database import build_fixture_database


class RulesB11w5SessionWave5Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def _main_session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.stack.clear()
        engine.state.active_player = "A"
        engine.state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        engine._enter_step()
        engine.state.priority_passes = []
        engine.state.priority_player = "A"
        session.commands.clear()
        session.decisions.clear()
        return session

    def _put_stack_blocker(self, engine, ref: str = "S-BLOCK"):
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", ref),
            ref=ref,
            kind="triggered_ability",
            controller="B",
            label="Timing blocker",
            visibility=list(engine.seats),
            context={"dynamic_effects": []},
        )
        engine.state.stack.append(item)
        return item

    def _islands(self, engine, seat: str, count: int = 2):
        found = [
            c
            for c in engine.state.cards.values()
            if c.owner == seat and c.printed_name == "Island"
        ]
        self.assertGreaterEqual(len(found), count)
        return found[:count]

    # ------------------------------------------------------------------
    # CR 116.2a: Playing a land is a special action
    # ------------------------------------------------------------------
    def test_b11w5_cr116_2a_play_land_special_action(self):
        session = self._main_session(115116201, players=2)
        engine = session.engine
        state = engine.state
        land1, land2 = self._islands(engine, "A", 2)
        for land in (land1, land2):
            engine.move_card(land.object_id, "hand", log=False)
        engine.pump()
        session.initial_checkpoint = checkpoint_envelope(state)

        # Negative: off-turn player cannot play a land.
        before = authoritative_state_hash(state)
        with self.assertRaises(GameRuleError):
            engine._play_land("B", {"card": land1.ref})
        self.assertEqual(before, authoritative_state_hash(state))

        # Negative: non-empty stack blocks playing a land.
        blocker = self._put_stack_blocker(engine, "S-LAND-BLOCK")
        before = authoritative_state_hash(state)
        with self.assertRaises(GameRuleError):
            engine._play_land("A", {"card": land1.ref})
        self.assertEqual(before, authoritative_state_hash(state))
        state.stack.remove(blocker)

        # Negative: combat phase blocks playing a land.
        saved_phase = (state.phase, state.step, state.phase_index)
        state.phase_index = TURN_STEPS.index(("combat", "beginning_combat"))
        state.phase, state.step = "combat", "beginning_combat"
        before = authoritative_state_hash(state)
        with self.assertRaises(GameRuleError):
            engine._play_land("A", {"card": land1.ref})
        self.assertEqual(before, authoritative_state_hash(state))
        state.phase, state.step, state.phase_index = saved_phase

        # Positive: active player plays land during main phase with empty stack; bypasses stack & retains priority.
        state.priority_player = "A"
        engine.pump()
        play_res = session.act("pilot:A", {"a": "play_land", "card": land1.ref})
        self.assertTrue(play_res.ok, play_res.summary)
        self.assertEqual("battlefield", land1.zone)
        self.assertEqual([], state.stack)
        self.assertEqual("A", state.priority_player)
        self.assertEqual(0, state.players["A"].land_plays_remaining)

        # Negative: second land play in the same turn is rejected with unchanged hash.
        before = authoritative_state_hash(session.state)
        second = session.act("pilot:A", {"a": "play_land", "card": land2.ref})
        self.assertFalse(second.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertEqual("hand", session.state.cards[land2.object_id].zone)

        # Interaction: replay of the committed land-play special action is exact.
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "cr116_2a"
            session.save(target)
            replay = replay_record(target, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)

    # ------------------------------------------------------------------
    # CR 116.2m: Unlocking a Room door is a main-phase empty-stack special action
    # ------------------------------------------------------------------
    def test_b11w5_cr116_2m_room_unlock_timing_and_stack_empty(self):
        with TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "room-timing.sqlite"
            fixtures = ROOT / "tests" / "fixtures"
            build_fixture_database(
                [
                    fixtures / "bound-effect-program-cards.json",
                    fixtures / "room-door-count-token-cards.json",
                ],
                db_path,
            )
            room_db = CardDatabase(db_path)
            try:
                deck = DeckDefinition(
                    "Room timing",
                    [
                        DeckEntry(room_db.lookup("Generic Bound Commander", fuzzy=False).name, 1, "commander"),
                        DeckEntry("Generic Bound Plains", 30),
                    ],
                    ["Generic Bound Commander"],
                )
                session = CommanderSession.create(
                    room_db,
                    {"A": deck, "B": deck},
                    first_player="A",
                    seed=115116213,
                    config=GameConfig(seed=115116213, auto_pass_empty_priority=False),
                )
                keep_all(session)
                engine = session.engine
                state = engine.state
                engine.permissions.invalidate_current()
                state.pending_decision = None
                state.stack.clear()
                state.active_player = "A"
                state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
                engine._enter_step()
                state.priority_player = "A"
                state.players["A"].mana_pool.update({"C": 4, "W": 2})

                room_rec = room_db.lookup("Archive Corridor // Lantern Court", fuzzy=False)
                room = CardInstance(
                    object_id="room-timing-oid",
                    ref="ROOM-TIMING",
                    oracle_id=room_rec.oracle_id,
                    printed_name=room_rec.name,
                    owner="A",
                    controller="A",
                    zone="battlefield",
                    known_to=["A", "B"],
                    revealed_to=["A", "B"],
                    shared_type_doors=SharedTypeDoors(
                        ("Archive Corridor", "Lantern Court"),
                        ("Archive Corridor",),
                    ),
                )
                state.cards[room.object_id] = room
                state.players["A"].zones["battlefield"].append(room.object_id)

                # Negative: non-empty stack blocks Room unlock offer and commit.
                blocker = self._put_stack_blocker(engine, "S-ROOM-BLOCK")
                self.assertEqual((), build_room_unlock_offers(engine, "A", room))
                state.stack.remove(blocker)

                # Negative: non-active seat cannot unlock even with priority.
                state.active_player = "B"
                self.assertEqual((), build_room_unlock_offers(engine, "A", room))
                state.active_player = "A"

                # Negative: combat phase blocks Room unlock offer.
                state.phase_index = TURN_STEPS.index(("combat", "beginning_combat"))
                state.phase, state.step = "combat", "beginning_combat"
                self.assertEqual((), build_room_unlock_offers(engine, "A", room))

                # Restore main phase, empty stack, active player with priority.
                state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
                state.phase, state.step = "precombat_main", "main"
                state.priority_player = "A"
                offers = build_room_unlock_offers(engine, "A", room)
                self.assertEqual(1, len(offers))
                offer_dict = offers[0].to_dict()
                self.assertEqual("Lantern Court", offer_dict["door"])

                # Negative: stale/forged commit fails closed without unlocking.
                before = authoritative_state_hash(state)
                with self.assertRaises(GameRuleError):
                    commit_room_unlock(
                        engine,
                        seat="A",
                        response={**offer_dict, "proposal_fingerprint": "0" * 64},
                    )
                self.assertEqual(before, authoritative_state_hash(state))

                # Positive: valid commit unlocks immediately, uses no stack, retains priority.
                commit_room_unlock(engine, seat="A", response={**offer_dict, "pay": "auto"})
                self.assertIn("Lantern Court", room.shared_type_doors.unlocked)
                self.assertEqual([], state.stack)
                self.assertEqual("A", state.priority_player)

                # Interaction: once both doors are unlocked, no further unlock offer exists.
                self.assertEqual((), build_room_unlock_offers(engine, "A", room))
            finally:
                room_db.close()

    # ------------------------------------------------------------------
    # CR 117.2a: Triggered abilities wait until a player would receive priority
    # ------------------------------------------------------------------
    def test_b11w5_cr117_2a_triggers_wait_for_priority_window(self):
        session = self._main_session(115117201, players=4)
        engine = session.engine
        state = engine.state
        owner = TriggerProcessingOwner(engine)

        # Positive: creating a pending trigger batch during an action does NOT touch the stack immediately.
        resolving = self._put_stack_blocker(engine, "S-RESOLVING")
        items = [
            {
                "stack_id": engine._stable_runtime_id("stack", "T-C"),
                "ref": "T-C",
                "kind": "triggered_ability",
                "controller": "C",
                "label": "Seat C trigger",
                "visibility": list(engine.seats),
                "context": {},
            },
            {
                "stack_id": engine._stable_runtime_id("stack", "T-A"),
                "ref": "T-A",
                "kind": "triggered_ability",
                "controller": "A",
                "label": "Seat A trigger",
                "visibility": list(engine.seats),
                "context": {},
            },
        ]
        batch = create_pending_trigger_batch(
            batch_id=engine._stable_runtime_id("trigger-batch", "b11w5"),
            ref="TB-1",
            items=items,
            apnap_order=engine.apnap_order(),
            turn_sequence=state.turn_sequence,
            priority_epoch=state.priority_epoch,
        )
        state.pending_trigger_batches.append(batch)
        # Stack still only holds the resolving item — triggered abilities haven't jumped onto stack yet.
        self.assertEqual([resolving.ref], [i.ref for i in state.stack])

        # Interaction: stabilization places pending triggers in APNAP order (A first/bottom, C on top) when priority would be granted.
        state.priority_player = None
        engine._stabilize()
        self.assertEqual(
            [resolving.ref, "T-A", "T-C"],
            [i.ref for i in state.stack],
        )
        self.assertEqual([], state.pending_trigger_batches)

        # Negative: placing a batch with an unknown controller fails closed without mutating state.
        before = authoritative_state_hash(state)
        bad_item = {**items[0], "ref": "T-BAD", "stack_id": "stack-T-BAD", "controller": "Z"}
        with self.assertRaises(ValueError):
            create_pending_trigger_batch(
                batch_id="batch-bad",
                ref="TB-BAD",
                items=[bad_item],
                apnap_order=engine.apnap_order(),
                turn_sequence=state.turn_sequence,
                priority_epoch=state.priority_epoch,
            )
        self.assertEqual(before, authoritative_state_hash(state))

    # ------------------------------------------------------------------
    # CR 117.2e: No player has priority while a spell or ability is resolving
    # ------------------------------------------------------------------
    def test_b11w5_cr117_2e_no_priority_during_resolution_choice(self):
        session = self._main_session(115117205, players=2)
        engine = session.engine
        state = engine.state
        spell = self._put_stack_blocker(engine, "S-MID-RESOLVE")
        spell.context["currently_resolving"] = True
        state.priority_player = None

        # Negative: while resolving, no player has priority and unrequested mana plans fail closed.
        island = self._islands(engine, "A", 1)[0]
        engine.move_card(island.object_id, "battlefield", controller="A", log=False)
        island.tapped = False
        for seat in ("A", "B"):
            before = authoritative_state_hash(state)
            with self.assertRaisesRegex(GameRuleError, "does not have priority"):
                engine._check_priority(seat)
            with self.assertRaises(GameRuleError):
                engine._pass_priority(seat)
            self.assertEqual(before, authoritative_state_hash(state))
        before = authoritative_state_hash(state)
        with self.assertRaisesRegex(GameRuleError, "does not have priority"):
            engine._activate_mana_plan("A", [{"source": island.ref, "bundle": {"U": 1}}])
        self.assertEqual(before, authoritative_state_hash(state))
        self.assertFalse(island.tapped)
        self.assertIsNone(state.priority_player)

    # ------------------------------------------------------------------
    # CR 118.3c: Activating mana abilities is not mandatory, even to pay a cost
    # ------------------------------------------------------------------
    def test_b11w5_cr118_3c_mana_ability_activation_is_optional(self):
        session = self._main_session(115118303, players=2)
        engine = session.engine
        state = engine.state
        island = self._islands(engine, "A", 1)[0]
        ring = find_fixture_card(engine, "A", "Sol Ring")
        engine.move_card(island.object_id, "battlefield", controller="A", log=False)
        engine.move_card(ring.object_id, "hand", log=False)
        island.tapped = False

        # Negative: with manual empty payment, engine never force-activates the untapped Island.
        engine.pump()
        before = authoritative_state_hash(session.state)
        rejected = session.act("pilot:A", {"a": "cast", "card": ring.ref, "pay": "manual", "payment": {}})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertFalse(session.state.cards[island.object_id].tapped)
        self.assertEqual("hand", session.state.cards[ring.object_id].zone)
        self.assertEqual(0, sum(session.state.players["A"].mana_pool.values()))

        # Positive: explicit auto-payment activates the mana ability and casts the spell.
        accepted = session.act("pilot:A", {"a": "cast", "card": ring.ref, "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertTrue(session.state.cards[island.object_id].tapped)
        self.assertEqual("stack", session.state.cards[ring.object_id].zone)
        self.assertEqual(0, sum(session.state.players["A"].mana_pool.values()))

    # ------------------------------------------------------------------
    # CR 118.10: Each payment of a cost applies to only one spell or ability
    # ------------------------------------------------------------------
    def test_b11w5_cr118_10_single_payment_cannot_pay_two_costs(self):
        session = self._main_session(115118100, players=2)
        engine = session.engine
        state = engine.state

        # Part 1: One tapped mana source / one pool unit cannot pay two {1} costs.
        island1, island2 = self._islands(engine, "A", 2)
        first_spell = find_fixture_card(engine, "A", "Sol Ring")
        engine.move_card(island1.object_id, "battlefield", controller="A", log=False)
        engine.move_card(first_spell.object_id, "hand", log=False)
        island1.tapped = False
        engine._cast("A", {"card": first_spell.ref, "pay": "auto"})
        self.assertTrue(island1.tapped)
        self.assertEqual("stack", first_spell.zone)

        # Negative: paying a second {1} cost (instant-speed activated ability) cannot reuse the already-tapped Island.
        draw_source = find_fixture_card(engine, "A", "Sensei's Divining Top")
        engine.move_card(draw_source.object_id, "battlefield", controller="A", log=False)
        mana_cost_ability = parse_activated_abilities(
            card_name="Paid Draw Fixture",
            oracle_text="{U}: Draw a card.",
            keywords=(),
        )[0]
        orig_activated = engine._activated_abilities
        with patch.object(
            engine,
            "_activated_abilities",
            side_effect=lambda card: (mana_cost_ability,) if card.object_id == draw_source.object_id else orig_activated(card),
        ):
            state.priority_player = "A"
            before = authoritative_state_hash(state)
            with self.assertRaises(GameRuleError):
                engine._activate("A", {"source": draw_source.ref, "ability": mana_cost_ability.ability_id, "pay": "auto"})
            self.assertEqual(before, authoritative_state_hash(state))

            # Interaction: supplying a second independent mana source pays the second cost cleanly.
            engine.move_card(island2.object_id, "battlefield", controller="A", log=False)
            island2.tapped = False
            engine._activate("A", {"source": draw_source.ref, "ability": mana_cost_ability.ability_id, "pay": "auto"})
            self.assertTrue(island2.tapped)
            self.assertEqual(2, len(state.stack))

        # Part 2: Sacrificing a single permanent pays only one activation cost, not two.
        sac_a = draw_source
        ability = parse_activated_abilities(
            card_name="Single Sac Fixture",
            oracle_text="Sacrifice this artifact: Draw a card.",
            keywords=(),
        )[0]
        with patch.object(
            engine,
            "_activated_abilities",
            side_effect=lambda card: (ability,) if card.object_id == sac_a.object_id else orig_activated(card),
        ):
            state.priority_player = "A"
            engine._activate("A", {"source": sac_a.ref, "ability": ability.ability_id})
            self.assertEqual("graveyard", sac_a.zone)
            before = authoritative_state_hash(state)
            with self.assertRaises(GameRuleError):
                engine._activate("A", {"source": sac_a.ref, "ability": ability.ability_id})
            self.assertEqual(before, authoritative_state_hash(state))
