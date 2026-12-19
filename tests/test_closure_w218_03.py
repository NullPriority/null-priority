"""Cross-boundary witnesses for turn actions, conversion and printed dice tables."""

from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest

from common import ROOT, load_assets
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import GameRuleError, TURN_STEPS
from quorune.permanent_transform import transform_permanent
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
import test_main_phase_rules as main
import test_slicer_native as slicer
import test_turn_structure_rules as turns


class BoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.addClassCleanup(cls.db.close)

    def test_every_seat_keeps_mana_until_last_pass_at_phase_and_step_end(self):
        for start, finish in (
            (("precombat_main", "main"), ("combat", "beginning_combat")),
            (("beginning", "upkeep"), ("beginning", "draw")),
        ):
            with self.subTest(start=start):
                engine = turns.TurnStructureRuleTests.make_session(self, 70304).engine
                state = engine.state
                state.phase_index = TURN_STEPS.index(start)
                engine._enter_step()
                pools = dict(zip("ABCD", (1, 2, 3, 4)))
                for seat, amount in pools.items():
                    state.players[seat].mana_pool["C"] = amount
                before = state.event_sequence
                for seat in "ABC":
                    engine._pass_priority(seat)
                    self.assertEqual(start, (state.phase, state.step))
                    self.assertEqual(pools, {s: state.players[s].mana_pool["C"] for s in pools})
                engine._pass_priority("D")
                self.assertEqual(finish, (state.phase, state.step))
                self.assertFalse(any(any(p.mana_pool.values()) for p in state.players.values()))
                events = [event for event in state.events if event.event_id > before]
                cleared = [event for event in events if event.code == "mana.empty"]
                self.assertCountEqual(list(pools), [event.actor for event in cleared])
                entered = next(event for event in events if event.code == "step.begin")
                self.assertTrue(all(event.event_id < entered.event_id for event in cleared))

    def test_postcombat_artifact_waits_for_real_chapter_to_clear(self):
        fixture = main.MainPhaseRuleTests
        session = fixture.make_session(self, 30101)
        engine = session.engine
        ring = fixture.card(engine, "A", "Sol Ring")
        saga = fixture.card(engine, "A", "Urza's Saga")
        engine.move_card(ring.object_id, "hand", log=False)
        engine.move_card(saga.object_id, "battlefield", controller="A", log=False, semantic_events=False)
        saga.counters["lore"] = 1
        engine.state.stack.clear()
        engine.state.pending_trigger_batches.clear()
        fixture.enter_main(session, "precombat_main")
        engine.pump()
        chapter, = engine.state.stack
        self.assertEqual(saga.object_id, chapter.source_object_id)
        engine.state.players["A"].mana_pool["C"] = 1
        action = {"card": ring.ref, "pay": "auto"}
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(GameRuleError, "empty stack"):
            engine._cast("A", action)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine._pass_priority("A")
        engine._pass_priority("B")
        engine.pump()
        self.assertFalse(engine.state.stack)
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.phase_index = TURN_STEPS.index(("combat", "beginning_combat"))
        engine._enter_step()
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(GameRuleError, "main phase"):
            engine._cast("A", action)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        fixture.enter_main(session, "postcombat_main")
        engine._cast("A", action)
        spell, = engine.state.stack
        self.assertEqual(("A", ring.object_id), (spell.controller, spell.card_object_id))


class ConversionTests(unittest.TestCase):
    def test_only_current_conversion_consumes_the_shared_timestamp(self):
        class LocalSlicer(slicer.SlicerNativeTests):
            pass

        LocalSlicer.setUpClass()
        self.addCleanup(LocalSlicer.tearDownClass)
        fixture = LocalSlicer()
        for intervening in (0, 2):
            with self.subTest(intervening=intervening):
                game = fixture.session(70128040 + intervening)
                source = fixture.add(game.engine, slicer.CARD, zone="hand")
                fixture.ready(game, source, mana={"C": 2, "R": 1})
                fixture.cast_face(game, source, converted=True)
                fixture.attackers(game, "A")
                fixture.accept(game, "A", {"action_id": "attack", "attackers": {source.ref: "B"}})
                fixture.until(game, lambda g: fixture.delayed_count(g, source) == 1)
                current = fixture.current(game, source)
                identity, epoch = current.logical_object_id, current.transform_count
                for offset in range(intervening):
                    clock = game.state.timestamp_sequence
                    self.assertIsNotNone(transform_permanent(
                        game.engine, current, expected_transform_count=epoch + offset,
                        day_night_instruction=False,
                    ))
                    self.assertEqual((clock + 1, clock + 1),
                                     (current.zone_timestamp, game.state.timestamp_sequence))
                fixture.end_combat(game, 1)
                item, = game.state.stack
                effect, = item.context["dynamic_effects"]
                self.assertEqual(("convert", epoch), (effect["action"], effect["expected_transform_count"]))
                clock = game.state.timestamp_sequence
                previous = fixture.current(game, source).zone_timestamp
                self.assertIsNone(fixture.resolve(game))
                current = fixture.current(game, source)
                self.assertEqual(identity, current.logical_object_id)
                expected = ((clock, previous, slicer.BACK, epoch + 2) if intervening
                            else (clock + 1, clock + 1, slicer.FRONT, epoch + 1))
                self.assertEqual(expected, (game.state.timestamp_sequence, current.zone_timestamp,
                                            current.active_face, current.transform_count))


class CombinedRollTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "combined-dice.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([fixtures / "event-spell-copy-cards.json",
                                fixtures / "night-shift-dice-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Combined dice", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def test_adjustments_cross_the_printed_copy_threshold_once(self):
        for natural, delta, expected in ((12, 1, 15), (13, -1, 14), (20, 1, 23)):
            with self.subTest(natural=natural, delta=delta):
                seed = next(n for n in range(894200, 895200)
                            if Random(f"{n}|S2|0|die-roll|A").randint(1, 20) == natural)
                game = self.session(seed)
                self.add(game.engine, "Grizzly Bears")
                shift = self.add(game.engine, "Night Shift of the Living Dead")
                reversal = self.add(game.engine, "Wyll's Reversal", zone="hand")
                bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
                self.assert_closed(game, shift)
                self.assert_closed(game, reversal)
                self.prepare(game, mana={"C": 2, "R": 1})
                game.state.players["B"].mana_pool["R"] = 1
                self.checkpoint(game)
                self.cast_for(game, "B", bolt, ["C"])
                original = game.state.stack[-1].ref
                self.cast_for(game, "A", reversal, [original])
                self.assertEqual("S2", game.state.stack[-1].ref)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
                command = {"action_id": "choose", "choice": f"{shift.ref}:die:1:{delta:+d}"}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertFalse(any(e.code == "die.roll" for e in game.state.events))
                game = self.replay(game, load=True)
                self.assertTrue(game.act("pilot:A", command).ok)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.assertEqual(["pilot:A"], game.pending_principals())
                roll, = [e for e in game.state.events if e.code == "die.roll"]
                self.assertEqual(("S2", natural, 2 + delta, expected), tuple(
                    roll.details[k] for k in ("stack", "natural_result", "modifier", "result")))
                self.assertEqual(39, game.state.players["A"].life)
                self.assertTrue(game.act("pilot:A", {"action_id": "choose"}).ok)
                if expected >= 15:
                    self.assertEqual("semantic.choice", game.state.pending_decision.kind)
                    self.assertTrue(game.act("pilot:A", {"action_id": "choose"}).ok)
                    retained, copy = game.state.stack
                    self.assertEqual(("spell_copy", "A", ["C"]), (copy.kind, copy.controller, copy.targets))
                else:
                    retained, = game.state.stack
                self.assertEqual((original, ["C"]), (retained.ref, retained.targets))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(34 if expected >= 15 else 37, game.state.players["C"].life)
                self.assertEqual(1, sum(e.code == "die.roll" for e in game.state.events))
                self.replay(game, load=True)


class RoomTests(unittest.TestCase):
    def test_room_controller_follows_owner_when_initiative_advances_an_existing_dungeon(self):
        import test_dungeon_progress as dungeon
        from quorune.dungeon_catalog import DUNGEON_CATALOG, DungeonId, VentureMode
        from quorune.dungeon_progress import (
            DungeonJourney, DungeonRoomRef, DungeonVisit, VentureProgressIntent, prepare_venture,
        )
        from quorune.dungeon_runtime import _new_source, _room_program, commit_venture_progress
        from quorune.initiative_model import INHERENT_INITIATIVE_VENTURE, INITIATIVE_TRIGGER_PLAYER
        from quorune.model import StackItem

        class LocalDungeon(dungeon.DungeonVentureNativeTests):
            pass

        LocalDungeon.setUpClass()
        self.addCleanup(LocalDungeon.tearDownClass)
        fixture = LocalDungeon()
        for key, definition in DUNGEON_CATALOG.items():
            for index in range(len(definition.rooms)):
                with self.subTest(dungeon=key, index=index):
                    game = fixture.session(309401 + index)
                    dungeoneer = fixture.add(game.engine, "Veteran Dungeoneer", zone="hand")
                    ordinary_key = game.engine.semantics.programs_for_oracle(dungeoneer.oracle_id)[0].key
                    fixture.prepare(game, mana={"C": 3, "W": 1})
                    destination = DungeonRoomRef(key, index)
                    before = DungeonJourney()
                    if index:
                        prior = next(i for i, room in enumerate(definition.rooms) if index in room.exits)
                        room = DungeonRoomRef(key, prior)
                        visit = DungeonVisit(room, 1)
                        _new_source(game.engine, "B", visit, _room_program(game.engine, room))
                        before = DungeonJourney(visit)
                        game.state.players["B"].dungeon_journey = before
                    # Initiative can advance any current dungeon, but only starts Undercity.
                    inherent = bool(index) or key == DungeonId.UNDERCITY
                    mode = VentureMode.UNDERCITY if inherent else VentureMode.ORDINARY
                    offer, _ = prepare_venture("B", before, mode)
                    context = {"currently_resolving": True, INITIATIVE_TRIGGER_PLAYER: "B"}
                    if inherent:
                        from quorune.dungeon_progress import DUNGEON_VENTURE_FIELD

                        context["dynamic_effects"] = [{
                            "op": "choose_option", "player": "B",
                            DUNGEON_VENTURE_FIELD: {"schema_version": 1, "mode": VentureMode.UNDERCITY.value},
                        }]
                    item = StackItem(
                        stack_id="venture-stack", ref="venture-ref", kind="triggered_ability",
                        controller="A" if inherent else "B", label="Venture",
                        semantic_key=INHERENT_INITIATIVE_VENTURE if inherent else ordinary_key,
                        context=context,
                    )
                    game.state.stack.append(item)
                    intent = VentureProgressIntent(item.ref, before, offer, destination)
                    self.assertEqual("B", commit_venture_progress(game.engine, intent))
                    trigger, = [row for batch in game.state.pending_trigger_batches for row in batch.items]
                    source = game.state.cards[trigger.source_object_id]
                    self.assertEqual(("command", "B", "B", destination.program_key),
                                     (source.zone, source.owner, trigger.controller, trigger.source_ability_id))
                    self.assertIsNone(game.state.players["A"].dungeon_journey)
                    self.assertEqual(destination, game.state.players["B"].dungeon_journey.active.room)
                    if inherent:
                        self.assertNotEqual(item.controller, trigger.controller)


class AdventureTests(unittest.TestCase):
    def setUp(self):
        import test_ability_source_counter_targets as counters

        class LocalAdventure(counters.AbilitySourceCounterRuntimeTests):
            pass

        LocalAdventure.setUpClass()
        self.addCleanup(LocalAdventure.tearDownClass)
        self.fixture = LocalAdventure()

    def test_only_the_instant_face_can_answer_an_activation(self):
        fixture = self.fixture
        game, spell, private = fixture.fixture(113700320, counter="Emerald Dragon // Dissonant Wave")
        stone = fixture.add(game.engine, "Mind Stone", seat="B")
        fixture.prepare(game, mana={"C": 6, "G": 3})
        fixture.checkpoint(game)
        fixture.activate(game, stone)
        fixture.priority(game, "A")
        faces = {row.get("face") for row in fixture.actions(game) if row.get("card") == spell.ref}
        self.assertIn("Dissonant Wave", faces)
        self.assertNotIn("Emerald Dragon", faces)
        fixture.counter(game, spell, game.state.stack[-1].ref, adventure=True)
        self.assertEqual("Dissonant Wave", game.state.stack[-1].chosen_face)
        self.assertIsNone(fixture.settle(game))
        self.assertEqual("exile", game.state.cards[spell.object_id].zone)
        fixture.private_replay(game, private)

    def test_normal_and_adventure_from_the_same_hand(self):
        fixture = self.fixture
        game = fixture.session(715111600)
        card = fixture.add(game.engine, "Flaxen Intruder // Welcome Home", zone="hand")
        fixture.prepare(game, mana={"C": 10, "G": 5})
        fixture.checkpoint(game)
        fixture.priority(game, "A")
        faces = {row.get("face") for row in fixture.actions(game) if row.get("card") == card.ref}
        self.assertTrue({"Welcome Home", "Flaxen Intruder"} <= faces)
        for face, zone in (("Flaxen Intruder", "battlefield"), ("Welcome Home", "exile")):
            with self.subTest(face=face):
                branch = fixture.resume(game)
                fixture._cast_checked_face(branch, branch.state.cards[card.object_id], face)
                self.assertEqual(face, branch.state.stack[-1].chosen_face)
                self.assertIsNone(fixture.settle(branch))
                self.assertEqual(zone, branch.state.cards[card.object_id].zone)
                tokens = [row for row in branch.state.cards.values() if row.is_token and row.zone == "battlefield"]
                self.assertEqual(3 if zone == "exile" else 0, len(tokens))
                fixture.replay(branch, load=True)

    def test_exile_reentry_ends_intrinsic_permission_and_new_grant_allows_adventure(self):
        from quorune.adventure import adventure_cast_permission
        from quorune.impulse_access import grant_owned_next_turn_exile_play
        from quorune.rules.casting.disturb_costs import cast_view_zone_permission
        from quorune.rules.casting.face_queries import selected_cast_card_view

        fixture = self.fixture
        game = fixture.session(715111600)
        card = fixture.add(game.engine, "Flaxen Intruder // Welcome Home", zone="hand")
        fixture.prepare(game, mana={"C": 15, "G": 6})
        fixture.checkpoint(game)
        fixture._cast_checked_face(game, card, "Welcome Home")
        self.assertIsNone(fixture.settle(game))
        game = fixture.resume(game)
        engine = game.engine
        current = game.state.cards[card.object_id]
        original = current.logical_object_id
        normal = selected_cast_card_view(engine, current, "Flaxen Intruder")
        alternative = selected_cast_card_view(engine, current, "Welcome Home")
        self.assertTrue(adventure_cast_permission(engine, "A", normal))
        self.assertFalse(adventure_cast_permission(engine, "B", normal))
        self.assertFalse(cast_view_zone_permission(engine, "A", alternative))
        engine.move_card(card.object_id, "graveyard", log=False)
        engine.move_card(card.object_id, "exile", log=False)
        current = game.state.cards[card.object_id]
        self.assertNotEqual(original, current.logical_object_id)
        self.assertFalse(cast_view_zone_permission(engine, "A", current))
        grant_owned_next_turn_exile_play(engine, card=current, actor="A")
        alternative = selected_cast_card_view(engine, current, "Welcome Home")
        self.assertFalse(adventure_cast_permission(engine, "A", alternative))
        self.assertIsNotNone(engine._temporary_play_permission("A", alternative))
        self.assertIsNone(engine._temporary_play_permission("B", alternative))
        engine.permissions.invalidate_current()
        game.state.pending_decision = None
        engine._grant_priority("A")
        engine._cast("A", {"card": current.ref, "from": "exile", "face": "Welcome Home", "pay": "auto"})
        spell, = game.state.stack
        self.assertEqual((card.object_id, "Welcome Home"), (spell.card_object_id, spell.chosen_face))
