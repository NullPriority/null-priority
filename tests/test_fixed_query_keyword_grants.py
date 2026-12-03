from __future__ import annotations

import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from common import (
    ROOT,
    change_permanent_counter,
    keep_all,
    load_assets,
    make_session,
)
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import ToxicSpec, ability_fragment_to_dict
from quorune.aerial_blocking import aerial_block_verdict
from quorune.attachments import attach_objects
from quorune.card_programs import compile_card_program
from quorune.carddb import CardDatabase, CardRecord
from quorune.combat import (
    assigns_in_damage_step,
    first_strike_step_required,
    ordinary_second_step_combatants,
)
from quorune.combat_damage_assignment import (
    build_combat_damage_assignment_proposal,
    CombatDamageParticipant,
)
from quorune.combat_damage_snapshot import (
    CombatAttackRelationship,
    CombatBlockRelationship,
    CombatDamageRecipient,
    CombatDamageSnapshot,
)
from quorune.defender import defender_prohibits_attack
from quorune.compiler.continuous_templates import (
    fixed_query_characteristic_grant_handler,
    fixed_query_keyword_grant_handler,
    fixed_power_toughness_anthem_handler,
)
from quorune.compiler.fixed_public_characteristic_sets import (
    fixed_public_characteristic_set_effect_template,
)
from quorune.compiler.public_state_queries import (
    fixed_characteristic_battlefield_query_subject,
)
from quorune.continuous_effects import (
    CharacteristicState,
    ContinuousEffect,
    ContinuousOperation,
    Layer,
    evaluate_continuous_effects,
    order_continuous_effects,
)
from quorune.counter_placement import (
    CounterPlacementRequest,
    place_counters,
)
from quorune.damage_source import represented_toxic_value
from quorune.deck import DeckDefinition, DeckEntry
from quorune.haste import (
    is_summoning_sick,
    summoning_sickness_prohibits_attack,
    summoning_sickness_prohibits_tap_or_untap_cost,
)
from quorune.menace import current_menace_restriction
from quorune.model import CardInstance
from quorune.object_predicate import ObjectQuerySpec
from quorune.oracle_ir import register_generated_programs
from quorune.record import checkpoint_envelope, replay_record
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.semantic_runtime import (
    ContinuousEffectSourceContext,
    default_continuous_effect_component_registry,
    SemanticNodeError,
)
from quorune.tap_state import tap_declared_attackers
from scripts.build_test_database import build_fixture_database


HANDLER_ID = "continuous.ability.fixed-query-keyword-grant.v1"
TEMPLATE_ID = "continuous-fixed-query-keyword-grant-v2"
CHARACTERISTIC_HANDLER_ID = (
    "continuous.characteristics.fixed-query-grant.v1"
)
CHARACTERISTIC_TEMPLATE_ID = (
    "continuous-fixed-query-characteristic-grant-v1"
)
BASE_CAPABILITY = "continuous.ability.fixed_query_keyword_grant"
ANTHEM_HANDLER_ID = "continuous.anthem.fixed-query.v2"
_TOXIC_GRANT_TEXT = "Other Birds you control have toxic 2."
_TOXIC_GRANT_HANDLER = "continuous.ability.fixed-query-subtype-toxic-grant.v1"
_TOXIC_GRANT_CAPABILITY = "continuous.ability.fixed_subtype_toxic_grant"


class QueriedToxicGrantModelTests(unittest.TestCase):
    def test_queried_toxic_grant_requires_one_matching_typed_fragment(self):
        from quorune.semantic_runtime.continuous_components import FixedQuerySubtypeToxicGrantHandler

        self.assertIsNone(fixed_query_keyword_grant_handler(_TOXIC_GRANT_TEXT))
        compiled = fixed_query_keyword_grant_handler(_TOXIC_GRANT_TEXT, allow_subtype_toxic=True)
        self.assertIsNotNone(compiled)
        _, descriptor, dependencies = compiled
        self.assertEqual((_TOXIC_GRANT_HANDLER, 1), (descriptor["handler_id"], descriptor["schema_version"]))
        self.assertTrue({_TOXIC_GRANT_CAPABILITY, BASE_CAPABILITY, "damage.result.toxic"} <= set(dependencies))
        predicate = ObjectQuerySpec(zones=("battlefield",), subtypes_all=("bird",))
        self.assertEqual({"target_controller": "source_controller", "predicate": predicate.to_dict(), "exclude_source": True},
                         descriptor["condition"])
        fragment = ability_fragment_to_dict(ToxicSpec(value=2))
        self.assertEqual({"add_abilities": ["Toxic 2"], "add_ability_fragments": [fragment]}, descriptor["modifier"])
        handler = FixedQuerySubtypeToxicGrantHandler()
        self.assertEqual((ToxicSpec(value=2),), handler.validate(descriptor).fragments)
        for modifier in (
            {"add_abilities": ["Toxic 2"]},
            {"add_abilities": ["Toxic 3"], "add_ability_fragments": [fragment]},
            {"add_abilities": ["Toxic 2"], "add_ability_fragments": [fragment, fragment]},
            {"add_abilities": ["Toxic 2", "Flying"], "add_ability_fragments": [fragment]},
        ):
            with self.subTest(modifier=modifier), self.assertRaises(SemanticNodeError):
                handler.validate({**descriptor, "modifier": modifier})
        for condition in (
            {**descriptor["condition"], "exclude_source": False},
            {**descriptor["condition"], "target_controller": "any"},
            {**descriptor["condition"], "predicate": ObjectQuerySpec(zones=("battlefield",), subtypes_any=("bird", "cat")).to_dict()},
        ):
            with self.subTest(condition=condition), self.assertRaises(SemanticNodeError):
                handler.validate({**descriptor, "condition": condition})
        for text in ("Birds you control have toxic 2.", "Other Birds have toxic 2.",
                     "Other Birds you control have toxic X.", "Other Birds you control have toxic 2 and flying."):
            with self.subTest(text=text):
                self.assertIsNone(fixed_query_keyword_grant_handler(text, allow_subtype_toxic=True))
        self.assertIsNone(fixed_query_characteristic_grant_handler("Other Birds you control get +1/+1 and have toxic 2."))
        self.assertIsNotNone(fixed_query_keyword_grant_handler("Other Birds you control have flying."))

    def test_omitting_queried_toxic_fragment_is_detected(self):
        from dataclasses import replace
        from quorune.semantic_runtime.continuous_components import FixedQuerySubtypeToxicGrantHandler

        _, descriptor, _ = fixed_query_keyword_grant_handler(_TOXIC_GRANT_TEXT, allow_subtype_toxic=True)
        context = ContinuousEffectSourceContext("rosin-aerie", "aerie", "A", 2, "aerie:grant")
        handler = FixedQuerySubtypeToxicGrantHandler()

        def result():
            lowered, = handler.lower(descriptor, context)
            data = {
                "keywords": [op.value for op in lowered.operations if op.op == "add_ability"],
                "ability_fragments": [op.value for op in lowered.operations if op.op == "add_ability_fragment"],
            }
            return represented_toxic_value(data)

        self.assertEqual(2, result())
        lowered, = handler.lower(descriptor, context)
        mutant = replace(lowered, operations=tuple(op for op in lowered.operations if op.op != "add_ability_fragment"))
        with mock.patch.object(FixedQuerySubtypeToxicGrantHandler, "lower", return_value=(mutant,)):
            self.assertIsNone(result())


class QueriedToxicGrantNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        directory = Path(cls.temporary.name)
        fixture = directory / "rosin-aerie-originals.json"
        cards = []
        for index, name, type_line, mana, value, colors, text, keywords, power, toughness in (
            (3455, "Rosin Aerie", "Creature — Bird", "{3}{G}", 4, ["G"], _TOXIC_GRANT_TEXT, [], "2", "3"),
            (3456, "Briar Tern", "Creature — Bird", "{1}{G}", 2, ["G"], "Toxic 2", ["Toxic"], "2", "2"),
            (3457, "Hollow Kite", "Creature — Bird", "{2}", 2, [], "", [], "1", "3"),
            (3458, "Algaeward Wisp", "Creature — Frog", "{1}{G}", 2, ["G"], "", [], "2", "2"),
            (3459, "Spun Feathers", "Kindred Enchantment — Bird", "{2}{G}", 3, ["G"], "", [], None, None),
            (3460, "Varnish Wash", "Instant", "{3}{U}", 4, ["U"], "Return target creature to its owner’s hand.", [], None, None),
        ):
            cards.append({
                "oracle_id": f"00000000-0000-4000-8000-{index:012d}", "name": name, "type_line": type_line,
                "mana_cost": mana, "cmc": value, "colors": colors, "color_identity": colors,
                "oracle_text": text, "keywords": keywords, "power": power, "toughness": toughness,
                "layout": "normal", "released_at": "2024-01-01", "legalities": {"commander": "legal"},
            })
        fixture.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
        path = directory / "rosin-aerie.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Rosin aerie", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_queried_toxic_grants_are_live_cumulative_and_replay_combat_poison(self):
        def toxic(game, card):
            return represented_toxic_value(game.engine._effective_card_data(card.object_id))

        for depart in (False, True):
            with self.subTest(provider_departs=depart):
                game = self.session(3455101 + int(depart))
                first = self.add(game.engine, "Rosin Aerie", ref="first-aerie")
                second = self.add(game.engine, "Rosin Aerie", ref="second-aerie")
                attacker = self.add(game.engine, "Briar Tern")
                foreign = self.add(game.engine, "Hollow Kite", seat="B")
                nonmember = self.add(game.engine, "Algaeward Wisp")
                kindred = self.add(game.engine, "Spun Feathers")
                response = self.add(game.engine, "Varnish Wash", zone="hand")
                attacker.acquired_control_turn_count = -1
                foreign.tapped = True
                for fixture in (first, attacker, response):
                    self.assert_closed(game, fixture)
                game.state.config.semantic_policy = "trusted_only"
                self.prepare(game, mana={"C": 3, "U": 1})
                self.checkpoint(game)
                self.assertEqual((2, 2, 6, 0, 0, 4), tuple(toxic(game, card) for card in
                                                          (first, second, attacker, foreign, nonmember, kindred)))
                if depart:
                    self.cast(game, "A", response, [second.ref])
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("hand", game.state.cards[second.object_id].zone)
                    self.assertEqual((0, 4, 2), tuple(toxic(game, card) for card in (first, attacker, kindred)))

                self.attack(game, [(attacker, "B")])
                game = self.replay(game, load=True)
                cutoff = game.state.event_sequence
                self.until(game, lambda current: current.state.players["B"].life == 38
                           or getattr(current.state.pending_decision, "kind", None) == "combat.damage")
                if getattr(game.state.pending_decision, "kind", None) == "combat.damage":
                    result = game.act(game.pending_principals()[0], {
                        "action_id": "assign_damage", "assignments": [{"source": attacker.ref, "target": "B", "amount": 2}],
                    })
                    self.assertTrue(result.ok, result.summary)
                expected = 4 if depart else 6
                self.assertEqual(38, game.state.players["B"].life)
                self.assertEqual({"A": 0, "B": expected, "C": 0, "D": 0},
                                 {seat: player.poison for seat, player in game.state.players.items()})
                combat, = (event for event in game.state.events if event.event_id > cutoff and event.code == "combat.damage")
                damage, = combat.details["damage_events"]
                self.assertEqual((attacker.ref, "B", 2, expected), (damage["source"], damage["target"],
                                                                  damage["amount"], damage["source_toxic_value"]))
                self.replay(game, load=True)


SOURCE_NAMES = (
    "Aggressive Mammoth",
    "Cloudshredder Sliver",
    "Knighthood",
    "Levitation",
    "Mass Hysteria",
    "Rage Reflection",
    "Serra's Blessing",
)
COMPLETE_CARD_LOWER_BOUND = (
    "Abzan Battle Priest",
    "Abzan Falconer",
    "Ainok Bond-Kin",
    "Anaba Spirit Crafter",
    "Aven Brigadier",
    "Azorius Skyguard",
    "Bad Moon",
    "Blade Sliver",
    "Bonesplitter Sliver",
    "Bushmaster, Coiled Henchman",
    "Crowned Ceratok",
    "Cumber Stone",
    "Dampening Pulse",
    "Deranged Hermit",
    "Dread of Night",
    "Dreadhorde Twins",
    "Duskshell Crawler",
    "Elesh Norn, Grand Cenobite",
    "Eternal Skylord",
    "Exava, Rakdos Blood Witch",
    "Field Marshal",
    "Glass of the Guildpact",
    "Gleaming Overseer",
    "Gnarlid Colony",
    "Hagra Constrictor",
    "Haunter of Nightveil",
    "Kaervek, the Spiteful",
    "Longshot Squad",
    "Maze Abomination",
    "Maze Behemoth",
    "Maze Glider",
    "Maze Rusher",
    "Maze Sentinel",
    "Mer-Ek Nightblade",
    "Might Sliver",
    "Muscle Sliver",
    "Myr Matrix",
    "Night of Souls' Betrayal",
    "Plated Sliver",
    "Pridemalkin",
    "Sapphire Drake",
    "Sinew Sliver",
    "Skatewing Spy",
    "Stronghold Taskmaster",
    "Trollbred Guardian",
    "Tuskguard Captain",
    "Urborg Shambler",
    "Vizier of the Scorpion",
    "Watcher Sliver",
    "Zuberi, Golden Feather",
)


class _NoRulingsDatabase:
    @staticmethod
    def rulings(record):
        del record
        return ()


def _permanent(
    text: str,
    *,
    suffix: int,
    name: str,
    type_line: str = "Enchantment",
) -> CardRecord:
    return CardRecord(
        oracle_id=f"00000000-0000-4000-8000-{suffix:012d}",
        name=name,
        mana_cost="{1}",
        mana_value=1.0,
        type_line=type_line,
        oracle_text=text,
        power=None,
        toughness=None,
        loyalty=None,
        defense=None,
        colors=(),
        color_identity=(),
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="2026-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


class FixedQueryKeywordGrantCompilerTests(unittest.TestCase):
    def test_legendaries_use_a_live_controlled_permanent_set_for_fixed_ward(self):
        from quorune.compiler.public_state_queries import fixed_battlefield_query_subject
        from quorune.semantic_runtime.continuous_components import FixedQueryKeywordGrantHandler
        from quorune.trigger_participation import WardSpec

        cases = (
            ('Legendary permanents you control', 'have', (), False),
            ('Each legendary permanent you control', 'has', (), False),
            ('Each other legendary permanent you control', 'has', (), True),
            ('Legendary creatures you control', 'have', ('creature',), False),
        )
        for subject, verb, card_types, exclude_source in cases:
            with self.subTest(subject=subject):
                compiled = fixed_query_keyword_grant_handler(f'{subject} {verb} ward {{3}}.')
                self.assertIsNotNone(compiled)
                template, descriptor, capabilities = compiled
                self.assertEqual(TEMPLATE_ID, template)
                self.assertIn('trigger.keyword.ward.fixed_generic', capabilities)
                receiver = ObjectQuerySpec(zones=('battlefield',), types_all=card_types, supertypes_all=('legendary',))
                self.assertEqual(('source_controller', receiver, exclude_source), fixed_battlefield_query_subject(subject))
                self.assertEqual((WardSpec(generic_cost=3),), FixedQueryKeywordGrantHandler().validate(descriptor).fragments)

        for rejected in (
            'Legendary permanents your opponents control have ward {3}.',
            'Legendary permanent cards you own have ward {3}.',
            'Each legendary permanent you control with a counter on it has ward {3}.',
            'Each legendary permanent you control has ward {X}.',
        ):
            with self.subTest(rejected=rejected):
                self.assertIsNone(fixed_query_keyword_grant_handler(rejected))

    def test_singular_each_query_modifiers_keep_subtype_union_and_source_exclusion(self):
        import re
        from quorune.oracle_ir import compile_oracle_card
        registry=load_default_capability_registry()
        for index,text in enumerate((
            "Each creature you control that's a Wolf or a Werewolf gets +1/+1 and has trample.",
            "Each other creature you control that's a Wolf or a Werewolf gets +1/+1.",
        )):
            with self.subTest(text=text):
                ir=compile_oracle_card(_permanent(text,suffix=363110001+index,name='Generic Singular Query Observer'),capability_registry=registry,capability_profile='commander_review')
                self.assertEqual('exact',ir.status,ir.material_residuals)
                node=ir.faces[0].nodes[0]
                self.assertEqual(text,node.text)
                descriptor=node.handlers[0]
                self.assertEqual(['werewolf','wolf'],descriptor['condition']['predicate']['subtypes_any'])
                self.assertEqual(index==1,descriptor['condition']['exclude_source'])
                self.assertEqual('source_controller',descriptor['condition']['target_controller'])
                default_continuous_effect_component_registry().validate(descriptor)
                program=compile_card_program(_NoRulingsDatabase(),_permanent(text,suffix=363110001+index,name='Generic Singular Query Observer'),
                    capability_registry=registry,capability_profile='commander_review',trust_level='trusted')
                from quorune.card_programs import bind_card_program_runtime
                self.assertTrue(bind_card_program_runtime(program,capability_registry=registry,profile='commander_review')['strict_capability_ready'])
        self.assertIsNone(fixed_query_characteristic_grant_handler("Each creature you control that's a Wolf or a Werewolf gets +X/+X and has trample."))
        self.assertIsNone(fixed_query_characteristic_grant_handler("Each creature you control that's a Wolf or unrepresented gets +1/+1 and has trample."))
        with mock.patch('quorune.compiler.continuous_templates._FIXED_QUERY_CHARACTERISTIC_GRANT', re.compile(r'(?!)')):
            self.assertIsNone(fixed_query_characteristic_grant_handler("Each creature you control that's a Wolf or a Werewolf gets +1/+1 and has trample."))

    def test_public_query_protection_grants_keep_typed_quality_and_reject_unbound_labels(self):
        from quorune.semantic_runtime.continuous_components import (
            FixedQueryProtectionGrantHandler, FixedQueryCharacteristicProtectionGrantHandler,
        )
        from quorune.compiler.continuous_templates import fixed_query_characteristic_grant_handler
        from quorune.ability_fragments import ProtectionSpec
        for text in ('All creatures have protection from black.',
                     'Other Cats you control have protection from Dogs.'):
            compiled=fixed_query_keyword_grant_handler(text)
            self.assertIsNotNone(compiled,text)
            self.assertIn('protection.typed.debt',compiled[2])
            node=FixedQueryProtectionGrantHandler().validate(compiled[1])
            self.assertTrue(all(isinstance(f,ProtectionSpec) for f in node.fragments))
            self.assertEqual(('Protection',),node.abilities)
            malformed=copy.deepcopy(compiled[1]);malformed['schema_version']=1
            with self.assertRaises(ValueError):FixedQueryProtectionGrantHandler().validate(malformed)
            malformed=copy.deepcopy(compiled[1]);malformed['modifier']['add_ability_fragments']*=2
            with self.assertRaises(ValueError):FixedQueryProtectionGrantHandler().validate(malformed)
            malformed=copy.deepcopy(compiled[1]);malformed['modifier']['add_ability_fragments']=[]
            with self.assertRaises(ValueError):FixedQueryProtectionGrantHandler().validate(malformed)
        self.assertIsNone(fixed_query_keyword_grant_handler('All creatures have protection from the chosen player.'))
        combined=fixed_query_characteristic_grant_handler('Creatures you control get +1/+1 and have protection from black.')
        self.assertIsNotNone(combined)
        node=FixedQueryCharacteristicProtectionGrantHandler().validate(combined[1])
        self.assertEqual((1,1),(node.power,node.toughness))
        self.assertEqual('B',node.fragments[0].quality)
    def test_live_keyword_trigger_grants_carry_exact_fragment_and_consumer_dependencies(self):
        from quorune.ability_fragments import ability_fragment_from_dict, CombatKeywordTriggerSpec, SpellCastKeywordTriggerSpec
        from quorune.compiler.continuous_templates import attached_fixed_characteristics_handler

        cases = (
            ('Other creatures you control have exalted.', 'Exalted', CombatKeywordTriggerSpec, 'combat.trigger.exalted'),
            ('Creatures you control have prowess.', 'Prowess', SpellCastKeywordTriggerSpec, 'trigger.keyword.prowess'),
            ('All Sliver creatures have flanking.', 'Flanking', CombatKeywordTriggerSpec, 'combat.trigger.flanking'),
            ('Creature tokens you control have training.', 'Training', CombatKeywordTriggerSpec, 'counter.producer.training'),
        )
        for text, label, kind, capability in cases:
            with self.subTest(text=text):
                compiled = fixed_query_keyword_grant_handler(text)
                self.assertIsNotNone(compiled)
                descriptor = compiled[1]
                self.assertEqual([label], descriptor['modifier']['add_abilities'])
                self.assertIsInstance(ability_fragment_from_dict(descriptor['modifier']['add_ability_fragments'][0]), kind)
                self.assertIn(capability, compiled[2])
                default_continuous_effect_component_registry().validate(descriptor)
        attached = attached_fixed_characteristics_handler('Enchanted creature gets +1/+1 and has flanking.')
        self.assertIsNotNone(attached)
        self.assertIn('combat.trigger.flanking', attached[2])
        default_continuous_effect_component_registry().validate(attached[1])

    def test_triggered_keyword_grant_labels_and_fragments_are_exact_and_fail_closed(self):
        from quorune.keyword_abilities import triggered_keyword_grant
        from quorune.semantic_runtime.continuous_components import FixedQueryKeywordGrantHandler

        descriptor = fixed_query_keyword_grant_handler('Creatures you control have prowess.')[1]
        handler = FixedQueryKeywordGrantHandler()
        handler.validate(descriptor)
        for text in ('Creatures you control have prowess 2.', 'Creatures you control have unknown keyword.',
                     'Creatures you control have prowess and prowess.', 'Creatures you control have bushido X.'):
            self.assertIsNone(fixed_query_keyword_grant_handler(text))
        self.assertIsNone(triggered_keyword_grant('Bushido 0'))
        self.assertIsNone(triggered_keyword_grant('Bushido -1'))
        for mutation in ('omitted','mismatched','duplicate','unknown'):
            changed = copy.deepcopy(descriptor)
            if mutation=='omitted':changed['modifier']['add_ability_fragments']=[]
            elif mutation=='mismatched':changed['modifier']['add_ability_fragments']=[triggered_keyword_grant('Exalted')[1]]
            elif mutation=='duplicate':changed['modifier']['add_ability_fragments']*=2
            else:changed['modifier']['add_ability_fragments'][0]['unknown']=True
            with self.subTest(mutation=mutation), self.assertRaises(SemanticNodeError):
                handler.validate(changed)

    def test_triggered_keyword_grant_codec_omission_mutant_is_killed(self):
        with mock.patch('quorune.compiler.attached_ability_templates.triggered_keyword_grant',return_value=None):
            with self.assertRaises(AssertionError):
                self.assertIsNotNone(fixed_query_keyword_grant_handler('Creatures you control have prowess.'))

    def test_resolution_public_stat_filter_uses_one_fixed_numeric_owner(self):
        parsed = fixed_public_characteristic_set_effect_template(
            'Other creatures you control with power 4 or greater gain trample and haste until end of turn.')
        self.assertIsNotNone(parsed)
        self.assertEqual({'characteristic': 'power', 'comparison': 'at_least', 'value': 4},
                         parsed[1][0]['predicate']['numeric_characteristic'])
        self.assertEqual('$source', parsed[1][0]['predicate']['exclude_ref'])
        self.assertIsNone(fixed_public_characteristic_set_effect_template(
            'Creatures you control with power X or greater gain haste until end of turn.'))
        self.assertIsNone(fixed_query_keyword_grant_handler(
            'Creatures you control with power 4 or greater have haste.'))

    def test_nested_subtype_body_casing_preserves_the_complete_public_query(self):
        texts = ('Other Spiders you control gain flying, first strike, trample, lifelink, and haste until end of turn.',
                 'other Spiders you control gain flying, first strike, trample, lifelink, and haste until end of turn.')
        results = [fixed_public_characteristic_set_effect_template(text) for text in texts]
        self.assertTrue(all(result is not None for result in results))
        self.assertEqual(results[0], results[1])
        self.assertIsNone(fixed_public_characteristic_set_effect_template('other NotARealSubtype you control gain haste until end of turn.'))

    def test_bare_subtype_resolution_sets_preserve_kindred_and_creature_boundaries(self):
        for text in ('All Zombies gain menace until end of turn.',
                     'Attacking Spirits get +1/+0 until end of turn.',
                     'Other Faeries you control get +1/+1 and gain flying until end of turn.'):
            with self.subTest(text=text):
                parsed = fixed_public_characteristic_set_effect_template(text)
                self.assertIsNotNone(parsed)
                self.assertEqual([], parsed[1][0]['predicate']['types_all'])
        explicit = fixed_public_characteristic_set_effect_template('Zombie creatures you control gain menace until end of turn.')
        self.assertEqual(['creature'], explicit[1][0]['predicate']['types_all'])
        self.assertIsNone(fixed_public_characteristic_set_effect_template('All Boguses gain menace until end of turn.'))
        self.assertIsNone(fixed_public_characteristic_set_effect_template('All Zombies gain menace until your next turn.'))

    def test_bare_subtype_public_queries_do_not_invent_creature_type(self):
        for subject in ("Other Faeries you control", "Other Faeries", "Faerie tokens you control"):
            with self.subTest(subject=subject):
                parsed = fixed_characteristic_battlefield_query_subject(subject)
                self.assertIsNotNone(parsed)
                self.assertEqual((), parsed[1].types_all)
                self.assertEqual(("faerie",), parsed[1].subtypes_all)
        explicit = fixed_characteristic_battlefield_query_subject("Other Faerie creatures you control")
        self.assertEqual(("creature",), explicit[1].types_all)

    def test_bare_subtype_keyword_grant_keeps_kindred_permanents_in_scope(self):
        bare = fixed_query_keyword_grant_handler("Other Faeries you control have shroud.")
        explicit = fixed_query_keyword_grant_handler("Other Faerie creatures you control have shroud.")
        self.assertIsNotNone(bare)
        self.assertIsNotNone(explicit)
        self.assertEqual([], bare[1]["condition"]["predicate"]["types_all"])
        self.assertEqual(["faerie"], bare[1]["condition"]["predicate"]["subtypes_all"])
        self.assertEqual(["creature"], explicit[1]["condition"]["predicate"]["types_all"])

    def test_extended_bare_subtype_queries_preserve_kindred_and_explicit_creature_distinction(self):
        for subject in ("Faeries or Merfolk you control", "Legendary Faeries you control"):
            with self.subTest(subject=subject):
                parsed = fixed_characteristic_battlefield_query_subject(subject)
                self.assertIsNotNone(parsed)
                self.assertEqual((), parsed[1].types_all)
        for subject in ("Faerie or Merfolk creatures you control", "creature you control that's a Faerie or Merfolk"):
            with self.subTest(subject=subject):
                parsed = fixed_characteristic_battlefield_query_subject(subject)
                self.assertIsNotNone(parsed)
                self.assertEqual(("creature",), parsed[1].types_all)
        outlaw = fixed_characteristic_battlefield_query_subject("Outlaws you control")
        self.assertEqual(("creature",), outlaw[1].types_all)

    def test_source_counter_group_anthems_preserve_live_public_query_and_named_counter(self):
        from quorune.compiler.continuous_templates import fixed_power_toughness_anthem_handler

        # CR 611.3 and 613.4c: a static bonus re-evaluates the source's
        # current counter count and the current creature recipient set.
        for text,counter in (
            ('Creatures you control get +1/+1 for each unity counter on this enchantment.','unity'),
            ('Bird creatures get +1/+1 for each feather counter on this enchantment.','feather'),
            ('Other Humans you control get +1/+1 for each hunt counter on this creature.','hunt'),
        ):
            with self.subTest(text=text):
                compiled=fixed_power_toughness_anthem_handler(text)
                self.assertIsNotNone(compiled)
                self.assertEqual(counter,compiled[1]['modifier']['source_counter'])
        for text in ('Each creature you control gets +1/+1 for each +1/+1 counter on it.',
                     'Creatures you control get +1/+1 for each counter on another creature.',
                     'Creatures you control get +1/+1 for each unity counter on target enchantment.'):
            self.assertIsNone(fixed_power_toughness_anthem_handler(text))

    def test_source_counter_anthem_descriptor_keeps_legacy_shape_and_rejects_malformed_scaling(self):
        from quorune.compiler.continuous_templates import fixed_power_toughness_anthem_handler
        from quorune.semantic_runtime.continuous_components import FixedQueryPowerToughnessAnthemHandler
        from quorune.semantic_runtime.context import SemanticNodeError

        handler=FixedQueryPowerToughnessAnthemHandler()
        old=fixed_power_toughness_anthem_handler('Creatures you control get +1/+1.')[1]
        self.assertIsNone(handler.validate(old).source_counter)
        live=fixed_power_toughness_anthem_handler(
            'Creatures you control get +1/+1 for each unity counter on this enchantment.')[1]
        handler=FixedQueryPowerToughnessAnthemHandler(
            handler_id='continuous.anthem.source-counter-query.v3',schema_version=3)
        self.assertEqual('unity',handler.validate(live).source_counter)
        for value in (True,1,None,'Unity',''):
            malformed=copy.deepcopy(live)
            malformed['modifier']['source_counter']=value
            with self.assertRaises(SemanticNodeError):handler.validate(malformed)
        malformed=copy.deepcopy(live)
        malformed['schema_version']=True
        with self.assertRaises(SemanticNodeError):handler.validate(malformed)

    def test_source_counter_anthem_missing_authority_and_producer_remain_residual(self):
        from common import ROOT
        from quorune.rules.capabilities import CapabilityRegistry
        from test_qualified_zone_event_queries import query_record
        from quorune.oracle_ir import compile_oracle_card

        record=query_record('Creatures you control get +1/+1 for each unity counter on this enchantment.')
        raw=json.loads((ROOT/'quorune/rules/capability-registry.json').read_text(encoding='utf-8'))
        next(row for row in raw['capabilities'] if row['id']=='continuous.power_toughness.fixed_anthem').update(
            status='blocked',blockers=['source-counter anthem authority omitted'])
        self.assertNotEqual('exact',compile_oracle_card(record,capability_registry=CapabilityRegistry(raw),
            capability_profile='commander_review').status)
        with mock.patch('quorune.compiler.source_counter_anthems.query_characteristic_quantity',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(record,capability_registry=self.capabilities,
                capability_profile='commander_review').status)

    def setUp(self):
        self.capabilities = load_default_capability_registry()

    def compile(self, record: CardRecord, *, trust_level: str = "trusted"):
        return compile_card_program(
            _NoRulingsDatabase(),
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            trust_level=trust_level,
        )

    @staticmethod
    def keyword_ability(program):
        return next(
            ability
            for ability in program.abilities
            if any(
                descriptor.get("handler_id") == HANDLER_ID
                for descriptor in ability.handlers
            )
        )

    def test_closed_query_grammar_compiles_exact_with_consumer_capabilities(self):
        cases = (
            (
                "Creatures you control have haste.",
                "source_controller",
                False,
                {"types_all": ["creature"]},
                ["Haste"],
                {
                    "activation.tap_untap_cost.haste",
                    "combat.attack.haste",
                },
            ),
            (
                "Other creatures you control have trample.",
                "source_controller",
                True,
                {"types_all": ["creature"]},
                ["Trample"],
                {"combat.damage.assignment.trample"},
            ),
            (
                "White creatures you control have vigilance.",
                "source_controller",
                False,
                {"types_all": ["creature"], "colors_all": ["W"]},
                ["Vigilance"],
                {"combat.attack.vigilance"},
            ),
            (
                "Artifact creatures you control have flying.",
                "source_controller",
                False,
                {"types_all": ["artifact", "creature"]},
                ["Flying"],
                {"combat.block.flying"},
            ),
            (
                "Golem creatures you control have first strike.",
                "source_controller",
                False,
                {
                    "types_all": ["creature"],
                    "subtypes_all": ["golem"],
                },
                ["First Strike"],
                {"combat.damage.participation.strike_steps"},
            ),
            (
                "Vehicles you control have flying.",
                "source_controller",
                False,
                {
                    "types_all": ["artifact"],
                    "subtypes_all": ["vehicle"],
                },
                ["Flying"],
                {"combat.block.flying"},
            ),
            (
                "Creature tokens you control have haste.",
                "source_controller",
                False,
                {"types_all": ["creature"], "token": True},
                ["Haste"],
                {
                    "activation.tap_untap_cost.haste",
                    "combat.attack.haste",
                },
            ),
            (
                "All creatures have haste.",
                "any",
                False,
                {"types_all": ["creature"]},
                ["Haste"],
                {
                    "activation.tap_untap_cost.haste",
                    "combat.attack.haste",
                },
            ),
            (
                "All Sliver creatures have flying.",
                "any",
                False,
                {
                    "types_all": ["creature"],
                    "subtypes_all": ["sliver"],
                },
                ["Flying"],
                {"combat.block.flying"},
            ),
            (
                "All Slivers have trample.",
                "any",
                False,
                {
                    "types_all": [],
                    "subtypes_all": ["sliver"],
                },
                ["Trample"],
                {"combat.damage.assignment.trample"},
            ),
            (
                "Creatures you control have double strike and flying.",
                "source_controller",
                False,
                {"types_all": ["creature"]},
                ["Double Strike", "Flying"],
                {
                    "combat.block.flying",
                    "combat.damage.participation.strike_steps",
                },
            ),
            (
                "Artifacts you control have hexproof.",
                "source_controller",
                False,
                {"types_all": ["artifact"]},
                ["Hexproof"],
                {"target.protection.hexproof_permanent"},
            ),
        )
        for index, (
            text,
            relation,
            exclude_source,
            expected_predicate,
            abilities,
            consumer_capabilities,
        ) in enumerate(cases):
            with self.subTest(text=text):
                program = self.compile(
                    _permanent(
                        text,
                        suffix=119_000_000 + index,
                        name=f"Keyword Grant Fixture {index}",
                    )
                )
                ability = self.keyword_ability(program)
                descriptor = next(
                    value
                    for value in ability.handlers
                    if value.get("handler_id") == HANDLER_ID
                )
                self.assertEqual((), program.residuals)
                self.assertEqual(TEMPLATE_ID, ability.provenance["template_id"])
                self.assertEqual("battlefield", ability.active_zone)
                self.assertEqual(1, ability.provenance["source_span"]["line"])
                self.assertEqual(
                    relation, descriptor["condition"]["target_controller"]
                )
                self.assertEqual(
                    exclude_source, descriptor["condition"]["exclude_source"]
                )
                for field, value in expected_predicate.items():
                    self.assertEqual(
                        value, descriptor["condition"]["predicate"][field]
                    )
                self.assertEqual(abilities, descriptor["modifier"]["add_abilities"])
                self.assertGreaterEqual(
                    set(ability.capability_dependencies),
                    {BASE_CAPABILITY, *consumer_capabilities},
                )

    def test_expanded_query_grammar_and_combined_characteristics_compile_exact(
        self,
    ):
        expanded = self.compile(
            _permanent(
                (
                    "Creatures you control have deathtouch, defender, "
                    "hexproof, indestructible, infect, lifelink, menace, "
                    "reach, shadow, shroud, and wither."
                ),
                suffix=119_000_900,
                name="Expanded Keyword Grant",
            )
        )
        ability = self.keyword_ability(expanded)
        self.assertEqual((), expanded.residuals)
        self.assertGreaterEqual(
            set(ability.capability_dependencies),
            {
                BASE_CAPABILITY,
                "combat.attack.defender",
                "combat.block.menace",
                "combat.block.reach",
                "combat.block.shadow",
                "combat.damage.assignment.deathtouch",
                "damage.result.deathtouch",
                "damage.result.infect",
                "damage.result.lifelink",
                "damage.result.wither",
                "permanent.indestructible.ordinary",
                "target.protection.hexproof_permanent",
                "target.protection.shroud_permanent",
            },
        )

        text = (
            "Other Goblin creatures you control get +1/+1 and have haste."
        )
        combined = self.compile(
            _permanent(
                text,
                suffix=119_000_901,
                name="Combined Characteristic Grant",
            )
        )
        combined_ability = next(
            value
            for value in combined.abilities
            if any(
                descriptor.get("handler_id") == CHARACTERISTIC_HANDLER_ID
                for descriptor in value.handlers
            )
        )
        descriptor = next(
            value
            for value in combined_ability.handlers
            if value.get("handler_id") == CHARACTERISTIC_HANDLER_ID
        )
        self.assertEqual((), combined.residuals)
        self.assertEqual(
            CHARACTERISTIC_TEMPLATE_ID,
            combined_ability.provenance["template_id"],
        )
        self.assertEqual(
            {"add_abilities": ["Haste"], "power": 1, "toughness": 1},
            descriptor["modifier"],
        )
        self.assertEqual(
            ["goblin"],
            descriptor["condition"]["predicate"]["subtypes_all"],
        )
        self.assertTrue(descriptor["condition"]["exclude_source"])
        self.assertGreaterEqual(
            set(combined_ability.capability_dependencies),
            {
                BASE_CAPABILITY,
                "continuous.power_toughness.fixed_anthem",
                "activation.tap_untap_cost.haste",
                "combat.attack.haste",
            },
        )
        registry = default_continuous_effect_component_registry()
        registry.validate(descriptor)
        self.assertIsNotNone(fixed_query_characteristic_grant_handler(text))

    def test_fixed_battlefield_query_extensions_share_one_canonical_condition(
        self,
    ):
        cases = (
            (
                "All Sliver creatures get +1/+1.",
                ANTHEM_HANDLER_ID,
                "any",
                False,
                {"subtypes_all": ["sliver"]},
                {"power": 1, "toughness": 1},
            ),
            (
                "Other Soldier creatures get +1/+1 and have first strike.",
                CHARACTERISTIC_HANDLER_ID,
                "any",
                True,
                {"subtypes_all": ["soldier"]},
                {
                    "add_abilities": ["First Strike"],
                    "power": 1,
                    "toughness": 1,
                },
            ),
            (
                "Creatures your opponents control get -1/-0.",
                ANTHEM_HANDLER_ID,
                "source_opponents",
                False,
                {},
                {"power": -1, "toughness": 0},
            ),
            (
                "Multicolored creatures you control have flying.",
                HANDLER_ID,
                "source_controller",
                False,
                {"minimum_color_count": 2},
                {"add_abilities": ["Flying"]},
            ),
            (
                "Zombie tokens you control have hexproof and menace.",
                HANDLER_ID,
                "source_controller",
                False,
                {"types_all": [], "subtypes_all": ["zombie"], "token": True},
                {"add_abilities": ["Hexproof", "Menace"]},
            ),
            (
                "Creatures you control have ward {2}.",
                HANDLER_ID,
                "source_controller",
                False,
                {},
                {
                    "add_abilities": ["Ward {2}"],
                    "add_ability_fragments": [
                        {
                            "kind": "ward",
                            "value": {
                                "schema_version": 1,
                                "generic_cost": 2,
                            },
                        }
                    ],
                },
            ),
            (
                "Creatures you control get +1/+1 and have ward {2}.",
                CHARACTERISTIC_HANDLER_ID,
                "source_controller",
                False,
                {},
                {
                    "add_abilities": ["Ward {2}"],
                    "add_ability_fragments": [
                        {
                            "kind": "ward",
                            "value": {
                                "schema_version": 1,
                                "generic_cost": 2,
                            },
                        }
                    ],
                    "power": 1,
                    "toughness": 1,
                },
            ),
            (
                (
                    "Each other creature you control with a +1/+1 counter "
                    "on it has haste."
                ),
                HANDLER_ID,
                "source_controller",
                True,
                {
                    "state_predicate": {
                        "entered_this_turn": False,
                        "tapped": None,
                        "counter_name": "+1/+1",
                        "minimum_counter_count": 1,
                    }
                },
                {"add_abilities": ["Haste"]},
            ),
        )
        registry = default_continuous_effect_component_registry()
        for index, (
            text,
            handler_id,
            relation,
            exclude_source,
            predicate_fields,
            modifier,
        ) in enumerate(cases):
            with self.subTest(text=text):
                program = self.compile(
                    _permanent(
                        text,
                        suffix=119_000_950 + index,
                        name=f"Fixed Battlefield Query {index}",
                    )
                )
                self.assertEqual((), program.residuals)
                descriptor = next(
                    value
                    for ability in program.abilities
                    for value in ability.handlers
                    if value.get("handler_id") == handler_id
                )
                registry.validate(descriptor)
                condition = descriptor["condition"]
                self.assertEqual(relation, condition["target_controller"])
                self.assertEqual(exclude_source, condition["exclude_source"])
                self.assertEqual(modifier, descriptor["modifier"])
                self.assertEqual(
                    predicate_fields.get("types_all", ["creature"]), condition["predicate"]["types_all"]
                )
                for field, value in predicate_fields.items():
                    self.assertEqual(value, condition["predicate"][field])

    def test_shared_public_set_query_fans_into_layers_and_resolution(self):
        cases = (
            (
                "Other Demons, Devils, Imps, and Tieflings you control",
                "source_controller",
                True,
                {
                    "types_all": [],
                    "subtypes_any": [
                        "demon",
                        "devil",
                        "imp",
                        "tiefling",
                    ]
                },
            ),
            (
                "Eldrazi Spawn creatures you control",
                "source_controller",
                False,
                {"subtypes_all": ["eldrazi", "spawn"]},
            ),
            (
                "Creature tokens",
                "any",
                False,
                {"token": True},
            ),
            (
                "Other nontoken creatures you control",
                "source_controller",
                True,
                {"token": False},
            ),
            (
                "Attacking non-Human creatures you control",
                "source_controller",
                False,
                {
                    "excluded_subtypes": ["human"],
                    "state_predicate": {
                        "entered_this_turn": False,
                        "tapped": None,
                        "counter_name": None,
                        "minimum_counter_count": None,
                        "attacking": True,
                        "blocking": None,
                        "enchanted": None,
                        "equipped": None,
                        "modified": None,
                        "monstrous": None,
                    },
                },
            ),
            (
                "Creatures with +1/+1 counters on them",
                "any",
                False,
                {
                    "state_predicate": {
                        "entered_this_turn": False,
                        "tapped": None,
                        "counter_name": "+1/+1",
                        "minimum_counter_count": 1,
                    },
                },
            ),
            (
                "Creatures you control that are enchanted",
                "source_controller",
                False,
                {
                    "state_predicate": {
                        "entered_this_turn": False,
                        "tapped": None,
                        "counter_name": None,
                        "minimum_counter_count": None,
                        "attacking": None,
                        "blocking": None,
                        "enchanted": True,
                        "equipped": None,
                        "modified": None,
                        "monstrous": None,
                    },
                },
            ),
            (
                "Legendary Humans you control",
                "source_controller",
                False,
                {
                    "types_all": [],
                    "subtypes_all": ["human"],
                    "supertypes_all": ["legendary"],
                },
            ),
            (
                "Outlaws you control",
                "source_controller",
                False,
                {
                    "subtypes_any": [
                        "assassin",
                        "mercenary",
                        "pirate",
                        "rogue",
                        "warlock",
                    ]
                },
            ),
        )
        for subject, relation, excluded, expected in cases:
            with self.subTest(subject=subject):
                parsed = fixed_characteristic_battlefield_query_subject(
                    subject
                )
                self.assertIsNotNone(parsed)
                assert parsed is not None
                actual_relation, predicate, exclude_source = parsed
                self.assertEqual(relation, actual_relation)
                self.assertEqual(excluded, exclude_source)
                self.assertEqual(tuple(expected.get("types_all", ["creature"])), predicate.types_all[-1:])
                serialized = predicate.to_dict()
                for field, value in expected.items():
                    self.assertEqual(value, serialized[field])

                static = fixed_power_toughness_anthem_handler(
                    f"{subject} get +1/+1."
                )
                self.assertIsNotNone(static)
                assert static is not None
                self.assertEqual(
                    serialized,
                    static[1]["condition"]["predicate"],
                )

                temporary = fixed_public_characteristic_set_effect_template(
                    f"{subject} get +1/+1 until end of turn."
                )
                self.assertIsNotNone(temporary)
                assert temporary is not None
                effect = temporary[1][0]
                for field, value in expected.items():
                    self.assertEqual(value, effect["predicate"][field])
                self.assertEqual(
                    "$source" if excluded else None,
                    effect["predicate"]["exclude_ref"],
                )

        ability_qualified = fixed_characteristic_battlefield_query_subject(
            "Other creatures you control with flying"
        )
        self.assertIsNotNone(ability_qualified)
        assert ability_qualified is not None
        self.assertEqual(
            ("flying",),
            ability_qualified[1].keywords_all,
        )
        self.assertIsNotNone(
            fixed_power_toughness_anthem_handler(
                "Other creatures you control with flying get +1/+1."
            )
        )
        self.assertIsNone(
            fixed_public_characteristic_set_effect_template(
                "Other creatures you control with flying get +1/+1 "
                "until end of turn."
            )
        )

        type_union = fixed_characteristic_battlefield_query_subject(
            "Artifacts and enchantments you control"
        )
        self.assertIsNotNone(type_union)
        assert type_union is not None
        self.assertEqual("source_controller", type_union[0])
        self.assertEqual(
            ("artifact", "enchantment"),
            type_union[1].types_any,
        )
        self.assertIsNotNone(
            fixed_query_keyword_grant_handler(
                "Artifacts and enchantments you control have shroud."
            )
        )
        self.assertIsNone(
            fixed_power_toughness_anthem_handler(
                "Artifacts and enchantments you control get +1/+1."
            )
        )
        modified_type_union = fixed_characteristic_battlefield_query_subject(
            "Modified artifacts and enchantments you control"
        )
        self.assertIsNotNone(modified_type_union)
        assert modified_type_union is not None
        self.assertEqual(
            ("artifact", "enchantment"),
            modified_type_union[1].types_any,
        )
        assert modified_type_union[1].state_predicate is not None
        self.assertTrue(modified_type_union[1].state_predicate.modified)

        commander = fixed_characteristic_battlefield_query_subject("Commander creatures you control")
        self.assertIsNotNone(commander)
        self.assertEqual("source_controller", commander[0])
        self.assertIs(True, commander[1].commander)
        self.assertEqual(("creature",), commander[1].types_all)

        for unsupported in (
            "Creatures without flying",
            "Creatures with no abilities",
            "Commander creatures you control that were cast from the command zone",
            "Creatures that share a color with equipped creature",
            "Artifacts and enchantments with flying",
            "Enchanted permanent",
            "Enchanted creature",
            "Enchanted artifact",
            "Enchanted land",
            "Equipped creature",
            "Fortified land",
        ):
            with self.subTest(unsupported=unsupported):
                self.assertIsNone(
                    fixed_characteristic_battlefield_query_subject(
                        unsupported
                    )
                )

    def test_multicolor_query_observes_the_cycle_safe_layer_five_boundary(self):
        compiled = fixed_query_keyword_grant_handler(
            "Multicolored creatures you control have flying."
        )
        self.assertIsNotNone(compiled)
        query_effects = default_continuous_effect_component_registry().lower(
            compiled[1],
            ContinuousEffectSourceContext(
                source_object_id="multicolor-source",
                source_ref="MULTICOLOR-SOURCE",
                source_controller="A",
                source_timestamp=2,
                component_id="multicolor:0",
            ),
        )
        add_red = ContinuousEffect(
            effect_id="add-red-before-query",
            source_id="color-source",
            layer=Layer.COLOR,
            sublayer="5",
            timestamp=1,
            operations=(ContinuousOperation("add_colors", ["R"]),),
        )
        evaluated = evaluate_continuous_effects(
            CharacteristicState(
                name="Layer Five Witness",
                controller="A",
                card_types={"Creature"},
                colors={"U"},
                power=2,
                toughness=2,
            ),
            (add_red, *query_effects),
            context={
                "object_id": "layer-five-witness",
                "logical_object_id": "layer-five-witness@0",
                "ref": "LAYER-FIVE-WITNESS",
                "zone": "battlefield",
                "owner": "A",
                "controller": "A",
            },
        )
        self.assertEqual(["R", "U"], evaluated.characteristics["colors"])
        self.assertIn("Flying", evaluated.characteristics["abilities"])

    def test_open_or_unsupported_queries_remain_material_residuals(self):
        for index, text in enumerate((
            "Creatures you control have protection from red.",
            "Creatures you control get +1/+1 and have protection from red.",
        )):
            program = self.compile(_permanent(
                text, suffix=119_002_000 + index,
                name=f"Typed Protection Grant {index}",
            ))
            self.assertEqual((), program.residuals)
            descriptor = next(
                descriptor for ability in program.abilities
                for descriptor in ability.handlers
                if descriptor["handler_id"].endswith("protection-grant.v2")
            )
            self.assertEqual("R", descriptor["modifier"]["add_ability_fragments"][0]["value"]["quality"])
        unsupported = (
            "Attacking tapped creatures you control have flying.",
            "Attacking creatures you control with a +1/+1 counter on them "
            "have trample.",
            "Creatures you control have protection from the chosen player.",
            "Other Rats you control have toxic 1.",
            "Artifact permanents you control have flying.",
            "Creatures you control get +1/+1 and have protection from the chosen player.",
            "Creatures you control have haste until end of turn.",
        )
        for index, text in enumerate(unsupported):
            with self.subTest(text=text):
                program = self.compile(
                    _permanent(
                        text,
                        suffix=119_001_000 + index,
                        name=f"Residual Keyword Grant {index}",
                    ),
                    trust_level="provisional",
                )
                self.assertTrue(program.residuals)
                self.assertFalse(
                    any(
                        descriptor.get("handler_id") == HANDLER_ID
                        for ability in program.abilities
                        for descriptor in ability.handlers
                    )
                )

    def test_shared_public_query_dependency_fails_closed_across_consumers(self):
        root = Path(__file__).resolve().parents[1]
        value = json.loads(
            (root / "quorune" / "rules" / "capability-registry.json")
            .read_text(encoding="utf-8")
        )
        query = next(
            row
            for row in value["capabilities"]
            if row["id"] == "state_query.permanent.public_state_predicate"
        )
        query["status"] = "blocked"
        query["blockers"] = ["focused shared-query dependency mutation"]
        blocked = CapabilityRegistry(value)
        cases = (
            (
                "Creatures with flying get +1/+1.",
                "Enchantment",
            ),
            (
                "Creatures with +1/+1 counters on them gain trample until "
                "end of turn.",
                "Instant",
            ),
            (
                "Islands don't untap during their controllers' untap steps.",
                "Enchantment",
            ),
        )
        for index, (text, type_line) in enumerate(cases):
            with self.subTest(text=text):
                record = _permanent(
                    text,
                    suffix=119_100_000 + index,
                    name=f"Blocked shared query {index}",
                    type_line=type_line,
                )
                program = compile_card_program(
                    _NoRulingsDatabase(),
                    record,
                    capability_registry=blocked,
                    capability_profile="commander_review",
                    trust_level="provisional",
                )
                self.assertTrue(program.residuals)

    def test_level_gated_class_keyword_grant_remains_residual(self):
        program = self.compile(
            _permanent(
                "Creatures you control have haste.",
                suffix=119_001_100,
                name="Level-Gated Keyword Grant",
                type_line="Enchantment — Class",
            ),
            trust_level="provisional",
        )
        self.assertTrue(program.residuals)
        self.assertFalse(
            any(
                descriptor.get("handler_id") == HANDLER_ID
                for ability in program.abilities
                for descriptor in ability.handlers
            )
        )

    def test_descriptors_fail_closed_and_rejection_has_no_state_effect(self):
        global_haste = fixed_query_keyword_grant_handler(
            "All creatures have haste."
        )[1]
        artifact_hexproof = fixed_query_keyword_grant_handler(
            "Artifacts you control have hexproof."
        )[1]
        registry = default_continuous_effect_component_registry()
        registry.validate(global_haste)
        registry.validate(artifact_hexproof)

        malformed = []
        for path, value in (
            (("unknown",), True),
            (("schema_version",), True),
            (("condition", "target_controller"), "all_opponents"),
            (("condition", "exclude_source"), 1),
            (("condition", "predicate", "controller"), "A"),
            (("modifier", "add_abilities"), []),
            (("modifier", "add_abilities"), ["Haste", "Haste"]),
            (("modifier", "add_abilities"), ["Ward {2}"]),
        ):
            candidate = copy.deepcopy(global_haste)
            target = candidate
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
            malformed.append(candidate)

        session = make_session(*load_assets(), players=2, seed=119_002_001)
        try:
            keep_all(session)
            before = session.state.to_dict()
            for descriptor in malformed:
                with self.subTest(descriptor=descriptor):
                    with self.assertRaises(SemanticNodeError):
                        registry.validate(descriptor)
                    self.assertEqual(before, session.state.to_dict())
        finally:
            session.card_db.close()

    def test_descriptor_semantics_change_card_program_fingerprint(self):
        record = _permanent(
            "All creatures have haste.",
            suffix=119_003_001,
            name="Fingerprint Keyword Grant",
        )
        expected = self.compile(record)
        original = fixed_query_keyword_grant_handler

        def scoped_mutant(text: str, **options):
            compiled = original(text, **options)
            if compiled is None:
                return None
            template_id, descriptor, capabilities = compiled
            changed = copy.deepcopy(descriptor)
            changed["condition"]["target_controller"] = "source_controller"
            return template_id, changed, capabilities

        with mock.patch(
            "quorune.compiler.runtime_templates.fixed_query_keyword_grant_handler",
            side_effect=scoped_mutant,
        ):
            mutated = self.compile(record)
        self.assertNotEqual(expected.fingerprint, mutated.fingerprint)


class FixedQueryKeywordGrantRuntimeTests(unittest.TestCase):
    def test_original_cactusfolk_numeric_group_locks_current_power_and_replays(self):
        from quorune.engine import TURN_STEPS
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as actions
        session = self.session(357002)
        engine = session.engine
        registry = load_default_capability_registry()
        records = tuple(self.db.lookup(name) for name in ('Cactusfolk Sureshot', 'Hill Giant', 'Craw Wurm'))
        for record in records:
            program = compile_best_available_card_program(self.db, record, semantic_registry=engine.semantics,
                capability_registry=registry, capability_profile='commander_review')
            self.assertTrue(bind_card_program_runtime(program, capability_registry=registry,
                profile='commander_review')['strict_capability_ready'], record.name)
        register_generated_programs(self.db, engine.semantics, records, trust_level='provisional',
            capability_registry=registry, capability_profile='commander_review',
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True)
        source = actions.add(self, engine, 'Cactusfolk Sureshot', ref='numeric-source')
        below = actions.add(self, engine, 'Hill Giant', ref='numeric-below')
        selected = actions.add(self, engine, 'Hill Giant', ref='numeric-selected')
        foreign = actions.add(self, engine, 'Craw Wurm', seat='B', ref='numeric-foreign')
        selected.counters['+1/+1'] = 1
        engine.permissions.invalidate_current(); engine.state.pending_decision = None
        engine.state.active_player = 'A'; engine.state.started = True
        engine.state.phase_index = TURN_STEPS.index(('precombat_main', 'main'))
        engine.state.phase = 'precombat_main'; engine.state.step = 'main'; engine.state.priority_passes = []
        engine._grant_priority('A'); engine.pump(); actions.checkpoint(self, session)
        for _ in range(12):
            if engine.state.stack:
                break
            accepted = session.act(session.pending_principals()[0], {'action_id': 'pass'})
            self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual('beginning_combat', engine.state.step)
        self.assertTrue(engine.state.stack)
        actions.resolve(self, session)
        self.assertGreaterEqual(engine._combat_keywords(selected), {'trample', 'haste'})
        self.assertNotIn('haste', engine._combat_keywords(below))
        self.assertNotIn('haste', engine._combat_keywords(foreign))
        self.assertNotIn('haste', engine._combat_keywords(source))
        actions.replay(self, session, load=True)
        selected.counters.clear()
        below.counters['+1/+1'] = 1
        self.assertIn('haste', engine._combat_keywords(selected))
        self.assertNotIn('haste', engine._combat_keywords(below))
        self.assertGreater(expire_end_of_turn_continuous_effects(engine.state), 0)
        self.assertNotIn('haste', engine._combat_keywords(selected))

    def test_original_lord_resolution_grants_kindred_locks_incarnations_and_expires(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as actions

        session = self.session(357001)
        engine = session.engine
        registry = load_default_capability_registry()
        records = tuple(self.db.lookup(name) for name in (
            'Lord of the Accursed', 'Generic Resolution Kindred Zombie', 'Unsummon'))
        for record in records:
            program = compile_best_available_card_program(self.db, record, semantic_registry=engine.semantics,
                capability_registry=registry, capability_profile='commander_review')
            self.assertTrue(bind_card_program_runtime(program, capability_registry=registry,
                profile='commander_review')['strict_capability_ready'], record.name)
        register_generated_programs(self.db, engine.semantics, records, trust_level='provisional',
            capability_registry=registry, capability_profile='commander_review',
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True)
        source = actions.add(self, engine, 'Lord of the Accursed', ref='resolution-lord')
        own = actions.add(self, engine, 'Generic Resolution Kindred Zombie', ref='resolution-kindred-own')
        foreign = actions.add(self, engine, 'Generic Resolution Kindred Zombie', seat='B', ref='resolution-kindred-foreign')
        bounce = actions.add(self, engine, 'Unsummon', zone='hand', ref='resolution-source-bounce')
        offered = actions.ready(self, session, source, {'B': 1, 'C': 1, 'U': 2})
        actions.checkpoint(self, session)
        before = session.state.to_dict()
        denied = session.act('pilot:B', {'action_id': offered['id'], 'pay': 'auto'})
        self.assertFalse(denied.ok)
        self.assertEqual(before, session.state.to_dict())
        accepted = session.act('pilot:A', {'action_id': offered['id'], 'pay': 'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        actions.resolve(self, session)
        self.assertIn('menace', engine._combat_keywords(own))
        self.assertIn('menace', engine._combat_keywords(foreign))
        self.assertIsNone(engine._effective_card_data(own).get('power'))
        for _ in range(8):
            if session.state.priority_player == 'A':
                break
            passed = session.act(session.pending_principals()[0], {'action_id': 'pass'})
            self.assertTrue(passed.ok, passed.summary)
        cast = next(row for row in session.packet('pilot:A', full=True)['decision']['legal_actions']
                    if row['id'] == 'cast:' + bounce.ref)
        accepted = session.act('pilot:A', {'action_id': cast['id'], 'targets': [source.ref], 'pay': 'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        actions.resolve(self, session)
        self.assertEqual('hand', engine.state.cards[source.object_id].zone)
        self.assertIn('menace', engine._combat_keywords(engine.state.cards[own.object_id]))
        actions.replay(self, session, load=True)
        later = actions.add(self, engine, 'Generic Resolution Kindred Zombie', seat='C', ref='resolution-kindred-later')
        self.assertNotIn('menace', engine._combat_keywords(later))
        old_identity = engine.state.cards[foreign.object_id].logical_object_id
        engine.move_card(foreign.object_id, 'hand', reason='resolution-set incarnation control')
        engine.move_card(foreign.object_id, 'battlefield', controller='B', reason='resolution-set incarnation control')
        returned = engine.state.cards[foreign.object_id]
        self.assertNotEqual(old_identity, returned.logical_object_id)
        self.assertNotIn('menace', engine._combat_keywords(returned))
        projected = session.projector._snapshot('pilot:D')
        rendered = json.dumps(projected, sort_keys=True)
        self.assertNotIn('continuous_effects', rendered)
        self.assertNotIn(own.object_id, rendered)
        self.assertGreater(expire_end_of_turn_continuous_effects(engine.state), 0)
        self.assertNotIn('menace', engine._combat_keywords(engine.state.cards[own.object_id]))

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def session(self, seed: int):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=4,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        session.engine.permissions.invalidate_current()
        return session

    def test_original_scion_shroud_rejects_kindred_target_and_accepts_foreign_control(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as actions

        session = self.session(355001)
        engine = session.engine
        registry = load_default_capability_registry()
        records = tuple(self.db.lookup(name) for name in (
            "Scion of Oona", "Bitterblossom", "Willow Faerie", "Naturalize"))
        for record in records:
            program = compile_best_available_card_program(self.db, record,
                semantic_registry=engine.semantics, capability_registry=registry,
                capability_profile="commander_review")
            self.assertTrue(bind_card_program_runtime(program, capability_registry=registry,
                profile="commander_review")["strict_capability_ready"], record.name)
        register_generated_programs(self.db, engine.semantics, records, trust_level="provisional",
            capability_registry=registry, capability_profile="commander_review",
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True)
        actions.add(self, engine, "Scion of Oona", ref="bare-subtype-source")
        creature = actions.add(self, engine, "Willow Faerie", ref="bare-subtype-creature-control")
        own = actions.add(self, engine, "Bitterblossom", ref="bare-subtype-own")
        foreign = actions.add(self, engine, "Bitterblossom", seat="B", ref="bare-subtype-foreign")
        spell = actions.add(self, engine, "Naturalize", zone="hand", ref="bare-subtype-removal")
        offered = actions.ready(self, session, spell, {"G": 1, "C": 1})
        self.assertIn("shroud", engine._combat_keywords(creature), "Scion's admitted grant must be active")
        self.assertNotIn(own.ref, offered["target_schema"]["legal_refs"])
        self.assertIn(foreign.ref, offered["target_schema"]["legal_refs"])
        actions.checkpoint(self, session)
        before = session.state.to_dict()
        rejected = session.act("pilot:A", {"action_id": offered["id"], "targets": [own.ref], "pay": "auto"})
        self.assertFalse(rejected.ok, "Scion's shroud must protect a noncreature Kindred Faerie")
        self.assertEqual(before, session.state.to_dict())
        accepted = session.act("pilot:A", {"action_id": offered["id"], "targets": [foreign.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        actions.resolve(self, session)
        self.assertEqual("battlefield", engine.state.cards[own.object_id].zone)
        self.assertEqual("graveyard", engine.state.cards[foreign.object_id].zone)
        actions.replay(self, session, load=True)

    def test_original_scion_kindred_scope_tracks_control_phasing_departure_and_reentry(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as actions

        session = self.session(355002)
        engine = session.engine
        registry = load_default_capability_registry()
        records = tuple(self.db.lookup(name) for name in (
            "Scion of Oona", "Bitterblossom", "Control Magic", "Unsummon"))
        for record in records:
            program = compile_best_available_card_program(self.db, record, semantic_registry=engine.semantics,
                capability_registry=registry, capability_profile="commander_review")
            self.assertTrue(bind_card_program_runtime(program, capability_registry=registry,
                profile="commander_review")["strict_capability_ready"], record.name)
        register_generated_programs(self.db, engine.semantics, records, trust_level="provisional",
            capability_registry=registry, capability_profile="commander_review",
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True)
        source = actions.add(self, engine, "Scion of Oona", ref="kindred-lifecycle-source")
        own = actions.add(self, engine, "Bitterblossom", ref="kindred-lifecycle-own")
        foreign = actions.add(self, engine, "Bitterblossom", seat="B", ref="kindred-lifecycle-foreign")
        aura = actions.add(self, engine, "Control Magic", seat="B", zone="hand", ref="kindred-lifecycle-control")
        bounce = actions.add(self, engine, "Unsummon", zone="hand", ref="kindred-lifecycle-bounce")
        actions.ready(self, session, bounce, {"U": 3, "C": 2})
        engine.state.players["B"].mana_pool.update(U=2, C=2)
        self.assertIn("shroud", engine._combat_keywords(own))
        self.assertNotIn("shroud", engine._combat_keywords(source))
        source.phased_out = True
        self.assertNotIn("shroud", engine._combat_keywords(own))
        source.phased_out = False
        self.assertIn("shroud", engine._combat_keywords(own))
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.active_player = "B"
        engine.state.priority_passes = []
        engine._grant_priority("B")
        engine.pump()
        actions.checkpoint(self, session)

        def cast(card, seat, targets=()):
            for _ in range(8):
                if session.state.priority_player == seat:
                    break
                passed = session.act(session.pending_principals()[0], {"action_id": "pass"})
                self.assertTrue(passed.ok, passed.summary)
            offered = session.packet("pilot:" + seat, full=True)["decision"]["legal_actions"]
            self.assertTrue(any(row["id"] == "cast:" + card.ref for row in offered))
            accepted = session.act("pilot:" + seat, {"action_id": "cast:" + card.ref,
                "targets": list(targets), "pay": "auto"})
            self.assertTrue(accepted.ok, accepted.summary)
            actions.resolve(self, session)

        cast(aura, "B", (source.ref,))
        self.assertEqual("B", engine.state.cards[source.object_id].controller)
        self.assertNotIn("shroud", engine._combat_keywords(engine.state.cards[own.object_id]))
        self.assertIn("shroud", engine._combat_keywords(engine.state.cards[foreign.object_id]))
        old_identity = engine.state.cards[source.object_id].logical_object_id
        cast(bounce, "A", (source.ref,))
        self.assertEqual("hand", engine.state.cards[source.object_id].zone)
        self.assertNotIn("shroud", engine._combat_keywords(engine.state.cards[foreign.object_id]))
        cast(engine.state.cards[source.object_id], "A")
        returned = engine.state.cards[source.object_id]
        self.assertNotEqual(old_identity, returned.logical_object_id)
        self.assertIn("shroud", engine._combat_keywords(engine.state.cards[own.object_id]))
        self.assertNotIn("shroud", engine._combat_keywords(engine.state.cards[foreign.object_id]))
        actions.replay(self, session, load=True)

    def add_sources(self, engine) -> dict[str, CardInstance]:
        records = tuple(self.db.lookup(name) for name in SOURCE_NAMES)
        self.assertTrue(all(record is not None for record in records))
        for record in records:
            program = compile_card_program(
                self.db,
                record,
                capability_registry=load_default_capability_registry(),
                capability_profile="commander_review",
                trust_level="provisional",
            )
            self.assertEqual((), program.residuals, record.name)
        registration = register_generated_programs(
            self.db,
            engine.semantics,
            records,
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
        )
        self.assertEqual(len(records), registration["runtime_handlers_promoted"])

        sources: dict[str, CardInstance] = {}
        for index, record in enumerate(records):
            ref = f"KEYWORD-SOURCE-{index + 1}"
            card = CardInstance(
                object_id=f"fixed-query-keyword-grant:{index + 1}",
                ref=ref,
                oracle_id=record.oracle_id,
                printed_name=record.name,
                owner="A",
                controller="A",
                zone="battlefield",
                zone_timestamp=engine._next_zone_timestamp(),
                known_to=list(engine.seats),
                revealed_to=list(engine.seats),
            )
            engine.state.cards[card.object_id] = card
            engine.state.players["A"].zones["battlefield"].append(card.object_id)
            sources[record.name] = card
        return sources

    def add_registered_card(
        self,
        engine,
        *,
        name: str,
        ref: str,
        seat: str = "A",
    ) -> tuple[CardInstance, object, dict[str, object]]:
        record = self.db.lookup(name)
        self.assertIsNotNone(record, name)
        program = compile_card_program(
            self.db,
            record,
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
            trust_level="provisional",
        )
        registration = register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
        )
        card = CardInstance(
            object_id=f"fixed-query-keyword-grant:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone="battlefield",
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones["battlefield"].append(card.object_id)
        return card, program, registration

    @staticmethod
    def creature(
        engine,
        controller: str,
        name: str,
        *,
        subtype: str = "Test",
        power: str = "5",
        toughness: str = "5",
        colors: tuple[str, ...] = (),
    ) -> CardInstance:
        ref = engine.create_token(
            controller,
            name=name,
            characteristics={
                "type_line": f"Token Creature — {subtype}",
                "power": power,
                "toughness": toughness,
                "keywords": [],
                "colors": list(colors),
            },
            reason="fixed-query keyword-grant assurance",
        )[0]
        card = engine._resolve_object(controller, ref, zones={"battlefield"})
        card.acquired_control_turn_count = engine.state.players[
            controller
        ].turns_begun
        return card

    def test_subtype_union_recomputes_after_layer_four_and_excludes_source(self):
        compiled = fixed_query_characteristic_grant_handler(
            "Other Robot and Construct creatures you control get +2/+2 and "
            "have menace."
        )
        self.assertIsNotNone(compiled)
        assert compiled is not None
        query_effects = default_continuous_effect_component_registry().lower(
            compiled[1],
            ContinuousEffectSourceContext(
                source_object_id="shared-query-source",
                source_ref="SHARED-QUERY-SOURCE",
                source_controller="A",
                source_timestamp=2,
                component_id="shared-query:0",
            ),
        )
        add_construct = ContinuousEffect(
            effect_id="shared-query-add-construct",
            source_id="type-source",
            layer=Layer.TYPE,
            sublayer="4",
            timestamp=1,
            operations=(
                ContinuousOperation(
                    "add_types",
                    ["Construct"],
                    field="subtypes",
                ),
            ),
        )
        base = CharacteristicState(
            name="Shared Query Recipient",
            controller="A",
            card_types={"Creature"},
            subtypes={"Human"},
            power=1,
            toughness=1,
        )
        context = {
            "object_id": "shared-query-recipient",
            "logical_object_id": "shared-query-recipient@0",
            "ref": "SHARED-QUERY-RECIPIENT",
            "zone": "battlefield",
            "owner": "A",
            "controller": "A",
        }
        before = evaluate_continuous_effects(base, query_effects, context=context)
        self.assertEqual(1, before.characteristics["power"])
        after = evaluate_continuous_effects(
            base,
            (add_construct, *query_effects),
            context=context,
        )
        self.assertEqual(3, after.characteristics["power"])
        self.assertEqual(3, after.characteristics["toughness"])
        self.assertIn("Menace", after.characteristics["abilities"])
        source = evaluate_continuous_effects(
            CharacteristicState(
                name="Shared Query Source",
                controller="A",
                card_types={"Creature"},
                subtypes={"Robot"},
                power=2,
                toughness=2,
            ),
            query_effects,
            context={
                **context,
                "object_id": "shared-query-source",
                "ref": "SHARED-QUERY-SOURCE",
            },
        )
        self.assertEqual(2, source.characteristics["power"])
        self.assertNotIn("Menace", source.characteristics["abilities"])

    def test_ability_presence_query_uses_shared_layer_six_dependency_order(self):
        compiled = fixed_query_keyword_grant_handler(
            "Creatures with flying have menace."
        )
        self.assertIsNotNone(compiled)
        assert compiled is not None
        conditional = default_continuous_effect_component_registry().lower(
            compiled[1],
            ContinuousEffectSourceContext(
                source_object_id="conditional-source",
                source_ref="CONDITIONAL-SOURCE",
                source_controller="A",
                source_timestamp=1,
                component_id="conditional-source:0",
            ),
        )[0]
        creature_query = ObjectQuerySpec(
            zones=("battlefield",),
            types_all=("creature",),
        )
        flying_grant = ContinuousEffect(
            effect_id="later-flying-grant",
            source_id="flying-source",
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=2,
            applies=creature_query,
            operations=(ContinuousOperation("add_ability", "Flying"),),
        )
        context = {
            "object_id": "ability-query-recipient",
            "logical_object_id": "ability-query-recipient@0",
            "ref": "ABILITY-QUERY-RECIPIENT",
            "zone": "battlefield",
            "owner": "A",
            "controller": "A",
        }
        base = CharacteristicState(
            name="Ability Query Recipient",
            controller="A",
            card_types={"Creature"},
            power=2,
            toughness=2,
        )
        granted = evaluate_continuous_effects(
            base,
            (conditional, flying_grant),
            context=context,
        )
        self.assertGreaterEqual(
            set(granted.characteristics["abilities"]),
            {"Flying", "Menace"},
        )

        flying_removal = ContinuousEffect(
            effect_id="later-flying-removal",
            source_id="removal-source",
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=2,
            applies=creature_query,
            operations=(ContinuousOperation("remove_ability", "Flying"),),
        )
        removed = evaluate_continuous_effects(
            CharacteristicState(
                name="Ability Query Recipient",
                controller="A",
                card_types={"Creature"},
                abilities=["Flying"],
                power=2,
                toughness=2,
            ),
            (conditional, flying_removal),
            context=context,
        )
        self.assertNotIn("Flying", removed.characteristics["abilities"])
        self.assertNotIn("Menace", removed.characteristics["abilities"])

        unrelated_grant = ContinuousEffect(
            effect_id="later-unrelated-grant",
            source_id="unrelated-source",
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=2,
            applies=creature_query,
            operations=(ContinuousOperation("add_ability", "Trample"),),
        )
        ordered, unrelated_cycles = order_continuous_effects(
            (conditional, unrelated_grant)
        )
        self.assertEqual(
            [
                "conditional-source:conditional-source:0",
                "later-unrelated-grant",
            ],
            [effect.effect_id for effect in ordered],
        )
        self.assertFalse(unrelated_cycles)

        menace_condition = ContinuousEffect(
            effect_id="menace-condition",
            source_id="cycle-source-a",
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=1,
            applies=ObjectQuerySpec(
                zones=("battlefield",),
                types_all=("creature",),
                keywords_all=("menace",),
            ),
            operations=(ContinuousOperation("add_ability", "Flying"),),
        )
        flying_condition = ContinuousEffect(
            effect_id="flying-condition",
            source_id="cycle-source-b",
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=2,
            applies=ObjectQuerySpec(
                zones=("battlefield",),
                types_all=("creature",),
                keywords_all=("flying",),
            ),
            operations=(ContinuousOperation("add_ability", "Menace"),),
        )
        cycle = evaluate_continuous_effects(
            CharacteristicState(
                name="Ability Query Cycle Recipient",
                controller="A",
                card_types={"Creature"},
                power=2,
                toughness=2,
            ),
            (menace_condition, flying_condition),
            context=context,
        )
        self.assertEqual(
            (("menace-condition", "flying-condition"),),
            cycle.dependency_cycles,
        )
        self.assertFalse(cycle.characteristics["abilities"])

    def test_measured_50_card_lower_bound_is_capability_closed(self):
        self.assertEqual(50, len(COMPLETE_CARD_LOWER_BOUND))
        expected_handlers = {
            ANTHEM_HANDLER_ID,
            CHARACTERISTIC_HANDLER_ID,
            HANDLER_ID,
        }
        capabilities = load_default_capability_registry()
        for name in COMPLETE_CARD_LOWER_BOUND:
            with self.subTest(name=name):
                record = self.db.lookup(name, fuzzy=False)
                program = compile_card_program(
                    self.db,
                    record,
                    capability_registry=capabilities,
                    capability_profile="commander_review",
                    trust_level="provisional",
                )
                self.assertEqual((), program.residuals)
                self.assertTrue(
                    any(
                        descriptor.get("handler_id") in expected_handlers
                        for ability in program.abilities
                        for descriptor in ability.handlers
                    )
                )

    def test_live_fixed_queries_track_relations_source_identity_and_phasing(self):
        session = self.session(119_100_006)
        engine = session.engine
        source, program, registration = self.add_registered_card(
            engine,
            name="Elesh Norn, Grand Cenobite",
            ref="ELESH-NORN",
        )
        self.assertEqual((), program.residuals)
        self.assertEqual(2, registration["runtime_handlers_promoted"])
        own = self.creature(engine, "A", "Own Anthem Witness")
        opponent_b = self.creature(engine, "B", "Opponent B Witness")
        opponent_c = self.creature(engine, "C", "Opponent C Witness")

        def power(card: CardInstance) -> int:
            return int(engine._effective_card_data(card)["power"])

        self.assertEqual(7, power(own))
        self.assertEqual(3, power(opponent_b))
        self.assertEqual(3, power(opponent_c))
        self.assertEqual(4, power(source))

        source.phased_out = True
        self.assertEqual(5, power(own))
        self.assertEqual(5, power(opponent_b))
        self.assertEqual(5, power(opponent_c))
        source.phased_out = False

        engine.move_card(
            source.object_id,
            "graveyard",
            reason="fixed battlefield-query source-presence assurance",
        )
        self.assertEqual(5, power(own))
        self.assertEqual(5, power(opponent_b))
        self.assertEqual(5, power(opponent_c))

    def test_counter_multicolor_and_token_queries_use_live_public_state_and_replay(
        self,
    ):
        session = self.session(119_100_007)
        engine = session.engine
        sapphire, sapphire_program, _ = self.add_registered_card(
            engine,
            name="Sapphire Drake",
            ref="SAPPHIRE-DRAKE",
        )
        glider, glider_program, _ = self.add_registered_card(
            engine,
            name="Maze Glider",
            ref="MAZE-GLIDER",
        )
        overseer, overseer_program, _ = self.add_registered_card(
            engine,
            name="Gleaming Overseer",
            ref="GLEAMING-OVERSEER",
        )
        twins, twins_program, _ = self.add_registered_card(
            engine,
            name="Dreadhorde Twins",
            ref="DREADHORDE-TWINS",
        )
        for program in (
            sapphire_program,
            glider_program,
            overseer_program,
            twins_program,
        ):
            self.assertEqual((), program.residuals)

        counter_witness = self.creature(engine, "A", "Counter Witness")
        opposing_counter_witness = self.creature(
            engine, "B", "Opposing Counter Witness"
        )
        multicolor_witness = self.creature(
            engine,
            "A",
            "Multicolor Witness",
            colors=("R", "U"),
        )
        zombie_token = self.creature(
            engine,
            "A",
            "Zombie Token Witness",
            subtype="Zombie",
        )

        self.assertNotIn("flying", engine._combat_keywords(counter_witness))
        place_counters(
            engine,
            (
                CounterPlacementRequest(
                    subject_kind="permanent",
                    subject_id=counter_witness.object_id,
                    counter_name="+1/+1",
                    amount=1,
                    placing_player="A",
                    source_ref=sapphire.ref,
                ),
                CounterPlacementRequest(
                    subject_kind="permanent",
                    subject_id=opposing_counter_witness.object_id,
                    counter_name="+1/+1",
                    amount=1,
                    placing_player="B",
                    source_ref=sapphire.ref,
                ),
            ),
            reason="fixed battlefield-query counter assurance",
        )
        self.assertIn("flying", engine._combat_keywords(counter_witness))
        self.assertNotIn(
            "flying", engine._combat_keywords(opposing_counter_witness)
        )
        change_permanent_counter(engine, counter_witness, "+1/+1", -1)
        self.assertNotIn("flying", engine._combat_keywords(counter_witness))

        self.assertIn("flying", engine._combat_keywords(multicolor_witness))

        self.assertGreaterEqual(
            engine._combat_keywords(zombie_token),
            {"hexproof", "menace", "trample"},
        )
        self.assertNotIn("trample", engine._combat_keywords(twins))

        glider.phased_out = True
        self.assertNotIn("flying", engine._combat_keywords(multicolor_witness))
        glider.phased_out = False

        place_counters(
            engine,
            (
                CounterPlacementRequest(
                    subject_kind="permanent",
                    subject_id=counter_witness.object_id,
                    counter_name="+1/+1",
                    amount=1,
                    placing_player="A",
                    source_ref=sapphire.ref,
                ),
            ),
            reason="fixed battlefield-query replay assurance",
        )
        self.assertIn("flying", engine._combat_keywords(counter_witness))
        self.assertIn("flying", engine._combat_keywords(multicolor_witness))
        self.assertNotIn("hexproof", engine._combat_keywords(overseer))

        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.started = True
        engine._grant_priority("D")
        engine.pump()
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        result = session.act(
            "pilot:D",
            {
                "action_id": "concede",
                "choices": {"confirm_concede": True},
                "plan": "REPLAY_FIXED_BATTLEFIELD_QUERY_CHARACTERISTICS",
                "reason": "Verify live typed battlefield queries from checkpoint.",
            },
        )
        self.assertTrue(result.ok, result.summary)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "fixed-battlefield-query"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)

    def test_compiled_grants_feed_haste_vigilance_flying_strike_and_trample_owners(
        self,
    ):
        session = self.session(119_100_001)
        engine = session.engine
        self.add_sources(engine)
        attacker = self.creature(engine, "A", "Keyword Attacker")
        blocker = self.creature(
            engine,
            "B",
            "Keyword Blocker",
            power="2",
            toughness="3",
        )

        attacker_keywords = engine._combat_keywords(attacker)
        blocker_keywords = engine._combat_keywords(blocker)
        self.assertGreaterEqual(
            attacker_keywords,
            {
                "double strike",
                "first strike",
                "flying",
                "haste",
                "trample",
                "vigilance",
            },
        )
        self.assertEqual({"haste"}, blocker_keywords)

        self.assertTrue(is_summoning_sick(engine, attacker))
        self.assertFalse(summoning_sickness_prohibits_attack(engine, attacker))
        self.assertFalse(
            summoning_sickness_prohibits_tap_or_untap_cost(engine, attacker)
        )
        self.assertEqual([], tap_declared_attackers(engine, (attacker,)))
        self.assertFalse(attacker.tapped)
        self.assertFalse(
            aerial_block_verdict(attacker_keywords, blocker_keywords).allowed
        )

        combatants = {
            attacker.object_id: attacker_keywords,
            blocker.object_id: blocker_keywords,
        }
        self.assertTrue(first_strike_step_required(combatants))
        ordinary = ordinary_second_step_combatants(combatants)
        self.assertNotIn(attacker.object_id, ordinary)
        for step_index in (0, 1):
            self.assertTrue(
                assigns_in_damage_step(
                    object_id=attacker.object_id,
                    current_keywords=attacker_keywords,
                    step_index=step_index,
                    first_strike_step=True,
                    ordinary_second_step=ordinary,
                )
            )

        proposal = build_combat_damage_assignment_proposal(
            seat="A",
            snapshot=CombatDamageSnapshot(
                damage_step_id="fixed-query-keyword-grant:damage:1",
                damage_step_index=0,
                first_strike_step=True,
                active_player="A",
                participants=(
                    CombatDamageParticipant(
                        object_id=attacker.object_id,
                        reference=attacker.ref,
                        controller="A",
                        power=5,
                        toughness=5,
                        marked_damage=0,
                        keywords=attacker_keywords,
                        assigns_damage=True,
                        logical_object_id=attacker.logical_object_id,
                    ),
                    CombatDamageParticipant(
                        object_id=blocker.object_id,
                        reference=blocker.ref,
                        controller="B",
                        power=2,
                        toughness=3,
                        marked_damage=0,
                        keywords=blocker_keywords,
                        assigns_damage=True,
                        logical_object_id=blocker.logical_object_id,
                    ),
                ),
                attacks=(
                    CombatAttackRelationship(
                        attacker.object_id,
                        CombatDamageRecipient(
                            reference="B",
                            logical_object_id="player:B",
                            controller="B",
                            kind="player",
                            legal=True,
                        ),
                    ),
                ),
                blocks=(
                    CombatBlockRelationship(
                        attacker.object_id,
                        blocker.object_id,
                    ),
                ),
                was_blocked=frozenset({attacker.object_id}),
            ),
        )
        self.assertEqual(1, len(proposal.trample_sources))
        self.assertEqual(
            ((blocker.ref, 3), ("B", 2)),
            tuple(
                (assignment.target, assignment.amount)
                for assignment in proposal.validate(
                    (
                        {
                            "source": attacker.ref,
                            "target": blocker.ref,
                            "amount": 3,
                        },
                        {
                            "source": attacker.ref,
                            "target": "B",
                            "amount": 2,
                        },
                    )
                )
            ),
        )

    def test_expanded_query_grants_feed_current_keyword_consumers(self):
        registry = default_continuous_effect_component_registry()
        expanded = fixed_query_keyword_grant_handler(
            (
                "Creatures you control have deathtouch, defender, hexproof, "
                "indestructible, infect, lifelink, menace, reach, shadow, "
                "shroud, and wither."
            )
        )
        combined = fixed_query_characteristic_grant_handler(
            (
                "Other Goblin creatures you control get +1/+1 and have "
                "haste."
            )
        )
        self.assertIsNotNone(expanded)
        self.assertIsNotNone(combined)
        effects = (
            *registry.lower(
                expanded[1],
                ContinuousEffectSourceContext(
                    source_object_id="expanded-source",
                    source_ref="EXPANDED-SOURCE",
                    source_controller="A",
                    source_timestamp=1,
                    component_id="expanded:0",
                ),
            ),
            *registry.lower(
                combined[1],
                ContinuousEffectSourceContext(
                    source_object_id="combined-source",
                    source_ref="COMBINED-SOURCE",
                    source_controller="A",
                    source_timestamp=2,
                    component_id="combined:0",
                ),
            ),
        )
        evaluated = evaluate_continuous_effects(
            CharacteristicState(
                name="Expanded Keyword Creature",
                controller="A",
                card_types={"Creature"},
                subtypes={"Goblin"},
                power=5,
                toughness=5,
            ),
            effects,
            context={
                "object_id": "target",
                "logical_object_id": "target@0",
                "ref": "TARGET",
                "zone": "battlefield",
                "owner": "A",
                "controller": "A",
            },
        )
        effective = {
            "type_line": "Creature — Goblin",
            "keywords": evaluated.characteristics["abilities"],
        }
        self.assertEqual(6, evaluated.characteristics["power"])
        self.assertEqual(6, evaluated.characteristics["toughness"])
        self.assertGreaterEqual(
            {value.casefold() for value in effective["keywords"]},
            {
                "deathtouch",
                "defender",
                "haste",
                "hexproof",
                "indestructible",
                "infect",
                "lifelink",
                "menace",
                "reach",
                "shadow",
                "shroud",
                "wither",
            },
        )
        self.assertTrue(defender_prohibits_attack(effective))
        menace = current_menace_restriction(
            effective,
            "TARGET",
            is_attacking=True,
        )
        self.assertIsNotNone(menace)
        self.assertEqual(2, menace.minimum_blockers)

    def test_live_queries_track_global_control_subtype_phase_and_zone_changes(self):
        session = self.session(119_100_002)
        engine = session.engine
        sources = self.add_sources(engine)
        own = self.creature(engine, "A", "Own Creature")
        opposing = self.creature(engine, "B", "Opposing Creature")
        own_sliver = self.creature(
            engine, "A", "Own Sliver", subtype="Sliver"
        )
        changed = self.creature(engine, "A", "Changed Subtype")
        changed.annotations["continuous_add_subtypes"] = ["Sliver"]

        self.assertIn("haste", engine._combat_keywords(opposing))
        self.assertGreaterEqual(
            engine._combat_keywords(own_sliver), {"flying", "haste"}
        )
        self.assertGreaterEqual(
            engine._combat_keywords(changed), {"flying", "haste"}
        )

        mass_hysteria = sources["Mass Hysteria"]
        mass_hysteria.phased_out = True
        self.assertNotIn("haste", engine._combat_keywords(own))
        self.assertNotIn("haste", engine._combat_keywords(opposing))
        self.assertIn("haste", engine._combat_keywords(own_sliver))
        mass_hysteria.phased_out = False

        levitation = sources["Levitation"]
        engine.change_control(
            levitation.object_id,
            "B",
            reason="fixed-query live controller relation",
        )
        self.assertNotIn("flying", engine._combat_keywords(own))
        self.assertIn("flying", engine._combat_keywords(opposing))
        self.assertIn("flying", engine._combat_keywords(own_sliver))

        cloudshredder = sources["Cloudshredder Sliver"]
        engine.move_card(
            cloudshredder.object_id,
            "graveyard",
            reason="fixed-query source-presence assurance",
        )
        self.assertNotIn("flying", engine._combat_keywords(own_sliver))
        self.assertNotIn("flying", engine._combat_keywords(changed))

    def test_aura_attachment_and_query_grant_execute_from_one_exact_card(self):
        session = self.session(119_100_004)
        engine = session.engine
        enchanted = self.creature(engine, "A", "Enchanted Creature")
        witness = self.creature(engine, "A", "Aura Grant Witness")
        opponent = self.creature(engine, "B", "Aura Opponent Witness")
        emblem, program, registration = self.add_registered_card(
            engine,
            name="Emblem of the Warmind",
            ref="EMBLEM-OF-THE-WARMIND",
        )
        self.assertEqual((), program.residuals)
        self.assertEqual(2, registration["runtime_handlers_promoted"])

        attach_objects(
            engine.state.cards,
            emblem,
            enchanted,
            source_timestamp=engine._next_zone_timestamp(),
        )
        self.assertEqual(enchanted.object_id, emblem.attached_to)
        self.assertIn("haste", engine._combat_keywords(witness))
        self.assertNotIn("haste", engine._combat_keywords(opponent))
        self.assertFalse(summoning_sickness_prohibits_attack(engine, witness))

        engine.move_card(
            emblem.object_id,
            "graveyard",
            reason="aura and keyword-grant composition assurance",
        )
        self.assertNotIn("haste", engine._combat_keywords(witness))
        self.assertTrue(summoning_sickness_prohibits_attack(engine, witness))

    def test_exact_grant_executes_while_replacement_siblings_fail_closed(self):
        session = self.session(119_100_005)
        engine = session.engine
        pulmonic, program, registration = self.add_registered_card(
            engine,
            name="Pulmonic Sliver",
            ref="PULMONIC-SLIVER",
        )
        blockers = {
            blocker
            for residual in program.residuals
            for blocker in residual["blockers"]
        }
        self.assertGreaterEqual(
            blockers,
            {
                "replacement applicability",
                "self-replacement and prevention ordering",
            },
        )
        self.assertFalse(program.trust_closure["strict_capability_ready"])
        self.assertEqual(1, registration["runtime_handlers_promoted"])

        runtime_programs = tuple(
            engine.semantics.runtime_handler_programs_for_oracle(
                pulmonic.oracle_id,
                active_zone="battlefield",
                event="characteristics.evaluate",
            )
        )
        keyword_program = next(
            value
            for value in runtime_programs
            if any(
                descriptor.get("handler_id") == HANDLER_ID
                for descriptor in value.handlers
            )
        )
        self.assertTrue(engine.semantic_program_is_current_trusted(keyword_program))
        self.assertFalse(
            any(
                "replacement" in value.event
                and engine.semantic_program_is_current_trusted(value)
                for value in engine.semantics.programs_for_oracle(
                    pulmonic.oracle_id
                )
            )
        )

        sliver = self.creature(engine, "A", "Pulmonic Witness", subtype="Sliver")
        non_sliver = self.creature(engine, "A", "Pulmonic Non-Sliver")
        opponent_sliver = self.creature(
            engine,
            "B",
            "Opponent Pulmonic Witness",
            subtype="Sliver",
        )
        self.assertIn("flying", engine._combat_keywords(sliver))
        self.assertNotIn("flying", engine._combat_keywords(non_sliver))
        self.assertIn("flying", engine._combat_keywords(opponent_sliver))

    def test_projection_and_replay_preserve_grants_without_private_identities(self):
        session = self.session(119_100_003)
        engine = session.engine
        self.add_sources(engine)
        target = self.creature(engine, "A", "Projected Keyword Creature")

        projected = session.projector._snapshot("pilot:B")
        public_target = next(
            value
            for value in projected["players"]["A"]["bf"]
            if value["id"] == target.ref
        )
        self.assertGreaterEqual(
            {value.casefold() for value in public_target["k"]},
            {
                "double strike",
                "first strike",
                "flying",
                "haste",
                "trample",
                "vigilance",
            },
        )
        rendered = json.dumps(projected, sort_keys=True)
        self.assertNotIn(target.object_id, rendered)
        self.assertNotIn("continuous_effects", rendered)

        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.started = True
        engine._grant_priority("D")
        engine.pump()
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        result = session.act(
            "pilot:D",
            {
                "action_id": "concede",
                "choices": {"confirm_concede": True},
                "plan": "REPLAY_FIXED_QUERY_KEYWORD_GRANT",
                "reason": "Verify typed keyword grants from the exact checkpoint.",
            },
        )
        self.assertTrue(result.ok, result.summary)

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "fixed-query-keyword-grants"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)


class TriggeredKeywordGrantRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls):
        from scripts.build_test_database import build_fixture_database
        from quorune.deck import DeckDefinition, DeckEntry
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name)/'triggered-keyword-grants.sqlite3'
        root = Path(__file__).resolve().parents[1]
        build_fixture_database([root/'tests/fixtures/bound-effect-program-cards.json',root/'tests/fixtures/fixed-query-keyword-grant-cards.json'], path)
        cls.db = __import__('quorune.carddb', fromlist=['CardDatabase']).CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Triggered grant fixture', [DeckEntry('Generic Bound Commander',1,'commander'), DeckEntry('Generic Bound Plains',30)], ['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):
        cls.db.close(); cls.temporary.cleanup()

    from test_bound_effect_programs import BoundEffectProgramRuntimeTests as _Witnesses
    session = _Witnesses.session
    add = _Witnesses.add
    checkpoint = _Witnesses.checkpoint
    ready = _Witnesses.ready
    resolve = _Witnesses.resolve
    replay = _Witnesses.replay

    def test_original_bria_granted_prowess_locks_recipient_after_source_bounce_and_replays(self):
        from quorune.record import authoritative_state_hash
        from quorune.ability_fragments import SpellCastKeywordTriggerSpec, SpellCastKeywordTriggerKind
        session=self.session(362002);engine=session.engine
        source=self.add(engine,'Bria, Riptide Rogue',ref='bria-source')
        recipient=self.add(engine,'Generic Bound Body',ref='bria-recipient')
        foreign=self.add(engine,'Generic Bound Body',seat='B',ref='bria-foreign')
        spell=self.add(engine,'Disperse',zone='hand')
        base=self.db.lookup('Generic Bound Body')
        action=self.ready(session,spell,{'U':1,'C':1})
        self.assertTrue(any(isinstance(f,SpellCastKeywordTriggerSpec) and f.kind is SpellCastKeywordTriggerKind.PROWESS for f in engine._effective_ability_fragments(recipient)))
        self.assertFalse(any(isinstance(f,SpellCastKeywordTriggerSpec) and f.kind is SpellCastKeywordTriggerKind.PROWESS for f in engine._effective_ability_fragments(foreign)))
        self.checkpoint(session);before=authoritative_state_hash(session.state)
        denied=session.act('pilot:C',{'action_id':action['id'],'targets':[source.ref],'pay':'auto'})
        self.assertFalse(denied.ok);self.assertEqual(before,authoritative_state_hash(session.state))
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[source.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        # Original Disperse resolves after its cast triggers. The ongoing grant
        # ends with Bria, while the already-created fixed Prowess result remains.
        if session.state.pending_decision.kind=='trigger.order':
            refs=[item.ref for item in session.state.pending_trigger_batches[0].items]
            accepted=session.act('pilot:A',{'action_id':'order','triggers':refs})
            self.assertTrue(accepted.ok,accepted.summary)
        for _ in range(8):
            decision=self.resolve(session)
            if decision is None:break
            self.assertEqual('semantic.target',decision.kind)
            accepted=session.act('pilot:A',{'action_id':'choose','targets':[recipient.ref]})
            self.assertTrue(accepted.ok,accepted.summary)
        self.assertFalse(session.state.stack)
        current=session.state.cards[recipient.object_id]
        self.assertEqual('hand',session.state.cards[source.object_id].zone)
        self.assertEqual((int(base.power)+1,int(base.toughness)+1),(engine._numeric_stat(current.object_id,'power'),engine._numeric_stat(current.object_id,'toughness')))
        self.assertFalse(any(isinstance(f,SpellCastKeywordTriggerSpec) for f in engine._effective_ability_fragments(current)))
        public=json.dumps(session.packet('pilot:D',full=True)['state'])
        self.assertNotIn(current.object_id,public)
        for seat in 'ABC':
            for object_id in session.state.players[seat].zones['hand']:
                if object_id!=source.object_id:self.assertNotIn(session.state.cards[object_id].ref,public)
        self.replay(session,load=True)

    def test_granted_prowess_response_bounce_invalidates_old_recipient_and_replays(self):
        session=self.session(362003);engine=session.engine
        source=self.add(engine,'Bria, Riptide Rogue',ref='response-bria')
        recipient=self.add(engine,'Generic Bound Body',ref='old-prowess-recipient')
        first=self.add(engine,'Disperse',zone='hand',ref='first-grant-disperse')
        response=self.add(engine,'Disperse',seat='B',zone='hand',ref='response-grant-disperse')
        action=self.ready(session,first,{'U':1,'C':1});engine.state.players['B'].mana_pool.update({'U':1,'C':1})
        self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[source.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        refs=[item.ref for item in session.state.pending_trigger_batches[0].items]
        accepted=session.act('pilot:A',{'action_id':'order','triggers':refs})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertTrue(any(item.context.get('granted_prowess_instance') is not None for item in session.state.stack))
        while session.state.pending_decision.kind!='priority':
            self.assertEqual('semantic.target',session.state.pending_decision.kind)
            chosen=session.act('pilot:A',{'action_id':'choose','targets':[source.ref]})
            self.assertTrue(chosen.ok,chosen.summary)
        while session.pending_principals()[0]!='pilot:B':
            passed=session.act(session.pending_principals()[0],{'action_id':'pass'})
            self.assertTrue(passed.ok,passed.summary)
        action=next(row for row in session.packet('pilot:B',full=True)['decision']['ctx']['legal']['actions'] if row.get('card')==response.ref)
        accepted=session.act('pilot:B',{'action_id':action['id'],'targets':[recipient.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        for _ in range(8):
            decision=self.resolve(session)
            if decision is None:break
            self.assertEqual('semantic.target',decision.kind)
            accepted=session.act('pilot:A',{'action_id':'choose','targets':[source.ref]})
            self.assertTrue(accepted.ok,accepted.summary)
        self.assertFalse(session.state.stack)
        current=session.state.cards[recipient.object_id]
        self.assertEqual('hand',current.zone)
        self.assertEqual({},current.annotations)
        self.replay(session,load=True)

    def test_original_archangels_grant_independent_exalted_instances_and_replay(self):
        from quorune.turn_step_owner import TURN_STEPS
        from quorune.ability_fragments import CombatKeywordTriggerSpec, CombatKeywordTriggerKind
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        from quorune.record import authoritative_state_hash
        session = self.session(362001); engine = session.engine
        first = self.add(engine, 'Sublime Archangel', ref='archangel-one')
        second = self.add(engine, 'Sublime Archangel', ref='archangel-two')
        recipient = self.add(engine, 'Generic Bound Body', ref='exalted-recipient')
        recipient.acquired_control_turn_count = -1
        base_record = self.db.lookup('Generic Bound Body')
        expected_stats = (int(base_record.power)+6, int(base_record.toughness)+6)
        program = compile_best_available_card_program(self.db,self.db.lookup('Sublime Archangel'),semantic_registry=engine.semantics,capability_registry=self.registry,capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(program,capability_registry=self.registry,profile='commander_review')['strict_capability_ready'])
        fragments = engine._effective_ability_fragments(recipient)
        self.assertEqual(2, sum(isinstance(f,CombatKeywordTriggerSpec) and f.kind is CombatKeywordTriggerKind.EXALTED for f in fragments))
        engine.permissions.invalidate_current(); engine.state.pending_decision=None; engine.state.priority_player=None; engine.state.priority_passes=[]
        engine.state.started=True;engine.state.active_player='A';engine.state.phase='combat';engine.state.step='declare_attackers'
        engine.state.phase_index=TURN_STEPS.index(('combat','declare_attackers'));engine._issue_attackers()
        self.checkpoint(session);before=authoritative_state_hash(session.state)
        denied=session.act('pilot:C',{'action_id':'attack','attackers':{recipient.ref:'B'}})
        self.assertFalse(denied.ok);self.assertEqual(before,authoritative_state_hash(session.state))
        accepted=session.act('pilot:A',{'action_id':'attack','attackers':{recipient.ref:'B'}})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual('trigger.order',session.state.pending_decision.kind)
        triggers=[item.ref for item in session.state.pending_trigger_batches[0].items]
        # Each Archangel has printed Exalted and receives the other's grant;
        # the ordinary body independently receives both grants.
        self.assertEqual(6,len(triggers))
        accepted=session.act('pilot:A',{'action_id':'order','triggers':triggers})
        self.assertTrue(accepted.ok,accepted.summary)
        self.resolve(session)
        current=session.state.cards[recipient.object_id]
        self.assertEqual(expected_stats,(engine._numeric_stat(current.object_id,'power'),engine._numeric_stat(current.object_id,'toughness')))
        self.replay(session,load=True)

    def test_granted_prowess_runtime_omission_mutant_is_killed(self):
        with mock.patch('quorune.trigger_discovery._granted_prowess_trigger_items',return_value=()):
            with self.assertRaises(AssertionError):
                self.test_original_bria_granted_prowess_locks_recipient_after_source_bounce_and_replays()


class SourceCounterAnthemRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition,DeckEntry
        from scripts.build_test_database import build_fixture_database

        cls.temporary=tempfile.TemporaryDirectory()
        path=Path(cls.temporary.name)/'source-counter-anthems.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
                              ROOT/'tests/fixtures/source-counter-anthem-cards.json'],path)
        cls.db=CardDatabase(path)
        cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Source-counter anthem',[DeckEntry('Generic Bound Commander',1,'commander'),
                               DeckEntry('Generic Bound Plains',18)],['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    import test_bound_effect_programs as _bound
    session=_bound.BoundEffectProgramRuntimeTests.session
    add=_bound.BoundEffectProgramRuntimeTests.add
    ready=_bound.BoundEffectProgramRuntimeTests.ready
    checkpoint=_bound.BoundEffectProgramRuntimeTests.checkpoint
    replay=_bound.BoundEffectProgramRuntimeTests.replay
    resolve=_bound.BoundEffectProgramRuntimeTests.resolve

    def test_source_counter_scaling_omission_mutant_is_killed_by_original_boon(self):
        from dataclasses import replace
        from quorune.semantic_runtime.continuous_components import FixedQueryPowerToughnessAnthemHandler

        original=FixedQueryPowerToughnessAnthemHandler.validate
        def omit(handler,descriptor):
            return replace(original(handler,descriptor),source_counter=None)
        with mock.patch.object(FixedQueryPowerToughnessAnthemHandler,'validate',omit):
            with self.assertRaisesRegex(AssertionError,'source counter scaling omitted'):
                self.test_original_boon_live_counter_bonus_tracks_proliferate_late_entry_and_departure()

    def test_original_boon_live_counter_bonus_tracks_proliferate_late_entry_and_departure(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.engine import TURN_STEPS
        from quorune.semantics import SemanticRegistry

        session=self.session(349101)
        engine=session.engine
        source=self.add(engine,'Boon of the Spirit Realm',zone='hand')
        body=self.add(engine,'Generic Bound Body')
        foreign=self.add(engine,'Generic Bound Body',seat='B',ref='foreign-counter-anthem-body')
        proliferate=self.add(engine,'Contentious Plan',zone='hand')
        later=self.add(engine,'Grizzly Bears',zone='hand')
        removal=self.add(engine,'Disenchant',zone='hand')
        for name in (source.printed_name,proliferate.printed_name,later.printed_name,removal.printed_name):
            program=compile_best_available_card_program(self.db,self.db.lookup(name),
                semantic_registry=SemanticRegistry(),capability_registry=self.registry,
                capability_profile='commander_review')
            self.assertTrue(bind_card_program_runtime(program,capability_registry=self.registry,
                profile='commander_review')['strict_capability_ready'])
        base=engine._numeric_stat(body.object_id,'power')
        foreign_base=engine._numeric_stat(foreign.object_id,'power')
        session.state.phase_index=TURN_STEPS.index(('precombat_main','main'))
        action=self.ready(session,source,{'W':5,'U':1,'G':1,'C':6})
        self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        self.resolve(session)
        self.assertEqual(1,source.counters.get('blessing',0))
        self.assertEqual(base+1,engine._numeric_stat(body.object_id,'power'),'source counter scaling omitted')
        self.assertEqual(foreign_base,engine._numeric_stat(foreign.object_id,'power'))
        def cast(card,targets=()):
            actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
            offered=next(row for row in actions if row.get('card')==card.ref)
            result=session.act('pilot:A',{'action_id':offered['id'],'targets':list(targets),'pay':'auto'})
            self.assertTrue(result.ok,result.summary)
        cast(proliferate)
        for _ in range(16):
            decision=session.state.pending_decision
            if decision is not None and decision.kind!='priority':break
            result=session.act(session.pending_principals()[0],{'action_id':'pass'})
            self.assertTrue(result.ok,result.summary)
        self.replay(session,load=True)
        accepted=session.act('pilot:A',{'action_id':'choose','objects':[source.ref]})
        self.assertTrue(accepted.ok,accepted.summary)
        self.resolve(session)
        self.assertEqual(2,source.counters.get('blessing',0))
        self.assertEqual(base+2,engine._numeric_stat(body.object_id,'power'),'source counter scaling omitted')
        cast(later)
        self.resolve(session)
        self.assertEqual(4,engine._numeric_stat(later.object_id,'power'))
        cast(removal,[source.ref])
        self.resolve(session)
        self.assertEqual('graveyard',source.zone)
        self.assertEqual(base,engine._numeric_stat(body.object_id,'power'))
        self.assertEqual(2,engine._numeric_stat(later.object_id,'power'))
        self.replay(session)


if __name__ == "__main__":
    unittest.main()
