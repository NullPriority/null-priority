"""CR 603.6c observes actual owned card arrivals across their original zones."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.optional_counter_capability_shapes import OWNED_GRAVEYARD_QUEST_COUNTER_CAPABILITY as CAPABILITY
from quorune.rules.opposing_owner_entry_life import OPPOSING_GRAVEYARD_LIFE_CAPABILITY, QUEST_SOURCE_OBSERVATION
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


NAME = "Quest for Ancient Secrets"
PROFILE = "commander_review"
FIXTURES = ROOT / "tests/fixtures"
BLOODCHIEF = "Bloodchief Ascension"


class OpposingGraveyardQuestLifeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "opposing-graveyard-quest.sqlite3"
        build_fixture_database([
            FIXTURES / "controller-graveyard-arrival-optional-quest-counter-cards.json",
            FIXTURES / "graveyard-exile-replacement-cards.json",
            FIXTURES / "additional-conditional-modifier-cards.json",
            FIXTURES / "activated-self-transform-cards.json",
            FIXTURES / "attachment-death-transform-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Opposing graveyard arrivals", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def test_bloodchief_exact_optional_life_and_end_step_quest_abilities(self):
        options = {"capability_registry": self.registry, "capability_profile": PROFILE}
        record = self.db.lookup(BLOODCHIEF, fuzzy=False)
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        face, = ir.faces
        end_step, graveyard = face.nodes
        self.assertEqual(("step.begin", "card.enter_graveyard"), (end_step.event, graveyard.event))
        self.assertEqual("offer_optional_counter_placement", end_step.effects[0]["op"])
        self.assertEqual(("lose_life", "life"), tuple(part["op"] for part in graveyard.effects[0]["effects"]))
        self.assertIsNone(graveyard.target_schema)
        for builtins in (False, True):
            program = compile_best_available_card_program(
                self.db, record, semantic_registry=SemanticRegistry(include_builtin_packs=builtins), **options,
            )
            bound = bind_card_program_runtime(program, capability_registry=self.registry, profile=PROFILE)
            self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        for text in (
            record.oracle_text.replace("that player lose", "target player loses"),
            record.oracle_text.replace("three or more", "three"),
            record.oracle_text.replace("three or more quest", "three or more charge"),
            record.oracle_text.replace("an opponent's graveyard", "your graveyard"),
            record.oracle_text.replace("from anywhere", "from the battlefield"),
        ):
            with self.subTest(text=text):
                self.assertTrue(compile_oracle_card(replace(record, oracle_text=text), **options).material_residuals)

        _result, semantics = register_card(self.db, self.registry, BLOODCHIEF)
        trigger, = [row for row in semantics.programs_for_oracle(record.oracle_id) if row.event == "card.enter_graveyard"]
        deps = [cap for cap in trigger.capability_dependencies if cap != OPPOSING_GRAVEYARD_LIFE_CAPABILITY]
        changed = replace(trigger, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(bound["strict"], bound)
        self.assertIn("capability:undeclared_runtime_dependency:" + OPPOSING_GRAVEYARD_LIFE_CAPABILITY,
                      bound["blockers"])
        with patch("quorune.compiler.optional_effect_templates.optional_opposing_graveyard_life_result", return_value=None):
            missing = compile_oracle_card(record, **options)
        self.assertEqual([graveyard.text], [residual.text for residual in missing.material_residuals])

    def choose(self, game, choice):
        pending = game.state.pending_decision
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, list(pending.actors)))
        before = authoritative_state_hash(game.state)
        journal_size = len(game.commands)
        for seat, value in (("B", choice), ("A", "invent")):
            result = game.act("pilot:" + seat, {"action_id": "choose", "choice": value})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertEqual(journal_size, len(game.commands))
        result = game.act("pilot:A", {"action_id": "choose", "choice": choice})
        self.assertTrue(result.ok, result.summary)

    def source(self, game):
        card = self.add(game.engine, BLOODCHIEF)
        card.counters["quest"] = 3
        self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        return card

    def test_bloodchief_counts_each_arrival_and_uses_the_owner_after_source_departure(self):
        game = self.session(577_012_001)
        source = self.source(game)
        creature = self.add(game.engine, "Grizzly Bears", seat="C")
        steal = self.add(game.engine, "Act of Treason", zone="hand")
        kill = self.add(game.engine, "Murder", zone="hand")
        disenchant = self.add(game.engine, "Disenchant", zone="hand")
        mill = self.add(game.engine, "Thought Scour", seat="B", zone="hand")
        game.state.players["B"].mana_pool["U"] = 1
        self.prepare(game, mana={"C": 9, "B": 2, "R": 1, "W": 2})
        self.checkpoint(game)

        self.cast_for(game, "A", steal, [creature.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.cards[creature.object_id].controller)
        self.cast_for(game, "A", kill, [creature.ref])
        self.resolve_top(game)
        self.assertIn(creature.object_id, game.state.players["C"].zones["graveyard"])
        self.assertEqual("C", game.state.stack[-1].context["owner"])
        self.assertEqual("A", game.state.stack[-1].context["previous_controller"])
        lives = {seat: player.life for seat, player in game.state.players.items()}
        self.resolve(game)
        self.choose(game, "decline")
        self.assertEqual(lives, {seat: player.life for seat, player in game.state.players.items()})

        self.cast_for(game, "B", mill, ["C"])
        pending = self.resolve(game)
        self.assertEqual(("trigger.order", ["A"]), (pending.kind, list(pending.actors)))
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        refs = [row["id"] for row in ctx["triggers"]]
        self.assertEqual(3, len(refs))
        ordered = game.act("pilot:A", {"action_id": "order", "triggers": refs})
        self.assertTrue(ordered.ok, ordered.summary)
        self.assertCountEqual([("library", "C"), ("library", "C"), ("stack", "B")],
                              [(item.context["from"], item.context["owner"]) for item in game.state.stack])
        self.cast_for(game, "A", disenchant, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual([3, 3, 3], [item.context[QUEST_SOURCE_OBSERVATION]["departure_count"]
                                     for item in game.state.stack])
        for index in range(3):
            item = game.state.stack[-1]
            owner = item.context["owner"]
            self.resolve(game)
            if not index:
                game = self.replay(game, load=True)
            self.choose(game, "apply")
            lives[owner] -= 2
            lives["A"] += 2
            self.assertEqual(lives, {seat: player.life for seat, player in game.state.players.items()})
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_bloodchief_rechecks_live_counters_before_the_existing_end_step_choice(self):
        game = self.session(577_012_002)
        source = self.source(game)
        first = self.add(game.engine, "Grizzly Bears", seat="B", ref="qualifying-creature")
        second = self.add(game.engine, "Grizzly Bears", seat="C", ref="below-threshold-creature")
        hexmage = self.add(game.engine, "Vampire Hexmage")
        kill = self.add(game.engine, "Murder", zone="hand")
        shock = self.add(game.engine, "Shock", zone="hand", ref="low-threshold-shock")
        face = self.add(game.engine, "Shock", zone="hand", ref="end-step-shock")
        self.prepare(game, mana={"C": 3, "B": 3, "R": 4})
        self.checkpoint(game)

        self.cast_for(game, "A", kill, [first.ref], reserve={"R": 2})
        self.resolve_top(game)
        self.assertEqual(1, len(game.state.stack))
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation, = [row for row in actions if row["id"].startswith("activate:" + hexmage.ref + ":")]
        result = game.act("pilot:A", {"action_id": activation["id"], "targets": [source.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        self.assertEqual(0, game.state.cards[source.object_id].counters.get("quest", 0))
        self.assertIsNone(self.resolve(game))
        self.assertEqual((40, 40), tuple(game.state.players[seat].life for seat in "AB"))

        self.cast_for(game, "A", shock, [second.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[second.object_id].zone)
        self.assertFalse(game.state.stack)
        self.cast_for(game, "A", face, ["D"])
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda current: current.state.step == "end_step" and bool(current.state.stack))
        ControllerGraveyardArrivalQuestCounterTests.counter_choice(self, game, "put")
        self.assertEqual(1, game.state.cards[source.object_id].counters["quest"])
        self.replay(game, load=True)

    def test_bloodchief_does_not_look_back_at_simultaneous_source_death(self):
        game = self.session(577_012_003)
        source = self.source(game)
        victims = [self.add(game.engine, "Grizzly Bears", seat=seat, ref=f"swept-{seat}") for seat in "BC"]
        sweep = self.add(game.engine, "Planar Cleansing", zone="hand")
        self.assert_closed(game, sweep)
        self.prepare(game, mana={"C": 3, "W": 3})
        self.checkpoint(game)
        self.cast_for(game, "A", sweep)
        self.assertIsNone(self.resolve(game))
        for card in (source, *victims):
            self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        self.assertFalse(game.state.stack)
        self.assertFalse(game.state.pending_trigger_batches)
        self.assertEqual((40, 40, 40, 40), tuple(game.state.players[seat].life for seat in "ABCD"))
        self.replay(game, load=True)


class ControllerGraveyardArrivalQuestCounterTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((FIXTURES / "bound-effect-program-cards.json").read_bytes())
        base["cards"] = [row for row in base["cards"] if row["name"] == "Generic Bound Plains"]
        base["rulings"] = []
        basic = folder / "base.json"
        basic.write_text(json.dumps(base), encoding="utf-8")
        path = folder / "owned-graveyard-quest.sqlite3"
        build_fixture_database([basic, FIXTURES / "controller-graveyard-arrival-optional-quest-counter-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Owned graveyard arrival", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def programs(self):
        record = self.db.lookup(NAME, fuzzy=False)
        result, semantics = register_card(self.db, self.registry, NAME)
        self.assertTrue(result["strict_capability_ready"], result["blockers"])
        return record, {program.event: program for program in semantics.programs_for_oracle(record.oracle_id)}

    def test_complete_original_keeps_anywhere_counter_and_paid_recycling(self):
        record, programs = self.programs()
        self.assertEqual({"card.enter_graveyard", "activate"}, set(programs))
        trigger = programs["card.enter_graveyard"]
        self.assertIn(CAPABILITY, trigger.capability_dependencies)
        self.assertIsNone(trigger.target_schema)
        wrapper, = trigger.effects
        self.assertEqual("offer_optional_counter_placement", wrapper["op"])
        effect = wrapper["effect"]
        self.assertEqual(("$source.zone_object", "quest", 1), (effect["card"], effect["counter"], effect["amount"]))
        self.assertIn("zone.shuffle.whole_graveyard", programs["activate"].capability_dependencies)
        for text in (
            record.oracle_text.replace("your graveyard", "an opponent's graveyard", 1),
            record.oracle_text.replace("a quest counter", "a charge counter", 1),
            record.oracle_text.replace("a card is put", "a creature card is put", 1),
        ):
            with self.subTest(text=text):
                ir = compile_oracle_card(replace(record, oracle_text=text), capability_registry=self.registry,
                                        capability_profile=PROFILE)
                self.assertFalse(any(CAPABILITY in node.capability_dependencies
                                     for face in ir.faces for node in face.nodes))

        unsupported = compile_oracle_card(
            replace(record, oracle_text=record.oracle_text + " Invent an unsupported instruction."),
            capability_registry=self.registry, capability_profile=PROFILE,
        )
        self.assertNotEqual("exact", unsupported.status)
        self.assertTrue(any(CAPABILITY in node.capability_dependencies
                            for face in unsupported.faces for node in face.nodes))

    def test_raw_quest_choice_rejects_wrong_owner_counter_and_missing_authority(self):
        _, programs = self.programs()
        trigger = programs["card.enter_graveyard"]
        wrapper, = trigger.effects
        conditions = trigger.event_condition["all"]
        for changed in (
            replace(trigger, event_condition={"all": [{**conditions[0], "value": 0}, conditions[1]]}),
            replace(trigger, event_condition={"all": [conditions[0], {**conditions[1], "op": "ne"}]}),
            replace(trigger, effects=({**wrapper, "effect": {**wrapper["effect"], "amount": 2}},)),
            replace(trigger, effects=({**wrapper, "player": "$context.owner"},)),
        ):
            bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(bound["strict"], bound)
        deps = [cap for cap in trigger.capability_dependencies if cap != CAPABILITY]
        changed = replace(trigger, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(bound["strict"], bound)
        self.assertIn("capability:undeclared_runtime_dependency:" + CAPABILITY, bound["blockers"])

    def counter_choice(self, game, choice):
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, list(pending.actors)))
        command = {"action_id": "choose", "choice": choice}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)

    def test_actual_own_spell_arrival_offers_original_source_put_or_decline(self):
        game = self.session(603604011)
        quest = self.add(game.engine, NAME)
        quest.counters["quest"] = 4
        spell = self.add(game.engine, "Lightning Bolt", zone="hand")
        self.assert_closed(game, quest)
        self.prepare(game, mana={"R": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", spell, ["D"])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertEqual(37, game.state.players["D"].life)
        game = self.replay(game, load=True)
        self.counter_choice(game, "put")
        self.assertEqual(5, game.state.cards[quest.object_id].counters["quest"])
        self.replay(game, load=True)

    def test_actual_mill_offers_each_card_then_paid_recycling_shuffles_only_the_target(self):
        game = self.session(603604012)
        quest = self.add(game.engine, NAME)
        quest.counters["quest"] = 3
        mill = self.add(game.engine, "Thought Scour", seat="B", zone="hand")
        public = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="quest-public-card")
        private = self.add(game.engine, "Counterspell", seat="C", zone="hand", ref="quest-private-card")
        self.assert_closed(game, quest)
        self.prepare(game, actor="B", active="B", mana={"U": 1})
        self.checkpoint(game)
        self.cast_for(game, "B", mill, ["A"])
        pending = self.resolve(game)
        self.assertEqual(("trigger.order", ["A"]), (pending.kind, list(pending.actors)))
        private_view = game.packet("pilot:A", full=True)["decision"]["ctx"]
        refs = [row["id"] for row in private_view["triggers"]]
        self.assertEqual(2, len(refs))
        result = game.act("pilot:A", {"action_id": "order", "triggers": refs})
        self.assertTrue(result.ok, result.summary)
        self.counter_choice(game, "put")
        self.counter_choice(game, "put")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(5, game.state.cards[quest.object_id].counters["quest"])
        self.assertEqual(2, len(game.state.players["A"].zones["graveyard"]))
        before = {seat: player.stats.get("shuffle_count", 0) for seat, player in game.state.players.items()}
        self.priority(game, "A")
        action, = [row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                   if row["id"].startswith(f"activate:{quest.ref}:")]
        paid = game.act("pilot:A", {"action_id": action["id"], "targets": ["B"], "pay": "auto"})
        self.assertTrue(paid.ok, paid.summary)
        self.assertEqual("graveyard", game.state.cards[quest.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("library", game.state.cards[public.object_id].zone)
        self.assertEqual("library", game.state.cards[mill.object_id].zone)
        self.assertFalse(game.state.players["B"].zones["graveyard"])
        after = {seat: player.stats.get("shuffle_count", 0) for seat, player in game.state.players.items()}
        self.assertEqual({**before, "B": before["B"] + 1}, after)
        for viewer in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
            self.assertNotIn(private.ref, json.dumps(game.packet(viewer, full=True)))
        self.replay(game, load=True)

    def test_actual_decline_token_death_and_replaced_mill_do_not_add_counters(self):
        game = self.session(603604013)
        quest = self.add(game.engine, NAME)
        make = self.add(game.engine, "Raise the Alarm", zone="hand")
        burn = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        self.assert_closed(game, quest)
        self.prepare(game, mana={"C": 1, "W": 1})
        game.state.players["B"].mana_pool["R"] = 1
        self.checkpoint(game)
        self.cast_for(game, "A", make)
        self.resolve_top(game)
        self.counter_choice(game, "decline")
        token = next(card for card in game.state.cards.values() if card.controller == "A" and card.is_token)
        self.cast_for(game, "B", burn, [token.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, game.state.cards[quest.object_id].counters.get("quest", 0))
        self.replay(game, load=True)

        game = self.session(603604014)
        quest = self.add(game.engine, NAME)
        rip = self.add(game.engine, "Rest in Peace")
        mill = self.add(game.engine, "Thought Scour", seat="B", zone="hand")
        self.assert_closed(game, quest)
        self.assert_closed(game, rip)
        self.prepare(game, actor="B", active="B", mana={"U": 1})
        self.checkpoint(game)
        self.cast_for(game, "B", mill, ["A"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, len(game.state.players["A"].zones["exile"]))
        self.assertFalse(game.state.players["A"].zones["graveyard"])
        self.assertEqual(0, game.state.cards[quest.object_id].counters.get("quest", 0))
        self.replay(game, load=True)

    def test_native_quest_witness_kills_dropped_accepted_counter_mutation(self):
        from quorune.semantic_choices.optional_counter_placement import OptionalCounterPlacementHandler

        complete = OptionalCounterPlacementHandler.complete

        def drop_quest_counter(handler, continuation, response, query):
            result = complete(handler, continuation, response, query)
            if any(effect.get("counter") == "quest" for effect in result.prepend_effects):
                return replace(result, prepend_effects=())
            return result

        with patch.object(OptionalCounterPlacementHandler, "complete", new=drop_quest_counter):
            with self.assertRaisesRegex(AssertionError, "5 != 4"):
                self.test_actual_own_spell_arrival_offers_original_source_put_or_decline()
