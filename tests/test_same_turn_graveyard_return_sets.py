"""The current graveyard incarnation must have arrived from the battlefield this turn."""

import json
from unittest.mock import patch

import scenario_protocol_fixture as scenario
from dataclasses import replace
import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from quorune.carddb import CardDatabase
from quorune.errors import GameRuleError
from quorune.rules.opponent_graveyard_trigger_return import (
    ARRIVAL_CAPABILITY, ARRIVAL_DEPENDENCIES, bind_opponent_arrival_targets, opponent_arrival_target_schema,
)
from quorune.zone_transitions import ZoneTransitionOwner
from native_database_fixture import native_database_setup
from quorune.attachments import attach_objects
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.public_zone_moves import SAME_TURN_GRAVEYARD_RETURN_VERSION
from quorune.record import authoritative_state_hash
from test_controller_creature_keyword_absence import register_card


class SameTurnGraveyardReturnSetTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="same-turn-graveyard-return-sets.sqlite3",
        sources=("same-turn-graveyard-return-sets-cards.json",),
        deck_name="The original graveyard arrival",
    )

    def test_complete_originals_keep_the_two_printed_owner_and_type_scopes(self):
        four_types = {"artifact", "creature", "enchantment", "land"}
        for name, relation, types in (("Faith's Reward", "actor", four_types | {"battle", "planeswalker"}),
                                      ("Second Sunrise", "any", four_types)):
            with self.subTest(name=name):
                admitted, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
                card = self.db.lookup(name, fuzzy=False)
                program, = semantics.programs_for_oracle(card.oracle_id)
                effect, = program.effects
                spec = effect["set"]
                self.assertEqual(SAME_TURN_GRAVEYARD_RETURN_VERSION, spec["schema_version"])
                self.assertEqual(("owner", relation, "owner"),
                                 (spec["relation_axis"], spec["seat_relation"], spec["battlefield_controller"]))
                self.assertEqual(types, set(spec["query"]["types_any"]))
                self.assertIsNone(program.target_schema)
                self.assertIn("condition.history.fixed_public_query", program.capability_dependencies)
                invalid = {**effect, "set": {**spec, "battlefield_controller": "actor"}}
                self.assertFalse(bind_semantic_program_runtime(
                    replace(program, effects=[invalid]), capability_registry=self.registry, profile="commander_review",
                )["strict"])
                altered = replace(card, oracle_text=card.oracle_text.replace("this turn", "this game"))
                self.assertNotEqual("exact", compile_oracle_card(
                    altered, capability_registry=self.registry, capability_profile="commander_review",
                ).status)

    def current(self, game, card):
        return game.state.cards[card.object_id]

    def test_actual_faiths_reward_uses_the_latest_arrival_incarnation_and_its_owner(self):
        game = self.session(40071101)
        reward = self.add(game.engine, "Faith's Reward", zone="hand")
        theft = self.add(game.engine, "Act of Treason", zone="hand")
        wrath = self.add(game.engine, "Wrath of God", zone="hand")
        recover = self.add(game.engine, "Regrowth", zone="hand")
        discard = self.add(game.engine, "Thrill of Possibility", zone="hand")
        survivor = self.add(game.engine, "Grizzly Bears", ref="reward-original-current")
        stale = self.add(game.engine, "Grizzly Bears", ref="reward-later-discard")
        borrowed = self.add(game.engine, "Grizzly Bears", seat="B", ref="reward-borrowed")
        old = self.add(game.engine, "Sol Ring", zone="graveyard", ref="reward-prior-grave")
        for card in (reward, theft, wrath, recover, discard):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 9, "W": 3, "R": 2, "G": 1})
        self.cast_for(game, "A", theft, [borrowed.ref], reserve={"C": 7, "W": 3, "R": 1, "G": 1})
        self.resolve_top(game)
        self.assertEqual(("A", "B"), (self.current(game, borrowed).controller, self.current(game, borrowed).owner))
        self.cast_for(game, "A", wrath, reserve={"C": 5, "W": 1, "R": 1, "G": 1})
        self.resolve_top(game)
        original = self.current(game, stale).logical_object_id
        self.assertIn(borrowed.object_id, game.state.players["B"].zones["graveyard"])
        self.cast_for(game, "A", recover, [self.current(game, stale).ref], reserve={"C": 4, "W": 1, "R": 1})
        self.resolve_top(game)
        self.priority(game, "A")
        offer = self.action(game, "A", discard)
        cast = scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": offer["id"], "discard_cards": [self.current(game, stale).ref],
            "pay": "auto", "reserve": {"C": 3, "W": 1},
        })
        self.resolve_top(game)
        self.assertNotEqual(original, self.current(game, stale).logical_object_id)
        self.assertEqual("graveyard", self.current(game, stale).zone)
        self.cast_for(game, "A", reward)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("battlefield", "A"), (self.current(game, survivor).zone, self.current(game, survivor).controller))
        self.assertEqual(["graveyard"] * 3, [self.current(game, card).zone for card in (stale, borrowed, old)])
        self.replay(game, load=True)

    def test_actual_second_sunrise_returns_the_printed_types_across_owners_and_leaves_a_planeswalker(self):
        game = self.session(40071102)
        sunrise = self.add(game.engine, "Second Sunrise", zone="hand")
        within = self.add(game.engine, "Beast Within", zone="hand")
        wrath = self.add(game.engine, "Wrath of God", zone="hand")
        disenchant = self.add(game.engine, "Disenchant", zone="hand")
        rain = self.add(game.engine, "Stone Rain", zone="hand")
        first = self.add(game.engine, "Grizzly Bears", ref="sunrise-a-creature")
        second = self.add(game.engine, "Grizzly Bears", seat="B", ref="sunrise-b-creature")
        artifact = self.add(game.engine, "Sol Ring", seat="B")
        land = self.add(game.engine, "Forest", seat="C")
        walker = self.add(game.engine, "Jace Beleren", seat="B")
        walker.counters["loyalty"] = 3
        stale = self.add(game.engine, "Forest", seat="D", zone="graveyard", ref="sunrise-old-land")
        for card in (sunrise, within, wrath, disenchant, rain, walker):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 8, "W": 5, "G": 1, "R": 1})
        for cast, targets, reserve in (
            (within, [walker.ref], {"C": 6, "W": 5, "R": 1}),
            (wrath, [], {"C": 4, "W": 3, "R": 1}),
            (disenchant, [artifact.ref], {"C": 3, "W": 2, "R": 1}),
            (rain, [land.ref], {"C": 1, "W": 2}),
        ):
            self.cast_for(game, "A", cast, targets, reserve=reserve)
            self.resolve_top(game)
        returning = (first, second, artifact, land)
        self.assertEqual(["graveyard"] * 5, [self.current(game, card).zone for card in (*returning, walker)])
        incarnations = {card.object_id: self.current(game, card).logical_object_id for card in returning}
        self.cast_for(game, "A", sunrise)
        self.assertIsNone(self.resolve(game))
        for card in returning:
            result = self.current(game, card)
            self.assertEqual(("battlefield", card.owner), (result.zone, result.controller))
            self.assertNotEqual(incarnations[card.object_id], result.logical_object_id)
        self.assertEqual(["graveyard", "graveyard"], [self.current(game, card).zone for card in (walker, stale)])
        self.replay(game, load=True)

    def test_actual_faiths_reward_aura_chooses_an_existing_subject_before_the_batch_returns(self):
        game = self.session(40071103)
        reward = self.add(game.engine, "Faith's Reward", zone="hand")
        wrath = self.add(game.engine, "Wrath of God", zone="hand")
        army = self.add(game.engine, "Raise the Alarm", zone="hand")
        creature = self.add(game.engine, "Grizzly Bears")
        aura = self.add(game.engine, "Pacifism")
        attach_objects(game.state.cards, aura, creature, source_timestamp=aura.zone_timestamp, players=game.state.players)
        for card in (reward, wrath, army, aura):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 6, "W": 4})
        self.cast_for(game, "A", wrath, reserve={"C": 4, "W": 2})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["graveyard"] * 2, [self.current(game, card).zone for card in (aura, creature)])
        self.cast_for(game, "A", army, reserve={"C": 3, "W": 1})
        self.resolve_top(game)
        existing = next(card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield")
        self.cast_for(game, "A", reward)
        pending = self.resolve(game)
        self.assertEqual(("aura.entry", ["A"]), (pending.kind, pending.actors))
        before = authoritative_state_hash(game.state)
        denied = game.act("pilot:A", {"action_id": "choose", "aura_target": self.current(game, creature).ref})
        self.assertFalse(denied.ok, denied.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(["graveyard"] * 2, [self.current(game, card).zone for card in (aura, creature)])
        game = self.replay(game, load=True)
        accepted = game.act("pilot:A", {"action_id": "choose", "aura_target": existing.ref})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["battlefield"] * 2, [self.current(game, card).zone for card in (aura, creature)])
        self.assertEqual(existing.object_id, self.current(game, aura).attached_to)
        self.replay(game, load=True)

    def _arrival_scene(self, seed, *subjects):
        """Use the selected catalogue and record actual departures before the command checkpoint."""
        if self.db is type(self).db:
            self.db = CardDatabase(resolve_pinned_card_db())
            self.addCleanup(self.db.close)
        game = self.session(seed)
        spell = self.add(game.engine, "Assimilate the Wounded", zone="hand")
        self.assert_closed(game, spell)
        cards = [self.add(game.engine, name, seat=seat, ref=f"arrival-{seat}-{i}")
                 for i, (seat, name) in enumerate(subjects)]
        if cards:
            ZoneTransitionOwner(game.engine).move_cards_simultaneously(
                tuple((card.object_id, "graveyard") for card in cards), reason="Battlefield departures",
            )
        return game, spell, [self.current(game, card) for card in cards]

    def _graveyard_groups(self, game, spell):
        self.priority(game, "A")
        schema = self.action(game, "A", self.current(game, spell))["target_schema"]
        return {row["id"]: set(row["legal_refs"]) for row in schema["groups"]}

    @staticmethod
    def _chosen(*cards):
        return [{"group": "seat_" + card.owner.casefold(), "ref": card.ref} for card in cards]

    def test_graveyardborg_zero_and_grouped_targets(self):
        for count in (0, 1, 3):
            with self.subTest(count=count):
                game, spell, cards = self._arrival_scene(
                    70172400 + count, ("B", "Grizzly Bears"), ("C", "Grizzly Bears"), ("D", "Memnite"),
                )
                scenario.prepare_checkpoint(self, game, active="C", mana={"B": 1, "C": 2})
                self.assertEqual({"seat_b": {cards[0].ref}, "seat_c": {cards[1].ref}, "seat_d": {cards[2].ref}},
                                 self._graveyard_groups(game, spell))
                self.cast_for(game, "A", spell, self._chosen(*reversed(cards[:count])))
                item, = game.state.stack
                self.assertEqual([card.ref for card in cards[:count]], item.targets)
                self.assertEqual({"seat_b", "seat_c", "seat_d"}, set(item.context["target_groups"]))
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", self.current(game, spell).zone)
                for index, card in enumerate(cards):
                    now = self.current(game, card)
                    if index < count:
                        self.assertEqual(("battlefield", "A", card.owner, {"+1/+1": 1}),
                                         (now.zone, now.controller, now.owner, now.counters))
                    else:
                        self.assertEqual(("graveyard", {}), (now.zone, now.counters))
                self.replay(game, load=True)

        game, spell, _ = self._arrival_scene(70172404)
        scenario.prepare_checkpoint(self, game, mana={"B": 1, "C": 2})
        self.assertEqual({"seat_b": set(), "seat_c": set(), "seat_d": set()}, self._graveyard_groups(game, spell))
        self.cast_for(game, "A", spell)
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_graveyardborg_rejects_duplicate_and_foreign_targets(self):
        from quorune.team import TeamLedger

        game, spell, (own, one, two, rock, other) = self._arrival_scene(
            70172405, ("A", "Grizzly Bears"), ("B", "Memnite"), ("B", "Grizzly Bears"),
            ("C", "Sol Ring"), ("D", "Grizzly Bears"),
        )
        scenario.prepare_checkpoint(self, game, mana={"B": 1, "C": 2})
        self.assertEqual({"seat_b": {one.ref, two.ref}, "seat_c": set(), "seat_d": {other.ref}},
                         self._graveyard_groups(game, spell))
        for targets in (
            self._chosen(own), self._chosen(one, one), self._chosen(one, two), self._chosen(rock),
            {"seat_a": []}, {"seat_b": [one.ref], "invented": []},
            self._chosen(one, two, other, own), [one.ref],
            [{"group": "seat_c", "ref": other.ref}], [{"group": "seat_b", "ref": own.ref}],
            [{"group": "seat_b", "ref": one.ref}, {"group": "seat_d", "ref": one.ref}],
            [{"group": "seat_b", "ref": one.ref, "owner_seat": "D"}],
        ):
            with self.subTest(targets=targets):
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
                    "action_id": self.action(game, "A", spell)["id"], "targets": targets, "pay": "auto",
                })
        with patch.object(TeamLedger, "read", return_value=TeamLedger(pairs=(("A", "B"), ("C", "D")))):
            bound = bind_opponent_arrival_targets(game.engine, "A", opponent_arrival_target_schema())
            self.assertEqual(["C", "D"], [row["owner_seat"] for row in bound["groups"]])
        self.cast_for(game, "A", spell, self._chosen(two, other))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", self.current(game, one).zone)
        self.replay(game, load=True)

    def test_graveyardborg_arrival_history_and_incarnation(self):
        game, spell, _ = self._arrival_scene(70172406)
        theft = self.add(game.engine, "Act of Treason", zone="hand")
        wrath = self.add(game.engine, "Wrath of God", zone="hand")
        borrowed = self.add(game.engine, "Grizzly Bears", seat="B")
        own = self.add(game.engine, "Memnite")
        old = self.add(game.engine, "Grizzly Bears", ref="old-grave", seat="C", zone="graveyard")
        scenario.prepare_checkpoint(self, game, theft, wrath, mana={"R": 1, "W": 2, "C": 6, "B": 1})
        self.cast_for(game, "A", theft, [borrowed.ref], reserve={"C": 4, "W": 2, "B": 1})
        self.resolve_top(game)
        self.assertEqual("A", self.current(game, borrowed).controller)
        self.cast_for(game, "A", wrath, reserve={"C": 2, "B": 1})
        self.resolve_top(game)
        grave = self.current(game, borrowed)
        incarnation = grave.logical_object_id
        self.assertEqual(("graveyard", "B"), (grave.zone, grave.owner))
        self.assertEqual({"seat_b": {grave.ref}, "seat_c": set(), "seat_d": set()},
                         self._graveyard_groups(game, spell))
        self.cast_for(game, "A", spell, self._chosen(grave))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        restored = self.current(game, borrowed)
        self.assertNotEqual(incarnation, restored.logical_object_id)
        self.assertEqual(("battlefield", "A", "B"), (restored.zone, restored.controller, restored.owner))
        self.assertEqual(["graveyard", "graveyard"], [self.current(game, card).zone for card in (own, old)])
        self.replay(game, load=True)

    def test_graveyardborg_history_controls(self):
        from quorune.target_history import target_graveyard_battlefield_arrival_matches

        game, spell, (stale, current) = self._arrival_scene(70172407, ("B", "Grizzly Bears"), ("B", "Memnite"))
        old = stale.logical_object_id
        milled = self.add(game.engine, "Memnite", seat="D", zone="library")
        discarded = self.add(game.engine, "Grizzly Bears", seat="C", zone="hand", ref="discarded-card")
        for card, destination in ((stale, "hand"), (stale, "graveyard"), (milled, "graveyard"), (discarded, "graveyard")):
            game.engine.move_card(card.object_id, destination, semantic_events=True)
        self.assertNotEqual(old, self.current(game, stale).logical_object_id)
        scenario.prepare_checkpoint(self, game, mana={"B": 1, "C": 2})
        self.assertEqual({"seat_b": {current.ref}, "seat_c": set(), "seat_d": set()},
                         self._graveyard_groups(game, spell))
        seq, history = game.state.turn_sequence, game.state.turn_history
        for facts, turn, owner in ((None, seq, "B"), (history, seq + 1, "B"), (history, seq, "C"),
                                   (replace(history, events=[], arrival_history_version=None, graveyard_type_history_version=None), seq, "B")):
            self.assertFalse(target_graveyard_battlefield_arrival_matches(
                history=facts, turn_sequence=turn, actor="A", card=current, owner_seat=owner,
            ))
        for card in (stale, milled, discarded):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
                "action_id": self.action(game, "A", spell)["id"], "pay": "auto",
                "targets": self._chosen(self.current(game, card)),
            })
        self.cast_for(game, "A", spell, self._chosen(current))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", self.current(game, current).zone)
        self.replay(game, load=True)

    def test_graveyardborg_mixed_and_all_illegal(self):
        for all_illegal in (False, True):
            with self.subTest(all_illegal=all_illegal):
                game, spell, (lost, alternative, survivor) = self._arrival_scene(
                    70172410 + all_illegal, ("B", "Grizzly Bears"), ("B", "Memnite"), ("C", "Grizzly Bears"),
                )
                cremate = self.add(game.engine, "Cremate", seat="D", zone="hand")
                self.prepare(game, mana={"C": 2, "B": 1})
                game.state.players["D"].mana_pool["B"] = 1
                self.checkpoint(game)
                chosen = [lost] if all_illegal else [lost, survivor]
                self.cast_for(game, "A", spell, self._chosen(*chosen))
                self.cast_for(game, "D", cremate, [lost.ref])
                self.resolve_top(game)
                self.assertEqual("exile", self.current(game, lost).zone)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", self.current(game, alternative).zone)
                self.assertEqual("graveyard" if all_illegal else "battlefield", self.current(game, survivor).zone)
                self.assertEqual(all_illegal, any(event.details.get("reason") == "all targets illegal on resolution"
                                                  for event in game.state.events))
                self.assertEqual([] if all_illegal else [1], [
                    event.details["affected_count"] for event in game.state.events
                    if event.code == "effect.public_zone_move_set"
                ])
                self.replay(game, load=True)

    def test_graveyardborg_copies_and_retargeting(self):
        game, spell, (own, original, alternate, other) = self._arrival_scene(
            70172412, ("B", "Memnite"), ("C", "Grizzly Bears"), ("C", "Memnite"), ("D", "Grizzly Bears"),
        )
        copy = self.add(game.engine, "Twincast", seat="B", zone="hand")
        self.prepare(game, mana={"B": 1, "C": 2})
        game.state.players["B"].mana_pool["U"] = 2
        self.checkpoint(game)
        self.cast_for(game, "A", spell, self._chosen(own, original))
        self.cast_for(game, "B", copy, [game.state.stack[-1].ref])
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["B"]), (pending.kind, pending.actors))
        game = self.replay(game, load=True)
        for targets in ([other.ref], [own.ref, other.ref], [own.ref, alternate.ref, other.ref],
                        [{"group": "seat_b", "ref": own.ref}, alternate.ref]):
            assert_rejected_action_preserves_state_hash(
                self, game, "pilot:B", {"action_id": "choose", "targets": targets},
            )
        # B can keep the inherited B slot even though it is now illegal, and change the C slot.
        scenario.accepted_action(self, game.act, "pilot:B", {
            "action_id": "choose", "targets": [own.ref, alternate.ref],
        })
        copied = game.state.stack[-1]
        self.assertEqual(("spell_copy", "B"), (copied.kind, copied.controller))
        self.assertEqual({"seat_b": [own.ref], "seat_c": [alternate.ref], "seat_d": []},
                         copied.context["target_groups"])
        self.resolve_top(game)
        self.assertEqual(("battlefield", "B", "C"), (self.current(game, alternate).zone,
                         self.current(game, alternate).controller, self.current(game, alternate).owner))
        self.assertEqual("graveyard", self.current(game, own).zone)
        self.assertIsNone(self.resolve(game))
        for card in (own, original):
            now = self.current(game, card)
            self.assertEqual(("battlefield", "A", 1), (now.zone, now.controller, now.counters["+1/+1"]))
        self.assertEqual("graveyard", self.current(game, other).zone)
        self.replay(game, load=True)

    def test_graveyardborg_simultaneous_entry(self):
        game, spell, (warden, bear) = self._arrival_scene(70172413, ("B", "Soul Warden"), ("C", "Grizzly Bears"))
        scenario.prepare_checkpoint(self, game, warden, mana={"B": 1, "C": 2})
        self.cast_for(game, "A", spell, self._chosen(warden, bear))
        batches = []
        publish = ZoneTransitionOwner._publish_simultaneous_zone_batch

        def observe(owner, snapshots, *args, **kwargs):
            arriving = {}
            for card, departure in snapshots:
                if card.zone == "battlefield":
                    data = owner.host._effective_card_data(card)
                    types, subtypes, _ = owner.host._type_parts(data["type_line"])
                    arriving[card.object_id] = (departure.origin, card.controller, dict(card.counters), types, subtypes)
            if arriving:
                batches.append(arriving)
            return publish(owner, snapshots, *args, **kwargs)

        with patch.object(ZoneTransitionOwner, "_publish_simultaneous_zone_batch", observe):
            self.resolve_top(game)
        arrival = ("graveyard", "A", {"+1/+1": 1}, {"artifact", "creature"}, {"borg"})
        self.assertEqual([{warden.object_id: arrival, bear.object_id: arrival}], batches)
        effects = [effect for effect in game.state.continuous_effects
                   if effect.effect_id.startswith("assimilation:")]
        self.assertEqual(2, len(effects))
        self.assertEqual(1, len({effect.timestamp for effect in effects}))
        self.assertTrue(all(len(effect.locked_objects) == 1 for effect in effects))
        self.assertEqual(
            {self.current(game, card).logical_object_id for card in (warden, bear)},
            {effect.locked_objects[0].logical_object_id for effect in effects},
        )
        self.assertEqual(1, self.trigger_count(game, warden))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(41, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_graveyardborg_entry_replacements(self):
        for index, (provider, destination, count) in enumerate((
            ("Solemnity", "battlefield", 0), ("Doubling Season", "battlefield", 2),
            ("Containment Priest", "exile", 0),
        )):
            with self.subTest(provider=provider):
                game, spell, (card,) = self._arrival_scene(70172420 + index, ("B", "Grizzly Bears"))
                replacement = self.add(game.engine, provider)
                scenario.prepare_checkpoint(self, game, replacement, mana={"B": 1, "C": 2})
                self.cast_for(game, "A", spell, self._chosen(card))
                self.assertIsNone(self.resolve(game))
                now = self.current(game, card)
                self.assertEqual((destination, count), (now.zone, now.counters.get("+1/+1", 0)))
                types, subtypes, _ = game.engine._type_parts(game.engine._effective_card_data(now)["type_line"])
                if destination == "battlefield":
                    self.assertEqual(({"artifact", "creature"}, {"borg"}), (types, subtypes))
                else:
                    self.assertEqual(({"creature"}, {"bear"}), (types, subtypes))
                self.replay(game, load=True)

        for scales_first in (False, True):
            with self.subTest(scales_first=scales_first):
                game, spell, (card,) = self._arrival_scene(70172423 + scales_first, ("D", "Grizzly Bears"))
                scales = self.add(game.engine, "Hardened Scales")
                season = self.add(game.engine, "Doubling Season")
                scenario.prepare_checkpoint(self, game, scales, season, mana={"B": 1, "C": 2})
                self.cast_for(game, "A", spell, self._chosen(card))
                decision = self.resolve(game)
                self.assertEqual(("replacement.order", ["A"]), (decision.kind, decision.actors))
                self.assertEqual("graveyard", self.current(game, card).zone)
                game = self.replay(game, load=True)
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                first = scales if scales_first else season
                option, = [row for row in options if row["source"] == first.ref]
                command = {"action_id": "choose", "replacement": option["id"]}
                assert_rejected_action_preserves_state_hash(self, game, "pilot:D", command)
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "replacement": "forged"})
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertIsNone(self.resolve(game))
                self.assertEqual({"+1/+1": 4 if scales_first else 3}, self.current(game, card).counters)
                self.replay(game, load=True)

    def test_graveyardborg_type_and_subtype_preservation(self):
        game, spell, (arbor, hound) = self._arrival_scene(
            70172425, ("B", "Dryad Arbor"), ("D", "Isamaru, Hound of Konda"),
        )
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Solemnity")
        self.prepare(game, mana={"C": 2, "B": 1})
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        self.cast_for(game, "A", spell, self._chosen(arbor, hound))
        self.assertIsNone(self.resolve(game))

        def parts(card):
            data = game.engine._effective_card_data(self.current(game, card))
            return game.engine._type_parts(data["type_line"])

        self.assertEqual(({"artifact", "land", "creature"}, {"forest", "borg"}, set()), parts(arbor))
        self.assertEqual(({"artifact", "creature"}, {"borg"}, {"legendary"}), parts(hound))
        self.assertFalse(self.current(game, arbor).counters)
        self.assertEqual({"G"}, set(game.engine._effective_card_data(self.current(game, arbor))["colors"]))
        self.cast_for(game, "B", bounce, [self.current(game, arbor).ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", self.current(game, arbor).zone)
        self.assertEqual(({"land", "creature"}, {"forest", "dryad"}, set()), parts(arbor))
        self.assertEqual({"borg"}, parts(hound)[1])
        self.replay(game, load=True)

    def test_graveyardborg_authority_and_privacy(self):
        from quorune.public_zone_moves import PublicZoneMoveError, opponent_graveyard_assimilation_spec

        game, spell, (eligible,) = self._arrival_scene(70172426, ("B", "Grizzly Bears"))
        private = self.add(game.engine, "Island", seat="C", zone="hand", ref="unrevealed-card")
        scenario.prepare_checkpoint(self, game, mana={"B": 1, "C": 2})
        command = {"action_id": self.action(game, "A", spell)["id"], "pay": "auto", "targets": self._chosen(eligible)}
        for actor in ("pilot:B", "spectator"):
            assert_rejected_action_preserves_state_hash(self, game, actor, command)
        for principal in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
            self.assertNotIn(private.ref, json.dumps(game.packet(principal, full=True)))
        scenario.accepted_action(self, game.act, "pilot:A", command)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        item, = game.state.stack
        program = game.engine.semantics.get(item.semantic_key)
        original = item.context["target_schema_override"]
        first, *rest = original["groups"]
        for changed in ({"max": 2}, {"owner_seat": "A"}, {"min": False}, {"id": "seat_d"},
                        {"graveyard_from_battlefield_this_turn": False}):
            forged = {**original, "groups": [{**first, **changed}, *rest]}
            altered = replace(item, context={**item.context, "target_schema_override": forged})
            with self.assertRaises(GameRuleError):
                game.engine._stack_target_schema(altered, program)
        snapshot = item.context["target_snapshots"][eligible.ref]
        for field in ("object_id", "zone_change_counter", "category"):
            with self.subTest(missing_identity=field), self.assertRaises(GameRuleError):
                incomplete = {key: value for key, value in snapshot.items() if key != field}
                altered = replace(item, context={**item.context, "target_snapshots": {eligible.ref: incomplete}})
                game.engine._stack_target_schema(altered, program)
        context = {key: value for key, value in item.context.items() if key != "target_schema_override"}
        with self.assertRaises(GameRuleError):
            game.engine._stack_target_schema(replace(item, context=context), program)
        before = authoritative_state_hash(game.state)
        with self.assertRaises(PublicZoneMoveError):
            from quorune.public_zone_moves import resolve_public_zone_move_set
            resolve_public_zone_move_set(
                game.engine, actor="A", reason="Forged unbound resolution", source_ref=spell.ref,
                spec=replace(opponent_graveyard_assimilation_spec(), target_refs=(eligible.ref,)),
            )
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertIsNone(self.resolve(game))
        for principal in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
            packet = json.dumps(game.packet(principal, full=True))
            self.assertNotIn(private.ref, packet)
            self.assertIn(self.current(game, eligible).ref, packet)
        self.replay(game, load=True)

    def test_graveyardborg_rollback_and_replay(self):
        from quorune.record_checkpoint import RECORD_SCHEMA_VERSION

        game, spell, cards = self._arrival_scene(70172427, ("C", "Grizzly Bears"), ("D", "Memnite"))
        scenario.prepare_checkpoint(self, game, mana={"B": 1, "C": 2})
        self.cast_for(game, "A", spell, self._chosen(*cards))
        for _ in range(3):
            scenario.accepted_action(self, game.act, game.pending_principals()[0], {"action_id": "pass"})
        self.assertEqual(3, RECORD_SCHEMA_VERSION)
        game = self.replay(game, load=True)
        attempted = []

        def interrupt(owner, snapshots, *args, **kwargs):
            attempted.append({card.object_id: (card.zone, card.counters.get("+1/+1")) for card, _ in snapshots})
            raise GameRuleError("Injected failure after entry and before ETB publication")

        with patch.object(ZoneTransitionOwner, "_publish_simultaneous_zone_batch", interrupt):
            assert_rejected_action_preserves_state_hash(self, game, game.pending_principals()[0], {"action_id": "pass"})
        self.assertEqual([{card.object_id: ("battlefield", 1) for card in cards}], attempted)
        self.assertEqual(["graveyard", "graveyard"], [self.current(game, card).zone for card in cards])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        for card in cards:
            now = self.current(game, card)
            self.assertEqual(("battlefield", "A", {"+1/+1": 1}), (now.zone, now.controller, now.counters))
        self.replay(game, load=True)

    def test_graveyardborg_source_and_dependency_controls(self):
        from quorune.public_zone_moves import PublicZoneMoveError, PublicZoneMoveSetSpec
        from quorune.replacement.immutable import thaw_value

        game, spell, _ = self._arrival_scene(70172428)
        record = self.db.lookup("Assimilate the Wounded", fuzzy=False)
        self.assertEqual("2147101f-d24a-45bb-a141-b69ef7841f53", record.oracle_id)
        self.assertEqual(("Instant", "{2}{B}"), (record.type_line, record.mana_cost))
        self.assertEqual(
            "For each opponent, assimilate up to one target creature card from that player's graveyard "
            "that was put there from the battlefield this turn. (Put it onto the battlefield under your "
            "control with a +1/+1 counter. It's a Borg artifact creature and loses all other creature types.)",
            record.oracle_text,
        )
        ruling, = self.db.rulings(record)
        self.assertIn("Artifact Land Creature \u2013 Forest Borg", ruling.comment)
        exact = self.assert_requires_capability(record.oracle_id, ARRIVAL_CAPABILITY)
        node, = exact.faces[0].nodes
        self.assertEqual(record.oracle_text, node.text)
        self.assertEqual((0, len(record.oracle_text)), (node.span.start, node.span.end))
        self.assertTrue(node.lowerable)
        program, = game.engine.semantics.programs_for_oracle(spell.oracle_id)
        effect, = map(thaw_value, program.effects)
        self.assertEqual(("resolve", "stack", "move_public_zone_set", "$source"),
                         (program.event, program.active_zone, effect["op"], effect["source"]))
        raw = effect["set"]
        self.assertEqual((19, "owner", "opponents", "actor", "$targets"),
                         (raw["schema_version"], raw["relation_axis"], raw["seat_relation"],
                          raw["battlefield_controller"], raw["target_refs"]))
        self.assertEqual(raw, PublicZoneMoveSetSpec.from_dict(raw).to_dict())
        opts = dict(capability_registry=self.registry, profile="commander_review")
        for change in ({"schema_version": 8}, {"seat_relation": "any"}, {"battlefield_controller": "owner"},
                       {"battlefield_tapped": True}, {"target_refs": None}, {"target_refs": ["T", "T"]},
                       {"target_refs": ["$target.0"]}, {"target_seat": "B"}, {"unknown": True}):
            with self.subTest(change=change), self.assertRaises(PublicZoneMoveError):
                PublicZoneMoveSetSpec.from_dict({**raw, **change})
        for key in (*ARRIVAL_DEPENDENCIES, "zone.move.fixed_public_set", "condition.history.fixed_public_query"):
            with self.subTest(withdrawn=key):
                self.assertIn(key, program.capability_dependencies)
                dependencies = [dep for dep in program.capability_dependencies if dep != key]
                changed = replace(program, capability_dependencies=dependencies,
                                  capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict())
                self.assertFalse(bind_semantic_program_runtime(changed, **opts)["strict"])
        schema = thaw_value(program.target_schema)
        group, = schema["groups"]
        for altered in (
            replace(program, effects=[{**effect, "set": {**raw, "target_refs": []}}]),
            replace(program, effects=[{**effect, "source": "$controller"}]),
            replace(program, target_schema={**schema, "groups": [{**group, "max": True}]}),
            replace(program, target_schema={**schema, "globally_distinct": False}),
            replace(program, target_schema={**schema, "groups": [{**group, "owner_relation": "you"}]}),
            replace(program, target_schema=None),
        ):
            self.assertFalse(bind_semantic_program_runtime(altered, **opts)["strict"])
        for old, new in (("up to one", "up to two"), ("opponent", "player"), ("battlefield this turn", "hand this turn"),
                         ("this turn", "this game"), ("creature card", "permanent card")):
            mutant = replace(record, oracle_text=record.oracle_text.replace(old, new, 1))
            self.assertNotEqual("exact", compile_oracle_card(
                mutant, capability_registry=self.registry, capability_profile="commander_review",
            ).status)
