import unittest

from quorune.player_result_events import PLAYER_LOST_GAME_EVENT
from tests import test_opponent_event_fixed_mana_payment as payments
from tests import test_priority_concession_stabilization as losses


class DepartureTests(unittest.TestCase):
    def test_interrupted_payment(self):
        fixture = payments.OpponentEventFixedManaPaymentTests
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        case = fixture()
        game = case.session(2818004)
        study = case.add(game.engine, "Rhystic Study")
        shock = case.add(game.engine, "Shock", seat="B", zone="hand")
        case.add(game.engine, "Plains", seat="B")
        case.start(game, study, shock, mana={"R": 1})
        case.cast(game, "B", shock, ["A"])
        case.pay_offer(game, "B", 1)
        command = {"action_id": "concede", "choices": {"confirm_concede": True}}
        case.reject(game, "C", command)
        case.reject(game, "B", {"action_id": "concede", "choices": {"confirm_concede": False}})
        case.act_ok(game, "B", command)
        self.assertFalse(game.state.players["B"].in_game)
        case.optional_draw(game)
        case.act_ok(game, "A", {"action_id": "choose", "choice": "decline"})
        self.assertIsNone(case.resolve(game))
        case.replay(game, load=True)

    def test_publication_after_reload(self):
        fixture = losses.PriorityConcessionStabilizationTests
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        case = fixture()
        for historic in (True, False):
            with self.subTest(historic=historic):
                game, *_ = case.player_loss_scene(2816039 + int(historic), historical=historic)
                case.priority(game, "B")
                loaded = case.replay(game, load=True)
                with case.observe_eliminations(loaded) as events:
                    case.concede_at_priority(loaded)
                self.assertEqual([] if historic else ["B"], [
                    facts["player"] for name, facts, _ in events if name == PLAYER_LOST_GAME_EVENT
                ])
                case.replay(loaded, load=True)
