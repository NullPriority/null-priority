"""Pending attackers remain actor-scoped previews until an issued destination is accepted."""

from copy import deepcopy
import json
import unittest

import test_attacking_token_results as tokens
import test_equipped_myriad as myriad
from quorune import GameService
from quorune.record import authoritative_state_hash
from quorune.carddb import token_art_key
from quorune.match_artwork_subject import public_token_art_keys


class AttackerPreviewTests(unittest.TestCase):
    def test_attacking_alone_does_not_turn_the_preview_sideways(self):
        from quorune.match_artwork_subject import _attacker_face

        row = {"name": "Cat Token", "characteristics": {"type_line": "Token Creature — Cat"},
               "_attacking_group": "any", "tapped": False}
        self.assertNotIn("tap", _attacker_face(row, {}, {}))
        self.assertEqual(1, _attacker_face({**row, "tapped": True}, {}, {})["tap"])

    def test_sparse_slots_and_replacement_expansion_keep_the_issued_order(self):
        from quorune.match_artwork_subject import _pending_rows

        keys = ["attacking:1", "attacking:2", "attacking:3"]
        effect = {"op": "choose_fixed_attacking_token_destinations", "_token_ids": keys,
                  "_preview_specs": [
                      {"_attacking_group": "any", "attacking": "B", "name": "Fixed"},
                      {"_attacking_group": "any", "quantity": 2, "name": "First"},
                      {"name": "Unrelated"},
                      {"_attacking_group": "any", "name": "Second"},
                  ]}
        self.assertEqual(["First", "First", "Second"], [r["name"] for r in _pending_rows(effect, keys).values()])
        self.assertFalse(_pending_rows(effect, list(reversed(keys))))
        effect["_preview_specs"][1]["quantity"] = 10**9
        self.assertFalse(_pending_rows(effect, keys))

    def test_populate_requires_matching_live_incarnation_and_uses_base_stats(self):
        from types import SimpleNamespace
        from quorune.match_artwork_subject import _attacker_face

        card = SimpleNamespace(ref="T1", logical_object_id="current", is_token=True, printed_name="Cat Token",
                               oracle_id="custom-token:cat", annotations={"token_characteristics": {
                                   "power": "1", "toughness": "1"}})
        effect = {"token_entry_version": 7, "populate_identity": "current", "copy_of": "T1"}
        self.assertEqual(_attacker_face({"copy_of": "T1"}, {"T1": card}, effect),
                         {"n": "Cat Token", "copy_of": "T1", "cid": "custom-t", "tok": 1, "p": 1, "q": 1})
        card.logical_object_id = "new"
        self.assertIsNone(_attacker_face({"copy_of": "T1"}, {"T1": card}, effect))

    def scene(self, kind):
        kind.setUpClass()
        self.addCleanup(kind.tearDownClass)
        return kind()

    def check_offer(self, game, expected):
        before = authoritative_state_hash(game.state)
        saved = deepcopy(game.state.pending_decision)
        service = GameService(game)
        packet = service.observe("pilot:A", full=True)
        decision = packet["decision"]
        field, = decision["legal_actions"][0]["form"]["fields"]
        self.assertEqual("object_map", field["control"])
        self.assertEqual(set(expected), set(field["keys"]))
        self.assertEqual(expected, decision["ctx"]["attacker_previews"])
        # A local edit cannot alter the sealed offer or the next projection.
        decision["ctx"]["attacker_previews"][field["keys"][0]]["n"] = "local edit"
        again = service.observe("pilot:A", full=True, cursor_key="fresh-connection")
        self.assertEqual(expected, again["decision"]["ctx"]["attacker_previews"])
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            view = service.observe(principal, full=True)
            self.assertIsNone(view["decision"])
            self.assertNotIn("attacker_previews", json.dumps(view))
            for slot in expected:
                self.assertNotIn(slot, json.dumps(view))
        self.assertFalse(any(card.get("tok") for card in again["state"]["players"]["A"]["bf"]))
        self.assertEqual(saved, game.state.pending_decision)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_warleader_previews_two_independent_cats(self):
        fixture = self.scene(tokens.AttackingTokenResultNativeTests)
        game = fixture.session(508400399)
        source = fixture.add(game.engine, "Leonin Warleader", zone="hand", ref="A91")
        fixture.add(game.engine, "Fervor", ref="A92")
        fixture.assert_closed(game, source)
        fixture.prepare(game, mana={"C": 2, "W": 2})
        fixture.checkpoint(game)
        fixture.cast_for(game, "A", source)
        fixture.resolve(game)
        fixture.attack(game, [(source, "D")])
        fixture.resolve(game)
        art = token_art_key("Token Creature — Cat", 1, 1, ["W"], ["Lifelink"])
        self.assertRegex(art, "^[0-9a-f]{24}$")
        expected = {slot: {"n": "Cat Token", "p": 1, "q": 1, "tok": 1, "tap": 1, "art_key": art}
                    for slot in ("attacking:0", "attacking:1")}
        self.check_offer(game, expected)
        restored = fixture.replay(game, load=True)
        self.check_offer(restored, expected)
        fixture.choose_destinations(restored, ["B", "C"])
        self.assertEqual([art, art], list(public_token_art_keys(restored).values()))
        self.assertNotIn("attacker_previews", json.dumps(restored.packet("pilot:A", full=True)))

    def test_myriad_copy_preview_uses_only_public_source_and_copiable_stats(self):
        fixture = self.scene(myriad.EquippedMyriadTests)
        game = fixture.session(70211622)
        blade = fixture.add(game.engine, "Blade of Selves", zone="hand", ref="A91")
        bearer = fixture.add(game.engine, "Grizzly Bears", ref="A92")
        bearer.acquired_control_turn_count = -1
        bearer.counters["+1/+1"] = 1
        for seat in ("C", "D"):
            game.engine.create_token(seat, name=f"{seat} guardian",
                                     characteristics={"type_line": "Token Planeswalker — Test", "loyalty": "5"})
        fixture.assert_closed(game, blade)
        fixture.assert_closed(game, bearer)
        fixture.prepare(game, mana={"C": 6})
        fixture.checkpoint(game)
        fixture.cast(game, "A", blade)
        fixture.resolve_top(game)
        fixture.equip(game, game.state.cards[blade.object_id], bearer)
        fixture.attack(game, [(bearer, "B")])
        fixture.resolve(game)
        result = game.act("pilot:A", {"action_id": "choose", "attacking": {"myriad:C": "create", "myriad:D": "create"}})
        self.assertTrue(result.ok, result.summary)
        board = game.packet("spectator", full=True)["state"]["players"]["A"]["bf"]
        visible, = [row for row in board if row["id"] == bearer.ref]
        self.assertEqual((3, 3), (visible["p"], visible["q"]))
        expected = {slot: {"n": "Grizzly Bears", "p": 2, "q": 2, "tok": 1, "tap": 1, "cid": visible["cid"], "copy_of": bearer.ref}
                    for slot in ("myriad:C:0", "myriad:D:0")}
        self.check_offer(game, expected)
        restored = fixture.replay(game, load=True)
        self.check_offer(restored, expected)
        # Diagnostic only. Even a stale snapshot must not identify a hidden source.
        restored.engine.move_card(bearer.object_id, "hand", log=False, semantic_events=False)
        preview = restored.packet("pilot:A", full=True)["decision"]["ctx"].get("attacker_previews", {})
        self.assertFalse(preview)
