"""Focused unit and live-engine E2E tests for command-zone sacrifice-power emblems."""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT, packet_without_decision_capability, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.abilities import ActivatedAbility
from quorune.carddb import CardDatabase
from quorune.compiler import emblem_nodes
from quorune.compiler.activated_costs import activated_ability_cost
from quorune.compiler.ir_model import SourceSpan
from quorune.continuous_effect_model import ContinuousOperation, Layer
from quorune.continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect
from quorune.deck import DeckDefinition, DeckEntry
from quorune.emblem_program_model import (
    CompiledEmblemSpec, EMBLEM_CHILD_COVERAGE, EMBLEM_PROGRAM_CAPABILITY, EmblemAbilityProgram,
)
from quorune.emblem_programs import command_emblem_programs
from quorune.emblems import create_compiled_emblem, create_emblem
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import sacrifice_power_emblem as owner
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.semantic_runtime.activated_abilities import activated_ability_catalog_descriptor
from quorune.semantics import SemanticProgram
from scripts.build_test_database import build_fixture_database


EXACT_EMBLEM_LINE = (
    '{1}{B}, Sacrifice a creature: '
    "You gain X life and draw X cards, where X is the sacrificed creature's power."
)
GENERIC_COMMANDER = "Generic Bound Commander"
GENERIC_LAND = "Generic Bound Plains"
GENERIC_BODY = "Generic Bound Body"
SENTINEL_CARD_NAME = "Generic Private Sentinel"
SOURCE_ORACLE_ID = "00000000-0000-4000-8000-000000770101"


def _load_manifest_raw_and_capabilities() -> tuple[dict, list[dict]]:
    manifest_path = ROOT / "quorune/rules/capability-registry.json"
    raw = json.loads(manifest_path.read_bytes())
    capabilities: list[dict] = []
    for shard in raw.pop("shards", ()):
        shard_raw = json.loads((manifest_path.parent / shard["path"]).read_bytes())
        capabilities.extend(shard_raw["capabilities"])
    for key in ("capability_count", "format", "shard_count"):
        raw.pop(key, None)
    return raw, capabilities


def _registry_without_capability(capability_id: str) -> CapabilityRegistry:
    raw, capabilities = _load_manifest_raw_and_capabilities()
    raw["capabilities"] = [row for row in capabilities if row["id"] != capability_id]
    return CapabilityRegistry(raw)


def _registry_with_trusted_capability(base: CapabilityRegistry) -> CapabilityRegistry:
    """Return a cloned registry with the new capability marked trusted for unit/E2E tests."""
    import copy

    raw, capabilities = _load_manifest_raw_and_capabilities()
    template = next(row for row in capabilities if row["id"] == EMBLEM_PROGRAM_CAPABILITY)
    synthetic = copy.deepcopy(template)
    synthetic.update(
        {
            "id": owner.CAPABILITY,
            "status": "trusted",
            "dependencies": [dep for dep in owner.DEPENDENCIES if dep != owner.CAPABILITY],
            "implementation_components": ["quorune.rules.sacrifice_power_emblem"],
            "official_rules": ["107.1b", "114.1", "114.2", "114.3", "114.4", "114.5", "119.4", "119.8", "121.2", "400.7", "602.2", "608.2c", "608.2h", "613.4"],
            "positive_tests": ["tests.test_sacrifice_power_emblem"],
            "negative_tests": ["tests.test_sacrifice_power_emblem"],
            "interaction_tests": ["tests.test_sacrifice_power_emblem"],
            "multiplayer_tests": ["tests.test_sacrifice_power_emblem"],
            "privacy_tests": ["tests.test_sacrifice_power_emblem"],
            "replay_tests": ["tests.test_sacrifice_power_emblem"],
            "required_evidence": ["positive", "negative", "interaction", "multiplayer", "privacy", "replay"],
            "blockers": [],
            "applicability": {
                **synthetic["applicability"],
                "summary": "Command-zone emblem activated ability sacrificing a creature to gain life and draw cards equal to its LKI power.",
            },
        }
    )
    existing_index = next(
        (idx for idx, row in enumerate(capabilities) if row["id"] == owner.CAPABILITY),
        None,
    )
    if existing_index is None:
        raw["capabilities"] = [*capabilities, synthetic]
    else:
        replaced = list(capabilities)
        replaced[existing_index] = synthetic
        raw["capabilities"] = replaced
    return CapabilityRegistry(raw)


def _canonical_closure(caps: tuple[str, ...]):
    from quorune.rules.capabilities import CapabilityClosure

    ordered = tuple(sorted(set(caps)))
    return CapabilityClosure(
        requested=ordered,
        reachable=ordered,
        profile="commander_review",
        trusted=True,
        blockers=(),
        registry_fingerprint="0" * 64,
        evidence_fingerprint="1" * 64,
        fingerprint="2" * 64,
    )


def _canonical_program(
    *,
    key: str = f"{SOURCE_ORACLE_ID}:ability:granted:front:n3:emblem:1",
    oracle_id: str = SOURCE_ORACLE_ID,
    line: str = EXACT_EMBLEM_LINE,
) -> SemanticProgram:
    spec = owner.parse_sacrifice_power_emblem_text(line)
    assert spec is not None
    ability = spec.to_activated_ability(ability_id="ab1", line_index=0, semantic_key=key)
    handler = activated_ability_catalog_descriptor(ability, requires_complete_card_program=True)
    caps = tuple(sorted((*owner.DEPENDENCIES, EMBLEM_PROGRAM_CAPABILITY)))
    return SemanticProgram(
        key=key,
        label="Sacrifice-power emblem ability",
        oracle_id=oracle_id,
        ability_id="ability:granted:front:n3:emblem:1",
        event="activate",
        active_zone="command",
        effects=list(owner.effects()),
        handlers=[handler],
        cost_schema=activated_ability_cost(ability),
        target_schema=None,
        event_condition=None,
        trigger_limit=None,
        coverage=[EMBLEM_CHILD_COVERAGE, owner.MECHANIC],
        capability_dependencies=list(caps),
        capability_closure=_canonical_closure(caps).to_dict(),
        provenance={"granted_only": True, "template_id": owner.TEMPLATE},
    )


class SacrificePowerEmblemUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.base_registry = load_default_capability_registry()
        cls.trusted_registry = _registry_with_trusted_capability(cls.base_registry)

    def test_parser_accepts_canonical_and_general_fixed_mana_costs(self) -> None:
        parsed = owner.parse_sacrifice_power_emblem_text(EXACT_EMBLEM_LINE)
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(parsed.mana_text, "{1}{B}")
        self.assertEqual(parsed.mana_pairs, (("B", 1), ("GENERIC", 1)))
        self.assertEqual(parsed.cost_text, "{1}{B}, Sacrifice a creature")
        self.assertEqual(parsed.effect_text, owner.EFFECT_SENTENCE)
        self.assertEqual(
            parsed.mana_bundle(),
            {"GENERIC": 1, "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0},
        )

        # Curly apostrophe and normalized whitespace
        curly = (
            "  {2}{B}{B},  Sacrifice a creature:  "
            "You gain X life and draw X cards, where X is the sacrificed creature\u2019s power.  "
        )
        curly_parsed = owner.parse_sacrifice_power_emblem_text(curly)
        self.assertIsNotNone(curly_parsed)
        assert curly_parsed is not None
        self.assertEqual(curly_parsed.mana_pairs, (("B", 2), ("GENERIC", 2)))

        # Additional ordinary fixed mana costs
        for mana_cost, expected_pairs in (
            ("{B}", (("B", 1),)),
            ("{1}", (("GENERIC", 1),)),
            ("{C}", (("C", 1),)),
            ("{W}{U}", (("U", 1), ("W", 1))),
        ):
            with self.subTest(mana_cost=mana_cost):
                spec = owner.parse_sacrifice_power_emblem_text(
                    f"{mana_cost}, Sacrifice a creature: {owner.EFFECT_SENTENCE}"
                )
                self.assertIsNotNone(spec)
                assert spec is not None
                self.assertEqual(spec.mana_pairs, expected_pairs)

        ability = parsed.to_activated_ability(semantic_key="test:emblem:1")
        self.assertIsInstance(ability, ActivatedAbility)
        self.assertEqual(ability.zones, ("command",))
        self.assertFalse(ability.mana_ability)
        self.assertFalse(ability.sorcery_speed)
        self.assertEqual(len(ability.choices), 1)
        self.assertEqual(ability.choices[0].kind, "sacrifice")
        self.assertEqual(ability.choices[0].card_type, "creature")
        self.assertFalse(ability.choices[0].another)

    def test_parser_fails_closed_on_malformed_and_nearby_unsupported_wordings(self) -> None:
        bad_inputs = (
            None,
            123,
            "",
            "Sacrifice a creature: You gain X life and draw X cards, where X is the sacrificed creature's power.",
            "{0}, Sacrifice a creature: You gain X life and draw X cards, where X is the sacrificed creature's power.",
            "{X}{B}, Sacrifice a creature: You gain X life and draw X cards, where X is the sacrificed creature's power.",
            "{B/P}, Sacrifice a creature: You gain X life and draw X cards, where X is the sacrificed creature's power.",
            "{2/B}, Sacrifice a creature: You gain X life and draw X cards, where X is the sacrificed creature's power.",
            "{B/W}, Sacrifice a creature: You gain X life and draw X cards, where X is the sacrificed creature's power.",
            "{S}, Sacrifice a creature: You gain X life and draw X cards, where X is the sacrificed creature's power.",
            "{1}{b}, Sacrifice a creature: You gain X life and draw X cards, where X is the sacrificed creature's power.",
            "{B}{1}, Sacrifice a creature: You gain X life and draw X cards, where X is the sacrificed creature's power.",
            "{1}{B}, {T}, Sacrifice a creature: You gain X life and draw X cards, where X is the sacrificed creature's power.",
            "{1}{B}, Pay 2 life, Sacrifice a creature: You gain X life and draw X cards, where X is the sacrificed creature's power.",
            "{1}{B}, Discard a card, Sacrifice a creature: You gain X life and draw X cards, where X is the sacrificed creature's power.",
            "{1}{B}, Exile this emblem, Sacrifice a creature: You gain X life and draw X cards, where X is the sacrificed creature's power.",
            "{1}{B}, Sacrifice another creature: You gain X life and draw X cards, where X is the sacrificed creature's power.",
            "{1}{B}, Sacrifice a nontoken creature: You gain X life and draw X cards, where X is the sacrificed creature's power.",
            "{1}{B}, Sacrifice a creature token: You gain X life and draw X cards, where X is the sacrificed creature's power.",
            "{1}{B}, Sacrifice two creatures: You gain X life and draw X cards, where X is the sacrificed creature's power.",
            "{1}{B}, Sacrifice a creature: You gain X life and draw X cards, where X is the sacrificed creature's toughness.",
            "{1}{B}, Sacrifice a creature: You gain X life and draw X cards, where X is the sacrificed creature's mana value.",
            "{1}{B}, Sacrifice a creature: You lose X life and draw X cards, where X is the sacrificed creature's power.",
            "{1}{B}, Sacrifice a creature: You gain X life and may draw X cards, where X is the sacrificed creature's power.",
            "{1}{B}, Sacrifice a creature: You gain X life and draw up to X cards, where X is the sacrificed creature's power.",
            "{1}{B}, Sacrifice a creature: Draw X cards and gain X life, where X is the sacrificed creature's power.",
            "{1}{B}, Sacrifice a creature: Target player gains X life and draws X cards, where X is the sacrificed creature's power.",
            "{1}{B}, Sacrifice a creature: Each opponent loses X life, where X is the sacrificed creature's power.",
            "{1}{B}, Sacrifice a creature: You gain X life and draw X cards, where X is the sacrificed creature's power. Activate only as a sorcery.",
            "{1}{B}, Sacrifice a creature: You gain X life and draw X cards, where X is the sacrificed creature's power. Activate only once each turn.",
            "{1}{B}, Sacrifice a creature: You gain X life and draw X cards, where X is the sacrificed creature's power",
            "{1}{B}, Sacrifice a creature:\nYou gain X life and draw X cards, where X is the sacrificed creature's power.",
        )
        for bad in bad_inputs:
            with self.subTest(bad=bad):
                self.assertIsNone(owner.parse_sacrifice_power_emblem_text(bad))

    def test_closed_schemas_clamp_and_program_mutation_checks(self) -> None:
        self.assertEqual(owner.clamped_amount(-7), 0)
        self.assertEqual(owner.clamped_amount(0), 0)
        self.assertEqual(owner.clamped_amount(5), 5)
        with self.assertRaises(ValueError):
            owner.clamped_amount(True)  # type: ignore[arg-type]

        fact = owner.PaidSacrificePowerFact(
            semantic_key="k1",
            source_logical_object_id="E@1",
            paid_ref="C1",
            paid_logical_object_id="C1@1",
            lki_power=-4,
        )
        self.assertEqual(fact.clamped_amount, 0)
        self.assertEqual(owner.PaidSacrificePowerFact.from_dict(fact.to_dict()), fact)
        for bad_fact in (
            None,
            {**fact.to_dict(), "extra": 1},
            {k: v for k, v in fact.to_dict().items() if k != "lki_power"},
            {**fact.to_dict(), "lki_power": True},
            {**fact.to_dict(), "schema_version": 2},
            {**fact.to_dict(), "paid_ref": " "},
        ):
            with self.subTest(bad_fact=bad_fact):
                with self.assertRaises(ValueError):
                    owner.PaidSacrificePowerFact.from_dict(bad_fact)

        unbound = owner.effect_payload()
        self.assertEqual(owner.validate_effect(unbound, materialized=False), unbound)
        bound = {
            **unbound,
            "controller": "A",
            "lki_power": 3,
            "paid_ref": "C1",
            "paid_logical_object_id": "C1@1",
        }
        self.assertEqual(owner.validate_effect(bound, materialized=True), bound)
        for bad_unbound in (
            {**unbound, "controller": "A"},
            {**unbound, "extra": 1},
            {**unbound, "op": "other"},
            {**unbound, owner.FIELD: 99},
        ):
            with self.assertRaises(ValueError):
                owner.validate_effect(bad_unbound, materialized=False)
        for bad_bound in (
            unbound,
            {**bound, "controller": "$controller"},
            {**bound, "lki_power": False},
            {**bound, "paid_ref": ""},
            {**bound, "extra": 1},
        ):
            with self.assertRaises(ValueError):
                owner.validate_effect(bad_bound, materialized=True)

        program = _canonical_program()
        self.assertEqual(owner.runtime_dependencies(program), owner.DEPENDENCIES)
        self.assertTrue(owner.is_closed(program))
        base_fields = {
            "key": program.key,
            "oracle_id": program.oracle_id,
            "ability_id": program.ability_id,
            "event": program.event,
            "active_zone": program.active_zone,
            "effects": list(program.effects),
            "handlers": list(program.handlers),
            "cost_schema": program.cost_schema,
            "target_schema": program.target_schema,
            "event_condition": program.event_condition,
            "trigger_limit": program.trigger_limit,
            "coverage": list(program.coverage),
            "capability_dependencies": list(program.capability_dependencies),
            "provenance": dict(program.provenance),
        }
        for mutation in (
            {"active_zone": "battlefield"},
            {"event": "spell.cast"},
            {"coverage": [owner.MECHANIC]},
            {"provenance": {"granted_only": False, "template_id": owner.TEMPLATE}},
            {"target_schema": {"count": 1}},
            {"event_condition": {"field": "x", "op": "eq", "value": 1}},
            {"trigger_limit": {"per_turn": 1}},
            {"handlers": []},
            {"effects": []},
            {"effects": [{**unbound, "extra": 1}]},
            {"cost_schema": {**program.cost_schema, "tap_source": True}},
        ):
            with self.subTest(mutation=mutation):
                mutated = SimpleNamespace(**{**base_fields, **mutation})
                with self.assertRaises(ValueError):
                    owner.runtime_dependencies(mutated)
                self.assertFalse(owner.is_closed(mutated))

        missing_cap = SimpleNamespace(**{**base_fields, "capability_dependencies": [EMBLEM_PROGRAM_CAPABILITY]})
        self.assertFalse(owner.is_closed(missing_cap))

    def test_compiler_helper_gates_on_capability_and_mutation(self) -> None:
        from quorune.compiler.dependency_gate import DependencyGate
        from quorune.rules.capabilities import CapabilityClosure

        span = SourceSpan(start=0, end=len(EXACT_EMBLEM_LINE), line=3)
        record = SimpleNamespace(oracle_id=SOURCE_ORACLE_ID)

        # Registry missing the capability fails closed
        blocked = emblem_nodes._sacrifice_power_emblem_child(
            EXACT_EMBLEM_LINE,
            record=record,
            face_id="front",
            node_id="n3:emblem-ability:1",
            span=span,
            registry=_registry_without_capability(owner.CAPABILITY),
            profile="commander_review",
        )
        self.assertIsNone(blocked)

        # Synthetic registry without matching verified evidence also fails closed
        unverified = emblem_nodes._sacrifice_power_emblem_child(
            EXACT_EMBLEM_LINE,
            record=record,
            face_id="front",
            node_id="n3:emblem-ability:1",
            span=span,
            registry=self.trusted_registry,
            profile="commander_review",
        )
        self.assertIsNone(unverified)

        # Registered & verified default registry compiles the exact OracleNode
        default_node = emblem_nodes._sacrifice_power_emblem_child(
            EXACT_EMBLEM_LINE,
            record=record,
            face_id="front",
            node_id="n3:emblem-ability:1",
            span=span,
            registry=self.base_registry,
            profile="commander_review",
        )
        self.assertIsNotNone(default_node)

        # With an open verified capability gate -> exact OracleNode
        caps = tuple(sorted((*owner.DEPENDENCIES, EMBLEM_PROGRAM_CAPABILITY)))
        closure = CapabilityClosure(
            requested=caps,
            reachable=caps,
            profile="commander_review",
            trusted=True,
            blockers=(),
            registry_fingerprint="0" * 64,
            evidence_fingerprint="1" * 64,
            fingerprint="2" * 64,
        )
        open_gate = DependencyGate(blockers=(), capabilities=caps, closure=closure)
        with patch("quorune.compiler.dependency_gate.explicit_capabilities_gate", return_value=open_gate):
            node = emblem_nodes._sacrifice_power_emblem_child(
                EXACT_EMBLEM_LINE,
                record=record,
                face_id="front",
                node_id="n3:emblem-ability:1",
                span=span,
                registry=self.trusted_registry,
                profile="commander_review",
            )
            self.assertIsNotNone(node)
            assert node is not None
            self.assertEqual(node.kind, "granted_activated_ability")
            self.assertEqual(node.active_zone, "command")
            self.assertEqual(node.event, "activate")
            self.assertTrue(node.exact)
            self.assertTrue(node.lowerable)
            self.assertEqual(node.template_id, owner.TEMPLATE)
            self.assertIn(EMBLEM_CHILD_COVERAGE, node.runtime_coverage)
            self.assertIn(owner.CAPABILITY, node.capability_dependencies)
            self.assertEqual(node.effects, owner.effects())
            self.assertEqual(len(node.handlers), 1)
            expected_key = f"{SOURCE_ORACLE_ID}:ability:granted:front:n3:emblem:1"
            self.assertEqual(node.handlers[0]["ability"]["builtin_semantic_key"], expected_key)

            # Mutation: withdrawing parser match fails closed
            with patch.object(owner, "parse_sacrifice_power_emblem_text", return_value=None):
                self.assertIsNone(
                    emblem_nodes._sacrifice_power_emblem_child(
                        EXACT_EMBLEM_LINE,
                        record=record,
                        face_id="front",
                        node_id="n3:emblem-ability:1",
                        span=span,
                        registry=self.trusted_registry,
                        profile="commander_review",
                    )
                )


class RegisteredSacrificePowerEmblemTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Registered command activation",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 35)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_registered_loyalty_child_activates_after_creator_dies_and_replays(self) -> None:
        import scenario_protocol_fixture as scenario
        from quorune.compiler.program_generation import _is_closed_effect_program

        game = self.session(80402009)
        engine = game.engine
        creator = self.add(engine, "Ob Nixilis of the Black Oath", ref="emblem-creator")
        creator.counters["loyalty"] = 8
        creature = self.add(engine, "Grizzly Bears", ref="emblem-sacrifice")
        child, = [
            p for p in engine.semantics.programs_for_oracle(creator.oracle_id)
            if p.active_zone == "command" and p.event == "activate"
        ]
        self.assertTrue(engine.semantic_program_is_current_trusted(child))
        self.assertFalse(child.requires_arbiter)
        self.assertTrue(_is_closed_effect_program(child))
        reduced = [cap for cap in child.capability_dependencies if cap != EMBLEM_PROGRAM_CAPABILITY]
        for mutant in (
            replace(child, cost_schema=None),
            replace(child, effects=[{**child.effects[0], owner.FIELD: 2}]),
            replace(child, provenance={**child.provenance, "granted_only": False}),
            replace(
                child, capability_dependencies=reduced,
                capability_closure=self.registry.closure(reduced, profile="commander_review").to_dict(),
            ),
        ):
            self.assertFalse(_is_closed_effect_program(mutant))

        def offered(source):
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            return [row["id"] for row in actions if row["id"].startswith(f"activate:{source.ref}:")]

        scenario.prepare_checkpoint(self, game, mana={"C": 1, "B": 1})
        ultimate = f"activate:{creator.ref}:ab3"
        self.assertIn(ultimate, offered(creator))
        result = game.act("pilot:A", {"action_id": ultimate, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(game.state.cards[creator.object_id].zone, "graveyard")
        self.resolve_top(game)
        emblem, = [c for c in game.state.cards.values() if c.object_kind == "emblem"]
        ability, = engine._activated_abilities(emblem)
        self.assertEqual(ability.builtin_semantic_key, child.key)
        action, = offered(emblem)
        before = game.state.players["A"].life, len(game.state.players["A"].zones["hand"])
        result = game.act("pilot:A", {"action_id": action, "pay": "auto", "cost_cards": [creature.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(game.state.cards[creature.object_id].zone, "graveyard")
        self.resolve_top(game)
        player = game.state.players["A"]
        self.assertEqual((player.life, len(player.zones["hand"])), (before[0] + 2, before[1] + 2))
        self.replay(game)


class SacrificePowerEmblemEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        cards = [
            row
            for row in base["cards"]
            if row["name"] in {GENERIC_COMMANDER, GENERIC_LAND, GENERIC_BODY}
        ]
        cards.append(
            {
                **cards[0],
                "oracle_id": "00000000-0000-4000-8000-000000770199",
                "name": SENTINEL_CARD_NAME,
                "type_line": "Creature \u2014 Spirit",
                "mana_cost": "{W}",
                "cmc": 1,
                "oracle_text": "",
                "power": "1",
                "toughness": "1",
                "colors": ["W"],
                "color_identity": ["W"],
                "keywords": [],
            }
        )
        cards.append(
            {
                **cards[0],
                "oracle_id": "00000000-0000-4000-8000-000000770198",
                "name": "Generic Life Doubler",
                "type_line": "Enchantment",
                "mana_cost": "{W}",
                "cmc": 1,
                "oracle_text": "If you would gain life, you gain twice that much life instead.",
                "power": None,
                "toughness": None,
                "colors": ["W"],
                "color_identity": ["W"],
                "keywords": [],
            }
        )
        cards.append(
            {
                **cards[0],
                "oracle_id": "00000000-0000-4000-8000-000000770197",
                "name": "Generic Life Prohibition",
                "type_line": "Enchantment",
                "mana_cost": "{R}",
                "cmc": 1,
                "oracle_text": "Players can't gain life.",
                "power": None,
                "toughness": None,
                "colors": ["R"],
                "color_identity": ["R"],
                "keywords": [],
            }
        )
        fixture = folder / "sacrifice-power-emblem.json"
        fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf-8")
        db_path = folder / "sacrifice-power-emblem.sqlite3"
        build_fixture_database([fixture], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = _registry_with_trusted_capability(load_default_capability_registry())
        cls.deck = DeckDefinition(
            "Sacrifice power emblem",
            [DeckEntry(GENERIC_COMMANDER, 1, "commander"), DeckEntry(GENERIC_LAND, 30)],
            [GENERIC_COMMANDER],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def _register_program(self, engine, program: SemanticProgram) -> None:
        engine.semantics._programs[program.key] = program

    def _make_emblem(self, engine, seat: str = "A"):
        ref = create_emblem(
            engine,
            seat,
            abilities=(EXACT_EMBLEM_LINE,),
            display_label="Emblem",
            reason="sacrifice-power emblem test",
        )
        return next(card for card in engine.state.cards.values() if card.ref == ref)

    def _add_layer7c_pt_mod(self, engine, card, power_delta: int, toughness_delta: int) -> None:
        create_resolution_continuous_effect(
            engine,
            source=ResolutionEffectSource(f"l7c-{card.object_id}-{power_delta}-{toughness_delta}"),
            targets=(card,),
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            operations=(ContinuousOperation("modify_power_toughness", (power_delta, toughness_delta)),),
        )

    def _make_stack_item(self, program: SemanticProgram, emblem, fact: dict, *, controller: str = "A", resolving: bool = True):
        return SimpleNamespace(
            kind="activated_ability",
            semantic_key=program.key,
            controller=controller,
            context={
                "currently_resolving": resolving,
                "source_logical_object_id": emblem.logical_object_id,
                "cost_objects": [fact["paid_ref"]],
                owner.PAID_POWER_CONTEXT: fact,
            },
        )

    def _trusted_program(self, engine, program: SemanticProgram):
        self._register_program(engine, program)
        return patch.object(engine, "semantic_program_is_current_trusted", return_value=True)

    def test_compiled_command_activation_accepts_only_the_closed_trusted_cost(self) -> None:
        game = self.session(80402002)
        engine = game.engine
        program = _canonical_program()
        reference = EmblemAbilityProgram(
            semantic_key=program.key, kind="activated", event="activate", text=EXACT_EMBLEM_LINE,
            capabilities=tuple(sorted(program.capability_dependencies)),
        )
        spec = CompiledEmblemSpec(oracle_id=program.oracle_id, abilities=(reference,))
        before = authoritative_state_hash(game.state)
        with self._trusted_program(engine, replace(program, cost_schema=None)):
            with self.assertRaises(GameRuleError):
                create_compiled_emblem(engine, "A", spec, reason="missing sacrifice cost")
        self._register_program(engine, program)
        with patch.object(engine, "semantic_program_is_current_trusted", return_value=False):
            with self.assertRaises(GameRuleError):
                create_compiled_emblem(engine, "A", spec, reason="untrusted command ability")
        self.assertEqual(authoritative_state_hash(game.state), before)
        with self._trusted_program(engine, program):
            ref = create_compiled_emblem(engine, "A", spec, reason="compiled command ability")
            emblem = next(c for c in game.state.cards.values() if c.ref == ref)
            self.assertIn(emblem.object_id, game.state.players["A"].zones["command"])
            self.assertEqual(command_emblem_programs(
                engine.semantics, emblem, program_is_trusted=engine.semantic_program_is_current_trusted,
            ), (program,))

    def test_command_ability_offer_payment_and_resolution_use_the_sacrificed_power(self) -> None:
        import scenario_protocol_fixture as scenario
        from quorune.rules.activation.query import activation_source_allowed

        game = self.session(80402003)
        engine = game.engine
        creature = self.add(engine, GENERIC_BODY, seat="A", ref="sacrificed-body")
        creature.counters["+1/+1"] = 1
        program = _canonical_program()
        reference = EmblemAbilityProgram(
            semantic_key=program.key, kind="activated", event="activate", text=EXACT_EMBLEM_LINE,
            capabilities=tuple(sorted(program.capability_dependencies)),
        )
        spec = CompiledEmblemSpec(oracle_id=program.oracle_id, abilities=(reference,))
        with self._trusted_program(engine, program):
            ref = create_compiled_emblem(engine, "A", spec, reason="sacrifice for power")
            emblem = next(c for c in game.state.cards.values() if c.ref == ref)
            ability, = engine._activated_abilities(emblem)
            self.assertFalse(activation_source_allowed(
                engine, SimpleNamespace(zone="command", object_kind="card"), ability,
            ))
            scenario.prepare_checkpoint(self, game, mana={"C": 1, "B": 1})
            rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            action, = [row for row in rows if row["id"] == f"activate:{ref}:{ability.ability_id}"]
            payload = {"action_id": action["id"], "pay": "auto", "cost_cards": [creature.ref]}
            player = game.state.players["A"]
            before = (player.life, len(player.zones["hand"]))
            old_id = creature.logical_object_id
            unchanged = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:B", payload).ok)
            self.assertEqual(unchanged, authoritative_state_hash(game.state))
            result = game.act("pilot:A", payload)
            self.assertTrue(result.ok, result.summary)
            self.assertEqual(game.state.cards[creature.object_id].zone, "graveyard")
            fact = game.state.stack[-1].context[owner.PAID_POWER_CONTEXT]
            self.assertEqual((fact["paid_logical_object_id"], fact["lki_power"]), (old_id, 3))
            self.assertEqual(before, (player.life, len(player.zones["hand"])))
            self.resolve_top(game)
            player = game.state.players["A"]
            self.assertEqual((player.life, len(player.zones["hand"])), (before[0] + 3, before[1] + 3))

    def test_positive_lki_layer7_counters_life_gain_private_draw_multiplayer_and_replay(self) -> None:
        game = self.session(80402001)
        engine = game.engine
        program = _canonical_program()
        spec = owner.parse_sacrifice_power_emblem_text(EXACT_EMBLEM_LINE)
        assert spec is not None
        ability = spec.to_activated_ability(ability_id="ab1", line_index=0, semantic_key=program.key)

        emblem = self._make_emblem(engine, "A")
        creature = self.add(engine, GENERIC_BODY, seat="A", ref="sac-buffed")  # base 2/6
        self._add_layer7c_pt_mod(engine, creature, 3, 3)  # -> 5/9
        creature.counters["+1/+1"] = 1  # -> 6/10
        sentinel_draw = self.add(engine, SENTINEL_CARD_NAME, seat="A", zone="library", ref="private-draw-sentinel")
        # Move sentinel to top of seat A's library (draw pops from end)
        lib_a = game.state.players["A"].zones["library"]
        lib_a.remove(sentinel_draw.object_id)
        lib_a.append(sentinel_draw.object_id)
        sentinel_other = self.add(engine, SENTINEL_CARD_NAME, seat="D", zone="hand", ref="private-seat-d-sentinel")

        self.checkpoint(game)
        replayed_before = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed_before.state), authoritative_state_hash(game.state))

        hand_before = len(game.state.players["A"].zones["hand"])
        life_before = game.state.players["A"].life
        other_hands = {seat: len(game.state.players[seat].zones["hand"]) for seat in "BCD"}
        proposal = SimpleNamespace(seat="A", semantic_key=program.key)

        with self._trusted_program(engine, program):
            captured = owner.capture_paid_creature_power(
                engine, proposal, emblem, ability, {"cost_cards": [creature.ref]}
            )
            self.assertIsNotNone(captured)
            assert captured is not None
            ctx_key, fact_dict = captured
            self.assertEqual(ctx_key, owner.PAID_POWER_CONTEXT)
            self.assertEqual(fact_dict["lki_power"], 6)
            self.assertEqual(fact_dict["paid_ref"], creature.ref)

            # Simulate paying the sacrifice cost (creature leaves battlefield before resolution)
            engine.move_card(creature.object_id, "graveyard", reason="sacrifice cost")
            self.assertEqual(creature.zone, "graveyard")

            item = self._make_stack_item(program, emblem, fact_dict, controller="A")
            bound = owner.bind(engine, item, owner.effect_payload())
            self.assertEqual(bound["lki_power"], 6)
            result = owner.apply(
                engine,
                bound,
                actor="A",
                operation=owner.OPERATION,
                reason="sacrifice-power emblem resolution",
            )

        self.assertEqual(result["lki_power"], 6)
        self.assertEqual(result["amount"], 6)
        self.assertEqual(result["life_after"], life_before + 6)
        self.assertEqual(game.state.players["A"].life, life_before + 6)
        self.assertEqual(len(game.state.players["A"].zones["hand"]), hand_before + 6)
        self.assertIn(sentinel_draw.object_id, game.state.players["A"].zones["hand"])
        # Multiplayer isolation: opponents untouched
        for seat in "BCD":
            self.assertEqual(game.state.players[seat].life, 40)
            self.assertEqual(len(game.state.players[seat].zones["hand"]), other_hands[seat])

        # Privacy sentinels redacted from other principals and public logs
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            self.assertNotIn(sentinel_draw.ref, packet_text)
        for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            packet_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            self.assertNotIn(sentinel_other.ref, packet_text)
        emblem_logs = [
            evt for evt in game.state.events if evt.code == "effect.sacrifice_power_emblem"
        ]
        self.assertEqual(len(emblem_logs), 1)
        self.assertNotIn(sentinel_draw.ref, json.dumps(emblem_logs[0].details))

    def test_negative_and_zero_power_clamp_without_events(self) -> None:
        for power_delta, expected_lki in ((-5, -3), (-2, 0)):
            with self.subTest(power_delta=power_delta):
                game = self.session(80402010 + abs(power_delta))
                engine = game.engine
                program = _canonical_program()
                spec = owner.parse_sacrifice_power_emblem_text(EXACT_EMBLEM_LINE)
                assert spec is not None
                ability = spec.to_activated_ability(ability_id="ab1", line_index=0, semantic_key=program.key)
                emblem = self._make_emblem(engine, "A")
                creature = self.add(engine, GENERIC_BODY, seat="A", ref=f"sac-p{abs(power_delta)}")
                self._add_layer7c_pt_mod(engine, creature, power_delta, 0)
                self.checkpoint(game)

                life_before = game.state.players["A"].life
                hand_before = len(game.state.players["A"].zones["hand"])
                events_before = len(game.state.events)
                proposal = SimpleNamespace(seat="A", semantic_key=program.key)
                with self._trusted_program(engine, program):
                    captured = owner.capture_paid_creature_power(
                        engine, proposal, emblem, ability, {"cost_cards": [creature.ref]}
                    )
                    assert captured is not None
                    _, fact_dict = captured
                    self.assertEqual(fact_dict["lki_power"], expected_lki)
                    engine.move_card(creature.object_id, "graveyard", reason="sacrifice cost")
                    item = self._make_stack_item(program, emblem, fact_dict, controller="A")
                    bound = owner.bind(engine, item, owner.effect_payload())
                    result = owner.apply(
                        engine,
                        bound,
                        actor="A",
                        operation=owner.OPERATION,
                        reason="sacrifice-power emblem resolution",
                    )

                self.assertEqual(result["amount"], 0)
                self.assertEqual(game.state.players["A"].life, life_before)
                self.assertEqual(len(game.state.players["A"].zones["hand"]), hand_before)
                new_codes = [evt.code for evt in game.state.events[events_before:]]
                self.assertNotIn("effect.life", new_codes)
                self.assertNotIn("card.drawn", new_codes)

    def test_life_gain_replacement_doubler_and_prohibition_interact_cleanly(self) -> None:
        # Doubler: 3 power -> 6 life gained, 3 cards drawn
        game_double = self.session(80402021)
        engine_d = game_double.engine
        program = _canonical_program()
        emblem_d = self._make_emblem(engine_d, "A")
        self.add(engine_d, "Generic Life Doubler", seat="A", ref="life-doubler")
        self.checkpoint(game_double)
        hand_before = len(game_double.state.players["A"].zones["hand"])
        bound_d = {
            **owner.effect_payload(),
            "controller": "A",
            "lki_power": 3,
            "paid_ref": "C-dbl",
            "paid_logical_object_id": "C-dbl@1",
        }
        with self._trusted_program(engine_d, program):
            res_d = owner.apply(
                engine_d, bound_d, actor="A", operation=owner.OPERATION, reason="doubler interaction"
            )
        self.assertEqual(res_d["life_after"], 46)
        self.assertEqual(game_double.state.players["A"].life, 46)
        self.assertEqual(len(game_double.state.players["A"].zones["hand"]), hand_before + 3)

        # Prohibition: players can't gain life -> 0 life gained, STILL draws 3 cards (CR 608.2c)
        game_prohibit = self.session(80402022)
        engine_p = game_prohibit.engine
        self._make_emblem(engine_p, "A")
        self.add(engine_p, "Generic Life Prohibition", seat="B", ref="life-prohibit")
        self.checkpoint(game_prohibit)
        hand_before_p = len(game_prohibit.state.players["A"].zones["hand"])
        with self._trusted_program(engine_p, program):
            res_p = owner.apply(
                engine_p, bound_d, actor="A", operation=owner.OPERATION, reason="prohibition interaction"
            )
        self.assertEqual(res_p["life_after"], 40)
        self.assertEqual(game_prohibit.state.players["A"].life, 40)
        self.assertEqual(len(game_prohibit.state.players["A"].zones["hand"]), hand_before_p + 3)

    def test_negative_illegal_selections_wrong_actor_and_hash_rollback(self) -> None:
        game = self.session(80402031)
        engine = game.engine
        program = _canonical_program()
        spec = owner.parse_sacrifice_power_emblem_text(EXACT_EMBLEM_LINE)
        assert spec is not None
        ability = spec.to_activated_ability(ability_id="ab1", line_index=0, semantic_key=program.key)
        emblem = self._make_emblem(engine, "A")
        own_creature = self.add(engine, GENERIC_BODY, seat="A", ref="own-body")
        opp_creature = self.add(engine, GENERIC_BODY, seat="B", ref="opp-body")
        noncreature = self.add(engine, GENERIC_LAND, seat="A", ref="own-land")
        gy_creature = self.add(engine, GENERIC_BODY, seat="A", zone="graveyard", ref="gy-body")
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)
        proposal = SimpleNamespace(seat="A", semantic_key=program.key)

        with self._trusted_program(engine, program):
            for bad_response in (
                {"cost_cards": [opp_creature.ref]},
                {"cost_cards": [noncreature.ref]},
                {"cost_cards": [gy_creature.ref]},
                {"cost_cards": []},
                {"cost_cards": [own_creature.ref, own_creature.ref]},
                {"cost_cards": [own_creature.ref], "cost_objects": [own_creature.ref]},
            ):
                with self.subTest(bad_response=bad_response):
                    with self.assertRaises(ValueError):
                        owner.capture_paid_creature_power(engine, proposal, emblem, ability, bad_response)
                    self.assertEqual(authoritative_state_hash(game.state), before_hash)

            # Wrong controller / non-emblem source rejected
            with self.assertRaises(ValueError):
                owner.capture_paid_creature_power(
                    engine, SimpleNamespace(seat="B", semantic_key=program.key), emblem, ability,
                    {"cost_cards": [opp_creature.ref]},
                )
            with self.assertRaises(ValueError):
                owner.capture_paid_creature_power(
                    engine, proposal, own_creature, ability, {"cost_cards": [own_creature.ref]},
                )

            # Bind rejects non-resolving item and mismatched paid_ref
            good_fact = owner.PaidSacrificePowerFact(
                semantic_key=program.key,
                source_logical_object_id=emblem.logical_object_id,
                paid_ref=own_creature.ref,
                paid_logical_object_id=own_creature.logical_object_id,
                lki_power=2,
            ).to_dict()
            with self.assertRaises(ValueError):
                owner.bind(
                    engine,
                    self._make_stack_item(program, emblem, good_fact, resolving=False),
                    owner.effect_payload(),
                )
            bad_item = self._make_stack_item(program, emblem, good_fact)
            bad_item.context["cost_objects"] = ["different-ref"]
            with self.assertRaises(ValueError):
                owner.bind(engine, bad_item, owner.effect_payload())

            # Apply rejects wrong actor and wrong operation without mutating state
            bound = {
                **owner.effect_payload(),
                "controller": "A",
                "lki_power": 2,
                "paid_ref": own_creature.ref,
                "paid_logical_object_id": own_creature.logical_object_id,
            }
            with self.assertRaises(GameRuleError):
                owner.apply(engine, bound, actor="B", operation=owner.OPERATION, reason="bad actor")
            with self.assertRaises(GameRuleError):
                owner.apply(engine, bound, actor="A", operation="wrong_op", reason="bad op")
            self.assertEqual(authoritative_state_hash(game.state), before_hash)

        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)


if __name__ == "__main__":
    unittest.main()
