"""Per-caster matching spell ordinals survive later casts and observer changes."""
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
from dataclasses import replace
import json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from common import ROOT
from test_qualified_zone_event_queries import query_record
import test_qualified_public_history as native
import scenario_protocol_fixture as scenario
from fixture_db_support import write_fixture_card_subset
from inherited_composition_fixture import InheritedNativeFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from test_controller_creature_keyword_absence import register_card
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.model import TurnHistory,TurnHistoryEvent
from quorune.public_history_query_model import PublicHistoryQuerySpec
from quorune.spell_history_ordinal_model import QualifiedSpellOrdinalSpec,qualified_spell_ordinal_dependencies,QUALIFIED_SPELL_ORDINAL_CAPABILITY as CAPABILITY
from quorune.rules.spell_history_ordinals import qualified_spell_cast_number
from quorune.compiler.spell_cast_predicates import fixed_spell_cast_binding_spec
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from native_database_fixture import finish_native_database, native_database_teardown


class QualifiedSpellOrdinalCompilerTests(unittest.TestCase):
    def scene(self):
        history=TurnHistory(turn_sequence=3,spell_origin_history_version=1,events=[
            TurnHistoryEvent('spell_cast',actor='A',object_incarnation='creature@1',types=('creature',),origin='hand'),
            TurnHistoryEvent('spell_cast',actor='B',object_incarnation='foreign@1',types=('enchantment',),origin='hand'),
            TurnHistoryEvent('spell_cast',actor='A',object_incarnation='first@1',types=('artifact','enchantment'),origin='hand'),
            TurnHistoryEvent('spell_cast',actor='A',object_incarnation='later@1',types=('enchantment',),origin='hand')])
        state=SimpleNamespace(turn_history=history,turn_sequence=3,players={s:SimpleNamespace(in_game=True) for s in 'ABCD'},cards={})
        context={'controller':'A','logical_object_id':'first@1','types':['artifact','enchantment']}
        spec=QualifiedSpellOrdinalSpec(PublicHistoryQuerySpec('spell_cast',types_any=('artifact','enchantment')),1)
        return state,context,spec

    def test_closed_ordinal_codec_and_existing_unqualified_spell_predicates(self):
        state,context,spec=self.scene();self.assertEqual(spec,QualifiedSpellOrdinalSpec.from_condition(spec.to_condition()))
        for change in ({'value':True},{'value':0},{'value':11},{'schema_version':True},{'op':'gte'},{'extra':1}):
            with self.assertRaises(ValueError):QualifiedSpellOrdinalSpec.from_condition({**spec.to_condition(),**change})
        for text,number in (('first',1),('second',2),('third',3),('fourth',4)):
            parsed=fixed_spell_cast_binding_spec('Whenever you cast your '+text+' spell each turn, draw a card.')
            self.assertEqual(number,parsed.subject.caster_spell_number);self.assertIsNone(parsed.subject.qualified_spell_number)
            self.assertNotIn(CAPABILITY,qualified_spell_ordinal_dependencies(parsed.subject.event_condition))
        for text in ('Whenever you cast your first blue spell each turn, draw a card.',
                'Whenever an opponent casts their first instant spell from your graveyard each turn, draw a card.'):
            self.assertIsNone(fixed_spell_cast_binding_spec(text))
        x_ordinal=fixed_spell_cast_binding_spec(
            'Whenever you cast your first spell with {X} in its mana cost each turn, draw a card.')
        self.assertEqual(1,x_ordinal.subject.x_cost_spell_number)

    def test_ordinal_is_matching_prefix_per_caster_not_whole_turn_or_current_objects(self):
        state,context,spec=self.scene();before=state.turn_history.to_dict()
        self.assertEqual(1,qualified_spell_cast_number(state,spec.to_condition(),context))
        self.assertEqual(2,qualified_spell_cast_number(state,spec.to_condition(),{**context,'logical_object_id':'later@1','types':['enchantment']}))
        self.assertEqual(1,qualified_spell_cast_number(state,spec.to_condition(),{**context,'controller':'B','logical_object_id':'foreign@1','types':['enchantment']}))
        self.assertEqual(0,qualified_spell_cast_number(state,spec.to_condition(),{**context,'logical_object_id':'creature@1','types':['creature']}))
        self.assertEqual(before,state.turn_history.to_dict())

    def test_multicolored_ordinal_uses_the_committed_color_prefix_for_each_caster(self):
        spec = QualifiedSpellOrdinalSpec(PublicHistoryQuerySpec('spell_cast'), 1, schema_version=2, minimum_colors=2)
        condition = spec.to_condition()
        self.assertEqual(spec, QualifiedSpellOrdinalSpec.from_condition(condition))
        for malformed in ({**condition, 'schema_version': 1}, {**condition, 'minimum_colors': 1},
                          {key: val for key, val in condition.items() if key != 'minimum_colors'}):
            with self.assertRaises(ValueError):
                QualifiedSpellOrdinalSpec.from_condition(malformed)
        casts = [
            TurnHistoryEvent('spell_cast', actor='A', object_incarnation='mono@1', types=('instant',), spell_colors=('B',)),
            TurnHistoryEvent('spell_cast', actor='B', object_incarnation='foreign@1', types=('instant',), spell_colors=('B', 'R')),
            TurnHistoryEvent('spell_cast', actor='A', object_incarnation='first@1', types=('instant',), spell_colors=('B', 'R')),
            TurnHistoryEvent('spell_cast', actor='A', object_incarnation='second@1', types=('instant',), spell_colors=('U', 'R')),
        ]
        history = TurnHistory(turn_sequence=3, spell_color_history_version=1, events=casts)
        state = SimpleNamespace(turn_history=history, turn_sequence=3, players={s: object() for s in 'ABCD'})
        def ordinal(caster, reference, colors):
            return qualified_spell_cast_number(state, condition, {
                'controller': caster, 'logical_object_id': reference, 'colors': colors,
            })
        self.assertEqual(0, ordinal('A', 'mono@1', ('B',)))
        self.assertEqual(1, ordinal('A', 'first@1', ('B', 'R')))
        self.assertEqual(2, ordinal('A', 'second@1', ('U', 'R')))
        self.assertEqual(1, ordinal('B', 'foreign@1', ('B', 'R')))
        with self.assertRaises(ValueError):
            ordinal('A', 'first@1', ('U', 'R'))
        state.turn_history.events[0] = replace(casts[0], spell_colors=None)
        with self.assertRaises(ValueError):
            ordinal('A', 'first@1', ('B', 'R'))

    def test_missing_stale_ambiguous_and_unsealed_history_is_unavailable(self):
        state,context,spec=self.scene()
        for history in (None,TurnHistory(turn_sequence=2)):
            with self.assertRaises(ValueError):qualified_spell_cast_number(replace_state(state,history),spec.to_condition(),context)
        for changed in ({'logical_object_id':'missing@1'},{'types':['creature']},{'controller':'unknown'}):
            with self.assertRaises(ValueError):qualified_spell_cast_number(state,spec.to_condition(),{**context,**changed})
        state.turn_history.events.append(state.turn_history.events[2])
        with self.assertRaises(ValueError):qualified_spell_cast_number(state,spec.to_condition(),context)

    def test_origin_filter_uses_recorded_cast_zones_and_prefix_before_later_casts(self):
        state,context,_=self.scene();query=PublicHistoryQuerySpec('spell_cast',types_all=('enchantment',),schema_version=2,origin='graveyard')
        spec=QualifiedSpellOrdinalSpec(query,1)
        state.turn_history.events[2]=replace(state.turn_history.events[2],origin='graveyard')
        self.assertEqual(1,qualified_spell_cast_number(state,spec.to_condition(),context))
        state.turn_history.spell_origin_history_version=None
        with self.assertRaises(ValueError):qualified_spell_cast_number(state,spec.to_condition(),context)

    def test_whole_turn_count_and_unfiltered_caster_number_mutants_are_killed(self):
        import quorune.rules.spell_history_ordinals as owner
        state,context,spec=self.scene()
        def witness():self.assertEqual(1,owner.qualified_spell_cast_number(state,spec.to_condition(),context))
        witness()
        for wrong in (2,3):
            with patch.object(owner,'qualified_spell_cast_number',return_value=wrong),self.assertRaises(AssertionError):witness()

    def test_qualified_grammar_composes_with_results_and_verifies_withdrawal(self):
        from capability_evidence_support import build_verified_capability_registry
        registry=load_default_capability_registry()
        for subject in ('you cast your first enchantment spell','an opponent casts their first noncreature spell',
                'a player casts their second artifact spell','you cast your first instant or sorcery spell from your graveyard'):
            text='Whenever '+subject+' each turn, draw a card.'
            ir=compile_oracle_card(query_record(text),capability_registry=registry)
            self.assertEqual('exact',ir.status,ir.material_residuals);self.assertIn(CAPABILITY,ir.faces[0].nodes[0].capability_dependencies)
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json');next(r for r in raw['capabilities'] if r['id']==CAPABILITY).update(status='blocked',blockers=['matching ordinal owner withdrawn'])
        changed = build_verified_capability_registry(raw)
        self.assertNotEqual('exact',compile_oracle_card(query_record('Whenever you cast your first enchantment spell each turn, draw a card.'),capability_registry=changed).status)
        self.assertEqual('exact',compile_oracle_card(query_record('Whenever you cast your first spell each turn, draw a card.'),capability_registry=changed).status)


def replace_state(state,history):return SimpleNamespace(**{**vars(state),'turn_history':history})


class QualifiedSpellOrdinalNativeTests(unittest.TestCase):
    register_fixture_cards_on_add=True
    session=native.QualifiedPublicHistoryNativeTests.session
    add=native.QualifiedPublicHistoryNativeTests.add
    prepare=native.QualifiedPublicHistoryNativeTests.prepare
    cast=native.QualifiedPublicHistoryNativeTests.cast
    cast_for=native.QualifiedPublicHistoryNativeTests.cast_for
    action=native.QualifiedPublicHistoryNativeTests.action
    priority=native.QualifiedPublicHistoryNativeTests.priority
    checkpoint=native.QualifiedPublicHistoryNativeTests.checkpoint
    resolve=native.QualifiedPublicHistoryNativeTests.resolve
    replay=native.QualifiedPublicHistoryNativeTests.replay
    assert_closed=native.QualifiedPublicHistoryNativeTests.assert_closed
    until=native.QualifiedPublicHistoryNativeTests.until

    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'qualified-spell-ordinals.sqlite3'
        from fixture_db_support import write_fixture_card_subset

        fixtures = ROOT / 'tests/fixtures'
        folder = Path(cls.temporary.name)
        build_fixture_database([
            fixtures / 'bound-effect-program-cards.json',
            fixtures / 'qualified-spell-ordinal-cards.json',
            write_fixture_card_subset(fixtures, folder, "cast-mana-value-source-growth-cards.json", {"Walking Ballista"}),
            write_fixture_card_subset(fixtures, folder, "announced-target-cardinality-cards.json", {"Generic Flexible Grid", "Counterspell"}),
            write_fixture_card_subset(fixtures, folder, "awaken-cards.json", {"Cloudshift", "Goblin Electromancer", "Reverberate", "Giant Growth"}),
            write_fixture_card_subset(fixtures, folder, "creature-subtype-set-results-cards.json", {"Word of Seizing"}),
            write_fixture_card_subset(fixtures, folder, "chosen-counter-removal-cards.json", {"Vampire Hexmage"}),
            write_fixture_card_subset(fixtures, folder, "ability-label-composition-cards.json", {"Island"}),
        ], path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Spell ordinals',[DeckEntry('Isamaru, Hound of Konda',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Isamaru, Hound of Konda'])

    tearDownClass = native_database_teardown()

    def _cast_announced_x(self, game, seat, spell, amount, targets=(), *, reserve=None):
        self.priority(game, seat)
        action = self.action(game, seat, spell)
        command = {"action_id": action["id"], "pay": "auto", "x": amount, "targets": list(targets),
                   "reserve": reserve or {}}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, {**command, "x": True}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)
        item, = (row for row in game.state.stack if row.kind == "spell" and row.card_object_id == spell.object_id)
        self.assertEqual(amount, item.x_value)
        return item

    def _assert_first_x(self, game, source, expected):
        items = [item for item in game.state.stack if item.source_object_id == source.object_id
                 and item.kind == "triggered_ability"]
        if expected is None:
            self.assertEqual([], items)
            return
        trigger, = items
        self.assertEqual([], list(trigger.targets))
        self.assertEqual(source.logical_object_id, trigger.context["source_logical_object_id"])
        self.assertEqual(expected, trigger.context["committed_cast_spell_x_value"])

    def test_first_x_spell_counters(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec

        game = self.session(603634150)
        source = self.add(game.engine, "Nev, the Practical Dean")
        source.acquired_control_turn_count = -1
        ally = self.add(game.engine, "Grizzly Bears", ref="charged-ally")
        enemy = self.add(game.engine, "Grizzly Bears", seat="B", ref="charged-foe")
        ally.counters["charge"] = enemy.counters["charge"] = 1
        remover = self.add(game.engine, "Vampire Hexmage")
        spell = self.add(game.engine, "Walking Ballista", zone="hand")
        answer = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        self.assert_closed(game, source)
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
        self.assertEqual(2, len(programs))
        trigger, = (p for p in programs if p.event == "spell.cast")
        self.assertFalse(trigger.requires_arbiter)
        self.assertIsNone(trigger.target_schema)
        self.assertEqual([{
            "op": "place_counters", "source": "$source", "card": "$source.zone_object",
            "counter": "+1/+1", "amount": ScalarEffectAmountSpec(ScalarAmountOrigin.CAST_SPELL_X_VALUE).to_dict(),
        }], trigger.effects)
        ordinal = "trigger.event.first_x_cost_spell_cast"
        scalar = "quantity_expression.scalar_effect_amount"
        self.assertTrue({ordinal, scalar, "trigger.event.normalized_spell_cast",
                         "counter.producer.fixed_effect", "counter.producer.fixed_public_source_event"}
                        <= set(trigger.capability_dependencies))
        for removed in (ordinal, scalar):
            with self.subTest(withdraw=removed):
                deps = [d for d in trigger.capability_dependencies if d != removed]
                altered = replace(trigger, capability_dependencies=deps,
                                  capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
                denied = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile="commander_review")
                self.assertFalse(denied["strict"], denied)
                self.assertIn("capability:undeclared_runtime_dependency:" + removed, denied["blockers"])
        from capability_evidence_support import build_verified_capability_registry

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in raw["capabilities"] if row["id"] == ordinal).update(
            status="blocked", blockers=["committed X ordinal withdrawn"],
        )
        withdrawn = build_verified_capability_registry(raw)
        record = self.db.lookup(source.printed_name)
        self.assertNotEqual("exact", compile_oracle_card(
            record, capability_registry=withdrawn, capability_profile="commander_review",
        ).status)
        with patch("quorune.compiler.scalar_effect_amounts._first_x_source_counters", return_value=None) as omitted:
            missing = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
            self.assertTrue(omitted.called)
            self.assertNotEqual("exact", missing.status)
        restored = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", restored.status, restored.material_residuals)
        self.assertTrue(bind_semantic_program_runtime(trigger, capability_registry=self.registry,
                                                     profile="commander_review")["strict"])
        self.prepare(game, mana={"C": 6})
        game.state.players["B"].mana_pool["U"] = 2
        self.checkpoint(game)
        self.assertIn("trample", game.engine._combat_keywords(ally))
        self.assertNotIn("trample", game.engine._combat_keywords(enemy))
        self.assertNotIn("trample", game.engine._combat_keywords(source))
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation, = (a for a in actions if a["id"].startswith("activate:" + remover.ref + ":"))
        result = game.act("pilot:A", {"action_id": activation["id"], "targets": [ally.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[ally.object_id].counters)
        self.assertNotIn("trample", game.engine._combat_keywords(game.state.cards[ally.object_id]))
        cast = self._cast_announced_x(game, "A", spell, 3)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self._assert_first_x(game, source, 3)
        self.cast_for(game, "B", answer, [cast.ref])
        self.until(game, lambda s: s.state.cards[spell.object_id].zone == "graveyard")
        self._assert_first_x(game, source, 3)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source.object_id]
        self.assertEqual(3, current.counters.get("+1/+1"))
        self.assertIn("trample", game.engine._combat_keywords(current))
        self.assertFalse(any(c.is_token for c in game.state.cards.values() if c.zone == "battlefield"))
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.attackers")
        attacked = game.act("pilot:A", {"action_id": "attack", "attackers": {current.ref: "B"}})
        self.assertTrue(attacked.ok, attacked.summary)
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        blocked = game.act("pilot:B", {"action_id": "block", "blocks": {enemy.ref: current.ref}})
        self.assertTrue(blocked.ok, blocked.summary)
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.damage")
        life = game.state.players["B"].life
        assignment = {"action_id": "assign_damage", "assignments": [
            {"source": current.ref, "target": enemy.ref, "amount": 2},
            {"source": current.ref, "target": "B", "amount": 3},
        ]}
        dealt = game.act("pilot:A", assignment)
        self.assertTrue(dealt.ok, dealt.summary)
        self.until(game, lambda s: s.state.phase == "postcombat_main")
        self.assertEqual(life - 3, game.state.players["B"].life)
        self.assertEqual("graveyard", game.state.cards[enemy.object_id].zone)
        self.replay(game, load=True)

    def test_first_x_spell_counters_boundary_and_replay(self):
        for index, case in enumerate(("reduced and doubled", "blink", "control changes", "zero then second")):
            with self.subTest(case=case):
                game = self.session(603634160 + index)
                source = self.add(game.engine, "Nev, the Practical Dean")
                original = source.logical_object_id
                spell = self.add(game.engine, "Generic Flexible Grid", zone="hand")
                private = self.add(game.engine, "Unsummon", seat="D", zone="hand")
                mana = {"U": 1, "C": 3}
                if case == "reduced and doubled":
                    self.add(game.engine, "Goblin Electromancer")
                    self.add(game.engine, "Generic Bound Counter Doubler")
                    mana["C"] = 2
                elif case == "blink":
                    response = self.add(game.engine, "Cloudshift", zone="hand")
                    mana["W"] = 1
                elif case == "control changes":
                    response = self.add(game.engine, "Word of Seizing", seat="B", zone="hand")
                    game.state.players["B"].mana_pool.update({"R": 2, "C": 3})
                else:
                    second = self.add(game.engine, "Walking Ballista", zone="hand")
                    mana["C"] = 6
                self.prepare(game, mana=mana)
                self.checkpoint(game)
                x = 0 if case == "zero then second" else 3
                self._cast_announced_x(game, "A", spell, x, reserve={"W": 1} if case == "blink" else {})
                self._assert_first_x(game, source, x)
                if case == "reduced and doubled":
                    self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                elif case == "blink":
                    self.cast_for(game, "A", response, [source.ref])
                elif case == "control changes":
                    self.cast_for(game, "B", response, [source.ref])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                current = game.state.cards[source.object_id]
                self.assertEqual("battlefield", current.zone)
                self.assertEqual(case != "blink", original == current.logical_object_id)
                self.assertEqual("B" if case == "control changes" else "A", current.controller)
                self.assertEqual("A", current.owner)
                expected = {"reduced and doubled": 6, "control changes": 3}.get(case, 0)
                self.assertEqual(expected, current.counters.get("+1/+1", 0))
                if case == "zero then second":
                    self._cast_announced_x(game, "A", second, 3)
                    self._assert_first_x(game, current, None)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(0, game.state.cards[source.object_id].counters.get("+1/+1", 0))
                for seat in "ABC":
                    self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
                self.replay(game, load=True)

        with self.subTest(case="countered before entry"):
            game = self.session(603634170)
            first = self.add(game.engine, "Generic Flexible Grid", zone="hand", ref="early-x")
            source = self.add(game.engine, "Nev, the Practical Dean", zone="hand")
            second = self.add(game.engine, "Walking Ballista", zone="hand")
            answer = self.add(game.engine, "Counterspell", seat="B", zone="hand")
            self.prepare(game, mana={"U": 1, "C": 5, "G": 1})
            game.state.players["B"].mana_pool["U"] = 2
            self.checkpoint(game)
            early = self._cast_announced_x(game, "A", first, 1, reserve={"C": 4, "G": 1})
            self._assert_first_x(game, source, None)
            self.cast_for(game, "B", answer, [early.ref])
            self.assertIsNone(self.resolve(game))
            self.assertEqual("graveyard", game.state.cards[first.object_id].zone)
            self.cast_for(game, "A", source, reserve={"C": 2})
            self.assertIsNone(self.resolve(game))
            self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
            self._cast_announced_x(game, "A", second, 1)
            self._assert_first_x(game, source, None)
            self.assertIsNone(self.resolve(game))
            self.assertFalse(game.state.cards[source.object_id].counters)
            self.replay(game, load=True)

        with self.subTest(case="copy and independent casters across turns"):
            game = self.session(603634171)
            source = self.add(game.engine, "Nev, the Practical Dean", ref="own-nev")
            other = self.add(game.engine, "Nev, the Practical Dean", seat="B", ref="opposing-nev")
            foreign = self.add(game.engine, "Generic Flexible Grid", seat="B", zone="hand", ref="opposing-grid")
            copy = self.add(game.engine, "Reverberate", zone="hand")
            first = self.add(game.engine, "Generic Flexible Grid", zone="hand", ref="own-grid")
            later = self.add(game.engine, "Generic Flexible Grid", zone="hand", ref="next-grid")
            self.add(game.engine, "Island")
            self.add(game.engine, "Generic Bound Plains")
            self.prepare(game, mana={"R": 2, "U": 1, "C": 1})
            game.state.players["B"].mana_pool.update({"U": 1, "C": 1})
            self.checkpoint(game)
            cast = self._cast_announced_x(game, "B", foreign, 1, [other.ref])
            self._assert_first_x(game, other, 1)
            self._assert_first_x(game, source, None)
            self.cast_for(game, "A", copy, [cast.ref], reserve={"U": 1, "C": 1})
            self.until(game, lambda s: s.state.pending_decision.kind == "semantic.choice")
            answer = game.act("pilot:A", {"action_id": "choose", "targets": [other.ref]})
            self.assertTrue(answer.ok, answer.summary)
            copied, = (i for i in game.state.stack if i.kind == "spell_copy")
            self.assertEqual(("A", 1), (copied.controller, copied.x_value))
            self._assert_first_x(game, source, None)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(1, game.state.cards[other.object_id].counters.get("+1/+1"))
            self._cast_announced_x(game, "A", first, 1)
            self._assert_first_x(game, source, 1)
            self._assert_first_x(game, other, None)
            self.assertIsNone(self.resolve(game))
            self.until(game, lambda s: s.state.active_player == "B" and s.state.phase == "precombat_main")
            self._cast_announced_x(game, "A", later, 1)
            self._assert_first_x(game, source, 1)
            game = self.replay(game, load=True)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(2, game.state.cards[source.object_id].counters.get("+1/+1"))
            self.assertEqual(1, game.state.cards[other.object_id].counters.get("+1/+1"))
            self.replay(game, load=True)

    def test_zenith_chronicler_draws_for_each_noncasting_player_on_each_casters_first_multicolor_cast(self):
        session = self.session(603634020)
        chronicle = self.add(session.engine, 'Zenith Chronicler')
        victims = [self.add(session.engine, 'Grizzly Bears', ref=f'zenith-victim-{index}') for index in range(4)]
        first = self.add(session.engine, 'Murder', seat='B', zone='hand')
        responses = [self.add(session.engine, 'Terminate', seat=seat, zone='hand', ref=f'zenith-color-cast-{index}')
                     for index, seat in enumerate('BBC')]
        self.assert_closed(session, chronicle)
        self.prepare(session)
        session.state.players['B'].mana_pool.update({'C': 1, 'B': 4, 'R': 2})
        session.state.players['C'].mana_pool.update({'B': 1, 'R': 1})
        self.checkpoint(session)

        for index, (spell, seat) in enumerate(zip((first, *responses), 'BBBC', strict=True)):
            reserve = {"B": 2, "R": 2} if index == 0 else None
            self.cast_for(session, seat, spell, [victims[index].ref], reserve=reserve)
            triggers = [item for item in session.state.stack if item.source_object_id == chronicle.object_id]
            self.assertEqual(int(index in (1, 3)), len(triggers))
            if triggers:
                self.assertEqual((seat, ['B', 'R']), (triggers[0].context['controller'], triggers[0].context['colors']))
                session = self.replay(session, load=True)
            boundary = session.state.event_sequence
            self.assertIsNone(self.resolve(session))
            drawn = [event.actor for event in session.state.events
                     if event.event_id > boundary and event.code == 'card.draw']
            expected = {1: ['A', 'C', 'D'], 3: ['A', 'B', 'D']}.get(index, [])
            self.assertEqual(expected, drawn)
        self.replay(session, load=True)

    def test_runtime_qualified_ordinal_dependency_is_inferred_without_declaration(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        session=self.session(603634001);source=self.add(session.engine,'Tuvasa the Sunlit');checked=0
        for program in session.engine.semantics.programs_for_oracle(source.oracle_id):
            if CAPABILITY not in program.capability_dependencies:continue
            checked+=1;deps=tuple(c for c in program.capability_dependencies if c!=CAPABILITY)
            changed=replace(program,capability_dependencies=deps,capability_closure=self.registry.closure(deps,profile='commander_review').to_dict())
            result=bind_semantic_program_runtime(changed,capability_registry=self.registry,profile='commander_review')
            self.assertFalse(result['strict']);self.assertIn('capability:undeclared_runtime_dependency:'+CAPABILITY,result['blockers'])
        self.assertGreater(checked,0)

    def test_actual_tuvasa_counts_matching_cast_not_all_spells_and_queued_draw_survives_responses(self):
        session=self.session(603634010);source=self.add(session.engine,'Tuvasa the Sunlit',zone='hand')
        nonmatch=self.add(session.engine,'Memnite',zone='hand');first=self.add(session.engine,'Fervor',zone='hand');later=self.add(session.engine,'Levitation',zone='hand')
        self.add(session.engine,'Vedalken Orrery');bounce=self.add(session.engine,'Unsummon',seat='B',zone='hand')
        self.assert_closed(session,source);self.prepare(session,mana={'C':4,'G':1,'W':1,'U':3,'R':1});session.state.players['B'].mana_pool['U']=1;self.checkpoint(session)
        self.cast_for(session,'A',source,reserve={'C':4,'U':2,'R':1});self.assertIsNone(self.resolve(session))
        self.cast_for(session,'A',nonmatch,reserve={'C':4,'U':2,'R':1});self.assertIsNone(self.resolve(session))
        self.priority(session,'A');offered=self.action(session,'A',first);before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:C',{'action_id':offered['id'],'pay':'auto'}).ok);self.assertEqual(before,authoritative_state_hash(session.state))
        self.cast_for(session,'A',first,reserve={'C':2,'U':2})
        self.assertEqual(1,sum(i.source_object_id==source.object_id for i in session.state.stack))
        self.cast(session,'A',later);self.assertEqual(1,sum(i.source_object_id==source.object_id for i in session.state.stack))
        self.cast(session,'B',bounce,[source.ref]);session=self.replay(session,load=True)
        self.until(session,lambda s:s.state.cards[source.object_id].zone=='hand')
        hand=len(session.state.players['A'].zones['hand']);expected=session.state.cards[session.state.players['A'].zones['library'][-1]].ref
        self.assertIsNone(self.resolve(session));self.assertEqual(hand+1,len(session.state.players['A'].zones['hand']))
        for seat in 'BCD':self.assertNotIn(expected,json.dumps(session.packet('pilot:'+seat,full=True)))
        self.replay(session,load=True)

    def test_actual_psemilla_earlier_countered_enchantment_before_source_entry_consumes_first(self):
        session=self.session(603634020);first=self.add(session.engine,'Fervor',zone='hand');source=self.add(session.engine,'Psemilla, Meletian Poet',zone='hand')
        later=self.add(session.engine,'Levitation',zone='hand');counter=self.add(session.engine,'Counterspell',seat='B',zone='hand')
        self.assert_closed(session,source);self.prepare(session,mana={'C':6,'R':1,'W':1,'U':2});session.state.players['B'].mana_pool['U']=2;self.checkpoint(session)
        self.cast_for(session,'A',first,reserve={'C':4,'W':1,'U':2});self.cast(session,'B',counter,[session.state.stack[-1].ref]);self.assertIsNone(self.resolve(session))
        self.assertEqual('graveyard',session.state.cards[first.object_id].zone)
        self.cast_for(session,'A',source,reserve={'C':2,'U':2});self.assertIsNone(self.resolve(session))
        self.cast(session,'A',later);self.assertFalse(any(i.source_object_id==source.object_id for i in session.state.stack))
        self.assertIsNone(self.resolve(session));self.assertFalse(any(c.zone=='battlefield' and c.is_token for c in session.state.cards.values()));self.replay(session,load=True)

    def test_actual_valeria_noncreature_ordinal_excludes_artifact_creature_and_counts_free_spell(self):
        session=self.session(603634030);source=self.add(session.engine,'Valeria Richards, Precocious',zone='hand')
        body=self.add(session.engine,'Memnite',zone='hand');first=self.add(session.engine,'Short Sword',zone='hand');later=self.add(session.engine,'Fervor',zone='hand')
        self.assert_closed(session,source);self.prepare(session,mana={'C':4,'U':1,'R':1});self.checkpoint(session)
        self.cast_for(session,'A',source,reserve={'C':1,'R':1});self.assertIsNone(self.resolve(session))
        self.cast_for(session,'A',body,reserve={'C':1,'R':1});self.assertIsNone(self.resolve(session))
        mana=dict(session.state.players['A'].mana_pool);self.cast_for(session,'A',first,reserve={'C':1,'R':1})
        self.assertEqual(mana,session.state.players['A'].mana_pool)
        hand=len(session.state.players['A'].zones['hand']);self.assertIsNone(self.resolve(session));self.assertEqual(hand+1,len(session.state.players['A'].zones['hand']))
        self.cast(session,'A',later);hand=len(session.state.players['A'].zones['hand']);self.assertIsNone(self.resolve(session));self.assertEqual(hand,len(session.state.players['A'].zones['hand']));self.replay(session,load=True)

    def test_actual_shadow_first_noncreature_is_separate_for_each_foreign_caster(self):
        session=self.session(603634040);source=self.add(session.engine,'Shadow in the Warp',zone='hand')
        creature=self.add(session.engine,'Memnite',seat='B',zone='hand');first=self.add(session.engine,'Short Sword',seat='B',zone='hand',ref='B-sword')
        foreign=self.add(session.engine,'Short Sword',seat='C',zone='hand',ref='C-sword');later=self.add(session.engine,'Sol Ring',seat='B',zone='hand')
        for seat in 'BC':self.add(session.engine,'Vedalken Orrery',seat=seat,ref=seat+'-orrery')
        self.assert_closed(session,source);self.prepare(session,mana={'C':1,'R':1,'G':1});session.state.players['B'].mana_pool['C']=2;session.state.players['C'].mana_pool['C']=1;self.checkpoint(session)
        self.cast(session,'A',source);self.assertIsNone(self.resolve(session));life={s:session.state.players[s].life for s in 'ABCD'}
        self.cast(session,'B',creature);self.assertIsNone(self.resolve(session));self.assertEqual(life['B'],session.state.players['B'].life)
        self.cast_for(session,'B',first,reserve={'C':1});self.assertIsNone(self.resolve(session));self.assertEqual(life['B']-2,session.state.players['B'].life)
        self.cast(session,'C',foreign);session=self.replay(session,load=True);self.assertIsNone(self.resolve(session));self.assertEqual(life['C']-2,session.state.players['C'].life)
        self.cast(session,'B',later);self.assertIsNone(self.resolve(session));self.assertEqual(life['B']-2,session.state.players['B'].life)
        for seat in 'AD':self.assertEqual(life[seat],session.state.players[seat].life)
        self.replay(session,load=True)

    def test_actual_station_monitor_declares_token_restriction_and_blocks_after_creator_leaves(self):
        session=self.session(603634050);source=self.add(session.engine,'Station Monitor',zone='hand')
        second=self.add(session.engine,'Memnite',zone='hand');bounce=self.add(session.engine,'Unsummon',zone='hand');self.add(session.engine,'Vedalken Orrery')
        flying=self.add(session.engine,'Wind Drake',seat='B');ground=self.add(session.engine,'Grizzly Bears',seat='B')
        for card in (flying,ground):card.acquired_control_turn_count=-1
        self.assert_closed(session,source);self.prepare(session,active='B',mana={'W':1,'U':2});self.checkpoint(session)
        self.cast_for(session,'A',source,reserve={'U':1});self.assertIsNone(self.resolve(session))
        self.cast_for(session,'A',second,reserve={'U':1});self.assertIsNone(self.resolve(session))
        token=next(c for c in session.state.cards.values() if c.zone=='battlefield' and c.is_token)
        self.cast(session,'A',bounce,[source.ref]);self.assertIsNone(self.resolve(session));self.assertEqual('hand',session.state.cards[source.object_id].zone)
        self.until(session,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='combat.attackers')
        result=session.act('pilot:B',{'action_id':'attack','attackers':{flying.ref:'A',ground.ref:'A'}});self.assertTrue(result.ok,result.summary)
        self.until(session,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='combat.blockers')
        self.assertFalse(session.engine._can_block(session.state.cards[ground.object_id],session.state.cards[token.object_id])[0])
        self.assertTrue(session.engine._can_block(session.state.cards[flying.object_id],session.state.cards[token.object_id])[0])
        before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:A',{'action_id':'block','blocks':{token.ref:ground.ref}}).ok);self.assertEqual(before,authoritative_state_hash(session.state))
        result=session.act('pilot:A',{'action_id':'block','blocks':{token.ref:flying.ref}});self.assertTrue(result.ok,result.summary)
        life=session.state.players['A'].life;session=self.replay(session,load=True)
        self.until(session,lambda s:s.state.phase=='postcombat_main' and s.state.step=='main')
        self.assertEqual(life-2,session.state.players['A'].life)
        current=session.state.cards.get(token.object_id);self.assertTrue(current is None or current.zone!='battlefield');self.replay(session,load=True)


class OpposingCastDamageTests(InheritedNativeFixture, unittest.TestCase):
    names = ("Mindsparker", "Ichneumon Druid")
    profile = "commander_review"

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        shared = json.loads((fixtures / "shared-card-records.json").read_bytes())["cards"]
        support = (
            "Isamaru, Hound of Konda", "Plains", "Forest", "Island", "Swamp", "Grizzly Bears",
            "Merfolk of the Pearl Trident", "Jump", "Twincast", "Reach Through Mists", "Giant Growth",
            "Divination", "Cloudshift", "Counterspell", "Unsummon",
        )
        cards = folder / "cast-support.json"
        cards.write_text(json.dumps({
            "schema_version": 1, "source": "shared-card-records.json",
            "cards": [shared[name] for name in support], "rulings": [],
        }), encoding="utf-8")
        database = folder / "caster-damage.sqlite3"
        build_fixture_database([
            cards,
            write_fixture_card_subset(fixtures, folder, "event-player-fixed-damage-cards.json", cls.names),
            write_fixture_card_subset(fixtures, folder, "fixed-emblem-event-cards.json", {"Void Rend"}),
            write_fixture_card_subset(fixtures, folder, "linked-instant-copy-cards.json", {"Isochron Scepter"}),
        ], database)
        finish_native_database(cls, database, deck_name="Damage to the original caster")

    def fund(self, game, seat, colors):
        lands = {"W": "Plains", "U": "Island", "G": "Forest", "B": "Swamp"}
        for index, color in enumerate(colors):
            self.add(game.engine, lands[color], seat=seat, ref=f"land-{seat}-{index}")

    def test_one_qualified_cast_and_one_untargeted_damage_instruction(self):
        opponent = {"field": "controller", "op": "ne", "value": "$source.controller"}
        first = QualifiedSpellOrdinalSpec(PublicHistoryQuerySpec("spell_cast", types_all=("instant",)), 1)
        cases = (
            ("Mindsparker", 2, {"all": [
                opponent, {"field": "types", "op": "contains_any", "value": ["instant", "sorcery"]},
                {"any": [{"field": "colors", "op": "contains_any", "value": [color]} for color in "UW"]},
            ]}, ("white or blue", "white and blue")),
            ("Ichneumon Druid", 4, {"all": [
                {"all": [opponent, {"field": "types", "op": "contains_any", "value": ["instant"]}]},
                {"not": first.to_condition()},
            ]}, ("each turn", "each game")),
        )
        options = {"capability_registry": self.registry, "capability_profile": self.profile}
        for name, amount, condition, changed in cases:
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(card, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                node, = [n for n in ir.faces[0].nodes if n.event == "spell.cast"]
                self.assertEqual(("battlefield", None, condition),
                                 (node.active_zone, node.target_schema, node.event_condition))
                self.assertEqual(({"op": "damage", "source": "$source", "target": "$context.player",
                                   "amount": amount},), tuple(node.effects))
                owners = {"trigger.event.normalized_spell_cast", "resolution.event_player.fixed_damage",
                          "damage.source.stack_current_or_lki", "damage.result.player_life"}
                if name == "Ichneumon Druid":
                    owners.update(first.capability_dependencies)
                self.assertTrue(owners <= set(node.capability_closure), node.capability_closure)
                binding, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(binding["strict_capability_ready"], binding)
                self.assertEqual("capability_closed", binding["trust_basis"])
                program, = [p for p in semantics.programs_for_oracle(card.oracle_id) if p.event == "spell.cast"]
                result = bind_semantic_program_runtime(
                    program, capability_registry=self.registry, profile=self.profile,
                )
                self.assertTrue(result["strict"], result)
                for old, new in (changed, ("to that player.", "to that player's neighbor.")):
                    altered = replace(card, oracle_text=card.oracle_text.replace(old, new))
                    self.assertTrue(compile_oracle_card(altered, **options).material_residuals)

    def test_verified_withdrawals_of_cast_history_event_and_damage_fail_closed(self):
        withdraw = self.verified_dependency_withdrawal()
        for owner in (CAPABILITY, "trigger.event.normalized_spell_cast", "resolution.event_player.fixed_damage"):
            registry = withdraw(owner)
            self.assertIn(f"status:{owner}:blocked", registry.closure((owner,), profile=self.profile).blockers)
            for name in self.names:
                with self.subTest(name=name, owner=owner):
                    bound, _ = register_card(self.db, registry, name)
                    self.assertEqual(owner == CAPABILITY and name == "Mindsparker",
                                     bound["strict_capability_ready"], bound)

    def resolve_hit(self, game, source, spell, seat, amount):
        original, trigger = game.state.stack[-2:]
        self.assertEqual(spell.object_id, original.card_object_id)
        self.assertEqual(("triggered_ability", source.object_id, "A", []),
                         (trigger.kind, trigger.source_object_id, trigger.controller, trigger.targets))
        self.assertEqual(("spell.cast", original.ref, seat),
                         (trigger.context["event"], trigger.context["stack"], trigger.context["player"]))
        before = {actor: game.state.players[actor].life for actor in "ABCD"}
        self.resolve_top(game)
        self.assertEqual(original.ref, game.state.stack[-1].ref)
        before[seat] -= amount
        self.assertEqual(before, {actor: game.state.players[actor].life for actor in "ABCD"})

    def test_opposing_spell_type_and_either_color_on_one_cast_before_resolution(self):
        game = self.session(60340900)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Mindsparker")
        bear = self.add(game.engine, "Grizzly Bears", seat="C")
        creature = self.add(game.engine, "Merfolk of the Pearl Trident", seat="B", zone="hand")
        sorcery = self.add(game.engine, "Divination", seat="B", zone="hand")
        green = self.add(game.engine, "Giant Growth", seat="C", zone="hand")
        white = self.add(game.engine, "Cloudshift", seat="C", zone="hand")
        both = self.add(game.engine, "Void Rend", seat="D", zone="hand")
        self.fund(game, "B", "UUUU")
        self.fund(game, "C", "GW")
        self.fund(game, "D", "WUB")
        scenario.prepare_checkpoint(self, game, source, actor="B", active="B")
        self.cast_for(game, "B", creature)
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "C", green, [bear.ref])
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        for seat, spell, targets in (("B", sorcery, []), ("C", white, [bear.ref]), ("D", both, [creature.ref])):
            self.cast_for(game, seat, spell, targets)
            self.assertEqual(1, self.trigger_count(game, source))
            if spell is both:
                self.assertEqual({"W", "U", "B"}, set(game.state.stack[-1].context["colors"]))
                game = self.replay(game, load=True)
            self.resolve_hit(game, source, spell, seat, 2)
            self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[creature.object_id].zone)
        self.assertEqual([40, 38, 38, 38], [game.state.players[s].life for s in "ABCD"])
        self.replay(game, load=True)

    def test_countered_spell_still_damages_its_caster_then_first_strike_kills_a_blocker(self):
        game = self.session(60340901)
        source = self.add(game.engine, "Mindsparker")
        source.acquired_control_turn_count = -1
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        draw = self.add(game.engine, "Reach Through Mists", seat="B", zone="hand")
        counter = self.add(game.engine, "Counterspell", zone="hand", ref="private-answer")
        self.fund(game, "B", "U")
        self.fund(game, "A", "UU")
        scenario.prepare_checkpoint(self, game, source)
        self.cast_for(game, "B", draw)
        original, trigger = game.state.stack
        self.priority(game, "A")
        self.assertIn(counter.ref, json.dumps(game.packet("pilot:A", full=True)))
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(counter.ref, json.dumps(game.packet(principal, full=True)))
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
            "action_id": "cast:" + counter.ref, "targets": [trigger.ref], "pay": "auto",
        })
        self.cast_for(game, "A", counter, [original.ref])
        self.assertEqual(1, self.trigger_count(game, source))
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[draw.object_id].zone)
        self.assertEqual([trigger.ref], [item.ref for item in game.state.stack])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(38, game.state.players["B"].life)
        self.attack(game, [(source, "B")])
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {bear.ref: source.ref}})
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        self.assertEqual(38, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_countered_first_instant_before_entry_and_later_responses_count_separately_by_caster(self):
        game = self.session(60340902)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Ichneumon Druid", zone="hand")
        bear = self.add(game.engine, "Grizzly Bears")
        counter = self.add(game.engine, "Counterspell", zone="hand")
        own = self.add(game.engine, "Giant Growth", zone="hand", ref="own-growth")
        first = self.add(game.engine, "Reach Through Mists", seat="B", zone="hand")
        second = self.add(game.engine, "Jump", seat="B", zone="hand")
        third = self.add(game.engine, "Giant Growth", seat="B", zone="hand")
        other = self.add(game.engine, "Jump", seat="C", zone="hand", ref="other-jump")
        bounce = self.add(game.engine, "Unsummon", seat="C", zone="hand")
        self.fund(game, "A", "UUGGGG")
        self.fund(game, "B", "UUG")
        self.fund(game, "C", "UU")
        scenario.prepare_checkpoint(self, game, source)
        self.cast_for(game, "B", first)
        self.cast_for(game, "A", counter, [game.state.stack[-1].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[first.object_id].zone)
        self.cast_for(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "C", other, [bear.ref])
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "B", second, [bear.ref])
        self.assertEqual(1, self.trigger_count(game, source))
        self.cast_for(game, "C", bounce, [source.ref])
        self.assertEqual(2, self.trigger_count(game, source))
        self.cast_for(game, "B", third, [bear.ref])
        self.assertEqual(3, self.trigger_count(game, source))
        self.cast_for(game, "A", own, [bear.ref])
        self.assertEqual(3, self.trigger_count(game, source))
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.resolve_hit(game, source, third, "B", 4)
        self.resolve_top(game)
        self.resolve_hit(game, source, bounce, "C", 4)
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.resolve_hit(game, source, second, "B", 4)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40, 32, 36, 40], [game.state.players[s].life for s in "ABCD"])
        self.replay(game, load=True)

    def test_noninstants_do_not_consume_first_or_trigger_and_the_next_turn_starts_over(self):
        game = self.session(60340903)
        source = self.add(game.engine, "Ichneumon Druid")
        first, second, next_turn = [
            self.add(game.engine, "Jump", seat="B", zone="hand", ref=f"jump-{i}") for i in range(3)
        ]
        creatures = [self.add(game.engine, "Merfolk of the Pearl Trident", seat="B", zone="hand",
                              ref=f"merfolk-{i}") for i in range(2)]
        self.fund(game, "B", "UUUUU")
        game.engine.move_card(game.state.players["B"].zones["hand"][0], "library", log=False)
        game.state.last_normal_turn_player = "B"
        if game.state.current_turn is not None:
            game.state.current_turn = replace(game.state.current_turn, player="B")
        scenario.prepare_checkpoint(self, game, source, actor="B", active="B")
        initial_turn = game.state.turn_sequence
        for spell in (creatures[0], first, second, creatures[1], next_turn):
            if spell is next_turn:
                native.QualifiedPublicHistoryNativeTests.until(
                    self, game, lambda g: g.state.active_player == "C" and g.state.phase == "precombat_main",
                )
                self.assertEqual(initial_turn + 1, game.state.turn_sequence)
                self.assertEqual("hand", game.state.cards[next_turn.object_id].zone)
            self.cast_for(game, "B", spell, [] if spell in creatures else [source.ref])
            self.assertEqual(int(spell is second), self.trigger_count(game, source))
            self.assertIsNone(self.resolve(game))
        self.assertEqual(36, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_stack_copy_is_not_cast_but_casting_an_imprinted_card_copy_counts(self):
        for i, name in enumerate(self.names):
            with self.subTest(name=name):
                game = self.session(60340904 + i)
                source = self.add(game.engine, name)
                bear = self.add(game.engine, "Grizzly Bears", seat="B")
                jump = self.add(game.engine, "Jump", zone="hand")
                scepter = self.add(game.engine, "Isochron Scepter", seat="B", zone="hand")
                blue = self.add(game.engine, "Reach Through Mists", seat="B", zone="hand", ref="hidden-imprint")
                twin = self.add(game.engine, "Twincast", seat="B", zone="hand")
                self.fund(game, "A", "U")
                self.fund(game, "B", "UUUUUU")
                scenario.prepare_checkpoint(self, game, source, scepter, actor="B", active="B")
                self.cast_for(game, "B", scepter)
                self.assertEqual(0, self.trigger_count(game, source))
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                for principal in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
                    self.assertNotIn(blue.ref, json.dumps(game.packet(principal, full=True)))
                imprint = {"action_id": "choose", "cards": [blue.ref]}
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A", imprint)
                scenario.accepted_action(self, game.act, "pilot:B", imprint)
                self.cast_for(game, "A", jump, [source.ref])
                original, = game.state.stack
                self.cast_for(game, "B", twin, [original.ref])
                if name == "Mindsparker":
                    self.resolve_hit(game, source, twin, "B", 2)
                else:
                    self.assertEqual(0, self.trigger_count(game, source))
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "choose", "targets": [bear.ref]})
                self.assertEqual(("spell_copy", "B"), (game.state.stack[-1].kind, game.state.stack[-1].controller))
                self.assertEqual(0, self.trigger_count(game, source))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(38 if name == "Mindsparker" else 40, game.state.players["B"].life)
                self.priority(game, "B")
                actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                activation, = [r for r in actions if r["id"].startswith(f"activate:{scepter.ref}:")]
                scenario.accepted_action(self, game.act, "pilot:B", {"action_id": activation["id"], "pay": "auto"})
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "choose", "choice": "copy"})
                self.assertEqual(0, self.trigger_count(game, source))
                option, = game.packet("pilot:B", full=True)["decision"]["ctx"]["cast_options"]
                game = self.replay(game, load=True)
                scenario.accepted_action(self, game.act, "pilot:B", {
                    "action_id": "choose", "choice": "cast", "cast": {"cost_option": option["id"], "targets": []},
                })
                cast = game.state.cards[game.state.stack[0].card_object_id]
                self.assertTrue(cast.is_card_copy)
                self.resolve_hit(game, source, cast, "B", 2 if name == "Mindsparker" else 4)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(36, game.state.players["B"].life)
                self.assertEqual("exile", game.state.cards[blue.object_id].zone)
                self.replay(game, load=True)
