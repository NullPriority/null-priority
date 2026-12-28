from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from types import SimpleNamespace
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from quorune.compiler.target_announcement_bindings import target_announcement_binding_spec
from quorune.rules.target_announcements import TargetAnnouncement, dispatch_target_announcements

from common import ROOT, keep_all
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance, GameConfig
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


class TargetAnnouncementTests(unittest.TestCase):
    def test_target_announcement_compiler_dependency_and_implementation_mutants_fail_closed(self):
        import json
        from test_fixed_optional_mana_payment_triggers import payment_record
        from quorune.rules.capabilities import CapabilityRegistry
        raw = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        record = payment_record('Whenever this creature becomes the target of a spell or ability, you lose 1 life.')
        for id in ('trigger.event.normalized_target_announcement', 'trigger.placement.apnap', 'target.revalidate_resolution'):
            value = deepcopy(raw); cap = next(r for r in value['capabilities'] if r['id'] == id)
            cap.update(status='blocked', blockers=['Independent target occurrence mutation'])
            with self.subTest(dependency=id):
                self.assertNotEqual('exact', compile_oracle_card(record, capability_registry=CapabilityRegistry(value)).status)
        from quorune.compiler import tap_state_event_bindings, target_announcement_bindings as owner
        with mock.patch.object(owner, 'target_announcement_binding_spec', return_value=None), \
                mock.patch.object(tap_state_event_bindings, '_LAZY_IMPORTS_PUBLIC_TRIGGER_BINDING_SPEC', None):
            self.assertNotEqual('exact', compile_oracle_card(record, capability_registry=load_default_capability_registry()).status)
    def test_target_occurrence_pins_stack_controller_and_each_current_object_once(self):
        rows = [SimpleNamespace(ref=ref, object_id=ref, zone_change_counter=1,
            zone='battlefield', phased_out=False, controller='B', logical_object_id=ref + ':1') for ref in ('FIRST', 'SECOND')]
        published = []
        host = SimpleNamespace(
            state=SimpleNamespace(cards={row.ref: row for row in rows}),
            _type_parts=lambda _line: ({'creature'}, set(), set()),
            _effective_card_data=lambda _card: {'type_line': 'Creature'},
            _dispatch_semantic_event=lambda event, ctx, **kwargs: published.append((event, ctx)),
        )
        item = SimpleNamespace(ref='STACK', controller='A', kind='spell', targets=['FIRST', 'FIRST', 'SECOND'],
            context={'target_snapshots': {ref: {'ref': ref, 'object_id': ref, 'zone_change_counter': 1}
                for ref in ('FIRST', 'SECOND')}})
        dispatch_target_announcements(host, item)
        self.assertEqual(['FIRST', 'SECOND'], [ctx['card'] for _, ctx in published])
        self.assertEqual(['A', 'A'], [ctx['stack_controller'] for _, ctx in published])
        self.assertEqual(['B', 'B'], [ctx['controller'] for _, ctx in published])
        self.assertEqual(['FIRST:1', 'SECOND:1'], [ctx['card_object_identity'] for _, ctx in published])
        published.clear()
        dispatch_target_announcements(host, item, previous_targets=('FIRST',))
        self.assertEqual(['SECOND'], [ctx['card'] for _, ctx in published])

    def test_current_phased_or_departed_target_creates_no_occurrence(self):
        published = []
        host = SimpleNamespace(state=SimpleNamespace(cards={'ref': SimpleNamespace(ref='FIRST', zone='graveyard', phased_out=False)}), _dispatch_semantic_event=lambda *args, **kwargs: published.append(args))
        item = SimpleNamespace(ref='STACK', controller='A', kind='spell_copy', targets=['FIRST'],
            context={'target_snapshots': {'FIRST': {'ref': 'FIRST'}}})
        dispatch_target_announcements(host, item)
        self.assertFalse(published)
        with self.assertRaises(ValueError):
            TargetAnnouncement('STACK', 'A', 'unknown', 'FIRST', 'B', 'FIRST:1', ('creature',))

    def test_target_subscription_separates_target_controller_from_stack_controller(self):
        spec = target_announcement_binding_spec('Whenever a creature you control becomes the target of a spell or ability an opponent controls, draw a card.', card_name='Witness')
        self.assertEqual('object.became_target', spec.event)
        self.assertIn({'field': 'controller', 'op': 'eq', 'value': '$source.controller'}, spec.condition['all'])
        self.assertIn({'field': 'stack_controller', 'op': 'ne', 'value': '$source.controller'}, spec.condition['all'])
        self.assertIsNone(target_announcement_binding_spec('Whenever this creature becomes the target of a spell for the first time each turn, draw a card.', card_name='Witness'))
        self.assertIsNone(target_announcement_binding_spec('Whenever a creature you control becomes the target of a spell, put a +1/+1 counter on it.', card_name='Witness'))


_OPPOSING_TARGET_SOURCE = "Black Bolt, Inhuman King"


def _opposing_target_originals(folder):
    import json
    import os

    from scripts.build_test_database import export_fixture
    from scripts.compact_ci_dependencies import read_card_fixture

    originals = {
        "pinned-ci-backfill-part-01-cards.json": _OPPOSING_TARGET_SOURCE,
        "distinct-target-cost-cards.json": "Common Bond",
        "announced-target-creature-control-cards.json": "Act of Aggression",
        "activation-paid-sacrifice-stat-cards.json": "Darksteel Myr",
    }
    path = folder / "opposing-target-originals.json"
    if pinned := os.environ.get("QUORUNE_PINNED_CARD_DB"):
        export_fixture(Path(pinned), path, [], list(originals.values()))
        return path
    result = {"schema_version": 1, "cards": [], "rulings": []}
    for filename, name in originals.items():
        data = read_card_fixture(ROOT / "tests/fixtures" / filename)
        card, = (row for row in data["cards"] if row["name"] == name)
        result["cards"].append(card)
        result["rulings"].extend(row for row in data["rulings"] if row["oracle_id"] == card["oracle_id"])
    path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return path


class TargetAnnouncementActionTests(unittest.TestCase):
    # CR 115.7 and 603.2: one stack object newly targeting an object creates
    # one occurrence; copying/retargeting and casting remain distinct events.
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        from fixture_db_support import write_fixture_card_subset

        path = Path(cls.temporary.name) / 'target-announcements.sqlite3'
        build_fixture_database([
            ROOT / 'tests/fixtures/fixed-resolution-payment-cards.json',
            ROOT / 'tests/fixtures/kicked-entry-triggers.json',
            ROOT / 'tests/fixtures/scryfall-exact-lists.json',
            ROOT / 'tests/fixtures/library-search-qualifier-cards.json',
            _opposing_target_originals(path.parent),
            ROOT / 'tests/fixtures/target-announcements.json',
            ROOT / 'tests/fixtures/storm-cards.json',
            ROOT / 'tests/fixtures/partial-copy-targets-cards.json',
            write_fixture_card_subset(ROOT / "tests/fixtures", path.parent,
                                      "pinned-ci-backfill-part-01-cards.json", {"Plan for All Outcomes"}),
            write_fixture_card_subset(ROOT / "tests/fixtures", path.parent,
                                      "mandatory-single-stack-target-change-cards.json", {"Tolarian Terror"}),
        ], path)
        cls.db = CardDatabase(path); cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Target occurrence deck', [DeckEntry('Generic Payment Commander', 1, 'commander'), DeckEntry('Generic Payment Plains', 30)], ['Generic Payment Commander'])

    tearDownClass = native_database_teardown()

    def session(self, seed):
        session = CommanderSession.create(self.db, {seat: deepcopy(self.deck) for seat in 'ABCD'}, first_player='A', seed=seed, config=GameConfig(seed=seed, auto_pass_empty_priority=False))
        keep_all(session); engine = session.engine
        engine.permissions.invalidate_current(); engine.state.pending_decision = None
        engine.state.priority_player = None; engine.state.priority_passes = []
        names = {'Tethered Skirge', "Shapers' Sanctuary", 'Giant Growth', 'Shock', 'Prodigal Sorcerer',
            'Triton Fortune Hunter', 'Lagonna-Band Trailblazer', 'Tar Pit Warrior', 'Cloudshift',
            'Air Elemental', 'Llanowar Elves', 'Oran-Rief Recluse', 'Generic Payment Commander', 'Generic Payment Plains',
            'Astral Steel', 'Generic Copy Prior Spell Fixture',
            _OPPOSING_TARGET_SOURCE, 'Darksteel Myr', 'Common Bond', 'Act of Aggression',
            'Battle Mammoth', 'Eternal Scourge', 'Stormchaser Drake', 'Illuminator Virtuoso', 'Boomerang'}
        records = tuple(record for record in self.db.iter_cards() if record.name in names and compile_oracle_card(record, capability_registry=self.registry, capability_profile='commander_review').status == 'exact')
        register_generated_programs(self.db, engine.semantics, records, trust_level='trusted', capability_registry=self.registry, capability_profile='commander_review', promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True, promote_exact_effect_programs=True, promote_exact_capability_declarations=True)
        return session

    def add(self, engine, name, *, ref, zone='battlefield', seat='A'):
        record = self.db.lookup(name)
        card = CardInstance(object_id='targeting:' + ref, ref=ref, oracle_id=record.oracle_id, printed_name=record.name, owner=seat, controller=seat, zone=zone, zone_timestamp=engine._next_zone_timestamp(), acquired_control_turn_count=-1, known_to=[seat] if zone in {'hand', 'library'} else list(engine.seats), revealed_to=[] if zone in {'hand', 'library'} else list(engine.seats))
        engine.state.cards[card.object_id] = card; engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def priority(self, session, seat='A', mana=None):
        engine = session.engine; engine.state.started = True; engine.state.active_player = 'A'
        engine.state.phase = 'precombat_main'; engine.state.step = 'main'
        engine.state.players[seat].mana_pool.update(mana or {'G': 4, 'R': 4, 'U': 4, 'C': 4})
        engine.permissions.invalidate_current(); engine.state.pending_decision = None
        engine._grant_priority(seat); engine.pump()
        return session.packet('pilot:' + seat, full=True)['decision']['ctx']['legal']['actions']

    def checkpoint(self, session):
        session.initial_checkpoint = checkpoint_envelope(session.state); session.commands.clear(); session.decisions.clear()

    def resolve(self, session):
        for _ in range(24):
            if session.state.pending_decision and session.state.pending_decision.kind != 'priority': return
            if not session.state.stack: return
            result = session.act(session.pending_principals()[0], {'action_id': 'pass'})
            self.assertTrue(result.ok, result.summary)
        self.fail('Target occurrence stack did not resolve')

    def replay(self, session):
        expected = authoritative_state_hash(session.state)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'target-occurrence-record'; session.save(path)
            self.assertEqual(expected, authoritative_state_hash(CommanderSession.load(self.db, path).state))
            result = replay_record(path, self.db, verify=True)
        self.assertTrue(result['ok'], {key: value for key, value in result.items() if key != 'events'})
        self.assertEqual(expected, result['final_state_hash'])

    def test_opposing_target_exact_original_and_dependency_withdrawal(self):
        from dataclasses import replace
        from inherited_composition_fixture import InheritedNativeFixture
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from test_controller_creature_keyword_absence import register_card

        record = self.db.lookup(_OPPOSING_TARGET_SOURCE)
        self.assertEqual("a30f30e3-dbbf-4cb2-b3d0-76f57dffb2dd", record.oracle_id)
        self.assertEqual([], list(self.db.rulings(record)))
        binding, semantics = register_card(self.db, self.registry, record.name)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        flying, growth, voice = ir.faces[0].nodes
        self.assertEqual(["printed-keyword-list-v1", "fixed-typed-effect-controller-spell-cast-trigger-v1",
                          "opposing-announcement-controller-nonland-destroy-v1"],
                         [node.template_id for node in (flying, growth, voice)])
        self.assertEqual(record.oracle_text.splitlines()[-1], record.oracle_text[voice.span.start:voice.span.end])
        program, = (p for p in semantics.programs_for_oracle(record.oracle_id) if p.event == "object.became_target")
        for capability in ("trigger.becomes_target.opponent_destroy_nonland_permanent",
                           "trigger.event.normalized_target_announcement", "trigger.placement.apnap",
                           "trigger.effect.fixed_event", "target.permanent.characteristic_predicate",
                           "target.revalidate_resolution", "permanent.destroy.effect"):
            with self.subTest(capability=capability):
                self.assertIn(capability, program.capability_dependencies)
                InheritedNativeFixture.assert_shared_capability_required(self, record.oracle_id, capability)
        for mutant in (
            replace(program, event="spell.cast"),
            replace(program, event_condition={"field": "card", "op": "eq", "value": "$source.ref"}),
            replace(program, target_schema={**program.target_schema, "controller_seat": "$context.controller"}),
            replace(program, target_schema={**program.target_schema, "types_none": []}),
            replace(program, effects=({"op": "destroy", "card": "$source"},)),
        ):
            verdict = bind_semantic_program_runtime(mutant, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(verdict["strict"], verdict)
        for variant in (record.oracle_text.replace("that player controls", "that player's teammate controls"),
                        record.oracle_text.replace("an opponent controls", "your teammate controls"),
                        record.oracle_text.replace("Black Bolt becomes", "Any Wizard becomes")):
            changed = compile_oracle_card(replace(record, oracle_text=variant), capability_registry=self.registry,
                                          capability_profile="commander_review")
            self.assertNotEqual("exact", changed.status)

    def _opposing_target_scene(self, mode):
        session = self.session(1152290 + ("spell", "ability", "repeat", "stale", "protected", "empty", "transfer").index(mode))
        engine = session.engine
        source = self.add(engine, _OPPOSING_TARGET_SOURCE, ref="reacting-source")
        land = self.add(engine, "Generic Payment Plains", ref="other-land", seat="B")
        foreign = self.add(engine, "Air Elemental", ref="foreign-body", seat="C")
        private = self.add(engine, "Shock", ref="unrelated-secret", zone="hand", seat="D")
        if mode != "empty":
            name = "Darksteel Myr" if mode == "protected" else "Air Elemental"
            body = self.add(engine, name, ref="other-body", seat="B")
        if mode == "stale":
            self.add(engine, "Boomerang", ref="rescue", zone="hand", seat="B")
        if mode == "transfer":
            self.add(engine, "Act of Aggression", ref="change-control", zone="hand", seat="D")
            session.state.players["D"].mana_pool["R"] = 5
        if mode == "ability":
            action = self.add(engine, "Prodigal Sorcerer", ref="other-ability", seat="B")
        else:
            spell = "Common Bond" if mode == "repeat" else "Giant Growth"
            action = self.add(engine, spell, ref="other-spell", zone="hand", seat="B")
        actions = self.priority(session, "B", {"G": 1, "W": 1, "C": 1, "U": 2})
        issued = next(row for row in actions if row["id"] == "cast:" + action.ref
                      or row["id"].startswith("activate:" + action.ref + ":"))
        self.checkpoint(session)
        scenario.accepted_action(self, session.act, "pilot:B", {
            "action_id": issued["id"], "pay": "auto", "targets": [source.ref] * (2 if mode == "repeat" else 1),
        })
        if mode == "empty":
            self.assertEqual(1, len(session.state.stack))
            self.assertEqual("priority", session.state.pending_decision.kind)
            self.resolve(session)
            self.replay(session)
            return
        decision = session.state.pending_decision
        self.assertEqual(("semantic.target", ["A"]), (decision.kind, decision.actors))
        legal = session.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]["legal_refs"]
        self.assertEqual({body.ref, action.ref} if mode == "ability" else {body.ref}, set(legal))
        import json
        for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(private.ref, json.dumps(session.packet(principal, full=True)))
        for actor, refs in (("B", [body.ref]), ("A", [foreign.ref]), ("A", [land.ref]),
                            ("A", [source.ref]), ("A", []), ("A", [body.ref, body.ref])):
            before = authoritative_state_hash(session.state)
            scenario.rejected_action(self, session.act, "pilot:" + actor, {"action_id": "choose", "targets": refs})
            self.assertEqual(before, authoritative_state_hash(session.state))
        self.replay(session)
        scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "targets": [body.ref]})
        self.assertEqual(2, len(session.state.stack))
        trigger = session.state.stack[-1]
        self.assertEqual(("A", [body.ref], "B"), (trigger.controller, trigger.targets, trigger.context["stack_controller"]))
        if mode == "stale":
            from test_ability_label_composition import AbilityLabelCompositionTests

            AbilityLabelCompositionTests.advance(self, session, lambda s: s.state.priority_player == "B")
            available = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
            rescue = next(row for row in available if row["id"] == "cast:rescue")
            scenario.accepted_action(self, session.act, "pilot:B", {
                "action_id": rescue["id"], "pay": "auto", "targets": [body.ref],
            })
        if mode == "transfer":
            from test_ability_label_composition import AbilityLabelCompositionTests

            AbilityLabelCompositionTests.advance(self, session, lambda s: s.state.priority_player == "D")
            offered = session.packet("pilot:D", full=True)["decision"]["ctx"]["legal"]["actions"]
            theft = next(row for row in offered if row["id"] == "cast:change-control")
            mana_only, = (option for option in theft["cost_options"] if not option.get("additional_life"))
            scenario.accepted_action(self, session.act, "pilot:D", {
                "action_id": theft["id"], "cost_option": mana_only["id"], "pay": "auto", "targets": [body.ref],
            })
        self.replay(session)
        self.resolve(session)
        expected = {"stale": "hand", "protected": "battlefield", "transfer": "battlefield"}.get(mode, "graveyard")
        if mode == "transfer":
            self.assertEqual("D", session.state.cards[body.object_id].controller)
        self.assertEqual(expected, session.state.cards[body.object_id].zone)
        for card in (source, land, foreign):
            self.assertEqual("battlefield", session.state.cards[card.object_id].zone)
        if mode == "repeat":
            self.assertEqual(2, session.state.cards[source.object_id].counters.get("+1/+1"))
        self.replay(session)

    def test_opposing_target_announcing_spell_and_ability_only_hit_their_own_controller(self):
        for mode in ("spell", "ability", "repeat"):
            with self.subTest(mode=mode):
                self._opposing_target_scene(mode)

    def test_opposing_target_excludes_allied_spells_and_abilities_with_replay(self):
        from quorune.rules.variant_spec import Variant, VariantSpec

        for index, (seat, ability) in enumerate((("C", False), ("B", False), ("C", True), ("B", True))):
            with self.subTest(seat=seat, ability=ability):
                session = self.session(1152310 + index)
                engine = session.engine
                order = tuple(session.state.turn_order)
                teams = VariantSpec.resolve(Variant.ALTERNATING_TEAMS, order, teams=tuple("xyxy"), radius=None)
                roster = teams.turn_start(order)
                self.assertEqual({"B", "D"}, set(roster.opponents("A")))
                session.state.config.multiplayer = teams
                session.state.influence_snapshot = roster.influence
                source = self.add(engine, _OPPOSING_TARGET_SOURCE, ref="team-source")
                body = self.add(engine, "Air Elemental", seat=seat, ref="team-body")
                other = self.add(engine, "Air Elemental", seat="D", ref="other-body")
                if ability:
                    action = self.add(engine, "Prodigal Sorcerer", seat=seat, ref="team-ability")
                else:
                    action = self.add(engine, "Giant Growth", seat=seat, ref="team-spell", zone="hand")
                actions = self.priority(session, seat, {"G": 1})
                issued = next(row for row in actions if row["id"] == "cast:" + action.ref
                              or row["id"].startswith("activate:" + action.ref + ":"))
                self.checkpoint(session)
                scenario.accepted_action(self, session.act, "pilot:" + seat, {
                    "action_id": issued["id"], "pay": "auto", "targets": [source.ref],
                })
                self.assertEqual(seat, session.state.stack[0].controller)
                self.assertEqual([source.ref], session.state.stack[0].targets)
                if seat == "C":
                    # The ally also controls a valid nonland permanent. No trigger may be offered.
                    self.assertEqual("priority", session.state.pending_decision.kind)
                    self.assertEqual(1, len(session.state.stack))
                else:
                    pending = session.state.pending_decision
                    self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
                    offered = session.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]["legal_refs"]
                    self.assertEqual({body.ref, action.ref} if ability else {body.ref}, set(offered))
                    before = authoritative_state_hash(session.state)
                    scenario.rejected_action(self, session.act, "pilot:A", {"action_id": "choose", "targets": [other.ref]})
                    self.assertEqual(before, authoritative_state_hash(session.state))
                    scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "targets": [body.ref]})
                    self.assertEqual(2, len(session.state.stack))
                    trigger = session.state.stack[-1]
                    self.assertEqual(("A", "B", [body.ref]), (trigger.controller, trigger.context["stack_controller"],
                                                               trigger.targets))
                self.replay(session)
                self.resolve(session)
                self.assertFalse(session.state.stack)
                self.assertEqual("battlefield" if seat == "C" else "graveyard", session.state.cards[body.object_id].zone)
                self.assertEqual("battlefield", session.state.cards[other.object_id].zone)
                self.assertEqual("battlefield", session.state.cards[source.object_id].zone)
                self.replay(session)

    def test_opposing_target_absent_departed_and_indestructible_results(self):
        for mode in ("empty", "stale", "protected", "transfer"):
            with self.subTest(mode=mode):
                self._opposing_target_scene(mode)

    def test_opposing_target_own_cast_growth_flying_and_cleanup(self):
        from test_ability_label_composition import AbilityLabelCompositionTests

        session = self.session(1152298)
        source = self.add(session.engine, _OPPOSING_TARGET_SOURCE, ref="own-source")
        self.add(session.engine, "Giant Growth", ref="own-growth", zone="hand")
        self.add(session.engine, "Llanowar Elves", ref="own-creature", zone="hand")
        actions = self.priority(session, "A", {"G": 2})
        self.checkpoint(session)

        def stats():
            return tuple(session.engine._numeric_stat(source.object_id, key) for key in ("power", "toughness"))

        self.assertEqual((3, 3), stats())
        visible = session.packet("pilot:B", full=True)["state"]["players"]["A"]["bf"]
        self.assertIn("flying", [v.casefold() for v in next(c for c in visible if c["id"] == source.ref)["k"]])
        cast = next(row for row in actions if row["id"] == "cast:own-creature")
        scenario.accepted_action(self, session.act, "pilot:A", {"action_id": cast["id"], "pay": "auto"})
        self.assertEqual(1, len(session.state.stack))
        self.resolve(session)
        self.assertEqual((3, 3), stats())
        choices = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        cast = next(row for row in choices if row["id"] == "cast:own-growth")
        scenario.accepted_action(self, session.act, "pilot:A", {
            "action_id": cast["id"], "pay": "auto", "targets": [source.ref],
        })
        self.assertEqual(2, len(session.state.stack))
        AbilityLabelCompositionTests.advance(self, session, lambda s: len(s.state.stack) == 1)
        self.assertEqual((5, 5), stats())
        self.resolve(session)
        self.assertEqual((8, 8), stats())
        AbilityLabelCompositionTests.advance(self, session, lambda s: s.state.active_player == "B")
        self.assertEqual((3, 3), stats())
        self.replay(session)

    def test_opposing_target_triggered_ability_uses_its_controller_after_source_destruction(self):
        session = self.session(1152299)
        engine = session.engine
        source = self.add(engine, _OPPOSING_TARGET_SOURCE, ref="flying-source")
        recluse = self.add(engine, "Oran-Rief Recluse", ref="enemy-recluse", zone="hand", seat="B")
        self.add(engine, "Air Elemental", ref="unrelated-flyer", seat="C")
        self.priority(session, "B", {"G": 2, "C": 4})
        engine.state.active_player = "B"
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine._grant_priority("B")
        engine.pump()
        actions = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        cast = next(row for row in actions if row["id"] == "cast:" + recluse.ref)
        self.checkpoint(session)
        scenario.accepted_action(self, session.act, "pilot:B", {
            "action_id": cast["id"], "cost_option": "kicked", "pay": "auto",
        })
        self.resolve(session)
        scenario.accepted_action(self, session.act, "pilot:B", {"action_id": "choose", "targets": [source.ref]})
        legal = session.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]["legal_refs"]
        self.assertEqual([recluse.ref], legal)
        scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "targets": legal})
        self.assertEqual("triggered_ability", session.state.stack[-1].context["stack_kind"])
        self.replay(session)
        self.resolve(session)
        self.assertEqual(["graveyard", "graveyard"], [session.state.cards[c.object_id].zone for c in (source, recluse)])
        self.replay(session)

    def test_opposing_target_wrong_controller_mutant_is_killed(self):
        from quorune.rules import event_player_targets

        original = event_player_targets.bound_event_player_controller_schema

        def substitute(schema, context):
            result = original(schema, context)
            if schema and schema.get("controller_seat") == "$context.stack_controller":
                return {**result, "controller_seat": "C"}
            return result

        self._opposing_target_scene("spell")
        with mock.patch.object(event_player_targets, "bound_event_player_controller_schema", side_effect=substitute):
            with self.assertRaisesRegex(AssertionError, "other-body"):
                self._opposing_target_scene("spell")

    def test_detached_ability_copy_distinguishes_inheritance_and_new_incarnation(self):
        from quorune.model import StackItem
        from quorune.rules.target_announcements import dispatch_target_announcements

        game = self.session(1150641)
        engine = game.engine
        original = self.add(engine, "Air Elemental", ref="DTA")
        other = self.add(engine, "Air Elemental", ref="DTB", seat="B")
        prior = engine._target_snapshot(original.ref)
        source = StackItem(
            stack_id="detached-parent", ref="S-detached", kind="activated_ability", controller="A",
            label="A previously announced ability", source_object_id=other.object_id,
            targets=[original.ref], context={"target_snapshots": {original.ref: prior}},
        )
        self.assertNotIn(source, game.state.stack)
        engine.move_card(original.object_id, "exile", log=False)
        engine.move_card(original.object_id, "battlefield", controller="A", log=False)
        self.assertNotEqual(prior["zone_change_counter"], original.zone_change_counter)
        with mock.patch("quorune.rules.target_announcements.dispatch_target_announcements",
                        wraps=dispatch_target_announcements) as announce:
            for ref, snapshot in [(original.ref, prior), (original.ref, engine._target_snapshot(original.ref)),
                                  (other.ref, engine._target_snapshot(other.ref))]:
                engine._copy_stack_item(
                    controller="B", target=source, targets=[ref], target_groups={},
                    target_snapshots={ref: snapshot}, reason="Detached copy choice",
                )
        self.assertEqual([False, True, True], [call.kwargs["chose_targets"] for call in announce.call_args_list])
        self.assertEqual(["B"] * 3, [call.kwargs["chooser"] for call in announce.call_args_list])
        self.assertNotIn(source, game.state.stack)
        self.assertEqual(prior, game.state.stack[0].context["target_snapshots"][original.ref])

    def test_detached_storm_reuses_original_slots_for_each_copy(self):
        from quorune.rules.target_announcements import dispatch_target_announcements

        for change in (False, True):
            with self.subTest(change=change):
                game = self.session(1150642 + int(change))
                engine = game.engine
                first = self.add(engine, "Air Elemental", ref="DET1")
                second = self.add(engine, "Air Elemental", ref="DET2")
                prior = self.add(engine, "Generic Copy Prior Spell Fixture", ref="PRIOR", zone="hand")
                spell = self.add(engine, "Astral Steel", ref="STEEL", zone="hand")
                self.priority(game, mana={"G": 4, "W": 4, "C": 8})
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "cast:" + prior.ref, "pay": "auto"})
                self.resolve(game)
                self.priority(game, mana={"G": 4, "W": 4, "C": 8})
                scenario.accepted_action(self, game.act, "pilot:A", {
                    "action_id": "cast:" + spell.ref, "targets": [first.ref], "pay": "auto",
                })
                original, = [item for item in game.state.stack if item.kind == "spell"]
                engine._counter_stack_item(original.ref, reason="Remove the original before Storm")
                self.assertNotIn(original, game.state.stack)
                self.priority(game)
                self.checkpoint(game)
                self.resolve(game)
                self.assertEqual("semantic.storm", game.state.pending_decision.kind)
                pick = {"ref": second.ref} if change else {"retain": 0}
                with mock.patch("quorune.rules.target_announcements.dispatch_target_announcements",
                                wraps=dispatch_target_announcements) as announce:
                    scenario.accepted_action(self, game.act, "pilot:A", {
                        "action_id": "choose", "copy_targets": [[pick]],
                    })
                copy, = [item for item in game.state.stack if item.kind == "spell_copy"]
                self.assertEqual([second.ref if change else first.ref], copy.targets)
                self.assertEqual([change], [call.kwargs["chose_targets"] for call in announce.call_args_list])
                self.assertEqual(["A"], [call.kwargs["chooser"] for call in announce.call_args_list])
                self.resolve(game)
                self.replay(game)

    def test_detached_target_announcement_cannot_be_rebound_to_other_parent(self):
        from quorune.errors import StateInvariantError
        from quorune.spell_copy_engine_adapter import CopyTargetAnnouncement, dispatch_normalized_spell_copy_event
        from quorune.model import StackItem

        game = self.session(1150644)
        engine = game.engine
        item = StackItem(stack_id="new", ref="S-new", kind="activated_ability", controller="B",
                         label="Copied ability", targets=["C"])
        history = CopyTargetAnnouncement.capture("S-other", ["A"], {"A": engine._target_snapshot("A")})
        before = authoritative_state_hash(game.state)
        with self.assertRaises(StateInvariantError):
            dispatch_normalized_spell_copy_event(engine, item, "S-first", announcement=history)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_actual_storm_copy_retained_stale_target_never_targets_returned_incarnation(self):
        for retain in (True, False):
            with self.subTest(retain=retain):
                session = self.session(1150220 + int(retain))
                engine = session.engine
                victim = self.add(engine, 'Tethered Skirge', ref='RETURNED')
                prior = self.add(engine, 'Generic Copy Prior Spell Fixture', ref='PRIOR', zone='hand', seat='B')
                spell_card = self.add(engine, 'Astral Steel', ref='STEEL', zone='hand', seat='B')
                blink = self.add(engine, 'Cloudshift', ref='BLINK', zone='hand')
                from quorune.card_programs.adapters import compile_best_available_card_program
                from quorune.card_programs import bind_card_program_runtime
                for card in (victim, prior, spell_card, blink):
                    program = compile_best_available_card_program(self.db, self.db.lookup(card.printed_name),
                        semantic_registry=engine.semantics, capability_registry=self.registry,
                        capability_profile='commander_review')
                    self.assertTrue(bind_card_program_runtime(program, capability_registry=self.registry,
                        profile='commander_review')['strict_capability_ready'])
                self.priority(session, 'B', {'G': 4, 'W': 4, 'C': 8})
                engine.state.players['A'].mana_pool.update({'W': 4})
                self.checkpoint(session)

                def cast(card, targets=()):
                    seat = card.controller
                    for _ in range(8):
                        if session.state.priority_player == seat:
                            break
                        self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
                    actions = session.packet('pilot:' + seat, full=True)['decision']['legal_actions']
                    self.assertTrue(any(row['id'] == 'cast:' + card.ref for row in actions))
                    result = session.act('pilot:' + seat, {'action_id': 'cast:' + card.ref,
                        'targets': list(targets), 'pay': 'auto'})
                    self.assertTrue(result.ok, result.summary)

                def resolve_top():
                    top = session.state.stack[-1].stack_id
                    for _ in range(16):
                        if all(item.stack_id != top for item in session.state.stack):
                            return
                        if session.state.pending_decision.kind != 'priority':
                            return
                        result = session.act(session.pending_principals()[0], {'action_id': 'pass'})
                        self.assertTrue(result.ok, result.summary)
                    self.fail('The selected stack object did not resolve')

                cast(prior)
                self.resolve(session)
                cast(spell_card, (victim.ref,))
                original = next(item for item in session.state.stack if item.kind == 'spell')
                snapshot = deepcopy(original.context['target_snapshots'][victim.ref])
                old_identity = victim.logical_object_id
                cast(blink, (victim.ref,))
                resolve_top()  # The blink's actual becomes-target life-loss trigger.
                resolve_top()  # Cloudshift leaves and returns the target.
                self.assertNotEqual(old_identity, victim.logical_object_id)
                self.assertEqual('battlefield', victim.zone)
                resolve_top()  # The already-created Storm trigger asks for copy targets.
                self.assertEqual('semantic.storm', session.state.pending_decision.kind)
                self.replay(session)
                with tempfile.TemporaryDirectory() as directory:
                    path = Path(directory) / 'pending-retained-target'
                    session.save(path)
                    session = CommanderSession.load(self.db, path)
                engine = session.engine
                current = session.state.cards[victim.object_id]
                before = authoritative_state_hash(session.state)
                rejected = session.act('pilot:A', {'action_id': 'choose', 'copy_targets': [[{'retain': 0}]]})
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                response = {'retain': 0} if retain else {'ref': current.ref}
                with mock.patch.object(engine, '_dispatch_semantic_event', wraps=engine._dispatch_semantic_event) as dispatch:
                    accepted = session.act('pilot:B', {'action_id': 'choose', 'copy_targets': [[response]]})
                self.assertTrue(accepted.ok, accepted.summary)
                copied = next(item for item in session.state.stack if item.kind == 'spell_copy')
                if retain:
                    self.assertEqual(snapshot, copied.context['target_snapshots'][current.ref])
                events = [call.args[1] for call in dispatch.call_args_list if call.args[0] == 'object.became_target']
                self.resolve(session)
                self.assertEqual((38, []) if retain else (37, [current.logical_object_id]),
                    (session.state.players['A'].life, [event['card_object_identity'] for event in events]))
                self.replay(session)

    def test_actual_targeted_cast_and_ability_each_trigger_once_and_replay(self):
        for mode in ('spell', 'ability'):
            with self.subTest(mode=mode):
                session = self.session(1150201 + int(mode == 'ability')); engine = session.engine
                victim = self.add(engine, 'Tethered Skirge', ref='SKIRGE')
                source = self.add(engine, 'Giant Growth' if mode == 'spell' else 'Prodigal Sorcerer', ref='ACTION', zone='hand' if mode == 'spell' else 'battlefield', seat='B')
                actions = self.priority(session, 'B')
                action = next(row for row in actions if row['id'] == 'cast:ACTION' or row['id'].startswith('activate:ACTION:'))
                self.assertTrue(all(engine.semantic_program_is_current_trusted(p) for p in engine.semantics.programs_for_oracle(victim.oracle_id)))
                self.checkpoint(session); before = authoritative_state_hash(engine.state)
                bad = session.act('pilot:C', {'action_id': action['id'], 'targets': [victim.ref], 'pay': 'auto'})
                self.assertFalse(bad.ok); self.assertEqual(before, authoritative_state_hash(engine.state))
                result = session.act('pilot:B', {'action_id': action['id'], 'targets': [victim.ref], 'pay': 'auto'})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(2, len(session.state.stack))
                self.assertEqual('A', session.state.stack[-1].controller)
                self.resolve(session); self.assertEqual(39, session.state.players['A'].life)
                self.replay(session)

    def test_targeted_cast_and_activation_capture_before_sacrificing_target(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.errors import GameRuleError

        cases = (
            ('Reckless Abandon', 'hand', 'spell', 'sacrifice_cards'),
            ('Goblin Bombardment', 'battlefield', 'activated_ability', 'cost_cards'),
        )
        for seed, (name, zone, kind, sacrifice_field) in enumerate(cases, 848601020):
            with self.subTest(action=kind):
                session = self.session(seed)
                engine = session.engine
                target = self.add(engine, 'Tethered Skirge', ref='PAID-TARGET')
                source = self.add(engine, name, ref='PAID-SOURCE', zone=zone)
                register_generated_programs(self.db, engine.semantics, (self.db.by_oracle_id(source.oracle_id),),
                    trust_level='trusted', capability_registry=self.registry, capability_profile='commander_review',
                    promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
                    promote_exact_effect_programs=True, promote_exact_capability_declarations=True)
                for card in (source, target):
                    record = self.db.by_oracle_id(card.oracle_id)
                    program = compile_best_available_card_program(self.db, record, semantic_registry=engine.semantics,
                        capability_registry=self.registry, capability_profile='commander_review')
                    binding = bind_card_program_runtime(program, capability_registry=self.registry,
                        profile='commander_review')
                    self.assertTrue(binding['strict_capability_ready'], binding['blockers'])
                actions = self.priority(session, 'A', mana={'R': 1})
                expected = 'cast:' + source.ref if kind == 'spell' else 'activate:' + source.ref + ':'
                action = next(row for row in actions if row['id'].startswith(expected))
                self.checkpoint(session)
                command = {'action_id': action['id'], 'targets': [target.ref],
                    sacrifice_field: [target.ref], 'pay': 'auto'}
                before = authoritative_state_hash(session.state)
                rejected = session.act('pilot:A', {**command, sacrifice_field: ['absent']})
                self.assertFalse(rejected.ok, rejected.summary)
                self.assertEqual(before, authoritative_state_hash(session.state))

                if kind == 'spell':
                    pay_for_cost = engine._pay_for_cost

                    def fail_after_payment(*args, **kwargs):
                        pending = [item for batch in session.state.pending_trigger_batches for item in batch.items]
                        self.assertEqual([target.object_id], [item.source_object_id for item in pending])
                        pay_for_cost(*args, **kwargs)
                        raise GameRuleError('Late payment rejected after target announcement')

                    with mock.patch.object(engine, '_pay_for_cost', side_effect=fail_after_payment):
                        late_rejection = session.act('pilot:A', command)
                    self.assertFalse(late_rejection.ok, late_rejection.summary)
                    self.assertIn('Late payment rejected', late_rejection.summary)
                    self.assertEqual(before, authoritative_state_hash(session.state))

                result = scenario.accepted_action(self, session.act, 'pilot:A', command)
                self.assertEqual('graveyard', session.state.cards[target.object_id].zone)
                self.assertEqual([kind, 'triggered_ability'], [item.kind for item in session.state.stack])
                trigger = session.state.stack[-1]
                self.assertEqual((target.object_id, 'A'), (trigger.source_object_id, trigger.controller))
                self.resolve(session)
                self.assertEqual(39, session.state.players['A'].life)
                self.assertFalse(session.state.stack)
                if kind == 'spell':
                    self.assertEqual('graveyard', session.state.cards[source.object_id].zone)
                self.replay(session)

    def test_initial_target_timing_record_versions_are_strict(self):
        from quorune.model import GameState
        from quorune.record_state_provenance import format_state_versions, validate_state_versions

        state = self.session(848601028).state
        payload = state.to_dict()
        field = 'target_announcement_timing_version'
        self.assertEqual(1, payload[field])
        self.assertEqual(1, GameState.from_dict(payload).target_announcement_timing_version)
        for malformed in (None, False, '1', 2):
            with self.subTest(malformed=malformed):
                with self.assertRaisesRegex(ValueError, 'Target announcement timing'):
                    GameState.from_dict({**payload, field: malformed})
        with self.assertRaisesRegex(ValueError, 'initial stack placement'):
            GameState.from_dict({**payload, 'cast_source_placement_version': None})
        provenance = format_state_versions(state)
        self.assertEqual(1, provenance.pop(field))
        with self.assertRaisesRegex(ValueError, 'Target announcement timing provenance'):
            validate_state_versions({'format': provenance}, state)
        payload.pop(field)
        self.assertNotIn(field, GameState.from_dict(payload).to_dict())

    def test_source_and_permanent_target_results_distinguish_the_stack_controller(self):
        for index, name in enumerate(('Stormchaser Drake', 'Illuminator Virtuoso', 'Battle Mammoth', 'Eternal Scourge')):
            for caster in 'AB':
                with self.subTest(card=name, caster=caster):
                    session = self.session(1151200 + 2 * index + int(caster == 'B'))
                    engine = session.engine
                    source = self.add(engine, name, ref='WATCH')
                    victim = source
                    if name == 'Battle Mammoth':
                        victim = self.add(engine, 'Generic Payment Plains', ref='LAND')
                    discard = self.add(engine, 'Shock', ref='DISCARD', zone='hand')
                    spell = 'Boomerang' if name == 'Battle Mammoth' else 'Giant Growth'
                    self.add(engine, spell, ref='CAST', zone='hand', seat=caster)
                    self.priority(session, caster)
                    self.checkpoint(session)
                    result = session.act('pilot:' + caster, {'action_id': 'cast:CAST', 'targets': [victim.ref], 'pay': 'auto'})
                    self.assertTrue(result.ok, result.summary)
                    triggers = (caster == 'A') == (name in {'Stormchaser Drake', 'Illuminator Virtuoso'})
                    self.assertEqual(1 + int(triggers), len(session.state.stack))
                    hand = len(session.state.players['A'].zones['hand'])
                    self.resolve(session)
                    if triggers and name in {'Illuminator Virtuoso', 'Battle Mammoth'}:
                        self.assertEqual(['A'], session.state.pending_decision.actors)
                        for seat in 'BCD':
                            self.assertIsNone(session.packet('pilot:' + seat, full=True)['decision'])
                        choice = {'action_id': 'choose'}
                        if name == 'Battle Mammoth':
                            choice['choice'] = 'apply'
                        else:
                            choice['cards'] = [discard.ref]
                        self.replay(session)
                        decision = scenario.accepted_action(self, session.act, 'pilot:A', choice)
                        self.resolve(session)
                    self.assertEqual('exile' if triggers and name == 'Eternal Scourge' else 'battlefield', source.zone)
                    self.assertEqual(int(triggers and name == 'Illuminator Virtuoso'), source.counters.get('+1/+1', 0))
                    draw = triggers and name in {'Stormchaser Drake', 'Battle Mammoth'}
                    self.assertEqual(hand + int(draw) + int(name == 'Battle Mammoth'), len(session.state.players['A'].zones['hand']))
                    self.replay(session)

    def test_copied_ability_targets_the_new_permanent_but_is_not_a_controlled_spell(self):
        session = self.session(1151220)
        engine = session.engine
        self.add(engine, 'Battle Mammoth', ref='WATCH')
        first = self.add(engine, 'Air Elemental', seat='B', ref='ORIGINAL')
        second = self.add(engine, 'Stormchaser Drake', ref='NEW')
        self.add(engine, 'Prodigal Sorcerer', seat='B', ref='SORCERER')
        action = next(row for row in self.priority(session, 'B') if row['id'].startswith('activate:SORCERER:'))
        result = session.act('pilot:B', {'action_id': action['id'], 'targets': [first.ref], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        original, = engine.state.stack
        for controller, expected in (('A', 0), ('B', 1)):
            engine._copy_stack_item(controller=controller, target=original, targets=[second.ref],
                                    target_groups={}, reason='Different controller targeting the Drake')
            count = sum(item.kind == 'triggered_ability' for item in engine.state.stack)
            count += sum(len(batch.items) for batch in engine.state.pending_trigger_batches)
            self.assertEqual(expected, count)

    def test_opposing_stack_controller_and_target_controller_publish_private_optional_draw(self):
        for caster in ('A', 'B'):
            with self.subTest(caster=caster):
                session = self.session(1150203 + int(caster == 'B')); engine = session.engine
                source = self.add(engine, "Shapers' Sanctuary", ref='SANCTUARY')
                victim = self.add(engine, 'Air Elemental', ref='VICTIM')
                spell = self.add(engine, 'Giant Growth', ref='GROWTH', zone='hand', seat=caster)
                action = next(row for row in self.priority(session, caster) if row['id'] == 'cast:GROWTH')
                self.checkpoint(session)
                result = session.act('pilot:' + caster, {'action_id': action['id'], 'targets': [victim.ref], 'pay': 'auto'})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(2 if caster == 'B' else 1, len(session.state.stack))
                hand_before = len(session.state.players['A'].zones['hand'])
                self.resolve(session)
                if caster == 'B':
                    self.assertEqual(['A'], session.state.pending_decision.actors)
                    for seat in 'BCD': self.assertIsNone(session.packet('pilot:' + seat, full=True)['decision'])
                    before = authoritative_state_hash(session.state)
                    bad = session.act('pilot:B', {'action_id': 'choose', 'choice': 'apply'})
                    self.assertFalse(bad.ok); self.assertEqual(before, authoritative_state_hash(session.state))
                    result = session.act('pilot:A', {'action_id': 'choose', 'choice': 'apply'})
                    self.assertTrue(result.ok, result.summary)
                    self.assertEqual(hand_before + 1, len(session.state.players['A'].zones['hand']))
                    self.resolve(session)
                self.replay(session)

    def test_cast_target_occurrence_never_appears_after_invalid_target_rollback(self):
        session = self.session(1150205); engine = session.engine
        victim = self.add(engine, 'Tethered Skirge', ref='SKIRGE')
        land = self.add(engine, 'Generic Payment Plains', ref='LAND')
        self.add(engine, 'Giant Growth', ref='GROWTH', zone='hand', seat='B')
        action = next(row for row in self.priority(session, 'B') if row['id'] == 'cast:GROWTH')
        self.checkpoint(session); before = authoritative_state_hash(engine.state)
        result = session.act('pilot:B', {'action_id': action['id'], 'targets': [land.ref], 'pay': 'auto'})
        self.assertFalse(result.ok); self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertFalse(session.state.stack); self.assertEqual(40, session.state.players['A'].life)
        self.replay(session)

    def test_copy_and_retarget_owner_publish_new_targets_without_creating_casts(self):
        from quorune.semantic_runtime.intents import RetargetStackItemIntent
        from quorune.replacement.immutable import FrozenMap
        session = self.session(1150206); engine = session.engine
        first = self.add(engine, 'Tethered Skirge', ref='FIRST')
        second = self.add(engine, 'Tethered Skirge', ref='SECOND')
        heroic = self.add(engine, 'Triton Fortune Hunter', ref='HEROIC', seat='B')
        self.add(engine, 'Giant Growth', ref='GROWTH', zone='hand', seat='B')
        action = next(row for row in self.priority(session, 'B') if row['id'] == 'cast:GROWTH')
        result = session.act('pilot:B', {'action_id': action['id'], 'targets': [first.ref], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        spell = next(item for item in session.state.stack if item.kind == 'spell')
        copied = engine._copy_stack_item(controller='B', target=spell, targets=[second.ref], target_groups={}, reason='Independent normalized copy owner witness')
        def trigger_count():
            return sum(item.kind == 'triggered_ability' for item in engine.state.stack) + sum(len(batch.items) for batch in engine.state.pending_trigger_batches)
        self.assertEqual(2, trigger_count())
        engine.retarget_stack_item_intent(RetargetStackItemIntent(actor='B', target_stack_ref=copied.ref, targets=(heroic.ref,), target_groups=FrozenMap(), source_stack_ref=spell.ref))
        self.assertEqual(2, trigger_count(), 'Retargeting cannot create a Heroic cast trigger')
        engine.retarget_stack_item_intent(RetargetStackItemIntent(actor='B', target_stack_ref=copied.ref, targets=(second.ref,), target_groups=FrozenMap(), source_stack_ref=spell.ref))
        self.assertEqual(3, trigger_count())
        engine.retarget_stack_item_intent(RetargetStackItemIntent(actor='B', target_stack_ref=copied.ref, targets=(second.ref,), target_groups=FrozenMap(), source_stack_ref=spell.ref))
        self.assertEqual(3, trigger_count(), 'Keeping the same target is no new target occurrence')
        old_identity = second.logical_object_id
        engine.move_card(second.object_id, 'exile', log=False)
        engine.move_card(second.object_id, 'battlefield', controller='A', log=False)
        self.assertNotEqual(old_identity, second.logical_object_id)
        with mock.patch.object(engine, '_dispatch_semantic_event', wraps=engine._dispatch_semantic_event) as dispatch:
            engine.retarget_stack_item_intent(RetargetStackItemIntent(actor='B', target_stack_ref=copied.ref,
                targets=(second.ref,), target_groups=FrozenMap(), source_stack_ref=spell.ref))
        events = [call.args[1] for call in dispatch.call_args_list if call.args[0] == 'object.became_target']
        self.assertEqual([second.logical_object_id], [event['card_object_identity'] for event in events])
        self.assertEqual(4, trigger_count(), 'Explicit retargeting selects the new incarnation under the same ref')
        engine.retarget_stack_item_intent(RetargetStackItemIntent(actor='B', target_stack_ref=copied.ref,
            targets=(second.ref,), target_groups=FrozenMap(), source_stack_ref=spell.ref))
        self.assertEqual(4, trigger_count())

    def test_pending_target_draw_choice_loads_and_keeps_actor_private(self):
        session = self.session(1150207); engine = session.engine
        self.add(engine, "Shapers' Sanctuary", ref='SANCTUARY')
        victim = self.add(engine, 'Air Elemental', ref='VICTIM')
        self.add(engine, 'Giant Growth', ref='GROWTH', zone='hand', seat='B')
        action = next(row for row in self.priority(session, 'B') if row['id'] == 'cast:GROWTH')
        self.checkpoint(session)
        result = session.act('pilot:B', {'action_id': action['id'], 'targets': [victim.ref], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary); self.resolve(session)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'pending-target-draw'; session.save(path)
            session = CommanderSession.load(self.db, path)
        for seat in 'BCD': self.assertIsNone(session.packet('pilot:' + seat, full=True)['decision'])
        result = session.act('pilot:A', {'action_id': 'choose', 'choice': 'apply'})
        self.assertTrue(result.ok, result.summary); self.resolve(session); self.replay(session)

    def test_target_dispatch_omission_mutant_is_killed_by_actual_cast(self):
        from quorune.rules import target_announcements as owner
        with mock.patch.object(owner, 'dispatch_target_announcements', return_value=None):
            session = self.session(1150208); engine = session.engine
            victim = self.add(engine, 'Tethered Skirge', ref='SKIRGE')
            self.add(engine, 'Giant Growth', ref='GROWTH', zone='hand', seat='B')
            action = next(row for row in self.priority(session, 'B') if row['id'] == 'cast:GROWTH')
            result = session.act('pilot:B', {'action_id': action['id'], 'targets': [victim.ref], 'pay': 'auto'})
            self.assertTrue(result.ok, result.summary)
            with self.assertRaises(AssertionError):
                self.assertEqual(2, len(session.state.stack), 'Actual target occurrence must create its printed trigger')

    def test_actual_targeted_illusion_sacrifices_before_spell_and_replays(self):
        session = self.session(1150209); engine = session.engine
        victim = self.add(engine, 'Tar Pit Warrior', ref='WARRIOR')
        self.add(engine, 'Giant Growth', ref='GROWTH', zone='hand', seat='B')
        action = next(row for row in self.priority(session, 'B') if row['id'] == 'cast:GROWTH')
        self.checkpoint(session)
        result = session.act('pilot:B', {'action_id': action['id'], 'targets': [victim.ref], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary); self.assertEqual(2, len(session.state.stack))
        self.resolve(session)
        self.assertEqual('graveyard', session.state.cards[victim.object_id].zone)
        self.assertFalse(session.state.stack); self.replay(session)

    def test_targeted_blink_spell_creates_its_own_illusion_sacrifice_trigger(self):
        session = self.session(1150210); engine = session.engine
        victim = self.add(engine, 'Tar Pit Warrior', ref='WARRIOR')
        self.add(engine, 'Giant Growth', ref='GROWTH', zone='hand', seat='B')
        self.add(engine, 'Cloudshift', ref='BLINK', zone='hand')
        engine.state.players['A'].mana_pool.update({'W': 1})
        action = next(row for row in self.priority(session, 'B') if row['id'] == 'cast:GROWTH')
        self.checkpoint(session)
        result = session.act('pilot:B', {'action_id': action['id'], 'targets': [victim.ref], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        for _ in range(4):
            if session.state.priority_player == 'A': break
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        action = next(row for row in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions'] if row['id'] == 'cast:BLINK')
        result = session.act('pilot:A', {'action_id': action['id'], 'targets': [victim.ref], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(4, len(session.state.stack))
        # Cloudshift itself targets the Warrior and therefore creates another
        # sacrifice trigger above the blink. Both must be allowed to resolve.
        self.resolve(session)
        self.assertEqual('graveyard', session.state.cards[victim.object_id].zone)
        self.replay(session)

    def test_owner_position_trigger_announces_ward_once_after_legal_selection(self):
        """CR 603.3d and 702.21. Collect one Ward per instance, with no second announcement."""
        from quorune import trigger_processing
        from quorune.rules import target_announcements
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        for case in ("opposing", "own", "empty"):
            with self.subTest(selection=case):
                session = self.session(582310)
                engine = session.engine
                records = [self.db.lookup(name) for name in ("Plan for All Outcomes", "Tolarian Terror")]
                for record in records:
                    ir = compile_oracle_card(record, capability_registry=self.registry,
                                             capability_profile="commander_review")
                    self.assertEqual("exact", ir.status, ir.material_residuals)
                register_generated_programs(
                    self.db, engine.semantics, records, trust_level="provisional",
                    capability_registry=self.registry, capability_profile="commander_review",
                    promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
                    promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
                )
                source = self.add(engine, records[0].name, ref="PLAN", zone="hand")
                target = self.add(engine, records[1].name, ref="WARD", seat="C")
                engine.change_control(target.object_id, "A" if case == "own" else "B")
                session.state.config.semantic_policy = "trusted_only"
                actions = self.priority(session, "A", {"C": 3, "U": 1})
                action, = [row for row in actions if row["id"] == "cast:" + source.ref]
                self.checkpoint(session)
                scenario.accepted_action(self, session.act, "pilot:A",
                                         {"action_id": action["id"], "pay": "auto"})
                self.resolve(session)
                self.assertEqual("semantic.target", session.state.pending_decision.kind)
                command = {"action_id": "choose", "targets": [] if case == "empty" else [target.ref]}
                with mock.patch.object(target_announcements, "dispatch_target_announcements",
                                       wraps=target_announcements.dispatch_target_announcements) as announce, \
                     mock.patch.object(trigger_processing, "collect_ward_occurrences",
                                       wraps=trigger_processing.collect_ward_occurrences) as collect:
                    assert_rejected_action_preserves_state_hash(self, session, "pilot:C", command)
                    assert_rejected_action_preserves_state_hash(
                        self, session, "pilot:A", {**command, "targets": [target.ref, target.ref]})
                    announce.assert_not_called()
                    collect.assert_not_called()
                    scenario.accepted_action(self, session.act, "pilot:A", command)
                    announce.assert_called_once()
                    self.assertIs(announce.call_args.kwargs.get("collect_ward"), True)
                    if case == "empty":
                        collect.assert_not_called()
                    else:
                        collect.assert_called_once()
                        self.assertEqual((target.ref,), collect.call_args.kwargs["target_refs"])
                entry = session.state.stack[0]
                self.assertEqual((source.object_id, command["targets"]), (entry.source_object_id, entry.targets))
                wards = [item for item in session.state.stack if item.semantic_key == "builtin:ward"]
                self.assertEqual(int(case == "opposing"), len(wards))
                self.assertFalse(session.state.pending_trigger_batches)
                if wards:
                    ward, = wards
                    self.assertEqual(("B", "A", entry.ref, target.ref), (
                        ward.controller, ward.context["payer"], ward.context["target_stack"],
                        ward.context["targeted_permanent"],
                    ))
                    self.assertEqual([entry.ref, ward.ref], [item.ref for item in session.state.stack])
                    self.replay(session)
                    self.resolve(session)
                    pending = session.state.pending_decision
                    self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                    self.assertEqual("ward_counter_unless_pay", pending.payload_by_actor["A"]["operation"])
                    scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "pay": False})
                elif case == "own":
                    self.resolve(session)
                    self.assertEqual(["C"], session.state.pending_decision.actors)
                    scenario.accepted_action(self, session.act, "pilot:C",
                                             {"action_id": "choose", "choice": "top"})
                self.resolve(session)
                self.assertFalse(session.state.stack)
                self.assertEqual("library" if case == "own" else "battlefield",
                                 session.state.cards[target.object_id].zone)
                self.replay(session)

    def test_actual_triggered_target_choice_announces_only_committed_target(self):
        session = self.session(1150211); engine = session.engine
        victim = self.add(engine, 'Tethered Skirge', ref='SKIRGE')
        self.add(engine, 'Oran-Rief Recluse', ref='RECLUSE', zone='hand', seat='B')
        self.priority(session, 'B', {'G': 2, 'C': 4})
        engine.state.active_player = 'B'
        engine.permissions.invalidate_current(); engine.state.pending_decision = None
        engine._grant_priority('B'); engine.pump()
        actions = session.packet('pilot:B', full=True)['decision']['ctx']['legal']['actions']
        action = next(row for row in actions if row['id'] == 'cast:RECLUSE')
        self.checkpoint(session)
        result = session.act('pilot:B', {'action_id': action['id'], 'cost_option': 'kicked', 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary); self.resolve(session)
        self.assertEqual('semantic.target', session.state.pending_decision.kind)
        self.assertEqual(40, session.state.players['A'].life)
        result = session.act('pilot:B', {'action_id': 'choose', 'targets': [victim.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(2, len(session.state.stack))
        self.resolve(session)
        self.assertEqual(39, session.state.players['A'].life)
        self.assertEqual('graveyard', session.state.cards[victim.object_id].zone)
        self.replay(session)
