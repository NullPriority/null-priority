"""CR 611.2c and 702.96: fixed singular grants lock one resolved set."""
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import finish_bound_native_database
from scenario_protocol_fixture import prepare_checkpoint
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.object_predicate import ObjectQuerySpec
from quorune.compiler.fixed_public_characteristic_sets import fixed_public_characteristic_set_effect_template
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
import test_fixed_overload as overload
import test_singular_public_permanent_sets as public_sets
from fixture_db_support import attach_fixture_db_deck, write_fixture_card_subset


class SingularCharacteristicCompilerTests(unittest.TestCase):
    record=overload.FixedOverloadModelCompilerTests.record

    @classmethod
    def setUpClass(cls): cls.registry=load_default_capability_registry()

    def test_singular_coordinated_grants_preserve_the_existing_plural_effect_and_query(self):
        for source,plural in (
            ('Each creature you control gets +0/+1 and gains hexproof until end of turn.',
                'Creatures you control get +0/+1 and gain hexproof until end of turn.'),
            ('Each creature you control gains first strike and gets +1/+0 until end of turn.',
                'Creatures you control get +1/+0 and gain first strike until end of turn.'),
            ("Each creature you don't control gets -4/-0 until end of turn.",
                'Creatures your opponents control get -4/-0 until end of turn.'),
            ("Each attacking creature you don't control gets -2/-1 until end of turn.",
                'Attacking creatures your opponents control get -2/-1 until end of turn.'),
        ):
            with self.subTest(source=source):
                expected=fixed_public_characteristic_set_effect_template(plural)
                actual=fixed_public_characteristic_set_effect_template(source)
                self.assertIsNotNone(expected); self.assertIsNotNone(actual)
                self.assertEqual(expected[1:3],actual[1:3])
                self.assertEqual(set(expected[3]),set(actual[3]))

    def test_full_overload_bodies_close_without_widening_protection_or_unknown_qualifiers(self):
        for body in ('Target creature you control gets +0/+1 and gains hexproof until end of turn.',
                'Target creature you control gets +1/+0 and gains first strike until end of turn.',
                "Target creature you don't control gets -4/-0 until end of turn."):
            ir=compile_oracle_card(self.record(body=body),capability_registry=self.registry,
                capability_profile='commander_review')
            self.assertEqual('exact',ir.status,ir.material_residuals)
            normal,paid=ir.faces[0].nodes
            self.assertIsNotNone(normal.target_schema); self.assertIsNone(paid.target_schema)
            self.assertEqual(normal.span,paid.span)
        for text in ('Each chosen creature gets +1/+1 until end of turn.',
                'Each creature you control gains protection from each color until end of turn.',
                'Each creature you control gets +1/+1 and gains an unrepresented ability until end of turn.',
                "Each creature you don't control gets -4/-0 until your next turn."):
            self.assertIsNone(fixed_public_characteristic_set_effect_template(text))

    def test_missing_public_query_owner_cannot_satisfy_the_whole_pair_contract(self):
        record=self.record(body="Target creature you don't control gets -4/-0 until end of turn.")
        with patch('quorune.compiler.fixed_public_characteristic_sets._public_query',return_value=None):
            ir=compile_oracle_card(record,capability_registry=self.registry,capability_profile='commander_review')
            with self.assertRaises(AssertionError): self.assertEqual('exact',ir.status)


class SingularCharacteristicNativeTests(InheritedNativeFixture,unittest.TestCase):
    reject=public_sets.SingularPublicSetNativeTests.reject
    cast_variant=public_sets.SingularPublicSetNativeTests.cast_variant
    finish=public_sets.SingularPublicSetNativeTests.finish

    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory(); path=Path(cls.temporary.name)/'singular-characteristics.sqlite3'
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_text(encoding='utf-8'))
        base['cards']=[row for row in base['cards'] if row['name']=='Generic Bound Plains']; base['rulings']=[]
        basic=Path(cls.temporary.name)/'basic.json'; basic.write_text(json.dumps(base),encoding='utf-8')
        build_fixture_database([basic,ROOT/'tests/fixtures/singular-characteristic-set-cards.json'],path)
        attach_fixture_db_deck(
            cls,
            path,
            'Singular characteristic sets',
            commander='Sliver Hivelord',
        )

    def cleanup(self,session):
        turn=session.state.turn_sequence
        self.until(session,lambda s:s.state.turn_sequence>turn)

    def test_actual_mizzium_variants_protect_only_the_resolved_controlled_set_until_cleanup(self):
        for paid in (False,True):
            with self.subTest(paid=paid):
                session=self.session(998001+paid); source=self.add(session.engine,'Mizzium Skin',zone='hand')
                first=self.add(session.engine,'Grizzly Bears'); second=self.add(session.engine,'Runeclaw Bear')
                enemy=self.add(session.engine,'Grizzly Bears',seat='B',ref='singular-mizzium-opponent')
                bounce=self.add(session.engine,'Unsummon',seat='B',zone='hand'); self.add(session.engine,'Island',seat='B')
                later=self.add(session.engine,'Ashcoat Bear',zone='hand')
                self.add(session.engine,'Forest'); self.add(session.engine,'Wastes')
                private=self.add(session.engine,'Counterspell',seat='C',zone='hand',ref='singular-mizzium-private-card')
                self.assert_closed(session,source); self.prepare(session,mana={'C':1,'U':1} if paid else {'U':1}); self.checkpoint(session)
                self.cast(session,'B',bounce,targets=[first.ref]); self.priority(session,'A')
                self.reject(session,'A',{'action_id':'cast:'+source.ref,'cost_option':'normal','targets':[enemy.ref],'pay':'auto'})
                self.reject(session,'A',{'action_id':'cast:'+source.ref,'cost_option':'overload','targets':[first.ref],'pay':'auto'})
                self.cast_variant(session,source,'overload' if paid else 'normal',[] if paid else [first.ref])
                session=self.replay(session,load=True); self.resolve_top(session)
                for card,affected in ((first,True),(second,paid),(enemy,False)):
                    self.assertEqual(3 if affected else 2,session.engine._numeric_stat(card.object_id,'toughness'))
                    self.assertEqual(affected,'hexproof' in session.engine._combat_keywords(session.state.cards[card.object_id]))
                self.assertIsNone(self.resolve(session)); self.assertEqual('battlefield',session.state.cards[first.object_id].zone)
                self.assertEqual('graveyard',session.state.cards[bounce.object_id].zone)
                self.cast(session,'A',later); self.assertIsNone(self.resolve(session))
                self.assertEqual(2,session.engine._numeric_stat(later.object_id,'toughness'))
                self.assertNotIn('hexproof',session.engine._combat_keywords(session.state.cards[later.object_id]))
                self.cleanup(session)
                for card in (first,second):
                    self.assertEqual(2,session.engine._numeric_stat(card.object_id,'toughness'))
                    self.assertNotIn('hexproof',session.engine._combat_keywords(session.state.cards[card.object_id]))
                self.finish(session,private)

    def test_actual_weapon_surge_variants_lock_stats_and_keyword_together_then_expire(self):
        for paid in (False,True):
            with self.subTest(paid=paid):
                session=self.session(998010+paid); source=self.add(session.engine,'Weapon Surge',zone='hand')
                first=self.add(session.engine,'Grizzly Bears'); second=self.add(session.engine,'Runeclaw Bear')
                enemy=self.add(session.engine,'Grizzly Bears',seat='B',ref='singular-surge-opponent')
                later=self.add(session.engine,'Ashcoat Bear',zone='hand')
                self.add(session.engine,'Forest'); self.add(session.engine,'Wastes')
                private=self.add(session.engine,'Counterspell',seat='C',zone='hand',ref='singular-surge-private-card')
                self.assert_closed(session,source); self.prepare(session,mana={'C':1,'R':1} if paid else {'R':1}); self.checkpoint(session)
                self.reject(session,'A',{'action_id':'cast:'+source.ref,'cost_option':'normal','targets':[enemy.ref],'pay':'auto'})
                self.cast_variant(session,source,'overload' if paid else 'normal',[] if paid else [first.ref])
                session=self.replay(session,load=True); self.assertIsNone(self.resolve(session))
                for card,affected in ((first,True),(second,paid),(enemy,False)):
                    self.assertEqual(3 if affected else 2,session.engine._numeric_stat(card.object_id,'power'))
                    self.assertEqual(affected,'first strike' in session.engine._combat_keywords(session.state.cards[card.object_id]))
                self.cast(session,'A',later); self.assertIsNone(self.resolve(session))
                self.assertEqual(2,session.engine._numeric_stat(later.object_id,'power'))
                self.assertNotIn('first strike',session.engine._combat_keywords(session.state.cards[later.object_id]))
                self.cleanup(session)
                for card in (first,second):
                    self.assertEqual(2,session.engine._numeric_stat(card.object_id,'power'))
                    self.assertNotIn('first strike',session.engine._combat_keywords(session.state.cards[card.object_id]))
                self.finish(session,private)

    def test_actual_downsize_variants_select_other_controllers_and_include_later_entry(self):
        for paid in (False,True):
            with self.subTest(paid=paid):
                session=self.session(998020+paid); source=self.add(session.engine,'Downsize',zone='hand')
                own=self.add(session.engine,'Grizzly Bears',ref='singular-downsize-own')
                first=self.add(session.engine,'Grizzly Bears',seat='B',ref='singular-downsize-second-seat')
                second=self.add(session.engine,'Runeclaw Bear',seat='C')
                protected=self.add(session.engine,'Gladecover Scout',seat='D')
                later=self.add(session.engine,'Ashcoat Bear',seat='D',zone='hand')
                self.add(session.engine,'Forest',seat='D'); self.add(session.engine,'Wastes',seat='D')
                private=self.add(session.engine,'Counterspell',seat='C',zone='hand',ref='singular-downsize-private-card')
                self.assert_closed(session,source); self.prepare(session,mana={'C':2,'U':1} if paid else {'U':1}); self.checkpoint(session)
                for invalid in (own,protected):
                    self.reject(session,'A',{'action_id':'cast:'+source.ref,'cost_option':'normal','targets':[invalid.ref],'pay':'auto'})
                self.cast_variant(session,source,'overload' if paid else 'normal',[] if paid else [first.ref])
                self.cast(session,'D',later); self.resolve_top(session)
                session=self.replay(session,load=True); self.assertIsNone(self.resolve(session))
                self.assertEqual(2,session.engine._numeric_stat(own.object_id,'power'))
                for card,base,affected in ((first,2,True),(second,2,paid),(protected,1,paid),(later,2,paid)):
                    self.assertEqual(base-4 if affected else base,session.engine._numeric_stat(card.object_id,'power'))
                self.cleanup(session)
                for card,base in ((first,2),(second,2),(protected,1),(later,2)):
                    self.assertEqual(base,session.engine._numeric_stat(card.object_id,'power'))
                self.finish(session,private)

    def test_actual_kodama_cast_trigger_excludes_source_and_spell_then_locks_each_grant(self):
        session=self.session(998030); source=self.add(session.engine,'Kodama of the South Tree')
        own=self.add(session.engine,'Grizzly Bears')
        opposing=self.add(session.engine,'Runeclaw Bear',seat='B')
        ordinary=self.add(session.engine,'Ornithopter',zone='hand')
        spirit=self.add(session.engine,'Lantern Kami',zone='hand')
        arcane=self.add(session.engine,'Reach Through Mists',zone='hand',ref='singular-kodama-own-arcane')
        foreign=self.add(session.engine,'Reach Through Mists',seat='B',zone='hand',ref='singular-kodama-foreign-arcane')
        self.add(session.engine,'Island',seat='B')
        private=self.add(session.engine,'Counterspell',seat='C',zone='hand',ref='singular-kodama-private-card')
        self.assert_closed(session,source); self.prepare(session,mana={'W':1,'U':1}); self.checkpoint(session)
        self.cast(session,'A',ordinary); self.assertEqual(0,self.trigger_count(session,source)); self.assertIsNone(self.resolve(session))
        self.cast(session,'B',foreign); self.assertEqual(0,self.trigger_count(session,source)); self.assertIsNone(self.resolve(session))
        self.cast(session,'A',spirit); self.assertEqual(1,self.trigger_count(session,source))
        session=self.replay(session,load=True); self.resolve_top(session)
        self.assertEqual('stack',session.state.cards[spirit.object_id].zone)
        self.assertEqual(3,session.engine._numeric_stat(own.object_id,'power'))
        self.assertEqual(1,session.engine._numeric_stat(ordinary.object_id,'power'))
        self.assertIsNone(self.resolve(session)); self.assertEqual(1,session.engine._numeric_stat(spirit.object_id,'power'))
        self.assertNotIn('trample',session.engine._combat_keywords(session.state.cards[spirit.object_id]))
        self.cast(session,'A',arcane); self.assertEqual(1,self.trigger_count(session,source)); self.resolve_top(session)
        for card,power in ((own,4),(ordinary,2),(spirit,2)):
            self.assertEqual(power,session.engine._numeric_stat(card.object_id,'power'))
            self.assertIn('trample',session.engine._combat_keywords(session.state.cards[card.object_id]))
        self.assertEqual(4,session.engine._numeric_stat(source.object_id,'power'))
        self.assertNotIn('trample',session.engine._combat_keywords(session.state.cards[source.object_id]))
        self.assertEqual(2,session.engine._numeric_stat(opposing.object_id,'power'))
        self.assertNotIn('trample',session.engine._combat_keywords(session.state.cards[opposing.object_id]))
        self.assertTrue(any(item.card_object_id==arcane.object_id for item in session.state.stack))
        self.assertIsNone(self.resolve(session)); self.finish(session,private)


class QualifiedCreatureSetActivationTests(InheritedNativeFixture, unittest.TestCase):
    """CR 611.2c and 107.4h. Resolve against current creatures, then lock those objects."""

    reject = SingularCharacteristicNativeTests.reject
    cleanup = SingularCharacteristicNativeTests.cleanup
    finish = SingularCharacteristicNativeTests.finish

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests" / "fixtures"
        shared = json.loads((fixtures / "shared-card-records.json").read_bytes())["cards"]
        support = (
            "Mountain", "Snow-Covered Mountain", "Swamp", "Raging Goblin", "Lantern Kami",
            "Boros Swiftblade", "Savannah Lions", "Hill Giant", "Centaur Courser", "Merfolk of the Pearl Trident",
            "Gladecover Scout", "Counterspell", "Act of Treason", "Disfigure",
        )
        snow_creature = write_fixture_card_subset(fixtures, folder, "b11-w1-cards.json", {"Karplusan Wolverine"})
        legalities = {
            "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
            "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
            "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal",
            "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
            "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal",
            "pioneer": "not_legal", "predh": "legal", "premodern": "not_legal",
            "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "not_legal",
            "tlr": "not_legal", "vintage": "legal",
        }
        elder = "867379cb-a084-4c84-97ee-557fb60814cd"
        document = {
            "schema_version": 1,
            "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": [
                {
                    "oracle_id": elder, "name": "Pendelhaven Elder", "mana_cost": "{1}{G}", "cmc": 2.0,
                    "type_line": "Creature \u2014 Elf Shaman", "power": "1", "toughness": "1",
                    "oracle_text": "{T}: Each 1/1 creature you control gets +1/+2 until end of turn.",
                    "colors": ["G"], "color_identity": ["G"], "keywords": [], "produced_mana": [],
                    "loyalty": None, "defense": None, "faces": [], "layout": "normal",
                    "released_at": "2006-10-06", "legalities": {**legalities, "tlr": "legal"},
                },
                {
                    "oracle_id": "7a25ccf3-0fe1-447c-bdf4-57ec31b19a0f", "name": "Diamond Faerie",
                    "mana_cost": "{2}{G}{W}{U}", "cmc": 5.0,
                    "type_line": "Snow Creature \u2014 Faerie", "power": "3", "toughness": "3",
                    "oracle_text": "Flying\n{1}{S}: Snow creatures you control get +1/+1 until end of turn. "
                                   "({S} can be paid with one mana from a snow source.)",
                    "colors": ["G", "U", "W"], "color_identity": ["G", "U", "W"],
                    "keywords": ["Flying"], "produced_mana": [], "loyalty": None, "defense": None,
                    "faces": [], "layout": "normal", "released_at": "2006-07-21", "legalities": legalities,
                },
                *(shared[name] for name in support),
            ],
            "rulings": [
                {
                    "oracle_id": elder, "published_at": "2021-03-19", "source": "wotc",
                    "comment": "Pendelhaven Elder's ability affects only 1/1 creatures you control at the time it "
                               "resolves. Creatures you begin to control later in the turn or that become 1/1 "
                               "later in the turn won't get +1/+2.",
                },
                {
                    "oracle_id": elder, "published_at": "2021-03-19", "source": "wotc",
                    "comment": "Pendelhaven Elder's ability looks at each creature's actual power and toughness "
                               "taking into account counters and effects that raise or lower its power and/or "
                               "toughness, not just its base power and toughness.",
                },
            ],
        }
        file = folder / "qualified-creature-sets.json"
        file.write_text(json.dumps(document), encoding="utf-8")
        path = folder / "qualified-creature-sets.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", snow_creature, file], path)
        finish_bound_native_database(cls, path, deck_name="Qualified creature sets")

    def test_exact_untargeted_queries_costs_and_authority(self):
        game = self.session(998040)
        capability = "continuous.resolution.fixed_characteristics_until_end_of_turn"
        for name, cost, delta, qualifier, unsupported in (
            ("Pendelhaven Elder", "{T}", (1, 2), "Each 1/1 creature", "Each 1/2 creature"),
            ("Diamond Faerie", "{1}{S}", (1, 1), "Snow creatures", "Snow creatures with ward"),
        ):
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
                options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual((), ir.material_residuals)
                face, = ir.faces
                node, = (n for n in face.nodes if n.event == "activate")
                self.assertEqual(cost, node.cost["text"])
                self.assertIsNone(node.target_schema)
                self.assertIn(capability, node.capability_dependencies)
                effect, = node.effects
                self.assertEqual("modify_all_matching_permanents_until_end_of_turn", effect["op"])
                self.assertEqual(delta, (effect["power"], effect["toughness"]))
                query = ObjectQuerySpec.from_dict(effect["predicate"])
                self.assertEqual((("battlefield",), "$controller", ("creature",)),
                                 (query.zones, query.controller, query.types_all))
                if cost == "{T}":
                    self.assertTrue(node.cost["tap_source"])
                    self.assertEqual({"characteristic": "power_and_toughness", "comparison": "equal", "value": 1},
                                     query.numeric_characteristic.to_dict())
                else:
                    self.assertEqual(("snow",), query.supertypes_all)
                    self.assertFalse(node.cost["tap_source"])
                    price, = node.cost["mana_cost_options"]
                    self.assertEqual((1, 1), (price["requirements"]["GENERIC"], price["snow_payment"]))
                nearby = replace(record, oracle_text=record.oracle_text.replace(qualifier, unsupported))
                self.assertNotEqual("exact", compile_oracle_card(nearby, **options).status)

                card = self.add(game.engine, name)
                self.assert_closed(game, card)
                programs = game.engine.semantics.programs_for_oracle(card.oracle_id)
                activation, = (p for p in programs if p.event == "activate")
                for program in programs:
                    self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
                    bound = bind_semantic_program_runtime(program, capability_registry=self.registry,
                                                          profile="commander_review")
                    self.assertTrue(bound["strict"], bound)
                stripped = tuple(c for c in activation.capability_dependencies if c != capability)
                closure = self.registry.closure(stripped, profile="commander_review").to_dict() if stripped else None
                altered = replace(activation, capability_dependencies=stripped, capability_closure=closure)
                denied = bind_semantic_program_runtime(altered, capability_registry=self.registry,
                                                       profile="commander_review")
                self.assertFalse(denied["strict"], denied)
                self.assertIn("capability:undeclared_runtime_dependency:" + capability, denied["blockers"])

    def _activate(self, game, source):
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row["id"].startswith(f"activate:{source.ref}:"))
        command = {"action_id": offer["id"], "pay": "auto"}
        self.reject(game, "D", command)
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual([], game.state.stack[-1].targets)
        return command

    def _assert_stats(self, game, *rows):
        for card, expected in rows:
            actual = tuple(game.engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness"))
            self.assertEqual(expected, actual, card.ref)

    def test_elder_checks_both_current_stats_at_resolution_then_locks_control_and_membership(self):
        game = self.session(998041)
        source = self.add(game.engine, "Pendelhaven Elder")
        source.acquired_control_turn_count = -1
        plain = self.add(game.engine, "Lantern Kami")
        reduced = self.add(game.engine, "Grizzly Bears")
        reduced.counters["-1/-1"] = 1
        enlarged = self.add(game.engine, "Gladecover Scout")
        enlarged.counters["+1/+1"] = 1
        one_power = self.add(game.engine, "Boros Swiftblade")
        one_toughness = self.add(game.engine, "Savannah Lions")
        changed_before = self.add(game.engine, "Hill Giant")
        changed_after = self.add(game.engine, "Centaur Courser")
        foreign = self.add(game.engine, "Merfolk of the Pearl Trident", seat="D")
        late = self.add(game.engine, "Raging Goblin", zone="hand")
        steal = self.add(game.engine, "Act of Treason", zone="hand")
        private = self.add(game.engine, "Counterspell", seat="C", zone="hand")
        for i in range(4):
            self.add(game.engine, "Mountain", ref=f"late-land-{i}")
        shrinks = []
        for i in range(2):
            self.add(game.engine, "Swamp", seat="B", ref=f"shrink-land-{i}")
            shrinks.append(self.add(game.engine, "Disfigure", seat="B", zone="hand", ref=f"shrink-{i}"))
        prepare_checkpoint(self, game, source)
        command = self._activate(game, source)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.cast_for(game, "B", shrinks[0], [changed_before.ref])
        self.resolve_top(game)
        self._assert_stats(game, (changed_before, (1, 1)), (reduced, (1, 1)), (enlarged, (2, 2)))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self._assert_stats(game, (source, (2, 3)), (plain, (2, 3)), (reduced, (2, 3)), (changed_before, (2, 3)),
                           (changed_after, (3, 3)), (enlarged, (2, 2)), (one_power, (1, 2)),
                           (one_toughness, (2, 1)), (foreign, (1, 1)))
        self.priority(game, "A")
        self.reject(game, "A", command)
        self.cast_for(game, "B", shrinks[1], [changed_after.ref])
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", late)
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", steal, [foreign.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.cards[foreign.object_id].controller)
        self._assert_stats(game, (changed_after, (1, 1)), (late, (1, 1)), (foreign, (1, 1)), (plain, (2, 3)))
        self.cleanup(game)
        self.assertEqual("D", game.state.cards[foreign.object_id].controller)
        self._assert_stats(game, (source, (1, 1)), (plain, (1, 1)), (reduced, (1, 1)),
                           (changed_before, (3, 3)), (changed_after, (3, 3)))
        self.finish(game, private)

    def test_faerie_requires_snow_mana_and_locks_only_controlled_snow_creatures(self):
        for snow in (False, True):
            with self.subTest(snow=snow):
                game = self.session(998042 + snow)
                source = self.add(game.engine, "Diamond Faerie")
                ally = self.add(game.engine, "Karplusan Wolverine")
                enemy = self.add(game.engine, "Karplusan Wolverine", seat="B", ref="foreign-wolverine")
                ordinary = self.add(game.engine, "Savannah Lions")
                private = self.add(game.engine, "Counterspell", seat="C", zone="hand")
                first = self.add(game.engine, "Snow-Covered Mountain" if snow else "Mountain", ref="first-land")
                lands = [self.add(game.engine, "Mountain", ref=f"plain-land-{i}") for i in range(2)]
                if snow:
                    late = self.add(game.engine, "Karplusan Wolverine", zone="hand", ref="late-wolverine")
                prepare_checkpoint(self, game, source)
                self.assertIn("flying", game.engine._combat_keywords(source))
                if not snow:
                    ability, = game.engine._activated_abilities(source)
                    action = f"activate:{source.ref}:{ability.ability_id}"
                    actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    self.assertNotIn(action, {row["id"] for row in actions})
                    self.reject(game, "A", {"action_id": action, "pay": "auto"})
                    self.assertFalse(any(game.state.cards[c.object_id].tapped for c in (first, *lands)))
                    self.finish(game, private)
                    continue
                self._activate(game, source)
                self.assertTrue(game.state.cards[first.object_id].tapped)
                self.assertEqual(1, sum(game.state.cards[c.object_id].tapped for c in lands))
                self.assertFalse(game.state.cards[source.object_id].tapped)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self._assert_stats(game, (source, (4, 4)), (ally, (2, 2)), (enemy, (1, 1)), (ordinary, (2, 1)))
                self.cast_for(game, "A", late)
                self.assertIsNone(self.resolve(game))
                self._assert_stats(game, (late, (1, 1)), (ally, (2, 2)))
                self.cleanup(game)
                self._assert_stats(game, (source, (3, 3)), (ally, (1, 1)), (late, (1, 1)))
                self.finish(game, private)
