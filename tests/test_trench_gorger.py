"""Unit tests for Trench Gorger compiler wiring, semantic runtime, and choice handler."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.trench_gorger import TrenchGorgerChoiceHandler
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.trench_gorger import (
    TRENCH_GORGER_CAPABILITY,
    TRENCH_GORGER_NAME,
    TRENCH_GORGER_OP,
    TRENCH_GORGER_TEMPLATE_ID,
    TrenchGorgerExileLandsIntent,
    base_power_toughness_override,
    bind_trench_gorger_effect,
    cards_exiled_with,
    execute_trench_gorger_intent,
    legal_library_land_refs,
)
from tests.common import resolve_pinned_card_db
from stack_item_support import make_stack_item

TRENCH_GORGER_ORACLE_ID = "a5e37c6e-ae42-4c98-ba20-840ea3c4a6ab"

FRAGMENT_PATH = (
    Path(__file__).resolve().parents[1]
    / "tests"
    / "fixtures"
    / "cap-fragments"
    / "trench_gorger.json"
)


class _FakeHost:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self.resolve_exile_destination = None

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=int(getattr(self.state, "revision", 0) or 0),
                turn_sequence=int(getattr(self.state, "turn_sequence", 0) or 0),
                active_player=str(getattr(self.state, "active_player", actor) or actor),
                phase=str(getattr(self.state, "phase", "main1") or "main1"),
                step=str(getattr(self.state, "step", "main1") or "main1"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(seed: int = 42) -> GameState:
    players = {
        seat: PlayerState(seat=seat, name=seat, in_game=True)
        for seat in ("p1", "p2")
    }
    state = GameState(
        game_id="test-trench-gorger",
        config=GameConfig(seed=seed),
        players=players,
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "deck-p1", "p2": "deck-p2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = "p1"
    state.turn_sequence = 1
    state.phase = "main1"
    state.step = "main1"
    return state


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    type_line: str,
    controller: str | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        owner=owner,
        controller=controller or owner,
        zone=zone,
    )
    card.annotations = {"type_line": type_line}
    state.cards[object_id] = card
    state.players[owner].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(source_ref: str, controller: str) -> StackItem:
    return make_stack_item(
        stack_id="stack-1",
        ref=source_ref,
        kind="triggered_ability",
        controller=controller,
        label=TRENCH_GORGER_NAME,
        source_object_id=source_ref,
        context={},
    )


def _cloned_registry(include_fragment: bool) -> CapabilityRegistry:
    rules_dir = Path(__file__).resolve().parents[1] / "quorune" / "rules"
    manifest = json.loads((rules_dir / "capability-registry.json").read_text(encoding="utf-8"))
    all_caps: list[dict] = []
    existing_ids: set[str] = set()
    for shard in manifest["shards"]:
        sdata = json.loads((rules_dir / shard["path"]).read_text(encoding="utf-8"))
        for entry in sdata["capabilities"]:
            cid = entry["id"]
            if cid not in existing_ids:
                existing_ids.add(cid)
                all_caps.append(entry)
    if include_fragment:
        frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
        for entry in frag["capabilities"]:
            cid = entry["id"]
            if cid not in existing_ids:
                existing_ids.add(cid)
                all_caps.append(entry)
    doc = {
        "schema_version": manifest["schema_version"],
        "registry_version": manifest["registry_version"],
        "effective_date": manifest["effective_date"],
        "source_sha256": manifest["source_sha256"],
        "profiles": manifest["profiles"],
        "aggregates": manifest.get("aggregates", []),
        "capabilities": all_caps,
    }
    return CapabilityRegistry(doc)


def _populate_library(state: GameState) -> dict[str, CardInstance]:
    return {
        "island1": _add_card(
            state,
            object_id="land-1",
            ref="ref-land-1",
            oracle_id="fake-island",
            printed_name="Island",
            zone="library",
            owner="p1",
            type_line="Basic Land \u2014 Island",
        ),
        "island2": _add_card(
            state,
            object_id="land-2",
            ref="ref-land-2",
            oracle_id="fake-island",
            printed_name="Island",
            zone="library",
            owner="p1",
            type_line="Basic Land \u2014 Island",
        ),
        "command_tower": _add_card(
            state,
            object_id="land-3",
            ref="ref-land-3",
            oracle_id="fake-tower",
            printed_name="Command Tower",
            zone="library",
            owner="p1",
            type_line="Land",
        ),
        "seat_synod": _add_card(
            state,
            object_id="land-4",
            ref="ref-land-4",
            oracle_id="fake-synod",
            printed_name="Seat of the Synod",
            zone="library",
            owner="p1",
            type_line="Artifact Land",
        ),
        "spell1": _add_card(
            state,
            object_id="spell-1",
            ref="ref-spell-1",
            oracle_id="fake-opt",
            printed_name="Opt",
            zone="library",
            owner="p1",
            type_line="Instant",
        ),
        "creature1": _add_card(
            state,
            object_id="creat-1",
            ref="ref-creat-1",
            oracle_id="fake-bear",
            printed_name="Runeclaw Bear",
            zone="library",
            owner="p1",
            type_line="Creature \u2014 Bear",
        ),
        "opp_land": _add_card(
            state,
            object_id="opp-land-1",
            ref="ref-opp-land-1",
            oracle_id="fake-forest",
            printed_name="Forest",
            zone="library",
            owner="p2",
            type_line="Basic Land \u2014 Forest",
        ),
    }


class TestTrenchGorger(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_trench_gorger_capability_fragment_ids_present(self) -> None:
        frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
        ids = {entry["id"] for entry in frag["capabilities"]}
        self.assertEqual(ids, {TRENCH_GORGER_CAPABILITY})
        self.assertEqual(frag["cards"][0]["oracle_id"], TRENCH_GORGER_ORACLE_ID)

    def test_oracle_compilation_exact_with_fragment(self) -> None:
        reg = _cloned_registry(include_fragment=True)
        record = self.card_db.by_oracle_id(TRENCH_GORGER_ORACLE_ID)
        self.assertIsNotNone(record)
        ir = compile_oracle_card(record, capability_registry=reg)
        self.assertEqual(len(ir.faces), 1)
        face = ir.faces[0]
        self.assertEqual(len(face.nodes), 2)
        res_by_id = {r.residual_id: r for r in face.residuals}
        trample_node, etb_node = face.nodes
        self.assertEqual(trample_node.template_id, "trench-gorger-trample-v1")
        self.assertEqual(trample_node.kind, "keyword_ability")
        self.assertTrue(trample_node.lowerable)
        self.assertEqual(
            trample_node.capability_dependencies,
            ("combat.damage.assignment.trample",),
        )
        self.assertEqual(etb_node.template_id, TRENCH_GORGER_TEMPLATE_ID)
        self.assertEqual(etb_node.effects[0]["op"], TRENCH_GORGER_OP)
        self.assertTrue(etb_node.lowerable)
        self.assertEqual(
            etb_node.capability_dependencies,
            (TRENCH_GORGER_CAPABILITY,),
        )
        self.assertEqual(bind_trench_gorger_effect(etb_node.effects[0]), TRENCH_GORGER_OP)
        # Under a standalone fragment registry (before central evidence-shard merge),
        # every residual on both wired nodes may only be the unverified evidence index marker.
        for node in face.nodes:
            if not node.exact:
                for rid in node.residual_ids:
                    self.assertEqual(
                        res_by_id[rid].blockers,
                        ("capability:evidence_index:unverified",),
                    )

    def test_oracle_compilation_fail_closed_without_fragment(self) -> None:
        reg = _cloned_registry(include_fragment=False)
        record = self.card_db.by_oracle_id(TRENCH_GORGER_ORACLE_ID)
        self.assertIsNotNone(record)
        ir = compile_oracle_card(record, capability_registry=reg)
        self.assertNotEqual(ir.status, "exact")
        self.assertGreater(len(ir.material_residuals), 0)

    def test_legal_library_land_refs_filters_to_controller_lands(self) -> None:
        state = _make_state()
        host = _FakeHost(state, self.card_db)
        _populate_library(state)
        refs = legal_library_land_refs(host, "p1")
        self.assertEqual(
            refs,
            ("ref-land-1", "ref-land-2", "ref-land-3", "ref-land-4"),
        )

    def test_decline_search_stays_base_pt_no_shuffle(self) -> None:
        state = _make_state()
        host = _FakeHost(state, self.card_db)
        gorger = _add_card(
            state,
            object_id="tg-1",
            ref="ref-tg-1",
            oracle_id=TRENCH_GORGER_ORACLE_ID,
            printed_name=TRENCH_GORGER_NAME,
            zone="battlefield",
            owner="p1",
            type_line="Creature \u2014 Leviathan",
        )
        _populate_library(state)
        library_before = list(state.players["p1"].zones["library"])

        handler = TrenchGorgerChoiceHandler()
        item = _make_stack_item(gorger.ref, "p1")
        prep = handler.prepare(host, item, {"op": TRENCH_GORGER_OP, "controller": "p1"})
        self.assertIsNotNone(prep.request)
        completion = handler.complete(
            host,
            prep.continuation_effect,
            {"do_search": False, "selected_card_refs": []},
        )
        changed, details = execute_trench_gorger_intent(host, completion.intents[0])
        self.assertFalse(changed)
        self.assertFalse(details["do_search"])
        self.assertFalse(details["shuffled"])
        self.assertFalse(details["base_pt_set"])
        self.assertEqual(details["exiled_count"], 0)
        self.assertEqual(state.players["p1"].zones["library"], library_before)
        self.assertIsNone(base_power_toughness_override(host, gorger.ref))
        self.assertEqual(cards_exiled_with(host, gorger.ref), ())

    def test_search_zero_lands_shuffles_and_sets_base_pt_zero(self) -> None:
        state = _make_state(seed=99)
        host = _FakeHost(state, self.card_db)
        gorger = _add_card(
            state,
            object_id="tg-1",
            ref="ref-tg-1",
            oracle_id=TRENCH_GORGER_ORACLE_ID,
            printed_name=TRENCH_GORGER_NAME,
            zone="battlefield",
            owner="p1",
            type_line="Creature \u2014 Leviathan",
        )
        _populate_library(state)
        library_before = list(state.players["p1"].zones["library"])

        handler = TrenchGorgerChoiceHandler()
        item = _make_stack_item(gorger.ref, "p1")
        prep = handler.prepare(host, item, {"op": TRENCH_GORGER_OP, "controller": "p1"})
        completion = handler.complete(
            host,
            prep.continuation_effect,
            {"do_search": True, "selected_card_refs": []},
        )
        changed, details = execute_trench_gorger_intent(host, completion.intents[0])
        self.assertTrue(changed)
        self.assertTrue(details["do_search"])
        self.assertTrue(details["shuffled"])
        self.assertTrue(details["base_pt_set"])
        self.assertEqual(details["exiled_count"], 0)
        self.assertEqual(base_power_toughness_override(host, gorger.ref), (0, 0))
        self.assertCountEqual(state.players["p1"].zones["library"], library_before)
        self.assertEqual(cards_exiled_with(host, gorger.ref), ())

    def test_search_multiple_basic_and_nonbasic_lands_sets_base_pt(self) -> None:
        state = _make_state(seed=7)
        host = _FakeHost(state, self.card_db)
        gorger = _add_card(
            state,
            object_id="tg-1",
            ref="ref-tg-1",
            oracle_id=TRENCH_GORGER_ORACLE_ID,
            printed_name=TRENCH_GORGER_NAME,
            zone="battlefield",
            owner="p1",
            type_line="Creature \u2014 Leviathan",
        )
        _populate_library(state)

        handler = TrenchGorgerChoiceHandler()
        item = _make_stack_item(gorger.ref, "p1")
        prep = handler.prepare(host, item, {"op": TRENCH_GORGER_OP, "controller": "p1"})
        completion = handler.complete(
            host,
            prep.continuation_effect,
            {
                "do_search": True,
                "selected_card_refs": ["ref-land-1", "ref-land-3", "ref-land-4"],
            },
        )
        changed, details = execute_trench_gorger_intent(host, completion.intents[0])
        self.assertTrue(changed)
        self.assertTrue(details["shuffled"])
        self.assertEqual(details["exiled_count"], 3)
        self.assertEqual(base_power_toughness_override(host, gorger.ref), (3, 3))
        self.assertEqual(
            cards_exiled_with(host, gorger.ref),
            ("ref-land-1", "ref-land-3", "ref-land-4"),
        )
        self.assertCountEqual(
            state.players["p1"].zones["library"],
            ["land-2", "spell-1", "creat-1"],
        )

    def test_exile_replacement_counts_only_cards_actually_exiled(self) -> None:
        state = _make_state(seed=13)
        host = _FakeHost(state, self.card_db)
        gorger = _add_card(
            state,
            object_id="tg-1",
            ref="ref-tg-1",
            oracle_id=TRENCH_GORGER_ORACLE_ID,
            printed_name=TRENCH_GORGER_NAME,
            zone="battlefield",
            owner="p1",
            type_line="Creature \u2014 Leviathan",
        )
        _populate_library(state)
        # Redirect land-3 to graveyard instead of exile.
        host.resolve_exile_destination = (
            lambda card, dest, source_ref: "graveyard"
            if card.ref == "ref-land-3"
            else dest
        )
        _, details = execute_trench_gorger_intent(
            host,
            TrenchGorgerExileLandsIntent(
                controller="p1",
                source_ref=gorger.ref,
                do_search=True,
                selected_card_refs=("ref-land-1", "ref-land-2", "ref-land-3"),
            ),
        )
        self.assertEqual(details["exiled_count"], 2)
        self.assertEqual(base_power_toughness_override(host, gorger.ref), (2, 2))
        self.assertEqual(state.cards["land-3"].zone, "graveyard")
        self.assertEqual(cards_exiled_with(host, gorger.ref), ("ref-land-1", "ref-land-2"))

    def test_lki_source_left_battlefield_still_exiles_and_shuffles(self) -> None:
        state = _make_state(seed=21)
        host = _FakeHost(state, self.card_db)
        gorger = _add_card(
            state,
            object_id="tg-1",
            ref="ref-tg-1",
            oracle_id=TRENCH_GORGER_ORACLE_ID,
            printed_name=TRENCH_GORGER_NAME,
            zone="battlefield",
            owner="p1",
            type_line="Creature \u2014 Leviathan",
        )
        _populate_library(state)
        # Remove Trench Gorger before trigger resolves (LKI scenario).
        gorger.zone = "graveyard"
        state.players["p1"].zones["battlefield"].remove("tg-1")
        state.players["p1"].zones.setdefault("graveyard", []).append("tg-1")

        changed, details = execute_trench_gorger_intent(
            host,
            TrenchGorgerExileLandsIntent(
                controller="p1",
                source_ref=gorger.ref,
                do_search=True,
                selected_card_refs=("ref-land-1", "ref-land-2"),
            ),
        )
        self.assertTrue(changed)
        self.assertTrue(details["shuffled"])
        self.assertFalse(details["source_on_battlefield"])
        self.assertFalse(details["base_pt_set"])
        self.assertEqual(details["exiled_count"], 2)
        self.assertEqual(gorger.zone, "graveyard")
        self.assertIsNone(base_power_toughness_override(host, gorger.ref))
        self.assertEqual(cards_exiled_with(host, gorger.ref), ("ref-land-1", "ref-land-2"))

    def test_rejects_nonland_duplicate_and_opponent_refs(self) -> None:
        state = _make_state()
        host = _FakeHost(state, self.card_db)
        gorger = _add_card(
            state,
            object_id="tg-1",
            ref="ref-tg-1",
            oracle_id=TRENCH_GORGER_ORACLE_ID,
            printed_name=TRENCH_GORGER_NAME,
            zone="battlefield",
            owner="p1",
            type_line="Creature \u2014 Leviathan",
        )
        _populate_library(state)
        handler = TrenchGorgerChoiceHandler()
        item = _make_stack_item(gorger.ref, "p1")
        prep = handler.prepare(host, item, {"op": TRENCH_GORGER_OP, "controller": "p1"})

        for bad_refs in (
            ["ref-spell-1"],
            ["ref-creat-1"],
            ["ref-opp-land-1"],
            ["ref-land-1", "ref-land-1"],
            ["bogus-ref"],
        ):
            with self.assertRaises(SemanticChoiceError):
                handler.complete(
                    host,
                    prep.continuation_effect,
                    {"do_search": True, "selected_card_refs": bad_refs},
                )

        with self.assertRaises(SemanticNodeError):
            execute_trench_gorger_intent(
                host,
                TrenchGorgerExileLandsIntent(
                    controller="p1",
                    source_ref=gorger.ref,
                    do_search=True,
                    selected_card_refs=("ref-spell-1",),
                ),
            )

    def test_explicit_prebound_do_search_auto_continues(self) -> None:
        state = _make_state()
        host = _FakeHost(state, self.card_db)
        gorger = _add_card(
            state,
            object_id="tg-1",
            ref="ref-tg-1",
            oracle_id=TRENCH_GORGER_ORACLE_ID,
            printed_name=TRENCH_GORGER_NAME,
            zone="battlefield",
            owner="p1",
            type_line="Creature \u2014 Leviathan",
        )
        _populate_library(state)
        handler = TrenchGorgerChoiceHandler()
        item = _make_stack_item(gorger.ref, "p1")
        prep = handler.prepare(
            host,
            item,
            {
                "op": TRENCH_GORGER_OP,
                "controller": "p1",
                "do_search": True,
                "selected_card_refs": ["ref-land-1", "ref-land-2"],
            },
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        changed, details = execute_trench_gorger_intent(host, prep.preparation_intents[0])
        self.assertTrue(changed)
        self.assertEqual(details["exiled_count"], 2)
        self.assertEqual(base_power_toughness_override(host, gorger.ref), (2, 2))


if __name__ == "__main__":
    unittest.main()
