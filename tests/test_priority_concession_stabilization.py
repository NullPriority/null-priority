from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.deck import DeckDefinition, DeckEntry
from quorune.phasing import phase_out_permanent
from quorune.player_result_events import PLAYER_LOST_GAME_EVENT
from quorune.rules.capabilities import load_default_capability_registry
from quorune.turn_priority_model import ELIMINATION_EVENT_VERSION_FIELD, read_elimination_event_version
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database


class PriorityConcessionStabilizationTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "priority-concession.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/priority-concession-stabilization-cards.json",
            ROOT / "tests/fixtures/current-life-effect-amount-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Priority concession", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def board(self, seed, *, observer=False, legacy=False):
        game = self.session(seed)
        source = self.add(game.engine, "Lord of Extinction")
        self.add(game.engine, "Plains", seat="B", zone="graveyard", ref="only-graveyard-card")
        grow = self.add(game.engine, "Giant Growth", seat="C", zone="hand")
        self.add(game.engine, "Grizzly Bears", seat="C")
        if observer:
            artist = self.add(game.engine, "Blood Artist")
            self.assert_closed(game, artist)
        else:
            artist = None
        for card in (source, grow):
            self.assert_closed(game, card)
        if legacy:
            game.state.priority_concession_stabilization_version = None
        game.state.players["C"].mana_pool["G"] = 1
        self.prepare(game)
        self.checkpoint(game)
        self.assertEqual(1, game.engine._numeric_stat(source.object_id, "toughness"))
        self.priority(game, "B")
        return game, source, artist

    def concede_at_priority(self, game):
        result = game.act("pilot:B", {"action_id": "concede", "confirm_concede": True})
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(game.state.players["B"].in_game)

    def test_actual_concession_stabilizes_the_zero_toughness_creature_before_priority(self):
        game, source, _artist = self.board(704506031)
        self.concede_at_priority(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(("priority", ["C"]), (game.state.pending_decision.kind, game.state.pending_decision.actors))
        events = [event.code for event in game.state.events
                  if event.code in {"player.eliminated", "state.creatures_died"}]
        self.assertEqual(["player.eliminated", "state.creatures_died"], events)
        reloaded = self.replay(game, load=True)
        self.assertEqual(1, reloaded.state.priority_concession_stabilization_version)

    def test_actual_concession_places_death_triggers_before_the_next_players_priority(self):
        game, source, artist = self.board(704506032, observer=True)
        self.concede_at_priority(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(("semantic.target", ["A"]), (game.state.pending_decision.kind, game.state.pending_decision.actors))
        self.assertEqual("B", game.state.priority_concession_resume_from)
        game = self.replay(game, load=True)
        self.assertEqual("B", game.state.priority_concession_resume_from)
        result = game.act("pilot:A", {"action_id": "choose", "targets": ["C"]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(1, self.trigger_count(game, artist))
        self.assertEqual(("priority", ["C"]), (game.state.pending_decision.kind, game.state.pending_decision.actors))
        self.assertIsNone(game.state.priority_concession_resume_from)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((41, 39), (game.state.players["A"].life, game.state.players["C"].life))
        self.replay(game, load=True)

    def test_concession_after_combat_damage_preserves_the_next_window(self):
        game = self.session(704506034)
        attacker = self.add(game.engine, "Grizzly Bears", ref="concession-attacker")
        attacker.acquired_control_turn_count = -1
        self.add(game.engine, "Grizzly Bears", seat="B", ref="concession-blocker")
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(attacker, "B")])
        self.until(game, lambda current: (
            current.state.step == "combat_damage" and current.pending_principals() == ["pilot:B"]
        ))
        self.assertEqual(38, game.state.players["B"].life)
        self.concede_at_priority(game)
        self.assertEqual("combat_damage", game.state.step)
        self.assertEqual(["pilot:C"], game.pending_principals())
        self.until(game, lambda current: (
            current.state.phase == "postcombat_main" and current.pending_principals() == ["pilot:A"]
        ))
        self.assertEqual(1, game.state.turn_sequence)
        self.replay(game, load=True)

    def test_historical_absence_replays_the_recorded_priority_boundary(self):
        game, source, _artist = self.board(704506033, legacy=True)
        self.concede_at_priority(game)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertEqual(0, game.engine._numeric_stat(source.object_id, "toughness"))
        reloaded = self.replay(game, load=True)
        self.assertIsNone(reloaded.state.priority_concession_stabilization_version)

    def test_checkpoint_can_resume_only_from_a_departed_recorded_seat(self):
        from quorune.turn_priority_model import read_priority_concession_resume

        saved = {"priority_concession_stabilization_version": 1, "priority_concession_resume_from": "B",
                 "turn_order": ["A", "B"], "players": {"A": {"in_game": True}, "B": {"in_game": False}}}
        self.assertEqual("B", read_priority_concession_resume(saved))
        for changes in ({"priority_concession_stabilization_version": True},
                        {"priority_concession_resume_from": "A"}, {"priority_concession_resume_from": "D"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                read_priority_concession_resume({**saved, **changes})
        historical = {k: v for k, v in saved.items() if not k.startswith("priority_concession_")}
        self.assertIsNone(read_priority_concession_resume(historical))

    @contextmanager
    def observe_eliminations(self, game):
        dispatch = game.engine._dispatch_semantic_event
        observed = []

        def capture(event, context, **kwargs):
            if event in {PLAYER_LOST_GAME_EVENT, "permanent.leave", "creature.dies"}:
                observed.append((event, dict(context), tuple(game.engine.active_seats)))
            return dispatch(event, context, **kwargs)

        with patch.object(game.engine, "_dispatch_semantic_event", side_effect=capture):
            yield observed

    def player_loss_scene(self, seed, *, historical=False, protected=False):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        if historical:
            game.state.elimination_event_publication_version = None
        borrowed = self.add(game.engine, "Grizzly Bears", seat="B", ref="departing-owned-creature")
        phased = self.add(game.engine, "Grizzly Bears", seat="B", ref="departing-phased-creature")
        hidden = self.add(game.engine, "Lord of Extinction", seat="B", ref="departing-face-down")
        staying_controlled = self.add(game.engine, "Grizzly Bears", seat="D", zone="graveyard",
                                     ref="other-owned-permanent")
        game.engine.move_card(staying_controlled.object_id, "battlefield", controller="B", log=False)
        game.engine.change_control(borrowed.object_id, "C", reason="Fixture assigns control before elimination")
        phase_out_permanent(game.engine, ContinuousObjectIdentity(phased.object_id, phased.logical_object_id),
                            actor="B", reason="Fixture phases out an owned creature")
        ZoneTransitionOwner(game.engine).turn_face_down(hidden)
        if protected:
            angel = self.add(game.engine, "Platinum Angel", seat="B", ref="outcome-protection")
            self.assert_closed(game, angel)
        shock = self.add(game.engine, "Shock", zone="hand", ref="loss-witness-shock")
        self.assert_closed(game, shock)
        game.state.players["B"].life = 2
        self.prepare(game, mana={"R": 1})
        self.checkpoint(game)
        return game, shock, borrowed, phased, hidden

    def test_committed_player_loss_publishes_only_phased_in_departures(self):
        for offset, concede in enumerate((True, False)):
            with self.subTest(concede=concede):
                game, shock, borrowed, phased, hidden = self.player_loss_scene(704506061 + offset)
                incarnation = borrowed.logical_object_id
                with self.observe_eliminations(game) as events:
                    if concede:
                        self.priority(game, "B")
                        self.concede_at_priority(game)
                    else:
                        self.cast_for(game, "A", shock, ["B"])
                        self.assertIsNone(self.resolve(game))
                leave = {fact["card"]: fact for event, fact, _ in events if event == "permanent.leave"}
                self.assertEqual({borrowed.ref, hidden.ref, "other-owned-permanent"}, set(leave))
                self.assertEqual(("C", "B", "outside", incarnation), (
                    leave[borrowed.ref]["controller"], leave[borrowed.ref]["owner"],
                    leave[borrowed.ref]["to"], leave[borrowed.ref]["card_object_identity"],
                ))
                self.assertEqual(("creature",), leave[hidden.ref]["types"])
                self.assertNotIn(hidden.printed_name, repr(leave[hidden.ref]))
                self.assertTrue(game.state.cards[hidden.object_id].annotations["hidden_after_owner_left"])
                self.assertEqual(("B", "D", "exile"), tuple(
                    leave["other-owned-permanent"][key] for key in ("controller", "owner", "to")
                ))
                reason = "conceded" if concede else "state-based loss"
                self.assertEqual(
                    [(PLAYER_LOST_GAME_EVENT, {"player": "B", "reason": reason}, ("A", "C", "D"))],
                    [row for row in events if row[0] == PLAYER_LOST_GAME_EVENT],
                )
                self.assertFalse(any(event == "creature.dies" for event, _, _ in events))
                for card in borrowed, phased, hidden:
                    self.assertEqual("outside", game.state.cards[card.object_id].zone)
                reloaded = self.replay(game, load=True)
                self.assertEqual(1, reloaded.state.elimination_event_publication_version)

    def test_prevented_loss_does_not_publish_an_elimination_occurrence(self):
        game, shock, borrowed, _, _ = self.player_loss_scene(704506063, protected=True)
        with self.observe_eliminations(game) as events:
            self.cast_for(game, "A", shock, ["B"])
            self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.players["B"].in_game)
        self.assertEqual(0, game.state.players["B"].life)
        self.assertEqual("battlefield", game.state.cards[borrowed.object_id].zone)
        self.assertEqual([], events)
        self.replay(game, load=True)

    def test_historical_elimination_replays_without_new_occurrences(self):
        game, shock, borrowed, _, _ = self.player_loss_scene(704506064, historical=True)
        with self.observe_eliminations(game) as events:
            self.cast_for(game, "A", shock, ["B"])
            self.assertIsNone(self.resolve(game))
        self.assertEqual([], events)
        self.assertEqual("outside", game.state.cards[borrowed.object_id].zone)
        reloaded = self.replay(game, load=True)
        self.assertNotIn(ELIMINATION_EVENT_VERSION_FIELD, reloaded.state.to_dict())
        self.assertIsNone(read_elimination_event_version({}))
        for invalid in (True, None, "1", 2):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                read_elimination_event_version({ELIMINATION_EVENT_VERSION_FIELD: invalid})
