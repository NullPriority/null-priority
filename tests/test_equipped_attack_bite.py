"""Focused tests for neutral equipped-creature attack power bite triggers (Wave 3 Slice 2)."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import packet_without_decision_capability, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.attack_transition_model import (
    AttackRecipient,
    AttackRecipientKind,
    AttackTransitionAssignment,
    AttackTransitionEvent,
    AttackTransitionParticipant,
    _transition_id,
    _transition_payload,
)
from quorune.attachment_references import (
    AttachmentObjectIdentity,
    AttachmentReferenceKind,
    SourceAttachmentSnapshot,
)
from quorune.carddb import CardDatabase
from quorune.compiler.equipped_attack_bite_templates import (
    equipped_attack_bite_body,
    equipped_attack_bite_result,
    equipped_attack_bite_template,
)
from quorune.continuous_effect_model import ContinuousOperation, Layer
from quorune.continuous_effect_state import (
    ResolutionEffectSource,
    create_resolution_continuous_effect,
)
from quorune.creature_power_damage import resolve_creature_power_damage
from quorune.creature_power_damage_model import OCCURRENCE_POWER_DAMAGE_CONTEXT
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules import equipped_attack_bite as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.stack_damage_sources import (
    bound_stack_damage_source,
    pin_creature_power_damage_departures,
)
from quorune.semantics import SemanticProgram
from quorune.trigger_processing import (
    begin_pending_trigger_target_selection,
    place_trigger_items,
)
from quorune.zone_transitions import ZoneTransitionOwner

ACTIVE_DB = resolve_pinned_card_db()
TARGET_ORACLE_ID = "a2a39123-8b70-4678-8675-ba79f37a5db8"
EXACT_TRIGGER_LINE = (
    "Whenever equipped creature attacks, "
    "it deals damage equal to its power to target creature defending player controls."
)
EXACT_BODY = (
    "it deals damage equal to its power to target creature defending player controls."
)


def _make_program(registry=None, **overrides) -> SemanticProgram:
    if registry is None:
        registry = load_default_capability_registry()
    deps = list(overrides.pop("capability_dependencies", owner.DEPENDENCIES))
    closure = overrides.pop(
        "capability_closure",
        registry.closure(deps, profile="traditional").to_dict(),
    )
    defaults = {
        "key": "test:equipped-attack-bite",
        "oracle_id": "test-oracle-id",
        "ability_id": "front:n1",
        "version": 1,
        "label": "Equipped attack bite",
        "active_zone": "battlefield",
        "event": "creature.attacks",
        "event_condition": dict(owner.EQUIPPED_ATTACK_CONDITION),
        "effects": [owner.equipped_attack_bite_effect()],
        "handlers": [],
        "target_schema": owner.equipped_attack_bite_target_schema(),
        "cost_schema": None,
        "trigger_limit": None,
        "destination": None,
        "trust_level": "trusted",
        "requires_arbiter": False,
        "capability_dependencies": deps,
        "capability_closure": closure,
        "coverage": [CURRENT_ABILITY_FRAGMENT_COVERAGE, *owner.CORE_MECHANICS],
        "tests": ["tests.test_equipped_attack_bite"],
        "provenance": {
            "template_id": owner.TEMPLATE,
            "source_oracle_hash": "0" * 64,
            "source_rulings_hash": "1" * 64,
            "authored_by": "test-suite",
            "review_status": "reviewed",
        },
    }
    defaults.update(overrides)
    return SemanticProgram(**defaults)


def _make_attack_transition(
    engine,
    *,
    attacker,
    defender_ref: str,
    defending_player: str,
    kind: AttackRecipientKind = AttackRecipientKind.PLAYER,
    defender_logical_id: str | None = None,
) -> AttackTransitionEvent:
    participant = AttackTransitionParticipant(
        object_id=attacker.object_id,
        logical_object_id=attacker.logical_object_id,
        reference=attacker.ref,
        controller=attacker.controller,
        is_creature=True,
    )
    recipient = AttackRecipient(
        kind=kind,
        reference=defender_ref,
        defending_player=defending_player,
        logical_object_id=defender_logical_id,
    )
    assignment = AttackTransitionAssignment(
        attacker_object_id=attacker.object_id,
        recipient=recipient,
    )
    payload = _transition_payload(
        turn_sequence=engine.state.turn_sequence,
        priority_epoch=engine.state.priority_epoch,
        active_player=attacker.controller,
        participants=(participant,),
        assignments=(assignment,),
    )
    return AttackTransitionEvent(
        transition_id=_transition_id(payload),
        turn_sequence=engine.state.turn_sequence,
        priority_epoch=engine.state.priority_epoch,
        active_player=attacker.controller,
        participants=(participant,),
        assignments=(assignment,),
    )


def _make_attachment_snapshot(equipment, attacker) -> SourceAttachmentSnapshot:
    return SourceAttachmentSnapshot(
        relation=AttachmentReferenceKind.EQUIPPED,
        source=AttachmentObjectIdentity(
            object_id=equipment.object_id,
            logical_object_id=equipment.logical_object_id,
            reference=equipment.ref,
        ),
        attached_object=AttachmentObjectIdentity(
            object_id=attacker.object_id,
            logical_object_id=attacker.logical_object_id,
            reference=attacker.ref,
        ),
    )


def _add_power_modifier(engine, card, *, power: int, toughness: int = 0) -> None:
    create_resolution_continuous_effect(
        engine,
        source=ResolutionEffectSource(f"test:pump:{engine.state.revision}:{power}:{toughness}"),
        targets=(card,),
        layer=Layer.POWER_TOUGHNESS,
        sublayer="7c",
        operations=(ContinuousOperation("modify_power_toughness", (power, toughness)),),
    )


def _build_trigger_item(
    engine,
    program: SemanticProgram,
    *,
    equipment,
    attacker,
    defender_ref: str,
    defending_player: str,
    kind: AttackRecipientKind = AttackRecipientKind.PLAYER,
    defender_logical_id: str | None = None,
    ref: str = "S-eab-1",
) -> StackItem:
    transition = _make_attack_transition(
        engine,
        attacker=attacker,
        defender_ref=defender_ref,
        defending_player=defending_player,
        kind=kind,
        defender_logical_id=defender_logical_id,
    )
    attachment = _make_attachment_snapshot(equipment, attacker)
    event_context = {
        "event": "creature.attacks",
        "event_id": transition.transition_id,
        "card": attacker.ref,
        "defender": defender_ref,
        "defending_player": defending_player,
        "attack_transition": transition.to_dict(),
        "source_attachment_snapshot": attachment.to_dict(),
        "source_attachment_target_ref": attacker.ref,
    }
    captured = owner.capture_equipped_attack_bite_context(
        engine, program, "creature.attacks", event_context,
    )
    stack_context = {
        **event_context,
        **captured,
        "source_logical_object_id": equipment.logical_object_id,
        "trigger_target_selection_pending": True,
    }
    return StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=equipment.controller,
        label=program.label,
        source_object_id=equipment.object_id,
        semantic_key=program.key,
        visibility=list(engine.seats),
        context=stack_context,
    )


class EquippedAttackBiteUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(ACTIVE_DB)
        cls.addClassCleanup(cls.db.close)

    def test_neutrality_of_new_production_modules(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        for rel in (
            "quorune/compiler/equipped_attack_bite_templates.py",
            "quorune/rules/equipped_attack_bite.py",
        ):
            text = (repo_root / rel).read_text(encoding="utf-8")
            self.assertNotIn("Lothl", text)
            self.assertNotIn(TARGET_ORACLE_ID, text)
            self.assertNotIn("p2_wire_", text)
            self.assertNotIn("\r\n", text)

    def test_oracle_text_and_equip_elf_compilation(self) -> None:
        try:
            rec = self.db.by_oracle_id(TARGET_ORACLE_ID)
        except KeyError:
            self.skipTest("Target card not present in active card database")
        if rec is None:
            self.skipTest("Target card not present in active card database")
        self.assertEqual(
            rec.oracle_text,
            (
                "Whenever equipped creature attacks, it deals damage equal to its power "
                "to target creature defending player controls.\n"
                "Equip Elf {2}\n"
                "Equip {5}"
            ),
        )
        compiled = compile_oracle_card(rec, capability_registry=self.registry)
        data = compiled.to_dict()
        # Triggered ability, Equip Elf {2}, and Equip {5} all compile exact with zero residuals.
        self.assertEqual(data["status"], "exact")
        self.assertEqual(data["material_residual_count"], 0)
        residuals = data["faces"][0]["residuals"]
        self.assertEqual(residuals, [])
        trigger_node = data["faces"][0]["nodes"][0]
        self.assertEqual(trigger_node["text"], EXACT_TRIGGER_LINE)
        self.assertTrue(trigger_node["exact"])
        self.assertEqual(trigger_node["effects"], [owner.equipped_attack_bite_effect()])
        self.assertEqual(trigger_node["target_schema"], owner.equipped_attack_bite_target_schema())
        # And our neutral compiler helper matches the exact trigger line directly.
        matched = equipped_attack_bite_template(trigger_node["text"])
        self.assertIsNotNone(matched)
        template_id, effects, target_schema, mechanics = matched
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertEqual(effects, (owner.equipped_attack_bite_effect(),))
        self.assertEqual(target_schema, owner.equipped_attack_bite_target_schema())
        self.assertEqual(mechanics, owner.CORE_MECHANICS)

    def test_template_matching_and_negative_nearby_wordings(self) -> None:
        compiled = equipped_attack_bite_template(EXACT_TRIGGER_LINE)
        self.assertIsNotNone(compiled)
        self.assertEqual(compiled[0], owner.TEMPLATE)
        self.assertEqual(compiled[1], (owner.equipped_attack_bite_effect(),))
        self.assertEqual(compiled[2], owner.equipped_attack_bite_target_schema())
        self.assertEqual(compiled[3], owner.CORE_MECHANICS)

        # Whitespace and case normalization still match the exact wording.
        self.assertIsNotNone(equipped_attack_bite_template(
            "  whenever equipped   creature attacks, It deals damage equal to its power "
            "to target creature defending player controls.  "
        ))

        # Binding adapter contract matches attack_event_results.py.
        binding = SimpleNamespace(
            event=SimpleNamespace(value="creature.attacks"),
            active_zone="battlefield",
            variant="equipped_creature_attacks",
            event_condition=dict(owner.EQUIPPED_ATTACK_CONDITION),
            body=EXACT_BODY,
        )
        adapted = equipped_attack_bite_result(binding, EXACT_BODY)
        self.assertIsNotNone(adapted)
        self.assertEqual(adapted, (compiled, True))

        # Mismatched binding metadata fails closed.
        for bad_binding in (
            SimpleNamespace(**{**vars(binding), "variant": "enchanted_creature_attacks"}),
            SimpleNamespace(**{**vars(binding), "active_zone": "hand"}),
            SimpleNamespace(**{**vars(binding), "event": SimpleNamespace(value="creature.blocks")}),
            SimpleNamespace(**{**vars(binding), "event_condition": {"field": "card", "op": "eq", "value": "$source.ref"}}),
            SimpleNamespace(**{**vars(binding), "body": "different."}),
        ):
            self.assertIsNone(equipped_attack_bite_result(bad_binding, EXACT_BODY))

        # Nearby altered wordings MUST fail closed and remain residual.
        negatives = (
            "",
            EXACT_TRIGGER_LINE.removesuffix("."),
            "When equipped creature attacks, it deals damage equal to its power to target creature defending player controls.",
            "Whenever enchanted creature attacks, it deals damage equal to its power to target creature defending player controls.",
            "Whenever this creature attacks, it deals damage equal to its power to target creature defending player controls.",
            "Whenever equipped creature attacks, it deals damage equal to its power to target creature an opponent controls.",
            "Whenever equipped creature attacks, it deals damage equal to its power to target creature you don't control.",
            "Whenever equipped creature attacks, it deals damage equal to its power to target creature.",
            "Whenever equipped creature attacks, it deals damage equal to its power to target creature or planeswalker defending player controls.",
            "Whenever equipped creature attacks, it deals damage equal to its power to any target.",
            "Whenever equipped creature attacks, it deals damage equal to its power to the player or planeswalker it's attacking.",
            "Whenever equipped creature attacks, it deals damage equal to its power to each creature defending player controls.",
            "Whenever equipped creature attacks, it deals damage equal to its power to up to one target creature defending player controls.",
            "Whenever equipped creature attacks, it deals damage equal to twice its power to target creature defending player controls.",
            "Whenever equipped creature attacks, it may deal damage equal to its power to target creature defending player controls.",
            "Whenever equipped creature attacks, you may have it deal damage equal to its power to target creature defending player controls.",
            "Whenever equipped creature attacks, it fights target creature defending player controls.",
            "Whenever equipped creature attacks, this creature deals damage equal to its power to target creature defending player controls.",
            "Whenever equipped creature attacks, that creature deals damage equal to its power to target creature defending player controls.",
            EXACT_TRIGGER_LINE + " Draw a card.",
        )
        for text in negatives:
            with self.subTest(text=text):
                self.assertIsNone(equipped_attack_bite_template(text))

        # Body helper rejects unrelated clauses too.
        self.assertIsNone(equipped_attack_bite_body("It deals 2 damage to target creature defending player controls."))

    def test_capability_dependencies_are_reused_and_trusted(self) -> None:
        caps = owner.equipped_attack_bite_node_capabilities(
            (owner.equipped_attack_bite_effect(),),
            owner.equipped_attack_bite_target_schema(),
            owner.CORE_MECHANICS,
        )
        self.assertEqual(caps, owner.DEPENDENCIES)
        for profile in ("traditional", "commander_duel", "commander_review"):
            for cap_id in owner.DEPENDENCIES:
                entry = self.registry.capability(cap_id)
                self.assertIsNotNone(entry, f"missing capability {cap_id}")
                self.assertEqual(entry["status"], "trusted", f"untrusted {cap_id}")
                self.assertIn(profile, entry["supported_profiles"], f"{cap_id} missing {profile}")

        # Fail closed on mutated effect, schema, bool-for-int, or extra keys.
        bad_effect_extra = {**owner.equipped_attack_bite_effect(), "extra": 1}
        bad_effect_bool = {**owner.equipped_attack_bite_effect(), "schema_version": True}
        bad_schema_count = {**owner.equipped_attack_bite_target_schema(), "count": True}
        bad_schema_seat = owner.equipped_attack_bite_target_schema("$context.player")
        bad_schema_extra = {**owner.equipped_attack_bite_target_schema(), "up_to": 1}
        self.assertEqual(owner.equipped_attack_bite_node_capabilities(
            (bad_effect_extra,), owner.equipped_attack_bite_target_schema(), owner.CORE_MECHANICS,
        ), ())
        self.assertEqual(owner.equipped_attack_bite_node_capabilities(
            (bad_effect_bool,), owner.equipped_attack_bite_target_schema(), owner.CORE_MECHANICS,
        ), ())
        self.assertEqual(owner.equipped_attack_bite_node_capabilities(
            (owner.equipped_attack_bite_effect(),), bad_schema_count, owner.CORE_MECHANICS,
        ), ())
        self.assertEqual(owner.equipped_attack_bite_node_capabilities(
            (owner.equipped_attack_bite_effect(),), bad_schema_seat, owner.CORE_MECHANICS,
        ), ())
        self.assertEqual(owner.equipped_attack_bite_node_capabilities(
            (owner.equipped_attack_bite_effect(),), bad_schema_extra, owner.CORE_MECHANICS,
        ), ())
        self.assertEqual(owner.equipped_attack_bite_node_capabilities(
            (owner.equipped_attack_bite_effect(),),
            owner.equipped_attack_bite_target_schema(),
            ("cr-115-targets", "cr-120-damage"),
        ), ())

        prog = _make_program(self.registry)
        self.assertTrue(owner.is_equipped_attack_bite_program(prog))
        self.assertEqual(owner.equipped_attack_bite_program_dependencies(prog), owner.DEPENDENCIES)
        for bad_prog_kwargs in (
            {"event": "creature.blocks"},
            {"active_zone": "graveyard"},
            {"event_condition": {"field": "card", "op": "eq", "value": "$source.ref"}},
            {"coverage": [CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch"]},
            {"coverage": [CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"]},
            {"coverage": list(owner.CORE_MECHANICS)},
            {"cost_schema": {"mana": {"GENERIC": 1}}},
            {"trigger_limit": {"per_turn": 1}},
            {"destination": "graveyard"},
        ):
            with self.assertRaises(ValueError):
                owner.equipped_attack_bite_program_dependencies(
                    _make_program(self.registry, **bad_prog_kwargs)
                )


class EquippedAttackBiteRuntimeTests(InheritedNativeFixture, unittest.TestCase):
    def _register_program(self, engine) -> SemanticProgram:
        prog = _make_program(self.registry)
        engine.semantics.put(prog)
        return prog

    def _resolve_bite_item(self, engine, item: StackItem, target_ref: str) -> tuple[int, ...]:
        raw_effect = owner.equipped_attack_bite_effect()
        bound = {
            **raw_effect,
            **bound_stack_damage_source(engine, raw_effect, item),
            "target": target_ref,
        }
        return resolve_creature_power_damage(
            engine, bound, actor=item.controller, reason="equipped attack bite",
        )

    def test_layer7_effective_power_and_nonpositive_power(self) -> None:
        game = self.session(60820101)
        prog = self._register_program(game.engine)
        equipment = self.add(game.engine, "Generic Bound Mentor", seat="A", ref="eq-a")
        attacker = self.add(game.engine, "Grizzly Bears", seat="A", ref="atk-a")
        defender_creature = self.add(game.engine, "Grizzly Bears", seat="B", ref="def-b")
        defender_big = self.add(game.engine, "Darksteel Colossus", seat="B", ref="big-b")
        # Stage Equipment bonus (+2/+0) + temporary pump (+3/+3) -> effective power 2+2+3 = 7.
        _add_power_modifier(game.engine, attacker, power=2, toughness=0)
        item = _build_trigger_item(
            game.engine, prog, equipment=equipment, attacker=attacker,
            defender_ref="B", defending_player="B", ref="S-l7-1",
        )
        _add_power_modifier(game.engine, attacker, power=3, toughness=3)
        dealt = self._resolve_bite_item(game.engine, item, defender_big.ref)
        self.assertEqual(dealt, (7,))
        self.assertEqual(defender_big.marked_damage, 7)

        # Shrink attacker to 0 power (-7/-0) -> 0 damage dealt, no damage event proposed.
        _add_power_modifier(game.engine, attacker, power=-7, toughness=0)
        events_before = len(game.state.events)
        dealt_zero = self._resolve_bite_item(game.engine, item, defender_creature.ref)
        self.assertEqual(dealt_zero, ())
        self.assertEqual(defender_creature.marked_damage, 0)
        self.assertEqual(len(game.state.events), events_before)

        # Negative power (-3) also deals 0 damage.
        _add_power_modifier(game.engine, attacker, power=-3, toughness=0)
        dealt_neg = self._resolve_bite_item(game.engine, item, defender_creature.ref)
        self.assertEqual(dealt_neg, ())
        self.assertEqual(defender_creature.marked_damage, 0)

    def test_multiplayer_defending_player_and_planeswalker_attack(self) -> None:
        game = self.session(60820102)
        prog = self._register_program(game.engine)
        equipment = self.add(game.engine, "Generic Bound Mentor", seat="A", ref="eq-mp")
        attacker = self.add(game.engine, "Grizzly Bears", seat="A", ref="atk-mp")
        p1_c = self.add(game.engine, "Grizzly Bears", seat="A", ref="p1-c")
        p2_c = self.add(game.engine, "Grizzly Bears", seat="B", ref="p2-c")
        p3_c = self.add(game.engine, "Grizzly Bears", seat="C", ref="p3-c")
        p4_c = self.add(game.engine, "Grizzly Bears", seat="D", ref="p4-c")

        # Attacking B -> only B's creature is legal!
        item_b = _build_trigger_item(
            game.engine, prog, equipment=equipment, attacker=attacker,
            defender_ref="B", defending_player="B", ref="S-mp-b",
        )
        bound_b = owner.bind_equipped_attack_bite_target_schema(
            game.engine, item_b, prog.target_schema,
        )
        self.assertEqual(bound_b["controller_seat"], "B")
        self.assertTrue(owner.validate_equipped_attack_bite_target(game.engine, p2_c.ref, defending_player="B"))
        self.assertFalse(owner.validate_equipped_attack_bite_target(game.engine, p1_c.ref, defending_player="B"))
        self.assertFalse(owner.validate_equipped_attack_bite_target(game.engine, p3_c.ref, defending_player="B"))
        self.assertFalse(owner.validate_equipped_attack_bite_target(game.engine, p4_c.ref, defending_player="B"))

        # Attacking a planeswalker controlled by C -> defending player is C (NOT B or D)!
        pw_c = self.add(game.engine, "Generic Bound Body", seat="C", ref="pw-c")
        item_c = _build_trigger_item(
            game.engine, prog, equipment=equipment, attacker=attacker,
            defender_ref=pw_c.ref, defending_player="C",
            kind=AttackRecipientKind.PLANESWALKER,
            defender_logical_id=pw_c.logical_object_id,
            ref="S-mp-c",
        )
        bound_c = owner.bind_equipped_attack_bite_target_schema(
            game.engine, item_c, prog.target_schema,
        )
        self.assertEqual(bound_c["controller_seat"], "C")
        self.assertTrue(owner.validate_equipped_attack_bite_target(game.engine, p3_c.ref, defending_player="C"))
        self.assertFalse(owner.validate_equipped_attack_bite_target(game.engine, p2_c.ref, defending_player="C"))
        self.assertFalse(owner.validate_equipped_attack_bite_target(game.engine, p4_c.ref, defending_player="C"))

        # Spoofed defending_player contradicting attack_transition is rejected.
        transition = _make_attack_transition(
            game.engine, attacker=attacker, defender_ref="B", defending_player="B",
        )
        with self.assertRaises(ValueError):
            owner.capture_equipped_attack_bite_context(
                game.engine,
                prog,
                "creature.attacks",
                {
                    "event": "creature.attacks",
                    "card": attacker.ref,
                    "defending_player": "C",
                    "attack_transition": transition.to_dict(),
                },
            )

        # Mismatched attachment snapshot is rejected.
        wrong_att = _make_attachment_snapshot(equipment, p1_c)
        with self.assertRaises(ValueError):
            owner.capture_equipped_attack_bite_context(
                game.engine,
                prog,
                "creature.attacks",
                {
                    "event": "creature.attacks",
                    "card": attacker.ref,
                    "defending_player": "B",
                    "attack_transition": transition.to_dict(),
                    "source_attachment_snapshot": wrong_att.to_dict(),
                },
            )

    def test_lki_after_equipped_creature_and_equipment_depart(self) -> None:
        game = self.session(60820103)
        prog = self._register_program(game.engine)
        equipment = self.add(game.engine, "Generic Bound Mentor", seat="A", ref="eq-lki")
        attacker = self.add(game.engine, "Grizzly Bears", seat="A", ref="atk-lki")
        target = self.add(game.engine, "Generic Bound Body", seat="B", ref="tgt-lki")
        item = _build_trigger_item(
            game.engine, prog, equipment=equipment, attacker=attacker,
            defender_ref="B", defending_player="B", ref="S-lki-1",
        )
        game.state.stack.append(item)

        # Pump attacker AFTER attack declaration (+3/+3 -> power 5), then remove BOTH attacker and Equipment!
        _add_power_modifier(game.engine, attacker, power=3, toughness=3)
        old_logical = attacker.logical_object_id
        pin_creature_power_damage_departures(game.engine, (attacker,))
        ZoneTransitionOwner(game.engine).move_card(
            attacker.object_id, "graveyard", reason="removed before resolution",
        )
        ZoneTransitionOwner(game.engine).move_card(
            equipment.object_id, "graveyard", reason="equipment removed before resolution",
        )
        self.assertEqual(item.context[OCCURRENCE_POWER_DAMAGE_CONTEXT]["power"], 5)

        dealt = self._resolve_bite_item(game.engine, item, target.ref)
        self.assertEqual(dealt, (5,))
        self.assertEqual(target.marked_damage, 5)
        self.assertEqual(
            item.context[OCCURRENCE_POWER_DAMAGE_CONTEXT]["source"]["logical_object_id"],
            old_logical,
        )
        last_dmg = next(
            e for e in reversed(game.state.turn_history.events)
            if e.kind == "permanent_damaged" and e.target == target.ref
        )
        self.assertEqual(last_dmg.object_incarnation, old_logical)
        self.assertEqual(last_dmg.amount, 5)

    def test_target_revalidation_fizzle_and_no_legal_target_removal(self) -> None:
        game = self.session(60820104)
        prog = self._register_program(game.engine)
        equipment = self.add(game.engine, "Generic Bound Mentor", seat="A", ref="eq-fizz")
        attacker = self.add(game.engine, "Grizzly Bears", seat="A", ref="atk-fizz")
        target = self.add(game.engine, "Grizzly Bears", seat="B", ref="tgt-fizz")

        # 1) Target changes controller before resolution -> fizzles cleanly (0 damage).
        item_ctrl = _build_trigger_item(
            game.engine, prog, equipment=equipment, attacker=attacker,
            defender_ref="B", defending_player="B", ref="S-fizz-ctrl",
        )
        item_ctrl.targets = [target.ref]
        item_ctrl.context["target_snapshots"] = {target.ref: game.engine._target_snapshot(target.ref)}
        item_ctrl.context["target_groups"] = {"target_0": [target.ref]}
        item_ctrl.context["trigger_target_selection_pending"] = False
        game.state.stack.append(item_ctrl)
        target.controller = "C"
        self.assertFalse(game.engine._revalidate_resolution_targets(item_ctrl))
        self.assertEqual(target.marked_damage, 0)
        target.controller = "B"

        # 2) Target leaves battlefield before resolution -> fizzles cleanly (0 damage).
        item_leave = _build_trigger_item(
            game.engine, prog, equipment=equipment, attacker=attacker,
            defender_ref="B", defending_player="B", ref="S-fizz-leave",
        )
        item_leave.targets = [target.ref]
        item_leave.context["target_snapshots"] = {target.ref: game.engine._target_snapshot(target.ref)}
        item_leave.context["target_groups"] = {"target_0": [target.ref]}
        item_leave.context["trigger_target_selection_pending"] = False
        game.state.stack.append(item_leave)
        ZoneTransitionOwner(game.engine).move_card(
            target.object_id, "graveyard", reason="target departed before resolution",
        )
        target = game.state.cards[target.object_id]
        self.assertFalse(game.engine._revalidate_resolution_targets(item_leave))
        self.assertEqual(target.marked_damage, 0)

        # 3) Defending player D controls NO creatures -> trigger removed on placement (CR 603.3d).
        game.state.stack.clear()
        item_none = _build_trigger_item(
            game.engine, prog, equipment=equipment, attacker=attacker,
            defender_ref="D", defending_player="D", ref="S-fizz-none",
        )
        place_trigger_items(game.engine, [item_none.to_dict()])
        self.assertFalse(begin_pending_trigger_target_selection(
            game.engine, decision_role="pilot", log_reason_field="reason",
        ))
        self.assertEqual(game.state.stack, [])

    def test_replay_rollback_and_privacy(self) -> None:
        game = self.session(60820105)
        prog = self._register_program(game.engine)
        equipment = self.add(game.engine, "Generic Bound Mentor", seat="A", ref="eq-rep")
        attacker = self.add(game.engine, "Grizzly Bears", seat="A", ref="atk-rep")
        p2_creature = self.add(game.engine, "Grizzly Bears", seat="B", ref="p2-rep")
        self.add(game.engine, "Grizzly Bears", seat="C", ref="p3-rep")

        item = _build_trigger_item(
            game.engine, prog, equipment=equipment, attacker=attacker,
            defender_ref="B", defending_player="B", ref="S-rep-1",
        )
        place_trigger_items(game.engine, [item.to_dict()])
        self.assertTrue(begin_pending_trigger_target_selection(
            game.engine, decision_role="pilot", log_reason_field="reason",
        ))
        self.checkpoint(game)

        # Rollback: wrong principal cannot select a target for A's trigger.
        before_hash = authoritative_state_hash(game.state)
        denied = game.act("pilot:B", {"action_id": "choose", "targets": [p2_creature.ref]})
        self.assertFalse(denied.ok)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Privacy: hidden hand refs are redacted from opponent/spectator packets.
        for principal in ("pilot:B", "spectator"):
            packet_text = json.dumps(
                packet_without_decision_capability(game.packet(principal, full=True))
            )
            for oid in game.state.players["A"].zones["hand"]:
                self.assertNotIn(game.state.cards[oid].ref, packet_text)

        # Controller A selects defending player B's creature.
        accepted = game.act("pilot:A", {"action_id": "choose", "targets": [p2_creature.ref]})
        self.assertTrue(accepted.ok)

        replayed = self.replay(game, load=True)
        self.assertEqual(
            authoritative_state_hash(replayed.state),
            authoritative_state_hash(game.state),
        )
        replayed_item = next(i for i in replayed.state.stack if i.ref == item.ref)
        self.assertEqual(replayed_item.targets, [p2_creature.ref])
        self.assertFalse(replayed_item.context.get("trigger_target_selection_pending"))


if __name__ == "__main__":
    unittest.main()
