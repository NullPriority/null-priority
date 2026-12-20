from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.fixed_token_production import gold_token_effect, treasure_token_effect
from quorune.model import GameState, TurnHistory, TurnHistoryEvent
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.casting import commit as casting
from quorune.rules.mana_pool_payment import PoolManaUnit
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.battlefield_cascade_grants import (
    BattlefieldCascadeGrantSpec, FIRST_TREASURE_CASCADE_CAPABILITY,
)
from quorune.turn_history import treasure_funded_casts_this_turn
from scripts.build_test_database import build_fixture_database

CARD = "Rain of Riches"
PROFILE = "commander_review"
TREASURE = PoolManaUnit("R", treasure=True).key


class FirstTreasureCascadeTests(InheritedNativeFixture, TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "first-treasure-cascade.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixtures / "rain-of-riches-cards.json",
            fixtures / "wild-magic-sorcerer-cards.json",
            fixtures / "bound-effect-program-cards.json",
            fixtures / "enchanted-player-static-cards.json",
        ], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("First Treasure Cascade", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def token(self, game, *, seat="A", gold=False):
        effect = gold_token_effect() if gold else treasure_token_effect(1)
        ref, = game.engine.create_token(seat, name=effect["name"], characteristics=effect["characteristics"])
        return game.engine._resolve_object(seat, ref, zones={"battlefield"})

    def produce(self, game, source, seat="A"):
        self.priority(game, seat)
        action, = [row for row in game.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]
                   if row.get("source") == source.ref and row.get("mana_ability") is True]
        result = game.act(f"pilot:{seat}", {"action_id": action["id"], "mana_output": {"R": 1}})
        self.assertTrue(result.ok, result.summary)

    def cast_command(self, game, card, seat, pool, targets):
        self.priority(game, seat)
        offer = self.action(game, seat, card)
        allocation = {PoolManaUnit(key).key if len(key) == 1 else key: count for key, count in pool.items()}
        command = {"action_id": offer["id"], "pay": "manual", "mana_pool_payment": allocation}
        if targets:
            command["targets"] = targets
        return command

    def pay(self, game, card, pool, *, seat="A", targets=()):
        command = self.cast_command(game, card, seat, pool, list(targets))
        result = game.act(f"pilot:{seat}", command)
        self.assertTrue(result.ok, result.summary)

    def cascade(self, game):
        return [item for item in game.state.stack if item.semantic_key == "builtin:cascade"]

    def funded(self, game, seat="A"):
        return [(event.object_incarnation, event.treasure_mana_spent)
                for event in treasure_funded_casts_this_turn(game.state, seat)]

    def has_cascade(self, game, spell):
        data = game.engine._effective_card_data(game.state.cards[spell.object_id])
        return any(keyword.casefold() == "cascade" for keyword in data["keywords"])

    def resolve_rain(self, game, seat="A"):
        self.resolve_top(game)
        self.resolve_top(game)
        tokens = [card for card in game.state.cards.values() if card.zone == "battlefield"
                  and card.controller == seat and card.is_token and card.printed_name == "Treasure Token"]
        self.assertEqual(2, len(tokens))
        return sorted(tokens, key=lambda card: card.ref)

    def test_actual_same_color_ordinary_and_gold_leave_the_first_treasure_window_open(self):
        game = self.session(1940101)
        host = game.engine
        rain = self.add(host, CARD, zone="hand")
        self.assert_closed(game, rain)
        mountain = self.add(host, "Mountain")
        gold = self.token(game, gold=True)
        plain = self.add(host, "Lightning Bolt", zone="hand", ref="rain-ordinary-bolt")
        gold_spell = self.add(host, "Lightning Bolt", zone="hand", ref="rain-gold-bolt")
        first = self.add(host, "Axebane Stag", zone="hand")
        later = self.add(host, "Lightning Bolt", zone="hand", ref="rain-later-bolt")
        removal = self.add(host, "Disenchant", seat="B", zone="hand")
        found = self.add(host, "Grizzly Bears", zone="library", ref="rain-found-top")
        host.move_card(found.object_id, "library", position="top", log=False)
        found.known_to.clear()
        found.revealed_to.clear()
        self.prepare(game, mana={"C": 8, "R": 2, "G": 1})
        game.state.players["B"].mana_pool.update({"C": 1, "W": 1})
        self.checkpoint(game)
        self.pay(game, rain, {"C": 3, "R": 2})
        one, two = self.resolve_rain(game)
        self.produce(game, one)
        self.produce(game, mountain)
        self.pay(game, plain, {"R": 1}, targets=("D",))
        self.assertEqual([], self.cascade(game))
        self.resolve_top(game)
        self.produce(game, gold)
        self.pay(game, gold_spell, {"R": 1}, targets=("D",))
        self.assertEqual([], self.cascade(game))
        self.assertEqual([], self.funded(game))
        self.resolve_top(game)

        self.pay(game, first, {"C": 5, "G": 1, TREASURE: 1})
        cascade, = self.cascade(game)
        self.assertEqual(first.object_id, cascade.source_object_id)
        self.assertTrue(self.has_cascade(game, first))
        self.produce(game, two)
        self.pay(game, later, {TREASURE: 1}, targets=("D",))
        self.assertEqual([cascade.ref], [item.ref for item in self.cascade(game)])
        self.assertFalse(self.has_cascade(game, later))
        self.assertEqual([(game.state.cards[card.object_id].logical_object_id, 1) for card in (first, later)],
                         self.funded(game))
        self.resolve_top(game)
        self.pay(game, removal, {"C": 1, "W": 1}, seat="B", targets=(rain.ref,))
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[rain.object_id].zone)
        self.assertFalse(self.has_cascade(game, first))
        self.assertEqual([cascade.ref], [item.ref for item in self.cascade(game)])
        game = self.replay(game, load=True)
        self.until(game, lambda current: current.state.pending_decision is not None
                   and current.state.pending_decision.kind == "selection.exile_cast")
        self.assertEqual("exile", game.state.cards[found.object_id].zone)
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "cast"})
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(self.cascade(game))
        self.resolve_top(game)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[found.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[first.object_id].zone)
        self.replay(game, load=True)

    def test_paid_cast_before_rain_limits_the_same_turn_and_next_turn_resets(self):
        game = self.session(1940102)
        host = game.engine
        for player in game.state.players.values():
            for object_id in tuple(player.zones["hand"])[4:]:
                host.move_card(object_id, "library", log=False)
        rain = self.add(host, CARD, zone="hand")
        self.add(host, "Vedalken Orrery")
        before = self.add(host, "Lightning Bolt", zone="hand", ref="rain-before-source")
        after = self.add(host, "Lightning Bolt", zone="hand", ref="rain-after-source")
        following = self.add(host, "Lightning Bolt", zone="hand", ref="rain-following-turn")
        prior_treasure = self.token(game)
        self.prepare(game, mana={"C": 3, "R": 2})
        self.checkpoint(game)
        self.produce(game, prior_treasure)
        self.pay(game, before, {TREASURE: 1}, targets=("D",))
        self.assertEqual([], self.cascade(game))
        self.assertFalse(self.has_cascade(game, before))
        game = self.replay(game, load=True)
        self.assertEqual([(game.state.cards[before.object_id].logical_object_id, 1)], self.funded(game))
        self.pay(game, rain, {"C": 3, "R": 2})
        one, two = self.resolve_rain(game)
        self.assertTrue(self.has_cascade(game, before))
        self.assertEqual([], self.cascade(game))
        self.resolve_top(game)
        self.produce(game, one)
        self.pay(game, after, {TREASURE: 1}, targets=("D",))
        self.assertFalse(self.has_cascade(game, after))
        self.assertEqual([], self.cascade(game))
        self.resolve_top(game)
        turn = game.state.turn_sequence
        self.until(game, lambda current: current.state.active_player == "B" and current.state.turn_sequence > turn)
        self.assertEqual([], self.funded(game))
        self.produce(game, two)
        self.pay(game, following, {TREASURE: 1}, targets=("D",))
        occurrence, = self.cascade(game)
        self.assertEqual(following.object_id, occurrence.source_object_id)
        self.replay(game, load=True)

    def test_off_turn_inline_funding_uses_each_caster_and_preserves_independent_grants(self):
        game = self.session(1940103)
        host = game.engine
        self.add(host, CARD)
        self.add(host, CARD, seat="B", ref="rain-off-turn-one")
        self.add(host, CARD, seat="B", ref="rain-off-turn-two")
        a = self.add(host, "Lightning Bolt", zone="hand", ref="rain-caster-A")
        b = self.add(host, "Lightning Bolt", seat="B", zone="hand", ref="rain-caster-B")
        self.token(game)
        self.token(game, seat="B")
        self.prepare(game)
        self.checkpoint(game)
        self.cast_for(game, "B", b, ["D"])
        self.assertEqual("A", game.state.active_player)
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        refs = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
        ordered = game.act("pilot:B", {"action_id": "order", "triggers": refs})
        self.assertTrue(ordered.ok, ordered.summary)
        self.assertEqual([("B", b.object_id)] * 2,
                         [(item.controller, item.source_object_id) for item in self.cascade(game)])
        self.assertEqual([], self.funded(game))
        self.assertEqual([(game.state.cards[b.object_id].logical_object_id, 1)], self.funded(game, "B"))
        self.cast_for(game, "A", a, ["D"])
        self.assertEqual([("B", b.object_id), ("B", b.object_id), ("A", a.object_id)],
                         [(item.controller, item.source_object_id) for item in self.cascade(game)])
        self.replay(game, load=True)

    def test_failed_payment_rolls_back_before_the_next_actual_cast(self):
        game = self.session(1940104)
        rain = self.add(game.engine, CARD)
        self.assert_closed(game, rain)
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand")
        treasure = self.token(game)
        self.prepare(game)
        self.checkpoint(game)
        self.produce(game, treasure)
        invalid = self.cast_command(game, bolt, "A", {TREASURE: 2}, ["C"])
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", invalid).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        command = {**invalid, "mana_pool_payment": {TREASURE: 1}}
        observe = casting.collect_trigger_items
        published = []

        def abort_cast(host, event, context, **kwargs):
            if event == "spell.cast" and context.get("card") == bolt.ref:
                published.append(context.get("treasure_mana_spent"))
                raise GameRuleError("Injected failure after the completed allocation")
            return observe(host, event, context, **kwargs)

        with patch.object(casting, "collect_trigger_items", side_effect=abort_cast):
            self.assertFalse(game.act("pilot:A", command).ok)
        self.assertEqual([1], published)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual([], self.funded(game))
        self.assertTrue(game.act("pilot:A", command).ok)
        self.assertEqual(1, len(self.cascade(game)))
        self.replay(game, load=True)

    def test_historical_paid_treasure_v3_keeps_its_original_journal_and_stack(self):
        game = self.session(1940105)
        rain = self.add(game.engine, CARD)
        self.assert_closed(game, rain)
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand")
        treasure = self.token(game)
        self.prepare(game)
        game.state.turn_history = replace(game.state.turn_history, treasure_cast_history_version=None)
        self.checkpoint(game)
        self.produce(game, treasure)
        self.pay(game, bolt, {TREASURE: 1}, targets=("D",))
        self.assertEqual(1, game.state.treasure_mana_origin_version)
        self.assertIsNone(treasure_funded_casts_this_turn(game.state, "A"))
        self.assertEqual([], self.cascade(game))
        raw = game.state.to_dict()
        self.assertNotIn("treasure_cast_history_version", raw["turn_history"])
        self.assertTrue(all("treasure_mana_spent" not in row for row in raw["turn_history"]["events"]))
        self.assertEqual(raw, GameState.from_dict(raw).to_dict())
        self.replay(game, load=True)

    def test_exact_scope_and_independent_capability_dependency(self):
        game = self.session(1940106)
        source = self.add(game.engine, CARD)
        self.assert_closed(game, source)
        record = self.db.by_oracle_id(source.oracle_id)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        near = replace(record, oracle_text=record.oracle_text.replace("mana from a Treasure", "mana from a Gold"))
        self.assertNotEqual("exact", compile_oracle_card(
            near, capability_registry=self.registry, capability_profile=PROFILE,
        ).status)
        program, = [program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if FIRST_TREASURE_CASCADE_CAPABILITY in program.capability_dependencies]
        descriptor, = program.handlers
        self.assertTrue(BattlefieldCascadeGrantSpec.from_dict(descriptor["grant"]).first_treasure_cast)
        for invalid in ({"origin": "hand"}, {"instances": 2}, {"first_exile_cast": True}, {"first_treasure_cast": 1}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                BattlefieldCascadeGrantSpec.from_dict({**descriptor["grant"], **invalid})
        dependencies = tuple(item for item in program.capability_dependencies if item != FIRST_TREASURE_CASCADE_CAPABILITY)
        changed = replace(program, capability_dependencies=dependencies,
                          capability_closure=self.registry.closure(dependencies, profile=PROFILE).to_dict())
        bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(bound["strict"])
        self.assertIn(f"capability:undeclared_runtime_dependency:{FIRST_TREASURE_CASCADE_CAPABILITY}", bound["blockers"])
        with self.assertRaises(ValueError):
            TurnHistoryEvent("spell_cast", actor="A", object_incarnation="test", treasure_mana_spent=True)
        with self.assertRaises(ValueError):
            TurnHistory(events=[TurnHistoryEvent("spell_cast", actor="A", object_incarnation="test",
                                                treasure_mana_spent=1)])

    def test_prw3_permanent_entered_treasure_mana_provenance(self):
        from quorune.turn_history import (
            permanent_entry_treasure_mana_spent,
            stack_departure_treasure_mana_spent,
        )

        # Round-trip permanent_entered with treasure_mana_spent (CR 400.7d).
        entry = TurnHistoryEvent(
            "permanent_entered",
            actor="A",
            object_incarnation="perm@3",
            types=("creature",),
            token=False,
            treasure_mana_spent=2,
        )
        raw = entry.to_dict()
        self.assertEqual(2, raw["treasure_mana_spent"])
        self.assertEqual(entry, TurnHistoryEvent.from_dict(raw))

        # Fail-closed boundaries: token, bool/zero/negative, missing identity, wrong kind, legacy history.
        for bad_kwargs in (
            dict(kind="permanent_entered", actor="A", object_incarnation="tok@1", token=True, treasure_mana_spent=1),
            dict(kind="permanent_entered", actor="A", object_incarnation="perm@3", treasure_mana_spent=True),
            dict(kind="permanent_entered", actor="A", object_incarnation="perm@3", treasure_mana_spent=0),
            dict(kind="permanent_entered", actor="A", object_incarnation="perm@3", treasure_mana_spent=-1),
            dict(kind="permanent_entered", actor=None, object_incarnation="perm@3", treasure_mana_spent=1),
            dict(kind="permanent_entered", actor="A", object_incarnation=None, treasure_mana_spent=1),
            dict(kind="permanent_died", actor="A", object_incarnation="perm@3", types=("creature",),
                 creature_subtypes=(), token=False, treasure_mana_spent=1),
        ):
            with self.subTest(bad_kwargs=bad_kwargs), self.assertRaises(ValueError):
                TurnHistoryEvent(**bad_kwargs)

        with self.assertRaises(ValueError):
            TurnHistory(events=[entry])

        # Propagation helper honors origin == "stack", not token, version == 1, and unique incarnation.
        cast_event = TurnHistoryEvent(
            "spell_cast", actor="A", object_incarnation="perm@2", types=("creature",), treasure_mana_spent=2,
        )
        history = TurnHistory(
            turn_sequence=3,
            treasure_cast_history_version=1,
            permanent_entry_token_history_version=1,
            events=[cast_event, entry],
        )
        self.assertEqual(2, stack_departure_treasure_mana_spent(history, "stack", "perm@2", token=False))
        self.assertIsNone(stack_departure_treasure_mana_spent(history, "stack", "perm@2", token=True))
        for other_origin in ("hand", "graveyard", "exile", "library", "command"):
            self.assertIsNone(stack_departure_treasure_mana_spent(history, other_origin, "perm@2", token=False))
        self.assertIsNone(stack_departure_treasure_mana_spent(history, "stack", "other@2", token=False))
        self.assertIsNone(stack_departure_treasure_mana_spent(
            TurnHistory(turn_sequence=3), "stack", "perm@2", token=False,
        ))
        # State query matches exact battlefield incarnation only (blinked perm@5 returns None).
        from types import SimpleNamespace
        fake_state = SimpleNamespace(turn_sequence=3, turn_history=history)
        self.assertEqual(2, permanent_entry_treasure_mana_spent(fake_state, "perm@3"))
        self.assertIsNone(permanent_entry_treasure_mana_spent(fake_state, "perm@5"))
        # Ambiguous duplicate cast receipts fail closed to None.
        dup_history = TurnHistory(turn_sequence=3, treasure_cast_history_version=1, events=[cast_event, cast_event])
        self.assertIsNone(stack_departure_treasure_mana_spent(dup_history, "stack", "perm@2", token=False))

    def test_prw3_real_treasure_cast_creature_records_permanent_entered_spent_mana(self):
        from quorune.turn_history import permanent_entry_treasure_mana_spent

        game = self.session(9004007)
        treasure = self.token(game)
        gold = self.token(game, gold=True)
        paid_creature = self.add(game.engine, "Grizzly Bears", seat="A", zone="hand", ref="t-bear-paid")
        plain_creature = self.add(game.engine, "Grizzly Bears", seat="A", zone="hand", ref="t-bear-plain")
        self.prepare(game, actor="A", active="A", mana={"G": 2, "C": 1})
        self.checkpoint(game)

        # Positive: 1 Treasure mana + {G} -> permanent_entered carries treasure_mana_spent == 1 (CR 400.7d).
        self.produce(game, treasure)
        self.pay(game, paid_creature, {TREASURE: 1, "G": 1})
        self.resolve(game)
        entered_paid = game.state.cards[paid_creature.object_id]
        self.assertEqual("battlefield", entered_paid.zone)
        self.assertEqual(1, permanent_entry_treasure_mana_spent(game.state, entered_paid.logical_object_id))
        self.assertIsNone(permanent_entry_treasure_mana_spent(game.state, f"{entered_paid.object_id}@999"))

        # Negative: Gold mana + {G} -> NOT Treasure mana, permanent_entered has None.
        self.produce(game, gold)
        self.pay(game, plain_creature, {"R": 1, "G": 1})
        self.resolve(game)
        entered_plain = game.state.cards[plain_creature.object_id]
        self.assertEqual("battlefield", entered_plain.zone)
        self.assertIsNone(permanent_entry_treasure_mana_spent(game.state, entered_plain.logical_object_id))
        self.replay(game, load=True)
