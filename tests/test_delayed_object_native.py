"""CR603.7: real combat creates delayed actions without immediate movement."""
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
import json,tempfile,unittest
from dataclasses import replace
from pathlib import Path
from common import ROOT
from fixture_db_support import attach_fixture_db_deck
from inherited_composition_fixture import InheritedNativeFixture
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


class PaidSacrificeReturnTests(InheritedNativeFixture, unittest.TestCase):
    """One exact paid departure, an independent next-end-step trigger, then owner entry."""

    @classmethod
    def setUpClass(cls):
        from common import DB_PATH

        attach_fixture_db_deck(
            cls, DB_PATH, "Paid sacrifice return",
            commander="Isamaru, Hound of Konda", land="Plains", land_count=30,
        )

    tearDownClass = native_fixture.native_database_teardown(temporary_attribute=None)

    def _scene(self, seed, *, zone="battlefield", creature="Grizzly Bears", seat="A"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "The Guardian of Forever", zone=zone, ref="guardian")
        self.assertEqual("5144361a-0308-49b8-96e6-c948d4beae09", source.oracle_id)
        self.assert_closed(game, source)
        paid = self.add(game.engine, creature, seat=seat, ref="traveller")
        return game, source, paid

    def _price(self, game, source, paid):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        row, = [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")]
        self.assertFalse(row.get("target_schema"))
        return {"action_id": row["id"], "cost_cards": [paid.ref], "pay": "auto"}

    def _pay(self, game, source, paid):
        command = self._price(game, source, paid)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:D", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)

    def _next_end(self, game, *, seat="A", count=1):
        from runtime_assertion_support import advance_journey_until

        advance_journey_until(self, game, lambda s: s.state.step == "end_step" and s.state.active_player == seat
                              and len(s.state.stack) == count and not s.state.pending_trigger_batches)
        self.assertTrue(all(i.context.get("delayed_trigger_ref") and i.controller == "A" for i in game.state.stack))
        return game.state.stack[-1]

    def test_guardian_original_and_defender(self):
        for allowed in (False, True):
            with self.subTest(attack_permission=allowed):
                game, source, paid = self._scene(70203020 + allowed)
                source.acquired_control_turn_count = paid.acquired_control_turn_count = -1
                if allowed:
                    permit = self.add(game.engine, "Wakestone Gargoyle")
                scenario.prepare_checkpoint(self, game, source, mana={"C": 1, "W": 1})
                self.assertEqual((0, 6), tuple(game.engine._numeric_stat(source.object_id, k)
                                              for k in ("power", "toughness")))
                self.assertIn("defender", game.engine._combat_keywords(source))
                if allowed:
                    actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    offer, = [a for a in actions if a["id"].startswith("activate:" + permit.ref + ":")]
                    scenario.accepted_action(self, game.act, "pilot:A", {"action_id": offer["id"], "pay": "auto"})
                    self.assertIsNone(self.resolve(game))
                self.until(game, lambda s: s.state.pending_decision.kind == "combat.attackers")
                if not allowed:
                    assert_rejected_action_preserves_state_hash(
                        self, game, "pilot:A", {"action_id": "attack", "attackers": {source.ref: "B"}},
                    )
                self.attack(game, [(source if allowed else paid, "B")])
                self.replay(game)
        game, source, attacker = self._scene(70203022, seat="B")
        attacker.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, source, actor="B", active="B")
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.attackers")
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "attack", "attackers": {attacker.ref: "A"}})
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "block", "blocks": {source.ref: attacker.ref}})
        self.until(game, lambda s: s.state.step == "end_combat")
        self.assertEqual((40, 2), (game.state.players["A"].life, game.state.cards[source.object_id].marked_damage))
        self.replay(game)

    def test_guardian_price_and_eligibility(self):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.continuous_effect_state import commit_continuous_effect
        from quorune.sacrifice_prohibition_model import ResolvedSacrificeProhibition

        game, source, paid = self._scene(60220101, zone="hand")
        second = self.add(game.engine, "Elvish Mystic")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="foreign")
        other = self.add(game.engine, "Hardened Scales")
        blocked = self.add(game.engine, "Memnite")
        commit_continuous_effect(game.state, ResolvedSacrificeProhibition(
            effect_id="cannot-pay", timestamp=game.engine._next_zone_timestamp(),
            subject=ContinuousObjectIdentity(blocked.object_id, blocked.logical_object_id),
        ))
        token, = game.engine.create_token("A", name="Pilot Token", reason="Token control",
            characteristics={"type_line": "Token Creature — Pilot", "power": "1", "toughness": "1"})
        hidden = self.add(game.engine, "Murder", zone="hand", seat="C", ref="private-response")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 11})
        self.cast_for(game, "A", source)
        self.assertIsNone(self.resolve(game))
        command = self._price(game, source, paid)
        for refs in ([], [token], [source.ref], [other.ref], [foreign.ref], [blocked.ref],
                     [paid.ref, second.ref], [paid.ref, paid.ref], ["stale"]):
            with self.subTest(invalid=refs):
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "cost_cards": refs})
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "cost_objects": [second.ref]})
        for index, body in enumerate((paid, second)):
            before = sum(game.state.players["A"].mana_pool.values())
            self._pay(game, source, body)
            self.assertEqual(before - 4, sum(game.state.players["A"].mana_pool.values()))
            self.assertEqual("graveyard", game.state.cards[body.object_id].zone)
            self.assertFalse(game.state.cards[source.object_id].tapped)
            self.assertFalse(game.state.stack[-1].targets)
            self.assertEqual(index, sum(t.active for t in game.state.delayed_triggers))
            self.assertIsNone(self.resolve(game))
        self.assertEqual(2, sum(t.active for t in game.state.delayed_triggers))
        self._next_end(game, count=2)
        self.assertIsNone(self.resolve(game))
        for body in (paid, second):
            self.assertEqual("battlefield", game.state.cards[body.object_id].zone)
        for principal in ("pilot:A", "pilot:B", "spectator"):
            self.assertNotIn(hidden.ref, json.dumps(game.packet(principal, full=True)))
        self.replay(game)
        game, source, paid = self._scene(60220102)
        scenario.prepare_checkpoint(self, game, source, mana={"C": 3})
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:A", {"action_id": command["action_id"], "cost_cards": [paid.ref], "pay": "auto"},
        )

    def test_guardian_end_step_clock_and_replay(self):
        game, source, paid = self._scene(51320010, creature="Elvish Visionary")
        source.tapped = True
        for i in range(4):
            self.add(game.engine, "Plains", ref=f"payment-{i}")
        scenario.prepare_checkpoint(self, game, source, paid)
        self.until(game, lambda s: s.state.active_player == "A" and s.state.step == "end_step")
        self._pay(game, source, paid)
        self.assertFalse(game.state.delayed_triggers)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[paid.object_id].zone)
        self.assertEqual(1, sum(t.active for t in game.state.delayed_triggers))
        self._next_end(game, seat="B")
        before = len(game.state.players["A"].draw_history)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        returned = game.state.cards[paid.object_id]
        self.assertEqual(("battlefield", "A", False), (returned.zone, returned.controller, returned.tapped))
        trigger, = game.state.stack
        self.assertEqual(returned.object_id, trigger.source_object_id)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before + 1, len(game.state.players["A"].draw_history))
        self.replay(game)

    def test_guardian_countered_parent_and_child(self):
        for index, phase in enumerate(("activation", "delayed")):
            with self.subTest(phase=phase):
                game, source, paid = self._scene(60370230 + index)
                stifle = self.add(game.engine, "Stifle", seat="B", zone="hand")
                self.add(game.engine, "Island", seat="B")
                scenario.prepare_checkpoint(self, game, source, stifle, mana={"C": 4})
                self._pay(game, source, paid)
                self.assertFalse(game.state.delayed_triggers)
                self.assertEqual("graveyard", game.state.cards[paid.object_id].zone)
                self.assertFalse(any(game.state.players["A"].mana_pool.values()))
                if phase == "delayed":
                    self.assertIsNone(self.resolve(game))
                    self._next_end(game)
                self.cast_for(game, "B", stifle, [game.state.stack[-1].ref])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertFalse(any(t.active for t in game.state.delayed_triggers))
                self.until(game, lambda s: s.state.active_player == "B" and s.state.step == "end_step")
                self.assertFalse(game.state.stack)
                self.assertEqual("graveyard", game.state.cards[paid.object_id].zone)
                self.replay(game)

    def test_guardian_departure_and_reentry(self):
        for index, response_window in enumerate(("parent", "later", "delayed")):
            with self.subTest(response_window=response_window):
                game, source, paid = self._scene(40070110 + index)
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                revive = self.add(game.engine, "Zombify", zone="hand")
                destroy = self.add(game.engine, "Murder", zone="hand")
                self.add(game.engine, "Island", seat="B")
                self.add(game.engine, "Vedalken Orrery")
                for k in range(4):
                    self.add(game.engine, "Swamp", ref=f"black-{k}")
                scenario.prepare_checkpoint(self, game, source, mana={"C": 8, "B": 3})
                self._pay(game, source, paid)
                first = game.state.cards[paid.object_id].logical_object_id
                self.cast_for(game, "B", bounce, [source.ref])
                self.resolve_top(game)
                self.assertEqual("hand", game.state.cards[source.object_id].zone)
                if response_window != "parent":
                    self.assertIsNone(self.resolve(game))
                if response_window == "delayed":
                    self._next_end(game)
                self.cast_for(game, "A", revive, [paid.ref])
                self.resolve_top(game)
                self.assertEqual("battlefield", game.state.cards[paid.object_id].zone)
                if response_window != "delayed":
                    self.cast_for(game, "A", destroy, [paid.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[paid.object_id].zone)
                current = game.state.cards[paid.object_id].logical_object_id
                self.assertNotEqual(first, current)
                if response_window == "parent":
                    self.assertIsNone(self.resolve(game))
                if response_window != "delayed":
                    self._next_end(game)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(current, game.state.cards[paid.object_id].logical_object_id)
                self.replay(game)

    def test_guardian_stolen_creature_and_controller(self):
        game, source, paid = self._scene(60370701, seat="B")
        theft = self.add(game.engine, "Act of Treason", zone="hand")
        transfer = self.add(game.engine, "Confiscate", seat="C", zone="hand")
        self.add(game.engine, "Vedalken Orrery", seat="C")
        game.state.players["C"].mana_pool.update({"C": 4, "U": 2})
        scenario.prepare_checkpoint(self, game, source, theft, transfer, mana={"C": 6, "R": 1})
        self.cast_for(game, "A", theft, [paid.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.cards[paid.object_id].controller)
        self._pay(game, source, paid)
        self.assertIn(paid.object_id, game.state.players["B"].zones["graveyard"])
        self.cast_for(game, "C", transfer, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("C", game.state.cards[source.object_id].controller)
        trigger = self._next_end(game)
        self.assertEqual("A", trigger.controller)
        self.assertFalse(trigger.targets)
        self.assertIsNone(self.resolve(game))
        returned = game.state.cards[paid.object_id]
        self.assertEqual(("B", "B", "battlefield", False, {}),
                         (returned.owner, returned.controller, returned.zone, returned.tapped, returned.counters))
        self.replay(game)

    def test_guardian_replacement_and_merged_payment(self):
        from quorune.delayed_object_model import PAID_RETURN_CONTEXT

        game, source, paid = self._scene(73103001)
        rest = self.add(game.engine, "Rest in Peace")
        private = self.add(game.engine, "Murder", zone="hand", seat="C", ref="unrelated-private-card")
        scenario.prepare_checkpoint(self, game, source, rest, mana={"C": 4})
        self._pay(game, source, paid)
        self.assertEqual("exile", game.state.cards[paid.object_id].zone)
        receipt = game.state.stack[-1].context[PAID_RETURN_CONTEXT]
        self.assertEqual(["exile"], [row["zone"] for row in receipt["arrivals"]])
        self.assertIsNone(self.resolve(game))
        self._next_end(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[paid.object_id].zone)
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:B", full=True)))
        self.replay(game)

        game, source, paid = self._scene(73103002, creature="Triskelion")
        paid.counters["+1/+1"] = 1
        scales = self.add(game.engine, "Hardened Scales")
        branch = self.add(game.engine, "Branching Evolution")
        scenario.prepare_checkpoint(self, game, source, scales, branch, mana={"C": 4})
        self._pay(game, source, paid)
        self.assertIsNone(self.resolve(game))
        self._next_end(game)
        self.assertEqual("replacement.order", self.resolve(game).kind)
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        selected = next(row["id"] for row in options if row["source"] == scales.ref)
        answer = {"action_id": "choose", "replacement": selected}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", answer)
        scenario.accepted_action(self, game.act, "pilot:A", answer)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(8, game.state.cards[paid.object_id].counters["+1/+1"])
        self.replay(game)

        self._merged_guardian_payment(73103003, "A")
        self._merged_guardian_payment(73103004, "B")

    def test_guardian_ordered_payment_survives_later_mana_replacement(self):
        self._merged_guardian_payment(73103005, "A", later_mana=True)

    def _reject_changed_payment(self, game, principal, answer, source, *, later=False):
        from copy import deepcopy
        from quorune.rules.sacrifice_battlefield_return import PAID_ORDER_FIELD

        # Corrupt only a disposable reload. Each rejected command restores a new state object.
        trial = self.replay(game, load=True)
        original = deepcopy(trial.state.pending_decision.continuation)
        for field in ("payer", "incarnation", "payment_id", "pay", "proposal", "order" if later else "owner"):
            with self.subTest(restored_field=field, replacement=later):
                decision = trial.state.pending_decision
                decision.continuation = deepcopy(original)
                frame = decision.continuation
                response = frame["priority_response"] if later else frame[PAID_ORDER_FIELD]["response"]
                saved = response[PAID_ORDER_FIELD] if later else frame[PAID_ORDER_FIELD]
                if field == "payer":
                    saved["request"]["actor"] = "C"
                elif field == "incarnation":
                    trial.state.cards[source.object_id].zone_change_counter += 1
                elif field == "payment_id":
                    response["_mana_payment_id"] = "D999999"
                elif field == "pay":
                    response["reserve"] = {"C": 1}
                elif field == "proposal":
                    saved["proposal"] = True
                elif field == "order":
                    saved["cards"] = list(reversed(saved["cards"]))
                else:
                    saved["request"]["root_state"]["owner"] = "C"
                assert_rejected_action_preserves_state_hash(self, trial, principal, answer)
                if field == "incarnation":
                    trial.state.cards[source.object_id].zone_change_counter -= 1

    def _merged_guardian_payment(self, seed, owner, *, later_mana=False):
        from quorune.delayed_object_model import PAID_RETURN_CONTEXT
        from quorune.rules.sacrifice_battlefield_return import PAID_ORDER_FIELD

        game, source, paid = self._scene(seed, seat=owner)
        mutant = self.add(game.engine, "Sea-Dasher Octopus", zone="hand", seat=owner)
        if later_mana:
            kibo = self.add(game.engine, "Kibo, Uktabi Prince")
            kibo.acquired_control_turn_count = -1
            for index in range(2):
                self.add(game.engine, "Boon Reflection", ref=f"guardian-boon-{index}")
            scenario.prepare_checkpoint(self, game, source, mutant, kibo, mana={"C": 4, "U": 1})
        elif owner == "B":
            theft = self.add(game.engine, "Act of Treason", zone="hand")
            game.state.players["B"].mana_pool.update({"C": 1, "U": 1})
            scenario.prepare_checkpoint(self, game, source, mutant, theft, mana={"C": 6, "R": 1})
            self.priority(game, "B")
        else:
            scenario.prepare_checkpoint(self, game, source, mutant, mana={"C": 5, "U": 1})
        principal = "pilot:" + owner
        action = self.action(game, owner, mutant)
        option, = [row for row in action["cost_options"] if row["id"].startswith("mutate")]
        scenario.accepted_action(self, game.act, principal, {
            "action_id": action["id"], "cost_option": option["id"], "targets": [paid.ref], "pay": "auto",
        })
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, principal, {"action_id": "choose", "choice": "bottom"})
        self.assertIsNone(self.resolve(game))
        if owner == "B":
            self.cast_for(game, "A", theft, [paid.ref])
            self.assertIsNone(self.resolve(game))
        self.assertIsNotNone(game.state.cards[paid.object_id].permanent_composition)
        self.assertEqual("A", game.state.cards[paid.object_id].controller)
        if later_mana:
            self.priority(game, "A")
            offers = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            offer, = [row for row in offers if row.get("source") == kibo.ref and row.get("ability") == "ab1"]
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": offer["id"]})
            self.resolve_top(game)
            banana, = [c for c in game.state.cards.values() if c.zone == "battlefield" and c.is_token
                       and c.controller == "A" and game.engine.display_name(c.object_id) == "Banana"]
            self.assertEqual(3, game.state.players["A"].mana_pool["C"])
        original = self._price(game, source, paid)
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:A", {**original, PAID_ORDER_FIELD: {}},
        )
        mana = dict(game.state.players["A"].mana_pool)
        self._pay(game, source, paid)
        pending = game.state.pending_decision
        self.assertEqual(("permanent.composition_order", [owner]), (pending.kind, pending.actors))
        self.assertEqual("A", pending.continuation[PAID_ORDER_FIELD]["request"]["actor"])
        from quorune.errors import GameRuleError
        from quorune.rules.sacrifice_battlefield_return import _payment_binding

        saved = pending.continuation[PAID_ORDER_FIELD]
        payment = saved["response"]
        self.assertEqual(saved["binding"], _payment_binding(game.engine, "A", saved, payment))
        for change in ({"pay": "manual"}, {"reserve": {"U": 1}}, {"_mana_payment_id": "changed"}):
            self.assertNotEqual(saved["binding"], _payment_binding(game.engine, "A", saved, {**payment, **change}))
        with self.assertRaises(GameRuleError):
            _payment_binding(game.engine, "B", saved, payment)
        with self.assertRaisesRegex(GameRuleError, "Priority changed"):
            changed = {**saved, "priority": {**saved["priority"], "turn_sequence": True}}
            _payment_binding(game.engine, "A", changed, payment)
        self.assertFalse(game.state.stack)
        self.assertEqual(mana, game.state.players["A"].mana_pool)
        self.assertIsNotNone(game.state.cards[paid.object_id].permanent_composition)
        self.assertNotIn(PAID_ORDER_FIELD, json.dumps(game.packet("pilot:D", full=True)))
        refs = [paid.ref, mutant.ref] if owner == "A" else [mutant.ref, paid.ref]
        answer = {"action_id": "order", "cards": refs}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B" if owner == "A" else "pilot:A", answer)
        assert_rejected_action_preserves_state_hash(self, game, principal, {**answer, "cards": [paid.ref, paid.ref]})
        for internal in (PAID_ORDER_FIELD, "_mana_payment_id", "_mana_replacement_selections"):
            assert_rejected_action_preserves_state_hash(self, game, principal, {**answer, internal: {}})
        if later_mana:
            self._reject_changed_payment(game, principal, answer, source)
        game = self.replay(game, load=True)
        reloaded = game.state.pending_decision.continuation[PAID_ORDER_FIELD]
        self.assertEqual(saved["binding"], _payment_binding(game.engine, "A", reloaded, reloaded["response"]))
        scenario.accepted_action(self, game.act, principal, answer)
        if later_mana:
            self.assertEqual("replacement.order", game.state.pending_decision.kind)
            self.assertEqual(["pilot:A"], game.pending_principals())
            self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
            self.assertEqual(mana, game.state.players["A"].mana_pool)
            self.assertEqual(40, game.state.players["A"].life)
            self.assertEqual("battlefield", game.state.cards[banana.object_id].zone)
            self.assertIsNotNone(game.state.cards[paid.object_id].permanent_composition)
            self.assertFalse(game.state.stack)
            options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
            resume = {"action_id": "choose", "replacement": options[0]["id"]}
            assert_rejected_action_preserves_state_hash(self, game, "pilot:B", resume)
            self._reject_changed_payment(game, "pilot:A", resume, source, later=True)
            game = self.replay(game, load=True)
            scenario.accepted_action(self, game.act, "pilot:A", resume)
            self.assertEqual(48, game.state.players["A"].life)
            self.assertNotIn(banana.object_id, game.state.players["A"].zones["battlefield"])
            self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertEqual(1, len(game.state.stack))
        self.assertEqual("A", game.state.stack[-1].controller)
        self.assertEqual(refs, [game.state.cards[oid].ref for oid in game.state.players[owner].zones["graveyard"]
                                if oid in {paid.object_id, mutant.object_id}])
        receipt = game.state.stack[-1].context[PAID_RETURN_CONTEXT]
        self.assertCountEqual([paid.object_id, mutant.object_id], [r["object_id"] for r in receipt["arrivals"]])
        self.assertIsNone(self.resolve(game))
        self._next_end(game)
        self.assertIsNone(self.resolve(game))
        returned = [game.state.cards[c.object_id] for c in (paid, mutant)]
        self.assertTrue(all(c.zone == "battlefield" and c.controller == owner and c.permanent_composition is None
                            for c in returned))
        self.assertEqual(1, len({c.zone_timestamp for c in returned}))
        self.replay(game)

    def test_guardian_withdrawal_and_receipt(self):
        from unittest.mock import patch
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.delayed_object_actions import bind_delayed_object_instruction
        from quorune.delayed_object_model import (
            PAID_RETURN_CAPABILITY, PAID_RETURN_CONTEXT, PAID_RETURN_DEPENDENCIES, PaidSacrificeReceipt,
        )
        from quorune.oracle_ir import compile_oracle_card

        game, source, paid = self._scene(60220123)
        record = self.db.lookup(source.printed_name, fuzzy=False)
        self.assertFalse(self.db.rulings(record))
        ir = self.assert_shared_capability_required(source.oracle_id, PAID_RETURN_CAPABILITY)
        defender, activation = ir.faces[0].nodes
        self.assert_shared_capability_required(source.oracle_id, "combat.attack.defender")
        self.assertIn("combat.attack.defender", defender.capability_closure)
        self.assertNotIn(PAID_RETURN_CAPABILITY, defender.capability_closure)
        self.assertIn(PAID_RETURN_CAPABILITY, activation.capability_closure)
        self.assertNotIn("combat.attack.defender", activation.capability_closure)
        self.assertEqual("printed-keyword-list-v1", defender.template_id)
        self.assertEqual(tuple(record.oracle_text.splitlines()), (defender.text, activation.text))
        self.assertEqual((9, len(record.oracle_text)), (activation.span.start, activation.span.end))
        program, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if p.event == "activate" and p.effects]
        self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        self.assertIsNone(program.target_schema)
        self.assertLessEqual(set(PAID_RETURN_DEPENDENCIES), set(program.capability_dependencies))
        self.assertNotIn("combat.attack.defender", program.capability_dependencies)
        for cap in PAID_RETURN_DEPENDENCIES:
            with self.subTest(missing=cap):
                deps = [value for value in program.capability_dependencies if value != cap]
                modified = replace(program, capability_dependencies=deps,
                                   capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
                bound = bind_semantic_program_runtime(modified, capability_registry=self.registry, profile="commander_review")
                self.assertFalse(bound["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + cap, bound["blockers"])
        for old, new in (("another nontoken creature", "a creature"), ("another nontoken creature", "this creature"),
                         ("{4}", "{3}"), ("next end step", "next upkeep"), ("owner's", "your")):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
            result = compile_oracle_card(changed, capability_registry=self.registry, capability_profile="commander_review")
            self.assertNotEqual("exact", result.status)
        scenario.prepare_checkpoint(self, game, source, mana={"C": 4})
        original = paid.logical_object_id
        self._pay(game, source, paid)
        item = game.state.stack[-1]
        raw = item.context[PAID_RETURN_CONTEXT]
        receipt = PaidSacrificeReceipt.from_dict(raw)
        self.assertEqual(original, receipt.paid_identity)
        arrival, = receipt.arrivals
        self.assertEqual(game.state.cards[paid.object_id].logical_object_id, arrival.logical_object_id)
        for invalid in ({"source": paid.object_id}, {"paid_identity": "unrelated@1"},
                        {"arrivals": [*raw["arrivals"], *raw["arrivals"]], "owners": ["A", "A"]}):
            with self.assertRaises(ValueError):
                PaidSacrificeReceipt.from_dict({**raw, **invalid})
        mutations = ({"controller": "B"}, {"owners": ["B"]},
                     {"arrivals": [{**arrival.to_dict(), "logical_object_id": f"{paid.object_id}@77"}]})
        for mutation in mutations:
            forged = replace(item, context={**item.context, PAID_RETURN_CONTEXT: {**raw, **mutation}})
            with self.assertRaises(ValueError):
                bind_delayed_object_instruction(game.engine, program.effects[0], forged)
        omitted = self.replay(game, load=True)
        with patch("quorune.delayed_object_actions._schedule_paid_sacrifice_return", return_value=None) as skipped:
            self.assertIsNone(self.resolve(omitted))
            skipped.assert_called_once()
        self.assertFalse(omitted.state.delayed_triggers)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, sum(t.active for t in game.state.delayed_triggers))
        self._next_end(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[paid.object_id].zone)
        self.replay(game)


class DelayedObjectNativeTests(InheritedNativeFixture,unittest.TestCase):
    setUpClass = native_fixture.native_database_setup(
        filename='delayed-object.sqlite3',
        sources=('bound-effect-program-cards.json', 'delayed-object-action-cards.json'),
        deck_name='Delayed object actions',
        land='Generic Bound Plains',
        land_count=14,
    )

    def test_actual_combat_delays_destruction_and_sacrifice_and_skips_the_blinked_wall_after_load(self):
        s=self.session(603700001)
        fog=self.add(s.engine,'Fog Elemental',ref='actual-delayed-fog')
        first=self.add(s.engine,'Grizzly Bears',ref='first-delayed-attacker')
        second=self.add(s.engine,'Grizzly Bears',ref='second-delayed-attacker')
        asp=self.add(s.engine,'Tangle Asp',ref='actual-delayed-counterpart-source')
        counterpart=self.add(s.engine,'Grizzly Bears',seat='B',ref='actual-delayed-counterpart')
        blinked=self.add(s.engine,'Cinder Wall',seat='B',ref='actual-blinked-wall')
        doomed=self.add(s.engine,'Cinder Wall',seat='B',ref='actual-doomed-wall')
        blink=self.add(s.engine,'Cloudshift',seat='B',zone='hand',ref='actual-delayed-blink')
        self.add(s.engine,'Plains',seat='B',ref='delayed-blink-mana')
        self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='delayed-private-hand')
        for card in (fog,first,second,asp):card.acquired_control_turn_count=-1
        for card in (fog,blinked,doomed,blink,asp):self.assert_closed(s,card)
        self.prepare(s);self.checkpoint(s)
        self.attack(s,[(fog,'D'),(first,'B'),(second,'B'),(asp,'B')]);self.assertIsNone(self.resolve(s))
        self.assertEqual(1,len(s.state.delayed_triggers))
        self.until(s,lambda game:game.state.pending_decision is not None and game.state.pending_decision.kind=='combat.blockers')
        command={'action_id':'block','blocks':{blinked.ref:first.ref,doomed.ref:second.ref,counterpart.ref:asp.ref}}
        assert_rejected_action_preserves_state_hash(self, s, 'pilot:C', command)
        result=s.act('pilot:B',command);self.assertTrue(result.ok,result.summary)
        self.until(s,lambda game:len(game.state.delayed_triggers)==4 and not game.state.stack and game.state.pending_decision.kind=='priority')
        for card in (fog,blinked,doomed,asp,counterpart):self.assertEqual('battlefield',s.state.cards[card.object_id].zone)
        original=s.state.cards[blinked.object_id].logical_object_id
        self.cast(s,'B',blink,[blinked.ref]);self.assertIsNone(self.resolve(s))
        self.assertNotEqual(original,s.state.cards[blinked.object_id].logical_object_id)
        self.until(s,lambda game:game.state.phase=='combat' and game.state.step=='end_combat' and bool(game.state.stack) and not game.state.pending_trigger_batches)
        self.assertEqual(4,len(s.state.stack))
        self.assertEqual(36,s.state.players['D'].life)
        self.assertEqual(40,s.state.players['B'].life)
        self.assertEqual('graveyard',s.state.cards[asp.object_id].zone)
        self.assertEqual(1,s.state.cards[counterpart.object_id].marked_damage)
        for card in (fog,blinked,doomed,counterpart):self.assertEqual('battlefield',s.state.cards[card.object_id].zone)
        s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        self.assertEqual('battlefield',s.state.cards[blinked.object_id].zone)
        for card in (fog,doomed,counterpart):self.assertEqual('graveyard',s.state.cards[card.object_id].zone)
        self.assertEqual(4,len(s.state.delayed_triggers));self.assertFalse(any(t.active for t in s.state.delayed_triggers))
        for seat in 'ABD':self.assertNotIn('delayed-private-hand',json.dumps(s.packet('pilot:'+seat,full=True)))
        self.replay(s,load=True)


class EarthbendNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "earthbend.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        from scripts.compact_ci_dependencies import read_card_fixture

        stock = read_card_fixture(fixtures / "bound-effect-program-cards.json")
        base = next(row for row in stock["cards"] if row["name"] == "Generic Bound Body")
        source = {**base, "oracle_id": "00000000-0000-4000-8000-000000011794",
                  "name": "Terrace Steward", "oracle_text":
                  "Exhaust — {2}: Earthbend 2. Activate only during your turn.", "keywords": ["Exhaust"]}
        staged = path.parent / "terrace-steward.json"
        staged.write_text(json.dumps({**stock, "cards": [source], "rulings": []}), encoding="utf-8")
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "mutate-casting-cards.json",
            fixtures / "qualified-attack-cards.json",
            fixtures / "counter-placement-event-cards.json",
            fixtures / "worldwagon-cards.json",
            fixtures / "optional-object-action-counters.json",
            fixtures / "earthbend-cards.json",
            fixtures / "per-player-query-damage-cards.json",
            staged,
        ], path)
        native_fixture.finish_bound_native_database(cls, path, deck_name="Earthbend")

    def _ba_actions(self, game):
        self.priority(game, "A")
        return game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]

    def test_ba_sing_se_uses_basic_supertype_and_ordinary_tapped_mana_rules(self):
        for basic in (False, True):
            with self.subTest(basic=basic):
                game = self.session(70166404 + basic)
                source = self.add(game.engine, "Ba Sing Se", zone="hand")
                self.add(game.engine, "Forest" if basic else "Temple Garden")
                self.add(game.engine, "Forest", seat="B", ref="ba-opposing-basic")
                scenario.prepare_checkpoint(self, game, source, mana={"C":2,"G":1})
                play, = [r for r in self._ba_actions(game) if r["action"] == "play_land" and source.ref in r["id"]]
                result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id":play["id"]})
                self.assertEqual(not basic, game.state.cards[source.object_id].tapped)
                game = self.replay(game, load=True)
                mana = [r for r in self._ba_actions(game) if r.get("mana_ability") and source.ref in r["id"]]
                self.assertEqual(int(basic), len(mana))
                if mana:
                    result = game.act("pilot:A", {"action_id":mana[0]["id"],"pay":"auto"})
                    self.assertTrue(result.ok, result.summary)
                    self.assertEqual(2, game.state.players["A"].mana_pool["G"])
                self.assertTrue(game.state.cards[source.object_id].tapped)
                self.assertFalse(any("Earthbend" in r["label"] and source.ref in r["id"] for r in self._ba_actions(game)))
                self.replay(game,load=True)

    def test_ba_sing_se_requires_sorcery_timing_and_replays_earthbend_return(self):
        game = self.session(70166409)
        source = self.add(game.engine, "Ba Sing Se")
        land = self.add(game.engine, "Forest", ref="ba-eligible")
        rival = self.add(game.engine, "Forest", seat="B", ref="ba-ineligible")
        doom = self.add(game.engine, "Doom Blade",seat="B",zone="hand")
        self.assert_closed(game, source)
        self.prepare(game,mana={"C":2,"G":1})
        game.state.players["B"].mana_pool.update({"C":1,"B":1})
        self.checkpoint(game)
        option, = [r for r in self._ba_actions(game) if source.ref in r["id"] and "earthbend" in r["label"].casefold()]
        self.assertIn(land.ref,option["target_schema"]["groups"][0]["legal_refs"])
        self.assertNotIn(rival.ref,option["target_schema"]["groups"][0]["legal_refs"])
        command = {"action_id":option["id"],"pay":"auto","targets":[rival.ref]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        result = scenario.accepted_action(self, game.act, "pilot:A",{**command,"targets":[land.ref]})
        self.assertTrue(game.state.cards[source.object_id].tapped)
        game = self.replay(game,load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"+1/+1":2},game.state.cards[land.object_id].counters)
        self.assertIn("haste",game.engine._combat_keywords(game.state.cards[land.object_id]))
        self.cast(game,"B",doom,[land.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard",game.state.cards[land.object_id].zone)
        game = self.replay(game,load=True)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[land.object_id]
        self.assertEqual(("battlefield","A",True,{}),(current.zone,current.controller,current.tapped,current.counters))
        self.replay(game,load=True)

        offturn = self.session(70166410)
        source = self.add(offturn.engine,"Ba Sing Se")
        self.add(offturn.engine,"Forest")
        scenario.prepare_checkpoint(self, offturn, actor="A", active="B", mana={"C":2,"G":1})
        rows = [r for r in self._ba_actions(offturn) if source.ref in r["id"]]
        self.assertTrue(any(row.get("mana_ability") for row in rows))
        self.assertFalse(any("earthbend" in row["label"].casefold() for row in rows))

    def test_earthbend_compiler_preserves_target_amount_and_capability_boundaries(self):
        from unittest.mock import patch

        from quorune.compiler.earthbend_templates import earthbend_effect_template
        from quorune.earthbend_model import EARTHBEND_CAPABILITY
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.earthbend_shapes import earthbend_node_capabilities

        lesson = self.db.lookup("Earthbending Lesson")
        for text in ("Earthbend 4.", "Earthbend X, where X is twice the number of Foods you control."):
            with self.subTest(text=text):
                _, effects, schema, mechanics = earthbend_effect_template(text, source_name=lesson.name)
                self.assertIn(EARTHBEND_CAPABILITY, earthbend_node_capabilities(
                    effects=effects, target_schema=schema, mechanic_ids=mechanics,
                ))
                self.assertFalse(earthbend_node_capabilities(
                    effects=effects, target_schema={**schema, "controller_relation": "any"}, mechanic_ids=mechanics,
                ))
        for text in ("Earthbend -1.", "Earthbend X.", "Earthbend 2 an opponent controls."):
            with self.subTest(text=text):
                self.assertIsNone(earthbend_effect_template(text, source_name=lesson.name))
        self.assertEqual("exact", compile_oracle_card(lesson, capability_registry=self.registry).status)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        capability = next(row for row in raw["capabilities"] if row["id"] == EARTHBEND_CAPABILITY)
        capability.update(status="blocked", blockers=["withdrawn for the dependency test"])
        self.assertNotEqual("exact", compile_oracle_card(lesson, capability_registry=CapabilityRegistry(raw)).status)
        with patch("quorune.compiler.resolution_effect_templates.earthbend_effect_template", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(lesson, capability_registry=self.registry).status)

    def test_actual_earthbend_resumes_counter_replacements_and_returns_all_merged_cards(self):
        from quorune.characteristic_evaluation import type_parts

        s = self.session(70166001)
        lesson = self.add(s.engine, "Earthbending Lesson", zone="hand")
        heron = self.add(s.engine, "Dreamtail Heron", zone="hand")
        land = self.add(s.engine, "Forest", ref="earthbend-land")
        foreign = self.add(s.engine, "Forest", seat="B", ref="earthbend-foreign-land")
        scales = self.add(s.engine, "Hardened Scales")
        season = self.add(s.engine, "Branching Evolution")
        destroy = self.add(s.engine, "Doom Blade", seat="B", zone="hand")
        control = self.add(s.engine, "Act of Treason", seat="C", zone="hand")
        self.add(s.engine, "Vedalken Orrery", seat="C")
        private = self.add(s.engine, "Boomerang", seat="D", zone="hand", ref="earthbend-private")
        for source in (lesson, heron, scales, season, destroy, control):
            self.assert_closed(s, source)
        self.prepare(s, mana={"C": 6, "G": 1, "U": 1})
        s.state.players["B"].mana_pool.update({"C": 1, "B": 1})
        s.state.players["C"].mana_pool.update({"C": 2, "R": 1})
        self.checkpoint(s)
        offered = self.action(s, "A", lesson)
        before = authoritative_state_hash(s.state)
        invalid = {"action_id": offered["id"], "targets": [foreign.ref], "pay": "auto"}
        self.assertFalse(s.act("pilot:A", invalid).ok)
        self.assertEqual(before, authoritative_state_hash(s.state))
        self.cast_for(s, "A", lesson, [land.ref], reserve={"U": 1})
        decision = self.resolve(s)
        self.assertEqual("replacement.order", decision.kind)
        self.assertEqual(["pilot:A"], s.pending_principals())
        current = s.state.cards[land.object_id]
        types, subtypes, supertypes = type_parts(s.engine._effective_card_data(current)["type_line"])
        self.assertEqual(({"land", "creature"}, {"forest"}, {"basic"}), (types, subtypes, supertypes))
        self.assertEqual({}, current.counters)
        self.assertFalse(current.tapped)
        self.assertFalse(any(trigger.active for trigger in s.state.delayed_triggers))
        options = s.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        first = next(option["id"] for option in options if option["source"] == scales.ref)
        choice = {"action_id": "choose", "replacement": first}
        assert_rejected_action_preserves_state_hash(self, s, "pilot:B", choice)
        s = self.replay(s, load=True)
        result = scenario.accepted_action(self, s.act, "pilot:A", choice)
        self.assertIsNone(self.resolve(s))
        current = s.state.cards[land.object_id]
        self.assertEqual({"+1/+1": 10}, current.counters)
        self.assertIn("haste", s.engine._combat_keywords(current))
        self.assertEqual(10, s.engine._numeric_stat(land.object_id, "power"))
        self.assertEqual(1, sum(trigger.active for trigger in s.state.delayed_triggers))

        self.priority(s, "A")
        actions = s.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        mana = next(row for row in actions if row.get("mana_ability") and land.ref in row["id"])
        result = scenario.accepted_action(self, s.act, "pilot:A", {"action_id": mana["id"], "pay": "auto"})
        self.assertEqual(1, s.state.players["A"].mana_pool["G"])
        action = self.action(s, "A", heron)
        option, = [value for value in action["cost_options"] if value["id"].startswith("mutate")]
        result = s.act("pilot:A", {"action_id": action["id"], "cost_option": option["id"],
                                  "targets": [land.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("semantic.choice", self.resolve(s).kind)
        result = scenario.accepted_action(self, s.act, "pilot:A", {"action_id": "choose", "choice": "bottom"})
        self.assertIsNone(self.resolve(s))
        self.assertIsNotNone(s.state.cards[land.object_id].permanent_composition)
        self.cast(s, "C", control, [land.ref])
        self.assertIsNone(self.resolve(s))
        self.assertEqual("C", s.state.cards[land.object_id].controller)
        self.cast(s, "B", destroy, [land.ref])
        decision = self.resolve(s)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        self.assertEqual("composition_departure_order", s.packet("pilot:A", full=True)["decision"]["ctx"]["operation"])
        result = s.act("pilot:A", {"action_id": "choose", "cards": [land.ref, heron.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(("A", "Earthbend — return the land"), (s.state.stack[-1].controller, s.state.stack[-1].label))
        for oid in (land.object_id, heron.object_id):
            self.assertEqual("graveyard", s.state.cards[oid].zone)
        s = self.replay(s, load=True)
        self.assertIsNone(self.resolve(s))
        for oid in (land.object_id, heron.object_id):
            card = s.state.cards[oid]
            self.assertEqual(("battlefield", "A", "A", True, {}),
                             (card.zone, card.owner, card.controller, card.tapped, card.counters))
            self.assertIsNone(card.permanent_composition)
        self.assertNotIn(private.ref, json.dumps(s.packet("pilot:A", full=True)))
        self.replay(s, load=True)

    def test_actual_prevented_earthbend_counters_create_a_stale_delayed_return(self):
        s = self.session(70166002)
        lesson = self.add(s.engine, "Earthbending Lesson", zone="hand")
        land = self.add(s.engine, "Forest")
        solemnity = self.add(s.engine, "Solemnity", seat="B")
        reclaim = self.add(s.engine, "Reclaim", zone="hand")
        for source in (lesson, solemnity, reclaim):
            self.assert_closed(s, source)
        scenario.prepare_checkpoint(self, s, mana={"C": 3, "G": 2})
        self.cast_for(s, "A", lesson, [land.ref], reserve={"G": 1})
        self.resolve_top(s)
        self.assertEqual("graveyard", s.state.cards[land.object_id].zone)
        self.assertEqual("Earthbend — return the land", s.state.stack[-1].label)
        self.cast(s, "A", reclaim, [land.ref])
        self.assertIsNone(self.resolve(s))
        self.assertEqual("library", s.state.cards[land.object_id].zone)
        self.assertEqual(land.object_id, s.state.players["A"].zones["library"][-1])
        self.assertFalse(any(trigger.active for trigger in s.state.delayed_triggers))
        self.replay(s, load=True)

    def test_actual_earthbend_public_count_and_exile_return_follow_current_land(self):
        s = self.session(70166003)
        rock = self.add(s.engine, "Rockalanche", zone="hand")
        lesson = self.add(s.engine, "Earthbending Lesson", zone="hand")
        land = self.add(s.engine, "Island", ref="earthbend-count-land")
        self.add(s.engine, "Forest", ref="earthbend-first-forest")
        self.add(s.engine, "Forest", ref="earthbend-second-forest").tapped = True
        self.add(s.engine, "Forest", seat="B", ref="earthbend-other-forest")
        exile = self.add(s.engine, "Scour from Existence", seat="B", zone="hand")
        bounce = self.add(s.engine, "Boomerang", seat="B", zone="hand")
        for source in (rock, lesson, exile, bounce):
            self.assert_closed(s, source)
        self.prepare(s, mana={"C": 8, "G": 3})
        s.state.players["B"].mana_pool.update({"C": 7, "U": 2})
        self.checkpoint(s)
        self.cast_for(s, "A", rock, [land.ref], reserve={"G": 1})
        self.assertIsNone(self.resolve(s))
        self.assertEqual({"+1/+1": 2}, s.state.cards[land.object_id].counters)
        self.cast_for(s, "B", exile, [land.ref], reserve={"U": 2})
        self.resolve_top(s)
        self.assertEqual("exile", s.state.cards[land.object_id].zone)
        self.assertEqual("Earthbend — return the land", s.state.stack[-1].label)
        self.assertIsNone(self.resolve(s))
        current = s.state.cards[land.object_id]
        self.assertEqual(("battlefield", True, {}), (current.zone, current.tapped, current.counters))
        self.cast(s, "A", lesson, [land.ref])
        self.cast(s, "B", bounce, [land.ref])
        self.assertIsNone(self.resolve(s))
        self.assertEqual("hand", s.state.cards[land.object_id].zone)
        self.assertEqual(1, len(s.state.delayed_triggers))
        self.replay(s, load=True)

    def test_earthbent_modal_land_returns_tapped_on_its_creature_front(self):
        session = self.session(70166901)
        land = self.add(session.engine, "Fixture Druid // Fixture Garden")
        land.active_face = "Fixture Garden"
        lesson = self.add(session.engine, "Earthbending Lesson", zone="hand")
        removal = self.add(session.engine, "Doom Blade", seat="B", zone="hand")
        self.prepare(session, mana={"C": 3, "G": 1})
        session.state.players["B"].mana_pool.update({"C": 1, "B": 1})
        self.checkpoint(session)
        self.cast_for(session, "A", lesson, [land.ref])
        self.assertIsNone(self.resolve(session))
        animated = session.engine._effective_card_data(session.state.cards[land.object_id])["type_line"]
        self.assertIn("Land", animated)
        self.assertIn("Creature", animated)
        self.cast_for(session, "B", removal, [land.ref])
        self.resolve_top(session)
        self.assertEqual("graveyard", session.state.cards[land.object_id].zone)
        self.assertIsNone(self.resolve(session))
        returned = session.state.cards[land.object_id]
        data = session.engine._effective_card_data(returned)
        self.assertEqual(("battlefield", True, "Fixture Druid", "Creature — Druid"),
                         (returned.zone, returned.tapped, data["name"], data["type_line"]))
        self.assertEqual(3, session.engine._numeric_stat(returned.object_id, "toughness"))
        self.replay(session, load=True)

    def test_actual_repeated_earthbend_resolves_each_legal_target_and_returns_once(self):
        for stale_first in (False, True):
            with self.subTest(stale_first=stale_first):
                s = self.session(70166010 + int(stale_first))
                technique = self.add(s.engine, "Cracked Earth Technique", zone="hand")
                land = self.add(s.engine, "Forest", ref="repeated-earthbend-land")
                first = self.add(s.engine, "Island", ref="stale-earthbend-land") if stale_first else land
                response = self.add(s.engine, "Boomerang" if stale_first else "Doom Blade", seat="B", zone="hand")
                for source in (technique, response):
                    self.assert_closed(s, source)
                self.prepare(s, mana={"C": 4, "G": 1})
                s.state.players["B"].mana_pool.update({"U": 2} if stale_first else {"C": 1, "B": 1})
                self.checkpoint(s)
                action = self.action(s, "A", technique)
                command = {
                    "action_id": action["id"], "pay": "auto",
                    "targets": [{"group": "target_0", "ref": first.ref}, {"group": "target_1", "ref": land.ref}],
                }
                cast = scenario.accepted_action(self, s.act, "pilot:A", command)
                self.assertEqual(
                    {"target_0": [first.ref], "target_1": [land.ref]},
                    s.state.stack[-1].context["target_groups"],
                )
                if stale_first:
                    self.cast(s, "B", response, [first.ref])
                self.assertIsNone(self.resolve(s))
                self.assertEqual(43, s.state.players["A"].life)
                current = s.state.cards[land.object_id]
                self.assertEqual({"+1/+1": 3 if stale_first else 6}, current.counters)
                active = [trigger for trigger in s.state.delayed_triggers if trigger.active]
                self.assertEqual(1 if stale_first else 2, len(active))
                self.assertTrue(all(
                    trigger.condition["land_identity"] == current.logical_object_id for trigger in active
                ))
                if stale_first:
                    self.assertEqual("hand", s.state.cards[first.object_id].zone)
                else:
                    self.cast(s, "B", response, [land.ref])
                    self.resolve_top(s)
                    self.assertEqual("trigger.order", s.state.pending_decision.kind)
                    offered = s.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
                    self.assertEqual(2, len(offered))
                    ordered = s.act("pilot:A", {"action_id": "order", "triggers": [row["id"] for row in offered]})
                    self.assertTrue(ordered.ok, ordered.summary)
                    departed = s.state.cards[land.object_id].zone_change_counter
                    self.assertEqual("graveyard", s.state.cards[land.object_id].zone)
                    self.assertIsNone(self.resolve(s))
                    current = s.state.cards[land.object_id]
                    self.assertEqual(("battlefield", True, departed + 1),
                                     (current.zone, current.tapped, current.zone_change_counter))
                self.replay(s, load=True)

    def test_actual_earthbend_linked_untap_keeps_the_announced_land(self):
        s = self.session(70166020)
        source = self.add(s.engine, "Avatar Kyoshi, Earthbender")
        land = self.add(s.engine, "Forest", ref="earthbend-linked-untap")
        land.tapped = True
        scenario.prepare_checkpoint(self, s, source)
        self.target(s, "A", [land.ref])
        self.assertIsNone(self.resolve(s))
        current = s.state.cards[land.object_id]
        self.assertEqual({"+1/+1": 8}, current.counters)
        self.assertFalse(current.tapped)
        self.assertEqual(1, sum(trigger.active for trigger in s.state.delayed_triggers))
        self.replay(s, load=True)


    def test_intrinsic_exhaust_and_closed_own_turn_both_guard_earthbend(self):
        for active in ("A", "B"):
            with self.subTest(active=active):
                game = self.session(11794 + (active == "B"))
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, "Terrace Steward")
                land = self.add(game.engine, "Forest", ref="steward-own-land")
                foreign = self.add(game.engine, "Forest", seat="B", ref="steward-foreign-land")
                doom = self.add(game.engine, "Doom Blade", seat="B", zone="hand")
                self.assert_closed(game, source)
                self.prepare(game, actor="A", active=active, mana={"C": 4})
                game.state.players["B"].mana_pool.update({"C": 1, "B": 1})
                self.checkpoint(game)
                offers = [row for row in self._ba_actions(game) if row["id"].startswith(f"activate:{source.ref}:")]
                if active == "B":
                    self.assertEqual([], offers)
                    self.replay(game, load=True)
                    continue
                offer, = offers
                self.assertIn(land.ref, offer["target_schema"]["groups"][0]["legal_refs"])
                self.assertNotIn(foreign.ref, offer["target_schema"]["groups"][0]["legal_refs"])
                base = {"action_id": offer["id"], "pay": "auto"}
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**base, "targets": [foreign.ref]})
                result = scenario.accepted_action(self, game.act, "pilot:A", {**base, "targets": [land.ref]})
                self.resolve(game)
                self.assertEqual(2, game.state.cards[land.object_id].counters["+1/+1"])
                self.assertEqual(2, game.state.players["A"].mana_pool["C"])
                self.assertFalse(any(row["id"] == offer["id"] for row in self._ba_actions(game)))
                self.cast(game, "B", doom, [land.ref])
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[land.object_id].zone)
                self.resolve(game)
                returned = game.state.cards[land.object_id]
                self.assertEqual(("battlefield", True, {}), (returned.zone, returned.tapped, returned.counters))
                self.replay(game, load=True)

    def test_intrinsic_exhaust_does_not_strip_an_unrepresented_timing_clause(self):
        from quorune.abilities import parse_activated_abilities
        from quorune.activation_usage import ActivationLimit
        from quorune.compiler.activated_mana_nodes import _activated_effect_material

        row = self.db.lookup("Terrace Steward", fuzzy=False)
        ability, = parse_activated_abilities(card_name=row.name, oracle_text=row.oracle_text, keywords=row.keywords)
        self.assertIs(ActivationLimit.EXHAUST_ONCE, ability.activation_limit)
        self.assertEqual("Earthbend 2.", _activated_effect_material(ability))
        for change in (replace(ability, activation_conditions=()), replace(ability, activation_limit=ActivationLimit.ONCE_PER_TURN),
                       replace(ability, effect_text=ability.effect_text.replace("during your turn", "after a made-up step"))):
            self.assertEqual(change.effect_text, _activated_effect_material(change))


class LinkedLandfallPlayTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='linked-landfall.sqlite3',
        sources=(
            'bound-effect-program-cards.json',
            'land-play-trigger-cards.json',
            'earthbend-cards.json',
            'ability-source-counter-cards.json',
            'announced-destruction-controller-tokens-cards.json',
            'delayed-object-action-cards.json',
        ),
        deck_name='Public landfall exile',
    )

    def _rows(self, game):
        self.priority(game, "A")
        return game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]

    def _play(self, game, card):
        action, = [row for row in self._rows(game) if row["action"] == "play_land" and card.ref in row["id"]]
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id":action["id"]})
        self.assertIsNone(self.resolve(game))

    def _source(self, seed):
        game = self.session(seed)
        source = self.add(game.engine,"Valakut Exploration")
        self.assert_closed(game,source)
        return game,source

    def _endstep(self, game, source):
        self.until(game, lambda s:s.state.step=="end_step" and any(
            row.source_object_id==source.object_id for row in s.state.stack))

    def test_dragonhawk_entry_play_and_exact_exile_damage(self):
        game = self.session(603701401)
        source = self.add(game.engine, "Dragonhawk, Fate's Tempest", zone="hand")
        companion = self.add(game.engine, "Grizzly Bears", ref="dragonhawk-companion")
        companion.counters["+1/+1"] = 2
        self.add(game.engine, "Grizzly Bears", seat="B").counters["+1/+1"] = 3
        self.add(game.engine, "Grizzly Bears", ref="dragonhawk-below-threshold")
        remains = self.add(game.engine, "Shock", zone="library", ref="dragonhawk-remains")
        land = self.add(game.engine, "Generic Bound Plains", zone="library", ref="dragonhawk-land")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 3, "R": 2})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        linked = [card.object_id for card in game.state.cards.values() if card.zone == "exile"]
        self.assertCountEqual(linked, [land.object_id, remains.object_id])
        self._play(game, land)
        self._endstep(game, source)
        self.assertEqual("A", game.state.active_player)
        parked = game.state.cards[remains.object_id]
        self.assertFalse(any(row["id"].startswith(f"cast:{parked.ref}:") for row in self._rows(game)))
        before = {seat: game.state.players[seat].life for seat in ("A", "B", "C", "D")}
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[remains.object_id].zone)
        self.assertEqual(before["A"],game.state.players["A"].life)
        for seat in ("B", "C", "D"):
            self.assertEqual(before[seat] - 2, game.state.players[seat].life)
        self.replay(game, load=True)

    def test_dragonhawk_reentry_keeps_each_original_damage_source_and_batch(self):
        from quorune.rules.stack_damage_sources import SOURCE_DAMAGE_CONTEXT

        game = self.session(603701403)
        source = self.add(game.engine, "Dragonhawk, Fate's Tempest", zone="hand")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        self.add(game.engine, "Generic Bound Plains", ref="dragonhawk-blink-payment")
        later = self.add(game.engine, "Generic Bound Plains", zone="library", ref="dragonhawk-later")
        earlier = self.add(game.engine, "Shock", zone="library", ref="dragonhawk-earlier")
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "R": 2, "W": 1})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        original_source = game.state.cards[source.object_id]
        original_identity = original_source.logical_object_id
        self.cast(game, "A", blink, [original_source.ref])
        self.assertIsNone(self.resolve(game))
        self._play(game, later)
        reentered = game.state.cards[source.object_id]
        self.assertNotEqual(original_identity, reentered.logical_object_id)
        first, second = [trigger for trigger in game.state.delayed_triggers if trigger.active]
        self.assertEqual([earlier.object_id], first.referred_object_ids)
        self.assertEqual([later.object_id], second.referred_object_ids)
        self.assertEqual(original_identity, first.stack_template["context"][SOURCE_DAMAGE_CONTEXT]["logical_object_id"])
        self.assertEqual(reentered.logical_object_id, second.stack_template["context"][SOURCE_DAMAGE_CONTEXT]["logical_object_id"])
        self.until(game, lambda state: state.state.step == "end_step"
                   and state.state.pending_decision.kind == "trigger.order")
        game = self.replay(game, load=True)
        offered = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
        ordered = game.act("pilot:A", {"action_id": "order", "triggers": [row["id"] for row in offered]})
        self.assertTrue(ordered.ok, ordered.summary)
        before = game.state.players["B"].life
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before - 2, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_dragonhawk_waits_through_an_opponents_end_step(self):
        from quorune.impulse_access import current_temporary_play_permission

        game = self.session(603701404)
        source = self.add(game.engine, "Dragonhawk, Fate's Tempest", seat="B")
        blink = self.add(game.engine, "Cloudshift", seat="B", zone="hand")
        parked = self.add(game.engine, "Shock", seat="B", zone="library", ref="dragonhawk-next-own-end-step")
        scenario.prepare_checkpoint(self, game, actor="B", mana={"W": 1})
        self.cast(game, "B", blink, [source.ref])
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        self.until(game, lambda state: state.state.active_player == "A" and state.state.step == "end_step")
        self.assertFalse(game.state.stack)
        self.assertIsNotNone(current_temporary_play_permission(game.state, "B", game.state.cards[parked.object_id]))
        self._endstep(game, source)
        self.assertEqual("B", game.state.active_player)
        self.assertIsNone(current_temporary_play_permission(game.state, "B", game.state.cards[parked.object_id]))
        before = game.state.players["A"].life
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before - 2, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_dragonhawk_attack_zero_still_schedules_next_own_end_step(self):
        game = self.session(603701402)
        source = self.add(game.engine, "Dragonhawk, Fate's Tempest")
        source.counters["-1/-1"] = 2
        source.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(source, "B")])
        self.assertIsNone(self.resolve(game))
        delayed, = [trigger for trigger in game.state.delayed_triggers if trigger.active]
        self.assertEqual([], delayed.referred_object_ids)
        self._endstep(game, source)
        self.assertEqual("A", game.state.active_player)
        before = {seat: game.state.players[seat].life for seat in ("B", "C", "D")}
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before, {seat: game.state.players[seat].life for seat in before})
        self.replay(game, load=True)

    def test_glimpse_exile_play_before_and_after_delayed_trigger_and_spawn_mana(self):
        game = self.session(603700901)
        source = self.add(game.engine, "Glimpse the Impossible", zone="hand")
        remains = self.add(game.engine, "Grizzly Bears", zone="library", ref="glimpse-remains")
        instant = self.add(game.engine, "Shock", zone="library", ref="glimpse-respond")
        land = self.add(game.engine, "Generic Bound Plains", zone="library", ref="glimpse-land")
        self.add(game.engine, "Mountain")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 2, "R": 1})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self._play(game, land)
        self.assertEqual("battlefield", game.state.cards[land.object_id].zone)
        self._endstep(game, source)
        self.cast(game, "A", instant, ["B"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[remains.object_id].zone)
        spawn, = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        data = game.engine._effective_card_data(spawn)
        self.assertEqual({"eldrazi", "spawn"}, game.engine._type_parts(data["type_line"])[1])
        self.assertEqual((0, 1), tuple(game.engine._numeric_stat(spawn.object_id, stat) for stat in ("power", "toughness")))
        self.assertEqual([], list(data["colors"]))
        rows = self._rows(game)
        action = next(row for row in rows if row["id"].startswith(f"activate:{spawn.ref}:"))
        before = game.state.players["A"].mana_pool["C"]
        done = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertEqual(before + 1, game.state.players["A"].mana_pool["C"])
        self.assertFalse(any(card.object_id == spawn.object_id and card.zone == "battlefield"
                             for card in game.state.cards.values()))
        self.replay(game, load=True)

    def test_glimpse_rechecks_if_any_cards_remain_at_next_end_step(self):
        game = self.session(603700902)
        source = self.add(game.engine, "Glimpse the Impossible", zone="hand")
        creature = self.add(game.engine, "Grizzly Bears", zone="library", ref="glimpse-cast-bear")
        instant = self.add(game.engine, "Shock", zone="library", ref="glimpse-cast-shock")
        land = self.add(game.engine, "Generic Bound Plains", zone="library", ref="glimpse-play-land")
        scenario.prepare_checkpoint(self, game, mana={"C": 4, "R": 2, "G": 1})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.cast(game, "A", creature)
        self.assertIsNone(self.resolve(game))
        self.cast(game, "A", instant, ["B"])
        self.assertIsNone(self.resolve(game))
        self._play(game, land)
        self.until(game, lambda s: s.state.step == "end_step")
        self.assertFalse(game.state.stack)
        self.assertFalse(any(row.active for row in game.state.delayed_triggers))
        self.assertFalse(any(card.is_token for card in game.state.cards.values()))
        self.replay(game, load=True)

    def test_glimpse_orders_actual_graveyard_arrivals_and_counts_after_replacement(self):
        from unittest.mock import patch
        from quorune.replacement.model import ReplacementClass, ReplacementEffect
        from quorune.replacement.operations import SetField
        from quorune.semantic_runtime import zone_replacements

        game = self.session(603700903)
        source = self.add(game.engine, "Glimpse the Impossible", zone="hand")
        first, second, redirected = [self.add(game.engine, "Generic Bound Plains", zone="library", ref=f"glimpse-{i}")
                                     for i in range(3)]
        scenario.prepare_checkpoint(self, game, mana={"C": 2, "R": 1})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self._endstep(game, source)
        collector = zone_replacements.collect_zone_change_replacement_effects
        effect = ReplacementEffect(
            effect_id="fixture:spawn-redirect", source_id="fixture:spawn-redirect",
            event_kind="zone.change", replacement_class=ReplacementClass.OTHER,
            conditions={"origin": {"eq": "exile"}, "destination": {"eq": "graveyard"},
                        "logical_object_id": {"eq": game.state.cards[redirected.object_id].logical_object_id}},
            operations=(SetField("destination", "hand"),),
        )

        def with_redirect(host, **kwargs):
            return (*collector(host, **kwargs), effect)

        with patch.object(zone_replacements, "collect_zone_change_replacement_effects", with_redirect):
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            self.assertEqual("exile", game.state.cards[redirected.object_id].zone)
            game = self.replay(game, load=True)
            ordered = game.act("pilot:A", {"action_id": "choose", "cards": [second.ref, first.ref]})
            self.assertTrue(ordered.ok, ordered.summary)
            self.assertIsNone(self.resolve(game))
            self.assertEqual([second.object_id, first.object_id], game.state.players["A"].zones["graveyard"][-2:])
            self.assertEqual("hand", game.state.cards[redirected.object_id].zone)
            self.assertEqual(2, sum(card.is_token and card.zone == "battlefield" for card in game.state.cards.values()))
            self.replay(game, load=True)

    def test_glimpse_printed_durations_and_spawn_profile_fail_closed(self):
        from dataclasses import replace
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.impulse_spawn_settlement import CAPABILITY

        card = self.db.lookup("Glimpse the Impossible")
        ir = compile_oracle_card(card, capability_registry=self.registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertIn(CAPABILITY, ir.faces[0].nodes[0].capability_dependencies)
        for old, new in (("this turn", "until your next turn"), ("Eldrazi Spawn", "Eldrazi Scion"),
                         ("if any of those cards remain exiled", "if you control a creature")):
            mutant = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(mutant, capability_registry=self.registry).status)

    def test_valakut_requires_the_two_exact_linked_instructions(self):
        from dataclasses import replace
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.linked_landfall_play import EXPLORE_EXILE_CAPABILITY, EXPLORE_SETTLE_CAPABILITY

        card=self.db.lookup("Valakut Exploration",fuzzy=False)
        ir=compile_oracle_card(card,capability_registry=self.registry)
        self.assertEqual("exact",ir.status,ir.material_residuals)
        self.assertIn(EXPLORE_EXILE_CAPABILITY,ir.faces[0].nodes[0].capability_dependencies)
        self.assertIn(EXPLORE_SETTLE_CAPABILITY,ir.faces[0].nodes[1].capability_dependencies)
        for old,new in (("for as long as it remains exiled","twice this turn"),
                        ("their owner's graveyard","their owner's library")):
            changed=replace(card,oracle_text=card.oracle_text.replace(old,new))
            self.assertNotEqual("exact",compile_oracle_card(changed,capability_registry=self.registry).status)

    def test_valakut_played_card_does_not_count_in_original_end_step_settlement(self):
        game,source=self._source(70166501)
        self.add(game.engine,"Exploration")
        first=self.add(game.engine,"Generic Bound Plains",zone="hand",ref="valakut-land-one")
        second=self.add(game.engine,"Generic Bound Plains",zone="hand",ref="valakut-land-two")
        held=self.add(game.engine,"Generic Bound Plains",zone="library",ref="valakut-held")
        instant=self.add(game.engine,"Shock",zone="library",ref="valakut-cast-before-settlement")
        self.add(game.engine,"Mountain")
        self.prepare(game);self.checkpoint(game)
        self._play(game,first)
        self.assertEqual("exile",game.state.cards[instant.object_id].zone)
        self.assertIn(instant.ref,json.dumps(game.packet("pilot:B",full=True)))
        from quorune.impulse_access import current_temporary_play_permission
        self.assertIsNone(current_temporary_play_permission(game.state,"B",game.state.cards[instant.object_id]))
        self._play(game,second)
        self.assertEqual("exile",game.state.cards[held.object_id].zone)
        self.assertFalse(any(row["action"]=="play_land" and held.ref in row["id"] for row in self._rows(game)))
        game=self.replay(game,load=True)
        self._endstep(game,source)
        self.cast(game,"A",instant,["D"])
        game=self.replay(game,load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40,39,39,37],[game.state.players[seat].life for seat in "ABCD"])
        self.assertEqual("graveyard",game.state.cards[held.object_id].zone)
        self.replay(game,load=True)

    def test_valakut_reentered_source_does_not_recover_old_exile_link(self):
        game,source=self._source(70166502)
        land=self.add(game.engine,"Generic Bound Plains",zone="hand")
        held=self.add(game.engine,"Shock",zone="library",ref="valakut-old-link")
        bounce=self.add(game.engine,"Boomerang",seat="B",zone="hand")
        self.add(game.engine,"Mountain")
        self.prepare(game,mana={"C":2,"R":1})
        game.state.players["B"].mana_pool["U"]=2
        self.checkpoint(game)
        identity=source.logical_object_id
        self._play(game,land)
        self.cast(game,"B",bounce,[source.ref])
        self.assertIsNone(self.resolve(game))
        self.cast(game,"A",source)
        self.assertIsNone(self.resolve(game))
        self.assertNotEqual(identity,game.state.cards[source.object_id].logical_object_id)
        self.until(game,lambda s:s.state.step=="end_step")
        self.assertEqual([],game.state.stack)
        self.assertEqual("exile",game.state.cards[held.object_id].zone)
        game=self.replay(game,load=True)
        self.cast(game,"A",held,["D"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40,40,40,38],[game.state.players[seat].life for seat in "ABCD"])
        self.replay(game,load=True)

    def test_valakut_exile_redirect_does_not_count_as_a_graveyard_arrival(self):
        game,source=self._source(70166504)
        self.add(game.engine,"Rest in Peace",seat="D")
        self.add(game.engine,"Mountain")
        land=self.add(game.engine,"Generic Bound Plains",zone="hand")
        held=self.add(game.engine,"Shock",zone="library",ref="valakut-diverted-settlement")
        self.prepare(game);self.checkpoint(game)
        self._play(game,land)
        prior=game.state.cards[held.object_id].logical_object_id
        self._endstep(game,source)
        game=self.replay(game,load=True)
        self.assertIsNone(self.resolve(game))
        result=game.state.cards[held.object_id]
        self.assertEqual("exile",result.zone)
        self.assertNotEqual(prior,result.logical_object_id)
        self.assertFalse(any(row["id"]=="cast:"+held.ref for row in self._rows(game)))
        self.assertEqual([40,40,40],[game.state.players[seat].life for seat in "BCD"])
        self.replay(game,load=True)

    def test_valakut_exiled_land_uses_an_available_land_play(self):
        game,source=self._source(70166505)
        self.add(game.engine,"Exploration")
        land=self.add(game.engine,"Generic Bound Plains",zone="hand",ref="valakut-played-from-hand")
        held=self.add(game.engine,"Generic Bound Plains",zone="library",ref="valakut-played-from-exile")
        self.prepare(game);self.checkpoint(game)
        self._play(game,land)
        self.assertEqual("exile",game.state.cards[held.object_id].zone)
        game=self.replay(game,load=True)
        self._play(game,held)
        self.assertEqual(("battlefield","A"),(game.state.cards[held.object_id].zone,game.state.cards[held.object_id].controller))
        self.replay(game,load=True)

    def test_valakut_orders_actual_graveyard_arrivals_before_damage(self):
        game,source=self._source(70166503)
        self.add(game.engine,"Exploration")
        lands=[self.add(game.engine,"Generic Bound Plains",zone="hand",ref=f"valakut-play-{i}") for i in range(2)]
        cards=[self.add(game.engine,"Generic Bound Plains",zone="library",ref=f"valakut-order-{i}") for i in range(2)]
        self.prepare(game);self.checkpoint(game)
        for land in lands:self._play(game,land)
        self._endstep(game,source)
        self.assertEqual("semantic.choice",self.resolve(game).kind)
        self.assertTrue(all(game.state.cards[card.object_id].zone=="exile" for card in cards))
        game=self.replay(game,load=True)
        result=game.act("pilot:A",{"action_id":"choose","cards":[card.ref for card in cards]})
        self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([card.object_id for card in cards],game.state.players["A"].zones["graveyard"][-2:])
        self.assertEqual([38,38,38],[game.state.players[seat].life for seat in "BCD"])
        self.replay(game,load=True)
