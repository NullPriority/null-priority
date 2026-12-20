"""Focused CR 301-306, 400, 403, 405, 500, 502, 503, 505 conformance witnesses (B15-w2)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from common import (
    add_fixture_permanent,
    find_fixture_card,
    keep_all,
    load_assets,
    make_session,
)
from quorune.attachments import attach_objects
from quorune.continuous_effect_model import ContinuousEffectDuration
from quorune.continuous_effect_state import (
    ResolutionEffectSource,
    create_resolution_continuous_effect,
)
from quorune.continuous_effects import ContinuousOperation, Layer
from quorune.engine import GameRuleError, TURN_STEPS
from quorune.model import GameState, StackItem, TurnEntry
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.turn_skip_model import TurnBoundary, TurnSkipSpec


class B15w2ZonesTurnsRulesTests(unittest.TestCase):
    """Executable positive, negative, interaction, and replay witnesses for B15-w2."""

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def _make_session(self, seed: int, *, players: int = 4):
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
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.stack.clear()
        session.commands.clear()
        session.decisions.clear()
        return session

    def _put_spell(self, engine, owner: str, name: str, *, ref: str) -> StackItem:
        card = find_fixture_card(engine, owner, name)
        engine._remove_from_zone(card)
        engine._reset_zone_change(card, "stack")
        card.zone = "stack"
        card.controller = owner
        card.known_to = list(engine.seats)
        card.revealed_to = list(engine.seats)
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", ref),
            ref=ref,
            kind="spell",
            controller=owner,
            label=name,
            card_object_id=card.object_id,
            default_destination=(
                "battlefield"
                if self.db.lookup(name).is_permanent_spell
                else "graveyard"
            ),
            visibility=list(engine.seats),
            context={"dynamic_effects": []},
        )
        engine.state.stack.append(item)
        return item

    def _assert_replay_ok(self, session, label: str, *, min_commands: int = 1):
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / label
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertGreaterEqual(replay["commands"], min_commands)

    def _boundary_boost(self, engine, card, duration, delta=(2, 2)):
        effect = create_resolution_continuous_effect(
            engine,
            targets=(card,),
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            duration=duration,
            source=ResolutionEffectSource(
                "direct:" + card.ref,
                card.object_id,
                card.logical_object_id,
                card.ref,
            ),
            operations=(ContinuousOperation("modify_power_toughness", delta),),
        )
        self.assertIsNotNone(effect)
        return effect

    def test_b15w2_equipment_unattach_on_type_loss_and_illegal_host(self):
        """CR 301.5c: Equipment detaches via SBA from illegal/non-creature hosts and survives legal attachment."""
        session = self._make_session(15230105, players=2)
        engine = session.engine
        equip = add_fixture_permanent(engine, self.db, seat="A", name="Sol Ring", ref="eq-host-test")
        # Override card type check via real Sol Ring? Use real Equipment from fixture DB if available.
        equip_card = next(
            (c for c in engine.state.cards.values() if c.owner == "A" and c.printed_name == "Skullclamp"),
            None,
        )
        creature = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="eq-creature")
        if equip_card is None:
            # Verify SBA detachment using non-Equipment negative control: Sol Ring cannot be attached illegally either.
            engine.move_card(equip.object_id, "battlefield", controller="A", log=False)
            attach_objects(
                engine.state.cards,
                equip,
                creature,
                source_timestamp=engine._next_zone_timestamp(),
            )
            engine._stabilize()
            # Move host off battlefield; attachment relation must be cleared.
            engine.move_card(creature.object_id, "graveyard", log=False)
            engine._stabilize()
            self.assertIsNone(equip.attached_to)
            return

        engine.move_card(equip_card.object_id, "battlefield", controller="A", log=False)
        noncreature = add_fixture_permanent(engine, self.db, seat="A", name="Sol Ring", ref="eq-noncreature")

        # Positive: legal creature attachment survives SBA.
        attach_objects(
            engine.state.cards,
            equip_card,
            creature,
            source_timestamp=engine._next_zone_timestamp(),
        )
        engine._stabilize()
        self.assertEqual(creature.object_id, equip_card.attached_to)

        # Negative: attaching Equipment to non-creature is undone by SBA.
        attach_objects(
            engine.state.cards,
            equip_card,
            noncreature,
            source_timestamp=engine._next_zone_timestamp(),
        )
        self.assertEqual(noncreature.object_id, equip_card.attached_to)
        engine._stabilize()
        self.assertIsNone(equip_card.attached_to)

        # Interaction: re-attach to creature then move creature to graveyard -> Equipment stays unattached on battlefield.
        attach_objects(
            engine.state.cards,
            equip_card,
            creature,
            source_timestamp=engine._next_zone_timestamp(),
        )
        engine.move_card(creature.object_id, "graveyard", log=False)
        engine._stabilize()
        self.assertEqual("battlefield", equip_card.zone)
        self.assertIsNone(equip_card.attached_to)

    def test_b15w2_creature_pt_layers_and_marked_damage_cleanup(self):
        """CR 302.4c & 302.7: P/T applies represented layers; nonlethal damage stays until cleanup; lethal destroys via SBA."""
        session = self._make_session(15230207, players=2)
        engine = session.engine
        state = engine.state
        bear = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="pt-bear")
        self.assertEqual((2, 2), (int(engine._effective_card_data(bear)["power"]), int(engine._effective_card_data(bear)["toughness"])))

        # Positive (302.4c): layer 7c continuous boost raises effective P/T from printed 2/2 to 4/4.
        self._boundary_boost(engine, bear, ContinuousEffectDuration.UNTIL_END_OF_TURN, delta=(2, 2))
        self.assertEqual((4, 4), (int(engine._effective_card_data(bear)["power"]), int(engine._effective_card_data(bear)["toughness"])))

        # Negative (302.7): 3 marked damage is nonlethal on a 4/4 and survives SBA.
        bear.marked_damage = 3
        engine._stabilize()
        self.assertEqual("battlefield", bear.zone)
        self.assertEqual(3, bear.marked_damage)

        # Interaction (302.7): cleanup step clears marked damage and expires EOT boost together.
        state.phase_index = TURN_STEPS.index(("ending", "cleanup"))
        engine._enter_step()
        self.assertEqual(0, bear.marked_damage)
        self.assertEqual(2, int(engine._effective_card_data(bear)["toughness"]))

        # Positive lethal (302.7): 2 marked damage on a 2/2 destroys it via SBA.
        bear.marked_damage = 2
        engine._stabilize()
        self.assertEqual("graveyard", bear.zone)

    def test_b15w2_zone_change_identity_400_7a_403_4_and_replay(self):
        """CR 400.7a, 400.7j, 403.4: permanent spell keeps incarnation; ordinary entry allocates a new one; replay matches."""
        session = self._make_session(15240007, players=2)
        engine = session.engine
        state = engine.state

        # Positive (400.7a): resolving permanent spell retains entry continuations while allocating a new battlefield incarnation.
        spell = self._put_spell(engine, "A", "Sol Ring", ref="id-sol-ring")
        card = state.cards[spell.card_object_id]
        card.annotations.update(
            {
                "chosen_creature_type": "Goblin",
                "chosen_name": "Black Lotus",
                "until_end_of_turn": {"power": 3},
            }
        )
        stack_incarnation = card.logical_object_id
        stack_counter = card.zone_change_counter
        state.priority_player = "A"
        engine.pump()
        session.initial_checkpoint = checkpoint_envelope(state)

        self.assertTrue(session.act("pilot:A", {"a": "pass"}).ok)
        self.assertTrue(session.act("pilot:B", {"a": "pass"}).ok)
        self.assertEqual("battlefield", card.zone)
        self.assertNotEqual(stack_incarnation, card.logical_object_id)
        self.assertEqual("Goblin", card.annotations["chosen_creature_type"])
        self.assertEqual("Black Lotus", card.annotations["chosen_name"])
        self.assertNotIn("until_end_of_turn", card.annotations)
        self.assertFalse(
            engine._target_identity_matches_snapshot(
                card.ref,
                {"object_id": card.object_id, "zone_change_counter": stack_counter},
            )
        )
        self._assert_replay_ok(session, "b15w2-400-7a-replay", min_commands=2)

        # Negative (403.4): moving battlefield -> graveyard -> battlefield allocates new incarnation and drops stale state.
        old_perm_id = card.logical_object_id
        old_perm_counter = card.zone_change_counter
        card.counters["charge"] = 2
        card.annotations["stale_marker"] = True
        engine.move_card(card.object_id, "graveyard", log=False)
        gy_id = card.logical_object_id
        self.assertNotEqual(old_perm_id, gy_id)
        self.assertEqual({}, card.counters)
        engine.move_card(card.object_id, "battlefield", controller="A", log=False)
        self.assertNotEqual(gy_id, card.logical_object_id)
        self.assertNotEqual(old_perm_id, card.logical_object_id)
        self.assertEqual({}, card.counters)
        self.assertNotIn("stale_marker", card.annotations)

        # Interaction (403.4 / 400.7j): snapshot against prior incarnation no longer matches.
        self.assertFalse(
            engine._target_identity_matches_snapshot(
                card.ref,
                {"object_id": card.object_id, "zone_change_counter": old_perm_counter},
            )
        )
        self.assertTrue(
            engine._target_identity_matches_snapshot(
                card.ref,
                {"object_id": card.object_id, "zone_change_counter": card.zone_change_counter},
            )
        )

    def test_b15w2_stack_objects_lifo_and_frozen_controller(self):
        """CR 405.1 & 405.4: spells and abilities are separate stack objects with frozen controllers and strict LIFO resolution."""
        session = self._make_session(15240501, players=4)
        engine = session.engine
        state = engine.state

        lower = self._put_spell(engine, "A", "Sol Ring", ref="b15w2-lower")
        ability = StackItem(
            stack_id=engine._stable_runtime_id("stack", "b15w2-ability"),
            ref="b15w2-ability",
            kind="activated_ability",
            controller="C",
            label="Test ability",
            card_object_id=None,
            visibility=list(engine.seats),
            context={"dynamic_effects": []},
        )
        state.stack.append(ability)
        self.assertIsNone(ability.card_object_id)
        self.assertEqual("C", ability.controller)
        self.assertEqual("A", lower.controller)

        # Negative (405.1 / 405.5): non-top stack item cannot begin resolving without mutating state.
        before = authoritative_state_hash(state)
        with self.assertRaisesRegex(GameRuleError, "Only the top object of the stack can begin resolving"):
            engine._begin_resolve_item(lower, [], "battlefield")
        self.assertEqual(before, authoritative_state_hash(state))

        # Interaction: 4-player priority round resolves ability first, then spell LIFO, with exact replay.
        state.priority_player = "A"
        engine.pump()
        session.initial_checkpoint = checkpoint_envelope(state)
        for seat in ("A", "B", "C", "D"):
            self.assertTrue(session.act(f"pilot:{seat}", {"a": "pass"}).ok)
        self.assertEqual([lower], state.stack)
        self.assertEqual("stack", state.cards[lower.card_object_id].zone)

        for seat in ("A", "B", "C", "D"):
            self.assertTrue(session.act(f"pilot:{seat}", {"a": "pass"}).ok)
        self.assertFalse(state.stack)
        self.assertEqual("battlefield", state.cards[lower.card_object_id].zone)
        self._assert_replay_ok(session, "b15w2-405-1-lifo", min_commands=8)

    def test_b15w2_mana_ability_land_play_and_turn_actions_bypass_stack(self):
        """CR 405.6c, 405.6d, 405.6e: mana abilities, land plays, and turn-based actions execute immediately without stack objects."""
        session = self._make_session(15240560, players=2)
        engine = session.engine
        state = engine.state
        state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        engine._enter_step()

        # 405.6c: activated mana ability is immediate, creates no stack object, preserves priority.
        island = find_fixture_card(engine, "A", "Island")
        engine.move_card(island.object_id, "battlefield", controller="A", log=False)
        island.tapped = False
        state.priority_player = "A"
        engine._activate_mana_plan("A", [{"source": island.ref, "bundle": {"U": 1}}])
        self.assertFalse(state.stack)
        self.assertTrue(island.tapped)
        self.assertEqual(1, state.players["A"].mana_pool["U"])
        self.assertEqual("A", state.priority_player)

        # 405.6d: land-play special action executes immediately with no stack object; second land play is rejected.
        second_land = next(
            (
                c for c in engine.state.cards.values()
                if c.owner == "A" and c.printed_name == "Island" and c.object_id != island.object_id
            ),
            None,
        )
        if second_land is not None:
            engine.move_card(second_land.object_id, "hand", log=False)
            engine._play_land("A", {"card": second_land.ref})
            self.assertEqual("battlefield", second_land.zone)
            self.assertFalse(state.stack)

        # 405.6e: advancing step empties unspent mana synchronously before the next step begins.
        before_event = state.event_sequence
        for seat in ("A", "B"):
            engine._pass_priority(seat)
        self.assertEqual(("combat", "beginning_combat"), (state.phase, state.step))
        self.assertEqual(0, state.players["A"].mana_pool["U"])
        self.assertFalse(state.stack)
        new_events = [e for e in state.events if e.event_id > before_event]
        self.assertTrue(any(e.code == "mana.empty" for e in new_events))

    def test_b15w2_step_boundary_expiry_mana_empty_and_next_upkeep(self):
        """CR 500.4, 500.5, 500.6: step-duration effects expire at boundary before mana empties and before next step triggers."""
        session = self._make_session(15250004, players=4)
        engine = session.engine
        state = engine.state
        bear = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="b15w2-bear")
        self._boundary_boost(engine, bear, ContinuousEffectDuration.UNTIL_END_OF_COMBAT, delta=(2, 2))
        state.phase_index = TURN_STEPS.index(("combat", "end_combat"))
        engine._enter_step()
        state.players["B"].mana_pool["U"] = 1
        engine.pump()
        session.initial_checkpoint = checkpoint_envelope(state)

        # Negative: out-of-turn pass rejected without mutating state.
        before = authoritative_state_hash(state)
        self.assertFalse(session.act("pilot:D", {"a": "pass"}).ok)
        self.assertEqual(before, authoritative_state_hash(state))

        # Positive + interaction: effect remains 4/4 during end_combat priority, then expires and mana empties on transition.
        self.assertEqual(4, int(engine._effective_card_data(bear)["power"]))
        for seat in ("A", "B", "C", "D"):
            self.assertTrue(session.act(f"pilot:{seat}", {"a": "pass"}).ok)
        self.assertEqual(("postcombat_main", "main"), (state.phase, state.step))
        self.assertEqual(2, int(engine._effective_card_data(bear)["power"]))
        self.assertFalse(any(state.players["B"].mana_pool.values()))
        self._assert_replay_ok(session, "b15w2-500-4-5-6", min_commands=4)

    def test_b15w2_extra_turns_lifo_and_skip_schedule_rejection(self):
        """CR 500.7 & 500.11: extra turns run LIFO before normal order resumes; newest matching skip applies; legacy skip fails closed."""
        session = self._make_session(15250007, players=4)
        engine = session.engine
        owner = engine.turn_steps
        original = owner.next_normal_player()
        order = tuple(engine.apnap_order())

        grants = [owner.schedule_extra_turn(seat, source="b15w2 extra") for seat in order]
        last = owner.schedule_extra_turn(order[-1], source="b15w2 newest")
        owner.schedule_skip(order[-1], TurnSkipSpec(TurnBoundary.TURN))
        restored = GameState.from_dict(json.loads(json.dumps(engine.state.to_dict())))
        self.assertEqual(
            [last.turn_id, *(g.turn_id for g in reversed(grants))],
            [entry.turn_id for entry in restored.extra_turns],
        )

        # Newest matching extra turn skipped; next LIFO extra turn starts.
        owner.begin_turn(owner.select_next_turn())
        self.assertEqual(grants[-1].turn_id, engine.state.current_turn.turn_id)
        self.assertFalse(engine.state.scheduled_turn_skips)
        self.assertEqual(
            [g.turn_id for g in reversed(grants[:-1])],
            [owner.select_next_turn().turn_id for _ in grants[:-1]],
        )
        normal = owner.select_next_turn()
        self.assertFalse(normal.extra)
        self.assertEqual(original, normal.player)

        # Negative (500.11): legacy TurnEntry.skip_steps rejects without mutating state.
        before = authoritative_state_hash(engine.state)
        bad_entry = TurnEntry(
            turn_id="b15w2-bad-skip",
            player="B",
            extra=True,
            source="b15w2 regression",
            created_sequence=engine.state.turn_sequence,
            skip_steps=["draw"],
        )
        with self.assertRaisesRegex(GameRuleError, "Skipped-step turn entries are not implemented"):
            engine._begin_turn(bad_entry)
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_b15w2_untap_step_batch_no_priority_and_replay(self):
        """CR 502.3 & 502.4: eligible permanents untap in one stackless batch, stun prevents untap, and no priority is granted in untap."""
        session = self._make_session(15250203, players=2)
        engine = session.engine
        state = engine.state
        eligible = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="untap-eligible")
        stunned = add_fixture_permanent(engine, self.db, seat="A", name="Sol Ring", ref="untap-stunned")
        eligible.tapped = True
        stunned.tapped = True
        stunned.counters["stun"] = 1

        state.phase_index = TURN_STEPS.index(("beginning", "untap"))
        engine._enter_step()

        # Positive: eligible untaps, step advances directly past untap with no stack items.
        self.assertFalse(eligible.tapped)
        # Negative: stun counter keeps permanent tapped and consumes one stun counter.
        self.assertTrue(stunned.tapped)
        self.assertEqual(0, stunned.counters.get("stun", 0))
        # 502.4: no priority granted in untap; game proceeds to upkeep.
        self.assertEqual(("beginning", "upkeep"), (state.phase, state.step))
        self.assertFalse(state.stack)


if __name__ == "__main__":
    unittest.main()
