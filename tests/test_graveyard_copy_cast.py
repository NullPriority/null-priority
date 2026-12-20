from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import casualty_fixture as casualty
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.discover_model import ExileCastProgress
from quorune.engine import TURN_STEPS
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.graveyard_card_targets import graveyard_copy_cast_runtime_dependencies
from quorune.rules.graveyard_copy_cast_model import (
    GRAVEYARD_COPY_CAPABILITY, GRAVEYARD_COPY_OFFER, RANDOM_NONLAND_SCOPE,
    ExileGraveyardCopiesIntent, decode_exile_graveyard_copies_identity,
    mill_random_graveyard_copy_effects,
)
from quorune.trigger_participation import WardSpec
from quorune.rules.library_selection import LibrarySelectionObjectIdentity
from scripts.build_test_database import build_fixture_database


class GraveyardCopyCastCompilerTests(unittest.TestCase):
    def test_graveyard_copy_cast_scope_and_serialized_copy_progress_are_exact(self):
        from test_targeted_graveyard_return_effect_clauses import card_record
        from quorune.oracle_ir import compile_oracle_card

        registry = load_default_capability_registry()
        text = ("Exile target instant or sorcery card from an opponent's graveyard. "
                "Copy that card. You may cast the copy without paying its mana cost.")

        def compile_body(body):
            return compile_oracle_card(card_record(body), capability_registry=registry, capability_profile="commander_review")

        ir = compile_body(text)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        effect, = node.effects
        self.assertEqual("opponent", effect["scope"])
        self.assertEqual(1, effect["copies"])
        self.assertIn(GRAVEYARD_COPY_CAPABILITY, graveyard_copy_cast_runtime_dependencies(SimpleNamespace(
            effects=node.effects, target_schema=node.target_schema,
        )))
        with self.assertRaises(ValueError):
            graveyard_copy_cast_runtime_dependencies(SimpleNamespace(
                effects=node.effects, target_schema={**node.target_schema, "owner_relation": "any"},
            ))
        self.assertNotEqual("exact", compile_body(text.replace("Copy that card.", "Copy that card twice.")).status)
        with (
            patch("quorune.compiler.resolution_effect_templates._LAZY_IMPORTS__SOURCE_INDEPENDENT_RESOLUTION_TEMPLATE", None),
            patch("quorune.compiler.graveyard_copy_cast_templates.graveyard_copy_cast_template", return_value=None),
        ):
            self.assertNotEqual("exact", compile_body(text).status)
        identity = LibrarySelectionObjectIdentity("copy", "copy@0", "O1")
        old = ExileCastProgress(None, (identity,), "O1", "A", "free")
        self.assertEqual(4, old.to_dict()["schema_version"])
        self.assertEqual(old, ExileCastProgress.from_dict(old.to_dict()))
        copy = ExileCastProgress(None, (identity,), "O1", "A", "free", "S1")
        self.assertEqual(5, copy.to_dict()["schema_version"])
        self.assertEqual(copy, ExileCastProgress.from_dict(copy.to_dict()))
        with self.assertRaises(ValueError):
            ExileCastProgress.from_dict({**copy.to_dict(), "schema_version": 4})

    def test_relative_graveyard_target_codec_and_waiting_departure_are_exact(self):
        from quorune.relative_power_target import (
            MANA_VALUE_LE_POWER, MANA_VALUE_LT_POWER, RelativePowerTargetCondition,
            bind_relative_mana_value_trigger_schema, pin_host_relative_power_source_departures,
        )
        from quorune.rules.graveyard_card_targets import graveyard_copy_scope_schema
        from quorune.targets import TargetGroup
        from quorune.trigger_batches import create_pending_trigger_batch

        source = SimpleNamespace(object_id="source", ref="O1", logical_object_id="source@0",
                                 zone="battlefield", phased_out=False, power=3)
        state = SimpleNamespace(stack=[], pending_trigger_batches=[])
        host = SimpleNamespace(state=state, _effective_card_data=lambda card: {"type_line": "Creature"},
                               _type_parts=lambda text: ({"creature"}, set(), set()),
                               _numeric_stat=lambda identity, stat: source.power)
        schema = graveyard_copy_scope_schema("own_source_power")
        context = bind_relative_mana_value_trigger_schema(host, source, schema)
        group, = context["target_schema_override"]["groups"]
        bound = RelativePowerTargetCondition.from_dict(group["resolution_condition"])
        self.assertTrue(bound.permits_mana_value(mana_value=3, current_source_power=3, use_last_known=False))
        self.assertFalse(bound.permits_mana_value(mana_value=4, current_source_power=3, use_last_known=False))
        self.assertTrue(bound.permits_mana_value(mana_value=0, current_source_power=None, use_last_known=False))
        self.assertEqual(MANA_VALUE_LE_POWER, TargetGroup.from_mapping(group).predicate)
        with self.assertRaises(ValueError):
            TargetGroup.from_mapping({**group, "predicate": MANA_VALUE_LT_POWER})
        with self.assertRaises(ValueError):
            TargetGroup.from_mapping(schema)
        state.pending_trigger_batches.append(create_pending_trigger_batch(
            batch_id="waiting", ref="TB1", apnap_order=("A",), turn_sequence=1, priority_epoch=1,
            items=({"stack_id": "pending", "ref": "S1", "kind": "triggered_ability",
                    "controller": "A", "label": "waiting", "context": context},),
        ))
        source.power = 1
        self.assertEqual(1, pin_host_relative_power_source_departures(host, [source], phase_out=True))
        waiting, = state.pending_trigger_batches[0].items
        retained = waiting.event_facts["target_schema_override"]["groups"][0]["resolution_condition"]
        lki = RelativePowerTargetCondition.from_dict(retained)
        self.assertEqual(1, lki.source.last_known_power)
        self.assertFalse(lki.permits_mana_value(mana_value=2, current_source_power=5, use_last_known=True))
        self.assertTrue(lki.permits_mana_value(mana_value=2, current_source_power=5, use_last_known=False))
        source.phased_out = True
        source.power = 9
        self.assertEqual(0, pin_host_relative_power_source_departures(host, [source]))
        self.assertEqual((waiting,), state.pending_trigger_batches[0].items)

    def test_relative_graveyard_compiler_rejects_foreign_source_and_missing_authority(self):
        from quorune.oracle_ir import compile_oracle_card
        from quorune.relative_power_target import MANA_VALUE_POWER_CAPABILITY
        from quorune.rules.capabilities import CapabilityRegistry
        from test_targeted_graveyard_return_effect_clauses import card_record
        import json

        body = ("Whenever this creature attacks, exile target noncreature, nonland card with mana value less than "
                "this creature's power from a graveyard and copy it. You may cast the copy without paying its mana cost.")
        registry = load_default_capability_registry()

        def compile_body(text, capability_registry=registry):
            return compile_oracle_card(card_record(text), capability_registry=capability_registry,
                                       capability_profile="commander_review")

        exact = compile_body(body)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        self.assertIn(MANA_VALUE_POWER_CAPABILITY, exact.faces[0].nodes[0].capability_dependencies)
        self.assertNotEqual("exact", compile_body(body.replace("this creature's power", "another creature's power")).status)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for row in raw["capabilities"]:
            if row["id"] == MANA_VALUE_POWER_CAPABILITY:
                row.update(status="blocked", blockers=["relative target authority withdrawn"])
        self.assertNotEqual("exact", compile_body(body, CapabilityRegistry(raw)).status)
        with patch("quorune.compiler.graveyard_copy_cast_templates.relative_graveyard_copy_template", return_value=None):
            self.assertNotEqual("exact", compile_body(body).status)


class GraveyardCopyCastRuntimeTests(InheritedNativeFixture, unittest.TestCase):
    casualty_action = casualty.CasualtyFixture.casualty_action
    cast_casualty = casualty.CasualtyFixture.cast_casualty
    choose_copy = casualty.CasualtyFixture.choose_copy

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "graveyard-copy-cast.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "graveyard-copy-cast-cards.json", "discover-cards.json",
            "cascade-cards.json", "state-based-destination-cards.json", "casualty-cards.json",
            "fixed-reveal-additional-cost-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Graveyard copy cast", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def prepare_linked_copy_witness(self, *, originals=("Lightning Bolt",)):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.linked_ability_exile_state import exile_for_linked_ability
        from quorune.model import StackItem

        game = self.session(70712004)
        engine = game.engine
        permanent = self.add(engine, "Generic Bound Mentor", ref="linked-copy-source")
        source = ContinuousObjectIdentity(permanent.object_id, permanent.logical_object_id)
        linked = []
        for index, name in enumerate(originals):
            original = self.add(engine, name, seat="B", zone="hand", ref=f"linked-copy-original-{index}")
            exile_for_linked_ability(engine, card=original, source=source, ability_pair="fixture:imprint",
                                     reason="Seed the original public link")
            linked.append(original)
        unrelated = self.add(engine, "Lightning Bolt", seat="C", zone="exile", ref="unrelated-exile")
        engine.move_card(permanent.object_id, "graveyard", reason="Source departed", log=False)
        engine.permissions.invalidate_current()
        ref = engine._next_ref("S")
        parent = StackItem(engine._stable_runtime_id("stack", ref), ref, "activated_ability", "A",
                           "Linked copy witness", source_object_id=source.object_id,
                           semantic_key="fixture:link-copy-result",
                           context={"currently_resolving": True, "source_logical_object_id": source.logical_object_id})
        engine.state.stack.append(parent)
        return game, parent, linked, unrelated

    def test_linked_exile_copy_retains_original_set_through_source_departure(self):
        from quorune.errors import GameRuleError
        from quorune.rules.linked_exile_copy_cast import (
            begin_linked_copy_cast_offer, capture_linked_copy_choice, commit_linked_copies, require_linked_copy_cast,
        )

        game, parent, linked, unrelated = self.prepare_linked_copy_witness(originals=("Generic Bound Plains", "Lightning Bolt"))
        engine = game.engine
        resolution, originals = capture_linked_copy_choice(engine, parent, pair="fixture:imprint")
        self.assertEqual({card.object_id for card in linked}, {link.exiled.object_id for link in originals})
        self.assertNotIn(unrelated.object_id, {link.exiled.object_id for link in originals})
        self.assertEqual((), capture_linked_copy_choice(engine, parent, pair="fixture:empty")[1])
        before = authoritative_state_hash(game.state)
        self.assertEqual((), commit_linked_copies(engine, parent, resolution, originals, accepted=False))
        self.assertEqual(before, authoritative_state_hash(game.state))
        engine.move_card(linked[1].object_id, "graveyard", reason="Leave exile")
        engine.move_card(linked[1].object_id, "exile", reason="Return to exile as a new incarnation")
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(GameRuleError, "changed"):
            commit_linked_copies(engine, parent, resolution, originals, accepted=True)
        self.assertEqual(before, authoritative_state_hash(game.state))
        current, still_linked = capture_linked_copy_choice(engine, parent, pair="fixture:imprint")
        copy, = commit_linked_copies(engine, parent, current, still_linked, accepted=True)
        receipt = require_linked_copy_cast(engine, parent, copy, actor="A")
        self.assertEqual(linked[0].object_id, receipt.original.exiled.object_id)
        self.assertFalse(begin_linked_copy_cast_offer(engine, parent, copy))
        self.assertEqual("exile", engine.state.cards[copy.object_id].zone)
        from quorune.stack_resolution import complete_stack_resolution

        complete_stack_resolution(engine, item=parent, destination=None, prepared_replacement=None)
        engine._stabilize()
        self.assertEqual("outside", engine.state.cards[copy.object_id].zone)

    def test_linked_exile_copy_materializes_a_complete_set_once(self):
        from quorune.errors import GameRuleError
        from quorune.rules.linked_exile_copy_cast import capture_linked_copy_choice, commit_linked_copies, require_linked_copy_cast

        game, parent, linked, _ = self.prepare_linked_copy_witness(originals=("Generic Bound Plains", "Lightning Bolt"))
        engine = game.engine
        resolution, originals = capture_linked_copy_choice(engine, parent, pair="fixture:imprint")
        copies = commit_linked_copies(engine, parent, resolution, originals, accepted=True)
        self.assertEqual(2, len({copy.object_id for copy in copies}))
        self.assertEqual({card.object_id for card in linked}, {
            require_linked_copy_cast(engine, parent, copy, actor="A").original.exiled.object_id for copy in copies
        })
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(GameRuleError, "already created"):
            commit_linked_copies(engine, parent, resolution, originals, accepted=True)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_linked_exile_copy_accepts_or_declines_an_exact_native_cast_and_replays(self):
        from quorune.rules.linked_exile_copy_cast import (
            begin_linked_copy_cast_offer, capture_linked_copy_choice, commit_linked_copies,
        )

        for cast in (False, True):
            with self.subTest(cast=cast):
                game, parent, [original], unrelated = self.prepare_linked_copy_witness()
                self.assert_closed(game, original)
                engine = game.engine
                resolution, originals = capture_linked_copy_choice(engine, parent, pair="fixture:imprint")
                copy, = commit_linked_copies(engine, parent, resolution, originals, accepted=True)
                self.assertTrue(begin_linked_copy_cast_offer(engine, parent, copy))
                self.checkpoint(game)
                game = self.replay(game, load=True)
                packet = game.packet("pilot:A", full=True)
                self.assertEqual("selection.exile_cast", packet["decision"]["kind"])
                self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
                before = authoritative_state_hash(game.state)
                for actor, payload in (
                    ("B", {"action_id": "decline"}),
                    ("A", {"action_id": "cast", "card": unrelated.ref, "targets": ["B"]}),
                    ("A", {"action_id": "cast", "x": 2, "targets": ["B"]}),
                ):
                    rejected = game.act("pilot:" + actor, payload)
                    self.assertFalse(rejected.ok, rejected.summary)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                life = game.state.players["B"].life
                result = game.act("pilot:A", {
                    "action_id": "cast" if cast else "decline",
                    **({"targets": ["B"]} if cast else {}),
                })
                self.assertTrue(result.ok, result.summary)
                if cast:
                    item = game.state.stack[-1]
                    self.assertEqual(("spell", copy.object_id), (item.kind, item.card_object_id))
                    self.resolve_top(game)
                    self.assertEqual(life - 3, game.state.players["B"].life)
                else:
                    self.assertEqual("outside", game.state.cards[copy.object_id].zone)
                self.assertEqual("exile", game.state.cards[original.object_id].zone)
                self.replay(game, load=True)

    def _announce(self, session, source, targets, *, cost_option=None):
        offer = self.action(session, "A", source)
        command = {"action_id": offer["id"], "targets": targets, "pay": "auto"}
        if cost_option is not None:
            self.assertIn(cost_option, [row["id"] for row in offer["cost_options"]])
            command["cost_option"] = cost_option
        result = session.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)

    def _choice(self, session, *, optional):
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        packet = session.packet("pilot:A", full=True)["decision"]
        self.assertEqual(GRAVEYARD_COPY_OFFER, packet["ctx"]["operation"])
        self.assertEqual(["cast", "decline"] if optional else ["cast"],
                         packet["legal_actions"][0]["choice_schema"]["legal_values"])
        for seat in "BCD":
            self.assertIsNone(session.packet(f"pilot:{seat}", full=True)["decision"])
        return packet["ctx"]["cast_options"]

    def _cast_copy(self, session, option, targets=()):
        accepted = session.act("pilot:A", {"action_id": "choose", "choice": "cast",
            "cast": {"cost_option": option["id"], "targets": list(targets)}})
        self.assertTrue(accepted.ok, accepted.summary)

    def _relative_target_offer(self, session, source, expected):
        packet = session.packet("pilot:A", full=True)["decision"]
        self.assertEqual("semantic.target", packet["kind"])
        self.assertEqual(set(expected), set(packet["ctx"]["target_schema"]["legal_refs"]))
        self.assertNotIn(source.object_id, str(packet["ctx"]))
        for seat in "BCD":
            self.assertIsNone(session.packet(f"pilot:{seat}", full=True)["decision"])

    def _wondrous_end_step(self, session):
        self.prepare(session)
        session.state.phase_index = TURN_STEPS.index(("postcombat_main", "main"))
        session.state.phase = "postcombat_main"
        self.checkpoint(session)
        self.until(session, lambda game: bool(game.state.stack))
        self.assertEqual("end_step", session.state.step)

    def test_original_wondrous_mills_before_offering_a_permanent_copy_and_replays(self):
        session = self.session(70117712)
        engine = session.engine
        source = self.add(engine, "Wondrous Crucible")
        original = self.add(engine, "Grizzly Bears", zone="library", ref="wondrous-top")
        land = self.add(engine, "Generic Bound Plains", zone="library", ref="wondrous-next")
        self.add(engine, "Grizzly Bears", seat="B", zone="graveyard", ref="wondrous-opponent")
        library = session.state.players["A"].zones["library"]
        library.remove(land.object_id)
        library.insert(len(library) - 1, land.object_id)
        self.assert_closed(session, source)
        ward, = [fragment for fragment in engine._effective_ability_fragments(source) if isinstance(fragment, WardSpec)]
        self.assertEqual(2, ward.generic_cost)
        self._wondrous_end_step(session)

        options = self._choice(session, optional=True)
        option, = options
        state = session.state
        self.assertEqual("exile", state.cards[original.object_id].zone)
        self.assertEqual("graveyard", state.cards[land.object_id].zone)
        copies = [card for card in state.cards.values() if card.is_card_copy]
        copy, = copies
        self.assertEqual("Grizzly Bears", copy.printed_name)
        self.assertEqual("exile", copy.zone)
        session = self.replay(session, load=True)
        baseline = authoritative_state_hash(session.state)
        foreign = session.act("pilot:B", {"action_id": "choose", "choice": "decline"})
        self.assertFalse(foreign.ok)
        self.assertEqual(baseline, authoritative_state_hash(session.state))
        self._cast_copy(session, option)
        self.assertIsNone(self.resolve(session))
        permanent = session.state.cards[copy.object_id]
        self.assertTrue(permanent.is_token)
        self.assertEqual("battlefield", permanent.zone)
        self.assertEqual("exile", session.state.cards[original.object_id].zone)
        self.replay(session, load=True)

    def test_original_wondrous_decline_and_empty_own_nonland_domain_replay(self):
        for eligible in (True, False):
            with self.subTest(eligible=eligible):
                session = self.session(70117740 + eligible)
                engine = session.engine
                source = self.add(engine, "Wondrous Crucible")
                top_land = self.add(engine, "Generic Bound Plains", zone="library", ref="wondrous-land-top")
                other_land = self.add(engine, "Generic Bound Plains", zone="library", ref="wondrous-land-next")
                other = self.add(engine, "Grizzly Bears", seat="B", zone="graveyard", ref="wondrous-foreign")
                original = (self.add(engine, "Grizzly Bears", zone="graveyard", ref="wondrous-prior")
                            if eligible else None)
                self.assert_closed(session, source)
                self._wondrous_end_step(session)
                if eligible:
                    option, = self._choice(session, optional=True)
                    self.assertTrue(option["id"])
                    denied = session.act("pilot:A", {"action_id": "choose", "choice": "decline"})
                    self.assertTrue(denied.ok, denied.summary)
                    self.assertEqual("exile", session.state.cards[original.object_id].zone)
                self.assertIsNone(self.resolve(session))
                self.assertEqual("graveyard", session.state.cards[other.object_id].zone)
                self.assertEqual("graveyard", session.state.cards[top_land.object_id].zone)
                self.assertEqual("graveyard", session.state.cards[other_land.object_id].zone)
                self.assertFalse(any(card.zone in {"exile", "stack", "battlefield"} and card.is_card_copy
                                     for card in session.state.cards.values()))
                self.replay(session, load=True)

    def test_wondrous_requires_ordered_mill_and_the_original_untargeted_scope(self):
        record = self.db.lookup("Wondrous Crucible", fuzzy=False)
        trigger = record.oracle_text.splitlines()[-1]

        def compile_current(text):
            return compile_oracle_card(replace(record, oracle_text=text), capability_registry=self.registry,
                                       capability_profile="commander_review")

        def require_exact():
            ir = compile_current(record.oracle_text)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            node, = [node for face in ir.faces for node in face.nodes if node.event == "step.begin"]
            self.assertIsNone(node.target_schema)
            self.assertEqual(tuple(mill_random_graveyard_copy_effects()), tuple(node.effects))
            return node

        node = require_exact()
        for invalid in (
            trigger.replace("your end step", "each end step"),
            trigger.replace("mill two cards", "mill three cards"),
            trigger.replace("nonland card at random", "nonland card of your choice"),
            trigger.replace("your graveyard", "a graveyard"),
        ):
            with self.subTest(text=invalid):
                self.assertNotEqual("exact", compile_current(record.oracle_text.replace(trigger, invalid)).status)
        program = SimpleNamespace(effects=tuple(reversed(node.effects)), target_schema=None, coverage=node.mechanics)
        with self.assertRaises(ValueError):
            graveyard_copy_cast_runtime_dependencies(program)
        with patch("quorune.compiler.graveyard_copy_cast_templates._MILL_RANDOM_COPY") as matcher:
            matcher.fullmatch.return_value = None
            with self.assertRaises(AssertionError):
                require_exact()
        intent = ExileGraveyardCopiesIntent("A", "S1", RANDOM_NONLAND_SCOPE, 1, ())
        self.assertEqual(intent.identity(), decode_exile_graveyard_copies_identity(intent.identity()))
        with self.assertRaises(ValueError):
            decode_exile_graveyard_copies_identity({
                **intent.identity(), "originals": [LibrarySelectionObjectIdentity("card", "card@1", "O1").to_dict()],
            })

    def test_original_arcane_proxy_uses_cast_entry_and_current_prototype_power(self):
        for prototype in (False, True):
            with self.subTest(prototype=prototype):
                session = self.session(33886801 + prototype)
                engine = session.engine
                source = self.add(engine, "Arcane Proxy", zone="hand")
                equal = self.add(engine, "Sign in Blood", zone="graveyard")
                greater = self.add(engine, "Divination", zone="graveyard")
                self.add(engine, "Lightning Bolt", seat="B", zone="graveyard")
                blink = self.add(engine, "Ephemerate", zone="hand")
                self.add(engine, "Generic Bound Plains")
                self.assert_closed(session, source)
                self.prepare(session, mana={"C": 7, "U": 2})
                self.checkpoint(session)
                if prototype:
                    action_id = f"cast-prototype:{source.ref}"
                    actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    self.assertIn(action_id, {row["id"] for row in actions})
                    result = session.act("pilot:A", {"action_id": action_id, "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                else:
                    self._announce(session, source, [])
                self.assertEqual("semantic.target", self.resolve(session).kind)
                expected = [equal.ref] if prototype else [equal.ref, greater.ref]
                self._relative_target_offer(session, source, expected)
                selected = equal if prototype else greater
                self.target(session, "A", [selected.ref])
                option, = self._choice(session, optional=True)
                session = self.replay(session, load=True)
                self._cast_copy(session, option, ["A"] if prototype else [])
                self.assertIsNone(self.resolve(session))
                self.assertEqual("exile", session.state.cards[selected.object_id].zone)
                self.cast(session, "A", blink, [source.ref])
                self.assertIsNone(self.resolve(session))
                self.assertEqual("battlefield", session.state.cards[source.object_id].zone)
                other = greater if prototype else equal
                self.assertEqual("graveyard", session.state.cards[other.object_id].zone)
                self.replay(session, load=True)

    def _narset_target(self, seed):
        session = self.session(seed)
        engine = session.engine
        source = self.add(engine, "Narset, Enlightened Exile")
        chosen = self.add(engine, "Sol Ring", seat="B", zone="graveyard")
        equal = self.add(engine, "Divination", zone="graveyard")
        self.add(engine, "Grizzly Bears", seat="C", zone="graveyard")
        self.add(engine, "Island", seat="D", zone="graveyard")
        self.add(engine, "Lightning Bolt", seat="D", zone="hand")
        disfigure = self.add(engine, "Disfigure", seat="B", zone="hand")
        self.add(engine, "Swamp", seat="B")
        self.add(engine, "Fervor")
        self.add(engine, "Doubling Season")
        self.assert_closed(session, source)
        self.prepare(session)
        self.checkpoint(session)
        self.attack(session, [(source, "C")])
        self._relative_target_offer(session, source, [chosen.ref])
        before = authoritative_state_hash(session.state)
        illegal = session.act("pilot:A", {"action_id": "choose", "targets": [equal.ref]})
        self.assertFalse(illegal.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.target(session, "A", [chosen.ref])
        return session, source, chosen, disfigure

    def test_original_narset_uses_strict_public_types_and_casts_a_permanent_copy(self):
        session, source, original, _ = self._narset_target(33886805)
        option, = self._choice(session, optional=True)
        self.assertEqual("exile", session.state.cards[original.object_id].zone)
        session = self.replay(session, load=True)
        self._cast_copy(session, option)
        spell, = [card for card in session.state.cards.values()
                  if card.is_card_copy and card.zone == "stack" and card.printed_name == "Sol Ring"]
        self.assertIsNone(self.resolve(session))
        copy, = [card for card in session.state.cards.values()
                 if card.is_token and card.zone == "battlefield" and card.printed_name == "Sol Ring"]
        self.assertEqual((spell.object_id, "A", "A"), (copy.object_id, copy.owner, copy.controller))
        self.assertEqual("B", session.state.cards[original.object_id].owner)
        self.assertEqual(4, session.engine._numeric_stat(source.object_id, "power"))
        self.replay(session, load=True)

    def test_original_narset_revalidates_live_power_before_exiling(self):
        session, source, original, disfigure = self._narset_target(33886806)
        self.cast(session, "B", disfigure, [source.ref])
        self.resolve_top(session)
        self.assertEqual(1, session.engine._numeric_stat(source.object_id, "power"))
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[original.object_id].zone)
        self.assertFalse(any(card.is_card_copy for card in session.state.cards.values()))
        self.replay(session, load=True)

    def test_original_arcanist_uses_immediate_departure_power_and_exiles_the_actual_spell(self):
        from quorune.targeted_graveyard_cast_model import GRAVEYARD_CAST_OPERATION

        for decreased in (False, True):
            with self.subTest(decreased=decreased):
                session = self.session(33886810 + decreased)
                engine = session.engine
                source = self.add(engine, "Dreadhorde Arcanist")
                original = self.add(engine, "Lightning Bolt", zone="graveyard")
                self.add(engine, "Lightning Bolt", seat="C", zone="graveyard", ref="foreign-bolt")
                self.add(engine, "Sign in Blood", zone="graveyard")
                disfigure = self.add(engine, "Disfigure", seat="B", zone="hand")
                bounce = self.add(engine, "Unsummon", seat="B", zone="hand")
                self.add(engine, "Swamp", seat="B")
                self.add(engine, "Island", seat="B")
                self.add(engine, "Fervor")
                self.assert_closed(session, source)
                self.prepare(session)
                self.checkpoint(session)
                self.attack(session, [(source, "C")])
                self._relative_target_offer(session, source, [original.ref])
                self.target(session, "A", [original.ref])
                if decreased:
                    self.cast(session, "B", disfigure, [source.ref])
                    self.resolve_top(session)
                    self.assertEqual(-1, session.engine._numeric_stat(source.object_id, "power"))
                self.cast(session, "B", bounce, [source.ref])
                self.resolve_top(session)
                self.assertEqual("hand", session.state.cards[source.object_id].zone)
                decision = self.resolve(session)
                if decreased:
                    self.assertIsNone(decision)
                    self.assertEqual("graveyard", session.state.cards[original.object_id].zone)
                else:
                    self.assertEqual("semantic.choice", decision.kind)
                    packet = session.packet("pilot:A", full=True)["decision"]
                    self.assertEqual(GRAVEYARD_CAST_OPERATION, packet["ctx"]["operation"])
                    option, = packet["ctx"]["cast_options"]
                    session = self.replay(session, load=True)
                    result = session.act("pilot:A", {"action_id": "choose", "choice": "cast",
                        "cast": {"cost_option": option["id"], "targets": ["C"]}})
                    self.assertTrue(result.ok, result.summary)
                    self.assertEqual("stack", session.state.cards[original.object_id].zone)
                    self.assertIsNone(self.resolve(session))
                    self.assertEqual("exile", session.state.cards[original.object_id].zone)
                    self.assertEqual(37, session.state.players["C"].life)
                self.replay(session, load=True)

    def test_original_arcane_proxy_keeps_preplacement_power_after_state_based_death(self):
        session = self.session(33886812)
        engine = session.engine
        source = self.add(engine, "Arcane Proxy", zone="hand")
        zero = self.add(engine, "Ancestral Vision", zone="graveyard")
        self.add(engine, "Lightning Bolt", zone="graveyard")
        self.add(engine, "Elesh Norn, Grand Cenobite", seat="B")
        self.assert_closed(session, source)
        self.prepare(session, mana={"C": 1, "U": 2})
        self.checkpoint(session)
        result = session.act("pilot:A", {"action_id": f"cast-prototype:{source.ref}", "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("semantic.target", self.resolve(session).kind)
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self._relative_target_offer(session, source, [zero.ref])
        self.target(session, "A", [zero.ref])
        option, = self._choice(session, optional=True)
        self._cast_copy(session, option, ["A"])
        self.assertIsNone(self.resolve(session))
        self.assertEqual("exile", session.state.cards[zero.object_id].zone)
        self.replay(session, load=True)

    def test_deluge_keeps_first_and_third_choices_bound_to_exile_after_reload(self):
        session = self.session(70712051)
        source = self.add(session.engine, "Mnemonic Deluge", zone="hand")
        original = self.add(session.engine, "Lightning Bolt", seat="B", zone="graveyard")
        self.prepare(session, mana={"C": 6, "U": 3})
        self.checkpoint(session)
        self._announce(session, source, [original.ref])
        first, middle, third = self._choice(session, optional=True)
        by_ref = {card.ref: card for card in session.state.cards.values()}
        copies = tuple(by_ref[row["card"]] for row in (first, middle, third))
        self.assertEqual(3, len({copy.object_id for copy in copies}))
        for copy in copies:
            self.assertTrue(copy.is_card_copy)
            self.assertEqual(("exile", "A", "A", original.object_id),
                             (copy.zone, copy.owner, copy.controller, copy.annotations["copied_from"]))
        for seat in "BCD":
            packet = session.packet("pilot:" + seat, full=True)
            self.assertIsNone(packet["decision"])
            for option in (first, middle, third):
                self.assertNotIn(option["id"], str(packet))

        self._cast_copy(session, first, ["C"])
        remaining = self._choice(session, optional=True)
        self.assertEqual([middle["card"], third["card"]], [option["card"] for option in remaining])
        session = self.replay(session, load=True)
        before = authoritative_state_hash(session.state), len(session.commands)
        for actor, fields in (
            ("B", {"cost_option": remaining[0]["id"]}),
            ("A", {"cost_option": first["id"]}),
            ("A", {"cost_option": remaining[1]["id"], "card": middle["card"]}),
            ("A", {"cost_option": remaining[1]["id"], "x": 1}),
        ):
            rejected = session.act("pilot:" + actor, {
                "action_id": "choose", "choice": "cast", "cast": {**fields, "targets": ["D"]},
            })
            self.assertFalse(rejected.ok, rejected.summary)
            self.assertEqual(before, (authoritative_state_hash(session.state), len(session.commands)))

        self._cast_copy(session, remaining[1], ["D"])
        last, = self._choice(session, optional=True)
        self.assertEqual(middle["card"], last["card"])
        session = self.replay(session, load=True)
        result = session.act("pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual([copies[0].object_id, copies[2].object_id],
                         [spell.card_object_id for spell in session.state.stack])
        for spell in session.state.stack:
            self.assertEqual(("A", "A", "exile"), (spell.controller,
                             session.state.cards[spell.card_object_id].owner, spell.context["cast_origin"]))
        self.assertEqual("outside", session.state.cards[copies[1].object_id].zone)
        self.assertEqual(("B", "exile"), (session.state.cards[original.object_id].owner,
                                           session.state.cards[original.object_id].zone))
        self.assertIsNone(self.resolve(session))
        self.assertEqual((40, 37, 37), tuple(session.state.players[seat].life for seat in "BCD"))
        self.replay(session, load=True)

    def test_original_mnemonic_deluge_casts_a_selected_subset_of_three_copies(self):
        session = self.session(33886701)
        source = self.add(session.engine, "Mnemonic Deluge", zone="hand")
        original = self.add(session.engine, "Lightning Bolt", seat="B", zone="graveyard")
        self.assert_closed(session, source)
        self.prepare(session, mana={"C": 6, "U": 3})
        self.checkpoint(session)
        self._announce(session, source, [original.ref])
        options = self._choice(session, optional=True)
        self.assertEqual(3, len({row["card"] for row in options}))
        self.assertEqual("exile", session.state.cards[original.object_id].zone)
        self.assertEqual(3, sum(card.zone == "exile" and card.is_card_copy for card in session.state.cards.values()))
        self.assertEqual("stack", session.state.cards[source.object_id].zone)
        session = self.replay(session, load=True)
        self._cast_copy(session, options[-1], ["C"])
        options = self._choice(session, optional=True)
        self.assertEqual(2, len({row["card"] for row in options}))
        self._cast_copy(session, options[0], ["D"])
        option, = self._choice(session, optional=True)
        self.assertTrue(option["card"])
        declined = session.act("pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertTrue(declined.ok, declined.summary)
        self.assertEqual("exile", session.state.cards[source.object_id].zone)
        self.assertEqual(2, len(session.state.stack))
        self.assertIsNone(self.resolve(session))
        self.assertEqual((37, 37), tuple(session.state.players[seat].life for seat in "CD"))
        self.assertFalse(any(card.zone == "exile" and card.is_card_copy for card in session.state.cards.values()))
        self.assertIn(original.object_id, session.state.players["B"].zones["exile"])
        self.replay(session, load=True)

    def test_copy_payment_revalidates_the_resolving_grant_and_exact_zone(self):
        from quorune.discover_casting import execute_discover_cast
        from quorune.discover_model import DiscoverCastIntent, discover_options_fingerprint
        from quorune.errors import GameRuleError
        from quorune.replacement.immutable import FrozenMap

        session = self.session(70712052)
        source = self.add(session.engine, "Mnemonic Deluge", zone="hand")
        original = self.add(session.engine, "Lightning Bolt", seat="B", zone="graveyard")
        self.prepare(session, mana={"C": 6, "U": 3})
        self.checkpoint(session)
        self._announce(session, source, [original.ref])
        option, sibling, _ = self._choice(session, optional=True)
        engine = session.engine
        parent = session.state.stack[-1]
        card, = (row for row in session.state.cards.values() if row.ref == option["card"])
        identity = LibrarySelectionObjectIdentity(card.object_id, card.logical_object_id, card.ref)
        progress = ExileCastProgress(None, (identity,), identity.ref, "A", "free", parent.ref)
        response = {"cost_option": option["id"], "targets": ["C"]}
        intent = DiscoverCastIntent("A", parent.ref, progress, discover_options_fingerprint((option,)),
                                    FrozenMap(response))
        for invalid in (
            replace(intent, options_fingerprint="0" * 64),
            replace(intent, progress=replace(progress, copy_parent_ref="S-another")),
            replace(intent, response=FrozenMap({**response, "from": "graveyard"})),
            replace(intent, response=FrozenMap({**response, "card": sibling["card"]})),
            replace(intent, response=FrozenMap({**response, "x": True})),
            replace(intent, response=FrozenMap({**response, "cast_method": "prototype"})),
        ):
            before = authoritative_state_hash(session.state)
            with self.assertRaises(GameRuleError), engine.transaction():
                execute_discover_cast(engine, invalid)
            self.assertEqual(before, authoritative_state_hash(session.state))
        from quorune.rules.named_card_copy import CopyCastOrigin, begin_copy_series

        parent = session.state.stack[-1]
        card = session.state.cards[card.object_id]
        exiled = session.state.cards[original.object_id]
        repeated = LibrarySelectionObjectIdentity(exiled.object_id, exiled.logical_object_id, exiled.ref)
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(GameRuleError, "instruction's count"):
            begin_copy_series(engine, item=parent, actor="A", origin=CopyCastOrigin.EXILED_GRAVEYARD,
                              originals=(repeated, repeated))
        self.assertEqual(before, authoritative_state_hash(engine.state))

        # Stale or conflicting server grants cannot borrow an otherwise
        # valid public option, even when its full payment payload matches.
        from quorune.rules.graveyard_copy_cast_model import GRAVEYARD_COPY_PARENT_FIELD
        from quorune.rules.linked_exile_copy_cast import LINKED_EXILE_COPY_AUTHORITY

        for changed in ({GRAVEYARD_COPY_PARENT_FIELD: "S-another"}, {LINKED_EXILE_COPY_AUTHORITY: {}}):
            with patch.dict(card.annotations, changed):
                before = authoritative_state_hash(engine.state)
                with self.assertRaises(GameRuleError):
                    execute_discover_cast(engine, intent)
                self.assertEqual(before, authoritative_state_hash(engine.state))
        # A suspended payment cannot rely on its old option hash alone.
        with patch.object(engine, "semantic_program_is_current_trusted", return_value=False):
            before = authoritative_state_hash(session.state)
            with self.assertRaises(GameRuleError), engine.transaction():
                execute_discover_cast(engine, intent)
            self.assertEqual(before, authoritative_state_hash(session.state))
        self._cast_copy(session, option, ["C"])
        self._choice(session, optional=True)
        declined = session.act("pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertTrue(declined.ok, declined.summary)
        spell, = session.state.stack
        self.assertEqual(card.object_id, spell.card_object_id)
        session = self.replay(session, load=True)
        before = session.state.players["C"].life
        session.engine._counter_stack_item(spell.ref, source_controller="B")
        self.assertFalse(session.state.stack)
        self.assertEqual(before, session.state.players["C"].life)
        self.assertEqual("exile", session.state.cards[original.object_id].zone)

    def test_original_spelltwine_requires_each_castable_copy_and_preserves_partial_targets(self):
        for removed in (False, True):
            with self.subTest(removed=removed):
                session = self.session(33886712 + removed)
                engine = session.engine
                source = self.add(engine, "Spelltwine", zone="hand")
                own = self.add(engine, "Lightning Bolt", zone="graveyard")
                other = self.add(engine, "Divination", seat="B", zone="graveyard")
                exile = self.add(engine, "Cremate", seat="B", zone="hand") if removed else None
                self.assert_closed(session, source)
                self.prepare(session, mana={"C": 5, "U": 1})
                session.state.players["B"].mana_pool["B"] = 1
                self.checkpoint(session)
                self._announce(session, source, {"clause_0": [own.ref], "clause_1": [other.ref]})
                if removed:
                    self.cast(session, "B", exile, [other.ref])
                options = self._choice(session, optional=False)
                self.assertEqual(1 if removed else 2, len(options))
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act("pilot:A", {"action_id": "choose", "choice": "decline"}).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                if not removed:
                    by_ref = {card.ref: card for card in session.state.cards.values()}
                    first = next(row for row in options if by_ref[row["card"]].printed_name == "Divination")
                    self._cast_copy(session, first)
                    self.assertEqual(first["card"], session.state.cards[session.state.stack[-1].card_object_id].ref)
                    options = self._choice(session, optional=False)
                self._cast_copy(session, options[0], ["C"])
                self.assertEqual("exile", session.state.cards[source.object_id].zone)
                self.assertEqual(1 if removed else 2, len(session.state.stack))
                self.assertIsNone(self.resolve(session))
                self.assertEqual(37, session.state.players["C"].life)
                for card in (own, other):
                    self.assertIn(card.object_id, session.state.players[card.owner].zones["exile"])
                self.replay(session, load=True)

    def test_graveyard_copy_failure_rolls_back_the_exile_and_partial_set(self):
        from quorune.errors import GameRuleError
        from quorune.semantic_choices.graveyard_copy_cast import execute_exile_graveyard_copies

        session = self.session(70712053)
        engine = session.engine
        source = self.add(engine, "Mnemonic Deluge", zone="hand")
        original = self.add(engine, "Lightning Bolt", seat="B", zone="graveyard")
        self.prepare(session, mana={"C": 6, "U": 3})
        self._announce(session, source, [original.ref])
        parent = session.state.stack[-1]
        # Stop at the typed instruction boundary to observe its own rollback,
        # independent of session.act's outer command rollback.
        parent.context["currently_resolving"] = True
        identity = LibrarySelectionObjectIdentity(original.object_id, original.logical_object_id, original.ref)
        intent = ExileGraveyardCopiesIntent("A", parent.ref, "any", 3, (identity,))
        create = engine.create_card_copy
        created = []

        def interrupted(controller, ref, **kwargs):
            if created:
                raise GameRuleError("Interrupted after the first copy")
            card = create(controller, ref, **kwargs)
            created.append(card.object_id)
            return card

        before = authoritative_state_hash(engine.state)
        with patch.object(engine, "create_card_copy", side_effect=interrupted):
            with self.assertRaisesRegex(GameRuleError, "Interrupted after the first copy"):
                execute_exile_graveyard_copies(engine, intent)
        self.assertEqual(1, len(created))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertNotIn(created[0], engine.state.cards)
        current = engine.state.cards[original.object_id]
        self.assertEqual(("graveyard", identity.logical_object_id), (current.zone, current.logical_object_id))

    def test_original_flawless_forgery_casualty_keeps_the_two_exile_and_copy_results_separate(self):
        session = self.session(33886722)
        engine = session.engine
        source = self.add(engine, "Flawless Forgery", zone="hand")
        sacrifice = self.add(engine, "Hill Giant")
        first = self.add(engine, "Lightning Bolt", seat="B", zone="graveyard", ref="forgery-B")
        second = self.add(engine, "Lightning Bolt", seat="C", zone="graveyard", ref="forgery-C")
        self.assert_closed(session, source)
        self.prepare(session, mana={"C": 4, "U": 4})
        self.checkpoint(session)
        self.cast_casualty(session, source, sacrifice, [first.ref])
        self.assertEqual("semantic.storm", self.resolve(session).kind)
        self.choose_copy(session, [second.ref])
        option, = self._choice(session, optional=True)
        self.assertEqual("exile", session.state.cards[second.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[first.object_id].zone)
        self._cast_copy(session, option, ["D"])
        option, = self._choice(session, optional=True)
        self.assertEqual("exile", session.state.cards[first.object_id].zone)
        self._cast_copy(session, option, ["D"])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(34, session.state.players["D"].life)
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.replay(session, load=True)

    def test_original_spelltwine_can_finish_without_a_hidden_quality_payment(self):
        import json

        session = self.session(33886731)
        engine = session.engine
        source = self.add(engine, "Spelltwine", zone="hand")
        own = self.add(engine, "Lightning Bolt", zone="graveyard")
        other = self.add(engine, "Thunderherd Migration", seat="B", zone="graveyard")
        hidden = self.add(engine, "Colossal Dreadmaw", zone="hand", ref="copy-private-dinosaur")
        initial_viewers = tuple(hidden.revealed_to)
        self.assert_closed(session, source)
        self.assert_closed(session, other)
        self.prepare(session, mana={"C": 5, "U": 1})
        self.checkpoint(session)
        self._announce(session, source, {"clause_0": [own.ref], "clause_1": [other.ref]})
        options = self._choice(session, optional=False)
        self.assertEqual(2, len(options))
        required, = [option for option in options if option["required_cast"]]
        self._cast_copy(session, required, ["C"])
        remaining, = self._choice(session, optional=True)
        self.assertFalse(remaining["required_cast"])
        self.assertIn(hidden.ref, remaining["choice_schema"]["reveal_cards"]["legal_refs"])
        for seat in "BCD":
            self.assertNotIn(hidden.ref, json.dumps(session.packet(f"pilot:{seat}", full=True)))
        session = self.replay(session, load=True)
        result = session.act("pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("hand", session.state.cards[hidden.object_id].zone)
        self.assertEqual(initial_viewers, tuple(session.state.cards[hidden.object_id].revealed_to))
        self.assertIn(other.object_id, session.state.players["B"].zones["exile"])
        self.assertEqual(37, session.state.players["C"].life)
        self.replay(session, load=True)

    def test_original_mizzix_mastery_overload_keeps_terminal_exile_and_uses_no_targets(self):
        for overloaded in (False, True):
            with self.subTest(overloaded=overloaded):
                session = self.session(33886740 + overloaded)
                source = self.add(session.engine, "Mizzix's Mastery", zone="hand")
                first = self.add(session.engine, "Lightning Bolt", zone="graveyard")
                second = self.add(session.engine, "Divination", zone="graveyard")
                control = self.add(session.engine, "Generic Bound Body", zone="graveyard")
                other = self.add(session.engine, "Lightning Bolt", seat="B", zone="graveyard", ref="mastery-opponent")
                self.assert_closed(session, source)
                self.prepare(session, mana={"C": 5, "R": 3})
                self.checkpoint(session)
                self._announce(session, source, [] if overloaded else [first.ref],
                               cost_option="overload" if overloaded else "normal")
                self.assertEqual([] if overloaded else [first.ref], session.state.stack[-1].targets)
                options = self._choice(session, optional=True)
                self.assertEqual(2 if overloaded else 1, len(options))
                result = session.act("pilot:A", {"action_id": "choose", "choice": "decline"})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual("exile", session.state.cards[source.object_id].zone)
                self.assertEqual("exile", session.state.cards[first.object_id].zone)
                self.assertEqual("exile" if overloaded else "graveyard", session.state.cards[second.object_id].zone)
                self.assertEqual("graveyard", session.state.cards[control.object_id].zone)
                self.assertEqual("graveyard", session.state.cards[other.object_id].zone)
                self.replay(session, load=True)
