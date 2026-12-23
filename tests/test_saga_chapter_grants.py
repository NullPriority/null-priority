from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from quorune.ability_fragments import GrantedActivatedAbilitySpec, ability_fragment_to_dict
from quorune.carddb import CardRecord
from quorune.effect_runtime.damage_life_and_turns import _apply_grant_ability_fragment
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, DEFAULT_CAPABILITY_REGISTRY, load_default_capability_registry
from quorune.rules.saga_chapter_grants import (
    SAGA_CHAPTER_GRANT_CAPABILITY,
    saga_chapter_grant_effect,
    saga_chapter_grant_runtime_dependencies,
)
from quorune.semantic_runtime.values import resolve_semantic_value


class SagaChapterGrantCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.capabilities = load_default_capability_registry()
        cls.record = CardRecord(
            oracle_id="00000000-0000-4000-8000-000006116001", name="Fixture Saga", mana_cost="{2}",
            mana_value=2, type_line="Enchantment — Saga", oracle_text='I — This Saga gains "{T}: Add {C}."',
            power=None, toughness=None, loyalty=None, defense=None, colors=(), color_identity=(), keywords=(),
            produced_mana=(), layout="normal", released_at="2026-01-01", legalities={"commander": "legal"},
            faces=(), raw={},
        )

    def compile(self, record):
        return compile_oracle_card(record, capability_registry=self.capabilities, capability_profile="commander_review")

    def test_exact_quoted_source_span_and_independent_mana_child(self):
        chapter, child = self.compile(self.record).faces[0].nodes
        self.assertEqual("saga.chapter.1", chapter.event)
        self.assertEqual("granted_mana_ability", child.kind)
        self.assertTrue(child.exact)
        self.assertEqual("{T}: Add {C}.", self.record.oracle_text[child.span.start:child.span.end])
        self.assertEqual("$source.zone_object", chapter.effects[0]["source"])
        self.assertIn(SAGA_CHAPTER_GRANT_CAPABILITY, chapter.capability_dependencies)
        self.assertEqual([{"C": 1}], chapter.effects[0]["fragment"]["value"]["fixed_mana_outputs"])

    def test_source_grant_route_omission_restores_material_residual(self):
        with patch("quorune.compiler.saga_chapter_grants.saga_chapter_grant", return_value=None):
            ir = self.compile(self.record)
        self.assertEqual("unresolved", ir.faces[0].nodes[0].event)
        self.assertEqual(("saga_chapter",), tuple(row.kind for row in ir.material_residuals))

    def test_missing_grant_capability_blocks_chapter_with_exact_child(self):
        raw = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] != SAGA_CHAPTER_GRANT_CAPABILITY]
        raw["aggregates"] = [
            {**row, "capabilities": [key for key in row["capabilities"] if key != SAGA_CHAPTER_GRANT_CAPABILITY]}
            for row in raw["aggregates"] if set(row["capabilities"]) != {SAGA_CHAPTER_GRANT_CAPABILITY}
        ]
        capabilities = CapabilityRegistry(raw)
        capabilities.mark_evidence_verified(self.capabilities.evidence_fingerprint)
        ir = compile_oracle_card(self.record, capability_registry=capabilities, capability_profile="commander_review")
        chapter, child = ir.faces[0].nodes
        self.assertFalse(chapter.exact)
        self.assertTrue(child.exact)
        self.assertIn(
            f"capability:missing:{SAGA_CHAPTER_GRANT_CAPABILITY}",
            ir.material_residuals[0].blockers,
        )

    def test_missing_source_and_outside_duration_do_not_lower(self):
        for record in (
            replace(self.record, type_line="Enchantment"),
            replace(self.record, oracle_text=self.record.oracle_text + " until end of turn."),
        ):
            with self.subTest(record=record):
                ir = self.compile(record)
                self.assertTrue(ir.material_residuals)
                self.assertFalse(any(node.effects for node in ir.faces[0].nodes))


class SagaChapterGrantTests(unittest.TestCase):
    def setUp(self):
        self.ability = ability_fragment_to_dict(GrantedActivatedAbilitySpec(
            ability_id="ability:granted:front:n2", semantic_key="fixture:ability:granted:front:n2",
            cost_text="{T}", effect_text="Add {C}.", tap_source=True, mana_ability=True,
            fixed_mana_outputs=((("C", 1),),),
        ))
        self.effect = saga_chapter_grant_effect(self.ability)
        self.source = SimpleNamespace(
            object_id="saga", logical_object_id="saga@1", ref="saga-ref",
            zone="battlefield", phased_out=False, controller="B", printed_name="Fixture Saga", annotations={},
        )
        self.item = SimpleNamespace(
            source_object_id=self.source.object_id, context={"source_logical_object_id": "saga@1"},
        )
        self.host = SimpleNamespace(
            state=SimpleNamespace(cards={self.source.object_id: self.source}),
            _resolve_object=Mock(return_value=self.source), _log=Mock(),
        )

    def resolve(self, effect):
        return _apply_grant_ability_fragment(
            self.host, effect, actor="A", operation="grant_ability_fragment", reason="chapter",
        )

    def test_chapter_grant_resolves_on_same_source_after_control_changes(self):
        effect = resolve_semantic_value(self.host, self.effect, self.item)
        effect["_runtime_source"] = {
            "object_id": self.source.object_id, "logical_object_id": self.source.logical_object_id,
            "card_ref": self.source.ref, "stack_ref": "chapter-stack",
        }
        self.resolve(effect)
        self.host._resolve_object.assert_called_once_with("A", "saga-ref", zones={"battlefield"})
        self.assertEqual([self.ability], self.source.annotations["granted_ability_fragments"])
        self.assertEqual("B", self.source.controller)

    def test_departed_or_phased_source_does_not_receive_grant(self):
        for attributes in (
            {"logical_object_id": "saga@2", "zone": "battlefield", "phased_out": False},
            {"logical_object_id": "saga@1", "zone": "graveyard", "phased_out": False},
            {"logical_object_id": "saga@1", "zone": "battlefield", "phased_out": True},
        ):
            with self.subTest(**attributes):
                vars(self.source).update(attributes)
                resolved = resolve_semantic_value(self.host, self.effect, self.item)
                self.assertIsNone(resolved["source"])
                self.assertIsNone(self.resolve(resolved))
                self.assertEqual({}, self.source.annotations)
        self.host._resolve_object.assert_not_called()
        self.host._log.assert_not_called()

    def test_malformed_grant_is_rejected_even_if_source_departed(self):
        with self.assertRaises(GameRuleError):
            self.resolve({**self.effect, "source": None, "fragment": {"kind": "invalid", "value": {}}})
        self.assertEqual({}, self.source.annotations)
        self.host._log.assert_not_called()

    def test_new_capability_requires_an_original_untargeted_chapter(self):
        fields = dict(effects=(self.effect,), event="saga.chapter.1", active_zone="battlefield",
                      target_schema=None, cost_schema=None, handlers=(), event_condition=None)
        self.assertIn(SAGA_CHAPTER_GRANT_CAPABILITY, saga_chapter_grant_runtime_dependencies(SimpleNamespace(**fields)))
        contradictory = (
            {"event": "resolve"},
            {"target_schema": {"zones": ["battlefield"]}},
            {"effects": ({**self.effect, "source": "$source"},)},
            {"effects": ({"op": "sequence", "effects": [self.effect]},)},
        )
        for change in contradictory:
            with self.subTest(change=change), self.assertRaises(ValueError):
                saga_chapter_grant_runtime_dependencies(SimpleNamespace(**{**fields, **change}))

    def test_legacy_opcode_preserves_its_existing_behavior(self):
        legacy = {"op": "grant_ability_fragment", "source": "saga-ref", "fragment": self.ability}
        self.resolve(legacy)
        self.host._resolve_object.assert_called_once_with("A", "saga-ref", zones={"battlefield"}, controlled_only=True)
        self.assertEqual([self.ability], self.source.annotations["granted_ability_fragments"])


from inherited_composition_fixture import InheritedNativeFixture


class CreatureSagaCombatLossGrantTests(InheritedNativeFixture, unittest.TestCase):
    SAGA = 'Lanternbound Chronicle'
    LORE = 'Raise the Lantern'
    BOUNCE = 'Reopen the Account'
    WALKER = 'Orrel, Wicks Keeper'
    CHAPTER = ('II — Lantern Verdict — This creature gains "Whenever this creature deals combat damage '
               'to a player, that player loses the game."')
    TEXT = ('Haste\n{0}: This creature deals 1 damage to any target.\nI — You gain 1 life.\n'
            + CHAPTER + '\nIII — Draw a card.')

    @classmethod
    def setUpClass(cls):
        from common import ROOT
        from pathlib import Path
        import tempfile
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())

        def row(index,name,kind,text,**extra):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{995253+index:012d}',
                    'name':name,'type_line':kind,'oracle_text':text,'mana_cost':'{W}','cmc':1,
                    'colors':['W'],'color_identity':['W'],'power':None,'toughness':None,'keywords':[],**extra}

        rows = [row(0,cls.SAGA,'Enchantment Creature — Saga Scout',cls.TEXT,power='2',toughness='3',keywords=['Haste']),
                row(1,cls.LORE,'Instant','Put a lore counter on target permanent.'),
                row(2,cls.BOUNCE,'Instant',"Return target creature to its owner's hand."),
                row(3,cls.WALKER,'Legendary Planeswalker — Orrel','',loyalty='5')]
        fixture = folder/'original-creature-saga-combat-grant.json'
        fixture.write_text(json.dumps({**base,'cards':[*base['cards'][:2],*rows],'rulings':[]}),encoding='utf-8')
        path = folder/'original-creature-saga-combat-grant.sqlite3'
        build_fixture_database([fixture],path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = 'Generic Bound Commander'
        cls.deck = DeckDefinition('Independent same-incarnation Saga combat grant',
                                  [DeckEntry(commander,1,'commander'),DeckEntry('Generic Bound Plains',30)],[commander])

    def test_combat_grant_has_independent_child_and_keeps_v2_activation_shape(self):
        from quorune.rules.saga_chapter_grants import SAGA_CHAPTER_COMBAT_LOSS_GRANT_VERSION

        record = self.db.lookup(self.SAGA,fuzzy=False)
        options = {'capability_registry':self.registry,'capability_profile':'commander_review'}
        report = compile_oracle_card(record,**options)
        self.assertEqual('exact',report.status,report.material_residuals)
        chapter, = [node for node in report.faces[0].nodes if node.event=='saga.chapter.2']
        child, = [node for node in report.faces[0].nodes if node.kind=='granted_triggered_ability']
        self.assertEqual(SAGA_CHAPTER_COMBAT_LOSS_GRANT_VERSION,chapter.effects[0]['schema_version'])
        self.assertEqual('damage.dealt.self',child.event)
        self.assertEqual(({'op':'lose_game','player':'$context.target'},),child.effects)
        self.assertIsNone(child.target_schema)
        self.assertEqual(child.text,record.oracle_text[child.span.start:child.span.end])
        for text in (self.TEXT.replace('deals combat damage','deals damage'),self.TEXT.replace('a player','a planeswalker')):
            with self.subTest(text=text):
                changed = compile_oracle_card(replace(record,oracle_text=text),**options)
                self.assertNotEqual('exact',changed.status)
        with patch('quorune.compiler.saga_chapter_grants.native_saga_grant_quote',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(record,**options).status)

    def _grant_case(self, case):
        game = self.session(935253)
        source = self.add(game.engine,self.SAGA,zone='hand',ref='creature-saga-grant-source')
        lore = self.add(game.engine,self.LORE,zone='hand',ref='cross-the-second-chapter')
        bounce = self.add(game.engine,self.BOUNCE,zone='hand',ref='old-chapter-incarnation-bounce')
        walker = self.add(game.engine,self.WALKER,seat='B',ref='combat-grant-other-target-kind')
        walker.counters['loyalty'] = 5
        for card in (source,lore,bounce):
            self.assert_closed(game,card)
        scenario.prepare_checkpoint(self, game, mana={'W':4})
        self.cast(game,'A',source)
        self.assertIsNone(self.resolve(game))
        original = game.state.cards[source.object_id].logical_object_id
        self.cast(game,'A',lore,[source.ref])
        self.assertIsNone(self.resolve(game))
        now = game.state.cards[source.object_id]
        self.assertEqual(2,now.counters['lore'])
        self.assertEqual(1,len(now.annotations.get('granted_ability_fragments',())))
        if case=='reentered':
            self.cast(game,'A',bounce,[source.ref])
            self.assertIsNone(self.resolve(game))
            self.cast(game,'A',game.state.cards[source.object_id])
            self.assertIsNone(self.resolve(game))
            current = game.state.cards[source.object_id]
            self.assertNotEqual(original,current.logical_object_id)
            self.assertFalse(current.annotations.get('granted_ability_fragments'))
        else:
            self.priority(game,'A')
            packet = game.packet('pilot:A',full=True)
            action, = [row for row in packet['decision']['ctx']['legal']['actions'] if row['id'].startswith(f'activate:{source.ref}:')]
            dealt = game.act('pilot:A',{'action_id':action['id'],'targets':['B'],'pay':'auto'})
            self.assertTrue(dealt.ok,dealt.summary)
            self.assertIsNone(self.resolve(game))
            self.assertIn('B',game.engine.active_seats)
        game = self.replay(game,load=True)
        self.attack(game,[(source,walker.ref if case=='walker' else 'B')])
        self.until(game,lambda s:s.state.step=='end_combat' or any(item.context.get('event')=='damage.dealt' for item in s.state.stack))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(case!='player','B' in game.engine.active_seats)
        if case=='walker':
            self.assertEqual(3,game.state.cards[walker.object_id].counters['loyalty'])
        self.replay(game,load=True)

    def test_only_actual_combat_player_damage_from_the_original_granted_incarnation_causes_loss(self):
        for case in ('player','walker','reentered'):
            with self.subTest(case=case):
                self._grant_case(case)


class SagaLoreRewardNativeTests(InheritedNativeFixture, unittest.TestCase):
    ATTACKER = "Aelis, Keeper of the Bells"
    SAGA = "The Bells of Hallowgate"
    OTHER = "Gatelight Brazier"
    RESPONSE = "Reopen the Drawbridge"
    MATERIAL = (
        "Whenever Aelis attacks, you may remove a lore counter from each of any number of Sagas you control. "
        "Put a +1/+1 counter on Aelis for each lore counter removed this way."
    )

    @classmethod
    def setUpClass(cls):
        from common import ROOT
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        commander = "Generic Bound Commander"
        plains = "Generic Bound Plains"
        cards = [row for row in base["cards"] if row["name"] in {commander, plains}]

        def row(index, name, kind, text, stats=(None, None)):
            return {**base["cards"][0], "oracle_id": f"00000000-0000-4000-8000-{924200 + index:012d}",
                    "name": name, "type_line": kind, "oracle_text": text, "mana_cost": "{W}", "cmc": 1,
                    "colors": ["W"], "color_identity": ["W"], "power": stats[0], "toughness": stats[1],
                    "keywords": []}

        cards.extend((
            row(0, cls.ATTACKER, "Legendary Creature — Scout", cls.MATERIAL, ("2", "3")),
            row(1, cls.SAGA, "Enchantment — Saga", "I — You gain 1 life.\nII — Draw a card.\nIII — Draw a card."),
            row(2, cls.OTHER, "Artifact", ""),
            row(3, cls.RESPONSE, "Instant", "Return target creature to its owner's hand."),
        ))
        document = folder / "original-saga-lore-attack-counters.json"
        document.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf-8")
        path = folder / "original-saga-lore-attack-counters.sqlite3"
        build_fixture_database([document], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Independent Saga reward", [
            DeckEntry(commander, 1, "commander"), DeckEntry(plains, 30),
        ], [commander])

    def test_exact_lore_reward_recognizes_only_original_attack_and_its_committed_quantity(self):
        from _quorune_rules_native import native_saga_lore_reward_count
        from quorune.rules.saga_lore_reward import CAPABILITY, saga_lore_reward_choice

        card = self.db.lookup(self.ATTACKER, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        report = compile_oracle_card(card, **options)
        self.assertEqual("exact", report.status, report.material_residuals)
        node, = report.faces[0].nodes
        self.assertEqual("creature.attacks", node.event)
        self.assertIsNone(node.target_schema)
        self.assertEqual(saga_lore_reward_choice(), node.effects[0])
        self.assertIn(CAPABILITY, node.capability_dependencies)
        with patch("quorune.compiler.saga_lore_reward.native_saga_lore_reward_text", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
        self.assertEqual(1, native_saga_lore_reward_count([1, 0], True))
        self.assertEqual(0, native_saga_lore_reward_count([1, 1], False))
        with self.assertRaisesRegex(ValueError, "no more than one"):
            native_saga_lore_reward_count([2], True)

    def test_only_selected_controlled_sagas_commit_and_source_departure_replays(self):
        from quorune.record import authoritative_state_hash

        for index, (select, departure, expected) in enumerate((
            (True, False, 2), (False, False, 0), (True, True, 0),
        )):
            with self.subTest(select=select, departure=departure):
                game = self.session(992420 + index)
                attacker = self.add(game.engine, self.ATTACKER, ref="original-lore-consumer")
                first = self.add(game.engine, self.SAGA, ref="real-saga-first")
                second = self.add(game.engine, self.SAGA, ref="real-saga-second")
                empty = self.add(game.engine, self.SAGA, ref="no-lore-saga")
                foreign = self.add(game.engine, self.SAGA, seat="B", ref="foreign-lore-saga")
                wrong = self.add(game.engine, self.OTHER, ref="non-saga-lore-object")
                bounce = self.add(game.engine, self.RESPONSE, seat="B", zone="hand", ref="leave-original-source")
                self.add(game.engine, "Generic Bound Plains", seat="B", ref="white-mana-for-response")
                for saga in (first, second, foreign, wrong):
                    saga.counters["lore"] = 2
                for card in (attacker, first, bounce):
                    self.assert_closed(game, card)
                scenario.prepare_checkpoint(self, game)
                self.attack(game, [(attacker, "B")])
                if departure:
                    self.cast(game, "B", bounce, [attacker.ref])
                    self.resolve_top(game)
                decision = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                game = self.replay(game, load=True)
                offer, = game.packet("pilot:A", full=True)["decision"]["legal_actions"]
                offered = offer["choice_schema"]
                self.assertEqual({first.ref, second.ref}, set(offered["legal_refs"]))
                self.assertTrue(all(card.ref not in offered["legal_refs"] for card in (foreign, wrong, empty)))
                before = authoritative_state_hash(game.state)
                command = {"action_id": "choose", "objects": [first.ref, second.ref] if select else []}
                self.assertFalse(game.act("pilot:B", command).ok)
                self.assertFalse(game.act("pilot:A", {**command, "objects": [first.ref, first.ref]}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(expected, game.state.cards[attacker.object_id].counters.get("+1/+1", 0))
                self.assertEqual((1, 1) if select else (2, 2),
                                 tuple(game.state.cards[card.object_id].counters["lore"] for card in (first, second)))
                self.assertEqual(2, game.state.cards[foreign.object_id].counters["lore"])
                self.assertEqual(2, game.state.cards[wrong.object_id].counters["lore"])
                self.replay(game, load=True)
