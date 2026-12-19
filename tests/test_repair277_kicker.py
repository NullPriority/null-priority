from types import SimpleNamespace as NS
from unittest import TestCase

import test_impl255_30 as bargain
from quorune.compiled_kicker import KickerReceipt, KickerSource, _matches_printed_kicker
from quorune.paired_kicker import PairedKickerPaid, PairedManaKickerSpec
from quorune.rules.action_proposals import freeze_json
from quorune.rules.casting.additional_tap_costs import validate_fixed_tap_payment
from quorune.rules.casting.target_cardinality import validate_multikicker_target_commit


class Contracts(TestCase):
    def test_bargain(self):
        program = bargain.compiled(bargain.ONLY)
        card = NS(ref="r", zone_change_counter=1)
        host = NS(state=NS(cards={"c": card}))
        paid = bargain.option(program, True)
        proposal = NS(targets=("r",), target_groups=freeze_json({"target_1": ["r"]}),
                      target_snapshots=freeze_json({"r": {"object_id": "c", "zone_change_counter": 1}}),
                      details=freeze_json({"target_schema_override": paid["target_schema"]}))

        def check(option):
            validate_multikicker_target_commit(program, option, proposal.targets,
                                               proposal=proposal, host=host)

        check(paid)
        card.zone_change_counter += 2
        with self.assertRaises(ValueError):
            check(paid)
        card.zone_change_counter = 1
        proposal.target_groups = freeze_json({"target_0": ["r"]})
        with self.assertRaises(ValueError):
            check(paid)
        proposal.targets = ()
        proposal.target_groups = proposal.target_snapshots = freeze_json({})
        declined = bargain.option(program, False)
        with self.assertRaises(ValueError):
            check(declined)
        proposal.details = freeze_json({"target_schema_override": None})
        check(declined)

    def test_teamwork(self):
        self.assertEqual((), validate_fixed_tap_payment(None, "A", None, {}))
        for key in ("teamwork_threshold", "teamwork_declaration", "using_teamwork", "teamwork_targets"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_fixed_tap_payment(None, "A", None, {key: True})

    def test_repair277_kicker_Contracts_printed(self):
        spec = PairedManaKickerSpec(("{R}", "{U}"))
        record = NS(keywords=["Kicker"], oracle_text="Kicker {R} and/or {U}")
        self.assertTrue(_matches_printed_kicker(record, spec))
        record.keywords.append("Sticker  Kicker")
        self.assertFalse(_matches_printed_kicker(record, spec))
        record.keywords.pop()
        record.oracle_text += chr(10) + "Kicker {G}"
        self.assertFalse(_matches_printed_kicker(record, spec))

    def test_repair277_kicker_Contracts_ordinal(self):
        spec = PairedManaKickerSpec(("{R}", "{R}"), 2)
        source = KickerSource("s", "s@1", "printed")
        paid = PairedKickerPaid(spec.fingerprint, spec.prices, 2, 2)
        receipt = KickerReceipt.from_pair(source, spec, paid)
        link = dict(ability_id="paired-kicker", fingerprint=spec.fingerprint)
        self.assertTrue(receipt.linked_to(source, ordinal=2, **link))
        self.assertFalse(receipt.linked_to(source, ordinal=1, **link))
        self.assertFalse(receipt.linked_to(KickerSource("s", "s@2", "printed"), ordinal=2, **link))
