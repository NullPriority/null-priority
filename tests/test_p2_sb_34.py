"""Stage B real CommanderEngine E2E tests for P2 Batch 2 ``p2-sb-34`` (``p2-b2-19``).

Covers:
1. The Master, Mesmerist (``306b6b9b-f488-4ea8-9f5e-9e8e7354df64``, Masters of Evil / WHO)
   - Node 0: ``{T}: Target creature an opponent controls with power less than or equal to
     The Master's power gains skulk until end of turn. Goad it.``
     * Grants ``Skulk`` via ``temporary_keywords`` (Layer 6 until end of turn), enforced
       by ``combat_evasion_verdict`` against greater-power blockers.
     * Goads the target via ``GoadDesignation`` (CR 701.38), honoring goad prohibitions
       and preventing redundant designations from the same goading player.
     * Revalidates target legality at resolution (CR 608.2b): power > source power,
       leaving the battlefield, or changing controller to the actor causes a fizzle.
     * Uses last-known source power if The Master leaves the battlefield before resolution.
   - Node 1: ``Whenever a creature with skulk deals combat damage to one of your opponents,
     put a +1/+1 counter on The Master and draw a card.``
     * Predicate matches only combat damage dealt to an opponent by a creature with skulk.
     * Resolution adds one ``+1/+1`` counter on The Master (if still on battlefield) and
       draws one card (even if The Master left the battlefield before resolution).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import re
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase, CardRecord
from quorune.combat_evasion import CombatantEvasionCharacteristics, combat_evasion_verdict
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, GoadDesignation, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    DEFAULT_CAPABILITY_REGISTRY,
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.semantic_runtime import default_semantic_handler_registry, executor
from quorune.semantic_runtime.combat_metadata import active_goading_players
from quorune.semantic_runtime.context import ReadOnlyHandlerContext, SemanticSourceContext
from quorune.semantic_runtime.p2_b2_19_runtime import (
    MESMERIST_ACTIVATE_CAPABILITY,
    MESMERIST_ACTIVATE_HANDLER_ID,
    MESMERIST_ACTIVATE_OP,
    MESMERIST_NAME,
    MESMERIST_ORACLE_ID,
    MESMERIST_TRIGGER_CAPABILITY,
    MESMERIST_TRIGGER_HANDLER_ID,
    MESMERIST_TRIGGER_OP,
    MesmeristGrantSkulkAndGoadHandler,
    MesmeristSkulkDamageHandler,
    bind_mesmerist_grant_skulk_and_goad,
    bind_mesmerist_skulk_damage,
    execute_mesmerist_grant_skulk_and_goad_intent,
    execute_mesmerist_skulk_damage_intent,
    mesmerist_legal_target_refs,
    mesmerist_skulk_damage_matches,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
CAP_FRAGMENT_PATH = REPO_ROOT / "local" / "cap-fragments" / "p2_sb_34.json"
SK_REGEX = re.compile(r"sk-[A-Za-z0-9_-]{10,}")


def _dummy_card_record(
    name: str,
    *,
    oracle_id: str,
    type_line: str = "Creature — Human",
    power: str | None = "2",
    toughness: str | None = "2",
    mana_cost: str = "{1}{B}",
    keywords: tuple[str, ...] = (),
    oracle_text: str = "",
) -> CardRecord:
    return CardRecord(
        oracle_id=oracle_id,
        name=name,
        mana_cost=mana_cost,
        mana_value=2.0,
        type_line=type_line,
        oracle_text=oracle_text,
        power=power,
        toughness=toughness,
        loyalty=None,
        defense=None,
        colors=("B",),
        color_identity=("B",),
        keywords=keywords,
        produced_mana=(),
        layout="normal",
        released_at="2023-10-13",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


def _make_engine(db: CardDatabase, *, seat_count: int = 4) -> CommanderEngine:
    seats = ["A", "B", "C", "D"][:seat_count]
    deck = DeckDefinition(
        "P2 SB34 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {seat: deck for seat in seats}
    config = GameConfig(seed=34019)
    engine = CommanderEngine.create(db, decks, first_player=seats[0], config=config)
    engine._p2_sb34_synth = {}  # type: ignore[attr-defined]
    orig_card_record = engine.card_record

    def _card_record(card):
        oid = getattr(card, "oracle_id", None) if not isinstance(card, str) else card
        if oid in engine._p2_sb34_synth:  # type: ignore[attr-defined]
            return engine._p2_sb34_synth[oid]  # type: ignore[attr-defined]
        return orig_card_record(card)

    engine.card_record = _card_record  # type: ignore[method-assign]
    return engine


def _spawn_permanent(
    engine: CommanderEngine,
    *,
    record: CardRecord,
    controller: str,
    ref: str,
    zone: str = "battlefield",
    power_override: str | None = None,
    toughness_override: str | None = None,
    keywords_override: tuple[str, ...] | None = None,
) -> CardInstance:
    eff_record = record
    if (
        power_override is not None
        or toughness_override is not None
        or keywords_override is not None
        or record.oracle_id.startswith("test-")
    ):
        eff_record = CardRecord(
            oracle_id=record.oracle_id,
            name=record.name,
            mana_cost=record.mana_cost,
            mana_value=record.mana_value,
            type_line=record.type_line,
            oracle_text=record.oracle_text,
            power=power_override if power_override is not None else record.power,
            toughness=toughness_override if toughness_override is not None else record.toughness,
            loyalty=record.loyalty,
            defense=record.defense,
            colors=record.colors,
            color_identity=record.color_identity,
            keywords=keywords_override if keywords_override is not None else record.keywords,
            produced_mana=record.produced_mana,
            layout=record.layout,
            released_at=record.released_at,
            legalities=record.legalities,
            faces=record.faces,
            raw=record.raw,
        )
        engine._p2_sb34_synth[eff_record.oracle_id] = eff_record  # type: ignore[attr-defined]
    object_id = f"obj:{ref}"
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=eff_record.oracle_id,
        printed_name=eff_record.name,
        owner=controller,
        controller=controller,
        zone=zone,
        zone_timestamp=len(engine.state.cards) + 1,
    )
    engine.state.cards[object_id] = card
    engine.state.players[controller].zones[zone].append(object_id)
    return card


def _push_resolving_stack_item(
    engine: CommanderEngine,
    *,
    ref: str,
    controller: str,
    source_card: CardInstance,
    targets: tuple[str, ...] = (),
    extra_context: dict | None = None,
) -> StackItem:
    ctx = {"currently_resolving": True}
    if extra_context:
        ctx.update(extra_context)
    item = StackItem(
        stack_id=f"stack:{ref}",
        ref=ref,
        kind="ability",
        controller=controller,
        label=source_card.printed_name,
        source_object_id=source_card.object_id,
        targets=list(targets),
        context=ctx,
    )
    engine.state.stack.append(item)
    return item


def _make_handler_context(
    engine: CommanderEngine,
    *,
    actor: str,
    item: StackItem,
    source_card: CardInstance | None,
) -> ReadOnlyHandlerContext:
    src_obj_id = source_card.object_id if source_card is not None else None
    src_logical_id = source_card.logical_object_id if source_card is not None else None
    src_ctx = SemanticSourceContext(
        stack_ref=item.ref,
        object_id=src_obj_id,
        logical_object_id=src_logical_id,
        card_ref=source_card.ref if source_card is not None else MESMERIST_NAME,
    )
    seats = tuple(engine.state.players.keys())
    return ReadOnlyHandlerContext.from_sequences(
        actor=actor,
        default_reason="p2-sb-34-test",
        seats=seats,
        active_seats=seats,
        apnap_order=seats,
        source=src_ctx,
    )


def _load_merged_registry() -> CapabilityRegistry:
    base_doc = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
    frag_doc = json.loads(CAP_FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = list(base_doc.get("capabilities", []))
    template = next(c for c in caps if c["id"] == "counter.producer.fixed_player_effect")
    existing = {c["id"] for c in caps}
    for entry in frag_doc.get("capabilities", []):
        if entry["id"] not in existing:
            cloned = copy.deepcopy(template)
            cloned.update(copy.deepcopy(entry))
            cloned["status"] = "trusted"
            caps.append(cloned)
    merged = dict(base_doc)
    merged["capabilities"] = caps
    return CapabilityRegistry(merged)


class P2Sb34MesmeristCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.mesmerist = cls.db.by_oracle_id(MESMERIST_ORACLE_ID)

    def test_p2_b2_19_wire_spec_discovered_and_compiles_exact(self) -> None:
        if not CAP_FRAGMENT_PATH.is_file():
            self.skipTest(f"Local cap fragment absent: {CAP_FRAGMENT_PATH}")
        handlers = discover_p2_face_handlers()
        matched = [h for h in handlers if MESMERIST_NAME in h.face_names]
        self.assertEqual(len(matched), 1)
        registry = _load_merged_registry()
        ir = compile_oracle_card(
            self.mesmerist,
            capability_registry=registry,
            capability_profile="commander_duel",
        )
        non_evidence_residuals = [
            r
            for r in ir.material_residuals
            if set(getattr(r, "blockers", ())) != {"capability:evidence_index:unverified"}
        ]
        self.assertEqual(non_evidence_residuals, [])
        nodes = ir.faces[0].nodes
        self.assertEqual(len(nodes), 2)
        self.assertEqual(nodes[0].kind, "activated_ability")
        self.assertTrue(nodes[0].lowerable)
        self.assertEqual(nodes[0].effects[0]["op"], MESMERIST_ACTIVATE_OP)
        self.assertEqual(nodes[1].kind, "triggered_ability")
        self.assertTrue(nodes[1].lowerable)
        self.assertEqual(nodes[1].effects[0]["op"], MESMERIST_TRIGGER_OP)
        self.assertEqual(nodes[1].event, "damage.dealt")
        # Ensure no sk- prefixed secret-like strings appear in spec or handlers.
        spec_text = (REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b2_19.json").read_text(encoding="utf-8")
        self.assertIsNone(SK_REGEX.search(spec_text))
        self.assertIsNone(SK_REGEX.search(MESMERIST_ACTIVATE_HANDLER_ID))
        self.assertIsNone(SK_REGEX.search(MESMERIST_TRIGGER_HANDLER_ID))
        self.assertIsNone(SK_REGEX.search(MESMERIST_ACTIVATE_CAPABILITY))
        self.assertIsNone(SK_REGEX.search(MESMERIST_TRIGGER_CAPABILITY))

    def test_default_semantic_handler_registry_registers_p2_b2_19(self) -> None:
        reg = default_semantic_handler_registry()
        inv = {entry["operation"]: entry for entry in reg.inventory()}
        self.assertIn(MESMERIST_ACTIVATE_OP, inv)
        self.assertEqual(inv[MESMERIST_ACTIVATE_OP]["handler_id"], MESMERIST_ACTIVATE_HANDLER_ID)
        self.assertIn(MESMERIST_TRIGGER_OP, inv)
        self.assertEqual(inv[MESMERIST_TRIGGER_OP]["handler_id"], MESMERIST_TRIGGER_HANDLER_ID)


class P2Sb34MesmeristEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.mesmerist_rec = cls.db.by_oracle_id(MESMERIST_ORACLE_ID)

    def _setup_board(self, *, seat_count: int = 4):
        engine = _make_engine(self.db, seat_count=seat_count)
        mesmerist = _spawn_permanent(
            engine,
            record=self.mesmerist_rec,
            controller="A",
            ref="mesmerist-1",
            power_override="3",
            toughness_override="3",
        )
        small_opp_rec = _dummy_card_record(
            "Small Raider",
            oracle_id="test-small-raider",
            power="2",
            toughness="2",
        )
        equal_opp_rec = _dummy_card_record(
            "Equal Raider",
            oracle_id="test-equal-raider",
            power="3",
            toughness="3",
        )
        big_opp_rec = _dummy_card_record(
            "Big Brute",
            oracle_id="test-big-brute",
            power="5",
            toughness="5",
        )
        own_rec = _dummy_card_record(
            "Own Bear",
            oracle_id="test-own-bear",
            power="2",
            toughness="2",
        )
        small_opp = _spawn_permanent(engine, record=small_opp_rec, controller="B", ref="opp-small")
        equal_opp = _spawn_permanent(engine, record=equal_opp_rec, controller="C", ref="opp-equal")
        big_opp = _spawn_permanent(engine, record=big_opp_rec, controller="B", ref="opp-big")
        own_bear = _spawn_permanent(engine, record=own_rec, controller="A", ref="own-bear")
        return engine, mesmerist, small_opp, equal_opp, big_opp, own_bear

    def test_legal_target_refs_filters_controller_and_power(self) -> None:
        engine, mesmerist, small_opp, equal_opp, big_opp, own_bear = self._setup_board()
        legal = mesmerist_legal_target_refs(engine, mesmerist, "A")
        self.assertEqual(set(legal), {small_opp.ref, equal_opp.ref})
        self.assertNotIn(big_opp.ref, legal)
        self.assertNotIn(own_bear.ref, legal)

    def test_activation_grants_skulk_and_goad_and_enforces_evasion(self) -> None:
        engine, mesmerist, small_opp, _, _, _ = self._setup_board()
        item = _push_resolving_stack_item(
            engine,
            ref="stk-act-1",
            controller="A",
            source_card=mesmerist,
            targets=(small_opp.ref,),
        )
        bound = bind_mesmerist_grant_skulk_and_goad(
            engine,
            item,
            {"op": MESMERIST_ACTIVATE_OP, "p2_b2_19_version": 1},
        )
        ctx = _make_handler_context(engine, actor="A", item=item, source_card=mesmerist)
        plan = MesmeristGrantSkulkAndGoadHandler().lower(bound, ctx)
        result = execute_mesmerist_grant_skulk_and_goad_intent(engine, plan.intents[0])

        self.assertFalse(result["fizzled"])
        self.assertTrue(result["skulk_granted"])
        self.assertTrue(result["goaded"])
        self.assertIn("Skulk", small_opp.temporary_keywords)
        self.assertIn("A", active_goading_players(engine, small_opp))
        self.assertEqual(
            small_opp.goaded_by[0].expires_at_turns_begun,
            engine.state.players["A"].turns_begun + 1,
        )

        # Verify skulk combat evasion: greater power blocker rejected, equal power allowed.
        attacker_snap = CombatantEvasionCharacteristics(
            keywords=frozenset(kw.casefold() for kw in small_opp.temporary_keywords),
            card_types=frozenset({"creature"}),
            colors=frozenset({"B"}),
            power=2,
        )
        big_blocker = CombatantEvasionCharacteristics(
            keywords=frozenset(),
            card_types=frozenset({"creature"}),
            colors=frozenset({"B"}),
            power=3,
        )
        equal_blocker = CombatantEvasionCharacteristics(
            keywords=frozenset(),
            card_types=frozenset({"creature"}),
            colors=frozenset({"B"}),
            power=2,
        )
        self.assertFalse(combat_evasion_verdict(attacker_snap, big_blocker, ()).allowed)
        self.assertTrue(combat_evasion_verdict(attacker_snap, equal_blocker, ()).allowed)

        # Redundant activation by same player still succeeds without duplicate goad entry.
        item2 = _push_resolving_stack_item(
            engine,
            ref="stk-act-2",
            controller="A",
            source_card=mesmerist,
            targets=(small_opp.ref,),
        )
        bound2 = bind_mesmerist_grant_skulk_and_goad(
            engine,
            item2,
            {"op": MESMERIST_ACTIVATE_OP, "p2_b2_19_version": 1},
        )
        ctx2 = _make_handler_context(engine, actor="A", item=item2, source_card=mesmerist)
        plan2 = MesmeristGrantSkulkAndGoadHandler().lower(bound2, ctx2)
        result2 = execute_mesmerist_grant_skulk_and_goad_intent(engine, plan2.intents[0])
        self.assertFalse(result2["fizzled"])
        self.assertFalse(result2["skulk_granted"])
        self.assertFalse(result2["goaded"])
        self.assertTrue(result2["goad_redundant"])
        self.assertEqual(len(small_opp.goaded_by), 1)

    def test_activation_fizzles_when_target_power_exceeds_source_power(self) -> None:
        engine, mesmerist, _, _, big_opp, _ = self._setup_board()
        item = _push_resolving_stack_item(
            engine,
            ref="stk-fizzle-1",
            controller="A",
            source_card=mesmerist,
            targets=(big_opp.ref,),
        )
        bound = bind_mesmerist_grant_skulk_and_goad(
            engine,
            item,
            {"op": MESMERIST_ACTIVATE_OP, "p2_b2_19_version": 1},
        )
        ctx = _make_handler_context(engine, actor="A", item=item, source_card=mesmerist)
        plan = MesmeristGrantSkulkAndGoadHandler().lower(bound, ctx)
        result = execute_mesmerist_grant_skulk_and_goad_intent(engine, plan.intents[0])

        self.assertTrue(result["fizzled"])
        self.assertFalse(result["skulk_granted"])
        self.assertFalse(result["goaded"])
        self.assertEqual(big_opp.temporary_keywords, [])
        self.assertEqual(big_opp.goaded_by, [])

    def test_activation_uses_lki_source_power_if_master_leaves_battlefield(self) -> None:
        engine, mesmerist, small_opp, _, _, _ = self._setup_board()
        item = _push_resolving_stack_item(
            engine,
            ref="stk-lki-1",
            controller="A",
            source_card=mesmerist,
            targets=(small_opp.ref,),
            extra_context={"source_snapshot": {"power": "3"}},
        )
        bound = bind_mesmerist_grant_skulk_and_goad(
            engine,
            item,
            {"op": MESMERIST_ACTIVATE_OP, "p2_b2_19_version": 1},
        )
        # Remove The Master from battlefield before resolution.
        mesmerist.zone = "graveyard"
        engine.state.players["A"].zones["battlefield"].remove(mesmerist.object_id)
        engine.state.players["A"].zones["graveyard"].append(mesmerist.object_id)

        ctx = _make_handler_context(engine, actor="A", item=item, source_card=mesmerist)
        plan = MesmeristGrantSkulkAndGoadHandler().lower(bound, ctx)
        result = execute_mesmerist_grant_skulk_and_goad_intent(engine, plan.intents[0])

        self.assertFalse(result["fizzled"])
        self.assertTrue(result["skulk_granted"])
        self.assertTrue(result["goaded"])

    def test_skulk_damage_trigger_matches_and_places_counter_and_draws(self) -> None:
        engine, mesmerist, small_opp, _, big_opp, own_bear = self._setup_board()
        # Grant skulk to small_opp (opponent creature) and check trigger matching.
        small_opp.temporary_keywords.append("Skulk")
        self.assertTrue(
            mesmerist_skulk_damage_matches(
                engine,
                mesmerist,
                attacker=small_opp,
                recipient_seat="C",
                is_combat=True,
            )
        )
        # Non-combat damage does NOT trigger.
        self.assertFalse(
            mesmerist_skulk_damage_matches(
                engine,
                mesmerist,
                attacker=small_opp,
                recipient_seat="C",
                is_combat=False,
            )
        )
        # Damage to controller (p1) does NOT trigger.
        self.assertFalse(
            mesmerist_skulk_damage_matches(
                engine,
                mesmerist,
                attacker=small_opp,
                recipient_seat="A",
                is_combat=True,
            )
        )
        # Creature without skulk does NOT trigger.
        self.assertFalse(
            mesmerist_skulk_damage_matches(
                engine,
                mesmerist,
                attacker=big_opp,
                recipient_seat="C",
                is_combat=True,
            )
        )

        # Verify drawing uses the real library through engine.draw (CR 121).
        hand_before = list(engine.state.players["A"].zones["hand"])

        item = _push_resolving_stack_item(
            engine,
            ref="stk-trig-1",
            controller="A",
            source_card=mesmerist,
        )
        bound = bind_mesmerist_skulk_damage(
            engine,
            item,
            {"op": MESMERIST_TRIGGER_OP, "p2_b2_19_version": 1, "counters": 1, "draw": 1},
        )
        ctx = _make_handler_context(engine, actor="A", item=item, source_card=mesmerist)
        plan = MesmeristSkulkDamageHandler().lower(bound, ctx)
        result = execute_mesmerist_skulk_damage_intent(engine, plan.intents[0])

        self.assertEqual(result["counters_added"], 1)
        self.assertEqual(result["drawn"], 1)
        self.assertEqual(mesmerist.counters.get("+1/+1", 0), 1)
        hand_after = list(engine.state.players["A"].zones["hand"])
        self.assertEqual(len(hand_after), len(hand_before) + 1)
        new_ids = set(hand_after) - set(hand_before)
        self.assertEqual(len(new_ids), 1)
        self.assertEqual(engine.state.cards[next(iter(new_ids))].zone, "hand")

        # Also verify drawing still occurs even if The Master left the battlefield before resolution.
        hand_before2 = list(engine.state.players["A"].zones["hand"])
        mesmerist.zone = "graveyard"
        engine.state.players["A"].zones["battlefield"].remove(mesmerist.object_id)
        engine.state.players["A"].zones["graveyard"].append(mesmerist.object_id)
        item2 = _push_resolving_stack_item(
            engine,
            ref="stk-trig-2",
            controller="A",
            source_card=mesmerist,
        )
        bound2 = bind_mesmerist_skulk_damage(
            engine,
            item2,
            {"op": MESMERIST_TRIGGER_OP, "p2_b2_19_version": 1, "counters": 1, "draw": 1},
        )
        ctx2 = _make_handler_context(engine, actor="A", item=item2, source_card=mesmerist)
        plan2 = MesmeristSkulkDamageHandler().lower(bound2, ctx2)
        result2 = execute_mesmerist_skulk_damage_intent(engine, plan2.intents[0])
        self.assertEqual(result2["counters_added"], 0)
        self.assertEqual(result2["drawn"], 1)
        hand_after2 = list(engine.state.players["A"].zones["hand"])
        self.assertEqual(len(hand_after2), len(hand_before2) + 1)
        new_ids2 = set(hand_after2) - set(hand_before2)
        self.assertEqual(len(new_ids2), 1)
        self.assertEqual(engine.state.cards[next(iter(new_ids2))].zone, "hand")

    def test_replay_determinism_state_hash(self) -> None:
        engine, mesmerist, small_opp, _, _, _ = self._setup_board()
        initial_state = copy.deepcopy(engine.state)
        hashes = []
        for _ in range(2):
            engine.state = copy.deepcopy(initial_state)
            mesmerist_cur = engine.state.cards[mesmerist.object_id]
            small_opp_cur = engine.state.cards[small_opp.object_id]
            item = _push_resolving_stack_item(
                engine,
                ref="stk-det-1",
                controller="A",
                source_card=mesmerist_cur,
                targets=(small_opp_cur.ref,),
            )
            bound = bind_mesmerist_grant_skulk_and_goad(
                engine,
                item,
                {"op": MESMERIST_ACTIVATE_OP, "p2_b2_19_version": 1},
            )
            ctx = _make_handler_context(engine, actor="A", item=item, source_card=mesmerist_cur)
            plan = MesmeristGrantSkulkAndGoadHandler().lower(bound, ctx)
            execute_mesmerist_grant_skulk_and_goad_intent(engine, plan.intents[0])
            hashes.append(authoritative_state_hash(engine.state))
        self.assertEqual(hashes[0], hashes[1])
