"""Stage B real CommanderEngine tests for P2 Batch 3 ``p2-sb-92`` (``p2-b3-32``).

Covers 2 cards:
1. Anrakyr the Traveller (``32476743-c9d4-49ca-bec2-0669c215841b``, 40K)
   - ``Lord of the Pyrrhian Legions — Whenever Anrakyr the Traveller attacks,
     you may cast an artifact spell from your hand or graveyard by paying life
     equal to its mana value rather than paying its mana cost.``
2. Chaos Mutation (``1a240953-26e0-429f-9663-dcfe5bc2c1c7``, 40K)
   - ``Exile any number of target creatures controlled by different players.
     For each creature exiled this way, its controller reveals cards from the
     top of their library until they reveal a creature card, puts that card
     onto the battlefield, then puts the rest on the bottom of their library
     in a random order.``
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import GameConfig, StackItem
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceError,
    SemanticChoiceRequest,
)
from quorune.semantic_choices.p2_static_control_07_choices import (
    AnrakyrAttackChoiceHandler,
    ChaosMutationChoiceHandler,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import CREATION_INTENT_TYPES
from quorune.semantic_runtime.p2_static_control_09_runtime import (
    ANRAKYR_CAPABILITY,
    ANRAKYR_EVENT,
    ANRAKYR_NAME,
    ANRAKYR_OP,
    ANRAKYR_ORACLE_ID,
    AnrakyrCastArtifactIntent,
    CHAOS_MUTATION_CAPABILITY,
    CHAOS_MUTATION_EVENT,
    CHAOS_MUTATION_NAME,
    CHAOS_MUTATION_OP,
    CHAOS_MUTATION_ORACLE_ID,
    ChaosMutationIntent,
    P2_B3_32_OPS,
    bind_p2_b3_32_effect,
    execute_p2_b3_32_intent,
)

_ROOT = Path(__file__).resolve().parents[1]
_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_32.json"


def _make_deck(name: str, commander: str, extras: list[tuple[str, int]] | None = None) -> DeckDefinition:
    entries = [DeckEntry(commander, 1, "commander")]
    remaining = 99
    for card_name, qty in (extras or []):
        entries.append(DeckEntry(card_name, qty, "mainboard"))
        remaining -= qty
    entries.append(DeckEntry("Swamp", remaining, "mainboard"))
    return DeckDefinition(name=name, commanders=(commander,), entries=tuple(entries))


def _move_named_card(engine: CommanderEngine, seat: str, card_name: str, destination: str, *, from_zone: str | None = None):
    player = engine.state.players[seat]
    search_zones = (from_zone,) if from_zone is not None else ("library", "hand", "graveyard", "exile", "command")
    for zone in search_zones:
        for oid in list(player.zones.get(zone, ())):
            card = engine.state.cards[oid]
            if card.printed_name == card_name:
                return engine.move_card(oid, destination, controller=seat if destination == "battlefield" else None, reason="test_setup")
    raise AssertionError(f"Card {card_name!r} not found in {seat}'s {search_zones}")


def _set_library_top_order(engine: CommanderEngine, seat: str, top_to_bottom_names: list[str]) -> list[str]:
    """Place specific cards at the top of seat's library in given top-to-bottom order."""
    player = engine.state.players[seat]
    lib = list(player.zones["library"])
    placed_ids: list[str] = []
    for name in top_to_bottom_names:
        found = None
        for oid in lib:
            if oid not in placed_ids and engine.state.cards[oid].printed_name == name:
                found = oid
                break
        if found is None:
            raise AssertionError(f"Card {name!r} not found in {seat}'s library")
        placed_ids.append(found)
        lib.remove(found)
    # In quorune, index -1 is top of library.
    new_lib = lib + list(reversed(placed_ids))
    player.zones["library"] = new_lib
    return [engine.state.cards[oid].ref for oid in placed_ids]


class _SimpleQuery:
    def __init__(self, engine: CommanderEngine):
        self._engine = engine
        self.state = engine.state

    def life_total(self, seat: str) -> int:
        return int(self._engine.state.players[seat].life)

    def objects(self, *, zones=(), owner=None, controller=None):
        rows = []
        for card in self._engine.state.cards.values():
            if zones and card.zone not in zones:
                continue
            if owner is not None and card.owner != owner:
                continue
            if controller is not None and card.controller != controller:
                continue
            rec = self._engine.card_db.by_oracle_id(card.oracle_id)
            tl = rec.type_line if rec is not None else ""
            mv = int(getattr(rec, "mana_value", 0) or 0) if rec is not None else 0
            rows.append(
                SimpleNamespace(
                    ref=card.ref,
                    zone=card.zone,
                    owner=card.owner,
                    controller=card.controller,
                    logical_object_id=card.logical_object_id,
                    type_line=tl,
                    mana_value=mv,
                )
            )
        return tuple(rows)


class P2Sb92WireAndRegistryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_specs_and_handlers_registered_p2_sb_92(self) -> None:
        spec = json.loads(_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handler_ids = {h["handler_id"] for h in spec["handlers"]}
        self.assertEqual(
            handler_ids,
            {"p2-b3-32-anrakyr-the-traveller", "p2-b3-32-chaos-mutation"},
        )

        # Verify real DB oracle_ids match.
        self.assertEqual(self.db.lookup(ANRAKYR_NAME).oracle_id, ANRAKYR_ORACLE_ID)
        self.assertEqual(self.db.lookup(CHAOS_MUTATION_NAME).oracle_id, CHAOS_MUTATION_ORACLE_ID)

        # Verify wire spec loader includes both face names.
        loaded = load_p2_wire_spec_handlers()
        loaded_faces = {
            face
            for handler in loaded
            for face in getattr(handler, "face_names", ())
        }
        self.assertIn(ANRAKYR_NAME, loaded_faces)
        self.assertIn(CHAOS_MUTATION_NAME, loaded_faces)

        # Verify choice handlers & intent types are registered.
        registry = default_semantic_choice_registry()
        self.assertIsInstance(registry.handler_for_operation(ANRAKYR_OP), AnrakyrAttackChoiceHandler)
        self.assertIsInstance(registry.handler_for_operation(CHAOS_MUTATION_OP), ChaosMutationChoiceHandler)
        self.assertIn(AnrakyrCastArtifactIntent, CREATION_INTENT_TYPES)
        self.assertIn(ChaosMutationIntent, CREATION_INTENT_TYPES)
        self.assertEqual(P2_B3_32_OPS, frozenset({ANRAKYR_OP, CHAOS_MUTATION_OP}))


class P2Sb92AnrakyrTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _create_engine(self, *, seed: int = 9201) -> CommanderEngine:
        d1 = _make_deck(
            "Anrakyr Deck",
            ANRAKYR_NAME,
            extras=[("Sol Ring", 1), ("Arcane Signet", 1), ("Dark Ritual", 1)],
        )
        d2 = _make_deck("Opp Deck", "Krenko, Mob Boss", extras=[("Grizzly Bears", 1)])
        engine = CommanderEngine.create(
            self.db,
            {"p1": d1, "p2": d2},
            first_player="p1",
            config=GameConfig(seed=seed),
        )
        engine.state.active_player = "p1"
        engine.state.priority_player = "p1"
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.players["p1"].turns_begun = 1
        return engine

    def test_anrakyr_cast_artifact_from_hand_and_graveyard_pays_life_p2_sb_92(self) -> None:
        engine = self._create_engine()
        sol_ring = _move_named_card(engine, "p1", "Sol Ring", "hand")
        signet = _move_named_card(engine, "p1", "Arcane Signet", "graveyard")
        _move_named_card(engine, "p1", "Dark Ritual", "hand")
        # Clear any unrelated starting hand cards to keep assertion exact.
        p1 = engine.state.players["p1"]
        for oid in list(p1.zones["hand"]):
            if oid != sol_ring.object_id:
                engine.move_card(oid, "library", position="bottom", reason="test_setup")

        handler = AnrakyrAttackChoiceHandler()
        query = _SimpleQuery(engine)
        ctx = SimpleNamespace(actor="p1", stack_ref="stack:anrakyr:1", query=query)
        raw_effect = {
            "op": ANRAKYR_OP,
            "p2_b3_32_version": 1,
            "_actor": "p1",
            "_stack_ref": "stack:anrakyr:1",
            "_source_ref": "obj:anrakyr",
        }
        prep = handler.prepare(raw_effect, ctx)
        self.assertIsInstance(prep.request, SemanticChoiceRequest)
        choice = prep.request.choice
        self.assertIsInstance(choice, ObjectChoice)
        self.assertEqual(choice.visibility, "actor_private")
        self.assertEqual(choice.minimum, 0)
        self.assertEqual(choice.maximum, 1)
        self.assertTrue(choice.optional)
        self.assertEqual(set(choice.legal_refs), {sol_ring.ref, signet.ref})

        # Complete rejecting an ineligible ref.
        cont = SimpleNamespace(effect=prep.continuation_effect)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"artifact": ["obj:not-eligible"]}, query)

        # Decline casts nothing and leaves life unchanged.
        start_life = p1.life
        decline = handler.complete(cont, {"artifact": []}, query)
        self.assertEqual(len(decline.intents), 1)
        _, decline_res = execute_p2_b3_32_intent(engine, decline.intents[0])
        self.assertFalse(decline_res["cast"])
        self.assertEqual(p1.life, start_life)

        # Cast Sol Ring from hand (MV 1) -> pays 1 life.
        hand_comp = handler.complete(cont, {"artifact": [sol_ring.ref]}, query)
        _, hand_res = execute_p2_b3_32_intent(engine, hand_comp.intents[0])
        self.assertTrue(hand_res["cast"])
        self.assertEqual(hand_res["origin"], "hand")
        self.assertEqual(hand_res["life_paid"], 1)
        self.assertEqual(p1.life, start_life - 1)
        self.assertEqual(sol_ring.zone, "stack")

        # Cast Arcane Signet from graveyard (MV 2) -> pays 2 life.
        life_before_gy = p1.life
        gy_intent = AnrakyrCastArtifactIntent(
            actor="p1",
            stack_ref="stack:anrakyr:2",
            card_ref=signet.ref,
            expected_logical_object_id=signet.logical_object_id,
            origin="graveyard",
            source_ref="obj:anrakyr",
        )
        _, gy_res = execute_p2_b3_32_intent(engine, gy_intent)
        self.assertTrue(gy_res["cast"])
        self.assertEqual(gy_res["origin"], "graveyard")
        self.assertEqual(gy_res["life_paid"], 2)
        self.assertEqual(p1.life, life_before_gy - 2)
        self.assertEqual(signet.zone, "stack")

        codes = [e.code for e in engine.state.events]
        self.assertIn(ANRAKYR_EVENT, codes)

    def test_anrakyr_insufficient_life_and_no_candidates_p2_sb_92(self) -> None:
        engine = self._create_engine(seed=9202)
        signet = _move_named_card(engine, "p1", "Arcane Signet", "graveyard")
        p1 = engine.state.players["p1"]
        # Clear any unrelated cards from hand and graveyard so only Arcane Signet (MV 2) is present.
        for oid in list(p1.zones["hand"]):
            engine.move_card(oid, "library", position="bottom", reason="test_setup")
        for oid in list(p1.zones["graveyard"]):
            if oid != signet.object_id:
                engine.move_card(oid, "library", position="bottom", reason="test_setup")
        p1.life = 1  # Less than Arcane Signet MV 2

        handler = AnrakyrAttackChoiceHandler()
        query = _SimpleQuery(engine)
        ctx = SimpleNamespace(actor="p1", stack_ref="stack:anrakyr:low", query=query)
        prep = handler.prepare(
            {
                "op": ANRAKYR_OP,
                "p2_b3_32_version": 1,
                "_actor": "p1",
                "_stack_ref": "stack:anrakyr:low",
            },
            ctx,
        )
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)

        # Direct execution refuses to cast when life < mana value.
        intent = AnrakyrCastArtifactIntent(
            actor="p1",
            stack_ref="stack:anrakyr:low",
            card_ref=signet.ref,
            expected_logical_object_id=signet.logical_object_id,
            origin="graveyard",
        )
        _, res = execute_p2_b3_32_intent(engine, intent)
        self.assertFalse(res["cast"])
        self.assertEqual(res["reason"], "insufficient_life")
        self.assertEqual(res["life_paid"], 0)
        self.assertEqual(p1.life, 1)
        self.assertEqual(signet.zone, "graveyard")


class P2Sb92ChaosMutationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _create_engine(self, *, seed: int = 9203) -> CommanderEngine:
        d1 = _make_deck(
            "P1 Chaos",
            "Krenko, Mob Boss",
            extras=[
                (CHAOS_MUTATION_NAME, 1),
                ("Llanowar Elves", 1),
                ("Elvish Mystic", 1),
                ("Sol Ring", 1),
                ("Arcane Signet", 1),
            ],
        )
        d2 = _make_deck(
            "P2 Bears",
            "Grizzly Bears" if False else "Anrakyr the Traveller",
            extras=[
                ("Runeclaw Bear", 1),
                ("Grizzly Bears", 1),
                ("Sol Ring", 1),
                ("Arcane Signet", 1),
            ],
        )
        engine = CommanderEngine.create(
            self.db,
            {"p1": d1, "p2": d2},
            first_player="p1",
            config=GameConfig(seed=seed),
        )
        engine.state.active_player = "p1"
        engine.state.priority_player = "p1"
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.players["p1"].turns_begun = 1
        return engine

    def test_chaos_mutation_exiles_and_polymorphs_different_controllers_p2_sb_92(self) -> None:
        engine = self._create_engine(seed=9203)
        p1_creature = _move_named_card(engine, "p1", "Llanowar Elves", "battlefield")
        p2_creature = _move_named_card(engine, "p2", "Runeclaw Bear", "battlefield")

        # Stack p1 library top -> [Sol Ring, Arcane Signet, Elvish Mystic, Swamp...]
        p1_refs = _set_library_top_order(engine, "p1", ["Sol Ring", "Arcane Signet", "Elvish Mystic"])
        # Stack p2 library top -> [Sol Ring, Grizzly Bears, Swamp...]
        p2_refs = _set_library_top_order(engine, "p2", ["Sol Ring", "Grizzly Bears"])

        item = StackItem(
            ref="stack:cm:1",
            stack_id=1,
            label=CHAOS_MUTATION_NAME,
            kind="spell",
            controller="p1",
            targets=(p1_creature.ref, p2_creature.ref),
        )
        bound = bind_p2_b3_32_effect(
            engine,
            item,
            {"op": CHAOS_MUTATION_OP, "p2_b3_32_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)

        intent = ChaosMutationIntent(
            actor="p1",
            targets=bound["_targets"],
        )
        _, res = execute_p2_b3_32_intent(engine, intent)
        self.assertFalse(res["fizzled"])
        self.assertEqual(set(res["exiled_refs"]), {p1_creature.ref, p2_creature.ref})
        self.assertEqual(p1_creature.zone, "exile")
        self.assertEqual(p2_creature.zone, "exile")

        by_ctrl = {row["controller"]: row for row in res["results"]}
        # P1 revealed Sol Ring, Arcane Signet, hit Elvish Mystic.
        self.assertEqual(by_ctrl["p1"]["put_onto_battlefield_ref"], p1_refs[2])
        self.assertEqual(set(by_ctrl["p1"]["bottomed_refs"]), {p1_refs[0], p1_refs[1]})
        p1_bottom_refs = {
            engine.state.cards[oid].ref
            for oid in engine.state.players["p1"].zones["library"][:2]
        }
        self.assertEqual(p1_bottom_refs, {p1_refs[0], p1_refs[1]})

        # P2 revealed Sol Ring, hit Grizzly Bears.
        self.assertEqual(by_ctrl["p2"]["put_onto_battlefield_ref"], p2_refs[1])
        self.assertEqual(set(by_ctrl["p2"]["bottomed_refs"]), {p2_refs[0]})
        self.assertEqual(
            engine.state.cards[engine.state.players["p2"].zones["library"][0]].ref,
            p2_refs[0],
        )

        codes = [e.code for e in engine.state.events]
        self.assertIn(CHAOS_MUTATION_EVENT, codes)

    def test_chaos_mutation_zero_targets_fizzle_and_duplicate_controller_rejected_p2_sb_92(self) -> None:
        engine = self._create_engine(seed=9204)
        # 0 targets resolves cleanly (does not fizzle).
        _, zero_res = execute_p2_b3_32_intent(
            engine,
            ChaosMutationIntent(actor="p1", targets=()),
        )
        self.assertFalse(zero_res["fizzled"])
        self.assertEqual(zero_res["exiled_refs"], ())

        # All targets left battlefield -> fizzles.
        c1 = _move_named_card(engine, "p1", "Llanowar Elves", "battlefield")
        old_logical = c1.logical_object_id
        engine.move_card(c1.object_id, "graveyard", reason="test_setup")
        _, fizz_res = execute_p2_b3_32_intent(
            engine,
            ChaosMutationIntent(actor="p1", targets=((c1.ref, old_logical),)),
        )
        self.assertTrue(fizz_res["fizzled"])

        # Duplicate controller rejected on bind and execute.
        a = _move_named_card(engine, "p1", "Elvish Mystic", "battlefield")
        b = _move_named_card(engine, "p1", "Llanowar Elves", "battlefield")
        item = StackItem(
            ref="stack:cm:dup",
            stack_id=2,
            label=CHAOS_MUTATION_NAME,
            kind="spell",
            controller="p1",
            targets=(a.ref, b.ref),
        )
        with self.assertRaises(ValueError):
            bind_p2_b3_32_effect(
                engine,
                item,
                {"op": CHAOS_MUTATION_OP, "p2_b3_32_version": 1, "player": "$controller"},
            )
        with self.assertRaises(SemanticNodeError):
            execute_p2_b3_32_intent(
                engine,
                ChaosMutationIntent(
                    actor="p1",
                    targets=((a.ref, a.logical_object_id), (b.ref, b.logical_object_id)),
                ),
            )

    def test_chaos_mutation_no_creature_in_library_puts_all_on_bottom_p2_sb_92(self) -> None:
        d1 = _make_deck("P1 Lands Only", "Krenko, Mob Boss", extras=[("Llanowar Elves", 1)])
        d2 = _make_deck("P2 Opp", "Anrakyr the Traveller")
        engine = CommanderEngine.create(
            self.db,
            {"p1": d1, "p2": d2},
            first_player="p1",
            config=GameConfig(seed=9205),
        )
        creature = _move_named_card(engine, "p1", "Llanowar Elves", "battlefield")
        lib_size_before = len(engine.state.players["p1"].zones["library"])

        _, res = execute_p2_b3_32_intent(
            engine,
            ChaosMutationIntent(
                actor="p1",
                targets=((creature.ref, creature.logical_object_id),),
            ),
        )
        self.assertFalse(res["fizzled"])
        self.assertEqual(creature.zone, "exile")
        row = res["results"][0]
        self.assertIsNone(row["put_onto_battlefield_ref"])
        self.assertEqual(len(row["revealed_refs"]), lib_size_before)
        self.assertEqual(len(row["bottomed_refs"]), lib_size_before)
        self.assertEqual(len(engine.state.players["p1"].zones["library"]), lib_size_before)


if __name__ == "__main__":
    unittest.main()
