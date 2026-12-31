"""E2E catalog action and contract tests for neutral adjust_time_counters.

Covers all four modal time-counter cards (0 new capabilities):
1. ``Dust of Moments`` (``41ccd197-aaec-45cb-9e8f-919c0fb54bb0``) —
   real modal cast from hand via ``game.act`` for both mode_1 (remove 2 from
   each permanent and suspended card) and mode_2 (add 2 to each permanent with
   a time counter on it and each suspended card).
2. ``Timecrafting`` (``57939644-6f9a-4653-920b-f2d28559a9ca``) —
   real announced-X modal cast from hand via ``game.act`` (mode_1 remove X,
   mode_2 add X, including X=0 and X=2).
3. ``Fury Charm`` (``b86b1878-65a9-48df-9727-1e80683d7e86``) —
   real 3-mode charm cast from hand via ``game.act`` (mode_1 destroy artifact,
   mode_2 +1/+1 and trample until end of turn checked via public object query,
   mode_3 remove 2 time counters from target permanent or suspended card).
4. ``Timebender`` (``efa3e524-1591-4036-81ec-74199cee25aa``) —
   real face-down cast + ``turn_face_up`` special action via ``game.act``,
   resolving both mode_1 (remove 2) and mode_2 (add 2) modal triggers.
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
from quorune.compiler.adjust_time_counters_templates import (
    adjust_time_counters_effect_template,
    time_counter_x_mode_pair,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.query_effect_amount_model import CastXAmountSpec
from quorune.rules.adjust_time_counters import (
    DEPENDENCIES,
    DEPENDENCIES_TARGETED,
    DIRECTION_ADD,
    DIRECTION_REMOVE,
    MECHANIC,
    OPERATION,
    PREDICATE_PERM_OR_SUSPENDED,
    PREDICATE_WITH_TIME,
    SCOPE_EACH,
    SCOPE_TARGET,
    adjust_time_counters_effect,
    adjust_time_counters_node_capabilities,
    adjust_time_counters_runtime_dependencies,
    adjust_time_counters_target_schema,
    decode_adjust_time_counters,
    matches_time_counter_target_predicate,
)
from quorune.rules.capabilities import load_default_capability_registry


_DUST_NAME, _DUST_OID = "Dust of Moments", "41ccd197-aaec-45cb-9e8f-919c0fb54bb0"
_TIMECRAFTING_NAME, _TIMECRAFTING_OID = "Timecrafting", "57939644-6f9a-4653-920b-f2d28559a9ca"
_FURY_NAME, _FURY_OID = "Fury Charm", "b86b1878-65a9-48df-9727-1e80683d7e86"
_TIMEBENDER_NAME, _TIMEBENDER_OID = "Timebender", "efa3e524-1591-4036-81ec-74199cee25aa"
_SUSPENDED_NAME = "Rift Bolt"


def _pass_all_priority(testcase: unittest.TestCase, game, *, max_steps: int = 40) -> None:
    for _ in range(max_steps):
        if not game.state.stack:
            return
        principals = list(game.pending_principals())
        testcase.assertTrue(principals, "Game stalled with non-empty stack and no principals")
        principal = principals[0]
        packet = game.packet(principal, full=True)
        decision = packet.get("decision") or {}
        if decision.get("kind") == "priority":
            scenario.accepted_action(testcase, game.act, principal, {"a": "pass"})
            continue
        testcase.fail(f"Unexpected non-priority decision while settling stack: {decision!r}")
    testcase.fail("Stack did not settle within max_steps")


def _cast_modal(
    testcase: unittest.TestCase,
    game,
    seat: str,
    card_ref: str,
    *,
    modes: list[str],
    targets: list[str] | None = None,
    x_value: int | None = None,
) -> None:
    packet = game.packet(f"pilot:{seat}", full=True)
    cast_act = find_legal_action(packet, action_id=f"cast:{card_ref}")
    testcase.assertIsNotNone(cast_act, f"Missing legal cast action for {card_ref!r}")
    payload: dict[str, object] = {
        "action_id": cast_act["id"],
        "modes": modes,
        "pay": "auto",
    }
    if targets is not None:
        payload["targets"] = targets
    if x_value is not None:
        payload["x"] = x_value
    scenario.accepted_action(testcase, game.act, f"pilot:{seat}", payload)
    _pass_all_priority(testcase, game)


class AdjustTimeCountersContractTests(unittest.TestCase):
    def test_templates_and_strict_decoder(self) -> None:
        rm_each = adjust_time_counters_effect_template(
            "Remove two time counters from each permanent and each suspended card."
        )
        add_each = adjust_time_counters_effect_template(
            "Put two time counters on each permanent with a time counter on it and each suspended card."
        )
        self.assertIsNotNone(rm_each)
        self.assertIsNotNone(add_each)
        self.assertIsNone(rm_each[2])
        self.assertIsNone(add_each[2])
        self.assertEqual(rm_each[1][0]["direction"], DIRECTION_REMOVE)
        self.assertEqual(add_each[1][0]["direction"], DIRECTION_ADD)
        self.assertEqual(rm_each[1][0]["scope"], SCOPE_EACH)

        rm_two = adjust_time_counters_effect_template(
            "Remove two time counters from target permanent or suspended card."
        )
        self.assertIsNotNone(rm_two)
        self.assertEqual(rm_two[2]["predicate"], PREDICATE_PERM_OR_SUSPENDED)
        self.assertIsNone(
            adjust_time_counters_effect_template(
                "Remove X time counters from target permanent or suspended card.",
                cast_x_available=False,
            )
        )
        pair = time_counter_x_mode_pair(
            "• Remove X time counters from target permanent or suspended card.",
            "• Put X time counters on target permanent with a time counter on it or suspended card.",
        )
        self.assertIsNotNone(pair)
        self.assertEqual(pair[0][1][0]["amount"], CastXAmountSpec().to_dict())
        self.assertEqual(pair[1][2]["predicate"], PREDICATE_WITH_TIME)

        self.assertIsNone(adjust_time_counters_effect_template("Draw a card."))
        with self.assertRaises(ValueError):
            decode_adjust_time_counters({"op": OPERATION, "schema_version": 1})
        with self.assertRaises(ValueError):
            adjust_time_counters_effect(
                direction=DIRECTION_REMOVE,
                scope=SCOPE_EACH,
                amount=2,
                card="$target.0",
            )

    def test_capabilities_trusted_all_profiles_and_runtime_validator(self) -> None:
        registry = load_default_capability_registry()
        for profile in ("traditional", "commander_duel", "commander_review"):
            closure = registry.closure(DEPENDENCIES_TARGETED, profile=profile)
            self.assertTrue(closure.trusted, f"Closure untrusted on {profile}: {closure}")

        eff_each = adjust_time_counters_effect(direction=DIRECTION_ADD, scope=SCOPE_EACH, amount=2)
        self.assertEqual(
            adjust_time_counters_node_capabilities(
                effects=(eff_each,), target_schema=None, mechanic_ids=(MECHANIC,)
            ),
            DEPENDENCIES,
        )
        eff_tgt = adjust_time_counters_effect(
            direction=DIRECTION_ADD, scope=SCOPE_TARGET, amount=2
        )
        schema_add = adjust_time_counters_target_schema(DIRECTION_ADD)
        prog = SimpleNamespace(
            effects=(eff_tgt,),
            target_schema=schema_add,
            coverage=(MECHANIC,),
            handlers=(),
            event_condition=None,
        )
        self.assertEqual(
            adjust_time_counters_runtime_dependencies(prog),
            DEPENDENCIES_TARGETED,
        )
        bad_prog = SimpleNamespace(
            effects=(eff_tgt,),
            target_schema=None,
            coverage=(MECHANIC,),
            handlers=(),
            event_condition=None,
        )
        with self.assertRaises(ValueError):
            adjust_time_counters_runtime_dependencies(bad_prog)

    def test_with_time_predicate_rejects_zero_counter_permanent(self) -> None:
        bare = SimpleNamespace(zone="battlefield", phased_out=False, counters={})
        with_time = SimpleNamespace(zone="battlefield", phased_out=False, counters={"time": 1})
        self.assertFalse(
            matches_time_counter_target_predicate(
                None,
                PREDICATE_WITH_TIME,
                {"card": bare, "zone": "battlefield", "category": "permanent"},
            )
        )
        self.assertTrue(
            matches_time_counter_target_predicate(
                None,
                PREDICATE_WITH_TIME,
                {"card": with_time, "zone": "battlefield", "category": "permanent"},
            )
        )


class AdjustTimeCountersE2ETests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Adjust Time Counters E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Island", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _require_all_exact(self) -> tuple[object, object, object, object]:
        records = []
        for name, oid in (
            (_DUST_NAME, _DUST_OID),
            (_TIMECRAFTING_NAME, _TIMECRAFTING_OID),
            (_FURY_NAME, _FURY_OID),
            (_TIMEBENDER_NAME, _TIMEBENDER_OID),
        ):
            rec = require_catalog_card(self, self.db, name)
            self.assertEqual(rec.oracle_id, oid)
            ir = compile_oracle_card(
                rec, capability_registry=self.registry, capability_profile="commander_review"
            )
            self.assertEqual(ir.status, "exact", f"{name} compiled as {ir.status!r}")
            records.append(rec)
        return tuple(records)  # type: ignore[return-value]

    def _place_suspended(self, game, seat: str, count: int, ref: str):
        suspended = require_catalog_card(self, self.db, _SUSPENDED_NAME)
        card = self.add(game.engine, suspended.name, seat=seat, zone="exile", ref=ref)
        card.counters["time"] = count
        card.face_down = False
        return card

    def test_dust_of_moments_modal_remove_and_add_e2e(self) -> None:
        dust, _, _, _ = self._require_all_exact()
        game = self.session(70262101)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("atc-dust", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        susp = self._place_suspended(game, p1, 3, "atc-dust-susp")
        perm_time = self.add(game.engine, "Grizzly Bears", seat=p2, zone="battlefield", ref="atc-dust-bear-t")
        perm_time.counters["time"] = 2
        perm_bare = self.add(game.engine, "Grizzly Bears", seat=p2, zone="battlefield", ref="atc-dust-bear-0")
        susp_id, pt_id, pb_id = susp.object_id, perm_time.object_id, perm_bare.object_id

        dust_rm = self.add(game.engine, dust.name, seat=p1, zone="hand", ref="atc-dust-rm")
        dust_add = self.add(game.engine, dust.name, seat=p1, zone="hand", ref="atc-dust-add")
        for i in range(6):
            self.add(game.engine, "Plains", seat=p1, zone="battlefield", ref=f"atc-dust-pl-{i}")

        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        # Negative rollback: bogus mode rejected without changing authoritative hash.
        packet = game.packet(f"pilot:{p1}", full=True)
        cast_act = find_legal_action(packet, action_id=f"cast:{dust_rm.ref}")
        self.assertIsNotNone(cast_act)
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                f"pilot:{p1}", {"action_id": cast_act["id"], "modes": ["mode_9"], "pay": "auto"}
            ),
        )
        self.assertEqual(game.state.cards[susp_id].counters.get("time", 0), 3)

        # mode_1 removes two time counters from each permanent and each suspended card.
        _cast_modal(self, game, p1, dust_rm.ref, modes=["mode_1"])
        self.assertEqual(game.state.cards[susp_id].counters.get("time", 0), 1)
        self.assertEqual(game.state.cards[pt_id].counters.get("time", 0), 0)
        self.assertEqual(game.state.cards[pb_id].counters.get("time", 0), 0)

        # mode_2 puts two time counters ONLY on permanents WITH a time counter and suspended cards.
        _cast_modal(self, game, p1, dust_add.ref, modes=["mode_2"])
        self.assertEqual(game.state.cards[susp_id].counters.get("time", 0), 3)
        self.assertEqual(game.state.cards[pt_id].counters.get("time", 0), 0)
        self.assertEqual(game.state.cards[pb_id].counters.get("time", 0), 0)

        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)

    def test_timecrafting_announced_x_modal_e2e(self) -> None:
        _, tc, _, _ = self._require_all_exact()
        game = self.session(70262102)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("atc-tc", "p2-hand")
        hidden = self.add(game.engine, "Mountain", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        susp = self._place_suspended(game, p1, 4, "atc-tc-susp")
        bare = self.add(game.engine, "Grizzly Bears", seat=p2, zone="battlefield", ref="atc-tc-bare")
        susp_id = susp.object_id

        tc_rm = self.add(game.engine, tc.name, seat=p1, zone="hand", ref="atc-tc-rm")
        tc_add = self.add(game.engine, tc.name, seat=p1, zone="hand", ref="atc-tc-add")
        tc_zero = self.add(game.engine, tc.name, seat=p1, zone="hand", ref="atc-tc-zero")
        for i in range(7):
            self.add(game.engine, "Mountain", seat=p1, zone="battlefield", ref=f"atc-tc-mt-{i}")

        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)

        # mode_2 rejects a permanent without a time counter (atomic rollback).
        packet = game.packet(f"pilot:{p1}", full=True)
        add_act = find_legal_action(packet, action_id=f"cast:{tc_add.ref}")
        self.assertIsNotNone(add_act)
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                f"pilot:{p1}",
                {
                    "action_id": add_act["id"],
                    "modes": ["mode_2"],
                    "targets": [bare.ref],
                    "x": 2,
                    "pay": "auto",
                },
            ),
        )

        # mode_1 removes X=2 from suspended card (4 -> 2).
        _cast_modal(self, game, p1, tc_rm.ref, modes=["mode_1"], targets=[susp.ref], x_value=2)
        self.assertEqual(game.state.cards[susp_id].counters.get("time", 0), 2)

        # mode_2 puts X=2 on suspended card (2 -> 4).
        _cast_modal(self, game, p1, tc_add.ref, modes=["mode_2"], targets=[susp.ref], x_value=2)
        self.assertEqual(game.state.cards[susp_id].counters.get("time", 0), 4)

        # X=0 is legal and leaves counters unchanged.
        _cast_modal(self, game, p1, tc_zero.ref, modes=["mode_2"], targets=[susp.ref], x_value=0)
        self.assertEqual(game.state.cards[susp_id].counters.get("time", 0), 4)

        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)

    def test_fury_charm_all_three_modes_e2e(self) -> None:
        _, _, fury, _ = self._require_all_exact()
        game = self.session(70262103)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("atc-fury", "p2-hand")
        hidden = self.add(game.engine, "Mountain", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        artifact = self.add(game.engine, "Sol Ring", seat=p2, zone="battlefield", ref="atc-fc-art")
        bear = self.add(game.engine, "Grizzly Bears", seat=p1, zone="battlefield", ref="atc-fc-bear")
        susp = self._place_suspended(game, p1, 3, "atc-fc-susp")
        art_id, bear_id, susp_id = artifact.object_id, bear.object_id, susp.object_id

        fc1 = self.add(game.engine, fury.name, seat=p1, zone="hand", ref="atc-fc-m1")
        fc2 = self.add(game.engine, fury.name, seat=p1, zone="hand", ref="atc-fc-m2")
        fc3 = self.add(game.engine, fury.name, seat=p1, zone="hand", ref="atc-fc-m3")
        for i in range(6):
            self.add(game.engine, "Mountain", seat=p1, zone="battlefield", ref=f"atc-fc-mt-{i}")

        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)

        # Cross-mode illegal target rejected atomically (bear is not an artifact for mode_1).
        packet = game.packet(f"pilot:{p1}", full=True)
        act1 = find_legal_action(packet, action_id=f"cast:{fc1.ref}")
        self.assertIsNotNone(act1)
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                f"pilot:{p1}",
                {"action_id": act1["id"], "modes": ["mode_1"], "targets": [bear.ref], "pay": "auto"},
            ),
        )

        # mode_1: destroy target artifact.
        _cast_modal(self, game, p1, fc1.ref, modes=["mode_1"], targets=[artifact.ref])
        self.assertEqual(game.state.cards[art_id].zone, "graveyard")

        # mode_2: target creature gets +1/+1 and gains trample until EOT.
        _cast_modal(self, game, p1, fc2.ref, modes=["mode_2"], targets=[bear.ref])
        eff = game.engine._effective_card_data(game.state.cards[bear_id])
        self.assertEqual((str(eff["power"]), str(eff["toughness"])), ("3", "3"))
        self.assertIn("trample", {k.casefold() for k in eff.get("keywords") or ()})

        # mode_3: remove two time counters from suspended card (3 -> 1).
        _cast_modal(self, game, p1, fc3.ref, modes=["mode_3"], targets=[susp.ref])
        self.assertEqual(game.state.cards[susp_id].counters.get("time", 0), 1)

        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)

    def test_timebender_morph_turn_face_up_modal_trigger_e2e(self) -> None:
        _, _, _, tb = self._require_all_exact()
        game = self.session(70262104)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("atc-tb", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        susp = self._place_suspended(game, p1, 3, "atc-tb-susp")
        susp_id = susp.object_id
        tb_rm = self.add(game.engine, tb.name, seat=p1, zone="hand", ref="atc-tb-rm")
        tb_add = self.add(game.engine, tb.name, seat=p1, zone="hand", ref="atc-tb-add")
        for i in range(8):
            self.add(game.engine, "Island", seat=p1, zone="battlefield", ref=f"atc-tb-is-{i}")

        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)

        # Cast both Timebenders face down via morph legal offer.
        for ref in (tb_rm.ref, tb_add.ref):
            packet = game.packet(f"pilot:{p1}", full=True)
            cast_act = find_legal_action(packet, action_id=f"cast-morph:{ref}")
            self.assertIsNotNone(cast_act, f"Missing morph cast offer for {ref}")
            scenario.accepted_action(
                self,
                game.act,
                f"pilot:{p1}",
                {"action_id": cast_act["id"], "cost_option": "morph", "pay": "auto"},
            )
            _pass_all_priority(self, game)

        def _flip_and_choose(card_ref: str, mode: str, *, check_rollback: bool = False) -> None:
            pkt = game.packet(f"pilot:{p1}", full=True)
            flip_act = find_legal_action(
                pkt,
                predicate=lambda row: row.get("action") == "turn_face_up" and row.get("card") == card_ref,
            )
            self.assertIsNotNone(flip_act, f"Missing turn_face_up offer for {card_ref}")
            scenario.accepted_action(
                self, game.act, f"pilot:{p1}", {"action_id": flip_act["id"], "pay": "auto"}
            )
            # Trigger prompt offers mode_1 (any perm or suspended) and mode_2 (perm w/ time or suspended).
            principal = list(game.pending_principals())[0]
            tpkt = game.packet(principal, full=True)
            dec = tpkt.get("decision") or {}
            self.assertEqual(dec.get("kind"), "semantic.target")
            schema = dec["ctx"]["target_schema"]
            self.assertIn(susp.ref, schema["mode_schemas"]["mode_2"]["legal_refs"] if "legal_refs" in schema["mode_schemas"]["mode_2"] else schema["mode_schemas"]["mode_2"]["groups"][0]["legal_refs"])
            if check_rollback:
                assert_rollback_unchanged(
                    self,
                    game,
                    lambda: game.act(
                        principal,
                        {"action_id": "choose", "modes": ["mode_9"], "targets": [susp.ref]},
                    ),
                )
            scenario.accepted_action(
                self,
                game.act,
                principal,
                {"action_id": "choose", "modes": [mode], "targets": [susp.ref]},
            )
            _pass_all_priority(self, game)

        # Turn first Timebender face up (mode_1: remove 2, 3 -> 1), then second (mode_2: add 2, 1 -> 3).
        _flip_and_choose(tb_rm.ref, "mode_1", check_rollback=True)
        self.assertEqual(game.state.cards[susp_id].counters.get("time", 0), 1)
        _flip_and_choose(tb_add.ref, "mode_2")
        self.assertEqual(game.state.cards[susp_id].counters.get("time", 0), 3)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
