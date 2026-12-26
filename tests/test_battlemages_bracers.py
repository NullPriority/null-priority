"""Strict unit & compiler tests for Battlemage's Bracers (C21 Lorehold Legacies)."""

from __future__ import annotations

import json
from dataclasses import replace
from unittest.mock import patch

import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from attachment_damage_fixture import AttachmentDamageFixture
from quorune.attachments import attach_objects
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.rules import nonmana_activation_copy as rules
from quorune.rules.nonmana_activation_copy_model import ACTIVATION_COPY_CONTEXT, ActivationCopySource
from quorune.semantic_choices import nonmana_activation_copy as choice_owner
from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject
import unittest
from pathlib import Path
from types import SimpleNamespace

from common import registry_without_capability, resolve_pinned_card_db
from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.model import CardInstance, GameState, StackItem
from tests.engine_card_fixture_support import build_card_instance, make_event_log_host
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import thaw_value
from quorune.rules.capabilities import (
    CapabilityRegistry,
)
from quorune.semantic_choices.battlemages_bracers import (
    BATTLEMAGES_BRACERS_CHOICE_HANDLERS,
    BattlemagesBracersEntryChoiceHandler,
    BattlemagesBracersPaymentChoiceHandler,
    BattlemagesBracersRetargetChoiceHandler,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.battlemages_bracers import (
    BATTLEMAGES_BRACERS_CAPABILITY,
    BATTLEMAGES_BRACERS_EVENT,
    BATTLEMAGES_BRACERS_NAME,
    BATTLEMAGES_BRACERS_OP,
    BATTLEMAGES_BRACERS_PAYMENT_OP,
    BATTLEMAGES_BRACERS_RETARGET_OP,
    BATTLEMAGES_BRACERS_STATS_KEY,
    BattlemagesBracersCopyIntent,
    can_trigger_battlemages_bracers,
    execute_battlemages_bracers_intent,
    snapshot_stack_item,
    trigger_controller_for_equipment,
)
from quorune.semantic_runtime.context import SemanticNodeError
from capability_registry_support import registry_appending_fragment
from runtime_assertion_support import make_basic_state as _make_basic_state

BATTLEMAGES_BRACERS_ORACLE_ID = "bd56225e-8c80-4328-9ca0-0fff4969573d"

ROOT = Path(__file__).resolve().parents[1]
FRAGMENT_PATH = ROOT / "tests" / "fixtures" / "cap-fragments" / "battlemages_bracers.json"


def _make_card(
    object_id: str,
    ref: str,
    name: str,
    type_line: str,
    owner: str,
    zone: str,
    *,
    controller: str | None = None,
    attached_to: str | None = None,
    phased_out: bool = False,
) -> CardInstance:
    return build_card_instance(
        object_id, ref, f"00000000-0000-0000-0000-{object_id[:12].ljust(12, '0')}", name, owner,
        controller=controller, zone=zone, attached_to=attached_to, phased_out=phased_out, type_line=type_line,
    )


def _make_state(seats: tuple[str, ...] = ("A", "B", "C", "D")) -> GameState:
    return _make_basic_state(
        "test-battlemages-bracers",
        seats=seats,
        active_player=seats[0],
        seed=20261221,
        turn_sequence=1,
    )


def _make_host(state: GameState) -> SimpleNamespace:
    return make_event_log_host(state, phase=None, step="main1", include_active_seats=True)


def _seed_board(
    *,
    seats: tuple[str, ...] = ("A", "B", "C", "D"),
    equip_controller: str = "A",
    creature_controller: str = "A",
    attached: bool = True,
    creature_type_line: str = "Creature — Human Wizard",
    equip_phased_out: bool = False,
) -> tuple[GameState, SimpleNamespace, CardInstance, CardInstance]:
    state = _make_state(seats)
    creature = _make_card(
        "obj-creature",
        "creature:1",
        "Prodigal Pyromancer",
        creature_type_line,
        creature_controller,
        "battlefield",
    )
    bracers = _make_card(
        "obj-bracers",
        "bracers:1",
        BATTLEMAGES_BRACERS_NAME,
        "Artifact — Equipment",
        equip_controller,
        "battlefield",
        attached_to=creature.object_id if attached else None,
        phased_out=equip_phased_out,
    )
    state.cards[creature.object_id] = creature
    state.cards[bracers.object_id] = bracers
    state.players[creature.controller].zones["battlefield"].append(creature.object_id)
    state.players[bracers.controller].zones["battlefield"].append(bracers.object_id)
    return state, _make_host(state), bracers, creature


def _make_activation(
    stack_id: str,
    *,
    controller: str = "A",
    source_object_id: str = "obj-creature",
    semantic_key: str = "activated:deal_damage",
    targets: list[str] | None = None,
    modes: list[str] | None = None,
    x_value: int | None = None,
    kind: str = "activated_ability",
    context: dict | None = None,
    label: str = "Deal 1 damage",
) -> StackItem:
    return StackItem(
        stack_id=stack_id,
        ref=f"stack:{stack_id}",
        kind=kind,
        controller=controller,
        label=label,
        card_object_id=None,
        source_object_id=source_object_id,
        semantic_key=semantic_key,
        targets=list(targets or []),
        modes=list(modes or []),
        x_value=x_value,
        context=dict(context or {}),
    )


def _registry_with_fragment() -> CapabilityRegistry:
    return registry_appending_fragment(FRAGMENT_PATH, registry_path=ROOT / "quorune" / "rules" / "capability-registry.json")


class BattlemagesBracersTriggerAndRuntimeTests(unittest.TestCase):
    def test_mana_ability_excluded(self) -> None:
        state, host, bracers, creature = _seed_board()
        item = _make_activation("act-mana-1", source_object_id=creature.object_id, label="Add {R}")
        self.assertFalse(
            can_trigger_battlemages_bracers(host, bracers, item, is_mana_ability=True)
        )
        ctx_mana_item = _make_activation(
            "act-mana-2",
            source_object_id=creature.object_id,
            label="Add {C}",
            context={"is_mana_ability": True},
        )
        self.assertFalse(can_trigger_battlemages_bracers(host, bracers, ctx_mana_item))
        # Control check: same equipped creature with nonmana activated ability DOES trigger.
        nonmana = _make_activation("act-nonmana", source_object_id=creature.object_id)
        self.assertTrue(can_trigger_battlemages_bracers(host, bracers, nonmana))

    def test_unequipped_and_non_creature_and_phased_out_excluded(self) -> None:
        # Unequipped
        _s1, h1, b1, c1 = _seed_board(attached=False)
        item1 = _make_activation("act-1", source_object_id=c1.object_id)
        self.assertFalse(can_trigger_battlemages_bracers(h1, b1, item1))

        # Attached to a non-creature artifact
        _s2, h2, b2, c2 = _seed_board(creature_type_line="Artifact")
        item2 = _make_activation("act-2", source_object_id=c2.object_id)
        self.assertFalse(can_trigger_battlemages_bracers(h2, b2, item2))

        # Phased-out equipment
        _s3, h3, b3, c3 = _seed_board(equip_phased_out=True)
        item3 = _make_activation("act-3", source_object_id=c3.object_id)
        self.assertFalse(can_trigger_battlemages_bracers(h3, b3, item3))

        # Activation from a different permanent
        s4, h4, b4, _c4 = _seed_board()
        other = _make_card("obj-other", "other:1", "Goblin", "Creature — Goblin", "A", "battlefield")
        s4.cards[other.object_id] = other
        item4 = _make_activation("act-4", source_object_id=other.object_id)
        self.assertFalse(can_trigger_battlemages_bracers(h4, b4, item4))

        # Equipment sacrificed as cost before trigger check
        _s5, h5, b5, c5 = _seed_board()
        b5.zone = "graveyard"
        item5 = _make_activation("act-5", source_object_id=c5.object_id)
        self.assertFalse(can_trigger_battlemages_bracers(h5, b5, item5))

        # Non-activated ability (spell / triggered ability)
        _s6, h6, b6, c6 = _seed_board()
        trig_item = _make_activation("trig-6", source_object_id=c6.object_id, kind="triggered_ability")
        spell_item = _make_activation("spell-6", source_object_id=c6.object_id, kind="spell")
        self.assertFalse(can_trigger_battlemages_bracers(h6, b6, trig_item))
        self.assertFalse(can_trigger_battlemages_bracers(h6, b6, spell_item))

    def test_decline_pay_one_leaves_mana_and_stack_unchanged(self) -> None:
        state, host, bracers, creature = _seed_board()
        state.players["A"].mana_pool["C"] = 2
        original = _make_activation("act-decline", source_object_id=creature.object_id, targets=["B"])
        state.stack.append(original)
        trigger = _make_activation("trig-bb", source_object_id=bracers.object_id, kind="triggered_ability")

        pay_h = BattlemagesBracersPaymentChoiceHandler()
        prep = pay_h.prepare(
            host,
            trigger,
            {
                "op": BATTLEMAGES_BRACERS_PAYMENT_OP,
                "controller": "$controller",
                "source_ref": bracers.ref,
                "original_snapshot": snapshot_stack_item(original),
                "legal_targets": ["B", "C", "D"],
            },
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_values, (True, False))
        comp = pay_h.complete(host, trigger, prep.continuation_effect, prep.request, {"pay": False})
        self.assertEqual(len(comp.intents), 1)
        self.assertEqual(len(comp.prepend_effects), 0)

        _seat, details = execute_battlemages_bracers_intent(host, comp.intents[0])
        self.assertFalse(details["paid"])
        self.assertFalse(details["copied"])
        self.assertEqual(state.players["A"].mana_pool["C"], 2)
        self.assertEqual(len(state.stack), 1)
        self.assertEqual(state.players["A"].stats[BATTLEMAGES_BRACERS_STATS_KEY][-1]["reason"], "payment_declined")

    def test_unpayable_cost_auto_continues_without_copy(self) -> None:
        state, host, bracers, creature = _seed_board()
        original = _make_activation("act-broke", source_object_id=creature.object_id, targets=["B"])
        state.stack.append(original)
        trigger = _make_activation("trig-bb", source_object_id=bracers.object_id, kind="triggered_ability")

        entry_h = BattlemagesBracersEntryChoiceHandler()
        prep = entry_h.prepare(
            host,
            trigger,
            {
                "op": BATTLEMAGES_BRACERS_OP,
                "controller": "$controller",
                "source_ref": bracers.ref,
                "original_snapshot": snapshot_stack_item(original),
            },
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(prep.auto_continue.reason, "battlemages_bracers_cost_not_payable")
        execute_battlemages_bracers_intent(host, prep.preparation_intents[0])
        self.assertEqual(len(state.stack), 1)

    def test_pay_one_copies_and_retargets_targeted_ability(self) -> None:
        state, host, bracers, creature = _seed_board()
        state.players["A"].mana_pool["R"] = 1
        state.players["A"].mana_pool["C"] = 1
        original = _make_activation(
            "act-bolt",
            source_object_id=creature.object_id,
            targets=["B"],
            modes=["mode_1"],
            x_value=3,
            context={"source_logical_object_id": "obj-creature:1", "announced_x": 3},
        )
        state.stack.append(original)
        trigger = _make_activation("trig-bb", source_object_id=bracers.object_id, kind="triggered_ability")

        pay_h = BattlemagesBracersPaymentChoiceHandler()
        retarget_h = BattlemagesBracersRetargetChoiceHandler()

        prep1 = pay_h.prepare(
            host,
            trigger,
            {
                "op": BATTLEMAGES_BRACERS_PAYMENT_OP,
                "controller": "A",
                "source_ref": bracers.ref,
                "original_snapshot": snapshot_stack_item(original),
                "legal_targets": ["B", "C", "D"],
            },
        )
        comp1 = pay_h.complete(host, trigger, prep1.continuation_effect, prep1.request, {"pay": True})
        self.assertEqual(len(comp1.intents), 0)
        self.assertEqual(comp1.prepend_effects[0]["op"], BATTLEMAGES_BRACERS_RETARGET_OP)

        prep2 = retarget_h.prepare(host, trigger, comp1.prepend_effects[0])
        self.assertIsNotNone(prep2.request)
        comp2 = retarget_h.complete(
            host, trigger, prep2.continuation_effect, prep2.request, {"targets": ["C"]}
        )
        _seat, details = execute_battlemages_bracers_intent(host, comp2.intents[0])
        self.assertTrue(details["paid"])
        self.assertTrue(details["copied"])
        self.assertTrue(details["retargeted"])
        self.assertEqual(details["targets"], ["C"])
        # Generic cost spends C before R deterministically.
        self.assertEqual(state.players["A"].mana_pool["C"], 0)
        self.assertEqual(state.players["A"].mana_pool["R"], 1)
        self.assertEqual(len(state.stack), 2)
        copy = state.stack[-1]
        self.assertEqual(copy.kind, "activated_ability")
        self.assertEqual(copy.controller, "A")
        self.assertEqual(copy.source_object_id, creature.object_id)
        self.assertEqual(copy.semantic_key, "activated:deal_damage")
        self.assertEqual(copy.modes, ["mode_1"])
        self.assertEqual(copy.x_value, 3)
        self.assertEqual(copy.targets, ["C"])
        self.assertEqual(copy.context["copied_from_stack"], original.ref)
        self.assertTrue(copy.context["is_copy"])
        self.assertFalse(copy.context["was_cast"])

    def test_pay_one_retains_original_targets_when_omitted(self) -> None:
        state, host, bracers, creature = _seed_board()
        state.players["A"].mana_pool["W"] = 1
        original = _make_activation("act-keep", source_object_id=creature.object_id, targets=["B"])
        state.stack.append(original)
        trigger = _make_activation("trig-bb", source_object_id=bracers.object_id, kind="triggered_ability")

        retarget_h = BattlemagesBracersRetargetChoiceHandler()
        prep = retarget_h.prepare(
            host,
            trigger,
            {
                "op": BATTLEMAGES_BRACERS_RETARGET_OP,
                "controller": "A",
                "source_ref": bracers.ref,
                "original_snapshot": snapshot_stack_item(original),
                "legal_targets": ["B", "C"],
            },
        )
        comp = retarget_h.complete(host, trigger, prep.continuation_effect, prep.request, {})
        _seat, details = execute_battlemages_bracers_intent(host, comp.intents[0])
        self.assertTrue(details["copied"])
        self.assertFalse(details["retargeted"])
        self.assertEqual(state.stack[-1].targets, ["B"])
        self.assertEqual(state.players["A"].mana_pool["W"], 0)

    def test_untargeted_ability_copies_without_retarget_prompt(self) -> None:
        state, host, bracers, creature = _seed_board()
        state.players["A"].mana_pool["R"] = 1
        original = _make_activation(
            "act-untargeted",
            source_object_id=creature.object_id,
            semantic_key="activated:draw_one",
            label="Draw a card",
            targets=[],
            modes=["mode_2"],
            x_value=2,
        )
        state.stack.append(original)
        trigger = _make_activation("trig-bb", source_object_id=bracers.object_id, kind="triggered_ability")

        pay_h = BattlemagesBracersPaymentChoiceHandler()
        prep = pay_h.prepare(
            host,
            trigger,
            {
                "op": BATTLEMAGES_BRACERS_PAYMENT_OP,
                "controller": "A",
                "source_ref": bracers.ref,
                "original_snapshot": snapshot_stack_item(original),
            },
        )
        self.assertFalse(prep.request.public_context["has_targets"])
        comp = pay_h.complete(host, trigger, prep.continuation_effect, prep.request, {"pay": True})
        self.assertEqual(len(comp.prepend_effects), 0)
        self.assertEqual(len(comp.intents), 1)
        _seat, details = execute_battlemages_bracers_intent(host, comp.intents[0])
        self.assertTrue(details["copied"])
        self.assertEqual(state.stack[-1].targets, [])
        self.assertEqual(state.stack[-1].modes, ["mode_2"])
        self.assertEqual(state.stack[-1].x_value, 2)
        self.assertEqual(state.players["A"].mana_pool["R"], 0)

    def test_rejects_illegal_and_wrong_count_copy_targets(self) -> None:
        state, host, bracers, creature = _seed_board()
        state.players["A"].mana_pool["C"] = 3
        original = _make_activation("act-two", source_object_id=creature.object_id, targets=["B", "C"])
        state.stack.append(original)
        trigger = _make_activation("trig-bb", source_object_id=bracers.object_id, kind="triggered_ability")

        pay_h = BattlemagesBracersPaymentChoiceHandler()
        prep_pay = pay_h.prepare(
            host,
            trigger,
            {
                "op": BATTLEMAGES_BRACERS_PAYMENT_OP,
                "controller": "A",
                "source_ref": bracers.ref,
                "original_snapshot": snapshot_stack_item(original),
                "legal_targets": ["B", "C", "D"],
            },
        )
        with self.assertRaises(SemanticChoiceError):
            pay_h.complete(host, trigger, prep_pay.continuation_effect, prep_pay.request, {"pay": "yes"})

        retarget_h = BattlemagesBracersRetargetChoiceHandler()
        prep = retarget_h.prepare(
            host,
            trigger,
            {
                "op": BATTLEMAGES_BRACERS_RETARGET_OP,
                "controller": "A",
                "source_ref": bracers.ref,
                "original_snapshot": snapshot_stack_item(original),
                "legal_targets": ["B", "C", "D"],
            },
        )
        # Wrong count
        with self.assertRaises(SemanticChoiceError):
            retarget_h.complete(host, trigger, prep.continuation_effect, prep.request, {"targets": ["D"]})
        # Illegal target
        with self.assertRaises(SemanticChoiceError):
            retarget_h.complete(host, trigger, prep.continuation_effect, prep.request, {"targets": ["B", "Z"]})
        # Duplicate target when original targets are distinct
        with self.assertRaises(SemanticChoiceError):
            retarget_h.complete(host, trigger, prep.continuation_effect, prep.request, {"targets": ["D", "D"]})

        # Untargeted ability copy rejects assigned targets in runtime execution
        with self.assertRaises(SemanticNodeError):
            execute_battlemages_bracers_intent(
                host,
                BattlemagesBracersCopyIntent(
                    controller="A",
                    source_ref=bracers.ref,
                    original_stack_ref=original.ref,
                    paid=True,
                    had_targets=False,
                    new_targets=("D",),
                ),
            )

    def test_multiplayer_equipment_controller_controls_copy_and_pays(self) -> None:
        # Seat B controls the equipped creature and activates it; seat A controls Battlemage's Bracers.
        state, host, bracers, creature = _seed_board(equip_controller="A", creature_controller="B")
        state.players["A"].mana_pool["C"] = 1
        state.players["B"].mana_pool["C"] = 4
        original = _make_activation("act-mp", controller="B", source_object_id=creature.object_id, targets=["C"])
        state.stack.append(original)

        self.assertTrue(can_trigger_battlemages_bracers(host, bracers, original))
        self.assertEqual(trigger_controller_for_equipment(host, bracers), "A")

        trigger = _make_activation("trig-bb", controller="A", source_object_id=bracers.object_id, kind="triggered_ability")
        pay_h = BattlemagesBracersPaymentChoiceHandler()
        retarget_h = BattlemagesBracersRetargetChoiceHandler()
        prep1 = pay_h.prepare(
            host,
            trigger,
            {
                "op": BATTLEMAGES_BRACERS_PAYMENT_OP,
                "controller": "$controller",
                "source_ref": bracers.ref,
                "original_snapshot": snapshot_stack_item(original),
                "legal_targets": ["B", "C", "D"],
            },
        )
        comp1 = pay_h.complete(host, trigger, prep1.continuation_effect, prep1.request, {"pay": True})
        prep2 = retarget_h.prepare(host, trigger, comp1.prepend_effects[0])
        comp2 = retarget_h.complete(host, trigger, prep2.continuation_effect, prep2.request, {"targets": ["D"]})
        execute_battlemages_bracers_intent(host, comp2.intents[0])

        copy = state.stack[-1]
        self.assertEqual(copy.controller, "A")
        self.assertEqual(copy.targets, ["D"])
        self.assertEqual(state.players["A"].mana_pool["C"], 0)
        self.assertEqual(state.players["B"].mana_pool["C"], 4)
        self.assertEqual(original.controller, "B")
        self.assertEqual(original.targets, ["C"])

    def test_privacy_events_omit_hidden_zone_data(self) -> None:
        state, host, bracers, creature = _seed_board()
        secret = _make_card("obj-secret", "secret:b1", "Secret Card", "Instant", "B", "hand")
        state.cards[secret.object_id] = secret
        state.players["B"].zones["hand"].append(secret.object_id)
        lib_secret = _make_card("obj-lib", "lib:c1", "Hidden Top", "Sorcery", "C", "library")
        state.cards[lib_secret.object_id] = lib_secret
        state.players["C"].zones["library"].append(lib_secret.object_id)

        state.players["A"].mana_pool["C"] = 1
        original = _make_activation("act-priv", source_object_id=creature.object_id, targets=["B"])
        state.stack.append(original)
        trigger = _make_activation("trig-bb", source_object_id=bracers.object_id, kind="triggered_ability")

        pay_h = BattlemagesBracersPaymentChoiceHandler()
        prep = pay_h.prepare(
            host,
            trigger,
            {
                "op": BATTLEMAGES_BRACERS_PAYMENT_OP,
                "controller": "A",
                "source_ref": bracers.ref,
                "original_snapshot": snapshot_stack_item(original),
                "legal_targets": ["B", "C", "D"],
            },
        )
        public_blob = json.dumps(thaw_value(prep.request.public_context))
        self.assertNotIn("secret:b1", public_blob)
        self.assertNotIn("Hidden Top", public_blob)
        self.assertNotIn("lib:c1", public_blob)

        execute_battlemages_bracers_intent(
            host,
            BattlemagesBracersCopyIntent(
                controller="A",
                source_ref=bracers.ref,
                original_stack_ref=original.ref,
                paid=True,
                had_targets=True,
                new_targets=("C",),
            ),
        )
        ev = state.events[-1]
        self.assertEqual(ev.code, BATTLEMAGES_BRACERS_EVENT)
        ev_blob = json.dumps({"summary": ev.summary, "details": ev.details})
        self.assertNotIn("secret:b1", ev_blob)
        self.assertNotIn("Hidden Top", ev_blob)
        self.assertNotIn("lib:c1", ev_blob)

    def test_deterministic_replay_state_hash(self) -> None:
        hashes: list[str] = []
        for _ in range(2):
            state, host, bracers, creature = _seed_board()
            state.players["A"].mana_pool["C"] = 2
            original = _make_activation(
                "act-replay",
                source_object_id=creature.object_id,
                targets=["B"],
                modes=["mode_1"],
                x_value=2,
            )
            state.stack.append(original)
            execute_battlemages_bracers_intent(
                host,
                BattlemagesBracersCopyIntent(
                    controller="A",
                    source_ref=bracers.ref,
                    original_stack_ref=original.ref,
                    paid=True,
                    had_targets=True,
                    new_targets=("D",),
                ),
            )
            hashes.append(authoritative_state_hash(state))
        self.assertEqual(hashes[0], hashes[1])


class BattlemagesBracersRegistrationAndCompilerTests(unittest.TestCase):
    def test_battlemages_bracers_registry_and_wire_spec_registration(self) -> None:
        registry = SemanticChoiceRegistry(())
        for handler in BATTLEMAGES_BRACERS_CHOICE_HANDLERS:
            registry.register(handler)

        handlers = load_p2_wire_spec_handlers()
        all_faces = {fn for h in handlers for fn in h.face_names}
        self.assertNotIn(BATTLEMAGES_BRACERS_NAME, all_faces)
        # Historical choices remain decodable, but only the production trigger owns the printed source.
        self.assertIn(BATTLEMAGES_BRACERS_OP, registry.operations)
        self.assertIn(BATTLEMAGES_BRACERS_PAYMENT_OP, registry.operations)
        self.assertIn(BATTLEMAGES_BRACERS_RETARGET_OP, registry.operations)
        from quorune.compiler.nonmana_activation_copy import nonmana_activation_copy_binding

        binding = nonmana_activation_copy_binding(
            "Whenever an ability of equipped creature is activated, if it isn't a mana ability, "
            "you may pay {1}. If you do, copy that ability. You may choose new targets for the copy."
        )
        self.assertIsNotNone(binding)

    def test_battlemages_bracers_capability_fragment_schema(self) -> None:
        self.assertTrue(FRAGMENT_PATH.exists())
        frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
        caps = {entry["id"]: entry for entry in frag["capabilities"]}
        self.assertIn(BATTLEMAGES_BRACERS_CAPABILITY, caps)

        rule_index = json.loads((ROOT / "rules" / "rule-index.json").read_text(encoding="utf-8"))
        valid_rules = {str(r["rule_id"]) for r in rule_index["rules"]}
        for entry in caps.values():
            for rule_id in entry["official_rules"]:
                self.assertIn(rule_id, valid_rules)

    def test_compiler_fails_closed_without_fragment_capability(self) -> None:
        db_path = resolve_pinned_card_db()
        if not db_path.exists():
            self.skipTest(f"Pinned card DB not present at {db_path}")
        db = CardDatabase(db_path)
        card = db.lookup(BATTLEMAGES_BRACERS_NAME, fuzzy=False)
        self.assertIsNotNone(card)
        self.assertEqual(card.oracle_id, BATTLEMAGES_BRACERS_ORACLE_ID)

        base_reg = registry_without_capability(BATTLEMAGES_BRACERS_CAPABILITY)
        ir = compile_oracle_card(
            card, capability_registry=base_reg, capability_profile="commander_review"
        )
        self.assertNotEqual(ir.status, "exact")
        self.assertTrue(ir.material_residuals)
        self.assertTrue(
            any(
                BATTLEMAGES_BRACERS_CAPABILITY in blocker
                for r in ir.material_residuals
                for blocker in (r.blockers or ())
            ),
            ir.material_residuals,
        )
        # Sibling static haste (node 0) and Equip {2} (node 2) stay exact.
        nodes = ir.faces[0].nodes
        self.assertEqual(len(nodes), 3)
        self.assertTrue(nodes[0].exact)
        self.assertTrue(nodes[2].exact)

    def test_compiler_exact_with_fragment_capability(self) -> None:
        db_path = resolve_pinned_card_db()
        if not db_path.exists():
            self.skipTest(f"Pinned card DB not present at {db_path}")
        db = CardDatabase(db_path)
        card = db.lookup(BATTLEMAGES_BRACERS_NAME, fuzzy=False)
        self.assertIsNotNone(card)

        reg = _registry_with_fragment()
        ir = compile_oracle_card(
            card, capability_registry=reg, capability_profile="commander_review"
        )
        self.assertEqual(ir.status, "exact", ir.material_residuals)
        self.assertEqual(ir.material_residuals, ())
        nodes = ir.faces[0].nodes
        self.assertEqual(len(nodes), 3)
        self.assertTrue(all(n.exact for n in nodes), nodes)
        self.assertIn(BATTLEMAGES_BRACERS_CAPABILITY, nodes[1].capability_dependencies)
        self.assertEqual(nodes[1].kind, "triggered_ability")
        self.assertEqual(nodes[1].event, "ability.nonmana.activated")
        self.assertEqual(nodes[1].template_id, rules.PAID_EQUIPPED_TEMPLATE)
        self.assertEqual(nodes[1].event_condition, rules.attached_activation_condition())
        self.assertEqual(tuple(nodes[1].effects), (rules.paid_equipped_copy_payment(),))
        self.assertTrue(set(rules.PAID_EQUIPPED_DEPENDENCIES) <= set(nodes[1].capability_dependencies))


class PaidEquippedActivationCopyTests(AttachmentDamageFixture, unittest.TestCase):
    """Exercise the printed card through paid actions and the ordinary retained ability path."""

    @classmethod
    def setUpClass(cls):
        from fixture_db_support import attach_fixture_db_deck

        attach_fixture_db_deck(
            cls, resolve_pinned_card_db(), "Equipped activation copy",
            commander="Isamaru, Hound of Konda", land="Plains", land_count=30,
        )

    tearDownClass = native_fixture.native_database_teardown(temporary_attribute=None)

    def _begin(self, seed, *, hand=False):
        game = self.session(seed)
        gear = self.add(game.engine, BATTLEMAGES_BRACERS_NAME, zone="hand" if hand else "battlefield",
                        ref="observer-gear")
        self.assertEqual(BATTLEMAGES_BRACERS_ORACLE_ID, gear.oracle_id)
        self.assert_closed(game, gear)
        self.add(game.engine, "Counterspell", seat="C", zone="hand", ref="private-counter")
        return game, gear

    def _attach(self, game, gear, source):
        attach_objects(game.state.cards, gear, source, source_timestamp=gear.zone_timestamp)

    def _choose(self, game, seat, **fields):
        return scenario.accepted_action(self, game.act, "pilot:" + seat, {"action_id": "choose", **fields})

    def _offers(self, game, seat, source):
        self.priority(game, seat)
        actions = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        return [row for row in actions if row["id"].startswith("activate:" + source.ref + ":")]

    def _activate(self, game, seat, source, *, modal=False, **options):
        offers = [row for row in self._offers(game, seat, source)
                  if not modal or (row.get("target_schema") or {}).get("legal_modes")]
        self.assertTrue(offers, source.printed_name)
        command = {"action_id": offers[0]["id"], "pay": "auto", **options}
        reject(self, game, "pilot:D", command)
        scenario.accepted_action(self, game.act, "pilot:" + seat, command)

    def _issued(self, game, gear, source):
        original, trigger = game.state.stack
        self.assertEqual(("activated_ability", source.object_id), (original.kind, original.source_object_id))
        self.assertEqual(("triggered_ability", gear.object_id, "A"),
                         (trigger.kind, trigger.source_object_id, trigger.controller))
        self.assertEqual(BATTLEMAGES_BRACERS_ORACLE_ID + ":trigger:front:n2", trigger.semantic_key)
        self.assertEqual(rules.equipped_copy_scope(trigger.semantic_key, original),
                         thaw_value(trigger.context[rules.PAID_EQUIPPED_SCOPE]))
        saved = ActivationCopySource.from_dict(trigger.context[ACTIVATION_COPY_CONTEXT])
        self.assertFalse(saved.departed)
        self.assertEqual(original.stack_id, saved.logical_object_id)
        scope = trigger.context[rules.PAID_EQUIPPED_SCOPE]
        quote = rules.paid_equipped_copy_payment(actor=trigger.controller, target=original.ref,
                                                 source=saved.to_dict(), scope=scope)
        rules.validate_equipped_copy_payment(quote, actor=trigger.controller, target=original.ref,
                                             source=saved.to_dict(), scope=scope)
        for field in ("program", "event_id", "source"):
            changed = {**quote, rules.PAID_EQUIPPED_SCOPE: {**scope, field: "stale"}}
            with self.assertRaises(ValueError):
                rules.validate_equipped_copy_payment(changed, actor=trigger.controller, target=original.ref,
                                                     source=saved.to_dict(), scope=scope)
        retained = saved.item()
        self.assertEqual((original.ref, original.x_value, original.targets, original.modes, original.controller),
                         (retained.ref, retained.x_value, retained.targets, retained.modes, retained.controller))
        return original, trigger

    def _payment(self, game):
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(["pilot:A"], game.pending_principals())
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual((rules.OPERATION, "mana", True), (ctx["operation"], ctx["payment_kind"], ctx["payable"]))
        for viewer in ("pilot:B", "pilot:D", "spectator"):
            packet = game.packet(viewer, full=True)
            self.assertIsNone(packet.get("decision"))
            self.assertNotIn("private-counter", json.dumps(packet))
        command = {"action_id": "choose", "pay": True}
        reject(self, game, "pilot:B", command)
        for bad in ({"pay": 1}, {"cost": {"GENERIC": 0}}, {"player": "B"},
                    {"payment": {"C": 2}}, {"targets": ["D"]}):
            reject(self, game, "pilot:A", {**command, **bad})
        game = self.replay(game, load=True)
        self._choose(game, "A", pay=True)
        reject(self, game, "pilot:A", command)
        self._paid(game, 1)
        return game

    def _paid(self, game, expected):
        receipts = [row for row in game.state.events if row.code == "effect.optional_mana.paid"]
        self.assertEqual(expected, len(receipts))
        for event in receipts:
            self.assertEqual(("A", dict(rules.EQUIPPED_PAYMENT.requirements)), (event.actor, event.details["cost"]))
            self.assertEqual(1, sum(event.details["cost"].values()))

    def _retarget(self, game, original, targets=None):
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        self.assertEqual(["pilot:A"], game.pending_principals())
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        command = {"action_id": "choose"}
        if targets is not None:
            command["targets"] = targets
        reject(self, game, "pilot:B", command)
        for bad in ({"modes": ["mode_2"]}, {"x": 3}, {"targets": ["unissued-object"]}, {"pay": True}):
            reject(self, game, "pilot:A", {**command, **bad})
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        reject(self, game, "pilot:A", command)
        copied = game.state.stack[-1]
        self.assertEqual(("activated_ability", "A", original.ref),
                         (copied.kind, copied.controller, copied.context["copied_from_stack"]))
        self.assertNotEqual(original.stack_id, copied.stack_id)
        self.assertEqual((original.semantic_key, original.source_object_id, original.x_value, original.modes),
                         (copied.semantic_key, copied.source_object_id, copied.x_value, copied.modes))
        self.assertEqual(original.targets if targets is None else targets, copied.targets)
        self._paid(game, 1)
        return game

    def test_registered_haste_equip_and_attack(self):
        game, gear = self._begin(724100, hand=True)
        dealer = self.add(game.engine, "Prodigal Sorcerer")
        bear = self.add(game.engine, "Grizzly Bears")
        opponent = self.add(game.engine, "Grizzly Bears", seat="B", ref="opposing-bear")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        for body in (dealer, bear):
            body.acquired_control_turn_count = game.state.players["A"].turns_begun
        scenario.prepare_checkpoint(self, game, gear, dealer, mana={"C": 6, "R": 1})
        self.assertFalse(self._offers(game, "A", dealer))
        cast = self.action(game, "A", gear)
        command = {"action_id": cast["id"], "pay": "manual", "payment": {"C": 2, "R": 1}}
        reject(self, game, "pilot:A", {**command, "payment": {"C": 3}})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(4, game.state.players["A"].mana_pool["C"])
        equip, = self._offers(game, "A", gear)
        command = {"action_id": equip["id"], "pay": "manual", "payment": {"C": 2}, "targets": [dealer.ref]}
        reject(self, game, "pilot:A", {**command, "targets": [opponent.ref]})
        reject(self, game, "pilot:A", {**command, "payment": {"C": 1}})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.priority(game, "A")
        reject(self, game, "pilot:A", {**command, "targets": [bear.ref]})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(dealer.object_id, game.state.cards[gear.object_id].attached_to)
        self.assertEqual(2, game.state.players["A"].mana_pool["C"])
        self.assertTrue(self._offers(game, "A", dealer))
        self.assertNotIn("haste", game.engine._combat_keywords(game.state.cards[bear.object_id]))
        self._activate(game, "A", gear, targets=[bear.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(bear.object_id, game.state.cards[gear.object_id].attached_to)
        self.assertFalse(sum(game.state.players["A"].mana_pool.values()))
        self.assertFalse(self._offers(game, "A", dealer))
        self.assertIn("haste", game.engine._combat_keywords(game.state.cards[bear.object_id]))
        self.attack_for(game, "A", [(bear, "B")])
        self.until(game, lambda g: g.state.players["B"].life == 38)
        self.cast_for(game, "B", bounce, [bear.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[bear.object_id].zone)
        self.assertIsNone(game.state.cards[gear.object_id].attached_to)
        self.replay(game, load=True)

    def test_equipped_activation_observer_and_departure(self):
        game, gear = self._begin(724101)
        elf = self.add(game.engine, "Llanowar Elves")
        dealer = self.add(game.engine, "Prodigal Sorcerer")
        elf.acquired_control_turn_count = dealer.acquired_control_turn_count = -1
        self._attach(game, gear, elf)
        scenario.prepare_checkpoint(self, game, gear, elf, dealer)
        self._activate(game, "A", elf)
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        self.assertFalse(game.state.stack)
        self._activate(game, "A", dealer, targets=["B"])
        self.assertEqual(["activated_ability"], [i.kind for i in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(39, game.state.players["B"].life)
        self._paid(game, 0)
        self.replay(game, load=True)
        game, gear = self._begin(724102)
        dealer = self.add(game.engine, "Prodigal Sorcerer")
        dealer.acquired_control_turn_count = -1
        self._attach(game, gear, dealer)
        gear.phased_out = True
        scenario.prepare_checkpoint(self, game, gear, dealer, mana={"C": 1})
        self._activate(game, "A", dealer, targets=["B"])
        self.assertEqual(["activated_ability"], [i.kind for i in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self._paid(game, 0)
        self.replay(game, load=True)
        for index, subject in enumerate(("source", "equipment", "other")):
            with self.subTest(oracle_id=gear.oracle_id, sacrifice=subject):
                self._sacrifice(index, subject)
        for index, subject in enumerate(("blink", "original", "trigger")):
            with self.subTest(oracle_id=gear.oracle_id, response=subject):
                self._respond_to_activation(index, subject)

    def _sacrifice(self, index, subject):
        game, gear = self._begin(724110 + index)
        body = self.add(game.engine, "Atog" if subject == "equipment" else "Carrion Feeder")
        other = self.add(game.engine, "Grizzly Bears")
        self._attach(game, gear, body)
        victim = {"source": body, "equipment": gear, "other": other}[subject]
        scenario.prepare_checkpoint(self, game, gear, body, mana={"C": 1})
        self._activate(game, "A", body, cost_cards=[victim.ref])
        self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
        if subject == "other":
            original, _ = self._issued(game, gear, body)
            game = self._payment(game)
            first, second = game.state.stack
            self.assertEqual((original.ref, original.ref, []),
                             (first.ref, second.context["copied_from_stack"], second.targets))
            self.assertIsNone(self.resolve(game))
            self.assertEqual(2, game.state.cards[body.object_id].counters["+1/+1"])
        else:
            self.assertEqual(["activated_ability"], [i.kind for i in game.state.stack])
            self.assertIsNone(self.resolve(game))
            self.assertEqual(1, game.state.players["A"].mana_pool["C"])
            self._paid(game, 0)
        self.replay(game, load=True)

    def _respond_to_activation(self, index, subject):
        game, gear = self._begin(724120 + index)
        body = self.add(game.engine, "Prodigal Sorcerer")
        self._attach(game, gear, body)
        blink = subject == "blink"
        reply = self.add(game.engine, "Cloudshift" if blink else "Stifle",
                         seat="A" if blink else "B", zone="hand")
        if not blink:
            game.state.players["B"].mana_pool["U"] = 1
        scenario.prepare_checkpoint(self, game, gear, body, reply, mana={"C": 1, "W": int(blink)})
        self._activate(game, "A", body, targets=["B"])
        original, trigger = self._issued(game, gear, body)
        old = body.logical_object_id
        if blink:
            self.cast_for(game, "A", reply, [body.ref])
        else:
            self.cast_for(game, "B", reply, [original.ref if subject == "original" else trigger.ref])
        self.resolve_top(game)
        if subject == "trigger":
            self.assertEqual([original.ref], [i.ref for i in game.state.stack])
            self.assertEqual(1, game.state.players["A"].mana_pool["C"])
            self._paid(game, 0)
        else:
            if blink:
                self.assertNotEqual(old, game.state.cards[body.object_id].logical_object_id)
                self.assertIsNone(game.state.cards[gear.object_id].attached_to)
            else:
                retained, = game.state.stack
                snapshot = ActivationCopySource.from_dict(retained.context[ACTIVATION_COPY_CONTEXT])
                self.assertEqual((trigger.ref, True, original.stack_id), (retained.ref, snapshot.departed,
                                                                        snapshot.logical_object_id))
            game = self._retarget(self._payment(game), original, ["D"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40 if subject == "original" else 39, game.state.players["B"].life)
        self.assertEqual(40 if subject == "trigger" else 39, game.state.players["D"].life)
        self.replay(game, load=True)

    def test_optional_one_mana_payment_and_rollback(self):
        self._float_selected_mana()
        observed = set()
        for index, method in enumerate(("decline", "short", "pool", "land")):
            with self.subTest(oracle_id=BATTLEMAGES_BRACERS_ORACLE_ID, payment=method):
                game, gear = self._begin(724130 + index)
                body = self.add(game.engine, "Prodigal Sorcerer")
                self._attach(game, gear, body)
                land = self.add(game.engine, "Island") if method == "land" else None
                before = 2 if method in ("decline", "pool") else 0
                scenario.prepare_checkpoint(self, game, body, gear, mana={"C": before})
                self._activate(game, "A", body, targets=["B"])
                original, _ = self._issued(game, gear, body)
                if method == "short":
                    self.assertIsNone(self.resolve(game))
                    reject(self, game, "pilot:A", {"action_id": "choose", "pay": True})
                elif method == "decline":
                    self.assertEqual("semantic.choice", self.resolve(game).kind)
                    game = self.replay(game, load=True)
                    self._choose(game, "A", pay=False)
                    self.assertEqual([original.ref], [row.ref for row in game.state.stack])
                    reject(self, game, "pilot:A", {"action_id": "choose", "pay": True})
                else:
                    game = self._payment(game)
                    if land:
                        self.assertTrue(game.state.cards[land.object_id].tapped)
                    game = self._retarget(game, original)
                self.assertIsNone(self.resolve(game))
                paid = method in ("pool", "land")
                self._paid(game, int(paid))
                self.assertEqual(39 - int(paid), game.state.players["B"].life)
                self.assertEqual(before - int(method == "pool"), sum(game.state.players["A"].mana_pool.values()))
                self.replay(game, load=True)
                observed.add((gear.oracle_id, method))
        self.assertEqual({(BATTLEMAGES_BRACERS_ORACLE_ID, m) for m in ("decline", "short", "pool", "land")},
                         observed)

    def _float_selected_mana(self):
        game, gear = self._begin(724134)
        body = self.add(game.engine, "Prodigal Sorcerer")
        chosen = self.add(game.engine, "Llanowar Elves")
        chosen.acquired_control_turn_count = -1
        other = self.add(game.engine, "Island")
        self._attach(game, gear, body)
        scenario.prepare_checkpoint(self, game, gear, body, chosen)
        self._activate(game, "A", chosen)
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        self.assertFalse(game.state.stack)
        self._activate(game, "A", body, targets=["B"])
        original, _ = self._issued(game, gear, body)
        game = self._retarget(self._payment(game), original, ["C"])
        self.assertFalse(sum(game.state.players["A"].mana_pool.values()))
        self.assertTrue(game.state.cards[chosen.object_id].tapped)
        self.assertFalse(game.state.cards[other.object_id].tapped)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([39, 39], [game.state.players[seat].life for seat in "BC"])
        self.replay(game, load=True)

    def test_copy_keeps_x_modes_targets_and_replay(self):
        for index, count in enumerate((0, 1, 2)):
            with self.subTest(oracle_id=BATTLEMAGES_BRACERS_ORACLE_ID, changed=count):
                self._candelabra(724140 + index, count)
        self._lost_target()
        game, gear = self._begin(724143)
        jitte = self.add(game.engine, "Lost Jitte")
        jitte.counters["charge"] = 1
        self._attach(game, self.add(game.engine, "Ensoul Artifact"), jitte)
        self._attach(game, gear, jitte)
        disenchant = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update(C=1, W=1)
        land = self.add(game.engine, "Forest", seat="C", ref="modal-original")
        other = self.add(game.engine, "Forest", seat="D", ref="modal-copy")
        land.tapped = other.tapped = True
        scenario.prepare_checkpoint(self, game, gear, jitte, mana={"C": 1})
        self._activate(game, "A", jitte, modal=True, modes=["mode_1"], targets=[land.ref])
        original, _ = self._issued(game, gear, jitte)
        self.assertEqual(["mode_1"], original.modes)
        self.cast_for(game, "B", disenchant, [gear.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[gear.object_id].zone)
        game = self._retarget(self._payment(game), original, [other.ref])
        self.resolve_top(game)
        self.assertEqual([original.ref], [row.ref for row in game.state.stack])
        self.assertTrue(game.state.cards[land.object_id].tapped)
        self.assertFalse(game.state.cards[other.object_id].tapped)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, game.state.cards[jitte.object_id].counters.get("charge", 0))
        self.assertFalse(any(game.state.cards[c.object_id].tapped for c in (land, other)))
        self.replay(game, load=True)

    def _lost_target(self):
        game, gear = self._begin(724146)
        source = self.add(game.engine, "Arashi, the Sky Asunder")
        self._attach(game, gear, source)
        flyer = self.add(game.engine, "Vampire Nighthawk", seat="B")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update(U=1)
        scenario.prepare_checkpoint(self, game, gear, source, mana={"G": 1, "C": 2})
        self._activate(game, "A", source, x=1, targets=[flyer.ref], reserve={"C": 1})
        original, _ = self._issued(game, gear, source)
        self.cast_for(game, "B", bounce, [flyer.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[flyer.object_id].zone)
        game = self._payment(game)
        if game.state.pending_decision.kind == "semantic.choice":
            game = self._retarget(game, original)
        live, copied = game.state.stack
        self.assertEqual((original.ref, original.ref), (live.ref, copied.context["copied_from_stack"]))
        self.assertEqual([flyer.ref], copied.targets)
        self.assertEqual(original.context["target_snapshots"], copied.context["target_snapshots"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[flyer.object_id].zone)
        self.replay(game, load=True)

    def _candelabra(self, seed, count):
        game, gear = self._begin(seed)
        source = self.add(game.engine, "Candelabra of Tawnos", seat="B")
        source.acquired_control_turn_count = -1
        self._attach(game, self.add(game.engine, "Ensoul Artifact", seat="B"), source)
        self._attach(game, gear, source)
        scholar = self.add(game.engine, "Archmage Emeritus")
        lands = [self.add(game.engine, "Forest", seat=seat, ref=f"land-{i}") for i, seat in enumerate("BBAA")]
        for card in lands:
            card.tapped = True
        game.state.players["B"].mana_pool["C"] = 3
        scenario.prepare_checkpoint(self, game, gear, source, scholar, mana={"C": 1})
        hand = list(game.state.players["A"].zones["hand"])
        targets = [c.ref for c in lands[:2]]
        self._activate(game, "B", source, x=2, targets=targets)
        original, trigger = self._issued(game, gear, source)
        self.assertEqual(("B", 2, "A"), (original.controller, original.x_value, trigger.controller))
        game = self._payment(game)
        reject(self, game, "pilot:A", {"action_id": "choose", "targets": targets[:1]})
        copied = [lands[2 + i].ref if i < count else targets[i] for i in range(2)]
        game = self._retarget(game, original, copied if count else None)
        self.assertEqual([("activated_ability", "B"), ("activated_ability", "A")],
                         [(i.kind, i.controller) for i in game.state.stack])
        self.assertEqual(1, game.state.players["B"].mana_pool["C"])
        self.assertFalse(sum(game.state.players["A"].mana_pool.values()))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([False, False, count == 0, count < 2],
                         [game.state.cards[c.object_id].tapped for c in lands])
        self.assertEqual(hand, game.state.players["A"].zones["hand"])
        self._paid(game, 1)
        self.replay(game, load=True)

    def test_equipment_controller_pays_and_owns_copy(self):
        self._candelabra(724144, 2)
        game, gear = self._begin(724145)
        body = self.add(game.engine, "Prodigal Sorcerer", seat="B")
        self._attach(game, gear, body)
        game.state.players["B"].mana_pool["C"] = 2
        scenario.prepare_checkpoint(self, game, gear, body)
        self._activate(game, "B", body, targets=["C"])
        self._issued(game, gear, body)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(39, game.state.players["C"].life)
        self.assertEqual(2, game.state.players["B"].mana_pool["C"])
        self._paid(game, 0)
        self.replay(game, load=True)

    def test_price_source_withdrawal_and_observed_omission(self):
        record = self.db.lookup(BATTLEMAGES_BRACERS_NAME, fuzzy=False)
        self.assertEqual((BATTLEMAGES_BRACERS_ORACLE_ID, "{2}{R}", "Artifact — Equipment"),
                         (record.oracle_id, record.mana_cost, record.type_line))
        self.assertEqual(5, len(self.db.rulings(record)))
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        first, paid, last = ir.faces[0].nodes
        self.assertEqual(("continuous-attached-fixed-characteristics-v1", rules.PAID_EQUIPPED_TEMPLATE,
                          "printed-keyword-list-v1"), (first.template_id, paid.template_id, last.template_id))
        self.assertEqual(record.oracle_text.splitlines(), [record.oracle_text[node.span.start:node.span.end]
                                                          for node in ir.faces[0].nodes])
        game, gear = self._begin(724150)
        program, = [p for p in game.engine.semantics.programs_for_oracle(gear.oracle_id)
                    if p.event == "ability.nonmana.activated"]
        self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        self.assertTrue(self._strict(program))
        self.assertEqual(rules.attached_activation_condition(), program.event_condition)
        self.assertEqual([rules.paid_equipped_copy_payment()], list(program.effects))
        self._reject_scope_changes(program)
        for original, modified in (("equipped creature", "a creature"), ("isn't", "is"),
                                   ("pay {1}", "pay {2}"), ("you may pay", "you pay"),
                                   ("that ability.", "that ability twice.")):
            with self.subTest(change=modified):
                altered = replace(record, oracle_text=record.oracle_text.replace(original, modified))
                self.assertNotEqual(record.oracle_text, altered.oracle_text)
                candidate = compile_oracle_card(altered, **options)
                self.assertNotIn(rules.PAID_EQUIPPED_TEMPLATE, [n.template_id for n in candidate.faces[0].nodes])
        with patch("quorune.compiler.nonmana_activation_copy.nonmana_activation_copy_binding", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)
        self._withdraw(record, program)
        for omit in (True, False):
            with self.subTest(oracle_id=record.oracle_id, omit_paid_copy=omit):
                self._check_commit_omission(omit)

    def _strict(self, program):
        return bind_semantic_program_runtime(program, capability_registry=self.registry, profile="commander_review")["strict"]

    def _reject_scope_changes(self, program):
        payment, = program.effects
        cost = payment["cost"]
        copy, = payment["effects"]
        altered = [
            rules.nonmana_activation_copy_payment(), rules.attached_activation_copy_effect(),
            {**payment, "schema_version": 1}, {**payment, "player": "$context.player"},
            {**payment, "payment": rules.PAYMENT.to_dict()}, {**payment, "cost": {"GENERIC": 1}},
            {**payment, "effects": [copy, copy]}, {**payment, "effects": [{**copy, "stack": "$source.ref"}]},
            {**payment, "effects": [{**copy, ACTIVATION_COPY_CONTEXT: "$context.unrelated"}]},
            {**payment, rules.PAID_EQUIPPED_SCOPE: True}, {**payment, "reflexive_program": {}},
        ]
        altered.extend({**payment, "cost": {**cost, "GENERIC": price}} for price in (True, 1.0, 0, 2))
        for index, effect in enumerate(altered):
            with self.subTest(payload=index):
                self.assertFalse(self._strict(replace(program, effects=[effect])))
        for field, value in (
            ("event", "spell.cast"), ("active_zone", "graveyard"), ("target_schema", {"count": 1}),
            ("event_condition", rules.nonmana_activation_condition()),
            ("event_condition", {**rules.attached_activation_condition(), "value": 1}),
            ("provenance", {**program.provenance, "template_id": "foreign"}),
            ("coverage", [x for x in program.coverage if x != rules.ATTACHED_ACTIVATION_COPY_MECHANIC]),
        ):
            with self.subTest(field=field):
                self.assertFalse(self._strict(replace(program, **{field: value})))

    def _withdraw(self, record, program):
        from copy import deepcopy

        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.capabilities import read_capability_registry_document
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        document = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        discovered = set(discover_tests(ROOT).values())
        required = {*rules.PAID_EQUIPPED_DEPENDENCIES, "trigger.event.normalized_public_action",
                    "trigger.effect.fixed_event", "trigger.placement.apnap"}
        self.assertLessEqual({BATTLEMAGES_BRACERS_CAPABILITY, "stack.copy.attached_nonmana_activation",
                              "effect.choice.optional_fixed_mana_payment", "stack.copy.fixed_qualified_target",
                              "target.revalidate_resolution"}, required)
        self.assertLessEqual(required, set(program.capability_dependencies))
        completed = set()
        for cap in sorted(required):
            with self.subTest(capability=cap):
                # Keep shared aggregate membership intact. Block only this supplier.
                altered = deepcopy(document)
                row, = [entry for entry in altered["capabilities"] if entry["id"] == cap]
                self.assertEqual("trusted", row["status"])
                row.update(status="blocked", blockers=["Withheld equipped activation copy supplier"])
                registry = build_verified_capability_registry(
                    altered, declaration_source=declarations, discovered_test_ids=discovered,
                )
                ir = compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)
                self.assertFalse(ir.faces[0].nodes[1].exact)
                blockers = {b for residual in ir.material_residuals for b in residual.blockers}
                self.assertIn(f"capability:status:{cap}:blocked", blockers)
                self.assertFalse(any("unverified" in blocker for blocker in blockers))
                remaining = [d for d in program.capability_dependencies if d != cap]
                broken = replace(program, capability_dependencies=remaining,
                                 capability_closure=self.registry.closure(remaining, profile="commander_review").to_dict())
                self.assertFalse(self._strict(broken))
                completed.add(cap)
        self.assertEqual(required, completed)
        self.assertTrue(self._strict(program))

    def _check_commit_omission(self, omit):
        game, gear = self._begin(724151)
        source = self.add(game.engine, "Prodigal Sorcerer")
        self._attach(game, gear, source)
        scenario.prepare_checkpoint(self, game, gear, source, mana={"C": 1})
        self._activate(game, "A", source, targets=["B"])
        original, _ = self._issued(game, gear, source)
        complete = choice_owner.complete_nonmana_activation_copy_payment

        committed = []

        def remove_copy(continuation, response, query):
            result = complete(continuation, response, query)
            self.assertEqual(1, len(result.intents))
            instruction, = result.prepend_effects
            self.assertEqual(("copy_stack_item", original.ref), (instruction["op"], instruction["stack"]))
            committed.append(instruction["stack"])
            return replace(result, prepend_effects=())

        if omit:
            with patch.object(choice_owner, "complete_nonmana_activation_copy_payment", side_effect=remove_copy):
                game = self._payment(game)
                self.assertEqual([original.ref], committed)
            self.assertEqual([original.ref], [row.ref for row in game.state.stack])
        else:
            game = self._retarget(self._payment(game), original)
        self.assertFalse(sum(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(39 if omit else 38, game.state.players["B"].life)
        self._paid(game, 1)
        if not omit:
            self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
