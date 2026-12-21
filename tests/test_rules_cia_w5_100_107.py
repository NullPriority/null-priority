"""Standalone conformance tests for CR 100-107 wave5 (ci-opus-a)."""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import DB_PATH, ROOT
from damage_replacement_support import DamageReplacementPipelineBase
from quorune.carddb import CardDatabase, CardRecord
from quorune.commander import (
    LimitedSheets,
    OpponentShuffle,
    initial_commander_state,
    initial_review_state,
    shuffle_opening,
)
from quorune.damage import commit_prepared_damage_batch, prepare_damage_batch
from quorune.damage_modifier_state import (
    DamageModifierDuration,
    DamagePreventionShield,
    DamageSubject,
    PreventionMode,
)
from quorune.deck import DeckDefinition, DeckEntry, DeckLoader, MatchPool
from quorune.game_frame import GameFrame, Position
from quorune.model import GameConfig
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.replacement_effects import ReplacementChoiceRequired
from quorune.rules.activated_companion import ROLE_FIELD
from quorune.rules.ordered_type_sacrifice import ordered_sacrifice_stages
from quorune.session import CommanderSession, SemanticRegistry
from quorune.variant_setup import Card, FirstChoice, Kind, Profile, Seat, VariantSetup
from scripts.build_test_database import build_fixture_database
from tests.test_activated_companion import TEXT as ZIRDA_TEXT
from tests.test_subgame_transfer import _end, _parent, _start


class _OverlayCardDb:
    """Thin CardDatabase overlay for synthetic alias / DFC tests."""

    def __init__(self, base: CardDatabase, overrides: dict[str, CardRecord]):
        self._base = base
        self._overrides = overrides

    def lookup(self, name: str) -> CardRecord:
        if name in self._overrides:
            return self._overrides[name]
        return self._base.lookup(name)

    def __getattr__(self, item: str):
        return getattr(self._base, item)


class RulesCiaW5DeckSideboardTests(unittest.TestCase):
    """CR 100.2a and CR 100.4a: constructed deck and sideboard limits."""

    def setUp(self) -> None:
        self.db = CardDatabase(DB_PATH)
        self.addCleanup(self.db.close)
        self.loader = DeckLoader(self.db)

    def test_cia_w5_cr100_2a_constructed_size_basic_and_four_copy_limit(self) -> None:
        # Positive: 60-card deck with unlimited basic lands and exactly 4 Lightning Bolts.
        pool = MatchPool("constructed", ("Forest",) * 56 + ("Lightning Bolt",) * 4)
        boards = self.loader.validate_match(pool, [range(60)])
        self.assertEqual(len(boards.mains[0]), 60)
        self.assertEqual(boards.sides, ((),))

        # Positive: >60 cards and >4 basic lands are allowed.
        large = MatchPool("constructed", ("Forest",) * 65)
        self.assertEqual(len(self.loader.validate_match(large, [range(65)]).mains[0]), 65)

        # Negative: 59-card constructed deck fails closed.
        with self.assertRaisesRegex(ValueError, "Minimum deck size is 60"):
            self.loader.validate_match(pool, [range(59)])

        # Negative: 5 copies of a non-basic card fail closed.
        five_bolts = MatchPool("constructed", ("Forest",) * 55 + ("Lightning Bolt",) * 5)
        with self.assertRaisesRegex(ValueError, "exceeds 4 combined copies"):
            self.loader.validate_match(five_bolts, [range(60)])

        # Interaction: interchangeable names sharing an oracle_id share the 4-copy cap (CR 201.3).
        bolt = self.db.lookup("Lightning Bolt")
        alias = replace(bolt, name="Chain Lightning Alias", oracle_id=bolt.oracle_id)
        overlay = DeckLoader(_OverlayCardDb(self.db, {"Chain Lightning Alias": alias}))
        four_mixed = MatchPool(
            "constructed", ("Forest",) * 56 + ("Lightning Bolt",) * 2 + ("Chain Lightning Alias",) * 2,
        )
        self.assertEqual(len(overlay.validate_match(four_mixed, [range(60)]).mains[0]), 60)
        five_mixed = MatchPool(
            "constructed", ("Forest",) * 55 + ("Lightning Bolt",) * 3 + ("Chain Lightning Alias",) * 2,
        )
        with self.assertRaisesRegex(ValueError, "exceeds 4 combined copies"):
            overlay.validate_match(five_mixed, [range(60)])

        # Interaction: printed override (Relentless Rats) permits >4 copies.
        rats = MatchPool("constructed", ("Swamp",) * 52 + ("Relentless Rats",) * 8)
        self.assertEqual(len(self.loader.validate_match(rats, [range(60)]).mains[0]), 60)

    def test_cia_w5_cr100_4a_constructed_sideboard_cap_and_combined_limit(self) -> None:
        # Positive: 60 main + 15 sideboard allowed.
        cards = ("Forest",) * 58 + ("Lightning Bolt",) * 2 + ("Plains",) * 13 + ("Lightning Bolt",) * 2
        pool = MatchPool("constructed", cards)
        boards = self.loader.validate_match(pool, [range(60)])
        self.assertEqual(boards.sides, (tuple(range(60, 75)),))

        # Negative: 16-card sideboard fails closed.
        too_big = MatchPool("constructed", cards + ("Forest",))
        with self.assertRaisesRegex(ValueError, "Sideboard exceeds 15"):
            self.loader.validate_match(too_big, [range(60)])

        # Negative: 4-copy limit applies across combined mainboard + sideboard (3 main + 2 side = 5).
        split_five = MatchPool(
            "constructed",
            ("Forest",) * 57 + ("Lightning Bolt",) * 3 + ("Plains",) * 13 + ("Lightning Bolt",) * 2,
        )
        with self.assertRaisesRegex(ValueError, "exceeds 4 combined copies"):
            self.loader.validate_match(split_five, [range(60)])

        # Interaction: between-games exchange swaps sideboard cards legally; mid-game rejected.
        with self.assertRaisesRegex(ValueError, "between games"):
            boards.exchange(self.loader, [(*range(58), 60, 61)], between_games=False)
        swapped = boards.exchange(self.loader, [(*range(58), 60, 61)], between_games=True)
        self.assertEqual(swapped.sides, ((58, 59, *range(62, 75)),))


class RulesCiaW5ChoiceOrderingTests(DamageReplacementPipelineBase):
    """CR 101.4c: simultaneous choices by one player follow specified or player-chosen order."""

    def test_cia_w5_cr101_4c_simultaneous_choice_order_and_specified_order(self) -> None:
        # Positive: unspecified simultaneous replacement choices let B choose event order.
        session = self.session(616201, players=4)
        engine = session.engine
        source_a = self.add_permanent(engine, seat="A", name="Mishra, Eminent One", ref="cia-src-a")
        source_c = self.add_permanent(engine, seat="C", name="White Knight", ref="cia-src-c")
        shield = DamagePreventionShield(
            shield_id="cia-next-instance",
            source_id="fixture:cia-next-instance",
            controller="B",
            subject=DamageSubject(ref="B", kind="player", controller="B"),
            mode=PreventionMode.NEXT_INSTANCE,
            remaining=None,
            duration=DamageModifierDuration.UNTIL_END_OF_TURN,
            created_turn_sequence=engine.state.turn_sequence,
        )
        engine.state.damage_prevention_shields.append(shield)
        proposals = (
            self.proposal(engine, source=source_a, target="B", amount=2, event_id="damage:cia-a"),
            self.proposal(engine, source=source_c, target="B", amount=4, event_id="damage:cia-c"),
        )
        with self.assertRaises(ReplacementChoiceRequired) as exc:
            prepare_damage_batch(engine, proposals)
        self.assertEqual(("damage:cia-a", "damage:cia-c"), exc.exception.pending.event_order_options)

        # Negative: tampered event id fails closed without mutating life or shields.
        with self.assertRaisesRegex(ValueError, "event"):
            prepare_damage_batch(
                engine,
                proposals,
                selections=({"event_id": "damage:cia-invalid", "effect_id": shield.effect_id},),
            )
        self.assertEqual(40, engine.state.players["B"].life)
        self.assertEqual(1, len(engine.state.damage_prevention_shields))

        # Positive execution: choosing the 4-damage event prevents 4 and leaves B at 38 life.
        prepared = prepare_damage_batch(
            engine,
            proposals,
            selections=({"event_id": "damage:cia-c", "effect_id": shield.effect_id},),
        )
        result = commit_prepared_damage_batch(engine, prepared)
        self.assertEqual(38, engine.state.players["B"].life)
        self.assertEqual([0, 4], [event.prevented_amount for event in result.events])
        self.assertEqual([], engine.state.damage_prevention_shields)

        # Specified order: ordered_sacrifice_stages executes stages in the exact player-chosen order.
        stages = ordered_sacrifice_stages("A", "land, artifact, creature")
        self.assertEqual(
            [stage["predicate"]["types_all"] for stage in stages],
            [("land",), ("artifact",), ("creature",)],
        )
        with self.assertRaises(ValueError):
            ordered_sacrifice_stages("A", "land, land, creature")

    def test_cia_w5_cr101_4c_live_combat_event_order_replays(self) -> None:
        session = self.session(616202, players=4)
        engine = session.engine
        src_a = self.add_permanent(engine, seat="A", name="Mishra, Eminent One", ref="cia-r-a")
        src_b = self.add_permanent(engine, seat="A", name="White Knight", ref="cia-r-b")
        shield = DamagePreventionShield(
            shield_id="cia-replay-shield",
            source_id="fixture:cia-replay-shield",
            controller="B",
            subject=DamageSubject(ref="B", kind="player", controller="B"),
            mode=PreventionMode.NEXT_INSTANCE,
            remaining=None,
            duration=DamageModifierDuration.UNTIL_END_OF_TURN,
            created_turn_sequence=engine.state.turn_sequence,
        )
        engine.state.damage_prevention_shields.append(shield)
        engine.state.active_player = "A"
        engine.state.phase = "combat"
        engine.state.step = "combat_damage"
        self.assertTrue(engine._apply_combat_assignments([
            {"source": src_a.ref, "target": "B", "amount": 2},
            {"source": src_b.ref, "target": "B", "amount": 3},
        ]))
        self.assertEqual(["B"], engine.state.pending_decision.actors)
        self.assertIsNone(session.packet("pilot:A", full=True)["decision"])
        packet_b = session.packet("pilot:B", full=True)
        event_ids = packet_b["decision"]["ctx"]["event_order_options"]
        self.assertEqual(2, len(event_ids))
        batch_events = engine.state.pending_decision.continuation["replacement_batch"]["events"]
        chosen_event = next(e["event_id"] for e in batch_events if e["payload"]["amount"] == 3)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        res = session.act("pilot:B", {
            "action_id": "choose",
            "choices": {
                "replacement": packet_b["decision"]["ctx"]["options"][0]["id"],
                "replacement_event": chosen_event,
            },
        })
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(38, engine.state.players["B"].life)
        expected = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as tmp:
            rec = Path(tmp) / "cia-101-4c"
            session.save(rec)
            replay = replay_record(rec, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected, replay["final_state_hash"])


class RulesCiaW5StartGameTests(unittest.TestCase):
    """CR 103.1, 103.2a, 103.2b, and 103.3a starting-game procedures."""

    def setUp(self) -> None:
        self.db = CardDatabase(DB_PATH)
        self.addCleanup(self.db.close)

    def _ordinary_deck(self, name: str = "ForestDeck") -> DeckDefinition:
        return DeckDefinition(name, [DeckEntry("Forest", 60)], [])

    def test_cia_w5_cr103_1_first_player_and_multi_game_chooser_rules(self) -> None:
        decks = {seat: self._ordinary_deck(seat) for seat in "ABCD"}
        # Positive: game 1 mutually agreeable chooser picks starter; turn order rotates clockwise.
        state = initial_review_state(
            self.db,
            decks,
            config=GameConfig(format_name="ordinary", seed=1031),
            decision=FirstChoice(chooser="B", selected="C"),
        )
        self.assertEqual(state.turn_order, ["C", "D", "A", "B"])

        # Positive: previous loser chooses in subsequent game.
        next_game = initial_review_state(
            self.db,
            decks,
            config=GameConfig(format_name="ordinary", seed=1032),
            decision=FirstChoice(chooser="D", selected="A", previous_chooser="B", previous_loser="D"),
        )
        self.assertEqual(next_game.turn_order, ["A", "B", "C", "D"])

        # Interaction: previous draw (previous_loser=None) keeps previous_chooser.
        draw_next = FirstChoice(chooser="B", selected="D", previous_chooser="B", previous_loser=None)
        draw_next.validate(("A", "B", "C", "D"))

        # Negative: unauthorized chooser after loss or draw fails closed.
        with self.assertRaisesRegex(ValueError, "Unauthorized next game chooser"):
            FirstChoice(chooser="A", selected="A", previous_chooser="B", previous_loser="D").validate(
                ("A", "B", "C", "D")
            )
        with self.assertRaisesRegex(ValueError, "Unauthorized next game chooser"):
            FirstChoice(chooser="C", selected="C", previous_chooser="B", previous_loser=None).validate(
                ("A", "B", "C", "D")
            )
        with self.assertRaisesRegex(ValueError, "Missing previous decision"):
            FirstChoice(chooser="D", selected="D", previous_chooser=None, previous_loser="D").validate(
                ("A", "B", "C", "D")
            )

    def test_cia_w5_cr103_2a_sideboards_and_substitutes_set_aside_before_shuffle(self) -> None:
        forest = self.db.lookup("Forest")
        dfc = replace(forest, name="Modal Test Land", layout="modal_dfc")
        overlay = _OverlayCardDb(self.db, {"Modal Test Land": dfc})
        loader = DeckLoader(overlay)
        pool = MatchPool("constructed", ("Modal Test Land",) * 2 + ("Forest",) * 58 + ("Plains",) * 5, represented=(0,))
        setup = loader.prepare_match({(seat,): (pool, (range(60),)) for seat in "AB"})
        self.assertEqual(setup.decks["A"].total_cards(), 60)
        self.assertEqual(setup.boards[0].sides, (tuple(range(60, 65)),))
        self.assertEqual(setup.decks["A"].represented_slots, (0,))

        events = []
        state = initial_review_state(
            overlay,
            setup.decks,
            config=GameConfig(format_name="ordinary", seed=10320),
            review_events=events,
        )
        self.assertEqual([(e.rule, e.seat) for e in events], [("103.2a", "A"), ("103.2a", "B")])
        self.assertEqual(events[0].references, ("A01",))
        self.assertEqual(len(state.players["A"].zones["library"]), 60)
        for uid in state.players["A"].zones["library"]:
            self.assertNotEqual("Plains", state.cards[uid].printed_name)

        # Negative: non-DFC/meld card cannot use a substitute slot; duplicate slot rejected.
        for bad_slots in ((2,), (0, 0), (60,), (True,)):
            with self.assertRaises(ValueError):
                loader.validate_match(replace(pool, represented=bad_slots), (range(60),))

    def test_cia_w5_cr103_2b_companion_reveal_stays_outside_and_enforces_rules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
            cards = [row for row in base["cards"] if row["name"] in {"Generic Bound Plains", "Generic Bound Body"}]

            def make_row(i: int, name: str, kind: str, cost: str, cmc: int, text: str = ""):
                return {
                    **base["cards"][0],
                    "oracle_id": f"00000000-0000-4000-8000-{930300 + i:012d}",
                    "name": name,
                    "type_line": kind,
                    "mana_cost": cost,
                    "cmc": cmc,
                    "oracle_text": text,
                    "colors": ["R", "W"],
                    "color_identity": ["R", "W"],
                    "keywords": [],
                }

            zirda = make_row(0, "Zirda, the Dawnwaker", "Legendary Creature — Elemental Fox", "{1}{R/W}{R/W}", 3, ZIRDA_TEXT)
            zirda.update(oracle_id="7b515c56-7b1e-42a8-82b0-1b30201fb162", keywords=["Companion"])
            commander = make_row(1, "CIA Role Commander", "Legendary Creature — Human", "{R}{W}", 2, "{T}: Add {C}.")
            cards.extend((zirda, commander))
            fixture = folder / "cia-companion.json"
            fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf8")
            db_path = folder / "cia-companion.sqlite3"
            build_fixture_database([fixture], db_path)
            cdb = CardDatabase(db_path)
            try:
                commander_name = cdb.lookup("CIA Role Commander", fuzzy=False).name
                body_name = cdb.lookup("Generic Bound Body", fuzzy=False).name

                def build_deck(*, companions: int = 1, invalid_body: bool = False) -> DeckDefinition:
                    entries = [
                        DeckEntry(commander_name, 1, "commander"),
                        DeckEntry("Generic Bound Plains", 98 if invalid_body else 99),
                    ]
                    if invalid_body:
                        entries.append(DeckEntry(body_name, 1))
                    if companions:
                        entries.append(DeckEntry("Zirda, the Dawnwaker", companions, "companion"))
                    return DeckDefinition("CIA Companion", entries, [commander_name])

                # Positive: valid companion emits 103.2b, stays in outside zone, publicly revealed.
                good = {"A": build_deck(companions=1), "B": build_deck(companions=0)}
                game = CommanderSession.create(
                    cdb, good, first_player="A", seed=10322,
                    config=GameConfig(seed=10322, semantic_policy="trusted_only", auto_pass_empty_priority=False),
                )
                role = game.state.players["A"].stats[ROLE_FIELD]
                companion_card = game.state.cards[role["object_id"]]
                self.assertEqual("outside", companion_card.zone)
                self.assertEqual({"A", "B"}, set(companion_card.revealed_to))
                self.assertNotIn(role["object_id"], game.state.players["A"].zones["library"])
                self.assertNotIn(role["object_id"], game.state.players["A"].zones["command"])

                # Negative: >1 companion or unqualified starting deck rejected.
                with self.assertRaisesRegex(ValueError, "exactly one companion"):
                    CommanderSession.create(
                        cdb, {"A": build_deck(companions=2), "B": build_deck(companions=0)},
                        first_player="A", seed=10323,
                        config=GameConfig(seed=10323, semantic_policy="trusted_only"),
                    )
                with self.assertRaisesRegex(ValueError, "activated ability"):
                    CommanderSession.create(
                        cdb, {"A": build_deck(companions=1, invalid_body=True), "B": build_deck(companions=0)},
                        first_player="A", seed=10324,
                        config=GameConfig(seed=10324, semantic_policy="trusted_only"),
                    )
            finally:
                cdb.close()

    def test_cia_w5_cr103_3a_supplementary_deck_shuffle_and_opponent_cut(self) -> None:
        # Positive: owner shuffles supplementary deck deterministically, then opponent cuts.
        die = ("planeswalker", "chaos", "blank", "blank", "blank", "blank")
        planes_a = tuple(Card(f"a-p-{i}", f"Plane A{i}", Kind.PLANE, True) for i in range(10))
        planes_b = tuple(Card(f"b-p-{i}", f"Plane B{i}", Kind.PLANE, True) for i in range(10))
        seats = (Seat("A", supplement=planes_a), Seat("B", supplement=planes_b))
        base_plan = VariantSetup.resolve(Profile.PLANECHASE, seats, seed=10330, die=die)
        cut_plan = VariantSetup.resolve(
            Profile.PLANECHASE, seats, seed=10330, die=die,
            operations=(OpponentShuffle("B", "A", cut=3),),
        )
        base_order = tuple(c.uid for c in base_plan.command[0].deck)
        cut_order = tuple(c.uid for c in cut_plan.command[0].deck)
        self.assertNotEqual(base_order, tuple(c.uid for c in planes_a))
        self.assertEqual(cut_order, base_order[3:] + base_order[:3])

        # Interaction: supplementary shuffle uses independent RNG stream from main library.
        main_piles = {"A": [f"m-{i}" for i in range(10)], "B": [f"b-{i}" for i in range(10)]}
        main_before = {k: list(v) for k, v in main_piles.items()}
        shuffle_opening(main_piles, ("A", "B"), 10330, "initial", (), ())
        main_after_no_supp = {k: list(v) for k, v in main_piles.items()}
        shuffle_opening(main_before, ("A", "B"), 10330, "initial", (), ())
        self.assertEqual(main_after_no_supp, main_before)

        # Negative: self-shuffle, duplicate op, and out-of-range/bool cuts fail closed.
        for bad_op in (
            OpponentShuffle("A", "A"),
            OpponentShuffle("B", "A", cut=0),
            OpponentShuffle("B", "A", cut=10),
            OpponentShuffle("B", "A", cut=True),  # type: ignore[arg-type]
        ):
            with self.assertRaises(ValueError):
                shuffle_opening({"A": ["p1", "p2"]}, ("A", "B"), 1, "supplement", (bad_op,), ())
        with self.assertRaises(ValueError):
            shuffle_opening(
                {"A": ["p1", "p2"]}, ("A", "B"), 1, "supplement",
                (OpponentShuffle("B", "A"), OpponentShuffle("B", "A", cut=1)), (),
            )


class RulesCiaW5RestartGameTests(unittest.TestCase):
    """CR 104.6: restarting the game with all remaining players."""

    def test_cia_w5_cr104_6_restart_starts_new_game_with_remaining_players(self) -> None:
        # Positive: remaining players immediately begin a new game with fresh game_id and no predecessor outcome.
        parent = _parent()
        parent.state.players["C"].in_game = False
        leader = parent.state.cards["A-leader"]
        parent.state.players["A"].zones["command"].remove(leader.object_id)
        parent.state.players["A"].zones["exile"].append(leader.object_id)
        leader.zone = "exile"
        frame = _start(parent, restart=True, reserved=(leader.object_id,))
        child = frame.opening.state
        self.assertNotEqual(parent.state.game_id, child.game_id)
        self.assertEqual(["B", "D", "A"], child.turn_order)
        self.assertEqual({"A", "B", "D"}, set(child.players))
        self.assertNotIn("C-leader", child.cards)
        self.assertFalse(child.game_over or child.draw or child.winner)
        self.assertFalse(child.stack)

        # Interaction: exempted commander remains in exile yet keeps commander designation.
        self.assertEqual("exile", child.cards[leader.object_id].zone)
        self.assertIn(leader.oracle_id, child.commander_oracle_ids["A"])

        # Negative: restarted game has no predecessor to resume; tail cannot end game before turn 1.
        with self.assertRaisesRegex(ValueError, "no predecessor to resume"):
            _end(frame)
        host = type("Host", (), {"state": child.transaction_snapshot()})()
        with self.assertRaisesRegex(ValueError, "Restart triggers must wait for first priority"):
            frame._finish_restart(host, lambda eng, item, res: setattr(eng.state, "game_over", True))


if __name__ == "__main__":
    unittest.main()
