"""Multiplayer keyword boundaries for November 2026 CR 702.154–165 and 702.178–179."""

import scenario_protocol_fixture as scenario
import json
import unittest
from unittest.mock import patch

from quorune.card_programs.runtime import _FixedPublicStateSnapshotResolver
from quorune.characteristic_evaluation import type_parts
from quorune.continuous_conditions import (
    FixedPublicStateConditionKind,
    FixedPublicStateConditionSpec,
)
from quorune.errors import GameRuleError
from quorune.life_state import LifeTransition
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.rules import enlist
from quorune.rules.player_speed_model import SpeedIncrease, player_speed
from quorune.rules.player_speed_state import commit_speed_increase, queue_speed_loss_trigger
from quorune.rules.source_speed_designations import current_source_designations
from quorune.saga_progression import dispatch_saga_chapters
from quorune.scalar_effect_amount_model import SCALAR_REFERENCE_CONTEXT, ScalarAmountOrigin
from quorune.static_component_scope import StaticComponentApplicabilitySpec

import test_backup_rules as backup
import test_damage_result_events as damage
import test_enlist_rules as attack
import test_granted_saga_read_ahead as saga
import test_player_speed as racing
import test_impl242_16 as linked
import test_ravenous_rules as ravenous
import test_slicer_native as vehicle
import test_squad_paid_entry_copy as squad


class KeywordBoundaryTests(unittest.TestCase):
    def fixture(self, suite):
        # Reuse the real fixtures without inheriting or rediscovering their tests.
        self.addCleanup(suite.doClassCleanups)
        suite.setUpClass()
        self.addCleanup(suite.tearDownClass)
        return suite()

    def denied(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        denied = scenario.rejected_action_without_message(self, game.act, "pilot:" + seat, command)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def accept(self, game, command):
        result = scenario.accepted_action(self, game.act, "pilot:A", command)

    def test_enlist_offer_and_commit_require_the_same_trusted_link(self):
        # 702.154a-c. The paid cost taps another nonattacker. A stale offer
        # must not tap anything if the program is no longer available.
        w = self.fixture(attack.EnlistRuntimeTests)
        game = w.session(154021)
        engine = game.engine
        source = w.add(engine, "Benalish Faithbonder")
        ready = w.add(engine, "Generic Bound Body", ref="ready")
        tapped = w.add(engine, "Generic Bound Body", ref="tapped")
        rival = w.add(engine, "Generic Bound Body", seat="C", ref="rival")
        for card in (source, ready, tapped, rival):
            card.acquired_control_turn_count = -1
        tapped.tapped = True
        w.attacks(game)
        w.checkpoint(game)
        candidates = [{"id": source.ref}]
        row, = enlist.enlist_offer_rows(engine, "A", candidates)
        self.assertEqual(1, row["maximum"])
        self.assertEqual([ready.ref], [option["value"] for option in row["options"]])
        command = {"action_id": "attack", "attackers": {source.ref: "D"}}
        for illegal in (source, tapped, rival):
            self.denied(game, "A", dict(command, enlist={source.ref: illegal.ref}))
        paid = dict(command, enlist={source.ref: ready.ref})
        with patch.object(enlist, "_linked_trigger_keys", return_value=()):
            self.assertEqual([], enlist.enlist_offer_rows(engine, "A", candidates))
            self.denied(game, "A", paid)
        self.accept(game, paid)
        self.assertTrue(game.state.cards[ready.object_id].tapped)
        trigger, = game.state.stack
        self.assertEqual(source.object_id, trigger.source_object_id)
        self.assertEqual("A", trigger.controller)
        w.resolve(game)
        data = engine._effective_card_data(game.state.cards[source.object_id])
        self.assertEqual(("3", "3"), (str(data["power"]), str(data["toughness"])))
        w.replay(game, load=True)

    def test_enlist_preflights_every_donor_before_the_first_tap(self):
        # 702.154a-d. Two copies sharing one ability key may each pay.
        # A stale second donor must never leave the first payment committed.
        from dataclasses import replace

        w = self.fixture(attack.EnlistRuntimeTests)
        game = w.session(154101)
        engine = game.engine
        left = w.add(engine, "Benalish Faithbonder", ref="left")
        right = w.add(engine, "Benalish Faithbonder", ref="right")
        first = w.add(engine, "Generic Bound Body", ref="first")
        second = w.add(engine, "Generic Bound Body", ref="second")
        for card in (left, right, first, second):
            card.acquired_control_turn_count = -1
        w.attacks(game)
        chosen = [(right, "C"), (left, "D")]
        costs = {right.ref: second.ref, left.ref: first.ref}
        plans = enlist.prepare_enlist_costs(engine, "A", chosen, costs)
        a, b = plans
        self.assertEqual([left.ref, right.ref], [plan.source.ref for plan in plans])
        self.assertEqual(a.trigger_key, b.trigger_key)
        self.assertNotEqual(a.link, b.link)
        self.assertEqual(plans, enlist.prepare_enlist_costs(
            engine, "A", chosen[::-1], dict(reversed(tuple(costs.items()))),
        ))

        def reject(later):
            before = authoritative_state_hash(game.state)
            with self.assertRaises(GameRuleError):
                enlist.commit_enlist_costs(engine, (a, later))
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertFalse(first.tapped)

        selected, = b.tap.selected
        stale = replace(selected, logical_object_id="former-object")
        reject(replace(b, tap=replace(b.tap, selected=(stale,))))
        reject(replace(b, donor=first))
        reject(replace(b, donor=first, tap=replace(b.tap, selected=a.tap.selected)))
        reject(replace(a, donor=second, tap=replace(a.tap, selected=b.tap.selected)))
        second.acquired_control_turn_count = game.state.players["A"].turns_begun
        reject(b)
        second.acquired_control_turn_count = -1
        second.phased_out = True
        reject(b)
        second.phased_out = False
        enlist.commit_enlist_costs(engine, plans)
        self.assertTrue(first.tapped and second.tapped)
        self.assertEqual([first.ref, second.ref], [p.donor_snapshot["ref"] for p in plans])
        # Keep the historical zero default even if a record also has cmc.
        # A populated mana_value on the other donor must be preserved.
        effective = engine._effective_card_data

        def donor_data(card, *args, **kwargs):
            data = effective(card, *args, **kwargs)
            if card is first:
                return {**data, "mana_value": 1}
            if card is second:
                data = {**data, "cmc": 1}
                data.pop("mana_value", None)
            return data

        with patch.object(engine, "_effective_card_data", side_effect=donor_data):
            items = enlist.enlist_trigger_items(engine, plans)
        self.assertEqual([left.object_id, right.object_id], [item.source_object_id for item in items])
        for item, donor, mana_value in zip(items, (first, second), (1, 0), strict=True):
            self.assertEqual({
                "ref": donor.ref,
                "object_id": donor.object_id,
                "logical_object_id": donor.logical_object_id,
                "zone": "battlefield",
                "power": 2,
                "toughness": 6,
                "mana_value": mana_value,
            }, item.context[SCALAR_REFERENCE_CONTEXT][ScalarAmountOrigin.EVENT_OBJECT.value])

    def test_read_ahead_duplicate_grants_and_turn_boundary(self):
        # 702.155a-c. Two independent grants still give one bounded choice.
        fixture = self.fixture(saga.GrantedSagaReadAheadTests)
        for copies in (1, 2):
            with self.subTest(copies=copies):
                w, game = fixture.start()
                engine = game.engine
                for index in range(copies):
                    w.add_permanent(engine, seat="C", name="Barbara Wright", ref=f"grant-{index}")
                card = fixture.entrance(w, game, seat="C")
                _, options = w.replacement_options(game, "C")
                self.assertEqual(["1", "2", "3"], sorted(key.rsplit(":", 1)[-1] for key in options))
                game.initial_checkpoint = checkpoint_envelope(game.state)
                game.commands.clear()
                game.decisions.clear()
                second = next(key for key in options if key.endswith(":chapter:2"))
                for invalid in ("0", "4"):
                    self.denied(game, "C", {
                        "action_id": "choose",
                        "choices": {"replacement": second[:-1] + invalid},
                    })
                w.choose_replacement(game, "C", second)
                current = game.state.cards[card.object_id]
                self.assertEqual(2, current.counters["lore"])
                self.assertEqual("battlefield", current.zone)
                # Replay the same crossing with and without the entry-turn restriction.
                current.counters["lore"] = 3
                current.entered_battlefield_turn_sequence = engine.state.turn_sequence
                for chapters in ((3,), (2, 3)):
                    items = []
                    dispatch_saga_chapters(engine, current, previous_lore=1, trigger_batch=items)
                    self.assertEqual(chapters, tuple(int(item.context["chapter"]) for item in items))
                    engine.state.turn_sequence += 1

    def test_ravenous_threshold_with_identical_replacement(self):
        # 702.156a. Hold the replacement fixed across the draw boundary.
        w = self.fixture(ravenous.RavenousNativeTests)
        for x, counters, draws in ((4, 5, 0), (5, 6, 1), (6, 7, 1)):
            with self.subTest(x=x):
                game = w.session(156020 + x)
                card = w.add(game.engine, "Aberrant", zone="hand")
                w.add(game.engine, "Hardened Scales")
                w.assert_closed(game, card)
                w.prepare(game, mana={"G": 1, "C": x + 1})
                w.checkpoint(game)
                hand = set(game.state.players["A"].zones["hand"])
                w.cast_x(game, card, x)
                game = w.replay(game, load=True)
                self.assertIsNone(w.resolve(game))
                self.assertEqual(counters, game.state.cards[card.object_id].counters["+1/+1"])
                drawn = set(game.state.players["A"].zones["hand"]) - hand
                self.assertEqual(draws, len(drawn))
                self.assertNotIn(card.object_id, game.state.players["A"].zones["hand"])
                for seat in "BCD":
                    packet = json.dumps(game.packet("pilot:" + seat, full=True))
                    for uid in drawn:
                        self.assertNotIn(game.state.cards[uid].ref, packet)
                w.replay(game, load=True)

    def test_squad_payment_isolated_between_two_casts(self):
        # 702.157a. The first cast's count must not leak to the next spell.
        w = self.fixture(squad.SquadRuntimeTests)
        game = w.session(157021)
        paid = w.add(game.engine, "Sicarian Infiltrator", zone="hand", ref="paid")
        unpaid = w.add(game.engine, "Sicarian Infiltrator", zone="hand", ref="unpaid")
        w.prepare(game, mana={"C": 8, "U": 2})
        w.checkpoint(game)
        library = len(game.state.players["A"].zones["library"])
        w.squad_cast(game, paid, 2)
        w.drain(game)
        self.assertEqual(2, len(w.tokens(game, paid)))
        self.assertEqual(library - 3, len(game.state.players["A"].zones["library"]))
        w.squad_cast(game, unpaid, 0)
        self.assertFalse(game.state.stack[-1].context.get("paid_entry_copy"))
        w.drain(game)
        self.assertEqual(2, len(w.tokens(game, paid)))
        self.assertEqual("battlefield", game.state.cards[unpaid.object_id].zone)
        self.assertEqual(library - 4, len(game.state.players["A"].zones["library"]))
        w.replay(game, load=True)

    def test_converted_cast_and_living_metal_recheck_active_turn(self):
        # 702.161a, 702.162a. Same vehicle, same controller, changing turn.
        w = self.fixture(vehicle.SlicerNativeTests)
        game = w.session(161020)
        source = w.add(game.engine, vehicle.CARD, zone="hand")
        w.ready(game, source, mana={"C": 2, "R": 1})
        w.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        alternate, = [
            action for action in actions if action.get("face") == vehicle.BACK
            and any(price["id"] == "more_than_meets_the_eye" for price in action.get("cost_options", ()))
        ]
        self.denied(game, "A", {"action_id": alternate["id"], "face": vehicle.BACK,
                                "cost_option": "normal", "pay": "auto"})
        w.cast_face(game, source, converted=True)
        w.replay(game, load=True)
        for step_index, (active, creature) in enumerate((("A", True), ("C", False), ("A", True))):
            with self.subTest(active=active, step_index=step_index):
                game.state.active_player = active
                game.engine.permissions.invalidate_current()
                card_types, subtypes, supertypes = type_parts(w.effective(game, source)["type_line"])
                self.assertIn("artifact", card_types)
                self.assertIn("vehicle", subtypes)
                self.assertIn("legendary", supertypes)
                self.assertEqual(creature, "creature" in card_types)
                self.assertEqual(vehicle.BACK, w.current(game, source).active_face)

    def test_toxic_total_per_combat_recipient_not_per_damage_point(self):
        # 702.164b,c. Equal printed values retain multiplicity. One source
        # deals unequal amounts to two players plus simultaneous noncombat damage.
        w = self.fixture(damage.DamageResultEventTests)
        engine = w.session(164020, players=4).engine
        source = w.token(engine, "C", "Repeated toxic", keywords=("Toxic",), toxic_values=(2, 2))
        source.temporary_keywords.append("Toxic 1")
        result = w.commit(engine, *[
            w.proposal(engine, source, seat, amount, event_id=f"damage:split-{seat}", combat=combat)
            for seat, amount, combat in (("A", 1, True), ("B", 4, True), ("D", 2, False))
        ])
        self.assertEqual([39, 36, 40, 38], [engine.state.players[seat].life for seat in "ABCD"])
        self.assertEqual([5, 5, 0, 0], [engine.state.players[seat].poison for seat in "ABCD"])
        self.assertEqual([("A", "toxic", "C"), ("B", "toxic", "C")], sorted(
            (event.player, event.cause, event.source_controller)
            for event in result.result_events
            if event.kind == "counter.place" and event.counter_name == "poison"
        ))

    def test_backup_copy_locks_only_printed_bundle_for_one_turn(self):
        # 702.165a-c. Copy a modified source, then give a different controller's
        # creature the printed bundle. The original's gained keyword stays local.
        from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects

        w = self.fixture(backup.BackupRuntimeTests)
        game = w.session(165020)
        engine = game.engine
        original = w.add(engine, "Boon-Bringer Valkyrie")
        original.temporary_keywords.append("Haste")
        target = w.add(engine, "Generic Bound Body", seat="D")
        spell = w.add(engine, "Cackling Counterpart", zone="hand")
        action = w.ready(game, spell, {"U": 2, "C": 1})
        w.checkpoint(game)
        self.accept(game, {"action_id": action["id"], "targets": [original.ref], "pay": "auto"})
        self.assertEqual("semantic.target", w.resolve(game).kind)
        choice = {"action_id": "choose", "targets": [target.ref]}
        self.denied(game, "D", choice)
        self.accept(game, choice)
        w.resolve(game)
        current = game.state.cards[target.object_id]
        granted = {"flying", "first strike", "lifelink"}
        self.assertTrue(granted <= engine._combat_keywords(current))
        self.assertNotIn("haste", engine._combat_keywords(current))
        self.assertEqual(1, current.counters["+1/+1"])
        w.replay(game, load=True)
        expire_end_of_turn_continuous_effects(game.state)
        self.assertFalse(granted.intersection(engine._combat_keywords(current)))
        self.assertEqual(1, current.counters["+1/+1"])

    def test_max_speed_query_and_layer_scope_share_exact_boundary(self):
        # 702.178a, 702.179b,c,e,f. Absent speed reads as zero for effects
        # but querying it must never suppress a subsequent start.
        w = self.fixture(racing.PlayerSpeedRuntimeTests)
        game = w.session(179020)
        engine = game.engine
        source = w.add(engine, "Swiftwing Assailant")
        player = game.state.players["A"]
        layer = StaticComponentApplicabilitySpec("controller_speed_equals", "controller_speed", 4)
        condition = FixedPublicStateConditionSpec(FixedPublicStateConditionKind.CONTROLLER_MAX_SPEED)
        for speed in (None, 0, 3, 4, 5):
            with self.subTest(speed=speed):
                if speed is not None:
                    player.stats["speed"] = speed
                before = authoritative_state_hash(game.state)
                facts = current_source_designations(game.state, source)
                # Raw designations preserve absence. Only the effect snapshot
                # should supply a numeric default under CR 702.179f.
                self.assertEqual(speed, facts["controller_speed"])
                self.assertEqual(speed == 4, layer.applies(facts))
                snapshot = _FixedPublicStateSnapshotResolver(
                    state=game.state, public_object_resolver=None, quantity_resolver=None,
                ).snapshot(source, condition)
                self.assertEqual(0 if speed is None else speed, snapshot.controller_speed)
                self.assertEqual(speed == 4, condition.matches(snapshot))
                self.assertEqual(speed, player_speed(player))
                self.assertEqual(before, authoritative_state_hash(game.state))
        player.stats.pop("speed")
        self.assertEqual(3, commit_speed_increase(engine, SpeedIncrease("A", 3)))
        self.assertEqual(5, commit_speed_increase(engine, SpeedIncrease("A", 2)))
        self.assertFalse(layer.applies(current_source_designations(game.state, source)))

    def test_max_speed_graveyard_ability_disappears_above_four(self):
        # 702.178a,b. Re-evaluate an actual graveyard offer in both directions.
        w = self.fixture(racing.PlayerSpeedRuntimeTests)
        game = w.session(178020)
        engine = game.engine
        source = w.add(engine, "Goblin Surveyor", zone="graveyard")
        probe = w.add(engine, "Shock", zone="hand")
        w.ready(game, probe, {"R": 1, "C": 3})
        command = None
        for speed in (3, 4, 5, 4):
            game.state.players["A"].stats["speed"] = speed
            engine.permissions.invalidate_current()
            game.state.pending_decision = None
            engine._grant_priority("A")
            engine.pump()
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            offers = [a for a in actions if a["id"].startswith("activate:" + source.ref + ":")]
            self.assertEqual(int(speed == 4), len(offers))
            if offers:
                command = {"action_id": offers[0]["id"], "pay": "auto"}
            elif command:
                self.denied(game, "A", command)
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        w.checkpoint(game)
        self.accept(game, command)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        w.resolve(game)
        w.replay(game, load=True)

    def test_start_and_inherent_trigger_intervening_condition(self):
        # 702.179a-d. Duplicate starters do not reset a speed, and the
        # intervening condition is checked again when the trigger resolves.
        w = self.fixture(racing.PlayerSpeedRuntimeTests)
        for initial, expected in ((None, 1), (0, 0), (3, 3), (4, 4), (5, 5)):
            with self.subTest(initial=initial):
                game = w.session(179030 + expected)
                engine = game.engine
                player = game.state.players["A"]
                game.state.active_player = "A"
                if initial is not None:
                    player.stats["speed"] = initial
                for index in range(2):
                    w.add(engine, "Swiftwing Assailant", ref=f"starter-{index}")
                engine.permissions.invalidate_current()
                engine._stabilize()
                self.assertEqual(expected, player_speed(player))
                self.assertIsNone(player_speed(game.state.players["B"]))
                transitions = (LifeTransition("B", -1, 40, 39), LifeTransition("D", -2, 40, 38))
                before_loss = authoritative_state_hash(game.state)
                queue_speed_loss_trigger(engine, transitions)
                after_loss = authoritative_state_hash(game.state)
                queue_speed_loss_trigger(engine, transitions[::-1])
                self.assertEqual(after_loss, authoritative_state_hash(game.state))
                batches = game.state.pending_trigger_batches
                if expected not in (1, 3):
                    self.assertEqual(before_loss, after_loss)
                    self.assertFalse(batches)
                    continue
                batch, = batches
                item, = batch.items
                self.assertIsNone(item.source_object_id)
                self.assertIsNone(item.source_logical_object_id)
                self.assertEqual("A", item.controller)
                self.assertEqual("builtin:player-speed", item.source_ability_id)
                self.assertEqual("player_lost_life", item.normalized_event_id)
                self.assertEqual(set("ABCD"), set(item.visibility))
                self.assertEqual(game.state.turn_sequence, player.stats["speed_trigger_turn"])
                self.assertEqual(expected, player_speed(player))
                effect, = item.event_facts["dynamic_effects"]
                self.assertEqual({
                    "op": "increase_speed", "amount": 1,
                    "player": "$controller", "if_less_than": 4,
                }, dict(effect))
                self.assertEqual("$controller", effect["player"])
                increase = SpeedIncrease.from_effect(dict(effect, player=item.controller))
                self.assertEqual(SpeedIncrease("A", 1, 4), increase)
                if expected == 3:
                    self.assertEqual(4, commit_speed_increase(engine, SpeedIncrease("A", 1)))
                    before = authoritative_state_hash(game.state)
                    self.assertEqual(4, commit_speed_increase(engine, increase))
                    self.assertEqual(before, authoritative_state_hash(game.state))
                else:
                    self.assertEqual(2, commit_speed_increase(engine, increase))

    def test_inherent_trigger_uses_committed_life_losses_and_survives_placement(self):
        # 702.179d. A failed commit, a gain and the active player's own cost
        # cannot spend this turn's one use. An opponent's life payment can.
        from quorune.life_state import (
            LifeChange, LifeStateError, commit_life_changes, pay_life_cost, plan_life_changes,
        )
        from quorune.trigger_processing import begin_pending_trigger_batch

        w = self.fixture(racing.PlayerSpeedRuntimeTests)
        game = w.session(179401)
        engine = game.engine
        game.state.started = True
        game.state.phase = "precombat_main"
        game.state.step = "main"
        game.state.active_player = "A"
        players = game.state.players
        players["A"].stats["speed"] = 2
        players["D"].stats["speed"] = 3
        stale = plan_life_changes(engine, (LifeChange("B", -1), LifeChange("C", -2)))
        gain = plan_life_changes(engine, (LifeChange("C", 1),))
        commit_life_changes(engine, gain)
        self.assertEqual(41, players["C"].life)
        before = authoritative_state_hash(game.state)
        with self.assertRaises(LifeStateError):
            commit_life_changes(engine, stale)
        self.assertEqual(before, authoritative_state_hash(game.state))
        pay_life_cost(engine, "A", 2)
        self.assertEqual(38, players["A"].life)
        self.assertNotIn("speed_trigger_turn", players["A"].stats)
        self.assertFalse(game.state.pending_trigger_batches)

        pay_life_cost(engine, "B", 1)
        self.assertEqual(39, players["B"].life)
        batch, = game.state.pending_trigger_batches
        occurrence, = batch.items
        self.assertEqual("A", occurrence.controller)
        self.assertEqual("builtin:player-speed", occurrence.source_ability_id)
        self.assertIsNone(occurrence.source_object_id)
        self.assertIsNone(occurrence.source_logical_object_id)
        self.assertEqual(game.state.turn_sequence, players["A"].stats["speed_trigger_turn"])
        self.assertNotIn("speed_trigger_turn", players["D"].stats)
        self.assertEqual(2, player_speed(players["A"]))

        further = plan_life_changes(engine, (LifeChange("C", -3), LifeChange("D", -5)))
        commit_life_changes(engine, further)
        self.assertEqual((38, 35), (players["C"].life, players["D"].life))
        self.assertEqual([batch], list(game.state.pending_trigger_batches))
        self.assertFalse(begin_pending_trigger_batch(engine))
        self.assertFalse(game.state.pending_trigger_batches)
        placed, = game.state.stack
        self.assertEqual(occurrence.occurrence_id, placed.stack_id)
        self.assertEqual(occurrence.source_ability_id, placed.semantic_key)
        self.assertEqual(occurrence.to_dict()["context"], placed.context)
        engine._grant_priority("A")
        engine.pump()
        w.checkpoint(game)
        game = w.replay(game, load=True)
        w.resolve(game)
        self.assertFalse(game.state.stack)
        self.assertEqual([3, None, None, 3], [
            player_speed(game.state.players[seat]) for seat in "ABCD"
        ])
        w.replay(game, load=True)

    def test_failed_speed_placement_rolls_back_loss_and_reuses_occurrence(self):
        # 702.179d. Abort the actual resolving command after the ordinary
        # trigger owner has allocated both references and inserted its batch.
        from quorune.trigger_processing import enqueue_trigger_batch

        w = self.fixture(racing.PlayerSpeedRuntimeTests)
        game = w.session(179402)
        spell = w.add(game.engine, "Shock", zone="hand")
        game.state.players["A"].stats["speed"] = 1
        action = w.ready(game, spell, {"R": 1})
        self.accept(game, {"action_id": action["id"], "targets": ["D"], "pay": "auto"})
        attempted = []

        def abort_after_enqueue(host, items):
            enqueue_trigger_batch(host, items)
            occurrence, = host.state.pending_trigger_batches[-1].items
            attempted.append(occurrence)
            raise GameRuleError("Interrupted speed placement")

        with patch("quorune.rules.player_speed_state.enqueue_trigger_batch", abort_after_enqueue):
            for _ in range(12):
                principal, = game.pending_principals()
                before = authoritative_state_hash(game.state)
                result = game.act(principal, {"action_id": "pass"})
                if not result.ok:
                    self.assertIn("Interrupted speed placement", result.summary)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    break
            else:
                self.fail("Damage resolved without attempting a speed trigger")

        occurrence, = attempted
        self.assertEqual("A", occurrence.controller)
        self.assertIsNone(occurrence.source_object_id)
        self.assertEqual(40, game.state.players["D"].life)
        self.assertEqual(1, player_speed(game.state.players["A"]))
        self.assertNotIn("speed_trigger_turn", game.state.players["A"].stats)
        self.assertFalse(game.state.pending_trigger_batches)
        self.assertEqual([spell.object_id], [item.card_object_id for item in game.state.stack])
        self.assertEqual([principal], list(game.pending_principals()))

        # Deliberate fault injection is outside the deterministic record.
        # Retry normally from the restored state, then replay the real command.
        w.checkpoint(game)
        retry = scenario.accepted_action(self, game.act, principal, {"action_id": "pass"})
        placed, = game.state.stack
        self.assertEqual(occurrence.occurrence_id, placed.stack_id)
        self.assertEqual(occurrence.ref, placed.ref)
        self.assertEqual(occurrence.source_ability_id, placed.semantic_key)
        self.assertEqual(38, game.state.players["D"].life)
        self.assertEqual(game.state.turn_sequence, game.state.players["A"].stats["speed_trigger_turn"])
        self.assertEqual(1, player_speed(game.state.players["A"]))
        w.resolve(game)
        self.assertEqual(2, player_speed(game.state.players["A"]))
        w.replay(game, load=True)

    def test_backup_line_order_excludes_other_backup_instances(self):
        # 702.165a,c. Only a whole, independently recognized Backup line
        # can be skipped. All other downstream text must lower successfully.
        from dataclasses import replace
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry

        registry = load_default_capability_registry()

        def compile_lines(text):
            card = replace(backup.query_record(text), keywords=("Flash", "Backup", "Flying", "Lifelink"))
            return compile_oracle_card(card, capability_registry=registry)

        for middle, amounts, bundles in (
            ("Backup 1\nFlying\nBackup 2", [1, 2], [{"Flying", "Lifelink"}, {"Lifelink"}]),
            ("Backup 1, backup 2\nFlying", [1, 2], [{"Flying", "Lifelink"}] * 2),
            ("Backup 2\nFlying", [2], [{"Flying", "Lifelink"}]),
        ):
            with self.subTest(middle=middle):
                ir = compile_lines("Flash\n" + middle + "\nLifelink")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                triggers = [node for node in ir.faces[0].nodes if "backup" in node.mechanics]
                self.assertEqual(amounts, [node.effects[0]["amount"] for node in triggers])
                self.assertEqual(bundles, [set(node.effects[1]["keywords"]) for node in triggers])
                self.assertEqual(len(amounts), len({node.node_id for node in triggers}))
                for node in triggers:
                    self.assertEqual("permanent.enter", node.event)
                    self.assertTrue(node.effects[1]["printed_only"])
                    self.assertTrue(node.effects[1]["exclude_source"])
                    self.assertFalse(node.effects[1]["ability_fragments"])
        for unknown in ("Backup X", "Backup 2 and draw a card.", "Backup 2, backup X"):
            with self.subTest(unknown=unknown):
                ir = compile_lines(f"Flash\nBackup 1\nFlying\n{unknown}\nLifelink")
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_backup_after_stack_ability_loss_retains_original_bundle(self):
        # 702.165d. Ability loss while the original remains present is
        # distinct from source departure or a zone-change LKI fallback.
        from quorune.continuous_effect_state import commit_continuous_effect
        from quorune.continuous_effects import (
            ContinuousEffect, ContinuousEffectDuration, ContinuousEffectOrigin,
            ContinuousObjectIdentity, ContinuousOperation, Layer,
        )
        from quorune.object_predicate import ObjectQuerySpec

        w = self.fixture(backup.BackupRuntimeTests)
        game = w.session(165021)
        engine = game.engine
        source = w.add(engine, "Boon-Bringer Valkyrie", zone="hand")
        target = w.add(engine, "Generic Bound Body", seat="B")
        action = w.ready(game, source, {"W": 2, "C": 3})
        w.checkpoint(game)
        self.accept(game, {"action_id": action["id"], "pay": "auto"})
        self.assertEqual("semantic.target", w.resolve(game).kind)
        self.accept(game, {"action_id": "choose", "targets": [target.ref]})
        source = game.state.cards[source.object_id]
        self.assertEqual(source.object_id, game.state.stack[-1].source_object_id)
        expected = {"flying", "first strike", "lifelink"}
        self.assertTrue(expected <= engine._combat_keywords(source))
        commit_continuous_effect(game.state, ContinuousEffect(
            effect_id="fixture:backup-ability-loss", source_id="fixture:backup-removal",
            layer=Layer.ABILITY, sublayer="6", timestamp=engine._next_zone_timestamp(),
            operations=(ContinuousOperation("remove_all_abilities"),),
            origin=ContinuousEffectOrigin.RESOLUTION, duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            applies=ObjectQuerySpec(zones=("battlefield",)),
            locked_objects=(ContinuousObjectIdentity(
                object_id=source.object_id, logical_object_id=source.logical_object_id,
            ),),
        ))
        self.assertFalse(expected.intersection(engine._combat_keywords(source)))
        w.checkpoint(game)
        w.resolve(game)
        current = game.state.cards[target.object_id]
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertEqual(1, current.counters["+1/+1"])
        self.assertFalse(expected.intersection(engine._combat_keywords(game.state.cards[source.object_id])))
        self.assertTrue(expected <= engine._combat_keywords(current))
        w.replay(game, load=True)

    def test_unreviewed_squad_sector_and_visit_oracle_records_are_residual(self):
        # CR 702.157b, 702.158 and 702.159. The runtime primitives do not
        # certify arbitrary Oracle records for the Commander review profile.
        from dataclasses import replace
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        from test_granted_skulk import record

        registry = load_default_capability_registry()

        def compile_record(card):
            return compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")

        self.assertEqual("exact", compile_record(squad.squad_record("Squad {2}")).status)
        sculptor = replace(record("Space sculptor", "Planeswalker"), keywords=("Space sculptor",))
        self.assertEqual("exact", compile_record(sculptor).status)
        # The exact spelling still needs the sector owner and a verified registry.
        from capability_registry_support import registry_downgrading
        owner = "state.sector.space_sculptor"
        for missing, reason in (
            (None, f"capability:{owner}"),
            (registry_downgrading(owner), f"capability:status:{owner}:implemented"),
        ):
            with self.subTest(denial=reason):
                denied = compile_oracle_card(
                    sculptor, capability_registry=missing, capability_profile="commander_review",
                )
                self.assertNotEqual("exact", denied.status)
                self.assertIn(reason, {b for r in denied.material_residuals for b in r.blockers})
        for card in (
            squad.squad_record("Squad {2}\nSquad {2}"),
            replace(sculptor, oracle_text="Space sculptor twice"),
            replace(record("Choose a sector. Tap each creature in that sector.", "Sorcery"), keywords=()),
            replace(record("Visit — Draw a card.", "Artifact — Attraction"), keywords=("Visit",)),
            replace(record("Visit — Claim the prize.\nPrize — Draw a card.", "Artifact — Attraction"),
                    keywords=("Visit",)),
        ):
            with self.subTest(text=card.oracle_text):
                ir = compile_record(card)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_repeated_enlist_real_programs_and_reverse_stack_order(self):
        # 702.154d. The two same-line instances must survive compilation,
        # registration and save/load with distinct keys and distinct donors.
        w = self.fixture(linked.EnlistLinkTests)

        def resolve_top(game):
            # Stop between the two triggers to check the first change and
            # respond to the waiting link. Avoid consuming the next object.
            lower = [entry.ref for entry in game.state.stack[:-1]]
            for _ in range(12):
                if len(game.state.stack) == len(lower):
                    break
                result = scenario.accepted_action(self, game.act, game.pending_principals()[0], {"action_id": "pass"})
            self.assertEqual(lower, [entry.ref for entry in game.state.stack])

        for count, power, respond in ((0, 1, False), (1, 3, False), (2, 6, False), (2, 9, True)):
            with self.subTest(count=count, respond=respond):
                game = w.session(154030 + count)
                engine = game.engine
                source = w.add(engine, "Fixture Double Enlist")
                first = w.add(engine, "Generic Bound Body")
                second = w.add(engine, "Coalition Warbrute")
                if respond:
                    growth = w.add(engine, "Giant Growth", zone="hand")
                    bounce = w.add(engine, "Unsummon", zone="hand")
                    game.state.players["A"].mana_pool.update({"G": 1, "U": 1})
                for card in (source, first, second):
                    card.acquired_control_turn_count = -1
                w.attacks(game)
                w.checkpoint(game)
                rows = enlist.enlist_offer_rows(engine, "A", [{"id": source.ref}])
                self.assertEqual([2], [row["maximum"] for row in rows])
                keys = rows[0]["instance_keys"]
                self.assertEqual(2, len(set(keys)))
                command = {"action_id": "attack", "attackers": {source.ref: "C"}}
                self.denied(game, "A", dict(command, enlist={source.ref: [first.ref, first.ref]}))
                if count:
                    # Explicit payments expose donor-qualified labels.
                    paid = dict(zip(keys[:count], [first.ref, second.ref][:count], strict=True))
                    command["enlist"] = {source.ref: paid}
                self.accept(game, command)
                self.assertEqual([count > 0, count == 2], [
                    game.state.cards[card.object_id].tapped for card in (first, second)
                ])
                if count == 2:
                    self.assertEqual("trigger.order", game.state.pending_decision.kind)
                    items = [item for batch in game.state.pending_trigger_batches for item in batch.items]
                    self.assertEqual(2, len(items))
                    self.assertEqual(2, len({item.source_ability_id for item in items}))
                    self.assertEqual(2, len({item.occurrence_id for item in items}))
                    donors = {}
                    for item in items:
                        self.assertIsNotNone(item.source_ability_id)
                        self.assertEqual("combat.enlist", item.normalized_event_id)
                        self.assertEqual("A", item.controller)
                        self.assertEqual(source.object_id, item.source_object_id)
                        self.assertEqual(source.logical_object_id, item.source_logical_object_id)
                        reference = item.event_facts[SCALAR_REFERENCE_CONTEXT]
                        snapshot = reference[ScalarAmountOrigin.EVENT_OBJECT.value]
                        expected_instance = {first.ref: 1, second.ref: 2}[snapshot["ref"]]
                        self.assertEqual(keys[expected_instance - 1], item.source_ability_id)
                        self.assertTrue(item.source_ability_id.endswith(f":enlist-instance:{expected_instance}"))
                        self.assertEqual(f"Enlist {source.ref} with {snapshot['ref']}", item.label)
                        donors[snapshot["ref"]] = (
                            snapshot["object_id"], snapshot["logical_object_id"], snapshot["power"],
                        )
                    self.assertEqual({
                        first.ref: (first.object_id, first.logical_object_id, 2),
                        second.ref: (second.object_id, second.logical_object_id, 3),
                    }, donors)
                    self.assertEqual(["pilot:A"], game.pending_principals())
                    self.assertIsNone(game.packet("pilot:C", full=True).get("decision"))
                    decision = game.packet("pilot:A", full=True)["decision"]
                    options = decision["ctx"]["triggers"]
                    self.assertEqual(
                        [(item.ref, item.label) for item in items],
                        [(row["id"], row["label"]) for row in options],
                    )
                    order = [row["id"] for row in reversed(options)]
                    self.denied(game, "A", {"action_id": "order", "triggers": order[:1] * 2})
                    self.denied(game, "C", {"action_id": "order", "triggers": order})
                    game = w.replay(game, load=True)
                    self.accept(game, {"action_id": "order", "triggers": order})
                    self.assertFalse(game.state.pending_trigger_batches)
                    self.assertEqual(order, [entry.ref for entry in game.state.stack])
                    for placed, occurrence in zip(game.state.stack, reversed(items), strict=True):
                        self.assertEqual(occurrence.source_ability_id, placed.semantic_key)
                        self.assertEqual(occurrence.occurrence_id, placed.stack_id)
                        self.assertEqual(occurrence.to_dict()["context"], placed.context)
                self.assertEqual(count, len(game.state.stack))
                if count == 1:
                    self.assertEqual(f"Enlist {source.ref}", game.state.stack[0].label)
                game = w.replay(game, load=True)
                if count == 2:
                    top = items[0].event_facts[SCALAR_REFERENCE_CONTEXT]
                    expected_power = 1 + top[ScalarAmountOrigin.EVENT_OBJECT.value]["power"]
                    resolve_top(game)
                    self.assertEqual([order[0]], [entry.ref for entry in game.state.stack])
                    current = game.engine._effective_card_data(game.state.cards[source.object_id])
                    self.assertEqual((expected_power, 3), (int(current["power"]), int(current["toughness"])))
                    if respond:
                        # Modify only the still-linked donor, then remove it.
                        # The waiting growth must use the last known power;
                        # the first link must not resolve or be recomputed again.
                        lower = items[-1].event_facts[SCALAR_REFERENCE_CONTEXT]
                        donor = lower[ScalarAmountOrigin.EVENT_OBJECT.value]
                        for spell in (growth, bounce):
                            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                            action = next(row for row in actions if row.get("card") == spell.ref)
                            self.accept(game, {"action_id": action["id"], "targets": [donor["ref"]], "pay": "auto"})
                            resolve_top(game)
                            self.assertEqual([order[0]], [entry.ref for entry in game.state.stack])
                        departed = game.state.cards[donor["object_id"]]
                        self.assertEqual("hand", departed.zone)
                        self.assertNotEqual(donor["logical_object_id"], departed.logical_object_id)
                        retained = game.state.stack[0].context[SCALAR_REFERENCE_CONTEXT]
                        last_known = retained[ScalarAmountOrigin.EVENT_OBJECT.value]
                        self.assertEqual(donor["logical_object_id"], last_known["logical_object_id"])
                        self.assertEqual(donor["power"] + 3, last_known["power"])
                        current = game.engine._effective_card_data(game.state.cards[source.object_id])
                        self.assertEqual(expected_power, int(current["power"]))
                        game = w.replay(game, load=True)
                w.resolve(game)
                data = game.engine._effective_card_data(game.state.cards[source.object_id])
                self.assertEqual((power, 3), (int(data["power"]), int(data["toughness"])))
                w.replay(game, load=True)

    def test_max_speed_follows_controller_without_transferring_speed(self):
        # 702.178a, 702.179a,e. Switching control changes the condition,
        # never the object identity or either player's previously set speed.
        w = self.fixture(racing.PlayerSpeedRuntimeTests)
        for old, new in ((4, 3), (3, 4), (4, 5)):
            with self.subTest(old=old, new=new):
                game = w.session(178100 + old * 10 + new)
                engine = game.engine
                body = w.add(engine, "Swiftwing Assailant", seat="B")
                spell = w.add(engine, "Act of Treason", zone="hand")
                game.state.players["A"].stats["speed"] = new
                game.state.players["B"].stats["speed"] = old
                action = w.ready(game, spell, {"R": 1, "C": 2})
                w.checkpoint(game)
                identity = body.logical_object_id
                self.assertEqual(old == 4, "vigilance" in engine._combat_keywords(body))
                self.assertEqual(old, current_source_designations(game.state, body)["controller_speed"])
                command = {"action_id": action["id"], "targets": [body.ref], "pay": "auto"}
                self.denied(game, "B", command)
                self.accept(game, command)
                w.resolve(game)
                current = game.state.cards[body.object_id]
                self.assertEqual(("A", identity), (current.controller, current.logical_object_id))
                self.assertEqual(new == 4, "vigilance" in engine._combat_keywords(current))
                self.assertEqual(new, current_source_designations(game.state, current)["controller_speed"])
                self.assertEqual([new, old, None, None], [
                    player_speed(game.state.players[seat]) for seat in "ABCD"
                ])
                w.replay(game, load=True)

    def test_trigger_crosses_max_while_waiting_on_stack(self):
        # 702.178a-b, 702.179d-e. Change speed after discovery. On reload,
        # both battlefield and graveyard grants follow the present controller.
        from quorune.rules.activation.query import activated_abilities

        w = self.fixture(racing.PlayerSpeedRuntimeTests)
        for amount, expected in ((1, 3), (2, 4), (3, 5)):
            with self.subTest(amount=amount):
                game = w.session(179200 + amount)
                engine = game.engine
                spell = w.add(engine, "Shock", zone="hand")
                body = w.add(engine, "Swiftwing Assailant")
                land = w.add(engine, "Muraganda Raceway")
                yard = w.add(engine, "Goblin Surveyor", zone="graveyard")
                game.state.players["A"].stats["speed"] = 2
                action = w.ready(game, spell, {"R": 1, "C": 3})
                self.assertNotIn("vigilance", engine._combat_keywords(body))
                self.assertEqual(1, len(activated_abilities(engine, land)))
                w.checkpoint(game)
                self.accept(game, {"action_id": action["id"], "targets": ["D"], "pay": "auto"})
                for _ in range(24):
                    if (game.state.stack and game.state.stack[-1].semantic_key == "builtin:player-speed"
                            and game.state.pending_decision.kind == "priority"):
                        break
                    result = game.act(game.pending_principals()[0], {"action_id": "pass"})
                    self.assertTrue(result.ok, result.summary)
                else:
                    self.fail("No inherent speed trigger received priority")
                item = game.state.stack[-1]
                self.assertEqual("A", item.controller)
                self.assertIsNone(item.source_object_id)
                self.assertEqual(38, game.state.players["D"].life)
                self.assertEqual(expected, commit_speed_increase(engine, SpeedIncrease("A", amount)))
                self.assertEqual(game.state.turn_sequence, game.state.players["A"].stats["speed_trigger_turn"])
                self.assertEqual(expected == 4, "vigilance" in engine._combat_keywords(body))
                self.assertEqual(1 + int(expected == 4), len(activated_abilities(engine, land)))
                w.checkpoint(game)
                game = w.replay(game, load=True)
                pending, = game.state.stack
                self.assertEqual(item.stack_id, pending.stack_id)
                self.assertEqual(item.context, pending.context)
                w.resolve(game)
                self.assertEqual(4 if amount == 1 else expected, player_speed(game.state.players["A"]))
                self.assertFalse(game.state.stack)
                at_max = amount in (1, 2)
                current = game.state.cards
                self.assertEqual(at_max, "vigilance" in game.engine._combat_keywords(current[body.object_id]))
                self.assertEqual(1 + int(at_max), len(activated_abilities(game.engine, current[land.object_id])))
                self.assertEqual("graveyard", current[yard.object_id].zone)
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                self.assertEqual(int(at_max), sum(
                    action["id"].startswith(f"activate:{yard.ref}:") for action in actions
                ))
                # The granted ability is personal to the controller and no
                # other speed was created by Shock or by the graveyard query.
                self.assertEqual([None] * 3, [player_speed(game.state.players[s]) for s in "BCD"])
                w.replay(game, load=True)

    def test_enlist_instance_suffixes_preserve_singleton_program_identity(self):
        # 702.154b,d. Existing singleton saves still address their former
        # keys. A repeated marker and its trigger use the same occurrence.
        from dataclasses import replace
        from quorune.compiler.generated_program_identity import generated_ability_id
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry

        registry = load_default_capability_registry()
        for text, suffixes in (("Enlist", [""]), ("Enlist, enlist", [":enlist-instance:1", ":enlist-instance:2"])):
            with self.subTest(text=text):
                ir = compile_oracle_card(
                    replace(attack.query_record(text), keywords=("Enlist",)),
                    capability_registry=registry,
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                face, = ir.faces
                expected = {
                    f"{kind}:{face.face_id}:n1{suffix}"
                    for kind in ("static", "trigger") for suffix in suffixes
                }
                actual = [
                    generated_ability_id(
                        kind=node.kind, face_id=face.face_id, line=node.span.line,
                        static_declaration=bool(node.handlers), node_id=node.node_id,
                    )
                    for node in face.nodes
                ]
                self.assertEqual(len(expected), len(actual))
                self.assertEqual(expected, set(actual))

    def test_failed_speed_reads_do_not_start_any_player(self):
        # 702.179a,b,f. Validate every eligible controller before the first
        # start, then retry the same state once the malformed fact is repaired.
        from quorune.rules.player_speed_state import start_player_speeds

        w = self.fixture(racing.PlayerSpeedRuntimeTests)
        game = w.session(179300)
        engine = game.engine
        engine.state.active_player = "A"
        for seat in "AC":
            w.add(engine, "Swiftwing Assailant", seat=seat, ref=f"marker-{seat}")
        engine.permissions.invalidate_current()
        for malformed in (True, "4", -1):
            with self.subTest(malformed=malformed):
                game.state.players["C"].stats["speed"] = malformed
                before = authoritative_state_hash(game.state)
                with self.assertRaises(ValueError):
                    start_player_speeds(engine)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertIsNone(player_speed(game.state.players["A"]))
        game.state.players["C"].stats.pop("speed")
        self.assertTrue(start_player_speeds(engine))
        self.assertFalse(start_player_speeds(engine))
        self.assertEqual([1, None, 1, None], [player_speed(game.state.players[seat]) for seat in "ABCD"])
        self.assertEqual(["A", "C"], [e.actor for e in game.state.events if e.code == "player.speed"])
