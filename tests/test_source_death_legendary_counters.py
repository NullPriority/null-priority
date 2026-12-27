"""A dying incarnation supplies a quantity to a live controlled creature cohort."""
import native_database_fixture as native_fixture
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fixture_db_support import write_fixture_card_subset
from quorune.rules import nontoken_entry_copy as pair, source_death_named_counters as named

from attachment_damage_fixture import AttachmentDamageFixture
from common import ROOT
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.death_counter_shuffle import (
    DEATH_COUNTER_PLACEMENT_CAPABILITY, death_counter_placement_effects,
    death_counter_shuffle_dependencies, death_counter_shuffle_effects,
)
from quorune.rules.named_card_copy import NAMES as GARTH_NAMES
from quorune.rules.source_death_legendary_counters import CAPABILITY
from quorune.scalar_effect_amount_model import SCALAR_REFERENCE_CONTEXT
from scripts.build_test_database import build_fixture_database


TRIPLETS = "Gruff Triplets"


class SourceDeathLegendaryCountersTests(AttachmentDamageFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        fixture_dir = ROOT / 'tests/fixtures'
        path = Path(cls.temporary.name) / 'source-death-legendary-counters.sqlite3'
        bound = fixture_dir / 'bound-effect-program-cards.json'
        # Disenchant already has a row in the bound fixture.
        owned_ids = {card['oracle_id'] for card in json.loads(bound.read_bytes())['cards']}
        required = set(GARTH_NAMES.values()) - owned_ids
        subset = json.loads((fixture_dir / 'distinct-named-card-copy-cards.json').read_bytes())
        subset['cards'] = [card for card in subset['cards'] if card['oracle_id'] in required]
        subset['rulings'] = [ruling for ruling in subset.get('rulings', []) if ruling['oracle_id'] in required]
        if {card['oracle_id'] for card in subset['cards']} != required:
            raise AssertionError("The named-copy fixture must supply every missing Garth choice")
        named_copies = path.with_name('garth-named-copy-subset.json')
        named_copies.write_text(json.dumps(subset), encoding='utf-8')
        support = {
            "pinned-ci-backfill-part-01-cards.json": {TRIPLETS, "Aboleth Spawn"},
            "spree-mode-cost-cards.json": {"Return the Favor"},
            "fixed-qualified-stack-copy-cards.json": {"Stifle"},
            "announced-populate-cards.json": {"Soul Warden"},
            "announced-reinforce-cards.json": {"Solemnity"},
            "all-kind-counter-cards.json": {"Hardened Scales", "Glorious Anthem"},
            "activation-public-state-cards.json": {"Giant Growth"},
            "activation-paid-creature-subtype-cards.json": {"Rest in Peace"},
            "additional-conditional-modifier-cards.json": {"Swords to Plowshares"},
        }
        build_fixture_database([
            *(write_fixture_card_subset(fixture_dir, path.parent, filename, names)
              for filename, names in support.items()),
            bound, named_copies, fixture_dir / "source-death-legendary-counters-cards.json",
            fixture_dir / "ability-source-counter-cards.json",
        ], path)
        native_fixture.finish_native_database(cls, path, deck_name='Aerith death witness', land='Generic Bound Plains')

    def aerith(self, game, *, seat='A', plus=2):
        source = self.add(game.engine, 'Aerith Gainsborough', seat=seat)
        if plus:
            source.counters['+1/+1'] = plus
        return source

    def death_trigger(self, game, source):
        matching = [item for item in game.state.stack if item.source_object_id == source.object_id
                    and item.kind == 'triggered_ability' and item.context.get('event') == 'creature.dies'
                    and item.semantic_key.startswith(source.oracle_id + ':')]
        trigger, = matching
        return trigger

    def sealed_counters(self, trigger):
        return trigger.context[SCALAR_REFERENCE_CONTEXT]['source']['counters']

    def plus(self, game, card, amount):
        self.assertEqual(amount, game.state.cards[card.object_id].counters.get('+1/+1', 0))

    def test_standalone_death_counter_batches_preserve_each_kind_and_the_original_target(self):
        names = ("Essence Channeler", "Dockworker Drone", "Star Pupil", "Enduring Bondwarden",
                 "Parish-Blade Trainee", "Spiteful Squad")
        for index, name in enumerate(names):
            with self.subTest(name=name):
                game = self.session(12280600 + index)
                source = self.add(game.engine, name, seat="B" if name == "Spiteful Squad" else "A")
                if source.controller == "B":
                    game.engine.change_control(source.object_id, "A", reason="Borrowed permanent fixture")
                target = self.add(game.engine, "Grizzly Bears")
                self.add(game.engine, "Grizzly Bears", ref="death-counter-second-ally")
                foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="death-counter-foreign")
                kill = self.add(game.engine, "Murder", zone="hand")
                source.counters.update({"+1/+1": 2, "charge": 3})
                doubled = name == "Star Pupil"
                if doubled:
                    self.add(game.engine, "Doubling Season")
                self.assert_closed(game, source)
                self.ready(game, {"B": 2, "C": 1})
                self.cast(game, "A", kill, [source.ref])
                self.resolve_top(game)
                self.assertEqual("semantic.target", game.state.pending_decision.kind)
                self.assertEqual(["A"], game.state.pending_decision.actors)
                before = authoritative_state_hash(game.state)
                forbidden = {"action_id": "choose", "targets": [foreign.ref]}
                self.assertFalse(game.act("pilot:A", forbidden).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.choose_as(game, "A", targets=[target.ref])
                game = self.replay(game, load=True)
                self.settle(game)
                expected = {"+1/+1": 4, "charge": 6} if doubled else {"+1/+1": 2, "charge": 3}
                self.assertEqual(expected, dict(game.state.cards[target.object_id].counters))
                self.assertEqual({}, dict(game.state.cards[foreign.object_id].counters))
                departure = game.state.cards[source.object_id]
                self.assertEqual("graveyard", departure.zone)
                self.assertEqual({}, dict(departure.counters))
                self.private(game)
                self.replay(game, load=True)

    def test_zero_source_death_counters_still_uses_a_required_target_and_commits_no_counters(self):
        game = self.session(12280611)
        source = self.add(game.engine, "Parish-Blade Trainee")
        source.counters.clear()
        target = self.add(game.engine, "Grizzly Bears")
        self.add(game.engine, "Grizzly Bears", ref="zero-source-death-choice")
        kill = self.add(game.engine, "Murder", zone="hand")
        self.ready(game, {"B": 2, "C": 1})
        self.cast(game, "A", kill, [source.ref])
        self.resolve_top(game)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        self.choose_as(game, "A", targets=[target.ref])
        game = self.replay(game, load=True)
        self.settle(game)
        self.assertEqual({}, dict(game.state.cards[target.object_id].counters))
        self.replay(game, load=True)

    def test_standalone_death_counter_wire_rejects_detached_or_forged_results(self):
        game = self.session(12280612)
        card = self.add(game.engine, "Star Pupil")
        self.assert_closed(game, card)
        program, = [program for program in game.engine.semantics.programs_for_oracle(card.oracle_id)
                    if program.event == "creature.dies.self"]
        self.assertEqual(death_counter_placement_effects(), tuple(program.effects))
        self.assertIn(DEATH_COUNTER_PLACEMENT_CAPABILITY, death_counter_shuffle_dependencies(program))
        self.assertEqual(program.effects[0]["op"], death_counter_shuffle_effects()[0]["op"])
        self.assertEqual("shuffle_into_library", death_counter_shuffle_effects()[1]["op"])
        for program_index, changed in enumerate((
            replace(program, target_schema=None),
            replace(program, effects=()),
            replace(program, event="permanent.enter"),
            replace(program, effects=({**program.effects[0], "source_death_counter_placement": True},)),
        )):
            with self.subTest(program_index=program_index), self.assertRaises(ValueError):
                death_counter_shuffle_dependencies(changed)

    def test_standalone_authority_withdrawal_preserves_the_separate_printed_shuffle(self):
        from capability_evidence_support import build_verified_capability_registry

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in raw["capabilities"] if row["id"] == DEATH_COUNTER_PLACEMENT_CAPABILITY).update(
            status="blocked", blockers=["Standalone death counter placement withdrawn"],
        )
        registry = build_verified_capability_registry(raw)
        source = self.db.lookup("Star Pupil", fuzzy=False)
        refused = compile_oracle_card(source, capability_registry=registry, capability_profile="commander_review")
        material, = refused.material_residuals
        self.assertIn(f"capability:status:{DEATH_COUNTER_PLACEMENT_CAPABILITY}:blocked", material.blockers)
        shuffle = replace(source, oracle_text=source.oracle_text.rstrip(".") + ", then shuffle this card into its owner's library.")
        retained = compile_oracle_card(shuffle, capability_registry=registry, capability_profile="commander_review")
        self.assertEqual("exact", retained.status, retained.material_residuals)

    def test_bondwarden_grants_the_death_counter_batch_to_the_backup_recipient(self):
        game = self.session(12280613)
        bondwarden = self.add(game.engine, "Enduring Bondwarden", zone="hand")
        recipient = self.add(game.engine, "Grizzly Bears")
        target = self.add(game.engine, "Grizzly Bears", ref="bondwarden-backed-counters")
        kill = self.add(game.engine, "Murder", zone="hand")
        recipient.counters["charge"] = 2
        self.assert_closed(game, bondwarden)
        self.ready(game, {"W": 1, "B": 2, "C": 1})
        self.cast(game, "A", bondwarden)
        self.resolve_top(game)
        self.choose_as(game, "A", targets=[recipient.ref])
        self.settle(game)
        self.assertEqual({"+1/+1": 1, "charge": 2}, dict(game.state.cards[recipient.object_id].counters))

        self.cast(game, "A", kill, [recipient.ref])
        self.resolve_top(game)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        self.choose_as(game, "A", targets=[target.ref])
        game = self.replay(game, load=True)
        self.settle(game)
        self.assertEqual({"+1/+1": 1, "charge": 2}, dict(game.state.cards[target.object_id].counters))
        self.assertEqual("battlefield", game.state.cards[bondwarden.object_id].zone)
        self.replay(game, load=True)

    def test_essence_channeler_reads_its_controllers_recorded_life_loss(self):
        game = self.session(12280614)
        source = self.add(game.engine, "Essence Channeler")
        own = self.add(game.engine, "Shock", zone="hand")
        other = self.add(game.engine, "Shock", seat="B", zone="hand", ref="channeler-opposing-shock")
        self.assert_closed(game, source)
        game.state.players["B"].mana_pool["R"] = 1
        self.ready(game, {"R": 1})

        def keywords():
            current = game.state.cards[source.object_id]
            return set(game.engine._combat_keywords(current))

        self.assertFalse({"flying", "vigilance"} & keywords())
        self.cast(game, "A", own, ["B"])
        self.settle(game)
        self.assertFalse({"flying", "vigilance"} & keywords())
        self.cast(game, "B", other, ["A"])
        self.settle(game)
        self.assertLessEqual({"flying", "vigilance"}, keywords())
        self.replay(game, load=True)

    def test_independent_life_gain_and_current_legendary_creature_cohort(self):
        game = self.session(1341001)
        source = self.aerith(game)
        source.counters['charge'] = 4
        gain = self.add(game.engine, 'Swords to Plowshares', zone='hand')
        victim = self.add(game.engine, 'Grizzly Bears', ref='life-gain-permanent')
        ordinary = self.add(game.engine, 'Grizzly Bears', ref='nonlegendary-creature')
        legendary = self.add(game.engine, 'Isamaru, Hound of Konda')
        second = self.add(game.engine, 'Yargle and Multani')
        noncreature = self.add(game.engine, 'Mox Amber')
        borrowed = self.add(game.engine, 'Garth One-Eye', seat='B')
        game.engine.change_control(borrowed.object_id, 'A', reason='Borrowed legendary recipient fixture')
        blink = self.add(game.engine, 'Flicker of Fate', zone='hand')
        kill = self.add(game.engine, 'Go for the Throat', zone='hand')
        self.ready(game, {'W': 2, 'C': 2, 'B': 1})
        self.assert_closed(game, source)
        self.assertIn('lifelink', game.engine._combat_keywords(source))
        self.cast(game, 'A', gain, [victim.ref])
        self.settle(game)
        self.assertEqual(42, game.state.players['A'].life)
        self.plus(game, source, 3)
        self.cast(game, 'A', kill, [source.ref])
        self.resolve_top(game)
        trigger = self.death_trigger(game, source)
        self.assertEqual(('A', {'+1/+1': 3, 'charge': 4}),
                         (trigger.controller, dict(self.sealed_counters(trigger))))
        self.assertFalse(trigger.targets)
        self.cast(game, 'A', blink, [borrowed.ref])
        self.resolve_top(game)
        self.assertEqual('B', game.state.cards[borrowed.object_id].controller)
        game = self.replay(game, load=True)
        self.settle(game)
        for recipient in (legendary, second):
            self.plus(game, recipient, 3)
            self.assertNotIn('charge', game.state.cards[recipient.object_id].counters)
        for excluded in (ordinary, noncreature, borrowed):
            self.plus(game, excluded, 0)
        self.private(game)
        self.replay(game, load=True)

    def test_legal_live_cohort_uses_independent_replacement_for_each_recipient(self):
        game = self.session(1341002)
        source = self.aerith(game, plus=3)
        first = self.add(game.engine, 'Isamaru, Hound of Konda')
        second = self.add(game.engine, 'Yargle and Multani')
        foreign = self.add(game.engine, 'Garth One-Eye', seat='B')
        effect = self.add(game.engine, 'Doubling Season')
        kill = self.add(game.engine, 'Go for the Throat', zone='hand')
        self.ready(game, {'B': 1, 'C': 1})
        self.assert_closed(game, source)
        self.assert_closed(game, effect)
        self.cast(game, 'A', kill, [source.ref])
        self.resolve_top(game)
        self.assertEqual(3, self.sealed_counters(self.death_trigger(game, source))['+1/+1'])
        game = self.replay(game, load=True)
        self.settle(game)
        self.plus(game, first, 6)
        self.plus(game, second, 6)
        self.plus(game, foreign, 0)
        self.replay(game, load=True)

    def test_blink_before_death_leaves_a_zero_count_and_no_counter_events(self):
        game = self.session(1341003)
        source = self.aerith(game)
        ally = self.add(game.engine, 'Isamaru, Hound of Konda')
        blink = self.add(game.engine, 'Flicker of Fate', zone='hand')
        kill = self.add(game.engine, 'Go for the Throat', zone='hand')
        self.ready(game, {'C': 2, 'W': 1, 'B': 1})
        old_identity = source.logical_object_id
        self.cast(game, 'A', blink, [source.ref])
        self.settle(game)
        self.assertNotEqual(old_identity, game.state.cards[source.object_id].logical_object_id)
        self.cast(game, 'A', kill, [source.ref])
        self.resolve_top(game)
        self.assertEqual({}, dict(self.sealed_counters(self.death_trigger(game, source))))
        game = self.replay(game, load=True)
        start = len(game.state.events)
        self.settle(game)
        self.plus(game, ally, 0)
        self.assertFalse(any(event.code == 'counter.add' for event in game.state.events[start:]))
        self.replay(game, load=True)

    def test_actual_control_and_reentry_keep_the_old_counter_amount(self):
        for index, owner in enumerate(('A', 'B')):
            with self.subTest(owner=owner):
                game = self.session(1341010 + index)
                source = self.aerith(game, seat=owner, plus=3)
                ally = self.add(game.engine, 'Isamaru, Hound of Konda')
                foreign = self.add(game.engine, 'Garth One-Eye', seat='B')
                theft = self.add(game.engine, 'Act of Treason', zone='hand') if owner == 'B' else None
                feign = self.add(game.engine, 'Feign Death', zone='hand')
                kill = self.add(game.engine, 'Go for the Throat', zone='hand')
                self.ready(game, {'R': 1, 'B': 2, 'C': 3})
                if theft is not None:
                    self.cast(game, 'A', theft, [source.ref])
                    self.settle(game)
                self.assertEqual('A', game.state.cards[source.object_id].controller)
                self.cast(game, 'A', feign, [source.ref])
                self.settle(game)
                original = source.logical_object_id
                self.cast(game, 'A', kill, [source.ref])
                self.resolve_top(game)
                self.assertEqual('trigger.order', game.state.pending_decision.kind)
                batch, = game.state.pending_trigger_batches
                group, = batch.groups
                self.assertEqual('A', group.controller)
                dying = next(item for item in group.items
                             if item.payload['semantic_key'].startswith(source.oracle_id + ':'))
                returning = next(item for item in group.items if item.ref != dying.ref)
                result = game.act('pilot:A', {'action_id': 'order', 'triggers': [dying.ref, returning.ref]})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(returning.ref, game.state.stack[-1].ref)
                self.resolve_top(game)
                returned = game.state.cards[source.object_id]
                self.assertEqual(('battlefield', owner), (returned.zone, returned.controller))
                self.assertNotEqual(original, returned.logical_object_id)
                self.plus(game, source, 1)
                trigger = self.death_trigger(game, source)
                self.assertEqual('A', trigger.controller)
                self.assertEqual(3, self.sealed_counters(trigger)['+1/+1'])
                game = self.replay(game, load=True)
                self.settle(game)
                self.plus(game, ally, 3)
                self.plus(game, foreign, 0)
                self.plus(game, source, 4 if owner == 'A' else 1)
                self.replay(game, load=True)

    def test_lethal_opposing_counters_do_not_erase_the_death_snapshot(self):
        game = self.session(1341020)
        source = self.aerith(game, plus=2)
        large = self.add(game.engine, 'Yargle and Multani')
        zenith = self.add(game.engine, "Black Sun's Zenith", zone='hand')
        self.ready(game, {'B': 2, 'C': 5})
        self.assert_closed(game, zenith)
        self.priority(game, 'A')
        result = game.act('pilot:A', {'action_id': f'cast:{zenith.ref}', 'x': 5, 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        self.assertEqual('graveyard', game.state.cards[source.object_id].zone)
        saved = self.sealed_counters(self.death_trigger(game, source))
        self.assertEqual((2, 5), (saved['+1/+1'], saved['-1/-1']))
        self.assertEqual(5, game.state.cards[large.object_id].counters['-1/-1'])
        game = self.replay(game, load=True)
        self.settle(game)
        self.assertEqual({'-1/-1': 3}, dict(game.state.cards[large.object_id].counters))
        self.replay(game, load=True)

    def test_exact_holder_rejects_other_event_and_counter_shapes(self):
        record = self.db.lookup('Aerith Gainsborough', fuzzy=False)
        for text in (record.oracle_text.replace('each legendary creature', 'each creature'),
                     record.oracle_text.replace('number of +1/+1 counters', 'number of charge counters'),
                     record.oracle_text.replace('Aerith Gainsborough dies', 'Aerith Gainsborough enters')):
            candidate = compile_oracle_card(replace(record, oracle_text=text),
                capability_registry=self.registry, capability_profile='commander_review')
            self.assertFalse(any(CAPABILITY in node.capability_dependencies for face in candidate.faces for node in face.nodes))
        game = self.session(1341030)
        source = self.aerith(game)
        self.assert_closed(game, source)
        program, = (program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if program.event == 'creature.dies.self')
        invalid = bind_semantic_program_runtime(replace(program, event='step.begin'),
            capability_registry=self.registry, profile='commander_review')
        self.assertFalse(invalid['strict'])
        deps = tuple(dep for dep in program.capability_dependencies if dep != CAPABILITY)
        reduced = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile='commander_review').to_dict())
        binding = bind_semantic_program_runtime(reduced, capability_registry=self.registry, profile='commander_review')
        self.assertIn('capability:undeclared_runtime_dependency:' + CAPABILITY, binding['blockers'])

    def triplets(self, seed, *, seat="A", zone="hand"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, TRIPLETS, seat=seat, zone=zone)
        self.assert_closed(game, source)
        return game, source

    def enter_triplets(self, game, source, **reserve):
        mana = {"G": 3, "C": 3}
        for color, amount in reserve.items():
            mana[color] = mana.get(color, 0) + amount
        self.ready(game, mana)
        self.cast_for(game, "A", source, reserve=reserve)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.until(game, lambda g: g.state.pending_decision.kind == "priority")
        trigger, = [item for item in game.state.stack if item.source_object_id == source.object_id]
        self.assertEqual("permanent.enter", trigger.context["event"])
        self.assertFalse(trigger.targets)
        self.assertFalse(self.triplet_tokens(game))
        return trigger

    def triplet_tokens(self, game):
        return [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token]

    def triplet_death(self, game, source, spell):
        self.cast(game, "A", spell, [source.ref])
        self.resolve_top(game)
        return self.death_trigger(game, source)

    def test_entrypair_whole_face(self):
        record = self.db.lookup(TRIPLETS, fuzzy=False)
        self.assertEqual(("32de1b70-f993-4423-b0ef-0762c2b4d1b1", "{3}{G}{G}{G}", "Creature — Satyr Warrior",
                          "3", "3"), (record.oracle_id, record.mana_cost, record.type_line, record.power, record.toughness))
        self.assertEqual(["G"], list(record.colors))
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=profile)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                face, = ir.faces
                trample, entry, death = face.nodes
                self.assertIn("trample", trample.mechanics)
                self.assertEqual(record.oracle_text.splitlines(), [
                    record.oracle_text[node.span.start:node.span.end] for node in face.nodes
                ])
                self.assertEqual((pair.TEMPLATE, named.TEMPLATE), (entry.template_id, death.template_id))
                self.assertEqual(("permanent.enter.self", "creature.dies.self"), (entry.event, death.event))
                self.assertIn("intervening_condition", entry.runtime_coverage)
                for node, owner in ((entry, pair), (death, named)):
                    self.assertTrue(node.lowerable)
                    self.assertTrue(set(owner.DEPENDENCIES).issubset(node.capability_dependencies))
                    self.assertEqual(owner.DEPENDENCIES, owner.node_dependencies(
                        node.effects, node.target_schema, node.mechanics))
                    self.assertFalse(any(e["op"].startswith("p2_") for e in node.effects))

    def test_entrypair_near_misses(self):
        from quorune.compiler.ir_model import SourceSpan
        from quorune.compiler.persistent_self_copy_trigger import copy_trigger_node

        _, entry, death = self.db.lookup(TRIPLETS).oracle_text.splitlines()

        def parse(line):
            return copy_trigger_node(
                printed_card_types=("creature",), node_id="front:n2", line=line, material_line=line,
                span=SourceSpan(0, len(line), 1), source_name="Example", capability_registry=None,
                capability_profile="commander_review", residuals=[],
            )

        node = parse(entry)
        self.assertEqual(pair.TEMPLATE, node.template_id)
        self.assertFalse(node.exact)
        self.assertEqual({"field": "token", "op": "eq", "value": False}, node.event_condition)
        self.assertEqual(2, node.effects[0]["quantity"])
        for old, new in (("create", "you may create"), ("this creature", "another creature"),
                         ("two tokens that are copies", "a token that's a copy"), ("it.", "it instead.")):
            self.assertIsNone(parse(entry.replace(old, new)))
        self.assertTrue(named.matches_line(death, card_name=TRIPLETS))
        self.assertTrue(named.matches_line(death.replace(TRIPLETS, "Example"), card_name="Example"))
        for old, new in (("power", "toughness"), ("each", "target"), ("put", "you may put"),
                         ("this creature", "another creature"), (TRIPLETS, "Example"), ("dies,", "dies instead,")):
            self.assertFalse(named.matches_line(death.replace(old, new), card_name=TRIPLETS))

    def test_entrypair_count(self):
        game, source = self.triplets(6036121)
        self.enter_triplets(game, source)
        self.resolve_top(game)
        first, second = self.triplet_tokens(game)
        event, = [event for event in game.state.events if event.code == "token.create"]
        self.assertEqual(2, event.details["base_quantity"])
        self.assertCountEqual([first.ref, second.ref], event.details["objects"])
        self.assertEqual(3, len({source.logical_object_id, first.logical_object_id, second.logical_object_id}))
        for token in (first, second):
            self.assertEqual("A", token.controller)
            self.assertEqual(TRIPLETS, game.engine._effective_card_data(token)["name"])
            self.assertEqual(3, game.engine._numeric_stat(token.object_id, "power"))
        self.assertFalse(game.state.stack)
        self.assertFalse(game.state.pending_trigger_batches)

    def test_entrypair_cast_and_return(self):
        game, source = self.triplets(6036122)
        blink = self.add(game.engine, "Flicker of Fate", zone="hand")
        bear = self.add(game.engine, "Grizzly Bears", zone="hand")
        self.enter_triplets(game, source, C=2, W=1, G=1)
        self.settle(game)
        original = game.state.cards[source.object_id].logical_object_id
        self.cast_for(game, "A", bear, reserve={"C": 1, "W": 1})
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        self.cast(game, "A", blink, [source.ref])
        self.resolve_top(game)
        self.assertNotEqual(original, game.state.cards[source.object_id].logical_object_id)
        trigger, = game.state.stack
        self.assertEqual(source.object_id, trigger.source_object_id)
        self.settle(game)
        self.assertEqual(4, len(self.triplet_tokens(game)))

    def test_entrypair_token_entry(self):
        game, source = self.triplets(6036123, zone="battlefield")
        game.engine.create_token("A", name="", copy_of=source.ref)
        self.ready(game, {})
        self.assertEqual(1, len(self.triplet_tokens(game)))
        self.assertFalse(game.state.stack)
        self.assertFalse(game.state.pending_trigger_batches)
        game, source = self.triplets(6036124)
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"U": 2})
        self.ready(game, {"G": 3, "C": 3})
        self.cast(game, "A", source)
        self.cast(game, "B", counter, [game.state.stack[-1].ref])
        self.settle(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertFalse(self.triplet_tokens(game))

    def test_entrypair_intervening(self):
        game, source = self.triplets(6036125)
        item = self.enter_triplets(game, source)
        program = game.engine.semantics.get(item.semantic_key)
        facts = item.context
        self.assertTrue(pair.recheck(game.engine, program, source.object_id, facts))
        for change in ({"token": None}, {"token": 0}, {"token": True}, {"card_object_identity": "returned"},
                       {"card": "different"}, {"intervening_condition": {}}, {"token_copy_references_v1": {}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                pair.recheck(game.engine, program, source.object_id, {**facts, **change})
        self.assertFalse(self.triplet_tokens(game))

    def test_entrypair_control(self):
        game, source = self.triplets(6036126)
        self.enter_triplets(game, source)
        game.engine.change_control(source.object_id, "B", reason="Control changed in response")
        self.resolve_top(game)
        self.assertEqual(["A", "A"], [token.controller for token in self.triplet_tokens(game)])
        game, source = self.triplets(6036127)
        counter = self.add(game.engine, "Stifle", zone="hand")
        trigger = self.enter_triplets(game, source, U=1)
        self.cast(game, "A", counter, [trigger.ref])
        self.settle(game)
        self.assertFalse(self.triplet_tokens(game))

    def test_entrypair_replacement(self):
        from quorune.token_creation import ResolvedTokenSpecs

        game, source = self.triplets(6036128)
        self.add(game.engine, "Doubling Season")
        self.add(game.engine, "Soul Warden")
        before = game.state.players["A"].life
        self.enter_triplets(game, source)
        self.settle(game)
        self.assertEqual(4, len(self.triplet_tokens(game)))
        self.assertEqual(before + 5, game.state.players["A"].life)
        event, = [e for e in game.state.events if e.code == "token.create"]
        self.assertEqual(2, event.details["base_quantity"])
        game, source = self.triplets(6036129)
        self.enter_triplets(game, source)
        with patch("quorune.token_creation._resolved_token_specs", return_value=ResolvedTokenSpecs((), (), ())) as plan:
            self.resolve_top(game)
        self.assertEqual(1, plan.call_count)
        self.assertFalse(self.triplet_tokens(game))

    def test_entrypair_layers(self):
        game, source = self.triplets(6036130)
        growth = self.add(game.engine, "Giant Growth", zone="hand")
        self.enter_triplets(game, source, G=1)
        self.cast(game, "A", growth, [source.ref])
        self.resolve_top(game)
        current = game.state.cards[source.object_id]
        current.tapped = True
        current.marked_damage = 1
        current.counters["+1/+1"] = 2
        self.assertEqual(8, game.engine._numeric_stat(current.object_id, "power"))
        self.resolve_top(game)
        self.assertEqual(2, len(self.triplet_tokens(game)))
        for token in self.triplet_tokens(game):
            self.assertFalse(token.tapped or token.counters or token.marked_damage or token.attached_to)
            self.assertEqual(3, game.engine._numeric_stat(token.object_id, "power"))

        from quorune.entry_results import record_persistent_copy
        from quorune.rules.persistent_public_copy import persistent_public_copy_values

        # A new copy effect changes layer one. Read it live or at departure,
        # never the entering values cached before the response.
        for index, leave in enumerate((False, True)):
            game, source = self.triplets(6036180 + index)
            model = self.add(game.engine, "Grizzly Bears")
            bounce = self.add(game.engine, "Unsummon", zone="hand")
            self.enter_triplets(game, source, U=1)
            current = game.state.cards[source.object_id]
            values = persistent_public_copy_values(game.engine, model, recipient=current)
            record_persistent_copy(current, values, host=game.engine)
            if leave:
                self.cast(game, "A", bounce, [source.ref])
                self.resolve_top(game)
            self.resolve_top(game)
            tokens = self.triplet_tokens(game)
            self.assertEqual(["Grizzly Bears", "Grizzly Bears"],
                             [game.engine._effective_card_data(token)["name"] for token in tokens])
            self.assertEqual([2, 2], [game.engine._numeric_stat(token.object_id, "power") for token in tokens])

    def test_entrypair_depart(self):
        game, source = self.triplets(6036131)
        blink = self.add(game.engine, "Flicker of Fate", zone="hand")
        old = self.enter_triplets(game, source, C=1, W=1)
        self.cast(game, "A", blink, [source.ref])
        self.resolve_top(game)
        original, returned = game.state.stack
        self.assertEqual(old.ref, original.ref)
        self.assertNotEqual(original.context["card_object_identity"], returned.context["card_object_identity"])
        self.resolve_top(game)
        self.assertEqual(2, len(self.triplet_tokens(game)))
        self.resolve_top(game)
        self.assertEqual(4, len(self.triplet_tokens(game)))
        self.replay(game)


    def triplet_assignment(self, game, attacker, blocker):
        from quorune.combat_damage_assignment import build_combat_damage_assignment_proposal
        from quorune.combat_damage_engine_adapter import EngineCombatDamageQuery
        from quorune.combat_damage_snapshot import (
            CombatAttackRelationship, CombatBlockRelationship, CombatDamageRecipient, CombatDamageSnapshot,
        )

        query = EngineCombatDamageQuery(game.engine)
        attack = CombatAttackRelationship(attacker.object_id, CombatDamageRecipient("B", "player:B", "B", "player", True))
        block = CombatBlockRelationship(attacker.object_id, blocker.object_id)
        snapshot = CombatDamageSnapshot(
            "combat-damage:1:0:0", 0, False, "A", (query.participant(attacker.object_id),
                                                   query.participant(blocker.object_id)),
            (attack,), (block,), frozenset({attacker.object_id}),
        )
        return build_combat_damage_assignment_proposal(seat="A", snapshot=snapshot)

    def test_entrypair_combat(self):
        game, source = self.triplets(6036132)
        blocker = self.add(game.engine, "Grizzly Bears", seat="B")
        self.enter_triplets(game, source)
        self.resolve_top(game)
        for attacker in (source, *self.triplet_tokens(game)):
            proposal = self.triplet_assignment(game, attacker, blocker)
            result = proposal.validate([
                {"source": attacker.ref, "target": blocker.ref, "amount": 2},
                {"source": attacker.ref, "target": "B", "amount": 1},
            ])
            self.assertEqual([2, 1], [row.amount for row in result])

    def test_entrypair_blocked(self):
        from quorune.combat_damage_assignment import CombatDamageAssignmentError

        game, source = self.triplets(6036133, zone="battlefield")
        blocker = self.add(game.engine, "Grizzly Bears", seat="B")
        large = self.add(game.engine, "Yargle and Multani", seat="B")
        for body in (blocker, large):
            proposal = self.triplet_assignment(game, source, body)
            with self.assertRaises(CombatDamageAssignmentError):
                proposal.validate([{"source": source.ref, "target": body.ref, "amount": 1},
                                   {"source": source.ref, "target": "B", "amount": 2}])
        legal, = proposal.validate([{"source": source.ref, "target": large.ref, "amount": 3}])
        self.assertEqual(3, legal.amount)

    def test_entrypair_zone(self):
        for index, (spell_name, zone) in enumerate((("Unsummon", "hand"), ("Swords to Plowshares", "exile"),
                                                    ("Murder", "exile"))):
            game, source = self.triplets(6036134 + index, zone="battlefield")
            if spell_name == "Murder":
                self.add(game.engine, "Rest in Peace")
            spell = self.add(game.engine, spell_name, zone="hand")
            self.ready(game, {"U": 1, "W": 1, "B": 2, "C": 1})
            self.cast(game, "A", spell, [source.ref])
            self.resolve_top(game)
            self.assertEqual(zone, game.state.cards[source.object_id].zone)
            self.assertFalse(game.state.stack)
        game, source = self.triplets(6036137)
        kill = self.add(game.engine, "Murder", zone="hand")
        self.enter_triplets(game, source, B=2, C=1)
        self.resolve_top(game)
        victim, survivor = self.triplet_tokens(game)
        trigger = self.triplet_death(game, victim, kill)
        self.assertTrue(trigger.context["token"])
        self.assertEqual([survivor.ref], [token.ref for token in self.triplet_tokens(game)])
        self.resolve_top(game)
        self.plus(game, survivor, 3)
        self.plus(game, source, 3)

    def test_entrypair_stack(self):
        for countered in (False, True):
            game, source = self.triplets(6036138 + int(countered))
            kill = self.add(game.engine, "Murder", zone="hand")
            counter = self.add(game.engine, "Stifle", zone="hand")
            entry = self.enter_triplets(game, source, B=2, C=1, U=1)
            death = self.triplet_death(game, source, kill)
            self.assertEqual([entry.ref, death.ref], [item.ref for item in game.state.stack])
            if countered:
                self.cast(game, "A", counter, [death.ref])
            self.resolve_top(game)
            self.assertEqual([entry.ref], [item.ref for item in game.state.stack])
            self.assertFalse(any(event.code == "counter.add" for event in game.state.events))
            self.resolve_top(game)
            self.assertEqual([3, 3], [game.engine._numeric_stat(token.object_id, "power")
                                     for token in self.triplet_tokens(game)])

    def test_entrypair_simultaneous(self):
        game, first = self.triplets(6036140, zone="battlefield")
        second = self.add(game.engine, TRIPLETS, ref="second")
        second.counters["+1/+1"] = 2
        opposing = self.add(game.engine, TRIPLETS, seat="B", ref="opposing")
        game.engine._move_cards_simultaneously(
            [(card.object_id, "graveyard") for card in (first, second, opposing)], reason="Simultaneous deaths",
        )
        self.ready(game, {})
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        self.until(game, lambda g: len(g.state.stack) == 3)
        self.assertEqual(["A", "A", "B"], [item.controller for item in game.state.stack])
        self.assertCountEqual([3, 5], [item.context[SCALAR_REFERENCE_CONTEXT]["source"]["power"]
                                       for item in game.state.stack[:2]])
        self.settle(game)
        self.assertFalse(any(e.code == "counter.add" for e in game.state.events))

    def test_entrypair_chain(self):
        game, source = self.triplets(6036141)
        kills = [self.add(game.engine, "Murder", zone="hand", ref=f"kill-{i}") for i in range(2)]
        self.enter_triplets(game, source, B=4, C=2)
        self.resolve_top(game)
        first, second = self.triplet_tokens(game)
        for victim, spell, amount in ((first, kills[0], 3), (second, kills[1], 6)):
            trigger = self.triplet_death(game, victim, spell)
            self.assertEqual(amount, trigger.context[SCALAR_REFERENCE_CONTEXT]["source"]["power"])
            self.resolve_top(game)
            self.assertEqual(2 * amount, game.engine._numeric_stat(source.object_id, "power"))
            if victim is first:
                self.plus(game, second, 3)
        game, survivor = self.triplets(6036142, zone="battlefield")
        others = [self.add(game.engine, TRIPLETS, ref=f"peer-{i}") for i in range(2)]
        game.engine._move_cards_simultaneously([(c.object_id, "graveyard") for c in others], reason="Same instant")
        self.ready(game, {})
        self.settle(game)
        self.assertEqual(9, game.engine._numeric_stat(survivor.object_id, "power"))

    def test_entrypair_boost(self):
        game, source = self.triplets(6036143, zone="battlefield")
        other = self.add(game.engine, TRIPLETS, ref="other")
        source.counters["+1/+1"] = 2
        source.marked_damage = 2
        growth = self.add(game.engine, "Giant Growth", zone="hand")
        kill = self.add(game.engine, "Murder", zone="hand")
        self.ready(game, {"B": 2, "C": 1, "G": 1})
        self.cast(game, "A", growth, [source.ref])
        self.resolve_top(game)
        trigger = self.triplet_death(game, source, kill)
        self.assertEqual(8, trigger.context[SCALAR_REFERENCE_CONTEXT]["source"]["power"])
        self.resolve_top(game)
        self.plus(game, other, 8)

        game, source = self.triplets(6036182, zone="battlefield")
        lord = self.add(game.engine, "Glorious Anthem")
        other = self.add(game.engine, TRIPLETS, ref="surviving-peer")
        self.assertEqual(4, game.engine._numeric_stat(source.object_id, "power"))
        game.engine._move_cards_simultaneously(
            [(card.object_id, "graveyard") for card in (lord, source)], reason="Simultaneous loss of anthem",
        )
        self.ready(game, {})
        trigger = self.death_trigger(game, source)
        self.assertEqual(4, trigger.context[SCALAR_REFERENCE_CONTEXT]["source"]["power"])
        self.resolve_top(game)
        self.plus(game, other, 4)

    def test_entrypair_nonpositive(self):
        for count in (3, 4):
            game, source = self.triplets(6036144 + count, zone="battlefield")
            other = self.add(game.engine, TRIPLETS, ref="other")
            source.counters["-1/-1"] = count
            self.ready(game, {})
            trigger = self.death_trigger(game, source)
            self.assertEqual(3 - count, trigger.context[SCALAR_REFERENCE_CONTEXT]["source"]["power"])
            self.resolve_top(game)
            self.plus(game, other, 0)
            self.assertFalse(any(event.code == "counter.add" for event in game.state.events))

    def test_entrypair_names(self):
        from quorune.entry_results import record_persistent_copy
        from quorune.rules.persistent_public_copy import persistent_public_copy_values

        game, source = self.triplets(6036149, zone="battlefield")
        matching = self.add(game.engine, "Grizzly Bears", ref="adopted-name")
        renamed = self.add(game.engine, TRIPLETS, ref="renamed")
        bear = self.add(game.engine, "Grizzly Bears", ref="other-name")
        phased = self.add(game.engine, TRIPLETS, ref="phased")
        enemy = self.add(game.engine, TRIPLETS, seat="B", ref="enemy")
        for model, recipient in ((source, matching), (bear, renamed)):
            values = persistent_public_copy_values(game.engine, model, recipient=recipient)
            record_persistent_copy(recipient, values, host=game.engine)
        phased.phased_out = True
        kill = self.add(game.engine, "Murder", zone="hand")
        self.ready(game, {"B": 2, "C": 1})
        self.triplet_death(game, source, kill)
        self.resolve_top(game)
        self.plus(game, matching, 3)
        for card in (renamed, bear, phased, enemy):
            self.plus(game, card, 0)

    def test_entrypair_responses(self):
        game, source = self.triplets(6036150, seat="B", zone="battlefield")
        game.engine.change_control(source.object_id, "A", reason="Borrowed source")
        borrowed = self.add(game.engine, TRIPLETS, seat="B", ref="borrowed")
        lost = self.add(game.engine, TRIPLETS, ref="lost")
        kill = self.add(game.engine, "Murder", zone="hand")
        self.ready(game, {"B": 2, "C": 1})
        trigger = self.triplet_death(game, source, kill)
        self.assertEqual("A", trigger.controller)
        game.engine.change_control(borrowed.object_id, "A", reason="Gained while pending")
        game.engine.change_control(lost.object_id, "B", reason="Lost while pending")
        self.resolve_top(game)
        self.plus(game, borrowed, 3)
        self.plus(game, lost, 0)


    def test_entrypair_untargeted(self):
        game, source = self.triplets(6036151, zone="battlefield")
        recipients = [self.add(game.engine, TRIPLETS, ref=keyword) for keyword in ("Shroud", "Hexproof")]
        for card in recipients:
            card.temporary_keywords = [card.ref]
        kill = self.add(game.engine, "Murder", zone="hand")
        self.ready(game, {"B": 2, "C": 1})
        trigger = self.triplet_death(game, source, kill)
        self.assertFalse(trigger.targets)
        start = len(game.state.events)
        self.resolve_top(game)
        for target in recipients:
            self.plus(game, target, 3)
        self.assertFalse(any("target" in event.code or "ward" in event.code for event in game.state.events[start:]))

    def test_entrypair_independent(self):
        for index, (replacement, expected) in enumerate((("Doubling Season", 6), ("Solemnity", 0))):
            game, source = self.triplets(6036152 + index, zone="battlefield")
            allies = [self.add(game.engine, TRIPLETS, ref=f"ally-{i}") for i in range(2)]
            self.add(game.engine, replacement)
            kill = self.add(game.engine, "Murder", zone="hand")
            self.ready(game, {"B": 2, "C": 1})
            self.triplet_death(game, source, kill)
            start = len(game.state.events)
            self.resolve_top(game)
            for target in allies:
                self.plus(game, target, expected)
            # A prohibited placement still records the request, with zero counters placed.
            receipts = [event.details for event in game.state.events[start:] if event.code == "counter.add"]
            self.assertCountEqual(
                [(target.ref, "+1/+1", 3, expected, 0, expected) for target in allies],
                [(row["object"], row["counter"], row["requested"], row["placed"], row["before"], row["after"])
                 for row in receipts],
            )

    def test_entrypair_empty(self):
        for index, response in enumerate(("Unsummon", "Stifle")):
            game, source = self.triplets(6036154 + index, zone="battlefield")
            ally = self.add(game.engine, TRIPLETS, ref="only-recipient")
            kill = self.add(game.engine, "Murder", zone="hand")
            spell = self.add(game.engine, response, zone="hand")
            self.ready(game, {"U": 1, "B": 2, "C": 1})
            trigger = self.triplet_death(game, source, kill)
            self.cast(game, "A", spell, [trigger.ref if response == "Stifle" else ally.ref])
            self.settle(game)
            self.plus(game, ally, 0)
            self.assertFalse(any(e.code == "counter.add" for e in game.state.events))

    def test_entrypair_authority(self):
        game, source = self.triplets(6036156)
        kill = self.add(game.engine, "Murder", zone="hand")
        entry = self.enter_triplets(game, source, C=1, B=2)
        death = self.triplet_death(game, source, kill)
        before = authoritative_state_hash(game.state)
        for actor, command in (("B", {"action_id": "pass"}), ("A", {"action_id": "choose", "source": entry.ref}),
                               ("A", {"action_id": "choose", "amount": 9, "targets": [source.ref]})):
            self.assertFalse(game.act("pilot:" + actor, command).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        program = game.engine.semantics.get(death.semantic_key)
        death.context["currently_resolving"] = True
        try:
            for changed in ({"source": entry.ref}, {"amount": 9}, {named.FIELD: "Grizzly Bears"}):
                with self.assertRaises(ValueError):
                    named.bind(game.engine, death, {**program.effects[0], **changed})
            with self.assertRaises(ValueError):
                named.bind(game.engine, replace(death, ref=entry.ref), program.effects[0])
            with patch.dict(death.context, {SCALAR_REFERENCE_CONTEXT: {}}), self.assertRaises(ValueError):
                named.bind(game.engine, death, program.effects[0])
        finally:
            death.context.pop("currently_resolving")
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.resolve_top(game)
        self.resolve_top(game)
        self.assertEqual(2, len(self.triplet_tokens(game)))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "source": death.ref}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_entrypair_rollback(self):
        from quorune import counter_state, token_creation
        from quorune.errors import GameRuleError

        def interrupt(game, owner, method):
            original = getattr(owner, method)
            observed = []

            def fail_after_first(*args, **kwargs):
                original(*args, **kwargs)
                observed.append(True)
                raise GameRuleError("Injected failure after first write")

            with patch.object(owner, method, fail_after_first):
                for _ in range(8):
                    before = authoritative_state_hash(game.state), len(game.commands)
                    actor, = game.pending_principals()
                    if not game.act(actor, {"action_id": "pass"}).ok:
                        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))
                        break
                else:
                    self.fail("The interrupted transaction did not reject the command")
            self.assertEqual([True], observed)
            result = game.act(actor, {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)

        game, source = self.triplets(6036157)
        kill = self.add(game.engine, "Murder", zone="hand")
        self.enter_triplets(game, source, C=1, B=2)
        interrupt(game, token_creation, "_commit_token_object")
        self.assertEqual(2, len(self.triplet_tokens(game)))
        self.triplet_death(game, source, kill)
        interrupt(game, counter_state._CounterAdapter, "apply_final")
        for card in self.triplet_tokens(game):
            self.plus(game, card, 3)
        self.replay(game, load=True)

    def test_entrypair_replay(self):
        def resume(game):
            resumed = self.replay(game, load=True)
            self.assertEqual(game.pending_principals(), resumed.pending_principals())
            for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
                packet = resumed.packet(viewer, full=True)
                if viewer != "pilot:A":
                    self.assertNotIn("private-recipient-hand", json.dumps(packet))
                self.assertEqual((game.packet(viewer, full=True).get("decision") or {}).get("kind"),
                                 (packet.get("decision") or {}).get("kind"))
            return resumed

        game, source = self.triplets(6036158)
        kill = self.add(game.engine, "Murder", zone="hand")
        self.enter_triplets(game, source, C=1, B=2)
        game = resume(game)
        self.resolve_top(game)
        self.triplet_death(game, source, kill)
        game = resume(game)
        self.resolve_top(game)
        for token in self.triplet_tokens(game):
            self.plus(game, token, 3)
        self.replay(game)
        game, source = self.triplets(6036159, zone="battlefield")
        recipient = self.add(game.engine, TRIPLETS, ref="recipient")
        scales = self.add(game.engine, "Hardened Scales")
        self.add(game.engine, "Doubling Season")
        kill = self.add(game.engine, "Murder", zone="hand")
        self.ready(game, {"C": 1, "B": 2})
        self.triplet_death(game, source, kill)
        self.assertEqual("replacement.order", self.resolve(game).kind)
        game = resume(game)
        choices = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        option, = [row["id"] for row in choices if row["source"] == scales.ref]
        self.choose_as(game, "A", replacement=option)
        self.settle(game)
        self.plus(game, recipient, 8)
        self.replay(game)

    def test_entrypair_withdraw(self):
        record = self.db.lookup(TRIPLETS)
        for profile in ("traditional", "commander_duel", "commander_review"):
            denied = compile_oracle_card(record, capability_registry=None, capability_profile=profile)
            self.assertNotEqual("exact", denied.status)
            game, source = self.triplets(6036160)
            trample, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                        if "combat.damage.assignment.trample" in p.capability_dependencies]
            dependencies = [dep for dep in trample.capability_dependencies if dep != "combat.damage.assignment.trample"]
            stripped = replace(trample, capability_dependencies=dependencies,
                               capability_closure=(self.registry.closure(dependencies, profile=profile).to_dict()
                                                   if dependencies else None))
            self.assertFalse(bind_semantic_program_runtime(
                stripped, capability_registry=self.registry, profile=profile)["strict"])
            for owner, event in ((pair, "permanent.enter.self"), (named, "creature.dies.self")):
                program, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id) if p.event == event]
                self.assertEqual(owner.DEPENDENCIES, owner.runtime_dependencies(program))
                for removed in owner.DEPENDENCIES:
                    deps = [dep for dep in program.capability_dependencies if dep != removed]
                    reduced = replace(program, capability_dependencies=deps,
                                      capability_closure=self.registry.closure(deps, profile=profile).to_dict())
                    result = bind_semantic_program_runtime(reduced, capability_registry=self.registry, profile=profile)
                    self.assertFalse(result["strict"], (profile, removed))
                with self.assertRaises(ValueError):
                    owner.runtime_dependencies(replace(program, event="step.begin"))

    def test_entrypair_mutation(self):
        from types import SimpleNamespace
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        def candidate(owner, instruction, event, condition, mechanics):
            return SimpleNamespace(
                effects=[instruction], handlers=[], ability_id="trigger:front:n2",
                provenance={"template_id": owner.TEMPLATE}, capability_dependencies=owner.DEPENDENCIES,
                active_zone="battlefield", event=event, event_condition=condition, target_schema=None,
                trigger_limit=None, cost_schema=None,
                coverage=[owner.MECHANIC, CURRENT_ABILITY_FRAGMENT_COVERAGE,
                          "cr-603-handling-triggered-abilities", *mechanics],
            )

        entry = candidate(pair, pair.effect(), "permanent.enter.self",
                          {"field": "token", "op": "eq", "value": False},
                          ["intervening_condition", "cr-111-tokens", "cr-707-copying-objects"])
        death = candidate(named, named.effect(TRIPLETS), "creature.dies.self", None, ["cr-122-counters"])
        for owner, program, mutations in (
            (pair, entry, ({"event_condition": None}, {"event_condition": {"field": "token", "op": "eq", "value": 0}},
                           {"effects": [{**entry.effects[0], "quantity": 1}]})),
            (named, death, ({"effects": [{**death.effects[0], "amount": 3}]},
                            {"effects": [{**death.effects[0], "amount": {
                                **death.effects[0]["amount"], "characteristic": "toughness"}}]},
                            {"effects": [{**death.effects[0], named.FIELD: ""}]})),
        ):
            self.assertEqual(owner.DEPENDENCIES, owner.runtime_dependencies(program))
            for mutation in mutations:
                with patch.dict(vars(program), mutation), self.assertRaises(ValueError):
                    owner.runtime_dependencies(program)
            self.assertEqual(owner.DEPENDENCIES, owner.runtime_dependencies(program))

    def check_triplet_copy_authority(self, game, owner):
        original, copied = game.state.stack
        self.assertEqual(("triggered_ability", "B", original.ref, original.semantic_key, original.source_object_id),
                         (copied.kind, copied.controller, copied.context["copied_from_stack"],
                          copied.semantic_key, copied.source_object_id))
        self.assertNotEqual(original.ref, copied.ref)
        program = game.engine.semantics.get(copied.semantic_key)
        before = authoritative_state_hash(game.state)
        for parent in ("", None, copied.ref, "S-forged"):
            with patch.dict(copied.context, {"currently_resolving": True, "copied_from_stack": parent}):
                with self.assertRaises(ValueError):
                    owner.bind(game.engine, copied, program.effects[0])
        with patch.dict(copied.context, {"currently_resolving": True}):
            del copied.context["copied_from_stack"]
            with self.assertRaises(ValueError):
                owner.bind(game.engine, copied, program.effects[0])
        with patch.dict(original.context, {"currently_resolving": True, "copied_from_stack": copied.ref}):
            with self.assertRaises(ValueError):
                owner.bind(game.engine, original, program.effects[0])
        with patch.dict(original.context, {"currently_resolving": True}), patch.object(original, "controller", "C"):
            with self.assertRaises(ValueError):
                owner.bind(game.engine, original, program.effects[0])
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_entrypair_opposing_entry_copy(self):
        game, source = self.triplets(6036191)
        observer = self.add(game.engine, "Aboleth Spawn", seat="B")
        self.assert_closed(game, observer)
        parent = self.enter_triplets(game, source)
        self.assertEqual(parent.stack_id, game.state.stack[-1].context["event_id"])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.choose_as(game, "B", choice="apply")
        self.check_triplet_copy_authority(game, pair)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(["B", "B"], [token.controller for token in self.triplet_tokens(game)])
        self.assertEqual([parent.ref], [item.ref for item in game.state.stack])
        self.resolve_top(game)
        self.assertCountEqual(["A", "A", "B", "B"], [token.controller for token in self.triplet_tokens(game)])
        self.assertFalse(game.state.stack or game.state.pending_trigger_batches)
        self.assertEqual(2, sum(event.code == "token.create" for event in game.state.events))
        self.replay(game)

    def opposing_triplet_death(self, seed, *, replacements=False):
        game, source = self.triplets(seed, zone="battlefield")
        source.counters["+1/+1"] = 2
        first = self.add(game.engine, TRIPLETS, ref="original-ally")
        second = self.add(game.engine, TRIPLETS, seat="B", ref="copy-ally")
        other = self.add(game.engine, "Grizzly Bears", seat="B")
        if replacements:
            self.add(game.engine, "Doubling Season", seat="B", ref="double")
            self.add(game.engine, "Hardened Scales", seat="B", ref="increment")
        kill = self.add(game.engine, "Murder", zone="hand")
        counter = self.add(game.engine, "Stifle", zone="hand")
        favor = self.add(game.engine, "Return the Favor", seat="B", zone="hand")
        self.assert_closed(game, favor)
        game.state.players["B"].mana_pool.update({"R": 3})
        self.ready(game, {"C": 1, "B": 2, "U": 1})
        self.cast_for(game, "A", kill, [source.ref], reserve={"U": 1})
        self.resolve_top(game)
        parent = self.death_trigger(game, source)
        self.priority(game, "B")
        result = game.act("pilot:B", {"action_id": "cast:" + favor.ref, "modes": ["mode_1"],
                                     "targets": [parent.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        self.check_triplet_copy_authority(game, named)
        copied = game.state.stack[-1]
        self.assertEqual("A", copied.context["previous_controller"])
        self.assertEqual(5, copied.context[SCALAR_REFERENCE_CONTEXT]["source"]["power"])
        return game, first, second, other, counter

    def test_entrypair_opposing_death_copy(self):
        game, first, second, other, _ = self.opposing_triplet_death(6036192)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.plus(game, first, 0)
        self.plus(game, second, 5)
        self.plus(game, other, 0)
        self.resolve_top(game)
        self.plus(game, first, 5)
        self.plus(game, second, 5)
        self.plus(game, other, 0)
        self.replay(game)

    def test_entrypair_copy_survives_countered_parent_and_replacement_order(self):
        for index, (replacement, amount) in enumerate((("double", 11), ("increment", 12))):
            with self.subTest(first=replacement):
                game, first, second, other, counter = self.opposing_triplet_death(6036193 + index, replacements=True)
                parent, copied = game.state.stack
                self.cast(game, "A", counter, [parent.ref])
                self.resolve_top(game)
                self.assertEqual([copied.ref], [item.ref for item in game.state.stack])
                game = self.replay(game, load=True)
                self.assertEqual("replacement.order", self.resolve(game).kind)
                self.assertEqual(["pilot:B"], game.pending_principals())
                self.plus(game, second, 0)
                game = self.replay(game, load=True)
                options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
                self.assertCountEqual(["double", "increment"], [option["source"] for option in options])
                chosen, = [option["id"] for option in options if option["source"] == replacement]
                # The original controller cannot order the copy controller's replacements.
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {"action_id": "choose", "replacement": chosen}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.choose_as(game, "B", replacement=chosen)
                self.settle(game)
                self.plus(game, first, 0)
                self.plus(game, second, amount)
                self.plus(game, other, 0)
                self.assertEqual([amount], [e.details["placed"] for e in game.state.events if e.code == "counter.add"])
                self.replay(game)

    def test_entrypair_scalar_counter_routing(self):
        from quorune import counter_placement_sets as sets
        from quorune.query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY
        from quorune.semantics import SemanticProgram

        game, source = self.triplets(6036195, zone="battlefield")
        death, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                  if p.event == "creature.dies.self"]
        self.assertEqual(named.DEPENDENCIES, sets.scalar_counter_set_program_dependencies(death))
        binding = bind_semantic_program_runtime(death, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(binding["strict"], binding["blockers"])

        combat = SemanticProgram(
            key="fixture:source-power-combat", label="Source power at beginning of combat",
            ability_id="trigger:front:n1", event="step.begin", active_zone="battlefield",
            event_condition=sets.SOURCE_POWER_COMBAT_COUNTER_CONDITION,
            effects=[sets.source_power_combat_counter_effect()],
        )
        required = sets.scalar_counter_set_program_dependencies(combat)
        self.assertIn(DECLARED_AMOUNT_CAPABILITY, required)
        self.assertNotIn(named.CAPABILITY, required)
        self.assertEqual(sets.source_power_combat_counter_program_dependencies(combat), required)
        with self.assertRaises(sets.CounterPlacementSetError):
            sets.scalar_counter_set_program_dependencies(replace(combat, event_condition=None))
        with self.assertRaises(sets.CounterPlacementSetError):
            sets.scalar_counter_set_program_dependencies(replace(combat, event=death.event))

    def test_entrypair_scalar_counter_denials(self):
        from quorune import counter_placement_sets as sets

        game, source = self.triplets(6036196, zone="battlefield")
        death, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                  if p.event == "creature.dies.self"]
        raw, = death.effects
        for change_index, change in enumerate((
            {"effects": [{key: value for key, value in raw.items() if key != named.FIELD}]},
            {"effects": [{**raw, "amount": sets.source_power_combat_counter_amount()}]},
            {"effects": [{**raw, "amount": {**raw["amount"], "characteristic": "toughness"}}]},
            {"event": "step.begin", "event_condition": sets.SOURCE_POWER_COMBAT_COUNTER_CONDITION},
            {"effects": [raw, raw]},
        )):
            with self.subTest(change_index=change_index), self.assertRaises(ValueError):
                sets.scalar_counter_set_program_dependencies(replace(death, **change))
        for extra in (sets.SOURCE_POWER_COMBAT_TARGET_COUNTER_CAPABILITY,
                      sets.SOURCE_POWER_COMBAT_TARGET_HASTE_CAPABILITY):
            dependencies = [*death.capability_dependencies, extra]
            mixed = replace(death, capability_dependencies=dependencies,
                            capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict())
            with self.subTest(extra=extra), self.assertRaises(sets.CounterPlacementSetError):
                sets.scalar_counter_set_program_dependencies(mixed)
