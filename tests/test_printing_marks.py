import json
import unittest

from common import keep_all, load_assets, make_session
from quorune.card_printing import CardPrinting, PrintingMarks, canonical_printing_name
from quorune.match_hand_display import match_hand_display
from quorune.model import CardInstance


class PrintingMarksTests(unittest.TestCase):
    def test_collector_and_rarity(self):
        self.assertIsNone(CardPrinting.from_dict({}))
        self.assertIsNone(CardPrinting(set_code="ABC").collector_line)
        for number in ("301/300", "301", "001"):
            raw = {"collector_number": number, "set_code": "ABC"}
            plain = CardPrinting.from_dict(raw)
            self.assertEqual(plain.collector_line, number)
            self.assertEqual(plain.to_dict(), raw)
            raw["marks"] = {"rarity": "R"}
            rare = CardPrinting.from_dict(raw)
            self.assertEqual(rare.collector_line, number + " R")
            self.assertEqual(rare.to_dict(), raw)
        for invalid in ("ABC", "1", 1, True, "", "R\n", ["R"]):
            raw["marks"] = {"rarity": invalid}
            self.assertIsNone(CardPrinting.from_dict(raw).marks)

    def test_promotion_and_interchangeable_name(self):
        alias = "A Most Helpful Weaver"
        ordinary = CardPrinting(faces=(alias,))
        self.assertIsNone(ordinary.marks)
        promo = CardPrinting.from_dict({
            **ordinary.to_dict(),
            "marks": {"promotion": "Release event", "version": "Edition B"},
        })
        self.assertEqual(promo.marks.promotion, "Release event")
        self.assertEqual(promo.marks.version, "Edition B")
        self.assertNotEqual(promo, ordinary)
        for printing in (ordinary, promo):
            self.assertEqual(canonical_printing_name(printing.faces[0]), "Origin of Spider-Man")
        self.assertEqual(canonical_printing_name(promo.marks.version), "Edition B")

    def test_edition_separator(self):
        for finish, expected in (
            ("nonfoil", "ABC • EN"), ("foil", "ABC ★ EN"),
            ("etched", "ABC ★ EN"), ("unknown", None), (None, None),
        ):
            printing = CardPrinting(set_code="abc", language="en", finish=finish)
            self.assertEqual(printing.edition_line, expected)
        for code, language in (("ABCD", "en"), ("ABC", "eng"), ("A B", "en")):
            printing = CardPrinting(set_code=code, language=language, finish="foil")
            self.assertIsNone(printing.edition_line)

    def test_credit_and_legal_notice(self):
        for prefix in ("Illus.", "🖌", "🖌️"):
            raw = {"marks": {"credit": prefix + " Ada Ray", "legal": "™ & © 2026 Publisher"}}
            printing = CardPrinting.from_dict(raw)
            self.assertEqual(printing.marks.illustrator, "Ada Ray")
            self.assertEqual(printing.to_dict(), raw)
        self.assertIsNone(PrintingMarks(legal="© Publisher").illustrator)
        for invalid in (
            {"credit": "© Publisher"}, {"credit": "Illus. ™ Publisher"},
            {"legal": "Illus. Ada Ray"}, {"legal": "© Publisher 🖌 Ada Ray"},
            {"promotion": False}, {"version": " "}, {"faces": ["private"]},
        ):
            self.assertIsNone(CardPrinting.from_dict({"marks": invalid}))

    def test_hand_visibility_actions_and_checkpoint(self):
        session = make_session(*load_assets(), players=4, seed=32013)
        keep_all(session)
        state = session.state
        card = state.cards[state.players["A"].zones["hand"][0]]
        card.printing = None
        bare = card.to_dict()
        self.assertNotIn("printing", bare)
        before = session.engine._priority_action_hints("A")
        signature = session.engine.meaningful_action_signature("A")
        card.printing = CardPrinting(
            provider_id="secret-provider", faces=("secret-face",),
            marks=PrintingMarks(version="private-version"),
        )
        restored = CardInstance.from_dict(json.loads(json.dumps(card.to_dict())))
        self.assertEqual(restored.printing, card.printing)
        self.assertEqual(restored.oracle_id, card.oracle_id)
        self.assertEqual(session.engine.meaningful_action_signature("A"), signature)
        self.assertEqual(session.engine._priority_action_hints("A"), before)
        own = match_hand_display(state, "A")
        self.assertIn("private-version", repr(own))
        self.assertNotIn("secret-provider", repr(own))
        self.assertNotIn("secret-face", repr(own))
        for viewer in ("B", "C", "D", "spectator"):
            self.assertNotIn("private-version", repr(match_hand_display(state, viewer)))
        self.assertIsNone(CardInstance.from_dict(bare).printing)
        with self.assertRaisesRegex(RuntimeError, "abort printing edit"):
            with session.engine.transaction():
                card.printing = None
                raise RuntimeError("abort printing edit")
        rolled_back = session.engine.state.cards[card.object_id]
        self.assertEqual(rolled_back.printing, restored.printing)
        self.assertEqual(session.engine.meaningful_action_signature("A"), signature)
