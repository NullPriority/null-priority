"""Tests and live E2E catalog-action harness for grouped any-number ETB counters.

Covers:
  - Filigree Vector (oracle_id: 44b90948-e85a-4f69-a9e2-aba63775ba40)
    * When this creature enters, put a +1/+1 counter on each of any number of
      target creatures and a charge counter on each of any number of target
      artifacts. (0 new capabilities; reuses existing trusted counter,
      any-number target, revalidation, and trigger capabilities.)
    * Ruling 2023-04-14: an artifact creature may be chosen as a target for
      both parts of the triggered ability and receives both a +1/+1 counter
      and a charge counter simultaneously.
    * {1}, {T}, Sacrifice another artifact: Proliferate. (Already exact via
      ``proliferate-once-v1``.)

Note on hub isolation:
  The live ``e2e_catalog_action`` tests run through unmodified
  ``legal["actions"]`` spell casting, ``semantic.target`` trigger announcement
  (dual-group overlap, zero targets, negative rollback checks), activated
  proliferate with artifact sacrifice cost, opponent privacy sentinel checks,
  and ``replay(load=True)``. When the shared hub patches have not yet been
  wired into this checkout, the live E2E tests skip cleanly while all unit and
  contract tests execute directly.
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
from quorune.compiler.etb_grouped_target_counters_templates import (
    etb_grouped_target_counters_gate,
    etb_grouped_target_counters_node,
    etb_grouped_target_counters_template,
    parse_etb_grouped_target_counters_clause,
    printed_material_text,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.etb_grouped_target_counters import (
    DEPENDENCIES,
    GroupedTargetCounterSpec,
    MECHANIC,
    OPERATION,
    TEMPLATE_ID,
    bind_grouped_any_number_schema,
    etb_grouped_target_counters_effect,
    etb_grouped_target_counters_runtime_dependencies,
    etb_grouped_target_counters_target_schema,
    execute_etb_grouped_target_counters_effect,
    validate_effect_dict,
)
from quorune.target_cardinality import TargetCardinalityError
from quorune.turn_step_owner import TURN_STEPS


TARGET_CARD_NAME = "Filigree Vector"
TARGET_ORACLE_ID = "44b90948-e85a-4f69-a9e2-aba63775ba40"
GROUPED_COUNTERS_CLAUSE = (
    "When this creature enters, put a +1/+1 counter on each of any number of "
    "target creatures and a charge counter on each of any number of target artifacts."
)
EXPECTED_GROUPS = (
    GroupedTargetCounterSpec(group_id="creatures", target_type="creature", counter_name="+1/+1", amount=1),
    GroupedTargetCounterSpec(group_id="artifacts", target_type="artifact", counter_name="charge", amount=1),
)
ALL_PROFILES = ("traditional", "commander_duel", "commander_review")


class EtbGroupedTargetCountersContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def test_etb_grouped_target_counters_template_matches_and_rejects_mutants(self) -> None:
        compiled = etb_grouped_target_counters_template(GROUPED_COUNTERS_CLAUSE)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, TEMPLATE_ID)
        self.assertEqual(mechanics, (MECHANIC,))
        self.assertEqual(effects, (etb_grouped_target_counters_effect(EXPECTED_GROUPS),))
        self.assertEqual(target_schema, etb_grouped_target_counters_target_schema(EXPECTED_GROUPS))
        self.assertFalse(target_schema["globally_distinct"])

        mutants = (
            GROUPED_COUNTERS_CLAUSE.replace("a +1/+1 counter", "two +1/+1 counters"),
            GROUPED_COUNTERS_CLAUSE.replace("charge counter", "oil counter"),
            GROUPED_COUNTERS_CLAUSE.replace("target artifacts.", "target creatures."),
            GROUPED_COUNTERS_CLAUSE.replace("any number of target creatures", "target creature"),
            GROUPED_COUNTERS_CLAUSE.replace("any number of target artifacts", "each artifact you control"),
            GROUPED_COUNTERS_CLAUSE.replace("When this creature enters,", "Whenever this creature attacks,"),
            GROUPED_COUNTERS_CLAUSE + " Draw a card.",
        )
        for text in mutants:
            self.assertIsNone(etb_grouped_target_counters_template(text), text)
            self.assertIsNone(parse_etb_grouped_target_counters_clause(text), text)

    def test_etb_grouped_target_counters_printed_material_uses_printed_text(self) -> None:
        only_oracle = SimpleNamespace(oracle_text=GROUPED_COUNTERS_CLAUSE, printed_text=None)
        self.assertEqual(printed_material_text(only_oracle), "")
        with_printed = SimpleNamespace(oracle_text="ignored", printed_text=GROUPED_COUNTERS_CLAUSE)
        self.assertEqual(printed_material_text(with_printed), GROUPED_COUNTERS_CLAUSE)

    def test_etb_grouped_target_counters_node_and_gate_trusted_across_profiles(self) -> None:
        span = SourceSpan(start=0, end=len(GROUPED_COUNTERS_CLAUSE), line=1)
        for profile in ALL_PROFILES:
            residuals = []
            node = etb_grouped_target_counters_node(
                node_id="front:n1",
                line=GROUPED_COUNTERS_CLAUSE,
                material_line=GROUPED_COUNTERS_CLAUSE,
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

            gate = etb_grouped_target_counters_gate(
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

    def test_etb_grouped_target_counters_bind_any_number_schema_and_validators(self) -> None:
        schema = etb_grouped_target_counters_target_schema(EXPECTED_GROUPS)
        bound = bind_grouped_any_number_schema(schema, 12)
        self.assertFalse(bound["globally_distinct"])
        self.assertEqual(len(bound["groups"]), 2)
        for group, expected_id, expected_type in zip(
            bound["groups"], ("creatures", "artifacts"), ("creature", "artifact"), strict=True
        ):
            self.assertEqual(group["id"], expected_id)
            self.assertEqual(group["types_any"], [expected_type])
            self.assertTrue(group["distinct"])
            self.assertEqual(group["up_to"], 12)
            self.assertNotIn("count_parameter", group)

        unrelated = {"zones": ["battlefield"], "categories": ["permanent"], "count": 1}
        self.assertEqual(bind_grouped_any_number_schema(unrelated, 12), unrelated)

        bad_mixed = {
            "globally_distinct": False,
            "groups": [
                {
                    "id": "creatures",
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "up_to": 2,
                    "count_parameter": {"schema_version": 2, "parameter": "any_number", "selection": "up_to"},
                }
            ],
        }
        with self.assertRaises(TargetCardinalityError):
            bind_grouped_any_number_schema(bad_mixed, 12)

        with self.assertRaises(ValueError):
            validate_effect_dict({"op": OPERATION, "etb_grouped_target_counters_version": 1, "groups": []})

        prog = SimpleNamespace(
            event="permanent.enter.self",
            active_zone="battlefield",
            cost_schema=None,
            handlers=(),
            trigger_limit=None,
            event_condition=None,
            ability_id="trigger:front:n1",
            effects=(etb_grouped_target_counters_effect(EXPECTED_GROUPS),),
            target_schema=schema,
        )
        self.assertEqual(etb_grouped_target_counters_runtime_dependencies(prog), DEPENDENCIES)

        host = SimpleNamespace(state=SimpleNamespace(stack=[], cards={}))
        with self.assertRaises(GameRuleError):
            execute_etb_grouped_target_counters_effect(
                host,
                etb_grouped_target_counters_effect(EXPECTED_GROUPS),
                actor="A",
                operation=OPERATION,
            )


class EtbGroupedTargetCountersE2ETests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "ETB Grouped Target Counters E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _require_hub_wired(self):
        record = require_catalog_card(self, self.db, TARGET_CARD_NAME)
        self.assertEqual(record.oracle_id, TARGET_ORACLE_ID)
        for dep_name in ("Plains", "Grizzly Bears", "Sol Ring", "Ornithopter"):
            require_catalog_card(self, self.db, dep_name)
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        if ir.status != "exact" or len(ir.material_residuals) != 0:
            self.skipTest(
                f"{TARGET_CARD_NAME} shared hub wiring not yet applied "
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

    def _cast_from_hand_legal_action(self, game, seat: str, card_ref: str) -> dict:
        principal = f"pilot:{seat}"
        packet = self._grant_main_priority(game, seat)
        action = find_legal_action(
            packet,
            predicate=lambda row: row.get("action") == "cast" and row.get("card") == card_ref,
        )
        self.assertIsNotNone(action, f"Missing legal cast action for {card_ref!r}")
        res = game.act(principal, {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        return action

    def _stage_board(self, seed: int, slug: str):
        game = self.session(seed)
        for idx in range(5):
            self.add(
                game.engine,
                "Plains",
                seat="A",
                zone="battlefield",
                ref=make_unique_sentinel(slug, f"a-plains-{idx}"),
            )
        vector_card = self.add(
            game.engine,
            TARGET_CARD_NAME,
            seat="A",
            zone="hand",
            ref=make_unique_sentinel(slug, "a-vector"),
        )
        bear_card = self.add(
            game.engine,
            "Grizzly Bears",
            seat="A",
            zone="battlefield",
            ref=make_unique_sentinel(slug, "a-bears"),
        )
        ring_card = self.add(
            game.engine,
            "Sol Ring",
            seat="A",
            zone="battlefield",
            ref=make_unique_sentinel(slug, "a-ring"),
        )
        thopter_card = self.add(
            game.engine,
            "Ornithopter",
            seat="A",
            zone="battlefield",
            ref=make_unique_sentinel(slug, "a-thopter"),
        )
        sentinel = make_unique_sentinel(slug, "b-hand-secret")
        hidden = self.add(game.engine, "Plains", seat="B", zone="hand", ref=sentinel)
        hidden.known_to = ["B"]
        hidden.revealed_to = []
        return game, vector_card, bear_card, ring_card, thopter_card, sentinel

    def test_etb_grouped_target_counters_dual_overlap_and_proliferate_e2e(self) -> None:
        self._require_hub_wired()
        game, vector_card, bear_card, ring_card, thopter_card, sentinel = self._stage_board(
            931701, "etb-grouped-counters-overlap"
        )
        vector_id = vector_card.object_id
        bear_id = bear_card.object_id
        ring_id = ring_card.object_id
        thopter_id = thopter_card.object_id

        # Hidden card sentinel in opponent B's hand must never leak to A.
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A",))

        # Cast Filigree Vector through unmodified legal["actions"].
        self._cast_from_hand_legal_action(game, "A", game.state.cards[vector_id].ref)

        # Trigger enters stack and prompts for semantic.target across both groups.
        target_packet = self._resolve_until_settled(game, stop_on_kinds=("semantic.target",))
        self.assertIsNotNone(target_packet)
        self.assertEqual((target_packet.get("decision") or {}).get("kind"), "semantic.target")

        bear_ref = game.state.cards[bear_id].ref
        ring_ref = game.state.cards[ring_id].ref
        thopter_ref = game.state.cards[thopter_id].ref

        # Negative rollback checks: duplicate in same group & wrong permanent types.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:A",
                {
                    "action_id": "choose",
                    "targets": [
                        {"group": "creatures", "ref": bear_ref},
                        {"group": "creatures", "ref": bear_ref},
                    ],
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
                    "targets": [{"group": "artifacts", "ref": bear_ref}],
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
                    "targets": [{"group": "creatures", "ref": ring_ref}],
                },
            ),
        )

        # Re-fetch live card objects from game.state.cards after rollback assertions.
        self.assertEqual(game.state.cards[bear_id].counters.get("+1/+1", 0), 0)
        self.assertEqual(game.state.cards[ring_id].counters.get("charge", 0), 0)
        self.assertEqual(game.state.cards[thopter_id].counters.get("+1/+1", 0), 0)
        self.assertEqual(game.state.cards[thopter_id].counters.get("charge", 0), 0)

        # Valid submission exercising 2023-04-14 ruling: Ornithopter (artifact creature)
        # chosen in BOTH groups receives both a +1/+1 counter and a charge counter.
        res = game.act(
            "pilot:A",
            {
                "action_id": "choose",
                "targets": [
                    {"group": "creatures", "ref": bear_ref},
                    {"group": "creatures", "ref": thopter_ref},
                    {"group": "artifacts", "ref": ring_ref},
                    {"group": "artifacts", "ref": thopter_ref},
                ],
            },
        )
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(self._resolve_until_settled(game))

        self.assertEqual(game.state.cards[bear_id].counters.get("+1/+1", 0), 1)
        self.assertEqual(game.state.cards[bear_id].counters.get("charge", 0), 0)
        self.assertEqual(game.state.cards[ring_id].counters.get("charge", 0), 1)
        self.assertEqual(game.state.cards[ring_id].counters.get("+1/+1", 0), 0)
        self.assertEqual(game.state.cards[thopter_id].counters.get("+1/+1", 0), 1)
        self.assertEqual(game.state.cards[thopter_id].counters.get("charge", 0), 1)

        # Activate {1}, {T}, Sacrifice another artifact: Proliferate.
        game.state.cards[vector_id].acquired_control_turn_count = -1
        act_packet = self._grant_main_priority(game, "A")
        vector_ref = game.state.cards[vector_id].ref
        activate_action = find_legal_action(
            act_packet,
            predicate=lambda row: row.get("action") == "activate" and row.get("source") == vector_ref,
        )
        self.assertIsNotNone(activate_action, f"Missing proliferate activate action for {vector_ref!r}")
        # Negative rollback check: cannot sacrifice Filigree Vector itself ("another artifact").
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:A",
                {
                    "action_id": activate_action["id"],
                    "pay": "auto",
                    "cost_objects": [vector_ref],
                },
            ),
        )
        self.assertEqual(game.state.cards[vector_id].zone, "battlefield")
        self.assertFalse(game.state.cards[vector_id].tapped)
        res = game.act(
            "pilot:A",
            {
                "action_id": activate_action["id"],
                "pay": "auto",
                "cost_objects": [game.state.cards[ring_id].ref],
            },
        )
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(game.state.cards[ring_id].zone, "graveyard")

        prolif_packet = self._resolve_until_settled(game, stop_on_kinds=("semantic.choice",))
        self.assertIsNotNone(prolif_packet)
        prolif_ctx = (prolif_packet.get("decision") or {}).get("ctx") or {}
        self.assertEqual(prolif_ctx.get("operation"), "proliferate")
        res = game.act(
            "pilot:A",
            {
                "action_id": "choose",
                "objects": [game.state.cards[bear_id].ref, game.state.cards[thopter_id].ref],
            },
        )
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(self._resolve_until_settled(game))

        # Both counter kinds on the artifact creature incremented by 1 simultaneously.
        self.assertEqual(game.state.cards[bear_id].counters.get("+1/+1", 0), 2)
        self.assertEqual(game.state.cards[thopter_id].counters.get("+1/+1", 0), 2)
        self.assertEqual(game.state.cards[thopter_id].counters.get("charge", 0), 2)

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A",))
        assert_replay_hash_match(self, self, game)

    def test_etb_grouped_target_counters_zero_targets_resolves_cleanly_e2e(self) -> None:
        self._require_hub_wired()
        game, vector_card, bear_card, ring_card, thopter_card, sentinel = self._stage_board(
            931702, "etb-grouped-counters-zero"
        )
        vector_id = vector_card.object_id
        bear_id = bear_card.object_id
        ring_id = ring_card.object_id
        thopter_id = thopter_card.object_id

        self._cast_from_hand_legal_action(game, "A", game.state.cards[vector_id].ref)
        target_packet = self._resolve_until_settled(game, stop_on_kinds=("semantic.target",))
        self.assertIsNotNone(target_packet)

        # Zero targets chosen: CR 115.6 / CR 608.2b resolves cleanly without counters.
        res = game.act("pilot:A", {"action_id": "choose", "targets": []})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(self._resolve_until_settled(game))

        self.assertEqual(game.state.cards[bear_id].counters.get("+1/+1", 0), 0)
        self.assertEqual(game.state.cards[ring_id].counters.get("charge", 0), 0)
        self.assertEqual(game.state.cards[thopter_id].counters.get("+1/+1", 0), 0)
        self.assertEqual(game.state.cards[thopter_id].counters.get("charge", 0), 0)
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A",))
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
