import scenario_protocol_fixture as scenario
import native_database_fixture as native_fixture
from dataclasses import replace
import json
import unittest

from quorune.compiler.fixed_counter_trigger_nodes import fixed_counter_trigger_binding
from quorune.event_damage_source_model import EventDamageSourceReference
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from test_qualified_zone_event_queries import query_record
import test_compiled_reviewed_trigger_consumers as native
from native_database_fixture import native_database_teardown

MONOLITH_ID = "20932bca-52be-4288-9c7d-4154650c5ec9"


class VehicleSelfAttackCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def test_source_attack_mill_creature_tokens_requires_complete_current_binding(self):
        from unittest.mock import patch

        from common import DB_PATH
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.carddb import CardDatabase
        from quorune.rules.milled_creature_tokens import (
            MILLED_CREATURE_TOKEN_CAPABILITY, PUBLIC_CREATURE_TOKEN_CAPABILITY,
            MilledPublicCreatureTokens, milled_creature_token_node_capabilities,
        )
        from quorune.semantic_runtime.zone_move_intent import MillCardsIntent
        from test_controller_creature_keyword_absence import register_card

        db = self.enterContext(CardDatabase(DB_PATH))
        original = db.lookup("Necron Monolith", fuzzy=False)
        self.assertEqual(MONOLITH_ID, original.oracle_id)
        profile = "commander_review"

        def compile_record(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile=profile)

        ir = compile_record(original)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        keywords, attack, crew = ir.faces[0].nodes
        self.assertTrue({"combat.block.flying", "permanent.indestructible.ordinary"}
                        <= set(keywords.capability_dependencies))
        self.assertIn("activation.crew.fixed_power", crew.capability_dependencies)
        self.assertEqual(original.oracle_text.splitlines()[1], attack.text)
        self.assertEqual(attack.text, original.oracle_text[attack.span.start:attack.span.end])
        self.assertEqual(("creature.attacks", "battlefield"), (attack.event, attack.active_zone))
        self.assertEqual({"field": "card", "op": "eq", "value": "$source.ref"}, attack.event_condition)
        self.assertIsNone(attack.target_schema)
        effect, = attack.effects
        descriptor = MilledPublicCreatureTokens.from_effect(effect)
        self.assertEqual(descriptor.effect(), effect)
        self.assertEqual((3, "$controller"), (effect["count"], effect["player"]))
        self.assertNotIn(MILLED_CREATURE_TOKEN_CAPABILITY, attack.capability_dependencies)
        binding, semantics = register_card(db, self.registry, original.name)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertEqual(3, len(binding["ability_bindings"]))
        trigger, = [p for p in semantics.programs_for_oracle(MONOLITH_ID) if p.event == "creature.attacks"]
        self.assertIn(CURRENT_ABILITY_FRAGMENT_COVERAGE, trigger.coverage)
        required = {PUBLIC_CREATURE_TOKEN_CAPABILITY, "zone.mill.fixed", "zone.mill.committed_public_cards",
                    "zone.change.destination_replacement", "token.creation.fixed_definition"}
        self.assertTrue(required <= set(trigger.capability_dependencies))
        for key in sorted(required):
            with self.subTest(withdrawn=key):
                deps = tuple(value for value in trigger.capability_dependencies if value != key)
                stripped = replace(trigger, capability_dependencies=deps,
                                   capability_closure=self.registry.closure(deps, profile=profile).to_dict())
                report = bind_semantic_program_runtime(stripped, capability_registry=self.registry, profile=profile)
                self.assertFalse(report["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + key, report["blockers"])

        followup = effect["followup"]
        token = followup["token"]
        for changes in ({"count": True}, {"count": 4}, {"player": "B"}, {"scope": "all_active_players"},
                        {"followup": None},
                        {"followup": {**followup, "schema_version": True}},
                        {"followup": {**followup, "kind": "unknown"}},
                        {"followup": {**followup, "token": {**token, "tapped": True}}},
                        {"followup": {**followup, "token": {**token, "quantity": 2}}}):
            with self.subTest(changes=changes):
                self.assertFalse(milled_creature_token_node_capabilities(({**effect, **changes},), None))
        for change in ({"event_condition": None}, {"event": "damage.dealt"},
                       {"coverage": tuple(v for v in trigger.coverage if v != CURRENT_ABILITY_FRAGMENT_COVERAGE)},
                       {"effects": (*trigger.effects, *trigger.effects)}):
            report = bind_semantic_program_runtime(replace(trigger, **change),
                                                   capability_registry=self.registry, profile=profile)
            self.assertFalse(report["strict"], change)
        for invalid in ({"count": False}, {"count": 4}, {"player": "B"}, {"batch_players": ("A", "B")}):
            with self.assertRaises(ValueError):
                MillCardsIntent(**{**dict(actor="A", player="A", count=3, reason="attack", followup=descriptor),
                                   **invalid})
        # A separate live count includes older graveyard creatures. It cannot
        # substitute for the committed Mill result, even when both yield tokens.
        from quorune.characteristic_fragments import CharacteristicQuantityScope
        from quorune.query_effect_amount_model import PUBLIC_QUERY_AMOUNT_CAPABILITY, PublicQueryAmountSpec

        with self.subTest(neighbor="in your graveyard"):
            changed = replace(original, oracle_text=original.oracle_text.replace("milled this way", "in your graveyard"))
            alternate = compile_record(changed)
            self.assertEqual("exact", alternate.status, alternate.material_residuals)
            _, counted, _ = alternate.faces[0].nodes
            self.assertEqual((attack.event, attack.event_condition), (counted.event, counted.event_condition))
            self.assertNotIn(PUBLIC_CREATURE_TOKEN_CAPABILITY, counted.capability_dependencies)
            self.assertNotIn(MILLED_CREATURE_TOKEN_CAPABILITY, counted.capability_dependencies)
            self.assertIn(PUBLIC_QUERY_AMOUNT_CAPABILITY, counted.capability_dependencies)
            self.assertFalse(milled_creature_token_node_capabilities(counted.effects, counted.target_schema))
            mill, create = counted.effects
            self.assertEqual({"op": "mill", "player": "$controller", "count": 3}, mill)
            self.assertEqual("create_token", create["op"])
            self.assertEqual(token["characteristics"], create["characteristics"])
            amount = PublicQueryAmountSpec.from_dict(create["quantity"])
            self.assertEqual(1, amount.coefficient)
            self.assertEqual(CharacteristicQuantityScope.CONTROLLER_ZONE, amount.quantity.scope)
            self.assertEqual(("graveyard",), amount.quantity.query.zones)
            self.assertEqual(("creature",), amount.quantity.query.types_all)
        for old, new in (("this Vehicle attacks", "a creature attacks"),
                         ("this Vehicle attacks", "this Vehicle attacks alone"),
                         ("mill three cards", "mill four cards"), ("creature card", "artifact card"),
                         ("milled this way", "milled this way and still in your graveyard"),
                         ("a 2/2", "a tapped 2/2"),
                         ("artifact creature token.", "artifact creature token. Draw a card.")):
            with self.subTest(neighbor=new):
                changed = replace(original, oracle_text=original.oracle_text.replace(old, new))
                neighbor = compile_record(changed)
                self.assertNotEqual("exact", neighbor.status)
                self.assertTrue(neighbor.material_residuals)
        with patch("quorune.compiler.trigger_binding_result_fallback.source_attack_mill_creature_tokens",
                   return_value=None):
            self.assertNotEqual("exact", compile_record(original).status)

    def test_vehicle_source_binding_keeps_its_identity_predicate_and_damage_body(self):
        for alone in ("", " alone"):
            text = f"Whenever this Vehicle attacks{alone}, it deals 1 damage to any target."
            binding = fixed_counter_trigger_binding(text, card_name="Fixture")
            source = {"field": "card", "op": "eq", "value": "$source.ref"}
            if alone:
                self.assertEqual({"all": [source, {"field": "attacking_alone", "op": "truthy", "value": True}]}, binding.event_condition)
            else:
                self.assertEqual(source, binding.event_condition)
            ir = compile_oracle_card(replace(query_record(text), type_line="Artifact — Vehicle"),
                capability_registry=self.registry, capability_profile="commander_review")
            self.assertEqual("exact", ir.status, ir.material_residuals)
            node, = ir.faces[0].nodes
            self.assertEqual(binding.event_condition, node.event_condition)
            dealer = EventDamageSourceReference("creature.attacks").to_dict()
            self.assertEqual(({"op": "damage", "source": dealer, "target": "$target.0", "amount": 1},), tuple(node.effects))
            self.assertEqual(1, node.target_schema["count"])
            self.assertEqual(node.text, text[node.span.start:node.span.end])

    def test_other_creature_and_unrepresented_riders_do_not_borrow_the_source(self):
        bound = "Whenever a creature attacks, it deals 1 damage to any target."
        ir = compile_oracle_card(replace(query_record(bound), type_line="Artifact — Vehicle"),
            capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIsNone(node.event_condition)
        self.assertEqual(EventDamageSourceReference("creature.attacks").to_dict(), node.effects[0]["source"])
        for text in (
            "Whenever this Vehicle attacks, it deals 1 damage to any target chosen at random.",
            "Whenever this Vehicle attacks and becomes blocked, it deals 1 damage to any target.",
        ):
            with self.subTest(text=text):
                ir = compile_oracle_card(replace(query_record(text), type_line="Artifact — Vehicle"),
                    capability_registry=self.registry, capability_profile="commander_review")
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)


class VehicleSelfAttackRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = native.CompiledReviewedTriggerConsumerTests.session
    add = native.CompiledReviewedTriggerConsumerTests.add
    ready = native.CompiledReviewedTriggerConsumerTests.ready
    prepare = native.CompiledReviewedTriggerConsumerTests.prepare
    checkpoint = native.CompiledReviewedTriggerConsumerTests.checkpoint
    priority = native.CompiledReviewedTriggerConsumerTests.priority
    actions = native.CompiledReviewedTriggerConsumerTests.actions
    binding = native.CompiledReviewedTriggerConsumerTests.binding
    reject = native.CompiledReviewedTriggerConsumerTests.reject
    settle = native.CompiledReviewedTriggerConsumerTests.settle
    replay = native.CompiledReviewedTriggerConsumerTests.replay
    cast = native.CompiledReviewedTriggerConsumerTests.cast
    choose = native.CompiledReviewedTriggerConsumerTests.choose
    advance = native.CompiledReviewedTriggerConsumerTests.advance

    setUpClass = native_fixture.bound_native_database_setup(
        filename='vehicle-self-attack.sqlite3',
        sources=('bound-effect-program-cards.json', 'vehicle-self-attack-cards.json'),
        deck_name='Vehicle self attack',
    )

    tearDownClass = native_database_teardown()

    def crew(self, session, source, pilots):
        self.priority(session, "A")
        row, = [row for row in self.actions(session)
                if row["id"].startswith("activate:" + source.ref + ":")
                and any(cost["k"] == "crew" for cost in row.get("cost_summary", {}).get("choose_cost", []))]
        command = {"action_id": row["id"], "cost_cards": [card.ref for card in pilots]}
        self.reject(session, command, seat="D")
        result = scenario.accepted_action(self, session.act, "pilot:A", command)
        self.assertIsNone(self.settle(session))

    def _vehicle_game(self, seed, *, zone="battlefield", pilot_count=2):
        from common import DB_PATH
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry

        # Keep the existing narrow test database for the other vehicle tests.
        # These games must use the catalog selected by the current job.
        if "db" not in vars(self):
            self.db = self.enterContext(CardDatabase(DB_PATH))
            commander = "Isamaru, Hound of Konda"
            self.deck = DeckDefinition("Vehicle attack", [
                DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
            ], [commander])
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Necron Monolith", ref="vehicle", zone=zone)
        self.assertEqual(MONOLITH_ID, source.oracle_id)
        binding = self.binding(game, source)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertEqual(3, len(binding["ability_bindings"]))
        if zone == "battlefield":
            source.acquired_control_turn_count = -1
        pilots = [self.add(game.engine, "Grizzly Bears", ref=f"pilot-bear-{i}") for i in range(pilot_count)]
        return game, source, pilots

    def _attack_with_vehicle(self, game, source, pilots, *, other=None):
        self.ready(game, {})
        self.crew(game, source, pilots)
        self.assertFalse(game.state.stack)
        self.assertFalse(any(event.code == "card.mill" for event in game.state.events))
        self.advance(game, lambda s: s.state.pending_decision.kind == "combat.attackers")
        attackers = {source.ref: "B"}
        if other is not None:
            attackers[other.ref] = "C"
        command = {"action_id": "attack", "atk": attackers}
        self.reject(game, command, seat="D")
        scenario.accepted_action(self, game.act, "pilot:A", command)
        item, = game.state.stack
        self.assertEqual(("triggered_ability", "A", source.object_id, "creature.attacks"),
                         (item.kind, item.controller, item.source_object_id, item.context["event"]))
        self.assertFalse(item.targets)
        self.assertFalse(any(event.code == "card.mill" for event in game.state.events))
        self.assertEqual("priority", game.state.pending_decision.kind)
        return item

    def _library_top(self, game, names, *, short=False):
        if short:
            for oid in tuple(game.state.players["A"].zones["library"]):
                game.engine.move_card(oid, "hand", reason="Prepare short library", log=False)
        cards = []
        for i, name in reversed(list(enumerate(names))):
            card = self.add(game.engine, name, zone="library", ref=f"hidden-vehicle-top-{i}")
            card.known_to = []
            card.revealed_to = []
            cards.append(card)
        return list(reversed(cards))

    def _assert_hidden(self, game, cards):
        self.assertTrue(cards)
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = json.dumps(game.packet(principal, full=True))
            for card in cards:
                self.assertNotIn(card.ref, packet)
                self.assertNotIn(card.object_id, packet)

    def _assert_warriors(self, game, count):
        tokens = [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token]
        self.assertEqual(count, len(tokens))
        for card in tokens:
            self.assertEqual(("Necron Warrior Token", "A", "A", False),
                             (card.printed_name, card.owner, card.controller, card.tapped))
            self.assertNotIn(card.object_id, game.state.combat.attackers)
            data = game.engine._effective_card_data(card)
            types, subtypes, _ = game.engine._type_parts(data["type_line"])
            self.assertEqual({"artifact", "creature"}, set(types))
            self.assertEqual({"necron", "warrior"}, set(subtypes))
            self.assertEqual(["B"], data["colors"])
            self.assertEqual((2, 2), tuple(game.engine._numeric_stat(card.object_id, stat)
                                           for stat in ("power", "toughness")))

    def test_crew_four_payment_animation_and_summoning_restrictions(self):
        from quorune.control_history import record_battlefield_acquisition
        from quorune.haste import is_summoning_sick

        game, source, pilots = self._vehicle_game(70212251, zone="hand", pilot_count=5)
        # The fixture inserts permanents directly. Establish this turn's
        # acquisition for every pilot before recording the replay checkpoint.
        for pilot in pilots:
            record_battlefield_acquisition(game.state, pilot, pilot.zone_timestamp)
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="foreign-pilot")
        other = self.add(game.engine, "Grizzly Bears", ref="other-attacker")
        other.acquired_control_turn_count = -1
        negative_ref, = game.engine.create_token("A", name="Negative Pilot", characteristics={
            "type_line": "Token Creature — Pilot", "power": "-1", "toughness": "2",
        }, reason="Crew contribution")
        self.ready(game, {"C": 7})
        self.assertNotIn(source.ref, json.dumps(game.packet("pilot:B", full=True)))
        self.cast(game, source)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.settle(game))
        self.priority(game, "A")
        vehicle = game.state.cards[source.object_id]
        self.assertNotIn("creature", game.engine._effective_type_parts(vehicle)[0])
        self.assertTrue(all(is_summoning_sick(game.engine, game.state.cards[p.object_id]) for p in pilots))
        self.assertFalse(is_summoning_sick(game.engine, game.state.cards[other.object_id]))
        offer, = [a for a in self.actions(game) if a["id"].startswith("activate:" + vehicle.ref + ":")]
        payment = {"action_id": offer["id"], "cost_cards": [p.ref for p in pilots[:2]]}
        for invalid in ([pilots[0].ref], [pilots[0].ref] * 2, [pilots[0].ref, foreign.ref],
                        [pilots[0].ref, pilots[1].ref, negative_ref]):
            self.reject(game, {**payment, "cost_cards": invalid})
        self.reject(game, payment, seat="B")
        scenario.accepted_action(self, game.act, "pilot:A", payment)
        self.assertTrue(all(game.state.cards[p.object_id].tapped for p in pilots[:2]))
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.assertNotIn("creature", game.engine._effective_type_parts(game.state.cards[source.object_id])[0])
        self.assertEqual(4, game.state.stack[-1].context["crew"]["threshold"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.settle(game))
        vehicle = game.state.cards[source.object_id]
        self.assertTrue(is_summoning_sick(game.engine, vehicle))
        self.assertEqual({"artifact", "creature"}, set(game.engine._effective_type_parts(vehicle)[0]))
        self.assertIn("vehicle", game.engine._effective_type_parts(vehicle)[1])
        self.assertEqual((7, 7), tuple(game.engine._numeric_stat(vehicle.object_id, stat)
                                      for stat in ("power", "toughness")))
        self.priority(game, "A")
        self.reject(game, payment)
        self.reject(game, {**payment, "cost_cards": [vehicle.ref]})
        self.crew(game, source, pilots[2:])
        self.assertTrue(all(game.state.cards[p.object_id].tapped for p in pilots))
        self.advance(game, lambda s: s.state.pending_decision.kind == "combat.attackers")
        self.reject(game, {"action_id": "attack", "atk": {vehicle.ref: "B"}})
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "attack", "atk": {other.ref: "B"}})
        self.assertFalse(game.state.stack)
        self.advance(game, lambda s: s.state.active_player == "B" and s.state.phase == "precombat_main")
        self.assertNotIn("creature", game.engine._effective_type_parts(game.state.cards[source.object_id])[0])
        self.assertFalse(any(event.code == "card.mill" for event in game.state.events))
        self.replay(game, load=True)

    def test_flying_indestructible_vehicle_combat_and_non_destruction_removal(self):
        game, source, pilots = self._vehicle_game(70212252)
        ground = self.add(game.engine, "Grizzly Bears", seat="B", ref="ground")
        reach = self.add(game.engine, "Cloudthresher", seat="B", ref="reach")
        destroy = self.add(game.engine, "Disenchant", zone="hand")
        murder = self.add(game.engine, "Murder", zone="hand")
        bounce = self.add(game.engine, "Unsummon", zone="hand", seat="B")
        self.add(game.engine, "Island", seat="B")
        self.ready(game, {"C": 2, "W": 1, "B": 2})
        self.cast(game, destroy, [source.ref])
        self.assertIsNone(self.settle(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.crew(game, source, pilots)
        self.cast(game, murder, [source.ref])
        self.assertIsNone(self.settle(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertIn("flying", game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.advance(game, lambda s: s.state.pending_decision.kind == "combat.attackers")
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "attack", "atk": {source.ref: "B"}})
        self.assertIsNone(self.settle(game))
        self.advance(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        self.reject(game, {"action_id": "block", "blocks": {ground.ref: source.ref}}, seat="B")
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {reach.ref: source.ref}})
        self.advance(game, lambda s: s.state.cards[reach.object_id].zone == "graveyard")
        vehicle = game.state.cards[source.object_id]
        self.assertEqual(("battlefield", 7), (vehicle.zone, vehicle.marked_damage))
        self.assertEqual(40, game.state.players["B"].life)
        self.cast(game, bounce, [source.ref], seat="B")
        self.assertIsNone(self.settle(game))
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)

    def test_source_attack_mills_controller_and_creates_necron_warriors_after_departure(self):
        exercised = set()
        for index, response in enumerate(("Unsummon", "Stifle", "Reach Through Mists")):
            with self.subTest(response=response):
                game, source, pilots = self._vehicle_game(70117301 + index)
                other = self.add(game.engine, "Grizzly Bears", ref="other-attacker")
                other.acquired_control_turn_count = -1
                self.add(game.engine, "Grizzly Bears", ref="older-creature", zone="graveyard")
                actor = "A" if response == "Reach Through Mists" else "B"
                instant = self.add(game.engine, response, seat=actor, zone="hand")
                self.add(game.engine, "Island", seat=actor)
                tops = self._library_top(game, ("Grizzly Bears", "Ornithopter", "Plains", "Island", "Grizzly Bears"))
                before = {s: tuple(game.state.players[s].zones["library"]) for s in "ABCD"}
                trigger = self._attack_with_vehicle(game, source, pilots, other=other)
                self._assert_hidden(game, tops)
                self.assertEqual(before["A"], tuple(game.state.players["A"].zones["library"]))
                game = self.replay(game, load=True)
                targets = {"Unsummon": [source.ref], "Stifle": [trigger.ref], "Reach Through Mists": []}
                self.cast(game, instant, targets[response], seat=actor)
                self.assertEqual(2, len(game.state.stack))
                self.assertIsNone(self.settle(game))
                for seat in "BCD":
                    self.assertEqual(before[seat], tuple(game.state.players[seat].zones["library"]))
                mills = [event for event in game.state.events if event.code == "card.mill"]
                if response == "Stifle":
                    self.assertFalse(mills)
                    self.assertEqual(before["A"], tuple(game.state.players["A"].zones["library"]))
                    self._assert_hidden(game, tops)
                    self._assert_warriors(game, 0)
                else:
                    mill, = mills
                    self.assertEqual(("A", 3), (mill.details["player"], mill.details["count"]))
                    offset = int(response == "Reach Through Mists")
                    group = tops[offset:offset + 3]
                    self.assertEqual([card.ref for card in group], list(mill.details["objects"]))
                    for card in group:
                        self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
                    self.assertEqual(before["A"][:-(offset + 3)], tuple(game.state.players["A"].zones["library"]))
                    self._assert_hidden(game, tops[offset + 3:])
                    if offset:
                        self.assertEqual("hand", game.state.cards[tops[0].object_id].zone)
                        for seat in "BCD":
                            self.assertNotIn(tops[0].ref, json.dumps(game.packet("pilot:" + seat, full=True)))
                    else:
                        self.assertEqual("hand", game.state.cards[source.object_id].zone)
                    self._assert_warriors(game, 1 if offset else 2)
                self.replay(game, load=True)
                exercised.add((source.oracle_id, response))
        self.assertEqual({(MONOLITH_ID, "Unsummon"), (MONOLITH_ID, "Stifle"),
                          (MONOLITH_ID, "Reach Through Mists")}, exercised)

    def test_attack_mill_public_replacements_short_libraries_and_token_modifiers(self):
        cases = (
            ("empty", (), 0),
            ("noncreature", ("Plains",), 0),
            ("short", ("Grizzly Bears", "Grizzly Bears"), 2),
            ("three", ("Grizzly Bears", "Ornithopter", "Grizzly Bears"), 3),
            ("public-exile", ("Grizzly Bears",), 1),
            ("shuffle", ("Blightsteel Colossus",), 0),
            ("double-tokens", ("Grizzly Bears", "Plains", "Ornithopter"), 4),
            ("double-mill", ("Grizzly Bears", "Plains", "Plains", "Ornithopter", "Grizzly Bears", "Island"), 3),
        )
        exercised = set()
        for index, (case, names, count) in enumerate(cases):
            with self.subTest(case=case):
                game, source, pilots = self._vehicle_game(70117311 + index)
                tops = self._library_top(game, names, short=True)
                if case == "public-exile":
                    self.add(game.engine, "Leyline of the Void", seat="B")
                    self.add(game.engine, "Rest in Peace", seat="D")
                elif case == "double-tokens":
                    self.add(game.engine, "Parallel Lives")
                    self.add(game.engine, "Reckless Fireweaver")
                elif case == "double-mill":
                    self.add(game.engine, "Bruvac the Grandiloquent", seat="B")
                self._attack_with_vehicle(game, source, pilots)
                self._assert_warriors(game, 0)
                if tops:
                    self._assert_hidden(game, tops)
                if case == "public-exile":
                    self.advance(game, lambda s: s.state.pending_decision.kind == "replacement.order")
                    self.assertEqual(["A"], game.state.pending_decision.actors)
                    self.assertEqual("library", game.state.cards[tops[0].object_id].zone)
                    self._assert_hidden(game, tops)
                    self._assert_warriors(game, 0)
                    game = self.replay(game, load=True)
                    options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                    self.assertEqual(2, len(options))
                    self.reject(game, {"action_id": "choose", "replacement": "unissued"})
                    self.choose(game, replacement=options[0]["id"])
                self.assertIsNone(self.settle(game))
                self._assert_warriors(game, count)
                self.assertTrue(game.state.players["A"].in_game)
                self.assertFalse(game.state.stack)
                if names:
                    mill, = (e for e in game.state.events if e.code == "card.mill")
                    self.assertEqual(("A", len(names)), (mill.details["player"], mill.details["count"]))
                if case == "public-exile":
                    card = game.state.cards[tops[0].object_id]
                    self.assertEqual(("exile", False), (card.zone, card.face_down))
                elif case == "shuffle":
                    self.assertEqual("library", game.state.cards[tops[0].object_id].zone)
                    self.assertNotIn(tops[0].ref, mill.details["objects"])
                else:
                    self.assertFalse(game.state.players["A"].zones["library"])
                    for card in tops:
                        self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
                if case == "double-tokens":
                    self.assertEqual([40, 36, 36, 36], [game.state.players[s].life for s in "ABCD"])
                self.replay(game, load=True)
                exercised.add((source.oracle_id, case))
        self.assertEqual({(MONOLITH_ID, case) for case in {
            "empty", "noncreature", "short", "three", "public-exile", "shuffle", "double-tokens", "double-mill",
        }}, exercised)

    def test_only_the_crewed_source_triggers_and_departure_retains_its_lifelink(self):
        for source_attacks in (False, True):
            with self.subTest(source_attacks=source_attacks):
                session = self.session(969_000 + int(source_attacks))
                source = self.add(session.engine, "Ballista Charger", zone="hand")
                other = self.add(session.engine, "Consulate Dreadnought", zone="hand")
                fervor = self.add(session.engine, "Fervor", zone="hand")
                lifelink = self.add(session.engine, "Lifelink", zone="hand")
                pilots = [self.add(session.engine, "Grizzly Bears", ref=f"crew-pilot-{index}") for index in range(5)]
                foreign = self.add(session.engine, "Grizzly Bears", seat="B", ref="foreign-pilot")
                island = self.add(session.engine, "Island", seat="B")
                bounce = self.add(session.engine, "Unsummon", seat="B", zone="hand")
                self.ready(session, {"C": 30, "R": 5, "W": 5})
                for card in (fervor, source, other):
                    self.cast(session, card)
                    self.assertIsNone(self.settle(session))
                self.crew(session, other, pilots[:3])
                if source_attacks:
                    row, = [row for row in self.actions(session) if row["id"].startswith("activate:" + source.ref + ":")]
                    for refs in ([pilots[3].ref], [foreign.ref, pilots[3].ref]):
                        self.reject(session, {"action_id": row["id"], "cost_cards": refs})
                    self.crew(session, source, pilots[3:])
                    self.cast(session, lifelink, [source.ref])
                    self.assertIsNone(self.settle(session))
                self.advance(session, lambda s: getattr(s.state.pending_decision, "kind", None) == "combat.attackers")
                if not source_attacks:
                    self.reject(session, {"action_id": "attack", "atk": {source.ref: "B"}})
                attackers = {other.ref: "B", **({source.ref: "B"} if source_attacks else {})}
                command = {"action_id": "attack", "atk": attackers}
                self.reject(session, command, seat="D")
                result = scenario.accepted_action(self, session.act, "pilot:A", command)
                decision = self.settle(session)
                if source_attacks:
                    self.assertEqual("semantic.target", decision.kind)
                    session = self.replay(session, load=True)
                    self.choose(session, targets=["B"])
                    self.priority(session, "B")
                    self.assertEqual(1, len(session.state.stack))
                    row = next(row for row in self.actions(session, "B") if row["id"].startswith("activate:" + island.ref + ":"))
                    result = session.act("pilot:B", {"action_id": row["id"], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                    self.cast(session, bounce, [source.ref], seat="B")
                    self.assertIsNone(self.settle(session))
                    self.assertEqual("priority", session.state.pending_decision.kind)
                    self.assertEqual([41, 39, 40, 40], [session.state.players[seat].life for seat in "ABCD"])
                    self.assertEqual("hand", session.state.cards[source.object_id].zone)
                    self.assertEqual("graveyard", session.state.cards[lifelink.object_id].zone)
                else:
                    self.assertIsNone(decision)
                    self.assertEqual("priority", session.state.pending_decision.kind)
                    self.assertFalse(session.state.stack)
                    self.assertEqual([40, 40, 40, 40], [session.state.players[seat].life for seat in "ABCD"])
                self.replay(session, load=True)
