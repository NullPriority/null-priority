"""Synthetic review inputs do not approve a printing."""
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase, FrameDescription, PrintingReference, build_card_database
from quorune.carddb_characteristics import base_card_characteristics, public_object_rules_names
from quorune.deck import DeckEntry, _construction_issue
from quorune.designated_construction import printed_identity
from quorune.engine import CommanderEngine
from quorune.model import CardInstance
from quorune.prototype_model import PrototypeSpec
from quorune.util import stable_json


class ImportTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "catalog"
        (self.root / "rulings").write_bytes(b"")

    def build(self, row, reviews=None):
        cards = self.root / "cards"
        cards.write_bytes(stable_json(row).encode() + b"\n")
        build_card_database(cards, self.root / "rulings", self.path, overwrite=True,
                            frame_reviews=reviews)

    def test_repair288_oracle_ImportTests_frames(self):
        for kind, fields, geometry in (
            ("Case", {"type_line": "Enchantment — Case"},
             dict(art="vertical-left", type_position="bottom")),
            ("Class", {"type_line": "Enchantment — Class"},
             dict(art="vertical-left", type_position="bottom", striated=True, level_bars=2)),
            ("Saga", dict(type_line="Enchantment Creature — Saga Beast", power="3", toughness="4",
                          oracle_text="I — Draw a card.\nFlying"),
             dict(printed_stats=("3", "4"), lower_text=("Flying",))),
            ("Prototype", dict(type_line="Artifact Creature — Construct", power="5", toughness="5",
                               mana_cost="{5}", oracle_text="Prototype {1}{B} — 1/1\nDeathtouch",
                               keywords=["Prototype", "Deathtouch"]),
             dict(smaller_inset="below-type", inset_keyword="Prototype",
                  prototype=PrototypeSpec("{1}{B}", 1, 1))),
            ("Omen", dict(layout="adventure", name="Body // Warning",
                          card_faces=[dict(name="Body", type_line="Creature — Dragon"),
                                      dict(name="Warning", type_line="Instant — Omen")]),
             dict(smaller_inset="within-text", inset_face="Warning")),
        ):
            with self.subTest(kind=kind):
                row = dict(id="p", oracle_id="o", illustration_id="art", name="Example")
                row.update(fields)
                ref = PrintingReference("p", "o", sha256(stable_json(row).encode()).hexdigest())
                frame = FrameDescription(ref, kind, **geometry)
                self.build(row, [frame])
                with CardDatabase(self.path) as db:
                    self.assertNotIn("illustration_id", db.by_oracle_id("o").raw)
                before = self.path.read_bytes()
                for source, reviews in ((row, [replace(frame, art="vertical-right")]),
                                        (dict(row, illustration_id="swapped"), [frame]),
                                        (row, [frame, frame]), (row, [])):
                    with self.assertRaises(ValueError):
                        self.build(source, reviews)
                    self.assertEqual(before, self.path.read_bytes())

    def test_repair288_oracle_ImportTests_colors(self):
        for extra in ({}, {"colors": None}):
            self.build(dict(name="Void", oracle_id="o", mana_cost="{R}", keywords=["Devoid"], **extra))
            with CardDatabase(self.path) as db:
                self.assertEqual((), db.by_oracle_id("o").colors)
        for flag, expected in (({}, ("U", "R")), (dict(colors_explicit=True), ("U",))):
            self.build(dict(name="Left // Right", oracle_id="o", layout="split",
                            card_faces=[dict(name="Left", mana_cost="{R}", colors=[], **flag),
                                        dict(name="Right", mana_cost="{U}", type_line="Instant")]))
            with CardDatabase(self.path) as db:
                self.assertEqual(expected, db.by_oracle_id("o").colors)

    def test_repair288_oracle_ImportTests_kindred(self):
        row = dict(name="Example", oracle_id="o", type_line="Tribal Instant")
        self.build(row)
        with CardDatabase(self.path) as db:
            record = db.by_oracle_id("o")
            self.assertIsNone(_construction_issue(record))
            self.assertIn("Kindred", _construction_issue(replace(record, type_line="Kindred")))
        with self.assertRaisesRegex(ValueError, "Kindred"):
            self.build(dict(row, type_line="Tribal — Elf"))

    def test_circled(self):
        self.build(dict(name="Cryptic Spires", oracle_id="o", type_line="Land",
                        oracle_text="As you create your deck, circle two of the colors below."))
        with CardDatabase(self.path) as db:
            entry = DeckEntry("Cryptic Spires", circled=("B", "R"))
            card = DeckEntry(**entry.to_dict()).printed_record(db)
            self.assertEqual(frozenset("BR"), printed_identity(card))
            self.assertIsNone(_construction_issue(card, circled=True))
            self.assertTrue(_construction_issue(card))
            entry.quantity = 2
            with self.assertRaises(ValueError):
                entry.printed_record(db)

    def test_commander_registration_preserves_circled_colors(self):
        from quorune.commander import _register_commander_deck
        from quorune.deck import DeckDefinition
        from quorune.model import GameConfig, PlayerState

        self.build(dict(name="Cryptic Spires", oracle_id="o", type_line="Land",
                        oracle_text="As you create your deck, circle two of the colors below."))
        with CardDatabase(self.path) as db:
            deck = DeckDefinition(
                name="circled-test",
                commanders=[],
                entries=[DeckEntry("Cryptic Spires", circled=("B", "R"))],
            )
            player = PlayerState(seat="A", name="A", life=40)
            cards = {}
            _register_commander_deck(db, None, deck, GameConfig(), player, ["A", "B"], cards, {})
            self.assertEqual(1, len(cards))
            registered = next(iter(cards.values()))
            self.assertEqual(("B", "R"), registered.initial_identity.printed)

    def test_command_names(self):
        from quorune.ring_model import RingEmblemState, RingStateError
        from quorune.ring_state import RING_STATE_ANNOTATION, _owned_emblem_identity

        card = CardInstance("id", "ref", "custom-emblem:x", "The Ring", "A", "A", "command",
                            object_kind="emblem")
        self.assertEqual((), public_object_rules_names(card, {"name": "The Ring"}))
        ring = RingEmblemState("A", _owned_emblem_identity(card, "A"), 1)
        card.annotations[RING_STATE_ANNOTATION] = ring.to_dict()
        values = base_card_characteristics(card, None)
        self.assertEqual(("The Ring",), public_object_rules_names(card, values))
        self.assertEqual((), public_object_rules_names(card, {"name": "An impostor"}))
        with self.assertRaises(RingStateError):
            public_object_rules_names(replace(card, object_id="other"), values)

    def test_copied_adventure(self):
        from quorune.rules.casting.face_queries import offered_cast_methods, prospective_cast_card
        from quorune.rules.casting.model import CastProposalError

        self.build(dict(name="Hero // Journey", oracle_id="source", layout="adventure",
                        card_faces=[dict(name="Hero", type_line="Creature — Human"),
                                    dict(name="Journey", type_line="Instant — Adventure")]))
        card = CardInstance("id", "ref", "physical", "Other", "A", "A", "outside",
                            object_kind="card_copy",
                            annotations={"copy_overrides": {"_copiable_oracle_id": "source"}})
        with CardDatabase(self.path) as db:
            host = SimpleNamespace(card_db=db)
            host.card_record = lambda c: CommanderEngine.card_record(host, c)
            host._select_cast_face = lambda r, n: CommanderEngine._select_cast_face(host, r, n)
            view = prospective_cast_card(host, card, "Journey")
            self.assertEqual(((None, "Journey"),), offered_cast_methods(host, view))
            with self.assertRaises(CastProposalError):
                prospective_cast_card(host, view, "Hero")
            self.assertEqual("physical", card.oracle_id)
