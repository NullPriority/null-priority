"""Tests for Liliana, Untouched by Death compiler wiring, semantic runtime, and choices."""
from __future__ import annotations

import json
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.loyalty_zombie_graveyard import (
    GrantTurnSubtypeGraveyardCastChoiceHandler,
    LOYALTY_SUBTYPE_GRAVEYARD_CHOICE_HANDLERS,
    LoyaltySubtypeShrinkChoiceHandler,
    MillConditionalSubtypeDrainChoiceHandler,
)
from quorune.semantic_choices.model import ObjectChoice, SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.loyalty_zombie_graveyard import (
    GrantTurnSubtypeGraveyardCastIntent,
    LOYALTY_SUBTYPE_SHRINK_OP,
    LoyaltySubtypeShrinkIntent,
    MILL_ZOMBIE_DRAIN_CAPABILITY,
    MILL_ZOMBIE_DRAIN_EVENT,
    MILL_ZOMBIE_DRAIN_OP,
    MILL_ZOMBIE_DRAIN_STATS_KEY,
    MillConditionalSubtypeDrainIntent,
    TURN_SUBTYPE_GY_CAST_CAPABILITY,
    TURN_SUBTYPE_GY_CAST_OP,
    can_cast_subtype_spell_from_graveyard_now,
    count_controlled_subtype_permanents,
    current_turn_subtype_graveyard_cast_permission,
    has_active_turn_subtype_graveyard_cast_grant,
    pay_loyalty_cost,
)
from tests.common import resolve_pinned_card_db

LILIANA_NAME = "Liliana, Untouched by Death"
LILIANA_ORACLE_ID = "4f66489c-5a19-40ad-9126-461fa8231f1b"
_PROFILE = "commander_review"
_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = (
    _ROOT / "tests" / "fixtures" / "cap-fragments" / "liliana_untouched_by_death.json"
)
_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "liliana_zombie_graveyard.json"
_FALLBACK_CANDIDATE_DB = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)


def _open_card_db() -> CardDatabase:
    for candidate in (
        os.environ.get("QUORUNE_TEST_CARDS_DB"),
        os.environ.get("QUORUNE_PINNED_CARD_DB"),
        os.environ.get("MTG_CARD_DB"),
        str(resolve_pinned_card_db()),
        str(_FALLBACK_CANDIDATE_DB),
    ):
        if not candidate:
            continue
        path = Path(candidate)
        if not path.exists():
            continue
        db = CardDatabase(path)
        try:
            db.lookup(LILIANA_NAME)
            return db
        except KeyError:
            db.close()
            continue
    raise unittest.SkipTest(f"No pinned card catalog containing {LILIANA_NAME!r} available")


def _registry_with_fragment_caps_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    caps = list(raw.get("capabilities", []))
    by_id = {entry["id"]: idx for idx, entry in enumerate(caps)}
    fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
    for entry in fragment["capabilities"]:
        tests = list(entry.get("tests", []))
        short_tests = [t.rsplit(".", 1)[-1] for t in tests]
        pos_tests = [t for t in short_tests if "exact" in t or "allows" in t or "mills" in t] or short_tests[:1]
        neg_tests = [t for t in short_tests if "fail_closed" in t or "reject" in t or "no_zombie" in t] or short_tests[:1]
        promoted = {
            "applicability": {
                "summary": f"Liliana loyalty capability {entry['id']}",
                "inputs": ["Loyalty activation and canonical GameState"],
                "outputs": ["Deterministic state mutation or exact compiler-wired OracleNode"],
                "exclusions": ["Abilities outside the declared loyalty capability"],
            },
            "blockers": [],
            "dependencies": list(entry.get("dependencies", [])),
            "dependency_fail_closed_rationale": "Fails closed via explicit_capabilities_gate when capability is missing or untrusted.",
            "dependency_fail_closed_status": "passed",
            "id": entry["id"],
            "implementation_components": list(entry.get("implementation_components", [])),
            "implementation_mutation_rationale": "Removing the capability blocks exact compilation.",
            "implementation_mutation_status": "killed",
            "interaction_tests": short_tests,
            "multiplayer_tests": short_tests,
            "negative_tests": neg_tests,
            "official_rules": list(entry.get("official_rules", [])),
            "positive_tests": pos_tests,
            "privacy_tests": short_tests,
            "replay_tests": short_tests,
            "required_evidence": ["positive", "negative", "interaction", "replay", "multiplayer", "privacy"],
            "status": "trusted",
            "supported_profiles": list(
                entry.get("supported_profiles", ["traditional", "commander_duel", "commander_review"])
            ),
            "version": entry.get("version", 1),
        }
        if entry["id"] in by_id:
            caps[by_id[entry["id"]]] = promoted
        else:
            caps.append(promoted)
    default_reg = load_default_capability_registry()
    raw["capabilities"] = caps
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(default_reg.evidence_fingerprint)
    return reg


def _registry_without_fragment_caps() -> CapabilityRegistry:
    default_reg = load_default_capability_registry()
    raw = read_capability_registry_document(_REGISTRY_PATH)
    excluded = {MILL_ZOMBIE_DRAIN_CAPABILITY, TURN_SUBTYPE_GY_CAST_CAPABILITY}
    raw["capabilities"] = [
        entry for entry in raw.get("capabilities", []) if entry.get("id") not in excluded
    ]
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(default_reg.evidence_fingerprint)
    return reg


class _TestSink:
    def __init__(
        self,
        state: GameState,
        *,
        replace_mill_to_exile: bool = False,
        mill_amount_override: int | None = None,
    ) -> None:
        self.state = state
        self.replace_mill_to_exile = replace_mill_to_exile
        self.mill_amount_override = mill_amount_override

    def mill_amount_replacement(self, seat: str, requested: int) -> int:
        del seat
        if self.mill_amount_override is not None:
            return self.mill_amount_override
        return requested

    def mill_card_to_graveyard(self, card: CardInstance, actor: str) -> None:
        del actor
        owner = self.state.players[card.owner]
        if card.object_id in owner.zones["library"]:
            owner.zones["library"].remove(card.object_id)
        if self.replace_mill_to_exile:
            card.zone = "exile"
            owner.zones["exile"].append(card.object_id)
        else:
            card.zone = "graveyard"
            owner.zones["graveyard"].append(card.object_id)

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=int(getattr(self.state, "revision", 0) or 0),
                turn_sequence=int(getattr(self.state, "turn_sequence", 0) or 0),
                active_player=str(getattr(self.state, "active_player", actor) or actor),
                phase="main1",
                step="main1",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _new_state(seats: tuple[str, ...] = ("A", "B", "C", "D"), *, starting_life: int = 40) -> GameState:
    players = {
        seat: PlayerState(
            seat=seat,
            name=seat,
            in_game=True,
            life=starting_life,
            zones={
                "library": [],
                "hand": [],
                "battlefield": [],
                "graveyard": [],
                "exile": [],
                "command": [],
            },
        )
        for seat in seats
    }
    state = GameState(
        game_id="test-liliana-zombie-graveyard",
        config=GameConfig(seed=42, starting_life=starting_life),
        players=players,
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        turn_order=list(seats),
        current_turn=None,
        last_normal_turn_player=None,
        active_player=seats[0],
    )
    state.turn_sequence = 1
    return state


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    name: str,
    owner: str,
    controller: str | None = None,
    zone: str,
    type_line: str,
    loyalty: int | None = None,
    is_token: bool = False,
    phased_out: bool = False,
    keywords: tuple[str, ...] = (),
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    ann = dict(annotations or {})
    ann.setdefault("type_line", type_line)
    if keywords:
        ann.setdefault("keywords", list(keywords))
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=f"00000000-0000-4000-8000-{abs(hash(object_id)) % 10**12:012d}",
        printed_name=name,
        owner=owner,
        controller=ctrl,
        zone=zone,
        is_token=is_token,
        phased_out=phased_out,
    )
    card.annotations = ann
    if loyalty is not None:
        card.counters["loyalty"] = loyalty
    state.cards[object_id] = card
    dest_seat = ctrl if zone == "battlefield" else owner
    state.players[dest_seat].zones[zone].append(object_id)
    return card


def _make_stack_item(controller: str, source_ref: str, targets: tuple[str, ...] = ()) -> StackItem:
    return StackItem(
        stack_id=f"stack-{source_ref}",
        ref=source_ref,
        kind="activated_ability",
        controller=controller,
        label=LILIANA_NAME,
        source_object_id=source_ref,
        context={"targets": list(targets)} if targets else {},
    )


class LilianaZombieGraveyardCompilerTests(unittest.TestCase):
    def test_liliana_spec_and_default_handlers_discovered(self) -> None:
        self.assertTrue(_SPEC_PATH.is_file())
        handlers = discover_p2_face_handlers()
        liliana_handlers = [h for h in handlers if LILIANA_NAME in h.face_names]
        self.assertEqual(len(liliana_handlers), 1)
        handler = liliana_handlers[0]
        self.assertEqual(handler.face_names, frozenset({LILIANA_NAME}))
        self.assertIn(MILL_ZOMBIE_DRAIN_CAPABILITY, handler.required_capabilities)
        self.assertIn(TURN_SUBTYPE_GY_CAST_CAPABILITY, handler.required_capabilities)

        registry = default_semantic_choice_registry()
        self.assertIsInstance(
            registry.handler_for_operation(MILL_ZOMBIE_DRAIN_OP),
            MillConditionalSubtypeDrainChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(LOYALTY_SUBTYPE_SHRINK_OP),
            LoyaltySubtypeShrinkChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(TURN_SUBTYPE_GY_CAST_OP),
            GrantTurnSubtypeGraveyardCastChoiceHandler,
        )

    def test_liliana_exact_with_fragment_caps(self) -> None:
        reg = _registry_with_fragment_caps_trusted()
        db = _open_card_db()
        try:
            record = db.lookup(LILIANA_NAME)
            self.assertEqual(record.oracle_id, LILIANA_ORACLE_ID)
            ir = compile_oracle_card(
                record,
                capability_registry=reg,
                capability_profile=_PROFILE,
            )
            self.assertEqual(ir.status, "exact", f"Residuals: {ir.material_residuals}")
            self.assertEqual(ir.material_residuals, ())
            nodes = ir.faces[0].nodes
            self.assertEqual(len(nodes), 3)

            # +1 loyalty ability (wired via liliana_zombie_graveyard.json)
            n1 = nodes[0]
            self.assertTrue(n1.exact)
            self.assertTrue(n1.lowerable)
            self.assertEqual(n1.template_id, "loyalty-mill-zombie-drain-v1")
            self.assertEqual(n1.cost["loyalty_delta"], 1)
            self.assertEqual(n1.event, "activate")
            self.assertIn(MILL_ZOMBIE_DRAIN_CAPABILITY, n1.capability_dependencies)
            self.assertEqual(n1.effects[0]["op"], MILL_ZOMBIE_DRAIN_OP)

            # -2 loyalty ability (preserved canonical generic template)
            n2 = nodes[1]
            self.assertTrue(n2.exact)
            self.assertTrue(n2.lowerable)
            self.assertEqual(n2.template_id, "public-query-characteristic-amount-v1")
            self.assertEqual(n2.cost["loyalty_delta"], -2)
            self.assertEqual(n2.target_schema["types_any"], ["creature"])
            self.assertEqual(n2.effects[0]["power"]["coefficient"], -1)
            self.assertEqual(n2.effects[0]["toughness"]["coefficient"], -1)
            self.assertEqual(
                n2.effects[0]["power"]["quantity"]["query"]["subtypes_all"], ["zombie"]
            )

            # -3 loyalty ability (wired via liliana_zombie_graveyard.json)
            n3 = nodes[2]
            self.assertTrue(n3.exact)
            self.assertTrue(n3.lowerable)
            self.assertEqual(n3.template_id, "loyalty-cast-subtype-graveyard-this-turn-v1")
            self.assertEqual(n3.cost["loyalty_delta"], -3)
            self.assertEqual(n3.event, "activate")
            self.assertIn(TURN_SUBTYPE_GY_CAST_CAPABILITY, n3.capability_dependencies)
            self.assertEqual(n3.effects[0]["op"], TURN_SUBTYPE_GY_CAST_OP)
        finally:
            db.close()

    def test_liliana_fail_closed_without_fragment_caps(self) -> None:
        reg_missing = _registry_without_fragment_caps()
        db = _open_card_db()
        try:
            record = db.lookup(LILIANA_NAME)
            ir_missing = compile_oracle_card(
                record,
                capability_registry=reg_missing,
                capability_profile=_PROFILE,
            )
            self.assertEqual(ir_missing.status, "partial")
            self.assertEqual(len(ir_missing.material_residuals), 2)
            blockers = {b for r in ir_missing.material_residuals for b in r.blockers}
            self.assertTrue(
                any(MILL_ZOMBIE_DRAIN_CAPABILITY in b for b in blockers), blockers
            )
            self.assertTrue(
                any(TURN_SUBTYPE_GY_CAST_CAPABILITY in b for b in blockers), blockers
            )

            ir_none = compile_oracle_card(record, capability_registry=None)
            self.assertEqual(ir_none.status, "partial")
            self.assertEqual(len(ir_none.material_residuals), 3)
        finally:
            db.close()


class LilianaZombieGraveyardRuntimeTests(unittest.TestCase):
    def test_plus_one_mills_three_and_drains_once_per_opponent_multiplayer(self) -> None:
        state = _new_state(("A", "B", "C", "D"), starting_life=40)
        state.players["D"].in_game = False  # Eliminated player must not be affected.
        liliana = _add_card(
            state,
            object_id="lil-1",
            ref="LIL",
            name=LILIANA_NAME,
            owner="A",
            zone="battlefield",
            type_line="Legendary Planeswalker — Liliana",
            loyalty=4,
        )
        # Library bottom -> top: secret, swamp, zombie1, zombie2 (top 3: zombie2, zombie1, swamp).
        _add_card(state, object_id="lib-secret", ref="SEC", name="Secret Card", owner="A", zone="library", type_line="Sorcery")
        _add_card(state, object_id="lib-1", ref="SW", name="Swamp", owner="A", zone="library", type_line="Basic Land — Swamp")
        _add_card(state, object_id="lib-2", ref="Z1", name="Zombie One", owner="A", zone="library", type_line="Creature — Zombie")
        _add_card(state, object_id="lib-3", ref="Z2", name="Zombie Two", owner="A", zone="library", type_line="Creature — Shapeshifter", keywords=("Changeling",))

        sink = _TestSink(state)
        ok, reason = pay_loyalty_cost(sink, liliana, 1)
        self.assertTrue(ok, reason)
        self.assertEqual(liliana.counters["loyalty"], 5)
        # Once-per-turn loyalty rule (CR 606.3).
        ok2, reason2 = pay_loyalty_cost(sink, liliana, 1)
        self.assertFalse(ok2)
        self.assertEqual(reason2, "already_activated_this_turn")

        prep = MillConditionalSubtypeDrainChoiceHandler().prepare(
            sink,
            _make_stack_item("A", "LIL"),
            {"op": MILL_ZOMBIE_DRAIN_OP, "mill_count": 3, "subtype": "zombie"},
        )
        self.assertIsNone(prep.request)
        self.assertEqual(len(prep.preparation_intents), 1)
        res = execute_creation_intent(sink, prep.preparation_intents[0])

        # Two Zombies milled (regular + Changeling), still drains ONCE: -2 each in-game opp, +2 controller.
        self.assertEqual(res["milled_refs"], ["Z2", "Z1", "SW"])
        self.assertEqual(res["matching_milled_refs"], ["Z2", "Z1"])
        self.assertTrue(res["drain_triggered"])
        self.assertEqual(res["opponents_affected"], ["B", "C"])
        self.assertEqual(state.players["A"].life, 42)
        self.assertEqual(state.players["B"].life, 38)
        self.assertEqual(state.players["C"].life, 38)
        self.assertEqual(state.players["D"].life, 40)
        self.assertEqual(state.players["A"].zones["library"], ["lib-secret"])

    def test_plus_one_no_zombie_empty_library_and_replacement_exile(self) -> None:
        # Case 1: 0 Zombies milled -> no drain.
        s1 = _new_state(("A", "B"))
        _add_card(s1, object_id="c1", ref="C1", name="Swamp", owner="A", zone="library", type_line="Basic Land — Swamp")
        _add_card(s1, object_id="c2", ref="C2", name="Bear", owner="A", zone="library", type_line="Creature — Bear")
        res1 = execute_creation_intent(_TestSink(s1), MillConditionalSubtypeDrainIntent("A", "LIL"))
        self.assertEqual(res1["milled_refs"], ["C2", "C1"])
        self.assertFalse(res1["drain_triggered"])
        self.assertEqual(s1.players["A"].life, 40)
        self.assertEqual(s1.players["B"].life, 40)

        # Case 2: Empty library -> no error, no game loss, no drain (CR 704.5b).
        s2 = _new_state(("A", "B"))
        res2 = execute_creation_intent(_TestSink(s2), MillConditionalSubtypeDrainIntent("A", "LIL"))
        self.assertEqual(res2["milled_refs"], [])
        self.assertFalse(res2["drain_triggered"])
        self.assertTrue(s2.players["A"].in_game)
        self.assertEqual(s2.players["A"].life, 40)

        # Case 3: Replacement effect exiles milled cards (CR 701.17c) -> not counted as milled into graveyard.
        s3 = _new_state(("A", "B"))
        _add_card(s3, object_id="z1", ref="Z1", name="Zombie", owner="A", zone="library", type_line="Creature — Zombie")
        res3 = execute_creation_intent(
            _TestSink(s3, replace_mill_to_exile=True),
            MillConditionalSubtypeDrainIntent("A", "LIL"),
        )
        self.assertEqual(res3["milled_refs"], [])
        self.assertEqual(res3["replaced_refs"], ["Z1"])
        self.assertFalse(res3["drain_triggered"])
        self.assertEqual(s3.players["A"].life, 40)
        self.assertEqual(s3.players["B"].life, 40)
        self.assertEqual(s3.players["A"].zones["exile"], ["z1"])

        # Case 4: Mill amount replacement hook (CR 614.1a) increases milled cards.
        s4 = _new_state(("A", "B"))
        for idx in range(4):
            _add_card(
                s4,
                object_id=f"m-{idx}",
                ref=f"M{idx}",
                name="Zombie" if idx == 0 else "Swamp",
                owner="A",
                zone="library",
                type_line="Creature — Zombie" if idx == 0 else "Basic Land — Swamp",
            )
        res4 = execute_creation_intent(
            _TestSink(s4, mill_amount_override=4),
            MillConditionalSubtypeDrainIntent("A", "LIL"),
        )
        self.assertEqual(res4["mill_effective"], 4)
        self.assertEqual(len(res4["milled_refs"]), 4)
        self.assertTrue(res4["drain_triggered"])
        self.assertEqual(s4.players["A"].life, 42)
        self.assertEqual(s4.players["B"].life, 38)

    def test_plus_one_privacy_and_replay_hash_determinism(self) -> None:
        def _run() -> tuple[str, dict]:
            state = _new_state(("A", "B", "C"), starting_life=40)
            _add_card(state, object_id="hidden-top-4", ref="HIDDEN_SECRET", name="Hidden Tutor Target", owner="A", zone="library", type_line="Creature — Zombie")
            _add_card(state, object_id="m1", ref="M1", name="Swamp", owner="A", zone="library", type_line="Basic Land — Swamp")
            _add_card(state, object_id="m2", ref="M2", name="Ghoul", owner="A", zone="library", type_line="Creature — Zombie")
            _add_card(state, object_id="m3", ref="M3", name="Island", owner="A", zone="library", type_line="Basic Land — Island")
            sink = _TestSink(state)
            execute_creation_intent(sink, MillConditionalSubtypeDrainIntent("A", "LIL"))
            evt = next(e for e in state.events if e.code == MILL_ZOMBIE_DRAIN_EVENT)
            return authoritative_state_hash(state), evt.details

        hash1, details1 = _run()
        hash2, details2 = _run()
        self.assertEqual(hash1, hash2)
        self.assertEqual(details1, details2)
        # Unmilled library card must NEVER appear in public event details.
        self.assertNotIn("HIDDEN_SECRET", json.dumps(details1))

    def test_minus_two_shrinks_by_controlled_zombie_count_and_handles_fizzle(self) -> None:
        state = _new_state(("A", "B"))
        _add_card(state, object_id="z1", ref="Z1", name="Zombie", owner="A", zone="battlefield", type_line="Creature — Zombie")
        _add_card(state, object_id="z2", ref="Z2", name="Zombie Token", owner="A", zone="battlefield", type_line="Creature — Zombie", is_token=True)
        _add_card(state, object_id="z3", ref="Z3", name="Zombie Enchantment", owner="A", zone="battlefield", type_line="Kindred Enchantment — Zombie")
        _add_card(state, object_id="z-phased", ref="ZP", name="Phased Zombie", owner="A", zone="battlefield", type_line="Creature — Zombie", phased_out=True)
        _add_card(state, object_id="z-opp", ref="ZO", name="Opp Zombie", owner="B", zone="battlefield", type_line="Creature — Zombie")
        _add_card(state, object_id="z-gy", ref="ZG", name="GY Zombie", owner="A", zone="graveyard", type_line="Creature — Zombie")
        target = _add_card(state, object_id="t1", ref="BEAR", name="Bear", owner="B", zone="battlefield", type_line="Creature — Bear")

        sink = _TestSink(state)
        self.assertEqual(count_controlled_subtype_permanents(sink, "A", "zombie"), 3)

        handler = LoyaltySubtypeShrinkChoiceHandler()
        prep = handler.prepare(sink, _make_stack_item("A", "LIL"), {"op": LOYALTY_SUBTYPE_SHRINK_OP})
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertIn("BEAR", prep.request.choice.legal_refs)
        self.assertNotIn("ZG", prep.request.choice.legal_refs)
        self.assertNotIn("ZP", prep.request.choice.legal_refs)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, _make_stack_item("A", "LIL"), prep.continuation_effect, prep.request, {"target_ref": "ZG"})

        comp = handler.complete(sink, _make_stack_item("A", "LIL"), prep.continuation_effect, prep.request, {"target_ref": "BEAR"})
        res = execute_creation_intent(sink, comp.intents[0])
        self.assertFalse(res["fizzled"])
        self.assertEqual(res["x_value"], 3)
        self.assertEqual(res["power_delta"], -3)
        self.assertEqual(res["toughness_delta"], -3)
        self.assertEqual(target.annotations["eot_stat_mods"][-1]["power"], -3)

        # Fizzles if target leaves battlefield before resolution.
        res_fizzle = execute_creation_intent(sink, LoyaltySubtypeShrinkIntent("A", "LIL", "GONE"))
        self.assertTrue(res_fizzle["fizzled"])

    def test_minus_three_allows_zombie_cast_timing_mana_and_expiration(self) -> None:
        state = _new_state(("A", "B"))
        zombie_creature = _add_card(state, object_id="zc", ref="ZC", name="Gravecrawler", owner="A", zone="graveyard", type_line="Creature — Zombie")
        zombie_flash = _add_card(state, object_id="zf", ref="ZF", name="Flash Zombie", owner="A", zone="graveyard", type_line="Creature — Zombie", keywords=("Flash",))
        changeling = _add_card(state, object_id="ch", ref="CH", name="Changeling Outcast", owner="A", zone="graveyard", type_line="Creature — Shapeshifter", keywords=("Changeling",))

        sink = _TestSink(state)
        self.assertFalse(has_active_turn_subtype_graveyard_cast_grant(state, "A", "zombie"))
        self.assertIsNone(current_turn_subtype_graveyard_cast_permission(state, "A", zombie_creature, host_or_query=sink))

        prep = GrantTurnSubtypeGraveyardCastChoiceHandler().prepare(
            sink, _make_stack_item("A", "LIL"), {"op": TURN_SUBTYPE_GY_CAST_OP, "subtype": "zombie"}
        )
        execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertTrue(has_active_turn_subtype_graveyard_cast_grant(state, "A", "zombie"))

        perm = current_turn_subtype_graveyard_cast_permission(state, "A", zombie_creature, host_or_query=sink)
        self.assertIsNotNone(perm)
        self.assertFalse(perm["without_mana_cost"])
        self.assertFalse(perm["allow_land"])
        self.assertTrue(perm["requires_normal_timing"])

        # Normal sorcery timing for creature Zombie: allowed main phase empty stack with mana.
        self.assertEqual(
            can_cast_subtype_spell_from_graveyard_now(
                sink, zombie_creature, "A", "zombie", is_main_phase=True, stack_empty=True, has_priority=True, mana_available=1, mana_cost=1
            ),
            (True, "ok"),
        )
        # Rejected outside main phase or non-empty stack (no flash granted).
        self.assertEqual(
            can_cast_subtype_spell_from_graveyard_now(
                sink, zombie_creature, "A", "zombie", is_main_phase=False, stack_empty=True, has_priority=True, mana_available=1, mana_cost=1
            ),
            (False, "not_main_phase"),
        )
        self.assertEqual(
            can_cast_subtype_spell_from_graveyard_now(
                sink, zombie_creature, "A", "zombie", is_main_phase=True, stack_empty=False, has_priority=True, mana_available=1, mana_cost=1
            ),
            (False, "stack_not_empty"),
        )
        # Rejected without enough mana (costs are NOT waived).
        self.assertEqual(
            can_cast_subtype_spell_from_graveyard_now(
                sink, zombie_creature, "A", "zombie", is_main_phase=True, stack_empty=True, has_priority=True, mana_available=0, mana_cost=1
            ),
            (False, "insufficient_mana"),
        )
        # Intrinsic flash Zombie MAY be cast at instant speed on opponent's turn.
        state.active_player = "B"
        self.assertEqual(
            can_cast_subtype_spell_from_graveyard_now(
                sink, zombie_flash, "A", "zombie", is_main_phase=False, stack_empty=False, has_priority=True, mana_available=2, mana_cost=2
            ),
            (True, "ok"),
        )
        # Changeling counts as a Zombie card in graveyard (CR 702.73a).
        state.active_player = "A"
        self.assertEqual(
            can_cast_subtype_spell_from_graveyard_now(
                sink, changeling, "A", "zombie", is_main_phase=True, stack_empty=True, has_priority=True, mana_available=1, mana_cost=1
            ),
            (True, "ok"),
        )
        # Expires when turn advances.
        state.turn_sequence = 2
        self.assertFalse(has_active_turn_subtype_graveyard_cast_grant(state, "A", "zombie"))
        self.assertIsNone(current_turn_subtype_graveyard_cast_permission(state, "A", zombie_creature, host_or_query=sink))

    def test_minus_three_persists_after_source_dies_and_covers_later_zombies(self) -> None:
        state = _new_state(("A", "B"))
        liliana = _add_card(
            state,
            object_id="lil-3",
            ref="LIL3",
            name=LILIANA_NAME,
            owner="A",
            zone="battlefield",
            type_line="Legendary Planeswalker — Liliana",
            loyalty=3,
        )
        sink = _TestSink(state)
        # Paying -3 reduces Liliana from 3 to 0 -> SBA puts her in graveyard (CR 704.5i).
        ok, reason = pay_loyalty_cost(sink, liliana, -3)
        self.assertTrue(ok, reason)
        self.assertEqual(liliana.zone, "graveyard")
        self.assertEqual(liliana.counters["loyalty"], 0)

        # Cannot pay -3 again with 0 loyalty (or activate twice).
        ok_bad, _ = pay_loyalty_cost(sink, liliana, -3)
        self.assertFalse(ok_bad)

        # Ability still resolves and grants turn-duration permission.
        execute_creation_intent(sink, GrantTurnSubtypeGraveyardCastIntent("A", "LIL3"))
        # Zombie put into graveyard AFTER -3 resolved is still covered!
        later_zombie = _add_card(
            state,
            object_id="z-late",
            ref="ZLATE",
            name="Later Zombie",
            owner="A",
            zone="graveyard",
            type_line="Creature — Zombie",
        )
        self.assertEqual(
            can_cast_subtype_spell_from_graveyard_now(
                sink, later_zombie, "A", "zombie", is_main_phase=True, stack_empty=True, has_priority=True
            ),
            (True, "ok"),
        )

    def test_minus_three_rejects_non_zombie_lands_and_opponent_graveyard(self) -> None:
        state = _new_state(("A", "B"))
        non_zombie = _add_card(state, object_id="nz", ref="NZ", name="Elf", owner="A", zone="graveyard", type_line="Creature — Elf")
        zombie_land = _add_card(state, object_id="zl", ref="ZL", name="Zombie Land", owner="A", zone="graveyard", type_line="Kindred Land — Zombie")
        opp_zombie = _add_card(state, object_id="oz", ref="OZ", name="Opp Zombie", owner="B", zone="graveyard", type_line="Creature — Zombie")

        sink = _TestSink(state)
        execute_creation_intent(sink, GrantTurnSubtypeGraveyardCastIntent("A", "LIL"))

        self.assertEqual(
            can_cast_subtype_spell_from_graveyard_now(
                sink, non_zombie, "A", "zombie", is_main_phase=True, stack_empty=True, has_priority=True
            ),
            (False, "missing_subtype"),
        )
        self.assertEqual(
            can_cast_subtype_spell_from_graveyard_now(
                sink, zombie_land, "A", "zombie", is_main_phase=True, stack_empty=True, has_priority=True
            ),
            (False, "land_cannot_be_cast"),
        )
        self.assertEqual(
            can_cast_subtype_spell_from_graveyard_now(
                sink, opp_zombie, "A", "zombie", is_main_phase=True, stack_empty=True, has_priority=True
            ),
            (False, "not_your_graveyard"),
        )
        self.assertEqual(
            can_cast_subtype_spell_from_graveyard_now(
                sink, opp_zombie, "B", "zombie", is_main_phase=True, stack_empty=True, has_priority=True
            ),
            (False, "no_active_permission"),
        )
        self.assertIsNone(current_turn_subtype_graveyard_cast_permission(state, "A", non_zombie, host_or_query=sink))
        self.assertIsNone(current_turn_subtype_graveyard_cast_permission(state, "A", zombie_land, host_or_query=sink))
        self.assertIsNone(current_turn_subtype_graveyard_cast_permission(state, "A", opp_zombie, host_or_query=sink))


if __name__ == "__main__":
    unittest.main()
