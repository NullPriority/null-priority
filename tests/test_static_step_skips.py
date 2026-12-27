from __future__ import annotations

import scenario_protocol_fixture as scenario
import native_database_fixture as native_fixture
from copy import deepcopy
from dataclasses import replace
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from fixture_db_support import write_fixture_card_subset
from inherited_composition_fixture import InheritedNativeFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from scripts.build_test_database import build_fixture_database
from test_qualified_zone_event_queries import query_record
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import (
    CapabilityRegistry, load_default_capability_registry, read_capability_registry_document,
)
from quorune.rules.scheduled_turn_skip_shapes import is_closed_scheduled_turn_skip_program
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.compiler.untap_step_templates import static_turn_step_skip_handler
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.replacement.model import ReplacementEffectError
from quorune.replacement.replay import ReplacementContinuation
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.untap_steps import STATIC_STEP_SKIP_CAPABILITY, StaticTurnStepSkipHandler
from quorune.turn_skip_model import (
    TURN_SKIP_CAPABILITY, UPKEEP_SKIP_CAPABILITY, TurnBoundary, TurnSkipScope, TurnSkipSpec,
)
from quorune.turn_skip_replacements import drain_skip_followups, schedule_skip_then_lose_life
from quorune.turn_step_owner import TURN_STEPS


# CR 503, 603, 608.2d, 614.10, 616.1 and pinned rulings 32733-32735.
# On B's actual upkeep an opposing A's trigger lets B alone choose at resolution.
# Draw omits every draw step but no spell draws. Main omits both ordinary mains
# and inserted mains. Combat leaves the following main intact. Duplicate choices
# are legal, a skipped upkeep gives no choice, and nothing follows B to a new turn.
_UPKEEP_SKIP_TEXT = (
    "At the beginning of each opponent's upkeep, that player chooses draw step, main phase, or combat phase. "
    "The player skips each instance of the chosen step or phase this turn."
)


class StaticStepSkipCompilerTests(unittest.TestCase):
    def test_fatespinner_source_and_cast(self):
        registry = load_default_capability_registry()
        card = query_record(_UPKEEP_SKIP_TEXT)
        ir = compile_oracle_card(card, capability_registry=registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual((0, len(_UPKEEP_SKIP_TEXT)), (node.span.start, node.span.end))
        self.assertEqual(("triggered_ability", "step.begin", "battlefield"),
                         (node.kind, node.event, node.active_zone))
        self.assertIsNone(node.target_schema)
        effect, = node.effects
        self.assertEqual(("choose_option", "$context.player"), (effect["op"], effect["player"]))
        self.assertEqual(["draw", "main", "combat"], [o["id"] for o in effect["options"]])
        self.assertTrue({UPKEEP_SKIP_CAPABILITY, TURN_SKIP_CAPABILITY} <= set(node.capability_dependencies))
        # A spell with just the result cannot borrow an opponent's upkeep event.
        spell = replace(card, type_line="Sorcery", power=None, toughness=None,
                        oracle_text=_UPKEEP_SKIP_TEXT.split(", ", 1)[1])
        self.assertNotEqual("exact", compile_oracle_card(spell, capability_registry=registry).status)

    def test_fatespinner_altered_text_and_withdrawal(self):
        registry = load_default_capability_registry()
        for altered in ("each player's upkeep", "your upkeep", "each opponent's draw step"):
            card = query_record(_UPKEEP_SKIP_TEXT.replace("each opponent's upkeep", altered))
            self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=registry).status)
        for old, new in (("that player chooses", "you choose"), ("main phase", "end step"),
                         ("each instance", "the next instance"), ("this turn.", "next turn."),
                         ("this turn.", "this turn. Draw a card.")):
            with self.subTest(new=new):
                card = query_record(_UPKEEP_SKIP_TEXT.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=registry).status)
        card = query_record(_UPKEEP_SKIP_TEXT)
        for profile in ("traditional", "commander_review"):
            with self.subTest(profile=profile):
                unbound = compile_oracle_card(card, capability_registry=None, capability_profile=profile)
                self.assertNotEqual("exact", unbound.status)
                blockers = {blocker for residual in unbound.material_residuals for blocker in residual.blockers}
                self.assertIn("mechanic:fixed-scheduled-turn-skip", blockers)
                for capability in (UPKEEP_SKIP_CAPABILITY, TURN_SKIP_CAPABILITY):
                    self.assertIn(f"capability:{capability}", blockers)
        for capability in (UPKEEP_SKIP_CAPABILITY, TURN_SKIP_CAPABILITY):
            raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
            row = next(row for row in raw["capabilities"] if row["id"] == capability)
            row.update(status="blocked", blockers=["Withdrawn for the dependency witness"])
            withheld = CapabilityRegistry(raw)
            withheld.mark_evidence_verified(registry.evidence_fingerprint)
            denied = compile_oracle_card(card, capability_registry=withheld)
            self.assertNotEqual("exact", denied.status)
            self.assertTrue(any(capability in blocker for residual in denied.material_residuals
                                for blocker in residual.blockers))

    def test_closed_step_scope_and_hellbent_descriptors(self):
        handler = StaticTurnStepSkipHandler()
        for text, step, scope, empty in (
            ("Skip your draw step.", "draw", "source_controller", False),
            ("Players skip their untap steps.", "untap", "all_players", False),
            ("Each player skips their untap step.", "untap", "all_players", False),
            ("Players skip their upkeep steps.", "upkeep", "all_players", False),
            ("Hellbent — Skip your upkeep step if you have no cards in hand.", "upkeep", "source_controller", True),
        ):
            with self.subTest(text=text):
                _, descriptor, capability = static_turn_step_skip_handler(text)
                value = handler.validate(descriptor)
                self.assertEqual((step, scope, empty), (value.step, value.scope, value.requires_empty_hand))
                self.assertEqual(STATIC_STEP_SKIP_CAPABILITY, capability)
        for text in (
            "Target player skips their next draw step.",
            "Skip your next untap step.",
            "If you would draw a card, skip that draw instead.",
            "Skip your draw step if you have no cards in hand.",
            "Players skip their cleanup steps.",
        ):
            self.assertIsNone(static_turn_step_skip_handler(text))
        _, descriptor, _ = static_turn_step_skip_handler("Skip your draw step.")
        for changed in ({"schema_version": True}, {"step": "cleanup"}, {"scope": "target_player"},
                        {"requires_empty_hand": 1}, {"requires_empty_hand": True}, {"player": "A"}):
            with self.subTest(changed=changed), self.assertRaises(SemanticNodeError):
                handler.validate({**descriptor, **changed})


class StaticStepSkipNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "static-step-skips.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "static-step-skip-cards.json",
            write_fixture_card_subset(fixtures, path.parent, "pinned-ci-backfill-part-01-cards.json", {"Fatespinner"}),
            write_fixture_card_subset(fixtures, path.parent, "activation-view-equivalence-cards.json", {"Stifle"}),
            write_fixture_card_subset(fixtures, path.parent, "qualified-attack-cards.json", {"Island"}),
        ], path)
        native_fixture.finish_bound_native_database(cls, path, deck_name="Static step skips", land_count=32)

    def end_step_before(self, session, seat):
        previous = session.state.turn_order[session.state.turn_order.index(seat) - 1]
        self.prepare(session, actor=previous, active=previous)
        state = session.state
        state.last_normal_turn_player = previous
        if state.current_turn is not None:
            state.current_turn = replace(state.current_turn, player=previous)
        state.phase, state.step = "ending", "end_step"
        state.phase_index = TURN_STEPS.index((state.phase, state.step))
        session.engine.permissions.invalidate_current()
        state.pending_decision = None
        session.engine._grant_priority(previous)
        session.engine.pump()
        self.checkpoint(session)

    def first_main(self, session, seat):
        self.until(session, lambda s: (s.state.active_player, s.state.phase) == (seat, "precombat_main"))

    def began(self, session, step):
        return any(
            event.code == "step.begin" and event.turn_sequence == session.state.turn_sequence
            and event.phase == "beginning" and event.step == step
            for event in session.state.events
        )

    def _opponent_upkeep(self, seed, *, copies=1, seat="B"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        for i in range(copies):
            source = self.add(game.engine, "Fatespinner", ref=f"spinner-{i}")
            self.assert_closed(game, source)
        self.end_step_before(game, seat)
        self.until(game, lambda s: s.state.active_player == seat and s.state.step == "upkeep"
                   and s.state.pending_decision.kind == "priority")
        self.assertEqual(copies, len(game.state.stack))
        return game

    def _skip_choice(self, game, choice, seat="B"):
        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        self.assertEqual("semantic.choice", decision.kind)
        self.assertEqual(["pilot:" + seat], list(game.pending_principals()))
        scenario.accepted_action(self, game.act, "pilot:" + seat, {"action_id": "choose", "choice": choice})

    def test_fatespinner_affected_player_only(self):
        for seat, choice in zip("BCD", ("draw", "main", "combat"), strict=True):
            with self.subTest(seat=seat, choice=choice):
                game = self._opponent_upkeep(614_110_000 + ord(seat), seat=seat)
                trigger, = game.state.stack
                self.assertEqual(("A", seat, "upkeep"),
                                 (trigger.controller, trigger.context["player"], trigger.context["step"]))
                self.assertFalse(trigger.targets)
                self.assertFalse(game.state.scheduled_turn_skips)
                self._skip_choice(game, choice, seat)
                grant, = game.state.scheduled_turn_skips
                self.assertEqual((seat, choice, "all_of_this_turn", game.state.turn_sequence),
                                 (grant.player, grant.spec.boundary.value, grant.spec.scope.value, grant.turn_sequence))
                self.assertFalse(grant.applies("A", grant.spec.boundary, game.state.turn_sequence))
                self.replay(game, load=True)

    def test_fatespinner_opponent_and_team(self):
        from quorune.rules.variant_spec import Attack, Variant, VariantSpec
        from quorune.trigger_processing import collect_trigger_items

        game = self.session(614_110_001)
        source = self.add(game.engine, "Fatespinner")
        self.assert_closed(game, source)
        self.end_step_before(game, "A")
        self.first_main(game, "A")
        self.assertTrue(self.began(game, "upkeep"))
        self.assertFalse(game.state.stack)
        self.assertFalse(game.state.scheduled_turn_skips)
        self.replay(game, load=True)
        game.state.config.multiplayer = VariantSpec(
            Variant.ALTERNATING_TEAMS, tuple("ABCD"), ("X", "Y", "X", "Y"), Attack.MULTIPLE, None, False,
        )
        for seat, count in (("A", 0), ("C", 0), ("B", 1), ("D", 1)):
            game.state.active_player = seat
            triggers = collect_trigger_items(
                game.engine, "step.begin", {"phase": "beginning", "step": "upkeep", "player": seat},
            )
            self.assertEqual(count, sum(item.source_object_id == source.object_id for item in triggers))

    def test_fatespinner_authority_and_privacy(self):
        game = self.session(614_110_002)
        self.add(game.engine, "Fatespinner")
        secret = self.add(game.engine, "Generic Bound Body", zone="hand", seat="D", ref="private-untouched")
        self.end_step_before(game, "B")
        self.until(game, lambda s: s.state.pending_decision.kind == "semantic.choice")
        self.assertEqual(["pilot:B"], list(game.pending_principals()))
        packet = game.packet("pilot:B", full=True)
        self.assertNotIn(secret.ref, json.dumps(packet))
        self.assertEqual(["draw", "main", "combat"],
                         [o["id"] for o in packet["decision"]["ctx"]["options"]])
        self.assertNotIn("then_by_choice", json.dumps(packet["decision"]))
        command = {"action_id": "choose", "choice": "draw"}
        for seat in "ACD":
            principal = "pilot:" + seat
            self.assertIsNone(game.packet(principal, full=True)["decision"])
            assert_rejected_action_preserves_state_hash(self, game, principal, command)
        for invalid in ("untap", "turn", "cleanup", "main_phase", "decline", ""):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:B", {**command, "choice": invalid})
        scenario.accepted_action(self, game.act, "pilot:B", command)
        self.first_main(game, "B")
        self.assertFalse(self.began(game, "draw"))
        self.replay(game, load=True)

    def test_fatespinner_chooser_resumes_once(self):
        game = self._opponent_upkeep(614_110_003)
        trigger, = game.state.stack
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertFalse(game.state.scheduled_turn_skips)
        game = self.replay(game, load=True)
        command = {"action_id": "choose", "choice": "main"}
        scenario.accepted_action(self, game.act, "pilot:B", command)
        self.assertFalse(game.state.stack)
        self.assertEqual("priority", game.state.pending_decision.kind)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        self.assertEqual(1, len(game.state.scheduled_turn_skips))
        chosen, = [e for e in game.state.events if e.code == "semantic.option.chosen"]
        self.assertEqual(("B", trigger.ref, "main"), (chosen.actor, chosen.details["stack"], chosen.details["choice"]))
        self.until(game, lambda s: s.state.step == "end_step")
        self.assertFalse(any(e.code == "step.begin" and e.step == "main"
                             and e.turn_sequence == game.state.turn_sequence for e in game.state.events))
        self.replay(game, load=True)

    def test_fatespinner_malformed_and_departed(self):
        from quorune.semantic_runtime.scheduled_turn_skip import prepare_upkeep_skip

        game = self._opponent_upkeep(614_110_004)
        trigger, = game.state.stack
        effect, = game.engine.semantics.get(trigger.semantic_key).effects
        resolving = replace(trigger, context={**trigger.context, "currently_resolving": True})
        before = authoritative_state_hash(game.state)
        for change in ({"player": "A"}, {"player": "C"}, {"step": "draw"}, {"event": "turn.begin"},
                       {"source_zone": "hand"}, {"currently_resolving": False}):
            altered = replace(resolving, context={**resolving.context, **change})
            with self.subTest(change=change), self.assertRaises(SemanticNodeError):
                prepare_upkeep_skip(game.engine, altered, effect, 0)
        for edits in ({"upkeep_skip_choice": True}, {"player": "$controller"},
                      {"options": []}, {"then_by_choice": {}}):
            with self.subTest(edits=edits), self.assertRaises(SemanticNodeError):
                prepare_upkeep_skip(game.engine, resolving, {**effect, **edits}, 0)
        self.assertEqual(before, authoritative_state_hash(game.state))
        scenario.accepted_action(self, game.act, "pilot:B",
                                 {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertFalse(game.state.players["B"].in_game)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.scheduled_turn_skips)
        self.assertFalse(any(e.code == "semantic.option.chosen" for e in game.state.events))
        self.replay(game, load=True)

    def test_fatespinner_rollback_and_replay(self):
        game = self._opponent_upkeep(614_110_005)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        command = {"action_id": "choose", "choice": "combat"}
        game = self.replay(game, load=True)
        continuation = game.state.pending_decision.continuation
        effect = continuation["effect"]
        branch, = effect["then_by_choice"]["combat"]
        original = dict(branch)
        for edits in ({"turn_sequence": game.state.turn_sequence + 1}, {"player": "C"},
                      {"boundary": "main"}, {"stack": "foreign"}, {"upkeep_skip_choice": True}):
            with self.subTest(edits=edits):
                # Reject stale branches before any durable choice or grant.
                rows = game.state.pending_decision.continuation["effect"]["then_by_choice"]
                rows["combat"] = [{**original, **edits}]
                assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
                self.assertFalse(game.state.scheduled_turn_skips)
                self.assertFalse(any(e.code == "semantic.option.chosen" for e in game.state.events))
        # Do not let removal of every branch marker evade the owning program.
        rows = game.state.pending_decision.continuation["effect"]["then_by_choice"]
        rows["combat"] = [original]
        saved = deepcopy(rows)
        for boundary in rows:
            rows[boundary] = [{"op": "lose_life", "player": "C", "amount": 7}]
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        self.assertEqual(40, game.state.players["C"].life)
        game.state.pending_decision.continuation["effect"]["then_by_choice"] = saved
        # Roll back both the choice and grant if scheduling fails after logging.
        from quorune.turn_step_owner import TurnStepOwner

        schedule = TurnStepOwner.schedule_skip
        staged = []

        def fail_after_schedule(owner, seat, spec):
            staged.append(schedule(owner, seat, spec))
            raise GameRuleError("Reject the staged skip")

        with patch.object(TurnStepOwner, "schedule_skip", fail_after_schedule):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        grant, = staged
        self.assertEqual(("B", TurnBoundary.COMBAT), (grant.player, grant.spec.boundary))
        self.assertFalse(game.state.scheduled_turn_skips)
        self.assertFalse(any(e.code == "semantic.option.chosen" for e in game.state.events))
        scenario.accepted_action(self, game.act, "pilot:B", command)
        game = self.replay(game, load=True)
        self.until(game, lambda s: s.state.phase == "postcombat_main")
        self.assertFalse(any(e.phase == "combat" and e.turn_sequence == game.state.turn_sequence
                             for e in game.state.events))
        self.replay(game, load=True)

    def test_fatespinner_same_and_different_grants(self):
        for second in ("draw", "combat"):
            with self.subTest(second=second):
                game = self._opponent_upkeep(614_110_006, copies=2)
                self._skip_choice(game, "draw")
                self.assertEqual(1, len(game.state.stack))
                self._skip_choice(game, second)
                first, other = game.state.scheduled_turn_skips
                self.assertNotEqual(first.grant_id, other.grant_id)
                self.assertEqual(("draw", second), (first.spec.boundary.value, other.spec.boundary.value))
                if second == "draw":
                    self.until(game, lambda g: g.state.pending_decision.kind == "replacement.order")
                    scenario.accepted_action(self, game.act, "pilot:B",
                                             {"action_id": "choose", "replacement": other.grant_id})
                self.until(game, lambda g: g.state.phase == "postcombat_main")
                self.assertEqual([first, other], game.state.scheduled_turn_skips)
                self.assertFalse(self.began(game, "draw"))
                self.assertEqual(second == "draw", any(
                    e.code == "step.begin" and e.phase == "combat" and e.turn_sequence == game.state.turn_sequence
                    for e in game.state.events
                ))
                self.replay(game, load=True)

    def test_fatespinner_replacement_order_and_resume(self):
        for finite_first in (False, True):
            with self.subTest(finite_first=finite_first):
                game = self._opponent_upkeep(614_110_007)
                self._skip_choice(game, "draw")
                recurring, = game.state.scheduled_turn_skips
                finite = schedule_skip_then_lose_life(game.engine, "B", TurnBoundary.DRAW, 2)
                self.checkpoint(game)
                self.until(game, lambda g: g.state.pending_decision.kind == "replacement.order")
                self.assertEqual(["pilot:B"], list(game.pending_principals()))
                game = self.replay(game, load=True)
                selected = finite if finite_first else recurring
                command = {"action_id": "choose", "replacement": selected.grant_id}
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
                scenario.accepted_action(self, game.act, "pilot:B", command)
                self.first_main(game, "B")
                self.assertFalse(self.began(game, "draw"))
                self.assertEqual(38 if finite_first else 40, game.state.players["B"].life)
                self.assertEqual([recurring] if finite_first else [recurring, finite],
                                 game.state.scheduled_turn_skips)
                self.replay(game, load=True)

    def test_fatespinner_skipped_and_extra_upkeeps(self):
        game = self.session(614_110_008)
        source = self.add(game.engine, "Fatespinner")
        self.assert_closed(game, source)
        self.end_step_before(game, "B")
        game.engine.turn_steps.schedule_skip("B", TurnSkipSpec(TurnBoundary.UPKEEP))
        self.checkpoint(game)
        self.first_main(game, "B")
        self.assertFalse(self.began(game, "upkeep"))
        self.assertFalse(game.state.stack)
        self.assertFalse(game.state.scheduled_turn_skips)
        self.replay(game, load=True)

        game = self._opponent_upkeep(614_110_009)
        first, = game.state.stack
        game.engine.turn_steps.schedule_beginning_step("B", "upkeep", controller_only=True)
        self.checkpoint(game)
        self._skip_choice(game, "draw")
        self.until(game, lambda g: bool(g.state.stack))
        second, = game.state.stack
        self.assertNotEqual(first.ref, second.ref)
        self._skip_choice(game, "main")
        self.until(game, lambda g: g.state.step == "beginning_combat")
        self.assertEqual(["draw", "main"], [e.details["boundary"] for e in game.state.events
                                            if e.code == "turn.skip.applied"])
        self.assertEqual(2, sum(e.code == "step.begin" and e.step == "upkeep"
                                and e.turn_sequence == game.state.turn_sequence for e in game.state.events))
        self.replay(game, load=True)

    def test_fatespinner_source_and_dependency_controls(self):
        game = self.session(614_110_010)
        self._trim_hand(game, "A")
        source = self.add(game.engine, "Fatespinner", zone="hand")
        self.assertEqual("676935c8-22e0-427f-9566-16778cea0873", source.oracle_id)
        self.assertEqual(_UPKEEP_SKIP_TEXT, self.db.by_oracle_id(source.oracle_id).oracle_text)
        scenario.prepare_checkpoint(self, game, source, mana={"C": 1, "U": 2})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertFalse(game.state.scheduled_turn_skips)
        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "upkeep")
        self._skip_choice(game, "draw")
        self.first_main(game, "B")
        self.assertFalse(self.began(game, "draw"))
        self.replay(game, load=True)

        program, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id) if p.event == "step.begin"]
        self.assertTrue(is_closed_scheduled_turn_skip_program(program))
        for capability in (UPKEEP_SKIP_CAPABILITY, TURN_SKIP_CAPABILITY, "trigger.event.scheduled_player_result"):
            dependencies = [c for c in program.capability_dependencies if c != capability]
            closure = self.registry.closure(dependencies, profile="commander_review").to_dict()
            missing = replace(program, capability_dependencies=dependencies, capability_closure=closure)
            self.assertFalse(is_closed_scheduled_turn_skip_program(missing))
            binding = bind_semantic_program_runtime(missing, capability_registry=self.registry, profile="commander_review")
            self.assertIn(f"capability:undeclared_runtime_dependency:{capability}", binding["blockers"])
        effect, = program.effects
        for changes in ({"event": "turn.begin"}, {"active_zone": "hand"}, {"event_condition": {}},
                        {"target_schema": {"count": 1, "zones": ["player"]}},
                        {"effects": [{**effect, "player": "$controller"}]},
                        {"effects": [{**effect, "options": list(reversed(effect["options"]))}]}):
            with self.subTest(changes=changes):
                self.assertFalse(is_closed_scheduled_turn_skip_program(replace(program, **changes)))

    def test_fatespinner_source_lifetime_and_counter(self):
        for spell in ("Unsummon", "Stifle"):
            with self.subTest(spell=spell):
                game = self.session(614_110_011)
                source = self.add(game.engine, "Fatespinner")
                reply = self.add(game.engine, spell, seat="B", zone="hand")
                self.add(game.engine, "Island", seat="B")
                self.assert_closed(game, source)
                self.assert_closed(game, reply)
                self.end_step_before(game, "B")
                self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "upkeep")
                trigger, = game.state.stack
                self.cast(game, "B", reply, [source.ref if spell == "Unsummon" else trigger.ref])
                self.resolve_top(game)
                if spell == "Unsummon":
                    self.assertEqual("hand", game.state.cards[source.object_id].zone)
                    self._skip_choice(game, "draw")
                else:
                    self.assertFalse(game.state.stack)
                    self.assertFalse(game.state.scheduled_turn_skips)
                self.first_main(game, "B")
                self.assertEqual(spell == "Stifle", self.began(game, "draw"))
                self.replay(game, load=True)

    def _upkeep_stack_copy(self, seed, seat, *, counter_parent=False):
        from common import resolve_pinned_card_db

        if self.db is type(self).db:
            native_fixture.finish_native_database(
                self, resolve_pinned_card_db(), deck_name="Upkeep copy", land_count=32,
            )
            self.addCleanup(self.db.close)
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Fatespinner")
        favor = self.add(game.engine, "Return the Favor", seat=seat, zone="hand")
        self.assertEqual("676935c8-22e0-427f-9566-16778cea0873", source.oracle_id)
        self.assert_closed(game, source)
        self.assert_closed(game, favor)
        for i in range(4):
            self.add(game.engine, "Mountain", seat=seat, ref=f"favor-red-{i}")
        if counter_parent:
            counter = self.add(game.engine, "Stifle", seat="D", zone="hand")
            self.add(game.engine, "Island", seat="D")
        self.end_step_before(game, "B")
        self.until(game, lambda s: s.state.active_player == "B" and s.state.step == "upkeep"
                   and s.state.pending_decision.kind == "priority")
        original, = game.state.stack
        self.assertEqual(("A", "B", source.object_id),
                         (original.controller, original.context["player"], original.source_object_id))
        self.assertNotIn("intervening_condition", game.engine.semantics.get(original.semantic_key).coverage)
        self.priority(game, seat)
        scenario.accepted_action(self, game.act, "pilot:" + seat, {
            "action_id": "cast:" + favor.ref, "modes": ["mode_1"], "targets": [original.ref], "pay": "auto",
        })
        self.resolve_top(game)
        pending, copied = game.state.stack
        self.assertEqual(original.ref, pending.ref)
        self.assertNotEqual(original.ref, copied.ref)
        self.assertNotEqual(original.stack_id, copied.stack_id)
        self.assertEqual(("triggered_ability", seat, original.ref, "B", source.object_id, original.semantic_key),
                         (copied.kind, copied.controller, copied.context["copied_from_stack"],
                          copied.context["player"], copied.source_object_id, copied.semantic_key))
        event, = [e for e in game.state.events if e.code == "stack.copy"]
        self.assertEqual((seat, original.ref, copied.ref),
                         (event.actor, event.details["source_stack"], event.details["copy_stack"]))
        if counter_parent:
            self.cast(game, "D", counter, [original.ref])
            self.resolve_top(game)
            self.assertEqual([copied.ref], [item.ref for item in game.state.stack])
        self.assertFalse(game.state.scheduled_turn_skips)
        return game, original.ref, copied.ref

    def test_fatespinner_copy_preserves_upkeep_participant(self):
        for i, seat in enumerate(("B", "C")):
            with self.subTest(copier=seat):
                game, original, copied = self._upkeep_stack_copy(614_471_010 + i, seat)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.assertEqual(["pilot:B"], list(game.pending_principals()))
                game = self.replay(game, load=True)
                command = {"action_id": "choose", "choice": "draw"}
                for wrong in ("pilot:A", "pilot:C", "pilot:D"):
                    assert_rejected_action_preserves_state_hash(self, game, wrong, command)
                scenario.accepted_action(self, game.act, "pilot:B", command)
                self.assertEqual([original], [item.ref for item in game.state.stack])
                first, = game.state.scheduled_turn_skips
                self._skip_choice(game, "combat")
                self.assertFalse(game.state.stack)
                kept, other = game.state.scheduled_turn_skips
                self.assertEqual(first, kept)
                self.assertNotEqual(kept.grant_id, other.grant_id)
                self.assertEqual([("B", "draw"), ("B", "combat")],
                                 [(g.player, g.spec.boundary.value) for g in (kept, other)])
                self.assertEqual([("B", copied, "draw"), ("B", original, "combat")], [
                    (e.actor, e.details["stack"], e.details["choice"])
                    for e in game.state.events if e.code == "semantic.option.chosen"
                ])
                self.until(game, lambda s: s.state.step == "end_step")
                events = [e for e in game.state.events if e.turn_sequence == game.state.turn_sequence]
                self.assertEqual([kept.grant_id, other.grant_id],
                                 [e.details["effect"] for e in events if e.code == "turn.skip.applied"])
                steps = [e for e in events if e.code == "step.begin"]
                self.assertFalse(any(e.step == "draw" or e.phase == "combat" for e in steps))
                self.assertEqual(["precombat_main", "postcombat_main"], [e.phase for e in steps if e.step == "main"])
                self.replay(game, load=True)

    def test_fatespinner_copy_outlives_countered_parent(self):
        game, original, copied = self._upkeep_stack_copy(614_471_012, "B", counter_parent=True)
        game = self.replay(game, load=True)
        self._skip_choice(game, "main")
        grant, = game.state.scheduled_turn_skips
        self.assertEqual(("B", "main"), (grant.player, grant.spec.boundary.value))
        self.assertEqual([copied], [e.details["stack"] for e in game.state.events
                                    if e.code == "semantic.option.chosen"])
        self.until(game, lambda s: s.state.step == "end_step")
        self.assertTrue(self.began(game, "draw"))
        self.assertEqual([grant.grant_id, grant.grant_id], [
            e.details["effect"] for e in game.state.events if e.code == "turn.skip.applied"
        ])
        self.replay(game, load=True)

    def test_fatespinner_forged_copy_denied(self):
        from quorune.semantic_runtime.scheduled_turn_skip import prepare_upkeep_skip

        game, original, copied = self._upkeep_stack_copy(614_471_013, "B")
        parent, item = game.state.stack
        effect, = game.engine.semantics.get(item.semantic_key).effects
        context = {**item.context, "currently_resolving": True}
        before = authoritative_state_hash(game.state)
        for change in ({"copied_from_stack": None}, {"copied_from_stack": True},
                       {"copied_from_stack": copied}, {"copied_from_stack": "S-foreign"},
                       {"player": "A"}, {"step": "draw"}, {"source_zone": "hand"}):
            altered = replace(item, context={**context, **change})
            with patch.object(game.state, "stack", [parent, altered]), self.assertRaises(SemanticNodeError):
                prepare_upkeep_skip(game.engine, altered, effect, 0)
        # A plausible parent marker on the original has no matching copy occurrence.
        for marker in ({}, {"copied_from_stack": copied}):
            forged = replace(parent, controller="B",
                             context={**parent.context, "currently_resolving": True, **marker})
            with patch.object(game.state, "stack", [forged]), self.assertRaises(SemanticNodeError):
                prepare_upkeep_skip(game.engine, forged, effect, 0)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertFalse(game.state.scheduled_turn_skips)
        self.assertEqual([original, copied], [entry.ref for entry in game.state.stack])

    def test_actual_draw_and_global_upkeep_skips_retain_held_triggers_and_other_seats_draw(self):
        for seat in "AB":
            with self.subTest(seat=seat):
                session = self.session(719001)
                session.state.config.semantic_policy = "trusted_only"
                sovereign = self.add(session.engine, "Infernal Sovereign")
                hub = self.add(session.engine, "Eon Hub", seat="B")
                for card in (sovereign, hub):
                    self.assert_closed(session, card)
                wake = self.add(session.engine, "Wake Thrasher")
                land = self.add(session.engine, "Mountain")
                land.tapped = True
                self.assert_closed(session, wake)
                self.end_step_before(session, seat)
                hand = len(session.state.players[seat].zones["hand"])
                self.first_main(session, seat)
                self.assertFalse(self.began(session, "upkeep"))
                self.assertEqual(seat == "B", self.began(session, "draw"))
                self.assertEqual(hand + int(seat == "B"), len(session.state.players[seat].zones["hand"]))
                if seat == "A":
                    self.assertEqual([wake.object_id], [item.source_object_id for item in session.state.stack])
                    self.assertIsNone(self.resolve(session))
                    self.assertEqual(2, session.engine._numeric_stat(wake.object_id, "power"))
                self.replay(session, load=True)

    def test_actual_stasis_skips_untap_until_its_upkeep_payment_is_declined(self):
        session = self.session(719002)
        session.state.config.semantic_policy = "trusted_only"
        stasis = self.add(session.engine, "Stasis")
        lands = {seat: self.add(session.engine, "Mountain", seat=seat, ref=f"stasis-{seat}")
                 for seat in "AB"}
        for land in lands.values():
            land.tapped = True
        for object_id in tuple(session.state.players["A"].zones["hand"][5:]):
            session.engine.move_card(object_id, "library", log=False)
        self.assert_closed(session, stasis)
        program = next(item for item in session.engine.semantics.programs_for_oracle(stasis.oracle_id)
                       if item.event == "turn.step.skip")
        self.assertEqual([STATIC_STEP_SKIP_CAPABILITY], list(program.capability_dependencies))
        missing = replace(program, capability_dependencies=[], capability_closure=None)
        binding = bind_semantic_program_runtime(missing, capability_registry=self.registry, profile="commander_review")
        self.assertIn(f"capability:undeclared_runtime_dependency:{STATIC_STEP_SKIP_CAPABILITY}", binding["blockers"])
        self.end_step_before(session, "A")

        self.until(session, lambda s: s.state.pending_decision.kind == "semantic.choice")
        self.assertFalse(self.began(session, "untap"))
        self.assertTrue(self.began(session, "upkeep"))
        self.assertTrue(session.state.cards[lands["A"].object_id].tapped)
        session = self.replay(session, load=True)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "pay": False})
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[stasis.object_id].zone)
        self.first_main(session, "B")
        self.assertTrue(self.began(session, "untap"))
        self.assertFalse(session.state.cards[lands["B"].object_id].tapped)
        self.replay(session, load=True)

    def test_actual_hellbent_checks_current_hand_before_the_upkeep(self):
        for empty in (True, False):
            with self.subTest(empty=empty):
                session = self.session(719003)
                session.state.config.semantic_policy = "trusted_only"
                source = self.add(session.engine, "Gibbering Descent")
                self.assert_closed(session, source)
                for object_id in tuple(session.state.players["A"].zones["hand"]):
                    session.engine.move_card(object_id, "library", log=False)
                private = None if empty else self.add(session.engine, "Generic Bound Body", zone="hand")
                self.end_step_before(session, "A")
                if empty:
                    self.first_main(session, "A")
                    self.assertFalse(self.began(session, "upkeep"))
                    self.assertEqual(40, session.state.players["A"].life)
                else:
                    self.until(session, lambda s: any(item.source_object_id == source.object_id
                                                      for item in s.state.stack))
                    self.assertTrue(self.began(session, "upkeep"))
                    self.assertIsNotNone(self.resolve(session))
                    self.assertEqual(["pilot:A"], list(session.pending_principals()))
                    self.assertNotIn(private.ref, json.dumps(session.packet("pilot:D", full=True)))
                    command = {"action_id": "choose", "cards": [private.ref]}
                    before = authoritative_state_hash(session.state)
                    self.assertFalse(session.act("pilot:B", command).ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                    result = scenario.accepted_action(self, session.act, "pilot:A", command)
                    self.assertIsNone(self.resolve(session))
                    self.assertEqual(39, session.state.players["A"].life)
                    self.assertEqual("graveyard", session.state.cards[private.object_id].zone)
                self.replay(session, load=True)

    def test_scheduler_omission_mutant_is_killed(self):
        with patch("quorune.turn_skip_replacements.current_step_is_skipped", return_value=False):
            with self.assertRaises(AssertionError):
                self.test_actual_stasis_skips_untap_until_its_upkeep_payment_is_declined()

    def _trim_hand(self, session, seat):
        # Leave room for successive turn-based draws without a cleanup choice.
        for object_id in tuple(session.state.players[seat].zones["hand"][4:]):
            session.engine.move_card(object_id, "library", log=False)

    def test_skip_created_during_upkeep_waits_for_next_occurrence(self):
        session = self.session(61410231)
        self._trim_hand(session, "A")
        self.end_step_before(session, "A")
        self.until(session, lambda s: s.state.active_player == "A" and s.state.step == "upkeep")
        started = session.state.turn_sequence
        engine = session.engine
        engine.turn_steps.schedule_extra_turn("A")
        grant = engine.turn_steps.schedule_skip("A", TurnSkipSpec(TurnBoundary.UPKEEP))
        self.checkpoint(session)
        self.first_main(session, "A")
        self.assertTrue(self.began(session, "upkeep"))
        self.assertEqual([grant], session.state.scheduled_turn_skips)
        self.until(session, lambda s: s.state.turn_sequence > started and s.state.phase == "precombat_main")
        self.assertEqual("A", session.state.active_player)
        self.assertFalse(self.began(session, "upkeep"))
        self.assertTrue(self.began(session, "draw"))
        self.assertFalse(session.state.scheduled_turn_skips)
        self.first_main(session, "B")
        self.assertTrue(self.began(session, "upkeep"))
        self.replay(session, load=True)

    def test_two_skips_retain_only_next_upkeep_trigger_until_third_turn(self):
        session = self.session(61410232)
        self._trim_hand(session, "A")
        self.end_step_before(session, "A")
        engine = session.engine
        initial = session.state.turn_sequence
        for _ in range(2):
            engine.turn_steps.schedule_extra_turn("A")
        first, second = [
            engine.turn_steps.schedule_skip("A", TurnSkipSpec(TurnBoundary.UPKEEP))
            for _ in range(2)
        ]
        for label, expiry in (("Next actual upkeep", None), ("First turn only", initial + 1)):
            engine.schedule_delayed_trigger(
                controller="A", label=label, event_kind="step.begin",
                condition={"phase": "beginning", "step": "upkeep", "player": "controller"},
                stack_template={"label": label}, expires_turn_sequence=expiry,
            )
        self.checkpoint(session)
        self.until(session, lambda s: s.state.pending_decision.kind == "replacement.order")
        self.assertEqual(["pilot:A"], list(session.pending_principals()))
        self.assertEqual([first, second], session.state.scheduled_turn_skips)
        result = session.act("pilot:A", {"action_id": "choose", "replacement": second.grant_id})
        self.assertTrue(result.ok, result.summary)
        for offset, remaining in ((1, [first]), (2, [])):
            self.until(session, lambda s: s.state.turn_sequence == initial + offset
                       and s.state.phase == "precombat_main")
            self.assertEqual("A", session.state.active_player)
            self.assertFalse(self.began(session, "upkeep"))
            self.assertEqual(remaining, session.state.scheduled_turn_skips)
            self.assertFalse(session.state.stack)
            self.assertTrue(any(t.active and t.label == "Next actual upkeep" for t in session.state.delayed_triggers))
        self.until(session, lambda s: s.state.turn_sequence == initial + 3 and s.state.step == "upkeep")
        self.assertEqual("A", session.state.active_player)
        self.assertEqual(["Next actual upkeep"], [item.label for item in session.state.stack])
        self.assertFalse(any(t.active for t in session.state.delayed_triggers))
        self.replay(session, load=True)

    def test_skip_followup_crosses_suspended_skipped_upkeep_before_draw(self):
        session = self.session(61410233)
        self.end_step_before(session, "A")
        engine = session.engine
        hand = len(session.state.players["A"].zones["hand"])
        # Schedule out of execution order to distinguish FIFO by occurrence.
        upkeep = schedule_skip_then_lose_life(engine, "A", TurnBoundary.UPKEEP, 3)
        other = engine.turn_steps.schedule_skip("A", TurnSkipSpec(TurnBoundary.UPKEEP))
        schedule_skip_then_lose_life(engine, "A", TurnBoundary.UNTAP, 2)
        self.checkpoint(session)
        self.until(session, lambda s: s.state.pending_decision.kind == "replacement.order")
        self.assertEqual(40, session.state.players["A"].life)
        self.assertEqual([upkeep, other], session.state.scheduled_turn_skips)
        self.assertFalse(self.began(session, "untap"))
        for seat in "BCD":
            self.assertIsNone(session.packet(f"pilot:{seat}", full=True)["decision"])
        before = authoritative_state_hash(session.state)
        command = {"action_id": "choose", "replacement": upkeep.grant_id}
        self.assertFalse(session.act("pilot:B", command).ok)
        self.assertFalse(session.act("pilot:A", {**command, "replacement": "stale"}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        result = scenario.accepted_action(self, session.act, "pilot:A", command)
        self.first_main(session, "A")
        self.assertFalse(self.began(session, "upkeep"))
        self.assertEqual([other], session.state.scheduled_turn_skips)
        self.assertEqual(35, session.state.players["A"].life)
        self.assertEqual(hand + 1, len(session.state.players["A"].zones["hand"]))
        events = [e for e in session.state.events if e.turn_sequence == session.state.turn_sequence]
        draw = next(i for i, e in enumerate(events) if e.code == "step.begin" and e.step == "draw")
        self.assertEqual([("draw", "effect.life", -2), ("draw", "effect.life", -3)], [
            (e.step, e.code, e.details.get("delta")) for e in events[draw + 1:draw + 3]
        ])
        self.replay(session, load=True)

    def test_normal_and_extra_turn_skips_share_consumption_and_keep_rotation(self):
        session = self.session(61410234)
        self.end_step_before(session, "A")
        engine = session.engine
        initial = session.state.turn_sequence
        extra = engine.turn_steps.schedule_extra_turn("C")
        first = schedule_skip_then_lose_life(engine, "C", TurnBoundary.TURN, 4)
        second = engine.turn_steps.schedule_skip("A", TurnSkipSpec(TurnBoundary.TURN))
        self.checkpoint(session)
        self.first_main(session, "B")
        self.assertEqual(initial + 1, session.state.turn_sequence)
        self.assertEqual("B", session.state.last_normal_turn_player)
        self.assertEqual(36, session.state.players["C"].life)
        self.assertEqual(40, session.state.players["B"].life)
        self.assertFalse(session.state.scheduled_turn_skips)
        skipped = [e for e in session.state.events if e.code == "turn.skip.applied"]
        self.assertEqual([("C", True, first.grant_id), ("A", False, second.grant_id)], [
            (e.actor, e.details["extra"], e.details["grant"]) for e in skipped
        ])
        self.assertEqual(extra.turn_id, skipped[0].details["turn"])
        loss, = (e for e in session.state.events if e.code == "effect.life")
        self.assertEqual(("B", "untap", initial + 1), (loss.active_player, loss.step, loss.turn_sequence))
        self.replay(session, load=True)

    def test_skip_next_combat_after_combat_started_expires_this_turn_only(self):
        session = self.session(61410235)
        self._trim_hand(session, "A")
        self.end_step_before(session, "A")
        self.until(session, lambda s: s.state.active_player == "A" and s.state.step == "beginning_combat")
        engine = session.engine
        current = session.state.turn_sequence
        engine.turn_steps.schedule_extra_turn("A")
        engine.turn_steps.schedule_skip("A", TurnSkipSpec(TurnBoundary.COMBAT, TurnSkipScope.THIS_TURN))
        schedule_skip_then_lose_life(engine, "A", TurnBoundary.COMBAT, 1)
        self.checkpoint(session)
        self.until(session, lambda s: s.state.phase == "postcombat_main")
        self.assertEqual(current, session.state.turn_sequence)
        self.assertEqual(40, session.state.players["A"].life)
        self.assertEqual(2, len(session.state.scheduled_turn_skips))
        self.until(session, lambda s: s.state.turn_sequence == current + 1 and s.state.phase == "postcombat_main")
        self.assertFalse(session.state.scheduled_turn_skips)
        self.assertFalse(any(e.code == "step.begin" and e.phase == "combat" and e.turn_sequence == current + 1
                             for e in session.state.events))
        self.assertEqual(39, session.state.players["A"].life)
        loss, = (e for e in session.state.events if e.code == "effect.life")
        self.assertEqual(("postcombat_main", "main"), (loss.phase, loss.step))
        self.replay(session, load=True)

    def test_static_choice_does_not_arm_unselected_skip_followup(self):
        session = self.session(61410236)
        hub = self.add(session.engine, "Eon Hub", seat="B")
        self.assert_closed(session, hub)
        self.end_step_before(session, "A")
        grant = schedule_skip_then_lose_life(session.engine, "A", TurnBoundary.UPKEEP, 2)
        self.checkpoint(session)
        self.until(session, lambda s: s.state.pending_decision.kind == "replacement.order")
        options = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        static, = [option["id"] for option in options if option["source"] == hub.ref]
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "replacement": static})
        self.first_main(session, "A")
        self.assertFalse(self.began(session, "upkeep"))
        self.assertTrue(self.began(session, "draw"))
        self.assertEqual(40, session.state.players["A"].life)
        self.assertEqual([grant], session.state.scheduled_turn_skips)
        self.replay(session, load=True)

    def test_counted_normal_turn_offers_plain_or_rider_and_preserves_the_other(self):
        for use_rider in (False, True):
            with self.subTest(use_rider=use_rider):
                session = self.session(61410238)
                self.end_step_before(session, "A")
                engine = session.engine
                spec = TurnSkipSpec(TurnBoundary.TURN)
                grant = schedule_skip_then_lose_life(engine, "A", TurnBoundary.TURN, 3)
                merged = engine.turn_steps.schedule_skip("A", spec)
                self.assertEqual(2, merged.spec.count)
                self.checkpoint(session)
                self.until(session, lambda s: s.state.pending_decision.kind == "replacement.order")
                options = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                rider, = [o["id"] for o in options if "then lose 3 life" in o["label"]]
                self.assertEqual({grant.grant_id, rider}, {o["id"] for o in options})
                for seat in "BCD":
                    self.assertIsNone(session.packet(f"pilot:{seat}", full=True)["decision"])
                session = self.replay(session, load=True)
                raw = session.state.pending_decision.continuation
                for changes in ({"source": "forged"}, {"extra": True}, {"extra": 0}):
                    altered = {**raw, "held_turn_entry": {**raw["held_turn_entry"], **changes}}
                    with self.assertRaises(ReplacementEffectError):
                        ReplacementContinuation.from_dict(altered)
                before = authoritative_state_hash(session.state)
                command = {"action_id": "choose", "replacement": rider if use_rider else grant.grant_id}
                self.assertFalse(session.act("pilot:B", command).ok)
                self.assertFalse(session.act("pilot:A", {**command, "replacement": "stale"}).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                result = scenario.accepted_action(self, session.act, "pilot:A", command)
                self.first_main(session, "B")
                self.assertEqual([grant], session.state.scheduled_turn_skips)
                self.assertEqual(37 if use_rider else 40, session.state.players["A"].life)
                self.assertEqual(40, session.state.players["B"].life)
                self.assertEqual(int(not use_rider), sum(
                    row.get("kind") == "turn.skip.then_lose_life" for row in session.state.annotations
                ))
                self.replay(session, load=True)

    def test_extra_then_normal_skip_spends_both_with_one_loss_at_first_actual_step(self):
        session = self.session(61410239)
        self.end_step_before(session, "A")
        engine = session.engine
        engine.turn_steps.schedule_extra_turn("A")
        grant = engine.turn_steps.schedule_skip("A", TurnSkipSpec(TurnBoundary.TURN))
        schedule_skip_then_lose_life(engine, "A", TurnBoundary.TURN, 3)
        schedule_skip_then_lose_life(engine, "B", TurnBoundary.UNTAP, 2)
        self.checkpoint(session)
        self.until(session, lambda s: s.state.pending_decision.kind == "replacement.order")
        session = self.replay(session, load=True)
        result = session.act("pilot:A", {"action_id": "choose", "replacement": grant.grant_id})
        self.assertTrue(result.ok, result.summary)
        self.first_main(session, "B")
        self.assertFalse(self.began(session, "untap"))
        self.assertFalse(session.state.scheduled_turn_skips)
        self.assertEqual([True, False], [
            e.details["extra"] for e in session.state.events if e.code == "turn.skip.applied" and e.actor == "A"
        ])
        events = session.state.events
        start = next(i for i, e in enumerate(events) if e.code == "step.begin"
                     and e.turn_sequence == session.state.turn_sequence)
        self.assertEqual([("A", "upkeep", -3), ("B", "upkeep", -2)], [
            (e.actor, e.step, e.details.get("delta")) for e in events[start + 1:start + 3]
            if e.code == "effect.life"
        ])
        self.assertEqual((37, 38), tuple(session.state.players[seat].life for seat in "AB"))
        self.replay(session, load=True)

    def test_corrupt_or_coalesced_followups_fail_before_consumption(self):
        session = self.session(61410237)
        engine = session.engine
        initial = authoritative_state_hash(session.state)
        with self.assertRaises(GameRuleError):
            schedule_skip_then_lose_life(engine, "A", TurnBoundary.UPKEEP, True)
        self.assertEqual(initial, authoritative_state_hash(session.state))
        grant = schedule_skip_then_lose_life(engine, "A", TurnBoundary.TURN, 2)
        before = authoritative_state_hash(session.state)
        with self.assertRaises(GameRuleError):
            schedule_skip_then_lose_life(engine, "A", TurnBoundary.TURN, 3)
        self.assertEqual(before, authoritative_state_hash(session.state))
        row = session.state.annotations[-1]
        for change in ({"schema_version": True}, {"amount": 0}, {"unexpected": 1},
                       {"due_turn": session.state.turn_sequence}, {"grant_id": "missing"}):
            with self.subTest(change=change):
                session.state.annotations[-1] = {**row, **change}
                with self.assertRaises(GameRuleError):
                    drain_skip_followups(engine)
                self.assertEqual([grant], session.state.scheduled_turn_skips)
                self.assertEqual(40, session.state.players["A"].life)
        session.state.annotations[-1] = row
        session.state.annotations.append(dict(row))
        with self.assertRaises(GameRuleError):
            drain_skip_followups(engine)
        self.assertEqual([grant], session.state.scheduled_turn_skips)
        self.assertEqual(40, session.state.players["A"].life)
