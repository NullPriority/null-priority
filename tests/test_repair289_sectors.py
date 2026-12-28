from dataclasses import replace
import unittest

from quorune.abilities import parse_activated_abilities
from quorune.continuous_effect_state import ResolutionEffectSource
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.activation.resolution import builtin_activation_resolution
from quorune.rules.attachment_actions import FORTIFY_SEMANTIC_KEY
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.sectors import designation, same_sector, creatures_in_sector
from tests import test_closure273_added_aura_effects as fixtures
from tests.test_granted_skulk import record
from tests.test_702_sectors import _Table


class RoutedTests(unittest.TestCase):
    def compile(self, text, types, keyword):
        card = replace(record(text, types), keywords=(keyword,))
        return compile_oracle_card(card, capability_registry=load_default_capability_registry(),
                                   capability_profile="commander_review")

    def test_repair289_sectors_RoutedTests_prices(self):
        text = "Fortify {1}\nFortify {2}{G}"
        abilities = parse_activated_abilities(card_name="Rampart", oracle_text=text)
        self.assertEqual([("ab1", "{1}"), ("ab2", "{2}{G}")],
                         [(a.ability_id, a.cost_text) for a in abilities])
        ir = self.compile(text, "Artifact — Fortification", "Fortify")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        nodes = [n for face in ir.faces for n in face.nodes if n.template_id == "fixed-fortify-activation-v1"]
        self.assertEqual(2, len(nodes))
        for ability, node in zip(abilities, nodes):
            self.assertTrue(ability.sorcery_speed)
            self.assertEqual(FORTIFY_SEMANTIC_KEY, ability.builtin_semantic_key)
            self.assertEqual(ability.ability_id, node.handlers[0]["ability"]["ability_id"])
            self.assertEqual(ability.cost_text, node.cost["text"])
            self.assertEqual(["land"], node.target_schema["types_all"])
            self.assertEqual("you", node.target_schema["controller"])
            self.assertFalse(node.residual_ids)
        self.assertFalse(parse_activated_abilities(card_name="Rampart", oracle_text="Fortify {X}"))

    def test_repair289_sectors_RoutedTests_resolution(self):
        fixture = fixtures.AttachmentResolutionTests()
        fixture.setUpClass()
        self.addCleanup(fixture.doClassCleanups)
        fixture.setUp()
        engine = fixture.engine
        fort = fixture.token("Rampart", "Artifact — Fortification")
        own = fixture.token("Home", "Land")
        enemy = fixture.token("Away", "Land", "C")
        other = fixture.token("Bear", "Creature — Bear")
        item = StackItem("fort", "S1", "activated_ability", "A", "Fortify",
                         source_object_id=fort.object_id, semantic_key=FORTIFY_SEMANTIC_KEY,
                         context={"currently_resolving": True})
        engine.state.stack.append(item)
        effect, = builtin_activation_resolution(item.semantic_key, "A").effect_dicts()
        source = ResolutionEffectSource(item.ref, fort.object_id, fort.logical_object_id, fort.ref)

        def resolve(target, context=source):
            from quorune.semantic_runtime.executor import execute_intent_plan
            from quorune.semantic_runtime import default_semantic_interpreter
            from quorune.semantic_runtime.context import SemanticSourceContext
            item.targets = [target.ref]
            ctx_source = SemanticSourceContext(
                context.stack_ref, context.object_id, context.logical_object_id, context.card_ref,
            )
            plan = default_semantic_interpreter().lower_for_seats(
                dict(effect, source=fort.ref, target=target.ref),
                actor="A", default_reason="effect", source=ctx_source,
                seats=engine.seats, active_seats=engine.active_seats,
                apnap_order=engine.apnap_order(),
            )
            execute_intent_plan(engine, plan)

        resolve(own, replace(source, logical_object_id="stale"))
        self.assertIsNone(fort.attached_to)
        resolve(own)
        self.assertEqual(own.object_id, fort.attached_to)
        stamp = fort.zone_timestamp
        for target in (own, enemy, other):
            resolve(target)
            self.assertEqual((own.object_id, stamp), (fort.attached_to, fort.zone_timestamp))
            self.assertEqual([fort.object_id], own.attachments)
        item.semantic_key = "builtin:equip"
        with self.assertRaises(GameRuleError):
            resolve(own)
        engine.state.stack.pop()
        fixture.move(fort, enemy.ref, "fortification")
        self.assertEqual(enemy.object_id, fort.attached_to)
        enemy.annotations["copy_overrides"] = {"type_line": "Artifact"}
        engine._stabilize()
        self.assertIsNone(engine.state.cards[fort.object_id].attached_to)

    def test_sector_duration(self):
        table = _Table()
        walker = table.add("walker", "B", sculptor=True, creature=False)
        one = table.add("one", "D")
        two = table.add("two", "A")
        self.assertTrue(table._stabilize())
        table.choose("gamma")
        table.choose("gamma")
        self.assertTrue(same_sector(one, two))
        one.phased_out = two.phased_out = True
        self.assertFalse(table._stabilize())
        self.assertFalse(same_sector(one, two))
        self.assertEqual((), creatures_in_sector(table, "gamma"))
        one.phased_out = False
        self.assertEqual("gamma", designation(one))
        one.phased_out = True
        walker.phased_out = True
        self.assertFalse(table._stabilize())
        walker.phased_out = one.phased_out = two.phased_out = False
        self.assertTrue(table._stabilize())
        self.assertIsNone(designation(one))
        self.assertEqual(["D"], table.pending.actors)
        table.choose("beta")
        table.choose("alpha")
        self.assertFalse(same_sector(one, two))
        self.assertEqual(("two",), creatures_in_sector(table, "alpha"))

    def test_scoped_residuals(self):
        for child in ("Creatures you control get +1/+1.", "At the beginning of your upkeep, draw a card.",
                      "{2}: Draw a card."):
            text = "To solve — You have 20 or more life.\nSolved — " + child
            ir = self.compile(text, "Enchantment — Case", "Solved")
            self.assertTrue(ir.material_residuals)
            self.assertFalse(parse_activated_abilities(card_name="Case", oracle_text=text))
        # The bare keyword is supported. An added cost isn't part of CR 702.158.
        sculptor = self.compile("Space sculptor", "Planeswalker", "Space sculptor")
        self.assertEqual("exact", sculptor.status, sculptor.material_residuals)
        node, = sculptor.faces[0].nodes
        self.assertTrue(node.lowerable)
        self.assertEqual(("space sculptor",), node.mechanics)
        self.assertIn("state.sector.space_sculptor", node.capability_dependencies)
        for keyword, text, kind in (("Space sculptor", "Space sculptor {1}", "Planeswalker"),
                                    ("Transfigure", "Transfigure {1}{B}{B}", "Creature — Horror")):
            self.assertTrue(self.compile(text, kind, keyword).material_residuals)
