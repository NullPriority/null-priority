from __future__ import annotations

import scenario_protocol_fixture as scenario
from copy import deepcopy
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from test_entry_return_incarnation import SOURCE, announce, enter, entry_game, modify_entry_object
from quorune.compiler.fixed_entry_return_requirements import (
    ARTIFACT_RETURN_TEMPLATE, artifact_return_entry_body, fixed_entry_return_effect_template,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.entry_return_capability_shapes import (
    ARTIFACT_RETURN_DEPENDENCIES, checked_entry_return_runtime_dependencies,
)

from fixed_trigger_runtime_fixture import FixedTriggerRuntimeFixture
from common import ROOT
from quorune.continuous_effect_state import commit_continuous_effect
from quorune.continuous_effects import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.compiler.fixed_counter_trigger_nodes import (
    FIXED_COUNTER_EVENT_TRIGGER_TEMPLATE_IDS,
    FIXED_TYPED_EVENT_EFFECT_TRIGGER_TEMPLATE_IDS,
)
from quorune.object_predicate import ObjectQuerySpec
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
)
from common import assert_saved_fixture_replay
from engine_advance_support import reset_session_checkpoint_and_logs


REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"
TEMPLATE_IDS = set(FIXED_COUNTER_EVENT_TRIGGER_TEMPLATE_IDS)
OPTIONAL_TEMPLATE_IDS = {
    template_id.removesuffix("-v1") + "-optional-v1"
    for template_id in TEMPLATE_IDS
}
ALL_TEMPLATE_IDS = TEMPLATE_IDS | OPTIONAL_TEMPLATE_IDS
FIXED_TYPED_EVENT_TEMPLATE_IDS = set(
    FIXED_TYPED_EVENT_EFFECT_TRIGGER_TEMPLATE_IDS
)


class FixedEntryReturnTriggerRuntimeTests(FixedTriggerRuntimeFixture, unittest.TestCase):
    def test_bounceartifact_original_binding(self):
        native, game, source, _ = entry_game(self, 422100)
        record = native.db.by_oracle_id("54917578-9493-499e-b200-51d5cf7978ff")
        self.assertEqual((SOURCE, "{1}{U}", ("U",), "2", "1", "normal"),
                         (record.name, record.mana_cost, record.colors, record.power, record.toughness, record.layout))
        self.assertEqual("Legendary Artifact Creature \u2014 Human Hero", record.type_line)
        self.assertFalse(native.db.rulings(record))
        ir = compile_oracle_card(record, capability_registry=native.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        face, = ir.faces
        self.assertEqual(["front:n1:flash", "front:n2", "front:n3"], [node.node_id for node in face.nodes])
        self.assertEqual(record.oracle_text.splitlines(), [node.text for node in face.nodes])
        for node in face.nodes:
            self.assertEqual(node.text, record.oracle_text[node.span.start:node.span.end])
        trigger = face.nodes[-1]
        self.assertTrue(set(ARTIFACT_RETURN_DEPENDENCIES) <= set(trigger.capability_closure))
        programs = game.engine.semantics.programs_for_oracle(record.oracle_id)
        ability, = [p for p in programs if p.event == "permanent.enter"]
        self.assertEqual(ARTIFACT_RETURN_DEPENDENCIES, checked_entry_return_runtime_dependencies(ability))
        native.assert_closed(game, source)

    def test_bounceartifact_neutral_variants(self):
        name = "Test Pilot, Inventor"
        line = ("When Test Pilot enters, return up to one other target artifact or creature you control "
                "to its owner's hand. If it was an artifact, put a +1/+1 counter on Test Pilot.")
        body = artifact_return_entry_body(line, card_name=name)
        self.assertEqual(line.partition(", ")[2], body)
        template, effects, schema, _ = fixed_entry_return_effect_template(body, card_name=name)
        self.assertEqual(ARTIFACT_RETURN_TEMPLATE, template)
        self.assertEqual(({"op": "bounce", "card": "$target.0", "return_artifact_counter_version": 1},), effects)
        self.assertEqual({"zones": ["battlefield"], "categories": ["permanent"], "up_to": 1,
                          "controller_relation": "you", "source_exclusion": True,
                          "types_any": ["artifact", "creature"]}, schema)
        for altered in (line.replace("Test Pilot enters", "Other enters"),
                        line.replace("on Test Pilot", "on it"), line.replace("was an artifact", "was a creature"),
                        line.replace("a +1/+1", "two +1/+1"), line.replace("one other", "one"),
                        line + " Draw a card.", line.partition(". If")[0] + "."):
            with self.subTest(altered=altered):
                self.assertIsNone(artifact_return_entry_body(altered, card_name=name))
        from common import minimal_card_record
        card = minimal_card_record(oracle_id="fixture:entry-artifact", name=name, mana_cost="{1}{U}",
                                   mana_value=2, type_line="Legendary Artifact Creature", oracle_text=line,
                                   power="2", toughness="1")
        ir = compile_oracle_card(card, capability_registry=self.capabilities, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual(schema, ir.faces[0].nodes[0].target_schema)

    def test_bounceartifact_malformed_contract(self):
        from types import SimpleNamespace
        from quorune.compiler.fixed_entry_return_requirements import artifact_return_result
        from quorune.rules.entry_return_capability_shapes import fixed_entry_return_node_capabilities

        effect, schema = artifact_return_result()
        base = dict(event="permanent.enter", active_zone="battlefield", handlers=(), cost_schema=None,
                    trigger_limit=None, target_schema=schema, effects=(effect,),
                    event_condition={"field": "card", "op": "eq", "value": "$source.ref"})
        mechanics = ("cr-603-handling-triggered-abilities", "trigger-event-normalized-zone-change",
                     "cr-115-targets", "return-to-owner-hand", "cr-122-counters")

        def node(program):
            return fixed_entry_return_node_capabilities(
                effects=program.effects, target_schema=program.target_schema, mechanic_ids=mechanics,
            )

        self.assertEqual(ARTIFACT_RETURN_DEPENDENCIES, node(SimpleNamespace(**base)))
        self.assertEqual(ARTIFACT_RETURN_DEPENDENCIES, checked_entry_return_runtime_dependencies(SimpleNamespace(**base)))
        for change_index, change in enumerate((
            {"event": "spell.cast"}, {"event_condition": None}, {"active_zone": "hand"},
            {"event_condition": {**base["event_condition"], "value": "$target.0"}},
            {"trigger_limit": 1}, {"cost_schema": {}}, {"handlers": [{"op": "bounce"}]},
            {"effects": ({"op": "draw"}, effect)}, {"effects": (effect, {"op": "place_counters"})},
            *({"effects": ({**effect, field: value},)} for field, value in (
                ("return_artifact_counter_version", True), ("return_artifact_counter_version", 2),
                ("return_draw_if_controlled_version", 1), ("return_search_version", 1),
                ("card", "$source"), ("recipient", "$controller"), ("op", "draw"))),
            *({"target_schema": {**schema, field: value}} for field, value in (
                ("up_to", True), ("up_to", 2), ("count", 1), ("types_any", ["artifact"]),
                ("controller_relation", "opponent"), ("source_exclusion", 1))),
        )):
            with self.subTest(change_index=change_index):
                candidate = SimpleNamespace(**{**base, **change})
                if "effects" in change or "target_schema" in change:
                    self.assertFalse(node(candidate))
                with self.assertRaises(ValueError):
                    checked_entry_return_runtime_dependencies(candidate)

    def test_bounceartifact_dependency_withdrawal(self):
        native, game, source, _ = entry_game(self, 422101)
        record = native.db.by_oracle_id(source.oracle_id)
        exact = compile_oracle_card(record, capability_registry=native.registry, capability_profile="commander_review")
        self.assertEqual("exact", exact.status)
        needed = set(ARTIFACT_RETURN_DEPENDENCIES)
        for node in exact.faces[0].nodes[:2]:
            needed.update(node.capability_dependencies)
        before = authoritative_state_hash(game.state)
        for missing in sorted(needed):
            with self.subTest(missing=missing):
                native.assert_shared_capability_required(source.oracle_id, missing)
        with self.subTest(profile="commander_review"):
            refused = compile_oracle_card(record, capability_registry=None, capability_profile="commander_review")
            self.assertNotEqual("exact", refused.status)
            self.assertTrue(refused.material_residuals)
            self.assertEqual(before, authoritative_state_hash(game.state))
        with self.subTest(profile="unrecognized"):
            with self.assertRaisesRegex(ValueError, "^Unknown capability profile: unrecognized$"):
                compile_oracle_card(record, capability_registry=native.registry, capability_profile="unrecognized")
        self.assertEqual(before, authoritative_state_hash(game.state))

    def _entry_pending(self, seed, **kwargs):
        native, game, source, target = entry_game(self, seed, **kwargs)
        enter(native, game, source)
        announce(native, game, target)
        return native, game, game.state.cards[source.object_id], target

    def _entry_denied(self, game, actor, command):
        before = authoritative_state_hash(game.state)
        scenario.rejected_action(self, game.act, actor, command)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def _entry_finish(self, native, game, source, target, count, *, zone="hand"):
        self.assertIsNone(native.resolve(game))
        self.assertEqual(zone, game.state.cards[target.object_id].zone)
        self.assertEqual(count, game.state.cards[source.object_id].counters.get("+1/+1", 0))
        self.assertFalse(game.state.stack)

    def test_bounceartifact_flash_response(self):
        native, game, source, target = entry_game(self, 422102)
        spell = native.add(game.engine, "Sol Ring", zone="hand", seat="B", ref="opposing-spell")
        native.prepare(game, actor="B", active="B", mana={"C": 1})
        game.state.players["A"].mana_pool.update({"C": 1, "U": 1})
        native.checkpoint(game)
        native.cast(game, "B", spell)
        native.cast(game, "A", source)
        self.assertEqual(["B", "A"], [item.controller for item in game.state.stack])
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        native.resolve_top(game)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        announce(native, game, target)
        self.assertEqual(["spell", "triggered_ability"], [item.kind for item in game.state.stack])
        native.resolve_top(game)
        self.assertEqual("hand", game.state.cards[target.object_id].zone)
        self.assertEqual("stack", game.state.cards[spell.object_id].zone)
        self.assertIsNone(native.resolve(game))
        self.assertEqual("battlefield", game.state.cards[spell.object_id].zone)
        native.replay(game)

    def test_bounceartifact_flash_denial(self):
        for index, reason in enumerate(("priority", "blue", "timing", "restriction", "counter")):
            with self.subTest(reason=reason):
                native, game, source, _ = entry_game(self, 422110 + index)
                if reason == "timing":
                    source = native.add(game.engine, "Grizzly Bears", zone="hand")
                if reason == "restriction":
                    restriction = native.add(game.engine, "Teferi, Time Raveler", seat="B")
                    restriction.counters["loyalty"] = int(native.db.by_oracle_id(restriction.oracle_id).loyalty)
                    native.assert_closed(game, restriction)
                if reason == "counter":
                    reply = native.add(game.engine, "Counterspell", seat="B", zone="hand")
                native.prepare(game, active="B", actor="B" if reason == "priority" else "A",
                               mana={"C": 2} if reason == "blue" else {"C": 1, "G": 1, "U": 1})
                game.state.players["B"].mana_pool["U"] = 2
                native.checkpoint(game)
                if reason == "restriction":
                    current = game.state.cards[restriction.object_id]
                    self.assertEqual(("battlefield", "B"), (current.zone, current.controller))
                    self.assertGreater(current.counters["loyalty"], 0)
                    self.assertEqual("A", game.state.priority_player)
                    offers = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    self.assertNotIn("cast:" + source.ref, {row["id"] for row in offers})
                if reason != "counter":
                    self._entry_denied(game, "pilot:A", {"action_id": "cast:" + source.ref, "pay": "auto"})
                    self.assertEqual("hand", game.state.cards[source.object_id].zone)
                    continue
                native.cast(game, "A", source)
                native.cast(game, "B", reply, [game.state.stack[-1].ref])
                self.assertIsNone(native.resolve(game))
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                self.assertEqual(0, native.trigger_count(game, source))

    def test_bounceartifact_flying_attack(self):
        native, game, source, _ = entry_game(self, 422120, target=None)
        ground, reach, flyer = [native.add(game.engine, name, seat="B") for name in
                                 ("Grizzly Bears", "Giant Spider", "Ornithopter")]
        enter(native, game, source)
        announce(native, game, None)
        self.assertIsNone(native.resolve(game))
        source = game.state.cards[source.object_id]
        for blocker, expected in ((ground, False), (reach, True), (flyer, True)):
            self.assertEqual(expected, game.engine._can_block(source, blocker)[0])
        modify_entry_object(game, source, "remove_all_abilities")
        self.assertTrue(game.engine._can_block(source, ground)[0])

    def test_bounceartifact_flying_block(self):
        native, game, source, _ = entry_game(self, 422121, target=None)
        attacker = native.add(game.engine, "Ornithopter", seat="B")
        native.prepare(game, active="B", mana={"C": 1, "U": 1})
        native.cast(game, "A", source)
        native.resolve_top(game)
        announce(native, game, None)
        self.assertIsNone(native.resolve(game))
        source = game.state.cards[source.object_id]
        self.assertTrue(game.engine._can_block(attacker, source)[0])
        from quorune.rules.block_as_though import blocker_tap_allows_block
        self.assertTrue(blocker_tap_allows_block(game.engine, source))
        source.tapped = True
        self.assertFalse(blocker_tap_allows_block(game.engine, source))
        source.tapped = False
        modify_entry_object(game, source, "remove_all_abilities")
        self.assertFalse(game.engine._can_block(attacker, source)[0])

    def test_bounceartifact_positive_resolution(self):
        for cast in (False, True):
            with self.subTest(cast=cast):
                native, game, source, _ = entry_game(self, 422122 + cast, target=None)
                if cast:
                    enter(native, game, source)
                else:
                    game.engine.move_card(source.object_id, "battlefield", reason="Direct entry", semantic_events=True)
                    game.engine._stabilize()
                announce(native, game, None)
                trigger, = game.state.stack
                self.assertEqual(("A", source.object_id), (trigger.controller, trigger.source_object_id))
                self.assertEqual(game.state.cards[source.object_id].logical_object_id,
                                 trigger.context["source_logical_object_id"])
                self.assertIsNone(native.resolve(game))

    def test_bounceartifact_event_suppression(self):
        native, game, source, target = entry_game(self, 422124)
        modify_entry_object(game, source, "remove_all_abilities", next_entry=True)
        game.engine.move_card(source.object_id, "battlefield", reason="Suppressed", semantic_events=True)
        other = native.add(game.engine, "Grizzly Bears", zone="hand")
        game.engine.move_card(other.object_id, "battlefield", reason="Other entrant", semantic_events=True)
        game.engine._stabilize()
        self.assertFalse(game.state.stack)
        self.assertNotEqual("semantic.target", getattr(game.state.pending_decision, "kind", None))
        native, game, source, target = self._entry_pending(422125)
        modify_entry_object(game, source, "remove_all_abilities")
        self._entry_finish(native, game, source, target, 1)
        from quorune.phasing import phase_in_permanents, phase_out_permanent
        identity = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
        phase_out_permanent(game.engine, identity, actor="A", reason="Phasing witness")
        phase_in_permanents(game.engine, (identity,))
        game.engine.change_control(source.object_id, "B", reason="Control is not entry")
        game.engine._stabilize()
        self.assertFalse(game.state.stack)

    def test_bounceartifact_apnap(self):
        native, game, source, target = entry_game(self, 422126)
        players = "ABC"
        entrants = [source] + [native.add(game.engine, SOURCE, seat=seat, zone="hand", ref="source-" + seat)
                               for seat in players[1:]]
        game.state.active_player = "A"
        entrants.append(native.add(game.engine, "Elvish Visionary", zone="hand"))
        game.engine._move_cards_simultaneously(
            tuple((card.object_id, "battlefield") for card in entrants), reason="Batch entry",
        )
        game.engine._stabilize()
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
        self.assertEqual(2, len(rows))
        order = [row["id"] for row in reversed(rows)]
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "triggers": order})
        for seat in players:
            self.assertEqual(["pilot:" + seat], game.pending_principals())
            scenario.accepted_action(self, game.act, "pilot:" + seat, {
                "action_id": "choose", "targets": [target.ref] if seat == "A" else [],
            })
        self.assertEqual(["A", "A", "B", "C"], [item.controller for item in game.state.stack])
        self.assertEqual(set(order), {item.ref for item in game.state.stack[:2]})
        self.assertEqual("priority", game.state.pending_decision.kind)
        own = next(item for item in game.state.stack if item.source_object_id == source.object_id)
        game.engine._counter_stack_item(own.ref, reason="Counter entry trigger")
        self.assertIsNone(native.resolve(game))
        self.assertEqual("battlefield", game.state.cards[target.object_id].zone)
        self.assertNotIn("+1/+1", game.state.cards[source.object_id].counters)

    def test_bounceartifact_zero_with_and_without_candidates(self):
        for candidate in (None, "Sol Ring"):
            with self.subTest(candidate=candidate):
                native, game, source, target = entry_game(self, 422130, target=candidate)
                enter(native, game, source)
                announce(native, game, None)
                self.assertFalse(game.state.stack[-1].context.get("target_snapshots"))
                self.assertIsNone(native.resolve(game))
                if target:
                    self.assertEqual("battlefield", game.state.cards[target.object_id].zone)
                self.assertNotIn("+1/+1", game.state.cards[source.object_id].counters)
                native.replay(game)

    def test_bounceartifact_offer_and_commit(self):
        native, game, source, target = entry_game(self, 422131)
        alternate = native.add(game.engine, "Grizzly Bears")
        enter(native, game, source)
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        for card in (target, alternate):
            self.assertIn(card.ref, str(ctx))
        pool = dict(game.state.players["A"].mana_pool)
        with patch.object(game.engine, "_dispatch_semantic_event",
                          wraps=game.engine._dispatch_semantic_event) as dispatch:
            announce(native, game, target)
        notices = [call.args[1] for call in dispatch.call_args_list
                   if call.args and call.args[0] == "object.became_target"]
        self.assertEqual([target.ref], [context["card"] for context in notices])
        item, = game.state.stack
        self.assertEqual(item.ref, notices[0]["stack"])
        self.assertEqual({target.ref}, set(item.context["target_snapshots"]))
        self.assertEqual(target.object_id, item.context["target_snapshots"][target.ref]["object_id"])
        self.assertEqual(pool, game.state.players["A"].mana_pool)
        for seat in "BCD":
            self.assertIn(target.ref, str(game.packet("pilot:" + seat, full=True)))
        self._entry_finish(native, game, source, target, 1)
        self.assertEqual("battlefield", game.state.cards[alternate.object_id].zone)

    def test_bounceartifact_negative_boundary(self):
        native, game, source, target = entry_game(self, 422132)
        second = native.add(game.engine, "Grizzly Bears")
        enter(native, game, source)
        for target_set_index, fields in enumerate(({"targets": [target.ref, second.ref]}, {"targets": [target.ref] * 2},
                       {"targets": ["stale-reference"]}, {"targets": [target.ref], "quantity": 2},
                       {"targets": [game.state.cards[source.object_id].ref]})):
            with self.subTest(target_set_index=target_set_index):
                self._entry_denied(game, "pilot:A", {"action_id": "choose", **fields})
        announce(native, game, second)
        self._entry_finish(native, game, source, second, 0)

    def test_bounceartifact_union_and_control(self):
        native, game, source, target = entry_game(self, 422133)
        legal = [target] + [native.add(game.engine, name) for name in
                            ("Grizzly Bears", "Ornithopter", "Darksteel Citadel")]
        legal[-2].is_token = True
        illegal = [native.add(game.engine, "Plains", ref="plain-land"),
                   native.add(game.engine, "Sol Ring", seat="B", ref="opposing-ring"),
                   native.add(game.engine, "Sol Ring", zone="hand", ref="private-ring")]
        enter(native, game, source)
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        for card in legal:
            self.assertIn(card.ref, str(ctx))
        for card in illegal:
            self.assertNotIn(card.ref, str(ctx))
            self._entry_denied(game, "pilot:A", {"action_id": "choose", "targets": [card.ref]})
        announce(native, game, legal[-1])
        self._entry_finish(native, game, source, legal[-1], 1)

    def test_bounceartifact_protective_effects(self):
        native, game, source, target = entry_game(self, 422134)
        modify_entry_object(game, target, "add_ability", "Hexproof")
        protected = [native.add(game.engine, "Grizzly Bears", ref="shield-" + str(i)) for i in range(2)]
        from quorune.ability_fragments import parse_protection_line
        from quorune.protection import protection_fragments_to_dicts

        modify_entry_object(game, protected[0], "add_ability", "Shroud")
        blue, = protection_fragments_to_dicts(parse_protection_line("Protection from blue"))
        modify_entry_object(game, protected[1], "add_ability_fragment", blue)
        enter(native, game, source)
        offered = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
        self.assertIn(target.ref, offered["legal_refs"])
        for card in protected:
            self.assertNotIn(card.ref, offered["legal_refs"])
            self._entry_denied(game, "pilot:A", {"action_id": "choose", "targets": [card.ref]})
        announce(native, game, target)
        modify_entry_object(game, game.state.cards[source.object_id], "add_ability", "Shroud")
        self._entry_finish(native, game, source, target, 1)

    def test_bounceartifact_illegal_target(self):
        from quorune.phasing import phase_out_permanent

        for i, change in enumerate(("type", "shroud", "control", "phased", "gone")):
            with self.subTest(change=change):
                native, game, source, target = self._entry_pending(422140 + i)
                if change == "type":
                    modify_entry_object(game, target, "set_types", ["enchantment"])
                elif change == "shroud":
                    modify_entry_object(game, target, "add_ability", "Shroud")
                elif change == "control":
                    game.engine.change_control(target.object_id, "B", reason="Loss of control")
                elif change == "phased":
                    phase_out_permanent(game.engine, ContinuousObjectIdentity(target.object_id, target.logical_object_id),
                                        actor="A", reason="Phased in response")
                else:
                    game.engine.move_card(target.object_id, "exile", reason="Departure")
                self._entry_finish(native, game, source, target, 0,
                                   zone="exile" if change == "gone" else "battlefield")

    def test_bounceartifact_target_blink(self):
        native, game, source, target = entry_game(self, 422145, target="Ornithopter")
        other = native.add(game.engine, "Ornithopter", ref="alternate")
        blink = native.add(game.engine, "Cloudshift", zone="hand")
        enter(native, game, source, reserve={"W": 1})
        announce(native, game, target)
        old = target.logical_object_id
        native.cast(game, "A", blink, [target.ref])
        native.resolve_top(game)
        self.assertNotEqual(old, game.state.cards[target.object_id].logical_object_id)
        self._entry_finish(native, game, source, target, 0, zone="battlefield")
        self.assertEqual("battlefield", game.state.cards[other.object_id].zone)
        native.replay(game)

    def test_bounceartifact_retarget_and_copy(self):
        for retarget in (False, True):
            with self.subTest(retarget=retarget):
                native, game, source, target = entry_game(self, 422146 + retarget)
                second = native.add(game.engine, "Darksteel Citadel")
                enter(native, game, source)
                announce(native, game, target)
                original = game.state.stack[-1]
                chosen = second if retarget else target
                from quorune.replacement.immutable import thaw_value
                from quorune.selection.copy_targets import prepare_copy_targets

                proposal = prepare_copy_targets(
                    game.engine, actor="A", schema=game.engine.semantics.get(original.semantic_key).target_schema,
                    modes=original.modes, source_ref=game.state.cards[source.object_id].ref,
                    original_targets=original.targets, original_groups=original.context.get("target_groups", {}),
                    original_snapshots=original.context["target_snapshots"], submitted=[chosen.ref],
                )
                copied = game.engine._copy_stack_item(
                    controller="A", target=original, targets=list(proposal.targets),
                    target_groups=thaw_value(proposal.groups), target_snapshots=thaw_value(proposal.snapshots),
                    reason="Copy targeted entry",
                )
                self.assertNotEqual(original.ref, copied.ref)
                self.assertEqual([target.ref], original.targets)
                native.resolve_top(game)
                self.assertEqual("hand", game.state.cards[chosen.object_id].zone)
                self._entry_finish(native, game, source, target, 2 if retarget else 1)

    def test_bounceartifact_owner_hand(self):
        from quorune.attachments import attach_objects

        native, game, source, target = entry_game(self, 422150, target="Ornithopter", owner="C")
        equipment = native.add(game.engine, "Short Sword")
        attach_objects(game.state.cards, equipment, target, source_timestamp=equipment.zone_timestamp,
                       players=game.state.players)
        target.counters["+1/+1"] = 2
        old = target.logical_object_id
        enter(native, game, source)
        announce(native, game, target)
        self._entry_finish(native, game, source, target, 1)
        returned = game.state.cards[target.object_id]
        self.assertNotEqual(old, returned.logical_object_id)
        self.assertFalse(returned.counters)
        self.assertIsNone(game.state.cards[equipment.object_id].attached_to)
        self.assertIn(target.object_id, game.state.players["C"].zones["hand"])
        self.assertNotIn(target.object_id, game.state.players["A"].zones["hand"])
        native.replay(game)

    def test_bounceartifact_token_return(self):
        native, game, source, target = entry_game(self, 422151)
        target.is_token = True
        enter(native, game, source)
        announce(native, game, target)
        self.assertIsNone(native.resolve(game))
        self.assertEqual(1, game.state.cards[source.object_id].counters["+1/+1"])
        self.assertNotIn(target.object_id, game.state.players["A"].zones["hand"])
        self.assertTrue(target.object_id not in game.state.cards or game.state.cards[target.object_id].zone != "hand")

    def _entry_replacement(self, seed):
        native, game, source, target = self._entry_pending(seed, owner="B", commander=True)
        decision = native.resolve(game)
        self.assertEqual(("replacement.order", ["B"]), (decision.kind, decision.actors))
        self.assertEqual("battlefield", game.state.cards[target.object_id].zone)
        self.assertNotIn("+1/+1", game.state.cards[source.object_id].counters)
        return native, game, source, target

    def _entry_answer(self, native, game, source, target, *, decline):
        options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        option, = (row["id"] for row in options if bool(row.get("decline")) == decline)
        response = {"action_id": "choose", "replacement": option}
        self._entry_denied(game, "pilot:A", response)
        scenario.accepted_action(self, game.act, "pilot:B", response)
        self._entry_denied(game, "pilot:B", response)
        self._entry_finish(native, game, source, target, 1, zone="hand" if decline else "command")

    def test_bounceartifact_commander_replacement(self):
        for decline in (True, False):
            with self.subTest(decline=decline):
                self._entry_answer(*self._entry_replacement(422152 + decline), decline=decline)

    def test_bounceartifact_artifact_matrix(self):
        for i, (name, expected) in enumerate((("Sol Ring", 1), ("Ornithopter", 1), ("Grizzly Bears", 0))):
            with self.subTest(name=name):
                native, game, source, target = self._entry_pending(422154 + i, target=name)
                old = target.zone_change_counter
                self._entry_finish(native, game, source, target, expected)
                self.assertEqual(old + 1, game.state.cards[target.object_id].zone_change_counter)
                native.replay(game)

    def test_bounceartifact_gain_and_loss(self):
        for gain in (False, True):
            with self.subTest(gain=gain):
                native, game, source, target = self._entry_pending(
                    422157 + gain, target="Grizzly Bears" if gain else "Ornithopter",
                )
                modify_entry_object(game, target, "add_types" if gain else "remove_types", ["artifact"])
                self.assertEqual(gain, "artifact" in game.engine._effective_card_data(target)["type_line"].casefold())
                self._entry_finish(native, game, source, target, int(gain))

        # A mutant reading only the original printed creature must break the gain witness.
        native, game, source, target = self._entry_pending(422180, target="Grizzly Bears")
        modify_entry_object(game, target, "add_types", ["artifact"])
        with patch("quorune.rules.artifact_return_counter.battlefield_permanent_types",
                   return_value=("creature",)) as mutant:
            self.assertIsNone(native.resolve(game))
        mutant.assert_called_once()
        self.assertEqual("hand", game.state.cards[target.object_id].zone)
        self.assertNotIn("+1/+1", game.state.cards[source.object_id].counters)

    def test_bounceartifact_last_known_copy(self):
        for artifact in (True, False):
            with self.subTest(artifact=artifact):
                native, game, source, target = self._entry_pending(
                    422159 + artifact, target="Grizzly Bears" if artifact else "Ornithopter",
                )
                types = ["artifact", "creature"] if artifact else ["creature"]
                modify_entry_object(game, target, "copy_values", {"name": "Copy", "card_types": types})
                self.assertEqual(artifact, "artifact" in game.engine._effective_card_data(target)["type_line"].casefold())
                self._entry_finish(native, game, source, target, int(artifact))
                returned = game.state.cards[target.object_id]
                self.assertNotEqual("Copy", game.engine._effective_card_data(returned)["name"])

    def test_bounceartifact_controller_and_incarnation(self):
        native, game, source, target = self._entry_pending(422161)
        old = source.logical_object_id
        game.engine.change_control(source.object_id, "C", reason="Change the source controller")
        self.assertEqual("A", game.state.stack[-1].controller)
        self._entry_finish(native, game, source, target, 1)
        current = game.state.cards[source.object_id]
        self.assertEqual((old, "C"), (current.logical_object_id, current.controller))

    def _entry_source_counter_written(self, results, game, source):
        # A zone transition also submits a counter plan when it has no counter events.
        if results == ():
            self.assertEqual(0, game.state.cards[source.object_id].counters.get("+1/+1", 0))
            return False
        self.assertEqual(1, len(results))
        placement, = results
        self.assertEqual(("permanent", source.object_id, "+1/+1", 1, 1, 0, 1),
                         (placement.subject_kind, placement.subject_id, placement.counter_name,
                          placement.requested, placement.placed, placement.before, placement.after))
        self.assertEqual(1, game.state.cards[source.object_id].counters["+1/+1"])
        return True

    def test_bounceartifact_counter_order(self):
        from quorune import counter_placement, return_to_hand

        native, game, source, target = self._entry_pending(422162)
        transitions = []
        commit = return_to_hand.commit_return_to_owner_hand
        counters = counter_placement.commit_counter_placement_plan

        def capture(label, fn):
            def wrapped(*args, **kwargs):
                result = fn(*args, **kwargs)
                if label == "counter" and not self._entry_source_counter_written(result, game, source):
                    return result
                transitions.append((label, game.state.cards[target.object_id].zone,
                                    game.state.cards[source.object_id].counters.get("+1/+1", 0),
                                    game.state.pending_decision is None))
                return result
            return wrapped

        with patch.object(return_to_hand, commit.__name__, capture("return", commit)), \
                patch.object(counter_placement, counters.__name__, capture("counter", counters)):
            self._entry_finish(native, game, source, target, 1)
        self.assertEqual([("return", "hand", 0, True), ("counter", "hand", 1, True)], transitions)
        self.assertEqual([3, 2], [game.engine._numeric_stat(source.object_id, stat)
                                  for stat in ("power", "toughness")])

    def test_bounceartifact_counter_modifiers(self):
        for i, (modifier, expected) in enumerate((("Solemnity", 0), ("Doubling Season", 2))):
            with self.subTest(modifier=modifier):
                native, game, source, target = entry_game(self, 422163 + i)
                native.add(game.engine, modifier)
                enter(native, game, source)
                announce(native, game, target)
                self.assertEqual([target.ref], game.state.stack[-1].targets)
                self._entry_finish(native, game, source, target, expected)

    def test_bounceartifact_responder_and_replay(self):
        native, game, source, target = entry_game(self, 422165)
        enter(native, game, source)
        command = {"action_id": "choose", "targets": [target.ref]}
        for actor in ("pilot:B", "spectator"):
            self._entry_denied(game, actor, command)
        for unexpected in ({"source": target.ref}, {"state_version": -1}):
            self._entry_denied(game, "pilot:A", {**command, **unexpected})
        game = native.replay(game, load=True)
        announce(native, game, target)
        self._entry_denied(game, "pilot:A", command)
        self._entry_finish(native, game, source, target, 1)
        native.replay(game)

    def test_bounceartifact_replacement_resume(self):
        native, game, source, target = self._entry_replacement(422166)
        game = native.replay(game, load=True)
        options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        self._entry_denied(game, "pilot:B", {"action_id": "choose", "replacement": options[0]["id"],
                                             "last_known_types": ["creature"]})
        self._entry_answer(native, game, source, target, decline=False)
        native.replay(game)

    def test_bounceartifact_reconnect(self):
        native, game, source, target = entry_game(self, 422167, owner="B", commander=True)
        enter(native, game, source)
        for actor, kind in (("A", "semantic.target"), ("B", "replacement.order")):
            game = native.replay(game, load=True)
            self.assertEqual(["pilot:" + actor], game.pending_principals())
            for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
                decision = game.packet(principal, full=True)["decision"]
                if principal == "pilot:" + actor:
                    self.assertEqual(kind, decision["kind"])
                else:
                    self.assertIsNone(decision)
            if actor == "A":
                announce(native, game, target)
                self.assertEqual("replacement.order", native.resolve(game).kind)
        self._entry_answer(native, game, source, target, decline=True)
        native.replay(game)

    def _entry_views(self, game, epoch):
        return {
            actor: game.packet(actor, full=True, cursor_key=f"{epoch}:{actor}")
            for actor in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator")
        }

    def _entry_observation(self, game, epoch):
        return deepcopy((
            authoritative_state_hash(game.state), checkpoint_envelope(game.state),
            game.state.events, game.state.stack, game.state.pending_trigger_batches,
            game.state.pending_decision, game.pending_principals(),
            game.commands, game.decisions, self._entry_views(game, epoch),
        ))

    def _entry_fault_start(self, seed):
        native, game, source, target = entry_game(self, seed, owner="B")
        secret = native.add(game.engine, "Counterspell", seat="D", zone="hand", ref="private-response")
        enter(native, game, source)
        before_choice = self._entry_views(game, "offered")
        self._entry_denied(game, "pilot:D", {"action_id": "choose", "targets": [target.ref]})
        after_refusal = self._entry_views(game, "denied")
        self.assertEqual(before_choice, after_refusal)
        announce(native, game, target)
        for _ in range(len(game.engine.active_seats) - 1):
            scenario.accepted_action(self, game.act, game.pending_principals()[0], {"action_id": "pass"})
        return native, game, source, target, secret

    def _entry_fault(self, prepared, *, after_counter, compare=False):
        from quorune import counter_placement, return_to_hand
        from quorune.record import capability_id

        class EntryWriteFault(RuntimeError):
            pass

        native, game, source, target, secret = prepared
        principal, = game.pending_principals()
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.assertEqual("battlefield", game.state.cards[target.object_id].zone)
        self.assertNotIn("+1/+1", game.state.cards[source.object_id].counters)
        command = {"action_id": "pass"}
        command_count = len(game.commands)
        original_id = capability_id(game.engine.permissions.capability_for(principal).token)
        if compare:
            control = native.replay(game, load=True)
            # Loading reissues the pending grant. Verify both IDs against their own grants.
            control_id = capability_id(control.engine.permissions.capability_for(principal).token)
            self.assertNotEqual(original_id, control_id)
            scenario.accepted_action(self, control.act, principal, command)
            self.assertEqual(command_count + 1, len(control.commands))
            self.assertEqual(control_id, control.commands[-1]["capability_id"])
            self._entry_finish(native, control, source, target, 1)
            native.replay(control)
        owner, symbol = ((counter_placement, "commit_counter_placement_plan") if after_counter
                         else (return_to_hand, "commit_return_to_owner_hand"))
        commit = getattr(owner, symbol)
        hits = []
        sentinel = EntryWriteFault(symbol)

        def after_write(*args, **kwargs):
            result = commit(*args, **kwargs)
            if after_counter and not self._entry_source_counter_written(result, game, source):
                return result
            hits.append(symbol)
            self.assertEqual("hand", game.state.cards[target.object_id].zone)
            self.assertIn(target.object_id, game.state.players["B"].zones["hand"])
            self.assertFalse(any(target.object_id in player.zones["battlefield"]
                                 for player in game.state.players.values()))
            self.assertEqual(int(after_counter), game.state.cards[source.object_id].counters.get("+1/+1", 0))
            raise sentinel

        before = self._entry_observation(game, "before")
        with patch.object(owner, symbol, after_write), self.assertRaises(EntryWriteFault) as caught:
            game.act(principal, command)
        self.assertIs(sentinel, caught.exception)
        self.assertEqual([symbol], hits)
        self.assertEqual(before, self._entry_observation(game, "restored"))
        self.assertEqual(original_id, capability_id(game.engine.permissions.capability_for(principal).token))
        scenario.accepted_action(self, game.act, principal, command)
        self.assertEqual(command_count + 1, len(game.commands))
        self.assertEqual(original_id, game.commands[-1]["capability_id"])
        self._entry_finish(native, game, source, target, 1)
        if compare:
            self.assertEqual(authoritative_state_hash(control.state), authoritative_state_hash(game.state))
            self.assertEqual(control.commands[:-1], game.commands[:-1])
            self.assertEqual({**control.commands[-1], "capability_id": original_id}, game.commands[-1])
        resumed = native.replay(game, load=True)
        for current, label in ((game, "committed"), (resumed, "resumed")):
            views = self._entry_views(current, label)
            self.assertIn(secret.ref, str(views["pilot:D"]))
            for actor, packet in views.items():
                if actor != "pilot:D":
                    self.assertNotIn(secret.ref, str(packet))
                self.assertNotIn(secret.object_id, str(packet))
            self.assertIn(target.object_id, current.state.players["B"].zones["hand"])
        return authoritative_state_hash(game.state)

    def test_bounceartifact_privacy_rollback_replay(self):
        self._entry_fault(self._entry_fault_start(422170), after_counter=False, compare=True)

    def test_bounceartifact_rollback_after_return(self):
        self._entry_fault(self._entry_fault_start(422171), after_counter=False)

    def test_bounceartifact_rollback_after_counter(self):
        self._entry_fault(self._entry_fault_start(422172), after_counter=True)

    def test_bounceartifact_mutation_owner_reached_and_restored(self):
        # Preserve the game identity and command prefix across both independent faults.
        prepared = self._entry_fault_start(422173)
        native, game, source, target, secret = prepared
        branch = native.replay(game, load=True)
        self.assertEqual(game.commands, branch.commands)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(branch.state))
        after_zone = self._entry_fault(prepared, after_counter=False, compare=True)
        after_counter = self._entry_fault(
            (native, branch, source, target, secret), after_counter=True, compare=True,
        )
        self.assertEqual(after_zone, after_counter)

    def test_entry_return_choice_uses_owner_hand_and_replays(self):
        session = self.session(121069, players=4)
        engine = session.engine
        engine.state.active_player = "A"
        source = self.add_card(
            engine,
            seat="A",
            name="Generic Entry Land Return Fixture",
            ref="entry-return-source",
            zone="hand",
        )
        candidate = self.add_card(
            engine,
            seat="B",
            name="Forest",
            ref="entry-return-candidate",
            zone="battlefield",
        )
        engine.change_control(
            candidate.object_id,
            "A",
            reason="entry-return owner-hand witness",
        )
        program = self.register_typed_event_trigger(engine, source)

        engine.move_card(
            source.object_id,
            "battlefield",
            reason="entry-return source entered",
            semantic_events=True,
        )
        engine._stabilize()
        self.assertEqual(program.key, engine.state.stack[-1].semantic_key)
        self.resolve_top(engine)
        self.assertEqual("choice.apnap", engine.state.pending_decision.kind)
        self.assertEqual(["A"], engine.state.pending_decision.actors)
        projected = StateProjector(self.db, engine.state)
        self.assertIsNotNone(projected._decision("pilot:A"))
        for seat in "BCD":
            self.assertIsNone(projected._decision(f"pilot:{seat}"))
        self.assertNotIn(
            candidate.object_id,
            json.dumps(projected._decision("pilot:A"), sort_keys=True),
        )
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"action_id": "choose", "cards": [candidate.ref]},
        )
        self.assertEqual("hand", candidate.zone)
        self.assertEqual("B", candidate.owner)
        self.assertIn(candidate.object_id, engine.state.players["B"].zones["hand"])
        self.assertEqual("battlefield", source.zone)
        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "entry-return-choice")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_entry_return_untapped_basic_land_subtypes_execute(self):
        for index, subtype in enumerate(
            ("Plains", "Island", "Swamp", "Mountain", "Forest")
        ):
            with self.subTest(subtype=subtype):
                session = self.session(121076 + index)
                engine = session.engine
                source = self.add_card(
                    engine,
                    seat="A",
                    name=f"Generic Untapped {subtype} Entry Return Fixture",
                    ref=f"entry-return-{subtype.casefold()}-source",
                    zone="hand",
                )
                candidate = self.add_card(
                    engine,
                    seat="A",
                    name=f"Generic {subtype} Land Witness",
                    ref=f"entry-return-{subtype.casefold()}-candidate",
                    zone="battlefield",
                )
                self.register_typed_event_trigger(engine, source)

                engine.move_card(
                    source.object_id,
                    "battlefield",
                    reason=f"untapped {subtype} entry-return witness",
                    semantic_events=True,
                )
                engine._stabilize()
                self.resolve_top(engine)
                self.assertEqual("choice.apnap", engine.state.pending_decision.kind)
                result = scenario.accepted_action(self, session.act,
                    "pilot:A",
                    {"action_id": "choose", "cards": [candidate.ref]},
                )
                self.assertEqual("hand", candidate.zone)
                self.assertEqual("battlefield", source.zone)

    def test_entry_return_counts_execute_as_many_and_exact_unless(self):
        count_cases = (
            ("One", 1),
            ("Two", 2),
            ("Three", 3),
        )

        def stage(
            *,
            seed: int,
            source_name: str,
            candidate_count: int,
        ):
            session = self.session(seed)
            engine = session.engine
            source = self.add_card(
                engine,
                seat="A",
                name=source_name,
                ref=f"entry-count-source-{seed}",
                zone="hand",
            )
            program = self.register_typed_event_trigger(engine, source)
            candidates = [
                self.add_card(
                    engine,
                    seat="A",
                    name="Generic Entry Dragon Witness",
                    ref=f"entry-count-candidate-{seed}-{index}",
                    zone="battlefield",
                )
                for index in range(candidate_count)
            ]
            engine.move_card(
                source.object_id,
                "battlefield",
                reason="entry return fixed-count witness",
                semantic_events=True,
            )
            engine._stabilize()
            self.assertEqual(program.key, engine.state.stack[-1].semantic_key)
            self.resolve_top(engine)
            return session, source, candidates

        seed = 121086
        for count_label, count in count_cases:
            for available in (max(0, count - 1), count + 1):
                with self.subTest(
                    count=count,
                    available=available,
                    payment="as-many-as-possible",
                ):
                    session, source, candidates = stage(
                        seed=seed,
                        source_name=(
                            f"Generic {count_label} Creature Entry Return Fixture"
                        ),
                        candidate_count=available,
                    )
                    seed += 1
                    selected = candidates[: min(count, available)]
                    if selected:
                        decision = StateProjector(
                            self.db, session.engine.state
                        )._decision("pilot:A")
                        self.assertEqual(len(selected), decision["ctx"]["count"])
                        returned = scenario.accepted_action(self, session.act,
                            "pilot:A",
                            {
                                "action_id": "choose",
                                "cards": [card.ref for card in selected],
                            },
                        )
                    else:
                        self.assertIsNone(session.engine.state.pending_decision)
                    self.assertEqual("battlefield", source.zone)
                    self.assertTrue(all(card.zone == "hand" for card in selected))
                    self.assertTrue(
                        all(
                            card.zone == "battlefield"
                            for card in candidates[len(selected) :]
                        )
                    )

            for available in (max(0, count - 1), count):
                with self.subTest(
                    count=count,
                    available=available,
                    payment="exact-unless",
                ):
                    session, source, candidates = stage(
                        seed=seed,
                        source_name=(
                            f"Generic {count_label} Creature Entry Unless Fixture"
                        ),
                        candidate_count=available,
                    )
                    seed += 1
                    if available == count:
                        self.assertEqual("semantic.choice", session.engine.state.pending_decision.kind)
                        selected_return = scenario.accepted_action(self, session.act,
                            "pilot:A",
                            {"action_id": "choose", "choice": "return"},
                        )
                        returned = scenario.accepted_action(self, session.act,
                            "pilot:A",
                            {
                                "action_id": "choose",
                                "cards": [card.ref for card in candidates],
                            },
                        )
                        self.assertEqual("battlefield", source.zone)
                        self.assertTrue(
                            all(card.zone == "hand" for card in candidates)
                        )
                    else:
                        self.assertNotIn(
                            getattr(session.engine.state.pending_decision, "kind", None),
                            {"semantic.choice", "choice.apnap"},
                        )
                        self.assertEqual("graveyard", source.zone)
                        self.assertTrue(
                            all(
                                card.zone == "battlefield"
                                for card in candidates
                            )
                        )

    def test_entry_return_choice_revalidates_and_rolls_back(self):
        session = self.session(121075)
        engine = session.engine
        source = self.add_card(
            engine,
            seat="A",
            name="Generic Entry Creature Return Fixture",
            ref="entry-return-stale-source",
            zone="hand",
        )
        candidate = self.add_card(
            engine,
            seat="A",
            name="Generic Entry Dragon Witness",
            ref="entry-return-stale-candidate",
            zone="battlefield",
        )
        self.register_typed_event_trigger(engine, source)
        engine.move_card(
            source.object_id,
            "battlefield",
            reason="entry return stale source entered",
            semantic_events=True,
        )
        engine._stabilize()
        self.resolve_top(engine)
        self.assertEqual("choice.apnap", engine.state.pending_decision.kind)
        engine.move_card(candidate.object_id, "graveyard", log=False)
        expected_hash = authoritative_state_hash(engine.state)
        rejected = scenario.rejected_action_without_message(self, session.act,
            "pilot:A",
            {"action_id": "choose", "cards": [candidate.ref]},
        )
        self.assertEqual(expected_hash, authoritative_state_hash(engine.state))
        self.assertEqual("graveyard", candidate.zone)
        self.assertEqual("battlefield", source.zone)

    def test_entry_return_unless_branch_and_ability_removal(self):
        for seed, selection, expected_source_zone, expected_candidate_zone in (
            (121070, "sacrifice", "graveyard", "battlefield"),
            (121071, "return", "battlefield", "hand"),
        ):
            with self.subTest(selection=selection):
                session = self.session(seed)
                engine = session.engine
                source = self.add_card(
                    engine,
                    seat="A",
                    name="Generic Entry Unless Return Fixture",
                    ref=f"entry-unless-source-{selection}",
                    zone="hand",
                )
                candidate = self.add_card(
                    engine,
                    seat="A",
                    name="Generic Entry Dragon Witness",
                    ref=f"entry-unless-candidate-{selection}",
                    zone="battlefield",
                )
                self.register_typed_event_trigger(engine, source)
                engine.move_card(
                    source.object_id,
                    "battlefield",
                    reason="entry unless return source entered",
                    semantic_events=True,
                )
                engine._stabilize()
                self.resolve_top(engine)
                chosen = scenario.accepted_action(self, session.act,
                    "pilot:A",
                    {"action_id": "choose", "choice": selection},
                )
                if selection == "return":
                    returned = scenario.accepted_action(self, session.act,
                        "pilot:A",
                        {"action_id": "choose", "cards": [candidate.ref]},
                    )
                self.assertEqual(expected_source_zone, source.zone)
                self.assertEqual(expected_candidate_zone, candidate.zone)

        fallback_session = self.session(121072)
        fallback_engine = fallback_session.engine
        fallback = self.add_card(
            fallback_engine,
            seat="A",
            name="Generic Entry Unless Return Fixture",
            ref="entry-unless-no-payment",
            zone="hand",
        )
        self.register_typed_event_trigger(fallback_engine, fallback)
        fallback_engine.move_card(
            fallback.object_id,
            "battlefield",
            reason="entry unless unavailable return",
            semantic_events=True,
        )
        fallback_engine._stabilize()
        self.resolve_top(fallback_engine)
        self.assertNotIn(
            getattr(fallback_engine.state.pending_decision, "kind", None),
            {"semantic.choice", "choice.apnap"},
        )
        self.assertEqual("graveyard", fallback.zone)

        removed_session = self.session(121073)
        removed_engine = removed_session.engine
        removed = self.add_card(
            removed_engine,
            seat="A",
            name="Generic Entry Creature Return Fixture",
            ref="entry-return-removed",
            zone="hand",
        )
        self.register_typed_event_trigger(removed_engine, removed)
        commit_continuous_effect(
            removed_engine.state,
            ContinuousEffect(
                effect_id="fixture:remove-entry-return",
                source_id="fixture:remove-entry-return-owner",
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=removed_engine._next_zone_timestamp(),
                operations=(ContinuousOperation("remove_all_abilities"),),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                applies=ObjectQuerySpec(
                    zones=("battlefield",),
                    types_all=("creature",),
                ),
                locked_objects=(
                    ContinuousObjectIdentity(
                        object_id=removed.object_id,
                        logical_object_id=(
                            f"{removed.object_id}@{removed.zone_change_counter + 1}"
                        ),
                    ),
                ),
            ),
        )
        removed_engine.move_card(
            removed.object_id,
            "battlefield",
            reason="entry return removed ability witness",
            semantic_events=True,
        )
        removed_engine._stabilize()
        self.assertFalse(removed_engine.state.stack)

    def test_external_entry_self_returns_batch_in_apnap_order(self):
        session = self.session(121074, players=4)
        engine = session.engine
        engine.state.active_player = "A"
        controlled_source = self.add_card(
            engine,
            seat="A",
            name="Generic Controlled Subtype Entry Return Fixture",
            ref="entry-return-controlled-source",
            zone="battlefield",
        )
        other_source = self.add_card(
            engine,
            seat="B",
            name="Generic Other Entry Return Fixture",
            ref="entry-return-other-source",
            zone="battlefield",
        )
        controlled_program = self.register_typed_event_trigger(
            engine, controlled_source
        )
        other_program = self.register_typed_event_trigger(engine, other_source)
        dragon = self.add_card(
            engine,
            seat="A",
            name="Generic Entry Dragon Witness",
            ref="entry-return-dragon",
            zone="hand",
        )
        engine.move_card(
            dragon.object_id,
            "battlefield",
            reason="external entry return Dragon witness",
            semantic_events=True,
        )
        engine._stabilize()
        self.assertEqual(
            {controlled_program.key, other_program.key},
            {item.semantic_key for item in engine.state.stack},
        )
        self.assertEqual("B", engine.state.stack[-1].controller)
        self.resolve_top(engine)
        self.assertEqual("hand", other_source.zone)
        self.resolve_top(engine)
        self.assertEqual("hand", controlled_source.zone)
        self.assertEqual("battlefield", dragon.zone)

    def test_external_entry_self_return_uses_source_incarnation(self):
        for reenter in (False, True):
            with self.subTest(reenter=reenter):
                session = self.session(121081 + int(reenter))
                engine = session.engine
                source = self.add_card(
                    engine,
                    seat="A",
                    name="Generic Controlled Subtype Entry Return Fixture",
                    ref=f"external-entry-incarnation-{int(reenter)}",
                    zone="battlefield",
                )
                program = self.register_typed_event_trigger(engine, source)
                dragon = self.add_card(
                    engine,
                    seat="A",
                    name="Generic Entry Dragon Witness",
                    ref=f"external-entry-dragon-{int(reenter)}",
                    zone="hand",
                )
                engine.move_card(
                    dragon.object_id,
                    "battlefield",
                    reason="external entry incarnation witness",
                    semantic_events=True,
                )
                engine._stabilize()
                item = next(
                    value
                    for value in engine.state.stack
                    if value.semantic_key == program.key
                )
                source_incarnation = item.context["source_logical_object_id"]

                engine.move_card(
                    source.object_id,
                    "graveyard",
                    reason="external entry source left before resolution",
                    semantic_events=False,
                )
                if reenter:
                    engine.move_card(
                        source.object_id,
                        "battlefield",
                        reason="external entry source reentered before resolution",
                        semantic_events=False,
                    )
                    self.assertNotEqual(
                        source_incarnation,
                        source.logical_object_id,
                    )

                self.resolve_top(engine)

                self.assertEqual(
                    "battlefield" if reenter else "graveyard",
                    source.zone,
                )
                self.assertEqual("battlefield", dragon.zone)

    def test_entry_return_unless_sacrifice_uses_source_incarnation(self):
        for reenter in (False, True):
            with self.subTest(reenter=reenter):
                session = self.session(121083 + int(reenter))
                engine = session.engine
                source = self.add_card(
                    engine,
                    seat="A",
                    name="Generic Entry Unless Return Fixture",
                    ref=f"entry-unless-incarnation-{int(reenter)}",
                    zone="hand",
                )
                program = self.register_typed_event_trigger(engine, source)
                engine.move_card(
                    source.object_id,
                    "battlefield",
                    reason="entry unless incarnation witness",
                    semantic_events=True,
                )
                engine._stabilize()
                item = next(
                    value
                    for value in engine.state.stack
                    if value.semantic_key == program.key
                )
                source_incarnation = item.context["source_logical_object_id"]
                engine.move_card(
                    source.object_id,
                    "graveyard",
                    reason="entry unless source left before resolution",
                    semantic_events=False,
                )
                if reenter:
                    engine.move_card(
                        source.object_id,
                        "battlefield",
                        reason="entry unless source reentered before resolution",
                        semantic_events=False,
                    )
                    self.assertNotEqual(
                        source_incarnation,
                        source.logical_object_id,
                    )

                self.resolve_top(engine)
                if reenter:
                    self.assertEqual("semantic.choice", engine.state.pending_decision.kind)
                    result = scenario.accepted_action(self, session.act,
                        "pilot:A",
                        {"action_id": "choose", "choice": "sacrifice"},
                    )
                else:
                    self.assertNotIn(
                        getattr(engine.state.pending_decision, "kind", None),
                        {"semantic.choice", "choice.apnap"},
                    )
                self.assertEqual(
                    "battlefield" if reenter else "graveyard",
                    source.zone,
                )

    def test_reentered_source_remains_excluded_from_another_return_payment(self):
        """Replay one archived physical-reference exclusion."""
        session = self.session(121085)
        engine = session.engine
        source = self.add_card(
            engine,
            seat="A",
            name="Generic Entry Unless Return Fixture",
            ref="entry-unless-another-incarnation",
            zone="hand",
        )
        program = self.register_typed_event_trigger(engine, source)
        legacy_effects = deepcopy(program.effects)
        self.assertEqual(1, legacy_effects[0].pop("entry_return_payment_version"))
        legacy_choice = legacy_effects[0]["then_by_choice"]["return"][0]
        self.assertEqual("$source.zone_object", legacy_choice["exclude_ref"])
        legacy_choice["exclude_ref"] = "$source"
        program = replace(program, effects=legacy_effects)
        engine.semantics.put(program)
        engine.move_card(
            source.object_id,
            "battlefield",
            reason="entry unless another exclusion witness",
            semantic_events=True,
        )
        engine._stabilize()
        item = next(
            value for value in engine.state.stack if value.semantic_key == program.key
        )
        old_incarnation = item.context["source_logical_object_id"]
        engine.move_card(
            source.object_id,
            "graveyard",
            reason="another source left before resolution",
            semantic_events=False,
        )
        engine.move_card(
            source.object_id,
            "battlefield",
            reason="another source reentered before resolution",
            semantic_events=False,
        )
        self.assertNotEqual(old_incarnation, source.logical_object_id)

        self.resolve_top(engine)
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        selected_return = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"action_id": "choose", "choice": "return"},
        )
        self.assertNotEqual(
            "choice.apnap",
            getattr(engine.state.pending_decision, "kind", None),
        )
        self.assertEqual("battlefield", source.zone)
        replay = assert_saved_fixture_replay(self, session, "legacy-entry-return-exclusion")
        self.assertEqual(authoritative_state_hash(engine.state), replay["final_state_hash"])


if __name__ == "__main__":
    unittest.main()
