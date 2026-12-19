"""CR 107.4f and 702.66. Payment choices preserve unrelated obligations."""

import unittest
from unittest.mock import patch

import test_casting_payment_keywords as payments
from quorune.activation_mana_cost import fixed_complex_activation_mana_options
from quorune.printed_mana_cost_model import (
    cast_snow_mana_required,
    printed_phyrexian_life_payment,
)
from quorune.record import authoritative_state_hash
from quorune.rules.casting.face_queries import (
    build_cast_cost_options,
    printed_phyrexian_cast_options,
)
from quorune.rules.casting.model import CastProposalError, CastProposalRequest
from quorune.rules.casting.proposal import _spell_semantic_key, build_cast_proposal
from quorune.rules.face_characteristic_values import printed_face_colors


class PhyrexianPrices(unittest.TestCase):
    # All five single colors and each unordered pair in printed notation.
    components = ("W", "U", "B", "R", "G", "WU", "UB", "BR", "RG", "GW",
                  "WB", "UR", "BG", "RW", "GU")

    def check_prices(self, *, snow, casting):
        for colors in self.components:
            symbol = "/".join(colors) + "/P"
            cost = "{1}" + ("{S}" if snow else "") + "{" + symbol + "}"
            with self.subTest(cost=cost):
                # One generic in addition to the symbol. Neither that nor
                # a separate snow obligation may be paid with two life.
                expected = [({"GENERIC": 1}, 2, snow)]
                expected.extend(({"GENERIC": 1, c: 1}, 0, snow) for c in colors)
                if casting:
                    def quote():
                        return printed_phyrexian_cast_options(cost, x_value=0, commander_tax=0)

                    options = quote()
                    prices = [(o["requirements"], printed_phyrexian_life_payment(o),
                               cast_snow_mana_required(o)) for o in options]
                    ids = [o["id"] for o in options]
                else:
                    def quote():
                        return fixed_complex_activation_mana_options(
                            {"GENERIC": 1}, ("S", symbol) if snow else (symbol,)
                        )

                    options = quote()
                    prices = [(o.requirements, o.life_payment, o.snow_payment) for o in options]
                    ids = [o.option_id for o in options]
                self.assertEqual(options, quote())
                self.assertEqual(len(ids), len(set(ids)))
                self.assertCountEqual(expected, [
                    ({k: n for k, n in mana.items() if n}, life, required)
                    for mana, life, required in prices
                ])
                self.assertCountEqual(colors, printed_face_colors({"mana_cost": cost}))

    def test_cast_fifteen(self):
        self.check_prices(snow=0, casting=True)

    def test_activation_fifteen(self):
        for snow in (0, 1):
            self.check_prices(snow=snow, casting=False)

    def test_cast_preserves_separate_snow_obligation(self):
        self.check_prices(snow=1, casting=True)


class DelveTotal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = payments.CastingPaymentKeywordRuntimeTests()
        cls.fixture.setUpClass()
        cls.addClassCleanup(cls.fixture.tearDownClass)

    def test_invalid_selections_leave_four_seats_ready_for_partial_retry(self):
        session = self.fixture.session(2600701)
        engine = session.engine
        spell, _ = self.fixture.add_real_card(session, "Gurmag Angler")
        own = self.fixture.graveyard_cards(engine, 7, exclude_refs=(spell.ref,))
        foreign = next(c for c in engine.state.cards.values()
                       if c.owner == "C" and c.zone == "library")
        engine.move_card(foreign.object_id, "graveyard", log=False)
        pool = engine.state.players["B"].mana_pool
        pool.update(B=1, C=1)
        before = authoritative_state_hash(engine.state)
        for refs in (own[:4] + (foreign.ref,), own[:4] + (own[0],), own):
            with self.subTest(refs=refs):
                submission = {"card": spell.ref, "delve_cards": list(refs)}
                with self.assertRaises(CastProposalError):
                    build_cast_proposal(engine, CastProposalRequest.from_submission("B", submission))
                self.assertEqual(before, authoritative_state_hash(engine.state))
        # Six cards cannot cover the black pip even with colorless mana left.
        pool["B"] = 0
        before = authoritative_state_hash(engine.state)
        response = {"card": spell.ref, "delve_cards": list(own[:6])}
        with self.assertRaises(CastProposalError):
            build_cast_proposal(engine, CastProposalRequest.from_submission("B", response))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        pool["B"] = 1
        response["delve_cards"] = list(own[:5])
        self.fixture._record_replay(session, response, "partial-delve")
        zones = {c.ref: c.zone for c in engine.state.cards.values()}
        self.assertEqual("stack", zones[spell.ref])
        self.assertEqual(["exile"] * 5 + ["graveyard"] * 3,
                         [zones[r] for r in (*own, foreign.ref)])
        self.assertEqual(0, sum(engine.state.players["B"].mana_pool.values()))

    def test_alternative_base_tax_discount_and_floor_set_delve_limit(self):
        session = self.fixture.session(2600702)
        engine = session.engine
        spell, record = self.fixture.add_real_card(session, "Gurmag Angler")
        own = self.fixture.graveyard_cards(engine, 7, exclude_refs=(spell.ref,))
        engine.state.players["B"].mana_pool["B"] = 1
        program = next(iter(engine.semantics.programs_for_oracle(record.oracle_id)), None)
        self.assertIsNotNone(program)
        # Supply the external cost facts at their query boundaries. Leave
        # total construction, price selection, and payment validation live.
        base = {"id": "alternate", "kind": "alternate", "requirements": {"GENERIC": 1, "B": 1}}

        def options(count=None):
            return build_cast_cost_options(
                engine, "B", spell, program, alternative_base=base, hint=count is None,
                response={} if count is None else {"delve_cards": list(own[:count])},
            )

        for tax, discount, floor, limit in (
            (0, 0, 0, 1), (2, 0, 0, 3), (2, 4, 0, 0), (2, 4, 3, 2),
        ):
            with (
                self.subTest(tax=tax, discount=discount, floor=floor),
                patch("quorune.commander_cast_counts.command_zone_tax", return_value=tax),
                patch("quorune.rules.casting.static_modifiers.fixed_generic_reduction",
                      return_value=discount),
                patch("quorune.semantic_runtime.cast_costs.active_spell_mana_floor",
                      return_value=floor),
            ):
                before = authoritative_state_hash(engine.state)
                offer, = options()
                schema = offer.to_dict()["choice_schema"]["delve_cards"]
                self.assertEqual(limit, schema["maximum"])
                self.assertFalse(options(limit + 1))
                if limit:
                    self.assertFalse(options(limit - 1))
                price, = options(limit)
                plan = price.to_dict()["delve_payment"]
                self.assertEqual(limit, plan["original_requirements"]["GENERIC"])
                self.assertEqual(0, plan["remaining_requirements"]["GENERIC"])
                self.assertEqual(1, plan["remaining_requirements"]["B"])
                self.assertEqual(before, authoritative_state_hash(engine.state))
