"""CR702.140/730: actual alternatives merge without entry or fall back on lost targets.

The spell controller chooses position; the existing permanent keeps its controller,
incarnation and state. Its inherited mutation abilities see each legitimate merge.
An illegal target instead produces an ordinary creature entry under spell control.
All originals use ordinary generated registration and complete-program binding.
"""
from quorune.rules.capabilities import read_capability_registry_document
import json,tempfile,unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.capabilities import CapabilityRegistry
from quorune.oracle_ir import compile_oracle_card
from scripts.build_test_database import build_fixture_database


class MutateCastNativeTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'mutate.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/mutate-casting-cards.json',
            ROOT/'tests/fixtures/counter-placement-event-cards.json',
            ROOT/'tests/fixtures/self-public-cost-cards.json',
            ROOT/'tests/fixtures/fixed-public-zone-move-cards.json',
            ROOT/'tests/fixtures/event-card-return.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Mutate native',[DeckEntry('Isamaru, Hound of Konda',1,'commander'),
            DeckEntry('Generic Bound Plains',14)],['Isamaru, Hound of Konda'])

    def test_verified_dependency_withdrawal_rejects_complete_mutate_source_but_retains_unrelated_creature(self):
        from copy import deepcopy
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index,discover_tests
        record=self.db.lookup('Dreamtail Heron');unrelated=self.db.lookup('Grizzly Bears')
        self.assertEqual('exact',compile_oracle_card(record,capability_registry=self.registry).status)
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        declarations=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json')
        known=set(discover_tests(ROOT).values())
        for capability in ('casting.mutate.fixed_mana','target.object.same_spell_owner',
                'continuous.characteristics.composition_copiable_values'):
            with self.subTest(capability=capability):
                changed=deepcopy(raw)
                next(row for row in changed['capabilities'] if row['id']==capability).update(
                    status='blocked',blockers=['Mutate dependency withdrawn'])
                registry=CapabilityRegistry(changed)
                index=build_index(registry_value=changed,declaration_source=declarations,discovered_test_ids=known)
                registry.mark_evidence_verified(validate_capability_evidence_index(index,registry=registry))
                self.assertNotEqual('exact',compile_oracle_card(record,capability_registry=registry).status)
                self.assertEqual('exact',compile_oracle_card(unrelated,capability_registry=registry).status)

    def _activate_mutation_damage(self, game, source, target):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row["id"].startswith("activate:" + source.ref + ":"))
        command = {"action_id": action["id"], "targets": [target], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = game.act("pilot:A", command)
        self.assertTrue(accepted.ok, accepted.summary)
        item = game.state.stack[-1]
        self.assertEqual(source.object_id, item.source_object_id)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        return item

    def test_actual_porcuparrot_uses_current_mutations_or_departure_history_and_replays(self):
        from quorune.scalar_effect_amount_model import SCALAR_REFERENCE_CONTEXT

        for depart in (False, True):
            with self.subTest(depart=depart):
                game = self.session(7302100 + depart)
                root = self.add(game.engine, "Grizzly Bears", ref="porcuparrot-carrier")
                first = self.add(game.engine, "Porcuparrot", zone="hand")
                second = self.add(game.engine, "Sea-Dasher Octopus", zone="hand")
                blink = self.add(game.engine, "Cloudshift", zone="hand")
                self.add(game.engine, "Fervor")
                self.add(game.engine, "Counterspell", seat="C", zone="hand", ref="private-mutate-control-hand")
                self.assert_closed(game, first)
                self.assert_closed(game, second)
                self.prepare(game, mana={"C": 5, "R": 1, "U": 1, "W": 1})
                self.checkpoint(game)
                self.mutate(game, first, root)
                game = self.choose_merge(game, "bottom", load=True)
                retained = game.state.cards[root.object_id]
                incarnation = retained.logical_object_id
                self.assertEqual(1, retained.permanent_composition.topology.mutation_count)
                self.assertEqual("Grizzly Bears", game.engine._effective_card_data(retained)["name"])
                ability = self._activate_mutation_damage(game, retained, "B")
                self.assertEqual(1, ability.context[SCALAR_REFERENCE_CONTEXT]["source"]["mutation_count"])

                self.mutate(game, second, retained)
                game = self.choose_merge(game, "top")
                retained = game.state.cards[root.object_id]
                self.assertEqual(incarnation, retained.logical_object_id)
                self.assertEqual(2, retained.permanent_composition.topology.mutation_count)
                self.assertEqual([ability.ref], [row.ref for row in game.state.stack])
                if depart:
                    self.cast_for(game, "A", blink, [retained.ref])
                    self.assertEqual("semantic.choice", self.resolve(game).kind)
                    self.assertEqual(["pilot:A"], game.pending_principals())
                    context = game.packet("pilot:A", full=True)["decision"]["ctx"]
                    self.assertEqual("composition_departure_order", context["operation"])
                    order = [root.ref, first.ref, second.ref]
                    self.assertEqual(set(order), {row["id"] for row in context["objects"]})
                    game = self.replay(game, load=True)
                    ordered = game.act("pilot:A", {"action_id": "choose", "cards": order})
                    self.assertTrue(ordered.ok, ordered.summary)
                    returned = game.state.cards[root.object_id]
                    self.assertNotEqual(incarnation, returned.logical_object_id)
                    self.assertIsNone(returned.permanent_composition)
                    saved = game.state.stack[-1].context[SCALAR_REFERENCE_CONTEXT]["source"]
                    self.assertEqual((incarnation, 2), (saved["logical_object_id"], saved["mutation_count"]))
                for seat in "ABD":
                    self.assertNotIn("private-mutate-control-hand", json.dumps(game.packet("pilot:"+seat, full=True)))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(38, game.state.players["B"].life)
                self.replay(game, load=True)

    def test_actual_porcuparrot_without_mutation_taps_and_deals_zero_with_replay(self):
        game = self.session(7302110)
        bird = self.add(game.engine, "Porcuparrot")
        self.add(game.engine, "Fervor")
        self.prepare(game)
        self.checkpoint(game)
        self._activate_mutation_damage(game, bird, "B")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players["B"].life)
        self.assertTrue(game.state.cards[bird.object_id].tapped)
        self.assertFalse(any(event.code == "effect.damage" for event in game.state.events))
        self.replay(game, load=True)

    def test_porcuparrot_damage_requires_the_exact_scalar_tap_and_target_scope(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.source_mutation_damage import source_mutation_damage_effect
        from quorune.scalar_effect_amount_model import SOURCE_MUTATION_COUNT_CAPABILITY

        record = self.db.lookup("Porcuparrot", fuzzy=False)
        game = self.session(7302120)
        bird = self.add(game.engine, "Porcuparrot")
        self.assert_closed(game, bird)
        programs = game.engine.semantics.programs_for_oracle(record.oracle_id)
        program, = (item for item in programs if SOURCE_MUTATION_COUNT_CAPABILITY in item.capability_dependencies)
        self.assertEqual((source_mutation_damage_effect(),), tuple(program.effects))
        self.assertTrue(any(item.event == "mutate.cast" or "casting.mutate.fixed_mana" in item.capability_dependencies
                            for item in programs))
        for changes in (
            {"active_zone": "graveyard"},
            {"cost_schema": {**program.cost_schema, "tap_source": 1}},
            {"target_schema": {**program.target_schema, "count": 2}},
            {"effects": ({**program.effects[0], "amount": {**program.effects[0]["amount"], "coefficient": 2}},)},
        ):
            with self.subTest(changes=changes):
                binding = bind_semantic_program_runtime(replace(program, **changes), capability_registry=self.registry,
                                                        profile="commander_review")
                self.assertFalse(binding["strict"])
        with patch("quorune.compiler.source_mutation_damage.source_mutation_damage_activation", return_value=None):
            ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertNotEqual("exact", ir.status)

    def test_actual_composed_departure_ignores_counter_replacement_without_counter_event(self):
        session = self.session(73030002)
        body = self.add(session.engine, "Grizzly Bears", ref="departure-body")
        heron = self.add(session.engine, "Dreamtail Heron", zone="hand")
        destroy = self.add(session.engine, "Doom Blade", seat="B", zone="hand")
        replacement = self.add(session.engine, "Branching Evolution")
        for card in (body, heron, destroy, replacement):
            self.assert_closed(session, card)
        self.prepare(session, mana={"C": 3, "U": 1})
        session.state.players["B"].mana_pool.update({"C": 1, "B": 1})
        self.checkpoint(session)
        self.mutate(session, heron, body)
        session = self.choose_merge(session, "bottom")
        self.assertIsNone(self.resolve(session))
        self.cast(session, "B", destroy, [body.ref])
        decision = self.resolve(session)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        offered = session.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual("composition_departure_order", offered["operation"])
        order = [body.ref, heron.ref]
        self.assertEqual(set(order), {row["id"] for row in offered["objects"]})
        command = {"action_id": "choose", "cards": order}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        for card in (body, heron):
            self.assertEqual("graveyard", session.state.cards[card.object_id].zone)
            self.assertFalse(session.state.cards[card.object_id].counters)
        self.assertEqual("battlefield", session.state.cards[replacement.object_id].zone)
        self.replay(session, load=True)

    def _complete_public_departure_order(self, session, chooser, cards):
        decision = self.resolve(session)
        self.assertEqual(("semantic.choice", [chooser]), (decision.kind, decision.actors))
        context = session.packet("pilot:" + chooser, full=True)["decision"]["ctx"]
        self.assertEqual("composition_departure_order", context["operation"])
        self.assertEqual({card.ref for card in cards}, {row["id"] for row in context["objects"]})
        accepted = session.act("pilot:" + chooser, {"action_id": "choose", "cards": [card.ref for card in cards]})
        self.assertTrue(accepted.ok, accepted.summary)

    def test_nim_paid_merged_return_selects_one_actual_returned_creature_and_replays(self):
        session = self.session(730_303_710)
        body = self.add(session.engine, "Grizzly Bears")
        part = self.add(session.engine, "Dreamtail Heron", zone="hand")
        equipment = self.add(session.engine, "Nim Deathmantle")
        removal = self.add(session.engine, "Murder", seat="B", zone="hand")
        for card in (body, part, equipment, removal):
            self.assert_closed(session, card)
        self.prepare(session, mana={"C": 7, "U": 1})
        session.state.players["B"].mana_pool.update({"C": 1, "B": 2})
        self.checkpoint(session)
        self.mutate(session, part, body)
        session = self.choose_merge(session, "bottom")
        self.assertIsNone(self.resolve(session))
        self.cast(session, "B", removal, [body.ref])
        self._complete_public_departure_order(session, "A", (body, part))

        payment = self.resolve(session)
        self.assertEqual(("semantic.choice", ["A"]), (payment.kind, payment.actors))
        accepted = session.act("pilot:A", {"action_id": "choose", "pay": True})
        self.assertTrue(accepted.ok, accepted.summary)
        decision = session.state.pending_decision
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        self.assertEqual("choice.attachment.death-return-results.v1", decision.continuation["handler_id"])
        view = session.packet("pilot:A", full=True)["decision"]
        action = next(row for row in view["legal_actions"] if row["id"] == "choose")
        self.assertEqual("objects", action["choice_schema"]["field"])
        self.assertEqual({body.ref, part.ref}, set(action["choice_schema"]["legal_refs"]))
        self.assertEqual("battlefield", session.state.cards[body.object_id].zone)
        self.assertEqual("battlefield", session.state.cards[part.object_id].zone)
        choice = {"action_id": "choose", "objects": [part.ref]}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:B", choice).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        accepted = session.act("pilot:A", choice)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(part.object_id, session.state.cards[equipment.object_id].attached_to)
        self.replay(session, load=True)

    def test_merged_library_shuffle_moves_every_surviving_original_component(self):
        for remove_root in (False, True):
            with self.subTest(remove_root=remove_root):
                session = self.session(730_303_200 + remove_root)
                root = self.add(session.engine, "Alabaster Dragon")
                part = self.add(session.engine, "Dreamtail Heron", zone="hand")
                removal = self.add(session.engine, "Murder", seat="B", zone="hand")
                unrelated = self.add(session.engine, "Generic Bound Body", zone="graveyard")
                exile = self.add(session.engine, "Public Grave Exile", seat="C", zone="hand") if remove_root else None
                for card in (root, part, removal, unrelated, *((exile,) if exile is not None else ())):
                    self.assert_closed(session, card)
                self.prepare(session, mana={"C": 3, "U": 1})
                session.state.players["B"].mana_pool.update({"C": 1, "B": 2})
                session.state.players["C"].mana_pool["B"] = 1
                self.checkpoint(session)
                self.mutate(session, part, root)
                session = self.choose_merge(session, "bottom")
                self.assertIsNone(self.resolve(session))
                self.cast(session, "B", removal, [root.ref])
                self._complete_public_departure_order(session, "A", (root, part))
                for card in (root, part):
                    self.assertEqual("graveyard", session.state.cards[card.object_id].zone)
                if exile is not None:
                    self.cast(session, "C", exile, [root.ref])
                    self.resolve_top(session)
                    self.assertEqual("exile", session.state.cards[root.object_id].zone)
                self.assertIsNone(self.resolve(session))
                self.assertEqual("library", session.state.cards[part.object_id].zone)
                self.assertEqual("exile" if remove_root else "library", session.state.cards[root.object_id].zone)
                self.assertEqual("graveyard", session.state.cards[unrelated.object_id].zone)
                self.replay(session, load=True)

    def test_merged_exile_rejects_changed_principal_before_either_component_moves(self):
        from dataclasses import replace
        from quorune.composition_departure_batch import prepare_composition_departure_batch
        from quorune.composition_departure_commit import commit_prepared_composition_departures
        from quorune.errors import GameRuleError
        from quorune.zone_transitions import ZoneTransitionOwner

        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                session, root, part, *_ = self.scene(401_473_031)
                self.mutate(session, part, root)
                session = self.choose_merge(session, "bottom", load=True)
                self.assertIsNone(self.resolve(session))
                owner = ZoneTransitionOwner(session.engine)
                batch = prepare_composition_departure_batch(
                    owner, ((root.object_id, "exile"),), actor="C", reason="exile merged creature",
                )
                group, = batch.groups
                self.assertEqual("C", group.subject.ordering_actor)
                order = (part.ref, root.ref) if reverse else (root.ref, part.ref)
                # An internally consistent replay can still lie about who ordered the exile.
                forged = replace(group.subject, ordering_actor="A")
                altered = replace(
                    batch, request=replace(batch.request, subjects=(forged,)),
                    groups=(replace(group, subject=forged),),
                )
                before = authoritative_state_hash(session.state)
                with self.assertRaises(GameRuleError):
                    commit_prepared_composition_departures(owner, altered.with_orders((order,)))
                self.assertEqual(before, authoritative_state_hash(session.state))
                # Transaction rollback may replace the object store. Prepare against the restored state.
                fresh = prepare_composition_departure_batch(
                    owner, ((root.object_id, "exile"),), actor="C", reason="exile merged creature",
                )
                moved = commit_prepared_composition_departures(owner, fresh.with_orders((order,)))
                self.assertEqual(order, tuple(card.ref for card in moved))
                self.assertEqual({"exile"}, {card.zone for card in moved})
                self.assertLess(moved[0].zone_timestamp, moved[1].zone_timestamp)
                self.assertEqual(order[-1], max(moved, key=lambda card: card.zone_timestamp).ref)


    def test_merged_fixed_library_placement_uses_controller_then_private_owner_order(self):
        session = self.session(401_473_030)
        engine = session.engine
        root = self.add(engine, "God-Eternal Oketra", seat="B")
        engine.change_control(root.object_id, "A")
        part = self.add(engine, "Dreamtail Heron", seat="B", zone="hand")
        removal = self.add(engine, "Murder", seat="C", zone="hand")
        for card in (root, part, removal):
            self.assert_closed(session, card)
        self.prepare(session, actor="B", active="B", mana={"C": 3, "U": 1})
        session.state.players["C"].mana_pool.update({"C": 1, "B": 2})
        self.checkpoint(session)
        self.mutate(session, part, root, actor="B")
        session = self.choose_merge(session, "bottom", actor="B")
        self.assertIsNone(self.resolve(session))
        previous = list(reversed(session.state.players["B"].zones["library"]))
        controller_library = list(session.state.players["A"].zones["library"])
        self.cast(session, "C", removal, [root.ref])
        self._complete_public_departure_order(session, "B", (root, part))
        decision = self.resolve(session)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        apply = {"action_id": "choose", "choice": "apply"}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:B", apply).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        applied = session.act("pilot:A", apply)
        self.assertTrue(applied.ok, applied.summary)
        decision = session.state.pending_decision
        self.assertEqual(("semantic.choice", ["B"]), (decision.kind, decision.actors))
        owner_view = session.packet("pilot:B", full=True)["decision"]["ctx"]
        observer = session.packet("pilot:A", full=True).get("decision") or {}
        self.assertEqual({root.ref, part.ref}, {row["id"] for row in owner_view["objects"]})
        self.assertNotIn("objects", observer.get("ctx", {}))
        order = {"action_id": "choose", "cards": [part.ref, root.ref]}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", order).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        ordered = session.act("pilot:B", order)
        self.assertTrue(ordered.ok, ordered.summary)
        self.assertIsNone(self.resolve(session))
        expected = [*previous[:2], part.object_id, root.object_id, *previous[2:]]
        self.assertEqual(expected, list(reversed(session.state.players["B"].zones["library"])))
        self.assertEqual(controller_library, session.state.players["A"].zones["library"])
        for card in (root, part):
            self.assertEqual(["B"], session.state.cards[card.object_id].known_to)
        self.replay(session, load=True)

    def scene(self,seed,*,source='Dreamtail Heron',actor='A',foreign_exile=False,copier=None):
        s=self.session(seed);engine=s.engine
        root=self.add(engine,'Grizzly Bears',ref='retained-mutate-creature')
        root.counters['+1/+1']=1
        first=self.add(engine,source,zone='exile' if foreign_exile else 'hand',ref='mutating-original-one')
        second=self.add(engine,'Dreamtail Heron',zone='hand',ref='mutating-original-two')
        human=self.add(engine,'Elite Vanguard',ref='human-mutate-boundary')
        changeling=self.add(engine,'Universal Automaton',ref='all-types-mutate-boundary')
        foreign=self.add(engine,'Grizzly Bears',seat='B',ref='other-owner-mutate-boundary')
        control=self.add(engine,'Act of Treason',seat='C',zone='hand',ref='actual-mutate-control')
        self.add(engine,'Vedalken Orrery',seat='C',ref='actual-control-timing')
        warden=self.add(engine,'Soul Warden',seat='D',ref='actual-entry-observer')
        self.add(engine,'Counterspell',seat='C',zone='hand',ref='private-mutate-control-hand')
        blink=self.add(engine,'Cloudshift',seat='C',zone='hand',ref='actual-mutate-blink')
        if copier is not None:
            copy_source=self.add(engine,'Thurid, Mare of Destiny',seat=copier,ref='actual-mutating-spell-copier')
            self.assert_closed(s,copy_source)
        self.add(engine,'Counterspell',seat='B',zone='hand',ref='actual-counter-mutate-original')
        self.prepare(s,actor=actor,active=actor,mana={'C':30,'U':10,'G':10,'W':10})
        s.state.players['C'].mana_pool.update({'C':20,'R':3,'W':3,'U':3})
        if actor!='B':s.state.players['B'].mana_pool.update({'U':3})
        if foreign_exile:
            from quorune.impulse_access import grant_temporary_cast_permission
            from quorune.impulse_access_model import TemporaryCastPermissionGrant,ImpulseAccessDuration
            grant_temporary_cast_permission(engine,card=first,
                grant=TemporaryCastPermissionGrant(actor,ImpulseAccessDuration.END_OF_TURN,None,False,
                    'Prepared existing foreign-card cast permission'),reason='Mutate permission fixture')
        self.assert_closed(s,first);self.assert_closed(s,second)
        self.assert_closed(s,control);self.assert_closed(s,warden)
        self.checkpoint(s)
        return s,root,first,second,(human,changeling,foreign),control,blink,warden

    def mutate(self,s,source,target,*,boundaries=(),actor='A',requirements=None,payment=None):
        self.priority(s,actor);source=s.state.cards[source.object_id]
        action=self.action(s,actor,source)
        options=[row for row in action['cost_options'] if row['id'].startswith('mutate')]
        if requirements is None:self.assertEqual(1,len(options),action)
        else:
            self.assertEqual(3,len(options),action)
            options=[row for row in options if all(row['requirements'][key]==value for key,value in requirements.items())]
            self.assertEqual(1,len(options),action)
        command={'action_id':action['id'],'cost_option':options[0]['id'],'targets':[target.ref],
            'pay':'manual' if payment is not None else 'auto'}
        if payment is not None:command['payment']=payment
        before=authoritative_state_hash(s.state)
        self.assertFalse(s.act('pilot:C',command).ok)
        self.assertEqual(before,authoritative_state_hash(s.state))
        for invalid in boundaries:
            self.assertFalse(s.act('pilot:'+actor,{**command,'targets':[invalid.ref]}).ok,invalid.printed_name)
            self.assertEqual(before,authoritative_state_hash(s.state))
        result=s.act('pilot:'+actor,command);self.assertTrue(result.ok,result.summary)
        item=next(item for item in s.state.stack if item.card_object_id==source.object_id)
        self.assertEqual(options[0]['id'],item.context['cost_option'])
        self.assertEqual([target.ref],item.targets)
        return item

    def choose_merge(self,s,position,*,load=False,actor='A'):
        self.until(s,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.choice')
        self.assertEqual([actor],s.state.pending_decision.actors)
        command={'action_id':'choose','choice':position};before=authoritative_state_hash(s.state)
        self.assertFalse(s.act('pilot:C',command).ok)
        self.assertEqual(before,authoritative_state_hash(s.state))
        self.assertFalse(s.act('pilot:'+actor,{'action_id':'choose','choice':'middle'}).ok)
        self.assertEqual(before,authoritative_state_hash(s.state))
        for seat in 'ABD':
            self.assertNotIn('private-mutate-control-hand',json.dumps(s.packet('pilot:'+seat,full=True)))
        if load:s=self.replay(s,load=True)
        result=s.act('pilot:'+actor,command);self.assertTrue(result.ok,result.summary)
        return s

    def test_actual_merge_retains_controller_and_duplicate_mutation_abilities_after_pending_load(self):
        s,root,first,second,boundaries,control,blink,warden=self.scene(702140001)
        # Retain the private ordering checkpoint used by older saved games.
        s.state.config.identical_trigger_order_version = None
        self.checkpoint(s)
        self.cast(s,'C',control,[root.ref]);self.assertIsNone(self.resolve(s))
        root=s.state.cards[root.object_id]
        self.assertEqual(('A','C'),(root.owner,root.controller))
        incarnation=root.logical_object_id;entered=root.entered_battlefield_turn_sequence
        initial_hand=len(s.state.players['C'].zones['hand']);initial_life=s.state.players['D'].life
        self.mutate(s,first,root,boundaries=boundaries)
        s=self.choose_merge(s,'bottom',load=True)
        self.assertIsNone(self.resolve(s))
        retained=s.state.cards[root.object_id]
        self.assertEqual((incarnation,'C',entered),(retained.logical_object_id,retained.controller,retained.entered_battlefield_turn_sequence))
        self.assertEqual(1,retained.counters['+1/+1'])
        self.assertEqual(1,retained.permanent_composition.topology.mutation_count)
        self.assertEqual('Grizzly Bears',s.engine._effective_card_data(retained)['name'])
        self.assertIn('flying',s.engine._combat_keywords(retained))
        self.assertEqual(initial_hand+1,len(s.state.players['C'].zones['hand']))
        self.assertEqual(initial_life,s.state.players['D'].life,'A merge does not trigger an actual Soul Warden')
        self.assertNotIn(first.object_id,s.state.cards)
        self.mutate(s,second,retained)
        s=self.choose_merge(s,'top')
        self.assertEqual('trigger.order',s.state.pending_decision.kind)
        self.assertEqual(['C'],s.state.pending_decision.actors)
        refs=[row['id'] for row in s.packet('pilot:C',full=True)['decision']['ctx']['triggers']]
        self.assertEqual(2,len(refs));self.assertEqual(2,len(set(refs)))
        before=authoritative_state_hash(s.state)
        self.assertFalse(s.act('pilot:A',{'action_id':'order','triggers':refs}).ok)
        self.assertEqual(before,authoritative_state_hash(s.state))
        result=s.act('pilot:C',{'action_id':'order','triggers':refs});self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(s))
        retained=s.state.cards[root.object_id]
        self.assertEqual((incarnation,'C',entered),(retained.logical_object_id,retained.controller,retained.entered_battlefield_turn_sequence))
        self.assertEqual(2,retained.permanent_composition.topology.mutation_count)
        self.assertEqual('Dreamtail Heron',s.engine._effective_card_data(retained)['name'])
        self.assertEqual((4,5),(s.engine._numeric_stat(retained.object_id,'power'),s.engine._numeric_stat(retained.object_id,'toughness')))
        self.assertEqual(initial_hand+3,len(s.state.players['C'].zones['hand']),
            'Both inherited Heron occurrences trigger after the second legitimate mutation')
        self.assertEqual(initial_life,s.state.players['D'].life)
        self.assertEqual(3,len(retained.permanent_composition.parts))
        row = next(row for row in s.packet('spectator', full=True)['state']['players']['C']['bf']
                   if row['id'] == retained.ref)
        parts = row['display_v1']['components']
        self.assertEqual(['Dreamtail Heron', 'Grizzly Bears', 'Dreamtail Heron'], [part['n'] for part in parts])
        self.assertTrue(all(set(part) == {'n', 'o', 'k', 't', 'm'} for part in parts))
        self.assertIn('Flying', parts[-1]['k'])
        self.replay(s,load=True)

    def test_actual_blink_invalidates_incarnation_and_mutating_spell_enters_under_spell_control(self):
        s,root,source,_second,boundaries,control,blink,warden=self.scene(702140002,source='Sea-Dasher Octopus')
        self.cast(s,'C',control,[root.ref]);self.assertIsNone(self.resolve(s))
        incarnation=s.state.cards[root.object_id].logical_object_id
        life=s.state.players['D'].life
        self.mutate(s,source,root,boundaries=boundaries)
        self.cast(s,'C',blink,[root.ref]);self.resolve_top(s)
        self.assertNotEqual(incarnation,s.state.cards[root.object_id].logical_object_id)
        self.assertEqual('C',s.state.cards[root.object_id].controller)
        self.assertIsNone(self.resolve(s))
        original=s.state.cards[source.object_id]
        self.assertEqual(('battlefield','A'),(original.zone,original.controller))
        self.assertIsNone(original.permanent_composition)
        self.assertIsNone(s.state.cards[root.object_id].permanent_composition)
        self.assertEqual(life+2,s.state.players['D'].life,'Blink entry and ordinary fallback entry each trigger Soul Warden')
        self.replay(s,load=True)

    def test_actual_foreign_card_cast_keeps_card_owner_but_copy_uses_its_creator(self):
        s,root,source,_second,boundaries,control,_blink,_warden=self.scene(702140003,
            source='Majestic Auricorn',actor='B',foreign_exile=True,copier='B')
        self.cast(s,'C',control,[root.ref]);self.assertIsNone(self.resolve(s))
        life_c=s.state.players['C'].life;life_d=s.state.players['D'].life
        item=self.mutate(s,source,root,boundaries=boundaries,actor='B')
        self.assertEqual(('A','B'),(s.state.cards[source.object_id].owner,item.controller))
        self.until(s,lambda s:any(item.kind=='spell_copy' for item in s.state.stack))
        copied=next(item for item in s.state.stack if item.kind=='spell_copy')
        copied_id=copied.card_object_id
        self.assertEqual(('B','B'),(s.state.cards[copied_id].owner,copied.controller))
        self.assertEqual(item.context['mutate_payment'],copied.context['mutate_payment'])
        s=self.choose_merge(s,'bottom',actor='B')
        self.assertIsNone(self.resolve(s))
        copy=s.state.cards[copied_id];retained=s.state.cards[root.object_id]
        self.assertEqual(('battlefield','B',True),(copy.zone,copy.controller,copy.is_token))
        self.assertIsNone(copy.permanent_composition,'The B-owned copy cannot merge with the A-owned target')
        self.assertEqual(('A','C'),(retained.owner,retained.controller))
        self.assertEqual(1,retained.permanent_composition.topology.mutation_count)
        self.assertEqual(life_c+4,s.state.players['C'].life,'Only the original spell legitimately mutates')
        self.assertEqual(life_d+1,s.state.players['D'].life,'Only the illegal-target copy enters the battlefield')
        self.replay(s,load=True)

    def test_actual_countered_original_still_has_a_legal_mutating_copy_that_becomes_the_top_token(self):
        s,root,source,_second,boundaries,control,_blink,_warden=self.scene(702140004,
            source='Majestic Auricorn',copier='A')
        self.cast(s,'C',control,[root.ref]);self.assertIsNone(self.resolve(s))
        incarnation=s.state.cards[root.object_id].logical_object_id
        life_c=s.state.players['C'].life;life_d=s.state.players['D'].life
        original=self.mutate(s,source,root,boundaries=boundaries)
        counter=s.state.cards['fixture:actual-counter-mutate-original']
        self.assert_closed(s,counter);self.cast(s,'B',counter,[original.ref]);self.resolve_top(s)
        self.assertEqual('graveyard',s.state.cards[source.object_id].zone)
        s=self.choose_merge(s,'top');self.assertIsNone(self.resolve(s))
        retained=s.state.cards[root.object_id]
        self.assertEqual((incarnation,'C',True),(retained.logical_object_id,retained.controller,retained.is_token))
        self.assertEqual(1,retained.permanent_composition.topology.mutation_count)
        self.assertEqual(2,len(retained.permanent_composition.parts))
        self.assertTrue(retained.permanent_composition.topology.components[0].is_token)
        self.assertEqual('Majestic Auricorn',s.engine._effective_card_data(retained)['name'])
        self.assertEqual(life_c+4,s.state.players['C'].life)
        self.assertEqual(life_d,s.state.players['D'].life,'The copied mutating spell merges without an entry')
        self.replay(s,load=True)

    def test_actual_mixed_hybrid_mutate_cost_uses_selected_payment_and_only_created_beast_enters(self):
        s,root,source,_second,boundaries,control,_blink,_warden=self.scene(702140005,source='Trumpeting Gnarr')
        self.cast(s,'C',control,[root.ref]);self.assertIsNone(self.resolve(s))
        before=dict(s.state.players['A'].mana_pool);life_d=s.state.players['D'].life
        item=self.mutate(s,source,root,boundaries=boundaries,requirements={'GENERIC':3,'G':1,'U':1},
            payment={'C':3,'G':1,'U':1})
        for symbol,amount in {'C':3,'G':1,'U':1}.items():
            self.assertEqual(before[symbol]-amount,s.state.players['A'].mana_pool[symbol])
        self.assertEqual(('U','G'),item.mana_colors_spent)
        s=self.choose_merge(s,'bottom');self.assertIsNone(self.resolve(s))
        beasts=[card for card in s.state.cards.values() if card.zone=='battlefield' and card.is_token
            and card.controller=='C' and s.engine._effective_card_data(card)['name']=='Beast Token']
        self.assertEqual(1,len(beasts));self.assertEqual(life_d+1,s.state.players['D'].life)
        self.assertEqual(1,s.state.cards[root.object_id].permanent_composition.topology.mutation_count)
        self.replay(s,load=True)

    def test_actual_source_counter_mutations_affect_retained_object_and_never_its_blinked_incarnation(self):
        s,root,source,_second,boundaries,control,blink,_warden=self.scene(702140006,source='Glowstone Recluse')
        second=self.add(s.engine,'Vulpikeet',zone='hand',ref='actual-counter-second-mutation')
        self.assert_closed(s,second);self.checkpoint(s)
        self.cast(s,'C',control,[root.ref]);self.assertIsNone(self.resolve(s))
        original=s.state.cards[root.object_id].logical_object_id
        self.mutate(s,source,root,boundaries=boundaries)
        s=self.choose_merge(s,'bottom',load=True);self.assertIsNone(self.resolve(s))
        retained=s.state.cards[root.object_id]
        self.assertEqual((original,'C',3),(retained.logical_object_id,retained.controller,retained.counters['+1/+1']))
        ledger=s.state.spell_resolution_name_ledger
        self.assertFalse(ledger.pending)
        self.assertTrue(ledger.history.has_same_name_resolution('A',('Glowstone Recluse',)))
        self.assertFalse(ledger.history.has_same_name_resolution('C',('Glowstone Recluse',)))
        self.assertEqual((5,5),(s.engine._numeric_stat(retained.object_id,'power'),s.engine._numeric_stat(retained.object_id,'toughness')))
        self.mutate(s,second,retained);s=self.choose_merge(s,'bottom')
        self.assertEqual('trigger.order',s.state.pending_decision.kind)
        self.assertEqual(['C'],s.state.pending_decision.actors)
        refs=[row['id'] for row in s.packet('pilot:C',full=True)['decision']['ctx']['triggers']]
        self.assertEqual(2,len(refs))
        result=s.act('pilot:C',{'action_id':'order','triggers':refs});self.assertTrue(result.ok,result.summary)
        self.cast(s,'C',blink,[root.ref]);decision=self.resolve(s)
        self.assertEqual('semantic.choice',decision.kind)
        self.assertEqual(['C'],decision.actors)
        context=s.packet('pilot:C',full=True)['decision']['ctx']
        self.assertEqual('composition_departure_order',context['operation'])
        order=[root.ref,source.ref,second.ref]
        self.assertEqual(set(order),{row['id'] for row in context['objects']})
        result=s.act('pilot:C',{'action_id':'choose','cards':order});self.assertTrue(result.ok,result.summary)
        self.assertNotEqual(original,s.state.cards[root.object_id].logical_object_id)
        self.settle(s)
        for object_id in (root.object_id,source.object_id,second.object_id):
            self.assertEqual(('battlefield','C'),(s.state.cards[object_id].zone,s.state.cards[object_id].controller))
            self.assertEqual(0,s.state.cards[object_id].counters.get('+1/+1',0))
        self.replay(s,load=True)
