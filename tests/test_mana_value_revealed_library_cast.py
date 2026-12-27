"""Actual from-hand cast events, public reveal, free spell and random bottom."""

import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import FrozenMap
from quorune.rules.revealed_library_cast import (
    MANA_VALUE_CAST_FIELD, ODD_CAST_CAPABILITY, ODD_CAST_CONDITION, ODD_CAST_DEPENDENCIES,
    ODD_CAST_SOURCE, odd_library_cast_instruction,
    CAPABILITY, HAND_CAST_CONDITION, MANA_VALUE_CAST_CONTEXT, mana_value_cast_instruction,
)
from scripts.build_test_database import build_fixture_database


SOURCE = "Sunbird's Invocation"
ODD_SOURCE = "Yennett, Cryptic Sovereign"
SUPPORT = {
    "pinned-ci-backfill-part-02-cards.json": {ODD_SOURCE},
    "combat-damage-dealer-recipient-control-cards.json": {"Word of Seizing"},
    "darksteel-reactor-cards.json": {"Stifle"},
    "draw-rules-cards.json": {"Spirit of the Labyrinth", "Thought Reflection"},
    "spree-mode-cost-cards.json": {"Return the Favor"},
    "required-subtype-search-cards.json": {"Giant Spider"},
    "spikefield-hazard-cards.json": {"Spikefield Hazard // Spikefield Cave"},
    "attacking-card-entry-cards.json": {"Yore-Tiller Nephilim"},
    "declared-attacker-controller-life-cards.json": {"Revenge of Ravens"},
    "global-alternative-cost-cards.json": {"Burst Lightning"},
    "fixed-spell-cost-reduction-cards.json": {"Goblin Electromancer"},
    "next-personal-turn-protection-cards.json": {"Grizzly Bears", "Isamaru, Hound of Konda", "Plains", "Revitalize", "Sol Ring"},
    "bounded-hand-cast-cards.json": {
        "Wear // Tear", "Village Rites", "Wind Drake", "Young Pyromancer", "Llanowar Elves", "Island",
        "Mountain", "Unsummon", "Rule of Law", "Thalia, Guardian of Thraben", "Jwari Disruption // Jwari Ruins",
    },
    "bargain-cards.json": {"Counterspell", "Divination", "Ornithopter"},
    "external-entry-tapped-cards.json": {"Blind Obedience"},
    "own-combat-entwine-cards.json": {"Savage Beating"},
    "library-search-rules-cards.json": {"Opt"},
}


class ManaValueRevealedLibraryCastTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        sources = [fixtures / "mana-value-revealed-library-cast-cards.json"]
        for name, selected in SUPPORT.items():
            data = json.loads((fixtures / name).read_bytes())
            data["cards"] = [card for card in data["cards"] if card.get("name") in selected]
            assert {card["name"] for card in data["cards"]} == selected, name
            oracle_ids = {card["oracle_id"] for card in data["cards"]}
            data["rulings"] = [row for row in data.get("rulings", []) if row["oracle_id"] in oracle_ids]
            support = folder / name
            support.write_text(json.dumps(data), encoding="utf-8")
            sources.append(support)
        database = folder / "revealed-mana-value-cast.sqlite3"
        build_fixture_database(sources, database)
        native_fixture.finish_native_database(cls, database, deck_name='Reveal by committed cast mana value')

    def scene(self, seed, *, invocation_zone="battlefield"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        invocation = self.add(game.engine, SOURCE, zone=invocation_zone)
        self.assert_closed(game, invocation)
        return game, invocation

    def begin(self, game, mana, *support, opponent_mana=None):
        for card in support:
            self.assert_closed(game, card)
        self.prepare(game, mana=mana)
        if opponent_mana:
            game.state.players["B"].mana_pool.update(opponent_mana)
        self.checkpoint(game)

    def cast_x(self, game, spell, x, target):
        self.priority(game, "A")
        offer = self.action(game, "A", spell)
        response = game.act("pilot:A", {"action_id": offer["id"], "x": x, "targets": [target.ref], "pay": "auto"})
        self.assertTrue(response.ok, response.summary)

    def reveal_options(self, game, shown):
        shown = tuple(shown)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        event = [event for event in game.state.events if event.code == "library.reveal"][-1]
        self.assertTrue({"A", "B", "C", "D", "spectator"} <= set(event.visibility))
        self.assertEqual("A", event.details["player"])
        self.assertEqual([card.ref for card in shown], [card["ref"] for card in event.details["cards"]])
        self.assertEqual({card.object_id for card in shown}, set(event.changed_objects))
        for card in shown:
            self.assertEqual(set("ABCD"), set(game.state.cards[card.object_id].revealed_to))
        for other in "BCD":
            packet = game.packet("pilot:" + other, full=True)
            self.assertIsNone(packet["decision"])
            self.assertTrue(all(card.ref in json.dumps(packet) for card in shown))
        context = game.packet("pilot:A", full=True)["decision"]["ctx"]
        return context.get("cast_options") or context["context"]["cast_options"]

    def cast_choice(self, option, card, **extra):
        return {"action_id": "choose", "choice": "cast", "cast": {
            "card": card.ref, "cost_option": option["id"], "pay": "auto", **extra,
        }}

    def reject(self, game, command, seat="A"):
        before = authoritative_state_hash(game.state), len(game.commands)
        result = scenario.rejected_action(self, game.act, "pilot:" + seat, command)
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))

    def accept(self, game, command):
        result = scenario.accepted_action(self, game.act, "pilot:A", command)

    def spell_on_stack(self, game, card):
        return next(item for item in game.state.stack if item.kind == "spell" and item.card_object_id == card.object_id)

    def test_exact_hand_cast_and_complete_mandatory_reveal_cast_remainder_shape(self):
        card = self.db.lookup(SOURCE)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(card.oracle_text, card.oracle_text[node.span.start:node.span.end])
        self.assertEqual(("spell.cast", "battlefield", HAND_CAST_CONDITION),
                         (node.event, node.active_zone, FrozenMap(node.event_condition)))
        self.assertEqual((mana_value_cast_instruction(),), node.effects)
        self.assertIn(CAPABILITY, node.capability_dependencies)
        for old, new in (("from your hand", "from exile"), ("X or less", "exactly X"),
                         ("in a random order", "in any order")):
            with self.subTest(new=new):
                changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)
        game, _ = self.scene(60320071)
        program, = game.engine.semantics.programs_for_oracle(card.oracle_id)
        deps = tuple(dep for dep in program.capability_dependencies if dep != CAPABILITY)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        report = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertIn("capability:undeclared_runtime_dependency:" + CAPABILITY, report["blockers"])

    def test_actual_announced_x_reveals_public_prefix_and_casts_a_split_face_from_library(self):
        game, invocation = self.scene(10730041)
        origin = self.add(game.engine, "Heat Ray", zone="hand")
        victim = self.add(game.engine, "Grizzly Bears", seat="B")
        enchantment = self.add(game.engine, "Blind Obedience", seat="B")
        hidden = self.add(game.engine, "Opt", zone="library", ref="unrevealed-opt")
        land = self.add(game.engine, "Plains", zone="library", ref="revealed-land")
        split = self.add(game.engine, "Wear // Tear", zone="library", ref="revealed-split")
        self.begin(game, {"C": 1, "R": 1}, origin, enchantment, split)
        self.cast_x(game, origin, 1, victim)
        self.assertEqual(1, self.trigger_count(game, invocation))
        trigger = game.state.stack[-1]
        self.assertEqual(2, trigger.context[MANA_VALUE_CAST_CONTEXT]["mana_value"])
        game = self.replay(game, load=True)
        options = self.reveal_options(game, [split, land])
        self.assertEqual({split.ref}, {option["card"] for option in options})
        tear, = [option for option in options if option["face"] == "Tear"]
        for seat in "BCD":
            self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        good = self.cast_choice(tear, split, face="Tear", targets=[enchantment.ref])
        self.reject(game, good, "B")
        self.reject(game, self.cast_choice(tear, hidden, targets=[enchantment.ref]))
        game = self.replay(game, load=True)
        self.accept(game, good)
        cast = self.spell_on_stack(game, split)
        self.assertEqual(("Tear", "library"), (cast.chosen_face, cast.context["cast_origin"]))
        self.assertEqual(cast.ref, game.state.stack[-1].ref)
        self.assertEqual(0, self.trigger_count(game, invocation))
        self.assertEqual(land.object_id, game.state.players["A"].zones["library"][0])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[enchantment.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[victim.object_id].marked_damage)
        self.replay(game, load=True)

    def test_actual_original_counter_leaves_mandatory_reveal_and_random_decline(self):
        game, invocation = self.scene(11370041)
        origin = self.add(game.engine, "Divination", zone="hand")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        hidden = self.add(game.engine, "Sol Ring", zone="library", ref="not-revealed-ring")
        shown = [self.add(game.engine, name, zone="library", ref=f"public-top-{index}")
                 for index, name in enumerate(("Plains", "Opt", "Revitalize"))]
        self.begin(game, {"C": 2, "U": 1}, origin, counter, *shown[1:], opponent_mana={"U": 2})
        original_library = tuple(game.state.players["A"].zones["library"])
        self.cast_for(game, "A", origin)
        original = self.spell_on_stack(game, origin)
        self.cast_for(game, "B", counter, [original.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[origin.object_id].zone)
        self.assertEqual(1, self.trigger_count(game, invocation))
        self.reveal_options(game, reversed(shown))
        game = self.replay(game, load=True)
        self.reject(game, {"action_id": "choose", "choice": "decline", "order": [card.ref for card in shown]})
        self.accept(game, {"action_id": "choose", "choice": "decline"})
        library = tuple(game.state.players["A"].zones["library"])
        self.assertEqual({card.object_id for card in shown}, set(library[:3]))
        self.assertEqual(original_library[:-3], library[3:])
        for card in shown:
            self.assertEqual(([], []), (game.state.cards[card.object_id].known_to, game.state.cards[card.object_id].revealed_to))
        for seat in "BCD":
            self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.replay(game, load=True)

    def test_free_cast_x_must_be_zero_and_other_costs_and_printed_timing_still_apply(self):
        game, invocation = self.scene(60826071)
        origin = self.add(game.engine, SOURCE, zone="hand", ref="other-invocation")
        victim = self.add(game.engine, "Grizzly Bears", ref="sacrifice-creature")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="foreign-creature")
        shown = [self.add(game.engine, name, zone="library", ref=f"price-top-{index}")
                 for index, name in enumerate(("Plains", "Plains", "Plains", "Village Rites", "Heat Ray", "Savage Beating"))]
        self.begin(game, {"C": 5, "R": 1}, origin, *shown[3:])
        self.cast_for(game, "A", origin)
        options = self.reveal_options(game, reversed(shown))
        rites, heat, restricted = shown[3:]
        self.assertEqual({rites.ref, heat.ref}, {option["card"] for option in options})
        self.assertNotIn(restricted.ref, {option["card"] for option in options})
        self.assertEqual(1, self.trigger_count(game, invocation))
        heat_offer, = [option for option in options if option["card"] == heat.ref]
        rites_offer, = [option for option in options if option["card"] == rites.ref]
        self.reject(game, self.cast_choice(heat_offer, heat, x=1, targets=[foreign.ref]))
        self.assertIn(victim.ref, rites_offer["choice_schema"]["sacrifice_cards"]["legal_refs"])
        self.reject(game, self.cast_choice(rites_offer, rites, sacrifice_cards=[foreign.ref]))
        game = self.replay(game, load=True)
        self.accept(game, self.cast_choice(rites_offer, rites, sacrifice_cards=[victim.ref]))
        self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
        self.assertEqual("library", self.spell_on_stack(game, rites).context["cast_origin"])
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertEqual({card.object_id for card in shown if card is not rites},
                         set(game.state.players["A"].zones["library"][:5]))
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_zero_value_does_nothing_and_casting_the_source_itself_does_not_trigger(self):
        for initial_source in (False, True):
            with self.subTest(initial_source=initial_source):
                if initial_source:
                    game, invocation = self.scene(10730000)
                    spell = self.add(game.engine, "Ornithopter", zone="hand")
                else:
                    game, invocation = self.scene(10730006, invocation_zone="hand")
                    spell = invocation
                self.begin(game, {"C": 5, "R": 1}, spell)
                original = tuple(game.state.players["A"].zones["library"])
                self.cast_for(game, "A", spell)
                self.assertEqual(int(initial_source), self.trigger_count(game, invocation))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(original, tuple(game.state.players["A"].zones["library"]))
                self.assertFalse(any(event.code in {"library.look", "library.reveal"} for event in game.state.events))
                self.replay(game, load=True)


    def odd_scene(self, top="Sol Ring", *, seed=50844901, zone="battlefield"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, ODD_SOURCE, zone=zone, ref="attacking-sphinx")
        source.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        shown = self.add(game.engine, top, zone="library", ref="odd-library-card") if top else None
        return game, source, shown

    def declare(self, game, source, *others):
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(card, "B") for card in (source, *others)])
        self.assertEqual(1, self.trigger_count(game, source))

    def test_oddreveal_printed_nodes_and_near_misses(self):
        card = self.db.lookup(ODD_SOURCE)
        self.assertEqual("4eec6838-3565-407f-8941-ce9421402f0b", card.oracle_id)
        text = ("Flying, vigilance, menace\nWhenever Yennett attacks, reveal the top card of your library. "
                "You may cast it without paying its mana cost if its mana value is odd. "
                "If you don't cast it, draw a card.")
        self.assertEqual(text, card.oracle_text)
        self.assertEqual(("Legendary Creature — Sphinx", "{2}{W}{U}{B}"), (card.type_line, card.mana_cost))
        self.assertEqual(5, len(tuple(self.db.rulings(card))))
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        keywords, trigger = ir.faces[0].nodes
        for node, line in zip((keywords, trigger), text.splitlines(), strict=True):
            self.assertTrue(node.lowerable and node.exact)
            self.assertEqual(line, text[node.span.start:node.span.end])
        self.assertEqual("printed-keyword-list-v1", keywords.template_id)
        self.assertEqual(("creature.attacks", "battlefield", ODD_CAST_CONDITION),
                         (trigger.event, trigger.active_zone, FrozenMap(trigger.event_condition)))
        self.assertEqual((odd_library_cast_instruction(),), trigger.effects)
        self.assertTrue(set(ODD_CAST_DEPENDENCIES) <= set(trigger.capability_dependencies))
        for old, new in (("Yennett attacks", "you attack"), ("Yennett attacks", "Yennett blocks"),
                         ("odd", "even"), ("your library", "each library"),
                         (" If you don't cast it, draw a card.", ""),
                         ("draw a card.", "draw a card. Gain 2 life."),
                         ("reveal the top card of your library. You may", "you may"),
                         ("without paying its mana cost ", "")):
            with self.subTest(old=old, new=new):
                altered = replace(card, oracle_text=text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(altered, **options).status)
        parts = text.split(". ")
        reordered = replace(card, oracle_text=". ".join((parts[0], parts[2][:-1], parts[1] + ".")))
        self.assertNotEqual("exact", compile_oracle_card(reordered, **options).status)

    def test_oddreveal_source_and_dependency_controls(self):
        from quorune.rules.ripple import ripple_payload_dependencies, ripple_program_dependencies

        game, source, _ = self.odd_scene()
        program, = (p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if p.event == "creature.attacks")
        self.assertEqual(ODD_CAST_DEPENDENCIES, ripple_program_dependencies(program))
        for field, value in (("event", "spell.cast"), ("active_zone", "hand"), ("target_schema", {}),
                             ("cost_schema", {}), ("trigger_limit", 1), ("event_condition", {}),
                             ("effects", program.effects * 2)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                ripple_program_dependencies(replace(program, **{field: value}))
        for field, value in (("count", 2), ("cast_snapshot", {}), ("player", "$opponent"),
                             ("energy", 6), ("random_order", True), ("target", "B"),
                             (MANA_VALUE_CAST_FIELD, True), (MANA_VALUE_CAST_FIELD, 4.0)):
            with self.subTest(field=field, value_type=type(value).__name__), self.assertRaises(ValueError):
                ripple_payload_dependencies({**odd_library_cast_instruction(), field: value})
        for dependency in ODD_CAST_DEPENDENCIES:
            deps = tuple(dep for dep in program.capability_dependencies if dep != dependency)
            changed = replace(program, capability_dependencies=deps,
                              capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
            report = bind_semantic_program_runtime(changed, capability_registry=self.registry,
                                                   profile="commander_review")
            self.assertIn("capability:undeclared_runtime_dependency:" + dependency, report["blockers"])

    def test_oddreveal_sibling_and_binding_controls(self):
        from quorune.rules.revealed_library_cast import (
            attacking_power_look_instruction, energy_library_look_instruction,
        )
        from quorune.rules.ripple import ripple_payload_dependencies

        for instruction in (mana_value_cast_instruction, attacking_power_look_instruction,
                            energy_library_look_instruction):
            self.assertNotIn(ODD_CAST_CAPABILITY, ripple_payload_dependencies(instruction()))
        game, source, _ = self.odd_scene()
        self.assert_shared_capability_required(source.oracle_id, ODD_CAST_CAPABILITY)
        card = self.db.lookup(ODD_SOURCE)
        self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=None).status)
        self.assertEqual("exact", compile_oracle_card(self.db.lookup(SOURCE), capability_registry=self.registry,
                                                      capability_profile="commander_review").status)

    def test_oddreveal_combat_keywords(self):
        game, source, _ = self.odd_scene("Plains")
        bear = self.add(game.engine, "Grizzly Bears")
        bear.acquired_control_turn_count = -1
        self.assertTrue({"flying", "menace", "vigilance"} <= set(game.engine._combat_keywords(source)))
        self.declare(game, source, bear)
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.assertTrue(game.state.cards[bear.object_id].tapped)
        self.assertEqual({source.object_id, bear.object_id}, set(game.state.combat.attackers))
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_oddreveal_blocker_controls(self):
        game, source, _ = self.odd_scene("Plains")
        flyer, spider, bear, elf = [self.add(game.engine, name, seat="B") for name in
                                    ("Wind Drake", "Giant Spider", "Grizzly Bears", "Llanowar Elves")]
        self.declare(game, source)
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        blocks = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
        for blocker in (flyer, spider):
            self.assertIn(source.ref, blocks[blocker.ref])
        for bad in ((flyer,), (bear, elf), (bear, spider)):
            self.reject(game, {"action_id": "block", "blocks": {b.ref: source.ref for b in bad}}, "B")
        scenario.accepted_action(self, game.act, "pilot:B", {
            "action_id": "block", "blocks": {flyer.ref: source.ref, spider.ref: source.ref},
        })
        self.assertEqual({flyer.object_id, spider.object_id}, set(game.state.combat.blockers[source.object_id]))
        self.replay(game, load=True)

    def test_oddreveal_source_attack_and_combat_timing(self):
        game, source, top = self.odd_scene("Unsummon")
        flyer = self.add(game.engine, "Wind Drake", seat="B")
        watcher = self.add(game.engine, "Revenge of Ravens", seat="B")
        self.declare(game, source)
        self.assertEqual([source.object_id, watcher.object_id], [item.source_object_id for item in game.state.stack])
        trigger = game.state.stack[0]
        self.assertEqual(("A", "creature.attacks", source.ref),
                         (trigger.controller, trigger.context["event"], trigger.context["card"]))
        self.assertNotIn(MANA_VALUE_CAST_CONTEXT, trigger.context)
        self.resolve_top(game)
        offer, = self.reveal_options(game, [top])
        self.accept(game, self.cast_choice(offer, top, targets=[flyer.ref]))
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[flyer.object_id].zone)
        self.assertEqual({source.object_id: "B"}, game.state.combat.attackers)
        self.replay(game, load=True)

        game, source, _ = self.odd_scene("Plains", seed=50844902)
        self.prepare(game)
        self.until(game, lambda current: (current.state.phase, current.state.step) == ("combat", "beginning_combat"))
        game.engine.turn_steps.schedule_extra_combat("A", source="fixture:earlier combat grant")
        self.checkpoint(game)
        turn = game.state.turn_sequence
        for _ in range(2):
            self.attack(game, [(source, "B")])
            self.assertEqual(turn, game.state.turn_sequence)
            self.assertEqual(1, self.trigger_count(game, source))
            self.assertIsNone(self.resolve(game))
        self.assertEqual(2, sum(event.code == "library.reveal" for event in game.state.events))
        self.replay(game, load=True)

    def test_oddreveal_other_attack_and_entry_controls(self):
        game, source, top = self.odd_scene()
        other = self.add(game.engine, "Grizzly Bears")
        other.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(other, "B")])
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertEqual(top.object_id, game.state.players["A"].zones["library"][-1])
        game, source, _ = self.odd_scene(zone="graveyard")
        entry = self.add(game.engine, "Yore-Tiller Nephilim")
        entry.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, entry)
        self.attack(game, [(entry, "B")])
        self.accept(game, {"action_id": "choose", "targets": [source.ref]})
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.accept(game, {"action_id": "choose", "choice": "B"})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("B", game.state.combat.attackers[source.object_id])
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertFalse(any(event.code == "library.reveal" for event in game.state.events))
        self.replay(game, load=True)

    def test_oddreveal_source_departure_and_stack_copies(self):
        game, source, top = self.odd_scene()
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        self.declare(game, source)
        self.cast_for(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        offer, = self.reveal_options(game, [top])
        self.accept(game, self.cast_choice(offer, top))
        self.assertEqual("library", self.spell_on_stack(game, top).context["cast_origin"])
        self.replay(game, load=True)

        game, source, top = self.odd_scene(seed=50844904)
        theft = self.add(game.engine, "Word of Seizing", seat="B", zone="hand")
        for index in range(5):
            self.add(game.engine, "Mountain", seat="B", ref=f"steal-{index}")
        self.declare(game, source)
        self.cast_for(game, "B", theft, [source.ref])
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[source.object_id].controller)
        self.reveal_options(game, [top])
        self.accept(game, {"action_id": "choose", "choice": "decline"})
        self.assertIn(top.object_id, game.state.players["A"].zones["hand"])
        self.replay(game, load=True)

        game, source, top = self.odd_scene(seed=50844903)
        favor = self.add(game.engine, "Return the Favor", seat="B", zone="hand")
        other = self.add(game.engine, "Sol Ring", seat="B", zone="library", ref="copier-ring")
        for index in range(3):
            self.add(game.engine, "Mountain", seat="B", ref=f"mountain-{index}")
        self.declare(game, source)
        original = game.state.stack[-1]
        self.priority(game, "B")
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "cast:" + favor.ref,
            "modes": ["mode_1"], "targets": [original.ref], "pay": "auto"})
        self.resolve_top(game)
        copy = game.state.stack[-1]
        self.assertNotEqual(original.ref, copy.ref)
        self.assertEqual(("B", original.ref, source.object_id, "A"),
                         (copy.controller, copy.context["copied_from_stack"], copy.source_object_id,
                          copy.context["controller"]))
        self.assertEqual(["B"], self.resolve(game).actors)
        game = self.replay(game, load=True)
        ctx = game.packet("pilot:B", full=True)["decision"]["ctx"]
        copied, = ctx.get("context", ctx)["cast_options"]
        self.assertEqual(other.ref, copied["card"])
        self.reject(game, self.cast_choice(copied, top), "B")
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "choose", "choice": "decline"})
        self.assertEqual("hand", game.state.cards[other.object_id].zone)
        self.reveal_options(game, [top])
        self.reject(game, self.cast_choice(copied, top))
        self.accept(game, {"action_id": "choose", "choice": "decline"})
        self.assertEqual("hand", game.state.cards[top.object_id].zone)
        self.replay(game, load=True)

    def test_oddreveal_countered_and_foreign_trigger(self):
        game, source, top = self.odd_scene()
        counter = self.add(game.engine, "Stifle", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        self.declare(game, source)
        self.cast_for(game, "B", counter, [game.state.stack[-1].ref])
        self.assertIsNone(self.resolve(game))
        self.assertFalse(any(row.code == "library.reveal" for row in game.state.events))
        self.assertEqual("library", game.state.cards[top.object_id].zone)
        self.replay(game, load=True)

        game, source, _ = self.odd_scene()
        self.declare(game, source)
        from quorune.rules.ripple_casting import _source_attack_matches
        trigger = game.state.stack[-1]
        live = replace(trigger, context={**trigger.context, "currently_resolving": True})
        self.assertTrue(_source_attack_matches(live, "A"))
        self.assertFalse(_source_attack_matches(live, "B"))
        self.assertFalse(_source_attack_matches(replace(live, source_object_id="other"), "A"))
        for kind in ("triggered_ability", "triggered_ability_copy"):
            copy = replace(live, kind=kind, ref="copied-trigger", controller="B",
                           context={**live.context, "copied_from_stack": live.ref})
            self.assertTrue(_source_attack_matches(copy, "B"))
            self.assertFalse(_source_attack_matches(copy, "A"))
            self.assertFalse(_source_attack_matches(replace(copy, context=live.context), "B"))
            for parent in (None, True, "", " ", copy.ref):
                with self.subTest(kind=kind, parent=parent):
                    invalid = replace(copy, context={**copy.context, "copied_from_stack": parent})
                    self.assertFalse(_source_attack_matches(invalid, "B"))
            changed = replace(copy, context={**copy.context, "controller": "B"})
            self.assertFalse(_source_attack_matches(changed, "B"))
        for key, value in (("event", "spell.cast"), ("event_id", "other"), ("card", "other")):
            self.assertFalse(_source_attack_matches(replace(live, context={**live.context, key: value}), "A"))

    def test_oddreveal_live_public_top_and_privacy(self):
        game, source, top = self.odd_scene()
        before = self.add(game.engine, "Plains", zone="library", ref="old-top")
        draw = self.add(game.engine, "Revitalize", zone="hand")
        self.add(game.engine, "Plains")
        self.add(game.engine, "Island")
        self.declare(game, source)
        self.assertFalse(any(row.code == "library.reveal" for row in game.state.events))
        self.cast_for(game, "A", draw)
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[before.object_id].zone)
        library = tuple(game.state.players["A"].zones["library"])
        hidden = game.state.cards[library[-2]].ref
        self.reveal_options(game, [top])
        self.assertEqual(library, tuple(game.state.players["A"].zones["library"]))
        for seat in "BCD":
            self.assertNotIn(hidden, json.dumps(game.packet("pilot:" + seat, full=True)))
        for pending in (game, self.replay(game, load=True)):
            decision = pending.packet("pilot:A", full=True)["decision"]
            self.assertTrue(decision["cap"])
            context = decision["ctx"]
            option, = context.get("cast_options") or context["context"]["cast_options"]
            self.assertEqual(top.ref, option["card"])
            for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                packet = pending.packet(viewer, full=True)
                self.assertIsNone(packet["decision"])
                projected = json.dumps(packet)
                self.assertIn(top.ref, projected)
                self.assertNotIn(hidden, projected)
                self.assertNotIn(option["id"], projected)
                self.assertNotIn(decision["cap"], projected)
        self.accept(game, {"action_id": "choose", "choice": "decline"})
        self.assertEqual(library[:-1], tuple(game.state.players["A"].zones["library"]))
        self.assertEqual(["library.reveal"], [e.code for e in game.state.events
                                                if e.code in {"library.reveal", "library.look", "library.reorder"}])
        self.replay(game, load=True)

    def test_oddreveal_immediate_cast_and_stack(self):
        game, source, top = self.odd_scene("Divination")
        mage = self.add(game.engine, "Young Pyromancer")
        self.declare(game, source)
        offer, = self.reveal_options(game, [top])
        hand = len(game.state.players["A"].zones["hand"])
        self.accept(game, self.cast_choice(offer, top))
        spell = self.spell_on_stack(game, top)
        self.assertEqual("library", spell.context["cast_origin"])
        self.assertEqual(1, self.trigger_count(game, mage))
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertEqual(hand, len(game.state.players["A"].zones["hand"]))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand + 2, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

    def test_oddreveal_no_deferred_cast_or_double_reward(self):
        game, source, top = self.odd_scene()
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        for index in range(2):
            self.add(game.engine, "Island", seat="B", ref=f"counter-island-{index}")
        self.declare(game, source)
        offer, = self.reveal_options(game, [top])
        command = self.cast_choice(offer, top)
        hand = tuple(game.state.players["A"].zones["hand"])
        self.accept(game, command)
        self.reject(game, command)
        self.cast_for(game, "B", counter, [self.spell_on_stack(game, top).ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[top.object_id].zone)
        self.assertEqual(hand, tuple(game.state.players["A"].zones["hand"]))
        self.reject(game, command)
        self.replay(game, load=True)

    def test_oddreveal_decline_even_land_and_illegal_draw(self):
        for name in ("Sol Ring", "Grizzly Bears", "Plains", "Ornithopter", "Village Rites"):
            with self.subTest(name=name):
                game, source, top = self.odd_scene(name)
                if name == "Village Rites":
                    bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                    self.add(game.engine, "Island", seat="B")
                self.declare(game, source)
                if name == "Village Rites":
                    self.cast_for(game, "B", bounce, [source.ref])
                    self.resolve_top(game)
                library = tuple(game.state.players["A"].zones["library"])
                if name == "Sol Ring":
                    offer, = self.reveal_options(game, [top])
                    self.accept(game, {"action_id": "choose", "choice": "decline"})
                    self.reject(game, self.cast_choice(offer, top))
                else:
                    self.assertIsNone(self.resolve(game))
                self.assertEqual("hand", game.state.cards[top.object_id].zone)
                self.assertEqual(library[:-1], tuple(game.state.players["A"].zones["library"]))
                self.assertEqual(1, sum(e.code == "library.reveal" for e in game.state.events))
                self.replay(game, load=True)

    def test_oddreveal_draw_replacement_and_empty_library(self):
        for effect, draws in (("Thought Reflection", 2), ("Spirit of the Labyrinth", 0)):
            with self.subTest(effect=effect):
                game, source, top = self.odd_scene("Plains")
                self.add(game.engine, effect)
                if not draws:
                    game.state.players["A"].stats.setdefault("cards_drawn_by_turn", {})[
                        str(game.state.turn_sequence)] = 1
                self.declare(game, source)
                hand = len(game.state.players["A"].zones["hand"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(hand + draws, len(game.state.players["A"].zones["hand"]))
                if not draws:
                    self.assertTrue(any(e.code == "card.draw.prohibited" for e in game.state.events))
                    self.assertEqual("library", game.state.cards[top.object_id].zone)
                    self.assertEqual(["A"], game.state.cards[top.object_id].revealed_to)
                self.replay(game, load=True)
        game, source, _ = self.odd_scene(None)
        for object_id in tuple(game.state.players["A"].zones["library"]):
            game.engine.move_card(object_id, "graveyard", log=False)
        self.declare(game, source)
        self.assertIn("A", game.engine.active_seats)
        self.resolve_top(game)
        self.assertTrue(any(e.code == "card.draw.empty" for e in game.state.events))
        self.assertNotIn("A", game.engine.active_seats)
        self.assertFalse(any(e.code == "library.reveal" for e in game.state.events))
        self.replay(game, load=True)

    def test_oddreveal_cast_restrictions_and_targets(self):
        game, source, top = self.odd_scene("Unsummon")
        enemy = self.add(game.engine, "Wind Drake", seat="B")
        self.declare(game, source)
        offer, = self.reveal_options(game, [top])
        for targets in ([], ["A"], [top.ref], [source.ref, enemy.ref]):
            self.reject(game, self.cast_choice(offer, top, targets=targets))
        self.accept(game, self.cast_choice(offer, top, targets=[enemy.ref]))
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[enemy.object_id].zone)

        game, source, top = self.odd_scene("Divination")
        self.add(game.engine, "Thalia, Guardian of Thraben", seat="B")
        self.declare(game, source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[top.object_id].zone)
        self.replay(game, load=True)

        game, source, top = self.odd_scene("Sol Ring")
        self.add(game.engine, "Rule of Law")
        first = self.add(game.engine, "Ornithopter", zone="hand")
        scenario.prepare_checkpoint(self, game)
        self.cast_for(game, "A", first)
        self.resolve_top(game)
        self.attack(game, [(source, "B")])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[top.object_id].zone)
        self.replay(game, load=True)

    def test_oddreveal_free_x_and_price_controls(self):
        game, source, top = self.odd_scene("Heat Ray")
        self.declare(game, source)
        offer, = self.reveal_options(game, [top])
        self.assertEqual(0, sum(offer["requirements"].values()))
        for extra in ({"x": 1}, {"x": False}, {"cast_method": "evoke"}, {"from": "hand"},
                      {"cost_option": "normal"}, {"_mana_payment_id": "client"}, {"auto_pay": False}, {"pay": "forged"}):
            self.reject(game, self.cast_choice(offer, top, targets=[source.ref], **extra))
        self.accept(game, self.cast_choice(offer, top, targets=[source.ref], x=0))
        self.assertEqual(0, self.spell_on_stack(game, top).x_value)
        self.resolve_top(game)
        self.assertEqual(0, game.state.cards[source.object_id].marked_damage)
        self.replay(game, load=True)

    def test_oddreveal_optional_and_mandatory_payments(self):
        game, source, top = self.odd_scene("Village Rites")
        victim = self.add(game.engine, "Grizzly Bears")
        foreign = self.add(game.engine, "Wind Drake", seat="B")
        self.declare(game, source)
        offer, = self.reveal_options(game, [top])
        self.reject(game, self.cast_choice(offer, top, sacrifice_cards=[foreign.ref]))
        self.reject(game, self.cast_choice(offer, top, sacrifice_cards=[]))
        self.accept(game, self.cast_choice(offer, top, sacrifice_cards=[victim.ref]))
        self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
        self.assertEqual("library", self.spell_on_stack(game, top).context["cast_origin"])
        self.replay(game, load=True)
        for reduce in (False, True):
            with self.subTest(reduce=reduce):
                game, source, top = self.odd_scene("Burst Lightning")
                self.add(game.engine, "Thalia, Guardian of Thraben", seat="B")
                if reduce:
                    self.add(game.engine, "Goblin Electromancer")
                for index in range(5):
                    self.add(game.engine, "Mountain", ref=f"kick-{index}")
                self.declare(game, source)
                offers = self.reveal_options(game, [top])
                prices = {sum(row["requirements"].values()): row for row in offers}
                self.assertEqual({1 - int(reduce), 5 - int(reduce)}, set(prices))
                self.accept(game, self.cast_choice(prices[max(prices)], top, targets=["D"]))
                self.assertEqual(max(prices), sum(game.state.cards[f"fixture:kick-{i}"].tapped for i in range(5)))
                self.resolve_top(game)
                self.assertEqual(36, game.state.players["D"].life)
                self.replay(game, load=True)

    def test_oddreveal_parity_faces_and_zero(self):
        game, source, top = self.odd_scene("Wear // Tear")
        artifact = self.add(game.engine, "Sol Ring", seat="B")
        self.add(game.engine, "Blind Obedience", seat="C")
        self.declare(game, source)
        offers = self.reveal_options(game, [top])
        self.assertEqual({"Wear", "Tear"}, {row["face"] for row in offers})
        wear, = (row for row in offers if row["face"] == "Wear")
        self.reject(game, self.cast_choice(wear, top, face="Tear", targets=[artifact.ref]))
        self.accept(game, self.cast_choice(wear, top, face="Wear", targets=[artifact.ref]))
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[artifact.object_id].zone)
        for name in ("Ornithopter", "Jwari Disruption // Jwari Ruins"):
            game, source, top = self.odd_scene(name)
            self.declare(game, source)
            self.assertIsNone(self.resolve(game))
            self.assertEqual("hand", game.state.cards[top.object_id].zone)

        game, source, top = self.odd_scene("Spikefield Hazard // Spikefield Cave")
        self.declare(game, source)
        offer, = self.reveal_options(game, [top])
        self.assertNotEqual("Spikefield Cave", offer["face"])
        self.reject(game, self.cast_choice(offer, top, face="Spikefield Cave"))
        self.accept(game, self.cast_choice(offer, top, targets=["C"]))
        self.assertEqual("library", self.spell_on_stack(game, top).context["cast_origin"])
        self.replay(game, load=True)

    def test_oddreveal_authority_and_privacy(self):
        game, source, top = self.odd_scene()
        self.declare(game, source)
        offer, = self.reveal_options(game, [top])
        cast = self.cast_choice(offer, top)
        for seat in "BCD":
            self.reject(game, cast, seat)
            self.reject(game, {"action_id": "choose", "choice": "decline"}, seat)
        for command in ({"choice": "reveal"}, {"choice": "decline", "order": [top.ref]},
                        {"choice": "cast", "cast": {"cost_option": "stale", "card": top.ref}},
                        {"choice": "cast", "cast": {"card": top.ref, "cost_option": offer["id"],
                                                     "_options_fingerprint": "forged"}}):
            self.reject(game, {"action_id": "choose", **command})
        self.accept(game, cast)
        self.replay(game, load=True)

    def test_oddreveal_rollback_and_replay(self):
        from quorune.errors import GameRuleError
        from quorune.rules.resolving_cast_payments import commit_resolving_cast

        game, source, top = self.odd_scene("Village Rites")
        victim = self.add(game.engine, "Grizzly Bears")
        self.declare(game, source)
        offer, = self.reveal_options(game, [top])
        command = self.cast_choice(offer, top, sacrifice_cards=[victim.ref])
        game = self.replay(game, load=True)

        def fail_after_commit(*args, **kwargs):
            commit_resolving_cast(*args, **kwargs)
            self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
            raise GameRuleError("Injected failure after casting")

        with patch("quorune.rules.ripple_casting.commit_resolving_cast", side_effect=fail_after_commit) as commit:
            self.reject(game, command)
            commit.assert_called_once()
        self.assertEqual("battlefield", game.state.cards[victim.object_id].zone)
        self.assertEqual("library", game.state.cards[top.object_id].zone)
        game = self.replay(game, load=True)
        self.accept(game, command)
        self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
        self.replay(game, load=True)

    def pending_reveal(self):
        from quorune.rules.library_selection import LibrarySelectionObjectIdentity
        from quorune.rules.ripple_resolution_model import RippleResolutionState

        game, source, top = self.odd_scene()
        self.declare(game, source)
        stack_ref = game.state.stack[-1].ref
        offer, = self.reveal_options(game, [top])
        identity = LibrarySelectionObjectIdentity(top.object_id, top.logical_object_id, top.ref)
        state = RippleResolutionState(None, ODD_CAST_SOURCE, stack_ref, (identity,), actor="A")
        return game, state, offer, game.state.cards[top.object_id]

    def test_oddreveal_stale_prefix_and_reveal_controls(self):
        from quorune.errors import GameRuleError
        from quorune.rules.ripple_casting import _odd_library_card_qualifies

        game, state, offer, top = self.pending_reveal()
        self.assertEqual(state, type(state).from_effect(state.effect(), actor="A"))
        for changes in ({"stage": "bottom"}, {"looked": ()}, {"looked": state.looked * 2},
                        {"schema_version": True}, {"actor": None}):
            with self.subTest(field=next(iter(changes)), looked_count=len(changes.get("looked", ()))), self.assertRaises(ValueError):
                replace(state, **changes)
        stale = replace(state, looked=(replace(state.looked[0], logical_object_id="other-incarnation"),))
        with self.assertRaises(GameRuleError):
            _odd_library_card_qualifies(game.engine, stale)
        with patch.object(top, "revealed_to", ["A"]):
            with self.assertRaises(GameRuleError):
                _odd_library_card_qualifies(game.engine, state)
        library = game.state.players["A"].zones["library"]
        library[-1], library[-2] = library[-2], library[-1]
        with self.assertRaises(GameRuleError):
            _odd_library_card_qualifies(game.engine, state)
        self.reject(game, self.cast_choice(offer, top))

    def test_oddreveal_invalid_characteristics_and_faces(self):
        from quorune.errors import GameRuleError
        from quorune.rules.ripple_casting import _odd_library_card_qualifies

        game, state, offer, top = self.pending_reveal()
        for value in (None, False, True, -1, 1.5, "3", float("nan")):
            with self.subTest(value="nan" if value != value else value), patch.object(game.engine, "_effective_card_data",
                                                        return_value={"mana_value": value}):
                with self.assertRaises(GameRuleError):
                    _odd_library_card_qualifies(game.engine, state)
        with patch.object(game.engine, "card_record", return_value=None), self.assertRaises(GameRuleError):
            _odd_library_card_qualifies(game.engine, state)
        self.reject(game, self.cast_choice(offer, top, face="Unknown"))
        self.assertEqual("library", game.state.cards[top.object_id].zone)


class AttackingPowerLibraryLookTests(InheritedNativeFixture, unittest.TestCase):
    cast_choice = ManaValueRevealedLibraryCastTests.cast_choice
    reject = ManaValueRevealedLibraryCastTests.reject
    accept = ManaValueRevealedLibraryCastTests.accept
    spell_on_stack = ManaValueRevealedLibraryCastTests.spell_on_stack

    setUpClass = native_database_setup(
        filename="attacking-power-look.sqlite3",
        sources=("attack-power-private-library-cast-cards.json",),
        deck_name="Private attack look",
    )

    def scene(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Cosmic Cube")
        self.assert_closed(game, source)
        return game, source

    def library(self, game, seat, names):
        return [
            self.add(game.engine, name, seat=seat, zone="library", ref=f"private-library-{seat}-{index}")
            for index, name in enumerate(names)
        ]

    def open_look(self, game, actor, shown, beyond=()):
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", [actor]), (pending.kind, pending.actors))
        event = [row for row in game.state.events if row.code == "library.look"][-1]
        self.assertEqual({actor, "analyst"}, set(event.visibility))
        self.assertEqual(len(shown), event.details["count"])
        self.assertEqual({card.object_id for card in shown}, set(event.changed_objects))
        context = game.packet(f"pilot:{actor}", full=True)["decision"]["ctx"]
        private_context = context.get("context", context)
        self.assertEqual([card.ref for card in shown], [row["id"] for row in private_context["objects"]])
        for seat in set("ABCD") - {actor}:
            packet = game.packet(f"pilot:{seat}", full=True)
            self.assertIsNone(packet["decision"])
            self.assertTrue(all(card.ref not in json.dumps(packet) for card in shown))
        for card in beyond:
            self.assertNotIn(card.ref, json.dumps(context))
        return private_context["cast_options"]

    def commence(self, game, source, attackers):
        for card, _ in attackers:
            card.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game)
        self.attack(game, attackers)
        self.assertEqual(1, self.trigger_count(game, source))

    def test_printed_scope_and_withdrawn_capability(self):
        from quorune.rules.revealed_library_cast import (
            ATTACK_POWER_LOOK_CAPABILITY, ATTACK_POWER_LOOK_CONDITION, attacking_power_look_instruction,
        )
        card = self.db.lookup("Cosmic Cube")
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertIn("Ward {2}", card.oracle_text)
        node, = (node for node in ir.faces[0].nodes if node.event == "creature.attacks")
        self.assertEqual(ATTACK_POWER_LOOK_CONDITION, FrozenMap(node.event_condition))
        self.assertEqual((attacking_power_look_instruction(),), node.effects)
        with patch("quorune.compiler.trigger_control_and_counter_results._attacking_power_library_look_result", return_value=None):
            without_owner = compile_oracle_card(card, **options)
        self.assertEqual(1, len(without_owner.material_residuals))
        for old, new in (("you attack,", "you attack a player,"), ("attacking creatures", "creatures"),
                         ("top six", "top seven"), ("random order", "any order")):
            with self.subTest(new=new):
                altered = replace(card, oracle_text=card.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(altered, **options).status)
        game, source = self.scene(508301341)
        program, = (p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if p.event == "creature.attacks")
        deps = tuple(dep for dep in program.capability_dependencies if dep != ATTACK_POWER_LOOK_CAPABILITY)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        report = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertIn("capability:undeclared_runtime_dependency:" + ATTACK_POWER_LOOK_CAPABILITY, report["blockers"])

    def test_actual_live_attacking_power_private_split_face_and_random_remainder(self):
        game, source = self.scene(508301342)
        bear = self.add(game.engine, "Grizzly Bears")
        elf = self.add(game.engine, "Llanowar Elves")
        self.add(game.engine, "Ancient Brontodon")
        self.add(game.engine, "Ancient Brontodon", seat="C", ref="foreign-brontodon")
        shrink = self.add(game.engine, "Shrink", seat="B", zone="hand")
        self.add(game.engine, "Forest", seat="B")
        enchantment = self.add(game.engine, "Blind Obedience", seat="C")
        beyond, land, expensive, heat, rites, split, top = self.library(game, "A", (
            "Ornithopter", "Plains", "Ancient Brontodon", "Heat Ray", "Village Rites", "Wear // Tear", "Divination",
        ))
        self.commence(game, source, [(bear, "B"), (elf, "C")])
        self.cast(game, "B", shrink, [bear.ref])
        self.resolve_top(game)
        original = tuple(game.state.players["A"].zones["library"])
        self.assertEqual(-3, game.engine._numeric_stat(bear.object_id, "power"))
        shown = (top, split, rites, heat, expensive, land)
        options = self.open_look(game, "A", shown, (beyond,))
        self.assertEqual({(split.ref, "Tear"), (rites.ref, None), (heat.ref, None)},
                         {(row["card"], row["face"]) for row in options})
        tear, = (row for row in options if row["card"] == split.ref)
        ray, = (row for row in options if row["card"] == heat.ref)
        command = self.cast_choice(tear, split, face="Tear", targets=[enchantment.ref])
        self.reject(game, command, "B")
        self.reject(game, self.cast_choice(tear, beyond, targets=[enchantment.ref]))
        self.reject(game, self.cast_choice(tear, split, face="Wear", targets=[enchantment.ref]))
        self.reject(game, self.cast_choice(ray, heat, x=1, targets=[elf.ref]))
        game = self.replay(game, load=True)
        self.accept(game, command)
        spell = self.spell_on_stack(game, split)
        self.assertEqual(("Tear", "library"), (spell.chosen_face, spell.context["cast_origin"]))
        self.assertEqual(spell.ref, game.state.stack[-1].ref)
        self.assertEqual(0, self.trigger_count(game, source))
        remainder = tuple(game.state.players["A"].zones["library"])
        self.assertEqual({card.object_id for card in shown if card != split}, set(remainder[:5]))
        self.assertNotEqual(tuple(card.object_id for card in shown if card != split), remainder[:5])
        self.assertEqual(original[:-6], remainder[5:])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[enchantment.object_id].zone)
        self.replay(game, load=True)

    def test_actual_additional_cost_is_paid_before_bottoming(self):
        game, source = self.scene(508301343)
        bear = self.add(game.engine, "Grizzly Bears")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="foreign-bear")
        land, rites = self.library(game, "A", ("Plains", "Village Rites"))
        self.commence(game, source, [(bear, "B")])
        extra = tuple(game.state.cards[oid] for oid in reversed(game.state.players["A"].zones["library"][-6:-2]))
        option, = self.open_look(game, "A", (rites, land, *extra))
        self.assertEqual(rites.ref, option["card"])
        self.reject(game, self.cast_choice(option, rites, sacrifice_cards=[foreign.ref]))
        self.accept(game, self.cast_choice(option, rites, sacrifice_cards=[bear.ref]))
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        self.assertEqual("library", self.spell_on_stack(game, rites).context["cast_origin"])
        self.assertEqual(game.state.stack[-1].card_object_id, rites.object_id)
        self.resolve_top(game)
        self.replay(game, load=True)

    def test_actual_removed_attackers_and_departed_source_still_offer_zero(self):
        game, source = self.scene(508301344)
        bear = self.add(game.engine, "Grizzly Bears")
        disenchant = self.add(game.engine, "Disenchant", zone="hand")
        self.add(game.engine, "Plains")
        self.add(game.engine, "Wastes")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        land, costly, zero, fourth, fifth, sixth = self.library(game, "A", (
            "Plains", "Divination", "Ornithopter", "Plains", "Plains", "Plains",
        ))
        self.commence(game, source, [(bear, "C")])
        self.cast(game, "A", disenchant, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.cast(game, "B", bounce, [bear.ref])
        self.resolve_top(game)
        self.assertFalse(game.state.combat.attackers)
        options = self.open_look(game, "A", (sixth, fifth, fourth, zero, costly, land))
        option, = options
        self.assertEqual(zero.ref, option["card"])
        self.accept(game, self.cast_choice(option, zero))
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[zero.object_id].zone)
        self.replay(game, load=True)

    def test_actual_foreign_copy_has_its_own_zero_bound_and_private_decline(self):
        game, source = self.scene(508301345)
        bear = self.add(game.engine, "Grizzly Bears")
        favor = self.add(game.engine, "Return the Favor", seat="B", zone="hand")
        self.add(game.engine, "Grizzly Bears", seat="B", ref="foreign-bear")
        for index in range(3):
            self.add(game.engine, "Mountain", seat="B", ref=f"copy-mountain-{index}")
        own = self.library(game, "A", ("Plains", "Plains", "Plains", "Plains", "Plains", "Ornithopter"))
        foreign = self.library(game, "B", ("Plains", "Plains", "Plains", "Plains", "Plains", "Village Rites"))
        self.commence(game, source, [(bear, "C")])
        original = game.state.stack[-1]
        self.priority(game, "B")
        result = scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "cast:" + favor.ref,
            "modes": ["mode_1"], "targets": [original.ref], "pay": "auto"})
        self.resolve_top(game)
        self.assertEqual("B", game.state.stack[-1].controller)
        self.assertEqual([], self.open_look(game, "B", tuple(reversed(foreign)), tuple(own)))
        result = scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "choose", "choice": "decline"})
        bottom = game.state.players["B"].zones["library"][:6]
        self.assertEqual({card.object_id for card in foreign}, set(bottom))
        options = self.open_look(game, "A", tuple(reversed(own)), tuple(foreign))
        self.assertEqual({own[-1].ref}, {row["card"] for row in options})
        self.accept(game, {"action_id": "choose", "choice": "decline"})
        self.replay(game, load=True)
