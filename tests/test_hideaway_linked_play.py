"""Original Mosswort Bridge through native private choices and exact replay."""
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.hideaway_model import HIDEAWAY_PLAY_OPERATION, HIDEAWAY_SELECTION_VERSION, hideaway_selection_effect
from quorune.library_battlefield_model import RANDOM_REVEALED_CREATURE_ENTRY_VERSION, random_revealed_creature_entry_effect
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.land_play_permissions import land_play_permission_options
from quorune.rules.library_selection_capability_shapes import fixed_library_selection_node_capabilities
from quorune.zone_object_state import face_down_exile_viewers
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database


NAME = "Mosswort Bridge"
HEIGHTS = "Windbrisk Heights"


class HideawayLinkedPlayTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "hideaway.sqlite3"
        # A distinct test-only land exercises the modern keyword without
        # borrowing Mosswort's independent tapped-entry paragraph.
        original = ROOT / "tests/fixtures/hideaway-linked-play-cards.json"
        fixture = json.loads(original.read_text(encoding="utf-8"))
        land, = fixture["cards"]
        land.update(name="Modern Four Bridge", oracle_id="a2420029-7027-45ab-8702-000000000004",
                    oracle_text=land["oracle_text"].replace("This land enters tapped.\n", ""))
        fixture["rulings"] = []
        fixture["source"] = "Synthetic modern Hideaway land"
        modern = path.with_suffix(".json")
        modern.write_text(json.dumps(fixture), encoding="utf-8")
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/chosen-type-event-cards.json",
            ROOT / "tests/fixtures/equipped-color-upkeep-counter-cards.json",
            ROOT / "tests/fixtures/fixed-qualified-stack-copy-cards.json",
            ROOT / "tests/fixtures/next-personal-turn-protection-cards.json",
            ROOT / "tests/fixtures/resolution-mana-choice-cards.json",
            original, modern,
            ROOT / "tests/fixtures/precons-wave1-cards.json",
            ROOT / "tests/fixtures/activation-target-view-cards.json",
            ROOT / "tests/fixtures/precons-finish-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Native Hideaway", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def command(self, game, actor, command):
        result = game.act(f"pilot:{actor}", command)
        self.assertTrue(result.ok, result.summary)

    def rejected(self, game, actor, command):
        previous = authoritative_state_hash(game.state)
        self.assertFalse(game.act(f"pilot:{actor}", command).ok)
        self.assertEqual(previous, authoritative_state_hash(game.state))

    def actions(self, game, actor):
        return game.packet(f"pilot:{actor}", full=True)["decision"]["ctx"]["legal"]["actions"]

    def exile_row(self, game, actor, card):
        packet = game.packet(f"pilot:{actor}", full=True)
        rows = packet["state"]["players"][card.owner]["ex"]
        return next(row for row in rows if row["id"] == card.ref)

    def assert_hidden_exile(self, game, actor, card):
        row = self.exile_row(game, actor, card)
        self.assertEqual("?", row["n"])
        self.assertNotIn("cid", row)

    def turn(self, game, actor):
        original = game.state.players[actor].turns_begun
        commands = {
            "priority": {"action_id": "pass"},
            "combat.attackers": {"action_id": "attack", "attackers": {}},
            "combat.blockers": {"action_id": "block", "blocks": {}},
        }
        for _ in range(240):
            if (game.state.active_player == actor and game.state.priority_player == actor
                    and game.state.phase == "precombat_main" and game.state.players[actor].turns_begun > original):
                return
            pending = game.state.pending_decision
            self.assertIn(pending.kind, commands)
            result = game.act(game.pending_principals()[0], commands[pending.kind])
            self.assertTrue(result.ok, result.summary)
        self.fail("The next ordinary main phase did not arrive")

    def setup(self, seed, *, selected_name="Grizzly Bears", power=10, land=NAME, mana="Forest"):
        game = self.session(seed)
        transitions = ZoneTransitionOwner(game.engine)
        for player in game.state.players.values():
            for object_id in player.zones["hand"][:2]:
                transitions.move_card(object_id, "library", reason="Seed fixture library", semantic_events=False)
        bridge = self.add(game.engine, land, zone="hand")
        self.add(game.engine, mana, ref="hideaway-green-mana")
        creature = self.add(game.engine, "Grizzly Bears")
        creature.counters["+1/+1"] = power - 2
        selected = self.add(game.engine, selected_name, zone="library", ref="hideaway-selected")
        for name in ("Plains", "Island", "Wastes"):
            self.add(game.engine, name, zone="library", ref="hideaway-top-" + name.casefold())
        return game, bridge, selected, creature

    def enter_and_choose(self, game, bridge, selected, *, intervene=None, tapped=True, viewers="A"):
        self.prepare(game)
        self.checkpoint(game)
        play, = [row for row in self.actions(game, "A") if row.get("kind") == "play_land" and row.get("card") == bridge.ref]
        self.command(game, "A", {"action_id": play["id"]})
        self.assertEqual(tapped, game.state.cards[bridge.object_id].tapped)
        if intervene is not None:
            intervene()
        pending = self.resolve(game)
        self.assertEqual("semantic.choice", pending.kind)
        context = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual("fixed_library_selection", context["operation"])
        self.assertEqual(4, len(context["objects"]))
        remainder_refs = {row["id"] for row in context["objects"]} - {selected.ref}
        for seat in "BCD":
            foreign = json.dumps(game.packet(f"pilot:{seat}", full=True))
            for ref in remainder_refs | {selected.ref}:
                self.assertNotIn(ref, foreign)
        self.rejected(game, "C", {"action_id": "choose", "cards": [selected.ref]})
        self.rejected(game, "A", {"action_id": "choose", "cards": []})
        self.rejected(game, "A", {"action_id": "choose", "cards": {
            "exile": [selected.ref], "bottom": sorted(remainder_refs),
        }})
        game = self.replay(game, load=True)
        self.command(game, "A", {"action_id": "choose", "cards": [selected.ref]})
        self.assertIsNone(self.resolve(game))
        exiled = game.state.cards[selected.object_id]
        self.assertTrue(exiled.face_down)
        self.assertEqual("exile", exiled.zone)
        self.assertEqual(set(viewers), face_down_exile_viewers(game.state, exiled))
        remainder = game.state.players["A"].zones["library"][:3]
        self.assertEqual(remainder_refs, {game.state.cards[object_id].ref for object_id in remainder})
        for seat in "ABCD":
            if seat in viewers:
                self.assertEqual(exiled.printed_name, self.exile_row(game, seat, exiled)["n"])
            else:
                self.assert_hidden_exile(game, seat, exiled)
        return game

    def activate(self, game, bridge, actor="A"):
        self.priority(game, actor)
        action = f"activate:{bridge.ref}:ab4"
        self.assertIn(action, [row["id"] for row in self.actions(game, actor)])
        self.command(game, actor, {"action_id": action, "pay": "auto"})
        self.assertTrue(game.state.cards[bridge.object_id].tapped)

    def play_link(self, game, selected, *, actor="A", kind=None):
        pending = self.resolve(game)
        self.assertEqual("semantic.choice", pending.kind)
        context = game.packet(f"pilot:{actor}", full=True)["decision"]["ctx"]
        self.assertEqual(HIDEAWAY_PLAY_OPERATION, context["operation"])
        option, = [row for row in context["cast_options"]
                   if row["card"] == selected.ref and (kind is None or row.get("kind") == kind)]
        command = {"action_id": "choose", "choice": "play", "cast": {"cost_option": option["id"]}}
        self.rejected(game, "C", command)
        self.rejected(game, actor, {**command, "cast": {**command["cast"], "card": "outside-the-hideaway-link"}})
        game = self.replay(game, load=True)
        self.command(game, actor, command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[selected.object_id].zone)
        self.assertFalse(game.state.cards[selected.object_id].face_down)
        self.replay(game, load=True)
        return game

    def windbrisk_attack(self, seed, count):
        game, bridge, selected, first = self.setup(seed, land=HEIGHTS, mana="Plains", power=2 if count == 3 else 10)
        attackers = [first] + [self.add(game.engine, "Grizzly Bears", ref=f"attacker-{i}") for i in range(2)]
        game = self.enter_and_choose(game, bridge, selected)
        self.turn(game, "A")
        for _ in range(32):
            if game.state.pending_decision.kind == "combat.attackers":
                break
            self.assertEqual("priority", game.state.pending_decision.kind)
            result = game.act(game.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual("combat.attackers", game.state.pending_decision.kind)
        command = {"action_id": "attack", "attackers": {card.ref: "B" for card in attackers[:count]}}
        self.rejected(game, "C", command)
        self.command(game, "A", command)
        self.activate(game, bridge)
        return game, selected

    def test_spinerock_recipient_damage_replay(self):
        for defender in ("B", "C"):
            with self.subTest(defender=defender):
                game, bridge, selected, first = self.setup(
                    7027600, land="Spinerock Knoll", mana="Mountain", power=4,
                )
                second = self.add(game.engine, "Grizzly Bears", ref="knoll-second")
                second.counters["+1/+1"] = 1
                game = self.enter_and_choose(game, bridge, selected)
                self.turn(game, "A")
                for _ in range(96):
                    pending = game.state.pending_decision
                    if game.state.phase == "postcombat_main":
                        break
                    if pending.kind == "combat.attackers":
                        self.command(game, "A", {"action_id": "attack", "attackers": {
                            first.ref: "B", second.ref: defender,
                        }})
                        continue
                    command = {"priority": {"action_id": "pass"},
                               "combat.blockers": {"action_id": "block", "blocks": {}}}[pending.kind]
                    result = game.act(game.pending_principals()[0], command)
                    self.assertTrue(result.ok, result.summary)
                self.assertEqual("postcombat_main", game.state.phase)
                self.activate(game, bridge)
                if defender == "B":
                    self.play_link(game, selected)
                else:
                    self.assertIsNone(self.resolve(game))
                    self.assert_hidden_exile(game, "C", selected)
                    self.replay(game, load=True)

    def test_spinerock_withdrawal_and_mutation(self):
        from quorune.hideaway_model import HIDEAWAY_DAMAGE_CAPABILITY, hideaway_damage_effect
        from quorune.rules.hideaway_play import hideaway_play_activation_capabilities

        record = self.db.lookup("Spinerock Knoll")
        self.assert_requires_capability(record.oracle_id, HIDEAWAY_DAMAGE_CAPABILITY)
        from quorune.compiler import hideaway_nodes
        def compile_card():
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        self.assertEqual("exact", compile_card().status)
        with patch.object(hideaway_nodes, "hideaway_play_template", return_value=None):
            self.assertTrue(compile_card().material_residuals)
        for old, new in (("7 or more", "6 or more"), ("{R}, {T}", "{W}, {T}")):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
            self.assertTrue(compile_oracle_card(
                changed, capability_registry=self.registry, capability_profile="commander_review",
            ).material_residuals)
        effect = dict(hideaway_damage_effect(), minimum_opponent_damage_this_turn=7.0)
        self.assertFalse(hideaway_play_activation_capabilities(
            effects=(effect,), target_schema=None, active_zone="battlefield", cost_schema={"text": "{R}, {T}"},
        ))


    def test_linked_spell_withdrawal_and_mutation(self):
        from quorune.compiler import hideaway_nodes
        from quorune.hideaway_model import LINKED_SPELL_CAPABILITY

        record = self.db.lookup("Izzet Chemister")
        self.assert_requires_capability(record.oracle_id, LINKED_SPELL_CAPABILITY)

        def compile_card(card):
            return compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")

        with patch.object(hideaway_nodes, "hideaway_play_template", return_value=None):
            self.assertTrue(compile_card(record).material_residuals)
        for before, after in (("any number", "one"), ("{1}{R}", "{2}{R}")):
            self.assertTrue(compile_card(replace(record, oracle_text=record.oracle_text.replace(before, after))).material_residuals)
        ir = compile_card(record)
        self.assertEqual(2, sum("spell_pair" in effect for node in ir.faces[0].nodes for effect in node.effects))
        from quorune.rules.hideaway_play import linked_spell_producer
        producer, = [node for node in ir.faces[0].nodes if node.effects
                     and node.effects[0].get("op") == "exile_public_graveyard_card"]
        self.assertTrue(linked_spell_producer(producer, marked=True))
        stale = replace(producer, effects=({**producer.effects[0], "spell_pair": "foreign"},))
        self.assertFalse(linked_spell_producer(stale, marked=True))

    def test_linked_spell_intent_requires_exact_pair_and_source(self):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.hideaway_model import LINKED_SPELL_PAIR
        from quorune.semantic_runtime.zone_move_intent import ExilePublicGraveyardCardIntent

        source = ContinuousObjectIdentity("source", "source:1")
        intent = ExilePublicGraveyardCardIntent("A", "spell", "exile", linked_source=source,
                                               linked_pair=LINKED_SPELL_PAIR)
        with self.assertRaises(ValueError):
            replace(intent, linked_pair=LINKED_SPELL_PAIR + ":foreign")
        with self.assertRaises(ValueError):
            replace(intent, linked_source=None)

    def test_linked_spell_sacrifice_rollback_and_replay(self):
        game = self.session(7027519)
        transitions = ZoneTransitionOwner(game.engine)
        for player in game.state.players.values():
            for object_id in player.zones["hand"][:2]:
                transitions.move_card(object_id, "library", reason="Seed fixture library", semantic_events=False)
        source = self.add(game.engine, "Izzet Chemister")
        self.assert_closed(game, source)
        cards = [self.add(game.engine, "Divergent Growth", zone="graveyard", ref=f"linked-{index}")
                 for index in range(2)]
        wrong = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        for index in range(2):
            self.add(game.engine, "Mountain", ref=f"linked-red-{index}")
        self.prepare(game, mana={})
        self.checkpoint(game)
        for card in cards:
            self.priority(game, "A")
            action = {"action_id": f"activate:{source.ref}:ab2", "pay": "auto"}
            self.rejected(game, "A", {**action, "targets": [wrong.ref]})
            self.command(game, "A", {**action, "targets": [card.ref]})
            self.assertIsNone(self.resolve(game))
            self.assertEqual("exile", game.state.cards[card.object_id].zone)
            self.turn(game, "A")
        self.command(game, "A", {"action_id": f"activate:{source.ref}:ab3", "pay": "auto"})
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["cast_options"]
        self.assertEqual({c.ref for c in cards}, {row["card"] for row in options})
        option = next(row for row in options if row["card"] == cards[1].ref)
        command = {"action_id": "choose", "choice": "play", "cast": {"cost_option": option["id"]}}
        self.rejected(game, "B", command)
        self.rejected(game, "A", {**command, "cast": {"cost_option": "foreign"}})
        game = self.replay(game, load=True)
        self.command(game, "A", command)
        self.assertEqual("stack", game.state.cards[cards[1].object_id].zone)
        self.rejected(game, "A", command)
        self.command(game, "A", {"action_id": "choose", "choice": "decline"})
        self.assertEqual("exile", game.state.cards[cards[0].object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[cards[1].object_id].zone)
        self.replay(game, load=True)

    def test_windbrisk_resolution_privacy_rollback_and_replay(self):
        game, selected = self.windbrisk_attack(7027570, 3)
        self.assert_hidden_exile(game, "C", selected)
        self.play_link(game, selected)

    def test_windbrisk_three_distinct_attackers_across_combats(self):
        from quorune.card_programs import runtime
        from quorune.rules.hideaway_play import _hideaway_qualified

        game, selected = self.windbrisk_attack(7027580, 3)
        history = runtime.current_turn_history_events(
            game.state.turn_history, turn_sequence=game.state.turn_sequence, kind="creature_attacked",
        )
        first, second, third = history
        # Replay a second declaration by the same object alongside a new attacker.
        with patch.object(runtime, "current_turn_history_events", return_value=(first, second, first, third)):
            self.assertTrue(_hideaway_qualified(game.engine, game.state.stack[-1]))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.command(game, "A", {"action_id": "choose", "choice": "decline"})
        self.assertIsNone(self.resolve(game))
        self.assert_hidden_exile(game, "C", selected)
        self.replay(game, load=True)

    def test_windbrisk_repeated_or_entered_attacking_does_not_qualify(self):
        from quorune.card_programs import runtime
        from quorune.rules.hideaway_play import _hideaway_qualified

        game, selected = self.windbrisk_attack(7027590, 2)
        first, second = runtime.current_turn_history_events(
            game.state.turn_history, turn_sequence=game.state.turn_sequence, kind="creature_attacked",
        )
        # An entrant has no declaration record. An opponent's declaration does not qualify A.
        from types import SimpleNamespace
        foreign = SimpleNamespace(actor="B", object_incarnation="foreign-attacker")
        with patch.object(runtime, "current_turn_history_events", return_value=(first, second, first, foreign)):
            self.assertFalse(_hideaway_qualified(game.engine, game.state.stack[-1]))
        self.assertIsNone(self.resolve(game))
        self.assert_hidden_exile(game, "C", selected)
        self.replay(game, load=True)

    def test_windbrisk_closed_price_and_history_mutation(self):
        from quorune.compiler import hideaway_nodes
        from quorune.hideaway_model import hideaway_attack_effect
        from quorune.rules.hideaway_play import hideaway_play_activation_capabilities

        from quorune.hideaway_model import HIDEAWAY_ATTACK_CAPABILITY
        record = self.db.lookup(HEIGHTS)
        self.assert_requires_capability(record.oracle_id, HIDEAWAY_ATTACK_CAPABILITY)
        def compile_card(card):
            return compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")

        self.assertEqual("exact", compile_card(record).status)
        with patch.object(hideaway_nodes, "hideaway_play_template", return_value=None):
            self.assertTrue(compile_card(record).material_residuals)
        for before, after in (("three or more", "two or more"), ("{W}, {T}", "{G}, {T}")):
            self.assertTrue(compile_card(replace(record, oracle_text=record.oracle_text.replace(before, after))).material_residuals)
        effect = hideaway_attack_effect()
        effect["turn_condition"]["amount"] = 3.0
        self.assertFalse(hideaway_play_activation_capabilities(
            effects=(effect,), target_schema=None, active_zone="battlefield", cost_schema={"text": "{W}, {T}"},
        ))

    def test_mosswort_strict_shape_and_unrepresented_neighbors(self):
        record = self.db.lookup(NAME)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertIn(HIDEAWAY_SELECTION_VERSION, [effect.get("schema_version")
                                                 for node in ir.faces[0].nodes for effect in node.effects])
        self.assertIn(HIDEAWAY_PLAY_OPERATION, [effect["op"] for node in ir.faces[0].nodes for effect in node.effects])
        for before, after in (("Hideaway 4", "Hideaway 5"), ("10 or greater", "9 or greater")):
            modified = replace(record, oracle_text=record.oracle_text.replace(before, after))
            other = compile_oracle_card(modified, capability_registry=self.registry, capability_profile="commander_review")
            self.assertTrue(other.material_residuals)
        from quorune.compiler import hideaway_nodes

        for producer in ("hideaway_keyword_node", "hideaway_play_template"):
            with patch.object(hideaway_nodes, producer, return_value=None):
                other = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
                self.assertTrue(other.material_residuals, producer)
        game = self.session(7027500)
        self.assert_closed(game, self.add(game.engine, NAME))

    def test_mosswort_fixed_selection_keeps_revealed_creature_version_separate(self):
        def dependencies(effect):
            return fixed_library_selection_node_capabilities(
                effects=(effect,), target_schema=None, mechanic_ids=("fixed-library-selection",),
            )

        hideaway = hideaway_selection_effect()
        creature = random_revealed_creature_entry_effect(4)
        self.assertEqual(
            (HIDEAWAY_SELECTION_VERSION, RANDOM_REVEALED_CREATURE_ENTRY_VERSION),
            (hideaway["schema_version"], creature["schema_version"]),
        )
        self.assertTrue(dependencies(hideaway))
        self.assertTrue(dependencies(creature))
        self.assertFalse(dependencies({**hideaway, "schema_version": RANDOM_REVEALED_CREATURE_ENTRY_VERSION}))
        self.assertFalse(dependencies({**creature, "schema_version": HIDEAWAY_SELECTION_VERSION}))

    def test_hideaway_four_needs_independent_tapped_entry(self):
        for land, tapped in ((NAME, True), ("Modern Four Bridge", False)):
            with self.subTest(land=land):
                game, bridge, selected, _ = self.setup(7027504, land=land)
                game = self.enter_and_choose(game, bridge, selected, tapped=tapped)
                replayed = self.replay(game, load=True)
                self.assertEqual(tapped, replayed.state.cards[bridge.object_id].tapped)

    def test_hideaway_land_program_preserves_reviewed_wire_contract(self):
        from quorune.hideaway_model import validate_hideaway_selection

        ir = compile_oracle_card(self.db.lookup(NAME), capability_registry=self.registry,
                                 capability_profile="commander_review")
        node, = [node for node in ir.faces[0].nodes if node.event == "permanent.enter.self"]
        self.assertTrue(node.exact)
        self.assertEqual("hideaway-private-four-v1", node.template_id)
        self.assertCountEqual((
            "trigger.keyword.hideaway", "library.select.fixed_controller",
            "zone.change.destination_replacement", "zone.exile.linked_ability_pair",
        ), node.capability_dependencies)
        expected = {
            "op": "fixed_library_selection", "schema_version": 35, "player": "$controller",
            "look_count": 4, "public_reveal": False, "selected_reveal": False,
            "selection_policy": "fixed_any", "minimum": 1, "maximum": 1, "predicate_groups": [],
            "remainder_destination": "library_bottom", "remainder_order": "random",
            "selected_destination": "exile_face_down_hideaway",
        }
        self.assertEqual((expected,), node.effects)
        decoded = validate_hideaway_selection(expected, player="$controller")
        self.assertFalse(decoded.nonland)
        self.assertEqual(expected, decoded.effect())
        self.assertEqual(node.template_id, decoded.template_id)
        for marker in (False, 0, 1, "land"):
            with self.subTest(marker=marker), self.assertRaises(ValueError):
                validate_hideaway_selection({**expected, "nonland_source": marker}, player="$controller")

    def _registry_without(self, *capability_ids):
        from quorune.rules.capabilities import CapabilityRegistry

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        excluded = set(capability_ids)
        while True:
            dependents = {
                row["id"] for row in raw["capabilities"]
                if row["id"] not in excluded and excluded.intersection(row.get("dependencies", ()))
            }
            if not dependents:
                break
            excluded.update(dependents)
        raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] not in excluded]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.registry.evidence_fingerprint)
        return stripped

    def test_hideaway_numbered_keyword_requires_independent_authority(self):
        record = self.db.lookup(NAME)
        stripped = self._registry_without("trigger.keyword.hideaway_numbered")
        for text in ("Hideaway 5", record.oracle_text.splitlines()[0].replace(
                "Hideaway 4", "Hideaway 5").replace("top four", "top five")):
            ir = compile_oracle_card(replace(record, oracle_text=text),
                                     capability_registry=self.registry, capability_profile="commander_review")
            trigger, = [node for node in ir.faces[0].nodes if node.event == "permanent.enter.self"]
            self.assertEqual(5, trigger.effects[0]["look_count"])
            self.assertIn("trigger.keyword.hideaway_numbered", trigger.capability_dependencies)
            self.assertTrue(trigger.exact)
            self.assertFalse(ir.material_residuals)
            stripped_ir = compile_oracle_card(replace(record, oracle_text=text),
                                              capability_registry=stripped, capability_profile="commander_review")
            stripped_trigger, = [node for node in stripped_ir.faces[0].nodes if node.event == "permanent.enter.self"]
            self.assertFalse(stripped_trigger.exact)
            self.assertTrue(stripped_ir.material_residuals)
        for text in ("Hideaway", "Hideaway 0", "Hideaway 05", "Hideaway X"):
            with self.subTest(text=text):
                ir = compile_oracle_card(replace(record, oracle_text=text),
                                         capability_registry=self.registry, capability_profile="commander_review")
                self.assertFalse(any(effect.get("schema_version") == HIDEAWAY_SELECTION_VERSION
                                     for node in ir.faces[0].nodes for effect in node.effects))
        for count in (False, True, 0, -1, "5", 5.0, None):
            with self.subTest(count=count), self.assertRaises(ValueError):
                hideaway_selection_effect(look_count=count)

    def test_hideaway_program_cannot_change_count_or_privacy(self):
        from types import SimpleNamespace
        from quorune.rules.hideaway_library import hideaway_selection_program_dependencies

        effect = hideaway_selection_effect(look_count=5)
        program = SimpleNamespace(
            effects=(effect,), handlers=(), coverage=("hideaway",), event="permanent.enter.self",
            active_zone="battlefield", provenance={"template_id": "hideaway-private-numbered-5-v1"},
            cost_schema=None, target_schema=None, event_condition=None,
        )
        required = hideaway_selection_program_dependencies(program)
        self.assertIn("trigger.keyword.hideaway_numbered", required)
        self.assertNotIn("trigger.keyword.hideaway", required)
        for mutation in ({"look_count": 4}, {"look_count": 6}, {"look_count": True},
                         {"public_reveal": True}, {"selected_reveal": True}, {"minimum": 0},
                         {"maximum": 2}, {"remainder_order": "chosen"}, {"player": "B"}):
            program.effects = ({**effect, **mutation},)
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                hideaway_selection_program_dependencies(program)
        program.effects = (effect,)
        program.trigger_limit = {"schema_version": 1, "kind": "once_per_turn"}
        with self.assertRaises(ValueError):
            hideaway_selection_program_dependencies(program)
        program.trigger_limit = None
        program.provenance = {"template_id": "hideaway-private-four-v1"}
        with self.assertRaises(ValueError):
            hideaway_selection_program_dependencies(program)

    def nonland_trigger(self, type_line, text):
        record = replace(self.db.lookup(NAME), type_line=type_line, oracle_text=text, produced_mana=())
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        trigger, = [node for node in ir.faces[0].nodes if node.event == "permanent.enter.self"]
        self.assertFalse(ir.material_residuals)
        self.assertTrue(trigger.exact)
        self.assertIn("trigger.keyword.hideaway_nonland", trigger.capability_dependencies)
        self.assertNotIn("trigger.keyword.hideaway", trigger.capability_dependencies)
        stripped = self._registry_without("trigger.keyword.hideaway_nonland")
        stripped_ir = compile_oracle_card(record, capability_registry=stripped, capability_profile="commander_review")
        stripped_trigger, = [node for node in stripped_ir.faces[0].nodes if node.event == "permanent.enter.self"]
        self.assertTrue(stripped_ir.material_residuals)
        self.assertFalse(stripped_trigger.exact)
        return trigger

    def test_hideaway_nonland_producer_and_payload_minimum_agree(self):
        from types import SimpleNamespace
        from quorune.rules.hideaway_library import hideaway_selection_program_dependencies

        reminder = ("Hideaway 5 (When this enchantment enters, look at the top five cards of your library, "
                    "exile one face down, then put the rest on the bottom in a random order.)")
        for kind, text, count in (("Enchantment", reminder, 5), ("Artifact", "Hideaway 4", 4),
                                  ("Creature", "Hideaway 5", 5)):
            with self.subTest(kind=kind):
                trigger = self.nonland_trigger(kind, text)
                effect, = trigger.effects
                self.assertEqual(count, effect["look_count"])
                self.assertIs(True, effect["nonland_source"])
                self.assertEqual(count != 4, "trigger.keyword.hideaway_numbered" in trigger.capability_dependencies)
                program = SimpleNamespace(
                    effects=trigger.effects, handlers=(), coverage=(), event=trigger.event,
                    active_zone=trigger.active_zone, provenance={"template_id": trigger.template_id},
                    cost_schema=None, target_schema=None, event_condition=None,
                )
                self.assertCountEqual(trigger.capability_dependencies, hideaway_selection_program_dependencies(program))
                self.assertCountEqual(trigger.capability_dependencies, fixed_library_selection_node_capabilities(
                    effects=trigger.effects, target_schema=None, mechanic_ids=("fixed-library-selection",),
                ))
                for marker in (False, 1, "true", None):
                    program.effects = ({**effect, "nonland_source": marker},)
                    with self.assertRaises(ValueError):
                        hideaway_selection_program_dependencies(program)
                # Removing the marker cannot turn a nonland template into a land.
                program.effects = (hideaway_selection_effect(look_count=count),)
                with self.assertRaises(ValueError):
                    hideaway_selection_program_dependencies(program)

    def test_hideaway_nonland_rejects_wrong_subject_count_and_spell(self):
        reminder = ("Hideaway 5 (When this enchantment enters, look at the top five cards of your library, "
                    "exile one face down, then put the rest on the bottom in a random order.)")
        for kind, text in (("Artifact", reminder), ("Enchantment", reminder.replace("top five", "top four")),
                           ("Instant", "Hideaway 5"), ("Sorcery", "Hideaway 4")):
            with self.subTest(kind=kind):
                record = replace(self.db.lookup(NAME), type_line=kind, oracle_text=text, produced_mana=())
                ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
                self.assertFalse(any(effect.get("schema_version") == HIDEAWAY_SELECTION_VERSION
                                     for node in ir.faces[0].nodes for effect in node.effects))

    def test_hideaway_five_short_and_empty_library(self):
        from types import SimpleNamespace
        from quorune.semantic_choices.fixed_library_selection import FixedLibrarySelectionChoiceHandler

        game = self.session(7027506)
        only = self.add(game.engine, "Island", zone="library", ref="only-visible")
        rows = {}
        query = SimpleNamespace(active_seats=tuple("ABCD"),
                                library_refs=lambda player, **kwargs: tuple(rows),
                                object=lambda ref, **kwargs: rows[ref])
        context = SimpleNamespace(actor="A", stack_controller="A", stack_ref="hideaway-short",
                                  stack_label="Hideaway", query=query)
        handler = FixedLibrarySelectionChoiceHandler()
        effect = hideaway_selection_effect("A", look_count=5)
        empty = handler.prepare(effect, context)
        self.assertIsNone(empty.request)
        empty_intent, = empty.preparation_intents
        self.assertEqual((), empty_intent.arrangement.looked)
        self.assertEqual((), empty_intent.arrangement.selected_refs)

        rows[only.ref] = only
        with patch.object(context, "stack_controller", "B"), self.assertRaises(ValueError):
            handler.prepare(effect, context)
        short = handler.prepare(effect, context)
        self.assertEqual((only.ref,), short.request.choice.legal_refs)
        continuation = SimpleNamespace(effect=short.continuation_effect, stack_ref=context.stack_ref)
        with self.assertRaises(ValueError):
            handler.complete(continuation, {"cards": []}, query)
        intent, = handler.complete(continuation, {"cards": [only.ref]}, query).intents
        self.assertEqual((only.ref,), intent.arrangement.selected_refs)
        self.assertEqual((), intent.arrangement.remainder_refs)

    def test_hideaway_five_private_partition_and_wrong_window_rollback(self):
        from random import Random
        from types import SimpleNamespace
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.hideaway_model import HideawaySelection, validate_hideaway_selection
        from quorune.control_effects import change_control
        from quorune.model import GameState
        from quorune.rules import library_selection
        from quorune.rules.hideaway_library import _commit_hideaway_partition
        from quorune.rules.library_selection import LibrarySelectionError
        from quorune.semantic_choices.fixed_library_selection import FixedLibrarySelectionChoiceHandler

        # Isolate the partition owner. No trusted five-card program is installed.
        game = self.session(7027505)
        bridge = self.add(game.engine, NAME)
        names = ("Forest", "Grizzly Bears", "Island", "Wastes", "Plains", "Forest")
        for index, name in enumerate(names):
            self.add(game.engine, name, zone="library", ref=f"window-{index}")
        library = game.state.players["A"].zones["library"]
        untouched = library[:-5]
        window = [game.state.cards[oid] for oid in reversed(library[-5:])]
        selected = window[-1]
        rows = {game.state.cards[oid].ref: game.state.cards[oid] for oid in reversed(library)}

        def library_refs(player, *, top_first):
            self.assertEqual(("A", True), (player, top_first))
            return tuple(rows)

        query = SimpleNamespace(active_seats=tuple("ABCD"), library_refs=library_refs,
                                object=lambda ref, **kwargs: rows[ref])
        context = SimpleNamespace(actor="A", stack_controller="A", stack_ref="hideaway-five",
                                  stack_label="Hideaway", query=query)
        handler = FixedLibrarySelectionChoiceHandler()
        # Consume the compiler's blocked effect directly, without granting admission.
        trigger = self.nonland_trigger("Enchantment", "Hideaway 5")
        effect = {**trigger.effects[0], "player": "A"}
        spec = validate_hideaway_selection(effect, player="A")
        prepared = handler.prepare(effect, context)
        reveal, = prepared.preparation_intents
        self.assertFalse(reveal.public)
        self.assertEqual("A", reveal.viewer)
        self.assertEqual(tuple(card.ref for card in window), reveal.refs_top_first)
        choice = prepared.request.choice
        self.assertEqual("actor_private", choice.visibility)
        self.assertEqual(tuple(card.ref for card in window), tuple(choice.legal_refs))
        continuation = SimpleNamespace(effect=prepared.continuation_effect, stack_ref=context.stack_ref)
        with self.assertRaises(ValueError):
            handler.complete(continuation, {"cards": [tuple(rows)[5]]}, query)
        with self.assertRaises(ValueError):
            handler.complete(continuation, {"cards": [window[0].ref, selected.ref]}, query)
        with patch.object(query, "library_refs", return_value=tuple(rows)[1:]):
            with self.assertRaises(ValueError):
                handler.complete(continuation, {"cards": [selected.ref]}, query)
        completed = handler.complete(continuation, {"cards": [selected.ref]}, query)
        intent, = completed.intents
        self.assertFalse(intent.looked_are_public)
        self.assertFalse(intent.selected_are_public)
        arrangement = intent.arrangement
        looked = arrangement.looked
        # A forged internal arrangement must not choose the shuffle's input permutation.
        with self.assertRaises(LibrarySelectionError):
            replace(arrangement, remainder_refs=arrangement.remainder_refs[::-1])
        self.assertEqual((selected.ref,), arrangement.selected_refs)
        self.assertEqual("random", arrangement.remainder_order)
        options = dict(source=ContinuousObjectIdentity(bridge.object_id, bridge.logical_object_id),
                       actor="A", arrangement=arrangement, cards={card.ref: card for card in window},
                       reason="Hideaway", source_stack_ref="hideaway-five", replacement_selections=())
        before = authoritative_state_hash(game.state)
        with self.assertRaises(LibrarySelectionError):
            _commit_hideaway_partition(game.engine, selection=HideawaySelection(4), **options)
        self.assertEqual(before, authoritative_state_hash(game.state))

        expected_bottom = [identity.object_id for identity in looked[:-1]]
        shuffle = library_selection._shuffle_bottom_selection

        def observe_shuffle(host, player, stack_ref, bottom_ids):
            # Reconstruct the seeded order from the post-exile journal position.
            seed = f"{host.state.config.seed}|A|fixed-library-selection|{host.state.event_sequence}|hideaway-five"
            Random(seed).shuffle(expected_bottom)
            shuffle(host, player, stack_ref, bottom_ids)

        with patch.object(library_selection, "_shuffle_bottom_selection", side_effect=observe_shuffle) as called:
            result = _commit_hideaway_partition(game.engine, selection=spec, **options)
        called.assert_called_once()
        self.assertEqual(expected_bottom, library[:4])
        self.assertEqual(tuple(identity.ref for identity in looked), result)
        self.assertEqual(untouched, library[4:])
        self.assertCountEqual([identity.object_id for identity in looked[:-1]], library[:4])
        moved = game.state.cards[selected.object_id]
        self.assertEqual(("exile", True), (moved.zone, moved.face_down))
        self.assertEqual({"A"}, face_down_exile_viewers(game.state, moved))
        for seat in "BCD":
            self.assert_hidden_exile(game, seat, moved)
        change_control(game.engine, bridge.object_id, "B", reason="Transfer Hideaway permanent")
        self.assertEqual({"A", "B"}, face_down_exile_viewers(game.state, moved))
        for seat in "AB":
            self.assertEqual(moved.printed_name, self.exile_row(game, seat, moved)["n"])
        for seat in "CD":
            self.assert_hidden_exile(game, seat, moved)
        loaded = GameState.from_dict(json.loads(json.dumps(game.state.to_dict())))
        self.assertEqual(expected_bottom, loaded.players["A"].zones["library"][:4])
        self.assertEqual({"A", "B"}, face_down_exile_viewers(loaded, loaded.cards[moved.object_id]))

    def test_hideaway_five_cannot_commit_through_live_four_trigger(self):
        from quorune.hideaway_model import HIDEAWAY_DESTINATION
        from quorune.rules.library_selection import (
            LibrarySelectionArrangement, LibrarySelectionError, LibrarySelectionObjectIdentity,
            commit_library_selection,
        )

        game, bridge, selected, _ = self.setup(7027562)
        self.prepare(game)
        self.checkpoint(game)
        play, = [row for row in self.actions(game, "A")
                 if row.get("kind") == "play_land" and row.get("card") == bridge.ref]
        self.command(game, "A", {"action_id": play["id"]})
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        stack_ref = game.state.stack[-1].ref
        library = game.state.players["A"].zones["library"]
        window = [game.state.cards[oid] for oid in reversed(library[-5:])]
        self.assertEqual(5, len(window))
        self.assertEqual(selected.ref, window[3].ref)
        before = authoritative_state_hash(game.state)
        for count, public_look, public_selected, error in (
                (5, False, False, "original top N"), (3, False, False, "original top N"),
                (4, True, False, "private library window"), (4, False, True, "private library window")):
            with self.subTest(count=count, look=public_look, selected=public_selected):
                looked = tuple(LibrarySelectionObjectIdentity(card.object_id, card.logical_object_id, card.ref)
                               for card in window[:count])
                arrangement = LibrarySelectionArrangement(
                    looked=looked, selected_refs=(looked[-1].ref,),
                    remainder_refs=tuple(row.ref for row in looked[:-1]),
                    remainder_destination="library_bottom", remainder_order="random",
                    selected_destination=HIDEAWAY_DESTINATION,
                )
                with self.assertRaisesRegex(LibrarySelectionError, error):
                    commit_library_selection(
                        game.engine, actor="A", player="A", arrangement=arrangement, reason="Hideaway",
                        source_stack_ref=stack_ref, looked_are_public=public_look, selected_are_public=public_selected,
                    )
                self.assertEqual(before, authoritative_state_hash(game.state))
        self.command(game, "A", {"action_id": "choose", "cards": [selected.ref]})
        self.assertIsNone(self.resolve(game))
        replayed = self.replay(game, load=True)
        self.assertEqual("exile", replayed.state.cards[selected.object_id].zone)
        self.assertEqual(window[-1].object_id, replayed.state.players["A"].zones["library"][-1])

    def test_mosswort_private_random_partition_and_free_spell(self):
        game, bridge, selected, _ = self.setup(7027510)
        game = self.enter_and_choose(game, bridge, selected)
        self.turn(game, "A")
        self.activate(game, bridge)
        self.play_link(game, selected)

    def test_mosswort_play_land_uses_current_land_quota(self):
        game, bridge, selected, _ = self.setup(7027520, selected_name="Island")
        game = self.enter_and_choose(game, bridge, selected)
        self.turn(game, "A")
        self.activate(game, bridge)
        game = self.play_link(game, selected, kind="land")
        self.assertFalse(land_play_permission_options(game.engine, "A"))

    def test_mosswort_below_threshold_leaves_exile_private(self):
        game, bridge, selected, _ = self.setup(7027530, power=9)
        game = self.enter_and_choose(game, bridge, selected)
        self.turn(game, "A")
        self.activate(game, bridge)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[selected.object_id].face_down)
        self.replay(game, load=True)

    def test_hideaway_does_not_follow_reentered_source_or_reexiled_card(self):
        from quorune.control_effects import change_control
        from quorune.rules.hideaway_library import grant_hideaway_control_view

        for reset in ("source", "exiled"):
            with self.subTest(reset=reset):
                game, bridge, selected, _ = self.setup(7027563)
                game = self.enter_and_choose(game, bridge, selected)
                engine = game.engine
                transition = ZoneTransitionOwner(engine)
                current = game.state.cards[bridge.object_id]
                exiled = game.state.cards[selected.object_id]
                change_control(engine, current.object_id, "B", reason="First transfer")
                self.assertEqual({"A", "B"}, face_down_exile_viewers(game.state, exiled))
                if reset == "source":
                    old_source = current.logical_object_id
                    transition.move_card(current.object_id, "hand", reason="Return source")
                    current = transition.move_card(current.object_id, "battlefield", controller="A",
                                                   reason="New source incarnation")
                    self.assertNotEqual(old_source, current.logical_object_id)
                    expected = {"A", "B"}
                else:
                    old_exile = exiled.logical_object_id
                    transition.move_card(exiled.object_id, "library", reason="Return exiled card")
                    exiled = transition.move_card(exiled.object_id, "exile", private_library_exile_viewer="A",
                                                  private_replacement_journal=True, reason="Unrelated private exile")
                    self.assertNotEqual(old_exile, exiled.logical_object_id)
                    expected = {"A"}
                change_control(engine, current.object_id, "C", reason="Transfer after a zone change")
                self.assertEqual((), grant_hideaway_control_view(engine, current, "C"))
                self.assertEqual(expected, face_down_exile_viewers(game.state, exiled))
                for seat in set("ABCD") - expected:
                    self.assert_hidden_exile(game, seat, exiled)

    def test_mosswort_new_controller_can_see_and_cast_foreign_exile(self):
        game, bridge, selected, _ = self.setup(7027540)
        theft = self.add(game.engine, "Confiscate", seat="B", zone="hand")
        creature = self.add(game.engine, "Grizzly Bears", seat="B", ref="hideaway-second-controller-creature")
        creature.counters["+1/+1"] = 8
        self.add(game.engine, "Forest", seat="B", ref="hideaway-second-controller-mana")
        for index in range(6):
            self.add(game.engine, "Island", seat="B", ref=f"hideaway-confiscate-mana-{index}")
        game = self.enter_and_choose(game, bridge, selected)
        self.assert_hidden_exile(game, "B", selected)
        self.turn(game, "B")
        self.cast_for(game, "B", theft, (bridge.ref,))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("B", game.state.cards[bridge.object_id].controller)
        self.assertEqual({"A", "B"}, face_down_exile_viewers(game.state, game.state.cards[selected.object_id]))
        self.assertEqual(selected.printed_name, self.exile_row(game, "B", selected)["n"])
        for seat in "CD":
            self.assert_hidden_exile(game, seat, selected)
        game = self.replay(game, load=True)
        self.turn(game, "B")
        self.activate(game, bridge, actor="B")
        game = self.play_link(game, selected, actor="B")
        self.assertEqual(("A", "B"), (
            game.state.cards[selected.object_id].owner, game.state.cards[selected.object_id].controller,
        ))

    def test_mosswort_copied_trigger_keeps_both_exact_linked_results(self):
        game, bridge, first, _ = self.setup(7027550)
        second = self.add(game.engine, "Island", zone="library", ref="hideaway-second-link")
        library = game.state.players["A"].zones["library"]
        library.remove(second.object_id)
        library.insert(len(library) - 4, second.object_id)
        copier = self.add(game.engine, "Strionic Resonator")
        self.add(game.engine, "Wastes", ref="hideaway-copy-mana")
        self.prepare(game)
        self.checkpoint(game)
        land, = [row for row in self.actions(game, "A") if row.get("kind") == "play_land" and row.get("card") == bridge.ref]
        self.command(game, "A", {"action_id": land["id"]})
        self.priority(game, "A")
        trigger = game.state.stack[-1]
        activate, = [row["id"] for row in self.actions(game, "A") if row["id"].startswith(f"activate:{copier.ref}:")]
        self.command(game, "A", {"action_id": activate, "targets": [trigger.ref], "pay": "auto"})
        for selected in (first, second):
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            self.command(game, "A", {"action_id": "choose", "cards": [selected.ref]})
        self.assertIsNone(self.resolve(game))
        self.turn(game, "A")
        self.activate(game, bridge)
        for selected, expected in ((first, {first.ref, second.ref}), (second, {second.ref})):
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            options = game.packet("pilot:A", full=True)["decision"]["ctx"]["cast_options"]
            self.assertEqual(expected, {row["card"] for row in options})
            chosen, = [row for row in options if row["card"] == selected.ref]
            self.command(game, "A", {"action_id": "choose", "choice": "play", "cost_option": chosen["id"]})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("battlefield", "battlefield"),
                         tuple(game.state.cards[card.object_id].zone for card in (first, second)))
        self.replay(game, load=True)

    def test_mosswort_transfer_before_resolution_keeps_the_window_private(self):
        from copy import deepcopy
        from quorune.rules.hideaway_library import grant_hideaway_control_view

        game, bridge, selected, _ = self.setup(7027561)
        theft = self.add(game.engine, "Confiscate", seat="B", zone="hand")
        self.add(game.engine, "Vedalken Orrery", seat="B")
        for index in range(6):
            self.add(game.engine, "Island", seat="B", ref=f"hideaway-early-mana-{index}")

        def intervene():
            self.cast_for(game, "B", theft, (bridge.ref,))
            self.resolve_top(game)
            self.assertEqual("B", game.state.cards[bridge.object_id].controller)

        # A still controls the pending trigger. B may inspect the exiled card only
        # after the private selection, without seeing A's other three cards.
        game = self.enter_and_choose(game, bridge, selected, intervene=intervene, viewers="AB")
        current = game.state.cards[bridge.object_id]
        detached = deepcopy(current)
        detached.controller = "D"
        before = authoritative_state_hash(game.state)
        self.assertEqual((), grant_hideaway_control_view(game.engine, current, "C"))
        self.assertEqual((), grant_hideaway_control_view(game.engine, detached, "D"))
        self.assertEqual((), grant_hideaway_control_view(game.engine, current, "B"))
        self.assertEqual(before, authoritative_state_hash(game.state))
        replayed = self.replay(game, load=True)
        exiled = replayed.state.cards[selected.object_id]
        self.assertEqual({"A", "B"}, face_down_exile_viewers(replayed.state, exiled))
        for seat in "CD":
            self.assert_hidden_exile(replayed, seat, exiled)

    def test_mosswort_phased_source_grants_look_when_control_returns(self):
        game, bridge, selected, _ = self.setup(7027560)
        theft = self.add(game.engine, "Confiscate", seat="B", zone="hand")
        protection = self.add(game.engine, "Teferi's Protection", seat="B", zone="hand")
        self.add(game.engine, "Vedalken Orrery", seat="B")
        for index, name in enumerate(("Island",) * 6 + ("Plains",) * 3):
            self.add(game.engine, name, seat="B", ref=f"hideaway-phase-mana-{index}")

        def intervene():
            self.cast_for(game, "B", theft, (bridge.ref,))
            self.resolve_top(game)
            self.assertEqual("B", game.state.cards[bridge.object_id].controller)
            self.cast_for(game, "B", protection)
            self.resolve_top(game)
            self.assertTrue(game.state.cards[bridge.object_id].phased_out)

        game = self.enter_and_choose(game, bridge, selected, intervene=intervene)
        self.assert_hidden_exile(game, "B", selected)
        self.turn(game, "B")
        self.assertFalse(game.state.cards[bridge.object_id].phased_out)
        self.assertEqual("B", game.state.cards[bridge.object_id].controller)
        self.assertEqual({"A", "B"}, face_down_exile_viewers(game.state, game.state.cards[selected.object_id]))
        self.assertEqual(selected.printed_name, self.exile_row(game, "B", selected)["n"])
        self.assert_hidden_exile(game, "C", selected)
        self.replay(game, load=True)

    def test_clives_hideaway_legendary_creature_threshold_and_guards(self):
        from types import SimpleNamespace
        from quorune.hideaway_model import (
            HIDEAWAY_LEGENDARY_CREATURES_TEMPLATE,
            HIDEAWAY_PLAY_CAPABILITY,
            hideaway_legendary_creatures_effect,
            validate_hideaway_play_effect,
        )
        from quorune.rules.hideaway_play import (
            _hideaway_qualified,
            hideaway_play_activation_capabilities,
        )
        from quorune.semantic_choices.hideaway_play import HideawayPlayChoiceHandler

        pinned_db = CardDatabase(
            r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
        )
        record = pinned_db.lookup("Clive's Hideaway", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        play_node, = (
            node for node in ir.faces[0].nodes
            if node.template_id == HIDEAWAY_LEGENDARY_CREATURES_TEMPLATE
        )
        self.assertIn(HIDEAWAY_PLAY_CAPABILITY, play_node.capability_dependencies)
        self.assertIn("minimum_legendary_creatures", HideawayPlayChoiceHandler().continuation_fields)

        effect = hideaway_legendary_creatures_effect("$controller")
        validate_hideaway_play_effect(effect, player="$controller")
        for bad in (
            {**effect, "minimum_legendary_creatures": 3},
            {**effect, "schema_version": True},
        ):
            with self.assertRaises(ValueError):
                validate_hideaway_play_effect(bad, player="$controller")
        self.assertEqual(
            (),
            hideaway_play_activation_capabilities(
                effects=(effect,), target_schema=None, active_zone="battlefield",
                cost_schema={"text": "{G}, {T}"},
            ),
        )
        self.assertTrue(
            hideaway_play_activation_capabilities(
                effects=(effect,), target_schema=None, active_zone="battlefield",
                cost_schema={"text": "{2}, {T}"},
            )
        )

        # Runtime qualification: 3 own legendary + 1 nonlegendary + 1 opponent legendary -> False;
        # 4 own legendary -> True.
        game = self.session(7027599)
        engine = game.engine
        for idx in range(3):
            self.add(engine, "Isamaru, Hound of Konda", seat="A", ref=f"clive-leg-a-{idx}")
        self.add(engine, "Grizzly Bears", seat="A", ref="clive-nonleg-a")
        self.add(engine, "Isamaru, Hound of Konda", seat="B", ref="clive-leg-b")
        key = "clive:test"
        item = SimpleNamespace(controller="A", semantic_key=key)
        original_get = engine.semantics.get
        with patch.object(engine.semantics, "get",
                          side_effect=lambda k, *a: SimpleNamespace(effects=(effect,)) if k == key else original_get(k, *a)):
            self.assertFalse(_hideaway_qualified(engine, item))
            self.add(engine, "Isamaru, Hound of Konda", seat="A", ref="clive-leg-a-3")
            self.assertTrue(_hideaway_qualified(engine, item))
