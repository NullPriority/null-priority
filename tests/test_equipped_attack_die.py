"""Native equipped attack, one committed die, growth and private draw replay."""

import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
import json
from dataclasses import replace
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture, SelectedCatalogFixture
from native_database_fixture import native_database_setup
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.die_roll_occurrence import plan_fixed_die_roll
from quorune.rules.equipped_attack_die import CAPABILITY, DRAW_FIELD, ROLL_FIELD
from quorune.rules.retained_die_roll import REPLACEMENT_CAPABILITY, RETAINED_EVENT, TRIGGER_CAPABILITY
from test_controller_creature_keyword_absence import register_card


WYLL = "Wyll, Blade of Frontiers"
TRICKSTER = "Feywild Trickster"


class RetainedDiceRuntimeTests(SelectedCatalogFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="retained-dice.sqlite3",
        sources=(
            "equipped-attack-die-cards.json",
            "single-d20-draw-cards.json",
        ),
        deck_name="Retained dice",
        land_count=37,
    )

    def _act(self, game, actor="A", *, valid=True, **command):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + actor, command)
        self.assertEqual(valid, result.ok, result.summary)
        if not valid:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def _roll_event(self, game, trigger, *, sides, value):
        event, = [event for event in game.state.events if event.code == "die.roll"]
        self.assertEqual({"player": "A", "sides": sides, "result": value, "stack": trigger.ref},
                         event.details)

    def _hammer(self, seed):
        game = self.session(seed)
        hammer = self.add(game.engine, "Strength-Testing Hammer")
        attacker = self.add(game.engine, "Grizzly Bears", ref="retained-d6-attacker")
        attacker.acquired_control_turn_count = -1
        wyll = self.add(game.engine, WYLL, seat="B", ref="borrowed-wyll")
        foreign = self.add(game.engine, WYLL, seat="B", ref="opposing-wyll")
        game.engine.change_control(wyll.object_id, "A", reason="Borrow before the witnessed roll")
        guide = self.add(game.engine, "Pixie Guide")
        for source in (hammer, wyll, guide):
            self.assert_closed(game, source)
        scenario.prepare_checkpoint(self, game, mana={"C": 3})
        offers = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        equip, = [offer["id"] for offer in offers if offer["id"].startswith(f"activate:{hammer.ref}:")]
        self._act(game, action_id=equip, targets=[attacker.ref], pay="auto")
        self.resolve_top(game)
        self.attack(game, [(attacker, "D")])
        trigger, = [item for item in game.state.stack if item.source_object_id == hammer.object_id]
        return game, attacker, wyll, foreign, trigger

    def test_original_closes_replacement_trigger_and_background_with_separate_authority(self):
        original = self.db.lookup(WYLL, fuzzy=False)
        binding, generated = register_card(self.db, self.registry, WYLL)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        ir = compile_oracle_card(original, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        for node in ir.faces[0].nodes:
            self.assertEqual(node.text, original.oracle_text[node.span.start:node.span.end])
        self.assertTrue(any(REPLACEMENT_CAPABILITY in node.capability_dependencies for node in ir.faces[0].nodes))
        self.assertTrue(any("format.commander.pairing.choose_background" in node.capability_dependencies
                            for node in ir.faces[0].nodes))
        trigger, = [program for program in generated.programs_for_oracle(original.oracle_id)
                    if program.event == RETAINED_EVENT]
        self.assertIn(TRIGGER_CAPABILITY, trigger.capability_dependencies)
        self.assertFalse(bind_semantic_program_runtime(
            replace(trigger, event_condition={"field": "player", "op": "eq", "value": "opponent"}),
            capability_registry=self.registry, profile="commander_review",
        )["strict"])
        with patch("quorune.compiler.retained_die_roll.extra_die_replacement_node", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(
                original, capability_registry=self.registry, capability_profile="commander_review",
            ).status)
        with patch("quorune.compiler.retained_die_roll.retained_dice_counter_node", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(
                original, capability_registry=self.registry, capability_profile="commander_review",
            ).status)

    def test_retained_token_binds_only_controller_rolls_and_fixed_creation(self):
        self.use_selected_catalog()
        card = self.db.lookup(TRICKSTER, fuzzy=False)
        self.assertEqual("b385edc3-c897-48e3-b251-242c77159fa0", card.oracle_id)
        self.assertEqual(("{2}{U}", "Creature — Gnome Warlock", "2", "2"),
                         (card.mana_cost, card.type_line, card.power, card.toughness))
        self.assertFalse(card.faces)
        self.assertEqual([], list(self.db.rulings(card)))
        self.assertEqual("Whenever you roll one or more dice, create a 1/1 blue Faerie Dragon creature token "
                         "with flying.", card.oracle_text)
        options = dict(capability_registry=self.registry, capability_profile="commander_review")
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(card.oracle_text, card.oracle_text[node.span.start:node.span.end])
        self.assertEqual("random.dice.rolled", node.event)
        self.assertTrue(node.lowerable)
        binding, generated = register_card(self.db, self.registry, TRICKSTER)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertEqual("capability_closed", binding["trust_basis"])
        trigger, = (p for p in generated.programs_for_oracle(card.oracle_id) if p.event == "random.dice.rolled")
        self.assertEqual({"field": "player", "op": "eq", "value": "$source.controller"}, trigger.event_condition)
        for capability in (TRIGGER_CAPABILITY, "token.creation.fixed_definition", "combat.block.flying"):
            self.assertIn(capability, trigger.capability_dependencies)
            self.assert_shared_capability_required(card.oracle_id, capability)
        effect, = trigger.effects
        for mutant in (replace(trigger, event=RETAINED_EVENT),
                       replace(trigger, event_condition={"field": "player", "op": "eq", "value": "opponent"}),
                       replace(trigger, effects=({**effect, "controller": "$opponent"},)),
                       replace(trigger, effects=({**effect, "quantity": True},))):
            self.assertFalse(bind_semantic_program_runtime(
                mutant, capability_registry=self.registry, profile="commander_review",
            )["strict"])
        for text in (card.oracle_text.replace("you roll", "an opponent rolls"),
                     card.oracle_text.replace("more dice", "more dice during combat"),
                     card.oracle_text + " Then repeat this process."):
            with self.subTest(text=text):
                self.assertNotEqual("exact", compile_oracle_card(replace(card, oracle_text=text), **options).status)

    def test_multiple_retained_faces_share_one_occurrence_for_the_current_controller(self):
        from types import SimpleNamespace
        from quorune.rules.retained_die_roll import publish_replaced_game_die

        self.use_selected_catalog()
        game = self.session(706150)
        source = self.add(game.engine, TRICKSTER, seat="B", ref="borrowed-observer")
        game.engine.change_control(source.object_id, "A", reason="Borrow before the roll")
        self.assert_closed(game, source)
        # Exercise the production occurrence boundary separately from the legal d20 game.
        for actor, count in (("B", 0), ("A", 1), ("A", 2)):
            item = SimpleNamespace(controller=actor, ref=f"multi-{actor}-{count}")
            occurrence = plan_fixed_die_roll(6, seed=706150, instruction_key=f"{item.ref}|0",
                                             seat=actor, rolls=2)
            publish_replaced_game_die(game.engine, item, occurrence, instruction_pointer=0)
            receipts = [e.details for e in game.state.events
                        if e.code == "die.roll" and e.details["stack"] == item.ref]
            self.assertEqual(2, len(receipts))
            self.assertEqual(receipts[0]["batch_v1"], receipts[1]["batch_v1"])
            pending = [entry for batch in game.state.pending_trigger_batches for entry in batch.items]
            self.assertEqual([(source.object_id, "A")] * count,
                             [(entry.source_object_id, entry.controller) for entry in pending])
            self.assertFalse(any(card.is_token for card in game.state.cards.values()))

    def test_controller_roll_includes_direct_numeric_and_table_producers(self):
        from quorune.model import StackItem
        from quorune.rules.random_selection import RollPlan
        from quorune.semantic_runtime.damage_removal_09_runtime import CONTACT_OTHER_PLANE_OP, bind_p2_b7_08_effect

        self.use_selected_catalog()
        game = self.session(706152)
        source = self.add(game.engine, TRICKSTER)
        self.assert_closed(game, source)
        RollPlan(6, count=3).publish_occurrence(
            game.engine, controller="A", stack_ref="direct-three", instruction_pointer=0,
        )
        self.assertEqual(3, sum(event.code == "die.roll" for event in game.state.events))
        self.assertEqual(1, sum(len(batch.items) for batch in game.state.pending_trigger_batches))
        # The table binder publishes its roll only on initial binding. A resumed
        # choice consumes the same result without starting another instruction.
        item = StackItem("table", "table", "spell", "A", "Contact Other Plane")
        bound = bind_p2_b7_08_effect(game.engine, item, {"op": CONTACT_OTHER_PLANE_OP, "player": "$controller"})
        self.assertIn(bound["roll_result"], range(1, 21))
        self.assertEqual(bound, bind_p2_b7_08_effect(game.engine, item, bound))
        pending = [entry for batch in game.state.pending_trigger_batches for entry in batch.items]
        self.assertEqual([source.object_id] * 2, [entry.source_object_id for entry in pending])

    def test_mixed_stored_dice_publish_only_one_controller_trigger_per_instruction(self):
        from quorune.model import StackItem
        from quorune.rules.stored_dice import LinkedRollProgram, StoredDiceInstruction

        self.use_selected_catalog()
        game = self.session(706153)
        source = self.add(game.engine, TRICKSTER)
        carrier = self.add(game.engine, "Grizzly Bears")
        self.assert_closed(game, source)
        pair = "mixed-store"
        for count, op in enumerate(("store_dice", "reroll_stored_dice"), start=1):
            ref = f"linked-{count}"
            item = StackItem(ref, ref, "triggered_ability", "A", "Stored dice",
                             source_object_id=carrier.object_id,
                             context={"currently_resolving": True, "source_logical_object_id": carrier.logical_object_id})
            game.state.stack.append(item)
            effect = {"op": op, "ability_pair": pair}
            if op == "store_dice":
                effect["kinds"] = [6, 8]
            else:
                command = StoredDiceInstruction.bind(game.engine, ability_pair=pair, instruction_pointer=0)
                item.context["stored_dice_answer"] = {
                    "instruction": command.to_dict(), "actor": "A", "selected": [1, 0],
                }
            result = LinkedRollProgram.compile(game.engine, item, effect, 0).resolve(game.engine)
            self.assertEqual([6, 8], [slot.sides for slot in result.slots])
            self.assertEqual(2 * count, sum(event.code == "die.roll" for event in game.state.events))
            pending = [entry for batch in game.state.pending_trigger_batches for entry in batch.items]
            self.assertEqual([source.object_id] * count, [entry.source_object_id for entry in pending])
            self.assertIs(item, game.state.stack.pop())

    def test_planar_table_roll_triggers_without_a_numeric_result(self):
        from quorune.engine import CommanderEngine
        from quorune.semantics import SemanticRegistry
        from tests import test_planar_roll as planar

        self.use_selected_catalog()
        fixture = planar.PlanarRollTests()
        fixture.setUp()
        state = fixture.host.state
        state.planar_table = fixture.table
        engine = CommanderEngine(self.db, state, SemanticRegistry(include_builtin_packs=False))
        source = self.add(engine, TRICKSTER, seat=fixture.a)
        self.add(engine, TRICKSTER, seat=fixture.b, ref="foreign-observer")
        table, staged = fixture.table.forced(engine, fixture.a)
        self.assertIs(staged.card_db, self.db)
        self.assertEqual((), table.events[-1].results)
        self.assertFalse(engine.state.pending_trigger_batches)
        trigger, = [entry for batch in staged.state.pending_trigger_batches for entry in batch.items]
        self.assertEqual((source.object_id, fixture.a), (trigger.source_object_id, trigger.controller))

    def test_cast_observer_then_resolve_one_flying_token_after_two_extra_dice(self):
        from quorune.aerial_blocking import aerial_block_verdict
        from quorune.keyword_abilities import normalized_effective_keywords

        self.use_selected_catalog()
        game = self.session(706151)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, TRICKSTER, zone="hand", ref="roller-observer")
        foreign = self.add(game.engine, TRICKSTER, seat="B", ref="other-observer")
        hidden = self.add(game.engine, TRICKSTER, zone="hand", ref="unused-observer")
        guides = [self.add(game.engine, "Pixie Guide", ref=f"extra-{i}") for i in range(2)]
        dragon = self.add(game.engine, "Ancient Silver Dragon")
        dragon.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, source, dragon, *guides, mana={"U": 1, "C": 2})
        observer, = (program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                     if program.event == "random.dice.rolled")
        self.assertTrue(game.engine.semantic_program_is_current_trusted(observer))
        self._act(game, "B", valid=False, action_id=f"cast:{source.ref}", pay="auto")
        self.cast(game, "A", source)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.attack(game, [(dragon, "D")])
        self.until(game, lambda current: self.trigger_count(current, dragon) == 1)
        roll, = game.state.stack
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertFalse(any(card.is_token for card in game.state.cards.values()))
        expected = plan_fixed_die_roll(20, seed=706151, instruction_key=f"{roll.ref}|0", seat="A",
                                       extra_rolls=2, ignore_lowest=2)
        hand = len(game.state.players["A"].zones["hand"])
        if expected.samples.count(expected.single_result) > 1:
            self.until(game, lambda current: current.state.pending_decision.kind == "semantic.choice")
            self.assertEqual(0, self.trigger_count(game, source))
            self._act(game, action_id="choose", choice=f"die:{expected.samples.index(expected.single_result) + 1}")
        else:
            self.resolve_top(game)
        self._roll_event(game, roll, sides=20, value=expected.single_result)
        self.assertEqual(hand + expected.single_result, len(game.state.players["A"].zones["hand"]))
        self.assertEqual([1, 0, 0], [self.trigger_count(game, card) for card in (source, foreign, hidden)])
        trigger, = game.state.stack
        self.assertEqual("A", trigger.controller)
        self.assertFalse(any(card.is_token for card in game.state.cards.values()))
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:B", full=True)))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        token, = (card for card in game.state.cards.values() if card.is_token)
        self.assertEqual(("Faerie Dragon Token", "battlefield", "A", "A", False),
                         (token.printed_name, token.zone, token.owner, token.controller, token.tapped))
        types, subtypes, _ = game.engine._effective_type_parts(token)
        self.assertIn("creature", types)
        self.assertEqual({"faerie", "dragon"}, set(subtypes))
        self.assertEqual({"U"}, set(game.engine._effective_card_data(token)["colors"]))
        self.assertEqual((1, 1), tuple(game.engine._numeric_stat(token.object_id, stat)
                                      for stat in ("power", "toughness")))
        keywords = normalized_effective_keywords(game.engine, token)
        self.assertEqual({"flying"}, set(keywords))
        self.assertFalse(aerial_block_verdict(keywords, frozenset()).allowed)
        self.assertTrue(aerial_block_verdict(keywords, frozenset({"reach"})).allowed)
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:B", full=True)))
        self.replay(game, load=True)

    def test_native_d6_uses_both_controller_replacements_and_replays_explicit_tie(self):
        for seed in range(706100, 706116):
            game, attacker, wyll, foreign, trigger = self._hammer(seed)
            expected = plan_fixed_die_roll(6, seed=seed, instruction_key=f"{trigger.ref}|0", seat="A",
                                           extra_rolls=2, ignore_lowest=2)
            ties = tuple(index for index, value in enumerate(expected.samples) if value == expected.single_result)
            if len(ties) == 2:
                break
        else:
            self.fail("The native fixture did not reach a tied retention boundary")
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        decision = game.packet("pilot:A", full=True)["decision"]
        options = tuple(decision["legal_actions"][0]["choice_schema"]["legal_values"])
        self.assertEqual(tuple(f"die:{index + 1}" for index in ties), options)
        self.assertFalse(any(event.code == "die.roll" for event in game.state.events))
        self.assertEqual(0, game.state.cards[wyll.object_id].counters.get("+1/+1", 0))
        ignored = next(index for index in range(3) if index not in ties)
        self._act(game, valid=False, action_id="choose", choice=f"die:{ignored + 1}")
        self._act(game, "B", valid=False, action_id="choose", choice=options[0])
        game = self.replay(game, load=True)
        self._act(game, action_id="choose", choice=options[0])
        self.assertIsNone(self.resolve(game))
        self._roll_event(game, trigger, sides=6, value=expected.single_result)
        self.assertEqual(2 + expected.single_result, game.engine._numeric_stat(attacker.object_id, "power"))
        self.assertEqual(("B", "A", 1), (game.state.cards[wyll.object_id].owner,
                                         game.state.cards[wyll.object_id].controller,
                                         game.state.cards[wyll.object_id].counters.get("+1/+1", 0)))
        self.assertEqual(0, game.state.cards[foreign.object_id].counters.get("+1/+1", 0))
        self.replay(game, load=True)

    def test_real_d20_feeds_the_retained_face_to_draw_and_triggers_once(self):
        for seed in range(706120, 706132):
            game = self.session(seed)
            dragon = self.add(game.engine, "Ancient Silver Dragon")
            dragon.acquired_control_turn_count = -1
            wyll = self.add(game.engine, WYLL)
            for source in (dragon, wyll):
                self.assert_closed(game, source)
            scenario.prepare_checkpoint(self, game)
            self.attack(game, [(dragon, "D")])
            self.until(game, lambda current: self.trigger_count(current, dragon) == 1)
            trigger, = [item for item in game.state.stack if item.source_object_id == dragon.object_id]
            expected = plan_fixed_die_roll(20, seed=seed, instruction_key=f"{trigger.ref}|0", seat="A",
                                           extra_rolls=1, ignore_lowest=1)
            if expected.samples[1] > expected.samples[0]:
                break
        else:
            self.fail("The original Dragon fixture did not reach a larger extra result")
        hand = len(game.state.players["A"].zones["hand"])
        self.assertIsNone(self.resolve(game))
        self._roll_event(game, trigger, sides=20, value=expected.single_result)
        self.assertEqual(hand + expected.single_result, len(game.state.players["A"].zones["hand"]))
        self.assertEqual(1, game.state.cards[wyll.object_id].counters.get("+1/+1", 0))
        self.replay(game, load=True)


class EquippedAttackDieTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="equipped-attack-die.sqlite3",
        sources=("equipped-attack-die-cards.json",),
        deck_name="Equipped attack die",
    )

    def compile(self, card):
        return compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")

    def test_exact_equipped_attack_d6_and_complete_order_fail_closed(self):
        record = self.db.lookup("Strength-Testing Hammer", fuzzy=False)
        ir = self.compile(record)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, equip = ir.faces[0].nodes
        self.assertEqual("creature.attacks", trigger.event)
        self.assertIn(CAPABILITY, trigger.capability_dependencies)
        self.assertIsNone(trigger.target_schema)
        self.assertEqual(1, trigger.effects[0][ROLL_FIELD])
        self.assertEqual("$event.permanent_object", trigger.effects[0]["card"])
        self.assertEqual(1, trigger.effects[1][DRAW_FIELD])
        self.assertIs(True, trigger.effects[1]["private"])
        self.assertIn("attachment.equip.fixed_mana", equip.capability_dependencies)
        for old, new in (("six-sided", "twenty-sided"), ("equipped creature", "enchanted creature"),
                         ("Then if it has", "Before it has")):
            with self.subTest(old=old):
                altered = self.compile(replace(record, oracle_text=record.oracle_text.replace(old, new)))
                self.assertNotEqual("exact", altered.status)
        game = self.session(746040000)
        hammer = self.add(game.engine, record.name)
        self.assert_closed(game, hammer)
        program, = (row for row in game.engine.semantics.programs_for_oracle(hammer.oracle_id)
                    if row.event == "creature.attacks")
        for changed in (replace(program, event_condition=None), replace(program, effects=tuple(reversed(program.effects)))):
            with self.subTest(changed=changed.event_condition):
                result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
                self.assertFalse(result["strict"], result)

    def start_attack(self, seed, *, scene):
        game = self.session(seed)
        hammer = self.add(game.engine, "Strength-Testing Hammer")
        attacker = self.add(game.engine, "Grizzly Bears", ref="hammer-attacker")
        attacker.acquired_control_turn_count = -1
        competitor = self.add(game.engine, "Grizzly Bears", seat="C", ref="hammer-other-creature")
        competitor.counters["+1/+1"] = {"stronger": 9, "replacement": 6, "blink": 1}[scene]
        private = self.add(game.engine, "Plains", zone="hand", ref="hammer-private-discard")
        response = None
        if scene == "replacement":
            self.add(game.engine, "Chains of Mephistopheles", seat="B")
            response = self.add(game.engine, "Disenchant", seat="B", zone="hand")
            for i in range(2):
                self.add(game.engine, "Plains", seat="B", ref=f"hammer-response-land-{i}")
        if scene == "blink":
            response = self.add(game.engine, "Cloudshift", zone="hand")
            self.add(game.engine, "Plains", ref="hammer-blink-land")
        for card in (hammer, response):
            if card:
                self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 3})
        offers = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        equip, = [offer for offer in offers if offer["id"].startswith(f"activate:{hammer.ref}:")]
        result = game.act("pilot:A", {"action_id": equip["id"], "targets": [attacker.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        self.assertEqual(attacker.object_id, game.state.cards[hammer.object_id].attached_to)
        self.attack(game, [(attacker, "B")])
        self.assertEqual(1, self.trigger_count(game, hammer))
        trigger = game.state.stack[-1]
        self.assertFalse(self.roll_events(game, trigger))
        return game, hammer, attacker, competitor, private, response, trigger

    def roll_events(self, game, item):
        return [event for event in game.state.events
                if event.code == "die.roll" and event.details.get("stack") == item.ref]

    def roll(self, game, item):
        event, = self.roll_events(game, item)
        self.assertEqual(("A", 6), (event.details["player"], event.details["sides"]))
        self.assertIn(event.details["result"], range(1, 7))
        return event.details["result"]

    def test_actual_hammer_removal_keeps_original_attacker_and_draw_replacement_replays_once(self):
        game, hammer, attacker, competitor, private, response, trigger = self.start_attack(746040001, scene="replacement")
        self.cast_for(game, "B", response, [hammer.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[hammer.object_id].zone)
        prior_power = game.engine._numeric_stat(attacker.object_id, "power")
        self.assertLess(prior_power, game.engine._numeric_stat(competitor.object_id, "power"))
        game = self.replay(game, load=True)
        pending = self.resolve(game)
        self.assertEqual(("draw.discard", ["A"]), (pending.kind, pending.actors))
        value = self.roll(game, trigger)
        self.assertEqual(prior_power + value, game.engine._numeric_stat(attacker.object_id, "power"))
        self.assertEqual(prior_power + value, game.engine._numeric_stat(competitor.object_id, "power"))
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:C", full=True)))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", {"action_id": "choose", "card": private.ref}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self.assertEqual(value, self.roll(game, trigger))
        library = game.state.players["A"].zones["library"]
        library_size, library_head = len(library), library[-1]
        choice = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "card": private.ref})
        self.assertIn(library_head, game.state.players["A"].zones["hand"])
        self.assertEqual(library_size - 1, len(game.state.players["A"].zones["library"]))
        self.assertEqual("graveyard", game.state.cards[private.object_id].zone)
        self.assertEqual(value, self.roll(game, trigger))
        self.replay(game, load=True)

    def test_actual_greater_power_and_reentered_attacker_skip_the_draw(self):
        for number, scene in enumerate(("stronger", "blink")):
            with self.subTest(scene=scene):
                game, _, attacker, _, _, response, trigger = self.start_attack(746040010 + number, scene=scene)
                if response is not None:
                    old = game.state.cards[attacker.object_id].logical_object_id
                    self.cast_for(game, "A", response, [attacker.ref])
                    self.resolve_top(game)
                    self.assertNotEqual(old, game.state.cards[attacker.object_id].logical_object_id)
                game = self.replay(game, load=True)
                hand = tuple(game.state.players["A"].zones["hand"])
                self.assertIsNone(self.resolve(game))
                value = self.roll(game, trigger)
                self.assertEqual(2 if scene == "blink" else 2 + value,
                                 game.engine._numeric_stat(attacker.object_id, "power"))
                self.assertEqual(hand, tuple(game.state.players["A"].zones["hand"]))
                game = self.replay(game, load=True)
                self.assertEqual(value, self.roll(game, trigger))


class NightShiftDiceTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.native_database_setup(
        filename='night-shift-dice.sqlite3',
        sources=('night-shift-dice-cards.json', 'thunderwave-cards.json', 'equipped-attack-die-cards.json'),
        deck_name='Night Shift dice',
        cleanup_temporary=True,
        cleanup_database=True,
    )

    def scene(self, natural, *, retained_tie=False, source_controller="A", second=False, two_sources=False):
        from quorune.rules.random_selection import roll_fixed_die

        def has_faces(seed):
            keys = ("S1|0", "S1|0|die:2") if retained_tie else ("S1|0",)
            return all(roll_fixed_die(20, seed=seed, instruction_key=key, seat="A") == natural for key in keys)

        seed = next(seed for seed in range(706_100, 710_100) if has_faces(seed))
        game = self.session(seed)
        source = self.add(game.engine, "Night Shift of the Living Dead", seat=source_controller, ref="NIGHT-SHIFT")
        if two_sources:
            self.add(game.engine, "Night Shift of the Living Dead", ref="NIGHT-SHIFT-SECOND-SOURCE")
        wave = self.add(game.engine, "Thunderwave", zone="hand", ref="NIGHT-SHIFT-WAVE")
        followup = (self.add(game.engine, "Thunderwave", zone="hand", ref="NIGHT-SHIFT-FOLLOWUP")
                    if second else None)
        latest_wyll = self.add(game.engine, "Wyll, Blade of Frontiers", ref="NIGHT-SHIFT-WYLL") if retained_tie else None
        if latest_wyll:
            latest_wyll.counters["+1/+1"] = 3
        own = self.add(game.engine, "Colossal Dreadmaw", ref="NIGHT-SHIFT-OWN")
        opponent = self.add(game.engine, "Colossal Dreadmaw", seat="B", ref="NIGHT-SHIFT-OPPONENT")
        private = self.add(game.engine, "Plains", seat="C", zone="hand", ref="NIGHT-SHIFT-PRIVATE")
        for card in (source, wave, latest_wyll):
            if card:
                self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, mana={"C": 9, "R": 5})
        self.cast(game, "A", wave)
        self.assertEqual("S1", game.state.stack[-1].ref)
        self.assertEqual([], self.rolls(game))
        return game, source, own, opponent, private, latest_wyll, followup

    @staticmethod
    def rolls(game):
        return [event.details["result"] for event in game.state.events if event.code == "die.roll"]

    @staticmethod
    def paid(game):
        return [event for event in game.state.events
                if event.code == "life.pay" and event.details.get("reason") == "night_shift_die_adjustment"]

    @staticmethod
    def employees(game):
        from quorune.fixed_token_production import fixed_ordinary_token_name

        name = fixed_ordinary_token_name("Zombie Employee")
        return [card for card in game.state.cards.values()
                if card.zone == "battlefield" and card.is_token and card.printed_name == name]

    def choose(self, game, option):
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": option})

    def adjustment_choice(self, game, value, source):
        choice = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (choice.kind, choice.actors))
        packet = game.packet("pilot:A", full=True)["decision"]
        self.assertIn(f"Retained die results: {value}.", json.dumps(packet))
        options = packet["ctx"]["options"]
        self.assertEqual({"decline", f"{source.ref}:die:1:-1", f"{source.ref}:die:1:+1"},
                         {option["id"] for option in options})
        return packet

    def test_signed_instruction_and_external_changes_preserve_ignored_faces(self):
        from quorune.rules.die_roll_occurrence import (
            DieModifier, FixedDieRollOccurrence, ModifierDecision, ModifierPlan,
        )

        roll = FixedDieRollOccurrence("A", "S1|0", 6, (4, 6), (0,), (6,))
        self.assertEqual(6, ModifierPlan(roll, (), 123).finish().single_result)
        effects = (DieModifier("instruction", 0, 2), DieModifier("external", 0, -1))
        plan = ModifierPlan(roll, effects, 123)
        with self.assertRaises(ValueError):
            plan.finish()
        with self.assertRaises(ValueError):
            plan.choose("A", ModifierDecision("instruction", False))
        with self.assertRaises(ValueError):
            ModifierPlan(roll, (DieModifier("ignored", 1, 1),), 123)
        for first, second in (effects, effects[::-1]):
            partial = plan.choose("A", ModifierDecision(first.source, True))
            self.assertEqual(6 + first.delta, partial.occurrence.single_result)
            final = partial.choose("A", ModifierDecision(second.source, True)).finish()
            self.assertEqual((4,), final.ignored_natural_results)
            self.assertEqual((6,), final.retained_natural_results)
            self.assertEqual(7, final.single_result)
            self.assertEqual((4, 6), final.samples)

    def test_reroll_order_and_resume_keep_extra_dice_separate(self):
        from quorune.rules.die_roll_occurrence import (
            DieModifier, FixedDieRollOccurrence, ModifierDecision, ModifierPlan,
        )
        from quorune.rules.random_selection import roll_fixed_die

        roll = FixedDieRollOccurrence("A", "S1|0", 20, (2, 14, 19), (0,), (14, 19))
        effects = (DieModifier("add", 0, 2), DieModifier("first", 0, None),
                   DieModifier("second", 1, None), DieModifier("unused", 0, None, optional=True))
        plan = ModifierPlan(roll, effects, 706)
        self.assertEqual(effects[1:], plan.eligible)
        with self.assertRaises(ValueError):
            plan.choose("A", ModifierDecision("add", True))
        for actor in "BCD":
            with self.assertRaises(ValueError):
                plan.choose(actor, ModifierDecision("second", True))
        with self.assertRaises(ValueError):
            replace(plan, decisions=(ModifierDecision("add", True),))
        with self.assertRaises(ValueError):
            replace(plan, effects=effects + (effects[0],))
        with self.assertRaises(ValueError):
            ModifierDecision("unused", 1)
        plan = plan.choose("A", ModifierDecision("unused", False))
        alternate = plan.choose("A", ModifierDecision("first", True)).choose(
            "A", ModifierDecision("second", True)
        )
        plan = plan.choose("A", ModifierDecision("second", True))
        with self.assertRaises(ValueError):
            plan.choose("A", ModifierDecision("second", True))
        wire = json.dumps([[row.source, row.accept] for row in plan.decisions])
        resumed = ModifierPlan(roll, effects, 706, tuple(ModifierDecision(*row) for row in json.loads(wire)))
        expected = tuple(roll_fixed_die(20, seat="A", seed=706, instruction_key=f"S1|0|reroll:{i}")
                         for i in (2, 1))
        self.assertEqual(expected[::-1], alternate.occurrence.retained_natural_results)
        for current in (resumed, plan):
            current = current.choose("A", ModifierDecision("first", True))
            self.assertEqual((effects[0],), current.eligible)
            completed = current.choose("A", ModifierDecision("add", True))
            with patch("quorune.rules.die_roll_occurrence.roll_fixed_die",
                       side_effect=AssertionError("Publication cannot reroll a committed die")):
                final = completed.finish()
            self.assertEqual(expected, final.retained_natural_results)
            self.assertEqual((2,), final.ignored_natural_results)
            self.assertEqual((expected[0] + 2, expected[1]), final.results)
            self.assertEqual((2, 14, 19), current.original.samples)

    def test_mana_adjustment_activates_only_on_valid_roller_payment(self):
        from quorune.errors import GameRuleError
        from quorune.rules.die_roll_occurrence import DieModifier, ModifierDecision, ModifierPlan
        from quorune.rules.night_shift_dice import commit_die_modifier

        game = self.session(706)
        engine = game.engine
        land = self.add(engine, "Plains", ref="MODIFIER-PLAINS")
        self.prepare(game, mana={"C": 0})
        roll = plan_fixed_die_roll(6, seed=706, instruction_key="S1|0", seat="A")
        effect = DieModifier("optional", 0, 3, optional=True, generic_mana=1)
        plan = ModifierPlan(roll, (effect,), 706)
        payment = {"pay": "manual", "mana": [{"source": land.ref, "bundle": {"W": 1}}],
                   "payment": {"W": 1}}
        accept = ModifierDecision("optional", True)
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(ValueError):
            plan.choose("A", accept)
        declined = commit_die_modifier(engine, plan, "A", ModifierDecision("optional", False))
        self.assertEqual(roll, declined.finish())
        for actor in "BCD":
            with self.assertRaises(ValueError):
                commit_die_modifier(engine, plan, actor, accept, mana_response=payment)
        with self.assertRaises(ValueError):
            commit_die_modifier(engine, plan, "A", accept, mana_response={**payment, "payment": {"W": True}})
        with self.assertRaises(ValueError):
            commit_die_modifier(engine, plan, "A", accept, mana_response={**payment, "payment": {"W": 2}})
        with self.assertRaises(GameRuleError):
            commit_die_modifier(engine, plan, "A", accept, mana_response={**payment, "payment": {"R": 1}})
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertFalse(engine.state.cards[land.object_id].tapped)
        self.assertEqual(roll, plan.occurrence)
        paid = commit_die_modifier(engine, plan, "A", accept, mana_response=payment)
        self.assertTrue(engine.state.cards[land.object_id].tapped)
        self.assertEqual(roll.single_result + 3, paid.finish().single_result)
        self.assertEqual(roll.samples, paid.finish().samples)
        with self.assertRaises(ValueError):
            commit_die_modifier(engine, paid, "A", accept, mana_response=payment)

    def test_stale_roll_cannot_restart_or_inject_extra_samples(self):
        from quorune.rules.night_shift_dice import (
            CONTINUATION_CONTEXT, DieAdjustmentSelection, _validate_pending_roll, roll_adjusted_game_die,
        )

        game, source, *_ = self.scene(5)
        self.adjustment_choice(game, 5, source)
        item, = game.state.stack
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(ValueError, "waiting"):
            roll_adjusted_game_die(game.engine, item, sides=20, instruction_pointer=0)
        receipt = DieAdjustmentSelection.from_dict(item.context[CONTINUATION_CONTEXT])
        # A self-consistent ledger and deterministic extra face do not authorize
        # an extra die when the roller has no replacement.
        extra = plan_fixed_die_roll(20, seed=game.state.config.seed, instruction_key="S1|0",
                                    seat="A", extra_rolls=1, ignore_lowest=1)
        forged = replace(receipt, occurrence=extra)
        shadow = replace(item, context={**item.context, CONTINUATION_CONTEXT: forged.to_dict()})
        with self.assertRaisesRegex(ValueError, "sealed natural samples"):
            _validate_pending_roll(game.engine, shadow, forged)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual([], self.paid(game))
        self.assertEqual([], self.rolls(game))
        game = self.replay(game, load=True)
        self.choose(game, "decline")
        self.assertIsNone(self.resolve(game))
        self.assertEqual([5], self.rolls(game))
        self.assertEqual([], self.paid(game))
        self.replay(game, load=True)

    def test_ordered_paid_reroll_precedes_adjustment_and_rejects_bad_bundles(self):
        from quorune.rules.die_roll_occurrence import DieModifier, ModifierDecision, ModifierPlan
        from quorune.rules.night_shift_dice import commit_die_modifier
        from quorune.rules.random_selection import roll_fixed_die

        game = self.session(706)
        engine = game.engine
        land = self.add(engine, "Plains", ref="REROLL-PLAINS")
        self.prepare(game, mana={"C": 0})
        roll = plan_fixed_die_roll(6, seed=706, instruction_key="S1|0", seat="A")
        plan = ModifierPlan(roll, (
            DieModifier("instruction", 0, 2),
            DieModifier("paid", 0, None, optional=True, generic_mana=1),
            DieModifier("external", 0, -1),
            DieModifier("free", 0, None, optional=True),
        ), 706)
        decide = ModifierDecision("paid", True)
        instruction = ModifierDecision("instruction", True)
        payment = {"pay": "manual", "payment": {"W": 1},
                   "mana": [{"source": land.ref, "bundle": {"W": 1}}]}
        before = authoritative_state_hash(engine.state)
        for seat in "BCD":
            with self.assertRaises(ValueError):
                commit_die_modifier(engine, plan, seat, decide, mana_response=payment)
        with self.assertRaises(ValueError):
            commit_die_modifier(engine, plan, "A", instruction)
        for bundle in ({"W": True}, {"W": "1"}, {"W": 1, "R": -1}, {"W": 1, "X": 0}, None):
            invalid = {**payment, "mana": [{"source": land.ref, "bundle": bundle}]}
            with self.assertRaisesRegex(ValueError, "Invalid modifier payment"):
                commit_die_modifier(engine, plan, "A", decide, mana_response=invalid)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        paid = commit_die_modifier(engine, plan, "A", decide, mana_response=payment)
        self.assertTrue(engine.state.cards[land.object_id].tapped)
        face = roll_fixed_die(6, seed=706, instruction_key="S1|0|reroll:1", seat="A")
        self.assertEqual((face,), paid.occurrence.results)
        with self.assertRaises(ValueError):
            commit_die_modifier(engine, paid, "A", instruction)
        declined = commit_die_modifier(engine, paid, "A", ModifierDecision("free", False))
        changed = commit_die_modifier(engine, declined, "A", instruction)
        final = commit_die_modifier(engine, changed, "A", ModifierDecision("external", True))
        self.assertEqual(roll, final.original)
        self.assertEqual((face,), final.finish().retained_natural_results)
        self.assertEqual((face + 1,), final.finish().results)

    def test_phased_adjustment_source_neither_modifies_nor_observes(self):
        game, source, *_ = self.scene(6)
        source.phased_out = True
        self.assertIsNone(self.resolve(game))
        self.assertEqual([6], self.rolls(game))
        self.assertEqual([], self.paid(game))
        self.assertEqual([], self.employees(game))

    def test_night_shift_pay_once_and_final_six_survive_reload(self):
        from unittest.mock import patch
        from quorune.rules.night_shift_dice import TURN_FIELD

        game, source, _, opponent, private, _, followup = self.scene(5, second=True)
        price_before = game.state.players["A"].life
        packet = self.adjustment_choice(game, 5, source)
        self.assertNotIn(private.ref, json.dumps(packet))
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        command = {"action_id": "choose", "choice": f"{source.ref}:die:1:+1"}
        before = authoritative_state_hash(game.state)
        for seat in "BCD":
            self.assertFalse(game.act("pilot:" + seat, command).ok)
        bad = {**command, "choice": f"{source.ref}:die:2:+1"}
        self.assertFalse(game.act("pilot:A", bad).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual([], self.rolls(game))
        game = self.replay(game, load=True)
        with patch("quorune.rules.night_shift_dice.plan_replaced_game_die",
                   side_effect=AssertionError("Resuming cannot roll again")):
            self.choose(game, command["choice"])
            self.assertIsNone(self.resolve(game))
        self.assertEqual(price_before - 1, game.state.players["A"].life)
        self.assertEqual(1, len(self.paid(game)))
        self.assertEqual([6], self.rolls(game))
        token, = self.employees(game)
        self.assertEqual("A", token.controller)
        self.assertEqual(("2", "2"), tuple(str(game.engine._numeric_stat(token.object_id, key))
                                          for key in ("power", "toughness")))
        profile = game.engine._effective_card_data(token)
        self.assertEqual(({"creature"}, {"zombie", "employee"}), game.engine._effective_type_parts(token)[:2])
        self.assertEqual({"B"}, set(profile["colors"]))
        self.assertEqual(3, game.state.cards[opponent.object_id].marked_damage)
        self.assertEqual(game.state.turn_sequence, game.state.cards[source.object_id].annotations[TURN_FIELD]["turn"])
        self.cast(game, "A", followup)
        pending = self.resolve(game)
        if pending is not None:
            self.assertNotIn("Retained die results:", json.dumps(game.packet("pilot:A", full=True)))
            self.assertTrue(game.act("pilot:A", {"action_id": "choose", "objects": []}).ok)
            self.assertIsNone(self.resolve(game))
        self.assertEqual(2, len(self.rolls(game)))
        self.assertEqual(1, len(self.paid(game)))
        self.replay(game, load=True)

    def test_night_shift_adjusted_zero_and_twenty_one_skip_the_printed_thunderwave_table(self):
        for natural, direction in ((1, -1), (20, 1)):
            with self.subTest(natural=natural):
                game, source, own, opponent, _, _, _ = self.scene(natural)
                self.adjustment_choice(game, natural, source)
                game = self.replay(game, load=True)
                self.choose(game, f"{source.ref}:die:1:{direction:+d}")
                self.assertIsNone(self.resolve(game))
                self.assertEqual([natural + direction], self.rolls(game))
                self.assertEqual(1, len(self.paid(game)))
                self.assertEqual(0, game.state.cards[own.object_id].marked_damage)
                self.assertEqual(0, game.state.cards[opponent.object_id].marked_damage)
                self.assertEqual([], self.employees(game))
                self.replay(game, load=True)

    def test_night_shift_adjusts_only_after_wyll_finishes_the_tied_choice(self):
        from quorune.rules.night_shift_dice import CONTINUATION_CONTEXT, DieAdjustmentSelection

        game, source, _, _, _, wyll, _ = self.scene(5, retained_tie=True)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        choice = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertEqual({"die:1", "die:2"}, {row["id"] for row in choice})
        self.assertEqual([], self.rolls(game))
        game = self.replay(game, load=True)
        self.choose(game, "die:2")
        self.adjustment_choice(game, 5, source)
        item, = game.state.stack
        receipt = DieAdjustmentSelection.from_dict(item.context[CONTINUATION_CONTEXT])
        self.assertEqual((5, 5), receipt.occurrence.samples)
        self.assertEqual((0,), receipt.occurrence.ignored_indices)
        game = self.replay(game, load=True)
        self.choose(game, f"{source.ref}:die:1:+1")
        pending = self.resolve(game)
        if pending is not None and pending.kind == "trigger.order":
            order = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
            self.assertEqual(2, len(order))
            result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "triggers": order})
            self.assertIsNone(self.resolve(game))
        self.assertEqual([6], self.rolls(game))
        self.assertEqual(1, len(self.paid(game)))
        self.assertEqual(4, game.state.cards[wyll.object_id].counters.get("+1/+1", 0))
        self.assertEqual(1, len(self.employees(game)))
        self.replay(game, load=True)

    def test_night_shift_decline_keeps_the_natural_six_and_a_payment_changes_it(self):
        for controller, option, expected in (("A", "decline", 6), ("A", "decrease", 5), ("B", None, 6)):
            with self.subTest(controller=controller, option=option):
                game, source, _, _, _, _, _ = self.scene(6, source_controller=controller)
                if option is not None:
                    self.adjustment_choice(game, 6, source)
                    self.choose(game, option if option == "decline" else f"{source.ref}:die:1:-1")
                self.assertIsNone(self.resolve(game))
                self.assertEqual([expected], self.rolls(game))
                self.assertEqual(int(option == "decrease"), len(self.paid(game)))
                self.assertEqual(int(controller == "A" and option == "decline"), len(self.employees(game)))
                self.replay(game, load=True)

    def test_night_shift_two_sources_preserve_each_payment_in_the_same_roll(self):
        from quorune.rules.night_shift_dice import CONTINUATION_CONTEXT, DieAdjustmentSelection

        for natural, direction in ((4, 1), (1, -1)):
            with self.subTest(natural=natural):
                game, first, _, opponent, _, _, _ = self.scene(natural, two_sources=True)
                second = next(card for card in game.state.cards.values() if card.ref == "NIGHT-SHIFT-SECOND-SOURCE")
                price_before = game.state.players["A"].life
                pending = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                self.assertEqual(5, len(options))
                self.choose(game, f"{first.ref}:die:1:{direction:+d}")
                self.adjustment_choice(game, natural + direction, second)
                self.assertEqual(price_before - 1, game.state.players["A"].life)
                self.assertEqual(1, len(self.paid(game)))
                self.assertEqual([], self.rolls(game))
                item, = game.state.stack
                receipt = item.context[CONTINUATION_CONTEXT]
                sealed = DieAdjustmentSelection.from_dict(receipt)
                self.assertEqual((natural,), sealed.occurrence.samples)
                self.assertEqual((natural + direction,), sealed.occurrence.results)
                with self.assertRaises(ValueError):
                    DieAdjustmentSelection.from_dict({**receipt, "results": [natural]})
                game = self.replay(game, load=True)
                self.choose(game, f"{second.ref}:die:1:{direction:+d}")
                pending = self.resolve(game)
                if pending is not None and pending.kind == "trigger.order":
                    refs = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
                    self.assertEqual(2, len(refs))
                    self.assertTrue(game.act("pilot:A", {"action_id": "order", "triggers": refs}).ok)
                    self.assertIsNone(self.resolve(game))
                self.assertEqual([natural + 2 * direction], self.rolls(game))
                self.assertEqual(2, len(self.paid(game)))
                self.assertEqual(price_before - 2, game.state.players["A"].life)
                self.assertEqual(2 if direction > 0 else 0, len(self.employees(game)))
                self.assertEqual(3 if direction > 0 else 0, game.state.cards[opponent.object_id].marked_damage)
                self.replay(game, load=True)

    def test_night_shift_requires_both_exact_abilities_and_the_complete_token(self):
        from quorune.rules.night_shift_dice import ADJUSTMENT_CAPABILITY, TOKEN_CAPABILITY

        source = self.db.lookup("Night Shift of the Living Dead", fuzzy=False)

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        from quorune.rules.die_roll_occurrence import FixedDieRollOccurrence
        from quorune.rules.night_shift_dice import DieAdjustmentSelection, PaidDieAdjustment

        numeric = FixedDieRollOccurrence("A", "S1|0", 6, (1, 6, 3), (0,), (6, 2))
        two_dice = DieAdjustmentSelection("S1", 0, 1, numeric, (PaidDieAdjustment("enchantment", 1, -1),))
        self.assertEqual((6, 2), DieAdjustmentSelection.from_dict(two_dice.to_dict()).occurrence.results)

        ir = compile_card(source)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        adjust, trigger = ir.faces[0].nodes
        self.assertIn(ADJUSTMENT_CAPABILITY, adjust.capability_dependencies)
        self.assertIn(TOKEN_CAPABILITY, trigger.capability_dependencies)
        for original, changed in (("pay 1 life", "pay 2 life"), ("only once", "twice"),
                                  ("by 1", "by 2"), ("roll a 6", "roll a 5"), ("Zombie Employee", "Zombie")):
            with self.subTest(original=original):
                altered = replace(source, oracle_text=source.oracle_text.replace(original, changed))
                self.assertNotEqual("exact", compile_card(altered).status)
