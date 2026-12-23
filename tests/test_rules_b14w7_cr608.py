from __future__ import annotations

import unittest

from common import find_fixture_card, keep_all, load_assets, make_session
from quorune.errors import GameRuleError
from quorune.model import CardInstance, StackItem
from quorune.object_predicate import ObjectQueryError, ObjectQuerySpec
from quorune.object_query import object_matches_query, object_query_result
from quorune.permissions import PermissionDenied
from native_database_fixture import native_database_teardown


class Cr608SubBehaviorTests(unittest.TestCase):
    """Isolated positive/negative/interaction tests for CR 608.2d/e/f/h/j/k sub-behaviors.

    These tests verify working engine sub-behaviors without claiming universal
    completion of the broader blocked CR 608 entries.
    """

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def make_session_and_engine(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        return session, engine

    def put_any_creature_on_battlefield(self, engine, owner: str, *, controller: str | None = None) -> CardInstance:
        card = next(
            c for c in engine.state.cards.values()
            if c.owner == owner
            and not c.is_commander
            and "creature" in str(engine._effective_card_data(c).get("type_line") or "").casefold()
        )
        engine._remove_from_zone(card)
        engine._reset_zone_change(card, "battlefield")
        card.zone = "battlefield"
        card.controller = controller or owner
        card.known_to = list(engine.seats)
        card.revealed_to = list(engine.seats)
        engine.state.players[card.controller].zones["battlefield"].append(card.object_id)
        return card

    def put_on_battlefield(self, engine, owner: str, card_name: str, *, controller: str | None = None) -> CardInstance:
        card = find_fixture_card(engine, owner, card_name)
        engine._remove_from_zone(card)
        engine._reset_zone_change(card, "battlefield")
        card.zone = "battlefield"
        card.controller = controller or owner
        card.known_to = list(engine.seats)
        card.revealed_to = list(engine.seats)
        engine.state.players[card.controller].zones["battlefield"].append(card.object_id)
        return card

    def put_spell_on_stack(self, engine, owner: str, name: str, *, ref: str) -> StackItem:
        card = find_fixture_card(engine, owner, name)
        engine._remove_from_zone(card)
        engine._reset_zone_change(card, "stack")
        card.zone = "stack"
        card.controller = owner
        card.known_to = list(engine.seats)
        card.revealed_to = list(engine.seats)
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", ref),
            ref=ref,
            kind="spell",
            controller=owner,
            label=name,
            card_object_id=card.object_id,
            default_destination=(
                "battlefield"
                if self.db.lookup(name).is_permanent_spell
                else "graveyard"
            ),
            visibility=list(engine.seats),
            context={"dynamic_effects": []},
        )
        engine.state.stack.append(item)
        return item

    def cap_for(self, engine, seat: str) -> str:
        pending_id = engine.state.pending_decision.decision_id
        for token, cap in engine.state.capabilities.items():
            if not cap.consumed and cap.decision_id == pending_id and (cap.actor == seat or cap.principal == f"pilot:{seat}"):
                return token
        raise AssertionError(f"No live capability issued for {seat}")

    # ------------------------------------------------------------------
    # CR 608.2d — seat-scoped choice legality & empty-library draw (121.3)
    # ------------------------------------------------------------------
    def test_608_2d_choice_enforces_actor_capability_and_legal_options(self):
        _, engine = self.make_session_and_engine(608201, players=2)
        decision = engine.permissions.issue(
            kind="semantic.choice",
            role="pilot",
            actors=["A"],
            allowed_actions=["choose"],
            payload_by_actor={
                "A": {
                    "prompt": "Choose a legal option",
                    "options": ["opt_legal"],
                }
            },
        )
        self.assertEqual(["A"], decision.actors)
        cap_a = self.cap_for(engine, "A")

        with self.assertRaises(PermissionDenied):
            engine.permissions.authorize(token=cap_a, principal="pilot:A", action="wrong_action", payload={})

        # Re-issue to verify actor isolation (wrong principal rejected) and legal accept.
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.permissions.issue(
            kind="semantic.choice",
            role="pilot",
            actors=["A"],
            allowed_actions=["choose"],
            payload_by_actor={"A": {"prompt": "Choose a legal option", "options": ["opt_legal"]}},
        )
        cap_a = self.cap_for(engine, "A")
        with self.assertRaises(PermissionDenied):
            engine.permissions.authorize(token=cap_a, principal="pilot:B", action="choose", payload={})

        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.permissions.issue(
            kind="semantic.choice",
            role="pilot",
            actors=["A"],
            allowed_actions=["choose"],
            payload_by_actor={"A": {"prompt": "Choose a legal option", "options": ["opt_legal"]}},
        )
        cap_a = self.cap_for(engine, "A")
        auth = engine.permissions.authorize(token=cap_a, principal="pilot:A", action="choose", payload={})
        self.assertEqual("semantic.choice", auth.decision.kind)
        self.assertEqual(["opt_legal"], auth.decision.payload_by_actor["A"]["options"])

    def test_608_2d_empty_library_draw_is_not_impossible_and_marks_loss_flag(self):
        _, engine = self.make_session_and_engine(608202, players=2)
        player_a = engine.state.players["A"]
        player_a.zones["library"].clear()
        self.assertEqual([], player_a.zones["library"])

        drawn = engine.draw("A", 1, reason="CR 608.2d empty library draw")
        self.assertEqual([], drawn)
        self.assertTrue(player_a.attempted_empty_draw)

    # ------------------------------------------------------------------
    # CR 608.2e — APNAP collection order, privacy, simultaneous commit
    # ------------------------------------------------------------------
    def test_608_2e_apnap_choice_collects_in_order_and_commits_simultaneously(self):
        session, engine = self.make_session_and_engine(608203, players=3)
        engine.state.active_player = "B"
        expected_order = engine.apnap_order()
        self.assertEqual(["B", "C", "A"], expected_order)

        item = self.put_spell_on_stack(engine, "A", "Chaos Warp", ref="S-apnap")
        creatures = {
            seat: self.put_any_creature_on_battlefield(engine, seat)
            for seat in ("A", "B", "C")
        }
        effect = {
            "op": "apnap_choice",
            "actor": "A",
            "players": "all",
            "zone": "battlefield",
            "filter": {"type": "Creature", "controlled": True},
            "count": 1,
            "then": "sacrifice",
        }
        engine._issue_apnap_choice(
            effect=effect,
            continuation={
                "stack_ref": item.ref,
                "effects": [],
                "destination": "graveyard",
                "note": "apnap test",
                "semantic_frame": {"instruction_pointer": 0},
            },
        )

        # First actor must be active player B.
        decision = engine.state.pending_decision
        self.assertIsNotNone(decision)
        self.assertEqual(["B"], decision.actors)
        self.assertEqual("choice.apnap", decision.kind)

        # Negative: wrong principal cannot answer B's APNAP prompt.
        cap_b = self.cap_for(engine, "B")
        with self.assertRaises(PermissionDenied):
            engine.permissions.authorize(token=cap_b, principal="pilot:A", action="choose", payload={})

        # Complete B, C, then A in APNAP order; none leave the battlefield until A answers.
        for idx, seat in enumerate(("B", "C", "A")):
            current = engine.state.pending_decision
            self.assertEqual([seat], current.actors)
            current.responses[seat] = {"cards": [creatures[seat].ref]}
            engine.permissions.invalidate_current()
            engine.state.pending_decision = None
            engine._complete_apnap_choice(current)
            if idx < 2:
                for check_seat in ("A", "B", "C"):
                    self.assertEqual("battlefield", creatures[check_seat].zone)

        # After the final APNAP choice, all three permanents move simultaneously.
        for seat in ("A", "B", "C"):
            self.assertEqual("graveyard", creatures[seat].zone)

    def test_608_2e_apnap_private_hand_choice_marks_actor_private_visibility(self):
        _, engine = self.make_session_and_engine(608204, players=2)
        engine.state.active_player = "A"
        item = self.put_spell_on_stack(engine, "A", "Chaos Warp", ref="S-apnap-hand")
        effect = {
            "op": "apnap_choice",
            "actor": "A",
            "players": "all",
            "zone": "hand",
            "count": 1,
            "then": "discard",
        }
        engine._issue_apnap_choice(
            effect=effect,
            continuation={
                "stack_ref": item.ref,
                "effects": [],
                "destination": "graveyard",
                "note": "private hand apnap",
                "semantic_frame": {"instruction_pointer": 0},
            },
        )
        decision = engine.state.pending_decision
        self.assertIsNotNone(decision)
        selection = decision.continuation["selection"]
        self.assertEqual("actor_private", selection["visibility"])
        self.assertEqual(["A"], decision.actors)

    # ------------------------------------------------------------------
    # CR 608.2f — APNAP ordering & simultaneous multi-object moves
    # ------------------------------------------------------------------
    def test_608_2f_apnap_order_skips_eliminated_players_and_moves_simultaneously(self):
        _, engine = self.make_session_and_engine(608205, players=4)
        engine.state.active_player = "C"
        self.assertEqual(["C", "D", "A", "B"], engine.apnap_order())

        engine.state.players["D"].in_game = False
        self.assertEqual(["C", "A", "B"], engine.apnap_order())

        c_perm = self.put_any_creature_on_battlefield(engine, "C")
        a_perm = self.put_any_creature_on_battlefield(engine, "A")
        moved = engine._move_cards_simultaneously(
            [(c_perm.object_id, "graveyard"), (a_perm.object_id, "graveyard")],
            reason="CR 608.2f simultaneous move",
        )
        self.assertEqual(2, len(moved))
        self.assertEqual("graveyard", c_perm.zone)
        self.assertEqual("graveyard", a_perm.zone)

    # ------------------------------------------------------------------
    # CR 608.2h — current info vs changed incarnation / departed object
    # ------------------------------------------------------------------
    def test_608_2h_target_snapshot_tracks_current_public_zone_and_rejects_departure(self):
        _, engine = self.make_session_and_engine(608206, players=2)
        creature = self.put_any_creature_on_battlefield(engine, "A")
        snap = engine._target_snapshot(creature.ref)
        self.assertEqual("battlefield", snap["zone"])
        self.assertEqual(creature.zone_change_counter, snap["zone_change_counter"])
        self.assertTrue(engine._target_identity_matches_snapshot(creature.ref, snap))

        # Moving the object to another zone creates a new logical incarnation;
        # the old snapshot no longer matches the new object.
        engine.move_card(creature.object_id, "graveyard", reason="CR 608.2h leave battlefield")
        self.assertEqual("graveyard", creature.zone)
        self.assertNotEqual(snap["zone_change_counter"], creature.zone_change_counter)
        self.assertFalse(engine._target_identity_matches_snapshot(creature.ref, snap))

    # ------------------------------------------------------------------
    # CR 608.2j — specified characteristics only (ignore related ones)
    # ------------------------------------------------------------------
    def test_608_2j_query_checks_only_specified_characteristic_not_related_ones(self):
        def make_row(oid: str, *, type_line: str, colors: tuple[str, ...], known: bool = True):
            card = CardInstance(oid, f"P-{oid}", f"custom:{oid}", f"Card {oid}", "A", "A", "battlefield")
            types, subtypes, supertypes = type_line_parts(type_line)
            return object_query_result(
                card,
                {
                    "name": f"Card {oid}",
                    "type_line": type_line,
                    "colors": list(colors),
                    "power": "2",
                    "toughness": "2",
                },
                type_parts=(types, subtypes, supertypes),
                known_to_actor=known,
                attached_to_ref=None,
            )

        from quorune.characteristic_evaluation import type_parts as type_line_parts

        wb_creature = make_row("wb", type_line="Creature — Cleric", colors=("W", "B"))
        w_creature = make_row("w", type_line="Creature — Soldier", colors=("W",))
        artifact_creature = make_row("ac", type_line="Artifact Creature — Golem", colors=())

        black_spec = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), colors_all=("B",))
        nonblack_spec = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), colors_none=("B",))
        nonartifact_creature = ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",), excluded_types=("artifact",)
        )

        # CR 608.2j example: W/B creature is black, and is NOT nonblack.
        self.assertTrue(object_matches_query(wb_creature, black_spec))
        self.assertFalse(object_matches_query(wb_creature, nonblack_spec))

        # Monowhite creature is nonblack, and is NOT black.
        self.assertFalse(object_matches_query(w_creature, black_spec))
        self.assertTrue(object_matches_query(w_creature, nonblack_spec))

        # Artifact creature matches creature, fails nonartifact creature.
        self.assertTrue(object_matches_query(artifact_creature, nonblack_spec))
        self.assertFalse(object_matches_query(artifact_creature, nonartifact_creature))

        # Characteristic projection excludes non-characteristic metadata and blocks hidden rows.
        chars = wb_creature.characteristics
        self.assertEqual(("W", "B"), chars["colors"])
        self.assertNotIn("owner", chars)
        self.assertNotIn("controller", chars)
        self.assertNotIn("logical_object_id", chars)

        hidden_row = make_row("hid", type_line="Creature", colors=("B",), known=False)
        with self.assertRaises(ObjectQueryError):
            _ = hidden_row.characteristics

    # ------------------------------------------------------------------
    # CR 608.2k — untargeted logical identity survives characteristic change
    # ------------------------------------------------------------------
    def test_608_2k_logical_identity_persists_across_characteristic_change_only(self):
        _, engine = self.make_session_and_engine(608207, players=2)
        creature = self.put_any_creature_on_battlefield(engine, "A")
        snap = engine._target_snapshot(creature.ref)
        original_logical_id = creature.logical_object_id

        # In-zone characteristic change: change type/colors via annotations.
        creature.annotations.setdefault("until_end_of_turn", {})["add_types"] = ["Artifact"]
        creature.annotations["continuous_set_types"] = ["Artifact"]
        self.assertEqual(original_logical_id, creature.logical_object_id)
        self.assertTrue(engine._target_identity_matches_snapshot(creature.ref, snap))

        # Zone change: returns as a new object with a new logical incarnation.
        engine.move_card(creature.object_id, "hand", reason="CR 608.2k return to hand")
        engine.move_card(creature.object_id, "battlefield", reason="CR 608.2k re-enter")
        self.assertNotEqual(original_logical_id, creature.logical_object_id)
        self.assertFalse(engine._target_identity_matches_snapshot(creature.ref, snap))


if __name__ == "__main__":
    unittest.main()
