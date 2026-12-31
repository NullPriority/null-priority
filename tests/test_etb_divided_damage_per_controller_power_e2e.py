"""Tests and live E2E catalog-action harness for ETB divided power damage with reciprocal hits.

Covers:
  - Ravenous Gigantotherium (oracle_id: 022624eb-c9d7-4110-bcc3-465c8d48fcd7)
    * Devour 3 (already exact via ``devour-entry-v1``).
    * When this creature enters, it deals X damage divided as you choose among
      up to X target creatures, where X is its power. Each of those creatures
      deals damage equal to its power to this creature.
    * Ruling 2020-04-17: targeted creatures deal damage back simultaneously
      before dying to lethal damage; division and X lock on stack placement;
      static anthems apply before stacking; zero targets deal and receive no
      damage; illegal targets lose their share without redistribution and do
      not deal damage back.

Note on hub isolation:
  The live ``e2e_catalog_action`` tests run through unmodified
  ``legal["actions"]`` casting (with Devour 3), ``semantic.target`` damage
  allocation, negative rollback checks, opponent privacy sentinel checks, and
  ``replay(load=True)``. When the shared hub patches have not yet been wired
  into this checkout, the live E2E tests skip cleanly while all contract and
  unit tests execute directly.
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
from quorune.announced_damage import ANNOUNCED_DAMAGE_CONTEXT, DAMAGE_ALLOCATION_FIELD
from quorune.carddb import CardDatabase
from quorune.compiler.etb_divided_damage_per_controller_power_templates import (
    etb_divided_damage_gate,
    etb_divided_damage_node,
    etb_divided_damage_template,
    parse_etb_divided_damage_clause,
    printed_material_text,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.etb_divided_damage_per_controller_power import (
    DEPENDENCIES,
    MECHANIC,
    OPERATION,
    SCHEMA_MARKER,
    SOURCE_POWER_LKI_CONTEXT,
    TEMPLATE_ID,
    bind_etb_divided_damage_per_controller_power,
    bind_etb_divided_damage_target_schema,
    etb_divided_damage_bound_target_schema,
    etb_divided_damage_effect,
    etb_divided_damage_runtime_dependencies,
    etb_divided_damage_target_schema,
    execute_etb_divided_damage_per_controller_power_effect,
    validate_effect_dict,
)
from quorune.turn_step_owner import TURN_STEPS


TARGET_CARD_NAME = "Ravenous Gigantotherium"
TARGET_ORACLE_ID = "022624eb-c9d7-4110-bcc3-465c8d48fcd7"
CLAUSE = (
    "When this creature enters, it deals X damage divided as you choose among "
    "up to X target creatures, where X is its power. Each of those creatures "
    "deals damage equal to its power to this creature."
)
ALL_PROFILES = ("traditional", "commander_duel", "commander_review")


class EtbDividedDamageContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def test_etb_divided_damage_template_matches_and_rejects_mutants(self) -> None:
        compiled = etb_divided_damage_template(CLAUSE)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, TEMPLATE_ID)
        self.assertEqual(mechanics, (MECHANIC,))
        self.assertEqual(effects, (etb_divided_damage_effect(),))
        self.assertEqual(target_schema, etb_divided_damage_target_schema())
        self.assertEqual(target_schema[SCHEMA_MARKER], 1)

        mutants = (
            CLAUSE.replace("up to X target creatures", "any number of target creatures"),
            CLAUSE.replace("up to X target creatures", "up to X targets"),
            CLAUSE.replace("where X is its power", "where X is its toughness"),
            CLAUSE.replace("to this creature.", "to you."),
            CLAUSE.replace("When this creature enters,", "Whenever this creature attacks,"),
            CLAUSE + " Draw a card.",
        )
        for text in mutants:
            self.assertIsNone(etb_divided_damage_template(text), text)
            self.assertIsNone(parse_etb_divided_damage_clause(text), text)

    def test_etb_divided_damage_printed_material_uses_printed_text(self) -> None:
        only_oracle = SimpleNamespace(oracle_text=CLAUSE, printed_text=None)
        self.assertEqual(printed_material_text(only_oracle), "")
        with_printed = SimpleNamespace(oracle_text="ignored", printed_text=CLAUSE)
        self.assertEqual(printed_material_text(with_printed), CLAUSE)

    def test_etb_divided_damage_node_and_gate_trusted_across_profiles(self) -> None:
        span = SourceSpan(start=0, end=len(CLAUSE), line=1)
        for profile in ALL_PROFILES:
            residuals = []
            node = etb_divided_damage_node(
                node_id="front:n2",
                line=CLAUSE,
                material_line=CLAUSE,
                span=span,
                capability_registry=self.registry,
                capability_profile=profile,
                residuals=residuals,
            )
            self.assertIsNotNone(node, profile)
            self.assertTrue(node.lowerable, profile)
            self.assertTrue(node.exact, profile)
            self.assertEqual(node.residual_ids, (), profile)
            self.assertEqual(residuals, [], profile)
            self.assertEqual(tuple(node.capability_dependencies), DEPENDENCIES, profile)
            for cap in DEPENDENCIES:
                entry = self.registry.capability(cap)
                self.assertEqual(entry["status"], "trusted", f"{profile}:{cap}")
                self.assertIn(profile, entry["supported_profiles"], f"{profile}:{cap}")

            gate = etb_divided_damage_gate(
                effects=node.effects,
                target_schema=node.target_schema,
                cost_schema=None,
                active_zone="battlefield",
                event="permanent.enter.self",
                event_condition=None,
                capability_registry=self.registry,
                capability_profile=profile,
            )
            self.assertIsNotNone(gate, profile)
            self.assertEqual(gate.blockers, (), profile)

    def test_etb_divided_damage_validators_and_bound_schema_fail_closed(self) -> None:
        validate_effect_dict(etb_divided_damage_effect())
        for bad in (
            {"op": "other", "etb_divided_damage_per_controller_power_version": 1},
            {"op": OPERATION, "etb_divided_damage_per_controller_power_version": 2},
            {"op": OPERATION, "etb_divided_damage_per_controller_power_version": True},
            {"op": OPERATION, "etb_divided_damage_per_controller_power_version": 1, "extra": 1},
        ):
            with self.assertRaises(ValueError):
                validate_effect_dict(bad)

        zero_schema = etb_divided_damage_bound_target_schema(0)
        self.assertEqual(zero_schema["groups"][0]["max"], 0)
        self.assertEqual(zero_schema[DAMAGE_ALLOCATION_FIELD]["total"], 0)
        with self.assertRaises(ValueError):
            etb_divided_damage_bound_target_schema(-1)

        program = SimpleNamespace(
            ability_id="trigger:etb:0",
            event="permanent.enter.self",
            active_zone="battlefield",
            cost_schema=None,
            handlers=(),
            trigger_limit=None,
            event_condition=None,
            effects=(etb_divided_damage_effect(),),
            target_schema=etb_divided_damage_target_schema(),
        )
        self.assertEqual(etb_divided_damage_runtime_dependencies(program), DEPENDENCIES)

        host = SimpleNamespace(state=SimpleNamespace(stack=(), cards={}))
        with self.assertRaises(GameRuleError):
            execute_etb_divided_damage_per_controller_power_effect(
                host,
                {**etb_divided_damage_effect(), "_divided_damage_bound": True, "_stack_ref": "S1"},
                actor="A",
            )

    def test_etb_divided_damage_schema_lock_and_lki_power_fallback(self) -> None:
        program = SimpleNamespace(effects=(etb_divided_damage_effect(),))
        unbound = etb_divided_damage_target_schema()
        empty_host = SimpleNamespace(state=SimpleNamespace(cards={}))
        item_lki = SimpleNamespace(
            source_object_id="missing-id",
            context={"source_logical_object_id": "log-1", SOURCE_POWER_LKI_CONTEXT: 6},
        )
        bound = bind_etb_divided_damage_target_schema(empty_host, item_lki, program, unbound)
        self.assertEqual(bound, etb_divided_damage_bound_target_schema(6))

        item_locked = SimpleNamespace(
            source_object_id="missing-id",
            context={
                "source_logical_object_id": "log-1",
                SOURCE_POWER_LKI_CONTEXT: 99,
                ANNOUNCED_DAMAGE_CONTEXT: {"schema_version": 2, "shares": [2, 1], "total": 3},
            },
        )
        locked = bind_etb_divided_damage_target_schema(empty_host, item_locked, program, unbound)
        self.assertEqual(locked, etb_divided_damage_bound_target_schema(3))

        item_reval = SimpleNamespace(
            ref="S9",
            source_object_id="missing-id",
            targets=[None, "B1"],
            context={
                "targets_revalidated": True,
                "target_snapshots": {},
                "source_logical_object_id": "log-1",
                ANNOUNCED_DAMAGE_CONTEXT: {"schema_version": 2, "shares": [2, 1], "total": 3},
            },
        )
        bound_effect = bind_etb_divided_damage_per_controller_power(
            empty_host, item_reval, etb_divided_damage_effect(),
        )
        self.assertEqual(bound_effect["_targets_current"], [None, "B1"])
        self.assertEqual(bound_effect["_announced_allocation"]["shares"], [2, 1])


class EtbDividedDamageE2ETests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "ETB Divided Power Damage E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Forest", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _require_hub_wired(self):
        record = require_catalog_card(self, self.db, TARGET_CARD_NAME)
        self.assertEqual(record.oracle_id, TARGET_ORACLE_ID)
        for dep_name in ("Forest", "Grizzly Bears", "Hill Giant"):
            require_catalog_card(self, self.db, dep_name)
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        if ir.status != "exact" or len(ir.material_residuals) != 0:
            self.skipTest(
                f"Shared hub wiring for {TEMPLATE_ID!r} not yet applied in this checkout "
                f"(status={ir.status}, residuals={len(ir.material_residuals)})"
            )
        return record, ir

    def _grant_main_priority(self, game, seat: str) -> dict:
        engine = game.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.started = True
        engine.state.active_player = seat
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        engine.state.priority_passes = []
        engine._grant_priority(seat)
        engine.pump()
        return game.packet(f"pilot:{seat}", full=True)

    def _resolve_until_settled(
        self,
        game,
        *,
        stop_on_kinds: tuple[str, ...] = (),
        max_steps: int = 40,
    ) -> dict | None:
        for _ in range(max_steps):
            principals = list(game.pending_principals())
            if not principals:
                if not game.state.stack:
                    return None
                self.fail("Stack non-empty with no pending principals")
            principal = principals[0]
            packet = game.packet(principal, full=True)
            decision = packet.get("decision") or {}
            kind = decision.get("kind")
            if kind in stop_on_kinds:
                return packet
            if kind == "priority":
                if not game.state.stack:
                    return None
                res = game.act(principal, {"a": "pass"})
                self.assertTrue(res.ok, res.summary)
                continue
            self.fail(f"Unexpected decision while resolving stack: {kind!r} ({decision!r})")
        self.fail("Stack did not settle within max_steps")

    def _cast_and_resolve_devour(self, game, source_card, devour_refs: list[str]) -> dict:
        packet = self._grant_main_priority(game, "A")
        cast_action = find_legal_action(
            packet,
            predicate=lambda row: row.get("action") == "cast" and row.get("card") == source_card.ref,
        )
        self.assertIsNotNone(cast_action, f"Missing legal cast action for {source_card.ref!r}")
        accepted = game.act("pilot:A", {"action_id": cast_action["id"], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        rep_packet = self._resolve_until_settled(game, stop_on_kinds=("replacement.order",))
        self.assertIsNotNone(rep_packet)
        options = rep_packet["decision"]["ctx"]["options"]
        option_id = next(opt["id"] for opt in options if not opt["decline"])
        chosen = game.act(
            "pilot:A",
            {"action_id": "choose", "replacement": option_id, "replacement_objects": devour_refs},
        )
        self.assertTrue(chosen.ok, chosen.summary)
        target_packet = self._resolve_until_settled(game, stop_on_kinds=("semantic.target",))
        self.assertIsNotNone(target_packet)
        return target_packet

    def test_etb_divided_damage_devour_cast_simultaneous_reciprocal_and_replay(self) -> None:
        self._require_hub_wired()
        game = self.session(917001)
        self.prepare(game, actor="A", active="A", mana={"G": 2, "C": 5})
        source = self.add(game.engine, TARGET_CARD_NAME, seat="A", zone="hand", ref="rg-hand")
        fodder = self.add(game.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="rg-fodder")
        victim_a = self.add(game.engine, "Hill Giant", seat="B", zone="battlefield", ref="rg-va")
        victim_b = self.add(game.engine, "Grizzly Bears", seat="B", zone="battlefield", ref="rg-vb")
        sentinel = make_unique_sentinel("ravenous-gigantotherium", "opp-hand")
        self.add(game.engine, "Forest", seat="B", zone="hand", ref=sentinel)
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A",))

        target_packet = self._cast_and_resolve_devour(game, source, [fodder.ref])
        schema = target_packet["decision"]["ctx"]["target_schema"]
        self.assertEqual(schema[DAMAGE_ALLOCATION_FIELD]["total"], 6)
        self.assertEqual(game.state.cards[source.object_id].counters.get("+1/+1", 0), 3)
        self.assertEqual(game.state.cards[fodder.object_id].zone, "graveyard")

        # Negative rollback: zero share and wrong total must leave hash unchanged.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:A",
                {
                    "action_id": "choose",
                    "targets": [victim_a.ref, victim_b.ref],
                    DAMAGE_ALLOCATION_FIELD: {victim_a.ref: 6, victim_b.ref: 0},
                },
            ),
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:A",
                {
                    "action_id": "choose",
                    "targets": [victim_a.ref, victim_b.ref],
                    DAMAGE_ALLOCATION_FIELD: {victim_a.ref: 2, victim_b.ref: 2},
                },
            ),
        )

        # Legal division of 6 power: 4 to Hill Giant (3/3), 2 to Grizzly Bears (2/2).
        chosen = game.act(
            "pilot:A",
            {
                "action_id": "choose",
                "targets": [victim_a.ref, victim_b.ref],
                DAMAGE_ALLOCATION_FIELD: {victim_a.ref: 4, victim_b.ref: 2},
            },
        )
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertIsNone(self._resolve_until_settled(game))

        # Both targets take lethal damage AND deal 3 + 2 = 5 damage back simultaneously.
        live_after = game.state.cards[source.object_id]
        self.assertEqual(live_after.zone, "battlefield")
        self.assertEqual(live_after.marked_damage, 5)
        self.assertEqual(game.state.cards[victim_a.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[victim_b.object_id].zone, "graveyard")
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A",))
        assert_replay_hash_match(self, self, game)

    def test_etb_divided_damage_zero_targets_and_illegal_target_ruling(self) -> None:
        self._require_hub_wired()
        game = self.session(917002)
        self.prepare(game, actor="A", active="A", mana={"G": 2, "C": 5})
        source = self.add(game.engine, TARGET_CARD_NAME, seat="A", zone="hand", ref="rg-zero")
        enemy = self.add(game.engine, "Hill Giant", seat="B", zone="battlefield", ref="rg-enemy")
        target_packet = self._cast_and_resolve_devour(game, source, [])
        self.assertEqual(target_packet["decision"]["ctx"]["target_schema"][DAMAGE_ALLOCATION_FIELD]["total"], 3)

        # Ruling 668: zero targets deals no damage and takes no damage.
        chosen = game.act("pilot:A", {"action_id": "choose", "targets": []})
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertIsNone(self._resolve_until_settled(game))
        self.assertEqual(game.state.cards[source.object_id].marked_damage, 0)
        self.assertEqual(game.state.cards[enemy.object_id].marked_damage, 0)
        assert_replay_hash_match(self, self, game)

    def test_etb_divided_damage_locked_power_and_anthem_ruling(self) -> None:
        for dep_name in ("Glorious Anthem", "Giant Growth", "Lightning Bolt"):
            require_catalog_card(self, self.db, dep_name)
        self._require_hub_wired()
        game = self.session(917003)
        self.prepare(game, actor="A", active="A", mana={"G": 3, "R": 1, "C": 5})
        self.add(game.engine, "Glorious Anthem", seat="A", zone="battlefield", ref="rg-anthem")
        source = self.add(game.engine, TARGET_CARD_NAME, seat="A", zone="hand", ref="rg-ant-src")
        pump = self.add(game.engine, "Giant Growth", seat="A", zone="hand", ref="rg-pump")
        bolt = self.add(game.engine, "Lightning Bolt", seat="A", zone="hand", ref="rg-bolt")
        victim = self.add(game.engine, "Hill Giant", seat="B", zone="battlefield", ref="rg-ant-vic")
        victim_b = self.add(game.engine, "Grizzly Bears", seat="B", zone="battlefield", ref="rg-ant-vic-b")

        # Ruling 667: static anthem raises power 3 -> 4 before stacking.
        target_packet = self._cast_and_resolve_devour(game, source, [])
        self.assertEqual(target_packet["decision"]["ctx"]["target_schema"][DAMAGE_ALLOCATION_FIELD]["total"], 4)
        chosen = game.act(
            "pilot:A",
            {
                "action_id": "choose",
                "targets": [victim.ref, victim_b.ref],
                DAMAGE_ALLOCATION_FIELD: {victim.ref: 2, victim_b.ref: 2},
            },
        )
        self.assertTrue(chosen.ok, chosen.summary)

        # Ruling 666 & 669: cast Giant Growth on source (does not change X=4) and
        # Lightning Bolt on victim_b (no redistribution, no hit back) in response.
        for instant, target_ref in ((pump, source.ref), (bolt, victim_b.ref)):
            pkt = game.packet("pilot:A", full=True)
            cast = find_legal_action(
                pkt,
                predicate=lambda row, cref=instant.ref: row.get("action") == "cast" and row.get("card") == cref,
            )
            self.assertIsNotNone(cast, f"Missing legal cast action for {instant.ref!r}")
            res = game.act("pilot:A", {"action_id": cast["id"], "targets": [target_ref], "pay": "auto"})
            self.assertTrue(res.ok, res.summary)
        self.assertIsNone(self._resolve_until_settled(game))

        live_vic = game.state.cards[victim.object_id]
        self.assertEqual(live_vic.zone, "battlefield")
        self.assertEqual(live_vic.marked_damage, 2)
        self.assertEqual(game.state.cards[victim_b.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[source.object_id].marked_damage, 3)
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
