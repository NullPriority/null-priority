import unittest
from types import SimpleNamespace
from unittest.mock import patch

from quorune.characteristic_evaluation import type_parts
from quorune.compiler.token_templates import fixed_token_creation_effect_template
from quorune.token_creation import (
    TokenCreationError, TokenCreationOrigin, _preflight_aura_token_specs,
    _prohibited_token_types, preview_token_creation,
)
from tests.test_impl255_25 import SEATS, token_multiplier


class TokenConnections(unittest.TestCase):
    def setUp(self):
        self.host = SimpleNamespace(
            active_seats=SEATS, _type_parts=type_parts, _require_seat=lambda *args, **kwargs: None,
            _semantic_event_sources=lambda **kwargs: (), apnap_order=lambda: SEATS,
            state=SimpleNamespace(
                players={"C": SimpleNamespace(zones={"battlefield": []})},
                predefined_token_name_version=1, revision=0, event_sequence=0,
            ),
        )

    def preview(self, name="", **values):
        return preview_token_creation(self.host, "C", name=name, quantity=1,
                                      attacking_groups=(), **values).specs

    def test_kindred_matrix(self):
        for kind in ("artifact", "battle", "creature", "enchantment", "land", "planeswalker"):
            self.assertFalse(_prohibited_token_types({"kindred", kind}))
        for kind in ("instant", "sorcery", "kindred"):
            self.assertTrue(_prohibited_token_types({"kindred", kind}))

    def test_final_replacement_filter(self):
        specs = ({"name": "spell"}, {"name": "allowed", "battle_protector": None})
        self.host._effective_card_data = lambda card: {"type_line": card}
        with patch("quorune.token_creation._preview_token_for_preflight",
                   side_effect=[("Kindred Instant", None), ("Artifact", None)]) as preview:
            self.assertEqual((specs[1],), _preflight_aura_token_specs(self.host, "C", specs))
            self.assertEqual(2, preview.call_count)

    def test_predefined_isolation(self):
        def make(rider):
            return fixed_token_creation_effect_template(
                "Create a Map token" + rider + ".").effect["characteristics"]
        bonus = make(" with indestructible")
        self.assertEqual(["Indestructible"], bonus["keywords"])
        self.assertEqual("one_tap_sac_explore_controlled_creature_v1", bonus["activated_ability_profile"])
        bonus["keywords"].append("Flying")
        self.assertNotIn("keywords", make(""))
        self.assertEqual(["Indestructible"], make(" with indestructible")["keywords"])

    def test_profile_precedence(self):
        with patch("quorune.token_creation_identity.lookup_runtime_alias",
                   side_effect=AssertionError("unexpected Oracle fallback")):
            for name in ("Powerstone", "Map", "Lander", "Mutagen", "Junk", "Vibranium"):
                spec, = self.preview(name)
                self.assertEqual(name + " Token", spec["name"])
                self.assertTrue(spec["characteristics"]["activated_abilities"])
            custom, = self.preview("Map", characteristics={"type_line": "Creature", "power": "1"})
            self.assertNotIn("activated_abilities", custom["characteristics"])

    def test_snapshot_authority(self):
        model = dict(oracle_id="old", printed_name="Old", annotations={},
                     characteristics={"type_line": "Creature"})
        args = dict(copy_source_zone="exile", copy_of="departed")
        self.assertEqual(1, len(self.preview(copy_snapshot=model, **args)))
        with self.assertRaises(TokenCreationError):
            self.preview(copy_snapshot={}, **args)
        model["characteristics"]["type_line"] = "Sorcery"
        self.assertEqual((), self.preview(copy_snapshot=model, **args))

    def test_origin_propagation(self):
        with patch("quorune.token_creation._token_replacement_effects",
                   return_value=(token_multiplier(),)):
            for origin, count in ((TokenCreationOrigin.NONEFFECT, 1),
                                  (TokenCreationOrigin.REPLACEMENT, 2),
                                  (TokenCreationOrigin.PREVENTION, 2)):
                self.assertEqual(count, len(self.preview("Seed", origin=origin,
                    characteristics={"type_line": "Creature"})))

    def test_absent_recipe_model(self):
        from quorune.token_copy_runtime import apply_copy_recipe
        from quorune.token_copy_recipes import TokenCopyRecipeSpec

        self.host.state.stack = [SimpleNamespace(ref="stack", controller="C")]
        effect = {"copy_spec": TokenCopyRecipeSpec("event_object").to_dict(),
                  "_runtime_source": {"stack_ref": "stack"}}
        with patch("quorune.token_copy_runtime.copy_reference_snapshot", return_value=None):
            self.assertEqual([], apply_copy_recipe(self.host, effect, actor="C", reason="copy"))
        with self.assertRaises(TokenCreationError):
            apply_copy_recipe(self.host, effect, actor="C", reason="copy",
                              bound_reference={"snapshot": {}, "zone": "battlefield"})
