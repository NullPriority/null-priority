"""Wave 4 hermetic promotion tests for CR 511.2, 704.5c, 704.6a, and 704.6b."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT, make_rules_fixture_session
from quorune.carddb import CardDatabase
from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import TURN_STEPS
from quorune.model import CardInstance
from quorune.state_based_actions import player_loss_seats
from quorune.team import GiantLimits
from scripts.build_test_database import build_fixture_database


def _fixture_db(tmp: TemporaryDirectory) -> tuple[CardDatabase, DeckDefinition]:
    db_path = Path(tmp.name) / "w46-w4.sqlite3"
    build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json"], db_path)
    db = CardDatabase(db_path)
    deck = DeckDefinition(
        "W46 W4 Fixture",
        [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
        ["Generic Bound Commander"],
    )
    return db, deck


class RulesCr511And704Wave4Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = TemporaryDirectory()
        cls.db, cls.deck = _fixture_db(cls._tmp)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls._tmp.cleanup()

    def _session(self, seed: int, *, players: int = 4):
        return make_rules_fixture_session(self.db, self.deck, self.deck, players=players, seed=seed)

    def _configure_2hg(self, host):
        teams = {"A": "t1", "B": "t1", "C": "t2", "D": "t2"}
        host.state.config = replace(
            host.state.config,
            format_name="two_headed_giant",
            giant_teams=teams,
            giant_order=(("A", "B"), ("C", "D")),
        )
        for seat in "ABCD":
            host.state.players[seat].life = 30
            host.state.players[seat].poison = 0
        self.assertEqual(GiantLimits(30, 15), GiantLimits.for_sides((("A", "B"), ("C", "D"))))

    def _set_team_stat(self, host, team_seats: tuple[str, str], field: str, value: int) -> None:
        for seat in team_seats:
            setattr(host.state.players[seat], field, value)

    def test_cr704_5c_poison_loss_at_ten_ignored_in_two_headed_giant(self):
        # Positive: ordinary Commander player loses at 10 poison, not 9
        ord_session = self._session(70450, players=4)
        ord_host = ord_session.engine
        ord_host.state.players["B"].poison = 9
        self.assertEqual((), player_loss_seats(ord_host.state, ord_host.active_seats))
        ord_host.state.players["B"].poison = 10
        self.assertEqual(("B",), player_loss_seats(ord_host.state, ord_host.active_seats))

        # Interaction / Exception: 2HG ignores CR 704.5c at 10 (and 14) poison, losing only at 15 (CR 704.6b)
        thg_session = self._session(70451, players=4)
        thg_host = thg_session.engine
        self._configure_2hg(thg_host)
        self._set_team_stat(thg_host, ("A", "B"), "poison", 10)
        self.assertEqual((), player_loss_seats(thg_host.state, thg_host.active_seats))
        self._set_team_stat(thg_host, ("A", "B"), "poison", 14)
        self.assertEqual((), player_loss_seats(thg_host.state, thg_host.active_seats))
        self._set_team_stat(thg_host, ("A", "B"), "poison", 15)
        self.assertEqual(("A", "B"), tuple(sorted(player_loss_seats(thg_host.state, thg_host.active_seats))))

    def test_cr704_6a_two_headed_giant_team_loses_at_zero_or_less_life(self):
        session = self._session(70460, players=4)
        host = session.engine
        self._configure_2hg(host)
        # Negative: life 1 does not lose
        self._set_team_stat(host, ("A", "B"), "life", 1)
        self.assertEqual((), player_loss_seats(host.state, host.active_seats))
        # Positive: life 0 loses BOTH teammates simultaneously, leaving opponents safe
        self._set_team_stat(host, ("A", "B"), "life", 0)
        self.assertEqual(("A", "B"), tuple(sorted(player_loss_seats(host.state, host.active_seats))))
        # Positive: negative life also loses BOTH teammates
        self._set_team_stat(host, ("C", "D"), "life", -3)
        self.assertEqual(("A", "B", "C", "D"), tuple(sorted(player_loss_seats(host.state, host.active_seats))))

    def test_cr704_6b_two_headed_giant_team_loses_at_fifteen_or_more_poison(self):
        session = self._session(70461, players=4)
        host = session.engine
        self._configure_2hg(host)
        # Negative: 14 poison does not lose
        self._set_team_stat(host, ("C", "D"), "poison", 14)
        self.assertEqual((), player_loss_seats(host.state, host.active_seats))
        # Positive: 15 poison loses BOTH teammates simultaneously, leaving A/B safe
        self._set_team_stat(host, ("C", "D"), "poison", 15)
        self.assertEqual(("C", "D"), tuple(sorted(player_loss_seats(host.state, host.active_seats))))
        # Positive: >15 poison also loses the team
        self._set_team_stat(host, ("C", "D"), "poison", 18)
        self.assertEqual(("C", "D"), tuple(sorted(player_loss_seats(host.state, host.active_seats))))

    def test_cr511_2_until_end_of_combat_effects_expire_only_when_combat_ends(self):
        session = self._session(51120, players=2)
        host = session.engine
        oracle_id = self.db.lookup("Generic Bound Body").oracle_id
        card = CardInstance(
            object_id="w4:eoc-cre",
            ref="eoc-cre",
            oracle_id=oracle_id,
            printed_name="eoc-cre",
            owner="A",
            controller="A",
            zone="battlefield",
        )
        host.state.cards[card.object_id] = card
        host.state.players["A"].zones["battlefield"].append(card.object_id)
        identity = (ContinuousObjectIdentity(card.object_id, card.logical_object_id),)
        eoc_eff = ContinuousEffect(
            effect_id="w4-eoc",
            source_id="src-eoc",
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            timestamp=1,
            operations=(ContinuousOperation("modify_power_toughness", (2, 2)),),
            duration=ContinuousEffectDuration.UNTIL_END_OF_COMBAT,
            origin=ContinuousEffectOrigin.RESOLUTION,
            locked_objects=identity,
        )
        eot_eff = ContinuousEffect(
            effect_id="w4-eot",
            source_id="src-eot",
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            timestamp=2,
            operations=(ContinuousOperation("modify_power_toughness", (1, 1)),),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            origin=ContinuousEffectOrigin.RESOLUTION,
            locked_objects=identity,
        )
        host.state.continuous_effects.extend([eoc_eff, eot_eff])
        host.state.phase = "combat"
        host.state.step = "end_combat"
        host.state.phase_index = TURN_STEPS.index(("combat", "end_combat"))

        # Negative: during end_combat step itself, both effects are still active
        self.assertIn(eoc_eff, host.state.continuous_effects)
        self.assertIn(eot_eff, host.state.continuous_effects)

        # Positive + Interaction: advancing out of combat into postcombat main expires UNTIL_END_OF_COMBAT
        # while keeping UNTIL_END_OF_TURN intact
        host.turn_steps.advance_step()
        self.assertEqual(("postcombat_main", "main"), (host.state.phase, host.state.step))
        self.assertNotIn(eoc_eff, host.state.continuous_effects)
        self.assertIn(eot_eff, host.state.continuous_effects)


if __name__ == "__main__":
    unittest.main()
