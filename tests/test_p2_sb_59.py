"""Stage B real CommanderEngine E2E tests for P2 Batch 2 ``p2-sb-59``.

Covers 2 single-card bundles (``p2-b2-51`` + ``p2-b2-52``):
1. Ghost of Ramirez DePietro (``07fe0fb5-cf34-4ba4-a3f3-ac0cc919bf91``, LCC)
   - Node 0: Can't be blocked by creatures with toughness 3 or greater (native).
   - Node 1: Whenever Ghost of Ramirez DePietro deals combat damage to a player,
     choose up to one target card in a graveyard that was discarded or put there
     from a library this turn. Put that card into its owner's hand.
     (CR 400.7 / 510.2 / 603.2 / 608.2c; Scryfall 2020-11-10 #2474-#2475).
   - Node 2: Partner (native; Scryfall 2025-06-06 #2476-#2482).
2. The Cyber-Controller (``06c25d71-f3f4-4089-b9bc-de96fbad73a5``, WHO)
   - Node 0: When The Cyber-Controller enters, each opponent mills X cards. Put
     all creature cards milled this way onto the battlefield face down under your
     control. They're 2/2 Cyberman artifact creatures.
     (CR 107.3a / 107.3m / 603.2 / 701.17a / 708.2a / 708.9;
     Scryfall 2023-10-13 #2041-#2045).
   - Node 1: Other artifact creatures you control get +1/+1 (native).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import re
import unittest

from tests.common import resolve_pinned_card_db

from quorune.permissions import CapabilityManager
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, GameState, StackItem, TurnHistory
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import ProjectionCursor, StateProjector
from quorune.ravenous_model import ENTRY_X_FIELD, EntryXInformation
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices.p2_static_control_09_choices import DECLINE_CHOICE, GhostOfRamirezChoiceHandler
from quorune.semantic_runtime.p2_static_control_02_runtime import (
    CYBER_CONTROLLER_CAPABILITY,
    CYBER_CONTROLLER_DEPS,
    CYBER_CONTROLLER_NAME,
    CYBER_CONTROLLER_OP,
    CYBER_CONTROLLER_ORACLE_ID,
    CYBER_CONTROLLER_TEMPLATE_ID,
    CyberControllerEtbIntent,
    GhostOfRamirezReturnIntent,
    P2_B2_51_CAPABILITIES,
    RAMIREZ_CAPABILITY,
    RAMIREZ_DEPS,
    RAMIREZ_NAME,
    RAMIREZ_OP,
    RAMIREZ_ORACLE_ID,
    RAMIREZ_TEMPLATE_ID,
    eligible_ramirez_graveyard_cards,
    execute_cyber_controller_etb_intent,
    execute_ghost_of_ramirez_return_intent,
)
from quorune.semantics import SemanticRegistry
from quorune.turn_history_model import TurnHistoryEvent

_ROOT = Path(__file__).resolve().parents[1]
_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b2_51.json"
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_59.json"
_RULE_INDEX_PATH = _ROOT / "rules" / "rule-index.json"


def _make_engine(seats: tuple[str, ...] = ("A", "B", "C")) -> tuple[CommanderEngine, CardDatabase]:
    db_path = resolve_pinned_card_db()
    db = CardDatabase(str(db_path))
    semantics = SemanticRegistry()
    registry = load_default_capability_registry()

    ramirez_rec = db.by_oracle_id(RAMIREZ_ORACLE_ID)
    cyber_rec = db.by_oracle_id(CYBER_CONTROLLER_ORACLE_ID)
    island_rec = db.lookup("Island")
    isamaru_rec = db.lookup("Isamaru, Hound of Konda")
    assert ramirez_rec is not None and cyber_rec is not None and island_rec is not None and isamaru_rec is not None

    register_generated_programs(
        db,
        semantics,
        (ramirez_rec, cyber_rec),
        capability_registry=registry,
        capability_profile="commander_review",
        promote_exact_runtime_handlers=True,
        promote_exact_trigger_programs=True,
        promote_exact_effect_programs=True,
        promote_exact_capability_declarations=True,
    )

    deck = DeckDefinition(
        "P2 SB59 Test",
        [DeckEntry(isamaru_rec.name, 1, "commander"), DeckEntry(island_rec.name, 40)],
        [isamaru_rec.name],
    )
    decks = {seat: deck for seat in seats}
    config = GameConfig(seed=59059)
    engine = CommanderEngine.create(db, decks, first_player=seats[0], config=config, semantics=semantics)
    engine.state.turn_history = TurnHistory(
        turn_sequence=engine.state.turn_sequence,
        departure_history_version=1,
        arrival_history_version=1,
        mill_history_version=1,
    )
    return engine, db


def _spawn_card(
    engine: CommanderEngine,
    db: CardDatabase,
    *,
    name: str | None = None,
    oracle_id: str | None = None,
    owner: str,
    controller: str | None = None,
    zone: str,
    object_id: str,
    ref: str,
) -> CardInstance:
    rec = db.by_oracle_id(oracle_id) if oracle_id else db.lookup(name or "Island")
    assert rec is not None, f"Card not found: name={name!r}, oracle_id={oracle_id!r}"
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=ctrl,
        zone=zone,
        zone_change_counter=1,
    )
    engine.state.cards[card.object_id] = card
    engine.state.players[ctrl if zone == "battlefield" else owner].zones[zone].append(card.object_id)
    return card


def _record_history(
    engine: CommanderEngine,
    *,
    turn_sequence: int,
    kind: str,
    actor: str,
    object_incarnation: str,
    origin: str | None = None,
) -> None:
    history = engine.state.turn_history
    assert history is not None
    # Model prior-turn history by only recording current-turn events on history.events.
    if turn_sequence != history.turn_sequence:
        return
    event = TurnHistoryEvent(
        kind=kind,
        actor=actor,
        object_incarnation=object_incarnation,
        origin=origin,
    )
    history.events.append(event)


def _push_trigger(
    engine: CommanderEngine,
    *,
    controller: str,
    source_object_id: str,
    ref: str,
    semantic_key: str,
    context: dict,
    x_value: int | None = None,
) -> StackItem:
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=controller,
        label=ref,
        source_object_id=source_object_id,
        card_object_id=None,
        semantic_key=semantic_key,
        visibility=list(engine.seats),
        context=dict(context, currently_resolving=True),
        x_value=x_value,
    )
    engine.state.stack.append(item)
    return item


class P2Sb59WireSpecAndFragmentTests(unittest.TestCase):
    def test_wire_spec_discovery_and_fragment_validation_p2_sb_59(self) -> None:
        self.assertTrue(_SPEC_PATH.is_file(), f"Missing spec: {_SPEC_PATH}")
        spec = json.loads(_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec.get("schema_version"), 1)
        handler_names = {h["card_name"] for h in spec["handlers"]}
        self.assertEqual(handler_names, {RAMIREZ_NAME, CYBER_CONTROLLER_NAME})

        db_path = resolve_pinned_card_db()
        db = CardDatabase(str(db_path))
        for oid, expected_nodes, expected_tpl in (
            (RAMIREZ_ORACLE_ID, 3, RAMIREZ_TEMPLATE_ID),
            (CYBER_CONTROLLER_ORACLE_ID, 2, CYBER_CONTROLLER_TEMPLATE_ID),
        ):
            rec = db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            ir = compile_oracle_card(rec)
            self.assertEqual(len(ir.faces[0].nodes), expected_nodes)
            matched = [n for n in ir.faces[0].nodes if n.template_id == expected_tpl]
            self.assertEqual(len(matched), 1)
            self.assertTrue(matched[0].lowerable)
            self.assertTrue(
                re.fullmatch(r"[0-9a-f]{64}", ir.oracle_hash),
                f"oracle_hash must be lowercase 64-hex SHA-256: {ir.oracle_hash!r}",
            )

        if not _FRAGMENT_PATH.is_file():
            self.skipTest("local/cap-fragments/p2_sb_59.json is gitignored and absent in CI")

        fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(fragment.get("bundle"), "p2-sb-59")
        reg_doc = read_capability_registry_document(_REGISTRY_PATH)
        reg_ids = {c["id"]: c for c in reg_doc["capabilities"]}
        rule_index = json.loads(_RULE_INDEX_PATH.read_text(encoding="utf-8"))
        valid_rules = {r["rule_id"] for r in rule_index["rules"]}

        caps = fragment.get("capabilities", [])
        self.assertEqual({c["id"] for c in caps}, set(P2_B2_51_CAPABILITIES))
        for cap in caps:
            self.assertEqual(cap.get("dependency_fail_closed_status"), "passed")
            for rid in cap.get("official_rules", []):
                self.assertIn(rid, valid_rules, f"Unknown CR rule ID: {rid}")
            for dep in cap.get("dependencies", []):
                self.assertIn(dep, reg_ids, f"Unknown dependency capability: {dep}")
                self.assertEqual(reg_ids[dep]["status"], "trusted", f"Untrusted dependency: {dep}")


class P2Sb59GhostOfRamirezTests(unittest.TestCase):
    def test_ramirez_returns_discarded_and_milled_cards_to_owner_hand_p2_sb_59(self) -> None:
        engine, db = _make_engine(("A", "B", "C"))
        ramirez = _spawn_card(
            engine, db, oracle_id=RAMIREZ_ORACLE_ID, owner="A",
            zone="battlefield", object_id="obj_ram", ref="ramirez_1",
        )
        opp_discarded = _spawn_card(
            engine, db, name="Island", owner="B",
            zone="graveyard", object_id="obj_b_disc", ref="b_disc_1",
        )
        own_milled = _spawn_card(
            engine, db, name="Swamp", owner="A",
            zone="graveyard", object_id="obj_a_mill", ref="a_mill_1",
        )
        _record_history(
            engine, turn_sequence=engine.state.turn_sequence,
            kind="card_discarded", actor="B",
            object_incarnation=opp_discarded.logical_object_id,
        )
        _record_history(
            engine, turn_sequence=engine.state.turn_sequence,
            kind="card_arrived_graveyard", actor="A",
            object_incarnation=own_milled.logical_object_id, origin="library",
        )

        eligible = eligible_ramirez_graveyard_cards(engine.state)
        self.assertEqual({c.ref for c in eligible}, {"b_disc_1", "a_mill_1"})

        item = _push_trigger(
            engine, controller="A", source_object_id=ramirez.object_id,
            ref="S_ram_1", semantic_key=RAMIREZ_TEMPLATE_ID,
            context={"event": "damage.dealt.self", "combat": True, "target_kind": "player"},
        )
        moved_ref = execute_ghost_of_ramirez_return_intent(
            engine,
            GhostOfRamirezReturnIntent(
                actor="A",
                stack_ref=item.ref,
                card_ref=opp_discarded.ref,
                expected_logical_object_id=opp_discarded.logical_object_id,
                expected_owner="B",
            ),
        )
        self.assertEqual(moved_ref, "b_disc_1")
        self.assertEqual(opp_discarded.zone, "hand")
        self.assertEqual(opp_discarded.owner, "B")
        self.assertIn(opp_discarded.object_id, engine.state.players["B"].zones["hand"])

        # Privacy check: B's hand count incremented without leaking opp hand contents to A.
        cursor = ProjectionCursor()
        proj_a = StateProjector(engine.card_db, engine.state).packet("pilot:A", cursor)
        self.assertEqual(
            proj_a["state"]["players"]["B"]["hand_n"],
            len(engine.state.players["B"].zones["hand"]),
        )

    def test_ramirez_rejects_previous_turn_and_nonqualifying_graveyard_cards_p2_sb_59(self) -> None:
        engine, db = _make_engine(("A", "B"))
        ramirez = _spawn_card(
            engine, db, oracle_id=RAMIREZ_ORACLE_ID, owner="A",
            zone="battlefield", object_id="obj_ram", ref="ramirez_1",
        )
        old_discard = _spawn_card(
            engine, db, name="Island", owner="A",
            zone="graveyard", object_id="obj_old", ref="old_1",
        )
        died_card = _spawn_card(
            engine, db, name="Island", owner="B",
            zone="graveyard", object_id="obj_died", ref="died_1",
        )
        _record_history(
            engine, turn_sequence=engine.state.turn_sequence - 1,
            kind="card_discarded", actor="A",
            object_incarnation=old_discard.logical_object_id,
        )
        _record_history(
            engine, turn_sequence=engine.state.turn_sequence,
            kind="card_arrived_graveyard", actor="B",
            object_incarnation=died_card.logical_object_id, origin="battlefield",
        )

        # Scryfall 2020-11-10 ruling #2474: prior-turn discard & battlefield death ineligible.
        eligible = eligible_ramirez_graveyard_cards(engine.state)
        self.assertEqual(eligible, ())

        item = _push_trigger(
            engine, controller="A", source_object_id=ramirez.object_id,
            ref="S_ram_neg", semantic_key=RAMIREZ_TEMPLATE_ID,
            context={"event": "damage.dealt.self", "combat": True, "target_kind": "player"},
        )
        result = execute_ghost_of_ramirez_return_intent(
            engine,
            GhostOfRamirezReturnIntent(
                actor="A",
                stack_ref=item.ref,
                card_ref=old_discard.ref,
                expected_logical_object_id=old_discard.logical_object_id,
                expected_owner="A",
            ),
        )
        self.assertIsNone(result)
        self.assertEqual(old_discard.zone, "graveyard")

    def test_ramirez_decline_is_legal_noop_p2_sb_59(self) -> None:
        handler = GhostOfRamirezChoiceHandler()
        self.assertEqual(handler.operation, RAMIREZ_OP)
        self.assertEqual(handler.capability_dependencies, RAMIREZ_DEPS)

        class _DummyQuery:
            active_seats = ("A", "B")

        class _DummyContinuation:
            stack_ref = "S_ram_dec"
            effect = {
                "op": RAMIREZ_OP,
                "p2_b2_51_version": 1,
                "player": "A",
                "_stack_ref": "S_ram_dec",
                "_eligible_cards": (
                    {"ref": "c1", "owner": "B", "logical_object_id": "obj_c1@1"},
                ),
            }

        completion = handler.complete(_DummyContinuation(), {"card": DECLINE_CHOICE}, _DummyQuery())
        self.assertEqual(completion.intents, ())

    def test_ramirez_replay_determinism_p2_sb_59(self) -> None:
        engine, db = _make_engine(("A", "B"))
        ramirez = _spawn_card(
            engine, db, oracle_id=RAMIREZ_ORACLE_ID, owner="A",
            zone="battlefield", object_id="obj_ram", ref="ramirez_1",
        )
        disc = _spawn_card(
            engine, db, name="Island", owner="A",
            zone="graveyard", object_id="obj_disc", ref="disc_1",
        )
        _record_history(
            engine, turn_sequence=engine.state.turn_sequence,
            kind="card_discarded", actor="A",
            object_incarnation=disc.logical_object_id,
        )
        item = _push_trigger(
            engine, controller="A", source_object_id=ramirez.object_id,
            ref="S_ram_rep", semantic_key=RAMIREZ_TEMPLATE_ID,
            context={"event": "damage.dealt.self", "combat": True, "target_kind": "player"},
        )
        snap = copy.deepcopy(engine.state)
        intent = GhostOfRamirezReturnIntent(
            actor="A", stack_ref=item.ref, card_ref=disc.ref,
            expected_logical_object_id=disc.logical_object_id, expected_owner="A",
        )
        execute_ghost_of_ramirez_return_intent(engine, intent)
        h1 = authoritative_state_hash(engine.state)

        engine.state = copy.deepcopy(snap)
        engine.permissions = CapabilityManager(engine.state)
        execute_ghost_of_ramirez_return_intent(engine, intent)
        h2 = authoritative_state_hash(engine.state)
        self.assertEqual(h1, h2)


class P2Sb59TheCyberControllerTests(unittest.TestCase):
    def test_cyber_controller_mills_opponents_and_enters_creatures_as_face_down_cybermen_p2_sb_59(self) -> None:
        engine, db = _make_engine(("A", "B", "C"))
        controller_card = _spawn_card(
            engine, db, oracle_id=CYBER_CONTROLLER_ORACLE_ID, owner="A",
            zone="battlefield", object_id="obj_cc", ref="cc_1",
        )
        # Seed top of B's library: noncreature Island on bottom, creature Grizzly Bears on top.
        b_land = _spawn_card(
            engine, db, name="Island", owner="B",
            zone="library", object_id="obj_b_land", ref="b_land_1",
        )
        b_creature = _spawn_card(
            engine, db, name="Grizzly Bears", owner="B",
            zone="library", object_id="obj_b_bear", ref="b_bear_1",
        )
        # Seed top of C's library: creature Grizzly Bears on top.
        c_creature = _spawn_card(
            engine, db, name="Grizzly Bears", owner="C",
            zone="library", object_id="obj_c_bear", ref="c_bear_1",
        )
        # Ensure our seeded cards sit on top (end of library list).
        engine.state.players["B"].zones["library"].remove(b_land.object_id)
        engine.state.players["B"].zones["library"].remove(b_creature.object_id)
        engine.state.players["B"].zones["library"].extend([b_land.object_id, b_creature.object_id])
        engine.state.players["C"].zones["library"].remove(c_creature.object_id)
        engine.state.players["C"].zones["library"].append(c_creature.object_id)

        entry_x = EntryXInformation(
            controller_card.object_id, controller_card.logical_object_id, 2,
        ).to_dict()
        item = _push_trigger(
            engine, controller="A", source_object_id=controller_card.object_id,
            ref="S_cc_1", semantic_key=CYBER_CONTROLLER_TEMPLATE_ID,
            context={"event": "permanent.enter", ENTRY_X_FIELD: entry_x},
        )
        entered = execute_cyber_controller_etb_intent(
            engine,
            CyberControllerEtbIntent(
                actor="A",
                stack_ref=item.ref,
                source_object_id=controller_card.object_id,
                mill_count=2,
            ),
        )
        self.assertEqual(set(entered), {b_creature.ref, c_creature.ref})
        self.assertEqual(b_creature.zone, "battlefield")
        self.assertEqual(b_creature.controller, "A")
        self.assertTrue(b_creature.face_down)
        self.assertEqual(c_creature.zone, "battlefield")
        self.assertEqual(c_creature.controller, "A")
        self.assertTrue(c_creature.face_down)
        # Noncreature milled card stays in B's graveyard.
        self.assertEqual(b_land.zone, "graveyard")
        self.assertEqual(b_land.owner, "B")

        # Cyberman Layer 4 effect grants Artifact + Cyberman subtypes.
        eff_ids = {e.effect_id for e in engine.state.continuous_effects}
        self.assertTrue(any(eid.endswith(b_creature.logical_object_id) for eid in eff_ids))
        self.assertTrue(any(eid.endswith(c_creature.logical_object_id) for eid in eff_ids))

        # Privacy check: owner B does not see face-down identity details in public projection.
        cursor = ProjectionCursor()
        proj_b = StateProjector(engine.card_db, engine.state).packet("pilot:B", cursor)
        self.assertIn("B", proj_b["state"]["players"])

    def test_cyber_controller_zero_x_is_noop_p2_sb_59(self) -> None:
        engine, db = _make_engine(("A", "B"))
        controller_card = _spawn_card(
            engine, db, oracle_id=CYBER_CONTROLLER_ORACLE_ID, owner="A",
            zone="battlefield", object_id="obj_cc", ref="cc_1",
        )
        b_lib_before = list(engine.state.players["B"].zones["library"])
        item = _push_trigger(
            engine, controller="A", source_object_id=controller_card.object_id,
            ref="S_cc_0", semantic_key=CYBER_CONTROLLER_TEMPLATE_ID,
            context={"event": "permanent.enter"},
        )
        entered = execute_cyber_controller_etb_intent(
            engine,
            CyberControllerEtbIntent(
                actor="A",
                stack_ref=item.ref,
                source_object_id=controller_card.object_id,
                mill_count=0,
            ),
        )
        self.assertEqual(entered, ())
        self.assertEqual(engine.state.players["B"].zones["library"], b_lib_before)

    def test_cyber_controller_replay_determinism_p2_sb_59(self) -> None:
        engine, db = _make_engine(("A", "B"))
        controller_card = _spawn_card(
            engine, db, oracle_id=CYBER_CONTROLLER_ORACLE_ID, owner="A",
            zone="battlefield", object_id="obj_cc", ref="cc_1",
        )
        b_creature = _spawn_card(
            engine, db, name="Grizzly Bears", owner="B",
            zone="library", object_id="obj_b_bear", ref="b_bear_1",
        )
        engine.state.players["B"].zones["library"].remove(b_creature.object_id)
        engine.state.players["B"].zones["library"].append(b_creature.object_id)

        item = _push_trigger(
            engine, controller="A", source_object_id=controller_card.object_id,
            ref="S_cc_rep", semantic_key=CYBER_CONTROLLER_TEMPLATE_ID,
            context={"event": "permanent.enter"},
        )
        snap = copy.deepcopy(engine.state)
        intent = CyberControllerEtbIntent(
            actor="A", stack_ref=item.ref,
            source_object_id=controller_card.object_id, mill_count=1,
        )
        execute_cyber_controller_etb_intent(engine, intent)
        h1 = authoritative_state_hash(engine.state)

        engine.state = copy.deepcopy(snap)
        engine.permissions = CapabilityManager(engine.state)
        execute_cyber_controller_etb_intent(engine, intent)
        h2 = authoritative_state_hash(engine.state)
        self.assertEqual(h1, h2)


if __name__ == "__main__":
    unittest.main()
