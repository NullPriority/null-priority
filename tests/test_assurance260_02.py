"""CR 301.5b, 602.5c and 605.4a at activation boundaries."""
from copy import deepcopy
import unittest
from unittest.mock import patch

import test_priced_equip as prices
import test_fixed_mana_abilities as mana
from quorune.abilities import ActivatedAbility
from quorune.activation_usage import (
    ActivationLimit, ActivationUsageError, activation_usage_verdict, commit_activation_usage,
)
from quorune.model import CardInstance
from quorune.rules.activation.query import bind_donor_activation_catalog


class ActivationBoundaries(unittest.TestCase):
    def fixture(self, cls):
        cls.setUpClass()
        self.addCleanup(cls.tearDownClass)
        return cls()

    def test_plate_enters_loose_and_equip_checks_control_at_both_ends(self):
        f = self.fixture(prices.PricedEquipNativeTests)
        for regain in (False, True):
            with self.subTest(regain=regain):
                extra = []

                def populate(s, source, body):
                    extra.append(f.add(s.engine, "Grizzly Bears", ref="next-bearer"))
                    extra.append(f.add(s.engine, "Grizzly Bears", ref="foreign-bearer", seat="B"))

                s, plate, first, private = f.scene(
                    "Plate Armor", zone="hand", mana={"C": 10, "W": 1}, before=populate)
                second, foreign = extra
                f.cast(s, "A", plate)
                self.assertEqual(["spell"], [item.kind for item in s.state.stack])
                self.assertIsNone(f.resolve(s))
                plate = s.state.cards[plate.object_id]
                self.assertEqual("battlefield", plate.zone)
                self.assertIsNone(plate.attached_to)
                _, offer = f.equip_offer(s, plate)
                f.reject(s, "A", {"action_id": offer["id"], "targets": [foreign.ref], "pay": "auto"})
                f.equip(s, plate, first)
                self.assertIsNone(f.resolve(s))
                self.assertEqual(first.object_id, s.state.cards[plate.object_id].attached_to)
                f.equip(s, plate, second)
                self.assertEqual(1, len(s.state.stack))
                s.engine.change_control(second.object_id, "B", reason="borrow during equip")
                self.assertEqual("B", s.state.cards[second.object_id].controller)
                if regain:
                    s.engine.change_control(second.object_id, "A", reason="return before resolution")
                # The direct fixture intervention is outside the command log.
                f.checkpoint(s)
                self.assertIsNone(f.resolve(s))
                expected = second if regain else first
                self.assertEqual(expected.object_id, s.state.cards[plate.object_id].attached_to)
                f.finish(s, private)
                s.engine.change_control(expected.object_id, "C", reason="borrow after equip")
                self.assertEqual("C", s.state.cards[expected.object_id].controller)
                self.assertEqual(expected.object_id, s.state.cards[plate.object_id].attached_to)

    def test_two_identical_donors_consume_independent_allowances(self):
        recipient = CardInstance("r", "R", "oracle-r", "Recipient", "A", "A", "battlefield")
        donors = [CardInstance(key, key.upper(), "oracle-d", "Donor", "A", "A", "battlefield")
                  for key in ("d1", "d2")]
        printed = ActivatedAbility(
            "draw", 1, "{1}: Draw a card. Activate only once each turn.", "{1}",
            "Draw a card.", ("battlefield",), {"GENERIC": 1},
            activation_limit=ActivationLimit.ONCE_PER_TURN)

        def acquire(donor, index):
            bound, = bind_donor_activation_catalog(
                donor, ((printed, "semantic"),), binding_identity=recipient.logical_object_id,
                ability_prefix="grant", first_line_index=index)
            self.assertEqual(ActivationLimit.ONCE_PER_TURN, bound.activation_limit)
            return dict(ability_id=bound.ability_id, limit=bound.activation_limit, turn_sequence=9)

        left, right = (acquire(card, i) for i, card in enumerate(donors, 2))
        for used, other in ((left, right), (right, left)):
            card = deepcopy(recipient)
            commit_activation_usage(card, **used)
            snapshot = deepcopy(card.annotations)
            with self.assertRaises(ActivationUsageError):
                commit_activation_usage(card, **used)
            self.assertEqual(snapshot, card.annotations)
            self.assertTrue(activation_usage_verdict(card, **other).available)
            commit_activation_usage(card, **other)
            for donor in reversed(donors):
                current = acquire(donor, 8)
                self.assertFalse(activation_usage_verdict(card, **current).available)
                self.assertTrue(activation_usage_verdict(
                    card, **dict(current, turn_sequence=10)).available)
            returned = deepcopy(donors[0])
            returned.zone_change_counter += 1
            fresh = acquire(returned, 2)
            self.assertTrue(activation_usage_verdict(card, **fresh).available)
            commit_activation_usage(card, **fresh)
            self.assertFalse(activation_usage_verdict(card, **right).available)

    def test_no_priority_before_wild_growth_bonus_with_spell_pending(self):
        f = self.fixture(mana.FixedTriggeredManaRuntimeTests)
        for enchanted in (False, True):
            with self.subTest(enchanted=enchanted):
                s = f.session(6054260)
                island = f.add(s.engine, "Island")
                mountain = f.add(s.engine, "Mountain")
                bolt = f.add(s.engine, "Lightning Bolt", zone="hand")
                aura = f.add(s.engine, "Wild Growth", seat="B")
                f.attach(s, aura, island if enchanted else mountain)
                f.ready(s, island)
                f.checkpoint(s)
                cast = next(a for a in f.actions(s) if a.get("card") == bolt.ref)
                result = s.act("pilot:A", {"action_id": cast["id"], "targets": ["C"], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(["spell"], [item.kind for item in s.state.stack])
                prior = sum(e.code == "mana.triggered" for e in s.state.events)
                self.assertEqual(int(not enchanted), prior)
                owner = type(s.engine.turn_priority)
                issue = owner.issue_priority
                windows = []

                def observe(self_owner, seat, *args, **kwargs):
                    if seat is not None and s.state.cards[island.object_id].tapped:
                        windows.append((tuple(item.kind for item in s.state.stack),
                                        sum(e.code == "mana.triggered" for e in s.state.events)))
                    return issue(self_owner, seat, *args, **kwargs)

                with patch.object(owner, "issue_priority", observe):
                    f.activate(s, island, mana_output={"U": 1})
                self.assertTrue(windows)
                self.assertEqual({(("spell",), 1)}, set(windows))
                self.assertEqual((1, 1), tuple(s.state.players["A"].mana_pool[c] for c in "UG"))
                self.assertFalse(s.state.pending_trigger_batches)
                self.assertEqual(["spell"], [item.kind for item in s.state.stack])
                f.replay(s, load=True)
