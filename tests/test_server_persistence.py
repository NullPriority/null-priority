from __future__ import annotations

import scenario_protocol_fixture as scenario
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from common import load_assets, make_session
from quorune import (
    CommandEnvelope,
    DirectoryGamePersistence,
    GameManager,
    GameService,
    PROTOCOL_VERSION,
    SqliteIdempotencyRepository,
)
from quorune.record_checkpoint import VerifiedJournalWriter, _atomic_jsonl
from quorune.review_artifacts import write_review_artifacts
from session_fixture_support import teardown_prepared_rules_cls


class SemanticSnapshotInputsTests(unittest.TestCase):
    def test_native_save_identity_preserves_order_and_checks_nested_live_edits(self):
        from copy import deepcopy
        from quorune.native_rules import native

        current = {"z": [1], "a": [2]}
        rows = (current,)
        proof = native.SemanticSnapshotProof.capture(rows)
        self.assertIs(proof, deepcopy(proof))
        self.assertTrue(proof.matches(rows))
        current["z"][0] = True
        self.assertFalse(proof.matches(rows))
        current["z"][0] = 1
        self.assertTrue(proof.matches(rows))
        current["z"] = current.pop("z")
        self.assertFalse(proof.matches(rows))

    def test_saved_semantics_reuses_stock_proof_and_rechecks_file_bytes(self):
        from quorune.native_rules import native
        from quorune.semantics import SemanticRegistry

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "semantics.json"
            registry = SemanticRegistry(include_builtin_packs=False)
            registry.path = path
            ability, _ = self.shared_program()
            registry.put(ability)
            registry.save(reuse_unchanged=True)
            before = path.read_bytes()
            proof, _ = registry._record_snapshot
            self.assertIsInstance(proof, native.SemanticSnapshotProof)
            registry.save(reuse_unchanged=True)
            self.assertIs(proof, registry._record_snapshot[0])
            path.write_bytes(b"{}")
            registry.save(reuse_unchanged=True)
            self.assertEqual(before, path.read_bytes())

    def test_native_record_encoders_match_replay_formats(self):
        import json
        from quorune.native_rules import native

        value = {"z": (1.25, -0.0, None), "face": "Clair\\nÉclair", "a": {"y": True, "b": 7}}
        self.assertEqual(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode(),
                         native.ordered_record_json_bytes(value))
        self.assertEqual(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode() + b"\\r\\n",
                         native.pack_plain_journal_rows([value], b"\\r\\n"))
        self.assertIsNone(native.ordered_record_json_bytes({"large": 2 ** 100}))
        self.assertIsNone(native.pack_plain_journal_rows([{"custom": object()}], b"\\n"))

    def test_unchanged_semantics_reuse_the_previous_marshal_fallback(self):
        from quorune.record_trust import save_record_semantics
        from quorune.semantics import SemanticRegistry

        class OversizedProof:
            attempts = 0

            @classmethod
            def capture(cls, rows):
                cls.attempts += 1
                return None

        with tempfile.TemporaryDirectory() as folder, mock.patch(
            "quorune.semantics._NATIVE_SEMANTIC_SNAPSHOT_PROOF", OversizedProof,
        ):
            registry = SemanticRegistry(include_builtin_packs=False)
            registry.path = Path(folder) / "semantics.json"
            ability, _ = self.shared_program()
            registry.put(ability)
            save_record_semantics(registry, reuse_unchanged=True)
            saved = registry.path.read_bytes()
            self.assertEqual(1, OversizedProof.attempts)
            save_record_semantics(registry, reuse_unchanged=True)
            self.assertEqual(1, OversizedProof.attempts)
            self.assertEqual(saved, registry.path.read_bytes())
            previous_digest = registry.record_snapshot_digest
            registry.path.write_bytes(b"!" + saved[1:])
            self.assertIsNone(save_record_semantics(registry, reuse_unchanged=True))
            self.assertEqual(saved, registry.path.read_bytes())
            self.assertEqual(previous_digest, registry.record_snapshot_digest)
            self.assertEqual(2, OversizedProof.attempts)
            save_record_semantics(registry, reuse_unchanged=True)
            self.assertEqual(2, OversizedProof.attempts)
            ability.provenance["changed"] = True
            save_record_semantics(registry, reuse_unchanged=True)
            self.assertEqual(3, OversizedProof.attempts)
            self.assertNotEqual(saved, registry.path.read_bytes())

    def test_native_decision_context_copy_preserves_wire_data_and_falls_back_for_custom_shapes(self):
        from quorune.native_rules import native
        from quorune.record_trust import copy_record_decision_context

        payment = [1, "Éclair", -0.0]
        context = {"legal": {"actions": [{"id": "activate", "payment": payment}]}, "quoted_payment": payment}
        snapshot = copy_record_decision_context(context)
        self.assertEqual(json.dumps(context), json.dumps(snapshot))
        payment.append(2)
        self.assertEqual([1, "Éclair", -0.0], snapshot["quoted_payment"])
        self.assertEqual([1, "Éclair", -0.0], snapshot["legal"]["actions"][0]["payment"])

        custom = {"tuple": (1, 2), 3: ["kept"]}
        self.assertIsNone(native.clone_plain_json(custom))
        copied = copy_record_decision_context(custom)
        self.assertEqual(custom, copied)
        self.assertIsNot(custom[3], copied[3])

    @staticmethod
    def shared_program():
        from quorune.card_programs.model import CardProgram, CardProgramFace
        from quorune.semantics import SemanticProgram

        ability = SemanticProgram(key="fixture:spell", label="Snapshot witness", oracle_id="fixture",
            provenance={"modes": {"z": {"steps": [1]}, "a": {"steps": [2]}}})
        card = CardProgram.create(
            compiler_version="snapshot-fixture", oracle_id="fixture", card_name=None,
            faces=(CardProgramFace("front", None, None, "1" * 64),),
            oracle_source_hash="2" * 64, rulings_source_hash="3" * 64, abilities=(ability,),
        )
        return ability, card

    def test_native_snapshot_preserves_exact_ordered_key_and_live_nested_mutation(self):
        import marshal
        from quorune import semantics

        native = semantics._NATIVE_SEMANTIC_SNAPSHOT_ROWS
        if native is None:
            self.skipTest("native semantic snapshot preparation is unavailable")
        ability, card = self.shared_program()
        programs, cards = [(ability.key, ability)], [card]
        seen = []

        def compare(programs, cards, layouts):
            rows = native(programs, cards, layouts)
            self.assertEqual(
                marshal.dumps(semantics._ordered_snapshot_rows(programs, cards, layouts), 2),
                marshal.dumps(rows, 2),
            )
            seen.append(rows)
            return rows

        with mock.patch.object(semantics, "_NATIVE_SEMANTIC_SNAPSHOT_ROWS", compare):
            before = semantics._record_snapshot_inputs(programs, cards)
            modes = ability.provenance["modes"]
            modes["z"] = modes.pop("z")
            reordered = semantics._record_snapshot_inputs(programs, cards)
            modes["z"]["steps"].append(7)
            edited = semantics._record_snapshot_inputs(programs, cards)
        self.assertEqual(3, len(seen))
        self.assertEqual(3, len({before, reordered, edited}))
        with mock.patch.object(semantics, "_NATIVE_SEMANTIC_SNAPSHOT_ROWS", None):
            self.assertEqual(edited, semantics._record_snapshot_inputs(programs, cards))

    def test_native_snapshot_declines_custom_field_and_iterable_hooks(self):
        from quorune import semantics

        native = semantics._NATIVE_SEMANTIC_SNAPSHOT_ROWS
        if native is None:
            self.skipTest("native semantic snapshot preparation is unavailable")
        ability, card = self.shared_program()
        programs, cards = [(ability.key, ability)], [card]
        original_notes = semantics.SemanticProgram.notes
        accesses = []

        def observed_notes(program):
            accesses.append(program.key)
            return original_notes.__get__(program, type(program))

        with mock.patch.object(semantics, "_NATIVE_SEMANTIC_SNAPSHOT_ROWS", wraps=native) as prepare:
            with mock.patch.object(semantics.SemanticProgram, "notes", property(observed_notes)):
                self.assertIsNotNone(semantics._record_snapshot_inputs(programs, cards))
            prepare.assert_not_called()
        self.assertEqual([ability.key, ability.key], accesses)

        class ObservedAbilities(tuple):
            def __iter__(self):
                accesses.append("abilities")
                return super().__iter__()

        object.__setattr__(card, "abilities", ObservedAbilities(card.abilities))
        self.assertIsNotNone(semantics._record_snapshot_inputs(programs, cards))
        self.assertEqual([ability.key, ability.key, "abilities"], accesses)


class VerifiedJournalWriterTests(unittest.TestCase):
    def test_small_sealed_journal_rewrites_reuse_canonical_row_bytes(self):
        from hashlib import sha256
        import os
        from quorune.native_rules import native
        from quorune.sealed_journal import SealedJournal

        writer = VerifiedJournalWriter()
        rows = SealedJournal([{"sequence": 1, "name": "café\n☂"}])
        with tempfile.TemporaryDirectory() as tmp:
            journal = Path(tmp) / "commands.jsonl"
            with mock.patch.object(native, "canonical_sealed_bytes", wraps=native.canonical_sealed_bytes) as encode:
                writer.write(journal, rows)
                rows.append({"sequence": 2, "values": [False, 1, -0.0]})
                writer.write(journal, rows)
                digest = _atomic_jsonl(journal, rows, seal=True)
            self.assertEqual(2, encode.call_count)
            expected = "".join(
                json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + os.linesep
                for row in rows
            ).encode("utf-8")
            self.assertEqual(expected, journal.read_bytes())
            self.assertEqual(sha256(expected).hexdigest(), digest)

    def test_owned_atomic_journal_borrows_cached_rows_and_keeps_the_live_tail(self):
        import os
        from quorune import record_checkpoint as checkpoint
        from quorune.sealed_journal import SealedJournal

        pack = checkpoint._PACK_CACHED_JOURNAL_PREFIX
        if pack is None:
            self.skipTest("Cached journal packet extension is not installed")
        seen = []

        class UnsealedRow(dict):
            def items(self):
                seen.append("unsealed")
                return super().items()

        rows = SealedJournal([{"value": "café\n☂"}])
        cached = rows[0].canonical_bytes()
        rows.extend((rows[0], {"value": [False, 1, -0.0]}, UnsealedRow(value="legacy")))
        expected = (cached, cached, b'{"value":[false,1,-0.0]}', b'{"value":"legacy"}')
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            path = directory / "commands.jsonl"
            for newline in ("\n", "\r\n"):
                with self.subTest(newline=newline):
                    seen.clear()
                    with (
                        checkpoint.recoverable_journal_appends(directory),
                        mock.patch.object(os, "linesep", newline),
                        mock.patch.object(checkpoint, "_PACK_CACHED_JOURNAL_PREFIX", wraps=pack) as observe,
                    ):
                        _atomic_jsonl(path, rows)
                    observe.assert_called_once()
                    separator = newline.encode("ascii")
                    self.assertEqual(path.read_bytes(), separator.join(expected) + separator)
                    self.assertEqual(seen, ["unsealed"])

    def test_cached_journal_packet_assembly_bounds_prefix_bytes_and_rows(self):
        from quorune import record_checkpoint as checkpoint
        from quorune.sealed_journal import SealedJournal

        pack = checkpoint._PACK_CACHED_JOURNAL_PREFIX
        if pack is None:
            self.skipTest("Cached journal packet extension is not installed")
        small = SealedJournal([{"value": "small"}])[0]
        large = SealedJournal([{"value": "x" * (256 * 1024)}])[0]
        small_wire = small.canonical_bytes() + b"\n"
        large.canonical_bytes()
        layout = checkpoint._JOURNAL_SEQUENCE_LAYOUTS, checkpoint._JOURNAL_ROW_LAYOUT
        self.assertEqual(pack(SealedJournal([small, small]), b"\n", *layout),
                         (small_wire * 2, 2, True))
        self.assertEqual(pack(SealedJournal([small] * 257), b"\n", *layout),
                         (small_wire * 256, 256, False))
        self.assertEqual(pack(SealedJournal([small, large, small]), b"\n", *layout),
                         (small_wire, 1, False))
        self.assertIsNone(pack(SealedJournal([large, small]), b"\n", *layout))

    def test_atomic_journal_cached_prefix_preserves_encoder_and_slot_callbacks(self):
        from quorune import record_checkpoint as checkpoint
        from quorune.sealed_journal import SealedJournal, SealedJournalRow

        rows = SealedJournal({"sequence": i} for i in range(2))
        expected = b"".join(row.canonical_bytes() + checkpoint.os.linesep.encode("ascii") for row in rows)
        encoded_slot = vars(SealedJournalRow)["_encoded"]
        journal_encoder = checkpoint._journal_encoder
        calls = []

        def observe_encoder():
            calls.append("encoder")
            return journal_encoder()

        def observe_slot(row):
            calls.append(row["sequence"])
            return encoded_slot.__get__(row)

        def observe_iteration(journal):
            calls.append("iterator")
            return list.__iter__(journal)

        original_bytes = SealedJournalRow.canonical_bytes

        def observe_canonical_bytes(row):
            calls.append(row["sequence"])
            return original_bytes(row)

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            path = directory / "commands.jsonl"
            for owner, name, method, expected_calls in (
                (SealedJournalRow, "_encoded", property(observe_slot), ["encoder", 0, 1]),
                (SealedJournalRow, "canonical_bytes", observe_canonical_bytes, ["encoder", 0, 1]),
                (SealedJournal, "__iter__", observe_iteration, ["encoder", "iterator"]),
            ):
                with self.subTest(method=name):
                    calls.clear()
                    with (
                        checkpoint.recoverable_journal_appends(directory),
                        mock.patch.object(checkpoint, "_journal_encoder", observe_encoder),
                        mock.patch.object(owner, name, method),
                    ):
                        _atomic_jsonl(path, rows)
                    self.assertEqual(path.read_bytes(), expected)
                    self.assertEqual(calls, expected_calls)

    def test_atomic_journal_does_not_pass_stock_options_to_custom_packet_writer(self):
        from quorune import record_checkpoint as checkpoint
        from quorune.sealed_journal import SealedJournal

        rows = SealedJournal([{"sequence": 1}])
        calls = []

        def custom_packets(actual):
            calls.append(actual)
            yield b'{"sequence":1}\r\n'

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            path = directory / "commands.jsonl"
            with (
                checkpoint.recoverable_journal_appends(directory),
                mock.patch.object(checkpoint, "_journal_packets", custom_packets),
            ):
                _atomic_jsonl(path, rows)
            self.assertEqual(path.read_bytes(), b'{"sequence":1}\r\n')
        self.assertEqual(len(calls), 1)
        self.assertIs(calls[0], rows)

    def test_cached_atomic_journal_failure_keeps_committed_bytes(self):
        from quorune import record_checkpoint as checkpoint
        from quorune.persistence import _record_save_transaction
        from quorune.sealed_journal import SealedJournal

        rows = SealedJournal([{"sequence": 1}])
        rows[0].canonical_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            path = directory / "commands.jsonl"
            (directory / "manifest.json").write_text(json.dumps({"game_id": directory.name}), encoding="utf-8")
            (directory / "checkpoint.json").write_text("{}", encoding="utf-8")
            _atomic_jsonl(path, rows)
            committed = path.read_bytes()
            rows.append({"sequence": 2})
            with self.assertRaisesRegex(OSError, "after replacement"):
                with _record_save_transaction(directory):
                    _atomic_jsonl(path, rows)
                    self.assertTrue(path.read_bytes().startswith(committed))
                    self.assertGreater(len(path.read_bytes()), len(committed))
                    raise OSError("after replacement")
            self.assertEqual(path.read_bytes(), committed)

    def test_unchanged_verified_journal_skips_writes_and_repairs_missing_file(self):
        from quorune.sealed_journal import SealedJournal

        writer = VerifiedJournalWriter()
        rows = SealedJournal({"sequence": number} for number in range(128))
        with tempfile.TemporaryDirectory() as tmp:
            journal = Path(tmp) / "commands.jsonl"
            writer.write(journal, rows)
            committed = journal.read_bytes()
            with mock.patch.object(writer, "_write_suffix", wraps=writer._write_suffix) as write_suffix:
                writer.write(journal, rows)
                write_suffix.assert_not_called()
            self.assertEqual(committed, journal.read_bytes())
            journal.unlink()
            writer.write(journal, rows)
            self.assertEqual(committed, journal.read_bytes())

    def test_reuses_only_the_matching_canonical_prefix(self):
        for name in ("decisions", "commands", "opportunities", "events"):
            with self.subTest(name=name):
                self.check_matching_prefix(name)

    def check_matching_prefix(self, name):
        writer = VerifiedJournalWriter()
        rows = [{"sequence": number, "nested": {"name": "café", "value": 1}} for number in range(128)]
        with tempfile.TemporaryDirectory() as tmp:
            journal = Path(tmp) / f"{name}.jsonl"
            canonical = Path(tmp) / "expected.jsonl"
            writer.write(journal, rows)
            original = journal.read_bytes()
            rows.append({"sequence": 128, "choice": [True, None, "new"]})
            with mock.patch.object(writer, "_copy_prefix", wraps=writer._copy_prefix) as copy:
                writer.write(journal, rows)
                copy.assert_called_once()
            _atomic_jsonl(canonical, rows)
            self.assertTrue(journal.read_bytes().startswith(original))
            self.assertEqual(canonical.read_bytes(), journal.read_bytes())

            # A type change that compares equal in Python can change canonical JSON.
            rows[0]["nested"]["value"] = True
            writer.write(journal, rows)
            _atomic_jsonl(canonical, rows)
            self.assertEqual(canonical.read_bytes(), journal.read_bytes())

            # A recovery or replacement changes the on-disk identity even if the in-memory rows match.
            restored = Path(tmp) / "restored.jsonl"
            restored.write_bytes(original)
            restored.replace(journal)
            writer.write(journal, rows)
            self.assertEqual(canonical.read_bytes(), journal.read_bytes())


    def test_transient_sharing_errors_at_record_transaction_renames(self):
        from quorune import persistence

        for rollback in (False, True):
            with self.subTest(rollback=rollback), tempfile.TemporaryDirectory() as tmp:
                directory = Path(tmp)
                (directory / "manifest.json").write_text(json.dumps({"game_id": directory.name}), encoding="utf-8")
                checkpoint = directory / "checkpoint.json"
                checkpoint.write_text("previous", encoding="utf-8")
                attempts = {}
                real_rename = Path.rename

                def rename(source, target):
                    step = (source.name, Path(target).name)
                    attempts[step] = attempts.get(step, 0) + 1
                    if attempts[step] == 1:
                        locked = PermissionError("Temporary sharing violation")
                        locked.winerror = 32
                        raise locked
                    return real_rename(source, target)

                def save():
                    with persistence._record_save_transaction(directory):
                        replacement = directory / "checkpoint.new"
                        replacement.write_text("updated", encoding="utf-8")
                        replacement.replace(checkpoint)
                        if rollback:
                            raise OSError("The test write failed")

                with mock.patch.object(Path, "rename", rename):
                    if rollback:
                        with self.assertRaisesRegex(OSError, "test write failed"):
                            save()
                    else:
                        save()
                self.assertEqual("previous" if rollback else "updated", checkpoint.read_text(encoding="utf-8"))
                pending = persistence._SAVE_RECOVERY_DIRECTORY
                self.assertFalse((directory / pending).exists())
                self.assertEqual({("before", pending): 2, (pending, "restored" if rollback else "before"): 2}, attempts)

    def test_record_rename_propagates_a_permanent_permission_error(self):
        from quorune import persistence

        denied = PermissionError("A persistent permissions fault")
        denied.winerror = 1314
        with mock.patch.object(Path, "rename", side_effect=denied) as rename, mock.patch.object(persistence, "sleep") as pause:
            with self.assertRaisesRegex(PermissionError, "persistent permissions fault"):
                persistence._rename_record_directory(Path("before"), Path("pending"))
        rename.assert_called_once_with(Path("pending"))
        pause.assert_not_called()

    def test_exhausted_sharing_retries_keep_the_rollback_record(self):
        from quorune import persistence

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "manifest.json").write_text(json.dumps({"game_id": directory.name}), encoding="utf-8")
            checkpoint = directory / "checkpoint.json"
            checkpoint.write_text("previous", encoding="utf-8")
            pending = persistence._SAVE_RECOVERY_DIRECTORY
            real_rename = Path.rename

            def rename(source, target):
                if source.name == pending:
                    locked = PermissionError("The recovery directory is still open")
                    locked.winerror = 32
                    raise locked
                return real_rename(source, target)

            with mock.patch.object(Path, "rename", rename), mock.patch.object(persistence, "sleep") as pause:
                with self.assertRaisesRegex(PermissionError, "still open"):
                    with persistence._record_save_transaction(directory):
                        replacement = directory / "checkpoint.new"
                        replacement.write_text("updated", encoding="utf-8")
                        replacement.replace(checkpoint)
                self.assertEqual(4, pause.call_count)
            self.assertTrue((directory / pending).is_dir())
            persistence._restore_interrupted_record(directory)
            self.assertEqual("previous", checkpoint.read_text(encoding="utf-8"))
            self.assertFalse((directory / pending).exists())

    def test_owned_append_restores_committed_bytes_after_failed_save(self):
        from quorune.persistence import _record_save_transaction

        writer = VerifiedJournalWriter()
        rows = [{"sequence": number} for number in range(128)]
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            journal = directory / "commands.jsonl"
            (directory / "manifest.json").write_text(json.dumps({"game_id": directory.name}), encoding="utf-8")
            (directory / "checkpoint.json").write_text("{}", encoding="utf-8")
            writer.write(journal, rows)
            committed = journal.read_bytes()
            rows.append({"sequence": 128, "name": "café"})

            with mock.patch.object(writer, "_copy_prefix", wraps=writer._copy_prefix) as copy:
                with self.assertRaisesRegex(OSError, "failed after appending"):
                    with _record_save_transaction(directory):
                        writer.write(journal, rows)
                        self.assertTrue(journal.read_bytes().startswith(committed))
                        self.assertGreater(journal.stat().st_size, len(committed))
                        raise OSError("failed after appending")
                copy.assert_not_called()
            self.assertEqual(committed, journal.read_bytes())

            with _record_save_transaction(directory):
                writer.write(journal, rows)
            canonical = directory / "expected.jsonl"
            _atomic_jsonl(canonical, rows)
            self.assertEqual(canonical.read_bytes(), journal.read_bytes())

    def test_finalized_opportunity_prefix_checks_only_new_rows(self):
        from quorune.sealed_journal import OpportunityJournal, SealedJournalRow

        writer = VerifiedJournalWriter()
        rows = OpportunityJournal({"sequence": number} for number in range(128))
        with tempfile.TemporaryDirectory() as tmp:
            journal = Path(tmp) / "opportunities.jsonl"
            writer.write(journal, rows)
            rows.append({"sequence": 128})
            original = SealedJournalRow.canonical_bytes
            encoded = []

            def observe(row):
                encoded.append(row["sequence"])
                return original(row)

            with mock.patch.object(SealedJournalRow, "canonical_bytes", observe):
                writer.write(journal, rows)
            self.assertEqual([128], encoded)
            self.assertEqual(list(rows), [json.loads(line) for line in journal.read_bytes().splitlines()])

    def test_finalized_command_tail_rewrite_invalidates_the_saved_prefix(self):
        from quorune.sealed_journal import SealedJournal, SealedJournalRow

        writer = VerifiedJournalWriter()
        rows = SealedJournal({"sequence": number} for number in range(128))
        with tempfile.TemporaryDirectory() as tmp:
            journal = Path(tmp) / "commands.jsonl"
            writer.write(journal, rows)
            rows.append({"sequence": 128})
            rows[-1] = {**rows[-1], "client_receipt": {"ok": True}}
            original = SealedJournalRow.canonical_bytes
            encoded = []

            def observe(row):
                encoded.append(row["sequence"])
                return original(row)

            with mock.patch.object(SealedJournalRow, "canonical_bytes", observe):
                writer.write(journal, rows)
            self.assertEqual([128], encoded)
            rows[127:] = [{"sequence": 127, "compacted": True}]
            writer.write(journal, rows)
            self.assertEqual(list(rows), [json.loads(line) for line in journal.read_bytes().splitlines()])
            del rows[120:]
            writer.write(journal, rows)
            self.assertEqual(list(rows), [json.loads(line) for line in journal.read_bytes().splitlines()])

    def test_finalized_events_reuse_the_filtered_projection_until_trace_changes(self):
        from quorune.model import Event, EventJournal
        from quorune.record import _event_for_record, event_for_trace
        from quorune.sealed_journal import SealedJournal, SealedJournalRow

        def event(number, code="effect.damage"):
            return Event(number, 1, 1, "A", "main", "main", "A", code, "Event")

        events = EventJournal(event(number) for number in range(1, 129))
        writer = VerifiedJournalWriter()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.jsonl"
            standard = mock.Mock(side_effect=lambda row: _event_for_record(row, "standard"))
            writer.write_events(path, events, "standard", standard)
            standard.reset_mock()
            events.append(event(129, "decision.response"))
            latest = event(130)
            latest.details["order"] = ("first", "second")
            events.append(latest)
            self.assertTrue(events.shareable)
            projected = _event_for_record(events[-1], "standard")
            self.assertIs(type(projected), SealedJournalRow)
            self.assertIs(projected["details"], events[-1].details)
            self.assertEqual(event_for_trace(latest, "standard"), projected)
            self.assertIs(type(_event_for_record(latest, "standard")), dict)
            with mock.patch.object(SealedJournal, "_seal_entry", wraps=SealedJournal._seal_entry) as seal:
                writer.write_events(path, events, "standard", standard)
            seal.assert_not_called()
            self.assertEqual([129, 130], [call.args[0].event_id for call in standard.call_args_list])
            self.assertEqual(129, len(path.read_bytes().splitlines()))
            debug = mock.Mock(side_effect=lambda row: _event_for_record(row, "debug"))
            writer.write_events(path, events, "debug", debug)
            self.assertEqual(130, debug.call_count)
            self.assertEqual(130, len(path.read_bytes().splitlines()))


class RecordTelemetryTests(unittest.TestCase):
    def test_sealed_prefix_accumulates_retries_and_rebuilds_after_a_rewrite(self):
        from quorune.record import derive_codex_arena_metadata
        from quorune.record_telemetry import RecordTelemetry, _Decisions
        from quorune.sealed_journal import SealedJournal

        first = {
            "role": "pilot", "principal": "pilot:A", "decision_id": "D1",
            "provider_invoked": True, "accepted": False, "thread_id": "thread",
            "provider": "codex_subagent", "invoked_at": "2026-12-01T10:03:00Z",
        }
        decisions = SealedJournal([first])
        commands = SealedJournal()
        cache = RecordTelemetry()
        cache.update(decisions, commands)
        decisions.append({**first, "accepted": True, "plan": ["one", "two"],
                          "invoked_at": "2026-12-01T10:01:00Z"})
        commands.append({"execution": "planned_automatic"})
        observed = []
        add = _Decisions.add

        def observe(stats, row):
            observed.append(row)
            add(stats, row)

        with mock.patch.object(_Decisions, "add", observe):
            cache.update(decisions, commands)
        self.assertEqual([decisions[-1]], observed)
        summary = derive_codex_arena_metadata(decisions, commands, ["A"], _telemetry=cache)
        self.assertEqual(1, summary["telemetry"]["retry_provider_calls"])
        self.assertEqual(1, summary["telemetry"]["ordered_plans_submitted"])
        self.assertEqual(1, summary["telemetry"]["automatic_decisions"])
        self.assertEqual(1, cache.rejected_attempts(decisions, "D1", "pilot:A"))
        self.assertEqual("2026-12-01T10:01:00Z", summary["threads"][0]["first_provider_call_at"])
        decisions[0] = {**first, "decision_id": "D2"}
        del commands[:]
        cache.update(decisions, commands)
        rewritten = derive_codex_arena_metadata(decisions, commands, ["A"], _telemetry=cache)
        self.assertEqual(0, rewritten["telemetry"]["retry_provider_calls"])
        self.assertEqual(0, rewritten["telemetry"]["automatic_decisions"])
        self.assertEqual(0, cache.rejected_attempts(decisions, "D1", "pilot:A"))
        self.assertEqual(1, cache.rejected_attempts(decisions, "D2", "pilot:A"))
        self.assertTrue(rewritten["persistent_threads_reused"])
        self.assertEqual(derive_codex_arena_metadata(list(decisions), list(commands), ["A"]), rewritten)


class SqliteReceiptBatchTests(unittest.TestCase):
    def test_batch_recovery_keeps_principals_distinct_and_rolls_back_conflicts(self):
        from quorune.service import CommandReceipt, IdempotencyRecord

        game_id = "saved-playtest"
        receipt = CommandReceipt(True, "ok", "accepted", game_id, "move", None, 5, True)
        original = IdempotencyRecord("original", receipt)
        other = IdempotencyRecord("other", receipt)
        with tempfile.TemporaryDirectory() as temporary:
            repository = SqliteIdempotencyRepository(Path(temporary) / "server.sqlite3")
            repository.put_many(game_id, (
                ("pilot:A", "move", original), ("pilot:B", "move", other),
            ))
            repository.put_many(game_id, (("pilot:A", "move", original),))
            with self.assertRaisesRegex(RuntimeError, "changed after commit"):
                repository.put_many(game_id, (
                    ("pilot:C", "move", original), ("pilot:A", "move", other),
                ))
            self.assertIsNone(repository.get(game_id, "pilot:C", "move"))
            self.assertEqual(original, repository.get(game_id, "pilot:A", "move"))
            self.assertEqual(other, repository.get(game_id, "pilot:B", "move"))


class ServerPersistenceTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls._prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        teardown_prepared_rules_cls(cls)

    def make_session(self, seed: int):
        return make_session(
            self.db, self.mishra, self.zimone, seed=seed,
            prepared_rules_by_players=self._prepared_rules_by_players,
        )

    @staticmethod
    def envelope(session, *, command_id: str = "persist-1"):
        capability = session.engine.permissions.capability_for("pilot:A")
        decision = session.state.pending_decision
        return CommandEnvelope(
            protocol_version=PROTOCOL_VERSION,
            game_id=session.state.game_id,
            command_id=command_id,
            decision_id=decision.decision_id,
            action_id="keep",
            capability=capability.token,
            expected_view_revision=session.state.revision,
            choices={},
        )

    async def test_actor_persists_before_ack_and_restores_pending_game(self):
        session = self.make_session(33001)
        envelope = self.envelope(session)
        with tempfile.TemporaryDirectory() as tmp:
            persistence = DirectoryGamePersistence(Path(tmp) / "games")
            service = GameService(session)
            persistence.save(service)
            record_dir = persistence.game_directory(session.state.game_id)
            semantics_path = record_dir / "semantics.json"
            semantics_bytes = semantics_path.read_bytes()
            write_bytes = Path.write_bytes

            def require_snapshot_reuse(path, data):
                self.assertNotEqual(semantics_path.with_suffix(".json.tmp"), path)
                return write_bytes(path, data)

            manager = GameManager()
            actor = await manager.add(service, persistence=persistence)
            with mock.patch.object(Path, "write_bytes", require_snapshot_reuse), mock.patch(
                "quorune.session.record_semantics_provenance",
                side_effect=AssertionError("An unchanged saved snapshot already attested its provenance"),
            ):
                receipt = await actor.command("pilot:A", envelope)
            self.assertTrue(receipt.ok)
            self.assertTrue(persistence.exists(session.state.game_id))
            self.assertEqual(semantics_bytes, semantics_path.read_bytes())
            self.assertEqual(
                1,
                len(
                    (record_dir / "commands.jsonl")
                    .read_text(encoding="utf-8")
                    .splitlines()
                ),
            )
            self.assertFalse((record_dir / "review.json").exists())
            self.assertFalse((record_dir / "review.md").exists())
            await manager.close()

            restored = persistence.load(self.db, session.state.game_id)
            self.assertEqual(1, len(restored.session.commands))
            self.assertEqual(
                "persist-1",
                restored.session.commands[0]["client_command_id"],
            )
            self.assertEqual(
                ["pilot:B"], restored.session.pending_principals()
            )
            replayed = scenario.accepted_action_without_message(self, restored.command, envelope, principal="pilot:A")
            self.assertTrue(replayed.replayed)
            self.assertEqual(1, len(restored.session.commands))

    def test_verified_recovery_reuses_runtime_trust_on_the_first_save(self):
        from quorune.record import authoritative_state_hash, replay_record
        from quorune.record_trust import RecordRulesMismatch, runtime_trust_provenance

        session = self.make_session(33016)
        with tempfile.TemporaryDirectory() as tmp:
            original = DirectoryGamePersistence(tmp)
            original.save(GameService(session))
            game_id = session.state.game_id
            directory = original.game_directory(game_id)
            manifest_path = directory / "manifest.json"
            initial_manifest = manifest_path.read_bytes()
            runtime = json.loads(initial_manifest)["runtime_trust"]
            initial_hash = authoritative_state_hash(session.state)

            fresh = DirectoryGamePersistence(tmp)
            with (
                mock.patch("quorune.record_trust.runtime_trust_provenance", wraps=runtime_trust_provenance) as validate,
                mock.patch(
                    "quorune.session.runtime_trust_provenance", create=True,
                    side_effect=AssertionError("Restore already validated this runtime trust"),
                ) as redundant,
                mock.patch(
                    "quorune.persistence.runtime_trust_provenance",
                    side_effect=AssertionError("Recovery already validated this runtime trust"),
                ),
            ):
                restored = fresh.load(self.db, game_id, verify_rules=True)
                validate.assert_called_once()
                redundant.assert_not_called()
                self.assertEqual(initial_hash, authoritative_state_hash(restored.session.state))
                self.assertEqual(initial_manifest, manifest_path.read_bytes())
                self.assertEqual(runtime, restored.session._verified_runtime_trust)
                self.assertIsNot(restored.session._verified_runtime_trust, fresh._runtime_trust)
                command = self.envelope(restored.session, command_id="verified-recovery-keep")
                receipt = scenario.accepted_action(self, restored.command, command, principal="pilot:A")
                fresh.save(restored)
            self.assertEqual(runtime, json.loads(manifest_path.read_bytes())["runtime_trust"])
            replay = replay_record(directory, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(1, replay["commands"])
            self.assertEqual(authoritative_state_hash(restored.session.state), replay["final_state_hash"])

            saved = manifest_path.read_bytes()
            mismatched = json.loads(saved)
            mismatched["runtime_trust"]["capability_registry_fingerprint"] = "0" * 64
            manifest_path.write_text(json.dumps(mismatched), encoding="utf-8")
            with self.assertRaisesRegex(RecordRulesMismatch, "Runtime trust provenance mismatch"):
                DirectoryGamePersistence(tmp).load(self.db, game_id, verify_rules=True)
            manifest_path.write_bytes(saved)

            for verify_rules in (False, True):
                with self.subTest(legacy_manifest=verify_rules):
                    if verify_rules:
                        manifest = json.loads(manifest_path.read_bytes())
                        manifest.pop("runtime_trust")
                        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
                    fresh = DirectoryGamePersistence(tmp)
                    with mock.patch("quorune.persistence.runtime_trust_provenance",
                                    wraps=runtime_trust_provenance) as derive:
                        restored = fresh.load(self.db, game_id, verify_rules=verify_rules)
                        derive.assert_not_called()
                        if verify_rules:
                            self.assertIsNone(restored.session._verified_runtime_trust)
                            self.assertNotIn("runtime_trust", json.loads(manifest_path.read_bytes()))
                        fresh.save(restored)
                        derive.assert_called_once()
                    self.assertEqual(runtime, json.loads(manifest_path.read_bytes())["runtime_trust"])

    async def test_semantic_snapshot_rechecks_nested_content_and_restored_file(self):
        from quorune.record_checkpoint import VerifiedJournalWriter

        session = self.make_session(33009)
        card = session.engine.semantics.card_programs()[0]
        card.provenance["save_probe"] = {"note": "original", "source": "test"}
        with tempfile.TemporaryDirectory() as tmp:
            persistence = DirectoryGamePersistence(tmp)
            service = GameService(session)
            persistence.save(service)
            directory = persistence.game_directory(session.state.game_id)
            snapshot = directory / "semantics.json"
            original = snapshot.read_bytes()
            original_manifest = (directory / "manifest.json").read_bytes()

            card.provenance["save_probe"]["note"] = "updated in place"
            write_journal = VerifiedJournalWriter.write

            def fail_after_snapshot(writer, path, rows):
                if path.name == "commands.jsonl":
                    self.assertNotEqual(original, snapshot.read_bytes())
                    raise OSError("Interrupted after writing the new semantic snapshot")
                return write_journal(writer, path, rows)

            with mock.patch.object(VerifiedJournalWriter, "write", fail_after_snapshot):
                with self.assertRaisesRegex(OSError, "Interrupted after writing"):
                    persistence.save(service)
            self.assertEqual(original, snapshot.read_bytes())
            self.assertEqual(original_manifest, (directory / "manifest.json").read_bytes())

            persistence.save(service)
            committed = snapshot.read_bytes()
            raw_program = json.loads(committed)["card_programs"][card.oracle_id]
            self.assertEqual("updated in place", raw_program["provenance"]["save_probe"]["note"])
            manifest = json.loads((directory / "manifest.json").read_bytes())
            self.assertEqual(raw_program["fingerprint"], manifest["card_programs"]["fingerprints"][card.oracle_id])

            snapshot.unlink()
            persistence.save(service)
            self.assertEqual(committed, snapshot.read_bytes())

            card.provenance["save_probe"] = {"source": "test", "note": "updated in place"}
            persistence.save(service)
            saved = json.loads(snapshot.read_bytes())["card_programs"][card.oracle_id]["provenance"]
            self.assertEqual(["source", "note"], list(saved["save_probe"]))

    async def test_normal_terminal_command_acknowledges_before_derived_review(self):
        import asyncio
        from dataclasses import replace
        from threading import Event

        from common import keep_all
        from quorune.runtime import GameActor

        session = make_session(self.db, self.mishra, self.zimone, players=2, seed=33005)
        keep_all(session)
        envelope = replace(self.envelope(session), action_id="concede", choices={"confirm_concede": True})
        started, release = Event(), Event()
        with tempfile.TemporaryDirectory() as tmp:
            persistence = DirectoryGamePersistence(Path(tmp) / "games")
            service = GameService(session)
            actor = GameActor(service, persistence=persistence)
            finish = persistence.finish_shortcut_review

            def blocked_review(game_service):
                started.set()
                if not release.wait(30):
                    raise TimeoutError("The command acknowledgement was blocked by the review.")
                finish(game_service)

            try:
                with mock.patch.object(persistence, "finish_shortcut_review", blocked_review):
                    receipt = await asyncio.wait_for(actor.command("pilot:A", envelope), timeout=30)
                    self.assertTrue(receipt.ok, receipt.summary)
                    self.assertTrue(await asyncio.to_thread(started.wait, 30))
                    directory = persistence.game_directory(session.state.game_id)
                    manifest = json.loads((directory / "manifest.json").read_bytes())
                    self.assertEqual("complete", manifest["status"])
                    self.assertFalse((directory / "review.json").exists())
                    self.assertEqual((session.state.game_id,), persistence.pending_terminal_review_game_ids())
                    release.set()
                    await actor.close()
                    self.assertTrue((directory / "review.json").exists())
                    self.assertEqual((), persistence.pending_terminal_review_game_ids())
            finally:
                release.set()
                await actor.close()

    async def test_live_save_defers_review_until_terminal_state(self):
        session = self.make_session(33004)
        with tempfile.TemporaryDirectory() as tmp:
            persistence = DirectoryGamePersistence(Path(tmp) / "games")
            service = GameService(session)
            live_timing = persistence.save(service)
            record_dir = persistence.game_directory(session.state.game_id)
            audit = record_dir / "hidden-information-audit.json"

            self.assertTrue((record_dir / "manifest.json").exists())
            self.assertFalse((record_dir / "review.json").exists())
            self.assertFalse((record_dir / "review.md").exists())
            self.assertFalse(audit.exists())
            self.assertGreaterEqual(
                live_timing["authoritative_seconds"], 0.0
            )
            self.assertGreaterEqual(
                live_timing["derived_review_seconds"], 0.0
            )

            session.pause(
                {
                    "kind": "administrative_stop",
                    "label": "Focused persistence test",
                }
            )
            paused_timing = persistence.save(service)
            self.assertTrue((record_dir / "review.json").exists())
            self.assertTrue((record_dir / "review.md").exists())
            self.assertTrue(audit.exists())
            self.assertGreaterEqual(
                paused_timing["derived_review_seconds"], 0.0
            )

            session.resume()
            persistence.save(service)
            self.assertFalse((record_dir / "review.json").exists())
            self.assertFalse((record_dir / "review.md").exists())
            self.assertFalse(audit.exists())

            session.state.game_over = True
            session.state.winner = "A"
            session.record_status = "complete"
            persistence.save(service)

            self.assertTrue((record_dir / "review.json").exists())
            self.assertTrue((record_dir / "review.md").exists())
            self.assertTrue(audit.exists())

    async def test_new_persistence_restores_a_pending_save_after_interruption(self):
        from quorune import persistence as storage

        session = self.make_session(33008)
        with tempfile.TemporaryDirectory() as tmp:
            persistence = DirectoryGamePersistence(Path(tmp) / "games")
            service = GameService(session)
            persistence.save(service)
            game_id = session.state.game_id
            directory = persistence.game_directory(game_id)
            before = {path.name: path.read_bytes() for path in directory.iterdir() if path.is_file()}
            session.pause({"kind": "administrative_stop", "label": "Interrupted save"})
            write_text = Path.write_text
            restore_interrupted_record = storage._restore_interrupted_record

            def tear_during_pilot_metadata(path, data, *args, **kwargs):
                if path == directory / "cursors.json":
                    self.assertNotEqual(before["manifest.json"], (directory / "manifest.json").read_bytes())
                    write_text(path, "{", encoding="utf-8")
                    raise OSError("Interrupted pilot metadata write")
                return write_text(path, data, *args, **kwargs)

            def interrupt_before_rollback(path):
                if (path / storage._SAVE_RECOVERY_DIRECTORY).is_dir():
                    raise OSError("Process stopped before rollback could finish")
                return restore_interrupted_record(path)

            with mock.patch.object(Path, "write_text", tear_during_pilot_metadata), mock.patch.object(
                storage, "_restore_interrupted_record", side_effect=interrupt_before_rollback,
            ), self.assertRaisesRegex(OSError, "Interrupted pilot metadata write") as error:
                persistence.save(service)
            self.assertIn("Record rollback deferred: OSError", error.exception.__notes__)
            self.assertTrue((directory / storage._SAVE_RECOVERY_DIRECTORY).is_dir())

            recovered = DirectoryGamePersistence(persistence.root).load(self.db, game_id)
            self.assertIn(recovered.session.record_status, {"created", "in_progress"})
            self.assertEqual(before, {path.name: path.read_bytes() for path in directory.iterdir() if path.is_file()})
            self.assertFalse((directory / storage._SAVE_RECOVERY_DIRECTORY).exists())

    async def test_prior_manifest_projection_rechecks_bytes_restored_after_a_late_save_failure(self):
        from quorune import record

        session = self.make_session(33010)
        with tempfile.TemporaryDirectory() as temporary:
            persistence = DirectoryGamePersistence(Path(temporary) / "games")
            service = GameService(session)
            persistence.save(service)
            persistence.save(service)
            directory = persistence.game_directory(session.state.game_id)
            manifest = directory / "manifest.json"
            if session._prior_manifest_snapshot._attested is None:
                self.skipTest("stock native manifest attestation is unavailable")
            with mock.patch.object(record, "_decode_prior_manifest", wraps=record._decode_prior_manifest) as decode:
                persistence.save(service)
            decode.assert_not_called()

            committed = {file.name: file.read_bytes() for file in directory.iterdir() if file.is_file()}
            session.pause({"kind": "administrative_stop", "label": "Projection rollback witness"})
            write_text = Path.write_text

            def fail_after_manifest(path, content, *args, **kwargs):
                if path == directory / "cursors.json":
                    self.assertNotEqual(committed[manifest.name], manifest.read_bytes())
                    raise OSError("Interrupted after attesting the new manifest")
                return write_text(path, content, *args, **kwargs)

            with mock.patch.object(Path, "write_text", fail_after_manifest), self.assertRaisesRegex(
                OSError, "Interrupted after attesting",
            ):
                persistence.save(service)
            self.assertEqual(committed, {file.name: file.read_bytes() for file in directory.iterdir() if file.is_file()})

            session.resume()
            with mock.patch.object(record, "_decode_prior_manifest", wraps=record._decode_prior_manifest) as decode:
                persistence.save(service)
            decode.assert_called_once_with(manifest, committed[manifest.name])
            with mock.patch.object(record, "_decode_prior_manifest", wraps=record._decode_prior_manifest) as decode:
                persistence.save(service)
            decode.assert_not_called()

    async def test_incomplete_recovery_backup_leaves_current_record_alone(self):
        from quorune import persistence as storage

        with tempfile.TemporaryDirectory() as tmp:
            persistence = DirectoryGamePersistence(tmp)
            game_id = "incomplete-record-backup"
            directory = persistence.game_directory(game_id)
            (directory / storage._SAVE_RECOVERY_DIRECTORY).mkdir(parents=True)
            checkpoint = directory / "checkpoint.json"
            checkpoint.write_text("original checkpoint", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "backup is incomplete"):
                persistence.recover_interrupted_save(game_id)
            self.assertEqual("original checkpoint", checkpoint.read_text(encoding="utf-8"))

    async def test_interrupted_review_replace_preserves_prior_review(self):
        session = self.make_session(33005)
        session.pause(
            {
                "kind": "administrative_stop",
                "label": "Atomic review interruption test",
            }
        )
        with tempfile.TemporaryDirectory() as tmp:
            persistence = DirectoryGamePersistence(Path(tmp) / "games")
            service = GameService(session)
            persistence.save(service)
            record_dir = persistence.game_directory(session.state.game_id)
            review_path = record_dir / "review.json"
            previous = review_path.read_bytes()
            json.loads(previous)

            from quorune import review_artifacts as report_module

            real_replace = report_module.os.replace

            def fail_review_replace(source, target):
                if Path(target).name == "review.json":
                    raise OSError("injected review replace interruption")
                return real_replace(source, target)

            with mock.patch.object(
                report_module.os, "replace", side_effect=fail_review_replace
            ):
                with self.assertRaisesRegex(
                    OSError, "injected review replace interruption"
                ):
                    write_review_artifacts(
                        record_dir,
                        session.engine,
                        decisions=session.decisions,
                        manifest=json.loads(
                            (record_dir / "manifest.json").read_text(
                                encoding="utf-8"
                            )
                        ),
                    )

            self.assertEqual(previous, review_path.read_bytes())
            json.loads(review_path.read_text(encoding="utf-8"))
            restored = persistence.load(self.db, session.state.game_id)
            self.assertEqual(session.state.revision, restored.session.state.revision)

    async def test_concurrent_review_writers_leave_complete_artifacts(self):
        session = self.make_session(33006)
        session.pause(
            {
                "kind": "administrative_stop",
                "label": "Concurrent review writer test",
            }
        )
        with tempfile.TemporaryDirectory() as tmp:
            persistence = DirectoryGamePersistence(Path(tmp) / "games")
            service = GameService(session)
            persistence.save(service)
            record_dir = persistence.game_directory(session.state.game_id)
            manifest = json.loads(
                (record_dir / "manifest.json").read_text(encoding="utf-8")
            )

            def write_review():
                return write_review_artifacts(
                    record_dir,
                    session.engine,
                    decisions=session.decisions,
                    manifest=manifest,
                )

            with ThreadPoolExecutor(max_workers=4) as executor:
                results = list(executor.map(lambda _: write_review(), range(8)))

            self.assertEqual(8, len(results))
            json.loads(
                (record_dir / "manifest.json").read_text(encoding="utf-8")
            )
            json.loads(
                (record_dir / "review.json").read_text(encoding="utf-8")
            )
            self.assertTrue(
                (record_dir / "review.md").read_text(encoding="utf-8")
            )
            self.assertEqual([], list(record_dir.glob(".*.tmp")))
            restored = persistence.load(self.db, session.state.game_id)
            self.assertEqual(session.state.revision, restored.session.state.revision)

    async def test_review_size_fixed_point_derives_semantics_once(self):
        session = self.make_session(33007)
        session.pause(
            {
                "kind": "administrative_stop",
                "label": "Single semantic derivation test",
            }
        )
        with tempfile.TemporaryDirectory() as tmp:
            persistence = DirectoryGamePersistence(Path(tmp) / "games")
            service = GameService(session)
            record_dir = persistence.game_directory(session.state.game_id)

            from quorune import report as report_module

            with mock.patch.object(
                report_module,
                "derive_review",
                wraps=report_module.derive_review,
            ) as derive:
                persistence.save(service)

            self.assertEqual(1, derive.call_count)
            review = json.loads(
                (record_dir / "review.json").read_text(encoding="utf-8")
            )
            sizes = review["size_comparison"]
            self.assertEqual(
                (record_dir / "review.json").stat().st_size
                + (record_dir / "review.md").stat().st_size,
                sizes["review_artifact_bytes"],
            )
            self.assertEqual(
                sum(
                    path.stat().st_size
                    for path in record_dir.iterdir()
                    if path.is_file()
                ),
                sizes["complete_record_bytes"],
            )

    async def test_sqlite_idempotency_survives_service_restart_without_token(self):
        session = self.make_session(33002)
        envelope = self.envelope(session, command_id="durable-1")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            database = root / "server.sqlite3"
            repository = SqliteIdempotencyRepository(database)
            service = GameService(session, idempotency=repository)
            receipt = scenario.accepted_action_without_message(self, service.command, envelope, principal="pilot:A")
            self.assertNotIn(envelope.capability.encode("utf-8"), database.read_bytes())

            persistence = DirectoryGamePersistence(root / "games")
            persistence.save(service)
            restarted = persistence.load(
                self.db,
                session.state.game_id,
                idempotency=SqliteIdempotencyRepository(database),
            )
            duplicate = restarted.command(envelope, principal="pilot:A")
            self.assertTrue(duplicate.ok)
            self.assertTrue(duplicate.replayed)

    async def test_persisted_checkpoint_contains_no_raw_capability(self):
        session = self.make_session(33003)
        envelope = self.envelope(session)
        token = envelope.capability
        with tempfile.TemporaryDirectory() as tmp:
            persistence = DirectoryGamePersistence(tmp)
            service = GameService(session)
            self.assertTrue(
                service.command(envelope, principal="pilot:A").ok
            )
            persistence.save(service)
            record_dir = persistence.game_directory(session.state.game_id)
            for name in (
                "checkpoint.json",
                "commands.jsonl",
                "manifest.json",
            ):
                self.assertNotIn(
                    token,
                    (record_dir / name).read_text(encoding="utf-8"),
                    name,
                )

    async def test_game_directory_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            persistence = DirectoryGamePersistence(tmp)
            with self.assertRaisesRegex(ValueError, "Invalid game id"):
                persistence.game_directory("../checkpoint")
            with self.assertRaisesRegex(ValueError, "Invalid game id"):
                persistence.game_directory("C:/outside")


if __name__ == "__main__":
    unittest.main()
