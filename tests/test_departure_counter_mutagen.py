"""Create stock Mutagens from the last-known +1/+1 counters of a qualifying creature."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.departure_counter_copy import DEPARTURE_MUTAGEN_CAPABILITY
from scripts.build_test_database import build_fixture_database


class DepartureCounterMutagenTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "departure-counter-mutagen.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", fixtures / "departure-counter-mutagen-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Ooze", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_ooze_uses_counter_lki_for_bounce_and_simultaneous_sba_departures(self):
        for lethal in (False, True):
            with self.subTest(lethal=lethal):
                session = self.session(6036441 + lethal)
                source = self.add(session.engine, "The Ooze")
                counted = self.add(session.engine, "Grizzly Bears", ref="ooze-counted-bear")
                plain = self.add(session.engine, "Grizzly Bears", ref="ooze-plain-bear")
                foreign = self.add(session.engine, "Grizzly Bears", seat="B", ref="ooze-foreign-bear")
                counted.counters.update({"+1/+1": 2, "charge": 4})
                foreign.counters["+1/+1"] = 1
                self.assert_closed(session, source)
                if lethal:
                    removal = self.add(session.engine, "Black Sun's Zenith", zone="hand")
                    self.assert_closed(session, removal)
                    self.prepare(session, mana={"C": 5, "B": 2})
                    self.checkpoint(session)
                    self.priority(session, "A")
                    result = session.act("pilot:A", {
                        "action_id": "cast:" + removal.ref, "x": 5, "pay": "auto",
                    })
                    self.assertTrue(result.ok, result.summary)
                else:
                    removal = self.add(session.engine, "Unsummon", seat="B", zone="hand")
                    self.add(session.engine, "Island", seat="B", ref="ooze-unsummon-mana")
                    self.prepare(session, mana={"C": 1})
                    self.checkpoint(session)
                    self.cast_for(session, "B", removal, [counted.ref])
                self.resolve_top(session)
                self.assertEqual("graveyard" if lethal else "hand", session.state.cards[counted.object_id].zone)
                if lethal:
                    self.assertEqual("graveyard", session.state.cards[plain.object_id].zone)
                    self.assertEqual("graveyard", session.state.cards[foreign.object_id].zone)
                self.assertEqual(1, self.trigger_count(session, source))
                session = self.replay(session, load=True)
                self.resolve_top(session)
                tokens = [card for card in session.state.cards.values()
                          if card.zone == "battlefield" and card.is_token]
                self.assertEqual(2, len(tokens))
                self.assertTrue(all(card.controller == "A" and card.printed_name == "Mutagen Token" for card in tokens))
                if not lethal:
                    self.priority(session, "A")
                    actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    action, = (item for item in actions if item["id"].startswith("activate:" + tokens[0].ref + ":"))
                    result = session.act("pilot:A", {"action_id": action["id"], "targets": [plain.ref], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                    self.resolve_top(session)
                    self.assertEqual(1, session.state.cards[plain.object_id].counters["+1/+1"])
                self.replay(session, load=True)

    def test_another_controlled_permanent_with_counters_leaving_triggers_investigate(self):
        from quorune.carddb import CardRecord
        from quorune.compiler.fixed_counter_trigger_nodes import fixed_counter_trigger_binding
        from quorune.oracle_ir import compile_oracle_card

        text = (
            "Flying\n"
            "Whenever another permanent you control leaves the battlefield, "
            "if it had counters on it, investigate."
        )
        binding = fixed_counter_trigger_binding(text.splitlines()[1], card_name="Angelic Sleuth")
        self.assertIsNotNone(binding)
        self.assertEqual("permanent.leave", binding.event.value)
        self.assertEqual(
            {
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {"field": "counter_names", "op": "truthy"},
                ]
            },
            binding.public_condition,
        )
        card = CardRecord(
            oracle_id="test-angelic-sleuth-oracle",
            name="Angelic Sleuth",
            mana_cost="{2}{W}",
            mana_value=3.0,
            type_line="Creature — Angel Advisor",
            oracle_text=text,
            power="2",
            toughness="3",
            loyalty=None,
            defense=None,
            colors=("W",),
            color_identity=("W",),
            keywords=("Flying",),
            produced_mana=(),
            layout="normal",
            released_at="2022-04-29",
            legalities={"commander": "legal"},
            faces=(),
            raw={},
        )
        compiled = compile_oracle_card(
            card, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", compiled.status)
        self.assertEqual((), tuple(r for f in compiled.faces for r in f.residuals))

    def test_ooze_requires_the_exact_departure_effect_dependency(self):
        self.assert_requires_capability("82a6fa6f-13c2-4ea3-bec2-c51b56b2783b", DEPARTURE_MUTAGEN_CAPABILITY)

    def test_ooze_lki_quantity_mutation_is_killed(self):
        test = type(self)("test_ooze_uses_counter_lki_for_bounce_and_simultaneous_sba_departures")
        with patch("_quorune_rules_native.native_departure_plus_counter_count", return_value=1):
            self.assert_mutation_detected(test, failures=2)
