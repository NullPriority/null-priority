"""Public exile sets return only their sealed original incarnations once."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
import test_next_player_untap_restrictions as untap_fixture
from quorune.attachments import attach_objects
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.linked_exile_return_model import LINKED_PUBLIC_SET_END_STEP_VERSION
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from test_controller_creature_keyword_absence import register_card


class OpponentGraveyardExileCastCompilerTests(unittest.TestCase):
    def test_graveyard_exile_pool_requires_full_scope_and_skips_empty_delayed_set(self):
        from types import SimpleNamespace
        from test_granted_skulk import record
        from quorune.rules.opponents_graveyards_exile_cast import (
            CAPABILITY, DELAYED_MARKER, RETURN_OPERATION, check_exile_pool_end_step,
        )

        body = ("Exile all opponents' graveyards. You may cast spells from among those cards this turn, "
                "and mana of any type can be spent to cast them. At the beginning of the next end step, "
                "if any of those cards remain exiled, return them to their owners' graveyards.")
        registry = load_default_capability_registry()

        def compile_text(text):
            row = replace(record(text, "Sorcery"), name="Synthetic Test Card")
            return compile_oracle_card(row, capability_registry=registry, capability_profile="commander_review")

        complete = body + "\nExile Synthetic Test Card."
        ir = compile_text(complete)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertTrue(any(CAPABILITY in node.capability_dependencies for node in ir.faces[0].nodes))
        for mutated in (
            complete.replace("all opponents' graveyards", "target player's graveyard"),
            complete.replace("cast spells", "play cards"),
            complete.replace("owners' graveyards", "owners' hands"),
            complete.replace("next end step", "your next end step"),
        ):
            with self.subTest(mutated=mutated):
                self.assertNotEqual("exact", compile_text(mutated).status)

        dynamic = {"op": RETURN_OPERATION, "schema_version": 1, "objects": [
            {"object_id": "one", "ref": "ref-one", "logical_object_id": "one@1"},
        ]}
        trigger = SimpleNamespace(condition={DELAYED_MARKER: 1}, once=True, referred_object_ids=["one"],
                                  stack_template={"context":{"dynamic_effects":[dynamic]}})
        state = SimpleNamespace(cards={})
        self.assertIsNone(check_exile_pool_end_step(state, trigger, {"phase":"combat","step":"beginning_combat"}))
        self.assertFalse(check_exile_pool_end_step(state, trigger, {"phase":"ending","step":"end_step"}))
        trigger.referred_object_ids = ["wrong"]
        with self.assertRaisesRegex(ValueError, "original linked set"):
            check_exile_pool_end_step(state, trigger, {"phase":"ending","step":"end_step"})


class DelayedPublicExileReturnSetTests(InheritedNativeFixture, unittest.TestCase):
    playing = untap_fixture.NextPlayerUntapRestrictionTests.playing

    setUpClass = native_database_setup(
        filename="delayed-public-exile-return-sets.sqlite3",
        sources=("delayed-public-exile-return-sets-cards.json",),
        deck_name="Original delayed return objects",
    )

    def test_actual_mnemonic_betrayal_casts_the_linked_spell_and_returns_only_uncast_originals(self):
        game = self.playing(60374021)
        source = self.add(game.engine, "Mnemonic Betrayal", zone="hand")
        paid = self.add(game.engine, "Lightning Bolt", zone="graveyard", seat="B", ref="mnemonic-red-spell")
        held = self.add(game.engine, "Grizzly Bears", zone="graveyard", seat="C", ref="mnemonic-held-card")
        land = self.add(game.engine, "Plains", zone="graveyard", seat="D", ref="mnemonic-land")
        own = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="mnemonic-own")
        unexpected = self.add(game.engine, "Lightning Bolt", zone="exile", seat="D", ref="mnemonic-outside-pool")
        for item in (source, paid):
            self.assert_closed(game, item)
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, mana={"U": 3, "B": 1, "C": 1})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("exile", "exile", "exile", "exile", "graveyard"),
                         tuple(self.current(game, item).zone for item in (source, paid, held, land, own)))
        delayed, = (row for row in game.state.delayed_triggers if row.active)
        self.assertEqual({paid.object_id, held.object_id, land.object_id}, set(delayed.referred_object_ids))
        game = self.replay(game, load=True)
        self.priority(game,"A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        ids = {row["id"] for row in actions}
        self.assertIn("cast:" + paid.ref, ids)
        self.assertNotIn("play-land:" + land.ref, ids)
        self.assertNotIn("cast:" + unexpected.ref, ids)
        before = authoritative_state_hash(game.state)
        request = {"action_id":"cast:" + paid.ref,"targets":["D"],"pay":"auto"}
        self.assertFalse(game.act("pilot:B",request).ok)
        self.assertEqual(before,authoritative_state_hash(game.state))
        self.assertEqual(0,game.state.players["A"].mana_pool["R"])
        cast = scenario.accepted_action(self, game.act, "pilot:A",request)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard",self.current(game,paid).zone)
        self.assertIn(paid.object_id,game.state.players["B"].zones["graveyard"])
        self.until(game,lambda current: current.state.step=="end_step" and
                   any(item.label=="Return the remaining exiled graveyard cards" for item in current.state.stack))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("graveyard","graveyard","exile","exile"),
                         tuple(self.current(game,item).zone for item in (held,land,unexpected,source)))
        self.assertIn(held.object_id,game.state.players["C"].zones["graveyard"])
        self.assertIn(land.object_id,game.state.players["D"].zones["graveyard"])
        self.replay(game,load=True)

    def test_two_complete_originals_keep_fixed_separate_public_selection_and_locked_delay(self):
        for name, selector, targeted in (("Ghostway", "$controller", False), ("Sudden Disappearance", "$target.0", True)):
            with self.subTest(name=name):
                admitted, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
                card = self.db.lookup(name, fuzzy=False)
                program, = semantics.programs_for_oracle(card.oracle_id)
                exile, followup = program.effects
                self.assertEqual(("exile", "return"), (exile["phase"], followup["phase"]))
                self.assertEqual((selector, LINKED_PUBLIC_SET_END_STEP_VERSION, "next_end_step", "owner"),
                                 (exile["cards"], exile["spec"]["schema_version"], followup["spec"]["timing"],
                                  followup["spec"]["controller"]))
                self.assertEqual(exile["binding_id"], followup["binding_id"])
                self.assertEqual(exile["spec"], followup["spec"])
                self.assertEqual(targeted, program.target_schema is not None)
                forged = {**exile, "cards": "$active"}
                self.assertFalse(bind_semantic_program_runtime(
                    replace(program, effects=[forged, followup]), capability_registry=self.registry,
                    profile="commander_review",
                )["strict"])
                changed = replace(card, oracle_text=card.oracle_text.replace("the next end step", "your next end step"))
                self.assertNotEqual("exact", compile_oracle_card(
                    changed, capability_registry=self.registry, capability_profile="commander_review",
                ).status)

    def current(self, game, card):
        return game.state.cards[card.object_id]

    def return_trigger(self, game, seat):
        self.until(game, lambda current: current.state.active_player == seat and current.state.step == "end_step"
                   and any(item.label == "Return linked exiled objects" for item in current.state.stack))
        trigger, = (item for item in game.state.stack if item.label == "Return linked exiled objects")
        return trigger

    def test_actual_ghostway_returns_a_borrowed_card_to_its_owner_and_omits_departed_cards_and_tokens(self):
        game = self.playing(60374001)
        spell = self.add(game.engine, "Ghostway", zone="hand")
        raise_alarm = self.add(game.engine, "Raise the Alarm", zone="hand")
        donate = self.add(game.engine, "Donate", seat="B", zone="hand")
        pull = self.add(game.engine, "Pull from Eternity", seat="B", zone="hand")
        borrowed = self.add(game.engine, "Grizzly Bears", seat="B", ref="ghostway-owner-b")
        own = self.add(game.engine, "Slippery Bogle", ref="ghostway-own-hexproof")
        other = self.add(game.engine, "Grizzly Bears", seat="C", ref="ghostway-other-seat")
        artifact = self.add(game.engine, "Sol Ring")
        for card in (spell, raise_alarm, donate, pull, own):
            self.assert_closed(game, card)
        self.prepare(game, active="B", actor="B", mana={"C": 2, "U": 1, "W": 1})
        game.state.players["A"].mana_pool.update({"C": 3, "W": 2})
        self.checkpoint(game)
        self.cast_for(game, "B", donate, ["A", borrowed.ref], reserve={"W": 1})
        self.resolve_top(game)
        self.assertEqual(("A", "B"), (self.current(game, borrowed).controller, self.current(game, borrowed).owner))
        self.cast_for(game, "A", raise_alarm, reserve={"C": 2, "W": 1})
        self.resolve_top(game)
        tokens = {card.object_id for card in game.state.cards.values() if card.is_token and card.controller == "A"}
        self.assertEqual(2, len(tokens))
        self.cast_for(game, "A", spell)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["exile", "exile", "battlefield", "battlefield"],
                         [self.current(game, card).zone for card in (borrowed, own, other, artifact)])
        delayed, = (entry for entry in game.state.delayed_triggers if entry.active)
        self.assertEqual({borrowed.object_id, own.object_id}, set(delayed.referred_object_ids))
        self.assertTrue(tokens.isdisjoint(delayed.referred_object_ids))
        self.cast_for(game, "B", pull, [self.current(game, own).ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", self.current(game, own).zone)
        old = self.current(game, borrowed).logical_object_id
        game = self.replay(game, load=True)
        self.assertEqual("A", self.return_trigger(game, "B").controller)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("battlefield", "B"), (self.current(game, borrowed).zone, self.current(game, borrowed).controller))
        self.assertNotEqual(old, self.current(game, borrowed).logical_object_id)
        self.assertEqual("graveyard", self.current(game, own).zone)
        self.assertTrue(tokens.isdisjoint(game.state.players["A"].zones["battlefield"]))
        self.replay(game, load=True)

    def test_actual_sudden_disappearance_keeps_the_artifact_land_and_waits_for_the_aura_owners_choice(self):
        game = self.playing(60374002)
        spell = self.add(game.engine, "Sudden Disappearance", zone="hand")
        aura = self.add(game.engine, "Rancor", seat="B")
        land = self.add(game.engine, "Darksteel Citadel", seat="B")
        creature = self.add(game.engine, "Grizzly Bears", seat="B", ref="disappearance-original-creature")
        ring = self.add(game.engine, "Sol Ring", seat="B")
        a = self.add(game.engine, "Grizzly Bears", seat="C", ref="disappearance-aura-new-target")
        self.add(game.engine, "Grizzly Bears", seat="D", ref="disappearance-aura-other-target")
        attach_objects(game.state.cards, aura, creature, source_timestamp=aura.zone_timestamp, players=game.state.players)
        scenario.prepare_checkpoint(self, game, spell, aura, mana={"C": 5, "W": 1})
        self.cast_for(game, "A", spell, ["B"])
        self.assertIsNone(self.resolve(game))
        returned = (aura, creature, ring)
        self.assertEqual(["exile"] * 3, [self.current(game, piece).zone for piece in returned])
        self.assertEqual("battlefield", self.current(game, land).zone)
        self.return_trigger(game, "A")
        pending = self.resolve(game)
        self.assertEqual(("aura.entry", ["B"]), (pending.kind, pending.actors))
        self.assertEqual(["exile"] * 3, [self.current(game, piece).zone for piece in returned])
        before = authoritative_state_hash(game.state)
        legal = {"action_id": "choose", "aura_target": a.ref}
        self.assertFalse(game.act("pilot:A", legal).ok)
        self.assertFalse(game.act("pilot:B", {**legal, "aura_target": creature.ref}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        choice = scenario.accepted_action(self, game.act, "pilot:B", legal)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([("battlefield", "B")] * 3,
                         [(self.current(game, piece).zone, self.current(game, piece).controller) for piece in returned])
        self.assertEqual(a.object_id, self.current(game, aura).attached_to)
        self.replay(game, load=True)

    def test_actual_empty_ghostway_stages_one_end_step_ability_and_countering_it_consumes_it(self):
        game = self.playing(60374003)
        spell = self.add(game.engine, "Ghostway", zone="hand")
        counter = self.add(game.engine, "Stifle", seat="B", zone="hand")
        self.assert_closed(game, spell)
        self.assert_closed(game, counter)
        self.prepare(game, mana={"C": 2, "W": 1})
        self.add(game.engine, "Island", seat="B")
        self.checkpoint(game)
        self.cast_for(game, "A", spell)
        self.assertIsNone(self.resolve(game))
        delayed, = (entry for entry in game.state.delayed_triggers if entry.active)
        self.assertEqual([], delayed.referred_object_ids)
        trigger = self.return_trigger(game, "A")
        self.cast_for(game, "B", counter, [trigger.ref])
        self.assertIsNone(self.resolve(game))
        self.assertFalse(any(entry.active for entry in game.state.delayed_triggers))
        self.replay(game, load=True)

    def test_actual_stifled_sudden_return_keeps_the_objects_exiled_on_later_end_steps(self):
        game = self.playing(60374004)
        spell = self.add(game.engine, "Sudden Disappearance", zone="hand")
        counter = self.add(game.engine, "Stifle", seat="B", zone="hand")
        ring = self.add(game.engine, "Sol Ring", seat="B")
        self.add(game.engine, "Island", seat="B")
        scenario.prepare_checkpoint(self, game, spell, counter, mana={"C": 5, "W": 1})
        self.cast_for(game, "A", spell, ["B"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", self.current(game, ring).zone)
        anchor = self.current(game, ring).logical_object_id
        trigger = self.return_trigger(game, "A")
        self.cast_for(game, "B", counter, [trigger.ref])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda current: current.state.active_player == "B" and current.state.step == "end_step")
        self.assertEqual(("exile", anchor), (self.current(game, ring).zone, self.current(game, ring).logical_object_id))
        self.assertFalse(any(entry.active for entry in game.state.delayed_triggers))
        self.assertFalse(any(item.label == "Return linked exiled objects" for item in game.state.stack))
        self.replay(game, load=True)


class RandomHandExileFixture(InheritedNativeFixture):
    """Use the configured catalog and ordinary native session registration."""

    name = "Planeswalker's Mischief"
    oracle_id = "78e87805-19e3-415b-ad0b-3275183d7297"
    text = (
        "{3}{U}: Target opponent reveals a card at random from their hand. If it's an instant or sorcery card, "
        "exile it. You may cast it without paying its mana cost for as long as it remains exiled. At the beginning "
        "of the next end step, if you haven't cast it, return it to its owner's hand. Activate only as a sorcery."
    )

    @classmethod
    def setUpClass(cls):
        from common import DB_PATH
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db = CardDatabase(DB_PATH)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Random hand", [DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                                                  DeckEntry("Plains", 30)], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def scene(self, *names, seed=7020001, mana=None, active="A", tapped=False, permanents=()):
        game = self.session(seed)
        for oid in tuple(game.state.players["B"].zones["hand"]):
            game.engine.move_card(oid, "library", log=False)
        source = self.add(game.engine, self.name, ref="public-enchantment")
        source.tapped = tapped
        hand = [self.add(game.engine, name, zone="hand", seat="B", ref=f"private-hand-{i}")
                for i, name in enumerate(names)]
        for i, (name, seat) in enumerate(permanents):
            self.add(game.engine, name, seat=seat, ref=f"support-{i}")
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, source, active=active, mana={"C": 3, "U": 1} if mana is None else mana)
        return game, source, hand

    def actions(self, game, seat="A"):
        self.priority(game, seat)
        return game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]

    def activation(self, game, source):
        offer, = [a for a in self.actions(game) if a["id"].startswith("activate:" + source.ref + ":")]
        return {"action_id": offer["id"], "targets": ["B"], "pay": "auto"}

    def activate(self, game, source):
        scenario.accepted_action(self, game.act, "pilot:A", self.activation(game, source))
        self.assertEqual("activated_ability", game.state.stack[-1].kind)
        return game.state.stack[-1]

    def settled(self, name="Lightning Bolt", **kwargs):
        game, source, (card,) = self.scene(name, **kwargs)
        self.activate(game, source)
        self.assertIsNone(self.resolve(game))
        return game, source, game.state.cards[card.object_id]

    def copy_activation(self, game, item, seat="C", target="B"):
        return game.engine._copy_stack_item(controller=seat, target=item, targets=[target],
                                            target_groups={}, reason="Copy activated ability")

    def end_trigger(self, game):
        from quorune.rules.random_hand_exile_cast import RETURN_LABEL

        self.until(game, lambda g: g.state.step == "end_step" and any(t.label == RETURN_LABEL for t in g.state.stack))
        return next(t for t in game.state.stack if t.label == RETURN_LABEL)

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    @staticmethod
    def reveals(game):
        return [event for event in game.state.events if event.code == "card.reveal"]

    def replacement_choices(self, source, card):
        from unittest.mock import patch
        from quorune.semantic_runtime import zone_replacements as replacements

        original = replacements.collect_zone_change_replacement_effects
        handler = replacements.ZoneDestinationReplacementHandler()
        effects = []
        for destination in ("graveyard", "library"):
            descriptor = {
                "handler_id": handler.handler_id, "schema_version": handler.schema_version, "event": handler.event,
                "condition": {"destination": "exile", "object_kind": "card", "owner_relation": "opponent"},
                "destination": destination, "counters": {},
            }
            effect = handler.source_replacement_effect(
                descriptor, source_ref=source.ref, source_controller="A", component_id=destination,
            )
            effects.append(replace(effect, conditions={**effect.conditions, "object_ref": {"eq": card.ref}}))

        def collect(host, **scope):
            return (*original(host, **scope), *effects)

        return patch.object(replacements, "collect_zone_change_replacement_effects", side_effect=collect), effects


class RandomHandExileCastTests(RandomHandExileFixture, unittest.TestCase):
    def parsed(self, text):
        from quorune.compiler.activated_costs import parse_compiled_activation_line
        from quorune.rules.random_hand_exile_cast import template

        abilities, _ = parse_compiled_activation_line(text, card_name="Enchantment", keywords=())
        return template(abilities[0], source_line=text) if len(abilities) == 1 else None

    def test_randomexile_original_source_and_rulings(self):
        card = self.db.by_oracle_id(self.oracle_id)
        self.assertEqual((self.name, "{2}{U}", "Enchantment", self.text, "normal"),
                         (card.name, card.mana_cost, card.type_line, card.oracle_text, card.layout))
        self.assertFalse(card.faces)
        self.assertEqual({
            "If Planeswalker’s Mischief leaves the battlefield, any cards it exiled are still under the effect "
            "of the ability and can be cast (and if they are not cast, they are returned to the owner’s hand).",
            "When cast, the card goes to its owner’s graveyard after it resolves.",
            "If the opponent has no cards in hand, then the ability does nothing.",
        }, {r.comment for r in self.db.rulings(card)})
        self.assertIsNotNone(self.parsed(self.text))
        code = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", code.status, code.material_residuals)
        node, = code.faces[0].nodes
        self.assertEqual(self.text, node.text)
        self.assertEqual((0, len(self.text)), (node.span.start, node.span.end))
        self.assertIn("delay", node.effects[0])
        self.assertEqual("next_end_step", node.effects[0]["delay"]["when"])

    def reject_variants(self, variants):
        self.assertIsNotNone(self.parsed(self.text))
        for old, new in variants:
            with self.subTest(change=new):
                changed = self.text.replace(old, new)
                self.assertNotEqual(self.text, changed)
                self.assertIsNone(self.parsed(changed))

    def test_randomexile_reject_changed_clause_order_and_duration(self):
        first, second, _ = self.text.split(": ")[1].split(". ", 2)
        self.reject_variants(((first + ". " + second, second + ". " + first),
                              ("for as long as it remains exiled", "this turn"),
                              ("next end step", "next upkeep"), ("their hand", "their library"),
                              ("if you haven't cast it, ", ""), ("reveals", "discards")))

    def test_randomexile_reject_wrong_target_or_price(self):
        from quorune.compiler.activated_costs import parse_compiled_activation_line, activated_ability_cost
        from quorune.rules.random_hand_exile_cast import CAPABILITY, activation_gate

        _, effects, schema, mechanics = self.parsed(self.text)
        abilities, _ = parse_compiled_activation_line(self.text, card_name="Enchantment", keywords=())
        cost = activated_ability_cost(abilities[0])
        args = dict(effects=effects, target_schema=schema, mechanics=mechanics, active_zone="battlefield",
                    cost_schema=cost, capability_registry=None, capability_profile="commander_review")
        self.assertIn("capability:" + CAPABILITY, activation_gate(**args).blockers)
        for mutation in ({"target_schema": {**schema, "count": True}},
                         {"cost_schema": {**cost, "tap_source": True}},
                         {"active_zone": "hand"}, {"effects": [{**effects[0], "delay": {}}]}):
            gate = activation_gate(**{**args, **mutation, "capability_registry": self.registry})
            self.assertEqual(("capability:" + CAPABILITY,), gate.blockers)
        self.reject_variants((("opponent", "player"), ("{3}{U}", "{3}{R}"), ("{3}{U}", "{3}{U}, {T}"),
                              ("You may", "They may"), (" Activate only as a sorcery.", ""),
                              ("without paying its mana cost", "by paying {1}")))

    def test_randomexile_main_phase_priority_and_stack(self):
        game, source, _ = self.scene(mana={"C": 6, "U": 2})
        command = self.activation(game, source)
        self.reject(game, "C", command)
        self.activate(game, source)
        self.reject(game, "A", command)
        other, _, _ = self.scene(active="C")
        self.reject(other, "A", command)

    def test_randomexile_no_tap_and_repeat_activation(self):
        game, source, _ = self.scene("Plains", mana={"C": 6, "U": 2}, tapped=True)
        for remaining in (1, 0):
            self.activate(game, source)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(remaining, game.state.players["A"].mana_pool["U"])
            self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(2, len(self.reveals(game)))

    def test_randomexile_activation_taxes_and_denial(self):
        game, source, _ = self.scene(mana={"C": 5, "U": 1}, permanents=(("Suppression Field", "C"),))
        command = self.activation(game, source)
        self.activate(game, source)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        denied, _, _ = self.scene(permanents=(("Suppression Field", "C"),))
        self.reject(denied, "A", command)
        empty, _, _ = self.scene(mana={})
        self.reject(empty, "A", command)

    def test_randomexile_only_opponents_and_team_resolution(self):
        from unittest.mock import patch
        from quorune.team import TeamLedger

        game, source, _ = self.scene("Plains")
        command = self.activation(game, source)
        for targets in ([], ["A"], ["spectator"], ["B", "C"]):
            self.reject(game, "A", {**command, "targets": targets})
        self.activate(game, source)
        with patch.object(TeamLedger, "read", return_value=TeamLedger(alliances=(("A", "B"), ("C", "D")))):
            self.assertIsNone(self.resolve(game))
        self.assertFalse(self.reveals(game))

    def test_randomexile_hexproof_departed_target_no_random(self):
        from unittest.mock import patch

        for departure in (True, False):
            game, source, _ = self.scene("Lightning Bolt")
            self.activate(game, source)
            if departure:
                self.priority(game, "B")
                scenario.accepted_action(self, game.act, "pilot:B", {
                    "action_id": "concede", "choices": {"confirm_concede": True},
                })
                self.assertFalse(game.state.players["B"].in_game)
            else:
                self.add(game.engine, "Leyline of Sanctity", seat="B")
            with patch("quorune.semantic_runtime.random_hand_look.Random", side_effect=AssertionError):
                self.assertIsNone(self.resolve(game))
            self.assertFalse(self.reveals(game))
            self.assertFalse(game.state.delayed_triggers)

    def test_randomexile_countered_ability_has_no_effect(self):
        game, source, _ = self.scene("Lightning Bolt", permanents=(("Island", "C"),))
        counter = self.add(game.engine, "Stifle", zone="hand", seat="C")
        item = self.activate(game, source)
        self.cast(game, "C", counter, [item.ref])
        self.assertIsNone(self.resolve(game))
        self.assertFalse(self.reveals(game))
        self.assertFalse(game.state.delayed_triggers)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))

    def test_randomexile_empty_hand_then_draw_before_resolution(self):
        game, source, _ = self.scene(mana={"C": 6, "U": 2})
        self.activate(game, source)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(self.reveals(game))
        self.activate(game, source)
        drawn = game.state.players["B"].zones["library"][-1]
        game.engine.move_card(drawn, "hand", reason="Draw in response")
        self.assertIsNone(self.resolve(game))
        event, = self.reveals(game)
        self.assertEqual(game.state.cards[drawn].ref, event.details["object"])

    def test_randomexile_only_card_or_multiple(self):
        from random import Random
        from types import SimpleNamespace
        from quorune.semantic_runtime.random_hand_look import RevealRandomHandCardIntent, _random_hand_card
        from quorune.semantic_runtime.context import SemanticSourceContext

        for size in (1, 2, 7):
            hand = tuple(str(i) for i in range(size))
            cards = {i: SimpleNamespace(zone="hand", owner="B", ref=i) for i in hand}
            for seed in range(12):
                host = SimpleNamespace(state=SimpleNamespace(cards=cards, config=SimpleNamespace(seed=seed),
                                                              revision=8, event_sequence=17))
                for stack in ("S1", "S2"):
                    intent = RevealRandomHandCardIntent("A", "B", "test", SemanticSourceContext(stack))
                    expected = Random(f"{seed}|random-hand-reveal-v1|{stack}|8|17|A|B").choice(hand)
                    self.assertEqual(expected, _random_hand_card(host, intent, hand).ref)

    def test_randomexile_deterministic_replay_after_response(self):
        game, source, (first, second) = self.scene("Lightning Bolt", "Lightning Bolt", seed=7020002,
                                                  permanents=(("Mountain", "B"),))
        self.activate(game, source)
        self.cast(game, "B", first, ["D"])
        self.assertIsNone(self.resolve(game))
        replayed = self.replay(game, load=True)
        self.assertEqual("exile", replayed.state.cards[second.object_id].zone)
        self.assertEqual("graveyard", replayed.state.cards[first.object_id].zone)

    def test_randomexile_public_nonspell_stays_in_hand(self):
        game, _, card = self.settled("Grizzly Bears")
        self.assertEqual("hand", card.zone)
        reveal, = self.reveals(game)
        self.assertEqual(("B", card.ref, card.printed_name), (reveal.actor, reveal.details["object"], reveal.details["card"]))
        self.assertFalse(game.state.delayed_triggers)

    def test_randomexile_instant_sorcery_and_split_type(self):
        for name in ("Lightning Bolt", "Divination", "Fire // Ice"):
            with self.subTest(name=name):
                game, _, card = self.settled(name)
                self.assertEqual("exile", card.zone)
                self.assertEqual(1, len(game.state.delayed_triggers))

    def test_randomexile_face_policy_and_reveal_observers(self):
        for name in ("Brazen Borrower // Petty Theft", "Bala Ged Recovery // Bala Ged Sanctuary"):
            game, _, card = self.settled(name)
            self.assertEqual("hand" if name.startswith("Brazen") else "exile", card.zone)
            self.assertEqual(["B"], [e.actor for e in self.reveals(game)])

    def assert_public(self, game, hand):
        import json
        from quorune.projection import StateProjector

        event, = self.reveals(game)
        sibling = next(c for c in hand if c.ref != event.details["object"])
        projector = StateProjector(self.db, game.state)
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "analyst", "arbiter", "spectator"):
            rows = [r for r in projector._events(principal, 0) if r["c"] == "card.reveal"]
            self.assertEqual(1, len(rows))
            self.assertIn(event.details["card"], json.dumps(rows))
            self.assertNotIn("index", json.dumps(rows))
            if principal in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
                self.assertNotIn(sibling.ref, json.dumps(game.packet(principal, full=True)))

    def test_randomexile_principal_packets_after_reveal(self):
        game, source, hand = self.scene("Grizzly Bears", "Sol Ring")
        self.assertFalse(self.reveals(game))
        self.activate(game, source)
        self.assertIsNone(self.resolve(game))
        self.assert_public(game, hand)

    def test_randomexile_replay_and_reconnect_concealed_siblings(self):
        game, source, hand = self.scene("Lightning Bolt", "Grizzly Bears")
        self.activate(game, source)
        self.assertIsNone(self.resolve(game))
        self.assert_public(self.replay(game, load=True), hand)

    def test_randomexile_commit_exact_public_exile(self):
        from quorune.rules.random_hand_exile_cast import current_permission

        game, source, (card,) = self.scene("Lightning Bolt")
        old = card.logical_object_id
        self.activate(game, source)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[card.object_id]
        self.assertNotEqual(old, current.logical_object_id)
        self.assertFalse(current.face_down)
        self.assertEqual(current.logical_object_id, current_permission(game.state, "A", current)["random_hand_exile_identity"])
        codes = [e.code for e in game.state.events]
        self.assertLess(codes.index("card.reveal"), codes.index("trigger.delayed.created"))

    def test_randomexile_redirect_or_prevent_exile(self):
        game, source, (card,) = self.scene("Lightning Bolt")
        choices, effects = self.replacement_choices(source, card)
        with choices:
            self.activate(game, source)
            decision = self.resolve(game)
            self.assertEqual(("replacement.order", ["B"]), (decision.kind, decision.actors))
            self.assertFalse(game.state.delayed_triggers)
            game = self.replay(game, load=True)
            command = {"action_id": "choose", "replacement": effects[0].effect_id}
            scenario.accepted_action(self, game.act, "pilot:B", command)
            self.assertIsNone(self.resolve(game))
            self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
            self.assertEqual(1, len(self.reveals(game)))
            self.assertFalse(game.state.delayed_triggers)

    def test_randomexile_no_grant_after_departure(self):
        from quorune.rules.random_hand_exile_cast import current_permission

        game, _, card = self.settled()
        self.assertIsNotNone(current_permission(game.state, "A", card))
        game.engine.move_card(card.object_id, "hand", reason="Leave exile")
        self.assertIsNone(current_permission(game.state, "A", card))

    def test_randomexile_next_actual_end_step_and_skip(self):
        from quorune.rules.random_hand_exile_cast import check_end_step

        game, _, _ = self.settled()
        trigger, = game.state.delayed_triggers
        for phase, step in (("ending", "cleanup"), ("beginning", "upkeep"), ("postcombat_main", "main")):
            self.assertIsNone(check_end_step(game.state, trigger, {"phase": phase, "step": step}))
        self.assertTrue(check_end_step(game.state, trigger, {"phase": "ending", "step": "end_step"}))
        self.end_trigger(game)
        self.assertFalse(game.state.delayed_triggers[0].active)

    def test_randomexile_copied_during_end_step(self):
        from quorune.turn_step_owner import TURN_STEPS

        game, source, _ = self.scene("Lightning Bolt")
        item = self.activate(game, source)
        game.state.phase, game.state.step = "ending", "end_step"
        game.state.phase_index = TURN_STEPS.index(("ending", "end_step"))
        self.copy_activation(game, item)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.delayed_triggers[0].active)
        self.assertEqual("C", self.end_trigger(game).controller)
        self.assertEqual("B", game.state.active_player)

    def test_randomexile_extra_end_steps_and_apnap(self):
        game, source, _ = self.scene("Lightning Bolt", "Lightning Bolt")
        self.copy_activation(game, self.activate(game, source))
        self.assertIsNone(self.resolve(game))
        first = self.end_trigger(game)
        game.engine.turn_steps.schedule_additional_end_step("A", source_ref=first.ref)
        self.assertEqual(["A", "C"], [t.controller for t in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertFalse(any(t.active for t in game.state.delayed_triggers))
        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "end_step")
        self.assertFalse(game.state.stack)

    def test_randomexile_uncast_returns_to_owner(self):
        game, _, card = self.settled()
        self.end_trigger(game)
        self.assertIsNone(self.resolve(game))
        self.assertIn(card.object_id, game.state.players["B"].zones["hand"])
        self.assertNotIn(card.object_id, game.state.players["A"].zones["hand"])

    def test_randomexile_cast_during_response_rechecks(self):
        game, _, card = self.settled()
        self.end_trigger(game)
        self.cast(game, "A", card, ["C"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        self.assertEqual(37, game.state.players["C"].life)

    def test_randomexile_intervening_if_missing_or_reexiled(self):
        game, _, card = self.settled()
        game.engine.move_card(card.object_id, "hand", reason="Remove from exile")
        game.engine.move_card(card.object_id, "exile", reason="New exile")
        self.end_trigger(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[card.object_id].zone)

    def test_randomexile_production_binding_and_child_withdrawal(self):
        from quorune.rules.random_hand_exile_cast import OPERATION, RETURN_OPERATION

        report, registry = register_card(self.db, self.registry, self.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = registry.programs_for_oracle(self.oracle_id, event="activate")
        effect, = program.effects
        self.assertEqual((OPERATION, RETURN_OPERATION), (effect["op"], effect["delay"]["op"]))
        for mutant in (replace(program, effects=[{k: v for k, v in effect.items() if k != "delay"}]),
                       replace(program, handlers=()), replace(program, cost_schema=None)):
            result = bind_semantic_program_runtime(mutant, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(result["strict"])
            self.assertTrue(result["blockers"])

    def test_randomexile_dependency_demotion_and_sibling_control(self):
        from quorune.rules.random_hand_exile_cast import DEPENDENCIES

        for dep in DEPENDENCIES:
            with self.subTest(dep=dep):
                self.assert_shared_capability_required(self.oracle_id, dep)
        sibling, _ = register_card(self.db, self.registry, "Urza's Bauble")
        self.assertTrue(sibling["strict_capability_ready"], sibling["blockers"])

    def test_randomexile_recorded_pending_restart_and_replay(self):
        game, source, _ = self.scene("Lightning Bolt")
        self.activate(game, source)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        self.end_trigger(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.replay(game)
