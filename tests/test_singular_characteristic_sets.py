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
from quorune.record import authoritative_state_hash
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


_CONTROLLED_GRANTS = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [
        {
            "oracle_id": "77b98632-e103-44fa-a940-2c3b2897b60f",
            "name": "Swarm Surge", "mana_cost": "{2}{B}", "cmc": 3.0,
            "type_line": "Sorcery",
            "oracle_text": (
                "Devoid (This card has no color.)\nCreatures you control get +2/+0 until end of turn. "
                "Colorless creatures you control also gain first strike until end of turn."
            ),
            "power": None, "toughness": None, "loyalty": None, "defense": None, "layout": "normal",
            "released_at": "2015-10-02", "colors": [], "color_identity": ["B"], "keywords": ["Devoid"],
            "faces": [], "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
                "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
                "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal", "modern": "legal",
                "oathbreaker": "legal", "oldschool": "not_legal", "pauper": "legal",
                "paupercommander": "legal", "penny": "legal", "pioneer": "legal", "predh": "not_legal",
                "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
                "timeless": "not_legal", "tlr": "legal", "vintage": "legal",
            },
        },
        {
            "oracle_id": "e89b3133-4cd6-44fb-ae86-a01b86bb970c",
            "name": "Sanctified Charge", "mana_cost": "{4}{W}", "cmc": 5.0,
            "type_line": "Instant",
            "oracle_text": (
                "Creatures you control get +2/+1 until end of turn. White creatures you control also gain "
                "first strike until end of turn. (They deal combat damage before creatures without first "
                "strike.)"
            ),
            "power": None, "toughness": None, "loyalty": None, "defense": None, "layout": "normal",
            "released_at": "2014-07-18", "colors": ["W"], "color_identity": ["W"], "keywords": [], "faces": [],
            "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
                "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
                "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal", "modern": "legal",
                "oathbreaker": "legal", "oldschool": "not_legal", "pauper": "legal",
                "paupercommander": "legal", "penny": "legal", "pioneer": "legal", "predh": "not_legal",
                "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
                "timeless": "not_legal", "tlr": "not_legal", "vintage": "legal",
            },
        },
    ],
    "rulings": [
        {
            "oracle_id": "77b98632-e103-44fa-a940-2c3b2897b60f",
            "published_at": "2015-08-25", "source": "wotc",
            "comment": (
                "A card with devoid is just colorless. It’s not colorless and the colors of mana in its "
                "mana cost."
            ),
        },
        {
            "oracle_id": "77b98632-e103-44fa-a940-2c3b2897b60f",
            "published_at": "2015-08-25", "source": "wotc",
            "comment": (
                "A colorless creature given first strike by Swarm Surge won’t lose first strike if it "
                "stops being colorless later in the turn."
            ),
        },
        {
            "oracle_id": "77b98632-e103-44fa-a940-2c3b2897b60f",
            "published_at": "2015-08-25", "source": "wotc",
            "comment": (
                "Cards with devoid use frames that are variations of the transparent frame traditionally "
                "used for Eldrazi. The top part of the card features some color over a background based on "
                "the texture of the hedrons that once imprisoned the Eldrazi. This coloration is intended "
                "to aid deckbuilding and game play."
            ),
        },
        {
            "oracle_id": "77b98632-e103-44fa-a940-2c3b2897b60f",
            "published_at": "2015-08-25", "source": "wotc",
            "comment": (
                "Devoid works in all zones, not just on the battlefield."
            ),
        },
        {
            "oracle_id": "77b98632-e103-44fa-a940-2c3b2897b60f",
            "published_at": "2015-08-25", "source": "wotc",
            "comment": (
                "If a card loses devoid, it will still be colorless. This is because effects that change "
                "an object’s color (like the one created by devoid) are considered before the object loses "
                "devoid."
            ),
        },
        {
            "oracle_id": "77b98632-e103-44fa-a940-2c3b2897b60f",
            "published_at": "2015-08-25", "source": "wotc",
            "comment": (
                "Other cards and abilities can give a card with devoid color. If that happens, it’s just "
                "the new color, not that color and colorless."
            ),
        },
    ],
}


class ControlledFirstStrikeSetTests(InheritedNativeFixture, unittest.TestCase):
    """CR 611.2c. Both grants lock the creatures that qualify as the spell resolves."""

    reject = SingularCharacteristicNativeTests.reject
    finish = SingularCharacteristicNativeTests.finish
    cleanup = SingularCharacteristicNativeTests.cleanup
    cases = (("Swarm Surge", "Swamp", 3, 0, False), ("Sanctified Charge", "Plains", 5, 1, True))

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        shared = json.loads((fixtures / "shared-card-records.json").read_bytes())["cards"]
        support = ("Swamp", "Plains", "Island", "Twincast", "Suntail Hawk", "Memnite", "Cruel Celebrant",
                   "Counterspell", "Moonlace", "Humble")
        source = folder / "controlled-grants.json"
        source.write_text(json.dumps({
            **_CONTROLLED_GRANTS, "cards": [*_CONTROLLED_GRANTS["cards"], *(shared[n] for n in support)],
        }), encoding="utf-8")
        path = folder / "controlled-grants.sqlite3"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", source,
            write_fixture_card_subset(fixtures, folder, "target-choice-color-cards.json", {"Distorting Lens"}),
            write_fixture_card_subset(fixtures, folder, "recipient-control-cards.json", {"Thoughtlace"}),
            write_fixture_card_subset(fixtures, folder, "colorless-nonland-target-cards.json",
                                      {"Forerunner of Slaughter"}),
        ], path)
        finish_bound_native_database(cls, path, deck_name="Controlled grants")

    def test_two_independent_untargeted_sets_have_their_own_exact_predicates(self):
        settings = {"capability_profile": "commander_review", "capability_registry": self.registry}
        for name, _, _, toughness, white_grant in self.cases:
            with self.subTest(name=name):
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(record, **settings)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                face, = ir.faces
                spell, = [n for n in face.nodes if n.kind == "spell_ability"]
                printed = record.oracle_text.splitlines()[-1]
                self.assertEqual(printed, record.oracle_text[spell.span.start:spell.span.end])
                self.assertIsNone(spell.target_schema)
                self.assertTrue({
                    "continuous.resolution.fixed_characteristics_until_end_of_turn",
                    "resolution.effect_program.closed_components", "combat.damage.participation.strike_steps",
                }.issubset(spell.capability_closure), spell.capability_closure)
                team, subset = spell.effects
                all_creatures = ObjectQuerySpec(
                    zones=("battlefield",), types_all=("creature",), controller="$controller",
                )
                qualifier = {"colors_all": ("W",)} if white_grant else {"colorless": True}
                qualified = replace(all_creatures, **qualifier)
                for effect, query, stats, keywords in (
                    (team, all_creatures, (2, toughness), ()), (subset, qualified, (0, 0), ("first strike",)),
                ):
                    self.assertEqual("modify_all_matching_permanents_until_end_of_turn", effect["op"])
                    self.assertEqual(query, ObjectQuerySpec.from_dict(effect["predicate"]))
                    self.assertEqual(stats, (effect["power"], effect["toughness"]))
                    self.assertEqual(keywords, tuple(k.casefold() for k in effect.get("keywords", ())))
                if not white_grant:
                    devoid, = [n for n in face.nodes if n.event == "continuous"]
                    self.assertEqual("all", devoid.active_zone)
                    self.assertIn("continuous.characteristics.devoid", devoid.capability_dependencies)
                    self.assertEqual(("B",), record.color_identity)
                for old, new in (("also gain", "may also gain"), ("first strike until", "first strike if able until"),
                                 ("until end of turn.", "until your next turn.")):
                    changed = replace(record, oracle_text=record.oracle_text.replace(old, new, 1))
                    self.assertTrue(compile_oracle_card(changed, **settings).material_residuals, changed.oracle_text)

    def check(self, game, card, stats, strike):
        live = game.state.cards[card.object_id]
        self.assertEqual("battlefield", live.zone)
        actual = tuple(game.engine._numeric_stat(live.object_id, stat) for stat in ("power", "toughness"))
        self.assertEqual(stats, actual, card.ref)
        self.assertEqual(strike, "first strike" in game.engine._combat_keywords(live), card.ref)

    def recolor(self, game, lens, target, color):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        ability, = [row for row in actions if row["id"].startswith("activate:" + lens.ref + ":")]
        result = game.act("pilot:A", {"action_id": ability["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.reject(game, "A", {"action_id": "choose", "choice": "C"})
        result = game.act("pilot:A", {"action_id": "choose", "choice": color})
        self.assertTrue(result.ok, result.summary)
        live = game.state.cards[target.object_id]
        self.assertEqual({color}, set(game.engine._effective_card_data(live)["colors"]))

    def test_color_at_resolution_locks_first_strike_and_late_entries_get_neither_grant(self):
        for i, (name, land, price, toughness, white_grant) in enumerate(self.cases):
            with self.subTest(name=name):
                game = self.session(998060 + i)
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, name, zone="hand")
                colorless = self.add(game.engine, "Memnite")
                white = self.add(game.engine, "Suntail Hawk")
                mixed = self.add(game.engine, "Cruel Celebrant")
                other = self.add(game.engine, "Grizzly Bears")
                change = self.add(game.engine, "Memnite", ref="recolored-in-response")
                eligible = "Suntail Hawk" if white_grant else "Memnite"
                enemy = self.add(game.engine, eligible, seat="B", ref="opponent")
                late = self.add(game.engine, eligible, zone="hand", ref="later")
                secret = self.add(game.engine, "Counterspell", seat="C", zone="hand", ref="unrelated-hand-card")
                lenses = [self.add(game.engine, "Distorting Lens", ref=f"lens-{j}") for j in range(2 + white_grant)]
                for j in range(price + white_grant):
                    self.add(game.engine, land, ref=f"fund-{j}")
                if not white_grant:
                    moonlace = self.add(game.engine, "Moonlace", zone="hand", seat="B")
                    self.add(game.engine, "Island", seat="B")
                prepare_checkpoint(self, game, source, lenses[0])
                self.reject(game, "D", {"action_id": "cast:" + source.ref, "pay": "auto"})
                self.cast_for(game, "A", source)
                self.assertEqual([], game.state.stack[-1].targets)
                self.assertEqual(price, game.state.stack[-1].context["mana_spent_total"])
                self.recolor(game, lenses[0], change, "W")
                self.check(game, change, (1, 1), False)
                self.assertEqual(1, len(game.state.stack))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                bonus = (3, 1 + toughness)
                self.check(game, colorless, bonus, not white_grant)
                self.check(game, white, bonus, white_grant)
                self.check(game, change, bonus, white_grant)
                self.check(game, mixed, (3, 2 + toughness), white_grant)
                self.check(game, other, (4, 2 + toughness), False)
                self.check(game, enemy, (1, 1), False)
                self.assertNotIn("first strike", game.engine._combat_keywords(game.state.cards[lenses[0].object_id]))
                recipient = white if white_grant else colorless
                self.recolor(game, lenses[1], recipient, "U")
                self.check(game, recipient, bonus, True)
                if white_grant:
                    self.recolor(game, lenses[2], other, "W")
                else:
                    self.cast_for(game, "B", moonlace, [other.ref])
                    self.assertIsNone(self.resolve(game))
                    self.assertFalse(game.engine._effective_card_data(game.state.cards[other.object_id])["colors"])
                self.check(game, other, (4, 2 + toughness), False)
                self.cast_for(game, "A", late)
                self.assertIsNone(self.resolve(game))
                self.check(game, late, (1, 1), False)
                self.check(game, recipient, bonus, True)
                self.cleanup(game)
                for card in (white, colorless, change, late, enemy):
                    self.check(game, card, (1, 1), False)
                self.check(game, mixed, (1, 2), False)
                self.check(game, other, (2, 2), False)
                self.finish(game, secret)

    def test_copies_lock_each_controllers_own_creatures_and_ignore_phased_out_objects(self):
        for i, (name, land, price, toughness, white_grant) in enumerate(self.cases):
            with self.subTest(name=name):
                game = self.session(998070 + i)
                source = self.add(game.engine, name, zone="hand")
                copy = self.add(game.engine, "Twincast", seat="B", zone="hand")
                matching = "Suntail Hawk" if white_grant else "Memnite"
                teams = {
                    seat: (self.add(game.engine, matching, seat=seat, ref="match-" + seat),
                           self.add(game.engine, "Grizzly Bears", seat=seat, ref="other-" + seat))
                    for seat in "AB"
                }
                phased = self.add(game.engine, matching, ref="phased")
                phased.phased_out = True
                for j in range(price):
                    self.add(game.engine, land, ref=f"fund-{j}")
                for j in range(2):
                    self.add(game.engine, "Island", seat="B", ref=f"copy-fund-{j}")
                prepare_checkpoint(self, game, source, copy)
                self.cast_for(game, "A", source)
                self.cast_for(game, "B", copy, [game.state.stack[-1].ref])
                self.resolve_top(game)
                self.assertEqual(("spell_copy", "B"), (game.state.stack[-1].kind, game.state.stack[-1].controller))
                self.resolve_top(game)
                self.check(game, teams["A"][0], (1, 1), False)
                self.check(game, teams["A"][1], (2, 2), False)
                self.check(game, teams["B"][0], (3, 1 + toughness), True)
                self.check(game, teams["B"][1], (4, 2 + toughness), False)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                for hit, miss in teams.values():
                    self.check(game, hit, (3, 1 + toughness), True)
                    self.check(game, miss, (4, 2 + toughness), False)
                self.check(game, phased, (1, 1), False)
                self.cleanup(game)
                for hit, miss in teams.values():
                    self.check(game, hit, (1, 1), False)
                    self.check(game, miss, (2, 2), False)
                loaded = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(loaded.state))

    def test_devoid_uses_no_black_color_and_a_later_stack_color_change_expires_on_departure(self):
        game = self.session(998080)
        source = self.add(game.engine, "Swarm Surge", zone="hand")
        for zone in ("library", "graveyard", "exile"):
            card = self.add(game.engine, "Swarm Surge", zone=zone, ref=f"devoid-{zone}")
            self.assertFalse(game.engine._effective_card_data(card)["colors"])
        recipient = self.add(game.engine, "Forerunner of Slaughter")
        recolor = self.add(game.engine, "Thoughtlace", zone="hand", seat="B")
        remove = self.add(game.engine, "Humble", zone="hand", seat="B")
        self.add(game.engine, "Island", seat="B")
        for i in range(2):
            self.add(game.engine, "Plains", seat="B", ref=f"answer-{i}")
        for i in range(3):
            self.add(game.engine, "Swamp", ref=f"mana-{i}")
        prepare_checkpoint(self, game, source, recolor, recipient, remove)
        self.assertFalse(game.engine._effective_card_data(source)["colors"])
        self.cast_for(game, "A", source)
        ref = game.state.stack[-1].ref
        self.assertEqual(set(), game.engine._source_colors_for_ref(ref))
        self.cast_for(game, "B", recolor, [ref])
        self.resolve_top(game)
        self.assertEqual({"U"}, game.engine._source_colors_for_ref(ref))
        self.cast_for(game, "B", remove, [recipient.ref])
        self.resolve_top(game)
        changed = game.engine._effective_card_data(game.state.cards[recipient.object_id])
        self.assertNotIn("Devoid", changed["keywords"])
        self.assertFalse(changed["colors"])
        self.check(game, recipient, (0, 1), False)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertFalse(game.engine._effective_card_data(game.state.cards[source.object_id])["colors"])
        self.check(game, recipient, (2, 1), True)
        self.replay(game, load=True)


_CREATURE_SET_FORMATS = {
    "alchemy": "not_legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
    "duel": "legal", "future": "not_legal", "gladiator": "legal", "historic": "legal", "legacy": "legal",
    "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal", "pauper": "not_legal",
    "paupercommander": "not_legal", "penny": "not_legal", "pioneer": "legal", "predh": "not_legal",
    "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "legal",
    "tlr": "not_legal", "vintage": "legal",
}
_CREATURE_SET_FIXTURE = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [
        {
            "oracle_id": "ebdd2ac6-5159-4e71-9a12-3005c843686b", "name": "Hazardous Conditions",
            "mana_cost": "{2}{B}{G}", "cmc": 4.0, "type_line": "Sorcery",
            "oracle_text": "Creatures with no counters on them get -2/-2 until end of turn.",
            "power": None, "toughness": None, "loyalty": None, "defense": None, "layout": "normal",
            "released_at": "2020-11-12", "colors": ["B", "G"], "color_identity": ["B", "G"],
            "keywords": [], "produced_mana": [], "faces": [], "legalities": _CREATURE_SET_FORMATS,
        },
        {
            "oracle_id": "4d877c28-5276-4ea6-91c6-eeed890ca545", "name": "Dead of Winter",
            "mana_cost": "{2}{B}", "cmc": 3.0, "type_line": "Sorcery",
            "oracle_text": "All nonsnow creatures get -X/-X until end of turn, where X is the number of snow "
                           "permanents you control.",
            "power": None, "toughness": None, "loyalty": None, "defense": None, "layout": "normal",
            "released_at": "2019-06-14", "colors": ["B"], "color_identity": ["B"],
            "keywords": [], "produced_mana": [], "faces": [],
            "legalities": {
                **_CREATURE_SET_FORMATS, "brawl": "not_legal", "competitivebrawl": "not_legal",
                "gladiator": "not_legal", "historic": "not_legal", "penny": "legal", "pioneer": "not_legal",
                "timeless": "not_legal", "tlr": "legal",
            },
        },
    ],
    "rulings": [
        {
            "oracle_id": "ebdd2ac6-5159-4e71-9a12-3005c843686b", "published_at": "2016-09-20", "source": "wotc",
            "comment": "Hazardous Conditions doesn't care what kind of counter a creature has on it. Whether "
                       "+1/+1, -1/-1, charge, or fate, any kind of counter causes a creature to be "
                       "unaffected.",
        },
        {
            "oracle_id": "ebdd2ac6-5159-4e71-9a12-3005c843686b", "published_at": "2016-09-20", "source": "wotc",
            "comment": "The set of creatures affected by Hazardous Conditions is determined as the spell "
                       "resolves. Creatures that get a counter later in the turn will continue to get -2/-2. "
                       "Creatures that enter the battlefield or lose their counters later in the turn and "
                       "noncreature permanents that become creatures later in the turn won't get -2/-2.",
        },
        {
            "oracle_id": "4d877c28-5276-4ea6-91c6-eeed890ca545", "published_at": "2019-06-14", "source": "wotc",
            "comment": "Dead of Winter affects only creatures that aren’t snow creatures at the time it "
                       "resolves. Creatures that enter the battlefield later in the turn won’t get -X/-X.",
        },
        {
            "oracle_id": "4d877c28-5276-4ea6-91c6-eeed890ca545", "published_at": "2019-06-14", "source": "wotc",
            "comment": "The value of X is determined only as Dead of Winter begins to resolve. It won’t "
                       "change later in the turn if the number of snow permanents you control changes.",
        },
    ],
}


class ResolutionLockedCreaturePenaltyTests(InheritedNativeFixture, unittest.TestCase):
    _assert_stats = QualifiedCreatureSetActivationTests._assert_stats

    def cleanup(self, game):
        from test_qualified_public_history import QualifiedPublicHistoryNativeTests

        # The two returned Wolverines can put the active player above the hand limit.
        turn = game.state.turn_sequence
        QualifiedPublicHistoryNativeTests.until(self, game, lambda s: s.state.turn_sequence > turn)
        self.assertEqual(turn + 1, game.state.turn_sequence)

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        source = folder / "creature-penalties.json"
        source.write_text(json.dumps(_CREATURE_SET_FIXTURE), encoding="utf-8")
        support = [
            write_fixture_card_subset(fixtures, folder, filename + "-cards.json", names)
            for filename, names in (
                ("bound-static-declaration", {"Battlegrowth", "Vampire Hexmage", "Island"}),
                ("landwalk-as-though", {"Swamp", "Snow-Covered Swamp"}),
                ("additional-continuous-carriers", {"Hill Giant"}),
                ("conditional-recipient", {"Mutavault"}),
                ("activation-restriction-material", {"Memnite"}),
                ("b11-w1", {"Karplusan Wolverine"}),
            )
        ]
        path = folder / "creature-penalties.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", source, *support], path)
        finish_bound_native_database(cls, path, deck_name="Resolution-time creature sets")

    def test_untargeted_sets_and_one_declared_snow_count_require_their_own_authorities(self):
        from quorune.characteristic_fragments import CharacteristicQuantityScope
        from quorune.object_predicate import COUNTER_ABSENCE_QUERY_CAPABILITY, CounterAbsenceSpec
        from quorune.query_effect_amount_model import (
            DECLARED_AMOUNT_CAPABILITY, PUBLIC_QUERY_AMOUNT_CAPABILITY, PublicQueryAmountSpec,
        )
        from quorune.rules.fixed_resolution_characteristic_shapes import FIXED_RESOLUTION_CHARACTERISTICS_CAPABILITY
        from test_controller_creature_keyword_absence import register_card

        for row in _CREATURE_SET_FIXTURE["cards"]:
            with self.subTest(name=row["name"]):
                oid = row["oracle_id"]
                record = self.db.by_oracle_id(oid)
                ir = compile_oracle_card(
                    record, capability_registry=self.registry, capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertEqual(row["oracle_text"], record.oracle_text[node.span.start:node.span.end])
                self.assertIsNone(node.target_schema)
                effect, = node.effects
                self.assertEqual("modify_all_matching_permanents_until_end_of_turn", effect["op"])
                query = ObjectQuerySpec.from_dict(effect["predicate"])
                self.assertEqual((("battlefield",), ("creature",), None),
                                 (query.zones, query.types_all, query.controller))
                owners = [FIXED_RESOLUTION_CHARACTERISTICS_CAPABILITY]
                if record.name == "Hazardous Conditions":
                    self.assertEqual(CounterAbsenceSpec(None), query.state_predicate.counter_absence)
                    self.assertEqual((-2, -2), (effect["power"], effect["toughness"]))
                    owners.append(COUNTER_ABSENCE_QUERY_CAPABILITY)
                else:
                    self.assertEqual(ObjectQuerySpec(zones=("battlefield",), types_all=("creature",),
                                                     excluded_supertypes=("snow",)), query)
                    amount = PublicQueryAmountSpec.from_dict(effect["power"])
                    self.assertEqual(amount, PublicQueryAmountSpec.from_dict(effect["toughness"]))
                    self.assertEqual((2, -1), (amount.schema_version, amount.coefficient))
                    self.assertTrue(amount.binding_id)
                    self.assertEqual(CharacteristicQuantityScope.CONTROLLER_ZONE, amount.quantity.scope)
                    self.assertEqual(("snow",), amount.quantity.query.supertypes_all)
                    self.assertEqual(("battlefield",), amount.quantity.query.zones)
                    self.assertFalse(amount.quantity.query.types_all)
                    owners.extend((DECLARED_AMOUNT_CAPABILITY, PUBLIC_QUERY_AMOUNT_CAPABILITY))
                bound, semantics = register_card(self.db, self.registry, record.name)
                self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
                self.assertEqual("capability_closed", bound["trust_basis"])
                program, = semantics.programs_for_oracle(oid)
                self.assertIsNone(program.target_schema)
                for owner in owners:
                    self.assert_shared_capability_required(oid, owner)
                    self.assertIn(owner, program.capability_dependencies)
                    deps = tuple(dep for dep in program.capability_dependencies if dep != owner)
                    closure = self.registry.closure(deps, profile="commander_review").to_dict()
                    denied = bind_semantic_program_runtime(
                        replace(program, capability_dependencies=deps, capability_closure=closure),
                        capability_registry=self.registry, profile="commander_review",
                    )
                    self.assertFalse(denied["strict"], denied)
                    self.assertIn("capability:undeclared_runtime_dependency:" + owner, denied["blockers"])

    def test_named_counter_filters_combined_scopes_and_unbound_global_x_stay_closed(self):
        from quorune.compiler.fixed_resolution_characteristic_queries import (
            fixed_resolution_characteristic_query_is_closed,
        )
        from quorune.compiler.qualified_destruction_queries import creature_counter_absence_query

        all_snow_excluded = ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",), excluded_supertypes=("snow",),
        )
        for query in (creature_counter_absence_query(None), all_snow_excluded):
            self.assertTrue(fixed_resolution_characteristic_query_is_closed(query, target_schema=None))
            self.assertFalse(fixed_resolution_characteristic_query_is_closed(query, target_schema={"count": 1}))
            self.assertFalse(fixed_resolution_characteristic_query_is_closed(
                replace(query, controller="$controller"), target_schema=None,
            ))
        self.assertFalse(fixed_resolution_characteristic_query_is_closed(
            creature_counter_absence_query("+1/+1"), target_schema=None,
        ))
        cases = (
            ("Hazardous Conditions", "no counters", "no charge counters"),
            ("Hazardous Conditions", "no counters", "no +1/+1 counters"),
            ("Dead of Winter", ", where X is the number of snow permanents you control", ""),
            ("Dead of Winter", "snow permanents you control", "cards in target player's hand that are red"),
            ("Dead of Winter", "until end of turn", "until your next upkeep"),
            ("Dead of Winter", "nonsnow creatures", "nonsnow creatures with unknown abilities"),
        )
        for name, old, new in cases:
            with self.subTest(name=name, replacement=new):
                card = self.db.lookup(name, fuzzy=False)
                changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
                ir = compile_oracle_card(
                    changed, capability_registry=self.registry, capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def _lands(self, game, seat, *names):
        return [self.add(game.engine, name, seat=seat, ref=f"penalty-{seat}-land-{i}")
                for i, name in enumerate(names)]

    def _reload(self, game):
        loaded = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(loaded.state))
        return loaded

    def _announce(self, game, spell, lands, creature):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        action = self.action(game, "A", spell)
        self.assertFalse(action.get("target_schema"))
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
            "action_id": action["id"], "targets": [creature.ref], "pay": "auto",
        })
        self.assertFalse(any(game.state.cards[land.object_id].tapped for land in lands))
        self.cast_for(game, "A", spell)
        self.assertFalse(game.state.stack[-1].targets)
        self.assertTrue(all(game.state.cards[land.object_id].tapped for land in lands))

    def _remove_counters(self, game, hexmage, card):
        self.priority(game, "B")
        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation, = (a for a in actions if a["id"].startswith(f"activate:{hexmage.ref}:"))
        result = game.act("pilot:B", {"action_id": activation["id"], "targets": [card.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        self.assertFalse(game.state.cards[card.object_id].counters)

    def test_any_kind_of_counter_protects_only_if_present_as_the_spell_resolves(self):
        game = self.session(998090)
        spell = self.add(game.engine, "Hazardous Conditions", zone="hand")
        giant = self.add(game.engine, "Hill Giant")
        stripped = self.add(game.engine, "Grizzly Bears", seat="B", ref="stripped")
        stripped.counters["fate"] = 1
        charged = self.add(game.engine, "Grizzly Bears", seat="C", ref="charged")
        charged.counters["charge"] = 1
        smaller = self.add(game.engine, "Grizzly Bears", seat="D", ref="smaller")
        smaller.counters["-1/-1"] = 1
        saved = self.add(game.engine, "Grizzly Bears", seat="C", ref="saved")
        before, after = [self.add(game.engine, "Vampire Hexmage", seat="B", ref=f"hexmage-{i}") for i in (1, 2)]
        after.counters["charge"] = 1
        protect, grow = [self.add(game.engine, "Battlegrowth", seat="C", zone="hand", ref=f"growth-{i}")
                         for i in (1, 2)]
        late = self.add(game.engine, "Memnite", zone="hand")
        vault = self.add(game.engine, "Mutavault", seat="D")
        lands = self._lands(game, "A", "Forest", "Forest", "Swamp", "Swamp")
        self._lands(game, "C", "Forest", "Forest")
        self._lands(game, "D", "Island")
        prepare_checkpoint(self, game, spell, before, after, protect, grow, late, vault)
        self._announce(game, spell, lands, giant)
        self._remove_counters(game, before, stripped)
        self.cast_for(game, "C", protect, [saved.ref])
        self.resolve_top(game)
        self._assert_stats(game, (saved, (3, 3)), (stripped, (2, 2)), (giant, (3, 3)))
        game = self._reload(game)
        self.assertNotIn(grow.ref, json.dumps(game.packet("spectator", full=True)))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[stripped.object_id].zone)
        self._assert_stats(game, (saved, (3, 3)), (charged, (2, 2)), (smaller, (1, 1)), (giant, (1, 1)))
        self._remove_counters(game, after, charged)
        self.cast_for(game, "C", grow, [giant.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[giant.object_id].counters["+1/+1"])
        self.cast_for(game, "A", late)
        self.assertIsNone(self.resolve(game))
        self.priority(game, "D")
        current = game.state.cards[vault.object_id]
        self.assertNotIn("creature", game.engine._effective_type_parts(current)[0])
        animate, = (a for a in game.engine._activated_abilities(current) if a.cost_text == "{1}")
        result = game.act("pilot:D", {"action_id": f"activate:{current.ref}:{animate.ability_id}", "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        game = self._reload(game)
        self.assertIn("creature", game.engine._effective_type_parts(game.state.cards[vault.object_id])[0])
        self._assert_stats(game, (giant, (2, 2)), (charged, (2, 2)), (late, (1, 1)), (vault, (2, 2)))
        self.cleanup(game)
        self._assert_stats(game, (giant, (4, 4)), (charged, (2, 2)), (late, (1, 1)))
        self.assertNotIn("creature", game.engine._effective_type_parts(game.state.cards[vault.object_id])[0])
        self._reload(game)

    def test_only_own_snow_permanents_count_once_before_the_set_and_amount_are_locked(self):
        for snow in (False, True):
            with self.subTest(snow=snow):
                game = self.session(998091 + snow)
                spell = self.add(game.engine, "Dead of Winter", zone="hand")
                giant = self.add(game.engine, "Hill Giant")
                bear = self.add(game.engine, "Grizzly Bears", seat="B")
                foreign = self.add(game.engine, "Karplusan Wolverine", seat="B", ref="foreign-snow")
                late = self.add(game.engine, "Memnite", zone="hand")
                lands = self._lands(game, "A", "Swamp", "Swamp", "Snow-Covered Swamp" if snow else "Swamp")
                self._lands(game, "B", "Island", "Island", "Snow-Covered Swamp")
                if snow:
                    first, second = [self.add(game.engine, "Karplusan Wolverine", ref=f"snow-{i}") for i in (1, 2)]
                    before, after = [self.add(game.engine, "Unsummon", seat="B", zone="hand", ref=f"bounce-{i}")
                                     for i in (1, 2)]
                prepare_checkpoint(self, game, spell, late)
                self._announce(game, spell, lands, bear)
                if snow:
                    self.cast_for(game, "B", before, [first.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[first.object_id].zone)
                    self.assertNotIn(after.ref, json.dumps(game.packet("pilot:A", full=True)))
                game = self._reload(game)
                self._assert_stats(game, (giant, (3, 3)), (bear, (2, 2)))
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard" if snow else "battlefield", game.state.cards[bear.object_id].zone)
                self._assert_stats(game, (foreign, (1, 1)), (giant, (1, 1) if snow else (3, 3)))
                if snow:
                    self._assert_stats(game, (second, (1, 1)))
                    self.cast_for(game, "B", after, [second.ref])
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("hand", game.state.cards[second.object_id].zone)
                else:
                    self._assert_stats(game, (bear, (2, 2)))
                self.cast_for(game, "A", late)
                self.assertIsNone(self.resolve(game))
                game = self._reload(game)
                self._assert_stats(game, (late, (1, 1)), (giant, (1, 1) if snow else (3, 3)))
                self.cleanup(game)
                self._assert_stats(game, (late, (1, 1)), (giant, (3, 3)), (foreign, (1, 1)))
                self._reload(game)
