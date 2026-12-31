"""November CR 701.50, 701.54, 701.57 and 701.58 native boundary regressions."""

import scenario_protocol_fixture as scenario
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.manifest import is_cloaked
from quorune.record import authoritative_state_hash
from quorune.ring_model import RingObjectIdentity
from quorune.ring_state import (
    commit_ring_bearer_choice, current_ring_rule_views, current_ring_state, prepare_ring_temptation,
)
from quorune.ring_triggers import RingCombatOccurrence, RingTriggerKind, ring_trigger_specs
from quorune.rules.morph_actions import build_turn_face_up_offers
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database
from tests.engine_card_fixture_support import bind_witness_methods
import test_fixed_controller_effect_sequences as _connive_mod
import test_ring_emblem_effects as _bearer_mod
import test_discover_rules as _discover_mod
import test_bound_effect_programs as _discover_actions_mod
import test_cloak_library_entry as _cloak_mod
import test_ring_native_actions as _temptation_mod


def occurrences(dispatch, kind):
    return [call.args[1] for call in dispatch.call_args_list if call.args and call.args[0] == kind]


@bind_witness_methods(_connive_mod.FixedConniveRuntimeTests, "session", "add", "ready", "checkpoint", "replay", "resolve")
class ConniveBoundaryTests(unittest.TestCase):

    setUpClass = classmethod(_connive_mod.FixedConniveRuntimeTests.setUpClass.__func__)
    tearDownClass = classmethod(_connive_mod.FixedConniveRuntimeTests.tearDownClass.__func__)

    def activate(self, game, source, mana):
        action = self.ready(game, source, {"C": mana})
        self.checkpoint(game)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})

    def test_three_new_lands_are_available_together_before_any_discard(self):
        game = self.session(2681401)
        engine = game.engine
        source = self.add(engine, "Generic Connive Three")
        lands = [self.add(engine, "Generic Bound Plains", zone="library", ref=f"new-land-{i}") for i in range(3)]
        hand = set(game.state.players["A"].zones["hand"])
        self.activate(game, source, 1)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(hand | {card.object_id for card in lands}, set(game.state.players["A"].zones["hand"]))
        self.assertFalse(any(event.code == "connive.complete" for event in game.state.events))
        for seat in "BCD":
            packet = str(game.packet("pilot:" + seat, full=True))
            for card in lands:
                self.assertNotIn(card.ref, packet)
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "cards": [card.ref for card in lands]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(hand, set(game.state.players["A"].zones["hand"]))
        self.assertEqual(["graveyard"] * 3, [game.state.cards[card.object_id].zone for card in lands])
        self.assertEqual({}, game.state.cards[source.object_id].counters)
        event, = [event for event in game.state.events if event.code == "connive.complete"]
        self.assertEqual((3, 0), (event.details["count"], event.details["nonlands_discarded"]))
        self.replay(game)

    def test_only_positive_count_dispatches_when_draw_and_discard_are_impossible(self):
        for index, (name, cost) in enumerate((("Generic Connive Zero", 1), ("Hypnotic Grifter", 3))):
            with self.subTest(name=name):
                game = self.session(2681402 + index)
                engine = game.engine
                source = self.add(engine, name)
                identity = source.logical_object_id
                for zone in ("library", "hand"):
                    for oid in tuple(game.state.players["A"].zones[zone]):
                        engine.move_card(oid, "outside", log=False, semantic_events=False)
                self.activate(game, source, cost)
                game = self.replay(game, load=True)
                engine = game.engine
                with patch.object(engine, "_dispatch_semantic_event", wraps=engine._dispatch_semantic_event) as sent:
                    self.assertIsNone(self.resolve(game))
                facts = occurrences(sent, "permanent.connives")
                self.assertEqual(index, len(facts))
                self.assertEqual(index, sum(event.code == "card.draw.empty" for event in game.state.events))
                self.assertEqual(index, sum(event.code == "connive.complete" for event in game.state.events))
                if index:
                    self.assertEqual(("A", identity, 1, 0), tuple(facts[0][key] for key in (
                        "player", "conniver_logical_object_id", "count", "nonlands_discarded",
                    )))
                self.replay(game)


@bind_witness_methods(_bearer_mod.RingEmblemEngineAdapterTests, "engine", "token")
class BearerBoundaryTests(unittest.TestCase):

    setUpClass = classmethod(_bearer_mod.RingEmblemEngineAdapterTests.setUpClass.__func__)
    tearDownClass = classmethod(_bearer_mod.RingEmblemEngineAdapterTests.tearDownClass.__func__)

    def test_only_current_bearer_can_trigger_even_when_bearer_and_copy_match(self):
        engine = self.engine(2681404)
        original = self.token(engine, "A", 2)

        def choose(card):
            plan = prepare_ring_temptation(engine, player="A", reason="Select Ring-bearer")
            commit_ring_bearer_choice(engine, plan, card.ref)

        def attack_count(card):
            identity = RingObjectIdentity(card.object_id, card.ref, card.logical_object_id)
            event = RingCombatOccurrence(RingTriggerKind.ATTACK, identity, card.controller)
            return len(ring_trigger_specs(current_ring_rule_views(engine), event))

        choose(original)
        self.assertEqual(0, attack_count(original))
        choose(original)
        ref, = engine.create_token("A", name="Copy", copy_of=original.ref)
        copy = next(card for card in engine.state.cards.values() if card.ref == ref)
        self.assertEqual(2, engine._numeric_stat(copy.object_id, "power"))
        self.assertEqual((1, 0), (attack_count(original), attack_count(copy)))
        choose(copy)
        self.assertEqual((0, 1), (attack_count(original), attack_count(copy)))
        engine.change_control(copy.object_id, "B", reason="Transfer bearer")
        self.assertIsNone(current_ring_state(engine, "A").bearer)
        self.assertEqual(0, attack_count(copy))
        engine.change_control(copy.object_id, "A", reason="Return bearer")
        self.assertEqual((0, 0), (attack_count(original), attack_count(copy)))


@bind_witness_methods(_discover_mod.DiscoverNativeTests, "closed")
@bind_witness_methods(_discover_actions_mod.BoundEffectProgramRuntimeTests, "session", "add", "ready", "checkpoint", "resolve", "replay")
class DiscoverBoundaryTests(unittest.TestCase):

    setUpClass = classmethod(_discover_mod.DiscoverNativeTests.setUpClass.__func__)
    tearDownClass = classmethod(_discover_mod.DiscoverNativeTests.tearDownClass.__func__)
    register_fixture_cards_on_add = True

    def begin(self, seed, top_first, *, exhaust=False):
        game = self.session(seed)
        engine = game.engine
        if exhaust:
            for oid in tuple(game.state.players["A"].zones["library"]):
                engine.move_card(oid, "outside", log=False)
        cards = [self.add(engine, name, zone="library", ref=f"scan-{i}")
                 for i, name in reversed(list(enumerate(top_first)))]
        target = self.add(engine, "Generic Bound Body", seat="B")
        spell = self.add(engine, "Daring Discovery", zone="hand")
        self.closed(spell)
        action = self.ready(game, spell, {"R": 1, "C": 4})
        self.checkpoint(game)
        accepted = game.act("pilot:A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        return game, cards[::-1]

    def test_dispatch_waits_for_cast_or_hand_and_bottom_batch(self):
        for choice, destination in (("cast", "stack"), ("decline", "hand")):
            with self.subTest(choice=choice):
                game, (land, large, hit, untouched) = self.begin(
                    2681405, ("Forest", "Trumpeting Carnosaur", "Hill Giant", "Generic Bound Growth"),
                )
                engine = game.engine
                with patch.object(engine, "_dispatch_semantic_event", wraps=engine._dispatch_semantic_event) as sent:
                    self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.assertEqual([], occurrences(sent, "player.discovered"))
                game = self.replay(game, load=True)
                engine = game.engine
                dispatch = engine._dispatch_semantic_event
                snapshots = []

                def observe(event, context, **kwargs):
                    if event == "player.discovered":
                        library = game.state.players["A"].zones["library"]
                        snapshots.append((context["discovered_card"], context["bottom_count"],
                                          game.state.cards[hit.object_id].zone, set(library[:2]), library[-1]))
                    return dispatch(event, context, **kwargs)

                with patch.object(engine, "_dispatch_semantic_event", side_effect=observe):
                    result = game.act("pilot:A", {"action_id": "choose", "choice": choice})
                    self.assertTrue(result.ok, result.summary)
                self.assertEqual([(hit.ref, 2, destination, {land.object_id, large.object_id}, untouched.object_id)],
                                 snapshots)
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                self.replay(game)

    def test_empty_and_over_limit_exhaustion_dispatch_once_without_discovered_card(self):
        for cards in ((), ("Forest", "Trumpeting Carnosaur")):
            with self.subTest(cards=cards):
                game, scanned = self.begin(2681406, cards, exhaust=True)
                engine = game.engine
                with patch.object(engine, "_dispatch_semantic_event", wraps=engine._dispatch_semantic_event) as sent:
                    self.assertIsNone(self.resolve(game))
                facts, = occurrences(sent, "player.discovered")
                self.assertEqual(("A", None, len(cards), len(cards)), tuple(facts[key] for key in (
                    "player", "discovered_card", "bottom_count", "exiled_count",
                )))
                self.assertCountEqual([card.object_id for card in scanned], game.state.players["A"].zones["library"])
                self.replay(game)

    def test_ordinary_discover_identifies_terminal_land_without_offering_to_cast_it(self):
        game, (large, land) = self.begin(2681407, ("Trumpeting Carnosaur", "Forest"), exhaust=True)
        engine = game.engine
        with patch.object(engine, "_dispatch_semantic_event", wraps=engine._dispatch_semantic_event) as sent:
            self.assertIsNone(self.resolve(game))
        facts, = occurrences(sent, "player.discovered")
        self.assertEqual(2, facts["bottom_count"])
        self.assertCountEqual([large.object_id, land.object_id], game.state.players["A"].zones["library"])
        self.assertEqual(land.ref, facts["discovered_card"])
        self.replay(game)


@bind_witness_methods(_cloak_mod.CloakLibraryEntryTests, "cloak")
class CloakBoundaryTests(InheritedNativeFixture, unittest.TestCase):

    use_database = classmethod(_cloak_mod.CloakLibraryEntryTests.use_database.__func__)

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "cloak-alternatives.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "cloak-library-entry-cards.json",
            fixtures / "morph-rules-cards.json",
        ], database)
        cls.use_database(database, "Generic Bound Commander", "Generic Bound Plains")

    def exercise_prices(self, name, method, seed):
        saved = self.session(seed)
        card = self.add(saved.engine, name, zone="library", ref="hidden-choice")
        self.assert_closed(saved, card)
        self.cloak(saved, card)
        if method == "morph":
            card.tapped = True
        identity = card.logical_object_id
        scenario.prepare_checkpoint(self, saved, mana={"C": 3, "W": 1})
        for selected, remaining in (("cloak", 0), (method, 2)):
            with self.subTest(selected=selected):
                game = self.replay(saved, load=True)
                engine = game.engine
                hidden = game.state.cards[card.object_id]
                self.assertTrue(is_cloaked(hidden))
                offers = {offer.to_dict()["method"]: offer.to_dict()["id"]
                          for offer in build_turn_face_up_offers(engine, "A", hidden)}
                self.assertEqual({"cloak", method}, set(offers))
                self.assertEqual((), build_turn_face_up_offers(engine, "B", hidden))
                for seat in "BCD":
                    self.assertNotIn(name, str(game.packet("pilot:" + seat, full=True)["state"]))
                with patch.object(engine, "_dispatch_semantic_event", wraps=engine._dispatch_semantic_event) as sent:
                    result = game.act("pilot:A", {"action_id": offers[selected], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                event, = occurrences(sent, "permanent.turned_face_up")
                self.assertEqual(identity, event["logical_object_id"])
                current = game.state.cards[card.object_id]
                self.assertFalse(current.face_down)
                self.assertFalse(is_cloaked(current))
                self.assertEqual(set(engine.seats), set(current.revealed_to))
                self.assertEqual(name, engine._effective_card_data(current)["name"])
                self.assertEqual(remaining, sum(game.state.players["A"].mana_pool.values()))
                if method == "morph":
                    self.assertTrue(current.tapped)
                    trigger, = game.state.stack
                    self.assertEqual(("triggered_ability", card.object_id), (trigger.kind, trigger.source_object_id))
                    self.assertIsNone(self.resolve(game))
                    self.assertFalse(game.state.cards[card.object_id].tapped)
                else:
                    self.assertFalse(game.state.stack)
                stale = offers[method if selected == "cloak" else "cloak"]
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {"action_id": stale, "pay": "auto"}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.replay(game)

    def test_morph_or_creature_payment_untaps_the_same_liege_once(self):
        self.exercise_prices("Liege of the Axe", "morph", 2681408)

    def test_disguise_or_creature_payment_turns_up_crane_without_using_stack(self):
        self.exercise_prices("Fixture Dust Crane", "disguise", 2681409)

    def test_plain_cloaked_creature_has_no_keyword_price(self):
        game = self.session(2681410)
        card = self.add(game.engine, "Fixture Hollow Lynx", zone="library")
        self.cloak(game, card)
        self.prepare(game, mana={"C": 10, "G": 1, "W": 1})
        offer, = build_turn_face_up_offers(game.engine, "A", card)
        self.assertEqual("cloak", offer.to_dict()["method"])
        before = authoritative_state_hash(game.state)
        for other in ("morph", "disguise"):
            result = game.act("pilot:A", {"action_id": f"turn-face-up:{card.ref}:{other}", "pay": "auto"})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))

    def test_forced_sorcery_reveal_is_public_but_never_dispatches_turn_up(self):
        game = self.session(2681411)
        engine = game.engine
        card = self.add(engine, "Fixture Shrouded Gate", zone="library", ref="hidden-sorcery")
        self.cloak(game, card)
        identity = card.logical_object_id
        self.prepare(game, mana={"G": 1})
        self.assertEqual((), build_turn_face_up_offers(engine, "A", card))
        for seat in "BCD":
            self.assertNotIn(card.printed_name, str(game.packet("pilot:" + seat, full=True)["state"]))
        with patch.object(engine, "_dispatch_semantic_event", wraps=engine._dispatch_semantic_event) as sent:
            self.assertFalse(ZoneTransitionOwner(engine).turn_face_up(card, viewers=tuple(engine.seats)))
        self.assertEqual([], occurrences(sent, "permanent.turned_face_up"))
        self.assertTrue(is_cloaked(card))
        self.assertEqual(identity, card.logical_object_id)
        self.assertEqual(set(engine.seats), set(card.known_to))
        event = game.state.events[-1]
        self.assertEqual("card.reveal", event.code)
        component, = event.details["components"]
        self.assertEqual((card.ref, card.printed_name), (component["object"], component["card"]))
        self.assertEqual(["Ward {2}"], engine._effective_card_data(card)["keywords"])


@bind_witness_methods(_temptation_mod.RingNativeActionTests, "session", "add", "prepare", "cast", "checkpoint", "resolve", "replay")
class TemptationBoundaryTests(unittest.TestCase):

    setUpClass = classmethod(_temptation_mod.RingNativeActionTests.setUpClass.__func__)
    tearDownClass = classmethod(_temptation_mod.RingNativeActionTests.tearDownClass.__func__)
    register_fixture_cards_on_add = True

    def test_temptation_dispatch_after_choice_or_impossible_choice(self):
        for choose in (False, True):
            with self.subTest(choose=choose):
                game = self.session(2681412)
                spell = self.add(game.engine, "Birthday Escape", zone="hand")
                bearer = self.add(game.engine, "Generic Bound Body") if choose else None
                scenario.prepare_checkpoint(self, game, mana={"U": 1})
                self.cast(game, "A", spell)
                engine = game.engine
                with patch.object(engine, "_dispatch_semantic_event", wraps=engine._dispatch_semantic_event) as sent:
                    decision = self.resolve(game)
                if choose:
                    self.assertEqual("semantic.choice", decision.kind)
                    self.assertEqual([], occurrences(sent, "player.ring_tempted"))
                    self.assertIsNone(current_ring_state(engine, "A").bearer)
                    game = self.replay(game, load=True)
                    engine = game.engine
                    with patch.object(engine, "_dispatch_semantic_event", wraps=engine._dispatch_semantic_event) as sent:
                        result = game.act("pilot:A", {"action_id": "choose", "objects": [bearer.ref]})
                        self.assertTrue(result.ok, result.summary)
                        self.assertIsNone(self.resolve(game))
                else:
                    self.assertIsNone(decision)
                event, = occurrences(sent, "player.ring_tempted")
                self.assertEqual(("A", 1, choose, bearer.ref if choose else None), tuple(event[key] for key in (
                    "player", "temptation_count", "creature_chosen", "chosen_bearer",
                )))
                self.replay(game, load=True)
