"""NP-FX-006. Sequential public offers, then separate opponent and controller batches."""

import json
import unittest

import test_tempting_contract_creation as native
from quorune import CommandEnvelope, GameService, PROTOCOL_VERSION
from quorune.record import authoritative_state_hash


def prepare_contract(fixture):
    game = fixture.session(60367770)
    source = fixture.add(game.engine, "Tempting Contract")
    doubler = fixture.add(game.engine, "Parallel Lives", seat="B")
    for card in (source, doubler):
        fixture.assert_closed(game, card)
    fixture.prepare(game)
    for player in game.state.players.values():
        game.engine.move_card(player.zones["hand"][0], "library", log=False)
    fixture.checkpoint(game)
    for seat in "BCD":
        fixture.until(game, lambda current: (current.state.active_player, current.state.step) == (seat, "upkeep"))
        fixture.assertEqual(0, fixture.trigger_count(game, source))
    fixture.until(game, lambda current: current.state.active_player == "A"
                  and current.state.step == "upkeep" and fixture.trigger_count(current, source) == 1)
    fixture.assertEqual("semantic.choice", fixture.resolve(game).kind)
    return game


class PublicOfferServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        native.TemptingContractCreationTests.setUpClass()
        cls.addClassCleanup(native.TemptingContractCreationTests.tearDownClass)

    def exercise(self, acceptances, expected):
        fixture = native.TemptingContractCreationTests()
        service = GameService(prepare_contract(fixture))
        private = service.session.state.players["A"].zones["hand"][0]
        marker = service.session.state.cards[private].ref
        start = service.session.state.event_sequence
        previous = []
        for seat in "BCD":
            principal = "pilot:" + seat
            self.assertEqual([principal], service.session.pending_principals())
            packet = service.observe(principal, full=True)
            decision = packet["decision"]
            self.assertEqual((seat, "offer_draw", previous),
                             (decision["actor"], decision["ctx"]["operation"], decision["ctx"]["previous_choices"]))
            self.assertIn("Treasure", decision["ctx"]["prompt"])
            presentation = decision["ctx"]["presentation"]
            self.assertEqual("Accept", presentation["accept"])
            self.assertEqual(decision["ctx"]["prompt"], presentation["title"])
            action, = decision["legal_actions"]
            field, = action["form"]["fields"]
            self.assertEqual(("choice", "select"), (field["name"], field["control"]))
            self.assertEqual({"accept", "decline"}, {option["value"] for option in field["options"]})
            for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
                current = service.observe(viewer, full=True)
                if viewer != principal:
                    self.assertIsNone(current["decision"])
                if viewer != "pilot:A":
                    self.assertNotIn(marker, json.dumps(current))
                self.assertFalse(any(card.get("tok") for player in current["state"]["players"].values()
                                     for card in player["bf"]))
            self.assertFalse(any(card.is_token for card in service.session.state.cards.values()))
            self.assertFalse(any(row["code"] == "token.create" for row in
                                 service.event_page("spectator", after=start)["events"]))
            answer = "accept" if seat in acceptances else "decline"

            def envelope(suffix, choice):
                return CommandEnvelope.from_mapping({
                    "protocol_version": PROTOCOL_VERSION,
                    "game_id": service.session.state.game_id,
                    "command_id": f"offer-{seat}-{suffix}",
                    "decision_id": decision["id"], "capability": decision["cap"],
                    "action_id": action["id"], "expected_view_revision": packet["view_revision"],
                    "choices": {"choice": choice},
                })

            before = authoritative_state_hash(service.session.state)
            for viewer, value in (("pilot:A", answer), ("spectator", answer), (principal, "draw")):
                rejected = service.command(envelope(viewer, value), principal=viewer)
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(service.session.state))
            command = envelope("answer", answer)
            accepted = service.command(command, principal=principal)
            self.assertTrue(accepted.ok, accepted.summary)
            retry = service.command(command, principal=principal)
            self.assertTrue(retry.ok and retry.replayed)
            self.assertEqual(accepted.event_ids, retry.event_ids)
            previous.append({"player": seat, "choice": answer})
            if seat == "C":
                service = GameService(fixture.replay(service.session, load=True))

        self.assertFalse(service.session.state.stack)
        recovered = GameService(fixture.replay(service.session, load=True))
        for viewer in ("pilot:A", "pilot:D", "spectator"):
            players = recovered.observe(viewer, full=True)["state"]["players"]
            counts = tuple(sum(card.get("n") == "Treasure Token" for card in players[seat]["bf"]) for seat in "ABCD")
            self.assertEqual(expected, counts)
        tokens = [card for card in recovered.session.state.cards.values() if card.is_token]
        self.assertEqual(sum(expected), len(tokens))
        if tokens:
            opponent_time, = {card.zone_timestamp for card in tokens if card.controller != "A"}
            controller_time, = {card.zone_timestamp for card in tokens if card.controller == "A"}
            self.assertLess(opponent_time, controller_time)

    def test_all_decline(self):
        self.exercise("", (0, 0, 0, 0))

    def test_one_acceptance_counts_one_creator_even_when_doubled(self):
        self.exercise("B", (1, 2, 0, 0))

    def test_mixed_in_public_turn_order(self):
        self.exercise("BD", (2, 2, 0, 1))

    def test_all_accept(self):
        self.exercise("BCD", (3, 2, 1, 1))


def build_contract_scene(stack):
    """Keep each native database open until the server has released its actors."""
    class ContractFixture(native.TemptingContractCreationTests):
        pass

    ContractFixture.setUpClass()
    stack.callback(ContractFixture.tearDownClass)
    return prepare_contract(ContractFixture())
