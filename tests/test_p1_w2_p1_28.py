"""P1-28 audit & E2E verification: Lattice Library (#7), Szadek (#56), and already-closed candidates."""

from __future__ import annotations

import os
from pathlib import Path
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.damage import (
    commit_prepared_damage_batch,
    prepare_damage_batch,
    recipient_snapshot,
    source_snapshot,
)
from quorune.damage_prevention_aftermath import prevention_aftermath_requests
from quorune.damage_values import DamageProposal
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement import ReplaceableEvent, ReplacementClass, ReplacementEffect
from quorune.replacement.applicability import replacement_choice
from quorune.replacement.application import apply_replacement
from quorune.replacement.operations import (
    COMBAT_DAMAGE_COUNTERS_MILL_APPLIED,
    ReplaceCombatDamageWithCountersMill,
    ReplacementOperationError,
    operation_from_dict,
    operation_to_dict,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.combat_damage_counters_mill import (
    COMBAT_DAMAGE_COUNTERS_MILL_HANDLER,
    CombatDamageCountersMillHandler,
    CombatDamageCountersMillPlan,
    combat_damage_counters_mill_descriptor,
    plan_combat_damage_counters_mill,
)
from quorune.rules.x_cost_spell_history import x_cost_spells_cast_this_turn
from quorune.semantic_runtime.damage_replacements import DamageReplacementSourceContext
from quorune.semantics import SemanticRegistry
from quorune.turn_step_owner import TURN_STEPS


PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)


class P1Wave28AuditAndE2ETests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pinned_db = CardDatabase(PINNED_DB)
        cls.db = cls.pinned_db
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "P1-28",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 59),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.pinned_db.close()

    def _add_card(self, engine, record, *, seat: str = "A", zone: str = "hand", ref: str) -> CardInstance:
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats) if zone == "battlefield" else [seat],
            revealed_to=list(engine.seats) if zone == "battlefield" else [seat],
        )
        engine.state.cards[card.object_id] = card
        if zone in engine.state.players[seat].zones:
            engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def _cast_spell(self, game, ref: str, *, x: int | None = None, seat: str = "A"):
        pkt = game.packet(f"pilot:{seat}", full=True)
        act = next(
            a for a in pkt["decision"]["ctx"]["legal"]["actions"]
            if a.get("id") == f"cast:{ref}"
        )
        payload = {
            "action_id": f"cast:{ref}",
            "cost_option": act["cost_options"][0]["id"],
            "pay": "auto",
        }
        if x is not None:
            payload["x"] = x
        res = game.act(f"pilot:{seat}", payload)
        self.assertTrue(res.ok, res.summary)
        return res

    def _fractal_sizes(self, state) -> list[int]:
        return sorted(
            card.counters.get("+1/+1", 0)
            for card in state.cards.values()
            if card.is_token and card.zone == "battlefield" and card.printed_name == "Fractal Token"
        )

    def test_p1_28_lattice_library_e2e_across_turns_and_replay(self) -> None:
        rec_ll = self.pinned_db.lookup("Lattice Library", fuzzy=False)
        rec_fs = self.pinned_db.lookup("Fractal Summoning", fuzzy=False)
        rec_div = self.pinned_db.lookup("Divination", fuzzy=False)

        game = self.session(20262801)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            register_generated_programs(
                self.pinned_db,
                engine.semantics,
                (rec_ll, rec_fs, rec_div),
                capability_registry=self.registry,
                capability_profile="commander_review",
                promote_exact_runtime_handlers=True,
                promote_exact_trigger_programs=True,
                promote_exact_effect_programs=True,
                promote_exact_capability_declarations=True,
            )
            ll = self._add_card(engine, rec_ll, ref="LL")
            fs_same = self._add_card(engine, rec_fs, ref="FS-SAME")
            div = self._add_card(engine, rec_div, ref="DIV")
            fs_first = self._add_card(engine, rec_fs, ref="FS-FIRST")
            fs_second = self._add_card(engine, rec_fs, ref="FS-SECOND")

            self.prepare(game, mana={"G": 20, "U": 20})
            self.checkpoint(game)

            # Turn 1: Cast Lattice Library for X=3 -> enters with 3 study counters,
            # ETB creates a 0/0 Fractal Token with 3 +1/+1 counters.
            self._cast_spell(game, ll.ref, x=3)
            while game.state.stack:
                self.assertIsNone(self.resolve(game))
            self.assertEqual("battlefield", ll.zone)
            self.assertEqual(3, ll.counters.get("study", 0))
            self.assertEqual(1, x_cost_spells_cast_this_turn(game.state, "A"))
            self.assertEqual([3], self._fractal_sizes(game.state))

            # Same turn: Lattice Library itself was the 1st {X} spell, so FS-SAME is ordinal 2
            # and must NOT trigger Lattice Library (only FS-SAME's own 2/2 Fractal enters).
            self._cast_spell(game, fs_same.ref, x=2)
            while game.state.stack:
                self.assertIsNone(self.resolve(game))
            self.assertEqual(2, x_cost_spells_cast_this_turn(game.state, "A"))
            self.assertEqual([2, 3], self._fractal_sizes(game.state))

            # Advance to a new turn for seat A with fresh mana.
            game.state.turn_sequence += 1
            engine.state.players["A"].mana_pool.update({"G": 20, "U": 20})
            self.assertEqual(0, x_cost_spells_cast_this_turn(game.state, "A"))

            # Non-{X} spell does NOT trigger Lattice Library and does NOT consume the first-{X} slot.
            self._cast_spell(game, div.ref)
            while game.state.stack:
                self.assertIsNone(self.resolve(game))
            self.assertEqual(0, x_cost_spells_cast_this_turn(game.state, "A"))
            self.assertEqual([2, 3], self._fractal_sizes(game.state))

            # First {X} spell on the new turn (FS-FIRST, X=1) DOES trigger Lattice Library.
            # Bump study counters to 4 before resolution to prove CR 608.2h resolution-time read.
            self._cast_spell(game, fs_first.ref, x=1)
            ll.counters["study"] = 4
            while game.state.stack:
                self.assertIsNone(self.resolve(game))
            self.assertEqual(1, x_cost_spells_cast_this_turn(game.state, "A"))
            self.assertEqual([1, 2, 3, 4], self._fractal_sizes(game.state))

            # Second {X} spell on the same new turn (FS-SECOND, X=5) does NOT trigger Lattice Library.
            self._cast_spell(game, fs_second.ref, x=5)
            while game.state.stack:
                self.assertIsNone(self.resolve(game))
            self.assertEqual(2, x_cost_spells_cast_this_turn(game.state, "A"))
            self.assertEqual([1, 2, 3, 4, 5], self._fractal_sizes(game.state))

            self.checkpoint(game)
            self.assertEqual(
                authoritative_state_hash(engine.state),
                authoritative_state_hash(self.replay(game, load=True).state),
            )
        finally:
            engine.card_db = orig_db

    def _register_pinned(self, engine, *names: str):
        records = tuple(self.pinned_db.lookup(name, fuzzy=False) for name in names)
        register_generated_programs(
            self.pinned_db,
            engine.semantics,
            records,
            capability_registry=self.registry,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        return records

    def _run_combat(self, game, engine, attackers: dict[str, str], *, blockers: dict[str, str] | None = None):
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.active_player = "A"
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.phase_index = TURN_STEPS.index(("combat", "declare_attackers"))
        for ref in attackers:
            card = next(c for c in engine.state.cards.values() if c.ref == ref)
            card.acquired_control_turn_count = -1
            card.tapped = False
        engine._enter_step(phase="combat", step="declare_attackers", active="A")
        self.checkpoint(game)
        self.until(
            game,
            lambda s: s.state.pending_decision is not None and s.state.pending_decision.kind == "combat.attackers",
        )
        res = game.act("pilot:A", {"action_id": "attack", "attackers": dict(attackers)})
        self.assertTrue(res.ok, res.summary)

        def _done(s):
            return s.state.phase == "combat" and s.state.step == "end_of_combat"

        blockers_sent = False
        for _ in range(40):
            if _done(game) or (game.state.phase != "combat"):
                break
            pending = game.state.pending_decision
            if pending is None:
                self.advance(game)
                continue
            if pending.kind == "combat.blockers" and not blockers_sent:
                blockers_sent = True
                actor = pending.actors[0]
                act = game.act(
                    f"pilot:{actor}",
                    {"action_id": "block", "blocks": dict(blockers or {})},
                )
                self.assertTrue(act.ok, act.summary)
                continue
            if pending.kind == "priority":
                actor = pending.actors[0]
                act = game.act(f"pilot:{actor}", {"action_id": "pass"})
                self.assertTrue(act.ok, act.summary)
                continue
            if pending.kind == "combat.order_blockers":
                break
            self.advance(game)

    def _lib_gy(self, state, seat: str) -> tuple[int, int]:
        lib = sum(1 for c in state.cards.values() if c.owner == seat and c.zone == "library")
        gy = sum(1 for c in state.cards.values() if c.owner == seat and c.zone == "graveyard")
        return lib, gy

    def test_p1_28_szadek_operation_lowering_and_validation(self) -> None:
        record = self.pinned_db.lookup("Szadek, Lord of Secrets", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual(
            CombatDamageCountersMillPlan("sz", "B", 5, 5, 5),
            plan_combat_damage_counters_mill(
                source_ref="sz", damaged_player="B", damage_amount=5, is_combat=True, target_kind="player",
            ),
        )
        handler = CombatDamageCountersMillHandler()
        effects = handler.lower(
            combat_damage_counters_mill_descriptor(),
            DamageReplacementSourceContext(source_ref="SZ", source_controller="A", component_id="cmp:0"),
        )
        self.assertEqual(1, len(effects))
        effect = effects[0]
        self.assertEqual(f"{COMBAT_DAMAGE_COUNTERS_MILL_HANDLER}:SZ:cmp:0", effect.effect_id)
        self.assertEqual("SZ", effect.source_id)
        self.assertEqual("damage", effect.event_kind)
        self.assertEqual(ReplacementClass.OTHER, effect.replacement_class)
        self.assertFalse(effect.optional)
        self.assertEqual((ReplaceCombatDamageWithCountersMill(source_ref="SZ"),), effect.operations)

        # Round-trip operation serialization and reject malformed payloads.
        wire = operation_to_dict(effect.operations[0])
        self.assertEqual({"op": "replace_combat_damage_with_counters_mill", "source_ref": "SZ"}, wire)
        self.assertEqual(effect.operations[0], operation_from_dict(wire))
        self.assertEqual(effect, ReplacementEffect.from_dict(effect.to_dict()))
        for bad in ("", " SZ", "SZ "):
            with self.assertRaises(ReplacementOperationError):
                ReplaceCombatDamageWithCountersMill(source_ref=bad)
        with self.assertRaises(ReplacementOperationError):
            ReplaceCombatDamageWithCountersMill(source_ref="SZ", schema_version=2)
        with self.assertRaises(ReplacementOperationError):
            operation_from_dict({**wire, "extra": 1})

        # Direct application rejects non-combat, non-player, wrong-source, and zero-damage events.
        good_event = ReplaceableEvent(
            event_id="e:1",
            kind="damage",
            affected_player="B",
            payload={
                "source": "SZ",
                "source_controller": "A",
                "target": "B",
                "target_kind": "player",
                "combat": True,
                "amount": 5,
                "prevented": 0,
                "unpreventable": True,
            },
        )
        choice = replacement_choice(good_event, (effect,))
        self.assertIsNotNone(choice)
        replaced = apply_replacement(choice, (effect,), effect.effect_id)
        # Non-prevention replacement (CR 614.1a / 615.12): applies even when unpreventable!
        self.assertEqual(0, replaced.payload["amount"])
        self.assertEqual(0, replaced.payload["prevented"])
        self.assertNotIn("prevention_applied", replaced.payload)
        self.assertEqual({effect.effect_id: 5}, replaced.payload[COMBAT_DAMAGE_COUNTERS_MILL_APPLIED])
        self.assertEqual(replaced, ReplaceableEvent.from_dict(replaced.to_dict()))

        for bad_patch in (
            {"combat": False},
            {"target_kind": "permanent"},
            {"source": "OTHER"},
            {"amount": 0},
        ):
            bad_event = ReplaceableEvent(
                event_id="e:bad",
                kind="damage",
                affected_player="B",
                payload={**good_event.payload, **bad_patch},
            )
            self.assertIsNone(replacement_choice(bad_event, (effect,)))

    def test_p1_28_szadek_live_combat_counters_mill_scopes_and_replay(self) -> None:
        game = self.session(20262802)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            game.state.config.semantic_policy = "trusted_only"
            rec_sz, rec_bears, _rec_serra = self._register_pinned(
                engine, "Szadek, Lord of Secrets", "Grizzly Bears", "Serra Angel",
            )
            szadek = self._add_card(engine, rec_sz, zone="battlefield", ref="SZ")
            bears = self._add_card(engine, rec_bears, zone="battlefield", ref="BEARS")
            life_b0 = game.state.players["B"].life
            lib_b0, gy_b0 = self._lib_gy(game.state, "B")

            # 1) Unblocked combat: Szadek (5/5) + Grizzly Bears (2/2) both attack B.
            # Szadek's 5 combat damage is replaced with 5 +1/+1 counters and B mills 5.
            # Bears' 2 combat damage still hits B's life normally!
            self._run_combat(game, engine, {szadek.ref: "B", bears.ref: "B"})
            self.assertEqual(life_b0 - 2, game.state.players["B"].life)
            self.assertEqual(5, szadek.counters.get("+1/+1", 0))
            self.assertEqual((lib_b0 - 5, gy_b0 + 5), self._lib_gy(game.state, "B"))
            self.assertFalse(game.state.players["B"].commander_damage_received)

            # 2) Second unblocked combat hit: Szadek is now 10/10 -> +10 counters (15 total), B mills 10 more.
            life_b1 = game.state.players["B"].life
            lib_b1, gy_b1 = self._lib_gy(game.state, "B")
            self._run_combat(game, engine, {szadek.ref: "B"})
            self.assertEqual(life_b1, game.state.players["B"].life)
            self.assertEqual(15, szadek.counters.get("+1/+1", 0))
            self.assertEqual((lib_b1 - 10, gy_b1 + 10), self._lib_gy(game.state, "B"))

            self.checkpoint(game)
            self.assertEqual(
                authoritative_state_hash(engine.state),
                authoritative_state_hash(self.replay(game, load=True).state),
            )
        finally:
            engine.card_db = orig_db

    def test_p1_28_szadek_noncombat_creature_and_unpreventable_interactions(self) -> None:
        game = self.session(20262803)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            game.state.config.semantic_policy = "trusted_only"
            rec_sz, rec_serra = self._register_pinned(engine, "Szadek, Lord of Secrets", "Serra Angel")
            szadek = self._add_card(engine, rec_sz, zone="battlefield", ref="SZ")
            blocker = self._add_card(engine, rec_serra, seat="B", zone="battlefield", ref="ANGEL")

            # 1) Non-combat damage from Szadek to player B is NOT replaced.
            life_b0 = game.state.players["B"].life
            lib_b0, gy_b0 = self._lib_gy(game.state, "B")
            noncombat = prepare_damage_batch(
                engine,
                (DamageProposal(
                    proposal_id="p1-28:noncombat",
                    source=source_snapshot(engine, szadek.ref, controller="A"),
                    recipient=recipient_snapshot(engine, "B", actor="A"),
                    amount=5,
                    combat=False,
                    reason="test_noncombat",
                ),),
            )
            res_noncombat = commit_prepared_damage_batch(engine, noncombat)
            self.assertEqual(5, res_noncombat.events[0].dealt_amount)
            self.assertEqual(0, res_noncombat.events[0].prevented_amount)
            self.assertEqual(life_b0 - 5, game.state.players["B"].life)
            self.assertEqual(0, szadek.counters.get("+1/+1", 0))
            self.assertEqual((lib_b0, gy_b0), self._lib_gy(game.state, "B"))

            # 2) Combat damage from Szadek to a creature (blocked by Serra Angel) is NOT replaced.
            self._run_combat(game, engine, {szadek.ref: "B"}, blockers={blocker.ref: szadek.ref})
            self.assertEqual(life_b0 - 5, game.state.players["B"].life)
            self.assertEqual(0, szadek.counters.get("+1/+1", 0))
            # Library is unchanged (0 milled); graveyard has +1 from Serra Angel dying in combat.
            self.assertEqual((lib_b0, gy_b0 + 1), self._lib_gy(game.state, "B"))
            # Szadek (5/5) was blocked by Serra Angel (4/4) -> Angel dies, Szadek survives with 4 marked damage.
            self.assertEqual("graveyard", blocker.zone)

            # 3) Unpreventable combat damage from Szadek to player B IS STILL replaced (CR 120.7, 615.12).
            unprev = prepare_damage_batch(
                engine,
                (DamageProposal(
                    proposal_id="p1-28:unpreventable",
                    source=source_snapshot(engine, szadek.ref, controller="A"),
                    recipient=recipient_snapshot(engine, "B", actor="A"),
                    amount=5,
                    combat=True,
                    unpreventable=True,
                    reason="test_unpreventable",
                ),),
            )
            res_unprev = commit_prepared_damage_batch(engine, unprev)
            self.assertEqual(0, res_unprev.events[0].dealt_amount)
            self.assertEqual(0, res_unprev.events[0].prevented_amount)
            self.assertEqual(life_b0 - 5, game.state.players["B"].life)
            self.assertEqual(5, szadek.counters.get("+1/+1", 0))
            self.assertEqual((lib_b0 - 5, gy_b0 + 6), self._lib_gy(game.state, "B"))

            # 4) Legacy damage_prevention_result_version=None path also applies counters & mill atomically.
            prev_ver = game.state.damage_prevention_result_version
            game.state.damage_prevention_result_version = None
            try:
                legacy = prepare_damage_batch(
                    engine,
                    (DamageProposal(
                        proposal_id="p1-28:legacy",
                        source=source_snapshot(engine, szadek.ref, controller="A"),
                        recipient=recipient_snapshot(engine, "B", actor="A"),
                        amount=3,
                        combat=True,
                        reason="test_legacy",
                    ),),
                )
                req = prevention_aftermath_requests(engine, legacy.events, effects=legacy.effects)
                self.assertEqual(1, len(req.counters))
                self.assertEqual(3, req.counters[0].amount)
                commit_prepared_damage_batch(engine, legacy)
            finally:
                game.state.damage_prevention_result_version = prev_ver
            self.assertEqual(life_b0 - 5, game.state.players["B"].life)
            self.assertEqual(8, szadek.counters.get("+1/+1", 0))
            self.assertEqual((lib_b0 - 8, gy_b0 + 9), self._lib_gy(game.state, "B"))
        finally:
            engine.card_db = orig_db

    def test_p1_28_szadek_counter_replacement_and_prohibition_interactions(self) -> None:
        # 1) Hardened Scales adds +1 counter (5 -> 6) while opponent still mills only 5!
        game_hs = self.session(20262804)
        engine_hs = game_hs.engine
        orig_db = engine_hs.card_db
        engine_hs.card_db = self.pinned_db
        try:
            game_hs.state.config.semantic_policy = "trusted_only"
            rec_sz, rec_hs = self._register_pinned(engine_hs, "Szadek, Lord of Secrets", "Hardened Scales")
            szadek = self._add_card(engine_hs, rec_sz, zone="battlefield", ref="SZ")
            self._add_card(engine_hs, rec_hs, zone="battlefield", ref="HS")
            life_b0 = game_hs.state.players["B"].life
            lib_b0, gy_b0 = self._lib_gy(game_hs.state, "B")

            self._run_combat(game_hs, engine_hs, {szadek.ref: "B"})
            self.assertEqual(life_b0, game_hs.state.players["B"].life)
            self.assertEqual(6, szadek.counters.get("+1/+1", 0))
            self.assertEqual((lib_b0 - 5, gy_b0 + 5), self._lib_gy(game_hs.state, "B"))

            self.checkpoint(game_hs)
            self.assertEqual(
                authoritative_state_hash(engine_hs.state),
                authoritative_state_hash(self.replay(game_hs, load=True).state),
            )
        finally:
            engine_hs.card_db = orig_db

        # 2) Solemnity prevents counters (5 -> 0) while opponent still mills 5 and takes 0 damage!
        game_sol = self.session(20262805)
        engine_sol = game_sol.engine
        orig_db = engine_sol.card_db
        engine_sol.card_db = self.pinned_db
        try:
            game_sol.state.config.semantic_policy = "trusted_only"
            rec_sz, rec_sol = self._register_pinned(engine_sol, "Szadek, Lord of Secrets", "Solemnity")
            szadek = self._add_card(engine_sol, rec_sz, zone="battlefield", ref="SZ")
            self._add_card(engine_sol, rec_sol, zone="battlefield", ref="SOL")
            life_b0 = game_sol.state.players["B"].life
            lib_b0, gy_b0 = self._lib_gy(game_sol.state, "B")

            self._run_combat(game_sol, engine_sol, {szadek.ref: "B"})
            self.assertEqual(life_b0, game_sol.state.players["B"].life)
            self.assertEqual(0, szadek.counters.get("+1/+1", 0))
            self.assertEqual((lib_b0 - 5, gy_b0 + 5), self._lib_gy(game_sol.state, "B"))

            self.checkpoint(game_sol)
            self.assertEqual(
                authoritative_state_hash(engine_sol.state),
                authoritative_state_hash(self.replay(game_sol, load=True).state),
            )
        finally:
            engine_sol.card_db = orig_db

    def test_p1_28_four_already_implemented_candidates_compile_and_bind_closed(self) -> None:
        for name in (
            "Duskmantle Guildmage",
            "Nin, the Pain Artist",
            "Runed Arch",
            "Primo, the Unbounded",
        ):
            with self.subTest(card=name):
                record = self.pinned_db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    record, capability_registry=self.registry, capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                program = compile_best_available_card_program(
                    self.pinned_db,
                    record,
                    semantic_registry=SemanticRegistry(),
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("capability_closed", program.trust_closure.get("trust_basis"))
                self.assertEqual([], program.trust_closure.get("blockers"))
                bound = bind_card_program_runtime(
                    program, capability_registry=self.registry, profile="commander_review",
                )
                self.assertEqual([], bound.get("blockers"))


if __name__ == "__main__":
    unittest.main()
