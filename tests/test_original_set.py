"""Contrary examples and public snapshot controls for CR 206.3."""

from dataclasses import replace
from types import SimpleNamespace
import unittest

from quorune.carddb import CardRecord
from quorune.card_printing import CardPrinting
from quorune.compiler.original_set import OriginalSet, _name_index
from quorune.model import CardInstance
from quorune.shared_type_doors import SharedTypeDoors


def record(name, *, edition="chr"):
    return CardRecord(
        oracle_id="fixture:reprint", name=name, mana_cost="", mana_value=0,
        type_line="Artifact", oracle_text="", power=None, toughness=None,
        loyalty=None, defense=None, colors=(), color_identity=(), keywords=(),
        produced_mana=(), layout="normal", released_at="1995-07-01",
        legalities={}, faces=(), raw={"set": edition},
    )


def permanent(ref, name, controller="A", **changes):
    return CardInstance(
        object_id="object-" + ref, ref=ref, oracle_id="fixture:" + ref,
        printed_name=name, owner="A", controller=controller, zone="battlefield",
        **changes,
    )


class Snapshot:
    def __init__(self, *cards):
        self.state = SimpleNamespace(cards={card.object_id: card for card in cards})
        self.effective = {card.ref: card.printed_name for card in cards}
        self.reads = []

    def _effective_card_data(self, card):
        self.reads.append(card.ref)
        return {"name": self.effective[card.ref]}


class OriginalSetTests(unittest.TestCase):
    def test_original_membership_ignores_expansion_symbol_and_release_date(self):
        self.assertTrue(OriginalSet.CITY.matches_card(record("Aladdin")))
        self.assertFalse(OriginalSet.CITY.matches_card(record("Mountain", edition="arn")))
        self.assertFalse(OriginalSet.CITY.matches_card(record("Amulet of Kroog", edition="arn")))
        self.assertFalse(OriginalSet.CITY.matches_card(replace(record("Aladdin"), layout="token")))
        for selector, name in ((OriginalSet.SYLEX, "Amulet of Kroog"),
                               (OriginalSet.CHIME, "Abbey Matron")):
            with self.subTest(selector=selector):
                self.assertFalse(selector.matches_card(record(name)))

    def test_card_faces_use_rules_names_instead_of_display_text(self):
        faces = ({"name": "Mountain"}, {"name": "Aladdin"})
        card = replace(record("Mountain // Aladdin"), layout="split", faces=faces)
        self.assertTrue(OriginalSet.CITY.matches_card(card))
        self.assertFalse(OriginalSet.CITY.matches_card(replace(card, layout="transform")))
        self.assertFalse(OriginalSet.CITY.matches_card(record("Mountain // Aladdin")))

    def test_disjoint_lists_keep_internal_punctuation_and_final_names(self):
        groups = (
            (OriginalSet.CITY, 77, ("Abu Ja'far", "Danda\u0302n", "Ydwen Efreet")),
            (OriginalSet.SYLEX, 85, ("Amulet of Kroog", "Circle of Protection: Artifacts",
                                     "Mishra's Workshop", "Yotian Soldier")),
            (OriginalSet.CHIME, 115, ("Abbey Gargoyles", "Reveka, Wizard Savant", "Wizards' School")),
        )
        for selector, size, names in groups:
            with self.subTest(selector=selector):
                self.assertEqual(size, len(_name_index(selector)))
                host = Snapshot(*(permanent(str(i), name) for i, name in enumerate(names)))
                self.assertEqual(tuple(map(str, range(len(names)))), selector.permanent_refs(host))
                for other in OriginalSet:
                    if other is not selector:
                        self.assertTrue(_name_index(selector).isdisjoint(_name_index(other)))
                        self.assertEqual((), other.permanent_refs(host))
        partial = Snapshot(permanent("a", "Reveka"), permanent("b", "Wizard Savant"))
        self.assertEqual((), OriginalSet.CHIME.permanent_refs(partial))

    def test_references_bind_exactly_and_do_not_guess_by_substring(self):
        for source, expected in (
            ("Golgothian Sylex", OriginalSet.SYLEX),
            ("City in a Bottle", OriginalSet.CITY),
            ("Apocalypse Chime", OriginalSet.CHIME),
        ):
            self.assertIs(expected, OriginalSet.for_source(source))
        for other in ("Sylex", "Antiquities", "City in a Bottle ", "", "Aladdin"):
            with self.assertRaises(ValueError):
                OriginalSet.for_source(other)

    def test_simultaneous_renames_recompute_across_controllers_and_rewind(self):
        cards = [
            permanent("z", "Aladdin"), permanent("b", "Amulet of Kroog", "B"),
            permanent("c", "Abbey Matron", "C"), permanent("a", "Aladdin", "D", is_token=True),
        ]

        def replay(order):
            host = Snapshot(*order)
            original = dict(host.effective)

            def query():
                return tuple(selector.permanent_refs(host) for selector in OriginalSet)

            before = query()
            host.effective.update(z="Forest", b="Abbey Matron", c="Amulet of Kroog", a="")
            after = query()
            host.effective = original
            return before, after, query()

        expected = (("a", "z"), ("b",), ("c",))
        result = replay(cards)
        self.assertEqual((expected, ((), ("c",), ("b",)), expected), result)
        self.assertEqual(result, replay(reversed(cards)))

    def test_unknown_private_and_phased_objects_never_read_or_appear(self):
        host = Snapshot(
            permanent("public", "Aladdin"),
            permanent("face", "Aladdin", face_down=True),
            permanent("out", "Aladdin", phased_out=True),
            permanent("other", "Aladdin", object_kind="emblem"),
            *(replace(permanent(zone, "Aladdin"), zone=zone)
              for zone in ("hand", "library", "graveyard", "exile", "stack", "command")),
        )
        self.assertEqual(("public",), OriginalSet.CITY.permanent_refs(host))
        self.assertEqual(["public"], host.reads)

    def test_public_rules_names_can_span_sets_without_splitting_display_strings(self):
        names = ("Amulet of Kroog", "Abbey Matron")
        room = permanent("room", " // ".join(names), shared_type_doors=SharedTypeDoors(names, names))
        display_only = permanent("display", room.printed_name)
        host = Snapshot(room, display_only)
        self.assertEqual(("room",), OriginalSet.SYLEX.permanent_refs(host))
        self.assertEqual(("room",), OriginalSet.CHIME.permanent_refs(host))
        room.shared_type_doors = room.shared_type_doors.lock(names[0])
        host.effective["room"] = names[1]
        self.assertEqual((), OriginalSet.SYLEX.permanent_refs(host))
        self.assertEqual(("room",), OriginalSet.CHIME.permanent_refs(host))
        room.shared_type_doors = room.shared_type_doors.lock(names[1])
        host.effective["room"] = ""
        self.assertEqual((), OriginalSet.CHIME.permanent_refs(host))

    def test_public_printing_marks_neither_select_nor_exclude_permanents(self):
        host = Snapshot(
            permanent("later", "Aladdin", printing=CardPrinting(set_code="chr", language="ja")),
            permanent("original", "Mountain", printing=CardPrinting(set_code="arn")),
            permanent("changed", "Aladdin", printing=CardPrinting(set_code="arn")),
        )
        host.effective["changed"] = "Yotian Soldier"
        self.assertEqual(("later",), OriginalSet.CITY.permanent_refs(host))
        self.assertEqual(("changed",), OriginalSet.SYLEX.permanent_refs(host))
        self.assertEqual((), OriginalSet.CHIME.permanent_refs(host))
