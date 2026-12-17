from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

import test_fixed_replicate as fixtures
from quorune import compiled_kicker as kicker
from quorune.paired_kicker import paired_kicker_spec
from quorune.rules.casting.additional_tap_costs import validate_fixed_tap_payment
from quorune.rules.casting.costs import _finalize_option


class Costs(TestCase):
    def test_repair285_cost_Costs_expanded(self):
        for claim in ({"id": "cast+teamwork:1"}, {"condition": "used_teamwork"},
                      {"count_parameter": "using_teamwork_count"}, {"payment": "beam-me-up"},
                      {"requires": "beam_me_up_return"}, {"id": "cast+sticker_kicker"}):
            with self.assertRaises(ValueError):
                validate_fixed_tap_payment(None, "A", None, claim)
            for hint in (False, True):
                self.assertIsNone(_finalize_option(None, "A", None, {}, None, [claim], [], {},
                    hint=hint, spend_context=None, has_x=False, cast_type_line=None))
        self.assertEqual((), validate_fixed_tap_payment(None, "A", None,
            {"label": "Beam me up", "id": "cast+offspring:teamwork", "targets": ["teamwork"]}))

    def test_repair285_cost_Costs_retained(self):
        source = NS(object_id="s", oracle_id="o")
        host = NS(state=NS(cards={"s": source}))
        event = dict(event="spell.cast", object_id="s", logical_object_id="s@1", controller="A",
                     stack="one", kicked=True, schema_version=10, kicker_fingerprint="a"*64)
        def read(context):
            return kicker.KickerSource.from_cast(host, source, context, controller="A", source_object_id="s")
        self.assertEqual(read(event).oracle_id, "o")
        for change in (dict(schema_version=10.0), dict(kicker_fingerprint=None), dict(kicker_fingerprint="bad")):
            with self.assertRaises(ValueError):
                read({**event, **change})

    def test_repair285_cost_Costs_pair(self):
        line = "Kicker {G} and/or {R}"
        pair = paired_kicker_spec(line)
        record = NS(oracle_id="o", layout="normal", faces=(), keywords=("Kicker",), oracle_text=line)
        program = NS(oracle_id="o", handlers=[{"handler_id": "fixture"}])
        host = NS(card_db=NS(by_oracle_id=lambda oid: record),
                  semantics=NS(runtime_handler_programs_for_oracle=lambda *a, **kw: [program]),
                  semantic_program_is_current_trusted=lambda p: True)
        with patch.object(kicker, "program_has_complete_card_program_admission", return_value=True), patch.object(
                kicker, "default_fixed_mana_kicker_registry") as factory:
            factory.return_value.lower.return_value = [pair]
            self.assertEqual(pair, kicker.printed_kicker_spec(host, "o"))
            for suffix in ("Multikicker {R}", "Flying, multikicker {R}", "Sticker\nkicker {G}"):
                record.oracle_text = line + "\n" + suffix
                self.assertIsNone(kicker.printed_kicker_spec(host, "o"))


class Runtime(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = fixtures.FixedReplicateRuntimeTests
        cls.fixture.setUpClass()
        cls.addClassCleanup(cls.fixture.tearDownClass)

    def test_repair285_cost_Runtime_retry(self):
        fixture = self.fixture()
        session = fixture.session(70256285)
        source = fixture.add(session.engine, "Pyromatics", zone="hand", ref="pay285")
        fixture.prepare(session, mana={"C": 2, "R": 2})
        fixture.checkpoint(session)
        for claim in ({"condition": "using_teamwork_count"}, {"payment": "beam_me_up_return"},
                      {"id": "cast+sticker_kicker:1"}):
            fixture.reject(session, "cast:" + source.ref, targets=["D"], pay="auto",
                           choice_schema={"choices": [claim]})
        fixture.replicated_cast(session, source, 1, ["D"])
        self.assertEqual(1, session.state.stack[-1].context["copy_count"])
        fixture.replay(session, load=True)
