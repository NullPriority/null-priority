import scenario_protocol_fixture as scenario
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from common import ROOT
import test_fixed_replicate as fixtures
from quorune import compiled_kicker as kicker
from quorune.kicker import compile_fixed_mana_kicker
from quorune.paired_kicker import paired_kicker_spec
from quorune.rules.casting.replicate_costs import expand_replicate_costs


class PaymentTests(unittest.TestCase):
    def test_printed_recheck(self):
        text = "Kicker {G}"
        fixed = compile_fixed_mana_kicker(material_line=text, oracle_line=text, line_index=0)
        pair = paired_kicker_spec("Kicker {G} and/or {R}")
        record = NS(oracle_id="o", layout="normal", faces=(), keywords=("Kicker",), oracle_text=text)
        program = NS(oracle_id="o", handlers=[{"handler_id": "fixture"}])
        host = NS(card_db=NS(by_oracle_id=lambda oid: record),
                  semantics=NS(runtime_handler_programs_for_oracle=lambda *a, **kw: [program]),
                  semantic_program_is_current_trusted=lambda p: True)
        with patch.object(kicker, "program_has_complete_card_program_admission", return_value=True), patch.object(
                kicker, "default_fixed_mana_kicker_registry") as factory:
            registry = factory.return_value
            registry.lower.return_value = [fixed]
            self.assertEqual(fixed, kicker.printed_kicker_spec(host, "o"))
            for suffix in ("Flying, Kicker {R}", "Flying. Sticker kicker {R}"):
                record.oracle_text = text + "\n" + suffix
                self.assertIsNone(kicker.printed_kicker_spec(host, "o"))
            registry.lower.return_value = [pair]
            record.oracle_text = "Kicker {G} and/or {R}"
            self.assertEqual(pair, kicker.printed_kicker_spec(host, "o"))
            record.oracle_text = "Kicker {R} and/or {G}"
            self.assertIsNone(kicker.printed_kicker_spec(host, "o"))

    def test_no_prepaid_base(self):
        base = {"id": "normal"}
        self.assertEqual([base], expand_replicate_costs([base], {}))
        with self.assertRaises(ValueError):
            expand_replicate_costs([dict(base, replicate_paid={})], {})


class SessionTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    runtime = fixtures.FixedReplicateRuntimeTests
    setUpClass = classmethod(runtime.setUpClass.__func__)
    tearDownClass = classmethod(runtime.tearDownClass.__func__)
    session = runtime.session
    add = runtime.add
    checkpoint = runtime.checkpoint
    prepare = runtime.prepare
    reject = runtime.reject
    replay = runtime.replay
    replicated_cast = runtime.replicated_cast

    def test_nested_declarations_rollback(self):
        session = self.session(70256082)
        source = self.add(session.engine, "Pyromatics", zone="hand", ref="pay282")
        scenario.prepare_checkpoint(self, session, mana={"C": 2, "R": 2})
        for claim in ({"field": "using_teamwork"}, {"kind": "teamwork"}, {"teamwork_power": 4}):
            self.reject(session, "cast:" + source.ref, targets=["D"], pay="auto",
                        choice_schema={"choices": [claim]})
        self.replicated_cast(session, source, 1, ["D"])
        self.assertEqual(1, session.state.stack[-1].context["copy_count"])
        self.replay(session, load=True)
