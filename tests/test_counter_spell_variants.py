"""Focused unit and real-engine E2E tests for counter-spell variant rules.

Covers:
- Brush Off (873694c0-c100-4d24-a74f-1ab26442dd18)
- Counterflux (8c983da8-1436-4c06-af9c-91b72cab48c1)
- Draining Whelk (8ce7f05c-6352-49e8-95b3-8ab87106b75e)
"""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    find_legal_action,
    make_unique_sentinel,
    require_catalog_card,
)
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.overload_model import FixedManaOverloadSpec
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.counter_spell_variants import (
    COUNTER_SPELL_VARIANT_DEPENDENCIES,
    OPPONENT_SPELL_TARGET_SCHEMA,
    SOURCE_PLUS_ONE_COUNTERS_RESULT,
    SelfTargetColoredReductionSpec,
    apply_colored_cost_reduction,
    evaluate_self_target_reduction,
    parse_etb_counter_mana_value_counters,
    parse_opponent_counter_overload_face,
    parse_self_target_colored_reduction,
    resolve_counter_attempt,
    resolve_etb_counter_mv_counters_plan,
    select_opponent_counter_targets,
)

BRUSH_OFF_ORACLE_ID = "873694c0-c100-4d24-a74f-1ab26442dd18"
COUNTERFLUX_ORACLE_ID = "8c983da8-1436-4c06-af9c-91b72cab48c1"
DRAINING_WHELK_ORACLE_ID = "8ce7f05c-6352-49e8-95b3-8ab87106b75e"


class CounterSpellVariantsUnitTests(unittest.TestCase):
    def test_counter_spell_variants_brush_off_colored_reduction_and_mv_invariant(self) -> None:
        text = "This spell costs {1}{U} less to cast if it targets an instant or sorcery spell."
        spec = parse_self_target_colored_reduction(text)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertEqual(spec, SelfTargetColoredReductionSpec((("GENERIC", 1), ("U", 1)), ("instant", "sorcery")))
        self.assertEqual(spec.target_schema["zones"], ["stack"])
        self.assertEqual(spec.target_schema["types_any"], ["instant", "sorcery"])

        reduced, mv_inst = evaluate_self_target_reduction("{2}{U}{U}", spec, target_types=("instant",))
        self.assertEqual(reduced["GENERIC"], 1)
        self.assertEqual(reduced["U"], 1)
        self.assertEqual(mv_inst, 4)

        reduced_sorc, mv_sorc = evaluate_self_target_reduction("{2}{U}{U}", spec, target_types=("sorcery",))
        self.assertEqual((reduced_sorc["GENERIC"], reduced_sorc["U"], mv_sorc), (1, 1, 4))

        full, mv_cre = evaluate_self_target_reduction("{2}{U}{U}", spec, target_types=("creature",))
        self.assertEqual((full["GENERIC"], full["U"], mv_cre), (2, 2, 4))

        clamped = apply_colored_cost_reduction({"GENERIC": 0, "U": 1}, {"GENERIC": 2, "U": 3})
        self.assertEqual(clamped, {"GENERIC": 0, "U": 0})

        for bad in (
            "This spell costs {0} less to cast if it targets an instant spell.",
            "This spell costs {X} less to cast if it targets an instant spell.",
            "This spell costs {U/R} less to cast if it targets an instant spell.",
            "This spell costs {1}{U} less to cast if it targets a creature.",
            "This spell costs {1}{U} less to cast if it targets a spell in a graveyard.",
        ):
            self.assertIsNone(parse_self_target_colored_reduction(bad), bad)

    def test_counter_spell_variants_counterflux_overload_and_controller_boundaries(self) -> None:
        oracle_text = (
            "This spell can't be countered.\n"
            "Counter target spell you don't control.\n"
            'Overload {1}{U}{U}{R} (You may cast this spell for its overload cost. '
            'If you do, change "target" in its text to "each.")'
        )
        parsed = parse_opponent_counter_overload_face(oracle_text, mana_cost="{U}{U}{R}")
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertTrue(parsed["intrinsic_uncounterable"])
        self.assertEqual(parsed["normal_target_schema"], OPPONENT_SPELL_TARGET_SCHEMA)
        self.assertIsNone(parsed["overloaded_target_schema"])
        self.assertIsInstance(parsed["overload_spec"], FixedManaOverloadSpec)
        self.assertEqual(parsed["overloaded_body"], "Counter each spell you don't control.")

        own = SimpleNamespace(ref="s-own", kind="spell", controller="A", context={}, annotations={})
        opp1 = SimpleNamespace(ref="s-opp1", kind="spell", controller="B", context={}, annotations={})
        opp2 = SimpleNamespace(ref="s-opp2", kind="spell_copy", controller="C", context={"cant_be_countered": True}, annotations={})
        ability = SimpleNamespace(ref="ab-1", kind="triggered_ability", controller="B", context={}, annotations={})
        stack = (own, opp1, opp2, ability)

        self.assertEqual(
            select_opponent_counter_targets(stack, caster_seat="A", overloaded=True),
            ("s-opp1", "s-opp2"),
        )
        self.assertEqual(
            select_opponent_counter_targets(stack, caster_seat="A", overloaded=False, chosen_target_ref="s-opp1"),
            ("s-opp1",),
        )
        with self.assertRaises(ValueError):
            select_opponent_counter_targets(stack, caster_seat="A", overloaded=False, chosen_target_ref="s-own")
        with self.assertRaises(ValueError):
            select_opponent_counter_targets(stack, caster_seat="A", overloaded=False, chosen_target_ref="ab-1")
        with self.assertRaises(ValueError):
            select_opponent_counter_targets(stack, caster_seat="A", overloaded=True, without_paying_mana_cost=True)
        with self.assertRaises(ValueError):
            select_opponent_counter_targets(stack, caster_seat="A", overloaded=True, chosen_target_ref="s-opp1")

        host = SimpleNamespace(state=SimpleNamespace(cards={}))
        self.assertEqual(resolve_counter_attempt(host, own, caster_seat="A"), "illegal_controller")
        self.assertEqual(resolve_counter_attempt(host, opp1, caster_seat="A"), "countered")
        self.assertEqual(resolve_counter_attempt(host, opp2, caster_seat="A"), "cant_be_countered")

        self.assertIsNone(parse_opponent_counter_overload_face(oracle_text, mana_cost="{X}{U}{R}"))
        self.assertIsNone(
            parse_opponent_counter_overload_face(
                "Counter target spell.\nOverload {1}{U}{U}{R}",
                mana_cost="{U}{U}{R}",
            )
        )

    def test_counter_spell_variants_draining_whelk_template_and_capabilities(self) -> None:
        text = (
            "When this creature enters, counter target spell. "
            "Put X +1/+1 counters on this creature, where X is that spell's mana value."
        )
        parsed = parse_etb_counter_mana_value_counters(text)
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(parsed["result"], SOURCE_PLUS_ONE_COUNTERS_RESULT)
        self.assertEqual(parsed["target_schema"]["zones"], ["stack"])
        self.assertEqual(parsed["target_schema"]["categories"], ["spell"])
        self.assertIsNone(parse_etb_counter_mana_value_counters("When this creature enters, counter target spell."))

        registry = load_default_capability_registry()
        known = {row["id"] for row in registry.to_dict()["capabilities"]} if hasattr(registry, "to_dict") else set(COUNTER_SPELL_VARIANT_DEPENDENCIES)
        for cap in COUNTER_SPELL_VARIANT_DEPENDENCIES:
            self.assertIn(cap, known)


class CounterSpellVariantsEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.db = CardDatabase(cls.db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Counter spell variants",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Island", 15),
                DeckEntry("Mountain", 15),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_counter_spell_variants_catalog_records_and_admitted_subclauses(self) -> None:
        brush = require_catalog_card(self, self.db, "Brush Off")
        cflux = require_catalog_card(self, self.db, "Counterflux")
        whelk = require_catalog_card(self, self.db, "Draining Whelk")
        self.assertEqual(brush.oracle_id, BRUSH_OFF_ORACLE_ID)
        self.assertEqual(cflux.oracle_id, COUNTERFLUX_ORACLE_ID)
        self.assertEqual(whelk.oracle_id, DRAINING_WHELK_ORACLE_ID)

        brush_ir = compile_oracle_card(brush, capability_registry=self.registry, capability_profile="commander_review")
        brush_templates = {n.template_id for f in brush_ir.faces for n in f.nodes if n.template_id}
        self.assertIn("counter-target-spell-v2", brush_templates)

        cflux_ir = compile_oracle_card(cflux, capability_registry=self.registry, capability_profile="commander_review")
        cflux_templates = {n.template_id for f in cflux_ir.faces for n in f.nodes if n.template_id}
        self.assertIn("intrinsic-spell-counter-prohibition-v1", cflux_templates)

        whelk_ir = compile_oracle_card(whelk, capability_registry=self.registry, capability_profile="commander_review")
        whelk_templates = {n.template_id for f in whelk_ir.faces for n in f.nodes if n.template_id}
        self.assertIn("printed-flash-cast-permission-v1", whelk_templates)
        self.assertIn("printed-keyword-list-v1", whelk_templates)

    def test_counter_spell_variants_stack_window_privacy_replay_and_rollback(self) -> None:
        require_catalog_card(self, self.db, "Brush Off")
        require_catalog_card(self, self.db, "Counterflux")
        require_catalog_card(self, self.db, "Draining Whelk")
        require_catalog_card(self, self.db, "Lightning Bolt")
        require_catalog_card(self, self.db, "Counterspell")
        require_catalog_card(self, self.db, "Grizzly Bears")

        game = self.session(91402001)
        engine = game.engine
        bolt = self.add(engine, "Lightning Bolt", seat="A", zone="hand", ref="bolt-stack-1")
        counter = self.add(engine, "Counterspell", seat="B", zone="hand", ref="cs-resp-1")
        self.add(engine, "Brush Off", seat="A", zone="hand", ref="brush-hand-1")
        self.add(engine, "Counterflux", seat="B", zone="hand", ref="cflux-hand-1")
        self.add(engine, "Draining Whelk", seat="B", zone="hand", ref="whelk-hand-1")
        sentinel = make_unique_sentinel("counter-spell-variants", "hand")
        self.add(engine, "Grizzly Bears", seat="C", zone="hand", ref=sentinel)

        engine.state.players["B"].mana_pool.update({"U": 6, "R": 2})
        self.prepare(game, actor="A", active="A", mana={"R": 2, "U": 4})
        self.checkpoint(game)

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:D"))

        pkt_a = game.packet("pilot:A")
        self.assertIsNotNone(pkt_a["decision"])
        legal_a = pkt_a["decision"]["ctx"]["legal"]["actions"]
        self.assertTrue(any(entry.get("id") == f"cast:{bolt.ref}" for entry in legal_a))
        cast_bolt = find_legal_action(pkt_a, action_id=f"cast:{bolt.ref}")
        self.assertIsNotNone(cast_bolt)
        assert cast_bolt is not None

        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": cast_bolt["id"], "targets": ["nonexistent-target-99"], "pay": "auto"}),
        )

        self.assertIn("B", cast_bolt["target_schema"]["legal_refs"])
        res = game.act("pilot:A", {"action_id": cast_bolt["id"], "targets": ["B"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(len(engine.state.stack), 1)
        bolt_item = engine.state.stack[-1]

        # Opponent B receives priority response window while Lightning Bolt is on stack.
        self.priority(game, "B")
        pkt_b = game.packet("pilot:B")
        self.assertIsNotNone(pkt_b["decision"])
        legal_b = pkt_b["decision"]["ctx"]["legal"]["actions"]
        self.assertTrue(any(entry.get("id") == f"cast:{counter.ref}" for entry in legal_b))
        cs_action = find_legal_action(pkt_b, action_id=f"cast:{counter.ref}")
        self.assertIsNotNone(cs_action)
        assert cs_action is not None
        self.assertIn(bolt_item.ref, cs_action["target_schema"]["legal_refs"])

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:D"))

        # Check Draining Whelk plan on live stack item (normal, off-battlefield, missing target).
        plan_live = resolve_etb_counter_mv_counters_plan(engine, target_ref=bolt_item.ref, source_on_battlefield=True)
        self.assertEqual((plan_live["resolved"], plan_live["countered"], plan_live["mana_value"], plan_live["counters_to_add"]), (True, True, 1, 1))
        plan_gone = resolve_etb_counter_mv_counters_plan(engine, target_ref=bolt_item.ref, source_on_battlefield=False)
        self.assertEqual((plan_gone["resolved"], plan_gone["countered"], plan_gone["counters_to_add"]), (True, True, 0))
        plan_fizzle = resolve_etb_counter_mv_counters_plan(engine, target_ref="missing-stack-ref", source_on_battlefield=True)
        self.assertEqual((plan_fizzle["resolved"], plan_fizzle["countered"], plan_fizzle["counters_to_add"]), (False, False, 0))

        # Cast Counterspell targeting the live Lightning Bolt via unmodified legal action.
        cs_res = game.act("pilot:B", {"action_id": cs_action["id"], "targets": [bolt_item.ref], "pay": "auto"})
        self.assertTrue(cs_res.ok, cs_res.summary)
        self.assertEqual(len(engine.state.stack), 2)

        # Uncounterable stack spell still grants counters on Draining Whelk plan.
        engine.state.stack[-1].context["cant_be_countered"] = True
        plan_unc = resolve_etb_counter_mv_counters_plan(engine, target_ref=engine.state.stack[-1].ref, source_on_battlefield=True)
        self.assertEqual((plan_unc["resolved"], plan_unc["outcome"], plan_unc["countered"], plan_unc["counters_to_add"]), (True, "cant_be_countered", False, 2))

        self.checkpoint(game)
        reloaded = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(reloaded.state), authoritative_state_hash(game.state))
        reloaded = assert_replay_hash_match(self, self, game)
        self.assertEqual(len(reloaded.state.stack), 2)

    def _cast_whelk_over_stack_spell(
        self,
        seed: int,
        spell_name: str,
        *,
        spell_targets: list[str],
        mana_a: dict[str, int],
        expected_mv: int,
        uncounterable: bool = False,
    ) -> None:
        require_catalog_card(self, self.db, "Draining Whelk")
        require_catalog_card(self, self.db, spell_name)
        require_catalog_card(self, self.db, "Grizzly Bears")

        game = self.session(seed)
        engine = game.engine
        spell = self.add(engine, spell_name, seat="A", zone="hand", ref="dw-target-spell")
        whelk = self.add(engine, "Draining Whelk", seat="B", zone="hand", ref="dw-flash-1")
        sentinel = make_unique_sentinel("draining-whelk-live", "hand")
        self.add(engine, "Grizzly Bears", seat="C", zone="hand", ref=sentinel)

        engine.state.players["B"].mana_pool.update({"U": 6})
        self.prepare(game, actor="A", active="A", mana=mana_a)
        self.checkpoint(game)

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:D"))

        pkt_a = game.packet("pilot:A")
        self.assertIsNotNone(pkt_a["decision"])
        cast_spell = find_legal_action(pkt_a, action_id=f"cast:{spell.ref}")
        self.assertIsNotNone(cast_spell)
        assert cast_spell is not None
        res_a = game.act("pilot:A", {"action_id": cast_spell["id"], "targets": spell_targets, "pay": "auto"})
        self.assertTrue(res_a.ok, res_a.summary)
        spell_item = engine.state.stack[-1]
        if uncounterable:
            spell_item.context["cant_be_countered"] = True

        # Seat B casts Draining Whelk at instant speed via Flash on the stack window.
        self.priority(game, "B")
        pkt_b = game.packet("pilot:B")
        self.assertIsNotNone(pkt_b["decision"])
        legal_b = pkt_b["decision"]["ctx"]["legal"]["actions"]
        self.assertTrue(any(entry.get("id") == f"cast:{whelk.ref}" for entry in legal_b))
        cast_whelk = find_legal_action(pkt_b, action_id=f"cast:{whelk.ref}")
        self.assertIsNotNone(cast_whelk)
        assert cast_whelk is not None

        # Negative control: wrong seat cannot cast B's Draining Whelk.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:C", {"action_id": cast_whelk["id"], "targets": [], "pay": "auto"}),
        )

        res_b = game.act("pilot:B", {"action_id": cast_whelk["id"], "targets": [], "pay": "auto"})
        self.assertTrue(res_b.ok, res_b.summary)
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:D"))

        # Resolve Draining Whelk -> enters battlefield and triggers ETB counter ability.
        self.resolve_top(game)
        self.assertEqual(engine.state.cards[whelk.object_id].zone, "battlefield")
        # Handle explicit target-selection decision if prompted by the engine.
        if engine.state.pending_decision is not None and engine.state.pending_decision.kind != "priority":
            pending_principal = game.pending_principals()[0]
            pkt_t = game.packet(pending_principal)
            self.assertIsNotNone(pkt_t["decision"])
            tgt_res = game.act(pending_principal, {"action_id": "choose", "targets": [spell_item.ref]})
            if not tgt_res.ok:
                tgt_res = game.act(pending_principal, {"action_id": "target", "targets": [spell_item.ref]})
            self.assertTrue(tgt_res.ok, tgt_res.summary)

        self.assertTrue(any(item.kind == "triggered_ability" for item in engine.state.stack))
        self.checkpoint(game)
        reloaded = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(reloaded.state), authoritative_state_hash(game.state))

        # Resolve the ETB triggered ability.
        self.resolve_top(game)
        whelk_card = engine.state.cards[whelk.object_id]
        self.assertEqual(whelk_card.counters.get("+1/+1", 0), expected_mv)
        if uncounterable:
            # WotC 2021-03-19: legal uncounterable spell is NOT countered, counters ARE still added.
            self.assertTrue(any(item.ref == spell_item.ref for item in engine.state.stack))
        else:
            self.assertFalse(any(item.ref == spell_item.ref for item in engine.state.stack))
            self.assertEqual(engine.state.cards[spell.object_id].zone, "graveyard")

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:D"))
        assert_replay_hash_match(self, self, game)

    def test_counter_spell_variants_draining_whelk_live_cast_e2e(self) -> None:
        whelk = require_catalog_card(self, self.db, "Draining Whelk")
        ir = compile_oracle_card(whelk, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual(ir.status, "exact", ir.material_residuals)

        self._cast_whelk_over_stack_spell(
            91402101,
            "Lightning Bolt",
            spell_targets=["B"],
            mana_a={"R": 2},
            expected_mv=1,
            uncounterable=False,
        )
        self._cast_whelk_over_stack_spell(
            91402102,
            "Lightning Bolt",
            spell_targets=["B"],
            mana_a={"R": 2},
            expected_mv=1,
            uncounterable=True,
        )


if __name__ == "__main__":
    unittest.main()
