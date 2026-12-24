"""Synthetic frame facts exercise validation only, never independent print review."""

from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
import test_bound_effect_programs as bound
from quorune.carddb import CardDatabase, build_card_database
from quorune.deck import DeckDefinition, DeckEntry

from quorune.carddb import FrameDescription, PrintingReference
from quorune.carddb_characteristics import base_card_characteristics
from quorune.model import CardInstance, GameConfig, GameState
from quorune.oracle_ir import compile_oracle_card
from quorune.prototype_model import PrototypeSpec
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.casting.face_queries import cast_offer_id
from test_qualified_zone_event_queries import query_record


class FrameTests(unittest.TestCase):
    def setUp(self):
        self.source = b"synthetic review A"
        base = query_record("")
        self.ref = PrintingReference("A", base.oracle_id, sha256(self.source).hexdigest())
        self.record = replace(base, raw={"id": "A", "oracle_id": base.oracle_id})

    def test_class_geometry_and_citation(self):
        row = replace(self.record, type_line="Enchantment — Class")
        frame = FrameDescription(self.ref, "Class", "vertical-left", "bottom", True, 2)
        frame.verify(row, self.source)
        for change in (dict(level_bars=1), dict(art="vertical-right"), dict(striated=False),
                       dict(type_position="top"), dict(reference=replace(self.ref, printing_id="B"))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                replace(frame, **change).verify(row, self.source)
        with self.assertRaises(ValueError):
            frame.verify(row, b"different review")

    def test_case_frame_has_no_semantics(self):
        row = replace(self.record, type_line="Enchantment — Case", power=None, toughness=None)
        frame = FrameDescription(self.ref, "Case", "vertical-left", "bottom")
        frame.verify(row, self.source)
        with self.assertRaises(ValueError):
            replace(frame, art="vertical-right").verify(row, self.source)
        alt = replace(row, raw={**row.raw, "id": "B", "illustration_id": "new art"})
        source = b"synthetic review B"
        ref = replace(self.ref, printing_id="B", source_sha256=sha256(source).hexdigest())
        replace(frame, reference=ref).verify(alt, source)

        def observe(record):
            card = CardInstance("object", "case", record.oracle_id, record.name, "A", "A", "hand")
            state = GameState("game", GameConfig(seed=720), {}, {"object": card}, {}, {}, [], None, None)
            before = authoritative_state_hash(state)
            values = base_card_characteristics(card, record)
            ir = compile_oracle_card(record)
            self.assertFalse(any(face.nodes for face in ir.faces))
            self.assertEqual(values["executable_oracle_text"], "")
            self.assertEqual(before, authoritative_state_hash(state))
            return values, ir.semantic_hash, cast_offer_id(card, record, None), before

        self.assertEqual(observe(row), observe(alt))

    def test_prototype_inset_bound_to_compiled_values(self):
        row = replace(self.record, oracle_text="Prototype {1}{B} — 1/1\nDeathtouch",
                      keywords=("Prototype", "Deathtouch"))
        ir = compile_oracle_card(row, capability_registry=load_default_capability_registry())
        spec = PrototypeSpec.from_dict(ir.faces[0].nodes[0].handlers[0]["prototype"])
        frame = FrameDescription(self.ref, "Prototype", smaller_inset="below-type",
                                 inset_keyword="Prototype", prototype=PrototypeSpec("{1}{B}", 1, 1))
        frame.verify(row, self.source, compiled_prototype=spec)
        for change in (dict(smaller_inset="within-text"), dict(inset_keyword=""),
                       dict(prototype=None), dict(prototype=replace(spec, toughness=2)),
                       dict(prototype=replace(spec, mana_cost="{B}"))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                replace(frame, **change).verify(row, self.source, compiled_prototype=spec)

    def test_omen_inset_bound_to_alternative(self):
        row = replace(self.record, layout="adventure", faces=(
            {"name": "Body", "type_line": "Creature — Dragon"},
            {"name": "Warning", "type_line": "Instant — Omen"},
        ))
        frame = FrameDescription(self.ref, "Omen", smaller_inset="within-text", inset_face="Warning")
        frame.verify(row, self.source)
        with self.assertRaises(ValueError):
            replace(frame, inset_face="Body").verify(row, self.source)
        with self.assertRaises(ValueError):
            frame.verify(replace(row, layout="transform"), self.source)
        with self.assertRaises(ValueError):
            replace(frame, smaller_inset="back").verify(row, self.source)


class CaseRuntimeTests(unittest.TestCase):
    session = bound.BoundEffectProgramRuntimeTests.session
    add = bound.BoundEffectProgramRuntimeTests.add
    ready = bound.BoundEffectProgramRuntimeTests.ready
    checkpoint = bound.BoundEffectProgramRuntimeTests.checkpoint
    resolve = bound.BoundEffectProgramRuntimeTests.resolve
    replay = bound.BoundEffectProgramRuntimeTests.replay

    def run_printing(self, printing):
        fixture = ROOT / "tests/fixtures/bound-effect-program-cards.json"
        rows = json.loads(fixture.read_text(encoding="utf-8"))["cards"]
        # Retain the fixture's known executable keyword and mana requirements.
        body = next(row for row in rows if row["name"] == "Generic Bound Body")
        body.update(type_line="Enchantment Creature — Case", id=printing,
                    illustration_id=printing, frame_effects=["showcase"] if printing == "B" else [])
        source = json.dumps(body, sort_keys=True).encode()
        reference = PrintingReference(printing, body["oracle_id"], sha256(source).hexdigest())
        frame = FrameDescription(reference, "Case", "vertical-left", "bottom")
        with TemporaryDirectory() as directory:
            path = Path(directory)
            oracle = path / "oracle.jsonl"
            oracle.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            rulings = path / "rulings.jsonl"
            rulings.write_bytes(b"")
            catalog = path / "cards.sqlite3"
            build_card_database(oracle, rulings, catalog, include_raw=True)
            with CardDatabase(catalog) as db:
                self.db = db
                self.registry = load_default_capability_registry()
                self.deck = DeckDefinition("Case", [
                    DeckEntry("Generic Bound Commander", 1, "commander"),
                    DeckEntry("Generic Bound Plains", 30),
                ], ["Generic Bound Commander"])
                frame.verify(db.lookup(body["name"]), source)
                session = self.session(720002)
                engine = session.engine
                card = self.add(engine, body["name"], zone="hand")
                offer = self.ready(session, card, {"W": 1})
                self.assertEqual(offer["id"], "cast:" + card.ref)
                self.assertEqual(offer["cost"], "{W}")
                self.checkpoint(session)
                before = authoritative_state_hash(session.state)
                command = {"action_id": offer["id"], "pay": "auto"}
                self.assertFalse(session.act("pilot:B", command.copy()).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                result = session.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.resolve(session)
                permanent = engine.state.cards[card.object_id]
                self.assertEqual(permanent.zone, "battlefield")
                values = engine._effective_card_data(permanent)
                self.assertIn("Case", values["type_line"])
                self.replay(session, load=True)
                return (offer["id"], offer["cost"], values["type_line"], values["power"],
                        values["toughness"], values["mana_value"])

    def test_case_art_preserves_cast_and_replays(self):
        self.assertEqual(self.run_printing("A"), self.run_printing("B"))
