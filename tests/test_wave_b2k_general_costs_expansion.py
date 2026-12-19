from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace
import unittest

from quorune.activation_usage import (
    ActivationUsageError,
    permanent_activated_this_turn,
    record_permanent_activation,
)
from quorune.carddb import CardRecord, ExpansionSymbolReview, PrintingReference
from quorune.model import Event, EventJournal
from quorune.rules.general_actions import dilemmas_this_turn
from quorune.self_cast_reductions import PartyRoles, SelfCastReductionError


class WaveB2kGeneralCostsExpansionTests(unittest.TestCase):
    def test_permanent_activated_this_turn_rejects_future_turn_marker(self):
        card = SimpleNamespace(
            zone="battlefield",
            logical_object_id="p1@1",
            annotations={},
        )
        record_permanent_activation(card, "p1@1", 3)
        self.assertTrue(permanent_activated_this_turn(card, turn_sequence=3))
        self.assertFalse(permanent_activated_this_turn(card, turn_sequence=4))
        with self.assertRaisesRegex(ActivationUsageError, "future turn"):
            permanent_activated_this_turn(card, turn_sequence=2)
        # Returning as a new incarnation does not inherit the old turn marker.
        card.logical_object_id = "p1@2"
        self.assertFalse(permanent_activated_this_turn(card, turn_sequence=3))

    def test_dilemmas_this_turn_rejects_future_turn_event(self):
        state = SimpleNamespace(events=EventJournal(), turn_sequence=2, players={"A": None, "B": None})
        state.events.append(Event(1, 1, 2, "A", "main", "main", "A", "stack.cast", "", {"stack": "S1", "modes": ["m1"]}))
        self.assertEqual(1, dilemmas_this_turn(state, "A"))
        state.events.append(Event(2, 1, 3, "A", "main", "main", "A", "stack.cast", "", {"stack": "S2", "modes": ["m1"]}))
        with self.assertRaisesRegex(ValueError, "future turn"):
            dilemmas_this_turn(state, "A")

    def test_expansion_symbol_review_normalizes_lang_and_rarity_case(self):
        def make_record(raw):
            return CardRecord(
                oracle_id="bird", name="Bird", mana_cost="{W}", mana_value=1,
                type_line=raw["type_line"], oracle_text="", power="1", toughness="1",
                loyalty=None, defense=None, colors=("W",), color_identity=("W",),
                keywords=(), produced_mana=(), layout="normal", released_at="2020-01-01",
                legalities={}, faces=(), raw=raw,
            )

        for raw, review in (
            ({"id": "p1", "oracle_id": "bird", "set": "5ED", "lang": "ZHS", "rarity": "COMMON", "type_line": "Creature"},
             ExpansionSymbolReview("black", True, True)),
            ({"id": "p2", "oracle_id": "bird", "set": "EXO", "lang": "EN", "rarity": "MYTHIC", "type_line": "Creature"},
             ExpansionSymbolReview("red-orange", False, False)),
            ({"id": "p3", "oracle_id": "bird", "set": "TSB", "lang": "EN", "rarity": "SPECIAL", "type_line": "Creature"},
             ExpansionSymbolReview("purple", False, False)),
        ):
            with self.subTest(raw=raw):
                source = json.dumps(raw).encode()
                ref = PrintingReference(raw["id"], "bird", hashlib.sha256(source).hexdigest(), review)
                ref.verify(make_record(raw), source)

        # Contradictory Stronghold / Urza's Saga era flags and null released_at fail closed.
        for raw, review in (
            ({"id": "p4", "oracle_id": "bird", "set": "sth", "lang": "en", "rarity": "common", "type_line": "Creature"},
             ExpansionSymbolReview("black", False, False)),
            ({"id": "p5", "oracle_id": "bird", "set": "usg", "lang": "en", "rarity": "rare", "type_line": "Creature"},
             ExpansionSymbolReview("gold", True, False)),
            ({"id": "p6", "oracle_id": "bird", "set": "exo", "lang": "en", "rarity": "rare", "type_line": "Creature", "released_at": None},
             ExpansionSymbolReview("gold", False, False)),
        ):
            with self.subTest(bad=raw):
                source = json.dumps(raw).encode()
                ref = PrintingReference(raw["id"], "bird", hashlib.sha256(source).hexdigest(), review)
                with self.assertRaises(ValueError):
                    ref.verify(make_record(raw), source)

    def test_party_roles_full_and_choose(self):
        c1 = SimpleNamespace(object_id="1", logical_object_id="1@1", zone="battlefield", controller="A", phased_out=False, _tl="Creature — Cleric Rogue")
        c2 = SimpleNamespace(object_id="2", logical_object_id="2@1", zone="battlefield", controller="A", phased_out=False, _tl="Creature — Warrior")
        c3 = SimpleNamespace(object_id="3", logical_object_id="3@1", zone="battlefield", controller="A", phased_out=False, _tl="Creature — Wizard")
        c4 = SimpleNamespace(object_id="4", logical_object_id="4@1", zone="battlefield", controller="A", phased_out=False, _tl="Creature — Rogue")
        host = SimpleNamespace(
            state=SimpleNamespace(
                players={"A": SimpleNamespace(in_game=True, zones={"battlefield": ["1", "2", "3"]})},
                cards={"1": c1, "2": c2, "3": c3, "4": c4},
            ),
            _effective_card_data=lambda c: {"type_line": c._tl},
            _type_parts=lambda tl: ({"creature"}, {w.casefold() for w in tl.split("—", 1)[1].split()}, set()),
        )
        self.assertFalse(PartyRoles.for_player(host, "A").full)
        self.assertEqual(3, PartyRoles.for_player(host, "A").size)
        host.state.players["A"].zones["battlefield"].append("4")
        self.assertTrue(PartyRoles.for_player(host, "A").full)
        self.assertEqual(("1@1", "4@1", "2@1", "3@1"), PartyRoles.choose(
            host, "A", (("wizard", "3@1"), ("cleric", "1@1"), ("warrior", "2@1"), ("rogue", "4@1")),
        ))
        # Reusing the same creature for two roles fails closed.
        with self.assertRaises(SelfCastReductionError):
            PartyRoles.choose(host, "A", (("cleric", "1@1"), ("rogue", "1@1")))
