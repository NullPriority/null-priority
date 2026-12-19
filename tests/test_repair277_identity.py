import unittest
from types import SimpleNamespace
from unittest.mock import patch

from common import ROOT
from quorune.compiler.keyword_templates import keyword_mechanics
from quorune.rules.casting import casualty_costs
from quorune.casualty_model import FixedCasualtySpec
from quorune.rules.entry_cast_information import stack_spell_used_escape
from quorune.cast_lifecycles import compile_fixed_cast_lifecycle
from quorune.rules.trigger_condition_values import _extended_action_condition_actual
from quorune.permanent_designations import INFINITY_SOURCE_FIELD


class IdentityTests(unittest.TestCase):
    def test_infinity_source(self):
        source = SimpleNamespace(zone="battlefield", face_down=False, phased_out=False,
                                 harnessed=True, logical_object_id="stone@2")
        condition = dict(field=INFINITY_SOURCE_FIELD, op="truthy", value=True)
        def held(identity):
            return _extended_action_condition_actual(
                None, condition, source=source, context={"source_logical_object_id": identity})
        self.assertEqual((True, True), held("stone@2"))
        self.assertEqual((True, False), held("stone@1"))
        source.face_down = True
        self.assertEqual((True, False), held("stone@2"))

    def test_escape_method(self):
        line = "Escape\u2014{5}{G}{G}, Exile four other cards from your graveyard."
        method = compile_fixed_cast_lifecycle(material_line=line, oracle_line=line, line_index=0)
        item = SimpleNamespace(kind="spell", context={"cast_origin": "graveyard",
                                                    "fixed_cast_lifecycle": method.to_dict()})
        self.assertTrue(stack_spell_used_escape(item))
        item.context["cast_origin"] = "hand"
        self.assertFalse(stack_spell_used_escape(item))
        with self.assertRaises(ValueError):
            stack_spell_used_escape(item, strict_origin=True)
        item.context["cast_origin"] = "graveyard"
        item.kind = "spell_copy"
        self.assertFalse(stack_spell_used_escape(item))

    def test_equal_casualty_order(self):
        specs = tuple(FixedCasualtySpec(name, 2) for name in ("first", "second"))
        with patch.object(casualty_costs, "compiled_casualty_specs", return_value=specs), \
                patch.object(casualty_costs, "_eligible", return_value=("bear", "wolf")):
            options = casualty_costs.expand_casualty_options(
                None, "A", None, [{"id": "normal"}], suppress_source_costs=False,
                mechanics=(), mandatory=())
            option = options[-1]
            option["additional_costs"] = option.pop("_additional_option_costs")
            self.assertTrue(casualty_costs.finalize_casualty_option(None, "A", None, option, hint=True))
            option["casualty_spec"].reverse()
            self.assertFalse(casualty_costs.finalize_casualty_option(None, "A", None, option, hint=True))
            self.assertNotIn("casualty_paid", option)

    def test_exact_label(self):
        from quorune.compiler.keyword_templates import keyword_query_qualifier
        self.assertEqual(("creature", "keywords_all", "first strike"),
                         keyword_query_qualifier("creature with a first strike ability"))
        with self.assertRaises(ValueError):
            keyword_query_qualifier("creature with a first \u017ftrike ability")

    def test_compact_ward(self):
        self.assertEqual(("ward",), keyword_mechanics(
            "Ward {X},where X is the number of experience counters you have", ("Ward",)))
        self.assertIsNone(keyword_mechanics("Ward {1}{X}", ("Ward",)))

    def test_compact_variants(self):
        self.assertEqual(("hexproof from black", "hexproof from red", "flying"),
                         keyword_mechanics("Hexproof from black,and from red,Flying", ("Hexproof",)))
        self.assertIsNone(keyword_mechanics("Hexproof from black,and from purple", ("Hexproof",)))
