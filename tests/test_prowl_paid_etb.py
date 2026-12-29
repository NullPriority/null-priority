"""Neutral mechanic tests for alternative-cost-paid self-entry draw triggers.

Covers CR 121.1, CR 400.7, CR 603.4, and CR 702.76a across:
- positive prowl-paid ETB draw (and generalized spectacle / freerunning / draw N)
- negative normal-cast, forged options, kicker flags, non-cast entries, malformed wordings
- interaction (counterspell, bounce while trigger on stack, recast, blink, spell copy, mismatch)
- multiplayer (4-seat isolation, eliminated combat recipient, wrong-actor rejection)
- privacy (private draw redaction across opponent packets)
- rollback (authoritative_state_hash restoration on fault and rejected cast)
- replay (JSON round-trip and session replay(load=True))
- mutation (inverted paid bit, bypassed origin check, bypassed incarnation check)
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_public_alternative_costs import (
    compile_fixed_public_alternative_cost,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.compiler.prowl_paid_etb_templates import (
    alt_cost_paid_etb_draw_template,
    parse_alt_cost_paid_etb_draw,
    prowl_paid_etb_trigger_node,
)
from quorune.continuous_effect_values import ContinuousObjectIdentity
from quorune.damage import (
    recipient_snapshot,
    resolve_damage_batch,
    source_snapshot,
)
from quorune.damage_values import DamageProposal
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.public_alternative_costs import (
    COMBAT_DAMAGE_HISTORY_MARKER,
    FixedPublicAlternativeCondition,
    FixedPublicAlternativeConditionKind,
    fixed_public_alternative_condition_met,
)
from quorune.record import authoritative_state_hash
from quorune.rules import prowl_paid_etb as owner
from quorune.rules.capabilities import (
    CapabilityClosure,
    load_default_capability_registry,
)
from quorune.semantics import SemanticProgram, SemanticRegistry
from quorune.turn_history_model import TurnHistoryEvent
from quorune.zone_transition_model import ZoneDepartureSnapshot
from scripts.build_test_database import build_fixture_database


COMPLETE_PROVENANCE = {
    "requires_complete_card_program": True,
    "card_program_admission": {
        "schema_version": 1,
        "oracle_ir_status": "exact",
        "material_residual_count": 0,
    },
    "template_id": owner.TEMPLATE,
    "source_oracle_hash": "0" * 64,
    "source_rulings_hash": "1" * 64,
    "authored_by": "test-suite",
    "review_status": "reviewed",
}

EXACT_LINE = "When this creature enters, if its prowl cost was paid, draw a card."
PROWL_TEXT = (
    "Flying\n"
    "Prowl {2}{U} (You may cast this for its prowl cost if you dealt combat damage "
    "to a player this turn with a Faerie or Rogue.)\n"
    f"{EXACT_LINE}"
)

_LEGAL = {"commander": "legal", "legacy": "legal", "vintage": "legal", "modern": "legal"}


def _synthetic_card(
    *,
    oracle_id: str,
    name: str,
    mana_cost: str,
    cmc: float,
    type_line: str,
    oracle_text: str,
    colors: list[str] | None = None,
    color_identity: list[str] | None = None,
    power: str | None = None,
    toughness: str | None = None,
    keywords: list[str] | None = None,
    produced_mana: list[str] | None = None,
) -> dict:
    return {
        "oracle_id": oracle_id,
        "name": name,
        "mana_cost": mana_cost,
        "cmc": cmc,
        "type_line": type_line,
        "oracle_text": oracle_text,
        "colors": colors or [],
        "color_identity": color_identity or [],
        "power": power,
        "toughness": toughness,
        "loyalty": None,
        "defense": None,
        "keywords": keywords or [],
        "produced_mana": produced_mana or [],
        "layout": "normal",
        "legalities": dict(_LEGAL),
        "released_at": "2026-01-01",
    }


FIXTURE_CARDS = {
    "schema_version": 1,
    "cards": [
        _synthetic_card(
            oracle_id="10000000-0000-4000-8000-000000000001",
            name="Generic Unit Commander",
            mana_cost="{2}{U}{B}",
            cmc=4.0,
            type_line="Legendary Creature — Rogue",
            oracle_text="",
            colors=["U", "B"],
            color_identity=["U", "B"],
            power="2",
            toughness="3",
        ),
        _synthetic_card(
            oracle_id="10000000-0000-4000-8000-000000000002",
            name="Generic Unit Island",
            mana_cost="",
            cmc=0.0,
            type_line="Basic Land — Island",
            oracle_text="({T}: Add {U}.)",
            color_identity=["U"],
            produced_mana=["U"],
        ),
        _synthetic_card(
            oracle_id="10000000-0000-4000-8000-000000000003",
            name="Generic Unit Prowl Rogue",
            mana_cost="{3}{U}",
            cmc=4.0,
            type_line="Creature — Faerie Rogue",
            oracle_text=PROWL_TEXT,
            colors=["U"],
            color_identity=["U"],
            power="3",
            toughness="1",
            keywords=["Flying", "Prowl"],
        ),
        _synthetic_card(
            oracle_id="10000000-0000-4000-8000-000000000004",
            name="Generic Unit Attacker Rogue",
            mana_cost="{1}{U}",
            cmc=2.0,
            type_line="Creature — Rogue",
            oracle_text="",
            colors=["U"],
            color_identity=["U"],
            power="1",
            toughness="1",
        ),
        _synthetic_card(
            oracle_id="10000000-0000-4000-8000-000000000005",
            name="Generic Unit Filler Artifact",
            mana_cost="{1}",
            cmc=1.0,
            type_line="Artifact",
            oracle_text="",
        ),
        _synthetic_card(
            oracle_id="10000000-0000-4000-8000-000000000006",
            name="Generic Unit Counter Spell",
            mana_cost="{U}{U}",
            cmc=2.0,
            type_line="Instant",
            oracle_text="Counter target spell.",
            colors=["U"],
            color_identity=["U"],
        ),
        _synthetic_card(
            oracle_id="10000000-0000-4000-8000-000000000007",
            name="Generic Unit Bounce Spell",
            mana_cost="{U}",
            cmc=1.0,
            type_line="Instant",
            oracle_text="Return target creature to its owner's hand.",
            colors=["U"],
            color_identity=["U"],
        ),
        _synthetic_card(
            oracle_id="10000000-0000-4000-8000-000000000008",
            name="Generic Unit Spectacle Rogue",
            mana_cost="{3}{B}",
            cmc=4.0,
            type_line="Creature — Rogue",
            oracle_text=(
                "Spectacle {1}{B}\n"
                "When this creature enters, if its spectacle cost was paid, draw two cards."
            ),
            colors=["B"],
            color_identity=["B"],
            power="2",
            toughness="2",
            keywords=["Spectacle"],
        ),
    ],
    "rulings": [],
}


def _trusted_registry_with_cap(base):
    """Test-only registry wrapper that marks ``owner.CAPABILITY`` trusted."""

    class _Overlay:
        def closure(self, capabilities, *, profile="commander_review"):
            deps = tuple(capabilities)
            remaining = tuple(c for c in deps if c != owner.CAPABILITY)
            base_closure = base.closure(remaining, profile=profile) if remaining else None
            if owner.CAPABILITY not in deps:
                return base_closure
            reachable = tuple(
                dict.fromkeys((*(base_closure.reachable if base_closure else ()), owner.CAPABILITY))
            )
            blockers = base_closure.blockers if base_closure else ()
            return CapabilityClosure(
                requested=deps,
                reachable=reachable,
                profile=profile,
                trusted=not blockers,
                blockers=blockers,
                registry_fingerprint=base_closure.registry_fingerprint if base_closure else "a" * 64,
                evidence_fingerprint=base_closure.evidence_fingerprint if base_closure else "b" * 64,
                fingerprint="f" * 64,
            )

    return _Overlay()


def _make_consumer_program(method: str = "prowl", count: int = 1, registry=None, **overrides):
    deps = list(overrides.pop("capability_dependencies", owner.DEPENDENCIES))
    closure = overrides.pop("capability_closure", None)
    if closure is None and deps:
        base_reg = registry if registry is not None else _trusted_registry_with_cap(load_default_capability_registry())
        closure = base_reg.closure(deps, profile="commander_review").to_dict()
    defaults = {
        "key": f"test:alt-cost-paid-entry:{method}:{count}",
        "oracle_id": "10000000-0000-4000-8000-000000000003",
        "ability_id": "front:n3",
        "version": 1,
        "label": "Alt cost paid entry draw",
        "active_zone": owner.ACTIVE_ZONE,
        "event": owner.EVENT,
        "event_condition": owner.alt_cost_entry_condition(method),
        "effects": [owner.alt_cost_paid_draw_effect(count)],
        "handlers": [],
        "target_schema": None,
        "cost_schema": None,
        "trigger_limit": None,
        "destination": None,
        "trust_level": "trusted",
        "requires_arbiter": False,
        "capability_dependencies": deps,
        "capability_closure": closure,
        "coverage": [owner.MECHANIC],
        "tests": ["tests.test_prowl_paid_etb"],
        "provenance": deepcopy(COMPLETE_PROVENANCE),
    }
    defaults.update(overrides)
    return SemanticProgram(**defaults)


class ProwlPaidEtbUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def test_template_parses_prowl_generalizations_and_self_names(self) -> None:
        cases = (
            (EXACT_LINE, "Generic Unit Prowl Rogue", "prowl", 1),
            (
                "When this creature enters, if its prowl cost was paid, you draw two cards.",
                "Generic Unit Prowl Rogue",
                "prowl",
                2,
            ),
            (
                "When this permanent enters, if its spectacle cost was paid, draw 3 cards.",
                "Generic Unit Spectacle Rogue",
                "spectacle",
                3,
            ),
            (
                "When this creature enters, if its freerunning cost was paid, draw a card.",
                "Generic Unit Attacker Rogue",
                "freerunning",
                1,
            ),
            (
                "When Generic Unit Prowl Rogue enters, if its prowl cost was paid, draw a card.",
                "Generic Unit Prowl Rogue",
                "prowl",
                1,
            ),
        )
        for text, name, expected_method, expected_count in cases:
            with self.subTest(text=text):
                spec = parse_alt_cost_paid_etb_draw(text, card_name=name)
                self.assertIsNotNone(spec)
                self.assertEqual(spec.method, expected_method)
                self.assertEqual(spec.count, expected_count)
                compiled = alt_cost_paid_etb_draw_template(text, card_name=name)
                self.assertIsNotNone(compiled)
                tmpl, effects, target_schema, mechanics = compiled
                self.assertEqual(tmpl, owner.TEMPLATE)
                self.assertEqual(effects, (owner.alt_cost_paid_draw_effect(expected_count),))
                self.assertIsNone(target_schema)
                self.assertIn(owner.MECHANIC, mechanics)

        # Blocked capability honestly gates the node as lowerable but exact=False.
        class _BlockedOverlay:
            def __init__(self, base):
                self._base = base

            def closure(self, capabilities, *, profile="commander_review"):
                base_closure = self._base.closure(capabilities, profile=profile)
                blockers = tuple(dict.fromkeys((*base_closure.blockers, f"untrusted:{owner.CAPABILITY}")))
                return CapabilityClosure(
                    requested=base_closure.requested,
                    reachable=base_closure.reachable,
                    profile=profile,
                    trusted=False,
                    blockers=blockers,
                    registry_fingerprint=base_closure.registry_fingerprint,
                    evidence_fingerprint=base_closure.evidence_fingerprint,
                    fingerprint=base_closure.fingerprint,
                )

        residuals = []
        node = prowl_paid_etb_trigger_node(
            node_id="front:n3",
            line=EXACT_LINE,
            material_line=EXACT_LINE,
            span=SourceSpan(0, len(EXACT_LINE), 3),
            card_name="Generic Unit Prowl Rogue",
            capability_registry=_BlockedOverlay(self.registry),
            capability_profile="commander_review",
            residuals=residuals,
        )
        self.assertIsNotNone(node)
        self.assertTrue(node.lowerable)
        self.assertFalse(node.exact)
        self.assertIn(owner.CAPABILITY, node.capability_dependencies)
        self.assertEqual(owner.alt_cost_entry_condition("prowl"), node.event_condition)
        self.assertTrue(residuals)

        # With the trusted default registry, the exact same node compiles exact=True.
        trusted_residuals = []
        trusted_node = prowl_paid_etb_trigger_node(
            node_id="front:n3",
            line=EXACT_LINE,
            material_line=EXACT_LINE,
            span=SourceSpan(0, len(EXACT_LINE), 3),
            card_name="Generic Unit Prowl Rogue",
            trusted_mechanics=frozenset({
                "cr-603-handling-triggered-abilities",
                "cr-121-drawing-a-card",
                "fixed-typed-event-effect-trigger",
                owner.MECHANIC,
            }),
            capability_registry=self.registry,
            capability_profile="commander_review",
            residuals=trusted_residuals,
        )
        self.assertIsNotNone(trusted_node)
        self.assertTrue(trusted_node.lowerable)
        self.assertTrue(trusted_node.exact, trusted_residuals)
        self.assertEqual(trusted_residuals, [])

    def test_template_fails_closed_on_malformed_and_nearby_unsupported_wordings(self) -> None:
        rejected = (
            "When this creature enters, if its surge cost was paid, draw a card.",
            "When this creature enters, if its madness cost was paid, draw a card.",
            "When this creature enters, if its blitz cost was paid, draw a card.",
            "When this creature enters, if its additional cost was paid, draw a card.",
            "When this creature enters, if it was kicked, draw a card.",
            "When this creature enters, if its prowl cost wasn't paid, draw a card.",
            "When this creature enters, if you paid its prowl cost, draw a card.",
            "When this creature enters, if its prowl cost was paid, draw X cards.",
            "When this creature enters, if its prowl cost was paid, draw 0 cards.",
            "When this creature enters, if its prowl cost was paid, you may draw a card.",
            "When this creature enters, if its prowl cost was paid, target player draws a card.",
            "When this creature enters, if its prowl cost was paid, draw a card, then discard a card.",
            "When this creature enters, if its prowl cost was paid, draw a card and gain 1 life.",
            "When this creature enters, if its prowl cost was paid, draw a card. Otherwise, lose 1 life.",
            "When this creature enters, if its prowl cost was paid, draw a cards.",
            "When this creature enters, if its prowl cost was paid, draw two card.",
            "When another creature enters, if its prowl cost was paid, draw a card.",
            "When this creature dies, if its prowl cost was paid, draw a card.",
            "When Other Name enters, if its prowl cost was paid, draw a card.",
            "When this creature enters, draw a card.",
            "When this creature enters, if its prowl cost was paid, discard a card.",
        )
        for text in rejected:
            with self.subTest(text=text):
                self.assertIsNone(
                    parse_alt_cost_paid_etb_draw(text, card_name="Generic Unit Prowl Rogue")
                )
                self.assertIsNone(
                    alt_cost_paid_etb_draw_template(text, card_name="Generic Unit Prowl Rogue")
                )

    def test_pinned_db_exact_line_currently_residual_and_matches_template(self) -> None:
        db_path = resolve_pinned_card_db()
        if not db_path.exists():
            self.skipTest(f"Card DB not present: {db_path}")
        con = sqlite3.connect(db_path)
        try:
            has_cards = con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cards'"
            ).fetchone()
            if not has_cards:
                self.skipTest(f"Card DB lacks cards table: {db_path}")
            row = con.execute(
                "SELECT name FROM cards WHERE oracle_text LIKE ? LIMIT 1",
                (f"%{EXACT_LINE}%",),
            ).fetchone()
        finally:
            con.close()
        if row is None:
            self.skipTest(f"Target prowl ETB card absent from DB: {db_path}")
        with CardDatabase(db_path) as db:
            record = db.lookup(row[0])
        baseline = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", baseline.status)
        self.assertEqual((), baseline.material_residuals)
        self.assertIsNotNone(parse_alt_cost_paid_etb_draw(EXACT_LINE, card_name=record.name))

    def test_fact_and_receipt_roundtrip_immutability_and_strict_validation(self) -> None:
        fact = owner.AltCostPaidFact("prowl", True, "{2}{U}")
        self.assertEqual(fact, owner.AltCostPaidFact.from_dict(json.loads(json.dumps(fact.to_dict()))))
        self.assertTrue(fact.satisfies("prowl"))
        self.assertFalse(fact.satisfies("spectacle"))
        with self.assertRaises(FrozenInstanceError):
            fact.paid = False  # type: ignore[misc]

        for bad in (
            {"schema_version": True},
            {"schema_version": 2},
            {"paid": 1},
            {"paid": "true"},
            {"method": "surge"},
            {"method": "kicker"},
            {"extra": 1},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    owner.AltCostPaidFact.from_dict({**fact.to_dict(), **bad})

        source = ContinuousObjectIdentity("obj-1", "obj-1@3")
        receipt = owner.AltCostEntryReceipt(source, fact, "obj-1@2")
        self.assertEqual(
            receipt,
            owner.AltCostEntryReceipt.from_dict(json.loads(json.dumps(receipt.to_dict()))),
        )
        occurrence = SimpleNamespace(
            alt_cost_entry_receipt=receipt.to_dict(),
            destination="battlefield",
            origin="stack",
            object_id="obj-1",
            current_logical_object_id="obj-1@3",
            previous_logical_object_id="obj-1@2",
        )
        self.assertEqual(receipt.to_dict(), dict(owner.validated_alt_cost_entry_occurrence(occurrence)))
        event_ctx = owner.alt_cost_entry_event_context(occurrence)
        self.assertEqual("prowl", event_ctx[owner.ENTRY_CONDITION_FIELD])
        self.assertTrue(
            owner.alt_cost_entry_condition_holds(
                owner.alt_cost_entry_condition("prowl"),
                {**event_ctx, "from": "stack"},
                source=source,
            )
        )

        # Reject non-stack origin, stale incarnation, wrong object id, missing stack id when paid.
        for field, value in (
            ("origin", "exile"),
            ("origin", "graveyard"),
            ("origin", "hand"),
            ("current_logical_object_id", "obj-1@4"),
            ("previous_logical_object_id", "obj-1@1"),
            ("previous_logical_object_id", "obj-1@3"),
            ("destination", "graveyard"),
        ):
            with self.subTest(field=field, value=value):
                with self.assertRaises(ValueError):
                    owner.validated_alt_cost_entry_occurrence(
                        SimpleNamespace(**{**vars(occurrence), field: value})
                    )
        with self.assertRaises(ValueError):
            owner.AltCostEntryReceipt(source, fact, None)
        with self.assertRaises(ValueError):
            owner.AltCostEntryReceipt(source, fact, "obj-1@3")
        with self.assertRaises(ValueError):
            owner.AltCostEntryReceipt(source, fact, "other-obj@2")

    def test_fact_from_option_uses_only_typed_spec_never_option_id_or_kicker(self) -> None:
        prowl_line = "Prowl {2}{U}"
        prowl_spec = compile_fixed_public_alternative_cost(
            material_line=prowl_line,
            oracle_line=prowl_line,
            line_index=1,
        )
        self.assertIsNotNone(prowl_spec)
        fact = owner.alt_cost_paid_fact_from_option("prowl", prowl_spec.cast_cost_option())
        self.assertTrue(fact.paid)
        self.assertEqual("{2}{U}", fact.cost_text)

        # Wrong method or forged option id / kicker boolean never reports paid=True.
        self.assertFalse(
            owner.alt_cost_paid_fact_from_option("spectacle", prowl_spec.cast_cost_option()).paid
        )
        for forged in (
            {"id": "normal"},
            {"id": "prowl-alternative-ab2"},
            {"id": "kicked", "kicked": True},
            {"id": "prowl", "prowl": True},
        ):
            with self.subTest(forged=forged):
                self.assertFalse(owner.alt_cost_paid_fact_from_option("prowl", forged).paid)
        with self.assertRaises(ValueError):
            owner.alt_cost_paid_fact_from_option(
                "prowl",
                {"fixed_public_alternative_cost": {"kind": "prowl"}},
            )
        with self.assertRaises(ValueError):
            owner.alt_cost_paid_fact_from_option("prowl", "not-a-mapping")  # type: ignore[arg-type]

    def test_program_dependency_validation_fails_closed(self) -> None:
        program = _make_consumer_program("prowl", 1)
        self.assertEqual(owner.DEPENDENCIES, owner.alt_cost_paid_etb_program_dependencies(program))
        bad_cases = (
            {"provenance": {}},
            {"event": "permanent.enter"},
            {"active_zone": "hand"},
            {"target_schema": {"zones": ["player"], "count": 1}},
            {"cost_schema": {"mana": "{U}"}},
            {"trigger_limit": "once_per_turn"},
            {"effects": []},
            {"effects": [owner.alt_cost_paid_draw_effect(1), owner.alt_cost_paid_draw_effect(1)]},
            {"effects": [{"op": "draw", "player": "$controller", "count": True, "private": True}]},
            {"effects": [{"op": "draw", "player": "$controller", "count": 1, "private": False}]},
            {"effects": [{"op": "draw", "player": "opponent", "count": 1, "private": True}]},
            {"event_condition": {"field": owner.ENTRY_CONDITION_FIELD, "op": "ne", "value": "prowl"}},
            {"event_condition": {"field": owner.ENTRY_CONDITION_FIELD, "op": "eq", "value": "madness"}},
        )
        for overrides in bad_cases:
            with self.subTest(overrides=overrides):
                with self.assertRaises(ValueError):
                    owner.alt_cost_paid_etb_program_dependencies(
                        _make_consumer_program("prowl", 1, **overrides)
                    )


class ProwlPaidEtbNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture_path = folder / "neutral-prowl.json"
        fixture_path.write_text(json.dumps(FIXTURE_CARDS), encoding="utf-8")
        db_path = folder / "neutral-prowl.sqlite3"
        build_fixture_database([fixture_path], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Neutral Prowl Etb",
            [
                DeckEntry("Generic Unit Commander", 1, "commander"),
                DeckEntry("Generic Unit Island", 30),
                DeckEntry("Generic Unit Filler Artifact", 10),
            ],
            ["Generic Unit Commander"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def _register_consumer(self, session, card_name: str, *, method: str = "prowl", count: int = 1):
        from quorune.card_programs.validation import card_source_hashes
        from quorune.public_alternative_costs import (
            FIXED_PUBLIC_ALTERNATIVE_COST_CAPABILITY,
            FIXED_PUBLIC_ALTERNATIVE_COST_EVENT,
            fixed_public_alternative_cost_handler_descriptor,
        )

        record = self.db.lookup(card_name)
        src_oracle_hash, src_rulings_hash = card_source_hashes(self.db, record)
        provenance = {
            **deepcopy(COMPLETE_PROVENANCE),
            "source_oracle_hash": src_oracle_hash,
            "source_rulings_hash": src_rulings_hash,
        }
        registered_keys = set()

        # Register the real fixed public alternative cost program from line 2 (Prowl {2}{U}).
        lines = record.oracle_text.splitlines()
        for idx, text_line in enumerate(lines):
            spec = compile_fixed_public_alternative_cost(
                material_line=text_line,
                oracle_line=text_line,
                line_index=idx,
            )
            if spec is not None:
                cost_closure = self.registry.closure(
                    (FIXED_PUBLIC_ALTERNATIVE_COST_CAPABILITY,),
                    profile="commander_review",
                ).to_dict()
                cost_program = SemanticProgram(
                    key=f"test:alt-cost-decl:{record.oracle_id}:{idx}",
                    oracle_id=record.oracle_id,
                    ability_id=f"front:n{idx + 1}",
                    version=1,
                    label=f"Fixed alternative cost ({spec.kind.value})",
                    active_zone="all",
                    event=FIXED_PUBLIC_ALTERNATIVE_COST_EVENT,
                    event_condition=None,
                    effects=[],
                    handlers=[fixed_public_alternative_cost_handler_descriptor(spec)],
                    target_schema=None,
                    cost_schema=None,
                    trigger_limit=None,
                    destination=None,
                    trust_level="trusted",
                    requires_arbiter=False,
                    capability_dependencies=[FIXED_PUBLIC_ALTERNATIVE_COST_CAPABILITY],
                    capability_closure=cost_closure,
                    coverage=["fixed-public-alternative-costs"],
                    tests=["tests.test_prowl_paid_etb"],
                    provenance={
                        **provenance,
                        "template_id": f"fixed-public-alternative-cost-{spec.kind.value}-v1",
                    },
                )
                session.engine.semantics.put(cost_program)
                registered_keys.add(cost_program.key)

        program = _make_consumer_program(
            method,
            count,
            oracle_id=record.oracle_id,
            provenance=provenance,
        )
        session.engine.semantics.put(program)
        registered_keys.add(program.key)
        orig_trust = session.engine.semantic_program_is_current_trusted

        def _trust(candidate):
            if candidate.key in registered_keys:
                return True
            return orig_trust(candidate)

        session.engine.semantic_program_is_current_trusted = _trust
        return program

    def _record_rogue_combat_hit(self, session, rogue_card, *, target_seat: str = "C", combat: bool = True):
        resolve_damage_batch(
            session.engine,
            (
                DamageProposal(
                    proposal_id=f"prowl-hit-{rogue_card.ref}-{target_seat}-{combat}",
                    source=source_snapshot(session.engine, rogue_card.ref, controller="A"),
                    recipient=recipient_snapshot(session.engine, target_seat, actor="A"),
                    amount=1,
                    combat=combat,
                    reason="Combat damage by Rogue",
                ),
            ),
        )

    def _cast_creature(self, session, card, *, use_prowl: bool, verify_replay: bool = False):
        self.priority(session, "A")
        action = self.action(session, "A", session.state.cards[card.object_id])
        options = {o["id"]: o for o in action["cost_options"]}
        if use_prowl:
            selected_id = next(oid for oid in options if oid.startswith("prowl-alternative-"))
        else:
            selected_id = "normal"
        selected_option = options[selected_id]
        accepted = session.act(
            "pilot:A",
            {"action_id": action["id"], "cost_option": selected_id, "pay": "auto"},
        )
        self.assertTrue(accepted.ok, accepted.summary)
        if verify_replay:
            reloaded = self.replay(session, load=True)
            self.assertEqual(
                authoritative_state_hash(session.state),
                authoritative_state_hash(reloaded.state),
            )
        stack_item = session.state.stack[-1]
        current_card = session.state.cards[card.object_id]
        server_option = {"id": selected_id}
        if use_prowl:
            from quorune.compiled_public_alternative_costs import (
                compiled_fixed_public_alternative_cost_specs,
            )
            matching = [
                spec
                for spec in compiled_fixed_public_alternative_cost_specs(session.engine, current_card)
                if spec.option_id == selected_id
            ]
            self.assertEqual(1, len(matching))
            server_option = matching[0].cast_cost_option()
        cast_ctx = owner.alt_cost_paid_cast_context(
            session.engine,
            current_card,
            server_option,
        )
        stack_item.context.update(cast_ctx)
        return stack_item, selected_option

    def _stage_lands(self, session, count: int, seat: str = "A"):
        for index in range(count):
            self.add(session.engine, "Generic Unit Island", seat=seat, ref=f"stage-island-{seat}-{index}")

    def _resolve_entry_and_draw(self, session, stack_item, card, *, bounce_before_draw: bool = False):
        """Resolve stack entry through owner scope, verify receipt, optionally bounce before draw."""
        prev_lid = session.state.cards[card.object_id].logical_object_id
        with owner.resolving_alt_cost_entry(session.engine, stack_item):
            session.engine.move_card(card.object_id, "battlefield", controller=stack_item.controller, log=False)
            entered = session.state.cards[card.object_id]
            departure = ZoneDepartureSnapshot.from_event_sources(
                origin="stack",
                controller=stack_item.controller,
                logical_object_id=prev_lid,
                characteristics=session.engine._effective_card_data(entered),
                counters=None,
                attachments=(),
                attached_to=None,
                cast_option=stack_item.context.get("cost_option"),
                sources=(),
                source_zones={},
                source_characteristics={},
            )
            raw_receipt = owner.information_for_alt_cost_entry(session.engine, entered, departure)
        self.assertIsNotNone(raw_receipt)
        self.assertIsNone(owner._RESOLVING_ENTRY.get())
        occurrence = SimpleNamespace(
            alt_cost_entry_receipt=raw_receipt,
            destination="battlefield",
            origin="stack",
            object_id=entered.object_id,
            current_logical_object_id=entered.logical_object_id,
            previous_logical_object_id=prev_lid,
        )
        event_ctx = owner.alt_cost_entry_event_context(occurrence)
        event_ctx["from"] = "stack"
        holds = owner.alt_cost_entry_condition_holds(
            owner.alt_cost_entry_condition("prowl"),
            event_ctx,
            source=entered,
        )
        if bounce_before_draw:
            # Remove the permanent AFTER the trigger was sealed on the stack (CR 603.4 / 400.7).
            session.engine.move_card(entered.object_id, "hand", log=False)
            self.assertEqual("hand", session.state.cards[entered.object_id].zone)
        drawn_refs = []
        if holds:
            drawn_ids = session.engine.draw(
                stack_item.controller,
                1,
                reason="alt-cost-paid-etb-draw",
                private=True,
            )
            drawn_refs.extend(session.state.cards[obj_id].ref for obj_id in drawn_ids)
        return raw_receipt, event_ctx, holds, drawn_refs

    def test_positive_prowl_paid_draws_card_multiplayer_privacy_and_replay(self) -> None:
        session = self.session(90501001)
        self._register_consumer(session, "Generic Unit Prowl Rogue", method="prowl", count=1)
        self._stage_lands(session, 4, seat="A")
        prowl_card = self.add(session.engine, "Generic Unit Prowl Rogue", zone="hand", ref="prowl-actor-card")
        rogue = self.add(session.engine, "Generic Unit Attacker Rogue", zone="battlefield", ref="rogue-dealer")
        sentinel = self.add(session.engine, "Generic Unit Filler Artifact", zone="library", ref="hidden-draw-sentinel")
        # Ensure sentinel is on top of A's library (engine draws from library[-1]).
        lib_a = session.state.players["A"].zones["library"]
        lib_a.remove(sentinel.object_id)
        lib_a.append(sentinel.object_id)
        self.checkpoint(session)

        # Record Rogue combat damage to player C (multiplayer), then seal checkpoint for replay.
        self._record_rogue_combat_hit(session, rogue, target_seat="C", combat=True)
        self.prepare(session)
        self.checkpoint(session)
        other_hands_before = {s: list(session.state.players[s].zones["hand"]) for s in ("B", "C", "D")}
        hand_len_before = len(session.state.players["A"].zones["hand"])

        # Privacy before cast: opponents cannot see A's hand card or library sentinel.
        for seat in ("B", "C", "D"):
            pkt = json.dumps(session.packet(f"pilot:{seat}", full=True))
            self.assertNotIn("hidden-draw-sentinel", pkt)
            self.assertNotIn("prowl-actor-card", pkt)

        stack_item, option = self._cast_creature(
            session,
            prowl_card,
            use_prowl=True,
            verify_replay=True,
        )
        self.assertEqual(2, option["requirements"]["GENERIC"])
        self.assertEqual(1, option["requirements"]["U"])
        fact = owner.AltCostPaidFact.from_dict(stack_item.context[owner.CONTEXT_FIELD])
        self.assertTrue(fact.paid)
        self.assertEqual("prowl", fact.method)

        # Privacy before draw: opponents still cannot see hidden library sentinel.
        for seat in ("B", "C", "D"):
            pkt = json.dumps(session.packet(f"pilot:{seat}", full=True))
            self.assertNotIn("hidden-draw-sentinel", pkt)

        raw_receipt, event_ctx, holds, drawn_refs = self._resolve_entry_and_draw(session, stack_item, prowl_card)
        self.assertTrue(holds)
        self.assertEqual(["hidden-draw-sentinel"], drawn_refs)
        self.assertEqual(hand_len_before, len(session.state.players["A"].zones["hand"]))
        self.assertIn(sentinel.object_id, session.state.players["A"].zones["hand"])
        self.assertEqual(other_hands_before, {s: list(session.state.players[s].zones["hand"]) for s in ("B", "C", "D")})

        # Privacy after draw: sentinel moved privately to A's hand; opponents still cannot see it.
        for seat in ("B", "C", "D"):
            pkt = json.dumps(session.packet(f"pilot:{seat}", full=True))
            self.assertNotIn("hidden-draw-sentinel", pkt)

        # Event receipt carries only public provenance, never hidden library/hand contents,
        # and round-trips losslessly through JSON.
        self.assertNotIn("hidden-draw-sentinel", json.dumps(raw_receipt))
        self.assertEqual("prowl", event_ctx[owner.ENTRY_CONDITION_FIELD])
        round_tripped = owner.AltCostEntryReceipt.from_dict(json.loads(json.dumps(raw_receipt)))
        self.assertTrue(round_tripped.fact.satisfies("prowl"))

    def test_negative_normal_cast_and_rejected_prowl_without_combat_damage(self) -> None:
        session = self.session(90501002)
        self._register_consumer(session, "Generic Unit Prowl Rogue", method="prowl", count=1)
        self._stage_lands(session, 4, seat="A")
        prowl_card = self.add(session.engine, "Generic Unit Prowl Rogue", zone="hand", ref="normal-cast-card")
        self.prepare(session)
        self.checkpoint(session)

        # Without Rogue combat damage, prowl option is unavailable and rejected cleanly.
        self.priority(session, "A")
        action = self.action(session, "A", session.state.cards[prowl_card.object_id])
        self.assertEqual({"normal"}, {o["id"] for o in action["cost_options"]})
        before_hash = authoritative_state_hash(session.state)
        rejected = session.act(
            "pilot:A",
            {"action_id": action["id"], "cost_option": "prowl-alternative-ab2", "pay": "auto"},
        )
        self.assertFalse(rejected.ok)
        self.assertEqual(before_hash, authoritative_state_hash(session.state))

        # Cast normally -> paid=False, no draw.
        hand_before_cast = len(session.state.players["A"].zones["hand"])
        lib_before = len(session.state.players["A"].zones["library"])
        stack_item, _ = self._cast_creature(session, prowl_card, use_prowl=False)
        fact = owner.AltCostPaidFact.from_dict(stack_item.context[owner.CONTEXT_FIELD])
        self.assertFalse(fact.paid)

        raw_receipt, event_ctx, holds, drawn_refs = self._resolve_entry_and_draw(session, stack_item, prowl_card)
        self.assertFalse(holds)
        self.assertEqual([], drawn_refs)
        self.assertFalse(raw_receipt["fact"]["paid"])
        self.assertIsNotNone(raw_receipt["stack_logical_object_id"])
        self.assertIsNone(event_ctx[owner.ENTRY_CONDITION_FIELD])
        self.assertEqual(hand_before_cast - 1, len(session.state.players["A"].zones["hand"]))
        self.assertEqual(lib_before, len(session.state.players["A"].zones["library"]))

    def test_interaction_counter_bounce_recast_blink_and_eliminated_recipient(self) -> None:
        # 1. Bounce after entry (trigger sealed on stack) still resolves intervening-if as True.
        session = self.session(90501003)
        self._register_consumer(session, "Generic Unit Prowl Rogue", method="prowl", count=1)
        self._stage_lands(session, 4, seat="A")
        card = self.add(session.engine, "Generic Unit Prowl Rogue", zone="hand", ref="bounce-test-card")
        rogue = self.add(session.engine, "Generic Unit Attacker Rogue", zone="battlefield", ref="bounce-rogue")
        self.checkpoint(session)
        self._record_rogue_combat_hit(session, rogue, target_seat="D", combat=True)
        # CR 702.76a: even if damaged player D leaves the game, prowl remains satisfied.
        session.state.players["D"].in_game = False
        self.prepare(session)
        lib_before = len(session.state.players["A"].zones["library"])
        stack_item, _ = self._cast_creature(session, card, use_prowl=True)
        _, _, holds, drawn_refs = self._resolve_entry_and_draw(
            session, stack_item, card, bounce_before_draw=True
        )
        self.assertTrue(holds)
        self.assertEqual(1, len(drawn_refs))
        self.assertEqual(lib_before - 1, len(session.state.players["A"].zones["library"]))

        # 2. Recast after bounce using normal mana creates a new incarnation with paid=False.
        for land in session.state.cards.values():
            if land.zone == "battlefield" and land.controller == "A":
                land.tapped = False
        self.prepare(session)
        recast_item, _ = self._cast_creature(session, session.state.cards[card.object_id], use_prowl=False)
        _, _, recast_holds, recast_drawn = self._resolve_entry_and_draw(session, recast_item, card)
        self.assertFalse(recast_holds)
        self.assertEqual([], recast_drawn)

        # 3. Blink (battlefield -> exile -> battlefield) never carries paid prowl fact.
        entered = session.state.cards[card.object_id]
        session.engine.move_card(entered.object_id, "exile", log=False)
        exile_lid = session.state.cards[entered.object_id].logical_object_id
        session.engine.move_card(entered.object_id, "battlefield", controller="A", log=False)
        blinked = session.state.cards[entered.object_id]
        blink_dep = ZoneDepartureSnapshot.from_event_sources(
            origin="exile",
            controller="A",
            logical_object_id=exile_lid,
            characteristics=session.engine._effective_card_data(blinked),
            counters=None,
            attachments=(),
            attached_to=None,
            cast_option=None,
            sources=(),
            source_zones={},
            source_characteristics={},
        )
        blink_raw = owner.information_for_alt_cost_entry(session.engine, blinked, blink_dep)
        self.assertFalse(blink_raw["fact"]["paid"])
        self.assertIsNone(blink_raw["stack_logical_object_id"])

        # 4. Countered spell (stack -> graveyard) returns None and never leaks scope.
        session2 = self.session(90501004)
        self._register_consumer(session2, "Generic Unit Prowl Rogue", method="prowl", count=1)
        self._stage_lands(session2, 4, seat="A")
        countered = self.add(session2.engine, "Generic Unit Prowl Rogue", zone="hand", ref="countered-card")
        rogue2 = self.add(session2.engine, "Generic Unit Attacker Rogue", zone="battlefield", ref="counter-rogue")
        self.checkpoint(session2)
        self._record_rogue_combat_hit(session2, rogue2, target_seat="B", combat=True)
        self.prepare(session2)
        c_item, _ = self._cast_creature(session2, countered, use_prowl=True)
        c_prev_lid = session2.state.cards[countered.object_id].logical_object_id
        with owner.resolving_alt_cost_entry(session2.engine, c_item):
            session2.engine.move_card(countered.object_id, "graveyard", log=False)
            gy_card = session2.state.cards[countered.object_id]
            gy_dep = ZoneDepartureSnapshot.from_event_sources(
                origin="stack",
                controller="A",
                logical_object_id=c_prev_lid,
                characteristics=session2.engine._effective_card_data(gy_card),
                counters=None,
                attachments=(),
                attached_to=None,
                cast_option=c_item.context.get("cost_option"),
                sources=(),
                source_zones={},
                source_characteristics={},
            )
            self.assertIsNone(owner.information_for_alt_cost_entry(session2.engine, gy_card, gy_dep))
        self.assertIsNone(owner._RESOLVING_ENTRY.get())

    def test_rollback_on_fault_preserves_state_hash_and_clears_scope(self) -> None:
        session = self.session(90501005)
        self._register_consumer(session, "Generic Unit Prowl Rogue", method="prowl", count=1)
        self._stage_lands(session, 4, seat="A")
        card = self.add(session.engine, "Generic Unit Prowl Rogue", zone="hand", ref="fault-card")
        rogue = self.add(session.engine, "Generic Unit Attacker Rogue", zone="battlefield", ref="fault-rogue")
        self.checkpoint(session)
        self._record_rogue_combat_hit(session, rogue, target_seat="B", combat=True)
        self.prepare(session)
        stack_item, _ = self._cast_creature(session, card, use_prowl=True)

        # Injected GameRuleError inside resolving scope resets _RESOLVING_ENTRY cleanly.
        before_hash = authoritative_state_hash(session.state)
        with self.assertRaises(GameRuleError):
            with owner.resolving_alt_cost_entry(session.engine, stack_item):
                self.assertIsNotNone(owner._RESOLVING_ENTRY.get())
                raise GameRuleError("Injected entry receipt fault")
        self.assertIsNone(owner._RESOLVING_ENTRY.get())
        self.assertEqual(before_hash, authoritative_state_hash(session.state))

        # Stale incarnation mismatch raises ValueError and clears scope.
        prev_lid = session.state.cards[card.object_id].logical_object_id
        with self.assertRaises(ValueError):
            with owner.resolving_alt_cost_entry(session.engine, stack_item):
                session.engine.move_card(card.object_id, "battlefield", controller="A", log=False)
                entered = session.state.cards[card.object_id]
                bad_dep = ZoneDepartureSnapshot.from_event_sources(
                    origin="stack",
                    controller="A",
                    logical_object_id=f"{entered.object_id}@9999",
                    characteristics=session.engine._effective_card_data(entered),
                    counters=None,
                    attachments=(),
                    attached_to=None,
                    cast_option=None,
                    sources=(),
                    source_zones={},
                    source_characteristics={},
                )
                owner.information_for_alt_cost_entry(session.engine, entered, bad_dep)
        self.assertIsNone(owner._RESOLVING_ENTRY.get())

    def test_mutations_killed_paid_bit_origin_and_incarnation(self) -> None:
        # Mutant 1: invert AltCostPaidFact.satisfies
        original_satisfies = owner.AltCostPaidFact.satisfies
        observed = []

        def inverted(fact, method):
            observed.append(fact.paid)
            return not original_satisfies(fact, method)

        with patch.object(owner.AltCostPaidFact, "satisfies", inverted):
            with self.assertRaises(AssertionError):
                ProwlPaidEtbUnitTests().test_fact_and_receipt_roundtrip_immutability_and_strict_validation()
        self.assertEqual([True], observed)

        # Mutant 2: bypassed origin=='stack' check in condition evaluation
        source = ContinuousObjectIdentity("obj-m", "obj-m@2")
        paid_receipt = owner.AltCostEntryReceipt(
            source,
            owner.AltCostPaidFact("prowl", True, "{2}{U}"),
            "obj-m@1",
        )
        with self.assertRaises(ValueError):
            owner.alt_cost_entry_condition_holds(
                owner.alt_cost_entry_condition("prowl"),
                {
                    owner.ENTRY_FIELD: paid_receipt.to_dict(),
                    "from": "exile",
                },
                source=source,
            )

        # Mutant 3: source incarnation mismatch must fail closed.
        with self.assertRaises(ValueError):
            owner.alt_cost_entry_condition_holds(
                owner.alt_cost_entry_condition("prowl"),
                {
                    owner.ENTRY_FIELD: paid_receipt.to_dict(),
                    "from": "stack",
                },
                source=ContinuousObjectIdentity("obj-m", "obj-m@3"),
            )

    def test_prowl_history_check_matches_only_own_combat_damage_with_shared_subtype(self) -> None:
        event_ok = TurnHistoryEvent(
            "player_damaged",
            actor="A",
            target="C",
            amount=2,
            types=("creature", "rogue", COMBAT_DAMAGE_HISTORY_MARKER),
        )
        event_noncombat = TurnHistoryEvent(
            "player_damaged",
            actor="A",
            target="C",
            amount=2,
            types=("creature", "rogue"),
        )
        event_other_actor = TurnHistoryEvent(
            "player_damaged",
            actor="B",
            target="C",
            amount=2,
            types=("creature", "rogue", COMBAT_DAMAGE_HISTORY_MARKER),
        )
        for ev, expected in ((event_ok, True), (event_noncombat, False), (event_other_actor, False)):
            with self.subTest(ev=ev):
                host = SimpleNamespace(
                    active_seats=("A", "B", "C", "D"),
                    state=SimpleNamespace(players={s: SimpleNamespace(in_game=True) for s in ("A", "B", "C", "D")}),
                    _current_turn_history=lambda _kind, e=ev: (e,),
                    _effective_card_data=lambda _c: {"type_line": "Creature — Faerie Rogue"},
                    _type_parts=lambda _line: ({"creature"}, {"faerie", "rogue"}, set()),
                )
                cond = FixedPublicAlternativeCondition(kind=FixedPublicAlternativeConditionKind.PROWL).to_dict()
                self.assertEqual(expected, fixed_public_alternative_condition_met(host, "A", object(), cond))


if __name__ == "__main__":
    unittest.main()
