import scenario_protocol_fixture as scenario
import json
import unittest
from dataclasses import replace
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.closed_effect_program_shapes import grouped_entry_destroy_mill_dependencies
from quorune.rules.committed_nonland_mill import CREATURE_MILL_EVENT


class CreatureMillPlayerTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="creature-mill-player.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "legendary-coattacker-draw-cards.json",
            "each-player-mill-cards.json",
            "creature-mill-player-cards.json",
            "temporary-cast-restriction-cards.json",
        ),
        deck_name="Individual player mill results",
        land="Generic Bound Plains",
    )

    def test_creature_mill_event_keeps_its_per_player_group_and_fixed_token(self):
        record = self.db.lookup("Zellix, Sanity Flayer", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = (node for node in ir.faces[0].nodes if node.event == CREATURE_MILL_EVENT)
        self.assertIn("zone.mill.committed_public_cards", node.capability_dependencies)
        self.assertEqual(1, node.effects[0]["quantity"])
        for before, after in (("a player mills", "an opponent mills"), ("one or more", "exactly two"),
                              ("creature cards", "land cards")):
            with self.subTest(after=after):
                changed = replace(record, oracle_text=record.oracle_text.replace(before, after, 1))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def test_simultaneous_mill_creates_one_token_per_qualifying_player_not_per_creature(self):
        for index, seats in enumerate(((), ("B", "B"), ("A", "B", "B"))):
            with self.subTest(seats=seats):
                game = self.session(611813 + index)
                source = self.add(game.engine, "Zellix, Sanity Flayer")
                spell = self.add(game.engine, "Sibsig Host", zone="hand")
                self.assert_closed(game, source)
                self.assert_closed(game, spell)
                self.add(game.engine, "Unsummon", seat="C", zone="library", ref="milled-nonland")
                creatures = [self.add(game.engine, "Grizzly Bears", seat=seat, zone="library", ref=f"milled-{i}")
                             for i, seat in enumerate(seats)]
                scenario.prepare_checkpoint(self, game, mana={"B": 1, "C": 4})
                self.cast(game, "A", spell)
                self.resolve_top(game)
                self.resolve_top(game)
                self.assertTrue(all(game.state.cards[c.object_id].zone == "graveyard" for c in creatures))
                if len(set(seats)) > 1:
                    self.assertEqual("trigger.order", game.state.pending_decision.kind)
                    refs = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
                    self.assertEqual(len(set(seats)), len(refs))
                    result = game.act("pilot:A", {"action_id": "order", "triggers": refs})
                    self.assertTrue(result.ok, result.summary)
                self.assertEqual(len(set(seats)), self.trigger_count(game, source))
                self.assertEqual(set(seats), {item.context["player"] for item in game.state.stack})
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                tokens = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
                self.assertEqual(len(set(seats)), len(tokens))
                for token in tokens:
                    data = game.engine._effective_card_data(token)
                    self.assertEqual("A", token.controller)
                    self.assertEqual(("Horror Token", "1", "1"), (data["name"], data["power"], data["toughness"]))
                    self.assertEqual(["B"], data["colors"])
                self.replay(game, load=True)

    def _entry(self, game, source, *, seat="A"):
        self.cast(game, seat, source)
        self.resolve_top(game)
        decision = game.packet("pilot:" + seat, full=True)["decision"]
        self.assertEqual("semantic.target", decision["kind"])
        groups = decision["ctx"]["target_schema"]["groups"]
        self.assertEqual([("clause_0", 0, 1), ("clause_1", 1, 1)],
                         [(row["id"], row["min"], row["max"]) for row in groups])
        return tuple(set(row["legal_refs"]) for row in groups)

    def _choose(self, game, player, creature=None, *, seat="A"):
        groups = {"clause_0": [creature.ref] if creature else [], "clause_1": [player]}
        scenario.accepted_action(self, game.act, "pilot:" + seat, {"action_id": "choose", "targets": groups})
        self.assertEqual(seat, game.state.stack[-1].controller)
        return game.state.stack[-1].ref

    def _deny(self, game, seat, command):
        before = authoritative_state_hash(game.state), len(game.commands)
        scenario.rejected_action(self, game.act, "pilot:" + seat, command)
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))

    def test_deathmark_complete_production_binding(self):
        from server.deck_readiness import assess_deck, programs_ready

        record = self.db.lookup("Necron Deathmark")
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        flash, entry = ir.faces[0].nodes
        self.assertIn("timing.cast.printed_flash", flash.capability_dependencies)
        self.assertEqual(("permanent.enter.self", "battlefield", None),
                         (entry.event, entry.active_zone, entry.event_condition))
        self.assertEqual(record.oracle_text.splitlines()[1], record.oracle_text[entry.span.start:entry.span.end])
        self.assertEqual([
            {"op": "destroy_targets", "cards": "$target_group.clause_0", "maximum_targets": 1},
            {"op": "mill", "player": "$target_group.clause_1.0", "count": 3},
        ], list(entry.effects))
        required = {"trigger.event.normalized_zone_change", "trigger.placement.apnap", "target.revalidate_resolution",
                    "resolution.effect_program.closed_components", "resolution.effect.fixed_homogeneous_target_set",
                    "permanent.destroy.effect", "zone.mill.fixed"}
        self.assertTrue(required.issubset(entry.capability_dependencies), entry.capability_dependencies)
        checked = {}
        report = assess_deck(self.db, DeckDefinition("Entry", [DeckEntry(record.name)], []),
                             checked_card_programs=checked)
        self.assertTrue(programs_ready(report), report)
        self.assertEqual("fully_playable", report["cards"][0]["status"])
        self.assertEqual(2, len(checked[record.oracle_id].abilities))
        game = self.session(608321)
        source = self.add(game.engine, record.name, zone="hand")
        self.assert_closed(game, source)
        program, = (p for p in game.engine.semantics.programs_for_oracle(record.oracle_id)
                    if p.event == "permanent.enter.self")
        self.assertIn("current_ability_fragment_required", program.coverage)
        for change in ({"event": "resolve", "active_zone": "stack"}, {"coverage": ()},
                       {"effects": tuple(reversed(program.effects))}):
            with self.subTest(malformed=change):
                bound = bind_semantic_program_runtime(replace(program, **change),
                                                      capability_registry=self.registry, profile="commander_review")
                self.assertFalse(bound["strict"])
        for missing in sorted(required):
            with self.subTest(missing=missing):
                remaining = tuple(cap for cap in program.capability_dependencies if cap != missing)
                changed = replace(program, capability_dependencies=remaining,
                                  capability_closure=self.registry.closure(remaining, profile="commander_review").to_dict())
                bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
                self.assertFalse(bound["strict"], missing)
        destroy, mill = entry.effects
        for change in ((mill, destroy), (destroy,), (mill,), (destroy, {**mill, "count": 2}),
                       (destroy, {**mill, "player": "$target.0"}), ({**destroy, "maximum_targets": True}, mill)):
            with self.subTest(effects=change):
                self.assertFalse(grouped_entry_destroy_mill_dependencies(change, entry.target_schema))
        first, second = entry.target_schema["groups"]
        for groups in ((first, {**second, "min": 0}), ({**first, "min": 1}, second),
                       (first, {**second, "max": True}), (second, first)):
            with self.subTest(groups=groups):
                self.assertFalse(grouped_entry_destroy_mill_dependencies(entry.effects, {"groups": list(groups)}))
        for before, after in (("target player", "up to one target player"), ("three cards", "three cards, then copy it"),
                              ("and target player", "and if it dies, target player")):
            with self.subTest(unsupported=after):
                changed = replace(record, oracle_text=record.oracle_text.replace(before, after))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def test_deathmark_flash_payment_priority_and_counter(self):
        for index, case in enumerate(("short", "wrong-zone", "prohibited", "countered", "off-turn")):
            with self.subTest(case=case):
                game = self.session(608330 + index)
                source = self.add(game.engine, "Necron Deathmark", zone="graveyard" if case == "wrong-zone" else "hand")
                other = self.add(game.engine, "Silence" if case == "prohibited" else "Counterspell",
                                 seat="B", zone="hand")
                victim = self.add(game.engine, "Grizzly Bears", seat="B")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                game.state.players["A"].mana_pool.update({"B": 1, "C": 4} if case == "short" else {"B": 2, "C": 3})
                scenario.prepare_checkpoint(self, game, source, actor="B", active="B", mana={"U": 3, "W": 1})
                command = {"action_id": "cast:" + source.ref, "pay": "auto"}
                self._deny(game, "A", command)
                if case == "prohibited":
                    self.cast(game, "B", other)
                    self.resolve_top(game)
                elif case == "off-turn":
                    self.cast(game, "B", bounce, [victim.ref])
                self.priority(game, "A")
                if case in {"short", "wrong-zone", "prohibited"}:
                    self._deny(game, "A", command)
                    self.replay(game)
                    continue
                self.cast(game, "A", source)
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                self.assertEqual("priority", game.state.pending_decision.kind)
                if case == "countered":
                    self.cast(game, "B", other, [game.state.stack[-1].ref])
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                else:
                    self.resolve_top(game)
                    self.assertEqual("semantic.target", game.state.pending_decision.kind)
                    current = game.state.cards[source.object_id]
                    self.assertEqual("battlefield", current.zone)
                    data = game.engine._effective_card_data(current)
                    self.assertEqual(("5", "3"), (data["power"], data["toughness"]))
                    self._choose(game, "A")
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("hand", game.state.cards[victim.object_id].zone)
                self.replay(game)

    def test_deathmark_target_offer_authority_and_rollback(self):
        game = self.session(608340)
        source = self.add(game.engine, "Necron Deathmark", zone="hand")
        friendly = self.add(game.engine, "Grizzly Bears")
        enemy = self.add(game.engine, "Isamaru, Hound of Konda", seat="C")
        protected = self.add(game.engine, "Slippery Bogle", seat="B")
        self.add(game.engine, "Leyline of Sanctity", seat="D")
        scenario.prepare_checkpoint(self, game, source, mana={"B": 2, "C": 3})
        creatures, players = self._entry(game, source)
        self.assertEqual({source.ref, friendly.ref, enemy.ref}, creatures)
        self.assertEqual(set("ABC"), players)
        game = self.replay(game, load=True)
        for actor, objects, seats in (("B", [], ["B"]), ("A", [], []), ("A", [protected.ref], ["A"]),
                                      ("A", [friendly.ref, enemy.ref], ["B"]), ("A", ["A"], [enemy.ref]),
                                      ("A", [], ["D"]), ("A", [], ["B", "B"])):
            with self.subTest(actor=actor, objects=objects, players=seats):
                self._deny(game, actor, {"action_id": "choose", "targets": {"clause_0": objects, "clause_1": seats}})
        self._choose(game, "A", friendly)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[friendly.object_id].zone)
        self.replay(game)

        game = self.session(608341)
        source = self.add(game.engine, "Necron Deathmark", zone="hand")
        victim = self.add(game.engine, "Grizzly Bears")
        for seat in "ABCD":
            self.add(game.engine, "Ivory Mask", seat=seat, ref="mask-" + seat)
        scenario.prepare_checkpoint(self, game, source, mana={"B": 2, "C": 3})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[victim.object_id].zone)
        self.assertFalse(any(e.code == "card.mill" for e in game.state.events))
        self.replay(game)

    def test_deathmark_independent_revalidation_and_fizzle(self):
        for index, case in enumerate(("blink", "departed-player", "both", "only-player")):
            with self.subTest(case=case):
                game = self.session(608350 + index)
                source = self.add(game.engine, "Necron Deathmark", zone="hand")
                victim = self.add(game.engine, "Grizzly Bears", seat="C" if case == "both" else "B")
                blink = self.add(game.engine, "Cloudshift", seat="B", zone="hand")
                game.state.players["B"].mana_pool.update({"W": 1})
                scenario.prepare_checkpoint(self, game, source, mana={"B": 2, "C": 3})
                self._entry(game, source)
                trigger = self._choose(game, "C", None if case == "only-player" else victim)
                if case == "blink":
                    identity = victim.logical_object_id
                    self.cast(game, "B", blink, [victim.ref])
                    self.resolve_top(game)
                    self.assertNotEqual(identity, game.state.cards[victim.object_id].logical_object_id)
                else:
                    self.priority(game, "C")
                    scenario.accepted_action(self, game.act, "pilot:C",
                                             {"action_id": "concede", "choices": {"confirm_concede": True}})
                    self.assertFalse(game.state.players["C"].in_game)
                game = self.replay(game, load=True)
                start = len(game.state.events)
                libraries = {seat: tuple(player.zones["library"]) for seat, player in game.state.players.items()
                             if player.in_game}
                self.assertIsNone(self.resolve(game))
                events = game.state.events[start:]
                self.assertEqual(case in {"both", "only-player"}, any(
                    e.code == "stack.counter" and e.details.get("stack") == trigger
                    and e.details.get("counter_kind") == "rules" for e in events))
                self.assertEqual([("C", 3)] if case == "blink" else [],
                                 [(e.details["player"], e.details["count"]) for e in events if e.code == "card.mill"])
                # CR 608.2b. A surviving creature target allows resolution, but the
                # missing player does not become a new instruction to mill the controller.
                self.assertEqual(int(case == "departed-player"), sum(
                    e.code == "effect.target.skipped" and e.details.get("stack") == trigger
                    and e.details.get("operation") == "mill" for e in events))
                if case == "departed-player":
                    self.assertTrue(any(e.code == "target.illegal" and e.details.get("stack") == trigger
                                        and e.details.get("target") == "C" and e.details.get("group") == "clause_1"
                                        for e in events))
                for seat, before in libraries.items():
                    expected_library = before[:-3] if case == "blink" and seat == "C" else before
                    self.assertEqual(expected_library, tuple(game.state.players[seat].zones["library"]), seat)
                if case != "both":
                    expected = "graveyard" if case == "departed-player" else "battlefield"
                    self.assertEqual(expected, game.state.cards[victim.object_id].zone)
                self.replay(game)

    def test_deathmark_reentry_control_and_source_departure(self):
        game = self.session(608360)
        source = self.add(game.engine, "Necron Deathmark", seat="B", zone="hand")
        blink = self.add(game.engine, "Cloudshift", seat="B", zone="hand")
        answer = self.add(game.engine, "Unsummon", seat="C", zone="hand")
        game.state.players["C"].mana_pool.update({"U": 1})
        scenario.prepare_checkpoint(self, game, source, actor="B", active="A", mana={"B": 2, "C": 3, "W": 1})
        self._entry(game, source, seat="B")
        original = self._choose(game, "D", seat="B")
        old = game.state.cards[source.object_id].logical_object_id
        self.cast(game, "B", blink, [source.ref])
        self.resolve_top(game)
        self.assertNotEqual(old, game.state.cards[source.object_id].logical_object_id)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        second = self._choose(game, "A", seat="B")
        self.assertEqual([original, second], [item.ref for item in game.state.stack])
        self.cast(game, "C", answer, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([("A", 3), ("D", 3)], [
            (e.details["player"], e.details["count"]) for e in game.state.events if e.code == "card.mill"])
        self.replay(game)

        game = self.session(608361)
        self.add(game.engine, "Dress Down")
        source = self.add(game.engine, "Necron Deathmark", zone="hand")
        scenario.prepare_checkpoint(self, game, source, mana={"B": 2, "C": 3})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertFalse(any(e.code == "card.mill" for e in game.state.events))
        self.replay(game)

    def test_deathmark_ordered_destroy_then_mill_and_atomic_retry(self):
        game = self.session(608370)
        source = self.add(game.engine, "Necron Deathmark", zone="hand")
        victim = self.add(game.engine, "Grizzly Bears", seat="B")
        top = list(reversed(game.state.players["B"].zones["library"][-3:]))
        scenario.prepare_checkpoint(self, game, source, mana={"B": 2, "C": 3})
        self._entry(game, source)
        self._choose(game, "B", victim)

        def fail_after_movement(host, plan, object_ids, moved):
            self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
            self.assertEqual(top, list(object_ids))
            self.assertTrue(all(card.zone == "graveyard" for card in moved))
            raise GameRuleError("Injected failure after mill movement")

        # The last pass commits both instructions in the same transaction.
        with patch("quorune.milling._finish_mill", side_effect=fail_after_movement) as fault:
            for _ in range(4):
                principal, = game.pending_principals()
                before = authoritative_state_hash(game.state), len(game.commands)
                result = game.act(principal, {"action_id": "pass"})
                if not result.ok:
                    break
            else:
                self.fail("The second instruction did not reach the injected failure")
            fault.assert_called_once()
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))
        self.assertEqual("battlefield", game.state.cards[victim.object_id].zone)
        self.assertEqual(top, list(reversed(game.state.players["B"].zones["library"][-3:])))
        scenario.accepted_action(self, game.act, principal, {"action_id": "pass"})
        self.assertFalse(game.state.stack)
        destroyed, = [i for i, event in enumerate(game.state.events)
                       if event.code == "permanent.destroyed" and event.details["object"] == victim.ref]
        milled, = [i for i, event in enumerate(game.state.events) if event.code == "card.mill"]
        self.assertLess(destroyed, milled)
        self.assertEqual([game.state.cards[oid].ref for oid in top], game.state.events[milled].details["objects"])
        self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
        self.replay(game)

    def test_deathmark_indestructible_omitted_and_self_targets(self):
        for index, case in enumerate(("indestructible", "omit", "self")):
            with self.subTest(case=case):
                game = self.session(608380 + index)
                source = self.add(game.engine, "Necron Deathmark", zone="hand")
                myr = self.add(game.engine, "Darksteel Myr", seat="B")
                scenario.prepare_checkpoint(self, game, source, mana={"B": 2, "C": 3})
                creatures, players = self._entry(game, source)
                self.assertIn(myr.ref, creatures)
                self.assertIn("A", players)
                self._choose(game, "A", {"indestructible": myr, "omit": None, "self": source}[case])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield", game.state.cards[myr.object_id].zone)
                self.assertEqual("graveyard" if case == "self" else "battlefield", game.state.cards[source.object_id].zone)
                self.assertEqual([("A", 3)], [(e.details["player"], e.details["count"])
                                             for e in game.state.events if e.code == "card.mill"])
                self.replay(game)

    def test_deathmark_short_library_replacement_privacy_and_replay(self):
        for size, replacement in ((0, False), (1, False), (2, False), (4, True)):
            with self.subTest(size=size, replacement=replacement):
                game = self.session(608390 + size)
                source = self.add(game.engine, "Necron Deathmark", zone="hand")
                library = game.state.players["D"].zones["library"]
                while len(library) > size:
                    game.engine.move_card(library[0], "graveyard", reason="Short library fixture",
                                          log=False, semantic_events=False)
                top = list(reversed(library))
                hidden = self.add(game.engine, "Unsummon", seat="D", zone="hand", ref="private-bounce")
                if replacement:
                    self.add(game.engine, "Rest in Peace")
                scenario.prepare_checkpoint(self, game, source, mana={"B": 2, "C": 3})
                self._entry(game, source)
                self._choose(game, "D")
                game = self.replay(game, load=True)
                for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
                    public = json.dumps(game.packet(principal, full=True))
                    self.assertNotIn(hidden.ref, public)
                    for oid in top:
                        self.assertNotIn(game.state.cards[oid].ref, public)
                self.assertIsNone(self.resolve(game))
                moved = top[:3]
                event, = [e for e in game.state.events if e.code == "card.mill"]
                self.assertEqual(("D", len(moved)), (event.details["player"], event.details["count"]))
                self.assertEqual([game.state.cards[oid].ref for oid in moved], event.details["objects"])
                self.assertTrue(game.state.players["D"].in_game)
                self.assertEqual(list(reversed(top[3:])), game.state.players["D"].zones["library"])
                for oid in moved:
                    self.assertEqual("exile" if replacement else "graveyard", game.state.cards[oid].zone)
                for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
                    public = json.dumps(game.packet(principal, full=True))
                    if principal != "pilot:D":
                        self.assertNotIn(hidden.ref, public)
                    for oid in moved:
                        self.assertIn(game.state.cards[oid].ref, public)
                        self.assertNotIn(oid, public)
                    for oid in top[3:]:
                        self.assertNotIn(game.state.cards[oid].ref, public)
                self.replay(game)
