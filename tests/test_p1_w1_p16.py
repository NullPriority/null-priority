"""Compiler, fail-closed, behavioral, and live CommanderSession tests for P1-6 Slice cards:
- Cait Sith, Fortune Teller (#86)
- Mysterious Stranger (#136)
- Phyrexian Tyranny (#46 — deferred pending native OpponentEventManaPayment edit)
"""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rules import cait_sith_fortune_teller as cait_sith_rules
from quorune.rules import mysterious_stranger as stranger_rules
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown

PINNED_DB = resolve_pinned_card_db()


class P1_6SliceTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "p1-6-slice.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.pinned_db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Bound", [
            DeckEntry("Generic Bound Commander", 1),
            DeckEntry("Generic Bound Body", 29),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    tearDownClass = native_database_teardown(database_attributes=('pinned_db', 'db'))

    def _combined_db(self, orig_db):
        self_pinned = self.pinned_db

        class _CombinedDb:
            def __getattr__(self, name):
                return getattr(self_pinned, name)

            def lookup(self, name, *args, **kwargs):
                try:
                    return self_pinned.lookup(name, *args, **kwargs)
                except KeyError:
                    return orig_db.lookup(name, *args, **kwargs)

            def by_oracle_id(self, oracle_id):
                try:
                    return self_pinned.by_oracle_id(oracle_id)
                except KeyError:
                    return orig_db.by_oracle_id(oracle_id)

        return _CombinedDb()

    def _register(self, engine, card_name: str):
        record = self.pinned_db.lookup(card_name, fuzzy=False)
        register_generated_programs(
            self.pinned_db, engine.semantics, (record,),
            capability_registry=self.registry, capability_profile="commander_review",
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
        )
        return record

    def _clear_zone(self, engine, seat: str, zone: str):
        for oid in list(engine.state.players[seat].zones[zone]):
            engine.state.cards.pop(oid, None)
        engine.state.players[seat].zones[zone].clear()

    def _setup_session(self, seed: int):
        game = self.session(seed)
        engine = game.engine
        orig_db, orig_test_db = engine.card_db, self.db
        combined = self._combined_db(orig_db)
        engine.card_db = combined
        self.db = combined
        return game, engine, orig_db, orig_test_db

    def _restore_db(self, engine, orig_db, orig_test_db):
        engine.card_db = orig_db
        self.db = orig_test_db

    def _find_prog(self, engine, record, event: str):
        return next(
            p for p in engine.semantics.programs_for_oracle(record.oracle_id)
            if p.event == event
        )

    def _assert_compiles_and_binds(self, card_name: str, rules_mod):
        record = self.pinned_db.lookup(card_name, fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        node = next(n for n in ir.faces[0].nodes if n.event == rules_mod.EVENT)
        self.assertTrue(node.exact)
        self.assertEqual(rules_mod.TEMPLATE, node.template_id)
        program = compile_best_available_card_program(
            self.pinned_db, record,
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
        return ir, node, program, bound

    # ------------------------------------------------------------------
    # Compiler & fail-closed tests
    # ------------------------------------------------------------------

    def test_cait_sith_compiles_and_binds_exact(self):
        self._assert_compiles_and_binds("Cait Sith, Fortune Teller", cait_sith_rules)

    def test_cait_sith_fail_closed_clause_mismatch(self):
        self.assertFalse(cait_sith_rules.matches_clause(
            "Lucky Slots — At the beginning of combat on your turn, scry 2, then exile the top card of your library."
        ))
        self.assertFalse(cait_sith_rules.matches_clause(
            "At the beginning of your upkeep, scry 1, then exile the top card of your library."
        ))

    def test_mysterious_stranger_compiles_and_binds_exact(self):
        self._assert_compiles_and_binds("Mysterious Stranger", stranger_rules)

    def test_mysterious_stranger_fail_closed_clause_mismatch(self):
        self.assertFalse(stranger_rules.matches_clause(
            "When this creature enters, exile target instant card from a graveyard."
        ))
        self.assertFalse(stranger_rules.matches_clause(
            "When this creature enters, for each graveyard with an artifact card in it, "
            "exile target artifact card from that graveyard."
        ))

    def test_phyrexian_tyranny_remains_deferred_until_native_rust_update(self):
        from quorune.rules.capabilities import CapabilityRegistry, read_capability_registry_document
        from quorune.rules import player_draw_mana_tax as tyranny_rules

        record = self.pinned_db.lookup("Phyrexian Tyranny", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        dropped = {tyranny_rules.CAPABILITY}
        changed = True
        while changed:
            changed = False
            for row in raw["capabilities"]:
                cid = row["id"]
                if cid not in dropped and dropped.intersection(row.get("dependencies", ())):
                    dropped.add(cid)
                    changed = True
        raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] not in dropped]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.registry.evidence_fingerprint)
        blocked_ir = compile_oracle_card(
            record, capability_registry=stripped, capability_profile="commander_review",
        )
        self.assertNotEqual("exact", blocked_ir.status)

    # ------------------------------------------------------------------
    # Cait Sith, Fortune Teller live tests
    # ------------------------------------------------------------------

    def test_cait_sith_lucky_slots_exiles_grants_play_and_queues_reflexive_pump(self):
        game, engine, orig_db, orig_test_db = self._setup_session(8601)
        try:
            cait_rec = self._register(engine, "Cait Sith, Fortune Teller")
            cait = self.add(engine, "Cait Sith, Fortune Teller", seat="A", zone="battlefield", ref="CAIT-1")
            self._clear_zone(engine, "A", "library")
            # Top card has mana value 1 (Lightning Bolt).
            top_card = self.add(engine, "Lightning Bolt", seat="A", zone="library", ref="BOLT-TOP")

            prog = self._find_prog(engine, cait_rec, cait_sith_rules.EVENT)
            stack_ref = engine._next_ref("S")
            item = StackItem(
                stack_id=engine._stable_runtime_id("stack", stack_ref),
                ref=stack_ref,
                kind="triggered_ability",
                controller="A",
                label="Cait Sith, Fortune Teller — Lucky Slots",
                source_object_id=cait.object_id,
                semantic_key=prog.key,
                visibility=list(engine.seats),
                context={
                    "event": "step.begin",
                    "step": "beginning_combat",
                    "player": "A",
                    "currently_resolving": True,
                    "source_logical_object_id": cait.logical_object_id,
                },
            )
            engine.state.stack.append(item)
            before_stack = len(engine.state.stack)
            src = {
                "stack_ref": stack_ref,
                "object_id": cait.object_id,
                "logical_object_id": cait.logical_object_id,
                "card_ref": cait.ref,
            }
            exiled_ref = cait_sith_rules.apply_lucky_slots(
                engine,
                {**cait_sith_rules.exile_effect(), "player": "A", "_runtime_source": src},
                actor="A",
                operation="exile",
                reason="Lucky Slots test",
            )
            self.assertIsNotNone(exiled_ref)
            self.assertEqual("exile", top_card.zone)
            perm = top_card.annotations.get("temporary_play_permission")
            self.assertIsNotNone(perm)
            self.assertEqual("A", perm["player"])
            self.assertEqual("until_end_of_turn", perm["duration"])
            self.assertTrue(perm["allow_land"])
            self.assertTrue(perm["allow_spell"])
            # Reflexive trigger queued (in pending_trigger_batches or stack) with power == mana value (1).
            pending_items = [
                entry
                for batch in engine.state.pending_trigger_batches
                for entry in (batch if isinstance(batch, (list, tuple)) else getattr(batch, "items", ()))
            ]
            queued = pending_items + [
                s for s in engine.state.stack if s.ref != item.ref
            ]
            self.assertEqual(1, len(queued))
            refl_occ = queued[-1]
            refl = StackItem.from_dict(dict(refl_occ.payload)) if hasattr(refl_occ, "payload") else refl_occ
            self.assertEqual("trigger.reflexive", refl.context["event"])
            self.assertEqual(1, refl.context["cait_sith_power"])
            self.assertEqual(top_card.ref, refl.context["cait_sith_exiled_ref"])

            # Move the reflexive trigger onto the stack as resolving and apply the +1/+0 pump to Cait Sith.
            if refl not in engine.state.stack:
                engine.state.stack.append(refl)
            refl.context = {**dict(refl.context), "currently_resolving": True}
            pumped = cait_sith_rules.apply_pump(
                engine,
                {
                    "op": "move",
                    cait_sith_rules.APPLY_FIELD: 1,
                    "target": cait.ref,
                    "power": 1,
                    "_runtime_source": {
                        "stack_ref": refl.ref,
                        "object_id": cait.object_id,
                        "logical_object_id": cait.logical_object_id,
                        "card_ref": cait.ref,
                    },
                },
                actor="A",
                operation="move",
                reason="Lucky Slots pump",
            )
            self.assertEqual(1, pumped)
            eff = engine._effective_card_data(cait)
            self.assertEqual(4, int(eff["power"]))
            self.assertEqual(3, int(eff["toughness"]))
        finally:
            self._restore_db(engine, orig_db, orig_test_db)

    def test_cait_sith_empty_library_does_not_queue_reflexive_trigger(self):
        game, engine, orig_db, orig_test_db = self._setup_session(8602)
        try:
            cait_rec = self._register(engine, "Cait Sith, Fortune Teller")
            cait = self.add(engine, "Cait Sith, Fortune Teller", seat="A", zone="battlefield", ref="CAIT-2")
            self._clear_zone(engine, "A", "library")

            prog = self._find_prog(engine, cait_rec, cait_sith_rules.EVENT)
            stack_ref = engine._next_ref("S")
            item = StackItem(
                stack_id=engine._stable_runtime_id("stack", stack_ref),
                ref=stack_ref,
                kind="triggered_ability",
                controller="A",
                label="Cait Sith, Fortune Teller — Lucky Slots",
                source_object_id=cait.object_id,
                semantic_key=prog.key,
                visibility=list(engine.seats),
                context={
                    "event": "step.begin",
                    "step": "beginning_combat",
                    "player": "A",
                    "currently_resolving": True,
                    "source_logical_object_id": cait.logical_object_id,
                },
            )
            engine.state.stack.append(item)
            result = cait_sith_rules.apply_lucky_slots(
                engine,
                {
                    **cait_sith_rules.exile_effect(),
                    "player": "A",
                    "_runtime_source": {
                        "stack_ref": stack_ref,
                        "object_id": cait.object_id,
                        "logical_object_id": cait.logical_object_id,
                        "card_ref": cait.ref,
                    },
                },
                actor="A",
                operation="exile",
                reason="Empty library test",
            )
            self.assertIsNone(result)
            self.assertEqual(1, len(engine.state.stack))
        finally:
            self._restore_db(engine, orig_db, orig_test_db)

    def test_cait_sith_wrong_actor_rejected(self):
        game, engine, orig_db, orig_test_db = self._setup_session(8603)
        try:
            cait_rec = self._register(engine, "Cait Sith, Fortune Teller")
            cait = self.add(engine, "Cait Sith, Fortune Teller", seat="A", zone="battlefield", ref="CAIT-3")
            prog = self._find_prog(engine, cait_rec, cait_sith_rules.EVENT)
            stack_ref = engine._next_ref("S")
            engine.state.stack.append(StackItem(
                stack_id=engine._stable_runtime_id("stack", stack_ref),
                ref=stack_ref,
                kind="triggered_ability",
                controller="A",
                label="Cait Sith, Fortune Teller — Lucky Slots",
                source_object_id=cait.object_id,
                semantic_key=prog.key,
                visibility=list(engine.seats),
                context={"event": "step.begin", "step": "beginning_combat", "player": "A", "currently_resolving": True},
            ))
            with self.assertRaises(GameRuleError):
                cait_sith_rules.apply_lucky_slots(
                    engine,
                    {
                        **cait_sith_rules.exile_effect(),
                        "_runtime_source": {
                            "stack_ref": stack_ref,
                            "object_id": cait.object_id,
                            "logical_object_id": cait.logical_object_id,
                            "card_ref": cait.ref,
                        },
                    },
                    actor="B",
                    operation="exile",
                    reason="Wrong actor test",
                )
        finally:
            self._restore_db(engine, orig_db, orig_test_db)

    # ------------------------------------------------------------------
    # Mysterious Stranger live tests
    # ------------------------------------------------------------------

    def test_mysterious_stranger_two_exiled_creates_deterministic_random_copy_with_free_cast_permission(self):
        game, engine, orig_db, orig_test_db = self._setup_session(13601)
        try:
            stranger_rec = self._register(engine, "Mysterious Stranger")
            stranger = self.add(engine, "Mysterious Stranger", seat="A", zone="battlefield", ref="MS-1")
            self._clear_zone(engine, "A", "graveyard")
            self._clear_zone(engine, "B", "graveyard")
            bolt = self.add(engine, "Lightning Bolt", seat="A", zone="graveyard", ref="GY-BOLT")
            divination = self.add(engine, "Divination", seat="B", zone="graveyard", ref="GY-DIV")

            prog = self._find_prog(engine, stranger_rec, stranger_rules.EVENT)
            stack_ref = engine._next_ref("S")
            item = StackItem(
                stack_id=engine._stable_runtime_id("stack", stack_ref),
                ref=stack_ref,
                kind="triggered_ability",
                controller="A",
                label="Mysterious Stranger",
                source_object_id=stranger.object_id,
                semantic_key=prog.key,
                visibility=list(engine.seats),
                context={"event": "permanent.enter", "currently_resolving": True},
            )
            engine.state.stack.append(item)

            rt = {
                "stack_ref": stack_ref,
                "object_id": stranger.object_id,
                "logical_object_id": stranger.logical_object_id,
                "card_ref": stranger.ref,
            }
            r1 = stranger_rules.apply_action(
                engine,
                {"op": "move", stranger_rules.APPLY_FIELD: 1, "action": "exile_one", "card": bolt.ref, "_runtime_source": rt},
                actor="A", operation="move", reason="exile A spell",
            )
            r2 = stranger_rules.apply_action(
                engine,
                {"op": "move", stranger_rules.APPLY_FIELD: 1, "action": "exile_one", "card": divination.ref, "_runtime_source": rt},
                actor="A", operation="move", reason="exile B spell",
            )
            self.assertEqual("exile", bolt.zone)
            self.assertEqual("exile", divination.zone)
            self.assertEqual([r1, r2], item.context[stranger_rules.CONTEXT_EXILED_KEY])

            copy_ref = stranger_rules.apply_action(
                engine,
                {"op": "move", stranger_rules.APPLY_FIELD: 1, "action": "create_random_copy", "_runtime_source": rt},
                actor="A", operation="move", reason="create random copy",
            )
            self.assertIsNotNone(copy_ref)
            copy_card = next(c for c in engine.state.cards.values() if c.ref == copy_ref)
            self.assertTrue(copy_card.is_card_copy)
            self.assertEqual("exile", copy_card.zone)
            self.assertIn(engine._effective_card_data(copy_card)["name"], {"Lightning Bolt", "Divination"})
            perm = copy_card.annotations.get("temporary_play_permission")
            self.assertIsNotNone(perm)
            self.assertTrue(perm["without_mana_cost"])
            self.assertEqual("A", perm["player"])
        finally:
            self._restore_db(engine, orig_db, orig_test_db)

    def test_mysterious_stranger_fewer_than_two_exiled_creates_no_copy(self):
        game, engine, orig_db, orig_test_db = self._setup_session(13602)
        try:
            stranger_rec = self._register(engine, "Mysterious Stranger")
            stranger = self.add(engine, "Mysterious Stranger", seat="A", zone="battlefield", ref="MS-2")
            self._clear_zone(engine, "A", "graveyard")
            self._clear_zone(engine, "B", "graveyard")
            bolt = self.add(engine, "Lightning Bolt", seat="A", zone="graveyard", ref="GY-BOLT-2")

            prog = self._find_prog(engine, stranger_rec, stranger_rules.EVENT)
            stack_ref = engine._next_ref("S")
            item = StackItem(
                stack_id=engine._stable_runtime_id("stack", stack_ref),
                ref=stack_ref,
                kind="triggered_ability",
                controller="A",
                label="Mysterious Stranger",
                source_object_id=stranger.object_id,
                semantic_key=prog.key,
                visibility=list(engine.seats),
                context={"event": "permanent.enter", "currently_resolving": True},
            )
            engine.state.stack.append(item)

            rt = {
                "stack_ref": stack_ref,
                "object_id": stranger.object_id,
                "logical_object_id": stranger.logical_object_id,
                "card_ref": stranger.ref,
            }
            stranger_rules.apply_action(
                engine,
                {"op": "move", stranger_rules.APPLY_FIELD: 1, "action": "exile_one", "card": bolt.ref, "_runtime_source": rt},
                actor="A", operation="move", reason="exile single spell",
            )
            self.assertEqual("exile", bolt.zone)
            copy_ref = stranger_rules.apply_action(
                engine,
                {"op": "move", stranger_rules.APPLY_FIELD: 1, "action": "create_random_copy", "_runtime_source": rt},
                actor="A", operation="move", reason="skip copy on <2",
            )
            self.assertIsNone(copy_ref)
            self.assertNotIn(stranger_rules.CONTEXT_COPY_KEY, item.context)
        finally:
            self._restore_db(engine, orig_db, orig_test_db)

    def test_mysterious_stranger_wrong_actor_rejected(self):
        game, engine, orig_db, orig_test_db = self._setup_session(13603)
        try:
            stranger_rec = self._register(engine, "Mysterious Stranger")
            stranger = self.add(engine, "Mysterious Stranger", seat="A", zone="battlefield", ref="MS-3")
            prog = self._find_prog(engine, stranger_rec, stranger_rules.EVENT)
            stack_ref = engine._next_ref("S")
            engine.state.stack.append(StackItem(
                stack_id=engine._stable_runtime_id("stack", stack_ref),
                ref=stack_ref,
                kind="triggered_ability",
                controller="A",
                label="Mysterious Stranger",
                source_object_id=stranger.object_id,
                semantic_key=prog.key,
                visibility=list(engine.seats),
                context={"event": "permanent.enter", "currently_resolving": True},
            ))
            with self.assertRaises(GameRuleError):
                stranger_rules.apply_action(
                    engine,
                    {
                        "op": "move",
                        stranger_rules.APPLY_FIELD: 1,
                        "action": "create_random_copy",
                        "_runtime_source": {
                            "stack_ref": stack_ref,
                            "object_id": stranger.object_id,
                            "logical_object_id": stranger.logical_object_id,
                            "card_ref": stranger.ref,
                        },
                    },
                    actor="B", operation="move", reason="wrong actor",
                )
        finally:
            self._restore_db(engine, orig_db, orig_test_db)


if __name__ == "__main__":
    unittest.main()
