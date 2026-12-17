from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from quorune.compiled_kicker import _matches_printed_kicker
from quorune.paired_kicker import PairedManaKickerSpec
from quorune.paid_entry_copy_model import PaidEntryCopySpec
from quorune.replicate_model import FixedManaReplicateSpec
from quorune.rules.casting import paid_entry_copy_costs as entry, replicate_costs as repeat
from quorune.rules.casting.additional_tap_costs import validate_fixed_tap_payment
from quorune.rules.spell_cast_events import SpellCastEvent, SpellCastEventError


class Payment(TestCase):
    def setUp(self):
        self.zero = dict.fromkeys(("GENERIC", *"WUBRGC"), 0)
        self.base = {"id": "cast", "requirements": self.zero}

    def test_repair278_payment_Payment_entry(self):
        for keyword in ("offspring", "squad"):
            spec = PaidEntryCopySpec("ab1", dict(self.zero, W=1), keyword)
            _, paid = entry.expand_paid_entry_copy_costs([self.base], {"paid_entry_copy": spec.to_dict()})
            with patch.object(entry, "_compiled_specs", return_value=(spec,)):
                entry.validate_paid_entry_copy_commit(None, None, paid)
                for bad in (dict(paid, id="cast"), dict(paid, paid_entry_copy=None),
                            dict(paid, paid_entry_copy=dict(paid["paid_entry_copy"], instance_id="ab2"))):
                    with self.assertRaises(ValueError):
                        entry.validate_paid_entry_copy_commit(None, None, bad)

    def test_repeat(self):
        specs = tuple(FixedManaReplicateSpec(key, dict(self.zero, R=1)) for key in ("one", "two"))
        schema = {"replicate_paid": {"schema_version": 2, "instances": [s.to_dict() for s in specs]}}
        paid, = repeat.expand_replicate_costs([self.base], schema, response={"replicate_count_2": 3})
        with patch.object(repeat, "compiled_replicate_specs", return_value=specs):
            self.assertEqual(3, repeat.validate_replicate_commit(None, None, paid)[0][1]["count"])
            with self.assertRaises(ValueError):
                repeat.validate_replicate_commit(None, None, dict(paid, id="cast+replicate:one"))

    def test_repair278_payment_Payment_teamwork(self):
        self.assertEqual((), validate_fixed_tap_payment(None, "a", None, {"additional_costs": []}))
        for row in ({"additional_costs": [{"kind": "teamwork"}]},
                    {"choice_schema": {"teamwork_declaration": False}},
                    {"target_schema": {"teamwork_targets": []}}):
            with self.assertRaises(ValueError):
                validate_fixed_tap_payment(None, "a", None, row)

    def test_sticker(self):
        pair = PairedManaKickerSpec(("{R}", "{U}"))
        record = NS(keywords=["Kicker"], oracle_text="Kicker {R} and/or {U}")
        self.assertTrue(_matches_printed_kicker(record, pair))
        record.oracle_text += chr(10) + "Flying, sticker kicker {W}"
        self.assertFalse(_matches_printed_kicker(record, pair))

    def test_repair278_payment_Payment_event(self):
        event = SpellCastEvent("r", "s", "s@2", "a", "hand", "stack", ("creature",),
            mana_value=2, owner="a", active_player="a", caster_spell_number=1, kicked=True,
            has_x_cost=False, has_adventure=False, keywords=("kicker",), phase="precombat_main",
            targets=(), creature_target_controllers=(), mana_spent_total=4, schema_version=10,
            kicker_fingerprint="a"*64, physical_card=True)
        wire = event.to_context()
        self.assertEqual(event, SpellCastEvent.from_context(wire))
        for changes in ({"kicker_fingerprint": True}, {"kicked": False},
                        {"schema_version": 8}, {"paired_kicker_paid": None}):
            with self.assertRaises(SpellCastEventError):
                SpellCastEvent.from_context(dict(wire, **changes))
