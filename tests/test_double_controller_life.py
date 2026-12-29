"""Focused compiler, guard, replacement, multiplayer, rollback, privacy, and replay tests for doubling controller life."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from capability_registry_support import assert_card_exact_closed_bound
from common import ROOT, keep_all, resolve_pinned_card_db
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.life_templates import LIFE_MECHANIC
from quorune.compiler.life_total_setting_templates import life_total_setting_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.effect_runtime.life_total_setting import apply_set_life_total
from quorune.errors import GameRuleError
from quorune.life_total_setting_model import (
    DOUBLE_TARGET_LIFE_KIND,
    DOUBLE_TARGET_LIFE_TEMPLATE,
    LifeTotalValueSpec,
)
from quorune.model import GameConfig
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement import ReplacementClass, ReplacementEffect
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.fractional_player_result_shapes import standalone_fractional_result_capabilities
from quorune.rules.life_total_setting_shapes import (
    LIFE_TOTAL_SETTING_CAPABILITY,
    is_target_life_doubling,
    life_total_setting_capabilities,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.turn_step_owner import TURN_STEPS
from scripts.build_test_database import build_fixture_database

PINNED_DB = resolve_pinned_card_db()
REVIVAL_REVENGE_ORACLE_ID = "836ecd67-6487-4f3d-9e08-013746be829a"
ENDURING_ANGEL_ORACLE_ID = "93d1e21b-7326-4aad-9f6e-e0e391845a18"
LIVE_LONG_ORACLE_ID = "ff6bc9f5-5a83-42d9-b1a4-f0979aed28ad"
CONTROLLER_DOUBLE_TEMPLATE_ID = "double-controller-life-total-v1"
CONTROLLER_DOUBLE_EFFECT = {
    "op": "set_life_total",
    "schema_version": 1,
    "player": "$controller",
    "value": LifeTotalValueSpec(DOUBLE_TARGET_LIFE_KIND).to_dict(),
}
ANY_PLAYER_TARGET = {
    "zones": ["player"],
    "categories": ["player"],
    "player_relation": "any",
    "count": 1,
}


def _copy_oracle_into_fixture_db(source_db: Path, target_db: Path, oracle_id: str) -> None:
    """Copy one card row and its rulings into the temporary runtime fixture DB."""
    src = sqlite3.connect(source_db)
    dst = sqlite3.connect(target_db)
    try:
        card_row = src.execute("SELECT * FROM cards WHERE oracle_id = ?", (oracle_id,)).fetchone()
        if card_row is None:
            raise LookupError(f"Missing oracle_id {oracle_id} in {source_db}")
        cols = [col[1] for col in src.execute("PRAGMA table_info(cards)").fetchall()]
        placeholders = ",".join("?" for _ in cols)
        dst.execute(
            f"INSERT OR REPLACE INTO cards ({','.join(cols)}) VALUES ({placeholders})",
            card_row,
        )
        dst.execute("DELETE FROM aliases WHERE oracle_id = ?", (oracle_id,))
        for a_row in src.execute(
            "SELECT normalized_alias, alias, oracle_id, priority FROM aliases WHERE oracle_id = ?",
            (oracle_id,),
        ).fetchall():
            dst.execute(
                "INSERT OR REPLACE INTO aliases (normalized_alias, alias, oracle_id, priority) VALUES (?,?,?,?)",
                a_row,
            )
        dst.execute("DELETE FROM rulings WHERE oracle_id = ?", (oracle_id,))
        for r_row in src.execute(
            "SELECT oracle_id, published_at, source, comment FROM rulings WHERE oracle_id = ?",
            (oracle_id,),
        ).fetchall():
            dst.execute(
                "INSERT INTO rulings (oracle_id, published_at, source, comment) VALUES (?,?,?,?)",
                r_row,
            )
        dst.commit()
    finally:
        src.close()
        dst.close()


class DoubleControllerLifeTemplateAndShapeTests(unittest.TestCase):
    def test_exact_clause_normalization_and_distinct_template_id(self):
        for text in (
            "Double your life total.",
            "Double your life total",
            "  double   YOUR\tlife  total.  ",
            "DOUBLE YOUR LIFE TOTAL",
        ):
            with self.subTest(text=text):
                template = life_total_setting_template(text)
                self.assertIsNotNone(template)
                self.assertEqual(CONTROLLER_DOUBLE_TEMPLATE_ID, template.template_id)
                self.assertNotEqual(DOUBLE_TARGET_LIFE_TEMPLATE, template.template_id)
                self.assertEqual(CONTROLLER_DOUBLE_EFFECT, template.effect)
                self.assertIsNone(template.target_schema)
                self.assertEqual((LIFE_MECHANIC,), template.mechanic_ids)
                self.assertEqual(
                    (LIFE_TOTAL_SETTING_CAPABILITY, "life.change.effect"),
                    life_total_setting_capabilities(
                        effects=(template.effect,),
                        target_schema=template.target_schema,
                        mechanic_ids=template.mechanic_ids,
                    ),
                )

    def test_is_target_life_doubling_rejects_controller_shape(self):
        self.assertFalse(is_target_life_doubling(CONTROLLER_DOUBLE_EFFECT, None))
        self.assertFalse(is_target_life_doubling(CONTROLLER_DOUBLE_EFFECT, ANY_PLAYER_TARGET))

    def test_nearby_unsupported_wording_stays_residual(self):
        for text in (
            "Double target opponent's life total.",
            "Double each player's life total.",
            "Double each opponent's life total.",
            "Double your life total, rounded up.",
            "Triple your life total.",
            "Double your life total. Draw a card.",
            "You double your life total.",
        ):
            with self.subTest(text=text):
                self.assertIsNone(life_total_setting_template(text))

    def test_shape_guards_fail_closed(self):
        bad_shapes = (
            (CONTROLLER_DOUBLE_EFFECT, ANY_PLAYER_TARGET, (LIFE_MECHANIC,)),
            (CONTROLLER_DOUBLE_EFFECT, None, ()),
            ({**CONTROLLER_DOUBLE_EFFECT, "schema_version": True}, None, (LIFE_MECHANIC,)),
            (
                {**CONTROLLER_DOUBLE_EFFECT, "value": {**CONTROLLER_DOUBLE_EFFECT["value"], "schema_version": True}},
                None,
                (LIFE_MECHANIC,),
            ),
            ({**CONTROLLER_DOUBLE_EFFECT, "extra": 1}, None, (LIFE_MECHANIC,)),
            (
                {
                    "op": "set_life_total",
                    "schema_version": 1,
                    "scope": "all_active_players",
                    "value": LifeTotalValueSpec(DOUBLE_TARGET_LIFE_KIND).to_dict(),
                },
                None,
                (LIFE_MECHANIC, "cr-101-the-magic-golden-rules"),
            ),
            (
                {**CONTROLLER_DOUBLE_EFFECT, "player": "$target.0"},
                None,
                (LIFE_MECHANIC, "cr-115-targets"),
            ),
        )
        for effect, target_schema, mechanics in bad_shapes:
            with self.subTest(effect=effect, target_schema=target_schema, mechanics=mechanics):
                self.assertEqual(
                    (),
                    life_total_setting_capabilities(
                        effects=(effect,),
                        target_schema=target_schema,
                        mechanic_ids=mechanics,
                    ),
                )

    def test_standalone_fractional_yields_to_fixed_effect_clause_sequence(self):
        half_loss = {
            "op": "lose_life",
            "amount": {"kind": "half_quantity", "schema_version": 1, "divisor": 2, "rounding": "up"},
            "player": "$target.0",
        }
        self.assertIsNone(
            standalone_fractional_result_capabilities(
                effects=(CONTROLLER_DOUBLE_EFFECT, half_loss),
                target_schema={
                    "zones": ["player"],
                    "categories": ["player"],
                    "player_relation": "opponent",
                    "count": 1,
                },
                mechanics={
                    "fixed-effect-clause-sequence",
                    "cr-119-life",
                    "half-current-player-life-loss",
                    "cr-115-targets",
                },
            )
        )


class DoubleControllerLifeCardCompilationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pinned_db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls):
        cls.pinned_db.close()

    def test_revival_revenge_compiles_exact_closed(self):
        record = self.pinned_db.by_oracle_id(REVIVAL_REVENGE_ORACLE_ID)
        _, ir, program = assert_card_exact_closed_bound(
            self,
            self.pinned_db,
            self.registry,
            record,
            compile_card_fn=compile_oracle_card,
            compile_program_fn=compile_best_available_card_program,
            semantic_registry_cls=SemanticRegistry,
            bind_runtime_fn=bind_card_program_runtime,
            assert_empty_residuals=True,
            include_name_in_msg=True,
        )
        self.assertEqual((), getattr(ir, "presentation_residuals", ()))
        bound = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(bound["strict_capability_ready"], bound.get("blockers"))
        self.assertEqual("capability_closed", program.trust_closure.get("trust_basis"))
        self.assertEqual([], program.trust_closure.get("blockers"))
        self.assertEqual([], bound.get("blockers"))

        revival_node = ir.faces[0].nodes[0]
        revenge_node = ir.faces[1].nodes[0]
        self.assertEqual("reanimate-target-you-graveyard-permanent-v1", revival_node.template_id)
        self.assertEqual(("zone.reanimate.fixed_target",), revival_node.capability_dependencies)
        self.assertEqual("fixed-effect-clause-sequence-v1", revenge_node.template_id)
        self.assertEqual(
            (
                "life.change.effect",
                "life.change.set_total",
                "life.loss.half_current_player",
                "resolution.effect_sequence.fixed_clauses",
                "target.revalidate_resolution",
            ),
            revenge_node.capability_dependencies,
        )

    def test_neighboring_cards_remain_clean(self):
        try:
            enduring = self.pinned_db.by_oracle_id(ENDURING_ANGEL_ORACLE_ID)
        except KeyError:
            enduring = None
        if enduring is not None:
            ir = compile_oracle_card(
                enduring, capability_registry=self.registry, capability_profile="commander_review",
            )
            self.assertEqual("partial", ir.status)
            attack_node = ir.faces[1].nodes[3]
            self.assertEqual("fixed-typed-effect-source-attacks-trigger-v1", attack_node.template_id)
            self.assertEqual(
                (
                    "life.change.effect",
                    "life.change.set_total",
                    "trigger.effect.fixed_event",
                    "trigger.event.normalized_self_attack",
                    "trigger.placement.apnap",
                ),
                attack_node.capability_dependencies,
            )

        try:
            live_long = self.pinned_db.by_oracle_id(LIVE_LONG_ORACLE_ID)
        except KeyError:
            live_long = None
        if live_long is not None:
            ir = compile_oracle_card(
                live_long, capability_registry=self.registry, capability_profile="commander_review",
            )
            self.assertEqual("partial", ir.status)
            self.assertTrue(ir.material_residuals)


class DoubleControllerLifeRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "double-controller-life.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/activation-view-equivalence-cards.json",
                ROOT / "tests/fixtures/damage-result-cards.json",
                ROOT / "tests/fixtures/life-total-setting-cards.json",
                ROOT / "tests/fixtures/beacon-of-immortality-cards.json",
            ],
            path,
        )
        _copy_oracle_into_fixture_db(PINNED_DB, path, REVIVAL_REVENGE_ORACLE_ID)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Bound",
            [
                DeckEntry("Generic Bound Commander", 1),
                DeckEntry("Generic Bound Body", 29),
                DeckEntry("Generic Bound Plains", 30),
            ],
            ["Generic Bound Commander"],
        )

    tearDownClass = native_database_teardown()

    def _session(self, seed: int) -> CommanderSession:
        session = CommanderSession.create(
            self.db,
            {seat: deepcopy(self.deck) for seat in "ABCD"},
            first_player="C",
            seed=seed,
            config=GameConfig(seed=seed, auto_pass_empty_priority=False, semantic_policy="trusted_only"),
        )
        keep_all(session)
        return session

    def _start(self, session: CommanderSession) -> None:
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H

        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.active_player = "C"
        engine.state.started = True
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        engine.state.players["C"].mana_pool.update({"C": 10, "W": 4, "B": 4})
        H.add(self, engine, "Generic Bound Growth", seat="D", zone="hand", ref="DOUBLE_LIFE_PRIVATE_D_HAND")
        engine._grant_priority("C")
        engine.pump()
        H.checkpoint(self, session)
        self._assert_private(session)

    def _assert_private(self, session: CommanderSession) -> None:
        for seat in "ABC":
            self.assertNotIn("DOUBLE_LIFE_PRIVATE_D_HAND", str(session.packet("pilot:" + seat, full=True)))
        self.assertIn("DOUBLE_LIFE_PRIVATE_D_HAND", str(session.packet("pilot:D", full=True)))

    def _cast_face(
        self, session: CommanderSession, card, face_name: str, targets: tuple[str, ...], *, cost_option: str | None = None
    ) -> None:
        actions = session.packet("pilot:C", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next(
            row for row in actions
            if row.get("card") == card.ref and row.get("face") == face_name
        )
        command = {"action_id": offer["id"], "targets": list(targets), "pay": "auto"}
        if cost_option is not None:
            command["cost_option"] = cost_option
        assert_rejected_action_preserves_state_hash(self, session, "pilot:B", command)
        accepted = session.act("pilot:C", command)
        self.assertTrue(accepted.ok, accepted.summary)

    def test_revenge_even_and_odd_life_totals_replacements_rollback_and_replay(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H

        cases = (
            ("even", 10, 40, None, 20, 20),
            ("odd", 13, 39, None, 26, 19),
            ("gain_doubled", 13, 39, "Boon Reflection", 39, 19),
            ("gain_prohibited", 13, 39, "Giant Cindermaw", 13, 19),
        )
        for index, (label, c_life, a_life, replacement, expected_c, expected_a) in enumerate(cases):
            with self.subTest(case=label):
                session = self._session(964200 + index)
                engine = session.engine
                spell = H.add(self, engine, "Revival // Revenge", seat="C", zone="hand", ref=f"RR_{label}")
                if replacement:
                    H.add(self, engine, replacement, seat="C", ref=f"RR_REP_{label}")
                engine.state.players["C"].life = c_life
                engine.state.players["A"].life = a_life
                engine.state.players["B"].life = 31
                engine.state.players["D"].life = 27
                self._start(session)
                self._cast_face(session, spell, "Revenge", ("A",))
                self.assertIsNone(H.resolve(self, session))
                self.assertEqual(expected_c, engine.state.players["C"].life)
                self.assertEqual(expected_a, engine.state.players["A"].life)
                self.assertEqual(31, engine.state.players["B"].life)
                self.assertEqual(27, engine.state.players["D"].life)
                replayed = H.replay(self, session, load=True)
                self.assertEqual(
                    authoritative_state_hash(session.engine.state),
                    authoritative_state_hash(replayed.engine.state),
                )
                self._assert_private(session)

    def test_revenge_loss_replacement_and_mid_resolution_rollback(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H

        # Loss replacement caps opponent loss to 7 while controller still doubles 13 -> 26.
        session = self._session(964250)
        engine = session.engine
        spell = H.add(self, engine, "Revival // Revenge", seat="C", zone="hand", ref="RR_LOSS_CAP")
        engine.state.players["C"].life = 13
        engine.state.players["A"].life = 39
        self._start(session)
        self._cast_face(session, spell, "Revenge", ("A",))
        cap_loss = ReplacementEffect(
            effect_id="test:revenge-cap-loss-7",
            source_id="test:shield",
            event_kind="life.change",
            replacement_class=ReplacementClass.OTHER,
            conditions={"direction": "loss"},
            operations=({"op": "set", "field": "amount", "value": 7},),
        )
        with patch(
            "quorune.effect_runtime.life_effects.collect_life_change_replacement_effects",
            return_value=(cap_loss,),
        ):
            self.assertIsNone(H.resolve(self, session))
        self.assertEqual(26, engine.state.players["C"].life)
        self.assertEqual(32, engine.state.players["A"].life)

        # Injected failure after doubling rolls back authoritative_state_hash cleanly.
        rollback_session = self._session(964251)
        rb_engine = rollback_session.engine
        rb_spell = H.add(self, rb_engine, "Revival // Revenge", seat="C", zone="hand", ref="RR_ROLLBACK")
        rb_engine.state.players["C"].life = 13
        rb_engine.state.players["A"].life = 39
        self._start(rollback_session)
        self._cast_face(rollback_session, rb_spell, "Revenge", ("A",))
        for _ in range(3):
            seat = rb_engine.state.priority_player
            accepted = rollback_session.act(f"pilot:{seat}", {"action_id": "pass"})
            self.assertTrue(accepted.ok, accepted.summary)
        before_hash = authoritative_state_hash(rb_engine.state)
        final_seat = rb_engine.state.priority_player
        from quorune import life_change

        original_apply = life_change.apply_life_changes
        calls: list[int] = []

        def fail_after_doubling(host, plan):
            calls.append(len(calls) + 1)
            if len(calls) == 1:
                return original_apply(host, plan)
            raise GameRuleError("Injected fault after doubling controller life")

        with patch.object(life_change, "apply_life_changes", side_effect=fail_after_doubling):
            rejected = rollback_session.act(f"pilot:{final_seat}", {"action_id": "pass"})
        self.assertFalse(rejected.ok)
        self.assertGreaterEqual(len(calls), 2)
        self.assertIn("Injected fault", rejected.summary)
        self.assertEqual(before_hash, authoritative_state_hash(rb_engine.state))
        self.assertEqual(13, rb_engine.state.players["C"].life)
        self.assertEqual(39, rb_engine.state.players["A"].life)

    def test_controller_doubling_zero_and_negative_life_totals(self):
        session = self._session(964260)
        engine = session.engine
        self._start(session)
        for starting, expected in ((0, 0), (-5, -10), (-1, -2), (1, 2)):
            with self.subTest(starting=starting):
                engine.state.players["C"].life = starting
                result = apply_set_life_total(
                    engine,
                    {**CONTROLLER_DOUBLE_EFFECT, "player": "C"},
                    actor="C",
                    operation="set_life_total",
                    reason="Double controller life total",
                )
                self.assertEqual({"C": expected}, result)
                self.assertEqual(expected, engine.state.players["C"].life)

    def test_revival_face_still_reanimates_creature_mv_three_or_less(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H

        session = self._session(964270)
        engine = session.engine
        spell = H.add(self, engine, "Revival // Revenge", seat="C", zone="hand", ref="RR_REVIVAL")
        target = H.add(self, engine, "Ornithopter", seat="C", zone="graveyard", ref="RR_GY_CREATURE")
        self._start(session)
        self._cast_face(session, spell, "Revival", (target.ref,), cost_option="hybrid-2")
        self.assertIsNone(H.resolve(self, session))
        self.assertEqual("battlefield", engine.state.cards[target.object_id].zone)
        self.assertEqual("C", engine.state.cards[target.object_id].controller)
        replayed = H.replay(self, session, load=True)
        self.assertEqual(
            authoritative_state_hash(session.engine.state),
            authoritative_state_hash(replayed.engine.state),
        )
        self._assert_private(session)


if __name__ == "__main__":
    unittest.main()
