import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune.semantic_runtime import action_permissions as ap
from quorune.rules.land_play_permissions import resolving_land_play_options
from quorune.rules.attacked_player_life import attacked_life
from quorune.rules.opponent_event_mana_payment import departed_payment_effects
from quorune.zone_transitions import ZoneTransitionOwner


class Permissions(unittest.TestCase):
    def setUp(self):
        self.library = ["x", "y"]
        self.players = {s: NS(life=20, stats={}, zones={"library": []}) for s in "ABCD"}
        self.players["A"].zones["library"] = self.library
        self.host = NS(active_seats=list("ABC"), state=NS(
            players=self.players, turn_sequence=2, active_player="A",
            cards={k: NS(object_id=k, logical_object_id=k+"1", zone="library", known_to=[], revealed_to=[])
                   for k in self.library},
        ))

    def test_hold(self):
        grant = NS(kind=ap.ActionPermissionKind.LIBRARY_TOP_VISIBILITY,
                   visibility=ap.LibraryTopVisibility.PUBLIC)
        with patch.object(ap, "controller_action_permissions", return_value=(grant,)):
            for visibility in ap.LibraryTopVisibility.PUBLIC, ap.LibraryTopVisibility.CONTROLLER:
                grant.visibility = visibility
                with self.assertRaises(RuntimeError):
                    with ap.hold_library_tops(self.host.state):
                        self.assertIs(ap.library_top_visibility(self.host, "A", "A"), visibility)
                        self.library.reverse()
                        for viewer in ("A", "B", ""):
                            self.assertIsNone(ap.library_top_visibility(self.host, "A", viewer))
                        raise RuntimeError("cancel")
                self.assertIs(ap.library_top_visibility(self.host, "A", "A"), visibility)

    def test_interval(self):
        owner = ZoneTransitionOwner(self.host)
        old = self.host.state.cards["y"]
        exposure = (("A", old, old.logical_object_id),)
        with patch.object(owner, "reset_zone_change") as reset, patch.object(
            owner, "_interrupted_top", side_effect=[old, self.host.state.cards["x"]]
        ):
            owner._finish_departure_exposure(exposure)
            reset.assert_not_called()
            owner._finish_departure_exposure(exposure)
            reset.assert_called_once_with(old, "library", revealed_library_reorder=True)

    def test_quota(self):
        with patch.object(ap, "additional_land_play_permission_slots", return_value=()):
            for played in (0, 1, 2):
                self.players["A"].stats[ap.LAND_PLAY_ACCOUNTING_STAT] = {
                    "version": ap.LAND_PLAY_ACCOUNTING_VERSION, "played": played, "base_allowance": 1,
                }
                self.assertEqual(bool(ap.land_play_permission_options(self.host, "A")), played == 0)
                if played:
                    for origin in ("exile", "library", "graveyard"):
                        self.assertEqual(resolving_land_play_options(self.host, "A", NS(), origin=origin), ())

    def test_payment(self):
        effect = {"opponent_event_mana_payment_version": 1, "player": "D",
                  "declined_effects": [{"op": "draw", "player": "A"}]}
        self.players["D"].mana_pool = {"R": 9}
        self.assertEqual(departed_payment_effects(self.host, effect), tuple(effect["declined_effects"]))
        self.host.active_seats.append("D")
        self.assertIsNone(departed_payment_effects(self.host, effect))
        with self.assertRaises(ValueError):
            departed_payment_effects(self.host, dict(effect, player="Z"))

    def test_life(self):
        self.players["D"].life = -2
        self.assertEqual(attacked_life(self.host, "D"), -2)
        self.players["B"].life = 12
        self.assertEqual(attacked_life(self.host, "B"), 12)
        with self.assertRaises(ValueError):
            attacked_life(self.host, "Z")
