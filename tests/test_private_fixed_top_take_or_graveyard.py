"""Native witnesses for private top-card selection and its alternative destinations."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
import unittest

from inherited_composition_fixture import SelectedCatalogFixture
from native_database_fixture import native_database_setup
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.linked_library_imprint_model import uses_library_imprint_selection
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.library_selection_capability_shapes import (
    PRIVATE_FIXED_TOP_TAKE_OR_GRAVEYARD_CAPABILITY,
    validate_private_fixed_top_take_or_graveyard,
)
from runtime_assertion_support import assert_rejected_action_preserves_state_hash

PROFILE = "commander_review"


class PrivateFixedTopTakeOrGraveyardTests(SelectedCatalogFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="private-fixed-top-take-or-graveyard.sqlite3",
        sources=("private-fixed-top-take-or-graveyard-cards.json",),
        deck_name="Native private top card",
        land="Forest",
    )

    def begin(self, game, *cards, mana=None):
        for card in cards:
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        for seat, pool in (mana or {}).items():
            game.state.players[seat].mana_pool.update(pool)
        scenario.prepare_checkpoint(self, game)

    def reject(self, game, seat, command):
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def act(self, game, seat, command):
        result = scenario.accepted_action(self, game.act, "pilot:" + seat, command)

    def assert_hidden_from_opponents(self, game, top):
        current = game.state.cards[top.object_id]
        for seat in "BCD":
            packet = json.dumps(game.packet("pilot:" + seat, full=True))
            self.assertNotIn(top.ref, packet)
            self.assertNotIn(current.ref, packet)

    def private_offer(self, game, source, top, *, matches):
        self.assertEqual(1, self.trigger_count(game, source))
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        visible = game.packet("pilot:A", full=True)["decision"]
        looked, = visible["ctx"]["objects"]
        self.assertEqual((top.ref, top.printed_name), (looked["id"], looked["name"]))
        action, = visible["legal_actions"]
        schema = action["choice_schema"]
        self.assertEqual("choice", schema["field"])
        expected = (("reveal_and_take",) if matches else ()) + ("put_into_graveyard", "keep")
        self.assertEqual(expected, tuple(schema["legal_values"]))
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        self.assert_hidden_from_opponents(game, top)
        return action["id"]

    def choose_top(self, game, action, choice):
        command = {"action_id": action, "choice": choice}
        self.reject(game, "B", command)
        game = self.replay(game, load=True)
        before = len(game.state.events)
        self.act(game, "A", command)
        self.assertIsNone(self.resolve(game))
        if choice == "put_into_graveyard":
            self.assertFalse(any(event.code == "library.look" for event in game.state.events[before:]))
        return game

    def assert_take(self, game, top):
        self.assertEqual("hand", game.state.cards[top.object_id].zone)
        self.assertIn(top.object_id, game.state.players["A"].zones["hand"])
        self.assertEqual(set("ABCD"), set(game.state.cards[top.object_id].revealed_to))

    def assert_kept(self, game, top):
        self.assertEqual("library", game.state.cards[top.object_id].zone)
        self.assertEqual(top.object_id, game.state.players["A"].zones["library"][-1])
        self.assert_hidden_from_opponents(game, top)

    def test_mandatory_bottom_is_distinct_from_an_optional_graveyard_or_keep(self):
        self.use_selected_catalog()
        card = self.db.lookup("Vivien's Grizzly", fuzzy=False)
        self.assertEqual("6dbd0764-4bfe-4a58-905d-aeee70ceb798", card.oracle_id)
        for options in ({}, {"capability_profile": PROFILE}):
            ir = compile_oracle_card(card, capability_registry=self.registry, **options)
            self.assertEqual("exact", ir.status)
            self.assertFalse(ir.material_residuals)
            activation, = (node for node in ir.faces[0].nodes if node.event == "activate")
            self.assertEqual(card.oracle_text, activation.text)
            self.assertIn("library.select.fixed_controller", activation.capability_dependencies)
            effect, = activation.effects
            self.assertEqual(("fixed_library_selection", 1, False, True, "up_to_matching", 0, 1,
                              "library_bottom", "chosen"),
                             tuple(effect[key] for key in ("op", "look_count", "public_reveal",
                                   "selected_reveal", "selection_policy", "minimum", "maximum",
                                   "remainder_destination", "remainder_order")))
        for old, new in (("put it on the bottom", "you may put it on the bottom"),
                         ("put it on the bottom", "put it on the top"),
                         ("your library", "their library"), ("you may reveal", "you must reveal")):
            with self.subTest(changed=new):
                changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
                self.assertTrue(compile_oracle_card(changed, capability_registry=self.registry,
                                                    capability_profile=PROFILE).material_residuals)

    def activation_actions(self, game, source):
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return [row["id"] for row in actions if row["id"].startswith("activate:" + source.ref + ":")]

    def test_paid_singleton_selection_and_mandatory_bottom_are_private_and_replayable(self):
        self.use_selected_catalog()
        for index, (name, take) in enumerate((("Grizzly Bears", True), ("Jace Beleren", True),
                                              ("Grizzly Bears", False), ("Forest", False), (None, False))):
            with self.subTest(top=name, take=take):
                game = self.session(61598010 + index)
                source = self.add(game.engine, "Vivien's Grizzly")
                other = self.add(game.engine, "Grizzly Bears", ref="other-source")
                if name is None:
                    for oid in tuple(game.state.players["A"].zones["library"]):
                        game.engine.move_card(oid, "graveyard", reason="Prepare empty-library boundary",
                                              log=False, semantic_events=False)
                else:
                    below = self.add(game.engine, "Grizzly Bears", zone="library", ref="below-singleton")
                    top = self.add(game.engine, name, zone="library", ref="private-singleton")
                    for hidden in (below, top):
                        hidden.known_to = []
                        hidden.revealed_to = []
                response = self.add(game.engine, "Murder", seat="B", zone="hand")
                self.begin(game, source, response, mana={"A": {"G": 1, "C": 3}, "B": {"B": 2, "C": 1}})
                before = list(game.state.players["A"].zones["library"])
                hand = list(game.state.players["A"].zones["hand"])
                action, = self.activation_actions(game, source)
                command = {"action_id": action, "pay": "auto"}
                self.reject(game, "B", command)
                self.reject(game, "A", {**command, "action_id": action.replace(source.ref, other.ref)})
                self.act(game, "A", command)
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                self.assertFalse(game.state.cards[source.object_id].tapped)
                ability, = game.state.stack
                self.assertEqual(("activated_ability", source.object_id, "A", []),
                                 (ability.kind, ability.source_object_id, ability.controller, ability.targets))
                self.assertEqual(before, game.state.players["A"].zones["library"])
                self.priority(game, "A")
                self.assertFalse(self.activation_actions(game, source))
                self.reject(game, "A", command)
                if name is None:
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual([], game.state.players["A"].zones["library"])
                    self.assertEqual(hand, game.state.players["A"].zones["hand"])
                    self.replay(game, load=True)
                    continue
                self.assertNotIn(top.ref, json.dumps(game.packet("pilot:A", full=True)))
                self.cast_for(game, "B", response, [source.ref])
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                self.assertEqual(before, game.state.players["A"].zones["library"])
                pending = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                game = self.replay(game, load=True)
                visible = game.packet("pilot:A", full=True)["decision"]
                looked, = visible["ctx"]["objects"]
                self.assertEqual((top.ref, name), (looked["id"], looked["name"]))
                self.assertNotIn(below.ref, json.dumps(visible))
                self.assert_hidden_from_opponents(game, top)
                for seat in "BCD":
                    self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
                select = {"action_id": "choose", "cards": {"hand": [top.ref], "bottom": []}}
                bottom = {"action_id": "choose", "cards": {"hand": [], "bottom": [top.ref]}}
                self.reject(game, "B", bottom)
                self.reject(game, "A", {**select, "cards": {"hand": [below.ref], "bottom": []}})
                self.reject(game, "A", {**select, "cards": {"hand": [], "bottom": []}})
                if name == "Forest":
                    self.reject(game, "A", select)
                self.act(game, "A", select if take else bottom)
                self.assertIsNone(self.resolve(game))
                if take:
                    self.assert_take(game, top)
                    self.assertEqual(before[:-1], game.state.players["A"].zones["library"])
                else:
                    self.assertEqual(hand, game.state.players["A"].zones["hand"])
                    self.assertEqual([top.object_id, *before[:-1]], game.state.players["A"].zones["library"])
                    self.assert_hidden_from_opponents(game, top)
                self.replay(game, load=True)

    def test_private_top_activation_requires_the_full_colored_price(self):
        self.use_selected_catalog()
        for pool in ({"C": 4}, {"G": 1, "C": 2}):
            with self.subTest(pool=pool):
                game = self.session(61598015)
                source = self.add(game.engine, "Vivien's Grizzly")
                self.begin(game, source, mana={"A": pool})
                self.assertFalse(self.activation_actions(game, source))
                self.assertFalse(game.state.stack)
                self.replay(game, load=True)

    def test_actual_artifact_entry_can_reveal_land_or_put_it_into_graveyard_unrevealed(self):
        for choice in ("reveal_and_take", "put_into_graveyard"):
            with self.subTest(choice=choice):
                game = self.session(61598001 + int(choice == "put_into_graveyard"))
                seeker = self.add(game.engine, "Sarinth Steelseeker")
                ring = self.add(game.engine, "Sol Ring", zone="hand")
                top = self.add(game.engine, "Forest", zone="library", ref="steelseeker-private-top")
                self.begin(game, seeker, ring, mana={"A": {"C": 1}})
                self.assertEqual(top.object_id, game.state.players["A"].zones["library"][-1])
                self.cast(game, "A", ring)
                self.resolve_top(game)
                self.assertEqual("battlefield", game.state.cards[ring.object_id].zone)
                action = self.private_offer(game, seeker, top, matches=True)
                game = self.choose_top(game, action, choice)
                if choice == "reveal_and_take":
                    self.assert_take(game, top)
                else:
                    self.assertEqual("graveyard", game.state.cards[top.object_id].zone)
                    self.assertNotIn(top.object_id, game.state.players["A"].zones["hand"])
                self.replay(game, load=True)

    def test_actual_botanist_attack_offers_only_graveyard_or_keep_for_nonland(self):
        for choice in ("keep", "put_into_graveyard"):
            with self.subTest(choice=choice):
                game = self.session(61598003 + int(choice == "put_into_graveyard"))
                botanist = self.add(game.engine, "Traveling Botanist")
                botanist.acquired_control_turn_count = -1
                top = self.add(game.engine, "Walking Corpse", zone="library", ref="botanist-private-nonland")
                self.begin(game, botanist, top)
                self.assertFalse(game.state.cards[botanist.object_id].tapped)
                self.attack(game, [(botanist, "B")])
                self.assertTrue(game.state.cards[botanist.object_id].tapped)
                action = self.private_offer(game, botanist, top, matches=False)
                self.reject(game, "A", {"action_id": action, "choice": "reveal_and_take"})
                game = self.choose_top(game, action, choice)
                if choice == "keep":
                    self.assert_kept(game, top)
                else:
                    self.assertEqual("graveyard", game.state.cards[top.object_id].zone)
                self.replay(game, load=True)

    def test_actual_land_entry_reveals_eligible_creature_to_hand(self):
        game = self.session(61598005)
        culler = self.add(game.engine, "Territory Culler")
        land = self.add(game.engine, "Forest", zone="hand", ref="culler-played-land")
        top = self.add(game.engine, "Grizzly Bears", zone="library", ref="culler-private-creature")
        self.begin(game, culler, land, top)
        self.priority(game, "A")
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        play, = (row for row in rows if row["id"] == f"play-land:{land.ref}")
        self.act(game, "A", {"action_id": play["id"]})
        self.assertEqual("battlefield", game.state.cards[land.object_id].zone)
        action = self.private_offer(game, culler, top, matches=True)
        game = self.choose_top(game, action, "reveal_and_take")
        self.assert_take(game, top)
        self.replay(game, load=True)

    def test_actual_zombie_death_checks_zombie_type_and_empty_library(self):
        for empty in (False, True):
            with self.subTest(empty=empty):
                game = self.session(61598006 + int(empty))
                ghoul = self.add(game.engine, "Archghoul of Thraben")
                murder = self.add(game.engine, "Murder", seat="B", zone="hand", ref="archghoul-murder-zombie")
                if empty:
                    for oid in tuple(game.state.players["A"].zones["library"]):
                        game.engine.move_card(oid, "graveyard", reason="Prepare empty-library boundary",
                                              log=False, semantic_events=False)
                    self.begin(game, ghoul, murder, mana={"B": {"B": 2, "C": 1}})
                    dying = ghoul
                else:
                    zombie = self.add(game.engine, "Walking Corpse", ref="archghoul-dying-zombie")
                    bear = self.add(game.engine, "Grizzly Bears", ref="archghoul-other-creature")
                    first = self.add(game.engine, "Murder", seat="B", zone="hand", ref="archghoul-murder-bear")
                    top = self.add(game.engine, "Walking Corpse", zone="library", ref="archghoul-private-zombie")
                    self.begin(game, ghoul, murder, zombie, bear, first, top, mana={"B": {"B": 4, "C": 2}})
                    self.cast(game, "B", first, [bear.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
                    self.assertEqual(0, self.trigger_count(game, ghoul))
                    dying = zombie
                self.cast(game, "B", murder, [dying.ref])
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[dying.object_id].zone)
                if empty:
                    self.assertEqual(1, self.trigger_count(game, ghoul))
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual([], game.state.players["A"].zones["library"])
                    self.assertTrue(game.state.players["A"].in_game)
                else:
                    action = self.private_offer(game, ghoul, top, matches=True)
                    game = self.choose_top(game, action, "reveal_and_take")
                    self.assert_take(game, top)
                self.replay(game, load=True)

    def test_four_complete_originals_require_their_exact_fixed_predicate_and_authority(self):
        cap = PRIVATE_FIXED_TOP_TAKE_OR_GRAVEYARD_CAPABILITY
        game = self.session(61598008)
        for source, types, subtypes in (
            (self.add(game.engine, "Sarinth Steelseeker"), ("land",), ()),
            (self.add(game.engine, "Traveling Botanist"), ("land",), ()),
            (self.add(game.engine, "Territory Culler"), ("creature",), ()),
            (self.add(game.engine, "Archghoul of Thraben"), (), ("zombie",)),
        ):
            with self.subTest(card=source.printed_name):
                self.assert_closed(game, source)
                program, = (program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                            if cap in program.capability_dependencies)
                effect, = program.effects
                self.assertFalse(uses_library_imprint_selection(effect))
                query = validate_private_fixed_top_take_or_graveyard(effect)
                self.assertEqual((("library",), types, subtypes), (query.zones, query.types_all, query.subtypes_any))
                self.assertIsNone(program.target_schema)
                remaining = tuple(key for key in program.capability_dependencies if key != cap)
                altered = replace(program, capability_dependencies=remaining,
                                  capability_closure=self.registry.closure(remaining, profile=PROFILE).to_dict())
                missing = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(missing["strict"])
                self.assertIn(f"capability:undeclared_runtime_dependency:{cap}", missing["blockers"])
                for change in ({"public_reveal": True}, {"player": "$event.controller"}, {"minimum": 1}):
                    with self.assertRaises(ValueError):
                        validate_private_fixed_top_take_or_graveyard({**effect, **change})
        card = self.db.lookup("Sarinth Steelseeker", fuzzy=False)
        for needle, substitute in (
            ("a land card", "an artifact card"),
            ("you may put it into your graveyard", "put it onto the battlefield"),
            ("top card of your library", "top card of their library"),
        ):
            with self.subTest(change=substitute):
                changed = replace(card, oracle_text=card.oracle_text.replace(needle, substitute))
                result = compile_oracle_card(changed, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertNotEqual("exact", result.status)
