"""Optional nonrepeating modes chosen during the placement of a combat trigger."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
import unittest
from unittest.mock import patch
from itertools import combinations

from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.replacement.immutable import thaw_value
from quorune.rules.modal_selection import OPTIONAL_COMBAT_TRIGGER_MODAL_CAPABILITY
from test_controller_creature_keyword_absence import register_card
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


ORIGINAL = "Rankle, Master of Pranks"
DRAGON = "Shadrix Silverquill"
PAIR = "trigger.begin_combat.modal_two_distinct_players"
PROFILE = "commander_review"


class OptionalCombatTriggerModeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="optional-combat-modes.sqlite3",
        sources=(
            "optional-combat-trigger-modes-cards.json", "pinned-ci-backfill-part-01-cards.json",
            "discard-result-negative-offset-cards.json", "announced-reinforce-cards.json",
            "cumulative-effect-cost-upkeep-cards.json", "fixed-distributed-token-cards.json",
            "announced-populate-cards.json", "event-player-optional-entry-loss-cards.json",
            "artists-talent-cards.json", "attached-destruction-set-cards.json",
            "fixed-mixed-zone-exile-cards.json", "combat-keyword-share-cards.json",
            "activated-self-transform-cards.json", "graveyard-mixed-target-cards.json",
            "commander-cast-quantity-cards.json",
        ),
        deck_name="Optional combat modes",
        land="Forest",
    )

    def ready(self, game, rankle, *, generic=2, companions=()):
        game.state.config.semantic_policy = "trusted_only"
        for card in (rankle, *companions):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": generic, "B": 2})
        self.cast(game, "A", rankle)
        self.resolve_top(game)

    def await_combat_modes(self, game, rankle):
        self.attack(game, [(rankle, "B")])
        self.until(game, lambda current: current.state.pending_decision.kind == "semantic.target")
        pending = game.state.pending_decision
        self.assertEqual(["A"], pending.actors)
        self.assertEqual(1, self.trigger_count(game, rankle))
        schema = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
        self.assertEqual((0, 0, 3), (schema["mode_count"], schema["min_modes"], schema["max_modes"]))
        self.assertEqual(["mode_1", "mode_2", "mode_3"], schema["legal_modes"])
        self.assertEqual([], schema["legal_refs"])
        return game.state.stack[-1].ref

    def act(self, game, seat, command):
        result = scenario.accepted_action(self, game.act, "pilot:" + seat, command)

    def reject(self, game, seat, command):
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def expect_apnap(self, game, seat, cards):
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual(("choice.apnap", [seat]), (pending.kind, pending.actors))
        ctx = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]
        self.assertEqual(1, ctx["count"])
        self.assertEqual({card.ref for card in cards}, set(ctx["options"]))
        return ctx["prior_public_choices"]

    def choose_card(self, game, seat, card):
        self.act(game, seat, {"action_id": "choose", "cards": [card.ref]})

    def activate(self, game, permanent, target):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = (item for item in actions if item["id"].startswith("activate:" + permanent.ref + ":"))
        self.act(game, "A", {"action_id": action["id"], "targets": [target], "pay": "auto"})
        self.resolve_top(game)

    def test_actual_all_modes_are_ordered_with_private_discard_and_simultaneous_sacrifice(self):
        game = self.session(700260301)
        for player in game.state.players.values():
            for object_id in tuple(player.zones["hand"]):
                game.engine.move_card(object_id, "library", log=False)
        rankle = self.add(game.engine, ORIGINAL, zone="hand")
        held = {seat: self.add(game.engine, "Forest", seat=seat, zone="hand", ref=f"rankle-private-held-{seat}")
                for seat in "ABC"}
        spare = self.add(game.engine, "Forest", zone="hand", ref="rankle-private-spare")
        creatures = {seat: self.add(game.engine, "Grizzly Bears", seat=seat, ref=f"rankle-creature-{seat}")
                     for seat in "ABC"}
        game.state.players["B"].life = 4
        self.ready(game, rankle)
        stack_ref = self.await_combat_modes(game, rankle)
        self.assertEqual(1, game.state.players["B"].life)
        self.assertEqual("hand", game.state.cards[held["A"].object_id].zone)
        self.reject(game, "B", {"action_id": "choose", "modes": ["mode_3"]})
        self.reject(game, "A", {"action_id": "choose", "modes": ["mode_3", "mode_3"]})
        self.reject(game, "A", {"action_id": "choose", "modes": ["mode_2"], "targets": ["B"]})
        game = self.replay(game, load=True)
        self.act(game, "A", {"action_id": "choose", "modes": ["mode_3", "mode_1", "mode_2"]})
        stack = game.state.stack[-1]
        self.assertEqual((stack_ref, ["mode_1", "mode_2", "mode_3"]), (stack.ref, list(stack.modes)))
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.expect_apnap(game, "A", [held["A"], spare])
        self.choose_card(game, "A", held["A"])
        game = self.replay(game, load=True)
        self.assertEqual({}, self.expect_apnap(game, "B", [held["B"]]))
        for seat in "BCD":
            foreign = json.dumps(game.packet("pilot:" + seat, full=True))
            self.assertNotIn(held["A"].ref, foreign)
            self.assertNotIn(spare.ref, foreign)
        self.choose_card(game, "B", held["B"])
        self.assertEqual({}, self.expect_apnap(game, "C", [held["C"]]))
        self.assertEqual(["hand"] * 3, [game.state.cards[card.object_id].zone for card in held.values()])
        self.assertEqual(1, game.state.players["B"].life)
        before = len(game.state.events)
        self.choose_card(game, "C", held["C"])

        self.expect_apnap(game, "A", [rankle, creatures["A"]])
        self.assertEqual(["graveyard"] * 3, [game.state.cards[card.object_id].zone for card in held.values()])
        self.assertEqual([39, 0, 39, 39], [game.state.players[seat].life for seat in "ABCD"])
        self.assertTrue(game.state.players["B"].in_game)
        self.assertEqual(list("ABCD"), [event.actor for event in game.state.events[before:] if event.code == "card.draw"])
        private_draw, = (event.details["objects"][0] for event in game.state.events[before:]
                         if event.code == "card.draw.private" and event.actor == "D")
        for seat in "ABC":
            self.assertNotIn(private_draw, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.choose_card(game, "A", creatures["A"])
        self.assertEqual([creatures["A"].ref], self.expect_apnap(game, "B", [creatures["B"]])["A"])
        self.choose_card(game, "B", creatures["B"])
        self.expect_apnap(game, "C", [creatures["C"]])
        self.assertEqual(["battlefield"] * 3, [game.state.cards[card.object_id].zone for card in creatures.values()])
        sacrificed = {game.state.cards[card.object_id].logical_object_id for card in creatures.values()}
        self.choose_card(game, "C", creatures["C"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(sacrificed, {fact.object_incarnation for fact in game.engine._current_turn_history("permanent_sacrificed")})
        self.assertEqual(["graveyard", "outside", "graveyard"],
                         [game.state.cards[card.object_id].zone for card in creatures.values()])
        self.assertFalse(game.state.players["B"].in_game)
        self.assertEqual("battlefield", game.state.cards[rankle.object_id].zone)
        self.replay(game, load=True)

    def test_actual_zero_modes_remove_the_pending_trigger_before_priority(self):
        game = self.session(700260302)
        rankle = self.add(game.engine, ORIGINAL, zone="hand")
        self.ready(game, rankle)
        ref = self.await_combat_modes(game, rankle)
        hand = [len(game.state.players[seat].zones["hand"]) for seat in "ABCD"]
        game = self.replay(game, load=True)
        self.act(game, "A", {"action_id": "choose", "modes": []})
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.assertFalse(any(item.ref == ref for item in game.state.stack))
        self.assertEqual(hand, [len(game.state.players[seat].zones["hand"]) for seat in "ABCD"])
        removed = [event.details for event in game.state.events if event.code == "stack.trigger.removed"
                   and event.details.get("stack") == ref]
        self.assertEqual([{"stack": ref, "reason": "no_modes_chosen"}], removed)
        self.assertEqual(37, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_actual_single_mode_stays_selected_after_source_leaves(self):
        game = self.session(700260305)
        rankle = self.add(game.engine, ORIGINAL, zone="hand")
        response = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        bear = self.add(game.engine, "Grizzly Bears", seat="C")
        self.add(game.engine, "Island", seat="B")
        self.ready(game, rankle, companions=(response,))
        ref = self.await_combat_modes(game, rankle)
        self.act(game, "A", {"action_id": "choose", "modes": ["mode_2"]})
        self.cast(game, "B", response, [rankle.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[rankle.object_id].zone)
        self.assertEqual(ref, game.state.stack[-1].ref)
        self.assertEqual(["mode_2"], list(game.state.stack[-1].modes))
        game = self.replay(game, load=True)
        before = len(game.state.events)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([39, 36, 39, 39], [game.state.players[seat].life for seat in "ABCD"])
        self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
        self.assertEqual(list("ABCD"), [event.actor for event in game.state.events[before:] if event.code == "card.draw"])
        self.replay(game, load=True)

    def test_actual_noncombat_player_and_combat_planeswalker_damage_offer_no_modes(self):
        for recipient_kind in ("player", "planeswalker"):
            with self.subTest(recipient_kind=recipient_kind):
                game = self.session(700260303 + (recipient_kind == "planeswalker"))
                rankle = self.add(game.engine, ORIGINAL, zone="hand")
                if recipient_kind == "player":
                    bow = self.add(game.engine, "Viridian Longbow")
                    self.ready(game, rankle, generic=5, companions=(bow,))
                    self.activate(game, bow, rankle.ref)
                    self.activate(game, rankle, "B")
                    self.assertEqual(39, game.state.players["B"].life)
                else:
                    walker = self.add(game.engine, "Jace Beleren", seat="B")
                    walker.counters["loyalty"] = 5
                    self.ready(game, rankle, companions=(walker,))
                    self.attack(game, [(rankle, walker.ref)])
                    self.until(game, lambda current: current.state.phase == "postcombat_main")
                    self.assertEqual(2, game.state.cards[walker.object_id].counters["loyalty"])
                self.assertEqual("priority", game.state.pending_decision.kind)
                self.assertEqual(0, self.trigger_count(game, rankle))
                self.replay(game, load=True)

    def test_complete_original_requires_untargeted_modes_and_exact_combat_authority(self):
        card = self.db.lookup(ORIGINAL, fuzzy=False)
        optional = OPTIONAL_COMBAT_TRIGGER_MODAL_CAPABILITY
        damage = "trigger.event.normalized_damage"
        for profile in self.registry.profiles:
            ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            static, trigger = ir.faces[0].nodes
            self.assertEqual(("flying", "haste"), static.mechanics)
            self.assertEqual(card.oracle_text.split("\n", 1)[1], card.oracle_text[trigger.span.start:trigger.span.end])
            self.assertTrue({optional, damage}.issubset(trigger.capability_dependencies))
        report, semantics = register_card(self.db, self.registry, ORIGINAL)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = (row for row in semantics.programs_for_oracle(card.oracle_id) if optional in row.capability_dependencies)
        for missing in (optional, damage):
            dependencies = tuple(key for key in program.capability_dependencies if key != missing)
            changed = replace(program, coverage=[], capability_dependencies=dependencies,
                              capability_closure=self.registry.closure(dependencies, profile=PROFILE).to_dict())
            bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(bound["strict"])
            self.assertIn(f"capability:undeclared_runtime_dependency:{missing}", bound["blockers"])
        replaced = thaw_value(program.event_condition)
        replaced["all"].pop(1)
        for changed in (replace(program, event_condition=replaced), replace(program, event="permanent.enter.self")):
            self.assertFalse(bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)["strict"])
        for text in (
            card.oracle_text.replace("combat damage", "damage"),
            card.oracle_text.replace("to a player", "to an opponent"),
            card.oracle_text.replace("Each player discards a card.", "Target player discards a card."),
            card.oracle_text.replace("choose any number", "choose any number. You may choose the same mode more than once."),
            card.oracle_text.split("\n", 2)[-1],
        ):
            changed = replace(card, oracle_text=text)
            self.assertNotEqual("exact", compile_oracle_card(changed, capability_registry=self.registry).status)

    def combat_world(self, seed, *companions, controller="A"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        dragon = self.add(game.engine, DRAGON, seat=controller)
        dragon.acquired_control_turn_count = -1
        cards = [
            self.add(game.engine, name, seat=seat, zone=zone[0] if zone else "battlefield", ref=f"combat-{i}")
            for i, (name, seat, *zone) in enumerate(companions)
        ]
        return game, dragon, cards

    def begin_modes(self, game, source):
        scenario.prepare_checkpoint(self, game, source, mana={})
        self.until(game, lambda g: g.state.pending_decision.kind == "semantic.target")
        self.assertEqual(["A"], game.state.pending_decision.actors)
        self.assertEqual(1, self.trigger_count(game, source))
        return game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]

    def choose_pair(self, game, modes, players):
        # APNAP can put a later player's trigger above the one being announced.
        ref = game.packet("pilot:A", full=True)["decision"]["ctx"]["stack"]
        self.act(game, "A", {"action_id": "choose", "modes": list(modes), "targets": list(players)})
        item, = (row for row in game.state.stack if row.ref == ref)
        self.assertEqual(sorted(modes), list(item.modes))
        self.assertEqual(list(players), list(item.targets))
        self.assertEqual("priority", game.state.pending_decision.kind)
        return item

    @staticmethod
    def inklings(game):
        return [card for card in game.state.cards.values()
                if card.zone == "battlefield" and card.is_token and card.printed_name == "Inkling Token"]

    def test_combatmodes_original_and_complete_lowering(self):
        card = self.db.lookup(DRAGON, fuzzy=False)
        self.assertEqual(("2143f413-7baa-4fd6-a7ca-32f52bfa553f", "{3}{W}{B}", "2", "5"),
                         (card.oracle_id, card.mana_cost, card.power, card.toughness))
        self.assertEqual("Legendary Creature \u2014 Elder Dragon", card.type_line)
        for profile in self.registry.profiles:
            ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            keywords, trigger = ir.faces[0].nodes
            self.assertEqual(("flying", "double strike"), keywords.mechanics)
            self.assertTrue(trigger.lowerable)
            self.assertEqual("step.begin", trigger.event)
            self.assertEqual(card.oracle_text.split("\n", 1)[1], card.oracle_text[trigger.span.start:trigger.span.end])
            self.assertIn(PAIR, trigger.capability_dependencies)
            self.assertEqual([["create_token"], ["draw", "lose_life"], ["place_counters_on_set"]],
                             [[e["op"] for e in mode["effects"]] for mode in trigger.target_schema["modes"].values()])

    def test_combatmodes_malformed_neighbors(self):
        card = self.db.lookup(DRAGON, fuzzy=False)
        lines = card.oracle_text.splitlines()
        for text in (
            *("\n".join(lines[:i] + lines[i+1:]) for i in range(1, 5)),
            "\n".join(lines + [lines[-1]]), "\n".join(lines[:2] + lines[2:][::-1]),
            card.oracle_text.replace("different player", "different opponent"),
            card.oracle_text.replace("on your turn", "on each turn"),
            card.oracle_text.replace("choose two", "choose up to two"),
            card.oracle_text.replace("Inkling", "Spirit"), card.oracle_text.replace("loses 1", "gains 1"),
            card.oracle_text.replace("they control", "you control"),
        ):
            with self.subTest(text=text):
                changed = compile_oracle_card(replace(card, oracle_text=text), capability_registry=self.registry)
                self.assertNotEqual("exact", changed.status)

    def test_combatmodes_source_and_dependency_controls(self):
        report, semantics = register_card(self.db, self.registry, DRAGON)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        card = self.db.lookup(DRAGON, fuzzy=False)
        program, = (row for row in semantics.programs_for_oracle(card.oracle_id) if PAIR in row.capability_dependencies)

        def deny(row):
            self.assertFalse(bind_semantic_program_runtime(
                row, capability_registry=self.registry, profile=PROFILE,
            )["strict"])

        for missing in (PAIR, "trigger.placement.apnap", "target.revalidate_resolution", "life.change.effect",
                        "token.creation.fixed_definition", "zone.draw.library_to_hand",
                        "counter.producer.fixed_permanent_set_effect", "choice.modal.fixed_nonrepeating"):
            with self.subTest(missing=missing):
                deps = tuple(c for c in program.capability_dependencies if c != missing)
                deny(replace(program, capability_dependencies=deps,
                             capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict()))
        deny(replace(program, event="damage.dealt.self"))
        deny(replace(program, event_condition=None))
        deny(replace(program, active_zone="graveyard"))
        for path, value in (
            (("globally_distinct",), False), (("legal_mode_counts",), [0, 1, 2]),
            (("modes", "mode_1", "effects", 0, "target"), "$controller"),
            (("modes", "mode_2", "effects", 1, "amount"), True),
            (("modes", "mode_2", "effects", 0, "private"), False),
            (("modes", "mode_3", "effects", 0, "distinct_player_pair_version"), 2),
            (("modes", "mode_3", "effects", 0, "set", "target_controller"), "$controller"),
        ):
            schema = thaw_value(program.target_schema)
            branch = schema
            for part in path[:-1]:
                branch = branch[part]
            branch[path[-1]] = value
            deny(replace(program, target_schema=schema))

    def test_combatmodes_distinct_player_offer_and_command(self):
        from copy import deepcopy
        from runtime_assertion_support import make_duel_session

        duel = make_duel_session(self.db, {seat: deepcopy(self.deck) for seat in "AB"}, 7203099)
        dragon = self.add(duel.engine, DRAGON)
        offer = self.begin_modes(duel, dragon)
        self.assertEqual({"A", "B"}, set(offer["legal_refs"]))
        self.reject(duel, "A", {"action_id": "choose", "modes": ["mode_1", "mode_2"], "targets": ["B", "B"]})
        self.choose_pair(duel, ("mode_1", "mode_2"), "BA")
        self.resolve_top(duel)
        self.assertEqual(["B"], [token.controller for token in self.inklings(duel)])

        for protected in ((), ("B", "C")):
            game, dragon, _ = self.combat_world(
                7203100 + len(protected), *(("Leyline of Sanctity", seat) for seat in protected),
            )
            schema = self.begin_modes(game, dragon)
            self.assertEqual([0, 2], schema["legal_mode_counts"])
            self.assertTrue(schema["globally_distinct"])
            self.assertEqual(["mode_1", "mode_2", "mode_3"], schema["legal_modes"])
            for key, mode in schema["mode_schemas"].items():
                group, = mode["groups"]
                self.assertEqual((1, 1), (group["min"], group["max"]))
                self.assertEqual(set("ABCD") - set(protected), set(group["legal_refs"]))
            for other in ("A", *protected, "E"):
                self.reject(game, "A", {"action_id": "choose", "modes": ["mode_1", "mode_2"],
                                        "targets": ["A", other]})
            self.choose_pair(game, ("mode_1", "mode_2"), "AD")
            self.resolve_top(game)
            self.assertEqual(["A"], [c.controller for c in self.inklings(game)])
            self.assertEqual(39, game.state.players["D"].life)

    def test_combatmodes_invalid_modal_commands(self):
        game, dragon, _ = self.combat_world(7203110)
        self.begin_modes(game, dragon)
        for modes, refs in (
            ([], ["A"]), (["mode_1"], ["B"]), (["mode_1", "mode_1"], ["A", "B"]),
            (["mode_1", "mode_2", "mode_3"], ["A", "B", "C"]), (["mode_4", "mode_1"], ["B", "C"]),
            (["mode_2", "mode_3"], ["C"]), (["mode_1", "mode_3"], ["C", "D", "A"]),
            (["mode_1", "mode_3"], [{"group": "mode_1_target_1", "ref": "B"},
                                    {"group": "mode_2_target_1", "ref": "C"}]),
        ):
            with self.subTest(modes=modes, refs=refs):
                self.reject(game, "A", {"action_id": "choose", "modes": modes, "targets": refs})
        self.choose_pair(game, ("mode_2", "mode_3"), "CB")

    def test_combatmodes_decline_and_insufficient_targets(self):
        game, dragon, _ = self.combat_world(7203111)
        self.begin_modes(game, dragon)
        self.act(game, "A", {"action_id": "choose", "modes": []})
        self.assertEqual(0, self.trigger_count(game, dragon))
        self.assertFalse(self.inklings(game))
        self.assertEqual(40, game.state.players["A"].life)
        game, dragon, _ = self.combat_world(
            7203112, ("Solitary Confinement", "B"), ("Leyline of Sanctity", "C"), ("Leyline of Sanctity", "D"),
        )
        scenario.prepare_checkpoint(self, game, dragon, mana={})
        self.until(game, lambda g: g.state.pending_decision.kind in {"semantic.target", "combat.attackers"})
        if game.state.pending_decision.kind == "semantic.target":
            schema = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
            self.assertEqual([0], schema["legal_mode_counts"])
            self.act(game, "A", {"action_id": "choose", "modes": []})
        self.assertEqual(0, self.trigger_count(game, dragon))
        self.assertFalse(self.inklings(game))

    def test_combatmodes_all_pairs_and_printed_order(self):
        from quorune.rules.modal_selection import bind_player_pair_instruction

        for i, pair in enumerate(combinations(("mode_1", "mode_2", "mode_3"), 2)):
            for reverse in (False, True):
                with self.subTest(pair=pair, reverse=reverse):
                    game, dragon, (bear,) = self.combat_world(7203120 + 2*i + reverse, ("Grizzly Bears", "C"))
                    self.begin_modes(game, dragon)
                    self.choose_pair(game, pair[::-1] if reverse else pair, "BC")
                    with patch("quorune.rules.modal_selection.bind_player_pair_instruction",
                               wraps=bind_player_pair_instruction) as binding:
                        self.resolve_top(game)
                    expected = {"mode_1": ["create_token"], "mode_2": ["draw", "lose_life"],
                                "mode_3": ["place_counters_on_set"]}
                    self.assertEqual([op for key in pair for op in expected[key]],
                                     [call.args[2]["op"] for call in binding.call_args_list])
                    self.assertEqual(["B"] if "mode_1" in pair else [], [c.controller for c in self.inklings(game)])
                    self.assertEqual(39 if pair[0] == "mode_2" else 40, game.state.players["B"].life)
                    self.assertEqual(39 if pair[1] == "mode_2" else 40, game.state.players["C"].life)
                    self.assertEqual(int("mode_3" in pair), game.state.cards[bear.object_id].counters.get("+1/+1", 0))

    def test_combatmodes_authority_and_privacy(self):
        game, dragon, (hidden,) = self.combat_world(7203130, ("Forest", "D", "hand"))
        self.begin_modes(game, dragon)
        command = {"action_id": "choose", "modes": ["mode_1", "mode_2"], "targets": ["A", "B"]}
        for seat in "BCD":
            self.reject(game, seat, command)
        for seat in "ABC":
            self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        for session in (game, self.replay(game, load=True)):
            decision = session.packet("pilot:A", full=True)["decision"]
            self.assertEqual("semantic.target", decision["kind"])
            spectator = session.packet("spectator", full=True)
            self.assertIsNone(spectator["decision"])
            visible = json.dumps(spectator)
            self.assertNotIn(decision["cap"], visible)
            self.assertNotIn(hidden.ref, visible)
        self.act(game, "A", command)
        self.reject(game, "A", command)
        self.assertEqual(1, self.trigger_count(game, dragon))

    def test_combatmodes_inkling_recipient_characteristics(self):
        game, dragon, _ = self.combat_world(7203131)
        self.begin_modes(game, dragon)
        self.choose_pair(game, ("mode_1", "mode_3"), "BA")
        self.resolve_top(game)
        token, = self.inklings(game)
        self.assertEqual(("B", "B", False), (token.owner, token.controller, token.tapped))
        data = game.engine._effective_card_data(token)
        self.assertTrue(token.is_token)
        self.assertEqual("Token Creature \u2014 Inkling", game.engine._copyable_characteristics(token)["type_line"])
        self.assertEqual("Creature \u2014 Inkling", data["type_line"])
        self.assertEqual({"W", "B"}, set(data["colors"]))
        self.assertEqual((2, 1), tuple(game.engine._numeric_stat(token.object_id, stat) for stat in ("power", "toughness")))
        self.assertIn("flying", game.engine._combat_keywords(token))
        self.assertNotIn("double strike", game.engine._combat_keywords(token))
        for seat in "ABCD":
            self.assertIn(token.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.replay(game, load=True)

    def test_combatmodes_token_replacements_and_observers(self):
        for seat, expected in (("A", 1), ("B", 2)):
            game, dragon, (_, warden) = self.combat_world(
                7203132 + expected, ("Anointed Procession", seat), ("Soul Warden", "D"),
            )
            self.begin_modes(game, dragon)
            self.choose_pair(game, ("mode_1", "mode_3"), "BC")
            self.resolve_top(game)
            self.assertEqual(["B"] * expected, [t.controller for t in self.inklings(game)])
            created = [e for e in game.state.events if e.code == "token.create"]
            self.assertEqual(1, len(created))
            self.assertCountEqual([t.ref for t in self.inklings(game)], created[0].details["objects"])
            self.until(game, lambda g: self.trigger_count(g, warden) == expected)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(40 + expected, game.state.players["D"].life)

        from quorune import token_creation
        from quorune.replacement.model import ReplacementClass, ReplacementEffect
        from quorune.replacement.operations import ReplaceCreatureTokenDefinition

        # CR 111.5 prevents creation if a replacement would create an instant.
        game, dragon, _ = self.combat_world(7203133)
        self.begin_modes(game, dragon)
        self.choose_pair(game, ("mode_1", "mode_2"), "BC")
        prevention = ReplacementEffect(
            effect_id="fixture:no-token", source_id="fixture:prevent", event_kind="token.create",
            replacement_class=ReplacementClass.OTHER, conditions={"event_controller": {"eq": "B"}},
            operations=(ReplaceCreatureTokenDefinition(
                "Forbidden", {"type_line": "Token Instant Creature \u2014 Inkling", "power": "2", "toughness": "1"},
                "fixture:definition", "fixture:prevent",
            ),),
        )
        collect = token_creation._token_replacement_effects
        with patch.object(token_creation, "_token_replacement_effects", side_effect=lambda *a: (*collect(*a), prevention)):
            self.resolve_top(game)
        self.assertFalse(any(c.is_token for c in game.state.cards.values()))
        self.assertEqual(39, game.state.players["C"].life)

    def test_combatmodes_private_draw_then_life_loss(self):
        game, dragon, _ = self.combat_world(7203135)
        self.begin_modes(game, dragon)
        self.choose_pair(game, ("mode_2", "mode_3"), "CA")
        start = len(game.state.events)
        self.resolve_top(game)
        events = game.state.events[start:]
        codes = [e.code for e in events]
        self.assertLess(codes.index("card.draw"), codes.index("effect.life"))
        self.assertNotIn("damage.dealt", codes)
        self.assertEqual(39, game.state.players["C"].life)
        drawn, = [e.details["objects"][0] for e in events if e.code == "card.draw.private" and e.actor == "C"]
        for seat in "ABD":
            self.assertNotIn(drawn, json.dumps(game.packet("pilot:" + seat, full=True)))
        for session in (game, self.replay(game, load=True)):
            self.assertIn(drawn, json.dumps(session.packet("pilot:C", full=True)))
            self.assertNotIn(drawn, json.dumps(session.packet("spectator", full=True)))

    def test_combatmodes_draw_replacements_and_empty_library(self):
        for index, name in enumerate(("Notion Thief", "Platinum Emperion", None)):
            with self.subTest(name=name):
                companions = [] if not name else [(name, "D" if index == 0 else "B")]
                game, dragon, _ = self.combat_world(7203136 + index, *companions)
                if name is None:
                    for oid in tuple(game.state.players["B"].zones["library"]):
                        game.engine.move_card(oid, "graveyard", log=False)
                self.begin_modes(game, dragon)
                self.choose_pair(game, ("mode_2", "mode_3"), "BA")
                start = len(game.state.events)
                self.resolve_top(game)
                draws = [e.actor for e in game.state.events[start:] if e.code == "card.draw"]
                self.assertEqual([["D"], ["B"], []][index], draws)
                self.assertEqual(1, game.state.cards[dragon.object_id].counters["+1/+1"])
                self.assertEqual(index != 2, game.state.players["B"].in_game)
                if name is not None:
                    self.assertEqual(39 if index == 0 else 40, game.state.players["B"].life)

    def test_combatmodes_empty_army_and_current_control(self):
        game, dragon, (bear, bounce, _) = self.combat_world(
            7203140, ("Grizzly Bears", "C"), ("Unsummon", "B", "hand"), ("Island", "B"),
        )
        self.begin_modes(game, dragon)
        self.choose_pair(game, ("mode_1", "mode_3"), "BC")
        self.cast(game, "B", bounce, [bear.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[bear.object_id].zone)
        self.assertFalse(game.state.cards[dragon.object_id].counters)
        self.assertEqual(["B"], [token.controller for token in self.inklings(game)])
        self.replay(game, load=True)

        game, dragon, (sailor, _, theft, bear) = self.combat_world(
            7203146, ("Spectral Sailor", "C", "hand"), ("Island", "C"),
            ("Word of Seizing", "C", "hand"), ("Grizzly Bears", "B"),
        )
        for index in range(5):
            self.add(game.engine, "Mountain", seat="C", ref=f"theft-{index}")
        self.begin_modes(game, dragon)
        self.choose_pair(game, ("mode_2", "mode_3"), "BC")
        self.cast(game, "C", sailor)
        self.resolve_top(game)
        self.cast(game, "C", theft, [bear.ref])
        self.assertIsNone(self.resolve(game))
        for card in (bear, sailor):
            live = game.state.cards[card.object_id]
            self.assertEqual(("C", 1), (live.controller, live.counters["+1/+1"]))
        self.replay(game, load=True)

    def test_combatmodes_counter_replacements_and_batch(self):
        from quorune.attachments import attach_objects
        from quorune.counter_placement_sets import place_counters

        for i, (modifier, count) in enumerate((("Doubling Season", 2), ("Solemnity", 0))):
            game, dragon, cards = self.combat_world(
                7203141 + i, (modifier, "C"), ("Grizzly Bears", "C"), ("Troll Ascetic", "C"),
                ("Forest", "C"), ("Grizzly Bears", "B"), ("Lightning Greaves", "C"),
            )
            greaves = cards.pop()
            attach_objects(game.state.cards, greaves, cards[1], source_timestamp=greaves.zone_timestamp,
                           players=game.state.players)
            game.state.extra_combat_phases = 1
            self.begin_modes(game, dragon)
            self.choose_pair(game, ("mode_1", "mode_2"), "CD")
            self.resolve_top(game)
            self.until(game, lambda g: g.state.pending_decision.kind == "semantic.target")
            tokens = self.inklings(game)
            self.assertEqual(2 if i == 0 else 1, len(tokens))
            self.choose_pair(game, ("mode_2", "mode_3"), "BC")
            with patch("quorune.counter_placement_sets.place_counters", wraps=place_counters) as commit:
                self.resolve_top(game)
            commit.assert_called_once()
            batch = commit.call_args.args[1]
            self.assertEqual({card.object_id for card in cards[1:3] + tokens}, {req.subject_id for req in batch})
            self.assertEqual([count] * len(tokens), [game.state.cards[t.object_id].counters.get("+1/+1", 0)
                                                     for t in tokens])
            self.assertEqual({"C"}, {req.placing_player for req in batch})
            self.assertEqual([0, count, count, 0, 0], [
                game.state.cards[card.object_id].counters.get("+1/+1", 0) for card in cards
            ])
            self.replay(game, load=True)

    def test_combatmodes_own_turn_and_extra_combats(self):
        game, dragon, (other,) = self.combat_world(7203143, (DRAGON, "B"))
        game.state.extra_combat_phases = 1
        self.begin_modes(game, dragon)
        turn = game.state.turn_sequence
        for number in (1, 2):
            if number == 2:
                self.until(game, lambda g: g.state.pending_decision.kind == "semantic.target")
            self.assertEqual((turn, number), (game.state.turn_sequence, game.state.turn_history.combat_phases_begun))
            self.assertEqual((1, 0), (self.trigger_count(game, dragon), self.trigger_count(game, other)))
            self.act(game, "A", {"action_id": "choose", "modes": []})
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

        game, dragon, (theft,) = self.combat_world(7203147, ("Word of Seizing", "A", "hand"), controller="B")
        scenario.prepare_checkpoint(self, game, dragon, mana={"C": 3, "R": 2})
        self.cast(game, "A", theft, [dragon.ref])
        self.resolve_top(game)
        self.until(game, lambda g: g.state.step == "beginning_combat")
        self.assertEqual(["A"], game.state.pending_decision.actors)
        self.assertEqual(1, self.trigger_count(game, dragon))
        self.act(game, "A", {"action_id": "choose", "modes": []})
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        self.assertEqual(0, self.trigger_count(game, dragon))

        game, dragon, _ = self.combat_world(7203148)
        scenario.prepare_checkpoint(self, game, dragon, active="B", actor="B")
        self.until(game, lambda g: g.state.step == "beginning_combat")
        self.assertFalse(game.state.stack)
        self.assertEqual(0, self.trigger_count(game, dragon))
        late = self.add(game.engine, DRAGON, seat="B", ref="late-entry")
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        self.assertEqual(0, self.trigger_count(game, late))

    def test_combatmodes_apnap_and_source_lifetime(self):
        game, dragon, (angel,) = self.combat_world(7203145, ("Angelic Skirmisher", "B"))
        self.begin_modes(game, dragon)
        self.choose_pair(game, ("mode_1", "mode_2"), "AB")
        self.assertEqual([dragon.object_id, angel.object_id], [row.source_object_id for row in game.state.stack])
        self.assertEqual(["A", "B"], [row.controller for row in game.state.stack])

        game, dragon, (bounce, _) = self.combat_world(
            7203144, ("Unsummon", "B", "hand"), ("Island", "B"),
        )
        self.begin_modes(game, dragon)
        original = self.choose_pair(game, ("mode_1", "mode_2"), "CD")
        self.cast(game, "B", bounce, [dragon.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[dragon.object_id].zone)
        self.assertEqual(original.ref, game.state.stack[-1].ref)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(["C"], [t.controller for t in self.inklings(game)])
        self.assertEqual(39, game.state.players["D"].life)

    def test_combatmodes_flying_and_double_strike(self):
        for case in ("reach", "unblocked", "removed"):
            with self.subTest(case=case):
                game, dragon, (bear, spider, bounce, _) = self.combat_world(
                    7203150 + len(case), ("Grizzly Bears", "B"), ("Giant Spider", "B"),
                    ("Unsummon", "B", "hand"), ("Island", "B"),
                )
                self.begin_modes(game, dragon)
                self.act(game, "A", {"action_id": "choose", "modes": []})
                self.attack(game, [(dragon, "B")])
                self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
                self.reject(game, "B", {"action_id": "block", "blocks": {bear.ref: [dragon.ref]}})
                self.act(game, "B", {"action_id": "block", "blocks": {spider.ref: [dragon.ref]} if case == "reach" else {}})
                if case != "reach":
                    self.until(game, lambda g: g.state.players["B"].life == 38)
                    if case == "removed":
                        self.cast(game, "B", bounce, [dragon.ref])
                        self.resolve_top(game)
                self.until(game, lambda g: g.state.phase == "postcombat_main")
                self.assertEqual({"reach": 40, "unblocked": 36, "removed": 38}[case], game.state.players["B"].life)
                self.assertEqual(0, self.trigger_count(game, dragon))
                self.replay(game, load=True)

    def test_combatmodes_one_or_all_targets_illegal(self):
        for lost in ("B", "C", "BC"):
            with self.subTest(lost=lost):
                game, dragon, _ = self.combat_world(7203160 + len(lost))
                self.begin_modes(game, dragon)
                item = self.choose_pair(game, ("mode_1", "mode_2"), "BC")
                # Arrange a change in target protection before the priority cycle ends.
                for seat in lost:
                    self.add(game.engine, "Leyline of Sanctity", seat=seat, ref="protection-" + seat)
                start = len(game.state.events)
                self.resolve_top(game)
                self.assertNotIn(item.ref, [row.ref for row in game.state.stack])
                self.assertEqual([] if "B" in lost else ["B"], [c.controller for c in self.inklings(game)])
                self.assertEqual(40 if "C" in lost else 39, game.state.players["C"].life)
                self.assertEqual(40, game.state.players["A"].life)
                self.assertEqual([] if "C" in lost else ["C"],
                                 [e.actor for e in game.state.events[start:] if e.code == "card.draw"])

    def test_combatmodes_copy_and_retarget(self):
        from quorune.replacement.immutable import FrozenMap
        from quorune.rules.modal_selection import distinct_player_pair_matches, distinct_player_pair_schema

        mixed = dict(FrozenMap(distinct_player_pair_schema()))
        self.assertTrue(distinct_player_pair_matches(mixed))
        self.assertFalse(distinct_player_pair_matches({**mixed, "globally_distinct": 1}))

        game, dragon, (copier, _, _) = self.combat_world(
            7203163, ("Strionic Resonator", "A"), ("Forest", "A"), ("Forest", "A"),
        )
        self.begin_modes(game, dragon)
        original = self.choose_pair(game, ("mode_1", "mode_2"), "BC")
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = (row for row in actions if row["id"].startswith("activate:" + copier.ref + ":"))
        self.act(game, "A", {"action_id": action["id"], "targets": [original.ref], "pay": "auto"})
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.reject(game, "A", {"action_id": "choose", "targets": ["D", "D"]})
        self.act(game, "A", {"action_id": "choose", "targets": ["D", "A"]})
        copy = game.state.stack[-1]
        self.assertNotEqual(original.ref, copy.ref)
        self.assertEqual(["mode_1", "mode_2"], list(copy.modes))
        self.assertEqual(["D", "A"], list(copy.targets))
        self.resolve_top(game)
        self.assertEqual(["B", "C"], list(game.state.stack[-1].targets))
        self.resolve_top(game)
        self.assertCountEqual(["D", "B"], [c.controller for c in self.inklings(game)])
        self.assertEqual([39, 40, 39, 40], [game.state.players[s].life for s in "ABCD"])
        self.replay(game, load=True)

    def test_combatmodes_rollback_and_replay(self):
        game, dragon, _ = self.combat_world(7203164)
        self.begin_modes(game, dragon)
        game = self.replay(game, load=True)
        self.choose_pair(game, ("mode_1", "mode_2"), "BC")
        for _ in range(3):
            self.act(game, game.state.pending_decision.actors[0], {"action_id": "pass"})
        before = authoritative_state_hash(game.state)
        with patch("quorune.effect_runtime.life_effects._apply_lose_life",
                   side_effect=GameRuleError("injected after the private draw")):
            result = game.act(game.pending_principals()[0], {"action_id": "pass"})
        self.assertFalse(result.ok)
        self.assertIn("injected after the private draw", result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertFalse(self.inklings(game))
        self.resolve_top(game)
        self.assertEqual(1, len(self.inklings(game)))
        self.assertEqual(39, game.state.players["C"].life)
        self.replay(game, load=True)
