"""Player count, London redraw limits and departed combat recipients."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import keep_all, load_assets, make_session
from quorune import CommanderSession, GameConfig
from quorune.combat_damage_engine_adapter import EngineCombatDamageQuery
from quorune.combat_damage_projection import project_combat_damage_assignment
from quorune.record import authoritative_state_hash, replay_record
from tests import test_trample_assignment_integration as combat_fixture


class MultiplayerBoundaries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.addClassCleanup(cls.db.close)

    def test_two_survivors_retain_the_starting_profile(self):
        for count, expected in ((2, "commander_duel"), (3, "commander_multiplayer")):
            with self.subTest(starters=count):
                game = make_session(self.db, self.mishra, self.zimone, players=count, seed=800101)
                keep_all(game)
                self.assertEqual(expected, game.state.config.profile)
                if count == 3:
                    self.assertEqual("A", game.state.priority_player)
                    result = game.act("pilot:A", {"action_id": "concede", "choices": {"confirm_concede": True}})
                    self.assertTrue(result.ok, result.summary)
                    self.assertEqual("B", game.state.priority_player)
                    self.assertEqual(["B", "C"], game.engine.active_seats)
                    with TemporaryDirectory() as tmp:
                        path = Path(tmp) / "departure"
                        game.save(path)
                        self.assertTrue(replay_record(path, self.db, verify=True)["ok"])
                self.assertFalse(game.state.game_over)
                self.assertEqual(2, len(game.engine.active_seats))
                self.assertEqual(count, len(game.engine.seats))
                self.assertEqual(expected, game.state.config.effective_profile(len(game.engine.seats)))

    def test_free_redraw_does_not_use_the_final_london_attempt(self):
        for seats, penalties in (("AB", range(1, 8)), ("ABC", range(8))):
            with self.subTest(seats=seats):
                decks = {seat: self.zimone if seat == "B" else self.mishra for seat in seats}
                config = GameConfig(seed=800601, realistic_mulligan_guard=False,
                                    auto_pass_empty_priority=False, mulligan_bottom_on_keep_version=1)
                game = CommanderSession.create(self.db, decks, first_player="A", seed=800601, config=config)
                for index, penalty in enumerate(penalties):
                    result = game.act("pilot:A", {"a": "mulligan"})
                    self.assertTrue(result.ok, result.summary)
                    if not index:
                        for seat in seats[1:]:
                            self.assertTrue(game.act("pilot:" + seat, {"a": "keep"}).ok)
                    decision = game.packet("pilot:A", full=True)["decision"]
                    self.assertEqual(penalty, decision["ctx"]["bottom_on_keep"])
                    self.assertEqual(7, len(decision["ctx"]["hand"]))
                    self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
                self.assertNotIn("mulligan", [row["action"] for row in decision["legal_actions"]])
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {"a": "mulligan"}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertTrue(game.act("pilot:A", {"a": "keep"}).ok)
                choice = game.packet("pilot:A", full=True)["decision"]
                self.assertEqual(7, choice["ctx"]["count"])
                refs = [card["id"] for card in choice["ctx"]["hand"]]
                bottom = game.act("pilot:A", {"a": "bottom", "cs": refs})
                self.assertTrue(bottom.ok, bottom.summary)
                self.assertTrue(game.state.started)
                with TemporaryDirectory() as tmp:
                    path = Path(tmp) / "redraw"
                    game.save(path)
                    self.assertTrue(replay_record(path, self.db, verify=True)["ok"])

    def test_departed_player_loses_assignments_without_redirecting_to_the_next_seat(self):
        fixture = combat_fixture.TrampleAssignmentIntegrationTests
        game = fixture.session(self, 800405, players=4)
        engine = game.engine
        ordinary = fixture.creature(engine, "A", "Runner", power=3, toughness=3)
        trampler = fixture.creature(engine, "A", "Charger", power=5, toughness=4, keywords=("Trample",))
        live = fixture.creature(engine, "A", "Scout", power=2, toughness=2)
        attacks, context = {}, {}
        for source, target in ((ordinary, "B"), (trampler, "B"), (live, "C")):
            source.attacking = target
            attacks[source.object_id] = target
            context[source.object_id] = {"kind": "player", "target": target, "defending_player": target}
        fixture.combat(engine, attacks, {}, target_context=context)

        def options():
            return project_combat_damage_assignment(EngineCombatDamageQuery(engine), "A").projected_options()

        original = options()
        for source in (ordinary, trampler):
            self.assertEqual(["B"], original[source.ref]["targets"])
        engine._eliminate_players(["B"], reason="defender departed before damage")
        self.assertEqual(["A", "C", "D"], engine.active_seats)
        remaining = options()
        for source in (ordinary, trampler):
            self.assertEqual([], remaining[source.ref]["targets"])
        self.assertEqual(["C"], remaining[live.ref]["targets"])
        before = {seat: player.life for seat, player in game.state.players.items()}
        engine._begin_combat_damage()
        before["C"] -= 2
        self.assertEqual(before, {seat: player.life for seat, player in game.state.players.items()})


class PaidEntryBoundaries(unittest.TestCase):
    def test_paid_link_needs_the_original_spell_to_reach_the_battlefield(self):
        from types import SimpleNamespace

        from quorune.beheld_exile_state import (
            PAID_BEHELD_EXILE_FIELD, PaidBeheldExile, bind_paid_beheld_exile,
            commit_beheld_exile_entry, mark_resolving_beheld_exile,
        )
        from quorune.linked_exile_return_model import LINKED_ABILITY_BINDING_PREFIX
        from quorune.rules.behold_additional_cost import FixedBeholdAdditionalCost
        from tests.test_linked_receipt_boundaries import LinkedReceiptTests

        pair = LINKED_ABILITY_BINDING_PREFIX + "3" * 24
        price = FixedBeholdAdditionalCost("dragon", schema_version=2, linked_exile_pair=pair)
        program = SimpleNamespace(cost_schema={"additional_costs": [price.to_descriptor()]})
        for resolves, destination in ((False, "graveyard"), (True, "exile"), (True, "battlefield")):
            with self.subTest(resolves=resolves, destination=destination):
                fixture = LinkedReceiptTests()
                fixture.setUp()
                fixture.host.semantics = {"original": program}
                card = fixture.source
                card.zone = "stack"
                paid = fixture.identity(fixture.first)
                item = SimpleNamespace(kind="spell", card_object_id=card.object_id,
                                       semantic_key="original", context={})
                bind_paid_beheld_exile(item, card, (pair, paid))
                self.assertIn(PAID_BEHELD_EXILE_FIELD, item.context)
                self.assertEqual((), fixture.selected(pair))
                if resolves:
                    mark_resolving_beheld_exile(fixture.host, card, item)
                receipt = card.annotations.get(PAID_BEHELD_EXILE_FIELD)
                self.assertEqual(resolves, receipt is not None)
                departure = SimpleNamespace(
                    origin="stack", logical_object_id=card.logical_object_id,
                    paid_beheld_exile=PaidBeheldExile.from_dict(receipt) if receipt else None,
                )
                card.zone = destination
                commit_beheld_exile_entry(fixture.host, card, departure)
                self.assertEqual((paid,) if destination == "battlefield" else (), fixture.selected(pair))
                self.assertEqual("exile", fixture.first.zone)
