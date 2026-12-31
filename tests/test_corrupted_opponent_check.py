"""Focused unit and engine tests for corrupted per-opponent graveyard reanimation."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import packet_without_decision_capability, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.corrupted_opponent_check_templates import (
    corrupted_opponent_check_spell_compiler,
    corrupted_opponent_check_template,
)
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import corrupted_opponent_check as owner
from quorune.zone_transitions import ZoneTransitionOwner

TARGET_ORACLE_ID = "c345be5e-243d-44c8-a7c7-280bdb235223"

EXACT_TEXT = (
    "Return up to one target creature card from your graveyard to the battlefield.\n"
    "Corrupted \u2014 For each opponent who has three or more poison counters as you cast "
    "this spell, put up to one target creature card from that player's graveyard onto "
    "the battlefield under your control."
)


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


class CorruptedOpponentCheckUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_template_compilation_and_generalization(self) -> None:
        compiled = corrupted_opponent_check_template(EXACT_TEXT, source_is_permanent=False)
        self.assertIsNotNone(compiled)
        template_id, effects, schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertEqual(effects, (owner.corrupted_opponent_reanimate_effect(),))
        self.assertEqual(schema, owner.corrupted_opponent_target_schema())
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertIn("cr-115-targets", mechanics)
        self.assertIn("fixed-per-player-target-set", mechanics)
        self.assertEqual(owner.node_dependencies(effects, schema), owner.DEPENDENCIES)

        # Wrapper delegates non-matching text and handles matching spells
        sentinel = ("fallback", (), None, ())
        wrapped = corrupted_opponent_check_spell_compiler(lambda text, **ctx: sentinel)
        self.assertEqual(wrapped("Draw a card.", source_is_permanent=False), sentinel)
        self.assertEqual(wrapped(EXACT_TEXT, source_is_permanent=False), compiled)
        self.assertEqual(wrapped(EXACT_TEXT, source_is_permanent=True), sentinel)

        # Hyphen, curly apostrophe, numeric threshold, and generalized permanent card types
        variant = (
            "Return up to one target artifact card from your graveyard to the battlefield.\n"
            "Corrupted - For each opponent who has 5 or more poison counters as you cast "
            "this spell, put up to one target artifact card from that player\u2019s graveyard "
            "onto the battlefield under your control."
        )
        compiled_var = corrupted_opponent_check_template(variant, source_is_permanent=False)
        self.assertIsNotNone(compiled_var)
        self.assertEqual(
            compiled_var[1],
            (owner.corrupted_opponent_reanimate_effect(card_types=("artifact",), poison_threshold=5),),
        )
        self.assertEqual(
            compiled_var[2],
            owner.corrupted_opponent_target_schema(card_types=("artifact",), poison_threshold=5),
        )
        self.assertEqual(owner.node_dependencies(compiled_var[1], compiled_var[2]), owner.DEPENDENCIES)

    def test_negative_nearby_wordings_fail_closed_corrupted_opponent_check(self) -> None:
        self.assertIsNone(corrupted_opponent_check_template(EXACT_TEXT, source_is_permanent=True))
        self.assertIsNone(corrupted_opponent_check_template(EXACT_TEXT, source_is_permanent=None))

        bad_texts = (
            "",
            EXACT_TEXT.splitlines()[0],
            EXACT_TEXT.splitlines()[1],
            EXACT_TEXT.replace("as you cast this spell, ", ""),
            EXACT_TEXT.replace("put up to one target", "put one target"),
            EXACT_TEXT.replace("Return up to one target", "Return target"),
            EXACT_TEXT.replace(" under your control", ""),
            EXACT_TEXT.replace("onto the battlefield under your control", "onto the battlefield tapped under your control"),
            EXACT_TEXT.replace("three or more", "zero or more"),
            EXACT_TEXT.replace("creature card from that player's", "artifact card from that player's"),
            EXACT_TEXT.replace("creature", "instant"),
            EXACT_TEXT + "\nDraw a card.",
            EXACT_TEXT.replace("under your control.", "under your control with a finality counter on it."),
        )
        for bad in bad_texts:
            with self.subTest(bad=bad):
                self.assertIsNone(corrupted_opponent_check_template(bad, source_is_permanent=False))

    def test_spec_snapshot_program_and_stack_schema_invariants(self) -> None:
        effect = owner.corrupted_opponent_reanimate_effect()
        schema = owner.corrupted_opponent_target_schema()
        base_program = {
            "event": "resolve",
            "active_zone": "stack",
            "ability_id": "spell:corrupted-test",
            "event_condition": None,
            "cost_schema": None,
            "target_schema": schema,
            "trigger_limit": None,
            "handlers": (),
            "effects": (effect,),
            "capability_dependencies": owner.DEPENDENCIES,
        }
        self.assertEqual(owner.runtime_dependencies(SimpleNamespace(**base_program)), owner.DEPENDENCIES)

        unrelated = {**base_program, "target_schema": None, "effects": (), "capability_dependencies": ()}
        self.assertEqual(owner.runtime_dependencies(SimpleNamespace(**unrelated)), ())

        for mutation in (
            {"event": "permanent.enter"},
            {"active_zone": "battlefield"},
            {"ability_id": "trigger:not-a-spell"},
            {"event_condition": {"field": "step", "op": "eq", "value": "upkeep"}},
            {"cost_schema": {"tap": True}},
            {"trigger_limit": 1},
            {"handlers": ("extra",)},
            {"effects": (owner.corrupted_opponent_reanimate_effect(tapped=True),)},
            {"effects": (owner.corrupted_opponent_reanimate_effect(poison_threshold=2),)},
            {"target_schema": owner.corrupted_opponent_target_schema(card_types=("artifact",))},
            {"target_schema": owner.corrupted_opponent_target_schema(include_self_graveyard=False)},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.runtime_dependencies(SimpleNamespace(**{**base_program, **mutation}))

        for bad_spec in (
            {"card_types": ()},
            {"card_types": ("instant",)},
            {"card_types": ("creature", "artifact")},
            {"poison_threshold": 0},
            {"tapped": "no"},
            {"include_self_graveyard": 1},
        ):
            with self.subTest(bad_spec=bad_spec):
                with self.assertRaises(ValueError):
                    owner.CorruptedOpponentReanimateSpec(**bad_spec)

        # Snapshot enforces exact qualified_opponents match and rejects duplicates/self
        snap = owner.CorruptedCastSnapshot(
            controller="A",
            poison_threshold=3,
            opponents_poison=(("B", 3), ("C", 2), ("D", 4)),
            qualified_opponents=("B", "D"),
        )
        self.assertEqual(owner.CorruptedCastSnapshot.from_dict(snap.to_dict()), snap)
        for bad_snap in (
            {"controller": "A", "poison_threshold": 3, "opponents_poison": (("B", 3),), "qualified_opponents": ()},
            {"controller": "A", "poison_threshold": 3, "opponents_poison": (("A", 5),), "qualified_opponents": ("A",)},
            {"controller": "A", "poison_threshold": 3, "opponents_poison": (("B", 3), ("B", 4)), "qualified_opponents": ("B", "B")},
            {"controller": "A", "poison_threshold": 3, "opponents_poison": (("C", -1),), "qualified_opponents": ()},
        ):
            with self.subTest(bad_snap=bad_snap):
                with self.assertRaises(ValueError):
                    owner.CorruptedCastSnapshot(**bad_snap)

        # Stack schema validation accepts matching cast snapshot override and rejects tampering
        seats = ("A", "B", "C", "D")
        concrete = {
            "globally_distinct": True,
            "groups": [
                {"id": "self_graveyard", "zones": ["graveyard"], "categories": ["card"], "types_any": ["creature"], "token": False, "owner_relation": "you", "owner_seat": "A", "min": 0, "max": 1},
                {"id": "seat_b", "zones": ["graveyard"], "categories": ["card"], "types_any": ["creature"], "token": False, "owner_relation": "opponent", "owner_seat": "B", "min": 0, "max": 1},
                {"id": "seat_d", "zones": ["graveyard"], "categories": ["card"], "types_any": ["creature"], "token": False, "owner_relation": "opponent", "owner_seat": "D", "min": 0, "max": 1},
            ],
            owner.SNAPSHOT_FIELD: snap.to_dict(),
        }
        good_item = SimpleNamespace(
            kind="spell",
            targets=("ref-a", "ref-b"),
            context={
                "target_schema_override": concrete,
                "target_groups": {"self_graveyard": ["ref-a"], "seat_b": ["ref-b"], "seat_d": []},
                "target_snapshots": {
                    "ref-a": {"ref": "ref-a", "owner": "A", "zone": "graveyard", "category": "card", "object_id": "obj-a", "zone_change_counter": 1},
                    "ref-b": {"ref": "ref-b", "owner": "B", "zone": "graveyard", "category": "card", "object_id": "obj-b", "zone_change_counter": 1},
                },
            },
        )
        owner.validate_corrupted_opponent_stack_schema(SimpleNamespace(**base_program), good_item, concrete, seats)

        bad_item = SimpleNamespace(
            kind="spell",
            targets=("ref-a", "ref-b"),
            context={
                **good_item.context,
                "target_groups": {"self_graveyard": ["ref-a"], "seat_c": ["ref-b"]},
            },
        )
        with self.assertRaises(ValueError):
            owner.validate_corrupted_opponent_stack_schema(SimpleNamespace(**base_program), bad_item, concrete, seats)

    def test_pinned_record_matches_template(self) -> None:
        try:
            record = self.db.by_oracle_id(TARGET_ORACLE_ID)
        except KeyError:
            self.skipTest(f"Card {TARGET_ORACLE_ID} not present in {self.db_path.name}")
        compiled = corrupted_opponent_check_template(record.oracle_text, source_is_permanent=False)
        self.assertIsNotNone(compiled)
        self.assertEqual(compiled[0], owner.TEMPLATE)
        self.assertEqual(owner.node_dependencies(compiled[1], compiled[2]), owner.DEPENDENCIES)


class CorruptedOpponentCheckEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.db = CardDatabase(cls.db_path)
        cls.registry = None
        cls.deck = DeckDefinition(
            "Corrupted opponent graveyard reanimation",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def add(self, engine, card_name: str, *, seat: str = "A", zone: str = "graveyard", ref: str | None = None):
        from quorune.model import CardInstance

        row = self.db.lookup(card_name)
        key = ref or f"{seat.lower()}-{card_name.lower().replace(' ', '-')}"
        card = CardInstance(
            object_id="fixture:" + key,
            ref=key,
            oracle_id=row.oracle_id,
            printed_name=row.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats) if zone in {"battlefield", "graveyard"} else [seat],
            revealed_to=list(engine.seats) if zone in {"battlefield", "graveyard"} else [seat],
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def test_multiplayer_cast_snapshot_poison_changes_reanimate_and_privacy(self) -> None:
        game = self.session(80528001)
        engine = game.engine

        # Controller A has 5 poison (excluded because A is not an opponent).
        # B has 3 (exact threshold -> QUALIFIED), C has 2 (NOT qualified), D has 4 (QUALIFIED).
        game.state.players["A"].poison = 5
        game.state.players["B"].poison = 3
        game.state.players["C"].poison = 2
        game.state.players["D"].poison = 4

        a_creature = self.add(engine, "Grizzly Bears", seat="A", zone="graveyard", ref="gy-a-creature")
        b_creature = self.add(engine, "Grizzly Bears", seat="B", zone="graveyard", ref="gy-b-creature")
        c_creature = self.add(engine, "Grizzly Bears", seat="C", zone="graveyard", ref="gy-c-creature")
        d_creature = self.add(engine, "Grizzly Bears", seat="D", zone="graveyard", ref="gy-d-creature")
        b_artifact = self.add(engine, "Sol Ring", seat="B", zone="graveyard", ref="gy-b-artifact")
        secret_hand = self.add(engine, "Opt", seat="D", zone="hand", ref="sentinel-hidden-d-hand")

        self.checkpoint(game)
        base_hash = authoritative_state_hash(game.state)
        schema = owner.corrupted_opponent_target_schema()
        spec = owner.CorruptedOpponentReanimateSpec()

        # Bind target schema as cast snapshot (CR 601.2c)
        bound, snapshot = owner.bind_corrupted_opponent_target_schema(engine, "A", schema)
        self.assertEqual(snapshot.qualified_opponents, ("B", "D"))
        self.assertEqual(
            snapshot.opponents_poison,
            (("B", 3), ("C", 2), ("D", 4)),
        )
        self.assertEqual(
            [group["id"] for group in bound["groups"]],
            ["self_graveyard", "seat_b", "seat_d"],
        )

        # Uncorrupted opponent C's graveyard cannot be targeted
        with self.assertRaises(GameRuleError):
            owner.validate_corrupted_opponent_target_selection(
                engine,
                controller="A",
                schema=schema,
                cast_snapshot=snapshot,
                target_groups={"seat_c": [c_creature.ref]},
            )
        # Non-creature card in qualified opponent B's graveyard is rejected
        with self.assertRaises(GameRuleError):
            owner.validate_corrupted_opponent_target_selection(
                engine,
                controller="A",
                schema=schema,
                cast_snapshot=snapshot,
                target_groups={"seat_b": [b_artifact.ref]},
            )
        # Wrong owner seat in group is rejected
        with self.assertRaises(GameRuleError):
            owner.validate_corrupted_opponent_target_selection(
                engine,
                controller="A",
                schema=schema,
                cast_snapshot=snapshot,
                target_groups={"seat_b": [d_creature.ref]},
            )
        self.assertEqual(authoritative_state_hash(game.state), base_hash)

        announced = owner.validate_corrupted_opponent_target_selection(
            engine,
            controller="A",
            schema=schema,
            cast_snapshot=snapshot,
            target_groups={
                "self_graveyard": [a_creature.ref],
                "seat_b": [b_creature.ref],
                "seat_d": [d_creature.ref],
            },
        )
        self.assertEqual(
            announced,
            {
                "self_graveyard": (a_creature.ref,),
                "seat_b": (b_creature.ref,),
                "seat_d": (d_creature.ref,),
            },
        )

        # Replay(load=True) reproduces exact authoritative state hash
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), base_hash)

        # Mutate poison AFTER cast snapshot:
        # - B drops from 3 to 0 (must STILL reanimate B's targeted creature!)
        # - C rises from 2 to 5 (must STILL reject C's graveyard!)
        game.state.players["B"].poison = 0
        game.state.players["C"].poison = 5
        pre_resolve_hash = authoritative_state_hash(game.state)

        # Wrong actor / mismatched stack controller / smuggled seat_c all fail closed with zero mutation
        with self.assertRaises(GameRuleError):
            owner.resolve_corrupted_opponent_reanimate(
                engine,
                actor="B",
                spec=spec,
                cast_snapshot=snapshot,
                target_groups=announced,
            )
        with self.assertRaises(GameRuleError):
            owner.resolve_corrupted_opponent_reanimate(
                engine,
                actor="A",
                spec=spec,
                cast_snapshot=snapshot,
                target_groups=announced,
                stack_item=SimpleNamespace(controller="D"),
            )
        with self.assertRaises(GameRuleError):
            owner.resolve_corrupted_opponent_reanimate(
                engine,
                actor="A",
                spec=spec,
                cast_snapshot=snapshot,
                target_groups={**announced, "seat_c": (c_creature.ref,)},
            )
        self.assertEqual(authoritative_state_hash(game.state), pre_resolve_hash)

        # Resolution puts A, B, and D's targeted creatures onto the battlefield under A's control simultaneously
        expected_lids = {
            a_creature.ref: a_creature.logical_object_id,
            b_creature.ref: b_creature.logical_object_id,
            d_creature.ref: d_creature.logical_object_id,
        }
        result = owner.resolve_corrupted_opponent_reanimate(
            engine,
            actor="A",
            spec=spec,
            cast_snapshot=snapshot,
            target_groups=announced,
            expected_logical_object_ids=expected_lids,
        )
        self.assertFalse(result.all_targets_illegal)
        self.assertFalse(result.no_targets_chosen)
        self.assertEqual(result.fizzled_targets, ())
        self.assertEqual(
            set(result.reanimated_refs),
            {a_creature.ref, b_creature.ref, d_creature.ref},
        )
        for card, original_owner in ((a_creature, "A"), (b_creature, "B"), (d_creature, "D")):
            self.assertEqual(card.zone, "battlefield")
            self.assertEqual(card.controller, "A")
            self.assertEqual(card.owner, original_owner)
        # C's creature remained untouched in C's graveyard
        self.assertEqual(c_creature.zone, "graveyard")

        # When B's reanimated creature later dies, it goes back to B's graveyard
        ZoneTransitionOwner(engine).move_card(
            b_creature.object_id,
            "graveyard",
            reason="test_post_reanimate_death",
            semantic_events=True,
        )
        self.assertEqual(b_creature.zone, "graveyard")
        self.assertIn(b_creature.object_id, game.state.players["B"].zones["graveyard"])
        self.assertNotIn(b_creature.object_id, game.state.players["A"].zones["graveyard"])

        # Privacy sentinel: D's hidden hand card remains redacted from other seats and spectators
        for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            packet_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            self.assertNotIn(secret_hand.ref, packet_text)

    def test_optional_zero_targets_partial_fizzle_and_all_illegal(self) -> None:
        game = self.session(80528002)
        engine = game.engine

        game.state.players["B"].poison = 3
        game.state.players["C"].poison = 0
        game.state.players["D"].poison = 3

        a_creature = self.add(engine, "Grizzly Bears", seat="A", zone="graveyard", ref="opt-a-creature")
        b_creature = self.add(engine, "Grizzly Bears", seat="B", zone="graveyard", ref="opt-b-creature")
        d_creature = self.add(engine, "Grizzly Bears", seat="D", zone="graveyard", ref="opt-d-creature")
        self.checkpoint(game)

        schema = owner.corrupted_opponent_target_schema()
        spec = owner.CorruptedOpponentReanimateSpec()
        _, snapshot = owner.bind_corrupted_opponent_target_schema(engine, "A", schema)
        self.assertEqual(snapshot.qualified_opponents, ("B", "D"))

        # Choosing 0 targets resolves cleanly without mutation
        before_empty = authoritative_state_hash(game.state)
        empty_res = owner.resolve_corrupted_opponent_reanimate(
            engine,
            actor="A",
            spec=spec,
            cast_snapshot=snapshot,
            target_groups={"self_graveyard": (), "seat_b": (), "seat_d": ()},
        )
        self.assertTrue(empty_res.no_targets_chosen)
        self.assertFalse(empty_res.all_targets_illegal)
        self.assertEqual(authoritative_state_hash(game.state), before_empty)

        # Partial fizzle: exile B's card before resolution; D's card still enters (A chose 0)
        b_lid = b_creature.logical_object_id
        d_lid = d_creature.logical_object_id
        ZoneTransitionOwner(engine).move_card(
            b_creature.object_id,
            "exile",
            reason="test_partial_fizzle_exile",
            semantic_events=True,
        )
        partial = owner.resolve_corrupted_opponent_reanimate(
            engine,
            actor="A",
            spec=spec,
            cast_snapshot=snapshot,
            target_groups={"self_graveyard": (), "seat_b": (b_creature.ref,), "seat_d": (d_creature.ref,)},
            expected_logical_object_ids={b_creature.ref: b_lid, d_creature.ref: d_lid},
        )
        self.assertFalse(partial.all_targets_illegal)
        self.assertEqual(partial.fizzled_targets, ((b_creature.ref, "left_graveyard"),))
        self.assertEqual(partial.reanimated_refs, (d_creature.ref,))
        self.assertEqual(d_creature.zone, "battlefield")
        self.assertEqual(d_creature.controller, "A")
        self.assertEqual(a_creature.zone, "graveyard")

        # Return B's card to graveyard -> incarnation changed -> all targets illegal
        ZoneTransitionOwner(engine).move_card(
            b_creature.object_id,
            "graveyard",
            reason="test_return_new_incarnation",
            semantic_events=True,
        )
        before_all_illegal = authoritative_state_hash(game.state)
        all_bad = owner.resolve_corrupted_opponent_reanimate(
            engine,
            actor="A",
            spec=spec,
            cast_snapshot=snapshot,
            target_groups={"seat_b": (b_creature.ref,)},
            expected_logical_object_ids={b_creature.ref: b_lid},
        )
        self.assertTrue(all_bad.all_targets_illegal)
        self.assertEqual(all_bad.fizzled_targets, ((b_creature.ref, "incarnation_changed"),))
        self.assertEqual(authoritative_state_hash(game.state), before_all_illegal)

    def test_live_cast_proposal_and_stack_schema_wiring_corrupted_opponent_check(self) -> None:
        from quorune.card_programs.commands import _compile_best_available, audit_card_program
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.action_proposals import CastCostOption, freeze_json
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.rules.casting.model import CastProposalError, CastProposalRequest
        from quorune.rules.casting.proposal_targets import (
            _cast_mode_selection_schema,
            _cast_targets_and_tap_costs,
        )
        from quorune.semantics import SemanticRegistry

        try:
            record = self.db.by_oracle_id(TARGET_ORACLE_ID)
        except KeyError:
            self.skipTest(f"Card {TARGET_ORACLE_ID} not present in {self.db_path.name}")

        reg = load_default_capability_registry()
        ir = compile_oracle_card(record, capability_registry=reg, capability_profile="commander_review")
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.material_residuals, ())
        self.assertEqual(len(ir.faces[0].nodes), 1)
        self.assertEqual(ir.faces[0].nodes[0].template_id, owner.TEMPLATE)
        self.assertTrue(ir.faces[0].nodes[0].exact)
        self.assertTrue(ir.faces[0].nodes[0].lowerable)

        prg = _compile_best_available(
            self.db,
            record,
            registry=SemanticRegistry(),
            profile="commander_review",
            capabilities=reg,
        )
        audit = audit_card_program(prg)
        self.assertEqual(audit["trust_closure"]["trust_basis"], "capability_closed")
        self.assertTrue(audit["trust_closure"]["strict_capability_ready"])
        self.assertEqual(audit["trust_closure"]["closure_layers"]["intrinsic"]["blockers"], [])

        game = self.session(80528003)
        engine = game.engine
        game.state.players["A"].poison = 5
        game.state.players["B"].poison = 3
        game.state.players["C"].poison = 2
        game.state.players["D"].poison = 4

        spell_card = self.add(engine, record.name, seat="A", zone="hand", ref="live-corrupted-spell")
        a_creature = self.add(engine, "Grizzly Bears", seat="A", zone="graveyard", ref="live-gy-a")
        b_creature = self.add(engine, "Grizzly Bears", seat="B", zone="graveyard", ref="live-gy-b")
        c_creature = self.add(engine, "Grizzly Bears", seat="C", zone="graveyard", ref="live-gy-c")
        d_creature = self.add(engine, "Grizzly Bears", seat="D", zone="graveyard", ref="live-gy-d")
        self.checkpoint(game)

        schema = owner.corrupted_opponent_target_schema()
        program = SimpleNamespace(
            event="resolve",
            active_zone="stack",
            ability_id="spell:front",
            event_condition=None,
            cost_schema=None,
            target_schema=schema,
            trigger_limit=None,
            handlers=(),
            effects=(owner.corrupted_opponent_reanimate_effect(),),
            capability_dependencies=owner.DEPENDENCIES,
            provenance={"template_id": owner.TEMPLATE},
        )

        # Live offer binding captures CR 601.2c poison snapshot
        bound = _cast_mode_selection_schema(engine, "A", spell_card, schema)
        expected_snap = owner.capture_corrupted_opponents_at_cast(engine, "A", poison_threshold=3)
        self.assertEqual(bound[owner.SNAPSHOT_FIELD], expected_snap.to_dict())
        self.assertEqual([g["id"] for g in bound["groups"]], ["self_graveyard", "seat_b", "seat_d"])

        public = engine._public_target_schema("A", bound, source_ref=spell_card.ref, announcing_targets=True)
        self.assertIsNotNone(public)
        self.assertEqual([g["id"] for g in public["groups"]], ["self_graveyard", "seat_b", "seat_d"])
        self.assertEqual(public[owner.SNAPSHOT_FIELD], expected_snap.to_dict())

        base_option = CastCostOption(option_id="base", kind="mana", requirements=freeze_json({"GENERIC": 0}))
        # Uncorrupted opponent group rejected even when empty
        bad_req = CastProposalRequest.from_submission(
            "A",
            {
                "card": spell_card.ref,
                "from": "hand",
                "targets": {"self_graveyard": [a_creature.ref], "seat_c": []},
            },
        )
        with self.assertRaises(CastProposalError) as ctx:
            _cast_targets_and_tap_costs(engine, bad_req, spell_card, program, base_option, None)
        self.assertEqual(ctx.exception.reason, "invalid_target_roles")

        # Overriding target_schema in selected cost option rejected
        override_option = CastCostOption(
            option_id="tamper",
            kind="mana",
            requirements=freeze_json({"GENERIC": 0}),
            payload=freeze_json({"target_schema": bound}),
        )
        good_targets = {
            "self_graveyard": [a_creature.ref],
            "seat_b": [b_creature.ref],
            "seat_d": [d_creature.ref],
        }
        good_req = CastProposalRequest.from_submission(
            "A",
            {
                "card": spell_card.ref,
                "from": "hand",
                "targets": good_targets,
            },
        )
        with self.assertRaises(CastProposalError) as ctx2:
            _cast_targets_and_tap_costs(engine, good_req, spell_card, program, override_option, None)
        self.assertEqual(ctx2.exception.reason, "invalid_target_roles")

        # Valid announcement persists frozen snapshot in returned target_schema override
        (_sel, targets, target_groups, snapshots, _taps, schema_override, _modes) = _cast_targets_and_tap_costs(
            engine, good_req, spell_card, program, base_option, None,
        )
        self.assertEqual(set(targets), {a_creature.ref, b_creature.ref, d_creature.ref})
        self.assertNotIn(c_creature.ref, targets)
        self.assertEqual(schema_override, bound)

        # Mutate poison AFTER cast: stack schema validation keeps frozen snapshot (no poison re-check)
        game.state.players["B"].poison = 0
        game.state.players["C"].poison = 5
        stack_item = SimpleNamespace(
            kind="spell",
            targets=tuple(targets),
            context={
                "target_schema_override": schema_override,
                "target_groups": target_groups,
                "target_snapshots": snapshots,
            },
        )
        validated_schema = engine._stack_target_schema(stack_item, program)
        self.assertEqual(validated_schema[owner.SNAPSHOT_FIELD], expected_snap.to_dict())

        # Tampered stack group fails closed
        tampered_item = SimpleNamespace(
            kind="spell",
            targets=tuple(targets),
            context={
                **stack_item.context,
                "target_groups": {**target_groups, "seat_c": [c_creature.ref]},
            },
        )
        with self.assertRaises(GameRuleError):
            engine._stack_target_schema(tampered_item, program)


if __name__ == "__main__":
    unittest.main()
