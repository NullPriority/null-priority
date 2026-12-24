import random
import unittest
from dataclasses import replace
from unittest.mock import patch

from common import DB_PATH
from quorune.carddb import CardDatabase
from quorune.model import DecisionGroup, GameConfig, GameState, PlayerState, StackItem
from quorune.schemes import Function, SchemeEngine, SchemeText
from quorune.turn_step_owner import TURN_STEPS
from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup


BLANK = SchemeText(False, ())
MOTION = SchemeText(False, ((Function.MOTION, "first"),))
ONGOING = SchemeText(True, (
    (Function.STATIC, "mod"), (Function.ACTIVATED, "act"),
    (Function.MOTION, "second"),
))


def table(*texts, rumble=False, omit=False):
    def deck(owner):
        return tuple(Card(f"secret-{owner}-{i}", f"{owner} Scheme {i}", Kind.SCHEME, True)
                     for i in range(20))

    names = "ABCD"
    seats = tuple(Seat(n, deck(n) if rumble or n == "A" else ()) for n in names)
    role = None if rumble else "A"
    profile = Profile.RUMBLE if rumble else Profile.ARCHENEMY
    plan = VariantSetup.resolve(profile, seats, 41, archenemy=role)
    catalog = {card.uid: BLANK for z in plan.command for card in z.deck}
    for zone in plan.command:
        for card, text in zip(zone.deck, texts):
            catalog[card.uid] = text
    if omit:
        catalog.popitem()
    state = GameState(
        "scheme-test", GameConfig(format_name=profile.value, archenemy_seat=role, seed=41),
        {seat: PlayerState(seat, seat) for seat in names}, {}, {}, {},
        list(plan.turn_order), None, None, active_player="A", turn_sequence=1,
    )
    return SchemeEngine(CardDatabase(DB_PATH), state, plan=plan, catalog=catalog)


def main(host, seat="A", phase="precombat_main"):
    host.state.active_player = seat
    host.state.phase_index = TURN_STEPS.index((phase, "main"))
    # Inspect the actual APNAP queue immediately before priority is granted.
    with patch.object(host, "_grant_priority") as grant:
        host.turn_steps.enter_step()
        grant.assert_called_once_with(seat)


class SchemeTests(unittest.TestCase):
    def test_step_motion_replay_and_views(self):
        def play():
            host = table(MOTION)
            plan = host.schemes.plan
            main(host, "B")
            main(host, phase="postcombat_main")
            self.assertEqual(host.schemes.plan, plan)
            self.assertEqual(host.state.pending_trigger_batches, [])
            main(host)
            zone = host.schemes.plan.command[0]
            top, *rest = plan.command[0].deck
            self.assertEqual(zone.placed, (top,))
            self.assertEqual(zone.deck, tuple(rest))
            self.assertFalse(host.state.stack)
            self.assertFalse(host.state.cards)
            batch, = host.state.pending_trigger_batches
            trigger, = batch.items
            self.assertEqual((trigger.controller, trigger.source_ability_id), ("A", "first"))
            self.assertEqual(trigger.source_object_id, host.schemes.exposed[0].source)
            self.assertNotIn("secret-", repr(batch.to_dict()))
            for seat in (None, *host.seats):
                view = host.scheme_view(seat)
                self.assertEqual(view["command"][0]["sources"], (trigger.source_object_id,))
                self.assertNotIn("secret-", repr(view))
                self.assertEqual(view["command"][0]["placed"], (top.english_name,))
                self.assertEqual(view["command"][0]["deck_size"], 19)
            return host.schemes, batch.to_dict()

        self.assertEqual(play(), play())

    def test_other_pending_and_stacked_scheme_delay_return(self):
        host = table(BLANK, ONGOING)
        original = host.schemes.plan.command[0].deck
        main(host)
        ordinary, = host.schemes.exposed
        with self.assertRaises(ValueError):
            host.abandon_scheme(ordinary.source)
        # An effect exposes another card before priority.
        host.set_scheme_in_motion("A")
        ongoing = host.schemes.exposed[-1]
        self.assertEqual(host.scheme_abilities(Function.STATIC), ((ongoing.source, "A", "mod"),))
        self.assertTrue(host.activation_candidate("A", ongoing.source, "act"))
        self.assertFalse(host.activation_candidate("B", ongoing.source, "act"))
        host.abandon_scheme(ongoing.source)
        for kind in Function:
            self.assertFalse(host.scheme_abilities(kind))
        with self.assertRaises(ValueError):
            host.abandon_scheme(ongoing.source)
        host._stabilize()
        self.assertEqual(host.schemes.exposed, (ordinary,))
        self.assertEqual(host.state.stack[-1].source_object_id, ongoing.source)
        host._stabilize()
        self.assertEqual(host.schemes.exposed, (ordinary,))
        host.state.stack.pop()
        host.state.stack.append(StackItem("unrelated", "S9", "triggered_ability", "C", "other"))
        host._stabilize()
        self.assertFalse(host.schemes.exposed)
        self.assertEqual(host.schemes.plan.command[0].deck, original[2:] + (original[1], original[0]))

    def test_extra_main_and_ongoing_persistence(self):
        host = table(ONGOING, BLANK)
        original = host.schemes.plan.command[0].deck
        for kind in Function:
            self.assertFalse(host.scheme_abilities(kind))
        main(host)
        host._stabilize()
        host.state.stack.pop()
        host._stabilize()
        face, = host.schemes.exposed
        main(host)
        self.assertEqual(len(host.schemes.exposed), 2)
        self.assertFalse(host.state.pending_trigger_batches)
        host._stabilize()
        self.assertEqual(host.schemes.exposed, (face,))
        host.abandon_scheme(face.source)
        self.assertEqual(host.schemes.plan.command[0].deck, original[2:] + (original[1], original[0]))

    def test_rumble_control_and_cross_owner_delay(self):
        host = table(MOTION, rumble=True)
        before = host.schemes.plan.command
        main(host, "D")
        host.set_scheme_in_motion("B")
        self.assertEqual(tuple(f.controller for f in host.schemes.exposed), ("D", "B"))
        self.assertEqual([i.controller for i in host.state.pending_trigger_batches[0].items], ["D", "B"])
        host._stabilize()
        host.state.stack.pop()
        host._stabilize()
        self.assertEqual(len(host.schemes.exposed), 2)
        host.state.stack.pop()
        host._stabilize()
        for old, new in zip(before, host.schemes.plan.command, strict=True):
            deck = old.deck
            self.assertEqual(new.deck, deck[1:] + deck[:1] if old.owner in "DB" else deck)

    def test_other_motion_observer_follows_own_controller(self):
        observer = SchemeText(True, ((Function.OTHER_MOTION, "watch"),))
        host = table(observer, BLANK, rumble=True)
        # table() assigns texts to every seat; keep D's top scheme blank so
        # only C holds an OTHER_MOTION observer.
        d_zone = next(z for z in host.schemes.plan.command if z.owner == "D")
        host._texts[d_zone.deck[0].uid] = BLANK
        main(host, "C")
        self.assertFalse(host.state.pending_trigger_batches)
        watcher, = host.schemes.exposed
        main(host, "D")
        batch, = host.state.pending_trigger_batches
        trigger, = batch.items
        self.assertEqual((trigger.controller, trigger.source_object_id), ("C", watcher.source))
        self.assertEqual(trigger.to_dict()["context"]["subject"], host.schemes.exposed[-1].source)
        host.abandon_scheme(watcher.source)
        self.assertFalse(host.scheme_abilities(Function.OTHER_MOTION))
        self.assertNotIn(watcher.source, repr(host.scheme_view()))
        host._stabilize()
        self.assertEqual(host.state.stack.pop().controller, "C")
        main(host, "D")
        self.assertFalse(host.state.pending_trigger_batches)

    def test_activated_stack_item_does_not_hold_ordinary_scheme(self):
        host = table(SchemeText(False, ((Function.ACTIVATED, "test"),)))
        main(host)
        face, = host.schemes.exposed
        self.assertTrue(host.activation_candidate("A", face.source, "test"))
        host.state.stack.append(StackItem("activation", "S2", "activated_ability", "A",
                                         "test", source_object_id=face.source))
        host._stabilize()
        self.assertFalse(host.activation_candidate("A", face.source, "test"))
        self.assertEqual(host.state.stack[-1].source_object_id, face.source)

    def test_ambiguous_bottom_order_fails_closed(self):
        host = table(BLANK, BLANK)
        main(host)
        host.set_scheme_in_motion("A")
        before = host.schemes
        self.assertTrue(host._stabilize())
        self.assertEqual(host.state.pending_decision.kind, "scheme.bottom")
        cap = host.permissions.capability_for("pilot:A")
        with self.assertRaises(ValueError):
            host.submit(token=cap.token, principal=cap.principal, action="order", payload={"order": []})
        self.assertEqual(host.schemes, before)

    def test_no_top_and_new_exposure_after_abandonment(self):
        host = table(*(SchemeText(True, ()) for _ in range(20)))
        for _ in range(20):
            main(host)
        before = host.schemes
        main(host)
        self.assertEqual(host.schemes, before)
        retired = before.exposed[0]
        host.abandon_scheme(retired.source)
        main(host)
        fresh = host.schemes.exposed[-1]
        self.assertEqual(fresh.uid, retired.uid)
        self.assertNotEqual(fresh.source, retired.source)
        with self.assertRaises(ValueError):
            host.abandon_scheme(retired.source)
        self.assertNotIn(retired.source, repr(host.scheme_view("A")))

    def test_pending_decision_and_stale_callback(self):
        host = table(MOTION)
        host.state.phase = "precombat_main"
        host.state.step = "main"
        host.state.pending_decision = DecisionGroup("D7", "priority", "pilot", ["A"], ["pass"])
        original = host.schemes, host.state.to_dict()
        with self.assertRaisesRegex(ValueError, "Unfinished"):
            host._enter_step(phase="precombat_main", step="main", active="A")
        self.assertEqual((host.schemes, host.state.to_dict()), original)
        host.state.active_player = "B"
        with self.assertRaisesRegex(ValueError, "Stale"):
            host._enter_step(phase="precombat_main", step="main", active="A")
        self.assertEqual(host.schemes, original[0])

    def test_cannot_reassign_physical_ownership_or_exposure(self):
        host = table(MOTION, rumble=True)
        main(host)
        before = host.schemes
        face, = before.exposed
        with self.assertRaisesRegex(ValueError, "membership"):
            with host.transaction():
                host.schemes = replace(before, exposed=(replace(face, controller="C"),))
        self.assertEqual(host.schemes, before)
        a, b, *_ = before.plan.command
        with self.assertRaisesRegex(ValueError, "membership"):
            with host.transaction():
                changed = replace(
                    before.plan,
                    command=(replace(a, deck=b.deck), replace(b, deck=a.deck), *before.plan.command[2:]),
                )
                host.schemes = replace(before, plan=changed)
        self.assertEqual(host.schemes, before)

    def test_rejects_non_villain_without_spending_source_id(self):
        host = table(MOTION)
        before = host.schemes, host.state.to_dict()
        with self.assertRaises(ValueError):
            host.set_scheme_in_motion("D")
        self.assertEqual((host.schemes, host.state.to_dict()), before)

    def test_missing_text_and_rollback_after_enqueue(self):
        with self.assertRaises(ValueError):
            table(omit=True)
        host = table(MOTION, ONGOING)
        main(host)
        before = host.schemes, host.state.to_dict(), random.getstate()
        with self.assertRaisesRegex(RuntimeError, "late"):
            with host.transaction():
                with patch.object(host, "_grant_priority", side_effect=RuntimeError("late")):
                    host.turn_steps.enter_step()
        self.assertEqual((host.schemes, host.state.to_dict(), random.getstate()), before)
        with self.assertRaises(ValueError):
            host.save("unsupported")
