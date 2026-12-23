import scenario_protocol_fixture as scenario
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
import test_cascade_rules as cascade
import test_chosen_creature_type_temporary_modifiers as morph
from quorune.compiler.battlefield_cascade_grants import battlefield_cascade_grant_handler
from quorune.errors import GameRuleError
from quorune.rules.land_play_permissions import selected_land_play_permission
from quorune.rules.source_land_plays import source_land_offer_variants
from quorune.semantic_runtime import battlefield_cascade_grants as grants


class LandSelectionTests(unittest.TestCase):
    def test_only_matching_face_can_skip_shared_grant(self):
        forest = {"name": "Trees"}
        island = {"name": "Waves"}
        card = SimpleNamespace(zone="graveyard", owner="A", is_card_object=True)
        state = SimpleNamespace(players={"A": SimpleNamespace(in_game=True)}, active_player="A")
        host = SimpleNamespace(state=state, card_record=lambda c: object(), _land_play_faces=lambda r: (forest, island),
                               _resolve_object=lambda *a, **kw: card)
        def allowed(host, player, card, *, include_source_grants, land_face):
            return land_face is forest
        with (
            patch("quorune.semantic_runtime.static_control_07_runtime.eighth_doctor_land_play_selection", return_value=None),
            patch("quorune.rules.land_play_permissions.land_play_permission_options", return_value=("base",)),
            patch("quorune.rules.source_land_plays.land_play_permission_options", return_value=("base",)),
            patch("quorune.rules.zone_action_permissions.compiled_land_play_permission", side_effect=allowed),
            patch("quorune.rules.casting.turn_cast_grants.current_turn_cast_grants", return_value=()),
        ):
            offer = {"id": "play", "card": "L", "from": "graveyard", "face": "Trees"}
            self.assertEqual("base", selected_land_play_permission(host, "A", offer))
            self.assertEqual(1, len(source_land_offer_variants(host, "A", card, offer)))
            offer["face"] = "Waves"
            self.assertFalse(source_land_offer_variants(host, "A", card, offer))
            with self.assertRaises(GameRuleError):
                selected_land_play_permission(host, "A", offer)


class StackTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(morph.ChosenCreatureTypeTemporaryModifierTests.setUpClass.__func__)

    def test_masked_spell_does_not_inherit_printed_protection(self):
        game = self.session(287604)
        card = self.add(game.engine, morph.FORCEMAGE, zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"C": 3})
        with patch("quorune.rules.casting.commit.oracle_has_intrinsic_counter_prohibition", return_value=True) as printed:
            result = game.act("pilot:A", {"action_id": "cast-morph:" + card.ref, "pay": "auto"})
            self.assertTrue(result.ok, result.summary)
            printed.assert_not_called()
        spell = next(item for item in game.state.stack if item.kind == "spell")
        self.assertFalse(spell.context.get("cant_be_countered"))
        self.replay(game)


class AnnouncementTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(cascade.BattlefieldCascadeGrantTests.setUpClass.__func__)
    cascade_occurrences = cascade.BattlefieldCascadeGrantTests.cascade_occurrences

    def test_static_reservation_survives_payment(self):
        _, descriptor, dependencies = battlefield_cascade_grant_handler(
            "As you cast a spell from your hand, it gains cascade.")
        self.assertIn(grants.ANNOUNCEMENT_CAPABILITY, dependencies)
        spec = grants.BattlefieldCascadeGrantHandler().validate(descriptor)
        with self.assertRaises(ValueError):
            grants.BattlefieldCascadeGrantSpec.from_dict({**spec.to_dict(), "origin": "exile"})
        game = self.session(287610)
        source = self.add(game.engine, "Quandrix, the Proof")
        spell = self.add(game.engine, "Fling", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"C": 1, "R": 1})
        original = grants._current_grants

        def substitute(host, seat):
            for obj, key, grant in original(host, seat):
                yield obj, key, spec if obj.object_id == source.object_id else grant

        # Inject only at the reviewed-component boundary. No real card gains admission.
        with patch.object(grants, "_current_grants", substitute):
            action = self.action(game, "A", spell)
            result = game.act("pilot:A", {"action_id": action["id"], "targets": ["B"],
                                         "sacrifice_cards": [source.ref], "pay": "auto"})
            self.assertTrue(result.ok, result.summary)
            self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
            self.assertEqual(1, len(self.cascade_occurrences(game, spell)))
            self.replay(game, load=True)
