"""Focused privacy regression tests for face-down exile and command projection."""

from __future__ import annotations

import json
import unittest

from common import find_fixture_card, keep_all, load_assets, make_session
from quorune.cast_lifecycles import compile_fixed_cast_lifecycle
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.hideaway_model import HIDEAWAY_PAIR
from quorune.linked_ability_exile_model import (
    LINKED_ABILITY_EXILE_ANNOTATION,
    LinkedAbilityExile,
)
from quorune.linked_exile_return_model import ExiledObjectIdentity
from quorune.projection_packets import ProjectionCursor
from quorune.zone_object_state import (
    mark_fixed_zone_cast_designation,
    mark_library_card_exiled_face_down,
)
from native_database_fixture import native_database_teardown
from card_setup_support import make_default_test_session


class ProjectionPrivacyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _make_session(self, seed: int, *, players: int = 2):
        session = make_default_test_session(
            self,
            make_session_fn=make_session,
            players=players,
            seed=seed,
            keep_all_fn=keep_all,
        )
        engine = session.engine
        engine.state.priority_player = "A"
        engine.state.stack.clear()
        return session, engine

    @staticmethod
    def _row_by_ref(packet: dict, owner: str, zone_key: str, ref: str) -> dict:
        rows = packet["state"]["players"][owner][zone_key]
        return next(row for row in rows if row["id"] == ref)

    @staticmethod
    def _defs_cids(packet: dict) -> set[str]:
        return {entry["cid"] for entry in packet.get("defs", ())}

    def test_face_up_token_colors_are_public_without_disclosing_face_down_values(self):
        session, engine = self._make_session(792004)
        refs = []
        for color in ("R", "U"):
            ref = engine.create_token("A", name="Scout", characteristics={
                "type_line": "Token Creature — Scout", "power": "1", "toughness": "1",
                "colors": [color], "keywords": [], "oracle_text": "",
            })[0]
            refs.append(ref)
        for viewer in ("pilot:A", "pilot:B", "spectator"):
            packet = session.packet(viewer, full=True, cursor_key="token-" + viewer)
            self.assertEqual([["R"], ["U"]], [
                self._row_by_ref(packet, "A", "bf", ref).get("colors") for ref in refs])
        token = engine._resolve_object("A", refs[0], zones={"battlefield"})
        token.face_down = True
        for viewer in ("pilot:B", "spectator"):
            packet = session.packet(viewer, full=True, cursor_key="hidden-token-" + viewer)
            row = self._row_by_ref(packet, "A", "bf", refs[0])
            self.assertNotIn("colors", row)
            self.assertNotEqual("Scout", row.get("n"))

    def test_entry_color_persists_in_public_views_only_on_visible_face_up_permanents(self):
        session, engine = self._make_session(792005)
        ref = engine.create_token("A", name="Relic", characteristics={
            "type_line": "Token Artifact", "colors": [], "keywords": [], "oracle_text": "",
        })[0]
        card = engine._resolve_object("A", ref, zones={"battlefield"})
        card.annotations["private_marker"] = "never-show"
        for n, (color, down, expected) in enumerate((
                ("R", False, "R"), ("U", False, "U"), ("W", True, None), ("anything", False, None))):
            card.annotations["chosen_color"] = color
            card.face_down = down
            for viewer in ("pilot:A", "pilot:B", "spectator"):
                packet = session.packet(viewer, full=True, cursor_key=f"chosen-{viewer}-{n}")
                row = self._row_by_ref(packet, "A", "bf", ref)
                self.assertEqual(expected, row.get("chosen_color"))
                self.assertNotIn("private_marker", row)
                self.assertNotIn("never-show", str(row))

    def test_face_down_exile_with_stale_public_reveal_hides_identity_and_defs(self) -> None:
        session, engine = self._make_session(6032603)
        card = find_fixture_card(engine, "A", "Sensei's Divining Top")
        engine.move_card(card.object_id, "exile", controller="A", log=False)
        # Entering exile face up populates known_to/revealed_to with every seat.
        self.assertEqual(["A", "B"], sorted(card.revealed_to))
        card.face_down = True
        cid = card.oracle_id[:8]

        for principal in ("pilot:A", "pilot:B", "spectator"):
            with self.subTest(principal=principal):
                pkt = session.packet(principal, full=True)
                row = self._row_by_ref(pkt, "A", "ex", card.ref)
                self.assertEqual({"id": card.ref, "n": "?", "fd": 1}, row)
                self.assertNotIn("cid", row)
                self.assertNotIn(cid, self._defs_cids(pkt))
                self.assertNotIn("Sensei's Divining Top", json.dumps(pkt))

        analyst_pkt = session.packet("analyst", full=True)
        analyst_row = self._row_by_ref(analyst_pkt, "A", "ex", card.ref)
        self.assertEqual(cid, analyst_row["cid"])
        self.assertEqual("Sensei's Divining Top", analyst_row["n"])
        self.assertIn(cid, self._defs_cids(analyst_pkt))

    def test_foretold_face_down_exile_visible_only_to_owner(self) -> None:
        session, engine = self._make_session(7021431)
        card = find_fixture_card(engine, "A", "Sensei's Divining Top")
        engine.move_card(card.object_id, "exile", controller="A", log=False)
        line = "Foretell {1}"
        spec = compile_fixed_cast_lifecycle(material_line=line, oracle_line=line, line_index=0)
        mark_fixed_zone_cast_designation(
            card,
            spec=spec,
            turn_sequence=engine.state.turn_sequence,
            viewers=engine.seats,
        )
        cid = card.oracle_id[:8]

        owner_pkt = session.packet("pilot:A", full=True)
        owner_row = self._row_by_ref(owner_pkt, "A", "ex", card.ref)
        self.assertEqual(cid, owner_row["cid"])
        self.assertEqual("Sensei's Divining Top", owner_row["n"])
        self.assertTrue(owner_row["foretold"])
        self.assertIn(cid, self._defs_cids(owner_pkt))

        for principal in ("pilot:B", "spectator"):
            with self.subTest(principal=principal):
                pkt = session.packet(principal, full=True)
                row = self._row_by_ref(pkt, "A", "ex", card.ref)
                # Sensei's Divining Top has no printed Foretell line, so the
                # nonprinted effect cost is public while identity stays hidden.
                self.assertEqual(
                    {
                        "id": card.ref,
                        "n": "?",
                        "fd": 1,
                        "foretold": True,
                        "foretell_order": card.zone_timestamp,
                        "foretell_cost": "{1}",
                    },
                    row,
                )
                self.assertNotIn("cid", row)
                self.assertNotIn(cid, self._defs_cids(pkt))
                self.assertNotIn("Sensei's Divining Top", json.dumps(pkt))

    def test_library_face_down_exile_preserves_authorized_viewers_only(self) -> None:
        session, engine = self._make_session(7027501, players=3)
        card = find_fixture_card(engine, "A", "Sensei's Divining Top")
        source = find_fixture_card(engine, "A", "Sol Ring")
        engine.move_card(card.object_id, "exile", controller="A", log=False)
        mark_library_card_exiled_face_down(card, viewer="A")
        cid = card.oracle_id[:8]

        # Single authorized viewer sees the card; B, C, and spectator do not.
        owner_pkt = session.packet("pilot:A", full=True)
        self.assertEqual(cid, self._row_by_ref(owner_pkt, "A", "ex", card.ref)["cid"])
        self.assertIn(cid, self._defs_cids(owner_pkt))
        for principal in ("pilot:B", "pilot:C", "spectator"):
            pkt = session.packet(principal, full=True)
            self.assertEqual({"id": card.ref, "n": "?", "fd": 1}, self._row_by_ref(pkt, "A", "ex", card.ref))
            self.assertNotIn(cid, self._defs_cids(pkt))

        # Hideaway lets an additional seat retain look permission via known_to
        # while keeping ungranted opponents and spectators concealed.
        link = LinkedAbilityExile(
            source=ContinuousObjectIdentity(source.object_id, source.logical_object_id),
            ability_pair=HIDEAWAY_PAIR,
            exiled=ExiledObjectIdentity(card.object_id, card.ref, card.logical_object_id),
        )
        card.annotations[LINKED_ABILITY_EXILE_ANNOTATION] = [link.to_dict()]
        card.known_to = ["A", "B"]

        for principal in ("pilot:A", "pilot:B"):
            pkt = session.projector.packet(principal, ProjectionCursor(), force_full=True)
            self.assertEqual(cid, self._row_by_ref(pkt, "A", "ex", card.ref)["cid"])
            self.assertIn(cid, self._defs_cids(pkt))
        for principal in ("pilot:C", "spectator"):
            pkt = session.packet(principal, full=True)
            self.assertEqual({"id": card.ref, "n": "?", "fd": 1}, self._row_by_ref(pkt, "A", "ex", card.ref))
            self.assertNotIn(cid, self._defs_cids(pkt))

    def test_hostile_negotiations_and_explicit_known_to_keep_legitimate_view(self) -> None:
        session, engine = self._make_session(7085001)
        private_card = find_fixture_card(engine, "A", "Sensei's Divining Top")
        granted_card = find_fixture_card(engine, "A", "Sol Ring")
        engine.move_card(private_card.object_id, "exile", controller="A", log=False)
        engine.move_card(granted_card.object_id, "exile", controller="A", log=False)

        # Hostile Negotiations style: revealed_to contains only the controller.
        private_card.face_down = True
        private_card.known_to = ["A"]
        private_card.revealed_to = ["A"]
        # Explicit may_look_at style in 2p: known_to has both seats, revealed_to is empty.
        granted_card.face_down = True
        granted_card.known_to = ["A", "B"]
        granted_card.revealed_to = []

        private_cid = private_card.oracle_id[:8]
        granted_cid = granted_card.oracle_id[:8]

        pkt_a = session.packet("pilot:A", full=True)
        self.assertEqual(private_cid, self._row_by_ref(pkt_a, "A", "ex", private_card.ref)["cid"])
        self.assertEqual(granted_cid, self._row_by_ref(pkt_a, "A", "ex", granted_card.ref)["cid"])
        self.assertTrue({private_cid, granted_cid} <= self._defs_cids(pkt_a))

        pkt_b = session.packet("pilot:B", full=True)
        self.assertEqual({"id": private_card.ref, "n": "?", "fd": 1}, self._row_by_ref(pkt_b, "A", "ex", private_card.ref))
        self.assertNotIn(private_cid, self._defs_cids(pkt_b))
        self.assertEqual(granted_cid, self._row_by_ref(pkt_b, "A", "ex", granted_card.ref)["cid"])
        self.assertIn(granted_cid, self._defs_cids(pkt_b))

        pkt_s = session.packet("spectator", full=True)
        self.assertEqual({"id": private_card.ref, "n": "?", "fd": 1}, self._row_by_ref(pkt_s, "A", "ex", private_card.ref))
        self.assertEqual({"id": granted_card.ref, "n": "?", "fd": 1}, self._row_by_ref(pkt_s, "A", "ex", granted_card.ref))
        self.assertFalse({private_cid, granted_cid} & self._defs_cids(pkt_s))

    def test_face_down_command_with_stale_public_reveal_hides_from_opponents(self) -> None:
        session, engine = self._make_session(6032604)
        card = find_fixture_card(engine, "A", "Sensei's Divining Top")
        engine.move_card(card.object_id, "command", controller="A", log=False)
        self.assertEqual(["A", "B"], sorted(card.revealed_to))
        card.face_down = True
        cid = card.oracle_id[:8]

        owner_pkt = session.packet("pilot:A", full=True)
        owner_row = self._row_by_ref(owner_pkt, "A", "cmd", card.ref)
        self.assertEqual(cid, owner_row["cid"])
        self.assertEqual("Sensei's Divining Top", owner_row["n"])
        self.assertIn(cid, self._defs_cids(owner_pkt))

        for principal in ("pilot:B", "spectator"):
            with self.subTest(principal=principal):
                pkt = session.packet(principal, full=True)
                row = self._row_by_ref(pkt, "A", "cmd", card.ref)
                self.assertEqual({"id": card.ref, "n": "?", "fd": 1}, row)
                self.assertNotIn("cid", row)
                self.assertNotIn(cid, self._defs_cids(pkt))
                self.assertNotIn("Sensei's Divining Top", json.dumps(pkt))


if __name__ == "__main__":
    unittest.main()
