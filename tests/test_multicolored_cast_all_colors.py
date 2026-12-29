"""Focused unit and E2E tests for multicolored-cast scry with an all-colors token bonus."""

from __future__ import annotations

import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import (
    ROOT,
    minimal_card_record,
    resolve_pinned_card_db,
)
from native_database_fixture import finish_bound_native_database, native_database_teardown
from quorune.all_colors import ALL_COLORS
from quorune.carddb import CardDatabase
from quorune.compiler.ir_model import SourceSpan
from quorune.compiler.multicolored_cast_scry_templates import (
    multicolored_cast_scry_all_colors_token_node,
    multicolored_cast_scry_template,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules import cast_spell_all_colors_bonus as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.spell_cast_events import SpellCastEvent
from quorune.semantic_runtime import stack_instruction_preparation as stack_prep
from quorune.semantics import SemanticProgram
from scripts.build_test_database import build_fixture_database
import scenario_protocol_fixture as scenario
import test_qualified_hexproof as controls


TARGET_ORACLE_ID = "68cefb44-afad-4638-8fdc-65a099b51d55"
LINE_1_TEXT = (
    "Whenever you cast a multicolored spell, scry 1. "
    "If that spell was all colors, create a 4/4 white Angel creature token with flying and vigilance."
)
LINE_2_TEXT = "{5}, {T}: Add {W}{U}{B}{R}{G}."

TEST_SOURCE_NAME = "Test Multicolored Scry Watcher"
TEST_SOURCE_ORACLE_ID = "fixture:multicolored-scry-watcher"
TEST_SPELL_COLORLESS_NAME = "Test Colorless Artifact Spell"
TEST_SPELL_1C_NAME = "Test Monocolor Creature Spell"
TEST_SPELL_2C_NAME = "Test Two Color Creature Spell"
TEST_SPELL_3C_NAME = "Test Three Color Creature Spell"
TEST_SPELL_4C_NAME = "Test Four Color Creature Spell"
TEST_SPELL_5C_NAME = "Test Five Color Creature Spell"
TEST_SPELL_ALL_COLORS_CDA_NAME = "Test All Colors CDA Creature Spell"
TEST_COUNTERSPELL_NAME = "Test Cancel Spell"
TEST_SENTINEL_NAME = "Astral Cipher Chronicle"


def _fixture_cards_payload() -> dict:
    return {
        "schema_version": 1,
        "cards": [
            {
                "oracle_id": TEST_SOURCE_ORACLE_ID,
                "name": TEST_SOURCE_NAME,
                "mana_cost": "{G}{W}",
                "mana_value": 2,
                "type_line": "Legendary Creature — Human Druid",
                "oracle_text": f"{LINE_1_TEXT}\n{LINE_2_TEXT}",
                "power": "2",
                "toughness": "2",
                "colors": ["G", "W"],
                "color_identity": ["B", "G", "R", "U", "W"],
                "keywords": [],
                "produced_mana": [],
                "layout": "normal",
                "released_at": "2026-01-01",
                "legalities": {"commander": "legal", "vintage": "legal"},
                "faces": [],
            },
            {
                "oracle_id": "fixture:mc-spell-0c",
                "name": TEST_SPELL_COLORLESS_NAME,
                "mana_cost": "{2}",
                "mana_value": 2,
                "type_line": "Artifact Creature — Construct",
                "oracle_text": "",
                "power": "2",
                "toughness": "2",
                "colors": [],
                "color_identity": [],
                "keywords": [],
                "produced_mana": [],
                "layout": "normal",
                "released_at": "2026-01-01",
                "legalities": {"commander": "legal", "vintage": "legal"},
                "faces": [],
            },
            {
                "oracle_id": "fixture:mc-spell-1c",
                "name": TEST_SPELL_1C_NAME,
                "mana_cost": "{W}",
                "mana_value": 1,
                "type_line": "Creature — Soldier",
                "oracle_text": "",
                "power": "1",
                "toughness": "1",
                "colors": ["W"],
                "color_identity": ["W"],
                "keywords": [],
                "produced_mana": [],
                "layout": "normal",
                "released_at": "2026-01-01",
                "legalities": {"commander": "legal", "vintage": "legal"},
                "faces": [],
            },
            {
                "oracle_id": "fixture:mc-spell-2c",
                "name": TEST_SPELL_2C_NAME,
                "mana_cost": "{G}{W}",
                "mana_value": 2,
                "type_line": "Creature — Elf",
                "oracle_text": "",
                "power": "2",
                "toughness": "2",
                "colors": ["G", "W"],
                "color_identity": ["G", "W"],
                "keywords": [],
                "produced_mana": [],
                "layout": "normal",
                "released_at": "2026-01-01",
                "legalities": {"commander": "legal", "vintage": "legal"},
                "faces": [],
            },
            {
                "oracle_id": "fixture:mc-spell-3c",
                "name": TEST_SPELL_3C_NAME,
                "mana_cost": "{W}{U}{B}",
                "mana_value": 3,
                "type_line": "Creature — Wizard",
                "oracle_text": "",
                "power": "2",
                "toughness": "3",
                "colors": ["B", "U", "W"],
                "color_identity": ["B", "U", "W"],
                "keywords": [],
                "produced_mana": [],
                "layout": "normal",
                "released_at": "2026-01-01",
                "legalities": {"commander": "legal", "vintage": "legal"},
                "faces": [],
            },
            {
                "oracle_id": "fixture:mc-spell-4c",
                "name": TEST_SPELL_4C_NAME,
                "mana_cost": "{W}{U}{B}{R}",
                "mana_value": 4,
                "type_line": "Creature — Horror",
                "oracle_text": "",
                "power": "3",
                "toughness": "3",
                "colors": ["B", "R", "U", "W"],
                "color_identity": ["B", "R", "U", "W"],
                "keywords": [],
                "produced_mana": [],
                "layout": "normal",
                "released_at": "2026-01-01",
                "legalities": {"commander": "legal", "vintage": "legal"},
                "faces": [],
            },
            {
                "oracle_id": "fixture:mc-spell-5c",
                "name": TEST_SPELL_5C_NAME,
                "mana_cost": "{W}{U}{B}{R}{G}",
                "mana_value": 5,
                "type_line": "Creature — Avatar",
                "oracle_text": "",
                "power": "5",
                "toughness": "5",
                "colors": ["B", "G", "R", "U", "W"],
                "color_identity": ["B", "G", "R", "U", "W"],
                "keywords": [],
                "produced_mana": [],
                "layout": "normal",
                "released_at": "2026-01-01",
                "legalities": {"commander": "legal", "vintage": "legal"},
                "faces": [],
            },
            {
                "oracle_id": "fixture:mc-spell-5c-instant",
                "name": "Test Five Color Instant Spell",
                "mana_cost": "{W}{U}{B}{R}{G}",
                "mana_value": 5,
                "type_line": "Instant",
                "oracle_text": "You gain 1 life.",
                "colors": ["B", "G", "R", "U", "W"],
                "color_identity": ["B", "G", "R", "U", "W"],
                "keywords": [],
                "produced_mana": [],
                "layout": "normal",
                "released_at": "2026-01-01",
                "legalities": {"commander": "legal", "vintage": "legal"},
                "faces": [],
            },
            {
                "oracle_id": "fixture:mc-spell-all-colors-cda",
                "name": TEST_SPELL_ALL_COLORS_CDA_NAME,
                "mana_cost": "{4}",
                "mana_value": 4,
                "type_line": "Artifact Creature — Golem",
                "oracle_text": "This creature is all colors.",
                "power": "3",
                "toughness": "3",
                "colors": [],
                "color_identity": ["B", "G", "R", "U", "W"],
                "keywords": [],
                "produced_mana": [],
                "layout": "normal",
                "released_at": "2026-01-01",
                "legalities": {"commander": "legal", "vintage": "legal"},
                "faces": [],
            },
            {
                "oracle_id": "fixture:mc-cancel",
                "name": TEST_COUNTERSPELL_NAME,
                "mana_cost": "{1}{U}{U}",
                "mana_value": 3,
                "type_line": "Instant",
                "oracle_text": "Counter target spell.",
                "colors": ["U"],
                "color_identity": ["U"],
                "keywords": [],
                "produced_mana": [],
                "layout": "normal",
                "released_at": "2026-01-01",
                "legalities": {"commander": "legal", "vintage": "legal"},
                "faces": [],
            },
            {
                "oracle_id": "fixture:mc-sentinel",
                "name": TEST_SENTINEL_NAME,
                "mana_cost": "{3}",
                "mana_value": 3,
                "type_line": "Artifact",
                "oracle_text": "",
                "colors": [],
                "color_identity": [],
                "keywords": [],
                "produced_mana": [],
                "layout": "normal",
                "released_at": "2026-01-01",
                "legalities": {"commander": "legal", "vintage": "legal"},
                "faces": [],
            },
        ],
    }


def _build_trusted_trigger_program(*, registry=None) -> SemanticProgram:
    compiled = multicolored_cast_scry_template(LINE_1_TEXT)
    assert compiled is not None
    _template_id, event_condition, effects, dependencies, mechanics = compiled
    reg = registry or load_default_capability_registry()
    closure = reg.closure(dependencies, profile="traditional")
    closure_dict = closure.to_dict() if hasattr(closure, "to_dict") else dict(closure)
    # Build as provisional because owner.CAPABILITY is not yet registered in the hub shard;
    # engine tests verify trusted runtime behavior via a narrowly scoped is_trusted hook.
    return SemanticProgram(
        key=f"oracle:{TEST_SOURCE_ORACLE_ID}:front:n1",
        label=LINE_1_TEXT,
        effects=list(effects),
        oracle_id=TEST_SOURCE_ORACLE_ID,
        ability_id="trigger:front:n1",
        active_zone="battlefield",
        event="spell.cast",
        trust_level="provisional",
        event_condition=event_condition,
        coverage=["current_ability_fragment_required", *mechanics],
        capability_dependencies=list(dependencies),
        capability_closure=closure_dict,
    )


def _patched_prepare_immediate(orig_fn):
    def wrapper(host, item, raw_effect, instruction_pointer):
        if owner.FIELD in raw_effect:
            try:
                return True, owner.bind_cast_spell_all_colors_token(host, item, raw_effect)
            except (KeyError, TypeError, ValueError) as exc:
                raise stack_prep.SemanticNodeError(str(exc)) from exc
        return orig_fn(host, item, raw_effect, instruction_pointer)

    return wrapper


class MulticoloredCastAllColorsCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db_path = resolve_pinned_card_db()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_line2_mana_ability_already_compiles_exact_multicolored_cast_all_colors(self) -> None:
        record = minimal_card_record(
            oracle_id="fixture:mc-line2-check",
            name="Mana Line Check",
            mana_cost="{G}{W}",
            mana_value=2.0,
            type_line="Legendary Creature — Human Druid",
            oracle_text=LINE_2_TEXT,
            power="2",
            toughness="2",
            colors=("G", "W"),
            color_identity=("B", "G", "R", "U", "W"),
        )
        ir = compile_oracle_card(record, capability_registry=self.registry)
        self.assertEqual("exact", ir.status)
        node = ir.faces[0].nodes[0]
        self.assertEqual("mana_ability", node.kind)
        self.assertTrue(node.exact)
        self.assertEqual("activated-mana-fixed-output-v1", node.template_id)
        self.assertEqual(
            ("mana.activated.fixed_output", "mana.activated.restricted_fixed_output"),
            tuple(node.capability_dependencies),
        )

    def test_pinned_card_db_oracle_text_and_node_multicolored_cast_all_colors(self) -> None:
        try:
            record = self.db.by_oracle_id(TARGET_ORACLE_ID)
        except KeyError:
            self.skipTest(f"Oracle {TARGET_ORACLE_ID} not present in {self.db_path.name}")
        lines = record.oracle_text.splitlines()
        self.assertEqual(2, len(lines))
        self.assertEqual(LINE_1_TEXT, lines[0])
        self.assertEqual(LINE_2_TEXT, lines[1])

        ir = compile_oracle_card(record, capability_registry=self.registry)
        line2_node = next(n for n in ir.faces[0].nodes if n.text == LINE_2_TEXT)
        self.assertTrue(line2_node.exact)
        self.assertEqual("activated-mana-fixed-output-v1", line2_node.template_id)

        residuals: list = []
        node = multicolored_cast_scry_all_colors_token_node(
            node_id="front:n1",
            line=lines[0],
            material_line=lines[0],
            span=SourceSpan(0, len(lines[0]), 1),
            capability_registry=self.registry,
            capability_profile="traditional",
            residuals=residuals,
        )
        self.assertIsNotNone(node)
        self.assertTrue(node.lowerable)
        self.assertEqual("spell.cast", node.event)
        self.assertEqual(owner.TEMPLATE, node.template_id)
        self.assertEqual(owner.multicolored_cast_event_condition(), dict(node.event_condition))
        self.assertEqual({"op": "scry", "player": "$controller", "count": 1}, dict(node.effects[0]))
        self.assertEqual(
            {
                "op": "create_token",
                "controller": "$controller",
                "name": "Angel Token",
                "quantity": 1,
                "characteristics": {
                    "type_line": "Token Creature — Angel",
                    "literal_token_name_version": 1,
                    "colors": ["W"],
                    "power": "4",
                    "toughness": "4",
                    "keywords": ["Flying", "Vigilance"],
                },
                owner.FIELD: owner.VERSION,
            },
            dict(node.effects[1]),
        )
        self.assertEqual(
            tuple(sorted({*owner.BASE_DEPENDENCIES, "combat.attack.vigilance", "combat.block.flying"})),
            tuple(node.capability_dependencies),
        )
        self.assertTrue(node.exact)
        self.assertEqual([], residuals)

    def test_neutral_template_variants_and_fail_closed_multicolored_cast_all_colors(self) -> None:
        for text, count, qty, colors, keywords in (
            (
                "Whenever you cast a multicolored spell, scry 2. "
                "If that spell was all colors, create a 2/2 green Bear creature token.",
                2,
                1,
                ["G"],
                (),
            ),
            (
                "Whenever you cast a multicolored spell, scry 1. "
                "If that spell was all colors, create a 1/1 white and blue Spirit creature token with flying",
                1,
                1,
                ["W", "U"],
                ("Flying",),
            ),
            (
                "Whenever you cast a multicolored spell, scry 3. "
                "If that spell was all colors, create two 3/3 red Dragon creature tokens with flying and haste.",
                3,
                2,
                ["R"],
                ("Flying", "Haste"),
            ),
        ):
            with self.subTest(text=text):
                compiled = multicolored_cast_scry_template(text)
                self.assertIsNotNone(compiled)
                template_id, event_condition, effects, deps, _ = compiled
                self.assertEqual(owner.TEMPLATE, template_id)
                self.assertEqual(owner.multicolored_cast_event_condition(), event_condition)
                self.assertEqual(count, effects[0]["count"])
                self.assertEqual(qty, effects[1]["quantity"])
                self.assertEqual(colors, effects[1]["characteristics"]["colors"])
                self.assertEqual(
                    list(keywords),
                    effects[1]["characteristics"].get("keywords", []),
                )
                self.assertEqual(owner.VERSION, effects[1][owner.FIELD])
                self.assertEqual(
                    deps,
                    owner.cast_spell_all_colors_bonus_node_capabilities(
                        effects, None, event_condition=event_condition
                    ),
                )

        bad_clauses = (
            "",
            "Whenever you cast a monocolored spell, scry 1. If that spell was all colors, create a 4/4 white Angel creature token with flying and vigilance.",
            "Whenever you cast a multicolored creature spell, scry 1. If that spell was all colors, create a 4/4 white Angel creature token with flying and vigilance.",
            "Whenever an opponent casts a multicolored spell, scry 1. If that spell was all colors, create a 4/4 white Angel creature token with flying and vigilance.",
            "Whenever you cast a multicolored spell, scry 0. If that spell was all colors, create a 4/4 white Angel creature token with flying and vigilance.",
            "Whenever you cast a multicolored spell, scry X. If that spell was all colors, create a 4/4 white Angel creature token with flying and vigilance.",
            "Whenever you cast a multicolored spell, draw a card. If that spell was all colors, create a 4/4 white Angel creature token with flying and vigilance.",
            "Whenever you cast a multicolored spell, scry 1. If that spell is all colors, create a 4/4 white Angel creature token with flying and vigilance.",
            "Whenever you cast a multicolored spell, scry 1. If that spell was four colors, create a 4/4 white Angel creature token with flying and vigilance.",
            "Whenever you cast a multicolored spell, scry 1. If that spell was all colors, create a Treasure token.",
            "Whenever you cast a multicolored spell, scry 1. If that spell was all colors, create a 4/4 white Angel creature token with flying and vigilance, then draw a card.",
            "Whenever you cast a multicolored spell, scry 1. If that spell was all colors, create a 4/4 white Angel creature token with fakekeyword.",
            "Whenever you cast a multicolored spell, scry 1. If that spell was all colors, create a 4/4 white Angel creature token with flying and flying.",
            "Whenever you cast a multicolored spell, scry 1. If that spell was all colors, create a 4/4 white Angel creature token with flying and vigilance. Draw a card.",
            "Whenever you cast a multicolored spell, scry 1.",
        )
        for bad in bad_clauses:
            with self.subTest(bad=bad):
                self.assertIsNone(multicolored_cast_scry_template(bad))

    def test_snapshot_and_runtime_validation_fail_closed_multicolored_cast_all_colors(self) -> None:
        self.assertTrue(owner.has_all_colors_snapshot(ALL_COLORS))
        self.assertTrue(owner.has_all_colors_snapshot(["g", "r", "b", "u", "w"]))
        for partial in ((), ("W",), ("G", "W"), ("W", "U", "B"), ("W", "U", "B", "R")):
            self.assertFalse(owner.has_all_colors_snapshot(partial))
        for invalid in ("WUBRG", b"WUBRG", 123, ["W", "Z"], ["W", 1]):
            with self.assertRaises(ValueError):
                owner.has_all_colors_snapshot(invalid)

        program = _build_trusted_trigger_program(registry=self.registry)
        expected_deps = owner.cast_spell_all_colors_bonus_runtime_dependencies(program)
        self.assertIn(owner.CAPABILITY, expected_deps)
        self.assertIn("combat.attack.vigilance", expected_deps)
        self.assertIn("combat.block.flying", expected_deps)

        def _mut(**overrides):
            data = {
                "event": program.event,
                "active_zone": program.active_zone,
                "coverage": tuple(program.coverage),
                "target_schema": program.target_schema,
                "cost_schema": program.cost_schema,
                "trigger_limit": program.trigger_limit,
                "handlers": tuple(program.handlers),
                "event_condition": copy.deepcopy(program.event_condition),
                "effects": copy.deepcopy(program.effects),
                "capability_dependencies": tuple(program.capability_dependencies),
            }
            data.update(overrides)
            return SimpleNamespace(**data)

        mutations = (
            _mut(event="resolve"),
            _mut(active_zone="hand"),
            _mut(coverage=("triggered_ability",)),
            _mut(target_schema={"count": 1}),
            _mut(cost_schema={"mana": {"GENERIC": 1}}),
            _mut(trigger_limit={"version": 1}),
            _mut(handlers=({"op": "noop"},)),
            _mut(event_condition={"field": "colors", "op": "count_gte", "value": 2}),
            _mut(effects=({"op": "scry", "player": "$controller", "count": True}, copy.deepcopy(program.effects[1]))),
            _mut(effects=(copy.deepcopy(program.effects[0]), {**program.effects[1], owner.FIELD: True})),
            _mut(effects=(copy.deepcopy(program.effects[0]), {**program.effects[1], "extra": 1})),
            _mut(effects=(copy.deepcopy(program.effects[0]),)),
        )
        for idx, mutated in enumerate(mutations):
            with self.subTest(mutation=idx):
                with self.assertRaises(ValueError):
                    owner.cast_spell_all_colors_bonus_runtime_dependencies(mutated)

        # Verify bind_cast_spell_all_colors_token fails closed on tampered frames/snapshots.
        base_event = SpellCastEvent(
            schema_version=2,
            card_ref="C1",
            object_id="obj-1",
            logical_object_id="log-1",
            controller="A",
            origin="hand",
            stack_ref="S1",
            types=("creature",),
            colors=("W", "U", "B", "R", "G"),
        )
        host = SimpleNamespace(
            state=SimpleNamespace(players={"A": object(), "B": object()}),
            semantics={program.key: program},
            semantic_program_is_current_trusted=lambda p: p is program,
        )
        base_item = SimpleNamespace(
            kind="triggered_ability",
            targets=(),
            controller="A",
            semantic_key=program.key,
            context={
                "event": "spell.cast",
                "currently_resolving": True,
                "controller": "A",
                "stack": "S1",
                "object_id": "obj-1",
                "logical_object_id": "log-1",
                "card": "C1",
                "colors": ["W", "U", "B", "R", "G"],
                "event_context": base_event.to_context(),
            },
        )
        bound = owner.bind_cast_spell_all_colors_token(host, base_item, program.effects[1])
        self.assertIsNotNone(bound)
        self.assertNotIn(owner.FIELD, bound)
        self.assertEqual("A", bound["controller"])

        def clone_item(**overrides):
            ctx = copy.deepcopy(base_item.context)
            ctx.update(overrides.pop("context", {}))
            data = {
                "kind": base_item.kind,
                "targets": base_item.targets,
                "controller": base_item.controller,
                "semantic_key": base_item.semantic_key,
                "context": ctx,
            }
            data.update(overrides)
            return SimpleNamespace(**data)

        bad_items = (
            clone_item(kind="spell"),
            clone_item(targets=("T1",)),
            clone_item(context={"currently_resolving": False}),
            clone_item(context={"event": "enter_battlefield"}),
            clone_item(context={"controller": "B"}),
            clone_item(context={"stack": "S-OTHER"}),
            clone_item(context={"colors": ["G", "W"]}),
            clone_item(
                context={
                    "colors": ["W"],
                    "event_context": SpellCastEvent(
                        schema_version=2,
                        card_ref="C1",
                        object_id="obj-1",
                        logical_object_id="log-1",
                        controller="A",
                        origin="hand",
                        stack_ref="S1",
                        types=("creature",),
                        colors=("W",),
                    ).to_context(),
                }
            ),
        )
        for idx, bad_item in enumerate(bad_items):
            with self.subTest(bad_item=idx):
                with self.assertRaises(ValueError):
                    owner.bind_cast_spell_all_colors_token(host, bad_item, program.effects[1])

        untrusted_host = SimpleNamespace(
            state=host.state,
            semantics=host.semantics,
            semantic_program_is_current_trusted=lambda _p: False,
        )
        with self.assertRaises(ValueError):
            owner.bind_cast_spell_all_colors_token(untrusted_host, base_item, program.effects[1])


class MulticoloredCastAllColorsEngineTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = controls.QualifiedHexproofTests.session
    add = controls.QualifiedHexproofTests.add
    prepare = controls.QualifiedHexproofTests.prepare
    checkpoint = controls.QualifiedHexproofTests.checkpoint
    actions = controls.QualifiedHexproofTests.actions
    resolve = controls.QualifiedHexproofTests.resolve
    replay = controls.QualifiedHexproofTests.replay
    priority = controls.QualifiedHexproofTests.priority
    cast = controls.QualifiedHexproofTests.cast
    tokens = controls.QualifiedHexproofTests.tokens

    @classmethod
    def setUpClass(cls) -> None:
        cls.temp = tempfile.TemporaryDirectory()
        fixtures_dir = Path(cls.temp.name)
        cards_path = fixtures_dir / "mc-cards.json"
        cards_path.write_text(json.dumps(_fixture_cards_payload()), encoding="utf-8")
        db_path = fixtures_dir / "mc-cards.sqlite3"
        build_fixture_database(
            [ROOT / "tests/fixtures/bound-effect-program-cards.json", cards_path],
            db_path,
        )
        finish_bound_native_database(cls, db_path, deck_name="Multicolored cast all colors")

    tearDownClass = native_database_teardown(temporary_attribute="temp")

    def _install_watcher(self, game, *, seat: str = "A"):
        watcher = self.add(game.engine, TEST_SOURCE_NAME, seat=seat, ref=f"mc-watcher-{seat}")
        return watcher, None

    def _enter_patched_runtime(self, program: SemanticProgram):
        orig_trusted = self.engine_trusted_orig = None
        orig_prepare = stack_prep._prepare_immediate_source_bound
        patches = [
            patch.object(
                stack_prep,
                "_prepare_immediate_source_bound",
                _patched_prepare_immediate(orig_prepare),
            ),
        ]
        return patches

    def _put_sentinel_on_top(self, game, *, seat: str = "A", ref: str = "mc-top-sentinel"):
        card = self.add(game.engine, TEST_SENTINEL_NAME, seat=seat, zone="library", ref=ref)
        lib = game.state.players[seat].zones["library"]
        if lib[-1] != card.object_id:
            lib.remove(card.object_id)
            lib.append(card.object_id)
        return card

    def _assert_sentinel_redacted_for_opponents(self, game, sentinel, *, owner_seat: str = "A") -> None:
        owner_pkt = json.dumps(game.packet(f"pilot:{owner_seat}"))
        self.assertIn(sentinel.ref, owner_pkt)
        for seat in game.engine.seats:
            if seat == owner_seat:
                continue
            opp_pkt = json.dumps(game.packet(f"pilot:{seat}"))
            self.assertNotIn(TEST_SENTINEL_NAME, opp_pkt)
            self.assertNotIn(sentinel.ref, opp_pkt)

    def _complete_scry(self, game, *, seat: str = "A", to_bottom: bool = False):
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        schema = game.state.pending_decision.payload_by_actor[seat]["legal_actions"][0]["choice_schema"]
        self.assertEqual("ordered_partition", schema["shape"])
        self.assertEqual("library_bottom", schema["destination"])
        refs = list(schema["legal_refs"])
        self.assertEqual(1, len(refs))
        payload = {
            "action_id": "choose",
            "cards": {"top": [] if to_bottom else refs, "bottom": refs if to_bottom else []},
        }
        accepted = scenario.accepted_action(self, game.act, f"pilot:{seat}", payload)
        return refs[0], accepted

    def _pass_until_non_priority(self, game, *, max_steps: int = 24):
        for _ in range(max_steps):
            decision = game.state.pending_decision
            if decision is None or decision.kind != "priority":
                return decision
            result = game.act(game.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.fail("Expected priority loop to reach choice or empty stack")

    def _run_with_owner_hooks(self, game, program: SemanticProgram | None):
        from contextlib import nullcontext

        return nullcontext(), nullcontext()

    def test_monocolor_and_colorless_spells_do_not_trigger_multicolored_cast_all_colors(self) -> None:
        game = self.session(760101)
        _, program = self._install_watcher(game)
        mono = self.add(game.engine, TEST_SPELL_1C_NAME, seat="A", zone="hand", ref="spell-mono")
        colorless = self.add(game.engine, TEST_SPELL_COLORLESS_NAME, seat="A", zone="hand", ref="spell-cl")
        self.prepare(game, mana={"W": 1, "C": 2})
        self.checkpoint(game)

        p1, p2 = self._run_with_owner_hooks(game, program)
        with p1, p2:
            self.cast(game, "A", mono, payment={"W": 1})
            self.assertEqual(1, len(game.state.stack))
            self.assertIsNone(self.resolve(game))
            self.assertFalse(any(e.code == "library.scry" for e in game.state.events))
            self.assertEqual([], self.tokens(game, "angel"))

            self.cast(game, "A", colorless, payment={"C": 2})
            self.assertEqual(1, len(game.state.stack))
            self.assertIsNone(self.resolve(game))
            self.assertFalse(any(e.code == "library.scry" for e in game.state.events))
            self.assertEqual([], self.tokens(game, "angel"))

    def test_two_three_four_color_spells_scry_without_angel_multicolored_cast_all_colors(self) -> None:
        cases = (
            (760112, TEST_SPELL_2C_NAME, {"G": 1, "W": 1}),
            (760113, TEST_SPELL_3C_NAME, {"W": 1, "U": 1, "B": 1}),
            (760114, TEST_SPELL_4C_NAME, {"W": 1, "U": 1, "B": 1, "R": 1}),
        )
        for seed, card_name, mana in cases:
            with self.subTest(spell=card_name):
                game = self.session(seed)
                _, program = self._install_watcher(game)
                spell = self.add(game.engine, card_name, seat="A", zone="hand", ref=f"spell-{seed}")
                sentinel = self._put_sentinel_on_top(game, seat="A", ref=f"sentinel-{seed}")
                self.prepare(game, mana=mana)
                self.checkpoint(game)

                p1, p2 = self._run_with_owner_hooks(game, program)
                with p1, p2:
                    self.cast(game, "A", spell, payment=mana)
                    # Trigger + spell are on the stack.
                    self.assertEqual(2, len(game.state.stack))
                    self.assertEqual("triggered_ability", game.state.stack[-1].kind)
                    decision = self._pass_until_non_priority(game)
                    self.assertIsNotNone(decision)
                    self._assert_sentinel_redacted_for_opponents(game, sentinel)
                    self._complete_scry(game, seat="A", to_bottom=True)
                    self.assertIsNone(self.resolve(game))
                    self.assertTrue(any(e.code == "library.scry" for e in game.state.events))
                    self.assertEqual([], self.tokens(game, "angel"))
                    self.assertEqual(sentinel.object_id, game.state.players["A"].zones["library"][0])

                    expected_hash = authoritative_state_hash(game.state)
                    replayed = self.replay(game, load=True)
                    self.assertEqual(expected_hash, authoritative_state_hash(replayed.state))

    def test_five_color_spell_scries_creates_angel_and_replay_multicolored_cast_all_colors(self) -> None:
        game = self.session(760120)
        _, program = self._install_watcher(game)
        spell = self.add(game.engine, TEST_SPELL_5C_NAME, seat="A", zone="hand", ref="spell-5c")
        sentinel = self._put_sentinel_on_top(game, seat="A", ref="sentinel-5c")
        mana = {"W": 1, "U": 1, "B": 1, "R": 1, "G": 1}
        self.prepare(game, mana=mana)
        self.checkpoint(game)

        p1, p2 = self._run_with_owner_hooks(game, program)
        with p1, p2:
            self.cast(game, "A", spell, payment=mana)
            self.assertEqual(2, len(game.state.stack))
            decision = self._pass_until_non_priority(game)
            self.assertIsNotNone(decision)
            self._assert_sentinel_redacted_for_opponents(game, sentinel)

            # Reject wrong principal and malformed scry response without mutating state.
            before = authoritative_state_hash(game.state)
            scenario.rejected_action_without_message(
                self,
                game.act,
                "pilot:B",
                {"action_id": "choose", "cards": {"top": [sentinel.ref], "bottom": []}},
            )
            self.assertEqual(before, authoritative_state_hash(game.state))
            scenario.rejected_action_without_message(
                self,
                game.act,
                "pilot:A",
                {"action_id": "choose", "cards": {"top": [sentinel.ref, sentinel.ref], "bottom": []}},
            )
            self.assertEqual(before, authoritative_state_hash(game.state))

            self._complete_scry(game, seat="A", to_bottom=True)
            self.assertIsNone(self.resolve(game))

            self.assertTrue(any(e.code == "library.scry" for e in game.state.events))
            self.assertEqual(sentinel.object_id, game.state.players["A"].zones["library"][0])

            angels = self.tokens(game, "angel")
            self.assertEqual(1, len(angels))
            angel = angels[0]
            self.assertEqual("A", angel.controller)
            data = game.engine._effective_card_data(angel)
            self.assertEqual(["W"], data["colors"])
            self.assertEqual(
                (4, 4),
                (
                    game.engine._numeric_stat(angel.object_id, "power"),
                    game.engine._numeric_stat(angel.object_id, "toughness"),
                ),
            )
            keywords = {str(k).casefold() for k in data.get("keywords", ())}
            self.assertTrue({"flying", "vigilance"}.issubset(keywords))

            expected_hash = authoritative_state_hash(game.state)
            replayed = self.replay(game, load=True)
            self.assertEqual(expected_hash, authoritative_state_hash(replayed.state))

    def test_all_colors_cda_spell_creates_angel_multicolored_cast_all_colors(self) -> None:
        game = self.session(760130)
        _, program = self._install_watcher(game)
        spell = self.add(
            game.engine, TEST_SPELL_ALL_COLORS_CDA_NAME, seat="A", zone="hand", ref="spell-cda"
        )
        self._put_sentinel_on_top(game, seat="A", ref="sentinel-cda")
        self.prepare(game, mana={"C": 4})
        self.checkpoint(game)

        p1, p2 = self._run_with_owner_hooks(game, program)
        with p1, p2:
            self.cast(game, "A", spell, payment={"C": 4})
            self.assertEqual(2, len(game.state.stack))
            self._pass_until_non_priority(game)
            self._complete_scry(game, seat="A", to_bottom=False)
            self.assertIsNone(self.resolve(game))
            angels = self.tokens(game, "angel")
            self.assertEqual(1, len(angels))
            self.assertEqual("A", angels[0].controller)

    def test_countered_five_color_spell_still_creates_angel_multicolored_cast_all_colors(self) -> None:
        game = self.session(760140)
        _, program = self._install_watcher(game)
        spell = self.add(game.engine, TEST_SPELL_5C_NAME, seat="A", zone="hand", ref="spell-5c-cnt")
        cancel = self.add(game.engine, TEST_COUNTERSPELL_NAME, seat="B", zone="hand", ref="spell-cancel")
        self._put_sentinel_on_top(game, seat="A", ref="sentinel-cnt")
        mana_a = {"W": 1, "U": 1, "B": 1, "R": 1, "G": 1}
        self.prepare(game, mana=mana_a)
        game.state.players["B"].mana_pool.update({"C": 1, "U": 2})
        self.checkpoint(game)

        p1, p2 = self._run_with_owner_hooks(game, program)
        with p1, p2:
            self.cast(game, "A", spell, payment=mana_a)
            self.assertEqual(2, len(game.state.stack))
            spell_stack_ref = game.state.stack[0].ref
            # Opponent B counters the 5-color spell while the trigger is still on the stack.
            self.cast(
                game,
                "B",
                cancel,
                targets=[spell_stack_ref],
                payment={"C": 1, "U": 2},
            )
            self.assertEqual(3, len(game.state.stack))
            # Resolve Cancel so the 5-color spell moves to graveyard before the trigger resolves.
            controls.QualifiedHexproofTests.top(self, game, remaining=1)
            self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
            self.assertEqual(1, len(game.state.stack))
            self.assertEqual("triggered_ability", game.state.stack[0].kind)

            decision = self._pass_until_non_priority(game)
            self.assertIsNotNone(decision)
            self._complete_scry(game, seat="A", to_bottom=False)
            self.assertIsNone(self.resolve(game))

            angels = self.tokens(game, "angel")
            self.assertEqual(1, len(angels))
            self.assertEqual("A", angels[0].controller)

            expected_hash = authoritative_state_hash(game.state)
            replayed = self.replay(game, load=True)
            self.assertEqual(expected_hash, authoritative_state_hash(replayed.state))

    def test_opponent_five_color_spell_does_not_trigger_multicolored_cast_all_colors(self) -> None:
        game = self.session(760150)
        _, program = self._install_watcher(game, seat="A")
        spell_b = self.add(game.engine, "Test Five Color Instant Spell", seat="B", zone="hand", ref="spell-5c-b")
        mana_b = {"W": 1, "U": 1, "B": 1, "R": 1, "G": 1}
        self.prepare(game, mana={})
        game.state.players["B"].mana_pool.update(mana_b)
        self.checkpoint(game)

        p1, p2 = self._run_with_owner_hooks(game, program)
        with p1, p2:
            self.cast(game, "B", spell_b, payment=mana_b)
            self.assertEqual(1, len(game.state.stack))
            self.assertEqual("spell", game.state.stack[0].kind)
            self.assertIsNone(self.resolve(game))
            self.assertFalse(any(e.code == "library.scry" for e in game.state.events))
            self.assertEqual([], self.tokens(game, "angel"))


if __name__ == "__main__":
    unittest.main()
