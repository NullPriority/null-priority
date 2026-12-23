import scenario_protocol_fixture as scenario
import json
import unittest

import test_repair282_facedown as paid
import test_morph_rules as fixtures
import test_bound_effect_programs as bound
from quorune.projection import StateProjector


class PublicMasks(unittest.TestCase):
    setUpClass = classmethod(paid.PaidFaceTests.setUpClass.__func__)
    replay = bound.BoundEffectProgramRuntimeTests.replay

    def cast(self, method, name):
        f = self.fixture
        game = f.session(290708, players=4)
        card = f.add_card(game, name=name, ref="MASK")
        game.state.players["B"].mana_pool.update(C=7, G=2, R=1, W=1)
        f.prepare_priority(game)
        game.initial_checkpoint = fixtures.checkpoint_envelope(game.state)
        game.commands.clear()
        game.decisions.clear()
        command = {"action_id": "cast-" + method + ":" + card.ref}
        result = scenario.accepted_action(self, game.act, "pilot:B", command)
        return game, card

    def test_cast_entry_and_payment(self):
        for method, name in (("disguise", "Riftburst Hellion"), ("morph", "Lumithread Field")):
            game, card = self.cast(method, name)
            expected = dict(name="", mana_cost="", mana_value=0, text="", supertypes=[],
                            card_types=["Creature"], subtypes=[], colors=[], power=2, toughness=2,
                            abilities=["Ward {2}"] if method == "disguise" else [])
            for zone, order in (("stack", "fd_cast_order"), ("battlefield", "fd_entry_order")):
                self.assertEqual(zone, card.zone)
                view = StateProjector(self.db, game.state)
                for seat in "ACDB":
                    principal = "pilot:" + seat
                    row = (view._stack_snapshot(principal)[0] if zone == "stack"
                           else view._obj(card, principal))
                    self.assertEqual(expected, row["fd_base"])
                    self.assertEqual(method, row["fd_method"])
                    self.assertEqual(card.zone_timestamp, row[order])
                    if seat != "B":
                        self.assertNotIn(name, json.dumps(row))
                        self.assertNotIn("cid", row)
                    row["fd_base"]["abilities"].append("forged")
                if zone == "stack":
                    self.fixture.resolve_spell_with_passes(game, card)
            from quorune.turn_priority_owner import inspection_telemetry_scope
            with inspection_telemetry_scope(game.state):
                offer = next(o for o in game.engine._priority_action_hints("B")["actions"]
                             if o["id"].startswith("turn-face-up:" + card.ref))
            command = {"action_id": offer["id"], "pay": "auto"}
            before = fixtures.authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:B", dict(command, x=4)).ok)
            self.assertEqual(before, fixtures.authoritative_state_hash(game.state))
            result = scenario.accepted_action(self, game.act, "pilot:B", command)
            loaded = self.replay(game, load=True)
            row = StateProjector(self.db, loaded.state)._obj(loaded.state.cards[card.object_id], "pilot:D")
            self.assertNotIn("fd_base", row)
            self.assertEqual(name, row["n"])

    def test_repair290_morph_PublicMasks_concession(self):
        game, card = self.cast("disguise", "Riftburst Hellion")
        self.fixture.resolve_spell_with_passes(game, card)
        for seat in ("C", "B"):
            principal = "pilot:" + seat
            self.fixture.pass_until(game, lambda: principal in game.pending_principals())
            result = game.act(principal, {"action_id": "concede", "choices": {"confirm_concede": True}})
            self.assertTrue(result.ok, result.summary)
            game = self.replay(game, load=True)
            self.assertFalse(game.state.game_over)
            reveals = [event.details["card"] for event in game.state.events
                       if event.code == "card.reveal" and event.details.get("object") == card.ref
                       and event.details.get("reason") == "face_down_owner_left"]
            self.assertEqual([] if seat == "C" else [card.printed_name], reveals)

    def test_double_face_entry(self):
        import test_repair287_face as faces
        from quorune.zone_transitions import ZoneTransitionOwner

        fixture = faces.Hidden()
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        game = fixture.session(290712)
        for index, name in enumerate(faces.previous.FaceTests.layouts):
            card = fixture.add(game.engine, name, seat="A", zone="library", ref=f"DF{index}")
            ZoneTransitionOwner(game.engine).move_card(
                card.object_id, "battlefield", reason="hidden entry", controller="A",
                putting_player="A", manifest_entry=index == 0, cloak_entry=index == 1)
        fixture.checkpoint(game)
        loaded = fixture.replay(game, load=True)
        view = StateProjector(fixture.db, loaded.state)
        for index, name in enumerate(faces.previous.FaceTests.layouts):
            card = next(c for c in loaded.state.cards.values() if c.ref == f"DF{index}")
            row = view._obj(card, "pilot:D")
            self.assertEqual(["Creature"], row["fd_base"]["card_types"])
            self.assertEqual(["Ward {2}"] if index else [], row["fd_base"]["abilities"])
            for side in name.split(" // "):
                self.assertNotIn(side, json.dumps(row))
