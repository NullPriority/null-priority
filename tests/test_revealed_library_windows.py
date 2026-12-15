"""CR 401.2, 603.2, 608.2c, 609.3, 701.20: inspect a bounded private prefix.

The pinned Harbinger ruling uses the full damage dealt, including damage above
a planeswalker's loyalty. Keep private options private until an elected
eligible card is revealed. A declined or impossible selection still bottoms
the unchosen window. Cards outside the window stay in their original order.
"""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.library_selection_capability_shapes import (
    FIXED_LIBRARY_SELECTION_CAPABILITY,
    REVEALED_TOP_RANDOM_BOTTOM_VERSION,
    fixed_library_selection_node_capabilities,
)
from quorune.scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY
from scripts.build_test_database import build_fixture_database


HARBINGER = "Garruk's Harbinger"
WAYFINDER = "Silhana Wayfinder"
GARRUK = "Garruk, Primal Hunter"
JACE = "Jace Beleren"
BODY = "Generic Bound Body"
LAND = "Generic Bound Plains"
INSTANT = "Generic Bound Growth"
OBSERVERS = ("pilot:B", "pilot:C", "pilot:D", "spectator")


class RevealedLibraryWindowTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "revealed-library-windows.sqlite3"
        build_fixture_database(
            [ROOT / "tests/fixtures" / name for name in (
                "bound-effect-program-cards.json", "revealed-library-window-cards.json",
            )], path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition(
            "Private library window",
            [DeckEntry(commander, 1, "commander"), DeckEntry(LAND, 30)],
            [commander],
        )

    def test_compiler_rejects_unbound_amount_wrong_recipient_and_changed_disposition(self):
        def compile_record(record):
            return compile_oracle_card(
                record, capability_registry=self.registry, capability_profile="commander_review",
            )

        for name, expected_event, capability in (
            (HARBINGER, "damage.dealt", SCALAR_AMOUNT_CAPABILITY),
            (WAYFINDER, "permanent.enter.self", FIXED_LIBRARY_SELECTION_CAPABILITY),
        ):
            record = self.db.lookup(name)
            with self.subTest(name=name):
                result = compile_record(record)
                self.assertEqual("exact", result.status, result.material_residuals)
                trigger, = [node for node in result.faces[0].nodes if node.event == expected_event]
                self.assertIn(capability, trigger.capability_dependencies)
                self.assertIn(FIXED_LIBRARY_SELECTION_CAPABILITY, trigger.capability_dependencies)
                self.assertIsNone(trigger.target_schema)
                (effect,) = trigger.effects
                self.assertFalse(effect["public_reveal"])
                self.assertTrue(effect["selected_reveal"])
                self.assertEqual("random", effect["remainder_order"])
                if name == WAYFINDER:
                    self.assertEqual(REVEALED_TOP_RANDOM_BOTTOM_VERSION, effect["schema_version"])
                    for mutation in (
                        {"selected_reveal": False}, {"public_reveal": True},
                        {"selected_destination": "hand"}, {"look_count": True},
                        {"remainder_order": "chosen"}, {"predicate_groups": []},
                    ):
                        self.assertEqual((), fixed_library_selection_node_capabilities(
                            effects=({**dict(effect), **mutation},), target_schema=None, mechanic_ids=trigger.mechanics,
                        ))
                else:
                    self.assertEqual("variable_library_selection", effect["op"])

        for name, original, unrelated in (
            (HARBINGER, "or planeswalker", "or battle"),
            (HARBINGER, "deals combat damage", "deals damage"),
            (HARBINGER, "Garruk planeswalker", "Unrepresented planeswalker"),
            (WAYFINDER, "from among them and put it", "from another library and put it"),
            (WAYFINDER, "Put the rest on the bottom", "Exile the rest on the bottom"),
        ):
            record = self.db.lookup(name)
            mutated = record.oracle_text.replace(original, unrelated)
            self.assertNotEqual(mutated, record.oracle_text)
            with self.subTest(name=name, replaced=unrelated):
                self.assertNotEqual("exact", compile_record(replace(record, oracle_text=mutated)).status)

    def set_window(self, game, names, *, short=False):
        engine = game.engine
        if short:
            for object_id in tuple(game.state.players["A"].zones["library"]):
                engine.move_card(object_id, "outside", log=False, semantic_events=False)
        looked = []
        for index, name in reversed(tuple(enumerate(names))):
            row = self.add(engine, name, zone="library", ref=f"private-window-{index}")
            row.known_to.clear()
            row.revealed_to.clear()
            looked.append(row)
        return tuple(reversed(looked))

    def assert_private_window(self, game, looked, legal, outside=()):
        actor = game.packet("pilot:A", full=True)["decision"]
        self.assertEqual("semantic.choice", actor["kind"])
        self.assertEqual(tuple(card.ref for card in looked), tuple(row["id"] for row in actor["ctx"]["objects"]))
        self.assertEqual({card.ref for card in legal}, set(actor["ctx"]["legal_actions"][0]["choice_schema"]["legal_refs"]))
        for principal in OBSERVERS:
            packet = game.packet(principal, full=True)
            self.assertIsNone(packet.get("decision"))
            serialized = json.dumps(packet)
            for card in (*looked, *outside):
                self.assertNotIn(card.ref, serialized)

    def choose(self, game, principal, cards, *, accepted):
        before = authoritative_state_hash(game.state)
        commands = len(game.commands)
        result = game.act(principal, {"action_id": "choose", "cards": cards})
        self.assertEqual(accepted, result.ok, result.summary)
        if not accepted:
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertEqual(commands, len(game.commands))

    def assert_remainder(self, game, remainder, selected, outside):
        library = game.state.players["A"].zones["library"]
        self.assertEqual({card.object_id for card in remainder}, set(library[:len(remainder)]))
        for principal in OBSERVERS:
            view = game.packet(principal, full=True)
            projected_reveals = [row for row in view.get("events", ()) if row["c"] == "library.reveal"]
            if selected is None:
                self.assertEqual([], projected_reveals)
            else:
                (reveal,) = projected_reveals
                self.assertIn(selected.printed_name, reveal["s"])
                self.assertTrue(reveal["pub"])
            serialized = json.dumps(view)
            for card in (*remainder, *outside):
                self.assertNotIn(card.ref, serialized)
        if selected is not None:
            return game.state.cards[selected.object_id]
        return None

    def test_wayfinder_reveals_only_retained_card_and_replays_optional_and_empty_choices(self):
        for mode in ("selected", "declined", "no_match"):
            with self.subTest(mode=mode):
                game = self.session(40120601 + len(mode))
                names = (INSTANT, LAND, JACE, BODY, LAND) if mode != "no_match" else (
                    INSTANT, JACE, INSTANT, JACE, LAND,
                )
                first, second, third, fourth, outside = self.set_window(game, names)
                window = (first, second, third, fourth)
                source = self.add(game.engine, WAYFINDER, zone="hand")
                self.assert_closed(game, source)
                self.prepare(game, mana={"G": 1, "C": 1})
                self.checkpoint(game)
                self.cast(game, "A", source)
                decision = self.resolve(game)
                if mode == "no_match":
                    self.assertIsNone(decision)
                else:
                    self.assertEqual("semantic.choice", decision.kind)
                    self.assert_private_window(game, window, (second, fourth), (outside,))
                    game = self.replay(game, load=True)
                    self.choose(game, "pilot:C", [second.ref], accepted=False)
                    for bad in ([first.ref], [outside.ref], [second.ref, fourth.ref], {"top": [second.ref]}):
                        self.choose(game, "pilot:A", bad, accepted=False)
                    self.choose(game, "pilot:A", [second.ref] if mode == "selected" else [], accepted=True)
                self.settle(game)

                kept = second if mode == "selected" else None
                selected = self.assert_remainder(game, tuple(card for card in window if card != kept), kept, (outside,))
                library = game.state.players["A"].zones["library"]
                self.assertEqual(outside.object_id, library[-2 if selected else -1])
                public_reveals = [row for row in game.state.events if row.code == "library.reveal"]
                if selected:
                    self.assertEqual((selected.object_id, selected.ref), (library[-1], second.ref))
                    self.assertEqual([LAND], [row.details["cards"][0]["name"] for row in public_reveals])
                    self.assertIn("spectator", public_reveals[0].visibility)
                else:
                    self.assertEqual([], public_reveals)
                self.replay(game)

    def test_harbinger_uses_full_walker_damage_and_same_private_window_for_player_hit(self):
        for hits_walker in (False, True):
            with self.subTest(planeswalker=hits_walker):
                game = self.session(12030601 + hits_walker)
                names = (JACE, INSTANT, BODY, GARRUK, BODY) if hits_walker else (INSTANT, BODY, JACE)
                window = self.set_window(game, names, short=not hits_walker)
                source = self.add(game.engine, HARBINGER, ref="original-harbinger")
                source.acquired_control_turn_count = -1
                self.assert_closed(game, source)
                recipient = "B"
                if hits_walker:
                    walker = self.add(game.engine, JACE, seat="B", ref="combat-defender-jace")
                    walker.counters["loyalty"] = 1
                    walker.annotations["loyalty_initialized"] = True
                    recipient = walker.ref
                self.prepare(game)
                self.checkpoint(game)
                self.attack(game, [(source, recipient)])
                self.until(game, lambda current: self.trigger_count(current, source) == 1)
                self.assertEqual(4, game.state.stack[-1].context["amount"])
                if hits_walker:
                    self.assertEqual("graveyard", game.state.cards[walker.object_id].zone)
                else:
                    self.assertEqual(36, game.state.players["B"].life)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                looked, outside = window[:4], window[4:]
                legal = (looked[2], looked[3]) if hits_walker else (looked[1],)
                self.assert_private_window(game, looked, legal, outside)
                game = self.replay(game, load=True)
                take = legal[-1]
                self.choose(game, "pilot:D", [take.ref], accepted=False)
                self.choose(game, "pilot:A", [looked[0].ref], accepted=False)
                if hits_walker:
                    self.choose(game, "pilot:A", [outside[0].ref], accepted=False)
                self.choose(game, "pilot:A", [take.ref], accepted=True)
                self.settle(game)
                selected = self.assert_remainder(game, tuple(card for card in looked if card != take), take, outside)
                self.assertEqual("hand", selected.zone)
                reveals = [row for row in game.state.events if row.code == "library.reveal"]
                self.assertEqual([selected.printed_name], [row.details["cards"][0]["name"] for row in reveals])
                self.replay(game)
