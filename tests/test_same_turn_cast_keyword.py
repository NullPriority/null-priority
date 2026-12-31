"""A chapter creates an end-of-turn repeated cast trigger after its Saga leaves."""
from dataclasses import replace
import json
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from quorune import event_spell_copy_model as cast_model
from quorune.event_spell_copy_model import SAME_TURN_CAST_KEYWORD_FIELD
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.saga_progression import dispatch_saga_chapters
from quorune.trigger_processing import enqueue_trigger_batch
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


class SameTurnCastKeywordTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='same-turn-cast.sqlite3',
        sources=(
            'bound-effect-program-cards.json',
            'scryfall-exact-lists.json',
            'attached-destruction-set-cards.json',
            'announced-x-public-damage-set-cards.json',
            'rediscover-the-way-pinned-cards.json',
        ),
        deck_name='Recurring cast keyword',
    )

    def test_original_rediscover_repeats_for_same_turn_noncreature_casts_after_saga_departure(self):
        game = self.session(603711)
        source = self.add(game.engine, "Rediscover the Way", ref="native-rediscover")
        first = self.add(game.engine, "Grizzly Bears", ref="native-cast-keyword-first")
        second = self.add(game.engine, "Grizzly Bears", ref="native-cast-keyword-second")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="foreign-cast-keyword")
        bolts = tuple(self.add(game.engine, "Lightning Bolt", zone="hand", ref=f"native-cast-bolt-{number}")
                      for number in (1, 2))
        opposing = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="foreign-cast-bolt")
        creature = self.add(game.engine, "Grizzly Bears", zone="hand", ref="native-creature-cast")
        for number in range(3):
            self.add(game.engine, "Mountain", ref=f"native-cast-red-source-{number}")
        self.add(game.engine, "Mountain", seat="B", ref="foreign-cast-red-source")
        self.assert_closed(game, source)
        for bolt in (*bolts, opposing, creature):
            self.assert_closed(game, bolt)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 1, "R": 2, "G": 1})
        game.state.players["B"].mana_pool.update({"R": 1})
        source.counters["lore"] = 3
        chapter = []
        dispatch_saga_chapters(game.engine, source, previous_lore=2, trigger_batch=chapter)
        enqueue_trigger_batch(game.engine, chapter)
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.priority_player = None
        game.state.priority_passes = []
        game.engine._grant_priority("A")
        game.engine.pump()
        self.checkpoint(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        waiting, = [trigger for trigger in game.state.delayed_triggers if SAME_TURN_CAST_KEYWORD_FIELD in trigger.condition]
        self.assertFalse(waiting.once)
        self.assertEqual(game.state.turn_sequence, waiting.expires_turn_sequence)

        self.cast(game, "A", creature)
        self.assertIsNone(self.resolve(game))
        self.cast(game, "B", opposing, ("D",))
        self.assertIsNone(self.resolve(game))

        for bolt, recipient in zip(bolts, (first, second), strict=True):
            self.assertEqual(waiting.created_turn_sequence, game.state.turn_sequence)
            self.cast(game, "A", bolt, ("D",))
            self.assertEqual("semantic.target", game.state.pending_decision.kind)
            offer, = [row for row in game.packet("pilot:A", full=True)["decision"]["legal_actions"]
                       if row["id"] == "choose"]
            self.assertTrue({first.ref, second.ref} <= set(offer["target_schema"]["legal_refs"]))
            self.assertNotIn(foreign.ref, offer["target_schema"]["legal_refs"])
            self.target(game, "A", (recipient.ref,))
            self.assertIsNone(self.resolve(game))
            current = game.state.cards[recipient.object_id]
            self.assertIn("double strike", {name.casefold() for name in game.engine._effective_card_data(current)["keywords"]})
        self.assertTrue(waiting.active)
        self.replay(game, load=True)

    def test_drop_recurring_cast_carrier_leaves_only_the_original_third_chapter(self):
        card = self.db.lookup("Rediscover the Way", fuzzy=False)
        arguments = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        from quorune.compiler.target_effect_corpus_assurance import TargetEffectCorpusCollector

        ir = compile_oracle_card(card, **arguments)
        self.assertEqual("exact", ir.status)
        TargetEffectCorpusCollector().observe(card, ir)
        from quorune.event_spell_copy_model import SAME_TURN_CAST_KEYWORD_CAPABILITY
        from tests.common import registry_without_capability

        arguments["capability_registry"] = registry_without_capability(SAME_TURN_CAST_KEYWORD_CAPABILITY)
        modified = compile_oracle_card(card, **arguments)
        self.assertEqual(1, len(modified.material_residuals))


_SAGA_FORMATS = {
    "alchemy": "not_legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
    "duel": "legal", "future": "not_legal", "gladiator": "legal", "historic": "legal", "legacy": "legal",
    "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal", "pauper": "not_legal",
    "paupercommander": "not_legal", "penny": "legal", "pioneer": "legal", "predh": "not_legal",
    "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "legal",
    "tlr": "not_legal", "vintage": "legal",
}
_RECURRING_CAST_SAGAS = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [
        {
            "oracle_id": "6107f9aa-3373-4166-b4b8-a26fd6d69c72", "name": "Showdown of the Skalds",
            "mana_cost": "{2}{R}{W}", "cmc": 4.0, "type_line": "Enchantment — Saga",
            "oracle_text": "(As this Saga enters and after your draw step, add a lore counter. Sacrifice after III.)\n"
                           "I — Exile the top four cards of your library. Until the end of your next turn, you may "
                           "play those cards.\n"
                           "II, III — Whenever you cast a spell this turn, put a +1/+1 counter on target creature "
                           "you control.",
            "power": None, "toughness": None, "loyalty": None, "defense": None, "layout": "saga",
            "released_at": "2021-02-05", "colors": ["R", "W"], "color_identity": ["R", "W"],
            "keywords": [], "produced_mana": [], "faces": [], "legalities": _SAGA_FORMATS,
        },
        {
            "oracle_id": "680a8e14-053f-4cde-a060-e1b36873cf14", "name": "Rediscover the Way",
            "mana_cost": "{U}{R}{W}", "cmc": 3.0, "type_line": "Enchantment — Saga",
            "oracle_text": "(As this Saga enters and after your draw step, add a lore counter. Sacrifice after III.)\n"
                           "I, II — Look at the top three cards of your library. Put one of them into your hand and "
                           "the rest on the bottom of your library in any order.\n"
                           "III — Whenever you cast a noncreature spell this turn, target creature you control gains "
                           "double strike until end of turn.",
            "power": None, "toughness": None, "loyalty": None, "defense": None, "layout": "saga",
            "released_at": "2025-04-11", "colors": ["R", "U", "W"], "color_identity": ["R", "U", "W"],
            "keywords": [], "produced_mana": [], "faces": [],
            "legalities": {
                **_SAGA_FORMATS, "alchemy": "legal", "future": "legal", "standard": "legal",
                "standardbrawl": "legal", "tlr": "legal",
            },
        },
    ],
    "rulings": [
        {
            "oracle_id": "6107f9aa-3373-4166-b4b8-a26fd6d69c72", "published_at": "2021-02-05", "source": "wotc",
            "comment": "A chapter ability doesn’t trigger if a lore counter is put on a Saga that already had a "
                       "number of lore counters greater than or equal to that chapter’s number. For example, the "
                       "third lore counter put on a Saga causes the chapter III ability to trigger, but chapters "
                       "I and II won’t trigger again.",
        },
        {
            "oracle_id": "6107f9aa-3373-4166-b4b8-a26fd6d69c72", "published_at": "2021-02-05", "source": "wotc",
            "comment": "Any cards you don’t play by the end of your next turn will remain exiled.",
        },
        {
            "oracle_id": "6107f9aa-3373-4166-b4b8-a26fd6d69c72", "published_at": "2021-02-05", "source": "wotc",
            "comment": "As a Saga enters the battlefield, its controller puts a lore counter on it. As your "
                       "precombat main phase begins (immediately after your draw step), you put another lore "
                       "counter on each Saga you control. Putting a lore counter on a Saga in either of these "
                       "ways doesn’t use the stack.",
        },
        {
            "oracle_id": "6107f9aa-3373-4166-b4b8-a26fd6d69c72", "published_at": "2021-02-05", "source": "wotc",
            "comment": "Each symbol on the left of a Saga’s text box represents a chapter ability. A chapter "
                       "ability is a triggered ability that triggers when a lore counter that is put on the Saga "
                       "causes the number of lore counters on the Saga to become equal to or greater than the "
                       "ability’s chapter number. Chapter abilities are put onto the stack and may be responded "
                       "to.",
        },
        {
            "oracle_id": "6107f9aa-3373-4166-b4b8-a26fd6d69c72", "published_at": "2021-02-05", "source": "wotc",
            "comment": "If multiple chapter abilities trigger at the same time, their controller puts them on "
                       "the stack in any order. If any of them require targets, those targets are chosen as you "
                       "put the abilities on the stack, before any of those abilities resolve.",
        },
        {
            "oracle_id": "6107f9aa-3373-4166-b4b8-a26fd6d69c72", "published_at": "2021-02-05", "source": "wotc",
            "comment": "Once a chapter ability has triggered, the ability on the stack won’t be affected if the "
                       "Saga gains or loses counters, or if it leaves the battlefield.",
        },
        {
            "oracle_id": "6107f9aa-3373-4166-b4b8-a26fd6d69c72", "published_at": "2021-02-05", "source": "wotc",
            "comment": "Once the number of lore counters on a Saga is greater than or equal to the greatest "
                       "number among its chapter abilities, the Saga’s controller sacrifices it as soon as its "
                       "chapter ability has left the stack, most likely by resolving or being countered. This "
                       "state-based action doesn’t use the stack.",
        },
        {
            "oracle_id": "6107f9aa-3373-4166-b4b8-a26fd6d69c72", "published_at": "2021-02-05", "source": "wotc",
            "comment": "Playing a card this way follows the normal rules for playing the card. You must pay its "
                       "costs, and you must follow all applicable timing rules. For example, if one of the cards "
                       "is a sorcery card, you can cast it only during your main phase while the stack is empty.",
        },
        {
            "oracle_id": "6107f9aa-3373-4166-b4b8-a26fd6d69c72", "published_at": "2021-02-05", "source": "wotc",
            "comment": "Removing lore counters won’t cause a previous chapter ability to trigger. If lore "
                       "counters are removed from a Saga, the appropriate chapter abilities will trigger again "
                       "when the Saga receives more lore counters.",
        },
        {
            "oracle_id": "6107f9aa-3373-4166-b4b8-a26fd6d69c72", "published_at": "2021-02-05", "source": "wotc",
            "comment": "The cards you exile because of the chapter I ability are exiled face up.",
        },
        {
            "oracle_id": "6107f9aa-3373-4166-b4b8-a26fd6d69c72", "published_at": "2021-02-05", "source": "wotc",
            "comment": "Under normal circumstances, you can play a land from among the exiled cards only if you "
                       "haven’t played a land yet that turn.",
        },
        {
            "oracle_id": "680a8e14-053f-4cde-a060-e1b36873cf14", "published_at": "2025-04-04", "source": "wotc",
            "comment": "The triggered ability created by the chapter III ability may trigger multiple times "
                       "during the turn, even though Rediscover the Way will likely no longer be on the "
                       "battlefield.",
        },
    ],
}


class RecurringCastSagaTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from common import ROOT
        from fixture_db_support import write_fixture_card_subset
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        source = folder / "recurring-cast-sagas.json"
        source.write_text(json.dumps(_RECURRING_CAST_SAGAS), encoding="utf-8")
        support = [
            write_fixture_card_subset(fixtures, folder, filename + "-cards.json", names)
            for filename, names in (
                ("activated-self-transform", {"Mountain", "Lightning Bolt", "Word of Seizing"}),
                ("activation-restriction-material", {"Island", "Plains", "Memnite"}),
            )
        ]
        path = folder / "recurring-cast-sagas.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", source, *support], path)
        native_fixture.finish_bound_native_database(cls, path, deck_name="Recurring chapter triggers")

    def _compile(self, card, registry=None):
        return compile_oracle_card(
            card, capability_registry=registry if registry is not None else self.registry,
            capability_profile="commander_review",
        )

    def test_printed_chapters_bind_distinct_repeated_counter_and_keyword_instructions(self):
        for row in _RECURRING_CAST_SAGAS["cards"]:
            with self.subTest(name=row["name"]):
                card = self.db.by_oracle_id(row["oracle_id"])
                ir = self._compile(card)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                nodes = ir.faces[0].nodes
                self.assertEqual(["saga.chapter.1", "saga.chapter.2", "saga.chapter.3"], [n.event for n in nodes])
                self.assertTrue(all(n.exact and n.lowerable for n in nodes))
                self.assertEqual(3, len({n.node_id for n in nodes}))
                counters = row["name"] == "Showdown of the Skalds"
                effect = (cast_model.same_turn_cast_counter_effect() if counters
                          else cast_model.same_turn_cast_keyword_effect())
                required = (cast_model.SAME_TURN_CAST_COUNTER_REQUIRED if counters
                            else cast_model.SAME_TURN_CAST_KEYWORD_REQUIRED)
                for node in nodes[1 if counters else 2:]:
                    self.assertEqual(card.oracle_text.splitlines()[-1], card.oracle_text[node.span.start:node.span.end])
                    self.assertEqual((effect,), node.effects)
                    self.assertIsNone(node.target_schema)
                    self.assertLessEqual(set(required), set(node.capability_dependencies))
                self.assertNotIn(effect, nodes[0].effects)

    def test_default_deck_preflight_registers_three_trusted_chapters_for_each_saga(self):
        from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight
        from quorune.semantics import SemanticRegistry

        semantics = SemanticRegistry()
        names = [row["name"] for row in _RECURRING_CAST_SAGAS["cards"]]
        deck = DeckDefinition("Recurring chapters", [DeckEntry(name) for name in names], [])
        report = semantic_preflight(self.db, deck, registry=semantics, collect_source_diagnostics=True)
        self.assertCountEqual(names, [row["name"] for row in report["cards"]])
        for row in report["cards"]:
            with self.subTest(name=row["name"]):
                self.assertEqual("fully_playable", row["status"], row["unresolved"])
                self.assertTrue(row["source_hash_match"])
                self.assertTrue(row["card_program_strict_capability_ready"])
                oid = self.db.lookup(row["name"]).oracle_id
                program = semantics.card_program_for_oracle(oid)
                binding = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
                self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
                self.assertEqual("capability_closed", binding["trust_basis"])
                chapters = [p for p in semantics.programs_for_oracle(oid) if p.event.startswith("saga.chapter.")]
                self.assertCountEqual(["saga.chapter.1", "saga.chapter.2", "saga.chapter.3"], [p.event for p in chapters])
                for chapter in chapters:
                    self.assertEqual("trusted", chapter.trust_level)
                    bound = bind_semantic_program_runtime(
                        chapter, capability_registry=self.registry, profile="commander_review",
                    )
                    self.assertTrue(bound["strict"], bound["blockers"])

    def test_withdrawal_disables_only_the_printed_counter_pair_and_binding_rejects_omission(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from test_controller_creature_keyword_absence import register_card
        from tests.common import registry_without_capability

        card = self.db.lookup("Showdown of the Skalds", fuzzy=False)
        capability = cast_model.SAME_TURN_CAST_COUNTER_CAPABILITY
        withheld = registry_without_capability(capability)
        denied = self._compile(card, withheld)
        self.assertEqual([True, False, False], [n.exact for n in denied.faces[0].nodes])
        self.assertEqual([card.oracle_text.splitlines()[-1]], [r.text for r in denied.material_residuals])
        self.assertEqual("exact", self._compile(self.db.lookup("Rediscover the Way"), withheld).status)
        binding, semantics = register_card(self.db, self.registry, card.name)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        chapters = {p.event: p for p in semantics.programs_for_oracle(card.oracle_id)}
        for event in ("saga.chapter.2", "saga.chapter.3"):
            with self.subTest(event=event):
                chapter = chapters[event]
                self.assertIn(capability, chapter.capability_dependencies)
                deps = tuple(d for d in chapter.capability_dependencies if d != capability)
                missing = replace(chapter, capability_dependencies=deps,
                                  capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
                result = bind_semantic_program_runtime(missing, capability_registry=self.registry, profile="commander_review")
                self.assertFalse(result["strict"], result)
                self.assertIn("capability:undeclared_runtime_dependency:" + capability, result["blockers"])

    def test_temporary_rule_dispatch_requires_matching_version_controller_and_mechanic(self):
        from quorune.rules.next_spell_payment import (
            temporary_player_rule_covered_mechanics, temporary_player_rule_node_capabilities,
        )

        effect = cast_model.same_turn_cast_counter_effect()
        marker = cast_model.SAME_TURN_CAST_COUNTER_FIELD
        mechanic = cast_model.SAME_TURN_CAST_COUNTER_MECHANIC
        required = cast_model.SAME_TURN_CAST_COUNTER_REQUIRED
        resolve = temporary_player_rule_node_capabilities
        self.assertEqual(required, resolve(effects=(effect,), target_schema=None, mechanic_ids=(mechanic,)))
        self.assertIn(mechanic, temporary_player_rule_covered_mechanics(set(required)))
        self.assertNotIn(mechanic, temporary_player_rule_covered_mechanics(set(required[1:])))
        self.assertNotIn(mechanic, temporary_player_rule_covered_mechanics(set(cast_model.SAME_TURN_CAST_KEYWORD_REQUIRED)))
        for altered in (
            {**effect, marker: True}, {**effect, marker: 2}, {**effect, "controller": "A"},
            {**effect, "count": 2}, {**effect, SAME_TURN_CAST_KEYWORD_FIELD: 1},
            cast_model.same_turn_cast_keyword_effect(),
        ):
            with self.subTest(effect=altered):
                self.assertFalse(resolve(effects=(altered,), target_schema=None, mechanic_ids=(mechanic,)))
        self.assertFalse(resolve(effects=(effect, effect), target_schema=None, mechanic_ids=(mechanic,)))
        self.assertFalse(resolve(effects=(effect,), target_schema={"count": 1}, mechanic_ids=(mechanic,)))
        self.assertFalse(resolve(effects=(effect,), target_schema=None, mechanic_ids=()))
        card = self.db.lookup("Showdown of the Skalds", fuzzy=False)
        for old, new in (("a spell this turn", "a spell each turn"), ("you control.", "an opponent controls.")):
            self.assertTrue(self._compile(replace(card, oracle_text=card.oracle_text.replace(old, new))).material_residuals)

    def _lands(self, game, seat, name, count):
        for index in range(count):
            self.add(game.engine, name, seat=seat, ref=f"mana-{seat}-{name}-{index}")

    def _reload(self, game):
        restored = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored.state))
        return restored

    def _waiting(self, game):
        return [trigger for trigger in game.state.delayed_triggers
                if trigger.active and cast_model.SAME_TURN_CAST_COUNTER_FIELD in trigger.condition]

    def _order(self, game):
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        refs = [row["id"] for row in ctx["triggers"]]
        self.assertEqual(2, len(set(refs)))
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
            "action_id": "order", "triggers": [refs[0], refs[0]],
        })
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "triggers": refs[::-1]})

    def test_simultaneous_chapters_create_two_targeted_triggers_per_cast_after_sacrifice(self):
        game = self.session(603713)
        source = self.add(game.engine, "Showdown of the Skalds", ref="paired-chapters")
        bear = self.add(game.engine, "Grizzly Bears", ref="receiver")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="opposing-bear")
        bolts = [self.add(game.engine, "Lightning Bolt", zone="hand", ref=f"bolt-{i}") for i in range(2)]
        opponent = self.add(game.engine, "Lightning Bolt", zone="hand", seat="B", ref="foreign-bolt")
        self._lands(game, "A", "Mountain", 2)
        self._lands(game, "B", "Mountain", 1)
        for card in (source, bear, foreign, opponent, *bolts):
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game)
        incarnation = source.logical_object_id
        source.counters["lore"] = 3
        batch = []
        dispatch_saga_chapters(game.engine, source, previous_lore=1, trigger_batch=batch)
        self.assertCountEqual(["saga.chapter.2", "saga.chapter.3"],
                              [game.engine.semantics.get(item.semantic_key).event for item in batch])
        enqueue_trigger_batch(game.engine, batch)
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = game.state.priority_player = None
        game.state.priority_passes = []
        game.engine._grant_priority("A")
        game.engine.pump()
        self.checkpoint(game)
        self._order(game)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertEqual(1, len(self._waiting(game)))
        self.assertIsNone(self.resolve(game))
        game = self._reload(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        waiting = self._waiting(game)
        self.assertEqual(2, len(waiting))
        for trigger in waiting:
            self.assertFalse(trigger.once)
            self.assertEqual(("A", incarnation, game.state.turn_sequence),
                             (trigger.controller, trigger.source_logical_object_id, trigger.expires_turn_sequence))
        self.cast_for(game, "B", opponent, ["D"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, game.state.cards[bear.object_id].counters.get("+1/+1", 0))
        for i, bolt in enumerate(bolts, start=1):
            self.cast_for(game, "A", bolt, ["D"])
            self._order(game)
            for _ in range(2):
                self.target(game, "A", [bear.ref])
            self.assertEqual(3, len(game.state.stack))
            game = self._reload(game)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(2 * i, game.state.cards[bear.object_id].counters["+1/+1"])
            self.assertEqual(0, game.state.cards[foreign.object_id].counters.get("+1/+1", 0))
        self.assertEqual(31, game.state.players["D"].life)
        self._reload(game)

    def _advance_chapter(self, game, source, number):
        for seat in "BCDA":
            self.until(game, lambda g: g.state.active_player == seat and g.state.step == "upkeep")
        self.assertFalse(self._waiting(game))
        self.until(game, lambda g: g.state.cards[source.object_id].counters.get("lore") == number and bool(g.state.stack))
        chapter, = game.state.stack
        self.assertEqual(f"saga.chapter.{number}", game.engine.semantics.get(chapter.semantic_key).event)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, len(self._waiting(game)))

    def _check_expired_on_next_cast(self, game, spell, *recipients):
        trigger, = self._waiting(game)
        deadline = game.state.turn_sequence
        self.assertEqual((deadline, deadline), (trigger.created_turn_sequence, trigger.expires_turn_sequence))
        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "upkeep")
        self.assertGreater(game.state.turn_sequence, deadline)
        before = [game.state.cards[c.object_id].counters.get("+1/+1", 0) for c in recipients]
        life = game.state.players["D"].life
        self.cast_for(game, "A", spell, ["D"])
        self.assertEqual("priority", game.state.pending_decision.kind)
        item, = game.state.stack
        self.assertEqual(("spell", spell.object_id), (item.kind, item.card_object_id))
        self.assertFalse(self._waiting(game))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life - 3, game.state.players["D"].life)
        self.assertEqual(before, [game.state.cards[c.object_id].counters.get("+1/+1", 0) for c in recipients])

    def test_normal_entry_exile_control_change_and_separate_chapter_windows_replay(self):
        from quorune.impulse_access import current_temporary_play_permission

        game = self.session(603714)
        for player in game.state.players.values():
            for card_id in tuple(player.zones["hand"]):
                game.engine.move_card(card_id, "library", log=False)
        source = self.add(game.engine, "Showdown of the Skalds", zone="hand")
        first = self.add(game.engine, "Grizzly Bears", ref="first-recipient")
        second = self.add(game.engine, "Grizzly Bears", ref="second-recipient")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="foreign-recipient")
        steal = self.add(game.engine, "Word of Seizing", zone="hand", seat="B")
        creature = self.add(game.engine, "Memnite", zone="hand")
        last = self.add(game.engine, "Lightning Bolt", zone="hand", ref="last-bolt")
        after_second, after_third = [
            self.add(game.engine, "Lightning Bolt", zone="hand", ref=f"after-chapter-{i}") for i in (2, 3)
        ]
        exiled = [self.add(game.engine, name, zone="library", ref=f"chapter-card-{i}")
                  for i, name in enumerate(("Island", "Island", "Lightning Bolt", "Lightning Bolt"))]
        self._lands(game, "A", "Mountain", 3)
        self._lands(game, "A", "Plains", 2)
        self._lands(game, "B", "Mountain", 5)
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, source, steal, creature, last)
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        self.assertEqual(1, game.state.cards[source.object_id].counters["lore"])
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        game = self._reload(game)
        self.assertFalse(self._waiting(game))
        for item in exiled:
            card = game.state.cards[item.object_id]
            self.assertEqual("exile", card.zone)
            self.assertIn(card.ref, json.dumps(game.packet("pilot:B", full=True)))
            permission = current_temporary_play_permission(game.state, "A", card)
            self.assertEqual("until_end_of_next_turn", permission["duration"])
            self.assertTrue(permission["allow_land"] and permission["allow_spell"])
            self.assertFalse(permission["without_mana_cost"])
            self.assertIsNone(current_temporary_play_permission(game.state, "B", card))
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "play-land:" + exiled[0].ref})
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:A", {"action_id": "play-land:" + exiled[1].ref},
        )
        self._advance_chapter(game, source, 2)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.cast_for(game, "A", creature)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        game = self._reload(game)
        offer, = [row for row in game.packet("pilot:A", full=True)["decision"]["legal_actions"]
                  if row["id"] == "choose"]
        self.assertCountEqual([first.ref, second.ref], offer["target_schema"]["legal_refs"])
        self.assertNotIn(steal.ref, json.dumps(game.packet("pilot:A", full=True)))
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
            "action_id": "choose", "targets": [foreign.ref],
        })
        self.target(game, "A", [first.ref])
        self.cast_for(game, "B", steal, [first.ref])
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[first.object_id].controller)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[creature.object_id].zone)
        self.assertEqual(0, game.state.cards[first.object_id].counters.get("+1/+1", 0))
        self.cast_for(game, "A", game.state.cards[exiled[2].object_id], ["D"])
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
            "action_id": "choose", "targets": [first.ref],
        })
        self.target(game, "A", [second.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[second.object_id].counters["+1/+1"])
        self._check_expired_on_next_cast(game, after_second, first, second, creature)
        self._advance_chapter(game, source, 3)
        game = self._reload(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        for unused in (exiled[1], exiled[3]):
            card = game.state.cards[unused.object_id]
            self.assertEqual("exile", card.zone)
            self.assertIsNone(current_temporary_play_permission(game.state, "A", card))
        self.cast_for(game, "A", last, ["D"])
        self.target(game, "A", [first.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[first.object_id].counters["+1/+1"])
        self._check_expired_on_next_cast(game, after_third, first, second, creature)
        self._reload(game)
