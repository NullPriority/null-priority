import json
from unittest.mock import patch
from quorune.rules import exile_count_reveal as owner
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
import unittest
from dataclasses import replace
from inherited_composition_fixture import InheritedNativeFixture
from quorune.oracle_ir import compile_oracle_card
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


class ExileCountRevealTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='cards.sqlite3',
        sources=('bound-effect-program-cards.json', 'precons-wave5-cards.json'),
        deck_name='Reveal',
    )

    def test_only_next_end_step(self):
        record = self.db.lookup('Synthetic Destiny',fuzzy=False)
        opts = dict(capability_registry=self.registry,capability_profile='commander_review')
        self.assertEqual('exact',compile_oracle_card(record,**opts).status)
        mutant = replace(record,oracle_text=record.oracle_text.replace('next end step','next upkeep'))
        self.assertNotEqual('exact',compile_oracle_card(mutant,**opts).status)

    def test_exile_then_reveal_and_replay(self):
        game = self.session(999741)
        spell = self.add(game.engine,'Synthetic Destiny',zone='hand')
        own = self.add(game.engine,'Generic Bound Body',zone='battlefield',ref='own')
        other = self.add(game.engine,'Generic Bound Body',seat='B',zone='battlefield',ref='other')
        lower = self.add(game.engine,'Generic Bound Body',zone='library',ref='lower')
        hit = self.add(game.engine,'Generic Bound Body',zone='library',ref='hit')
        miss = self.add(game.engine,'Generic Bound Plains',zone='library',ref='miss')
        scenario.prepare_checkpoint(self, game, spell, mana={'C':4,'U':2})
        self.priority(game,'A')
        command = {'action_id':'cast:'+spell.ref,'pay':'auto'}
        assert_rejected_action_preserves_state_hash(self, game, 'pilot:B', command)
        self.assertTrue(game.act('pilot:A',command).ok)
        self.assertIsNone(self.resolve(game))
        self.assertEqual('exile',game.state.cards[own.object_id].zone)
        self.assertEqual('battlefield',game.state.cards[other.object_id].zone)
        self.assertEqual('library',game.state.cards[hit.object_id].zone)
        game = self.replay(game,load=True)
        self.until(game,lambda s:s.state.step=='end_step' and bool(s.state.stack))
        self.assertIsNone(self.resolve(game))
        self.assertEqual('battlefield',game.state.cards[hit.object_id].zone)
        for card in (lower,miss):
            self.assertEqual('library',game.state.cards[card.object_id].zone)
        self.assertEqual('exile',game.state.cards[own.object_id].zone)
        self.replay(game,load=True)


class ImmediateCountedExileTests(InheritedNativeFixture, unittest.TestCase):
    """CR 608.2c, 608.2h, 701.20 and 701.24. Use ordinary issued spell actions."""

    oracle_id = "b133129d-1ffb-4b78-9f5b-852d163cc9b7"

    @classmethod
    def setUpClass(cls):
        from common import resolve_pinned_card_db
        from fixture_db_support import attach_fixture_db_deck

        attach_fixture_db_deck(
            cls, resolve_pinned_card_db(), "Counted creature reveal",
            commander="Isamaru, Hound of Konda", land="Plains", land_count=30,
        )

    tearDownClass = native_fixture.native_database_teardown(temporary_attribute=None)

    def _game(self, seed, names, *, exact=False):
        game = self.session(seed)
        spell = self.add(game.engine, "Mass Polymorph", zone="hand", ref="counted-spell")
        self.assertEqual(self.oracle_id, spell.oracle_id)
        self.assert_closed(game, spell)
        if exact:
            for oid in tuple(game.state.players["A"].zones["library"]):
                game.engine.move_card(oid, "exile", log=False)
        cards = []
        for index, name in reversed(tuple(enumerate(names))):
            cards.insert(0, self.add(game.engine, name, zone="library", ref=f"prefix-{index}"))
        return game, spell, cards

    def _cast(self, game, spell):
        offer = self.action(game, "A", spell)
        self.assertEqual("cast:" + spell.ref, offer["id"])
        payment = {"C": 5, "U": 1}
        command = {"action_id": offer["id"], "pay": "manual", "payment": payment}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "payment": {"C": 5}})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        item, = game.state.stack
        self.assertEqual((spell.object_id, self.oracle_id + ":spell:front"), (item.card_object_id, item.semantic_key))
        self.assertFalse(item.targets)
        self.assertFalse(item.context.get("dynamic_effects"))
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertEqual("priority", game.state.pending_decision.kind)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        return item.ref

    def _events(self, game, start, kind):
        return [row for row in game.state.events[start:] if row.code == kind]

    def _verify_prefix(self, game, start, prefix, library, *, finished=True):
        reveals = self._events(game, start, "library.reveal")
        self.assertEqual(int(bool(prefix)), len(reveals))
        if prefix:
            reveal, = reveals
            self.assertEqual([card.ref for card in prefix], [r["ref"] for r in reveal.details["cards"]])
            self.assertEqual([card.printed_name for card in prefix], [r["name"] for r in reveal.details["cards"]])
        shuffles = self._events(game, start, "library.shuffle")
        self.assertEqual(int(finished), len(shuffles))
        if finished:
            self.assertEqual("A", shuffles[0].actor)
            if prefix:
                self.assertLess(reveals[0].event_id, shuffles[0].event_id)
        self.assertCountEqual(library, game.state.players["A"].zones["library"])
        self.assertFalse(any(t.active and t.event_kind == "step.begin" for t in game.state.delayed_triggers))

    def _order(self, game, refs):
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        decision = game.packet("pilot:A", full=True)["decision"]
        schema = decision["ctx"]["legal_actions"][0]["choice_schema"]
        self.assertEqual("earliest_first", schema["order"])
        self.assertCountEqual(refs, schema["legal_refs"])
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        command = {"action_id": "choose", "cards": list(reversed(refs))}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        for bad in (refs[:1], [refs[0]] * len(refs), [*refs[:-1], "not-in-the-batch"]):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "cards": bad})
        for field, supplied in (("count", 9), ("player", "B")):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, field: supplied})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)

    def test_cast_exile_controller_and_token_receipt(self):
        game, spell, top = self._game(6118140, ["Grizzly Bears"] * 4 + ["Hill Giant"])
        borrowed = self.add(game.engine, "Ornithopter", seat="B", ref="borrowed")
        game.engine.change_control(borrowed.object_id, "A", reason="Control differs from ownership")
        rival = self.add(game.engine, "Walking Corpse", seat="B")
        idle = self.add(game.engine, "Hill Giant", ref="phased")
        idle.phased_out = True
        artifact = self.add(game.engine, "Sol Ring")
        land = self.add(game.engine, "Mutavault")
        alarm = self.add(game.engine, "Raise the Alarm", zone="hand")
        scenario.prepare_checkpoint(self, game, alarm, land, mana={"C": 7, "W": 1, "U": 1})
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": self.action(game, "A", alarm)["id"], "pay": "manual", "payment": {"C": 1, "W": 1},
        })
        self.assertIsNone(self.resolve(game))
        tokens = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
        self.assertEqual(2, len(tokens))
        animation, = [a for a in game.engine._activated_abilities(land) if a.cost_text == "{1}"]
        self.priority(game, "A")
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": f"activate:{land.ref}:{animation.ability_id}", "pay": "manual", "payment": {"C": 1},
        })
        self.assertIsNone(self.resolve(game))
        self.assertIn("creature", game.engine._effective_type_parts(game.state.cards[land.object_id])[0])
        self.priority(game, "A")
        start = len(game.state.events)
        library = game.state.players["A"].zones["library"][:-4]
        self._cast(game, spell)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertIn(borrowed.object_id, game.state.players["B"].zones["exile"])
        self.assertEqual("exile", game.state.cards[land.object_id].zone)
        self.assertTrue(all(card.object_id not in game.state.players["A"].zones["battlefield"] for card in tokens))
        receipt = game.state.stack[-1].context[owner._RECEIPT]
        self.assertCountEqual([borrowed.object_id, land.object_id, *[t.object_id for t in tokens]],
                              [pair[0] for pair in receipt["exiled"]])
        self.assertEqual([c.ref for c in top[:4]], receipt["matches"])
        self._order(game, [c.ref for c in top[:4]])
        self.assertIsNone(self.resolve(game))
        self._verify_prefix(game, start, top[:4], library)
        for unchanged in (rival, idle, artifact):
            self.assertEqual("battlefield", game.state.cards[unchanged.object_id].zone)
        self.assertTrue(all(game.state.cards[c.object_id].zone == "battlefield" for c in top[:4]))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.until(game, lambda g: g.state.active_player == "B")
        for exiled in (borrowed, land):
            self.assertEqual("exile", game.state.cards[exiled.object_id].zone)
        self.replay(game, load=True)

    def test_reveal_count_short_zero_and_shuffle(self):
        cases = (
            ("zero", 0, ("Grizzly Bears", "Mountain"), (), 0),
            ("first", 1, ("Grizzly Bears", "Hill Giant"), (0,), 1),
            ("mixed", 2, ("Mountain", "Grizzly Bears", "Island", "Hill Giant", "Sol Ring"), (1, 3), 4),
            ("all", 2, ("Hill Giant", "Grizzly Bears"), (0, 1), 2),
            ("short", 3, ("Forest", "Hill Giant", "Island"), (1,), 3),
            ("empty", 1, (), (), 0),
            ("no-hit", 2, ("Forest", "Island"), (), 2),
        )
        done = set()
        for i, (case, count, names, indices, length) in enumerate(cases):
            with self.subTest(oracle_id=self.oracle_id, case=case):
                game, spell, cards = self._game(6118150 + i, names, exact=True)
                subjects = [self.add(game.engine, "Walking Corpse", ref=f"subject-{j}") for j in range(count)]
                scenario.prepare_checkpoint(self, game, spell, mana={"C": 5, "U": 1})
                start = len(game.state.events)
                old_count = game.state.players["A"].stats.get("shuffle_count", 0)
                self._cast(game, spell)
                pending = self.resolve(game)
                if len(indices) > 1:
                    self.assertEqual("semantic.choice", pending.kind)
                    self._order(game, [cards[j].ref for j in indices])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.assertEqual(old_count + 1, game.state.players["A"].stats["shuffle_count"])
                self.assertTrue(all(game.state.cards[c.object_id].zone == "exile" for c in subjects))
                expected = [c.object_id for j, c in enumerate(cards) if j not in indices]
                self._verify_prefix(game, start, cards[:length], expected)
                for j, c in enumerate(cards):
                    self.assertEqual("battlefield" if j in indices else "library", game.state.cards[c.object_id].zone)
                for viewer in ("pilot:B", "spectator"):
                    seen = json.dumps(game.packet(viewer, full=True))
                    for c in cards[length:]:
                        self.assertNotIn(c.ref, seen)
                self.replay(game, load=True)
                done.add((spell.oracle_id, case))
        self.assertEqual({(self.oracle_id, c[0]) for c in cases}, done)
        self.assertEqual(7, len(done))


    def test_simultaneous_entry_and_trigger_queue(self):
        game, spell, cards = self._game(6118160, ("Island", "Soul Warden", "Grizzly Bears", "Sol Ring"))
        miss, own, bear, hidden = cards
        other = self.add(game.engine, "Soul Warden", seat="B", ref="opposing-warden")
        victims = [self.add(game.engine, "Walking Corpse", ref=f"victim-{i}") for i in range(2)]
        scenario.prepare_checkpoint(self, game, spell, own, other, mana={"C": 5, "U": 1})
        start = len(game.state.events)
        life = [game.state.players[s].life for s in "ABCD"]
        library = list(game.state.players["A"].zones["library"])
        self._cast(game, spell)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self._verify_prefix(game, start, [miss, own, bear], library, finished=False)
        self.assertEqual([spell.object_id], [item.card_object_id for item in game.state.stack])
        self.assertTrue(all(game.state.cards[c.object_id].zone == "exile" for c in victims))
        for principal in ("pilot:B", "pilot:C", "spectator"):
            packet = json.dumps(game.packet(principal, full=True))
            self.assertNotIn(hidden.ref, packet)
            self.assertNotIn(hidden.printed_name, packet)
            for public in cards[:3]:
                self.assertIn(public.printed_name, packet)
        game = self.replay(game, load=True)
        self._order(game, [own.ref, bear.ref])
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        self.assertEqual(["B"], game.state.pending_decision.actors)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self._verify_prefix(game, start, cards[:3], [i for i in library if i not in (own.object_id, bear.object_id)])
        self.assertGreater(game.state.cards[own.object_id].zone_timestamp, game.state.cards[bear.object_id].zone_timestamp)
        game = self.replay(game, load=True)
        group, = [g for g in game.state.pending_trigger_batches[0].groups if g.controller == "B"]
        self.assertEqual(2, len(group.items))
        order = {"action_id": "order", "triggers": [i.ref for i in group.items]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", order)
        scenario.accepted_action(self, game.act, "pilot:B", order)
        self.assertEqual([("A", own.object_id), ("B", other.object_id), ("B", other.object_id)],
                         [(i.controller, i.source_object_id) for i in game.state.stack])
        self.assertEqual(life, [game.state.players[s].life for s in "ABCD"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual([life[0] + 1, life[1] + 2, *life[2:]], [game.state.players[s].life for s in "ABCD"])
        self.replay(game, load=True)

    def test_replacement_resume_and_countered_spell(self):
        game, spell, top = self._game(6118161, ("Mountain", "Clone", "Hill Giant"))
        subject = self.add(game.engine, "Walking Corpse")
        donor = self.add(game.engine, "Grizzly Bears", seat="B")
        scenario.prepare_checkpoint(self, game, spell, top[1], mana={"C": 5, "U": 1})
        start = len(game.state.events)
        library = list(game.state.players["A"].zones["library"])
        self._cast(game, spell)
        self.assertEqual("replacement.order", self.resolve(game).kind)
        self.assertEqual("exile", game.state.cards[subject.object_id].zone)
        self._verify_prefix(game, start, top[:2], library, finished=False)
        self.assertNotIn(top[2].ref, json.dumps(game.packet("pilot:B", full=True)))
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        pick, = [r["id"] for r in options if donor.ref in r["id"] and not r["id"].startswith("decline:")]
        command = {"action_id": "choose", "replacement": pick}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "replacement": subject.ref})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("Grizzly Bears", game.engine.display_name(top[1].object_id))
        self.assertEqual("battlefield", game.state.cards[top[1].object_id].zone)
        self.assertEqual("exile", game.state.cards[subject.object_id].zone)
        self._verify_prefix(game, start, top[:2], [oid for oid in library if oid != top[1].object_id])
        self.replay(game, load=True)
        for offset, response in enumerate(("Counterspell", "Unsummon")):
            with self.subTest(oracle_id=self.oracle_id, response=response):
                self._respond(offset, response)

    def _respond(self, offset, response):
        game, spell, top = self._game(6118162 + offset, ("Grizzly Bears", "Hill Giant"))
        kept = self.add(game.engine, "Walking Corpse")
        gone = self.add(game.engine, "Ornithopter")
        reply = self.add(game.engine, response, seat="B", zone="hand")
        game.state.players["B"].mana_pool.update(U=2)
        scenario.prepare_checkpoint(self, game, spell, reply, mana={"C": 5, "U": 1})
        start = len(game.state.events)
        library = list(game.state.players["A"].zones["library"])
        stack_ref = self._cast(game, spell)
        counter = response == "Counterspell"
        self.cast_for(game, "B", reply, [stack_ref if counter else gone.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[reply.object_id].zone)
        self.assertEqual("battlefield" if counter else "exile", game.state.cards[kept.object_id].zone)
        self.assertEqual("battlefield" if counter else "hand", game.state.cards[gone.object_id].zone)
        if counter:
            self._verify_prefix(game, start, [], library, finished=False)
        else:
            self.assertEqual("battlefield", game.state.cards[top[0].object_id].zone)
            self._verify_prefix(game, start, top[:1], library[:-1])
        self.replay(game, load=True)

    def _original(self):
        from common import register_current_fixture_programs
        from quorune.semantics import SemanticRegistry

        record = self.db.lookup("Mass Polymorph", fuzzy=False)
        self.assertEqual(self.oracle_id, record.oracle_id)
        self.assertEqual((owner.IMMEDIATE_TEXT, "{5}{U}", "Sorcery"),
                         (record.oracle_text, record.mana_cost, record.type_line))
        semantics = SemanticRegistry()
        register_current_fixture_programs(self.db, semantics, (record,), capability_registry=self.registry)
        program, = semantics.programs_for_oracle(self.oracle_id)
        self.assertEqual(owner.IMMEDIATE_TEMPLATE, program.provenance["template_id"])
        self.assertEqual([owner.IMMEDIATE_EFFECT], list(program.effects))
        self.assertTrue(owner.closed(program))
        self.assertTrue(self._bind(program)["strict"])
        return record, program

    def _bind(self, program):
        from quorune.card_programs.binding import bind_semantic_program_runtime

        return bind_semantic_program_runtime(program, capability_registry=self.registry, profile="commander_review")

    def test_reject_delayed_or_submitted_count(self):
        record, program = self._original()
        options = dict(capability_registry=self.registry, capability_profile="commander_review")
        for old, new in (("you control", "target player controls"), ("all creatures", "up to two creatures"),
                         ("that many", "three"), ("then reveal", "then at the next end step reveal"),
                         ("then shuffle", "then put"), ("your library.", "your library. Draw a card.")):
            modified = record.oracle_text.replace(old, new)
            self.assertNotEqual(modified, record.oracle_text)
            ir = compile_oracle_card(replace(record, oracle_text=modified), **options)
            self.assertNotIn(owner.IMMEDIATE_TEMPLATE, [n.template_id for f in ir.faces for n in f.nodes])
        delayed = compile_oracle_card(replace(record, oracle_text=owner.TEXT), **options)
        old_node, = delayed.faces[0].nodes
        self.assertEqual((owner.TEMPLATE, (owner.EFFECT,)), (old_node.template_id, old_node.effects))
        effects = [owner.EFFECT, {"op": "exile_all"}, {"op": owner.ENTRY}]
        effects.extend({**owner.IMMEDIATE_EFFECT, owner.IMMEDIATE_FIELD: v} for v in (True, 1.0, 2, "1"))
        effects.extend({**owner.IMMEDIATE_EFFECT, key: value} for key, value in (
            ("count", 2), ("player", "B"), ("controller", "B"), (owner.FIELD, "schedule"),
            ("optional", True), ("targets", []), ("_replacement_selections", []),
        ))
        mutants = [replace(program, effects=[e]) for e in effects]
        mutants.extend((
            replace(program, effects=[]), replace(program, effects=[*program.effects, owner.EFFECT]),
            replace(program, provenance={**program.provenance, "template_id": owner.TEMPLATE}),
            replace(program, provenance={**program.provenance, "face_id": "different"}),
            replace(program, key=program.key + ":foreign"), replace(program, target_schema={"min": 0}),
            replace(program, event_condition={"optional": True}), replace(program, active_zone="battlefield"),
        ))
        for i, changed in enumerate(mutants):
            with self.subTest(oracle_id=self.oracle_id, index=i):
                self.assertFalse(owner.closed(changed))
                self.assertFalse(self._bind(changed)["strict"])
        game, spell, _ = self._game(6118164, ())
        scenario.prepare_checkpoint(self, game, spell, actor="A", active="B", mana={"C": 5, "U": 1})
        command = {"action_id": "cast:" + spell.ref, "pay": "auto"}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)

    def test_authority_and_immediate_omission_restore(self):
        from common import ROOT
        from capability_registry_support import registry_without_cap_transitive
        from quorune.semantic_choices.defaults import default_semantic_choice_registry

        record, program = self._original()
        self.assertEqual(set(owner.IMMEDIATE_DEPS), set(program.capability_dependencies))
        checked = set()
        for key in owner.IMMEDIATE_DEPS:
            with self.subTest(oracle_id=self.oracle_id, dependency=key):
                registry = registry_without_cap_transitive(ROOT / "quorune/rules/capability-registry.json", key)
                ir = compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
                self.assertNotEqual("exact", ir.status)
                self.assertIn("capability:missing:" + key, {b for r in ir.material_residuals for b in r.blockers})
                remaining = [dep for dep in program.capability_dependencies if dep != key]
                changed = replace(program, capability_dependencies=remaining,
                    capability_closure=self.registry.closure(remaining, profile="commander_review").to_dict())
                self.assertFalse(owner.closed(changed))
                self.assertFalse(self._bind(changed)["strict"])
                checked.add(key)
        self.assertEqual(8, len(checked))
        registry = default_semantic_choice_registry()
        reduced = {k: v for k, v in registry._by_operation.items() if k != owner.ENTRY}
        self.assertEqual(len(registry._by_operation) - 1, len(reduced))
        with patch.object(registry, "_by_operation", reduced):
            self.assertFalse(owner.closed(program))
            self.assertFalse(self._bind(program)["strict"])
        self.assertTrue(self._bind(program)["strict"])
        for omit in (True, False):
            with self.subTest(oracle_id=self.oracle_id, omitted=omit):
                self._exercise_omission(omit)

    def _exercise_omission(self, omit):
        game, spell, top = self._game(6118165, ("Grizzly Bears", "Forest"))
        subject = self.add(game.engine, "Walking Corpse")
        scenario.prepare_checkpoint(self, game, spell, mana={"C": 5, "U": 1})
        start = len(game.state.events)
        library = list(game.state.players["A"].zones["library"])
        self._cast(game, spell)
        if omit:
            with patch.object(owner, "_exile_controlled", return_value=()) as absent:
                self.assertIsNone(self.resolve(game))
                absent.assert_called_once()
            self.assertEqual("battlefield", game.state.cards[subject.object_id].zone)
            self.assertEqual("library", game.state.cards[top[0].object_id].zone)
            self._verify_prefix(game, start, [], library)
        else:
            self.assertIsNone(self.resolve(game))
            self.assertEqual("exile", game.state.cards[subject.object_id].zone)
            self.assertEqual("battlefield", game.state.cards[top[0].object_id].zone)
            self._verify_prefix(game, start, top[:1], library[:-1])
            self.replay(game, load=True)
