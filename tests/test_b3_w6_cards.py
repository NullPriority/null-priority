"""Focused compiler, guard, behavioral, and replay tests for Batch 3 Wave 6."""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import scenario_protocol_fixture as scenario
from common import ROOT, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.graveyard_return_subtype_draw import (
    DEPENDENCIES as GY_DRAW_DEPS,
    OWN_CREATURE_TARGET,
    ReturnGraveyardCardSubtypeDrawIntent,
    commit_graveyard_return_subtype_draw,
    graveyard_return_subtype_draw_effect,
    graveyard_return_subtype_draw_node_capabilities,
    validate_graveyard_return_subtype_draw,
)
from quorune.rules.half_life_kicked_gain import (
    DEPENDENCIES as HALF_GAIN_DEPS,
    TARGET_OPPONENT,
    apply_half_life_kicked_gain,
    half_life_kicked_gain_effect,
    half_life_kicked_gain_node_capabilities,
    validate_half_life_kicked_gain,
)
from quorune.rules.query_counter_placement import (
    QUERY_COUNTER_OP,
    apply_query_counter_placement,
    query_toughness_counter_placement_effect,
    validate_query_counter_placement,
)
from quorune.object_predicate import ObjectQuerySpec
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown
from capability_registry_support import assert_card_exact_closed_bound

PINNED_DB = resolve_pinned_card_db()


class Batch3Wave6Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b3-w6.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.pinned_db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Bound", [
            DeckEntry("Generic Bound Commander", 1),
            DeckEntry("Generic Bound Body", 29),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    tearDownClass = native_database_teardown(database_attributes=('pinned_db', 'db'))

    def _assert_exact_closed_bound(self, name: str):
        return assert_card_exact_closed_bound(
            self, self.pinned_db, self.registry, self.pinned_db.lookup(name, fuzzy=False),
            compile_card_fn=compile_oracle_card,
            compile_program_fn=compile_best_available_card_program,
            semantic_registry_cls=SemanticRegistry, bind_runtime_fn=bind_card_program_runtime,
            assert_empty_residuals=True, include_name_in_msg=True,
        )

    def test_all_three_wave6_cards_and_chishiro_compile_exact_and_bind(self):
        # 1. Cemetery Recruitment
        _, cem_ir, _ = self._assert_exact_closed_bound("Cemetery Recruitment")
        cem_node = cem_ir.faces[0].nodes[0]
        self.assertEqual("resolve", cem_node.event)
        self.assertEqual((graveyard_return_subtype_draw_effect("zombie"),), cem_node.effects)
        self.assertEqual(OWN_CREATURE_TARGET, cem_node.target_schema)
        for cap in GY_DRAW_DEPS:
            self.assertIn(cap, cem_node.capability_dependencies)

        # 2. Canopy Gargantuan (+ Chishiro regression check)
        _, canopy_ir, _ = self._assert_exact_closed_bound("Canopy Gargantuan")
        step_node = canopy_ir.faces[0].nodes[1]
        self.assertEqual("step.begin", step_node.event)
        self.assertEqual(QUERY_COUNTER_OP, step_node.effects[0]["op"])
        self.assertEqual(2, step_node.effects[0]["query_counter_placement"])
        self.assertEqual("toughness", step_node.effects[0]["per_object_characteristic"])
        self.assertTrue(step_node.effects[0]["exclude_source"])
        self._assert_exact_closed_bound("Chishiro, the Shattered Blade")

        # 3. Blood Tribute
        _, bt_ir, _ = self._assert_exact_closed_bound("Blood Tribute")
        resolve_node = bt_ir.faces[0].nodes[1]
        self.assertEqual("resolve", resolve_node.event)
        self.assertEqual((half_life_kicked_gain_effect(),), resolve_node.effects)
        self.assertEqual(TARGET_OPPONENT, resolve_node.target_schema)
        for cap in HALF_GAIN_DEPS:
            self.assertIn(cap, resolve_node.capability_dependencies)

    def _recruitment_game(self, seed):
        # Keep the older synthetic controls on their own class-level fixture.
        self.db = self.pinned_db
        commander = "Isamaru, Hound of Konda"
        self.deck = DeckDefinition("Graveyard return", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])
        game = self.session(seed)
        spell = self.add(game.engine, "Cemetery Recruitment", zone="hand", ref="return-spell")
        self.assertEqual("07792d72-d5db-41b9-871c-e720e12ce659", spell.oracle_id)
        zombie = self.add(game.engine, "Walking Corpse", zone="graveyard", ref="owned-zombie")
        bear = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="owned-bear")
        return game, spell, zombie, bear

    def test_recruitment_registered_targets(self):
        for paid in (False, True):
            with self.subTest(paid=paid):
                game, spell, zombie, bear = self._recruitment_game(608201 + paid)
                land = self.add(game.engine, "Swamp", zone="graveyard", ref="wrong-kind")
                other = self.add(game.engine, "Walking Corpse", seat="B", zone="graveyard", ref="foreign")
                mana = {"C": 1, "B": 1} if paid else {"B": 1}
                scenario.prepare_checkpoint(self, game, spell, mana=mana)
                command = {"action_id": f"cast:{spell.ref}", "targets": [zombie.ref], "pay": "auto"}
                self.assertNotIn(spell.ref, json.dumps(game.packet("pilot:B", full=True)))
                if not paid:
                    assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
                    self.assertEqual("hand", game.state.cards[spell.object_id].zone)
                    self.assertFalse(game.state.stack)
                    continue
                issued = self.action(game, "A", spell)
                self.assertEqual(command["action_id"], issued["id"])
                self.assertCountEqual([zombie.ref, bear.ref], issued["target_schema"]["legal_refs"])
                assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
                for invalid in ([], [land.ref], [other.ref], [bear.ref, zombie.ref], ["missing"]):
                    assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "targets": invalid})
                self.assertEqual(2, sum(game.state.players["A"].mana_pool.values()))
                scenario.accepted_action(self, game.act, "pilot:A", command)
                item, = game.state.stack
                self.assertEqual([zombie.ref], list(item.targets))
                self.assertFalse(any(game.state.players["A"].mana_pool.values()))
                self.assertEqual("graveyard", game.state.cards[zombie.object_id].zone)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("hand", game.state.cards[zombie.object_id].zone)
                for untouched in (land, bear, other):
                    self.assertEqual("graveyard", game.state.cards[untouched.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.replay(game, load=True)

    def test_recruitment_zombie_draw(self):
        completed = set()
        for index, (branch, recipient) in enumerate((("zombie", "A"), ("bear", None), ("redirect", "B"))):
            with self.subTest(branch=branch):
                game, spell, zombie, bear = self._recruitment_game(608210 + index)
                if branch == "redirect":
                    thief = self.add(game.engine, "Notion Thief", seat="B")
                    self.assert_closed(game, thief)
                target, untouched = (bear, zombie) if branch == "bear" else (zombie, bear)
                old = target.logical_object_id
                scenario.prepare_checkpoint(self, game, spell, mana={"C": 1, "B": 1})
                hands = {s: set(p.zones["hand"]) for s, p in game.state.players.items()}
                libraries = {s: tuple(p.zones["library"]) for s, p in game.state.players.items()}
                self.cast_for(game, "A", spell, [target.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("priority", game.state.pending_decision.kind)
                self.assertFalse(game.state.stack)
                game = self.replay(game, load=True)
                returned = game.state.cards[target.object_id]
                self.assertEqual(("hand", "A"), (returned.zone, returned.owner))
                self.assertNotEqual(old, returned.logical_object_id)
                self.assertEqual("graveyard", game.state.cards[untouched.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                receipt, = (ev for ev in game.state.events if ev.code == "card.return_from_graveyard_to_owner_hand")
                self.assertEqual((target.ref, "A", "hand"),
                                 tuple(receipt.details[k] for k in ("object", "owner", "destination")))
                hands["A"].remove(spell.object_id)
                hands["A"].add(target.object_id)
                if recipient:
                    drawn = libraries[recipient][-1]
                    hands[recipient].add(drawn)
                    libraries[recipient] = libraries[recipient][:-1]
                    ref = game.state.cards[drawn].ref
                    for seat in game.state.players:
                        snapshot = game.packet("pilot:" + seat, full=True)["state"]
                        if seat == recipient:
                            self.assertIn(ref, [c["id"] for c in snapshot["players"][recipient]["hand"]])
                        else:
                            self.assertNotIn("hand", snapshot["players"][recipient])
                            self.assertNotIn(json.dumps(ref), json.dumps(snapshot))
                for seat, player in game.state.players.items():
                    self.assertCountEqual(hands[seat], player.zones["hand"])
                    self.assertEqual(libraries[seat], tuple(player.zones["library"]))
                completed.add((spell.oracle_id, branch, recipient))
        self.assertEqual({("07792d72-d5db-41b9-871c-e720e12ce659", case, actor)
                          for case, actor in (("zombie", "A"), ("bear", None), ("redirect", "B"))}, completed)

    def test_recruitment_retains_announced_identity_and_rejects_malformed_snapshots(self):
        from quorune import return_to_hand
        from quorune.rules.graveyard_card_targets import PUBLIC_GRAVEYARD_RETURN_VERSION
        from quorune.semantic_runtime.context import ReadOnlyHandlerContext, SemanticNodeError
        from quorune.semantic_runtime.return_to_hand_handlers import ReturnGraveyardCardToOwnerHandHandler

        game, spell, zombie, bear = self._recruitment_game(608231)
        scenario.prepare_checkpoint(self, game, spell, mana={"B": 1, "C": 1})
        self.cast_for(game, "A", spell, [zombie.ref])
        item, = game.state.stack
        announced = item.context["target_snapshots"][zombie.ref]
        snapshot = {"ref": zombie.ref, "object_id": zombie.object_id, "zone_change_counter": zombie.zone_change_counter}
        self.assertEqual(announced["object_id"], snapshot["object_id"])
        self.assertEqual(announced["zone_change_counter"], snapshot["zone_change_counter"])
        effect = graveyard_return_subtype_draw_effect("zombie", card=zombie.ref)
        handler = ReturnGraveyardCardToOwnerHandHandler()
        context = ReadOnlyHandlerContext.from_sequences(
            actor="A", default_reason="Subtype return", seats="ABCD", active_seats="ABCD", apnap_order="ABCD",
        )
        before = authoritative_state_hash(game.state)
        with self.assertRaises(ValueError):
            validate_graveyard_return_subtype_draw({**graveyard_return_subtype_draw_effect("zombie"),
                                                    "target_snapshot": snapshot})
        malformed = (
            {**effect, "target_snapshot": None},
            {**effect, "target_snapshot": {**snapshot, "ref": bear.ref}},
            {**effect, "target_snapshot": {**snapshot, "zone_change_counter": True}},
            {**effect, "target_snapshot": snapshot, "extra": True},
            {**effect, "graveyard_return_subtype_draw": {"schema_version": True, "subtype": "zombie"}},
            {"op": handler.operation, "card": zombie.ref, "schema_version": 2},
            {"op": handler.operation, "card": zombie.ref, "schema_version": float(PUBLIC_GRAVEYARD_RETURN_VERSION)},
            {"op": handler.operation, "card": zombie.ref, "schema_version": PUBLIC_GRAVEYARD_RETURN_VERSION},
            {"op": handler.operation, "card": zombie.ref, "target_snapshot": {"ref": zombie.ref}},
        )
        for bad in malformed:
            with self.subTest(effect=bad), self.assertRaises(SemanticNodeError):
                handler.lower(bad, context)
        self.assertEqual(before, authoritative_state_hash(game.state))

        move = return_to_hand.return_graveyard_card_to_owner_hand
        with patch.object(return_to_hand, "return_graveyard_card_to_owner_hand", wraps=move) as observed:
            self.assertIsNone(self.resolve(game))
        self.assertEqual(1, observed.call_count)
        self.assertEqual(snapshot, dict(observed.call_args.kwargs["target_snapshot"]))
        self.assertEqual("hand", game.state.cards[zombie.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        self.replay(game, load=True)

    def test_recruitment_stale_target(self):
        # 2024-11-08 ruling: the only chosen target becoming illegal prevents
        # both the return and the draw, even if another creature remains legal.
        for reenter in (False, True):
            with self.subTest(reenter=reenter):
                game, spell, zombie, bear = self._recruitment_game(608220 + reenter)
                remove = self.add(game.engine, "Cremate", seat="B", zone="hand")
                if reenter:
                    restore = self.add(game.engine, "Pull from Eternity", seat="B", zone="hand")
                game.state.players["B"].mana_pool.update({"B": 1, "W": 1})
                scenario.prepare_checkpoint(self, game, spell, mana={"C": 1, "B": 1})
                first = zombie.logical_object_id
                self.cast_for(game, "A", spell, [zombie.ref])
                original = game.state.stack[-1].ref
                self.cast_for(game, "B", remove, [zombie.ref])
                self.resolve_top(game)
                self.assertEqual("exile", game.state.cards[zombie.object_id].zone)
                if reenter:
                    self.cast_for(game, "B", restore, [game.state.cards[zombie.object_id].ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[zombie.object_id].zone)
                    self.assertNotEqual(first, game.state.cards[zombie.object_id].logical_object_id)
                self.assertEqual([original], [item.ref for item in game.state.stack])
                game = self.replay(game, load=True)
                # Snapshot after Cremate's own draw.
                before = {s: (tuple(p.zones["library"]), tuple(p.zones["hand"])) for s, p in game.state.players.items()}
                self.assertIsNone(self.resolve(game))
                self.assertTrue(any(event.code == "stack.counter" and event.details.get("stack") == original
                                    for event in game.state.events))
                self.assertFalse(any(event.code == "card.return_from_graveyard_to_owner_hand"
                                     for event in game.state.events))
                self.assertEqual("graveyard" if reenter else "exile", game.state.cards[zombie.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.assertEqual(before, {s: (tuple(p.zones["library"]), tuple(p.zones["hand"]))
                                          for s, p in game.state.players.items()})
                self.replay(game, load=True)

    def test_recruitment_closed_owner_and_omission(self):
        from copy import deepcopy

        from capability_evidence_support import build_verified_capability_registry
        from quorune import return_to_hand
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.preflight import semantic_preflight
        from quorune.rules import graveyard_return_subtype_draw as owner
        from quorune.rules.capabilities import read_capability_registry_document
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        record = self.pinned_db.lookup("Cemetery Recruitment", fuzzy=False)
        profile = "commander_review"
        deck = DeckDefinition("Subtype return", [DeckEntry("Cemetery Recruitment")], [])
        options = {"capability_registry": self.registry, "capability_profile": profile}
        original = compile_best_available_card_program(
            self.pinned_db, record, semantic_registry=SemanticRegistry(), **options,
        )
        self.assertFalse(original.residuals)
        self.assertTrue(bind_card_program_runtime(
            original, capability_registry=self.registry, profile=profile,
        )["strict_capability_ready"])

        def register():
            registry = SemanticRegistry()
            row, = semantic_preflight(self.pinned_db, deck, registry=registry, capability_profile=profile)["cards"]
            program, = registry.programs_for_oracle(record.oracle_id)
            return row, program

        def bind(program):
            return bind_semantic_program_runtime(program, capability_registry=self.registry, profile=profile)

        row, spell = register()
        self.assertEqual("fully_playable", row["status"], row["unresolved"])
        self.assertTrue(row["source_hash_match"])
        self.assertTrue(row["card_program_strict_capability_ready"])
        self.assertEqual("capability_closed", row["card_program_trust_basis"])
        self.assertEqual((spell,), original.abilities)
        self.assertEqual(("spell:front", "resolve", "stack", "graveyard", "trusted", False),
                         (spell.ability_id, spell.event, spell.active_zone, spell.destination,
                          spell.trust_level, spell.requires_arbiter))
        self.assertEqual({"line": 1, "start": 0, "end": len(record.oracle_text)}, spell.provenance["source_span"])
        self.assertEqual("fixed-graveyard-return-subtype-draw-v1", spell.provenance["template_id"])
        self.assertFalse(spell.handlers)
        self.assertIsNone(spell.cost_schema)
        self.assertEqual(OWN_CREATURE_TARGET, spell.target_schema)
        effect, = spell.effects
        self.assertEqual({"op": "return_graveyard_card_to_owner_hand", "card": "$target.0",
                          "graveyard_return_subtype_draw": {"schema_version": 115, "subtype": "zombie"}}, effect)
        self.assertTrue(owner.is_closed_graveyard_return_subtype_draw_program(spell))
        self.assertEqual(set(GY_DRAW_DEPS), set(spell.capability_dependencies))
        self.assertLessEqual(set(GY_DRAW_DEPS), set(bind(spell)["required_registered_capabilities"]))
        for change in (
            {"effects": [graveyard_return_subtype_draw_effect("human")]},
            {"effects": [{"op": effect["op"], "card": effect["card"]}]},
            {"effects": [{**effect, owner.FIELD: {"schema_version": 114, "subtype": "zombie"}}]},
            {"effects": [{**effect, "card": "$target.1"}]},
            {"effects": [effect, effect]},
            {"target_schema": {**OWN_CREATURE_TARGET, "count": True}},
            {"target_schema": {**OWN_CREATURE_TARGET, "count": 2}},
            {"target_schema": {**OWN_CREATURE_TARGET, "owner_relation": "any"}},
            {"target_schema": {**OWN_CREATURE_TARGET, "types_any": ["land"]}},
            {"active_zone": "battlefield"}, {"event": "activate"}, {"destination": "exile"},
            {"cost_schema": {"text": "{T}"}},
            {"provenance": {**spell.provenance, "template_id": "other"}},
            {"provenance": {k: v for k, v in spell.provenance.items() if k != "face_id"}},
            {"provenance": {**spell.provenance, "face_id": "back"}},
            {"ability_id": "spell:back"},
            {"key": f"{record.oracle_id}:spell:back"},
            {"ability_id": "spell:front:variant", "key": f"{record.oracle_id}:spell:front:variant",
             "provenance": {**spell.provenance, "face_id": "front:variant"}},
        ):
            with self.subTest(change=change):
                changed = replace(spell, **change)
                self.assertFalse(owner.is_closed_graveyard_return_subtype_draw_program(changed))
                self.assertFalse(bind(changed)["strict"])

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        discovered = set(discover_tests(ROOT).values())
        for key in GY_DRAW_DEPS:
            with self.subTest(without=key):
                remaining = sorted(set(spell.capability_dependencies) - {key})
                shortened = replace(spell, capability_dependencies=remaining,
                                    capability_closure=self.registry.closure(remaining, profile=profile).to_dict())
                self.assertFalse(owner.is_closed_graveyard_return_subtype_draw_program(shortened))
                failed = bind(shortened)
                self.assertFalse(failed["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + key, failed["blockers"])
                changed = deepcopy(raw)
                authority, = [entry for entry in changed["capabilities"] if entry["id"] == key]
                authority.update(status="blocked", blockers=["Subtype return authority withdrawn"])
                denied = build_verified_capability_registry(
                    changed, declaration_source=declarations, discovered_test_ids=discovered,
                )
                partial = compile_oracle_card(record, capability_registry=denied, capability_profile=profile)
                self.assertNotEqual("exact", partial.status)
                self.assertIn(f"capability:status:{key}:blocked",
                              {b for r in partial.material_residuals for b in r.blockers})

        # Losing the whole owner must restore the provisional registration.
        # The exact source parser alone does not entitle the spell to promotion.
        with patch.object(owner, "is_closed_graveyard_return_subtype_draw_program", return_value=False) as omit:
            denied_row, denied_spell = register()
        self.assertTrue(omit.called)
        self.assertEqual(("provisional", True), (denied_spell.trust_level, denied_spell.requires_arbiter))
        self.assertFalse(denied_row["card_program_strict_capability_ready"])
        restored_row, restored = register()
        self.assertEqual(spell, restored)
        self.assertEqual(row["card_program_fingerprint"], restored_row["card_program_fingerprint"])

        game, _, zombie, _ = self._recruitment_game(608230)
        intent = ReturnGraveyardCardSubtypeDrawIntent(
            actor="A", object_ref=zombie.ref, reason="Missing return receipt", draw_if_subtype="zombie",
        )
        before = authoritative_state_hash(game.state)
        with patch.object(return_to_hand, "return_graveyard_card_to_owner_hand", return_value=None) as missing:
            self.assertIsNone(commit_graveyard_return_subtype_draw(game.engine, intent))
        self.assertEqual(1, missing.call_count)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_wave6_guards_fail_closed(self):
        # Cemetery Recruitment guards
        gy_valid = graveyard_return_subtype_draw_effect("zombie")
        self.assertEqual("zombie", validate_graveyard_return_subtype_draw(gy_valid))
        with self.assertRaises(ValueError):
            validate_graveyard_return_subtype_draw({**gy_valid, "extra": 1})
        with self.assertRaises(ValueError):
            validate_graveyard_return_subtype_draw(gy_valid, materialized=True)
        with self.assertRaises(ValueError):
            graveyard_return_subtype_draw_effect("not_a_subtype")
        self.assertEqual((), graveyard_return_subtype_draw_node_capabilities(
            (gy_valid,), {**OWN_CREATURE_TARGET, "owner_relation": "any"},
            ("return-to-owner-hand", "cr-115-targets", "cr-121-drawing-a-card"),
        ))

        # Canopy Gargantuan guards
        q = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
        c_valid = query_toughness_counter_placement_effect(q, counter="+1/+1", relation="controller", exclude_source=True)
        self.assertIsNone(validate_query_counter_placement(c_valid)[2])
        with self.assertRaises(ValueError):
            validate_query_counter_placement({**c_valid, "per_object_characteristic": "power"})
        with self.assertRaises(ValueError):
            validate_query_counter_placement({**c_valid, "amount": 1})
        with self.assertRaises(ValueError):
            validate_query_counter_placement({**c_valid, "exclude_source": "yes"})

        # Blood Tribute guards
        bt_valid = half_life_kicked_gain_effect()
        self.assertEqual(("$target.0", "$context.kicked"), validate_half_life_kicked_gain(bt_valid))
        with self.assertRaises(ValueError):
            validate_half_life_kicked_gain({**bt_valid, "amount": {"kind": "half_quantity", "schema_version": 1, "divisor": 2, "rounding": "down"}})
        with self.assertRaises(ValueError):
            validate_half_life_kicked_gain(bt_valid, materialized=True)
        with self.assertRaises(ValueError):
            validate_half_life_kicked_gain({**bt_valid, "player": "B", "cast_fact": "yes"}, materialized=True)
        self.assertEqual((), half_life_kicked_gain_node_capabilities(
            (bt_valid,), {**TARGET_OPPONENT, "player_relation": "any"},
            ("half-current-player-life-loss", "cr-119-life", "cr-115-targets", "fixed-cast-fact-condition"),
        ))

    def test_wave6_runtime_behaviors_and_replay(self):
        # 1. Cemetery Recruitment: matching subtype queues 1 draw; non-matching queues 0.
        game = self.session(7409931)
        engine = game.engine
        bear = self.add(engine, "Grizzly Bears", seat="A", zone="graveyard", ref="GY-BEAR")
        human = self.add(engine, "Generic Bound Body", seat="A", zone="graveyard", ref="GY-HUMAN")

        no_draw = commit_graveyard_return_subtype_draw(
            engine,
            ReturnGraveyardCardSubtypeDrawIntent(
                actor="A", object_ref=bear.ref, reason="Cemetery Recruitment", draw_if_subtype="human",
            ),
        )
        self.assertEqual("hand", bear.zone)
        self.assertEqual((), no_draw.effects)

        with_draw = commit_graveyard_return_subtype_draw(
            engine,
            ReturnGraveyardCardSubtypeDrawIntent(
                actor="A", object_ref=human.ref, reason="Cemetery Recruitment", draw_if_subtype="human",
            ),
        )
        self.assertEqual("hand", human.zone)
        self.assertEqual(1, len(with_draw.effects))
        self.assertEqual("draw", with_draw.effects[0]["op"])
        self.assertEqual(1, with_draw.effects[0]["count"])

        # 2. Canopy Gargantuan: puts counters equal to toughness on OTHER controlled creatures only.
        src = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="BF-SRC")
        ally = self.add(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="BF-ALLY")
        opp = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="BF-OPP")
        q = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
        eff = {
            **query_toughness_counter_placement_effect(q, counter="+1/+1", relation="controller", exclude_source=True),
            "source": src.ref,
        }
        apply_query_counter_placement(
            engine, eff, actor="A", operation=QUERY_COUNTER_OP, reason="Canopy Gargantuan",
        )
        self.assertEqual(0, src.counters.get("+1/+1", 0))
        self.assertEqual(2, ally.counters.get("+1/+1", 0))
        self.assertEqual(0, opp.counters.get("+1/+1", 0))

        # 3. Blood Tribute: opponent loses ceil(life/2); kicked gains actual loss, unkicked gains 0.
        engine.state.players["B"].life = 39
        a_before = engine.state.players["A"].life
        loss_unkicked = apply_half_life_kicked_gain(
            engine, half_life_kicked_gain_effect(player="B", cast_fact=False),
            actor="A", reason="Blood Tribute",
        )
        self.assertEqual(20, loss_unkicked)
        self.assertEqual(19, engine.state.players["B"].life)
        self.assertEqual(a_before, engine.state.players["A"].life)

        loss_kicked = apply_half_life_kicked_gain(
            engine, half_life_kicked_gain_effect(player="B", cast_fact=True),
            actor="A", reason="Blood Tribute",
        )
        self.assertEqual(10, loss_kicked)
        self.assertEqual(9, engine.state.players["B"].life)
        self.assertEqual(a_before + 10, engine.state.players["A"].life)

        # Replay determinism check.
        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(game.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )


if __name__ == "__main__":
    unittest.main()
