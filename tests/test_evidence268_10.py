"""CR 700 and 731. Observe paid choices, retained objects and committed arrivals."""

import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
import test_composition_token_card_replacement as components
import test_mutate_cast_native as mutation
import test_pawprint_modes as pawprints
import test_permanent_composition as permanents
import test_recorded_history_conditions as history
import test_spree_mode_costs as spree
from quorune import zone_trigger_processing
from quorune.devotion import current_devotion
from quorune.record import authoritative_state_hash
from quorune.zone_trigger_events import normalized_zone_trigger_events


class MutateEntryTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(mutation.MutateCastNativeTests.setUpClass.__func__)
    scene = mutation.MutateCastNativeTests.scene
    mutate = mutation.MutateCastNativeTests.mutate
    choose_merge = mutation.MutateCastNativeTests.choose_merge

    def test_normal_then_mutating_heron_differs_in_entry_and_devotion(self):
        game, root, ordinary, incoming, boundaries, *_ = self.scene(73101001)
        initial_life = game.state.players["D"].life
        initial_id = root.logical_object_id
        tenure = root.acquired_control_turn_count

        def symbols():
            return tuple(current_devotion(game.engine, "A", colors)
                         for colors in (("G",), ("U",), ("G", "U")))

        self.assertEqual((1, 0, 1), symbols())
        offer = self.action(game, "A", ordinary)
        self.assertIn("normal", [row["id"] for row in offer["cost_options"]])
        cast = {"action_id": offer["id"], "cost_option": "normal", "pay": "auto"}
        accepted = game.act("pilot:A", cast)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual([], game.state.stack[-1].targets)
        self.assertEqual((1, 0, 1), symbols())
        self.assertIsNone(self.resolve(game))
        self.assertEqual(initial_life + 1, game.state.players["D"].life)
        self.assertEqual((1, 1, 2), symbols())
        first = game.state.cards[ordinary.object_id]
        self.assertEqual("battlefield", first.zone)
        self.assertIsNone(first.permanent_composition)
        self.assertIsNone(game.state.cards[root.object_id].permanent_composition)
        stack_ref = self.mutate(game, incoming, root, boundaries=boundaries).ref
        game = self.choose_merge(game, "top", load=True)
        self.assertIsNone(self.resolve(game))
        retained = game.state.cards[root.object_id]
        self.assertEqual((initial_id, tenure, 1), (
            retained.logical_object_id, retained.acquired_control_turn_count, retained.counters["+1/+1"],
        ))
        self.assertEqual([incoming.object_id, root.object_id],
                         [part.identity.object_id for part in retained.permanent_composition.parts])
        self.assertNotIn(incoming.object_id, game.state.cards)
        self.assertNotIn(stack_ref, [item.ref for item in game.state.stack])
        self.assertEqual(initial_life + 1, game.state.players["D"].life)
        self.assertEqual(first.logical_object_id, game.state.cards[ordinary.object_id].logical_object_id)
        self.assertEqual((0, 2, 2), symbols())
        # The other player's Grizzly Bears still contributes only there.
        self.assertEqual(1, current_devotion(game.engine, "B", ("G",)))
        self.replay(game, load=True)


class ComponentArrivalTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    setUpClass = classmethod(components.CompositionTokenCardReplacementTests.setUpClass.__func__)
    tearDownClass = classmethod(components.CompositionTokenCardReplacementTests.tearDownClass.__func__)
    assert_closed = components.CompositionTokenCardReplacementTests.assert_closed
    journey = components.CompositionTokenCardReplacementTests.journey

    def test_voidwalker_routes_token_before_cessation_only_under_card_top(self):
        # Both outcomes end with the token outside. Inspect immutable events at
        # the actual dispatch boundary, including any emitted by verified replay.
        for card_top in (False, True):
            with self.subTest(card_top=card_top):
                original = zone_trigger_processing.dispatch_zone_change_occurrence
                with patch.object(zone_trigger_processing, "dispatch_zone_change_occurrence",
                                  wraps=original) as publish:
                    self.journey(card_on_top=card_top, seed=73103050 + int(card_top))
                batches = [(call.args[1], call.kwargs["composition_departures"])
                           for call in publish.call_args_list if call.kwargs.get("composition_departures")]
                self.assertTrue(batches)
                for permanent, arrivals in batches:
                    self.assertTrue(permanent.composition.permanent_departure)
                    self.assertIs(permanent.token, not card_top)
                    route = "exile" if card_top else "graveyard"
                    self.assertEqual(route, permanent.destination)
                    self.assertEqual(2, len(arrivals))
                    token, = (part for part in arrivals if part.token)
                    card, = (part for part in arrivals if not part.token)
                    self.assertEqual((route, "exile"), (token.destination, card.destination))
                    self.assertEqual("MIXED_PHYSICAL_CARD", card.card_ref)
                    self.assertEqual(permanent.object_id, token.object_id)
                    self.assertNotEqual(card.object_id, token.object_id)
                    for part in arrivals:
                        self.assertTrue(part.composition.physical_arrival)
                        self.assertEqual(permanent.composition.parent, part.composition.parent)
                    events = [event.kind for fact in (permanent, *arrivals)
                              for event in normalized_zone_trigger_events(fact)]
                    self.assertEqual(1, events.count("permanent.leave"))
                    self.assertEqual(int(not card_top), events.count("creature.dies"))


class PaidSpreeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    setUpClass = classmethod(spree.TieredModeCostNativeTests.setUpClass.__func__)
    tearDownClass = classmethod(spree.TieredModeCostNativeTests.tearDownClass.__func__)
    session = spree.TieredModeCostNativeTests.session
    add = spree.TieredModeCostNativeTests.add
    prepare = spree.TieredModeCostNativeTests.prepare
    checkpoint = spree.TieredModeCostNativeTests.checkpoint
    assert_closed = spree.TieredModeCostNativeTests.assert_closed
    action = spree.TieredModeCostNativeTests.action
    reject = spree.TieredModeCostNativeTests.reject
    cast = spree.TieredModeCostNativeTests.cast
    resolve = spree.TieredModeCostNativeTests.resolve
    replay = spree.TieredModeCostNativeTests.replay

    def test_omniscience_waives_only_raid_base_and_requires_every_selected_target(self):
        for count in (1, 2):
            with self.subTest(count=count):
                game = self.session(70002080 + count)
                source = self.add(game.engine, "Requisition Raid", zone="hand")
                grant = self.add(game.engine, "Omniscience")
                artifact = self.add(game.engine, "Generic Spree Artifact", seat="B")
                enchantment = self.add(game.engine, "Generic Spree Enchantment", seat="C")
                for card in (source, grant):
                    self.assert_closed(game, card)
                self.prepare(game, mana={"C": 2})
                self.checkpoint(game)
                offer = self.action(game, source)
                modes = ["mode_1", "mode_2"][:count]
                quote, = (row for row in offer["cost_options"]
                          if row["id"].startswith("battlefield-alternative:")
                          and row["target_schema"]["legal_modes"] == modes)
                self.assertEqual({"GENERIC": count},
                                 {k: v for k, v in quote["requirements"].items() if v})
                targets = [artifact.ref, enchantment.ref][:count]
                args = {"modes": modes, "cost_option": quote["id"], "pay": "manual"}
                self.reject(game, offer["id"], **args, targets=targets, payment={} if count == 1 else {"C": 1})
                wrong = [artifact.ref, enchantment.ref] if count == 1 else [artifact.ref]
                self.reject(game, offer["id"], **args, targets=wrong, payment={"C": count})
                self.cast(game, source, **args, targets=targets, payment={"C": count})
                self.assertEqual(2 - count, sum(game.state.players["A"].mana_pool.values()))
                game = self.replay(game, load=True)
                self.assertEqual((modes, targets), (game.state.stack[-1].modes, game.state.stack[-1].targets))
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[artifact.object_id].zone)
                self.assertEqual("graveyard" if count == 2 else "battlefield",
                                 game.state.cards[enchantment.object_id].zone)
                self.replay(game, load=True)


class CopiedModeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(pawprints.PawprintModeTests.setUpClass.__func__)
    scene = pawprints.PawprintModeTests.scene
    option = pawprints.PawprintModeTests.option
    accept = pawprints.PawprintModeTests.accept
    reject = pawprints.PawprintModeTests.reject

    def test_copy_cannot_exchange_repeated_rabbits_for_another_exile(self):
        game, source, left, right, *_ = self.scene(70002070)
        copier = self.add(game.engine, "Reverberate", seat="B", zone="hand")
        self.assert_closed(game, copier)
        game.state.players["B"].mana_pool["R"] = 2
        self.prepare(game, mana={"C": 3, "W": 2})
        self.checkpoint(game)
        offer = self.action(game, "A", source)
        modes = ["mode_1", "mode_1_repeat_2", "mode_2"]
        price = self.option(offer, *modes)
        command = {"action_id": offer["id"], "cost_option": price["id"], "pay": "auto",
                   "modes": modes, "targets": [left.ref]}
        self.reject(game, "A", {**command, "targets": []})
        self.accept(game, "A", command)
        original_ref = game.state.stack[-1].ref
        self.cast_for(game, "B", copier, [original_ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        self.assertEqual(["pilot:B"], list(game.pending_principals()))
        # The same budget buys two exiles when casting. Only the original
        # single exile can be retargeted on this copy.
        self.option(offer, "mode_2", "mode_2_repeat_2")
        self.reject(game, "B", {"action_id": "choose", "targets": [left.ref, right.ref]})
        self.reject(game, "B", {"action_id": "choose", "modes": ["mode_2", "mode_2_repeat_2"],
                                "targets": [left.ref, right.ref]})
        self.accept(game, "B", {"action_id": "choose", "targets": [right.ref]})
        copied = game.state.stack[-1]
        self.assertEqual(("spell_copy", "B", modes, [right.ref]),
                         (copied.kind, copied.controller, copied.modes, copied.targets))
        original = next(item for item in game.state.stack if item.ref == original_ref)
        self.assertEqual((modes, [left.ref]), (original.modes, original.targets))
        self.assertIsNone(self.resolve(game))
        self.assertCountEqual(["A", "A", "B", "B"], [
            card.controller for card in game.state.cards.values()
            if card.zone == "battlefield" and card.is_token and card.printed_name == "Rabbit Token"
        ])
        for target in (left, right):
            self.assertEqual("exile", game.state.cards[target.object_id].zone)
        self.replay(game, load=True)


class SacrificeHistoryTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(history.RecordedHistoryConditionNativeTests.setUpClass.__func__)

    def test_rites_sacrifice_only_dies_on_actual_graveyard_arrival(self):
        for replaced in (False, True):
            with self.subTest(replaced=replaced):
                game = self.session(70004000 + int(replaced))
                victim = self.add(game.engine, "Gingerbrute")
                spell = self.add(game.engine, "Village Rites", zone="hand")
                if replaced:
                    self.add(game.engine, "Dauthi Voidwalker", seat="C")
                self.prepare(game, mana={"B": 1})
                self.checkpoint(game)
                old_id = victim.logical_object_id
                command = {"action_id": self.action(game, "A", spell)["id"],
                           "sacrifice_cards": [victim.ref], "pay": "auto"}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:C", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                game = self.replay(game, load=True)
                moved = game.state.cards[victim.object_id]
                self.assertEqual("exile" if replaced else "graveyard", moved.zone)
                self.assertNotEqual(old_id, moved.logical_object_id)
                events = game.state.turn_history.events
                self.assertEqual([old_id], [event.object_incarnation for event in events
                                            if event.kind == "artifact_subtype_sacrificed"])
                self.assertEqual([] if replaced else [("A", old_id)], [
                    (event.actor, event.object_incarnation) for event in events if event.kind == "creature_died"
                ])
                self.assertIsNone(self.resolve(game))
                self.replay(game, load=True)


class PhysicalFaceTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    setUpClass = classmethod(permanents.CompositionCaptureNativeTests.setUpClass.__func__)
    tearDownClass = classmethod(permanents.CompositionCaptureNativeTests.tearDownClass.__func__)

    def test_back_faces_still_veto_face_down_without_invalidating_reverse_transform(self):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.rules.composition_faces import prepare_composition_transform
        from quorune.zone_transitions import ZoneTransitionOwner

        game, root, _ = permanents.CompositionCaptureNativeTests.physical_face_fixture(self)
        owner = ZoneTransitionOwner(game.engine)
        identity = ContinuousObjectIdentity(root.object_id, root.logical_object_id)
        initial = root.permanent_composition
        forward = prepare_composition_transform(game.engine, identity, expected_transform_count=0)
        back = owner.commit_composition_transform(forward)
        self.assertEqual(initial.parts[0], back.parts[0])
        self.assertEqual(["Stonewing Antagonizer", "Ulvenwald Abomination"],
                         [p.card_state["active_face"] for p in back.parts[1:]])
        reverse = prepare_composition_transform(game.engine, identity, expected_transform_count=1)
        self.assertIsNotNone(reverse)
        values = game.engine._copyable_characteristics(root)
        before = authoritative_state_hash(game.state)
        self.assertFalse(owner.turn_face_down(root))
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(back, root.permanent_composition)
        self.assertEqual(values, game.engine._copyable_characteristics(root))
        self.assertFalse(root.face_down)
        restored = owner.commit_composition_transform(reverse)
        self.assertEqual(["Thraben Gargoyle", "Ulvenwald Captive"],
                         [p.card_state["active_face"] for p in restored.parts[1:]])
        self.assertEqual(initial.parts[0], restored.parts[0])
        self.assertEqual(initial.topology, restored.topology)
        self.assertEqual(initial.merges, restored.merges)
        self.assertEqual((None, 2, identity.logical_object_id),
                         (root.active_face, root.transform_count, root.logical_object_id))
