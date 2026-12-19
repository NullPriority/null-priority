import unittest
from dataclasses import replace

import test_aftermath_rules as aftermath
import test_named_card_copy as named
import test_permanent_composition as composition
from quorune.discover_model import discover_options_fingerprint
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import FrozenMap
from quorune.rules.named_card_copy import (
    CopyCastOrigin, SettleNamedCardCopyIntent, begin_copy_series, cast_options, execute_settlement,
)


class InspectionTests(unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls):
        composition.CompositionCaptureNativeTests.setUpClass.__func__(cls)
        cls.addClassCleanup(cls.temp.cleanup)
        cls.addClassCleanup(cls.db.close)

    def test_private_merged_manifest(self):
        game, root = composition.CompositionCaptureNativeTests.manifested_composition_fixture(
            self, manifested_name="Thraben Gargoyle // Stonewing Antagonizer")
        before = authoritative_state_hash(game.state)
        view = game.projector._obj(root, "pilot:A")
        first, second = view["component_printed_sides"]
        self.assertEqual(["Thraben Gargoyle", "Stonewing Antagonizer"],
                         [side["name"] for side in first["printed_sides"]])
        self.assertEqual({}, second)
        for viewer in ("pilot:B", "spectator"):
            self.assertNotIn("component_printed_sides", game.projector._obj(root, viewer))
        detached = {}
        game.projector._add_printed_sides(detached, replace(root), "pilot:A")
        self.assertEqual({}, detached)
        self.assertEqual(before, authoritative_state_hash(game.state))


class SeriesTests(unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls):
        aftermath.AftermathRuntimeTests.setUpClass.__func__(cls)
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.addClassCleanup(cls.db.close)

    def check_series(self, name, faces):
        for index, face in enumerate(faces):
            with self.subTest(face=face):
                game, parent = named.NamedCardCopyTests.copy_resolution(self, 29012 + index)
                engine = game.engine
                game.state.players["A"].mana_pool.update({"W": 1})
                original = aftermath.AftermathRuntimeTests.add(self, engine, name, zone="exile", seat="B")
                ref, = begin_copy_series(engine, item=parent, actor="A", origin=CopyCastOrigin.EXILE,
                                         originals=(named.NamedCardCopyTests.identity_of(original),))
                options = cast_options(engine, item=parent, actor="A", ref=ref)
                self.assertEqual(faces, tuple(row["face"] for row in options))
                response = {"card": ref, "cost_option": options[index]["id"], "pay": "auto"}
                intent = SettleNamedCardCopyIntent("A", parent.ref, ref, discover_options_fingerprint(options),
                                                   FrozenMap(response))
                before = authoritative_state_hash(game.state)
                with self.assertRaises(GameRuleError):
                    execute_settlement(engine, replace(intent, response=FrozenMap(dict(response, face=faces[1-index]))))
                self.assertEqual(before, authoritative_state_hash(game.state))
                execute_settlement(engine, intent)
                placed = game.state.cards[game.state.stack[-1].card_object_id]
                self.assertEqual(face, placed.active_face)
                if len(faces) == 2 and name == "Generic Split Draw":
                    view = engine._effective_card_data(placed)
                    self.assertEqual(face, view["name"])
                    self.assertEqual(("{W}", "{3}{U}")[index], view["mana_cost"])

    def test_split_series(self):
        self.check_series("Generic Split Draw", ("First Draw", "Second Draw"))

    def test_modal_series(self):
        self.check_series("Generic Modal Cast", ("Modal Draw", "Modal Body"))
