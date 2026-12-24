"""Live E2E tests for P1-24: commit.py hooks (Possibility Storm, Memory Vampire, B8-w8 miracle reveal cleanup, P1-15 smoke)."""

from __future__ import annotations

import scenario_protocol_fixture as scenario
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest import mock

from inherited_composition_fixture import InheritedNativeFixture
from common import keep_all, load_assets, resolve_pinned_card_db
from quorune import CommanderEngine, CommanderSession, GameConfig
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.drawing import (
    DrawEventRequest,
    RevealDrawnCard,
    RevealDrawnCardBySource,
    prepare_draw_event,
)
from quorune.drawing.miracle_model import (
    FixedMiracleCost,
    MIRACLE_TRIGGER_EVENT,
    MiracleDrawOpportunity,
)
from quorune.drawing.transaction import commit_prepared_draw_result
from quorune.errors import GameRuleError
from quorune.model import CardInstance, GameState
from quorune.record import authoritative_state_hash
from quorune.rules.action_proposals import freeze_json, thaw_json
from quorune.rules.casting.commit import (
    PROCESS_DRAW_HOLD_ANNOTATION,
    _AdditionalCostCommit,
    _create_spell_item,
    active_process_draw_hold,
    commit_cast,
)
from quorune.rules.casting.model import CastProposalError, CastProposalRequest
from quorune.rules.casting.proposal import build_cast_proposal
from quorune.rules.memory_vampire import (
    MEMORY_VAMPIRE_EVIDENCE_AMOUNT,
    MEMORY_VAMPIRE_MARKER_FIELD,
    MEMORY_VAMPIRE_OPERATION,
    MEMORY_VAMPIRE_OPTION_FIELD,
    MEMORY_VAMPIRE_ORACLE_ID,
)
from quorune.rules.possibility_storm import (
    POSSIBILITY_STORM_ORACLE_ID,
    original_binding, is_closed,
    build_possibility_storm_free_cast_offer,
    resolve_possibility_storm_trigger,
)
from quorune.rules.unbound_flourishing import (
    DOUBLE_X_OPERATION,
    MECHANIC as UNBOUND_MECHANIC,
    UNBOUND_NAME,
    apply_unbound_flourishing_double_x,
)
from native_database_fixture import native_database_teardown

PINNED_DB = resolve_pinned_card_db()


def _install_pinned_db_lookup(engine, db: CardDatabase) -> None:
    orig_db = engine.card_db
    orig_record = engine.card_record

    def _by_oracle_id(oracle_id: str):
        try:
            return orig_db.by_oracle_id(oracle_id)
        except KeyError:
            return db.by_oracle_id(oracle_id)

    def _require_oracle_id(oracle_id: str):
        try:
            return orig_db.require_oracle_id(oracle_id)
        except KeyError:
            return db.require_oracle_id(oracle_id)

    def _record(card):
        try:
            return orig_record(card)
        except KeyError:
            return db.by_oracle_id(card.oracle_id)

    class _CompositeCardDb:
        def __getattr__(self, name: str):
            return getattr(orig_db, name)

        by_oracle_id = staticmethod(_by_oracle_id)
        require_oracle_id = staticmethod(_require_oracle_id)

    engine.card_db = _CompositeCardDb()
    engine.card_record = _record


def _make_deck(name: str) -> DeckDefinition:
    return DeckDefinition(
        name,
        [
            DeckEntry("Kenrith, the Returned King", 1, "commander"),
            DeckEntry("Possibility Storm", 1),
            DeckEntry("Unbound Flourishing", 1),
            DeckEntry("Endless One", 1),
            DeckEntry("Grizzly Bears", 1),
            DeckEntry("Hill Giant", 1),
            DeckEntry("Lightning Bolt", 1),
            DeckEntry("Memory Vampire", 1),
            DeckEntry("Forest", 15),
            DeckEntry("Island", 10),
            DeckEntry("Mountain", 15),
            DeckEntry("Plains", 10),
            DeckEntry("Swamp", 10),
        ],
        ["Kenrith, the Returned King"],
    )


def _make_session(db: CardDatabase, seed: int) -> CommanderSession:
    session = CommanderSession.create(
        db,
        {"A": _make_deck("P124-A"), "B": _make_deck("P124-B")},
        first_player="A",
        seed=seed,
        config=GameConfig(
            seed=seed,
            profile="commander_duel",
            auto_pass_empty_priority=False,
        ),
    )
    keep_all(session)
    engine = session.engine
    engine.permissions.invalidate_current()
    engine.state.pending_decision = None
    engine.state.active_player = "A"
    engine.state.priority_player = "A"
    engine.state.phase = "precombat_main"
    engine.state.step = "main"
    engine.state.stack.clear()
    _install_pinned_db_lookup(engine, db)
    return session


def _place_card(
    engine,
    db: CardDatabase,
    name: str,
    *,
    seat: str,
    zone: str,
    ref: str,
    phased_out: bool = False,
) -> CardInstance:
    rec = db.lookup(name, fuzzy=False)
    assert rec is not None, f"Card not found in pinned DB: {name}"
    oid = f"p124:{ref}"
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=seat,
        controller=seat,
        zone=zone,
        zone_timestamp=engine._next_zone_timestamp(),
        phased_out=phased_out,
        known_to=list(engine.seats) if zone in {"battlefield", "graveyard", "exile"} else [seat],
        revealed_to=list(engine.seats) if zone == "battlefield" else [],
    )
    engine.state.cards[oid] = card
    if zone != "stack":
        engine.state.players[seat].zones[zone].append(oid)
    return card


def _enqueued_triggers(engine, semantic_key: str) -> list[dict]:
    found: list[dict] = []
    for item in engine.state.stack:
        if item.semantic_key == semantic_key:
            found.append(item.to_dict())
    for batch in getattr(engine.state, "pending_trigger_batches", ()):
        for group in getattr(batch, "groups", ()):
            for row in getattr(group, "items", ()):
                tpl = thaw_json(getattr(row, "payload", None) or getattr(row, "stack_template", None) or {})
                if tpl.get("semantic_key") == semantic_key:
                    found.append(tpl)
    return found


def _storm_triggers(engine):
    program, = (p for p in engine.semantics.programs_for_oracle(POSSIBILITY_STORM_ORACLE_ID) if is_closed(p))
    if not engine.semantic_program_is_current_trusted(program):
        raise AssertionError("Storm requires its current registered hand-cast trigger")
    return _enqueued_triggers(engine, program.key)


def _empty_costs() -> _AdditionalCostCommit:
    return _AdditionalCostCommit([], [], {}, {}, [], [])


def _fund_mana_cost(pool: dict[str, int], mana_cost: str) -> None:
    tok = ""
    inside = False
    for ch in mana_cost:
        if ch == "{":
            inside = True
            tok = ""
        elif ch == "}":
            inside = False
            up = tok.upper()
            if up.isdigit():
                pool["C"] = pool.get("C", 0) + int(up)
            elif up in {"W", "U", "B", "R", "G", "C"}:
                pool[up] = pool.get(up, 0) + 1
        elif inside:
            tok += ch


def _simple_duel_cast_proposal(engine, seat: str):
    state = engine.state
    state.active_player = seat
    state.phase = "precombat_main"
    state.step = "main"
    state.stack.clear()
    player = state.players[seat]
    chosen = None
    for oid in list(player.zones["hand"]) + list(player.zones["library"]):
        card = state.cards[oid]
        rec = engine.card_record(card)
        tline = (rec.type_line or "").casefold()
        if "land" in tline or "creature" not in tline:
            continue
        if rec.mana_cost and "{" in rec.mana_cost and "X" not in rec.mana_cost.upper():
            chosen = card
            break
    assert chosen is not None
    if chosen.zone != "hand":
        engine._remove_from_zone(chosen)
        chosen.zone = "hand"
        player.zones["hand"].append(chosen.object_id)
    _fund_mana_cost(player.mana_pool, engine.card_record(chosen).mana_cost)
    proposal = build_cast_proposal(
        engine,
        CastProposalRequest(actor=seat, card_ref=chosen.ref, zones=("hand",)),
    )
    return chosen, proposal


def _make_battlefield_source(engine, seat: str):
    oid = engine.state.players[seat].zones["library"][0]
    card = engine.state.cards[oid]
    engine.move_card(card.object_id, "battlefield", controller=seat, log=False)
    card.phased_out = False
    return card


def _miracle_opp(card, *, event_id: str, turn_sequence: int, library_size: int) -> MiracleDrawOpportunity:
    return MiracleDrawOpportunity.capture(
        card,
        event_id=event_id,
        drawer="A",
        program_key=f"test:{event_id}",
        cost=FixedMiracleCost.from_cost_text("{W}"),
        turn_sequence=turn_sequence,
        turn_anchor=f"turn:{turn_sequence}",
        library_size=library_size,
        draw_ordinal=1,
    )


class RegisteredHandCastPrefixTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.rules.capabilities import load_default_capability_registry
        cls.db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Storm", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _cast_into_storm(self, *, second=False, hit="Hill Giant"):
        from quorune.preflight import semantic_preflight
        name = "Possibility Storm"
        row, = semantic_preflight(self.db, DeckDefinition(name, [DeckEntry(name)], []))["cards"]
        self.assertEqual("fully_playable", row["status"], row)
        self.assertTrue(row["card_program_strict_capability_ready"])
        game = self.session(301003)
        source = self.add(game.engine, name, seat="B", ref="storm-b")
        self.assert_closed(game, source)
        if second:
            self.add(game.engine, name, seat="C", ref="storm-c")
        original = self.add(game.engine, "Grizzly Bears", zone="hand", ref="original")
        tail = self.add(game.engine, "Walking Corpse", zone="library", ref="secret-tail")
        match = self.add(game.engine, hit, zone="library", ref="match-card")
        miss = self.add(game.engine, "Mountain", zone="library", ref="miss-card")
        for card in (tail, match, miss):
            card.known_to = []
            card.revealed_to = []
        scenario.prepare_checkpoint(self, game, mana={"G": 1, "C": 1})
        self.cast_for(game, "A", original)
        self.assertEqual(2 if second else 1, sum(item.kind == "triggered_ability" for item in game.state.stack))
        decision = self.resolve(game)
        self.assertEqual(("selection.exile_cast", ["A"]), (decision.kind, decision.actors))
        self.assertEqual(["exile"] * 3, [game.state.cards[c.object_id].zone for c in (original, miss, match)])
        self.assertEqual(match.ref, game.packet("pilot:A", full=True)["decision"]["ctx"]["card"])
        for viewer in ("pilot:B", "spectator"):
            self.assertNotIn(tail.ref, json.dumps(game.packet(viewer, full=True)))
        return game, original, miss, match, tail

    def test_other_players_hand_cast_offers_only_caster_and_bottoms_prefix(self):
        game, original, miss, match, tail = self._cast_into_storm()
        game = self.replay(game, load=True)
        for pilot, extra in (("B", {}), ("A", {"card": miss.ref}), ("A", {"x": 1}),
                             ("A", {"cost_option": "overload"})):
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:" + pilot, {"action_id": "cast", **extra}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "cast"})
        self.assertEqual([match.object_id], [item.card_object_id for item in game.state.stack])
        library = game.state.players["A"].zones["library"]
        self.assertCountEqual([original.object_id, miss.object_id], library[:2])
        self.assertEqual(tail.object_id, library[-1])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[match.object_id].zone)
        self.replay(game, load=True)

    def test_second_source_uses_original_types_after_first_decline(self):
        rulings = self.db.rulings(self.db.lookup("Possibility Storm"))
        self.assertTrue(any("another Possibility Storm already exiled it" in r.comment for r in rulings))
        game, original, miss, match, tail = self._cast_into_storm(second=True)
        first = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "decline"})
        library = game.state.players["A"].zones["library"]
        self.assertCountEqual([original.object_id, miss.object_id, match.object_id], library[:3])
        self.assertEqual("selection.exile_cast", self.resolve(game).kind)
        self.assertEqual(tail.ref, game.packet("pilot:A", full=True)["decision"]["ctx"]["card"])
        game = self.replay(game, load=True)
        second = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "decline"})
        self.assertIsNone(self.resolve(game))
        library = game.state.players["A"].zones["library"]
        self.assertEqual(tail.object_id, library[0])
        self.assertCountEqual([original.object_id, miss.object_id, match.object_id], library[1:4])
        self.replay(game, load=True)

    def test_free_x_cast_requires_zero(self):
        game, _, _, match, _ = self._cast_into_storm(hit="Endless One")
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "cast", "x": 1}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "cast", "x": 0})
        self.assertEqual(0, game.state.stack[-1].x_value)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[match.object_id].zone)
        self.replay(game, load=True)

    def test_no_match_returns_original_and_entire_prefix_without_cast(self):
        game = self.session(301005)
        self.add(game.engine, "Possibility Storm", seat="B")
        original = self.add(game.engine, "Grizzly Bears", zone="hand")
        library = game.state.players["A"].zones["library"]
        before = list(library)
        scenario.prepare_checkpoint(self, game, mana={"G": 1, "C": 1})
        self.cast_for(game, "A", original)
        self.assertIsNone(self.resolve(game))
        self.assertCountEqual([*before, original.object_id], game.state.players["A"].zones["library"])
        self.assertFalse(game.state.players["A"].zones["exile"])
        self.replay(game, load=True)


class P1W2CommitHooksE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pinned_db = CardDatabase(PINNED_DB)
        cls.ci_db, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.ci_db.close()

    def _duel(self, seed: int) -> CommanderSession:
        session = CommanderSession.create(
            self.ci_db,
            {"A": self.zimone, "B": self.mishra},
            first_player="A",
            seed=seed,
            config=GameConfig(
                seed=seed,
                profile="commander_duel",
                auto_pass_empty_priority=False,
            ),
        )
        keep_all(session)
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        return session

    def test_p1_24_possibility_storm_live_commit_enqueues_and_resolves_hand_cast(self) -> None:
        session = _make_session(self.pinned_db, 20262401)
        engine = session.engine
        storm = _place_card(engine, self.pinned_db, "Possibility Storm", seat="A", zone="battlefield", ref="PS1")
        self.assertEqual(storm.oracle_id, POSSIBILITY_STORM_ORACLE_ID)
        bears = _place_card(engine, self.pinned_db, "Grizzly Bears", seat="A", zone="hand", ref="GB1")
        hit_creature = _place_card(engine, self.pinned_db, "Hill Giant", seat="A", zone="library", ref="HG1")
        miss_instant = _place_card(engine, self.pinned_db, "Lightning Bolt", seat="A", zone="library", ref="LB1")
        miss_land = _place_card(engine, self.pinned_db, "Mountain", seat="A", zone="library", ref="MT1")
        stay_top = _place_card(engine, self.pinned_db, "Forest", seat="A", zone="library", ref="FR1")
        lib = engine.state.players["A"].zones["library"]
        lib[:] = [stay_top.object_id, hit_creature.object_id, miss_instant.object_id, miss_land.object_id]

        engine.state.players["A"].mana_pool = {"G": 1, "C": 1}
        proposal = build_cast_proposal(
            engine,
            CastProposalRequest(actor="A", card_ref=bears.ref, zones=("hand",)),
        )
        commit_cast(engine, proposal, {})

        ps_trigs = _storm_triggers(engine)
        self.assertEqual(len(ps_trigs), 1)
        trig = ps_trigs[0]
        self.assertEqual(trig["kind"], "triggered_ability")
        self.assertEqual(trig["controller"], "A")
        self.assertEqual(trig["source_object_id"], storm.object_id)
        self.assertEqual(trig["context"]["event"], "spell.cast")
        binding = original_binding(engine, SimpleNamespace(**trig))
        spell_item = next(
            it for it in engine.state.stack if it.kind == "spell" and it.card_object_id == bears.object_id
        )
        self.assertEqual(binding.spell_stack_id, spell_item.stack_id)
        self.assertEqual(binding.spell_object_id, bears.object_id)
        self.assertEqual(binding.spell_logical_object_id, bears.logical_object_id)

        result = resolve_possibility_storm_trigger(engine, binding, choose_cast=True, rng_seed=17)
        self.assertTrue(result.spell_exiled)
        self.assertIsNotNone(result.cast_descriptor)
        self.assertEqual(result.cast_descriptor.card_ref, hit_creature.ref)
        self.assertEqual(result.cast_descriptor.origin, "exile")
        self.assertTrue(result.cast_descriptor.without_paying_mana_cost)
        self.assertFalse(result.cast_descriptor.triggers_possibility_storm)
        self.assertEqual(hit_creature.zone, "exile")
        self.assertEqual(set(result.returned_to_bottom_refs), {bears.ref, miss_instant.ref, miss_land.ref})
        self.assertEqual(lib[-1], stay_top.object_id)

        offer = build_possibility_storm_free_cast_offer(engine, binding, hit_creature, (hit_creature.ref,))
        self.assertIsNotNone(offer)
        self.assertEqual(offer.choice_view("A")["candidate_ref"], hit_creature.ref)
        self.assertEqual(offer.choice_view("B"), {})

    def test_p1_24_possibility_storm_live_commit_skips_non_hand_and_phased_out(self) -> None:
        session = _make_session(self.pinned_db, 20262402)
        engine = session.engine
        storm = _place_card(engine, self.pinned_db, "Possibility Storm", seat="A", zone="battlefield", ref="PS2")
        commander_id = engine.state.players["A"].zones["command"][0]
        commander = engine.state.cards[commander_id]
        engine.state.players["A"].mana_pool = {"W": 1, "C": 4}
        cmd_proposal = build_cast_proposal(
            engine,
            CastProposalRequest(actor="A", card_ref=commander.ref, zones=("command",)),
        )
        commit_cast(engine, cmd_proposal, {})
        self.assertEqual(_storm_triggers(engine), [])

        engine.state.stack.clear()
        storm.phased_out = True
        bears_hand = _place_card(engine, self.pinned_db, "Grizzly Bears", seat="A", zone="hand", ref="GB_PH")
        engine.state.players["A"].mana_pool = {"G": 1, "C": 1}
        hand_proposal = build_cast_proposal(
            engine,
            CastProposalRequest(actor="A", card_ref=bears_hand.ref, zones=("hand",)),
        )
        commit_cast(engine, hand_proposal, {})
        self.assertEqual(_storm_triggers(engine), [])

    def test_p1_24_possibility_storm_live_commit_replay_determinism(self) -> None:
        base_session = _make_session(self.pinned_db, 20262403)
        base_engine = base_session.engine
        _place_card(base_engine, self.pinned_db, "Possibility Storm", seat="A", zone="battlefield", ref="PS3")
        bears = _place_card(base_engine, self.pinned_db, "Grizzly Bears", seat="A", zone="hand", ref="GB3")
        c1 = _place_card(base_engine, self.pinned_db, "Mountain", seat="A", zone="library", ref="C1")
        c2 = _place_card(base_engine, self.pinned_db, "Forest", seat="A", zone="library", ref="C2")
        c3 = _place_card(base_engine, self.pinned_db, "Lightning Bolt", seat="A", zone="library", ref="C3")
        c4 = _place_card(base_engine, self.pinned_db, "Hill Giant", seat="A", zone="library", ref="C4")
        lib = base_engine.state.players["A"].zones["library"]
        for c in (c1, c2, c3, c4):
            lib.remove(c.object_id)
        lib.extend([c4.object_id, c3.object_id, c2.object_id, c1.object_id])
        base_engine.state.players["A"].mana_pool = {"G": 1, "C": 1}
        snapshot_json = json.dumps(base_engine.state.to_dict())

        def _run():
            engine = CommanderEngine(self.pinned_db, GameState.from_dict(json.loads(snapshot_json)), base_engine.semantics)
            engine.permissions.reissue_pending()
            prop = build_cast_proposal(
                engine,
                CastProposalRequest(actor="A", card_ref=bears.ref, zones=("hand",)),
            )
            commit_cast(engine, prop, {})
            trig = _storm_triggers(engine)[0]
            binding = original_binding(engine, SimpleNamespace(**trig))
            res = resolve_possibility_storm_trigger(engine, binding, choose_cast=False, rng_seed=2026)
            return res.returned_to_bottom_refs, authoritative_state_hash(engine.state)

        self.assertEqual(_run(), _run())

    def test_p1_24_memory_vampire_create_spell_item_preserves_marker_across_zone_change(self) -> None:
        session = _make_session(self.pinned_db, 20262404)
        engine = session.engine
        vampire = _place_card(engine, self.pinned_db, "Memory Vampire", seat="A", zone="battlefield", ref="MV1")
        self.assertEqual(vampire.oracle_id, MEMORY_VAMPIRE_ORACLE_ID)
        target_spell = _place_card(engine, self.pinned_db, "Lightning Bolt", seat="B", zone="graveyard", ref="LB_DEF")
        gy_incarnation = target_spell.logical_object_id
        record = engine.card_record(target_spell)
        proposal = SimpleNamespace(
            seat="A",
            origin="graveyard",
            face=record.name,
            type_line=record.type_line,
            semantic_key=None,
            targets=("B",),
            target_groups=(),
            target_snapshots=(),
            cost_option_id="mv-free",
            requirements={},
            tap_cost_refs=(),
            details=freeze_json({}),
        )
        selected_option = {
            MEMORY_VAMPIRE_OPTION_FIELD: {
                "operation": MEMORY_VAMPIRE_OPERATION,
                "source_ref": vampire.ref,
                "source_logical_object_id": vampire.logical_object_id,
                "controller": "A",
                "defending_player": "B",
                "card_object_id": target_spell.object_id,
                "card_ref": target_spell.ref,
                "card_logical_object_id": gy_incarnation,
                "origin": "graveyard",
                "without_paying_mana_cost": True,
                "evidence_paid": MEMORY_VAMPIRE_EVIDENCE_AMOUNT,
            }
        }
        empty_costs = _empty_costs()
        _create_spell_item(
            engine,
            proposal,
            target_spell,
            record,
            None,
            selected_option,
            {},
            {},
            empty_costs,
        )
        self.assertNotEqual(target_spell.logical_object_id, gy_incarnation)
        self.assertIn(MEMORY_VAMPIRE_MARKER_FIELD, target_spell.annotations)
        marker = target_spell.annotations[MEMORY_VAMPIRE_MARKER_FIELD]
        self.assertEqual(marker["evidence_paid"], 9)
        self.assertEqual(marker["source_ref"], vampire.ref)
        self.assertEqual(marker["defending_player"], "B")

        plain_spell = _place_card(engine, self.pinned_db, "Grizzly Bears", seat="A", zone="hand", ref="GB_PLAIN")
        plain_record = engine.card_record(plain_spell)
        plain_proposal = SimpleNamespace(
            seat="A",
            origin="hand",
            face=plain_record.name,
            type_line=plain_record.type_line,
            semantic_key=None,
            targets=(),
            target_groups=(),
            target_snapshots=(),
            cost_option_id="normal",
            requirements={},
            tap_cost_refs=(),
            details=freeze_json({}),
        )
        _create_spell_item(engine, plain_proposal, plain_spell, plain_record, None, {}, {}, {}, empty_costs)
        self.assertNotIn(MEMORY_VAMPIRE_MARKER_FIELD, plain_spell.annotations)

    def test_p1_24_memory_vampire_create_spell_item_fails_closed_on_invalid_options(self) -> None:
        session = _make_session(self.pinned_db, 20262405)
        engine = session.engine
        vampire = _place_card(engine, self.pinned_db, "Memory Vampire", seat="A", zone="battlefield", ref="MV2")
        empty_costs = _empty_costs()

        for case, origin, bad_patch in (
            ("wrong_origin", "hand", {}),
            ("stale_incarnation", "graveyard", {"card_logical_object_id": "stale-id"}),
            ("bad_evidence", "graveyard", {"evidence_paid": 8}),
            ("bad_operation", "graveyard", {"operation": "other_op"}),
        ):
            with self.subTest(case=case):
                card = _place_card(
                    engine,
                    self.pinned_db,
                    "Lightning Bolt",
                    seat="B",
                    zone="graveyard" if origin == "graveyard" else "hand",
                    ref=f"LB_{case}",
                )
                record = engine.card_record(card)
                proposal = SimpleNamespace(
                    seat="A",
                    origin=origin,
                    face=record.name,
                    type_line=record.type_line,
                    semantic_key=None,
                    targets=(),
                    cost_option_id="mv-free",
                    requirements={},
                    tap_cost_refs=(),
                    details=freeze_json({}),
                )
                payload = {
                    "operation": MEMORY_VAMPIRE_OPERATION,
                    "source_ref": vampire.ref,
                    "source_logical_object_id": vampire.logical_object_id,
                    "controller": "A",
                    "defending_player": "B",
                    "card_object_id": card.object_id,
                    "card_ref": card.ref,
                    "card_logical_object_id": card.logical_object_id,
                    "origin": "graveyard",
                    "without_paying_mana_cost": True,
                    "evidence_paid": MEMORY_VAMPIRE_EVIDENCE_AMOUNT,
                    **bad_patch,
                }
                with self.assertRaises(GameRuleError):
                    _create_spell_item(
                        engine,
                        proposal,
                        card,
                        record,
                        None,
                        {MEMORY_VAMPIRE_OPTION_FIELD: payload},
                        {},
                        {},
                        empty_costs,
                    )
                self.assertNotIn(MEMORY_VAMPIRE_MARKER_FIELD, card.annotations)

    def test_p1_24_miracle_only_deferred_draw_clears_revealed_to_after_dispatch(self) -> None:
        session = self._duel(20262406)
        engine = session.engine
        _spell, proposal = _simple_duel_cast_proposal(engine, "A")
        top_card = engine.state.cards[engine.state.players["A"].zones["library"][-1]]
        miracle = _miracle_opp(
            top_card,
            event_id="draw:p124:miracle-only",
            turn_sequence=engine.state.turn_sequence,
            library_size=len(engine.state.players["A"].zones["library"]),
        )
        dispatched: list[str] = []
        orig_dispatch = engine._dispatch_semantic_event
        orig_pay = engine._pay_for_cost

        def spy_dispatch(event, context, **kwargs):
            dispatched.append(event)
            return orig_dispatch(event, context, **kwargs)

        def spy_pay(*args, **kwargs):
            req = DrawEventRequest(
                event_id="draw:p124:miracle-only",
                player="A",
                reason="p124-miracle-only",
                library_size=len(engine.state.players["A"].zones["library"]),
            )
            prepared = prepare_draw_event(req, apnap_order=engine.apnap_order())
            commit_prepared_draw_result(engine, prepared, miracle=miracle)
            return orig_pay(*args, **kwargs)

        with (
            mock.patch("quorune.drawing.miracle_discovery.discover_miracle_draw", return_value=miracle),
            mock.patch.object(engine, "_dispatch_semantic_event", side_effect=spy_dispatch),
            mock.patch.object(engine, "_pay_for_cost", side_effect=spy_pay),
        ):
            commit_cast(engine, proposal, {})

        miracle_event = MIRACLE_TRIGGER_EVENT.removesuffix(".self")
        self.assertIn(miracle_event, dispatched)
        self.assertFalse(top_card.face_down)
        self.assertNotIn(PROCESS_DRAW_HOLD_ANNOTATION, top_card.annotations)
        self.assertEqual([], top_card.revealed_to)

    def test_p1_24_miracle_with_source_reveal_and_plain_source_reveal_preserve_revealed_to(self) -> None:
        for with_miracle, seed in ((True, 20262407), (False, 20262408)):
            with self.subTest(with_miracle=with_miracle):
                session = self._duel(seed)
                engine = session.engine
                source = _make_battlefield_source(engine, "A")
                _spell, proposal = _simple_duel_cast_proposal(engine, "A")
                top_card = engine.state.cards[engine.state.players["A"].zones["library"][-1]]
                miracle = (
                    _miracle_opp(
                        top_card,
                        event_id=f"draw:p124:src:{seed}",
                        turn_sequence=engine.state.turn_sequence,
                        library_size=len(engine.state.players["A"].zones["library"]),
                    )
                    if with_miracle
                    else None
                )
                src_action = RevealDrawnCardBySource(
                    source_object_id=source.object_id,
                    source_ref=source.ref,
                    source_logical_object_id=source.logical_object_id,
                    source_zone_change_counter=source.zone_change_counter,
                )
                dispatched: list[str] = []
                orig_dispatch = engine._dispatch_semantic_event
                orig_pay = engine._pay_for_cost

                def spy_dispatch(event, context, **kwargs):
                    dispatched.append(event)
                    return orig_dispatch(event, context, **kwargs)

                def spy_pay(*args, **kwargs):
                    req = DrawEventRequest(
                        event_id=f"draw:p124:src:{seed}",
                        player="A",
                        reason="p124-source-reveal",
                        library_size=len(engine.state.players["A"].zones["library"]),
                        post_draw_actions=(src_action,),
                    )
                    prepared = prepare_draw_event(req, apnap_order=engine.apnap_order())
                    commit_prepared_draw_result(engine, prepared, miracle=miracle)
                    return orig_pay(*args, **kwargs)

                with (
                    mock.patch("quorune.drawing.miracle_discovery.discover_miracle_draw", return_value=miracle),
                    mock.patch.object(engine, "_dispatch_semantic_event", side_effect=spy_dispatch),
                    mock.patch.object(engine, "_pay_for_cost", side_effect=spy_pay),
                ):
                    commit_cast(engine, proposal, {})

                self.assertIn("card.draw.revealed_by_source", dispatched)
                self.assertFalse(top_card.face_down)
                self.assertNotIn(PROCESS_DRAW_HOLD_ANNOTATION, top_card.annotations)
                self.assertEqual(["A", "B"], top_card.revealed_to)

    def test_p1_24_miracle_only_deferred_draw_reversal_suppresses_and_clears(self) -> None:
        session = self._duel(20262409)
        engine = session.engine
        _spell, proposal = _simple_duel_cast_proposal(engine, "A")
        top_card = engine.state.cards[engine.state.players["A"].zones["library"][-1]]
        miracle = _miracle_opp(
            top_card,
            event_id="draw:p124:miracle-rev",
            turn_sequence=engine.state.turn_sequence,
            library_size=len(engine.state.players["A"].zones["library"]),
        )
        dispatched: list[str] = []
        orig_dispatch = engine._dispatch_semantic_event

        def spy_dispatch(event, context, **kwargs):
            dispatched.append(event)
            return orig_dispatch(event, context, **kwargs)

        def fail_pay(*_args, **_kwargs):
            req = DrawEventRequest(
                event_id="draw:p124:miracle-rev",
                player="A",
                reason="p124-miracle-rev",
                library_size=len(engine.state.players["A"].zones["library"]),
            )
            prepared = prepare_draw_event(req, apnap_order=engine.apnap_order())
            commit_prepared_draw_result(engine, prepared, miracle=miracle)
            self.assertIsNotNone(active_process_draw_hold())
            raise CastProposalError("Simulated reversal", reason="mana_unpayable")

        with (
            mock.patch("quorune.drawing.miracle_discovery.discover_miracle_draw", return_value=miracle),
            mock.patch.object(engine, "_dispatch_semantic_event", side_effect=spy_dispatch),
            mock.patch.object(engine, "_pay_for_cost", side_effect=fail_pay),
        ):
            with self.assertRaises(CastProposalError):
                commit_cast(engine, proposal, {})

        self.assertNotIn(MIRACLE_TRIGGER_EVENT.removesuffix(".self"), dispatched)
        self.assertEqual([], top_card.revealed_to)
        self.assertFalse(top_card.face_down)

    def test_p1_24_reveal_drawn_card_without_deferred_event_preserves_revealed_to(self) -> None:
        session = self._duel(20262410)
        engine = session.engine
        _spell, proposal = _simple_duel_cast_proposal(engine, "A")
        top_card = engine.state.cards[engine.state.players["A"].zones["library"][-1]]
        orig_pay = engine._pay_for_cost

        def spy_pay(*args, **kwargs):
            req = DrawEventRequest(
                event_id="draw:p124:post-reveal",
                player="A",
                reason="p124-post-reveal",
                library_size=len(engine.state.players["A"].zones["library"]),
                post_draw_actions=(RevealDrawnCard(),),
            )
            prepared = prepare_draw_event(req, apnap_order=engine.apnap_order())
            commit_prepared_draw_result(engine, prepared)
            return orig_pay(*args, **kwargs)

        with mock.patch.object(engine, "_pay_for_cost", side_effect=spy_pay):
            commit_cast(engine, proposal, {})

        self.assertFalse(top_card.face_down)
        self.assertNotIn(PROCESS_DRAW_HOLD_ANNOTATION, top_card.annotations)
        self.assertEqual(["A", "B"], top_card.revealed_to)

    def test_p1_24_unbound_flourishing_live_commit_enqueues_double_x_and_doubles_item(self) -> None:
        session = _make_session(self.pinned_db, 20262411)
        engine = session.engine
        _place_card(engine, self.pinned_db, UNBOUND_NAME, seat="A", zone="battlefield", ref="UF_SMOKE")
        endless = _place_card(engine, self.pinned_db, "Endless One", seat="A", zone="hand", ref="EO_SMOKE")
        engine.state.players["A"].mana_pool = {"C": 3}
        prop = build_cast_proposal(
            engine,
            CastProposalRequest(
                actor="A",
                card_ref=endless.ref,
                zones=("hand",),
                x_value=3,
                submission=freeze_json({"x": 3}),
            ),
        )
        commit_cast(engine, prop, {"x": 3})
        trigs = _enqueued_triggers(engine, f"{UNBOUND_MECHANIC}:double_x")
        self.assertEqual(len(trigs), 1)
        self.assertEqual(trigs[0]["context"]["op"], DOUBLE_X_OPERATION)
        spell_item = next(
            it for it in engine.state.stack if it.kind == "spell" and it.card_object_id == endless.object_id
        )
        self.assertEqual(spell_item.x_value, 3)
        self.assertEqual(apply_unbound_flourishing_double_x(spell_item, copies=1), 6)
        self.assertEqual(spell_item.x_value, 6)


if __name__ == "__main__":
    unittest.main()
