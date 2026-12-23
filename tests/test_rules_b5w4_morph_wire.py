"""Focused Rules B5-w4 tests wiring variable-{X} morph/megamorph/disguise (CR 702.37f)."""

from __future__ import annotations

import copy
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from common import ROOT, add_fixture_permanent, keep_all, load_assets, make_session
from quorune.carddb import CardDatabase
from quorune.compiled_morph import (
    compiled_fixed_mana_face_down_method_spec,
    compiled_fixed_mana_morph_spec,
    current_face_down_spell_is_trusted,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.compiler.keyword_nodes import fixed_mana_morph_keyword_node
from quorune.errors import GameRuleError
from quorune.face_up_effect_model import TURN_FACE_UP_EVENT
from quorune.morph import (
    current_morph_turn_up_x,
    DISGUISE_CAST_METHOD,
    face_down_characteristics,
    face_down_method_handler_descriptor,
    FixedManaFaceDownMethodSpec,
    MEGAMORPH_CAST_METHOD,
    MORPH_CAST_METHOD,
    MORPH_FACE_DOWN_ANNOTATION,
    MORPH_METHOD_ANNOTATION,
    MORPH_TURN_UP_X_ANNOTATION,
    morph_face_down_annotation,
    TURN_UP_ANNOUNCED_X_FIELD,
    VARIABLE_X_DISGUISE_CAPABILITY_ID,
    VARIABLE_X_DISGUISE_HANDLER_ID,
    VARIABLE_X_MEGAMORPH_CAPABILITY_ID,
    VARIABLE_X_MEGAMORPH_HANDLER_ID,
    VARIABLE_X_MORPH_CAPABILITY_ID,
    VARIABLE_X_MORPH_HANDLER_ID,
    VariableXFaceDownMethodSpec,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.morph_actions import (
    build_turn_face_up_offer,
    build_turn_face_up_offers,
    commit_turn_face_up,
)
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


FIXTURE_PATH = ROOT / "tests" / "fixtures" / "morph-rules-cards.json"
WARBREAK_ORACLE_ID = "40e5c7fe-4d7a-41c0-8b90-ea0b46a01c9d"


def _mark_face_down(card, spec) -> None:
    card.face_down = True
    card.annotations[MORPH_FACE_DOWN_ANNOTATION] = copy.deepcopy(
        face_down_characteristics(spec.method)
    )
    card.annotations[MORPH_METHOD_ANNOTATION] = morph_face_down_annotation(spec)


def _admitted_program(handlers):
    return SimpleNamespace(handlers=tuple(handlers))


def _fake_morph_host(record, programs, *, trusted=True, admitted=True):
    return SimpleNamespace(
        semantics=SimpleNamespace(
            runtime_handler_programs_for_oracle=lambda oid, active_zone=None, event=None: (
                tuple(programs) if oid == record.oracle_id else ()
            )
        ),
        card_db=SimpleNamespace(by_oracle_id=lambda _oid: record),
        card_record=lambda _card: record,
        semantic_program_is_current_trusted=lambda _program: trusted,
        _admitted=admitted,
    )


class RulesB5w4VariableXMorphWireTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.rules.capabilities import CapabilityRegistry, read_capability_registry_document
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        excluded = {
            VARIABLE_X_MORPH_CAPABILITY_ID,
            VARIABLE_X_MEGAMORPH_CAPABILITY_ID,
            VARIABLE_X_DISGUISE_CAPABILITY_ID,
        }
        while True:
            added = {
                row["id"]
                for row in raw["capabilities"]
                if row["id"] not in excluded and excluded.intersection(row.get("dependencies", ()))
            }
            if not added:
                break
            excluded |= added
        raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] not in excluded]
        default_reg = load_default_capability_registry()
        cls.capabilities = CapabilityRegistry(raw)
        cls.capabilities.mark_evidence_verified(default_reg.evidence_fingerprint)
        cls.temporary = tempfile.TemporaryDirectory()
        db_path = Path(cls.temporary.name) / "morph-wire.sqlite3"
        build_fixture_database([FIXTURE_PATH], db_path)
        cls.db = CardDatabase(db_path)

    tearDownClass = native_database_teardown()

    def test_compiler_lowers_variable_x_morph_megamorph_and_disguise(self):
        """CR 702.37f — Variable-{X} lines lower to typed descriptors gated on Wave 10 caps."""
        cases = (
            (
                "Morph {X}{X}{R}.",
                MORPH_CAST_METHOD,
                "morph-variable-x-face-down-special-action-v1",
                VARIABLE_X_MORPH_HANDLER_ID,
                VARIABLE_X_MORPH_CAPABILITY_ID,
                "morph",
                2,
                (),
            ),
            (
                "Megamorph {X}{G}.",
                MEGAMORPH_CAST_METHOD,
                "megamorph-variable-x-face-down-special-action-v1",
                VARIABLE_X_MEGAMORPH_HANDLER_ID,
                VARIABLE_X_MEGAMORPH_CAPABILITY_ID,
                "face_down_method",
                1,
                ("turn_face_up_counter_placement",),
            ),
            (
                "Disguise {2}{x}{U}.",
                DISGUISE_CAST_METHOD,
                "disguise-variable-x-face-down-special-action-v1",
                VARIABLE_X_DISGUISE_HANDLER_ID,
                VARIABLE_X_DISGUISE_CAPABILITY_ID,
                "face_down_method",
                1,
                ("face_down_ward",),
            ),
        )
        for line, method, template_id, handler_id, cap_id, payload_field, x_symbols, extra_cov in cases:
            with self.subTest(line=line):
                residuals = []
                node = fixed_mana_morph_keyword_node(
                    node_id="front:n1",
                    line=line,
                    material_line=line,
                    span=SourceSpan(start=0, end=len(line), line=1),
                    mechanics=(method,),
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                    residuals=residuals,
                )
                self.assertIsNotNone(node)
                self.assertTrue(node.lowerable)
                # Wave 10 capability registration has not happened yet, so remain blocked/non-exact.
                self.assertFalse(node.exact)
                self.assertEqual(template_id, node.template_id)
                self.assertEqual((cap_id,), node.capability_dependencies)
                self.assertEqual(1, len(node.handlers))
                descriptor = node.handlers[0]
                self.assertEqual(handler_id, descriptor["handler_id"])
                self.assertEqual(4, descriptor[payload_field]["schema_version"])
                self.assertEqual(x_symbols, descriptor[payload_field]["x_symbols"])
                for cov in (
                    "face_down_cast",
                    "face_down_characteristics",
                    "turn_face_up_special_action",
                    *extra_cov,
                ):
                    self.assertIn(cov, node.runtime_coverage)
                self.assertEqual(1, len(residuals))
                self.assertEqual("dependency_contract", residuals[0].kind)
                self.assertEqual((f"capability:missing:{cap_id}",), residuals[0].blockers)
                self.assertNotIn("mechanic:morph-variable-x-cost", residuals[0].blockers)

        # Unsupported variable-X hybrids/Phyrexian/snow stay unlowerable with explicit blocker.
        for line, method in (
            ("Morph {X}{W/P}.", MORPH_CAST_METHOD),
            ("Disguise {X}{S}.", DISGUISE_CAST_METHOD),
            ("Megamorph {X}{W/U}.", MEGAMORPH_CAST_METHOD),
        ):
            with self.subTest(unsupported_x=line):
                residuals = []
                node = fixed_mana_morph_keyword_node(
                    node_id="front:n1",
                    line=line,
                    material_line=line,
                    span=SourceSpan(start=0, end=len(line), line=1),
                    mechanics=(method,),
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                    residuals=residuals,
                )
                self.assertFalse(node.lowerable)
                self.assertFalse(node.exact)
                self.assertIsNone(node.template_id)
                self.assertEqual(("mechanic:morph-variable-x-cost",), residuals[0].blockers)

        # Non-variable unsupported costs stay unlowerable with generic unsupported-cost blocker.
        residuals = []
        node = fixed_mana_morph_keyword_node(
            node_id="front:n1",
            line="Morph—Sacrifice a creature.",
            material_line="Morph—Sacrifice a creature.",
            span=SourceSpan(start=0, end=27, line=1),
            mechanics=(MORPH_CAST_METHOD,),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            residuals=residuals,
        )
        self.assertFalse(node.lowerable)
        self.assertIsNone(node.template_id)
        self.assertEqual(("mechanic:morph-unsupported-cost",), residuals[0].blockers)

    def test_compiled_morph_queries_variable_x_registry_and_fails_closed(self):
        """CR 702.37f — compiled_morph resolves variable-{X} specs with admission & copy gates."""
        for method, cost in (
            (MORPH_CAST_METHOD, "{X}{X}{R}"),
            (MEGAMORPH_CAST_METHOD, "{X}{G}"),
            (DISGUISE_CAST_METHOD, "{2}{X}{U}"),
        ):
            with self.subTest(method=method):
                spec = VariableXFaceDownMethodSpec.from_cost(cost, method=method)
                descriptor = face_down_method_handler_descriptor(spec)
                record = SimpleNamespace(
                    oracle_id=f"oid-{method}",
                    layout="normal",
                    faces=(),
                    keywords=(method.title(),),
                )
                card = SimpleNamespace(
                    object_id=f"obj-{method}",
                    oracle_id=record.oracle_id,
                    zone="stack",
                    face_down=True,
                    active_face=None,
                    annotations={},
                )
                _mark_face_down(card, spec)
                program = _admitted_program([descriptor])
                host = _fake_morph_host(record, [program])
                host.state = SimpleNamespace(cards={card.object_id: card})

                with mock.patch(
                    "quorune.compiled_morph.program_has_complete_card_program_admission",
                    return_value=True,
                ):
                    resolved = compiled_fixed_mana_face_down_method_spec(
                        host, card, method=method
                    )
                    self.assertEqual(spec, resolved)
                    if method == MORPH_CAST_METHOD:
                        self.assertEqual(spec, compiled_fixed_mana_morph_spec(host, card))
                    item = SimpleNamespace(
                        kind="spell",
                        card_object_id=card.object_id,
                        chosen_face=None,
                        default_destination="battlefield",
                        semantic_key=f"builtin:{method}-face-down",
                    )
                    self.assertTrue(current_face_down_spell_is_trusted(host, item, card))

                    # Copy override rejected on printed query boundary.
                    copied = copy.copy(card)
                    copied.annotations = {
                        **card.annotations,
                        "copy_overrides": {"oracle_id": "oid-other"},
                    }
                    self.assertIsNone(
                        compiled_fixed_mana_face_down_method_spec(
                            host, copied, method=method, use_copiable_source=False
                        )
                    )

                    # Ambiguous duplicate descriptor across fixed + variable registries fails closed.
                    fixed_desc = face_down_method_handler_descriptor(
                        FixedManaFaceDownMethodSpec.from_cost("{2}", method=method)
                    )
                    dup_host = _fake_morph_host(
                        record, [_admitted_program([descriptor, fixed_desc])]
                    )
                    self.assertIsNone(
                        compiled_fixed_mana_face_down_method_spec(
                            dup_host, card, method=method
                        )
                    )

                    # Untrusted program fails closed.
                    untrusted_host = _fake_morph_host(record, [program], trusted=False)
                    self.assertIsNone(
                        compiled_fixed_mana_face_down_method_spec(
                            untrusted_host, card, method=method
                        )
                    )

                # Incomplete card program admission fails closed.
                with mock.patch(
                    "quorune.compiled_morph.program_has_complete_card_program_admission",
                    return_value=False,
                ):
                    self.assertIsNone(
                        compiled_fixed_mana_face_down_method_spec(
                            host, card, method=method
                        )
                    )

    def test_warbreak_trumpeter_live_turn_up_via_compiled_morph_and_variable_x_registry(self):
        """CR 702.37f, 400.7 — Live Warbreak Trumpeter turn-up uses real compiled_morph lookup."""
        record = self.db.by_oracle_id(WARBREAK_ORACLE_ID)
        ir = compile_oracle_card(
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        morph_node = next(n for n in ir.faces[0].nodes if "morph" in n.mechanics)
        self.assertTrue(morph_node.lowerable)
        self.assertFalse(morph_node.exact)
        self.assertEqual(
            "morph-variable-x-face-down-special-action-v1",
            morph_node.template_id,
        )
        self.assertEqual((VARIABLE_X_MORPH_CAPABILITY_ID,), morph_node.capability_dependencies)
        descriptor = morph_node.handlers[0]
        self.assertEqual(VARIABLE_X_MORPH_HANDLER_ID, descriptor["handler_id"])

        expected_spec = VariableXFaceDownMethodSpec.from_cost("{X}{X}{R}")
        db, mishra, zimone = load_assets()
        try:
            session = make_session(db, mishra, zimone, players=4, seed=702377, auto_pass_empty=False)
            keep_all(session)
            engine = session.engine
            state = engine.state
            engine.permissions.invalidate_current()
            state.pending_decision = None
            state.stack.clear()

            card = add_fixture_permanent(engine, self.db, seat="A", name="Warbreak Trumpeter", ref="b5w4-wt-1")
            state.timestamp_sequence = max(state.timestamp_sequence, card.zone_timestamp)
            _mark_face_down(card, expected_spec)
            state.players["A"].mana_pool["R"] = 1
            state.players["A"].mana_pool["C"] = 4

            program = _admitted_program([descriptor])
            orig_runtime_programs = engine.semantics.runtime_handler_programs_for_oracle
            orig_trusted = engine.semantic_program_is_current_trusted
            orig_dispatch = engine._dispatch_semantic_event
            dispatched: list[tuple[str, dict, int | None]] = []

            def fake_runtime_programs(oid, active_zone=None, event=None):
                if oid == WARBREAK_ORACLE_ID and event == "morph.action" and active_zone == "all":
                    return (program,)
                return orig_runtime_programs(oid, active_zone=active_zone, event=event)

            def fake_trusted(prog):
                if prog is program:
                    return True
                return orig_trusted(prog)

            def spy_dispatch(event, context, **kwargs):
                if event == TURN_FACE_UP_EVENT:
                    dispatched.append((event, dict(context), current_morph_turn_up_x(card)))
                return orig_dispatch(event, context, **kwargs)

            orig_by_oracle_id = engine.card_db.by_oracle_id
            orig_require_oracle_id = engine.card_db.require_oracle_id
            with mock.patch.object(
                engine, "card_record",
                side_effect=lambda c: record if c.oracle_id == WARBREAK_ORACLE_ID else orig_by_oracle_id(c.oracle_id),
            ), mock.patch.object(
                engine.card_db, "by_oracle_id",
                side_effect=lambda oid: record if oid == WARBREAK_ORACLE_ID else orig_by_oracle_id(oid),
            ), mock.patch.object(
                engine.card_db, "require_oracle_id",
                side_effect=lambda oid: record if oid == WARBREAK_ORACLE_ID else orig_require_oracle_id(oid),
            ), mock.patch.object(
                engine.semantics, "runtime_handler_programs_for_oracle", side_effect=fake_runtime_programs
            ), mock.patch.object(
                engine, "semantic_program_is_current_trusted", side_effect=fake_trusted
            ), mock.patch(
                "quorune.compiled_morph.program_has_complete_card_program_admission",
                return_value=True,
            ), mock.patch.object(
                engine, "_dispatch_semantic_event", side_effect=spy_dispatch
            ):
                # NO mock on morph_actions._eligible_spec: flows through real compiled_morph lookup!
                self.assertEqual(expected_spec, compiled_fixed_mana_morph_spec(engine, card))
                self.assertIsNone(build_turn_face_up_offer(engine, "A", card))

                offers = build_turn_face_up_offers(engine, "A", card, max_x=3)
                self.assertEqual(3, len(offers))
                self.assertEqual(
                    [(0, 0), (1, 2), (2, 4)],
                    [(o.to_dict()["x"], o.to_dict()["requirements"]["GENERIC"]) for o in offers],
                )
                offer_x2 = build_turn_face_up_offer(engine, "A", card, announced_x=2)
                self.assertIsNotNone(offer_x2)

                # Missing X fails closed.
                with self.assertRaises(GameRuleError):
                    commit_turn_face_up(engine, seat="A", response={"card": card.ref})

                # Tampered X against quoted fingerprint fails closed.
                with self.assertRaises(GameRuleError):
                    commit_turn_face_up(
                        engine,
                        seat="A",
                        response={
                            "card": card.ref,
                            "x": 1,
                            "expiry_revision": offer_x2.expiry_revision,
                            "proposal_fingerprint": offer_x2.fingerprint,
                        },
                    )
                self.assertTrue(card.face_down)

                # Valid stackless turn-up with X=2 pays {4}{R}, binds X, and dispatches announced_x=2.
                commit_turn_face_up(
                    engine,
                    seat="A",
                    response={
                        "card": card.ref,
                        "x": 2,
                        "expiry_revision": offer_x2.expiry_revision,
                        "proposal_fingerprint": offer_x2.fingerprint,
                    },
                )

                self.assertFalse(card.face_down)
                self.assertEqual([], list(state.stack))
                self.assertEqual(0, state.players["A"].mana_pool.get("R", 0))
                self.assertEqual(0, state.players["A"].mana_pool.get("C", 0))
                self.assertEqual(2, current_morph_turn_up_x(card))
                self.assertEqual(1, len(dispatched))
                self.assertEqual(2, dispatched[0][1][TURN_UP_ANNOUNCED_X_FIELD])
                self.assertEqual(2, dispatched[0][2])

                ZoneTransitionOwner(engine).move_card(card.object_id, "graveyard", reason="b5w4_zone_reset")
                self.assertNotIn(MORPH_TURN_UP_X_ANNOTATION, card.annotations)
                self.assertIsNone(current_morph_turn_up_x(card))
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
