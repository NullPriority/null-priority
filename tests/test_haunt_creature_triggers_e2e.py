"""E2E catalog-action tests for Haunt creature entry/death linked triggers.

Covers three clean ``exact`` Haunt creatures (CR 702.55a–c):
1. ``Orzhov Euthanist`` (``3cc82a02-2906-4411-aebf-474b0735bb53``)
2. ``Absolver Thrull`` (``a9002245-0f33-48cb-96d3-fde884236eb5``)
3. ``Exhumer Thrull`` (``cd2ae326-1a74-4b67-9718-92b6a209303b``)
"""

from __future__ import annotations

import unittest

from inherited_composition_fixture import SelectedCatalogFixture
from mechanic_suite_support import (
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    find_legal_action,
    make_unique_sentinel,
    require_catalog_card,
)
import scenario_protocol_fixture as scenario

from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.haunt import HAUNT_DEPARTURE, current_haunt_link


_EUTHANIST_NAME = "Orzhov Euthanist"
_EUTHANIST_OID = "3cc82a02-2906-4411-aebf-474b0735bb53"
_ABSOLVER_NAME = "Absolver Thrull"
_ABSOLVER_OID = "a9002245-0f33-48cb-96d3-fde884236eb5"
_EXHUMER_NAME = "Exhumer Thrull"
_EXHUMER_OID = "cd2ae326-1a74-4b67-9718-92b6a209303b"

_SEATS = ("A", "B", "C", "D")


class HauntCreatureTriggersE2ETests(SelectedCatalogFixture, unittest.TestCase):
    def _ready_main_session(self, seed: int):
        self.use_selected_catalog()
        game = self.session(seed)
        engine = game.engine
        engine.state.active_player = "A"
        engine.state.started = True
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.pending_decision = None
        return game

    def _add_lands(self, engine, seat: str, card_name: str, count: int, prefix: str) -> None:
        for idx in range(count):
            self.add(engine, card_name, seat=seat, zone="battlefield", ref=f"{prefix}-{idx}")

    def _grant_priority(self, game) -> None:
        game.engine._grant_priority("A")
        game.engine.pump()

    def _find_cast_action(self, packet: dict, ref: str) -> dict:
        action = find_legal_action(
            packet,
            predicate=lambda entry: entry.get("kind") == "cast" and entry.get("card") == ref,
        )
        if action is not None:
            return action
        legal = ((packet.get("decision") or {}).get("ctx") or {}).get("legal") or {}
        actions = legal.get("actions") or []
        self.fail(
            f"No legal cast action found for ref {ref!r}; got {[a.get('id') for a in actions]}"
        )

    def _pass_until_decision(
        self,
        game,
        *,
        target_kinds: tuple[str, ...],
        max_steps: int = 32,
    ) -> tuple[str, dict, dict]:
        for _ in range(max_steps):
            acted = False
            for seat in _SEATS:
                pkt = game.packet(f"pilot:{seat}", full=True)
                dec = pkt.get("decision") or {}
                if not dec:
                    continue
                kind = dec.get("kind")
                if kind in target_kinds:
                    return seat, pkt, dec
                if kind == "priority":
                    pass_action = find_legal_action(pkt, action_id="pass")
                    self.assertIsNotNone(pass_action, f"Missing pass action for {seat}")
                    scenario.accepted_action(
                        self,
                        game.act,
                        f"pilot:{seat}",
                        {"action_id": pass_action["id"]},
                    )
                    acted = True
                    break
                self.fail(f"Unexpected decision kind={kind!r} for seat={seat}: {dec}")
            if not acted:
                self.fail(f"Reached no pending decision before {target_kinds} appeared")
        self.fail(f"Did not reach {target_kinds} within {max_steps} steps")

    def _pass_until_stack_empty(self, game, *, max_steps: int = 32) -> None:
        engine = game.engine
        for _ in range(max_steps):
            if not engine.state.stack:
                return
            acted = False
            for seat in _SEATS:
                pkt = game.packet(f"pilot:{seat}", full=True)
                dec = pkt.get("decision") or {}
                if not dec:
                    continue
                if dec.get("kind") == "priority":
                    pass_action = find_legal_action(pkt, action_id="pass")
                    self.assertIsNotNone(pass_action, f"Missing pass action for {seat}")
                    scenario.accepted_action(
                        self,
                        game.act,
                        f"pilot:{seat}",
                        {"action_id": pass_action["id"]},
                    )
                    acted = True
                    break
                self.fail(f"Unexpected decision while clearing stack: seat={seat} dec={dec}")
            if not acted:
                self.fail("No pending decision while clearing stack")
        self.fail("Stack did not empty")

    def _pass_until_priority_seat(self, game, seat: str, *, max_steps: int = 32) -> dict:
        for _ in range(max_steps):
            pkt = game.packet(f"pilot:{seat}", full=True)
            dec = pkt.get("decision") or {}
            if dec.get("kind") == "priority":
                return pkt
            acted = False
            for other in _SEATS:
                opkt = game.packet(f"pilot:{other}", full=True)
                odec = opkt.get("decision") or {}
                if odec.get("kind") == "priority":
                    pass_action = find_legal_action(opkt, action_id="pass")
                    self.assertIsNotNone(pass_action)
                    scenario.accepted_action(
                        self,
                        game.act,
                        f"pilot:{other}",
                        {"action_id": pass_action["id"]},
                    )
                    acted = True
                    break
            if not acted:
                self.fail(f"No priority decision found while waiting for seat {seat}")
        self.fail(f"Seat {seat} did not receive priority within {max_steps} steps")

    def _cast_targeted_spell(self, game, seat: str, spell_ref: str, target_ref: str) -> None:
        pkt = self._pass_until_priority_seat(game, seat)
        cast_action = self._find_cast_action(pkt, spell_ref)
        scenario.accepted_action(
            self,
            game.act,
            f"pilot:{seat}",
            {"action_id": cast_action["id"], "targets": [target_ref]},
        )

    def _choose_trigger_target(
        self,
        game,
        expected_seat: str,
        chosen_ref: str,
        *,
        expected_present: tuple[str, ...] = (),
        expected_absent: tuple[str, ...] = (),
        wrong_actor: str = "D",
    ) -> None:
        seat, pkt, dec = self._pass_until_decision(game, target_kinds=("semantic.target",))
        self.assertEqual(seat, expected_seat)
        schema = (dec.get("ctx") or {}).get("target_schema") or {}
        legal_refs = list(schema.get("legal_refs") or ())
        for ref in expected_present:
            self.assertIn(ref, legal_refs, f"Expected {ref!r} in legal_refs {legal_refs}")
        for ref in expected_absent:
            self.assertNotIn(ref, legal_refs, f"Unexpected {ref!r} in legal_refs {legal_refs}")
        action_id = "choose"
        legal_actions = dec.get("legal_actions") or ()
        if legal_actions:
            ids = [str(a.get("id") or "") for a in legal_actions if isinstance(a, dict)]
            if action_id not in ids:
                action_id = ids[0]
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                f"pilot:{wrong_actor}",
                {"action_id": action_id, "targets": [chosen_ref]},
            ),
        )
        for bad_ref in expected_absent[:1]:
            assert_rollback_unchanged(
                self,
                game,
                lambda ref=bad_ref: game.act(
                    f"pilot:{expected_seat}",
                    {"action_id": action_id, "targets": [ref]},
                ),
            )
        scenario.accepted_action(
            self,
            game.act,
            f"pilot:{expected_seat}",
            {"action_id": action_id, "targets": [chosen_ref]},
        )

    def test_haunt_creature_triggers_e2e_compile_exact_and_negative_bounds(self) -> None:
        self.use_selected_catalog()
        registry = load_default_capability_registry()
        expected = (
            (_EUTHANIST_NAME, _EUTHANIST_OID),
            (_ABSOLVER_NAME, _ABSOLVER_OID),
            (_EXHUMER_NAME, _EXHUMER_OID),
        )
        for name, oracle_id in expected:
            with self.subTest(card=name):
                record = require_catalog_card(self, self.db, name)
                self.assertEqual(record.oracle_id, oracle_id)
                ir = compile_oracle_card(record, capability_registry=registry)
                self.assertEqual(ir.status, "exact", ir.material_residuals)
                nodes = ir.faces[0].nodes
                self.assertEqual(len(nodes), 3)
                keyword, entry, departure = nodes
                self.assertEqual((keyword.event, keyword.active_zone), ("permanent.graveyard.self", "battlefield"))
                self.assertEqual((entry.event, entry.active_zone), ("permanent.enter.self", "battlefield"))
                self.assertEqual((departure.event, departure.active_zone), ("permanent.graveyard", "exile"))
                self.assertEqual(departure.event_condition, {"field": HAUNT_DEPARTURE, "op": "eq", "value": True})

    def test_haunt_creature_triggers_e2e_orzhov_euthanist_entry_haunt_and_death_repeat(self) -> None:
        game = self._ready_main_session(61707001)
        engine = game.engine
        euthanist_rec = require_catalog_card(self, self.db, _EUTHANIST_NAME)
        shock_rec = require_catalog_card(self, self.db, "Shock")
        giant_rec = require_catalog_card(self, self.db, "Hill Giant")
        bear_rec = require_catalog_card(self, self.db, "Grizzly Bears")
        murder_rec = require_catalog_card(self, self.db, "Murder")

        sentinel = make_unique_sentinel("haunt-creature-triggers", "euthanist-hand-d")
        euthanist = self.add(engine, euthanist_rec.name, seat="A", zone="hand", ref="euth-src")
        shock_1 = self.add(engine, shock_rec.name, seat="A", zone="hand", ref="euth-shock-1")
        shock_2 = self.add(engine, shock_rec.name, seat="A", zone="hand", ref="euth-shock-2")
        hill_1 = self.add(engine, giant_rec.name, seat="B", zone="battlefield", ref="euth-hill-1")
        hill_2 = self.add(engine, giant_rec.name, seat="C", zone="battlefield", ref="euth-hill-2")
        haunt_bear = self.add(engine, bear_rec.name, seat="B", zone="battlefield", ref="euth-haunt-bear")
        murder_1 = self.add(engine, murder_rec.name, seat="B", zone="hand", ref="euth-murder-1")
        murder_2 = self.add(engine, murder_rec.name, seat="C", zone="hand", ref="euth-murder-2")
        self.add(engine, "Plains", seat="D", zone="hand", ref=sentinel)

        self._add_lands(engine, "A", "Swamp", 3, "euth-a-swamp")
        self._add_lands(engine, "A", "Mountain", 2, "euth-a-mtn")
        self._add_lands(engine, "B", "Swamp", 3, "euth-b-swamp")
        self._add_lands(engine, "C", "Swamp", 3, "euth-c-swamp")
        self._grant_priority(game)
        self.checkpoint(game)

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": "nonexistent:haunt-illegal"}),
        )

        # Damage hill_1 with Shock so it is a legal target for Euthanist's ETB.
        self._cast_targeted_spell(game, "A", shock_1.ref, hill_1.ref)
        self._pass_until_stack_empty(game)
        self.assertEqual(game.state.cards[hill_1.object_id].zone, "battlefield")

        # Cast Orzhov Euthanist via unmodified legal_actions -> game.act.
        pkt_a = self._pass_until_priority_seat(game, "A")
        cast_action = self._find_cast_action(pkt_a, euthanist.ref)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": cast_action["id"]})

        # ETB trigger: only damaged hill_1 should be legal (not undamaged hill_2 or haunt_bear).
        self._choose_trigger_target(
            game,
            "A",
            hill_1.ref,
            expected_present=(hill_1.ref,),
            expected_absent=(hill_2.ref, haunt_bear.ref, euthanist.ref),
        )
        self._pass_until_stack_empty(game)
        self.assertEqual(game.state.cards[hill_1.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[hill_2.object_id].zone, "battlefield")

        # Kill Euthanist -> Haunt trigger exiles it haunting haunt_bear.
        self._cast_targeted_spell(game, "B", murder_1.ref, euthanist.ref)
        self._choose_trigger_target(
            game,
            "A",
            haunt_bear.ref,
            expected_present=(haunt_bear.ref, hill_2.ref),
            expected_absent=(euthanist.ref,),
        )
        self._pass_until_stack_empty(game)
        exiled = game.state.cards[euthanist.object_id]
        self.assertEqual(exiled.zone, "exile")
        link = current_haunt_link(game.state, exiled)
        self.assertIsNotNone(link)
        self.assertEqual(
            link.haunted_target.logical_object_id,
            game.state.cards[haunt_bear.object_id].logical_object_id,
        )

        # Damage hill_2 so the haunted-creature-dies repeat trigger has a legal target.
        self._cast_targeted_spell(game, "A", shock_2.ref, hill_2.ref)
        self._pass_until_stack_empty(game)

        # Kill the haunted creature -> exiled Euthanist triggers again from exile.
        self._cast_targeted_spell(game, "C", murder_2.ref, haunt_bear.ref)
        self._choose_trigger_target(
            game,
            "A",
            hill_2.ref,
            expected_present=(hill_2.ref,),
            expected_absent=(euthanist.ref,),
        )
        self._pass_until_stack_empty(game)
        self.assertEqual(game.state.cards[haunt_bear.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[hill_2.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[euthanist.object_id].zone, "exile")

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))
        assert_replay_hash_match(self, self, game)

    def test_haunt_creature_triggers_e2e_absolver_thrull_entry_haunt_and_death_repeat(self) -> None:
        game = self._ready_main_session(61707002)
        engine = game.engine
        absolver_rec = require_catalog_card(self, self.db, _ABSOLVER_NAME)
        anthem_rec = require_catalog_card(self, self.db, "Glorious Anthem")
        bear_rec = require_catalog_card(self, self.db, "Grizzly Bears")
        murder_rec = require_catalog_card(self, self.db, "Murder")

        sentinel = make_unique_sentinel("haunt-creature-triggers", "absolver-hand-d")
        absolver = self.add(engine, absolver_rec.name, seat="A", zone="hand", ref="abs-src")
        ench_1 = self.add(engine, anthem_rec.name, seat="B", zone="battlefield", ref="abs-ench-1")
        ench_2 = self.add(engine, anthem_rec.name, seat="C", zone="battlefield", ref="abs-ench-2")
        haunt_bear = self.add(engine, bear_rec.name, seat="B", zone="battlefield", ref="abs-haunt-bear")
        murder_1 = self.add(engine, murder_rec.name, seat="B", zone="hand", ref="abs-murder-1")
        murder_2 = self.add(engine, murder_rec.name, seat="C", zone="hand", ref="abs-murder-2")
        self.add(engine, "Plains", seat="D", zone="hand", ref=sentinel)

        self._add_lands(engine, "A", "Plains", 4, "abs-a-plains")
        self._add_lands(engine, "B", "Swamp", 3, "abs-b-swamp")
        self._add_lands(engine, "C", "Swamp", 3, "abs-c-swamp")
        self._grant_priority(game)
        self.checkpoint(game)

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": "nonexistent:haunt-illegal"}),
        )

        # Cast Absolver Thrull via unmodified legal_actions -> game.act.
        pkt_a = self._pass_until_priority_seat(game, "A")
        cast_action = self._find_cast_action(pkt_a, absolver.ref)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": cast_action["id"]})

        # ETB trigger destroys target enchantment (not a creature).
        self._choose_trigger_target(
            game,
            "A",
            ench_1.ref,
            expected_present=(ench_1.ref, ench_2.ref),
            expected_absent=(haunt_bear.ref, absolver.ref),
        )
        self._pass_until_stack_empty(game)
        self.assertEqual(game.state.cards[ench_1.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[ench_2.object_id].zone, "battlefield")

        # Kill Absolver Thrull -> Haunt exiles it haunting haunt_bear.
        self._cast_targeted_spell(game, "B", murder_1.ref, absolver.ref)
        self._choose_trigger_target(
            game,
            "A",
            haunt_bear.ref,
            expected_present=(haunt_bear.ref,),
            expected_absent=(absolver.ref, ench_2.ref),
        )
        self._pass_until_stack_empty(game)
        exiled = game.state.cards[absolver.object_id]
        self.assertEqual(exiled.zone, "exile")
        link = current_haunt_link(game.state, exiled)
        self.assertIsNotNone(link)
        self.assertEqual(
            link.haunted_target.logical_object_id,
            game.state.cards[haunt_bear.object_id].logical_object_id,
        )

        # Kill haunted creature -> exiled Absolver Thrull triggers again destroying ench_2.
        self._cast_targeted_spell(game, "C", murder_2.ref, haunt_bear.ref)
        self._choose_trigger_target(
            game,
            "A",
            ench_2.ref,
            expected_present=(ench_2.ref,),
            expected_absent=(absolver.ref,),
        )
        self._pass_until_stack_empty(game)
        self.assertEqual(game.state.cards[ench_2.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[absolver.object_id].zone, "exile")

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))
        assert_replay_hash_match(self, self, game)

    def test_haunt_creature_triggers_e2e_exhumer_thrull_entry_haunt_and_death_repeat(self) -> None:
        game = self._ready_main_session(61707003)
        engine = game.engine
        exhumer_rec = require_catalog_card(self, self.db, _EXHUMER_NAME)
        bear_rec = require_catalog_card(self, self.db, "Grizzly Bears")
        murder_rec = require_catalog_card(self, self.db, "Murder")

        sentinel = make_unique_sentinel("haunt-creature-triggers", "exhumer-hand-d")
        exhumer = self.add(engine, exhumer_rec.name, seat="A", zone="hand", ref="exh-src")
        gy_1 = self.add(engine, bear_rec.name, seat="A", zone="graveyard", ref="exh-gy-1")
        gy_2 = self.add(engine, bear_rec.name, seat="A", zone="graveyard", ref="exh-gy-2")
        opp_gy = self.add(engine, bear_rec.name, seat="B", zone="graveyard", ref="exh-opp-gy")
        haunt_bear = self.add(engine, bear_rec.name, seat="B", zone="battlefield", ref="exh-haunt-bear")
        murder_1 = self.add(engine, murder_rec.name, seat="B", zone="hand", ref="exh-murder-1")
        murder_2 = self.add(engine, murder_rec.name, seat="C", zone="hand", ref="exh-murder-2")
        self.add(engine, "Plains", seat="D", zone="hand", ref=sentinel)

        self._add_lands(engine, "A", "Swamp", 6, "exh-a-swamp")
        self._add_lands(engine, "B", "Swamp", 3, "exh-b-swamp")
        self._add_lands(engine, "C", "Swamp", 3, "exh-c-swamp")
        self._grant_priority(game)
        self.checkpoint(game)

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": "nonexistent:haunt-illegal"}),
        )

        # Cast Exhumer Thrull via unmodified legal_actions -> game.act.
        pkt_a = self._pass_until_priority_seat(game, "A")
        cast_action = self._find_cast_action(pkt_a, exhumer.ref)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": cast_action["id"]})

        # ETB trigger returns a creature card from your graveyard only (not opponent's).
        self._choose_trigger_target(
            game,
            "A",
            gy_1.ref,
            expected_present=(gy_1.ref, gy_2.ref),
            expected_absent=(opp_gy.ref, haunt_bear.ref),
        )
        self._pass_until_stack_empty(game)
        self.assertEqual(game.state.cards[gy_1.object_id].zone, "hand")
        self.assertEqual(game.state.cards[gy_2.object_id].zone, "graveyard")

        # Kill Exhumer Thrull -> Haunt exiles it haunting haunt_bear.
        self._cast_targeted_spell(game, "B", murder_1.ref, exhumer.ref)
        self._choose_trigger_target(
            game,
            "A",
            haunt_bear.ref,
            expected_present=(haunt_bear.ref,),
            expected_absent=(exhumer.ref, gy_2.ref),
        )
        self._pass_until_stack_empty(game)
        exiled = game.state.cards[exhumer.object_id]
        self.assertEqual(exiled.zone, "exile")
        link = current_haunt_link(game.state, exiled)
        self.assertIsNotNone(link)
        self.assertEqual(
            link.haunted_target.logical_object_id,
            game.state.cards[haunt_bear.object_id].logical_object_id,
        )

        # Kill haunted creature -> exiled Exhumer Thrull triggers again returning gy_2.
        self._cast_targeted_spell(game, "C", murder_2.ref, haunt_bear.ref)
        self._choose_trigger_target(
            game,
            "A",
            gy_2.ref,
            expected_present=(gy_2.ref,),
            expected_absent=(opp_gy.ref, exhumer.ref),
        )
        self._pass_until_stack_empty(game)
        self.assertEqual(game.state.cards[gy_2.object_id].zone, "hand")
        self.assertEqual(game.state.cards[exhumer.object_id].zone, "exile")

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
