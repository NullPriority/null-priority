from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quorune.rules.casting.costs import revalidate_improvise_payment


class ImproviseReservationTests(TestCase):
    def test_unique_reservation_across_tap_roles(self):
        artifact = SimpleNamespace(ref="chosen")
        with patch("quorune.rules.casting.costs._improvise_candidates", return_value=(artifact,)):
            proposal = SimpleNamespace(seat="B", tap_cost_refs=("other", "chosen"))
            revalidate_improvise_payment(None, proposal, ["chosen"])
            for taps in (("other",), ("chosen", "chosen")):
                proposal.tap_cost_refs = taps
                with self.subTest(taps=taps), self.assertRaises(ValueError):
                    revalidate_improvise_payment(None, proposal, ["chosen"])
