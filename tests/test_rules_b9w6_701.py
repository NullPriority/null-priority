from __future__ import annotations

"""B9-w6 live CommanderEngine & Planechase conformance tests for CR 701 keyword actions.

Covers:
- CR 701.12h: Layer-3 text-box exchange (Exchange of Words)
- CR 701.17c: Linked public-zone lookup for cards milled this way
- CR 701.17d: Expanded single-card Mill replaced into multiple cards
- CR 701.29a: Fateseal N private opponent-library partition and replay
- CR 701.31a/b/c: Planeswalk simultaneous move/reveal and owner bottom ordering
"""

from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from common import keep_all, load_assets, make_session
from quorune.characteristic_evaluation import _base_characteristic_state, type_parts
from quorune.compiler.mill_templates import fixed_mill_effect_template, linked_milled_cards_binding_template
from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectError,
    ContinuousObjectIdentity,
    Layer,
)
from quorune.continuous_effects import evaluate_continuous_effects
from quorune.errors import GameRuleError
from quorune.milling import (
    MillRequest,
    commit_mill,
    expanded_single_mill_permissions,
    expanded_single_mill_targets,
    mill_cards,
    prepare_mill,
    resolve_expanded_single_mill_info,
    resolve_linked_milled_cards,
    sum_expanded_single_mill_value,
)
from quorune.model import GameConfig, GameState, PlayerState, TurnEntry
from quorune.planar import PlanarSetup
from quorune.record import authoritative_state_hash
from quorune.rules.planes import Position
from quorune.rules.text_box_exchange import (
    TEXT_BOX_EXCHANGE_RULE_REFERENCES,
    apply_text_box_exchange,
    build_text_box_exchange_effect,
    evaluate_text_box_exchange_pair,
    install_text_box_exchange,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.scry import LibraryPartitionRound
from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup


_PLANAR_SAMPLE = "quorune.rules.die_roll_occurrence.roll_fixed_die"


class _B9w6SessionMixin:
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.deck_a, cls.deck_b = load_assets()

    def live_session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.deck_a,
            self.deck_b,
            seed=seed,
            players=players,
        )
        keep_all(session)
        return session

    def put_on_battlefield(self, engine, seat: str):
        oid = engine.state.players[seat].zones["library"].pop()
        card = engine.state.cards[oid]
        card.zone = "battlefield"
        card.controller = seat
        card.zone_change_counter += 1
        engine.state.players[seat].zones["battlefield"].append(oid)
        return card


class CR70112hTextBoxExchangeTests(_B9w6SessionMixin, unittest.TestCase):
    """CR 701.12h: Layer-3 text-box exchange on live CommanderEngine permanents."""

    def test_positive_live_engine_exchange_swaps_text_only_and_round_trips(self):
        self.assertIn("701.12h", TEXT_BOX_EXCHANGE_RULE_REFERENCES)
        session = self.live_session(70112801)
        engine = session.engine
        first = self.put_on_battlefield(engine, "A")
        second = self.put_on_battlefield(engine, "B")
        first_id = ContinuousObjectIdentity(first.object_id, first.logical_object_id)
        second_id = ContinuousObjectIdentity(second.object_id, second.logical_object_id)

        first_base = {
            "name": "Bear Witness",
            "mana_cost": "{1}{G}",
            "mana_value": 2,
            "colors": ["G"],
            "type_line": "Creature — Bear",
            "power": "2",
            "toughness": "2",
            "oracle_text": "Trample",
            "keywords": ["Trample"],
        }
        second_base = {
            "name": "Wind Scout",
            "mana_cost": "{1}{U}",
            "mana_value": 2,
            "colors": ["U"],
            "type_line": "Creature — Bird",
            "power": "1",
            "toughness": "3",
            "oracle_text": "Flying\nVigilance",
            "keywords": ["Flying", "Vigilance"],
        }
        lines = {first.object_id: first_base["type_line"], second.object_id: second_base["type_line"]}

        installed = install_text_box_exchange(
            engine.state,
            effect_id="eow-live-1",
            source_id="eow-source",
            first=first_id,
            second=second_id,
            timestamp=10,
            type_lines=lines,
        )
        self.assertIsNotNone(installed)
        assert installed is not None
        self.assertEqual(Layer.TEXT, installed.layer)
        self.assertEqual("3", installed.sublayer)

        reloaded_effect = ContinuousEffect.from_dict(json.loads(json.dumps(installed.to_dict())))
        self.assertEqual(installed.to_dict(), reloaded_effect.to_dict())

        out_a, out_b = evaluate_text_box_exchange_pair(first, first_base, second, second_base, reloaded_effect)
        self.assertEqual("Flying\nVigilance", out_a["oracle_text"])
        self.assertEqual("Trample", out_b["oracle_text"])
        self.assertEqual(("Bear Witness", "{1}{G}", ["G"], "2", "2"),
                         (out_a["name"], out_a["mana_cost"], out_a["colors"], out_a["power"], out_a["toughness"]))
        self.assertEqual(("Wind Scout", "{1}{U}", ["U"], "1", "3"),
                         (out_b["name"], out_b["mana_cost"], out_b["colors"], out_b["power"], out_b["toughness"]))
        self.assertIn("bear", type_parts(out_a["type_line"])[1])
        self.assertIn("bird", type_parts(out_b["type_line"])[1])

    def test_negative_stale_off_battlefield_phased_noncreature_and_self_fail_closed(self):
        session = self.live_session(70112802)
        engine = session.engine
        first = self.put_on_battlefield(engine, "A")
        second = self.put_on_battlefield(engine, "B")
        gy_oid = engine.state.players["A"].zones["library"].pop()
        gy_card = engine.state.cards[gy_oid]
        gy_card.zone = "graveyard"
        engine.state.players["A"].zones["graveyard"].append(gy_oid)
        phased = self.put_on_battlefield(engine, "B")
        phased.phased_out = True

        first_id = ContinuousObjectIdentity(first.object_id, first.logical_object_id)
        second_id = ContinuousObjectIdentity(second.object_id, second.logical_object_id)
        stale_second = ContinuousObjectIdentity(second.object_id, f"{second.object_id}@999")
        gy_id = ContinuousObjectIdentity(gy_card.object_id, gy_card.logical_object_id)
        phased_id = ContinuousObjectIdentity(phased.object_id, phased.logical_object_id)
        lines = {
            first.object_id: "Creature — Bear",
            second.object_id: "Artifact",
            gy_card.object_id: "Creature — Elf",
            phased.object_id: "Creature — Wolf",
        }

        with self.assertRaises(ContinuousEffectError):
            build_text_box_exchange_effect(effect_id="self", source_id="s", timestamp=1, first=first_id, second=first_id)
        with self.assertRaises(ContinuousEffectError):
            apply_text_box_exchange({}, first_id, first_id)
        with self.assertRaises(ContinuousEffectError):
            build_text_box_exchange_effect(
                effect_id="bad-dur", source_id="s", timestamp=1, first=first_id, second=second_id,
                duration=ContinuousEffectDuration.UNTIL_END_OF_GAME,
            )

        self.assertIsNone(install_text_box_exchange(engine.state, effect_id="s1", source_id="s", first=first_id, second=stale_second, timestamp=1, type_lines=lines))
        self.assertIsNone(install_text_box_exchange(engine.state, effect_id="s2", source_id="s", first=first_id, second=gy_id, timestamp=1, type_lines=lines))
        self.assertIsNone(install_text_box_exchange(engine.state, effect_id="s3", source_id="s", first=first_id, second=phased_id, timestamp=1, type_lines=lines))
        self.assertIsNone(install_text_box_exchange(engine.state, effect_id="s4", source_id="s", first=first_id, second=second_id, timestamp=1, type_lines=lines))
        self.assertEqual([], engine.state.continuous_effects)

    def test_interaction_visibility_guard_and_chained_timestamp_order(self):
        session = self.live_session(70112803)
        engine = session.engine
        c_a = self.put_on_battlefield(engine, "A")
        c_b = self.put_on_battlefield(engine, "A")
        c_c = self.put_on_battlefield(engine, "B")
        a = ContinuousObjectIdentity(c_a.object_id, c_a.logical_object_id)
        b = ContinuousObjectIdentity(c_b.object_id, c_b.logical_object_id)
        c = ContinuousObjectIdentity(c_c.object_id, c_c.logical_object_id)

        sa = _base_characteristic_state(c_a, {"name": "A", "type_line": "Creature", "oracle_text": "TextA"})
        sb = _base_characteristic_state(c_b, {"name": "B", "type_line": "Creature", "oracle_text": "TextB"})
        sc = _base_characteristic_state(c_c, {"name": "C", "type_line": "Creature", "oracle_text": "TextC"})
        e1 = build_text_box_exchange_effect(effect_id="ex1", source_id="eow1", timestamp=1, first=a, second=b)
        e2 = build_text_box_exchange_effect(effect_id="ex2", source_id="eow2", timestamp=2, first=b, second=c)

        # Hidden subject reader produces all-or-nothing no-op.
        hidden_a, hidden_b = evaluate_text_box_exchange_pair(
            c_a, {"name": "A", "type_line": "Creature", "oracle_text": "TextA"},
            c_b, {"name": "B", "type_line": "Creature", "oracle_text": "TextB"},
            e1, visible=False,
        )
        self.assertEqual("TextA", hidden_a["oracle_text"])
        self.assertEqual("TextB", hidden_b["oracle_text"])

        # Chained timestamp order: (A<->B) then (B<->C) => A:TextB, B:TextC, C:TextA.
        subjects = {a: sa, b: sb, c: sc}
        reader = lambda _mode, _rec, _don: subjects
        out_a = evaluate_continuous_effects(deepcopy(sa), (e1, e2), context={**a.to_dict(), "zone": "battlefield", "text_subject_reader": reader})
        out_b = evaluate_continuous_effects(deepcopy(sb), (e1, e2), context={**b.to_dict(), "zone": "battlefield", "text_subject_reader": reader})
        out_c = evaluate_continuous_effects(deepcopy(sc), (e1, e2), context={**c.to_dict(), "zone": "battlefield", "text_subject_reader": reader})
        self.assertEqual(("TextB", "TextC", "TextA"), (out_a.characteristics["text"], out_b.characteristics["text"], out_c.characteristics["text"]))


class CR70129aFatesealTests(_B9w6SessionMixin, unittest.TestCase):
    """CR 701.29a: Fateseal N opponent-library look, privacy, partition, and replay."""

    def test_positive_fateseal_looks_privately_and_partitions_opponent_top(self):
        session = self.live_session(70129101)
        engine = session.engine
        opp_lib = engine.state.players["B"].zones["library"]
        orig_top = engine.state.cards[opp_lib[-1]].ref
        orig_second = engine.state.cards[opp_lib[-2]].ref
        orig_third = engine.state.cards[opp_lib[-3]].ref

        rnd = LibraryPartitionRound.fateseal(engine, "A", "B", 2)
        self.assertEqual("A", rnd.pending)
        # Opponent cannot see their own fatesealed cards.
        self.assertEqual((), rnd.project(engine, "B"))
        viewed = rnd.project(engine, "A")
        self.assertEqual((orig_top, orig_second), tuple(ref for ref, _ in viewed))

        # Put original top on bottom and second on top.
        rnd.choose(engine, "A", {"cards": {"top": [orig_second], "bottom": [orig_top]}})
        self.assertIsNone(rnd.pending)
        rnd.commit(engine)

        after_lib = engine.state.players["B"].zones["library"]
        self.assertEqual(orig_top, engine.state.cards[after_lib[0]].ref)
        self.assertEqual(orig_second, engine.state.cards[after_lib[-1]].ref)
        self.assertEqual(orig_third, engine.state.cards[after_lib[-2]].ref)

    def test_negative_fateseal_rejects_self_non_opponent_and_tampered_checkpoint(self):
        session = self.live_session(70129102)
        engine = session.engine
        with self.assertRaises(SemanticChoiceError):
            LibraryPartitionRound.fateseal(engine, "A", "A", 1)
        with self.assertRaises(SemanticChoiceError):
            LibraryPartitionRound.fateseal(engine, "A", "spectator", 1)
        with self.assertRaises(SemanticChoiceError):
            LibraryPartitionRound.fateseal(engine, "A", "B", -1)

        rnd = LibraryPartitionRound.fateseal(engine, "A", "B", 2)
        saved = json.loads(json.dumps(rnd.private_checkpoint(engine)))
        resumed = LibraryPartitionRound.fateseal(engine, "A", "B", 2)
        with self.assertRaises(SemanticChoiceError):
            resumed.restore(engine, {**saved, "count": 3})
        # Mutate opponent's library top and confirm commit fails closed without state drift.
        lib = engine.state.players["B"].zones["library"]
        lib[-1], lib[-2] = lib[-2], lib[-1]
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(SemanticChoiceError):
            resumed.commit(engine)
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_interaction_fateseal_short_library_and_replay_determinism(self):
        session = self.live_session(70129103)
        eng = session.engine
        lib = eng.state.players["B"].zones["library"]
        while len(lib) > 1:
            eng.move_card(lib[-1], "graveyard", log=False)

        rnd = LibraryPartitionRound.fateseal(eng, "A", "B", 3)
        (only_ref, _), = rnd.project(eng, "A")
        rnd.choose(eng, "A", {"cards": {"top": [only_ref], "bottom": []}})
        saved = json.loads(json.dumps(rnd.private_checkpoint(eng)))

        resumed = LibraryPartitionRound.fateseal(eng, "A", "B", 3)
        resumed.restore(eng, saved)
        self.assertIsNone(resumed.pending)

        with self.assertRaisesRegex(RuntimeError, "rewind"):
            with eng.transaction():
                rnd.commit(eng)
                expected_hash = authoritative_state_hash(eng.state)
                raise RuntimeError("rewind")

        resumed.commit(eng)
        self.assertEqual(expected_hash, authoritative_state_hash(eng.state))


class CR70117cdMillLinkedAndExpandedTests(_B9w6SessionMixin, unittest.TestCase):
    """CR 701.17c linked public arrivals & CR 701.17d expanded single-card Mill."""

    def test_701_17c_live_mill_linked_public_lookup_and_negative_filters(self):
        session = self.live_session(70117301)
        engine = session.engine
        result = mill_cards(engine, MillRequest(actor="A", player="B", count=3, reason="b9w6-linked"))
        self.assertEqual(3, result.actual_count)
        found = resolve_linked_milled_cards(engine, result)
        self.assertEqual(result.refs, tuple(card.ref for card in found))

        # Predicate filters by live card instances.
        target_ref = found[0].ref
        only_one = resolve_linked_milled_cards(engine, result, predicate=lambda c: c.ref == target_ref)
        self.assertEqual((target_ref,), tuple(card.ref for card in only_one))

        # Moving one card out of its milled destination excludes it from linked results.
        engine.move_card(found[0].object_id, "hand", log=False)
        remaining = resolve_linked_milled_cards(engine, result)
        self.assertEqual(2, len(remaining))
        self.assertNotIn(target_ref, {card.ref for card in remaining})

        with self.assertRaises(GameRuleError):
            resolve_linked_milled_cards(engine, result, predicate="not-callable")

        # Compiler binding recognizes linked phrases without widening standalone fixed mill.
        linked = linked_milled_cards_binding_template("the cards milled this way.")
        self.assertIsNotNone(linked)
        assert linked is not None
        self.assertTrue(linked.public_zones_only)
        self.assertEqual("the", linked.quantifier)
        self.assertIsNone(fixed_mill_effect_template("Mill two cards and exile cards milled this way."))

    def test_701_17d_live_expanded_single_mill_info_permissions_and_quantifiers(self):
        session = self.live_session(70117401)
        engine = session.engine
        # Simulate replacement turning "mill a card" (requested_count=1) into 2 cards milled.
        plan = prepare_mill(
            engine,
            MillRequest(actor="A", player="B", count=1, reason="b9w6-expanded"),
            effective_count=2,
        )
        expanded = commit_mill(engine, plan)
        self.assertEqual(1, expanded.requested_count)
        self.assertEqual(2, expanded.effective_count)
        self.assertEqual(2, expanded.actual_count)

        # Multiple answers gathered & summed across public milled cards.
        infos = resolve_expanded_single_mill_info(engine, expanded, lambda c: len(c.printed_name))
        self.assertEqual(2, len(infos))
        self.assertEqual(sum(infos), sum_expanded_single_mill_value(engine, expanded, lambda c: len(c.printed_name)))

        # Permissions granted for each public milled card.
        perms = expanded_single_mill_permissions(engine, expanded, "cast")
        self.assertEqual(2, len(perms))
        self.assertTrue(all(kind == "cast" for _, kind in perms))

        # "the" selects all public milled cards; "a" requires an explicit valid choice.
        all_cards = expanded_single_mill_targets(engine, expanded, quantifier="the")
        self.assertEqual(expanded.refs, tuple(c.ref for c in all_cards))
        picked = expanded_single_mill_targets(engine, expanded, quantifier="a", chosen_ref=expanded.refs[1])
        self.assertEqual((expanded.refs[1],), tuple(c.ref for c in picked))
        with self.assertRaises(GameRuleError):
            expanded_single_mill_targets(engine, expanded, quantifier="a")
        with self.assertRaises(GameRuleError):
            expanded_single_mill_targets(engine, expanded, quantifier="a", chosen_ref="not-milled")
        with self.assertRaises(GameRuleError):
            expanded_single_mill_permissions(engine, expanded, "steal")

        # Negative: CR 701.17d consumers reject non-single-card Mill results.
        non_single = mill_cards(engine, MillRequest(actor="A", player="B", count=2, reason="b9w6-multi"))
        with self.assertRaises(GameRuleError):
            sum_expanded_single_mill_value(engine, non_single, lambda _c: 1)


class CR70131abcPlaneswalkTests(unittest.TestCase):
    """CR 701.31a/b/c: Planeswalk move/reveal, trigger ownership, and owner bottom ordering."""

    def _open_planechase(self, seed: int = 7013101):
        seats = tuple(
            Seat(
                name,
                tuple(Card(f"{name}-{i}", f"Plane {i}", Kind.PLANE, nontraditional=True) for i in range(10)),
            )
            for name in "ABCD"
        )
        die = ("chaos", "planeswalker") + ("blank",) * 4
        plan = VariantSetup.resolve(Profile.PLANECHASE, seats, seed, die=die)
        state = GameState(
            game_id=f"pc-{seed}",
            config=GameConfig(format_name="planechase", seed=seed),
            players={n: PlayerState(n, n, life=20) for n in plan.turn_order},
            cards={},
            deck_names={},
            commander_oracle_ids={},
            turn_order=list(plan.turn_order),
            current_turn=None,
            last_normal_turn_player=None,
        )
        for player in state.players.values():
            player.mulligan_status = "kept"
        table = PlanarSetup.open_table(plan, state)
        a, b, c, d = plan.turn_order
        state.started = True
        state.current_turn = TurnEntry("t1", a)
        state.turn_sequence = 1
        state.active_player = state.priority_player = a
        state.phase, state.step = "precombat_main", "main"
        state.priority_passes = [d]

        class _Host:
            def __init__(self, st):
                self.state = st
                self.active_seats = tuple(st.turn_order)

            def _stabilize(self):
                return False

        return table, _Host(state), (a, b, c, d)

    @patch(_PLANAR_SAMPLE, return_value=2)
    def test_701_31a_b_walk_moves_away_and_reveals_next_plane_with_new_generation(self, _sample):
        table, host, (a, _b, _c, _d) = self._open_planechase(7013101)
        rolled, rolled_host = table.special(host, a)
        trigger, = rolled_host.state.stack
        self.assertIsNone(trigger.source_object_id)

        # Negative: stale trigger id fails closed.
        with self.assertRaises(ValueError):
            rolled.resolve_walk(rolled_host, "stale-trigger")

        before = next(z for z in rolled.plan.command if z.owner == a)
        walked, resolved_host = rolled.resolve_walk(rolled_host, trigger.stack_id)
        after = next(z for z in walked.plan.command if z.owner == a)
        self.assertEqual(before.deck[:1], after.placed)
        self.assertEqual(before.deck[1:] + before.placed, after.deck)
        departed_plane = next(card for card in walked.planes.cards if card.ref.uid == before.placed[0].uid)
        self.assertEqual(1, departed_plane.ref.generation)
        self.assertIs(departed_plane.position, Position.DECK)
        self.assertEqual([], resolved_host.state.stack)

    @patch(_PLANAR_SAMPLE, return_value=2)
    def test_701_31b_non_planar_controller_trigger_does_not_planeswalk(self, _sample):
        table, host, (_a, b, _c, _d) = self._open_planechase(7013102)
        host.state.priority_player = None
        rolled, rolled_host = table.forced(host, b)
        trigger, = rolled_host.state.stack
        self.assertEqual(b, trigger.controller)
        result, resolved_host = rolled.resolve_walk(rolled_host, trigger.stack_id)
        self.assertEqual(table.plan, result.plan)
        self.assertEqual([], resolved_host.state.stack)

    def test_701_31c_multiple_face_up_planes_require_exact_owner_bottom_order(self):
        table, _host, (a, _b, _c, _d) = self._open_planechase(7013103)
        zone = next(z for z in table.plan.command if z.owner == a)
        # Stage a second face-up plane for owner A to verify CR 701.31c ordering.
        second_uid = zone.deck[0].uid
        second_ref = next(c.ref for c in table.planes.cards if c.ref.uid == second_uid)
        from dataclasses import replace

        staged = replace(
            table,
            plan=table.plan.with_zone(replace(zone, placed=zone.placed + (zone.deck[0],), deck=zone.deck[1:])),
            planes=table.planes.transition(second_ref, Position.FACE_UP),
        )
        p1, p2 = (c.uid for c in next(z for z in staged.plan.command if z.owner == a).placed)

        # Missing or malformed bottom-order choices fail closed.
        with self.assertRaises(ValueError):
            staged._walk("trigger", orders=None)
        with self.assertRaises(ValueError):
            staged._walk("trigger", orders={a: (p1,)})

        # Owner-chosen reverse order places (p2, p1) on the bottom of A's planar deck.
        walked = staged._walk("trigger", orders={a: (p2, p1)})
        after = next(z for z in walked.plan.command if z.owner == a)
        self.assertEqual((p2, p1), tuple(c.uid for c in after.deck[-2:]))
        self.assertEqual(1, len(after.placed))


if __name__ == "__main__":
    unittest.main()
