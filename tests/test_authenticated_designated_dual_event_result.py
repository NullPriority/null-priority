"""Original native fixtures for authenticated event pairs and ordinary results."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.impulse_access import grant_linked_normal_play
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry
from scripts.build_test_database import build_fixture_database


class AuthenticatedDesignatedDualEventResultTests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = False
    captain = "Azimuth Survey Captain"
    land = "Azimuth Workshop Ground"
    charter = "Azimuth Guild Register"
    counter_bed = "Azimuth Survey Bed"
    shadow = "Azimuth Duplicate"
    charter_rules = "Whenever a commander under your control enters the battlefield or attacks, proliferate."
    capability = "trigger.event.controlled_commander_entry_or_attack"
    profile = "commander_review"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "azimuth-survey.json"
        definitions = (
            (cls.captain, "Legendary Creature — Scout", "{1}", 1, "Flash\nHaste"),
            (cls.land, "Basic Land — Plains", "", 0, ""),
            (cls.charter, "Artifact", "{2}", 2, cls.charter_rules),
            (cls.counter_bed, "Artifact", "{1}", 1, ""),
            (cls.shadow, "Creature — Shapeshifter", "{2}", 2,
             "You may have Azimuth Duplicate enter as a copy of any creature on the battlefield."),
        )
        cards = [{
            "oracle_id": f"ff56dec1-7cb3-4ed7-a07a-44f746b4810{index}",
            "name": name, "type_line": kind, "mana_cost": mana, "cmc": value,
            "layout": "normal", "oracle_text": text, "colors": [], "color_identity": ["W"],
            "legalities": {"commander": "legal"},
            **({"power": "3", "toughness": "4", "keywords": ["Flash", "Haste"]} if name == cls.captain else {}),
            **({"power": "0", "toughness": "0"} if name == cls.shadow else {}),
        } for index, (name, kind, mana, value, text) in enumerate(definitions)]
        fixture.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
        path = folder / "azimuth-survey.sqlite3"
        build_fixture_database(fixture, path)
        cls.db = CardDatabase(path)
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_text(encoding="utf-8"))
        if not any(row["id"] == cls.capability for row in raw["capabilities"]):
            donor = next(row for row in raw["capabilities"] if row["id"] == "trigger.event.owned_commander_entry_or_attack")
            raw["capabilities"].append({**donor, "id": cls.capability})
        cls.registry = CapabilityRegistry(raw)
        cls.registry.mark_evidence_verified("0" * 64)
        cls.deck = DeckDefinition(
            "Synthetic azimuth survey", [DeckEntry(cls.captain, 1, "commander"), DeckEntry(cls.land, 30)],
            [cls.captain],
        )

    def _surveyor(self, game, owner):
        card, = (card for card in game.state.cards.values() if card.owner == owner and card.is_commander)
        self.assertTrue(card.commander_designation_id)
        return card

    def _commander_play_permission(self, game, card, *, caster):
        exiled = game.engine.move_card(card.object_id, "exile", log=False)
        self.prepare(game, mana={"C": 4})
        self.assertEqual(["pilot:" + card.owner], game.pending_principals())
        refused_return = game.act("pilot:" + card.owner, {"action_id": "remain", "choice": "remain"})
        self.assertTrue(refused_return.ok, refused_return.summary)
        exiled = game.state.cards[exiled.object_id]
        self.assertEqual(exiled.logical_object_id, exiled.commander_zone_choice_logical_id)
        grant_linked_normal_play(game.engine, card=exiled, actor=caster)
        self.prepare(game)
        return exiled

    def _counter_fixture(self, game):
        bed = self.add(game.engine, self.counter_bed, seat="C")
        bed.counters.update({"charge": 2, "age": 1})
        return bed

    def _finish_proliferation(self, game, *, actor, permanent, private):
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", [actor]), (pending.kind, pending.actors))
        choices = game.packet("pilot:" + actor, full=True)["decision"]["legal_actions"]
        legal = choices[0]["choice_schema"]["legal_refs"]
        self.assertIn(permanent.ref, legal)
        self.assertNotIn(private.ref, legal)
        self.assertTrue(private.ref not in json.dumps(game.packet("pilot:" + actor, full=True)))
        self.assertIsNone(game.packet("pilot:D", full=True)["decision"])
        command = {"action_id": "choose", "objects": [permanent.ref]}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:D", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        chosen = game.act("pilot:" + actor, command)
        self.assertTrue(chosen.ok, chosen.summary)
        return game

    def _charter_trigger(self, *, game=None):
        from test_controller_creature_keyword_absence import register_card

        result, semantic_registry = register_card(self.db, self.registry, self.charter)
        self.assertTrue(result["strict_capability_ready"], result["blockers"])
        record = self.db.lookup(self.charter, fuzzy=False)
        program, = semantic_registry.programs_for_oracle(record.oracle_id)
        self.assertIn(self.capability, program.capability_dependencies)
        if game is not None:
            game.engine.semantics.put(program)
            self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        return program

    def _current(self, game, card):
        return game.state.cards[card.object_id]

    def _pending_charter(self, game, program):
        return [item for item in game.state.stack if item.semantic_key == program.key]


    def _assert_committed_entry_authentication(self, game, source, entry):
        from unittest.mock import patch

        from quorune.rules.controlled_commander_occurrences import (
            ENTRY_FIELD,
            controlled_commander_occurrence_holds,
        )
        from quorune.rules.entry_type_return import EntryTypeReturnObservation

        leaf = {"field": ENTRY_FIELD, "op": "truthy", "value": True}
        context = dict(entry.context)
        self.assertTrue(controlled_commander_occurrence_holds(game.engine, source, leaf, context))
        epoch = context["card_zone_change_counter"]
        self.assertGreater(epoch, 0)
        object_id = context["card_object_identity"].rpartition("@")[0]
        stale = {
            **context, "card_object_identity": f"{object_id}@{epoch - 1}",
            "card_zone_change_counter": epoch - 1,
        }
        self.assertFalse(controlled_commander_occurrence_holds(game.engine, source, leaf, stale))
        with patch.object(EntryTypeReturnObservation, "identifies", return_value=True):
            self.assertTrue(controlled_commander_occurrence_holds(game.engine, source, leaf, stale))

    def test_borrowed_commander_entry_and_declared_attack_each_proliferate(self):
        game = self.session(26041401)
        charter = self.add(game.engine, self.charter)
        self.assertEqual("A", charter.controller)
        bed = self._counter_fixture(game)
        hidden = self.add(game.engine, self.counter_bed, seat="D", zone="hand", ref="azimuth-hidden-bed")
        program = self._charter_trigger(game=game)
        commander = self._commander_play_permission(game, self._surveyor(game, "B"), caster="A")
        designation = commander.commander_designation_id
        self.checkpoint(game)

        self.cast(game, "A", commander)
        self.resolve_top(game)
        physical = self._current(game, commander)
        self.assertEqual(("B", "A", "battlefield", designation),
                         (physical.owner, physical.controller, physical.zone, physical.commander_designation_id))
        entry, = self._pending_charter(game, program)
        self.assertEqual(("A", "permanent.enter", physical.ref),
                         (entry.controller, entry.context["event"], entry.context["card"]))
        self.assertFalse(entry.targets)
        self._assert_committed_entry_authentication(game, charter, entry)
        game = self._finish_proliferation(game, actor="A", permanent=bed, private=hidden)
        self.assertEqual({"charge": 3, "age": 2}, self._current(game, bed).counters)

        self.attack(game, [(self._current(game, commander), "C")])
        attack, = self._pending_charter(game, program)
        self.assertEqual((entry.semantic_key, "A", "creature.attacks", self._current(game, commander).ref),
                         (attack.semantic_key, attack.controller, attack.context["event"], attack.context["card"]))
        game = self._finish_proliferation(game, actor="A", permanent=bed, private=hidden)
        self.assertEqual({"charge": 4, "age": 3}, self._current(game, bed).counters)
        self.assertEqual([], self._pending_charter(game, program))
        self.replay(game, load=True)

    def test_foreign_controller_and_undesignated_shadow_do_not_trigger(self):
        game = self.session(26041402)
        self.add(game.engine, self.charter)
        bed = self._counter_fixture(game)
        shadow = self.add(game.engine, self.shadow, zone="hand")
        self.assert_closed(game, shadow)
        program = self._charter_trigger(game=game)
        commander = self._commander_play_permission(game, self._surveyor(game, "A"), caster="B")
        game.state.players["B"].mana_pool["C"] = 2
        self.checkpoint(game)

        self.cast(game, "B", commander)
        self.resolve_top(game)
        physical = self._current(game, commander)
        self.assertEqual(("A", "B", True), (physical.owner, physical.controller, physical.is_commander))
        self.assertEqual([], self._pending_charter(game, program))

        self.cast(game, "A", shadow)
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        choice, = (row for row in options if physical.ref in row["id"] and not row["id"].startswith("decline:"))
        accepted = game.act("pilot:A", {"action_id": "choose", "replacement": choice["id"]})
        self.assertTrue(accepted.ok, accepted.summary)
        copied = self._current(game, shadow)
        self.assertEqual(self.captain, game.engine.display_name(copied.object_id))
        self.assertEqual(("A", "battlefield", False, None),
                         (copied.controller, copied.zone, copied.is_commander, copied.commander_designation_id))
        self.assertEqual([], self._pending_charter(game, program))
        self.attack(game, [(copied, "C")])
        self.assertEqual([], self._pending_charter(game, program))
        self.assertEqual({"charge": 2, "age": 1}, self._current(game, bed).counters)
        self.replay(game, load=True)

    def test_subscription_rejects_changed_occurrence_authority_and_result(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.counter_placement_event_model import PROLIFERATE_ORDER_VERSION_FIELD
        from quorune.replacement.immutable import thaw_value
        from quorune.rules.controlled_commander_occurrences import controlled_commander_event_condition
        from quorune.rules.event_subscriptions import FixedEventSubscriptionSet

        program = self._charter_trigger()
        self.assertEqual(controlled_commander_event_condition(), thaw_value(program.event_condition))
        expected = {"op": "proliferate", PROLIFERATE_ORDER_VERSION_FIELD: 1}
        self.assertEqual([expected], thaw_value(program.effects))
        self.assertIsNone(program.target_schema)
        subscriptions = FixedEventSubscriptionSet.from_condition(program.event_condition)
        first, second = subscriptions.subscriptions
        self.assertEqual(("permanent.enter", "creature.attacks"), (first.event, second.event))
        swapped = replace(subscriptions, subscriptions=(
            replace(first, condition=second.condition), replace(second, condition=first.condition),
        ))
        dependencies = tuple(item for item in program.capability_dependencies if item != self.capability)
        changed = (
            replace(program, event_condition=swapped.to_condition()),
            replace(program, effects=[expected, expected]),
            replace(program, effects=[{"op": "draw", "player": "$controller", "count": 1}]),
            replace(program, capability_dependencies=dependencies,
                    capability_closure=self.registry.closure(dependencies, profile=self.profile).to_dict()),
        )
        for variant in changed:
            with self.subTest(condition=variant.event_condition, effects=variant.effects):
                result = bind_semantic_program_runtime(
                    variant, capability_registry=self.registry, profile=self.profile,
                )
                self.assertFalse(result["strict"])
