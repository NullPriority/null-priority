"""Ruling-backed E2E tests for P2 Stage B Coding Spoke ``p2-sb-60``
(``p2-b2-53`` Sierra, Nuka's Biggest Fan + ``p2-b2-54`` Sentry Bot).

Run target:
    pytest tests/test_p2_sb_60.py
"""

from __future__ import annotations

import copy
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import re
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase, CardRecord
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.oracle_ir import register_generated_programs
from quorune.permissions import CapabilityManager
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.p2_b2_53_choices import (
    SentryBotCombatEnergyChoiceHandler,
    SierraFoodSacrificeTargetChoiceHandler,
)
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.context import ReadOnlyHandlerContext
from quorune.semantic_runtime.p2_b2_53_runtime import (
    P2_B2_53_CAPABILITIES,
    SENTRY_BOT_COMBAT_CAPABILITY,
    SENTRY_BOT_COMBAT_DEPS,
    SENTRY_BOT_COMBAT_OP,
    SENTRY_BOT_COST_CAPABILITY,
    SENTRY_BOT_ENERGY_COST,
    SENTRY_BOT_ETB_CAPABILITY,
    SENTRY_BOT_ETB_DEPS,
    SENTRY_BOT_ETB_OP,
    SENTRY_BOT_MANA_VALUE,
    SENTRY_BOT_NAME,
    SENTRY_BOT_ORACLE_ID,
    SENTRY_BOT_ORACLE_TEXT_HASH,
    SIERRA_COMBAT_CAPABILITY,
    SIERRA_COMBAT_DEPS,
    SIERRA_COMBAT_OP,
    SIERRA_FOOD_SAC_CAPABILITY,
    SIERRA_FOOD_SAC_DEPS,
    SIERRA_FOOD_SAC_OP,
    SIERRA_NAME,
    SIERRA_ORACLE_ID,
    SIERRA_ORACLE_TEXT_HASH,
    SentryBotCombatEnergyIntent,
    SentryBotEtbEnergyIntent,
    SierraCombatDamageIntent,
    SierraFoodSacrificePumpIntent,
    compute_sentry_bot_cast_cost,
    count_creatures_attacking_player,
    execute_sentry_bot_combat_energy_intent,
    execute_sentry_bot_etb_energy_intent,
    execute_sierra_combat_damage_intent,
    execute_sierra_food_sacrifice_pump_intent,
    sierra_combat_damage_batch_matches,
    sierra_food_sacrifice_matches,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from tests.common import resolve_pinned_card_db

ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b2_53.json"
FRAGMENT_PATH = ROOT / "local" / "cap-fragments" / "p2_sb_60.json"
REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"
RULE_INDEX_PATH = ROOT / "rules" / "rule-index.json"

_TARGET_ORACLE_IDS: tuple[str, ...] = (
    SIERRA_ORACLE_ID,
    SENTRY_BOT_ORACLE_ID,
)

_SB60_CAP_DEPS: dict[str, list[str]] = {
    SIERRA_COMBAT_CAPABILITY: list(SIERRA_COMBAT_DEPS),
    SIERRA_FOOD_SAC_CAPABILITY: list(SIERRA_FOOD_SAC_DEPS),
    SENTRY_BOT_COST_CAPABILITY: [],
    SENTRY_BOT_ETB_CAPABILITY: list(SENTRY_BOT_ETB_DEPS),
    SENTRY_BOT_COMBAT_CAPABILITY: list(SENTRY_BOT_COMBAT_DEPS),
}


def _cloned_registry_with_sb60_trusted() -> CapabilityRegistry:
    default_reg = load_default_capability_registry()
    raw = read_capability_registry_document(REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c.get("status") == "trusted")
    existing = {c["id"] for c in raw["capabilities"]}
    for cap_id, deps in _SB60_CAP_DEPS.items():
        if cap_id in existing:
            continue
        row = copy.deepcopy(tmpl)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        raw["capabilities"].append(row)
    reg = CapabilityRegistry(raw)
    if default_reg.evidence_fingerprint is not None:
        reg.mark_evidence_verified(default_reg.evidence_fingerprint)
    return reg


def _build_session(
    db: CardDatabase,
    seed: int = 6001,
    *,
    extra_card_names: tuple[str, ...] = (),
) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB60 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    trusted_reg = _cloned_registry_with_sb60_trusted()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    for name in extra_card_names:
        rec = db.lookup(name)
        if all(r.oracle_id != rec.oracle_id for r in records):
            records.append(rec)
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=trusted_reg,
        capability_profile="commander_review",
    )

    target_keys: set[str] = set()
    for rec in records:
        for prog in list(sem.programs_for_oracle(rec.oracle_id)):
            caps = set(prog.capability_dependencies or ())
            if caps & set(P2_B2_53_CAPABILITIES):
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

    engine.semantic_program_is_current_trusted = _is_trusted
    session = CommanderSession(engine)
    return session, trusted_reg


def _place_card_on_battlefield(engine: CommanderEngine, record: CardRecord, seat: str) -> CardInstance:
    if not hasattr(engine, "_p2_sb60_seq"):
        engine._p2_sb60_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb60_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb60obj{engine._p2_sb60_seq:08d}"  # type: ignore[attr-defined]
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = f"{seat}-{safe_name}-{object_id[:8]}"
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(record),
        object_id=object_id,
        ref=card_ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone="battlefield",
        is_token=False,
        object_kind="card",
        face_down=False,
        known_to=list(engine.seats),
        revealed_to=list(engine.seats),
        entered_battlefield_turn_sequence=max(0, engine.state.turn_sequence - 1),
    )
    engine.state.cards[object_id] = card
    engine.state.players[seat].zones["battlefield"].append(object_id)
    return card


def _push_trigger_stack_item(
    engine: CommanderEngine,
    *,
    controller: str,
    source_card,
    name: str,
    context: dict | None = None,
) -> StackItem:
    ctx = {"currently_resolving": True}
    if source_card is not None:
        ctx["source_logical_object_id"] = source_card.logical_object_id
    if context:
        ctx.update(context)
    item = StackItem(
        ref=engine._next_ref("stk"),
        kind="triggered_ability",
        controller=controller,
        name=name,
        source_object_id=source_card.object_id if source_card is not None else None,
        card_object_id=None,
        context=ctx,
    )
    engine.state.stack.append(item)
    return item


class _MockQuery:
    def __init__(self, active_seats: tuple[str, ...], rows: list[SimpleNamespace]):
        self.active_seats = active_seats
        self._rows = rows

    def battlefield_objects(self, controller: str | None = None):
        return tuple(
            r for r in self._rows
            if r.zone == "battlefield" and (controller is None or r.controller == controller)
        )

    def object(self, ref: str, zones: tuple[str, ...] = ("battlefield",)):
        for r in self._rows:
            if r.ref == ref and r.zone in zones:
                return r
        return None


def _row_from_card(card, types: tuple[str, ...]) -> SimpleNamespace:
    return SimpleNamespace(
        object_id=card.object_id,
        ref=card.ref,
        logical_object_id=card.logical_object_id,
        controller=card.controller,
        zone=card.zone,
        types=types,
        phased_out=getattr(card, "phased_out", False),
    )


class P2Sb60WireAndFragmentTests(unittest.TestCase):
    def test_wire_spec_oracle_hashes_and_registry_registration_p2_sb_60(self):
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn(SIERRA_NAME, by_name)
        self.assertIn(SENTRY_BOT_NAME, by_name)

        self.assertEqual(by_name[SIERRA_NAME]["oracle_id"], SIERRA_ORACLE_ID)
        self.assertEqual(by_name[SIERRA_NAME]["oracle_text_hash"], SIERRA_ORACLE_TEXT_HASH)
        self.assertEqual(by_name[SENTRY_BOT_NAME]["oracle_id"], SENTRY_BOT_ORACLE_ID)
        self.assertEqual(by_name[SENTRY_BOT_NAME]["oracle_text_hash"], SENTRY_BOT_ORACLE_TEXT_HASH)

        db = CardDatabase(resolve_pinned_card_db())
        sierra_rec = db.by_oracle_id(SIERRA_ORACLE_ID)
        sentry_rec = db.by_oracle_id(SENTRY_BOT_ORACLE_ID)
        self.assertEqual(
            hashlib.sha256(sierra_rec.oracle_text.encode("utf-8")).hexdigest(),
            SIERRA_ORACLE_TEXT_HASH,
        )
        self.assertEqual(
            hashlib.sha256(sentry_rec.oracle_text.encode("utf-8")).hexdigest(),
            SENTRY_BOT_ORACLE_TEXT_HASH,
        )

        hreg = default_semantic_handler_registry()
        for op in (SIERRA_COMBAT_OP, SENTRY_BOT_ETB_OP):
            self.assertIsNotNone(hreg.describe(op))
        creg = default_semantic_choice_registry()
        for op in (SIERRA_FOOD_SAC_OP, SENTRY_BOT_COMBAT_OP):
            self.assertIsNotNone(creg.handler_for_operation(op))

    def test_cap_fragment_schema_and_official_rules_p2_sb_60(self):
        if not FRAGMENT_PATH.exists():
            self.skipTest(f"Cap fragment absent (gitignored local file): {FRAGMENT_PATH}")
        frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(frag["bundle"], "p2-sb-60")
        rule_index = json.loads(RULE_INDEX_PATH.read_text(encoding="utf-8"))
        valid_rules = {r["rule_id"] for r in rule_index["rules"]}
        for cap in frag["capabilities"]:
            self.assertEqual(cap["dependency_fail_closed_status"], "passed")
            for rid in cap["official_rules"]:
                self.assertIn(rid, valid_rules, f"Unknown CR rule {rid} in {cap['id']}")


class P2Sb60SierraTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_combat_damage_batch_and_food_token_creation_p2_sb_60(self):
        session, _ = _build_session(self.db, seed=6010)
        engine = session.engine
        sierra = _place_card_on_battlefield(engine, self.db.by_oracle_id(SIERRA_ORACLE_ID), "A")

        # Two creatures damaging player B -> ONE trigger for B.
        # One creature damaging player C -> ONE trigger for C (multiplayer).
        events = [
            {"is_combat": True, "target_kind": "player", "source_controller": "A", "target_id": "B", "amount": 3},
            {"is_combat": True, "target_kind": "player", "source_controller": "A", "target_id": "B", "amount": 2},
            {"is_combat": True, "target_kind": "player", "source_controller": "A", "target_id": "C", "amount": 1},
            # Noncombat damage ignored.
            {"is_combat": False, "target_kind": "player", "source_controller": "A", "target_id": "D", "amount": 4},
        ]
        matched_players = sierra_combat_damage_batch_matches(sierra, events)
        self.assertEqual(matched_players, ["B", "C"])

        item = _push_trigger_stack_item(engine, controller="A", source_card=sierra, name=SIERRA_NAME)
        intent = SierraCombatDamageIntent(
            actor="A",
            stack_ref=item.ref,
            source_object_id=sierra.object_id,
            expected_logical_object_id=sierra.logical_object_id,
            reason="The Nuka-Cola Challenge",
        )
        result = execute_sierra_combat_damage_intent(engine, intent)
        self.assertTrue(result["counter_placed"])
        self.assertEqual(sierra.counters.get("quest", 0), 1)
        self.assertEqual(len(result["food_tokens_created"]), 1)

        food_ref = result["food_tokens_created"][0]
        food_card = next(c for c in engine.state.cards.values() if c.ref == food_ref)
        self.assertEqual(food_card.printed_name, "Food")
        self.assertEqual(food_card.zone, "battlefield")
        self.assertEqual(food_card.controller, "A")

    def test_combat_damage_still_creates_food_if_sierra_left_battlefield_p2_sb_60(self):
        session, _ = _build_session(self.db, seed=6011)
        engine = session.engine
        sierra = _place_card_on_battlefield(engine, self.db.by_oracle_id(SIERRA_ORACLE_ID), "A")
        item = _push_trigger_stack_item(engine, controller="A", source_card=sierra, name=SIERRA_NAME)

        # Sierra leaves the battlefield before resolution (CR 608.2h).
        engine.state.players["A"].zones["battlefield"].remove(sierra.object_id)
        sierra.zone = "graveyard"
        engine.state.players["A"].zones["graveyard"].append(sierra.object_id)

        result = execute_sierra_combat_damage_intent(
            engine,
            SierraCombatDamageIntent(
                actor="A",
                stack_ref=item.ref,
                source_object_id=sierra.object_id,
                expected_logical_object_id=sierra.logical_object_id,
                reason="The Nuka-Cola Challenge (source gone)",
            ),
        )
        self.assertFalse(result["counter_placed"])
        self.assertEqual(len(result["food_tokens_created"]), 1)

    def test_food_sacrifice_matching_token_and_nontoken_rulings_p2_sb_60(self):
        session, _ = _build_session(self.db, seed=6012)
        engine = session.engine
        sierra = _place_card_on_battlefield(engine, self.db.by_oracle_id(SIERRA_ORACLE_ID), "A")

        # Token Food artifact matches.
        food_token = SimpleNamespace(controller="A", type_line="Artifact — Food", types=("Artifact",), subtypes=("Food",))
        # Nontoken Food artifact matches (ruling 72322).
        nontoken_food = SimpleNamespace(controller="A", type_line="Artifact — Food", types=("Artifact",), subtypes=("Food",))
        # Opponent's Food does not trigger.
        opp_food = SimpleNamespace(controller="B", type_line="Artifact — Food", types=("Artifact",), subtypes=("Food",))
        # Non-Food artifact does not trigger.
        clue = SimpleNamespace(controller="A", type_line="Artifact — Clue", types=("Artifact",), subtypes=("Clue",))
        # Creature with only creature type does not trigger (ruling 72324).
        human = SimpleNamespace(controller="A", type_line="Creature — Human", types=("Creature",), subtypes=("Human",))

        self.assertTrue(sierra_food_sacrifice_matches(sierra, food_token))
        self.assertTrue(sierra_food_sacrifice_matches(sierra, nontoken_food))
        self.assertFalse(sierra_food_sacrifice_matches(sierra, opp_food))
        self.assertFalse(sierra_food_sacrifice_matches(sierra, clue))
        self.assertFalse(sierra_food_sacrifice_matches(sierra, human))

    def test_food_sacrifice_pump_choice_and_lki_and_replay_p2_sb_60(self):
        session, _ = _build_session(self.db, seed=6013)
        engine = session.engine
        sierra = _place_card_on_battlefield(engine, self.db.by_oracle_id(SIERRA_ORACLE_ID), "A")
        bear = _place_card_on_battlefield(engine, self.db.lookup("Isamaru, Hound of Konda"), "A")
        opp_bear = _place_card_on_battlefield(engine, self.db.lookup("Isamaru, Hound of Konda"), "B")
        sierra.counters["quest"] = 2

        item = _push_trigger_stack_item(engine, controller="A", source_card=sierra, name=SIERRA_NAME)
        handler = SierraFoodSacrificeTargetChoiceHandler()
        query = _MockQuery(
            ("A", "B", "C", "D"),
            [_row_from_card(sierra, ("Creature",)), _row_from_card(bear, ("Creature",)), _row_from_card(opp_bear, ("Creature",))],
        )
        effect = {
            "op": SIERRA_FOOD_SAC_OP,
            "p2_b2_53_version": 1,
            "player": "A",
            "_stack_ref": item.ref,
            "_source_object_id": sierra.object_id,
            "_source_ref": sierra.ref,
            "_expected_logical_object_id": sierra.logical_object_id,
            "_lki_quest_counters": 2,
        }
        ctx = SimpleNamespace(actor="A", query=query, stack_ref=item.ref)
        prep = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep.request)
        self.assertIn(bear.ref, prep.request.choice.legal_values)
        self.assertNotIn(opp_bear.ref, prep.request.choice.legal_values)

        # Reject opponent creature.
        cont = SimpleNamespace(effect=effect, stack_ref=item.ref)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"target_ref": opp_bear.ref}, query)

        # Snapshot before resolving for deterministic replay hash test.
        snap = copy.deepcopy(engine.state)
        base_power = engine._numeric_stat(bear.object_id, "power")
        base_toughness = engine._numeric_stat(bear.object_id, "toughness")

        comp = handler.complete(cont, {"target_ref": bear.ref}, query)
        res = execute_sierra_food_sacrifice_pump_intent(engine, comp.intents[0])
        self.assertEqual(res, {"resolved": True, "target_ref": bear.ref, "bonus": 2})
        self.assertEqual(engine._numeric_stat(bear.object_id, "power"), base_power + 2)
        self.assertEqual(engine._numeric_stat(bear.object_id, "toughness"), base_toughness + 2)
        h1 = authoritative_state_hash(engine.state)

        # Restore snapshot and rebind CapabilityManager(engine.state).
        engine.state = copy.deepcopy(snap)
        engine.permissions = CapabilityManager(engine.state)
        res2 = execute_sierra_food_sacrifice_pump_intent(engine, comp.intents[0])
        self.assertEqual(res2, res)
        self.assertEqual(authoritative_state_hash(engine.state), h1)

    def test_food_sacrifice_target_revalidation_fails_if_target_leaves_p2_sb_60(self):
        session, _ = _build_session(self.db, seed=6014)
        engine = session.engine
        sierra = _place_card_on_battlefield(engine, self.db.by_oracle_id(SIERRA_ORACLE_ID), "A")
        bear = _place_card_on_battlefield(engine, self.db.lookup("Isamaru, Hound of Konda"), "A")
        sierra.counters["quest"] = 3
        item = _push_trigger_stack_item(engine, controller="A", source_card=sierra, name=SIERRA_NAME)

        intent = SierraFoodSacrificePumpIntent(
            actor="A",
            stack_ref=item.ref,
            source_object_id=sierra.object_id,
            expected_logical_object_id=sierra.logical_object_id,
            target_object_id=bear.object_id,
            target_card_ref=bear.ref,
            target_logical_object_id=bear.logical_object_id,
            lki_quest_counters=3,
            reason="target left before resolution",
        )
        engine.state.players["A"].zones["battlefield"].remove(bear.object_id)
        bear.zone = "graveyard"
        engine.state.players["A"].zones["graveyard"].append(bear.object_id)

        res = execute_sierra_food_sacrifice_pump_intent(engine, intent)
        self.assertEqual(res, {"resolved": False, "reason": "target_illegal", "bonus": 0})


class P2Sb60SentryBotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_cost_reduction_keeps_mana_value_5_and_colored_white_p2_sb_60(self):
        session, _ = _build_session(self.db, seed=6020)
        engine = session.engine

        # 0 attackers -> {4}{W}, MV 5
        cost0 = compute_sentry_bot_cast_cost(engine.state, "A")
        self.assertEqual(cost0, {"generic": 4, "colored": {"W": 1}, "reduction": 0, "mana_value": SENTRY_BOT_MANA_VALUE})

        # 2 creatures attacking A, 1 attacking C -> reduces only for A ({2}{W})
        atk1 = _place_card_on_battlefield(engine, self.db.lookup("Isamaru, Hound of Konda"), "B")
        atk2 = _place_card_on_battlefield(engine, self.db.lookup("Isamaru, Hound of Konda"), "B")
        atk_other = _place_card_on_battlefield(engine, self.db.lookup("Isamaru, Hound of Konda"), "B")
        engine.state.combat.attackers = {
            atk1.object_id: "A",
            atk2.object_id: "A",
            atk_other.object_id: "C",
        }
        self.assertEqual(count_creatures_attacking_player(engine.state, "A"), 2)
        cost2 = compute_sentry_bot_cast_cost(engine.state, "A")
        self.assertEqual(cost2, {"generic": 2, "colored": {"W": 1}, "reduction": 2, "mana_value": 5})

        # 6 attackers -> capped at generic 0, colored {W} unchanged, MV still 5 (ruling 66160).
        extras = [_place_card_on_battlefield(engine, self.db.lookup("Isamaru, Hound of Konda"), "B") for _ in range(4)]
        for c in extras:
            engine.state.combat.attackers[c.object_id] = "A"
        cost6 = compute_sentry_bot_cast_cost(engine.state, "A")
        self.assertEqual(cost6, {"generic": 0, "colored": {"W": 1}, "reduction": 4, "mana_value": 5})

    def test_etb_energy_counts_attackers_at_resolution_p2_sb_60(self):
        session, _ = _build_session(self.db, seed=6021)
        engine = session.engine
        sentry = _place_card_on_battlefield(engine, self.db.by_oracle_id(SENTRY_BOT_ORACLE_ID), "A")
        item = _push_trigger_stack_item(engine, controller="A", source_card=sentry, name=SENTRY_BOT_NAME)

        # Attackers changed before resolution; ruling 66166 says use count at resolution.
        atk1 = _place_card_on_battlefield(engine, self.db.lookup("Isamaru, Hound of Konda"), "B")
        atk2 = _place_card_on_battlefield(engine, self.db.lookup("Isamaru, Hound of Konda"), "B")
        atk3 = _place_card_on_battlefield(engine, self.db.lookup("Isamaru, Hound of Konda"), "C")
        engine.state.combat.attackers = {
            atk1.object_id: "A",
            atk2.object_id: "A",
            atk3.object_id: "A",
        }

        res = execute_sentry_bot_etb_energy_intent(
            engine,
            SentryBotEtbEnergyIntent(actor="A", stack_ref=item.ref, reason="Sentry Bot ETB"),
        )
        self.assertEqual(res, {"energy_gained": 3})
        self.assertEqual(engine.state.players["A"].energy, 3)

    def test_combat_energy_auto_continues_when_below_3_p2_sb_60(self):
        session, _ = _build_session(self.db, seed=6022)
        engine = session.engine
        sentry = _place_card_on_battlefield(engine, self.db.by_oracle_id(SENTRY_BOT_ORACLE_ID), "A")
        item = _push_trigger_stack_item(engine, controller="A", source_card=sentry, name=SENTRY_BOT_NAME)

        handler = SentryBotCombatEnergyChoiceHandler()
        query = _MockQuery(("A", "B", "C", "D"), [_row_from_card(sentry, ("Artifact", "Creature"))])
        effect = {
            "op": SENTRY_BOT_COMBAT_OP,
            "p2_b2_53_version": 1,
            "player": "A",
            "_stack_ref": item.ref,
            "_source_object_id": sentry.object_id,
            "_source_ref": sentry.ref,
            "_current_energy": 2,
        }
        prep = handler.prepare(effect, SimpleNamespace(actor="A", query=query, stack_ref=item.ref))
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

    def test_combat_energy_pay_decline_non_repeatable_and_replay_p2_sb_60(self):
        session, _ = _build_session(self.db, seed=6023)
        engine = session.engine
        sentry = _place_card_on_battlefield(engine, self.db.by_oracle_id(SENTRY_BOT_ORACLE_ID), "A")
        ally = _place_card_on_battlefield(engine, self.db.lookup("Isamaru, Hound of Konda"), "A")
        opp = _place_card_on_battlefield(engine, self.db.lookup("Isamaru, Hound of Konda"), "B")
        engine.state.players["A"].energy = 5

        item = _push_trigger_stack_item(engine, controller="A", source_card=sentry, name=SENTRY_BOT_NAME)
        handler = SentryBotCombatEnergyChoiceHandler()
        query = _MockQuery(("A", "B", "C", "D"), [_row_from_card(sentry, ("Artifact", "Creature"))])
        effect = {
            "op": SENTRY_BOT_COMBAT_OP,
            "p2_b2_53_version": 1,
            "player": "A",
            "_stack_ref": item.ref,
            "_source_object_id": sentry.object_id,
            "_source_ref": sentry.ref,
            "_current_energy": 5,
        }
        prep = handler.prepare(effect, SimpleNamespace(actor="A", query=query, stack_ref=item.ref))
        self.assertEqual(prep.request.choice.legal_values, ("pay", "decline"))

        cont = SimpleNamespace(effect=effect, stack_ref=item.ref)
        # Ruling 66167: cannot pay multiple times.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"decision": "pay_twice"}, query)

        # Decline path leaves energy & counters untouched.
        dec_comp = handler.complete(cont, {"decision": "decline"}, query)
        dec_res = execute_sentry_bot_combat_energy_intent(engine, dec_comp.intents[0])
        self.assertEqual(dec_res, {"paid": False, "counters_placed_on": ()})
        self.assertEqual(engine.state.players["A"].energy, 5)
        self.assertEqual(sentry.counters.get("+1/+1", 0), 0)

        # Pay path with snapshot replay check.
        snap = copy.deepcopy(engine.state)
        pay_comp = handler.complete(cont, {"decision": "pay"}, query)
        pay_res = execute_sentry_bot_combat_energy_intent(engine, pay_comp.intents[0])
        self.assertTrue(pay_res["paid"])
        self.assertEqual(engine.state.players["A"].energy, 5 - SENTRY_BOT_ENERGY_COST)
        self.assertEqual(sentry.counters.get("+1/+1", 0), 1)
        self.assertEqual(ally.counters.get("+1/+1", 0), 1)
        self.assertEqual(opp.counters.get("+1/+1", 0), 0)
        h1 = authoritative_state_hash(engine.state)

        engine.state = copy.deepcopy(snap)
        engine.permissions = CapabilityManager(engine.state)
        pay_res2 = execute_sentry_bot_combat_energy_intent(engine, pay_comp.intents[0])
        self.assertEqual(pay_res2, pay_res)
        self.assertEqual(authoritative_state_hash(engine.state), h1)


if __name__ == "__main__":
    unittest.main()
