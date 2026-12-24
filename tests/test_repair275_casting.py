"""CR 702 cast evidence boundaries, using only local synthetic records."""
from copy import deepcopy
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from quorune.characteristic_evaluation import type_parts
from quorune.entry_counter_model import EntryCounterError, IntrinsicEntryCounter
from quorune.evoke import evoke_payment_marker
from quorune.flashback import flashed_back_leave_replacement
from quorune.hand_exile_evoke_model import HandExileEvokeSpec
from quorune.model import CardInstance
from quorune.replicate import replicate_trigger_items, validated_replicate_trigger
from quorune.replicate_model import FixedManaReplicateSpec
from quorune.rules.casting import replicate_costs as prices
from quorune.rules.casting.commit import _mark_compleated_choices
from quorune.rules.casting.costs import _with_evoke_cost
from quorune.rules.casting.flashback_grants import (
    is_flashback_cast_option, legal_flashback_result, validate_flashback_commit,
)
from quorune.semantic_runtime.zone_replacements import _compleated_entry
from quorune.zone_object_state import mark_card_flashed_back


class CastingTests(TestCase):
    def test_compleated(self):
        record = NS(keywords=("Compleated",))
        data = {"keywords": record.keywords}
        loyalty = IntrinsicEntryCounter("loyalty", 5, "planeswalker", "306.5b")
        for life, expected in ((0, 5), (2, 3), (4, 1), (6, 0)):
            card = NS(annotations={}, logical_object_id="current")
            option = {"pay_life": 4}
            if life:
                option["printed_phyrexian_life"] = life
            _mark_compleated_choices(card, record, option)
            self.assertEqual(expected, _compleated_entry(card, data, (loyalty,))[0].amount)
            self.assertEqual((), _compleated_entry(card, data, ()))
            self.assertEqual((loyalty,), _compleated_entry(card, {}, (loyalty,)))
        before = deepcopy(card.annotations)
        with self.assertRaises(ValueError):
            _mark_compleated_choices(card, record, {"printed_phyrexian_life": 3})
        self.assertEqual(before, card.annotations)
        card.logical_object_id = "returned"
        with self.assertRaises(EntryCounterError):
            _compleated_entry(card, data, (loyalty,))

    def test_flashback(self):
        option = {"id": "flashback+replicate:a", "flashback_fingerprint": "current", "source_zone": "graveyard"}
        self.assertTrue(is_flashback_cast_option(option))
        self.assertTrue(legal_flashback_result(option, "Kindred Instant"))
        self.assertTrue(legal_flashback_result(option, "Sorcery"))
        self.assertFalse(legal_flashback_result(option, "Creature"))
        self.assertFalse(is_flashback_cast_option({"id": "normal"}))
        with patch("quorune.rules.casting.flashback_grants.compiled_fixed_mana_flashback_spec",
                   return_value=NS(fingerprint="current")):
            for identity in ("flashback+replicate:a", "kicker"):
                validate_flashback_commit(None, "A", None, dict(option, id=identity),
                                          origin="graveyard", face=None, x_value=None)
            with self.assertRaises(ValueError):
                validate_flashback_commit(None, "A", None, dict(option, flashback_fingerprint="old"),
                                          origin="graveyard", face=None, x_value=None)
        card = CardInstance("o", "r", "oracle", "Spell", "A", "A", "stack")
        self.assertIsNone(flashed_back_leave_replacement(card))
        mark_card_flashed_back(card)
        effect = flashed_back_leave_replacement(card)
        self.assertEqual(["exile"], list(effect.conditions["destination"]["not_in"]))
        self.assertEqual("exile", effect.operations[0].value)
        card.zone = "hand"
        self.assertIsNone(flashed_back_leave_replacement(card))

    def test_evoke(self):
        spec = HandExileEvokeSpec("ab1", 0, "G", "a" * 64)
        record = NS(keywords=("Evoke",), oracle_id="green")
        legacy = {"id": "evoke", "kind": "alternate", "requirements": {},
                  "evoke_payment": evoke_payment_marker(),
                  "exile_from_hand": {"colors_any": ["G"], "exclude_source": True}}
        def quote(*rows):
            return _with_evoke_cost(None, record, None, {"alternate_costs": list(rows)},
                                    normalize_reviewed=True, suppress_source_costs=False)
        with patch("quorune.rules.casting.costs.compiled_evoke_specs", return_value=(spec,)):
            self.assertEqual(quote(), quote(legacy))
            self.assertEqual(spec.fingerprint, quote(legacy)["alternate_costs"][0]["evoke_fingerprint"])
            self.assertIsNone(quote(legacy, legacy))
            self.assertIsNone(quote(dict(legacy, evoke_payment=None)))
            self.assertIsNone(quote(dict(legacy, requirements={"G": 1})))
            self.assertNotIn("evoke_fingerprint", legacy)

    def test_replicate(self):
        vector = dict.fromkeys(("GENERIC", "W", "U", "B", "R", "G", "C"), 0)
        specs = (FixedManaReplicateSpec("first", dict(vector, U=1)),
                 FixedManaReplicateSpec("second", dict(vector, R=2)))
        base = {"id": "printed", "requirements": vector}
        card = NS(object_id="source")
        with patch.object(prices, "compiled_replicate_specs", return_value=specs):
            schema = prices.with_replicate_cost_schema(None, card, {}, suppress_source_costs=False)
            def quote(a, b):
                return prices.expand_replicate_costs([base], schema,
                    response={"replicate_count_1": a, "replicate_count_2": b})
            paid, = quote(1, 2)
            self.assertEqual(dict(vector, U=1, R=4), paid["requirements"])
            self.assertEqual([paid], quote(1, 2))
            self.assertEqual([base], quote(0, 0))
            self.assertEqual([], quote(True, 2))
            self.assertEqual([], quote(1, -1))
            self.assertEqual(1, len(prices.validate_replicate_commit(None, card, quote(1, 0)[0])))
            self.assertEqual("second", prices.validate_replicate_commit(None, card, quote(0, 2)[0])[0][0].instance_id)
            spell = NS(context=prices.replicate_cast_context(paid), controller="A", label="Spell")
            refs = iter(("S1", "S2"))
            host = NS(seats=list("ABCD"), _next_ref=lambda _: next(refs), _stable_runtime_id=lambda _, ref: ref,
                      _spell_copy_characteristics=lambda card: {"type_line": "Instant"}, _type_parts=type_parts)
            with patch("quorune.replicate.spell_copy_template", return_value={"public": True}):
                triggers = list(replicate_trigger_items(host, spell=spell, card=card, program=None))
            self.assertEqual([1, 2], [validated_replicate_trigger(t)[0] for t in triggers])
            self.assertTrue(all(t.visibility == list("ABCD") for t in triggers))
            triggers.pop(0)
            self.assertEqual(2, validated_replicate_trigger(triggers[0])[0])
            first, second = paid["replicate_paid"]["instances"]
            for bad in ([second, first], [first, first], [dict(first, cost_fingerprint="0" * 64)]):
                with self.assertRaises(ValueError):
                    prices.validate_replicate_commit(None, card,
                        {"replicate_paid": {"schema_version": 2, "instances": bad}})
        with patch.object(prices, "compiled_replicate_specs", return_value=specs[:1]):
            schema = prices.with_replicate_cost_schema(None, card, {}, suppress_source_costs=False)
            option, = prices.expand_replicate_costs([base], schema, response={"replicate_count": 2})
            self.assertEqual(specs[0].payment_fact(2), option["replicate_paid"])
