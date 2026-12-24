import unittest
from types import SimpleNamespace

from quorune.ability_fragments import canonical_ability_fragment_dicts
from quorune.composition_characteristics import copiable_source_trigger_programs
from quorune.copiable_program_source import COPIABLE_ORACLE_FIELD, CopiableProgramSourceSpec
from quorune.copy_value_types import CopySnapshot
from quorune.defined_token_faces import CopiableTokenFace
from quorune.shared_type_doors import SHARED_TYPE_COPY_FIELD


class CopyProjectionTests(unittest.TestCase):
    def test_repair279_copy_CopyProjectionTests_recopy(self):
        source = CopiableProgramSourceSpec("model", "front")
        raw = {COPIABLE_ORACLE_FIELD: "model", "mana_cost": "{2}{U}",
               "color_indicator": ["R"],
               "ability_fragments": canonical_ability_fragment_dicts([source])}
        first = CopySnapshot(raw)
        raw["color_indicator"].clear()
        raw["ability_fragments"].clear()
        second = CopySnapshot(first.materialize()).materialize()
        self.assertCountEqual(second["colors"], ["U", "R"])
        program = SimpleNamespace(provenance={})
        other = SimpleNamespace(provenance={"face_id": "back"})
        host = SimpleNamespace(
            card_db=SimpleNamespace(by_oracle_id=lambda oracle: SimpleNamespace(faces=())),
            semantics=SimpleNamespace(programs_for_oracle=lambda oracle, active_zone: [program, other]))
        self.assertEqual(copiable_source_trigger_programs(host, second, "battlefield"), [program])
        second["ability_fragments"].clear()
        self.assertEqual(len(first.materialize()["ability_fragments"]), 1)

    def test_repair279_copy_CopyProjectionTests_mana(self):
        raw = {COPIABLE_ORACLE_FIELD: "model", "mana_cost": "{2}{U}"}
        self.assertEqual(CopySnapshot(raw).materialize()["colors"], ["U"])
        for update in ({"colors": []}, {"keywords": ["Devoid"]}):
            self.assertEqual(CopySnapshot({**raw, **update}).materialize()["colors"], [])
        with self.assertRaises(ValueError):
            CopySnapshot({**raw, "color_indicator": ["X"]})

    def test_locked_door(self):
        doors = [CopiableTokenFace(name, dict(
            name=name, type_line="Enchantment — Room", colors=[], keywords=[],
            produced_mana=[], mana_cost="{1}", mana_value=1, activated_abilities=[]
        )).to_dict() for name in ("Hall", "Kitchen")]
        raw = {COPIABLE_ORACLE_FIELD: "model", SHARED_TYPE_COPY_FIELD: doors}
        saved = CopySnapshot(raw)
        for key in ("linked_exile", "known_to", "chosen_color", "phased_out"):
            values = doors[1]["characteristics"]
            values[key] = None
            with self.assertRaises(ValueError):
                CopySnapshot(raw)
            del values[key]
        self.assertEqual(saved.materialize(), raw)
