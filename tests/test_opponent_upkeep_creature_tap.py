"""Exercise a scheduled opponent's creature and both Delirium timing checks."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.event_player_targets import is_graveyard_type_opponent_upkeep_binding
from scripts.build_test_database import build_fixture_database


CARD = 'Topplegeist'
PROFILE = 'commander_review'


class OpponentUpkeepCreatureTapTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / 'opponent-upkeep-tap.sqlite3'
        fixtures = ROOT / 'tests/fixtures'
        build_fixture_database([fixtures / name for name in (
            'bound-effect-program-cards.json', 'topplegeist-cards.json', 'all-player-turn-rule-cards.json',
            'state-qualified-zone-cards.json', 'enchanted-player-static-cards.json',
            'scheduled-player-land-untap-cards.json',
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = 'Generic Bound Commander'
        cls.deck = DeckDefinition('Opponent upkeep target', [
            DeckEntry(commander, 1, 'commander'), DeckEntry('Generic Bound Plains', 30),
        ], [commander])

    def begin(self, game, active='A', mana=None):
        game.state.config.semantic_policy = 'trusted_only'
        self.prepare(game, active=active, mana=mana)
        game.state.last_normal_turn_player = active
        self.checkpoint(game)

    def upkeep(self, game, seat):
        def at_upkeep(current):
            return current.state.active_player == seat and current.state.step == 'upkeep'

        for _ in range(len(game.state.players) + 1):
            self.until(game, lambda current: at_upkeep(current) or (
                current.state.pending_decision is not None and current.state.pending_decision.kind == 'cleanup.discard'
            ))
            if at_upkeep(game):
                return
            principal, = game.pending_principals()
            ctx = game.packet(principal, full=True)['decision']['ctx']
            cards = [row['id'] for row in ctx['hand'] if row['id'] != 'late-response'][:ctx['count']]
            outcome = game.act(principal, {'action_id': 'discard', 'cards': cards})
            self.assertTrue(outcome.ok, outcome.summary)
        self.fail(f"The expected upkeep for {seat} did not begin")

    def graveyard_cards(self, game, *, instant=True):
        self.add(game.engine, 'Dryad Arbor', zone='graveyard')
        if instant:
            self.add(game.engine, 'Unsummon', zone='graveyard', ref='graveyard-instant')
        return self.add(game.engine, 'Sol Ring', zone='graveyard')

    def test_complete_source_requires_the_exact_schedule_condition_and_creature_scope(self):
        card = self.db.lookup(CARD, fuzzy=False)
        settings = {'capability_registry': self.registry, 'capability_profile': PROFILE}
        compiled = compile_oracle_card(card, **settings)
        self.assertEqual('exact', compiled.status, compiled.material_residuals)
        node, = (item for item in compiled.faces[0].nodes if item.event == 'step.begin')
        original_line = card.oracle_text.splitlines()[2]
        self.assertEqual(original_line, card.oracle_text[node.span.start:node.span.end])
        self.assertTrue(is_graveyard_type_opponent_upkeep_binding(node.event, node.event_condition))
        self.assertEqual('$context.player', node.target_schema['controller_seat'])
        self.assertEqual(({'op': 'tap', 'card': '$target.0'},), tuple(node.effects))
        for new_line in (
            "At the beginning of each opponent's upkeep, tap target creature that player controls.",
            original_line.replace('target creature', 'target land'),
            original_line.replace("opponent's upkeep", "opponent's draw step"),
        ):
            changed = replace(card, oracle_text='\n'.join((*card.oracle_text.splitlines()[:2], new_line)))
            self.assertNotEqual('exact', compile_oracle_card(changed, **settings).status)
        game = self.session(60340501)
        source = self.add(game.engine, CARD)
        self.assert_closed(game, source)
        program, = [p for p in game.engine.semantics.programs_for_oracle(card.oracle_id) if p.event == 'step.begin']
        for changed in (replace(program, event_condition={'field': 'step', 'op': 'eq', 'value': 'upkeep'}),
                        replace(program, target_schema={**program.target_schema, 'count': True}),
                        replace(program, effects=[{'op': 'untap', 'card': '$target.0'}])):
            self.assertFalse(bind_semantic_program_runtime(changed, capability_registry=self.registry,
                                                           profile=PROFILE)['strict'])
        with patch('quorune.compiler.event_player_target_results.is_graveyard_type_opponent_upkeep_binding',
                   return_value=False):
            self.assertNotEqual('exact', compile_oracle_card(card, **settings).status)

    def test_three_cards_supply_four_types_and_losing_one_stops_resolution(self):
        for remove_type in (False, True):
            with self.subTest(remove_type=remove_type):
                game = self.session(60340502 + remove_type)
                source = self.add(game.engine, CARD)
                target = self.add(game.engine, 'Grizzly Bears', seat='B', ref='upkeep-player-creature')
                other = self.add(game.engine, 'Grizzly Bears', seat='C', ref='other-player-creature')
                ring = self.graveyard_cards(game)
                if remove_type:
                    self.add(game.engine, 'Swamp', seat='D')
                    cremate = self.add(game.engine, 'Cremate', zone='hand', seat='D')
                self.assert_closed(game, source)
                self.begin(game)
                self.upkeep(game, 'B')
                pending = game.state.pending_decision
                self.assertEqual(('semantic.target', ['A']), (pending.kind, pending.actors))
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act('pilot:A', {'action_id': 'choose', 'targets': [other.ref]}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.target(game, 'A', [target.ref])
                trigger, = [item for item in game.state.stack if item.source_object_id == source.object_id]
                self.assertEqual(('A', 'B', [target.ref]), (trigger.controller, trigger.context['player'], trigger.targets))
                if remove_type:
                    self.cast_for(game, 'D', cremate, [ring.ref])
                    self.resolve_top(game)
                    self.assertEqual('exile', game.state.cards[ring.object_id].zone)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertIs(game.state.cards[target.object_id].tapped, not remove_type)
                self.assertFalse(game.state.cards[other.object_id].tapped)
                self.replay(game)

    def test_a_missing_type_at_the_beginning_cannot_retroactively_trigger(self):
        game = self.session(60340504)
        source = self.add(game.engine, CARD)
        self.add(game.engine, 'Grizzly Bears', seat='B', ref='upkeep-creature')
        target = self.add(game.engine, 'Grizzly Bears', seat='C', ref='late-bounce-target')
        self.add(game.engine, 'Island')
        response = self.add(game.engine, 'Unsummon', zone='hand', ref='late-response')
        self.graveyard_cards(game, instant=False)
        self.assert_closed(game, source)
        self.begin(game)
        self.upkeep(game, 'B')
        self.assertEqual('priority', game.state.pending_decision.kind)
        self.assertEqual([], game.state.stack)
        self.cast_for(game, 'A', response, [target.ref])
        self.resolve_top(game)
        self.assertEqual('graveyard', game.state.cards[response.object_id].zone)
        self.assertEqual([], game.state.stack)
        self.replay(game)

    def test_own_upkeep_never_triggers_and_entry_tap_is_independent(self):
        game = self.session(60340505)
        source = self.add(game.engine, CARD)
        self.add(game.engine, 'Grizzly Bears', seat='A')
        self.graveyard_cards(game)
        self.assert_closed(game, source)
        self.begin(game, active='D')
        self.upkeep(game, 'A')
        self.assertEqual('priority', game.state.pending_decision.kind)
        self.assertEqual([], game.state.stack)
        self.replay(game)

        game = self.session(60340506)
        source = self.add(game.engine, CARD, zone='hand')
        target = self.add(game.engine, 'Grizzly Bears', seat='C')
        self.assert_closed(game, source)
        self.begin(game, mana={'W': 1})
        self.cast_for(game, 'A', source)
        self.resolve_top(game)
        self.target(game, 'A', [target.ref])
        self.resolve_top(game)
        self.assertTrue(game.state.cards[target.object_id].tapped)
        self.replay(game)


def _synthetic_upkeep_source():
    from test_qualified_zone_event_queries import query_record

    text = (
        "At the beginning of each opponent's upkeep, that player loses 2 life and you put "
        "a -1/-1 counter on up to one target creature that player controls."
    )
    return replace(query_record(text), name="Synthetic Quarry Overseer", oracle_id="fixture:quarry-overseer")


class OpponentUpkeepLifeCounterBindingTests(unittest.TestCase):
    def test_synthetic_upkeep_loss_and_optional_counter_share_the_active_opponent(self):
        from types import SimpleNamespace

        from quorune.rules.event_player_targets import event_player_target_runtime_dependencies
        from quorune.rules.opponent_upkeep_life_counter import CAPABILITY, TEMPLATE
        from quorune.rules.scheduled_player_shapes import scheduled_player_departure_runtime_dependencies

        record = _synthetic_upkeep_source()
        line = record.oracle_text
        registry = load_default_capability_registry()
        compiled = compile_oracle_card(record, capability_registry=registry, capability_profile=PROFILE)
        node, = (candidate for candidate in compiled.faces[0].nodes if candidate.template_id == TEMPLATE)
        self.assertEqual(line, record.oracle_text[node.span.start:node.span.end])
        self.assertEqual("step.begin", node.event)
        self.assertEqual("$context.player", node.target_schema["controller_seat"])
        self.assertEqual(1, node.target_schema["up_to"])
        self.assertEqual(
            ({"op": "lose_life", "player": "$context.player", "amount": 2},
             {"op": "place_counters_on_targets", "cards": "$targets", "maximum_targets": 1,
              "counter": "-1/-1", "amount": 1, "source": "$source"}),
            node.effects,
        )
        program = dict(
            active_zone=node.active_zone, event=node.event, event_condition=node.event_condition,
            effects=node.effects, target_schema=node.target_schema, handlers=(), cost_schema=None, trigger_limit=None,
            coverage=node.runtime_coverage, capability_dependencies=node.capability_dependencies,
            provenance={"template_id": node.template_id},
        )
        bound = SimpleNamespace(**program)
        scheduled = scheduled_player_departure_runtime_dependencies(bound)
        self.assertIn(CAPABILITY, scheduled)
        self.assertEqual(scheduled, event_player_target_runtime_dependencies(bound))

        for changed in (
            {"event": "phase.begin"},
            {"event_condition": {"field": "step", "op": "eq", "value": "upkeep"}},
            {"target_schema": {**node.target_schema, "controller_seat": "C"}},
            {"target_schema": {**node.target_schema, "up_to": True}},
            {"effects": ({**node.effects[0], "amount": False}, node.effects[1])},
            {"effects": ({**node.effects[0], "player": "$controller"}, node.effects[1])},
        ):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                scheduled_player_departure_runtime_dependencies(SimpleNamespace(**{**program, **changed}))

    def test_synthetic_upkeep_opponent_condition_mutation_is_killed(self):
        from types import SimpleNamespace

        from quorune.rules import opponent_upkeep_life_counter as owner
        from quorune.rules.scheduled_player_shapes import scheduled_player_departure_runtime_dependencies

        any_upkeep = {"field": "step", "op": "eq", "value": "upkeep"}
        invalid = SimpleNamespace(
            active_zone="battlefield", event="step.begin", event_condition=any_upkeep,
            effects=owner.effects(2), target_schema=owner.target_schema(), handlers=(), cost_schema=None,
            trigger_limit=None, coverage=(owner.SCHEDULED_PLAYER_DEPARTURE_COVERAGE,),
            capability_dependencies=(owner.CAPABILITY,), provenance={"template_id": owner.TEMPLATE},
        )

        def requires_opponent_scope():
            with self.assertRaisesRegex(ValueError, "exact current participant"):
                scheduled_player_departure_runtime_dependencies(invalid)

        requires_opponent_scope()
        with patch.object(owner, "upkeep_condition", return_value=any_upkeep) as missing_opponent_check:
            with self.assertRaisesRegex(AssertionError, "ValueError not raised"):
                requires_opponent_scope()
            missing_opponent_check.assert_called_once_with()


class _SyntheticUpkeepCatalog:
    def __init__(self):
        self.source = _synthetic_upkeep_source()
        self.leader = replace(self.source, oracle_text="", type_line="Legendary Creature — Construct",
                              name="Synthetic Quarry Speaker", oracle_id="fixture:quarry-speaker")
        self.land = replace(self.source, oracle_text="", type_line="Basic Land — Plains",
                            mana_cost="", mana_value=0, colors=(), power=None, toughness=None, produced_mana=("W",),
                            name="Synthetic Quarry Ground", oracle_id="fixture:quarry-ground")
        self.creature = replace(self.source, oracle_text="", type_line="Creature — Construct",
                                name="Synthetic Quarry Guard", oracle_id="fixture:quarry-guard")
        self.records = (self.source, self.leader, self.land, self.creature)

    def lookup(self, name, *, fuzzy=True):
        return next(card for card in self.records if card.name.casefold() == name.casefold())

    def by_oracle_id(self, oracle_id):
        return next(card for card in self.records if card.oracle_id == oracle_id)

    def require_oracle_id(self, oracle_id):
        self.by_oracle_id(oracle_id)

    def rulings(self, _record):
        return ()

    def metadata(self):
        return {"test_catalog": "original-synthetic-quarry-v1"}


class OpponentUpkeepLifeCounterNativeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = InheritedNativeFixture.session
    add = InheritedNativeFixture.add
    prepare = InheritedNativeFixture.prepare
    checkpoint = InheritedNativeFixture.checkpoint
    until = InheritedNativeFixture.until
    resolve = InheritedNativeFixture.resolve
    replay = InheritedNativeFixture.replay
    assert_closed = InheritedNativeFixture.assert_closed
    begin = OpponentUpkeepCreatureTapTests.begin
    upkeep = OpponentUpkeepCreatureTapTests.upkeep

    @classmethod
    def setUpClass(cls):
        cls.db = _SyntheticUpkeepCatalog()
        cls.registry = cls.fixture_registry()
        cls.deck = DeckDefinition("Synthetic quarry witness", [
            DeckEntry(cls.db.leader.name, 1, "commander"), DeckEntry(cls.db.land.name, 30),
        ], [cls.db.leader.name])

    @classmethod
    def fixture_registry(cls, *, withdrawn=None):
        import json

        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from quorune.rules.opponent_upkeep_life_counter import CAPABILITY
        from scripts.update_capability_evidence import build_index

        rules = ["119.3", "122.1", "603.3d", "608.2b", "608.2c"]
        dependencies = ["trigger.event.scheduled_player_result", "life.change.effect",
                        "target.revalidate_resolution", "counter.producer.fixed_effect"]
        runtime_test = cls.test_synthetic_upkeep_resolution_and_replay_with_and_without_target.__name__
        withdrawal_test = cls.test_synthetic_upkeep_fails_closed_with_target_dependency_withdrawn.__name__
        mutation_test = OpponentUpkeepLifeCounterBindingTests.test_synthetic_upkeep_opponent_condition_mutation_is_killed.__name__
        qualified_runtime = f"tests.test_opponent_upkeep_creature_tap.{cls.__name__}"
        qualified_binding = "tests.test_opponent_upkeep_creature_tap.OpponentUpkeepLifeCounterBindingTests"
        required = ["positive", "negative", "interaction", "multiplayer", "replay"]
        row = {
            "id": CAPABILITY, "version": 1, "status": "trusted", "supported_profiles": [PROFILE],
            "official_rules": rules, "dependencies": dependencies, "required_evidence": required,
            "implementation_components": ["quorune.rules.opponent_upkeep_life_counter.upkeep_counter_runtime_dependencies"],
            "positive_tests": [runtime_test], "negative_tests": [runtime_test, withdrawal_test],
            "interaction_tests": [runtime_test], "multiplayer_tests": [runtime_test], "privacy_tests": [],
            "replay_tests": [runtime_test], "blockers": [],
            "dependency_fail_closed_status": "passed", "dependency_fail_closed_rationale": "",
            "implementation_mutation_status": "killed", "implementation_mutation_rationale": "",
            "applicability": {"summary": "Original synthetic upkeep participant proof.",
                              "inputs": [], "outputs": [], "exclusions": []},
        }
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
        if withdrawn is None and any(entry["id"] == CAPABILITY and entry["status"] == "trusted"
                                     for entry in raw["capabilities"]):
            return load_default_capability_registry()
        raw["registry_version"] += 1
        raw["capabilities"] = sorted(
            [entry for entry in raw["capabilities"] if entry["id"] != CAPABILITY] + [row],
            key=lambda entry: entry["id"],
        )
        if withdrawn is not None:
            dependency = next(entry for entry in raw["capabilities"] if entry["id"] == withdrawn)
            dependency.update(status="blocked", blockers=["Original synthetic dependency withdrawal"])
        source = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        declarations = [entry for entry in source["declarations"] if entry["capability_id"] != CAPABILITY]
        cases = [(kind, f"{qualified_runtime}.{runtime_test}") for kind in required]
        cases.extend((
            ("negative", f"{qualified_runtime}.{withdrawal_test}"),
            ("mutation", f"{qualified_binding}.{mutation_test}"),
        ))
        for kind, test_id in cases:
            declarations.append({
                "capability_id": CAPABILITY, "evidence_class": kind, "test_id": test_id,
                "official_rule_ids": rules, "supported_profiles": [PROFILE],
                "applicability_note": "Temporary verified authority scoped to original synthetic fixtures.",
            })
        source["declarations"] = sorted(
            declarations, key=lambda entry: (entry["capability_id"], entry["evidence_class"], entry["test_id"]),
        )
        index = build_index(registry_value=raw, declaration_source=source,
                            discovered_test_ids={entry["test_id"] for entry in declarations})
        registry = CapabilityRegistry(raw)
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        return registry

    def test_synthetic_upkeep_resolution_and_replay_with_and_without_target(self):
        from quorune.rules.evidence import _VALIDATION_REGISTRY

        scope = _VALIDATION_REGISTRY.set({"registry": self.registry})
        try:
            for has_target in (True, False):
                with self.subTest(has_target=has_target):
                    game = self.session(593301 + has_target)
                    source = self.add(game.engine, self.db.source.name)
                    target = (self.add(game.engine, self.db.creature.name, seat="B", ref="upkeep-legal")
                              if has_target else None)
                    other = self.add(game.engine, self.db.creature.name, seat="C", ref="upkeep-unrelated")
                    self.assert_closed(game, source)
                    expected_life = {seat: player.life for seat, player in game.state.players.items()}
                    self.begin(game)
                    self.upkeep(game, "B")
                    self.assertEqual("semantic.target", game.state.pending_decision.kind)
                    self.assertEqual(("pilot:A",), tuple(game.pending_principals()))
                    before = authoritative_state_hash(game.state)
                    command = {"action_id": "choose", "targets": [target.ref] if target else []}
                    self.assertFalse(game.act("pilot:B", command).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    self.assertFalse(game.act("pilot:A", {**command, "targets": [other.ref]}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    result = game.act("pilot:A", command)
                    self.assertTrue(result.ok, result.summary)
                    self.assertIsNone(self.resolve(game))
                    expected_life["B"] -= 2
                    self.assertEqual(expected_life, {seat: player.life for seat, player in game.state.players.items()})
                    self.assertEqual({}, game.state.cards[other.object_id].counters)
                    if target:
                        self.assertEqual({"-1/-1": 1}, game.state.cards[target.object_id].counters)
                    self.replay(game, load=True)
        finally:
            _VALIDATION_REGISTRY.reset(scope)

    def test_synthetic_upkeep_fails_closed_with_target_dependency_withdrawn(self):
        from quorune.rules.opponent_upkeep_life_counter import TEMPLATE

        base = compile_oracle_card(self.db.source, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", base.status, base.material_residuals)
        withdrawn = self.fixture_registry(withdrawn="target.revalidate_resolution")
        denied = compile_oracle_card(self.db.source, capability_registry=withdrawn, capability_profile=PROFILE)
        self.assertNotEqual("exact", denied.status)
        node, = (candidate for candidate in denied.faces[0].nodes if candidate.template_id == TEMPLATE)
        self.assertFalse(node.exact)
        self.assertIn("capability:status:target.revalidate_resolution:blocked",
                      {blocker for residual in denied.material_residuals for blocker in residual.blockers})
