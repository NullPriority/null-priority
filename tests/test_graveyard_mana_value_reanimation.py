from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.reanimation_templates import fixed_target_reanimation_mana_value_loss_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.scalar_effect_amount_model import ScalarEffectAmountSpec, ScalarAmountOrigin
from scripts.build_test_database import build_fixture_database


LIFE_DEATH = "Life // Death"


class ReanimationManaValueLossTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "graveyard-mana-value-reanimation.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/graveyard-mana-value-reanimation-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Reanimation and life", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def reanimate(self, game, spell, card):
        self.assert_closed(game, spell)
        self.cast_for(game, "A", spell, [card.ref])

    def split_offers(self, game, spell):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return {action["face"]: action for action in actions if action.get("card") == spell.ref}

    def test_death_compiles_its_single_graveyard_target_and_preserves_life(self):
        card = self.db.lookup(LIFE_DEATH, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        life, death = ir.faces
        self.assertEqual(("Life", "Death"), (life.face_name, death.face_name))
        life_node, = life.nodes
        death_node, = death.nodes
        self.assertEqual(card.faces[0]["oracle_text"], life_node.text)
        self.assertEqual(card.faces[1]["oracle_text"], death_node.text)
        self.assertEqual(["reanimate", "lose_life"], [effect["op"] for effect in death_node.effects])
        self.assertEqual("you", death_node.target_schema["owner_relation"])
        self.assertEqual(["creature"], death_node.target_schema["types_any"])
        self.assertIn("quantity_expression.graveyard_target_mana_value", death_node.capability_dependencies)
        for text in (
            death_node.text.replace("target creature card", "up to one target creature card"),
            death_node.text.replace("target creature card", "two target creature cards"),
            death_node.text.replace("its mana value", "their mana value"),
            death_node.text.replace("its mana value", "its toughness"),
        ):
            with self.subTest(text=text):
                self.assertIsNone(fixed_target_reanimation_mana_value_loss_template(text))

    def test_actual_death_binds_own_graveyard_and_captures_mana_value_through_entry_copy(self):
        game = self.session(20203684)
        spell = self.add(game.engine, LIFE_DEATH, zone="hand")
        target = self.add(game.engine, "Clone", zone="graveyard")
        model = self.add(game.engine, "Dryad Arbor", seat="C")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard")
        noncreature = self.add(game.engine, "Plains", zone="graveyard")
        self.assert_closed(game, spell)
        self.prepare(game, mana={"B": 1, "C": 1, "G": 1})
        self.checkpoint(game)
        offers = self.split_offers(game, spell)
        self.assertEqual({"Life", "Death"}, set(offers))
        self.assertEqual({target.ref}, set(offers["Death"]["target_schema"]["legal_refs"]))
        command = {"action_id": offers["Death"]["id"], "pay": "manual", "payment": {"B": 1, "C": 1}}
        before = authoritative_state_hash(game.state)
        for ref in (foreign.ref, noncreature.ref):
            self.assertFalse(game.act("pilot:A", {**command, "targets": [ref]}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = game.act("pilot:A", {**command, "targets": [target.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual("Death", game.state.stack[-1].label)
        self.assertEqual(40, game.state.players["A"].life)
        self.assertEqual([0, 0, 1], [game.state.players["A"].mana_pool[color] for color in "BCG"])
        decision = self.resolve(game)
        self.assertEqual(("replacement.order", ["A"]), (decision.kind, decision.actors))
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        apply, = (row for row in options if model.ref in row["id"] and not row["id"].startswith("decline:"))
        accepted = game.act("pilot:A", {"action_id": "choose", "replacement": apply["id"]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.settle(game)
        entered = game.state.cards[target.object_id]
        self.assertEqual(("battlefield", "A", "A"), (entered.zone, entered.owner, entered.controller))
        self.assertEqual(0, game.engine._effective_card_data(entered)["mana_value"])
        self.assertEqual(36, game.state.players["A"].life)
        self.assertEqual(40, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_actual_death_does_not_refund_paid_mana_or_lose_life_when_its_target_leaves(self):
        game = self.session(20203685)
        spell = self.add(game.engine, LIFE_DEATH, zone="hand")
        target = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        response = self.add(game.engine, "Cremate", seat="C", zone="hand")
        game.state.players["C"].mana_pool["B"] = 1
        self.assert_closed(game, spell)
        self.assert_closed(game, response)
        self.prepare(game, mana={"B": 1, "C": 1})
        self.checkpoint(game)
        offer = self.split_offers(game, spell)["Death"]
        accepted = game.act("pilot:A", {"action_id": offer["id"], "pay": "auto", "targets": [target.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.cast_for(game, "C", response, [target.ref])
        self.resolve_top(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[target.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertEqual(40, game.state.players["A"].life)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.replay(game, load=True)

    def test_actual_life_resolves_only_its_land_animation_and_replays(self):
        game = self.session(20203686)
        spell = self.add(game.engine, LIFE_DEATH, zone="hand")
        land = self.add(game.engine, "Plains")
        foreign = self.add(game.engine, "Plains", seat="B", ref="life-foreign-plains")
        body = self.add(game.engine, "Grizzly Bears")
        target = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="life-graveyard-bears")
        self.assert_closed(game, spell)
        self.prepare(game, mana={"B": 1, "C": 1, "G": 1})
        self.checkpoint(game)
        offer = self.split_offers(game, spell)["Life"]
        accepted = game.act("pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual("Life", game.state.stack[-1].label)
        self.assertEqual([1, 1, 0], [game.state.players["A"].mana_pool[color] for color in "BCG"])
        self.assertIsNone(self.resolve(game))
        current = game.engine._effective_card_data(game.state.cards[land.object_id])
        self.assertEqual(({"land", "creature"}, {"plains"}, {"basic"}), game.engine._type_parts(current["type_line"]))
        self.assertEqual(("1", "1"), (current["power"], current["toughness"]))
        foreign_type = game.engine._effective_card_data(game.state.cards[foreign.object_id])["type_line"]
        self.assertEqual({"land"}, game.engine._type_parts(foreign_type)[0])
        self.assertEqual(2, game.engine._numeric_stat(body.object_id, "power"))
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
        self.assertEqual(40, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_actual_reanimate_loses_the_graveyard_amount_before_entry_triggers_resolve(self):
        game = self.session(20203681)
        spell = self.add(game.engine, "Reanimate", zone="hand")
        original = self.add(game.engine, "Clone", seat="B", zone="graveyard")
        model = self.add(game.engine, "Grizzly Bears", seat="C")
        warden = self.add(game.engine, "Soul Warden")
        for card in (original, model, warden):
            self.assert_closed(game, card)
        self.prepare(game, mana={"B": 1})
        self.checkpoint(game)
        self.reanimate(game, spell, original)
        decision = self.resolve(game)
        self.assertEqual(("replacement.order", ["A"]), (decision.kind, decision.actors))
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        apply, = (row for row in options if model.ref in row["id"] and not row["id"].startswith("decline:"))
        command = {"action_id": "choose", "replacement": apply["id"]}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        entered = game.state.cards[original.object_id]
        self.assertEqual(("battlefield", "B", "A"), (entered.zone, entered.owner, entered.controller))
        self.assertEqual("Grizzly Bears", game.engine.display_name(entered.object_id))
        self.assertEqual(2, game.engine._effective_card_data(entered)["mana_value"])
        self.assertEqual(36, game.state.players["A"].life)
        self.assertEqual(40, game.state.players["B"].life)
        self.assertEqual(1, self.trigger_count(game, warden))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(37, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_actual_reanimate_moves_the_original_zero_mana_value_creature(self):
        game = self.session(20203682)
        spell = self.add(game.engine, "Reanimate", zone="hand")
        original = self.add(game.engine, "Dryad Arbor", seat="D", zone="graveyard")
        self.assert_closed(game, original)
        self.prepare(game, mana={"B": 1})
        self.checkpoint(game)
        self.reanimate(game, spell, original)
        self.assertIsNone(self.resolve(game))
        creature = game.state.cards[original.object_id]
        self.assertEqual(("battlefield", "D", "A"), (creature.zone, creature.owner, creature.controller))
        self.assertEqual(40, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_actual_reanimate_has_no_life_result_for_an_illegal_only_target(self):
        game = self.session(20203683)
        spell = self.add(game.engine, "Reanimate", zone="hand")
        original = self.add(game.engine, "Clone", seat="B", zone="graveyard")
        response = self.add(game.engine, "Cremate", seat="C", zone="hand")
        self.assert_closed(game, response)
        game.state.players["C"].mana_pool["B"] = 1
        self.prepare(game, mana={"B": 1})
        self.checkpoint(game)
        self.reanimate(game, spell, original)
        self.cast_for(game, "C", response, [original.ref])
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[original.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players["A"].life)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def test_reanimation_reuses_the_graveyard_quantity_in_its_exact_life_loss_slot(self):
        original = self.db.lookup("Reanimate", fuzzy=False)
        compiled = fixed_target_reanimation_mana_value_loss_template(original.oracle_text)
        self.assertIsNotNone(compiled)
        _name, effects, schema, mechanics = compiled.compiled()
        self.assertEqual(["reanimate", "lose_life"], [effect["op"] for effect in effects])
        self.assertEqual((["graveyard"], ["creature"]), (schema["zones"], schema["types_any"]))
        amount = ScalarEffectAmountSpec.from_dict(effects[1]["amount"])
        self.assertEqual((15, 1, ScalarAmountOrigin.TARGET_GRAVEYARD_MANA_VALUE),
                         (amount.schema_version, amount.coefficient, amount.origin))
        with self.assertRaises(ValueError):
            ScalarEffectAmountSpec.from_dict({**amount.to_dict(), "coefficient": -1})
        from quorune.compiler.scalar_effect_amounts import scalar_amount_shape_context

        self.assertIsNotNone(scalar_amount_shape_context(effects, mechanics))
        self.assertIsNone(scalar_amount_shape_context(effects[1:], mechanics))
        self.assertIsNone(scalar_amount_shape_context(tuple(reversed(effects)), mechanics))
        negatives = (original.oracle_text.replace("You lose", "You gain"),
                     original.oracle_text.replace("target creature", "up to one target creature"),
                     original.oracle_text.replace("mana value", "power"),
                     original.oracle_text + " Draw a card.")
        for line in negatives:
            with self.subTest(line=line):
                self.assertIsNone(fixed_target_reanimation_mana_value_loss_template(line))

    def test_omitting_life_loss_changes_the_actual_clone_result(self):
        from quorune import scalar_effect_amounts

        original = scalar_effect_amounts._reference

        def omit_loss(host, item, spec, **kwargs):
            reference = original(host, item, spec, **kwargs)
            if spec.origin is ScalarAmountOrigin.TARGET_GRAVEYARD_MANA_VALUE:
                return {**reference, "mana_value": 0}
            return reference

        with patch.object(scalar_effect_amounts, "_reference", side_effect=omit_loss):
            with self.assertRaisesRegex(AssertionError, "36 != 40"):
                self.test_actual_reanimate_loses_the_graveyard_amount_before_entry_triggers_resolve()

    def test_only_the_matching_reviewed_reanimation_view_is_superseded(self):
        import json
        from quorune.card_programs.current_view_equivalence import shadowed_reviewed_reanimation_life_loss_keys
        from quorune.compiler.program_generation import generated_programs
        from quorune.semantics import SemanticProgram

        record = self.db.lookup("Reanimate", fuzzy=False)
        compiled = generated_programs(self.db, record, trust_level="trusted",
            capability_registry=self.registry, capability_profile="commander_review")
        pack = json.loads((ROOT / "quorune/semantic_packs/v080-exact-interactions.json").read_bytes())
        row, = (value for value in pack["programs"] if value["oracle_id"] == record.oracle_id)
        reviewed = SemanticProgram.from_dict(row)
        self.assertEqual({reviewed.key},
                         shadowed_reviewed_reanimation_life_loss_keys(record, compiled, [reviewed]))
        for changes in (
            {"provenance": {**row["provenance"], "source_rulings_hash": "0" * 64}},
            {"target_schema": {**row["target_schema"], "owner_relation": "you"}},
        ):
            different = SemanticProgram.from_dict({**row, **changes})
            self.assertFalse(shadowed_reviewed_reanimation_life_loss_keys(record, compiled, [different]))
