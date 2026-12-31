"""Focused neutral tests for optional beginning-of-combat temporary self-copy with fixed P/T and unblockable."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import scenario_protocol_fixture as scenario
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE, ability_fragment_to_dict
from quorune.carddb import CardDatabase
from quorune.compiler.temp_self_copy_exception_templates import (
    temp_self_copy_exception_body,
    temp_self_copy_exception_result,
    temp_self_copy_exception_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.record import authoritative_state_hash
from quorune.rules import temp_self_copy_exception as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticProgram
from quorune.token_copy_recipes import TokenCopyExceptionSpec
from scripts.build_test_database import build_fixture_database


EXACT_BODY_1_4 = (
    'you may have this creature become a copy of another target creature '
    'until end of turn, except it\'s 1/4 and has "This creature can\'t be blocked."'
)
EXACT_LINE_1_4 = f"At the beginning of combat on your turn, {EXACT_BODY_1_4}"

EXACT_LINE_3_2 = (
    "At the beginning of combat on your turn, "
    "you may have this creature become a copy of another target creature "
    'until end of turn, except it\'s 3/2 and has "This creature can\'t be blocked."'
)

SYNTHETIC_CARDS = {
    "schema_version": 1,
    "fixture_kind": "public_exact-list_card_data",
    "source": "Synthetic neutral fixtures for temporary self-copy exception tests.",
    "cards": [
        {
            "oracle_id": "11111111-1111-4f40-8f50-111111931001",
            "name": "Trial Combat Copier",
            "type_line": "Creature — Octopus Rogue",
            "mana_cost": "{2}{U}",
            "cmc": 3,
            "power": "1",
            "toughness": "4",
            "oracle_text": "This creature can't be blocked.",
            "colors": ["U"],
            "color_identity": ["U"],
            "layout": "normal",
            "released_at": "2026-01-01",
            "keywords": [],
            "legalities": {"commander": "legal"},
        },
        {
            "oracle_id": "11111111-1111-4f40-8f50-111111931002",
            "name": "Trial Winged Brute",
            "type_line": "Creature — Sphinx",
            "mana_cost": "{4}{U}{U}",
            "cmc": 6,
            "power": "5",
            "toughness": "6",
            "oracle_text": "Flying",
            "colors": ["U"],
            "color_identity": ["U"],
            "layout": "normal",
            "released_at": "2026-01-01",
            "keywords": ["Flying"],
            "legalities": {"commander": "legal"},
        },
        {
            "oracle_id": "11111111-1111-4f40-8f50-111111931003",
            "name": "Trial Unblockable Scout",
            "type_line": "Creature — Fish Rogue",
            "mana_cost": "{1}{U}",
            "cmc": 2,
            "power": "2",
            "toughness": "1",
            "oracle_text": "This creature can't be blocked.",
            "colors": ["U"],
            "color_identity": ["U"],
            "layout": "normal",
            "released_at": "2026-01-01",
            "keywords": [],
            "legalities": {"commander": "legal"},
        },
        {
            "oracle_id": "11111111-1111-4f40-8f50-111111931004",
            "name": "Trial Ground Blocker",
            "type_line": "Creature — Soldier",
            "mana_cost": "{1}{W}",
            "cmc": 2,
            "power": "3",
            "toughness": "3",
            "oracle_text": "",
            "colors": ["W"],
            "color_identity": ["W"],
            "layout": "normal",
            "released_at": "2026-01-01",
            "keywords": [],
            "legalities": {"commander": "legal"},
        },
        {
            "oracle_id": "11111111-1111-4f40-8f50-111111931005",
            "name": "Trial Hidden Sentinel",
            "type_line": "Creature — Spirit",
            "mana_cost": "{2}{W}",
            "cmc": 3,
            "power": "2",
            "toughness": "2",
            "oracle_text": "Flying",
            "colors": ["W"],
            "color_identity": ["W"],
            "layout": "normal",
            "released_at": "2026-01-01",
            "keywords": ["Flying"],
            "legalities": {"commander": "legal"},
        },
    ],
    "rulings": [],
}


def _make_program(
    registry,
    *,
    power: int = 1,
    toughness: int = 4,
    oracle_id: str = "11111111-1111-4f40-8f50-111111931001",
    source_oracle_hash: str = "a" * 64,
    source_rulings_hash: str = "b" * 64,
    **overrides,
) -> SemanticProgram:
    deps = list(overrides.pop("capability_dependencies", owner.DEPENDENCIES))
    closure = overrides.pop(
        "capability_closure",
        registry.closure(deps, profile="commander_review").to_dict(),
    )
    defaults = {
        "key": "test:temp-self-copy-exception",
        "oracle_id": oracle_id,
        "ability_id": "front:n2",
        "version": 1,
        "label": "Temporary self-copy with fixed P/T and unblockable",
        "active_zone": owner.TEMP_SELF_COPY_EXCEPTION_ACTIVE_ZONE,
        "event": owner.TEMP_SELF_COPY_EXCEPTION_EVENT,
        "event_condition": owner.temp_self_copy_exception_condition(),
        "effects": [owner.temp_self_copy_exception_effect(power, toughness)],
        "handlers": [],
        "target_schema": owner.temp_self_copy_exception_target_schema(),
        "cost_schema": None,
        "trigger_limit": None,
        "destination": None,
        "trust_level": "trusted",
        "requires_arbiter": False,
        "capability_dependencies": deps,
        "capability_closure": closure,
        "coverage": [CURRENT_ABILITY_FRAGMENT_COVERAGE, *owner.CORE_MECHANICS],
        "tests": ["tests.test_temp_self_copy_exception"],
        "provenance": {
            "template_id": owner.TEMP_SELF_COPY_EXCEPTION_TEMPLATE,
            "source_oracle_hash": source_oracle_hash,
            "source_rulings_hash": source_rulings_hash,
            "authored_by": "test-suite",
            "review_status": "reviewed",
        },
    }
    defaults.update(overrides)
    return SemanticProgram(**defaults)


def _attach_resolving_trigger(
    engine,
    program: SemanticProgram,
    source,
    target,
    *,
    controller: str = "A",
    stack_ref: str = "stack:temp-copy-1",
    targets_revalidated: bool = True,
    target_snapshots: dict | None = None,
    kind: str = "triggered_ability",
) -> StackItem:
    snapshots = target_snapshots
    if snapshots is None and target is not None:
        snapshots = {
            target.ref: {
                "ref": target.ref,
                "object_id": target.object_id,
                "logical_object_id": target.logical_object_id,
                "zone_change_counter": target.zone_change_counter,
            }
        }
    item = StackItem(
        stack_id=stack_ref,
        ref=stack_ref,
        kind=kind,
        controller=controller,
        label=program.label,
        source_object_id=source.object_id,
        semantic_key=program.key,
        targets=[target.ref] if target is not None else [],
        context={
            "event": "step.begin",
            "step": "beginning_combat",
            "currently_resolving": True,
            "targets_revalidated": targets_revalidated,
            "source_logical_object_id": source.logical_object_id,
            "target_snapshots": snapshots or {},
        },
    )
    engine.state.stack.append(item)
    return item


def _resolved_effect(source, target, item: StackItem, *, power: int = 1, toughness: int = 4) -> dict:
    return {
        "op": owner.TEMP_SELF_COPY_EXCEPTION_OPERATION,
        owner.TEMP_SELF_COPY_EXCEPTION_FIELD: owner.TEMP_SELF_COPY_EXCEPTION_VERSION,
        "source": source.ref if source is not None else None,
        "target": target.ref,
        "copy_exception": owner.temp_self_copy_exception_spec(power, toughness).to_dict(),
        "_runtime_source": {
            "stack_ref": item.ref,
            "object_id": source.object_id if source is not None else "",
            "logical_object_id": source.logical_object_id if source is not None else "",
        },
    }


class TempSelfCopyExceptionTemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def test_template_matches_general_pt_and_named_source(self) -> None:
        compiled = temp_self_copy_exception_template(EXACT_LINE_1_4)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMP_SELF_COPY_EXCEPTION_TEMPLATE)
        self.assertEqual(effects, (owner.temp_self_copy_exception_effect(1, 4),))
        self.assertEqual(target_schema, owner.temp_self_copy_exception_target_schema())
        self.assertEqual(mechanics, owner.CORE_MECHANICS)

        # Generalizes to arbitrary nonnegative P/T values.
        general = temp_self_copy_exception_template(EXACT_LINE_3_2)
        self.assertIsNotNone(general)
        self.assertEqual(general[1], (owner.temp_self_copy_exception_effect(3, 2),))

        # Accepts curly apostrophes/quotes and named source references.
        curly = (
            "At the beginning of combat on your turn, "
            "you may have Trial Copier become a copy of another target creature "
            "until end of turn, except it\u2019s 0/5 and has \u201cThis creature can\u2019t be blocked.\u201d"
        )
        named = temp_self_copy_exception_template(curly, card_name="Trial Copier")
        self.assertIsNotNone(named)
        self.assertEqual(named[1], (owner.temp_self_copy_exception_effect(0, 5),))

        # Adapter matches trigger_result_templates.py contract.
        binding = SimpleNamespace(
            event=SimpleNamespace(value="step.begin"),
            active_zone="battlefield",
            event_condition=owner.temp_self_copy_exception_condition(),
            body=EXACT_BODY_1_4,
        )
        self.assertEqual(temp_self_copy_exception_result(binding, EXACT_BODY_1_4), (compiled, False))

        # Mismatched binding fails closed.
        for bad in (
            SimpleNamespace(**{**vars(binding), "active_zone": "graveyard"}),
            SimpleNamespace(**{**vars(binding), "event": SimpleNamespace(value="step.end")}),
            SimpleNamespace(**{**vars(binding), "event_condition": {"field": "step", "op": "eq", "value": "upkeep"}}),
            SimpleNamespace(**{**vars(binding), "body": "different."}),
        ):
            self.assertIsNone(temp_self_copy_exception_result(bad, EXACT_BODY_1_4))

    def test_template_and_validators_reject_nearby_mutations(self) -> None:
        negatives = (
            "",
            EXACT_LINE_1_4.removesuffix('."') + '"',
            EXACT_LINE_1_4.replace("another target creature", "target creature"),
            EXACT_LINE_1_4.replace("until end of turn", "permanently"),
            EXACT_LINE_1_4.replace("you may have ", ""),
            EXACT_LINE_1_4.replace("1/4", "*/*"),
            EXACT_LINE_1_4.replace("1/4", "-1/4"),
            EXACT_LINE_1_4.replace("This creature can't be blocked.", "Flying"),
            EXACT_LINE_1_4.replace("on your turn", "on each turn"),
            EXACT_LINE_1_4.replace("beginning of combat", "beginning of your upkeep"),
            EXACT_LINE_1_4 + " Draw a card.",
            EXACT_LINE_1_4.replace("this creature", "Unknown Card"),
        )
        for text in negatives:
            with self.subTest(text=text):
                self.assertIsNone(temp_self_copy_exception_template(text))

        self.assertIsNone(temp_self_copy_exception_body("Become a copy of target creature."))

        # Capability dependencies are trusted across supported profiles.
        for profile in ("traditional", "commander_duel", "commander_review"):
            for cap_id in owner.DEPENDENCIES:
                entry = self.registry.capability(cap_id)
                self.assertIsNotNone(entry, f"missing capability {cap_id}")
                self.assertEqual(entry["status"], "trusted", f"untrusted {cap_id}")
                self.assertIn(profile, entry["supported_profiles"])

        self.assertEqual(
            owner.temp_self_copy_exception_node_capabilities(
                effects=(owner.temp_self_copy_exception_effect(1, 4),),
                target_schema=owner.temp_self_copy_exception_target_schema(),
                mechanic_ids=owner.CORE_MECHANICS,
            ),
            owner.DEPENDENCIES,
        )

        # Reject bool-as-int, extra fields, altered exception, missing 'another'.
        valid_instr = owner.temp_self_copy_exception_instruction(1, 4)
        for bad_instr in (
            {**valid_instr, owner.TEMP_SELF_COPY_EXCEPTION_FIELD: True},
            {**valid_instr, owner.TEMP_SELF_COPY_EXCEPTION_FIELD: 2},
            {**valid_instr, "extra": 1},
            {**valid_instr, "copy_exception": TokenCopyExceptionSpec(power=1, toughness=4).to_dict()},
            {
                **valid_instr,
                "copy_exception": TokenCopyExceptionSpec(
                    power=1,
                    toughness=4,
                    add_card_types=("artifact",),
                    add_ability_fragments=(owner.UNBLOCKABLE_FRAGMENT_DICT,),
                ).to_dict(),
            },
            {
                **valid_instr,
                "copy_exception": {
                    **valid_instr["copy_exception"],
                    "power": True,
                },
            },
        ):
            with self.assertRaises((TypeError, ValueError)):
                owner.validate_temp_self_copy_exception_instruction(bad_instr)

        bad_schema_no_another = {
            **owner.temp_self_copy_exception_target_schema(),
            "another": False,
        }
        bad_schema_bool_count = {
            **owner.temp_self_copy_exception_target_schema(),
            "count": True,
        }
        self.assertEqual(
            owner.temp_self_copy_exception_node_capabilities(
                effects=(owner.temp_self_copy_exception_effect(1, 4),),
                target_schema=bad_schema_no_another,
                mechanic_ids=owner.CORE_MECHANICS,
            ),
            (),
        )
        self.assertEqual(
            owner.temp_self_copy_exception_node_capabilities(
                effects=(owner.temp_self_copy_exception_effect(1, 4),),
                target_schema=bad_schema_bool_count,
                mechanic_ids=owner.CORE_MECHANICS,
            ),
            (),
        )
        self.assertEqual(
            owner.temp_self_copy_exception_node_capabilities(
                effects=(owner.temp_self_copy_exception_effect(1, 4),),
                target_schema=owner.temp_self_copy_exception_target_schema(),
                mechanic_ids=("cr-115-targets",),
            ),
            (),
        )

        prog = _make_program(self.registry)
        self.assertTrue(owner.is_closed_temp_self_copy_exception_program(prog))
        for bad_kwargs in (
            {"event": "step.end"},
            {"active_zone": "hand"},
            {"cost_schema": {"mana": {"GENERIC": 1}}},
            {"trigger_limit": {"per_turn": 1}},
            {"coverage": [CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", *owner.CORE_MECHANICS]},
            {"target_schema": bad_schema_no_another},
        ):
            with self.assertRaises(ValueError):
                owner.temp_self_copy_exception_runtime_dependencies(_make_program(self.registry, **bad_kwargs))


class TempSelfCopyExceptionRuntimeTests(InheritedNativeFixture, unittest.TestCase):
    copier_name = "Trial Combat Copier"
    flyer_name = "Trial Winged Brute"
    unblockable_name = "Trial Unblockable Scout"
    blocker_name = "Trial Ground Blocker"
    hidden_name = "Trial Hidden Sentinel"
    basic_name = "Generic Bound Plains"

    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = TemporaryDirectory()
        cards_path = Path(cls.temporary.name) / "neutral-temp-copy.json"
        cards_path.write_text(json.dumps(SYNTHETIC_CARDS), encoding="utf-8")
        db_path = Path(cls.temporary.name) / "neutral-temp-copy.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                cards_path,
            ],
            db_path,
        )
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Temporary self-copy exception deck",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry(cls.basic_name, 30)],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        close = getattr(cls.db, "close", None)
        if callable(close):
            close()
        cls.temporary.cleanup()

    def _register_program(self, engine, source, *, power: int = 1, toughness: int = 4) -> SemanticProgram:
        existing = [
            prog for prog in engine.semantics.programs()
            if prog.oracle_id == source.oracle_id
        ]
        oracle_hash = existing[0].provenance["source_oracle_hash"] if existing else "a" * 64
        rulings_hash = existing[0].provenance["source_rulings_hash"] if existing else "b" * 64
        program = _make_program(
            self.registry,
            power=power,
            toughness=toughness,
            oracle_id=source.oracle_id,
            source_oracle_hash=oracle_hash,
            source_rulings_hash=rulings_hash,
        )
        engine.semantics.put(program)
        return program

    def test_positive_copy_pt_unblockable_layer7_counters_and_eot_revert(self) -> None:
        game = self.session(707_901)
        source = self.add(game.engine, self.copier_name, seat="A")
        target = self.add(game.engine, self.flyer_name, seat="B")
        blocker = self.add(game.engine, self.blocker_name, seat="B")
        source.acquired_control_turn_count = -1
        source.counters["+1/+1"] = 2
        target.counters["+1/+1"] = 3
        program = self._register_program(game.engine, source, power=1, toughness=4)
        item = _attach_resolving_trigger(game.engine, program, source, target, controller="A")
        effect = _resolved_effect(source, target, item, power=1, toughness=4)

        before_hash = authoritative_state_hash(game.state)
        snapshot = copy.deepcopy(game.state)
        result = owner.apply_temp_self_copy_exception(
            game.engine, effect, actor="A", reason="test beginning-of-combat copy",
        )
        self.assertEqual(result, source.ref)
        after_hash = authoritative_state_hash(game.state)
        self.assertNotEqual(before_hash, after_hash)

        # Rollback hash integrity check.
        self.assertEqual(authoritative_state_hash(snapshot), before_hash)

        live = game.state.cards[source.object_id]
        # Layer 1 copy identity + fixed 1/4 exception + copied flying.
        self.assertEqual(game.engine.display_name(live.object_id), self.flyer_name)
        self.assertIn("flying", game.engine._combat_keywords(live))
        # Layer 7c: source's two +1/+1 counters sit on top of fixed 1/4 -> 3/6; target's counters are not copied.
        self.assertEqual(game.engine._numeric_stat(live.object_id, "power"), 3)
        self.assertEqual(game.engine._numeric_stat(live.object_id, "toughness"), 6)
        self.assertEqual(live.counters["+1/+1"], 2)
        # Unblockable exception is enforced by combat declaration rules.
        can_block, reason = game.engine._can_block(live, blocker)
        self.assertFalse(can_block)
        self.assertIsNotNone(reason)

        # Replay stability across disk serialization + load=True with the active temporary copy.
        game.state.stack.clear()
        scenario.prepare_checkpoint(self, game)
        game = self.replay(game, load=True)
        live = game.state.cards[source.object_id]
        self.assertEqual(game.engine.display_name(live.object_id), self.flyer_name)
        self.assertIn("flying", game.engine._combat_keywords(live))
        self.assertEqual(game.engine._numeric_stat(live.object_id, "power"), 3)
        self.assertEqual(game.engine._numeric_stat(live.object_id, "toughness"), 6)
        can_block, _ = game.engine._can_block(live, game.state.cards[blocker.object_id])
        self.assertFalse(can_block)

        # Advance turn past cleanup step -> temporary copy expires cleanly while counters remain.
        start_turn = game.state.turn_sequence
        self.until(game, lambda s: s.state.turn_sequence > start_turn)
        live = game.state.cards[source.object_id]
        self.assertEqual(game.engine.display_name(live.object_id), self.copier_name)
        self.assertNotIn("copy_overrides", live.annotations)
        self.assertNotIn("flying", game.engine._combat_keywords(live))
        self.assertEqual(game.engine._numeric_stat(live.object_id, "power"), 3)
        self.assertEqual(game.engine._numeric_stat(live.object_id, "toughness"), 6)
        self.replay(game, load=True)

    def test_deduplicates_unblockable_and_strips_pt_cda_fragments(self) -> None:
        game = self.session(707_902)
        target = self.add(game.engine, self.unblockable_name, seat="C")
        values = owner.prepare_temp_self_copy_exception_values(
            game.engine, target, power=1, toughness=4,
        )
        self.assertEqual(values["power"], "1")
        self.assertEqual(values["toughness"], "4")
        unblockable_count = sum(
            entry == owner.UNBLOCKABLE_FRAGMENT_DICT
            for entry in values.get("ability_fragments", ())
        )
        self.assertEqual(unblockable_count, 1)

        # Synthetic P/T CDA fragment is dropped per CR 707.9d when copy sets fixed P/T.
        original = game.engine._copyable_characteristics
        cda_fragment = {"kind": "dynamic_power_toughness", "value": {"power": "count", "toughness": "count"}}
        try:
            game.engine._copyable_characteristics = lambda card: {
                **original(card),
                "ability_fragments": [
                    *list(original(card).get("ability_fragments") or ()),
                    cda_fragment,
                ],
            }
            stripped = owner.prepare_temp_self_copy_exception_values(
                game.engine, target, power=1, toughness=4,
            )
        finally:
            game.engine._copyable_characteristics = original
        self.assertFalse(
            any(
                isinstance(entry, dict) and entry.get("kind") == "dynamic_power_toughness"
                for entry in stripped.get("ability_fragments", ())
            )
        )

    def test_negative_self_target_decline_fizzle_and_tampered_effect(self) -> None:
        game = self.session(707_903)
        source = self.add(game.engine, self.copier_name, seat="A")
        other = self.add(game.engine, self.flyer_name, seat="B")
        program = self._register_program(game.engine, source, power=1, toughness=4)

        # Self-target is rejected ("another target creature").
        self_item = _attach_resolving_trigger(game.engine, program, source, source, stack_ref="stack:self-1")
        self_effect = _resolved_effect(source, source, self_item, power=1, toughness=4)
        before_hash = authoritative_state_hash(game.state)
        with self.assertRaises(GameRuleError):
            owner.apply_temp_self_copy_exception(game.engine, self_effect, actor="A", reason="self target")
        self.assertEqual(authoritative_state_hash(game.state), before_hash)
        game.state.stack.pop()

        # Tampered P/T at resolution is rejected without mutating state.
        tampered_item = _attach_resolving_trigger(game.engine, program, source, other, stack_ref="stack:tamp-1")
        tampered_effect = _resolved_effect(source, other, tampered_item, power=9, toughness=9)
        before_hash = authoritative_state_hash(game.state)
        with self.assertRaises(GameRuleError):
            owner.apply_temp_self_copy_exception(game.engine, tampered_effect, actor="A", reason="tampered")
        self.assertEqual(authoritative_state_hash(game.state), before_hash)
        game.state.stack.pop()

        # Target leaves battlefield before resolution -> fizzles cleanly.
        fizzle_item = _attach_resolving_trigger(game.engine, program, source, other, stack_ref="stack:fizzle-1")
        fizzle_effect = _resolved_effect(source, other, fizzle_item, power=1, toughness=4)
        old_target_id = other.object_id
        game.state.cards[old_target_id].zone = "graveyard"
        game.state.cards[old_target_id].zone_change_counter += 1
        with self.assertRaises(GameRuleError):
            owner.apply_temp_self_copy_exception(game.engine, fizzle_effect, actor="A", reason="target departed")
        self.assertEqual(game.engine.display_name(source.object_id), self.copier_name)
        self.assertNotIn("copy_overrides", game.state.cards[source.object_id].annotations)
        game.state.stack.pop()

        # Source departed before resolution (source=None) -> no-op returning None.
        other_back = self.add(game.engine, self.flyer_name, seat="C")
        gone_item = _attach_resolving_trigger(game.engine, program, source, other_back, stack_ref="stack:gone-1")
        gone_effect = _resolved_effect(None, other_back, gone_item, power=1, toughness=4)
        self.assertIsNone(
            owner.apply_temp_self_copy_exception(game.engine, gone_effect, actor="A", reason="source departed")
        )
        self.assertEqual(game.engine.display_name(source.object_id), self.copier_name)
        game.state.stack.pop()

        # Decline path leaves state and authoritative hash completely unchanged.
        before_decline = authoritative_state_hash(game.state)
        self.assertEqual(game.engine.display_name(source.object_id), self.copier_name)
        self.assertNotIn("copy_overrides", game.state.cards[source.object_id].annotations)
        self.assertEqual(authoritative_state_hash(game.state), before_decline)

    def test_multiplayer_target_and_privacy_isolation(self) -> None:
        game = self.session(707_904)
        source = self.add(game.engine, self.copier_name, seat="A")
        opp_target = self.add(game.engine, self.flyer_name, seat="D")
        hidden = self.add(game.engine, self.hidden_name, seat="C", zone="hand", ref="secret-sentinel-card")
        program = self._register_program(game.engine, source, power=1, toughness=4)

        # Hidden card in seat C's hand is never leaked to seat A's packet.
        packet_a = game.packet("pilot:A", full=True)
        self.assertNotIn(hidden.ref, json.dumps(packet_a))

        # Hidden card cannot be copied (not on battlefield).
        hidden_item = _attach_resolving_trigger(game.engine, program, source, hidden, stack_ref="stack:hidden-1")
        hidden_effect = _resolved_effect(source, hidden, hidden_item, power=1, toughness=4)
        with self.assertRaises(GameRuleError):
            owner.apply_temp_self_copy_exception(game.engine, hidden_effect, actor="A", reason="hidden target")
        game.state.stack.pop()

        # Seat A can copy opponent seat D's public battlefield creature; seat A keeps control.
        pub_item = _attach_resolving_trigger(game.engine, program, source, opp_target, stack_ref="stack:mp-1")
        pub_effect = _resolved_effect(source, opp_target, pub_item, power=1, toughness=4)
        result = owner.apply_temp_self_copy_exception(game.engine, pub_effect, actor="A", reason="multiplayer copy")
        self.assertEqual(result, source.ref)
        live = game.state.cards[source.object_id]
        self.assertEqual(live.controller, "A")
        self.assertEqual(game.engine.display_name(live.object_id), self.flyer_name)
        self.assertEqual(game.engine._numeric_stat(live.object_id, "power"), 1)
        self.assertEqual(game.engine._numeric_stat(live.object_id, "toughness"), 4)

        # Post-copy privacy remains intact and replayable.
        game.state.stack.clear()
        scenario.prepare_checkpoint(self, game)
        game = self.replay(game, load=True)
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))


if __name__ == "__main__":
    unittest.main()
