from unittest import TestCase
from unittest.mock import patch
from types import SimpleNamespace

from quorune.activation_mana_cost import current_activation_mana_options, fixed_complex_activation_mana_options
from quorune.rules.activation import pricing


class PriceTests(TestCase):
    def fixture(self, base):
        cls = type("PriceFixture", (base,), {})
        cls.setUpClass()
        self.addCleanup(cls.tearDownClass)
        return cls()

    def test_repair284_price_PriceTests_cast(self):
        import test_bounded_hand_casts as hand
        from quorune.rules.casting import face_queries

        f = self.fixture(hand.BoundedHandCastRuntimeTests)
        game = f.start(284121)
        child = f.add(game.engine, "Ancestral Vision", zone="hand")
        f.ready_with(game, {key: 0 for key in "CWUBRG"})
        f.priority(game, "A")
        command = {"action_id": "cast:" + child.ref, "pay": "auto", "targets": ["A"]}
        f.reject(game, command, "A")
        original = face_queries.current_printed_cast_mana_cost

        def printed(host, card, record):
            return "{0}" if card.object_id == child.object_id else original(host, card, record)

        with patch.object(face_queries, "current_printed_cast_mana_cost", printed):
            game.state.pending_decision = None
            game.engine._grant_priority("A")
            game.engine.pump()
            rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            self.assertIn(command["action_id"], {row["id"] for row in rows})
            accepted = game.act("pilot:A", command)
            self.assertTrue(accepted.ok, accepted.summary)
            self.assertEqual("stack", game.state.cards[child.object_id].zone)
            self.assertFalse(any(game.state.players["A"].mana_pool.values()))

    def test_icon(self):
        import test_graveyard_copy_keywords as grave
        f = self.fixture(grave.GraveyardCopyRuntimeTests)
        game = f.session(284122)
        engine = game.engine
        source = f.add(engine, "Sacred Cat", zone="graveyard")
        record = engine.card_record(source)
        original = engine.card_record
        with patch.object(engine, "card_record", lambda card:
                          record if card is source else original(card)):
            with patch.dict(record.raw, {"tombstone": False}):
                ordinary = f.ready(game, source, {"W": 1})
            with patch.dict(record.raw, {"tombstone": True}):
                self.assertEqual(ordinary, f.ready(game, source, {"W": 1}))

    def test_repair284_price_PriceTests_loyalty(self):
        import test_jeska_thrice_reborn as jeska
        from quorune.rules.activation import cost_modifiers
        f = self.fixture(jeska.JeskaThriceRebornTests)
        game = f.session(284123)
        card = f.source(game)
        original = cost_modifiers.loyalty_quote

        def adjusted(host, seat, source, ability, **kw):
            quote = original(host, seat, source, ability, **kw)
            return cost_modifiers.LoyaltyQuote(quote.delta - int(ability.loyalty_x), quote.generic)

        with patch.object(cost_modifiers, "loyalty_quote", adjusted):
            f.main(game, "A")
            f.reject(game, "A", f"activate:{card.ref}:ab3", x=3, targets=[])
            f.activate(game, "A", card, 3, x=1, targets=[])
            self.assertEqual(1, game.state.cards[card.object_id].counters["loyalty"])

    def test_repair284_price_PriceTests_alternative(self):
        import test_hand_exile_evoke as evoke
        from quorune.rules.casting import static_modifiers
        f = self.fixture(evoke.HandExileEvokeRuntimeTests)
        with patch.object(static_modifiers, "fixed_generic_reduction", return_value=1):
            game, source, pitch, *_ = f.world(284124, extra=("Sphere of Resistance",))
            f.cast(game, source, pitch)
            self.assertEqual("exile", game.state.cards[pitch.object_id].zone)
            self.assertEqual("stack", game.state.cards[source.object_id].zone)
            self.assertFalse(any(game.state.players["A"].mana_pool.values()))

    def test_complex(self):
        host = SimpleNamespace(_legendary_creatures_controlled=lambda seat: 2)
        options = fixed_complex_activation_mana_options({"GENERIC": 1}, ["S", "U/P"])
        ability = SimpleNamespace(mana_cost_options=options, generic_reduction_per_legendary_creature=1)
        arms = current_activation_mana_options(host, "A", ability)
        self.assertEqual([(0, 1, 1, 0), (0, 0, 1, 2)], [
            (row.requirements["GENERIC"], row.requirements["U"], row.snow_payment, row.life_payment)
            for row in arms])
        self.assertFalse(fixed_complex_activation_mana_options({}, ["H"]))
        for bad in (True, "1", -1):
            ability.generic_reduction_per_legendary_creature = bad
            with self.assertRaises(ValueError):
                current_activation_mana_options(host, "A", ability)

    def test_labels(self):
        witness = SimpleNamespace(groups={}, modes=())
        rows = tuple(dict(requirements={}, snow_payment=snow, life_payment=life)
                     for snow, life in ((0, 0), (1, 0), (0, 2), (2, 2)))
        with (
            patch.object(pricing, "ActivationCostModifierSource", SimpleNamespace),
            patch.object(pricing, "current_activation_cost_modifiers", return_value=(witness,)),
            patch.object(pricing, "activation_modifier_witnesses", return_value=(witness,)),
            patch.object(pricing, "_payable_witness_prices", return_value=rows),
            patch("quorune.selection.target_validation.public_target_schema_for_witnesses", return_value={}),
        ):
            preview = pricing.activation_target_price_preview(None, "A", None, None, {})
        self.assertEqual(["Pay {0}", "Pay {S}", "Pay 2 life", "Pay {S}{S} and 2 life"],
                         [value["label"] for value in preview["target_costs"]["prices"]])
