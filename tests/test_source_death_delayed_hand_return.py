"""Native source-death timing and exact owner-hand return."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, DEFAULT_CAPABILITY_REGISTRY, load_default_capability_registry
from quorune.delayed_object_model import (
    SOURCE_DEATH_HAND_CAPABILITY, SOURCE_DEATH_HAND_EVENT, source_death_hand_return_effect,
)
from scripts.build_test_database import build_fixture_database
from scripts.compact_ci_dependencies import read_card_fixture


CARD = "The Scorpion God"


def _build_delayed_death_fixture(cls, folder, support, deck_name, *, other_death_watch=False):
    fixtures = []
    for filename, names in support.items():
        document = read_card_fixture(ROOT / "tests/fixtures" / filename)
        cards = [row for row in document["cards"] if row["name"] in names]
        assert {row["name"] for row in cards} == names, filename
        identities = {row["oracle_id"] for row in cards}
        document["cards"] = cards
        document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in identities]
        selected = folder / filename
        selected.write_text(json.dumps(document), encoding="utf-8", newline="\n")
        fixtures.append(selected)
    if other_death_watch:
        document = read_card_fixture(ROOT / "tests/fixtures/bound-effect-program-cards.json")
        card = next(row for row in document["cards"] if row["name"] == "Generic Bound Body")
        watcher = {**card, "oracle_id": "00000000-0000-4000-8000-000000011752",
                   "name": "Backfield Elegist", "keywords": [],
                   "oracle_text": "When another nontoken creature you control dies, return that card to its owner’s hand at the beginning of the next end step."}
        fixture = folder / "other-death-watch.json"
        fixture.write_text(json.dumps({**document, "cards": [watcher], "rulings": []}), encoding="utf-8")
        fixtures.append(fixture)
    database = folder / "source-death-delayed-hand-return.sqlite3"
    build_fixture_database(fixtures, database)
    cls.db = CardDatabase(database)
    cls.registry = load_default_capability_registry()
    cls.deck = DeckDefinition(deck_name, [
        DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
    ], ["Generic Bound Commander"])


class SourceDeathDelayedHandReturnTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "activated-self-transform-cards.json": {"Act of Treason"},
            "activation-restriction-material-cards.json": {"Swamp"},
            "activation-result-views-cards.json": {"Llanowar Elves"},
            "bound-effect-program-cards.json": {"Generic Bound Commander", "Generic Bound Plains", "Murder"},
            "counter-qualified-zone-cards.json": {CARD},
            "fixed-public-zone-move-cards.json": {"Tormod's Crypt"},
        }
        _build_delayed_death_fixture(cls, folder, support, "Source death delayed hand return")

    def _advance(self, game, condition):
        for _ in range(150):
            if condition(game.state):
                return
            game.engine.pump()
            pending = game.state.pending_decision
            self.assertIsNotNone(pending)
            if pending.kind == "priority":
                command = {"action_id": "pass"}
            elif pending.kind == "combat.attackers":
                command = {"action_id": "attack", "attackers": {}}
            elif pending.kind == "combat.blockers":
                command = {"action_id": "block", "blocks": {}}
            else:
                self.fail(f"Unexpected step decision {pending.kind}")
            result = game.act(game.pending_principals()[0], command)
            self.assertTrue(result.ok, result.summary)
        self.fail("The required step did not begin")

    def _activate(self, game, source, target):
        self.priority(game, "A")
        offers = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = (row for row in offers if row["id"].startswith(f"activate:{source.ref}:"))
        result = game.act("pilot:A", {"action_id": action["id"], "targets": [target], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)

    def test_original_whole_binding_and_removed_authority_fail_closed(self):
        def compile_with(registry):
            return compile_oracle_card(self.db.lookup(CARD), capability_registry=registry,
                                       capability_profile="commander_review")

        ir = compile_with(self.registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual(3, len(ir.faces[0].nodes))
        node, = (row for row in ir.faces[0].nodes if SOURCE_DEATH_HAND_CAPABILITY in row.capability_dependencies)
        self.assertEqual(SOURCE_DEATH_HAND_EVENT, node.event)
        self.assertEqual((source_death_hand_return_effect(),), node.effects)
        with patch("quorune.compiler.source_self_effect_templates.source_death_hand_return_template", return_value=None):
            self.assertNotEqual("exact", compile_with(self.registry).status)
        raw = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        declaration = next(row for row in raw["capabilities"] if row["id"] == SOURCE_DEATH_HAND_CAPABILITY)
        declaration.update(status="blocked", blockers=["Withdraw the exact delayed owner-hand result"])
        denied = compile_with(CapabilityRegistry(raw))
        self.assertNotEqual("exact", denied.status)
        self.assertTrue(any(SOURCE_DEATH_HAND_CAPABILITY in value
                            for residual in denied.material_residuals for value in residual.blockers))

    def test_original_counter_draw_and_borrowed_source_return_to_owner_replay(self):
        game = self.session(60307054)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, CARD, seat="B")
        creature = self.add(game.engine, "Llanowar Elves", seat="B")
        gain = self.add(game.engine, "Act of Treason", zone="hand")
        murder = self.add(game.engine, "Murder", zone="hand")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 7, "R": 3, "B": 4})
        private = game.state.cards[game.state.players["B"].zones["hand"][0]].ref
        self.checkpoint(game)
        self.cast(game, "A", gain, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.cards[source.object_id].controller)
        hand = len(game.state.players["A"].zones["hand"])
        paid = sum(game.state.players["A"].mana_pool.values())
        self._activate(game, source, creature.ref)
        self.assertEqual(paid - 3, sum(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[creature.object_id].zone)
        self.assertEqual(hand + 1, len(game.state.players["A"].zones["hand"]))
        self.cast(game, "A", murder, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        delayed, = game.state.delayed_triggers
        self.assertEqual("A", delayed.controller)
        game = self.replay(game, load=True)
        self._advance(game, lambda state: state.phase == "ending" and state.step == "end_step")
        self.assertIsNone(self.resolve(game))
        self.assertIn(source.object_id, game.state.players["B"].zones["hand"])
        self.assertNotIn(source.object_id, game.state.players["A"].zones["hand"])
        self.assertNotIn(private, json.dumps(game.packet("pilot:A", full=True)))
        self.replay(game, load=True)

    def test_death_inside_end_step_defers_once_and_stale_arrival_stays_exiled(self):
        for exile in (False, True):
            with self.subTest(exile=exile):
                game = self.session(60307062 + exile)
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, CARD)
                murder = self.add(game.engine, "Murder", seat="B", zone="hand")
                for index in range(3):
                    self.add(game.engine, "Swamp", seat="B", ref=f"late-swamp-{index}")
                crypt = self.add(game.engine, "Tormod's Crypt") if exile else None
                scenario.prepare_checkpoint(self, game)
                self._advance(game, lambda state: state.phase == "ending" and state.step == "end_step")
                turn = game.state.turn_sequence
                self.cast(game, "B", murder, [source.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(turn, game.state.turn_sequence)
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                self.assertEqual(1, len(game.state.delayed_triggers))
                if crypt is not None:
                    self._activate(game, crypt, "A")
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("exile", game.state.cards[source.object_id].zone)
                game = self.replay(game, load=True)
                self._advance(game, lambda state: state.turn_sequence > turn
                              and state.phase == "ending" and state.step == "end_step")
                self.assertIsNone(self.resolve(game))
                self.assertEqual("exile" if exile else "hand", game.state.cards[source.object_id].zone)
                settled, = game.state.delayed_triggers
                self.assertTrue(settled.once)
                self.assertFalse(settled.active)
                self.replay(game, load=True)


class ControlledDeathDelayedReturnTests(InheritedNativeFixture, unittest.TestCase):
    original = "Avacyn, Angel of Horror"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "counter-qualified-zone-cards.json": {cls.original, "Day of Judgment"},
            "bound-effect-program-cards.json": {"Generic Bound Commander", "Generic Bound Plains", "Generic Bound Body"},
            "additional-token-definition-cards.json": {"Raise the Alarm"},
            "discarded-card-play-cards.json": {"Cremate"},
            "conditional-exile-cards.json": {"Pull from Eternity"},
        }
        _build_delayed_death_fixture(cls, folder, support, "Controlled death delayed return", other_death_watch=True)

    def order_deaths(self, game, source, expected):
        decision = game.state.pending_decision
        self.assertEqual("trigger.order", decision.kind)
        self.assertEqual(["B"], decision.actors)
        group, = [g for batch in game.state.pending_trigger_batches for g in batch.groups if g.controller == "B"]
        items = tuple(group.items)
        self.assertEqual(expected, len(items))
        self.assertTrue(all(item.source_object_id == source.object_id for item in items))
        result = game.act("pilot:B", {"action_id": "order", "triggers": [item.ref for item in items]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(expected, len(game.state.stack))
        self.assertTrue(all(not item.targets for item in game.state.stack))
        return tuple(game.state.stack)

    def test_exact_source_or_controlled_death_grammar_and_missing_owner(self):
        from dataclasses import replace
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
        from quorune.delayed_object_model import (
            CONTROLLED_DEATH_DELAYED_RETURN_CAPABILITY, controlled_death_delayed_return_effect,
        )
        from quorune.semantics import SemanticRegistry
        from test_qualified_zone_event_queries import query_record

        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        record = self.db.lookup(self.original)
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = [row for row in ir.faces[0].nodes if row.event == "permanent.graveyard"]
        self.assertEqual((controlled_death_delayed_return_effect(),), node.effects)
        self.assertIsNone(node.target_schema)
        card = compile_best_available_card_program(self.db, record, semantic_registry=SemanticRegistry(), **options)
        bound = bind_card_program_runtime(card, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        program, = [ability for ability in card.abilities if ability.event == "permanent.graveyard"]
        deps = tuple(cap for cap in program.capability_dependencies if cap != CONTROLLED_DEATH_DELAYED_RETURN_CAPABILITY)
        closure = self.registry.closure(deps, profile="commander_review").to_dict()
        unbound = replace(program, capability_dependencies=deps, capability_closure=closure)
        denied = bind_semantic_program_runtime(unbound, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(denied["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + CONTROLLED_DEATH_DELAYED_RETURN_CAPABILITY, denied["blockers"])

        template = ("Whenever this creature or another nontoken creature you control dies, "
                    "return that card to the battlefield under your control at the beginning of the next end step.")
        neutral = query_record(template)
        self.assertEqual("exact", compile_oracle_card(neutral, **options).status)
        for old, neighbor in (
            ("nontoken", "token"),
            ("you control", "an opponent controls"),
            ("that card", "target creature card"),
            ("under your control", "under its owner’s control"),
            ("the next end step", "your next upkeep"),
        ):
            with self.subTest(neighbor=neighbor):
                mutated = replace(neutral, oracle_text=template.replace(old, neighbor))
                self.assertNotEqual("exact", compile_oracle_card(mutated, **options).status)
        with patch("quorune.compiler.delayed_object_templates.controlled_death_delayed_return_node", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_actual_avacyn_simultaneous_deaths_preserve_observer_and_graveyard_incarnations(self):
        from quorune.rules.source_death_delayed_hand_return import CONTROLLED_DEATH_OBSERVER

        game = self.session(603070801)
        game.state.config.semantic_policy = "trusted_only"
        host = game.engine
        source = self.add(host, self.original)
        borrowed = self.add(host, "Generic Bound Body", ref="death-borrowed")
        stale = self.add(host, "Generic Bound Body", seat="B", ref="death-stale")
        opposing = self.add(host, "Generic Bound Body", seat="C", ref="death-opponent")
        unrelated = self.add(host, "Generic Bound Body", seat="B", zone="graveyard", ref="death-unrelated")
        host.change_control(source.object_id, "B", reason="fixture")
        host.change_control(borrowed.object_id, "B", reason="fixture")
        wipe = self.add(host, "Day of Judgment", zone="hand")
        tokens_spell = self.add(host, "Raise the Alarm", seat="B", zone="hand")
        exile = self.add(host, "Cremate", zone="hand")
        restore_grave = self.add(host, "Pull from Eternity", zone="hand")
        for card in (source, wipe, tokens_spell, exile, restore_grave):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 2, "W": 3, "B": 1})
        game.state.players["B"].mana_pool.update({"C": 1, "W": 1})
        self.checkpoint(game)

        self.cast_for(game, "B", tokens_spell)
        self.resolve_top(game)
        tokens = {card.object_id for card in game.state.cards.values()
                  if card.is_token and card.zone == "battlefield" and card.controller == "B"}
        self.assertEqual(2, len(tokens))
        self.cast_for(game, "A", wipe, reserve={"B": 1, "W": 1})
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[opposing.object_id].zone)
        self.assertFalse(any(game.state.cards[obj].zone == "battlefield" for obj in tokens if obj in game.state.cards))
        stale_incarnation = game.state.cards[stale.object_id].logical_object_id

        game = self.replay(game, load=True)
        deaths = self.order_deaths(game, source, 3)
        self.assertEqual({source.ref, borrowed.ref, stale.ref}, {item.context["card"] for item in deaths})
        self.assertTrue(all(item.context[CONTROLLED_DEATH_OBSERVER] == "B" for item in deaths))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(3, len(game.state.delayed_triggers))
        self.assertTrue(all(row.controller == "B" and row.once and row.active for row in game.state.delayed_triggers))
        self.assertEqual({source.object_id, borrowed.object_id, stale.object_id},
                         {row.referred_object_ids[0] for row in game.state.delayed_triggers})
        self.cast_for(game, "A", exile, [stale.ref], reserve={"W": 1})
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[stale.object_id].zone)
        self.cast_for(game, "A", restore_grave, [stale.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[stale.object_id].zone)
        self.assertNotEqual(stale_incarnation, game.state.cards[stale.object_id].logical_object_id)

        game = self.replay(game, load=True)
        self.until(game, lambda current: current.state.phase == "ending" and current.state.step == "end_step")
        self.order_deaths(game, source, 3)
        self.assertIsNone(self.resolve(game))
        for returned in (source, borrowed):
            live = game.state.cards[returned.object_id]
            self.assertEqual(("battlefield", "A", "B"), (live.zone, live.owner, live.controller))
        for missed in (stale, opposing, unrelated):
            self.assertEqual("graveyard", game.state.cards[missed.object_id].zone)
        self.assertTrue(all(not row.active for row in game.state.delayed_triggers))
        self.replay(game, load=True)


    def test_other_controlled_death_returns_original_physical_card_to_its_owner(self):
        from quorune.rules.source_death_delayed_hand_return import OTHER_DEATH_HAND_OBSERVER

        game = self.session(311751)
        game.state.config.semantic_policy = "trusted_only"
        host = game.engine
        source = self.add(host, "Backfield Elegist")
        borrowed = self.add(host, "Generic Bound Body", ref="elegist-borrowed")
        stale = self.add(host, "Generic Bound Body", seat="B", ref="elegist-stale")
        opponent = self.add(host, "Generic Bound Body", seat="C", ref="elegist-opponent")
        host.change_control(source.object_id, "B", reason="fixture")
        host.change_control(borrowed.object_id, "B", reason="fixture")
        wipe = self.add(host, "Day of Judgment", zone="hand")
        token_spell = self.add(host, "Raise the Alarm", seat="B", zone="hand")
        exile = self.add(host, "Cremate", zone="hand")
        restore = self.add(host, "Pull from Eternity", zone="hand")
        for card in (source, wipe, token_spell, exile, restore):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 2, "W": 3, "B": 1})
        game.state.players["B"].mana_pool.update({"C": 1, "W": 1})
        self.checkpoint(game)
        self.cast_for(game, "B", token_spell)
        self.resolve_top(game)
        self.assertEqual(2, sum(card.is_token and card.zone == "battlefield" and card.controller == "B"
                                for card in game.state.cards.values()))
        self.cast_for(game, "A", wipe, reserve={"B": 1, "W": 1})
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        deaths = self.order_deaths(game, source, 2)
        self.assertEqual({borrowed.ref, stale.ref}, {item.context["card"] for item in deaths})
        self.assertTrue(all(item.context[OTHER_DEATH_HAND_OBSERVER] == "B" for item in deaths))
        self.assertIsNone(self.resolve(game))
        self.assertEqual({borrowed.object_id, stale.object_id},
                         {row.referred_object_ids[0] for row in game.state.delayed_triggers})
        self.assertTrue(all(row.controller == "B" and row.once and row.active for row in game.state.delayed_triggers))
        original = game.state.cards[stale.object_id].logical_object_id
        self.cast_for(game, "A", exile, [stale.ref], reserve={"W": 1})
        self.resolve_top(game)
        self.cast_for(game, "A", restore, [stale.ref])
        self.resolve_top(game)
        self.assertNotEqual(original, game.state.cards[stale.object_id].logical_object_id)
        game = self.replay(game, load=True)
        self.until(game, lambda current: (current.state.phase, current.state.step) == ("ending", "end_step"))
        self.order_deaths(game, source, 2)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("hand", "A"), (game.state.cards[borrowed.object_id].zone, game.state.cards[borrowed.object_id].owner))
        for missed in (source, stale, opponent):
            self.assertEqual("graveyard", game.state.cards[missed.object_id].zone)
        self.replay(game, load=True)

    def test_other_controlled_death_requires_its_owner_hand_authority_and_scope(self):
        from dataclasses import replace
        from quorune.rules.source_death_delayed_hand_return import OTHER_DEATH_HAND_CAPABILITY

        row = self.db.lookup("Backfield Elegist")
        def compile_with(record, registry=self.registry):
            return compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")

        compiled = compile_with(row)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        granted, = [node for node in compiled.faces[0].nodes if OTHER_DEATH_HAND_CAPABILITY in node.capability_dependencies]
        self.assertIsNone(granted.target_schema)
        self.assertEqual((source_death_hand_return_effect(),), granted.effects)
        payload = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        declaration = next(item for item in payload["capabilities"] if item["id"] == OTHER_DEATH_HAND_CAPABILITY)
        declaration.update(status="blocked", blockers=["Independent owner hand return withdrawn"])
        denied = compile_with(row, CapabilityRegistry(payload))
        self.assertNotEqual("exact", denied.status)
        for original, replacement in (("nontoken", "token"), ("you control", "an opponent controls"),
                                      ("that card", "target creature card"), ("the next end step", "your next upkeep")):
            rejected = replace(row, oracle_text=row.oracle_text.replace(original, replacement))
            self.assertNotEqual("exact", compile_with(rejected).status)
        with patch("quorune.compiler.delayed_object_templates.controlled_death_delayed_return_node", return_value=None):
            self.assertNotEqual("exact", compile_with(row).status)
class MulticoloredDeathOwnerHandTests(InheritedNativeFixture, unittest.TestCase):
    OBSERVER = 'Meadow Ferrykeeper'
    MULTI = 'Oakshore Courier'
    MONO = 'Whitefield Courier'
    DOOM = 'Unmoor the Ferry'
    BORROW = 'Passage on Loan'
    RESTORE = 'Rejoin the Landing'
    TEXT = ('Whenever another multicolored creature you control dies, '
            "return it to its owner’s hand at the beginning of the next end step.")
    _advance = SourceDeathDelayedHandReturnTests._advance

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / 'tests/fixtures/bound-effect-program-cards.json').read_bytes())

        def row(index, name, kind, text, *, colors=('W',)):
            creature = kind.startswith('Creature')
            return {**base['cards'][0], 'oracle_id': f'00000000-0000-4000-8000-{994272 + index:012d}',
                    'name': name, 'type_line': kind, 'oracle_text': text, 'mana_cost':'{W}{G}' if len(colors) == 2 else '{W}',
                    'cmc': len(colors), 'colors': list(colors), 'color_identity': list(colors),
                    'power':'2' if creature else None, 'toughness':'3' if creature else None, 'keywords':[]}

        cards = [row(0, cls.OBSERVER, 'Creature — Scout', cls.TEXT, colors=('W','G')),
                 row(1, cls.MULTI, 'Creature — Scout', '', colors=('W','G')),
                 row(2, cls.MONO, 'Creature — Scout', ''), row(3, cls.DOOM, 'Instant', 'Destroy target creature.'),
                 row(4, cls.BORROW, 'Instant', 'Gain control of target creature until end of turn.'),
                 row(5, cls.RESTORE, 'Instant', 'Return target creature card from your graveyard to the battlefield.')]
        fixture = folder / 'original-multicolor-death.json'
        fixture.write_text(json.dumps({**base, 'cards':[*base['cards'][:2], *cards], 'rulings':[]}), encoding='utf-8')
        path = folder / 'original-multicolor-death.sqlite3'
        build_fixture_database([fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = 'Generic Bound Commander'
        cls.deck = DeckDefinition('Original multicolor death owner-hand delay',
                                  [DeckEntry(commander,1,'commander'), DeckEntry('Generic Bound Plains',30)], [commander])

    def _scope(self):
        from quorune.rules.source_death_delayed_hand_return import MULTICOLOR_DEATH_HAND_CAPABILITY

        row = self.db.lookup(self.OBSERVER, fuzzy=False)
        options = {'capability_registry': self.registry, 'capability_profile':'commander_review'}
        ir = compile_oracle_card(row, **options)
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual((source_death_hand_return_effect(),), node.effects)
        self.assertIn(MULTICOLOR_DEATH_HAND_CAPABILITY, node.capability_dependencies)
        self.assertEqual({'field':'colors','op':'count_gte','value':2}, node.event_condition['all'][2])
        for variant in (self.TEXT.replace('another multicolored', 'a multicolored'),
                        self.TEXT.replace('you control', 'an opponent controls'),
                        self.TEXT.replace('its owner’s hand', 'your hand')):
            with self.subTest(variant=variant):
                result = compile_oracle_card(replace(row, oracle_text=variant), **options)
                self.assertFalse(any(MULTICOLOR_DEATH_HAND_CAPABILITY in n.capability_dependencies
                                     for face in result.faces for n in face.nodes))
        raw = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        raw['capabilities'] = [entry for entry in raw['capabilities'] if entry['id'] != MULTICOLOR_DEATH_HAND_CAPABILITY]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        result = compile_oracle_card(row, **(options | {'capability_registry':withheld}))
        self.assertNotEqual('exact', result.status)

    def test_multicolor_scope_and_distinct_existing_owner_hand_wire(self):
        self._scope()

    def test_mutating_the_original_death_parser_is_killed(self):
        with patch('_quorune_rules_native.delayed_death_node_text', return_value=None):
            with self.assertRaises(AssertionError):
                self._scope()

    def _death_case(self, case):
        game = self.session(934272)
        observer = self.add(game.engine, self.OBSERVER, ref='multicolor-death-observer')
        borrowed = self.add(game.engine, self.MULTI, seat='B', ref='multicolor-original-casualty')
        mono = self.add(game.engine, self.MONO, ref='multicolor-mono-control')
        borrow = self.add(game.engine, self.BORROW, zone='hand')
        kill = self.add(game.engine, self.DOOM, zone='hand', ref='multicolor-first-removal')
        again = self.add(game.engine, self.DOOM, zone='hand', ref='multicolor-second-removal')
        restore = self.add(game.engine, self.RESTORE, seat='B', zone='hand')
        token = None
        if case == 'token':
            token_ref, = game.engine.create_token('A', name='Meadow Float',
                characteristics={'type_line':'Token Creature — Scout','colors':['G','W'],'power':'1','toughness':'2'})
            token = next(card for card in game.state.cards.values() if card.ref == token_ref)
        for card in (observer, kill, borrow, restore):
            self.assert_closed(game, card)
        self.prepare(game, mana={'W':5})
        game.state.players['B'].mana_pool['W'] = 2
        self.checkpoint(game)
        if case in {'borrowed','stale'}:
            self.cast(game, 'A', borrow, [borrowed.ref])
            self.assertIsNone(self.resolve(game))
            self.assertEqual('A', game.state.cards[borrowed.object_id].controller)
        subject = observer if case == 'self' else mono if case == 'mono' else token if case == 'token' else borrowed
        self.cast(game, 'A', kill, [subject.ref])
        self.assertIsNone(self.resolve(game))
        qualified = case in {'borrowed','stale','token'}
        self.assertEqual(int(qualified), len(game.state.delayed_triggers))
        if case == 'stale':
            original = game.state.cards[borrowed.object_id].logical_object_id
            self.cast(game, 'B', restore, [borrowed.ref])
            self.assertIsNone(self.resolve(game))
            current = game.state.cards[borrowed.object_id]
            self.assertEqual(('battlefield','B'), (current.zone,current.controller))
            self.cast(game, 'A', again, [current.ref])
            self.assertIsNone(self.resolve(game))
            self.assertEqual('graveyard', game.state.cards[borrowed.object_id].zone)
            self.assertNotEqual(original, game.state.cards[borrowed.object_id].logical_object_id)
            self.assertEqual(1, len(game.state.delayed_triggers))
        game = self.replay(game, load=True)
        self._advance(game, lambda state: state.phase == 'ending' and state.step == 'end_step')
        self.assertIsNone(self.resolve(game))
        if case == 'borrowed':
            self.assertIn(borrowed.object_id, game.state.players['B'].zones['hand'])
            self.assertNotIn(borrowed.object_id, game.state.players['A'].zones['hand'])
        elif case == 'token':
            self.assertFalse(any(token.object_id in player.zones['hand'] for player in game.state.players.values()))
        else:
            self.assertEqual('graveyard', game.state.cards[subject.object_id].zone)
        self.replay(game, load=True)

    def test_borrowed_multicolor_death_owner_replay_and_negative_controls(self):
        for case in ('borrowed','stale','mono','foreign','self','token'):
            with self.subTest(case=case):
                self._death_case(case)
