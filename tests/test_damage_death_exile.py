"""Damage, locked incarnations, and ordinary graveyard replacement authority."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture, SelectedCatalogFixture
from native_database_fixture import bound_native_database_setup
from optional_result_followup_fixture import OptionalResultFollowupFixture
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.damage_death_exile_model import (
    DAMAGE_DEATH_EXILE_CAPABILITY, DAMAGE_DEATH_EXILE_FIELD, DamageDeathExileScope, ResolvedDamageDeathExile,
)
from quorune.declaration_rule_effects import continuous_journal_effect_from_dict
from quorune.oracle_ir import compile_oracle_card
from quorune.rules import damage_death_exile as owner
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.excess_damage_treasure import EXCESS_TREASURE_CAPABILITY, EXCESS_TREASURE_FIELD
from test_bound_effect_programs import record
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from tests.engine_card_fixture_support import bind_witness_methods


class DamageDeathExileTests(unittest.TestCase):
    def test_compiler_scope_is_closed_and_requires_replacement_authority(self):
        registry = load_default_capability_registry()
        body = 'Generic Bound Compiler Fixture deals 2 damage to target creature.'
        spell = body + ' If that creature would die this turn, exile it instead.'
        def compile_source(text, caps=registry):
            return compile_oracle_card(record(text), capability_registry=caps, capability_profile='commander_review')

        ir = compile_source(spell)
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(DamageDeathExileScope.TARGET.value, node.effects[0][DAMAGE_DEATH_EXILE_FIELD])
        self.assertIn(DAMAGE_DEATH_EXILE_CAPABILITY, node.capability_dependencies)
        for text in (spell.replace('target creature', 'any target'), spell.replace('this turn', 'next turn'),
                     spell.replace('exile it instead', 'return it to hand instead')):
            with self.subTest(text=text):
                self.assertNotEqual('exact', compile_source(text).status)
        payload = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        next(row for row in payload['capabilities'] if row['id'] == DAMAGE_DEATH_EXILE_CAPABILITY).update(
            status='blocked', blockers=['withdrawn replacement authority'])
        withdrawn = CapabilityRegistry(payload)
        withdrawn.mark_evidence_verified(registry.evidence_fingerprint)
        self.assertNotEqual('exact', compile_source(spell, withdrawn).status)

    def test_committed_recipient_selection_and_journal_codec_reject_mutants(self):
        original = SimpleNamespace(kind='permanent', types=('creature',), object_id='first', logical_object_id='first@1')
        redirected = SimpleNamespace(was_dealt=True, target_kind='permanent', target_types=('creature',),
                                     target_object_id='second', target_logical_object_id='second@2')
        first = ContinuousObjectIdentity('first', 'first@1')
        second = ContinuousObjectIdentity('second', 'second@2')

        def witness(scope, expected):
            state = SimpleNamespace(continuous_effects=[])
            host = SimpleNamespace(state=state, _next_ref=lambda prefix: prefix+'1', _next_zone_timestamp=lambda: 9)
            owner.commit_damage_death_exile(host, scope=scope, source_ref='spell',
                                           events=(redirected,), original_target=original)
            rule, = state.continuous_effects
            self.assertEqual((expected,), rule.locked_objects)
            self.assertEqual(rule, continuous_journal_effect_from_dict(rule.to_dict()))
            return rule

        witness(DamageDeathExileScope.TARGET, first)
        rule = witness(DamageDeathExileScope.DEALT_CREATURES, second)
        with patch.object(owner, 'damage_death_exile_subjects', return_value=(first,)):
            with self.assertRaises(AssertionError):
                witness(DamageDeathExileScope.DEALT_CREATURES, second)
        with self.assertRaises(ValueError):
            continuous_journal_effect_from_dict({**rule.to_dict(), 'timestamp': True})
        redirected.was_dealt = False
        self.assertEqual((), owner.damage_death_exile_subjects(DamageDeathExileScope.DEALT_CREATURES, (redirected,), original))


@bind_witness_methods(OptionalResultFollowupFixture, "finish_turn")
class DamageDeathExileNativeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = bound_native_database_setup(
        filename="damage-death-exile.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "damage-death-exile-cards.json",
            "spikefield-hazard-cards.json",
        ),
        deck_name="Damage death exile",
        land_count=25,
    )

    def prevent(self, session, seat, salve, creature):
        self.priority(session, seat)
        action = self.action(session, seat, salve)
        result = session.act('pilot:'+seat, {'action_id': action['id'], 'modes': ['mode_2'],
                                            'targets': [creature.ref], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(session)

    def test_spikefield_exiles_only_the_permanent_actually_damaged_and_keeps_its_land_face(self):
        name = "Spikefield Hazard // Spikefield Cave"
        for index, scene in enumerate(("planeswalker", "player", "prevented", "land")):
            with self.subTest(scene=scene):
                game = self.session(705614690 + index)
                source = self.add(game.engine, name, zone="hand")
                self.assert_closed(game, source)
                game.state.config.semantic_policy = "trusted_only"
                target = "B"
                if scene == "planeswalker":
                    walker = self.add(game.engine, "Jace Beleren", seat="B")
                    walker.counters["loyalty"] = 1
                    walker.annotations["loyalty_initialized"] = True
                    target = walker.ref
                if scene == "prevented":
                    bear = self.add(game.engine, "Grizzly Bears", seat="B")
                    salve = self.add(game.engine, "Healing Salve", seat="B", zone="hand")
                    kill = self.add(game.engine, "Doom Blade", zone="hand")
                    self.add(game.engine, "Plains", seat="B")
                    self.assert_closed(game, salve)
                    self.assert_closed(game, kill)
                    target = bear.ref
                scenario.prepare_checkpoint(self, game, mana={"R": 1, "C": 1, "B": 1})
                if scene == "land":
                    played = game.act("pilot:A", {"action_id": f"play-land:{source.ref}"})
                    self.assertTrue(played.ok, played.summary)
                    land = game.state.cards[source.object_id]
                    self.assertEqual(("battlefield", "Spikefield Cave", True),
                                     (land.zone, land.active_face, land.tapped))
                    self.replay(game, load=True)
                    continue
                self.cast(game, "A", source, [target])
                if scene == "prevented":
                    self.prevent(game, "B", salve, bear)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                if scene == "planeswalker":
                    self.assertEqual("exile", game.state.cards[walker.object_id].zone)
                else:
                    self.assertFalse(any(isinstance(rule, ResolvedDamageDeathExile)
                                         for rule in game.state.continuous_effects or ()))
                if scene == "player":
                    self.assertEqual(39, game.state.players["B"].life)
                if scene == "prevented":
                    self.cast(game, "A", kill, [game.state.cards[bear.object_id].ref])
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
                self.replay(game, load=True)

    def test_spikefield_front_binds_the_permanent_rider_and_back_remains_a_land(self):
        from quorune.compiler import damage_death_exile_templates
        from types import SimpleNamespace

        card = self.db.lookup("Spikefield Hazard // Spikefield Cave", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        front, back = ir.faces
        damage, = (node for node in front.nodes if node.kind == "spell_ability")
        self.assertEqual(DamageDeathExileScope.DEALT_PERMANENTS.value, damage.effects[0][DAMAGE_DEATH_EXILE_FIELD])
        self.assertEqual("Spikefield Cave", back.face_name)
        native_without_rider = SimpleNamespace(DestructionShapes=SimpleNamespace(dealt_permanent_death_exile_text=lambda _: False))
        with patch.object(damage_death_exile_templates, "native", native_without_rider):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)

    def _cast_hell_to_pay(self, game, spell, target, amount):
        action = self.action(game, "A", spell)
        command = {"action_id": action["id"], "x": amount, "targets": [target.ref], "pay": "auto"}
        result = scenario.accepted_action(self, game.act, "pilot:A", command)

    def _hell_to_pay_tokens(self, game, count):
        treasures = [card for card in game.state.cards.values()
                     if card.zone == "battlefield" and card.is_token and card.printed_name == "Treasure Token"]
        self.assertEqual(count, len(treasures))
        self.assertTrue(all(card.tapped and card.controller == "A" for card in treasures))

    def test_excess_followup_excludes_other_sources_and_redirected_recipients(self):
        from types import SimpleNamespace
        from quorune.errors import GameRuleError
        from quorune.excess_damage import RecipientExcessDamage
        from quorune.rules.excess_damage_treasure import excess_treasure_after_damage

        proposal = SimpleNamespace(source=SimpleNamespace(logical_object_id="s@1"),
                                   recipient=SimpleNamespace(logical_object_id="a@1"))
        recipe = {"op": "create_token", "quantity": 1}

        def hit(source, recipient, amount):
            return SimpleNamespace(source_logical_object_id=source, target_logical_object_id=recipient,
                                   dealt_amount=amount)

        def followup(*events):
            result = SimpleNamespace(events=events, excess=(
                RecipientExcessDamage("a", "a@1", 1), RecipientExcessDamage("b", "b@1", 4)))
            return excess_treasure_after_damage(recipe, proposal, result).effects

        redirected = hit("s@1", "b@1", 5)
        self.assertEqual((), followup(redirected))
        self.assertEqual((), followup(hit("s@2", "a@1", 3)))
        self.assertEqual((), followup(hit("s@1", "a@2", 3)))
        self.assertEqual((), followup(hit("s@1", "a@1", 0)))
        original = hit("s@1", "a@1", 3)
        effect, = followup(original, redirected)
        self.assertEqual(1, effect["quantity"])
        with self.assertRaises(GameRuleError):
            followup(original, hit("other", "a@1", 1))

    def test_hell_to_pay_uses_the_greatest_excess_on_a_multitype_permanent(self):
        game = self.session(12010642)
        spell = self.add(game.engine, "Hell to Pay", zone="hand")
        target = self.add(game.engine, "Grizzly Bears", seat="B")
        target.annotations["copy_overrides"] = dict(
            name=target.printed_name, type_line="Creature Planeswalker — Bear", power="1", toughness="6")
        target.counters["loyalty"] = 2
        self.prepare(game, mana={"C": 5, "R": 1})
        self.assertEqual(6, game.engine._numeric_stat(target.object_id, "toughness"))
        self.assertIn("Planeswalker", game.engine._effective_card_data(target)["type_line"])
        self.checkpoint(game)
        self._cast_hell_to_pay(game, spell, target, 5)
        self.assertIsNone(self.resolve(game))
        self._hell_to_pay_tokens(game, 3)
        self.replay(game, load=True)

    def test_hell_to_pay_marked_damage_counts_only_committed_damage_across_replacement_replay(self):
        game = self.session(12010601)
        spell = self.add(game.engine, "Hell to Pay", zone="hand")
        target = self.add(game.engine, "Grizzly Bears", seat="B")
        target.marked_damage = 1
        first = self.add(game.engine, "Healing Salve", seat="B", zone="hand", ref="first-salve")
        second = self.add(game.engine, "Healing Salve", seat="B", zone="hand", ref="second-salve")
        for index in range(2):
            self.add(game.engine, "Plains", seat="B", ref=f"white-for-salve-{index}")
        scenario.prepare_checkpoint(self, game, spell, mana={"C": 8, "R": 1})
        self._cast_hell_to_pay(game, spell, target, 8)
        self.prevent(game, "B", first, target)
        self.prevent(game, "B", second, target)
        pending = self.resolve(game)
        self.assertEqual("replacement.order", pending.kind)
        self.assertEqual(["B"], pending.actors)
        options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        self.assertGreaterEqual(len(options), 2)
        response = {"action_id": "choose", "replacement": options[0]["id"]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", response)
        game = self.replay(game, load=True)
        result = scenario.accepted_action(self, game.act, "pilot:B", response)
        self.assertIsNone(self.resolve(game))
        event = next(event for event in reversed(game.state.events) if event.code == "effect.damage")
        self.assertEqual(2, event.details["amount"])
        self._hell_to_pay_tokens(game, 1)
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
        self.replay(game, load=True)

    def test_hell_to_pay_deathtouch_exact_lethal_and_zero_x(self):
        for index, (cast_x, grant_deathtouch, expected) in enumerate(((0, False, 0), (2, False, 0), (2, True, 1))):
            with self.subTest(x=cast_x, deathtouch=grant_deathtouch):
                game = self.session(12010607 + index)
                spell = self.add(game.engine, "Hell to Pay", zone="hand")
                target = self.add(game.engine, "Grizzly Bears", seat="B")
                scenario.prepare_checkpoint(self, game, mana={"C": cast_x, "R": 1})
                self._cast_hell_to_pay(game, spell, target, cast_x)
                if grant_deathtouch:
                    game.state.cards[spell.object_id].temporary_keywords.append("Deathtouch")
                    self.checkpoint(game)
                self.assertIsNone(self.resolve(game))
                self._hell_to_pay_tokens(game, expected)
                self.replay(game, load=True)

    def test_hell_to_pay_does_not_create_treasure_for_a_new_target_incarnation(self):
        game = self.session(12010611)
        spell = self.add(game.engine, "Hell to Pay", zone="hand")
        target = self.add(game.engine, "Grizzly Bears", seat="B")
        blink = self.add(game.engine, "Flicker of Fate", zone="hand", seat="B")
        self.add(game.engine, "Plains", seat="B")
        self.add(game.engine, "Wastes", seat="B")
        scenario.prepare_checkpoint(self, game, mana={"C": 5, "R": 1})
        identity = target.logical_object_id
        self._cast_hell_to_pay(game, spell, target, 5)
        self.cast_for(game, "B", blink, [target.ref])
        self.resolve_top(game)
        renewed = game.state.cards[target.object_id]
        self.assertNotEqual(identity, renewed.logical_object_id)
        self.assertIsNone(self.resolve(game))
        self._hell_to_pay_tokens(game, 0)
        self.assertEqual(0, game.state.cards[target.object_id].marked_damage)
        self.replay(game, load=True)

    def test_hell_to_pay_exact_compiler_requires_original_target_and_tapped_treasures(self):
        card = self.db.lookup("Hell to Pay", fuzzy=False)
        kwargs = {"capability_registry": self.registry, "capability_profile": "commander_review"}

        def exact():
            compiled = compile_oracle_card(card, **kwargs)
            self.assertEqual("exact", compiled.status, compiled.material_residuals)
            node, = compiled.faces[0].nodes
            self.assertIn(EXCESS_TREASURE_CAPABILITY, node.capability_dependencies)
            self.assertIs(node.effects[0][EXCESS_TREASURE_FIELD]["token"]["tapped"], True)
            self.assertEqual(["creature"], node.target_schema["types_any"])

        exact()
        for original, changed in (
            ("target creature", "any target"), ("tapped Treasure", "Treasure"),
            ("tapped Treasure", "tapped Gold"), ("excess damage", "damage"),
        ):
            ir = compile_oracle_card(replace(card, oracle_text=card.oracle_text.replace(original, changed)), **kwargs)
            self.assertNotEqual("exact", ir.status)
        with patch("quorune.compiler.damage_templates.excess_damage_tapped_treasure_template", return_value=None):
            with self.assertRaises(AssertionError):
                exact()

    def test_original_target_and_dealt_scopes_differ_after_prevention_and_expire(self):
        cases = (('Magma Spray', 'same', 'exile'), ('Pillar of Flame', 'same', 'graveyard'),
                 ('Magma Spray', 'blink', 'graveyard'), ('Magma Spray', 'cleanup', 'graveyard'))
        for index, (name, transition, destination) in enumerate(cases):
            with self.subTest(name=name, transition=transition):
                session = self.session(705_614_601 + index)
                damage = self.add(session.engine, name, zone='hand')
                kill = self.add(session.engine, 'Doom Blade', zone='hand')
                creature = self.add(session.engine, 'Grizzly Bears', seat='B')
                salve = self.add(session.engine, 'Healing Salve', seat='B', zone='hand')
                self.add(session.engine, 'Plains', seat='B', ref='salve-mana')
                self.add(session.engine, 'Swamp', ref='doom-mana-black')
                self.add(session.engine, 'Wastes', ref='doom-mana-generic')
                blink = None
                if transition == 'blink':
                    blink = self.add(session.engine, 'Flicker of Fate', seat='B', zone='hand')
                    self.add(session.engine, 'Plains', seat='B', ref='flicker-white')
                    self.add(session.engine, 'Wastes', seat='B', ref='flicker-generic')
                scenario.prepare_checkpoint(self, session, damage, salve, mana={'R': 1})
                identity = creature.logical_object_id
                self.cast_for(session, 'A', damage, [creature.ref])
                self.prevent(session, 'B', salve, creature)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(0, session.state.cards[creature.object_id].marked_damage)
                rules = [rule for rule in session.state.continuous_effects if isinstance(rule, ResolvedDamageDeathExile)]
                self.assertEqual(int(name == 'Magma Spray'), len(rules))
                if rules:
                    self.assertEqual(identity, rules[0].locked_objects[0].logical_object_id)
                if blink is not None:
                    self.cast_for(session, 'B', blink, [creature.ref])
                    self.assertIsNone(self.resolve(session))
                    self.assertNotEqual(identity, session.state.cards[creature.object_id].logical_object_id)
                if transition == 'cleanup':
                    self.finish_turn(session)
                    self.assertFalse(any(isinstance(rule, ResolvedDamageDeathExile) for rule in session.state.continuous_effects))

                session = self.replay(session, load=True)
                creature = session.state.cards[creature.object_id]
                self.cast_for(session, 'A', kill, [creature.ref])
                self.assertIsNone(self.resolve(session))
                self.assertEqual(destination, session.state.cards[creature.object_id].zone)
                self.replay(session)

    def test_original_anger_marks_only_actual_creatures_before_simultaneous_sba(self):
        session = self.session(705_614_609)
        anger = self.add(session.engine, 'Anger of the Gods', zone='hand')
        lethal = self.add(session.engine, 'Grizzly Bears', seat='B', ref='lethal')
        saved = self.add(session.engine, 'Grizzly Bears', seat='C', ref='prevented')
        survivor = self.add(session.engine, 'Wall of Omens', seat='D', ref='dealt-survivor')
        salve = self.add(session.engine, 'Healing Salve', seat='C', zone='hand')
        kill_saved = self.add(session.engine, 'Murder', zone='hand')
        kill_survivor = self.add(session.engine, 'Doom Blade', zone='hand')
        self.add(session.engine, 'Plains', seat='C')
        private = session.state.cards[session.state.players['D'].zones['hand'][0]].ref
        scenario.prepare_checkpoint(self, session, anger, mana={'C': 3, 'R': 2, 'B': 3})
        self.cast_for(session, 'A', anger)
        self.prevent(session, 'C', salve, saved)
        self.assertIsNone(self.resolve(session))
        self.assertEqual('exile', session.state.cards[lethal.object_id].zone)
        self.assertEqual(0, session.state.cards[saved.object_id].marked_damage)
        self.assertEqual(3, session.state.cards[survivor.object_id].marked_damage)
        rule, = [rule for rule in session.state.continuous_effects if isinstance(rule, ResolvedDamageDeathExile)]
        self.assertEqual({lethal.object_id, survivor.object_id}, {subject.object_id for subject in rule.locked_objects})

        self.cast_for(session, 'A', kill_saved, [saved.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual('graveyard', session.state.cards[saved.object_id].zone)
        self.priority(session, 'A')
        action = self.action(session, 'A', kill_survivor)
        command = {'action_id': action['id'], 'targets': [survivor.ref], 'pay': 'auto'}
        assert_rejected_action_preserves_state_hash(self, session, 'pilot:C', command)
        session = self.replay(session, load=True)
        self.assertTrue(session.act('pilot:A', command).ok)
        self.assertIsNone(self.resolve(session))
        self.assertEqual('exile', session.state.cards[survivor.object_id].zone)
        for seat in 'ABC':
            self.assertNotIn(private, json.dumps(session.packet('pilot:' + seat, full=True)))
        self.replay(session)

    def test_original_smite_removes_indestructible_before_the_lethal_check(self):
        session = self.session(705_614_612)
        smite = self.add(session.engine, 'Smite the Deathless', zone='hand')
        creature = self.add(session.engine, 'Darksteel Myr', seat='B')
        self.assert_closed(session, smite)
        self.prepare(session, mana={'C': 1, 'R': 1})
        self.assertIn('indestructible', session.engine._combat_keywords(creature))
        self.checkpoint(session)
        self.cast_for(session, 'A', smite, [creature.ref])
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual('exile', session.state.cards[creature.object_id].zone)
        self.replay(session)

    def test_original_betrayers_bargain_resolves_with_either_offered_price(self):
        for sacrifice in (False, True):
            with self.subTest(sacrifice=sacrifice):
                session = self.session(705_614_615 + sacrifice)
                spell = self.add(session.engine, "Betrayer's Bargain", zone='hand')
                payer = self.add(session.engine, 'Grizzly Bears')
                target = self.add(session.engine, 'Grizzly Bears', seat='B', ref='bargain-target')
                scenario.prepare_checkpoint(self, session, spell, mana={'C': 3, 'R': 1})
                action = self.action(session, 'A', spell)
                options = action['cost_options']
                self.assertEqual(2, len(options))
                selected = next(option for option in options
                                if ('sacrifice_cards' in option.get('choice_schema', {})) is sacrifice)
                command = {'action_id': action['id'], 'cost_option': selected['id'],
                           'targets': [target.ref], 'pay': 'auto'}
                if sacrifice:
                    assert_rejected_action_preserves_state_hash(self, session, 'pilot:A', command)
                    command['sacrifice_cards'] = [payer.ref]
                result = scenario.accepted_action(self, session.act, 'pilot:A', command)
                self.assertEqual('graveyard' if sacrifice else 'battlefield', session.state.cards[payer.object_id].zone)
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                self.assertEqual('exile', session.state.cards[target.object_id].zone)
                self.replay(session)

    def test_enduring_courage_returns_only_as_an_enchantment_before_entry_and_dies_again(self):
        session = self.session(603070301)
        source = self.add(session.engine, "Enduring Courage")
        session.engine.change_control(source.object_id, "B", reason="Seed original opponent control")
        authority = self.add(session.engine, "Authority of the Consuls", seat="B")
        destroy = self.add(session.engine, "Doom Blade", zone="hand")
        disenchant = self.add(session.engine, "Disenchant", zone="hand")
        for card in (source, authority, destroy, disenchant):
            self.assert_closed(session, card)
        scenario.prepare_checkpoint(self, session, mana={"C": 2, "B": 1, "W": 1})
        self.cast_for(session, "A", destroy, [source.ref], reserve={"W": 1, "C": 1})
        self.resolve_top(session)
        item, = session.state.stack
        self.assertEqual(("triggered_ability", "B", source.object_id),
                         (item.kind, item.controller, item.source_object_id))
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        returned = session.state.cards[source.object_id]
        self.assertEqual(("battlefield", "A", "A"), (returned.zone, returned.owner, returned.controller))
        effective = session.engine._effective_card_data(returned)
        self.assertEqual("Enchantment", effective["type_line"])
        self.assertFalse(returned.tapped)
        self.assertEqual(40, session.state.players["B"].life)
        self.assertNotIn("Dog", effective["type_line"])
        session = self.replay(session, load=True)
        self.cast(session, "A", disenchant, [source.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.assertFalse(session.state.stack)
        self.replay(session, load=True)

    def test_enduring_courage_pumps_other_controlled_creature_without_targeting(self):
        session = self.session(603070302)
        source = self.add(session.engine, "Enduring Courage")
        entrant = self.add(session.engine, "Grizzly Bears", zone="hand")
        opposing = self.add(session.engine, "Grizzly Bears", seat="B", ref="enduring-opponent")
        blink = self.add(session.engine, "Cloudshift", seat="B", zone="hand")
        self.add(session.engine, "Plains", seat="B", ref="enduring-opponent-mana")
        scenario.prepare_checkpoint(self, session, source, mana={"C": 1, "G": 1})
        self.cast(session, "A", entrant)
        self.resolve_top(session)
        item, = session.state.stack
        self.assertEqual(("A", []), (item.controller, item.targets))
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(4, session.engine._numeric_stat(entrant.object_id, "power"))
        self.assertIn("haste", session.engine._combat_keywords(session.state.cards[entrant.object_id]))
        self.cast(session, "B", blink, [opposing.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(2, session.engine._numeric_stat(opposing.object_id, "power"))
        self.finish_turn(session)
        self.assertEqual(2, session.engine._numeric_stat(entrant.object_id, "power"))
        self.replay(session, load=True)


    def test_enduring_courage_replacement_order_reloads_typed_return(self):
        session = self.session(603070303)
        source = self.add(session.engine, "Enduring Courage")
        destroy = self.add(session.engine, "Doom Blade", zone="hand")
        for seat in "BD":
            orb = self.add(session.engine, "Orb of Dreams", seat=seat, ref=f"enduring-entry-orb-{seat}")
            self.assert_closed(session, orb)
        scenario.prepare_checkpoint(self, session, source, mana={"C": 1, "B": 1})
        self.cast(session, "A", destroy, [source.ref])
        pending = self.resolve(session)
        self.assertEqual("replacement.order", pending.kind)
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        session = self.replay(session, load=True)
        for _ in range(4):
            if session.state.pending_decision.kind != "replacement.order":
                break
            principal = session.pending_principals()[0]
            option = session.packet(principal, full=True)["decision"]["ctx"]["options"][0]
            answer = session.act(principal, {"action_id": "choose", "replacement": option["id"]})
            self.assertTrue(answer.ok, answer.summary)
        self.assertIsNone(self.resolve(session))
        card = session.state.cards[source.object_id]
        self.assertEqual("battlefield", card.zone)
        self.assertTrue(card.tapped)
        self.assertEqual("Enchantment", session.engine._effective_card_data(card)["type_line"])
        self.replay(session, load=True)


class ControlledEntryHasteTests(SelectedCatalogFixture, unittest.TestCase):
    source_name = "In the Web of War"

    def setUp(self):
        self.use_selected_catalog()

    def assert_entrant(self, game, card, power, toughness, *, haste):
        current = game.state.cards[card.object_id]
        self.assertEqual("battlefield", current.zone)
        self.assertEqual((power, toughness), tuple(game.engine._numeric_stat(card.object_id, field)
                                                  for field in ("power", "toughness")))
        self.assertEqual(haste, "haste" in game.engine._combat_keywords(current))

    def test_controlled_entry_and_other_controlled_entry_have_distinct_conditions(self):
        from quorune.compiler.event_card_return_templates import entry_creature_pump_binding

        card = self.db.lookup(self.source_name, fuzzy=False)
        self.assertEqual("9629e6b7-75e1-4447-bf20-4d4a43d6f60a", card.oracle_id)
        self.assertEqual(("Enchantment", "{3}{R}{R}"), (card.type_line, card.mana_cost))
        text = "Whenever a creature you control enters, it gets +2/+0 and gains haste until end of turn."
        self.assertEqual(text, card.oracle_text)
        self.assertTrue(any("already on the battlefield" in r.comment for r in self.db.rulings(card)))
        opts = dict(capability_registry=self.registry, capability_profile="commander_review")
        ir = compile_oracle_card(card, **opts)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual((0, len(text)), (node.span.start, node.span.end))
        self.assertEqual(("creature.enter", "battlefield", None), (node.event, node.active_zone, node.target_schema))
        controller = {"field": "controller", "op": "eq", "value": "$source.controller"}
        self.assertEqual(controller, node.event_condition)
        effect, = node.effects
        self.assertEqual(("$event.entry_object", 2, 0, ["Haste"]),
                         (effect["card"], effect["power"], effect["toughness"], effect["keywords"]))
        for capability in ("combat.attack.haste", "activation.tap_untap_cost.haste", "trigger.placement.apnap"):
            self.assertIn(capability, node.capability_dependencies)
        other = entry_creature_pump_binding(text.replace("a creature", "another creature"))
        self.assertEqual({"all": [controller, {"field": "card", "op": "ne", "value": "$source.ref"}]},
                         other.condition)
        for changed in (text.replace("you control", "an opponent controls"), text.replace("a creature", "a token"),
                        text.replace("it gets", "target creature gets"), text.replace("end of turn", "your next turn"),
                        text.replace("+2/+0 and gains haste", "+0/+0")):
            self.assertIsNone(entry_creature_pump_binding(changed), changed)

    def test_controlled_entry_trigger_survives_source_removal_and_grants_haste_for_one_turn(self):
        game = self.session(603070310)
        source = self.add(game.engine, self.source_name, zone="hand")
        old = self.add(game.engine, "Grizzly Bears", ref="earlier-entry")
        entrant = self.add(game.engine, "Grizzly Bears", zone="hand")
        removal = self.add(game.engine, "Disenchant", seat="B", zone="hand", ref="private-removal")
        self.add(game.engine, "Plains", seat="B")
        self.add(game.engine, "Wastes", seat="B")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 4, "R": 2, "G": 1})
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
        self.assertTrue(programs)
        self.assertTrue(all(game.engine.semantic_program_is_current_trusted(p) for p in programs))
        command = {"action_id": self.action(game, "A", source)["id"],
                   "pay": "manual", "payment": {"C": 3, "R": 2}}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:C", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        self.assert_entrant(game, old, 2, 2, haste=False)
        self.cast_for(game, "A", entrant)
        self.resolve_top(game)
        trigger, = game.state.stack
        self.assertEqual(("triggered_ability", source.object_id, "A", []),
                         (trigger.kind, trigger.source_object_id, trigger.controller, trigger.targets))
        self.assert_entrant(game, entrant, 2, 2, haste=False)
        for seat in "ACD":
            self.assertNotIn(removal.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        game = self.replay(game, load=True)
        self.cast_for(game, "B", removal, [game.state.cards[source.object_id].ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assert_entrant(game, entrant, 2, 2, haste=False)
        self.assertIsNone(self.resolve(game))
        self.assert_entrant(game, entrant, 4, 2, haste=True)
        self.assert_entrant(game, old, 2, 2, haste=False)
        self.attack(game, [(game.state.cards[entrant.object_id], "B")])
        OptionalResultFollowupFixture.finish_turn(self, game)
        self.assertEqual(36, game.state.players["B"].life)
        self.assert_entrant(game, entrant, 2, 2, haste=False)
        self.replay(game, load=True)

    def test_control_change_is_not_entry_and_foreign_entries_do_not_trigger(self):
        game = self.session(603070311)
        source = self.add(game.engine, self.source_name)
        bearer = self.add(game.engine, "Grizzly Bears", seat="B")
        blink = self.add(game.engine, "Cloudshift", seat="B", zone="hand")
        self.add(game.engine, "Plains", seat="B")
        steal = self.add(game.engine, "Mind Control", zone="hand")
        scenario.prepare_checkpoint(self, game, source, steal, mana={"C": 3, "U": 2})
        self.cast_for(game, "B", blink, [bearer.ref])
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        current = game.state.cards[bearer.object_id]
        self.assertEqual("B", current.controller)
        identity = current.logical_object_id
        self.cast_for(game, "A", steal, [current.ref])
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        current = game.state.cards[bearer.object_id]
        self.assertEqual(("A", identity), (current.controller, current.logical_object_id))
        self.assert_entrant(game, bearer, 2, 2, haste=False)
        self.replay(game, load=True)

    def test_reentry_gets_a_new_trigger_without_inheriting_the_first(self):
        game = self.session(603070312)
        source = self.add(game.engine, self.source_name)
        creature = self.add(game.engine, "Memnite", zone="hand")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        scenario.prepare_checkpoint(self, game, source, mana={"W": 1})
        self.cast_for(game, "A", creature)
        self.resolve_top(game)
        old, = game.state.stack
        current = game.state.cards[creature.object_id]
        identity = current.logical_object_id
        self.cast_for(game, "A", blink, [current.ref])
        self.resolve_top(game)
        self.assertNotEqual(identity, game.state.cards[creature.object_id].logical_object_id)
        self.assertEqual(2, len(game.state.stack))
        self.assertEqual(old.ref, game.state.stack[0].ref)
        self.resolve_top(game)
        self.assert_entrant(game, creature, 3, 1, haste=True)
        self.assertIsNone(self.resolve(game))
        self.assert_entrant(game, creature, 3, 1, haste=True)
        self.replay(game, load=True)

    def test_enchantment_can_trigger_for_its_own_creature_entry(self):
        game = self.session(603070313)
        source = self.add(game.engine, self.source_name, zone="hand")
        starfield = self.add(game.engine, "Starfield of Nyx")
        for index in range(3):
            self.add(game.engine, "Dueling Grounds", ref=f"grounds-{index}")
        scenario.prepare_checkpoint(self, game, source, starfield, mana={"C": 3, "R": 2})
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        self.assert_entrant(game, source, 5, 5, haste=False)
        trigger, = game.state.stack
        self.assertEqual(source.object_id, trigger.source_object_id)
        self.assertIsNone(self.resolve(game))
        self.assert_entrant(game, source, 7, 5, haste=True)
        self.replay(game, load=True)


class EntryAndDeathCharacteristicCompilerTests(unittest.TestCase):
    def test_entry_and_enchantment_death_require_closed_separate_printed_branches(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.entry_and_death_characteristics import (
            creature_entry_pump_effect, death_enchantment_return_effect,
        )
        from test_qualified_zone_event_queries import query_record

        text = ("Whenever another creature you control enters, it gets +2/+0 and gains haste until end of turn.\n"
                "When this creature dies, if it was a creature, return it to the battlefield under its owner's control. "
                "It's an enchantment.")

        def compile_text(text):
            return compile_oracle_card(replace(query_record(text), type_line="Enchantment Creature — Dog Glimmer"),
                                       capability_registry=load_default_capability_registry())

        def witness():
            ir = compile_text(text)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            pump, death = ir.faces[0].nodes
            self.assertEqual(("creature.enter", "creature.dies.self"), (pump.event, death.event))
            self.assertEqual(creature_entry_pump_effect(2), pump.effects[0])
            self.assertEqual(death_enchantment_return_effect(), death.effects[0])

        witness()
        with patch("quorune.compiler.event_card_return_templates.self_death_return_binding", return_value=None):
            with self.assertRaises(AssertionError):
                witness()
        for altered in (text.replace("was a creature", "was an artifact"),
                        text.replace("an enchantment", "an artifact"),
                        text.replace("another creature you control", "a target creature")):
            self.assertNotEqual("exact", compile_text(altered).status)
