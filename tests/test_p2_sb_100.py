"""Stage B real CommanderEngine tests for P2 Batch 3 ``p2-sb-100`` (``p2-b3-40``).

Covers 2 cards:
1. Grell Philosopher (``d5dc00cb-1510-4ce9-8dd9-0722f65d34b4``, CLB)
   - ``Aberrant Tinkering — When this creature enters and at the beginning of
     your upkeep, each Horror you control gains all activated abilities of
     target artifact an opponent controls until end of turn. You may spend blue
     mana as though it were mana of any color to activate those abilities.``
2. Haunted One (``689cd6a8-8be0-49a6-9758-a81cc9f55cc8``, CLB)
   - ``Commander creatures you own have "Whenever this creature becomes tapped,
     it and other creatures you control that share a creature type with it each
     get +2/+0 and gain undying until end of turn."`` (reminder text stripped)
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceError,
    SemanticChoiceRequest,
)
from quorune.semantic_runtime.static_control_03_runtime import (
    GRELL_PHILOSOPHER_CAPABILITY,
    GRELL_PHILOSOPHER_CARD_ANNOTATION_KEY,
    GRELL_PHILOSOPHER_EVENT,
    GRELL_PHILOSOPHER_FIZZLE_EVENT,
    GRELL_PHILOSOPHER_MANA_SPEND_RULE,
    GRELL_PHILOSOPHER_NAME,
    GRELL_PHILOSOPHER_OP,
    GRELL_PHILOSOPHER_ORACLE_ID,
    GrellPhilosopherGrantIntent,
    HAUNTED_ONE_CAPABILITY,
    HAUNTED_ONE_CARD_ANNOTATION_KEY,
    HAUNTED_ONE_NAME,
    HAUNTED_ONE_ORACLE_ID,
    HAUNTED_ONE_TAP_EVENT,
    HAUNTED_ONE_TAP_OP,
    HAUNTED_ONE_UNDYING_EVENT,
    HAUNTED_ONE_UNDYING_OP,
    HAUNTED_ONE_UNDYING_SKIPPED_EVENT,
    HauntedOneTapBuffIntent,
    HauntedOneUndyingReturnIntent,
    P2_B3_40_OPS,
    bind_p2_b3_40_effect,
    can_spend_blue_as_any_color_for_grant,
    cleanup_p2_b3_40_end_of_turn,
    execute_p2_b3_40_intent,
    extract_activated_abilities,
    haunted_one_active_for_owner,
    spend_blue_as_any_color,
)
from quorune.semantics import SemanticRegistry

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_40.json"
_TARGET_ORACLE_IDS = (GRELL_PHILOSOPHER_ORACLE_ID, HAUNTED_ONE_ORACLE_ID)


def _cloned_registry_with_sb100_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    existing_ids = {c["id"] for c in raw["capabilities"]}
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (GRELL_PHILOSOPHER_CAPABILITY, HAUNTED_ONE_CAPABILITY):
        if cap_id in existing_ids:
            continue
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
        existing_ids.add(cap_id)
    return CapabilityRegistry(raw)


def _build_engine(
    db: CardDatabase,
    *,
    seats: tuple[str, ...] = ("A", "B", "C", "D"),
    seed: int = 10001,
) -> CommanderEngine:
    deck = DeckDefinition(
        "P2 SB100 Test",
        (DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)),
        ("Isamaru, Hound of Konda",),
    )
    decks = {seat: deck for seat in seats}
    engine = CommanderEngine.create(
        db,
        decks,
        first_player=seats[0],
        config=GameConfig(seed=seed),
    )
    engine.capabilities = _cloned_registry_with_sb100_trusted()
    if engine.semantics is None:
        engine.semantics = SemanticRegistry()
    return engine


def _put_on_battlefield(
    engine: CommanderEngine,
    owner: str,
    *,
    controller: str | None = None,
    ref: str,
    name: str,
    type_line: str,
    oracle_text: str = "",
    oracle_id: str | None = None,
    power: str | None = None,
    toughness: str | None = None,
    is_commander: bool = False,
) -> CardInstance:
    ctrl = controller or owner
    oid = f"obj-{ref}"
    resolved_oracle_id = oracle_id
    if resolved_oracle_id is None:
        resolved_oracle_id = engine.card_db.lookup(name).oracle_id
    copy_overrides: dict[str, object] = {
        "name": name,
        "type_line": type_line,
        "oracle_text": oracle_text,
    }
    if power is not None:
        copy_overrides["power"] = power
    if toughness is not None:
        copy_overrides["toughness"] = toughness
    annotations: dict[str, object] = {
        "type_line": type_line,
        "oracle_text": oracle_text,
        "copy_overrides": copy_overrides,
    }
    if is_commander:
        annotations["is_commander"] = True
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=resolved_oracle_id,
        printed_name=name,
        owner=owner,
        controller=ctrl,
        zone="battlefield",
        is_commander=is_commander,
        annotations=annotations,
    )
    engine.state.cards[oid] = card
    engine.state.players[ctrl].zones["battlefield"].append(oid)
    return card


class _SimpleQuery:
    def __init__(self, engine: CommanderEngine) -> None:
        self._engine = engine

    def objects(self, zones: tuple[str, ...] = ("battlefield",), controller: str | None = None):
        rows = []
        for card in self._engine.state.cards.values():
            if card.zone not in zones:
                continue
            if controller is not None and card.controller != controller:
                continue
            rows.append(card)
        return tuple(rows)


class _SimpleChoiceContext:
    def __init__(self, engine: CommanderEngine, controller: str) -> None:
        self.query = _SimpleQuery(engine)
        self.controller = controller
        self.state = engine.state


class TestP2SB100WireSpecs(unittest.TestCase):
    def test_wire_spec_loads_and_has_no_oracle_ids(self) -> None:
        raw = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        self.assertEqual(len(raw["handlers"]), 2)
        dumped = _WIRE_SPEC_PATH.read_text(encoding="utf-8")
        self.assertNotIn("oracle_id", dumped)
        self.assertNotIn("oracle_text_hash", dumped)
        for oid in _TARGET_ORACLE_IDS:
            self.assertNotIn(oid, dumped)

        # Reminder text stripped on Haunted One
        haunted_handler = next(h for h in raw["handlers"] if h["card_name"] == HAUNTED_ONE_NAME)
        self.assertNotIn("(", haunted_handler["nodes"][0]["match"]["exact_material"])
        self.assertNotIn(")", haunted_handler["nodes"][0]["match"]["exact_material"])

        handlers = load_p2_wire_spec_handlers()
        handler_names = {n for h in handlers for n in h.face_names}
        self.assertIn(GRELL_PHILOSOPHER_NAME, handler_names)
        self.assertIn(HAUNTED_ONE_NAME, handler_names)

    def test_choice_handlers_registered_in_defaults_p2_sb_100(self) -> None:
        registry = default_semantic_choice_registry()
        for op in (GRELL_PHILOSOPHER_OP, HAUNTED_ONE_TAP_OP, HAUNTED_ONE_UNDYING_OP):
            self.assertIn(op, P2_B3_40_OPS)
            self.assertIsNotNone(registry.handler_for_operation(op))


class TestGrellPhilosopherSB100(unittest.TestCase):
    def setUp(self) -> None:
        self.db = CardDatabase(resolve_pinned_card_db())
        self.engine = _build_engine(self.db, seed=10011)

    def test_grants_activated_abilities_to_horrors_only_and_blue_mana_rule(self) -> None:
        grell = _put_on_battlefield(
            self.engine,
            "A",
            ref="grell-1",
            name=GRELL_PHILOSOPHER_NAME,
            type_line="Creature — Horror Wizard",
            oracle_id=GRELL_PHILOSOPHER_ORACLE_ID,
            power="1",
            toughness="4",
        )
        other_horror = _put_on_battlefield(
            self.engine,
            "A",
            ref="horror-2",
            name="Chasm Skulker",
            type_line="Creature — Squid Horror",
            power="1",
            toughness="1",
        )
        non_horror = _put_on_battlefield(
            self.engine,
            "A",
            ref="soldier-1",
            name="Savannah Lions",
            type_line="Creature — Cat",
            power="2",
            toughness="1",
        )
        opp_artifact = _put_on_battlefield(
            self.engine,
            "B",
            ref="art-1",
            name="Teferi's Puzzle Box",
            type_line="Artifact",
            oracle_id="37abcc92-9466-47ea-9e0b-5eda2eb62c8e",
            oracle_text="{2}{R}, {T}: Deal 2 damage to any target. (Reminder text.)\n{T}: Add {G}.",
        )

        extracted = extract_activated_abilities(opp_artifact)
        self.assertEqual(len(extracted), 2)
        self.assertEqual(extracted[0]["cost"], "{2}{R}, {T}")
        self.assertNotIn("Reminder", extracted[0]["effect"])

        res = execute_p2_b3_40_intent(
            self.engine,
            GrellPhilosopherGrantIntent(
                actor="A",
                target_artifact_ref=opp_artifact.ref,
                target_artifact_logical_id=opp_artifact.logical_object_id,
                source_object_id=grell.object_id,
            ),
        )
        self.assertFalse(res["fizzled"])
        self.assertEqual(res["mana_spend_rule"], GRELL_PHILOSOPHER_MANA_SPEND_RULE)
        self.assertCountEqual(res["affected_object_ids"], [grell.object_id, other_horror.object_id])
        self.assertNotIn(non_horror.object_id, res["affected_object_ids"])

        # Both Horrors have the annotation grant with blue-as-any-color rule
        for h in (grell, other_horror):
            grants = h.annotations.get(GRELL_PHILOSOPHER_CARD_ANNOTATION_KEY, [])
            self.assertEqual(len(grants), 1)
            self.assertTrue(can_spend_blue_as_any_color_for_grant(grants[0]))
            self.assertEqual(len(grants[0]["granted_abilities"]), 2)
        self.assertNotIn(GRELL_PHILOSOPHER_CARD_ANNOTATION_KEY, non_horror.annotations)

        # Spending blue mana as red works
        remaining = spend_blue_as_any_color({"U": 3}, "{2}{R}, {T}")
        self.assertIsNotNone(remaining)
        self.assertEqual(remaining.get("U"), 0)
        self.assertIsNone(spend_blue_as_any_color({"G": 3}, "{2}{R}, {T}"))

        # CR 611.2c: Horror entering AFTER resolution does not receive the grant
        late_horror = _put_on_battlefield(
            self.engine,
            "A",
            ref="horror-late",
            name="Spellskite",
            type_line="Artifact Creature — Phyrexian Horror",
            power="0",
            toughness="4",
        )
        self.assertNotIn(GRELL_PHILOSOPHER_CARD_ANNOTATION_KEY, late_horror.annotations)

        # Event recorded
        codes = [e.code for e in self.engine.state.events]
        self.assertIn(GRELL_PHILOSOPHER_EVENT, codes)

        # End-of-turn cleanup removes grants cleanly
        removed = cleanup_p2_b3_40_end_of_turn(self.engine.state)
        self.assertGreaterEqual(removed, 3)
        self.assertNotIn(GRELL_PHILOSOPHER_CARD_ANNOTATION_KEY, grell.annotations)
        self.assertNotIn(GRELL_PHILOSOPHER_CARD_ANNOTATION_KEY, other_horror.annotations)

    def test_fizzles_when_target_artifact_becomes_illegal(self) -> None:
        grell = _put_on_battlefield(
            self.engine,
            "A",
            ref="grell-f",
            name=GRELL_PHILOSOPHER_NAME,
            type_line="Creature — Horror Wizard",
            oracle_id=GRELL_PHILOSOPHER_ORACLE_ID,
            power="1",
            toughness="4",
        )
        opp_artifact = _put_on_battlefield(
            self.engine,
            "B",
            ref="art-f",
            name="Sol Ring",
            type_line="Artifact",
            oracle_text="{T}: Add {C}{C}.",
        )
        # Controller switches to A before resolution -> no longer an opponent's artifact
        opp_artifact.controller = "A"
        res = execute_p2_b3_40_intent(
            self.engine,
            GrellPhilosopherGrantIntent(
                actor="A",
                target_artifact_ref=opp_artifact.ref,
                target_artifact_logical_id=opp_artifact.logical_object_id,
                source_object_id=grell.object_id,
            ),
        )
        self.assertTrue(res["fizzled"])
        self.assertEqual(res["affected_object_ids"], ())
        self.assertIn(GRELL_PHILOSOPHER_FIZZLE_EVENT, [e.code for e in self.engine.state.events])

    def test_choice_handler_prompts_and_validates_opponent_artifacts(self) -> None:
        grell = _put_on_battlefield(
            self.engine,
            "A",
            ref="grell-c",
            name=GRELL_PHILOSOPHER_NAME,
            type_line="Creature — Horror Wizard",
            oracle_id=GRELL_PHILOSOPHER_ORACLE_ID,
            power="1",
            toughness="4",
        )
        art_b = _put_on_battlefield(
            self.engine, "B", ref="art-b", name="Mana Crypt", type_line="Artifact", oracle_text="{T}: Add {C}{C}."
        )
        art_c = _put_on_battlefield(
            self.engine, "C", ref="art-c", name="Sol Ring", type_line="Artifact", oracle_text="{T}: Add {C}{C}."
        )
        _put_on_battlefield(
            self.engine, "A", ref="art-own", name="Sol Ring", type_line="Artifact", oracle_id="6ad8011d-3471-4369-9d68-b264cc027487", oracle_text="{T}: Add {C}{C}."
        )

        handler = default_semantic_choice_registry().handler_for_operation(GRELL_PHILOSOPHER_OP)
        ctx = _SimpleChoiceContext(self.engine, "A")
        item = StackItem(
            stack_id="stk-1",
            ref="stk-1",
            kind="trigger",
            label="Aberrant Tinkering",
            controller="A",
            source_object_id=grell.object_id,
        )
        bound = bind_p2_b3_40_effect(
            self.engine,
            item,
            {"op": GRELL_PHILOSOPHER_OP, "p2_b3_40_version": 1, "player": "$controller"},
        )
        prep = handler.prepare(bound, ctx)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.visibility, "actor_private")
        self.assertEqual(prep.request.choice.legal_refs, (art_b.ref, art_c.ref))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"artifact": "art-own"}, ctx.query)

        completion = handler.complete(prep.continuation_effect, {"artifact": art_c.ref}, ctx.query)
        self.assertEqual(len(completion.intents), 1)
        self.assertEqual(completion.intents[0].target_artifact_ref, art_c.ref)


class TestHauntedOneSB100(unittest.TestCase):
    def setUp(self) -> None:
        self.db = CardDatabase(resolve_pinned_card_db())
        self.engine = _build_engine(self.db, seed=10022)

    def test_tap_trigger_buffs_matching_creature_types_only_and_cleans_up(self) -> None:
        self.assertFalse(haunted_one_active_for_owner(self.engine, "A"))
        haunted = _put_on_battlefield(
            self.engine,
            "A",
            ref="haunted-1",
            name=HAUNTED_ONE_NAME,
            type_line="Legendary Enchantment — Background",
            oracle_id=HAUNTED_ONE_ORACLE_ID,
        )
        self.assertTrue(haunted_one_active_for_owner(self.engine, "A"))

        cmd = _put_on_battlefield(
            self.engine,
            "A",
            ref="cmd-a",
            name="Captain N'ghathrod",
            type_line="Legendary Creature — Horror Pirate",
            power="3",
            toughness="6",
            is_commander=True,
        )
        ally_pirate = _put_on_battlefield(
            self.engine,
            "A",
            ref="pirate-a",
            name="Dockside Extortionist",
            type_line="Creature — Goblin Pirate",
            power="1",
            toughness="2",
        )
        ally_other = _put_on_battlefield(
            self.engine,
            "A",
            ref="bear-a",
            name="Grizzly Bears",
            type_line="Creature — Bear",
            power="2",
            toughness="2",
        )
        opp_pirate = _put_on_battlefield(
            self.engine,
            "B",
            ref="pirate-b",
            name="Corsair Captain",
            type_line="Creature — Human Pirate",
            oracle_id="a7ec13c6-7ade-433a-b5a2-047854eef486",
            power="2",
            toughness="2",
        )

        res = execute_p2_b3_40_intent(
            self.engine,
            HauntedOneTapBuffIntent(
                actor="A",
                commander_object_id=cmd.object_id,
                commander_logical_id=cmd.logical_object_id,
                source_object_id=haunted.object_id,
                source_logical_object_id=haunted.logical_object_id,
            ),
        )
        self.assertCountEqual(res["affected_object_ids"], [cmd.object_id, ally_pirate.object_id])
        self.assertNotIn(ally_other.object_id, res["affected_object_ids"])
        self.assertNotIn(opp_pirate.object_id, res["affected_object_ids"])

        # Layer 7c +2/+0 reflected in effective card characteristics
        self.assertEqual(int(self.engine._effective_card_data(cmd)["power"]), 5)
        self.assertEqual(int(self.engine._effective_card_data(cmd)["toughness"]), 6)
        self.assertEqual(int(self.engine._effective_card_data(ally_pirate)["power"]), 3)
        self.assertEqual(int(self.engine._effective_card_data(ally_pirate)["toughness"]), 2)
        self.assertEqual(int(self.engine._effective_card_data(ally_other)["power"]), 2)
        self.assertEqual(int(self.engine._effective_card_data(opp_pirate)["power"]), 2)

        self.assertIn(HAUNTED_ONE_CARD_ANNOTATION_KEY, cmd.annotations)
        self.assertIn(HAUNTED_ONE_CARD_ANNOTATION_KEY, ally_pirate.annotations)
        self.assertIn(HAUNTED_ONE_TAP_EVENT, [e.code for e in self.engine.state.events])

        # Cleanup removes annotations
        removed = cleanup_p2_b3_40_end_of_turn(self.engine.state)
        self.assertGreaterEqual(removed, 3)
        self.assertNotIn(HAUNTED_ONE_CARD_ANNOTATION_KEY, cmd.annotations)
        self.assertNotIn(HAUNTED_ONE_CARD_ANNOTATION_KEY, ally_pirate.annotations)

    def test_undying_returns_with_plus_one_counter_or_skips_when_already_countered(self) -> None:
        ally = _put_on_battlefield(
            self.engine,
            "A",
            ref="pirate-u",
            name="Spectral Sailor",
            type_line="Creature — Spirit Pirate",
            power="1",
            toughness="1",
        )
        # Move to graveyard to simulate dying with 0 +1/+1 counters
        self.engine.move_card(ally.object_id, "graveyard")
        self.assertEqual(self.engine.state.cards[ally.object_id].zone, "graveyard")

        ret = execute_p2_b3_40_intent(
            self.engine,
            HauntedOneUndyingReturnIntent(
                actor="A",
                card_object_id=ally.object_id,
                card_logical_id=ally.logical_object_id,
                plus_one_counters_at_death=0,
            ),
        )
        self.assertTrue(ret["returned"])
        self.assertEqual(ret["owner"], "A")
        self.assertEqual(ret["plus_one_counters"], 1)
        returned_card = self.engine.state.cards[ret["card_object_id"]]
        self.assertEqual(returned_card.zone, "battlefield")
        self.assertEqual(returned_card.controller, "A")
        self.assertEqual(returned_card.counters.get("+1/+1", 0), 1)
        self.assertIn(HAUNTED_ONE_UNDYING_EVENT, [e.code for e in self.engine.state.events])

        # Dying again WITH a +1/+1 counter does NOT return (CR 702.93a)
        self.engine.move_card(returned_card.object_id, "graveyard")
        skip = execute_p2_b3_40_intent(
            self.engine,
            HauntedOneUndyingReturnIntent(
                actor="A",
                card_object_id=returned_card.object_id,
                card_logical_id=returned_card.logical_object_id,
                plus_one_counters_at_death=1,
            ),
        )
        self.assertFalse(skip["returned"])
        self.assertEqual(skip["reason"], "had_plus_one_counter")
        self.assertEqual(self.engine.state.cards[returned_card.object_id].zone, "graveyard")
        self.assertIn(HAUNTED_ONE_UNDYING_SKIPPED_EVENT, [e.code for e in self.engine.state.events])

    def test_choice_handlers_auto_continue(self) -> None:
        reg = default_semantic_choice_registry()
        ctx = _SimpleChoiceContext(self.engine, "A")

        tap_handler = reg.handler_for_operation(HAUNTED_ONE_TAP_OP)
        tap_prep = tap_handler.prepare(
            {
                "op": HAUNTED_ONE_TAP_OP,
                "p2_b3_40_version": 1,
                "_actor": "A",
                "_commander_object_id": "obj-cmd-a",
                "_commander_logical_id": "log-cmd-a",
            },
            ctx,
        )
        self.assertIsInstance(tap_prep.auto_continue, AutoContinue)
        self.assertIsNone(tap_prep.request)
        self.assertEqual(len(tap_prep.preparation_intents), 1)

        undying_handler = reg.handler_for_operation(HAUNTED_ONE_UNDYING_OP)
        undying_prep = undying_handler.prepare(
            {
                "op": HAUNTED_ONE_UNDYING_OP,
                "p2_b3_40_version": 1,
                "_actor": "A",
                "_card_object_id": "obj-pirate-u",
                "_card_logical_id": "log-pirate-u",
                "_plus_one_counters_at_death": 0,
            },
            ctx,
        )
        self.assertIsInstance(undying_prep.auto_continue, AutoContinue)
        self.assertIsNone(undying_prep.request)
        self.assertEqual(len(undying_prep.preparation_intents), 1)


if __name__ == "__main__":
    unittest.main()
