"""Native witnesses for live outcome restrictions and intervening upkeep wins."""
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture, SelectedCatalogFixture
from public_state_action_support import PublicStateActionFixture
from runtime_assertion_support import advance_journey_until, assert_rejected_action_preserves_state_hash
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.engine import TURN_STEPS
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from quorune.rules.match_outcome_restrictions import (
    MATCH_OUTCOME_RESTRICTION_CAPABILITY, current_match_outcome_restrictions,
)
from quorune.rules.upkeep_game_win import PLAYER_WIN_CAPABILITY
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests
from fixture_db_support import attach_fixture_db_deck


RESTRICTIONS = ("Platinum Angel", "Herald of Eternal Dawn", "Abyssal Persecutor", "Cloudsteel Kirin")
WINS = ("Test of Endurance", "Felidar Sovereign", "Epic Struggle", "Mortal Combat")


class TargetPlayerGameLossTests(InheritedNativeFixture, unittest.TestCase):
    card_name = "Door to Nothingness"
    price = dict.fromkeys("WUBRG", 2)

    setUpClass = native_fixture.bound_native_database_setup(
        filename='target-player-game-loss.sqlite3',
        sources=('bound-effect-program-cards.json', 'target-player-game-loss-cards.json'),
        deck_name='Target player game loss',
    )

    def test_target_player_loss_is_closed_and_keeps_the_exact_printed_cost(self):
        from quorune.compiler.event_outcome_templates import fixed_target_player_loss_template
        from quorune.rules.event_outcome_shapes import target_player_loss_effect, target_player_loss_schema

        card = self.db.lookup(self.card_name)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        entry, ability = ir.faces[0].nodes
        self.assertEqual("zone-entry-state-self-tapped-v1", entry.template_id)
        self.assertEqual((target_player_loss_effect(),), ability.effects)
        self.assertEqual(target_player_loss_schema(), ability.target_schema)
        self.assertEqual(self.price, {key: value for key, value in ability.cost["mana"].items() if value})
        self.assertTrue(ability.cost["tap_source"])
        self.assertTrue(ability.cost["sacrifice_source"])
        for text in ("Target opponent loses the game.", "Each player loses the game.",
                     "Target player loses the game unless they discard a card."):
            with self.subTest(text=text):
                self.assertIsNone(fixed_target_player_loss_template(text))

    def activation_offer(self, game, card):
        self.priority(game, "A")
        card = game.state.cards[card.object_id]
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next((row for row in actions if row["id"].startswith(f"activate:{card.ref}:")), None)

    def activate_door(self, game, source, target, *, reject_invalid=False):
        from quorune.record import authoritative_state_hash

        offer = self.activation_offer(game, source)
        self.assertIsNotNone(offer)
        self.assertEqual(set(game.engine.active_seats), set(offer["target_schema"]["legal_refs"]))
        mana = offer["cost_summary"]["m"]
        self.assertEqual(self.price, {key: value for key, value in mana.items() if value})
        command = {"action_id": offer["id"], "targets": [target], "pay": "manual", "payment": self.price}
        if reject_invalid:
            before = authoritative_state_hash(game.state)
            refused = game.act("pilot:A", {**command, "targets": ["missing-player"]})
            self.assertFalse(refused.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual([target], game.state.stack[-1].targets)

    def concede(self, game, seat):
        self.priority(game, seat)
        action = game.act("pilot:" + seat, {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertTrue(action.ok, action.summary)
        self.assertFalse(game.state.players[seat].in_game)

    def test_actual_door_paid_activation_settles_one_seat_and_revalidates_departed_target(self):
        game = self.session(10403061)
        door = self.add(game.engine, self.card_name, zone="hand")
        second = self.add(game.engine, self.card_name, ref="second-targeted-door")
        key = self.add(game.engine, "Voltaic Key")
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        for card in (door, second, key):
            self.assert_closed(game, card)
        self.prepare(game, mana={**dict.fromkeys("WUBRG", 4), "C": 6})
        self.checkpoint(game)
        self.cast_for(game, "A", door, reserve=dict.fromkeys("WUBRG", 4))
        self.resolve_top(game)
        arrived = game.state.cards[door.object_id]
        self.assertEqual(("battlefield", True), (arrived.zone, arrived.tapped))
        self.assertIsNone(self.activation_offer(game, door))
        offer = self.activation_offer(game, key)
        activated = game.act("pilot:A", {"action_id": offer["id"], "targets": [arrived.ref],
                                          "pay": "manual", "payment": {"C": 1}})
        self.assertTrue(activated.ok, activated.summary)
        self.resolve_top(game)
        self.assertFalse(game.state.cards[door.object_id].tapped)

        self.activate_door(game, door, "B", reject_invalid=True)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual({"A", "C", "D"}, set(game.engine.active_seats))
        self.assertEqual("outside", game.state.cards[bear.object_id].zone)
        self.assertIsNone(game.state.winner)

        self.activate_door(game, second, "C")
        self.concede(game, "C")
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"A", "D"}, set(game.engine.active_seats))
        self.assertEqual("graveyard", game.state.cards[second.object_id].zone)
        self.assertIsNone(game.state.winner)
        self.replay(game, load=True)

    def test_actual_door_checks_current_loss_prohibition_and_terminal_outcome(self):
        game = self.session(10403062)
        first = self.add(game.engine, self.card_name)
        second = self.add(game.engine, self.card_name, ref="terminal-door")
        angel = self.add(game.engine, "Platinum Angel", seat="B")
        disenchant = self.add(game.engine, "Disenchant", zone="hand")
        for card in (first, second, angel, disenchant):
            self.assert_closed(game, card)
        self.prepare(game, mana={**dict.fromkeys("UBRG", 4), "W": 5, "C": 1})
        self.checkpoint(game)
        self.concede(game, "C")
        self.concede(game, "D")
        self.activate_door(game, first, "B")
        self.resolve_top(game)
        self.assertEqual({"A", "B"}, set(game.engine.active_seats))
        self.assertIsNone(game.state.winner)

        self.cast_for(game, "A", disenchant, [angel.ref], reserve=dict.fromkeys("WUBRG", 2))
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[angel.object_id].zone)
        self.activate_door(game, second, "B")
        self.resolve_top(game)
        self.assertEqual({"A"}, set(game.engine.active_seats))
        self.assertEqual("A", game.state.winner)
        self.replay(game, load=True)


class MatchOutcomeRulesTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def use_database(cls, path):
        attach_fixture_db_deck(
            cls,
            path,
            'Outcome witness',
            commander='Isamaru, Hound of Konda',
            land='Plains',
        )

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "match-outcome.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/match-outcome-cards.json",
            ROOT / "tests/fixtures/fixed-extra-turn-end-step-loss-cards.json",
        ], path)
        cls.use_database(path)

    def witnessed_match(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        return game

    def begin_upkeep(self, game, player):
        engine = game.engine
        engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.active_player = player
        game.state.phase_index = TURN_STEPS.index(("beginning", "upkeep"))
        engine._enter_step()
        engine.pump()
        self.checkpoint(game)

    def test_both_static_relations_and_equipment_and_upkeep_originals_are_admitted(self):
        game = self.witnessed_match(10400230)
        for name in (*RESTRICTIONS, *WINS):
            with self.subTest(name=name):
                self.assert_closed(game, self.add(game.engine, name, zone="hand"))

    def test_protected_life_and_poison_losses_do_not_stop_concession_or_last_player_victory(self):
        for index, name in enumerate(RESTRICTIONS[:3]):
            with self.subTest(name=name):
                game = self.witnessed_match(10400231 + index)
                protector = self.add(game.engine, name, seat="A")
                self.assert_closed(game, protector)
                beneficiary = "B" if name == "Abyssal Persecutor" else "A"
                game.state.players[beneficiary].life = 2
                game.state.players[beneficiary].poison = game.state.config.poison_to_lose
                bolt = self.add(game.engine, "Lightning Bolt", seat="C", zone="hand")
                scenario.prepare_checkpoint(self, game, bolt, actor="C", active="C", mana={"R": 1})
                self.cast_for(game, "C", bolt, [beneficiary])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(-1, game.state.players[beneficiary].life)
                self.assertTrue(game.state.players[beneficiary].in_game)
                game = self.replay(game, load=True)
                winner = "A" if beneficiary == "B" else "B"
                for seat in (beneficiary, "C", "D"):
                    self.priority(game, seat)
                    result = game.act("pilot:" + seat, {"action_id": "concede", "choices": {"confirm_concede": True}})
                    self.assertTrue(result.ok, result.summary)
                    self.assertFalse(game.state.players[seat].in_game)
                self.assertEqual(winner, game.state.winner)
                self.replay(game, load=True)

    def test_protected_player_keeps_a_lethal_commander_damage_ledger(self):
        game = self.witnessed_match(10400236)
        protector = self.add(game.engine, "Platinum Angel", seat="B")
        self.assert_closed(game, protector)
        commander_id, = game.state.players["A"].zones["command"]
        commander = game.engine.move_card(commander_id, "battlefield", controller="A", log=False)
        commander.acquired_control_turn_count = -1
        receiver = game.state.players["B"]
        commander_key = commander.commander_designation_id
        self.assertIsNotNone(commander_key)
        receiver.commander_damage_received[commander_key] = 20
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(commander, "B")])
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.assertEqual(22, receiver.commander_damage_received[commander_key])
        self.assertTrue(receiver.in_game)
        self.replay(game, load=True)

    def test_protected_empty_draw_expires_and_only_a_fresh_attempt_causes_loss(self):
        game = self.witnessed_match(10400234)
        protector = self.add(game.engine, "Platinum Angel")
        first = self.add(game.engine, "Sign in Blood", seat="B", zone="hand")
        second = self.add(game.engine, "Vision Skeins", seat="B", zone="hand")
        shatter = self.add(game.engine, "Shatter", seat="B", zone="hand")
        for card in (protector, first, second, shatter):
            self.assert_closed(game, card)
        for object_id in tuple(game.state.players["A"].zones["library"]):
            game.engine.move_card(object_id, "graveyard", log=False)
        scenario.prepare_checkpoint(self, game, actor="B", active="B", mana={"B": 2, "C": 2, "R": 1, "U": 1})
        self.cast_for(game, "B", first, ["A"])
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.players["A"].in_game)
        self.assertFalse(game.state.players["A"].attempted_empty_draw)
        game = self.replay(game, load=True)
        self.cast_for(game, "B", shatter, [protector.ref])
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.players["A"].in_game)
        self.cast_for(game, "B", second)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.players["A"].in_game)
        self.replay(game, load=True)

    def test_final_fortunes_resolved_loss_is_prevented_only_with_a_live_protector(self):
        for protected in (True, False):
            with self.subTest(protected=protected):
                game = self.witnessed_match(10400237 + protected)
                if protected:
                    self.assert_closed(game, self.add(game.engine, "Platinum Angel"))
                fortune = self.add(game.engine, "Final Fortune", zone="hand")
                scenario.prepare_checkpoint(self, game, fortune, mana={"R": 2})
                self.cast_for(game, "A", fortune)
                self.resolve_top(game)
                extra, = game.state.extra_turns
                self.until(game, lambda current: current.state.current_turn is not None
                           and current.state.current_turn.turn_id == extra.turn_id
                           and current.state.step == "end_step"
                           and bool(current.state.stack))
                trigger, = game.state.stack
                self.assertEqual([{"op": "lose_game", "player": "A"}], trigger.context["dynamic_effects"])
                self.resolve_top(game)
                self.assertEqual(protected, game.state.players["A"].in_game)
                self.replay(game, load=True)

    def test_equipment_grants_the_current_creature_an_ability_layer_six_can_remove(self):
        game = self.witnessed_match(10400235)
        equipment = self.add(game.engine, "Cloudsteel Kirin")
        bearer = self.add(game.engine, "Grizzly Bears")
        donate = self.add(game.engine, "Donate", zone="hand")
        bolt = self.add(game.engine, "Lightning Bolt", seat="D", zone="hand")
        dress_down = self.add(game.engine, "Dress Down", seat="C", zone="hand")
        for card in (equipment, donate, bolt, dress_down):
            self.assert_closed(game, card)
        game.state.players["B"].life = 1
        game.state.players["C"].mana_pool.update({"C": 1, "U": 1})
        game.state.players["D"].mana_pool["R"] = 1
        scenario.prepare_checkpoint(self, game, mana={"C": 7, "U": 1})
        legal_actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next(row for row in legal_actions
                     if row["id"].startswith("activate:" + equipment.ref + ":")
                     and row["id"].endswith("-reconfigure-attach"))
        result = game.act("pilot:A", {"action_id": offer["id"], "targets": [bearer.ref],
                                      "pay": "auto", "reserve": {"C": 2, "U": 1}})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(frozenset({"A"}), current_match_outcome_restrictions(game.engine).loss_prohibited)
        self.assertIn("flying", game.engine._combat_keywords(bearer))
        self.cast_for(game, "A", donate, ["B", bearer.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.cards[equipment.object_id].controller)
        self.assertEqual(frozenset({"B"}), current_match_outcome_restrictions(game.engine).loss_prohibited)
        self.cast_for(game, "D", bolt, ["B"])
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.players["B"].in_game)
        game = self.replay(game, load=True)
        self.cast_for(game, "C", dress_down)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.players["B"].in_game)
        self.assertEqual("battlefield", game.state.cards[equipment.object_id].zone)
        self.replay(game, load=True)

    def test_an_upkeep_win_honors_the_prohibition_and_rechecks_its_intervening_life(self):
        for index, mode in enumerate(("prohibited", "source_removed", "threshold_lost", "controller_changed")):
            with self.subTest(mode=mode):
                game = self.witnessed_match(10400240 + index)
                name = "Test of Endurance" if mode in ("prohibited", "source_removed") else "Felidar Sovereign"
                source = self.add(game.engine, name, seat="B")
                self.assert_closed(game, source)
                game.state.players["B"].life = 50 if name == "Test of Endurance" else 40
                if mode in ("prohibited", "source_removed"):
                    protector = self.add(game.engine, "Platinum Angel")
                    self.assert_closed(game, protector)
                if mode == "source_removed":
                    answer = self.add(game.engine, "Shatter", seat="B", zone="hand")
                    self.assert_closed(game, answer)
                    game.state.players["B"].mana_pool.update({"C": 1, "R": 1})
                elif mode == "threshold_lost":
                    answer = self.add(game.engine, "Lightning Bolt", seat="A", zone="hand")
                    self.assert_closed(game, answer)
                    game.state.players["A"].mana_pool["R"] = 1
                elif mode == "controller_changed":
                    answer = self.add(game.engine, "Donate", seat="B", zone="hand")
                    self.add(game.engine, "Vedalken Orrery", seat="B")
                    self.assert_closed(game, answer)
                    game.state.players["B"].mana_pool.update({"C": 2, "U": 1})
                    game.state.players["A"].life = 39
                self.begin_upkeep(game, "B")
                self.assertEqual(1, self.trigger_count(game, source))
                if mode == "source_removed":
                    self.cast_for(game, "B", answer, [protector.ref])
                elif mode == "threshold_lost":
                    self.cast_for(game, "A", answer, ["B"])
                elif mode == "controller_changed":
                    self.cast_for(game, "B", answer, ["A", source.ref])
                self.assertIsNone(self.resolve(game))
                won = mode in ("source_removed", "controller_changed")
                self.assertEqual("B" if won else None, game.state.winner)
                self.assertEqual(won, game.state.game_over)
                if mode == "controller_changed":
                    self.assertEqual("A", game.state.cards[source.object_id].controller)
                self.replay(game, load=True)

    def test_current_creature_sets_use_the_controller_and_the_printed_zone(self):
        choices = (("Epic Struggle", "battlefield"), ("Mortal Combat", "graveyard"))
        for index, (name, zone) in enumerate(choices):
            with self.subTest(name=name):
                game = self.witnessed_match(10400250 + index)
                source = self.add(game.engine, name, seat="B")
                self.assert_closed(game, source)
                if zone == "battlefield":
                    game.engine.create_token(
                        "B", name="Creature Witness", quantity=20,
                        characteristics={"type_line": "Token Creature", "power": "1", "toughness": "1"},
                    )
                else:
                    records = json.loads((ROOT / "tests/fixtures/match-outcome-cards.json").read_bytes())["cards"]
                    creatures = [card["name"] for card in records
                                 if "Creature" in card["type_line"] and not card["oracle_text"]][:20]
                    self.assertEqual(20, len(creatures))
                    for creature in creatures:
                        self.add(game.engine, creature, seat="B", zone=zone)
                self.begin_upkeep(game, "B")
                self.assertEqual(1, self.trigger_count(game, source))
                self.assertIsNone(self.resolve(game))
                self.assertEqual("B", game.state.winner)
                self.replay(game, load=True)

    def test_exact_upkeep_life_and_hand_sizes_are_rechecked_without_revealing_cards(self):
        cases = (("Near-Death Experience", "life"), ("Triskaidekaphile", "hand"))
        for index, (name, resource) in enumerate(cases):
            for departed in (False, True):
                with self.subTest(name=name, departed=departed):
                    game = self.witnessed_match(10400260 + index * 2 + departed)
                    source = self.add(game.engine, name, seat="B")
                    private = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand", ref="private-threshold-card")
                    player = game.state.players["B"]
                    if resource == "life":
                        player.life = 1
                        answer = self.add(game.engine, "Revitalize", seat="B", zone="hand")
                        player.mana_pool.update({"C": 1, "W": 1})
                    else:
                        answer = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
                        player.mana_pool["R"] = 1
                        for number in range(13 - len(player.zones["hand"])):
                            self.add(game.engine, "Plains", seat="B", zone="hand", ref=f"threshold-land-{number}")
                    for card in (source, answer):
                        self.assert_closed(game, card)
                    self.begin_upkeep(game, "B")
                    self.assertEqual(1, self.trigger_count(game, source))
                    self.assertNotIn(private.ref, json.dumps(game.packet("pilot:C", full=True)))
                    if departed:
                        self.cast_for(game, "B", answer, ["C"] if resource == "hand" else ())
                        self.resolve_top(game)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(None if departed else "B", game.state.winner)
                    self.replay(game, load=True)

    def test_withdrawal_or_omission_keeps_outcome_clauses_residual(self):
        registry_path = ROOT / "quorune/rules/capability-registry.json"
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        discovered = set(discover_tests(ROOT).values())
        for capability, name, compiler in (
            (MATCH_OUTCOME_RESTRICTION_CAPABILITY, "Platinum Angel", "closed_static_nodes.compile_match_outcome_component"),
            (PLAYER_WIN_CAPABILITY, "Test of Endurance", "upkeep_game_win_nodes._current_win_condition"),
        ):
            with self.subTest(capability=capability):
                original = self.db.lookup(name)
                changed = read_capability_registry_document(registry_path)
                next(row for row in changed["capabilities"] if row["id"] == capability).update(
                    status="blocked", blockers=["Withhold outcome behavior"],
                )
                registry = CapabilityRegistry(changed)
                index = build_index(registry_value=changed, declaration_source=declarations, discovered_test_ids=discovered)
                registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
                self.assertNotEqual("exact", compile_oracle_card(
                    original, capability_registry=registry, capability_profile="commander_review",
                ).status)
                with patch("quorune.compiler." + compiler, return_value=None):
                    self.assertNotEqual("exact", compile_oracle_card(
                        original, capability_registry=self.registry, capability_profile="commander_review",
                    ).status)
                for text in ("Your teammate can't lose the game.", "At the beginning of their next upkeep, if you have 40 or more life, you win the game."):
                    altered = replace(original, oracle_text=text)
                    self.assertNotEqual("exact", compile_oracle_card(
                        altered, capability_registry=self.registry, capability_profile="commander_review",
                    ).status)


class EmptyResourceUpkeepWinTests(SelectedCatalogFixture, unittest.TestCase):
    begin_upkeep = MatchOutcomeRulesTests.begin_upkeep
    clear_initial_hand = PublicStateActionFixture.clear_initial_hand
    witnessed_match = MatchOutcomeRulesTests.witnessed_match

    def setUp(self):
        self.use_selected_catalog()

    def test_empty_resources_require_the_exact_two_live_conditions(self):
        from quorune.replacement.immutable import thaw_value
        from quorune.rules.upkeep_game_win import upkeep_game_win_runtime_dependencies

        card = self.db.lookup("Barren Glory", fuzzy=False)
        self.assertEqual("e0523435-bf0b-4568-879c-cb5dce5e0bc1", card.oracle_id)
        text = ("At the beginning of your upkeep, if you control no permanents other than this enchantment "
                "and have no cards in hand, you win the game.")
        self.assertEqual(text, card.oracle_text)
        ruling, = self.db.rulings(card)
        self.assertEqual("2007-05-01", ruling.published_at)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        actual = compile_oracle_card(card, **options)
        self.assertEqual("exact", actual.status, actual.material_residuals)
        node, = actual.faces[0].nodes
        self.assertTrue(node.lowerable)
        self.assertEqual(text, text[node.span.start:node.span.end])
        self.assertEqual(("step.begin", "battlefield"), (node.event, node.active_zone))
        self.assertIn(PLAYER_WIN_CAPABILITY, node.capability_dependencies)
        for old, new in (("and have", "or have"), ("your upkeep", "each upkeep"),
                         ("no permanents", "no creatures"), ("you control", "you own")):
            with self.subTest(new=new):
                changed = replace(card, oracle_text=text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)

        game = self.witnessed_match(10400390)
        source = self.add(game.engine, card.name)
        self.assert_closed(game, source)
        program, = (p for p in game.engine.semantics.programs_for_oracle(card.oracle_id) if p.event == "step.begin")
        self.assertEqual("trusted", program.trust_level)
        self.assertFalse(program.requires_arbiter)
        bound = bind_semantic_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(bound["strict"], bound["blockers"])
        self.assertIn(PLAYER_WIN_CAPABILITY, upkeep_game_win_runtime_dependencies(program))
        for case in ("other", "hand", "source"):
            with self.subTest(case=case):
                altered = thaw_value(program.event_condition)
                others, hand = altered["all"][1]["condition"]["terms"]
                if case == "source":
                    others["quantity"]["exclude_source"] = False
                else:
                    (others if case == "other" else hand)["amount"] = 1
                with self.assertRaises(ValueError):
                    upkeep_game_win_runtime_dependencies(replace(program, event_condition=altered))
        self.assert_shared_capability_required(card.oracle_id, PLAYER_WIN_CAPABILITY)

    def test_legal_last_card_cast_waits_for_own_upkeep(self):
        game = self.witnessed_match(10400391)
        self.clear_initial_hand(game)
        source = self.add(game.engine, "Barren Glory", zone="hand")
        permission = self.add(game.engine, "Vedalken Orrery")
        removal = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"W": 1, "C": 1})
        # The turn scheduler uses the normal-turn anchor, not just active_player.
        game.state.last_normal_turn_player = "D"
        if game.state.current_turn is not None:
            game.state.current_turn = replace(game.state.current_turn, player="D")
        scenario.prepare_checkpoint(self, game, source, permission, removal, active="D", actor="A",
                                    mana={"W": 2, "C": 4})
        command = {"action_id": "cast:" + source.ref, "pay": "auto"}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:C", command)
        self.cast(game, "A", source)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertFalse(game.state.players["A"].zones["hand"])
        self.cast(game, "B", removal, [permission.ref])
        self.resolve_top(game)
        self.assertFalse(game.state.game_over)
        self.assertFalse(game.state.stack)
        advance_journey_until(self, game, lambda s: s.state.step == "upkeep")
        self.assertEqual("A", game.state.active_player)
        trigger, = game.state.stack
        self.assertEqual(("A", source.object_id), (trigger.controller, trigger.source_object_id))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.winner)
        self.replay(game, load=True)

    def test_empty_resource_trigger_checks_hand_other_permanent_zone_and_upkeep(self):
        for index, case in enumerate(("hand", "land", "other upkeep", "graveyard")):
            with self.subTest(case=case):
                game = self.witnessed_match(10400400 + index)
                self.clear_initial_hand(game)
                source = self.add(game.engine, "Barren Glory", zone="graveyard" if case == "graveyard" else "battlefield")
                self.assert_closed(game, source)
                if case == "hand":
                    hidden = self.add(game.engine, "Sol Ring", zone="hand", ref="private-ring")
                if case == "land":
                    self.add(game.engine, "Plains")
                self.begin_upkeep(game, "B" if case == "other upkeep" else "A")
                self.assertEqual(0, self.trigger_count(game, source))
                self.assertFalse(game.state.game_over)
                if case == "hand":
                    for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                        self.assertNotIn(hidden.ref, json.dumps(game.packet(viewer, full=True)))
                self.replay(game, load=True)

    def test_empty_resource_recheck_after_removal_blink_draw_and_control_change(self):
        responses = (
            ("Disenchant", {"W": 1, "C": 1}, "graveyard", True),
            ("Boomerang", {"U": 2}, "hand", False),
            ("Flicker of Fate", {"W": 1, "C": 1}, "battlefield", False),
            ("Inspiration", {"U": 1, "C": 3}, "battlefield", False),
            ("Steal Enchantment", {"U": 2}, "battlefield", True),
        )
        for index, (name, payment, zone, wins) in enumerate(responses):
            with self.subTest(response=name):
                game = self.witnessed_match(10400410 + index)
                self.clear_initial_hand(game)
                source = self.add(game.engine, "Barren Glory")
                original = source.logical_object_id
                answer = self.add(game.engine, name, seat="B", zone="hand")
                self.assert_closed(game, source)
                self.assert_closed(game, answer)
                if name == "Steal Enchantment":
                    self.add(game.engine, "Vedalken Orrery", seat="B")
                game.state.players["B"].mana_pool.update(payment)
                self.begin_upkeep(game, "A")
                self.assertEqual(1, self.trigger_count(game, source))
                self.cast(game, "B", answer, ["A" if name == "Inspiration" else source.ref])
                self.resolve_top(game)
                current = game.state.cards[source.object_id]
                self.assertEqual(zone, current.zone)
                if name == "Flicker of Fate":
                    self.assertNotEqual(original, current.logical_object_id)
                if name == "Steal Enchantment":
                    self.assertEqual("B", current.controller)
                if name == "Inspiration":
                    cards = game.state.players["A"].zones["hand"]
                    self.assertEqual(2, len(cards))
                    for viewer in ("pilot:B", "spectator"):
                        public = json.dumps(game.packet(viewer, full=True))
                        for oid in cards:
                            self.assertNotIn(game.state.cards[oid].ref, public)
                self.assertEqual(1, self.trigger_count(game, source))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(("A" if wins else None, wins), (game.state.winner, game.state.game_over))
                self.replay(game, load=True)

    def test_other_permanent_matters_only_at_trigger_and_resolution(self):
        for remove in (False, True):
            with self.subTest(remove=remove):
                game = self.witnessed_match(10400420 + remove)
                self.clear_initial_hand(game)
                source = self.add(game.engine, "Barren Glory")
                self.assert_closed(game, source)
                self.add(game.engine, "Vedalken Orrery", seat="B")
                ring = self.add(game.engine, "Sol Ring", seat="B")
                gift = self.add(game.engine, "Donate", seat="B", zone="hand")
                removal = self.add(game.engine, "Disenchant", seat="C", zone="hand")
                game.state.players["B"].mana_pool.update({"U": 1, "C": 2})
                game.state.players["C"].mana_pool.update({"W": 1, "C": 1})
                self.begin_upkeep(game, "A")
                self.assertEqual(1, self.trigger_count(game, source))
                self.cast(game, "B", gift, ["A", ring.ref])
                self.resolve_top(game)
                self.assertEqual("A", game.state.cards[ring.object_id].controller)
                if remove:
                    self.cast(game, "C", removal, [ring.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[ring.object_id].zone)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("A" if remove else None, game.state.winner)
                self.replay(game, load=True)


class ArtifactControlAndUpkeepWinTests(InheritedNativeFixture, unittest.TestCase):
    begin_upkeep = MatchOutcomeRulesTests.begin_upkeep

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        selected = []
        for filename, names in (
            ("bound-effect-program-cards.json", {"Disenchant", "Murder"}),
            ("activation-public-state-cards.json", {"Swamp"}),
            ("closed-effect-program-cards.json", {"Deadly Dispute"}),
            ("bounded-sacrifice-card-types-cards.json", {"Darksteel Citadel"}),
        ):
            data = json.loads((fixtures / filename).read_bytes())
            data["cards"] = [row for row in data["cards"] if row["name"] in names]
            assert {row["name"] for row in data["cards"]} == names
            data["rulings"] = []
            piece = folder / filename
            piece.write_text(json.dumps(data), encoding="utf-8")
            selected.append(piece)
        path = folder / "artifact-control-and-win.sqlite3"
        build_fixture_database([fixtures / "match-outcome-cards.json", *selected], path)
        native_fixture.finish_native_database(cls, path, deck_name='Artifact resolution')

    def artifact_tokens(self, game, seat, count=1):
        game.engine.create_token(seat, name="Artifact Witness", quantity=count,
                                 characteristics={"type_line": "Artifact"})
        return tuple(card for card in game.state.cards.values()
                     if card.controller == seat and card.printed_name == "Artifact Witness")

    def test_hellkite_retains_only_the_damaged_players_current_artifacts_after_source_departs(self):
        game = self.session(61120301)
        engine = game.engine
        source = self.add(engine, "Hellkite Tyrant")
        attacker = self.add(engine, "Grizzly Bears", ref="unrelated-source-of-combat-damage")
        blocker = self.add(engine, "Grizzly Bears", seat="B", ref="damaged-player-nonartifact")
        sacrifice, retained = self.artifact_tokens(game, "B", count=2)
        city = self.add(engine, "Darksteel Citadel", seat="D", ref="foreign-owned-artifact-land")
        engine.change_control(city.object_id, "B", reason="Artifact controller differs from owner")
        excluded = self.add(engine, "Darksteel Citadel", seat="B", ref="owned-by-damaged-player")
        engine.change_control(excluded.object_id, "C", reason="Artifact controller differs from owner")
        dispute = self.add(engine, "Deadly Dispute", seat="B", zone="hand")
        murder = self.add(engine, "Murder", seat="C", zone="hand")
        for seat, count in (("B", 2), ("C", 3)):
            for index in range(count):
                self.add(engine, "Swamp", seat=seat, ref=f"artifact-mana-{seat}-{index}")
        for card in (source, dispute, murder, city, excluded):
            self.assert_closed(game, card)
        source.acquired_control_turn_count = attacker.acquired_control_turn_count = -1
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(source, "B"), (attacker, "B")])
        self.until(game, lambda current: self.trigger_count(current, source) == 1)
        trigger, = game.state.stack
        self.assertEqual(("A", "B", []), (trigger.controller, trigger.context["target"], trigger.targets))
        self.assertEqual(32, game.state.players["B"].life)
        self.priority(game, "B")
        action = self.action(game, "B", dispute)
        response = game.act("pilot:B", {"action_id": action["id"], "pay": "auto", "sacrifice_cards": [sacrifice.ref]})
        self.assertTrue(response.ok, response.summary)
        self.resolve_top(game)
        treasure, = (card for card in game.state.cards.values()
                     if card.controller == "B" and card.printed_name == "Treasure Token")
        self.assertNotIn(sacrifice.object_id, game.state.players["B"].zones["battlefield"])
        self.cast_for(game, "C", murder, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("D", game.state.cards[city.object_id].owner)
        for card in (retained, city, treasure):
            self.assertEqual("A", game.state.cards[card.object_id].controller)
        self.assertEqual("C", game.state.cards[excluded.object_id].controller)
        self.assertEqual("B", game.state.cards[blocker.object_id].controller)
        self.until(game, lambda current: (current.state.active_player, current.state.step) == ("B", "upkeep"))
        self.assertEqual({"A"}, {game.state.cards[card.object_id].controller for card in (retained, city, treasure)})
        self.replay(game, load=True)

    def test_artifact_upkeep_checks_the_current_threshold_at_both_boundaries(self):
        cases = (("Hellkite Tyrant", 19, False, False), ("Hellkite Tyrant", 20, True, False),
                 ("Knuckles the Echidna", 29, False, False), ("Knuckles the Echidna", 30, False, True))
        for index, (name, artifacts, remove, expected_win) in enumerate(cases):
            with self.subTest(name=name, artifacts=artifacts, remove=remove):
                game = self.session(61120302 + index)
                game.state.config.semantic_policy = "trusted_only"
                engine = game.engine
                source = self.add(engine, name, seat="B")
                self.assert_closed(game, source)
                subjects = self.artifact_tokens(game, "B", count=artifacts)
                self.artifact_tokens(game, "A", count=2)
                self.add(engine, "Grizzly Bears", seat="B")
                if remove:
                    removal = self.add(engine, "Disenchant", seat="C", zone="hand")
                    for index in range(2):
                        self.add(engine, "Plains", seat="C", ref=f"artifact-threshold-removal-{index}")
                self.begin_upkeep(game, "B")
                self.assertEqual(int(remove or expected_win), self.trigger_count(game, source))
                if remove:
                    self.cast_for(game, "C", removal, [subjects[0].ref])
                    self.resolve_top(game)
                    self.assertEqual(1, self.trigger_count(game, source))
                self.assertIsNone(self.resolve(game))
                self.assertEqual("B" if expected_win else None, game.state.winner)
                self.assertEqual(expected_win, game.state.game_over)
                if remove or expected_win:
                    self.replay(game, load=True)

    def test_artifact_control_and_win_reject_widened_occurrences_and_predicates(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.recipient_control_model import DAMAGED_PLAYER_ARTIFACT_CONTROL_VERSION
        from test_qualified_zone_event_queries import query_record

        text = "Treasure Keeper — At the beginning of your upkeep, if you control thirty or more artifacts, you win the game."
        ir = compile_oracle_card(query_record(text), capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(text, node.text)
        condition = node.event_condition["all"][1]["condition"]
        self.assertEqual(30, condition["amount"])
        self.assertEqual(["artifact"], condition["quantity"]["query"]["types_all"])
        for altered in (text.replace("your upkeep", "each upkeep"), text.replace("artifacts", "artifact cards in your graveyard"),
                        text.replace("Treasure Keeper", "At the beginning of combat")):
            probe = compile_oracle_card(query_record(altered), capability_registry=self.registry)
            self.assertTrue(probe.material_residuals, altered)

        game = self.session(61120307)
        source = self.add(game.engine, "Hellkite Tyrant")
        program, = (row for row in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if row.event == "damage.dealt.self")
        effect, = program.effects
        cases = (
            replace(program, event="damage.dealt"),
            replace(program, event_condition={"field": "combat", "op": "truthy", "value": True}),
            replace(program, effects=({**effect, "player": "$controller"},)),
            replace(program, effects=({**effect, DAMAGED_PLAYER_ARTIFACT_CONTROL_VERSION: True},)),
        )
        for bad in cases:
            proof = bind_semantic_program_runtime(bad, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(proof["strict"], proof)


class SourceCounterUpkeepWinTests(InheritedNativeFixture, unittest.TestCase):
    begin_upkeep = MatchOutcomeRulesTests.begin_upkeep

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        sources = {
            "match-outcome-cards.json": {"Simic Ascendancy", "Isamaru, Hound of Konda", "Plains",
                                         "Grizzly Bears", "Platinum Angel"},
            "announced-x-activation-cards.json": {"Helix Pinnacle"},
            "all-blocker-requirement-cards.json": {"Flicker of Fate"},
            "activation-public-state-cards.json": {"Vampire Hexmage"},
            "spree-mode-cost-cards.json": {"Return the Favor"},
        }
        for filename, names in sources.items():
            data = json.loads((ROOT / "tests/fixtures" / filename).read_bytes())
            cards = [row for row in data["cards"] if row["name"] in names]
            assert {row["name"] for row in cards} == names, filename
            identities = {row["oracle_id"] for row in cards}
            selected = {**data, "cards": cards, "rulings": [row for row in data.get("rulings", ())
                                                           if row["oracle_id"] in identities]}
            (folder / filename).write_text(json.dumps(selected), encoding="utf-8")
        db = folder / "source-counter-upkeep-win.sqlite3"
        build_fixture_database([folder / name for name in sources], db)
        MatchOutcomeRulesTests.use_database.__func__(cls, db)

    def activate(self, game, actor, source, *, targets=(), **options):
        self.priority(game, actor)
        actions = game.packet("pilot:" + actor, full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row["id"].startswith(f"activate:{source.ref}:"))
        response = {"action_id": offer["id"], "targets": list(targets), "pay": "auto", **options}
        result = scenario.accepted_action(self, game.act, "pilot:" + actor, response)
        self.resolve_top(game)

    def current_win(self, game):
        from quorune.rules.upkeep_game_win import SOURCE_COUNTER_UPKEEP_WIN_OBSERVATION

        return [item for item in game.state.stack if SOURCE_COUNTER_UPKEEP_WIN_OBSERVATION in item.context]

    def test_both_original_counter_thresholds_require_the_closed_intervening_outcome(self):
        from quorune.rules.upkeep_game_win import SOURCE_COUNTER_UPKEEP_WIN_CAPABILITY, SOURCE_COUNTER_UPKEEP_WIN_COVERAGE

        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        for name, counter, minimum in (("Simic Ascendancy", "growth", 20), ("Helix Pinnacle", "tower", 100)):
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(card, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual([1, 2, 3], [node.span.line for node in ir.faces[0].nodes])
                node = ir.faces[0].nodes[-1]
                self.assertIn(SOURCE_COUNTER_UPKEEP_WIN_CAPABILITY, node.capability_dependencies)
                self.assertIn(SOURCE_COUNTER_UPKEEP_WIN_COVERAGE, node.runtime_coverage)
                self.assertIsNone(node.target_schema)
                self.assertEqual(({"op": "win_game", "player": "$controller"},), node.effects)
                predicate = node.event_condition["all"][1]["condition"]
                self.assertEqual(("source_counter_at_least", counter, minimum),
                                 (predicate["kind"], predicate["counter_name"], predicate["amount"]))
                for original, wrong in (("your upkeep", "each upkeep"), ("or more", "at most")):
                    with self.subTest(wrong=wrong):
                        unsupported = replace(card, oracle_text=card.oracle_text.replace(original, wrong))
                        self.assertTrue(compile_oracle_card(unsupported, **options).material_residuals)
                with patch("quorune.compiler.upkeep_game_win_nodes.fixed_public_state_condition", return_value=None):
                    self.assertTrue(compile_oracle_card(card, **options).material_residuals)

    def test_simic_cant_queue_a_late_win_and_preserves_the_actual_counter_abilities(self):
        game = self.session(5901)
        source = self.add(game.engine, "Simic Ascendancy", ref="growth-source")
        body = self.add(game.engine, "Grizzly Bears", ref="growth-recipient")
        source.counters["growth"] = 19
        game.state.players["A"].mana_pool.update({"C": 1, "G": 1, "U": 1})
        self.assert_closed(game, source)
        self.begin_upkeep(game, "A")
        self.assertFalse(self.current_win(game))
        self.activate(game, "A", source, targets=[body.ref])
        self.assertEqual(1, game.state.cards[body.object_id].counters["+1/+1"])
        self.resolve_top(game)
        self.assertEqual(20, game.state.cards[source.object_id].counters["growth"])
        self.assertFalse(self.current_win(game))
        self.assertIsNone(game.state.winner)
        self.replay(game, load=True)

    def test_simic_uses_live_counters_or_the_final_count_of_the_original_incarnation(self):
        from quorune.rules.upkeep_game_win import SOURCE_COUNTER_UPKEEP_WIN_OBSERVATION

        for index, mode in enumerate(("live removed", "left after removal", "left after addition")):
            with self.subTest(mode=mode):
                game = self.session(5910 + index)
                source = self.add(game.engine, "Simic Ascendancy", ref="incarnation-growth-source")
                source.counters["growth"] = 20
                body = self.add(game.engine, "Grizzly Bears", ref="incarnation-growth-recipient")
                blink = self.add(game.engine, "Flicker of Fate", zone="hand", ref="growth-blink")
                remover = self.add(game.engine, "Vampire Hexmage", seat="B", ref="growth-removal")
                for card in (source, blink, remover):
                    self.assert_closed(game, card)
                game.state.players["A"].mana_pool.update({"C": 2, "G": 1, "U": 1, "W": 1})
                self.begin_upkeep(game, "A")
                win, = self.current_win(game)
                old_identity = source.logical_object_id
                if mode == "left after addition":
                    self.activate(game, "A", source, targets=[body.ref])
                    self.resolve_top(game)
                    final_count = 21
                else:
                    self.activate(game, "B", remover, targets=[source.ref])
                    final_count = 0
                self.assertEqual(final_count, game.state.cards[source.object_id].counters.get("growth", 0))
                if mode != "live removed":
                    self.cast_for(game, "A", blink, [source.ref])
                    self.resolve_top(game)
                    returned = game.state.cards[source.object_id]
                    self.assertNotEqual(old_identity, returned.logical_object_id)
                    self.assertEqual(0, returned.counters.get("growth", 0))
                    self.assertEqual(final_count, self.current_win(game)[0].context[SOURCE_COUNTER_UPKEEP_WIN_OBSERVATION]["departure_count"])
                self.assertEqual([win.ref], [item.ref for item in self.current_win(game)])
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual("A" if final_count >= 20 else None, game.state.winner)
                self.replay(game, load=True)

    def test_actual_simic_copy_uses_the_resolving_player_and_ordinary_win_prohibition(self):
        for prohibited in (False, True):
            with self.subTest(prohibited=prohibited):
                game = self.session(5920 + prohibited)
                source = self.add(game.engine, "Simic Ascendancy", ref="copied-growth-source")
                source.counters["growth"] = 20
                favor = self.add(game.engine, "Return the Favor", seat="B", zone="hand", ref="copied-growth-win")
                if prohibited:
                    self.assert_closed(game, self.add(game.engine, "Platinum Angel", ref="copy-win-prohibition"))
                for card in (source, favor):
                    self.assert_closed(game, card)
                game.state.players["B"].mana_pool.update({"R": 2, "C": 1})
                self.begin_upkeep(game, "A")
                original, = self.current_win(game)
                self.priority(game, "B")
                result = game.act("pilot:B", {"action_id": "cast:" + favor.ref, "modes": ["mode_1"],
                                              "targets": [original.ref], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.resolve_top(game)
                original, copied = self.current_win(game)
                self.assertEqual(("A", "B", original.ref), (original.controller, copied.controller, copied.context["copied_from_stack"]))
                game = self.replay(game, load=True)
                self.resolve_top(game)
                if prohibited:
                    self.assertIsNone(game.state.winner)
                    self.assertEqual([original.ref], [item.ref for item in self.current_win(game)])
                    self.resolve_top(game)
                self.assertEqual("A" if prohibited else "B", game.state.winner)
                self.replay(game, load=True)

    def test_helix_keeps_its_announced_x_and_original_hundred_counter_upkeep(self):
        game = self.session(5930)
        source = self.add(game.engine, "Helix Pinnacle", ref="tower-source")
        source.counters["tower"] = 100
        self.assert_closed(game, source)
        game.state.players["A"].mana_pool.update({"C": 2})
        self.begin_upkeep(game, "A")
        trigger, = self.current_win(game)
        self.activate(game, "A", source, x=2)
        self.assertEqual(102, game.state.cards[source.object_id].counters["tower"])
        self.assertEqual([trigger.ref], [item.ref for item in self.current_win(game)])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("A", game.state.winner)
        self.replay(game, load=True)


class OwnedOpponentQuantityTests(InheritedNativeFixture, unittest.TestCase):
    original = "Zedruu the Greathearted"
    begin_upkeep = MatchOutcomeRulesTests.begin_upkeep

    setUpClass = native_fixture.bound_native_database_setup(
        filename='owned-opponent-quantity.sqlite3',
        sources=('bound-effect-program-cards.json', 'owned-opponent-battlefield-quantity-cards.json'),
        deck_name='Owned opponent quantities',
    )

    def source_trigger(self, game, original):
        item, = (item for item in game.state.stack
                 if item.source_object_id == original.object_id and item.kind == "triggered_ability")
        return item

    def donate(self, game, source, recipient, permanent):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [row for row in actions if row["id"].startswith("activate:" + source.ref + ":")]
        price = offer["cost_summary"]["m"]
        self.assertEqual({"U":1,"R":1,"W":1},{key:amount for key,amount in price.items() if amount})
        response = game.act("pilot:A", {"action_id":offer["id"],"targets":[recipient,permanent.ref],"pay":"auto"})
        self.assertTrue(response.ok,response.summary)
        self.assertEqual([recipient,permanent.ref],game.state.stack[-1].targets)

    def concede(self, game, seat):
        self.priority(game, seat)
        result = game.act("pilot:" + seat, {"action_id":"concede","choices":{"confirm_concede":True}})
        self.assertTrue(result.ok,result.summary)
        self.assertFalse(game.state.players[seat].in_game)

    def test_owned_quantity_is_live_then_bound_once_and_fails_closed(self):
        from types import SimpleNamespace
        from quorune.live_battlefield_quantity_model import LiveBattlefieldQuantitySpec, owned_opponent_battlefield_quantity
        from quorune.query_effect_amount_model import PublicQueryAmountSpec
        from quorune.semantic_runtime.query_effect_amounts import resolve_public_query_amount

        def permanent(owner, controller, *, zone="battlefield", phased_out=False, is_token=False):
            return SimpleNamespace(owner=owner,controller=controller,zone=zone,phased_out=phased_out,is_token=is_token)

        cards = {"token":permanent("A","B",is_token=True),"other":permanent("A","C"),
                 "own":permanent("A","A"),"inactive":permanent("A","D"),
                 "wrong_owner":permanent("B","C"),"phased":permanent("A","B",phased_out=True),
                 "grave":permanent("A","B",zone="graveyard")}
        players = {seat:SimpleNamespace(in_game=seat != "D") for seat in "ABCD"}
        host = SimpleNamespace(state=SimpleNamespace(cards=cards, players=players))
        item = SimpleNamespace(ref="stack:original", controller="A", context={})
        quantity = owned_opponent_battlefield_quantity()
        self.assertEqual(quantity, LiveBattlefieldQuantitySpec.from_dict(quantity.to_dict()))
        for altered in ({"controller_relation":"any"},{"exclude_source":True},
                        {"query":{**quantity.query.to_dict(),"owner":"B"}}):
            with self.subTest(altered=altered), self.assertRaises(ValueError):
                LiveBattlefieldQuantitySpec.from_dict({**quantity.to_dict(),**altered})
        effect = PublicQueryAmountSpec(quantity=quantity,schema_version=2,binding_id="x:one").to_dict()
        self.assertEqual(2,resolve_public_query_amount(host,effect,item))
        cards["other"].controller = "A"
        self.assertEqual(2,resolve_public_query_amount(host,effect,item))
        self.assertEqual(1,resolve_public_query_amount(host,{**effect,"binding_id":"x:new"},item))

    def test_actual_upkeep_uses_original_controller_owned_tokens_and_shared_replaced_results(self):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.phasing import phase_out_permanent

        game = self.session(608021241)
        engine = game.engine
        source = self.add(engine,self.original)
        boon = self.add(engine,"Boon Reflection")
        dredge = self.add(engine,"Darkblast",zone="graveyard")
        phased = self.add(engine,"Grizzly Bears",ref="zedruu-phased")
        engine.change_control(phased.object_id,"B",reason="fixture opponent control")
        phase_out_permanent(engine,ContinuousObjectIdentity(phased.object_id,phased.logical_object_id),
                            actor="A",reason="fixture phased permanent")
        ref, = engine.create_token("A",name="Soldier Token",quantity=1,
                                   characteristics={"type_line":"Token Creature \u2014 Soldier","power":"1","toughness":"1","colors":["W"]},
                                   reason="fixture owned token")
        token = next(card for card in game.state.cards.values() if card.ref == ref)
        engine.change_control(token.object_id,"B",reason="fixture opponent control")
        self.add(engine,"Generic Bound Body",seat="B")
        for name in ("Island","Mountain","Plains"):
            self.add(engine,name)
        for card in (source,boon,dredge):
            self.assert_closed(game,card)
        self.begin_upkeep(game,"A")
        life = game.state.players["A"].life
        library = len(game.state.players["A"].zones["library"])
        hand = len(game.state.players["A"].zones["hand"])
        original = self.source_trigger(game,source)
        self.donate(game,source,"C",source)
        self.resolve_top(game)
        self.assertEqual(("A","C"), (game.state.cards[source.object_id].owner,game.state.cards[source.object_id].controller))
        self.assertEqual(("A","B"), (game.state.cards[token.object_id].owner,game.state.cards[token.object_id].controller))
        self.assertTrue(game.state.cards[phased.object_id].phased_out)
        self.assertEqual(original.ref,self.source_trigger(game,source).ref)
        self.assertIsNotNone(self.resolve(game))
        self.assertEqual(life+4,game.state.players["A"].life)
        self.assertEqual(hand,len(game.state.players["A"].zones["hand"]))
        cached, = self.source_trigger(game,source).context["declared_public_amounts"].values()
        self.assertEqual(("A",2),(cached["controller"],cached["value"]))
        game = self.replay(game,load=True)
        self.assertEqual("draw.replacement",game.state.pending_decision.kind)
        self.assertIsNone(game.packet("pilot:B",full=True)["decision"])
        for draw_choice in ("draw",dredge.ref):
            result = scenario.accepted_action(self, game.act, "pilot:A",{"action_id":"choose","choice":draw_choice})
        self.assertEqual(hand+2,len(game.state.players["A"].zones["hand"]))
        self.assertEqual(library-4,len(game.state.players["A"].zones["library"]))
        self.assertEqual("hand",game.state.cards[dredge.object_id].zone)
        self.replay(game,load=True)

    def test_actual_recipient_departure_returns_donated_permanent_before_upkeep(self):
        for departed in (False,True):
            with self.subTest(departed=departed):
                game=self.session(608021242 + departed)
                source=self.add(game.engine,self.original)
                own=self.add(game.engine,"Grizzly Bears")
                for name in ("Island","Mountain","Plains"):
                    self.add(game.engine,name)
                self.assert_closed(game,source)
                self.begin_upkeep(game,"A")
                life=game.state.players["A"].life
                hand=len(game.state.players["A"].zones["hand"])
                self.donate(game,source,"B",own)
                self.resolve_top(game)
                self.assertEqual(("A","B"),(game.state.cards[own.object_id].owner,game.state.cards[own.object_id].controller))
                if departed:
                    self.concede(game,"B")
                    self.assertEqual("A",game.state.cards[own.object_id].controller)
                game=self.replay(game,load=True)
                self.resolve_top(game)
                self.assertEqual(0 if departed else 1,game.state.players["A"].life-life)
                self.assertEqual(0 if departed else 1,len(game.state.players["A"].zones["hand"])-hand)
                self.replay(game,load=True)

    def test_actual_donation_requires_both_targets_and_removes_departed_donors_objects(self):
        game=self.session(608021244)
        source=self.add(game.engine,self.original)
        first=self.add(game.engine,"Grizzly Bears",ref="zedruu-bounced")
        second=self.add(game.engine,"Grizzly Bears",ref="zedruu-final-gift")
        bounce=self.add(game.engine,"Unsummon",seat="B",zone="hand")
        self.assert_closed(game,source)
        self.assert_closed(game,bounce)
        self.prepare(game,mana={"W":3,"U":3,"R":3})
        game.state.players["B"].mana_pool["U"]=1
        self.checkpoint(game)

        self.donate(game,source,"B",first)
        self.cast_for(game,"B",bounce,[first.ref])
        game=self.replay(game,load=True)
        self.resolve_top(game)
        self.resolve_top(game)
        self.assertEqual(("hand","A"),(game.state.cards[first.object_id].zone,game.state.cards[first.object_id].owner))
        self.donate(game,source,"C",second)
        self.concede(game,"C")
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A",game.state.cards[second.object_id].controller)
        self.donate(game,source,"B",second)
        self.resolve_top(game)
        self.assertEqual(("A","B"),(game.state.cards[second.object_id].owner,game.state.cards[second.object_id].controller))
        self.concede(game,"A")
        self.assertEqual("outside",game.state.cards[second.object_id].zone)
        self.assertTrue(game.state.players["B"].in_game)
        self.replay(game,load=True)
