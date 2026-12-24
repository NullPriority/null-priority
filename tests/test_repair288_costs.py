from unittest import TestCase

import test_fixed_replicate as fixtures
from quorune.paid_entry_copy_model import MANA_KEYS, PaidEntryCopySpec, entry_payments
from quorune.rules.casting.option_expansion import expand_optional_mana_costs


class Fees(TestCase):
    def test_repair288_costs_Fees_subset(self):
        zero = dict.fromkeys(MANA_KEYS, 0)
        specs = [PaidEntryCopySpec(key, dict(zero, W=1), keyword).to_dict()
                 for key, keyword in (("a", "offspring"), ("b", "offspring"), ("c", "squad"))]
        def price(option, **counts):
            return expand_optional_mana_costs(None, None, [{"id": "cast", "requirements": zero}],
                {"paid_entry_copy": specs}, response={"cost_option": "cast+" + option, **counts})
        second, = price("offspring:b")
        self.assertEqual("b", entry_payments(second["paid_entry_copy"])[0].instance_id)
        both, = price("offspring:b+squad:c", **{"squad_count:c": 3})
        self.assertEqual(4, both["requirements"]["W"])
        for invalid in ("offspring:b+offspring:a", "offspring:b+offspring:b", "offspring:z",
                        "offspring:b+squad:c"):
            self.assertEqual([], price(invalid))
        self.assertEqual(0, zero["W"])


class Commands(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = fixtures.FixedReplicateRuntimeTests
        cls.fixture.setUpClass()
        cls.addClassCleanup(cls.fixture.tearDownClass)

    def test_repair288_costs_Commands_retry(self):
        fixture = self.fixture()
        session = fixture.session(70256288)
        source = fixture.add(session.engine, "Pyromatics", zone="hand", ref="pay288")
        fixture.prepare(session, mana={"C": 2, "R": 2})
        fixture.checkpoint(session)
        for claim in ({"handler_id": "casting.additional.teamwork.v1"},
                      {"condition": "cast.used_teamwork"},
                      {"count_parameter": "cast.using_teamwork_count"},
                      {"base_cost_option": "cast+beam-me-up:1"},
                      {"choice_field": "beam_me_up_return"}):
            fixture.reject(session, "cast:" + source.ref, targets=["D"], pay="auto",
                           choice_schema={"choices": [claim]})
        fixture.replicated_cast(session, source, 1, ["D"])
        self.assertEqual(1, session.state.stack[-1].context["copy_count"])
        fixture.replay(session, load=True)
