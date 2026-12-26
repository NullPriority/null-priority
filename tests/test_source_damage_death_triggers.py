from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import unittest
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from test_public_query_effect_amounts import query_amount_record
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from fixture_db_support import attach_fixture_db_deck
from tests.engine_card_fixture_support import bind_witness_methods


class SourceDamageDeathCompilerTests(unittest.TestCase):
    def test_source_damage_death_requires_history_producer_and_closed_subject(self):
        import json
        from common import ROOT
        from quorune.rules.capabilities import CapabilityRegistry
        text = 'Whenever a creature dealt damage by this creature this turn dies, put a +1/+1 counter on this creature.'
        record = query_amount_record(text, suffix=365207002, type_line='Creature — Vampire')
        raw = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        next(r for r in raw['capabilities'] if r['id'] == 'trigger.event.source_damage_death_history').update(
            status='blocked', blockers=['History binding withdrawn'])
        self.assertNotEqual('exact', compile_oracle_card(record, capability_registry=CapabilityRegistry(raw)).status)
        from dataclasses import replace
        for changed in (text.replace('this turn', 'this game'), text.replace('this creature', 'another named source', 1)):
            self.assertNotEqual('exact', compile_oracle_card(replace(record, oracle_text=changed),
                capability_registry=load_default_capability_registry()).status)

    def test_source_damage_history_is_part_of_one_normalized_death_subscription(self):
        text = 'Whenever a creature dealt damage by this creature this turn dies, put a +1/+1 counter on this creature.'
        ir = compile_oracle_card(query_amount_record(text, suffix=365207001, type_line='Creature — Vampire'),
            capability_registry=load_default_capability_registry())
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node = ir.faces[0].nodes[0]
        self.assertEqual('creature.dies', node.event)
        self.assertIn('source_dealt_damage_to_dead_incarnation_this_turn', str(node.event_condition))
        self.assertEqual('$source.zone_object', node.effects[0]['card'])


class SourceDamageDeathModelTests(unittest.TestCase):
    def test_history_requires_both_incarnations_positive_damage_and_current_turn(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from quorune.model import TurnHistory, TurnHistoryEvent
        from quorune.source_damage_death import source_damage_death_matches
        source = SimpleNamespace(logical_object_id='source@1')
        history = TurnHistory(turn_sequence=2, events=[TurnHistoryEvent('permanent_damaged',
            actor='B', object_incarnation='source@1', target='victim', target_kind='creature',
            target_object_incarnation='victim@3', amount=1)])
        host = SimpleNamespace(state=SimpleNamespace(turn_history=history, turn_sequence=2))
        context = {'card_object_identity': 'victim@3'}
        self.assertTrue(source_damage_death_matches(host, source, context))
        self.assertFalse(source_damage_death_matches(host, SimpleNamespace(logical_object_id='other@1'), context))
        self.assertFalse(source_damage_death_matches(host, source, {'card_object_identity': 'victim@5'}))
        from dataclasses import replace
        history.events[0] = replace(history.events[0], amount=0)
        self.assertFalse(source_damage_death_matches(host, source, context))
        with patch('quorune.source_damage_death.current_turn_history_events', return_value=(
                TurnHistoryEvent('permanent_damaged', object_incarnation='source@1', target_object_incarnation='victim@3', amount=1),)):
            with self.assertRaises(AssertionError):
                self.assertFalse(source_damage_death_matches(host, source, context))
        host.state.turn_sequence = 3
        from quorune.errors import GameRuleError
        with self.assertRaises(GameRuleError):
            source_damage_death_matches(host, source, context)
        with self.assertRaises(GameRuleError):
            source_damage_death_matches(host, source, {})


import test_bound_effect_programs as _bound
@bind_witness_methods(InheritedNativeFixture, "prepare", "priority", "resolve_top", "assert_closed", "until")
@bind_witness_methods(_bound.BoundEffectProgramRuntimeTests, "session", "add", "ready", "checkpoint", "replay", "resolve")
class SourceDamageDeathActionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path
        from common import ROOT
        from scripts.build_test_database import build_fixture_database
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / 'source-damage-death.sqlite3'
        build_fixture_database([ROOT / 'tests/fixtures/bound-effect-program-cards.json',
            ROOT / 'tests/fixtures/source-damage-death-cards.json'], path)
        attach_fixture_db_deck(cls, path, 'Damage-death')

    tearDownClass = native_database_teardown()

    import test_live_battlefield_quantities as _live
    attack = _live.LiveBattlefieldQuantityActionTests.attack
    action = _live.LiveBattlefieldQuantityActionTests.action
    register_fixture_cards_on_add = True

    def _original_catalog(self):
        # Only these cases need the cross-family pinned or compact catalog.
        # Keep the existing Blood Cultist and Rot Wolf fixture independent.
        from common import DB_PATH
        from native_database_fixture import finish_native_database

        finish_native_database(self, DB_PATH, deck_name="Source damage history")
        self.addCleanup(self.db.close)

    def _archer(self, seed, *, zone="battlefield", seat="A"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Hawkeye, Avenging Archer", seat=seat, zone=zone, ref="archer")
        if zone == "battlefield":
            source.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        return game, source

    def _reject(self, game, seat, command):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def _play(self, game, seat, card, *targets, reserve=None):
        self.priority(game, seat)
        ref = game.state.cards[card.object_id].ref
        rows = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [row for row in rows if row["id"] == "cast:" + ref]
        scenario.accepted_action(self, game.act, "pilot:" + seat, {
            "action_id": offer["id"], "pay": "auto", "targets": list(targets), "reserve": reserve or {},
        })

    def _shots(self, game, source):
        self.priority(game, "A")
        ref = game.state.cards[source.object_id].ref
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return [row for row in actions if row["id"].startswith(f"activate:{ref}:")]

    def _shoot(self, game, source, target, *, challenge=False):
        offer, = self._shots(game, source)
        command = {"action_id": offer["id"], "targets": [target], "pay": "auto"}
        if challenge:
            legal = offer["target_schema"]["legal_refs"]
            self.assertIn(target, legal)
            self.assertIn("D", legal)
            self._reject(game, "C", command)
            for refs in ([], ["unknown"], [target, "D"]):
                self._reject(game, "A", {**command, "targets": refs})
            self.assertFalse(game.state.cards[source.object_id].tapped)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        item = game.state.stack[-1]
        self.assertEqual((source.object_id, "A", [target]), (item.source_object_id, item.controller, item.targets))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        if challenge:
            self.assertFalse(self._shots(game, source))
            self._reject(game, "A", command)
        return command

    def _death(self, game, source, dealer, victim, seat):
        from quorune.target_source import TARGETING_SOURCE_CONTEXT, TargetingSourceBinding

        item = game.state.stack[-1]
        self.assertEqual(("triggered_ability", source.object_id, "creature.dies"),
                         (item.kind, item.source_object_id, item.context["event"]))
        self.assertEqual((seat, victim, "battlefield", "graveyard"),
                         tuple(item.context[k] for k in ("previous_controller", "card_object_identity", "from", "to")))
        binding = TargetingSourceBinding.from_dict(item.context[TARGETING_SOURCE_CONTEXT])
        self.assertEqual((source.object_id, dealer, "battlefield"),
                         (binding.object_id, binding.logical_object_id, binding.zone))
        self.assertFalse(item.targets)
        return item

    def _draw_once(self, game, seat="A"):
        import json

        self.assertEqual(seat, game.state.stack[-1].controller)
        zone = game.state.players[seat].zones
        top = zone["library"][-1]
        hands = {s: set(game.state.players[s].zones["hand"]) for s in "ABCD"}
        self.resolve_top(game)
        for actor in "ABCD":
            expected = hands[actor] | ({top} if actor == seat else set())
            self.assertEqual(expected, set(game.state.players[actor].zones["hand"]))
        ref = game.state.cards[top].ref
        self.assertIn(ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            if viewer != "pilot:" + seat:
                self.assertNotIn(ref, json.dumps(game.packet(viewer, full=True)))

    def _check_registered_archer(self, game, source):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
        from quorune.source_damage_death import OPPOSING_DEATH_DRAW_CAPABILITY, SOURCE_DAMAGE_DEATH_CAPABILITY

        card = self.db.by_oracle_id(source.oracle_id)
        self.assertEqual("e90d6903-5415-4ddf-88c0-15ddd8614bde", card.oracle_id)
        self.assertEqual(("{2}{U}{R}", "Legendary Creature — Human Archer Hero", "3", "4"),
                         (card.mana_cost, card.type_line, card.power, card.toughness))
        self.assertFalse(self.db.rulings(card))
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        reach, death, ping = ir.faces[0].nodes
        self.assertEqual(card.oracle_text.splitlines(), [card.oracle_text[n.span.start:n.span.end] for n in (reach, death, ping)])
        self.assertEqual(("printed-keyword-list-v1", "fixed-typed-effect-damaged-opposing-creature-death-draw-v1",
                          "damage-any-target-v1"), (reach.template_id, death.template_id, ping.template_id))
        self.assertIn("combat.block.reach", reach.capability_dependencies)
        self.assertTrue(ping.cost["tap_source"])
        self.assertEqual(1, ping.effects[0]["amount"])
        self.assertEqual(("creature.dies", "battlefield", None), (death.event, death.active_zone, death.target_schema))
        self.assertEqual({"all": [
            {"field": "departing_creature_controller_is_source_opponent", "op": "eq", "value": True},
            {"field": "source_dealt_damage_to_dead_incarnation_this_turn", "op": "eq", "value": True},
        ]}, death.event_condition)
        self.assertIn("intervening_condition", death.runtime_coverage)
        self.assertEqual([{"op": "draw", "player": "$controller", "count": 1, "private": True}], list(death.effects))
        registry = game.engine.semantics
        program = registry.card_program_for_oracle(card.oracle_id)
        options = {"capability_registry": self.registry, "profile": "commander_review"}
        report = bind_card_program_runtime(program, **options)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual(3, len(report["ability_bindings"]))
        abilities = {p.ability_id: p for p in registry.programs_for_oracle(card.oracle_id)}
        self.assertEqual({"static:front:n1", "trigger:front:n2", "ability:ab3"}, set(abilities))
        for registered in abilities.values():
            self.assertTrue(game.engine.semantic_program_is_current_trusted(registered))
            self.assertTrue(bind_semantic_program_runtime(registered, **options)["strict"])
        observer = abilities["trigger:front:n2"]
        required = {OPPOSING_DEATH_DRAW_CAPABILITY, SOURCE_DAMAGE_DEATH_CAPABILITY,
                    "trigger.event.normalized_zone_change", "trigger.effect.fixed_event",
                    "trigger.placement.apnap", "zone.draw.library_to_hand"}
        self.assertEqual(required, set(observer.capability_dependencies))
        for dependency in sorted(required):
            with self.subTest(omitted=dependency):
                kept = [d for d in observer.capability_dependencies if d != dependency]
                omitted = replace(observer, capability_dependencies=kept,
                                  capability_closure=self.registry.closure(kept, profile="commander_review").to_dict())
                denied = bind_semantic_program_runtime(omitted, **options)
                self.assertFalse(denied["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + dependency, denied["blockers"])
        for invalid in (
            {"event": "permanent.leave"}, {"event_condition": death.event_condition["all"][1]},
            {"target_schema": {"count": 1}}, {"effects": [{**death.effects[0], "private": False}]},
            {"effects": [{**death.effects[0], "count": True}]},
            {"coverage": [m for m in observer.coverage if m != "intervening_condition"]},
        ):
            self.assertFalse(bind_semantic_program_runtime(replace(observer, **invalid), **options)["strict"])
        for old, new in (("an opponent controls", "you control"), ("dies", "leaves the battlefield"),
                         ("if Hawkeye", "if another creature"), ("this turn", "this game"),
                         ("draw a card.", "you may draw a card."), ("draw a card.", "draw two cards.")):
            self.assertIn(old, card.oracle_text)
            altered = replace(card, oracle_text=card.oracle_text.replace(old, new))
            probe = compile_oracle_card(altered, capability_registry=self.registry, capability_profile="commander_review")
            self.assertFalse(any(OPPOSING_DEATH_DRAW_CAPABILITY in n.capability_dependencies for n in probe.faces[0].nodes))
        self.assertTrue(bind_semantic_program_runtime(observer, **options)["strict"])

    def _withdraw_history(self):
        from copy import deepcopy
        from capability_evidence_support import build_verified_capability_registry
        from common import ROOT
        from quorune.rules.evidence_storage import read_evidence_document
        from quorune.source_damage_death import OPPOSING_DEATH_DRAW_CAPABILITY, SOURCE_DAMAGE_DEATH_CAPABILITY
        from scripts.update_capability_evidence import discover_tests
        from test_controller_creature_keyword_absence import register_card

        card = self.db.lookup("Hawkeye, Avenging Archer", fuzzy=False)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        for removed in (SOURCE_DAMAGE_DEATH_CAPABILITY, OPPOSING_DEATH_DRAW_CAPABILITY):
            with self.subTest(withdrawn=removed):
                document = deepcopy(raw)
                entry = next(r for r in document["capabilities"] if r["id"] == removed)
                self.assertEqual("trusted", entry["status"])
                entry.update(status="blocked", blockers=["Withheld damage-qualified death authority"])
                withheld = build_verified_capability_registry(
                    document, declaration_source=declarations, discovered_test_ids=known,
                )
                check = compile_oracle_card(card, capability_registry=withheld, capability_profile="commander_review")
                self.assertNotEqual("exact", check.status)
                reach, death, tap = check.faces[0].nodes
                self.assertTrue(reach.exact and tap.exact)
                self.assertFalse(death.exact)
                blockers = {b for residual in check.material_residuals for b in residual.blockers}
                self.assertIn("capability:status:" + removed + ":blocked", blockers)
                self.assertFalse(any("unverified" in b for b in blockers))
                bound, _ = register_card(self.db, withheld, card.name)
                self.assertFalse(bound["strict_capability_ready"])
                unaffected, _ = register_card(self.db, withheld, "Prodigal Sorcerer")
                self.assertTrue(unaffected["strict_capability_ready"], unaffected["blockers"])
        restored, _ = register_card(self.db, self.registry, card.name)
        self.assertTrue(restored["strict_capability_ready"], restored["blockers"])

    def _check_history_omissions(self, game, source, dealer, victim, target):
        from unittest.mock import patch
        from quorune import source_damage_death as history
        from quorune.record import authoritative_state_hash

        # Start from a real paid shot and a separate removal spell on the stack.
        original = history.current_turn_history_events
        removed = []

        def omit_pair(*args, **kwargs):
            rows = original(*args, **kwargs)
            kept = []
            for row in rows:
                if row.object_incarnation == dealer and row.target_object_incarnation == target:
                    removed.append(row.amount)
                else:
                    kept.append(row)
            return tuple(kept)

        hand = set(game.state.players["A"].zones["hand"])
        before = authoritative_state_hash(game.state)
        no_trigger = self.replay(game, load=True)
        with patch.object(history, "current_turn_history_events", omit_pair):
            self.resolve_top(no_trigger)
        self.assertTrue(removed)
        self.assertEqual({1}, set(removed))
        self.assertEqual("graveyard", no_trigger.state.cards[victim.object_id].zone)
        self.assertTrue(no_trigger.state.cards[source.object_id].tapped)
        self.assertIn("reach", no_trigger.engine._combat_keywords(no_trigger.state.cards[source.object_id]))
        self.assertFalse(no_trigger.state.stack)
        self.assertEqual(hand, set(no_trigger.state.players["A"].zones["hand"]))
        self.assertEqual(before, authoritative_state_hash(game.state))

        self.assertIs(history.current_turn_history_events, original)
        self.resolve_top(game)
        self.assertEqual(1, len(game.state.stack))
        self._death(game, source, dealer, target, "B")
        self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
        # CR 603.4 requires a second read, even with the occurrence already queued.
        removed.clear()
        no_resolution = self.replay(game, load=True)
        with patch.object(history, "current_turn_history_events", omit_pair):
            self.assertIsNone(self.resolve(no_resolution))
        self.assertTrue(removed)
        self.assertEqual({1}, set(removed))
        self.assertTrue(any(e.code == "stack.trigger.removed" and
                            e.details.get("reason") == "intervening_condition_false"
                            for e in no_resolution.state.events))
        self.assertEqual(hand, set(no_resolution.state.players["A"].zones["hand"]))
        self.assertIs(history.current_turn_history_events, original)
        self._draw_once(game)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_hawkeye_damage_history_death(self):
        self._original_catalog()
        game, source = self._archer(60304120)
        enemy = self.add(game.engine, "Grizzly Bears", seat="B")
        other = self.add(game.engine, "Hawkeye, Avenging Archer", seat="C", ref="namesake")
        kill = self.add(game.engine, "Murder", zone="hand")
        self._check_registered_archer(game, source)
        scenario.prepare_checkpoint(self, game, kill, other, mana={"C": 1, "B": 2})
        dealer, target = source.logical_object_id, enemy.logical_object_id
        hand = set(game.state.players["A"].zones["hand"])
        self._shoot(game, source, enemy.ref, challenge=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand, set(game.state.players["A"].zones["hand"]))
        self.assertEqual(1, game.state.cards[enemy.object_id].marked_damage)
        damage, = game.engine._current_turn_history("permanent_damaged")
        self.assertEqual(("A", dealer, target, 1), (damage.actor, damage.object_incarnation,
                                                    damage.target_object_incarnation, damage.amount))
        self._play(game, "A", kill, enemy.ref)
        self._check_history_omissions(game, source, dealer, enemy, target)

        # Cast from hand and pay all four mana. A fresh source cannot pay {T}.
        game, source = self._archer(60304121, zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"C": 2, "U": 1, "R": 1})
        self._play(game, "A", source)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.resolve(game))
        live = game.state.cards[source.object_id]
        self.assertEqual("battlefield", live.zone)
        self.assertFalse(self._shots(game, live))
        self._reject(game, "A", {"action_id": f"activate:{live.ref}:ab3", "targets": ["B"], "pay": "auto"})
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.replay(game, load=True)

        # One lethal activation creates one mandatory private draw. Destroying
        # the observer in response must not erase that historical pair.
        game, source = self._archer(60304122)
        victim = self.add(game.engine, "Llanowar Elves", seat="B")
        kill = self.add(game.engine, "Murder", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update(C=1, B=2)
        scenario.prepare_checkpoint(self, game, mana={})
        dealer, target = source.logical_object_id, victim.logical_object_id
        self._shoot(game, source, victim.ref)
        self.resolve_top(game)
        self._death(game, source, dealer, target, "B")
        self._play(game, "B", kill, source.ref)
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        self._death(game, source, dealer, target, "B")
        self._draw_once(game)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

        # Reach matters in an actual blocker declaration. The flier's death
        # also proves combat damage can satisfy the independent trigger.
        game, source = self._archer(60304123, seat="B")
        flyer = self.add(game.engine, "Storm Crow")
        ground = self.add(game.engine, "Grizzly Bears", seat="B")
        dealer, target = source.logical_object_id, flyer.logical_object_id
        self.attack(game, [flyer])
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        self._reject(game, "B", {"action_id": "block", "blocks": {ground.ref: [flyer.ref]}})
        scenario.accepted_action(self, game.act, "pilot:B", {
            "action_id": "block", "blocks": {source.ref: [flyer.ref]},
        })
        self.until(game, lambda s: bool(s.state.stack))
        self.assertEqual("graveyard", game.state.cards[flyer.object_id].zone)
        self.assertEqual(1, game.state.cards[source.object_id].marked_damage)
        self.assertEqual(40, game.state.players["B"].life)
        self._death(game, source, dealer, target, "A")
        self._draw_once(game, "B")
        self.replay(game, load=True)

    def _repeat_or_split_shots(self, split):
        game, source = self._archer(60304130 + split)
        untap = self.add(game.engine, "Dramatic Reversal", zone="hand")
        first = self.add(game.engine, "Grizzly Bears", seat="B", ref="first-bear")
        second = self.add(game.engine, "Grizzly Bears", seat="C", ref="second-bear") if split else first
        if split:
            sweep = self.add(game.engine, "Day of Judgment", zone="hand")
            untouched = self.add(game.engine, "Grizzly Bears", seat="D", ref="third-bear")
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "U": 1, "W": 2})
        dealer = source.logical_object_id
        identities = {c.logical_object_id for c in (first, second)}
        self._shoot(game, source, first.ref)
        self.assertIsNone(self.resolve(game))
        self._play(game, "A", untap, reserve={"C": 2, "W": 2})
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self._shoot(game, source, second.ref)
        self.resolve_top(game)
        events = game.engine._current_turn_history("permanent_damaged")
        self.assertEqual(2, len(events))
        self.assertEqual(identities, {row.target_object_incarnation for row in events})
        self.assertEqual({dealer}, {row.object_incarnation for row in events})
        if split:
            self.assertFalse(game.state.stack)
            self._play(game, "A", sweep)
            self.resolve_top(game)
            for permanent in (source, first, second, untouched):
                self.assertEqual("graveyard", game.state.cards[permanent.object_id].zone)
            self.assertEqual("trigger.order", game.state.pending_decision.kind)
            self.assertEqual(["pilot:A"], game.pending_principals())
            refs = [row["id"] for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]]
            self.assertEqual(2, len(set(refs)))
            self._reject(game, "B", {"action_id": "order", "triggers": refs})
            self._reject(game, "A", {"action_id": "order", "triggers": [refs[0], refs[0]]})
            game = self.replay(game, load=True)
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "triggers": refs[::-1]})
        self.assertEqual(len(identities), len(game.state.stack))
        self.assertEqual(identities, {i.context["card_object_identity"] for i in game.state.stack})
        game = self.replay(game, load=True)
        for _ in identities:
            item = game.state.stack[-1]
            self._death(game, source, dealer, item.context["card_object_identity"], item.context["previous_controller"])
            self._draw_once(game)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def _death_relation(self, index, relation):
        game, source = self._archer(60304140 + index)
        owner = "A" if relation in ("own", "given away") else "B"
        victim = self.add(game.engine, "Grizzly Bears", seat=owner)
        kill = self.add(game.engine, "Murder", zone="hand")
        if relation == "teammate":
            from quorune.rules.variant_spec import Variant, VariantSpec

            seats = tuple(game.state.turn_order)
            spec = VariantSpec.resolve(Variant.TEAM_VS_TEAM, seats,
                                       teams=tuple("red" if s in "AB" else "blue" for s in seats))
            game.state.config.multiplayer = spec
            game.state.influence_snapshot = spec.turn_start(seats).influence
        if relation == "stolen":
            theft = self.add(game.engine, "Act of Treason", zone="hand")
        if relation == "given away":
            theft = self.add(game.engine, "Control Magic", zone="hand", seat="B")
            self.add(game.engine, "Vedalken Orrery", seat="B")
            game.state.players["B"].mana_pool.update(C=2, U=2)
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "B": 2, "R": 1})
        dealer, target = source.logical_object_id, victim.logical_object_id
        self._shoot(game, source, victim.ref)
        self.assertIsNone(self.resolve(game))
        if relation == "stolen":
            self._play(game, "A", theft, victim.ref, reserve={"C": 1, "B": 2})
            self.assertIsNone(self.resolve(game))
        if relation == "given away":
            self._play(game, "B", theft, victim.ref)
            self.assertIsNone(self.resolve(game))
        live = game.state.cards[victim.object_id]
        self.assertEqual("B" if relation in ("teammate", "given away") else "A", live.controller)
        self.assertEqual(target, live.logical_object_id)
        self._play(game, "A", kill, live.ref)
        hand = set(game.state.players["A"].zones["hand"])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
        self.assertIn(victim.object_id, game.state.players[owner].zones["graveyard"])
        if relation == "given away":
            self._death(game, source, dealer, target, "B")
            self._draw_once(game)
        else:
            self.assertEqual(hand, set(game.state.players["A"].zones["hand"]))
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def _invalid_history_pair(self, index, boundary):
        game, source = self._archer(60304150 + index)
        victim = self.add(game.engine, "Grizzly Bears", seat="B")
        kill = self.add(game.engine, "Murder", zone="hand")
        if boundary == "prevention":
            response = self.add(game.engine, "Mending Hands", seat="B", zone="hand")
        elif boundary in ("blink target", "stale target", "blink source"):
            response = self.add(game.engine, "Cloudshift", seat="A" if boundary == "blink source" else "B", zone="hand")
        elif boundary == "exile":
            replacement = self.add(game.engine, "Rest in Peace")
            self.assert_closed(game, replacement)
        game.state.players["B"].mana_pool["W"] = 1
        scenario.prepare_checkpoint(self, game, mana={"C": 1, "B": 2, "W": 1})
        dealer, target = source.logical_object_id, victim.logical_object_id
        command = self._shoot(game, source, victim.ref)
        if boundary in ("prevention", "stale target"):
            self._play(game, "B", response, victim.ref)
            self.resolve_top(game)
        self.assertIsNone(self.resolve(game))
        receipts = game.engine._current_turn_history("permanent_damaged")
        if boundary in ("prevention", "stale target"):
            self.assertFalse(receipts)
            self.assertEqual(0, game.state.cards[victim.object_id].marked_damage)
        else:
            self.assertEqual(1, len(receipts))
            self.assertEqual((dealer, target, 1), (receipts[0].object_incarnation,
                                                  receipts[0].target_object_incarnation, receipts[0].amount))
        if boundary in ("blink target", "blink source"):
            blink = victim if boundary == "blink target" else source
            self._play(game, blink.owner, response, blink.ref)
            self.assertIsNone(self.resolve(game))
        if boundary == "blink source":
            self.assertNotEqual(dealer, game.state.cards[source.object_id].logical_object_id)
            self._reject(game, "A", command)
        if boundary in ("blink target", "stale target"):
            self.assertNotEqual(target, game.state.cards[victim.object_id].logical_object_id)
        self._play(game, "A", kill, game.state.cards[victim.object_id].ref)
        hand = set(game.state.players["A"].zones["hand"])
        self.resolve_top(game)
        self.assertEqual("exile" if boundary == "exile" else "graveyard", game.state.cards[victim.object_id].zone)
        self.assertFalse(game.state.stack)
        self.assertEqual(hand, set(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

    def test_hawkeye_damage_history_death_boundary_and_replay(self):
        self._original_catalog()
        self._withdraw_history()
        for split in (False, True):
            with self.subTest(different_victims=split):
                self._repeat_or_split_shots(split)
        for index, relation in enumerate(("own", "teammate", "stolen", "given away")):
            with self.subTest(controller_at_death=relation):
                self._death_relation(index, relation)
        for index, boundary in enumerate(("prevention", "stale target", "blink source", "blink target", "exile")):
            with self.subTest(boundary=boundary):
                self._invalid_history_pair(index, boundary)

        game, source = self._archer(60304160)
        victim = self.add(game.engine, "Grizzly Bears", seat="B")
        kill = self.add(game.engine, "Murder", seat="B", zone="hand")
        for i in range(3):
            self.add(game.engine, "Swamp", seat="B", ref=f"next-turn-mana-{i}")
        scenario.prepare_checkpoint(self, game, mana={})
        target, turn = victim.logical_object_id, game.state.turn_sequence
        self._shoot(game, source, victim.ref)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[victim.object_id].marked_damage)
        self.until(game, lambda s: s.state.turn_sequence > turn and s.state.phase == "precombat_main")
        self.assertEqual(target, game.state.cards[victim.object_id].logical_object_id)
        self.assertFalse(game.engine._current_turn_history("permanent_damaged"))
        self._play(game, "B", kill, victim.ref)
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

        game, source = self._archer(60304161)
        scenario.prepare_checkpoint(self, game, mana={})
        self._shoot(game, source, "D")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(39, game.state.players["D"].life)
        self.assertFalse(game.engine._current_turn_history("permanent_damaged"))
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_original_blood_cultist_ping_then_sacrifice_counts_only_matching_source(self):
        from quorune.record import authoritative_state_hash
        session = self.session(365207010)
        engine = session.engine
        source = self.add(engine, 'Blood Cultist')
        other = self.add(engine, 'Blood Cultist', ref='same-name-other-cultist')
        enemy = self.add(engine, 'Blood Cultist', seat='B', ref='enemy-cultist')
        victim = self.add(engine, 'Generic Bound Body')
        feeder = self.add(engine, 'Carrion Feeder')
        offered = self.ready(session, source, {})
        self.checkpoint(session)
        before = authoritative_state_hash(session.state)
        denied = session.act('pilot:B', {'action_id': offered['id'], 'targets': [victim.ref]})
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = session.act('pilot:A', {'action_id': offered['id'], 'targets': [victim.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(session)
        self.assertEqual(1, session.state.cards[victim.object_id].marked_damage)
        actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        offered = next(a for a in actions if a['id'].startswith('activate:' + feeder.ref + ':'))
        accepted = session.act('pilot:A', {'action_id': offered['id'], 'cost_cards': [victim.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(2, len(session.state.stack))
        session = self.replay(session, load=True)
        self.resolve(session)
        self.assertEqual(1, session.state.cards[source.object_id].counters.get('+1/+1', 0))
        self.assertEqual(0, session.state.cards[other.object_id].counters.get('+1/+1', 0))
        self.assertEqual(0, session.state.cards[enemy.object_id].counters.get('+1/+1', 0))
        self.assertEqual(1, session.state.cards[feeder.object_id].counters.get('+1/+1', 0))
        self.assertEqual('graveyard', session.state.cards[victim.object_id].zone)
        self.replay(session)

    def test_original_rot_wolf_combat_death_draw_is_private_and_replays_from_actions(self):
        session = self.session(365207020)
        engine = session.engine
        source = self.add(engine, 'Rot Wolf', zone='hand')
        blocker = self.add(engine, 'Wall of Omens', seat='B')
        self.add(engine, 'Rot Wolf', ref='undamaged-observer-wolf')
        growth = self.add(engine, 'Giant Growth', zone='hand')
        self.add(engine, 'Forest')
        offered = self.ready(session, source, {'G': 1, 'C': 2})
        self.checkpoint(session)
        self.assertTrue(session.act('pilot:A', {'action_id': offered['id'], 'pay': 'auto'}).ok)
        self.resolve(session)
        self.attack(session, [session.state.cards[source.object_id]])
        self.action(session, growth, targets=[source.ref])
        self.resolve(session)
        for _ in range(8):
            if session.state.pending_decision.kind == 'combat.blockers':break
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        self.assertTrue(session.act('pilot:B', {'a': 'block', 'blk': {blocker.ref: source.ref}}).ok)
        for _ in range(16):
            decision = session.state.pending_decision
            if decision.kind == 'combat.damage':
                response = {'a': 'assign_damage', 'assignments': [
                    {'source': source.ref, 'target': blocker.ref, 'amount': 5}]}
            else:
                response = {'action_id': 'pass'}
            accepted = scenario.accepted_action(self, session.act, session.pending_principals()[0], response)
            if session.state.stack:break
        self.assertEqual('graveyard', session.state.cards[blocker.object_id].zone)
        self.assertEqual(1, len(session.state.stack))
        self.assertEqual('semantic.choice', self.resolve(session).kind)
        hand = set(session.state.players['A'].zones['hand'])
        session = self.replay(session, load=True)
        accepted = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': 'choose', 'choice': 'apply'})
        self.resolve(session)
        drawn = set(session.state.players['A'].zones['hand']) - hand
        self.assertEqual(1, len(drawn))
        for seat in 'BCD':
            packet = str(session.packet('pilot:' + seat, full=True))
            for oid in drawn:self.assertNotIn(session.state.cards[oid].ref, packet)
        self.replay(session)

    def test_original_cultist_victim_or_source_blink_does_not_reuse_damage_history(self):
        for blink_victim in (True, False):
            session = self.session(365207030 + blink_victim)
            engine = session.engine
            source = self.add(engine, 'Blood Cultist')
            victim = self.add(engine, 'Generic Bound Body')
            feeder = self.add(engine, 'Carrion Feeder')
            shift = self.add(engine, 'Cloudshift', zone='hand')
            offered = self.ready(session, source, {'W': 1})
            self.checkpoint(session)
            self.assertTrue(session.act('pilot:A', {'action_id': offered['id'], 'targets': [victim.ref]}).ok)
            self.resolve(session)
            self.action(session, shift, targets=[victim.ref if blink_victim else source.ref])
            self.resolve(session)
            actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
            offered = next(a for a in actions if a['id'].startswith('activate:' + feeder.ref + ':'))
            self.assertTrue(session.act('pilot:A', {'action_id': offered['id'], 'cost_cards': [victim.ref]}).ok)
            self.assertEqual(1, len(session.state.stack))
            self.resolve(session)
            self.assertEqual(0, session.state.cards[source.object_id].counters.get('+1/+1', 0))
            self.assertEqual(1, session.state.cards[feeder.object_id].counters.get('+1/+1', 0))
            self.replay(session)

    def test_original_two_cultists_observe_one_death_and_order_independent_results(self):
        session = self.session(365207040)
        engine = session.engine
        sources = [self.add(engine, 'Blood Cultist', ref='damage-observer-' + str(i)) for i in range(2)]
        victim = self.add(engine, 'Generic Bound Body')
        feeder = self.add(engine, 'Carrion Feeder')
        offered = self.ready(session, sources[0], {})
        self.checkpoint(session)
        self.assertTrue(session.act('pilot:A', {'action_id': offered['id'], 'targets': [victim.ref]}).ok)
        self.resolve(session)
        actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        offered = next(a for a in actions if a['id'].startswith('activate:' + sources[1].ref + ':'))
        self.assertTrue(session.act('pilot:A', {'action_id': offered['id'], 'targets': [victim.ref]}).ok)
        self.resolve(session)
        actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        offered = next(a for a in actions if a['id'].startswith('activate:' + feeder.ref + ':'))
        self.assertTrue(session.act('pilot:A', {'action_id': offered['id'], 'cost_cards': [victim.ref]}).ok)
        self.assertEqual('trigger.order', session.state.pending_decision.kind)
        refs = [row['id'] for row in session.packet('pilot:A', full=True)['decision']['ctx']['triggers']]
        self.assertEqual(2, len(refs))
        self.assertTrue(session.act('pilot:A', {'action_id': 'order', 'triggers': list(reversed(refs))}).ok)
        session = self.replay(session, load=True)
        self.resolve(session)
        self.assertEqual([1, 1], [session.state.cards[c.object_id].counters.get('+1/+1', 0) for c in sources])
        self.assertEqual(1, session.state.cards[feeder.object_id].counters.get('+1/+1', 0))
        self.replay(session)

    def test_original_cultist_simultaneous_death_uses_lki_but_cannot_counter_departed_source(self):
        session = self.session(365207050)
        engine = session.engine
        source = self.add(engine, 'Blood Cultist')
        victim = self.add(engine, 'Thriving Rhino')
        pyro = self.add(engine, 'Pyroclasm', zone='hand')
        offered = self.ready(session, source, {'R': 1, 'C': 1})
        self.checkpoint(session)
        self.assertTrue(session.act('pilot:A', {'action_id': offered['id'], 'targets': [victim.ref]}).ok)
        self.resolve(session)
        self.action(session, pyro)
        for _ in range(4):
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        self.assertEqual('graveyard', session.state.cards[source.object_id].zone)
        self.assertEqual('graveyard', session.state.cards[victim.object_id].zone)
        self.assertEqual(1, len(session.state.stack))
        session = self.replay(session, load=True)
        self.resolve(session)
        self.assertEqual(0, session.state.cards[source.object_id].counters.get('+1/+1', 0))
        self.replay(session)
