import unittest
from dataclasses import dataclass
from types import SimpleNamespace as NS

from quorune.copy_value_types import CopySnapshot
from quorune.entry_copy import COPIABLE_ORACLE_FIELD, copied_entry_preview, finalized_copy_event
from quorune.model import CardInstance
from quorune.replacement.operations import SetField, CreateAffectedObjectCounter
from quorune.token_creation_identity import (
    _preview_token_object, _new_token_identity, TokenCreationError,
)
from quorune.token_copy_recipes import TokenCopyExceptionSpec
from quorune.token_copy_runtime import _prepare_copy_batch


@dataclass(frozen=True)
class Event:
    payload: dict
    children: tuple = ()
    event_id: str = "move"


class Catalog:
    def lookup(self, name, *, fuzzy, prefer_deck_cards, nameable_only=False):
        if name not in ("Collision", "Tarmogoyf", "Only"):
            raise AssertionError(name)
        if nameable_only and name == "Only":
            raise KeyError(name)
        card = nameable_only or name == "Tarmogoyf"
        return NS(layout="normal" if card else "token", name=name,
                  oracle_id="oracle" if card else "token")


class TokenTests(unittest.TestCase):
    def setUp(self):
        self.host = NS(seats=["A", "B", "C"], card_db=Catalog(),
                       state=NS(players={"B": NS(zones={"battlefield": []})}, predefined_token_name_version=1, token_copy_value_version=1),
                       _stable_runtime_id=lambda namespace, ref: ref,
                       _type_parts=lambda line: (set(line.lower().split()), set(), set()))

    def preview(self, name, **values):
        return _preview_token_object(self.host, "B", dict(name=name, characteristics=values))

    def test_template(self):
        first = self.preview("Treasure", keywords=["Indestructible"])
        values = first.annotations["copy_overrides"]
        self.assertEqual(["Indestructible"], values["keywords"])
        self.assertTrue(values["activated_abilities"])
        committed = _new_token_identity(self.host, name="Treasure",
                                        characteristics={"keywords": ["Indestructible"]}, ref="T")
        self.assertEqual(first.annotations, committed[3])
        values["activated_abilities"].clear()
        plain = self.preview("Treasure").annotations["copy_overrides"]
        self.assertTrue(plain["activated_abilities"])
        self.assertNotIn("keywords", plain)
        self.assertNotIn("activated_abilities", self.preview("Treasure", type_line="Creature").annotations["copy_overrides"])
        with self.assertRaises(TokenCreationError):
            self.preview("Treasure", keywords="Flying")

    def test_repair280_token_TokenTests_catalog(self):
        for name in ("Collision", "Tarmogoyf"):
            self.assertEqual("oracle", self.preview(name).oracle_id)
            self.assertEqual("oracle", _new_token_identity(self.host, name=name, characteristics={}, ref="T")[1])
        for name in ("Only", "Incubator", "Heartwood"):
            with self.assertRaises(TokenCreationError):
                self.preview(name)
        self.assertNotEqual("oracle", self.preview("Tarmogoyf", power="1", toughness="1").oracle_id)

    def test_retained(self):
        raw = dict(oracle_id="old", printed_name="Old", annotations={},
                   characteristics=dict(type_line="Creature", color_indicator=["U"], keywords=["Flying"]))
        spec = dict(copy_of="departed", copy_snapshot=raw, copy_source_zone="exile")
        first = _preview_token_object(self.host, "B", spec)
        raw["characteristics"]["keywords"].clear()
        values = first.annotations["copy_overrides"]
        self.assertEqual(["Flying"], values["keywords"])
        self.assertEqual(["U"], values["colors"])
        with self.assertRaises(TokenCreationError):
            _preview_token_object(self.host, "B", dict(copy_snapshot=raw))
        for key in ("transform_count", "keyword_counter_timestamps", "blocking", "renowned"):
            with self.assertRaises(ValueError):
                CopySnapshot({COPIABLE_ORACLE_FIELD: "old", key: None})

    def test_repair280_token_TokenTests_batch(self):
        from unittest.mock import patch
        def snapshot(host, model):
            return dict(oracle_id="old", printed_name="Old", annotations={},
                        characteristics=dict(type_line=model.ref))
        with patch("quorune.token_creation.token_copy_snapshot", snapshot):
            for line in ("Kindred Instant", "Battle Sorcery", "Kindred"):
                result = _prepare_copy_batch(self.host, "B", [NS(ref=line)], TokenCopyExceptionSpec())
                self.assertEqual(((), set(), set(), ()), result)

    def test_repair280_token_TokenTests_types(self):
        from quorune.token_creation import _prohibited_token_types
        for kind in ("battle", "artifact", "enchantment", "creature", "planeswalker", "land"):
            types = {kind, "kindred"}
            self.assertFalse(_prohibited_token_types(types))
            self.assertEqual(kind == "land", _prohibited_token_types(types, spell=True))
            self.assertTrue(_prohibited_token_types(types | {"instant"}, spell=True))

    def test_repair280_token_TokenTests_status(self):
        card = CardInstance("1", "R", "O", "Card", "A", "B", "exile", tapped=True,
                            face_down=True, counters={"charge": 3})
        payload = {"entry_copy": {COPIABLE_ORACLE_FIELD: "new"}}
        plan = NS(event=Event(payload))
        preview = copied_entry_preview(card, plan)
        self.assertFalse(preview.tapped or preview.face_down or preview.phased_out or preview.counters)
        self.assertTrue(card.tapped and card.face_down and card.counters)
        payload["tapped"] = True
        self.assertTrue(copied_entry_preview(card, plan).tapped)
        payload["tapped"] = 1
        with self.assertRaises(ValueError):
            copied_entry_preview(card, plan)

    def test_repair280_token_TokenTests_choices(self):
        def choice(key):
            return NS(effect_id=key, occurrence_id=key, operations=(
                SetField("entry_copy", {"program": key}),
                CreateAffectedObjectCounter("+1/+1", 3, "B", key)))
        def row(key):
            return NS(event_id="move", path=(), effect_id=key)
        effects = (choice("ego"), choice("clone"))
        children = tuple(NS(kind="counter.place", payload={"source": key})
                         for key in ("ego", "ambient", "clone"))
        event = Event({"entry_copy": {"program": "clone"}}, children)
        journal = (row("ego"), row("clone"))
        result = finalized_copy_event(event, effects, journal)
        self.assertEqual(children[1:], result.children)
        self.assertEqual(result, finalized_copy_event(event, effects, journal))
        self.assertEqual(children, event.children)
        first = Event({"entry_copy": {"program": "ego"}}, children[:2])
        self.assertIs(first, finalized_copy_event(first, effects, (row("ego"), row("decline:clone"))))
        with self.assertRaises(ValueError):
            finalized_copy_event(first, effects, journal)
