"""End-to-end tests for Pollen Remedy (kicked divided damage prevention).

Covers Pollen Remedy (oracle_id: ff52f955-98de-4f12-9ec7-f1d73e3edae9) via
unmodified ``packet['decision']['ctx']['legal']['actions']`` ``cast:`` actions
on ``CommanderEngine``, plus owner-level helper validation for the compiler,
capability shape, casting option binder, and stack resolution executor.

Zero mocks, zero monkeypatches, zero new capabilities. All test methods are
prefixed ``test_kicker_sac_land_prevention_``.
"""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.announced_damage import (
    ANNOUNCED_DAMAGE_CONTEXT,
    DAMAGE_ALLOCATION_FIELD,
    damage_allocation_spec,
)
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.effect_runtime.damage_life_and_turns import _apply_damage
from quorune.oracle_ir import compile_oracle_card
from quorune.rules import kicker_sac_land_prevention as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.targets import target_plan
from tests.mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    find_legal_action,
    make_unique_sentinel,
    require_catalog_card,
)

POLLEN_REMEDY_ORACLE_ID = "ff52f955-98de-4f12-9ec7-f1d73e3edae9"


def _shield_by_subject(game) -> dict[str, int]:
    return {
        s.subject.ref: s.remaining
        for s in game.state.damage_prevention_shields
        if s.mode.value == "amount" and s.remaining > 0
    }


def _find_cost_option(cast_row: dict, option_id: str) -> dict | None:
    return next(
        (opt for opt in cast_row.get("cost_options") or () if opt.get("id") == option_id),
        None,
    )


class PollenRemedyHelperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        if not cls.db_path.exists():
            cls.db_path = resolve_pinned_card_db()
        cls.db = CardDatabase(cls.db_path)
        cls.registry = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_kicker_sac_land_prevention_divided_clause_and_schema(self) -> None:
        pollen = require_catalog_card(self, self.db, "Pollen Remedy")
        self.assertEqual(pollen.oracle_id, POLLEN_REMEDY_ORACLE_ID)
        body = pollen.oracle_text.splitlines()[1]
        compiled = owner.compile_kicked_divided_prevention_clause(body)
        self.assertIsNotNone(compiled)
        assert compiled is not None
        template_id, effects, schema, mechanics = compiled
        self.assertEqual(template_id, owner.DIVIDED_PREVENTION_TEMPLATE)
        self.assertEqual(schema, owner.divided_prevention_target_schema(6))
        self.assertEqual(damage_allocation_spec(schema).total, 6)
        plan = target_plan(schema)
        self.assertEqual(len(plan.groups), 1)
        self.assertEqual((plan.groups[0].min_targets, plan.groups[0].max_targets), (0, 6))
        self.assertTrue(plan.groups[0].distinct)

        deps = owner.kicked_divided_prevention_node_capabilities(
            effects=effects,
            target_schema=schema,
            mechanic_ids=mechanics,
        )
        self.assertEqual(deps, owner.DIVIDED_PREVENTION_DEPENDENCIES)
        closure = self.registry.closure(deps, profile="commander_review")
        self.assertTrue(closure.trusted, closure.blockers)

        program = SimpleNamespace(effects=effects, target_schema=schema)
        normal = owner.bind_kicked_divided_prevention_option(
            program, {"id": "normal", "kind": "normal"}
        )
        kicked = owner.bind_kicked_divided_prevention_option(
            program, {"id": "kicked", "kind": "kicker"}
        )
        self.assertEqual(normal["target_schema"][DAMAGE_ALLOCATION_FIELD]["total"], 3)
        self.assertEqual(kicked["target_schema"][DAMAGE_ALLOCATION_FIELD]["total"], 6)
        with self.assertRaises(ValueError):
            owner.bind_kicked_divided_prevention_option(
                program,
                {
                    "id": "normal",
                    "kind": "normal",
                    "target_schema": owner.divided_prevention_target_schema(6),
                },
            )


class PollenRemedyEngineE2ETests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        if not cls.db_path.exists():
            cls.db_path = resolve_pinned_card_db()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Pollen Remedy E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 20),
                DeckEntry("Forest", 10),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _start(self, seed: int, *, mana: dict[str, int], prepare: bool = True):
        game = self.session(seed)
        engine = game.engine
        sentinel = make_unique_sentinel("pollen-remedy-e2e", "hand-d")
        self.add(engine, "Sol Ring", seat="D", zone="hand", ref=sentinel)
        if prepare:
            self.checkpoint(game)
            self.prepare(game, actor="A", active="A", mana=mana)
            packet = game.packet("pilot:A", full=True)
            self.assertIn("actions", (packet.get("decision") or {}).get("ctx", {}).get("legal", {}))
        return game, engine, sentinel

    def test_kicker_sac_land_prevention_pollen_remedy_execute_helper_with_fizzle(self) -> None:
        pollen = require_catalog_card(self, self.db, "Pollen Remedy")
        compiled = owner.compile_kicked_divided_prevention_clause(pollen.oracle_text.splitlines()[1])
        assert compiled is not None
        _, effects, _, _ = compiled
        game, engine, sentinel = self._start(84201001, mana={"W": 1})
        c1 = self.add(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="pr-exec-c1")
        src = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="pr-exec-src")

        # Partial fizzle keeps original surviving share (CR 608.2b).
        item = SimpleNamespace(
            ref="pr-stack-1",
            controller="A",
            targets=("A", None),
            context={
                "targets_revalidated": True,
                "kicked": True,
                ANNOUNCED_DAMAGE_CONTEXT: {"schema_version": 1, "shares": [4, 2]},
            },
        )
        owner.execute_kicked_divided_prevention(engine, item, effects[0])
        self.assertEqual(_shield_by_subject(game), {"A": 4})

        # Zero-target cast creates zero shields cleanly (CR 115.6).
        zero_item = SimpleNamespace(
            ref="pr-stack-zero",
            controller="A",
            targets=(),
            context={
                "targets_revalidated": True,
                "kicked": False,
                ANNOUNCED_DAMAGE_CONTEXT: {"schema_version": 1, "shares": []},
            },
        )
        owner.execute_kicked_divided_prevention(engine, zero_item, effects[0])
        self.assertEqual(_shield_by_subject(game), {"A": 4})

        life_before = game.state.players["A"].life
        _apply_damage(
            engine,
            {"op": "damage", "source": src.ref, "target": "A", "amount": 5},
            actor="B",
            operation="damage",
            reason="pr-exec-check",
        )
        self.assertEqual(game.state.players["A"].life, life_before - 1)
        self.assertEqual(c1.zone, "battlefield")
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))
        assert_replay_hash_match(self, self, game)

    def test_kicker_sac_land_prevention_pollen_remedy_e2e_legal_actions_cast(self) -> None:
        pollen = require_catalog_card(self, self.db, "Pollen Remedy")
        ir = compile_oracle_card(
            pollen,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact", ir.material_residuals)
        self.assertEqual(ir.material_residuals, ())

        for kicked, seed, alloc_ok, alloc_bad in (
            (False, 84202001, None, None),
            (True, 84202002, None, None),
        ):
            game, engine, sentinel = self._start(seed, mana={"W": 1}, prepare=False)
            spell = self.add(engine, "Pollen Remedy", seat="A", zone="hand", ref=f"pr-e2e-{kicked}")
            land = self.add(engine, "Plains", seat="A", zone="battlefield", ref=f"pr-land-{kicked}")
            opp_land = self.add(engine, "Plains", seat="B", zone="battlefield", ref=f"pr-opp-land-{kicked}")
            cre = self.add(engine, "Grizzly Bears", seat="A", zone="battlefield", ref=f"pr-cre-{kicked}")
            src = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref=f"pr-src-{kicked}")
            self.prepare(game, actor="A", active="A", mana={"W": 1})
            self.checkpoint(game)
            packet = game.packet("pilot:A", full=True)
            cast_row = find_legal_action(packet, action_id=f"cast:{spell.ref}")
            self.assertIsNotNone(cast_row, f"Pollen Remedy not in legal.actions (kicked={kicked})")
            assert cast_row is not None
            normal_opt = _find_cost_option(cast_row, "normal")
            kicked_opt = _find_cost_option(cast_row, "kicked")
            self.assertIsNotNone(normal_opt)
            self.assertIsNotNone(kicked_opt)
            assert normal_opt is not None and kicked_opt is not None
            self.assertEqual(normal_opt["target_schema"][DAMAGE_ALLOCATION_FIELD]["total"], 3)
            self.assertEqual(kicked_opt["target_schema"][DAMAGE_ALLOCATION_FIELD]["total"], 6)
            assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))

            alloc_ok = {"A": 4, cre.ref: 2} if kicked else {"A": 2, cre.ref: 1}
            alloc_bad = {"A": 2, cre.ref: 1} if kicked else {"A": 4, cre.ref: 2}
            base_cmd = {
                "action_id": cast_row["id"],
                "targets": ["A", cre.ref],
                "pay": "auto",
                **({"cost_option": "kicked", "sacrifice_cards": [land.ref]} if kicked else {}),
            }

            # Reject illegal allocations, missing/opponent land sacrifice, wrong actor.
            assert_rollback_unchanged(
                self, game, lambda c=base_cmd, a=alloc_ok: game.act("pilot:D", {**c, DAMAGE_ALLOCATION_FIELD: a})
            )
            assert_rollback_unchanged(
                self, game, lambda c=base_cmd, a=alloc_bad: game.act("pilot:A", {**c, DAMAGE_ALLOCATION_FIELD: a})
            )
            assert_rollback_unchanged(
                self, game, lambda c=base_cmd: game.act("pilot:A", {**c, DAMAGE_ALLOCATION_FIELD: {"A": 0, cre.ref: 3}})
            )
            if kicked:
                assert_rollback_unchanged(
                    self,
                    game,
                    lambda c=base_cmd, ol=opp_land.ref, a=alloc_ok: game.act(
                        "pilot:A", {**c, "sacrifice_cards": [ol], DAMAGE_ALLOCATION_FIELD: a}
                    ),
                )

            accepted = game.act("pilot:A", {**base_cmd, "choices": {DAMAGE_ALLOCATION_FIELD: alloc_ok}})
            self.assertTrue(accepted.ok, accepted.summary)
            self.assertEqual(
                game.state.cards[land.object_id].zone,
                "graveyard" if kicked else "battlefield",
            )
            expected_shares = [4, 2] if kicked else [2, 1]
            self.assertEqual(
                game.state.stack[-1].context[ANNOUNCED_DAMAGE_CONTEXT],
                {"schema_version": 1, "shares": expected_shares},
            )
            self.assertEqual(
                game.packet("pilot:B", full=True)["state"]["stack"][0]["damage_shares"],
                expected_shares,
            )
            reloaded = self.replay(game, load=True)
            self.assertEqual(
                reloaded.state.cards[land.object_id].zone,
                "graveyard" if kicked else "battlefield",
            )
            assert_replay_hash_match(self, self, game)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(_shield_by_subject(game), alloc_ok)

            life_before = game.state.players["A"].life
            hit = 5 if kicked else 3
            _apply_damage(
                engine,
                {"op": "damage", "source": src.ref, "target": "A", "amount": hit},
                actor="B",
                operation="damage",
                reason=f"pr-e2e-hit-{kicked}",
            )
            self.assertEqual(game.state.players["A"].life, life_before - 1)
            self.assertEqual(_shield_by_subject(game), {cre.ref: 2 if kicked else 1})
            assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))
            assert_replay_hash_match(self, self, game)

    def test_kicker_sac_land_prevention_pollen_remedy_zero_targets_e2e(self) -> None:
        game, engine, sentinel = self._start(84202003, mana={"W": 1})
        spell = self.add(engine, "Pollen Remedy", seat="A", zone="hand", ref="pr-zero-e2e")
        self.prepare(game, actor="A", active="A", mana={"W": 1})
        packet = game.packet("pilot:A", full=True)
        cast_row = find_legal_action(packet, action_id=f"cast:{spell.ref}")
        self.assertIsNotNone(cast_row)
        assert cast_row is not None
        accepted = game.act("pilot:A", {"action_id": cast_row["id"], "targets": [], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(_shield_by_subject(game), {})
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
