"""Resolution color choices freeze each spell's eligible creature incarnations."""

import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from copy import deepcopy
import json
import unittest
from unittest.mock import patch
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from common import ROOT, DB_PATH
from inherited_composition_fixture import InheritedNativeFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from quorune.ability_fragments import ProtectionSpec, canonical_ability_fragments
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.source_protection_choice_shapes import (
    ARTIFACT_CREATURE_PROTECTION_FIELD, TOKEN_PROTECTION_CAPABILITY,
    WHITE_CREATURE_PROTECTION_CAPABILITY, WHITE_CREATURE_PROTECTION_FIELD, source_protection_choice_capabilities,
    validate_creature_protection_result,
)
from scripts.build_test_database import build_fixture_database


BRAVE = "Brave the Elements"
INCURSION = "Borg Incursion"


class BraveTheElementsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "brave-the-elements-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            cards = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in cards}
            ids = {card["oracle_id"] for card in cards}
            document["cards"] = cards
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "brave-the-elements.sqlite3"
        build_fixture_database(files, path)
        native_fixture.finish_native_database(cls, path, deck_name='Brave the Elements', land='Generic Bound Plains')

    def _protection_colors(self, game, original):
        current = game.state.cards[original.object_id]
        data = game.engine._effective_card_data(current)
        return {fragment.quality for fragment in canonical_ability_fragments(data.get("ability_fragments", ()))
                if isinstance(fragment, ProtectionSpec)}

    def test_brave_the_elements_uses_resolution_color_and_only_original_white_recipients(self):
        game = self.session(702160)
        source = self.add(game.engine, BRAVE, zone="hand", ref="brave-source")
        receiver = self.add(game.engine, "Savannah Lions", ref="brave-recipient")
        later = self.add(game.engine, "Savannah Lions", zone="hand", ref="brave-later")
        opposing = self.add(game.engine, "Savannah Lions", seat="B", ref="brave-opposing-white")
        nonwhite = self.add(game.engine, "Grizzly Bears", ref="brave-nonwhite")
        response = self.add(game.engine, "Shock", seat="B", zone="hand", ref="brave-red-targeter")
        self.assert_closed(game, source)
        self.prepare(game, mana={"W": 2})
        game.state.players["B"].mana_pool["R"] = 1
        self.checkpoint(game)
        self.cast_for(game, "A", source, reserve={"W": 1})
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        self.assertFalse(self._protection_colors(game, receiver))
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:B", {"action_id": "choose", "choice": "R"})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "choice": "R"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual({"R"}, self._protection_colors(game, receiver))
        self.assertFalse(self._protection_colors(game, opposing))
        self.assertFalse(self._protection_colors(game, nonwhite))

        self.cast_for(game, "A", later)
        self.priority(game, "B")
        before = authoritative_state_hash(game.state)
        offer = self.action(game, "B", game.state.cards[response.object_id])
        result = game.act("pilot:B", {"action_id": offer["id"], "targets": [receiver.ref], "pay": "auto"})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[later.object_id].zone)
        self.assertFalse(self._protection_colors(game, later))
        self.assertEqual({"R"}, self._protection_colors(game, receiver))
        game = self.replay(game, load=True)
        turn = game.state.turn_sequence
        self.until(game, lambda current: current.state.turn_sequence > turn)
        self.assertFalse(self._protection_colors(game, receiver))
        self.replay(game, load=True)

    def test_brave_the_elements_rejects_color_and_recipient_mutations(self):
        card = self.db.lookup(BRAVE, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status)
        spell, = ir.faces[0].nodes
        self.assertIn(WHITE_CREATURE_PROTECTION_CAPABILITY, spell.capability_dependencies)
        for old, new in (("White creatures", "All creatures"), ("you control", "an opponent controls"),
                         ("the chosen color", "all colors")):
            changed = compile_oracle_card(replace(card, oracle_text=card.oracle_text.replace(old, new)), **options)
            self.assertFalse(any(WHITE_CREATURE_PROTECTION_CAPABILITY in node.capability_dependencies
                                 for face in changed.faces for node in face.nodes))
        effect, = spell.effects
        branches = dict(effect["then_by_choice"])
        branches["R"] = [{**branches["R"][0], WHITE_CREATURE_PROTECTION_FIELD: "G"}]
        self.assertEqual((), source_protection_choice_capabilities(
            effects=({**effect, "then_by_choice": branches},), target_schema=None, mechanic_ids=spell.mechanics,
        ))

    def _use_incursion_catalog(self):
        # Keep the original Brave fixture independent. Exercise the active
        # catalog, including its real card ID and rulings, in each hub lane.
        native_fixture.finish_native_database(self, DB_PATH, deck_name="Artifact creature protection")
        self.addCleanup(self.db.close)

    def _incursion(self, seed):
        game = self.session(seed)
        spell = self.add(game.engine, INCURSION, zone="hand", ref="incursion")
        self.assert_closed(game, spell)
        return game, spell

    def _start(self, game, *, mana=None, **other):
        for seat, pool in other.items():
            game.state.players[seat].mana_pool.update(pool)
        self.prepare(game, mana=mana or {"C": 2, "W": 1})
        self.checkpoint(game)

    def _reject(self, game, seat, **command):
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def _tokens(self, game, name="Borg Token"):
        return [card for card in game.state.cards.values()
                if card.zone == "battlefield" and card.is_token and card.printed_name == name]

    def _color_prompt(self, game, actor="A"):
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual(("semantic.choice", [actor]), (pending.kind, pending.actors))
        self.assertEqual(["pilot:" + actor], game.pending_principals())
        decision = game.packet("pilot:" + actor, full=True)["decision"]
        schema = decision["legal_actions"][0]["choice_schema"]
        self.assertEqual("choice", schema["field"])
        self.assertEqual(list("WUBRG"), list(schema["legal_values"]))
        for seat in "ABCD":
            if seat != actor:
                self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])

    def _choose_color(self, game, color, actor="A"):
        scenario.accepted_action(self, game.act, "pilot:" + actor, {"action_id": "choose", "choice": color})

    def test_artifact_creature_protection_requires_the_complete_ordered_token_spell(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.compiler import token_templates
        from quorune.compiler.source_protection_choices import TOKEN_PROTECTION_TEMPLATE

        options = dict(capability_registry=self.registry, capability_profile="commander_review")
        white = compile_oracle_card(self.db.lookup(BRAVE, fuzzy=False), **options)
        self.assertEqual("exact", white.status)
        self.assertNotIn(TOKEN_PROTECTION_CAPABILITY, white.faces[0].nodes[0].capability_dependencies)
        self._use_incursion_catalog()
        options["capability_registry"] = self.registry
        all_creatures = compile_oracle_card(self.db.lookup("Akroma's Blessing", fuzzy=False), **options)
        self.assertEqual("exact", all_creatures.status)
        self.assertFalse(any(TOKEN_PROTECTION_CAPABILITY in n.capability_dependencies
                             for n in all_creatures.faces[0].nodes))
        card = self.db.lookup(INCURSION, fuzzy=False)
        self.assertEqual(("f00dfc16-c253-4483-94fb-3c2beabd5820", "{2}{W}", "Instant"),
                         (card.oracle_id, card.mana_cost, card.type_line))
        self.assertEqual([], self.db.rulings(card))
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual((TOKEN_PROTECTION_TEMPLATE, "resolve", "stack", None, True),
                         (node.template_id, node.event, node.active_zone, node.target_schema, node.lowerable))
        self.assertEqual(card.oracle_text, card.oracle_text[node.span.start:node.span.end])
        creation, choice = node.effects
        self.assertEqual(("create_token", "$controller", "Borg Token", 2),
                         tuple(creation[key] for key in ("op", "controller", "name", "quantity")))
        self.assertEqual("Token Artifact Creature — Borg", creation["characteristics"]["type_line"])
        self.assertEqual([], creation["characteristics"]["colors"])
        self.assertEqual(("choose_option", "$controller"), (choice["op"], choice["player"]))
        self.assertEqual(list("WUBRG"), [value["id"] for value in choice["options"]])
        for color in "WUBRG":
            result, = choice["then_by_choice"][color]
            self.assertEqual(color, result[ARTIFACT_CREATURE_PROTECTION_FIELD])
            self.assertEqual(["artifact", "creature"], list(result["predicate"]["types_all"]))
            self.assertEqual("$controller", result["predicate"]["controller"])
            self.assertFalse(result["predicate"]["colors_all"])
        for before, after in (("two", "three"), ("colorless", "white"), ("Borg artifact", "Borg"),
                              ("artifact creatures", "artifact or creature permanents"),
                              ("you control", "an opponent controls"), ("until end of turn", "until your next turn"),
                              ("artifact creatures you control", "target artifact creature you control"),
                              ("the color of your choice", "each color")):
            self.assertIn(before, card.oracle_text)
            changed = replace(card, oracle_text=card.oracle_text.replace(before, after))
            result = compile_oracle_card(changed, **options)
            self.assertFalse(any(TOKEN_PROTECTION_CAPABILITY in n.capability_dependencies
                                 for n in result.faces[0].nodes), after)
        with patch.object(token_templates, "fixed_token_creation_effect_template", return_value=None) as omitted:
            result = compile_oracle_card(card, **options)
            self.assertTrue(omitted.called)
            self.assertNotEqual("exact", result.status)
        game, spell = self._incursion(70216101)
        program, = game.engine.semantics.programs_for_oracle(spell.oracle_id)
        self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        self.assertEqual(["create_token", "choose_option"], [effect["op"] for effect in program.effects])

        def binding(candidate):
            return bind_semantic_program_runtime(candidate, capability_registry=self.registry, profile="commander_review")

        self.assertTrue(binding(program)["strict"])
        for owner in (TOKEN_PROTECTION_CAPABILITY, "token.creation.fixed_definition", "protection.typed.debt",
                      "continuous.resolution.fixed_characteristics_until_end_of_turn"):
            self.assertIn(owner, program.capability_dependencies)
            deps = [d for d in program.capability_dependencies if d != owner]
            denied = binding(replace(program, capability_dependencies=deps,
                                     capability_closure=self.registry.closure(deps, profile="commander_review").to_dict()))
            self.assertFalse(denied["strict"], owner)
            self.assertIn("capability:undeclared_runtime_dependency:" + owner, denied["blockers"])
        invalid = [[choice], [creation], [choice, creation], [{**creation, "quantity": 1}, choice],
                   [creation, {**choice, "player": "$target.0"}]]
        missing = deepcopy(choice)
        del missing["then_by_choice"]["W"]
        invalid.append([creation, missing])
        for change in ("union", "actor", "extra", "quality"):
            altered = deepcopy(choice)
            red, = altered["then_by_choice"]["R"]
            if change == "union":
                red["predicate"].update(types_all=[], types_any=["artifact", "creature"])
            elif change == "actor":
                red["predicate"]["controller"] = "B"
            elif change == "extra":
                red[WHITE_CREATURE_PROTECTION_FIELD] = "R"
            else:
                red[ARTIFACT_CREATURE_PROTECTION_FIELD] = "U"
            invalid.append([creation, altered])
        for effects in invalid:
            self.assertFalse(binding(replace(program, effects=effects))["strict"])
        red, = deepcopy(choice["then_by_choice"]["R"])
        red["predicate"]["controller"] = "B"
        with self.assertRaises(ValueError):
            validate_creature_protection_result(red, "A", ARTIFACT_CREATURE_PROTECTION_FIELD)

        from quorune.effect_runtime import zones_and_attachments as effects

        self._start(game)
        self.cast_for(game, "A", spell)
        self._color_prompt(game)
        restored = self.replay(game, load=True)
        commit = effects.create_resolution_continuous_effect
        omitted_refs = []

        def omit_grant(host, **kwargs):
            if kwargs["sublayer"] == "6":
                omitted_refs.extend(card.ref for card in kwargs["targets"])
                return None
            return commit(host, **kwargs)

        with patch.object(effects, "create_resolution_continuous_effect", side_effect=omit_grant):
            self._choose_color(game, "R")
        self.assertEqual(2, len(omitted_refs))
        self.assertCountEqual(omitted_refs, [card.ref for card in self._tokens(game)])
        self.assertFalse(any(self._protection_colors(game, card) for card in self._tokens(game)))
        self.assertIs(commit, effects.create_resolution_continuous_effect)
        self._choose_color(restored, "R")
        self.assertCountEqual(omitted_refs, [card.ref for card in self._tokens(restored)])
        self.assertTrue(all(self._protection_colors(restored, card) == {"R"} for card in self._tokens(restored)))
        self.replay(restored, load=True)

    def test_borg_tokens_enter_before_the_one_resolution_color_choice(self):
        self._use_incursion_catalog()
        for index, color in enumerate("WUBRG"):
            game, spell = self._incursion(70216110 + index)
            self.add(game.engine, "Impact Tremors")
            self._start(game)
            action = self.action(game, "A", spell)
            self.assertFalse(action.get("target_schema"))
            self.cast_for(game, "A", spell)
            item, = game.state.stack
            self.assertFalse(item.targets or item.modes)
            self.assertFalse(self._tokens(game))
            self._color_prompt(game)
            created = self._tokens(game)
            self.assertEqual(2, len(created))
            self.assertEqual(1, len({c.zone_timestamp for c in created}))
            event, = [e for e in game.state.events if e.code == "token.create"]
            self.assertEqual(2, event.details["base_quantity"])
            self.assertEqual("stack", game.state.cards[spell.object_id].zone)
            self.assertEqual([40, 40, 40], [game.state.players[s].life for s in "BCD"])
            for token in created:
                self.assertEqual(("A", "A", False, None), (token.owner, token.controller, token.tapped, token.attacking))
                data = game.engine._effective_card_data(token)
                types, subtypes, _ = game.engine._type_parts(data["type_line"])
                self.assertEqual(({"artifact", "creature"}, {"borg"}), (types, subtypes))
                self.assertEqual((1, 1), tuple(game.engine._numeric_stat(token.object_id, stat)
                                              for stat in ("power", "toughness")))
                self.assertFalse(data.get("colors") or data.get("keywords") or data.get("oracle_text"))
                self.assertFalse(self._protection_colors(game, token))
            self._choose_color(game, color)
            self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
            self.assertEqual([color], [e.details["choice"] for e in game.state.events
                                       if e.code == "semantic.option.chosen"])
            for token in created:
                self.assertEqual({color}, self._protection_colors(game, token))
            self.until(game, lambda s: not s.state.stack and s.state.pending_decision.kind == "priority")
            self.assertEqual([38, 38, 38], [game.state.players[s].life for s in "BCD"])
            self.replay(game, load=True)

    def test_private_color_response_rejections_and_retry_do_not_duplicate_tokens(self):
        self._use_incursion_catalog()
        game, spell = self._incursion(70216120)
        hidden = self.add(game.engine, "Island", seat="D", zone="hand", ref="incursion-private")
        self._start(game)
        self.cast_for(game, "A", spell)
        self._color_prompt(game)
        refs = {card.ref for card in self._tokens(game)}
        self.assertEqual(2, len(refs))
        for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            packet = json.dumps(game.packet(principal, full=True))
            self.assertNotIn(hidden.ref, packet)
            for ref in refs:
                self.assertIn(ref, packet)
        for answer in ({}, {"choice": "C"}, {"choice": "WR"}, {"choice": ["R", "R"]},
                       {"choice": "forged"}, {"choice": None}):
            self._reject(game, "A", action_id="choose", **answer)
        self._reject(game, "C", action_id="choose", choice="R")
        self._reject(game, "A", action_id="pass")
        game = self.replay(game, load=True)
        self._color_prompt(game)
        self._choose_color(game, "R")
        self._reject(game, "A", action_id="choose", choice="G")
        self.assertEqual(refs, {card.ref for card in self._tokens(game)})
        self.assertTrue(all(self._protection_colors(game, c) == {"R"} for c in self._tokens(game)))
        self.assertEqual(1, sum(event.code == "token.create" for event in game.state.events))
        self.replay(game, load=True)

        game, spell = self._incursion(70216121)
        existing = self.add(game.engine, "Ornithopter")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        self._start(game, B={"U": 2})
        self.cast_for(game, "A", spell)
        self.cast_for(game, "B", counter, [game.state.stack[-1].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertFalse(self._tokens(game) or self._protection_colors(game, existing))
        self.replay(game, load=True)

        # A copy belongs to its own controller and chooses its color first.
        game, spell = self._incursion(70216122)
        echo = self.add(game.engine, "Twincast", seat="B", zone="hand")
        self._start(game, B={"U": 2})
        self.cast_for(game, "A", spell)
        self.cast_for(game, "B", echo, [game.state.stack[-1].ref])
        self._color_prompt(game, "B")
        self.assertEqual(["B", "B"], [card.owner for card in self._tokens(game)])
        self._choose_color(game, "U", "B")
        self._color_prompt(game)
        self._choose_color(game, "G")
        self.assertIsNone(self.resolve(game))
        self.assertCountEqual(["A", "A", "B", "B"], [card.controller for card in self._tokens(game)])
        for card in self._tokens(game):
            self.assertEqual({"G"} if card.controller == "A" else {"U"}, self._protection_colors(game, card))
        self.replay(game, load=True)

    def test_replaced_token_batches_settle_before_protection_and_replay(self):
        self._use_incursion_catalog()
        for add_first in (True, False):
            game, spell = self._incursion(70216130 + int(add_first))
            doubler = self.add(game.engine, "Parallel Lives")
            extra = self.add(game.engine, "Stridehangar Automaton")
            self.assert_closed(game, doubler)
            self.assert_closed(game, extra)
            self._start(game)
            self.cast_for(game, "A", spell)
            self.assertEqual("replacement.order", self.resolve(game).kind)
            self.assertFalse(self._tokens(game))
            game = self.replay(game, load=True)
            options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
            selected = next(r for r in options if ("thopter" in r["label"].casefold()) == add_first)
            self._reject(game, "D", action_id="choose", replacement=selected["id"])
            self._reject(game, "A", action_id="choose", replacement="unknown")
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "replacement": selected["id"]})
            self._color_prompt(game)
            self.assertEqual(4, len(self._tokens(game)))
            self.assertEqual(2 if add_first else 1, len(self._tokens(game, "Thopter Token")))
            game = self.replay(game, load=True)
            self._choose_color(game, "B")
            self.assertIsNone(self.resolve(game))
            for token in self._tokens(game) + self._tokens(game, "Thopter Token"):
                self.assertEqual({"B"}, self._protection_colors(game, token))
            self.assertEqual(4, len(self._tokens(game)))
            self.replay(game, load=True)
        for existing in (False, True):
            game, spell = self._incursion(70216132 + int(existing))
            substitute = self.add(game.engine, "Divine Visitation")
            self.assert_closed(game, substitute)
            if existing:
                original = self.add(game.engine, "Ornithopter")
            self._start(game)
            self.cast_for(game, "A", spell)
            self._color_prompt(game)
            self.assertFalse(self._tokens(game))
            self.assertEqual(2, len(self._tokens(game, "Angel Token")))
            self._choose_color(game, "B")
            self.assertIsNone(self.resolve(game))
            for angel in self._tokens(game, "Angel Token"):
                self.assertFalse(self._protection_colors(game, angel))
            if existing:
                self.assertEqual({"B"}, self._protection_colors(game, original))
            self.replay(game, load=True)

    def test_protection_locks_only_controlled_artifact_creature_incarnations_until_cleanup(self):
        self._use_incursion_catalog()
        game, spell = self._incursion(70216140)
        current = self.add(game.engine, "Sliver Construct")
        borrowed = self.add(game.engine, "Ornithopter", seat="B", ref="borrowed")
        opponent = self.add(game.engine, "Ornithopter", seat="C", ref="opponent")
        phased = self.add(game.engine, "Ornithopter", ref="phased")
        phased.phased_out = True
        plain = self.add(game.engine, "Grizzly Bears")
        rock = self.add(game.engine, "Sol Ring")
        blinked = self.add(game.engine, "Memnite", ref="first-memnite")
        later = self.add(game.engine, "Memnite", ref="second-memnite", zone="hand")
        original = self.add(game.engine, "Stonecoil Serpent", zone="hand")
        theft = self.add(game.engine, "Act of Treason", zone="hand")
        stars = self.add(game.engine, "One with the Stars", zone="hand")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        shock = self.add(game.engine, "Shock", seat="B", zone="hand")
        self.add(game.engine, "Mountain", seat="B")
        self._start(game, mana={"C": 8, "W": 2, "R": 1, "U": 1})
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": self.action(game, "A", original)["id"], "x": 1, "pay": "auto",
        })
        self.assertIsNone(self.resolve(game))
        innate = self._protection_colors(game, original)
        self.assertTrue(innate)
        self.cast_for(game, "A", theft, [borrowed.ref])
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", spell)
        self._color_prompt(game)
        self._choose_color(game, "R")
        self.assertIsNone(self.resolve(game))
        for card in (current, borrowed, blinked, *self._tokens(game)):
            self.assertEqual({"R"}, self._protection_colors(game, card))
        for card in (plain, rock, opponent, phased):
            self.assertFalse(self._protection_colors(game, card))
        self.assertEqual(innate | {"R"}, self._protection_colors(game, original))
        self.cast_for(game, "A", stars, [current.ref], reserve={"W": 1})
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"enchantment"}, game.engine._effective_type_parts(game.state.cards[current.object_id])[0])
        self.assertEqual({"R"}, self._protection_colors(game, current))
        old = game.state.cards[blinked.object_id].logical_object_id
        self.assertEqual(1, game.state.players["A"].mana_pool["W"])
        self.cast_for(game, "A", blink, [blinked.ref])
        self.assertEqual([blinked.ref], game.state.stack[-1].targets)
        self.assertEqual(0, game.state.players["A"].mana_pool["W"])
        self.assertIsNone(self.resolve(game))
        self.assertNotEqual(old, game.state.cards[blinked.object_id].logical_object_id)
        self.cast_for(game, "A", later)
        self.assertIsNone(self.resolve(game))
        for card in (blinked, later):
            self.assertFalse(self._protection_colors(game, card))
        game = self.replay(game, load=True)
        turn = game.state.turn_sequence
        self.until(game, lambda g: g.state.turn_sequence > turn and g.state.priority_player == "B")
        self.assertEqual("B", game.state.cards[borrowed.object_id].controller)
        self.assertEqual(innate, self._protection_colors(game, original))
        for card in (current, borrowed, *self._tokens(game)):
            self.assertFalse(self._protection_colors(game, card))
        self.cast_for(game, "B", shock, [borrowed.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[borrowed.object_id].zone)
        self.replay(game, load=True)

        # The same object stays protected when control changes during this turn.
        game, spell = self._incursion(70216141)
        body = self.add(game.engine, "Ornithopter")
        self.add(game.engine, "Vedalken Orrery", seat="B")
        control = self.add(game.engine, "Control Magic", seat="B", zone="hand")
        self._start(game, B={"C": 2, "U": 2})
        self.cast_for(game, "A", spell)
        self._color_prompt(game)
        self._choose_color(game, "G")
        self.cast_for(game, "B", control, [body.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("B", game.state.cards[body.object_id].controller)
        self.assertEqual({"G"}, self._protection_colors(game, body))
        self.replay(game, load=True)

    def _activation(self, game, seat, card):
        self.priority(game, seat)
        actions = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        return next(row for row in actions if row["id"].startswith("activate:" + card.ref + ":"))

    def test_chosen_color_blocks_targeting_damage_and_blockers_only_for_protected_recipients(self):
        self._use_incursion_catalog()
        game, spell = self._incursion(70216150)
        protected = self.add(game.engine, "Sliver Construct")
        ordinary = self.add(game.engine, "Grizzly Bears")
        helix = self.add(game.engine, "Lightning Helix", zone="hand", seat="B")
        bolt = self.add(game.engine, "Shock", zone="hand", seat="B", ref="opposing-shock")
        own = self.add(game.engine, "Shock", zone="hand", ref="own-shock")
        pinger = self.add(game.engine, "Prodigal Pyromancer", seat="B")
        pinger.acquired_control_turn_count = -1
        rod = self.add(game.engine, "Rod of Ruin")
        sweep = self.add(game.engine, "Pyroclasm", zone="hand")
        destroy = self.add(game.engine, "Day of Judgment", zone="hand")
        self._start(game, mana={"C": 8, "W": 3, "R": 2}, B={"R": 2, "W": 1})
        self.cast_for(game, "B", helix, [protected.ref])
        self.cast_for(game, "A", spell)
        self._color_prompt(game)
        self._choose_color(game, "R")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players["B"].life)
        self.assertEqual(0, game.state.cards[protected.object_id].marked_damage)
        for seat, card in (("A", own), ("B", bolt)):
            if seat == "B":
                # B responds to the sweeper while the red damage source and
                # the ordinary target are both still on the battlefield.
                self.cast_for(game, "A", sweep, reserve={"W": 2, "C": 5})
            self.priority(game, seat)
            offer = self.action(game, seat, card)
            self.assertNotIn(protected.ref, offer["target_schema"]["legal_refs"])
            self.assertIn(ordinary.ref, offer["target_schema"]["legal_refs"])
            self._reject(game, seat, action_id=offer["id"], targets=[protected.ref], pay="auto")
        ability = self._activation(game, "B", pinger)
        self._reject(game, "B", action_id=ability["id"], targets=[protected.ref], pay="auto")
        self.assertFalse(game.state.cards[pinger.object_id].tapped)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[ordinary.object_id].zone)
        self.assertEqual(2, len(self._tokens(game)))
        self.assertEqual(0, game.state.cards[protected.object_id].marked_damage)
        colorless = self._activation(game, "A", rod)
        scenario.accepted_action(self, game.act, "pilot:A",
                                 {"action_id": colorless["id"], "targets": [protected.ref], "pay": "auto"})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[protected.object_id].marked_damage)
        self.cast_for(game, "A", destroy)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[protected.object_id].zone)
        self.assertFalse(self._tokens(game))
        self.replay(game, load=True)

        for before_blocks in (True, False):
            game, spell = self._incursion(70216151 + int(before_blocks))
            attacker = self.add(game.engine, "Sliver Construct")
            attacker.acquired_control_turn_count = -1
            red = self.add(game.engine, "Raging Goblin", seat="B")
            green = self.add(game.engine, "Grizzly Bears", seat="B")
            for number in range(3):
                self.add(game.engine, "Plains", ref=f"combat-mana-{number}")
            self.prepare(game)
            self.checkpoint(game)
            self.attack(game, [(attacker, "B")])
            if before_blocks:
                self.cast_for(game, "A", spell)
                self._color_prompt(game)
                self._choose_color(game, "R")
            self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
            block = {"action_id": "block", "blocks": {red.ref: [attacker.ref]}}
            if before_blocks:
                self._reject(game, "B", **block)
                block["blocks"] = {green.ref: [attacker.ref]}
            scenario.accepted_action(self, game.act, "pilot:B", block)
            if not before_blocks:
                self.cast_for(game, "A", spell)
                self._color_prompt(game)
                self._choose_color(game, "R")
            self.until(game, lambda s: s.state.phase == "postcombat_main")
            self.assertEqual(40, game.state.players["B"].life)
            if before_blocks:
                self.assertEqual("graveyard", game.state.cards[attacker.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[green.object_id].zone)
            else:
                # The Goblin stays a blocker and receives combat damage.
                self.assertEqual("graveyard", game.state.cards[red.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[attacker.object_id].zone)
                self.assertEqual(0, game.state.cards[attacker.object_id].marked_damage)
            self.replay(game, load=True)

    def test_chosen_color_removes_illegal_auras_and_detaches_equipment(self):
        self._use_incursion_catalog()
        game, spell = self._incursion(70216160)
        body = self.add(game.engine, "Sliver Construct")
        other = self.add(game.engine, "Grizzly Bears")
        red = self.add(game.engine, "Bravado", zone="hand", ref="original-red")
        again = self.add(game.engine, "Bravado", zone="hand", ref="later-red")
        white = self.add(game.engine, "Holy Strength", zone="hand")
        axe = self.add(game.engine, "Bearded Axe")
        self._start(game, mana={"C": 9, "R": 2, "W": 2})
        for aura in (red, white):
            self.cast_for(game, "A", aura, [body.ref])
            self.assertIsNone(self.resolve(game))
        equip = self._activation(game, "A", axe)
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": equip["id"], "targets": [body.ref], "pay": "auto",
        })
        self.assertIsNone(self.resolve(game))
        for attachment in (red, white, axe):
            self.assertEqual(body.object_id, game.state.cards[attachment.object_id].attached_to)
        self.cast_for(game, "A", spell)
        self._color_prompt(game)
        self.assertEqual(body.object_id, game.state.cards[red.object_id].attached_to)
        self._choose_color(game, "R")
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[red.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[axe.object_id].zone)
        self.assertIsNone(game.state.cards[axe.object_id].attached_to)
        self.assertEqual(body.object_id, game.state.cards[white.object_id].attached_to)
        equip = self._activation(game, "A", axe)
        self.assertIn(other.ref, equip["target_schema"]["legal_refs"])
        self.assertNotIn(body.ref, equip["target_schema"]["legal_refs"])
        self._reject(game, "A", action_id=equip["id"], targets=[body.ref], pay="auto")
        self._reject(game, "A", action_id=self.action(game, "A", again)["id"], targets=[body.ref], pay="auto")
        self.replay(game, load=True)
