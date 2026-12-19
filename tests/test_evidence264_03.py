"""Behavioral witnesses for starting seats, replacement draws and a chosen damage source."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import keep_all, load_assets, make_session
from damage_replacement_support import DamageReplacementPipelineBase
from inherited_composition_fixture import InheritedNativeFixture
import test_empty_library_win_draw as empty_draw
import test_demonstrate as demonstrate
import test_draw_result_ordering as draws

from quorune.continuous_effect_model import (
    ContinuousEffect, ContinuousEffectDuration, ContinuousEffectOrigin,
    ContinuousObjectIdentity, ContinuousOperation, Layer,
)
from quorune.continuous_effect_state import commit_continuous_effect
from quorune.damage import commit_prepared_damage_batch, prepare_damage_batch
from quorune.damage_modifier_state import DamageModifierDuration, PreventionMode
from quorune.damage_prevention_creation import (
    PreventionShieldCreationRequest, PreventionSubjectAllocation,
    commit_prevention_shield_creation, plan_prevention_shield_creation,
)
from quorune.damage_source import REPRESENTED_DAMAGE_SOURCE_ZONES
from quorune.deck import DeckDefinition, DeckEntry, DeckLoader
from quorune.object_query import ObjectQuerySpec
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.semantic_choices.demonstrate import complete_demonstrate, prepare_demonstrate
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantics import SemanticProgram
from quorune.session import CommanderSession
from quorune.team import TeamLedger


class ChosenSourceTests(DamageReplacementPipelineBase):
    def test_same_creature_loses_then_regains_blue_before_damage(self):
        engine = self.session(2640301, players=4).engine
        source = self.add_permanent(engine, seat="A", name="Mishra, Eminent One", ref="chosen")
        identity = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
        plan = plan_prevention_shield_creation(engine, PreventionShieldCreationRequest(
            source_id="fixture:blue-shield", controller="B",
            mode=PreventionMode.NEXT_INSTANCE, duration=DamageModifierDuration.UNTIL_END_OF_TURN,
            subjects=(PreventionSubjectAllocation("B", None),),
            chosen_source_ref=source.ref,
            source_predicate=ObjectQuerySpec(
                zones=REPRESENTED_DAMAGE_SOURCE_ZONES, colors_all=("U",), known_to_actor=True,
            ),
        ))
        commit_prevention_shield_creation(engine, plan)
        held = tuple(engine.state.damage_prevention_shields)
        self.assertEqual(1, len(held))

        def recolor(color):
            commit_continuous_effect(engine.state, ContinuousEffect(
                effect_id=f"change:{color}", source_id=f"spell:{color}", layer=Layer.COLOR,
                sublayer="5", timestamp=engine._next_zone_timestamp(),
                operations=(ContinuousOperation("set_colors", (color,)),),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN, locked_objects=(identity,),
            ))

        def hit(index, color, dealt, prevented):
            proposal = self.proposal(engine, source=source, target="B", amount=2,
                                     event_id=f"damage:quality:{index}")
            self.assertEqual(held[0].chosen_source.logical_object_id, proposal.source.logical_object_id)
            self.assertEqual((color,), proposal.source.colors)
            before = authoritative_state_hash(engine.state)
            batch = prepare_damage_batch(engine, (proposal,))
            self.assertEqual(before, authoritative_state_hash(engine.state))
            event, = commit_prepared_damage_batch(engine, batch).events
            self.assertEqual((dealt, prevented), (event.dealt_amount, event.prevented_amount))

        recolor("R")
        hit(1, "R", 2, 0)
        self.assertEqual(held, tuple(engine.state.damage_prevention_shields))
        self.assertEqual(38, engine.state.players["B"].life)
        recolor("U")
        hit(2, "U", 0, 2)
        self.assertFalse(engine.state.damage_prevention_shields)
        self.assertEqual(38, engine.state.players["B"].life)
        hit(3, "U", 2, 0)
        self.assertEqual(36, engine.state.players["B"].life)

    def test_red_damage_uses_departed_source_snapshot_not_returned_creature(self):
        from quorune.damage import damage_proposal
        from quorune.rules.damage_snapshots import source_snapshot

        engine = self.session(2640305).engine
        self.add_permanent(engine, seat="A", name="Torbran, Thane of Red Fell", ref="torbran")
        card = self.add_permanent(engine, seat="A", name="White Knight", ref="knight")
        commit_continuous_effect(engine.state, ContinuousEffect(
            effect_id="knight-red", source_id="color-spell", layer=Layer.COLOR,
            sublayer="5", timestamp=engine._next_zone_timestamp(),
            operations=(ContinuousOperation("set_colors", ("R",)),),
            origin=ContinuousEffectOrigin.RESOLUTION, duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            locked_objects=(ContinuousObjectIdentity(card.object_id, card.logical_object_id),),
        ))
        prior = source_snapshot(engine, card.ref, controller="A")
        self.assertEqual(("R",), prior.colors)
        engine.move_card(card.object_id, "graveyard", log=False)
        engine.move_card(card.object_id, "battlefield", controller="A", log=False)
        current = engine.state.cards[card.object_id]
        self.assertNotEqual(prior.logical_object_id, current.logical_object_id)
        for index, snapshot, color, amount in ((1, prior, "R", 3), (2, None, "W", 1)):
            proposal = damage_proposal(
                engine, proposal_id=f"damage:knight:{index}", actor="A",
                source_ref=current.ref, source_override=snapshot, target="B",
                amount=1, combat=False, reason="Compare the departed and returned source",
            )
            self.assertEqual((color,), proposal.source.colors)
            result = commit_prepared_damage_batch(engine, prepare_damage_batch(engine, (proposal,)))
            self.assertEqual(amount, result.dealt_amount)
        self.assertEqual(36, engine.state.players["B"].life)


class CommanderBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.addClassCleanup(cls.db.close)

    def reload_verified(self, game):
        with TemporaryDirectory() as directory:
            location = Path(directory) / "record"
            game.save(location)
            replay = replay_record(location, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(authoritative_state_hash(game.state), replay["final_state_hash"])
            restored = CommanderSession.load(self.db, location, verify_rules=True)
            self.assertEqual(replay["final_state_hash"], authoritative_state_hash(restored.state))
            return restored

    def test_departure_does_not_turn_three_starters_into_a_duel(self):
        game = make_session(self.db, self.mishra, self.zimone, players=3, seed=2640302)
        offer = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual((1, 0), (offer["free_mulligans"], offer["if_mulligan"]["bottom"]))
        keep_all(game)
        self.assertEqual("commander_multiplayer", game.state.config.profile)
        self.assertEqual(["A"], game.state.pending_decision.actors)
        self.assertTrue(game.act("pilot:A", {"action_id": "pass"}).ok)
        self.assertEqual(["B"], game.state.pending_decision.actors)
        result = game.act("pilot:B", {"action_id": "concede", "confirm_concede": True})
        self.assertTrue(result.ok, result.summary)
        game = self.reload_verified(game)
        self.assertEqual({"A", "C"}, set(game.engine.active_seats))
        self.assertEqual("commander_multiplayer", game.state.config.profile)
        self.assertEqual("commander_multiplayer", game.state.config.effective_profile(2))
        for _ in range(8):
            if game.state.step == "draw":
                break
            self.assertEqual("priority", game.state.pending_decision.kind)
            seat, = game.state.pending_decision.actors
            result = game.act(f"pilot:{seat}", {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual(("A", 1, "draw"),
                         (game.state.active_player, game.state.turn_sequence, game.state.step))
        self.assertEqual(8, len(game.state.players["A"].zones["hand"]))
        self.reload_verified(game)

    def test_duel_opponent_choice_and_ledger_are_reciprocal(self):
        game = CommanderSession.create(
            self.db, {"A": self.mishra, "B": self.zimone}, first_player="B", seed=2640303,
        )
        offer = game.packet("pilot:B", full=True)["decision"]["ctx"]
        self.assertEqual((0, 1), (offer["free_mulligans"], offer["if_mulligan"]["bottom"]))
        keep_all(game)
        game = self.reload_verified(game)
        self.assertEqual("commander_duel", game.state.config.profile)
        self.assertEqual(["B", "A"], game.state.turn_order)
        ledger = TeamLedger.read(game.state)
        for actor, other in (("A", "B"), ("B", "A")):
            self.assertTrue(ledger.are_opponents(actor, other))
            self.assertFalse(ledger.are_opponents(actor, actor))
            effect, context, query = demonstrate.DemonstrateChoiceTests().fixture(
                actor=actor, seats=tuple(game.engine.active_seats),
            )
            first = prepare_demonstrate(effect, context)
            response = complete_demonstrate(
                SimpleNamespace(effect=first.continuation_effect, stack_ref=context.stack_ref),
                {"choice": "copy"}, query,
            )
            own, next_effect = response.prepend_effects
            self.assertEqual(actor, own["player"])
            offer = prepare_demonstrate(next_effect, context)
            self.assertEqual([other], offer.request.choice.choice_schema()["legal_values"])
            pending = SimpleNamespace(effect=offer.continuation_effect, stack_ref=context.stack_ref)
            with self.assertRaises(SemanticChoiceError):
                complete_demonstrate(pending, {"choice": actor}, query)
            copied, = complete_demonstrate(pending, {"choice": other}, query).prepend_effects
            self.assertEqual(("copy_stack_item", other), (copied["op"], copied["player"]))

    def test_commander_source_intake_rejects_ordinary_and_off_identity_lists(self):
        leader = "Mishra, Eminent One"
        command = f"Commander:\n1 {leader}\n\nMainboard:\n"
        ordinary = DeckDefinition("Ordinary", [DeckEntry("Island", 60)], [])
        issues = DeckLoader(self.db).validate_commander_deck(ordinary)
        self.assertIn("No commander was identified", issues)
        self.assertIn("Deck contains 60 cards; expected 100", issues)
        with TemporaryDirectory() as directory:
            good = Path(directory) / "good.txt"
            bad = Path(directory) / "bad.txt"
            good.write_text(command + "99 Island\n", encoding="utf-8")
            game = CommanderSession.from_sources(self.db, {"A": good, "B": good}, seed=2640304)
            for seat in "AB":
                commander, = game.state.players[seat].zones["command"]
                self.assertEqual(leader, game.state.cards[commander].printed_name)
            for main, issue in (("59 Island", "expected 100"),
                                ("98 Island\n1 Forest", "Color identity warning: Forest"),
                                ("97 Island\n2 Sol Ring", "Singleton warning: 2 copies of Sol Ring")):
                with self.subTest(main=main):
                    bad.write_text(command + main + "\n", encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, f"B deck validation failed: .*{issue}"):
                        CommanderSession.from_sources(self.db, {"A": good, "B": bad}, seed=2640304)

    def start_draw(self, *, copies, effect):
        fixture = draws.DrawResultCoordinatorTests
        game = fixture.session_without_replacements(self)
        engine = game.engine
        for _ in range(copies):
            fixture.install_real_result_doubler(self, engine)
        # Re-skinning an Island into Thought Reflection invalidates its original identity binding.
        for card in engine.state.cards.values():
            if card.initial_identity is not None and card.initial_identity.oracle_id != card.oracle_id:
                card.initial_identity = None
        if effect["op"] == "draw_with_actions":
            fixture.put_matching_card_on_top(engine, land=False)
        fixture.put_draw_program_on_stack(engine, SemanticProgram(
            key="test:replacement-sequence", label="Draw sequence",
            effects=[dict(effect, player="$controller", private=True)], trust_level="provisional",
        ))
        game.initial_checkpoint = checkpoint_envelope(game.state)
        game.commands.clear()
        game.decisions.clear()
        library = tuple(game.state.players["A"].zones["library"])
        offset = game.state.event_sequence
        for principal in ("pilot:A", "pilot:B"):
            result = game.act(principal, {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        return game, library, offset

    def test_second_original_draw_waits_for_both_levels_of_children(self):
        draw = {"op": "draw", "count": 2}
        plain, library, offset = self.start_draw(copies=0, effect=draw)
        self.assertEqual(list(library[:-2]), plain.state.players["A"].zones["library"])
        self.assertTrue(set(library[-2:]).issubset(plain.state.players["A"].zones["hand"]))
        self.assertEqual(["card.draw"] * 2, [
            event.code for event in plain.state.events
            if event.event_id > offset and event.code in {"card.draw", "card.draw.replaced.result_draws"}
        ])

        game, library, offset = self.start_draw(copies=2, effect=draw)
        replaced = "card.draw.replaced.result_draws"
        one_tree = [replaced, replaced, "card.draw", "card.draw", replaced, "card.draw", "card.draw"]
        for index in range(2):
            decision = game.packet("pilot:A", full=True)["decision"]
            self.assertEqual("draw.replacement", decision["kind"])
            self.assertEqual(2 - index, decision["ctx"]["remaining_draws"])
            self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
            options = [option["id"] for option in decision["ctx"]["options"]]
            self.assertEqual(2, len(set(options)))
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:B", {"action_id": "choose", "choice": options[index]}).ok)
            self.assertFalse(game.act("pilot:A", {"action_id": "choose", "choice": "draw"}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            game = self.reload_verified(game)
            result = game.act("pilot:A", {"action_id": "choose", "choice": options[index]})
            self.assertTrue(result.ok, result.summary)
            completed = index + 1
            self.assertEqual(one_tree * completed, [
                event.code for event in game.state.events
                if event.event_id > offset and event.code in {replaced, "card.draw"}
            ])
            self.assertEqual(list(library[:-4 * completed]), game.state.players["A"].zones["library"])
            drawn = library[-4 * completed:]
            self.assertTrue(set(drawn).issubset(game.state.players["A"].zones["hand"]))
            self.assertEqual([game.state.cards[oid].ref for oid in reversed(drawn)], [
                row["object"] for row in game.state.players["A"].draw_history[-len(drawn):]
            ])
        self.reload_verified(game)

    def test_real_doubler_keeps_replacement_cards_private_and_in_hand(self):
        game, library, offset = self.start_draw(copies=1, effect={
            "op": "draw_with_actions", "count": 1, "post_draw_actions": [
                {"action": "reveal", "public": True},
                {"action": "discard_unless_type", "card_type": "land"},
            ],
        })
        game = self.reload_verified(game)
        self.assertEqual(list(library[:-2]), game.state.players["A"].zones["library"])
        self.assertEqual(["card.draw.replaced.result_draws", "card.draw", "card.draw"], [
            event.code for event in game.state.events if event.event_id > offset
            and event.code in {"card.draw.replaced.result_draws", "card.draw",
                               "card.draw.reveal", "card.draw.discard"}
        ])
        for object_id in library[-2:]:
            self.assertIn(object_id, game.state.players["A"].zones["hand"])
            for principal in ("pilot:B", "spectator"):
                view = game.packet(principal, full=True)["state"]["players"]["A"]
                self.assertNotIn("hand", view)
                self.assertNotIn(game.state.cards[object_id].ref,
                                 {row["id"] for row in view.get("known_hand", [])})


class DrawPermissionTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(empty_draw.EmptyLibraryWinDrawTests.setUpClass.__func__)

    def test_prohibition_preserves_one_use_replacement_for_next_permitted_draw(self):
        from quorune.compiler.next_draw_replacement_templates import next_draw_replacement_template
        from quorune.drawing.scheduled_draw_results import schedule_next_draw_replacement
        from quorune.next_draw_replacement_model import ResolvedNextDrawReplacement

        game = self.session(2640306)
        limiter = self.add(game.engine, "Spirit of the Labyrinth", seat="B")
        self.assert_closed(game, limiter)
        blocked = self.add(game.engine, "Divination", zone="hand", ref="blocked")
        allowed = self.add(game.engine, "Divination", zone="hand", ref="allowed")
        game.engine._begin_draw_sequence("A", 1, reason="First draw of the turn", private=True)
        result = next_draw_replacement_template(
            "The next time you would draw a card this turn, you gain 5 life instead."
        )
        grant = schedule_next_draw_replacement(game.state, ResolvedNextDrawReplacement(
            "held-draw", "retired-ability", 0, "A", result,
        ))
        self.prepare(game, mana={"C": 4, "U": 2})
        player = game.state.players["A"]
        library = tuple(player.zones["library"])
        life = player.life
        offset = game.state.event_sequence
        self.checkpoint(game)
        self.cast(game, "A", blocked)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, sum(e.event_id > offset and e.code == "card.draw.prohibited"
                                for e in game.state.events))
        self.assertIn(grant, game.state.continuous_effects)
        self.assertEqual(life, game.state.players["A"].life)
        self.assertEqual(library, tuple(game.state.players["A"].zones["library"]))
        game = self.replay(game, load=True)
        self.assertIn(grant, game.state.continuous_effects)

        # The limiter leaves between recorded segments. Keep the same turn and grant.
        game.engine.move_card(limiter.object_id, "graveyard", log=False)
        self.prepare(game, mana={"C": 2, "U": 1})
        self.checkpoint(game)
        self.cast(game, "A", game.state.cards[allowed.object_id])
        self.assertIsNone(self.resolve(game))
        self.assertNotIn(grant, game.state.continuous_effects)
        self.assertEqual(life + 5, game.state.players["A"].life)
        self.assertEqual(library[:-1], tuple(game.state.players["A"].zones["library"]))
        self.assertIn(library[-1], game.state.players["A"].zones["hand"])
        self.assertEqual(["card.draw.replaced.scheduled_result", "card.draw"], [
            e.code for e in game.state.events if e.event_id > offset
            and e.code in {"card.draw.replaced.scheduled_result", "card.draw"}
        ])
        self.replay(game, load=True)
