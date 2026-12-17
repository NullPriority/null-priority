import hashlib
from pinned_heading import check_heading
import unittest

from quorune.commander_pairing import intrinsic_commander_eligibility


class CommanderAssuranceTests(unittest.TestCase):
    def test_intrinsic_eligibility_boundaries(self):
        for kind, subtype, power, toughness, allowed in (
            ("creature", "", "*", "*", True),
            ("artifact", "vehicle", None, None, True),
            ("artifact", "spacecraft", "0", "0", True),
            ("artifact", "spacecraft", "*", "2", True),
            ("artifact", "spacecraft", None, None, False),
            ("artifact", "spacecraft", "2", None, False),
            ("artifact", "spacecraft", None, "3", False),
            ("artifact", "", "2", "3", False),
            ("planeswalker", "", None, None, False),
        ):
            for legendary in (True, False):
                with self.subTest(kind=kind, subtype=subtype, power=power,
                                  toughness=toughness, legendary=legendary):
                    self.assertIs(allowed and legendary, intrinsic_commander_eligibility(
                        {kind}, {subtype} if subtype else set(),
                        {"legendary"} if legendary else set(), power, toughness,
                    ))

    def test_brawl_heading(self):
        check_heading(self, "903.12", "abcdefgh", 7037, len("Brawl Option"), hashlib.sha256("Brawl Option".encode()).hexdigest())

    def test_draft_heading(self):
        check_heading(self, "903.13", "abcdefg", 7055, len("Commander Draft"), hashlib.sha256("Commander Draft".encode()).hexdigest())
