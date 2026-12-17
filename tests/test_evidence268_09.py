"""Class, Omen and Station behavior at public rules boundaries."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.record import authoritative_state_hash


class FrameTests(unittest.TestCase):
    def fixture(self, base):
        class LocalCase(base):
            pass

        LocalCase.setUpClass()
        self.addCleanup(LocalCase.tearDownClass)
        return LocalCase()

    def test_level_requires_own_main_and_empty_stack(self):
        from tests.test_class_lifecycle import ClassLifecycleRuntimeTests

        case = self.fixture(ClassLifecycleRuntimeTests)
        session = case.session(717268, players=4)
        engine = session.engine
        card = case.add_class(session)
        case.prepare_priority(session)
        ability = case.class_abilities(engine, card)[2]
        action = f"activate:{card.ref}:{ability.ability_id}"
        self.assertIn(action, case.action_ids(session))

        def blocked():
            self.assertEqual("A", session.state.priority_player)
            self.assertNotIn(action, case.action_ids(session))
            before = authoritative_state_hash(session.state)
            self.assertFalse(session.act("pilot:A", {"action_id": action}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))

        session.state.active_player = "B"
        engine.permissions.invalidate_current()
        session.state.pending_decision = None
        session.state.priority_player = None
        engine._grant_priority("A")
        engine.pump()
        blocked()
        case.prepare_priority(session)
        result = session.act("pilot:A", {"action_id": action})
        self.assertTrue(result.ok, result.summary)
        case.prepare_priority(session)
        self.assertEqual(1, len(session.state.stack))
        self.assertIsNone(session.state.cards[card.object_id].class_level)
        blocked()
        case.resolve_top(engine)
        self.assertEqual(2, session.state.cards[card.object_id].class_level)

    def test_level_stays_with_permanent_through_copy_and_reversion(self):
        from tests.test_class_lifecycle import ClassLifecycleRuntimeTests
        from quorune.permanent_designations import (
            PermanentDesignationError, permanent_numeric_designations,
        )

        case = self.fixture(ClassLifecycleRuntimeTests)
        session = case.session(717269)
        engine = session.engine
        card = case.add_class(session)
        other = next(c for c in session.state.cards.values()
                     if c.owner == "A" and c.printed_name == "Goblin Engineer")
        engine.move_card(other.object_id, "battlefield", controller="A", log=False)
        self.assertEqual(1, permanent_numeric_designations(other)["class_level"])
        card.class_level = 3
        card.annotations["copy_overrides"] = engine._copyable_characteristics(other)
        data = engine._effective_card_data(card)
        self.assertIn("Goblin", data["type_line"])
        self.assertNotIn("Class", data["type_line"])
        self.assertEqual(3, permanent_numeric_designations(card)["class_level"])
        del card.annotations["copy_overrides"]
        data = engine._effective_card_data(card)
        self.assertIn("Class", data["type_line"])
        self.assertEqual(["Hexproof", "Lifelink", "Vigilance"], data["keywords"])
        self.assertEqual(3, permanent_numeric_designations(card)["class_level"])
        card.class_level = True
        with self.assertRaises(PermanentDesignationError):
            permanent_numeric_designations(card)

    def test_exile_permission_checks_only_announced_omen_face(self):
        from tests.test_omen_resolution import OmenRuntimeTests
        from quorune.rules.casting.model import CastProposalError, CastProposalRequest
        from quorune.rules.casting.proposal import _resolve_cast_source

        case = self.fixture(OmenRuntimeTests)
        session = case.session(721268)
        engine = session.engine
        source = case.add(engine, case.name, zone="exile")
        case.add(engine, "Grizzly Bears", seat="C")
        case.prepare(session, mana={"C": 9, "R": 2, "W": 1})
        before = authoritative_state_hash(session.state)
        for allowed in ("Creature — Dragon", "Sorcery — Omen"):
            def permission(seat, view):
                return (seat == "A" and view.ref == source.ref
                        and engine._effective_card_data(view)["type_line"] == allowed)

            with patch.object(engine, "_compiled_zone_cast_permission", side_effect=permission):
                for face, kind in (("Twinmaw Stormbrood", "Creature — Dragon"),
                                   ("Charring Bite", "Sorcery — Omen")):
                    with self.subTest(permission=allowed, face=face):
                        request = CastProposalRequest.from_submission("A", {
                            "card": source.ref, "from": "exile", "face": face, "pay": "auto",
                        })
                        if kind == allowed:
                            resolved = _resolve_cast_source(engine, request)
                            self.assertEqual(source.object_id, resolved.object_id)
                        else:
                            with self.assertRaisesRegex(CastProposalError, "not authorized"):
                                _resolve_cast_source(engine, request)
                        self.assertEqual(before, authoritative_state_hash(session.state))

    def test_omen_and_copy_have_no_creature_stats_or_prepare_status(self):
        from tests.test_omen_resolution import OmenRuntimeTests
        from quorune.omen import OMEN_CONTEXT

        case = self.fixture(OmenRuntimeTests)
        session = case.session(721269)
        source = case.add(session.engine, case.name, zone="hand")
        first = case.add(session.engine, "Grizzly Bears", seat="C")
        second = case.add(session.engine, "Grizzly Bears", seat="D", ref="second-bear")
        copier = case.add(session.engine, "Reverberate", seat="B", zone="hand")
        case.prepare(session, mana={"C": 1, "R": 1})
        session.state.players["B"].mana_pool["R"] = 2
        case.checkpoint(session)
        case.cast_face(session, source, "Charring Bite", [first.ref])
        case.cast(session, "B", copier, [session.state.stack[-1].ref])
        self.assertEqual("semantic.choice", case.resolve(session).kind)
        result = session.act("pilot:B", {"action_id": "choose", "targets": [second.ref]})
        self.assertTrue(result.ok, result.summary)
        session = case.replay(session, load=True)
        original, copied = session.state.stack
        self.assertEqual("spell_copy", copied.kind)
        self.assertNotEqual(original.card_object_id, copied.card_object_id)
        for item in (original, copied):
            self.assertEqual("Charring Bite", item.context[OMEN_CONTEXT]["face"])
            card = session.state.cards[item.card_object_id]
            data = session.engine._effective_card_data(card)
            self.assertEqual(("Charring Bite", "Sorcery — Omen", 2, None, None),
                             tuple(data.get(k) for k in ("name", "type_line", "mana_value",
                                                          "power", "toughness")))
            self.assertFalse(session.engine._copyable_characteristics(card).get("is_prepare_spell"))

    def test_station_single_face_binds_each_fragment_to_one_band(self):
        from tests.test_station_symbols import source_record
        from quorune.ability_fragments import ability_fragment_from_dict
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantic_runtime.station_symbols import StationSymbolsHandler

        ir = compile_oracle_card(source_record(), capability_registry=load_default_capability_registry())
        face, = ir.faces
        parent, = (node for node in face.nodes if node.template_id == "station-symbol-scopes-v1")
        handler = StationSymbolsHandler()
        descriptor = parent.handlers[0]
        low, high = handler.validate(descriptor).symbols
        self.assertTrue(low.semantic_keys and high.semantic_keys)
        self.assertTrue(set(low.semantic_keys).isdisjoint(high.semantic_keys))
        for count, inactive in ((1, (low, high)), (2, (high,)), (11, (high,)), (12, ()), (0, (low, high))):
            context = SimpleNamespace(
                source_object_id="ship", source_logical_object_id="original",
                source_timestamp=1, component_id="station",
                source_counters={"charge": count, "energy": 20},
            )
            effects = handler.lower(descriptor, context)
            operations = [op for effect in effects for op in effect.operations]
            removed = [ability_fragment_from_dict(op.value).semantic_key
                       for op in operations if op.op == "remove_ability_fragment"]
            self.assertCountEqual([key for band in inactive for key in band.semantic_keys], removed)
            boxes = [list(op.value) for op in operations if op.op == "set_power_toughness"]
            self.assertEqual([[3, 5]] if count == 12 else [], boxes)
