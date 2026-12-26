"""Commander entry and attack use the declared physical designation and current control."""

import scenario_protocol_fixture as scenario
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from fixture_db_support import write_fixture_card_subset
from inherited_composition_fixture import InheritedNativeFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.commander_zones import commit_commander_zone_choice_decline, pending_commander_zone_state_choices
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.owned_commander_occurrences import (
    CONTROLLED_CAPABILITY, COUNTER_LAND_CAPABILITY, controlled_commander_event_condition,
    is_closed_commander_counter_land_program, owned_commander_event_condition,
)
from scripts.build_test_database import build_fixture_database


CHOIRMASTER = "Norn's Choirmaster"
RAND = "Janice Rand, Essential Aide"
RAND_ID = "2130193c-3518-4a7d-9cb3-ea65aec845b4"
PARTNERS = ("Rograkh, Son of Rohgahh", "Ishai, Ojutai Dragonspeaker")


class NornsChoirmasterTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        support = [
            write_fixture_card_subset(fixtures, folder, name, cards) for name, cards in (
                ("bound-effect-program-cards.json", {"Generic Bound Plains", "Generic Bound Counter Doubler", "Murder"}),
                ("pinned-ci-backfill-part-01-cards.json", {RAND}),
                ("announced-reinforce-cards.json", {"Solemnity", "Forest", "Plains", "Island", "Swamp", "Mountain"}),
                ("activation-paid-creature-subtype-cards.json", {"Cloudshift"}),
                ("entry-live-permanent-counter-transfer-cards.json", {"Rise of the Dark Realms"}),
                ("announced-populate-cards.json", {"Soul Warden"}),
                ("opponent-creature-death-low-toughness-draw-cards.json", {"Reins of Power"}),
                ("hybrid-resolution-payment-cards.json", {"Alesha, Who Smiles at Death"}),
                ("ainok-strike-leader-cards.json", {"Jace Beleren"}),
                ("distinct-land-names-cards.json", {"Field of the Dead"}),
                ("external-entry-tapped-cards.json", {"Spelunking"}),
            )
        ]
        path = folder / "choirmaster.sqlite3"
        build_fixture_database([fixtures / "norns-choirmaster-cards.json", *support], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(CHOIRMASTER, [
            *(DeckEntry(name, 1, "commander") for name in PARTNERS), DeckEntry("Generic Bound Plains", 30),
        ], list(PARTNERS))

    def _commander(self, game, seat="A", name=PARTNERS[0]):
        card, = (c for c in game.state.cards.values() if c.owner == seat and c.is_commander and c.printed_name == name)
        return card

    def _in_graveyard(self, game, commander):
        from quorune.zone_transitions import ZoneTransitionOwner

        card = ZoneTransitionOwner(game.engine).move_card(commander.object_id, "graveyard", log=False)
        choice, = pending_commander_zone_state_choices(
            (card,), active_seats=game.engine.active_seats, apnap_order=game.engine.apnap_order(),
        )
        commit_commander_zone_choice_decline(card, choice)

    def _rand_game(self, seed, *, prefix=(), exact=False):
        game = self.session(seed)
        source = self.add(game.engine, RAND)
        self.assertEqual(RAND_ID, source.oracle_id)
        self.assert_closed(game, source)
        if exact:
            for oid in tuple(game.state.players["A"].zones["library"]):
                game.engine.move_card(oid, "exile", log=False)
        revealed = []
        for index, name in reversed(tuple(enumerate(prefix))):
            card = self.add(game.engine, name, zone="library", ref=f"rand-prefix-{index}")
            card.known_to.clear()
            card.revealed_to.clear()
            revealed.insert(0, card)
        return game, source, revealed

    def _entry_trigger(self, game, source, mana=None):
        commander = self._commander(game)
        scenario.prepare_checkpoint(self, game, source, mana=mana or {})
        self.cast_for(game, "A", commander)
        self.resolve_top(game)
        item, = game.state.stack
        self.assertEqual(("permanent.enter", commander.ref, "A", source.object_id),
                         (item.context["event"], item.context["card"], item.controller, item.source_object_id))
        self.assertFalse(item.targets)
        return commander

    def test_controlled_commander_arrivals_count_each_designation_and_replay(self):
        # A designated Janice sees her own entry. An ordinary legendary duplicate does not qualify.
        deck = DeckDefinition("Entry commander", [
            DeckEntry(RAND, 1, "commander"), DeckEntry("Forest", 30),
        ], [RAND])
        with patch.object(self, "deck", deck):
            game = self.session(311760)
        janice = self._commander(game, name=RAND)
        self.assertEqual(RAND_ID, janice.oracle_id)
        scenario.prepare_checkpoint(self, game, janice, mana={"C": 3, "G": 1})
        self.cast_for(game, "A", janice)
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, janice))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[janice.object_id].counters["+1/+1"])
        self.replay(game, load=True)

        game, source, _ = self._rand_game(311761)
        ordinary = self.add(game.engine, PARTNERS[0], zone="hand", ref="undesignated-copy")
        scenario.prepare_checkpoint(self, game, source)
        self.cast_for(game, "A", ordinary)
        self.resolve_top(game)
        self.assertFalse(game.state.cards[ordinary.object_id].is_commander)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

        # One of A's partners and C's borrowed commander enter together. C also controls
        # an observer, which must ignore its owner's commander entering under A's control.
        game, source, _ = self._rand_game(311762)
        borrowed = self._commander(game, "C", PARTNERS[1])
        own = self._commander(game)
        for card in (own, borrowed):
            self._in_graveyard(game, card)
        foreign = self.add(game.engine, RAND, seat="C", ref="owner-observer")
        watcher = self.add(game.engine, "Soul Warden", seat="B")
        spell = self.add(game.engine, "Rise of the Dark Realms", zone="hand")
        scenario.prepare_checkpoint(self, game, source, foreign, watcher, spell, mana={"C": 7, "B": 2})
        self.cast_for(game, "A", spell)
        self.resolve_top(game)
        # The two identical life gains can be automatically ordered by the production profile.
        for _ in range(2):
            if game.state.pending_decision.kind != "trigger.order":
                break
            group = game.state.pending_trigger_batches[0].groups[0]
            self.assertIn(group.controller, ("A", "B"))
            refs = [item.ref for item in group.items]
            self.assertEqual(2, len(refs))
            command = {"action_id": "order", "triggers": refs}
            assert_rejected_action_preserves_state_hash(self, game, "pilot:D", command)
            scenario.accepted_action(self, game.act, "pilot:" + group.controller, command)
        self.assertEqual(["A", "A", "B", "B"], [item.controller for item in game.state.stack])
        self.assertEqual(0, self.trigger_count(game, foreign))
        self.assertEqual({own.ref, borrowed.ref}, {item.context["card"] for item in game.state.stack
                                                    if item.source_object_id == source.object_id})
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        for card in (own, borrowed):
            current = game.state.cards[card.object_id]
            self.assertEqual(("A", 1), (current.controller, current.counters["+1/+1"]))
        self.replay(game, load=True)

    def test_controlled_commander_attack_is_not_entry_attacking(self):
        game, source, _ = self._rand_game(311763)
        own = self._commander(game)
        borrowed = self._commander(game, "B", PARTNERS[1])
        for card in (own, borrowed):
            game.engine.move_card(card.object_id, "battlefield", controller="A", log=False, semantic_events=False)
            game.state.cards[card.object_id].acquired_control_turn_count = -1
        walker = self.add(game.engine, "Jace Beleren", seat="B")
        walker.counters["loyalty"] = 3
        battle_ref, = game.engine.create_token(
            "D", name="Besieged", battle_protector="C",
            characteristics={"type_line": "Token Battle — Siege", "defense": "3"},
        )
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(game.state.cards[own.object_id], walker.ref),
                           (game.state.cards[borrowed.object_id], battle_ref)])
        self.assertCountEqual([("creature.attacks", own.ref), ("creature.attacks", borrowed.ref)],
                              [(i.context["event"], i.context["card"]) for i in game.state.stack
                               if i.source_object_id == source.object_id])
        self.assertIsNone(self.resolve(game))
        for card in (own, borrowed):
            self.assertEqual(1, game.state.cards[card.object_id].counters["+1/+1"])
        self.replay(game, load=True)

        game, source, _ = self._rand_game(311764)
        other = self._commander(game, "B")
        game.engine.move_card(other.object_id, "battlefield", controller="B", log=False, semantic_events=False)
        steal = self.add(game.engine, "Act of Treason", zone="hand")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 2, "R": 1})
        self.cast_for(game, "A", steal, [other.ref])
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        self.attack(game, [(game.state.cards[other.object_id], "B")])
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[other.object_id].counters["+1/+1"])
        self.replay(game, load=True)

        game, source, _ = self._rand_game(311765)
        returning = self._commander(game)
        self._in_graveyard(game, returning)
        alesha = self.add(game.engine, "Alesha, Who Smiles at Death")
        alesha.acquired_control_turn_count = -1
        self.add(game.engine, "Plains")
        self.add(game.engine, "Swamp")
        scenario.prepare_checkpoint(self, game, source, alesha)
        self.attack(game, [(alesha, "B")])
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "targets": [returning.ref]})
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        price, = (row["id"] for row in options if row["id"] != "decline")
        for option in (price, "C"):
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": option})
        self.assertEqual("C", game.state.combat.attackers[returning.object_id])
        item, = game.state.stack
        self.assertEqual(("permanent.enter", returning.ref), (item.context["event"], item.context["card"]))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[returning.object_id].counters["+1/+1"])
        self.replay(game, load=True)
    def test_commander_counter_uses_original_subject_before_reveal(self):
        checked = set()
        for mode in ("ordinary", "double", "prevent", "blink", "source-gone", "control"):
            with self.subTest(mode=mode):
                game, source, cards = self._rand_game(311766, prefix=("Forest", "Plains"))
                mana = {}
                if mode in ("double", "prevent"):
                    self.add(game.engine, "Solemnity" if mode == "prevent" else "Generic Bound Counter Doubler")
                if mode in ("blink", "source-gone", "control"):
                    spell, mana = {
                        "blink": ("Cloudshift", {"W": 1}),
                        "source-gone": ("Murder", {"C": 1, "B": 2}),
                        "control": ("Reins of Power", {"C": 2, "U": 2}),
                    }[mode]
                    response = self.add(game.engine, spell, zone="hand")
                    if mode == "control":
                        self.add(game.engine, "Grizzly Bears", seat="B")
                commander = self._entry_trigger(game, source, mana)
                identity = game.state.cards[commander.object_id].logical_object_id
                if mode in ("blink", "source-gone", "control"):
                    target = {"blink": commander.ref, "source-gone": source.ref, "control": "B"}[mode]
                    self.cast_for(game, "A", response, [target])
                    self.resolve_top(game)
                    if mode == "blink":
                        self.assertNotEqual(identity, game.state.cards[commander.object_id].logical_object_id)
                        self.assertEqual(2, self.trigger_count(game, source))
                    elif mode == "control":
                        self.assertEqual("B", game.state.cards[commander.object_id].controller)
                        self.assertEqual("A", game.state.stack[-1].controller)
                    else:
                        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                start = len(game.state.events)
                self.assertIsNone(self.resolve(game))
                events = game.state.events[start:]
                looks = [i for i, e in enumerate(events) if e.code == "library.look"]
                placed = [i for i, e in enumerate(events) if e.code == "counter.add"
                          and e.details.get("object") == commander.ref and e.details.get("placed", 0)]
                self.assertEqual(2 if mode == "blink" else 1, len(looks))
                self.assertEqual(0 if mode == "prevent" else 1, len(placed))
                if placed:
                    self.assertLess(placed[0], looks[0])
                self.assertEqual({"prevent": 0, "double": 2}.get(mode, 1),
                                 game.state.cards[commander.object_id].counters.get("+1/+1", 0))
                self.assertNotIn("+1/+1", game.state.cards[source.object_id].counters)
                for land in cards[:len(looks)]:
                    current = game.state.cards[land.object_id]
                    self.assertEqual(("battlefield", "A", True), (current.zone, current.controller, current.tapped))
                self.replay(game, load=True)
                checked.add(mode)
        self.assertEqual({"ordinary", "double", "prevent", "blink", "source-gone", "control"}, checked)

    def test_commander_reveal_moves_first_land_without_spending_a_play(self):
        for mode, prefix in (
            ("first", ("Forest", "Island")), ("later", ("Grizzly Bears", "Forest", "Island")),
            ("replace", ("Forest", "Island")), ("empty", ()),
        ):
            with self.subTest(mode=mode):
                game, source, cards = self._rand_game(311767, prefix=prefix, exact=True)
                if mode == "replace":
                    self.add(game.engine, "Spelunking")
                if mode == "later":
                    self.add(game.engine, "Field of the Dead")
                    for name in ("Generic Bound Plains", "Plains", "Island", "Swamp", "Mountain"):
                        self.add(game.engine, name, ref="field-" + name)
                game.state.players["A"].land_plays_remaining = 0
                commander = self._entry_trigger(game, source)
                start = len(game.state.events)
                self.assertIsNone(self.resolve(game))
                player = game.state.players["A"]
                self.assertEqual(0, player.land_plays_remaining)
                self.assertEqual(1, game.state.cards[commander.object_id].counters["+1/+1"])
                looks = [event for event in game.state.events[start:] if event.code == "library.look"]
                if mode == "empty":
                    self.assertFalse(looks)
                    self.assertFalse(player.zones["library"])
                else:
                    index = 1 if mode == "later" else 0
                    looked, = looks
                    self.assertEqual([c.object_id for c in cards[:index + 1]], list(looked.changed_objects))
                    entered = game.state.cards[cards[index].object_id]
                    self.assertEqual(("battlefield", "A", mode != "replace"),
                                     (entered.zone, entered.controller, entered.tapped))
                    self.assertEqual(cards[-1].object_id, player.zones["library"][-1])
                    if mode == "later":
                        self.assertEqual(1, sum(game.state.cards[oid].printed_name == "Zombie Token"
                                                for oid in player.zones["battlefield"]))
                self.replay(game, load=True)

    def test_commander_random_bottom_preserves_unseen_suffix_and_privacy(self):
        for hit in (True, False):
            orders = set()
            for seed in (311768, 311769, 311770):
                with self.subTest(hit=hit, seed=seed):
                    names = ("Grizzly Bears",) * 6 + (("Plains", "Island", "Forest") if hit else ())
                    game, source, cards = self._rand_game(seed, prefix=names, exact=True)
                    self._entry_trigger(game, source)
                    before = game.state.players["A"].stats.get("shuffle_count", 0)
                    for seat in ("A", "B"):
                        assert_rejected_action_preserves_state_hash(
                            self, game, "pilot:" + seat, {"action_id": "choose", "order": [cards[0].ref]},
                        )
                    start = len(game.state.events)
                    self.assertIsNone(self.resolve(game))
                    looked, = (e for e in game.state.events[start:] if e.code == "library.look")
                    self.assertEqual(6 + int(hit), looked.details["count"])
                    self.assertEqual([c.object_id for c in cards[:6 + int(hit)]], list(looked.changed_objects))
                    self.assertTrue({"A", "B", "C", "D", "spectator"} <= set(looked.visibility))
                    player = game.state.players["A"]
                    self.assertEqual(before, player.stats.get("shuffle_count", 0))
                    library = player.zones["library"]
                    self.assertCountEqual([c.object_id for c in cards[:6]], library[:6])
                    self.assertEqual([c.object_id for c in reversed(cards[7:])], library[6:])
                    orders.add(tuple(library[:6]))
                    for card in cards[:6]:
                        current = game.state.cards[card.object_id]
                        self.assertEqual(("library", [], []), (current.zone, current.known_to, current.revealed_to))
                    for seat in "ABCD":
                        view = game.packet("pilot:" + seat, full=True)["state"]["players"]["A"]
                        self.assertFalse(view.get("known_top"))
                    self.replay(game, load=True)
            self.assertGreater(len(orders), 1)

    def test_commander_counter_reveal_pair_requires_exact_subscription(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program

        game, _, _ = self._rand_game(311771)
        record = self.db.lookup(RAND, fuzzy=False)
        for dep in (COUNTER_LAND_CAPABILITY, "counter.producer.fixed_event_object",
                    "trigger.subscription.fixed_multi_event", "library.select.reveal_until_controller"):
            with self.subTest(dependency=dep):
                self.assert_shared_capability_required(RAND_ID, dep)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        node, = ir.faces[0].nodes
        self.assertEqual(record.oracle_text, record.oracle_text[node.span.start:node.span.end])
        self.assertEqual(controlled_commander_event_condition(), node.event_condition)
        self.assertTrue(node.lowerable)
        with patch("quorune.compiler.fixed_public_multi_event_bindings.controlled_commander_counter_land_node",
                   return_value=None):
            missing = compile_oracle_card(record, capability_registry=self.registry,
                                          capability_profile="commander_review")
            self.assertNotEqual("exact", missing.status)
        program = compile_best_available_card_program(
            self.db, record, semantic_registry=game.engine.semantics,
            capability_registry=self.registry, capability_profile="commander_review",
        )
        binding = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(binding["strict_capability_ready"])
        trigger, = game.engine.semantics.programs_for_oracle(RAND_ID)
        self.assertTrue(is_closed_commander_counter_land_program(trigger))
        counter, reveal = trigger.effects
        self.assertEqual(("place_counters", "$event.counter_object", "+1/+1", 1),
                         tuple(counter[key] for key in ("op", "card", "counter", "amount")))
        self.assertEqual(("reveal_until_library_selection", "battlefield", True, "library_bottom", "random"),
                         tuple(reveal[key] for key in ("op", "selected_destination", "entry_tapped",
                                                        "remainder_destination", "remainder_order")))
        # The primary event must match the first subscription before runtime binding.
        with self.assertRaisesRegex(ValueError, "primary event must match its first subscription"):
            replace(trigger, event="creature.attacks")
        for change in ({"event_condition": owned_commander_event_condition()},
                       {"effects": [reveal, counter]}, {"effects": [counter]},
                       {"effects": [counter, {**reveal, "stop_count": 2}]},
                       {"effects": [counter, {**reveal, "remainder_order": "chosen"}]},
                       {"effects": [{**counter, "card": "$source.zone_object"}, reveal]}):
            with self.subTest(change=change):
                mutated = replace(trigger, **change)
                self.assertFalse(is_closed_commander_counter_land_program(mutated))
                self.assertFalse(bind_semantic_program_runtime(
                    mutated, capability_registry=self.registry, profile="commander_review",
                )["strict"])
        for old, new in (("you control", "you own"), ("a land card", "a creature card"),
                         ("random order.", "random order. Draw a card.")):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
            result = compile_oracle_card(changed, capability_registry=self.registry, capability_profile="commander_review")
            self.assertNotEqual("exact", result.status)

    def test_norns_choirmaster_proliferates_for_own_entry_and_a_borrowed_commander_attack(self):
        game = self.session(311752)
        choir = self.add(game.engine, CHOIRMASTER)
        marker = self.add(game.engine, "Grizzly Bears", ref="choir-counter-holder")
        marker.acquired_control_turn_count = -1
        marker.counters["+1/+1"] = 1
        steal = self.add(game.engine, "Act of Treason", zone="hand", ref="choir-control")
        own, = (card for card in game.state.cards.values()
                if card.owner == "A" and card.is_commander and card.printed_name == PARTNERS[1])
        other, = (card for card in game.state.cards.values()
                  if card.owner == "B" and card.is_commander and card.printed_name == PARTNERS[0])
        game.engine.move_card(other.object_id, "battlefield", controller="B", log=False, semantic_events=False)
        scenario.prepare_checkpoint(self, game, choir, mana={"C": 4, "W": 1, "U": 1, "R": 1})
        self.cast_for(game, "A", own)
        self.resolve_top(game)
        first, = [row for row in game.state.stack if row.source_object_id == choir.object_id]
        self.assertEqual(("permanent.enter", own.ref, "A"), (
            first.context["event"], first.context["card"], first.context["controller"],
        ))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "objects": [marker.ref]})
        self.assertEqual(2, game.state.cards[marker.object_id].counters["+1/+1"])
        self.cast_for(game, "A", steal, [other.ref])
        self.assertIsNone(self.resolve(game))
        borrowed = game.state.cards[other.object_id]
        self.assertEqual(("B", "A"), (borrowed.owner, borrowed.controller))
        self.attack(game, [(borrowed, "B"), (game.state.cards[marker.object_id], "C")])
        second, = [row for row in game.state.stack if row.source_object_id == choir.object_id]
        self.assertEqual((first.semantic_key, "creature.attacks", other.ref, "A"), (
            second.semantic_key, second.context["event"], second.context["card"], second.context["controller"],
        ))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "objects": [marker.ref]})
        self.assertEqual(3, game.state.cards[marker.object_id].counters["+1/+1"])
        self.replay(game, load=True)

    def test_norns_choirmaster_rejects_owner_and_noncommander_grammar_mutations(self):
        row = self.db.lookup(CHOIRMASTER, fuzzy=False)

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_card(row)
        self.assertEqual("exact", ir.status)
        node, = (node for node in ir.faces[0].nodes if node.event == "permanent.enter")
        self.assertIn(CONTROLLED_CAPABILITY, node.capability_dependencies)
        self.assertEqual(controlled_commander_event_condition(), node.event_condition)
        for replacement in ("a legendary creature you control", "your commander"):
            mutated = replace(row, oracle_text=row.oracle_text.replace("a commander you control", replacement))
            self.assertFalse(any(CONTROLLED_CAPABILITY in n.capability_dependencies
                                 for f in compile_card(mutated).faces for n in f.nodes))
