"""Original mana-value capture and indefinite enchantment animation witnesses."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.target_artifact_animation import ENCHANTMENT_CAPABILITY, ENCHANTMENT_STAGE, FIELD
from scripts.build_test_database import build_fixture_database


class ManaValueEnchantmentAnimationWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        file = folder / "orb-loom.json"
        common = {"layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
                  "colors": ["W"], "color_identity": ["W"], "mana_cost": "{W}", "cmc": 1, "oracle_text": ""}
        cards = [
            {"oracle_id":"00000000-0000-4000-8000-000000902107", "name":"Attic Prismaticist",
             "type_line":"Creature — Artificer", "power":"2", "toughness":"2",
             "oracle_text":"{1}{W}: Target non-Aura enchantment you control becomes a creature in addition to its other types with base power and toughness each equal to its mana value."},
            {"oracle_id":"00000000-0000-4000-8000-000000903107", "name":"Midwinter Loom", "type_line":"Enchantment", "mana_cost":"{2}{W}", "cmc":3},
            {"oracle_id":"00000000-0000-4000-8000-000000904107", "name":"Gilded-Loom Sprite", "type_line":"Enchantment Creature — Spirit",
             "mana_cost":"{X}{W}", "cmc":1, "power":"4", "toughness":"4"},
            {"oracle_id":"00000000-0000-4000-8000-000000905107", "name":"Polished Sheath", "type_line":"Enchantment — Aura",
             "oracle_text":"Enchant creature"},
            {"oracle_id":"00000000-0000-4000-8000-000000906107", "name":"Retake the Loom", "type_line":"Instant",
             "oracle_text":"Return target nonland permanent to its owner's hand."},
        ]
        file.write_text(json.dumps({"schema_version":1,"rulings":[],"cards":[{**common,**row} for row in cards]}),encoding="utf-8")
        database=folder/"orb-loom.sqlite3"
        build_fixture_database([ROOT/"tests/fixtures/bound-effect-program-cards.json",file],database)
        cls.db=CardDatabase(database)
        cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition("Loom Witness",[DeckEntry("Generic Bound Commander",1,"commander"),
            DeckEntry("Generic Bound Plains",30)],["Generic Bound Commander"])

    def _offer(self,game,source):
        actions=game.packet("pilot:A",full=True)["decision"]["ctx"]["legal"]["actions"]
        offer,=[item for item in actions if item["id"].startswith(f"activate:{source.ref}:")]
        return offer

    def _begin(self,seed,*,target_name="Midwinter Loom",bounce=False):
        from quorune.attachments import attach_objects

        game=self.session(seed)
        source=self.add(game.engine,"Attic Prismaticist")
        target=self.add(game.engine,target_name,ref="ORIGINAL-LOOM")
        foreign=self.add(game.engine,target_name,seat="B",ref="FOREIGN-LOOM")
        aura=self.add(game.engine,"Polished Sheath",ref="AURA-LOOM")
        attach_objects(game.state.cards,aura,source,source_timestamp=game.engine._next_zone_timestamp())
        trick=self.add(game.engine,"Retake the Loom",zone="hand") if bounce else None
        scenario.prepare_checkpoint(self, game, source, mana={"C":5,"W":4})
        offer=self._offer(game,source)
        self.assertIn(target.ref,offer["target_schema"]["legal_refs"])
        self.assertNotIn(aura.ref,offer["target_schema"]["legal_refs"])
        self.assertNotIn(foreign.ref,offer["target_schema"]["legal_refs"])
        before=authoritative_state_hash(game.state)
        command={"action_id":offer["id"],"pay":"auto"}
        for bad in (aura.ref,foreign.ref,source.ref):
            self.assertFalse(game.act("pilot:A",{**command,"targets":[bad]}).ok)
            self.assertEqual(before,authoritative_state_hash(game.state))
        result=game.act("pilot:A",{**command,"targets":[target.ref]})
        self.assertTrue(result.ok,result.summary)
        return game,source,target,trick

    def test_captures_legal_original_mana_value_once_and_survives_the_turn(self):
        for name,amount in (("Midwinter Loom",3),("Gilded-Loom Sprite",1)):
            with self.subTest(name=name):
                game,source,target,_=self._begin(902107+amount,target_name=name)
                program,=game.engine.semantics.programs_for_oracle(source.oracle_id)
                effect,=program.effects
                self.assertEqual(ENCHANTMENT_STAGE,effect[FIELD])
                self.assertIn(ENCHANTMENT_CAPABILITY,program.capability_dependencies)
                changed=replace(program,target_schema={**program.target_schema,"controller_relation":"any"})
                binding=bind_semantic_program_runtime(changed,capability_registry=self.registry,profile="commander_review")
                self.assertFalse(binding["strict"],binding)
                self.assertIsNone(self.resolve(game))
                actual=game.state.cards[target.object_id]
                self.assertEqual(({"enchantment","creature"},amount,amount),
                                 (set(game.engine._effective_type_parts(actual)[0]),game.engine._numeric_stat(actual.object_id,"power"),game.engine._numeric_stat(actual.object_id,"toughness")))
                game=self.replay(game,load=True)
                self.until(game,lambda value:value.state.active_player!="A")
                actual=game.state.cards[target.object_id]
                self.assertEqual(amount,game.engine._numeric_stat(actual.object_id,"power"))
                self.replay(game,load=True)

    def test_reentry_loses_the_indefinite_animation(self):
        game,_,target,trick=self._begin(902109,bounce=True)
        original=target.logical_object_id
        self.assertIsNone(self.resolve(game))
        old=game.state.cards[target.object_id]
        self.assertIn("creature",game.engine._effective_type_parts(old)[0])
        self.cast(game,"A",trick,[old.ref])
        self.assertIsNone(self.resolve(game))
        returned=game.state.cards[target.object_id]
        self.assertEqual("hand",returned.zone)
        self.cast(game,"A",returned)
        self.assertIsNone(self.resolve(game))
        current=game.state.cards[target.object_id]
        self.assertEqual("battlefield",current.zone)
        self.assertNotEqual(original,current.logical_object_id)
        self.assertNotIn("creature",game.engine._effective_type_parts(current)[0])
        self.replay(game,load=True)

    def test_mutation_substituting_the_wrong_resolved_mana_value_changes_gameplay(self):
        game,_,target,_=self._begin(902110)
        with patch("quorune.public_quantity_reductions.public_mana_value",return_value=7) as changed:
            self.assertIsNone(self.resolve(game))
        changed.assert_called_once()
        current=game.state.cards[target.object_id]
        self.assertEqual(7,game.engine._numeric_stat(current.object_id,"power"))
