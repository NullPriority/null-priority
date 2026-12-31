from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from quorune.rules.casting import proposal as p
from quorune.rules.temporary_cast_timing import TEMPORARY_CAST_TIMING_FIELD
from quorune.cast_timing import SURCHARGE_FLASH_OPTION_FIELD
from quorune.rules.casting.offering_costs import OFFERING_FIELD
from quorune.rules.tap_creatures_flash_cost import TAP_FLASH_OPTION_FIELD


class CastingConnections(TestCase):
    def test_projected_temporary(self):
        stats = {TEMPORARY_CAST_TIMING_FIELD: {
            "schema_version": 1, "turn_sequence": 4, "scopes": ["creature_spells"]}}
        host = NS(state=NS(players={"A": NS(stats=stats)}, turn_sequence=4))
        card = NS(object_kind="card")
        face = {"type_line": "Sorcery", "name": "Back"}
        with patch("quorune.rules.cross_zone_characteristics.prospective_cross_zone_spell_type_line",
                   return_value="Creature") as project:
            self.assertTrue(p._temporary_spell_permissions(host, "A", card, face, False))
            project.assert_called_once_with(host, card, "A", "Sorcery", include_self_characteristics=True)
            self.assertEqual(face["type_line"], "Sorcery")
            project.return_value = "Artifact"
            self.assertFalse(p._temporary_spell_permissions(host, "A", card, {"type_line": "Creature"}, True))
            self.assertFalse(project.call_args.kwargs["include_self_characteristics"])

    def test_two_conditional_prices(self):
        options = (NS(to_dict=lambda: {}), NS(to_dict=lambda: {OFFERING_FIELD: {"ref": "1"}}),
                   NS(to_dict=lambda: {SURCHARGE_FLASH_OPTION_FIELD: {"generic": 2}}))
        tap_paid = NS(to_dict=lambda: {TAP_FLASH_OPTION_FIELD: {"refs": ["2"]}})
        with (patch("quorune.compiled_cast_timing.compiled_mana_surcharge_flash_spec"),
              patch("quorune.rules.casting.offering_costs.compiled_offering_spec"),
              patch("quorune.rules.tap_creatures_flash_cost.compiled_tap_permanents_flash_spec",
                    return_value=None) as tap_flash,
              patch.object(p, "compiled_sneak_timing_permissions", return_value=()),
              patch.object(p, "_combined_cast_timing_permissions", return_value=()) as permissions,
              patch("quorune.cast_timing.cast_timing_is_legal", return_value=False) as timing):
            args = (NS(state=NS(active_player="B", phase="main", step="main", combat=None)), "A", object(), None, "Creature", options)
            self.assertEqual(p._timed_prices(*args, skip=False), options[1:])
            self.assertFalse(permissions.call_args.kwargs["include_surcharge"])
            self.assertFalse(permissions.call_args.kwargs["include_offering"])
            self.assertFalse(permissions.call_args.kwargs["include_tap_flash"])
            self.assertEqual(p._timed_prices(*args[:-1], options + (tap_paid,), skip=False), options[1:])
            tap_flash.return_value = object()
            self.assertEqual(p._timed_prices(*args[:-1], options + (tap_paid,), skip=False),
                             options[1:] + (tap_paid,))
            timing.return_value = True
            self.assertEqual(p._timed_prices(*args, skip=False), options)

    def test_alternative_identity(self):
        fist, evoke = NS(option_id="fist"), NS(option_id="evoke")
        request = NS(cost_option_id="evoke")
        def select(*options):
            return p._selected_cost_option(request, options, card_name="Test",
                                           mana_cost="{3}", strict_mana=True)
        self.assertIs(select(fist, evoke), evoke)
        with self.assertRaises(p.CastProposalError):
            select(fist, evoke, NS(option_id="evoke"))
        request.cost_option_id = "fist+evoke"
        with self.assertRaises(p.CastProposalError):
            select(fist, evoke)

    def test_face_down_single_base(self):
        request = NS(cast_method="morph", authorized_cost_option=None)
        base, suppress = p._rules_authorized_cost_base(request, object())
        self.assertTrue(suppress)
        self.assertEqual(base["requirements"]["GENERIC"], 3)
        self.assertEqual(base, p._face_down_price("morph"))
        request.authorized_cost_option = {"id": "free"}
        with self.assertRaises(p.CastProposalError):
            p._rules_authorized_cost_base(request, object())

    def test_absent_payment(self):
        request = NS(cost_option_id="normal")
        def select(cost, *options):
            return p._selected_cost_option(request, options, card_name="Test",
                                           mana_cost=cost, strict_mana=True)
        with self.assertRaises(p.CastProposalError) as caught:
            select("")
        self.assertEqual(caught.exception.status, "unpayable")
        normal = NS(option_id="normal")
        self.assertIs(select("{0}", normal), normal)
        request.cost_option_id = "without_mana_cost"
        free = NS(option_id=request.cost_option_id)
        self.assertIs(select("", free), free)
