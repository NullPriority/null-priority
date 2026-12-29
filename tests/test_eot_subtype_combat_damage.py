"""Focused tests for neutral EOT subtype combat-damage delayed triggers (Slice G)."""

from __future__ import annotations

import copy
import json
from types import SimpleNamespace
import unittest

from common import (
    minimal_card_record,
    packet_without_decision_capability,
    resolve_pinned_card_db,
)
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.eot_subtype_combat_damage_templates import (
    eot_subtype_combat_damage_template,
)
from quorune.continuous_effect_model import ContinuousOperation, Layer
from quorune.continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect
from quorune.damage import damage_proposal, resolve_damage_batch
from quorune.effect_runtime.damage_life_and_turns import _apply_damage
from quorune.errors import GameRuleError
from quorune.model import DelayedTrigger, StackItem, TurnHistory
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash, replay_record
from quorune.rules import eot_subtype_combat_damage as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticProgram
from quorune.trigger_processing import (
    begin_pending_trigger_target_selection,
    place_trigger_items,
    schedule_delayed_trigger,
)
from quorune.zone_transitions import ZoneTransitionOwner

PINNED_DB = resolve_pinned_card_db()
TARGET_ORACLE_ID = "09d7a2d5-9e6e-4d84-8f97-c36b11ccc6fb"


class EotSubtypeCombatDamageUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)

    def test_template_compilation_and_mutations_eot_subtype_combat_damage(self) -> None:
        for text, expected_subtype in (
            (
                "Until end of turn, whenever a Salamander deals combat damage to a player, "
                "it deals that much damage to target creature that player controls.",
                "salamander",
            ),
            (
                "Until end of turn, whenever an Elf deals combat damage to a player, "
                "it deals that much damage to target creature that player controls.",
                "elf",
            ),
            (
                "Until end of turn, whenever a Time Lord deals combat damage to a player, "
                "it deals that much damage to target creature that player controls.",
                "time lord",
            ),
            (
                "Until end of turn, whenever an Assembly-Worker deals combat damage to a player, "
                "it deals that much damage to target creature that player controls",
                "assembly-worker",
            ),
        ):
            with self.subTest(subtype=expected_subtype):
                compiled = eot_subtype_combat_damage_template(text)
                self.assertIsNotNone(compiled)
                template_id, effects, target_schema, mechanics = compiled
                self.assertEqual(template_id, owner.TEMPLATE)
                self.assertEqual(effects, (owner.eot_subtype_combat_damage_effect(expected_subtype),))
                self.assertIsNone(target_schema)
                self.assertIn(owner.MECHANIC, mechanics)
                self.assertEqual(
                    owner.eot_subtype_combat_damage_node_capabilities(effects, target_schema),
                    owner.DEPENDENCIES,
                )

        # Fail closed on non-canonical types, plurals, altered clauses, and extra tails.
        bad_clauses = (
            "",
            "Until end of turn, whenever a Creature deals combat damage to a player, it deals that much damage to target creature that player controls.",
            "Until end of turn, whenever an Artifact deals combat damage to a player, it deals that much damage to target creature that player controls.",
            "Until end of turn, whenever a Planeswalker deals combat damage to a player, it deals that much damage to target creature that player controls.",
            "Until end of turn, whenever a Battle deals combat damage to a player, it deals that much damage to target creature that player controls.",
            "Until end of turn, whenever a Salamanders deals combat damage to a player, it deals that much damage to target creature that player controls.",
            "Until end of turn, whenever a NotAType deals combat damage to a player, it deals that much damage to target creature that player controls.",
            "Until end of turn, whenever a Salamander or Elf deals combat damage to a player, it deals that much damage to target creature that player controls.",
            "Until end of turn, whenever a Salamander deals damage to a player, it deals that much damage to target creature that player controls.",
            "Until end of turn, whenever a Salamander deals combat damage to a planeswalker, it deals that much damage to target creature that player controls.",
            "Until end of turn, whenever a Salamander deals combat damage to a player, it deals that much damage to any target.",
            "Until end of turn, whenever a Salamander deals combat damage to a player, it deals that much damage to target creature you control.",
            "This turn, whenever a Salamander deals combat damage to a player, it deals that much damage to target creature that player controls.",
            "Until end of turn, whenever a Salamander deals combat damage to a player, it deals that much damage to target creature that player controls, then draw a card.",
            "Until end of turn, whenever a Salamander you control deals combat damage to a player, it deals that much damage to target creature that player controls.",
            "Until end of turn, whenever a Salamander deals combat damage to a player, it deals that much damage to up to one target creature that player controls.",
        )
        for bad in bad_clauses:
            with self.subTest(bad=bad):
                self.assertIsNone(eot_subtype_combat_damage_template(bad))

    def test_card_db_saga_chapters_eot_subtype_combat_damage(self) -> None:
        try:
            record = self.db.by_oracle_id(TARGET_ORACLE_ID)
        except KeyError:
            self.skipTest(f"Card {TARGET_ORACLE_ID} not present in {PINNED_DB.name}")
        ir = compile_oracle_card(record, capability_registry=self.registry)
        nodes = ir.faces[0].nodes
        ch1 = next(n for n in nodes if n.event == "saga.chapter.1")
        ch2 = next(n for n in nodes if n.event == "saga.chapter.2")
        self.assertTrue(ch1.exact)
        self.assertTrue(ch2.exact)
        # Extract chapter III body neutrally without referencing hub saga_chapter_nodes edits.
        ch3_line = next(
            line for line in record.oracle_text.splitlines()
            if line.startswith("III — ")
        )
        ch3_body = ch3_line.split("— ", 1)[1]
        compiled = eot_subtype_combat_damage_template(ch3_body)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, _ = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertIsNone(target_schema)
        self.assertEqual(effects, (owner.eot_subtype_combat_damage_effect("salamander"),))

    def test_program_and_delayed_trigger_invariants_eot_subtype_combat_damage(self) -> None:
        base_program = {
            "event": "saga.chapter.3",
            "active_zone": "battlefield",
            "ability_id": "saga:test:ch3",
            "event_condition": None,
            "cost_schema": None,
            "target_schema": None,
            "trigger_limit": None,
            "handlers": (),
            "effects": (owner.eot_subtype_combat_damage_effect("salamander"),),
            "capability_dependencies": owner.DEPENDENCIES,
        }
        self.assertEqual(
            owner.eot_subtype_combat_damage_runtime_dependencies(SimpleNamespace(**base_program)),
            owner.DEPENDENCIES,
        )
        spell_program = {**base_program, "event": "resolve", "active_zone": "stack"}
        self.assertEqual(
            owner.eot_subtype_combat_damage_runtime_dependencies(SimpleNamespace(**spell_program)),
            owner.DEPENDENCIES,
        )
        for mutation in (
            {"event": "creature.attacks"},
            {"event": "saga.chapter.3", "active_zone": "graveyard"},
            {"event": "resolve", "active_zone": "battlefield"},
            {"target_schema": {"count": 1}},
            {"cost_schema": {"tap": True}},
            {"event_condition": {"op": "truthy", "field": "combat"}},
            {"trigger_limit": {"per_turn": 1}},
            {"handlers": ({"kind": "extra"},)},
            {"effects": ({"op": "delayed_trigger", "controller": "$controller", owner.FIELD: 2, owner.SUBTYPE_FIELD: "salamander"},)},
            {"effects": ({"op": "delayed_trigger", "controller": "$controller", owner.FIELD: 1, owner.SUBTYPE_FIELD: "Salamander"},)},
            {"effects": ({"op": "delayed_trigger", "controller": "$controller", owner.FIELD: 1, owner.SUBTYPE_FIELD: "creature"},)},
            {"effects": ({"op": "delayed_trigger", "controller": "$controller", owner.FIELD: 1, owner.SUBTYPE_FIELD: "salamander", "extra": 1},)},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.eot_subtype_combat_damage_runtime_dependencies(
                        SimpleNamespace(**{**base_program, **mutation})
                    )

        good_trigger = DelayedTrigger(
            trigger_id="dt-1",
            ref="DT1",
            controller="A",
            label=owner.eot_subtype_combat_damage_label("salamander"),
            source_object_id="src-1",
            source_logical_object_id="src-1@0",
            event_kind="damage.dealt",
            condition={owner.FIELD: owner.VERSION, owner.SUBTYPE_FIELD: "salamander", "combat": True},
            stack_template={"label": owner.eot_subtype_combat_damage_label("salamander")},
            once=False,
            created_turn_sequence=2,
            expires_turn_sequence=2,
        )
        self.assertEqual(owner.validate_eot_subtype_combat_damage_trigger(good_trigger), "salamander")
        reloaded = DelayedTrigger.from_dict(good_trigger.to_dict())
        self.assertEqual(owner.validate_eot_subtype_combat_damage_trigger(reloaded), "salamander")

        for field_overrides in (
            {"once": True},
            {"event_kind": "step.begin"},
            {"expires_turn_sequence": 3},
            {"expires_turn_sequence": None},
            {"referred_object_ids": ["obj-x"]},
            {"condition": {owner.FIELD: owner.VERSION, owner.SUBTYPE_FIELD: "Salamander", "combat": True}},
            {"condition": {owner.FIELD: owner.VERSION, owner.SUBTYPE_FIELD: "salamander", "combat": False}},
            {"condition": {owner.FIELD: owner.VERSION, owner.SUBTYPE_FIELD: "salamander", "combat": True, "extra": True}},
            {"stack_template": {"label": "x", "unexpected": True}},
            {"stack_template": {"context": {"unexpected": 1}}},
        ):
            with self.subTest(override=field_overrides):
                bad_dict = good_trigger.to_dict()
                bad_dict.update(field_overrides)
                with self.assertRaises(ValueError):
                    bad = DelayedTrigger.from_dict(bad_dict)
                    owner.validate_eot_subtype_combat_damage_trigger(bad)


class EotSubtypeCombatDamageEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.deck = DeckDefinition(
            "EOT subtype combat damage",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _schedule_trigger(self, game, *, controller: str = "A", subtype: str = "salamander"):
        source = self.add(game.engine, "Plains", seat=controller, ref=f"src-perm-{controller}")
        return schedule_delayed_trigger(
            game.engine,
            controller=controller,
            label=owner.eot_subtype_combat_damage_label(subtype),
            event_kind="damage.dealt",
            condition={owner.FIELD: owner.VERSION, owner.SUBTYPE_FIELD: subtype, "combat": True},
            stack_template={"label": owner.eot_subtype_combat_damage_label(subtype)},
            source_object_id=source.object_id,
            source_logical_object_id=source.logical_object_id,
            once=False,
            expires_turn_sequence=game.state.turn_sequence,
        )

    def _add_subtype_layer4(self, engine, card, subtype: str) -> None:
        create_resolution_continuous_effect(
            engine,
            source=ResolutionEffectSource(f"layer4-{card.object_id}-{subtype}"),
            targets=(card,),
            layer=Layer.TYPE,
            sublayer="4",
            operations=(ContinuousOperation("set_creature_subtype", subtype.casefold()),),
        )

    def _deal_damage_and_collect(
        self,
        game,
        *,
        source,
        target: str,
        amount: int,
        combat: bool,
    ):
        proposal = damage_proposal(
            game.engine,
            proposal_id=f"dmg-{game.state.revision}-{source.object_id}-{target}-{amount}",
            actor=source.controller,
            source_ref=source.ref,
            target=target,
            amount=amount,
            combat=combat,
            reason="test combat damage" if combat else "test noncombat damage",
        )
        result = resolve_damage_batch(game.engine, (proposal,))
        pending = []
        for event in result.events:
            ctx = event.semantic_context()
            for trigger in list(game.state.delayed_triggers):
                if not trigger.active or owner.FIELD not in trigger.condition:
                    continue
                if trigger.expires_turn_sequence is not None and trigger.expires_turn_sequence < game.state.turn_sequence:
                    continue
                subtype = owner.validate_eot_subtype_combat_damage_trigger(trigger)
                if owner.eot_subtype_combat_damage_occurrence(game.engine, ctx, subtype=subtype) is not None:
                    item = StackItem(
                        stack_id=game.engine._stable_runtime_id("stack", game.engine._next_ref("S")),
                        ref=game.engine._next_ref("S"),
                        kind="triggered_ability",
                        controller=trigger.controller,
                        label=trigger.label,
                        source_object_id=trigger.source_object_id,
                        visibility=list(game.engine.seats),
                        context={
                            "event": trigger.event_kind,
                            "source_logical_object_id": trigger.source_logical_object_id,
                            "delayed_trigger_ref": trigger.ref,
                        },
                    )
                    owner.bind_eot_subtype_combat_damage_occurrence(game.engine, trigger, item, ctx)
                    pending.append(item)
        return result, pending

    def _resolve_triggered_damage(self, game, item, target_ref: str, *, use_live_refresh: bool = False):
        item.targets = [target_ref]
        target_card = next(c for c in game.state.cards.values() if c.ref == target_ref)
        item.context["target_snapshots"] = {
            target_ref: game.engine._target_snapshot(target_ref),
        }
        item.context["target_groups"] = {"target_0": [target_ref]}
        item.context["trigger_target_selection_pending"] = False
        if not game.engine._revalidate_resolution_targets(item):
            return None
        effects = copy.deepcopy(item.context["dynamic_effects"])
        if use_live_refresh:
            effects = owner.resolve_eot_subtype_damage_effects(game.engine, item, effects)
        for effect in effects:
            bound = dict(effect)
            if bound.get("target") == "$target.0":
                bound["target"] = target_card.ref
            return _apply_damage(
                game.engine,
                bound,
                actor=item.controller,
                operation="damage",
                reason="eot subtype combat damage trigger",
            )
        return None

    def test_schedule_layer4_subtype_and_live_noncombat_damage_eot_subtype_combat_damage(self) -> None:
        game = self.session(60371101)
        self._schedule_trigger(game, controller="A", subtype="salamander")
        attacker = self.add(game.engine, "Grizzly Bears", seat="A", ref="atk-bear")
        victim = self.add(game.engine, "Grizzly Bears", seat="B", ref="victim-b")
        # Layer 4 grants Salamander subtype to a printed Bear.
        self._add_subtype_layer4(game.engine, attacker, "salamander")

        result, pending = self._deal_damage_and_collect(
            game, source=attacker, target="B", amount=2, combat=True,
        )
        self.assertEqual(result.dealt_amount, 2)
        self.assertEqual(len(pending), 1)
        item = pending[0]
        self.assertEqual(item.controller, "A")
        self.assertEqual(item.context["target_schema_override"]["controller_seat"], "B")
        self.assertTrue(item.context["trigger_target_selection_pending"])
        # Noncombat damage effect uses captured snapshot and exact dealt amount.
        self.assertEqual(item.context["dynamic_effects"][0]["amount"], 2)
        self.assertEqual(item.context["dynamic_effects"][0]["source"], attacker.ref)

        game.state.stack.append(item)
        dealt = self._resolve_triggered_damage(game, item, victim.ref)
        self.assertEqual(dealt, 2)
        self.assertEqual(game.state.cards[victim.object_id].marked_damage, 2)
        # Confirm it was noncombat damage (combat=False in logged damage event).
        last_dmg = next(
            e for e in reversed(game.state.events)
            if e.code == "effect.damage" and e.details.get("target") == victim.ref
        )
        self.assertFalse(last_dmg.details["damage_event"]["combat"])
        self.assertEqual(last_dmg.details["amount"], 2)

        # Verify partial-prevention exact dealt amount (4 assigned, 1 prevented -> 3 dealt).
        partial_ctx = {
            **result.events[0].semantic_context(),
            "amount": 3,
            "assigned_amount": 4,
            "prevented_amount": 1,
        }
        parsed = owner.eot_subtype_combat_damage_occurrence(game.engine, partial_ctx, subtype="salamander")
        self.assertIsNotNone(parsed)
        _, _, exact_amount = parsed
        self.assertEqual(exact_amount, 3)

    def test_lki_after_departure_and_blink_eot_subtype_combat_damage(self) -> None:
        game = self.session(60371102)
        self._schedule_trigger(game, controller="A", subtype="salamander")
        attacker = self.add(game.engine, "Grizzly Bears", seat="A", ref="atk-lki")
        victim = self.add(game.engine, "Goblin Piker", seat="B", ref="victim-lki")
        self._add_subtype_layer4(game.engine, attacker, "salamander")
        old_logical = attacker.logical_object_id

        _, pending = self._deal_damage_and_collect(
            game, source=attacker, target="B", amount=2, combat=True,
        )
        self.assertEqual(len(pending), 1)
        item = pending[0]
        # Simulate the damaging creature dying / moving to graveyard before resolution.
        ZoneTransitionOwner(game.engine).move_card(
            attacker.object_id, "graveyard", reason="died in combat",
        )
        attacker = game.state.cards[attacker.object_id]
        self.assertNotEqual(attacker.logical_object_id, old_logical)

        game.state.stack.append(item)
        dealt = self._resolve_triggered_damage(game, item, victim.ref, use_live_refresh=True)
        self.assertEqual(dealt, 2)
        last_dmg = next(
            e for e in reversed(game.state.events)
            if e.code == "effect.damage" and e.details.get("target") == victim.ref
        )
        # Damage source MUST carry old logical incarnation + Salamander subtype LKI, NOT new graveyard object.
        self.assertEqual(last_dmg.details["damage_event"]["source_logical_object_id"], old_logical)
        self.assertIn("salamander", [s.casefold() for s in last_dmg.details["damage_event"]["source_subtypes"]])

    def test_multiplayer_any_player_and_target_revalidation_eot_subtype_combat_damage(self) -> None:
        game = self.session(60371103)
        self._schedule_trigger(game, controller="A", subtype="salamander")
        p2_sal = self.add(game.engine, "Grizzly Bears", seat="B", ref="p2-sal")
        p3_bear = self.add(game.engine, "Grizzly Bears", seat="C", ref="p3-bear")
        p2_bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="p2-bear")
        p1_bear = self.add(game.engine, "Grizzly Bears", seat="A", ref="p1-bear")
        self._add_subtype_layer4(game.engine, p2_sal, "salamander")

        # 1) P2's Salamander deals combat damage to P3 -> P1 controls trigger, targets P3's creature only!
        _, pending = self._deal_damage_and_collect(game, source=p2_sal, target="C", amount=2, combat=True)
        self.assertEqual(len(pending), 1)
        item = pending[0]
        self.assertEqual(item.controller, "A")
        self.assertTrue(owner.validate_damage_target_for_player(game.engine, p3_bear.ref, damaged_player="C"))
        self.assertFalse(owner.validate_damage_target_for_player(game.engine, p2_bear.ref, damaged_player="C"))
        self.assertFalse(owner.validate_damage_target_for_player(game.engine, p1_bear.ref, damaged_player="C"))

        # 2) Target changes controller before resolution -> fizzles cleanly (0 damage)!
        game.state.stack.append(item)
        item.targets = [p3_bear.ref]
        item.context["target_snapshots"] = {p3_bear.ref: game.engine._target_snapshot(p3_bear.ref)}
        item.context["target_groups"] = {"target_0": [p3_bear.ref]}
        item.context["trigger_target_selection_pending"] = False
        p3_bear.controller = "D"
        self.assertFalse(game.engine._revalidate_resolution_targets(item))
        self.assertEqual(p3_bear.marked_damage, 0)
        p3_bear.controller = "C"

        # 3) Target leaves battlefield before resolution -> fizzles cleanly (0 damage)!
        _, pending_leave = self._deal_damage_and_collect(game, source=p2_sal, target="C", amount=2, combat=True)
        item_leave = pending_leave[0]
        game.state.stack.append(item_leave)
        item_leave.targets = [p3_bear.ref]
        item_leave.context["target_snapshots"] = {p3_bear.ref: game.engine._target_snapshot(p3_bear.ref)}
        item_leave.context["target_groups"] = {"target_0": [p3_bear.ref]}
        item_leave.context["trigger_target_selection_pending"] = False
        ZoneTransitionOwner(game.engine).move_card(
            p3_bear.object_id, "graveyard", reason="removed before resolution",
        )
        p3_bear = game.state.cards[p3_bear.object_id]
        self.assertFalse(game.engine._revalidate_resolution_targets(item_leave))
        self.assertEqual(p3_bear.marked_damage, 0)

        # 4) Damaged player P4 controls NO creatures -> trigger removed on placement (CR 603.3d)!
        _, pending_none = self._deal_damage_and_collect(game, source=p2_sal, target="D", amount=2, combat=True)
        self.assertEqual(len(pending_none), 1)
        place_trigger_items(game.engine, [pending_none[0].to_dict()])
        self.assertFalse(begin_pending_trigger_target_selection(
            game.engine, decision_role="pilot", log_reason_field="reason",
        ))
        self.assertEqual(game.state.stack, [])

        # 5) P2's Salamander deals combat damage to P1 (trigger controller) -> still triggers, P1 targets P1's creature!
        _, pending_self = self._deal_damage_and_collect(game, source=p2_sal, target="A", amount=2, combat=True)
        self.assertEqual(len(pending_self), 1)
        self.assertEqual(pending_self[0].controller, "A")
        self.assertEqual(pending_self[0].context["target_schema_override"]["controller_seat"], "A")
        # Repeatable until EOT: trigger stays active.
        self.assertTrue(any(t.active and owner.FIELD in t.condition for t in game.state.delayed_triggers))

    def test_negative_filters_and_turn_expiration_eot_subtype_combat_damage(self) -> None:
        game = self.session(60371104)
        trigger = self._schedule_trigger(game, controller="A", subtype="salamander")
        sal = self.add(game.engine, "Grizzly Bears", seat="A", ref="sal-neg")
        bear = self.add(game.engine, "Grizzly Bears", seat="A", ref="bear-neg")
        self._add_subtype_layer4(game.engine, sal, "salamander")

        # Wrong subtype (plain Bear) -> does not trigger.
        _, p_wrong = self._deal_damage_and_collect(game, source=bear, target="B", amount=2, combat=True)
        self.assertEqual(p_wrong, [])

        # Noncombat damage from Salamander -> does not trigger.
        _, p_noncombat = self._deal_damage_and_collect(game, source=sal, target="B", amount=2, combat=False)
        self.assertEqual(p_noncombat, [])

        # Combat damage to planeswalker / battle / permanent -> does not trigger.
        base_ctx = {
            "combat": True,
            "target_kind": "permanent",
            "target": "pw-b",
            "target_types": ["planeswalker"],
            "player": None,
            "amount": 2,
            "source": sal.ref,
            "source_object_id": sal.object_id,
            "source_logical_object_id": sal.logical_object_id,
            "source_controller": "A",
            "source_owner": "A",
            "source_zone": "battlefield",
            "source_types": ["creature"],
            "source_subtypes": ["salamander"],
            "source_supertypes": [],
            "source_colors": ["G"],
            "source_keywords": [],
            "source_is_commander": False,
            "source_toxic_value": 0,
        }
        self.assertIsNone(owner.eot_subtype_combat_damage_occurrence(game.engine, base_ctx, subtype="salamander"))
        self.assertIsNone(owner.eot_subtype_combat_damage_occurrence(
            game.engine, {**base_ctx, "target_types": ["battle"]}, subtype="salamander",
        ))
        # Zero (fully prevented) combat damage -> does not trigger.
        self.assertIsNone(owner.eot_subtype_combat_damage_occurrence(
            game.engine, {**base_ctx, "target_kind": "player", "target": "B", "player": "B", "amount": 0},
            subtype="salamander",
        ))

        # Next turn: does NOT fire even before cleanup sweep, and cleanup deactivates it.
        game.state.turn_sequence += 1
        game.state.turn_history = TurnHistory(turn_sequence=game.state.turn_sequence)
        _, p_next_turn = self._deal_damage_and_collect(game, source=sal, target="B", amount=2, combat=True)
        self.assertEqual(p_next_turn, [])
        self.assertTrue(trigger.active)
        owner.expire_eot_subtype_combat_damage_triggers(game.engine)
        self.assertFalse(trigger.active)

    def test_replay_rollback_and_privacy_eot_subtype_combat_damage(self) -> None:
        game = self.session(60371105)
        self._schedule_trigger(game, controller="A", subtype="salamander")
        sal = self.add(game.engine, "Grizzly Bears", seat="A", ref="sal-rep")
        p2_creature = self.add(game.engine, "Grizzly Bears", seat="B", ref="p2-c-rep")
        self._add_subtype_layer4(game.engine, sal, "salamander")

        _, pending = self._deal_damage_and_collect(game, source=sal, target="B", amount=2, combat=True)
        self.assertEqual(len(pending), 1)
        item = pending[0]
        place_trigger_items(game.engine, [item.to_dict()])
        self.assertTrue(begin_pending_trigger_target_selection(
            game.engine, decision_role="pilot", log_reason_field="reason",
        ))
        self.checkpoint(game)

        # Privacy & rollback: wrong principal ("pilot:B") cannot choose target for A's trigger!
        before_hash = authoritative_state_hash(game.state)
        denied = game.act("pilot:B", {"action_id": "choose", "targets": [p2_creature.ref]})
        self.assertFalse(denied.ok)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Hidden hand cards remain private to spectators and opponents.
        for principal in ("pilot:B", "spectator"):
            packet_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            for oid in game.state.players["A"].zones["hand"]:
                self.assertNotIn(game.state.cards[oid].ref, packet_text)

        # Controller A completes the legal target selection cleanly.
        accepted = game.act("pilot:A", {"action_id": "choose", "targets": [p2_creature.ref]})
        self.assertTrue(accepted.ok)

        # Replay (load=True) verifies exact Game Record v3 hash, delayed trigger, and target choice.
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), authoritative_state_hash(game.state))
        self.assertTrue(any(t.active and owner.FIELD in t.condition for t in replayed.state.delayed_triggers))
        replayed_item = next(i for i in replayed.state.stack if i.ref == item.ref)
        self.assertEqual(replayed_item.targets, [p2_creature.ref])
        self.assertFalse(replayed_item.context.get("trigger_target_selection_pending"))


if __name__ == "__main__":
    unittest.main()
