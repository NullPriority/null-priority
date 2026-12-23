from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from common import find_fixture_card, keep_all, load_assets, make_session
from quorune.errors import GameRuleError
from quorune.mana import ManaPlanError, ProductionChoice, auto_plan_payment
from quorune.mana_activation import complete_mana_plan_activations
from quorune.mana_provenance import (
    MANA_PROVENANCE_KEY, TURN_POOL_COLOR_STAT, ManaProvenanceError, PlanningManaPool,
    add_mana, clear_step_mana, lose_all_unspent_mana, mana_origin_lots,
    reverse_mana_production, spend_mana, transfer_unspent_mana,
)
from quorune.mana_restrictions import mana_restriction_allows, spell_mana_spend_context
from quorune.mana_spending_model import ManaSpendingMode, ManaSpendingPolicy
from quorune.mana_undo import available_mana_undo, undo_mana_activation
from quorune.model import GameState
from quorune.record import authoritative_state_hash
from quorune.record_state_provenance import format_state_versions, validate_state_versions
from quorune.rules.mana_pool_payment import (
    ManaPoolAllocation, ManaPoolPaymentError, PoolManaUnit, payable_mana_pool_rows,
)
from quorune.util import normalize_mana_bundle
from native_database_fixture import native_database_teardown


class OriginRuntimeTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.first, cls.second = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def engine(self):
        session = make_session(self.db, self.first, self.second, players=2, seed=24717)
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.active_player = engine.state.priority_player = "A"
        engine.state.phase, engine.state.step = "precombat_main", "main"
        engine.state.stack.clear()
        engine.state.priority_passes = []
        return engine

    def test_state_manifest_and_legacy_production(self):
        engine = self.engine()
        state = engine.state
        current = state.to_dict()
        fields = format_state_versions(state)
        self.assertEqual(1, fields["mana_origin_version"])
        self.assertEqual(1, current["mana_origin_version"])
        validate_state_versions({"format": fields}, state)
        legacy = dict(current)
        legacy.pop("mana_origin_version")
        old = GameState.from_dict(legacy)
        self.assertNotIn("mana_origin_version", old.to_dict())
        self.assertNotIn("mana_origin_version", format_state_versions(old))
        with self.assertRaisesRegex(ValueError, "Mana origin"):
            validate_state_versions({"format": fields}, old)
        for invalid in (None, True, 0, 2, "1"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                GameState.from_dict({**current, "mana_origin_version": invalid})
            with self.assertRaises(ValueError):
                validate_state_versions({"format": {**fields, "mana_origin_version": invalid}}, state)
        state.mana_origin_version = old.mana_origin_version
        engine._add_mana_to_pool("A", {"U": 1}, source_ref="legacy")
        self.assertNotIn(MANA_PROVENANCE_KEY, state.players["A"].stats)
        engine._add_mana_to_pool("A", {"C": 1}, source_ref="legacy", snow_source=True)
        self.assertEqual([{"bundle": {"C": 1}, "snow": True, "restriction": None}],
                         state.players["A"].stats[MANA_PROVENANCE_KEY])

    def test_manual_undo_removes_only_new_producer_and_replays(self):
        engine = self.engine()
        island = find_fixture_card(engine, "A", "Island")
        engine.move_card(island.object_id, "battlefield", controller="A", log=False)
        player = engine.state.players["A"]
        engine._add_mana_to_pool("A", {"U": 1}, source_ref="earlier")
        engine._add_mana_to_pool("A", {"U": 1}, source_ref="treasure", treasure_source=True)
        initial = mana_origin_lots(player)
        ability = engine._activated_abilities(island)[0]
        engine._activate("A", {"source": island.ref, "ability": ability.ability_id})
        self.assertEqual(island.ref, mana_origin_lots(player)[-1].source_ref)
        downgraded = engine.state.to_dict()
        downgraded.pop("mana_origin_version")
        with self.assertRaisesRegex(ValueError, "Attributed mana"):
            GameState.from_dict(downgraded)
        restored = GameState.from_dict(engine.state.to_dict())
        self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(restored))
        self.assertIsNotNone(available_mana_undo(restored, "A"))
        undo_mana_activation(engine, "A", {"source": island.ref})
        self.assertFalse(island.tapped)
        self.assertEqual(initial, mana_origin_lots(player))
        self.assertEqual(2, player.mana_pool["U"])
        self.assertIsNone(available_mana_undo(engine.state, "A"))

    def test_stale_automatic_source_rejected_before_tap(self):
        engine = self.engine()
        island = find_fixture_card(engine, "A", "Island")
        engine.move_card(island.object_id, "battlefield", controller="A", log=False)
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(GameRuleError, "source has changed"):
            complete_mana_plan_activations(engine, "A", [
                {"source": island.object_id, "source_ref": "previous", "bundle": {"U": 1}},
            ])
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertFalse(island.tapped)


class OriginBalanceTests(TestCase):
    def empty(self):
        return PlanningManaPool(normalize_mana_bundle(None), {})

    def test_merged_undo_and_wrong_producer_are_atomic(self):
        player = self.empty()
        add_mana(player, {"U": 2}, source_ref="old")
        add_mana(player, {"U": 1}, source_ref="new")
        add_mana(player, {"U": 1, "C": 1}, source_ref="new")
        original = deepcopy(player)
        for source, amount in (("old", 1), ("new", 3)):
            with self.assertRaises(ManaProvenanceError):
                reverse_mana_production(player, source, {"U": amount})
            self.assertEqual(original, player)
        reverse_mana_production(player, "new", {"U": 1, "C": 1})
        self.assertEqual([("old", (("U", 2),)), ("new", (("U", 1),))],
                         [(lot.source_ref, lot.bundle) for lot in mana_origin_lots(player)])

    def test_malformed_journal_cannot_be_erased_by_loss_or_cleanup(self):
        a, b = self.empty(), self.empty()
        b.stats.update({MANA_PROVENANCE_KEY: None, TURN_POOL_COLOR_STAT: 1})
        before = deepcopy(b)
        for operation in (lambda: transfer_unspent_mana(a, b), lambda: lose_all_unspent_mana(b),
                          lambda: clear_step_mana(b, phase="ending", step="cleanup")):
            with self.assertRaises(ManaProvenanceError):
                operation()
            self.assertEqual(before, b)

    def test_snow_restricted_transfer_preserves_units_and_private_identity(self):
        a, b, c = self.empty(), self.empty(), self.empty()
        restriction = "creature_spell_only"
        add_mana(a, {"R": 3}, snow=True, restriction=restriction, source_ref="private producer")
        add_mana(b, {"R": 1}, source_ref="other")
        self.assertEqual({"R": 3}, transfer_unspent_mana(a, b))
        self.assertEqual(self.empty(), a)
        context = spell_mana_spend_context("Creature")
        rows = payable_mana_pool_rows(b, mana_restriction_allows, context)
        self.assertNotIn("private producer", str(rows))
        self.assertEqual([1, 3], sorted(row["maximum"] for row in rows))
        unit = PoolManaUnit("R", snow=True, restriction=restriction)
        chosen = ManaPoolAllocation(((unit, 2),))
        before = deepcopy(b)
        def pay(reason):
            return spend_mana(b, {"R": 2}, snow_payment={"R": 1}, pool_allocation=chosen,
                              restriction_allows=mana_restriction_allows, spend_context=reason)
        with self.assertRaises(ManaPoolPaymentError):
            pay(spell_mana_spend_context("Instant"))
        self.assertEqual(before, b)
        self.assertEqual(2, pay(context).bundles()[1]["R"])
        self.assertEqual({"R": 2}, transfer_unspent_mana(b, c))
        self.assertEqual(["other", "private producer"], [lot.source_ref for lot in mana_origin_lots(c)])
        self.assertEqual(self.empty(), b)
        for invalid in (1, 0, None, "true"):
            with self.assertRaises(ManaPoolPaymentError):
                PoolManaUnit("R", snow=invalid)

    def test_reserves_snow_and_as_though_debit_are_disjoint(self):
        policy = ManaSpendingPolicy(frozenset({ManaSpendingMode.WHITE_AS_RED}))
        options = dict(starting_pool={"W": 3}, starting_snow_pool={"W": 1},
                       reserve={"W": 1}, spending_policy=policy, snow_required=1)
        plan = auto_plan_payment({"R": 1}, (), **options)
        self.assertEqual((1, 1, 0), (plan.payment["W"], plan.snow_payment["W"], plan.payment["R"]))
        with self.assertRaises(ManaPlanError):
            auto_plan_payment({"R": 2}, (), **options)
        for selection in ({"W": 2}, {"R": 1}, {"C": 1}):
            with patch("quorune.mana._snow_payment_option", return_value=normalize_mana_bundle(selection)):
                with self.assertRaises(ManaPlanError):
                    auto_plan_payment({"R": 1}, (), **options)

    def test_coupled_output_cannot_fund_an_unselected_arm(self):
        choice = ProductionChoice.parse("{2/W}{S}{G/P}{2}")
        bundle = choice.select({"C": 5, "G": 1})
        with self.assertRaises(ValueError):
            choice.select({"W": 1, "C": 5, "G": 1})
        plan = auto_plan_payment({"C": 4, "G": 1}, (), starting_pool=bundle, reserve={"C": 1})
        self.assertEqual(4, plan.payment["C"])
        with self.assertRaises(ManaPlanError):
            auto_plan_payment({"W": 1}, (), starting_pool=bundle)
        with self.assertRaises(ManaPlanError):
            auto_plan_payment({}, (), starting_pool=bundle, snow_required=1)
