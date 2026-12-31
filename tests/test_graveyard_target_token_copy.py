"""One current graveyard card supplies copied token values and a separate lifecycle."""

import scenario_protocol_fixture as scenario
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import json
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.graveyard_exile_token_model import ANNOUNCED_COPY_SET_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.token_copy_recipes import (
    GRAVEYARD_TARGET_TOKEN_COPY_ORIGIN, GRAVEYARD_TARGET_TOKEN_COPY_VERSION,
    TokenCopyRecipeSpec, graveyard_target_token_copy_schema,
)
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from test_controller_creature_keyword_absence import register_card


ORIGINAL = "Feldon of the Third Path"
HOUR = "Hour of Eternity"
HOUR_ID = "6fbaac3b-37ec-4815-a4ea-544c547e90b1"
HOUR_TEXT = (
    "Exile X target creature cards from your graveyard. For each card exiled this way, "
    "create a token that's a copy of that card, except it's a 4/4 black Zombie."
)


class GraveyardTargetTokenCopyTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="graveyard-target-token-copy.sqlite3",
        sources=("graveyard-target-token-copy-cards.json",),
        deck_name="Current graveyard token copy",
    )

    def _hour_database(self):
        from common import DB_PATH
        from quorune.carddb import CardDatabase

        if "db" not in vars(self):
            self.db = CardDatabase(DB_PATH)
            self.addCleanup(self.db.close)
        return self.db.by_oracle_id(HOUR_ID)

    def _hour_game(self, seed, *names):
        self._hour_database()
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, HOUR, zone="hand")
        self.assert_closed(game, spell)
        models = [self.add(game.engine, name, zone="graveyard", ref=f"hour-model-{slot}")
                  for slot, name in enumerate(names)]
        return game, spell, models

    def _hour_cast(self, game, spell, models, **kwargs):
        action = self.action(game, "A", spell)
        refs = [card.ref for card in models]
        command = {"action_id": action["id"], "x": len(refs), "targets": refs, "pay": "auto", **kwargs}
        scenario.accepted_action(self, game.act, "pilot:A", command)
        top = game.state.stack[-1]
        self.assertEqual(("spell", "A", len(refs), refs), (top.kind, top.controller, top.x_value, list(top.targets)))
        return command

    def _hour_views(self, game, private):
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = json.dumps(game.packet(viewer, full=True))
            self.assertEqual(viewer == "pilot:D", private.ref in packet)
            if viewer != "pilot:D":
                self.assertNotIn(private.object_id, packet)
            self.assertNotIn("committed_graveyard_copy_set", packet)

    def test_hour_source_binding(self):
        from hashlib import sha256
        from quorune.graveyard_exile_token_model import GraveyardExileCopyTokenSpec
        from quorune.rules.graveyard_exile_tokens import graveyard_exile_copy_token_target_schema

        card = self._hour_database()
        self.assertEqual((HOUR, HOUR_ID, "Sorcery", "{X}{X}{U}{U}{U}", 3, HOUR_TEXT),
                         (card.name, card.oracle_id, card.type_line, card.mana_cost, card.mana_value, card.oracle_text))
        rulings = sorted((row.published_at, row.source, row.comment) for row in self.db.rulings(card))
        self.assertEqual(5, len(rulings))
        self.assertEqual("b9bed060c188cecae84aaecd410f1289fc767a5165cb3d838e26cc28b22f3a02",
                         sha256("\n".join("|".join(row) for row in rulings).encode()).hexdigest())
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        face, = ir.faces
        node, = face.nodes
        self.assertEqual("announced-graveyard-zombie-copy-set-v1", node.template_id)
        binding, semantics = register_card(self.db, self.registry, HOUR)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertEqual("capability_closed", binding["trust_basis"])
        program, = semantics.programs_for_oracle(HOUR_ID)
        self.assertEqual(("resolve", "stack"), (program.event, program.active_zone))
        self.assertFalse(program.handlers)
        self.assertTrue(program.ability_id.startswith("spell:"))
        recipe = GraveyardExileCopyTokenSpec(4)
        self.assertEqual([recipe.effect()], list(program.effects))
        self.assertEqual(graveyard_exile_copy_token_target_schema(recipe), program.target_schema)
        self.assertLessEqual({ANNOUNCED_COPY_SET_CAPABILITY, "card.exile.public_graveyard_fixed_creature_token",
                              "card.exile.public_graveyard", "target.revalidate_resolution",
                              "target.cardinality.mana_announced_x", "zone.change.destination_replacement",
                              "token.creation.fixed_copy", "token.creation.quantity_replacement"},
                             set(program.capability_dependencies))
        for candidate in (
            replace(card, mana_cost="{U}{U}{U}"),
            replace(card, oracle_text=HOUR_TEXT.replace("your graveyard", "a graveyard")),
            replace(card, oracle_text=HOUR_TEXT.replace("X target", "up to X target")),
            replace(card, oracle_text=HOUR_TEXT.replace("exiled this way", "targeted this way")),
            replace(card, oracle_text=HOUR_TEXT.replace("4/4", "5/5")),
            replace(card, oracle_text=HOUR_TEXT + " Draw a card."),
        ):
            with self.subTest(cost=candidate.mana_cost, text=candidate.oracle_text):
                other = compile_oracle_card(candidate, capability_registry=self.registry, capability_profile="commander_review")
                self.assertNotEqual("exact", other.status)

    def test_hour_authority_withdrawal(self):
        from quorune.rules.fixed_homogeneous_target_set_capability_shapes import announced_target_runtime_dependencies
        from quorune.rules.graveyard_exile_tokens import graveyard_exile_token_runtime_dependencies

        game, spell, models = self._hour_game(70791201, "Runeclaw Bear")
        scenario.prepare_checkpoint(self, game, mana={"C": 2, "U": 3})
        before = authoritative_state_hash(game.state)
        program, = game.engine.semantics.programs_for_oracle(HOUR_ID)
        effect, = program.effects
        owned = graveyard_exile_token_runtime_dependencies(program)
        self.assertIn(ANNOUNCED_COPY_SET_CAPABILITY, owned)
        self.assertEqual(owned, announced_target_runtime_dependencies(program))
        missing = deepcopy(effect)
        self.assertEqual("committed_exiles", missing["result"].pop("copy_membership"))
        self.assertEqual(effect["result"]["copy_spec"], missing["result"]["copy_spec"])
        wrong_count = {**program.target_schema, "count_parameter": {
            **program.target_schema["count_parameter"], "selection": "up_to",
        }}
        for parts in ({"effects": [missing]}, {"effects": [{**effect, "cards": "$target.0"}]},
                      {"target_schema": wrong_count},
                      {"effects": [{**effect, "create_from_receipt": True}]},
                      {"target_schema": {**program.target_schema, "owner_relation": "any"}},
                      {"event": "activate", "active_zone": "battlefield"}):
            with self.subTest(parts=parts):
                modified = replace(program, **parts)
                with self.assertRaises(ValueError):
                    graveyard_exile_token_runtime_dependencies(modified)
                with self.assertRaises(ValueError):
                    announced_target_runtime_dependencies(modified)
                denied = bind_semantic_program_runtime(modified, capability_registry=self.registry,
                                                       profile="commander_review")
                self.assertFalse(denied["strict"], denied)
        self.assert_shared_capability_required(HOUR_ID, ANNOUNCED_COPY_SET_CAPABILITY)
        self.assert_shared_capability_required(HOUR_ID, "target.cardinality.mana_announced_x")
        self.assertEqual(before, authoritative_state_hash(game.state))
        self._hour_cast(game, spell, models)
        omitted = self.replay(game, load=True)
        restored = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, len(self.tokens_for(game, models[0])))

        # Keep the real cast and simultaneous exile. Omit only the reached creation instruction.
        model, = models
        reached = []

        def omit_creation(host, item, intent, recipe):
            arrival, = item.context["committed_graveyard_copy_set"]
            card = host.state.cards[model.object_id]
            reached.append((item.ref, intent.announced_refs, arrival["arrival"], card.zone))

        stack_ref = omitted.state.stack[-1].ref
        target_ref, = omitted.state.stack[-1].targets
        with patch("quorune.rules.graveyard_exile_tokens._create_committed_copies", side_effect=omit_creation):
            self.assertIsNone(self.resolve(omitted))
        exiled = omitted.state.cards[model.object_id]
        self.assertEqual([(stack_ref, (target_ref,), exiled.logical_object_id, "exile")], reached)
        self.assertEqual("exile", exiled.zone)
        self.assertFalse(self.tokens_for(omitted, model))
        self.assertNotEqual(authoritative_state_hash(game.state), authoritative_state_hash(omitted.state))
        self.assertFalse(any(event.code == "token.create" for event in omitted.state.events))

        self.assertIsNone(self.resolve(restored))
        self.assertEqual(exiled.logical_object_id, restored.state.cards[model.object_id].logical_object_id)
        copy, = self.tokens_for(restored, model)
        values = restored.engine._copyable_characteristics(copy)
        self.assertEqual((model.object_id, 4, 4, ["B"]), (copy.annotations["copied_from"],
                         int(values["power"]), int(values["toughness"]), values["colors"]))
        self.assertEqual({"zombie"}, restored.engine._type_parts(values["type_line"])[1])
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored.state))
        self.replay(restored, load=True)

    def test_hour_announce_x(self):
        game, spell, models = self._hour_game(70791202, "Runeclaw Bear", "Grizzly Bears", "Elvish Visionary")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="hour-foreign")
        land = self.add(game.engine, "Island", zone="graveyard", ref="hour-land")
        scenario.prepare_checkpoint(self, game, mana={"C": 4, "U": 3})
        action = self.action(game, "A", spell)
        first, second, third = (card.ref for card in models)
        for amount, refs in ((0, [first]), (1, []), (2, [first]), (1, [first, second]),
                             (2, [first, first]), (1, [foreign.ref]), (1, [land.ref]),
                             (3, [first, second, third]), (True, [first])):
            with self.subTest(amount=amount, refs=refs):
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A",
                    {"action_id": action["id"], "x": amount, "targets": refs, "pay": "auto"})
        self._hour_cast(game, spell, models[:2])
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["exile", "exile", "graveyard"], [game.state.cards[card.object_id].zone for card in models])
        self.replay(game, load=True)

        game, spell, empty = self._hour_game(70791203)
        scenario.prepare_checkpoint(self, game, mana={"U": 3})
        self._hour_cast(game, spell, empty)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertFalse(any(card.is_token for card in game.state.cards.values()))
        self.replay(game, load=True)

        game, spell, _ = self._hour_game(70791205)
        scenario.prepare_checkpoint(self, game, mana={"C": 8, "U": 2})
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertFalse(any(row["id"] == "cast:" + spell.ref for row in actions))
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A",
            {"action_id": "cast:" + spell.ref, "x": 0, "targets": [], "pay": "auto"})

    def test_hour_actions_replay_views(self):
        game, spell, models = self._hour_game(70791204, "Grizzly Bears")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        private = self.add(game.engine, "Ornithopter", seat="D", zone="hand", ref="hour-seat-d-private")
        self.assert_closed(game, counter)
        self.prepare(game, mana={"U": 3, "C": 2})
        game.state.players["B"].mana_pool.update({"U": 2})
        self.checkpoint(game)
        self._hour_views(game, private)
        command = self._hour_cast(game, spell, models)
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        self._hour_views(game, private)
        game = self.replay(game, load=True)
        self.cast_for(game, "B", counter, [game.state.stack[-1].ref])
        self.assertEqual(2, len(game.state.stack))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[models[0].object_id].zone)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertFalse(any(card.is_token for card in game.state.cards.values()))
        self._hour_views(game, private)
        self.replay(game, load=True)

    def test_hour_committed_exiles(self):
        from quorune.replacement.model import ReplacementClass, ReplacementEffect
        from quorune.replacement.operations import SetField
        from quorune.semantic_runtime import zone_replacements

        for count in (1, 3):
            with self.subTest(announced=count):
                game, spell, models = self._hour_game(70791210 + count, *(["Runeclaw Bear"] * count))
                reclaim = self.add(game.engine, "Reclaim", zone="hand")
                scour = self.add(game.engine, "Thought Scour", zone="hand")
                scenario.prepare_checkpoint(self, game, reclaim, scour, mana={"C": count * 2, "U": 4, "G": 1})
                old = models[0].logical_object_id
                self._hour_cast(game, spell, models, reserve={"U": 1, "G": 1})
                self.cast_for(game, "A", reclaim, [models[0].ref])
                self.resolve_top(game)
                self.assertEqual("library", game.state.cards[models[0].object_id].zone)
                self.cast_for(game, "A", scour, ["A"])
                self.resolve_top(game)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                returned = game.state.cards[models[0].object_id]
                self.assertEqual("graveyard", returned.zone)
                self.assertNotEqual(old, returned.logical_object_id)
                self.assertEqual(["exile"] * (count - 1), [game.state.cards[c.object_id].zone for c in models[1:]])
                copies = self.tokens_for(game, models[0])
                self.assertCountEqual([model.object_id for model in models[1:]],
                                      [token.annotations["copied_from"] for token in copies])
                self.assertEqual(int(count > 1), sum(event.code == "token.create" for event in game.state.events))
                self.replay(game, load=True)

        game, spell, models = self._hour_game(70791214, "Runeclaw Bear", "Grizzly Bears")
        private = self.add(game.engine, "Memnite", seat="D", zone="hand", ref="hour-redirect-private")
        scenario.prepare_checkpoint(self, game, mana={"C": 4, "U": 3})
        self._hour_cast(game, spell, models)
        # Competing ordinary replacements apply to just one member of the movement.
        redirects = tuple(ReplacementEffect(
            effect_id=f"fixture:hour:{zone}", source_id=f"fixture:{zone}",
            event_kind="zone.change", replacement_class=ReplacementClass.OTHER,
            conditions={"origin": {"eq": "graveyard"}, "destination": {"eq": "exile"},
                        "object_ref": {"eq": models[0].ref}}, operations=(SetField("destination", zone),),
        ) for zone in ("hand", "library"))
        collect = zone_replacements.collect_zone_change_replacement_effects

        def redirected(host, **kwargs):
            return (*collect(host, **kwargs), *redirects)

        with patch.object(zone_replacements, "collect_zone_change_replacement_effects", side_effect=redirected):
            pending = self.resolve(game)
            self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
            self.assertEqual(["graveyard"] * 2, [game.state.cards[c.object_id].zone for c in models])
            self._hour_views(game, private)
            game = self.replay(game, load=True)
            options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
            hand, = [row["id"] for row in options if redirects[0].effect_id in row["id"]]
            command = {"action_id": "choose", "replacement": hand}
            assert_rejected_action_preserves_state_hash(self, game, "pilot:C", command)
            scenario.accepted_action(self, game.act, "pilot:A", command)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(["hand", "exile"], [game.state.cards[c.object_id].zone for c in models])
            self.assertEqual([0, 1], [len(self.tokens_for(game, c)) for c in models])
            self.replay(game, load=True)

    def test_hour_copiable_exceptions(self):
        game, spell, models = self._hour_game(70791220, "Ornithopter")
        visionary = self.add(game.engine, "Elvish Visionary")
        visionary.counters["+1/+1"] = 1
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand")
        again = self.add(game.engine, "Cackling Counterpart", zone="hand")
        scenario.prepare_checkpoint(self, game, *models, visionary, bolt, again, mana={"R": 1, "C": 5, "U": 5})
        self.cast_for(game, "A", bolt, [visionary.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[visionary.object_id].zone)
        self._hour_cast(game, spell, [*models, visionary], reserve={"U": 2, "C": 1})
        hand_size = len(game.state.players["A"].zones["hand"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand_size + 1, len(game.state.players["A"].zones["hand"]))
        aircraft, = self.tokens_for(game, models[0])
        self.assertEqual({"artifact", "creature"}, self.actual_types(game, aircraft))
        self.assertIn("flying", game.engine._combat_keywords(aircraft))
        first, = self.tokens_for(game, visionary)
        self.cast_for(game, "A", again, [first.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand_size + 1, len(game.state.players["A"].zones["hand"]))
        copies = self.tokens_for(game, visionary)
        self.assertEqual(2, len(copies))
        for token in (*copies, aircraft):
            printed = self.db.by_oracle_id(token.oracle_id)
            data = game.engine._copyable_characteristics(token)
            self.assertEqual((printed.name, printed.mana_cost, printed.mana_value),
                             (data["name"], data["mana_cost"], data["mana_value"]))
            self.assertEqual((4, 4, ["B"]), (int(data["power"]), int(data["toughness"]), data["colors"]))
            self.assertEqual({"zombie"}, game.engine._type_parts(data["type_line"])[1])
            self.assertEqual({}, token.counters)
            self.assertEqual(("A", "A"), (token.owner, token.controller))
        self.replay(game, load=True)

    def test_hour_simultaneous_copy_entry(self):
        from quorune import token_creation
        from quorune.replacement.model import ReplacementClass, ReplacementEffect
        from quorune.replacement.operations import ReplaceCreatureTokenDefinition

        game, spell, models = self._hour_game(70791230, "Phyrexian Revoker", "Elvish Visionary")
        observer = self.add(game.engine, "Soul Warden", seat="B")
        doubler = self.add(game.engine, "Doubling Season")
        private = self.add(game.engine, "Memnite", seat="D", zone="hand", ref="hour-entry-private")
        scenario.prepare_checkpoint(self, game, *models, observer, doubler, mana={"C": 4, "U": 3})
        self._hour_cast(game, spell, models)
        life, hand = game.state.players["B"].life, len(game.state.players["A"].zones["hand"])
        for name in ("Sol Ring", "Elvish Visionary"):
            pending = self.resolve(game)
            self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
            self.assertEqual(["exile", "exile"], [game.state.cards[card.object_id].zone for card in models])
            self.assertFalse(any(card.is_token for card in game.state.cards.values()))
            self._hour_views(game, private)
            game = self.replay(game, load=True)
            choices = game.packet("pilot:A", full=True)["decision"]["ctx"]["card_name_choices"]
            effect_id, = choices
            self.assertTrue(choices[effect_id]["nonland"])
            command = {"action_id": "choose", "replacement": effect_id, "card_name": name}
            assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "card_name": "Island"})
            scenario.accepted_action(self, game.act, "pilot:A", command)
        revokers, visionaries = (self.tokens_for(game, model) for model in models)
        self.assertEqual((2, 2), (len(revokers), len(visionaries)))
        self.assertCountEqual(["Sol Ring", "Elvish Visionary"], [t.annotations["chosen_name"] for t in revokers])
        batch, = [event for event in game.state.events if event.code == "token.create"]
        self.assertEqual(2, batch.details["base_quantity"])
        self.assertCountEqual([c.ref for c in (*revokers, *visionaries)], batch.details["objects"])
        self.assertEqual(1, len({c.zone_timestamp for c in (*revokers, *visionaries)}))
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        self._hour_views(game, private)
        self.settle(game)
        self.assertEqual(life + 4, game.state.players["B"].life)
        self.assertEqual(hand + 2, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

        # A copied as-enters replacement sets a counter on the new token.
        game, spell, models = self._hour_game(70791232, "Zhur-Taa Goblin")
        scenario.prepare_checkpoint(self, game, *models, mana={"C": 2, "U": 3})
        self._hour_cast(game, spell, models)
        self.assertEqual("replacement.order", self.resolve(game).kind)
        self.assertFalse(self.tokens_for(game, models[0]))
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        counter, = [row["id"] for row in options if not row["id"].startswith("decline:")]
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "replacement": counter})
        self.assertIsNone(self.resolve(game))
        token, = self.tokens_for(game, models[0])
        self.assertEqual(1, token.counters["+1/+1"])
        self.assertNotIn("haste", game.engine._combat_keywords(token))
        self.replay(game, load=True)

        # A registered definition replacement supersedes both copies and their draw abilities.
        game, spell, models = self._hour_game(70791233, "Elvish Visionary", "Runeclaw Bear")
        visitation = self.add(game.engine, "Divine Visitation")
        scenario.prepare_checkpoint(self, game, visitation, mana={"C": 4, "U": 3})
        self._hour_cast(game, spell, models)
        before = len(game.state.players["A"].zones["hand"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["exile", "exile"], [game.state.cards[card.object_id].zone for card in models])
        angels = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(["Angel Token", "Angel Token"], [card.printed_name for card in angels])
        self.assertEqual(1, len({card.zone_timestamp for card in angels}))
        batch, = [event for event in game.state.events if event.code == "token.create"]
        self.assertEqual(2, batch.details["base_quantity"])
        self.assertCountEqual([card.ref for card in angels], batch.details["objects"])
        self.assertEqual(before, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

        game, spell, models = self._hour_game(70791231, "Elvish Visionary")
        scenario.prepare_checkpoint(self, game, mana={"C": 2, "U": 3})
        self._hour_cast(game, spell, models)
        before = len(game.state.players["A"].zones["hand"])
        prevent = ReplacementEffect(
            effect_id="fixture:hour:no-tokens", source_id="fixture:hour:prevent", event_kind="token.create",
            replacement_class=ReplacementClass.OTHER, conditions={"event_controller": {"eq": "A"}},
            # A typed replacement can change a creature token's definition.
            # Include an instant type to exercise the real final type check (CR 111.5).
            operations=(ReplaceCreatureTokenDefinition(
                "Forbidden", {"type_line": "Token Instant Creature — Shapeshifter", "power": "1", "toughness": "1"},
                "fixture:hour:definition", "fixture:hour:prevent",
            ),),
        )
        collect = token_creation._token_replacement_effects

        def no_creation(*args):
            return (*collect(*args), prevent)

        with patch.object(token_creation, "_token_replacement_effects", side_effect=no_creation):
            with patch.object(token_creation, "_prohibited_token_types", wraps=token_creation._prohibited_token_types) as gate:
                self.assertIsNone(self.resolve(game))
            self.assertTrue(any({"instant", "creature"} <= set(row.args[0]) for row in gate.call_args_list))
            self.assertFalse(any(card.is_token for card in game.state.cards.values()))
            self.assertFalse(any(event.code == "token.create" for event in game.state.events))
            self.assertEqual("exile", game.state.cards[models[0].object_id].zone)
            self.assertFalse(self.tokens_for(game, models[0]))
            self.assertEqual(before, len(game.state.players["A"].zones["hand"]))
            self.replay(game, load=True)

    def test_complete_original_keeps_the_graveyard_target_and_noncopyable_lifecycle(self):
        binding, semantics = register_card(self.db, self.registry, ORIGINAL)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        original = self.db.lookup(ORIGINAL, fuzzy=False)
        program, = semantics.programs_for_oracle(original.oracle_id)
        self.assertEqual(("activate", "battlefield"), (program.event, program.active_zone))
        self.assertEqual(graveyard_target_token_copy_schema(), program.target_schema)
        self.assertEqual((2, 1, True), (program.cost_schema["mana"]["GENERIC"],
                                       program.cost_schema["mana"]["R"], program.cost_schema["tap_source"]))
        effect, = program.effects
        recipe = TokenCopyRecipeSpec.from_dict(effect["copy_spec"])
        self.assertEqual((GRAVEYARD_TARGET_TOKEN_COPY_VERSION, GRAVEYARD_TARGET_TOKEN_COPY_ORIGIN),
                         (recipe.schema_version, recipe.origin))
        self.assertEqual(("artifact",), recipe.exception.add_card_types)
        self.assertEqual((), recipe.exception.add_keywords)
        self.assertEqual(("Haste",), recipe.temporary_keywords)
        self.assertEqual("sacrifice_next_end_step", recipe.cleanup)
        self.assertLessEqual({"token.creation.fixed_copy", "continuous.resolution.fixed_keyword_zone_object",
                              "target.revalidate_resolution", "trigger.placement.apnap"},
                             set(program.capability_dependencies))
        wrong = deepcopy(effect)
        wrong["copy_spec"]["cleanup"] = "none"
        for parts in ({"target_schema": {**program.target_schema, "owner_relation": "any"}},
                      {"effects": [wrong]}, {"event": "resolve", "active_zone": "stack", "handlers": []},
                      {"effects": [{**effect, "quantity": 2}]}):
            with self.subTest(parts=parts):
                bound = bind_semantic_program_runtime(
                    replace(program, **parts), capability_registry=self.registry, profile="commander_review",
                )
                self.assertFalse(bound["strict"], bound)
        for text in (
            original.oracle_text.replace("your graveyard", "a graveyard"),
            original.oracle_text.replace("It gains haste. ", ""),
            original.oracle_text.replace("Sacrifice it", "Exile it"),
        ):
            ir = compile_oracle_card(replace(original, oracle_text=text), capability_registry=self.registry)
            self.assertNotEqual("exact", ir.status)

    def activate_copy(self, game, source, chosen, excluded, *, reserve):
        prefix = f"activate:{source.ref}:"
        action = next(row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                      if row["id"].startswith(prefix))
        legal = action["target_schema"]["legal_refs"]
        self.assertIn(chosen.ref, legal)
        command = {"action_id": action["id"], "targets": [chosen.ref], "pay": "auto", "reserve": reserve}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", command).ok)
        for card in excluded:
            self.assertNotIn(card.ref, legal)
            self.assertFalse(game.act("pilot:A", {**command, "targets": [card.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertTrue(game.state.cards[source.object_id].tapped)

    def tokens_for(self, game, model):
        return tuple(card for card in game.state.cards.values() if card.zone == "battlefield"
                     and card.is_token and card.oracle_id == model.oracle_id)

    def actual_types(self, game, card):
        effective = game.engine._effective_card_data(game.state.cards[card.object_id])
        return game.engine._type_parts(effective["type_line"])[0]

    def test_actual_doubled_copies_enter_draw_and_attack_with_haste_and_only_they_are_sacrificed(self):
        game = self.session(70790221)
        source = self.add(game.engine, ORIGINAL)
        source.acquired_control_turn_count = -1
        model = self.add(game.engine, "Elvish Visionary", zone="graveyard", ref="feldon-actual-input")
        foreign = self.add(game.engine, "Elvish Visionary", seat="B", zone="graveyard",
                           ref="feldon-other-owner")
        noncreature = self.add(game.engine, "Plains", zone="graveyard", ref="feldon-mismatched-input")
        doubling = self.add(game.engine, "Doubling Season")
        derivative = self.add(game.engine, "Cackling Counterpart", zone="hand")
        for card in (source, model, doubling, derivative):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "R": 1, "U": 2})

        initial_hand = len(game.state.players["A"].zones["hand"])
        self.activate_copy(game, source, model, [foreign, noncreature], reserve={"C": 1, "U": 2})
        game = self.replay(game, load=True)
        self.settle(game)
        originals = self.tokens_for(game, model)
        self.assertEqual(2, len(originals))
        self.assertEqual(initial_hand + 2, len(game.state.players["A"].zones["hand"]))
        self.assertEqual("graveyard", game.state.cards[model.object_id].zone)
        for token in originals:
            self.assertEqual({"artifact", "creature"}, self.actual_types(game, token))
            self.assertIn("haste", game.engine._combat_keywords(token))

        self.cast_for(game, "A", derivative, [originals[0].ref])
        self.settle(game)
        original_ids = {card.object_id for card in originals}
        new_copies = tuple(card for card in self.tokens_for(game, model) if card.object_id not in original_ids)
        self.assertEqual(2, len(new_copies))
        self.assertEqual(initial_hand + 3, len(game.state.players["A"].zones["hand"]))
        for token in new_copies:
            self.assertEqual({"artifact", "creature"}, self.actual_types(game, token))
            self.assertNotIn("haste", game.engine._combat_keywords(token))

        self.attack(game, [(token, "B") for token in originals])
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.assertEqual(38, game.state.players["B"].life)
        self.until(game, lambda current: current.state.pending_decision is not None
                   and current.state.pending_decision.kind == "cleanup.discard")
        self.assertEqual({token.object_id for token in new_copies},
                         {token.object_id for token in self.tokens_for(game, model)})
        self.replay(game, load=True)

    def test_actual_card_returns_to_the_same_graveyard_before_resolution_and_remains_illegal(self):
        game = self.session(70790222)
        source = self.add(game.engine, ORIGINAL)
        source.acquired_control_turn_count = -1
        model = self.add(game.engine, "Elvish Visionary", zone="graveyard", ref="feldon-returning-model")
        other = self.add(game.engine, "Runeclaw Bear", zone="graveyard", ref="feldon-unselected-model")
        reclaim = self.add(game.engine, "Reclaim", zone="hand")
        scour = self.add(game.engine, "Thought Scour", zone="hand")
        for card in (source, reclaim, scour):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 2, "R": 1, "G": 1, "U": 1})

        old = model.logical_object_id
        self.activate_copy(game, source, model, [], reserve={"G": 1, "U": 1})
        self.cast_for(game, "A", reclaim, [model.ref])
        self.resolve_top(game)
        self.assertEqual("library", game.state.cards[model.object_id].zone)
        self.cast_for(game, "A", scour, ["A"])
        self.resolve_top(game)
        returned = game.state.cards[model.object_id]
        self.assertEqual("graveyard", returned.zone)
        self.assertNotEqual(old, returned.logical_object_id)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual("graveyard", game.state.cards[other.object_id].zone)
        self.assertFalse(any(card.is_token and card.zone == "battlefield" for card in game.state.cards.values()))
        self.replay(game, load=True)
