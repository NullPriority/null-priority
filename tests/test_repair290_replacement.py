"""CR 614.12 and 614.13b through zone snapshots and prevention aftermath."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.damage_prevention_aftermath import commit_prevention_mill
from quorune.entry_copy import ENTRY_COPY_HANDLER, EntryCopySpec
from quorune.errors import GameRuleError
from quorune.milling import MillRequest, commit_mill, prepare_mill
from quorune.object_predicate import ObjectQuerySpec
from quorune.record import authoritative_state_hash
from quorune.replacement import EntryReplacementScope, ReplaceableEvent, ReplacementClass
from quorune.replacement.operations import PreventAmount, TWICE_DAMAGE_MILL_VERSION
from quorune.semantic_runtime.zone_replacements import (
    capture_zone_change_replacement_snapshot, prepare_zone_change_replacement_snapshot,
)
from tests import test_mill_rules as mills, test_granted_saga_read_ahead as sagas


class EntryMill(unittest.TestCase):
    setUpClass = classmethod(mills.FixedMillRuntimeTests.setUpClass.__func__)
    tearDownClass = classmethod(mills.FixedMillRuntimeTests.tearDownClass.__func__)
    session = mills.FixedMillRuntimeTests.session

    def test_prevention_mill_skips_simultaneous_entrants(self):
        engine = self.session(29061413).engine
        cards = mills.FixedMillRuntimeTests.isolate_library(engine, "B", 5)
        protected = tuple(cards[i].object_id for i in (0, 2))
        event = ReplaceableEvent("prevent", "damage", "B", {"prevention_applied": {"mill": 1}},
                                 applied_effects=("mill",), entry_scope=EntryReplacementScope(protected, protected))
        effect = SimpleNamespace(effect_id="mill", operations=(
            PreventAmount(schema_version=TWICE_DAMAGE_MILL_VERSION, mill_player="B"),
        ))
        commit_prevention_mill(engine, (ReplaceableEvent.from_dict(event.to_dict()),), (effect,))
        self.assertEqual(["library", "graveyard", "library", "graveyard", "library"],
                         [engine.state.cards[c.object_id].zone for c in cards])

    def test_recheck_projected_top_before_commit(self):
        engine = self.session(29061414).engine
        a, b, c = mills.FixedMillRuntimeTests.isolate_library(engine, "B", 3)
        scope = EntryReplacementScope((a.object_id,), (a.object_id,))
        plan = prepare_mill(engine, MillRequest("A", "B", 1, "nested", entry_scope=scope))
        self.assertEqual(b.ref, plan.top_first[0].ref)
        self.assertEqual(a.ref, prepare_mill(engine, MillRequest("A", "B", 1, "ordinary")).top_first[0].ref)
        engine.move_card(b.object_id, "hand", log=False)
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(GameRuleError, "library top changed"):
            commit_mill(engine, plan)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual((c.ref,), commit_mill(engine, prepare_mill(engine, plan.request)).refs)


class SagaForms(unittest.TestCase):
    setUpClass = classmethod(sagas.GrantedSagaReadAheadTests.setUpClass.__func__)
    tearDownClass = classmethod(sagas.GrantedSagaReadAheadTests.tearDownClass.__func__)
    start = sagas.GrantedSagaReadAheadTests.start

    def test_external_grant_uses_copy_recipient(self):
        witness, session = self.start()
        engine = session.engine
        witness.add_permanent(engine, seat="C", name="Barbara Wright", ref="grant")
        witness.add_permanent(engine, seat="A", name="Ordinary Saga Chapter Fixture", ref="donor")
        source = witness.add_permanent(engine, seat="C", name="Barbara Wright", ref="entrant")
        engine.state.players["C"].zones["battlefield"].remove(source.object_id)
        source.zone = "stack"
        spec = EntryCopySpec(ObjectQuerySpec(zones=("battlefield",), types_all=("enchantment",)))
        program = SimpleNamespace(key="fixture-copy", capability_dependencies=(), handlers=({
            "handler_id": ENTRY_COPY_HANDLER, "schema_version": 1, "event": "zone.change", "copy": spec.to_dict(),
        },))
        before = authoritative_state_hash(engine.state)
        for seat in ("B", "C"):
            # Supply just the fixture copy ability. Candidate discovery, layer
            # evaluation, replacement ordering and counter planning stay live.
            with patch("quorune.semantic_runtime.entry_copy._copy_programs", side_effect=[(program,), ()]):
                snapshot = capture_zone_change_replacement_snapshot(
                    engine, ((source.object_id, "battlefield"),), destination_controllers={source.object_id: seat})
            choice, = (e.effect_id for e in snapshot.effects if e.replacement_class == ReplacementClass.ENTERS_COPY)
            chapters = sorted(e.effect_id for e in snapshot.effects if "granted-read-ahead" in e.effect_id)
            self.assertEqual(3 if seat == "C" else 0, len(chapters))
            selections = (choice, chapters[-1]) if chapters else (choice,)
            prepared = prepare_zone_change_replacement_snapshot(snapshot, selections=selections, host=engine)
            self.assertEqual(3 if chapters else None, prepared[source.object_id].read_ahead_chapter)
            self.assertEqual(before, authoritative_state_hash(engine.state))
