from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from quorune.compiler.source_self_effect_templates import compile_source_self_zone_effect
from quorune.semantic_choices.engine_coordination import SemanticChoiceCoordinationMixin
from quorune.semantic_choices.scalar import ChooseCardNameHandler
from quorune.rules.resolved_land_name import resolving_name_instruction, CHOICE


class Identity(TestCase):
    def check_prompt(self, trait, front, other, answer=None):
        body = f"Choose the name of a {trait} card."
        result = compile_source_self_zone_effect(
            body, card_name="Source", event_phrase="enters", effect_template=None)
        effect, = result[1]
        self.assertEqual(effect, resolving_name_instruction(f"Choose a {trait} card name.")[1])
        context = SimpleNamespace(actor="A", source_ref="source", stack_ref="stack")
        prepared = ChooseCardNameHandler().prepare(dict(effect, player="A"), context)
        self.assertIn(trait, prepared.request.prompt)
        host = SemanticChoiceCoordinationMixin()
        host.card_db = Mock()
        host.card_db.lookup.return_value.faces = tuple(
            dict(name=name, type_line=line) for name, line in (front, other))
        def lookup(name):
            return host._semantic_choice_canonical_names(
                dict(card_name=name, required_types=["creature"]), effect=prepared.continuation_effect)
        submitted = answer or other[0]
        self.assertEqual({submitted.casefold(): other[0]}, lookup(submitted))
        self.assertEqual({}, lookup(front[0]))
        self.assertEqual({}, lookup(front[0] + " // " + other[0]))

    def test_repair282_identity_Identity_flip(self):
        self.check_prompt("legendary", ("Nezumi Shortfang", "Creature"),
                          ("Stabwhisker the Odious", "Legendary Creature"))

    def test_inset(self):
        for name in ("Zoological Study", "Charring Bite", "Pest Friend"):
            self.check_prompt("sorcery", ("Front", "Creature"), (name, "Sorcery"))

    def test_repair282_identity_Identity_interchangeable(self):
        self.check_prompt("legendary", ("Front", "Creature"),
                          ("Greymond, Avacyn's Stalwart", "Legendary Creature"), "Rick, Steadfast Leader")

    def test_repair282_identity_Identity_scope(self):
        self.assertIs(CHOICE, resolving_name_instruction("Choose a land card name.")[1])
        for text in ("Choose a legendary card name. Draw a card.", "Choose a legendary or sorcery card name."):
            self.assertIsNone(resolving_name_instruction(text))

    def test_duplicate_writer(self):
        from dataclasses import replace
        from quorune.oracle_ir import compile_oracle_card
        from test_entry_card_name_static_restrictions import EntryCardNameStaticRestrictionsTests
        class Catalog(EntryCardNameStaticRestrictionsTests):
            pass
        Catalog.setUpClass()
        self.addCleanup(Catalog.tearDownClass)
        fixture = Catalog()
        card = fixture.db.lookup("Meddling Mage", fuzzy=False)
        line = "When this creature enters, choose a legendary card name."
        for count in (1, 2):
            ir = compile_oracle_card(
                replace(card, oracle_text="\n".join([line] * count)),
                capability_registry=fixture.registry, capability_profile="commander_review")
            writers = [effect for node in ir.faces[0].nodes for effect in node.effects
                       if effect.get("op") == "choose_card_name"]
            self.assertEqual(int(count == 1), len(writers))
