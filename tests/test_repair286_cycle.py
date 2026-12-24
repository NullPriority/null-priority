from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from common import ROOT
from quorune.abilities import parse_activated_abilities
from quorune.compiler.activation_restriction_templates import static_activation_restriction_handler
from quorune.semantic_runtime.activation_restrictions import (
    ActivationRestrictionContext, FixedPublicActivationProhibitionHandler, SemanticNodeError,
)
from quorune.rules.activation_costs import valid_craft_route


class CycleRoutes(TestCase):
    def test_repair286_cycle_CycleRoutes_prohibition(self):
        self.assertIsNone(static_activation_restriction_handler("Opponents can't cycle cards."))
        _, descriptor, _ = static_activation_restriction_handler("Players can’t cycle cards.")
        handler = FixedPublicActivationProhibitionHandler()
        context = ActivationRestrictionContext("source", "", "Card", False, "A",
                                               None, None, object(), False, candidate_actor="B")
        self.assertFalse(handler.lower(descriptor, context))
        for player in ("A", "B", "C"):
            self.assertEqual(len(handler.lower(descriptor, replace(
                context, candidate_actor=player, candidate_is_cycling=True))), 1)
        for change in (dict(ability_scope="all"), dict(subject_relation="query"),
                       dict(controller_relation="source_opponents")):
            with self.assertRaises(SemanticNodeError):
                handler.validate(dict(descriptor, **change))

    def test_repair286_cycle_CycleRoutes_mixed(self):
        from tests.test_repair283_loyalty import EntryAndCraft
        session, blade, material = EntryAndCraft.setUpCraft(self)
        engine = session.engine
        artifact = next(c for c in engine.state.cards.values() if c.owner == "A"
                        and c.zone == "library" and "Artifact" in engine.card_record(c).type_line
                        and "Creature" not in engine.card_record(c).type_line)
        engine.move_card(artifact.object_id, "battlefield", controller="A", log=False)
        routes = parse_activated_abilities(card_name="Workshop",
                                          oracle_text="Craft with artifact and a creature {2}")
        route = next(a for a in routes if a.ability_id == "craft_battlefield_graveyard")
        self.assertTrue(valid_craft_route(route))
        first, second = route.choices
        self.assertFalse(valid_craft_route(replace(
            route, choices=(first, replace(second, card_type="artifact")))))
        original = engine._activated_abilities
        with patch.object(engine, "_activated_abilities", side_effect=lambda card:
                          (route,) if card.object_id == blade.object_id else original(card)):
            engine._grant_priority("A")
            engine.pump()
            command = {"a": "x", "source": blade.ref, "ability": route.ability_id,
                       "cost_cards": [artifact.ref, material.ref], "pay": "manual", "payment": {"C": 2}}
            self.assertFalse(session.act("pilot:A", dict(command, cost_cards=[material.ref, artifact.ref])).ok)
            self.assertEqual(engine.state.cards[artifact.object_id].zone, "battlefield")
            self.assertEqual(engine.state.cards[material.object_id].zone, "graveyard")
            result = session.act("pilot:A", command)
            self.assertTrue(result.ok, result.summary)
            paid = session.engine.state.stack[-1].context["craft_materials"]
            self.assertEqual([p["object_id"] for p in paid], [artifact.object_id, material.object_id])
