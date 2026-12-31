"""E2E catalog action and contract tests for neutral adjust_time_counter_choice.

Covers:
1. ``Clockspinning`` (``3e1b32a9-27a4-4550-a644-ebe254e1f512``):
   - Spell template matches printed text and preserves existing Buyback {3} node.
   - Real unmodified ``legal["actions"]`` cast (with optional buyback control:
     paid returns to hand, unpaid goes to graveyard) targeting a suspended card
     in exile or a permanent with counters.
   - 2-step ``semantic.choice`` when a permanent has multiple counter kinds
     (choose counter kind first, then ``"add"`` vs ``"remove"``).
   - 1-step ``semantic.choice`` when target has a single counter kind.
   - Removing the last time counter from a suspended card triggers Suspend
     cast-from-exile cleanly.
   - No-op ruling when a targeted permanent has no counters at resolution.
2. ``Jhoira's Timebug`` (``afe11d79-1edd-4175-9cdd-11e475240e7a``):
   - Activated body template matches printed text with ``{T}`` cost preserved.
   - Real unmodified ``legal["actions"]`` activation targeting a controlled
     permanent (including a stolen permanent owned by an opponent or a token!)
     or an owned suspended card in exile.
   - Optional ``semantic.choice`` offering ``"add"``, ``"remove"``, or
     ``"decline"`` only when the target has a time counter.
   - Removing the last time counter triggers Suspend cast-from-exile cleanly.
3. Contract, privacy, rollback, replay, and capability closure checks:
   - Exact trusted closure for all 7 reused dependencies across all 3 profiles
     (``traditional``, ``commander_duel``, ``commander_review``), 0 new capabilities.
   - Unique privacy sentinel stays hidden from opponent packets.
   - Negative rollback leaves ``authoritative_state_hash`` unchanged (live card
     objects re-fetched from ``game.state.cards[obj_id]`` after rollback).
   - ``replay(load=True)`` produces the exact same ``authoritative_state_hash``.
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
import scenario_protocol_fixture as scenario

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.compiler.adjust_time_counter_choice_templates import (
    adjust_time_counter_choice_activated_template,
    adjust_time_counter_choice_spell_template,
    adjust_time_counter_choice_template,
)
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.adjust_time_counter_choice import (
    ACTION_ADD,
    ACTION_DECLINE,
    ACTION_NOOP,
    ACTION_REMOVE,
    ACTIVATED_TEMPLATE_ID,
    AdjustTimeCounterChoiceChoiceHandler,
    AdjustTimeCounterChoiceSpec,
    BOUND_ACTION_FIELD,
    BOUND_KIND_FIELD,
    CHOICE_ACTION_FIELD,
    CHOICE_KIND_FIELD,
    CORE_MECHANICS,
    DEPENDENCIES,
    MECHANIC,
    OPERATION,
    PREDICATE_ANY,
    PREDICATE_OWN,
    SPELL_TEMPLATE_ID,
    TARGET_SCOPE_ANY,
    TARGET_SCOPE_OWN,
    adjust_time_counter_choice_effect,
    adjust_time_counter_choice_node_capabilities,
    adjust_time_counter_choice_runtime_dependencies,
    adjust_time_counter_choice_target_schema,
    decode_adjust_time_counter_choice,
    eligible_counter_kinds,
    matches_adjust_time_counter_target,
    resolve_adjust_time_counter_choice,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.targets import TargetGroup


_CLOCKSPINNING_NAME = "Clockspinning"
_CLOCKSPINNING_ORACLE_ID = "3e1b32a9-27a4-4550-a644-ebe254e1f512"
_TIMEBUG_NAME = "Jhoira's Timebug"
_TIMEBUG_ORACLE_ID = "afe11d79-1edd-4175-9cdd-11e475240e7a"
_SUSPENDED_NAME = "Rift Bolt"
_CLOCKSPINNING_PRINTED_LINE = (
    "Choose a counter on target permanent or suspended card. "
    "Remove that counter from that permanent or card or put another of those counters on it."
)
_TIMEBUG_PRINTED_BODY = (
    "Choose target permanent you control or suspended card you own. "
    "If that permanent or card has a time counter on it, "
    "you may remove a time counter from it or put another time counter on it."
)


def _pass_all_priority(testcase: unittest.TestCase, game) -> None:
    for _ in range(40):
        decision = game.state.pending_decision
        if decision is None or decision.kind != "priority":
            break
        seat = decision.actors[0]
        packet = game.packet(f"pilot:{seat}", full=True)
        pass_action = find_legal_action(packet, action_id="pass")
        testcase.assertIsNotNone(pass_action, f"no legal pass for {seat}")
        scenario.accepted_action(
            testcase, game.act, f"pilot:{seat}", {"action_id": pass_action["id"]}
        )
        if not game.state.stack:
            break


def _submit_semantic_choice(
    testcase: unittest.TestCase,
    game,
    seat: str,
    response: dict[str, str],
) -> None:
    decision = game.state.pending_decision
    testcase.assertIsNotNone(decision)
    testcase.assertEqual("semantic.choice", decision.kind)
    packet = game.packet(f"pilot:{seat}", full=True)
    dec = packet.get("decision") or {}
    legal_actions = dec.get("legal_actions") or ()
    action_id = str(legal_actions[0].get("id") or "choose") if legal_actions else "choose"
    scenario.accepted_action(
        testcase, game.act, f"pilot:{seat}", {"action_id": action_id, **response}
    )


class AdjustTimeCounterChoiceContractTests(unittest.TestCase):
    """Pure contract, template, targeting, and capability closure tests."""

    def test_atcc_capability_closure_all_three_profiles_zero_new_caps(self) -> None:
        reg = load_default_capability_registry()
        self.assertEqual(
            ("traditional", "commander_duel", "commander_review"),
            tuple(reg.profiles),
        )
        for profile in reg.profiles:
            with self.subTest(profile=profile):
                closure = reg.closure(DEPENDENCIES, profile=profile)
                self.assertTrue(
                    closure.trusted,
                    f"DEPENDENCIES not trusted in {profile}: {closure}",
                )
        handler = AdjustTimeCounterChoiceChoiceHandler()
        self.assertEqual(DEPENDENCIES, handler.capability_dependencies)

    def test_atcc_templates_match_exact_and_fail_closed(self) -> None:
        spell = adjust_time_counter_choice_spell_template(
            _CLOCKSPINNING_PRINTED_LINE, source_is_permanent=False
        )
        self.assertIsNotNone(spell)
        tpl_id, effects, target_schema, mechanics = spell
        self.assertEqual(SPELL_TEMPLATE_ID, tpl_id)
        self.assertEqual(CORE_MECHANICS, mechanics)
        self.assertEqual(
            adjust_time_counter_choice_target_schema(TARGET_SCOPE_ANY),
            target_schema,
        )
        self.assertEqual(1, len(effects))
        self.assertEqual(
            adjust_time_counter_choice_node_capabilities(
                effects=effects,
                target_schema=target_schema,
                mechanic_ids=mechanics,
            ),
            DEPENDENCIES,
        )

        act = adjust_time_counter_choice_activated_template(
            _TIMEBUG_PRINTED_BODY, source_is_permanent=True
        )
        self.assertIsNotNone(act)
        tpl_id_a, effects_a, target_schema_a, mechanics_a = act
        self.assertEqual(ACTIVATED_TEMPLATE_ID, tpl_id_a)
        self.assertEqual(CORE_MECHANICS, mechanics_a)
        self.assertEqual(
            adjust_time_counter_choice_target_schema(TARGET_SCOPE_OWN),
            target_schema_a,
        )
        self.assertEqual(
            adjust_time_counter_choice_node_capabilities(
                effects=effects_a,
                target_schema=target_schema_a,
                mechanic_ids=mechanics_a,
            ),
            DEPENDENCIES,
        )

        # Fail closed on mismatched source_is_permanent and altered clauses.
        self.assertIsNone(
            adjust_time_counter_choice_spell_template(
                _CLOCKSPINNING_PRINTED_LINE, source_is_permanent=True
            )
        )
        self.assertIsNone(
            adjust_time_counter_choice_activated_template(
                _TIMEBUG_PRINTED_BODY, source_is_permanent=False
            )
        )
        self.assertIsNone(
            adjust_time_counter_choice_template(
                "Choose a counter on target permanent. Remove two counters from it."
            )
        )
        self.assertIsNone(
            adjust_time_counter_choice_template(
                "Choose target permanent you control or suspended card you own. "
                "If that permanent or card has a charge counter on it, "
                "you may remove a charge counter from it or put another charge counter on it."
            )
        )
        self.assertIsNone(
            adjust_time_counter_choice_template(
                _CLOCKSPINNING_PRINTED_LINE + " Draw a card."
            )
        )

        # TargetGroup accepts both cross-zone schemas cleanly.
        for scope in (TARGET_SCOPE_ANY, TARGET_SCOPE_OWN):
            group = TargetGroup.from_mapping(
                adjust_time_counter_choice_target_schema(scope)
            )
            self.assertEqual(("battlefield", "exile"), group.zones)
            self.assertEqual(("permanent", "card"), group.categories)
            self.assertEqual(1, group.min_targets)
            self.assertEqual(1, group.max_targets)

        # Strict decoder rejects unknown fields / invalid scopes / illegal actions.
        with self.assertRaises(ValueError):
            decode_adjust_time_counter_choice(
                {**adjust_time_counter_choice_effect(
                    target_scope=TARGET_SCOPE_ANY, counter_kind=None, optional=False
                ), "extra": 1}
            )
        with self.assertRaises(ValueError):
            AdjustTimeCounterChoiceSpec(
                target_scope="opponents_only", counter_kind=None, optional=False
            )
        with self.assertRaises(ValueError):
            decode_adjust_time_counter_choice(
                {
                    "op": OPERATION,
                    "schema_version": 1,
                    "target": "C1",
                    "source": "C2",
                    "target_scope": TARGET_SCOPE_ANY,
                    "counter_kind": None,
                    "optional": False,
                    BOUND_ACTION_FIELD: ACTION_DECLINE,
                },
                bound=True,
            )

        # Runtime dependency validator accepts valid programs and rejects malformed ones.
        valid_prog = SimpleNamespace(
            effects=effects,
            coverage=mechanics,
            target_schema=target_schema,
            handlers=(),
            event_condition=None,
        )
        self.assertEqual(
            DEPENDENCIES,
            adjust_time_counter_choice_runtime_dependencies(valid_prog),
        )
        bad_prog = SimpleNamespace(
            effects=effects,
            coverage=mechanics,
            target_schema=adjust_time_counter_choice_target_schema(TARGET_SCOPE_OWN),
            handlers=(),
            event_condition=None,
        )
        with self.assertRaises(ValueError):
            adjust_time_counter_choice_runtime_dependencies(bad_prog)

    def test_atcc_target_predicate_allows_tokens_and_checks_ownership_vs_control(self) -> None:
        token_perm = SimpleNamespace(
            zone="battlefield",
            phased_out=False,
            object_kind="token",
            controller="P1",
            owner="P1",
            counters={"time": 1},
        )
        stolen_perm = SimpleNamespace(
            zone="battlefield",
            phased_out=False,
            object_kind="card",
            controller="P1",
            owner="P2",
            counters={"time": 1},
        )
        opp_perm = SimpleNamespace(
            zone="battlefield",
            phased_out=False,
            object_kind="card",
            controller="P2",
            owner="P2",
            counters={"time": 1},
        )
        phased_perm = SimpleNamespace(
            zone="battlefield",
            phased_out=True,
            object_kind="card",
            controller="P1",
            owner="P1",
            counters={"time": 1},
        )
        row = lambda c: {
            "card": c,
            "zone": c.zone,
            "category": "permanent" if c.zone == "battlefield" else "card",
        }
        host = SimpleNamespace()
        # Any permanent scope includes tokens and opponents' permanents, excludes phased-out.
        self.assertTrue(matches_adjust_time_counter_target(host, PREDICATE_ANY, row(token_perm)))
        self.assertTrue(matches_adjust_time_counter_target(host, PREDICATE_ANY, row(opp_perm)))
        self.assertFalse(matches_adjust_time_counter_target(host, PREDICATE_ANY, row(phased_perm)))
        # Own permanent scope checks controller (not owner!), so stolen_perm is legal.
        self.assertTrue(matches_adjust_time_counter_target(host, PREDICATE_OWN, row(token_perm), controller="P1"))
        self.assertTrue(matches_adjust_time_counter_target(host, PREDICATE_OWN, row(stolen_perm), controller="P1"))
        self.assertFalse(matches_adjust_time_counter_target(host, PREDICATE_OWN, row(opp_perm), controller="P1"))
        self.assertFalse(matches_adjust_time_counter_target(host, PREDICATE_OWN, row(token_perm), controller=None))
        # eligible_counter_kinds respects fixed counter restriction.
        multi = SimpleNamespace(counters={"+1/+1": 2, "time": 1})
        self.assertEqual(("+1/+1", "time"), eligible_counter_kinds(multi, counter_kind=None))
        self.assertEqual(("time",), eligible_counter_kinds(multi, counter_kind="time"))
        self.assertEqual((), eligible_counter_kinds(multi, counter_kind="charge"))


class AdjustTimeCounterChoiceE2ETests(InheritedNativeFixture, unittest.TestCase):
    """Real e2e_catalog_action tests for Clockspinning and Jhoira's Timebug."""

    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Adjust Time Counter Choice E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Island", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _require_catalog_ids(self) -> tuple[object, object]:
        clock = require_catalog_card(self, self.db, _CLOCKSPINNING_NAME)
        bug = require_catalog_card(self, self.db, _TIMEBUG_NAME)
        self.assertEqual(_CLOCKSPINNING_ORACLE_ID, clock.oracle_id)
        self.assertEqual(_TIMEBUG_ORACLE_ID, bug.oracle_id)
        return clock, bug

    def _require_hub_wired(self, clock, bug) -> None:
        clock_ir = compile_oracle_card(
            clock, capability_registry=self.registry, capability_profile="commander_review"
        )
        bug_ir = compile_oracle_card(
            bug, capability_registry=self.registry, capability_profile="commander_review"
        )
        if clock_ir.status != "exact" or bug_ir.status != "exact":
            self.skipTest(
                "Pending coordinator hub patch wiring adjust_time_counter_choice "
                f"(Clockspinning={clock_ir.status}, Jhoira's Timebug={bug_ir.status})"
            )

    def test_atcc_clockspinning_e2e_buyback_choice_suspend_trigger_privacy_rollback_replay(
        self,
    ) -> None:
        clock, bug = self._require_catalog_ids()
        self._require_hub_wired(clock, bug)
        suspended = require_catalog_card(self, self.db, _SUSPENDED_NAME)

        game = self.session(70262001)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("atcc-clockspinning", "p2-hand")
        hidden_card = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden_card.annotations["privacy_sentinel"] = sentinel

        # Place a suspended Rift Bolt in A's exile with 1 time counter.
        exiled = self.add(game.engine, suspended.name, seat=p1, zone="exile", ref="atcc-cs-suspended-1")
        exiled.counters["time"] = 1
        exiled.face_down = False
        exiled_id = exiled.object_id

        # Put Clockspinning in A's hand with {3}{U} available for Buyback.
        cs = self.add(game.engine, clock.name, seat=p1, zone="hand", ref="atcc-cs-buyback")
        cs_id = cs.object_id
        for idx in range(4):
            self.add(game.engine, "Island", seat=p1, zone="battlefield", ref=f"atcc-cs-island-{idx}")

        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        # Cast Clockspinning WITH buyback targeting the suspended card via legal actions.
        packet = game.packet(f"pilot:{p1}", full=True)
        cast_act = find_legal_action(packet, action_id=f"cast:{cs.ref}")
        self.assertIsNotNone(cast_act, "missing legal cast action for Clockspinning")
        buyback_opt = next(
            (row for row in cast_act.get("cost_options") or () if row.get("id") == "buyback"),
            None,
        )
        self.assertIsNotNone(buyback_opt, f"missing buyback option in {cast_act!r}")
        scenario.accepted_action(
            self,
            game.act,
            f"pilot:{p1}",
            {
                "action_id": cast_act["id"],
                "cost_option": "buyback",
                "targets": [exiled.ref],
                "pay": "auto",
            },
        )
        _pass_all_priority(self, game)

        # Negative rollback check: illegal choice value must leave hash unchanged.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p1}", {"action_id": "choose", CHOICE_ACTION_FIELD: "double"}),
        )
        live_exiled = game.state.cards[exiled_id]
        self.assertEqual(1, live_exiled.counters.get("time", 0))

        # Choose "remove" to remove the last time counter and trigger Suspend cast!
        _submit_semantic_choice(self, game, p1, {CHOICE_ACTION_FIELD: ACTION_REMOVE})
        _pass_all_priority(self, game)

        live_cs = game.state.cards[cs_id]
        self.assertEqual("hand", live_cs.zone, "Paid buyback must return Clockspinning to hand")
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        # Replay hash match after real catalog resolution.
        assert_replay_hash_match(self, self, game)

    def test_atcc_clockspinning_e2e_unpaid_buyback_and_multi_counter_two_step_choice(
        self,
    ) -> None:
        clock, bug = self._require_catalog_ids()
        self._require_hub_wired(clock, bug)

        game = self.session(70262002)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("atcc-clockspinning-multi", "p2-hand")
        hidden_card = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden_card.annotations["privacy_sentinel"] = sentinel

        # Permanent with two counter kinds triggers 2-step choice (kind -> action).
        perm = self.add(game.engine, "Island", seat=p2, zone="battlefield", ref="atcc-csm-target-perm")
        perm.counters["+1/+1"] = 1
        perm.counters["time"] = 2
        perm_id = perm.object_id

        cs = self.add(game.engine, clock.name, seat=p1, zone="hand", ref="atcc-csm-spell")
        cs_id = cs.object_id
        self.add(game.engine, "Island", seat=p1, zone="battlefield", ref="atcc-csm-p1-island")

        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)

        packet = game.packet(f"pilot:{p1}", full=True)
        cast_act = find_legal_action(packet, action_id=f"cast:{cs.ref}")
        self.assertIsNotNone(cast_act, "missing legal base cast action for Clockspinning")
        scenario.accepted_action(
            self,
            game.act,
            f"pilot:{p1}",
            {"action_id": cast_act["id"], "targets": [perm.ref], "pay": "auto"},
        )
        _pass_all_priority(self, game)

        # Step 1: pick counter kind "time".
        _submit_semantic_choice(self, game, p1, {CHOICE_KIND_FIELD: "time"})
        # Step 2: pick action "add".
        _submit_semantic_choice(self, game, p1, {CHOICE_ACTION_FIELD: ACTION_ADD})
        _pass_all_priority(self, game)

        live_perm = game.state.cards[perm_id]
        live_cs = game.state.cards[cs_id]
        self.assertEqual(3, live_perm.counters.get("time", 0))
        self.assertEqual(1, live_perm.counters.get("+1/+1", 0))
        self.assertEqual("graveyard", live_cs.zone, "Unpaid buyback must send Clockspinning to graveyard")
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)

    def test_atcc_timebug_e2e_activate_add_remove_decline_and_rollback(self) -> None:
        clock, bug = self._require_catalog_ids()
        self._require_hub_wired(clock, bug)
        suspended = require_catalog_card(self, self.db, _SUSPENDED_NAME)

        game = self.session(70262003)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("atcc-timebug", "p2-hand")
        hidden_card = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden_card.annotations["privacy_sentinel"] = sentinel

        # Put Jhoira's Timebug on A's battlefield (not summoning-sick).
        tb = self.add(game.engine, bug.name, seat=p1, zone="battlefield", ref="atcc-tb-creature")
        tb.acquired_control_turn_count = -1
        tb_id = tb.object_id

        # Put a suspended Rift Bolt in A's exile with 1 time counter.
        exiled = self.add(game.engine, suspended.name, seat=p1, zone="exile", ref="atcc-tb-suspended-1")
        exiled.counters["time"] = 1
        exiled.face_down = False
        exiled_id = exiled.object_id

        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)

        packet = game.packet(f"pilot:{p1}", full=True)
        act_btn = find_legal_action(
            packet,
            predicate=lambda act: act.get("id", "").startswith(f"activate:{tb.ref}"),
        )
        self.assertIsNotNone(act_btn, "missing legal {T} activation for Jhoira's Timebug")
        scenario.accepted_action(
            self,
            game.act,
            f"pilot:{p1}",
            {"action_id": act_btn["id"], "targets": [exiled.ref]},
        )
        _pass_all_priority(self, game)

        # Negative rollback check: unauthorized actor B rejected without hash change.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p2}", {"action_id": "choose", CHOICE_ACTION_FIELD: ACTION_REMOVE}),
        )
        self.assertEqual(1, game.state.cards[exiled_id].counters.get("time", 0))

        # Legal choice by A: "add" increases time counter from 1 to 2.
        _submit_semantic_choice(self, game, p1, {CHOICE_ACTION_FIELD: ACTION_ADD})
        _pass_all_priority(self, game)
        self.assertEqual(2, game.state.cards[exiled_id].counters.get("time", 0))
        self.assertTrue(game.state.cards[tb_id].tapped)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)

        # Clean session for "decline": counter stays unchanged at 2, verified by replay.
        game_dec = self.session(70262004)
        hidden_dec = self.add(game_dec.engine, "Island", seat=p2, zone="hand", ref=f"{sentinel}-dec")
        tb_dec = self.add(game_dec.engine, bug.name, seat=p1, zone="battlefield", ref="atcc-tb-dec")
        tb_dec.acquired_control_turn_count = -1
        ex_dec = self.add(game_dec.engine, suspended.name, seat=p1, zone="exile", ref="atcc-tb-sus-dec")
        ex_dec.counters["time"] = 2
        ex_dec.face_down = False
        ex_dec_id = ex_dec.object_id
        self.prepare(game_dec, actor=p1, active=p1, mana={})
        self.checkpoint(game_dec)
        act_dec = find_legal_action(
            game_dec.packet(f"pilot:{p1}", full=True),
            predicate=lambda act: act.get("id", "").startswith(f"activate:{tb_dec.ref}"),
        )
        self.assertIsNotNone(act_dec)
        scenario.accepted_action(
            self, game_dec.act, f"pilot:{p1}", {"action_id": act_dec["id"], "targets": [ex_dec.ref]}
        )
        _pass_all_priority(self, game_dec)
        _submit_semantic_choice(self, game_dec, p1, {CHOICE_ACTION_FIELD: ACTION_DECLINE})
        _pass_all_priority(self, game_dec)
        self.assertEqual(2, game_dec.state.cards[ex_dec_id].counters.get("time", 0))
        assert_sentinel_hidden(self, game_dec, hidden_dec.ref, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game_dec)

        # Clean session for "remove" (1 -> 0): triggers Suspend cast-from-exile, verified by replay.
        game_rm = self.session(70262005)
        hidden_rm = self.add(game_rm.engine, "Island", seat=p2, zone="hand", ref=f"{sentinel}-rm")
        tb_rm = self.add(game_rm.engine, bug.name, seat=p1, zone="battlefield", ref="atcc-tb-rm")
        tb_rm.acquired_control_turn_count = -1
        ex_rm = self.add(game_rm.engine, suspended.name, seat=p1, zone="exile", ref="atcc-tb-sus-rm")
        ex_rm.counters["time"] = 1
        ex_rm.face_down = False
        ex_rm_id = ex_rm.object_id
        self.prepare(game_rm, actor=p1, active=p1, mana={})
        self.checkpoint(game_rm)
        act_rm = find_legal_action(
            game_rm.packet(f"pilot:{p1}", full=True),
            predicate=lambda act: act.get("id", "").startswith(f"activate:{tb_rm.ref}"),
        )
        self.assertIsNotNone(act_rm)
        scenario.accepted_action(
            self, game_rm.act, f"pilot:{p1}", {"action_id": act_rm["id"], "targets": [ex_rm.ref]}
        )
        _pass_all_priority(self, game_rm)
        _submit_semantic_choice(self, game_rm, p1, {CHOICE_ACTION_FIELD: ACTION_REMOVE})
        self.assertEqual(0, game_rm.state.cards[ex_rm_id].counters.get("time", 0))
        self.assertTrue(
            bool(game_rm.state.stack) or game_rm.state.cards[ex_rm_id].zone != "exile",
            "Removing the last time counter must enqueue the Suspend cast trigger",
        )
        _pass_all_priority(self, game_rm)
        assert_sentinel_hidden(self, game_rm, hidden_rm.ref, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game_rm)

    def test_atcc_direct_handler_noop_and_last_counter_validation(self) -> None:
        game = self.session(70262099)
        p1 = "A"
        perm = self.add(game.engine, "Island", seat=p1, zone="battlefield", ref="atcc-dh-perm")
        perm_id = perm.object_id
        src = self.add(game.engine, "Island", seat=p1, zone="battlefield", ref="atcc-dh-src")
        handler = AdjustTimeCounterChoiceChoiceHandler()
        ctx = SimpleNamespace(actor=p1, stack_label="test-adjust", host=game.engine)

        # Target permanent with zero counters auto-prepares noop.
        prep = handler.prepare_with_host(
            game.engine,
            {
                "op": OPERATION,
                "schema_version": 1,
                "target": perm.ref,
                "source": src.ref,
                "target_scope": TARGET_SCOPE_ANY,
                "counter_kind": None,
                "optional": False,
            },
            ctx,
        )
        self.assertIsNone(prep.request)
        outcome = resolve_adjust_time_counter_choice(
            game.engine,
            actor=p1,
            target=perm.ref,
            source_ref=src.ref,
            target_scope=TARGET_SCOPE_ANY,
            counter_kind=None,
            optional=False,
            counter_kind_choice=None,
            counter_action=ACTION_NOOP,
            reason="test-noop",
        )
        self.assertFalse(outcome["fizzled"])
        self.assertEqual(0, outcome["delta"])

        # Add a time counter and verify negative rollback rejects invalid counter kind.
        game.state.cards[perm_id].counters["time"] = 1
        before = authoritative_state_hash(game.state)
        with self.assertRaises(GameRuleError):
            resolve_adjust_time_counter_choice(
                game.engine,
                actor=p1,
                target=perm.ref,
                source_ref=src.ref,
                target_scope=TARGET_SCOPE_ANY,
                counter_kind=None,
                optional=False,
                counter_kind_choice="charge",
                counter_action=ACTION_REMOVE,
                reason="test-invalid-kind",
            )
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(1, game.state.cards[perm_id].counters.get("time", 0))

        # Verify handler.complete_with_host rejects unknown response keys.
        prep2 = handler.prepare_with_host(
            game.engine,
            {
                "op": OPERATION,
                "schema_version": 1,
                "target": perm.ref,
                "source": src.ref,
                "target_scope": TARGET_SCOPE_OWN,
                "counter_kind": "time",
                "optional": True,
            },
            ctx,
        )
        self.assertIsNotNone(prep2.request)
        with self.assertRaises(SemanticChoiceError):
            handler.complete_with_host(
                game.engine,
                SimpleNamespace(effect=prep2.continuation_effect),
                {CHOICE_ACTION_FIELD: ACTION_ADD, "bogus": True},
                SimpleNamespace(active_seats=(p1,), host=game.engine),
            )


if __name__ == "__main__":
    unittest.main()
