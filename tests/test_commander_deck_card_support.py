import asyncio
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator

from common import DB_PATH, ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.loop_combat_outcome import public_combat_cycle_outcome
from quorune.loop_known_top_turn import public_known_top_turn, witnessed_known_top_turn
from quorune.loop_linked_spell import observed_linked_spell_cycle, replay_linked_spell_repeat
from quorune.loop_linked_spell_record import execute_with_compact_linked_spell_record
from quorune.loop_mill_outcome import public_mill_cycle_outcome
from quorune.loop_mill_record import execute_with_compact_mill_record
from quorune.loop_sacrifice_token_record import execute_with_compact_sacrifice_record
from quorune.loop_sacrifice_tokens import observed_sacrifice_token_cycle, replay_sacrifice_token_repeat
from quorune.loop_shortcut import (
    LoopIntervention, LoopShortcut, _CYCLE_JOURNAL_FIELDS, _actions, _detached_session, _observed_combat_witness,
    _observed_growing_mill_witness,
    _replay_observed_priority_cycle,
)
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.runtime import GameActor
from quorune.service import GameService


class CommanderDeckCardTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(DB_PATH)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Commander-zone activation", [
            DeckEntry("Derevi, Empyrial Tactician", 1, "commander"),
            DeckEntry("Plains", 30),
        ], ["Derevi, Empyrial Tactician"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def known_top_turn_scene(self, *, return_source="Synthetic Turn-Thread Broker", turn_source="Time Warp"):
        game = self.session(1987249344234872)
        sanctuary = self.add(game.engine, "Mystic Sanctuary")
        mage = self.add(game.engine, return_source)
        warp = self.add(game.engine, turn_source, zone="hand")
        flicker = self.add(game.engine, "Ghostly Flicker", zone="hand")
        for card in (sanctuary, mage, warp, flicker):
            self.assert_closed(game, card)
        for index in range(7):
            self.add(game.engine, "Island", ref=f"known-top-island-{index}")
        for object_id in game.state.players["A"].zones["hand"][:4]:
            game.engine.move_card(object_id, "library", log=False)
        self.prepare(game)
        game.state.config.auto_pass_empty_priority = True
        self.checkpoint(game)
        return game, sanctuary, mage, warp, flicker

    def play_known_top_turn(self, game, sanctuary, mage, warp, flicker):
        turn = game.state.turn_sequence
        start = len(game.state.events)
        mana, = (row for row in _actions(game, "A") if row.get("source") == sanctuary.ref and row.get("mana_ability"))
        result = game.act("pilot:A", {"action_id": mana["id"]})
        self.assertTrue(result.ok, result.summary)
        offer = next(row for row in _actions(game, "A") if row.get("card") == warp.ref and row["action"] == "cast")
        self.cast_for(game, "A", warp, ["A"] if offer.get("target_schema") else [])
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", flicker, [sanctuary.ref, mage.ref])
        self.assertEqual("trigger.order", self.resolve(game).kind)
        triggers = {item.source_object_id: item.ref for batch in game.state.pending_trigger_batches
                    for group in batch.groups if group.controller == "A" for item in group.items}
        result = game.act("pilot:A", {"action_id": "order",
                                      "triggers": [triggers[sanctuary.object_id], triggers[mage.object_id]]})
        self.assertTrue(result.ok, result.summary)
        for _ in range(16):
            state = game.state
            if state.turn_sequence == turn + 1 and state.phase == "precombat_main" and state.step == "main":
                return game.state.events[start:]
            pending = state.pending_decision
            self.assertIsNotNone(pending)
            if pending.kind == "semantic.target":
                reference = pending.payload_by_actor["A"]["stack"]
                target = flicker if reference == triggers[mage.object_id] else warp
                self.assertIn(reference, triggers.values())
                result = game.act("pilot:A", {"action_id": "choose", "targets": [target.ref]})
            elif pending.kind == "semantic.choice":
                self.assertEqual("offer_optional_effect", pending.payload_by_actor["A"]["operation"])
                result = game.act("pilot:A", {"action_id": "choose", "choice": "apply"})
            else:
                self.assertEqual("priority", pending.kind)
                result = game.act(game.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.fail("The demonstrated same-seat extra turn did not reach its next main phase")

    def test_extra_turn_witness_uses_public_top_placement_and_turn_based_draw(self):
        game, sanctuary, mage, warp, flicker = self.known_top_turn_scene()
        library = game.state.players["A"].zones["library"][:]
        self.assertIsNone(witnessed_known_top_turn(game.state, "A"))
        first = self.play_known_top_turn(game, sanctuary, mage, warp, flicker)
        self.assertIsNone(witnessed_known_top_turn(game.state, "A"))
        second = self.play_known_top_turn(game, sanctuary, mage, warp, flicker)
        witness = witnessed_known_top_turn(game.state, "A")
        self.assertIsNotNone(witness)
        self.assertEqual((warp.ref, flicker.ref, (sanctuary.ref, mage.ref)),
                         (witness.turn_spell, witness.return_spell, witness.blink_targets))
        self.assertEqual(witness, public_known_top_turn(first, "A"))
        self.assertEqual(witness, public_known_top_turn(
            [event for event in second if event.code != "card.draw.private"], "A",
        ))
        self.assertIsNone(public_known_top_turn(
            [replace(event, details={**event.details, "object": flicker.ref}) if event.code == "zone.move" else event
             for event in second], "A",
        ))
        self.assertEqual(3, game.state.turn_sequence)
        self.assertEqual("A", game.state.active_player)
        self.assertEqual(library, game.state.players["A"].zones["library"])
        self.assertEqual(["hand", "hand"], [game.state.cards[card.object_id].zone for card in (warp, flicker)])

        from quorune.turn_priority_model import PriorityWindowHolds

        def branch_from_witness():
            branch = _detached_session(game)
            branch.commands, branch.decisions = list(game.commands), list(game.decisions)
            return branch

        for window, step, zone in (("before-known-draw", "upkeep", "library"), ("after-known-draw", "draw", "hand")):
            with self.subTest(window=window):
                branch = branch_from_witness()
                shortcut = LoopShortcut()
                offer = shortcut.view(branch, "pilot:A")
                self.assertIn(window, {row.get("window") for row in offer["steps"]})
                key = {"id": offer["id"]}
                proposal = shortcut.respond(branch, "pilot:A", {**key, "repeat_count": 4})
                shortcut.respond(branch, "pilot:B", {**key, "pass_repeats": 3, "hold_step": window})
                for seat in proposal.opponents:
                    if seat != "B":
                        shortcut.respond(branch, f"pilot:{seat}", {**key, "pass_repeats": 4})
                shortcut.execute_approved(branch, proposal, {})
                self.assertEqual((3, ("B",), window),
                                 (proposal.completed_repeats, proposal.held, proposal.reached_step))
                self.assertEqual((7, "beginning", step, "B"),
                                 (branch.state.turn_sequence, branch.state.phase, branch.state.step, branch.state.priority_player))
                self.assertEqual(zone, branch.state.cards[warp.object_id].zone)
                self.assertTrue(any(row["action"] == "loop_shortcut" and row["payload"]["version"] == 22
                                    for row in branch.commands))
                self.replay(branch, load=True)

        branch = branch_from_witness()
        shortcut = LoopShortcut()
        key = {"id": shortcut.view(branch, "pilot:A")["id"]}
        proposal = shortcut.respond(branch, "pilot:A", {**key, "repeat_count": 4})
        for seat in proposal.opponents:
            shortcut.respond(branch, f"pilot:{seat}", {**key, "pass_repeats": 4})
        shortcut.execute_approved(branch, proposal, {"B": PriorityWindowHolds(("postcombat_main",), False)})
        self.assertEqual((0, ("B",), "postcombat_main", "B"),
                         (proposal.completed_repeats, proposal.held, branch.state.phase, branch.state.priority_player))
        self.replay(branch, load=True)

        branch = branch_from_witness()
        shortcut = LoopShortcut()
        key = {"id": shortcut.view(branch, "pilot:A")["id"]}
        proposal = shortcut.respond(branch, "pilot:A", {**key, "repeat_count": 6})
        unavailable = branch.state.cards[branch.state.players["B"].zones["hand"][0]].ref
        before_vote = authoritative_state_hash(branch.state)
        shortcut.respond(
            branch, "pilot:B", {**key, "pass_repeats": 3, "hold_step": "after-known-draw"},
            intervention=LoopIntervention(unavailable, None, next_repeat=True),
        )
        self.assertEqual(before_vote, authoritative_state_hash(branch.state))
        self.assertIn("B", proposal.library_interventions)
        for seat in ("C", "D"):
            shortcut.respond(branch, f"pilot:{seat}", {**key, "pass_repeats": 6})
        shortcut.execute_approved(branch, proposal, {})
        self.assertEqual((6, (), None), (proposal.completed_repeats, proposal.held, proposal.reason))
        self.assertEqual(9, branch.state.turn_sequence)
        self.assertEqual([0, 3], [
            row["payload"].get("prior_repeats", 0) for row in branch.commands
            if row["action"] == "loop_shortcut" and row["payload"]["version"] == 22
        ])
        self.replay(branch, load=True)

    def test_untargeted_extra_turn_spell_preserves_the_named_response(self):
        game, *roles = self.known_top_turn_scene(turn_source="Temporal Manipulation")
        spell = roles[2]
        for _ in range(2):
            self.play_known_top_turn(game, *roles)
        shortcut = LoopShortcut()
        offer = shortcut.view(game, "pilot:A")
        self.assertIsNotNone(offer)
        key = {"id": offer["id"]}
        proposal = shortcut.respond(game, "pilot:A", {**key, "repeat_count": 4})
        shortcut.respond(game, "pilot:B", {**key, "pass_repeats": 3, "hold_step": "before-turn-spell"})
        for seat in ("C", "D"):
            shortcut.respond(game, f"pilot:{seat}", {**key, "pass_repeats": 4})
        shortcut.execute_approved(game, proposal, {})
        self.assertEqual((3, ("B",), "before-turn-spell"),
                         (proposal.completed_repeats, proposal.held, proposal.reached_step))
        self.assertTrue(any(row["action"] == "loop_shortcut" and row["payload"]["version"] == 22
                            for row in game.commands))
        self.assertEqual("B", game.state.priority_player)
        self.assertEqual((spell.object_id, []), (game.state.stack[-1].card_object_id, game.state.stack[-1].targets))
        self.replay(game, load=True)

    def demonstrated_token_spell_copy(self, *, follow_source=False):
        game = self.session(1471235)
        mage = self.add(game.engine, "Dualcaster Mage", zone="hand")
        spell = self.add(game.engine, "Twinflame", zone="hand")
        seed = self.add(game.engine, "Grizzly Bears")
        for card in (mage, spell, seed):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 2, "R": 3})
        self.checkpoint(game)
        cast, = (row for row in _actions(game, "A") if row.get("card") == spell.ref)
        result = game.act("pilot:A", {"action_id": cast["id"], "targets": [seed.ref],
                                      "pay": "manual", "payment": {"C": 1, "R": 1}})
        self.assertTrue(result.ok, result.summary)
        original, = game.state.stack
        self.cast_for(game, "A", mage)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        for repeat in (1, 2):
            self.assertIsNone(LoopShortcut().view(game, "pilot:A"))
            specimen = game.state.cards[game.state.stack[-1].source_object_id] if follow_source else mage
            self.target(game, "A", [original.ref])
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            result = game.act("pilot:A", {"action_id": "choose", "targets": [specimen.ref]})
            self.assertTrue(result.ok, result.summary)
            self.resolve_top(game)
            self.assertEqual("semantic.target", game.state.pending_decision.kind)
            self.assertEqual(repeat, sum(card.is_token for card in game.state.cards.values()))
        return game, original, mage

    def test_spell_copy_tokens_keep_cleanup_identities_and_hold_before_the_next_copy_resolves(self):
        game, original, mage = self.demonstrated_token_spell_copy()
        owner = LoopShortcut()
        offer = owner.view(game, "pilot:A")
        self.assertIsNotNone(offer)
        self.assertEqual(("tokens", [mage.printed_name]), (offer["kind"], offer["tokens"]))
        key = {"id": offer["id"]}
        proposal = owner.respond(game, "pilot:A", {**key, "repeat_count": 4})
        owner.respond(game, "pilot:B", {**key, "pass_repeats": 3, "hold_step": "before-token-spell"})
        for seat in "CD":
            owner.respond(game, f"pilot:{seat}", {**key, "pass_repeats": 4})
        native = _detached_session(game)
        native.commands = list(game.commands)
        native.decisions = list(game.decisions)
        LoopShortcut().execute(native, replace(proposal), {})

        async def approve_and_hold():
            actor = GameActor(GameService(game))
            try:
                offered = await actor.loop_shortcut("pilot:A")
                key = {"id": offered["id"]}
                await actor.loop_shortcut("pilot:A", {**key, "repeat_count": 4})
                await actor.loop_shortcut("pilot:B", {**key, "pass_repeats": 3, "hold_step": "before-token-spell"})
                for seat in "CD":
                    await actor.loop_shortcut(f"pilot:{seat}", {**key, "pass_repeats": 4})
                ended = await actor.loop_shortcut("pilot:A")
                self.assertEqual((3, ["B"]), (ended["completed_repeats"], ended["held"]), ended["reason"])
                playback = (await actor.inspect())["loop_result"]["token_playback"]
                self.assertEqual((1, ("T3", "T4", "T5")), (playback["per_repeat"], tuple(playback["refs"])))
            finally:
                await actor.close()

        asyncio.run(approve_and_hold())
        self.assertEqual("B", game.state.priority_player)
        self.assertEqual((original.ref, "spell_copy", [mage.ref]),
                         (game.state.stack[0].ref, game.state.stack[-1].kind, game.state.stack[-1].targets))
        self.assertEqual(native.state.cards, game.state.cards)
        self.assertEqual(native.state.stack, game.state.stack)
        self.assertEqual(native.state.turn_history, game.state.turn_history)
        self.assertEqual(native.state.delayed_triggers, game.state.delayed_triggers)
        row, = [row for row in game.commands if row["action"] == "loop_shortcut"]
        self.assertEqual(20, row["payload"]["version"])
        schema = json.loads((ROOT / "schemas/game-record-v3-command.schema.json").read_bytes())
        Draft202012Validator(schema).validate(row)
        self.replay(game, load=True)

    def test_spell_copy_tokens_follow_the_current_trigger_source_through_a_named_hold(self):
        game, original, mage = self.demonstrated_token_spell_copy(follow_source=True)
        owner = LoopShortcut()
        offer = owner.view(game, "pilot:A")
        self.assertIsNotNone(offer)
        self.assertEqual(("tokens", [mage.printed_name]), (offer["kind"], offer["tokens"]))
        self.assertIn("creature that produced the trigger", offer["steps"][0]["description"])
        key = {"id": offer["id"]}
        proposal = owner.respond(game, "pilot:A", {**key, "repeat_count": 4})
        owner.respond(game, "pilot:B", {**key, "pass_repeats": 3, "hold_step": "before-token-spell"})
        for seat in "CD":
            owner.respond(game, f"pilot:{seat}", {**key, "pass_repeats": 4})
        native = _detached_session(game)
        native.commands = list(game.commands)
        native.decisions = list(game.decisions)
        native_proposal = replace(proposal)
        LoopShortcut().execute(native, native_proposal, {})
        self.assertEqual((3, "before-token-spell"), (native_proposal.completed_repeats, native_proposal.reached_step),
                         native_proposal.reason)
        owner.execute_approved(game, proposal, {})
        self.assertEqual((3, "before-token-spell", ("B",)), (proposal.completed_repeats, proposal.reached_step, proposal.held),
                         proposal.reason)
        self.assertEqual("B", game.state.priority_player)
        self.assertEqual((original.ref, "spell_copy", ["T5"]),
                         (game.state.stack[0].ref, game.state.stack[-1].kind, game.state.stack[-1].targets))
        tokens = {card.ref: card for card in game.state.cards.values() if card.is_token}
        self.assertEqual(5, len(tokens))
        parent = mage
        for index in range(1, 6):
            token = tokens[f"T{index}"]
            self.assertEqual(parent.object_id, token.annotations["copied_from"])
            parent = token
        self.assertEqual(native.state.cards, game.state.cards)
        self.assertEqual(native.state.stack, game.state.stack)
        self.assertEqual(native.state.turn_history, game.state.turn_history)
        self.assertEqual(native.state.delayed_triggers, game.state.delayed_triggers)
        row, = [row for row in game.commands if row["action"] == "loop_shortcut"]
        self.assertEqual(21, row["payload"]["version"])
        schema = json.loads((ROOT / "schemas/game-record-v3-command.schema.json").read_bytes())
        Draft202012Validator(schema).validate(row)
        self.replay(game, load=True)

    def demonstrated_extra_turn_copy(self, *, available_repeats=4):
        game = self.session(4872)
        source = self.add(game.engine, "Nivix Guildmage")
        spell = self.add(game.engine, "Time Warp", zone="hand")
        for card in (source, spell):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 2 * available_repeats + 7, "U": available_repeats + 4,
                                 "R": available_repeats + 2})
        self.checkpoint(game)
        self.cast_for(game, "A", spell, ["A"])
        original, = game.state.stack
        for repeat in (1, 2):
            self.assertIsNone(LoopShortcut().view(game, "pilot:A"))
            activation, = (offer for offer in _actions(game, "A")
                           if offer.get("source") == source.ref and offer.get("target_schema"))
            result = game.act("pilot:A", {"action_id": activation["id"], "targets": [original.ref], "pay": "auto"})
            self.assertTrue(result.ok, result.summary)
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            result = game.act("pilot:A", {"action_id": "choose"})
            self.assertTrue(result.ok, result.summary)
            self.resolve_top(game)
            self.assertEqual(repeat, len(game.state.extra_turns))
            self.assertEqual([original.ref], [item.ref for item in game.state.stack])
        return game, original

    def test_extra_turn_copy_binds_the_mana_limit_and_restores_priority_before_the_next_turn_is_queued(self):
        game, original = self.demonstrated_extra_turn_copy()
        owner = LoopShortcut()
        offer = owner.view(game, "pilot:A")
        self.assertIsNotNone(offer)
        self.assertEqual(("extra_turns", "A", 4), (offer["kind"], offer["target"], offer["max_repeats"]))
        key = {"id": offer["id"]}
        with self.assertRaisesRegex(ValueError, "current limit"):
            owner.respond(game, "pilot:A", {**key, "repeat_count": 5})
        proposal = owner.respond(game, "pilot:A", {**key, "repeat_count": 4})
        owner.respond(game, "pilot:B", {**key, "pass_repeats": 3, "hold_step": "before-extra-turn"})
        for seat in "CD":
            owner.respond(game, f"pilot:{seat}", {**key, "pass_repeats": 4})
        native = _detached_session(game)
        native.commands = list(game.commands)
        native.decisions = list(game.decisions)
        LoopShortcut().execute(native, replace(proposal), {})
        async def approve_and_hold():
            actor = GameActor(GameService(game))
            try:
                offer = await actor.loop_shortcut("pilot:A")
                key = {"id": offer["id"]}
                await actor.loop_shortcut("pilot:A", {**key, "repeat_count": 4})
                await actor.loop_shortcut("pilot:B", {**key, "pass_repeats": 3, "hold_step": "before-extra-turn"})
                for seat in "CD":
                    await actor.loop_shortcut(f"pilot:{seat}", {**key, "pass_repeats": 4})
                result = await actor.loop_shortcut("pilot:A")
                self.assertEqual((3, ["B"]), (result["completed_repeats"], result["held"]), result["reason"])
                self.assertIn("Queue an extra turn", result["reason"])
                self.assertEqual({"seat": "A", "per_repeat": 1},
                                 (await actor.inspect())["loop_result"]["turn_playback"])
            finally:
                await actor.close()

        asyncio.run(approve_and_hold())
        self.assertEqual("B", game.state.priority_player)
        self.assertEqual(["X5", "X4", "X3", "X2", "X1"], [turn.turn_id for turn in game.state.extra_turns])
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual((original.ref, "spell_copy"), (game.state.stack[0].ref, game.state.stack[1].kind))
        self.assertEqual(native.state.cards, game.state.cards)
        self.assertEqual(native.state.extra_turns, game.state.extra_turns)
        self.assertEqual(native.state.stack, game.state.stack)
        row, = [row for row in game.commands if row["action"] == "loop_shortcut"]
        self.assertEqual(19, row["payload"]["version"])
        schema = json.loads((ROOT / "schemas/game-record-v3-command.schema.json").read_bytes())
        Draft202012Validator(schema).validate(row)
        self.replay(game, load=True)

    def demonstrated_bounce_recast(self):
        game = self.session(5133682)
        horror = self.add(game.engine, "Hullbreaker Horror")
        source = self.add(game.engine, "Mox Amber")
        alternate = self.add(game.engine, "Ornithopter", zone="hand")
        legend = self.add(game.engine, "Talrand, Sky Summoner")
        for card in (horror, source, alternate, legend):
            self.assert_closed(game, card)
        self.prepare(game)
        self.checkpoint(game)
        for repeat in (1, 2):
            self.assertIsNone(LoopShortcut().view(game, "pilot:A"))
            mana, = (row for row in _actions(game, "A") if row.get("source") == source.ref and row.get("mana_ability"))
            result = game.act("pilot:A", {"action_id": mana["id"], "mana_output": {"U": 1}})
            self.assertTrue(result.ok, result.summary)
            for cast, returned in ((alternate, source), (source, alternate)):
                self.cast_for(game, "A", game.state.cards[cast.object_id])
                self.assertEqual("semantic.target", self.resolve(game).kind)
                result = game.act("pilot:A", {"action_id": "choose", "modes": ["mode_2"], "targets": [returned.ref]})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
            self.assertEqual(repeat, game.state.players["A"].mana_pool["U"])
        return game, source, alternate, horror

    def test_bounce_recast_reconstructs_both_cards_and_restores_the_second_return_window(self):
        game, source, alternate, trigger = self.demonstrated_bounce_recast()
        owner = LoopShortcut()
        offer = owner.view(game, "pilot:A")
        self.assertIsNotNone(offer)
        self.assertEqual({"U": 1}, offer["mana_gain"])
        key = {"id": offer["id"]}
        proposal = owner.respond(game, "pilot:A", {**key, "repeat_count": 4})
        owner.respond(game, "pilot:B", {**key, "pass_repeats": 3, "hold_step": "before-second-return"})
        for seat in "CD":
            owner.respond(game, f"pilot:{seat}", {**key, "pass_repeats": 4})
        initial = {card.object_id: card.zone_change_counter for card in (source, alternate)}
        native = _detached_session(game)
        native.commands = list(game.commands)
        native.decisions = list(game.decisions)
        native_proposal = replace(proposal)
        LoopShortcut().execute(native, native_proposal, {})
        self.assertEqual((3, "before-second-return"), (native_proposal.completed_repeats, native_proposal.reached_step))
        owner.execute_approved(game, proposal, {})
        from quorune.semantic_runtime.draw_library_03_runtime import historic_spells_cast_this_turn
        # Two demonstrated cycles, three approved cycles and both casts in
        # the interrupted cycle precede the second return.
        for state in (native.state, game.state):
            self.assertEqual(12, historic_spells_cast_this_turn(state, "A"))
            self.assertEqual(0, historic_spells_cast_this_turn(state, "B"))
        self.assertEqual(native.state.cards, game.state.cards)
        self.assertEqual(native.state.turn_history, game.state.turn_history)
        self.assertEqual(native.state.spell_resolution_name_ledger, game.state.spell_resolution_name_ledger)
        self.assertEqual(native.state.stack, game.state.stack)
        self.assertEqual((3, "before-second-return", ("B",)), (proposal.completed_repeats, proposal.reached_step, proposal.held),
                         proposal.reason)
        self.assertEqual("B", game.state.priority_player)
        self.assertEqual(6, game.state.players["A"].mana_pool["U"])
        first, top = game.state.stack
        self.assertEqual((source.object_id, trigger.object_id, [alternate.ref]),
                         (first.card_object_id, top.source_object_id, top.targets))
        from quorune.stack_resolution_authority_model import permanent_entry_counter
        entry_step = permanent_entry_counter(1, game.state.permanent_entry_identity_version)
        cycle_step = permanent_entry_counter(2, game.state.permanent_entry_identity_version)
        self.assertEqual(initial[source.object_id] + 3 * cycle_step + 2, game.state.cards[source.object_id].zone_change_counter)
        self.assertEqual(initial[alternate.object_id] + 3 * cycle_step + entry_step, game.state.cards[alternate.object_id].zone_change_counter)
        row, = [row for row in game.commands if row["action"] == "loop_shortcut"]
        self.assertEqual(18, row["payload"]["version"])
        schema = json.loads((ROOT / "schemas/game-record-v3-command.schema.json").read_bytes())
        Draft202012Validator(schema).validate(row)
        self.replay(game, load=True)

    def demonstrated_paid_mana_copy(self, *, auto_pass=False):
        game = self.session(41314235)
        source = self.add(game.engine, "Basalt Monolith")
        copier = self.add(game.engine, "Rings of Brighthearth")
        for card in (source, copier):
            self.assert_closed(game, card)
        if auto_pass:
            # Give the proposer a real response so they can choose when to
            # tap the artifact between the copy and the original resolution.
            self.add(game.engine, "Island")
            self.assert_closed(game, self.add(game.engine, "Stifle", zone="hand"))
        self.prepare(game, mana={"C": 2})
        game.state.config.auto_pass_empty_priority = auto_pass
        self.checkpoint(game)

        def activate(mana):
            ability, = (offer for offer in _actions(game, "A") if offer.get("source") == source.ref
                        and offer["action"] == "activate" and bool(offer.get("mana_ability")) == mana)
            result = game.act("pilot:A", {"action_id": ability["id"], "pay": "auto"})
            self.assertTrue(result.ok, result.summary)

        for count in (3, 4):
            self.assertIsNone(LoopShortcut().view(game, "pilot:A"))
            activate(True)
            activate(False)
            choice = self.resolve(game)
            self.assertEqual("semantic.choice", choice.kind)
            self.assertEqual("offer_optional_mana_payment", choice.payload_by_actor["A"]["operation"])
            result = game.act("pilot:A", {"action_id": "choose", "pay": True})
            self.assertTrue(result.ok, result.summary)
            self.resolve_top(game)
            activate(True)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(count, game.state.players["A"].mana_pool["C"])
            self.assertFalse(game.state.cards[source.object_id].tapped)
        return game, source, copier

    def test_paid_mana_copy_can_hold_before_the_copy_resolves(self):
        game, source, _ = self.demonstrated_paid_mana_copy()
        owner = LoopShortcut()
        offer = owner.view(game, "pilot:A")
        self.assertIsNotNone(offer)
        self.assertEqual({"C": 1}, offer["mana_gain"])
        self.assertEqual(["before-copy-payment", "before-copy", "before-original"],
                         [step["window"] for step in offer["steps"] if "window" in step])
        key = {"id": offer["id"]}
        proposal = owner.respond(game, "pilot:A", {**key, "repeat_count": 4})
        owner.respond(game, "pilot:B", {**key, "pass_repeats": 3, "hold_step": "before-copy"})
        for seat in "CD":
            owner.respond(game, f"pilot:{seat}", {**key, "pass_repeats": 4})
        owner.execute_approved(game, proposal, {})
        self.assertEqual((3, "before-copy", ("B",)), (proposal.completed_repeats, proposal.reached_step, proposal.held))
        self.assertEqual("B", game.state.priority_player)
        self.assertEqual(5, game.state.players["A"].mana_pool["C"])
        self.assertTrue(game.state.cards[source.object_id].tapped)
        original, copy = game.state.stack
        self.assertEqual((source.object_id, source.object_id), (original.source_object_id, copy.source_object_id))
        event = next(event for event in reversed(game.state.events) if event.code == "stack.copy")
        self.assertEqual((original.ref, copy.ref), (event.details["source_stack"], event.details["copy_stack"]))
        row, = [row for row in game.commands if row["action"] == "loop_shortcut"]
        self.assertEqual(17, row["payload"]["version"])
        schema = json.loads((ROOT / "schemas/game-record-v3-command.schema.json").read_bytes())
        Draft202012Validator(schema).validate(row)
        self.replay(game, load=True)

    def test_paid_mana_copy_restores_an_auto_passed_window(self):
        game, source, _ = self.demonstrated_paid_mana_copy(auto_pass=True)
        self.assertTrue(any(row["seat"] == "B" and row["outcome"] == "pass_only_auto_pass"
                            for row in game.state.action_opportunities))
        owner = LoopShortcut()
        offer = owner.view(game, "pilot:A")
        self.assertIsNotNone(offer)
        self.assertEqual({"C": 1}, offer["mana_gain"])
        key = {"id": offer["id"]}
        proposal = owner.respond(game, "pilot:A", {**key, "repeat_count": 4})
        owner.respond(game, "pilot:B", {**key, "pass_repeats": 3, "hold_step": "before-copy"})
        for seat in "CD":
            owner.respond(game, f"pilot:{seat}", {**key, "pass_repeats": 4})
        owner.execute_approved(game, proposal, {})
        self.assertEqual((3, "before-copy", ("B",)), (proposal.completed_repeats, proposal.reached_step, proposal.held),
                         proposal.reason)
        self.assertEqual("B", game.state.priority_player)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(5, game.state.players["A"].mana_pool["C"])
        original, copy = game.state.stack
        self.assertEqual((source.object_id, source.object_id), (original.source_object_id, copy.source_object_id))
        row, = [row for row in game.commands if row["action"] == "loop_shortcut"]
        self.assertEqual(17, row["payload"]["version"])
        self.replay(game, load=True)

    def demonstrated_draw_damage(self, *, extra_cards=0, target_life=40, stifle=False, unproved_draw_after=None):
        game = self.session(10892353)
        source = self.add(game.engine, "Niv-Mizzet, Parun")
        aura = self.add(game.engine, "Curiosity", zone="hand")
        tome = self.add(game.engine, "Jayemdae Tome")
        for card in (source, aura, tome):
            self.assert_closed(game, card)
        if stifle:
            self.assert_closed(game, self.add(game.engine, "Stifle", seat="B", zone="hand"))
        for index in range(extra_cards):
            self.add(game.engine, ("Plains", "Forest", "Island")[index % 3],
                     zone="library", ref=f"draw-fixture-{index}")
        if unproved_draw_after is not None:
            special = self.add(game.engine, "Lonely Sandbar", zone="library")
            self.assert_closed(game, special)
            library = game.state.players["A"].zones["library"]
            library.remove(special.object_id)
            # The seed action and two demonstrations draw the first three cards.
            library.insert(len(library) - 3 - unproved_draw_after, special.object_id)
        self.prepare(game, mana={"C": 4, "U": 2 if unproved_draw_after is not None else 1})
        game.state.config.auto_pass_empty_priority = True
        if stifle:
            game.state.players["B"].mana_pool["U"] = 1
        game.state.players["B"].life = target_life
        self.checkpoint(game)
        self.cast_for(game, "A", aura, [source.ref])
        self.resolve(game)
        activation, = (offer for offer in _actions(game, "A") if offer.get("source") == tome.ref)
        self.assertTrue(game.act("pilot:A", {"action_id": activation["id"], "pay": "auto"}).ok)
        for _ in range(2):
            self.assertEqual("semantic.target", self.resolve(game).kind)
            self.assertIsNone(LoopShortcut().view(game, "pilot:A"))
            self.target(game, "A", ["B"])
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            self.assertTrue(game.act("pilot:A", {"action_id": "choose", "choice": "apply"}).ok)
        return game, source, aura

    def test_draw_damage_offer_keeps_draws_private_and_holds_before_optional_draw(self):
        game, source, aura = self.demonstrated_draw_damage(target_life=8, extra_cards=5)
        owner = LoopShortcut()
        offer = owner.view(game, "pilot:A")
        self.assertIsNotNone(offer)
        self.assertEqual(("draw", "B", 5), (offer["kind"], offer["target"], offer["max_repeats"]))
        self.assertEqual([source.ref, aura.ref], [step["source"] for step in offer["steps"]])
        library = game.state.players["A"].zones["library"][:]
        offered_refs = [game.state.cards[identity].ref for identity in library[-4:]]
        self.assertTrue(all(ref not in json.dumps(offer) for ref in offered_refs))
        key = {"id": offer["id"]}
        proposal = owner.respond(game, "pilot:A", {**key, "repeat_count": 5})
        owner.respond(game, "pilot:B", {**key, "pass_repeats": 3, "hold_step": "before-draw"})
        for seat in "CD":
            owner.respond(game, f"pilot:{seat}", {**key, "pass_repeats": 5})
        owner.execute_approved(game, proposal, {})
        self.assertEqual((3, "before-draw", ("B",)), (proposal.completed_repeats, proposal.reached_step, proposal.held))
        self.assertEqual("B", game.state.priority_player)
        self.assertEqual(2, game.state.players["B"].life)
        self.assertEqual(library[:-3], game.state.players["A"].zones["library"])
        self.assertEqual(list(reversed(library[-3:])), game.state.players["A"].zones["hand"][-3:])
        self.assertFalse(any(ref in json.dumps(game.packet("pilot:B", full=True)) for ref in offered_refs))
        row, = [row for row in game.commands if row["action"] == "loop_shortcut"]
        self.assertEqual(16, row["payload"]["version"])
        schema = json.loads((ROOT / "schemas/game-record-v3-command.schema.json").read_bytes())
        Draft202012Validator(schema).validate(row)
        private = [event for event in game.state.events if event.code == "card.draw.private"
                   and event.details.get("objects") == [offered_refs[-2]]]
        self.assertTrue(private)
        self.assertTrue(all(set(event.visibility) == {"A", "analyst"} for event in private))
        self.replay(game, load=True)

    def test_draw_damage_rechecks_deferred_codex_holds_without_forecasting_draws(self):
        game, source, _ = self.demonstrated_draw_damage(stifle=True, extra_cards=12)
        stifle, = (card for card in game.state.cards.values() if card.printed_name == "Stifle")
        owner = LoopShortcut()
        offer = owner.view(game, "pilot:A")
        self.assertIsNotNone(offer)
        key = {"id": offer["id"]}
        proposal = owner.respond(game, "pilot:A", {**key, "repeat_count": 9})
        start_hash = authoritative_state_hash(game.state)
        library = game.state.players["A"].zones["library"][:]
        with patch("quorune.loop_shortcut._detached_session", side_effect=AssertionError("No forecast of future draws")):
            owner.respond(game, "pilot:D", {**key, "pass_repeats": 3, "hold_step": "before-draw"},
                          intervention=LoopIntervention(source.ref, None))
            owner.respond(game, "pilot:B", {**key, "pass_repeats": 6, "hold_step": "before-damage"},
                          intervention=LoopIntervention(stifle.ref, f"cast:{stifle.ref}"))
        self.assertEqual(start_hash, authoritative_state_hash(game.state))
        self.assertEqual({3, 6}, set(proposal.responses.values()))
        self.assertEqual({}, proposal.hold_steps)
        owner.respond(game, "pilot:C", {**key, "pass_repeats": 9})
        owner.execute_approved(game, proposal, {})
        self.assertEqual((6, "before-damage", ("B",)), (proposal.completed_repeats, proposal.reached_step, proposal.held),
                         proposal.reason)
        self.assertEqual(9, proposal.responses["D"])
        self.assertEqual("B", game.state.priority_player)
        self.assertIn(f"cast:{stifle.ref}", {offer["id"] for offer in _actions(game, "B")})
        self.assertEqual(32, game.state.players["B"].life)
        self.assertEqual(library[:-6], game.state.players["A"].zones["library"])
        self.assertEqual(list(reversed(library[-6:])), game.state.players["A"].zones["hand"][-6:])
        rows = [row for row in game.commands if row["action"] == "loop_shortcut"]
        schema = json.loads((ROOT / "schemas/game-record-v3-command.schema.json").read_bytes())
        self.assertEqual([0, 3], [row["payload"].get("prior_repeats", 0) for row in rows])
        self.assertEqual([16, 16], [row["payload"]["version"] for row in rows])
        for row in rows:
            Draft202012Validator(schema).validate(row)
        self.replay(game, load=True)

    def test_draw_damage_compacts_only_the_verified_prefix_before_a_new_hand_ability(self):
        game, _, _ = self.demonstrated_draw_damage(extra_cards=10, unproved_draw_after=4)
        special, = (card for card in game.state.cards.values() if card.printed_name == "Lonely Sandbar")
        self.assertEqual(special.object_id, game.state.players["A"].zones["library"][-5])
        owner = LoopShortcut()
        offer = owner.view(game, "pilot:A")
        self.assertIsNotNone(offer)
        self.assertNotIn(special.ref, json.dumps(offer))
        key = {"id": offer["id"]}
        proposal = owner.respond(game, "pilot:A", {**key, "repeat_count": 8})
        for seat in "BCD":
            owner.respond(game, f"pilot:{seat}", {**key, "pass_repeats": 8})
        changed = _detached_session(game)
        changed.commands = list(game.commands)
        changed.decisions = list(game.decisions)
        interrupted = replace(proposal)
        prior_library = game.state.players["A"].zones["library"]
        with patch("quorune.loop_shortcut.verify_draw_repeat", return_value=False):
            LoopShortcut().execute_approved(changed, interrupted, {})
        self.assertEqual(4, interrupted.completed_repeats)
        self.assertIn("changed result", interrupted.reason)
        self.assertEqual(prior_library[:-5], changed.state.players["A"].zones["library"])
        self.assertEqual(special.object_id, changed.state.players["A"].zones["hand"][-1])
        self.assertEqual("semantic.target", changed.state.pending_decision.kind)
        self.assertNotIn(special.ref, json.dumps(changed.packet("pilot:B", full=True)))
        self.replay(changed, load=True)

        start = len(game.commands)
        owner.execute_approved(game, proposal, {})
        self.assertEqual(8, proposal.completed_repeats, proposal.reason)
        self.assertIsNone(proposal.reason)
        commands = game.commands[start:]
        # Under mana_auto_payment_preference_version 3 (colorless-first), Jayemdae Tome
        # preserves {U: 1}, so Lonely Sandbar's cycling ability grants an explicit priority
        # window (pass) before each Curiosity optional draw once Lonely Sandbar is drawn.
        self.assertEqual(
            ["loop_shortcut", "choose", "choose", "choose", *["pass", "choose", "choose"] * 2, "pass", "choose"],
            [row["action"] for row in commands],
        )
        self.assertEqual((16, 4), (commands[0]["payload"]["version"], commands[0]["payload"]["committed_repeats"]))
        schema = json.loads((ROOT / "schemas/game-record-v3-command.schema.json").read_bytes())
        Draft202012Validator(schema).validate(commands[0])
        self.assertEqual(special.object_id, game.state.players["A"].zones["hand"][-4])
        self.assertNotIn(special.ref, json.dumps(game.packet("pilot:B", full=True)))
        self.replay(game, load=True)

    def demonstrated_counter_recharge(self, *, target_life=40, auto_pass=True, extra_observer=False):
        game = self.session(323230)
        heliod = self.add(game.engine, "Heliod, Sun-Crowned")
        ballista = self.add(game.engine, "Walking Ballista")
        for card in (heliod, ballista):
            self.assert_closed(game, card)
        if extra_observer:
            observer = self.add(game.engine, "Soul Warden", seat="B")
            self.assert_closed(game, observer)
        ballista.counters["+1/+1"] = 2
        self.prepare(game, mana={"W": 1, "C": 1})
        game.state.config.auto_pass_empty_priority = auto_pass
        game.state.players["B"].life = target_life
        self.checkpoint(game)

        def activate(source, target):
            offer, = (row for row in _actions(game, "A") if row.get("source") == source.ref
                      and (source is heliod or (row.get("cost_summary") or {}).get("remove_source_counter")))
            group, = offer["target_schema"]["groups"]
            result = game.act("pilot:A", {"action_id": offer["id"], "choices": {
                "targets": {group["id"]: [target]}, "pay": "auto",
            }})
            self.assertTrue(result.ok, result.summary)

        activate(heliod, ballista.ref)
        self.resolve(game)
        for _ in range(2):
            self.assertIsNone(LoopShortcut().view(game, "pilot:A"))
            activate(ballista, "B")
            self.assertEqual("semantic.target", self.resolve(game).kind)
            self.target(game, "A", [ballista.ref])
            self.assertIsNone(self.resolve(game))
        self.assertEqual(2, ballista.counters["+1/+1"])
        return game, heliod, ballista

    def test_counter_recharge_preserves_an_auto_passed_trigger_window(self):
        game, heliod, ballista = self.demonstrated_counter_recharge(target_life=8)
        async def approve_and_hold():
            actor = GameActor(GameService(game))
            try:
                offer = await actor.loop_shortcut("pilot:A")
                self.assertIsNotNone(offer)
                self.assertEqual(("life", "B", 5), (offer["kind"], offer["target"], offer["max_repeats"]))
                self.assertEqual([ballista.ref, heliod.ref], [step["source"] for step in offer["steps"]])
                key = {"id": offer["id"]}
                with self.assertRaises(ValueError):
                    await actor.loop_shortcut("pilot:A", {**key, "repeat_count": 6})
                await actor.loop_shortcut("pilot:A", {**key, "repeat_count": 5})
                await actor.loop_shortcut("pilot:B", {**key, "pass_repeats": 3, "hold_step": offer["steps"][1]["window"]})
                for seat in "CD":
                    await actor.loop_shortcut(f"pilot:{seat}", {**key, "pass_repeats": 5})
                finished = await actor.loop_shortcut("pilot:A")
                self.assertEqual((3, ["B"]), (finished["completed_repeats"], finished["held"]), finished["reason"])
                self.assertIn("Restore", finished["reason"])
                self.assertEqual([
                    {"seat": "B", "starting_life": 6, "delta": -1},
                    {"seat": "A", "starting_life": 42, "delta": 1},
                ], (await actor.inspect())["loop_result"]["life_playback"])
            finally:
                await actor.close()

        asyncio.run(approve_and_hold())
        self.assertEqual((46, 2), (game.state.players["A"].life, game.state.players["B"].life))
        self.assertEqual("B", game.state.priority_player)
        item, = game.state.stack
        self.assertEqual((heliod.object_id, [ballista.ref]), (item.source_object_id, item.targets))
        self.assertEqual(1, game.state.cards[ballista.object_id].counters["+1/+1"])
        row, = [row for row in game.commands if row["action"] == "loop_shortcut"]
        self.assertEqual(14, row["payload"]["version"])
        schema = json.loads((ROOT / "schemas/game-record-v3-command.schema.json").read_bytes())
        Draft202012Validator(schema).validate(row)
        crime_ids = [fact.target for fact in game.state.turn_history.events if fact.kind == "crime_committed"]
        self.assertEqual([game.engine._stable_runtime_id("stack", f"S{ref}") for ref in range(2, 13, 2)], crime_ids)
        self.replay(game, load=True)

    def test_counter_recharge_uses_native_repeats_with_an_unproved_observer(self):
        game, _, ballista = self.demonstrated_counter_recharge(extra_observer=True)
        owner = LoopShortcut()
        key = {"id": owner.view(game, "pilot:A")["id"]}
        proposal = owner.respond(game, "pilot:A", {**key, "repeat_count": 4})
        for seat in "BCD":
            owner.respond(game, f"pilot:{seat}", {**key, "pass_repeats": 4})
        start = len(game.commands)
        owner.execute_approved(game, proposal, {})
        self.assertEqual(4, proposal.completed_repeats, proposal.reason)
        self.assertIsNone(proposal.reason)
        self.assertEqual(["activate", "choose"] * 4, [row["action"] for row in game.commands[start:]])
        self.assertEqual(2, game.state.cards[ballista.object_id].counters["+1/+1"])
        self.assertEqual((46, 34), (game.state.players["A"].life, game.state.players["B"].life))
        self.replay(game, load=True)

    def test_derevi_command_zone_activation_pays_no_cast_tax(self):
        game = self.session(518337)
        source, = (card for card in game.state.cards.values() if card.owner == "A" and card.is_commander)
        self.assert_closed(game, source)
        self.prepare(game, mana={"G": 1, "W": 1, "U": 1, "C": 1})
        game.state.players["A"].commander_casts[source.object_id] = 2
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.engine._grant_priority("A")
        game.engine.pump()
        self.checkpoint(game)

        activation, = (row for row in _actions(game, "A") if row.get("source") == source.ref)
        result = game.act("pilot:A", {"action_id": activation["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("command", game.state.cards[source.object_id].zone)
        self.assertEqual("activated_ability", game.state.stack[-1].kind)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertEqual(2, game.state.players["A"].commander_casts[source.object_id])
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.replay(game, load=True)

    def test_neoform_exact_sacrifice_value_and_entry_counter(self):
        game = self.session(206339)
        spell = self.add(game.engine, "Neoform", zone="hand")
        payment = self.add(game.engine, "Llanowar Elves")
        legal = self.add(game.engine, "Sakura-Tribe Elder", zone="library")
        low = self.add(game.engine, "Elvish Mystic", zone="library")
        high = self.add(game.engine, "Reclamation Sage", zone="library")
        self.assert_closed(game, spell)
        self.prepare(game, mana={"G": 1, "U": 1})
        self.checkpoint(game)

        action = self.action(game, "A", spell)
        result = game.act("pilot:A", {"action_id": action["id"], "sacrifice_cards": [payment.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", game.state.cards[payment.object_id].zone)
        self.assertEqual("semantic.search", self.resolve(game).kind)
        for hidden in ("B", "C", "D"):
            self.assertIsNone(game.packet(f"pilot:{hidden}", full=True)["decision"])
        packet = game.packet("pilot:A", full=True)["decision"]
        self.assertEqual({"equal": 2}, packet["ctx"]["search_spec"]["selector"]["mana_value"])
        options = packet["ctx"]["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertIn(legal.ref, options)
        self.assertNotIn(low.ref, options)
        self.assertNotIn(high.ref, options)

        shuffles = game.state.players["A"].stats.get("shuffle_count", 0)
        result = game.act("pilot:A", {"action_id": "choose", "search_cards": [legal.ref]})
        self.assertTrue(result.ok, result.summary)
        self.settle(game)
        card = game.state.cards[legal.object_id]
        self.assertEqual(("battlefield", {"+1/+1": 1}), (card.zone, card.counters))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertEqual(shuffles + 1, game.state.players["A"].stats.get("shuffle_count", 0))
        self.replay(game, load=True)

    def test_gornog_groups_attack_and_replaces_defender_subtypes(self):
        game = self.session(490613)
        source = self.add(game.engine, "Gornog, the Red Reaper")
        warrior = self.add(game.engine, "Goblin Piker")
        defender = self.add(game.engine, "Grizzly Bears", seat="B")
        unrelated = self.add(game.engine, "Runeclaw Bear", seat="C")
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)

        self.attack(game, [(source, "B"), (warrior, "B")])
        self.assertEqual(1, self.trigger_count(game, source))
        decision = game.packet("pilot:A", full=True)["decision"]
        schema = decision["ctx"]["target_schema"]
        targets = schema.get("groups") or [schema]
        self.assertIn(defender.ref, targets[0]["legal_refs"])
        self.assertNotIn(unrelated.ref, targets[0]["legal_refs"])
        result = game.act("pilot:A", {"action_id": "choose", "targets": [defender.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"coward"}, game.engine._effective_type_parts(game.state.cards[defender.object_id])[1])
        self.assertEqual(3, game.engine._numeric_stat(warrior.object_id, "power"))
        self.assertTrue(any(effect.duration.value == "zone_object" for effect in game.state.continuous_effects))
        self.replay(game, load=True)

    def test_ajani_transforms_and_counts_creatures_for_reflexive_damage(self):
        game = self.session(237442)
        ajani = self.add(game.engine, "Ajani, Nacatl Pariah // Ajani, Nacatl Avenger", zone="hand")
        feeder = self.add(game.engine, "Carrion Feeder")
        self.add(game.engine, "Goblin Piker")
        self.assert_closed(game, ajani)
        self.prepare(game, mana={"W": 1, "C": 1})
        self.checkpoint(game)
        self.cast(game, "A", ajani)
        self.assertIsNone(self.resolve(game))
        cat, = (card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token)

        sacrifice, = (row for row in _actions(game, "A") if row.get("source") == feeder.ref)
        result = game.act("pilot:A", {"action_id": sacrifice["id"], "cost_cards": [cat.ref]})
        self.assertTrue(result.ok, result.summary)
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual("semantic.choice", pending.kind)
        result = game.act("pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertIn("Ajani, Nacatl Avenger", game.engine._effective_card_data(game.state.cards[ajani.object_id])["name"])

        loyalty, = (row for row in _actions(game, "A") if row.get("source") == ajani.ref
                    and (row.get("cost_summary") or {}).get("loyalty") == 0)
        result = game.act("pilot:A", {"action_id": loyalty["id"]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        life = game.state.players["B"].life
        result = game.act("pilot:A", {"action_id": "choose", "targets": ["B"]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life - 3, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_najeela_other_players_warrior_gets_token_and_additional_combat(self):
        game = self.session(1557337)
        najeela = self.add(game.engine, "Najeela, the Blade-Blossom", seat="B")
        warrior = self.add(game.engine, "Goblin Piker")
        self.assert_closed(game, najeela)
        for name in ("Plains", "Island", "Swamp", "Mountain", "Forest"):
            self.add(game.engine, name, seat="B", ref=f"mana-{name}")
        self.prepare(game)
        self.checkpoint(game)

        self.attack(game, [(warrior, "C")])
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual(("pilot:B",), tuple(game.pending_principals()))
        result = game.act("pilot:B", {"action_id": "choose", "choice": "apply"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(("pilot:A",), tuple(game.pending_principals()))
        packet = game.packet("pilot:A", full=True)["decision"]["ctx"]
        token, = packet["legal_actions"][0]["choice_schema"]["legal_refs"]
        result = game.act("pilot:A", {"action_id": "choose", "attacking": {token: "C"}})
        self.assertTrue(result.ok, result.summary)
        created, = (card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield")
        self.assertEqual(("A", "A", True), (created.owner, created.controller, created.tapped))
        self.assertEqual("C", game.state.combat.attackers[created.object_id])
        while game.state.priority_player != "B":
            step = game.act(game.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(step.ok, step.summary)
        activation, = (row for row in _actions(game, "B") if row.get("source") == najeela.ref)
        result = game.act("pilot:B", {"action_id": activation["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        for card in (warrior, created):
            self.assertFalse(game.state.cards[card.object_id].tapped)
            keywords = {word.casefold() for word in game.engine._effective_card_data(game.state.cards[card.object_id])["keywords"]}
            self.assertTrue({"trample", "lifelink", "haste"} <= keywords)
        self.assertEqual(1, game.state.extra_combat_phases)
        self.assertEqual("A", game.state.active_player)
        self.replay(game, load=True)

    def extra_combat_witness(self, *, commander=False):
        name = "Najeela, the Blade-Blossom"
        if commander:
            deck = DeckDefinition("Extra combats", [DeckEntry(name, 1, "commander"), DeckEntry("Plains", 30)], [name])
            with patch.object(self, "deck", deck):
                game = self.session(86152192)
            source, = (card for card in game.state.cards.values() if card.is_commander and card.owner == "A")
            najeela = game.engine.move_card(source.object_id, "battlefield", log=False)
        else:
            game = self.session(86152192)
            najeela = self.add(game.engine, name)
        will = self.add(game.engine, "Nature's Will")
        for card in (najeela, will):
            self.assert_closed(game, card)
        for land in ("Plains", "Island", "Swamp", "Mountain", "Forest"):
            self.add(game.engine, land)
        najeela.acquired_control_turn_count = -1
        self.prepare(game)
        game.state.players["B"].life = 1000
        self.checkpoint(game)

        for repeat in range(1, 4):
            self.attack(game, [(najeela, "B")])
            pending = self.resolve(game)
            self.assertEqual("semantic.choice", pending.kind)
            result = game.act("pilot:A", {"action_id": "choose", "choice": "decline"})
            self.assertTrue(result.ok, result.summary)
            expected_life = 1000 - 3 * repeat
            self.until(game, lambda session: session.state.phase == "combat"
                       and session.state.players["B"].life == expected_life
                       and session.state.priority_player == "A" and not session.state.stack)
            activation, = (row for row in _actions(game, "A") if row.get("source") == najeela.ref)
            result = game.act("pilot:A", {"action_id": activation["id"], "pay": "auto"})
            self.assertTrue(result.ok, result.summary)
            self.assertIsNone(self.resolve(game))
            if repeat < 3:
                self.assertEqual((), _observed_combat_witness(game))
        return game, najeela

    def test_extra_combat_witness_matches_two_complete_public_transcripts(self):
        from quorune import loop_observed_record
        from quorune.loop_combat_outcome import CombatCycleOutcome
        from quorune.loop_observed_record import apply_observed_projection
        from quorune.loop_shortcut import _RollbackBoundary

        game, najeela = self.extra_combat_witness()
        witness = _observed_combat_witness(game)
        attack, = (row for row in witness if row.kind == "combat.attackers")
        self.assertEqual({"attackers": {najeela.ref: "B"}}, attack.choices)
        self.assertEqual("combat_damage", witness[0].combat_step)
        self.assertEqual({"A", "B", "C", "D"}, {row.seat for row in witness})
        broken = replace(game, commands=[*game.commands[:-1], {**game.commands[-1], "rng": {"consumed": True}}])
        self.assertEqual((), _observed_combat_witness(broken))
        before = authoritative_state_hash(game.state), len(game.commands), len(game.decisions)
        invalid = tuple(replace(row, choices={"attackers": {"missing": "B"}}) if row is attack else row for row in witness)

        def rejected_first(boundary):
            result = _replay_observed_priority_cycle(
                game, invalid, {}, consented=frozenset(game.state.active_seats()), verify=lambda *_: True,
                _outer_boundary=boundary,
            )
            self.assertIsNone(result)
            self.assertIsNot(game.state, boundary.state)
            return result

        with patch.object(_RollbackBoundary, "capture", wraps=_RollbackBoundary.capture) as capture:
            self.assertFalse(apply_observed_projection(
                game, lambda: self.fail("ran a final witness"), lambda _: self.fail("projected a rejected witness"),
                first_repeat=rejected_first,
            ))
        capture.assert_called_once_with(game)
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands), len(game.decisions)))

        def same_outcome(before, after):
            def outcome(current):
                return public_combat_cycle_outcome(before, current, "A", _CYCLE_JOURNAL_FIELDS)

            verified = outcome(after)
            self.assertIsNotNone(verified)
            self.assertEqual(("B", 3, 3), (verified.target, verified.damage, verified.gain))
            self.assertIsNone(outcome(replace(after, extra_combat_phases=2)))
            blocked = replace(after.combat, blockers={najeela.object_id: ["new blocker"]})
            self.assertIsNone(outcome(replace(after, combat=blocked)))
            grant = after.continuous_effects[-1]
            changed = [*after.continuous_effects[:-1], replace(grant, operations=grant.operations[:-1])]
            self.assertIsNone(outcome(replace(after, continuous_effects=changed)))
            return True

        replay = _replay_observed_priority_cycle(
            game, witness, {}, consented=frozenset(game.state.active_seats()), verify=same_outcome,
        )
        self.assertIsNotNone(replay)
        shortcut = LoopShortcut()
        public = shortcut.view(game, "pilot:A")
        self.assertIsNotNone(public)
        self.assertEqual(("combat", "B", 3, 3, 200), (
            public["kind"], public["target"], public["life_loss"], public["life_gain"], public["max_repeats"],
        ))
        ballot = {"id": public["id"]}
        shortcut.respond(game, "pilot:A", {**ballot, "repeat_count": 101})
        shortcut.respond(game, "pilot:B", {**ballot, "pass_repeats": 100, "hold_step": "before-damage"})
        shortcut.respond(game, "pilot:C", {**ballot, "pass_repeats": 101})
        proposal = shortcut.respond(game, "pilot:D", {**ballot, "pass_repeats": 101})
        command_start = len(game.commands)
        apply = loop_observed_record.apply_observed_projection
        safe_repeats = CombatCycleOutcome.safe_repeats

        def observe_boundaries(*args, **kwargs):
            with (patch.object(_RollbackBoundary, "capture", wraps=_RollbackBoundary.capture) as capture,
                  patch.object(CombatCycleOutcome, "safe_repeats", autospec=True, side_effect=safe_repeats) as bound):
                accepted = apply(*args, **kwargs)
            self.assertEqual(2, capture.call_count)
            self.assertEqual(1, bound.call_count)
            return accepted

        with (patch.object(shortcut, "execute", side_effect=AssertionError("Expected the compact combat path")),
              patch.object(loop_observed_record, "apply_observed_projection", side_effect=observe_boundaries)):
            shortcut.execute_approved(game, proposal, {})
        self.assertEqual((100, "before-damage", ("B",)), (proposal.completed_repeats, proposal.reached_step, proposal.held))
        self.assertEqual(("declare_blockers", "B", 688, 349), (
            game.state.step, game.state.priority_player, game.state.players["B"].life, game.state.players["A"].life,
        ))
        compact = game.commands[command_start]
        self.assertEqual(("loop_shortcut", 10), (compact["action"], compact["payload"]["version"]))
        schema = json.loads((ROOT / "schemas/game-record-v3-command.schema.json").read_bytes())
        Draft202012Validator(schema).validate(compact)
        self.replay(game, load=True)

    def test_observed_projection_restores_its_untouched_checkpoint_at_each_failed_boundary(self):
        from quorune.loop_observed_record import apply_observed_projection
        from quorune.loop_shortcut import _ObservedReplay

        game = self.session(392048)
        original = authoritative_state_hash(game.state)
        original_life = game.state.players["A"].life
        for mode, expected in (("interrupted", ["first"]), ("middle_error", ["first", "middle"]),
                               ("final_decline", ["first", "middle", "last"])):
            with self.subTest(mode=mode):
                seen = []
                boundaries = []

                def first(boundary):
                    seen.append("first")
                    boundaries.append(boundary)
                    self.assertIsNot(game.state, boundary.state)
                    game.state.players["A"].life += 1
                    return _ObservedReplay(boundary, False, interrupted=mode == "interrupted")

                def project(before):
                    seen.append("middle")
                    self.assertIs(before, boundaries[0].state)
                    self.assertEqual(original_life, before.players["A"].life)
                    game.state.players["A"].life += 2
                    if mode == "middle_error":
                        raise RuntimeError("fixture projector failed")
                    return True

                def last():
                    seen.append("last")
                    game.state.players["A"].life += 3
                    return None

                if mode == "middle_error":
                    with self.assertRaisesRegex(RuntimeError, "fixture projector failed"):
                        apply_observed_projection(game, last, project, first_repeat=first)
                else:
                    self.assertFalse(apply_observed_projection(game, last, project, first_repeat=first))
                self.assertEqual(expected, seen)
                self.assertIs(game.state, boundaries[0].state)
                self.assertEqual(original, authoritative_state_hash(game.state))

    def test_extra_combat_shortcut_stops_at_commander_damage_limit(self):
        game, najeela = self.extra_combat_witness(commander=True)
        damage_key = najeela.commander_designation_id
        self.assertEqual({damage_key: 9}, game.state.players["B"].commander_damage_received)

        shortcut = LoopShortcut()
        offer = shortcut.view(game, "pilot:A")
        self.assertIsNotNone(offer)
        self.assertEqual(3, offer["max_repeats"])
        ballot = {"id": offer["id"]}
        with self.assertRaisesRegex(ValueError, "current limit"):
            shortcut.respond(game, "pilot:A", {**ballot, "repeat_count": 4})
        shortcut.respond(game, "pilot:A", {**ballot, "repeat_count": 3})
        for seat in "BCD":
            proposal = shortcut.respond(game, f"pilot:{seat}", {**ballot, "pass_repeats": 3})
        with patch.object(shortcut, "execute", side_effect=AssertionError("Expected compact commander combat")):
            shortcut.execute_approved(game, proposal, {})
        self.assertEqual(3, proposal.completed_repeats)
        self.assertEqual("loop_shortcut", game.commands[-1]["action"])
        self.assertEqual({damage_key: 18}, game.state.players["B"].commander_damage_received)
        self.assertEqual(982, game.state.players["B"].life)
        self.assertIsNone(LoopShortcut().view(game, "pilot:A"))

        self.attack(game, [(najeela, "B")])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        result = game.act("pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertTrue(result.ok, result.summary)
        self.until(game, lambda session: not session.state.players["B"].in_game)
        self.assertEqual({damage_key: 21}, game.state.players["B"].commander_damage_received)
        self.assertGreater(game.state.players["B"].life, 0)
        self.replay(game, load=True)

    def demonstrate_mill_actions(self, game, seed):
        self.cast_for(game, "A", seed, ["B"])
        for batch in range(3):
            if batch:
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                result = game.act("pilot:A", {"action_id": "choose", "choice": "apply"})
                self.assertTrue(result.ok, result.summary)
            self.assertEqual("trigger.order", self.resolve(game).kind)
            options = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
            order = [item["id"] for item in reversed(options)]
            result = game.act("pilot:A", {"action_id": "order", "triggers": order})
            self.assertTrue(result.ok, result.summary)
            if batch < 2:
                self.assertIsNone(_observed_growing_mill_witness(game, "A"))

    def test_growing_mill_witness_rebinds_public_occurrences_and_keeps_lower_stack(self):
        game = self.session(5019923)
        ascension = self.add(game.engine, "Bloodchief Ascension")
        mindcrank = self.add(game.engine, "Mindcrank")
        seed = self.add(game.engine, "Shock", zone="hand")
        response_land = self.add(game.engine, "Island", seat="C")
        stifle = self.add(game.engine, "Stifle", seat="C", zone="hand")
        self.add(game.engine, "Island", ref="mill-witness-island")
        self.add(game.engine, "Stifle", zone="hand", ref="mill-witness-response")
        ascension.counters["quest"] = 3
        for card in (ascension, mindcrank, seed):
            self.assert_closed(game, card)
        self.prepare(game, mana={"R": 1})
        game.state.config.auto_pass_empty_priority = True
        game.state.players["B"].life = 1000
        library = game.state.players["B"].zones["library"]
        for index, name in ((-9, "Forest"), (-11, "Runeclaw Bear"), (-12, "Shock")):
            alternate = self.add(game.engine, name, seat="B", zone="outside", ref=f"mill-example-{index}")
            game.state.players["B"].zones["outside"].remove(alternate.object_id)
            del game.state.cards[alternate.object_id]
            oid = library[index]
            game.state.cards[oid] = replace(game.state.cards[oid], oracle_id=alternate.oracle_id,
                                            printed_name=alternate.printed_name, printing=alternate.printing,
                                            initial_identity=alternate.initial_identity)
        graveyard_ability = self.add(game.engine, "Gravecrawler", seat="B", zone="outside")
        game.state.players["B"].zones["outside"].remove(graveyard_ability.object_id)
        del game.state.cards[graveyard_ability.object_id]
        shuffle_trigger = self.add(game.engine, "Kozilek, Butcher of Truth", seat="B", zone="outside")
        self.assert_closed(game, shuffle_trigger)
        game.state.players["B"].zones["outside"].remove(shuffle_trigger.object_id)
        del game.state.cards[shuffle_trigger.object_id]
        later_id = library[-15]
        game.state.cards[later_id] = replace(game.state.cards[later_id], oracle_id=graveyard_ability.oracle_id,
                                            printed_name=graveyard_ability.printed_name, printing=graveyard_ability.printing,
                                            initial_identity=graveyard_ability.initial_identity)
        self.checkpoint(game)
        self.demonstrate_mill_actions(game, seed)

        cycle = _observed_growing_mill_witness(game, "A")
        self.assertIsNotNone(cycle)
        self.assertTrue(any(row["seat"] == "B" and row["outcome"] == "pass_only_auto_pass"
                            for row in game.state.action_opportunities))
        self.assertFalse(any(row["actor"] == "B" and row["kind"] == "priority" for row in game.decisions))
        opportunities = list(game.state.action_opportunities)
        skipped = next(index for index in range(len(opportunities) - 1, -1, -1)
                       if opportunities[index]["seat"] == "B" and opportunities[index]["outcome"] == "pass_only_auto_pass")
        opportunities[skipped] = {**opportunities[skipped], "meaningful_actions_exist": True}
        with patch.object(game.state, "action_opportunities", opportunities):
            self.assertIsNone(_observed_growing_mill_witness(game, "A"))
        self.assertEqual((1, 0), cycle.steps[-1].batch_order.positions)
        old_stack = tuple(item.ref for item in game.state.stack)
        library = tuple(game.state.players["B"].zones["library"])

        def verify(before, after):
            outcome = public_mill_cycle_outcome(before, after, "A", _CYCLE_JOURNAL_FIELDS)
            self.assertEqual(cycle.outcome, outcome)
            self.assertEqual(("B", 2, 2, 2), (outcome.target, outcome.count, outcome.loss, outcome.gain))
            self.assertEqual(len(library) // 2, outcome.safe_repeats(before))
            private = next(i for i in range(len(before.events), len(after.events)) if after.events[i].code == "card.mill")
            events = list(after.events)
            events[private] = replace(events[private], visibility=["A"])
            self.assertIsNone(public_mill_cycle_outcome(
                before, replace(after, events=events), "A", _CYCLE_JOURNAL_FIELDS,
            ))
            self.assertEqual(old_stack[:-1], tuple(item.ref for item in after.stack[:-2]))
            self.assertEqual(library[:-2], tuple(after.players["B"].zones["library"]))
            self.assertEqual(before.players["B"].life - 2, after.players["B"].life)
            self.assertEqual(before.players["A"].life + 2, after.players["A"].life)
            batch = next(row for row in reversed(game.decisions) if row["kind"] == "trigger.order")
            offered = tuple(step["id"] for step in batch["decision_context"]["triggers"])
            self.assertEqual(tuple(reversed(offered)), tuple(item.ref for item in after.stack[-2:]))
            return True

        self.assertIsNotNone(_replay_observed_priority_cycle(
            game, cycle.steps, {}, consented=frozenset(game.state.active_seats()), verify=verify, mill_outcome=cycle.outcome,
        ))
        branched = _detached_session(game)
        with patch("quorune.loop_shortcut.rebind_public_batch_order", return_value=None):
            stopped = _replay_observed_priority_cycle(
                branched, cycle.steps, {}, consented=frozenset(branched.state.active_seats()),
                verify=lambda *_: False, mill_outcome=cycle.outcome,
            )
        self.assertTrue(stopped.interrupted)
        self.assertEqual("trigger.order", branched.state.pending_decision.kind)
        self.assertEqual(13, len(branched.state.players["B"].zones["library"]))

        def deferred_ballots(source, *, human_hold=False):
            owner = LoopShortcut()
            public = owner.view(game, "pilot:A")
            key = {"id": public["id"]}
            owner.respond(game, "pilot:A", {**key, "repeat_count": 5})
            owner.respond(game, "pilot:B", {**key, "pass_repeats": 3, "hold_step": "before-mill"}
                          if human_hold else {**key, "pass_repeats": 5})
            with patch("quorune.loop_shortcut._detached_session", side_effect=AssertionError("No library forecast")):
                request = owner.respond(game, "pilot:C", {**key, "pass_repeats": 3,
                                                          "hold_step": "before-drain" if human_hold else "before-mill"},
                                        intervention=LoopIntervention(source, None))
            self.assertNotIn("C", request.wants_hold)
            owner.respond(game, "pilot:D", {**key, "pass_repeats": 5})
            reference = _detached_session(game)
            reference.commands = list(game.commands)
            reference.decisions = list(game.decisions)
            owner.execute_approved(reference, request, {})
            return reference, request

        legal, held = deferred_ballots(stifle.ref)
        self.assertEqual((3, "C", ("C",), "before-mill"), (
            held.completed_repeats, legal.state.priority_player, held.held, held.reached_step,
        ))
        self.assertEqual(mindcrank.object_id, legal.state.stack[-1].source_object_id)
        self.assertTrue(any(offer.get("card") == stifle.ref for offer in _actions(legal, "C")))
        self.replay(legal, load=True)
        invalid, passed = deferred_ballots(response_land.ref)
        self.assertEqual((5, (), None), (passed.completed_repeats, passed.held, passed.reached_step))
        self.assertEqual(5, len(invalid.state.players["B"].zones["library"]))
        human, priority = deferred_ballots(stifle.ref, human_hold=True)
        self.assertEqual((3, "B", ("B",), "before-mill"), (
            priority.completed_repeats, human.state.priority_player, priority.held, priority.reached_step,
        ))

        shortcut = LoopShortcut()
        with patch("quorune.loop_shortcut._detached_session", side_effect=AssertionError("The offer must use public history")):
            offer = shortcut.view(game, "pilot:A")
        self.assertIsNotNone(offer)
        self.assertEqual(("mill", "B", 2, 7), (offer["kind"], offer["target"], offer["mill_count"], offer["max_repeats"]))
        ballot = {"id": offer["id"]}
        with self.assertRaisesRegex(ValueError, "current limit"):
            shortcut.respond(game, "pilot:A", {**ballot, "repeat_count": 8})
        shortcut.respond(game, "pilot:A", {**ballot, "repeat_count": 6})
        shortcut.respond(game, "pilot:B", {**ballot, "pass_repeats": 5, "hold_step": "before-mill"})
        shortcut.respond(game, "pilot:C", {**ballot, "pass_repeats": 6})
        proposal = shortcut.respond(game, "pilot:D", {**ballot, "pass_repeats": 6})
        different = _detached_session(game)
        next_id = different.state.players["B"].zones["library"][-3]
        different.state.cards[next_id] = replace(different.state.cards[next_id], oracle_id=graveyard_ability.oracle_id,
                                                printed_name=graveyard_ability.printed_name, printing=graveyard_ability.printing,
                                                initial_identity=graveyard_ability.initial_identity)
        before = authoritative_state_hash(different.state)
        self.assertFalse(execute_with_compact_mill_record(different, replace(proposal), {}))
        self.assertEqual(before, authoritative_state_hash(different.state))
        changed = _detached_session(game)
        changed.state.cards[later_id] = replace(changed.state.cards[later_id], oracle_id=shuffle_trigger.oracle_id,
                                               printed_name=shuffle_trigger.printed_name, printing=shuffle_trigger.printing,
                                               initial_identity=shuffle_trigger.initial_identity)
        interrupted = replace(proposal)
        LoopShortcut().execute_approved(changed, interrupted, {})
        self.assertEqual(3, interrupted.completed_repeats)
        self.assertEqual("graveyard", changed.state.cards[later_id].zone)
        self.assertEqual("B", changed.state.stack[-1].controller)
        self.assertEqual(later_id, changed.state.stack[-1].source_object_id)
        self.assertEqual(3, changed.commands[0]["payload"]["committed_repeats"])
        native = _detached_session(game)
        LoopShortcut().execute(native, replace(proposal), {})
        start = len(game.commands)
        target = game.state.players["B"]
        expected_playback = {
            "seat": "B", "per_repeat": 2, "starting_library": len(target.zones["library"]),
            "starting_graveyard": len(target.zones["graveyard"]),
            "refs": [game.state.cards[oid].ref for oid in reversed(target.zones["library"][-10:])],
        }

        async def consent_and_playback():
            actor = GameActor(GameService(game))
            try:
                offer = await actor.loop_shortcut("pilot:A")
                ballot = {"id": offer["id"]}
                await actor.loop_shortcut("pilot:A", {**ballot, "repeat_count": 6})
                await actor.loop_shortcut("pilot:B", {**ballot, "pass_repeats": 5, "hold_step": "before-mill"})
                for seat in "CD":
                    await actor.loop_shortcut(f"pilot:{seat}", {**ballot, "pass_repeats": 6})
                finished = await actor.loop_shortcut("pilot:A")
                self.assertEqual((5, ["B"]), (finished["completed_repeats"], finished["held"]))
                self.assertIn("Mill 2 cards", finished["reason"])
                self.assertEqual(expected_playback, (await actor.inspect())["loop_result"]["mill_playback"])
            finally:
                await actor.close()

        asyncio.run(consent_and_playback())
        self.assertEqual(mindcrank.object_id, game.state.stack[-1].source_object_id)
        self.assertEqual((5, 980), (len(game.state.players["B"].zones["library"]), game.state.players["B"].life))
        self.assertEqual("graveyard", game.state.cards[later_id].zone)
        self.assertEqual(native.state.stack, game.state.stack)
        self.assertEqual(native.state.cards, game.state.cards)
        self.assertEqual(native.state.turn_history, game.state.turn_history)
        self.assertTrue({("creature",), ("instant",), ("land",)} <= {
            row.types for row in game.state.turn_history.events if row.kind == "card_arrived_graveyard"
        })
        self.assertEqual(11, game.commands[start]["payload"]["version"])
        self.assertEqual(3, game.commands[start]["payload"]["committed_repeats"])
        self.assertEqual([5, 6, 6], [row["pass_repeats"] for row in game.commands[start]["payload"]["ballots"]])
        schema = json.loads((ROOT / "schemas/game-record-v3-command.schema.json").read_bytes())
        Draft202012Validator(schema).validate(game.commands[start])
        self.replay(game, load=True)

    def test_mill_shortcut_starts_at_optional_choice_after_all_seats_auto_pass(self):
        game = self.session(5019942)
        drain = self.add(game.engine, "Bloodchief Ascension")
        drain.counters["quest"] = 3
        mill = self.add(game.engine, "Mindcrank")
        seed = self.add(game.engine, "Shock", zone="hand")
        for card in (drain, mill, seed):
            self.assert_closed(game, card)
        self.prepare(game, mana={"R": 1})
        game.state.config.auto_pass_empty_priority = True
        self.checkpoint(game)
        self.cast_for(game, "A", seed, ["B"])
        for repeat in range(3):
            if repeat:
                self.assertEqual("semantic.choice", game.state.pending_decision.kind)
                self.assertTrue(game.act("pilot:A", {"action_id": "choose", "choice": "apply"}).ok)
            self.assertEqual("trigger.order", game.state.pending_decision.kind)
            options = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
            self.assertTrue(game.act("pilot:A", {"action_id": "order", "triggers": [row["id"] for row in options]}).ok)

        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        self.assertIsNone(game.state.priority_player)
        self.assertFalse(any(row["kind"] == "priority" and row["action_id"] == "pass" for row in game.decisions))
        declined = LoopShortcut()
        first_offer = declined.view(game, "pilot:A")
        untouched = authoritative_state_hash(game.state)
        declined.respond(game, "pilot:A", {"id": first_offer["id"], "cancel": True})
        self.assertIsNone(declined.view(game, "pilot:A"))
        self.assertEqual(untouched, authoritative_state_hash(game.state))
        shortcut = LoopShortcut()
        offer = shortcut.view(game, "pilot:A")
        self.assertIsNotNone(offer)
        self.assertEqual(["before-mill"], [step["window"] for step in offer["steps"] if "window" in step])
        key = {"id": offer["id"]}
        last_library = len(game.state.players["B"].zones["library"])
        shortcut.respond(game, "pilot:A", {**key, "repeat_count": 4})
        shortcut.respond(game, "pilot:B", {**key, "pass_repeats": 3, "hold_step": "before-mill"})
        shortcut.respond(game, "pilot:C", {**key, "pass_repeats": 4})
        proposal = shortcut.respond(game, "pilot:D", {**key, "pass_repeats": 4})
        native = _detached_session(game)
        LoopShortcut().execute(native, replace(proposal), {})
        start = len(game.commands)
        with patch.object(shortcut, "execute", side_effect=AssertionError("Expected compact choice boundary")):
            shortcut.execute_approved(game, proposal, {})
        self.assertEqual((3, "before-mill", ("B",)), (proposal.completed_repeats, proposal.reached_step, proposal.held))
        self.assertEqual("B", game.state.priority_player)
        self.assertEqual(mill.object_id, game.state.stack[-1].source_object_id)
        self.assertEqual(last_library - 6, len(game.state.players["B"].zones["library"]))
        self.assertEqual(native.state.stack, game.state.stack)
        self.assertEqual(native.state.turn_history, game.state.turn_history)
        self.assertEqual(11, game.commands[start]["payload"]["version"])
        self.assertEqual("semantic.choice", game.commands[start]["payload"]["steps"][0]["kind"])
        self.replay(game, load=True)

    def demonstrated_sacrifice_tokens(self, *, auto_pass=False, auto_mana=False):
        game = self.session(55120)
        source = self.add(game.engine, "Chatterfang, Squirrel General")
        payoff = self.add(game.engine, "Pitiless Plunderer")
        seed = self.add(game.engine, "Chatter of the Squirrel", zone="hand")
        target = self.add(game.engine, "Runeclaw Bear", seat="B")
        observer_model = self.add(game.engine, "Zulaport Cutthroat", zone="outside", ref="sacrifice-loop-observer")
        self.assert_closed(game, observer_model)
        game.state.players["A"].zones["outside"].remove(observer_model.object_id)
        del game.state.cards[observer_model.object_id]
        for card in (source, payoff, seed):
            self.assert_closed(game, card)
        self.prepare(game, mana={"G": 1, "B": 1})
        game.state.config.auto_pass_empty_priority = auto_pass
        self.checkpoint(game)
        self.cast_for(game, "A", seed)
        self.assertIsNone(self.resolve(game))

        for repeat in range(3 if auto_mana else 2):
            squirrel = next(card for card in reversed(tuple(game.state.cards.values()))
                            if card.zone == "battlefield" and card.printed_name == "Squirrel Token")
            ability, = (offer for offer in _actions(game, "A") if offer.get("source") == source.ref)
            group, = ability["target_schema"]["groups"]
            result = game.act("pilot:A", {"action_id": ability["id"], "choices": {
                "x": 1, "cost_cards": [squirrel.ref], "targets": {group["id"]: [target.ref]}, "pay": "auto",
            }})
            self.assertTrue(result.ok, result.summary)
            self.until(game, lambda session: len(session.state.stack) == repeat + 1)
            if auto_mana:
                if repeat < 2:
                    self.assertIsNone(observed_sacrifice_token_cycle(game, "A"))
                continue
            treasure, = (card for card in game.state.cards.values()
                         if card.zone == "battlefield" and card.printed_name == "Treasure Token")
            mana, = (offer for offer in _actions(game, "A") if offer.get("source") == treasure.ref)
            result = game.act("pilot:A", {"action_id": mana["id"], "mana_output": {"B": 1}})
            self.assertTrue(result.ok, result.summary)
            if repeat == 0:
                self.assertIsNone(observed_sacrifice_token_cycle(game, "A"))
        return game, source, payoff, target

    def test_sacrifice_token_witness_rebinds_new_cost_objects_without_resolving_queued_abilities(self):
        game, source, payoff, target = self.demonstrated_sacrifice_tokens()
        witness = observed_sacrifice_token_cycle(game, "A")
        self.assertIsNotNone(witness)
        self.assertEqual((source.ref, target.ref, payoff.ref, "B"), (
            witness.plan.source, witness.plan.target, witness.plan.trigger[0], witness.plan.color,
        ))
        previous_stack = tuple(game.state.stack)
        previous_hash = authoritative_state_hash(game.state)
        consented = frozenset(game.state.active_seats())
        self.assertIsNone(replay_sacrifice_token_repeat(
            game, replace(witness, plan=replace(witness.plan, target="missing-target")), consented=consented,
        ))
        self.assertEqual(previous_hash, authoritative_state_hash(game.state))
        reference = _detached_session(game)
        fresh = replay_sacrifice_token_repeat(reference, witness, consented=consented)
        self.assertIsNotNone(fresh)
        self.assertEqual(witness.replacement, fresh.spent)
        self.assertEqual(previous_stack, tuple(reference.state.stack[:-1]))
        self.assertEqual((target.ref, 1), (reference.state.stack[-1].targets[0], reference.state.stack[-1].x_value))
        self.assertEqual(1, reference.state.players["A"].mana_pool["B"])
        shortcut = LoopShortcut()
        offer = shortcut.view(game, "pilot:A")
        self.assertIsNotNone(offer)
        self.assertEqual("sacrifice_tokens", offer["kind"])
        key = {"id": offer["id"]}
        shortcut.respond(game, "pilot:A", {**key, "repeat_count": 4})
        shortcut.respond(game, "pilot:B", {**key, "pass_repeats": 3, "hold_step": "before-token-creation"})
        shortcut.respond(game, "pilot:C", {**key, "pass_repeats": 4})
        proposal = shortcut.respond(game, "pilot:D", {**key, "pass_repeats": 4})
        stack_size = len(game.state.stack)
        with_observer = _detached_session(game)
        observer = self.add(with_observer.engine, "Zulaport Cutthroat", ref="sacrifice-loop-observer")
        self.assert_closed(with_observer, observer)
        checkpoint = authoritative_state_hash(with_observer.state)
        self.assertFalse(execute_with_compact_sacrifice_record(with_observer, replace(proposal), {}))
        self.assertEqual(checkpoint, authoritative_state_hash(with_observer.state))
        native = _detached_session(game)
        LoopShortcut().execute(native, replace(proposal), {})
        start = len(game.commands)
        with patch.object(shortcut, "execute", side_effect=AssertionError("Expected the compact sacrifice path")):
            shortcut.execute_approved(game, proposal, {})
        self.assertEqual((3, ("B",), "before-token-creation"),
                         (proposal.completed_repeats, proposal.held, proposal.reached_step))
        self.assertEqual("B", game.state.priority_player)
        self.assertEqual(payoff.object_id, game.state.stack[-1].source_object_id)
        self.assertEqual(stack_size + 5, len(game.state.stack))
        self.assertEqual(native.state.stack, game.state.stack)
        self.assertEqual(native.state.cards, game.state.cards)
        self.assertEqual(native.state.turn_history, game.state.turn_history)
        self.assertEqual(12, game.commands[start]["payload"]["version"])
        schema = json.loads((ROOT / "schemas/game-record-v3-command.schema.json").read_bytes())
        Draft202012Validator(schema).validate(game.commands[start])
        self.replay(game, load=True)

    def test_sacrifice_token_shortcut_uses_auto_pass_evidence_and_preserves_a_hold(self):
        game, _, payoff, _ = self.demonstrated_sacrifice_tokens(auto_pass=True)
        self.assertIsNotNone(observed_sacrifice_token_cycle(game, "A"))
        self.assertFalse(any(row["actor"] == "B" and row["action_id"] == "pass" for row in game.decisions))
        opportunities = list(game.state.action_opportunities)
        skipped = next(index for index in range(len(opportunities) - 1, -1, -1)
                       if opportunities[index]["seat"] == "B" and opportunities[index]["outcome"] == "pass_only_auto_pass")
        opportunities[skipped] = {**opportunities[skipped], "meaningful_actions_exist": True}
        with patch.object(game.state, "action_opportunities", opportunities):
            self.assertIsNone(observed_sacrifice_token_cycle(game, "A"))

        shortcut = LoopShortcut()
        offer = shortcut.view(game, "pilot:A")
        self.assertEqual("sacrifice_tokens", offer["kind"])
        ballot = {"id": offer["id"]}
        shortcut.respond(game, "pilot:A", {**ballot, "repeat_count": 4})
        shortcut.respond(game, "pilot:B", {**ballot, "pass_repeats": 3, "hold_step": "before-token-creation"})
        shortcut.respond(game, "pilot:C", {**ballot, "pass_repeats": 4})
        proposal = shortcut.respond(game, "pilot:D", {**ballot, "pass_repeats": 4})
        start = len(game.commands)
        shortcut.execute_approved(game, proposal, {})
        self.assertEqual((3, ("B",), "before-token-creation"),
                         (proposal.completed_repeats, proposal.held, proposal.reached_step))
        self.assertEqual("B", game.state.priority_player)
        self.assertEqual(payoff.object_id, game.state.stack[-1].source_object_id)
        self.assertEqual(12, game.commands[start]["payload"]["version"])
        self.replay(game, load=True)

    def test_sacrifice_token_shortcut_replaces_the_automatically_paid_treasure(self):
        game, _, payoff, target = self.demonstrated_sacrifice_tokens(auto_pass=True, auto_mana=True)
        witness = observed_sacrifice_token_cycle(game, "A")
        self.assertIsNotNone(witness)
        self.assertTrue(witness.plan.auto_mana)
        original_treasure = next(card for card in game.state.cards.values() if card.ref == witness.treasure)
        self.assertEqual("battlefield", original_treasure.zone)
        shortcut = LoopShortcut()
        offer = shortcut.view(game, "pilot:A")
        self.assertEqual("sacrifice_tokens", offer["kind"])
        self.assertIn("Spend the Treasure", offer["steps"][0]["description"])
        ballot = {"id": offer["id"]}
        shortcut.respond(game, "pilot:A", {**ballot, "repeat_count": 4})
        shortcut.respond(game, "pilot:B", {**ballot, "pass_repeats": 3, "hold_step": "before-token-creation"})
        shortcut.respond(game, "pilot:C", {**ballot, "pass_repeats": 4})
        proposal = shortcut.respond(game, "pilot:D", {**ballot, "pass_repeats": 4})
        before = tuple(game.state.stack)
        native = _detached_session(game)
        LoopShortcut().execute(native, replace(proposal), {})
        start = len(game.commands)
        with patch.object(shortcut, "execute", side_effect=AssertionError("Expected compact automatic Treasure payment")):
            shortcut.execute_approved(game, proposal, {})
        self.assertEqual((3, ("B",), "before-token-creation"),
                         (proposal.completed_repeats, proposal.held, proposal.reached_step))
        self.assertEqual("B", game.state.priority_player)
        self.assertEqual(payoff.object_id, game.state.stack[-1].source_object_id)
        self.assertEqual([target.ref], game.state.stack[-2].targets)
        self.assertEqual(before, tuple(game.state.stack[:len(before)]))
        self.assertEqual("outside", game.state.cards[original_treasure.object_id].zone)
        self.assertEqual(0, game.state.players["A"].mana_pool["B"])
        self.assertEqual(native.state.stack, game.state.stack)
        self.assertEqual(native.state.cards, game.state.cards)
        self.assertEqual(native.state.turn_history, game.state.turn_history)
        self.assertEqual(12, game.commands[start]["payload"]["version"])
        self.replay(game, load=True)

    def demonstrated_linked_spell(self, *, auto_pass=False, alternating=False):
        game = self.session(48215261)
        scepter = self.add(game.engine, "Isochron Scepter", zone="hand")
        reversal = self.add(game.engine, "Dramatic Reversal", zone="hand")
        unlinked = self.add(game.engine, "Dramatic Reversal", zone="exile", ref="unlinked-reversal")
        rocks = [self.add(game.engine, name) for name in ("Sol Ring", "Arcane Signet" if alternating else "Mind Stone")]
        observer_model = self.add(game.engine, "Archmage Emeritus", zone="outside", ref="linked-spell-observer")
        self.assert_closed(game, observer_model)
        game.state.players["A"].zones["outside"].remove(observer_model.object_id)
        del game.state.cards[observer_model.object_id]
        for card in (scepter, reversal, *rocks):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 2})
        game.state.config.auto_pass_empty_priority = auto_pass
        if alternating:
            # The alternating two-cast gain cycle relies on the v2 surplus-first
            # generic mana tie-break (v3 spends colorless first, preserving {U}).
            game.state.mana_auto_payment_preference_version = 2
        self.checkpoint(game)

        def act(body):
            result = game.act("pilot:A", body)
            self.assertTrue(result.ok, result.summary)

        self.cast_for(game, "A", scepter)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        act({"action_id": "choose", "cards": [reversal.ref]})
        for repeat in range(4 if alternating else 2):
            for rock in rocks:
                ability, = (row for row in _actions(game, "A") if row.get("source") == rock.ref and row.get("mana_ability"))
                act({"action_id": ability["id"], **({"mana_output": {"U": 1}} if alternating and rock is rocks[-1] else {})})
            ability, = (row for row in _actions(game, "A") if row.get("source") == scepter.ref)
            act({"action_id": ability["id"], "pay": "auto"})
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            act({"action_id": "choose", "choice": "copy"})
            option, = game.packet("pilot:A", full=True)["decision"]["ctx"]["cast_options"]
            act({"action_id": "choose", "choice": "cast", "cast": {"cost_option": option["id"]}})
            self.assertIsNone(self.resolve(game))
            if repeat < (3 if alternating else 1):
                self.assertIsNone(observed_linked_spell_cycle(game, "A"))
        return game, scepter, reversal, unlinked, rocks

    def test_linked_spell_witness_rebinds_fresh_copies_and_keeps_the_original_exiled(self):
        game, scepter, reversal, unlinked, rocks = self.demonstrated_linked_spell()
        plan = observed_linked_spell_cycle(game, "A")
        self.assertIsNotNone(plan)
        self.assertEqual((reversal.object_id, (("C", 1),)), (plan.original, plan.gain))
        before = authoritative_state_hash(game.state)
        consented = frozenset(game.state.active_seats())
        self.assertFalse(replay_linked_spell_repeat(game, replace(plan, original_incarnation="changed-link"), consented=consented))
        self.assertEqual(before, authoritative_state_hash(game.state))
        wrong_object = replace(plan, original=unlinked.object_id, original_incarnation=unlinked.logical_object_id)
        self.assertFalse(replay_linked_spell_repeat(game, wrong_object, consented=consented))
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertFalse(replay_linked_spell_repeat(
            game, replace(plan, gain=(("C", 2),)), consented=consented,
            at_window=lambda *_: self.fail("A changed payment cannot reach the requested hold"),
        ))
        self.assertEqual(before, authoritative_state_hash(game.state))
        reference = _detached_session(game)
        self.assertTrue(replay_linked_spell_repeat(reference, plan, consented=consented))
        self.assertEqual(3, reference.state.players["A"].mana_pool["C"])
        self.assertEqual(("exile", plan.original_incarnation), (reference.state.cards[reversal.object_id].zone,
                                                               reference.state.cards[reversal.object_id].logical_object_id))
        copies = [card for card in reference.state.cards.values() if card.is_card_copy]
        self.assertEqual(3, len(copies))
        self.assertTrue(all(card.zone == "outside" and card.annotations.get("copied_from") == reversal.object_id for card in copies))
        self.assertTrue(all(not reference.state.cards[card.object_id].tapped for card in (scepter, *rocks)))
        shortcut = LoopShortcut()
        offer = shortcut.view(game, "pilot:A")
        self.assertIsNotNone(offer)
        self.assertEqual({"C": 1}, offer["mana_gain"])
        self.assertEqual(["before-copy", "before-copied-spell"], [row["window"] for row in offer["steps"] if "window" in row])
        ability_shortcut = LoopShortcut()
        ability_offer = ability_shortcut.view(game, "pilot:A")
        ability_key = {"id": ability_offer["id"]}
        ability_shortcut.respond(game, "pilot:A", {**ability_key, "repeat_count": 2})
        ability_shortcut.respond(game, "pilot:B", {**ability_key, "pass_repeats": 1, "hold_step": "before-copy"})
        ability_shortcut.respond(game, "pilot:C", {**ability_key, "pass_repeats": 2})
        ability_hold = ability_shortcut.respond(game, "pilot:D", {**ability_key, "pass_repeats": 2})
        pending_ability = _detached_session(game)
        ability_shortcut.execute_approved(pending_ability, ability_hold, {})
        self.assertEqual((1, "before-copy", "B"), (ability_hold.completed_repeats, ability_hold.reached_step,
                                                  pending_ability.state.priority_player))
        self.assertEqual(scepter.object_id, pending_ability.state.stack[-1].source_object_id)
        ballot = {"id": offer["id"]}
        shortcut.respond(game, "pilot:A", {**ballot, "repeat_count": 4})
        shortcut.respond(game, "pilot:B", {**ballot, "pass_repeats": 3, "hold_step": "before-copied-spell"})
        shortcut.respond(game, "pilot:C", {**ballot, "pass_repeats": 4})
        proposal = shortcut.respond(game, "pilot:D", {**ballot, "pass_repeats": 4})
        with_observer = _detached_session(game)
        self.add(with_observer.engine, "Archmage Emeritus", ref="linked-spell-observer")
        checkpoint = authoritative_state_hash(with_observer.state)
        self.assertFalse(execute_with_compact_linked_spell_record(with_observer, replace(proposal), {}))
        self.assertEqual(checkpoint, authoritative_state_hash(with_observer.state))
        native = _detached_session(game)
        LoopShortcut().execute(native, replace(proposal), {})
        start = len(game.commands)
        with patch.object(shortcut, "execute", side_effect=AssertionError("Expected compact linked spell replay")):
            shortcut.execute_approved(game, proposal, {})
        self.assertEqual((3, "before-copied-spell", ("B",)), (proposal.completed_repeats, proposal.reached_step, proposal.held))
        self.assertEqual("B", game.state.priority_player)
        self.assertTrue(game.state.cards[game.state.stack[-1].card_object_id].is_card_copy)
        self.assertEqual("exile", game.state.cards[reversal.object_id].zone)
        self.assertEqual(native.state.stack, game.state.stack)
        self.assertEqual(native.state.cards, game.state.cards)
        self.assertEqual(native.state.turn_history, game.state.turn_history)
        self.assertEqual(native.state.spell_resolution_name_ledger, game.state.spell_resolution_name_ledger)
        self.assertEqual(13, game.commands[start]["payload"]["version"])
        schema = json.loads((ROOT / "schemas/game-record-v3-command.schema.json").read_bytes())
        Draft202012Validator(schema).validate(game.commands[start])
        self.replay(game, load=True)

    def test_linked_spell_shortcut_uses_auto_pass_evidence_and_preserves_a_spell_hold(self):
        game, _, reversal, _, _ = self.demonstrated_linked_spell(auto_pass=True)
        self.assertIsNotNone(observed_linked_spell_cycle(game, "A"))
        self.assertFalse(any(row["actor"] == "B" and row["action_id"] == "pass" for row in game.decisions))
        opportunities = list(game.state.action_opportunities)
        skipped = next(index for index in range(len(opportunities) - 1, -1, -1)
                       if opportunities[index]["seat"] == "B" and opportunities[index]["outcome"] == "pass_only_auto_pass")
        opportunities[skipped] = {**opportunities[skipped], "meaningful_actions_exist": True}
        with patch.object(game.state, "action_opportunities", opportunities):
            self.assertIsNone(observed_linked_spell_cycle(game, "A"))

        shortcut = LoopShortcut()
        offer = shortcut.view(game, "pilot:A")
        self.assertEqual({"C": 1}, offer["mana_gain"])
        key = {"id": offer["id"]}
        shortcut.respond(game, "pilot:A", {**key, "repeat_count": 4})
        shortcut.respond(game, "pilot:B", {**key, "pass_repeats": 3, "hold_step": "before-copied-spell"})
        shortcut.respond(game, "pilot:C", {**key, "pass_repeats": 4})
        proposal = shortcut.respond(game, "pilot:D", {**key, "pass_repeats": 4})
        start = len(game.commands)
        shortcut.execute_approved(game, proposal, {})
        self.assertEqual((3, "before-copied-spell", ("B",)), (proposal.completed_repeats, proposal.reached_step, proposal.held))
        self.assertEqual("B", game.state.priority_player)
        self.assertEqual(reversal.object_id, game.state.cards[game.state.stack[-1].card_object_id].annotations["copied_from"])
        self.assertEqual(13, game.commands[start]["payload"]["version"])
        self.replay(game, load=True)

    def test_linked_spell_compacts_an_alternating_two_cast_mana_cycle(self):
        game, _, reversal, _, _ = self.demonstrated_linked_spell(auto_pass=True, alternating=True)
        plan = observed_linked_spell_cycle(game, "A")
        self.assertEqual((("C", 1),), plan.gain)
        self.assertEqual((("U", 1),), plan.next_gain)
        shortcut = LoopShortcut()
        offer = shortcut.view(game, "pilot:A")
        self.assertEqual({"U": 1, "C": 1}, offer["mana_gain"])
        self.assertEqual(["before-copy", "before-copied-spell", "before-copy-2", "before-copied-spell-2"],
                         [row["window"] for row in offer["steps"] if "window" in row])
        ballot = {"id": offer["id"]}
        shortcut.respond(game, "pilot:A", {**ballot, "repeat_count": 4})
        shortcut.respond(game, "pilot:B", {**ballot, "pass_repeats": 3, "hold_step": "before-copied-spell-2"})
        shortcut.respond(game, "pilot:C", {**ballot, "pass_repeats": 4})
        proposal = shortcut.respond(game, "pilot:D", {**ballot, "pass_repeats": 4})
        native = _detached_session(game)
        LoopShortcut().execute(native, replace(proposal), {})
        start = len(game.commands)
        with patch.object(shortcut, "execute", side_effect=AssertionError("Expected compact two-cast cycle")):
            shortcut.execute_approved(game, proposal, {})
        self.assertEqual((3, "before-copied-spell-2", ("B",)), (proposal.completed_repeats, proposal.reached_step, proposal.held))
        self.assertEqual(native.state.cards, game.state.cards)
        self.assertEqual(native.state.turn_history, game.state.turn_history)
        self.assertEqual(native.state.spell_resolution_name_ledger, game.state.spell_resolution_name_ledger)
        self.assertEqual(native.state.stack, game.state.stack)
        self.assertEqual("exile", game.state.cards[reversal.object_id].zone)
        self.assertEqual((6, 6), tuple(game.state.players["A"].mana_pool[color] for color in "UC"))
        self.assertEqual([["U", 1]], game.commands[start]["payload"]["plan"]["next_gain"])
        self.replay(game, load=True)

    def test_ajani_ultimate_keeps_one_multitype_permanent_without_touching_lands(self):
        game = self.session(237444)
        ajani = self.add(game.engine, "Ajani, Nacatl Pariah // Ajani, Nacatl Avenger")
        ajani.active_face = "Ajani, Nacatl Avenger"
        ajani.counters["loyalty"] = 5
        kept = self.add(game.engine, "Ornithopter", seat="B")
        sacrificed = self.add(game.engine, "Grizzly Bears", seat="B")
        land = self.add(game.engine, "Forest", seat="B")
        self.prepare(game)
        self.checkpoint(game)

        loyalty, = (row for row in _actions(game, "A") if row.get("source") == ajani.ref
                    and (row.get("cost_summary") or {}).get("loyalty") == -4)
        result = game.act("pilot:A", {"action_id": loyalty["id"]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(("pilot:B",), tuple(game.pending_principals()))
        result = game.act("pilot:B", {"action_id": "choose", "choice": "artifact"})
        self.assertTrue(result.ok, result.summary)
        for _ in range(2):
            result = game.act("pilot:B", {"action_id": "choose", "cards": [kept.ref]})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual("battlefield", game.state.cards[kept.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[sacrificed.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[land.object_id].zone)
        self.replay(game, load=True)
