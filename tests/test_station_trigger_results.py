"""Public action witnesses for entry/death redraw and Station-gated attacking tokens."""
from copy import deepcopy
import unittest

from common import (
    assert_fixture_replays, find_fixture_card, load_assets, make_rules_fixture_session,
    pass_current, pass_fixture_stack, prepare_fixture_main_phase,
)
from quorune.engine import TURN_STEPS
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.station import station_cost_choice
from quorune.station_symbol_model import STATION_SYMBOL_HANDLER
from native_database_fixture import native_database_teardown

ENTERPRISE = "U.S.S. Enterprise-C, Time-Tossed"
STARGAZER = "U.S.S. Stargazer, Here and There"


class StationTriggerResultsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def setup_ship(self, ship, *, empty=False):
        deck = deepcopy(self.mishra)
        entries = [entry for entry in deck.entries if entry.board == "mainboard"]
        for entry, name in zip(entries, (ship, "Shatter", "Colossal Dreadmaw")):
            entry.name = name
        game = make_rules_fixture_session(self.db, deck, self.zimone, seed=518224, players=3)
        engine, state = game.engine, game.state
        source = find_fixture_card(engine, "A", ship)
        state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        state.players["A"].turns_begun = 2
        if ship == STARGAZER:
            worker = find_fixture_card(engine, "A", "Colossal Dreadmaw")
            for card in (source, worker):
                engine.move_card(card.object_id, "battlefield", controller="A", tapped=False, log=False)
                card.acquired_control_turn_count = 1
        else:
            state.players["A"].mana_pool.update(C=6, R=1)
            shatter = find_fixture_card(engine, "A", "Shatter")
            for card in (source, shatter):
                if card.zone != "hand":
                    engine.move_card(card.object_id, "hand", log=False)
            keep = {source.object_id} if empty else {source.object_id, shatter.object_id}
            desired = 1 if empty else 3
            for oid in tuple(state.players["A"].zones["hand"]):
                if oid not in keep and len(state.players["A"].zones["hand"]) > desired:
                    engine.move_card(oid, "library", position="bottom", log=False)
        prepare_fixture_main_phase(game, "A")
        game.initial_checkpoint = checkpoint_envelope(state)
        return game, source

    def act(self, game, action_id, **fields):
        result = game.act("pilot:A", {"action_id": action_id, **fields})
        self.assertTrue(result.ok, result.summary)

    def until(self, game, kind):
        for _ in range(18):
            decision = game.state.pending_decision
            if decision.kind == kind:
                self.assertEqual(["A"], list(decision.actors))
                return decision.payload_by_actor["A"]
            self.assertEqual("priority", decision.kind)
            pass_current(game)
        self.fail("Missing " + kind)

    def cast_ship(self, game, ship):
        self.act(game, "cast:" + ship.ref, pay="auto")
        offer = self.until(game, "semantic.choice")
        self.assertEqual("optional_discard_hand_draw_equal", offer["operation"])
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])

    def redraw(self, game):
        zones = game.state.players["A"].zones
        cards = list(zones["hand"])
        replacements = list(reversed(zones["library"]))[:len(cards)]
        self.act(game, "choose", choice="discard_and_draw")
        if len(cards) > 1:
            order = self.until(game, "semantic.choice")
            self.assertEqual("discard_hands_then_draw", order["operation"])
            self.act(game, "choose", cards=[game.state.cards[oid].ref for oid in cards])
        zones = game.state.players["A"].zones
        self.assertCountEqual(replacements, zones["hand"])
        self.assertTrue(set(cards) <= set(zones["graveyard"]))

    def test_entry_discards_the_hand_and_draws_its_committed_count(self):
        game, ship = self.setup_ship(ENTERPRISE)
        self.cast_ship(game, ship)
        self.redraw(game)
        assert_fixture_replays(self, game, self.db, "entry-redraw")

    def test_empty_hand_can_accept_the_offer(self):
        game, ship = self.setup_ship(ENTERPRISE, empty=True)
        self.cast_ship(game, ship)
        self.assertFalse(game.state.players["A"].zones["hand"])
        self.redraw(game)
        self.assertFalse(game.state.stack)

    def test_decline_then_destroy_unstaffed_artifact_triggers_once(self):
        game, ship = self.setup_ship(ENTERPRISE)
        self.cast_ship(game, ship)
        self.act(game, "choose", choice="decline")
        self.assertNotIn("creature", game.engine._effective_card_data(ship)["type_line"].casefold())
        shatter = find_fixture_card(game.engine, "A", "Shatter")
        self.act(game, "cast:" + shatter.ref, pay="auto", targets=[ship.ref])
        offer = self.until(game, "semantic.choice")
        self.assertEqual("optional_discard_hand_draw_equal", offer["operation"])
        self.assertEqual("graveyard", game.state.cards[ship.object_id].zone)
        self.redraw(game)
        self.assertFalse(game.state.stack)
        assert_fixture_replays(self, game, self.db, "death-redraw")

    def test_station_then_attack_an_independently_chosen_defender_and_exile_at_end_of_combat(self):
        game, ship = self.setup_ship(STARGAZER)
        engine = game.engine
        worker = find_fixture_card(engine, "A", "Colossal Dreadmaw")
        programs = tuple(engine.semantics.programs_for_oracle(ship.oracle_id))
        attack, = (program for program in programs if program.event == "creature.attacks")
        symbols, = (handler["symbols"] for program in programs for handler in program.handlers
                    if handler["handler_id"] == STATION_SYMBOL_HANDLER)
        self.assertEqual([6], [symbol["minimum"] for symbol in symbols
                               if attack.key in symbol["semantic_keys"]])
        self.assertNotIn("creature", engine._effective_card_data(ship)["type_line"].casefold())
        ability = next(a for a in engine._activated_abilities(ship) if station_cost_choice(a) is not None)
        self.act(game, f"activate:{ship.ref}:{ability.ability_id}", cost_cards=[worker.ref])
        pass_fixture_stack(game)
        self.assertEqual(6, game.state.cards[ship.object_id].counters["charge"])
        self.until(game, "combat.attackers")
        self.act(game, "attack", attackers={ship.ref: "B"})
        payload = self.until(game, "semantic.choice")
        self.assertEqual("choose_fixed_attacking_token_destinations", payload["operation"])
        before = authoritative_state_hash(game.state)
        rejected = game.act("pilot:A", {"action_id": "choose", "attacking": {"attacking:0": "A"}})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.act(game, "choose", attacking={"attacking:0": "C"})
        token, = (card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield")
        self.assertTrue(token.tapped)
        self.assertEqual("C", token.attacking)
        self.assertIn("flying", engine._combat_keywords(token))
        self.assertEqual((4, 3), tuple(engine._numeric_stat(token.object_id, s) for s in ("power", "toughness")))
        self.assertFalse(game.state.stack)
        for _ in range(40):
            if game.state.phase == "postcombat_main":
                break
            decision = game.state.pending_decision
            if decision.kind == "combat.blockers":
                result = game.act(game.pending_principals()[0], {"action_id": "block", "blocks": {}})
                self.assertTrue(result.ok, result.summary)
            else:
                self.assertEqual("priority", decision.kind)
                pass_current(game)
        self.assertEqual("postcombat_main", game.state.phase)
        self.assertFalse(any(c.is_token and c.zone == "battlefield" for c in game.state.cards.values()))
        self.assertEqual([36, 36], [game.state.players[seat].life for seat in ("B", "C")])
        assert_fixture_replays(self, game, self.db, "station-attack-cleanup")
