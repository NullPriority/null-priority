"""Both cast colors use the retained legendary creature cohort."""

import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture, SelectedCatalogFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.captured_counter_keyword_grant import (
    CAPTURED_COUNTER_FLYING_VERSION, CAPTURED_LEGENDARY_COUNTER_KEYWORD_CAPABILITY,
    CAPTURED_LEGENDARY_COUNTER_KEYWORD_VERSION, captured_counter_keyword_instruction,
    decode_captured_counter_keyword_instruction,
)
from scripts.build_test_database import build_fixture_database
from fixture_db_support import attach_fixture_db_deck, write_fixture_card_subset


CARD = 'Ardbert, Warrior of Darkness'
PROFILE = 'commander_review'


CORNUCOPIA = "Ancient Cornucopia"
CRYSTAL = "Crystal, Inhuman Princess"


def _cast_damage_fixture(folder):
    import json
    import os
    from scripts.build_test_database import export_fixture
    from scripts.compact_ci_dependencies import read_card_fixture

    path = folder / "cast-spell-color-damage.json"
    names = [CRYSTAL, "Turn Against", "Giant Spider"]
    if "QUORUNE_PINNED_CARD_DB" in os.environ:
        export_fixture(Path(os.environ["QUORUNE_PINNED_CARD_DB"]), path, [], names)
        return path
    rows, rulings = [], []
    for name, base in zip(names, ("pinned-ci-backfill-part-01", "recipient-control", "attacking-player-quantity"),
                          strict=True):
        data = read_card_fixture(ROOT / "tests/fixtures" / (base + "-cards.json"))
        card, = (row for row in data["cards"] if row["name"] == name)
        rows.append(card)
        rulings.extend(row for row in data.get("rulings", ()) if row["oracle_id"] == card["oracle_id"])
    path.write_text(json.dumps({
        "schema_version": 1, "fixture_kind": "public_exact-list_card_data",
        "source": "Original cast-color damage interactions", "cards": rows, "rulings": rulings,
    }), encoding="utf-8")
    return path


def _fixture_cards(folder, basename, *names):
    return write_fixture_card_subset(ROOT / "tests/fixtures", folder, basename + "-cards.json", names)


def _apply_life(test, game, *, accept=True, seat="A"):
    decision = test.resolve(game)
    test.assertEqual(("semantic.choice", [seat]), (decision.kind, decision.actors))
    scenario.accepted_action(test, game.act, "pilot:" + seat,
                             {"action_id": "choose", "choice": "apply" if accept else "decline"})


def _cast_hybrid_pair(test, game, spell, color):
    # The untapped mana source can make several hybrid payments legal.
    test.priority(game, "A")
    offer = test.action(game, "A", spell)
    price, = [row for row in offer["cost_options"] if row["requirements"].get(color) == 2]
    scenario.accepted_action(test, game.act, "pilot:A", {
        "action_id": offer["id"], "cost_option": price["id"], "pay": "auto",
    })
    test.assertEqual(0, game.state.players["A"].mana_pool.get(color, 0))


def _activation(game, card):
    actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
    row, = [entry for entry in actions if entry["id"].startswith(f"activate:{card.ref}:")]
    return row


def _uses(game):
    from quorune.rules.trigger_limits import OPTIONAL_RESULT_USED_HISTORY

    return [row for row in game.state.turn_history.events if row.kind == OPTIONAL_RESULT_USED_HISTORY]


class LegendaryCastCounterCohortTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        path = folder / "legendary-cast-counter-cohort.sqlite3"
        sources = [ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "ardbert-cards.json", "counter-prohibition-cards.json",
            "state-qualified-zone-cards.json", "all-player-turn-rule-cards.json",
        )]
        build_fixture_database([*sources,
            _fixture_cards(folder, "pinned-ci-backfill-part-01", CORNUCOPIA),
            _fixture_cards(folder, "actual-life-transfer", "Boon Reflection", "Ajani's Pridemate"),
            _fixture_cards(folder, "owned-graveyard-reanimation-life", "Cleric Class"),
        ], path)
        native_fixture.finish_bound_native_database(cls, path, deck_name="Legendary cast counter cohort")

    def test_colorlife_mana_colors(self):
        for color in "WUBRG":
            with self.subTest(color=color):
                game = self.session(119300 + ord(color))
                source = self.add(game.engine, CORNUCOPIA)
                guildmage = self.add(game.engine, "Orzhov Guildmage", zone="hand")
                scenario.prepare_checkpoint(self, game, source, guildmage, mana={})
                row = _activation(game, source)
                self.assertTrue(row["mana_ability"])
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": row["id"], "mana_choice": color})
                self.assertEqual({color: 1}, {k: n for k, n in game.state.players["A"].mana_pool.items() if n})
                self.assertTrue(game.state.cards[source.object_id].tapped)
                self.assertFalse(game.state.stack or _uses(game))
                self.replay(game, load=True)

    def test_colorlife_mana_legality(self):
        game = self.session(119401)
        source = self.add(game.engine, CORNUCOPIA)
        spell = self.add(game.engine, "Orzhov Guildmage", zone="hand")
        scenario.prepare_checkpoint(self, game, source, spell, mana={"W": 1})
        command = {"action_id": _activation(game, source)["id"], "mana_choice": "B"}
        before = authoritative_state_hash(game.state)
        for seat, color in (("B", "B"), ("A", "C"), ("A", "X")):
            scenario.rejected_action(self, game.act, "pilot:" + seat, {**command, "mana_choice": color})
            self.assertEqual(before, authoritative_state_hash(game.state))
        scenario.accepted_action(self, game.act, "pilot:A", command)
        before = authoritative_state_hash(game.state)
        scenario.rejected_action(self, game.act, "pilot:A", command)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast_for(game, "A", spell)
        _apply_life(self, game)
        self.assertEqual(42, game.state.players["A"].life)
        self.replay(game)

    def test_colorlife_life_results_and_observers(self):
        game = self.session(119402)
        source = self.add(game.engine, CORNUCOPIA)
        pride = self.add(game.engine, "Ajani's Pridemate")
        boon = self.add(game.engine, "Boon Reflection")
        spell = self.add(game.engine, "Orzhov Guildmage", zone="hand")
        scenario.prepare_checkpoint(self, game, source, pride, boon, spell, mana={"W": 2})
        _cast_hybrid_pair(self, game, spell, "W")
        _apply_life(self, game)
        self.assertEqual([44, 40, 40, 40], [game.state.players[p].life for p in "ABCD"])
        self.assertEqual(1, self.trigger_count(game, pride))
        self.assertEqual(["A"], [e.target for e in game.state.turn_history.events if e.kind == "first_life_gain"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[pride.object_id].counters["+1/+1"])
        self.replay(game)

    def test_colorlife_replacement_order(self):
        for label, gain in (("add to life gained", 6), ("multiply life gained", 5)):
            with self.subTest(first=label):
                game = self.session(119403 + gain)
                source = self.add(game.engine, CORNUCOPIA)
                boon = self.add(game.engine, "Boon Reflection")
                cleric = self.add(game.engine, "Cleric Class")
                spell = self.add(game.engine, "Orzhov Guildmage", zone="hand")
                scenario.prepare_checkpoint(self, game, source, boon, cleric, spell, mana={"B": 2})
                _cast_hybrid_pair(self, game, spell, "B")
                _apply_life(self, game)
                decision = game.state.pending_decision
                self.assertEqual(("replacement.order", ["A"]), (decision.kind, decision.actors))
                self.assertEqual(40, game.state.players["A"].life)
                game = self.replay(game, load=True)
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                first, = [row for row in options if label in row["label"]]
                command = {"action_id": "choose", "replacement": first["id"]}
                before = authoritative_state_hash(game.state)
                scenario.rejected_action(self, game.act, "pilot:B", command)
                self.assertEqual(before, authoritative_state_hash(game.state))
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual(40 + gain, game.state.players["A"].life)
                self.assertEqual(1, len(_uses(game)))
                self.replay(game)

    def test_two_exact_cast_and_keyword_pairs_require_the_new_typed_authority(self):
        card = self.db.lookup(CARD, fuzzy=False)
        settings = {'capability_registry': self.registry, 'capability_profile': PROFILE}
        ir = compile_oracle_card(card, **settings)
        self.assertEqual('exact', ir.status, ir.material_residuals)
        nodes = ir.faces[0].nodes
        self.assertEqual(2, len(nodes))
        for line, node in zip(card.oracle_text.splitlines(), nodes, strict=True):
            self.assertEqual(line, card.oracle_text[node.span.start:node.span.end])
            self.assertIn(CAPTURED_LEGENDARY_COUNTER_KEYWORD_CAPABILITY, node.capability_dependencies)
            self.assertEqual(('spell.cast', 'battlefield'), (node.event, node.active_zone))
            self.assertIsNone(node.target_schema)
            self.assertEqual(CAPTURED_LEGENDARY_COUNTER_KEYWORD_VERSION, node.effects[0]['schema_version'])
        self.assertEqual([('W', 'Vigilance'), ('B', 'Menace')],
                         [(node.effects[0]['cast_color'], node.effects[0]['keyword']) for node in nodes])
        game = self.session(60320301)
        source = self.add(game.engine, CARD)
        self.assert_closed(game, source)
        for program in game.engine.semantics.programs_for_oracle(card.oracle_id):
            deps = [value for value in program.capability_dependencies
                    if value != CAPTURED_LEGENDARY_COUNTER_KEYWORD_CAPABILITY]
            omitted = replace(program, capability_dependencies=deps,
                              capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
            report = bind_semantic_program_runtime(omitted, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(report['strict'])
            self.assertIn('capability:undeclared_runtime_dependency:' + CAPTURED_LEGENDARY_COUNTER_KEYWORD_CAPABILITY,
                          report['blockers'])
            changed = replace(program, effects=[{**program.effects[0], 'keyword': 'Flying'}])
            self.assertFalse(bind_semantic_program_runtime(
                changed, capability_registry=self.registry, profile=PROFILE)['strict'])
        for version in (1, CAPTURED_COUNTER_FLYING_VERSION):
            original = captured_counter_keyword_instruction(version=version)
            self.assertEqual({'op', 'schema_version', 'player', 'query'}, set(original))
            self.assertEqual((), decode_captured_counter_keyword_instruction(original).supertypes_all)
        with patch('quorune.compiler.captured_counter_keyword_mode.captured_legendary_cast_counter_result',
                   return_value=None):
            self.assertNotEqual('exact', compile_oracle_card(card, **settings).status)

    def test_hybrid_cast_creates_both_triggers_even_when_the_spell_or_counters_are_stopped(self):
        for prevented in (False, True):
            with self.subTest(prevented=prevented):
                game = self.session(60320310 + prevented)
                ardbert = self.add(game.engine, CARD)
                ally = self.add(game.engine, 'Isamaru, Hound of Konda', ref='own-legend')
                other = self.add(game.engine, 'Isamaru, Hound of Konda', seat='C', ref='foreign-legend')
                ordinary = self.add(game.engine, 'Grizzly Bears', ref='own-nonlegend')
                guildmage = self.add(game.engine, 'Orzhov Guildmage', zone='hand')
                counter = self.add(game.engine, 'Counterspell', seat='B', zone='hand')
                if prevented:
                    solemnity = self.add(game.engine, 'Solemnity', seat='D')
                    self.assert_closed(game, solemnity)
                for card in (ardbert, guildmage, counter):
                    self.assert_closed(game, card)
                game.state.config.semantic_policy = 'trusted_only'
                game.state.players['B'].mana_pool['U'] = 2
                scenario.prepare_checkpoint(self, game, mana={'W': 2})
                self.cast_for(game, 'A', guildmage)
                decision = game.state.pending_decision
                self.assertEqual(('trigger.order', ['A']), (decision.kind, decision.actors))
                native_spell, = [item for item in game.state.stack if item.kind == 'spell']
                game = self.replay(game, load=True)
                context = game.packet('pilot:A', full=True)['decision']['ctx']
                command = {'action_id': 'order', 'triggers': [row['id'] for row in context['triggers']]}
                self.assertEqual(2, len(command['triggers']))
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act('pilot:B', command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = scenario.accepted_action(self, game.act, 'pilot:A', command)
                observers = [item for item in game.state.stack if item.source_object_id == ardbert.object_id]
                self.assertEqual(2, len(observers))
                self.assertEqual({'W', 'B'}, set(observers[0].context['colors']))
                self.assertEqual({'Vigilance', 'Menace'}, {
                    game.engine.semantics.get(item.semantic_key).effects[0]['keyword'] for item in observers
                })
                self.cast_for(game, 'B', counter, [native_spell.ref])
                self.resolve_top(game)
                self.assertEqual('graveyard', game.state.cards[guildmage.object_id].zone)
                self.assertEqual(2, len(game.state.stack))
                self.resolve_top(game)
                self.resolve_top(game)
                for creature in (ardbert, ally, ordinary, other):
                    member = creature.object_id in {ardbert.object_id, ally.object_id}
                    live = game.state.cards[creature.object_id]
                    self.assertEqual(2 if member and not prevented else 0, live.counters.get('+1/+1', 0))
                    granted = {'vigilance', 'menace'} & set(game.engine._combat_keywords(live))
                    self.assertEqual({'vigilance', 'menace'} if member else set(), granted)
                turn = game.state.turn_sequence
                self.until(game, lambda current: current.state.turn_sequence > turn)
                for creature in (ardbert, ally):
                    self.assertFalse({'vigilance', 'menace'} & set(game.engine._combat_keywords(
                        game.state.cards[creature.object_id])))
                self.replay(game)


class OriginalCastColorCounterTests(SelectedCatalogFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import json

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        original = ROOT / "tests/fixtures/bound-effect-program-cards.json"
        records = {
            "schema_version": 1,
            "fixture_kind": "public_exact-list_card_data",
            "source": "Original stack color and counter interactions",
            "rulings": [],
        }
        specs = [
            ("Loomsmith", "Artifact Creature — Golem", "{5}", 5, [], "2", "5",
             "Whenever you cast a spell, put a +1/+1 counter on Loomsmith for each of that spell's colors."),
            ("Fading Lantern", "Artifact", "{2}", 2, [], None, None, ""),
            ("Dawn and Dusk", "Instant", "{W}{B}", 2, ["W", "B"], None, None, "Draw a card."),
            ("Cerulean Wash", "Instant", "{U}", 1, ["U"], None, None,
             "Target spell or permanent becomes blue until end of turn."),
            ("Extinguish the Beacon", "Instant", "{U}", 1, ["U"], None, None, "Counter target spell."),
        ]
        for count in range(1, 6):
            colors = list("WUBRG"[:count])
            specs.append((f"Prism {count}", "Instant", "".join("{" + c + "}" for c in colors), count,
                          colors, None, None, "Draw a card."))
        specs.extend([
            ("Fade to Gray", "Instant", "{U}", 1, ["U"], None, None,
             "Target spell or permanent becomes colorless."),
            ("Repeated Light", "Instant", "{W}{W}", 2, ["W"], None, None, "Draw a card."),
            ("Borrowed Hour", "Sorcery", "{U}", 1, ["U"], None, None, "Take an extra turn after this one."),
        ])
        records["cards"] = [
            {"oracle_id": f"00000000-0000-4000-8000-{123800 + index:012d}", "name": name,
             "mana_cost": mana, "cmc": value, "type_line": type_line, "oracle_text": oracle_text,
             "colors": colors, "color_identity": colors, "power": power, "toughness": toughness,
             "layout": "normal", "keywords": [], "legalities": {"commander": "legal"}}
            for index, (name, type_line, mana, value, colors, power, toughness, oracle_text) in enumerate(specs)
        ]
        fixture = folder / "original-cast-color.json"
        fixture.write_text(json.dumps(records), encoding="utf-8")
        path = folder / "original-cast-color.sqlite3"
        build_fixture_database([
            original, fixture, _cast_damage_fixture(folder), ROOT / "tests/fixtures/ardbert-cards.json",
            _fixture_cards(folder, "pinned-ci-backfill-part-01", CORNUCOPIA),
            _fixture_cards(folder, "darksteel-reactor", "Stifle"),
            _fixture_cards(folder, "fathom-feeder", "Fathom Feeder"),
            _fixture_cards(folder, "attached-controller-intimidate", "Vedalken Orrery"),
            _fixture_cards(folder, "attached-cast-restriction", "Steal Artifact"),
            _fixture_cards(folder, "distinct-turn-trigger-mode", "Strionic Resonator"),
            _fixture_cards(folder, "opponent-life-gain-to-loss", "Tainted Remedy", "Skullcrack"),
            _fixture_cards(folder, "linked-instant-copy", "Isochron Scepter"),
            _fixture_cards(folder, "next-player-untap-restrictions", "Twincast"),
            _fixture_cards(folder, "qualified-return-cost", "Ghostly Flicker"),
        ], path)
        attach_fixture_db_deck(cls, path, 'Original spell colors')

    def _original_changes_color(self, *, countered):
        game = self.session(123800 + countered)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Loomsmith")
        original = self.add(game.engine, "Dawn and Dusk", zone="hand")
        wash = self.add(game.engine, "Cerulean Wash", seat="B", zone="hand")
        counter = self.add(game.engine, "Extinguish the Beacon", seat="C", zone="hand")
        for card in (source, original, wash, counter):
            self.assert_closed(game, card)
        game.state.players["B"].mana_pool["U"] = 1
        game.state.players["C"].mana_pool["U"] = 1
        scenario.prepare_checkpoint(self, game, mana={"W": 1, "B": 1})
        self.cast_for(game, "A", original)
        original_item, = [item for item in game.state.stack if item.kind == "spell"]
        observer, = [item for item in game.state.stack if item.source_object_id == source.object_id]
        self.assertEqual({"W", "B"}, set(observer.context["colors"]))
        self.cast_for(game, "B", wash, [original_item.ref])
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual(["U"], game.engine._effective_card_data(game.state.cards[original.object_id])["colors"])
        if countered:
            self.cast_for(game, "C", counter, [original_item.ref])
            self.resolve_top(game)
            self.assertEqual("graveyard", game.state.cards[original.object_id].zone)
            observer, = [item for item in game.state.stack if item.source_object_id == source.object_id]
            self.assertEqual(["U"], observer.context["last_known_cast_spell_colors"])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(1, game.state.cards[source.object_id].counters.get("+1/+1", 0))
        self.replay(game, load=True)

    def test_live_and_departed_spell_use_its_actual_current_colors(self):
        for countered in (False, True):
            with self.subTest(countered=countered):
                self._original_changes_color(countered=countered)

    def test_colorless_cast_triggers_but_colored_payment_places_no_counters(self):
        game = self.session(123802)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Loomsmith")
        colorless = self.add(game.engine, "Fading Lantern", zone="hand")
        scenario.prepare_checkpoint(self, game, source, colorless, mana={"W": 1, "B": 1})
        self.cast_for(game, "A", colorless)
        self.assertEqual(1, self.trigger_count(game, source))
        self.resolve_top(game)
        self.assertEqual(0, game.state.cards[source.object_id].counters.get("+1/+1", 0))
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[colorless.object_id].zone)
        self.replay(game, load=True)

    def test_mutation_using_cast_time_colors_breaks_departure_behavior(self):
        from quorune.rules import cast_spell_color_counters as owner

        self._original_changes_color(countered=True)
        game = self.session(123804)
        source = self.add(game.engine, "Loomsmith")
        self.assert_closed(game, source)
        original, = game.engine.semantics.programs_for_oracle(source.oracle_id)
        retained = tuple(cap for cap in original.capability_dependencies if cap != owner.CAPABILITY)
        omitted = replace(original, capability_dependencies=retained,
            capability_closure=self.registry.closure(retained, profile="commander_review").to_dict())
        self.assertFalse(bind_semantic_program_runtime(
            omitted, capability_registry=self.registry, profile="commander_review")["strict"])

        def incorrect(host, frames, departing):
            correct = owner_departures(host, frames, departing)
            return {ref: ["W", "B"] for ref in correct}

        owner_departures = owner.departure_color_updates
        with patch.object(owner, "departure_color_updates", side_effect=incorrect):
            with self.assertRaises(AssertionError):
                self._original_changes_color(countered=True)

    def _color_game(self, seed, *names, guests=(), mana=None, observer=CORNUCOPIA):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, observer)
        spells = [self.add(game.engine, name, ref=f"prism-{i}", zone="hand") for i, name in enumerate(names)]
        others = [self.add(game.engine, name, seat=seat, zone=zone, ref=f"guest-{i}")
                  for i, (name, seat, zone) in enumerate(guests)]
        for seat in "BCD":
            game.state.players[seat].mana_pool.update({c: 4 for c in "WUBRG"})
        scenario.prepare_checkpoint(self, game, source, *spells, *others,
                                    mana=mana if mana is not None else {c: 4 for c in "WUBRG"})
        return game, source, *spells, *others

    def test_colorlife_source_and_dependencies(self):
        from dataclasses import fields
        from types import SimpleNamespace
        from quorune.rules import cast_spell_color_counters as owner

        card = self.db.lookup(CORNUCOPIA, fuzzy=False)
        self.assertEqual("f0950c95-a297-489d-b166-74bba6af5376", card.oracle_id)
        self.assertEqual(3, len(self.db.rulings(card)))
        self.assert_requires_capability(card.oracle_id, owner.LIFE_CAPABILITY)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        trigger, mana = ir.faces[0].nodes
        self.assertEqual(("front:n1", "front:n2"), (trigger.node_id, mana.node_id))
        self.assertEqual(("spell.cast", "mana_ability"), (trigger.event, mana.kind))
        self.assertEqual(card.oracle_text.splitlines(), [card.oracle_text[n.span.start:n.span.end] for n in (trigger, mana)])
        self.assertEqual(owner.life_limit(), trigger.trigger_limit)
        self.assertTrue(set(owner.LIFE_DEPENDENCIES) <= set(trigger.capability_dependencies))
        blocked = compile_oracle_card(card, capability_registry=None, capability_profile=PROFILE)
        self.assertIn("capability:" + owner.LIFE_CAPABILITY,
                      {b for r in blocked.faces[0].residuals for b in r.blockers})
        game, source = self._color_game(119500)
        program, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id) if p.event == "spell.cast"]
        provisional = replace(program, trust_level="provisional", requires_arbiter=True)
        self.assertTrue(owner.is_cast_color_life_program(provisional))
        with self.assertRaises(ValueError):
            owner.runtime_dependencies(provisional)
        with self.assertRaises(ValueError):
            replace(program, trust_level="trusted", requires_arbiter=True)
        for dep in trigger.capability_dependencies:
            with self.subTest(withdrawn=dep):
                deps = [c for c in program.capability_dependencies if c != dep]
                missing = SimpleNamespace(**{f.name: getattr(program, f.name) for f in fields(program)})
                missing.capability_dependencies = deps
                missing.capability_closure = self.registry.closure(deps, profile=PROFILE).to_dict()
                self.assertFalse(bind_semantic_program_runtime(
                    missing, capability_registry=self.registry, profile=PROFILE)["strict"])

    def test_colorlife_unsupported_neighbors(self):
        from quorune.rules import cast_spell_color_counters as owner
        from test_qualified_zone_event_queries import query_record

        line = self.db.lookup(CORNUCOPIA).oracle_text.splitlines()[0]
        for before, after in (("one or more", "two or more"), ("you cast", "an opponent casts"),
                              ("you may gain", "you gain"), ("Do this", "This ability triggers"),
                              ("1 life", "2 life"), (" Do this only once each turn.", "")):
            with self.subTest(neighbor=after):
                record = replace(query_record(line.replace(before, after)), type_line="Artifact")
                ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertFalse(any(owner.LIFE_CAPABILITY in node.capability_dependencies for node in ir.faces[0].nodes))
        game, source = self._color_game(119501)
        program, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id) if p.event == "spell.cast"]
        for mutation in ({"trigger_limit": None}, {"event_condition": owner.condition()},
                         {"effects": [{**owner.life_effect(), owner.LIFE_FIELD: True}]},
                         {"effects": [{**owner.life_effect(), "player": "$target.0"}]}):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                owner.runtime_dependencies(replace(program, **mutation))

    def test_colorlife_cast_filter(self):
        game, source, lantern, spell, enemy = self._color_game(
            119502, "Fading Lantern", "Prism 1", guests=[("Prism 2", "B", "hand")])
        self.cast_for(game, "A", lantern)
        self.assertFalse(self.trigger_count(game, source))
        self.cast_for(game, "B", enemy)
        self.assertFalse(self.trigger_count(game, source))
        self.cast_for(game, "A", spell)
        self.assertEqual(1, self.trigger_count(game, source))
        _apply_life(self, game)
        self.assertEqual([41, 40], [game.state.players[p].life for p in "AB"])
        self.replay(game)

    def test_colorlife_hybrid_and_colorless(self):
        for name, mana, amount in (("Orzhov Guildmage", {"W": 2}, 2), ("Repeated Light", {"W": 2}, 1),
                                   ("Fading Lantern", {"U": 1, "B": 1}, 0), ("Fathom Feeder", {"U": 1, "B": 1}, 0)):
            with self.subTest(name=name):
                game, source, spell = self._color_game(119503 + amount, name, mana=mana)
                if name == "Orzhov Guildmage":
                    _cast_hybrid_pair(self, game, spell, "W")
                else:
                    self.cast_for(game, "A", spell)
                self.assertEqual(int(amount > 0), self.trigger_count(game, source))
                if amount:
                    _apply_life(self, game)
                self.assertEqual(40 + amount, game.state.players["A"].life)
                self.replay(game)

    def test_colorlife_one_through_five(self):
        for count in range(1, 6):
            with self.subTest(count=count):
                game, source, spell = self._color_game(119510 + count, f"Prism {count}")
                self.cast_for(game, "A", spell)
                original, trigger = game.state.stack
                self.assertEqual((spell.object_id, source.object_id), (original.card_object_id, trigger.source_object_id))
                self.assertEqual(set("WUBRG"[:count]), set(trigger.context["colors"]))
                _apply_life(self, game)
                self.assertEqual((40 + count, "stack"), (game.state.players["A"].life, game.state.cards[spell.object_id].zone))
                self.assertIsNone(self.resolve(game))
                self.replay(game)

    def test_colorlife_live_and_last_known(self):
        for countered in (False, True):
            with self.subTest(countered=countered):
                game, source, spell, wash, counter = self._color_game(
                    119520 + countered, "Dawn and Dusk", guests=[("Cerulean Wash", "B", "hand"),
                                                                 ("Extinguish the Beacon", "C", "hand")])
                self.cast_for(game, "A", spell)
                original, observer = game.state.stack
                self.cast_for(game, "B", wash, [original.ref])
                self.resolve_top(game)
                self.assertEqual(["U"], game.engine._effective_card_data(game.state.cards[spell.object_id])["colors"])
                if countered:
                    self.cast_for(game, "C", counter, [original.ref])
                    self.resolve_top(game)
                    self.assertEqual(["U"], game.state.stack[-1].context["last_known_cast_spell_colors"])
                game = self.replay(game, load=True)
                _apply_life(self, game)
                self.assertEqual(41, game.state.players["A"].life)
                self.assertEqual(source.logical_object_id, _uses(game)[0].object_incarnation)
                self.replay(game)

        game, source, spell, fade = self._color_game(
            119525, "Dawn and Dusk", guests=[("Fade to Gray", "B", "hand")])
        self.cast_for(game, "A", spell)
        original, observer = game.state.stack
        self.cast_for(game, "B", fade, [original.ref])
        self.resolve_top(game)
        self.assertFalse(game.engine._effective_card_data(game.state.cards[spell.object_id])["colors"])
        self.assertIsNone(self.resolve(game))
        self.assertFalse(_uses(game))
        self.assertEqual(40, game.state.players["A"].life)
        self.replay(game)

    def test_colorlife_changed_or_countered(self):
        from copy import deepcopy
        from quorune.rules import cast_spell_color_counters as owner

        game, source, spell, counter = self._color_game(
            119522, "Prism 3", guests=[("Extinguish the Beacon", "B", "hand")])
        self.cast_for(game, "A", spell)
        original, observer = game.state.stack
        for field, fake in (("stack", "another-spell"), ("logical_object_id", source.logical_object_id),
                            ("card", source.ref), ("colors", []), (owner.LAST_COLORS, ["W"])):
            frame = deepcopy(observer)
            frame.context.update({field: fake, "currently_resolving": True})
            with self.assertRaises(ValueError):
                owner.bind_cast_spell_color_life(game.engine, frame, owner.life_effect())
        self.cast_for(game, "B", counter, [original.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        for fake in (None, "W", ["Z"], ["W", "W"]):
            frame = deepcopy(game.state.stack[-1])
            frame.context.update({owner.LAST_COLORS: fake, "currently_resolving": True})
            with self.assertRaises(ValueError):
                owner.bind_cast_spell_color_life(game.engine, frame, owner.life_effect())
        _apply_life(self, game)
        self.assertEqual(43, game.state.players["A"].life)
        self.replay(game)

    def test_colorlife_decline_then_accept(self):
        game, source, first, second, third = self._color_game(119523, "Prism 1", "Prism 2", "Prism 3")
        self.cast_for(game, "A", first)
        _apply_life(self, game, accept=False)
        self.assertFalse(_uses(game))
        self.assertEqual(40, game.state.players["A"].life)
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", second)
        _apply_life(self, game)
        self.assertEqual(42, game.state.players["A"].life)
        self.assertEqual([source.logical_object_id], [e.object_incarnation for e in _uses(game)])
        self.cast_for(game, "A", third)
        self.assertFalse(self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.replay(game)

    def test_colorlife_countered_trigger(self):
        game, source, first, second, stifle = self._color_game(
            119524, "Prism 3", "Prism 2", guests=[("Stifle", "B", "hand")])
        self.cast_for(game, "A", first)
        self.cast_for(game, "B", stifle, [game.state.stack[-1].ref])
        self.assertIsNone(self.resolve(game))
        self.assertFalse(_uses(game))
        self.cast_for(game, "A", second)
        self.assertEqual(1, self.trigger_count(game, source))
        _apply_life(self, game)
        self.assertEqual(42, game.state.players["A"].life)
        self.replay(game)

    def test_colorlife_replaced_gain(self):
        for name, life, uses in (("Tainted Remedy", 38, 1), ("Skullcrack", 40, 0)):
            with self.subTest(effect=name):
                game, source, first, second, denial = self._color_game(
                    119530 + uses, "Prism 2", "Prism 1", guests=[(name, "B", "battlefield" if uses else "hand")])
                self.cast_for(game, "A", first)
                self.assertEqual(1, self.trigger_count(game, source))
                if uses:
                    _apply_life(self, game)
                else:
                    self.cast_for(game, "B", denial, ["D"])
                    self.resolve_top(game)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(life, game.state.players["A"].life)
                self.assertEqual(uses, len(_uses(game)))
                self.assertFalse(any(e.kind == "first_life_gain" for e in game.state.turn_history.events))
                self.cast_for(game, "A", second)
                self.assertEqual(1 - uses, self.trigger_count(game, source))
                self.replay(game)

    def test_colorlife_nested_cast_and_pending_choices(self):
        game, source, first, second, third = self._color_game(119532, "Prism 2", "Prism 3", "Prism 1")
        self.cast_for(game, "A", first)
        self.cast_for(game, "A", second)
        self.assertEqual(2, self.trigger_count(game, source))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        _apply_life(self, game)
        self.assertEqual(43, game.state.players["A"].life)
        self.assertEqual(1, self.trigger_count(game, source))
        self.cast_for(game, "A", third)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, len(_uses(game)))
        self.replay(game)

    def test_colorlife_independent_sources(self):
        game, source, first, second, twin, flicker = self._color_game(
            119533, "Prism 1", "Prism 2", guests=[(CORNUCOPIA, "A", "battlefield"),
                                                 ("Ghostly Flicker", "A", "hand")])
        identities = {source.logical_object_id, twin.logical_object_id}
        self.cast_for(game, "A", first)
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "triggers": [r["id"] for r in rows]})
        _apply_life(self, game)
        _apply_life(self, game)
        self.assertEqual(identities, {e.object_incarnation for e in _uses(game)})
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", flicker, [source.ref, twin.ref])
        self.assertIsNone(self.resolve(game))
        self.assertTrue(identities.isdisjoint({game.state.cards[c.object_id].logical_object_id for c in (source, twin)}))
        self.cast_for(game, "A", second)
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        self.replay(game, load=True)

        game, source, first, removal = self._color_game(
            119534, "Prism 2", guests=[("Disenchant", "C", "hand")])
        incarnation = source.logical_object_id
        self.cast_for(game, "A", first)
        self.cast_for(game, "C", removal, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        _apply_life(self, game)
        self.assertEqual(incarnation, _uses(game)[0].object_incarnation)
        self.assertEqual(42, game.state.players["A"].life)
        self.replay(game)

        game, source, first, orrery, steal, second = self._color_game(
            119535, "Prism 1", guests=[("Vedalken Orrery", "B", "battlefield"),
                                       ("Steal Artifact", "B", "hand"), ("Prism 2", "B", "hand")])
        self.cast_for(game, "A", first)
        self.cast_for(game, "B", steal, [source.ref])
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[source.object_id].controller)
        _apply_life(self, game)
        self.cast_for(game, "B", second)
        _apply_life(self, game, seat="B")
        self.assertEqual([41, 42], [game.state.players[p].life for p in "AB"])
        self.assertEqual(["A", "B"], [e.actor for e in _uses(game)])
        self.replay(game)

    def test_colorlife_copies_and_turn_reset(self):
        game, source, extra, next_spell, resonator = self._color_game(
            119536, "Borrowed Hour", "Prism 1", guests=[("Strionic Resonator", "A", "battlefield")],
            mana={"U": 1, "C": 2})
        self.cast_for(game, "A", extra, reserve={"C": 2})
        self.priority(game, "A")
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": _activation(game, resonator)["id"], "targets": [game.state.stack[-1].ref], "pay": "auto",
        })
        self.resolve_top(game)
        # Ability copies keep their kind. The stack reference identifies the original.
        original, copied = game.state.stack[-2:]
        self.assertEqual(("triggered_ability", "triggered_ability"), (original.kind, copied.kind))
        self.assertNotEqual(original.ref, copied.ref)
        self.assertEqual(original.ref, copied.context["copied_from_stack"])
        self.assertEqual((source.object_id, original.semantic_key), (copied.source_object_id, copied.semantic_key))
        _apply_life(self, game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(41, game.state.players["A"].life)
        self.assertEqual(1, len(_uses(game)))
        turn = game.state.turn_sequence
        self.until(game, lambda g: g.state.turn_sequence > turn or (
            g.state.pending_decision is not None and g.state.pending_decision.kind == "cleanup.discard"))
        if game.state.turn_sequence == turn:
            self.assertEqual(["A"], game.state.pending_decision.actors)
            game = self.replay(game, load=True)
            context = game.packet("pilot:A", full=True)["decision"]["ctx"]
            eligible = [row["id"] for row in context["hand"] if row["id"] != next_spell.ref]
            cards = eligible[:context["count"]]
            self.assertEqual(context["count"], len(cards))
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "discard", "cards": cards})
            self.assertEqual("hand", game.state.cards[next_spell.object_id].zone)
        self.until(game, lambda g: g.state.turn_sequence > turn and g.state.phase == "precombat_main")
        self.assertEqual("A", game.state.active_player)
        self.assertFalse(_uses(game))
        self.priority(game, "A")
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": _activation(game, source)["id"], "mana_choice": "W",
        })
        self.cast_for(game, "A", next_spell)
        _apply_life(self, game)
        self.assertEqual(42, game.state.players["A"].life)
        self.replay(game)

    def test_colorlife_copies_and_costs(self):
        game, source, scepter, instant = self._color_game(119537, "Isochron Scepter", "Dawn and Dusk", mana={"C": 4})
        self.cast_for(game, "A", scepter)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "cards": [instant.ref]})
        self.priority(game, "A")
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": _activation(game, scepter)["id"], "pay": "auto"})
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "copy"})
        self.assertFalse(self.trigger_count(game, source))
        option, = game.packet("pilot:A", full=True)["decision"]["ctx"]["cast_options"]
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": "choose", "choice": "cast", "cast": {"cost_option": option["id"], "targets": []},
        })
        self.assertEqual(1, self.trigger_count(game, source))
        _apply_life(self, game)
        self.assertEqual(42, game.state.players["A"].life)
        self.replay(game)

        game, source, first, copy = self._color_game(119538, "Prism 1", "Twincast")
        self.cast_for(game, "A", first)
        original, trigger = game.state.stack
        self.cast_for(game, "A", copy, [original.ref])
        _apply_life(self, game, accept=False)
        self.resolve_top(game)
        if game.state.pending_decision.kind == "semantic.choice":
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose"})
        self.assertEqual("spell_copy", game.state.stack[-1].kind)
        self.assertEqual(1, self.trigger_count(game, source))
        _apply_life(self, game)
        self.assertEqual(41, game.state.players["A"].life)
        self.replay(game)

    def test_colorlife_authority_and_privacy(self):
        import json

        game, source, spell, private = self._color_game(119539, "Prism 3", "Prism 2")
        self.cast_for(game, "A", spell)
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        for seat in "BCD":
            packet = game.packet("pilot:" + seat, full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn(private.ref, json.dumps(packet))
        command = {"action_id": "choose", "choice": "apply"}
        before = authoritative_state_hash(game.state)
        for seat, fields in (("B", {}), ("A", {"choice": "gain"}), ("A", {"last_known_cast_spell_colors": ["G"]}),
                             ("A", {"trigger_limit": {}}), ("A", {"stack": source.ref}),
                             ("A", {"choice": "decline", "trigger_limit": {}}),
                             ("A", {"choices": {"last_known_cast_spell_colors": ["B"]}})):
            scenario.rejected_action(self, game.act, "pilot:" + seat, {**command, **fields})
            self.assertEqual(before, authoritative_state_hash(game.state))
        scenario.accepted_action(self, game.act, "pilot:A", command)
        before = authoritative_state_hash(game.state)
        scenario.rejected_action(self, game.act, "pilot:A", command)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.replay(game)

    def test_colorlife_rollback_and_replay(self):
        from quorune.rules import trigger_limits

        game, source, spell = self._color_game(119540, "Prism 4")
        self.cast_for(game, "A", spell)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        commit = trigger_limits.commit_optional_result_usage

        def fail_after_claim(host, item, actor):
            commit(host, item, actor)
            raise ValueError("Injected optional usage failure")

        with patch.object(trigger_limits, "commit_optional_result_usage", side_effect=fail_after_claim) as failed:
            scenario.rejected_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "apply"})
            failed.assert_called_once()
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(40, game.state.players["A"].life)
        self.assertFalse(_uses(game))
        game = self.replay(game, load=True)
        _apply_life(self, game)
        self.assertEqual(44, game.state.players["A"].life)
        self.assertEqual([source.logical_object_id], [e.object_incarnation for e in _uses(game)])
        self.replay(game, load=True)

    def test_spell_color_damage_profile_denials(self):
        self.use_selected_catalog()
        from quorune.oracle_ir import generated_programs

        record = self.db.lookup(CRYSTAL, fuzzy=False)
        provisional, = (
            p for p in generated_programs(
                self.db, record, capability_registry=self.registry, capability_profile=PROFILE,
            ) if p.ability_id == "trigger:front:n2"
        )
        self.assertEqual("provisional", provisional.trust_level)
        self.assertTrue(provisional.requires_arbiter)
        refused = bind_semantic_program_runtime(
            provisional, capability_registry=self.registry, profile=PROFILE,
        )
        self.assertFalse(refused["strict"])
        self.assertIn(
            "runtime_event_subscriptions:invalid:Cast-color damage requires one controlled "
            "noncreature cast and its untargeted source",
            refused["blockers"],
        )
        self.assert_review_trigger_scope(CRYSTAL, {
            "front:n2": "trigger.cast.noncreature_damage_each_opponent_spell_colors.current_or_last_known",
        })

    def test_noncreature_cast_color_damage_source_and_dependencies(self):
        self.use_selected_catalog()
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.capabilities import read_capability_registry_document
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        record = self.db.lookup(CRYSTAL, fuzzy=False)
        self.assertEqual("32c14d7f-fdaa-4340-af94-1f10bf064f51", record.oracle_id)
        self.assertEqual(("{1}{R}{G}", "Legendary Creature — Inhuman Noble Hero", "2", "3", "normal", ()),
                         (record.mana_cost, record.type_line, record.power, record.toughness, record.layout, record.faces))
        self.assertEqual([], self.db.rulings(record))
        self.assertEqual([
            "Flying",
            "Whenever you cast a noncreature spell, Crystal deals X damage to each opponent, "
            "where X is the number of colors that spell is.",
            "{T}: Add {R}, {G}, {W}, or {U}.",
        ], record.oracle_text.splitlines())
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        flying, damage, mana = ir.faces[0].nodes
        self.assertTrue(all(n.lowerable for n in (flying, damage, mana)))
        self.assertEqual(record.oracle_text.splitlines(), [record.oracle_text[n.span.start:n.span.end]
                                                          for n in (flying, damage, mana)])
        self.assertEqual(("spell.cast", "battlefield", None), (damage.event, damage.active_zone, damage.target_schema))
        self.assertEqual("mana_ability", mana.kind)
        self.assertIn("combat.block.flying", flying.capability_dependencies)
        expected = {"trigger.cast.noncreature_damage_each_opponent_spell_colors.current_or_last_known", "trigger.event.normalized_spell_cast",
                    "trigger.placement.apnap", "damage.amount.positive", "damage.result.player_life",
                    "damage.source.stack_current_or_lki"}
        self.assertEqual(expected, set(damage.capability_dependencies))
        game, source = self._color_game(119600, observer=CRYSTAL)
        program, = (p for p in game.engine.semantics.programs_for_oracle(source.oracle_id) if p.event == "spell.cast")
        self.assertTrue(bind_semantic_program_runtime(program, capability_registry=self.registry, profile=PROFILE)["strict"])
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        discovered = set(discover_tests(ROOT).values())
        for owner in sorted(expected):
            with self.subTest(owner=owner):
                raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
                row = next(c for c in raw["capabilities"] if c["id"] == owner)
                self.assertEqual("trusted", row["status"])
                row.update(status="blocked", blockers=["Cast color damage dependency withheld"])
                registry = build_verified_capability_registry(
                    raw, declaration_source=declarations, discovered_test_ids=discovered)
                denied = compile_oracle_card(record, capability_registry=registry, capability_profile=PROFILE)
                first, affected, third = denied.faces[0].nodes
                self.assertTrue(first.exact and third.exact)
                self.assertFalse(affected.exact)
                blockers = {b for r in denied.material_residuals if r.residual_id in affected.residual_ids
                            for b in r.blockers}
                self.assertIn("capability:status:" + owner + ":blocked", blockers)
                self.assertFalse(any("evidence_index:unverified" in b for b in blockers))
                deps = tuple(c for c in program.capability_dependencies if c != owner)
                altered = replace(program, capability_dependencies=deps,
                                  capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
                binding = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(binding["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + owner, binding["blockers"])
        for old, new in (("Crystal deals", "that spell deals"), ("colors that spell is", "colors spent to cast it"),
                         ("you cast", "a player casts"), ("each opponent", "each creature")):
            with self.subTest(replacement=new):
                altered = replace(record, oracle_text=record.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(
                    altered, capability_registry=self.registry, capability_profile=PROFILE,
                ).status)

    def test_cast_color_damage_actual_cast_flying_and_mana(self):
        self.use_selected_catalog()
        game = self.session(119601)
        source = self.add(game.engine, CRYSTAL, zone="hand")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 1, "R": 1, "G": 1})
        self.cast_for(game, "A", source)
        self.assertFalse(self.trigger_count(game, source))
        self.resolve_top(game)
        current = game.state.cards[source.object_id]
        self.assertIn("flying", game.engine._combat_keywords(current))
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertFalse(any(row["id"].startswith("activate:" + current.ref + ":")
                             for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]))
        self.replay(game, load=True)
        for color in "RGWU":
            with self.subTest(color=color):
                game = self.session(119602 + ord(color))
                source = self.add(game.engine, CRYSTAL)
                source.acquired_control_turn_count = -1
                self.add(game.engine, "Sol Ring", zone="hand")
                scenario.prepare_checkpoint(self, game, source, mana={})
                row = _activation(game, source)
                self.assertTrue(row["mana_ability"])
                command = {"action_id": row["id"], "mana_choice": color}
                before = authoritative_state_hash(game.state)
                scenario.rejected_action(self, game.act, "pilot:B", command)
                scenario.rejected_action(self, game.act, "pilot:A", {**command, "mana_choice": "B"})
                self.assertEqual(before, authoritative_state_hash(game.state))
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual({color: 1}, {k: n for k, n in game.state.players["A"].mana_pool.items() if n})
                self.assertTrue(game.state.cards[source.object_id].tapped)
                self.assertFalse(game.state.stack)
                self.replay(game, load=True)

    def test_cast_color_damage_copy_retains_spell_and_tap_cannot_repeat(self):
        self.use_selected_catalog()
        game = self.session(119639)
        source = self.add(game.engine, CRYSTAL)
        source.acquired_control_turn_count = -1
        spell = self.add(game.engine, "Reach Through Mists", zone="hand")
        resonator = self.add(game.engine, "Strionic Resonator")
        scenario.prepare_checkpoint(self, game, source, spell, resonator, mana={"C": 2})
        command = {"action_id": _activation(game, source)["id"], "mana_choice": "U"}
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(1, game.state.players["A"].mana_pool["U"])
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertFalse(game.state.stack)
        before = authoritative_state_hash(game.state)
        scenario.rejected_action(self, game.act, "pilot:A", command)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast_for(game, "A", spell, reserve={"C": 2})
        cast, original = game.state.stack
        self.priority(game, "A")
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": _activation(game, resonator)["id"], "targets": [original.ref], "pay": "auto",
        })
        self.resolve_top(game)
        self.assertEqual(3, len(game.state.stack))
        copied = game.state.stack[-1]
        self.assertEqual(original.ref, copied.context["copied_from_stack"])
        self.assertNotEqual(original.ref, copied.ref)
        self.assertEqual(cast.ref, copied.context["stack"])
        self.assertEqual(source.object_id, copied.source_object_id)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual([40, 39, 39, 39], [game.state.players[s].life for s in "ABCD"])
        self.assertEqual([cast.ref, original.ref], [i.ref for i in game.state.stack])
        self.resolve_top(game)
        self.assertEqual([40, 38, 38, 38], [game.state.players[s].life for s in "ABCD"])
        self.assertEqual([cast.ref], [i.ref for i in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_cast_color_damage_colorless_floor_mutant_is_detected(self):
        self.use_selected_catalog()
        from quorune.rules import cast_spell_color_counters as owner

        game, source, spell = self._color_game(119640, "Sol Ring", observer=CRYSTAL)
        self.cast_for(game, "A", spell)
        self.assertEqual(1, self.trigger_count(game, source))
        changed = self.replay(game, load=True)

        def witness(session):
            self.resolve_top(session)
            self.assertEqual([40] * 4, [session.state.players[s].life for s in "ABCD"],
                             "colorless cast dealt damage")
            self.assertFalse(any(e.code == "effect.damage" for e in session.state.events))

        witness(game)
        with patch.object(owner, "_original_spell_colors", return_value=("R",)) as force_color:
            with self.assertRaisesRegex(AssertionError, "colorless cast dealt damage"):
                witness(changed)
        self.assertEqual(owner.DAMAGE_CAPABILITY, force_color.call_args.args[-1])
        self.assertEqual([40, 39, 39, 39], [changed.state.players[s].life for s in "ABCD"])
        self.assertEqual("spell", changed.state.stack[-1].kind)

    def test_color_damage_flying_blocks(self):
        self.use_selected_catalog()
        game = self.session(119611)
        source = self.add(game.engine, CRYSTAL)
        source.acquired_control_turn_count = -1
        ground = self.add(game.engine, "Grizzly Bears", seat="B")
        reach = self.add(game.engine, "Giant Spider", seat="B")
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(source, "B")])
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        before = authoritative_state_hash(game.state)
        scenario.rejected_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {ground.ref: source.ref}})
        self.assertEqual(before, authoritative_state_hash(game.state))
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {reach.ref: source.ref}})
        self.assertEqual([reach.object_id], game.state.combat.blockers[source.object_id])
        self.replay(game, load=True)

    def test_cast_color_damage_each_distinct_color_and_zero(self):
        for index, (name, count) in enumerate([
            ("Fading Lantern", 0), ("Repeated Light", 1), ("Dawn and Dusk", 2),
            ("Prism 3", 3), ("Prism 4", 4), ("Prism 5", 5),
        ]):
            with self.subTest(spell=name):
                game, source, spell = self._color_game(119620 + index, name, observer=CRYSTAL)
                self.cast_for(game, "A", spell)
                cast, trigger = game.state.stack
                self.assertEqual((source.object_id, cast.ref, []),
                                 (trigger.source_object_id, trigger.context["stack"], trigger.targets))
                self.resolve_top(game)
                self.assertEqual([40, 40 - count, 40 - count, 40 - count],
                                 [game.state.players[seat].life for seat in "ABCD"])
                batches = [e.details["damage_events"] for e in game.state.events if e.code == "effect.damage"]
                self.assertEqual(int(count > 0), len(batches))
                if count:
                    hits, = batches
                    self.assertEqual(3, len(hits))
                    self.assertEqual(set("BCD"), {h["target"] for h in hits})
                    self.assertTrue(all(h["amount"] == count and not h["combat"]
                                        and h["source_object_id"] == source.object_id for h in hits))
                self.assertEqual([cast.ref], [row.ref for row in game.state.stack])
                self.assertIsNone(self.resolve(game))
                self.replay(game, load=True)

    def test_cast_color_damage_rejects_creature_opponent_and_uncast_copy(self):
        self.use_selected_catalog()
        game, source, creature, instant, copy, other = self._color_game(
            119627, "Grizzly Bears", "Reach Through Mists", "Twincast", observer=CRYSTAL,
            guests=[("Reach Through Mists", "B", "hand")],
        )
        for seat, spell in (("B", other), ("A", creature)):
            self.cast_for(game, seat, spell)
            self.assertEqual(0, self.trigger_count(game, source))
            self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", instant)
        original, _ = game.state.stack
        self.cast_for(game, "A", copy, [original.ref])
        self.assertEqual(2, self.trigger_count(game, source))
        self.resolve_top(game)
        self.resolve_top(game)
        if game.state.pending_decision.kind == "semantic.choice":
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose"})
        self.assertEqual("spell_copy", game.state.stack[-1].kind)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40, 38, 38, 38], [game.state.players[s].life for s in "ABCD"])
        self.replay(game, load=True)

    def test_cast_color_damage_live_and_last_known(self):
        self.use_selected_catalog()
        for i, (change, countered, count) in enumerate((
            ("Thoughtlace", False, 1), ("Thoughtlace", True, 1), ("Moonlace", True, 0),
        )):
            with self.subTest(change=change, countered=countered):
                game, source, spell, wash, counter = self._color_game(
                    119630 + i, "Lightning Helix", observer=CRYSTAL,
                    guests=[(change, "B", "hand"), ("Counterspell", "C", "hand")],
                )
                self.cast_for(game, "A", spell, ["B"])
                original, trigger = game.state.stack
                self.assertEqual({"W", "R"}, set(trigger.context["colors"]))
                self.cast_for(game, "B", wash, [original.ref])
                self.resolve_top(game)
                self.assertEqual(1, self.trigger_count(game, source))
                if countered:
                    self.cast_for(game, "C", counter, [original.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                    self.assertEqual(["U"] if count else [], game.state.stack[-1].context["last_known_cast_spell_colors"])
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual([40, *([40 - count] * 3)], [game.state.players[s].life for s in "ABCD"])
                self.replay(game, load=True)

    def test_cast_color_damage_mutant_uses_printed_cast_colors(self):
        self.use_selected_catalog()
        from quorune.rules import cast_spell_color_counters as owner

        game, _, spell, wash, counter = self._color_game(
            119634, "Lightning Helix", observer=CRYSTAL,
            guests=[("Thoughtlace", "B", "hand"), ("Counterspell", "C", "hand")],
        )
        self.cast_for(game, "A", spell, ["B"])
        original, _ = game.state.stack
        self.cast_for(game, "B", wash, [original.ref])
        self.resolve_top(game)
        self.cast_for(game, "C", counter, [original.ref])
        self.resolve_top(game)
        mutant = self.replay(game, load=True)
        reached = []

        def cast_colors(host, item, raw, capability):
            reached.append(capability)
            return item.context["event_context"]["colors"]

        def witness(session):
            self.resolve_top(session)
            self.assertEqual([40, 39, 39, 39], [session.state.players[s].life for s in "ABCD"])

        witness(game)
        with patch.object(owner, "_original_spell_colors", new=cast_colors), self.assertRaises(AssertionError):
            witness(mutant)
        self.assertEqual([owner.DAMAGE_CAPABILITY], reached)
        self.assertEqual([40, 38, 38, 38], [mutant.state.players[s].life for s in "ABCD"])

    def test_cast_color_damage_departure_and_privacy(self):
        self.use_selected_catalog()
        import json

        game, source, spell, answer, hidden = self._color_game(
            119635, "Lightning Helix", observer=CRYSTAL,
            guests=[("Unsummon", "B", "hand"), ("Sol Ring", "D", "hand")],
        )
        self.cast_for(game, "A", spell, ["B"])
        initial = source.logical_object_id
        helix, _ = game.state.stack
        self.cast_for(game, "B", answer, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIn(hidden.ref, json.dumps(game.packet("pilot:D", full=True)))
        for seat in "ABC":
            self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.priority(game, "C")
        scenario.accepted_action(self, game.act, "pilot:C", {
            "action_id": "concede", "choices": {"confirm_concede": True},
        })
        self.resolve_top(game)
        self.assertEqual([helix.ref], [item.ref for item in game.state.stack])
        self.assertEqual([40, 38, 38], [game.state.players[s].life for s in "ABD"])
        event, = [e for e in game.state.events if e.code == "effect.damage"]
        hits = event.details["damage_events"]
        self.assertEqual({"B", "D"}, {h["target"] for h in hits})
        self.assertEqual({initial}, {h["source_logical_object_id"] for h in hits})
        self.assertIsNone(self.resolve(game))
        self.assertEqual([43, 35, 38], [game.state.players[s].life for s in "ABD"])
        self.replay(game, load=True)

    def test_cast_color_damage_rejects_malformed_occurrences(self):
        self.use_selected_catalog()
        from copy import deepcopy
        from quorune.rules import cast_spell_color_counters as owner

        game, source, spell, counter = self._color_game(
            119636, "Reach Through Mists", observer=CRYSTAL, guests=[("Counterspell", "B", "hand")],
        )
        self.cast_for(game, "A", spell)
        original, trigger = game.state.stack
        program = game.engine.semantics.get(trigger.semantic_key)
        for altered in (replace(program, event="spell.copy"), replace(program, active_zone="graveyard"),
                        replace(program, event_condition=owner.condition()),
                        replace(program, effects=({**owner.damage_effect(), owner.DAMAGE_FIELD: True},)),
                        replace(program, effects=({**owner.damage_effect(), "amount": 5},))):
            with self.assertRaises(ValueError):
                owner.runtime_dependencies(altered)
        before = authoritative_state_hash(game.state)
        for field, value in (("logical_object_id", source.logical_object_id), ("controller", "C"),
                             ("types", ["creature"]), ("colors", ["G"]), (owner.LAST_COLORS, ["B"])):
            frame = deepcopy(trigger)
            frame.context.update({"currently_resolving": True, field: value})
            with self.subTest(field=field), self.assertRaises(ValueError):
                owner.bind_cast_spell_color_damage(game.engine, frame, owner.damage_effect())
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast_for(game, "B", counter, [original.ref])
        self.resolve_top(game)
        before = authoritative_state_hash(game.state)
        for stale in (None, "U", ["Q"], ["R", "R"]):
            frame = deepcopy(game.state.stack[-1])
            frame.context.update({"currently_resolving": True, owner.LAST_COLORS: stale})
            with self.subTest(stale=stale), self.assertRaises(ValueError):
                owner.bind_cast_spell_color_damage(game.engine, frame, owner.damage_effect())
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.resolve_top(game)
        self.assertEqual([40, 39, 39, 39], [game.state.players[s].life for s in "ABCD"])
        self.replay(game, load=True)

    def test_cast_color_damage_batch_rollback(self):
        self.use_selected_catalog()
        from quorune.effect_runtime import damage_life_and_turns
        from quorune.errors import GameRuleError

        game, _, spell = self._color_game(119637, "Lightning Helix", observer=CRYSTAL)
        self.cast_for(game, "A", spell, ["B"])
        for _ in range(3):
            scenario.accepted_action(self, game.act, game.pending_principals()[0], {"action_id": "pass"})
        game = self.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        actor, = game.pending_principals()
        scenario.rejected_action(self, game.act, "pilot:A" if actor != "pilot:A" else "pilot:B", {"action_id": "pass"})
        self.assertEqual(before, authoritative_state_hash(game.state))
        original = damage_life_and_turns.resolve_damage_batch
        seen = []

        def fail_after_damage(host, proposals, **kwargs):
            original(host, proposals, **kwargs)
            seen.append([host.state.players[s].life for s in "ABCD"])
            raise GameRuleError("Injected failure after opponent damage")

        with patch.object(damage_life_and_turns, "resolve_damage_batch", new=fail_after_damage):
            scenario.rejected_action(self, game.act, actor, {"action_id": "pass"})
        self.assertEqual([[40, 38, 38, 38]], seen)
        self.assertEqual(before, authoritative_state_hash(game.state))
        scenario.accepted_action(self, game.act, actor, {"action_id": "pass"})
        self.assertEqual([40, 38, 38, 38], [game.state.players[s].life for s in "ABCD"])
        self.replay(game, load=True)

    def test_cast_color_damage_ignores_red_identity_and_countered_trigger(self):
        self.use_selected_catalog()
        game, source, devoid, instant, body, stifle = self._color_game(
            119638, "Turn Against", "Reach Through Mists", observer=CRYSTAL,
            guests=[("Grizzly Bears", "B", "battlefield"), ("Stifle", "C", "hand")],
        )
        record = self.db.lookup("Turn Against")
        self.assertIn("R", record.color_identity)
        self.assertFalse(record.colors)
        self.cast_for(game, "A", devoid, [body.ref])
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.cards[body.object_id].controller)
        self.cast_for(game, "A", instant)
        original, trigger = game.state.stack
        self.cast_for(game, "C", stifle, [trigger.ref])
        self.resolve_top(game)
        self.assertEqual([original.ref], [item.ref for item in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40] * 4, [game.state.players[s].life for s in "ABCD"])
        self.replay(game, load=True)
