from __future__ import annotations

import json
from pathlib import Path
import random
import tempfile
import unittest

from common import ROOT, keep_all, make_session
from inherited_composition_fixture import InheritedNativeFixture
from scripts.build_test_database import build_fixture_database
from quorune.carddb import CardDatabase
from quorune.damage import (
    commit_prepared_damage_batch,
    damage_proposal,
    DamageEvent,
    DamageError,
    DamageRecipientSnapshot,
    prepare_damage_batch,
)
from quorune.mana_mode_effects import apply_mana_mode_effects
from quorune.deck import DeckLoader
from quorune.model import CardInstance, CombatState, StackItem
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.replacement_effects import (
    ReplacementChoiceRequired,
    resolve_replacements,
)
from quorune.semantic_runtime import (
    DamageQuantityReplacementHandler,
    DamageReplacementSourceContext,
    FixedDamagePreventionHandler,
    SemanticNodeError,
    default_damage_replacement_registry,
)
from quorune.semantics import SemanticProgram
from quorune.session import CommanderSession


from damage_replacement_support import (
    DamageReplacementPipelineBase,
    damage_condition,
    prevention_descriptor,
    quantity_descriptor,
)


class RedOrArtifactBonusShapeTests(unittest.TestCase):
    text = (
        "If a red or artifact source you control would deal damage to an opponent or a permanent "
        "an opponent controls, that source deals that much damage plus 1 to that permanent or player instead."
    )

    def test_additive_source_union_uses_only_exact_sealed_damage_fields_and_scope(self):
        from dataclasses import replace

        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card, generated_programs
        from quorune.replacement.applicability import DAMAGE_SOURCE_RED_OR_ARTIFACT_FIELD, event_field
        from quorune.replacement.model import ReplaceableEvent
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantic_runtime.damage_replacements import (
            RedOrArtifactDamageBonusHandler, red_or_artifact_damage_bonus_descriptor,
        )
        from test_fixed_query_keyword_grants import _NoRulingsDatabase
        from test_granted_skulk import record

        registry = load_default_capability_registry()
        settings = {"capability_registry": registry, "capability_profile": "commander_review"}
        card = replace(record(self.text), name="Copper Furnace")
        ir = compile_oracle_card(card, **settings)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        program, = generated_programs(_NoRulingsDatabase(), card, trust_level="trusted", **settings)
        raw = red_or_artifact_damage_bonus_descriptor()
        self.assertEqual(raw["handler_id"], program.handlers[0]["handler_id"])
        result = bind_semantic_program_runtime(program, capability_registry=registry, profile="commander_review")
        self.assertTrue(result["strict"], result)
        handler = RedOrArtifactDamageBonusHandler()
        for malformed in (
            {**raw, "schema_version": True},
            {**raw, "condition": {**raw["condition"], "target_controller_relation": "any"}},
            {**raw, "condition": {**raw["condition"], "combat": True}},
            {**raw, "modification": {"multiplier": True, "additional": 1}},
            {**raw, "modification": {"multiplier": 1, "additional": 2}},
        ):
            with self.subTest(malformed=malformed), self.assertRaises(SemanticNodeError):
                handler.validate(malformed)

        for kind, colors, types, expected in (
            ("damage", ["R"], ["creature"], True),
            ("damage", [], ["artifact"], True),
            ("damage", ["R"], ["artifact"], True),
            ("damage", ["W"], ["creature"], False),
            ("damage", ["R"], None, False),
            ("damage", "R", ["creature"], False),
            ("damage", ["R", 1], ["artifact"], False),
            ("life.change", ["R"], ["artifact"], False),
        ):
            with self.subTest(kind=kind, colors=colors, types=types):
                event = ReplaceableEvent("source-facts-test", kind, "B", {
                    "source_colors": colors, "source_types": types, "source_characteristics": ["artifact"],
                })
                self.assertIs(expected, event_field(event, DAMAGE_SOURCE_RED_OR_ARTIFACT_FIELD))


class RedOrArtifactBonusNativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.oracle_ir import register_generated_programs
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantics import SemanticRegistry

        cls.temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        folder = Path(cls.temporary.name)
        raw = folder / "original-source-bonus.json"
        effect = "{0}: This creature deals 1 damage to any target."
        rows = (
            ("Copper Furnace", "Enchantment", RedOrArtifactBonusShapeTests.text, [], {}),
            ("Saffron Sentry", "Creature — Scout", effect, ["R"], {"power": "1", "toughness": "8"}),
            ("Brass Sentry", "Artifact Creature — Scout", effect, [], {"power": "1", "toughness": "8"}),
            ("Ember Alloy", "Artifact Creature — Scout", effect, ["R"], {"power": "1", "toughness": "8"}),
            ("Pearl Sentry", "Creature — Scout", effect, ["W"], {"power": "1", "toughness": "8"}),
            ("Azure Sentry", "Creature — Scout", effect, ["U"], {"power": "1", "toughness": "8"}),
        )
        raw.write_text(json.dumps({
            "schema_version": 1, "fixture_kind": "public_exact-list_card_data",
            "source": "Original disjunctive damage source and recipient witness", "rulings": [],
            "cards": [dict(oracle_id=f"00000000-aaaa-4000-8000-{354500 + index:012d}",
                name=name, type_line=kind, oracle_text=rules, colors=colors, color_identity=colors,
                mana_cost="{0}", cmc=0, layout="normal", released_at="2026-01-01",
                legalities={"commander": "legal"}, **extra)
                for index, (name, kind, rules, colors, extra) in enumerate(rows)],
        }), encoding="utf-8")
        db_file = folder / "original-source-bonus.sqlite3"
        build_fixture_database(raw, db_file)
        cls.db = CardDatabase(db_file)
        cls.addClassCleanup(cls.db.close)
        registry = load_default_capability_registry()
        cls.semantics = SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(cls.db, cls.semantics, tuple(cls.db.iter_cards()), trust_level="provisional",
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
            capability_registry=registry, capability_profile="commander_review")

    def _game(self):
        from quorune.engine import CommanderEngine, TURN_STEPS
        from quorune.model import GameConfig, GameState, PlayerState, TurnEntry
        from quorune.turn_history_model import TurnHistory

        seats = ["A", "B"]
        state = GameState(game_id="original-red-or-artifact-damage",
            config=GameConfig(auto_draw=False, auto_pass_empty_priority=False),
            players={seat: PlayerState(seat, seat) for seat in seats}, cards={}, deck_names={},
            commander_oracle_ids={}, turn_order=seats, current_turn=TurnEntry("damage-turn", "A", False),
            last_normal_turn_player="A", turn_sequence=1, turn_history=TurnHistory(turn_sequence=1),
            started=True, active_player="A", phase="precombat_main", step="main",
            phase_index=TURN_STEPS.index(("precombat_main", "main")))
        engine = CommanderEngine(self.db, state, self.semantics)
        sources = (
            ("Copper Furnace", "observer", "A"),
            ("Saffron Sentry", "red", "A"), ("Brass Sentry", "artifact", "A"),
            ("Ember Alloy", "both", "A"), ("Pearl Sentry", "neither", "A"),
            ("Pearl Sentry", "own-recipient", "A"), ("Pearl Sentry", "other-recipient", "B"),
            ("Saffron Sentry", "foreign-red", "B"),
            ("Azure Sentry", "blue", "A"),
        )
        for name, ref, seat in sources:
            row = self.db.lookup(name, fuzzy=False)
            card = CardInstance(object_id=ref + "-physical", ref=ref, oracle_id=row.oracle_id,
                printed_name=row.name, owner=seat, controller=seat, zone="battlefield",
                acquired_control_turn_count=-1, zone_timestamp=engine._next_zone_timestamp(), known_to=seats[:])
            state.cards[card.object_id] = card
            state.players[seat].zones["battlefield"].append(card.object_id)
        engine._grant_priority("A")
        engine.pump()
        return CommanderSession(self.db, engine, StateProjector(self.db, state),
                                initial_checkpoint=checkpoint_envelope(state))

    def _act(self, game, seat, **fields):
        result = game.act(f"pilot:{seat}", fields)
        self.assertTrue(result.ok, result.summary)

    def _pass_until(self, game, predicate):
        for _ in range(20):
            pending = game.state.pending_decision
            self.assertEqual("priority", pending.kind)
            if predicate(pending):
                return
            self._act(game, pending.actors[0], action_id="pass")
        self.fail("The native damage matrix did not reach its expected boundary")

    def _value(self, game, target):
        if target in game.state.players:
            return 40 - game.state.players[target].life
        return game.state.cards[target + "-physical"].marked_damage

    def _shield(self, recipient, *, created=1, durable=False):
        from quorune.damage_modifier_state import (
            DamageModifierDuration, DamagePreventionShield, DamageSubject, PreventionMode,
        )

        return DamagePreventionShield(
            "waiting", "response", "B",
            DamageSubject(recipient.ref, recipient.kind, recipient.controller,
                          recipient.object_id, recipient.logical_object_id, recipient.owner),
            PreventionMode.AMOUNT, 1,
            DamageModifierDuration.UNTIL_USED if durable else DamageModifierDuration.UNTIL_END_OF_TURN,
            created,
        )

    def _hit(self, host, target="B", amount=1):
        from quorune.damage import damage_proposal

        return damage_proposal(host, proposal_id="hit", actor="A", source_ref="blue",
                               target=target, amount=amount, combat=False, reason="ability")

    def test_waiting_shield_survives_unrelated_damage_and_expires_or_is_spent(self):
        from quorune.damage import DamageError, commit_prepared_damage_batch, prepare_damage_batch, recipient_snapshot

        host = self._game().engine
        recipient = recipient_snapshot(host, "B", actor="A")
        shields = host.state.damage_prevention_shields
        shields.append(self._shield(recipient, created=0))
        before = authoritative_state_hash(host.state)
        with self.assertRaises(DamageError):
            prepare_damage_batch(host, (self._hit(host),))
        self.assertEqual(before, authoritative_state_hash(host.state))
        shields[0] = self._shield(recipient, created=0, durable=True)
        for target, dealt, remaining in (("A", 1, 1), ("B", 0, 0), ("B", 1, 0)):
            prepared = prepare_damage_batch(host, (self._hit(host, target),))
            self.assertEqual(dealt, commit_prepared_damage_batch(host, prepared).dealt_amount)
            self.assertEqual(remaining, len(host.state.damage_prevention_shields))

    def test_response_before_damage_and_rejection_of_late_modifier(self):
        from quorune.damage import DamageError, commit_prepared_damage_batch, prepare_damage_batch

        host = self._game().engine
        hit = self._hit(host)
        old = prepare_damage_batch(host, (hit,))
        shield = self._shield(hit.recipient)
        host.state.damage_prevention_shields.append(shield)
        before = authoritative_state_hash(host.state)
        with self.assertRaises(DamageError):
            commit_prepared_damage_batch(host, old)
        self.assertEqual(before, authoritative_state_hash(host.state))
        fresh = prepare_damage_batch(host, (hit,))
        self.assertEqual(0, commit_prepared_damage_batch(host, fresh).dealt_amount)
        dealt = commit_prepared_damage_batch(host, prepare_damage_batch(host, (hit,)))
        host.state.damage_prevention_shields.append(shield)
        self.assertEqual(1, dealt.dealt_amount)
        self.assertEqual(39, host.state.players["B"].life)

    def test_excess_routes_before_prevention_and_counts_simultaneous_damage(self):
        from dataclasses import replace
        from quorune.damage import ExcessRoute, commit_prepared_damage_batch, prepare_damage_batch, recipient_snapshot

        for other, expected in ((0, 3), (1, 4)):
            host = self._game().engine
            target = host.state.cards["other-recipient-physical"]
            target.marked_damage = 6
            hit = self._hit(host, target.ref, 5)
            if not other:
                host.state.damage_prevention_shields.append(self._shield(hit.recipient))
            route = ExcessRoute("hit", recipient_snapshot(host, "B", actor="A"))
            peer = replace(self._hit(host, target.ref, other), proposal_id="peer")
            prepared = prepare_damage_batch(host, (hit, peer), excess_route=route)
            result = commit_prepared_damage_batch(host, prepared, collect_excess=True)
            self.assertEqual(40 - expected, host.state.players["B"].life)
            self.assertEqual(7 + other, target.marked_damage)
            self.assertEqual([0], [row.amount for row in result.excess])

    def test_routing_seals_incarnation_and_uses_deathtouch(self):
        from dataclasses import replace
        from quorune.damage import DamageError, ExcessRoute, commit_prepared_damage_batch, prepare_damage_batch, recipient_snapshot

        host = self._game().engine
        hit = self._hit(host, "other-recipient", 5)
        route = ExcessRoute("hit", recipient_snapshot(host, "B", actor="A"))
        stale = replace(hit, recipient=replace(hit.recipient, logical_object_id="obsolete"))
        before = authoritative_state_hash(host.state)
        for batch in ((stale,), (hit, hit)):
            with self.assertRaises(DamageError):
                prepare_damage_batch(host, batch, excess_route=route)
        self.assertEqual(before, authoritative_state_hash(host.state))
        lethal = replace(hit, source=replace(hit.source, keywords=("deathtouch",)))
        prepared = prepare_damage_batch(host, (lethal,), excess_route=route)
        result = commit_prepared_damage_batch(host, prepared)
        self.assertEqual(5, result.dealt_amount)
        self.assertEqual(36, host.state.players["B"].life)
        self.assertEqual(1, host.state.cards["other-recipient-physical"].marked_damage)

    def test_native_red_or_artifact_source_bonus_applies_once_and_replays(self):
        game = self._game()
        for seat, source, target, expected in (
            ("A", "red", "B", 2),
            ("A", "artifact", "B", 2),
            ("A", "both", "other-recipient", 2),
            ("A", "blue", "B", 1),
            ("A", "neither", "B", 1),
            ("A", "red", "own-recipient", 1),
            ("B", "foreign-red", "A", 1),
        ):
            with self.subTest(source=source, target=target):
                self._pass_until(game, lambda pending: pending.actors == [seat])
                choices = game.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]
                ability, = (item["id"] for item in choices if item["id"].startswith(f"activate:{source}:"))
                prior = self._value(game, target)
                self._act(game, seat, action_id=ability, targets=[target], pay="auto")
                self._pass_until(game, lambda _pending: not game.state.stack)
                self.assertEqual(expected, self._value(game, target) - prior)
        location = Path(self.temporary.name) / "damage-origin-matrix"
        game.save(location)
        replay = replay_record(location, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(authoritative_state_hash(game.state), replay["final_state_hash"])


class DamageReplacementIntegrationTests(DamageReplacementPipelineBase):
    """Focused CR 120/614/615/616 damage transaction witnesses."""

    def test_damage_fidelity_pause_stops_remaining_resolution_effects(self):
        session = self.session(120461515)
        engine = session.engine
        engine.state.config.semantic_policy = "trusted_only"
        monitor_ref = engine.create_token(
            "A",
            name="Untrusted Damage Monitor",
            characteristics={
                "type_line": "Token Creature — Test",
                "power": "1",
                "toughness": "1",
            },
        )[0]
        monitor = engine._resolve_object(
            "A", monitor_ref, zones={"battlefield"}
        )
        engine.semantics.put(
            SemanticProgram(
                key=f"{monitor.oracle_id}:test:untrusted-damage",
                label="Untrusted damage trigger",
                oracle_id=monitor.oracle_id,
                ability_id="test:untrusted-damage",
                active_zone="battlefield",
                event="damage.dealt",
                effects=[],
                trust_level="provisional",
            )
        )
        source = self.add_permanent(
            engine,
            seat="A",
            name="Mishra, Eminent One",
            ref="a-pause-source",
        )
        item = StackItem(
            stack_id="damage-pause-resolution",
            ref="S-damage-pause-resolution",
            kind="triggered_ability",
            controller="A",
            label="Damage then gain life",
            source_object_id=source.object_id,
            visibility=["A", "B"],
        )
        engine.state.stack.append(item)
        life_before = engine.state.players["B"].life

        engine._continue_resolution(
            stack_ref=item.ref,
            effects=[
                {
                    "op": "damage",
                    "source": "$source",
                    "target": "B",
                    "amount": 1,
                },
                {"op": "life", "player": "B", "delta": 5},
            ],
            destination=None,
            note="fidelity stop witness",
        )

        self.assertEqual(life_before - 1, engine.state.players["B"].life)
        self.assertIsNotNone(engine._semantic_pause_annotation())
        self.assertIn(item, engine.state.stack)


    def test_infect_creature_result_commits_with_other_damage_atomically(self):
        session = self.session(120461509)
        engine = session.engine
        normal_source = self.add_permanent(
            engine,
            seat="A",
            name="Mishra, Eminent One",
            ref="a-normal-source",
        )
        target = self.add_permanent(
            engine,
            seat="B",
            name="White Knight",
            ref="b-target",
        )
        infect_ref = engine.create_token(
            "A",
            name="Infect Source",
            characteristics={
                "type_line": "Token Creature — Test",
                "power": "1",
                "toughness": "1",
                "keywords": ["Infect"],
                "colors": ["G"],
            },
        )[0]
        infect_source = engine._resolve_object(
            "A", infect_ref, zones={"battlefield"}
        )
        life_before = engine.state.players["B"].life
        prepared = prepare_damage_batch(
            engine,
            (
                self.proposal(
                    engine,
                    source=normal_source,
                    target="B",
                    event_id="damage:valid-first",
                ),
                self.proposal(
                    engine,
                    source=infect_source,
                    target=target,
                    amount=1,
                    event_id="damage:infect-second",
                ),
            ),
        )

        result = commit_prepared_damage_batch(engine, prepared)
        self.assertEqual(life_before - 3, engine.state.players["B"].life)
        self.assertEqual(0, target.marked_damage)
        self.assertEqual(1, target.counters["-1/-1"])
        self.assertEqual(4, result.dealt_amount)
        self.assertEqual(
            {"life.change", "counter.place"},
            {event.kind for event in result.result_events},
        )


    def test_mana_ability_damage_choice_resumes_exact_activation(self):
        session = self.session(120461510)
        engine = session.engine
        self.add_permanent(
            engine,
            seat="A",
            name="Furnace of Rath",
            ref="a-furnace-one",
        )
        source = self.add_permanent(
            engine,
            seat="B",
            name="Elves of Deep Shadow",
            ref="b-pain-source",
        )
        life_before = engine.state.players["B"].life

        apply_mana_mode_effects(
            engine,
            "B",
            ({"op": "damage_self", "amount": 1},),
            source=source,
        )
        self.assertEqual(life_before - 2, engine.state.players["B"].life)

        self.add_permanent(
            engine,
            seat="A",
            name="Furnace of Rath",
            ref="a-furnace-two",
        )
        life_before_choice = engine.state.players["B"].life
        engine.state.active_player = "B"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.priority_player = "B"
        engine.state.priority_passes = []
        engine.state.players["B"].turns_begun = (
            source.acquired_control_turn_count + 1
        )
        ability = next(
            candidate
            for candidate in engine._activated_abilities(source)
            if "Add {B}" in candidate.effect_text
        )
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine._grant_priority("B")
        engine._issue_priority("B")
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        legal = engine.state.pending_decision.payload_by_actor["B"]["legal"]
        activate = next(
            action
            for action in legal["actions"]
            if action.get("source") == source.ref
            and action.get("ability") == ability.ability_id
        )
        stack_before_choice = tuple(item.ref for item in engine.state.stack)
        result = session.act(
            "pilot:B",
            {
                "action_id": activate["id"],
                "choices": {"mana_output": {"B": 1}},
            },
        )
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("replacement.order", engine.state.pending_decision.kind)
        self.assertFalse(engine.state.cards[source.object_id].tapped)
        self.assertEqual(0, engine.state.players["B"].mana_pool["B"])
        self.assertEqual(life_before_choice, engine.state.players["B"].life)
        self.assertEqual(
            stack_before_choice, tuple(item.ref for item in engine.state.stack)
        )

        projected = StateProjector(self.db, engine.state)._decision("pilot:B")
        self.assertIsNotNone(projected)
        self.assertIsNone(
            StateProjector(self.db, engine.state)._decision("pilot:A")
        )
        selected = projected["ctx"]["options"][0]["id"]
        result = session.act(
            "pilot:B",
            {
                "action_id": "choose",
                "choices": {"replacement": selected},
            },
        )
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(engine.state.cards[source.object_id].tapped)
        self.assertEqual(1, engine.state.players["B"].mana_pool["B"])
        self.assertEqual(life_before_choice - 4, engine.state.players["B"].life)
        expected_hash = authoritative_state_hash(engine.state)

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "mana-damage-replacement-record"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])


    def test_validation_failure_is_atomic_before_any_damage_result(self):
        session = self.session(120461504)
        engine = session.engine
        _furnace, defender, source = self.stage_sources(engine)
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(DamageError, "selections"):
            prepare_damage_batch(
                engine,
                (
                    self.proposal(
                        engine,
                        source=source,
                        target=defender,
                        amount=0,
                    ),
                ),
                selections=("not-applicable",),
            )
        self.assertEqual(before, authoritative_state_hash(engine.state))


    def test_combat_replacement_choice_is_seat_scoped_and_precommit(self):
        session = self.session(120461505)
        engine = session.engine
        _furnace, defender, source = self.stage_sources(engine)
        engine.state.active_player = "A"
        engine.state.phase = "combat"
        engine.state.step = "combat_damage"
        life_before = engine.state.players["B"].life

        waiting = engine._apply_combat_assignments(
            [{"source": source.ref, "target": defender.ref, "amount": 3}]
        )
        self.assertTrue(waiting)
        self.assertEqual(0, defender.marked_damage)
        self.assertEqual(life_before, engine.state.players["B"].life)
        decision = engine.state.pending_decision
        self.assertIsNotNone(decision)
        self.assertEqual("replacement.order", decision.kind)
        self.assertEqual(["B"], decision.actors)

        projector = StateProjector(self.db, engine.state)
        projected_b = projector._decision("pilot:B")
        self.assertIsNotNone(projected_b)
        self.assertIsNone(projector._decision("pilot:A"))
        serialized = json.dumps(projected_b, sort_keys=True)
        self.assertNotIn("replacement_batch", serialized)
        self.assertNotIn("replacement_effects", serialized)
        self.assertNotIn(defender.object_id, serialized)

        selected = next(
            option["id"]
            for option in projected_b["ctx"]["options"]
            if "fixed" in option["id"]
        )
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        accepted = session.act(
            "pilot:B",
            {
                "action_id": "choose",
                "choices": {"replacement": selected},
            },
        )
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(4, defender.marked_damage)
        self.assertIsNotNone(engine.state.pending_decision)
        self.assertEqual("priority", engine.state.pending_decision.kind)
        expected_hash = authoritative_state_hash(engine.state)

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "combat-damage-replacement-record"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_permuted_combat_assignment_has_identical_replacement_replay(self):
        session = self.session(120461516)
        engine = session.engine
        _furnace, defender, _ordinary_source = self.stage_sources(engine)
        attacker_ref = engine.create_token(
            "A",
            name="Canonical Trampler",
            characteristics={
                "type_line": "Token Creature — Beast",
                "power": "5",
                "toughness": "5",
                "keywords": ["Trample"],
            },
        )[0]
        attacker = engine._resolve_object(
            "A", attacker_ref, zones={"battlefield"}
        )
        attacker.attacking = "B"
        defender.blocking = attacker.object_id
        defender.marked_damage = max(
            0, engine._numeric_stat(defender.object_id, "toughness") - 1
        )
        engine.state.active_player = "A"
        engine.state.phase = "combat"
        engine.state.step = "combat_damage"
        engine.state.combat = CombatState(
            attackers_declared=True,
            blockers_declared=True,
            attackers={attacker.object_id: "B"},
            attack_target_context={
                attacker.object_id: {
                    "target": "B",
                    "kind": "player",
                    "defending_player": "B",
                }
            },
            defending_players=["B"],
            blockers={attacker.object_id: [defender.object_id]},
        )
        engine._begin_combat_damage()
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        assignments = [
            {
                "source": attacker.ref,
                "target": defender.ref,
                "amount": 1,
            },
            {"source": attacker.ref, "target": "B", "amount": 4},
        ]

        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary) / "canonical-base"
            session.save(base)
            outcomes = []
            for index, submitted in enumerate(
                (assignments, list(reversed(assignments)))
            ):
                candidate = CommanderSession.load(self.db, base)
                accepted = candidate.act(
                    "pilot:A",
                    {"a": "dmg", "assignments": submitted},
                )
                self.assertTrue(accepted.ok, accepted.summary)
                decision = candidate.state.pending_decision
                self.assertIsNotNone(decision)
                self.assertEqual("replacement.order", decision.kind)
                projected = StateProjector(self.db, candidate.state)._decision(
                    "pilot:B"
                )
                selected = next(
                    option["id"]
                    for option in projected["ctx"]["options"]
                    if "fixed" in option["id"]
                )
                replacement_shape = json.dumps(
                    {
                        "kind": decision.kind,
                        "actors": decision.actors,
                        "continuation": decision.continuation,
                        "options": projected["ctx"]["options"],
                    },
                    sort_keys=True,
                )
                chosen = candidate.act(
                    "pilot:B",
                    {
                        "action_id": "choose",
                        "choices": {"replacement": selected},
                    },
                )
                self.assertTrue(chosen.ok, chosen.summary)
                assigned_event = next(
                    value
                    for value in candidate.state.events
                    if value.code == "combat.damage.assigned"
                )
                damage_event = next(
                    value
                    for value in candidate.state.events
                    if value.code == "combat.damage"
                )
                artifact = next(
                    row for row in StateProjector(self.db, candidate.state)._events("spectator", assigned_event.event_id)
                    if row["id"] == damage_event.event_id
                )
                motion = artifact["motion"]
                self.assertEqual(damage_event.details["damage_step"], motion["step"])
                player_hits = [hit for hit in motion["hits"] if hit["recipient"] == {"kind": "seat", "ref": "B"}]
                committed_amounts = [row["amount"] for row in damage_event.details["damage_events"]
                                     if row["target_kind"] == "player" and row["target"] == "B" and row["amount"] > 0]
                self.assertTrue(player_hits)
                self.assertEqual(committed_amounts, [hit["amount"] for hit in player_hits])
                self.assertNotIn("d", artifact)
                record_dir = Path(temporary) / f"canonical-{index}"
                candidate.save(record_dir)
                replay = replay_record(record_dir, self.db, verify=True)
                self.assertTrue(replay["ok"], replay)
                outcomes.append(
                    {
                        "canonical": assigned_event.details["assignments"],
                        "proposal_id": assigned_event.details["proposal_id"],
                        "replacement": replacement_shape,
                        "damage_events": damage_event.details["damage_events"],
                        "state_hash": authoritative_state_hash(candidate.state),
                        "replay_hash": replay["final_state_hash"],
                    }
                )

        self.assertEqual(outcomes[0], outcomes[1])


    def test_semantic_damage_replacement_choice_replays_exactly(self):
        session = self.session(120461506)
        engine = session.engine
        _furnace, defender, source = self.stage_sources(engine)
        program = SemanticProgram(
            key="test:damage-replacement-replay",
            label="Replay a damage replacement choice",
            effects=[
                {
                    "op": "damage",
                    "source": "$source",
                    "target": defender.ref,
                    "amount": 3,
                }
            ],
            trust_level="provisional",
        )
        engine.semantics.put(program)
        engine.state.stack.append(
            StackItem(
                stack_id="damage-replacement-replay",
                ref="S-damage-replacement-replay",
                kind="triggered_ability",
                controller="A",
                label=program.label,
                source_object_id=source.object_id,
                semantic_key=program.key,
                visibility=["A", "B"],
            )
        )
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine._grant_priority("A")
        engine._issue_priority("A")
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        for principal in ("pilot:A", "pilot:B"):
            result = session.act(principal, {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual(
            "replacement.order", engine.state.pending_decision.kind
        )
        projected = StateProjector(self.db, engine.state)._decision("pilot:B")
        selected = next(
            option["id"]
            for option in projected["ctx"]["options"]
            if "fixed" in option["id"]
        )
        result = session.act(
            "pilot:B",
            {
                "action_id": "choose",
                "choices": {"replacement": selected},
            },
        )
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(4, defender.marked_damage)
        expected_hash = authoritative_state_hash(engine.state)

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "damage-replacement-record"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(3, replay["commands"])
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_additive_and_double_damage_order_is_scoped_and_replays_exactly(self):
        session = self.session(120461517)
        engine = session.engine
        furnace = self.add_permanent(
            engine,
            seat="A",
            name="Furnace of Rath",
            ref="a-furnace",
        )
        jaya = self.add_permanent(
            engine,
            seat="A",
            name="Jaya, Venerated Firemage",
            ref="a-jaya",
        )
        jaya.counters["loyalty"] = 5
        source = self.add_permanent(
            engine,
            seat="A",
            name="Mishra, Eminent One",
            ref="a-red-source",
        )
        self.assertTrue(furnace and jaya and source)
        program = SemanticProgram(
            key="test:additive-damage-replacement-replay",
            label="Order additive and doubling damage replacements",
            effects=[
                {
                    "op": "damage",
                    "source": "$source",
                    "target": "B",
                    "amount": 2,
                }
            ],
            trust_level="provisional",
        )
        engine.semantics.put(program)
        engine.state.stack.append(
            StackItem(
                stack_id="additive-damage-replacement-replay",
                ref="S-additive-damage-replacement-replay",
                kind="triggered_ability",
                controller="A",
                label=program.label,
                source_object_id=source.object_id,
                semantic_key=program.key,
                visibility=["A", "B"],
            )
        )
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine._grant_priority("A")
        engine._issue_priority("A")
        life_before = engine.state.players["B"].life
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        for principal in ("pilot:A", "pilot:B"):
            result = session.act(principal, {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual("replacement.order", engine.state.pending_decision.kind)
        projected = StateProjector(self.db, engine.state)._decision("pilot:B")
        additive = next(
            option["id"]
            for option in projected["ctx"]["options"]
            if "quantity.v2" in option["id"]
        )
        hidden = StateProjector(self.db, engine.state)._decision("pilot:A")
        self.assertIsNone(hidden)
        chosen = session.act(
            "pilot:B",
            {
                "action_id": "choose",
                "choices": {"replacement": additive},
            },
        )
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertEqual(life_before - 6, engine.state.players["B"].life)
        expected_hash = authoritative_state_hash(engine.state)

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "additive-damage-replacement-record"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(3, replay["commands"])
        self.assertEqual(expected_hash, replay["final_state_hash"])

        own = self.session(120461518)
        own_engine = own.engine
        self.add_permanent(
            own_engine,
            seat="A",
            name="Furnace of Rath",
            ref="a-own-furnace",
        )
        own_jaya = self.add_permanent(
            own_engine,
            seat="A",
            name="Jaya, Venerated Firemage",
            ref="a-own-jaya",
        )
        prepared = prepare_damage_batch(
            own_engine,
            (
                self.proposal(
                    own_engine,
                    source=own_jaya,
                    target="B",
                    amount=2,
                    event_id="damage:jaya-own-source",
                ),
            ),
        )
        committed = commit_prepared_damage_batch(own_engine, prepared)
        self.assertEqual(4, committed.events[0].dealt_amount)

    def test_torbran_adds_only_to_red_sources_hitting_opposing_subjects(self):
        session = self.session(120461519)
        engine = session.engine
        self.add_permanent(
            engine,
            seat="A",
            name="Torbran, Thane of Red Fell",
            ref="a-torbran",
        )
        red = self.add_permanent(
            engine,
            seat="A",
            name="Mishra, Eminent One",
            ref="a-torbran-red-source",
        )
        white = self.add_permanent(
            engine,
            seat="A",
            name="White Knight",
            ref="a-torbran-white-source",
        )
        multitype_ref = engine.create_token(
            "B",
            name="Additive Damage Multitype",
            characteristics={
                "type_line": "Token Creature Planeswalker — Test",
                "power": "10",
                "toughness": "10",
                "loyalty": "10",
                "colors": ["U"],
            },
        )[0]
        multitype = engine._resolve_object(
            "B", multitype_ref, zones={"battlefield"}
        )
        opposing = commit_prepared_damage_batch(
            engine,
            prepare_damage_batch(
                engine,
                (
                    self.proposal(
                        engine,
                        source=red,
                        target="B",
                        amount=2,
                        event_id="damage:torbran-opponent",
                    ),
                ),
            ),
        )
        own = commit_prepared_damage_batch(
            engine,
            prepare_damage_batch(
                engine,
                (
                    self.proposal(
                        engine,
                        source=red,
                        target="A",
                        amount=2,
                        event_id="damage:torbran-controller",
                    ),
                ),
            ),
        )
        nonred = commit_prepared_damage_batch(
            engine,
            prepare_damage_batch(
                engine,
                (
                    self.proposal(
                        engine,
                        source=white,
                        target="B",
                        amount=2,
                        event_id="damage:torbran-nonred",
                    ),
                ),
            ),
        )
        permanent = commit_prepared_damage_batch(
            engine,
            prepare_damage_batch(
                engine,
                (
                    self.proposal(
                        engine,
                        source=red,
                        target=multitype,
                        amount=2,
                        event_id="damage:torbran-multitype",
                    ),
                ),
            ),
        )
        self.assertEqual(4, opposing.events[0].dealt_amount)
        self.assertEqual(2, own.events[0].dealt_amount)
        self.assertEqual(2, nonred.events[0].dealt_amount)
        self.assertEqual(4, permanent.events[0].dealt_amount)
        self.assertEqual(4, multitype.marked_damage)
        self.assertEqual(6, multitype.counters["loyalty"])



if __name__ == "__main__":
    unittest.main()


class NamedSourceDamageModifierNativeTests(InheritedNativeFixture, unittest.TestCase):
    OBSERVER = 'Lantern Pressure Valve'
    DEALER = 'Basin Lookout'
    RETREAT = 'Dislodged Mooring'

    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from test_damage_replacement_model import NamedSourceDamageModifierShapeTests

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / 'tests/fixtures/bound-effect-program-cards.json').read_bytes())

        def row(index, name, kind, body, **stats):
            return dict(base['cards'][0]) | dict(oracle_id=f'00000000-0000-4000-8000-{993290 + index:012d}',
                name=name, oracle_text=body, type_line=kind, mana_cost='{W}', cmc=1,
                colors=['W'], color_identity=['W'], power=None, toughness=None, keywords=[]) | stats

        rows = [row(0, cls.OBSERVER, 'Enchantment', NamedSourceDamageModifierShapeTests.TEXT),
                row(1, cls.DEALER, 'Creature — Scout', '{0}: This creature deals 1 damage to any target.', power='1', toughness='8'),
                row(2, cls.RETREAT, 'Instant', "Return target permanent to its owner's hand.")]
        fixture = folder / 'original-source-counter-damage.json'
        fixture.write_text(json.dumps({**base, 'cards': [*base['cards'][:2], *rows], 'rulings': []}), encoding='utf-8')
        path = folder / 'original-source-counter-damage.sqlite3'
        build_fixture_database([fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = 'Generic Bound Commander'
        cls.deck = DeckDefinition('Original source-held damage counters', [DeckEntry(commander, 1, 'commander'),
                                  DeckEntry('Generic Bound Plains', 30)], [commander])

    def _ping(self, game, seat, dealer, target):
        self.priority(game, seat)
        packet = game.packet(f'pilot:{seat}', full=True)
        chosen, = (row for row in packet['decision']['ctx']['legal']['actions'] if row['id'].startswith(f'activate:{dealer.ref}:'))
        result = game.act(f'pilot:{seat}', {'action_id':chosen['id'], 'targets':[target], 'pay':'auto'})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))

    def _original_case(self, initial, movement, *, replay=True):
        game = self.session(934290 + initial)
        modifier = self.add(game.engine, self.OBSERVER, ref='counter-damage-modifier')
        modifier.counters.update({'charge': initial, 'time': 11})
        origin = modifier.logical_object_id
        opposing_modifier = self.add(game.engine, self.OBSERVER, seat='D', ref='other-controller-modifier')
        opposing_modifier.counters['charge'] = 12
        friendly = self.add(game.engine, self.DEALER, ref='counter-damage-friendly')
        friendly.acquired_control_turn_count = -1
        friendly.counters['charge'] = 9
        foreign = self.add(game.engine, self.DEALER, seat='C', ref='counter-damage-foreign')
        own_target = self.add(game.engine, self.DEALER, ref='counter-damage-own-recipient')
        enemy_target = self.add(game.engine, self.DEALER, seat='B', ref='counter-damage-enemy-recipient')
        retreat = self.add(game.engine, self.RETREAT, zone='hand')
        for i in range(2):
            self.add(game.engine, 'Generic Bound Plains', ref=f'counter-damage-land-{i}')
        for card in (modifier, opposing_modifier, friendly, foreign, retreat):
            self.assert_closed(game, card)
        self.prepare(game)
        self.checkpoint(game)
        if movement != 'stays':
            self.cast(game, 'A', retreat, [modifier.ref])
            self.assertIsNone(self.resolve(game))
            returning = game.state.cards[modifier.object_id]
            self.assertEqual('hand', returning.zone)
            if movement == 'reenters':
                self.cast(game, 'A', returning)
                self.assertIsNone(self.resolve(game))
                later = game.state.cards[modifier.object_id]
                self.assertNotEqual(origin, later.logical_object_id)
                self.assertEqual(0, later.counters.get('charge', 0))
        if replay:
            game = self.replay(game, load=True)
        extra = initial if movement == 'stays' else 0
        initial_life = game.state.players['B'].life
        self._ping(game, 'A', friendly, 'B')
        self.assertEqual(initial_life - 1 - extra, game.state.players['B'].life,
                         'the additional damage must use active modifier counters only')
        self._ping(game, 'A', friendly, enemy_target.ref)
        self._ping(game, 'A', friendly, own_target.ref)
        self.assertEqual(1 + extra, game.state.cards[enemy_target.object_id].marked_damage)
        self.assertEqual(1, game.state.cards[own_target.object_id].marked_damage)
        initial_life = game.state.players['A'].life
        self._ping(game, 'C', foreign, 'A')
        self.assertEqual(initial_life - 1, game.state.players['A'].life)
        if replay:
            self.replay(game, load=True)

    def test_actual_damage_distinguishes_zero_departure_reentry_and_true_source(self):
        for starting, movement in ((2, 'stays'), (0, 'stays'), (2, 'departs'), (2, 'reenters')):
            with self.subTest(starting=starting, movement=movement):
                self._original_case(starting, movement)

    def test_mutating_the_live_counter_operand_is_killed(self):
        from unittest.mock import patch

        with patch('quorune.semantic_runtime.damage_replacements.native_source_counter_damage_amount', return_value=4):
            with self.assertRaisesRegex(AssertionError, 'additional damage must use active modifier counters only'):
                self._original_case(2, 'stays', replay=False)
