"""Focused Rules B4-w3 verification tests (CR 703.4c, 703.4q, 702.37a/c/e/f boundaries)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from common import add_fixture_permanent, keep_all, load_assets, make_session
from quorune.compiled_morph import (
    current_face_down_spell_is_trusted,
    printed_face_down_cast_methods,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.compiler.keyword_nodes import fixed_mana_morph_keyword_node
from quorune.continuous_effect_model import ContinuousEffectDuration
from quorune.continuous_effect_state import (
    ResolutionEffectSource,
    create_resolution_continuous_effect,
)
from quorune.continuous_effects import ContinuousOperation, Layer
from quorune.engine import TURN_STEPS
from quorune.morph import (
    MORPH_CAST_METHOD,
    MORPH_FACE_DOWN_ANNOTATION,
    MORPH_METHOD_ANNOTATION,
    face_down_characteristics,
)
from quorune.record import checkpoint_envelope, replay_record


class RulesB4w3TbaMorphTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.addClassCleanup(cls.db.close)

    def _session(self, seed: int, *, players: int = 4):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.stack.clear()
        session.commands.clear()
        session.decisions.clear()
        return session

    def _assert_replay_ok(self, session, label: str, *, min_commands: int = 1):
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / label
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertGreaterEqual(replay["commands"], min_commands)

    def test_b4w3_703_4c_untap_tba_simultaneous_no_stack_no_priority_and_replay(self):
        """CR 703.4c — Active player's eligible permanents untap as a stackless, no-priority TBA."""
        session = self._session(703403, players=4)
        engine = session.engine
        state = engine.state

        elig_creature = add_fixture_permanent(
            engine, self.db, seat="A", name="Grizzly Bears", ref="b4w3-untap-bear"
        )
        elig_artifact = add_fixture_permanent(
            engine, self.db, seat="A", name="Sol Ring", ref="b4w3-untap-ring"
        )
        stunned = add_fixture_permanent(
            engine, self.db, seat="A", name="Sol Ring", ref="b4w3-untap-stunned"
        )
        opp_perm = add_fixture_permanent(
            engine, self.db, seat="B", name="Sol Ring", ref="b4w3-untap-opp"
        )
        for perm in (elig_creature, elig_artifact, stunned, opp_perm):
            perm.tapped = True
        stunned.counters["stun"] = 1

        before_event = state.event_sequence
        state.phase_index = TURN_STEPS.index(("beginning", "untap"))
        engine._enter_step()

        # Positive: all eligible active-player permanents untap simultaneously.
        self.assertFalse(elig_creature.tapped)
        self.assertFalse(elig_artifact.tapped)
        # Negative: stunned permanent remains tapped and removes a stun counter;
        # opponent permanent stays tapped.
        self.assertTrue(stunned.tapped)
        self.assertEqual(0, stunned.counters.get("stun", 0))
        self.assertTrue(opp_perm.tapped)
        # TBA timing: no stack item created, no priority granted during untap,
        # advances straight to upkeep where active player gets priority.
        self.assertEqual([], list(state.stack))
        self.assertEqual(("beginning", "upkeep"), (state.phase, state.step))
        self.assertEqual("A", state.priority_player)
        new_events = [e for e in state.events if e.event_id > before_event]
        self.assertFalse(any(e.code == "priority.grant" and e.details.get("step") == "untap" for e in new_events))

        engine.pump()
        session.initial_checkpoint = checkpoint_envelope(state)
        for seat in ("A", "B", "C", "D"):
            self.assertTrue(session.act(f"pilot:{seat}", {"a": "pass"}).ok)
        self.assertEqual(("beginning", "draw"), (state.phase, state.step))
        self._assert_replay_ok(session, "b4w3-703-4c-replay", min_commands=4)

    def test_b4w3_703_4q_step_end_mana_empty_tba_no_stack_no_priority_and_replay(self):
        """CR 703.4q — Unspent mana empties at step end as a stackless, no-priority TBA."""
        session = self._session(703417, players=4)
        engine = session.engine
        state = engine.state

        bear = add_fixture_permanent(
            engine, self.db, seat="A", name="Grizzly Bears", ref="b4w3-mana-bear"
        )
        effect = create_resolution_continuous_effect(
            engine,
            targets=(bear,),
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            duration=ContinuousEffectDuration.UNTIL_END_OF_COMBAT,
            source=ResolutionEffectSource(
                "direct:" + bear.ref,
                bear.object_id,
                bear.logical_object_id,
                bear.ref,
            ),
            operations=(ContinuousOperation("modify_power_toughness", (2, 2)),),
        )
        self.assertIsNotNone(effect)

        state.phase_index = TURN_STEPS.index(("combat", "end_combat"))
        engine._enter_step()
        state.players["A"].mana_pool["R"] = 2
        state.players["B"].mana_pool["U"] = 1
        state.players["C"].mana_pool["G"] = 3
        before_event = state.event_sequence
        engine.pump()
        session.initial_checkpoint = checkpoint_envelope(state)

        # Effect and unspent mana persist during end_combat priority.
        self.assertEqual(4, int(engine._effective_card_data(bear)["power"]))
        self.assertEqual(2, state.players["A"].mana_pool["R"])
        self.assertEqual(1, state.players["B"].mana_pool["U"])
        self.assertEqual(3, state.players["C"].mana_pool["G"])

        for seat in ("A", "B", "C", "D"):
            self.assertTrue(session.act(f"pilot:{seat}", {"a": "pass"}).ok)

        # Emptying occurred synchronously with no stack object before postcombat main.
        self.assertEqual([], list(state.stack))
        self.assertEqual(("postcombat_main", "main"), (state.phase, state.step))
        self.assertEqual("A", state.priority_player)
        self.assertEqual(2, int(engine._effective_card_data(bear)["power"]))
        for seat in ("A", "B", "C", "D"):
            self.assertFalse(any(state.players[seat].mana_pool.values()))

        new_events = [e for e in state.events if e.event_id > before_event]
        empty_events = [e for e in new_events if e.code == "mana.empty"]
        self.assertTrue(empty_events)
        for ev in empty_events:
            self.assertEqual("combat", ev.phase)
            self.assertEqual("end_combat", ev.step)
        self._assert_replay_ok(session, "b4w3-703-4q-replay", min_commands=4)

    def test_b4w3_702_37f_variable_x_morph_classified_residual_and_non_x_preserved(self):
        """CR 702.37f — Ordinary variable {X} face-down costs lower gated on Wave 10 caps."""
        from quorune.morph import VARIABLE_X_FACE_DOWN_METHOD_CAPABILITY_IDS

        for line, method in (
            ("Morph {X}.", "morph"),
            ("Morph {X}{X}{R}.", "morph"),
            ("Megamorph {X}{G}.", "megamorph"),
            ("Disguise {2}{x}{U}.", "disguise"),
        ):
            with self.subTest(line=line):
                residuals = []
                node = fixed_mana_morph_keyword_node(
                    node_id="front:n1",
                    line=line,
                    material_line=line,
                    span=SourceSpan(start=0, end=len(line), line=1),
                    mechanics=(method,),
                    capability_registry=None,
                    capability_profile="commander_review",
                    residuals=residuals,
                )
                self.assertIsNotNone(node)
                self.assertTrue(node.lowerable)
                self.assertFalse(node.exact)
                self.assertEqual(
                    f"{method}-variable-x-face-down-special-action-v1",
                    node.template_id,
                )
                self.assertEqual(1, len(residuals))
                self.assertEqual("dependency_contract", residuals[0].kind)
                self.assertEqual(
                    (f"capability:{VARIABLE_X_FACE_DOWN_METHOD_CAPABILITY_IDS[method]}",),
                    residuals[0].blockers,
                )
                self.assertIn("702.37f", residuals[0].reason)

        # Unsupported variable-{X} symbols keep the explicit variable-X blocker.
        residuals = []
        node = fixed_mana_morph_keyword_node(
            node_id="front:n1",
            line="Morph {X}{W/P}.",
            material_line="Morph {X}{W/P}.",
            span=SourceSpan(start=0, end=15, line=1),
            mechanics=("morph",),
            capability_registry=None,
            capability_profile="commander_review",
            residuals=residuals,
        )
        self.assertIsNotNone(node)
        self.assertFalse(node.lowerable)
        self.assertFalse(node.exact)
        self.assertIsNone(node.template_id)
        self.assertEqual(("mechanic:morph-variable-x-cost",), residuals[0].blockers)
        self.assertIn("702.37f", residuals[0].reason)

        # Non-variable unsupported costs keep the generic unsupported-cost blocker.
        for line, method in (
            ("Morph {W/P}.", "morph"),
            ("Morph—Sacrifice a creature.", "morph"),
            ("Disguise {S}.", "disguise"),
        ):
            with self.subTest(line=line):
                residuals = []
                node = fixed_mana_morph_keyword_node(
                    node_id="front:n1",
                    line=line,
                    material_line=line,
                    span=SourceSpan(start=0, end=len(line), line=1),
                    mechanics=(method,),
                    capability_registry=None,
                    capability_profile="commander_review",
                    residuals=residuals,
                )
                self.assertIsNotNone(node)
                self.assertFalse(node.lowerable)
                self.assertFalse(node.exact)
                self.assertIsNone(node.template_id)
                self.assertEqual(1, len(residuals))
                self.assertEqual(("mechanic:morph-unsupported-cost",), residuals[0].blockers)

    def test_b4w3_702_37_compiled_morph_rejects_multiface_and_untrusted_copy_override(self):
        """CR 702.37a/c/e — Multiface records and face-bound/copy-overridden spells fail closed."""
        for layout, faces in (
            ("modal_dfc", ({"name": "Front"}, {"name": "Back"})),
            ("transform", ({"name": "Front"}, {"name": "Back"})),
            ("normal", ({"name": "Unexpected"},)),
        ):
            with self.subTest(layout=layout, faces=faces):
                rec = SimpleNamespace(layout=layout, faces=faces, keywords=("Morph", "Disguise"))
                self.assertEqual((), printed_face_down_cast_methods(rec))

        normal_rec = SimpleNamespace(layout="normal", faces=(), keywords=("Morph",))
        self.assertEqual((MORPH_CAST_METHOD,), printed_face_down_cast_methods(normal_rec))

        card = SimpleNamespace(
            object_id="obj-1",
            oracle_id="oid-1",
            zone="stack",
            face_down=True,
            active_face="Front",
            annotations={
                MORPH_METHOD_ANNOTATION: {
                    "schema_version": 1,
                    "kind": MORPH_CAST_METHOD,
                    "spec_fingerprint": "0" * 64,
                },
                MORPH_FACE_DOWN_ANNOTATION: face_down_characteristics(MORPH_CAST_METHOD),
            },
        )
        item = SimpleNamespace(
            kind="spell",
            card_object_id="obj-1",
            chosen_face=None,
            default_destination="battlefield",
            semantic_key="builtin:morph-face-down",
        )
        host = SimpleNamespace(
            state=SimpleNamespace(cards={"obj-1": card}),
            semantics=SimpleNamespace(runtime_handler_programs_for_oracle=lambda *a, **kw: ()),
            card_record=lambda _c: normal_rec,
            semantic_program_is_current_trusted=lambda _p: True,
        )
        self.assertFalse(current_face_down_spell_is_trusted(host, item, card))
        card.active_face = None
        item.chosen_face = "Front"
        self.assertFalse(current_face_down_spell_is_trusted(host, item, card))


if __name__ == "__main__":
    unittest.main()
