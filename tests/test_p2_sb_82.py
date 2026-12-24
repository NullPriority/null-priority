"""Stage B real CommanderEngine E2E tests for P2 batch ``p2-sb-82`` (``p2-b3-22``).

Covers:
1. ``Mirror-Style Master`` (``6a871d70-a46d-4357-8c7d-876f7a004eb7``)
   - Wire spec validation & real DB oracle_id check.
   - Backup 1 puts a +1/+1 counter on target creature; grants attack trigger
     until EOT only when targeting another creature (CR 702.165a).
   - Attack trigger detects modified creatures (counters, Equipment, Aura
     controlled by same controller; NOT opponent's Aura) and creates tapped &
     attacking token copies scheduled for exile at end of combat.
2. ``Rashmi and Ragavan`` (``bdef246c-cf66-40a1-aae4-a591846e73ca``)
   - Wire spec validation & real DB oracle_id check.
   - First-spell-this-turn trigger exiles top card of target opponent's library,
     creates a Treasure token BEFORE counting artifacts, checks MV < artifacts.
   - Optional free-cast choice via ``RashmiAndRagavanChoiceHandler`` (free cast
     when selected, cast-this-turn permission when declined).
   - Land exiled cannot be cast; empty opponent library still creates Treasure.
   - Second spell cast in the same turn does not trigger Rashmi and Ragavan.
"""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, Event, GameConfig, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.tokens_counters_15_choices import RashmiAndRagavanChoiceHandler
from quorune.semantic_runtime.creation_execution import CREATION_INTENT_TYPES, execute_creation_intent
from quorune.semantic_runtime.tokens_counters_mirror_rashmi_runtime import (
    MIRROR_STYLE_MASTER_ATTACK_OP,
    MIRROR_STYLE_MASTER_BACKUP_OP,
    MIRROR_STYLE_MASTER_HANDLER_ID,
    MIRROR_STYLE_MASTER_NAME,
    MIRROR_STYLE_MASTER_ORACLE_ID,
    P2_B3_22_INTENT_TYPES,
    P2_B3_22_OPS,
    RASHMI_AND_RAGAVAN_CHOICE_HANDLER_ID,
    RASHMI_AND_RAGAVAN_HANDLER_ID,
    RASHMI_AND_RAGAVAN_NAME,
    RASHMI_AND_RAGAVAN_OP,
    RASHMI_AND_RAGAVAN_ORACLE_ID,
    MirrorStyleMasterAttackIntent,
    MirrorStyleMasterBackupIntent,
    RashmiAndRagavanFreeCastIntent,
    RashmiAndRagavanGrantPermissionIntent,
    RashmiAndRagavanTriggerIntent,
    apnap_order,
    attacking_modified_creatures,
    backup_grants_ability,
    bind_p2_b3_22_effect,
    count_controlled_artifacts,
    is_castable_free_by_rashmi,
    is_first_spell_this_turn,
    is_modified_creature,
    queue_mirror_style_master_attack_trigger,
    queue_mirror_style_master_backup_trigger,
    queue_rashmi_and_ragavan_spell_cast_trigger,
)


def _make_engine_and_db():
    db = CardDatabase(resolve_pinned_card_db())
    d1 = DeckDefinition(
        name="p1-deck",
        entries=[
            DeckEntry(RASHMI_AND_RAGAVAN_NAME, 1, "commander"),
            DeckEntry("Mountain", 40, "mainboard"),
            DeckEntry("Island", 30, "mainboard"),
            DeckEntry("Forest", 29, "mainboard"),
        ],
        commanders=[RASHMI_AND_RAGAVAN_NAME],
    )
    d2 = DeckDefinition(
        name="p2-deck",
        entries=[
            DeckEntry("Krenko, Mob Boss", 1, "commander"),
            DeckEntry("Mountain", 50, "mainboard"),
            DeckEntry("Forest", 49, "mainboard"),
        ],
        commanders=["Krenko, Mob Boss"],
    )
    engine = CommanderEngine.create(
        db,
        {"p1": d1, "p2": d2},
        config=GameConfig(seed=82, opening_hand_size=7),
    )
    return db, engine


def _place_card_on_battlefield(engine, db, seat: str, name: str, *, counters=None, attached_to=None):
    rec = db.lookup(name)
    ref = engine._next_ref("obj")
    card = CardInstance(
        object_id=ref,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=seat,
        controller=seat,
        zone="battlefield",
        counters=dict(counters or {}),
        attached_to=attached_to,
    )
    engine.state.cards[card.object_id] = card
    engine.state.players[seat].zones["battlefield"].append(card.object_id)
    return card


def _push_to_top_of_library(engine, db, seat: str, name: str):
    rec = db.lookup(name)
    ref = engine._next_ref("obj")
    card = CardInstance(
        object_id=ref,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=seat,
        controller=seat,
        zone="library",
    )
    engine.state.cards[card.object_id] = card
    engine.state.players[seat].zones["library"].insert(0, card.object_id)
    return card


class TestP2SB82(unittest.TestCase):
    def test_wire_spec_and_oracle_ids_p2_sb_82(self):
        db = CardDatabase(resolve_pinned_card_db())
        msm = db.lookup(MIRROR_STYLE_MASTER_NAME)
        rar = db.lookup(RASHMI_AND_RAGAVAN_NAME)
        self.assertEqual(msm.oracle_id, MIRROR_STYLE_MASTER_ORACLE_ID)
        self.assertEqual(rar.oracle_id, RASHMI_AND_RAGAVAN_ORACLE_ID)

        handlers = load_p2_wire_spec_handlers()
        by_source = {h.source: h for h in handlers}
        self.assertIn(f"p2_wire_specs.p2_b3_22:{MIRROR_STYLE_MASTER_HANDLER_ID}", by_source)
        self.assertIn(f"p2_wire_specs.p2_b3_22:{RASHMI_AND_RAGAVAN_HANDLER_ID}", by_source)

        for intent_cls in P2_B3_22_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)
        self.assertIn(MIRROR_STYLE_MASTER_BACKUP_OP, P2_B3_22_OPS)
        self.assertIn(MIRROR_STYLE_MASTER_ATTACK_OP, P2_B3_22_OPS)
        self.assertIn(RASHMI_AND_RAGAVAN_OP, P2_B3_22_OPS)

        choice_reg = default_semantic_choice_registry()
        handler = choice_reg.handler_for_operation(RASHMI_AND_RAGAVAN_OP)
        self.assertIsNotNone(handler)
        self.assertEqual(handler.handler_id, RASHMI_AND_RAGAVAN_CHOICE_HANDLER_ID)

    def test_apnap_order_p2_sb_82(self):
        self.assertEqual(apnap_order(("p1", "p2", "p3"), "p2"), ("p2", "p3", "p1"))
        self.assertEqual(apnap_order(("p1", "p2"), "p1"), ("p1", "p2"))

    def test_mirror_style_master_backup_self_vs_other_p2_sb_82(self):
        db, engine = _make_engine_and_db()
        msm = _place_card_on_battlefield(engine, db, "p1", MIRROR_STYLE_MASTER_NAME)
        ally = _place_card_on_battlefield(engine, db, "p1", "Grizzly Bears")

        self.assertFalse(backup_grants_ability(msm.ref, msm.ref))
        self.assertTrue(backup_grants_ability(msm.ref, ally.ref))

        # Target self -> +1/+1 counter, NO granted ability
        item_self = queue_mirror_style_master_backup_trigger(engine, msm, target_ref=msm.ref)
        _, intent_self = (
            item_self,
            bind_p2_b3_22_effect(engine, item_self, item_self.context["effects"][0]),
        )
        self.assertIsInstance(intent_self, MirrorStyleMasterBackupIntent)
        res_self = execute_creation_intent(engine, intent_self)
        self.assertEqual(res_self["counters_added"], 1)
        self.assertFalse(res_self["granted_ability"])
        self.assertEqual(msm.counters.get("+1/+1"), 1)

        # Target another creature -> +1/+1 counter AND granted attack ability
        item_ally = queue_mirror_style_master_backup_trigger(engine, msm, target_ref=ally.ref)
        intent_ally = bind_p2_b3_22_effect(engine, item_ally, item_ally.context["effects"][0])
        res_ally = execute_creation_intent(engine, intent_ally)
        self.assertEqual(res_ally["counters_added"], 1)
        self.assertTrue(res_ally["granted_ability"])
        self.assertEqual(ally.counters.get("+1/+1"), 1)
        grants = ally.annotations.get("backup_granted_abilities") or []
        self.assertEqual(len(grants), 1)
        self.assertEqual(grants[0]["op"], MIRROR_STYLE_MASTER_ATTACK_OP)
        self.assertEqual(grants[0]["duration"], "until_end_of_turn")

    def test_mirror_style_master_modified_detection_p2_sb_82(self):
        db, engine = _make_engine_and_db()
        plain = _place_card_on_battlefield(engine, db, "p1", "Grizzly Bears")
        with_counter = _place_card_on_battlefield(engine, db, "p1", "Grizzly Bears", counters={"+1/+1": 1})
        equipped = _place_card_on_battlefield(engine, db, "p1", "Grizzly Bears")
        _place_card_on_battlefield(engine, db, "p1", "Skullclamp", attached_to=equipped.ref)
        friendly_aura_host = _place_card_on_battlefield(engine, db, "p1", "Grizzly Bears")
        _place_card_on_battlefield(engine, db, "p1", "Pacifism", attached_to=friendly_aura_host.ref)
        enemy_aura_host = _place_card_on_battlefield(engine, db, "p1", "Grizzly Bears")
        _place_card_on_battlefield(engine, db, "p2", "Pacifism", attached_to=enemy_aura_host.ref)

        self.assertFalse(is_modified_creature(engine.state, plain, db))
        self.assertTrue(is_modified_creature(engine.state, with_counter, db))
        self.assertTrue(is_modified_creature(engine.state, equipped, db))
        self.assertTrue(is_modified_creature(engine.state, friendly_aura_host, db))
        self.assertFalse(is_modified_creature(engine.state, enemy_aura_host, db))

    def test_mirror_style_master_attack_creates_tapped_attacking_copies_p2_sb_82(self):
        db, engine = _make_engine_and_db()
        msm = _place_card_on_battlefield(engine, db, "p1", MIRROR_STYLE_MASTER_NAME, counters={"+1/+1": 1})
        plain = _place_card_on_battlefield(engine, db, "p1", "Grizzly Bears")
        other_mod = _place_card_on_battlefield(engine, db, "p1", "Grizzly Bears", counters={"+1/+1": 2})

        engine.state.combat.attackers = {
            msm.ref: "p2",
            plain.ref: "p2",
            other_mod.ref: "p2",
        }
        mod_list = attacking_modified_creatures(engine.state, db, controller="p1")
        self.assertEqual({c.ref for c in mod_list}, {msm.ref, other_mod.ref})

        item = queue_mirror_style_master_attack_trigger(engine, msm)
        intent = bind_p2_b3_22_effect(engine, item, item.context["effects"][0])
        self.assertIsInstance(intent, MirrorStyleMasterAttackIntent)
        res = execute_creation_intent(engine, intent)
        self.assertEqual(len(res["created"]), 2)
        self.assertEqual(res["exile_at"], "end_of_combat")
        for ref in res["created"]:
            tok = next(c for c in engine.state.cards.values() if c.ref == ref)
            self.assertTrue(tok.is_token)
            self.assertTrue(tok.tapped)
            self.assertEqual(tok.zone, "battlefield")
            self.assertEqual(tok.controller, "p1")

    def test_rashmi_and_ragavan_first_spell_treasure_and_free_cast_p2_sb_82(self):
        db, engine = _make_engine_and_db()
        rar = _place_card_on_battlefield(engine, db, "p1", RASHMI_AND_RAGAVAN_NAME)
        # Put a MV-1 non-land spell on top of p2's library; p1 starts with 1 artifact (Sol Ring).
        # Creating the Treasure makes artifacts=2, so MV 1 < 2 -> free-cast eligible!
        _place_card_on_battlefield(engine, db, "p1", "Sol Ring")
        top_card = _push_to_top_of_library(engine, db, "p2", "Lightning Bolt")

        self.assertTrue(is_first_spell_this_turn(engine.state, "p1"))
        item = queue_rashmi_and_ragavan_spell_cast_trigger(engine, rar, target_opponent="p2")
        self.assertIsNotNone(item)
        intent = bind_p2_b3_22_effect(engine, item, item.context["effects"][0])
        self.assertIsInstance(intent, RashmiAndRagavanTriggerIntent)

        res = execute_creation_intent(engine, intent)
        self.assertEqual(res["exiled"], top_card.ref)
        self.assertEqual(len(res["treasure"]), 1)
        self.assertEqual(res["artifact_count"], 2)
        self.assertTrue(res["free_cast_eligible"])
        self.assertEqual(count_controlled_artifacts(engine.state, db, "p1", host=engine), 2)
        self.assertEqual(engine.state.cards[top_card.object_id].zone, "exile")
        self.assertTrue(is_castable_free_by_rashmi(engine.state.cards[top_card.object_id], db, 2))

        # Choice handler: accept free cast
        handler = RashmiAndRagavanChoiceHandler()
        ctx = SimpleNamespace(actor="p1", stack_controller="p1", stack_ref=item.ref)
        prep = handler.prepare(
            {"controller": "p1", "stack_ref": item.ref, "exiled_card_ref": top_card.ref},
            ctx,
        )
        self.assertEqual(prep.request.choice.visibility, "actor_private")
        comp_free = handler.complete(
            prep.continuation_effect,
            {"selected_refs": [top_card.ref]},
            ctx,
        )
        self.assertIsInstance(comp_free.intents[0], RashmiAndRagavanFreeCastIntent)
        free_res = execute_creation_intent(engine, comp_free.intents[0])
        self.assertTrue(free_res["cast"])
        self.assertTrue(free_res["without_paying_mana_cost"])

        # Decline free cast -> grants cast-this-turn permission
        comp_decline = handler.complete(prep.continuation_effect, {"selected_refs": []}, ctx)
        self.assertIsInstance(comp_decline.intents[0], RashmiAndRagavanGrantPermissionIntent)
        grant_res = execute_creation_intent(engine, comp_decline.intents[0])
        self.assertTrue(grant_res["permission_granted"])
        self.assertFalse(grant_res["without_paying_mana_cost"])

        # Wrong actor rejected
        bad_ctx = SimpleNamespace(actor="p2", stack_controller="p1", stack_ref=item.ref)
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                {"controller": "p1", "stack_ref": item.ref, "exiled_card_ref": top_card.ref},
                bad_ctx,
            )

    def test_rashmi_and_ragavan_land_and_second_spell_p2_sb_82(self):
        db, engine = _make_engine_and_db()
        rar = _place_card_on_battlefield(engine, db, "p1", RASHMI_AND_RAGAVAN_NAME)
        land_top = _push_to_top_of_library(engine, db, "p2", "Mountain")

        item = queue_rashmi_and_ragavan_spell_cast_trigger(engine, rar, target_opponent="p2")
        intent = bind_p2_b3_22_effect(engine, item, item.context["effects"][0])
        res = execute_creation_intent(engine, intent)
        self.assertEqual(res["exiled"], land_top.ref)
        self.assertEqual(len(res["treasure"]), 1)
        self.assertFalse(res["free_cast_eligible"])
        self.assertFalse(res["permission_granted"])

        # Record 2 spells cast this turn -> second spell must not trigger
        turn_no = int(getattr(engine.state, "turn_sequence", 0) or getattr(engine.state, "turn", 0) or 0)
        base_rev = int(getattr(engine.state, "revision", 0) or 0)
        engine.state.events.append(
            Event(
                event_id="ev-cast-1",
                revision=base_rev + 1,
                turn_sequence=turn_no,
                active_player="p1",
                phase="main1",
                step="main",
                actor="p1",
                code="spell.cast",
                summary="cast 1",
            )
        )
        engine.state.events.append(
            Event(
                event_id="ev-cast-2",
                revision=base_rev + 2,
                turn_sequence=turn_no,
                active_player="p1",
                phase="main1",
                step="main",
                actor="p1",
                code="spell.cast",
                summary="cast 2",
            )
        )
        self.assertFalse(is_first_spell_this_turn(engine.state, "p1"))
        self.assertIsNone(queue_rashmi_and_ragavan_spell_cast_trigger(engine, rar, target_opponent="p2"))

    def test_rashmi_and_ragavan_empty_library_still_creates_treasure_p2_sb_82(self):
        db, engine = _make_engine_and_db()
        rar = _place_card_on_battlefield(engine, db, "p1", RASHMI_AND_RAGAVAN_NAME)
        engine.state.players["p2"].zones["library"].clear()

        item = queue_rashmi_and_ragavan_spell_cast_trigger(engine, rar, target_opponent="p2")
        intent = bind_p2_b3_22_effect(engine, item, item.context["effects"][0])
        res = execute_creation_intent(engine, intent)
        self.assertIsNone(res["exiled"])
        self.assertEqual(len(res["treasure"]), 1)
        self.assertFalse(res["free_cast_eligible"])
        self.assertFalse(res["permission_granted"])


if __name__ == "__main__":
    unittest.main()
