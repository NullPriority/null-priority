"""Focused CR 400.6 destination-visibility gate and CR 607 audit tests (Worker B8-w10)."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from common import ROOT, keep_all, make_session
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.self_graveyard_exile_model import (
    SELF_GRAVEYARD_SHUFFLE_HANDLER,
    self_graveyard_shuffle_descriptor,
)
from quorune.semantic_runtime.zone_replacement_inputs import (
    _destination_allows_source_local_inspection,
    source_local_zone_replacement_effects,
)
from quorune.semantic_runtime.zone_replacement_model import ZoneChangeSubjectSnapshot
from quorune.semantic_runtime.zone_replacements import (
    default_zone_change_replacement_registry,
    prepare_zone_change_replacement,
)
from quorune.semantics import SemanticProgram
from quorune.session import CommanderSession
from quorune.zone_object_state import mark_library_card_exiled_face_down
from quorune.zone_trigger_events import ZoneTransitionKind
from scripts.build_test_database import build_fixture_database


class RulesB8w10CR4006And607Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        db_path = Path(cls.tmp.name) / "b8w10_400_6_607.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests/fixtures/self-graveyard-reveal-and-owner-shuffle-cards.json",
                ROOT / "tests/fixtures/devour-entry-counted-results-cards.json",
            ],
            db_path,
        )
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "B8w10",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Darksteel Colossus", 1),
                DeckEntry("Plains", 30),
            ],
            ["Isamaru, Hound of Konda"],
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
        record = self.db.lookup("Darksteel Colossus", fuzzy=False)
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        register_generated_programs(
            self.db,
            engine.semantics,
            [record],
            capability_registry=self.registry,
            capability_profile="commander_review",
            compiled_oracle_irs={record.oracle_id: (record, ir)},
        )
        return session, engine

    def _subject(
        self,
        card,
        *,
        origin: str | None = None,
        destination: str,
        destination_controller: str | None = None,
        owner: str | None = None,
    ) -> ZoneChangeSubjectSnapshot:
        return ZoneChangeSubjectSnapshot(
            object_id=card.object_id,
            object_ref=card.ref,
            logical_object_id=card.logical_object_id,
            owner=owner or card.owner,
            controller=card.controller,
            origin=origin or card.zone,
            destination=destination,
            destination_controller=destination_controller if destination_controller is not None else (owner or card.owner),
            entry_face_id="front",
            object_types=("artifact", "creature"),
            is_card_object=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )

    def _colossus_card_and_program(self, engine):
        record = self.db.lookup("Darksteel Colossus", fuzzy=False)
        card = next(
            c for c in engine.state.cards.values()
            if c.owner == "A" and c.oracle_id == record.oracle_id
        )
        program = next(
            p for p in engine.semantics.programs_for_oracle(record.oracle_id)
            if p.event == "zone.change"
        )
        return record, card, program

    def test_b8w10_400_6_public_destination_exposes_self_replacement_even_from_hidden_library(self) -> None:
        session, engine = self._make_session_and_engine(4006101)
        record, card, program = self._colossus_card_and_program(engine)
        self.assertEqual("library", card.zone)
        self.assertFalse(card.face_down)

        # Positive: hidden library -> public graveyard exposes the owner's shuffle replacement.
        subject = self._subject(card, origin="library", destination="graveyard")
        self.assertTrue(_destination_allows_source_local_inspection(engine, card, subject))
        effects = source_local_zone_replacement_effects(
            engine,
            default_zone_change_replacement_registry(),
            record,
            card,
            subject,
            (program,),
        )
        self.assertEqual(1, len(effects))
        self.assertTrue(effects[0].effect_id.startswith(SELF_GRAVEYARD_SHUFFLE_HANDLER + ":"))

        # Positive: battlefield -> graveyard face-up exposes self replacement.
        bf_card = engine.move_card(card.object_id, "battlefield", controller="A", log=False)
        bf_subject = self._subject(bf_card, origin="battlefield", destination="graveyard")
        self.assertTrue(_destination_allows_source_local_inspection(engine, bf_card, bf_subject))
        bf_effects = source_local_zone_replacement_effects(
            engine,
            default_zone_change_replacement_registry(),
            record,
            bf_card,
            bf_subject,
            (program,),
        )
        self.assertEqual(1, len(bf_effects))
        _ = session

    def test_b8w10_400_6_hidden_and_concealed_destinations_block_self_replacement_inspection(self) -> None:
        _, engine = self._make_session_and_engine(4006102)
        record, card, program = self._colossus_card_and_program(engine)
        registry = default_zone_change_replacement_registry()

        # Negative: hidden destinations (hand, library, outside) never expose source-local replacements.
        for hidden_dest in ("hand", "library", "outside"):
            with self.subTest(destination=hidden_dest):
                subj = self._subject(card, origin="library", destination=hidden_dest)
                self.assertFalse(_destination_allows_source_local_inspection(engine, card, subj))
                self.assertEqual(
                    (),
                    source_local_zone_replacement_effects(engine, registry, record, card, subj, (program,)),
                )

        # Even if a synthetic program lacked a destination guard, the gate still blocks hidden destinations.
        synth_program = SemanticProgram(
            key="synthetic:b8w10:self-shuffle",
            label="Synthetic self shuffle",
            oracle_id=record.oracle_id,
            ability_id="static:b8w10",
            active_zone="all",
            event="zone.change",
            effects=[],
            handlers=(self_graveyard_shuffle_descriptor(),),
            provenance={"authored_by": "test-b8w10"},
        )
        for hidden_dest in ("hand", "library", "outside"):
            with self.subTest(synthetic_destination=hidden_dest):
                subj = self._subject(card, origin="library", destination=hidden_dest)
                self.assertEqual(
                    (),
                    source_local_zone_replacement_effects(engine, registry, record, card, subj, (synth_program,)),
                )

        # Hidden-info: face-down card entering battlefield under opponent's control
        # must NOT allow owner inspection even with stale origin known_to=[owner].
        fd_entry = deepcopy(card)
        fd_entry.face_down = True
        fd_entry.known_to = ["A"]
        opp_bf_subj = self._subject(fd_entry, origin="library", destination="battlefield", destination_controller="B")
        self.assertFalse(_destination_allows_source_local_inspection(engine, fd_entry, opp_bf_subj))
        self.assertEqual(
            (),
            source_local_zone_replacement_effects(engine, registry, record, fd_entry, opp_bf_subj, (program,)),
        )

        # Positive contrast: face-down card entering battlefield under owner's control is viewable by owner.
        own_bf_subj = self._subject(fd_entry, origin="library", destination="battlefield", destination_controller="A")
        self.assertTrue(_destination_allows_source_local_inspection(engine, fd_entry, own_bf_subj))

        # Hidden-info: face-down card in non-battlefield zone moving to graveyard fails closed.
        fd_gy_subj = self._subject(fd_entry, origin="exile", destination="graveyard")
        self.assertFalse(_destination_allows_source_local_inspection(engine, fd_entry, fd_gy_subj))
        self.assertEqual(
            (),
            source_local_zone_replacement_effects(engine, registry, record, fd_entry, fd_gy_subj, (program,)),
        )

        # Positive contrast: ordinary move from battlefield (even if face_down) to graveyard turns face-up.
        fd_bf = replace(fd_entry, zone="battlefield")
        fd_bf_gy_subj = self._subject(fd_bf, origin="battlefield", destination="graveyard")
        self.assertTrue(_destination_allows_source_local_inspection(engine, fd_bf, fd_bf_gy_subj))
        # Layer-6 static applicability still fails closed when face-down on the battlefield.
        self.assertEqual(
            (),
            source_local_zone_replacement_effects(engine, registry, record, fd_bf, fd_bf_gy_subj, (program,)),
        )

    def test_b8w10_400_6_face_down_exile_requires_live_owner_look_grant(self) -> None:
        _, engine = self._make_session_and_engine(4006103)
        record, card, program = self._colossus_card_and_program(engine)
        registry = default_zone_change_replacement_registry()

        # Move to exile so face_down_exile_viewers validates against the live state object.
        exiled = engine.move_card(card.object_id, "exile", log=False)
        exile_subj = self._subject(exiled, origin="exile", destination="exile")

        # Negative: unviewed face-down exile card denies owner inspection.
        mark_library_card_exiled_face_down(exiled, viewer=None)
        self.assertFalse(_destination_allows_source_local_inspection(engine, exiled, exile_subj))
        self.assertEqual(
            (),
            source_local_zone_replacement_effects(engine, registry, record, exiled, exile_subj, (program,)),
        )

        # Negative: opponent-only face-down exile look grant denies owner ("A") inspection.
        mark_library_card_exiled_face_down(exiled, viewer="B", cast_source="stack:b8w10")
        self.assertFalse(_destination_allows_source_local_inspection(engine, exiled, exile_subj))
        self.assertEqual(
            (),
            source_local_zone_replacement_effects(engine, registry, record, exiled, exile_subj, (program,)),
        )

        # Positive: explicit private owner look grant permits owner inspection.
        exiled.annotations.pop("temporary_play_permission", None)
        mark_library_card_exiled_face_down(exiled, viewer="A")
        self.assertTrue(_destination_allows_source_local_inspection(engine, exiled, exile_subj))

        # Negative: prospective face-down card not yet in exile fails closed.
        not_exiled = deepcopy(exiled)
        not_exiled.zone = "library"
        self.assertFalse(
            _destination_allows_source_local_inspection(
                engine, not_exiled, self._subject(not_exiled, origin="library", destination="exile")
            )
        )

    def test_b8w10_400_6_live_library_to_graveyard_replacement_and_hidden_prepare_replay(self) -> None:
        session, engine = self._make_session_and_engine(4006104)
        _, card, _ = self._colossus_card_and_program(engine)

        # Hidden destination prepare_zone_change_replacement causes no mutation and no self-shuffle effect.
        before_prepare = authoritative_state_hash(engine.state)
        prepared_hand = prepare_zone_change_replacement(
            engine, card, "hand", error_type=GameRuleError,
        )
        self.assertEqual("hand", prepared_hand.destination)
        self.assertFalse(
            any(e.effect_id.startswith(SELF_GRAVEYARD_SHUFFLE_HANDLER + ":") for e in prepared_hand.effects)
        )
        self.assertEqual(before_prepare, authoritative_state_hash(engine.state))

        # Live mill-style move (library -> graveyard) redirects Darksteel Colossus to library and shuffles once.
        session.initial_checkpoint = checkpoint_envelope(session.state)
        session.commands.clear()
        session.decisions.clear()
        before_shuffles = engine.state.players["A"].stats.get("shuffle_count", 0)
        moved = engine.move_card(card.object_id, "graveyard", reason="mill", log=True, semantic_events=True)
        self.assertEqual("library", moved.zone)
        self.assertNotIn(card.object_id, engine.state.players["A"].zones["graveyard"])
        self.assertEqual(before_shuffles + 1, engine.state.players["A"].stats.get("shuffle_count", 0))

        # Checkpoint & replay verification.
        session.initial_checkpoint = checkpoint_envelope(session.state)
        session.commands.clear()
        session.decisions.clear()
        with tempfile.TemporaryDirectory() as directory:
            save_path = Path(directory) / "b8w10-400-6"
            session.save(save_path)
            replay_result = replay_record(save_path, self.db, verify=True)
            self.assertTrue(replay_result["ok"], replay_result)
            self.assertEqual(authoritative_state_hash(session.state), replay_result["final_state_hash"])
            reloaded = CommanderSession.load(self.db, save_path)
            self.assertEqual(
                authoritative_state_hash(session.state),
                authoritative_state_hash(reloaded.state),
            )

    def test_b8w10_607_2g_devour_entry_receipt_is_incarnation_scoped_and_fail_closed(self) -> None:
        from quorune.devour import (
            DEVOUR_ENTRY_RECEIPT_FIELD,
            DevourEntryAmount,
            DevourEntryReceipt,
            resolve_devour_entry_amount,
        )

        # Positive: matching entrant incarnation resolves exact devoured count.
        receipt = DevourEntryReceipt(object_id="obj-1", logical_object_id="obj-1:inc2", count=3)
        item = SimpleNamespace(
            kind="triggered_ability",
            source_object_id="obj-1",
            context={
                "event": "permanent.enter",
                "card_object_identity": "obj-1:inc2",
                DEVOUR_ENTRY_RECEIPT_FIELD: receipt.to_dict(),
            },
        )
        self.assertEqual(3, resolve_devour_entry_amount(DevourEntryAmount(1).to_dict(), item))
        self.assertEqual(6, resolve_devour_entry_amount(DevourEntryAmount(2).to_dict(), item))

        # Negative: wrong incarnation, wrong object ID, or missing receipt fails closed.
        for bad_ctx in (
            {**item.context, "card_object_identity": "obj-1:inc3"},
            {**item.context, "event": "permanent.leave"},
            {k: v for k, v in item.context.items() if k != DEVOUR_ENTRY_RECEIPT_FIELD},
        ):
            with self.subTest(bad_ctx=bad_ctx):
                bad_item = SimpleNamespace(kind="triggered_ability", source_object_id="obj-1", context=bad_ctx)
                with self.assertRaises(ValueError):
                    resolve_devour_entry_amount(DevourEntryAmount(1).to_dict(), bad_item)

        bad_obj_item = SimpleNamespace(kind="triggered_ability", source_object_id="obj-2", context=item.context)
        with self.assertRaises(ValueError):
            resolve_devour_entry_amount(DevourEntryAmount(1).to_dict(), bad_obj_item)

    def test_b8w10_607_2c_linked_graveyard_aura_records_only_actual_arrival_incarnation(self) -> None:
        from quorune.aura.runtime import return_linked_graveyard_creature
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.enchant_spec import LinkedGraveyardCreatureEnchantSpec
        from quorune.rules.linked_graveyard_aura import LINK_ANNOTATION

        session, engine = self._make_session_and_engine(6072003)
        aura = next(c for c in engine.state.cards.values() if c.owner == "A" and c.printed_name == "Plains")
        creature = next(
            c for c in engine.state.cards.values()
            if c.owner == "A" and c.printed_name == "Darksteel Colossus"
        )
        engine.move_card(aura.object_id, "battlefield", controller="A", log=False)
        engine.move_card(creature.object_id, "exile", log=False)
        spec = LinkedGraveyardCreatureEnchantSpec(LINK_ANNOTATION)

        # Positive: actual arrival on the battlefield records the exact returned incarnation.
        result = return_linked_graveyard_creature(
            engine,
            aura,
            creature,
            spec,
            actor="A",
            reason="b8w10 test arrival",
            effect={"event_code": "aura.linked_graveyard_return"},
        )
        arrived = engine.state.cards[creature.object_id]
        self.assertEqual(arrived.ref, result)
        self.assertEqual("battlefield", arrived.zone)
        self.assertEqual(
            ContinuousObjectIdentity(arrived.object_id, arrived.logical_object_id).to_dict(),
            aura.annotations.get(LINK_ANNOTATION),
        )

        # Negative: when a non-permanent card fails to enter the battlefield,
        # link_annotation is cleared to None (no stale link remains, CR 607.2c).
        nexus_rec = self.db.lookup("Nexus of Fate", fuzzy=False)
        from quorune.model import CardInstance
        from quorune.game_object_store import GameObjectStore
        instant = CardInstance(
            object_id="b8w10:instant:1",
            ref="C999",
            oracle_id=nexus_rec.oracle_id,
            printed_name=nexus_rec.name,
            owner="A",
            controller="A",
            zone="graveyard",
            object_kind="card",
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=["A", "B"],
            revealed_to=["A", "B"],
        )
        GameObjectStore(engine).commit(upserts=(instant,))
        engine.state.players["A"].zones["graveyard"].append(instant.object_id)
        neg_result = return_linked_graveyard_creature(
            engine,
            aura,
            instant,
            spec,
            actor="A",
            reason="b8w10 test non-arrival",
            effect={"event_code": "aura.linked_graveyard_return"},
        )
        self.assertIsNone(neg_result)
        self.assertIsNone(aura.annotations.get(LINK_ANNOTATION))
        self.assertEqual("graveyard", engine.state.cards[instant.object_id].zone)
        _ = session

    def test_b8w10_607_blocked_entries_match_pinned_cr_corpus(self) -> None:
        import hashlib

        cr_review = json.loads((ROOT / "rules/conformance-reviews/cr-607.json").read_text(encoding="utf-8"))
        cr_path = ROOT / "local/rules/MagicCompRules-2026-11-06-524f5195a1e5.txt"
        blocked = [case for case in cr_review["cases"] if case["status"] == "blocked"]
        by_case_id = {case["rule_id"]: case for case in cr_review["cases"]}
        expected_ids = ("607.1", "607.2c", "607.2g", "607.2m", "607.2n", "607.4")
        self.assertEqual(
            {"607.1", "607.2c", "607.2g", "607.2n"},
            {case["rule_id"] for case in blocked},
        )
        for promoted_id in ("607.2m", "607.4"):
            self.assertEqual("passing", by_case_id[promoted_id]["status"], promoted_id)
        checked_cases = [by_case_id[rid] for rid in expected_ids]
        if cr_path.is_file():
            lines = [line.strip() for line in cr_path.read_text(encoding="utf-8-sig").splitlines()]
            corpus: dict[str, str] = {}
            for idx, line in enumerate(lines):
                for rule_id in expected_ids:
                    if line.startswith(rule_id + " ") or line.startswith(rule_id + ". "):
                        body = line.split(" ", 1)[1]
                        if idx + 1 < len(lines) and lines[idx + 1].startswith("Example:"):
                            body = body + "\n" + lines[idx + 1]
                        corpus[rule_id] = body
            for case in checked_cases:
                rid = case["rule_id"]
                self.assertIn(rid, corpus)
                digest = hashlib.sha256(corpus[rid].encode("utf-8")).hexdigest()
                self.assertEqual(case["rule_text_sha256"], digest, rid)
        else:
            rule_index = json.loads((ROOT / "rules/rule-index.json").read_text(encoding="utf-8"))
            self.assertEqual(
                "524f5195a1e5f54bb13c735edf399ac717a4458e2713f398d1a3e6877186b829",
                rule_index["source_sha256"],
            )
            by_id = {r["rule_id"]: r for r in rule_index["rules"]}
            for case in checked_cases:
                rid = case["rule_id"]
                self.assertIn(rid, by_id)
                self.assertEqual(case["rule_text_sha256"], by_id[rid]["text_sha256"], rid)


if __name__ == "__main__":
    unittest.main()
