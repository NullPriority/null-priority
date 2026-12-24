"""Stage B live runtime tests for Eye of Duskmantle (static.graveyard.play_cast_surveilled_this_turn_pay_life)."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from typing import Any

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import (
    DEFAULT_CAPABILITY_REGISTRY,
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_runtime.surveilled_graveyard_play import (
    SURVEILLED_GRAVEYARD_PLAY_CAPABILITY,
    SURVEILLED_GRAVEYARD_PLAY_STATS_FIELD,
    SurveilledGraveyardEntry,
    can_play_or_cast_surveilled_graveyard_card,
    current_turn_surveilled_graveyard_entries,
    execute_surveilled_graveyard_life_payment,
    is_card_surveilled_into_graveyard_this_turn,
    plan_surveilled_graveyard_action,
    player_has_surveilled_graveyard_play_permission,
    record_surveilled_graveyard_entries,
    surveilled_graveyard_state_hash,
)
from tests.common import registry_without_capability, resolve_pinned_card_db

FRAGMENT_PATH = Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "eye_of_duskmantle.json"


@dataclass
class _StubCard:
    object_id: str
    logical_object_id: str
    owner: str
    controller: str
    zone: str
    name: str
    type_line: str
    mana_cost: str = ""
    is_card_object: bool = True
    face_down: bool = False
    phased_out: bool = False
    semantic_keys: tuple[str, ...] = ()


@dataclass
class _StubPlayer:
    life: int = 20
    in_game: bool = True
    land_plays_remaining: int = 1
    zones: dict[str, list[str]] = field(default_factory=lambda: {"battlefield": [], "graveyard": [], "library": []})
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class _StubState:
    turn_sequence: int = 1
    players: dict[str, _StubPlayer] = field(default_factory=dict)
    cards: dict[str, _StubCard] = field(default_factory=dict)


class _StubHost:
    def __init__(self, state: _StubState, semantics: dict[str, Any] | None = None) -> None:
        self.state = state
        self.semantics = semantics or {}
        self.logs: list[dict[str, Any]] = []

    def _effective_card_data(self, card: _StubCard) -> dict[str, Any]:
        return {
            "name": card.name,
            "type_line": card.type_line,
            "mana_cost": card.mana_cost,
        }

    def semantic_program_is_current_trusted(self, program: Any) -> bool:
        return bool(getattr(program, "trusted", True))

    def _log(self, actor: str, kind: str, message: str, payload: dict[str, Any], **kwargs: Any) -> None:
        self.logs.append({"actor": actor, "kind": kind, "message": message, "payload": dict(payload)})


def _make_surveil_result(card: _StubCard, destination: str | None = None, dest_logical: str | None = None) -> Any:
    return SimpleNamespace(
        identity=SimpleNamespace(
            object_id=card.object_id,
            logical_object_id=card.logical_object_id,
            ref=f"ref:{card.object_id}",
        ),
        destination=destination if destination is not None else card.zone,
        destination_logical_object_id=dest_logical if dest_logical is not None else card.logical_object_id,
    )


def _build_host(
    *,
    seats: tuple[str, ...] = ("p1", "p2"),
    turn: int = 3,
    eye_seats: tuple[str, ...] = ("p1",),
    life: int = 20,
    land_plays: int = 1,
) -> _StubHost:
    eye_key = "prog:eye_of_duskmantle"
    semantics = {
        eye_key: SimpleNamespace(
            key=eye_key,
            capability_dependencies=(SURVEILLED_GRAVEYARD_PLAY_CAPABILITY, "library.surveil.fixed_controller"),
            effects=({"op": "p2_b1_w01_play_and_cast_surveilled_gy", "alternative_cost": "pay_life_equal_to_mv"},),
            trusted=True,
        )
    }
    state = _StubState(turn_sequence=turn)
    for seat in seats:
        state.players[seat] = _StubPlayer(life=life, land_plays_remaining=land_plays)
    for seat in eye_seats:
        oid = f"eye-{seat}"
        eye = _StubCard(
            object_id=oid,
            logical_object_id=f"log-{oid}",
            owner=seat,
            controller=seat,
            zone="battlefield",
            name="Eye of Duskmantle",
            type_line="Creature — Eye",
            mana_cost="{5}{B}{B}",
            semantic_keys=(eye_key,),
        )
        state.cards[oid] = eye
        state.players[seat].zones["battlefield"].append(oid)
    return _StubHost(state, semantics)


def _load_registry_with_fragment() -> CapabilityRegistry:
    base = load_default_capability_registry()
    doc = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
    fragment = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    cap = fragment["capabilities"][0]
    raw_caps = [c for c in doc["capabilities"] if c["id"] != cap["id"]]
    raw_caps.append(cap)
    doc["capabilities"] = raw_caps
    reg = CapabilityRegistry(doc)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


class SurveilledGraveyardPlayTests(unittest.TestCase):
    def test_positive_record_play_land_and_cast_spell_life_cost(self) -> None:
        host = _build_host(life=15, land_plays=1)
        land = _StubCard("l1", "log-l1", "p1", "p1", "graveyard", "Swamp", "Basic Land — Swamp")
        spell = _StubCard("sp1", "log-sp1", "p1", "p1", "graveyard", "Torment", "Sorcery", "{X}{2}{B}")
        host.state.cards.update({"l1": land, "sp1": spell})
        host.state.players["p1"].zones["graveyard"].extend(["l1", "sp1"])

        added = record_surveilled_graveyard_entries(
            host,
            player="p1",
            cards=(_make_surveil_result(land), _make_surveil_result(spell)),
        )
        self.assertEqual(len(added), 2)
        self.assertTrue(player_has_surveilled_graveyard_play_permission(host, "p1"))
        self.assertTrue(is_card_surveilled_into_graveyard_this_turn(host, "p1", land))
        self.assertTrue(is_card_surveilled_into_graveyard_this_turn(host, "p1", spell))

        land_plan = plan_surveilled_graveyard_action(host, player="p1", card=land)
        self.assertEqual(land_plan.action_kind, "play_land")
        self.assertEqual(land_plan.life_cost, 0)
        self.assertIsNone(land_plan.alternative_cost_kind)
        self.assertEqual(execute_surveilled_graveyard_life_payment(host, player="p1", plan=land_plan), 15)

        spell_plan = plan_surveilled_graveyard_action(
            host, player="p1", card=spell, additional_costs=("kicker",)
        )
        self.assertEqual(spell_plan.action_kind, "cast_spell")
        self.assertEqual(spell_plan.life_cost, 3)
        self.assertTrue(spell_plan.x_forced_zero)
        self.assertEqual(spell_plan.additional_costs, ("kicker",))
        life_after = execute_surveilled_graveyard_life_payment(host, player="p1", plan=spell_plan)
        self.assertEqual(life_after, 12)
        self.assertEqual(host.state.players["p1"].life, 12)
        self.assertEqual(host.logs[-1]["kind"], "cost.life_paid")

    def test_compiler_exact_with_fragment_and_fail_closed_without(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        rec = db.lookup("Eye of Duskmantle")

        ir_omitted = compile_oracle_card(
            rec,
            capability_registry=registry_without_capability(SURVEILLED_GRAVEYARD_PLAY_CAPABILITY),
            capability_profile="commander_review",
        )
        self.assertNotEqual(ir_omitted.to_dict()["status"], "exact")

        ir_none = compile_oracle_card(rec, capability_registry=None, capability_profile="commander_review")
        self.assertNotEqual(ir_none.to_dict()["status"], "exact")

        ir_trusted = compile_oracle_card(
            rec,
            capability_registry=_load_registry_with_fragment(),
            capability_profile="commander_review",
        )
        data = ir_trusted.to_dict()
        self.assertEqual(data["status"], "exact")
        self.assertEqual(data["material_residual_count"], 0)
        for node in data["faces"][0]["nodes"]:
            self.assertTrue(node["exact"])
            self.assertEqual(node["residual_ids"], [])

    def test_negative_exile_replacement_turn_expiry_and_incarnation(self) -> None:
        host = _build_host(turn=2, life=10, land_plays=1)
        exiled = _StubCard("ex1", "log-ex1", "p1", "p1", "exile", "Spell", "Instant", "{1}{B}")
        spell = _StubCard("sp1", "log-sp1", "p1", "p1", "graveyard", "Doom", "Instant", "{1}{B}")
        host.state.cards.update({"ex1": exiled, "sp1": spell})
        host.state.players["p1"].zones["graveyard"].append("sp1")

        added = record_surveilled_graveyard_entries(
            host,
            player="p1",
            cards=(_make_surveil_result(exiled, destination="exile"), _make_surveil_result(spell)),
        )
        self.assertEqual([e.object_id for e in added], ["sp1"])
        self.assertFalse(is_card_surveilled_into_graveyard_this_turn(host, "p1", exiled))

        # CR 400.7 incarnation change invalidates eligibility.
        spell.logical_object_id = "log-sp1-new"
        self.assertFalse(is_card_surveilled_into_graveyard_this_turn(host, "p1", spell))
        spell.logical_object_id = "log-sp1"
        self.assertTrue(is_card_surveilled_into_graveyard_this_turn(host, "p1", spell))

        # Next turn expires prior entries and prunes them on subsequent write.
        host.state.turn_sequence = 3
        self.assertEqual(current_turn_surveilled_graveyard_entries(host, "p1"), ())
        self.assertFalse(can_play_or_cast_surveilled_graveyard_card(host, player="p1", card=spell))
        record_surveilled_graveyard_entries(host, player="p1", cards=())
        self.assertEqual(host.state.players["p1"].stats[SURVEILLED_GRAVEYARD_PLAY_STATS_FIELD], [])

    def test_negative_limits_timing_alt_cost_life_and_phased_out(self) -> None:
        host = _build_host(life=2, land_plays=0)
        land = _StubCard("l1", "log-l1", "p1", "p1", "graveyard", "Island", "Basic Land — Island")
        spell = _StubCard("sp1", "log-sp1", "p1", "p1", "graveyard", "Costly", "Sorcery", "{2}{B}")
        host.state.cards.update({"l1": land, "sp1": spell})
        host.state.players["p1"].zones["graveyard"].extend(["l1", "sp1"])
        record_surveilled_graveyard_entries(
            host, player="p1", cards=(_make_surveil_result(land), _make_surveil_result(spell))
        )

        self.assertFalse(can_play_or_cast_surveilled_graveyard_card(host, player="p1", card=land))
        self.assertFalse(
            can_play_or_cast_surveilled_graveyard_card(host, player="p1", card=land, land_plays_remaining=1, has_timing=False)
        )
        self.assertFalse(
            can_play_or_cast_surveilled_graveyard_card(
                host, player="p1", card=spell, chosen_alternative_cost="flashback", life_total=10
            )
        )
        self.assertFalse(can_play_or_cast_surveilled_graveyard_card(host, player="p1", card=spell))
        with self.assertRaises(ValueError):
            plan_surveilled_graveyard_action(host, player="p1", card=spell)

        # Phased-out Eye disables permission even with enough life.
        host.state.players["p1"].life = 20
        host.state.cards["eye-p1"].phased_out = True
        self.assertFalse(player_has_surveilled_graveyard_play_permission(host, "p1"))
        self.assertFalse(can_play_or_cast_surveilled_graveyard_card(host, player="p1", card=spell))

        # Malformed stats fail closed.
        host.state.players["p1"].stats[SURVEILLED_GRAVEYARD_PLAY_STATS_FIELD] = [{"bad": True}]
        with self.assertRaises(ValueError):
            current_turn_surveilled_graveyard_entries(host, "p1")

    def test_multiplayer_seat_isolation_and_four_player_pod(self) -> None:
        host = _build_host(seats=("p1", "p2", "p3", "p4"), eye_seats=("p1", "p3"), life=20)
        c1 = _StubCard("c1", "log-c1", "p1", "p1", "graveyard", "Card 1", "Sorcery", "{B}")
        c2 = _StubCard("c2", "log-c2", "p2", "p2", "graveyard", "Card 2", "Sorcery", "{U}")
        c3 = _StubCard("c3", "log-c3", "p3", "p3", "graveyard", "Card 3", "Sorcery", "{R}")
        host.state.cards.update({"c1": c1, "c2": c2, "c3": c3})
        record_surveilled_graveyard_entries(host, player="p1", cards=(_make_surveil_result(c1),))
        record_surveilled_graveyard_entries(host, player="p2", cards=(_make_surveil_result(c2),))
        record_surveilled_graveyard_entries(host, player="p3", cards=(_make_surveil_result(c3),))

        self.assertTrue(can_play_or_cast_surveilled_graveyard_card(host, player="p1", card=c1))
        self.assertFalse(can_play_or_cast_surveilled_graveyard_card(host, player="p1", card=c2))
        self.assertFalse(can_play_or_cast_surveilled_graveyard_card(host, player="p2", card=c2))
        self.assertTrue(can_play_or_cast_surveilled_graveyard_card(host, player="p3", card=c3))
        self.assertFalse(can_play_or_cast_surveilled_graveyard_card(host, player="p4", card=c1))

    def test_privacy_top_of_library_and_face_down_excluded(self) -> None:
        host = _build_host()
        top_card = _StubCard("top1", "log-top1", "p1", "p1", "library", "Secret", "Instant", "{U}")
        fd_card = _StubCard("fd1", "log-fd1", "p1", "p1", "graveyard", "Hidden", "Creature", "{2}", face_down=True)
        host.state.cards.update({"top1": top_card, "fd1": fd_card})

        added = record_surveilled_graveyard_entries(
            host,
            player="p1",
            cards=(_make_surveil_result(top_card, destination="library"), _make_surveil_result(fd_card)),
        )
        self.assertEqual(added, ())
        stored = host.state.players["p1"].stats[SURVEILLED_GRAVEYARD_PLAY_STATS_FIELD]
        self.assertEqual(stored, [])
        self.assertNotIn("top1", json.dumps(stored))
        self.assertFalse(is_card_surveilled_into_graveyard_this_turn(host, "p1", fd_card))

    def test_replay_hash_round_trip_and_mutation_safety(self) -> None:
        host_a = _build_host(turn=5, life=20)
        host_b = _build_host(turn=5, life=20)
        sp_a = _StubCard("sp1", "log-sp1", "p1", "p1", "graveyard", "Reanimate", "Sorcery", "{B}")
        sp_b = _StubCard("sp1", "log-sp1", "p1", "p1", "graveyard", "Reanimate", "Sorcery", "{B}")
        host_a.state.cards["sp1"] = sp_a
        host_b.state.cards["sp1"] = sp_b

        record_surveilled_graveyard_entries(host_a, player="p1", cards=(_make_surveil_result(sp_a),))
        record_surveilled_graveyard_entries(host_b, player="p1", cards=(_make_surveil_result(sp_b),))
        self.assertEqual(surveilled_graveyard_state_hash(host_a, "p1"), surveilled_graveyard_state_hash(host_b, "p1"))

        costs = ["kicker"]
        plan_a = plan_surveilled_graveyard_action(host_a, player="p1", card=sp_a, additional_costs=costs)
        costs.append("mutated")
        plan_b = plan_surveilled_graveyard_action(host_b, player="p1", card=sp_b, additional_costs=["kicker"])
        self.assertEqual(plan_a.replay_hash, plan_b.replay_hash)
        self.assertEqual(plan_a.additional_costs, ("kicker",))

        # Entry round-trip and defensive dict copy.
        entry = current_turn_surveilled_graveyard_entries(host_a, "p1")[0]
        raw = entry.to_dict()
        restored = SurveilledGraveyardEntry.from_dict(raw)
        raw["object_id"] = "tampered"
        self.assertEqual(restored, entry)
        self.assertEqual(entry.object_id, "sp1")


if __name__ == "__main__":
    unittest.main()
