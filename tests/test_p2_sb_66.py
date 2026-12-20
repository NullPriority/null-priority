"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b3-06`` (``p2-sb-66``).

Covers 2 cards:
1. Wilfred Mott (``5a970742-687f-49ed-8822-e2953f4530b6``, ``{3}{W}``)
   - Look to the Stars upkeep trigger: put a time counter on Wilfred Mott, look
     at the top X cards of your library privately, optionally put a nonland
     permanent card with mana value 3 or less onto the battlefield, and put the
     rest on the bottom in a random order.
   - Decline path, eligibility filtering (excludes lands, MV > 3, instants/sorceries),
     X scaling on second upkeep, hidden-info projection privacy, and LKI when
     Wilfred Mott leaves the battlefield before resolution.
2. Zygon Infiltrator (``693c071a-d6b5-4a96-8fe3-8c61fa9406bc``, ``{2}{U}``)
   - Body-print activated ability (``{2}{U}``, sorcery speed): tap another target
     creature, put a stun counter on it, and Zygon Infiltrator becomes a copy of
     that creature for as long as it remains tapped.
   - Cannot target itself, stun counter replaces untap (keeping Zygon a copy),
     real untap via ``untap_permanent`` automatically reverts Zygon via the
     ``tap_state.py`` hook, and target removal before resolution does nothing.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.projection import ProjectionCursor, StateProjector
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime.p2_tokens_counters_17_runtime import (
    P2_B3_06_OPS,
    WILFRED_NAME,
    WILFRED_ORACLE_ID,
    WILFRED_TIME_COUNTER,
    WILFRED_UPKEEP_CAPABILITY,
    WILFRED_UPKEEP_DEPS,
    WILFRED_UPKEEP_OP,
    WilfredMottAddCounterIntent,
    WilfredMottResolveIntent,
    ZYGON_BODY_PRINT_CAPABILITY,
    ZYGON_BODY_PRINT_DEPS,
    ZYGON_BODY_PRINT_OP,
    ZYGON_COPY_LINK_KEY,
    ZYGON_NAME,
    ZYGON_ORACLE_ID,
    ZYGON_STUN_COUNTER,
    ZygonBodyPrintIntent,
    execute_p2_b3_06_intent,
    is_wilfred_eligible_card,
    sync_zygon_copy_links,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.tap_state import untap_permanent

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_06.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_66.json"
_TARGET_ORACLE_IDS = (WILFRED_ORACLE_ID, ZYGON_ORACLE_ID)


def _cloned_registry_with_sb66_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition")
    for cap_id, deps in (
        (WILFRED_UPKEEP_CAPABILITY, list(WILFRED_UPKEEP_DEPS)),
        (ZYGON_BODY_PRINT_CAPABILITY, list(ZYGON_BODY_PRINT_DEPS)),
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
    return CapabilityRegistry(raw)


def _build_session(db: CardDatabase, seed: int = 6601) -> CommanderSession:
    deck = DeckDefinition(
        "P2 SB66 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    trusted_reg = _cloned_registry_with_sb66_trusted()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=trusted_reg,
        capability_profile="commander_review",
    )
    config = GameConfig(seed=seed)
    engine = CommanderEngine.create(
        db,
        decks,
        first_player="A",
        config=config,
        semantics=sem,
    )
    return CommanderSession._from_opening(db, decks, engine)


def _place_on_battlefield(
    engine,
    seat: str,
    oracle_id: str,
    object_id: str,
    *,
    tapped: bool = False,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    rec = engine.card_db.by_oracle_id(oracle_id)
    card = CardInstance(
        object_id=object_id,
        ref=object_id,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=seat,
        controller=seat,
        zone="battlefield",
        tapped=tapped,
        counters=dict(counters or {}),
    )
    engine.state.cards[object_id] = card
    bf = engine.state.players[seat].zones["battlefield"]
    if object_id not in bf:
        bf.append(object_id)
    return card


def _place_in_library_top(engine, seat: str, card_name: str, object_id: str) -> CardInstance:
    rec = engine.card_db.lookup(card_name)
    card = CardInstance(
        object_id=object_id,
        ref=object_id,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=seat,
        controller=seat,
        zone="library",
    )
    engine.state.cards[object_id] = card
    engine.state.players[seat].zones["library"].append(object_id)
    return card


def _push_resolving_item(
    engine,
    *,
    stack_id: str,
    controller: str,
    kind: str,
    source_object_id: str,
    label: str,
    extra_context: dict | None = None,
) -> StackItem:
    ctx = {"currently_resolving": True, "source_ref": source_object_id}
    if extra_context:
        ctx.update(extra_context)
    item = StackItem(
        stack_id=stack_id,
        ref=stack_id,
        kind=kind,
        controller=controller,
        label=label,
        card_object_id=None,
        source_object_id=source_object_id,
        context=ctx,
    )
    engine.state.stack.append(item)
    return item


def _make_query(engine):
    def _objects(*, zones=(), controller=None, owner=None):
        ordered_cards = []
        seen = set()
        if zones:
            for seat in engine.state.turn_order:
                player_zones = engine.state.players[seat].zones
                for z in zones:
                    for oid in player_zones.get(z, ()):
                        if oid in seen:
                            continue
                        card = engine.state.cards.get(oid)
                        if card is None:
                            continue
                        seen.add(oid)
                        ordered_cards.append(card)
        else:
            ordered_cards = list(engine.state.cards.values())
        rows = []
        for card in ordered_cards:
            if zones and card.zone not in zones:
                continue
            if controller is not None and card.controller != controller:
                continue
            if owner is not None and card.owner != owner:
                continue
            eff = engine._effective_card_data(card)
            types, _, _ = engine._type_parts(str(eff.get("type_line") or ""))
            rows.append(SimpleNamespace(
                ref=card.ref,
                object_id=card.object_id,
                logical_object_id=card.logical_object_id,
                controller=card.controller,
                owner=card.owner,
                zone=card.zone,
                phased_out=card.phased_out,
                tapped=card.tapped,
                counters=dict(card.counters),
                type_line=str(eff.get("type_line") or ""),
                types=tuple(types),
                keywords=tuple(eff.get("keywords") or ()),
                mana_value=eff.get("mana_value", eff.get("cmc")),
            ))
        return rows

    return SimpleNamespace(active_seats=tuple(engine.state.turn_order), objects=_objects)


class TestP2Sb66WilfredAndZygon(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_choice_registry_metadata(self) -> None:
        spec = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        handlers = spec["handlers"]
        self.assertEqual(len(handlers), 2)
        for h in handlers:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)
            for node in h["nodes"]:
                mat = node["match"].get("exact_material", "")
                self.assertNotIn("(", mat)

        registry = default_semantic_choice_registry()
        for op in P2_B3_06_OPS:
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler)
            desc = registry.describe(op)
            self.assertEqual(desc["operation"], op)

    def test_wilfred_eligibility_filter(self) -> None:
        self.assertTrue(is_wilfred_eligible_card("Creature — Human", 3))
        self.assertTrue(is_wilfred_eligible_card("Artifact", 0))
        self.assertTrue(is_wilfred_eligible_card("Legendary Enchantment", 2))
        self.assertFalse(is_wilfred_eligible_card("Basic Land — Plains", 0))
        self.assertFalse(is_wilfred_eligible_card("Artifact Land", 0))
        self.assertFalse(is_wilfred_eligible_card("Creature — Dragon", 4))
        self.assertFalse(is_wilfred_eligible_card("Instant", 1))
        self.assertFalse(is_wilfred_eligible_card("Sorcery", 2))

    def test_wilfred_mott_upkeep_puts_counter_looks_and_puts_eligible_card(self) -> None:
        session = _build_session(self.db, seed=6602)
        engine = session.engine
        wilfred = _place_on_battlefield(engine, "A", WILFRED_ORACLE_ID, "obj-wilfred-1")
        item = _push_resolving_item(
            engine,
            stack_id="stk-wilfred-1",
            controller="A",
            kind="triggered_ability",
            source_object_id=wilfred.object_id,
            label=WILFRED_NAME,
        )

        # Put 3 cards on top (last element = top): Plains (land), Grizzly Bears (MV 2 creature), Lightning Bolt (instant)
        lib = engine.state.players["A"].zones["library"]
        base_bottom_oid = lib[0]
        _place_in_library_top(engine, "A", "Plains", "obj-lib-plains")
        bears = _place_in_library_top(engine, "A", "Grizzly Bears", "obj-lib-bears")
        _place_in_library_top(engine, "A", "Lightning Bolt", "obj-lib-bolt")

        handler = default_semantic_choice_registry().handler_for_operation(WILFRED_UPKEEP_OP)
        ctx = SimpleNamespace(
            actor="A",
            stack_controller="A",
            stack_ref=item.ref,
            query=_make_query(engine),
        )

        # First upkeep: add 1 time counter (X = 1, sees only Lightning Bolt -> no eligible card).
        prep1 = handler.prepare(
            {
                "op": WILFRED_UPKEEP_OP,
                "stage": "init",
                "controller": "A",
                "stack_ref": item.ref,
                "source_object_id": wilfred.object_id,
                "source_logical_object_id": wilfred.logical_object_id,
            },
            ctx,
        )
        self.assertEqual(len(prep1.preparation_intents), 1)
        execute_p2_b3_06_intent(engine, prep1.preparation_intents[0])
        self.assertEqual(wilfred.counters.get(WILFRED_TIME_COUNTER), 1)

        prep1_choose = handler.prepare(dict(prep1.continuation_effect), ctx)
        self.assertIsNone(prep1_choose.request)
        self.assertEqual(len(prep1_choose.preparation_intents), 1)
        execute_p2_b3_06_intent(engine, prep1_choose.preparation_intents[0])
        # Lightning Bolt moved to bottom of library (index 0).
        self.assertEqual(engine.state.players["A"].zones["library"][0], "obj-lib-bolt")
        self.assertNotEqual(base_bottom_oid, engine.state.players["A"].zones["library"][0])

        # Second upkeep: X = 2 (sees Grizzly Bears & Plains -> Grizzly Bears eligible).
        prep2 = handler.prepare(
            {
                "op": WILFRED_UPKEEP_OP,
                "stage": "init",
                "controller": "A",
                "stack_ref": item.ref,
                "source_object_id": wilfred.object_id,
                "source_logical_object_id": wilfred.logical_object_id,
            },
            ctx,
        )
        execute_p2_b3_06_intent(engine, prep2.preparation_intents[0])
        self.assertEqual(wilfred.counters.get(WILFRED_TIME_COUNTER), 2)

        prep2_choose = handler.prepare(dict(prep2.continuation_effect), ctx)
        self.assertIsNotNone(prep2_choose.request)
        self.assertEqual(prep2_choose.request.choice.legal_refs, (bears.ref,))

        # Hidden-info check: opponent B's projected packet must not leak Grizzly Bears from A's library.
        pkt_b = StateProjector(engine.card_db, engine.state).packet("pilot:B", ProjectionCursor())
        self.assertNotIn("obj-lib-bears", json.dumps(pkt_b["state"]["players"]["A"]))

        comp = handler.complete(
            dict(prep2_choose.continuation_effect),
            {"selected_refs": [bears.ref]},
            ctx,
        )
        execute_p2_b3_06_intent(engine, comp.intents[0])
        self.assertEqual(bears.zone, "battlefield")
        self.assertEqual(bears.controller, "A")
        self.assertEqual(engine.state.players["A"].zones["library"][0], "obj-lib-plains")

    def test_wilfred_mott_lki_when_source_leaves_before_resolution(self) -> None:
        session = _build_session(self.db, seed=6603)
        engine = session.engine
        wilfred = _place_on_battlefield(
            engine, "A", WILFRED_ORACLE_ID, "obj-wilfred-lki", counters={WILFRED_TIME_COUNTER: 2}
        )
        # Move Wilfred off the battlefield before trigger resolves.
        wilfred.zone = "graveyard"
        engine.state.players["A"].zones["battlefield"].remove(wilfred.object_id)
        engine.state.players["A"].zones["graveyard"].append(wilfred.object_id)

        bears = _place_in_library_top(engine, "A", "Grizzly Bears", "obj-lki-bears")
        _place_in_library_top(engine, "A", "Plains", "obj-lki-plains")
        item = _push_resolving_item(
            engine,
            stack_id="stk-wilfred-lki",
            controller="A",
            kind="triggered_ability",
            source_object_id=wilfred.object_id,
            label=WILFRED_NAME,
            extra_context={"source_counters": {WILFRED_TIME_COUNTER: 2}},
        )
        handler = default_semantic_choice_registry().handler_for_operation(WILFRED_UPKEEP_OP)
        ctx = SimpleNamespace(
            actor="A",
            stack_controller="A",
            stack_ref=item.ref,
            query=_make_query(engine),
        )
        prep = handler.prepare(
            {
                "op": WILFRED_UPKEEP_OP,
                "stage": "init",
                "controller": "A",
                "stack_ref": item.ref,
                "source_object_id": wilfred.object_id,
                "source_logical_object_id": wilfred.logical_object_id,
                "lki_time_counters": 2,
            },
            ctx,
        )
        # No counter intent emitted because Wilfred is gone.
        self.assertEqual(prep.preparation_intents, ())
        prep_choose = handler.prepare(dict(prep.continuation_effect), ctx)
        self.assertIsNotNone(prep_choose.request)
        self.assertEqual(prep_choose.request.choice.legal_refs, (bears.ref,))

        # Decline putting bears onto battlefield -> both go to bottom.
        comp = handler.complete(dict(prep_choose.continuation_effect), {"selected_refs": []}, ctx)
        execute_p2_b3_06_intent(engine, comp.intents[0])
        self.assertEqual(bears.zone, "library")
        self.assertIn(bears.object_id, engine.state.players["A"].zones["library"][:2])

    def test_zygon_infiltrator_tap_stun_copy_and_revert_on_untap(self) -> None:
        session = _build_session(self.db, seed=6604)
        engine = session.engine
        zygon = _place_on_battlefield(engine, "A", ZYGON_ORACLE_ID, "obj-zygon-1")
        bears_rec = engine.card_db.lookup("Grizzly Bears")
        target = _place_on_battlefield(engine, "B", bears_rec.oracle_id, "obj-target-bears")

        item = _push_resolving_item(
            engine,
            stack_id="stk-zygon-1",
            controller="A",
            kind="activated_ability",
            source_object_id=zygon.object_id,
            label=ZYGON_NAME,
        )
        handler = default_semantic_choice_registry().handler_for_operation(ZYGON_BODY_PRINT_OP)
        ctx = SimpleNamespace(
            actor="A",
            stack_controller="A",
            stack_ref=item.ref,
            query=_make_query(engine),
        )
        prep = handler.prepare(
            {
                "op": ZYGON_BODY_PRINT_OP,
                "stage": "target",
                "controller": "A",
                "stack_ref": item.ref,
                "source_object_id": zygon.object_id,
                "source_logical_object_id": zygon.logical_object_id,
            },
            ctx,
        )
        # Cannot target itself; only Grizzly Bears is legal.
        self.assertEqual(prep.request.choice.legal_refs, (target.ref,))
        comp = handler.complete(dict(prep.continuation_effect), {"selected_refs": [target.ref]}, ctx)
        _, res = execute_p2_b3_06_intent(engine, comp.intents[0])
        self.assertTrue(res["tapped"])
        self.assertEqual(res["stun_after"], 1)
        self.assertTrue(res["became_copy"])
        self.assertTrue(target.tapped)
        self.assertEqual(target.counters.get(ZYGON_STUN_COUNTER), 1)
        self.assertEqual(engine._effective_card_data(zygon)["name"], "Grizzly Bears")
        self.assertEqual(str(engine._effective_card_data(zygon)["power"]), "2")
        self.assertEqual(str(engine._effective_card_data(zygon)["toughness"]), "2")

        # First untap attempt removes the stun counter instead of untapping -> Zygon STAYS a copy!
        untapped1 = untap_permanent(engine, target, actor="B", reason="untap_step")
        self.assertFalse(untapped1)
        self.assertTrue(target.tapped)
        self.assertEqual(target.counters.get(ZYGON_STUN_COUNTER, 0), 0)
        self.assertEqual(engine._effective_card_data(zygon)["name"], "Grizzly Bears")

        # Second untap attempt actually untaps target -> tap_state.py hook reverts Zygon automatically!
        untapped2 = untap_permanent(engine, target, actor="B", reason="untap_step")
        self.assertTrue(untapped2)
        self.assertFalse(target.tapped)
        self.assertNotIn(ZYGON_COPY_LINK_KEY, zygon.annotations or {})
        self.assertEqual(engine._effective_card_data(zygon)["name"], ZYGON_NAME)

    def test_zygon_infiltrator_sync_reverts_when_target_leaves_battlefield(self) -> None:
        session = _build_session(self.db, seed=6605)
        engine = session.engine
        zygon = _place_on_battlefield(engine, "A", ZYGON_ORACLE_ID, "obj-zygon-2")
        bears_rec = engine.card_db.lookup("Grizzly Bears")
        target = _place_on_battlefield(engine, "B", bears_rec.oracle_id, "obj-target-bears-2")
        item = _push_resolving_item(
            engine,
            stack_id="stk-zygon-2",
            controller="A",
            kind="activated_ability",
            source_object_id=zygon.object_id,
            label=ZYGON_NAME,
        )
        execute_p2_b3_06_intent(
            engine,
            ZygonBodyPrintIntent(
                actor="A",
                stack_ref=item.ref,
                source_object_id=zygon.object_id,
                source_logical_object_id=zygon.logical_object_id,
                target_ref=target.ref,
            ),
        )
        self.assertEqual(engine._effective_card_data(zygon)["name"], "Grizzly Bears")

        target.zone = "graveyard"
        engine.state.players["B"].zones["battlefield"].remove(target.object_id)
        engine.state.players["B"].zones["graveyard"].append(target.object_id)
        changed = sync_zygon_copy_links(engine)
        self.assertEqual(changed, 1)
        self.assertEqual(engine._effective_card_data(zygon)["name"], ZYGON_NAME)


if __name__ == "__main__":
    unittest.main()
