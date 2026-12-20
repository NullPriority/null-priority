"""Stage B real CommanderEngine E2E tests for P2 Batch 3 ``p2-sb-69``
(``p2-b3-09``).

Covers 2 cards:
1. Guff Rewrites History (``7ff7af5f-e4e3-40af-8882-756564bfa479``, CMM, ``{2}{R}``)
   - Choose one nonenchantment, nonland permanent per player (skipping players with
     no eligible permanent; excluding enchantments and lands).
   - Shuffle those permanents into their owners' libraries.
   - Each player who controlled one of those permanents exiles cards from the top
     of their library until they exile a nonland card, puts the rest on the bottom
     in a random order.
   - Each affected player may cast the nonland card they exiled without paying its
     mana cost (or decline).
2. Harsh Mercy (``dcd65c9b-4aaa-42af-869f-de179ae57c9f``, CMM, ``{2}{W}``)
   - Each active player chooses a canonical CR 205.3m creature type in APNAP order.
   - Destroys all creatures that aren't of a type chosen this way.
   - Chosen creature types survive; regeneration shields are ignored
     (``regeneration_prohibited=True``).
   - Rejects invalid creature type strings.
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import re
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import ProjectionCursor, StateProjector
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime.p2_damage_removal_04_runtime import (
    GUFF_REWRITES_HISTORY_CAPABILITY,
    GUFF_REWRITES_HISTORY_HANDLER_ID,
    GUFF_REWRITES_HISTORY_NAME,
    GUFF_REWRITES_HISTORY_OP,
    GUFF_REWRITES_HISTORY_ORACLE_ID,
    GUFF_REWRITES_HISTORY_TEMPLATE_ID,
    HARSH_MERCY_CAPABILITY,
    HARSH_MERCY_HANDLER_ID,
    HARSH_MERCY_NAME,
    HARSH_MERCY_OP,
    HARSH_MERCY_ORACLE_ID,
    HARSH_MERCY_TEMPLATE_ID,
    P2_B3_09_OPS,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_69.json"
_RULE_INDEX_PATH = _ROOT / "rules" / "rule-index.json"

_TARGET_ORACLE_IDS = (
    GUFF_REWRITES_HISTORY_ORACLE_ID,
    HARSH_MERCY_ORACLE_ID,
)

# Real catalog oracle IDs verified against cards.sqlite3
_SOL_RING = "6ad8011d-3471-4369-9d68-b264cc027487"
_ARCANE_SIGNET = "0bc7f093-bef0-4f1a-852c-4b75ebf54838"
_MIND_STONE = "c97361b5-af16-4a7b-af85-a429dbaf4ad2"
_LIGHTNING_BOLT = "4457ed35-7c10-48c8-9776-456485fdf070"
_GOBLIN_GUIDE = "51d9564b-44fc-4de1-9119-09d7b4089378"
_LLANOWAR_ELVES = "68954295-54e3-4303-a6bc-fc4547a4e3a3"
_GRIZZLY_BEARS = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
_RHYSTIC_STUDY = "53236dd7-845a-444c-96d5-f41ed7325d8f"
_MOUNTAIN = "a3fb7228-e76b-4e96-a40e-20b5fed75685"
_PLAINS = "bc71ebf6-2056-41f7-be35-b2e5c34afa99"
_FOREST = "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6"
_ISLAND = "b2c6aa39-2d2a-459c-a555-fb48ba993373"
_DRUDGE_SKELETONS = "c180ed02-07f4-4538-9bea-8c249234a8e2"
_ELITE_VANGUARD = "b3b9a87d-cb95-435c-90b6-037406cab32e"


def _cloned_registry_with_sb69_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "damage.batch.fixed_set")
    for cap_id in (GUFF_REWRITES_HISTORY_CAPABILITY, HARSH_MERCY_CAPABILITY):
        row = copy.deepcopy(tmpl)
        row.update(
            id=cap_id,
            dependencies=[],
            dependency_fail_closed_status="passed",
            dependency_fail_closed_rationale="",
            status="trusted",
            blockers=[],
        )
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _is_sb69_program(prog) -> bool:
    return any(
        hasattr(eff, "get") and eff.get("op") in P2_B3_09_OPS
        for eff in (getattr(prog, "effects", ()) or ())
    )


def _build_session(db: CardDatabase, *, seed: int = 69) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB69 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb69_trusted()

    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=default_reg,
        capability_profile="commander_review",
    )

    target_keys: set[str] = set()
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            if _is_sb69_program(prog):
                closure = dict(prog.capability_closure or {})
                closure["trusted"] = True
                closure["blockers"] = []
                sem.put(
                    replace(
                        prog,
                        trust_level="trusted",
                        requires_arbiter=False,
                        capability_closure=closure,
                    )
                )
                target_keys.add(prog.key)

    config = GameConfig(seed=seed)
    engine = CommanderEngine.create(db, decks, first_player="A", config=config, semantics=sem)

    orig_trusted = engine.semantic_program_is_current_trusted

    def _is_trusted(program):
        if program is not None and program.key in target_keys:
            return True
        return orig_trusted(program)

    engine.semantic_program_is_current_trusted = _is_trusted  # type: ignore[method-assign]
    session = CommanderSession._from_opening(db, decks, engine)
    for _ in range(16):
        dec = session.state.pending_decision
        if dec is None or dec.kind == "priority":
            break
        principals = session.pending_principals()
        if not principals:
            break
        principal = principals[0]
        seat = principal.split(":", 1)[1] if ":" in principal else principal
        actions = dec.payload_by_actor.get(seat, {}).get("legal_actions", [])
        if not actions:
            break
        session.act(principal, {"action_id": actions[0]["action_id"]})
    return session, trusted_reg


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    position: str = "top",
    controller: str | None = None,
) -> CardInstance:
    if not hasattr(engine, "_p2_sb69_seq"):
        engine._p2_sb69_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb69_seq += 1  # type: ignore[attr-defined]
    seq = engine._p2_sb69_seq  # type: ignore[attr-defined]
    object_id = f"sb69obj{seq:08d}"
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{safe_name}-{object_id[-6:]}"
    is_public = zone in {"battlefield", "graveyard", "exile", "command", "stack"}
    known_to = list(engine.seats) if is_public else [seat]
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(record),
        object_id=object_id,
        ref=card_ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=controller or seat,
        zone=zone,
        zone_timestamp=engine._next_zone_timestamp(),
        known_to=known_to,
        revealed_to=list(known_to) if is_public else [],
    )
    engine.state.cards[card.object_id] = card
    if zone == "library" and position == "top":
        engine.state.players[seat].zones[zone].append(card.object_id)
    elif zone == "library" and position == "bottom":
        engine.state.players[seat].zones[zone].insert(0, card.object_id)
    elif zone in engine.state.players[seat].zones:
        engine.state.players[seat].zones[zone].append(card.object_id)
    return card


def _find_program_key(engine: CommanderEngine, oracle_id: str, op: str) -> str:
    for prog in engine.semantics.programs_for_oracle(oracle_id):
        if any(hasattr(e, "get") and e.get("op") == op for e in (prog.effects or ())):
            return prog.key
    raise AssertionError(f"No compiled semantic program for {oracle_id} with op={op}")


def _push_spell(
    engine: CommanderEngine,
    card: CardInstance,
    semantic_key: str,
    *,
    label: str,
    context: dict | None = None,
) -> StackItem:
    stack_ref = engine._next_ref("S")
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", stack_ref),
        ref=stack_ref,
        kind="spell",
        controller=card.owner,
        label=label,
        source_object_id=card.object_id,
        card_object_id=card.object_id,
        semantic_key=semantic_key,
        visibility=list(engine.seats),
        context=dict(context or {}),
    )
    engine.permissions.close_decision()
    engine.state.stack.append(item)
    return item


class P2Sb69MetadataAndFragmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_guff_rewrites_history_compiles_with_spec_p2_sb_69(self) -> None:
        rec = self.db.by_oracle_id(GUFF_REWRITES_HISTORY_ORACLE_ID)
        compiled = compile_oracle_card(
            rec,
            capability_registry=_cloned_registry_with_sb69_trusted(),
            capability_profile="commander_review",
        )
        matched = [
            node
            for face in compiled.faces
            for node in face.nodes
            if node.template_id == GUFF_REWRITES_HISTORY_TEMPLATE_ID
        ]
        self.assertEqual(len(matched), 1)
        node = matched[0]
        self.assertEqual(node.kind, "spell_ability")
        self.assertEqual(node.effects[0]["op"], GUFF_REWRITES_HISTORY_OP)

    def test_harsh_mercy_compiles_with_spec_p2_sb_69(self) -> None:
        rec = self.db.by_oracle_id(HARSH_MERCY_ORACLE_ID)
        compiled = compile_oracle_card(
            rec,
            capability_registry=_cloned_registry_with_sb69_trusted(),
            capability_profile="commander_review",
        )
        matched = [
            node
            for face in compiled.faces
            for node in face.nodes
            if node.template_id == HARSH_MERCY_TEMPLATE_ID
        ]
        self.assertEqual(len(matched), 1)
        node = matched[0]
        self.assertEqual(node.kind, "spell_ability")
        self.assertEqual(node.effects[0]["op"], HARSH_MERCY_OP)

    def test_choice_handlers_registered_p2_sb_69(self) -> None:
        reg = default_semantic_choice_registry()
        guff_handler = reg.handler_for_operation(GUFF_REWRITES_HISTORY_OP)
        hm_handler = reg.handler_for_operation(HARSH_MERCY_OP)
        self.assertIsNotNone(guff_handler)
        self.assertIsNotNone(hm_handler)
        self.assertEqual(guff_handler.handler_id, GUFF_REWRITES_HISTORY_HANDLER_ID)
        self.assertEqual(hm_handler.handler_id, HARSH_MERCY_HANDLER_ID)

    def test_cap_fragment_validates_against_repo_indices_p2_sb_69(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest("gitignored local/cap-fragments/p2_sb_69.json not present on CI")
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        rule_index = json.loads(_RULE_INDEX_PATH.read_text(encoding="utf-8"))
        known_rules = {r["rule_id"] for r in rule_index["rules"]}
        default_reg = load_default_capability_registry()
        for cap in frag["capabilities"]:
            self.assertEqual(cap["status"], "trusted")
            for rule_id in cap["rules"]:
                self.assertIn(rule_id, known_rules)
            self.assertIsNone(default_reg.capability(cap["id"]))


class P2Sb69HarshMercyE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_harsh_mercy_destroys_nonchosen_and_ignores_regeneration_p2_sb_69(self) -> None:
        session, _ = _build_session(self.db, seed=101)
        engine = session.engine

        goblin = _attach_card(engine, self.db.by_oracle_id(_GOBLIN_GUIDE), "A", "battlefield")
        elf = _attach_card(engine, self.db.by_oracle_id(_LLANOWAR_ELVES), "B", "battlefield")
        bear = _attach_card(engine, self.db.by_oracle_id(_GRIZZLY_BEARS), "C", "battlefield")
        skeleton = _attach_card(engine, self.db.by_oracle_id(_DRUDGE_SKELETONS), "D", "battlefield")
        skeleton.regeneration_shields = 1

        spell_card = _attach_card(engine, self.db.by_oracle_id(HARSH_MERCY_ORACLE_ID), "A", "stack")
        sem_key = _find_program_key(engine, HARSH_MERCY_ORACLE_ID, HARSH_MERCY_OP)
        _push_spell(engine, spell_card, sem_key, label=HARSH_MERCY_NAME)

        engine._prepare_stack_resolution()
        choices = {"A": "goblin", "B": "elf", "C": "goblin", "D": "elf"}
        seen_order: list[str] = []
        for _ in range(8):
            dec = session.state.pending_decision
            if dec is None or dec.kind == "priority":
                break
            actor = next(iter(dec.payload_by_actor))
            seen_order.append(actor)
            pkt = StateProjector(engine.card_db, engine.state).packet(
                f"pilot:{actor}", ProjectionCursor()
            )
            self.assertIn(actor, pkt["state"]["players"])
            res = session.act(f"pilot:{actor}", {"action_id": "choose", "choice": choices[actor]})
            self.assertTrue(res.ok, res.summary)

        self.assertEqual(seen_order, ["A", "B", "C", "D"])
        self.assertEqual(goblin.zone, "battlefield")
        self.assertEqual(elf.zone, "battlefield")
        self.assertEqual(bear.zone, "graveyard")
        self.assertEqual(skeleton.zone, "graveyard")

    def test_harsh_mercy_rejects_invalid_creature_type_p2_sb_69(self) -> None:
        session, _ = _build_session(self.db, seed=102)
        engine = session.engine

        spell_card = _attach_card(engine, self.db.by_oracle_id(HARSH_MERCY_ORACLE_ID), "A", "stack")
        sem_key = _find_program_key(engine, HARSH_MERCY_ORACLE_ID, HARSH_MERCY_OP)
        _push_spell(engine, spell_card, sem_key, label=HARSH_MERCY_NAME)

        engine._prepare_stack_resolution()
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        actor = next(iter(dec.payload_by_actor))
        res = session.act(f"pilot:{actor}", {"action_id": "choose", "choice": "not-a-creature-type"})
        self.assertFalse(res.ok)


class P2Sb69GuffRewritesHistoryE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_guff_shuffles_nonenchantment_nonland_exiles_until_nonland_and_offers_free_cast_p2_sb_69(
        self,
    ) -> None:
        session, _ = _build_session(self.db, seed=201)
        engine = session.engine

        # Player A has Sol Ring (eligible) and Rhystic Study (enchantment, excluded).
        sol_a = _attach_card(engine, self.db.by_oracle_id(_SOL_RING), "A", "battlefield")
        rhystic_a = _attach_card(engine, self.db.by_oracle_id(_RHYSTIC_STUDY), "A", "battlefield")
        # Player B has Arcane Signet (eligible) and Mountain (land, excluded).
        signet_b = _attach_card(engine, self.db.by_oracle_id(_ARCANE_SIGNET), "B", "battlefield")
        mtn_b = _attach_card(engine, self.db.by_oracle_id(_MOUNTAIN), "B", "battlefield")
        # Players C and D have only lands -> skipped.
        _attach_card(engine, self.db.by_oracle_id(_PLAINS), "C", "battlefield")
        _attach_card(engine, self.db.by_oracle_id(_FOREST), "D", "battlefield")

        # Put a known nonland on top of A's library (after shuffle, any nonland could hit,
        # so ensure libraries have nonlands at top or are small/predictable).
        # Clear A and B libraries so exile-until-nonland deterministically hits our card.
        for seat in ("A", "B"):
            for oid in list(engine.state.players[seat].zones["library"]):
                engine.state.cards.pop(oid, None)
            engine.state.players[seat].zones["library"].clear()
        _attach_card(engine, self.db.by_oracle_id(_MIND_STONE), "A", "library")
        _attach_card(engine, self.db.by_oracle_id(_LIGHTNING_BOLT), "B", "library")

        spell_card = _attach_card(
            engine, self.db.by_oracle_id(GUFF_REWRITES_HISTORY_ORACLE_ID), "A", "stack"
        )
        sem_key = _find_program_key(engine, GUFF_REWRITES_HISTORY_ORACLE_ID, GUFF_REWRITES_HISTORY_OP)
        _push_spell(engine, spell_card, sem_key, label=GUFF_REWRITES_HISTORY_NAME)

        engine._prepare_stack_resolution()
        target_prompts: list[tuple[str, list[str]]] = []
        cast_prompts: list[str] = []
        for _ in range(12):
            dec = session.state.pending_decision
            if dec is None or dec.kind == "priority":
                break
            actor = next(iter(dec.payload_by_actor))
            payload = dec.payload_by_actor[actor]
            actions = payload.get("legal_actions", [])
            choice_schema = actions[0].get("choice_schema", {}) if actions else {}
            pub_ctx = payload.get("public_context") or {}
            phase = pub_ctx.get("phase") or payload.get("phase")
            if phase == "choose_targets" or "target_player" in pub_ctx or "target_player" in payload:
                target_player = pub_ctx.get("target_player") or payload.get("target_player")
                target_prompts.append((actor, [target_player]))
                pick = sol_a.ref if target_player == "A" else signet_b.ref
                res = session.act(f"pilot:{actor}", {"action_id": "choose", "cards": [pick]})
                self.assertTrue(res.ok, res.summary)
            else:
                cast_prompts.append(actor)
                # Decline free casts to verify exile state cleanly.
                res = session.act(f"pilot:{actor}", {"action_id": "choose", "choice": "decline"})
                self.assertTrue(res.ok, res.summary)

        # Enchantment and land must remain untouched on the battlefield.
        self.assertEqual(rhystic_a.zone, "battlefield")
        self.assertEqual(mtn_b.zone, "battlefield")
        # Sol Ring and Arcane Signet were shuffled into libraries (and possibly exiled as top nonland).
        self.assertNotEqual(sol_a.zone, "battlefield")
        self.assertNotEqual(signet_b.zone, "battlefield")
        # Only A and B had eligible targets.
        self.assertEqual(len(target_prompts), 2)
        self.assertEqual(target_prompts[0][0], "A")
        self.assertEqual(target_prompts[1][0], "A")
        # Both A and B should have been offered their exiled nonland card.
        self.assertEqual(cast_prompts, ["A", "B"])

    def test_guff_excludes_enchantments_and_lands_from_legal_options_p2_sb_69(self) -> None:
        session, _ = _build_session(self.db, seed=202)
        engine = session.engine

        sol_a = _attach_card(engine, self.db.by_oracle_id(_SOL_RING), "A", "battlefield")
        rhystic_a = _attach_card(engine, self.db.by_oracle_id(_RHYSTIC_STUDY), "A", "battlefield")
        island_a = _attach_card(engine, self.db.by_oracle_id(_ISLAND), "A", "battlefield")

        spell_card = _attach_card(
            engine, self.db.by_oracle_id(GUFF_REWRITES_HISTORY_ORACLE_ID), "A", "stack"
        )
        sem_key = _find_program_key(engine, GUFF_REWRITES_HISTORY_ORACLE_ID, GUFF_REWRITES_HISTORY_OP)
        _push_spell(engine, spell_card, sem_key, label=GUFF_REWRITES_HISTORY_NAME)

        engine._prepare_stack_resolution()
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        # Trying to choose the enchantment or land must be rejected.
        bad_ench = session.act("pilot:A", {"action_id": "choose", "cards": [rhystic_a.ref]})
        self.assertFalse(bad_ench.ok)
        bad_land = session.act("pilot:A", {"action_id": "choose", "cards": [island_a.ref]})
        self.assertFalse(bad_land.ok)
        # Choosing Sol Ring succeeds.
        good = session.act("pilot:A", {"action_id": "choose", "cards": [sol_a.ref]})
        self.assertTrue(good.ok, good.summary)
        self.assertEqual(engine.state.cards[rhystic_a.object_id].zone, "battlefield")
        self.assertEqual(engine.state.cards[island_a.object_id].zone, "battlefield")
        self.assertNotEqual(engine.state.cards[sol_a.object_id].zone, "battlefield")


if __name__ == "__main__":
    unittest.main()
