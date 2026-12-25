from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.defined_token_faces import (
    DEFINED_TOKEN_ACTIVE_FACE_FIELD,
    DEFINED_TOKEN_FACES_FIELD,
    DEFINED_TOKEN_IDENTITY_FIELD,
    CopiableTokenFace,
    DefinedTransformingToken,
)
from quorune.life_change import (
    LifeChangeError,
    LifeChangeRequest,
    commit_life_change_batch,
    prepare_life_change_batch,
    summarize_life_change_batch,
)
from quorune.life_gain_permission import LifeGainPermissionSnapshot
from quorune.player_result_events import (
    LifeGainEvent,
    PlayerResultEventError,
    dispatch_life_gain_event,
    dispatch_life_gain_records,
    dispatch_prevention_life_gain_event,
)
from quorune.replacement import (
    AddAmount,
    MultiplyAmount,
    ReplacementClass,
    ReplacementEffect,
    SetField,
)
from quorune.token_copy_faces import (
    copied_object_active_face,
    copied_object_annotations,
    copied_object_name,
    copied_object_oracle_id,
    spell_copy_characteristics,
)
from stub_state_support import StubFiveZonePlayer


def _life_gain_replacement(
    effect_id: str,
    operation: AddAmount | MultiplyAmount | SetField,
    *,
    source_id: str | None = None,
) -> ReplacementEffect:
    return ReplacementEffect(
        effect_id=effect_id,
        source_id=source_id or f"source:{effect_id}",
        event_kind="life.change",
        replacement_class=ReplacementClass.OTHER,
        conditions={"direction": {"eq": "gain"}},
        operations=(operation,),
        label=effect_id,
    )


@dataclass
class _StubTurnHistoryEvent:
    kind: str
    target: str
    turn_sequence: int
    target_kind: str = "player"


@dataclass
class _StubTurnHistory:
    first_life_gain_history_version: int = 1
    events: list[_StubTurnHistoryEvent] = field(default_factory=list)


_StubPlayer = StubFiveZonePlayer


@dataclass
class _StubState:
    players: dict[str, _StubPlayer]
    revision: int = 1
    event_sequence: int = 10
    turn_sequence: int = 1
    active_player: str = "A"
    delayed_triggers: tuple = ()
    turn_history: _StubTurnHistory = field(default_factory=_StubTurnHistory)

    def active_seats(self) -> list[str]:
        return [seat for seat, p in self.players.items() if p.in_game]


class _LifeMatrixHost:
    def __init__(self, seats: tuple[str, ...] = ("A", "B", "C", "D")) -> None:
        self.seats = list(seats)
        self.state = _StubState(players={seat: _StubPlayer() for seat in seats})
        self.logs: list[tuple[str | None, str, str, dict]] = []
        self.dispatched: list[tuple[str, dict, dict]] = []

    def apnap_order(self, *, start: str | None = None) -> list[str]:
        return list(self.seats)

    def _log(self, actor, code, summary, details=None, *, importance=1, changed_players=()) -> None:
        self.logs.append((actor, code, summary, dict(details or {})))

    def _record_turn_history(self, kind: str, *, target: str, target_kind: str = "player", **_kwargs) -> None:
        self.state.turn_history.events.append(
            _StubTurnHistoryEvent(
                kind=kind,
                target=target,
                turn_sequence=self.state.turn_sequence,
                target_kind=target_kind,
            )
        )

    def _dispatch_semantic_event(self, event: str, context, **kwargs) -> None:
        self.dispatched.append((event, dict(context), dict(kwargs)))


def _fake_current_turn_history(history, *, turn_sequence: int, kind: str):
    return [e for e in history.events if e.turn_sequence == turn_sequence and e.kind == kind]


class RulesB11w3LifeGainMatrixTests(unittest.TestCase):
    """CR 119.9 & CR 119.10: source-attributed zero-life-gain trigger/replacement suppression."""

    def test_b11w3_cr119_9_positive_life_gain_dispatches_trigger_and_first_gain(self) -> None:
        host = _LifeMatrixHost()
        prepared = prepare_life_change_batch(
            host,
            (
                LifeChangeRequest(
                    event_id="life:gain:pos",
                    player="A",
                    amount=4,
                    source="card:soul_warden",
                    source_controller="A",
                    cause="effect",
                ),
            ),
        )
        commit = commit_life_change_batch(host, prepared, dispatch_events=False)
        with patch("quorune.turn_history.current_turn_history_events", side_effect=_fake_current_turn_history), \
                patch("quorune.player_result_events.enqueue_trigger_batch"):
            events = dispatch_life_gain_records(host, commit.records)

        self.assertEqual(44, host.state.players["A"].life)
        self.assertEqual(1, len(events))
        self.assertEqual("life:gain:pos", events[0].event_id)
        self.assertEqual("card:soul_warden", commit.records[0].source)
        self.assertEqual("A", commit.records[0].source_controller)
        names = [entry[0] for entry in host.dispatched]
        self.assertEqual(["life.gained", "life.first_gain"], names)
        self.assertEqual({"player": "A", "amount": 4}, host.dispatched[0][1])

    def test_b11w3_cr119_9_zero_and_suppressed_gains_emit_no_trigger_and_preserve_first_gain(self) -> None:
        host = _LifeMatrixHost()
        with self.assertRaises(PlayerResultEventError):
            LifeGainEvent(event_id="life:zero", player="A", amount=0)
        with self.assertRaises(PlayerResultEventError):
            LifeGainEvent(event_id="life:neg", player="A", amount=-2)

        # Direct 0-amount request is omitted from records and triggers.
        zero_prepared = prepare_life_change_batch(
            host,
            (LifeChangeRequest(event_id="life:gain:zero", player="A", amount=0, source="card:zero"),),
        )
        zero_commit = commit_life_change_batch(host, zero_prepared, dispatch_events=False)

        # Suppressed-to-0 gain via LifeGainPermissionSnapshot produces a 0-amount record.
        suppressed_prepared = prepare_life_change_batch(
            host,
            (LifeChangeRequest(event_id="life:gain:sup", player="A", amount=5, source="card:erebos_target"),),
            gain_permissions=LifeGainPermissionSnapshot(denied_players=("A",)),
        )
        suppressed_commit = commit_life_change_batch(host, suppressed_prepared, dispatch_events=False)
        self.assertEqual(1, len(suppressed_commit.records))
        self.assertEqual(0, suppressed_commit.records[0].amount)
        self.assertEqual(5, suppressed_commit.records[0].requested_amount)

        # Prevention aftermath with applied_amount=0 must not dispatch.
        zero_prev = SimpleNamespace(
            kind="gain_life",
            applied_amount=0,
            effect_id="prev:1",
            source_id="src:1",
            subject="A",
        )
        with patch("quorune.turn_history.current_turn_history_events", side_effect=_fake_current_turn_history), \
                patch("quorune.player_result_events.enqueue_trigger_batch"):
            self.assertEqual((), dispatch_life_gain_records(host, zero_commit.records))
            self.assertEqual((), dispatch_life_gain_records(host, suppressed_commit.records))
            dispatch_prevention_life_gain_event(
                host,
                zero_prev,
                trigger_batch=[],
                sources=(),
                source_zones={},
            )
            self.assertEqual([], host.dispatched)
            self.assertEqual(40, host.state.players["A"].life)

            # A subsequent real positive gain still triggers BOTH life.gained and life.first_gain.
            real_prepared = prepare_life_change_batch(
                host,
                (LifeChangeRequest(event_id="life:gain:real", player="A", amount=2, source="card:real"),),
            )
            real_commit = commit_life_change_batch(host, real_prepared, dispatch_events=False)
            events = dispatch_life_gain_records(host, real_commit.records)

        self.assertEqual(1, len(events))
        self.assertEqual(["life.gained", "life.first_gain"], [entry[0] for entry in host.dispatched])

    def test_b11w3_cr119_9_mixed_batch_dispatches_only_positive_with_source_attribution(self) -> None:
        host = _LifeMatrixHost()
        prepared = prepare_life_change_batch(
            host,
            (
                LifeChangeRequest(event_id="life:mix:pos", player="A", amount=3, source="card:a", source_controller="A"),
                LifeChangeRequest(event_id="life:mix:zero", player="B", amount=0, source="card:b", source_controller="B"),
                LifeChangeRequest(event_id="life:mix:sup", player="C", amount=6, source="card:c", source_controller="C"),
                LifeChangeRequest(event_id="life:mix:loss", player="D", amount=-2, source="card:d", source_controller="D"),
            ),
            gain_permissions=LifeGainPermissionSnapshot(denied_players=("C",)),
        )
        commit = commit_life_change_batch(host, prepared, dispatch_events=False)
        with patch("quorune.turn_history.current_turn_history_events", side_effect=_fake_current_turn_history), \
                patch("quorune.player_result_events.enqueue_trigger_batch"):
            events = dispatch_life_gain_records(host, commit.records)

        self.assertEqual(("life:mix:pos",), tuple(e.event_id for e in events))
        self.assertEqual(43, host.state.players["A"].life)
        self.assertEqual(40, host.state.players["B"].life)
        self.assertEqual(40, host.state.players["C"].life)
        self.assertEqual(38, host.state.players["D"].life)
        sources_by_id = {rec.event_id: (rec.source, rec.source_controller, rec.amount) for rec in commit.records}
        self.assertEqual(("card:a", "A", 3), sources_by_id["life:mix:pos"])
        self.assertEqual(("card:c", "C", 0), sources_by_id["life:mix:sup"])
        self.assertEqual(("card:d", "D", 2), sources_by_id["life:mix:loss"])
        self.assertNotIn("life:mix:zero", sources_by_id)

    def test_b11w3_cr119_10_positive_life_gain_applies_replacement_with_source_attribution(self) -> None:
        host = _LifeMatrixHost()
        prepared = prepare_life_change_batch(
            host,
            (
                LifeChangeRequest(
                    event_id="life:rep:pos",
                    player="B",
                    amount=3,
                    source="card:fountain",
                    source_controller="B",
                ),
            ),
            effects=(
                _life_gain_replacement("boon-reflection", MultiplyAmount(field="amount", factor=2)),
            ),
        )
        self.assertEqual(6, prepared.records[0].amount)
        self.assertEqual(3, prepared.records[0].requested_amount)
        self.assertEqual("card:fountain", prepared.records[0].source)
        self.assertEqual("B", prepared.records[0].source_controller)
        self.assertEqual(1, len(prepared.journal))
        summary = summarize_life_change_batch(prepared)
        self.assertEqual(3, summary.for_player("B").requested_gain)
        self.assertEqual(6, summary.for_player("B").resolved_gain)

    def test_b11w3_cr119_10_zero_and_suppressed_gains_never_invoke_replacements(self) -> None:
        host = _LifeMatrixHost()
        doubler = _life_gain_replacement("rhox-faithmender", MultiplyAmount(field="amount", factor=2))
        adder = _life_gain_replacement("cleric-class", AddAmount(field="amount", amount=1))

        # 0-amount request must not enter replacement pipeline (journal stays empty).
        zero_prepared = prepare_life_change_batch(
            host,
            (LifeChangeRequest(event_id="life:rep:zero", player="A", amount=0, source="card:zero"),),
            effects=(doubler, adder),
        )
        self.assertEqual((), zero_prepared.events)
        self.assertEqual((), zero_prepared.journal)
        self.assertEqual((), zero_prepared.records)
        with self.assertRaisesRegex(LifeChangeError, "without a life change"):
            prepare_life_change_batch(
                host,
                (LifeChangeRequest(event_id="life:rep:zero", player="A", amount=0, source="card:zero"),),
                effects=(doubler, adder),
                selections=("cleric-class",),
            )

        # Permission-suppressed gain must NOT invoke additive or multiplicative replacements.
        suppressed_prepared = prepare_life_change_batch(
            host,
            (LifeChangeRequest(event_id="life:rep:sup", player="A", amount=4, source="card:blocked"),),
            effects=(doubler, adder),
            gain_permissions=LifeGainPermissionSnapshot(denied_players=("A",)),
        )
        self.assertIsNone(suppressed_prepared.pending)
        self.assertEqual((), suppressed_prepared.journal)
        self.assertEqual(1, len(suppressed_prepared.records))
        self.assertEqual(0, suppressed_prepared.records[0].amount)
        self.assertEqual(4, suppressed_prepared.records[0].requested_amount)

    def test_b11w3_cr119_10_mixed_batch_and_reduction_to_zero_interaction(self) -> None:
        host = _LifeMatrixHost()
        adder = _life_gain_replacement("angel-bonus", AddAmount(field="amount", amount=1))
        mixed = prepare_life_change_batch(
            host,
            (
                LifeChangeRequest(event_id="life:int:a", player="A", amount=2, source="card:a", source_controller="A"),
                LifeChangeRequest(event_id="life:int:b", player="B", amount=0, source="card:b", source_controller="B"),
                LifeChangeRequest(event_id="life:int:c", player="C", amount=5, source="card:c", source_controller="C"),
            ),
            effects=(adder,),
            gain_permissions=LifeGainPermissionSnapshot(denied_players=("C",)),
        )
        by_id = {r.event_id: r for r in mixed.records}
        self.assertEqual(3, by_id["life:int:a"].amount)
        self.assertEqual(0, by_id["life:int:c"].amount)
        self.assertNotIn("life:int:b", by_id)
        self.assertEqual(("life:int:a",), tuple(sel.event_id for sel in mixed.journal))

        # Replacement reducing a positive gain to 0 suppresses life.gained triggers (CR 119.9 + 119.10).
        zero_out = _life_gain_replacement("nullify-gain", SetField(field="amount", value=0))
        reduced = prepare_life_change_batch(
            host,
            (LifeChangeRequest(event_id="life:int:zeroed", player="A", amount=4, source="card:zeroed"),),
            effects=(zero_out,),
        )
        self.assertEqual(0, reduced.records[0].amount)
        commit = commit_life_change_batch(host, reduced, dispatch_events=False)
        with patch("quorune.turn_history.current_turn_history_events", side_effect=_fake_current_turn_history), \
                patch("quorune.player_result_events.enqueue_trigger_batch"):
            emitted = dispatch_life_gain_records(host, commit.records)
        self.assertEqual((), emitted)
        self.assertEqual([], host.dispatched)


def _face_values(name: str, type_line: str = "Creature") -> dict:
    return {
        "name": name,
        "type_line": type_line,
        "colors": [],
        "keywords": [],
        "produced_mana": [],
        "mana_cost": "{1}{U}",
        "mana_value": 2,
        "power": "2",
        "toughness": "2",
        "loyalty": None,
        "defense": None,
        "activated_abilities": [],
    }


class RulesB11w3TokenCopyFacesTests(unittest.TestCase):
    """Focused isolated checks on quorune/token_copy_faces.py (non-casting helper)."""

    def _make_host(self, mode: int = 1):
        return SimpleNamespace(
            state=SimpleNamespace(cards={}, players={}, token_copy_value_version=mode),
            card_db=SimpleNamespace(by_oracle_id=lambda _oid: None),
            _copyable_characteristics=lambda src: dict(src.annotations.get("base_values", {})),
            _type_parts=lambda line: (set(line.lower().split()), set()),
            _stable_runtime_id=lambda kind, ref: f"{kind}:{ref}",
        )

    def test_b11w3_cr112_token_copy_faces_annotations_and_name_validation(self) -> None:
        host = self._make_host(mode=1)
        front = CopiableTokenFace("Front Face", _face_values("Front Face"))
        back = CopiableTokenFace("Back Face", _face_values("Back Face"))
        defn = DefinedTransformingToken(front, back, schema_version=2).to_dict()
        values = {
            **_face_values("Front Face"),
            DEFINED_TOKEN_FACES_FIELD: defn,
            DEFINED_TOKEN_ACTIVE_FACE_FIELD: "Back Face",
        }
        source = SimpleNamespace(object_id="obj:1", oracle_id="ora:1", printed_name="Front Face", active_face="Front Face")
        annotations = copied_object_annotations(host, source, values, object_kind="spell_copy", zone="stack")
        self.assertEqual("obj:1", annotations["copied_from"])
        self.assertIn(DEFINED_TOKEN_IDENTITY_FIELD, annotations)
        self.assertEqual("Back Face", copied_object_active_face(host, source, values, object_kind="spell_copy", zone="stack"))
        self.assertEqual("Front Face", copied_object_name(host, source, values))
        self.assertEqual("ora:1", copied_object_oracle_id(host, source, values, "REF1"))

        with self.assertRaises(ValueError):
            copied_object_name(host, source, {"name": 123})

    def test_b11w3_cr112_spell_copy_characteristics_rejects_mismatched_identity(self) -> None:
        host = self._make_host(mode=1)
        front = CopiableTokenFace("Alpha", _face_values("Alpha"))
        back = CopiableTokenFace("Beta", _face_values("Beta"))
        defn = DefinedTransformingToken(front, back, schema_version=2).to_dict()
        bad_copy = SimpleNamespace(
            object_id="copy:1",
            object_kind="spell_copy",
            is_token=False,
            face_down=False,
            active_face="Alpha",
            oracle_id="ora:1",
            permanent_composition=None,
            annotations={
                "copy_overrides": {
                    DEFINED_TOKEN_FACES_FIELD: defn,
                    DEFINED_TOKEN_ACTIVE_FACE_FIELD: "Alpha",
                },
                DEFINED_TOKEN_IDENTITY_FIELD: {"wrong": True},
            },
        )
        with self.assertRaisesRegex(ValueError, "authoritative creation identity"):
            spell_copy_characteristics(host, bad_copy)


if __name__ == "__main__":
    unittest.main()
