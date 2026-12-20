"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b3-30`` (``p2-sb-90``).

Covers 2 single-card bundles:
1. Kayla's Music Box (``8110f15d-82db-4299-a959-09c22475daec``, ``{2}``)
   - ``{W}, {T}: Look at the top card of your library, then exile it face down.``
   - ``{T}: Until end of turn, you may play cards you own exiled with Kayla's Music Box.``
   - Linked abilities (CR 607.2a), face-down privacy (CR 406.3), empty library,
     and end-of-turn expiry.
2. Muzzio, Visionary Architect (``fc2768a5-621b-48de-9160-4dbaeddb3de1``, ``{1}{U}{U}``)
   - ``{3}{U}, {T}: Look at the top X cards of your library, where X is the greatest
     mana value among artifacts you control. You may put an artifact card from among
     them onto the battlefield. Put the rest on the bottom of your library in any order.``
   - X determined on resolution (CR 608.2g), private look & ordering, optional put,
     fail-closed validation against non-artifact/forged/incomplete choices.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.errors import GameRuleError
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.bounce_exile_03_choices import MuzzioLookXChoiceHandler
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.bounce_exile_kayla_muzzio_runtime import (
    KAYLA_EXILE_TOP_OP,
    KAYLA_GRANT_PLAY_OP,
    KAYLA_NAME,
    KAYLA_ORACLE_ID,
    MUZZIO_HANDLER_ID,
    MUZZIO_NAME,
    MUZZIO_OP,
    MUZZIO_ORACLE_ID,
    KaylaExileTopIntent,
    KaylaGrantPlayIntent,
    MuzzioLookXIntent,
    P2_B3_30_INTENT_TYPES,
    P2_B3_30_OPS,
    activate_kayla_exile_top,
    activate_kayla_grant_play,
    activate_muzzio_look_x,
    bind_p2_b3_30_effect,
    greatest_artifact_mana_value,
    kayla_can_view_face_down,
    kayla_exiled_cards_for_source,
    kayla_playable_exiled_cards,
)

_ROOT = Path(__file__).resolve().parents[1]
_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_30.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_90.json"


def _make_deck(name: str, commander_name: str, fill_name: str) -> DeckDefinition:
    return DeckDefinition(
        name,
        [DeckEntry(commander_name, 1, "commander"), DeckEntry(fill_name, 40)],
        [commander_name],
    )


def _make_duel_engine(card_db: CardDatabase, *, seed: int = 90) -> CommanderEngine:
    decks = {
        "A": _make_deck("A", MUZZIO_NAME, "Island"),
        "B": _make_deck("B", "Isamaru, Hound of Konda", "Plains"),
    }
    return CommanderEngine.create(card_db, decks, first_player="A", config=GameConfig(seed=seed))


def _place_card(
    engine: CommanderEngine,
    *,
    seat: str,
    name: str,
    zone: str,
    ref: str,
    oracle_id: str | None = None,
    tapped: bool = False,
) -> CardInstance:
    rec = engine.card_db.lookup(name)
    oid = oracle_id or rec.oracle_id
    obj_id = f"obj:{ref}"
    card = CardInstance(
        ref=ref,
        object_id=obj_id,
        owner=seat,
        controller=seat,
        oracle_id=oid,
        printed_name=rec.name,
        zone=zone,
        tapped=tapped,
    )
    engine.state.cards[obj_id] = card
    engine.state.players[seat].zones[zone].append(obj_id)
    return card


def _choice_ctx(engine: CommanderEngine, actor: str) -> SimpleNamespace:
    return SimpleNamespace(
        actor=actor,
        stack_controller=actor,
        query=SimpleNamespace(active_seats=tuple(s for s, p in engine.state.players.items() if p.in_game)),
    )


class P2Sb90WireAndFragmentTests(unittest.TestCase):
    def test_wire_spec_and_fragment_valid_p2_sb_90(self) -> None:
        raw_spec = json.loads(_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw_spec["schema_version"], 1)
        for handler in raw_spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                self.assertNotIn("oracle_id", node)
                self.assertNotIn("oracle_text_hash", node)

        # Ensure loader parses our spec and registry includes both handlers.
        spec_handlers = load_p2_wire_spec_handlers()
        spec_faces = {fn for h in spec_handlers for fn in h.face_names}
        self.assertIn(KAYLA_NAME, spec_faces)
        self.assertIn(MUZZIO_NAME, spec_faces)

        discovered_faces = {fn for h in discover_p2_face_handlers() for fn in h.face_names}
        self.assertIn(KAYLA_NAME, discovered_faces)
        self.assertIn(MUZZIO_NAME, discovered_faces)

        # Verify real DB oracle_ids and node counts match.
        card_db = CardDatabase(resolve_pinned_card_db())
        kayla = card_db.lookup(KAYLA_NAME)
        muzzio = card_db.lookup(MUZZIO_NAME)
        self.assertEqual(kayla.oracle_id, KAYLA_ORACLE_ID)
        self.assertEqual(muzzio.oracle_id, MUZZIO_ORACLE_ID)

        kayla_ir = compile_oracle_card(kayla)
        muzzio_ir = compile_oracle_card(muzzio)
        self.assertEqual(len(kayla_ir.faces[0].nodes), 2)
        self.assertEqual(len(muzzio_ir.faces[0].nodes), 1)

        # Intent & choice handler registration checks.
        for intent_cls in P2_B3_30_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)
        self.assertEqual(P2_B3_30_OPS, frozenset({KAYLA_EXILE_TOP_OP, KAYLA_GRANT_PLAY_OP, MUZZIO_OP}))
        choice_registry = default_semantic_choice_registry()
        self.assertEqual(choice_registry.handler_for_operation(MUZZIO_OP).handler_id, MUZZIO_HANDLER_ID)

        # Fragment checks (no test_modules allowed).
        if _FRAGMENT_PATH.exists():
            frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertEqual(frag["bundle"], "p2-sb-90")
            for cap in frag["capabilities"]:
                self.assertNotIn("test_modules", cap)


class P2Sb90KaylasMusicBoxTests(unittest.TestCase):
    def setUp(self) -> None:
        self.card_db = CardDatabase(resolve_pinned_card_db())
        self.engine = _make_duel_engine(self.card_db, seed=901)
        self.engine.state.priority_player = "A"

    def test_kayla_exile_top_face_down_and_privacy_p2_sb_90(self) -> None:
        kayla = _place_card(self.engine, seat="A", name=KAYLA_NAME, zone="battlefield", ref="kayla:1")
        # Clear A's library and put a known card on top.
        self.engine.state.players["A"].zones["library"].clear()
        bottom = _place_card(self.engine, seat="A", name="Plains", zone="library", ref="lib:bottom")
        top = _place_card(self.engine, seat="A", name="Sol Ring", zone="library", ref="lib:top")

        # Insufficient mana fails closed.
        self.engine.state.players["A"].mana_pool = {}
        with self.assertRaises(GameRuleError):
            activate_kayla_exile_top(self.engine, "A", kayla.ref)

        # Provide {W} and activate.
        self.engine.state.players["A"].mana_pool = {"W": 1}
        item = activate_kayla_exile_top(self.engine, "A", kayla.ref)
        self.assertTrue(kayla.tapped)
        self.assertEqual(self.engine.state.players["A"].mana_pool.get("W", 0), 0)

        bound = bind_p2_b3_30_effect(self.engine, item, {"op": KAYLA_EXILE_TOP_OP})
        self.assertIsInstance(bound, KaylaExileTopIntent)
        events_before = len(self.engine.state.events)
        result = execute_creation_intent(self.engine, bound)

        self.assertEqual(result["exiled"], top.ref)
        self.assertEqual(top.zone, "exile")
        self.assertTrue(top.face_down)
        self.assertTrue(kayla_can_view_face_down(top, "A"))
        self.assertFalse(kayla_can_view_face_down(top, "B"))
        self.assertEqual(self.engine.state.players["A"].zones["library"], [bottom.object_id])

        # Public event log must not reveal the face-down card's name.
        new_events = self.engine.state.events[events_before:]
        self.assertTrue(any(ev.code == "zone.exile_face_down" for ev in new_events))
        for ev in new_events:
            self.assertNotIn("Sol Ring", ev.summary)
            self.assertNotIn("Sol Ring", json.dumps(ev.details, default=str))

    def test_kayla_exile_top_empty_library_p2_sb_90(self) -> None:
        kayla = _place_card(self.engine, seat="A", name=KAYLA_NAME, zone="battlefield", ref="kayla:empty")
        self.engine.state.players["A"].zones["library"].clear()
        self.engine.state.players["A"].mana_pool = {"W": 1}
        item = activate_kayla_exile_top(self.engine, "A", kayla.ref)
        bound = bind_p2_b3_30_effect(self.engine, item, {"op": KAYLA_EXILE_TOP_OP})
        result = execute_creation_intent(self.engine, bound)
        self.assertIsNone(result["exiled"])
        self.assertEqual(result["reason"], "library_empty")

    def test_kayla_grant_play_linked_incarnation_and_expiry_p2_sb_90(self) -> None:
        kayla_old = _place_card(self.engine, seat="A", name=KAYLA_NAME, zone="battlefield", ref="kayla:old")
        self.engine.state.players["A"].zones["library"].clear()
        exiled_a = _place_card(self.engine, seat="A", name="Sol Ring", zone="library", ref="lib:sol")
        self.engine.state.players["A"].mana_pool = {"W": 1}
        item_exile = activate_kayla_exile_top(self.engine, "A", kayla_old.ref)
        execute_creation_intent(
            self.engine,
            bind_p2_b3_30_effect(self.engine, item_exile, {"op": KAYLA_EXILE_TOP_OP}),
        )

        # Untap and grant play permission with the SAME incarnation.
        kayla_old.tapped = False
        self.engine.state.turn_sequence = 3
        item_grant = activate_kayla_grant_play(self.engine, "A", kayla_old.ref)
        bound_grant = bind_p2_b3_30_effect(self.engine, item_grant, {"op": KAYLA_GRANT_PLAY_OP})
        self.assertIsInstance(bound_grant, KaylaGrantPlayIntent)
        res_grant = execute_creation_intent(self.engine, bound_grant)

        self.assertEqual(res_grant["granted"], (exiled_a.ref,))
        self.assertEqual([c.ref for c in kayla_playable_exiled_cards(self.engine.state, "A", current_turn=3)], [exiled_a.ref])
        # Permission expires on next turn.
        self.assertEqual(kayla_playable_exiled_cards(self.engine.state, "A", current_turn=4), ())

        # A NEW incarnation of Kayla's Music Box cannot link to cards exiled by the old one (CR 607.2a).
        kayla_new = _place_card(self.engine, seat="A", name=KAYLA_NAME, zone="battlefield", ref="kayla:new")
        self.assertEqual(kayla_exiled_cards_for_source(self.engine.state, "A", kayla_new.logical_object_id), ())
        self.engine.state.turn_sequence = 5
        item_grant_new = activate_kayla_grant_play(self.engine, "A", kayla_new.ref)
        res_new = execute_creation_intent(
            self.engine,
            bind_p2_b3_30_effect(self.engine, item_grant_new, {"op": KAYLA_GRANT_PLAY_OP}),
        )
        self.assertEqual(res_new["granted"], ())


class P2Sb90MuzzioTests(unittest.TestCase):
    def setUp(self) -> None:
        self.card_db = CardDatabase(resolve_pinned_card_db())
        self.engine = _make_duel_engine(self.card_db, seed=902)
        self.engine.state.priority_player = "A"

    def test_muzzio_greatest_artifact_mv_and_zero_x_p2_sb_90(self) -> None:
        # No artifacts -> X = 0.
        self.assertEqual(greatest_artifact_mana_value(self.engine, "A"), 0)

        # Non-artifact creature doesn't count.
        _place_card(self.engine, seat="A", name="Island", zone="battlefield", ref="bf:island")
        self.assertEqual(greatest_artifact_mana_value(self.engine, "A"), 0)

        # Artifact on battlefield counts (Sol Ring MV 1).
        sol = _place_card(self.engine, seat="A", name="Sol Ring", zone="battlefield", ref="bf:sol")
        self.assertEqual(greatest_artifact_mana_value(self.engine, "A"), 1)

        # Phased-out higher MV artifact does not count.
        phased = _place_card(self.engine, seat="A", name="Gilded Lotus", zone="battlefield", ref="bf:lotus")
        phased.phased_out = True
        self.assertEqual(greatest_artifact_mana_value(self.engine, "A"), 1)
        phased.phased_out = False
        self.assertEqual(greatest_artifact_mana_value(self.engine, "A"), 5)

        # Auto-continues when X == 0.
        sol.zone = "graveyard"
        phased.zone = "graveyard"
        handler = MuzzioLookXChoiceHandler()
        prep = handler.prepare(
            {"op": MUZZIO_OP, "controller": "A", "stack_ref": "stack:zero", "x_value": 0, "looked_at_refs": (), "artifact_refs": ()},
            _choice_ctx(self.engine, "A"),
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

    def test_muzzio_look_x_put_artifact_and_bottom_order_p2_sb_90(self) -> None:
        muzzio = _place_card(self.engine, seat="A", name=MUZZIO_NAME, zone="battlefield", ref="muzzio:1")
        _place_card(self.engine, seat="A", name="Thran Dynamo", zone="battlefield", ref="bf:dynamo")  # MV 4

        self.engine.state.players["A"].zones["library"].clear()
        untouched = _place_card(self.engine, seat="A", name="Forest", zone="library", ref="lib:untouched")
        c1 = _place_card(self.engine, seat="A", name="Island", zone="library", ref="lib:c1")
        c2 = _place_card(self.engine, seat="A", name="Sol Ring", zone="library", ref="lib:c2")
        c3 = _place_card(self.engine, seat="A", name="Plains", zone="library", ref="lib:c3")
        c4 = _place_card(self.engine, seat="A", name="Mountain", zone="library", ref="lib:c4")

        self.engine.state.players["A"].mana_pool = {"U": 4}
        item = activate_muzzio_look_x(self.engine, "A", muzzio.ref)
        self.assertTrue(muzzio.tapped)

        bound = bind_p2_b3_30_effect(self.engine, item, {"op": MUZZIO_OP})
        self.assertIsInstance(bound, dict)
        self.assertEqual(bound["x_value"], 4)
        self.assertEqual(bound["looked_at_refs"], (c4.ref, c3.ref, c2.ref, c1.ref))
        self.assertEqual(bound["artifact_refs"], (c2.ref,))

        handler = MuzzioLookXChoiceHandler()
        ctx = _choice_ctx(self.engine, "A")
        prep = handler.prepare(bound, ctx)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.visibility, "actor_private")

        completion = handler.complete(
            prep.continuation_effect,
            {
                "selected_artifact": [c2.ref],
                "bottom_order": [c1.ref, c4.ref, c3.ref],
            },
            ctx,
        )
        intent = completion.intents[0]
        self.assertIsInstance(intent, MuzzioLookXIntent)

        events_before = len(self.engine.state.events)
        result = execute_creation_intent(self.engine, intent)
        self.assertEqual(result["put_on_battlefield"], c2.ref)
        self.assertEqual(c2.zone, "battlefield")
        self.assertEqual(c2.controller, "A")
        self.assertEqual(
            self.engine.state.players["A"].zones["library"],
            [c1.object_id, c4.object_id, c3.object_id, untouched.object_id],
        )

        # Public event does not leak bottom-ordered card names.
        for ev in self.engine.state.events[events_before:]:
            self.assertNotIn("Plains", json.dumps(ev.details, default=str))
            self.assertNotIn("Mountain", json.dumps(ev.details, default=str))

    def test_muzzio_choice_decline_and_rejects_invalid_p2_sb_90(self) -> None:
        handler = MuzzioLookXChoiceHandler()
        ctx = _choice_ctx(self.engine, "A")
        cont = {
            "op": MUZZIO_OP,
            "controller": "A",
            "stack_ref": "stack:val",
            "x_value": 2,
            "looked_at_refs": ("lib:art", "lib:land"),
            "artifact_refs": ("lib:art",),
        }

        # Non-artifact selection fails closed.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"selected_artifact": "lib:land", "bottom_order": ["lib:art"]}, ctx)

        # Out-of-set selection fails closed.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"selected_artifact": "lib:forged", "bottom_order": ["lib:art", "lib:land"]}, ctx)

        # Wrong bottom_order permutation fails closed.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"selected_artifact": "lib:art", "bottom_order": ["lib:art"]}, ctx)

        # Declining artifact selection puts all looked-at cards on bottom in chosen order.
        comp = handler.complete(cont, {"selected_artifact": [], "bottom_order": ["lib:land", "lib:art"]}, ctx)
        self.assertIsNone(comp.intents[0].selected_artifact_ref)
        self.assertEqual(comp.intents[0].bottom_order, ("lib:land", "lib:art"))

    def test_muzzio_x_determined_on_resolution_p2_sb_90(self) -> None:
        muzzio = _place_card(self.engine, seat="A", name=MUZZIO_NAME, zone="battlefield", ref="muzzio:res")
        self.engine.state.players["A"].zones["library"].clear()
        _place_card(self.engine, seat="A", name="Island", zone="library", ref="lib:r1")
        _place_card(self.engine, seat="A", name="Plains", zone="library", ref="lib:r2")

        # Activate while X == 0 (no artifacts).
        self.engine.state.players["A"].mana_pool = {"U": 4}
        item = activate_muzzio_look_x(self.engine, "A", muzzio.ref)

        # Before resolution, a Sol Ring (MV 1) enters the battlefield.
        _place_card(self.engine, seat="A", name="Sol Ring", zone="battlefield", ref="bf:sol-late")
        bound = bind_p2_b3_30_effect(self.engine, item, {"op": MUZZIO_OP})
        self.assertEqual(bound["x_value"], 1)
        self.assertEqual(len(bound["looked_at_refs"]), 1)
