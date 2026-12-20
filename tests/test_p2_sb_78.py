"""Stage B E2E tests for P2 Batch ``p2-b3-18`` (``p2-sb-78``).

Covers:
1. Too Greedily, Too Deep (``af65bbf9-e328-4b8b-8caa-c6dff743867b``)
2. Trap the Trespassers (``ef72af33-37fc-48ed-90d8-547c90e1609d``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import AutoContinue, SemanticChoiceError
from quorune.semantic_choices.p2_b3_18_choices import TrapTheTrespassersVoteChoiceHandler
from quorune.semantic_runtime.p2_b3_18_runtime import (
    P2_B3_18_ORACLE_IDS,
    TOO_GREEDILY_NAME,
    TOO_GREEDILY_OP,
    TOO_GREEDILY_ORACLE_ID,
    TOO_GREEDILY_TEMPLATE_ID,
    TRAP_TRESPASSERS_BALLOT_ANNOTATION,
    TRAP_TRESPASSERS_NAME,
    TRAP_TRESPASSERS_OP,
    TRAP_TRESPASSERS_ORACLE_ID,
    TRAP_TRESPASSERS_REVEAL_EVENT,
    TRAP_TRESPASSERS_TEMPLATE_ID,
    TooGreedilyReanimateAndDamageIntent,
    bind_p2_b3_18_effect,
    execute_p2_b3_18_intent,
    trap_trespassers_recorded_ballots,
)
from tests.common import resolve_pinned_card_db

REPO_ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_18.json"
FRAGMENT_PATH = REPO_ROOT / "local" / "cap-fragments" / "p2_sb_78.json"


def _make_engine(
    seats: tuple[str, ...] = ("A", "B"),
    *,
    game_id: str = "p2-sb-78-game",
    seed: int = 7801,
) -> CommanderEngine:
    db = CardDatabase(resolve_pinned_card_db())
    deck = DeckDefinition(
        "P2 SB78 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Swamp", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {seat: deck for seat in seats}
    engine = CommanderEngine.create(db, decks, first_player=seats[0], config=GameConfig(seed=seed))
    engine.state.game_id = game_id
    for seat in seats:
        player = engine.state.players[seat]
        player.life = 40
        player.zones["hand"].clear()
    return engine


def _spawn_card(
    engine: CommanderEngine,
    name: str,
    *,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    ref: str,
) -> CardInstance:
    record = engine.card_db.lookup(name)
    ctrl = controller or owner
    oid = f"obj-{ref}"
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=owner,
        controller=ctrl,
        zone=zone,
    )
    engine.state.cards[oid] = card
    if zone == "battlefield":
        engine.state.players[ctrl].zones["battlefield"].append(oid)
    else:
        engine.state.players[owner].zones[zone].append(oid)
    return card


def _make_fake_query(engine: CommanderEngine, seats: tuple[str, ...]):
    def _objects(zones=()):
        out = []
        for card in engine.state.cards.values():
            if zones and card.zone not in zones:
                continue
            types, subtypes, supertypes = engine._effective_type_parts(card)
            out.append(
                SimpleNamespace(
                    ref=card.ref,
                    object_id=card.object_id,
                    logical_object_id=card.logical_object_id,
                    owner=card.owner,
                    controller=card.controller,
                    zone=card.zone,
                    phased_out=bool(getattr(card, "phased_out", False)),
                    types=types,
                    subtypes=subtypes,
                    supertypes=supertypes,
                )
            )
        return tuple(out)

    return SimpleNamespace(
        active_seats=seats,
        apnap_order=seats,
        objects=_objects,
    )


def _make_frame(controller: str, stack_ref: str, label: str = TRAP_TRESPASSERS_NAME):
    return SimpleNamespace(controller=controller, stack_ref=stack_ref, label=label)


def _make_continuation(effect, controller: str, stack_ref: str):
    return SimpleNamespace(
        effect=effect,
        stack_ref=stack_ref,
        semantic_frame=_make_frame(controller, stack_ref),
    )


class P2Sb78WireAndFragmentTests(unittest.TestCase):
    def test_wire_spec_oracle_ids_and_registry_p2_sb_78(self) -> None:
        raw_spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw_spec["schema_version"], 1)
        handlers = raw_spec["handlers"]
        self.assertEqual(len(handlers), 2)
        for handler in handlers:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        db = CardDatabase(resolve_pinned_card_db())
        too_greedily_rec = db.lookup(TOO_GREEDILY_NAME)
        trap_rec = db.lookup(TRAP_TRESPASSERS_NAME)
        self.assertEqual(too_greedily_rec.oracle_id, TOO_GREEDILY_ORACLE_ID)
        self.assertEqual(trap_rec.oracle_id, TRAP_TRESPASSERS_ORACLE_ID)
        self.assertEqual(P2_B3_18_ORACLE_IDS[TOO_GREEDILY_NAME], TOO_GREEDILY_ORACLE_ID)
        self.assertEqual(P2_B3_18_ORACLE_IDS[TRAP_TRESPASSERS_NAME], TRAP_TRESPASSERS_ORACLE_ID)

        ir_tg = compile_oracle_card(too_greedily_rec)
        node_tg = ir_tg.faces[0].nodes[0]
        self.assertTrue(node_tg.lowerable)
        self.assertEqual(node_tg.template_id, TOO_GREEDILY_TEMPLATE_ID)
        self.assertEqual(node_tg.effects[0]["op"], TOO_GREEDILY_OP)
        self.assertIsNotNone(node_tg.target_schema)
        self.assertEqual(list(node_tg.target_schema["zones"]), ["graveyard"])

        ir_tt = compile_oracle_card(trap_rec)
        node_tt = ir_tt.faces[0].nodes[0]
        self.assertTrue(node_tt.lowerable)
        self.assertEqual(node_tt.template_id, TRAP_TRESPASSERS_TEMPLATE_ID)
        self.assertEqual(node_tt.effects[0]["op"], TRAP_TRESPASSERS_OP)

        reg = default_semantic_choice_registry()
        self.assertIn(TRAP_TRESPASSERS_OP, reg.operations)
        self.assertIsInstance(
            reg.handler_for_operation(TRAP_TRESPASSERS_OP),
            TrapTheTrespassersVoteChoiceHandler,
        )

        if FRAGMENT_PATH.exists():
            frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertNotIn("test_modules", frag)
            for cap in frag.get("capabilities", ()):
                self.assertNotIn("test_modules", cap)


class P2Sb78TooGreedilyTests(unittest.TestCase):
    def test_reanimate_from_opponent_graveyard_and_deal_power_damage_p2_sb_78(self) -> None:
        engine = _make_engine(("A", "B"))
        target = _spawn_card(engine, "Craw Wurm", owner="B", zone="graveyard", ref="tg-wurm")  # 6/4
        own_other = _spawn_card(engine, "Grizzly Bears", owner="A", zone="battlefield", ref="tg-bear-a")
        opp_other = _spawn_card(engine, "Hill Giant", owner="B", zone="battlefield", ref="tg-giant-b")

        item = StackItem(
            ref="stk-tg-1",
            stack_id="stk-tg-1",
            label=TOO_GREEDILY_NAME,
            kind="spell",
            controller="A",
            targets=({"ref": target.ref, "logical_object_id": target.logical_object_id},),
        )
        intent = bind_p2_b3_18_effect(
            engine,
            item,
            {"op": TOO_GREEDILY_OP, "p2_b3_18_version": 1, "player": "A", "target": "$target.0"},
        )
        self.assertIsInstance(intent, TooGreedilyReanimateAndDamageIntent)

        actor, result = execute_p2_b3_18_intent(engine, intent)
        self.assertEqual(actor, "A")
        self.assertFalse(result["fizzled"])
        self.assertEqual(result["power"], 6)
        self.assertEqual(result["damage_amount"], 6)
        self.assertEqual(target.zone, "battlefield")
        self.assertEqual(target.controller, "A")
        self.assertEqual(target.marked_damage, 0)
        self.assertEqual(set(result["damaged_refs"]), {own_other.ref, opp_other.ref})
        self.assertEqual(own_other.marked_damage, 6)
        self.assertEqual(opp_other.marked_damage, 6)

        damage_events = [e for e in engine.state.events if "damage" in e.code.casefold()]
        self.assertGreaterEqual(len(damage_events), 2)

    def test_target_left_graveyard_fizzles_cleanly_p2_sb_78(self) -> None:
        engine = _make_engine(("A", "B"))
        target = _spawn_card(engine, "Craw Wurm", owner="B", zone="exile", ref="tg-exiled")
        bystander = _spawn_card(engine, "Grizzly Bears", owner="B", zone="battlefield", ref="tg-bystander")

        intent = TooGreedilyReanimateAndDamageIntent(
            actor="A",
            stack_ref="stk-tg-2",
            target_ref=target.ref,
            target_logical_object_id=target.logical_object_id,
        )
        _actor, result = execute_p2_b3_18_intent(engine, intent)
        self.assertTrue(result["fizzled"])
        self.assertEqual(target.zone, "exile")
        self.assertEqual(bystander.marked_damage, 0)
        self.assertEqual(result["damaged_refs"], ())

    def test_zero_power_creature_deals_no_damage_p2_sb_78(self) -> None:
        engine = _make_engine(("A", "B"))
        target = _spawn_card(engine, "Ornithopter", owner="A", zone="graveyard", ref="tg-thopter")  # 0/2
        other = _spawn_card(engine, "Grizzly Bears", owner="B", zone="battlefield", ref="tg-other")

        intent = TooGreedilyReanimateAndDamageIntent(
            actor="A",
            stack_ref="stk-tg-3",
            target_ref=target.ref,
            target_logical_object_id=target.logical_object_id,
        )
        _actor, result = execute_p2_b3_18_intent(engine, intent)
        self.assertFalse(result["fizzled"])
        self.assertEqual(target.zone, "battlefield")
        self.assertEqual(target.controller, "A")
        self.assertEqual(result["power"], 0)
        self.assertEqual(result["damaged_refs"], ())
        self.assertEqual(other.marked_damage, 0)

    def test_multiplayer_hits_all_other_creatures_p2_sb_78(self) -> None:
        engine = _make_engine(("A", "B", "C"), seed=7803)
        target = _spawn_card(engine, "Hill Giant", owner="C", zone="graveyard", ref="tg-mp-giant")  # 3/3
        c_a = _spawn_card(engine, "Grizzly Bears", owner="A", zone="battlefield", ref="tg-mp-a")
        c_b = _spawn_card(engine, "Grizzly Bears", owner="B", zone="battlefield", ref="tg-mp-b")
        c_c = _spawn_card(engine, "Grizzly Bears", owner="C", zone="battlefield", ref="tg-mp-c")

        intent = TooGreedilyReanimateAndDamageIntent(
            actor="A",
            stack_ref="stk-tg-mp",
            target_ref=target.ref,
            target_logical_object_id=target.logical_object_id,
        )
        _actor, result = execute_p2_b3_18_intent(engine, intent)
        self.assertEqual(target.zone, "battlefield")
        self.assertEqual(target.controller, "A")
        self.assertEqual(result["damage_amount"], 3)
        self.assertEqual(set(result["damaged_refs"]), {c_a.ref, c_b.ref, c_c.ref})
        self.assertEqual(c_a.marked_damage, 3)
        self.assertEqual(c_b.marked_damage, 3)
        self.assertEqual(c_c.marked_damage, 3)


class P2Sb78TrapTheTrespassersTests(unittest.TestCase):
    def test_duel_secret_votes_privacy_stun_and_tap_p2_sb_78(self) -> None:
        engine = _make_engine(("A", "B"))
        own_c = _spawn_card(engine, "Grizzly Bears", owner="A", zone="battlefield", ref="tt-own")
        opp_c1 = _spawn_card(engine, "Hill Giant", owner="B", zone="battlefield", ref="tt-opp-1")
        opp_c2 = _spawn_card(engine, "Craw Wurm", owner="B", zone="battlefield", ref="tt-opp-2")

        handler = TrapTheTrespassersVoteChoiceHandler()
        query = _make_fake_query(engine, ("A", "B"))
        stack_ref = "stk-tt-duel"

        # Seat A votes secretly for opp_c1.
        ctx_a = SimpleNamespace(stack_controller="A", stack_ref=stack_ref, query=query)
        prep_a = handler.prepare({"op": TRAP_TRESPASSERS_OP, "p2_b3_18_version": 1}, ctx_a)
        self.assertIsNotNone(prep_a.request)
        self.assertEqual(prep_a.request.choice.visibility, "actor_private")
        self.assertEqual(set(prep_a.request.choice.legal_refs), {opp_c1.ref, opp_c2.ref})
        self.assertNotIn(own_c.ref, prep_a.request.choice.legal_refs)

        events_before = len(engine.state.events)
        comp_a = handler.complete(
            _make_continuation(prep_a.continuation_effect, "A", stack_ref),
            {"creature": opp_c1.ref},
            query,
        )
        self.assertEqual(len(comp_a.intents), 1)
        self.assertEqual(len(comp_a.prepend_effects), 1)
        for intent in comp_a.intents:
            execute_p2_b3_18_intent(engine, intent)

        # Privacy check: NO new events emitted and ballot is NOT in next effect or public_context.
        self.assertEqual(len(engine.state.events), events_before)
        next_effect = comp_a.prepend_effects[0]
        self.assertNotIn(opp_c1.ref, json.dumps({k: v for k, v in next_effect.items() if k != "_candidates"}))

        prep_b = handler.prepare(next_effect, ctx_a)
        self.assertIsNotNone(prep_b.request)
        self.assertEqual(prep_b.request.public_context["voter"], "B")
        self.assertNotIn(opp_c1.ref, json.dumps(dict(prep_b.request.public_context)))
        self.assertNotIn(opp_c1.ref, prep_b.request.prompt)

        # Internal annotation holds A's private ballot before reveal.
        ballot_id = next_effect["_ballot_id"]
        self.assertEqual(set(trap_trespassers_recorded_ballots(engine.state, ballot_id)), {"A"})

        # Seat B also votes secretly for opp_c1 -> 2 stun counters and tapped.
        comp_b = handler.complete(
            _make_continuation(prep_b.continuation_effect, "A", stack_ref),
            {"creature": [opp_c1.ref]},
            query,
        )
        self.assertEqual(len(comp_b.prepend_effects), 0)
        for intent in comp_b.intents:
            execute_p2_b3_18_intent(engine, intent)

        # Unrevealed store cleared after reveal.
        self.assertEqual(trap_trespassers_recorded_ballots(engine.state, ballot_id), {})
        self.assertFalse(
            any(
                isinstance(entry, dict) and entry.get("kind") == TRAP_TRESPASSERS_BALLOT_ANNOTATION
                for entry in engine.state.annotations
            )
        )

        reveal_events = [e for e in engine.state.events if e.code == TRAP_TRESPASSERS_REVEAL_EVENT]
        self.assertEqual(len(reveal_events), 1)
        self.assertEqual(reveal_events[0].details["ballots"], (("A", opp_c1.ref), ("B", opp_c1.ref)))

        self.assertEqual(opp_c1.counters.get("stun"), 2)
        self.assertTrue(opp_c1.tapped)
        self.assertEqual(opp_c2.counters.get("stun", 0), 0)
        self.assertFalse(opp_c2.tapped)
        self.assertEqual(own_c.counters.get("stun", 0), 0)
        self.assertFalse(own_c.tapped)

    def test_no_opponent_creatures_auto_continues_p2_sb_78(self) -> None:
        engine = _make_engine(("A", "B"))
        _spawn_card(engine, "Grizzly Bears", owner="A", zone="battlefield", ref="tt-only-own")

        handler = TrapTheTrespassersVoteChoiceHandler()
        query = _make_fake_query(engine, ("A", "B"))
        ctx = SimpleNamespace(stack_controller="A", stack_ref="stk-tt-empty", query=query)
        prep = handler.prepare({"op": TRAP_TRESPASSERS_OP, "p2_b3_18_version": 1}, ctx)
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)

    def test_rejects_controller_creature_vote_p2_sb_78(self) -> None:
        engine = _make_engine(("A", "B"))
        own_c = _spawn_card(engine, "Grizzly Bears", owner="A", zone="battlefield", ref="tt-rej-own")
        _spawn_card(engine, "Hill Giant", owner="B", zone="battlefield", ref="tt-rej-opp")

        handler = TrapTheTrespassersVoteChoiceHandler()
        query = _make_fake_query(engine, ("A", "B"))
        ctx = SimpleNamespace(stack_controller="A", stack_ref="stk-tt-rej", query=query)
        prep = handler.prepare({"op": TRAP_TRESPASSERS_OP, "p2_b3_18_version": 1}, ctx)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                _make_continuation(prep.continuation_effect, "A", "stk-tt-rej"),
                {"creature": own_c.ref},
                query,
            )

    def test_creature_removed_before_reveal_skipped_cleanly_p2_sb_78(self) -> None:
        engine = _make_engine(("A", "B"))
        opp_c1 = _spawn_card(engine, "Hill Giant", owner="B", zone="battlefield", ref="tt-rem-1")
        opp_c2 = _spawn_card(engine, "Craw Wurm", owner="B", zone="battlefield", ref="tt-rem-2")

        handler = TrapTheTrespassersVoteChoiceHandler()
        query = _make_fake_query(engine, ("A", "B"))
        stack_ref = "stk-tt-rem"
        ctx = SimpleNamespace(stack_controller="A", stack_ref=stack_ref, query=query)

        prep_a = handler.prepare({"op": TRAP_TRESPASSERS_OP, "p2_b3_18_version": 1}, ctx)
        comp_a = handler.complete(
            _make_continuation(prep_a.continuation_effect, "A", stack_ref),
            {"creature": opp_c1.ref},
            query,
        )
        for intent in comp_a.intents:
            execute_p2_b3_18_intent(engine, intent)

        # opp_c1 leaves battlefield before B votes and reveal happens.
        engine.move_card(opp_c1.object_id, "graveyard", reason="test_removal")

        prep_b = handler.prepare(comp_a.prepend_effects[0], ctx)
        comp_b = handler.complete(
            _make_continuation(prep_b.continuation_effect, "A", stack_ref),
            {"creature": opp_c2.ref},
            query,
        )
        for intent in comp_b.intents:
            execute_p2_b3_18_intent(engine, intent)

        self.assertEqual(opp_c1.zone, "graveyard")
        self.assertEqual(opp_c1.counters.get("stun", 0), 0)
        self.assertEqual(opp_c2.counters.get("stun"), 1)
        self.assertTrue(opp_c2.tapped)

    def test_multiplayer_stacked_votes_and_reveal_p2_sb_78(self) -> None:
        engine = _make_engine(("A", "B", "C"), seed=7804)
        own_a = _spawn_card(engine, "Grizzly Bears", owner="A", zone="battlefield", ref="tt-mp-a")
        c_b = _spawn_card(engine, "Hill Giant", owner="B", zone="battlefield", ref="tt-mp-b")
        c_c = _spawn_card(engine, "Craw Wurm", owner="C", zone="battlefield", ref="tt-mp-c")

        handler = TrapTheTrespassersVoteChoiceHandler()
        query = _make_fake_query(engine, ("A", "B", "C"))
        stack_ref = "stk-tt-mp"
        ctx = SimpleNamespace(stack_controller="A", stack_ref=stack_ref, query=query)

        # A votes c_b, B votes c_b, C votes c_c.
        votes = [("A", c_b.ref), ("B", c_b.ref), ("C", c_c.ref)]
        effect = {"op": TRAP_TRESPASSERS_OP, "p2_b3_18_version": 1}
        for idx, (expected_voter, voted_ref) in enumerate(votes):
            prep = handler.prepare(effect, ctx)
            self.assertIsNotNone(prep.request)
            self.assertEqual(prep.request.public_context["voter"], expected_voter)
            self.assertEqual(set(prep.request.choice.legal_refs), {c_b.ref, c_c.ref})
            comp = handler.complete(
                _make_continuation(prep.continuation_effect, "A", stack_ref),
                {"creature": voted_ref},
                query,
            )
            for intent in comp.intents:
                execute_p2_b3_18_intent(engine, intent)
            if idx < len(votes) - 1:
                self.assertEqual(len(comp.prepend_effects), 1)
                effect = comp.prepend_effects[0]
            else:
                self.assertEqual(len(comp.prepend_effects), 0)

        self.assertEqual(c_b.counters.get("stun"), 2)
        self.assertTrue(c_b.tapped)
        self.assertEqual(c_c.counters.get("stun"), 1)
        self.assertTrue(c_c.tapped)
        self.assertEqual(own_a.counters.get("stun", 0), 0)
        self.assertFalse(own_a.tapped)


if __name__ == "__main__":
    unittest.main()
