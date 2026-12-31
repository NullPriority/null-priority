"""A legal target's owner chooses its library position during the original resolution."""
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from fixture_db_support import write_fixture_card_subset
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.public_zone_moves import OWNER_LIBRARY_POSITION_CAPABILITY
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.die_roll_occurrence import plan_fixed_die_roll
from quorune.rules.random_selection import roll_fixed_die
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


class OwnerLibraryPositionChoiceTests(InheritedNativeFixture, unittest.TestCase):
    spell = "Trial Ordered Return"
    followup = "Trial Ordered Insight"
    body = "Trial Refuge Creature"
    bounce = "Trial Trail Retreat"
    basic = "Generic Bound Plains"
    spell_mana = {"C": 1, "U": 1}

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "owner-library-position.sqlite3"
        fixture = ROOT / "tests/fixtures"
        build_fixture_database([
            fixture / "bound-effect-program-cards.json",
            fixture / "source-counter-reflexive-cards.json",
            fixture / "source-optional-creature-unblockable-cards.json",
            fixture / "owner-library-position-cards.json",
            write_fixture_card_subset(fixture, path.parent, "pinned-ci-backfill-part-01-cards.json", {cls.plan}),
            write_fixture_card_subset(fixture, path.parent, "mandatory-single-stack-target-change-cards.json",
                                      {"Tolarian Terror"}),
            write_fixture_card_subset(fixture, path.parent, "apnap-composed-departures-cards.json",
                                      {"Dreamtail Heron"}),
            write_fixture_card_subset(fixture, path.parent, "ability-source-counter-cards.json", {"Sol Ring"}),
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        name = "Generic Bound Commander"
        cls.deck = DeckDefinition("Owner library placement", [
            DeckEntry(name, 1, "commander"), DeckEntry(cls.basic, 30),
        ], [name])

    plan = "Plan for All Outcomes"

    def _plan_scene(self, seed, *, victim=None, source_zone="hand", include_spell=False):
        game = self.session(seed)
        source = self.add(game.engine, self.plan, zone=source_zone)
        if victim == "commander":
            oid, = game.state.players["C"].zones["command"]
            target = game.engine.move_card(oid, "battlefield", controller="B", log=False)
        else:
            target = self.add(game.engine, victim or self.body, seat="C", ref="BORROWED")
            game.engine.change_control(target.object_id, "B")
        if victim == "Tolarian Terror":
            self.assert_closed(game, target)
        self.add(game.engine, self.basic, ref="LAND")
        self.add(game.engine, self.body, seat="D", ref="ALTERNATE")
        self.add(game.engine, self.bounce, seat="B", zone="hand", ref="SECRET")
        if include_spell:
            self.add(game.engine, "Sol Ring", zone="hand", ref="FOLLOWUP")
        game.state.config.semantic_policy = "trusted_only"
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 4, "U": 1})
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        return game, source, target

    def _plan_entry(self, game, source):
        self.cast_for(game, "A", source)
        spell, = game.state.stack
        self.assertEqual([], spell.targets)
        pending = self.resolve(game)
        self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)

    def _plan_target(self, seed, **options):
        game, source, target = self._plan_scene(seed, **options)
        self._plan_entry(game, source)
        self.target(game, "A", [target.ref])
        entry = game.state.stack[0]
        self.assertEqual((source.object_id, [target.ref]), (entry.source_object_id, entry.targets))
        return game, source, target

    def _position(self, game, seat="C", position="top"):
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", [seat]), (pending.kind, pending.actors))
        scenario.accepted_action(self, game.act, "pilot:" + seat, {"action_id": "choose", "choice": position})

    def test_ordinalempower_source_and_spans(self):
        record = self.db.lookup(self.plan)
        self.assertEqual("7fd2cac5-cd29-4a47-9e89-9c6be39a0b67", record.oracle_id)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        entry, cast, surveil, draw = ir.faces[0].nodes
        for node, line in zip((entry, cast), record.oracle_text.splitlines(), strict=True):
            self.assertEqual(line, record.oracle_text[node.span.start:node.span.end])
            self.assertEqual(line, node.text)
        self.assertEqual(("permanent.enter.self", "spell.cast", "activate", "activate"),
                         (entry.event, cast.event, surveil.event, draw.event))
        self.assertIsNone(cast.target_schema)
        self.assertIn(OWNER_LIBRARY_POSITION_CAPABILITY, entry.capability_dependencies)
        self.assertNotIn(OWNER_LIBRARY_POSITION_CAPABILITY, cast.capability_dependencies)
        self.assertNotIn("keyword_action.empower_jace.fixed_amount", entry.capability_dependencies)
        self.assertIn("keyword_action.empower_jace.fixed_amount", cast.capability_dependencies)

    def test_ordinalempower_neighbors_and_wire_denial(self):
        from quorune.compiler.owner_library_position_templates import owner_library_position_entry_node
        from quorune.compiler.ir_model import SourceSpan

        line = self.db.lookup(self.plan).oracle_text.splitlines()[0]
        residuals = []

        def lower(text, registry=None):
            return owner_library_position_entry_node(
                node_id="front:n1", line=text, material_line=text, span=SourceSpan(0, len(text), 1),
                card_name=self.plan, capability_registry=registry, capability_profile="commander_review",
                residuals=residuals,
            )

        for old, new in (("owner", "controller"), ("up to one", "two"), ("other ", ""),
                         ("nonland ", ""), ("this enchantment", "another enchantment"),
                         ("their library", "your library")):
            with self.subTest(neighbor=new, original=old):
                self.assertIsNone(lower(line.replace(old, new), self.registry))
        self.assertIsNone(lower(line + " Draw a card.", self.registry))
        self.assertFalse(lower(line).exact)
        self.assertIn("capability:" + OWNER_LIBRARY_POSITION_CAPABILITY, residuals[-1].blockers)
        self.assertTrue(lower(line, self.registry).exact)

    def test_ordinalempower_malformed_descriptors(self):
        from quorune.rules.owner_library_position_shapes import (
            owner_library_position_entry, owner_library_position_node_capabilities,
        )
        effects, schema, coverage = owner_library_position_entry()
        leaf, = effects

        def required(effect=leaf, target=schema):
            return owner_library_position_node_capabilities(
                effects=(effect,), target_schema=target, mechanic_ids=coverage)

        self.assertIn("resolution.target_owner_information", required())
        self.assertEqual({"zones": ["battlefield"], "categories": ["permanent"], "types_none": ["land"],
                          "up_to": 1, "source_exclusion": True}, schema)
        for change in ({"up_to": True}, {"up_to": 2}, {"count": 1}, {"source_exclusion": 1},
                       {"types_none": []}, {"zones": ["stack"]}):
            with self.subTest(schema=change):
                self.assertFalse(required(target={**schema, **change}))
        for effect_index, change in enumerate(({"player": "$controller"}, {"card": "$target.1"}, {"schema_version": True},
                       {"player": {**leaf["player"], "index": False}}, {"amount": 1})):
            with self.subTest(effect_index=effect_index):
                self.assertFalse(required(effect={**leaf, **change}))

    def test_ordinalempower_cast_and_entry(self):
        game, source, victim = self._plan_target(58101, include_spell=True)
        self._position(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(victim.object_id, game.state.players["C"].zones["library"][-1])
        self.assertFalse(any(c.is_token for c in game.state.cards.values()))
        self.replay(game)
        # Casting the enchantment consumed A's first noncreature spell this turn.
        from test_loyalty_spell_results import FixedLoyaltySpellResultTests

        FixedLoyaltySpellResultTests.next_turn(self, game, "A")
        self.prepare(game, mana={"C": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", game.state.cards["fixture:FOLLOWUP"])
        spell, trigger = game.state.stack
        self.assertEqual(("spell.cast", [], source.object_id),
                         (trigger.context["event"], trigger.targets, trigger.source_object_id))
        self.assertEqual("fixture:FOLLOWUP", spell.card_object_id)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([("A", 1)], self._loyalty(game))
        self.replay(game)

    def test_ordinalempower_optional_zero_target(self):
        game, source, victim = self._plan_scene(58102)
        self._plan_entry(game, source)
        self.target(game, "A", [])
        trigger, = game.state.stack
        self.assertEqual([], trigger.targets)
        from quorune.rules.owner_library_position_shapes import owner_library_entry_declined

        raw, = game.engine.semantics.get(trigger.semantic_key).effects
        context = {**trigger.context, "currently_resolving": True, "targets_revalidated": True}
        self.assertTrue(owner_library_entry_declined(game.engine, replace(trigger, context=context), raw))
        for changed in ({"target_groups": {"target": [victim.ref]}},
                        {"target_snapshots": {victim.ref: game.engine._target_snapshot(victim.ref)}},
                        {"targets_revalidated": False}, {"copied_from_stack": trigger.ref}):
            with self.subTest(forged=tuple(changed)):
                forged = replace(trigger, context={**context, **changed})
                self.assertFalse(owner_library_entry_declined(game.engine, forged, raw))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[victim.object_id].zone)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_ordinalempower_other_nonland_filter(self):
        game, source, victim = self._plan_scene(58103)
        self._plan_entry(game, source)
        for target_set_index, refs in enumerate(([game.state.cards[source.object_id].ref], ["LAND"], ["SECRET"], [victim.ref, "ALTERNATE"])):
            with self.subTest(target_set_index=target_set_index):
                assert_rejected_action_preserves_state_hash(
                    self, game, "pilot:A", {"action_id": "choose", "targets": refs})
        self.target(game, "A", [victim.ref])
        self._position(game)
        self.assertIsNone(self.resolve(game))

    def test_ordinalempower_owner_top_and_bottom(self):
        for index, position in enumerate(("top", "bottom")):
            with self.subTest(position=position):
                game, _, victim = self._plan_target(58104 + index)
                library = tuple(game.state.players["C"].zones["library"])
                self._position(game, position=position)
                self.assertIsNone(self.resolve(game))
                expected = (*library, victim.object_id) if position == "top" else (victim.object_id, *library)
                self.assertEqual(expected, tuple(game.state.players["C"].zones["library"]))
                self.replay(game, load=True)

    def test_ordinalempower_authority_and_privacy(self):
        game, _, _ = self._plan_target(58106)
        self.assertEqual(["C"], self.resolve(game).actors)
        for seat in ("A", "B", "D"):
            packet = game.packet("pilot:" + seat, full=True)
            self.assertIsNone(packet["decision"])
            assert_rejected_action_preserves_state_hash(
                self, game, "pilot:" + seat, {"action_id": "choose", "choice": "top"})
        packet = game.packet("pilot:C", full=True)
        self.assertNotIn("SECRET", json.dumps(packet))
        action, = packet["decision"]["legal_actions"]
        self.assertEqual(["top", "bottom"], action["choice_schema"]["legal_values"])
        self._position(game)
        self.assertIsNone(self.resolve(game))

    def test_ordinalempower_exchanged_control(self):
        game, source, target = self._plan_target(58107)
        game.engine.change_control(target.object_id, "D")
        game.engine.change_control(source.object_id, "C")
        self.checkpoint(game)
        self.assertEqual("A", game.state.stack[-1].controller)
        self._position(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(target.object_id, game.state.players["C"].zones["library"][-1])
        self.replay(game)

    def test_ordinalempower_stale_target_and_source(self):
        for blink_target in (True, False):
            with self.subTest(blink_target=blink_target):
                game, source, victim = self._plan_target(58108 + blink_target)
                oid = victim.object_id if blink_target else source.object_id
                old = game.state.cards[oid].logical_object_id
                game.engine.move_card(oid, "exile")
                if blink_target:
                    returned = game.engine.move_card(oid, "battlefield", controller="B")
                    self.assertNotEqual(old, returned.logical_object_id)
                self.checkpoint(game)
                if not blink_target:
                    self._position(game)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield" if blink_target else "library", game.state.cards[victim.object_id].zone)
                self.replay(game)

    def test_ordinalempower_target_illegalation_and_ward(self):
        game, _, target = self._plan_target(58110)
        self.cast_for(game, "B", game.state.cards["fixture:SECRET"], [target.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[target.object_id].zone)
        self.replay(game)
        game, _, ward = self._plan_target(58111, victim="Tolarian Terror")
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        self.assertEqual("ward_counter_unless_pay", pending.payload_by_actor["A"]["operation"])
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "pay": False})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[ward.object_id].zone)
        self.replay(game)

    def test_ordinalempower_noncast_entry_and_blink(self):
        game, source, target = self._plan_scene(58112, source_zone="exile")
        for target_set_index, targets in enumerate(([], [target.ref])):
            with self.subTest(target_set_index=target_set_index):
                old = game.state.cards[source.object_id].logical_object_id
                game.engine.permissions.invalidate_current()
                game.state.pending_decision = None
                entered = game.engine.move_card(source.object_id, "battlefield", controller="A", semantic_events=True)
                self.assertNotEqual(old, entered.logical_object_id)
                self.prepare(game)
                self.checkpoint(game)
                self.target(game, "A", targets)
                if targets:
                    self._position(game)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("library" if targets else "battlefield", game.state.cards[target.object_id].zone)
                self.assertFalse(self._loyalty(game))
                self.replay(game)
                if not targets:
                    game.engine.move_card(source.object_id, "exile")

    def test_ordinalempower_owner_stale_capability(self):
        game, _, target = self._plan_target(58113)
        self.assertEqual(["C"], self.resolve(game).actors)
        original = game.state.cards[target.object_id].logical_object_id
        game.engine.move_card(target.object_id, "exile")
        returned = game.engine.move_card(target.object_id, "battlefield", controller="B")
        self.assertNotEqual(original, returned.logical_object_id)
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:C", {"action_id": "choose", "choice": "top"})
        self.assertEqual("battlefield", game.state.cards[target.object_id].zone)

    def test_ordinalempower_rollback_and_replay(self):
        game, _, target = self._plan_target(58114)
        self.assertEqual(["C"], self.resolve(game).actors)
        game = self.replay(game, load=True)
        for invalid in ("hand", 1, None):
            with self.subTest(invalid=invalid):
                assert_rejected_action_preserves_state_hash(
                    self, game, "pilot:C", {"action_id": "choose", "choice": invalid})
        self.assertEqual("battlefield", game.state.cards[target.object_id].zone)
        self._position(game, position="bottom")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(target.object_id, game.state.players["C"].zones["library"][0])
        self.replay(game)

    def _commander_choice(self, *, decline):
        game, _, target = self._plan_target(58115 + decline, victim="commander")
        library = tuple(game.state.players["C"].zones["library"])
        game = self.replay(game, load=True)
        self._position(game, position="bottom")
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["C"]), (pending.kind, pending.actors))
        rows = game.packet("pilot:C", full=True)["decision"]["ctx"]["options"]
        selected = next(row for row in rows if bool(row.get("decline")) is decline)
        command = {"action_id": "choose", "replacement": selected["id"]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:C", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("library" if decline else "command", game.state.cards[target.object_id].zone)
        self.assertEqual((target.object_id, *library) if decline else library,
                         tuple(game.state.players["C"].zones["library"]))
        self.replay(game)

    def test_ordinalempower_and_commander_replacement(self):
        self._commander_choice(decline=False)

    def test_ordinalempower_replacement_and_choice_replay(self):
        self._commander_choice(decline=True)

    @staticmethod
    def _loyalty(game):
        return sorted((c.controller, c.counters["loyalty"]) for c in game.state.cards.values()
                      if c.zone == "battlefield" and c.is_token and "jace" in game.engine._effective_type_parts(c)[1])

    def _copy_trigger(self, game, targets):
        original = game.state.stack[-1]
        copied = game.engine._copy_stack_item(controller="B", target=original, targets=targets,
                                              target_groups={}, reason="Copy a triggered ability")
        self.assertEqual(original.ref, copied.context["copied_from_stack"])
        self.assertEqual(original.semantic_key, copied.semantic_key)
        self.assertEqual(targets, copied.targets)
        self.checkpoint(game)
        return copied

    def test_ordinalempower_entry_copy_and_retarget(self):
        game, _, victim = self._plan_target(58117)
        self._copy_trigger(game, ["ALTERNATE"])
        self._position(game, seat="D", position="bottom")
        self.assertEqual("fixture:ALTERNATE", game.state.players["D"].zones["library"][0])
        self.assertEqual([victim.ref], game.state.stack[-1].targets)
        self._position(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(victim.object_id, game.state.players["C"].zones["library"][-1])
        self.replay(game)

    def test_ordinalempower_copied_trigger_replay(self):
        game, _, victim = self._plan_target(58118)
        self._copy_trigger(game, [victim.ref])
        self.assertEqual(["C"], self.resolve(game).actors)
        game = self.replay(game, load=True)
        self._position(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(victim.object_id, game.state.players["C"].zones["library"][-1])
        self.assertFalse(game.state.stack)
        self.replay(game)

    def _copy_empower(self, seed):
        game, _, _ = self._plan_scene(seed, source_zone="battlefield", include_spell=True)
        self.cast_for(game, "A", game.state.cards["fixture:FOLLOWUP"])
        trigger = self._copy_trigger(game, [])
        self.assertEqual("spell.cast", trigger.context["event"])
        return game, trigger

    def test_ordinalempower_empower_copy_foreign_controller(self):
        game, _ = self._copy_empower(58119)
        self.resolve_top(game)
        self.assertEqual([("B", 1)], self._loyalty(game))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([("A", 1), ("B", 1)], self._loyalty(game))
        self.replay(game)

    def test_ordinalempower_copy_parent_and_sibling_denial(self):
        from quorune.rules.token_creation_reflexive import bind_empower_jace
        from quorune.rules.owner_library_position_shapes import is_closed_owner_library_position_entry_program

        game, copied = self._copy_empower(58120)
        program = game.engine.semantics.get(copied.semantic_key)
        entry, = [p for p in game.engine.semantics.programs_for_oracle(program.oracle_id)
                  if p.event == "permanent.enter.self"]
        self.assertTrue(is_closed_owner_library_position_entry_program(entry))
        self.assertFalse(is_closed_owner_library_position_entry_program(replace(entry, event=program.event)))
        ctx = {**copied.context, "currently_resolving": True}
        effect, = program.effects
        self.assertEqual(effect, bind_empower_jace(game.engine, replace(copied, context=ctx), effect))
        before = authoritative_state_hash(game.state)
        for forged in (replace(copied, context={**ctx, "copied_from_stack": copied.ref}),
                       replace(copied, context=ctx, semantic_key=entry.key),
                       replace(copied, context=ctx, targets=["ALTERNATE"])):
            with self.assertRaises(ValueError):
                bind_empower_jace(game.engine, forged, effect)
            self.assertEqual(before, authoritative_state_hash(game.state))

    def test_ordinalempower_token_and_composite_movement(self):
        from test_apnap_composed_departures import ApnapCompositionNativeTests

        game, source, victim = self._plan_scene(58121)
        token_ref, = game.engine.create_token("C", name="", copy_of=victim.ref)
        library = tuple(game.state.players["C"].zones["library"])
        self.checkpoint(game)
        self._plan_entry(game, source)
        self.target(game, "A", [token_ref])
        self._position(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(library, tuple(game.state.players["C"].zones["library"]))
        self.assertFalse(any(c.ref == token_ref and c.zone == "battlefield" for c in game.state.cards.values()))
        self.replay(game)

        game = self.session(58122)
        bear = self.add(game.engine, "Grizzly Bears")
        heron = self.add(game.engine, "Dreamtail Heron", zone="hand")
        source = self.add(game.engine, self.plan, zone="hand")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 3, "U": 1})
        ApnapCompositionNativeTests.mutate_bear(self, game, bear, heron)
        self.prepare(game, mana={"C": 3, "U": 1})
        self.checkpoint(game)
        self._plan_entry(game, source)
        self.target(game, "A", [bear.ref])
        self._position(game, seat="A")
        order = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (order.kind, order.actors))
        self.assertEqual("composition_departure_order", game.packet("pilot:A", full=True)["decision"]["ctx"]["operation"])
        game = self.replay(game, load=True)
        command = {"action_id": "choose", "cards": [heron.ref, bear.ref]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({bear.object_id, heron.object_id}, set(game.state.players["A"].zones["library"][-2:]))
        self.replay(game)

    def scene(self, seed, *, spell_name=None):
        game = self.session(seed)
        spell = self.add(game.engine, spell_name or self.spell, zone="hand", ref="CASTING-PLAYER-SPELL")
        target = self.add(game.engine, self.body, seat="C", ref="OWNED-BY-C")
        bounce = self.add(game.engine, self.bounce, seat="B", zone="hand", ref="HIDDEN-RESPONSE")
        game.engine.change_control(target.object_id, "B")
        for card in (spell, bounce):
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana=self.spell_mana)
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        self.cast(game, "A", spell, [target.ref])
        return game, spell, target, bounce

    def test_target_owner_alone_places_the_other_players_permanent_and_replays(self):
        for index, position in enumerate(("top", "bottom")):
            with self.subTest(position=position):
                game, spell, target, bounce = self.scene(4003101 + index)
                before_library = tuple(game.state.players["C"].zones["library"])
                pending = self.resolve(game)
                self.assertEqual(("semantic.choice", ["C"]), (pending.kind, pending.actors))
                action, = game.packet("pilot:C", full=True)["decision"]["legal_actions"]
                self.assertEqual(["top", "bottom"], action["choice_schema"]["legal_values"])
                self.assertNotIn(bounce.ref, json.dumps(game.packet("pilot:C", full=True)))
                self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
                before = authoritative_state_hash(game.state)
                command = {"action_id": "choose", "choice": position}
                for principal in ("pilot:A", "pilot:B", "pilot:D"):
                    self.assertFalse(game.act(principal, command).ok)
                self.assertFalse(game.act("pilot:C", {**command, "choice": "hand"}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                response = scenario.accepted_action(self, game.act, "pilot:C", command)
                self.assertIsNone(self.resolve(game))
                after = tuple(game.state.players["C"].zones["library"])
                expected = (*before_library, target.object_id) if position == "top" else (target.object_id, *before_library)
                self.assertEqual(expected, after)
                self.assertEqual("library", game.state.cards[target.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.replay(game, load=True)

    def test_illegal_target_creates_no_owner_choice(self):
        game, spell, target, bounce = self.scene(4003103)
        before_library = tuple(game.state.players["C"].zones["library"])
        self.cast(game, "B", bounce, [target.ref])
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[target.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertEqual(before_library, tuple(game.state.players["C"].zones["library"]))
        self.replay(game, load=True)

    def test_followup_library_choice_still_belongs_to_the_original_caster(self):
        game, _, target, _ = self.scene(4003104, spell_name=self.followup)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["C"]), (pending.kind, pending.actors))
        placed = scenario.accepted_action(self, game.act, "pilot:C", {"action_id": "choose", "choice": "bottom"})
        self.assertEqual(target.object_id, game.state.players["C"].zones["library"][0])
        self.assertEqual("library", game.state.cards[target.object_id].zone)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        self.assertIsNone(game.packet("pilot:C", full=True)["decision"])
        card_id = game.state.players["A"].zones["library"][-1]
        top = game.state.cards[card_id].ref
        command = {"action_id": "choose", "cards": {"top": [], "graveyard": [top]}}
        self.assertFalse(game.act("pilot:C", command).ok)
        game = self.replay(game, load=True)
        continued = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[card_id].zone)
        self.replay(game, load=True)

    def test_admission_requires_the_target_owner_and_both_fixed_library_positions(self):
        record = self.db.lookup(self.spell)

        def compile_card(card, registry):
            return compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")

        ir = compile_card(record, self.registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIn(OWNER_LIBRARY_POSITION_CAPABILITY, node.capability_dependencies)
        self.assertEqual({"kind": "target_owner_information", "schema_version": 1, "index": 0}, node.effects[0]["player"])
        for text in (record.oracle_text.replace("owner", "controller"),
                     record.oracle_text.replace("their library", "your library"),
                     record.oracle_text + " Rewrite the game."):
            self.assertNotEqual("exact", compile_card(replace(record, oracle_text=text), self.registry).status)
        data = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        cap = next(row for row in data["capabilities"] if row["id"] == OWNER_LIBRARY_POSITION_CAPABILITY)
        cap.update(status="blocked", blockers=["Withdraw the original owner's position choice."])
        review = CapabilityRegistry(data)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        index = build_index(registry_value=data, declaration_source=declarations,
                           discovered_test_ids=set(discover_tests(ROOT).values()))
        review.mark_evidence_verified(validate_capability_evidence_index(index, registry=review))
        self.assertNotEqual("exact", compile_card(record, review).status)
        with patch("quorune.compiler.resolution_effect_templates.owner_library_position_template", return_value=None):
            self.assertNotEqual("exact", compile_card(record, self.registry).status)


class UnderdarkRiftNativeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='underdark-rift.sqlite3',
        sources=(
            'bound-effect-program-cards.json',
            'source-counter-reflexive-cards.json',
            'source-optional-creature-unblockable-cards.json',
            'owner-library-position-cards.json',
        ),
        deck_name='Underdark Rift',
        cleanup_temporary=True,
        cleanup_database=True,
    )

    def scene(self, seed, *, target="Sol Ring", library_limit=None, active="A", mana=5):
        game = self.session(seed)
        source = self.add(game.engine, "Underdark Rift", ref="RIFT")
        response = self.add(game.engine, "Trial Trail Retreat", seat="B", zone="hand", ref="RIFT-PRIVATE")
        if target == "commander":
            object_id, = game.state.players["C"].zones["command"]
            victim = game.engine.move_card(object_id, "battlefield", controller="B", log=False)
        else:
            victim = self.add(game.engine, target, seat="C", ref="RIFT-TARGET")
            if target == "Karn Liberated":
                victim.counters["loyalty"] = 6
            game.engine.change_control(victim.object_id, "B")
        if library_limit is not None:
            for object_id in tuple(game.state.players["C"].zones["library"])[library_limit:]:
                game.engine.move_card(object_id, "graveyard", log=False)
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, actor="A", active=active, mana={"C": mana})
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        return game, source, victim, response

    @staticmethod
    def rolls(game):
        return [event for event in game.state.events if event.code == "die.roll"]

    @staticmethod
    def ability(game, source, *, mana=False):
        ability, = (ability for ability in game.engine._activated_abilities(source)
                    if bool(ability.mana_ability) == mana)
        return f"activate:{source.ref}:{ability.ability_id}"

    def activate(self, game, source, target):
        action_id = self.ability(game, source)
        offers = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertIn(action_id, [offer["id"] for offer in offers])
        result = game.act("pilot:A", {"action_id": action_id, "targets": [target.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.assertEqual(0, game.state.players["A"].mana_pool["C"])
        self.assertEqual([], self.rolls(game))
        item, = game.state.stack
        return item

    def assert_roll(self, game, item):
        event, = self.rolls(game)
        expected = roll_fixed_die(10, seed=game.state.config.seed,
                                  instruction_key=f"{item.ref}|0", seat="A")
        self.assertEqual({"player": "A", "sides": 10, "result": expected, "stack": item.ref},
                         event.details)
        self.assertTrue(set("ABCD") <= set(event.visibility))
        return expected

    def assert_insert(self, game, target, original, result):
        index = max(0, len(original) - result)
        self.assertEqual((*original[:index], target.object_id, *original[index:]),
                         tuple(game.state.players["C"].zones["library"]))
        self.assertEqual("library", game.state.cards[target.object_id].zone)

    def test_rift_pays_and_places_each_legal_type_in_its_owners_library(self):
        scenarios = (("Sol Ring", None), ("Trial Refuge Creature", None),
                     ("Karn Liberated", 1), ("Sol Ring", 0))
        for index, (target, library_limit) in enumerate(scenarios):
            with self.subTest(target=target, library_limit=library_limit):
                game, source, victim, _ = self.scene(367912 + index, target=target, library_limit=library_limit)
                original = tuple(game.state.players["C"].zones["library"])
                item = self.activate(game, source, victim)
                self.assertIsNone(self.resolve(game))
                face = self.assert_roll(game, item)
                self.assert_insert(game, victim, original, face)
                self.replay(game, load=True)
        game, source, _, _ = self.scene(367916, mana=0)
        result = game.act("pilot:A", {"action_id": self.ability(game, source, mana=True)})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(1, game.state.players["A"].mana_pool["C"])
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual([], self.rolls(game))
        self.replay(game, load=True)

    def test_rift_replays_a_commander_replacement_and_preserves_the_original_roll(self):
        for decline in (False, True):
            with self.subTest(decline=decline):
                game, source, victim, response = self.scene(367917, target="commander")
                original = tuple(game.state.players["C"].zones["library"])
                item = self.activate(game, source, victim)
                pending = self.resolve(game)
                self.assertEqual(("replacement.order", ["C"]), (pending.kind, pending.actors))
                face = self.assert_roll(game, item)
                packet = game.packet("pilot:C", full=True)
                self.assertNotIn(response.ref, json.dumps(packet))
                rows = packet["decision"]["ctx"]["options"]
                selected = next(row for row in rows if bool(row.get("decline")) is decline)
                command = {"action_id": "choose", "replacement": selected["id"]}
                assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
                game = self.replay(game, load=True)
                result = scenario.accepted_action(self, game.act, "pilot:C", command)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(face, self.assert_roll(game, item))
                if decline:
                    self.assert_insert(game, victim, original, face)
                else:
                    self.assertEqual("command", game.state.cards[victim.object_id].zone)
                    self.assertEqual(original, tuple(game.state.players["C"].zones["library"]))
                self.replay(game, load=True)

    def test_rift_rejects_wrong_price_timing_or_target_and_skips_an_illegal_resolution(self):
        for kwargs in ({"mana": 4}, {"active": "B"}, {"target": "Generic Bound Plains"}):
            with self.subTest(kwargs=kwargs):
                game, source, victim, _ = self.scene(367918, **kwargs)
                before = authoritative_state_hash(game.state)
                result = scenario.rejected_action(self, game.act, "pilot:A", {"action_id": self.ability(game, source),
                                            "targets": [victim.ref], "pay": "auto"})
                self.assertEqual(before, authoritative_state_hash(game.state))
        game, source, victim, response = self.scene(367919, target="Trial Refuge Creature")
        self.activate(game, source, victim)
        self.cast(game, "B", response, [victim.ref])
        self.resolve_top(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([], self.rolls(game))
        self.assertEqual("hand", game.state.cards[victim.object_id].zone)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)

    def test_rift_exact_authority_rejects_other_costs_timing_and_result_shapes(self):
        record = self.db.lookup("Underdark Rift")
        compile_card = lambda card: compile_oracle_card(
            card, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", compile_card(record).status)
        for old, new in (("{5},", "{4},"), ("Exile this land", "Sacrifice this land"),
                         (" Activate only as a sorcery.", ""), ("a d10", "a d12"),
                         ("its owner's", "its controller's"), ("or planeswalker", "or enchantment")):
            with self.subTest(old=old):
                altered = replace(record, oracle_text=record.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_card(altered).status)
        with patch("quorune.compiler.die_roll_library_depth.die_library_depth_activation",
                   return_value=None):
            self.assertNotEqual("exact", compile_card(record).status)

    def test_fixed_die_plan_preserves_the_unmodified_sample_and_partitions_ignored_rolls(self):
        kwargs = {"seed": 6, "instruction_key": "S7|0", "seat": "A"}
        plain = plan_fixed_die_roll(10, **kwargs)
        self.assertEqual(roll_fixed_die(10, **kwargs), plain.single_result)
        extended = plan_fixed_die_roll(10, **kwargs, extra_rolls=2, ignore_lowest=1)
        self.assertEqual(plain.single_result, extended.samples[0])
        self.assertEqual((min(extended.samples),), extended.ignored_natural_results)
        self.assertEqual(extended.retained_natural_results, extended.results)
        self.assertEqual(extended, plan_fixed_die_roll(10, **kwargs, extra_rolls=2, ignore_lowest=1))
        with self.assertRaises(ValueError):
            _ = extended.single_result

    def test_run_ashore_modal_library_position_and_bounce_replay(self):

        cards = [
            {
                "oracle_id": "fixture:run-ashore",
                "name": "Run Ashore",
                "mana_cost": "{4}{U}{U}", "cmc": 6.0,
                "type_line": "Instant",
                "oracle_text": (
                    "Choose one or both —\n"
                    "• The owner of target nonland permanent puts it on their choice of the top or bottom of their library.\n"
                    "• Return target nonland permanent to its owner's hand."
                ),
                "power": None, "toughness": None, "loyalty": None, "defense": None,
                "colors": ["U"], "color_identity": ["U"], "keywords": [],
                "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"},
                "released_at": "2020-09-25",
            },
            {
                "oracle_id": "fixture:test-run-ashore-creature",
                "name": "Test Run Ashore Creature",
                "mana_cost": "{1}{G}", "cmc": 2.0,
                "type_line": "Creature — Bear",
                "oracle_text": "",
                "power": "2", "toughness": "2", "loyalty": None, "defense": None,
                "colors": ["G"], "color_identity": ["G"], "keywords": [],
                "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"},
                "released_at": "2024-01-01",
            },
        ]
        with TemporaryDirectory() as tmp:
            fixture = Path(tmp) / "run_ashore.json"
            fixture.write_text(json.dumps({
                "schema_version": 1, "source": "Pinned Run Ashore witness", "cards": cards,
            }), encoding="utf-8")
            db_path = Path(tmp) / "run_ashore.sqlite3"
            build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], db_path)
            db = CardDatabase(db_path)
            try:
                rec = db.lookup("Run Ashore", fuzzy=False)
                ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                # Negative: non-choose_owner_library_position with target_owner_information stays rejected in modal.
                from quorune.rules.modal_node_capabilities import fixed_modal_capability_dependencies
                bad_schema = json.loads(json.dumps(ir.faces[0].nodes[0].target_schema))
                bad_schema["modes"]["mode_1"]["effects"][0]["op"] = "draw"
                self.assertEqual((), fixed_modal_capability_dependencies(
                    effects=(), target_schema=bad_schema, mechanics=ir.faces[0].nodes[0].mechanics,
                ))

                saved = (self.db, self.deck)
                try:
                    self.db = db
                    self.deck = DeckDefinition("Run Ashore witness", [
                        DeckEntry("Generic Bound Commander", 1, "commander"),
                        DeckEntry("Generic Bound Plains", 30),
                    ], ["Generic Bound Commander"])
                    for position in ("top", "bottom"):
                        with self.subTest(position=position):
                            s = self.session(94828010 + int(position == "bottom"))
                            spell = self.add(s.engine, "Run Ashore", seat="A", zone="hand", ref="ra-a")
                            tuck = self.add(s.engine, "Test Run Ashore Creature", seat="B", ref="tuck-b")
                            bounce = self.add(s.engine, "Test Run Ashore Creature", seat="C", ref="bounce-c")
                            scenario.prepare_checkpoint(self, s, spell, mana={"C": 4, "U": 2})
                            res = s.act("pilot:A", {
                                "action_id": f"cast:{spell.ref}",
                                "modes": ["mode_1", "mode_2"],
                                "targets": [tuck.ref, bounce.ref],
                                "pay": "auto",
                            })
                            self.assertTrue(res.ok, res.summary)
                            pending = self.resolve(s)
                            self.assertEqual("semantic.choice", pending.kind)
                            self.assertEqual(["B"], pending.actors)
                            # Wrong seat rejected.
                            assert_rejected_action_preserves_state_hash(self, s, "pilot:A", {"action_id": "choose", "choice": position})
                            s = self.replay(s, load=True)
                            res = s.act("pilot:B", {"action_id": "choose", "choice": position})
                            self.assertTrue(res.ok, res.summary)
                            self.assertIsNone(self.resolve(s))
                            lib = s.state.players["B"].zones["library"]
                            self.assertEqual(tuck.object_id, lib[-1] if position == "top" else lib[0])
                            self.assertEqual("hand", s.state.cards[bounce.object_id].zone)
                            self.replay(s, load=True)
                finally:
                    self.db, self.deck = saved
            finally:
                db.close()
