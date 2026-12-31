import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
import unittest

from inherited_composition_fixture import InheritedNativeFixture, SelectedCatalogFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.optional_target_results import optional_target_result_payload_dependencies


CARD = "Cityscape Leveler"
FIXTURE = "source-cast-attack-optional-removal-cards.json"
EVENTS = ("spell.cast", "creature.attacks")


class SharedCastDeathTokenTests(SelectedCatalogFixture, unittest.TestCase):
    setUpClass = native_fixture.native_database_setup(filename="cast-death-token.sqlite3", sources=("source-cast-attack-optional-removal-cards.json",))
    name = "Eldrazi Repurposer"

    def setUp(self):
        self.use_selected_catalog()

    def test_one_printed_result_has_two_subscriptions_and_one_mana_grant(self):
        record = self.db.lookup(self.name, fuzzy=False)
        self.assertEqual("ae3e5c80-6a6a-4781-a7b9-4d63357ffa3b", record.oracle_id)
        self.assertEqual(("G",), record.color_identity)
        for options in ({}, {"capability_profile": "commander_review"}):
            ir = compile_oracle_card(record, capability_registry=self.registry, **options)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            devoid, cast, death, mana = ir.faces[0].nodes
            self.assertEqual(("continuous", "all"), (devoid.event, devoid.active_zone))
            self.assertEqual(("spell.cast", "stack"), (cast.event, cast.active_zone))
            self.assertEqual(("creature.dies.self", "battlefield"), (death.event, death.active_zone))
            self.assertEqual("granted_mana_ability", mana.kind)
            self.assertEqual(3, len({cast.node_id, death.node_id, mana.node_id}))
            self.assertEqual(cast.span, death.span)
            self.assertEqual(cast.span, mana.span)
            self.assertEqual(record.oracle_text[cast.span.start:cast.span.end], cast.text)
            self.assertEqual(cast.text, death.text)
            self.assertEqual(cast.effects, death.effects)
            for parent in (cast, death):
                self.assertIsNone(parent.target_schema)
                self.assertIn("token.creation.typed_ability_definition", parent.capability_dependencies)
                effect, = parent.effects
                self.assertEqual(1, effect["quantity"])
                self.assertEqual(1, len(effect["characteristics"]["ability_fragments"]))
        for original, changed in (("this spell", "another spell"), ("this creature dies", "this creature phases out"),
                                  ("Sacrifice this token", "Sacrifice another creature"), ("{C}", "{C}{C}")):
            altered = replace(record, oracle_text=record.oracle_text.replace(original, changed))
            self.assertNotEqual("exact", compile_oracle_card(altered, capability_registry=self.registry).status)

    def spawns(self, game):
        return [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token]

    def spend_spawn(self, game, seat):
        spawn, = self.spawns(game)
        self.assertEqual(seat, spawn.controller)
        self.assertEqual("Eldrazi Spawn Token", game.engine.display_name(spawn.object_id))
        self.assertFalse(game.engine._effective_card_data(spawn)["colors"])
        self.assertEqual({"eldrazi", "spawn"}, game.engine._effective_type_parts(spawn)[1])
        self.assertEqual((0, 1), tuple(game.engine._numeric_stat(spawn.object_id, stat)
                                      for stat in ("power", "toughness")))
        ability, = game.engine._activated_abilities(spawn)
        self.assertTrue(ability.mana_ability and ability.sacrifice_source)
        self.priority(game, seat)
        actions = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = (row for row in actions if row["id"].startswith("activate:" + spawn.ref + ":"))
        command = {"action_id": action["id"], "pay": "auto", "mana_output": {"C": 1}}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:D", command)
        before = game.state.players[seat].mana_pool.get("C", 0)
        stack = [item.ref for item in game.state.stack]
        scenario.accepted_action(self, game.act, "pilot:" + seat, command)
        self.assertEqual(before + 1, game.state.players[seat].mana_pool["C"])
        self.assertEqual("outside", game.state.cards[spawn.object_id].zone)
        self.assertEqual(stack, [item.ref for item in game.state.stack])
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def test_cast_survives_countering_parent_and_countering_is_not_death(self):
        game = self.session(65123911)
        source = self.add(game.engine, self.name, zone="hand")
        answer = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        hidden = self.add(game.engine, "Unsummon", seat="D", zone="hand", ref="private-spawn-answer")
        game.state.players["B"].mana_pool.update({"U": 2})
        scenario.prepare_checkpoint(self, game, source, answer, mana={"C": 2, "G": 1})
        self.assertFalse(game.engine._effective_card_data(source)["colors"])
        self.cast_for(game, "A", source)
        spell, trigger = game.state.stack
        self.assertEqual(("spell", "triggered_ability"), (spell.kind, trigger.kind))
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertFalse(game.engine._effective_card_data(game.state.cards[source.object_id])["colors"])
        self.cast_for(game, "B", answer, [spell.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertFalse(game.engine._effective_card_data(game.state.cards[source.object_id])["colors"])
        self.assertEqual([trigger.ref], [item.ref for item in game.state.stack])
        self.assertFalse(self.spawns(game))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        self.spend_spawn(game, "A")
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(hidden.ref, json.dumps(game.packet(viewer, full=True)))
        self.replay(game, load=True)

    def test_cast_precedes_entry_and_death_uses_last_controller_only(self):
        game = self.session(65123912)
        source = self.add(game.engine, self.name, zone="hand")
        bear = self.add(game.engine, "Grizzly Bears", zone="hand")
        theft = self.add(game.engine, "Turn Against", zone="hand", seat="B")
        first = self.add(game.engine, "Lightning Bolt", zone="hand", seat="C", ref="bolt-other")
        last = self.add(game.engine, "Lightning Bolt", zone="hand", seat="C", ref="bolt-source")
        game.state.players["B"].mana_pool.update({"C": 4, "R": 1})
        game.state.players["C"].mana_pool.update({"R": 2})
        scenario.prepare_checkpoint(self, game, source, bear, theft, first, last, mana={"C": 3, "G": 2})
        programs = [program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if program.event in ("spell.cast", "creature.dies.self")]
        self.assertEqual(2, len({program.key for program in programs}))
        self.assertTrue(all(game.engine.semantic_program_is_current_trusted(p) for p in programs))
        self.cast_for(game, "A", source, reserve={"C": 1, "G": 1})
        self.assertEqual(1, self.trigger_count(game, source))
        self.resolve_top(game)
        self.assertEqual("stack", game.state.cards[source.object_id].zone)
        self.spend_spawn(game, "A")
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertFalse(game.engine._effective_card_data(game.state.cards[source.object_id])["colors"])
        self.assertFalse(game.state.stack)
        self.cast_for(game, "A", bear)
        self.assertEqual(0, self.trigger_count(game, source))
        self.resolve_top(game)
        self.cast_for(game, "C", first, [bear.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        self.assertFalse(game.state.stack)
        self.assertFalse(self.spawns(game))
        self.cast_for(game, "B", theft, [source.ref])
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[source.object_id].controller)
        self.cast_for(game, "C", last, [source.ref])
        self.resolve_top(game)
        self.assertIn(source.object_id, game.state.players["A"].zones["graveyard"])
        self.assertEqual(1, self.trigger_count(game, source))
        trigger, = game.state.stack
        self.assertEqual("B", trigger.controller)
        self.assertFalse(self.spawns(game))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.spend_spawn(game, "B")
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_ability_loss_preserves_devoid_then_color_effect_applies_and_bounce_is_not_death(self):
        game = self.session(65123913)
        source = self.add(game.engine, self.name)
        other = self.add(game.engine, self.name, ref="second-repurposer")
        before = self.add(game.engine, "Unsummon", zone="hand", ref="early-unsummon")
        strip = self.add(game.engine, "Dress Down", zone="hand")
        color = self.add(game.engine, "Thoughtlace", zone="hand")
        bounce = self.add(game.engine, "Unsummon", zone="hand")
        scenario.prepare_checkpoint(self, game, source, strip, color, bounce, mana={"C": 1, "U": 4})
        self.cast_for(game, "A", before, [other.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[other.object_id].zone)
        self.assertFalse(game.state.stack)
        self.assertFalse(self.spawns(game))
        self.cast_for(game, "A", strip)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.engine._effective_card_data(game.state.cards[source.object_id])["colors"])
        self.cast_for(game, "A", color, [source.ref])
        self.resolve_top(game)
        self.assertEqual(["U"], game.engine._effective_card_data(game.state.cards[source.object_id])["colors"])
        self.cast_for(game, "A", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertFalse(game.engine._effective_card_data(game.state.cards[source.object_id])["colors"])
        self.assertFalse(game.state.stack)
        self.assertFalse(self.spawns(game))
        self.replay(game, load=True)


class SourceCastAttackOptionalRemovalTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='optional-removal.sqlite3',
        sources=('bound-effect-program-cards.json', 'source-cast-attack-optional-removal-cards.json'),
        deck_name='Source cast and attack',
    )

    def powerstones(self, game):
        return [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token
                and "powerstone" in game.engine._effective_type_parts(card)[1]]

    def test_exact_source_result_has_two_distinct_public_subscriptions(self):
        card = self.db.lookup(CARD, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        cast, attack = [node for node in ir.faces[0].nodes if node.event in EVENTS]
        self.assertEqual((("spell.cast", "stack"), ("creature.attacks", "battlefield")),
                         ((cast.event, cast.active_zone), (attack.event, attack.active_zone)))
        self.assertNotEqual(cast.node_id, attack.node_id)
        self.assertEqual(cast.span, attack.span)
        self.assertEqual(card.oracle_text[cast.span.start:cast.span.end], cast.text)
        self.assertEqual(cast.effects, attack.effects)
        self.assertEqual(cast.target_schema, attack.target_schema)
        self.assertEqual({"zones": ["battlefield"], "categories": ["permanent"],
                          "types_none": ["land"], "up_to": 1}, cast.target_schema)
        creation = cast.effects[1]
        for changed in (
            {**creation, "tapped": 1},
            {**creation, "quantity": True},
            {**creation, "controller": "$controller"},
            {**creation, "characteristics": {**creation["characteristics"], "literal_token_name_version": True}},
        ):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                optional_target_result_payload_dependencies(changed)
        for old, new in (("attacks,", "blocks,"), ("one target", "two targets"),
                         ("a tapped Powerstone", "a Powerstone")):
            with self.subTest(changed=new):
                text = card.oracle_text.replace(old, new)
                self.assertNotEqual(card.oracle_text, text)
                self.assertTrue(compile_oracle_card(replace(card, oracle_text=text), **options).material_residuals)

    def test_original_cast_uses_current_target_controller_even_when_destruction_fails(self):
        game = self.session(65123901)
        add = self.add
        source = add(game.engine, CARD, zone="hand")
        protected = add(game.engine, "Darksteel Myr", seat="B")
        land = add(game.engine, "Wastes", seat="B")
        second = add(game.engine, "Grizzly Bears", seat="C")
        theft = add(game.engine, "Act of Treason", seat="C", zone="hand")
        add(game.engine, "Vedalken Orrery", seat="C")
        add(game.engine, "Mountain", seat="C")
        add(game.engine, "Mountain", seat="C", ref="second-theft-mana")
        add(game.engine, "Mountain", seat="C", ref="third-theft-mana")
        answer = add(game.engine, "Counterspell", seat="D", zone="hand")
        add(game.engine, "Island", seat="D", ref="first-counter-mana")
        add(game.engine, "Island", seat="D", ref="second-counter-mana")
        hidden = add(game.engine, "Unsummon", seat="D", zone="hand", ref="private-cast-result")
        self.assert_closed(game, source)
        generated = [program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                     if program.event in EVENTS]
        self.assertEqual(set(EVENTS), {program.event for program in generated})
        self.assertEqual(2, len({program.key for program in generated}))
        scenario.prepare_checkpoint(self, game, mana={"C": 8})
        self.cast(game, "A", source)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        for invalid in ([land.ref], [protected.ref, second.ref]):
            before = authoritative_state_hash(game.state)
            result = scenario.rejected_action(self, game.act, "pilot:A", {"action_id": "choose", "targets": invalid})
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.target(game, "A", [protected.ref])
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual("stack", game.state.cards[source.object_id].zone)
        self.cast(game, "C", theft, (protected.ref,))
        self.resolve_top(game)
        self.assertEqual("C", game.state.cards[protected.object_id].controller)
        spell, = (item for item in game.state.stack if item.kind == "spell")
        self.cast(game, "D", answer, (spell.ref,))
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(1, self.trigger_count(game, source))
        for seat in "ABC":
            self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[protected.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        token, = self.powerstones(game)
        self.assertEqual("C", token.controller)
        self.assertTrue(token.tapped)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_cast_may_announce_no_target_and_stale_target_gives_no_powerstone(self):
        for stale in (False, True):
            with self.subTest(stale=stale):
                game = self.session(65123902 + stale)
                source = self.add(game.engine, CARD, zone="hand")
                target = self.add(game.engine, "Grizzly Bears", seat="B")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                self.add(game.engine, "Island", seat="B")
                scenario.prepare_checkpoint(self, game, mana={"C": 8})
                self.cast(game, "A", source)
                self.target(game, "A", [target.ref] if stale else [])
                if stale:
                    self.cast(game, "B", bounce, (target.ref,))
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[target.object_id].zone)
                else:
                    self.assertEqual([], game.state.stack[-1].targets)
                self.assertIsNone(self.resolve(game))
                self.assertEqual([], self.powerstones(game))
                self.assertEqual("hand" if stale else "battlefield", game.state.cards[target.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
                self.replay(game, load=True)

    def test_unearth_does_not_cast_but_the_actual_attack_triggers_one_result(self):
        game = self.session(65123904)
        source = self.add(game.engine, CARD, zone="graveyard")
        other = self.add(game.engine, "Grizzly Bears", ref="callback-other-attacker")
        other.acquired_control_turn_count = -1
        target = self.add(game.engine, "Darksteel Citadel", seat="C")
        eligible = self.add(game.engine, "Grizzly Bears", seat="C", ref="attack-removal-target")
        scenario.prepare_checkpoint(self, game, mana={"C": 8})
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row["id"].startswith("activate:" + source.ref + ":"))
        command = {"action_id": offer["id"], "pay": "auto"}
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        returned = game.state.cards[source.object_id]
        self.assertEqual("battlefield", returned.zone)
        self.assertTrue(returned.unearthed)
        self.assertIn("trample", game.engine._combat_keywords(returned))
        self.assertEqual([], self.powerstones(game))
        self.attack(game, [(returned, "B"), (other, "D")])
        before = authoritative_state_hash(game.state)
        refused = scenario.rejected_action(self, game.act, "pilot:A", {"action_id": "choose", "targets": [target.ref]})
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.target(game, "A", [eligible.ref])
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[eligible.object_id].zone)
        token, = self.powerstones(game)
        self.assertEqual("C", token.controller)
        self.assertTrue(token.tapped)
        self.replay(game, load=True)
