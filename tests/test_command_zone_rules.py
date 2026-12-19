from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from common import keep_all, load_assets, make_session, find_fixture_card
from quorune.engine import GameRuleError
from quorune.model import GameConfig, GameState
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.session import CommanderSession


class CommandZoneRuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def make_session(self, seed: int, *, players: int = 4):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
        )
        keep_all(session)
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        session.engine.state.priority_player = None
        return session

    @staticmethod
    def card(engine, owner: str, name: str):
        return find_fixture_card(engine, owner, name)

    def test_contract_traces_every_cr_408_rule(self):
        root = Path(__file__).resolve().parents[1]
        contract = json.loads(
            (
                root / "mechanics" / "contracts" / "command-zone.json"
            ).read_text(encoding="utf-8")
        )

        self.assertEqual(
            {"408", "408.1", "408.2", "408.3"},
            {
                rule_id
                for rule_id in contract["rule_references"]
                if str(rule_id).startswith("408")
            },
        )

    def test_commander_life_precedes_private_opening_draws(self):
        from unittest.mock import patch
        from quorune.engine import CommanderEngine

        db, mishra, zimone = self.db, self.mishra, self.zimone
        draw = CommanderEngine.draw
        for seats in ("AB", "ABCD"):
            decks = {s: (mishra, zimone)[i % 2] for i, s in enumerate(seats)}
            order = list(seats[1:] + seats[:1])
            for custom in (False, True):
                with self.subTest(seats=seats, custom=custom):
                    life, size = (35, 5) if custom else (40, 7)
                    calls = []
                    initial = {}

                    def observe(engine, seat, count=1, **kwargs):
                        if not calls:
                            self.assertEqual(order, list(engine.state.turn_order))
                            initial.update({s: set(engine.state.players[s].zones["library"]) for s in order})
                        calls.append((seat, count, kwargs.get("reason"), kwargs.get("private"),
                                      engine.state.pending_decision is None,
                                      tuple(engine.state.players[s].life for s in order)))
                        return draw(engine, seat, count, **kwargs)

                    config = GameConfig(seed=90307, starting_life=35, opening_hand_size=5) if custom else GameConfig(seed=90307)
                    with patch.object(CommanderEngine, "draw", observe):
                        state = CommanderEngine.create(db, decks, first_player="B", config=config).state
                    self.assertEqual(order, list(state.turn_order))
                    self.assertEqual([(s, size, "opening hand", True, True, (life,) * len(order))
                                      for s in order], calls)
                    decision = state.pending_decision
                    self.assertEqual("mulligan.declare", decision.kind)
                    self.assertEqual(["B"], list(decision.actors))
                    self.assertEqual(["B"], list(decision.payload_by_actor))
                    payload = decision.payload_by_actor["B"]
                    self.assertEqual(size, payload["if_mulligan"]["draw"])
                    seen = set()
                    for seat in order:
                        player = state.players[seat]
                        self.assertEqual(life, player.life)
                        self.assertEqual(7, player.max_hand_size)
                        hand = player.zones["hand"]
                        library = player.zones["library"]
                        self.assertEqual(size, len(hand))
                        self.assertEqual(99 - size, len(library))
                        self.assertEqual(initial[seat], set(hand + library))
                        self.assertTrue(all(state.cards[key].owner == seat for key in hand + library))
                        seen.update(hand)
                        seen.update(library)
                        if seat == "B":
                            self.assertEqual([state.cards[oid].ref for oid in hand],
                                             [row["id"] for row in payload["hand"]])
                    self.assertEqual(99 * len(order), len(seen))

    def test_default_commander_opening_is_private_and_excludes_designated_cards(self):
        for seats, first in (("AB", "B"), ("ABCD", "C")):
            with self.subTest(seats=seats):
                session = CommanderSession.create(
                    self.db, {seat: self.mishra if seat in "AC" else self.zimone for seat in seats},
                    first_player=first, config=GameConfig(seed=90307),
                )
                state = session.state
                self.assertEqual(first, state.turn_order[0])
                self.assertEqual("mulligan.declare", state.pending_decision.kind)
                for seat in seats:
                    player = state.players[seat]
                    self.assertEqual(40, player.life)
                    hand, library, command = (player.zones[key] for key in ("hand", "library", "command"))
                    self.assertEqual((7, 92, 1), (len(hand), len(library), len(command)))
                    self.assertEqual(100, len(set(hand + library + command)))
                    self.assertTrue(state.cards[command[0]].is_commander)
                    self.assertFalse(any(state.cards[key].is_commander for key in hand + library))
                    players = session.packet(f"pilot:{seat}", full=True)["state"]["players"]
                    self.assertEqual({seat}, {key for key, value in players.items() if "hand" in value})
                    self.assertEqual(7, len(players[seat]["hand"]))
                    self.assertTrue(all(len(value["cmd"]) == 1 for value in players.values()))

    def test_command_zone_is_public_across_all_commander_seats(self):
        session = self.make_session(40801)
        engine = session.engine
        projector = StateProjector(self.db, engine.state)
        view = projector._snapshot("pilot:A")

        for seat in engine.seats:
            command = engine.state.players[seat].zones["command"]
            self.assertEqual(1, len(command))
            commander = engine.state.cards[command[0]]
            self.assertTrue(commander.is_card_object)
            self.assertTrue(commander.is_commander)
            self.assertEqual("command", commander.zone)
            self.assertEqual(seat, commander.owner)
            self.assertEqual(
                commander.printed_name,
                view["players"][seat]["cmd"][0]["n"],
            )

    def test_generic_emblem_is_a_persistent_noncard_command_object(self):
        session = self.make_session(40802, players=2)
        engine = session.engine
        ability = "At the beginning of combat, draw a card."
        ref = engine.create_emblem(
            "A",
            abilities=[ability],
            display_label="Rules witness emblem",
            semantic_key="test:rules-witness-emblem",
        )
        emblem = next(
            card
            for card in engine.state.cards.values()
            if card.ref == ref
        )

        self.assertEqual("emblem", emblem.object_kind)
        self.assertFalse(emblem.is_card_object)
        self.assertFalse(emblem.is_token)
        self.assertEqual("command", emblem.zone)
        self.assertEqual("A", emblem.owner)
        self.assertEqual("A", emblem.controller)
        self.assertIn(
            emblem.object_id,
            engine.state.players["A"].zones["command"],
        )
        characteristics = engine._effective_card_data(emblem)
        self.assertEqual("", characteristics["name"])
        self.assertEqual("", characteristics["mana_cost"])
        self.assertEqual("", characteristics["type_line"])
        self.assertEqual([], characteristics["colors"])
        self.assertEqual(ability, characteristics["oracle_text"])

        for principal in ("pilot:A", "pilot:B", "spectator"):
            command = StateProjector(
                self.db,
                engine.state,
            )._snapshot(principal)["players"]["A"]["cmd"]
            projected = next(
                item for item in command if item["id"] == ref
            )
            self.assertEqual("Rules witness emblem", projected["n"])
            self.assertEqual("emblem", projected["kind"])
            self.assertNotIn("cid", projected)

        restored = GameState.from_dict(engine.state.to_dict())
        restored_emblem = restored.cards[emblem.object_id]
        self.assertEqual("emblem", restored_emblem.object_kind)
        self.assertEqual(
            emblem.annotations,
            restored_emblem.annotations,
        )
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(restored),
        )

    def test_command_zone_objects_are_not_destroyable_permanents(self):
        session = self.make_session(40803, players=2)
        engine = session.engine
        ref = engine.create_emblem(
            "A",
            abilities=["Artifacts you control have hexproof."],
        )
        before = authoritative_state_hash(engine.state)

        with self.assertRaisesRegex(
            GameRuleError,
            "in requested zones",
        ):
            engine.apply_effect(
                {"op": "destroy", "card": ref},
                actor="B",
            )

        self.assertEqual(before, authoritative_state_hash(engine.state))
        emblem = next(
            card
            for card in engine.state.cards.values()
            if card.ref == ref
        )
        self.assertEqual("command", emblem.zone)

    def test_daretti_emblem_triggers_from_its_exact_command_object(self):
        session = self.make_session(40804, players=2)
        engine = session.engine
        artifact = self.card(engine, "A", "Sol Ring")
        engine.move_card(
            artifact.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        engine.apply_effect(
            {"op": "create_daretti_emblem"},
            actor="A",
        )
        emblem = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A" and card.object_kind == "emblem"
        )

        engine.move_card(
            artifact.object_id,
            "graveyard",
            reason="CR 408.2 emblem trigger witness",
            semantic_events=True,
        )
        self.assertFalse(engine._stabilize())
        triggers = [
            item
            for item in engine.state.stack
            if item.semantic_key == "builtin:daretti-emblem"
        ]

        self.assertEqual(1, len(triggers))
        self.assertEqual(emblem.object_id, triggers[0].source_object_id)
        from quorune.target_source import TARGETING_SOURCE_CONTEXT,TargetingSourceBinding,stack_targeting_source
        binding=TargetingSourceBinding.from_dict(triggers[0].context[TARGETING_SOURCE_CONTEXT])
        self.assertEqual((emblem.object_id,emblem.logical_object_id,'command','A','',()),
            (binding.object_id,binding.logical_object_id,binding.zone,binding.controller,binding.type_line,binding.colors))
        facts=stack_targeting_source(engine,triggers[0])
        self.assertEqual((frozenset(),frozenset(),'A'),(facts.card_types,facts.colors,facts.source_controller))

    def test_daretti_emblem_creation_exact_replays(self):
        session = self.make_session(40805, players=2)
        engine = session.engine
        daretti = self.card(engine, "A", "Daretti, Scrap Savant")
        engine.move_card(
            daretti.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        daretti.counters["loyalty"] = 10
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.priority_player = "A"
        engine._activate(
            "A",
            {"source": daretti.ref, "ability": "ab3"},
        )
        engine._issue_priority("A")
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        for _ in range(6):
            if any(
                card.object_kind == "emblem"
                for card in engine.state.cards.values()
            ):
                break
            principal = session.pending_principals()[0]
            result = session.act(principal, {"a": "pass"})
            self.assertTrue(result.ok, result.summary)

        self.assertTrue(
            any(
                card.object_kind == "emblem"
                for card in engine.state.cards.values()
            )
        )
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "command-zone-record"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)

        self.assertTrue(replay["ok"], replay)

    def test_standalone_auto_profile_covers_all_supported_seat_counts(self):
        from dataclasses import replace
        from quorune.commander import validate_commander_configuration

        config = GameConfig(seed=90301)
        before = replace(config)
        for count in range(1, 8):
            decks = {seat: self.mishra for seat in "ABCDEFG"[:count]}
            with self.subTest(count=count):
                if count in (1, 7):
                    with self.assertRaisesRegex(ValueError, "supports 2-6 players"):
                        validate_commander_configuration(config, decks)
                else:
                    expected = "commander_duel" if count == 2 else "commander_multiplayer"
                    self.assertEqual(expected, validate_commander_configuration(config, decks))
                self.assertEqual(before, config)

    def test_configuration_last_seat_omission_mutant_is_detected(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.commander import validate_commander_configuration
        from quorune.deck import DeckDefinition

        config = GameConfig(seed=90302, semantic_policy="trusted_only")
        conflict = replace(self.zimone, metadata={"format": "brawl"})
        decks = {"A": self.mishra, "B": self.zimone, "C": self.mishra, "D": conflict}
        original = DeckDefinition.commander_format_issue

        def assert_rejected():
            with self.assertRaisesRegex(ValueError, "declares format"):
                validate_commander_configuration(config, decks)

        assert_rejected()
        with patch.object(DeckDefinition, "commander_format_issue",
                          lambda deck: None if deck is conflict else original(deck)):
            with self.assertRaisesRegex(AssertionError, "ValueError not raised"):
                assert_rejected()
        assert_rejected()

    def test_explicit_commander_board_reserves_the_physical_copy_in_either_order(self):
        from quorune.commander import initial_commander_state
        from quorune.deck import DeckDefinition, DeckEntry, DeckLoader

        name, = self.mishra.commanders
        for order in (("mainboard", "commander"), ("commander", "mainboard")):
            for declared in ([], [name]):
                with self.subTest(order=order, declared=declared):
                    entries = [DeckEntry(name, board=board) for board in order]
                    deck = DeckDefinition("Physical copy probe", entries + [DeckEntry("Island", 98)], declared)
                    # Deliberately duplicate a name to isolate physical allocation below deck review.
                    self.assertTrue(any("Singleton warning" in issue for issue in
                                        DeckLoader(self.db).validate_commander_deck(deck)))
                    state = initial_commander_state(
                        self.db, {"A": deck, "B": self.zimone},
                        config=GameConfig(seed=90305, semantic_policy="trusted_only"),
                    )
                    copies = {card.ref: card for card in state.cards.values()
                              if card.owner == "A" and card.printed_name == name}
                    self.assertEqual({"A01", "A02"}, set(copies))
                    chosen = copies[f"A{order.index('commander') + 1:02d}"]
                    ordinary = copies[f"A{order.index('mainboard') + 1:02d}"]
                    self.assertEqual([chosen.object_id], state.players["A"].zones["command"])
                    self.assertEqual("commander:A:1", chosen.commander_designation_id)
                    self.assertTrue(chosen.is_commander)
                    self.assertFalse(ordinary.is_commander)
                    self.assertIsNone(ordinary.commander_designation_id)
                    self.assertIn(ordinary.object_id, state.players["A"].zones["library"])

    def test_configuration_and_physical_designations_survive_verified_replay(self):
        session = make_session(self.db, self.mishra, self.zimone, players=4, seed=90304)
        keep_all(session)
        self.assertTrue(session.commands)

        def verify(state):
            self.assertEqual("commander", state.config.format_name)
            self.assertEqual("commander_multiplayer", state.config.profile)
            self.assertEqual("commander_review", state.config.review_profile)
            self.assertEqual(90304, state.config.seed)
            self.assertEqual(set("ABCD"), set(state.players))
            for seat in "ABCD":
                object_id, = state.players[seat].zones["command"]
                card = state.cards[object_id]
                self.assertEqual(seat, card.owner)
                self.assertTrue(card.is_commander)
                self.assertEqual(f"commander:{seat}:1", card.commander_designation_id)

        verify(session.state)
        expected = authoritative_state_hash(session.state)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "setup"
            session.save(path)
            restored = CommanderSession.load(self.db, path, verify_rules=True)
            verify(restored.state)
            self.assertEqual(expected, authoritative_state_hash(restored.state))
            replay = replay_record(path, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(expected, replay["final_state_hash"])

    def test_board_reservation_mutant_duplicates_the_designation(self):
        from unittest.mock import patch
        from quorune import commander
        from quorune.deck import DeckDefinition, DeckEntry

        name, = self.mishra.commanders
        deck = DeckDefinition("Reservation probe", [
            DeckEntry(name), DeckEntry(name, board="commander"), DeckEntry("Island", 98),
        ], [name])

        def designated_refs():
            state = commander.initial_commander_state(
                self.db, {"A": deck, "B": self.zimone},
                config=GameConfig(seed=90306, semantic_policy="trusted_only"),
            )
            return [state.cards[key].ref for key in state.players["A"].zones["command"]]

        original = commander.validated_commander_counts

        def omit_reservation(*args, **kwargs):
            kwargs["mainboard_only"] = False
            return original(*args, **kwargs)

        self.assertEqual(["A02"], designated_refs())
        with patch.object(commander, "validated_commander_counts", omit_reservation):
            self.assertEqual(["A01", "A02"], designated_refs())
        self.assertEqual(["A02"], designated_refs())

    def test_nested_variants_rejected_before_session_preparation_or_mutation(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.commander import initial_commander_state
        from quorune.deck import DeckLoader

        for seats, profile in (("AB", "commander_duel"), ("ABCD", "commander_multiplayer")):
            valid = {seat: self.mishra if seat in "AC" else self.zimone for seat in seats}
            for policy in ("trusted_only", "arbitrate_or_pause"):
                config = GameConfig(seed=90312, semantic_policy=policy)
                with self.subTest(seats=seats, policy=policy, variant="commander"):
                    state = initial_commander_state(self.db, valid, config=replace(config))
                    self.assertEqual(profile, state.config.profile)
                for variant in ("Brawl", "Commander Draft", "commander_draft"):
                    with self.subTest(seats=seats, policy=policy, variant=variant):
                        last = seats[-1]
                        bad = replace(valid[last], metadata={"format": variant})
                        decks = {**valid, last: bad}
                        self.assertTrue(any("declares format" in issue for issue in
                                            DeckLoader(self.db).validate_commander_deck(bad)))
                        before = replace(config)
                        with self.assertRaisesRegex(ValueError, "declares format"):
                            initial_commander_state(self.db, decks, config=config)
                        self.assertEqual(before, config)
                        with patch("quorune.session.load_default_capability_registry") as load:
                            with self.assertRaisesRegex(ValueError, "declares format"):
                                CommanderSession.create(self.db, decks, config=config,
                                                        first_player="A", seed=90313)
                            load.assert_not_called()
                        self.assertEqual(before, config)
                        for setting, message in (("profile", "format profile"),
                                                 ("format_name", "format name"),
                                                 ("review_profile", "review profile")):
                            invalid = replace(config, **{setting: variant})
                            with self.assertRaisesRegex(ValueError, message):
                                initial_commander_state(self.db, valid, config=invalid)

    def test_trusted_setup_rejects_missing_designation_and_conflicting_formats(self):
        from dataclasses import replace
        from quorune.commander import initial_commander_state
        from quorune.deck import DeckLoader

        def start(deck, **overrides):
            return initial_commander_state(
                self.db, {"A": deck, "B": self.zimone},
                config=GameConfig(seed=90303, semantic_policy="trusted_only", **overrides),
            )

        loader = DeckLoader(self.db)
        without = replace(self.mishra, commanders=[], entries=[
            replace(entry, board="mainboard") if entry.board == "commander" else entry
            for entry in self.mishra.entries
        ])
        self.assertIn("No commander was identified", loader.validate_commander_deck(without))
        with self.subTest(source="empty designation"), self.assertRaisesRegex(ValueError, "No commander"):
            start(without)
        for name in ("planechase", "vanguard", "archenemy", "conspiracy_draft", "commander+archenemy"):
            conflict = replace(self.mishra, metadata={**self.mishra.metadata, "format": name})
            with self.subTest(source="deck", name=name):
                self.assertTrue(any("declares format" in issue for issue in loader.validate_commander_deck(conflict)))
                with self.assertRaisesRegex(ValueError, "declares format"):
                    start(conflict)
            with self.subTest(source="config", name=name), self.assertRaisesRegex(ValueError, "format name"):
                start(self.mishra, format_name=name)
        malformed = replace(self.mishra, metadata={"format": False})
        with self.assertRaisesRegex(ValueError, "wrong type"):
            start(malformed)
        self.assertTrue(any("wrong type" in issue for issue in loader.validate_commander_deck(malformed)))
        with self.assertRaisesRegex(ValueError, "format name"):
            start(self.mishra, format_name=None)
        explicit = replace(self.mishra, metadata={**self.mishra.metadata, "format": " Commander "})
        self.assertEqual("commander_duel", start(explicit).config.profile)
        board_only = replace(explicit, commanders=[])
        self.assertTrue(any(entry.board == "commander" for entry in board_only.entries))
        self.assertTrue(start(board_only).players["A"].zones["command"])


    def test_unsupported_setup_never_compiles_or_mutates_the_request(self):
        from unittest.mock import patch
        from dataclasses import replace

        with patch("quorune.session.load_default_capability_registry") as registry:
            for config in (
                GameConfig(format_name="commander+vanguard"),
                GameConfig(profile="commander+archenemy"),
                GameConfig(profile="commander_draft"),
                GameConfig(review_profile="traditional"),
            ):
                before = replace(config)
                with self.subTest(config=config), self.assertRaises(ValueError):
                    CommanderSession.create(
                        self.db, {"A": self.mishra, "B": self.zimone},
                        first_player="A", config=config, seed=99,
                    )
                self.assertEqual(before, config)
            registry.assert_not_called()

    def test_noncommander_command_variants_remain_fail_closed(self):
        for profile in (
            "planechase",
            "vanguard",
            "archenemy",
            "conspiracy_draft",
        ):
            with self.subTest(profile=profile), self.assertRaisesRegex(
                ValueError,
                "Unsupported Commander format profile",
            ):
                CommanderSession.create(
                    self.db,
                    {"A": self.mishra, "B": self.zimone},
                    first_player="A",
                    config=GameConfig(profile=profile, seed=40806),
                )


if __name__ == "__main__":
    unittest.main()
