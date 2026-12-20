"""Unit tests for P2 Stage B batch ``p2-sb-121`` (``p2-b4-01``):
- Smoke Spirits' Aid (``8fef58ff-4743-4065-9df0-c5edf9aa2502``)
- Donal, Herald of Wings (``1c9f2b6e-a0eb-493e-8c43-3a14f6d95a53``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.characteristic_evaluation import type_parts
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import GameConfig, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import ScalarChoice
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_combat_triggers_10_runtime import (
    DONAL_CAPABILITY,
    DONAL_EVENT,
    DONAL_NAME,
    DONAL_OP,
    DONAL_ORACLE_ID,
    DONAL_STATS_PREFIX,
    SMOKE_BLESSING_DEATH_EVENT,
    SMOKE_BLESSING_DEATH_OP,
    SMOKE_BLESSING_TOKEN_NAME,
    SMOKE_SPIRITS_AID_CAPABILITY,
    SMOKE_SPIRITS_AID_EVENT,
    SMOKE_SPIRITS_AID_NAME,
    SMOKE_SPIRITS_AID_OP,
    SMOKE_SPIRITS_AID_ORACLE_ID,
    DonalHeraldOfWingsCopyIntent,
    SmokeBlessingDeathIntent,
    SmokeSpiritsAidIntent,
    bind_p2_b4_01_effect,
    is_eligible_donal_spell,
)


def _make_deck(name: str, commander_name: str, filler_names: list[str]) -> DeckDefinition:
    entries: list[DeckEntry] = [DeckEntry(commander_name, 1, "commander")]
    counts: dict[str, int] = {}
    for fn in filler_names:
        counts[fn] = counts.get(fn, 0) + 1
    for fn, qty in counts.items():
        entries.append(DeckEntry(fn, qty, "mainboard"))
    return DeckDefinition(name, entries, (commander_name,))


def _make_engine(seed: int = 121) -> tuple[CardDatabase, CommanderEngine]:
    db = CardDatabase(resolve_pinned_card_db())
    d1_filler = ["Island"] * 49 + ["Mountain"] * 50
    d2_filler = ["Plains"] * 50 + ["Mountain"] * 49
    d1 = _make_deck("P1", DONAL_NAME, d1_filler)
    d2 = _make_deck("P2", "Isamaru, Hound of Konda", d2_filler)
    engine = CommanderEngine.create(
        db,
        {"p1": d1, "p2": d2},
        first_player="p1",
        config=GameConfig(seed=seed),
    )
    return db, engine


def _spawn_card(engine: CommanderEngine, owner: str, card_name: str, zone: str = "battlefield"):
    db = getattr(engine, "card_db", None) or getattr(engine, "db", None)
    assert db is not None, "CommanderEngine missing card_db"
    rec = db.lookup(card_name)
    assert rec is not None, f"Card not found in DB: {card_name}"
    oid = f"test-{rec.name.lower().replace(' ', '-')}-{engine._next_ref('T')}"
    card = engine._create_card_instance(
        rec,
        owner=owner,
        controller=owner,
        zone=zone,
    ) if hasattr(engine, "_create_card_instance") else None
    if card is None:
        from quorune.model import CardInstance

        ref = engine._next_ref("O")
        card = CardInstance(
            object_id=oid,
            ref=ref,
            oracle_id=rec.oracle_id,
            printed_name=rec.name,
            owner=owner,
            controller=owner,
            zone=zone,
            marked_damage=0,
            annotations={"type_line": rec.type_line, "keywords": list(rec.keywords or ())},
        )
        engine.state.cards[card.object_id] = card
        if zone in engine.state.players[owner].zones:
            engine.state.players[owner].zones[zone].append(card.object_id)
    return card


def _events_with_code(engine: CommanderEngine, code: str) -> list:
    return [ev for ev in engine.state.events if getattr(ev, "code", None) == code]


class TestP2Sb121(unittest.TestCase):
    def test_wire_spec_registers_both_cards_p2_sb_121(self) -> None:
        spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_01.json"
        )
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        handler_ids = {h["handler_id"] for h in raw["handlers"]}
        self.assertEqual(
            handler_ids,
            {"p2-b4-01-smoke-spirits-aid", "p2-b4-01-donal-herald-of-wings"},
        )
        for h in raw["handlers"]:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)

        loaded = load_p2_wire_spec_handlers()
        loaded_names = set()
        for handler in loaded:
            loaded_names.update(handler.face_names)
        self.assertIn(SMOKE_SPIRITS_AID_NAME, loaded_names)
        self.assertIn(DONAL_NAME, loaded_names)

        registry = default_semantic_choice_registry()
        smoke_h = registry.handler_for_operation(SMOKE_SPIRITS_AID_OP)
        death_h = registry.handler_for_operation(SMOKE_BLESSING_DEATH_OP)
        donal_h = registry.handler_for_operation(DONAL_OP)
        self.assertIn(SMOKE_SPIRITS_AID_CAPABILITY, smoke_h.capability_dependencies)
        self.assertIn(SMOKE_SPIRITS_AID_CAPABILITY, death_h.capability_dependencies)
        self.assertIn(DONAL_CAPABILITY, donal_h.capability_dependencies)

        self.assertEqual(SMOKE_SPIRITS_AID_ORACLE_ID, "8fef58ff-4743-4065-9df0-c5edf9aa2502")
        self.assertEqual(DONAL_ORACLE_ID, "1c9f2b6e-a0eb-493e-8c43-3a14f6d95a53")

    def test_smoke_spirits_aid_creates_attached_aura_tokens_p2_sb_121(self) -> None:
        _, engine = _make_engine(seed=12101)
        c1 = _spawn_card(engine, "p2", "Isamaru, Hound of Konda", zone="battlefield")
        c2 = _spawn_card(engine, "p1", "Storm Crow", zone="battlefield")

        stack_item = StackItem(
            stack_id="stack-ssa-1",
            ref="S1",
            label=SMOKE_SPIRITS_AID_NAME,
            kind="spell",
            controller="p1",
            targets=[c1.ref, c2.ref],
            x_value=2,
        )
        raw_effect = {
            "op": SMOKE_SPIRITS_AID_OP,
            "p2_b4_01_version": 1,
            "player": "$controller",
        }
        bound = bind_p2_b4_01_effect(engine, stack_item, raw_effect)
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_x_value"], 2)
        self.assertEqual(bound["_target_refs"], (c1.ref, c2.ref))

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(SMOKE_SPIRITS_AID_OP)
        prep = handler.prepare(bound, SimpleNamespace(actor="p1"))
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        intent = prep.preparation_intents[0]
        self.assertIsInstance(intent, SmokeSpiritsAidIntent)

        actor, result = execute_creation_intent(engine, intent)
        self.assertEqual(actor, "p1")
        self.assertEqual(len(result["created_tokens"]), 2)
        self.assertEqual(set(result["attached_targets"]), {c1.ref, c2.ref})

        aura_tokens = [
            c
            for c in engine.state.cards.values()
            if c.printed_name == SMOKE_BLESSING_TOKEN_NAME and c.zone == "battlefield"
        ]
        self.assertEqual(len(aura_tokens), 2)
        attached_ids = {t.attached_to for t in aura_tokens}
        self.assertEqual(attached_ids, {c1.object_id, c2.object_id})
        for tok in aura_tokens:
            self.assertEqual(tok.controller, "p1")
            eff_data = engine._effective_card_data(tok)
            types, subtypes, _ = type_parts(eff_data.get("type_line", ""))
            self.assertIn("enchantment", types)
            self.assertIn("aura", subtypes)

        smoke_anns = [a for a in engine.state.annotations if a.get("kind") == "smoke_blessing_aura"]
        self.assertEqual(len(smoke_anns), 2)
        self.assertTrue(_events_with_code(engine, SMOKE_SPIRITS_AID_EVENT))

    def test_smoke_spirits_aid_skips_illegal_targets_and_caps_at_x_p2_sb_121(self) -> None:
        _, engine = _make_engine(seed=12102)
        c1 = _spawn_card(engine, "p2", "Isamaru, Hound of Konda", zone="battlefield")
        c2 = _spawn_card(engine, "p2", "Storm Crow", zone="battlefield")

        # Cap at X=1 even when two targets are supplied.
        intent_cap = SmokeSpiritsAidIntent(
            actor="p1",
            source_ref="S2",
            target_refs=(c1.ref, c2.ref),
            target_logical_ids=(c1.logical_object_id, c2.logical_object_id),
            x_value=1,
        )
        _, res_cap = execute_creation_intent(engine, intent_cap)
        self.assertEqual(len(res_cap["created_tokens"]), 1)
        self.assertEqual(res_cap["attached_targets"], (c1.ref,))

        # Skip target whose logical_object_id changed (CR 400.7).
        intent_stale = SmokeSpiritsAidIntent(
            actor="p1",
            source_ref="S3",
            target_refs=(c2.ref,),
            target_logical_ids=("stale-logical-id",),
            x_value=1,
        )
        _, res_stale = execute_creation_intent(engine, intent_stale)
        self.assertEqual(len(res_stale["created_tokens"]), 0)

    def test_smoke_blessing_death_trigger_damage_and_treasure_p2_sb_121(self) -> None:
        _, engine = _make_engine(seed=12103)
        p2_life_before = engine.state.players["p2"].life
        treasures_before = sum(
            1
            for c in engine.state.cards.values()
            if c.controller == "p1" and c.printed_name == "Treasure" and c.zone == "battlefield"
        )

        intent = SmokeBlessingDeathIntent(
            actor="p1",
            aura_ref="TOK1",
            enchanted_ref="O1",
            enchanted_controller="p2",
        )
        actor, result = execute_creation_intent(engine, intent)
        self.assertEqual(actor, "p1")
        self.assertEqual(result["damage_dealt"], 1)
        self.assertEqual(len(result["treasure_tokens"]), 1)
        self.assertEqual(engine.state.players["p2"].life, p2_life_before - 1)

        treasures_after = sum(
            1
            for c in engine.state.cards.values()
            if c.controller == "p1" and c.printed_name == "Treasure" and c.zone == "battlefield"
        )
        self.assertEqual(treasures_after, treasures_before + 1)
        self.assertTrue(_events_with_code(engine, SMOKE_BLESSING_DEATH_EVENT))

    def test_donal_herald_of_wings_eligibility_p2_sb_121(self) -> None:
        _, engine = _make_engine(seed=12104)
        donal = _spawn_card(engine, "p1", DONAL_NAME, zone="battlefield")
        crow = _spawn_card(engine, "p1", "Storm Crow", zone="stack")
        legend_flyer = _spawn_card(engine, "p1", "Talrand, Sky Summoner", zone="stack")
        # Give Talrand flying keyword via annotation to confirm legendary exclusion.
        legend_flyer.annotations["keywords"] = ["Flying"]
        bear = _spawn_card(engine, "p1", "Grizzly Bears", zone="stack")

        crow_item = StackItem(
            stack_id="s-crow",
            ref="S10",
            label="Storm Crow",
            kind="spell",
            controller="p1",
            card_object_id=crow.object_id,
        )
        legend_item = StackItem(
            stack_id="s-leg",
            ref="S11",
            label="Talrand, Sky Summoner",
            kind="spell",
            controller="p1",
            card_object_id=legend_flyer.object_id,
        )
        bear_item = StackItem(
            stack_id="s-bear",
            ref="S12",
            label="Grizzly Bears",
            kind="spell",
            controller="p1",
            card_object_id=bear.object_id,
        )
        opp_item = StackItem(
            stack_id="s-opp",
            ref="S13",
            label="Storm Crow",
            kind="spell",
            controller="p2",
            card_object_id=crow.object_id,
        )

        self.assertTrue(
            is_eligible_donal_spell(engine, "p1", crow_item, source_object_id=donal.object_id)
        )
        self.assertFalse(
            is_eligible_donal_spell(engine, "p1", legend_item, source_object_id=donal.object_id)
        )
        self.assertFalse(
            is_eligible_donal_spell(engine, "p1", bear_item, source_object_id=donal.object_id)
        )
        self.assertFalse(
            is_eligible_donal_spell(engine, "p1", opp_item, source_object_id=donal.object_id)
        )

        # Once per turn guard via PlayerState.stats
        engine.state.players["p1"].stats[f"{DONAL_STATS_PREFIX}{donal.object_id}"] = int(
            engine.state.turn_sequence
        )
        self.assertFalse(
            is_eligible_donal_spell(engine, "p1", crow_item, source_object_id=donal.object_id)
        )

    def test_donal_herald_of_wings_copies_as_1_1_spirit_once_per_turn_p2_sb_121(self) -> None:
        _, engine = _make_engine(seed=12105)
        donal = _spawn_card(engine, "p1", DONAL_NAME, zone="battlefield")
        flyer = _spawn_card(engine, "p1", "Storm Crow", zone="stack")
        flyer_item = StackItem(
            stack_id="s-flyer",
            ref="S20",
            label="Storm Crow",
            kind="spell",
            controller="p1",
            card_object_id=flyer.object_id,
        )
        engine.state.stack.append(flyer_item)

        trig_item = StackItem(
            stack_id="s-donal-trig",
            ref="S21",
            label=DONAL_NAME,
            kind="triggered_ability",
            controller="p1",
            card_object_id=None,
            source_object_id=donal.object_id,
            context={"spell_stack_ref": flyer_item.ref},
        )
        bound = bind_p2_b4_01_effect(
            engine,
            trig_item,
            {"op": DONAL_OP, "p2_b4_01_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(DONAL_OP)
        prep = handler.prepare(bound, SimpleNamespace(actor="p1"))
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        self.assertEqual(prep.request.choice.legal_values, ("yes", "no"))

        cont = SimpleNamespace(effect=prep.continuation_effect)
        completion = handler.complete(cont, {"copy": "yes"}, None)
        self.assertEqual(len(completion.intents), 1)
        intent = completion.intents[0]
        self.assertIsInstance(intent, DonalHeraldOfWingsCopyIntent)

        _, result = execute_creation_intent(engine, intent)
        self.assertTrue(result["copied"])
        self.assertFalse(result["lki"])
        self.assertEqual(result["power"], 1)
        self.assertEqual(result["toughness"], 1)
        self.assertEqual(result["added_subtype"], "Spirit")

        copy_item = next(s for s in engine.state.stack if s.ref == result["copy_stack_ref"])
        self.assertEqual(copy_item.kind, "spell_copy")
        copy_card = engine.state.cards[copy_item.card_object_id]
        eff = engine._effective_card_data(copy_card)
        self.assertEqual(str(eff.get("power")), "1")
        self.assertEqual(str(eff.get("toughness")), "1")
        _, subtypes, _ = type_parts(eff.get("type_line", ""))
        self.assertIn("spirit", subtypes)
        self.assertIn("bird", subtypes)

        # Second copy attempt on the same turn is blocked.
        _, second = execute_creation_intent(engine, intent)
        self.assertFalse(second["copied"])
        self.assertEqual(second["reason"], "once_per_turn_limit")

        # Next turn allows copying again.
        engine.state.turn_sequence += 1
        _, next_turn = execute_creation_intent(engine, intent)
        self.assertTrue(next_turn["copied"])
        self.assertTrue(_events_with_code(engine, DONAL_EVENT))

    def test_donal_herald_of_wings_lki_copy_when_spell_left_stack_p2_sb_121(self) -> None:
        _, engine = _make_engine(seed=12106)
        donal = _spawn_card(engine, "p1", DONAL_NAME, zone="battlefield")
        snap = {
            "stack_ref": "S99",
            "kind": "spell",
            "label": "Storm Crow",
            "controller": "p1",
            "card_object_id": None,
            "copiable_characteristics": {
                "name": "Storm Crow",
                "type_line": "Creature — Bird",
                "power": "1",
                "toughness": "2",
                "keywords": ["Flying"],
                "colors": ["U"],
            },
        }
        intent = DonalHeraldOfWingsCopyIntent(
            actor="p1",
            source_object_id=donal.object_id,
            source_stack_ref="S99",
            copy_chosen=True,
            spell_snapshot=snap,
        )
        _, result = execute_creation_intent(engine, intent)
        self.assertTrue(result["copied"])
        self.assertTrue(result["lki"])
        copy_item = next(s for s in engine.state.stack if s.ref == result["copy_stack_ref"])
        self.assertEqual(copy_item.kind, "spell_copy")
        copy_card = engine.state.cards[copy_item.card_object_id]
        eff = engine._effective_card_data(copy_card)
        self.assertEqual(str(eff.get("power")), "1")
        self.assertEqual(str(eff.get("toughness")), "1")
        _, subtypes, _ = type_parts(eff.get("type_line", ""))
        self.assertIn("spirit", subtypes)
        self.assertIn("bird", subtypes)

    def test_donal_herald_of_wings_decline_does_not_consume_limit_p2_sb_121(self) -> None:
        _, engine = _make_engine(seed=12107)
        donal = _spawn_card(engine, "p1", DONAL_NAME, zone="battlefield")
        intent = DonalHeraldOfWingsCopyIntent(
            actor="p1",
            source_object_id=donal.object_id,
            source_stack_ref="S77",
            copy_chosen=False,
            spell_snapshot={"stack_ref": "S77", "label": "Storm Crow"},
        )
        _, result = execute_creation_intent(engine, intent)
        self.assertFalse(result["copied"])
        self.assertEqual(result["reason"], "declined")
        self.assertNotIn(
            f"{DONAL_STATS_PREFIX}{donal.object_id}",
            engine.state.players["p1"].stats,
        )


if __name__ == "__main__":
    unittest.main()
