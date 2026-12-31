"""Focused tests for neutral copy-single-target-for-all-other-targets mechanic owner."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

import scenario_protocol_fixture as scenario
from common import packet_without_decision_capability, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.copy_single_target_all_others_templates import (
    copy_single_target_all_others_entry_template,
    copy_single_target_all_others_template,
)
from quorune.continuous_effect_values import ContinuousObjectIdentity
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import FrozenMap
from quorune.rules import copy_single_target_all_others as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.model import (
    OrderingChoice,
    SemanticChoiceError,
)
from quorune.source_entry_cast_information import (
    CastSpellReceipt,
    EntryCastInformation,
    SOURCE_ENTRY_CAST_HAND_COVERAGE,
    SOURCE_ENTRY_CAST_HAND_MECHANIC,
    SOURCE_ENTRY_CAST_INFORMATION_FIELD,
    SOURCE_ENTRY_CAST_COVERAGE,
    SOURCE_ENTRY_CAST_MECHANIC,
    source_entry_cast_condition,
)


EXACT_BODY = (
    "choose target spell or ability that targets only a single permanent or player. "
    "Copy that spell or ability for each other permanent or player the spell or ability could target. "
    "Each copy targets a different one of those permanents and players."
)
EXACT_HAND_ENTRY_BODY = f"if you cast it from your hand, {EXACT_BODY}"


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


def _make_receipt(
    *,
    card,
    caster: str,
    origin: str,
    origin_owner: str,
    stack_ref: str = "S90",
) -> dict[str, object]:
    info = EntryCastInformation(
        source=ContinuousObjectIdentity(card.object_id, card.logical_object_id),
        cast=CastSpellReceipt(
            caster=caster,
            origin=origin,
            origin_owner=origin_owner,
            stack_ref=stack_ref,
            stack_logical_object_id=f"{card.object_id}@1",
        ),
    )
    return info.to_dict()


def _make_trigger_item(
    *,
    controller: str,
    source_card,
    targets: list[str],
    entry_info: dict[str, object] | None,
    ref: str = "S99",
) -> StackItem:
    context: dict[str, object] = {
        "event": "permanent.enter",
        "source_logical_object_id": source_card.logical_object_id,
    }
    if entry_info is not None:
        context[SOURCE_ENTRY_CAST_INFORMATION_FIELD] = entry_info
    return StackItem(
        stack_id=f"stack:{ref}",
        ref=ref,
        kind="triggered_ability",
        controller=controller,
        label="Copy single target trigger",
        source_object_id=source_card.object_id,
        targets=list(targets),
        context=context,
    )


class CopySingleTargetAllOthersUnitTests(unittest.TestCase):
    def test_template_compilation_and_negative_wordings_copy_single_target_all_others(self) -> None:
        compiled = copy_single_target_all_others_template(EXACT_BODY, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertEqual(effects, (owner.effect_spec(stack_ref="$target.0", controller="$controller"),))
        self.assertEqual(schema, owner.target_schema())
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertEqual(owner.node_capabilities(effects, schema), owner.DEPENDENCIES)

        # Case/whitespace/trailing period/curly apostrophe variations
        variant = "  Choose target spell or ability that targets only a single permanent or player.   Copy that spell or ability for each other permanent or player the spell or ability could target. Each copy targets a different one of those permanents and players  "
        self.assertEqual(copy_single_target_all_others_template(variant, source_is_permanent=True), compiled)

        # Full hand-cast entry wrapper
        entry = copy_single_target_all_others_entry_template(EXACT_HAND_ENTRY_BODY, source_is_permanent=True)
        self.assertIsNotNone(entry)
        e_tpl, e_effects, e_schema, e_mechanics, e_cond = entry
        self.assertEqual(e_tpl, owner.TEMPLATE)
        self.assertEqual(e_effects, effects)
        self.assertEqual(e_schema, schema)
        self.assertIn(SOURCE_ENTRY_CAST_MECHANIC, e_mechanics)
        self.assertIn(SOURCE_ENTRY_CAST_HAND_MECHANIC, e_mechanics)
        self.assertEqual(e_cond, source_entry_cast_condition(origin="hand"))

        # Non-permanent sources fail closed
        self.assertIsNone(copy_single_target_all_others_template(EXACT_BODY, source_is_permanent=False))
        self.assertIsNone(copy_single_target_all_others_template(EXACT_BODY, source_is_permanent=None))
        self.assertIsNone(copy_single_target_all_others_entry_template(EXACT_HAND_ENTRY_BODY, source_is_permanent=False))
        self.assertIsNone(copy_single_target_all_others_entry_template(EXACT_BODY, source_is_permanent=True))

        # Nearby altered wordings fail closed
        bad_clauses = (
            "",
            "choose target spell that targets only a single permanent or player. Copy that spell or ability for each other permanent or player the spell or ability could target. Each copy targets a different one of those permanents and players.",
            "choose target spell or ability that targets only a single creature or player. Copy that spell or ability for each other permanent or player the spell or ability could target. Each copy targets a different one of those permanents and players.",
            "you may choose target spell or ability that targets only a single permanent or player. Copy that spell or ability for each other permanent or player the spell or ability could target. Each copy targets a different one of those permanents and players.",
            "choose target spell or ability that targets only a single permanent or player. Copy that spell or ability for each permanent or player the spell or ability could target. Each copy targets a different one of those permanents and players.",
            "choose target spell or ability that targets only a single permanent or player. Copy that spell or ability for each other permanent the spell or ability could target. Each copy targets a different one of those permanents and players.",
            EXACT_BODY + " Draw a card.",
        )
        for bad in bad_clauses:
            with self.subTest(bad=bad):
                self.assertIsNone(copy_single_target_all_others_template(bad, source_is_permanent=True))

    def test_program_and_spec_invariants_copy_single_target_all_others(self) -> None:
        effect = owner.effect_spec()
        schema = owner.target_schema()
        self.assertEqual(owner.parse_effect(effect, expected_stack="$target.0", expected_controller="$controller"), {"controller": "$controller"})

        for bad_effect in (
            None,
            {},
            {**effect, "op": "damage"},
            {**effect, owner.FIELD: 2},
            {**effect, owner.FIELD: True},
            {**effect, "extra": 1},
            {**effect, owner.SPEC_FIELD: {"controller": "$controller", "extra": 1}},
            {**effect, "stack": ""},
            {**effect, owner.SPEC_FIELD: {"controller": ""}},
        ):
            with self.subTest(bad_effect=bad_effect):
                with self.assertRaises(ValueError):
                    owner.parse_effect(bad_effect)

        self.assertEqual(owner.node_capabilities((effect,), schema), owner.DEPENDENCIES)
        self.assertEqual(owner.node_capabilities((effect, effect), schema), ())
        self.assertEqual(owner.node_capabilities((effect,), {**schema, "count": True}), ())
        self.assertEqual(owner.node_capabilities((effect,), {**schema, "categories": ["spell"]}), ())
        self.assertEqual(owner.node_capabilities((effect,), None), ())

        # Valid hand-cast entry trigger program
        program = SimpleNamespace(
            event="permanent.enter.self",
            active_zone="battlefield",
            event_condition=source_entry_cast_condition(origin="hand"),
            cost_schema=None,
            trigger_limit=None,
            handlers=(),
            target_schema=schema,
            effects=(effect,),
            coverage=(
                "intervening_condition",
                SOURCE_ENTRY_CAST_COVERAGE,
                SOURCE_ENTRY_CAST_HAND_COVERAGE,
                owner.MECHANIC,
            ),
            capability_dependencies=owner.TRIGGER_DEPENDENCIES,
        )
        self.assertEqual(owner.runtime_dependencies(program), owner.TRIGGER_DEPENDENCIES)

        # Invalid trigger shapes fail closed
        for bad_patch in (
            {"event_condition": {"field": "unexpected", "op": "eq", "value": True}},
            {"cost_schema": {"mana": {}}},
            {"trigger_limit": 1},
            {"handlers": ({"handler_id": "x"},)},
            {"target_schema": {**schema, "categories": ["spell"]}},
        ):
            with self.subTest(bad_patch=bad_patch):
                bad_prog = SimpleNamespace(**{**program.__dict__, **bad_patch})
                with self.assertRaises(ValueError):
                    owner.runtime_dependencies(bad_prog)

        # Order permutation validator
        self.assertEqual(owner.validate_copy_order(["B", "A"], ["A", "B"]), ("B", "A"))
        for bad_order in (
            "AB",
            ["A"],
            ["A", "A"],
            ["A", "C"],
            ["A", "B", "C"],
            [1, 2],
        ):
            with self.subTest(bad_order=bad_order):
                with self.assertRaises(GameRuleError):
                    owner.validate_copy_order(bad_order, ["A", "B"])

    def test_hand_cast_receipt_validation(self) -> None:
        card = SimpleNamespace(object_id="obj-1", logical_object_id="obj-1@2")
        host = SimpleNamespace()

        hand_ok = _make_trigger_item(
            controller="A",
            source_card=card,
            targets=["S1"],
            entry_info=_make_receipt(card=card, caster="A", origin="hand", origin_owner="A"),
        )
        self.assertTrue(owner.entry_cast_was_from_hand(host, hand_ok, controller="A"))
        self.assertFalse(owner.entry_cast_was_from_hand(host, hand_ok, controller="B"))

        for bad_origin in ("command", "graveyard", "exile", "library"):
            with self.subTest(origin=bad_origin):
                item = _make_trigger_item(
                    controller="A",
                    source_card=card,
                    targets=["S1"],
                    entry_info=_make_receipt(card=card, caster="A", origin=bad_origin, origin_owner="A"),
                )
                self.assertFalse(owner.entry_cast_was_from_hand(host, item, controller="A"))

        # Cast from opponent's hand fails origin_owner check
        opp_hand = _make_trigger_item(
            controller="A",
            source_card=card,
            targets=["S1"],
            entry_info=_make_receipt(card=card, caster="A", origin="hand", origin_owner="B"),
        )
        self.assertFalse(owner.entry_cast_was_from_hand(host, opp_hand, controller="A"))

        # Blinked / noncast entry (cast=None)
        blinked_info = EntryCastInformation(
            source=ContinuousObjectIdentity(card.object_id, card.logical_object_id),
            cast=None,
        ).to_dict()
        blinked = _make_trigger_item(controller="A", source_card=card, targets=["S1"], entry_info=blinked_info)
        self.assertFalse(owner.entry_cast_was_from_hand(host, blinked, controller="A"))

        # Missing receipt
        missing = _make_trigger_item(controller="A", source_card=card, targets=["S1"], entry_info=None)
        self.assertFalse(owner.entry_cast_was_from_hand(host, missing, controller="A"))

        # Mismatched incarnation (blinked after original hand cast)
        stale_card = SimpleNamespace(object_id="obj-1", logical_object_id="obj-1@1")
        stale = _make_trigger_item(
            controller="A",
            source_card=card,
            targets=["S1"],
            entry_info=_make_receipt(card=stale_card, caster="A", origin="hand", origin_owner="A"),
        )
        self.assertFalse(owner.entry_cast_was_from_hand(host, stale, controller="A"))

    def test_semantic_choice_prepare_and_complete(self) -> None:
        effect = owner.effect_spec()
        trigger_obj = SimpleNamespace(ref="S10", targets=["S1"], controller="A")

        def make_query(plans: dict[str, dict[str, object]], active=("A", "B")):
            return SimpleNamespace(
                active_seats=active,
                stack_object=lambda ref: trigger_obj if ref == "S10" else None,
                stack_target_schema=lambda ref, actor=None: {"copy_plans": plans} if ref == "S1" and actor == "A" else {},
            )

        def make_ctx(query):
            return SimpleNamespace(actor="A", stack_ref="S10", stack_label="Copy trigger", query=query)

        # 0 other targets -> automatic empty
        prep0 = owner.prepare_copy_single_target_all_others(effect, make_ctx(make_query({})))
        self.assertIsNotNone(prep0.auto_continue)
        self.assertEqual(prep0.preparation_intents, ())

        # 1 other target -> automatic single CopyStackItemIntent
        one_plan = {
            "C1": {
                "logical_object_id": "c1@1",
                "targets": ("C1",),
                "groups": {"g0": ["C1"]},
                "snapshots": {"C1": {"ref": "C1", "category": "permanent"}},
            }
        }
        prep1 = owner.prepare_copy_single_target_all_others(effect, make_ctx(make_query(one_plan)))
        self.assertIsNotNone(prep1.auto_continue)
        self.assertEqual(len(prep1.preparation_intents), 1)
        self.assertEqual(prep1.preparation_intents[0].targets, ("C1",))
        self.assertEqual(prep1.preparation_intents[0].controller, "A")

        # 2 other targets -> OrderingChoice
        two_plans = {
            "C1": {
                "logical_object_id": "c1@1",
                "targets": ("C1",),
                "groups": {"g0": ["C1"]},
                "snapshots": {"C1": {"ref": "C1", "category": "permanent"}},
            },
            "B": {
                "logical_object_id": "player:B",
                "targets": ("B",),
                "groups": {"g0": ["B"]},
                "snapshots": {"B": {"ref": "B", "category": "player"}},
            },
        }
        q2 = make_query(two_plans)
        prep2 = owner.prepare_copy_single_target_all_others(effect, make_ctx(q2))
        self.assertIsNone(prep2.auto_continue)
        self.assertIsNotNone(prep2.request)
        self.assertIsInstance(prep2.request.choice, OrderingChoice)
        self.assertEqual(prep2.request.choice.field_name, "order")
        self.assertTrue(prep2.request.choice.complete_permutation)
        self.assertCountEqual(prep2.request.choice.legal_refs, ("C1", "B"))
        cont = prep2.continuation_effect

        # Valid reverse order
        comp = owner.complete_copy_single_target_all_others(cont, {"order": ["C1", "B"]}, q2)
        self.assertEqual([intent.targets for intent in comp.intents], [("C1",), ("B",)])
        self.assertEqual([intent.controller for intent in comp.intents], ["A", "A"])

        # Invalid responses rejected
        for bad_resp in (
            {"order": ["C1"]},
            {"order": ["C1", "C1"]},
            {"order": ["C1", "Z"]},
            {"order": ["C1", "B"], "targets": ["B"]},
        ):
            with self.subTest(bad_resp=bad_resp):
                with self.assertRaises(SemanticChoiceError):
                    owner.complete_copy_single_target_all_others(cont, bad_resp, q2)

        # Changed board identities rejected
        changed_plans = {
            **two_plans,
            "C1": {**two_plans["C1"], "logical_object_id": "c1@2"},
        }
        with self.assertRaises(SemanticChoiceError):
            owner.complete_copy_single_target_all_others(cont, {"order": ["C1", "B"]}, make_query(changed_plans))

        # Inactive actor rejected
        with self.assertRaises(SemanticChoiceError):
            owner.complete_copy_single_target_all_others(cont, {"order": ["C1", "B"]}, make_query(two_plans, active=("B",)))


class CopySingleTargetAllOthersEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Copy single target all others",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _find_stack_item(self, game, kind_set: set[str], label_fragment: str = "") -> StackItem:
        for item in reversed(game.state.stack):
            if item.kind in kind_set and label_fragment.casefold() in item.label.casefold():
                return item
        self.fail(f"No stack item matching kinds={kind_set} label~={label_fragment!r}")

    def _activate(self, game, seat: str, card, target_ref: str) -> None:
        self.priority(game, seat)
        actions = game.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = (
            row for row in actions
            if row["id"].startswith(f"activate:{card.ref}:")
            and target_ref in row.get("target_schema", {}).get("legal_refs", ())
        )
        result = game.act(f"pilot:{seat}", {"action_id": action["id"], "targets": [target_ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)

    def _assert_state_hash_stable(self, game) -> str:
        from quorune.model import GameState

        digest = authoritative_state_hash(game.state)
        restored = GameState.from_dict(game.state.to_dict())
        self.assertEqual(authoritative_state_hash(restored), digest)
        return digest

    def test_positive_spell_copies_all_other_targets_ordered_original_last(self) -> None:
        game = self.session(90280001)
        bears_a = self.add(game.engine, "Grizzly Bears", seat="A", ref="bears-a")
        giant_b = self.add(game.engine, "Hill Giant", seat="B", ref="giant-b")
        source_card = self.add(game.engine, "Grizzly Bears", seat="A", ref="entry-src")
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="bolt-b")
        scenario.prepare_checkpoint(self, game, actor="B", active="B", mana={"R": 1})

        self.cast_for(game, "B", bolt, [bears_a.ref])
        self.replay(game, load=True)
        original = self._find_stack_item(game, {"spell"}, "Lightning Bolt")
        self.assertTrue(owner.eligible_stack_item(game.engine, original))
        self.assertEqual(owner.sole_target_ref(game.engine, original), bears_a.ref)

        # Other legal targets for "any target": giant_b, source_card, plus every active seat (A, B, C, D)
        plans = owner.enumerate_other_legal_targets(game.engine, original, actor="A")
        expected_targets = {giant_b.ref, source_card.ref, *game.engine.active_seats}
        self.assertEqual(set(plans), expected_targets)
        self.assertNotIn(bears_a.ref, plans)

        # Place giant_b on top (resolves first), seats and source_card below, original bolt stays at bottom (resolves last)
        chosen_order = [*sorted(game.engine.active_seats), source_card.ref, giant_b.ref]
        trigger = _make_trigger_item(
            controller="A",
            source_card=source_card,
            targets=[original.ref],
            entry_info=_make_receipt(card=source_card, caster="A", origin="hand", origin_owner="A"),
        )
        result = owner.resolve_copy_single_target_all_others(
            game.engine,
            owner.effect_spec(),
            actor="A",
            target_item=original,
            source_item=trigger,
            order=chosen_order,
        )
        self.assertEqual(result.original_target_ref, bears_a.ref)
        self.assertEqual(result.order, tuple(chosen_order))
        self.assertEqual(len(result.copied_refs), len(chosen_order))

        # Verify stack bottom-to-top: original below all copies, copies controlled by A in chosen order
        copies = [item for item in game.state.stack if item.kind == "spell_copy"]
        self.assertEqual(len(copies), len(chosen_order))
        self.assertEqual([c.targets[0] for c in copies], chosen_order)
        self.assertEqual([c.controller for c in copies], ["A"] * len(copies))
        self.assertIs(game.state.stack[0], original)
        self.assertEqual(game.state.stack[-1].targets, [giant_b.ref])

        # Resolve everything: giant_b, source_card, bears_a take lethal 3, each seat takes 3
        self.assertIsNone(self.resolve(game))
        self.assertEqual(giant_b.zone, "graveyard")
        self.assertEqual(source_card.zone, "graveyard")
        self.assertEqual(bears_a.zone, "graveyard")
        for seat in game.engine.active_seats:
            self.assertEqual(game.state.players[seat].life, 37)
        self._assert_state_hash_stable(game)

    def test_positive_activated_ability_copies_all_other_targets(self) -> None:
        game = self.session(90280002)
        pinger = self.add(game.engine, "Prodigal Pyromancer", seat="A", ref="pinger-a")
        pinger.acquired_control_turn_count = -1
        target_a = self.add(game.engine, "Grizzly Bears", seat="A", ref="target-a")
        other_b = self.add(game.engine, "Grizzly Bears", seat="B", ref="other-b")
        scenario.prepare_checkpoint(self, game, actor="A", active="A")

        self._activate(game, "A", pinger, target_a.ref)
        self.replay(game, load=True)
        ability = self._find_stack_item(game, {"activated_ability"})
        self.assertTrue(owner.eligible_stack_item(game.engine, ability))
        plans = owner.enumerate_other_legal_targets(game.engine, ability, actor="A")
        expected = {pinger.ref, other_b.ref, *game.engine.active_seats}
        self.assertEqual(set(plans), expected)
        self.assertNotIn(target_a.ref, plans)

        chosen_order = sorted(expected)
        result = owner.resolve_copy_single_target_all_others(
            game.engine,
            owner.effect_spec(),
            actor="A",
            target_item=ability,
            order=chosen_order,
        )
        self.assertEqual(len(result.copied_refs), len(chosen_order))
        copies = [item for item in game.state.stack if item.ref in result.copied_refs]
        self.assertEqual([c.kind for c in copies], ["activated_ability"] * len(copies))
        self.assertEqual([c.controller for c in copies], ["A"] * len(copies))
        self.assertEqual([c.targets[0] for c in copies], chosen_order)
        self.assertIs(game.state.stack[0], ability)

        self.assertIsNone(self.resolve(game))
        self.assertEqual(target_a.marked_damage, 1)
        self.assertEqual(other_b.marked_damage, 1)
        self.assertEqual(pinger.zone, "graveyard")  # 1/1 takes 1 lethal damage
        for seat in game.engine.active_seats:
            self.assertEqual(game.state.players[seat].life, 39)
        self._assert_state_hash_stable(game)

    def test_positive_repeated_same_target_spell_replaces_every_slot(self) -> None:
        game = self.session(90280003)
        c1 = self.add(game.engine, "Grizzly Bears", seat="A", ref="rep-c1")
        c2 = self.add(game.engine, "Hill Giant", seat="A", ref="rep-c2")
        c3 = self.add(game.engine, "Grizzly Bears", seat="B", ref="rep-c3")
        dual_pump = self.add(game.engine, "Martial Glory", seat="A", zone="hand", ref="dual-pump")
        scenario.prepare_checkpoint(self, game, actor="A", active="A", mana={"R": 1, "W": 1})

        # Both target slots point at c1 -> CR 115.9c counts as a single subject!
        self.cast_for(game, "A", dual_pump, [c1.ref, c1.ref])
        self.replay(game, load=True)
        original = self._find_stack_item(game, {"spell"}, "Martial Glory")
        self.assertTrue(owner.eligible_stack_item(game.engine, original))
        self.assertEqual(owner.sole_target_ref(game.engine, original), c1.ref)

        plans = owner.enumerate_other_legal_targets(game.engine, original, actor="A")
        self.assertEqual(set(plans), {c2.ref, c3.ref})
        self.assertNotIn(c1.ref, plans)
        # Every slot in each copy targets the SAME new creature
        for ref, plan in plans.items():
            self.assertEqual(plan["targets"], (ref, ref))
            self.assertEqual({g: [ref for _ in slots] for g, slots in original.context["target_groups"].items()}, plan["groups"])

        order = [c2.ref, c3.ref]
        result = owner.resolve_copy_single_target_all_others(
            game.engine,
            owner.effect_spec(),
            actor="A",
            target_item=original,
            order=order,
        )
        self.assertEqual(len(result.copied_refs), 2)
        copies = [item for item in game.state.stack if item.kind == "spell_copy"]
        self.assertEqual([c.targets for c in copies], [[c2.ref, c2.ref], [c3.ref, c3.ref]])
        self.assertIs(game.state.stack[0], original)

        self.assertIsNone(self.resolve(game))
        self.assertEqual(game.engine._numeric_stat(c1.object_id, "power"), 5)  # 2+3
        self.assertEqual(game.engine._numeric_stat(c2.object_id, "power"), 6)  # 3+3
        self.assertEqual(game.engine._numeric_stat(c3.object_id, "power"), 5)  # 2+3
        self._assert_state_hash_stable(game)

    def test_negative_multi_target_untargeted_non_permanent_and_nonhand_entries(self) -> None:
        game = self.session(90280004)
        c1 = self.add(game.engine, "Grizzly Bears", seat="A", ref="neg-c1")
        c2 = self.add(game.engine, "Hill Giant", seat="B", ref="neg-c2")
        gy_card = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="gy-card")
        dual_pump = self.add(game.engine, "Martial Glory", seat="A", zone="hand", ref="neg-dual")
        ooze = self.add(game.engine, "Scavenging Ooze", seat="A", ref="neg-ooze")
        bolt = self.add(game.engine, "Lightning Bolt", seat="A", zone="hand", ref="neg-bolt")
        entry_src = self.add(game.engine, "Grizzly Bears", seat="A", ref="neg-src")
        scenario.prepare_checkpoint(self, game, actor="A", active="A", mana={"R": 2, "W": 1, "G": 1})

        # 1. Two DISTINCT targets -> rejected
        self.cast_for(game, "A", dual_pump, [c1.ref, c2.ref])
        multi_item = self._find_stack_item(game, {"spell"}, "Martial Glory")
        self.assertFalse(owner.eligible_stack_item(game.engine, multi_item))
        res_multi = owner.resolve_copy_single_target_all_others(
            game.engine, owner.effect_spec(), actor="A", target_item=multi_item,
        )
        self.assertTrue(res_multi.no_eligible)
        self.assertEqual(res_multi.copied_refs, ())

        # 2. Untargeted stack item -> rejected
        untargeted = StackItem(stack_id="stack:S901", ref="S901", kind="triggered_ability", controller="A", label="Untargeted", targets=[])
        game.state.stack.append(untargeted)
        self.assertFalse(owner.eligible_stack_item(game.engine, untargeted))
        res_untargeted = owner.resolve_copy_single_target_all_others(
            game.engine, owner.effect_spec(), actor="A", target_item=untargeted,
        )
        self.assertTrue(res_untargeted.no_eligible)
        self.assertEqual(res_untargeted.copied_refs, ())

        # 3. Non-permanent / non-player target (graveyard card) -> rejected
        self._activate(game, "A", ooze, gy_card.ref)
        gy_ability = self._find_stack_item(game, {"activated_ability"})
        self.assertFalse(owner.eligible_stack_item(game.engine, gy_ability))
        res_gy = owner.resolve_copy_single_target_all_others(
            game.engine, owner.effect_spec(), actor="A", target_item=gy_ability,
        )
        self.assertTrue(res_gy.no_eligible)
        self.assertEqual(res_gy.copied_refs, ())

        # 4. Hand-cast intervening-if: command zone & blinked fail closed with 0 copies
        self.cast_for(game, "A", bolt, [c1.ref])
        single_bolt = self._find_stack_item(game, {"spell"}, "Lightning Bolt")
        self.assertTrue(owner.eligible_stack_item(game.engine, single_bolt))
        before_hash = authoritative_state_hash(game.state)

        cmd_trigger = _make_trigger_item(
            controller="A",
            source_card=entry_src,
            targets=[single_bolt.ref],
            entry_info=_make_receipt(card=entry_src, caster="A", origin="command", origin_owner="A"),
        )
        res_cmd = owner.resolve_copy_single_target_all_others(
            game.engine, owner.effect_spec(), actor="A", target_item=single_bolt, source_item=cmd_trigger,
        )
        self.assertTrue(res_cmd.hand_cast_failed)
        self.assertEqual(res_cmd.copied_refs, ())
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        blink_info = EntryCastInformation(
            source=ContinuousObjectIdentity(entry_src.object_id, entry_src.logical_object_id),
            cast=None,
        ).to_dict()
        blink_trigger = _make_trigger_item(
            controller="A", source_card=entry_src, targets=[single_bolt.ref], entry_info=blink_info,
        )
        res_blink = owner.resolve_copy_single_target_all_others(
            game.engine, owner.effect_spec(), actor="A", target_item=single_bolt, source_item=blink_trigger,
        )
        self.assertTrue(res_blink.hand_cast_failed)
        self.assertEqual(res_blink.copied_refs, ())
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

    def test_hexproof_shroud_and_protection_respect_copy_controller(self) -> None:
        game = self.session(90280005)
        bears_a = self.add(game.engine, "Grizzly Bears", seat="A", ref="hex-bears-a")
        hex_a = self.add(game.engine, "Gladecover Scout", seat="A", ref="hex-own-a")
        hex_b = self.add(game.engine, "Gladecover Scout", seat="B", ref="hex-opp-b")
        shroud_a = self.add(game.engine, "Nimble Mongoose", seat="A", ref="shroud-a")
        prot_red_b = self.add(game.engine, "Silver Knight", seat="B", ref="prot-red-b")
        bolt_b = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="hex-bolt-b")
        scenario.prepare_checkpoint(self, game, actor="B", active="B", mana={"R": 1})

        # Opponent B casts Lightning Bolt targeting A's unprotected bears_a
        self.cast_for(game, "B", bolt_b, [bears_a.ref])
        self.replay(game, load=True)
        original = self._find_stack_item(game, {"spell"}, "Lightning Bolt")

        # Seat A copies B's spell -> A controls the copies!
        plans = owner.enumerate_other_legal_targets(game.engine, original, actor="A")
        self.assertIn(hex_a.ref, plans)          # A's own hexproof IS legal for A's copy
        self.assertNotIn(hex_b.ref, plans)       # B's hexproof is NOT legal for A's copy
        self.assertNotIn(shroud_a.ref, plans)    # Shroud is NOT legal for anyone
        self.assertNotIn(prot_red_b.ref, plans)  # Protection from red excludes Lightning Bolt copy
        self.assertNotIn(bears_a.ref, plans)     # Original sole target excluded
        self.assertEqual(set(plans), {hex_a.ref, *game.engine.active_seats})

        chosen_order = sorted(plans)
        res = owner.resolve_copy_single_target_all_others(
            game.engine, owner.effect_spec(), actor="A", target_item=original, order=chosen_order,
        )
        self.assertEqual(len(res.copied_refs), len(chosen_order))
        self._assert_state_hash_stable(game)

    def test_multiplayer_rollback_privacy_replay_and_copy_prohibited(self) -> None:
        game = self.session(90280006)
        target_b = self.add(game.engine, "Grizzly Bears", seat="B", ref="mp-bears-b")
        ally_c = self.add(game.engine, "Hill Giant", seat="C", ref="mp-giant-c")
        secret_hand_a = self.add(game.engine, "Hill Giant", seat="A", zone="hand", ref="secret-card-a")
        bolt_b = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="mp-bolt-b")
        scenario.prepare_checkpoint(self, game, actor="B", active="B", mana={"R": 1})

        self.cast_for(game, "B", bolt_b, [target_b.ref])
        self.replay(game, load=True)
        original = self._find_stack_item(game, {"spell"}, "Lightning Bolt")
        before_hash = authoritative_state_hash(game.state)

        # Wrong actor fails closed with unchanged state hash
        with self.assertRaises(GameRuleError):
            owner.resolve_copy_single_target_all_others(
                game.engine,
                owner.effect_spec(),
                actor="C",
                target_item=original,
                source_item=SimpleNamespace(controller="A", context={}),
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Missing order (when >= 2 legal targets) fails closed with unchanged state hash
        with self.assertRaises(GameRuleError):
            owner.resolve_copy_single_target_all_others(
                game.engine,
                owner.effect_spec(),
                actor="A",
                target_item=original,
                order=None,
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Invalid permutation fails closed with unchanged state hash
        for bad_order in ([ally_c.ref], [ally_c.ref, ally_c.ref], [ally_c.ref, "nonexistent"]):
            with self.subTest(bad_order=bad_order):
                with self.assertRaises(GameRuleError):
                    owner.resolve_copy_single_target_all_others(
                        game.engine,
                        owner.effect_spec(),
                        actor="A",
                        target_item=original,
                        order=bad_order,
                    )
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Privacy: secret card in A's hand is redacted from B, C, and spectator views
        for principal in ("pilot:B", "pilot:C", "spectator"):
            packet_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            self.assertNotIn(secret_hand_a.ref, packet_text)

        # Materialize sealed copy plans for semantic-choice host
        bundle, _ = owner.materialize_copy_single_target_all_others(
            game.engine,
            owner.effect_spec(),
            actor="A",
            trigger=SimpleNamespace(controller="A", targets=[original.ref], context={}),
        )
        key = f"A:{original.ref}"
        self.assertIn(key, bundle)
        copy_plans = bundle[key]["copy_plans"]
        self.assertIn(ally_c.ref, copy_plans)
        self.assertNotIn(target_b.ref, copy_plans)

        # Valid multiplayer execution & replay
        chosen_order = [*sorted(game.engine.active_seats), ally_c.ref]
        res = owner.resolve_copy_single_target_all_others(
            game.engine,
            owner.effect_spec(),
            actor="A",
            target_item=original,
            order=chosen_order,
        )
        self.assertEqual(len(res.copied_refs), len(chosen_order))
        self.assertEqual(res.controller, "A")
        self.assertIs(game.state.stack[0], original)
        self._assert_state_hash_stable(game)

        # Copy-prohibited mutation check: uncopiable spell yields clean no-op
        original.context["cant_be_copied"] = True
        before_prohibited = authoritative_state_hash(game.state)
        res_prohibited = owner.resolve_copy_single_target_all_others(
            game.engine, owner.effect_spec(), actor="A", target_item=original,
        )
        self.assertTrue(res_prohibited.copy_prohibited)
        self.assertEqual(res_prohibited.copied_refs, ())
        self.assertEqual(authoritative_state_hash(game.state), before_prohibited)


if __name__ == "__main__":
    unittest.main()
