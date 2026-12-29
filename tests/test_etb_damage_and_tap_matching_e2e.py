"""Real-engine E2E catalog-action suite for ETB damage-and-tap matching permanents.

Target card:
- Thundermaw Hellkite (e958144e-01bc-46ff-8f56-ddf2eb098630)
  * ``front:n1`` (Flying): exact, lowerable=True.
  * ``front:n2`` (Haste): exact, lowerable=True.
  * ``front:n3`` (ETB: deals 1 damage to each creature with flying your opponents
    control; tap those creatures): exact, lowerable=True, reusing
    ``damage.amount.positive``, ``permanent.tap.effect``,
    ``trigger.effect.fixed_event``, ``trigger.event.normalized_zone_change``,
    and ``trigger.placement.apnap`` (0 new capabilities).
"""

from __future__ import annotations

import unittest

from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    find_legal_action,
    make_unique_sentinel,
    require_catalog_card,
)
from quorune.carddb import CardDatabase
from quorune.compiler.etb_damage_and_tap_matching_templates import (
    etb_damage_and_tap_matching_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.etb_damage_and_tap_matching import (
    DEPENDENCIES as ETB_DAMAGE_TAP_DEPS,
    TEMPLATE as ETB_DAMAGE_TAP_TEMPLATE,
    EtbDamageAndTapMatchingSpec,
    etb_damage_and_tap_matching_effect,
    validate_effect_dict,
)
from quorune.turn_step_owner import TURN_STEPS


THUNDERMAW_NAME = "Thundermaw Hellkite"
THUNDERMAW_ORACLE_ID = "e958144e-01bc-46ff-8f56-ddf2eb098630"
ALL_PROFILES = ("commander_review", "commander_duel", "traditional")


class EtbDamageAndTapMatchingE2ETests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "ETB Damage and Tap Matching E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Mountain", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _compile(self, name: str, expected_oracle_id: str, profile: str = "commander_review"):
        record = require_catalog_card(self, self.db, name)
        self.assertEqual(record.oracle_id, expected_oracle_id)
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile=profile,
        )
        return record, ir

    def _grant_main_priority(self, game, seat: str) -> dict:
        engine = game.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.started = True
        engine.state.active_player = seat
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        engine.state.priority_passes = []
        engine._grant_priority(seat)
        engine.pump()
        return game.packet(f"pilot:{seat}", full=True)

    def _advance_until(self, game, predicate, *, max_steps: int = 200) -> None:
        for _ in range(max_steps):
            if predicate(game):
                return
            principals = list(game.pending_principals())
            if not principals:
                self.fail("Game stalled with no pending principals")
            principal = principals[0]
            packet = game.packet(principal, full=True)
            decision = packet.get("decision") or {}
            kind = decision.get("kind")
            if kind == "priority":
                res = game.act(principal, {"a": "pass"})
                self.assertTrue(res.ok, res.summary)
            elif kind in ("declare_attackers", "combat.attackers"):
                res = game.act(principal, {"action_id": "attack", "attackers": {}})
                self.assertTrue(res.ok, res.summary)
            elif kind in ("declare_blockers", "combat.blockers"):
                res = game.act(principal, {"action_id": "block", "blocks": {}})
                self.assertTrue(res.ok, res.summary)
            else:
                self.fail(f"Unexpected decision while advancing: {kind!r} ({decision!r})")
        self.fail("Did not reach target state within max_steps")

    def _resolve_stack(self, game, *, max_steps: int = 40) -> None:
        for _ in range(max_steps):
            if not game.state.stack:
                return
            principals = list(game.pending_principals())
            if not principals:
                self.fail("Stack non-empty with no pending principals")
            res = game.act(principals[0], {"a": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.fail("Stack did not empty within max_steps")

    def _cast_from_hand_legal_action(self, game, seat: str, card_ref: str) -> dict:
        principal = f"pilot:{seat}"
        packet = game.packet(principal, full=True)
        action = find_legal_action(
            packet,
            predicate=lambda row: row.get("action") == "cast" and row.get("card") == card_ref,
        )
        self.assertIsNotNone(action, f"Expected legal cast action for {card_ref!r}")
        res = game.act(principal, {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        return action

    def test_etb_damage_and_tap_matching_compile_all_profiles(self) -> None:
        for profile in ALL_PROFILES:
            _, ir = self._compile(THUNDERMAW_NAME, THUNDERMAW_ORACLE_ID, profile=profile)
            self.assertEqual(ir.status, "exact", f"{profile}: {ir.to_dict()}")
            self.assertEqual(len(ir.material_residuals), 0, f"{profile}: residuals remain")
            nodes = {node.node_id: node for node in ir.faces[0].nodes}
            self.assertTrue(nodes["front:n1"].exact)
            self.assertTrue(nodes["front:n2"].exact)
            etb_node = nodes["front:n3"]
            self.assertTrue(etb_node.exact)
            self.assertTrue(etb_node.lowerable)
            self.assertEqual(etb_node.template_id, ETB_DAMAGE_TAP_TEMPLATE)
            self.assertEqual(
                tuple(etb_node.capability_dependencies),
                tuple(sorted(ETB_DAMAGE_TAP_DEPS)),
            )

        # Negative compiler and schema validation guards.
        self.assertIsNone(
            etb_damage_and_tap_matching_template(
                "When this creature enters, it deals 1 damage to each creature with flying your opponents control. Tap those creatures.",
                source_is_permanent=False,
            )
        )
        self.assertIsNone(
            etb_damage_and_tap_matching_template(
                "When this creature enters, it deals 1 damage to each creature your opponents control.",
                source_is_permanent=True,
            )
        )
        with self.assertRaises(ValueError):
            EtbDamageAndTapMatchingSpec(amount=0, scope="opponents_control")
        with self.assertRaises(ValueError):
            EtbDamageAndTapMatchingSpec(
                amount=1,
                scope="opponents_control",
                required_keywords=("flying",),
                excluded_keywords=("flying",),
            )
        bad_effect = etb_damage_and_tap_matching_effect(
            amount=1,
            scope="opponents_control",
            required_keywords=("flying",),
        )
        bad_effect["extra"] = True
        with self.assertRaises(ValueError):
            validate_effect_dict(bad_effect)

    def test_etb_damage_and_tap_matching_e2e_thundermaw_hellkite_flow(self) -> None:
        self._compile(THUNDERMAW_NAME, THUNDERMAW_ORACLE_ID)
        for dep_name in (
            "Suntail Hawk",
            "Storm Crow",
            "Ornithopter",
            "Grizzly Bears",
            "Air Elemental",
            "Mountain",
        ):
            require_catalog_card(self, self.db, dep_name)

        game = self.session(922401)
        hellkite_ref = make_unique_sentinel("thundermaw", "a-hellkite")
        own_flyer_ref = make_unique_sentinel("thundermaw", "a-ornithopter")
        b_hawk_ref = make_unique_sentinel("thundermaw", "b-hawk")
        b_crow_ref = make_unique_sentinel("thundermaw", "b-crow")
        b_bears_ref = make_unique_sentinel("thundermaw", "b-bears")
        c_air_ref = make_unique_sentinel("thundermaw", "c-air")
        b_hidden_ref = make_unique_sentinel("thundermaw", "b-hand-secret")

        # Stage five real Mountains on A's battlefield before entering main phase.
        mountains = []
        for idx in range(5):
            m_ref = make_unique_sentinel("thundermaw", f"a-mtn-{idx}")
            mountains.append(self.add(game.engine, "Mountain", seat="A", zone="battlefield", ref=m_ref))

        hellkite = self.add(game.engine, THUNDERMAW_NAME, seat="A", zone="hand", ref=hellkite_ref)
        own_flyer = self.add(game.engine, "Ornithopter", seat="A", zone="battlefield", ref=own_flyer_ref)
        b_hawk = self.add(game.engine, "Suntail Hawk", seat="B", zone="battlefield", ref=b_hawk_ref)
        b_crow = self.add(game.engine, "Storm Crow", seat="B", zone="battlefield", ref=b_crow_ref)
        b_bears = self.add(game.engine, "Grizzly Bears", seat="B", zone="battlefield", ref=b_bears_ref)
        c_air = self.add(game.engine, "Air Elemental", seat="C", zone="battlefield", ref=c_air_ref)
        c_air.tapped = True

        # Hidden card sentinel in opponent B's hand.
        hidden = self.add(game.engine, "Plains", seat="B", zone="hand", ref=b_hidden_ref)
        hidden.known_to = ["B"]
        hidden.revealed_to = []

        self._grant_main_priority(game, "A")
        assert_sentinel_hidden(self, game, b_hidden_ref, ("pilot:A", "pilot:C", "pilot:D", "spectator"))

        # Rollback check: an illegal cast action (wrong target/card ref) must leave state unchanged.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": f"cast:{b_hidden_ref}", "pay": "auto"}),
        )

        # Cast Thundermaw Hellkite via its unmodified legal action (auto-tapping the 5 real Mountains).
        self._cast_from_hand_legal_action(game, "A", hellkite_ref)
        self.assertTrue(all(m.tapped for m in mountains))
        self.assertEqual(len(game.state.stack), 1)

        # Resolve the creature spell; its ETB trigger is placed onto the stack.
        self._advance_until(
            game,
            lambda g: hellkite.zone == "battlefield" and len(g.state.stack) == 1,
            max_steps=40,
        )
        assert_sentinel_hidden(self, game, b_hidden_ref, ("pilot:A", "pilot:C", "pilot:D", "spectator"))

        # Resolve the ETB trigger.
        event_cursor = len(game.state.events)
        self._resolve_stack(game)
        new_events = game.state.events[event_cursor:]

        # Verify CR 608.2 + CR 704.3: Suntail Hawk (1/1 flyer) was tapped before SBA destroyed it.
        self.assertEqual(b_hawk.zone, "graveyard")
        tapped_log_refs = {
            ev.details.get("object")
            for ev in new_events
            if ev.code == "permanent.tap"
        }
        self.assertIn(b_hawk_ref, tapped_log_refs)
        self.assertIn(b_crow_ref, tapped_log_refs)
        self.assertNotIn(c_air_ref, tapped_log_refs)
        self.assertNotIn(own_flyer_ref, tapped_log_refs)
        self.assertNotIn(b_bears_ref, tapped_log_refs)

        # Opponent B's Storm Crow (1/2 flyer): took 1 damage and tapped.
        self.assertEqual(b_crow.zone, "battlefield")
        self.assertEqual(b_crow.marked_damage, 1)
        self.assertTrue(b_crow.tapped)

        # Opponent C's already-tapped Air Elemental (4/4 flyer): took 1 damage and stayed tapped.
        self.assertEqual(c_air.zone, "battlefield")
        self.assertEqual(c_air.marked_damage, 1)
        self.assertTrue(c_air.tapped)

        # Opponent B's Grizzly Bears (2/2 non-flyer): completely untouched.
        self.assertEqual(b_bears.zone, "battlefield")
        self.assertEqual(b_bears.marked_damage, 0)
        self.assertFalse(b_bears.tapped)

        # Controller A's own Ornithopter (0/2 flyer): completely untouched.
        self.assertEqual(own_flyer.zone, "battlefield")
        self.assertEqual(own_flyer.marked_damage, 0)
        self.assertFalse(own_flyer.tapped)

        # Thundermaw Hellkite itself is untapped and ready to attack immediately (Haste).
        self.assertEqual(hellkite.zone, "battlefield")
        self.assertEqual(hellkite.marked_damage, 0)
        self.assertFalse(hellkite.tapped)

        # Advance to declare attackers on the same turn and attack opponent B with Haste.
        b_life_before = game.state.players["B"].life
        current_turn = game.state.turn_sequence
        self._advance_until(
            game,
            lambda g: (
                g.state.turn_sequence == current_turn
                and g.state.active_player == "A"
                and g.state.step == "declare_attackers"
                and list(g.pending_principals()) == ["pilot:A"]
            ),
            max_steps=40,
        )
        atk_res = game.act("pilot:A", {"action_id": "attack", "attackers": {hellkite_ref: "B"}})
        self.assertTrue(atk_res.ok, atk_res.summary)

        # B has no untapped flying blockers; attack connects for 5 damage.
        self._advance_until(
            game,
            lambda g: (
                g.state.players["B"].life == b_life_before - 5
                and g.state.phase == "postcombat_main"
            ),
            max_steps=60,
        )
        assert_sentinel_hidden(self, game, b_hidden_ref, ("pilot:A", "pilot:C", "pilot:D", "spectator"))

        reloaded = assert_replay_hash_match(self, self, game)
        self.assertEqual(
            authoritative_state_hash(self.replay(reloaded, load=True).state),
            authoritative_state_hash(game.state),
        )


if __name__ == "__main__":
    unittest.main()
