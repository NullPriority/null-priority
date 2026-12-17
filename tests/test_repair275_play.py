import unittest

from quorune.abilities import parse_activated_abilities
from quorune.compiler.activated_mana_nodes import activated_oracle_node
from quorune.rules.action_catalog import _land_candidates
from quorune.rules.land_play_permissions import (
    LAND_PLAY_ACCOUNTING_STAT, LAND_PLAY_ACCOUNTING_VERSION, current_land_play_options,
)
from tests import test_hideaway_linked_play as linked
from tests import test_static_action_permissions as permissions


class PlayTests(unittest.TestCase):
    def test_reminder(self):
        for suffix in ("", ' (It is an artifact with "{T}, Sacrifice this token: Add one mana of any color.")'):
            abilities = parse_activated_abilities(
                card_name="Example", oracle_text="Create a Treasure token." + suffix, keywords=("Treasure",),
            )
            self.assertEqual((), abilities)
        self.assertIsNone(activated_oracle_node(
            node_id="a", line="({T}, Sacrifice this token: Add one mana of any color.)",
            parse_line="{T}, Sacrifice this token: Add one mana of any color.",
            span=None, card_name="Example", type_line="Artifact", keywords=(),
            trusted_mechanics=frozenset(), capability_registry=None, capability_profile="commander_review",
            residuals=[], effect_template=self.fail,
        ))

    def test_repair275_play_PlayTests_quota(self):
        cls = linked.HideawayLinkedPlayTests
        cls.setUpClass()
        self.addCleanup(cls.tearDownClass)
        fixture = cls()
        for played in (0, 1, 2):
            with self.subTest(played=played):
                game, bridge, card, _ = fixture.setup(7027520, selected_name="Island")
                game = fixture.enter_and_choose(game, bridge, card)
                fixture.turn(game, "A")
                player = game.state.players["A"]
                if played:
                    player.stats[LAND_PLAY_ACCOUNTING_STAT] = {
                        "version": LAND_PLAY_ACCOUNTING_VERSION, "base_allowance": 1, "played": played,
                    }
                    player.land_plays_remaining = max(0, 1 - played)
                self.assertEqual(bool(current_land_play_options(game.engine, "A")), played == 0)
                if played:
                    self.assertEqual([], _land_candidates(game.engine, "A"))
                fixture.activate(game, bridge)
                if not played:
                    fixture.play_link(game, card, kind="land")
                    continue
                self.assertIsNone(fixture.resolve(game))
                self.assertFalse(game.state.stack)
                self.assertTrue(game.state.cards[card.object_id].face_down)
                self.assertEqual(played, player.stats[LAND_PLAY_ACCOUNTING_STAT]["played"])

    def test_visibility(self):
        cls = permissions.PublicLibraryActionPermissionRuntimeTests
        cls.setUpClass()
        self.addCleanup(cls.tearDownClass)
        fixture = cls()
        session = fixture.session(116313005)
        engine = session.engine
        source = fixture.add_card(session, seat="C", name="Generic Library Reveal Permission",
                                  ref="C-public", zone="battlefield")
        for i in range(2):
            fixture.add_card(session, seat="A", name="Generic Library-Top Land",
                             ref=f"A-top-{i}", zone="library")
        fixture.prepare_main(session, "A")
        before = current_land_play_options(engine, "A")
        for action in ("initial", "draw", "shuffle"):
            if action == "draw":
                engine._begin_draw_sequence("A", 1, reason="public draw", private=True)
            elif action == "shuffle":
                engine.shuffle_library("A")
            top = session.state.players["A"].zones["library"][-1]
            for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
                shown = session.packet(viewer, full=True)["state"]["players"]["A"]["known_top"]
                self.assertEqual([session.state.cards[top].ref], [row["id"] for row in shown])
            self.assertFalse(any(c.object_id == top for c, _ in _land_candidates(engine, "A")))
            self.assertEqual(before, current_land_play_options(engine, "A"))
            self.assertFalse(session.state.stack)
        engine.move_card(source.object_id, "graveyard", log=False)
        self.assertNotIn("known_top", session.packet("spectator", full=True)["state"]["players"]["A"])
