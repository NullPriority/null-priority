"""Target choices and special actions at the four-seat command boundary."""

import json
import unittest

import test_activated_companion as companion
import test_announced_damage as damage
import test_attached_destruction_sets as attachments
import test_conditional_modal_target_color as modal
import test_optional_stack_target_changes as changes
import test_room_restricted_mana as rooms
import test_typed_grant_carriers as grants
from quorune.announced_damage import ANNOUNCED_DAMAGE_CONTEXT
from quorune.record import authoritative_state_hash
from quorune.rules.activated_companion import ROLE_FIELD
from quorune.shared_type_doors import SharedTypeDoors


class CommandBoundaries(unittest.TestCase):
    def fixture(self, case):
        class Isolated(case):
            pass

        Isolated.setUpClass()
        self.addCleanup(Isolated.tearDownClass)
        return Isolated()

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state), len(game.commands)
        result = game.act("pilot:" + seat, command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))

    def test_final_pair_swap_keeps_asymmetric_shares(self):
        f = self.fixture(damage.AnnouncedDamageTests)
        game = f.session(2641701)
        arc = f.add(game.engine, "Arc Lightning", zone="hand")
        copy = f.add(game.engine, "Reverberate", seat="B", zone="hand")
        game.state.players["B"].mana_pool["R"] = 2
        f.prepare(game, mana={"R": 1, "C": 2})
        f.checkpoint(game)
        cast = game.act("pilot:A", {
            "action_id": f.action(game, arc)["id"], "targets": ["B", "D"],
            "damage_allocation": {"B": 1, "D": 2}, "pay": "auto",
        })
        self.assertTrue(cast.ok, cast.summary)
        f.cast(game, "B", copy, [game.state.stack[-1].ref])
        self.assertEqual("semantic.choice", f.resolve(game).kind)
        for pair in (["D", {"retain": 1}], ["B", "B"], ["D"]):
            self.reject(game, "B", {"action_id": "choose", "targets": pair})
        game = f.replay(game, load=True)
        result = game.act("pilot:B", {"action_id": "choose", "targets": ["D", "B"]})
        self.assertTrue(result.ok, result.summary)
        original, copied = game.state.stack
        self.assertEqual(["B", "D"], original.targets)
        self.assertEqual(["D", "B"], copied.targets)
        self.assertEqual([1, 2], list(copied.context[ANNOUNCED_DAMAGE_CONTEXT]["shares"]))
        self.assertIsNone(f.resolve(game))
        self.assertEqual([40, 37, 40, 37], [game.state.players[p].life for p in "ABCD"])
        f.replay(game, load=True)

    def test_copy_cannot_switch_from_spell_to_permanent_mode(self):
        f = self.fixture(modal.ConditionalModalTargetColorTests)
        game = f.session(2641702)
        blast = f.add(game.engine, "Pyroblast", zone="hand")
        bolt = f.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        copy = f.add(game.engine, "Twincast", seat="C", zone="hand")
        bear = f.add(game.engine, "Grizzly Bears", seat="D")
        f._ready(game, blast, bolt, copy)
        f.cast(game, "B", bolt, ["D"])
        target = f._target_spell(game, bolt)
        original = f._cast_mode(game, "A", blast, "mode_1", target)
        f.cast(game, "C", copy, [original])
        self.assertEqual("semantic.choice", f.resolve(game).kind)
        for extra in ({}, {"modes": ["mode_2"]}):
            self.reject(game, "C", {"action_id": "choose", "targets": [bear.ref], **extra})
        result = game.act("pilot:C", {"action_id": "choose", "targets": [target]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(["mode_1"], game.state.stack[-1].modes)
        self.assertIsNone(f.resolve(game))
        self.assertEqual(37, game.state.players["D"].life)
        f.replay(game, load=True)

    def test_equipment_is_affected_without_becoming_a_target(self):
        f = self.fixture(attachments.AttachmentDestructionGameplayTests)
        game = f.start(2641703)
        strip = f.add(game.engine, "Strip Bare", zone="hand")
        f.closed(game, strip)
        body = f.add(game.engine, "Grizzly Bears", seat="B")
        gear = f.add(game.engine, "Short Sword", seat="C")
        f.attach(game, gear, body)
        f.ready(game)
        for targets in ([gear.ref], [body.ref, gear.ref]):
            self.reject(game, "A", {"action_id": "cast:" + strip.ref, "targets": targets, "pay": "auto"})
        f.cast(game, strip, [body.ref])
        self.assertEqual([body.ref], game.state.stack[-1].targets)
        self.assertIsNone(f.resolve(game))
        self.assertEqual("graveyard", game.state.cards[gear.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[body.object_id].zone)
        f.replay(game, load=True)

    def test_first_land_uses_priority_and_second_stays_in_hand(self):
        f = self.fixture(changes.OptionalStackTargetChangeTests)
        game = f.session(2641704)
        first = f.add(game.engine, "Island", zone="hand")
        other = f.add(game.engine, "Forest", zone="hand")
        f.prepare(game)
        f.checkpoint(game)
        command = {"action_id": "play-land:" + first.ref}
        self.reject(game, "B", command)
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("battlefield", game.state.cards[first.object_id].zone)
        self.assertEqual([], game.state.stack)
        self.assertEqual("A", game.state.priority_player)
        self.reject(game, "A", {"action_id": "play-land:" + other.ref})
        self.assertEqual("hand", game.state.cards[other.object_id].zone)
        f.replay(game, load=True)

    def test_two_mana_cannot_import_companion(self):
        f = self.fixture(companion.ActivatedCompanionTests)
        game = f.game(2641705)
        role = game.state.players["A"].stats[ROLE_FIELD]
        card = game.state.cards[role["object_id"]]
        f.prepare(game, mana={"C": 2})
        f.checkpoint(game)
        f.priority(game, "A")
        self.reject(game, "A", {"action_id": "companion_to_hand:" + card.ref, "pay": "auto"})
        self.assertEqual(2, game.state.players["A"].mana_pool["C"])
        self.assertFalse(game.state.players["A"].stats[ROLE_FIELD]["used"])
        self.assertEqual("outside", game.state.cards[card.object_id].zone)

    def test_foretell_over_pending_spell_is_private_and_stackless(self):
        f = self.fixture(grants.ControlledFirebendingGrantTests)
        game = f.session(2641706)
        comet = f.add(game.engine, f.name, zone="hand")
        bounce = f.add(game.engine, "Unsummon", zone="hand")
        bear = f.add(game.engine, "Grizzly Bears", seat="B")
        f.assert_closed(game, comet)
        f.prepare(game, mana={"C": 2, "U": 1})
        f.checkpoint(game)
        f.cast(game, "A", bounce, [bear.ref])
        f.priority(game, "A")
        parent, = game.state.stack
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [a for a in actions if a.get("action") == "stage_cast_lifecycle" and a.get("card") == comet.ref]
        command = {"action_id": offer["id"], "pay": "auto"}
        self.reject(game, "B", command)
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        game = f.replay(game, load=True)
        self.assertEqual([parent.ref], [entry.ref for entry in game.state.stack])
        self.assertEqual("A", game.state.priority_player)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))
        staged = game.state.cards[comet.object_id]
        self.assertEqual(("exile", True, ["A"]), (staged.zone, staged.face_down, staged.known_to))
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(f.name, json.dumps(game.packet(viewer, full=True)))
        self.assertIn(f.name, json.dumps(game.packet("pilot:A", full=True)))
        self.assertIsNone(f.resolve(game))
        self.assertEqual("hand", game.state.cards[bear.object_id].zone)
        f.replay(game, load=True)

    def test_open_door_cannot_be_rebought_with_spare_red(self):
        f = self.fixture(rooms.RoomRestrictedManaTests)
        game = f.session(2641707)
        room = f.add(game.engine, f.room, ref="repeat-room")
        room.shared_type_doors = SharedTypeDoors(("Kiln Alcove", "Rook Loft"), ("Kiln Alcove",))
        f.assert_closed(game, room)
        f.prepare(game, mana={"R": 2})
        f.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [a for a in actions if a.get("card") == room.ref and a.get("door") == "Rook Loft"]
        command = {"action_id": offer["id"], "pay": "auto"}
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        f.resolve_room_abilities(game, "pilot:A")
        f.priority(game, "A")
        self.assertEqual([], game.state.stack)
        self.assertIn("Rook Loft", game.state.cards[room.object_id].shared_type_doors.unlocked)
        self.assertEqual(1, game.state.players["A"].mana_pool["R"])
        self.reject(game, "A", command)
        self.assertEqual(1, len(f.new_tokens(game)))
        f.replay(game, load=True)

    def test_split_second_blocks_direct_suspend_commit_with_flash(self):
        import test_conditional_flash as flash
        from quorune.errors import GameRuleError
        from quorune.suspend import commit_suspend

        f = self.fixture(flash.OwnedOffBattlefieldFlashTests)
        game, _ = f.scene(2641708)
        baloth = f.add(game.engine, "Durkwood Baloth", zone="hand")
        grip = f.add(game.engine, "Krosan Grip", seat="B", zone="hand")
        ring = f.add(game.engine, "Sol Ring")
        f.add(game.engine, "Forest")
        f.prepare(game, active="B", actor="B", mana={"C": 2, "G": 1})
        f.checkpoint(game)
        f.cast_for(game, "B", grip, [ring.ref])
        f.priority(game, "A")
        self.assertTrue(f.keyword(game, baloth))
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(GameRuleError, "cannot currently be suspended"):
            commit_suspend(game.engine, seat="A", response={"card": baloth.ref, "pay": "auto"})
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual("hand", game.state.cards[baloth.object_id].zone)
        f.resolve_top(game)
        offer = f.offer_for(game, "A", baloth, "suspend")
        result = game.act("pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual([], game.state.stack)
        self.assertEqual(5, game.state.cards[baloth.object_id].counters["time"])
        f.replay(game, load=True)
