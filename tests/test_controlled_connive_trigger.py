"""Committed creature Connive triggers independently optional fixed mana."""
import json
import scenario_protocol_fixture as scenario
from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject
import tempfile
import unittest
from pathlib import Path
from fixture_db_support import assert_original_and_native_mutation_blocks
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database
from native_database_fixture import finish_bound_native_database

TEXT=('Flying\nWhenever Ultron attacks, he connives. (Draw a card, then discard a card. If you discarded a nonland card, '
      'put a +1/+1 counter on this creature.)\nWhenever a creature you control connives, you may pay {1}. '
      'If you do, create a 2/2 colorless Robot Villain artifact creature token.')

class ControlledConniveTriggerTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,kind,cost,cmc,text='',power=None,toughness=None):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{923800+i:012d}',
                'name':name,'type_line':kind,'mana_cost':cost,'cmc':cmc,'oracle_text':text,'power':power,
                'toughness':toughness,'colors':[],'color_identity':[],'keywords':[]}
        source=row(0,'Ultron, Unlimited','Legendary Artifact Creature — Robot Villain','{1}{U}{B}',3,TEXT,'2','2')
        source.update(oracle_id='436501ca-0998-43fc-975f-87c2d34caab3',colors=['B','U'],color_identity=['B','U'],keywords=['Flying','Connive'])
        cards.extend((source,row(1,'Connive Nonland','Instant','{1}',1,'You gain 1 life.'),))
        fixture=folder/'controlled-connive.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'controlled-connive.sqlite3';build_fixture_database([fixture],database)
        finish_bound_native_database(cls, database, deck_name='Controlled Connive')

    def test_original_attacking_connive_and_controlled_payment_are_independent(self):
        assert_original_and_native_mutation_blocks(
            self,
            self.db.lookup("Ultron, Unlimited", fuzzy=False),
            "quorune.compiler.controlled_connive_trigger.native_controlled_creature_connive_payment",
            compile_fn=compile_oracle_card,
        )

    def test_own_attack_connive_and_separate_optional_payment_replay(self):
        for pay in (False,True):
            with self.subTest(pay=pay):
                game=self.session(923801+pay);source=self.add(game.engine,'Ultron, Unlimited');source.acquired_control_turn_count=-1
                card=self.add(game.engine,'Connive Nonland',zone='hand',ref='connive-private-discard')
                hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='connive-foreign-private')
                self.add(game.engine, 'Generic Bound Plains', ref='connive-payment-land')
                self.assert_closed(game,source);self.prepare(game);self.checkpoint(game)
                self.attack(game,[(source,'B')]);self.assertEqual('semantic.choice',self.resolve(game).kind)
                before=authoritative_state_hash(game.state)
                self.assertFalse(game.act('pilot:B',{'action_id':'choose','cards':[card.ref]}).ok)
                self.assertEqual(before,authoritative_state_hash(game.state));game=self.replay(game,load=True)
                result=game.act('pilot:A',{'action_id':'choose','cards':[card.ref]});self.assertTrue(result.ok,result.summary)
                self.assertEqual('semantic.choice',self.resolve(game).kind);game=self.replay(game,load=True)
                result=game.act('pilot:A',{'action_id':'choose','pay':pay});self.assertTrue(result.ok,result.summary)
                self.assertIsNone(self.resolve(game))
                robots=[c for c in game.state.cards.values() if c.is_token and c.zone=='battlefield' and c.controller=='A']
                self.assertEqual(int(pay),len(robots));self.assertEqual(1,game.state.cards[source.object_id].counters['+1/+1'])
                for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
                    self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
                self.replay(game,load=True)

    def _villain_game(self, seed, *, cast_source=False):
        from common import resolve_pinned_card_db
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry

        # The narrow Ultron fixture still owns the independent Robot controls.
        if "db" not in vars(self):
            self.db = CardDatabase(resolve_pinned_card_db())
            self.addCleanup(self.db.close)
            commander = "Isamaru, Hound of Konda"
            self.deck = DeckDefinition("Controlled connive", [
                DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
            ], [commander])
        game = self.session(seed)
        source = self.add(game.engine, "Iron Monger, Sadistic Tycoon", zone="hand" if cast_source else "battlefield")
        self.assertEqual("7324d8c0-3a30-452b-b05d-ec7b6a98666c", source.oracle_id)
        self.assert_closed(game, source)
        return game, source

    @staticmethod
    def _counters(game, *cards):
        return tuple(game.state.cards[c.object_id].counters.get("+1/+1", 0) for c in cards)

    def _connive(self, game, discard, *, seat="A"):
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", [seat]), (decision.kind, decision.actors))
        offered = game.packet("pilot:" + seat, full=True)["decision"]["legal_actions"][0]["choice_schema"]
        self.assertIn(discard.ref, offered["legal_refs"])
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            if viewer != "pilot:" + seat:
                self.assertNotIn(discard.ref, json.dumps(game.packet(viewer, full=True)))
        command = {"action_id": "choose", "cards": [discard.ref]}
        reject(self, game, "pilot:D", command)
        for refs in ([], [discard.ref, discard.ref], ["stale-ref"]):
            reject(self, game, "pilot:" + seat, {**command, "cards": refs})
        resumed = self.replay(game, load=True)
        scenario.accepted_action(self, resumed.act, "pilot:" + seat, command)
        self.assertEqual("graveyard", resumed.state.cards[discard.object_id].zone)
        return resumed

    def _pending_villain_counters(self, game, source, subject):
        trigger, = game.state.stack
        self.assertEqual(("triggered_ability", source.object_id, "A", "permanent.connives"),
                         (trigger.kind, trigger.source_object_id, trigger.controller, trigger.context["event"]))
        self.assertEqual(subject.object_id, trigger.context["conniver_object_id"])
        self.assertTrue(trigger.context["conniver_is_creature"])
        self.assertFalse(trigger.targets)
        reject(self, game, "pilot:A", {"action_id": "choose", "pay": True})

    def _villain_flying(self):
        game, source = self._villain_game(7015060)
        source.acquired_control_turn_count = -1
        ground = self.add(game.engine, "Grizzly Bears", seat="B")
        reach = self.add(game.engine, "Giant Spider", seat="B")
        scenario.prepare_checkpoint(self, game)
        self.assertIn("flying", game.engine._combat_keywords(source))
        self.attack(game, [(source, "B")])
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        reject(self, game, "pilot:B", {"action_id": "block", "blocks": {ground.ref: source.ref}})
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {reach.ref: source.ref}})
        self.until(game, lambda s: s.state.phase == "postcombat_main")
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(2, game.state.cards[reach.object_id].marked_damage)
        self.replay(game, load=True)

    def test_villain_set_after_connive(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight

        game, source = self._villain_game(7015061, cast_source=True)
        record = self.db.by_oracle_id(source.oracle_id)
        self.assertEqual(("{2}{B}", "Legendary Artifact Creature — Human Villain", "2", "2"),
                         (record.mana_cost, record.type_line, record.power, record.toughness))
        lines = ["Flying", "Whenever a creature you control connives, put a +1/+1 counter on each Villain you control."]
        self.assertEqual(lines, record.oracle_text.splitlines())
        self.assertEqual("legal", record.legalities["commander"])
        self.assertFalse(self.db.rulings(record))
        row, = semantic_preflight(self.db, DeckDefinition("Villains", [DeckEntry(record.name)], []))["cards"]
        self.assertEqual("fully_playable", row["status"], row)
        self.assertTrue(row["card_program_strict_capability_ready"])
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        nodes = ir.faces[0].nodes
        self.assertEqual(lines, [record.oracle_text[n.span.start:n.span.end] for n in nodes])
        self.assertEqual(["printed-keyword-list-v1", "controlled-creature-connive-counter-each-villain-v1"],
                         [n.template_id for n in nodes])
        program = compile_best_available_card_program(
            self.db, record, semantic_registry=game.engine.semantics,
            capability_registry=self.registry, capability_profile="commander_review",
        )
        bound = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(bound["strict_capability_ready"], bound)
        self.assertEqual({"static:front:n1", "trigger:front:n2"}, {x.ability_id for x in program.abilities})
        self.assertEqual({x.key for x in program.abilities},
                         {x.key for x in game.engine.semantics.programs_for_oracle(source.oracle_id)})
        trigger, = [p for p in program.abilities if p.event == "permanent.connives"]
        self.assertIsNone(trigger.target_schema)
        self.assertEqual({"all": [{"field": "controller", "op": "eq", "value": "$source.controller"},
                                  {"field": "conniver_is_creature", "op": "eq", "value": True}]},
                         trigger.event_condition)
        effect, = trigger.effects
        self.assertEqual(("place_counters_on_set", "+1/+1", 1, "$source"),
                         (effect["op"], effect["counter"], effect["amount"], effect["source"]))
        self.assertNotIn("effect.choice.optional_fixed_mana_payment", trigger.capability_dependencies)

        sentry = self.add(game.engine, "Scurrilous Sentry", zone="hand")
        core = self.add(game.engine, "Firdoch Core")
        opponent = self.add(game.engine, "Changeling Outcast", seat="C")
        other = self.add(game.engine, "Grizzly Bears")
        self.add(game.engine, "Fervor")
        land = self.add(game.engine, "Forest", zone="hand", ref="private-connive-land")
        nonland = self.add(game.engine, "Divination", zone="hand", ref="private-connive-spell")
        scenario.prepare_checkpoint(self, game, sentry, mana={"C": 5, "B": 2})
        self.cast_for(game, "A", source, reserve={"C": 3, "B": 1})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.cast(game, "A", sentry)
        self.resolve_top(game)
        types, subtypes, _ = game.engine._effective_type_parts(game.state.cards[core.object_id])
        self.assertIn("kindred", types)
        self.assertNotIn("creature", types)
        self.assertIn("villain", subtypes)
        for index, discarded in enumerate((land, nonland)):
            if index:
                self.attack(game, [(sentry, "B")])
            game = self._connive(game, discarded)
            events = [ev for ev in game.state.events if ev.code == "connive.complete"]
            self.assertEqual(index + 1, len(events))
            self.assertEqual(index, events[-1].details["nonlands_discarded"])
            self._pending_villain_counters(game, source, sentry)
            self.assertEqual((index, index, 0, 0, index), self._counters(game, source, core, opponent, other, sentry))
            game = self.replay(game, load=True)
            self.assertIsNone(self.resolve(game))
            self.assertEqual((index + 1, index + 1, 0, 0, index),
                             self._counters(game, source, core, opponent, other, sentry))
            self.assertFalse(any(c.is_token for c in game.state.cards.values()))
        self.replay(game, load=True)
        self._villain_flying()

    def _check_event_scope(self):
        # The entered permanent can lose its creature type or switch players before conniving.
        for index, mode in enumerate(("opponent", "noncreature", "empty", "ordinary")):
            with self.subTest(connive_scope=mode):
                game, source = self._villain_game(7015070 + index)
                if mode == "empty":
                    for oid in tuple(game.state.players["A"].zones["hand"]):
                        game.engine.move_card(oid, "library", log=False)
                    self.add(game.engine, "Omen Machine")
                if mode == "ordinary":
                    loot = self.add(game.engine, "Faithless Looting", zone="hand")
                    choices = [self.add(game.engine, "Forest", zone="hand", ref=f"loot-{i}") for i in range(2)]
                    scenario.prepare_checkpoint(self, game, loot, mana={"R": 1})
                    before = len(game.state.players["A"].zones["library"])
                    self.cast(game, "A", loot)
                    pending = self.resolve(game)
                    self.assertEqual(("choice.apnap", ["A"]), (pending.kind, pending.actors))
                    self.assertEqual(["pilot:A"], game.pending_principals())
                    self.assertEqual(before - 2, len(game.state.players["A"].zones["library"]))
                    offered = game.packet("pilot:A", full=True)["decision"]["ctx"]
                    refs = [card.ref for card in choices]
                    self.assertEqual(2, offered["count"])
                    self.assertLessEqual(set(refs), set(offered["options"]))
                    for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                        packet = json.dumps(game.packet(viewer, full=True))
                        for ref in refs:
                            self.assertNotIn(ref, packet)
                    command = {"action_id": "choose", "cards": refs}
                    reject(self, game, "pilot:B", command)
                    reject(self, game, "pilot:A", {**command, "cards": refs[:1]})
                    game = self.replay(game, load=True)
                    scenario.accepted_action(self, game.act, "pilot:A", command)
                    self.assertIsNone(self.resolve(game))
                    self.assertTrue(all(game.state.cards[c.object_id].zone == "graveyard" for c in choices))
                    self.assertFalse(any(e.code == "connive.complete" for e in game.state.events))
                    self.assertEqual((0,), self._counters(game, source))
                    self.replay(game, load=True)
                    continue
                sentry = self.add(game.engine, "Scurrilous Sentry", zone="hand")
                actor = "B" if mode == "opponent" else "A"
                if mode != "empty":
                    land = self.add(game.engine, "Island", seat=actor, zone="hand", ref="private-other-land")
                    self.add(game.engine, "Vedalken Orrery", seat="B")
                    answer = self.add(game.engine, "Act of Treason" if mode == "opponent" else "Song of the Dryads",
                                      zone="hand", seat="B")
                    game.state.players["B"].mana_pool.update({"C": 2, "R" if mode == "opponent" else "G": 1})
                scenario.prepare_checkpoint(self, game, sentry, mana={"C": 3, "B": 1})
                self.cast(game, "A", sentry)
                self.resolve_top(game)
                if mode != "empty":
                    self.cast(game, "B", answer, [sentry.ref])
                    self.resolve_top(game)
                    current = game.state.cards[sentry.object_id]
                    self.assertEqual(actor, current.controller)
                    self.assertEqual(mode == "opponent", "creature" in game.engine._effective_type_parts(current)[0])
                    game = self._connive(game, land, seat=actor)
                    self.assertFalse(self.trigger_count(game, source))
                else:
                    self.assertFalse(game.state.players["A"].zones["hand"])
                self.assertIsNone(self.resolve(game))
                event, = [e for e in game.state.events if e.code == "connive.complete"]
                self.assertEqual((actor, mode != "noncreature", 0),
                                 (event.details["controller"], event.details["conniver_is_creature"],
                                  event.details["nonlands_discarded"]))
                self.assertEqual((int(mode == "empty"),), self._counters(game, source))
                self.replay(game, load=True)

    def _counter_resolution(self):
        for index, mode in enumerate(("late", "departed", "stolen", "doubled", "prevented", "observers")):
            with self.subTest(resolution=mode):
                game, source = self._villain_game(7015080 + index)
                sentry = self.add(game.engine, "Scurrilous Sentry", zone="hand")
                discard = self.add(game.engine, "Island", zone="hand", ref="held-basic")
                mana = {"B": 1, "C": 3}
                if mode == "late":
                    late = self.add(game.engine, "Ghost, Spectral Saboteur", zone="hand")
                    mana.update(C=5, U=1)
                if mode in ("late", "departed", "stolen"):
                    if mode == "stolen":
                        other = self.add(game.engine, "Changeling Outcast")
                        self.add(game.engine, "Vedalken Orrery", seat="B")
                    answer = self.add(game.engine, {"late": "Turn to Frog", "departed": "Unsummon",
                                                    "stolen": "Act of Treason"}[mode], seat="B", zone="hand")
                    game.state.players["B"].mana_pool.update({"C": 2, "R": 1, "U": 1})
                if mode in ("doubled", "prevented"):
                    self.add(game.engine, "Doubling Season" if mode == "doubled" else "Solemnity")
                    other = self.add(game.engine, "Changeling Outcast")
                if mode == "observers":
                    self.add(game.engine, "Maskwood Nexus")
                    observers = [self.add(game.engine, "Herd Baloth", ref=f"observer-{n}") for n in range(2)]
                scenario.prepare_checkpoint(self, game, sentry, mana=mana)
                self.cast_for(game, "A", sentry, reserve={"C": 2, "U": 1} if mode == "late" else {})
                game = self._connive(game, discard)
                self._pending_villain_counters(game, source, sentry)
                if mode == "late":
                    self.cast(game, "A", late)
                    self.resolve_top(game)
                    self.assertEqual("battlefield", game.state.cards[late.object_id].zone)
                if mode in ("late", "departed", "stolen"):
                    self.cast(game, "B", answer, [source.ref])
                    self.resolve_top(game)
                    self.assertEqual("A", game.state.stack[-1].controller)
                if mode == "observers":
                    self.assertEqual("trigger.order", self.resolve(game).kind)
                    self.assertEqual((1, 1, 1, 1), self._counters(game, source, sentry, *observers))
                    game = self.replay(game, load=True)
                    refs = [v["id"] for v in game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]]
                    self.assertEqual(2, len(refs))
                    order = {"action_id": "order", "triggers": refs[::-1]}
                    reject(self, game, "pilot:B", order)
                    scenario.accepted_action(self, game.act, "pilot:A", order)
                    self.assertEqual({c.object_id for c in observers}, {t.source_object_id for t in game.state.stack})
                    for _ in observers:
                        self.assertEqual("semantic.choice", self.resolve(game).kind)
                        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "apply"})
                    self.assertIsNone(self.resolve(game))
                    tokens = [c for c in game.state.cards.values() if c.zone == "battlefield" and c.is_token]
                    self.assertEqual(2, len(tokens))
                    self.assertEqual((0, 0), self._counters(game, *tokens))
                else:
                    self.assertIsNone(self.resolve(game))
                    self.assertFalse(any(c.is_token for c in game.state.cards.values()))
                    if mode == "late":
                        self.assertNotIn("villain", game.engine._effective_type_parts(game.state.cards[source.object_id])[1])
                        self.assertEqual((0, 1), self._counters(game, source, late))
                    elif mode == "stolen":
                        self.assertEqual("B", game.state.cards[source.object_id].controller)
                        self.assertEqual((0, 1), self._counters(game, source, other))
                    elif mode == "departed":
                        self.assertEqual("hand", game.state.cards[source.object_id].zone)
                        self.assertEqual((0, 0), self._counters(game, source, sentry))
                    else:
                        self.assertEqual((2, 2) if mode == "doubled" else (0, 0), self._counters(game, source, other))
                self.replay(game, load=True)

    def _omitted_placement(self):
        from unittest.mock import patch
        from quorune import counter_placement_sets

        game, source = self._villain_game(7015090)
        other = self.add(game.engine, "Changeling Outcast")
        sentry = self.add(game.engine, "Scurrilous Sentry", zone="hand")
        held = self.add(game.engine, "Forest", zone="hand", ref="private-omission")
        scenario.prepare_checkpoint(self, game, sentry, mana={"B": 1, "C": 3})
        self.cast(game, "A", sentry)
        game = self._connive(game, held)
        self._pending_villain_counters(game, source, sentry)
        broken = self.replay(game, load=True)
        restored = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((1, 1), self._counters(game, source, other))
        with patch.object(counter_placement_sets, "_set_counter_requests", return_value=()) as omitted:
            self.assertIsNone(self.resolve(broken))
            omitted.assert_called_once()
            affected = omitted.call_args.args[0].permanents
            self.assertEqual({source.object_id, other.object_id}, {row.object_id for row in affected})
            self.assertEqual((0, 0), self._counters(broken, source, other))
            self.assertEqual(1, sum(e.code == "connive.complete" for e in broken.state.events))
        self.assertIsNone(self.resolve(restored))
        self.assertEqual((1, 1), self._counters(restored, source, other))
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored.state))
        self.replay(restored, load=True)

    def _villain_authority(self):
        from copy import deepcopy
        from dataclasses import replace
        from capability_evidence_support import build_verified_capability_registry
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.capabilities import read_capability_registry_document
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        # Keep the established independent optional payment control from this module.
        robot = type(self).db.lookup("Ultron, Unlimited", fuzzy=False)
        card = self.db.lookup("Iron Monger, Sadistic Tycoon", fuzzy=False)
        specialist = "trigger.connive.controlled_creature_counters_each_villain"
        payment = "trigger.event.controlled_creature_connive_optional_token"
        fixed_set = "counter.producer.fixed_permanent_set_effect"
        profile = "commander_review"

        def compile_with(record, registry):
            return compile_oracle_card(record, capability_registry=registry, capability_profile=profile)

        original = compile_with(card, self.registry)
        ultron = compile_with(robot, self.registry)
        self.assertEqual(("exact", "exact"), (original.status, ultron.status))
        first, = [n for n in original.faces[0].nodes if n.event == "permanent.connives"]
        second, = [n for n in ultron.faces[0].nodes if n.event == "permanent.connives"]
        expected = {specialist, fixed_set, "hand.connive.fixed_count", "trigger.effect.fixed_event",
                    "trigger.placement.apnap"}
        self.assertEqual(expected, set(first.capability_dependencies))
        self.assertNotIn(payment, first.capability_closure)
        self.assertNotIn(specialist, second.capability_closure)
        self.assertNotEqual("exact", compile_with(card, None).status)
        for old, new in (("a creature you control", "an artifact you control"),
                         ("a creature you control", "a creature an opponent controls"),
                         ("each Villain you control", "each Villain creature you control"),
                         ("a +1/+1 counter", "two +1/+1 counters")):
            changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
            altered = compile_with(changed, self.registry)
            self.assertFalse(any(specialist in n.capability_dependencies for n in altered.faces[0].nodes))

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        for cap in sorted(expected | {payment, "counter.placement.quantity_replacement", "combat.block.flying"}):
            with self.subTest(withdrawn=cap):
                changed = deepcopy(raw)
                row = next(r for r in changed["capabilities"] if r["id"] == cap)
                self.assertEqual("trusted", row["status"])
                row.update(status="blocked", blockers=["Withhold one controlled connive authority"],
                           dependency_fail_closed_status="not_run")
                denied = build_verified_capability_registry(
                    changed, declaration_source=declarations, discovered_test_ids=known,
                )
                failed = compile_with(robot if cap == payment else card, denied)
                self.assertNotEqual("exact", failed.status)
                blockers = {b for residual in failed.material_residuals for b in residual.blockers}
                self.assertTrue(any(f"status:{cap}:blocked" in b for b in blockers), blockers)
                self.assertFalse(any("evidence_index:unverified" in b for b in blockers), blockers)
                if cap in {specialist, fixed_set}:
                    self.assertEqual("exact", compile_with(robot, denied).status)
                if cap == payment:
                    self.assertEqual("exact", compile_with(card, denied).status)

        game, source = self._villain_game(7015091)
        trigger, = game.engine.semantics.programs_for_oracle(source.oracle_id, event="permanent.connives")
        baseline = bind_semantic_program_runtime(trigger, capability_registry=self.registry, profile=profile)
        self.assertTrue(baseline["strict"], baseline)
        effect, = trigger.effects
        for mutant in (
            replace(trigger, effects=list(second.effects)),
            replace(trigger, effects=[effect, *second.effects]),
            replace(trigger, effects=[{**effect, "amount": True}]),
            replace(trigger, effects=[{**effect, "amount": 2}]),
            replace(trigger, event_condition={"field": "controller", "op": "eq", "value": "$source.controller"}),
            replace(trigger, event_condition={"field": "conniver_is_creature", "op": "eq", "value": True}),
            replace(trigger, event="card.discarded"),
            replace(trigger, target_schema={"zones": ["battlefield"], "categories": ["permanent"], "count": 1}),
        ):
            self.assertFalse(bind_semantic_program_runtime(
                mutant, capability_registry=self.registry, profile=profile,
            )["strict"])
        for cap in sorted(expected):
            reduced = tuple(k for k in trigger.capability_dependencies if k != cap)
            mutated = replace(trigger, capability_dependencies=reduced,
                              capability_closure=self.registry.closure(reduced, profile=profile).to_dict())
            binding = bind_semantic_program_runtime(mutated, capability_registry=self.registry, profile=profile)
            self.assertIn("capability:undeclared_runtime_dependency:" + cap, binding["blockers"])
        self.assertEqual(original.semantic_hash, compile_with(card, self.registry).semantic_hash)

    def test_villain_set_after_connive_boundary_and_replay(self):
        self._check_event_scope()
        self._counter_resolution()
        self._omitted_placement()
        self._villain_authority()


class ControlledConniveScopeTests(unittest.TestCase):
    def test_native_occurrence_type_and_controller(self):
        from _quorune_rules_native import native_connive_creature_occurrence as matches
        self.assertTrue(matches(True,['artifact','creature']));self.assertFalse(matches(False,['creature']))
        self.assertFalse(matches(True,['artifact']))
