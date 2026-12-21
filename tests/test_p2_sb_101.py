"""Stage B real CommanderEngine tests for P2 Batch 3 ``p2-sb-101`` (``p2-b3-41``).

Covers 2 cards:
1. Journey to the Lost City (``a5f5e662-b32c-44f1-848d-0228f0fe1eb6``)
   - ``At the beginning of your upkeep, exile the top four cards of your library,
     then roll a d20.``
   - ``1—9 | You may put a land card from among those cards onto the battlefield.``
   - ``10—19 | Create a 2/2 green Wolf creature token, then put a +1/+1 counter
     on it for each creature card among those cards.``
   - ``20 | Put all permanent cards exiled with this enchantment onto the
     battlefield, then sacrifice it.``

2. Psionic Ritual (``1c3e6980-97fe-4e15-93a0-368280da8608``)
   - ``Replicate—Tap an untapped Horror you control.``
   - ``Exile target instant or sorcery card from a graveyard and copy it. You
     may cast the copy without paying its mana cost.``
   - ``Exile Psionic Ritual.``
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
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_choices.bounce_exile_06_choices import (
    JourneyToTheLostCityChoiceHandler,
    PsionicRitualExileSelfChoiceHandler,
    PsionicRitualReplicateTriggerHandler,
    PsionicRitualResolveChoiceHandler,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.bounce_exile_journey_psionic_runtime import (
    JOURNEY_CAPABILITY,
    JOURNEY_EXILE_LINK_KEY,
    JOURNEY_NAME,
    JOURNEY_ORACLE_ID,
    JOURNEY_UPKEEP_OP,
    P2_B3_41_OPS,
    PSIONIC_RITUAL_EXILE_SELF_CAPABILITY,
    PSIONIC_RITUAL_EXILE_SELF_OP,
    PSIONIC_RITUAL_NAME,
    PSIONIC_RITUAL_ORACLE_ID,
    PSIONIC_RITUAL_REPLICATE_CAPABILITY,
    PSIONIC_RITUAL_REPLICATE_OP,
    PSIONIC_RITUAL_RESOLVE_CAPABILITY,
    PSIONIC_RITUAL_RESOLVE_OP,
    bind_p2_b3_41_effect,
    eligible_psionic_ritual_horrors,
    execute_p2_b3_41_intent,
    pay_psionic_ritual_replicate_cost,
    psionic_ritual_replicate_trigger_items,
)

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_41.json"


def _cloned_registry_with_sb101_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    existing = {c["id"]: c for c in raw["capabilities"]}
    for cap_id in (
        JOURNEY_CAPABILITY,
        PSIONIC_RITUAL_REPLICATE_CAPABILITY,
        PSIONIC_RITUAL_RESOLVE_CAPABILITY,
        PSIONIC_RITUAL_EXILE_SELF_CAPABILITY,
    ):
        if cap_id in existing:
            existing[cap_id].update(
                dependencies=[],
                dependency_fail_closed_status="passed",
                dependency_fail_closed_rationale="",
                status="trusted",
                blockers=[],
            )
        else:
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


def _build_engine(
    db: CardDatabase,
    *,
    seats: tuple[str, ...] = ("A", "B"),
    seed: int = 10101,
) -> CommanderEngine:
    deck = DeckDefinition(
        "P2 SB101 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {seat: deck for seat in seats}
    engine = CommanderEngine.create(db, decks, first_player=seats[0], config=GameConfig(seed=seed))
    engine.capability_registry = _cloned_registry_with_sb101_trusted()
    return engine


def _add_card(
    engine: CommanderEngine,
    db: CardDatabase,
    name: str,
    *,
    owner: str = "A",
    controller: str | None = None,
    zone: str = "battlefield",
    tapped: bool = False,
    summoning_sick: bool = False,
) -> CardInstance:
    rec = db.lookup(name)
    ref = engine._next_ref("C")
    oid = engine._stable_runtime_id("card", ref)
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=controller or owner,
        zone=zone,
        tapped=tapped,
        entered_battlefield_turn_sequence=(
            engine.state.turn_sequence if summoning_sick else 0
        ),
    )
    card.annotations = {"type_line": rec.type_line}
    engine.state.cards[oid] = card
    if zone != "stack":
        zone_list = engine.state.players[card.owner if zone != "battlefield" else card.controller].zones[zone]
        zone_list.append(oid)
    return card


def _push_stack_item(
    engine: CommanderEngine,
    *,
    kind: str,
    controller: str,
    label: str,
    source_object_id: str | None = None,
    card_object_id: str | None = None,
    targets: list[str] | None = None,
    context: dict | None = None,
) -> StackItem:
    ref = engine._next_ref("S")
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind=kind,
        controller=controller,
        label=label,
        source_object_id=source_object_id,
        card_object_id=card_object_id,
        targets=list(targets or ()),
        visibility=list(engine.seats),
        context={"currently_resolving": True, **(context or {})},
    )
    engine.state.stack.append(item)
    return item


class _StubQuery:
    def __init__(self, engine: CommanderEngine) -> None:
        self._engine = engine

    def objects(self, zones: tuple[str, ...] = (), controller: str | None = None):
        rows = []
        for card in self._engine.state.cards.values():
            if zones and card.zone not in zones:
                continue
            if controller is not None and card.controller != controller:
                continue
            rec = self._engine.card_db.lookup(card.printed_name)
            row = type(
                "Row",
                (),
                {
                    "ref": card.ref,
                    "object_id": card.object_id,
                    "controller": card.controller,
                    "zone": card.zone,
                    "printed_name": card.printed_name,
                    "name": card.printed_name,
                    "type_line": rec.type_line if rec else "",
                },
            )()
            rows.append(row)
        return rows


class _StubContext:
    def __init__(self, engine: CommanderEngine, actor: str, stack_ref: str) -> None:
        self.actor = actor
        self.query = _StubQuery(engine)
        self.source = type("Src", (), {"stack_ref": stack_ref})()


class P2Sb101WireSpecTests(unittest.TestCase):
    def test_wire_spec_loads_and_matches_oracle_ids_p2_sb_101(self) -> None:
        raw = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        self.assertEqual(len(raw["handlers"]), 2)
        text = _WIRE_SPEC_PATH.read_text(encoding="utf-8")
        self.assertNotIn("oracle_id", text)
        self.assertNotIn("oracle_text_hash", text)

        loaded = load_p2_wire_spec_handlers(_WIRE_SPEC_PATH.parent)
        face_names = set().union(*(h.face_names for h in loaded))
        self.assertIn(JOURNEY_NAME, face_names)
        self.assertIn(PSIONIC_RITUAL_NAME, face_names)

        db = CardDatabase(resolve_pinned_card_db())
        self.assertEqual(db.lookup(JOURNEY_NAME).oracle_id, JOURNEY_ORACLE_ID)
        self.assertEqual(db.lookup(PSIONIC_RITUAL_NAME).oracle_id, PSIONIC_RITUAL_ORACLE_ID)

        for name in (JOURNEY_NAME, PSIONIC_RITUAL_NAME):
            prog = compile_oracle_card(db.lookup(name))
            self.assertIsNotNone(prog)

        reg = default_semantic_choice_registry()
        for op in P2_B3_41_OPS:
            self.assertIsNotNone(reg.handler_for_operation(op))


class P2Sb101JourneyToTheLostCityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = CardDatabase(resolve_pinned_card_db())
        self.engine = _build_engine(self.db)
        self.journey = _add_card(self.engine, self.db, JOURNEY_NAME, owner="A", zone="battlefield")
        self.handler = JourneyToTheLostCityChoiceHandler()

    def _set_library_top(self, names: list[str]) -> list[CardInstance]:
        # Clear player A's library for crisp assertions.
        self.engine.state.players["A"].zones["library"] = []
        created: list[CardInstance] = []
        # Append in reverse so index 0 of `names` is on top (end of list).
        for name in reversed(names):
            created.append(_add_card(self.engine, self.db, name, owner="A", zone="library"))
        return list(reversed(created))

    def test_roll_1_to_9_optional_land_choice_and_decline_p2_sb_101(self) -> None:
        top = self._set_library_top(["Forest", "Grizzly Bears", "Lightning Bolt", "Island"])
        item = _push_stack_item(
            self.engine,
            kind="triggered_ability",
            controller="A",
            label=JOURNEY_NAME,
            source_object_id=self.journey.object_id,
            context={"d20_roll_override": 5},
        )
        bound = bind_p2_b3_41_effect(
            self.engine,
            item,
            {"op": JOURNEY_UPKEEP_OP, "p2_b3_41_version": 1},
        )
        self.assertIsNotNone(bound)
        prep = self.handler.prepare(bound, _StubContext(self.engine, "A", item.ref))
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 1)
        self.assertEqual(prep.request.choice.visibility, "actor_private")

        # Choose Forest to put onto the battlefield.
        comp = self.handler.complete(
            prep.continuation_effect,
            {"land": [top[0].ref]},
            _StubQuery(self.engine),
        )
        self.assertEqual(len(comp.intents), 1)
        _, result = execute_p2_b3_41_intent(self.engine, comp.intents[0])
        self.assertEqual(result["outcome_band"], "1-9")
        self.assertEqual(result["land_put_ref"], top[0].ref)
        self.assertEqual(top[0].zone, "battlefield")
        for other in top[1:]:
            self.assertEqual(other.zone, "exile")
            self.assertEqual(other.annotations.get(JOURNEY_EXILE_LINK_KEY), self.journey.object_id)

    def test_roll_1_to_9_no_lands_auto_continues_p2_sb_101(self) -> None:
        top = self._set_library_top(["Grizzly Bears", "Lightning Bolt", "Giant Growth", "Elvish Mystic"])
        item = _push_stack_item(
            self.engine,
            kind="triggered_ability",
            controller="A",
            label=JOURNEY_NAME,
            source_object_id=self.journey.object_id,
            context={"d20_roll_override": 1},
        )
        bound = bind_p2_b3_41_effect(
            self.engine,
            item,
            {"op": JOURNEY_UPKEEP_OP, "p2_b3_41_version": 1},
        )
        prep = self.handler.prepare(bound, _StubContext(self.engine, "A", item.ref))
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        _, result = execute_p2_b3_41_intent(self.engine, prep.preparation_intents[0])
        self.assertIsNone(result["land_put_ref"])
        for c in top:
            self.assertEqual(c.zone, "exile")

    def test_roll_10_to_19_wolf_token_counts_only_current_exiled_creatures_p2_sb_101(self) -> None:
        # Pre-exile a creature linked to Journey from an earlier upkeep.
        old_creature = _add_card(self.engine, self.db, "Isamaru, Hound of Konda", owner="A", zone="exile")
        old_creature.annotations[JOURNEY_EXILE_LINK_KEY] = self.journey.object_id

        # Current 4 cards contain exactly 2 creatures.
        self._set_library_top(["Grizzly Bears", "Elvish Mystic", "Forest", "Lightning Bolt"])
        item = _push_stack_item(
            self.engine,
            kind="triggered_ability",
            controller="A",
            label=JOURNEY_NAME,
            source_object_id=self.journey.object_id,
            context={"d20_roll_override": 15},
        )
        bound = bind_p2_b3_41_effect(
            self.engine,
            item,
            {"op": JOURNEY_UPKEEP_OP, "p2_b3_41_version": 1},
        )
        prep = self.handler.prepare(bound, _StubContext(self.engine, "A", item.ref))
        self.assertIsNone(prep.request)
        _, result = execute_p2_b3_41_intent(self.engine, prep.preparation_intents[0])
        self.assertEqual(result["outcome_band"], "10-19")
        self.assertEqual(result["counters_added"], 2)
        self.assertIsNotNone(result["wolf_token_ref"])
        wolf = next(c for c in self.engine.state.cards.values() if c.ref == result["wolf_token_ref"])
        self.assertEqual(wolf.counters.get("+1/+1"), 2)

    def test_roll_20_returns_all_linked_permanents_and_sacrifices_self_p2_sb_101(self) -> None:
        old_perm = _add_card(self.engine, self.db, "Forest", owner="A", zone="exile")
        old_perm.annotations[JOURNEY_EXILE_LINK_KEY] = self.journey.object_id
        old_spell = _add_card(self.engine, self.db, "Lightning Bolt", owner="A", zone="exile")
        old_spell.annotations[JOURNEY_EXILE_LINK_KEY] = self.journey.object_id

        top = self._set_library_top(["Grizzly Bears", "Plains", "Giant Growth", "Sol Ring"])
        item = _push_stack_item(
            self.engine,
            kind="triggered_ability",
            controller="A",
            label=JOURNEY_NAME,
            source_object_id=self.journey.object_id,
            context={"d20_roll_override": 20},
        )
        bound = bind_p2_b3_41_effect(
            self.engine,
            item,
            {"op": JOURNEY_UPKEEP_OP, "p2_b3_41_version": 1},
        )
        prep = self.handler.prepare(bound, _StubContext(self.engine, "A", item.ref))
        self.assertIsNone(prep.request)
        _, result = execute_p2_b3_41_intent(self.engine, prep.preparation_intents[0])
        self.assertEqual(result["outcome_band"], "20")
        self.assertTrue(result["sacrificed_source"])
        self.assertEqual(self.journey.zone, "graveyard")
        self.assertEqual(old_perm.zone, "battlefield")
        self.assertEqual(old_spell.zone, "exile")
        # Grizzly Bears, Plains, Sol Ring -> battlefield; Giant Growth -> exile.
        self.assertEqual(top[0].zone, "battlefield")
        self.assertEqual(top[1].zone, "battlefield")
        self.assertEqual(top[2].zone, "exile")
        self.assertEqual(top[3].zone, "battlefield")


class P2Sb101PsionicRitualTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = CardDatabase(resolve_pinned_card_db())
        self.engine = _build_engine(self.db)
        self.ritual = _add_card(self.engine, self.db, PSIONIC_RITUAL_NAME, owner="A", zone="stack")
        self.bolt = _add_card(self.engine, self.db, "Lightning Bolt", owner="B", zone="graveyard")

    def test_replicate_taps_horrors_including_summoning_sick_and_creates_copies_p2_sb_101(self) -> None:
        horror_ok = _add_card(
            self.engine, self.db, "Thing in the Ice", owner="A", zone="battlefield", summoning_sick=True
        )
        horror_tapped = _add_card(
            self.engine, self.db, "Thing in the Ice", owner="A", zone="battlefield", tapped=True
        )
        non_horror = _add_card(self.engine, self.db, "Grizzly Bears", owner="A", zone="battlefield")

        eligible = eligible_psionic_ritual_horrors(self.engine, "A")
        self.assertEqual([c.ref for c in eligible], [horror_ok.ref])

        with self.assertRaises(SemanticNodeError):
            pay_psionic_ritual_replicate_cost(self.engine, "A", [horror_tapped.ref])
        with self.assertRaises(SemanticNodeError):
            pay_psionic_ritual_replicate_cost(self.engine, "A", [non_horror.ref])
        with self.assertRaises(SemanticNodeError):
            pay_psionic_ritual_replicate_cost(self.engine, "A", [horror_ok.ref, horror_ok.ref])

        fact = pay_psionic_ritual_replicate_cost(self.engine, "A", [horror_ok.ref])
        self.assertEqual(fact["count"], 1)
        self.assertTrue(horror_ok.tapped)

        spell = _push_stack_item(
            self.engine,
            kind="spell",
            controller="A",
            label=PSIONIC_RITUAL_NAME,
            source_object_id=self.ritual.object_id,
            card_object_id=self.ritual.object_id,
            targets=[self.bolt.ref],
            context={"currently_resolving": False},
        )
        triggers = psionic_ritual_replicate_trigger_items(
            self.engine,
            spell=spell,
            card=self.ritual,
            program=None,
            replicate_fact=fact,
        )
        self.assertEqual(len(triggers), 1)
        trig = triggers[0]
        trig.context["currently_resolving"] = True
        self.engine.state.stack.append(trig)

        bound = bind_p2_b3_41_effect(
            self.engine,
            trig,
            {"op": PSIONIC_RITUAL_REPLICATE_OP, "p2_b3_41_version": 1},
        )
        handler = PsionicRitualReplicateTriggerHandler()
        prep = handler.prepare(bound, _StubContext(self.engine, "A", trig.ref))
        self.assertIsNone(prep.request)
        _, created_refs = execute_p2_b3_41_intent(self.engine, prep.preparation_intents[0])
        self.assertEqual(len(created_refs), 1)
        copy_item = next(s for s in self.engine.state.stack if s.ref == created_refs[0])
        self.assertTrue(copy_item.context.get("is_copy"))
        self.assertEqual(copy_item.targets, [self.bolt.ref])

    def test_resolve_cast_copy_and_exile_self_p2_sb_101(self) -> None:
        spell = _push_stack_item(
            self.engine,
            kind="spell",
            controller="A",
            label=PSIONIC_RITUAL_NAME,
            source_object_id=self.ritual.object_id,
            card_object_id=self.ritual.object_id,
            targets=[self.bolt.ref],
            context={"target_logical_ids": [self.bolt.logical_object_id]},
        )
        resolve_handler = PsionicRitualResolveChoiceHandler()
        bound_resolve = bind_p2_b3_41_effect(
            self.engine,
            spell,
            {"op": PSIONIC_RITUAL_RESOLVE_OP, "p2_b3_41_version": 1},
        )
        prep = resolve_handler.prepare(bound_resolve, _StubContext(self.engine, "A", spell.ref))
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ScalarChoice)

        with self.assertRaises(SemanticChoiceError):
            resolve_handler.complete(prep.continuation_effect, {"cast_copy": "invalid"}, _StubQuery(self.engine))

        comp = resolve_handler.complete(prep.continuation_effect, {"cast_copy": "cast"}, _StubQuery(self.engine))
        _, res = execute_p2_b3_41_intent(self.engine, comp.intents[0])
        self.assertFalse(res["fizzled"])
        self.assertTrue(res["copy_cast"])
        self.assertEqual(self.bolt.zone, "exile")
        self.assertIsNotNone(res["copy_stack_ref"])

        # Pop the cast copy temporarily so spell is on top for exile-self step.
        copy_item = self.engine.state.stack.pop()
        self.assertEqual(copy_item.ref, res["copy_stack_ref"])
        self.assertTrue(copy_item.context.get("cast_without_paying_mana_cost"))

        exile_handler = PsionicRitualExileSelfChoiceHandler()
        bound_exile = bind_p2_b3_41_effect(
            self.engine,
            spell,
            {"op": PSIONIC_RITUAL_EXILE_SELF_OP, "p2_b3_41_version": 1},
        )
        prep_exile = exile_handler.prepare(bound_exile, _StubContext(self.engine, "A", spell.ref))
        _, exile_res = execute_p2_b3_41_intent(self.engine, prep_exile.preparation_intents[0])
        self.assertTrue(exile_res["exiled_self"])
        self.assertEqual(self.ritual.zone, "exile")

    def test_resolve_decline_copy_and_fizzle_skips_exile_self_p2_sb_101(self) -> None:
        # Decline case
        spell = _push_stack_item(
            self.engine,
            kind="spell",
            controller="A",
            label=PSIONIC_RITUAL_NAME,
            source_object_id=self.ritual.object_id,
            card_object_id=self.ritual.object_id,
            targets=[self.bolt.ref],
            context={"target_logical_ids": [self.bolt.logical_object_id]},
        )
        resolve_handler = PsionicRitualResolveChoiceHandler()
        bound_resolve = bind_p2_b3_41_effect(
            self.engine, spell, {"op": PSIONIC_RITUAL_RESOLVE_OP, "p2_b3_41_version": 1}
        )
        prep = resolve_handler.prepare(bound_resolve, _StubContext(self.engine, "A", spell.ref))
        comp = resolve_handler.complete(prep.continuation_effect, {"cast_copy": "decline"}, _StubQuery(self.engine))
        _, res = execute_p2_b3_41_intent(self.engine, comp.intents[0])
        self.assertFalse(res["fizzled"])
        self.assertFalse(res["copy_cast"])
        self.assertEqual(self.bolt.zone, "exile")

        # Fizzle case
        self.engine.state.stack.clear()
        ritual2 = _add_card(self.engine, self.db, PSIONIC_RITUAL_NAME, owner="A", zone="stack")
        spell2 = _push_stack_item(
            self.engine,
            kind="spell",
            controller="A",
            label=PSIONIC_RITUAL_NAME,
            source_object_id=ritual2.object_id,
            card_object_id=ritual2.object_id,
            targets=[self.bolt.ref],  # already exiled!
            context={"target_logical_ids": [self.bolt.logical_object_id]},
        )
        bound_fizzle = bind_p2_b3_41_effect(
            self.engine, spell2, {"op": PSIONIC_RITUAL_RESOLVE_OP, "p2_b3_41_version": 1}
        )
        prep_fizzle = resolve_handler.prepare(bound_fizzle, _StubContext(self.engine, "A", spell2.ref))
        self.assertIsNone(prep_fizzle.request)
        _, fizzle_res = execute_p2_b3_41_intent(self.engine, prep_fizzle.preparation_intents[0])
        self.assertTrue(fizzle_res["fizzled"])

        exile_handler = PsionicRitualExileSelfChoiceHandler()
        bound_exile2 = bind_p2_b3_41_effect(
            self.engine, spell2, {"op": PSIONIC_RITUAL_EXILE_SELF_OP, "p2_b3_41_version": 1}
        )
        prep_exile2 = exile_handler.prepare(bound_exile2, _StubContext(self.engine, "A", spell2.ref))
        _, exile_res2 = execute_p2_b3_41_intent(self.engine, prep_exile2.preparation_intents[0])
        self.assertFalse(exile_res2["exiled_self"])
        self.assertEqual(exile_res2["reason"], "fizzled")


if __name__ == "__main__":
    unittest.main()
