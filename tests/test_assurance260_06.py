"""Status and characteristics across copy boundaries."""

from dataclasses import replace
import unittest

import test_activated_self_transform as transform
import test_nonmodal_face_mana_value as nonmodal
from quorune.carddb_characteristics import base_card_characteristics
from quorune.entry_results import expire_copy_scope, record_temporary_copy
from quorune.oracle_ir import compile_oracle_card
from quorune.replacement.face_status_copy import CopyExpiry
from quorune.rules.copied_flip_faces import current_flipped_status
from quorune.rules.room_copy_values import room_copy_characteristics
from quorune.shared_type_doors import SharedTypeDoors


class CopyScopeTests(unittest.TestCase):
    def fixture(self, cls):
        cls.setUpClass()
        self.addCleanup(cls.tearDownClass)
        return cls()

    def test_irrelevant_flip_survives_temporary_copy_and_reload(self):
        witness = self.fixture(transform.TriggeredTransformRuntimeTests)
        for flipped, expected in ((False, "Faithful Squire"), (True, "Kaiso, Memory of Loyalty")):
            with self.subTest(flipped=flipped):
                game = witness.session(2600601 + int(flipped))
                card = witness.add(game.engine, "Faithful Squire // Kaiso, Memory of Loyalty")
                model = witness.add(game.engine, "Generic Bound Body", seat="B")
                card.active_face = expected
                identity = card.logical_object_id
                record = witness.db.by_oracle_id(card.oracle_id)
                self.assertEqual(expected, base_card_characteristics(card, record)["name"])
                record_temporary_copy(card, game.engine._copyable_characteristics(model))
                witness.checkpoint(game)
                for session in (game, witness.replay(game, load=True)):
                    current = session.state.cards[card.object_id]
                    self.assertEqual("Generic Bound Body", session.engine.display_name(current.object_id))
                    self.assertIs(flipped, current_flipped_status(session.engine, current))
                    expire_copy_scope(current, CopyExpiry.END_OF_TURN)
                    self.assertEqual(identity, current.logical_object_id)
                    self.assertEqual(expected, session.engine.display_name(current.object_id))
                    self.assertIs(flipped, current_flipped_status(session.engine, current))

    def test_printed_and_copied_room_share_only_unlocked_text(self):
        witness = self.fixture(nonmodal.NonmodalFaceManaValueRuntimeTests)
        game = witness.session(2600603)
        title = "Bottomless Pool // Locker Room"
        room = witness.add(game.engine, title, zone="hand")
        witness.prepare(game, mana={"C": 6, "U": 4})
        witness.checkpoint(game)
        witness.cast_room_half(game, room, "Bottomless Pool", reserve={"C": 4, "U": 1})
        source = game.state.cards[room.object_id]
        record = witness.db.lookup(title)
        values = game.engine._copyable_characteristics(source)
        names = ("Bottomless Pool", "Locker Room")
        for indices, cost in (((), ""), ((0,), "{U}"), ((1,), "{4}{U}"), ((0, 1), "{U} // {4}{U}")):
            with self.subTest(indices=indices):
                unlocked = tuple(names[i] for i in indices)
                printed = replace(source, shared_type_doors=SharedTypeDoors(names, unlocked))
                copy = replace(source, shared_type_doors=SharedTypeDoors(names, unlocked, printed=False),
                               annotations={"copy_overrides": values})
                base = base_card_characteristics(printed, record)
                projected = room_copy_characteristics(copy, values)
                text = "\n".join(record.faces[i]["oracle_text"] for i in indices)
                for data, key in ((base, "oracle_text"), (projected, "display_text")):
                    self.assertEqual(" // ".join(unlocked), data["name"])
                    self.assertEqual(cost, data["mana_cost"])
                    self.assertEqual(text, data[key])
                    self.assertEqual(record.faces[0]["type_line"], data["type_line"])
                self.assertEqual("", projected["executable_oracle_text"])

    def test_legacy_search_wording_does_not_create_a_copy(self):
        witness = self.fixture(nonmodal.NonmodalFaceManaValueRuntimeTests)
        original = witness.db.lookup("Cackling Counterpart")

        def creation(text):
            card = replace(original, oracle_text=text, keywords=(),
                           raw={**original.raw, "oracle_text": text, "keywords": []})
            compiled = compile_oracle_card(card, capability_registry=witness.registry,
                                           capability_profile="commander_review")
            return [effect for face in compiled.faces for node in face.nodes
                    for effect in node.effects if effect.get("op") == "create_token"]

        effect, = creation("Create a token that's a copy of target creature you control.")
        self.assertTrue(effect.get("copy_spec") or effect.get("copy_of"))
        self.assertEqual([], creation("Search your library for a copy of target creature you control, "
                                      "reveal it, put it into your hand, then shuffle."))
