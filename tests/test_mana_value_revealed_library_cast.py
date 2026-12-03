"""Actual from-hand cast events, public reveal, free spell and random bottom."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import FrozenMap
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.revealed_library_cast import (
    CAPABILITY, HAND_CAST_CONDITION, MANA_VALUE_CAST_CONTEXT, mana_value_cast_instruction,
)
from scripts.build_test_database import build_fixture_database


SOURCE = "Sunbird's Invocation"
SUPPORT = {
    "next-personal-turn-protection-cards.json": {"Grizzly Bears", "Isamaru, Hound of Konda", "Plains", "Revitalize", "Sol Ring"},
    "bounded-hand-cast-cards.json": {"Wear // Tear", "Village Rites"},
    "bargain-cards.json": {"Counterspell", "Divination", "Ornithopter"},
    "external-entry-tapped-cards.json": {"Blind Obedience"},
    "own-combat-entwine-cards.json": {"Savage Beating"},
    "library-search-rules-cards.json": {"Opt"},
}

_MATCH_OBSERVER = "Orchard Prism"
_MATCH_TEXT = (
    "Whenever an opponent casts a spell, you may reveal the top card of your library. If you reveal it, "
    "you may cast the revealed card without paying its mana cost if its spell mana value equals that spell's mana value."
)
_MATCH_X_SPELL = "Trace a Fault"
_MATCH_COUNTER = "Fold the Map"
_MATCH_PROTOTYPE = "Belfry Hauler"
_MATCH_SPLIT_FIRST, _MATCH_SPLIT_SECOND = "Sweep the Loft", "Warm the Kiln"
_MATCH_SPLIT = _MATCH_SPLIT_FIRST + " // " + _MATCH_SPLIT_SECOND
_MATCH_FREE_X = "Weigh the Coals"
_MATCH_SACRIFICE = "Rekindle the Furnace"


class MatchingTopCastTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from scripts.build_test_database import _card_payload
        from test_bound_effect_programs import record

        cls.temporary = TemporaryDirectory()
        directory = Path(cls.temporary.name)
        path = directory / "matching-top-cast.sqlite3"
        raw = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        seed_cards = {"Generic Bound Commander", "Generic Bound Plains", "Generic Bound Body"}
        cards = [row for row in raw["cards"] if row["name"] in seed_cards]
        split = (
            {"name": _MATCH_SPLIT_FIRST, "type_line": "Instant", "mana_cost": "{1}{U}",
             "oracle_text": "Draw a card.", "colors": ["U"]},
            {"name": _MATCH_SPLIT_SECOND, "type_line": "Sorcery", "mana_cost": "{3}{R}",
             "oracle_text": "You gain 2 life.", "colors": ["R"]},
        )
        for i, (name, text, kind, cost, mv, extra) in enumerate((
            (_MATCH_OBSERVER, _MATCH_TEXT, "Enchantment", "{2}", 2, {}),
            (_MATCH_X_SPELL, "Draw a card.", "Instant", "{X}{U}", 1, {}),
            (_MATCH_COUNTER, "Counter target spell.", "Instant", "{0}", 0, {}),
            (_MATCH_PROTOTYPE, "Prototype {1}{U} — 2/4", "Artifact Creature — Construct", "{7}", 7,
             {"keywords": ("Prototype",), "power": "6", "toughness": "5"}),
            (_MATCH_SPLIT, "Draw a card. // You gain 2 life.", "Instant // Sorcery", "{1}{U} // {3}{R}", 6,
             {"layout": "split", "faces": split}),
            (_MATCH_FREE_X, "You gain 1 life.", "Sorcery", "{X}{R}", 1, {}),
            (_MATCH_SACRIFICE, "As an additional cost to cast this spell, sacrifice a creature.\nDraw a card.",
             "Sorcery", "{3}", 3, {}),
        )):
            cards.append(_card_payload(replace(
                record(text, kind), name=name, oracle_id=f"00000000-0000-4000-8000-{209030 + i:012}",
                mana_cost=cost, mana_value=mv, colors=(), color_identity=(), **extra,
            )))
        fixture = directory / "matching-top-cast.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
        build_fixture_database([fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Matching top cast", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def command(self, game, response, *, seat="A", valid=True):
        before = (authoritative_state_hash(game.state), len(game.commands))
        result = game.act(f"pilot:{seat}", response)
        self.assertEqual(valid, result.ok, result.summary)
        if not valid:
            self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))

    def make_scene(self, top, *, seed, x, pay_sacrifice=False, remove_original=False):
        game = self.session(seed)
        observer = self.add(game.engine, _MATCH_OBSERVER)
        original = self.add(game.engine, _MATCH_X_SPELL, seat="B", zone="hand")
        hidden = self.add(game.engine, _MATCH_PROTOTYPE, zone="library", ref="library-identity-under-top")
        top_card = self.add(game.engine, top, zone="library", ref="library-identity-at-top")
        for library_card in (hidden, top_card):
            library_card.known_to = []
            library_card.revealed_to = []
        answer = self.add(game.engine, _MATCH_COUNTER, zone="hand")
        sacrificed = self.add(game.engine, "Generic Bound Body") if pay_sacrifice else None
        for card in (observer, original, top_card, answer):
            self.assert_closed(game, card)
        self.prepare(game)
        game.state.players["B"].mana_pool.update({"U": 1, "C": x})
        self.checkpoint(game)
        self.priority(game, "B")
        offer = self.action(game, "B", original)
        self.command(game, {"action_id": offer["id"], "x": x, "pay": "auto"}, seat="B")
        spell = next(item for item in game.state.stack if item.card_object_id == original.object_id)
        self.assertEqual(x, spell.x_value)
        trigger = next(item for item in game.state.stack if item.source_object_id == observer.object_id)
        self.assertEqual((spell.ref, "B", x + 1), (trigger.context["stack"], trigger.context["controller"],
                                                 trigger.context["mana_value"]))
        if remove_original:
            self.priority(game, "A")
            option = self.action(game, "A", answer)
            self.command(game, {"action_id": option["id"], "targets": [spell.ref], "pay": "auto"})
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        if remove_original:
            self.assertEqual("graveyard", game.state.cards[original.object_id].zone)
        for seat in "ABCD":
            packet = game.packet(f"pilot:{seat}", full=True)
            self.assertNotIn(top_card.ref, json.dumps(packet))
            self.assertNotIn(hidden.ref, json.dumps(packet))
        return game, top_card, hidden, sacrificed

    def reveal(self, game, top, hidden):
        self.command(game, {"action_id": "choose", "choice": "reveal"}, seat="B", valid=False)
        game = self.replay(game, load=True)
        self.command(game, {"action_id": "choose", "choice": "reveal"})
        event, = [event for event in game.state.events if event.code == "library.top.reveal"]
        self.assertEqual((top.object_id,), tuple(event.changed_objects))
        for seat in "BCD":
            packet = game.packet(f"pilot:{seat}", full=True)
            self.assertIn("library.top.reveal", json.dumps(packet))
            self.assertNotIn(hidden.ref, json.dumps(packet))
            if game.state.pending_decision is not None and game.state.pending_decision.kind == "semantic.choice":
                self.assertIsNone(packet["decision"])
        return game

    def choice(self, game, top, **fields):
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        option, = ctx.get("cast_options") or ctx["context"]["cast_options"]
        response = {"action_id": "choose", "choice": "cast", "cast": {
            "card": top.ref, "cost_option": option["id"], "pay": "auto", **fields,
        }}
        return option, response

    def test_matching_top_version_is_closed_to_its_original_trigger(self):
        from quorune.rules.revealed_library_cast import (
            MATCHED_TOP_CAST_CAPABILITY, MATCHED_TOP_CAST_CONDITION, matching_top_cast_instruction,
        )

        card = self.db.lookup(_MATCH_OBSERVER)
        arguments = dict(capability_registry=self.registry, capability_profile="commander_review")
        ir = compile_oracle_card(card, **arguments)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(("spell.cast", "battlefield", MATCHED_TOP_CAST_CONDITION),
                         (node.event, node.active_zone, FrozenMap(node.event_condition)))
        self.assertEqual((matching_top_cast_instruction(),), node.effects)
        self.assertIn(MATCHED_TOP_CAST_CAPABILITY, node.capability_dependencies)
        for old, new in (("opponent casts", "player casts"), ("top card", "top two cards"),
                         ("equals", "is lower than"), ("may reveal", "reveal")):
            with self.subTest(new=new):
                self.assertNotEqual("exact", compile_oracle_card(replace(
                    card, oracle_text=card.oracle_text.replace(old, new)), **arguments).status)
        game = self.session(2090030)
        provider = self.add(game.engine, _MATCH_OBSERVER)
        program, = game.engine.semantics.programs_for_oracle(provider.oracle_id)
        deps = tuple(dep for dep in program.capability_dependencies if dep != MATCHED_TOP_CAST_CAPABILITY)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        native = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertIn(f"capability:undeclared_runtime_dependency:{MATCHED_TOP_CAST_CAPABILITY}", native["blockers"])

    def test_original_announced_x_selects_matching_prototype_or_split_after_source_spell_leaves_stack(self):
        for index, (name, method, face) in enumerate((
            (_MATCH_PROTOTYPE, "prototype", None), (_MATCH_SPLIT, None, _MATCH_SPLIT_FIRST),
        )):
            with self.subTest(form=name):
                game, top, hidden, _ = self.make_scene(name, seed=2090040 + index, x=1, remove_original=True)
                game = self.reveal(game, top, hidden)
                option, response = self.choice(game, top)
                self.assertEqual((method, face), (option["cast_method"], option["face"]))
                self.assertEqual(0, sum(option["requirements"].values()))
                self.command(game, {**response, "cast": {**response["cast"], "card": hidden.ref}}, valid=False)
                game = self.replay(game, load=True)
                self.command(game, response)
                cast, = [item for item in game.state.stack if item.card_object_id == top.object_id]
                self.assertEqual("library", cast.context["cast_origin"])
                self.assertEqual(2, game.engine._effective_card_data(game.state.cards[top.object_id])["mana_value"])
                self.assertEqual(hidden.object_id, game.state.players["A"].zones["library"][-1])
                self.assertIsNone(self.resolve(game))
                self.replay(game, load=True)

    def test_decline_or_mismatch_never_moves_original_top(self):
        for index, (reveal, x) in enumerate(((False, 1), (True, 2), (True, 1))):
            with self.subTest(reveal=reveal, x=x):
                game, top, hidden, _ = self.make_scene(_MATCH_SPLIT, seed=2090050 + index, x=x)
                library = tuple(game.state.players["A"].zones["library"])
                if reveal:
                    game = self.reveal(game, top, hidden)
                    if x == 1:
                        self.command(game, {"action_id": "choose", "choice": "decline"})
                else:
                    self.command(game, {"action_id": "choose", "choice": "decline"})
                    self.assertFalse(any(event.code == "library.top.reveal" for event in game.state.events))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(library, tuple(game.state.players["A"].zones["library"]))
                self.replay(game, load=True)

    def test_free_candidate_x_remains_zero_and_mandatory_cost_still_uses_canonical_payment(self):
        for index, (name, x, cost) in enumerate(((_MATCH_FREE_X, 0, False), (_MATCH_SACRIFICE, 2, True))):
            with self.subTest(cost=cost):
                game, top, hidden, sacrificed = self.make_scene(name, seed=2090060 + index, x=x, pay_sacrifice=cost)
                game = self.reveal(game, top, hidden)
                option, unsupported = self.choice(game, top)
                if cost:
                    self.assertIn(sacrificed.ref, option["choice_schema"]["sacrifice_cards"]["legal_refs"])
                    self.command(game, unsupported, valid=False)
                    _, response = self.choice(game, top, sacrifice_cards=[sacrificed.ref])
                else:
                    _, nonzero = self.choice(game, top, x=4)
                    self.command(game, nonzero, valid=False)
                    _, response = self.choice(game, top, x=0)
                self.command(game, response)
                cast, = [item for item in game.state.stack if item.card_object_id == top.object_id]
                if cost:
                    self.assertEqual("graveyard", game.state.cards[sacrificed.object_id].zone)
                else:
                    self.assertEqual(0, cast.x_value)
                self.assertIsNone(self.resolve(game))
                self.replay(game, load=True)

    def test_omitting_matching_top_compiler_instruction_is_detected(self):
        from quorune.compiler.event_outcome_templates import fixed_event_outcome_template as original

        def without_matching_top(*args, **kwargs):
            result = original(*args, **kwargs)
            return None if result and result[0][0] == "opponent-cast-revealed-top-mana-value-match-v3" else result

        card = self.db.lookup(_MATCH_OBSERVER)
        arguments = dict(capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", compile_oracle_card(card, **arguments).status)
        with patch("quorune.compiler.event_outcome_templates.fixed_event_outcome_template", side_effect=without_matching_top):
            self.assertNotEqual("exact", compile_oracle_card(card, **arguments).status)



class ManaValueRevealedLibraryCastTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        sources = [fixtures / "mana-value-revealed-library-cast-cards.json"]
        for name, selected in SUPPORT.items():
            data = json.loads((fixtures / name).read_bytes())
            data["cards"] = [card for card in data["cards"] if card["name"] in selected]
            assert {card["name"] for card in data["cards"]} == selected, name
            oracle_ids = {card["oracle_id"] for card in data["cards"]}
            data["rulings"] = [row for row in data.get("rulings", []) if row["oracle_id"] in oracle_ids]
            support = folder / name
            support.write_text(json.dumps(data), encoding="utf-8")
            sources.append(support)
        database = folder / "revealed-mana-value-cast.sqlite3"
        build_fixture_database(sources, database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Reveal by committed cast mana value", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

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
        result = game.act("pilot:" + seat, command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))

    def accept(self, game, command):
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)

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


class AttackingPowerLibraryLookTests(InheritedNativeFixture, unittest.TestCase):
    cast_choice = ManaValueRevealedLibraryCastTests.cast_choice
    reject = ManaValueRevealedLibraryCastTests.reject
    accept = ManaValueRevealedLibraryCastTests.accept
    spell_on_stack = ManaValueRevealedLibraryCastTests.spell_on_stack

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "attacking-power-look.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/attack-power-private-library-cast-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Private attack look", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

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
        self.prepare(game)
        self.checkpoint(game)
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
        with patch("quorune.compiler.trigger_result_templates._attacking_power_library_look_result", return_value=None):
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
        result = game.act("pilot:B", {"action_id": "cast:" + favor.ref,
            "modes": ["mode_1"], "targets": [original.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        self.assertEqual("B", game.state.stack[-1].controller)
        self.assertEqual([], self.open_look(game, "B", tuple(reversed(foreign)), tuple(own)))
        result = game.act("pilot:B", {"action_id": "choose", "choice": "decline"})
        self.assertTrue(result.ok, result.summary)
        bottom = game.state.players["B"].zones["library"][:6]
        self.assertEqual({card.object_id for card in foreign}, set(bottom))
        options = self.open_look(game, "A", tuple(reversed(own)), tuple(foreign))
        self.assertEqual({own[-1].ref}, {row["card"] for row in options})
        self.accept(game, {"action_id": "choose", "choice": "decline"})
        self.replay(game, load=True)
