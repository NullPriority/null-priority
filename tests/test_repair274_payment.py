"""Payment decisions at the shared debit boundary and on the live stack."""
import unittest
from unittest.mock import patch

import test_increment as increment
import test_hand_exile_evoke as evoke
from quorune.cost_payments import pay_for_cost
from quorune.errors import GameRuleError
from quorune.mana import ManaPlanError
from quorune.record import authoritative_state_hash
from quorune.rules.mana_pool_payment import MANA_POOL_PAYMENT_FIELD


class PaymentTests(unittest.TestCase):
    def fixture(self, cls):
        cls = type("PriceFixture", (cls,), {})
        cls.setUpClass()
        self.addCleanup(cls.tearDownClass)
        return cls()

    def test_decline_sources_only(self):
        f = self.fixture(evoke.HandExileEvokeRuntimeTests)
        game, *_ = f.world(274001, mana={"B": 1})
        engine = game.engine
        refusal = {"allow_mana_abilities": False}
        before = authoritative_state_hash(game.state)
        with patch.object(engine, "available_mana_sources", side_effect=AssertionError):
            with self.assertRaises(ManaPlanError):
                pay_for_cost(engine, "A", {"B": 2}, refusal)
            for extra in ({}, {"pay": "manual"}, {MANA_POOL_PAYMENT_FIELD: []}):
                with self.assertRaisesRegex(GameRuleError, "declining"):
                    pay_for_cost(engine, "A", {"B": 1}, {
                        **refusal, **extra, "mana": [{"source": "unauthorized"}],
                    })
            with self.assertRaisesRegex(GameRuleError, "boolean"):
                pay_for_cost(engine, "A", {"B": 1}, {"allow_mana_abilities": 0})
            self.assertEqual(before, authoritative_state_hash(game.state))
            receipt = pay_for_cost(engine, "A", {"B": 1}, refusal)
            self.assertFalse(receipt.activations)
            self.assertEqual(0, game.state.players["A"].mana_pool["B"])

    def assert_stack_price(self, game, spell, symbols, amount):
        item, = (row for row in game.state.stack if row.kind == "spell")
        self.assertEqual(spell.object_id, item.card_object_id)
        current = game.state.cards[item.card_object_id]
        self.assertEqual(symbols, game.engine._effective_card_data(current)["mana_cost"])
        self.assertEqual(amount, item.context["mana_spent_total"])

    def test_kicker_preserves_symbols(self):
        f = self.fixture(increment.IncrementRuntimeTests)
        for kicked in (True, False):
            game = f.session(274002 + int(kicked))
            spell = f.add(game.engine, "Field Research", zone="hand")
            f.prepare(game, mana={"U": 2, "C": 4})
            f.checkpoint(game)
            request = {"action_id": f.action(game, spell)["id"], "pay": "auto"}
            if kicked:
                request["cost_option"] = "kicked"
            result = game.act("pilot:A", request)
            self.assertTrue(result.ok, result.summary)
            self.assert_stack_price(game, spell, "{2}{U}", 6 if kicked else 3)
            self.assertEqual(0 if kicked else 3, sum(game.state.players["A"].mana_pool.values()))
            self.assert_stack_price(f.replay(game, load=True), spell, "{2}{U}", 6 if kicked else 3)

    def test_evoke_preserves_symbols_and_tax(self):
        f = self.fixture(evoke.HandExileEvokeRuntimeTests)
        for pitch in (True, False):
            game, spell, card, *_ = f.world(274004 + int(pitch), mana={"B": 2, "C": 3},
                                           extra=("Sphere of Resistance",))
            f.checkpoint(game)
            f.cast(game, spell, card if pitch else None, evoke=pitch)
            self.assert_stack_price(game, spell, "{2}{B}{B}", 1 if pitch else 5)
            self.assertEqual("exile" if pitch else "hand", game.state.cards[card.object_id].zone)
            self.assertEqual(4 if pitch else 0, sum(game.state.players["A"].mana_pool.values()))
            self.assert_stack_price(f.replay(game, load=True), spell, "{2}{B}{B}", 1 if pitch else 5)

    def test_changed_hybrid_branch(self):
        import test_complex_activation_mana_costs as hybrid

        f = self.fixture(hybrid.ComplexActivationManaRuntimeTests)
        game = f.session("Hybrid Channel", seed=274006)
        engine = game.engine
        source = f.permanent(engine, "Hybrid Channel")
        engine.state.players["A"].mana_pool.update({"U": 1, "W": 1})
        f.set_priority(engine)
        ability = engine._activated_abilities(source)[0]
        arms = {color: option.option_id for option in ability.mana_cost_options
                for color, count in option.requirements.items() if count}
        submission = {"source": source.ref, "from": "battlefield", "ability": ability.ability_id,
                      "cost_option": arms["U"], "pay": "auto"}
        proposal = hybrid.build_activation_proposal(
            engine, hybrid.ActivationProposalRequest.from_submission("A", submission),
        )
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(hybrid.ActivationProposalError):
            hybrid.commit_activation(engine, proposal, {**submission, "cost_option": arms["W"]})
        self.assertEqual(before, authoritative_state_hash(engine.state))
        # Match engine._activate consuming the priority grant before committing.
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        hybrid.commit_activation(engine, proposal, submission)
        self.assertEqual(1, engine.state.players["A"].mana_pool["W"])
        self.assertEqual(0, engine.state.players["A"].mana_pool["U"])

    def test_absent_and_zero_prices(self):
        from quorune.rules.casting.proposal import (
            _AnnouncedPrice, _selected_cost_option, CastProposalError, CastProposalRequest,
        )
        from types import SimpleNamespace

        request = CastProposalRequest("A", "source", ("hand",))
        declared = _AnnouncedPrice("", "normal")
        normal = SimpleNamespace(option_id="normal", to_dict=lambda: {"id": "normal", "kind": "normal"})
        free = SimpleNamespace(
            option_id="without_mana_cost",
            to_dict=lambda: {"id": "without_mana_cost", "kind": "without_mana_cost"},
        )
        with self.assertRaises(CastProposalError) as rejected:
            _selected_cost_option(request, (normal,), card_name="Absent", mana_cost=declared.printed,
                                  strict_mana=True)
        self.assertEqual(("unpayable", "absent_mana_cost"), (rejected.exception.status, rejected.exception.reason))
        for symbols, option in (("{0}", normal), ("", free)):
            self.assertIs(option, _selected_cost_option(request, (option,), card_name="Spell",
                                                       mana_cost=symbols, strict_mana=True))

    def test_competing_authorities(self):
        from quorune.rules.casting.proposal import (
            _rules_authorized_cost_base, CastProposalError, CastProposalRequest,
        )
        from quorune.rules.casting.face_queries import build_cast_cost_options

        base = {"id": "evoke", "kind": "alternate", "requirements": {}}
        request = CastProposalRequest("A", "source", ("hand",), authorized_from_zone="hand",
                                      during_resolution=True, authorized_cost_option=base)
        self.assertEqual((base, False), _rules_authorized_cost_base(request, None))
        from dataclasses import replace
        with self.assertRaises(CastProposalError):
            _rules_authorized_cost_base(replace(request, force_without_mana_cost=True), None)
        self.assertEqual((), build_cast_cost_options(None, "A", None, None, hint=True,
                                                    force_without_mana_cost=True, alternative_base=base))

    def test_fist_and_evoke_are_distinct(self):
        f = self.fixture(evoke.HandExileEvokeRuntimeTests)
        path = evoke.Path(f.temporary.name) / "combined.sqlite3"
        evoke.build_fixture_database([
            evoke.ROOT / "tests/fixtures/bound-effect-program-cards.json", evoke.FIXTURE,
            evoke.ROOT / "tests/fixtures/global-alternative-cost-cards.json",
        ], path)
        f.db = evoke.CardDatabase(path)
        self.addCleanup(f.db.close)
        game, spell, card, *_ = f.world(274007, mana=dict.fromkeys("WUBRG", 1))
        f.add(game.engine, "Fist of Suns")
        f.prepare(game, spell, dict.fromkeys("WUBRG", 1))
        f.checkpoint(game)
        options = f.options(game, spell)
        self.assertIn("evoke", options)
        fist, = (key for key in options if key.startswith("battlefield-alternative:"))
        action = f.offer(game, spell)["id"]
        f.reject(game, {"action_id": action, "cost_option": [fist, "evoke"], "exile_cards": [card.ref]})
        result = game.act("pilot:A", {"action_id": action, "cost_option": fist, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assert_stack_price(game, spell, "{2}{B}{B}", 5)
        self.assertEqual("hand", game.state.cards[card.object_id].zone)
        self.assert_stack_price(f.replay(game, load=True), spell, "{2}{B}{B}", 5)

    def test_life_check_before_exact_debit(self):
        from quorune.life_state import prepare_life_payment, commit_life_payment
        from quorune.rules.mana_pool_payment import mana_pool_units

        f = self.fixture(evoke.HandExileEvokeRuntimeTests)
        game, *_ = f.world(274008, mana={"B": 1})
        player = game.state.players["A"]
        life = player.life
        unit, = mana_pool_units(player)
        request = {"allow_mana_abilities": False, MANA_POOL_PAYMENT_FIELD: {unit.key: 1}}

        def debit(amount):
            def life_price():
                quote = prepare_life_payment(game.engine, "A", amount)
                commit_life_payment(game.engine, quote)
            return pay_for_cost(game.engine, "A", {"B": 1}, request, before_spend=life_price)

        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(GameRuleError, "more life"):
            debit(life + 1)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(1, debit(2).spent["B"])
        self.assertEqual(life - 2, player.life)
        self.assertEqual(0, player.mana_pool["B"])
