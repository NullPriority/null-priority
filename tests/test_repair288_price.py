import json
import unittest
from pathlib import Path
from scripts.compact_ci_dependencies import read_card_fixture
from tempfile import TemporaryDirectory


class PriceTests(unittest.TestCase):
    def fixture(self, base):
        cls = type("LocalFixture", (base,), {})
        cls.setUpClass()
        self.addCleanup(cls.tearDownClass)
        return cls()

    def database(self, fixture, module, cards, *sources):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name)
        supplement = path / "cards.json"
        supplement.write_text(json.dumps(dict(schema_version=1, cards=cards, rulings=[])), encoding="utf8")
        module.build_fixture_database([*sources, supplement], path / "fixture.sqlite3")
        fixture.db = module.CardDatabase(path / "fixture.sqlite3")
        self.addCleanup(fixture.db.close)

    def test_icon_ingestion(self):
        import test_graveyard_copy_keywords as grave
        f = self.fixture(grave.GraveyardCopyRuntimeTests)
        root = grave.ROOT / "tests/fixtures"
        comparisons = []
        for marked in (False, True):
            rows = []
            for name in ("bound-effect-program-cards", "graveyard-copy-keyword-cards"):
                rows.extend(read_card_fixture(root / (name + ".json"))["cards"])
            for row in rows:
                if row["name"] in ("Generic Bound Plains", "Sacred Cat"):
                    row["tombstone"] = marked
            self.database(f, grave, rows)
            game = f.session(288161)
            cat = f.add(game.engine, "Sacred Cat", zone="graveyard")
            land = f.add(game.engine, "Generic Bound Plains", zone="graveyard", ref="icon-alone")
            action = f.ready(game, cat, {"W": 1})
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            self.assertIn(action, actions)
            self.assertFalse(any(land.ref in row["id"] for row in actions))
            comparisons.append(actions)
        self.assertEqual(*comparisons)

    def test_real_evoke_reduction(self):
        import test_hand_exile_evoke as evoke
        f = self.fixture(evoke.HandExileEvokeRuntimeTests)
        root = evoke.ROOT / "tests/fixtures"
        cards = read_card_fixture(root / "baleful-mastery-cards.json")["cards"]
        self.database(f, evoke, [next(c for c in cards if c["name"] == "Jet Medallion")],
                      root / "bound-effect-program-cards.json", evoke.FIXTURE)
        game, card, pitch, _, wrong, private, victim = f.world(288162, extra=("Sphere of Resistance",))
        self.assertFalse(any(row["id"] == "cast:" + card.ref for row in f.actions(game)))
        f.add(game.engine, "Jet Medallion")
        f.prepare(game, card, {})
        f.checkpoint(game)
        self.assertEqual(0, f.options(game, card)["evoke"]["requirements"]["GENERIC"])
        f.reject(game, dict(action_id="cast:" + card.ref, pay="auto", cost_option="evoke",
                            exile_cards=[wrong.ref]))
        f.cast(game, card, pitch)
        self.assertEqual("exile", game.state.cards[pitch.object_id].zone)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(f.settle(game, discard=victim.ref))
        f.private_replay(game, private)

    def test_fixed_life_contract(self):
        import test_fixed_public_alternative_costs as public
        from quorune.rules.casting.alternative_costs import (
            with_fixed_public_alternative_costs, validate_public_alternative,
        )
        from quorune.rules.casting_additional_cost_groups import FixedLifePaymentAdditionalCost

        f = self.fixture(public.FixedPublicAlternativeCostRuntimeTests)
        game = f.session(288163)
        card = f.add_card(game, name="Alternative Avatar", ref="ALT-COMMANDER",
                          zone="command", is_commander=True)
        f.prepare_main(game)
        life = FixedLifePaymentAdditionalCost(2).to_descriptor()
        schema = {"additional_costs": [life]}
        def quote(costs):
            return with_fixed_public_alternative_costs(
                game.engine, card, costs, suppress_source_costs=False,
            )
        price, = quote(schema)["alternate_costs"]
        self.assertIsNone(quote({"additional_costs": [life, life]}))
        self.assertIsNone(quote({"additional_costs": [dict(life, amount=True)]}))
        def commit(costs):
            validate_public_alternative(
                game.engine, "A", card, dict(price, additional_costs=costs),
                committed_schema=schema, committing=True,
            )
        commit([life])
        for costs in ([], [dict(life, amount=1)]):
            with self.assertRaises(ValueError):
                commit(costs)
