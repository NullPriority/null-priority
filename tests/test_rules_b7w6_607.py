"""Focused compiler, adapter, and live runtime tests (Worker B7-w6) for CR 607.

Covers:
- Native `OracleNode.linked_static_paragraph` field (`quorune.compiler.ir_model`)
  and `to_dict()` omission when `None` / emission when set.
- `_node_group_provenance` / `program_from_generated_node_group`
  (`quorune.compiler.program_composition`) copying valid `linked_static_paragraph`
  into `SemanticProgram.provenance`, failing closed on malformed values, and
  omitting it on multi-node composed spells.
- Adapter bypass path (`quorune.card_programs.adapters._compile_card_program_from_ir`)
  preserving `OracleNode.linked_static_paragraph` without running `oracle_ir.py`'s
  post-pass attacher.
- Live `CommanderEngine` CR 607.2h positive / negative / interaction / replay
  coverage for same-paragraph static+trigger dispatch scoping.
- Live `CommanderEngine` CR 607.2h/701.43 confirmation that `permanent.exerted`
  uses `linked_exert_program` as its dedicated guard and does not emit
  `authorizing_paragraph` into event-log payloads.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from common import ROOT, keep_all, make_session
from quorune.card_programs.adapters import _compile_card_program_from_ir
from quorune.carddb import CardDatabase
from quorune.compiler.ir_model import (
    OracleCardIR,
    OracleFaceIR,
    OracleNode,
    SourceSpan,
)
from quorune.compiler.program_composition import _node_group_provenance
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticProgram
from quorune.session import CommanderSession
from quorune.tap_state import exert_permanent
from scripts.build_test_database import build_fixture_database
from engine_advance_support import reset_session_checkpoint_and_logs


class RulesB7w6CR607Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        db_path = Path(cls.tmp.name) / "b7w6_607.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/enlist-cards.json",
            ],
            db_path,
        )
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "B7w6CR607",
            [
                DeckEntry("Generic Bound Commander", 1, "commander"),
                DeckEntry("Argivian Cavalier", 1),
                DeckEntry("Generic Bound Plains", 30),
            ],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.tmp.cleanup()

    def _make_session_and_engine(self, seed: int):
        session = make_session(
            self.db,
            self.deck,
            self.deck,
            players=2,
            seed=seed,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = "A"
        engine.state.stack.clear()
        return session, engine

    def _make_trigger_node(
        self,
        *,
        node_id: str,
        line: int,
        event: str,
        linked_static_paragraph: object = None,
        kind: str = "triggered_ability",
        text: str = "Enlist",
    ) -> OracleNode:
        return OracleNode(
            node_id=node_id,
            kind=kind,
            text=text,
            span=SourceSpan(start=0, end=max(1, len(text)), line=line),
            active_zone="battlefield",
            event=event,
            lowerable=True,
            exact=True,
            template_id="fixture-cr607-2h-trigger-v1",
            effects=({"op": "draw_cards", "player": "$controller", "count": 1},),
            mechanics=("cr-603-handling-triggered-abilities",),
            runtime_coverage=("trigger_fixture",),
            linked_static_paragraph=linked_static_paragraph,  # type: ignore[arg-type]
        )

    def _ir_with_nodes(self, record, base_ir: OracleCardIR, nodes: tuple[OracleNode, ...]) -> OracleCardIR:
        face = OracleFaceIR(
            face_id="front",
            face_name=record.name,
            oracle_text=record.oracle_text,
            nodes=nodes,
            residuals=(),
        )
        return replace(base_ir, faces=(face,))

    def test_oracle_node_carries_linked_static_paragraph_natively(self) -> None:
        unset = self._make_trigger_node(node_id="front:n1", line=1, event="combat.enlist.reflexive")
        self.assertIsNone(unset.linked_static_paragraph)
        self.assertNotIn("linked_static_paragraph", unset.to_dict())

        linked = self._make_trigger_node(
            node_id="front:n1:enlist-trigger",
            line=1,
            event="combat.enlist.reflexive",
            linked_static_paragraph="front:p1",
        )
        self.assertEqual("front:p1", linked.linked_static_paragraph)
        self.assertEqual("front:p1", linked.to_dict().get("linked_static_paragraph"))

    def test_node_group_provenance_copies_valid_and_rejects_malformed_or_composed(self) -> None:
        record = self.db.lookup("Argivian Cavalier")
        base_ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )

        # Positive: valid non-empty stripped string propagates.
        valid = self._make_trigger_node(
            node_id="front:n1:enlist-trigger",
            line=1,
            event="combat.enlist.reflexive",
            linked_static_paragraph="front:p1",
        )
        face = OracleFaceIR("front", record.name, record.oracle_text, (valid,), ())
        prov = _node_group_provenance(
            face=face,
            nodes=(valid,),
            ir=base_ir,
            rulings_hash="0" * 64,
            authored_by="oracle-ir-test",
            trust_level="provisional",
            capability_closure=None,
            composed_spell=False,
        )
        self.assertEqual("front:p1", prov.get("linked_static_paragraph"))

        # Negative: malformed values fail closed (omitted from provenance).
        for bad in (None, "", "   ", " front:p1", "front:p1 ", 42, True):
            with self.subTest(bad=bad):
                bad_node = self._make_trigger_node(
                    node_id="front:n1:bad",
                    line=1,
                    event="combat.enlist.reflexive",
                    linked_static_paragraph=bad,
                )
                bad_prov = _node_group_provenance(
                    face=face,
                    nodes=(bad_node,),
                    ir=base_ir,
                    rulings_hash="0" * 64,
                    authored_by="oracle-ir-test",
                    trust_level="provisional",
                    capability_closure=None,
                    composed_spell=False,
                )
                self.assertNotIn("linked_static_paragraph", bad_prov)

        # Negative: multi-node composed spell groups do not inherit a single node's paragraph tag.
        spell_a = self._make_trigger_node(
            node_id="front:n1:a",
            line=1,
            event="resolve",
            kind="spell_ability",
            linked_static_paragraph="front:p1",
            text="Draw a card.",
        )
        spell_b = self._make_trigger_node(
            node_id="front:n1:b",
            line=2,
            event="resolve",
            kind="spell_ability",
            linked_static_paragraph=None,
            text="Draw a card.",
        )
        composed_prov = _node_group_provenance(
            face=face,
            nodes=(spell_a, spell_b),
            ir=base_ir,
            rulings_hash="0" * 64,
            authored_by="oracle-ir-test",
            trust_level="provisional",
            capability_closure=None,
            composed_spell=True,
        )
        self.assertNotIn("linked_static_paragraph", composed_prov)

    def test_adapter_bypass_preserves_linked_static_paragraph_from_ir_node(self) -> None:
        record = self.db.lookup("Argivian Cavalier")
        base_ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        base_face = base_ir.faces[0]
        tagged_nodes = tuple(
            replace(node, linked_static_paragraph="front:p1")
            if node.event == "combat.enlist.reflexive"
            else node
            for node in base_face.nodes
        )
        tagged_ir = self._ir_with_nodes(record, base_ir, tagged_nodes)

        # Call card_programs.adapters directly, bypassing oracle_ir.py's post-pass attacher.
        card_program = _compile_card_program_from_ir(
            self.db,
            record,
            tagged_ir,
            semantic_registry=None,
            capability_registry=self.registry,
            capability_profile="commander_review",
            trust_level="provisional",
        )
        enlist_trigger = next(
            ability for ability in card_program.abilities if ability.event == "combat.enlist.reflexive"
        )
        etb_trigger = next(
            ability for ability in card_program.abilities if ability.event == "permanent.enter.self"
        )
        enlist_static = next(
            ability for ability in card_program.abilities if ability.event == "characteristics.evaluate"
        )
        self.assertEqual("front:p1", enlist_trigger.provenance.get("linked_static_paragraph"))
        self.assertNotIn("linked_static_paragraph", etb_trigger.provenance)
        self.assertNotIn("linked_static_paragraph", enlist_static.provenance)

    def test_live_607_2h_adapter_lowered_scoping_interaction_and_replay(self) -> None:
        session, engine = self._make_session_and_engine(6072861)
        record = self.db.lookup("Argivian Cavalier")
        source = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A" and card.oracle_id == record.oracle_id
        )
        engine.move_card(source.object_id, "battlefield", controller="A", log=False)

        base_ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        tagged_nodes = tuple(
            replace(node, linked_static_paragraph="front:p1")
            if node.event == "combat.enlist.reflexive"
            else node
            for node in base_ir.faces[0].nodes
        )
        tagged_ir = self._ir_with_nodes(record, base_ir, tagged_nodes)
        card_program = _compile_card_program_from_ir(
            self.db,
            record,
            tagged_ir,
            semantic_registry=None,
            capability_registry=self.registry,
            capability_profile="commander_review",
            trust_level="trusted",
        )
        for ability in card_program.abilities:
            engine.semantics.put(ability)

        enlist_trigger = next(
            ability for ability in card_program.abilities if ability.event == "combat.enlist.reflexive"
        )
        self.assertEqual("front:p1", enlist_trigger.provenance.get("linked_static_paragraph"))
        self.assertTrue(engine.semantic_program_is_current_trusted(enlist_trigger))

        before_hash = authoritative_state_hash(engine.state)
        for bad_ctx in (
            {},
            {"authorizing_paragraph": "front:p2"},
            {"authorizing_paragraph": ""},
            {"authorizing_paragraph": "   "},
            {"authorizing_paragraph": 7},
        ):
            with self.subTest(context=bad_ctx):
                self.assertEqual(
                    [],
                    engine._dispatch_semantic_event("combat.enlist.reflexive", bad_ctx, sources=[source]),
                )
        self.assertEqual(before_hash, authoritative_state_hash(engine.state))

        # Positive: matching authorizing_paragraph fires the adapter-lowered linked trigger.
        refs = engine._dispatch_semantic_event(
            "combat.enlist.reflexive",
            {"authorizing_paragraph": "front:p1"},
            sources=[source],
        )
        self.assertEqual(1, len(refs))

        # Interaction: separate-paragraph ETB trigger fires without requiring authorizing_paragraph.
        etb_refs = engine._dispatch_semantic_event(
            "permanent.enter",
            {"card": source.ref, "controller": "A"},
            sources=[source],
        )
        self.assertEqual(1, len(etb_refs))

        # Replay: checkpoint current state (including pending trigger batch) and verify
        # save/load/replay preserves exact authoritative state hash.
        reset_session_checkpoint_and_logs(session, session.state, checkpoint_envelope)
        with tempfile.TemporaryDirectory() as directory:
            save_path = Path(directory) / "b7w6-607-2h"
            session.save(save_path)
            replay_result = replay_record(save_path, self.db, verify=True)
            self.assertTrue(replay_result["ok"], replay_result)
            self.assertEqual(authoritative_state_hash(session.state), replay_result["final_state_hash"])
            reloaded = CommanderSession.load(self.db, save_path)
            self.assertEqual(
                authoritative_state_hash(session.state),
                authoritative_state_hash(reloaded.state),
            )

    def test_exert_permanent_uses_linked_exert_program_guard_without_authorizing_paragraph(self) -> None:
        session, engine = self._make_session_and_engine(6072862)
        record = self.db.lookup("Argivian Cavalier")
        source = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A" and card.oracle_id == record.oracle_id
        )
        engine.move_card(source.object_id, "battlefield", controller="A", log=False)

        key_a = f"{source.oracle_id}:trigger:front:n1"
        key_b = f"{source.oracle_id}:trigger:front:n2"
        for key, label in ((key_a, "Exert result A"), (key_b, "Exert result B")):
            engine.semantics.put(
                SemanticProgram(
                    key=key,
                    label=label,
                    oracle_id=source.oracle_id,
                    ability_id=key.split(":", 1)[1],
                    active_zone="battlefield",
                    event="permanent.exerted",
                    effects=[],
                    event_condition={
                        "all": [
                            {"field": "card", "op": "eq", "value": "$source.ref"},
                            {"field": "linked_exert_program", "op": "eq", "value": key},
                        ]
                    },
                    provenance={"authored_by": "test-b7w6"},
                )
            )

        # Negative: mana-cost exert (linked_program=None) triggers neither attack-exert result.
        mana_batch: list = []
        exert_permanent(engine, source, actor="A", linked_program=None, trigger_batch=mana_batch)
        self.assertEqual([], mana_batch)

        # Positive: linked attack exert triggers only the exact paired semantic key.
        attack_batch: list = []
        exert_permanent(engine, source, actor="A", linked_program=key_a, trigger_batch=attack_batch)
        self.assertEqual([key_a], [item.semantic_key for item in attack_batch])

        # Confirm event-log context keeps linked_exert_program without authorizing_paragraph.
        exert_events = [event for event in engine.state.events if event.code == "permanent.exerted"]
        self.assertEqual(2, len(exert_events))
        self.assertNotIn("authorizing_paragraph", exert_events[0].details)
        self.assertNotIn("linked_exert_program", exert_events[0].details)
        self.assertNotIn("authorizing_paragraph", exert_events[1].details)
        self.assertEqual(key_a, exert_events[1].details.get("linked_exert_program"))
        _ = session


if __name__ == "__main__":
    unittest.main()
