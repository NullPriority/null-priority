"""Strict unit tests for Life of the Party (NCC) compiler wire spec and runtime."""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.entity_models import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.life_of_the_party_choices import (
    LifeOfThePartyEtbChoiceHandler,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.life_of_the_party_runtime import (
    LIFE_OF_THE_PARTY_CAPABILITY,
    LIFE_OF_THE_PARTY_NAME,
    LIFE_OF_THE_PARTY_OP,
    LIFE_OF_THE_PARTY_ORACLE_ID,
    LifeOfThePartyEtbIntent,
    bind_life_of_the_party_effect,
    execute_life_of_the_party_intent,
)
from quorune.semantic_runtime.permanent_goad_control import (
    PERMANENT_GOAD_EXPIRES_AT_TURNS_BEGUN,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
FRAGMENT_PATH = REPO_ROOT / "tests" / "fixtures" / "cap-fragments" / "life_of_the_party.json"
DEFAULT_DB = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)


def _card_db() -> CardDatabase:
    db_path = os.environ.get("QUORUNE_CARD_DB") or str(DEFAULT_DB)
    return CardDatabase(db_path)


def _load_fragment_caps() -> tuple[str, ...]:
    data = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    return tuple(cap["id"] for cap in data["capabilities"])


def _make_card(
    object_id: str,
    ref: str,
    controller: str,
    *,
    is_token: bool = False,
    zone: str = "battlefield",
) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=LIFE_OF_THE_PARTY_ORACLE_ID,
        printed_name=LIFE_OF_THE_PARTY_NAME,
        owner=controller,
        controller=controller,
        zone=zone,
        is_token=is_token,
    )


class _FakeHost:
    def __init__(self, cards: list[CardInstance], *, apnap: tuple[str, ...], eliminated: tuple[str, ...] = ()) -> None:
        self.state = SimpleNamespace(
            cards={c.object_id: c for c in cards},
            players={
                seat: SimpleNamespace(lost=False, has_lost=False)
                for seat in apnap
            },
            eliminated_players=set(eliminated),
            turn_sequence=7,
        )
        self._apnap = apnap
        self.logs: list[tuple] = []

    def apnap_order(self) -> tuple[str, ...]:
        return self._apnap

    def _type_parts(self, type_line: str) -> tuple[set[str], set[str], set[str]]:
        if "Creature" in type_line:
            return {"creature"}, {"elemental"}, set()
        return set(), set(), set()

    def _effective_card_data(self, card: CardInstance) -> dict[str, object]:
        return {"type_line": "Creature — Elemental", "name": card.printed_name}

    def _goad_prohibition_source(self, card: CardInstance) -> None:
        return None

    def _log(self, actor: str, event_type: str, message: str, payload: dict, **kwargs: object) -> None:
        self.logs.append((actor, event_type, message, payload, kwargs))


class LifeOfThePartyTests(unittest.TestCase):
    def test_fragment_declaration_shape(self) -> None:
        self.assertTrue(FRAGMENT_PATH.is_file())
        data = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["cards"][0]["name"], LIFE_OF_THE_PARTY_NAME)
        self.assertEqual(data["cards"][0]["oracle_id"], LIFE_OF_THE_PARTY_ORACLE_ID)
        cap_ids = [c["id"] for c in data["capabilities"]]
        self.assertEqual(cap_ids, [LIFE_OF_THE_PARTY_CAPABILITY])

    def test_wire_spec_is_loaded(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        matched = [h for h in handlers if LIFE_OF_THE_PARTY_NAME in h.face_names]
        self.assertEqual(len(matched), 1)
        self.assertIn(LIFE_OF_THE_PARTY_CAPABILITY, matched[0].required_capabilities)

    def test_choice_handler_registered_in_defaults(self) -> None:
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(LIFE_OF_THE_PARTY_OP)
        self.assertIsInstance(handler, LifeOfThePartyEtbChoiceHandler)
        self.assertEqual(handler.operation, LIFE_OF_THE_PARTY_OP)

    def test_runtime_does_not_import_quorune_model(self) -> None:
        runtime_path = REPO_ROOT / "quorune" / "semantic_runtime" / "life_of_the_party_runtime.py"
        tree = ast.parse(runtime_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotEqual(node.module, "model")
                self.assertNotEqual(node.module, "quorune.model")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotEqual(alias.name, "quorune.model")

    def test_life_of_the_party_compile_oracle_card_exact_under_fragment_cap(self) -> None:
        from quorune.rules.capabilities import CapabilityClosure, load_default_capability_registry

        db = _card_db()
        card = db.lookup(LIFE_OF_THE_PARTY_NAME)
        self.assertIsNotNone(card)

        base_registry = load_default_capability_registry()
        baseline = compile_oracle_card(
            card,
            capability_registry=base_registry,
            capability_profile="commander_review",
        )
        self.assertEqual(baseline.status, "partial")
        n3_baseline = baseline.faces[0].nodes[2]
        self.assertFalse(n3_baseline.exact)
        self.assertEqual(n3_baseline.template_id, "life-of-the-party-etb-goad-copies-v1")

        fragment_caps = frozenset(_load_fragment_caps())
        self.assertEqual(fragment_caps, frozenset({LIFE_OF_THE_PARTY_CAPABILITY}))

        class _FragmentOverlayRegistry:
            def __init__(self, base: object, trusted_fragment_caps: frozenset[str]) -> None:
                self._base = base
                self._trusted = trusted_fragment_caps

            def __getattr__(self, name: str) -> object:
                return getattr(self._base, name)

            def closure(self, requested: object, *, profile: str) -> CapabilityClosure:
                req = tuple(str(c) for c in requested)  # type: ignore[union-attr]
                remaining = tuple(c for c in req if c not in self._trusted)
                if not remaining:
                    return CapabilityClosure(
                        requested=req,
                        reachable=req,
                        profile=profile,
                        trusted=True,
                        blockers=(),
                        registry_fingerprint=self._base.fingerprint,  # type: ignore[attr-defined]
                        evidence_fingerprint="fragment-overlay",
                        fingerprint="fragment-overlay",
                    )
                base_closure = self._base.closure(remaining, profile=profile)  # type: ignore[attr-defined]
                merged_reachable = tuple(
                    sorted({*base_closure.reachable, *(c for c in req if c in self._trusted)})
                )
                return CapabilityClosure(
                    requested=req,
                    reachable=merged_reachable,
                    profile=profile,
                    trusted=base_closure.trusted,
                    blockers=base_closure.blockers,
                    registry_fingerprint=base_closure.registry_fingerprint,
                    evidence_fingerprint=base_closure.evidence_fingerprint,
                    fingerprint=base_closure.fingerprint,
                )

        fragment_registry = _FragmentOverlayRegistry(base_registry, fragment_caps)
        ir = compile_oracle_card(
            card,
            capability_registry=fragment_registry,  # type: ignore[arg-type]
            capability_profile="commander_review",
        )
        n3 = ir.faces[0].nodes[2]
        self.assertTrue(n3.exact, f"Expected front:n3 exact under fragment cap, got residuals={ir.faces[0].residuals}")
        self.assertEqual(n3.template_id, "life-of-the-party-etb-goad-copies-v1")
        self.assertEqual(n3.event, "permanent.enter.self")
        self.assertEqual(n3.effects[0]["op"], LIFE_OF_THE_PARTY_OP)
        self.assertEqual(ir.status, "exact", f"Expected full card exact, got status={ir.status} residuals={ir.faces[0].residuals}")

    def test_intent_validation_and_binding(self) -> None:
        with self.assertRaises(SemanticNodeError):
            LifeOfThePartyEtbIntent(actor="", source_ref="o1", stack_ref="s1")
        with self.assertRaises(SemanticNodeError):
            LifeOfThePartyEtbIntent(actor="p1", source_ref="", stack_ref="s1")
        with self.assertRaises(SemanticNodeError):
            LifeOfThePartyEtbIntent(actor="p1", source_ref="o1", stack_ref="")
        with self.assertRaises(SemanticNodeError):
            LifeOfThePartyEtbIntent(actor="p1", source_ref="o1", stack_ref="s1", source_is_token="no")  # type: ignore[arg-type]

        source = _make_card("obj-1", "o1", "p1", is_token=False)
        host = _FakeHost([source], apnap=("p1", "p2", "p3"))
        item = SimpleNamespace(controller="p1", source_ref="o1", ref="s1")

        bound = bind_life_of_the_party_effect(
            host, item, {"op": LIFE_OF_THE_PARTY_OP, "version": 1, "player": "$controller"}
        )
        self.assertIsNotNone(bound)
        assert bound is not None
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "o1")
        self.assertEqual(bound["_stack_ref"], "s1")
        self.assertIs(bound["_source_is_token"], False)

        with self.assertRaises(SemanticNodeError):
            bind_life_of_the_party_effect(
                host, item, {"op": LIFE_OF_THE_PARTY_OP, "version": 99}
            )

        prep = LifeOfThePartyEtbChoiceHandler().prepare(bound, SimpleNamespace(actor="p1"))
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        self.assertIsInstance(prep.preparation_intents[0], LifeOfThePartyEtbIntent)

    def test_etb_nontoken_creates_goaded_token_copies_for_each_opponent(self) -> None:
        source = _make_card("obj-1", "o1", "p1", is_token=False)
        host = _FakeHost([source], apnap=("p1", "p2", "p3", "p4"), eliminated=("p4",))

        captured: dict[str, object] = {}

        def _fake_snapshot(h: object, card: CardInstance) -> dict[str, object]:
            return {"characteristics": {"name": card.printed_name, "type_line": "Creature — Elemental"}}

        def _fake_create_distributed(
            h: _FakeHost,
            creators: tuple[str, ...],
            *,
            token: dict[str, object],
            stack_ref: str,
            reason: str,
            copy_of: str,
            copy_snapshot: dict[str, object],
        ) -> list[str]:
            captured["creators"] = creators
            captured["copy_of"] = copy_of
            captured["stack_ref"] = stack_ref
            refs: list[str] = []
            for idx, seat in enumerate(creators, start=2):
                tok = _make_card(f"tok-{idx}", f"t{idx}", seat, is_token=True)
                h.state.cards[tok.object_id] = tok
                refs.append(tok.ref)
            return refs

        with (
            patch("quorune.token_creation.token_copy_snapshot", side_effect=_fake_snapshot),
            patch("quorune.token_creation.create_distributed_tokens", side_effect=_fake_create_distributed),
        ):
            actor, result = execute_life_of_the_party_intent(
                host,
                LifeOfThePartyEtbIntent(
                    actor="p1",
                    source_ref="o1",
                    stack_ref="s1",
                    source_is_token=False,
                ),
            )

        self.assertEqual(actor, "p1")
        self.assertFalse(result["skipped_token"])
        self.assertEqual(captured["creators"], ("p2", "p3"))
        self.assertEqual(captured["copy_of"], "o1")
        self.assertEqual(result["created_refs"], ("t2", "t3"))
        self.assertEqual(result["goaded_refs"], ("t2", "t3"))

        for oid in ("tok-2", "tok-3"):
            tok = host.state.cards[oid]
            self.assertEqual(len(tok.goaded_by), 1)
            self.assertEqual(tok.goaded_by[0].player, "p1")
            self.assertGreaterEqual(
                tok.goaded_by[0].expires_at_turns_begun,
                PERMANENT_GOAD_EXPIRES_AT_TURNS_BEGUN,
            )

    def test_etb_token_source_does_not_create_copies(self) -> None:
        token_source = _make_card("tok-1", "t1", "p2", is_token=True)
        host = _FakeHost([token_source], apnap=("p1", "p2", "p3"))

        with patch("quorune.token_creation.create_distributed_tokens") as mock_create:
            actor, result = execute_life_of_the_party_intent(
                host,
                LifeOfThePartyEtbIntent(
                    actor="p2",
                    source_ref="t1",
                    stack_ref="s2",
                    source_is_token=True,
                ),
            )

        self.assertEqual(actor, "p2")
        self.assertTrue(result["skipped_token"])
        self.assertEqual(result["created_refs"], ())
        self.assertEqual(result["goaded_refs"], ())
        mock_create.assert_not_called()


if __name__ == "__main__":
    unittest.main()
