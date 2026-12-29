"""Role definition children remain attached to the selected self-entry mode."""

import unittest

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import bound_native_database_setup
from quorune.compiler.role_token_nodes import role_creation_parts
from quorune.record import authoritative_state_hash


class RoleCreationGrammarTests(unittest.TestCase):
    def test_optional_other_target_preserves_source_exclusion_and_bounds(self):
        for text, expected_relation in (
            ("Create a Sorcerer Role token attached to up to one other target creature you control.", "you"),
            ("create a Sorcerer Role token attached to up to one other target creature you control.", "you"),
            ("Create a Wicked Role token attached to Up to one other target creature an opponent controls.", "opponent"),
            ("Create a Cursed Role token attached to up to one other target creature.", "any"),
        ):
            with self.subTest(text=text):
                parsed = role_creation_parts(text)
                self.assertIsNotNone(parsed)
                role, target_ref, schema = parsed
                self.assertIn(role, {"Sorcerer", "Wicked", "Cursed"})
                self.assertEqual("$target.0", target_ref)
                self.assertEqual(0, schema["min"])
                self.assertEqual(1, schema["max"])
                self.assertNotIn("count", schema)
                self.assertTrue(schema["source_exclusion"])
                if expected_relation == "any":
                    self.assertNotIn("controller_relation", schema)
                else:
                    self.assertEqual(expected_relation, schema["controller_relation"])

    def test_bare_other_target_without_up_to_one_is_rejected(self):
        self.assertIsNone(
            role_creation_parts("Create a Sorcerer Role token attached to other target creature you control.")
        )
        self.assertIsNone(
            role_creation_parts("Create a Sorcerer Role token attached to other target creature.")
        )


class EntryRoleChoiceModesTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = bound_native_database_setup(
        filename="entry-role-choice-modes.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "entry-role-choice-mode-cards.json",
        ),
        deck_name="Role choice on entry",
    )

    def test_charming_scoundrel_chooses_modes_and_targets_before_resolving(self):
        for index, mode in enumerate(("mode_1", "mode_2", "mode_3")):
            with self.subTest(mode=mode):
                game = self.session(60367750 + index)
                source = self.add(game.engine, "Charming Scoundrel", zone="hand")
                own = self.add(game.engine, "Grizzly Bears", ref="own-role-bear")
                foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="other-role-bear")
                discard = self.add(game.engine, "Generic Bound Plains", zone="hand", ref="discard-first")
                destroy = self.add(game.engine, "Murder", seat="B", zone="hand")
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 1, "R": 1})
                game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
                self.checkpoint(game)
                self.cast_for(game, "A", source)
                self.until(game, lambda session: session.state.pending_decision is not None
                           and session.state.pending_decision.kind == "semantic.target")
                decision = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
                self.assertEqual(["mode_1", "mode_2", "mode_3"], decision["legal_modes"])
                targets = [own.ref] if mode == "mode_3" else []
                command = {"action_id": "choose", "modes": [mode], "targets": targets}
                wrong_targets = [foreign.ref] if mode == "mode_3" else [own.ref]
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {**command, "targets": wrong_targets}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                chosen = game.act("pilot:A", command)
                self.assertTrue(chosen.ok, chosen.summary)
                trigger = game.state.stack[-1]
                self.assertEqual(([mode], targets), (trigger.modes, trigger.targets))
                self.assertFalse(any(card.is_token for card in game.state.cards.values()))
                if mode == "mode_1":
                    top = game.state.players["A"].zones["library"][-1]
                    self.assertEqual("choice.apnap", self.resolve(game).kind)
                    self.assertEqual("library", game.state.cards[top].zone)
                    self.assertEqual("hand", game.state.cards[discard.object_id].zone)
                    game = self.replay(game, load=True)
                    result = game.act("pilot:A", {"action_id": "choose", "cards": [discard.ref]})
                    self.assertTrue(result.ok, result.summary)
                    self.settle(game)
                    self.assertEqual("graveyard", game.state.cards[discard.object_id].zone)
                    self.assertEqual("hand", game.state.cards[top].zone)
                elif mode == "mode_2":
                    self.resolve_top(game)
                    token, = (card for card in game.state.cards.values() if card.is_token)
                    self.assertEqual(("Treasure Token", "A"), (token.printed_name, token.controller))
                else:
                    self.resolve_top(game)
                    role, = (card for card in game.state.cards.values() if card.is_token)
                    self.assertEqual(own.object_id, role.attached_to)
                    self.assertEqual((3, 3), tuple(
                        game.engine._numeric_stat(own.object_id, field) for field in ("power", "toughness")
                    ))
                    before_life = {seat: player.life for seat, player in game.state.players.items()}
                    self.cast_for(game, "B", destroy, [own.ref])
                    self.settle(game)
                    self.assertEqual({seat: life - (seat != "A") for seat, life in before_life.items()},
                                     {seat: player.life for seat, player in game.state.players.items()})
                self.replay(game, load=True)
