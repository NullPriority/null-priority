"""CR 113.2c, 205.1b, 508.1 and 611.2a. Each resolution grants an attack trigger."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import unittest
import json

from native_database_fixture import bound_native_database_setup
from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject_unchanged

from activated_oracle_fixture import ActivatedOracleFixture
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.temporary_ability_grant import TEMPORARY_QUOTED_GRANT_CAPABILITY

ORACLE = "8d38194e-b607-4ff4-9c19-0e8636d463bf"


class RetainingAttackGrantTests(ActivatedOracleFixture, unittest.TestCase):
    setUpClass = bound_native_database_setup(
        filename="retaining-land.sqlite3", deck_name="Activation",
        sources=("bound-effect-program-cards.json", "precons-wave3-cards.json", "announced-x-activation-cards.json"),
    )

    def test_withdrawal_and_mutated_grant(self):
        self.assert_shared_capability_required(ORACLE, TEMPORARY_QUOTED_GRANT_CAPABILITY)
        record = self.db.by_oracle_id(ORACLE)
        for old, new in (("attacks,", "attacks twice,"), ("still a land.", "still a land. Draw two cards instead.")):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(changed, capability_registry=self.registry).status)

    def test_two_grants_pay_separately_and_expire_but_counters_remain(self):
        game = self.session(611202615)
        land = self.add(game.engine, "Raging Ravine")
        land.acquired_control_turn_count = -1
        for index, name in enumerate(("Mountain", "Forest", "Generic Bound Plains", "Generic Bound Plains")):
            self.add(game.engine, name, ref=f"next-turn-land-{index}")
        scenario.prepare_checkpoint(self, game, land, mana={"C": 4, "R": 2, "G": 2})
        ability, = (item for item in game.engine._activated_abilities(land) if item.cost_text == "{2}{R}{G}")
        action = f"activate:{land.ref}:{ability.ability_id}"
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": action, "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        for _ in range(2):
            self.play(game, action, pay="auto")
            self.resolve_top(game)
        current = game.state.cards[land.object_id]
        types, subtypes, _ = game.engine._effective_type_parts(current)
        self.assertTrue({"land", "creature"} <= types)
        self.assertIn("elemental", subtypes)
        self.assertEqual({"R", "G"}, set(game.engine._effective_card_data(current)["colors"]))
        self.assertEqual(3, game.engine._numeric_stat(current.object_id, "power"))
        self.attack(game, [(current, "C")])
        self.assertEqual(2, self.trigger_count(game, current))
        game = self.replay(game, load=True)
        for count in (1, 2):
            self.resolve_top(game)
            self.assertEqual(count, game.state.cards[land.object_id].counters["+1/+1"])
            self.assertEqual(3 + count, game.engine._numeric_stat(land.object_id, "toughness"))
        self.until(game, lambda s: s.state.active_player == "B")
        game = self.replay(game, load=True)
        current = game.state.cards[land.object_id]
        self.assertNotIn("creature", game.engine._effective_type_parts(current)[0])
        self.assertEqual(2, current.counters["+1/+1"])
        from test_qualified_public_history import QualifiedPublicHistoryNativeTests

        QualifiedPublicHistoryNativeTests.until(
            self, game, lambda s: s.state.active_player == "A" and s.state.phase == "precombat_main",
        )
        self.play(game, self._ravine_actions(game, current)["ab3"]["id"], pay="auto")
        self.resolve_top(game)
        self.assertEqual(5, game.engine._numeric_stat(land.object_id, "power"))
        self.replay(game, load=True)

    def _ravine_actions(self, game, land):
        self.priority(game, "A")
        rows = game.packet("pilot:A", full=True)["decision"]["legal_actions"]
        return {row["ability"]: row for row in rows if row.get("source") == land.ref and row["action"] == "activate"}

    def test_retaining_land_enters_tapped_and_offers_both_colors_without_animation(self):
        from test_qualified_public_history import QualifiedPublicHistoryNativeTests

        exercised = set()
        for index, color in enumerate("RG"):
            with self.subTest(oracle_id=ORACLE, color=color):
                game = self.session(611202620 + index)
                land = self.add(game.engine, "Raging Ravine", zone="hand")
                self.assertEqual(ORACLE, land.oracle_id)
                scenario.prepare_checkpoint(self, game, land)
                play = {"action_id": "play-land:" + land.ref}
                reject_unchanged(self, game, "pilot:B", play)
                self.assertIn(play["action_id"], {row["id"] for row in game.packet(
                    "pilot:A", full=True)["decision"]["legal_actions"]})
                scenario.accepted_action(self, game.act, "pilot:A", play)
                current = game.state.cards[land.object_id]
                self.assertEqual(("battlefield", True), (current.zone, current.tapped))
                self.assertFalse(game.state.stack)
                self.assertEqual(0, game.state.players["A"].land_plays_remaining)
                reject_unchanged(self, game, "pilot:A", play)
                reject_unchanged(self, game, "pilot:A", {"action_id": f"activate:{current.ref}:ab2",
                                                        "mana_output": {color: 1}})
                self.assertNotIn("ab2", self._ravine_actions(game, current))
                until = QualifiedPublicHistoryNativeTests.until
                until(self, game, lambda s: s.state.active_player == "B")
                until(self, game, lambda s: s.state.active_player == "A" and s.state.phase == "precombat_main")
                current = game.state.cards[land.object_id]
                self.assertFalse(current.tapped)
                self.assertEqual({"land"}, set(game.engine._effective_type_parts(current)[0]))
                offer = self._ravine_actions(game, current)["ab2"]
                self.assertTrue(offer["mana_ability"])
                self.assertCountEqual([{"R": 1}, {"G": 1}], [
                    option["value"] for option in offer["choice_schema"]["mana_output"]["options"]
                ])
                command = {"action_id": offer["id"], "mana_output": {color: 1}}
                reject_unchanged(self, game, "pilot:B", command)
                reject_unchanged(self, game, "pilot:A", {**command, "mana_output": {"U": 1}})
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertFalse(game.state.stack)
                self.assertTrue(game.state.cards[land.object_id].tapped)
                self.assertEqual({color: 1}, {key: n for key, n in game.state.players["A"].mana_pool.items() if n})
                reject_unchanged(self, game, "pilot:A", command)
                self.replay(game, load=True)
                exercised.add((land.oracle_id, color))
        self.assertEqual({(ORACLE, "R"), (ORACLE, "G")}, exercised)

    def test_activation_payment_sickness_source_blink_and_repeated_grant_resolution(self):
        exercised = set()
        for index, case in enumerate(("new", "left", "trigger", "other")):
            with self.subTest(oracle_id=ORACLE, case=case):
                game = self.session(611202630 + index)
                land = self.add(game.engine, "Raging Ravine", zone="hand" if case == "new" else "battlefield")
                self.assertEqual(ORACLE, land.oracle_id)
                body = self.add(game.engine, "Generic Bound Body")
                body.acquired_control_turn_count = -1
                if case != "new":
                    land.acquired_control_turn_count = -1
                untap = self.add(game.engine, "Burst of Energy", zone="hand")
                blink = self.add(game.engine, "Cloudshift", zone="hand")
                private = self.add(game.engine, "Generic Bound Growth", zone="hand", ref="private-attack")
                self.add(game.engine, "Generic Bound Plains", ref="blink-payment")
                price = {"C": 2, "R": 1, "G": 1}
                scenario.prepare_checkpoint(self, game, land, mana={key: n * 2 for key, n in price.items()})
                if case == "new":
                    self.play(game, "play-land:" + land.ref)
                    land = game.state.cards[land.object_id]
                    self.assertTrue(land.tapped)
                original = land.logical_object_id
                offer = self._ravine_actions(game, land)["ab3"]
                self.assertFalse(offer.get("mana_ability"))
                action = {"action_id": offer["id"], "pay": "manual", "payment": price}
                reject_unchanged(self, game, "pilot:B", action)
                reject_unchanged(self, game, "pilot:A", {**action, "payment": {"C": 3, "R": 1}})
                for depth in (1, 2):
                    self.priority(game, "A")
                    scenario.accepted_action(self, game.act, "pilot:A", action)
                    self.assertEqual(depth, len(game.state.stack))
                    self.assertEqual(land.object_id, game.state.stack[-1].source_object_id)
                    self.assertEqual(ORACLE + ":ability:ab3", game.state.stack[-1].semantic_key)
                    self.assertEqual("priority", game.state.pending_decision.kind)
                    self.assertEqual(4 * (2 - depth), sum(game.state.players["A"].mana_pool.values()))
                game = self.replay(game, load=True)
                self.resolve_top(game)
                current = game.state.cards[land.object_id]
                self.assertEqual(case == "new", current.tapped)
                self.assertTrue({"creature", "land"} <= game.engine._effective_type_parts(current)[0])
                self.assertEqual(3, game.engine._numeric_stat(land.object_id, "power"))
                for viewer in ("pilot:B", "spectator"):
                    public = json.dumps(game.packet(viewer, full=True))
                    self.assertIn(current.ref, public)
                    self.assertNotIn(private.ref, public)
                if case == "left":
                    self.cast_for(game, "A", blink, [current.ref])
                    self.resolve_top(game)
                self.resolve_top(game)
                if case == "new":
                    self.cast_for(game, "A", untap, [current.ref])
                    self.resolve_top(game)
                    self.assertFalse(game.state.cards[land.object_id].tapped)
                    self.assertNotIn("ab2", self._ravine_actions(game, current))
                    reject_unchanged(self, game, "pilot:A", {"action_id": f"activate:{current.ref}:ab2",
                                                            "mana_output": {"R": 1}})
                    self.until(game, lambda s: s.state.pending_decision and s.state.pending_decision.kind == "combat.attackers")
                    reject_unchanged(self, game, "pilot:A", {"action_id": "attack", "attackers": {current.ref: "B"}})
                if case == "other":
                    self.play(game, self._ravine_actions(game, current)["ab2"]["id"], mana_output={"G": 1})
                    self.assertFalse(game.state.stack)
                    self.assertEqual(1, game.state.players["A"].mana_pool["G"])
                if case in ("other", "new"):
                    self.attack(game, [(body, "B")])
                    self.assertEqual(0, self.trigger_count(game, current))
                if case == "other":
                    # The ordinary declaration above has its own complete replay. Start
                    # the additional attacking-entry interaction at a new checkpoint.
                    self.replay(game, load=True)
                    entered = game.engine.create_token(
                        "A", name="Late attacker", copy_of=game.state.cards[body.object_id].ref,
                        tapped=True, attacking="C", reason="Attacking entry after declaration",
                    )
                    self.assertEqual(1, len(entered))
                    self.assertEqual(2, len(game.state.combat.attackers))
                    self.assertEqual(0, self.trigger_count(game, current))
                    self.checkpoint(game)
                if case == "trigger":
                    self.attack(game, [(current, "B")])
                    self.assertEqual(2, self.trigger_count(game, current))
                    self.assertTrue(all(item.semantic_key == ORACLE + ":trigger:front:n3:granted"
                                        for item in game.state.stack))
                    self.resolve_top(game)
                    self.assertEqual(1, game.state.cards[land.object_id].counters["+1/+1"])
                    self.cast_for(game, "A", blink, [current.ref])
                    self.resolve_top(game)
                    game = self.replay(game, load=True)
                    self.resolve_top(game)
                if case in ("trigger", "left"):
                    returned = game.state.cards[land.object_id]
                    self.assertNotEqual(original, returned.logical_object_id)
                    self.assertEqual(("battlefield", True), (returned.zone, returned.tapped))
                    self.assertNotIn("creature", game.engine._effective_type_parts(returned)[0])
                    self.assertFalse(returned.counters.get("+1/+1"))
                self.replay(game, load=True)
                exercised.add((land.oracle_id, case))
        self.assertEqual({(ORACLE, label) for label in ("new", "left", "trigger", "other")}, exercised)
