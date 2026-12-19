from dataclasses import replace
from types import SimpleNamespace as NS
from unittest import TestCase

from quorune.entry_copy import COPIABLE_ORACLE_FIELD, copied_entry_preview
from quorune.model import CardInstance
from quorune.semantic_runtime.entry_copy import _copy_form_view
from quorune.shared_type_doors import SharedTypeDoors


class CopyTests(TestCase):
    def test_fresh_form(self):
        card = CardInstance("id", "ref", "original", "Old", "A", "B", "graveyard")
        card.shared_type_doors = SharedTypeDoors(("Left", "Right"), ("Left",))
        card.temporary_keywords = ["Flying"]
        card.renowned = True
        values = {COPIABLE_ORACLE_FIELD: "new", "name": "New"}
        event = NS(payload={"entry_copy": values, "logical_object_id": card.logical_object_id})
        for view in (_copy_form_view(card, values), copied_entry_preview(card, NS(event=event))):
            self.assertIsNone(view.shared_type_doors)
            self.assertFalse(view.temporary_keywords or view.renowned)
            self.assertEqual("B", view.controller)
        self.assertEqual(("Left",), card.shared_type_doors.unlocked)
        self.assertEqual(["Flying"], card.temporary_keywords)
        card.zone_change_counter += 1
        with self.assertRaises(ValueError):
            copied_entry_preview(card, NS(event=event))

    def test_inactive(self):
        from quorune.rules.copied_flip_faces import CopiedFlipFaces
        from quorune.defined_token_faces import DEFINED_TOKEN_ACTIVE_FACE_FIELD

        card = CardInstance("id", "r", "o", "Old", "A", "A", "hand")
        front = {COPIABLE_ORACLE_FIELD: "o", "name": "Normal"}
        for key in (None, "commander_designation_id", DEFINED_TOKEN_ACTIVE_FACE_FIELD):
            back = dict(front, name="Alternative")
            if key:
                back[key] = "hidden"
            values = CopiedFlipFaces(front, back).current_values(flipped=False)
            if key:
                with self.assertRaises(ValueError):
                    _copy_form_view(card, values)
            else:
                self.assertEqual("Normal", _copy_form_view(card, values).annotations["copy_overrides"]["name"])

    def test_separate(self):
        from test_repair277_entry import pending
        from quorune.semantic_choices.context import SemanticChoiceContext, SnapshotSemanticChoiceQuery, ChoiceObjectView
        from quorune.semantic_choices.model import SemanticChoiceError
        from quorune.semantic_runtime.context import SemanticSourceContext
        from quorune.semantic_choices.token_and_copy import FabricateChoiceHandler

        handler = FabricateChoiceHandler()
        row = ChoiceObjectView("c", "C", "Artificer", "A", "A", "battlefield", logical_object_id="c@1")
        seats = tuple("ABCD")
        query = SnapshotSemanticChoiceQuery(seats, seats, object_rows=(row,))
        ctx = SemanticChoiceContext("A", "first", "A", "Fabricate", "C", None, "printed", 1, query, "c@1", "c")
        grant = replace(ctx, stack_ref="second", semantic_program_id="granted")
        first, second = [pending(handler, c, handler.prepare({"amount": 1}, c)) for c in (ctx, grant)]
        live = replace(query, object_rows=(), resolution_source=SemanticSourceContext("second", "c", "c@1", "C"))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(first, {"choice": "token"}, live)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(second, {"choice": "counter"}, live)
        self.assertEqual(1, handler.complete(second, {"choice": "token"}, live).intents[0].quantity)

    def test_palette(self):
        from quorune.rules.color_retaining_copy import retained_color_flip_values
        from quorune.rules.copied_flip_faces import COPIED_FLIP_FACES, CopiedFlipFaces
        from quorune.token_copy_recipes import TokenCopyExceptionSpec

        card = CardInstance("id", "r", "o", "Old", "A", "A", "battlefield")
        front = {COPIABLE_ORACLE_FIELD: "o", "name": "Normal", "type_line": "Creature", "colors": ["G"]}
        pair = CopiedFlipFaces(front, dict(front, name="Other"))
        target = NS(face_down=False, annotations={"copy_overrides": pair.current_values(flipped=False)})
        palette = {"mana_cost": "{1}{U}"}
        host = NS(_copyable_characteristics=lambda c: palette)
        def capture():
            return retained_color_flip_values(host, target, entering=card, exception=TokenCopyExceptionSpec())
        for side in ("normal", "alternative"):
            self.assertEqual(["U"], capture()[COPIED_FLIP_FACES][side]["colors"])
        self.assertEqual(["G"], list(pair.normal["colors"]))
        palette["colors"] = ["U", "U"]
        with self.assertRaises(ValueError):
            capture()

    def test_cancel_trigger(self):
        import json
        from pathlib import Path
        from common import ROOT
        import test_cayth_famed_mechanist as grants
        from scripts.build_test_database import read_card_fixture, build_fixture_database
        from quorune.carddb import CardDatabase

        fixture = grants.CaythFabricateGrantTests()
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        folder = Path(fixture.temporary.name)
        source = ROOT / "tests/fixtures"
        original = read_card_fixture(source / "trigger-view-equivalence-cards.json")
        apprentice, = [c for c in original["cards"] if c["name"] == "Marionette Apprentice"]
        addition = folder / "apprentice.json"
        rulings = [r for r in original["rulings"] if r["oracle_id"] == apprentice["oracle_id"]]
        addition.write_text(json.dumps({**original, "cards": [apprentice], "rulings": rulings}), encoding="utf8")
        path = folder / "combined.sqlite3"
        build_fixture_database([source / "cayth-famed-mechanist-cards.json",
                                source / "targeted-same-turn-graveyard-return-cards.json", addition], path)
        fixture.db = CardDatabase(path)
        self.addCleanup(fixture.db.close)
        game = fixture.session(70212377)
        cayth = fixture.add(game.engine, "Cayth, Famed Mechanist")
        card = fixture.add(game.engine, "Marionette Apprentice", zone="hand")
        for source_card in (cayth, card):
            fixture.assert_closed(game, source_card)
        fixture.prepare(game, mana={"C": 1, "B": 1})
        fixture.checkpoint(game)
        fixture.cast_for(game, "A", card)
        decision = fixture.resolve(game)
        self.assertEqual("trigger.order", decision.kind)
        triggers = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
        ids = [row["id"] for row in triggers]
        self.assertEqual(2, len(set(ids)))
        order = game.act("pilot:A", {"action_id": "order", "triggers": ids})
        self.assertTrue(order.ok, order.summary)
        self.assertEqual(2, fixture.trigger_count(game, card))
        remaining, canceled = game.state.stack
        game.engine._counter_stack_item(canceled.ref)
        self.assertEqual([remaining.ref], [item.ref for item in game.state.stack])
        self.assertEqual(1, fixture.trigger_count(game, card))
        fixture.checkpoint(game)
        fixture.choose_counter(game)
        self.assertEqual(1, game.state.cards[card.object_id].counters["+1/+1"])
        self.assertEqual(0, fixture.trigger_count(game, card))
        fixture.replay(game, load=True)
