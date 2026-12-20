"""Stage B real CommanderEngine E2E tests for P2 Bundles ``p2-b2-43`` & ``p2-b2-44`` (``p2-sb-55``).

Covers 2 single-card bundles:
1. Bygone Marvels (``494dc919-e429-491b-b19b-5037499e2dd6``, ``{G}{G}``, Sorcery)
   - Descend 8 intervening "if" checked at cast and resolution (CR 603.4, Scryfall 2023-11-10).
   - Copies spell twice onto stack with optional retargeting (CR 707.10c).
   - Countered original spell still produces 2 copies via LKI (Scryfall 2023-11-10).
   - Resolving original exiles itself; fizzling original goes to graveyard (CR 608.2b).
   - Copies cease to exist on resolution instead of becoming exiled cards.
2. Adipose Offspring (``1e21e57e-3bc9-41a8-9746-57b583a5ad63``, ``{3}{W}``, Creature — Alien, 2/2)
   - Emerge {5}{W} reduces generic mana only, never {W} (CR 702.119a).
   - Normal ETB creates 1 2/2 white Alien creature token.
   - Emerged ETB creates X 2/2 white Alien creature tokens (X = sacrificed creature's toughness).
   - Emerged with toughness 0 creates 0 tokens.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import re
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase, CardRecord
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.permissions import CapabilityManager
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.p2_b2_43_runtime import (
    ADIPOSE_ETB_CAPABILITY,
    ADIPOSE_ETB_DEPS,
    ADIPOSE_ETB_OP,
    ADIPOSE_ORACLE_ID,
    BYGONE_DESCEND_COPY_CAPABILITY,
    BYGONE_DESCEND_COPY_DEPS,
    BYGONE_DESCEND_COPY_OP,
    BYGONE_NAME,
    BYGONE_ORACLE_ID,
    AdiposeOffspringEtbIntent,
    BygoneMarvelsDescendCopyIntent,
    P2_B2_43_OPS,
    adipose_offspring_emerge_cost,
    bind_p2_b2_43_effect,
    bygone_marvels_descend_8_met,
    bygone_marvels_permanent_cards_in_graveyard,
    execute_p2_b2_43_intent,
    is_legal_bygone_marvels_target,
    pay_adipose_offspring_emerge_cost,
    resolve_adipose_offspring_spell_item,
    resolve_bygone_marvels_spell_item,
)

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_55.json"
_RULE_INDEX_PATH = _ROOT / "rules" / "rule-index.json"


def _cloned_registry_with_sb55_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_definition")
    for cap_id, deps in (
        (BYGONE_DESCEND_COPY_CAPABILITY, list(BYGONE_DESCEND_COPY_DEPS)),
        (ADIPOSE_ETB_CAPABILITY, list(ADIPOSE_ETB_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(
            id=cap_id,
            dependencies=deps,
            dependency_fail_closed_status="passed",
            dependency_fail_closed_rationale="",
            status="trusted",
            blockers=[],
        )
        raw["capabilities"].append(row)
    return CapabilityRegistry.from_dict(raw)


def _make_engine(seats: tuple[str, ...] = ("A", "B")) -> CommanderEngine:
    db = CardDatabase(resolve_pinned_card_db())
    decks = {
        seat: DeckDefinition(
            name=f"Deck-{seat}",
            commanders=(DeckEntry(name="Forest", quantity=1),),
            maindeck=(DeckEntry(name="Forest", quantity=99),),
        )
        for seat in seats
    }
    config = GameConfig(seats=seats, seed=20261220)
    engine = CommanderEngine(db, decks, config=config)
    engine.setup()
    return engine


def _attach_card(
    engine: CommanderEngine,
    name_or_oid: str,
    seat: str,
    zone: str,
    *,
    by_oid: bool = False,
    ref: str | None = None,
) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    object_id = ref or f"{seat}-{zone}-{len(engine.state.cards) + 1}"
    card_ref = ref or object_id
    is_public = zone in ("battlefield", "graveyard", "exile", "stack", "command")
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(record),
        object_id=object_id,
        ref=card_ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone=zone,
        is_token=False,
        known_to=list(engine.seats) if is_public else [seat],
    )
    engine.state.cards[object_id] = card
    engine.state.players[seat].zones.setdefault(zone, []).append(object_id)
    return card


def _add_gy_permanents(engine: CommanderEngine, seat: str, count: int, prefix: str = "perm") -> list[str]:
    refs: list[str] = []
    for i in range(count):
        card = _attach_card(engine, "Forest", seat, "graveyard", ref=f"{seat}-{prefix}-{i}")
        refs.append(card.object_id)
    return refs


class P2Sb55WireSpecAndFragmentTests(unittest.TestCase):
    def test_wire_spec_and_registries_p2_sb_55(self) -> None:
        handlers = {h.operation for h in default_semantic_handler_registry().handlers}
        self.assertTrue(P2_B2_43_OPS.issubset(handlers))
        choices = {h.operation for h in default_semantic_choice_registry().handlers}
        self.assertIn(BYGONE_DESCEND_COPY_OP, choices)

        reg = _cloned_registry_with_sb55_trusted()
        db = CardDatabase(resolve_pinned_card_db())
        for oid, expected_op in (
            (BYGONE_ORACLE_ID, BYGONE_DESCEND_COPY_OP),
            (ADIPOSE_ORACLE_ID, ADIPOSE_ETB_OP),
        ):
            rec: CardRecord = db.by_oracle_id(oid)
            ir = compile_oracle_card(rec, capability_registry=reg)
            ops = [
                eff.get("op")
                for face in ir.faces
                for node in face.nodes
                for eff in (node.effects or ())
                if isinstance(eff, dict)
            ]
            self.assertIn(expected_op, ops)

    def test_cap_fragment_schema_and_rules_p2_sb_55(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest("local/cap-fragments/p2_sb_55.json absent (gitignored local artifact)")
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        ri = json.loads(_RULE_INDEX_PATH.read_text(encoding="utf-8"))
        valid_rules = {str(r["rule_id"]) for r in ri["rules"]}
        sha_re = re.compile(r"^[0-9a-f]{64}$")
        self.assertTrue(frag["capabilities"])
        for cap in frag["capabilities"]:
            self.assertEqual(cap["dependency_fail_closed_status"], "passed")
            self.assertEqual(cap["status"], "tested")
            for r in cap["official_rules"]:
                self.assertIn(r, valid_rules)
            self.assertFalse(sha_re.match(cap["id"]))


class P2Sb55BygoneMarvelsTests(unittest.TestCase):
    def test_descend_8_copies_twice_and_retargets_p2_sb_55(self) -> None:
        engine = _make_engine(("A", "B", "C"))
        perms = _add_gy_permanents(engine, "A", 8, prefix="p")
        nonperm = _attach_card(engine, "Opt", "A", "graveyard", ref="A-inst-0")
        self.assertEqual(
            len(bygone_marvels_permanent_cards_in_graveyard(engine.state, "A", card_db=engine.card_db)),
            8,
        )
        self.assertTrue(bygone_marvels_descend_8_met(engine.state, "A", card_db=engine.card_db))
        self.assertFalse(
            is_legal_bygone_marvels_target(engine.state, "A", nonperm.object_id, card_db=engine.card_db)
        )

        spell_card = _attach_card(engine, BYGONE_ORACLE_ID, "A", "stack", by_oid=True, ref="A-bm")
        orig_item = StackItem(
            stack_id="stack-bm", ref="stack-bm", kind="spell", controller="A",
            label=BYGONE_NAME, card_object_id=spell_card.object_id, source_object_id=spell_card.object_id,
            targets=[perms[0]],
        )
        engine.state.stack.append(orig_item)
        intent = BygoneMarvelsDescendCopyIntent(
            actor="A",
            stack_ref="trig-bm",
            source_stack_ref="stack-bm",
            original_targets=(perms[0],),
            copy_targets=(perms[1], perms[2]),
        )
        _, res = execute_p2_b2_43_intent(engine, intent)
        self.assertEqual(res["copied"], 2)
        self.assertEqual(len(engine.state.stack), 3)
        self.assertEqual(engine.state.stack[-1].targets, [perms[2]])
        self.assertEqual(engine.state.stack[-2].targets, [perms[1]])

    def test_descend_below_8_at_cast_or_resolution_does_not_copy_p2_sb_55(self) -> None:
        engine = _make_engine()
        perms = _add_gy_permanents(engine, "A", 7, prefix="p")
        _attach_card(engine, "Cultivate", "A", "graveyard", ref="A-sorc")
        self.assertFalse(bygone_marvels_descend_8_met(engine.state, "A", card_db=engine.card_db))
        intent = BygoneMarvelsDescendCopyIntent(
            actor="A",
            stack_ref="trig-bm",
            source_stack_ref="stack-bm",
            original_targets=(perms[0],),
            copy_targets=(perms[1], perms[2]),
        )
        _, res = execute_p2_b2_43_intent(engine, intent)
        self.assertEqual(res["copied"], 0)
        self.assertEqual(res["reason"], "descend_8_not_met")

    def test_countered_original_still_copies_twice_lki_p2_sb_55(self) -> None:
        engine = _make_engine()
        perms = _add_gy_permanents(engine, "A", 8, prefix="p")
        intent = BygoneMarvelsDescendCopyIntent(
            actor="A",
            stack_ref="trig-bm",
            source_stack_ref="stack-bm-countered",
            original_targets=(perms[0],),
            copy_targets=(perms[3], perms[4]),
        )
        _, res = execute_p2_b2_43_intent(engine, intent)
        self.assertEqual(res["copied"], 2)
        self.assertFalse(res["original_still_on_stack"])
        self.assertEqual(len(engine.state.stack), 2)
        self.assertEqual(engine.state.stack[0].targets, [perms[3]])
        self.assertEqual(engine.state.stack[1].targets, [perms[4]])

    def test_original_spell_exiled_on_resolution_copies_cease_to_exist_p2_sb_55(self) -> None:
        engine = _make_engine()
        perms = _add_gy_permanents(engine, "A", 8, prefix="p")
        spell_card = _attach_card(engine, BYGONE_ORACLE_ID, "A", "stack", by_oid=True, ref="A-bm")
        orig_item = StackItem(
            stack_id="stack-bm", ref="stack-bm", kind="spell", controller="A",
            label=BYGONE_NAME, card_object_id=spell_card.object_id, source_object_id=spell_card.object_id,
            targets=[perms[0]],
        )
        copy_item = StackItem(
            stack_id="copy-bm-1", ref="copy-bm-1", kind="spell", controller="A",
            label=f"{BYGONE_NAME} (copy 1)", card_object_id=None,
            targets=[perms[1]], context={"is_copy": True},
        )
        engine.state.stack.extend([orig_item, copy_item])

        copy_res = resolve_bygone_marvels_spell_item(engine, copy_item)
        self.assertTrue(copy_res["resolved"])
        self.assertEqual(copy_res["destination"], "ceased_to_exist")
        self.assertIn(perms[1], engine.state.players["A"].zones["hand"])

        orig_res = resolve_bygone_marvels_spell_item(engine, orig_item)
        self.assertTrue(orig_res["resolved"])
        self.assertEqual(orig_res["destination"], "exile")
        self.assertIn(perms[0], engine.state.players["A"].zones["hand"])
        self.assertIn(spell_card.object_id, engine.state.players["A"].zones["exile"])
        self.assertEqual(engine.state.cards[spell_card.object_id].zone, "exile")

    def test_fizzled_original_goes_to_graveyard_not_exile_p2_sb_55(self) -> None:
        engine = _make_engine()
        spell_card = _attach_card(engine, BYGONE_ORACLE_ID, "A", "stack", by_oid=True, ref="A-bm")
        orig_item = StackItem(
            stack_id="stack-bm", ref="stack-bm", kind="spell", controller="A",
            label=BYGONE_NAME, card_object_id=spell_card.object_id, source_object_id=spell_card.object_id,
            targets=["missing-ref"],
        )
        engine.state.stack.append(orig_item)
        res = resolve_bygone_marvels_spell_item(engine, orig_item)
        self.assertTrue(res["fizzled"])
        self.assertEqual(res["destination"], "graveyard")
        self.assertIn(spell_card.object_id, engine.state.players["A"].zones["graveyard"])
        self.assertNotIn(spell_card.object_id, engine.state.players["A"].zones["exile"])

    def test_bygone_marvels_projection_privacy_p2_sb_55(self) -> None:
        engine = _make_engine()
        _add_gy_permanents(engine, "A", 8, prefix="p")
        secret = _attach_card(engine, "Sol Ring", "B", "hand", ref="B-secret")
        pkt_a = StateProjector(engine.card_db, engine.state).packet("pilot:A", ProjectionCursor())
        b_pkt = pkt_a["state"]["players"]["B"]
        self.assertNotIn("hand", b_pkt)
        self.assertIn("hand_n", b_pkt)
        self.assertIn("gy", pkt_a["state"]["players"]["A"])
        pkt_json = json.dumps(pkt_a, default=str)
        self.assertNotIn(secret.object_id, pkt_json)

    def test_bygone_marvels_replay_hash_p2_sb_55(self) -> None:
        engine = _make_engine()
        perms = _add_gy_permanents(engine, "A", 8, prefix="p")
        snap = copy.deepcopy(engine.state)
        intent = BygoneMarvelsDescendCopyIntent(
            actor="A", stack_ref="trig-bm", source_stack_ref="stack-bm",
            original_targets=(perms[0],), copy_targets=(perms[1], perms[2]),
        )
        execute_p2_b2_43_intent(engine, intent)
        h1 = authoritative_state_hash(engine.state)

        engine.state = copy.deepcopy(snap)
        engine.permissions = CapabilityManager(engine.state)
        execute_p2_b2_43_intent(engine, intent)
        h2 = authoritative_state_hash(engine.state)
        self.assertEqual(h1, h2)


class P2Sb55AdiposeOffspringTests(unittest.TestCase):
    def test_normal_etb_creates_one_alien_token_p2_sb_55(self) -> None:
        engine = _make_engine()
        ao = _attach_card(engine, ADIPOSE_ORACLE_ID, "A", "battlefield", by_oid=True, ref="A-ao")
        intent = AdiposeOffspringEtbIntent(
            actor="A", stack_ref="trig-ao-1", source_object_id=ao.object_id,
            emerge_paid=False, sacrificed_toughness=0,
        )
        _, res = execute_p2_b2_43_intent(engine, intent)
        self.assertEqual(res["token_count"], 1)
        self.assertFalse(res["emerge_paid"])
        tok_ref = res["token_refs"][0]
        tok = next(c for c in engine.state.cards.values() if c.ref == tok_ref or c.object_id == tok_ref)
        self.assertEqual(tok.printed_name, "Alien")

    def test_emerge_cost_reduction_and_creates_toughness_tokens_p2_sb_55(self) -> None:
        engine = _make_engine(("A", "B", "C"))
        sac = _attach_card(engine, "Wall of Omens", "A", "battlefield", ref="A-sac")
        ao = _attach_card(engine, ADIPOSE_ORACLE_ID, "A", "hand", by_oid=True, ref="A-ao")
        cost = adipose_offspring_emerge_cost(engine.state, "A", sac.object_id, card_db=engine.card_db)
        self.assertEqual(cost["GENERIC"], 3)
        self.assertEqual(cost["W"], 1)

        engine.state.players["A"].mana_pool = {"W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 3}
        paid = pay_adipose_offspring_emerge_cost(engine, "A", card_ref=ao.object_id, sacrifice_ref=sac.object_id)
        self.assertEqual(paid["sacrificed_toughness"], 4)
        self.assertEqual(engine.state.cards[sac.object_id].zone, "graveyard")
        self.assertEqual(sum(engine.state.players["A"].mana_pool.values()), 0)

        stack_item = engine.state.stack[-1]
        resolve_adipose_offspring_spell_item(engine, stack_item)
        self.assertEqual(engine.state.cards[ao.object_id].zone, "battlefield")

        trig_item = StackItem(
            stack_id="trig-ao-etb", ref="trig-ao-etb", kind="triggered_ability",
            controller="A", label="Adipose Offspring ETB", card_object_id=None,
            source_object_id=ao.object_id,
        )
        bound = bind_p2_b2_43_effect(engine, trig_item, {"op": ADIPOSE_ETB_OP, "player": "$controller"})
        self.assertTrue(bound["emerge_paid"])
        self.assertEqual(bound["sacrificed_toughness"], 4)

        intent = AdiposeOffspringEtbIntent(
            actor="A", stack_ref=trig_item.ref, source_object_id=ao.object_id,
            emerge_paid=bound["emerge_paid"], sacrificed_toughness=bound["sacrificed_toughness"],
        )
        _, res = execute_p2_b2_43_intent(engine, intent)
        self.assertEqual(res["token_count"], 4)

    def test_emerge_rejects_insufficient_white_mana_p2_sb_55(self) -> None:
        engine = _make_engine()
        sac = _attach_card(engine, "Wall of Omens", "A", "battlefield", ref="A-big")
        ao = _attach_card(engine, ADIPOSE_ORACLE_ID, "A", "hand", by_oid=True, ref="A-ao")
        # {W} is NEVER reduced even with plenty of colorless mana.
        engine.state.players["A"].mana_pool = {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 10}
        with self.assertRaises(ValueError):
            pay_adipose_offspring_emerge_cost(engine, "A", card_ref=ao.object_id, sacrifice_ref=sac.object_id)

    def test_emerge_zero_toughness_creates_zero_tokens_p2_sb_55(self) -> None:
        engine = _make_engine()
        ao = _attach_card(engine, ADIPOSE_ORACLE_ID, "A", "battlefield", by_oid=True, ref="A-ao")
        intent = AdiposeOffspringEtbIntent(
            actor="A", stack_ref="trig-ao-0", source_object_id=ao.object_id,
            emerge_paid=True, sacrificed_toughness=0,
        )
        _, res = execute_p2_b2_43_intent(engine, intent)
        self.assertEqual(res["token_count"], 0)
        self.assertEqual(res["token_refs"], ())

    def test_adipose_offspring_projection_privacy_p2_sb_55(self) -> None:
        engine = _make_engine()
        secret = _attach_card(engine, "Counterspell", "B", "hand", ref="B-hidden")
        pkt_a = StateProjector(engine.card_db, engine.state).packet("pilot:A", ProjectionCursor())
        b_pkt = pkt_a["state"]["players"]["B"]
        self.assertNotIn("hand", b_pkt)
        self.assertIn("hand_n", b_pkt)
        self.assertNotIn(secret.object_id, json.dumps(pkt_a, default=str))

    def test_adipose_offspring_replay_hash_p2_sb_55(self) -> None:
        engine = _make_engine()
        ao = _attach_card(engine, ADIPOSE_ORACLE_ID, "A", "battlefield", by_oid=True, ref="A-ao")
        snap = copy.deepcopy(engine.state)
        intent = AdiposeOffspringEtbIntent(
            actor="A", stack_ref="trig-ao-r", source_object_id=ao.object_id,
            emerge_paid=True, sacrificed_toughness=3,
        )
        execute_p2_b2_43_intent(engine, intent)
        h1 = authoritative_state_hash(engine.state)

        engine.state = copy.deepcopy(snap)
        engine.permissions = CapabilityManager(engine.state)
        execute_p2_b2_43_intent(engine, intent)
        h2 = authoritative_state_hash(engine.state)
        self.assertEqual(h1, h2)
