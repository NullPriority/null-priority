"""Announced token copies and the ordered protection and life follow-ups."""

import scenario_protocol_fixture as scenario
import native_database_fixture as native_fixture
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.next_turn_effect import NEXT_TURN_EFFECT_CAPABILITY, NEXT_TURN_EFFECT_FIELD
from quorune.oracle_ir import compile_oracle_card
from quorune.query_effect_amount_model import CastXAmountSpec, PublicQueryAmountSpec
from quorune.record import authoritative_state_hash
from quorune.rules import closed_effect_program_shapes as ordered
from scripts.build_test_database import build_fixture_database


SOURCE = "For the Common Good"
SUPPORT = {
    "next-personal-turn-protection-cards.json": {"Isamaru, Hound of Konda", "Plains", "Grizzly Bears", "Bonesplitter"},
    "counter-replacement-cards.json": {"Doubling Season"},
    "external-entry-tapped-cards.json": {"Blind Obedience"},
    "activated-self-transform-cards.json": {"Word of Seizing"},
    "bargain-cards.json": {"Raise the Alarm", "Vedalken Orrery"},
    "counter-doubling-cards.json": {"Mossborn Hydra"},
    "pinned-ci-backfill-part-02-cards.json": {"Venser, Fervent Forger"},
    "fixed-qualified-stack-copy-cards.json": {
        "Krakilin", "Llanowar Elves", "Island", "Momentary Blink", "Stifle", "Strionic Resonator", "Unsummon",
    },
    "announced-populate-cards.json": {"Soul Warden"},
    "copied-aura-token-entry-cards.json": {"Elvish Lookout"},
    "all-colors-cards.json": {"Clone"},
    "conditional-recipient-cards.json": {"Mutavault"},
    "airbender-ascension-cards.json": {"Pacifism"},
}


class AnnouncedTokenCopySequenceTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        from fixture_db_support import write_fixture_card_subset

        sources = [fixtures / "announced-token-copy-sequence-cards.json",
                   write_fixture_card_subset(fixtures, folder, "shared-card-records.json", {"Cruel Celebrant"})]
        for name, selected in SUPPORT.items():
            data = json.loads((fixtures / name).read_bytes())
            data["cards"] = [card for card in data["cards"] if card["name"] in selected]
            assert {card["name"] for card in data["cards"]} == selected, name
            oracle_ids = {card["oracle_id"] for card in data["cards"]}
            data["rulings"] = [row for row in data.get("rulings", []) if row["oracle_id"] in oracle_ids]
            support = folder / name
            support.write_text(json.dumps(data), encoding="utf-8")
            sources.append(support)
        database = folder / "announced-token-copy.sqlite3"
        build_fixture_database(sources, database)
        native_fixture.finish_native_database(cls, database, deck_name='Announced token copy with follow-ups')

    def scene(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, SOURCE, zone="hand")
        self.assert_closed(game, spell)
        return game, spell

    def copy_token(self, game, model, seat="A"):
        ref, = game.engine.create_token(seat, name="", copy_of=model.ref)
        return next(card for card in game.state.cards.values() if card.ref == ref)

    def tokens(self, game, seat):
        return {card.object_id: card for card in game.state.cards.values()
                if card.is_token and card.zone == "battlefield" and card.controller == seat}

    def protected(self, game, card):
        current = game.state.cards[card.object_id]
        keywords = game.engine._effective_card_data(current).get("keywords", ())
        return "indestructible" in {keyword.casefold() for keyword in keywords}

    def start(self, game, mana, *support, active="A", opponent_mana=None):
        for card in support:
            self.assert_closed(game, card)
        self.prepare(game, actor="A", active=active, mana=mana)
        if active != "A":
            turn = game.state.current_turn
            game.state.current_turn = replace(turn, player=active)
            game.state.last_normal_turn_player = active
        if opponent_mana:
            game.state.players["B"].mana_pool.update(opponent_mana)
        self.checkpoint(game)

    def reject(self, game, command, seat="A"):
        before = authoritative_state_hash(game.state), len(game.commands)
        response = scenario.rejected_action(self, game.act, "pilot:" + seat, command)
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))

    def command(self, game, spell, x, refs):
        self.priority(game, "A")
        offer = self.action(game, "A", spell)
        return {"action_id": offer["id"], "x": x, "targets": list(refs), "pay": "auto"}

    def cast_common(self, game, spell, x, target):
        command = self.command(game, spell, x, [target.ref])
        response = scenario.accepted_action(self, game.act, "pilot:A", command)
        item = next(item for item in game.state.stack if item.card_object_id == spell.object_id)
        self.assertEqual((x, [target.ref], "A"), (item.x_value, item.targets, item.controller))

    def test_three_existing_effects_close_the_implicit_targeted_copy_reference(self):
        card = self.db.lookup(SOURCE, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        result = compile_oracle_card(card, **options)
        self.assertEqual("exact", result.status, result.material_residuals)
        node, = result.faces[0].nodes
        self.assertEqual(card.oracle_text, card.oracle_text[node.span.start:node.span.end])
        self.assertEqual({"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
                          "controller_relation": "you", "token": True}, node.target_schema)
        copy, grant, life = node.effects
        self.assertEqual(("create_token", "$controller", "target", CastXAmountSpec().to_dict()),
                         (copy["op"], copy["controller"], copy["copy_spec"]["origin"], copy["quantity"]))
        self.assertEqual(("modify_all_matching_permanents_until_end_of_turn", "$controller", True, ["Indestructible"]),
                         (grant["op"], grant["predicate"]["controller"], grant[NEXT_TURN_EFFECT_FIELD], grant["keywords"]))
        self.assertIs(grant["predicate"]["token"], True)
        amount = PublicQueryAmountSpec.from_dict(life["delta"])
        self.assertEqual(("life", "$controller", 1, True),
                         (life["op"], life["player"], amount.coefficient, amount.quantity.query.token))
        self.assertNotEqual("exact", compile_oracle_card(replace(card, mana_cost="{1}{G}"), **options).status)

        original = ordered._contains_target_reference

        def without_implicit_copy(value):
            if isinstance(value, dict) and value.get("op") == "create_token":
                return False
            return original(value)

        with patch.object(ordered, "_contains_target_reference", side_effect=without_implicit_copy):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)

        game, _ = self.scene(61120011)
        program, = game.engine.semantics.programs_for_oracle(card.oracle_id)
        deps = tuple(dep for dep in program.capability_dependencies if dep != NEXT_TURN_EFFECT_CAPABILITY)
        altered = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        report = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile="commander_review")
        self.assertIn("capability:undeclared_runtime_dependency:" + NEXT_TURN_EFFECT_CAPABILITY, report["blockers"])

    def test_actual_repeated_x_copies_artifact_and_reads_the_replacement_adjusted_token_set(self):
        game, spell = self.scene(10730011)
        equipment = self.add(game.engine, "Bonesplitter")
        land = self.add(game.engine, "Plains", ref="land-model")
        bear = self.add(game.engine, "Grizzly Bears")
        target = self.copy_token(game, equipment)
        land_token = self.copy_token(game, land)
        own = (target, land_token, self.copy_token(game, bear))
        land.tapped = land_token.tapped = True
        other = self.copy_token(game, bear, "B")
        target.counters["+1/+1"] = 3
        target.tapped = False
        season = self.add(game.engine, "Doubling Season")
        tapper = self.add(game.engine, "Blind Obedience", seat="B")
        self.start(game, {"C": 4, "G": 1}, season, tapper)
        old = self.tokens(game, "A")
        self.assertEqual(3, len(old))
        self.reject(game, self.command(game, spell, 3, [target.ref]))
        self.reject(game, self.command(game, spell, 2, [equipment.ref]))
        self.reject(game, self.command(game, spell, 2, [other.ref]))
        self.reject(game, self.command(game, spell, 2, [target.ref, own[1].ref]))
        self.cast_common(game, spell, 2, target)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        now = self.tokens(game, "A")
        copied = [now[oid] for oid in now.keys() - old.keys()]
        self.assertEqual(4, len(copied))
        self.assertTrue(all(card.printed_name == "Bonesplitter" and card.tapped and not card.counters for card in copied))
        self.assertEqual({"+1/+1": 3}, game.state.cards[target.object_id].counters)
        self.assertFalse(game.state.cards[target.object_id].tapped)
        self.assertTrue(all(self.protected(game, card) for card in (*own, *copied)))
        self.assertFalse(self.protected(game, equipment))
        self.assertFalse(self.protected(game, other))
        self.assertEqual((47, 40, 40, 40), tuple(game.state.players[seat].life for seat in "ABCD"))
        self.replay(game, load=True)

    def test_legal_x_zero_freezes_the_grant_through_control_change_until_the_casters_turn(self):
        game, spell = self.scene(61120031)
        land = self.add(game.engine, "Plains", ref="land-model")
        target = self.copy_token(game, land)
        orrery = self.add(game.engine, "Vedalken Orrery")
        new_tokens = self.add(game.engine, "Raise the Alarm", zone="hand")
        theft = self.add(game.engine, "Word of Seizing", zone="hand", seat="B")
        self.start(game, {"C": 1, "W": 1, "G": 1}, orrery, new_tokens, theft,
                   active="D", opponent_mana={"C": 3, "R": 2})
        turn = game.state.turn_sequence
        before = set(self.tokens(game, "A"))
        self.reject(game, self.command(game, spell, 0, []))
        self.cast_common(game, spell, 0, target)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before, set(self.tokens(game, "A")))
        self.assertEqual(41, game.state.players["A"].life)
        self.assertTrue(self.protected(game, target))
        self.cast_for(game, "A", new_tokens)
        self.assertIsNone(self.resolve(game))
        soldiers = {oid: card for oid, card in self.tokens(game, "A").items() if oid not in before}
        self.assertEqual(2, len(soldiers))
        self.assertTrue(all(not self.protected(game, card) for card in soldiers.values()))
        self.cast_for(game, "B", theft, [target.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("B", game.state.cards[target.object_id].controller)
        self.assertTrue(self.protected(game, target))
        self.assertEqual(41, game.state.players["A"].life)
        game = self.replay(game, load=True)
        self.until(game, lambda s: s.state.turn_sequence > turn and s.state.active_player == "A")
        self.assertFalse(self.protected(game, target))
        self.replay(game, load=True)

    def test_losing_control_of_the_same_target_before_resolution_cancels_all_clauses(self):
        game, spell = self.scene(60820091)
        model = self.add(game.engine, "Grizzly Bears")
        target = self.copy_token(game, model)
        survivor = self.copy_token(game, model)
        theft = self.add(game.engine, "Word of Seizing", zone="hand", seat="B")
        self.start(game, {"C": 2, "G": 1}, theft, opponent_mana={"C": 3, "R": 2})
        identity = target.logical_object_id
        self.cast_common(game, spell, 1, target)
        self.cast_for(game, "B", theft, [target.ref])
        self.resolve_top(game)
        current = game.state.cards[target.object_id]
        self.assertEqual(("B", identity), (current.controller, current.logical_object_id))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertEqual({survivor.object_id}, set(self.tokens(game, "A")))
        self.assertEqual(40, game.state.players["A"].life)
        self.assertFalse(self.protected(game, survivor))
        self.assertFalse(self.protected(game, target))
        self.replay(game, load=True)

    def test_copy_applies_the_copiable_entry_counter_instead_of_copying_original_counters(self):
        game, spell = self.scene(70750011)
        hydra = self.add(game.engine, "Mossborn Hydra")
        token = self.copy_token(game, hydra)
        token.counters["+1/+1"] = 5
        token.tapped = True
        self.start(game, {"C": 2, "G": 1}, hydra)
        self.cast_common(game, spell, 1, token)
        self.assertIsNone(self.resolve(game))
        copy, = [card for oid, card in self.tokens(game, "A").items() if oid != token.object_id]
        self.assertEqual(("Mossborn Hydra", False, {"+1/+1": 1}),
                         (copy.printed_name, copy.tapped, copy.counters))
        self.assertEqual({"+1/+1": 5}, game.state.cards[token.object_id].counters)
        self.assertEqual(42, game.state.players["A"].life)
        self.assertTrue(self.protected(game, copy))
        self.replay(game, load=True)

    def pair_scene(self, seed, name="Grizzly Bears", *, zone="battlefield", seat="B"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        for oid in list(game.state.players["A"].zones["hand"])[3:]:
            game.engine.move_card(oid, "library", log=False)
        source = self.add(game.engine, "Venser, Fervent Forger", zone="hand")
        model = self.add(game.engine, name, seat=seat, zone=zone, ref="opposing-model")
        self.assert_closed(game, source)
        return game, source, model

    def pair_enter(self, game, source, *, reserve=None, setup=True):
        if setup:
            pool = {"C": 4, "R": 2}
            for color, amount in (reserve or {}).items():
                pool[color] = pool.get(color, 0) + amount
            self.start(game, pool)
        self.cast_for(game, "A", source, reserve=reserve)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        self.assertEqual(["pilot:A"], game.pending_principals())

    def pair_target(self, game, model):
        command = {"action_id": "choose", "modes": ["mode_2"], "targets": [model.ref]}
        # A nonactive player's simultaneous trigger can sit above this one.
        ref = game.state.pending_decision.payload_by_actor["A"]["stack"]
        self.reject(game, command, "D")
        scenario.accepted_action(self, game.act, "pilot:A", command)
        trigger, = (item for item in game.state.stack if item.ref == ref)
        self.assertEqual(("A", ["mode_2"], [model.ref]), (trigger.controller, trigger.modes, trigger.targets))

    def pair_tokens(self, game, count=2):
        from quorune.haste import has_effective_haste

        cards = tuple(self.tokens(game, "A").values())
        self.assertEqual(count, len(cards))
        self.assertTrue(all(has_effective_haste(game.engine, card) for card in cards))
        return cards

    def pair_cleanup(self, game, source):
        delay, = [d for d in game.state.delayed_triggers if d.active]
        self.assertEqual(("A", source.object_id), (delay.controller, delay.source_object_id))
        self.until(game, lambda g: g.state.step == "end_step" and g.state.stack)
        cleanup, = game.state.stack
        self.assertEqual(("A", "Token cleanup"), (cleanup.controller, cleanup.label))
        return cleanup

    def test_opposingcopy_opposing_permanent_scope(self):
        from quorune.rules.variant_spec import Variant, VariantSpec

        game, source, model = self.pair_scene(825001, "Island", seat="C")
        own = self.add(game.engine, "Bonesplitter")
        ally = self.add(game.engine, "Llanowar Elves", seat="B")
        absent = self.add(game.engine, "Grizzly Bears", seat="D", zone="graveyard")
        protected = self.add(game.engine, "Elvish Lookout", seat="D")
        phased = self.add(game.engine, "Bonesplitter", seat="D", ref="phased-out")
        phased.phased_out = True
        order = tuple(game.state.turn_order)
        variant = VariantSpec.resolve(Variant.TEAM_VS_TEAM, order, teams=("blue", "blue", "red", "red"))
        game.state.config.multiplayer = variant
        game.state.influence_snapshot = variant.turn_start(order).influence
        self.pair_enter(game, source)
        for targets in ([], [absent.ref], [own.ref], [ally.ref], [model.ref, own.ref],
                        [phased.ref], [protected.ref]):
            self.reject(game, {"action_id": "choose", "modes": ["mode_2"], "targets": targets})
        self.pair_target(game, model)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["Island", "Island"], [c.printed_name for c in self.pair_tokens(game)])
        self.replay(game)

    def test_opposingcopy_control_and_zone_changes(self):
        for i, actor in enumerate(("A", "C", "B")):
            game, source, model = self.pair_scene(825002 + i)
            blink = actor == "B"
            response = self.add(game.engine, "Momentary Blink" if blink else "Word of Seizing", seat=actor, zone="hand")
            pool = {"C": 1, "W": 1} if blink else {"C": 3, "R": 2}
            if actor != "A":
                game.state.players[actor].mana_pool.update(pool)
            self.pair_enter(game, source, reserve=pool if actor == "A" else None)
            self.pair_target(game, model)
            identity = model.logical_object_id
            self.cast_for(game, actor, response, [model.ref])
            self.resolve_top(game)
            current = game.state.cards[model.object_id]
            self.assertEqual(actor, current.controller)
            self.assertEqual(blink, identity != current.logical_object_id)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(2 if actor == "C" else 0, len(self.tokens(game, "A")))
            self.assertEqual(actor == "C", any(d.active for d in game.state.delayed_triggers))
            self.replay(game)

    def test_opposingcopy_permanent_x_and_noncopy_layers(self):
        game, source, model = self.pair_scene(825005, "Krakilin")
        model.counters["+1/+1"] = 5
        model.tapped = True
        self.pair_enter(game, source)
        self.pair_target(game, model)
        self.assertIsNone(self.resolve(game))
        # X is zero off the stack. Both 0/0 entrants die before priority.
        tokens = [c for c in game.state.cards.values() if c.is_token]
        self.assertEqual(2, len(tokens))
        self.assertEqual(["outside", "outside"], [c.zone for c in tokens])
        self.assertEqual(5, game.state.cards[model.object_id].counters["+1/+1"])
        self.assertTrue(game.state.cards[model.object_id].tapped)
        self.replay(game)

    def test_opposingcopy_entry_choices_and_counters(self):
        from quorune.attachments import attach_objects

        game, source, model = self.pair_scene(825006, "Mossborn Hydra")
        model.counters["+1/+1"] = 6
        model.tapped = True
        equipment = self.add(game.engine, "Bonesplitter", seat="B")
        attach_objects(game.state.cards, equipment, model, source_timestamp=game.engine._next_zone_timestamp(),
                       players=game.state.players)
        self.pair_enter(game, source)
        self.pair_target(game, model)
        self.assertIsNone(self.resolve(game))
        for token in self.pair_tokens(game):
            self.assertEqual({"+1/+1": 1}, token.counters)
            self.assertFalse(token.tapped)
            self.assertNotEqual(token.object_id, game.state.cards[equipment.object_id].attached_to)
        self.assertEqual(model.object_id, game.state.cards[equipment.object_id].attached_to)
        self.replay(game, load=True)

    def test_opposingcopy_token_and_clone_models(self):
        game, source, model = self.pair_scene(825007)
        token = self.copy_token(game, model, seat="B")
        token.counters["+1/+1"] = 3
        self.pair_enter(game, source)
        self.pair_target(game, token)
        self.assertIsNone(self.resolve(game))
        for copy in self.pair_tokens(game):
            self.assertEqual("Grizzly Bears", copy.printed_name)
            self.assertFalse(copy.counters)
        self.replay(game)
        game, source, model = self.pair_scene(825008)
        clone = self.add(game.engine, "Clone", seat="B", zone="hand")
        self.start(game, {"C": 4, "R": 2}, active="B", opponent_mana={"C": 3, "U": 1})
        self.cast_for(game, "B", clone)
        self.assertEqual("replacement.order", self.resolve(game).kind)
        options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        choice = next(row["id"] for row in options if model.ref in row["id"] and not row["id"].startswith("decline:"))
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "choose", "replacement": choice})
        self.assertIsNone(self.resolve(game))
        self.pair_enter(game, source, setup=False)
        self.pair_target(game, game.state.cards[clone.object_id])
        self.assertIsNone(self.resolve(game))
        for copy in self.pair_tokens(game):
            self.assertEqual(model.printed_name, game.engine.display_name(copy.object_id))
        self.replay(game)

    def test_opposingcopy_simultaneous_etb_and_legend(self):
        game, source, model = self.pair_scene(825009, "Soul Warden")
        self.pair_enter(game, source)
        self.pair_target(game, model)
        self.assertEqual([source.object_id, model.object_id], [item.source_object_id for item in game.state.stack])
        self.settle(game)
        self.pair_tokens(game)
        self.assertEqual((42, 43), (game.state.players["A"].life, game.state.players["B"].life))
        self.replay(game, load=True)
        game, source, model = self.pair_scene(825010, "Isamaru, Hound of Konda")
        self.pair_enter(game, source)
        self.pair_target(game, model)
        self.assertEqual("state.legend", self.resolve(game).kind)
        first, second = self.pair_tokens(game)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "card": second.ref})
        self.assertEqual("outside", game.state.cards[first.object_id].zone)
        self.assertEqual({second.object_id}, set(self.tokens(game, "A")))
        self.assertEqual("battlefield", game.state.cards[model.object_id].zone)
        self.replay(game)

    def test_opposingcopy_replacements_aura_and_prevention(self):
        from quorune.token_creation import ResolvedTokenSpecs

        game, source, model = self.pair_scene(825011)
        self.add(game.engine, "Doubling Season")
        self.pair_enter(game, source)
        self.pair_target(game, model)
        self.assertIsNone(self.resolve(game))
        created = self.pair_tokens(game, 4)
        event, = [e for e in game.state.events if e.code == "token.create"]
        self.assertEqual(2, event.details["base_quantity"])
        self.assertCountEqual([c.ref for c in created], event.details["objects"])
        delay, = [d for d in game.state.delayed_triggers if d.active]
        self.assertEqual({c.object_id for c in created}, set(delay.referred_object_ids))
        self.replay(game)
        game, source, aura = self.pair_scene(825012, "Pacifism", zone="hand")
        model = self.add(game.engine, "Grizzly Bears", seat="B")
        game.engine.move_card(aura.object_id, "battlefield", aura_target_ref=model.ref)
        self.pair_enter(game, source)
        self.pair_target(game, game.state.cards[aura.object_id])
        for target in (model, source):
            self.assertEqual("aura.entry", self.resolve(game).kind)
            self.assertFalse(self.tokens(game, "A"))
            choice = {"action_id": "choose", "aura_target": target.ref}
            self.reject(game, choice, "B")
            scenario.accepted_action(self, game.act, "pilot:A", choice)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({model.object_id, source.object_id}, {c.attached_to for c in self.pair_tokens(game)})
        self.replay(game, load=True)
        game, source, model = self.pair_scene(825013)
        self.pair_enter(game, source)
        self.pair_target(game, model)
        # Isolate the post-replacement boundary with an empty committed batch.
        with patch("quorune.token_creation._resolved_token_specs", return_value=ResolvedTokenSpecs((), (), ())) as plan:
            self.assertIsNone(self.resolve(game))
        self.assertEqual(1, plan.call_count)
        self.assertFalse(self.tokens(game, "A"))
        self.pair_cleanup(game, source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[model.object_id].zone)

    def test_opposingcopy_haste_attack_tap_and_noncreature(self):
        game, source, model = self.pair_scene(825014, "Llanowar Elves")
        self.pair_enter(game, source)
        self.pair_target(game, model)
        self.assertIsNone(self.resolve(game))
        first, second = self.pair_tokens(game)
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        tap = next(row for row in actions if row.get("mana_ability") and first.ref in row["id"])
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": tap["id"], "pay": "auto"})
        self.assertTrue(game.state.cards[first.object_id].tapped)
        self.attack(game, [(second, "C")])
        self.assertTrue(game.state.cards[second.object_id].tapped)
        self.replay(game)
        game, source, model = self.pair_scene(825015, "Mutavault")
        self.pair_enter(game, source, reserve={"C": 1})
        self.pair_target(game, model)
        self.assertIsNone(self.resolve(game))
        land, other = self.pair_tokens(game)
        ability, = [a for a in game.engine._activated_abilities(land) if a.cost_text == "{1}"]
        self.priority(game, "A")
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": f"activate:{land.ref}:{ability.ability_id}", "pay": "manual", "payment": {"C": 1},
        })
        self.assertIsNone(self.resolve(game))
        self.assertNotIn("creature", game.engine._effective_type_parts(game.state.cards[other.object_id])[0])
        self.attack(game, [(land, "D")])
        self.assertTrue(game.state.cards[land.object_id].tapped)
        self.replay(game)

    def test_opposingcopy_haste_not_copiable(self):
        from quorune.haste import has_effective_haste

        game, source, model = self.pair_scene(825016)
        prior = self.copy_token(game, model)
        self.pair_enter(game, source)
        self.pair_target(game, model)
        self.assertIsNone(self.resolve(game))
        copies = [c for c in self.tokens(game, "A").values() if c.object_id != prior.object_id]
        self.assertEqual(2, len(copies))
        for copy in copies:
            self.assertTrue(has_effective_haste(game.engine, copy))
            self.assertNotIn("Haste", game.engine._copyable_characteristics(copy).get("keywords", ()))
        for card in (model, prior):
            self.assertFalse(has_effective_haste(game.engine, game.state.cards[card.object_id]))
        self.replay(game)
        later = self.copy_token(game, copies[0])
        self.assertFalse(has_effective_haste(game.engine, later))

    def test_opposingcopy_next_end_step_and_source_gone(self):
        from quorune.turn_step_owner import TURN_STEPS

        game, source, model = self.pair_scene(825017)
        bounce = self.add(game.engine, "Unsummon", seat="C", zone="hand")
        self.add(game.engine, "Cruel Celebrant")
        self.prepare(game, mana={"R": 2, "C": 4})
        game.state.players["C"].mana_pool.update({"U": 1})
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.phase, game.state.step = "ending", "end_step"
        game.state.phase_index = TURN_STEPS.index(("ending", "end_step"))
        game.engine._grant_priority("A")
        game.engine.pump()
        self.checkpoint(game)
        self.pair_enter(game, source, setup=False)
        self.pair_target(game, model)
        self.cast_for(game, "C", bounce, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        created = self.pair_tokens(game)
        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "upkeep")
        self.pair_tokens(game)
        self.pair_cleanup(game, source)
        self.settle(game)
        self.assertEqual([42, 38, 38, 38], [game.state.players[s].life for s in "ABCD"])
        self.assertTrue(all(game.state.cards[c.object_id].zone == "outside" for c in created))
        self.assertFalse(any(d.active for d in game.state.delayed_triggers))
        self.replay(game, load=True)

    def test_opposingcopy_stolen_gone_and_returned_tokens(self):
        game, source, model = self.pair_scene(825018)
        self.add(game.engine, "Doubling Season")
        theft = self.add(game.engine, "Word of Seizing", seat="B", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="C", zone="hand")
        blink = self.add(game.engine, "Momentary Blink", zone="hand")
        game.state.players["B"].mana_pool.update({"C": 3, "R": 2})
        game.state.players["C"].mana_pool.update({"U": 1})
        self.pair_enter(game, source, reserve={"W": 1, "C": 1})
        self.pair_target(game, model)
        self.assertIsNone(self.resolve(game))
        stolen, gone, blinked, survivor = self.pair_tokens(game, 4)
        for seat, spell, token in (("B", theft, stolen), ("C", bounce, gone), ("A", blink, blinked)):
            self.cast_for(game, seat, spell, [token.ref])
            self.assertIsNone(self.resolve(game))
        self.assertEqual({survivor.object_id}, set(self.tokens(game, "A")))
        self.pair_cleanup(game, source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({stolen.object_id}, set(self.tokens(game, "B")))
        self.assertTrue(all(game.state.cards[c.object_id].zone == "outside" for c in (gone, blinked, survivor)))
        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "upkeep")
        self.assertEqual({stolen.object_id}, set(self.tokens(game, "A")))
        self.pair_tokens(game, 1)
        self.replay(game)

    def test_opposingcopy_counter_or_copy_cleanup(self):
        for i, counter in enumerate((True, False)):
            game, source, model = self.pair_scene(825019 + i)
            response = self.add(game.engine, "Stifle" if counter else "Strionic Resonator",
                                zone="hand" if counter else "battlefield")
            lands = [self.add(game.engine, "Island", ref=f"land-{n}") for n in range(1 if counter else 2)]
            self.pair_enter(game, source)
            self.pair_target(game, model)
            self.assertIsNone(self.resolve(game))
            cleanup = self.pair_cleanup(game, source)
            self.priority(game, "A")
            for land in lands:
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                tap = next(row for row in actions if row.get("mana_ability") and land.ref in row["id"])
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": tap["id"], "pay": "auto"})
            if counter:
                self.cast_for(game, "A", response, [cleanup.ref])
            else:
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                row = next(a for a in actions if a["id"].startswith("activate:" + response.ref + ":"))
                scenario.accepted_action(self, game.act, "pilot:A", {
                    "action_id": row["id"], "targets": [cleanup.ref], "pay": "auto",
                })
                self.resolve_top(game)
                self.assertEqual(2, len(game.state.stack))
                self.resolve_top(game)
                self.assertFalse(self.tokens(game, "A"))
            self.assertIsNone(self.resolve(game))
            self.assertEqual(2 if counter else 0, len(self.tokens(game, "A")))
            self.assertFalse(any(d.active for d in game.state.delayed_triggers))
            self.replay(game, load=True)

    def test_opposingcopy_token_authority_and_privacy(self):
        game, source, model = self.pair_scene(825021)
        private = self.add(game.engine, "Unsummon", seat="C", zone="hand", ref="pending-private")
        self.pair_enter(game, source)
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        for seat in "ABD":
            self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        command = {"action_id": "choose", "modes": ["mode_2"], "targets": [model.ref]}
        self.reject(game, command, "B")
        self.reject(game, {**command, "targets": [private.ref]})
        self.reject(game, {**command, "modes": ["mode_2", "mode_2"]})
        self.pair_target(game, model)
        self.reject(game, command)
        self.assertIsNone(self.resolve(game))
        self.pair_tokens(game)
        self.replay(game, load=True)

    def test_opposingcopy_token_pending_choice_recovery(self):
        game, source, aura = self.pair_scene(825022, "Pacifism", zone="hand")
        model = self.add(game.engine, "Grizzly Bears", seat="C")
        game.engine.move_card(aura.object_id, "battlefield", aura_target_ref=model.ref)
        self.pair_enter(game, source)
        live = game
        game = self.replay(game, load=True)
        decision = live.packet("pilot:A", full=True)["decision"]
        restored = game.packet("pilot:A", full=True)["decision"]
        self.assertTrue(decision["legal_actions"])
        self.assertEqual(decision["legal_actions"], restored["legal_actions"])
        self.assertNotEqual(decision["cap"], restored["cap"])
        hidden = live.state.cards[live.state.players["A"].zones["hand"][0]].ref
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            for session in (live, game):
                packet = session.packet(viewer, full=True)
                self.assertIsNone(packet["decision"])
                encoded = json.dumps(packet, sort_keys=True)
                self.assertNotIn(json.dumps(hidden), encoded)
                self.assertNotIn(json.dumps(decision["legal_actions"], sort_keys=True), encoded)
                self.assertNotIn(decision["cap"], encoded)
                self.assertNotIn(restored["cap"], encoded)
        self.pair_target(game, game.state.cards[aura.object_id])
        for chosen in (source, model):
            self.assertEqual("aura.entry", self.resolve(game).kind)
            live = game
            game = self.replay(game, load=True)
            decision = live.packet("pilot:A", full=True)["decision"]
            restored = game.packet("pilot:A", full=True)["decision"]
            self.assertTrue(decision["legal_actions"])
            self.assertEqual(decision["legal_actions"], restored["legal_actions"])
            self.assertNotEqual(decision["cap"], restored["cap"])
            hidden = live.state.cards[live.state.players["A"].zones["hand"][0]].ref
            for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                for session in (live, game):
                    packet = session.packet(viewer, full=True)
                    self.assertIsNone(packet["decision"])
                    encoded = json.dumps(packet, sort_keys=True)
                    self.assertNotIn(json.dumps(hidden), encoded)
                    self.assertNotIn(json.dumps(decision["legal_actions"], sort_keys=True), encoded)
                    self.assertNotIn(decision["cap"], encoded)
                    self.assertNotIn(restored["cap"], encoded)
            self.assertFalse(self.tokens(game, "A"))
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "aura_target": chosen.ref})
        self.assertIsNone(self.resolve(game))
        self.assertEqual({model.object_id, source.object_id}, {c.attached_to for c in self.pair_tokens(game)})
        self.replay(game)

    def test_opposingcopy_token_rollback_and_replay(self):
        from quorune.errors import GameRuleError
        from quorune.token_creation import grant_haste_to_created_tokens

        game, source, model = self.pair_scene(825023)
        self.pair_enter(game, source)
        self.pair_target(game, model)
        observed = []

        def fail_after_grant(host, context, cards, **kwargs):
            grant_haste_to_created_tokens(host, context, cards, **kwargs)
            observed.extend(card.object_id for card in cards)
            raise GameRuleError("Failure after both haste grants")

        with patch("quorune.token_creation.grant_haste_to_created_tokens", fail_after_grant):
            for _ in range(8):
                before = authoritative_state_hash(game.state), len(game.commands)
                principal, = game.pending_principals()
                result = game.act(principal, {"action_id": "pass"})
                if not result.ok:
                    self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))
                    break
            else:
                self.fail("Expected a rejected token batch")
        self.assertEqual(2, len(observed))
        self.assertFalse(self.tokens(game, "A"))
        self.assertFalse(any(d.active for d in game.state.delayed_triggers))
        scenario.accepted_action(self, game.act, principal, {"action_id": "pass"})
        self.assertEqual(set(observed), {c.object_id for c in self.pair_tokens(game)})
        self.replay(game, load=True)
