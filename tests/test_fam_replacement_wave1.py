from __future__ import annotations
import scenario_protocol_fixture as scenario

from dataclasses import replace
import unittest
import json

from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject_unchanged

from common import (
    add_fixture_permanent,
    assert_fixture_replays,
    make_rules_fixture_session,
    prepare_fixture_main_phase,
    register_current_fixture_programs,
    resolve_pinned_card_db,
)
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.compiler.entry_reveal_templates import entry_reveal_spec
from quorune.deck import DeckDefinition, DeckEntry
from quorune.entry_reveal import ENTRY_REVEAL_CAPABILITY, EntryRevealSpec
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.record import checkpoint_envelope
from quorune.rules.capabilities import (
    CapabilityRegistry,
)
from quorune.semantics import SemanticRegistry
from native_database_fixture import native_database_teardown
from capability_registry_support import (
    registry_downgrading,
    add_fixture_card,
    setup_pinned_commander_fixture,
    strict_bind_status,
)


PINNED_DB = resolve_pinned_card_db()


class ReplacementFamilyWave1Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        setup_pinned_commander_fixture(
            cls, PINNED_DB, "Replacement Family Wave 1 Deck",
            card_db_cls=CardDatabase, deck_cls=DeckDefinition, entry_cls=DeckEntry,
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _session(self, seed: int):
        return make_rules_fixture_session(
            self.db,
            self.deck,
            self.deck,
            seed=seed,
            players=2,
            prepared_rules_by_players=self.prepared,
        )

    def _add_card(self, session, name: str, *, seat: str, zone: str, ref: str) -> CardInstance:
        return add_fixture_card(
            self.db, session, self.caps, self.db.lookup(name),
            seat=seat, zone=zone, ref=ref,
            register_programs=register_current_fixture_programs, card_cls=CardInstance,
        )

    def _strict_bind_ok(self, name: str, registry: CapabilityRegistry | None = None) -> tuple[bool, tuple[str, ...]]:
        return strict_bind_status(
            self.db, registry if registry is not None else self.caps, self.db.lookup(name),
            compile_program_fn=compile_best_available_card_program,
            semantic_registry_cls=SemanticRegistry, bind_runtime_fn=bind_card_program_runtime,
        )

    def _choose_replacement_containing(self, session, needle: str) -> None:
        decision = session.state.pending_decision
        self.assertIsNotNone(decision)
        self.assertEqual("replacement.order", decision.kind)
        principal = session.pending_principals()[0]
        ctx = session.packet(principal, full=True)["decision"]["ctx"]
        options = ctx.get("options") or ctx.get("effects") or ctx.get("legal_actions") or []
        chosen = None
        for row in options:
            label = str(row.get("label") or "") if isinstance(row, dict) else str(row)
            if needle in label:
                chosen = row.get("id") or row.get("effect_id") if isinstance(row, dict) else row
                break
        self.assertIsNotNone(chosen, f"Could not find replacement matching {needle!r} in {options!r}")
        res = scenario.accepted_action(self, session.act, principal, {"action_id": "choose", "replacement": chosen})

    def _play_land_and_choose(self, session, land: CardInstance, *, choice_needle: str | None = None) -> None:
        res = session.act("pilot:A", {"action_id": f"play-land:{land.ref}"})
        if not res.ok:
            res = session.act("pilot:A", {"action_id": "play_land", "card": land.ref})
        self.assertTrue(res.ok, res.summary)
        for _ in range(10):
            dec = session.state.pending_decision
            if dec is None:
                return
            if dec.kind == "priority":
                return
            if dec.kind == "replacement.order":
                principal = session.pending_principals()[0]
                ctx = session.packet(principal, full=True)["decision"]["ctx"]
                options = ctx.get("options") or ctx.get("effects") or ctx.get("legal_actions") or []
                labels = [str(row.get("label") or "") for row in options if isinstance(row, dict)]
                if any("choose color" in lbl for lbl in labels):
                    self._choose_replacement_containing(session, "choose color W")
                else:
                    self._choose_replacement_containing(session, choice_needle or "without revealing")
            elif dec.kind == "semantic.choice":
                pick = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "option": "W"})
            else:
                self.fail(f"Unexpected decision kind: {dec.kind!r}")

    def test_repl1_fortified_beachhead_enters_tapped_without_soldier_and_untapped_with_control_or_reveal(self) -> None:
        # Case A: neither Soldier in hand nor on battlefield -> enters tapped
        session_tapped = self._session(81101)
        land_a = self._add_card(session_tapped, "Fortified Beachhead", seat="A", zone="hand", ref="fb_a")
        prepare_fixture_main_phase(session_tapped, "A")
        session_tapped.initial_checkpoint = checkpoint_envelope(session_tapped.state)
        self._play_land_and_choose(session_tapped, land_a)
        cur_a = session_tapped.state.cards[land_a.object_id]
        self.assertEqual("battlefield", cur_a.zone)
        self.assertTrue(cur_a.tapped)
        assert_fixture_replays(self, session_tapped, self.db, "fortified_beachhead_tapped")

        # Case B: control a Soldier (no Soldier in hand) -> enters untapped
        session_ctrl = self._session(81102)
        land_b = self._add_card(session_ctrl, "Fortified Beachhead", seat="A", zone="hand", ref="fb_b")
        add_fixture_permanent(session_ctrl.engine, self.db, seat="A", name="Elite Vanguard", ref="fb_sold_bf")
        prepare_fixture_main_phase(session_ctrl, "A")
        session_ctrl.initial_checkpoint = checkpoint_envelope(session_ctrl.state)
        self._play_land_and_choose(session_ctrl, land_b)
        cur_b = session_ctrl.state.cards[land_b.object_id]
        self.assertEqual("battlefield", cur_b.zone)
        self.assertFalse(cur_b.tapped)
        assert_fixture_replays(self, session_ctrl, self.db, "fortified_beachhead_control_soldier")

        # Case C: opponent controls a Soldier (you do not) -> still enters tapped
        session_opp = self._session(81103)
        land_c = self._add_card(session_opp, "Fortified Beachhead", seat="A", zone="hand", ref="fb_c")
        add_fixture_permanent(session_opp.engine, self.db, seat="B", name="Elite Vanguard", ref="fb_opp_sold")
        prepare_fixture_main_phase(session_opp, "A")
        session_opp.initial_checkpoint = checkpoint_envelope(session_opp.state)
        self._play_land_and_choose(session_opp, land_c)
        cur_c = session_opp.state.cards[land_c.object_id]
        self.assertEqual("battlefield", cur_c.zone)
        self.assertTrue(cur_c.tapped)
        assert_fixture_replays(self, session_opp, self.db, "fortified_beachhead_opp_soldier_tapped")

        # Case D: Soldier in hand (none on battlefield) -> reveal enters untapped
        session_rev = self._session(81104)
        land_d = self._add_card(session_rev, "Fortified Beachhead", seat="A", zone="hand", ref="fb_d")
        sold_d = self._add_card(session_rev, "Elite Vanguard", seat="A", zone="hand", ref="fb_sold_hand")
        prepare_fixture_main_phase(session_rev, "A")
        session_rev.initial_checkpoint = checkpoint_envelope(session_rev.state)
        self._play_land_and_choose(session_rev, land_d, choice_needle="Reveal Elite Vanguard")
        cur_d = session_rev.state.cards[land_d.object_id]
        self.assertEqual("battlefield", cur_d.zone)
        self.assertFalse(cur_d.tapped)
        self.assertEqual(set(session_rev.engine.seats), set(session_rev.state.cards[sold_d.object_id].known_to))
        assert_fixture_replays(self, session_rev, self.db, "fortified_beachhead_reveal_soldier")

    def test_repl1_temple_of_the_dragon_queen_controls_dragon_and_enters_untapped(self) -> None:
        # Case A: control a Dragon -> enters untapped and lets you choose color
        session_yes = self._session(81105)
        land_y = self._add_card(session_yes, "Temple of the Dragon Queen", seat="A", zone="hand", ref="tdq_y")
        add_fixture_permanent(session_yes.engine, self.db, seat="A", name="Shivan Dragon", ref="tdq_drag_bf")
        prepare_fixture_main_phase(session_yes, "A")
        session_yes.initial_checkpoint = checkpoint_envelope(session_yes.state)
        self._play_land_and_choose(session_yes, land_y)
        cur_y = session_yes.state.cards[land_y.object_id]
        self.assertEqual("battlefield", cur_y.zone)
        self.assertFalse(cur_y.tapped)
        assert_fixture_replays(self, session_yes, self.db, "temple_dragon_queen_control_untapped")

        # Case B: no Dragon anywhere -> enters tapped
        session_no = self._session(81106)
        land_n = self._add_card(session_no, "Temple of the Dragon Queen", seat="A", zone="hand", ref="tdq_n")
        prepare_fixture_main_phase(session_no, "A")
        session_no.initial_checkpoint = checkpoint_envelope(session_no.state)
        self._play_land_and_choose(session_no, land_n)
        cur_n = session_no.state.cards[land_n.object_id]
        self.assertEqual("battlefield", cur_n.zone)
        self.assertTrue(cur_n.tapped)
        assert_fixture_replays(self, session_no, self.db, "temple_dragon_queen_tapped")

    def _select_dragon_entry(self, game, land, dragon, color, *, reveal, color_first, hidden):
        from quorune.effect_runtime.hand_inspection import validate_entry_hand_reveal
        from quorune.errors import GameRuleError
        from quorune.record import authoritative_state_hash

        play = {"action_id": "play-land:" + land.ref}
        self.assertIn(play["action_id"], {row["id"] for row in game.packet(
            "pilot:A", full=True)["decision"]["legal_actions"]})
        reject_unchanged(self, game, "pilot:B", play)
        scenario.accepted_action(self, game.act, "pilot:A", play)
        reject_unchanged(self, game, "pilot:A", {"action_id": f"activate:{land.ref}:ab3"})
        self.assertEqual("replacement.order", game.state.pending_decision.kind)
        self.assertEqual("hand", game.state.cards[land.object_id].zone)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        choices = {row["id"] for row in options}
        colors = {key[-1]: key for key in choices if key.rsplit(":", 1)[-1] in set("WUBRG")}
        self.assertEqual(set("WUBRG"), set(colors))
        selected, = [key for key in choices if key.endswith(":" + dragon.ref)]
        decline, = [key for key in choices if key.endswith(":decline")]
        for other in hidden:
            self.assertFalse(any(key.endswith(":" + other.ref) for key in choices))
        for viewer in ("pilot:B", "spectator"):
            self.assertNotIn(dragon.ref, json.dumps(game.packet(viewer, full=True)))
        before = authoritative_state_hash(game.state)
        with self.assertRaises(GameRuleError):
            validate_entry_hand_reveal(game.engine, {
                "object_id": dragon.object_id, "logical_object_id": dragon.logical_object_id + ":old",
                "ref": dragon.ref, "player": "A", "oracle_id": dragon.oracle_id, "name": dragon.printed_name,
            })
        self.assertEqual(before, authoritative_state_hash(game.state))
        reject_unchanged(self, game, "pilot:B", {"action_id": "choose", "replacement": selected})
        for forged in (selected.replace(dragon.ref, hidden[0].ref), colors[color][:-1] + "C"):
            reject_unchanged(self, game, "pilot:A", {"action_id": "choose", "replacement": forged})
        pair = [colors[color], selected if reveal else decline]
        if not color_first:
            pair.reverse()
        for index, key in enumerate(pair):
            current = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
            self.assertIn(key, {option["id"] for option in current})
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "replacement": key})
            if index == 0:
                self.assertEqual("hand", game.state.cards[land.object_id].zone)
                self.assertEqual("replacement.order", game.state.pending_decision.kind)
                assert_fixture_replays(self, game, self.db, "independent-entry-pending")
        current = game.state.cards[land.object_id]
        self.assertEqual(("battlefield", color), (current.zone, current.annotations["chosen_color"]))
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.assertFalse(game.state.stack)
        self.assertEqual(0, game.state.players["A"].land_plays_remaining)
        hand = game.state.cards[dragon.object_id]
        self.assertEqual("hand", hand.zone)
        self.assertEqual(set("AB" if reveal else "A"), set(hand.known_to))
        snapshot = json.dumps(game.projector._snapshot("pilot:B"))
        self.assertEqual(reveal, hand.ref in snapshot)
        for other in hidden:
            if other.owner == "A" and other.object_id != land.object_id:
                self.assertNotIn(other.ref, snapshot)

    def test_dragon_reveal_designation_and_live_mana_are_independent_on_reentry(self):
        from common import pass_fixture_stack
        from test_qualified_public_history import QualifiedPublicHistoryNativeTests

        oid = "169a26d2-7bc9-4403-9c92-98d4bd5ca4f3"
        cases = (
            ("reveal", "W", True, False), ("decline", "U", False, True),
            ("control", "B", False, False), ("both", "R", True, False),
            ("opponent", "G", False, True), ("external", "R", True, True),
            ("lost-type", "B", False, True), ("reentry", "G", False, True),
        )
        exercised = set()
        for index, (case, color, reveal, tapped) in enumerate(cases):
            with self.subTest(oracle_id=oid, case=case, color=color):
                game = self._session(81120 + index)

                def private(name, ref, seat="A"):
                    card = self._add_card(game, name, seat=seat, zone="hand", ref=ref)
                    card.known_to = [seat]
                    card.revealed_to = [seat]
                    return card

                land = private("Temple of the Dragon Queen", "dragon-temple")
                self.assertEqual(oid, land.oracle_id)
                dragon = private("Shivan Dragon", "own-dragon")
                extra = private("Shivan Dragon", "spare-dragon")
                hidden = (private("Shivan Dragon", "opponent-dragon", "B"), land,
                          private("Temple of the Dragon Queen", "other-temple"),
                          private("Dragon Hunter", "dragon-name"), private("Elite Vanguard", "soldier"))
                if case in ("control", "both", "opponent", "lost-type"):
                    target = self._add_card(game, "Shivan Dragon", seat="B" if case == "opponent" else "A",
                                            zone="battlefield", ref="live-dragon")
                if case == "external":
                    self._add_card(game, "Kismet", seat="B", zone="battlefield", ref="external-tap")
                if case == "lost-type":
                    inversion = private("Nameless Inversion", "type-loss")
                    game.state.players["A"].mana_pool.update(B=1, C=1)
                if case == "reentry":
                    bounce = private("Boomerang", "bounce", "B")
                    game.state.players["B"].mana_pool.update(U=2)
                game.state.phase_index = 3
                prepare_fixture_main_phase(game, "A")
                game.initial_checkpoint = checkpoint_envelope(game.state)
                if case == "lost-type":
                    scenario.accepted_action(self, game.act, "pilot:A", {
                        "action_id": "cast:" + inversion.ref, "pay": "auto", "targets": [target.ref],
                    })
                    pass_fixture_stack(game)
                    self.assertNotIn("dragon", game.engine._effective_type_parts(game.state.cards[target.object_id])[1])
                self._select_dragon_entry(game, land, dragon, color, reveal=reveal,
                                          color_first=bool(index % 2), hidden=hidden)
                current = game.state.cards[land.object_id]
                self.assertEqual(tapped, current.tapped)
                self.assertNotIn(extra.ref, json.dumps(game.projector._snapshot("pilot:B")))
                if tapped:
                    reject_unchanged(self, game, "pilot:A", {"action_id": f"activate:{current.ref}:ab3"})
                    if case == "reentry":
                        old = current.logical_object_id
                        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "pass"})
                        scenario.accepted_action(self, game.act, "pilot:B", {
                            "action_id": "cast:" + bounce.ref, "pay": "auto", "targets": [current.ref],
                        })
                        pass_fixture_stack(game)
                        returned = game.state.cards[land.object_id]
                        self.assertEqual("hand", returned.zone)
                        self.assertNotIn("chosen_color", returned.annotations)
                    until = QualifiedPublicHistoryNativeTests.until
                    until(self, game, lambda s: s.state.active_player == "B")
                    until(self, game, lambda s: s.state.active_player == "A" and s.state.phase == "precombat_main")
                    if case == "reentry":
                        color = "W"
                        self._select_dragon_entry(game, game.state.cards[land.object_id], dragon, color,
                                                  reveal=True, color_first=True, hidden=hidden)
                        self.assertNotEqual(old, game.state.cards[land.object_id].logical_object_id)
                current = game.state.cards[land.object_id]
                self.assertFalse(current.tapped)
                rows = game.packet("pilot:A", full=True)["decision"]["legal_actions"]
                mana, = [row for row in rows if row.get("source") == current.ref and row.get("mana_ability")]
                self.assertEqual("ab3", mana["ability"])
                command = {"action_id": mana["id"], "mana_output": {color: 1}}
                reject_unchanged(self, game, "pilot:B", command)
                reject_unchanged(self, game, "pilot:A", {**command, "mana_output": {"W" if color != "W" else "U": 1}})
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertTrue(game.state.cards[land.object_id].tapped)
                self.assertEqual({color: 1}, {key: n for key, n in game.state.players["A"].mana_pool.items() if n})
                self.assertFalse(game.state.stack)
                reject_unchanged(self, game, "pilot:A", command)
                assert_fixture_replays(self, game, self.db, "dragon-entry-" + case)
                exercised.add((land.oracle_id, case, color))
        self.assertEqual({(oid, case, "W" if case == "reentry" else color) for case, color, _, _ in cases}, exercised)
        self.assertEqual(set("WUBRG"), {color for _, _, color in exercised})

    def test_repl1_entry_reveal_v2_fail_closed_validation_and_capability(self) -> None:
        for name in ("Fortified Beachhead", "Temple of the Dragon Queen"):
            ok, blockers = self._strict_bind_ok(name)
            self.assertTrue(ok, (name, blockers))
            ok_missing, _ = self._strict_bind_ok(name, registry_downgrading(ENTRY_REVEAL_CAPABILITY))
            self.assertFalse(ok_missing, name)

        # Mismatched subtypes fail closed
        bad_text = (
            "As this land enters, you may reveal a Soldier card from your hand. "
            "This land enters tapped unless you revealed a Soldier card this way or you control a Dragon."
        )
        self.assertIsNone(entry_reveal_spec(bad_text, source_name="Fortified Beachhead"))
        bad_text_2 = (
            "As this land enters, you may reveal a Soldier card from your hand. "
            "This land enters tapped unless you revealed a Dragon card this way or you control a Soldier."
        )
        self.assertIsNone(entry_reveal_spec(bad_text_2, source_name="Fortified Beachhead"))

        # Schema version mismatches / closed fields
        good = entry_reveal_spec(
            "As this land enters, you may reveal a Soldier card from your hand. "
            "This land enters tapped unless you revealed a Soldier card this way or you control a Soldier.",
            source_name="Fortified Beachhead",
        )
        self.assertIsNotNone(good)
        self.assertEqual(2, good.schema_version)
        self.assertTrue(good.unless_controls_subtype)
        data = good.to_dict()
        self.assertEqual(good, EntryRevealSpec.from_dict(data))
        with self.assertRaises(ValueError):
            EntryRevealSpec.from_dict({**data, "unless_controls_subtype": False})
        with self.assertRaises(ValueError):
            EntryRevealSpec.from_dict({**data, "schema_version": 1})
        with self.assertRaises(ValueError):
            EntryRevealSpec.from_dict({**data, "extra": True})

        altered = replace(
            self.db.lookup("Fortified Beachhead"),
            oracle_id="00000000-0000-4000-8000-000000810101",
            name="Altered Beachhead",
            oracle_text=(
                "As this land enters, you may reveal a Soldier card from your hand. "
                "This land enters tapped unless you revealed a Soldier card this way or an opponent controls a Soldier.\n"
                "{T}: Add {W} or {U}."
            ),
        )
        ir = compile_oracle_card(altered, capability_registry=self.caps, capability_profile="commander_review")
        self.assertNotEqual("exact", ir.status)


if __name__ == "__main__":
    unittest.main()
