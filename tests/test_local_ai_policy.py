"""Navigator decisions exercise issued v1 choices across independent mechanics."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

from quorune.local_ai import LocalPilot
from quorune.local_ai_dynamics import PublicTable
from quorune.local_ai_features import enrich_observation
from quorune.local_ai_next import NextPilot
from quorune.local_ai_next_combat import Unit, exchange
from quorune.local_ai_value import FEATURES, predict, table_features
from quorune.local_ai_weights import WEIGHTS
from scripts.tooling_io import write_json
from scripts.train_local_ai import fit, loss, train
from test_local_ai import choose, creature, decision, position, target


def spell(ref, mana, mv, ops, **facts):
    return {"id": ref, "t": "Instant", "m": mana, "mv": mv, "effects": {"spell:front": ops},
            "forecast": {"spell:front": facts}}


def issue(ref, refs=(), *, price=None, fields=None):
    option = dict(id="normal", requirements=price or {"GENERIC": 1})
    if refs:
        option["target_schema"] = {"groups": [target(refs)]}
    if fields:
        option["choice_schema"] = fields
    return dict(id=ref, action="cast", kind="cast", card=ref, cost_options=[option])


class ForecastTests(TestCase):
    def setUp(self):
        self.obs = position()
        self.state = self.obs["state"]
        self.state["turn"].update(step="main", phase="precombat_main")
        self.players = self.state["players"]
        self.me = self.players["A"]
        self.pilot = NextPilot()

    def test_reuse_only_successful_lookup_for_disclosed_definition(self):
        records = []
        data = {"defs": [{"n": "seen", "cid": "01234567"}, {"n": "wrong", "cid": "00000000"}, {"cid": "other"}]}
        record = SimpleNamespace(oracle_id="01234567-1234-1234-1234-123456789abc")
        catalog = SimpleNamespace(lookup=lambda n, *, fuzzy: record)
        op = {"op": "damage", "amount": {"kind": "cast_x_effect_amount", "coefficient": 2}}
        program = SimpleNamespace(ability_id="spell:front", effects=[op], handlers=[],
                                  target_schema={}, active_zone="stack", event="resolve")

        def programs(key):
            records.append(key)
            return [program]

        enrich_observation(data, catalog, SimpleNamespace(programs_for_oracle=programs))
        self.assertEqual([record.oracle_id], records)
        self.assertEqual(2, data["defs"][0]["forecast"]["spell:front"]["damage_x"])
        self.assertFalse(any("forecast" in d for d in data["defs"][1:]))

    def test_public_table_has_no_hands_and_child_does_not_mutate_parent(self):
        board = self.pilot.history.read(self.obs, decision("priority", ["pass"]), True)
        table = PublicTable.from_board(board)
        self.assertFalse(any("hand" in p for p in table.players.values()))
        self.assertEqual(len(FEATURES), len(WEIGHTS))
        self.assertEqual(predict(table_features(board), WEIGHTS), table.probabilities(WEIGHTS))
        child = table.child()
        child.replace("B", "b")
        child.players["C"]["life"] -= 2
        self.assertNotIn("b", child.boards["B"])
        self.assertIn("b", table.boards["B"])
        self.assertEqual(self.players["C"]["life"], table.players["C"]["life"])
        self.assertLess(child.force["B"], table.force["B"])

    def test_variable_size_predictor_is_seat_equivariant(self):
        examples = [({"A": (1.,), "B": (0.,)}, "A", .5),
                    ({"D": (1.,), "A": (0.,), "B": (0.,), "C": (0.,)}, "D", .5)]
        learned = fit(examples, 1, .025, 20)
        self.assertLess(loss(examples, learned), loss(examples, (0.,)))
        table = examples[1][0]
        self.assertEqual(predict(table, learned), predict(dict(reversed(table.items())), learned))
        self.assertAlmostEqual(1., sum(predict(table, learned).values()))

    def test_training_rejects_mixed_inputs_and_excludes_resumed_damage(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            row = {"A": [1.] * len(FEATURES), "B": [0.] * len(FEATURES)}
            entry = dict(outcome="win", source="same", winner="A", features=FEATURES,
                         blocked=0, invalid=0, rows=[row], combat_integrity={"steps": 1, "violations": 0})
            meta = dict(complete=True, source="same", end_source="same", count=3, start=0, wall_s=1.)
            write_json(root / "collection.json", meta)
            for seed in range(3):
                data = {**entry, "seed": seed}
                if seed == 2:
                    data["combat_integrity"] = {"steps": 2, "violations": 1}
                write_json(root / f"game-{seed}.json", data)
            report = train(root, 5)
            self.assertEqual(["game-2.json"], report["excluded"])
            self.assertEqual((1, 1), (report["training_deals"], report["validation_deals"]))
            write_json(root / "game-1.json", {**entry, "seed": 1, "source": "different"})
            with self.assertRaisesRegex(ValueError, "Mixed"):
                train(root, 5)
            write_json(root / "collection.json", {**meta, "complete": False})
            with self.assertRaisesRegex(ValueError, "completed"):
                train(root, 5)

    def test_mana_rock_that_cannot_be_cast_is_not_a_second_land(self):
        self.me["hand"] = [{"id": "w", "t": "Land", "produced_mana": ["W"]},
                           *[{"id": str(i), "t": "Artifact", "m": "{2}", "mv": 2} for i in range(6)]]
        request = decision("mulligan.declare", ["keep", "mulligan"], mulligan_reason_required=False,
                           signals={"functional_baseline": True, "cheap_mana": 4, "lands": 1})
        self.assertEqual("keep", choose(LocalPilot(), self.obs, request).action_id)
        self.assertEqual("mulligan", choose(self.pilot, self.obs, request).action_id)
        request["ctx"]["mulligan_reason_required"] = True
        self.assertEqual("keep", choose(self.pilot, self.obs, request).action_id)

    def test_temporary_mana_for_two_damage_spells_or_pass_if_no_followup(self):
        self.me.update(mana={"R": 2}, hand=[spell("r", "{1}{R}", 2, {"mana": 3}, produce="R", quantity=3)])
        ritual = issue("r", price={"R": 1, "GENERIC": 1})
        self.assertEqual("pass", choose(self.pilot, self.obs, decision("priority", ["pass", ritual])).action_id)
        self.players["C"]["life"] = 6
        offers = []
        for r, amount, price in (("one", 2, 1), ("two", 4, 2)):
            self.me["hand"].append(spell(r, "{R}", price, {"damage": amount}))
            offers.append(issue(r, ["C"], price={"R": 1, "GENERIC": price - 1}))
        actual = choose(self.pilot, self.obs, decision("priority", ["pass", *offers, ritual]))
        self.assertEqual("r", actual.action_id)
        self.assertEqual([], actual.actions)

    def test_choose_both_sacrifice_and_target_of_emergency_response(self):
        self.me.update(life=2, mana={"R": 2}, bf=[creature("weak", 2, 2), creature("big", 7, 4)],
                       hand=[spell("throw", "{1}{R}", 2, {"damage": 1}, damage_sacrifice=1)])
        self.players["B"]["life"] = 6
        self.players["C"]["life"] = 1
        self.state["stack"] = [{"id": "threat", "kind": "spell", "ctl": "B", "targets": ["A"],
                                "effects": {"spell:front": {"damage": 3}}}]
        fields = {"sacrifice_cards": {"type": "object_ref_array", "count": 1,
                                      "payment": "sacrifice", "legal_refs": ["weak", "big"]}}
        request = decision("priority", ["pass", issue("throw", ["C", "B", "A"], fields=fields)])
        original = deepcopy((self.obs, request))
        move = choose(self.pilot, self.obs, request)
        self.assertEqual("throw", move.action_id)
        self.assertEqual(["big"], move.choices["sacrifice_cards"])
        self.assertEqual({"t": ["B"]}, move.choices["targets"])
        self.assertGreater(self.pilot.last_metrics["alternatives"], 0)
        self.assertEqual(original, (self.obs, request))
        self.assertIsNone(self.pilot.scorer.board)

    def test_one_card_can_change_the_recipient_of_a_draw_and_life_spell(self):
        self.me.update(life=7, hand=[spell("draw", "{B}{B}", 2, {"draw": 2, "lose_life": 2}, target_draws=True)])
        req = decision("priority", ["pass", issue("draw", ["C", "A", "B"])])
        self.assertEqual(["A"], choose(self.pilot, self.obs, req).choices["targets"]["t"])
        self.players["C"]["life"] = 2
        self.assertEqual(["C"], choose(self.pilot, self.obs, req).choices["targets"]["t"])

    def test_ownership_and_existing_counter_quantity_matter(self):
        own = creature("seed", 3, 3, ctr={"+1/+1": 3})
        self.me["bf"].extend([own, creature("grow", 1, 4, effects={"ability:ab1": {"double_counters_on_targets": 0}})])
        self.players["C"]["bf"][0]["ctr"] = {"+1/+1": 5}
        activate = {"id": "grow", "action": "activate", "source": "grow", "ability": "ab1",
                    "cost_summary": {"tap": 1}, "target_schema": {"groups": [target(["a", "c", "seed"])]}}
        req = decision("priority", ["pass", activate])
        self.assertEqual(["seed"], choose(self.pilot, self.obs, req).choices["targets"]["t"])
        own["ctr"].clear()
        self.assertEqual("pass", choose(NextPilot(), self.obs, req).action_id)

    def test_first_strike_deathtouch_and_double_strike_trample(self):
        defender = Unit.read(creature("guard", 9, 3, k=["Deathtouch"]))
        fighter = Unit.read(creature("striker", 4, 1, k=["Double strike", "Trample"]))
        hit = exchange(fighter, [defender])
        self.assertEqual(5, hit.damage)
        self.assertEqual(0, hit.lost)
        self.assertGreater(hit.killed, 0)
        ordinary = Unit.read(creature("body", 5, 12))
        self.assertGreater(exchange(ordinary, [defender]).lost, 0)

    def test_budget_independent_of_number_of_extra_targets(self):
        self.me["hand"] = [spell("effect", "{R}", 1, {"damage": 1})]
        self.players["B"]["bf"] = [creature(f"enemy{n}", 1, 1) for n in range(80)]
        refs = [row["id"] for row in self.players["B"]["bf"]]
        req = decision("priority", ["pass", issue("effect", refs)])
        for cap in (0, 4, 24, 128):
            pilot = NextPilot(max_expansions=cap)
            self.assertIn(choose(pilot, self.obs, req).action_id, {"pass", "effect"})
            self.assertLessEqual(pilot.last_metrics["expansions"], cap)
            self.assertEqual(cap, pilot.max_expansions)
            self.assertIsNone(pilot.scorer.board)
