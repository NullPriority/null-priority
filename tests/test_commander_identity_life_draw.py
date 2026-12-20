"""Native activation pricing from pregame commander designations."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import GameConfig
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement.ordering import ReplacementChoiceRequired
from quorune.rules.activation.commander_identity_life import (
    ACTIVATION_COMMANDER_LIFE_CAPABILITY, ACTIVATION_COMMANDER_LIFE_FIELD,
    commander_identity_life_draw_runtime_dependencies,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database


CARD = "War Room"
PROFILE = "commander_review"
PAIR = ("Vial Smasher the Fierce", "Kraum, Ludevic's Opus")
COLORLESS = "Ulamog, the Ceaseless Hunger"
ISAMARU = "Isamaru, Hound of Konda"


class CommanderIdentityLifeDrawTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        root = Path(cls.temporary.name)
        fixtures = ROOT / "tests" / "fixtures"
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "commander-identity-mana-cards.json": {ISAMARU, COLORLESS, PAIR[0]},
            "commander-pairing-cards.json": {PAIR[1]},
        }
        paths = []
        for filename, names in support.items():
            payload = json.loads((fixtures / filename).read_text(encoding="utf-8"))
            payload["cards"] = [card for card in payload["cards"] if card["name"] in names]
            payload["rulings"] = []
            path = root / filename
            path.write_text(json.dumps(payload), encoding="utf-8")
            paths.append(path)
        db = root / "commander-life-draw.sqlite3"
        build_fixture_database([*paths, fixtures / "commander-identity-life-draw-cards.json"], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = cls.commander_deck((ISAMARU,))

    @staticmethod
    def commander_deck(names):
        return DeckDefinition("Commander life price", [
            *(DeckEntry(name, 1, "commander") for name in names),
            DeckEntry("Generic Bound Plains", 30),
        ], list(names))

    def game(self, names, seed):
        decks = {seat: self.commander_deck(names if seat == "A" else (ISAMARU,)) for seat in "ABCD"}
        return CommanderSession.create(self.db, decks, first_player="A", seed=seed,
                                       config=GameConfig(seed=seed, auto_pass_empty_priority=False))

    def actions(self, game, seat="A"):
        return game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]

    def test_exact_original_requires_its_closed_price_and_private_draw(self):
        record = self.db.lookup(CARD, fuzzy=False)
        opts = {"capability_registry": self.registry, "capability_profile": PROFILE}
        ir = compile_oracle_card(record, **opts)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        priced, = [node for node in ir.faces[0].nodes
                   if ACTIVATION_COMMANDER_LIFE_CAPABILITY in node.capability_dependencies]
        self.assertEqual(1, priced.cost[ACTIVATION_COMMANDER_LIFE_FIELD])
        for old, new in (("number of colors", "number of cards"), ("your commanders'", "an opponent's commander’s"),
                         ("Draw a card.", "Draw two cards.")):
            with self.subTest(operand=old):
                mutant = replace(record, oracle_text=record.oracle_text.replace(old, new, 1))
                self.assertNotEqual("exact", compile_oracle_card(mutant, **opts).status)
        game = self.session(622712100)
        room = self.add(game.engine, CARD)
        self.assert_closed(game, room)
        program, = [row for row in game.engine.semantics.programs_for_oracle(room.oracle_id)
                    if ACTIVATION_COMMANDER_LIFE_CAPABILITY in row.capability_dependencies]
        price = {k: v for k, v in program.cost_schema.items() if k != ACTIVATION_COMMANDER_LIFE_FIELD}
        with self.assertRaises(ValueError):
            commander_identity_life_draw_runtime_dependencies(replace(program, cost_schema=price))
        deps = tuple(dep for dep in program.capability_dependencies if dep != ACTIVATION_COMMANDER_LIFE_CAPABILITY)
        mutated = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        self.assertFalse(bind_semantic_program_runtime(
            mutated, capability_registry=self.registry, profile=PROFILE,
        )["strict"])

    def test_paid_draw_uses_payers_distinct_partner_colors_after_zone_and_control_changes(self):
        game = self.game(PAIR, 622712101)
        first, second = [next(card for card in game.state.cards.values()
                             if card.owner == "A" and card.printed_name == name) for name in PAIR]
        with self.assertRaises(ReplacementChoiceRequired) as choice:
            game.engine.move_card(first.object_id, "hand", log=False, semantic_events=False)
        decline, = [value for value in choice.exception.pending.choice.legal_selections
                    if value.startswith("decline:")]
        game.engine.move_card(first.object_id, "hand", log=False, semantic_events=False,
                              replacement_selections=(decline,))
        game.engine.move_card(second.object_id, "battlefield", controller="B", log=False, semantic_events=False)
        room = self.add(game.engine, CARD, seat="B")
        game.engine.change_control(room.object_id, "A", reason="Fixture separates activator and land owner")
        self.prepare(game, mana={"C": 3})
        self.checkpoint(game)
        self.assertEqual({"U", "B", "R"}, game.engine._commander_identity("A"))
        action = f"activate:{room.ref}:ab2"
        offer, = [row for row in self.actions(game) if row["id"] == action]
        self.assertEqual(3, offer["cost_summary"]["life"])
        before = authoritative_state_hash(game.state)
        rejected = game.act("pilot:B", {"action_id": action, "pay": "auto"})
        self.assertFalse(rejected.ok, rejected.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))
        life = game.state.players["A"].life
        library = game.state.players["A"].zones["library"]
        top_ref = game.state.cards[library[-1]].ref
        hand = len(game.state.players["A"].zones["hand"])
        paid = game.act("pilot:A", {"action_id": action, "pay": "auto"})
        self.assertTrue(paid.ok, paid.summary)
        self.assertEqual((life - 3, 0), (game.state.players["A"].life, game.state.players["A"].mana_pool["C"]))
        self.assertEqual(40, game.state.players["B"].life)
        self.assertEqual(hand, len(game.state.players["A"].zones["hand"]))
        self.assertTrue(game.state.cards[room.object_id].tapped)
        self.assertEqual(("activated_ability", "A"), (game.state.stack[-1].kind, game.state.stack[-1].controller))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand + 1, len(game.state.players["A"].zones["hand"]))
        self.assertIn(top_ref, json.dumps(game.packet("pilot:A", full=True)))
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(top_ref, json.dumps(game.packet(principal, full=True)))
        self.replay(game, load=True)

    def test_zero_color_payment_is_legal_and_missing_or_unaffordable_designation_cannot_pay(self):
        game = self.game((COLORLESS,), 622712102)
        room = self.add(game.engine, CARD)
        self.prepare(game, mana={"C": 3})
        self.checkpoint(game)
        action = f"activate:{room.ref}:ab2"
        offer, = [row for row in self.actions(game) if row["id"] == action]
        self.assertEqual(0, offer["cost_summary"]["life"])
        result = game.act("pilot:A", {"action_id": action, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(40, game.state.players["A"].life)
        self.assertEqual(0, game.state.players["A"].mana_pool["C"])
        self.assertTrue(game.state.cards[room.object_id].tapped)
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

        for missing in (False, True):
            with self.subTest(missing_designation=missing):
                game = self.game(PAIR, 622712103 + missing)
                room = self.add(game.engine, CARD)
                game.state.players["A"].life = 2
                if missing:
                    game.state.commander_oracle_ids["A"] = []
                self.prepare(game, mana={"C": 3})
                actions = {row["id"] for row in self.actions(game)}
                self.assertIn(f"activate:{room.ref}:ab1", actions)
                self.assertNotIn(f"activate:{room.ref}:ab2", actions)
                self.assertFalse(game.state.cards[room.object_id].tapped)


class TomeOfLegendsTests(InheritedNativeFixture, unittest.TestCase):
    name = "Tome of Legends"
    partners = ("Rograkh, Son of Rohgahh", "Ishai, Ojutai Dragonspeaker")

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "tome-of-legends.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/tome-of-legends-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Partners and pages", [
            *(DeckEntry(name, 1, "commander") for name in cls.partners), DeckEntry("Plains", 30),
        ], list(cls.partners))

    def commander(self, game, seat, number):
        card, = [value for value in game.state.cards.values() if value.owner == seat
                 and value.is_commander and value.printed_name == self.partners[number]]
        self.assertIsNotNone(card.commander_designation_id)
        return card

    def act(self, game, seat, **command):
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, seat, **command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def live(self, game, card):
        return game.state.cards[card.object_id]

    def pages(self, game, tome):
        return self.live(game, tome).counters.get("page", 0)

    def triggers(self, game, tome):
        return [row for row in game.state.stack if row.kind == "triggered_ability" and row.source_object_id == tome.object_id]

    def private_replay(self, game, hidden):
        for seat in game.engine.active_seats:
            visible = json.dumps(game.packet("pilot:" + seat, full=True))
            if seat != hidden.owner:
                self.assertNotIn(hidden.ref, visible)
                self.assertNotIn(hidden.object_id, visible)
                self.assertNotIn(hidden.printed_name, visible)
        return self.replay(game, load=True)

    def attack_as(self, game, actor, assignments):
        self.until(game, lambda s: s.state.pending_decision is not None and s.state.pending_decision.kind == "combat.attackers")
        self.assertEqual(["pilot:" + actor], game.pending_principals())
        command = {"action_id": "attack", "attackers": {card.ref: defender for card, defender in assignments}}
        self.reject(game, "D", **command)
        self.act(game, actor, **command)
        while game.state.pending_decision is not None and game.state.pending_decision.kind == "trigger.order":
            controller, = game.state.pending_decision.actors
            group = next(group for batch in game.state.pending_trigger_batches for group in batch.groups
                         if group.controller == controller and len(group.items) > 1)
            self.act(game, controller, action_id="order", triggers=[item.ref for item in group.items])

    def draw_action(self, game, tome):
        ability, = (row for row in game.engine._activated_abilities(self.live(game, tome))
                    if row.source_counter_removal_cost is not None)
        return f"activate:{tome.ref}:{ability.ability_id}"

    def test_actual_two_commanders_entry_attack_page_draw_and_original_tome_incarnation(self):
        game = self.session(90303081)
        tome = self.add(game.engine, self.name, zone="hand", ref="page-ledger")
        flicker = self.add(game.engine, "Ghostly Flicker", zone="hand")
        land = self.add(game.engine, "Plains", ref="linked-page-land")
        self.add(game.engine, "Fervor")
        hidden = self.add(game.engine, "Humble", zone="hand", ref="private-tome-draw")
        game.engine.move_card(hidden.object_id, "library", position="top", log=False)
        first, second = (self.commander(game, "A", n) for n in (0, 1))
        for card in (tome, flicker, first, second):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 7, "U": 2, "W": 1})
        self.checkpoint(game)
        self.cast(game, "A", tome)
        self.resolve_top(game)
        self.assertEqual(1, self.pages(game, tome))
        for commander in (first, second):
            before = self.pages(game, tome)
            self.cast(game, "A", commander)
            self.resolve_top(game)
            entered, = self.triggers(game, tome)
            self.assertEqual(("permanent.enter", commander.ref, "A", []),
                             (entered.context["event"], entered.context["card"], entered.controller, entered.targets))
            self.assertEqual(before, self.pages(game, tome))
            if commander is first:
                old = self.live(game, tome).logical_object_id
                self.cast(game, "A", flicker, [tome.ref, land.ref])
                self.resolve_top(game)
                self.assertNotEqual(old, self.live(game, tome).logical_object_id)
                self.assertEqual(1, self.pages(game, tome))
                still_queued, = self.triggers(game, tome)
                self.assertEqual(old, still_queued.context["source_logical_object_id"])
            self.resolve_top(game)
            self.assertEqual(1 if commander is first else before + 1, self.pages(game, tome))

        self.priority(game, "A")
        action = self.draw_action(game, tome)
        self.reject(game, "B", action_id=action)
        pool_before = sum(game.state.players["A"].mana_pool.values())
        self.act(game, "A", action_id=action)
        self.assertTrue(self.live(game, tome).tapped)
        self.assertEqual(1, self.pages(game, tome))
        self.assertEqual(pool_before - 1, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual("library", self.live(game, hidden).zone)
        game = self.private_replay(game, hidden)
        self.resolve_top(game)
        self.assertEqual("hand", self.live(game, hidden).zone)
        self.attack_as(game, "A", [(self.live(game, first), "B"), (self.live(game, second), "C")])
        attacks = self.triggers(game, tome)
        self.assertEqual({first.ref, second.ref}, {entry.context["card"] for entry in attacks})
        self.assertEqual(2, len(attacks))
        self.assertTrue(all(item.context["event"] == "creature.attacks" and item.controller == "A" for item in attacks))
        game = self.private_replay(game, hidden)
        self.resolve_top(game)
        self.assertEqual(2, self.pages(game, tome))
        self.resolve_top(game)
        self.assertEqual(3, self.pages(game, tome))
        self.private_replay(game, hidden)

    def test_actual_borrowed_commanders_follow_their_designation_in_both_directions(self):
        game = self.session(90303082)
        tome = self.add(game.engine, self.name)
        tome.counters["page"] = 1
        mine, foreign = self.commander(game, "A", 0), self.commander(game, "B", 1)
        for card in (mine, foreign):
            game.engine.move_card(card.object_id, "battlefield", controller=card.owner, log=False)
        own_steal = self.add(game.engine, "Act of Treason", zone="hand", ref="A-borrows-B")
        foreign_steal = self.add(game.engine, "Act of Treason", zone="hand", seat="B", ref="B-borrows-A")
        hidden = self.add(game.engine, "Humble", zone="hand", seat="D", ref="private-borrowed-commander")
        for i in range(3):
            self.add(game.engine, "Mountain", seat="B", ref=f"borrow-mana-{i}")
        self.prepare(game, mana={"C": 2, "R": 1})
        self.checkpoint(game)
        self.cast(game, "A", own_steal, [foreign.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("B", "A"), (self.live(game, foreign).owner, self.live(game, foreign).controller))
        self.attack_as(game, "A", [(self.live(game, foreign), "C")])
        self.assertEqual([], self.triggers(game, tome))
        self.assertEqual(1, self.pages(game, tome))
        game = self.private_replay(game, hidden)
        self.until(game, lambda s: s.state.active_player == "B" and s.state.phase == "precombat_main"
                   and s.state.pending_decision is not None and s.state.pending_decision.kind == "priority")
        self.cast(game, "B", foreign_steal, [mine.ref])
        self.resolve_top(game)
        self.assertEqual(("A", "B"), (self.live(game, mine).owner, self.live(game, mine).controller))
        self.attack_as(game, "B", [(self.live(game, mine), "C")])
        attack, = self.triggers(game, tome)
        self.assertEqual(("A", "B", mine.ref), (attack.controller, attack.context["controller"], attack.context["card"]))
        game = self.private_replay(game, hidden)
        self.resolve_top(game)
        self.assertEqual(2, self.pages(game, tome))
        self.private_replay(game, hidden)

    def test_actual_commander_copy_does_not_trigger_and_zero_page_cost_cannot_pay(self):
        game = self.session(90303083)
        tome = self.add(game.engine, self.name)
        mine = self.commander(game, "A", 0)
        game.engine.move_card(mine.object_id, "battlefield", controller="A", log=False)
        clone = self.add(game.engine, "Clone", zone="hand", seat="B")
        self.add(game.engine, "Fervor", seat="B")
        hidden = self.add(game.engine, "Humble", zone="hand", seat="D", ref="private-copy-commander")
        self.prepare(game, active="B", actor="B", mana={"C": 3, "U": 1})
        game.state.current_turn = replace(game.state.current_turn, player="B")
        game.state.last_normal_turn_player = "B"
        game.state.players["A"].mana_pool["C"] = 1
        self.checkpoint(game)
        self.cast(game, "B", clone)
        self.assertEqual("replacement.order", self.resolve(game).kind)
        options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        model, = [row for row in options if mine.ref in row["id"] and not row["id"].startswith("decline:")]
        self.act(game, "B", action_id="choose", replacement=model["id"])
        self.assertEqual(self.partners[0], game.engine.display_name(clone.object_id))
        self.assertFalse(self.live(game, clone).is_commander)
        self.assertIsNone(self.live(game, clone).commander_designation_id)
        self.assertEqual([], self.triggers(game, tome))
        self.attack_as(game, "B", [(self.live(game, clone), "C")])
        self.assertEqual([], self.triggers(game, tome))
        self.priority(game, "A")
        self.reject(game, "A", action_id=self.draw_action(game, tome))
        self.assertEqual(0, self.pages(game, tome))
        self.assertFalse(self.live(game, tome).tapped)
        self.private_replay(game, hidden)

    def test_original_page_program_and_occurrence_authority_are_complete(self):
        from quorune.rules.owned_commander_occurrences import CAPABILITY, owned_commander_event_condition
        from test_controller_creature_keyword_absence import register_card

        record = self.db.lookup(self.name, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": PROFILE}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        entry, observed, draw = ir.faces[0].nodes
        self.assertEqual(("zone.change", "permanent.enter", "activate"), (entry.event, observed.event, draw.event))
        self.assertEqual(owned_commander_event_condition(), observed.event_condition)
        result, semantics = register_card(self.db, self.registry, record.name)
        self.assertTrue(result["strict_capability_ready"], result["blockers"])
        program, = [row for row in semantics.programs_for_oracle(record.oracle_id) if row.event == "permanent.enter"]
        deps = [dep for dep in program.capability_dependencies if dep != CAPABILITY]
        withheld = replace(program, capability_dependencies=deps,
            capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        result = bind_semantic_program_runtime(withheld, capability_registry=self.registry, profile=PROFILE)
        self.assertIn("capability:undeclared_runtime_dependency:" + CAPABILITY, result["blockers"])
        single = owned_commander_event_condition()
        single["event_subscriptions"].pop()
        with self.assertRaises(ValueError):
            replace(program, event_condition=single)
        for mutated in (replace(program, coverage=(*program.coverage, "one_or_more_event_batch")),
                        replace(program, effects=[{**program.effects[0], "card": "$source"}])):
            self.assertFalse(bind_semantic_program_runtime(
                mutated, capability_registry=self.registry, profile=PROFILE,
            )["strict"])
        from unittest.mock import patch
        with patch("quorune.compiler.fixed_public_multi_event_bindings.owned_commander_page_node", return_value=None):
            incomplete = compile_oracle_card(record, **options)
        self.assertEqual(1, len(incomplete.material_residuals))

    def test_nakia_commander_entry_monarch_compiles_closed_and_rejects_mutations(self):
        from quorune.card_programs.adapters import _compile_best_available_card_program_from_ir
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.carddb import CardRecord
        from quorune.rules.owned_commander_occurrences import (
            CAPABILITY, ENTRY_MONARCH_TEMPLATE, owned_commander_entry_condition,
            owned_commander_occurrence_dependencies,
        )
        from quorune.semantics import SemanticRegistry

        record = CardRecord(
            oracle_id="fixture:nakia-wakandan-operative",
            name="Nakia, Wakandan Operative",
            mana_cost="{3}{G}", mana_value=4.0,
            type_line="Legendary Creature — Human Warrior",
            oracle_text="Whenever your commander enters, you become the monarch.",
            power="3", toughness="3", loyalty=None, defense=None,
            colors=("G",), color_identity=("G",), keywords=(), produced_mana=(),
            layout="normal", released_at="2026-01-01",
            legalities={"commander": "legal"}, faces=(), raw={},
        )
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(ENTRY_MONARCH_TEMPLATE, node.template_id)
        self.assertEqual(owned_commander_entry_condition(), node.event_condition)
        self.assertIn(CAPABILITY, node.capability_dependencies)
        self.assertIn("variant.monarch.designate", node.capability_dependencies)
        class NoRulings:
            def rulings(self, card): return ()
        program = _compile_best_available_card_program_from_ir(
            NoRulings(), record, ir, semantic_registry=SemanticRegistry(),
            capability_registry=self.registry, capability_profile=PROFILE,
        )
        bound = bind_card_program_runtime(program, capability_registry=self.registry, profile=PROFILE)
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        trigger, = program.abilities
        self.assertTrue(owned_commander_occurrence_dependencies(trigger, None))
        for mutated in (
            replace(trigger, effects=[{"op": "draw", "player": "$controller", "count": 1}]),
            replace(trigger, coverage=(*trigger.coverage, "one_or_more_event_batch")),
            replace(trigger, coverage=(*trigger.coverage, "intervening_condition")),
            replace(trigger, event="creature.attacks"),
        ):
            with self.assertRaises(ValueError):
                owned_commander_occurrence_dependencies(mutated, None)
        from unittest.mock import patch
        with patch("quorune.compiler.fixed_public_multi_event_bindings.owned_commander_monarch_node", return_value=None):
            incomplete = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual(1, len(incomplete.material_residuals))
