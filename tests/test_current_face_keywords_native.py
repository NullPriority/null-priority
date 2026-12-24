"""Python <-> Rust parity tests for current_printed_face_keywords."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import unittest

from quorune.rules import current_face_keywords as cfk


@dataclass(frozen=True)
class _FakeProgram:
    oracle_id: str
    provenance: dict[str, Any]
    coverage: tuple[str, ...] = ()
    trusted: bool = True
    matches_face: bool = True


class _FakeSemantics:
    def __init__(self, programs: dict[str, tuple[_FakeProgram, ...]]):
        self._programs = programs

    def programs_for_oracle(self, oracle_id: str):
        return self._programs.get(oracle_id, ())


class _FakeHost:
    def __init__(self, programs: dict[str, tuple[_FakeProgram, ...]]):
        self.semantics = _FakeSemantics(programs)

    def semantic_program_is_current_trusted(self, program: _FakeProgram) -> bool:
        return program.trusted


@dataclass
class _FakeCard:
    zone: str = "battlefield"
    is_token: bool = False
    object_kind: str = "card"
    active_face: str | None = None
    annotations: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class _FakeRecord:
    oracle_id: str
    layout: str = "normal"
    faces: tuple[dict[str, Any], ...] = ()


def _match_face(record, program, card, *, prospective_name=None) -> bool:
    return bool(program.matches_face)


def _flash_auth(conditional: bool, printed: bool):
    def _check(host, card):
        return (conditional, printed)
    return _check


class CurrentFaceKeywordsNativeParityTests(unittest.TestCase):
    def test_native_binding_loaded(self):
        self.assertIsNotNone(cfk._NATIVE_TABLES)

    def _assert_parity(self, host, card, record, base, *, flash=(False, False)):
        flash_fn = _flash_auth(*flash)
        orig_match = cfk.program_matches_face
        orig_flash = cfk._conditional_flash_authorship
        try:
            cfk.program_matches_face = _match_face
            cfk._conditional_flash_authorship = flash_fn
            expected = cfk._current_printed_face_keywords_python(host, card, record, base)
            actual = cfk._NATIVE_TABLES.resolve(host, card, record, base, _match_face, flash_fn)
        finally:
            cfk.program_matches_face = orig_match
            cfk._conditional_flash_authorship = orig_flash
        self.assertEqual(actual, expected)
        return actual

    def test_early_returns_and_guards(self):
        host = _FakeHost({})
        rec = _FakeRecord("oid-1", layout="transform", faces=({"name": "Front"}, {"name": "Back"}))
        base = {"name": "Front", "keywords": ["Flying", "Flash"]}
        self.assertEqual(
            self._assert_parity(host, _FakeCard(annotations={"copy_overrides": {}}), rec, base),
            ["Flying", "Flash"],
        )
        self.assertEqual(
            self._assert_parity(host, _FakeCard(is_token=True), rec, base),
            ["Flying", "Flash"],
        )
        self.assertEqual(
            self._assert_parity(host, _FakeCard(object_kind="card_copy"), rec, base),
            ["Flying", "Flash"],
        )
        self.assertEqual(
            self._assert_parity(host, _FakeCard(object_kind="spell_copy"), rec, base),
            ["Flying", "Flash"],
        )
        self.assertEqual(
            self._assert_parity(host, _FakeCard(), None, base),
            ["Flying", "Flash"],
        )
        self.assertEqual(
            self._assert_parity(host, _FakeCard(zone="library"), rec, base),
            ["Flying", "Flash"],
        )
        # Missing keywords key
        self.assertEqual(self._assert_parity(host, _FakeCard(is_token=True), rec, {"name": "Front"}), [])

    def test_dfc_face_filtering_and_canonical_addition(self):
        rec = _FakeRecord("oid-dfc", layout="transform", faces=({"name": "Front"}, {"name": "Back"}))
        host = _FakeHost({
            "oid-dfc": (
                _FakeProgram(
                    "oid-dfc",
                    {"template_id": "printed-keyword-list-v1"},
                    coverage=("Flying", "Vigilance", "protection", "unknown_custom"),
                    trusted=True,
                    matches_face=True,
                ),
                _FakeProgram(
                    "oid-dfc",
                    {"template_id": "printed-keyword-list-v1"},
                    coverage=("Trample",),
                    trusted=True,
                    matches_face=False,
                ),
                _FakeProgram(
                    "oid-dfc",
                    {"template_id": "printed-keyword-list-v1"},
                    coverage=("Haste",),
                    trusted=False,
                    matches_face=True,
                ),
                _FakeProgram(
                    "oid-dfc",
                    {"template_id": "daybound-static-v1"},
                    trusted=True,
                    matches_face=True,
                ),
            )
        })
        base = {"name": "Front", "keywords": ["flying", "Trample", "Daybound", "Nightbound", "Cascade", "Protection"]}
        # In graveyard matching front face
        result = self._assert_parity(host, _FakeCard(zone="graveyard"), rec, base)
        self.assertEqual(result, ["flying", "Daybound", "Cascade", "Protection", "Vigilance"])
        # On battlefield
        result_bf = self._assert_parity(host, _FakeCard(zone="battlefield"), rec, base)
        self.assertEqual(result_bf, result)
        # In graveyard with non-front name -> returns base unchanged
        self.assertEqual(
            self._assert_parity(host, _FakeCard(zone="graveyard"), rec, {"name": "Back", "keywords": ["Trample"]}),
            ["Trample"],
        )
        # With prospective_cast_face set in library -> filters normally
        self._assert_parity(
            host, _FakeCard(zone="library", annotations={"prospective_cast_face": True}), rec, base,
        )

    def test_qualified_hexproof_landwalk_and_conditional_flash(self):
        rec = _FakeRecord("oid-q", layout="transform", faces=({"name": "Front"}, {"name": "Back"}))
        host = _FakeHost({
            "oid-q": (
                _FakeProgram(
                    "oid-q",
                    {"template_id": "printed-keyword-list-v1"},
                    coverage=("Hexproof from white", "Nonbasic landwalk", "Flash"),
                    trusted=True,
                    matches_face=True,
                ),
            )
        })
        base = {"name": "Front", "keywords": ["Hexproof", "Hexproof from", "Flash"]}
        res_stripped = self._assert_parity(host, _FakeCard(), rec, base, flash=(True, False))
        self.assertEqual(res_stripped, ["Hexproof From White", "Nonbasic Landwalk"])
        res_kept = self._assert_parity(host, _FakeCard(), rec, base, flash=(True, True))
        self.assertEqual(res_kept, ["Flash", "Hexproof From White", "Nonbasic Landwalk"])

    def test_single_face_with_qualified_and_unicode(self):
        rec = _FakeRecord("oid-s", layout="normal", faces=())
        host = _FakeHost({
            "oid-s": (
                _FakeProgram(
                    "oid-s",
                    {"template_id": "printed-keyword-list-v1"},
                    coverage=("Desertwalk", "Hexproof from red"),
                    trusted=True,
                    matches_face=True,
                ),
            )
        })
        base = {"name": "Single", "keywords": ["Hexproof", "Straße", "Flash"]}
        res = self._assert_parity(host, _FakeCard(), rec, base, flash=(True, False))
        self.assertEqual(res, ["Straße", "Desertwalk", "Hexproof From Red"])


if __name__ == "__main__":
    unittest.main()
