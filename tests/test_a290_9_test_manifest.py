from __future__ import annotations
import scenario_protocol_fixture as scenario
import unittest
from quorune.rules.capabilities import load_default_capability_registry
from native_database_fixture import native_database_teardown


class ManifestChoiceModelTests(unittest.TestCase):
    def test_dread_revalidates_full_private_instruction_even_when_entry_is_prohibited(self):
        """CR 701.62a."""
        from types import SimpleNamespace
        from quorune.semantic_choices.manifest import ManifestChoiceHandler
        from quorune.semantic_choices.model import SemanticChoiceError

        refs = ("first", "second", "third")
        rows = {ref: SimpleNamespace(ref=ref, printed_name="Private " + ref, logical_object_id=ref + "@2")
                for ref in refs}
        query = SimpleNamespace(library_refs=lambda seat, **kw: refs, object=lambda ref, **kw: rows[ref])
        context = SimpleNamespace(query=query, actor="A", stack_ref="S1", stack_label="Manifest dread")
        handler = ManifestChoiceHandler()
        prepared = handler.prepare({"op": "manifest_card", "mode": "dread", "player": "A"}, context)
        original = prepared.continuation_effect
        self.assertEqual(refs[:2], tuple(original["_looked_refs"]))
        self.assertNotIn("third", str(prepared.request.public_context))
        for denied in (False, True):
            query.manifest_dread_entry_prohibited = denied
            for mutation in (
                {"_choice_actor": "B"}, {"player": "B"}, {"mode": "top"},
                {"_looked_refs": ("first",), "_looked_incarnations": ("first@2",)},
                {"_looked_refs": refs, "_looked_incarnations": tuple(ref + "@2" for ref in refs)},
                {"_looked_refs": ("second", "first"), "_looked_incarnations": ("second@2", "first@2")},
                {"_looked_incarnations": ("first@2", "second@1")},
                {"_looked_incarnations": None}, {"_equipment_incarnation": "equipment@0"},
            ):
                with self.subTest(denied=denied, mutation=mutation):
                    changed = SimpleNamespace(effect={**original, **mutation}, note="Manifest dread")
                    with self.assertRaises(SemanticChoiceError):
                        handler.complete(changed, {"card": "first"}, query)
            valid = SimpleNamespace(effect=original, note="Manifest dread")
            moves = handler.complete(valid, {"card": ["first"]}, query).intents
            if denied:
                batch, = moves
                self.assertEqual(("graveyard", refs[:2]), (batch.destination, batch.object_refs))
            else:
                self.assertEqual([("first", "battlefield"), ("second", "graveyard")],
                                 [(move.object_ref, move.destination) for move in moves])

    def test_hand_manifest_shares_selection_validation_without_using_library_order(self):
        from types import SimpleNamespace
        from quorune.semantic_choices.manifest import ManifestChoiceHandler
        from quorune.semantic_choices.model import SemanticChoiceError

        row = SimpleNamespace(ref="chosen", owner="B", printed_name="Private", logical_object_id="original@3")
        query = SimpleNamespace(objects=lambda **kw: (row,), object=lambda ref, **kw: row)
        context = SimpleNamespace(query=query, actor="B", stack_controller="B", stack_ref="S2")
        handler = ManifestChoiceHandler()
        prepared = handler.prepare({"op": "manifest_card", "mode": "hand", "player": "B"}, context)
        valid = SimpleNamespace(effect=prepared.continuation_effect, note="Manifest from hand")
        response = {"card": "chosen"}
        move, = handler.complete(valid, response, query).intents
        self.assertEqual(("B", ("hand",), 3), (move.actor, move.expected_zones, move.expected_zone_change_counter))
        for mutation in ({"player": "A"}, {"_looked_incarnations": ()}, {"_manifest_top_entries": ()}):
            with self.assertRaises(SemanticChoiceError):
                handler.complete(SimpleNamespace(effect={**valid.effect, **mutation}, note=valid.note), response, query)
        row.owner = "A"
        with self.assertRaises(SemanticChoiceError):
            handler.complete(valid, response, query)
        row.owner = "B"
        row.logical_object_id = "original@4"
        with self.assertRaises(SemanticChoiceError):
            handler.complete(valid, response, query)


class ManifestEntryOwnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path
        from common import ROOT
        from scripts.build_test_database import build_fixture_database
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / 'manifest.sqlite3'
        build_fixture_database([ROOT / 'tests/fixtures/bound-effect-program-cards.json',
            ROOT / 'tests/fixtures/manifest-cards.json'], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Manifest', [DeckEntry('Generic Bound Commander', 1, 'commander'),
            DeckEntry('Generic Bound Plains', 30)], ['Generic Bound Commander'])

    tearDownClass = native_database_teardown()

    from test_bound_effect_programs import BoundEffectProgramRuntimeTests as _Witness

    session = _Witness.session

    add = _Witness.add

    register_fixture_cards_on_add = True

    ready = _Witness.ready

    checkpoint = _Witness.checkpoint

    replay = _Witness.replay

    resolve = _Witness.resolve

    from inherited_composition_fixture import InheritedNativeFixture as _Native

    prepare = _Native.prepare

    priority = _Native.priority

    action = _Native.action

    cast_for = _Native.cast_for

    resolve_top = _Native.resolve_top

    assert_closed = _Native.assert_closed

    def test_cloaked_megamorph_charges_only_the_chosen_cost_and_preserves_identity(self):
        """CR 701.58b, 701.58c."""
        from quorune.manifest import is_cloaked
        from quorune.record import authoritative_state_hash
        from quorune.zone_transitions import ZoneTransitionOwner

        for method, paid in (("cloak", 4), ("megamorph", 6)):
            with self.subTest(method=method):
                session = self.session(311220 + paid)
                card = self.add(session.engine, "Aerie Bowmasters", zone="library", ref="cloaked-bowmasters")
                ZoneTransitionOwner(session.engine).move_card(
                    card.object_id, "battlefield", controller="A", cloak_entry=True,
                )
                hidden = session.state.cards[card.object_id]
                self.assertTrue(is_cloaked(hidden))
                identity = hidden.logical_object_id
                scenario.prepare_checkpoint(self, session, mana={"G": 2, "C": 5})
                actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                routes = {a["method"]: a["id"] for a in actions if a.get("action") == "turn_face_up"}
                self.assertEqual({"cloak", "megamorph"}, set(routes))
                for seat in "BCD":
                    self.assertNotIn(card.printed_name, str(session.packet("pilot:" + seat, full=True)["state"]))
                before = authoritative_state_hash(session.state)
                denied = session.act("pilot:A", {"action_id": f"turn-face-up:{card.ref}:manifest", "pay": "auto"})
                self.assertFalse(denied.ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                action = session.act("pilot:A", {"action_id": routes[method], "pay": "auto"})
                self.assertTrue(action.ok, action.summary)
                current = session.state.cards[card.object_id]
                self.assertEqual((identity, False), (current.logical_object_id, current.face_down))
                self.assertEqual(int(method == "megamorph"), current.counters.get("+1/+1", 0))
                self.assertEqual(7 - paid, sum(session.state.players["A"].mana_pool.values()))
                self.assertFalse(session.state.stack)
                self.replay(session, load=True)
