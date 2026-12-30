"""Neutral E2E and unit tests for dynamic CDA-power Scavenge abilities (CR 702.97).

Covers two pinned-catalog residual cards with zero new capabilities:
- Dodgy Jalopy (oracle_id: 469d820d-b7a6-414a-af18-71c1b1e42da5)
  Power = greatest mana value among creatures you control; Crew 3; Trample;
  Scavenge {2}{G}. Rulings 22437, 22438, 22439.
- Boneyard Mycodrax (oracle_id: f852adf6-3e54-4a1d-92e1-7dbc6d2228ce)
  Power & toughness = number of other creature cards in your graveyard;
  Scavenge {4}{B}. Rulings 78304, 78305.

Verifies:
- Real pinned Oracle fields and ruling texts in the active SQLite database.
- All 4 reused capabilities are trusted on traditional, commander_duel, and
  commander_review (0 new capability IDs).
- Exact compiler template matching + fail-closed negative mutations (non-'*'
  power, missing CDA, toughness-only CDA, multi-face card, complex mana costs,
  wrong mechanics, malformed payloads, blocked dependency gating).
- Sorcery-speed & graveyard-only activation descriptor + legality checks.
- Exile-as-cost atomicity: graveyard LKI snapshot captured BEFORE departure,
  paid exile incarnation binding (CR 400.7j), rejection of duplicate/mismatched
  exile payments, resistance to later exile departures, and CR 608.2b target
  revalidation/fizzle.
- Variable counter placement in live CommanderEngine for both Dodgy Jalopy
  (greatest MV among controlled creatures, resistant to post-activation removal)
  and Boneyard Mycodrax (all-zone P/T = other graveyard creature cards, ignoring
  noncreatures, resistant to post-activation graveyard changes), including zero
  counters as a clean no-op via canonical FixedCounterPlacementHandler.
- Privacy sentinel hiding, rollback hash invariance (assert_rollback_unchanged),
  and replay(load=True) authoritative_state_hash match.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import sqlite3
import unittest
from unittest import mock

from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    is_compact_profile,
    make_unique_sentinel,
    require_catalog_card,
)
from quorune.carddb import CardDatabase
from quorune.compiler.activated_costs import activated_ability_cost
from quorune.compiler.dynamic_scavenge_templates import (
    dynamic_scavenge_keyword_node,
    has_power_defining_query_cda,
    parse_dynamic_scavenge_spec,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.counter_placement import place_counters_on_refs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import StackItem
from quorune.object_query import exact_numeric_characteristic
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.replacement.immutable import FrozenMap
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.dynamic_scavenge import (
    ACTIVE_ZONE,
    AMOUNT_SOURCE,
    CORE_MECHANICS,
    DEPENDENCIES,
    MECHANIC,
    OPERATION,
    SCAVENGE_COUNTER_NAME,
    SCAVENGE_LKI_CONTEXT_KEY,
    SCAVENGE_PAID_EXILE_CONTEXT_KEY,
    SCAVENGE_TARGET_SCHEMA,
    SCHEMA_VERSION,
    TEMPLATE_ID,
    DynamicScavengeError,
    DynamicScavengeSpec,
    bind_dynamic_scavenge_effect,
    dynamic_scavenge_effect,
    dynamic_scavenge_node_capabilities,
    dynamic_scavenge_power,
    is_dynamic_scavenge_item,
    pin_dynamic_scavenge_departures,
    record_dynamic_scavenge_payment,
)
from quorune.semantic_runtime.context import ReadOnlyHandlerContext
from quorune.semantic_runtime.counter_placement_handlers import FixedCounterPlacementHandler
from quorune.semantics import SemanticProgram


_JALOPY_NAME = "Dodgy Jalopy"
_JALOPY_OID = "469d820d-b7a6-414a-af18-71c1b1e42da5"
_MYCODRAX_NAME = "Boneyard Mycodrax"
_MYCODRAX_OID = "f852adf6-3e54-4a1d-92e1-7dbc6d2228ce"

_PROFILES = ("traditional", "commander_duel", "commander_review")


def _load_rulings(oracle_id: str) -> list[dict]:
    db_path = active_card_db_path()
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    try:
        tables = {
            row[0]
            for row in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if "rulings" not in tables:
            return []
        rows = con.execute(
            "SELECT id, oracle_id, published_at, source, comment "
            "FROM rulings WHERE oracle_id = ? ORDER BY id",
            (oracle_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        con.close()


def _scavenge_line(oracle_text: str) -> str:
    for raw in oracle_text.splitlines():
        if raw.strip().startswith("Scavenge "):
            return raw.strip()
    raise AssertionError(f"No Scavenge line in {oracle_text!r}")


def _scavenge_material_line(oracle_line: str) -> str:
    idx = oracle_line.find(" (")
    return oracle_line[:idx].strip() if idx != -1 else oracle_line.strip()


def _register_dynamic_scavenge_program(
    engine,
    card_record,
    *,
    registry: CapabilityRegistry,
    spec: DynamicScavengeSpec,
    trust_level: str = "trusted",
) -> SemanticProgram:
    oracle_line = _scavenge_line(card_record.oracle_text)
    mat_line = _scavenge_material_line(oracle_line)
    node = dynamic_scavenge_keyword_node(
        record=card_record,
        node_id=f"front:n{spec.line_index + 1}",
        line=oracle_line,
        material_line=mat_line,
        span=SourceSpan(start=0, end=len(oracle_line), line=spec.line_index + 1),
        mechanics=("scavenge",),
        printed_power=card_record.power,
        capability_registry=registry,
        capability_profile="commander_review",
        residuals=[],
    )
    assert node is not None and node.exact
    closure = registry.closure(node.capability_dependencies, profile="commander_review")
    siblings = engine.semantics.programs_for_oracle(card_record.oracle_id)
    if siblings:
        base_prov = dict(siblings[0].provenance)
        oracle_hash = base_prov.get("source_oracle_hash") or sha256(
            card_record.oracle_text.encode("utf-8")
        ).hexdigest()
        rulings_hash = base_prov.get("source_rulings_hash") or ""
    else:
        rulings_blob = "|".join(
            f"{row['id']}:{row['comment']}" for row in _load_rulings(card_record.oracle_id)
        )
        oracle_hash = sha256(card_record.oracle_text.encode("utf-8")).hexdigest()
        rulings_hash = sha256(rulings_blob.encode("utf-8")).hexdigest()
    key = f"{card_record.oracle_id}:ability:{spec.ability_id}"
    program = SemanticProgram(
        key=key,
        label=f"{card_record.name} Scavenge",
        effects=[dict(e) for e in node.effects],
        oracle_id=card_record.oracle_id,
        ability_id=f"ability:{spec.ability_id}",
        active_zone=node.active_zone,
        event=node.event,
        target_schema=dict(node.target_schema),
        cost_schema=dict(node.cost),
        trust_level=trust_level,
        provenance={
            "source_oracle_hash": oracle_hash,
            "source_rulings_hash": rulings_hash,
            "authored_by": "dynamic_scavenge_e2e_test",
            "review_status": "reviewed",
        },
        tests=["tests.test_dynamic_scavenge_e2e"],
        capability_dependencies=list(node.capability_dependencies),
        capability_closure=closure.to_dict(),
    )
    engine.semantics.put(program)
    return program


class DynamicScavengeCatalogAndTemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(active_card_db_path())
        cls.registry = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_pinned_oracle_fields_and_rulings_verified(self) -> None:
        jalopy = require_catalog_card(self, self.db, _JALOPY_NAME)
        self.assertEqual(jalopy.oracle_id, _JALOPY_OID)
        self.assertEqual(jalopy.mana_cost, "{2}{G}")
        self.assertEqual(jalopy.power, "*")
        self.assertEqual(jalopy.toughness, "5")
        self.assertIn("Vehicle", jalopy.type_line)
        self.assertIn("Scavenge", jalopy.keywords)
        self.assertIn("Crew", jalopy.keywords)
        self.assertIn("Trample", jalopy.keywords)

        mycodrax = require_catalog_card(self, self.db, _MYCODRAX_NAME)
        self.assertEqual(mycodrax.oracle_id, _MYCODRAX_OID)
        self.assertEqual(mycodrax.mana_cost, "{2}{B}")
        self.assertEqual(mycodrax.power, "*")
        self.assertEqual(mycodrax.toughness, "*")
        self.assertIn("Fungus", mycodrax.type_line)
        self.assertIn("Scavenge", mycodrax.keywords)

        if not is_compact_profile():
            j_rulings = _load_rulings(_JALOPY_OID)
            self.assertEqual([r["id"] for r in j_rulings], [22437, 22438, 22439])
            self.assertIn("part of the cost", j_rulings[0]["comment"])
            self.assertIn("works in all zones", j_rulings[1]["comment"])
            self.assertIn("last existed in your graveyard", j_rulings[2]["comment"])

            m_rulings = _load_rulings(_MYCODRAX_OID)
            self.assertEqual([r["id"] for r in m_rulings], [78304, 78305])
            self.assertIn("works in all zones", m_rulings[0]["comment"])
            self.assertIn("last existed in your graveyard", m_rulings[1]["comment"])

    def test_all_reused_capabilities_trusted_zero_new(self) -> None:
        self.assertEqual(len(DEPENDENCIES), 4)
        for cid in DEPENDENCIES:
            entry = self.registry.capability(cid)
            self.assertIsNotNone(entry, f"Missing capability {cid}")
            self.assertEqual(entry["status"], "trusted", f"Capability {cid} not trusted")
            for profile in _PROFILES:
                self.assertIn(profile, entry["supported_profiles"])

    def test_exact_template_match_for_both_cards(self) -> None:
        cases = (
            (_JALOPY_NAME, "{2}{G}", {"GENERIC": 2, "G": 1}),
            (_MYCODRAX_NAME, "{4}{B}", {"GENERIC": 4, "B": 1}),
        )
        for name, cost_text, expected_subset in cases:
            with self.subTest(card=name):
                record = require_catalog_card(self, self.db, name)
                oracle_line = _scavenge_line(record.oracle_text)
                mat_line = _scavenge_material_line(oracle_line)
                line_idx = record.oracle_text.splitlines().index(oracle_line)
                self.assertTrue(has_power_defining_query_cda(record))

                residuals = []
                node = dynamic_scavenge_keyword_node(
                    record=record,
                    node_id=f"front:n{line_idx + 1}",
                    line=oracle_line,
                    material_line=mat_line,
                    span=SourceSpan(start=0, end=len(oracle_line), line=line_idx + 1),
                    mechanics=("scavenge",),
                    printed_power=record.power,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                    residuals=residuals,
                )
                self.assertIsNotNone(node)
                assert node is not None
                self.assertTrue(node.lowerable)
                self.assertTrue(node.exact)
                self.assertEqual(node.active_zone, ACTIVE_ZONE)
                self.assertEqual(node.event, "activate")
                self.assertEqual(node.template_id, TEMPLATE_ID)
                self.assertEqual(node.capability_dependencies, DEPENDENCIES)
                self.assertEqual(node.mechanics, CORE_MECHANICS)
                self.assertEqual(residuals, [])
                self.assertEqual(node.effects, (dynamic_scavenge_effect(),))
                self.assertEqual(FrozenMap(node.target_schema), SCAVENGE_TARGET_SCHEMA)
                for k, v in expected_subset.items():
                    self.assertEqual(node.cost["mana"][k], v)
                self.assertTrue(node.cost["exile_source"])
                self.assertFalse(node.cost["tap_source"])
                self.assertFalse(node.cost["discard_source"])
                self.assertFalse(node.cost["sacrifice_source"])

                # Round-trip spec & ActivatedAbility graveyard/sorcery checks.
                spec = parse_dynamic_scavenge_spec(
                    record=record,
                    material_line=mat_line,
                    oracle_line=oracle_line,
                    line_index=line_idx,
                    printed_power=record.power,
                )
                assert spec is not None
                self.assertEqual(spec.cost_text, cost_text)
                self.assertEqual(spec, DynamicScavengeSpec.from_dict(spec.to_dict()))
                ability = spec.to_activated_ability()
                self.assertEqual(ability.zones, ("graveyard",))
                self.assertTrue(ability.exile_source)
                self.assertTrue(ability.sorcery_speed)
                self.assertFalse(ability.discard_source)
                self.assertFalse(ability.tap_source)
                self.assertEqual(FrozenMap(ability.target_schema), SCAVENGE_TARGET_SCHEMA)

                # Node capability closure matches exact deps.
                self.assertEqual(
                    dynamic_scavenge_node_capabilities(
                        effects=node.effects,
                        target_schema=node.target_schema,
                        mechanic_ids=node.mechanics,
                        cost_schema=node.cost,
                    ),
                    DEPENDENCIES,
                )

    def test_template_and_validators_fail_closed_on_mutations(self) -> None:
        jalopy = require_catalog_card(self, self.db, _JALOPY_NAME)
        oracle_line = _scavenge_line(jalopy.oracle_text)
        mat_line = _scavenge_material_line(oracle_line)

        # Non-'*' printed power rejected (goes to fixed Scavenge owner).
        self.assertIsNone(
            parse_dynamic_scavenge_spec(
                record=jalopy,
                material_line=mat_line,
                oracle_line=oracle_line,
                line_index=3,
                printed_power="4",
            )
        )
        # Missing CDA line rejected.
        no_cda = replace(jalopy, oracle_text=oracle_line)
        self.assertFalse(has_power_defining_query_cda(no_cda))
        self.assertIsNone(
            parse_dynamic_scavenge_spec(
                record=no_cda,
                material_line=mat_line,
                oracle_line=oracle_line,
                line_index=0,
                printed_power="*",
            )
        )
        # Toughness-only CDA rejected (does not define power).
        tough_only = replace(
            jalopy,
            oracle_text=(
                f"{jalopy.name}'s toughness is equal to the greatest mana value "
                f"among creatures you control.\n{oracle_line}"
            ),
        )
        self.assertFalse(has_power_defining_query_cda(tough_only))
        # Multi-face card rejected (preserves boundary test invariant).
        multiface = replace(
            jalopy,
            faces=({"name": "Front", "type_line": jalopy.type_line, "oracle_text": jalopy.oracle_text},),
        )
        self.assertIsNone(
            parse_dynamic_scavenge_spec(
                record=multiface,
                material_line=mat_line,
                oracle_line=oracle_line,
                line_index=3,
                printed_power="*",
            )
        )
        # Unsupported costs (X, hybrid, Phyrexian, snow, trailing junk) rejected.
        for bad_line in (
            "Scavenge {X}{G}",
            "Scavenge {G/U}{2}",
            "Scavenge {G/P}{2}",
            "Scavenge {S}{2}",
            "Scavenge {2}{G}, Discard a card",
            "Scavenge {2}{G} — extra",
        ):
            with self.subTest(bad_line=bad_line):
                self.assertIsNone(
                    parse_dynamic_scavenge_spec(
                        record=jalopy,
                        material_line=bad_line,
                        oracle_line=bad_line,
                        line_index=3,
                        printed_power="*",
                    )
                )
        # Wrong mechanic rejected.
        self.assertIsNone(
            dynamic_scavenge_keyword_node(
                record=jalopy,
                node_id="front:n4",
                line=oracle_line,
                material_line=mat_line,
                span=SourceSpan(start=0, end=len(oracle_line), line=4),
                mechanics=("reinforce",),
                printed_power="*",
                capability_registry=self.registry,
                capability_profile="commander_review",
                residuals=[],
            )
        )
        # Effect validation mutations fail closed.
        valid_eff = dynamic_scavenge_effect()
        spec_for_cost = parse_dynamic_scavenge_spec(
            record=jalopy,
            material_line=mat_line,
            oracle_line=oracle_line,
            line_index=3,
            printed_power="*",
        )
        assert spec_for_cost is not None
        eff_cost = activated_ability_cost(spec_for_cost.to_activated_ability())
        for bad_eff in (
            {**valid_eff, "extra": 1},
            {k: v for k, v in valid_eff.items() if k != "source"},
            {**valid_eff, "op": "place_counters"},
            {**valid_eff, "schema_version": 2},
            {**valid_eff, "counter": "-1/-1"},
            {**valid_eff, "amount_source": "exile_power"},
            {**valid_eff, "card": "$source.zone_object"},
            {**valid_eff, "source": "$target.0"},
        ):
            with self.subTest(bad_eff=bad_eff):
                self.assertEqual(
                    dynamic_scavenge_node_capabilities(
                        effects=(bad_eff,),
                        target_schema=SCAVENGE_TARGET_SCHEMA,
                        mechanic_ids=CORE_MECHANICS,
                        cost_schema=eff_cost,
                    ),
                    (),
                )
        # Cost schema / target schema / mechanic mutations fail closed.
        spec = parse_dynamic_scavenge_spec(
            record=jalopy,
            material_line=mat_line,
            oracle_line=oracle_line,
            line_index=3,
            printed_power="*",
        )
        assert spec is not None
        base_cost = activated_ability_cost(spec.to_activated_ability())
        for mutated_cost in (
            {**base_cost, "exile_source": False},
            {**base_cost, "tap_source": True},
            {**base_cost, "discard_source": True},
            {**base_cost, "sacrifice_source": True},
            {**base_cost, "complex_symbols": ["{X}"]},
            {**base_cost, "mana": {"GENERIC": -1}},
        ):
            self.assertEqual(
                dynamic_scavenge_node_capabilities(
                    effects=(valid_eff,),
                    target_schema=SCAVENGE_TARGET_SCHEMA,
                    mechanic_ids=CORE_MECHANICS,
                    cost_schema=mutated_cost,
                ),
                (),
            )
        self.assertEqual(
            dynamic_scavenge_node_capabilities(
                effects=(valid_eff,),
                target_schema={"zones": ["battlefield"], "types_any": ["artifact"], "count": 1},
                mechanic_ids=CORE_MECHANICS,
                cost_schema=base_cost,
            ),
            (),
        )
        self.assertEqual(
            dynamic_scavenge_node_capabilities(
                effects=(valid_eff,),
                target_schema=SCAVENGE_TARGET_SCHEMA,
                mechanic_ids=("scavenge",),
                cost_schema=base_cost,
            ),
            (),
        )

    def test_blocked_dependency_gates_node_inexact(self) -> None:
        jalopy = require_catalog_card(self, self.db, _JALOPY_NAME)
        oracle_line = _scavenge_line(jalopy.oracle_text)
        mat_line = _scavenge_material_line(oracle_line)
        base_doc = self.registry.to_dict() if hasattr(self.registry, "to_dict") else None
        if base_doc is None:
            from quorune.rules.capabilities import read_capability_registry_document
            from common import ROOT

            base_doc = read_capability_registry_document(
                ROOT / "quorune" / "rules" / "capability-registry.json"
            )
        for blocked_id in DEPENDENCIES:
            with self.subTest(blocked=blocked_id):
                mutated = deepcopy(base_doc)
                for row in mutated["capabilities"]:
                    if row["id"] == blocked_id:
                        row["status"] = "blocked"
                        row["blockers"] = ["negative dependency test"]
                reg = CapabilityRegistry(mutated)
                residuals = []
                node = dynamic_scavenge_keyword_node(
                    record=jalopy,
                    node_id="front:n4",
                    line=oracle_line,
                    material_line=mat_line,
                    span=SourceSpan(start=0, end=len(oracle_line), line=4),
                    mechanics=("scavenge",),
                    printed_power="*",
                    capability_registry=reg,
                    capability_profile="commander_review",
                    residuals=residuals,
                )
                self.assertIsNotNone(node)
                assert node is not None
                self.assertFalse(node.exact)
                self.assertTrue(node.residual_ids)
                self.assertTrue(residuals)

    def test_malformed_spec_and_effect_raise(self) -> None:
        with self.assertRaises(DynamicScavengeError):
            DynamicScavengeSpec.from_dict({"ability_id": "ab1"})
        with self.assertRaises(DynamicScavengeError):
            DynamicScavengeSpec(
                ability_id="bad_id",
                line_index=0,
                oracle_line="Scavenge {2}{G}",
                cost_text="{2}{G}",
                mana_cost=FrozenMap({"W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0, "GENERIC": 2}),
            )
        with self.assertRaises(DynamicScavengeError):
            DynamicScavengeSpec(
                ability_id="ab1",
                line_index=0,
                oracle_line="Scavenge {2}{G}",
                cost_text="{2}{G}",
                mana_cost=FrozenMap({"W": 0, "U": 0, "B": 0, "R": 0, "G": 2, "C": 0, "GENERIC": 2}),
            )


class DynamicScavengeRuntimeE2ETests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(active_card_db_path())
        cls.registry = load_default_capability_registry()
        cls.counter_handler = FixedCounterPlacementHandler()
        cls.deck = DeckDefinition(
            "Dynamic Scavenge E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Forest", 15),
                DeckEntry("Swamp", 15),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _register_card_cda(self, engine, card_record) -> None:
        register_generated_programs(
            self.db,
            engine.semantics,
            (card_record,),
            trust_level="trusted",
            capability_registry=self.registry,
            capability_profile="commander_review",
        )

    def _make_scavenge_stack_item(
        self,
        engine,
        *,
        seat: str,
        source_card,
        program: SemanticProgram,
        target_ref: str,
        target_logical_id: str | None = None,
    ) -> StackItem:
        ref = engine._next_ref("S")
        context = {"source_logical_object_id": source_card.logical_object_id}
        if target_logical_id is not None:
            context["target_logical_object_id"] = target_logical_id
        return StackItem(
            stack_id=engine._stable_runtime_id("stack", ref),
            ref=ref,
            kind="activated_ability",
            controller=seat,
            label=f"{source_card.printed_name} Scavenge",
            source_object_id=source_card.object_id,
            semantic_key=program.key,
            targets=[target_ref],
            visibility=list(engine.seats),
            context=context,
        )

    def _apply_bound_counter_effect(self, engine, seat: str, bound: dict) -> None:
        ctx = ReadOnlyHandlerContext.from_sequences(
            actor=seat,
            default_reason="Scavenge",
            seats=tuple(engine.seats),
            active_seats=tuple(engine.seats),
            apnap_order=tuple(engine.seats),
        )
        plan = self.counter_handler.lower(bound, ctx)
        if not plan.intents:
            return
        for intent in plan.intents:
            place_counters_on_refs(
                engine,
                actor=intent.actor,
                object_refs=intent.object_refs,
                counter_name=intent.counter_name,
                amount=intent.amount,
                reason=intent.reason,
                source_ref=intent.source_ref,
                selections=intent.replacement_selections,
            )

    def test_dodgy_jalopy_lki_graveyard_power_survives_board_removal_and_replays(self) -> None:
        jalopy_rec = require_catalog_card(self, self.db, _JALOPY_NAME)
        game = self.session(74200101)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("dyn-scav-jalopy", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        self._register_card_cda(game.engine, jalopy_rec)
        oracle_line = _scavenge_line(jalopy_rec.oracle_text)
        spec = parse_dynamic_scavenge_spec(
            record=jalopy_rec,
            material_line=_scavenge_material_line(oracle_line),
            oracle_line=oracle_line,
            line_index=jalopy_rec.oracle_text.splitlines().index(oracle_line),
            printed_power=jalopy_rec.power,
        )
        assert spec is not None
        program = _register_dynamic_scavenge_program(game.engine, jalopy_rec, registry=self.registry, spec=spec)

        # Put Dodgy Jalopy in graveyard; control a MV 2 creature and a MV 5 creature.
        jalopy = self.add(game.engine, _JALOPY_NAME, seat=p1, zone="graveyard", ref="scav-jalopy")
        bear = self.add(game.engine, "Grizzly Bears", seat=p1, zone="battlefield", ref="scav-bear")
        goliath = self.add(game.engine, "Deadbridge Goliath", seat=p1, zone="battlefield", ref="scav-mv4")
        # Also confirm an opponent's higher-MV creature is NOT counted.
        self.add(game.engine, "Colossal Dreadmaw", seat=p2, zone="battlefield", ref="scav-opp-mv6")

        self.prepare(game, actor=p1, active=p1, mana={"G": 3})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        # All-zone CDA: power in graveyard equals greatest MV among creatures p1 controls (Deadbridge Goliath MV=4).
        gy_power = exact_numeric_characteristic(
            jalopy, game.engine._effective_card_data(jalopy), "power"
        )
        self.assertEqual(gy_power, 4)

        # Announce activation targeting Grizzly Bears; snapshot BEFORE graveyard departure.
        item = self._make_scavenge_stack_item(
            game.engine,
            seat=p1,
            source_card=jalopy,
            program=program,
            target_ref=bear.ref,
            target_logical_id=bear.logical_object_id,
        )
        self.assertTrue(is_dynamic_scavenge_item(game.engine, item))
        game.state.stack.append(item)

        pin_dynamic_scavenge_departures(game.engine, (jalopy,), error_type=DynamicScavengeError)
        self.assertEqual(item.context[SCAVENGE_LKI_CONTEXT_KEY]["power"], 4)

        # Pay exile-as-cost via canonical ZoneTransitionOwner.
        game.engine.move_card(jalopy.object_id, "exile", reason="Scavenge exile cost")
        self.assertIn(SCAVENGE_PAID_EXILE_CONTEXT_KEY, item.context)
        self.assertEqual(jalopy.zone, "exile")
        self.assertEqual(item.context[SCAVENGE_PAID_EXILE_CONTEXT_KEY], jalopy.logical_object_id)

        # Ruling 22439: destroy the highest-MV creature (MV 4 -> only MV 2 remains) AFTER activation.
        game.engine.move_card(goliath.object_id, "graveyard", reason="Destroyed in response")
        # Also move Jalopy out of exile back to graveyard to verify LKI never re-reads.
        pin_dynamic_scavenge_departures(game.engine, (jalopy,), error_type=DynamicScavengeError)
        game.engine.move_card(jalopy.object_id, "graveyard", reason="Moved after exile payment")
        self.assertEqual(dynamic_scavenge_power(game.engine, item), 4)

        # Resolve: binds canonical place_counters with amount=4 and applies via FixedCounterPlacementHandler.
        bound = bind_dynamic_scavenge_effect(game.engine, item, dynamic_scavenge_effect())
        self.assertIsNotNone(bound)
        self.assertEqual(bound["op"], "place_counters")
        self.assertEqual(bound["card"], bear.ref)
        self.assertEqual(bound["counter"], SCAVENGE_COUNTER_NAME)
        self.assertEqual(bound["amount"], 4)
        self.assertEqual(bound["source"], jalopy.ref)

        self._apply_bound_counter_effect(game.engine, p1, bound)
        self.assertEqual(bear.counters.get("+1/+1", 0), 4)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        # Replay hash match.
        game.state.stack.pop()
        assert_replay_hash_match(self, self, game)

    def test_boneyard_mycodrax_all_zone_pt_and_graveyard_mutation_invariance(self) -> None:
        myco_rec = require_catalog_card(self, self.db, _MYCODRAX_NAME)
        game = self.session(74200102)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("dyn-scav-myco", "p2-hand")
        hidden = self.add(game.engine, "Forest", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        self._register_card_cda(game.engine, myco_rec)
        oracle_line = _scavenge_line(myco_rec.oracle_text)
        spec = parse_dynamic_scavenge_spec(
            record=myco_rec,
            material_line=_scavenge_material_line(oracle_line),
            oracle_line=oracle_line,
            line_index=myco_rec.oracle_text.splitlines().index(oracle_line),
            printed_power=myco_rec.power,
        )
        assert spec is not None
        program = _register_dynamic_scavenge_program(game.engine, myco_rec, registry=self.registry, spec=spec)

        # Put Mycodrax + 3 other creatures + 1 noncreature in p1's graveyard; 1 creature in p2's graveyard.
        myco = self.add(game.engine, _MYCODRAX_NAME, seat=p1, zone="graveyard", ref="scav-myco")
        gy_c1 = self.add(game.engine, "Grizzly Bears", seat=p1, zone="graveyard", ref="scav-gy-c1")
        gy_c2 = self.add(game.engine, "Llanowar Elves", seat=p1, zone="graveyard", ref="scav-gy-c2")
        gy_c3 = self.add(game.engine, "Isamaru, Hound of Konda", seat=p1, zone="graveyard", ref="scav-gy-c3")
        self.add(game.engine, "Lightning Bolt", seat=p1, zone="graveyard", ref="scav-gy-bolt")
        self.add(game.engine, "Colossal Dreadmaw", seat=p2, zone="graveyard", ref="scav-p2-gy")
        target = self.add(game.engine, "Grizzly Bears", seat=p1, zone="battlefield", ref="scav-target")

        self.prepare(game, actor=p1, active=p1, mana={"B": 5})
        self.checkpoint(game)

        # Ruling 78304: P/T each equal number of OTHER creature cards in YOUR graveyard (3).
        data = game.engine._effective_card_data(myco)
        self.assertEqual(exact_numeric_characteristic(myco, data, "power"), 3)
        self.assertEqual(exact_numeric_characteristic(myco, data, "toughness"), 3)

        item = self._make_scavenge_stack_item(
            game.engine,
            seat=p1,
            source_card=myco,
            program=program,
            target_ref=target.ref,
            target_logical_id=target.logical_object_id,
        )
        game.state.stack.append(item)
        pin_dynamic_scavenge_departures(game.engine, (myco,), error_type=DynamicScavengeError)
        game.engine.move_card(myco.object_id, "exile", reason="Scavenge exile cost")
        self.assertIn(SCAVENGE_PAID_EXILE_CONTEXT_KEY, item.context)

        # Ruling 78305: exile ALL other creature cards from p1's graveyard in response.
        for gy_card in (gy_c1, gy_c2, gy_c3):
            game.engine.move_card(gy_card.object_id, "exile", reason="Graveyard hate in response")
        self.assertEqual(dynamic_scavenge_power(game.engine, item), 3)

        bound = bind_dynamic_scavenge_effect(game.engine, item, dynamic_scavenge_effect())
        self.assertIsNotNone(bound)
        self.assertEqual(bound["amount"], 3)
        self._apply_bound_counter_effect(game.engine, p1, bound)
        self.assertEqual(target.counters.get("+1/+1", 0), 3)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        game.state.stack.pop()
        assert_replay_hash_match(self, self, game)

    def test_zero_power_scavenge_is_clean_noop_and_keeps_exile(self) -> None:
        myco_rec = require_catalog_card(self, self.db, _MYCODRAX_NAME)
        game = self.session(74200103)
        p1 = "A"
        self._register_card_cda(game.engine, myco_rec)
        oracle_line = _scavenge_line(myco_rec.oracle_text)
        spec = parse_dynamic_scavenge_spec(
            record=myco_rec,
            material_line=_scavenge_material_line(oracle_line),
            oracle_line=oracle_line,
            line_index=myco_rec.oracle_text.splitlines().index(oracle_line),
            printed_power=myco_rec.power,
        )
        assert spec is not None
        program = _register_dynamic_scavenge_program(game.engine, myco_rec, registry=self.registry, spec=spec)

        myco = self.add(game.engine, _MYCODRAX_NAME, seat=p1, zone="graveyard", ref="scav-zero-myco")
        target = self.add(game.engine, "Grizzly Bears", seat=p1, zone="battlefield", ref="scav-zero-target")
        self.prepare(game, actor=p1, active=p1, mana={"B": 5})

        self.assertEqual(
            exact_numeric_characteristic(myco, game.engine._effective_card_data(myco), "power"),
            0,
        )
        item = self._make_scavenge_stack_item(
            game.engine,
            seat=p1,
            source_card=myco,
            program=program,
            target_ref=target.ref,
            target_logical_id=target.logical_object_id,
        )
        game.state.stack.append(item)
        pin_dynamic_scavenge_departures(game.engine, (myco,), error_type=DynamicScavengeError)
        game.engine.move_card(myco.object_id, "exile", reason="Scavenge exile cost")
        self.assertIn(SCAVENGE_PAID_EXILE_CONTEXT_KEY, item.context)

        bound = bind_dynamic_scavenge_effect(game.engine, item, dynamic_scavenge_effect())
        self.assertIsNotNone(bound)
        self.assertEqual(bound["amount"], 0)
        self._apply_bound_counter_effect(game.engine, p1, bound)
        self.assertEqual(target.counters.get("+1/+1", 0), 0)
        self.assertEqual(myco.zone, "exile")

    def test_target_illegality_cr4007_and_rollback_hash_invariance(self) -> None:
        jalopy_rec = require_catalog_card(self, self.db, _JALOPY_NAME)
        game = self.session(74200104)
        p1 = "A"
        self._register_card_cda(game.engine, jalopy_rec)
        oracle_line = _scavenge_line(jalopy_rec.oracle_text)
        spec = parse_dynamic_scavenge_spec(
            record=jalopy_rec,
            material_line=_scavenge_material_line(oracle_line),
            oracle_line=oracle_line,
            line_index=jalopy_rec.oracle_text.splitlines().index(oracle_line),
            printed_power=jalopy_rec.power,
        )
        assert spec is not None
        program = _register_dynamic_scavenge_program(game.engine, jalopy_rec, registry=self.registry, spec=spec)

        jalopy = self.add(game.engine, _JALOPY_NAME, seat=p1, zone="graveyard", ref="scav-rb-jalopy")
        target = self.add(game.engine, "Grizzly Bears", seat=p1, zone="battlefield", ref="scav-rb-target")
        self.prepare(game, actor=p1, active=p1, mana={"G": 3})

        item = self._make_scavenge_stack_item(
            game.engine,
            seat=p1,
            source_card=jalopy,
            program=program,
            target_ref=target.ref,
            target_logical_id=target.logical_object_id,
        )
        game.state.stack.append(item)

        # Reject payment without prior graveyard LKI snapshot (state hash unchanged).
        assert_rollback_unchanged(
            self,
            game,
            lambda: record_dynamic_scavenge_payment(game.engine, jalopy, error_type=DynamicScavengeError),
            expected_exception=DynamicScavengeError,
        )
        # Snapshot properly, pay exile cost, then verify duplicate payment is rejected without mutation.
        pin_dynamic_scavenge_departures(game.engine, (jalopy,), error_type=DynamicScavengeError)
        game.engine.move_card(jalopy.object_id, "exile", reason="Scavenge exile cost")
        self.assertIn(SCAVENGE_PAID_EXILE_CONTEXT_KEY, item.context)
        assert_rollback_unchanged(
            self,
            game,
            lambda: record_dynamic_scavenge_payment(game.engine, jalopy, error_type=DynamicScavengeError),
            expected_exception=DynamicScavengeError,
        )
        # Reject mutated effect payload without state change.
        assert_rollback_unchanged(
            self,
            game,
            lambda: bind_dynamic_scavenge_effect(
                game.engine,
                item,
                {**dynamic_scavenge_effect(), "amount_source": "wrong"},
            ),
            expected_exception=DynamicScavengeError,
        )

        # CR 400.7: target blinks (leaves battlefield and re-enters with a new logical_object_id).
        old_ref = target.ref
        game.engine.move_card(target.object_id, "exile", reason="Blink out")
        game.engine.move_card(target.object_id, "battlefield", reason="Blink in")
        self.assertEqual(target.ref, old_ref)
        # Ability fizzles (returns None) while Jalopy remains exiled.
        self.assertIsNone(bind_dynamic_scavenge_effect(game.engine, item, dynamic_scavenge_effect()))
        self.assertEqual(jalopy.zone, "exile")
        self.assertEqual(target.counters.get("+1/+1", 0), 0)

        # Phased-out creature target also fails revalidation.
        item2 = self._make_scavenge_stack_item(
            game.engine,
            seat=p1,
            source_card=jalopy,
            program=program,
            target_ref=target.ref,
            target_logical_id=target.logical_object_id,
        )
        target.phased_out = True
        self.assertIsNone(bind_dynamic_scavenge_effect(game.engine, item2, dynamic_scavenge_effect()))

    def test_e2e_catalog_action_dodgy_jalopy(self) -> None:
        rec = require_catalog_card(self, self.db, _JALOPY_NAME)
        self.assertEqual(rec.oracle_id, _JALOPY_OID)
        game = self.session(74200201)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("jalopy-e2e", "p2-hand")
        hidden = self.add(game.engine, "Mountain", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        jalopy = self.add(game.engine, _JALOPY_NAME, seat=p1, zone="graveyard", ref="jalopy-gy")
        big = self.add(game.engine, "Ghalta, Primal Hunger", seat=p1, zone="battlefield", ref="jalopy-big")
        target = self.add(game.engine, "Grizzly Bears", seat=p1, zone="battlefield", ref="jalopy-tgt")
        for idx in range(3):
            self.add(game.engine, "Forest", seat=p1, zone="battlefield", ref=f"jalopy-f-{idx}")
        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p2}", {"a": "pass"}),
        )
        # Activate Scavenge from graveyard via live unmodified game.act(...)
        pkt = game.packet(f"pilot:{p1}", full=True)
        legal = (pkt.get("decision") or {}).get("legal_actions") or []
        scav_act = next(
            (a for a in legal if a.get("action") == "activate" and jalopy.ref in str(a)),
            None,
        )
        self.assertIsNotNone(scav_act, f"Expected live Scavenge offer for {jalopy.ref}; got {legal!r}")
        res = game.act(f"pilot:{p1}", {"action_id": scav_act["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(game.state.cards[jalopy.object_id].zone, "exile")
        # Remove the highest-MV creature before resolution -> LKI graveyard power (12) still applies!
        game.engine.move_card(big.object_id, "graveyard", reason="test.remove_big")
        for _ in range(40):
            if not game.state.stack:
                break
            principals = list(game.pending_principals())
            if not principals:
                break
            principal = principals[0]
            dec = game.packet(principal, full=True).get("decision") or {}
            if dec.get("kind") == "priority":
                res = game.act(principal, {"a": "pass"})
                self.assertTrue(res.ok, res.summary)
            else:
                self.fail(f"Unexpected decision {dec.get('kind')!r}: {dec!r}")
        self.assertEqual(game.state.cards[target.object_id].counters.get("+1/+1", 0), 12)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)

    def test_e2e_catalog_action_boneyard_mycodrax(self) -> None:
        rec = require_catalog_card(self, self.db, _MYCODRAX_NAME)
        self.assertEqual(rec.oracle_id, _MYCODRAX_OID)
        game = self.session(74200202)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("myco-e2e", "p2-hand")
        hidden = self.add(game.engine, "Mountain", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        myco = self.add(game.engine, _MYCODRAX_NAME, seat=p1, zone="graveyard", ref="myco-gy")
        self.add(game.engine, "Grizzly Bears", seat=p1, zone="graveyard", ref="myco-gy-cre-1")
        self.add(game.engine, "Llanowar Elves", seat=p1, zone="graveyard", ref="myco-gy-cre-2")
        target = self.add(game.engine, "Grizzly Bears", seat=p1, zone="battlefield", ref="myco-tgt")
        for idx in range(5):
            self.add(game.engine, "Swamp", seat=p1, zone="battlefield", ref=f"myco-s-{idx}")
        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p2}", {"a": "pass"}),
        )
        pkt = game.packet(f"pilot:{p1}", full=True)
        legal = (pkt.get("decision") or {}).get("legal_actions") or []
        scav_act = next(
            (a for a in legal if a.get("action") == "activate" and myco.ref in str(a)),
            None,
        )
        self.assertIsNotNone(scav_act, f"Expected live Scavenge offer for {myco.ref}; got {legal!r}")
        res = game.act(f"pilot:{p1}", {"action_id": scav_act["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(game.state.cards[myco.object_id].zone, "exile")
        for _ in range(40):
            if not game.state.stack:
                break
            principals = list(game.pending_principals())
            if not principals:
                break
            principal = principals[0]
            dec = game.packet(principal, full=True).get("decision") or {}
            if dec.get("kind") == "priority":
                res = game.act(principal, {"a": "pass"})
                self.assertTrue(res.ok, res.summary)
            else:
                self.fail(f"Unexpected decision {dec.get('kind')!r}: {dec!r}")
        # 2 OTHER creature cards in GY before exile (bear + elf) -> 2 +1/+1 counters!
        self.assertEqual(game.state.cards[target.object_id].counters.get("+1/+1", 0), 2)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
