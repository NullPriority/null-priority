"""Public single-card reveal and exact placement through live decisions."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.revealed_library_top_templates import (
    one_revealed_card_placement_template, scry_revealed_land_or_draw_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.one_revealed_card_placement import (
    ENTER_REVEALED_TOP_OPERATION, OneRevealedCardPlacement, SCRY_REVEALED_LAND_OR_DRAW_CAPABILITY,
    scry_revealed_land_or_draw_runtime_dependencies,
)
from scripts.build_test_database import build_fixture_database


LENS = "Fixture Forest Lens"
SIGNAL = "Fixture Sunset Signal"
WATCH = "Fixture Dawn Watch"
FIXTURES = ROOT / "tests" / "fixtures"
SCRY_LAND_OR_DRAW = (
    "Scry two, then reveal the top card of your library. If it’s a land card, "
    "put it onto the battlefield tapped. Otherwise, draw a card."
)


class ScryRevealedLandDrawShapeTests(unittest.TestCase):
    def test_versioned_sequence_requires_the_new_authority_and_exact_order(self):
        from quorune.oracle_ir import compile_oracle_card
        from test_granted_skulk import record

        _, effects, target_schema, coverage = scry_revealed_land_or_draw_template(SCRY_LAND_OR_DRAW)
        program = SimpleNamespace(effects=effects, target_schema=target_schema, coverage=coverage,
                                  handlers=(), capability_dependencies=())
        required = scry_revealed_land_or_draw_runtime_dependencies(program)
        self.assertIn(SCRY_REVEALED_LAND_OR_DRAW_CAPABILITY, required)
        self.assertIn("zone.draw.library_to_hand", required)
        for altered in (
            tuple(reversed(effects)), effects[1:], (effects[0], {**effects[1], "fallback": "hand"}),
        ):
            with self.subTest(altered=altered), self.assertRaises(ValueError):
                invalid = SimpleNamespace(**{**vars(program), "effects": altered})
                scry_revealed_land_or_draw_runtime_dependencies(invalid)
        for text in (
            SCRY_LAND_OR_DRAW.replace("tapped", "untapped"),
            SCRY_LAND_OR_DRAW.replace("draw a card", "put it into your hand"),
            SCRY_LAND_OR_DRAW.replace("Scry two, then ", ""),
        ):
            self.assertIsNone(scry_revealed_land_or_draw_template(text))
        legacy = OneRevealedCardPlacement("land", False, "hand").effect()
        self.assertEqual(2, legacy["schema_version"])
        self.assertEqual("hand", OneRevealedCardPlacement.from_effect(legacy).fallback)

        registry = load_default_capability_registry()
        ir = compile_oracle_card(record("{3}, {T}: " + SCRY_LAND_OR_DRAW, "Artifact"),
                                 capability_registry=registry, capability_profile="commander_review")
        node, = ir.faces[0].nodes
        self.assertEqual(effects, node.effects)
        self.assertIn(SCRY_REVEALED_LAND_OR_DRAW_CAPABILITY, node.capability_dependencies)
        if registry.capability(SCRY_REVEALED_LAND_OR_DRAW_CAPABILITY) is None:
            self.assertFalse(node.exact)
            self.assertTrue(any(SCRY_REVEALED_LAND_OR_DRAW_CAPABILITY in str(row.blockers)
                                for row in ir.material_residuals))
        else:
            self.assertEqual("exact", ir.status, ir.material_residuals)

    def test_choice_owner_publishes_one_identity_and_keeps_branch_on_nonarrival(self):
        from quorune.semantic_choices.one_revealed_card_placement import ONE_REVEALED_CARD_PLACEMENT_HANDLERS
        from quorune.semantic_runtime.revealed_library_top import EnterRevealedLibraryTopHandler

        start, place = ONE_REVEALED_CARD_PLACEMENT_HANDLERS
        effect = OneRevealedCardPlacement("land", False, "draw").effect() | {"player": "A"}
        draw = {"op": "draw", "player": "A", "count": 1, "private": True}
        row = SimpleNamespace(object_id="physical", logical_object_id="incarnation", ref="top", owner="A", types=("land",))
        query = SimpleNamespace(active_seats=("A", "B"), library_refs=lambda *args, **kwargs: (row.ref,),
                                object=lambda *args, **kwargs: row, revealed_card_entry_possible=True,
                                require_active_seat=lambda player: self.assertEqual("A", player))
        context = SimpleNamespace(actor="A", stack_controller="A", query=query, stack_label="Original stack")
        first = start.prepare(effect, context)
        reveal, = first.preparation_intents
        self.assertEqual(((row.ref,), True), (reveal.refs_top_first, reveal.public))
        followup, = first.auto_continue.prepend_effects
        placed = place.prepare(followup, context)
        self.assertIsNone(placed.request)
        entry, = placed.auto_continue.prepend_effects
        self.assertEqual(ENTER_REVEALED_TOP_OPERATION, entry["op"])
        handler = EnterRevealedLibraryTopHandler()
        plan = handler.lower(entry, SimpleNamespace(actor="A", default_reason="Original stack", query=query,
                                                     source=SimpleNamespace(stack_ref="S1")))
        intent, = plan.intents
        self.assertEqual((row.ref,), intent.arrangement.selected_refs)
        self.assertTrue(intent.arrangement.entry_tapped)
        # Only an entry instruction was issued, so redirected land entry cannot draw.
        self.assertFalse(placed.preparation_intents)
        row.types = ("artifact",)
        nonland = place.prepare(followup, context)
        self.assertEqual((draw,), nonland.auto_continue.prepend_effects)
        self.assertFalse(nonland.preparation_intents)
        query.library_refs = lambda *args, **kwargs: ()
        empty = start.prepare(effect, context)
        self.assertEqual((draw,), empty.auto_continue.prepend_effects)
        self.assertFalse(empty.preparation_intents)


class ScryRevealedLandDrawNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        cls.source = "Pinewindow Orrery"
        cls.land = "Copperfold Plain"
        cls.nonland = "Watchyard Clock"
        cls.dredger = "Ashmesh Scraper"
        commander = "Hillfoundry Clerk"

        def card(number, name, kind, *, text="", land=False, creature=False):
            return {
                "oracle_id": f"afdd810a-25c2-4eca-bf58-{number:012d}",
                "name": name, "type_line": kind, "oracle_text": text,
                "mana_cost": "" if land else "{2}", "cmc": 0 if land else 2,
                "power": "1" if creature else None, "toughness": "6" if creature else None,
                "colors": [], "color_identity": ["W"] if land else [],
                "keywords": ["Dredge"] if name == cls.dredger else [],
                "produced_mana": ["W"] if land else [], "layout": "normal", "released_at": "2026-01-01",
                "legalities": {"commander": "legal"},
            }

        fixture = folder / "original-top-reveal-cards.json"
        fixture.write_text(json.dumps({
            "schema_version": 1, "source": "Original scry and revealed progression",
            "fixture_kind": "public_exact-list_card_data", "rulings": [], "cards": [
                card(1, commander, "Legendary Creature — Artificer", creature=True),
                card(2, cls.land, "Basic Land — Plains", text="({T}: Add {W}.)", land=True),
                card(3, cls.source, "Artifact", text="{3}, {T}: " + SCRY_LAND_OR_DRAW),
                card(4, cls.nonland, "Artifact"),
                card(5, cls.dredger, "Artifact", text="Dredge 2"),
            ],
        }), encoding="utf-8")
        db = folder / "original-top-reveal.sqlite3"
        build_fixture_database([fixture], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Original scry and reveal", [
            DeckEntry(commander, 1, "commander"), DeckEntry(cls.land, 30),
        ], [commander])

    def test_generated_catalog_is_accepted_and_mismatched_catalogs_fail_closed(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import generated_programs
        from quorune.replacement.immutable import thaw_value

        card = self.db.lookup(self.source, fuzzy=False)
        programs = generated_programs(
            self.db, card, capability_registry=self.registry, capability_profile="commander_review",
        )
        program, = (candidate for candidate in programs if candidate.event == "activate")
        binding = bind_semantic_program_runtime(
            program, capability_registry=self.registry, profile="commander_review",
        )
        self.assertTrue(binding["strict"], binding["blockers"])
        required = scry_revealed_land_or_draw_runtime_dependencies(program)
        self.assertIn(SCRY_REVEALED_LAND_OR_DRAW_CAPABILITY, required)
        fields = {key: getattr(program, key) for key in (
            "key", "event", "active_zone", "event_condition", "trigger_limit", "cost_schema",
            "target_schema", "coverage", "effects", "handlers", "capability_dependencies",
        )}
        handler, = thaw_value(program.handlers)
        ability = handler["ability"]
        malformed = {key: value for key, value in handler.items() if key != "ability"}
        for changes in (
            {"handlers": (handler, handler)},
            {"handlers": (malformed,)},
            {"handlers": ({**handler, "handler_id": "activation.foreign.v1"},)},
            {"handlers": ({**handler, "schema_version": True},)},
            {"handlers": ({**handler, "ability": {**ability, "builtin_semantic_key": "foreign-program"}},)},
            {"active_zone": "graveyard"},
            {"target_schema": {"count": 1}},
            {"cost_schema": {**thaw_value(program.cost_schema), "tap_source": False}},
            {"effects": tuple(reversed(program.effects))},
        ):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "original ordered scry"):
                scry_revealed_land_or_draw_runtime_dependencies(SimpleNamespace(**{**fields, **changes}))
        self.assertEqual(required, scry_revealed_land_or_draw_runtime_dependencies(
            SimpleNamespace(**{**fields, "handlers": ()}),
        ))

    def activate(self, game):
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, self.source)
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 3})
        self.checkpoint(game)
        result = game.act("pilot:A", {"action_id": f"activate:{source.ref}:ab1"})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        return self.resolve(game)

    def choose_scry(self, game, *, top, bottom):
        result = game.act("pilot:A", {"action_id": "choose", "cards": {"top": top, "bottom": bottom}})
        self.assertTrue(result.ok, result.summary)
        return self.resolve(game)

    def events(self, game, code):
        return [event for event in game.state.events if event.code == code]

    def test_private_scry_changes_which_card_is_revealed_before_real_draw_or_tapped_entry(self):
        for index, (selected, other, zone) in enumerate((
            (self.land, self.nonland, "battlefield"), (self.nonland, self.land, "hand"),
        )):
            with self.subTest(zone=zone):
                game = self.session(78363495 + index)
                chosen = self.add(game.engine, selected, zone="library", ref="selected-after-scry")
                original = self.add(game.engine, other, zone="library", ref="old-top-now-private")
                for card in (chosen, original):
                    card.revealed_to = []
                pending = self.activate(game)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                self.assertFalse(self.events(game, "library.top.reveal"))
                view = json.dumps(game.packet("pilot:B", full=True))
                self.assertNotIn(chosen.ref, view)
                self.assertNotIn(original.ref, view)
                game = self.replay(game, load=True)
                draws_before = len(self.events(game, "card.draw"))
                self.assertIsNone(self.choose_scry(game, top=[chosen.ref], bottom=[original.ref]))
                reveal, = self.events(game, "library.top.reveal")
                self.assertEqual(selected, reveal.details["card"])
                placed = game.state.cards[chosen.object_id]
                self.assertEqual((zone, zone == "battlefield"), (placed.zone, placed.tapped))
                self.assertEqual(original.object_id, game.state.players["A"].zones["library"][0])
                draws = self.events(game, "card.draw")[draws_before:]
                self.assertEqual(int(zone == "hand"), len(draws))
                if draws:
                    self.assertGreater(draws[0].event_id, reveal.event_id)
                self.replay(game, load=True)

    def test_empty_top_uses_an_ordinary_failed_draw_without_public_reveal(self):
        game = self.session(78363497)
        for object_id in tuple(game.state.players["A"].zones["library"]):
            game.engine.move_card(object_id, "exile", log=False, semantic_events=False)
        self.assertIsNone(self.activate(game))
        self.assertFalse(self.events(game, "library.top.reveal"))
        self.assertEqual(1, len(self.events(game, "card.draw.empty")))
        self.assertTrue(game.state.players["A"].attempted_empty_draw)
        self.replay(game, load=True)

    def test_replacement_suspends_the_fallback_draw_without_revealing_twice_on_replay(self):
        game = self.session(78363498)
        dredger = self.add(game.engine, self.dredger, zone="graveyard", ref="optional-dredge")
        top = self.add(game.engine, self.nonland, zone="library", ref="public-before-dredge")
        top.revealed_to = []
        pending = self.activate(game)
        refs = pending.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["legal_refs"]
        pending = self.choose_scry(game, top=refs, bottom=[])
        self.assertEqual(("draw.replacement", ["A"]), (pending.kind, pending.actors))
        self.assertEqual(self.nonland, self.events(game, "library.top.reveal")[0].details["card"])
        self.assertEqual(top.object_id, game.state.players["A"].zones["library"][-1])
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "choice": dredger.ref})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[top.object_id].zone)
        self.assertEqual("hand", game.state.cards[dredger.object_id].zone)
        self.assertEqual(1, len(self.events(game, "library.top.reveal")))
        self.replay(game, load=True)


class OneRevealedCardPlacementTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "one-revealed-card-placement.sqlite3"
        build_fixture_database([
            FIXTURES / "bound-effect-program-cards.json",
            FIXTURES / "one-revealed-card-placement-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Fixture revealed card", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def game(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        return game

    def top(self, game, name, *, ref="public-placement-card"):
        card = self.add(game.engine, name, zone="library", ref=ref)
        card.revealed_to = []
        self.assert_closed(game, card)
        return card

    def reveals(self, game):
        return [event.details["card"] for event in game.state.events if event.code == "library.top.reveal"]

    def end_step_choice(self, game, source):
        self.prepare(game)
        self.checkpoint(game)
        self.until(game, lambda current: current.state.active_player == "A" and current.state.step == "end_step")
        choice = self.resolve(game)
        self.assertEqual(("semantic.choice", ("A",)), (choice.kind, tuple(choice.actors)))
        self.assertEqual(source.object_id, game.state.stack[-1].source_object_id)
        return choice

    def choose(self, game, actor, **fields):
        return game.act("pilot:" + actor, {"action_id": "choose", **fields})

    def test_closed_text_and_result_descriptor(self):
        bodies = (
            (LENS, OneRevealedCardPlacement("creature", False, "graveyard")),
            (SIGNAL, OneRevealedCardPlacement("permanent", True, "optional_bottom")),
            (WATCH, OneRevealedCardPlacement("creature", False, "optional_bottom")),
        )
        for name, expected in bodies:
            card = self.db.lookup(name, fuzzy=False)
            body = card.oracle_text.split(":", 1)[-1].strip() if name == LENS else card.oracle_text.split(", ", 1)[1]
            with self.subTest(name=name):
                self.assertEqual((expected.effect(),), one_revealed_card_placement_template(body)[1])
                for unsupported in (
                    body.replace("your library", "their library", 1),
                    body.replace("Reveal", "Look at", 1).replace("reveal", "look at", 1),
                    body.replace("onto the battlefield", "into your hand", 1),
                ):
                    self.assertIsNone(one_revealed_card_placement_template(unsupported))
                effect = expected.effect()
                for malformed in ({**effect, "schema_version": True}, {**effect, "entry_optional": 1},
                                  {**effect, "player": "B"}, {**effect, "combined_result": "extra"}):
                    with self.assertRaises(ValueError):
                        OneRevealedCardPlacement.from_effect(malformed)

    def test_activation_routes_only_the_current_top_to_the_printed_destination(self):
        for index, (name, expected) in enumerate((
            ("Generic Bound Body", "battlefield"), ("Generic Bound Draw Loss", "graveyard"), (None, None),
        )):
            with self.subTest(top=name):
                game = self.game(24661001 + index)
                source = self.add(game.engine, LENS)
                self.assert_closed(game, source)
                if name is None:
                    for object_id in tuple(game.state.players["A"].zones["library"]):
                        game.engine.move_card(object_id, "exile", log=False, semantic_events=False)
                    card = None
                else:
                    card = self.top(game, name)
                self.prepare(game, mana={"C": 1, "G": 1})
                self.checkpoint(game)
                action = game.act("pilot:A", {"action_id": f"activate:{source.ref}:ab1"})
                self.assertTrue(action.ok, action.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual([] if card is None else [name], self.reveals(game))
                if card is not None:
                    self.assertEqual(expected, game.state.cards[card.object_id].zone)
                self.replay(game)

    def test_pending_optional_bottom_preserves_hidden_neighbors_and_rejects_foreign_actor(self):
        game = self.game(24661005)
        source = self.add(game.engine, SIGNAL)
        hidden = self.top(game, "Generic Bound Body", ref="deeper-library-card")
        revealed = self.top(game, "Generic Bound Draw Loss")
        self.assert_closed(game, source)
        choice = self.end_step_choice(game, source)
        options = choice.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["legal_values"]
        self.assertEqual(["put_on_bottom", "keep"], list(options))
        observer = game.packet("pilot:B", full=True)
        self.assertIsNone(observer["decision"])
        self.assertNotIn(hidden.ref, json.dumps(observer))
        self.assertEqual([revealed.printed_name], self.reveals(game))
        game = self.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        self.assertFalse(self.choose(game, "B", choice="put_on_bottom").ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = self.choose(game, "A", choice="keep")
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(revealed.object_id, game.state.players["A"].zones["library"][-1])
        self.assertEqual([], game.state.cards[revealed.object_id].revealed_to)
        self.assertEqual([revealed.printed_name], self.reveals(game))
        self.replay(game)

    def test_aura_attachment_or_only_legal_fallback_survives_replay(self):
        for available in (False, True):
            with self.subTest(attachment_available=available):
                game = self.game(24661006 + int(available))
                source = self.add(game.engine, SIGNAL)
                target = self.add(game.engine, "Generic Bound Body", seat="B") if available else None
                card = self.top(game, "Control Magic")
                self.assert_closed(game, source)
                choice = self.end_step_choice(game, source)
                choices = choice.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["legal_values"]
                fallback = ["put_on_bottom", "keep"]
                self.assertEqual((["put_onto_battlefield"] + fallback) if available else fallback, list(choices))
                game = self.replay(game, load=True)
                if available:
                    issued = self.choose(game, "A", choice="put_onto_battlefield")
                    self.assertTrue(issued.ok, issued.summary)
                    pending = self.resolve(game)
                    self.assertEqual(("aura.entry", ("A",)), (pending.kind, tuple(pending.actors)))
                    self.assertEqual("library", game.state.cards[card.object_id].zone)
                    game = self.replay(game, load=True)
                    accepted = self.choose(game, "A", aura_target=target.ref)
                    self.assertTrue(accepted.ok, accepted.summary)
                    self.assertEqual(target.object_id, game.state.cards[card.object_id].attached_to)
                    self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
                else:
                    before = authoritative_state_hash(game.state)
                    invalid = self.choose(game, "A", choice="put_onto_battlefield")
                    self.assertFalse(invalid.ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    bottom = self.choose(game, "A", choice="put_on_bottom")
                    self.assertTrue(bottom.ok, bottom.summary)
                    self.assertEqual(card.object_id, game.state.players["A"].zones["library"][0])
                self.assertEqual([card.printed_name], self.reveals(game))
                self.replay(game)
