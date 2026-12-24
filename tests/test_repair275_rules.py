"""Cross-owner regressions for setup and fundamental rules."""
import json
import unittest
from dataclasses import replace
from unittest.mock import patch

from common import assert_fixture_replays
from quorune.counter_permission import (
    ALLOW_ALL_COUNTERS, CounterPermissionError, CounterPermissionSnapshot,
    CounterProhibitionRule, FixedCounterProhibitionSpec,
)
from quorune.counter_permission_events import (
    apply_counter_permissions, apply_counter_permissions_tree, counter_event_is_prohibited,
)
from quorune.counter_placement import _resolved_amount
from quorune.deck import MatchPool, CommanderDeckConstraints
from quorune.semantic_runtime.counter_replacements import CounterPlacementEventSpec
from quorune.variant_setup import Profile, Seat, VariantSetup
from tests import test_closure273_join_decks as decks
from tests import test_impl242_33 as variants


class Setup(unittest.TestCase):
    setUp = decks.Boards.setUp

    def test_equivalent_printings(self):
        self.cards["Other"] = replace(self.cards["A"], oracle_id="other")
        pool = MatchPool("constructed", ("B",) * 57 + ("A", "Alias", "Other") + ("B",) * 14 + ("Alias",))
        match = self.loader.validate_match(pool, [range(60)])
        self.assertEqual(match.sides, (tuple(range(60, 75)),))
        for cards in (pool.cards + ("B",), pool.cards[:60] + ("Other",) + pool.cards[61:]):
            with self.assertRaises(ValueError):
                self.loader.validate_match(replace(pool, cards=cards), [range(60)])
        with self.assertRaises(ValueError):
            self.loader.validate_match(pool, [range(59)])
        large = MatchPool("constructed", ("B",) * 102)
        self.assertEqual(len(self.loader.validate_match(large, [range(102)]).mains[0]), 102)
        self.assertFalse(CommanderDeckConstraints(frozenset()).permits_size(102))

    def test_physical_partition(self):
        pool = MatchPool("limited", ("A",) * 40 + ("B",) * 2, product_counts=(3, 3), added_basics=(40, 41))
        match = self.loader.validate_match(pool, [range(40)])
        for bad in (replace(pool, added_basics=(39,)), replace(pool, added_basics=(40, 40)),
                    replace(pool, product_counts=(3, 2))):
            with self.assertRaises(ValueError):
                self.loader.validate_match(bad, [range(40)])
        for row in (range(39), (*range(39), 38)):
            with self.assertRaises(ValueError):
                self.loader.validate_match(pool, [row])
        for boundary, policy in ((False, None), (True, lambda *_: None)):
            with self.assertRaises(ValueError):
                match.exchange(self.loader, [range(2, 42)], between_games=boundary, tournament=policy)
        self.assertEqual(match.sides, ((40, 41),))
        accepted = match.exchange(self.loader, [range(2, 42)], between_games=True,
                                  tournament=lambda old, new: old.pool == new.pool)
        self.assertEqual(accepted.sides, ((0, 1),))
        self.assertEqual(accepted.exchange(self.loader, match.mains, between_games=True), match)

    def test_team_partition(self):
        pool = MatchPool("giant", ("A",) * 82, product_counts=(3, 3))
        mains = (range(0, 80, 2), range(1, 80, 2))
        common = self.loader.validate_match(pool, mains)
        self.assertEqual(common.sides, ((80, 81),))
        with self.assertRaises(ValueError):
            common.exchange(self.loader, [mains[0], (*range(1, 79, 2), 78)], between_games=True)
        team = self.loader.validate_match(replace(pool, profile="team", owners=(0, 1) * 41), mains)
        updated = team.exchange(self.loader, [range(2, 82, 2), mains[1]], between_games=True)
        self.assertEqual(updated.sides, ((0,), (81,)))
        with self.assertRaises(ValueError):
            updated.exchange(self.loader, [updated.mains[0], (*range(1, 79, 2), 0)], between_games=True)
        self.assertEqual(updated.exchange(self.loader, mains, between_games=True), team)

    def test_gear_dispatch(self):
        seats = (Seat("A"), Seat("B"))
        self.assertEqual(VariantSetup.resolve(Profile.CONSTRUCTED, seats, 3).die, ())
        planar = tuple(variants.planar(seat) for seat in "AB")
        self.assertEqual(VariantSetup.resolve(Profile.PLANECHASE, planar, 3, die=variants.DIE).die,
                         variants.DIE)
        with patch("quorune.variant_setup.Random") as rng:
            for roster, die in ((planar, ()), (seats, variants.DIE),
                                ((Seat("A", variants.schemes("A")), planar[1]), variants.DIE)):
                with self.assertRaises(ValueError):
                    VariantSetup.resolve(Profile.PLANECHASE, roster, 3, die=die)
            rng.assert_not_called()


class Permissions(unittest.TestCase):
    def test_collision(self):
        source = CounterProhibitionRule(FixedCounterProhibitionSpec("player", "you", "poison"), "s", "B")
        other = replace(source, source_object_id="t")
        event = CounterPlacementEventSpec("event", "player", "B", "C", "poison", 3, None, True).event()
        snapshot = CounterPermissionSnapshot((source, other))
        denied = apply_counter_permissions(event, snapshot, excluded_sources=iter(["s"]))
        self.assertTrue(counter_event_is_prohibited(denied))
        self.assertEqual(_resolved_amount(denied), ("poison", 3, 0))
        self.assertEqual(apply_counter_permissions(denied), denied)
        restored = apply_counter_permissions_tree(denied, ALLOW_ALL_COUNTERS)
        self.assertFalse(counter_event_is_prohibited(restored))
        self.assertEqual(_resolved_amount(restored), ("poison", 3, 3))
        self.assertEqual(restored, apply_counter_permissions(denied, excluded_sources=("t",)))
        with self.assertRaises(CounterPermissionError):
            apply_counter_permissions(event, snapshot, excluded_sources=iter(["s", None]))
        self.assertEqual(event.payload["amount"], 3)

    def test_impossible_instructions(self):
        from quorune.chosen_counter_removal_model import ChosenCounterRemovalSpec
        from tests.test_chosen_counter_removal import ChosenCounterRemovalPureTests
        fixture = ChosenCounterRemovalPureTests()
        for version in (1, 2):
            handler, _, context, box = fixture.world()
            effect = dict(ChosenCounterRemovalSpec(version).instruction(), card="target", source="source")
            self.assertIsNotNone(handler.prepare(effect, context).request)
            for row in (replace(box[0], phased_out=True), fixture.world({})[3][0]):
                box[0] = row
                result = handler.prepare(effect, context)
                self.assertIsNone(result.request)
                self.assertIsNotNone(result.auto_continue)


class Runtime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tests import test_attached_static_characteristics as grants

        class Harness(grants.AttachedQuotedAbilityRuntimeTests):
            pass

        Harness.setUpClass()
        cls.addClassCleanup(Harness.tearDownClass)
        cls.fixture = Harness()

    def test_timestamp_order(self):
        from tests import test_attached_static_characteristics as grants
        fixture = self.fixture
        for remove_first in (True, False):
            engine = fixture.session(27501).engine
            aura = fixture.add_fixture(engine, name="Attached Grant Damage Fixture", ref="grant")
            recipient = fixture.creature(engine, ref="recipient")
            if remove_first:
                fixture.remove_all_abilities(engine, recipient, suffix="first")
            grants.attach_objects(engine.state.cards, aura, recipient,
                                  source_timestamp=engine._next_zone_timestamp())
            if not remove_first:
                fixture.remove_all_abilities(engine, recipient, suffix="last")
            engine.permissions.invalidate_current()
            keys = [item.builtin_semantic_key for item in engine._activated_abilities(recipient)]
            self.assertEqual("fixture-attached-grant-damage:ability:granted:front:n2" in keys, remove_first)

    def test_distinct_public_tokens(self):
        game = self.fixture.session(27502)
        engine = game.engine
        refs = engine.create_token("A", name="Twin", characteristics={
            "type_line": "Token Creature", "power": "2", "toughness": "2", "keywords": [],
        }, quantity=2)
        for index, ref in enumerate(refs, 1):
            engine._resolve_object("A", ref, zones={"battlefield"}).counters["+1/+1"] = index
        self.assertEqual(len(set(refs)), 2)
        for principal in ("pilot:A", "pilot:B", "spectator"):
            rows = game.packet(principal, full=True)["state"]["players"]["A"]["bf"]
            powers = {row["id"]: row["p"] for row in rows if row["id"] in refs}
            self.assertEqual(powers, {refs[0]: 3, refs[1]: 4})


class Choices(unittest.TestCase):
    def test_concession_private_replay(self):
        from tests.test_closure273_join_ordering import OrderingTests
        class Harness(OrderingTests):
            pass
        Harness.setUpClass()
        self.addCleanup(Harness.doClassCleanups)
        fixture = Harness()
        game = fixture.issue("AB")
        first = fixture.pick(game, "A")
        response = game.act("pilot:C", {"action": "concede_self", "confirm_concede": True,
                                        "decision_id": game.state.pending_decision.decision_id})
        self.assertTrue(response.ok, response.summary)
        self.assertNotIn("C", game.engine.active_seats)
        ctx = game.packet("pilot:B", full=True)["decision"]["ctx"]
        self.assertNotIn(first, json.dumps(ctx))
        self.assertEqual(ctx["prior_public_choices"], {})
        fixture.pick(game, "B", first, ok=False)
        fixture.pick(game, "B")
        assert_fixture_replays(self, game, fixture.assets[0], "private-concession")
