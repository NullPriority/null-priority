"""Actual two-face entry, chapter abilities and exact committed Saga return."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.linked_exile_return_shapes import SAGA_OPPONENT_LAND_TAP_RETURN_CAPABILITY
from scripts.build_test_database import build_fixture_database


FRONT = "Jill, Shiva's Dominant"
BACK = "Shiva, Warden of Ice"
CARD = FRONT + " // " + BACK


class JillShivaSagaTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "jill-shiva.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/jill-shiva-saga-cards.json"], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Jill and Shiva", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def current(self, game, card):
        return game.state.cards[card.object_id]

    def choose(self, game, seat, targets):
        pending = game.state.pending_decision
        self.assertEqual(("semantic.target", [seat]), (pending.kind, pending.actors))
        refs = [self.current(game, card).ref for card in targets]
        result = game.act("pilot:" + seat, {"action_id": "choose", "targets": refs})
        self.assertTrue(result.ok, result.summary)

    def activate_jill(self, game, source, *, allowed=True):
        self.priority(game, "A")
        current = self.current(game, source)
        ability, = game.engine._activated_abilities(current)
        self.assertTrue(ability.sorcery_speed)
        before = authoritative_state_hash(game.state)
        pool = dict(game.state.players["A"].mana_pool)
        result = game.act("pilot:A", {"action_id": f"activate:{current.ref}:{ability.ability_id}", "pay": "auto"})
        self.assertEqual(allowed, result.ok, result.summary)
        if allowed:
            paid = game.state.players["A"].mana_pool
            self.assertEqual(5, sum(pool.values()) - sum(paid.values()))
            self.assertGreaterEqual(pool["U"] - paid["U"], 2)
            self.assertTrue(self.current(game, source).tapped)
        else:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def ready(self, game, *, mana=None):
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"U": 13} if mana is None else mana)
        self.checkpoint(game)

    def add_lore(self, game, spell, source):
        self.cast(game, "A", spell, [self.current(game, source).ref])
        self.resolve_top(game)

    def assert_chapter(self, game, source, chapter):
        program, = (item for item in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if item.event == f"saga.chapter.{chapter}")
        matches = [item for item in game.state.stack if item.semantic_key == program.key]
        self.assertEqual(1, len(matches))
        item = matches[0]
        self.assertEqual(self.current(game, source).logical_object_id, item.context["source_logical_object_id"])
        return item

    def test_summon_shiva_final_chapter_counts_only_tapped_opposing_creatures(self):
        game = self.session(516010905)
        source = self.add(game.engine, "Summon: Shiva")
        source.counters["lore"] = 2
        plan = self.add(game.engine, "Generic Reflexive Lore", zone="hand")
        for seat in "ABD":
            self.add(game.engine, "Grizzly Bears", seat=seat, ref=f"shiva-tapped-{seat}").tapped = True
        self.add(game.engine, "Grizzly Bears", seat="C", ref="shiva-untapped")
        self.add(game.engine, "Island", seat="C", ref="shiva-tapped-noncreature").tapped = True
        self.assert_closed(game, source)

        record = self.db.by_oracle_id(source.oracle_id)
        invalid = replace(record, oracle_text=record.oracle_text.replace(
            "tapped creature your opponents control", "tapped creature your teammates control",
        ))
        self.assertNotEqual("exact", compile_oracle_card(invalid, capability_registry=self.registry).status)

        self.ready(game)
        self.add_lore(game, plan, source)
        third = self.assert_chapter(game, source, 3)
        self.assertEqual("A", third.controller)
        before = {seat: len(player.zones["hand"]) for seat, player in game.state.players.items()}
        self.assertIsNone(self.resolve(game))
        self.assertEqual({**before, "A": before["A"] + 2}, {
            seat: len(player.zones["hand"]) for seat, player in game.state.players.items()
        })
        self.assertEqual("graveyard", self.current(game, source).zone)
        self.replay(game, load=True)

    def test_actual_jill_cast_transforms_enters_with_lore_and_resolves_all_three_chapters(self):
        game = self.session(516010901)
        source = self.add(game.engine, CARD, zone="hand")
        first = self.add(game.engine, "Grizzly Bears", ref="chapter-one")
        second = self.add(game.engine, "Grizzly Bears", ref="chapter-two")
        self.add(game.engine, "Fervor")
        bouncer = self.add(game.engine, "Grizzly Bears", seat="B", ref="jill-first-entry-target")
        blocker = self.add(game.engine, "Grizzly Bears", seat="B", ref="eligible-blocker")
        plans = [self.add(game.engine, "Generic Reflexive Lore", zone="hand", ref=f"lore-{i}") for i in range(2)]
        lands = {seat: self.add(game.engine, "Island", seat=seat, ref=f"land-{seat}") for seat in "ABCD"}
        self.assert_closed(game, source)
        self.ready(game)

        self.cast(game, "A", source)
        self.resolve_top(game)
        self.choose(game, "A", [bouncer])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", self.current(game, bouncer).zone)
        original = self.current(game, source).logical_object_id
        self.assertTrue(game.engine._can_block(self.current(game, first), self.current(game, blocker))[0])

        self.activate_jill(game, source)
        self.resolve_top(game)
        shiva = self.current(game, source)
        self.assertEqual(("battlefield", BACK, "A", 1),
                         (shiva.zone, shiva.active_face, shiva.controller, shiva.counters["lore"]))
        self.assertNotEqual(original, shiva.logical_object_id)
        self.choose(game, "A", [first])
        self.assert_chapter(game, source, 1)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.engine._can_block(self.current(game, first), self.current(game, blocker))[0])
        self.assertTrue(game.engine._can_block(self.current(game, second), self.current(game, blocker))[0])

        self.add_lore(game, plans[0], source)
        self.choose(game, "A", [second])
        self.assert_chapter(game, source, 2)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.engine._can_block(self.current(game, second), self.current(game, blocker))[0])

        self.add_lore(game, plans[1], source)
        self.assert_chapter(game, source, 3)
        saga_identity = self.current(game, source).logical_object_id
        self.assertEqual(3, self.current(game, source).counters["lore"])
        self.assertFalse(any(self.current(game, land).tapped for land in lands.values()))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        returned = self.current(game, source)
        self.assertEqual(("battlefield", "A", {}), (returned.zone, returned.controller, returned.counters))
        self.assertEqual(FRONT, returned.active_face)
        self.assertNotEqual(saga_identity, returned.logical_object_id)
        self.assertEqual({"A": False, "B": True, "C": True, "D": True},
                         {seat: self.current(game, land).tapped for seat, land in lands.items()})
        self.choose(game, "A", [])
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_borrowed_front_returns_transformed_to_owner_and_requires_sorcery_timing(self):
        game = self.session(516010902)
        source = self.add(game.engine, CARD, seat="B", ref="borrowed-jill")
        source.active_face = FRONT
        blocker = self.add(game.engine, "Grizzly Bears", ref="owner-chapter-target")
        marker = self.add(game.engine, "Generic Reflexive Lore", zone="hand", ref="nonempty-stack")
        spells = [self.add(game.engine, "Act of Treason", zone="hand", ref=f"borrow-{i}") for i in range(2)]
        plans = [self.add(game.engine, "Generic Reflexive Lore", zone="hand", ref=f"borrowed-lore-{i}") for i in range(2)]
        self.assert_closed(game, source)
        self.ready(game, mana={"U": 13, "R": 7})
        original = source.logical_object_id

        self.cast(game, "A", spells[0], [self.current(game, source).ref])
        self.resolve_top(game)
        self.assertEqual("A", self.current(game, source).controller)
        self.cast(game, "A", marker, [blocker.ref])
        self.activate_jill(game, source, allowed=False)
        self.resolve_top(game)
        self.activate_jill(game, source)
        self.resolve_top(game)
        returning = self.current(game, source)
        self.assertEqual(("B", "B", BACK, 1),
                         (returning.owner, returning.controller, returning.active_face, returning.counters["lore"]))
        self.assertNotEqual(original, returning.logical_object_id)
        self.choose(game, "B", [blocker])
        self.assertEqual("B", self.assert_chapter(game, source, 1).controller)
        self.assertIsNone(self.resolve(game))

        self.cast(game, "A", spells[1], [self.current(game, source).ref])
        self.resolve_top(game)
        self.assertEqual("A", self.current(game, source).controller)
        self.add_lore(game, plans[0], source)
        self.choose(game, "A", [blocker])
        self.assertIsNone(self.resolve(game))
        self.add_lore(game, plans[1], source)
        self.assertEqual("A", self.assert_chapter(game, source, 3).controller)
        self.resolve_top(game)
        jill = self.current(game, source)
        self.assertEqual(("battlefield", FRONT, "B", "A", {}),
                         (jill.zone, jill.active_face, jill.owner, jill.controller, jill.counters))
        self.choose(game, "A", [])
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_final_chapter_still_taps_current_opponents_lands_after_saga_leaves(self):
        game = self.session(516010903)
        source = self.add(game.engine, CARD)
        source.active_face = BACK
        source.counters["lore"] = 2
        plan = self.add(game.engine, "Generic Reflexive Lore", zone="hand")
        removal = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        lands = {seat: self.add(game.engine, "Island", seat=seat, ref=f"departure-land-{seat}") for seat in "ABCD"}
        nonland = self.add(game.engine, "Grizzly Bears", seat="B")
        game.state.players["B"].mana_pool["W"] = 2
        self.assert_closed(game, source)
        self.ready(game)
        self.add_lore(game, plan, source)
        self.assert_chapter(game, source, 3)

        self.cast_for(game, "B", removal, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", self.current(game, source).zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", self.current(game, source).zone)
        self.assertFalse(self.current(game, nonland).tapped)
        self.assertEqual({"A": False, "B": True, "C": True, "D": True},
                         {seat: self.current(game, land).tapped for seat, land in lands.items()})
        self.replay(game, load=True)

    def test_final_chapter_authority_rejects_reordered_wrong_face_and_wrong_tap_shapes(self):
        game = self.session(516010904)
        source = self.add(game.engine, CARD)
        self.assert_closed(game, source)
        program, = (row for row in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if SAGA_OPPONENT_LAND_TAP_RETURN_CAPABILITY in row.capability_dependencies)
        self.assertEqual("saga.chapter.3", program.event)
        tap, exile, returned = program.effects
        self.assertEqual("actor", returned["spec"]["controller"])
        owner_spec = {**returned["spec"], "controller": "owner"}
        profile = "commander_review"
        for mutant in (
            replace(program, effects=[exile, tap, returned]),
            replace(program, effects=[tap, {**exile, "spec": owner_spec}, {**returned, "spec": owner_spec}]),
            replace(program, effects=[{**tap, "tapped": False}, exile, returned]),
            replace(program, event="saga.chapter.2"),
        ):
            result = bind_semantic_program_runtime(mutant, capability_registry=self.registry, profile=profile)
            self.assertFalse(result["strict"], result)
        record = self.db.by_oracle_id(source.oracle_id)
        first, other = record.faces
        mutated = replace(record, faces=(first, {**other, "oracle_text": other["oracle_text"].replace(
            "(front face up)", "transformed",
        )}))
        self.assertNotEqual("exact", compile_oracle_card(mutated, capability_registry=self.registry).status)
