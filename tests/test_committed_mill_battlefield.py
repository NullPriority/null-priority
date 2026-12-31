"""The original Fetch Quest selects from the public results of its own Mill."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture, SelectedCatalogFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry, DEFAULT_CAPABILITY_REGISTRY, load_default_capability_registry,
)
from quorune.rules.committed_mill_cards import PUBLIC_MILLED_CARDS_CAPABILITY
from quorune.rules.milled_permanent_battlefield import MILL_PERMANENT_ENTRY_CAPABILITY
from scripts.build_test_database import build_fixture_database
from scripts.compact_ci_dependencies import read_card_fixture
from native_database_fixture import finish_bound_native_database


CARD = "Bramble Familiar // Fetch Quest"
SILENT_KING = "Szarekh, the Silent King"


class CommittedMillBattlefieldTests(SelectedCatalogFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture_dir = ROOT / "tests/fixtures"
        support = {
            "ability-label-composition-cards.json": {"Forest"},
            "ability-source-counter-cards.json": {"Counterspell", "Grizzly Bears", "Humble", "Sol Ring"},
            "activation-public-state-cards.json": {"Flywheel Racer", "Island"},
            "activation-restriction-material-cards.json": {"Lightning Bolt"},
            "activation-result-views-cards.json": {"Llanowar Elves", "Memnite", "Ornithopter"},
            "activation-target-view-cards.json": {"Act of Treason", "Unsummon"},
            "activation-view-equivalence-cards.json": {"Stifle"},
            "any-number-target-cards.json": {"Pacifism"},
            "bound-effect-program-cards.json": {"Generic Bound Commander", "Generic Bound Plains"},
            "committed-milled-creature-tokens-cards.json": {"Rest in Peace"},
            "declared-attacker-controller-life-cards.json": {"Jace Beleren", "Invasion of Zendikar // Awakened Skyclave"},
            "mill-amount-replacement-cards.json": {"Bruvac the Grandiloquent"},
            "optional-life-cost-cards.json": {"Demon of Catastrophes"},
        }
        fixtures = [fixture_dir / "mill-committed-battlefield-cards.json"]
        for filename, names in support.items():
            document = read_card_fixture(fixture_dir / filename)
            cards = [card for card in document["cards"] if card["name"] in names]
            assert {card["name"] for card in cards} == names, filename
            ids = {card["oracle_id"] for card in cards}
            document["cards"] = cards
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            selected = folder / filename
            selected.write_text(json.dumps(document), encoding="utf-8", newline="\n")
            fixtures.append(selected)
        database = folder / "committed-mill-battlefield.sqlite3"
        build_fixture_database(fixtures, database)
        finish_bound_native_database(cls, database, deck_name="Choose one committed Mill card")

    def arrange_mill(self, game, names):
        cards = tuple(self.add(game.engine, name, zone="library", ref=f"mill-result-{i}")
                      for i, name in enumerate(names))
        library = game.state.players["A"].zones["library"]
        placed = {card.object_id for card in cards}
        library[:] = [object_id for object_id in library if object_id not in placed]
        library.extend(card.object_id for card in reversed(cards))
        return cards

    def _ready_mill_attacker(self, game):
        source = self.add(game.engine, SILENT_KING, ref="mill-attacker")
        source.acquired_control_turn_count = -1
        return source

    def test_silent_king_flying_and_attack_have_independent_registered_owners(self):
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.rules.milled_creature_land_to_hand import MILL_HAND_CAPABILITY

        card = self.db.lookup(SILENT_KING, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        flying, attack = ir.faces[0].nodes
        self.assertIn("combat.block.flying", flying.capability_dependencies)
        self.assertIn(MILL_HAND_CAPABILITY, attack.capability_dependencies)
        self.assertEqual(("creature.attacks", None), (attack.event, attack.target_schema))
        game = self.session(7011901)
        source = self._ready_mill_attacker(game)
        self.assert_closed(game, source)
        trigger, = (program for program in game.engine.semantics.programs_for_oracle(card.oracle_id)
                    if program.event == "creature.attacks")
        self.assertIn(CURRENT_ABILITY_FRAGMENT_COVERAGE, trigger.coverage)
        self.assertEqual({"field": "card", "op": "eq", "value": "$source.ref"}, trigger.event_condition)
        effect, = trigger.effects
        self.assertEqual(("mill", "$controller", 3), (effect["op"], effect["player"], effect["count"]))
        self.assertEqual({"schema_version": 4, "kind": "filtered_public_mill_to_hand", "count": 3,
                          "minimum": 0, "maximum": 1, "selector": "artifact creature or vehicle"},
                         effect["followup"])

        # The abbreviated source name binds only this permanent, even in a group attack.
        for defender in ("player", "walker", "battle", "other", "lost"):
            with self.subTest(defender=defender):
                game = self.session(7011902)
                source = self._ready_mill_attacker(game)
                other = self.add(game.engine, "Grizzly Bears")
                other.acquired_control_turn_count = -1
                target = "B"
                if defender == "walker":
                    walker = self.add(game.engine, "Jace Beleren", seat="B")
                    walker.counters["loyalty"] = 3
                    target = walker.ref
                elif defender == "battle":
                    battle = self.add(game.engine, "Invasion of Zendikar", seat="C")
                    battle.counters["defense"], battle.battle_protector = 3, "B"
                    target = battle.ref
                elif defender == "lost":
                    humble = self.add(game.engine, "Humble", zone="hand")
                scenario.prepare_checkpoint(self, game, source, mana={"C": 1, "W": 1})
                if defender == "lost":
                    self.cast_for(game, "A", humble, [source.ref])
                    self.resolve_top(game)
                attackers = [(other, "D")]
                if defender != "other":
                    attackers.append((source, target))
                self.attack(game, attackers)
                self.assertEqual(0 if defender in {"other", "lost"} else 1, self.trigger_count(game, source))
                self.assertFalse(any(event.code == "card.mill" for event in game.state.events))

    def test_silent_king_flying_restricts_actual_blockers_after_mill(self):
        for blocker in ("Ornithopter", "Six"):
            with self.subTest(blocker=blocker):
                game = self.session(7011903)
                source = self._ready_mill_attacker(game)
                ground = self.add(game.engine, "Grizzly Bears", seat="B")
                legal = self.add(game.engine, blocker, seat="B")
                cards = self.arrange_mill(game, ("Forest", "Grizzly Bears", "Sol Ring"))
                scenario.prepare_checkpoint(self, game, source, legal)
                self.attack(game, [(source, "B")])
                self.assertIsNone(self.resolve(game))
                self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard" for card in cards))
                self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
                before = authoritative_state_hash(game.state)
                scenario.rejected_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {ground.ref: source.ref}})
                self.assertEqual(before, authoritative_state_hash(game.state))
                scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {legal.ref: source.ref}})
                self.assertEqual([legal.object_id], game.state.combat.blockers[source.object_id])
                self.replay(game, load=True)

    def test_self_attack_mill_uses_original_controller_and_resolves_after_source_departure(self):
        for response in ("Unsummon", "Stifle"):
            with self.subTest(response=response):
                game = self.session(7011904)
                source = self.add(game.engine, SILENT_KING, seat="B", ref="borrowed-attacker")
                theft = self.add(game.engine, "Act of Treason", zone="hand")
                reply = self.add(game.engine, response, seat="C", zone="hand")
                self.add(game.engine, "Island", seat="C")
                first, second, last = self.arrange_mill(game, ("Memnite", "Forest", "Grizzly Bears"))
                scenario.prepare_checkpoint(self, game, source, reply, theft, mana={"C": 2, "R": 1})
                self.cast_for(game, "A", theft, [source.ref])
                self.resolve_top(game)
                self.assertEqual("A", game.state.cards[source.object_id].controller)
                self.attack(game, [(source, "D")])
                trigger, = game.state.stack
                self.assertEqual(("A", "triggered_ability"), (trigger.controller, trigger.kind))
                self.assertFalse(trigger.targets)
                self.assertEqual("library", game.state.cards[first.object_id].zone)
                self.cast_for(game, "C", reply, [source.ref if response == "Unsummon" else trigger.ref])
                self.resolve_top(game)
                game = self.replay(game, load=True)
                if response == "Stifle":
                    self.assertFalse(game.state.stack)
                    self.assertEqual("library", game.state.cards[first.object_id].zone)
                    self.assertFalse(any(event.code == "card.mill" for event in game.state.events))
                    continue
                self.assertEqual("hand", game.state.cards[source.object_id].zone)
                self.assertIn(source.object_id, game.state.players["B"].zones["hand"])
                decision = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                mill, = (event for event in game.state.events if event.code == "card.mill")
                self.assertEqual(("A", 3), (mill.details["player"], mill.details["count"]))
                self.assertEqual([first.ref, second.ref, last.ref], list(mill.details["objects"]))
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "cards": [first.ref]})
                self.assertIn(first.object_id, game.state.players["A"].zones["hand"])
                self.replay(game, load=True)

    def test_attack_mill_artifact_creature_or_vehicle_choice_is_private_optional_and_replayable(self):
        game = self.session(7011905)
        source = self._ready_mill_attacker(game)
        old = self.add(game.engine, "Memnite", ref="older-eligible", zone="graveyard")
        foreign = self.add(game.engine, "Ornithopter", seat="B", ref="foreign-eligible", zone="graveyard")
        creature, other, vehicle, fourth = self.arrange_mill(
            game, ("Memnite", "Grizzly Bears", "Flywheel Racer", "Ornithopter"))
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(source, "B")])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        decision = game.packet("pilot:A", full=True)["decision"]
        self.assertEqual({creature.ref, vehicle.ref}, {row["id"] for row in decision["ctx"]["objects"]})
        for seat in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = game.packet(seat, full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn(decision["cap"], json.dumps(packet))
        for seat, refs in (("B", [vehicle.ref]), ("A", [other.ref]), ("A", [foreign.ref]),
                           ("A", [old.ref]), ("A", [fourth.ref]), ("A", [creature.ref, vehicle.ref]),
                           ("A", [vehicle.ref, vehicle.ref]), ("A", ["forged"])):
            before = authoritative_state_hash(game.state)
            scenario.rejected_action(self, game.act, "pilot:" + seat, {"action_id": "choose", "cards": refs})
            self.assertEqual(before, authoritative_state_hash(game.state))
        for picked in (None, creature, vehicle):
            with self.subTest(choice=picked and picked.ref):
                resumed = self.replay(game, load=True)
                scenario.accepted_action(self, resumed.act, "pilot:A",
                                         {"action_id": "choose", "cards": [picked.ref] if picked else []})
                self.assertFalse(resumed.state.stack)
                self.assertEqual("library", resumed.state.cards[fourth.object_id].zone)
                for card in (old, foreign, creature, other, vehicle):
                    self.assertEqual("hand" if card is picked else "graveyard", resumed.state.cards[card.object_id].zone)
                for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    self.assertNotIn("hand", resumed.packet(viewer, full=True)["state"]["players"]["A"])
                self.replay(resumed, load=True)

    def test_attack_mill_filtered_hand_handles_short_empty_and_expanded_batches(self):
        for count in (0, 1, 6):
            with self.subTest(count=count):
                game = self.session(7011906 + count)
                source = self._ready_mill_attacker(game)
                if count == 6:
                    doubler = self.add(game.engine, "Bruvac the Grandiloquent", seat="B")
                    self.assert_closed(game, doubler)
                else:
                    for oid in tuple(game.state.players["A"].zones["library"]):
                        game.engine.move_card(oid, "exile", reason="Arrange short library", log=False)
                cards = self.arrange_mill(game, ["Memnite"] * count)
                scenario.prepare_checkpoint(self, game, source)
                self.attack(game, [(source, "B")])
                pending = self.resolve(game)
                self.assertTrue(game.state.players["A"].in_game)
                self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard" for card in cards))
                if not count:
                    self.assertIsNone(pending)
                    self.replay(game, load=True)
                    continue
                self.assertEqual("semantic.choice", pending.kind)
                offered = game.packet("pilot:A", full=True)["decision"]["ctx"]["objects"]
                self.assertEqual({card.ref for card in cards}, {row["id"] for row in offered})
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "cards": [cards[-1].ref]})
                self.assertEqual("hand", game.state.cards[cards[-1].object_id].zone)
                self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard" for card in cards[:-1]))
                self.replay(game, load=True)

    def test_attack_mill_filtered_hand_tracks_replaced_public_arrivals_and_incarnations(self):
        game = self.session(7011913)
        source = self._ready_mill_attacker(game)
        exile = self.add(game.engine, "Rest in Peace", seat="C")
        first, plain, last = self.arrange_mill(game, ("Flywheel Racer", "Sol Ring", "Memnite"))
        scenario.prepare_checkpoint(self, game, source, exile)
        self.attack(game, [(source, "D")])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertTrue(all(game.state.cards[c.object_id].zone == "exile" for c in (first, plain, last)))
        offered = game.packet("pilot:A", full=True)["decision"]["ctx"]["objects"]
        self.assertEqual({first.ref, last.ref}, {row["id"] for row in offered})
        for state in ("face_down", "returned"):
            with self.subTest(state=state):
                stale = self.replay(game, load=True)
                # Invalidate an offered incarnation without granting priority in the choice.
                card = stale.state.cards[first.object_id]
                if state == "face_down":
                    card.face_down = True
                else:
                    old_id = card.logical_object_id
                    stale.engine.move_card(card.object_id, "hand", reason="Invalidate Mill receipt")
                    stale.engine.move_card(card.object_id, "exile", reason="Return as a new incarnation")
                    self.assertNotEqual(old_id, stale.state.cards[card.object_id].logical_object_id)
                before = authoritative_state_hash(stale.state)
                scenario.rejected_action(self, stale.act, "pilot:A", {"action_id": "choose", "cards": [first.ref]})
                self.assertEqual(before, authoritative_state_hash(stale.state))
        resumed = self.replay(game, load=True)
        scenario.accepted_action(self, resumed.act, "pilot:A", {"action_id": "choose", "cards": [first.ref]})
        self.assertEqual("hand", resumed.state.cards[first.object_id].zone)
        self.assertEqual("exile", resumed.state.cards[last.object_id].zone)
        self.replay(resumed, load=True)

    def test_self_attack_mill_rejects_unrelated_events_and_rewritten_shapes(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.compiler.mill_templates import committed_mill_card_template
        from quorune.rules.milled_creature_land_to_hand import (
            FilteredMillHandChoice, MILL_HAND_CAPABILITY, mill_hand_node_capabilities, mill_hand_program_dependencies,
        )

        game = self.session(7011914)
        source = self._ready_mill_attacker(game)
        trigger, = (p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if p.event == "creature.attacks")
        effect, = trigger.effects
        spec = FilteredMillHandChoice.from_dict(effect["followup"])
        self.assertTrue(spec.eligible(["artifact", "creature"]))
        self.assertTrue(spec.eligible(["artifact"], ["vehicle"]))
        self.assertFalse(spec.eligible(["artifact"], ["equipment"]))
        self.assertFalse(spec.eligible(["creature"], ["shapeshifter"], ["Changeling"]))
        self.assertFalse(spec.eligible(["land"]))
        for delta in ({"minimum": False}, {"maximum": 2}, {"count": 4}, {"schema_version": 2}, {"unknown": 1}):
            changed = {**effect, "followup": {**effect["followup"], **delta}}
            self.assertFalse(mill_hand_node_capabilities((changed,), None))
        for changed in (replace(trigger, event="permanent.enter.self", event_condition=None),
                        replace(trigger, event="resolve", active_zone="stack", event_condition=None),
                        replace(trigger, event_condition=None), replace(trigger, active_zone="graveyard"),
                        replace(trigger, requires_arbiter=True), replace(trigger, ability_id="spell:front"),
                        replace(trigger, effects=[{**effect, "followup": {
                            **effect["followup"], "selector": "artifact or land",
                        }}]),
                        replace(trigger, effects=[{**effect, "player": "$target.0"}]),
                        replace(trigger, effects=[effect, {"op": "life", "player": "$controller", "delta": 1}])):
            with self.assertRaises(ValueError):
                mill_hand_program_dependencies(changed)
        remaining = tuple(cap for cap in trigger.capability_dependencies if cap != MILL_HAND_CAPABILITY)
        profile = "commander_review"
        withdrawn = replace(trigger, capability_dependencies=remaining,
                            capability_closure=self.registry.closure(remaining, profile=profile).to_dict())
        self.assertIn("capability:undeclared_runtime_dependency:" + MILL_HAND_CAPABILITY,
                      bind_semantic_program_runtime(withdrawn, capability_registry=self.registry, profile=profile)["blockers"])
        card = self.db.lookup(SILENT_KING, fuzzy=False)
        body = card.oracle_text.split("attacks, ")[1]
        for wrong in (body.replace("three", "four"), body.replace("may ", ""),
                      body.replace("artifact creature", "artifact or creature"),
                      body.replace("from among the cards milled this way", "from your graveyard"),
                      body.replace("creature card or Vehicle card from among the cards milled this way",
                                   "creature or vehicle card from among them"), body + " Draw a card."):
            self.assertIsNone(committed_mill_card_template(wrong))
        with patch("quorune.compiler.mill_templates.committed_mill_card_template", return_value=None):
            denied = compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile)
            self.assertNotEqual("exact", denied.status)

    def cast_fetch_quest(self, game, source):
        self.priority(game, "A")
        offers = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = f"cast:{source.ref}:face:Fetch Quest"
        offer, = (row for row in offers if row["id"] == action)
        result = game.act("pilot:A", {"action_id": offer["id"], "face": "Fetch Quest", "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))

    def retrace_action(self, game, card, face=None):
        record = self.db.by_oracle_id(card.oracle_id)
        alternate = face is not None and record.faces and face != record.faces[0]["name"]
        action_id = f"cast:{card.ref}" + (f":face:{face}" if alternate else "")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next((action for action in actions if action["id"] == action_id), None)

    def retrace_command(self, game, source, card, *, face=None, order=None):
        from quorune.rules.turn_cast_grant_model import TURN_CAST_GRANT_FIELD

        offer = self.retrace_action(game, card, face)
        self.assertIsNotNone(offer, (card.printed_name, face))
        options = [price for price in offer["cost_options"] if price.get("permission_source") == source.ref]
        if order is not None:
            self.assertEqual(2, len(options))
            options = [price for price in options if order in price["label"]]
        option, = options
        self.assertNotIn(TURN_CAST_GRANT_FIELD, option)
        command = {"action_id": offer["id"], "cost_option": option["id"], "pay": "auto"}
        if face is not None:
            command["face"] = face
        return command, option["choice_schema"]

    def reject_retrace(self, game, command, *, seat="A"):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act(f"pilot:{seat}", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_filtered_mill_keeps_the_source_receipt_and_printed_choice_limits(self):
        cases = (
            ("Midnight Tilling", None, ["Forest", "Grizzly Bears", "Sol Ring", "Unsummon"], (0, 1, 2), 1, 0),
            ("Dredger's Insight", None, ["Sol Ring", "Grizzly Bears", "Forest", "Pacifism"], (0, 1, 2), 1, 1),
            ("Thranduil, Sindarin Liege", "Silvan Rally", ["Forest", "Grizzly Bears", "Forest", "Sol Ring"], (0, 2), 2, 0),
            ("Picklock Prankster", "Free the Fae", ["Unsummon", "Forest", "Act of Treason", "Sol Ring"], (0, 2), 1, 0),
            ("Most Decrepit Old Bird", "Speak Secrets", ["Act of Treason", "Forest", "Sol Ring", "Unsummon"], (0, 3), 1, 0),
            ("Eerie Gravestone", "activate", ["Grizzly Bears", "Forest", "Unsummon", "Sol Ring"], (0,), 1, 0),
            ("Leyline Dowser", "activate", ["Unsummon"], (0,), 1, 0),
            ("Rick Jones, Destined Sidekick", "activate", ["Pacifism", "Forest", "Sol Ring", "Unsummon"], (0,), 1, 0),
            ("Transwarp Hub", None, ["Sol Ring", "Forest", "Grizzly Bears", "Sol Ring", "Forest"], (0, 3), 2, 0),
            ("Something Worth Saving", None, ["Forest", "Sol Ring", "Counterspell", "Unsummon"], (0, 1), 1, 1),
            ("Seed of Hope", None, ["Grizzly Bears", "Unsummon"], (0,), 1, 2),
            ("Greenhouse", "Rickety Gazebo", ["Forest", "Sol Ring", "Counterspell", "Unsummon"], (0, 1), 2, 0),
            ("T'Chaka, Venerable King", None, ["Forest", "Sol Ring", "Grizzly Bears"], (0, 1), 1, 0),
        )
        for index, (name, mode, cards, indices, maximum, life) in enumerate(cases):
            with self.subTest(card=name):
                game = self.session(7011860 + index)
                active = mode == "activate"
                source = self.add(game.engine, name, zone="battlefield" if active else "hand", ref="MILL")
                source.acquired_control_turn_count = -1
                prior = self.add(game.engine, cards[0], ref="PREVIOUS", zone="graveyard")
                milled = self.arrange_mill(game, cards)
                scenario.prepare_checkpoint(self, game, source, mana={"C": 3, "G": 2, "U": 2, "B": 1, "W": 1})
                self.priority(game, "A")
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                key = "activate:MILL:" if active else "cast:MILL" + (":face:" + mode if mode else "")
                offer = next(row for row in actions if row["id"].startswith(key))
                command = {"action_id": offer["id"], "pay": "auto"}
                if mode and not active:
                    command["face"] = mode
                if offer.get("cost_options"):
                    command["cost_option"] = offer["cost_options"][0]["id"]
                accepted = scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual(["A"], self.resolve(game).actors)
                rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["objects"]
                allowed = [milled[i].ref for i in indices]
                self.assertEqual(set(allowed), {row["id"] for row in rows})
                for viewer in "BCD":
                    self.assertIsNone(game.packet("pilot:" + viewer, full=True)["decision"])
                invalid = [("pilot:B", allowed[:1]), ("pilot:A", [prior.ref]), ("pilot:A", allowed[:1] * 2)]
                mandatory = mode in ("Free the Fae", "Speak Secrets")
                if mandatory:
                    invalid.append(("pilot:A", []))
                if len(allowed) > maximum:
                    invalid.append(("pilot:A", allowed))
                for who, selected in invalid:
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act(who, {"action_id": "choose", "cards": selected}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                if not mandatory:
                    branch = self.replay(game, load=True)
                    self.assertTrue(branch.act("pilot:A", {"action_id": "choose", "cards": []}).ok)
                    self.assertIsNone(self.resolve(branch))
                    self.assertTrue(all(branch.state.cards[c.object_id].zone == "graveyard" for c in milled))
                    self.assertEqual(40 if name == "Dredger's Insight" else 40 + life, branch.state.players["A"].life)
                game = self.replay(game, load=True)
                result = game.act("pilot:A", {"action_id": "choose", "cards": allowed[:maximum]})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                for card in milled:
                    self.assertEqual("hand" if card.ref in allowed[:maximum] else "graveyard", game.state.cards[card.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[prior.object_id].zone)
                self.assertEqual(40 + life, game.state.players["A"].life)
                self.replay(game, load=True)

    def test_five_card_permanent_mill_requires_its_optional_single_public_selection(self):
        from quorune.compiler.mill_templates import committed_mill_card_template
        from quorune.native_rules import native
        from quorune.rules.milled_creature_land_to_hand import MILL_HAND_CAPABILITY

        self.use_selected_catalog()
        card = self.db.lookup("Wasteful Harvest", fuzzy=False)
        self.assertEqual("d44627c0-1617-4706-bbeb-0169745364c7", card.oracle_id)
        self.assertEqual(("Instant", "{2}{G}"), (card.type_line, card.mana_cost))
        ruling, = self.db.rulings(card)
        self.assertIn('cards "milled this way" in exile', ruling.comment)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIsNone(node.target_schema)
        self.assertIn(MILL_HAND_CAPABILITY, node.capability_dependencies)
        effect, = node.effects
        self.assertEqual(("mill", "$controller", 5), (effect["op"], effect["player"], effect["count"]))
        self.assertEqual({"schema_version": 4, "kind": "filtered_public_mill_to_hand", "count": 5,
                          "minimum": 0, "maximum": 1, "selector": "permanent"}, effect["followup"])
        body = card.oracle_text.partition(" (")[0]
        self.assertEqual((5, 0, 1, "permanent"), native.ScopedCommittedMill.filtered_hand(body.casefold()))
        for wrong in (body.replace("five", "six"), body.replace("You may put", "Put"),
                      body.replace("a permanent card", "up to two permanent cards"),
                      body.replace("from among the cards milled this way", "from your graveyard"),
                      body.replace("a permanent card", "a target permanent card")):
            self.assertNotEqual(wrong, body)
            self.assertIsNone(committed_mill_card_template(wrong))

    def test_five_card_permanent_mill_selects_only_its_own_arrivals_and_replays(self):
        self.use_selected_catalog()
        full = ("Forest", "Unsummon", "Sol Ring", "Counterspell", "Grizzly Bears")
        for index, (names, zone, eligible) in enumerate((
            (full, "graveyard", (0, 2, 4)), (full, "exile", (0, 2, 4)),
            (full[:2], "graveyard", (0,)), (("Unsummon",), "graveyard", ()), ((), "graveyard", ()),
        )):
            with self.subTest(count=len(names), zone=zone):
                game = self.session(7011950 + index)
                spell = self.add(game.engine, "Wasteful Harvest", zone="hand")
                prior = self.add(game.engine, "Forest", ref="older-land", zone=zone)
                if zone == "exile":
                    self.assert_closed(game, self.add(game.engine, "Rest in Peace", seat="C"))
                if len(names) < 5:
                    for oid in tuple(game.state.players["A"].zones["library"]):
                        game.engine.move_card(oid, "exile", reason="Arrange short library", log=False)
                milled = self.arrange_mill(game, names)
                scenario.prepare_checkpoint(self, game, spell, mana={"C": 2, "G": 1})
                self.priority(game, "A")
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                offer = next(row for row in actions if row["id"] == "cast:" + spell.ref)
                library = list(game.state.players["A"].zones["library"])
                command = {"action_id": offer["id"], "pay": "auto"}
                before = authoritative_state_hash(game.state)
                scenario.rejected_action(self, game.act, "pilot:B", command)
                self.assertEqual(before, authoritative_state_hash(game.state))
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual(library, game.state.players["A"].zones["library"])
                self.assertEqual("priority", game.state.pending_decision.kind)
                pending = self.resolve(game)
                self.assertEqual(library[:len(library) - len(names)], game.state.players["A"].zones["library"])
                self.assertTrue(all(game.state.cards[c.object_id].zone == zone for c in milled))
                if not eligible:
                    self.assertIsNone(pending)
                    self.assertTrue(game.state.players["A"].in_game)
                    self.assertEqual(zone, game.state.cards[prior.object_id].zone)
                    self.replay(game, load=True)
                    continue
                self.assertEqual(["A"], pending.actors)
                allowed = [milled[i].ref for i in eligible]
                rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["objects"]
                self.assertEqual(set(allowed), {row["id"] for row in rows})
                for viewer in "BCD":
                    self.assertIsNone(game.packet("pilot:" + viewer, full=True)["decision"])
                if zone == "exile":
                    stale = self.replay(game, load=True)
                    old = stale.state.cards[milled[0].object_id]
                    identity = old.logical_object_id
                    stale.engine.move_card(old.object_id, "hand", reason="Invalidate the public arrival")
                    stale.engine.move_card(old.object_id, "exile", reason="Return as a new object")
                    self.assertNotEqual(identity, stale.state.cards[old.object_id].logical_object_id)
                    before = authoritative_state_hash(stale.state)
                    scenario.rejected_action(self, stale.act, "pilot:A", {"action_id": "choose", "cards": allowed[:1]})
                    self.assertEqual(before, authoritative_state_hash(stale.state))
                for actor, refs in (("B", allowed[:1]), ("A", [prior.ref]), ("A", [milled[1].ref]),
                                    ("A", allowed[:1] * 2), ("A", [allowed[0], allowed[-1]])):
                    before = authoritative_state_hash(game.state)
                    scenario.rejected_action(self, game.act, "pilot:" + actor, {"action_id": "choose", "cards": refs})
                    self.assertEqual(before, authoritative_state_hash(game.state))
                for selection in ([], allowed[-1:]):
                    branch = self.replay(game, load=True)
                    scenario.accepted_action(self, branch.act, "pilot:A", {"action_id": "choose", "cards": selection})
                    self.assertIsNone(self.resolve(branch))
                    for card in (*milled, prior):
                        self.assertEqual("hand" if card.ref in selection else zone, branch.state.cards[card.object_id].zone)
                    self.assertEqual(zone, branch.state.cards[spell.object_id].zone)
                    self.replay(branch, load=True)

    def test_filtered_mill_rejects_changed_schema_amount_selector_and_unknown_linkage(self):
        from quorune.rules.milled_creature_land_to_hand import FilteredMillHandChoice, mill_hand_node_capabilities
        from quorune.compiler.mill_templates import committed_mill_card_template

        spell = self.db.lookup("Picklock Prankster")
        text = spell.faces[1]["oracle_text"]
        _, (effect,), _, _ = committed_mill_card_template(text)
        spec = FilteredMillHandChoice.from_dict(effect["followup"])
        self.assertTrue(spec.eligible(["creature"], ["faerie"]))
        self.assertTrue(spec.eligible(["creature"], [], ["Changeling"]))
        self.assertFalse(spec.eligible(["creature"], ["elf"]))
        self.assertTrue(mill_hand_node_capabilities((effect,), None))
        for delta in ({"minimum": False}, {"maximum": 2}, {"selector": "instant"}, {"count": 3},
                      {"schema_version": 1}, {"extra": 1}):
            with self.subTest(delta=delta):
                changed = {**effect, "followup": {**effect["followup"], **delta}}
                self.assertFalse(mill_hand_node_capabilities((changed,), None))
        for wrong in (text.replace("four", "three"), text.replace("among the milled cards", "your graveyard"),
                      text.replace("Faerie", "Elf"), text + " Repeat this process."):
            self.assertNotEqual(wrong, text)
            self.assertIsNone(committed_mill_card_template(wrong))

    def test_graveyard_monarch_cost_requires_control_of_own_commander(self):
        for seat in "AB":
            with self.subTest(commander_owner=seat):
                game = self.session(7011900 + int(seat == "B"))
                source = self.add(game.engine, "T'Chaka, Venerable King", ref="KING", zone="graveyard")
                commander = game.state.players[seat].zones["command"][0]
                game.engine.move_card(commander, "battlefield", controller="A", log=False)
                scenario.prepare_checkpoint(self, game, source, mana={"C": 3})
                self.priority(game, "A")
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                offers = [r for r in actions if r["id"].startswith("activate:KING:")]
                if seat == "B":
                    self.assertFalse(offers)
                    self.assertIsNone(game.state.monarch)
                    continue
                offer, = offers
                answer = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": offer["id"], "pay": "auto"})
                self.assertEqual("exile", game.state.cards[source.object_id].zone)
                self.assertIsNone(game.state.monarch)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("A", game.state.monarch)
                self.replay(game, load=True)

    def test_six_retrace_uses_creature_and_land_milled_by_its_attack(self):
        game = self.session(7028100)
        source = self.add(game.engine, "Six")
        source.acquired_control_turn_count = -1
        self.add(game.engine, "Forest")
        self.add(game.engine, "Generic Bound Plains")
        land, milled, other = self.arrange_mill(game, ("Forest", "Grizzly Bears", "Generic Bound Plains"))
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(source, "B")])
        pending = self.resolve(game)
        self.assertEqual("semantic.choice", pending.kind)
        self.assertEqual({land.ref, other.ref}, {row["id"] for row in
            game.packet("pilot:A", full=True)["decision"]["ctx"]["objects"]})
        game = self.replay(game, load=True)
        selected = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "cards": [land.ref]})
        self.until(game, lambda session: session.state.phase == "postcombat_main")
        self.priority(game, "A")
        spell = game.state.cards[milled.object_id]
        self.assertEqual("graveyard", spell.zone)
        command, _ = self.retrace_command(game, source, spell)
        cast = scenario.accepted_action(self, game.act, "pilot:A", {**command, "discard_cards": [land.ref]})
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[milled.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[land.object_id].zone)
        self.replay(game, load=True)

    def test_six_retrace_retries_after_counter_and_keeps_discards_private(self):
        game = self.session(7028101)
        source = self.add(game.engine, "Six")
        spell = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        land = self.add(game.engine, "Forest", zone="hand", ref="retrace-first-land")
        later = self.add(game.engine, "Forest", zone="hand", ref="retrace-second-land")
        nonland = self.add(game.engine, "Lightning Bolt", zone="hand", ref="retrace-private-not-land")
        foe = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        game.state.players["B"].mana_pool["U"] = 2
        scenario.prepare_checkpoint(self, game, source, mana={"C": 2, "G": 2})
        first, choices = self.retrace_command(game, source, spell)
        self.assertIn(land.ref, choices["discard_cards"]["legal_refs"])
        self.assertNotIn(nonland.ref, choices["discard_cards"]["legal_refs"])
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(land.ref, json.dumps(game.packet(principal, full=True)))
        for selected in ([], [nonland.ref], [land.ref, later.ref]):
            self.reject_retrace(game, {**first, "discard_cards": selected})
        self.reject_retrace(game, {**first, "discard_cards": [land.ref]}, seat="B")
        cast = scenario.accepted_action(self, game.act, "pilot:A", {**first, "discard_cards": [land.ref]})
        self.assertEqual("graveyard", game.state.cards[land.object_id].zone)
        self.assertEqual("stack", game.state.cards[spell.object_id].zone)
        game = self.replay(game, load=True)
        self.cast_for(game, "B", foe, [game.state.stack[-1].ref])
        self.resolve_top(game)
        self.priority(game, "A")
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        current = game.state.cards[spell.object_id]
        retry, _ = self.retrace_command(game, source, current)
        self.assertNotEqual(first["cost_option"], retry["cost_option"])
        self.reject_retrace(game, {**retry, "cost_option": first["cost_option"], "discard_cards": [later.ref]})
        cast = scenario.accepted_action(self, game.act, "pilot:A", {**retry, "discard_cards": [later.ref]})
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[spell.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[later.object_id].zone)
        self.replay(game, load=True)

    def test_six_retrace_exact_cast_face_and_ordinary_additional_cost_compose(self):
        game = self.session(7028102)
        source = self.add(game.engine, "Six")
        familiar = self.add(game.engine, CARD, zone="graveyard")
        demon = self.add(game.engine, "Demon of Catastrophes", zone="graveyard")
        body = self.add(game.engine, "Grizzly Bears")
        land = self.add(game.engine, "Forest", zone="hand")
        later = self.add(game.engine, "Generic Bound Plains", zone="hand", ref="retrace-demon-land")
        scenario.prepare_checkpoint(self, game, source, demon, mana={"C": 8, "G": 2, "B": 2})
        front, _ = self.retrace_command(game, source, familiar, face="Bramble Familiar")
        back, _ = self.retrace_command(game, source, familiar, face="Fetch Quest")
        self.assertNotEqual(front["cost_option"], back["cost_option"])
        self.reject_retrace(game, {**back, "cost_option": front["cost_option"], "discard_cards": [land.ref]})
        cast = scenario.accepted_action(self, game.act, "pilot:A", {**front, "discard_cards": [land.ref]})
        self.resolve_top(game)
        self.priority(game, "A")
        command, choices = self.retrace_command(game, source, demon, order="sacrifice, then discard")
        self.assertIn(body.ref, choices["sacrifice_cards"]["legal_refs"])
        self.assertIn(source.ref, choices["sacrifice_cards"]["legal_refs"])
        self.assertIn(later.ref, choices["discard_cards"]["legal_refs"])
        other_order, _ = self.retrace_command(game, source, demon, order="discard, then sacrifice")
        self.assertNotEqual(command["cost_option"], other_order["cost_option"])
        self.reject_retrace(game, {**command, "sacrifice_cards": [body.ref], "discard_cards": [familiar.ref]})
        self.reject_retrace(game, {**command, "sacrifice_cards": [later.ref], "discard_cards": [later.ref]})
        cast = game.act("pilot:A", {**command, "sacrifice_cards": [source.ref], "discard_cards": [later.ref]})
        self.assertTrue(cast.ok, cast.summary)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[body.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[later.object_id].zone)
        self.assertEqual("stack", game.state.cards[demon.object_id].zone)
        self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[demon.object_id].zone)
        self.replay(game, load=True)

    def test_six_retrace_resumes_a_private_ordered_payment_replacement(self):
        game = self.session(7028105)
        source = self.add(game.engine, "Six")
        demon = self.add(game.engine, "Demon of Catastrophes", zone="graveyard")
        body = self.add(game.engine, "Grizzly Bears")
        land = self.add(game.engine, "Forest", zone="hand", ref="retrace-pending-private-land")
        self.add(game.engine, "Rest in Peace", seat="B", ref="retrace-first-rest")
        self.add(game.engine, "Rest in Peace", seat="C", ref="retrace-second-rest")
        scenario.prepare_checkpoint(self, game, mana={"C": 2, "B": 2})
        command, _ = self.retrace_command(game, source, demon, order="discard, then sacrifice")
        cast = game.act("pilot:A", {**command, "sacrifice_cards": [body.ref], "discard_cards": [land.ref]})
        self.assertTrue(cast.ok, cast.summary)
        for _ in range(2):
            self.assertEqual("replacement.order", game.state.pending_decision.kind)
            self.assertEqual("graveyard", game.state.cards[demon.object_id].zone)
            self.assertEqual("hand", game.state.cards[land.object_id].zone)
            self.assertEqual("battlefield", game.state.cards[body.object_id].zone)
            self.assertEqual(2, game.state.players["A"].mana_pool["B"])
            for seat in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                self.assertNotIn(land.ref, json.dumps(game.packet(seat, full=True)))
            game = self.replay(game, load=True)
            option = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"][0]
            choose = {"action_id": "choose", "replacement": option["id"]}
            self.reject_retrace(game, choose, seat="B")
            choice = scenario.accepted_action(self, game.act, "pilot:A", choose)
        self.assertEqual("stack", game.state.cards[demon.object_id].zone)
        self.assertEqual("exile", game.state.cards[land.object_id].zone)
        self.assertEqual("exile", game.state.cards[body.object_id].zone)
        self.replay(game, load=True)

    def test_six_retrace_tracks_current_control_and_withdraws_on_source_departure(self):
        from quorune.rules.casting.turn_cast_grants import current_turn_cast_grants

        game = self.session(7028103)
        source = self.add(game.engine, "Six", seat="B")
        spell = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="retrace-foreign")
        instant = self.add(game.engine, "Lightning Bolt", zone="graveyard")
        buried_land = self.add(game.engine, "Forest", zone="graveyard", ref="retrace-buried-land")
        land = self.add(game.engine, "Forest", zone="hand")
        theft = self.add(game.engine, "Act of Treason", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        game.state.players["B"].mana_pool["U"] = 1
        scenario.prepare_checkpoint(self, game, source, mana={"C": 3, "R": 1, "G": 1})
        self.assertIsNone(self.retrace_action(game, spell))
        self.assertFalse(current_turn_cast_grants(game.engine, "B", foreign))
        self.cast_for(game, "A", theft, [source.ref])
        self.resolve_top(game)
        self.priority(game, "A")
        self.assertEqual("A", game.state.cards[source.object_id].controller)
        command, _ = self.retrace_command(game, source, spell)
        for invalid in (foreign, instant, buried_land):
            self.assertFalse(current_turn_cast_grants(game.engine, "A", invalid))
        self.assertFalse(current_turn_cast_grants(game.engine, "A", buried_land, for_land=True))
        self.cast_for(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.priority(game, "A")
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertIsNone(self.retrace_action(game, spell))
        self.reject_retrace(game, {**command, "discard_cards": [land.ref]})
        self.assertEqual("hand", game.state.cards[land.object_id].zone)
        self.replay(game, load=True)

    def test_six_retrace_descriptor_preserves_earlier_default_and_requires_its_authority(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.compiler.turn_cast_grants import turn_cast_grant_handler
        from quorune.rules.turn_cast_grant_model import (
            TURN_CAST_RETRACE_CAPABILITY, TurnCastGrantSpec, permanent_type_graveyard_grant,
        )

        source = self.db.lookup("Six", fuzzy=False)
        text = source.oracle_text.splitlines()[-1]
        _, descriptor, _ = turn_cast_grant_handler(text)
        grant = descriptor["grant"]
        self.assertEqual(6, grant["schema_version"])
        self.assertEqual(grant, TurnCastGrantSpec.from_dict(grant).to_dict())
        self.assertIsNone(turn_cast_grant_handler(text.replace("During your turn,", "At any time,")))
        self.assertIsNone(turn_cast_grant_handler(text.replace("nonland permanent", "nonland")))
        with self.assertRaises(ValueError):
            TurnCastGrantSpec.from_dict({**grant, "schema_version": 1})
        legacy = turn_cast_grant_handler(
            "Once during each of your turns, you may cast a creature spell from your graveyard."
        )[1]["grant"]
        self.assertEqual(1, legacy["schema_version"])
        self.assertNotIn("source_scope", legacy)
        version_five = permanent_type_graveyard_grant().to_dict()
        self.assertEqual(5, version_five["schema_version"])
        for original in (legacy, version_five):
            self.assertEqual(original, TurnCastGrantSpec.from_dict(original).to_dict())
        game = self.session(7028104)
        card = self.add(game.engine, "Six")
        program, = (item for item in game.engine.semantics.programs_for_oracle(card.oracle_id)
                    if TURN_CAST_RETRACE_CAPABILITY in item.capability_dependencies)
        deps = tuple(cap for cap in program.capability_dependencies if cap != TURN_CAST_RETRACE_CAPABILITY)
        profile = "commander_review"
        withdrawn = replace(program, capability_dependencies=deps,
                            capability_closure=self.registry.closure(deps, profile=profile).to_dict())
        blocked = bind_semantic_program_runtime(withdrawn, capability_registry=self.registry, profile=profile)
        self.assertIn("capability:undeclared_runtime_dependency:" + TURN_CAST_RETRACE_CAPABILITY, blocked["blockers"])
        with patch("quorune.compiler.turn_cast_grants._GRANTED_RETRACE") as removed:
            removed.fullmatch.return_value = None
            residual = compile_oracle_card(source, capability_registry=self.registry, capability_profile=profile)
        self.assertTrue(any("have retrace" in item.text for item in residual.material_residuals))

    def test_compiler_shape_and_dependency_fail_closed(self):
        card = self.db.lookup(CARD)
        profile = "commander_review"

        def compile_card(registry):
            return compile_oracle_card(card, capability_registry=registry, capability_profile=profile)

        normal = compile_card(self.registry)
        self.assertEqual("exact", normal.status, normal.material_residuals)
        self.assertIn(MILL_PERMANENT_ENTRY_CAPABILITY, normal.faces[-1].nodes[0].capability_dependencies)
        with patch("quorune.compiler.mill_templates.committed_mill_card_template", return_value=None):
            self.assertNotEqual("exact", compile_card(self.registry).status)
        for dependency in (PUBLIC_MILLED_CARDS_CAPABILITY, MILL_PERMANENT_ENTRY_CAPABILITY):
            raw = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
            row = next(item for item in raw["capabilities"] if item["id"] == dependency)
            row.update(status="blocked", blockers=["Withdraw the exact committed Mill dependency"])
            untrusted = compile_card(CapabilityRegistry(raw))
            self.assertNotEqual("exact", untrusted.status)
            self.assertTrue(any(dependency in item for residual in untrusted.material_residuals
                                for item in residual.blockers))

    def test_original_creature_retains_mana_and_paid_discard_return(self):
        game = self.session(7011303)
        game.state.config.semantic_policy = "trusted_only"
        producer = self.add(game.engine, CARD, ref="bramble-mana")
        source = self.add(game.engine, CARD, ref="bramble-return")
        cost = self.add(game.engine, "Lightning Bolt", zone="hand")
        wrong = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 1})

        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        mana, = (row for row in actions if row["id"].startswith(f"activate:{producer.ref}:")
                 and row.get("mana_ability"))
        paid = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": mana["id"]})
        self.assertTrue(game.state.cards[producer.object_id].tapped)
        self.assertEqual(1, game.state.players["A"].mana_pool.get("G"))

        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        bounce, = (row for row in actions if row["id"].startswith(f"activate:{source.ref}:")
                   and not row.get("mana_ability"))
        before = authoritative_state_hash(game.state)
        denied = game.act("pilot:A", {"action_id": bounce["id"], "cost_cards": [wrong.ref], "pay": "auto"})
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        paid = game.act("pilot:A", {"action_id": bounce["id"], "cost_cards": [cost.ref], "pay": "auto"})
        self.assertTrue(paid.ok, paid.summary)
        self.assertEqual("graveyard", game.state.cards[cost.object_id].zone)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)


    def test_original_selects_one_public_card_then_aura_attachment_and_replays(self):
        game = self.session(7011301)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, CARD, zone="hand")
        old_land = self.add(game.engine, "Forest", zone="graveyard", ref="not-in-mill")
        first = self.add(game.engine, "Grizzly Bears", ref="attach-own")
        other = self.add(game.engine, "Grizzly Bears", seat="C", ref="attach-other")
        names = ["Llanowar Elves", "Lightning Bolt", "Pacifism", "Counterspell",
                 "Forest", "Sol Ring", "Lightning Bolt", "Forest"]
        cards = self.arrange_mill(game, names)
        scenario.prepare_checkpoint(self, game, source, mana={"C": 5, "G": 2})
        self.cast_fetch_quest(game, source)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard" for card in cards[:7]))
        self.assertEqual("library", game.state.cards[cards[-1].object_id].zone)
        public = json.dumps(game.packet("pilot:A", full=True)["decision"]["ctx"])
        for card in (cards[0], cards[2], cards[4]):
            self.assertIn(card.ref, public)
        for card in (old_land, cards[1], cards[3], cards[5], cards[6], cards[7]):
            self.assertNotIn(card.ref, public)
        waiting = game.packet("pilot:B", full=True).get("decision") or {}
        self.assertFalse(waiting.get("ctx", {}).get("legal", {}).get("actions", ()))
        game = self.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        for actor, command in (
            ("B", {"action_id": "choose", "card": cards[0].ref}),
            ("A", {"action_id": "choose", "card": old_land.ref}),
            ("A", {"action_id": "choose"}),
        ):
            self.assertFalse(game.act("pilot:" + actor, command).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        response = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "card": cards[2].ref})
        pending = game.state.pending_decision
        self.assertEqual(("aura.entry", ["A"]), (pending.kind, pending.actors))
        game = self.replay(game, load=True)
        chosen = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "aura_target": other.ref})
        aura = game.state.cards[cards[2].object_id]
        self.assertEqual(("battlefield", "A", other.object_id), (aura.zone, aura.controller, aura.attached_to))
        self.assertEqual("battlefield", game.state.cards[first.object_id].zone)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard"
                            for i, card in enumerate(cards[:7]) if i != 2))
        self.replay(game, load=True)

    def test_original_without_eligible_cards_continues_without_a_choice(self):
        game = self.session(7011302)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, CARD, zone="hand")
        preexisting = self.add(game.engine, "Llanowar Elves", zone="graveyard", ref="already-in-grave")
        cards = self.arrange_mill(game, ["Sol Ring", "Lightning Bolt", "Counterspell",
                                        "Sol Ring", "Counterspell", "Lightning Bolt", "Sol Ring"])
        scenario.prepare_checkpoint(self, game, mana={"C": 5, "G": 2})
        self.cast_fetch_quest(game, source)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard" for card in cards))
        self.assertEqual("graveyard", game.state.cards[preexisting.object_id].zone)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)


    def begin_ripples(self, game, *, active="A", first=True, mana=1):
        from quorune.engine import TURN_STEPS

        if mana:
            self.add(game.engine, "Generic Bound Plains", seat=active, ref="ripples-payment-land")
        self.prepare(game, actor=active, active=active)
        engine = game.engine
        engine.permissions.invalidate_current()
        game.state.pending_decision = None
        requested = ("precombat_main", "main") if first else ("postcombat_main", "main")
        phase = TURN_STEPS.index(requested)
        game.state.phase_index = phase - 1
        game.state.phase, game.state.step = TURN_STEPS[phase - 1]
        engine._grant_priority(active)
        engine.pump()
        self.checkpoint(game)
        self.until(game, lambda current: current.state.phase == requested[0] and current.state.step == requested[1])

    def test_ripples_pays_after_first_main_mill_selects_only_its_public_cards_and_replays(self):
        game = self.session(50501001)
        game.state.config.semantic_policy = "trusted_only"
        ripples = self.add(game.engine, "Ripples of Undeath")
        rest = self.add(game.engine, "Rest in Peace", seat="C")
        unrelated = self.add(game.engine, "Forest", zone="exile", ref="ripples-old-exile")
        private = self.add(game.engine, "Counterspell", seat="D", zone="hand", ref="ripples-private")
        cards = self.arrange_mill(game, ["Llanowar Elves", "Lightning Bolt", "Forest", "Sol Ring"])
        for card in (ripples, rest):
            self.assert_closed(game, card)
        self.begin_ripples(game)
        trigger, = game.state.stack
        self.assertEqual(ripples.object_id, trigger.source_object_id)
        self.assertEqual([], trigger.targets)
        life = game.state.players["A"].life

        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        self.assertEqual(["exile"] * 3 + ["library"], [game.state.cards[card.object_id].zone for card in cards])
        self.assertEqual(life, game.state.players["A"].life)
        self.assertFalse(game.state.cards["fixture:ripples-payment-land"].tapped)
        game = self.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:D", {"action_id": "choose", "pay": True}).ok)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "pay": 1}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

        payment = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "pay": True})
        self.assertEqual(life - 3, game.state.players["A"].life)
        self.assertTrue(game.state.cards["fixture:ripples-payment-land"].tapped)
        game = self.replay(game, load=True)
        offered = json.dumps(game.packet("pilot:A", full=True)["decision"]["ctx"])
        self.assertTrue(all(card.ref in offered for card in cards[:3]))
        self.assertNotIn(unrelated.ref, offered)
        self.assertNotIn(cards[3].ref, offered)
        self.assertNotIn(private.ref, offered)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "card": unrelated.ref}).ok)
        self.assertFalse(game.act("pilot:B", {"action_id": "choose", "card": cards[0].ref}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        selected = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "card": cards[1].ref})
        self.assertEqual("hand", game.state.cards[cards[1].object_id].zone)
        self.assertTrue(all(game.state.cards[card.object_id].zone == "exile" for card in (cards[0], cards[2], unrelated)))
        self.replay(game, load=True)

    def test_ripples_decline_unpayable_and_empty_mill_keep_their_own_boundaries(self):
        for case in ("decline", "life_missing", "mana_missing", "empty"):
            with self.subTest(case=case):
                game = self.session(50501002 + len(case))
                game.state.config.semantic_policy = "trusted_only"
                self.add(game.engine, "Ripples of Undeath")
                cards = self.arrange_mill(game, ["Forest", "Sol Ring", "Counterspell"])
                actor = game.state.players["A"]
                if case == "life_missing":
                    actor.life = 2
                if case == "empty":
                    for object_id in tuple(actor.zones["library"]):
                        game.engine.move_card(object_id, "graveyard", log=False)
                mana = 0 if case == "mana_missing" else 1
                self.begin_ripples(game, mana=mana)
                life = actor.life
                pending = self.resolve(game)
                if case in ("decline", "empty"):
                    self.assertEqual("semantic.choice", pending.kind)
                    result = game.act("pilot:A", {"action_id": "choose", "pay": case == "empty"})
                    self.assertTrue(result.ok, result.summary)
                else:
                    self.assertIsNone(pending)
                self.assertFalse(game.state.stack)
                actor = game.state.players["A"]
                self.assertEqual(life - (3 if case == "empty" else 0), actor.life)
                if mana:
                    self.assertEqual(case == "empty", game.state.cards["fixture:ripples-payment-land"].tapped)
                self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard" for card in cards))
                self.replay(game, load=True)

    def test_ripples_does_not_trigger_on_opponent_first_main_or_own_second_main(self):
        for active, first in (("B", True), ("A", False)):
            with self.subTest(active=active, first=first):
                game = self.session(50501013 + int(first))
                game.state.config.semantic_policy = "trusted_only"
                self.add(game.engine, "Ripples of Undeath")
                before = len(game.state.players["A"].zones["library"])
                self.begin_ripples(game, active=active, first=first)
                self.assertFalse(game.state.stack)
                self.assertEqual(before, len(game.state.players["A"].zones["library"]))
                self.replay(game, load=True)

    def test_ripples_exact_phase_price_and_mill_result_shape_fail_closed(self):
        from dataclasses import replace
        from test_fixed_public_alternative_costs import card_record
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.mill_paid_hand_return import MILL_PAID_HAND_CAPABILITY
        from test_controller_creature_keyword_absence import register_card

        text = ("At the beginning of your first main phase, mill three cards. Then you may pay "
                "{1} and 3 life. If you do, put a card from among those cards into your hand.")
        base = card_record(text, type_line="Enchantment", keywords=("Mill",))
        profile = "commander_review"
        def compile_source(source=base):
            return compile_oracle_card(source, capability_registry=self.registry, capability_profile=profile)

        ir = compile_source()
        self.assertEqual("exact", ir.status, ir.material_residuals)
        for changed in (text.replace("{1}", "{X}"), text.replace("3 life", "0 life"),
                        text.replace("those cards", "cards in your graveyard"), text.replace("three", "100")):
            self.assertNotEqual("exact", compile_source(replace(base, oracle_text=changed)).status)
        with patch("quorune.compiler.mill_templates.committed_mill_card_template", return_value=None):
            self.assertNotEqual("exact", compile_source().status)

        name = "Ripples of Undeath"
        report, semantics = register_card(self.db, self.registry, name)
        self.assertTrue(report["strict_capability_ready"], report)
        program, = semantics.programs_for_oracle(self.db.lookup(name).oracle_id)
        broken_condition = deepcopy(program.event_condition)
        broken_condition["all"][-1]["value"] = "postcombat_main"
        invalid = bind_semantic_program_runtime(replace(program, event_condition=broken_condition),
                                               capability_registry=self.registry, profile=profile)
        self.assertFalse(invalid["strict"], invalid)
        required = tuple(cap for cap in program.capability_dependencies if cap != MILL_PAID_HAND_CAPABILITY)
        invalid = bind_semantic_program_runtime(
            replace(program, capability_dependencies=required,
                    capability_closure=self.registry.closure(required, profile=profile).to_dict()),
            capability_registry=self.registry, profile=profile,
        )
        self.assertIn("capability:undeclared_runtime_dependency:" + MILL_PAID_HAND_CAPABILITY, invalid["blockers"])


    def test_ripples_short_mill_allows_exact_life_payment_before_state_based_loss(self):
        game = self.session(50501031)
        game.state.config.semantic_policy = "trusted_only"
        self.add(game.engine, "Ripples of Undeath")
        card, = self.arrange_mill(game, ["Forest"])
        actor = game.state.players["A"]
        for object_id in tuple(actor.zones["library"]):
            if object_id != card.object_id:
                game.engine.move_card(object_id, "graveyard", log=False)
        actor.life = 3
        self.begin_ripples(game)
        pending = self.resolve(game)
        self.assertEqual("semantic.choice", pending.kind)
        self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        payment = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "pay": True})
        actor = game.state.players["A"]
        self.assertEqual(0, actor.life)
        self.assertTrue(actor.in_game)
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        game = self.replay(game, load=True)
        moved = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "card": card.ref})
        self.assertFalse(game.state.players["A"].in_game)
        to_hand = next(event.event_id for event in game.state.events if event.code == "zone.move"
                       and card.object_id in event.changed_objects and event.details["to"] == "hand")
        elimination = next(event.event_id for event in game.state.events if event.code == "player.eliminated"
                           and event.actor == "A")
        self.assertLess(to_hand, elimination)
        self.assertEqual("outside", game.state.cards[card.object_id].zone)
        self.replay(game, load=True)

class CommittedAttackLandTests(InheritedNativeFixture, unittest.TestCase):
    """Exercise the attack instruction independently of other printed abilities."""

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        source = folder / "attack-land-to-hand.json"
        source.write_text(json.dumps({"schema_version": 1, "cards": [{
            "oracle_id": "00000000-0000-4891-8060-000000001717",
            "name": "Committed Mill Attacker", "layout": "normal", "type_line": "Creature — Treefolk",
            "oracle_text": "Whenever this creature attacks, mill three cards. You may put a land card from among them into your hand.",
            "mana_cost": "{2}{G}", "cmc": 3, "power": "2", "toughness": "4", "colors": ["G"],
            "color_identity": ["G"], "keywords": ["Mill"], "legalities": {"commander": "legal"},
        }], "rulings": []}), encoding="utf-8")
        support = ("bound-effect-program-cards", "combat-removal-cards", "committed-milled-creature-tokens-cards")
        database = folder / "committed-attack-land.sqlite3"
        build_fixture_database([source, *(ROOT / f"tests/fixtures/{name}.json" for name in support)], database)
        finish_bound_native_database(cls, database, deck_name="Committed attack land witness")

    def attack_group(self, seed, *, exile=False):
        game = self.session(seed)
        attacker = self.add(game.engine, "Committed Mill Attacker")
        attacker.acquired_control_turn_count = -1
        earlier = self.add(game.engine, "Generic Bound Plains", zone="graveyard", ref="earlier-milled-land")
        names = ("Generic Bound Plains", "Grizzly Bears", "Generic Bound Plains")
        cards = [self.add(game.engine, name, zone="library", ref=f"attack-actual-mill-{i}") for i, name in enumerate(names)]
        top = game.state.players["A"].zones["library"]
        for card in cards:
            top.remove(card.object_id)
        top.extend(card.object_id for card in reversed(cards))
        if exile:
            self.assert_closed(game, self.add(game.engine, "Rest in Peace", seat="C"))
        scenario.prepare_checkpoint(self, game, attacker)
        self.attack(game, [(attacker, "B")])
        self.assertEqual(1, self.trigger_count(game, attacker))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        return game, earlier, cards

    def test_attack_mill_offers_only_committed_lands_and_replays_a_single_choice(self):
        game, earlier, (first, creature, last) = self.attack_group(7011701)
        offered = game.packet("pilot:A", full=True)["decision"]["ctx"]["objects"]
        self.assertEqual({first.ref, last.ref}, {row["id"] for row in offered})
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertIsNone(game.packet(principal, full=True)["decision"])
        for principal, names in (("pilot:B", [first.ref]), ("pilot:A", [earlier.ref]),
                                 ("pilot:A", [creature.ref]), ("pilot:A", [first.ref, last.ref])):
            old = authoritative_state_hash(game.state)
            self.assertFalse(game.act(principal, {"action_id": "choose", "cards": names}).ok)
            self.assertEqual(old, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        chosen = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "cards": [last.ref]})
        self.assertEqual("hand", game.state.cards[last.object_id].zone)
        for card in (first, creature, earlier):
            self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        mill, = (event for event in game.state.events if event.code == "card.mill")
        self.assertEqual(3, mill.details["count"])
        self.replay(game, load=True)

    def test_attack_mill_follows_public_exile_incarnations_and_allows_decline(self):
        game, earlier, (first, creature, last) = self.attack_group(7011702, exile=True)
        self.assertEqual("graveyard", game.state.cards[earlier.object_id].zone)
        for card in (first, creature, last):
            self.assertEqual("exile", game.state.cards[card.object_id].zone)
            self.assertFalse(game.state.cards[card.object_id].face_down)
        view = game.packet("pilot:A", full=True)["decision"]["ctx"]["objects"]
        self.assertEqual({first.ref, last.ref}, {row["id"] for row in view})
        for selected in ([], [first.ref]):
            with self.subTest(has_selection=bool(selected)):
                branch = self.replay(game, load=True)
                choice = branch.act("pilot:A", {"action_id": "choose", "cards": selected})
                self.assertTrue(choice.ok, choice.summary)
                self.assertEqual("hand" if selected else "exile", branch.state.cards[first.object_id].zone)
                self.assertEqual("exile", branch.state.cards[last.object_id].zone)
                self.replay(branch, load=True)

    def test_attack_mill_requires_the_complete_original_result_and_runtime_dependency(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.milled_creature_land_to_hand import (
            MILL_ATTACK_LAND_CAPABILITY, MillAttackLandToHand, MillCreatureLandToHand,
            mill_hand_node_capabilities,
        )

        session = self.session(7011703)
        source = self.add(session.engine, "Committed Mill Attacker")
        card = self.db.lookup(source.printed_name, fuzzy=False)
        profile = "commander_review"
        result = compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile)
        self.assertEqual("exact", result.status, result.material_residuals)
        with patch("quorune.compiler.mill_templates.committed_mill_card_template", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(
                card, capability_registry=self.registry, capability_profile=profile).status)
        effect = MillAttackLandToHand().effect()
        self.assertEqual({"schema_version": 1, "kind": "choose_up_to_two_creature_or_land_to_hand"},
                         MillCreatureLandToHand().to_dict())
        self.assertFalse(mill_hand_node_capabilities(({**effect, "count": 4},), None))
        self.assertFalse(mill_hand_node_capabilities(({**effect, "followup": {
            "schema_version": 1, "kind": effect["followup"]["kind"],
        }},), None))
        program, = session.engine.semantics.programs_for_oracle(source.oracle_id)
        deps = tuple(cap for cap in program.capability_dependencies if cap != MILL_ATTACK_LAND_CAPABILITY)
        withdrawn = replace(program, capability_dependencies=deps,
                            capability_closure=self.registry.closure(deps, profile=profile).to_dict())
        self.assertIn("capability:undeclared_runtime_dependency:" + MILL_ATTACK_LAND_CAPABILITY,
                      bind_semantic_program_runtime(withdrawn, capability_registry=self.registry, profile=profile)["blockers"])


class TapCommittedMillNormalPlayTests(InheritedNativeFixture, unittest.TestCase):
    SOURCE = "Ledger of Fallen Leaves"
    SPELL = "Gather Young Reeds"
    DOUBLER = "Distant Echo Basin"
    MATERIAL = "{T}: Mill a card. You may play that card this turn."

    arrange_mill = CommittedMillBattlefieldTests.arrange_mill

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        commander = "Generic Bound Commander"
        plains = "Generic Bound Plains"
        cards = [row for row in base["cards"] if row["name"] in {commander, plains}]

        def row(index, name, kind, oracle):
            return {**base["cards"][0], "oracle_id": f"00000000-0000-4000-8000-{929400 + index:012d}",
                    "name": name, "type_line": kind, "oracle_text": oracle, "mana_cost": "{W}", "cmc": 1,
                    "colors": ["W"], "color_identity": ["W"], "power": None, "toughness": None, "keywords": []}

        cards.extend((
            row(0, cls.SOURCE, "Artifact", cls.MATERIAL),
            row(1, cls.SPELL, "Sorcery", "You gain 1 life."),
            row(2, cls.DOUBLER, "Enchantment", "If an opponent would mill one or more cards, they mill twice that many cards instead."),
        ))
        document = folder / "original-tap-mill-play.json"
        document.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf-8")
        path = folder / "original-tap-mill-play.sqlite3"
        build_fixture_database([document], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Independent tap mill and play", [
            DeckEntry(commander, 1, "commander"), DeckEntry(plains, 30),
        ], [commander])

    def test_exact_tap_ingress_reuses_the_shared_committed_mill_capability(self):
        from dataclasses import replace
        from quorune.rules.scoped_committed_mill import (
            COMMITTED_MILL_PLAY_CAPABILITY, COMMITTED_MILL_PLAY_KIND, scoped_committed_mill_effect,
        )

        source = self.db.lookup(self.SOURCE, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        result = compile_oracle_card(source, **options)
        self.assertEqual("exact", result.status, result.material_residuals)
        node, = result.faces[0].nodes
        self.assertEqual("activate", node.event)
        self.assertTrue(node.cost["tap_source"])
        self.assertIsNone(node.target_schema)
        self.assertIn(COMMITTED_MILL_PLAY_CAPABILITY, node.capability_dependencies)
        self.assertEqual(scoped_committed_mill_effect(COMMITTED_MILL_PLAY_KIND, 1), node.effects[0])
        for unsupported in ("{1}, {T}: Mill a card. You may play that card this turn.",
                            "{T}: Mill a card. You may play that card next turn."):
            with self.subTest(unsupported=unsupported):
                self.assertNotEqual("exact", compile_oracle_card(replace(source, oracle_text=unsupported), **options).status)
        with patch("quorune.compiler.tap_mill_turn_play.native_tap_mill_turn_play_body", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(source, **options).status)

    def test_actual_replaced_mill_grants_both_land_and_paid_spell_and_replays(self):
        game = self.session(929400)
        source = self.add(game.engine, self.SOURCE, ref="normal-play-mill-source")
        aura = self.add(game.engine, self.DOUBLER, seat="B", ref="opposing-mill-replacement")
        unrelated = self.add(game.engine, self.SPELL, zone="graveyard", ref="different-graveyard-incarnation")
        spell, land = self.arrange_mill(game, (self.SPELL, "Generic Bound Plains"))
        for card in (source, aura, spell):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"W": 1})
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")]
        chosen = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        for card in (spell, land):
            actual = game.state.cards[card.object_id]
            self.assertEqual("graveyard", actual.zone)
            permission = game.engine._temporary_play_permission("A", actual)
            self.assertIsNotNone(permission)
            self.assertFalse(permission["without_mana_cost"])
            self.assertIsNone(game.engine._temporary_play_permission("B", actual))
        self.assertIsNone(game.engine._temporary_play_permission("A", game.state.cards[unrelated.object_id]))
        self.priority(game, "A")
        played = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": f"play-land:{land.ref}"})
        self.cast(game, "A", spell)
        item = game.state.stack[-1]
        self.assertEqual(1, sum(item.mana_spent_counts.amounts))
        self.assertIsNone(self.resolve(game))
        self.assertIsNone(game.engine._temporary_play_permission("A", game.state.cards[spell.object_id]))
        self.assertEqual("battlefield", game.state.cards[land.object_id].zone)
        self.replay(game, load=True)
