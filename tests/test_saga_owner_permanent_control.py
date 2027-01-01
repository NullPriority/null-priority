from dataclasses import replace
import unittest

from quorune.carddb_models import CardRecord
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry


class SagaOwnerPermanentControlTests(unittest.TestCase):
    def test_saga_owner_permanent_control_compiles_its_printed_chapter_only(self):
        front = {
            "name": "The Fall of Lord Konda",
            "type_line": "Enchantment — Saga",
            "colors": ["W"],
            "mana_cost": "{2}{W}",
            "oracle_text": (
                "(As this Saga enters and after your draw step, add a lore counter.)\n"
                "I — Exile target creature an opponent controls with mana value 4 or greater.\n"
                "II — Each player gains control of all permanents they own.\n"
                "III — Exile this Saga, then return it to the battlefield transformed under your control."
            ),
        }
        back = {
            "name": "Fragment of Konda",
            "type_line": "Enchantment Creature — Human Noble",
            "colors": ["W"],
            "color_indicator": ["W"],
            "mana_cost": "",
            "power": "1",
            "toughness": "3",
            "oracle_text": "Defender\nWhen this creature dies, draw a card.",
        }
        record = CardRecord(
            oracle_id="6ba8e099-5871-4ee3-8a65-06fd8ccec340",
            name=front["name"] + " // " + back["name"],
            mana_cost="{2}{W}", mana_value=3, type_line=front["type_line"] + " // " + back["type_line"],
            oracle_text=front["oracle_text"] + "\n//\n" + back["oracle_text"],
            power=None, toughness=None, loyalty=None, defense=None,
            colors=("W",), color_identity=("W",), keywords=("Defender",), produced_mana=(),
            layout="transform", released_at="2022-02-18", legalities={"commander": "legal"},
            faces=(front, back), raw={},
        )
        registry = load_default_capability_registry()

        def owner_effects(card):
            ir = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
            return tuple(
                (node.event, node.target_schema, dict(effect), node.capability_dependencies)
                for face in ir.faces
                for node in face.nodes
                for effect in node.effects
                if effect.get("op") == "restore_owner_control" and effect.get("scope") == "permanents"
            )

        (event, targets, effect, dependencies), = owner_effects(record)
        self.assertEqual("saga.chapter.2", event)
        self.assertIsNone(targets)
        self.assertEqual(
            {"op": "restore_owner_control", "source": "$source", "scope": "permanents", "schema_version": 1},
            effect,
        )
        self.assertIn("continuous.control.fixed_owner_restoration", dependencies)
        for clause in ("all nontoken permanents", "all permanents they control"):
            if clause.endswith("control"):
                altered = front["oracle_text"].replace("all permanents they own", clause)
            else:
                altered = front["oracle_text"].replace("all permanents", clause)
            altered_front = {**front, "oracle_text": altered}
            self.assertEqual((), owner_effects(replace(
                record, oracle_text=altered + "\n//\n" + back["oracle_text"],
                faces=(altered_front, back),
            )))
