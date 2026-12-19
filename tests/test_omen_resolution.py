"""Omen alternative faces use the ordinary cast, replacement, and shuffle owners."""

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
import optional_result_followup_fixture as actions
from quorune.carddb import CardDatabase, CardRecord
from quorune.cast_face_offers import OMEN_CONTEXT, OMEN_COVERAGE
from quorune.cast_lifecycles import fixed_cast_lifecycle_resolution_destination
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance, GameConfig, GameState, StackItem
from quorune.omen import OMEN_CAPABILITY, omen_stack_context
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class OmenContractTests(unittest.TestCase):
    def test_omen_capability_is_bound_only_to_the_typed_alternative_face(self):
        record = CardRecord(
            oracle_id="00000000-0000-4000-8000-000000000720", name="Dragon // Forewarning",
            mana_cost="{3}{U} // {U}", mana_value=4, type_line="Creature — Dragon // Instant — Omen",
            oracle_text="", power="3", toughness="3", loyalty=None, defense=None,
            colors=("U",), color_identity=("U",), keywords=("Flying",), produced_mana=(),
            layout="adventure", released_at="2025-04-11", legalities={"commander": "legal"},
            faces=(
                {"name": "Dragon", "type_line": "Creature — Dragon", "mana_cost": "{3}{U}",
                 "oracle_text": "Flying", "power": "3", "toughness": "3", "colors": ["U"]},
                {"name": "Forewarning", "type_line": "Instant — Omen", "mana_cost": "{U}",
                 "oracle_text": "Draw a card.", "colors": ["U"]},
            ),
            raw={},
        )
        ir = compile_oracle_card(record, capability_registry=load_default_capability_registry())
        self.assertEqual("exact", ir.status)
        faces = {face.face_name: face for face in ir.faces}
        self.assertTrue(any(OMEN_CAPABILITY in node.capability_dependencies for node in faces["Forewarning"].nodes))
        self.assertTrue(any(OMEN_COVERAGE in node.runtime_coverage for node in faces["Forewarning"].nodes))
        self.assertFalse(any(OMEN_CAPABILITY in node.capability_dependencies for node in faces["Dragon"].nodes))
        card = CardInstance(
            object_id="omen", ref="omen", oracle_id=record.oracle_id, printed_name=record.name,
            owner="A", controller="A", zone="stack", active_face="Forewarning",
        )
        self.assertEqual({}, omen_stack_context(record, card, cast_face_version=1))
        self.assertEqual(
            {OMEN_CONTEXT: {"schema_version": 1, "face": "Forewarning"}},
            omen_stack_context(record, card, cast_face_version=2),
        )

    def stack_omen(self):
        return StackItem(
            "stack-id", "stack-ref", "spell", "A", "Omen", card_object_id="physical-card",
            chosen_face="Omen", context={OMEN_CONTEXT: {"schema_version": 1, "face": "Omen"}},
        )

    def test_omen_stack_binding_and_legacy_face_versions_are_closed(self):
        item = self.stack_omen()
        self.assertEqual(item, StackItem.from_dict(item.to_dict()))
        self.assertEqual("library", fixed_cast_lifecycle_resolution_destination(item, "graveyard"))
        self.assertEqual("library", fixed_cast_lifecycle_resolution_destination(item, "library"))
        self.assertEqual("exile", fixed_cast_lifecycle_resolution_destination(item, "exile"))
        for raw in (None, {}, {"schema_version": True, "face": "Omen"},
                    {"schema_version": 1, "face": "other"}, {"schema_version": 1, "face": "Omen", "extra": 1}):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                StackItem.from_dict({**item.to_dict(), "context": {OMEN_CONTEXT: raw}})
        with self.assertRaises(ValueError):
            StackItem.from_dict({**item.to_dict(), "kind": "triggered_ability"})
        with self.assertRaises(ValueError):
            StackItem.from_dict({**item.to_dict(), "card_object_id": None})
        state = GameState("omen-version", GameConfig(), {}, {}, {}, {}, [], None, None)
        legacy = {**state.to_dict(), "cast_face_offers_version": 1}
        self.assertEqual(legacy, GameState.from_dict(legacy).to_dict())
        legacy_item = StackItem.from_dict({**item.to_dict(), "context": {}})
        self.assertEqual("graveyard", fixed_cast_lifecycle_resolution_destination(legacy_item, "graveyard"))

    def test_omitting_intrinsic_omen_destination_is_detected(self):
        with patch("quorune.omen.omen_resolution_destination", side_effect=lambda item, destination: destination):
            with self.assertRaises(AssertionError):
                self.test_omen_stack_binding_and_legacy_face_versions_are_closed()


class OmenRuntimeTests(actions.OptionalResultFollowupFixture, unittest.TestCase):
    name = "Twinmaw Stormbrood // Charring Bite"

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "omen-resolution.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/fixed-stack-spell-copy-cards.json",
            ROOT / "tests/fixtures/graveyard-exile-payment-cards.json",
            ROOT / "tests/fixtures/state-based-destination-cards.json",
            ROOT / "tests/fixtures/omen-resolution-cards.json",
            ROOT / "tests/fixtures/mill-committed-adventure-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Omen resolution", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def prepare(self, session, **kwargs):
        session.state.config.semantic_policy = "trusted_only"
        super().prepare(session, **kwargs)

    def shuffle_counts(self, session):
        return {seat: session.state.players[seat].stats.get("shuffle_count", 0) for seat in "ABCD"}

    def test_omen_inset_and_main_follow_typed_faces_and_zone(self):
        from quorune.omen import has_omen, omen_characteristic_face, omen_faces
        from quorune.rules.casting.face_queries import prospective_cast_card

        session = self.session(721240)
        card = self.add(session.engine, self.name, zone="hand")
        record = self.db.by_oracle_id(card.oracle_id)
        frame = omen_faces(record)
        self.assertEqual("Twinmaw Stormbrood", frame.main["name"])
        self.assertEqual("Charring Bite", frame.text_box_inset["name"])
        self.assertEqual(frame, omen_faces(replace(record, faces=record.faces[::-1])))
        adventure = replace(record, faces=(
            frame.main, {**frame.text_box_inset, "type_line": "Sorcery — Adventure"},
        ))
        self.assertFalse(has_omen(card, lambda _: adventure))
        with self.assertRaises(ValueError):
            omen_faces(replace(record, faces=(
                frame.main, {**frame.text_box_inset, "type_line": "Creature — Omen"},
            )))

        for zone in ("library", "hand", "battlefield", "graveyard", "exile", "command", "stack"):
            with self.subTest(zone=zone):
                # A stale active_face alone must not turn a card into an Omen.
                view = replace(card, zone=zone, active_face="Charring Bite")
                self.assertTrue(has_omen(view, self.db.by_oracle_id))
                visible = omen_characteristic_face(view, record, cast_face_version=2)
                expected = frame.text_box_inset if zone == "stack" else frame.main
                self.assertEqual(expected, visible)
                context = omen_stack_context(record, view, cast_face_version=2)
                self.assertEqual(zone == "stack", OMEN_CONTEXT in context)
                self.assertIsNone(omen_characteristic_face(view, record, cast_face_version=1))
                self.assertEqual({}, omen_stack_context(record, view, cast_face_version=1))

        proposal = prospective_cast_card(session.engine, card, "Charring Bite")
        self.assertEqual(frame.text_box_inset, omen_characteristic_face(proposal, record, cast_face_version=2))
        self.assertEqual({}, omen_stack_context(record, proposal, cast_face_version=2))
        self.assertEqual(frame.main, omen_characteristic_face(card, record, cast_face_version=2))
        normal_spell = replace(card, zone="stack", active_face="Twinmaw Stormbrood")
        self.assertTrue(has_omen(normal_spell, self.db.by_oracle_id))
        self.assertEqual(frame.main, omen_characteristic_face(normal_spell, record, cast_face_version=2))
        self.assertEqual({}, omen_stack_context(record, normal_spell, cast_face_version=2))

    def test_dormant_inset_survives_recopy_until_replaced(self):
        from quorune.entry_copy import COPIABLE_ORACLE_FIELD
        from quorune.omen import copiable_omen, has_omen

        session = self.session(721241)
        engine = session.engine
        dragon = self.add(engine, self.name)
        bears = self.add(engine, "Grizzly Bears", seat="B")
        other = self.add(engine, "Riling Dawnbreaker // Signaling Roar", seat="C")
        lookup = self.db.by_oracle_id
        self.assertFalse(has_omen(bears, lookup))
        self.assertTrue(has_omen(dragon, lookup))
        self.assertFalse(has_omen(replace(dragon, face_down=True), lookup))
        original = engine._copyable_characteristics(dragon)
        ordinary = engine._copyable_characteristics(bears)
        self.assertEqual("Twinmaw Stormbrood", original["name"])
        self.assertEqual(dragon.oracle_id, original[COPIABLE_ORACLE_FIELD])
        token = replace(bears, is_token=True, annotations={"token_characteristics": original})
        self.assertEqual("Charring Bite", copiable_omen(token, lookup).text_box_inset["name"])
        bears.annotations["copy_overrides"] = original
        self.assertTrue(has_omen(bears, lookup))
        second = engine._copyable_characteristics(bears)
        other.annotations["copy_overrides"] = second
        for obj in (bears, other):
            inset = copiable_omen(obj, lookup).text_box_inset
            self.assertEqual(("Charring Bite", "{1}{R}", "Sorcery — Omen"),
                             (inset["name"], inset["mana_cost"], inset["type_line"]))
            self.assertIn("deals 5 damage", inset["oracle_text"])
        dragon.annotations["copy_overrides"] = ordinary
        self.assertFalse(has_omen(dragon, lookup))
        self.assertTrue(has_omen(other, lookup))
        restored = GameState.from_dict(session.state.to_dict())
        self.assertFalse(has_omen(restored.cards[dragon.object_id], lookup))
        self.assertEqual("Charring Bite", copiable_omen(restored.cards[other.object_id], lookup).text_box_inset["name"])
        other.annotations["copy_overrides"] = {COPIABLE_ORACLE_FIELD: ""}
        with self.assertRaises(ValueError):
            has_omen(other, lookup)

    def test_adventure_discount_does_not_discount_the_normal_omen_cast(self):
        from quorune.omen import has_omen
        from quorune.semantic_runtime.cast_costs import active_fixed_spell_cost_reductions

        session = self.session(721257)
        engine = session.engine
        beluna = "Beluna Grandsquall // Seek Thrills"
        source = self.add(engine, beluna, ref="adventure-reducer")
        adventure = self.add(engine, beluna, zone="hand", ref="second-adventure")
        dragon = self.add(engine, self.name, zone="hand", ref="full-price-omen")
        self.assert_closed(session, source)
        self.assert_closed(session, dragon)
        self.prepare(session, mana={"C": 5, "W": 1})
        self.checkpoint(session)
        self.assertFalse(has_omen(adventure, self.db.by_oracle_id))
        self.assertTrue(has_omen(dragon, self.db.by_oracle_id))
        eligible = active_fixed_spell_cost_reductions(
            engine, "A", adventure, cast_type_line="Legendary Creature — Giant Noble",
        )
        self.assertEqual([1], [spec.generic_reduction for spec in eligible])
        self.assertFalse(active_fixed_spell_cost_reductions(
            engine, "A", dragon, cast_type_line="Creature — Dragon",
        ))
        self.priority(session, "A")
        rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in rows if row.get("card") == dragon.ref and row.get("face") == "Twinmaw Stormbrood")
        command = {"action_id": offer["id"], "face": "Twinmaw Stormbrood", "targets": [], "pay": "auto"}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(0, sum(session.state.players["A"].mana_pool.values()))
        self.assertTrue(has_omen(session.state.cards[dragon.object_id], self.db.by_oracle_id))
        self.assertNotIn(OMEN_CONTEXT, session.state.stack[-1].context)
        self.settle(session)
        permanent = session.state.cards[dragon.object_id]
        self.assertEqual("battlefield", permanent.zone)
        self.assertTrue(has_omen(permanent, self.db.by_oracle_id))
        self.replay(session, load=True)

    def test_omen_modifier_uses_retained_printing_and_prospective_spell_type(self):
        from types import SimpleNamespace

        from quorune.compiler.cast_cost_modifier_templates import static_fixed_spell_cost_reduction_handler
        from quorune.semantic_runtime.cast_costs import active_fixed_spell_cost_reductions

        session = self.session(721255)
        engine = session.engine
        source = self.add(engine, "Grizzly Bears")
        dragon = self.add(engine, self.name, zone="hand", ref="dormant-omen")
        plain = self.add(engine, "Grizzly Bears", zone="hand", ref="ordinary-card")
        opponent = self.add(engine, self.name, seat="B", zone="hand", ref="opponent-omen")
        self.prepare(session, mana={})
        before = authoritative_state_hash(session.state)

        def prices(noun, card, *, caster="A", spell_type="Creature — Dragon", **kwargs):
            _, descriptor, _ = static_fixed_spell_cost_reduction_handler(
                f"Permanent spells you cast that have an {noun} cost {{1}} less to cast."
            )
            # Isolate the pending capability at discovery. Keep compiler, descriptor
            # decoding, reducer registry, characteristic queries and seat checks live.
            program = SimpleNamespace(handlers=(descriptor,))
            with patch("quorune.semantic_runtime.cast_costs._current_public_cost_programs",
                       return_value=((source, program),)):
                return tuple(spec.generic_reduction for spec in active_fixed_spell_cost_reductions(
                    engine, caster, card, cast_type_line=spell_type, **kwargs,
                ))

        self.assertEqual((1,), prices("Omen", dragon))
        self.assertEqual((), prices("Adventure", dragon))
        with patch("quorune.omen.has_omen", side_effect=AssertionError("ineligible lookup")):
            self.assertEqual((), prices("Omen", dragon, spell_type="Sorcery — Omen"))
            self.assertEqual((), prices("Omen", dragon, face_down_method="morph"))
            self.assertEqual((), prices("Omen", opponent, caster="B"))
        self.assertEqual((), prices("Omen", plain))
        from quorune.rules.casting.face_queries import prospective_cast_card

        main = prospective_cast_card(engine, dragon, "Twinmaw Stormbrood")
        inset = prospective_cast_card(engine, dragon, "Charring Bite")
        self.assertEqual((1,), prices("Omen", main, spell_type=None))
        self.assertEqual((), prices("Omen", inset, spell_type=None))
        dormant_copy = replace(plain, annotations={"copy_overrides": engine._copyable_characteristics(main)})
        overwritten = replace(dragon, annotations={"copy_overrides": engine._copyable_characteristics(plain)})
        self.assertEqual((1,), prices("Omen", dormant_copy))
        self.assertEqual((), prices("Omen", overwritten))
        with patch("quorune.omen.has_omen", return_value=False):
            self.assertEqual((), prices("Omen", main))
        self.assertEqual((1,), prices("Omen", main))
        self.assertEqual(before, authoritative_state_hash(session.state))
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            projected = json.dumps(session.packet(viewer, full=True))
            self.assertNotIn(dragon.ref, projected)
            self.assertNotIn(dragon.object_id, projected)

    def test_overwritten_or_concealed_omen_cannot_bind_the_physical_stack_face(self):
        from quorune.entry_copy import COPIABLE_ORACLE_FIELD
        from quorune.omen import copiable_omen, has_omen, omen_characteristic_face

        session = self.session(721256)
        engine = session.engine
        dragon = self.add(engine, self.name)
        plain = self.add(engine, "Grizzly Bears", seat="B")
        other = self.add(engine, "Riling Dawnbreaker // Signaling Roar", seat="C")
        record = self.db.by_oracle_id(dragon.oracle_id)
        spell = replace(dragon, zone="stack", active_face="Charring Bite")
        ordinary = engine._copyable_characteristics(plain)
        self.assertNotIn(COPIABLE_ORACLE_FIELD, ordinary)
        for view in (
            replace(spell, face_down=True),
            replace(spell, annotations={"copy_overrides": ordinary}),
            replace(spell, annotations={"token_characteristics": ordinary}),
            replace(spell, oracle_id="custom-copy:unknown", annotations={}),
        ):
            with self.subTest(view=view.oracle_id, face_down=view.face_down):
                self.assertFalse(has_omen(view, lambda _: self.fail("read hidden or overwritten printing")))
                self.assertIsNone(omen_characteristic_face(view, record, cast_face_version=2))
                self.assertEqual({}, omen_stack_context(record, view, cast_face_version=2))

        copied = replace(spell, annotations={"copy_overrides": engine._copyable_characteristics(other)})
        self.assertEqual({}, omen_stack_context(record, copied, cast_face_version=2))
        with self.assertRaises(ValueError):
            copiable_omen(copied, lambda _: record)
        with self.assertRaises(ValueError):
            copiable_omen(copied, lambda _: None)
        frame = copiable_omen(copied, self.db.by_oracle_id)
        self.assertEqual(("Signaling Roar", "{1}{W}"),
                         (frame.text_box_inset["name"], frame.text_box_inset["mana_cost"]))
        self.assertIn("Create a 2/2", frame.text_box_inset["oracle_text"])
        with self.assertRaises(ValueError):
            has_omen(replace(spell, annotations={"copy_overrides": []}), self.db.by_oracle_id)

    def test_one_draw_and_one_discard_keep_hidden_omen_private(self):
        from quorune.zone_trigger_events import ZoneTransitionKind

        session = self.session(721242)
        engine = session.engine
        dragon = self.add(engine, self.name, zone="library", ref="private-omen-draw")
        self.prepare(session, mana={})
        zones = session.state.players["A"].zones
        zones["library"].remove(dragon.object_id)
        zones["library"].append(dragon.object_id)
        draws = session.state.players["A"].draw_history
        draw_count = len(draws)
        before = {name: len(zones[name]) for name in ("library", "hand", "graveyard")}
        events = []
        dispatch = engine._dispatch_semantic_event

        def observe(kind, context, **kwargs):
            if kind in ("card.drawn", "card.discarded"):
                events.append(kind)
            return dispatch(kind, context, **kwargs)

        with patch.object(engine, "_dispatch_semantic_event", side_effect=observe):
            engine._begin_draw_sequence("A", 1, reason="One Omen draw", private=True)
            self.assertEqual(["card.drawn"], events)
            self.assertEqual(draw_count + 1, len(draws))
            self.assertEqual(dragon.ref, draws[-1]["object"])
            self.assertEqual(before["library"] - 1, len(zones["library"]))
            self.assertEqual(before["hand"] + 1, len(zones["hand"]))
            self.assertEqual(1, zones["hand"].count(dragon.object_id))
            self.assertIn(dragon.ref, json.dumps(session.packet("pilot:A", full=True)))
            for seat in "BCD":
                packet = json.dumps(session.packet("pilot:" + seat, full=True))
                for secret in (dragon.ref, "Charring Bite", "Twinmaw Stormbrood"):
                    self.assertNotIn(secret, packet)
            engine._move_cards_simultaneously(
                [(dragon.object_id, "graveyard")], reason="One Omen discard",
                transition_kinds={dragon.object_id: ZoneTransitionKind.DISCARD},
            )
        self.assertEqual(["card.drawn", "card.discarded"], events)
        self.assertEqual(before["hand"], len(zones["hand"]))
        self.assertEqual(before["graveyard"] + 1, len(zones["graveyard"]))
        self.assertEqual(1, zones["graveyard"].count(dragon.object_id))
        self.assertEqual("Twinmaw Stormbrood", engine._effective_card_data(dragon)["name"])

    def test_original_and_opponent_copy_shuffle_their_owners_libraries_and_replay(self):
        session = self.session(720301)
        spell = self.add(session.engine, self.name, zone="hand")
        first = self.add(session.engine, "Grizzly Bears", seat="C")
        second = self.add(session.engine, "Grizzly Bears", seat="D", ref="omen-copy-target")
        copier = self.add(session.engine, "Reverberate", seat="B", zone="hand")
        private = self.add(session.engine, "Generic Bound Growth", seat="D", zone="hand", ref="omen-private-card")
        self.assert_closed(session, spell)
        self.assert_closed(session, copier)
        self.prepare(session, mana={"C": 1, "R": 1})
        session.state.players["B"].mana_pool["R"] = 2
        counts = self.shuffle_counts(session)
        self.checkpoint(session)

        self.cast_face(session, spell, "Charring Bite", [first.ref])
        original = session.state.stack[-1]
        inset = session.engine._effective_card_data(session.state.cards[original.card_object_id])
        self.assertEqual(("Charring Bite", "Sorcery — Omen", 2),
                         (inset["name"], inset["type_line"], inset["mana_value"]))
        self.assertEqual("Charring Bite", original.context[OMEN_CONTEXT]["face"])
        self.cast(session, "B", copier, [original.ref])
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.assertEqual(["B"], session.state.pending_decision.actors)
        self.assertEqual(counts, self.shuffle_counts(session))
        command = {"action_id": "choose", "targets": [second.ref]}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        result = session.act("pilot:B", command)
        self.assertTrue(result.ok, result.summary)
        copied = session.state.stack[-1]
        self.assertEqual(("spell_copy", "Charring Bite"), (copied.kind, copied.chosen_face))
        self.assertEqual(original.context[OMEN_CONTEXT], copied.context[OMEN_CONTEXT])
        self.assertEqual("B", session.state.cards[copied.card_object_id].owner)
        from quorune.omen import copiable_omen

        # Read the copy itself after rollback and replay, independently of
        # the stack context that drives the destination replacement.
        copied_card = session.state.cards[copied.card_object_id]
        retained = copiable_omen(copied_card, self.db.by_oracle_id)
        self.assertEqual(("Charring Bite", "{1}{R}", "Sorcery — Omen"), tuple(
            retained.text_box_inset[field] for field in ("name", "mana_cost", "type_line")
        ))
        self.assertIn("deals 5 damage", retained.text_box_inset["oracle_text"])
        self.assertEqual(retained.text_box_inset,
                         retained.selected_face(copied_card))
        self.assertEqual(retained, copiable_omen(
            GameState.from_dict(session.state.to_dict()).cards[copied.card_object_id], self.db.by_oracle_id,
        ))

        self.resolve_top(session)
        self.assertEqual({**counts, "B": counts["B"] + 1}, self.shuffle_counts(session))
        self.assertNotIn(copied.card_object_id, session.state.players["B"].zones["library"])
        self.assertEqual("graveyard", session.state.cards[second.object_id].zone)
        self.assertEqual("battlefield", session.state.cards[first.object_id].zone)
        self.settle(session)
        self.assertEqual({**counts, "A": counts["A"] + 1, "B": counts["B"] + 1}, self.shuffle_counts(session))
        self.assertEqual("graveyard", session.state.cards[first.object_id].zone)
        resolved = session.state.cards[spell.object_id]
        self.assertEqual(("library", [], []), (resolved.zone, resolved.known_to, resolved.revealed_to))
        self.assertEqual("Creature — Dragon", session.engine._effective_card_data(resolved)["type_line"])
        for seat in "ABC":
            self.assertNotIn(private.ref, json.dumps(session.packet("pilot:" + seat, full=True)))
        self.assertIn(private.ref, json.dumps(session.packet("pilot:D", full=True)))
        self.replay(session, load=True)

    def test_countered_fizzled_and_normal_face_casts_do_not_shuffle(self):
        session = self.session(720302)
        countered = self.add(session.engine, self.name, zone="hand", ref="countered-omen")
        fizzled = self.add(session.engine, self.name, zone="hand", ref="fizzled-omen")
        normal = self.add(session.engine, self.name, zone="hand", ref="normal-omen-creature")
        trawlers = self.add(session.engine, "Kishla Trawlers", zone="hand")
        payment = self.add(session.engine, "Grizzly Bears", zone="graveyard", ref="trawlers-payment")
        instant = self.add(session.engine, "Counterspell", zone="graveyard", ref="trawlers-instant")
        target = self.add(session.engine, "Grizzly Bears", seat="C")
        counter = self.add(session.engine, "Counterspell", seat="B", zone="hand")
        removal = self.add(session.engine, "Lightning Bolt", seat="B", zone="hand")
        self.prepare(session, mana={"C": 9, "R": 2, "W": 1, "U": 1})
        session.state.players["B"].mana_pool.update({"U": 2, "R": 1})
        counts = self.shuffle_counts(session)
        self.checkpoint(session)

        self.cast_face(session, countered, "Charring Bite", [target.ref])
        self.cast(session, "B", counter, [session.state.stack[-1].ref])
        self.settle(session)
        self.assertEqual("graveyard", session.state.cards[countered.object_id].zone)
        self.assertEqual(("battlefield", 0), (session.state.cards[target.object_id].zone,
                                             session.state.cards[target.object_id].marked_damage))
        self.assertEqual(counts, self.shuffle_counts(session))

        self.cast_face(session, fizzled, "Charring Bite", [target.ref])
        self.cast(session, "B", removal, [target.ref])
        self.settle(session)
        self.assertEqual("graveyard", session.state.cards[fizzled.object_id].zone)
        self.assertEqual(counts, self.shuffle_counts(session))
        life = session.state.players["A"].life
        self.cast_face(session, normal, "Twinmaw Stormbrood")
        from quorune.omen import has_omen
        stacked = session.state.cards[normal.object_id]
        self.assertTrue(has_omen(stacked, self.db.by_oracle_id))
        main = session.engine._effective_card_data(stacked)
        self.assertEqual(("Twinmaw Stormbrood", "Creature — Dragon", 6),
                         (main["name"], main["type_line"], main["mana_value"]))
        self.assertNotIn(OMEN_CONTEXT, session.state.stack[-1].context)
        self.settle(session)
        self.assertEqual("battlefield", session.state.cards[normal.object_id].zone)
        self.assertEqual(life + 5, session.state.players["A"].life)
        self.assertTrue(has_omen(session.state.cards[normal.object_id], self.db.by_oracle_id))

        self.cast(session, "A", trawlers)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        result = session.act("pilot:A", {"action_id": "choose", "cards": [payment.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("semantic.target", session.state.pending_decision.kind)
        context = session.packet("pilot:A", full=True)["decision"]["ctx"]
        legal_refs = context["target_schema"]["legal_refs"]
        self.assertIn(instant.ref, legal_refs)
        self.assertNotIn(countered.ref, legal_refs)
        before = authoritative_state_hash(session.state)
        result = session.act("pilot:A", {"action_id": "choose", "targets": [countered.ref]})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act("pilot:A", {"action_id": "choose", "targets": [instant.ref]})
        self.assertTrue(result.ok, result.summary)
        self.settle(session)
        self.assertEqual("hand", session.state.cards[instant.object_id].zone)
        graveyard_data = session.engine._effective_card_data(countered.object_id)
        self.assertEqual(("Twinmaw Stormbrood", "Creature — Dragon", 6),
                         (graveyard_data["name"], graveyard_data["type_line"], graveyard_data["mana_value"]))
        self.assertEqual(counts, self.shuffle_counts(session))
        self.replay(session, load=True)

    def test_registered_omen_runtime_requires_its_declared_capability(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime

        session = self.session(720303)
        spell = self.add(session.engine, "Riling Dawnbreaker // Signaling Roar", zone="hand")
        self.assert_closed(session, spell)
        program = next(program for program in session.engine.semantics.programs_for_oracle(spell.oracle_id)
                       if OMEN_COVERAGE in program.coverage)
        dependencies = tuple(capability for capability in program.capability_dependencies if capability != OMEN_CAPABILITY)
        missing = replace(program, capability_dependencies=dependencies,
                          capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict())
        binding = bind_semantic_program_runtime(missing, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(binding["strict"])
        self.assertIn(f"capability:undeclared_runtime_dependency:{OMEN_CAPABILITY}", binding["blockers"])
        self.prepare(session, mana={"C": 1, "W": 1})
        counts = self.shuffle_counts(session)
        self.checkpoint(session)
        self.cast_face(session, spell, "Signaling Roar")
        self.settle(session)
        tokens = [card for card in session.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(1, len(tokens))
        token, = tokens
        data = session.engine._effective_card_data(token)
        self.assertIn("soldier", session.engine._type_parts(data["type_line"])[1])
        self.assertEqual((2, 2), tuple(
            session.engine._numeric_stat(token.object_id, stat) for stat in ("power", "toughness")
        ))
        self.assertEqual("library", session.state.cards[spell.object_id].zone)
        self.assertEqual({**counts, "A": counts["A"] + 1}, self.shuffle_counts(session))
        self.replay(session, load=True)

    def test_roost_seek_search_keeps_the_separate_omen_shuffle_and_legacy_mode(self):
        for version, destination, shuffles in ((2, "library", 2), (1, "graveyard", 1)):
            with self.subTest(version=version):
                session = self.session(720310 + version)
                session.state.cast_face_offers_version = version
                spell = self.add(session.engine, "Sagu Wildling // Roost Seek", zone="hand")
                land = self.add(session.engine, "Generic Bound Plains", zone="library", ref="roost-search-basic")
                self.assert_closed(session, spell)
                self.prepare(session, mana={"G": 1})
                counts = self.shuffle_counts(session)
                self.checkpoint(session)

                self.cast_face(session, spell, "Roost Seek")
                self.assertEqual("semantic.search", self.resolve(session).kind)
                packet = session.packet("pilot:A", full=True)
                legal = packet["decision"]["legal_actions"][0]["choice_schema"]["legal_refs"]
                self.assertIn(land.ref, legal)
                self.assertNotIn(land.ref, json.dumps(session.packet("pilot:B", full=True)))
                self.assertEqual(counts, self.shuffle_counts(session))
                session = self.replay(session, load=True)
                command = {"action_id": "choose", "search_cards": [land.ref]}
                result = session.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.settle(session)
                self.assertEqual("hand", session.state.cards[land.object_id].zone)
                self.assertEqual(destination, session.state.cards[spell.object_id].zone)
                self.assertEqual({**counts, "A": counts["A"] + shuffles}, self.shuffle_counts(session))
                self.replay(session, load=True)
