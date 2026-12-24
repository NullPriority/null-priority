from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

import test_paid_entry_copy as fixtures
from quorune.paid_entry_copy_model import PaidEntryCopySpec
from quorune.record import authoritative_state_hash
from quorune.replicate_model import REPLICATE_HANDLER
from quorune.rules.casting import paid_entry_copy_costs as entry, replicate_costs as repeat
from quorune.rules.casting.additional_tap_costs import TeamworkDeclaration, validate_fixed_tap_payment
from quorune.rules.casting.costs import _initial_options


class Payments(TestCase):
    def setUp(self):
        self.zero = dict.fromkeys(("GENERIC", *"WUBRGC"), 0)
        self.base = {"id": "cast", "requirements": self.zero}

    def test_repair283_payments_Payments_instances(self):
        for keyword in ("squad", "offspring"):
            specs = tuple(PaidEntryCopySpec(key, dict(self.zero, W=1), keyword) for key in ("x", "y"))
            schema = {"paid_entry_copy": [spec.to_dict() for spec in specs]}
            response = {"cost_option": f"cast+{keyword}:x+{keyword}:y"}
            if keyword == "squad":
                self.assertFalse(entry.expand_paid_entry_copy_costs([self.base], schema, response=response))
                response.update({"squad_count:x": 2, "squad_count:y": 1})
            rows = entry.expand_paid_entry_copy_costs([self.base], schema, response=response)
            chosen, = [row for row in rows if row["id"] == response["cost_option"]]
            self.assertEqual(chosen["requirements"]["W"], 3 if keyword == "squad" else 2)
            with self.assertRaises(ValueError):
                entry.expand_paid_entry_copy_costs([chosen], {})
            with patch.object(entry, "_compiled_specs", return_value=specs):
                entry.validate_paid_entry_copy_commit(None, None, chosen)
                fact = chosen["paid_entry_copy"]
                for ids in (["y", "x"], ["x", "x"]):
                    with self.assertRaises(ValueError):
                        entry.validate_paid_entry_copy_commit(None, None,
                            dict(chosen, paid_entry_copy=dict(fact, instance_id=ids)))
            with patch.object(entry, "_compiled_specs", return_value=specs[:1]):
                with self.assertRaises(ValueError):
                    entry.validate_paid_entry_copy_commit(None, None, chosen)
            self.assertEqual(0, self.zero["W"])

    def test_repair283_payments_Payments_replicate(self):
        record = NS(layout="normal", faces=(), oracle_id="id")
        card = NS(annotations={}, oracle_id="id")
        prog = NS(handlers=[{"handler_id": REPLICATE_HANDLER}])
        host = NS(card_record=lambda _: record, semantic_program_is_current_trusted=lambda _: False,
                  semantics=NS(runtime_handler_programs_for_oracle=lambda *a, **k: [prog]))
        self.assertIsNone(repeat.with_replicate_cost_schema(host, card, {}, suppress_source_costs=False))
        prog.handlers.clear()
        self.assertEqual({}, repeat.with_replicate_cost_schema(host, card, {}, suppress_source_costs=False))
        self.assertFalse(repeat.expand_replicate_costs([self.base], {}, response={"replicate_count:2": 1}))

    def test_branches(self):
        for key in ("teamwork_count", "using_teamwork", "beam_me_up", "beam_me_up_return"):
            forged = {"additional_costs": [{"purpose": key}]}
            self.assertIsNone(_initial_options(None, "A", None, None, forged, hint=False,
                force_without_mana_cost=False, alternative_base=None, suppress_source_costs=False))
            with self.assertRaises(ValueError):
                validate_fixed_tap_payment(None, "A", None, forged)
        self.assertEqual((), validate_fixed_tap_payment(None, "A", None, {"label": "Teamwork"}))
        declared = TeamworkDeclaration(5, True, ())
        self.assertEqual(("B",), declared.conditional_targets(["B"], required=1))
        for invalid in ("B", {"B": True}, None):
            with self.assertRaises(ValueError):
                declared.conditional_targets(invalid, required=1)


class Runtime(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = fixtures.PaidEntryCopyRuntimeTests
        cls.fixture.setUpClass()
        cls.addClassCleanup(cls.fixture.tearDownClass)

    def test_repair283_payments_Runtime_retry(self):
        fixture = self.fixture()
        game = fixture.session(421283)
        source = fixture.add(game.engine, "Rust-Shield Rampager", zone="hand", ref="repair-offspring")
        fixture.prepare(game, mana={"C": 5, "G": 1})
        fixture.checkpoint(game)
        before = authoritative_state_hash(game.state)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(a for a in actions if a.get("card") == source.ref and a["id"].startswith("cast:"))
        paid = next(o for o in action["cost_options"] if "+offspring:" in o["id"])
        for field in ("beam_me_up_return", "using_teamwork", "teamwork_targets", "replicate_count:2"):
            result = game.act("pilot:A", {"action_id": action["id"], "cost_option": paid["id"],
                                           "pay": "auto", field: 1})
            self.assertFalse(result.ok, field)
            self.assertEqual(before, authoritative_state_hash(game.state))
        fixture.cast_offspring(game, source, paid=True)
        fixture.resolve(game)
        self.assertEqual(1, len(fixture.tokens(game, source)))
        fixture.replay(game, load=True)
