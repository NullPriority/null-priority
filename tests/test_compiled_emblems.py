from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from raw_semantic_program import raw_semantic_program
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.replacement.immutable import thaw_value
from quorune.rules.conditional_artifact_results import ANIMATION_CAPABILITY
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card
from unittest.mock import patch

from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from test_granted_skulk import record
from quorune.record import authoritative_state_hash
import test_source_self_optional_results as source_fixture
import test_emblem_creation as creation_fixture


class ModalFaceActivationRegistrationTests(InheritedNativeFixture, unittest.TestCase):
    FRONT = "Canal Mask"
    BACK = "Vey, Flood Archivist"
    SOURCE = f"{FRONT} // {BACK}"
    SCOUT = "Foamway Scout"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        front = {
            "name": cls.FRONT, "mana_cost": "{W}", "type_line": "Creature — Wizard",
            "power": "1", "toughness": "3", "colors": ["W"],
            "oracle_text": (
                "When this creature enters, each opponent reveals their hand. For each opponent, "
                "exile a creature card they revealed this way until this creature leaves the battlefield.\n"
                "{X}: Choose a creature card exiled with this creature with mana value X. "
                "This creature becomes a copy of that card."
            ),
        }
        back = {
            "name": cls.BACK, "mana_cost": "{2}{W}", "type_line": "Legendary Planeswalker — Vey",
            "loyalty": "6", "colors": ["W"],
            "oracle_text": (
                f'As this planeswalker enters, you get an emblem with "You may play cards exiled with {cls.BACK}, '
                'and you may spend mana as though it were mana of any color to cast those spells."\n'
                "+2: Exile the top card of each player's library.\n"
                "-3: Exile target artifact or creature.\n-8: Exile all graveyards. Add {R}{R}{R}."
            ),
        }
        source = {
            "oracle_id": "00000000-0000-4000-8000-000000099410", "name": cls.SOURCE,
            "mana_cost": "", "cmc": 1, "type_line": f'{front["type_line"]} // {back["type_line"]}',
            "oracle_text": "", "layout": "modal_dfc", "card_faces": [front, back],
        }
        scout = {
            "oracle_id": "00000000-0000-4000-8000-000000099411", "name": cls.SCOUT,
            "mana_cost": "{W}", "cmc": 1, "type_line": "Creature — Scout", "oracle_text": "",
            "power": "2", "toughness": "2", "layout": "normal",
        }
        fixture = folder / "modal-face-activation-collision.json"
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [], "cards": [
            {**row, "colors": ["W"], "color_identity": ["W"], "keywords": [],
             "released_at": "2026-01-01", "legalities": {"commander": "legal"}}
            for row in (source, scout)
        ]}), encoding="utf-8")
        database = folder / "modal-face-activation-collision.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Modal activation registration", [
            DeckEntry(commander, 1, "commander"), DeckEntry(cls.SOURCE, 1),
            DeckEntry("Generic Bound Plains", 98),
        ], [commander])

    def test_normal_deck_check_registers_both_exact_face_local_catalog_keys(self):
        from quorune.compiler.activated_ability_catalog import activated_abilities_from_program
        from quorune.preflight import card_semantic_status
        from quorune.semantics import SemanticRegistry
        from server.deck_readiness import assess_deck

        registry = SemanticRegistry()
        report = assess_deck(self.db, self.deck, registry=registry)
        (checked,) = (row for row in report["cards"] if row["name"] == self.SOURCE)
        self.assertEqual("fully_playable", checked["status"], checked["unresolved"])
        self.assertEqual([], checked["unresolved"])
        self.assertTrue(checked["card_program_runtime_binding"]["strict_capability_ready"])
        record = self.db.lookup(self.SOURCE, fuzzy=False)
        slots = {
            program.provenance["face_id"]: program
            for program in registry.programs_for_oracle(record.oracle_id, event="activate")
            if any(ability.ability_id == "ab2" for ability in activated_abilities_from_program(program))
        }
        self.assertEqual({self.FRONT, self.BACK}, set(slots))
        self.assertEqual(f"{record.oracle_id}:ability:ab2", slots[self.FRONT].key)
        self.assertEqual(f"{record.oracle_id}:ability:ab2:face:{self.BACK}", slots[self.BACK].key)
        back = slots[self.BACK]
        for provenance in ({**back.provenance, "face_id": self.FRONT},
                           {**back.provenance, "source_span": {**back.provenance["source_span"], "line": 3}}):
            changed = bind_semantic_program_runtime(
                replace(back, provenance=provenance), capability_registry=self.registry, profile="commander_review",
            )
            self.assertFalse(changed["strict"], changed)
        for face, unresolved in ((self.FRONT, "ab2"), (self.BACK, "ab5")):
            program = slots[face]
            (catalog,) = activated_abilities_from_program(program)
            self.assertEqual(program.key, catalog.builtin_semantic_key)
            self.assertEqual("trusted", program.trust_level)
            registry.remove(program.key)
            status = card_semantic_status(record, registry, db=self.db, capability_registry=self.registry)
            self.assertIn(f"activated_ability:{unresolved}", status["unresolved"])
            registry.put(program)

    def _slot_action(self, game, source):
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next(row for row in rows if row.get("source") == source.ref and row.get("ability") == "ab2")

    def test_same_printed_activation_slot_resolves_the_active_faces_distinct_effect(self):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.linked_ability_exile_model import OPPOSING_HAND_CREATURE_EXILE_PAIR
        from quorune.linked_ability_exile_state import record_linked_ability_exile
        from quorune.linked_exile_return_model import ExiledObjectIdentity
        from quorune.rules.linked_loyalty_emblem_play import EXILE_FIELD

        front = self.session(9941001)
        source = self.add(front.engine, self.SOURCE)
        scout = self.add(front.engine, self.SCOUT, seat="B", zone="exile")
        original = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
        record_linked_ability_exile(front.engine, source=original, ability_pair=OPPOSING_HAND_CREATURE_EXILE_PAIR,
                                    objects=(ExiledObjectIdentity(scout.object_id, scout.ref, scout.logical_object_id),))
        self.prepare(front, mana={"C": 1})
        self.checkpoint(front)
        action = self._slot_action(front, source)
        self.assertFalse(action.get("target_schema"))
        result = front.act("pilot:A", {"action_id": action["id"], "x": 1, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(f"{source.oracle_id}:ability:ab2", front.state.stack[-1].semantic_key)
        self.assertEqual("semantic.choice", self.resolve(front).kind)
        selected = front.act("pilot:A", {"action_id": "choose", "objects": [scout.ref]})
        self.assertTrue(selected.ok, selected.summary)
        self.assertIsNone(self.resolve(front))
        self.assertEqual(self.SCOUT, front.engine.display_name(source.object_id))
        self.replay(front, load=True)

        back = self.session(9941002)
        source = self.add(back.engine, self.SOURCE, zone="hand")
        tops = tuple(self.add(back.engine, self.SCOUT, seat=seat, zone="library", ref=f"modal-top-{seat}")
                     for seat in "ABCD")
        self.prepare(back, mana={"C": 2, "W": 1})
        self.checkpoint(back)
        rows = back.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        cast = next(row for row in rows if row.get("card") == source.ref and row.get("face") == self.BACK)
        result = back.act("pilot:A", {"action_id": cast["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(back))
        self.assertEqual(self.BACK, back.state.cards[source.object_id].active_face)
        self.priority(back, "A")
        action = self._slot_action(back, source)
        result = back.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(f"{source.oracle_id}:ability:ab2:face:{self.BACK}", back.state.stack[-1].semantic_key)
        self.assertIsNone(self.resolve(back))
        self.assertEqual(8, back.state.cards[source.object_id].counters["loyalty"])
        self.assertTrue(all(back.state.cards[card.object_id].zone == "exile"
                            and EXILE_FIELD in back.state.cards[card.object_id].annotations for card in tops))
        self.replay(back, load=True)


class LinkedLoyaltyEmblemNativeTests(InheritedNativeFixture, unittest.TestCase):
    SOURCE = "Vale, Rift Chronicler"
    SCOUT = "Ashway Scout"
    REMOVE = "Abrupt Departure"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        directory = Path(cls.temporary.name)
        prototype = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        source = {
            "oracle_id": "00000000-0000-4000-8000-000000099121", "name": cls.SOURCE,
            "mana_cost": "{R}", "cmc": 1, "type_line": "Legendary Planeswalker — Vale",
            "loyalty": "8", "colors": ["R"], "color_identity": ["R"], "keywords": [],
            "oracle_text": (
                f'As this planeswalker enters, you get an emblem with "You may play cards exiled with {cls.SOURCE}, '
                "and you may spend mana as though it were mana of any color to cast those spells.\"\n"
                "+2: Exile the top card of each player's library.\n"
                "-3: Exile target artifact or creature.\n-8: Exile all graveyards. Add {R}{R}{R}."
            ),
        }
        scout = {
            "oracle_id": "00000000-0000-4000-8000-000000099122", "name": cls.SCOUT,
            "mana_cost": "{W}", "cmc": 1, "type_line": "Creature — Scout", "oracle_text": "Vigilance",
            "colors": ["W"], "color_identity": ["W"], "keywords": ["Vigilance"], "power": "1", "toughness": "3",
        }
        removal = {
            "oracle_id": "00000000-0000-4000-8000-000000099123", "name": cls.REMOVE,
            "mana_cost": "{W}", "cmc": 1, "type_line": "Instant", "oracle_text": "Destroy target permanent.",
            "colors": ["W"], "color_identity": ["W"], "keywords": [],
        }
        fixture = directory / "linked-loyalty-emblem.json"
        fixture.write_text(json.dumps({
            **prototype, "rulings": [],
            "cards": [*prototype["cards"][:2], *(
                {**row, "layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"}}
                for row in (source, scout, removal)
            )],
        }), encoding="utf-8")
        path = directory / "linked-loyalty-emblem.sqlite3"
        build_fixture_database([fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        chief = "Generic Bound Commander"
        cls.deck = DeckDefinition("Original linked loyalty emblem", [
            DeckEntry(chief, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [chief])

    def _enter(self, game, source):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.rules.linked_loyalty_emblem_play import EMBLEM_FIELD

        self.assert_closed(game, source)
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game), "the emblem is created as the planeswalker enters without a trigger")
        current = game.state.cards[source.object_id]
        emblem, = (card for card in game.state.cards.values() if card.object_kind == "emblem")
        self.assertEqual(("A", "A", "command"), (emblem.owner, emblem.controller, emblem.zone))
        self.assertEqual(1, game.state.players["A"].zones["command"].count(emblem.object_id))
        self.assertFalse(emblem.is_card_object)
        effective = game.engine._effective_card_data(emblem)
        self.assertEqual(("", "", "", []), tuple(effective[key] for key in ("name", "mana_cost", "type_line", "colors")))
        self.assertEqual("Linked exile emblem", emblem.annotations["display_label"])
        identity = ContinuousObjectIdentity(current.object_id, current.logical_object_id)
        self.assertEqual({"schema_version": 1, "source": identity.to_dict(), "controller": "A"},
                         emblem.annotations.get(EMBLEM_FIELD), "the emblem must record the actual entering incarnation")
        return identity

    def _activate(self, game, source, delta, targets=()):
        self.priority(game, "A")
        current = game.state.cards[source.object_id]
        ability, = (value for value in game.engine._activated_abilities(current) if value.loyalty_delta == delta)
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offered, = (row for row in rows if row.get("source") == source.ref and row.get("ability") == ability.ability_id)
        command = {"action_id": offered["id"], "targets": list(targets), "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)

    def _assert_receipt(self, game, identity, card):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.rules.linked_loyalty_emblem_play import EXILE_FIELD, LinkedLoyaltyExileReceipt

        current = game.state.cards[card.object_id]
        self.assertEqual("exile", current.zone)
        witness = LinkedLoyaltyExileReceipt(identity, ContinuousObjectIdentity(current.object_id, current.logical_object_id))
        self.assertEqual(witness.to_dict(), current.annotations.get(EXILE_FIELD),
                         "linked exile must record the actual public arrival")

    def test_linked_entry_rejects_stale_source_and_wrong_holder_before_allocation(self):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.emblems import create_linked_loyalty_emblem
        from quorune.errors import GameRuleError

        game = self.session(927154)
        source = self.add(game.engine, self.SOURCE, zone="hand")
        self.prepare(game, mana={"R": 1})
        self.checkpoint(game)
        before_entry = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
        identity = self._enter(game, source)
        self.assertNotEqual(identity, before_entry)
        for seat, origin in (("A", before_entry), ("C", identity)):
            with self.subTest(seat=seat):
                before = authoritative_state_hash(game.state)
                with self.assertRaisesRegex(GameRuleError, "current entering source"):
                    create_linked_loyalty_emblem(game.engine, seat, origin)
                self.assertEqual(before, authoritative_state_hash(game.state))
        self.replay(game, load=True)

    def test_linked_play_belongs_only_to_original_emblem_after_control_change(self):
        from quorune.rules.linked_loyalty_emblem_play import current_linked_emblem_play_source

        game = self.session(927155)
        source = self.add(game.engine, self.SOURCE, zone="hand")
        top = self.add(game.engine, self.SCOUT, seat="D", zone="library", ref="linked-foreign-top")
        self.prepare(game, mana={"R": 1})
        self.checkpoint(game)
        identity = self._enter(game, source)
        self._activate(game, source, 2)
        self.assertIsNone(self.resolve(game))
        self._assert_receipt(game, identity, top)
        game = self.replay(game, load=True)
        original, = (card for card in game.state.cards.values() if card.object_kind == "emblem")
        # Mutate only the loaded copy to isolate the lookup from actual entry.
        game.engine.change_control(source.object_id, "C", reason="linked origin control transfer")
        self.assertEqual("C", game.state.cards[source.object_id].controller)
        game.engine.create_emblem("C", abilities=tuple(original.annotations["emblem_abilities"]),
                                  display_label=original.annotations["display_label"])
        current = game.state.cards[top.object_id]
        before = authoritative_state_hash(game.state)
        for seat in "ABCD":
            with self.subTest(seat=seat):
                self.assertEqual(identity if seat == "A" else None,
                                 current_linked_emblem_play_source(game.state, seat, current))
        self.assertEqual(before, authoritative_state_hash(game.state))

        from quorune.rules.linked_loyalty_emblem_play import EMBLEM_FIELD

        marker = original.annotations[EMBLEM_FIELD]
        for invalid in (dict(marker, controller="C"), dict(marker, schema_version=True),
                        dict(marker, source={}), dict(marker, extra=True)):
            with self.subTest(invalid=invalid), patch.dict(original.annotations, {EMBLEM_FIELD: invalid}):
                self.assertIsNone(current_linked_emblem_play_source(game.state, "A", current))
        self.assertEqual(identity, current_linked_emblem_play_source(game.state, "A", current))

    def test_all_player_library_tops_join_the_original_emblem_and_replay(self):
        from quorune.rules.linked_loyalty_emblem_play import EXILE_FIELD

        game = self.session(927151)
        source = self.add(game.engine, self.SOURCE, zone="hand")
        tops = tuple(self.add(game.engine, self.SCOUT, seat=seat, zone="library", ref=f"linked-top-{seat}")
                     for seat in "ABCD")
        unrelated = self.add(game.engine, self.SCOUT, seat="B", zone="exile", ref="unrelated-prior-exile")
        self.prepare(game, mana={"R": 1})
        self.checkpoint(game)
        identity = self._enter(game, source)
        game = self.replay(game, load=True)
        self._activate(game, source, 2)
        self.assertIsNone(self.resolve(game))
        for top in tops:
            self._assert_receipt(game, identity, top)
        self.assertNotIn(EXILE_FIELD, game.state.cards[unrelated.object_id].annotations)
        self.replay(game, load=True)

    def test_original_target_receipt_survives_the_source_leaving_before_resolution(self):
        game = self.session(927152)
        source = self.add(game.engine, self.SOURCE, zone="hand")
        selected = self.add(game.engine, self.SCOUT, seat="B")
        removal = self.add(game.engine, self.REMOVE, zone="hand")
        self.prepare(game, mana={"R": 1, "W": 1})
        self.checkpoint(game)
        identity = self._enter(game, source)
        self._activate(game, source, -3, [selected.ref])
        self.cast(game, "A", removal, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self._assert_receipt(game, identity, selected)
        self.replay(game, load=True)

    def test_graveyard_group_joins_the_original_stamp_before_independent_red_mana(self):
        game = self.session(927153)
        source = self.add(game.engine, self.SOURCE, zone="hand")
        buried = tuple(self.add(game.engine, self.SCOUT, seat=seat, zone="graveyard", ref=f"linked-buried-{seat}")
                       for seat in "ABCD")
        self.prepare(game, mana={"R": 1})
        self.checkpoint(game)
        identity = self._enter(game, source)
        self._activate(game, source, -8)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        for card in (*buried, source):
            self._assert_receipt(game, identity, card)
        self.assertEqual(3, game.state.players["A"].mana_pool["R"])
        self.replay(game, load=True)

    def test_linked_family_withdrawal_does_not_admit_a_partial_entry_or_raw_role(self):
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.linked_loyalty_emblem import CAPABILITY

        original = self.db.lookup(self.SOURCE, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(original, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertTrue(all(CAPABILITY in node.capability_dependencies for node in ir.faces[0].nodes))
        mutated = replace(original, oracle_text=original.oracle_text.replace("+2:", "+1:"))
        self.assertNotEqual("exact", compile_oracle_card(mutated, **options).status)
        base = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        row, = [value for value in base["capabilities"] if value["id"] == CAPABILITY]
        row.update(status="blocked", blockers=["withdrawn linked source authority"])
        withdrawn = CapabilityRegistry(base)
        withdrawn.mark_evidence_verified(self.registry.evidence_fingerprint)
        options["capability_registry"] = withdrawn
        self.assertNotEqual("exact", compile_oracle_card(original, **options).status)

    def test_emblem_and_actual_arrival_mutants_fail_the_original_native_path(self):
        with patch("quorune.emblems.emblem_source_fields", return_value={}):
            with self.assertRaisesRegex(AssertionError, "the emblem must record"):
                self.test_all_player_library_tops_join_the_original_emblem_and_replay()
        with patch("quorune.effect_runtime.linked_loyalty_emblem.LinkedLoyaltyExileReceipt") as receipt:
            receipt.return_value.to_dict.return_value = {}
            with self.assertRaisesRegex(AssertionError, "linked exile must record"):
                self.test_all_player_library_tops_join_the_original_emblem_and_replay()


class CompiledEmblemValueTests(unittest.TestCase):
    def specification(self):
        from quorune.emblem_program_model import CompiledEmblemSpec, EmblemAbilityProgram
        return CompiledEmblemSpec('fixture:emblem-parent', (EmblemAbilityProgram(
            semantic_key='fixture:emblem-parent:trigger:granted:emblem:1', kind='triggered', event='creature.enter',
            text='Whenever a creature you control enters, draw a card.',
            capabilities=('object.emblem.compiled_abilities', 'zone.draw.library_to_hand')),))

    def test_reference_schema_and_independent_runtime_minimum_are_closed(self):
        from copy import deepcopy
        from quorune.emblem_program_model import CompiledEmblemSpec, compiled_emblem_runtime_dependencies
        spec = self.specification()
        effect = {'op': 'create_compiled_emblem', 'controller': '$controller', 'emblem': spec.to_dict()}
        required = compiled_emblem_runtime_dependencies(raw_semantic_program(effects=(effect,), coverage=(),
            active_zone='battlefield', provenance={}))
        self.assertTrue(set(spec.capabilities) <= set(required))
        for field, value in (('schema_version', True), ('schema_version', 2), ('oracle_id', ''),
                             ('abilities', []), ('unknown', True)):
            data = deepcopy(spec.to_dict());data[field] = value
            with self.subTest(field=field):
                with self.assertRaises((TypeError, ValueError)):
                    CompiledEmblemSpec.from_dict(data)
        for field, value in (('kind', 'activated'), ('event', ''), ('event', 'characteristics.evaluate'), ('capabilities', []), ('unknown', True)):
            data = deepcopy(spec.to_dict());data['abilities'][0][field] = value
            with self.subTest(child_field=field):
                with self.assertRaises((TypeError, ValueError)):
                    CompiledEmblemSpec.from_dict(data)

    def test_unavailable_wrong_source_and_underdeclared_children_fail_before_allocation(self):
        from copy import deepcopy
        from types import SimpleNamespace
        from quorune.emblem_program_model import EMBLEM_CHILD_COVERAGE
        from quorune.emblems import create_compiled_emblem
        from quorune.errors import GameRuleError
        spec = self.specification();reference = spec.abilities[0]
        original = SimpleNamespace(key=reference.semantic_key, oracle_id=spec.oracle_id, active_zone='command',
            event=reference.event, provenance={'granted_only': True}, coverage=(EMBLEM_CHILD_COVERAGE,),
            cost_schema=None, capability_dependencies=reference.capabilities,
            effects=({'op': 'draw', 'player': '$controller', 'count': 1},), handlers=())
        for field, value in (('missing', None), ('key', 'other-program'), ('oracle_id', 'other-source'), ('active_zone', 'battlefield'),
                             ('event', 'spell.cast'), ('coverage', ()), ('provenance', {}),
                             ('capability_dependencies', ('zone.draw.library_to_hand',)), ('trusted', False)):
            host = creation_fixture.EmblemCreationHostFixture();program = deepcopy(original)
            if field not in {'missing', 'trusted'}:
                setattr(program, field, value)
            host.semantics = SimpleNamespace(get=lambda key: None if field == 'missing' else program)
            host.semantic_program_is_current_trusted = lambda p: field != 'trusted'
            before = host.snapshot()
            with self.subTest(field=field):
                with self.assertRaises(GameRuleError):
                    create_compiled_emblem(host, 'A', spec, reason='invalid reference witness')
                self.assertEqual(before, host.snapshot())
        host = creation_fixture.EmblemCreationHostFixture()
        host.semantics = SimpleNamespace(get=lambda key: original)
        from unittest.mock import Mock
        from quorune.semantic_runtime.command_object_execution import execute_command_object_intent
        from quorune.semantic_runtime.creation_intents import CreateCompiledEmblemIntent

        host.semantic_program_is_current_trusted = Mock(return_value=True)
        intent = CreateCompiledEmblemIntent("C", spec, "valid reference witness")
        recipient, ref = execute_command_object_intent(host, intent)
        host.semantic_program_is_current_trusted.assert_called_once_with(original)
        self.assertEqual(("C", "E1"), (recipient, ref))
        from quorune.emblem_programs import command_emblem_programs
        emblem, = host.state.cards.values()
        self.assertEqual(("C", "C", "command"), (emblem.owner, emblem.controller, emblem.zone))
        self.assertEqual([emblem.object_id], host.state.players["C"].zones["command"])
        self.assertEqual([], host.state.players["A"].zones["command"])
        self.assertEqual((reference.text,), tuple(emblem.annotations["emblem_abilities"]))
        self.assertEqual((original,), command_emblem_programs(host.semantics, emblem, program_is_trusted=lambda p: True))
        emblem.object_kind = 'card'
        with self.assertRaises(GameRuleError):
            command_emblem_programs(host.semantics, emblem, program_is_trusted=lambda p: True)

    def test_invalid_ability_containers_never_allocate_command_objects(self):
        from quorune.emblems import create_emblem
        from quorune.errors import GameRuleError

        host = creation_fixture.EmblemCreationHostFixture()
        before = host.snapshot()
        for invalid in ("Draw a card.", b"draw", {"draw": 1}, [None], [1], ["Valid text.", False]):
            with self.subTest(abilities=invalid):
                with self.assertRaises(GameRuleError):
                    create_emblem(host, "B", abilities=invalid)
                self.assertEqual(before, host.snapshot())

    def test_emblem_is_not_a_card_type_in_target_alternatives(self):
        from quorune.target_forms import TargetCharacteristicForm

        form = TargetCharacteristicForm(types_all=("Creature",))
        self.assertTrue(form.matches(types={"creature"}, subtypes=set(), supertypes=set()))
        self.assertFalse(form.matches(types=set(), subtypes=set(), supertypes=set()))
        plane = TargetCharacteristicForm(types_all=("Plane",))
        self.assertEqual(plane, TargetCharacteristicForm.from_mapping(plane.to_dict()))
        for invalid in (("emblem",), ("creature", " EmBlEm "), ("marker",)):
            with self.subTest(types=invalid):
                with self.assertRaisesRegex(ValueError, "card type"):
                    TargetCharacteristicForm(types_all=invalid)
                with self.assertRaisesRegex(ValueError, "card type"):
                    TargetCharacteristicForm.from_mapping({**form.to_dict(), "types_all": list(invalid)})

    def test_source_prevention_validates_the_complete_instruction_before_absent_source_noop(self):
        from quorune.source_prevention import source_prevention_dependencies, source_prevention_subject_unavailable
        from quorune.errors import GameRuleError
        descriptor = {'op': 'create_damage_prevention_shield', 'source': '$source', 'subject': '$source.zone_object',
                      'mode': 'all', 'duration': 'until_end_of_turn', 'source_subject_version': 1}
        self.assertEqual(('damage.prevention.persistent_amount',), source_prevention_dependencies(descriptor))
        resolved = {**descriptor, 'source': 'original-source', 'subject': None}
        self.assertTrue(source_prevention_subject_unavailable(None, resolved, actor='A'))
        for field, value in (('source_subject_version', True), ('mode', 'unknown'), ('duration', 'permanent'), ('unknown', True)):
            with self.subTest(field=field):
                with self.assertRaises((TypeError, ValueError)):
                    source_prevention_dependencies({**descriptor, field: value})
                with self.assertRaises(GameRuleError):
                    source_prevention_subject_unavailable(None, {**resolved, field: value}, actor='A')


class CompiledEmblemCompilerTests(unittest.TestCase):
    def test_zero_loyalty_symbol_is_distinct_from_zero_mana(self):
        from quorune.abilities import parse_activated_abilities
        zero, = parse_activated_abilities(card_name='Generic Walker', oracle_text='0: Create a 2/2 white Knight Ally creature token.')
        free, = parse_activated_abilities(card_name='Generic Artifact', oracle_text='{0}: Create a 2/2 white Knight Ally creature token.')
        self.assertEqual(0, zero.loyalty_delta)
        self.assertFalse(zero.uncompiled_costs)
        self.assertIsNone(free.loyalty_delta)

    def test_source_walker_animation_retains_types_and_prevents_damage_to_itself(self):
        text = ('+1: Until end of turn, this planeswalker becomes a 5/5 Human Soldier Ally creature '
                "with indestructible that's still a planeswalker. Prevent all damage that would be dealt to him this turn.")
        ir = compile_oracle_card(record(text, 'Planeswalker — Generic'),
            capability_registry=load_default_capability_registry(), capability_profile='commander_review')
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(2, len(node.effects))
        self.assertEqual('$source.zone_object', node.effects[0]['card'])

    def test_static_and_triggered_emblem_children_are_bound_to_command_objects(self):
        registry = load_default_capability_registry()
        for body in ('Creatures you control get +1/+1.',
                     'At the beginning of your end step, create a 1/1 white Soldier creature token.'):
            for prefix, type_line in (('', 'Sorcery'), ('−2: ', 'Planeswalker — Generic')):
                with self.subTest(body=body, prefix=prefix):
                    ir = compile_oracle_card(record(prefix + 'You get an emblem with "' + body + '"', type_line),
                        capability_registry=registry, capability_profile='commander_review')
                    self.assertEqual('exact', ir.status, ir.material_residuals)
                    parent, child = ir.faces[0].nodes
                    self.assertEqual('create_compiled_emblem', parent.effects[0]['op'])
                    self.assertEqual('command', child.active_zone)
                    self.assertTrue(child.kind.startswith('granted_'))
                    self.assertIn('compiled-emblem-child', child.runtime_coverage)
                    self.assertEqual(body, child.text)
                    self.assertIn('object.emblem.compiled_abilities', parent.capability_dependencies)

    def test_unknown_emblem_child_keeps_the_whole_parent_residual(self):
        registry = load_default_capability_registry()
        for body in ('Perform an unsupported action.', "Your opponents can't cast noncreature spells."):
            with self.subTest(body=body):
                ir = compile_oracle_card(record('You get an emblem with "' + body + '"', 'Sorcery'),
                    capability_registry=registry, capability_profile='commander_review')
                self.assertNotEqual('exact', ir.status)

    def test_emblem_compiler_omission_is_killed(self):
        from unittest.mock import patch
        with patch('quorune.compiler.emblem_nodes.compiled_emblem_nodes', return_value=None):
            ir = compile_oracle_card(record('You get an emblem with "Creatures you control get +1/+1."', 'Sorcery'),
                capability_registry=load_default_capability_registry(), capability_profile='commander_review')
        self.assertNotEqual('exact', ir.status)


class CompiledEmblemRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    setUpClass = classmethod(source_fixture.SourceSelfOptionalRuntimeTests.setUpClass.__func__)
    tearDownClass = classmethod(source_fixture.SourceSelfOptionalRuntimeTests.tearDownClass.__func__)
    session = source_fixture.SourceSelfOptionalRuntimeTests.session
    add = source_fixture.SourceSelfOptionalRuntimeTests.add
    checkpoint = source_fixture.SourceSelfOptionalRuntimeTests.checkpoint
    resolve = source_fixture.SourceSelfOptionalRuntimeTests.resolve
    replay = source_fixture.SourceSelfOptionalRuntimeTests.replay
    prepare = source_fixture.SourceSelfOptionalRuntimeTests.prepare
    cast = source_fixture.SourceSelfOptionalRuntimeTests.cast
    choose = source_fixture.SourceSelfOptionalRuntimeTests.choose
    def assert_closed(self, session, card):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        program = compile_best_available_card_program(self.db, self.db.lookup(card.printed_name),
            semantic_registry=session.engine.semantics, capability_registry=self.registry, capability_profile='commander_review')
        binding = bind_card_program_runtime(program, capability_registry=self.registry, profile='commander_review')
        self.assertTrue(binding['strict_capability_ready'], {
            'card': card.printed_name, 'trust_basis': binding['trust_basis'], 'blockers': binding['blockers'],
            'programs': [(p.ability_id, p.trust_level) for p in session.engine.semantics.programs_for_oracle(card.oracle_id)]})

    def activate(self, session, source, ability):
        for _ in range(12):
            if session.state.priority_player == 'A':
                break
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        rows = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        offered, = [row for row in rows if row['id'] == 'activate:' + source.ref + ':' + ability]
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:B', {'action_id': offered['id'], 'pay': 'auto'}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act('pilot:A', {'action_id': offered['id'], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)

    def test_original_emblem_parents_and_children_have_complete_bindings(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.oracle_ir import register_generated_programs
        from quorune.semantics import SemanticRegistry
        semantics = SemanticRegistry()
        for name in ('Huatli, Radiant Champion', 'Gideon, Ally of Zendikar', 'Ajani, Adversary of Tyrants'):
            with self.subTest(name=name):
                card = self.db.lookup(name)
                register_generated_programs(self.db, semantics, (card,), trust_level='provisional',
                    capability_registry=self.registry, capability_profile='commander_review',
                    promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
                    promote_exact_effect_programs=True, promote_exact_capability_declarations=True)
                program = compile_best_available_card_program(self.db, card, semantic_registry=semantics,
                    capability_registry=self.registry, capability_profile='commander_review')
                binding = bind_card_program_runtime(program, capability_registry=self.registry, profile='commander_review')
                self.assertTrue(binding['strict_capability_ready'], {'card': name, 'blockers': binding['blockers']})

    def _huatli_after_creator_dies(self):
        session = self.session(402140)
        creator = self.add(session.engine, 'Huatli, Radiant Champion', ref='actual-huatli-emblem-creator')
        creator.counters['loyalty'] = 8
        entrant = self.add(session.engine, 'Generic Optional Ground', zone='hand', ref='actual-emblem-entrant')
        private = self.add(session.engine, 'Generic Bound Growth', seat='D', zone='hand', ref='emblem-private-card')
        self.assert_closed(session, creator)
        self.prepare(session)
        self.checkpoint(session)
        self.activate(session, creator, 'ab3')
        self.assertEqual('graveyard', session.state.cards[creator.object_id].zone)
        self.resolve(session)
        emblem, = [card for card in session.state.cards.values() if card.object_kind == 'emblem']
        self.assertEqual(('A', 'A', 'command'), (emblem.owner, emblem.controller, emblem.zone))
        ability = "Whenever a creature you control enters, you may draw a card."
        self.assertEqual([ability], emblem.annotations["emblem_abilities"])
        self.assertEqual(ability, session.engine._effective_card_data(emblem)["oracle_text"])
        self.assertEqual(1, session.state.players["A"].zones["command"].count(emblem.object_id))
        session = self.replay(session, load=True)
        self.assertEqual(emblem.logical_object_id, session.state.cards[emblem.object_id].logical_object_id)
        return session, creator, entrant, private, emblem

    def test_original_huatli_emblem_triggers_after_creator_dies_and_replays_private_draw(self):
        session, creator, entrant, private, emblem = self._huatli_after_creator_dies()
        before = len(session.state.players['A'].draw_history)
        self.cast(session, 'A', entrant)
        decision = self.resolve(session)
        self.assertIsNotNone(decision, 'The command-zone emblem did not offer its draw')
        self.assertEqual('semantic.choice', decision.kind)
        self.assertEqual(emblem.object_id, session.state.stack[-1].source_object_id)
        session = self.replay(session, load=True)
        self.choose(session, choice='apply')
        self.resolve(session)
        self.assertEqual(before + 1, len(session.state.players['A'].draw_history))
        self.assertEqual('graveyard', session.state.cards[creator.object_id].zone)
        for viewer in 'ABC':
            self.assertNotIn(private.ref, json.dumps(session.packet('pilot:' + viewer, full=True)))
        self.replay(session, load=True)

    def test_command_program_provider_omission_is_killed_by_original_huatli(self):
        session, _, entrant, _, emblem = self._huatli_after_creator_dies()
        before = len(session.state.players["A"].draw_history)
        with patch("quorune.emblem_programs.command_emblem_programs", return_value=()) as provider:
            self.cast(session, "A", entrant)
            self.assertIsNone(self.resolve(session))
            self.assertTrue(any(call.args[1].object_id == emblem.object_id for call in provider.call_args_list))
        self.assertEqual("battlefield", session.state.cards[entrant.object_id].zone)
        self.assertEqual(before, len(session.state.players["A"].draw_history))
        self.assertFalse(session.state.stack)

    def test_duplicate_provider_identity_rolls_back_without_losing_the_original_trigger(self):
        from quorune.errors import GameRuleError

        session, _, entrant, _, emblem = self._huatli_after_creator_dies()
        engine = session.engine
        before = authoritative_state_hash(engine.state)
        with patch.object(engine, "_stable_runtime_id", return_value=emblem.object_id):
            with self.assertRaisesRegex(GameRuleError, "fresh object identity"):
                with engine.transaction():
                    engine.create_emblem("B", abilities=["Creatures you control have flying."])
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual(1, engine.state.players["A"].zones["command"].count(emblem.object_id))
        self.assertNotIn(emblem.object_id, engine.state.players["B"].zones["command"])
        self.cast(session, "A", entrant)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.assertEqual([emblem.object_id], [item.source_object_id for item in session.state.stack])
        self.replay(session, load=True)

    def test_ring_retention_ignores_same_label_and_rejects_another_emblems_identity(self):
        from quorune.ring_model import RingStateError
        from quorune.ring_state import (
            RING_STATE_ANNOTATION, commit_ring_bearer_choice, current_ring_state, prepare_ring_temptation,
        )

        engine = self.session(402148).engine
        fake_ref = engine.create_emblem("B", abilities=("Creatures you control have flying.",),
                                        display_label="The Ring")
        self.assertIsNone(current_ring_state(engine, "B"))
        plan = prepare_ring_temptation(engine, player="B", reason="named command emblem")
        commit_ring_bearer_choice(engine, plan, None)
        real = engine.state.cards[plan.state.emblem.object_id]
        fake, = (card for card in engine.state.cards.values() if card.ref == fake_ref)
        self.assertEqual(real.printed_name, fake.printed_name)
        self.assertNotEqual(real.object_id, fake.object_id)
        self.assertEqual(plan.state, current_ring_state(engine, "B"))
        self.assertEqual((), engine._public_object_query_result(fake).public_rules_names)
        before = authoritative_state_hash(engine.state)
        with patch.dict(fake.annotations, {RING_STATE_ANNOTATION: real.annotations[RING_STATE_ANNOTATION]}):
            with self.assertRaisesRegex(RingStateError, "does not match"):
                current_ring_state(engine, "B")
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_command_target_snapshots_keep_only_the_commander_in_card_category(self):
        from quorune.selection.target_query import target_snapshot

        engine = self.session(402147).engine
        command = engine.state.players["B"].zones["command"]
        commander_id, = command
        commander = engine.state.cards[commander_id]
        ref = engine.create_emblem("B", abilities=("Creatures you control have flying.",),
                                   display_label=commander.printed_name)
        before = authoritative_state_hash(engine.state)
        self.assertEqual("card", target_snapshot(engine, commander.ref)["category"])
        self.assertEqual("emblem", target_snapshot(engine, ref)["category"])
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_command_counts_and_public_names_distinguish_a_label_from_a_card(self):
        from quorune.object_query import ObjectQuerySpec, object_matches_query
        from quorune.projection import StateProjector
        from quorune.rules.distinct_public_names import distinct_public_name_count

        session = self.session(402146)
        engine = session.engine
        body = self.add(engine, "Generic Optional Ground", seat="B", ref="public-namesake")
        command = engine.state.players["B"].zones["command"]
        commander_id, = command
        ability = "Creatures you control have flying."
        engine.apply_effect({
            "op": "create_emblem", "controller": "B", "abilities": [ability],
            "display_label": body.printed_name,
        }, actor="A")
        emblem, = (engine.state.cards[key] for key in command if key != commander_id)
        ref = emblem.ref
        self.assertEqual(("B", "B", "command"), (emblem.owner, emblem.controller, emblem.zone))
        self.assertEqual("emblem", emblem.object_kind)
        self.assertFalse(emblem.is_card_object)
        self.assertTrue(engine.state.cards[commander_id].is_commander)
        self.assertNotIn(emblem.object_id, engine.state.players["A"].zones["command"])
        effective = engine._effective_card_data(emblem)
        self.assertEqual(("", "", "", []), tuple(effective[key] for key in ("name", "mana_cost", "type_line", "colors")))
        rows = [engine._public_object_query_result(engine.state.cards[key]) for key in (*command, body.object_id)]
        self.assertEqual([commander_id], [row.object_id for row in rows if row.zone == "command" and row.physical_card])
        permanents = ObjectQuerySpec(zones=("battlefield",))
        self.assertEqual([body.ref], [row.ref for row in rows if object_matches_query(row, permanents)])
        self.assertEqual([body.ref], [row.ref for row in rows if body.printed_name in row.public_rules_names])
        emblem_row, = (row for row in rows if row.ref == ref)
        self.assertEqual((), emblem_row.types)
        self.assertEqual(0, distinct_public_name_count([emblem_row.public_rules_names]))
        self.assertEqual(1, distinct_public_name_count(row.public_rules_names for row in rows if row.ref in {body.ref, ref}))
        projector = StateProjector(self.db, engine.state)
        for observer in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            players = projector._snapshot(observer)["players"]
            shown, = (item for item in players["B"]["cmd"] if item["id"] == ref)
            self.assertEqual(("emblem", body.printed_name, ability), (shown["kind"], shown["n"], shown["o"]))
            self.assertNotIn("hand", players["B"])

    def test_original_koth_emblem_is_a_colorless_command_damage_source_after_creator_dies(self):
        session = self.session(402145)
        creator = self.add(session.engine, 'Koth, Fire of Resistance')
        creator.counters['loyalty'] = 7
        mountain = self.add(session.engine, 'Mountain', zone='hand', ref='emblem-triggering-mountain')
        protected = self.add(session.engine, 'Silver Knight', seat='B', ref='red-protected-emblem-target')
        self.assert_closed(session, creator)
        self.assert_closed(session, protected)
        self.prepare(session)
        self.checkpoint(session)
        self.activate(session, creator, 'ab3')
        self.resolve(session)
        self.assertEqual('graveyard', session.state.cards[creator.object_id].zone)
        emblem, = [c for c in session.state.cards.values() if c.object_kind == 'emblem']
        self.assertEqual([], session.engine._effective_card_data(emblem)['colors'])
        rows = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        offered, = [row for row in rows if mountain.ref in row['id']]
        accepted = session.act('pilot:A', {'action_id': offered['id']})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual('semantic.target', session.state.pending_decision.kind)
        self.assertEqual(emblem.object_id, session.state.stack[-1].source_object_id)
        schema = session.packet('pilot:A', full=True)['decision']['ctx']['target_schema']
        self.assertIn(protected.ref, schema['legal_refs'])
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:B', {'action_id': 'choose', 'targets': [protected.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        self.choose(session, targets=[protected.ref])
        self.resolve(session)
        self.assertEqual('graveyard', session.state.cards[protected.object_id].zone)
        self.replay(session, load=True)

    def test_original_gideon_emblems_stack_after_bounce_and_keep_owner_after_creator_control_change(self):
        session = self.session(402141)
        creator = self.add(session.engine, 'Gideon, Ally of Zendikar', ref='actual-gideon-emblem-creator')
        creator.counters['loyalty'] = 5
        creature = self.add(session.engine, 'Generic Optional Ground', ref='friendly-emblem-recipient')
        foreign = self.add(session.engine, 'Generic Optional Ground', seat='B', ref='foreign-emblem-recipient')
        bounce = self.add(session.engine, 'Generic Optional Bounce', zone='hand')
        control = self.add(session.engine, 'Confiscate', seat='B', zone='hand')
        flash = self.add(session.engine, 'Vedalken Orrery', seat='B')
        self.assert_closed(session, creator)
        self.assert_closed(session, control)
        self.assert_closed(session, flash)
        self.prepare(session, mana={'W': 4, 'U': 1})
        session.state.players['B'].mana_pool.update(U=6)
        self.checkpoint(session)
        self.activate(session, creator, 'ab3')
        self.cast(session, 'B', control, [creator.ref])
        self.resolve(session)
        self.assertEqual('B', session.state.cards[creator.object_id].controller)
        original, = (card for card in session.state.cards.values() if card.object_kind == "emblem")
        self.assertEqual(("A", "A"), (original.owner, original.controller))
        self.assertIn(original.object_id, session.state.players["A"].zones["command"])
        self.assertNotIn(original.object_id, session.state.players["B"].zones["command"])
        self.assertEqual(3, session.engine._numeric_stat(creature.object_id, 'power'))
        self.assertEqual(2, session.engine._numeric_stat(foreign.object_id, 'power'))
        self.cast(session, 'A', bounce, [creator.ref])
        self.resolve(session)
        self.assertEqual('hand', session.state.cards[creator.object_id].zone)
        self.assertEqual(3, session.engine._numeric_stat(creature.object_id, 'power'))
        self.cast(session, 'A', creator)
        self.resolve(session)
        self.activate(session, creator, 'ab3')
        self.resolve(session)
        emblems = [card for card in session.state.cards.values() if card.object_kind == 'emblem']
        self.assertEqual(2, len(emblems))
        self.assertTrue(all((card.owner, card.controller, card.zone) == ("A", "A", "command") for card in emblems))
        self.assertIn(original.logical_object_id, {card.logical_object_id for card in emblems})
        self.assertEqual(2, len({card.logical_object_id for card in emblems}))
        self.assertEqual((4, 8), tuple(session.engine._numeric_stat(creature.object_id, stat) for stat in ('power', 'toughness')))
        self.assertEqual((2, 6), tuple(session.engine._numeric_stat(foreign.object_id, stat) for stat in ('power', 'toughness')))
        self.assertEqual('graveyard', session.state.cards[creator.object_id].zone)
        session = self.replay(session, load=True)
        self.assertEqual(4, session.engine._numeric_stat(creature.object_id, 'power'))
        self.assertEqual(2, session.engine._numeric_stat(foreign.object_id, 'power'))
        self.replay(session, load=True)

    def test_original_gideon_zero_loyalty_uses_the_same_permanent_limit_without_changing_counters(self):
        session = self.session(402142)
        creator = self.add(session.engine, 'Gideon, Ally of Zendikar')
        creator.counters['loyalty'] = 4
        self.assert_closed(session, creator)
        self.prepare(session)
        self.checkpoint(session)
        self.activate(session, creator, 'ab2')
        self.resolve(session)
        self.assertEqual(4, session.state.cards[creator.object_id].counters['loyalty'])
        tokens = [c for c in session.state.cards.values() if c.is_token and c.zone == 'battlefield']
        self.assertEqual(1, len(tokens))
        self.assertEqual((2, 2), tuple(session.engine._numeric_stat(tokens[0].object_id, stat) for stat in ('power', 'toughness')))
        rows = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        self.assertFalse(any(row['id'].startswith('activate:' + creator.ref + ':') for row in rows))
        before = authoritative_state_hash(session.state)
        rejected = session.act('pilot:A', {'action_id': 'activate:' + creator.ref + ':ab2', 'pay': 'auto'})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.replay(session, load=True)

    def test_source_animation_and_shield_do_not_follow_departed_creator(self):
        session = self.session(402144)
        creator = self.add(session.engine, 'Gideon, Ally of Zendikar')
        creator.counters['loyalty'] = 4
        bounce = self.add(session.engine, 'Generic Optional Bounce', zone='hand')
        self.assert_closed(session, creator)
        self.prepare(session, mana={'U': 1})
        self.checkpoint(session)
        self.activate(session, creator, 'ab1')
        self.cast(session, 'A', bounce, [creator.ref])
        self.resolve(session)
        self.assertEqual('hand', session.state.cards[creator.object_id].zone)
        self.assertFalse(session.state.damage_prevention_shields)
        self.replay(session, load=True)

    def test_original_gideon_animation_prevents_incoming_damage_but_deals_its_own_combat_damage(self):
        session = self.session(402143)
        creator = self.add(session.engine, 'Gideon, Ally of Zendikar')
        creator.counters['loyalty'] = 4
        creator.acquired_control_turn_count = -1
        blocker = self.add(session.engine, 'Generic Optional Ground', seat='B', ref='gideon-animation-blocker')
        bolt = self.add(session.engine, 'Lightning Bolt', seat='B', zone='hand')
        self.assert_closed(session, creator)
        self.prepare(session)
        session.state.players['B'].mana_pool['R'] = 1
        self.checkpoint(session)
        self.activate(session, creator, 'ab1')
        self.resolve(session)
        self.assertEqual((5, 5), tuple(session.engine._numeric_stat(creator.object_id, stat) for stat in ('power', 'toughness')))
        types, subtypes, _ = session.engine._type_parts(session.engine._effective_card_data(session.state.cards[creator.object_id])['type_line'])
        self.assertTrue({'creature', 'planeswalker'} <= set(types))
        self.assertTrue({'gideon', 'human', 'soldier', 'ally'} <= set(subtypes))
        self.cast(session, 'B', bolt, [creator.ref])
        self.resolve(session)
        self.assertEqual(0, session.state.cards[creator.object_id].marked_damage)
        self.assertEqual(5, session.state.cards[creator.object_id].counters['loyalty'])
        for _ in range(24):
            if session.state.pending_decision.kind == 'combat.attackers':
                break
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        else:
            self.fail('The animated planeswalker did not reach its real combat')
        accepted = session.act('pilot:A', {'action_id': 'attack', 'attackers': {creator.ref: 'B'}})
        self.assertTrue(accepted.ok, accepted.summary)
        for _ in range(16):
            if session.state.pending_decision.kind == 'combat.blockers':
                break
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        accepted = session.act('pilot:B', {'action_id': 'block', 'blocks': {blocker.ref: creator.ref}})
        self.assertTrue(accepted.ok, accepted.summary)
        for _ in range(24):
            if session.state.cards[blocker.object_id].marked_damage == 5:
                break
            if session.state.pending_decision.kind == 'combat.damage':
                result = session.act(session.pending_principals()[0], {'action_id': 'assign_damage',
                    'assignments': [{'source': creator.ref, 'target': blocker.ref, 'amount': 5}]})
            else:
                result = session.act(session.pending_principals()[0], {'action_id': 'pass'})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual(5, session.state.cards[blocker.object_id].marked_damage)
        self.assertEqual(0, session.state.cards[creator.object_id].marked_damage)
        self.assertEqual(5, session.state.cards[creator.object_id].counters['loyalty'])
        self.replay(session, load=True)


TEZZERET = "Tezzeret, Cruel Captain"
PROFILE = "commander_review"


class TezzeretArtifactResultTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "tezzeret-artifact-result.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "conditional-receiver-union-cards.json",
            fixtures / "counter-prohibition-cards.json",
            fixtures / "backup-cards.json",
            fixtures / "activation-result-views-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Artifact loyalty and emblem", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def assert_command(self, game, seat, command):
        result = game.act(f"pilot:{seat}", command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act(f"pilot:{seat}", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def ready(self, game, source, loyalty, *other, mana=None):
        source.counters["loyalty"] = loyalty
        game.state.config.semantic_policy = "trusted_only"
        for card in (source, *other):
            self.assert_closed(game, card)
        self.prepare(game, mana=mana or {})
        self.checkpoint(game)

    def activate(self, game, source, delta, targets=()):
        self.priority(game, "A")
        abilities = game.engine._activated_abilities(game.state.cards[source.object_id])
        ability, = (ability for ability in abilities if ability.loyalty_delta == delta)
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        row, = (row for row in rows if row.get("source") == source.ref and row.get("ability") == ability.ability_id)
        command = {"action_id": row["id"], "targets": list(targets), "pay": "auto"}
        self.reject(game, "B", command)
        self.assert_command(game, "A", command)

    def begin_emblem_combat(self, game, source, target, *, foreign=None):
        self.activate(game, source, -7)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertIsNone(self.resolve(game))
        emblem, = (card for card in game.state.cards.values() if card.object_kind == "emblem")
        self.assertEqual(("A", "command"), (emblem.controller, emblem.zone))
        self.until(game, lambda state: state.state.pending_decision.kind == "semantic.target")
        self.assertEqual("beginning_combat", game.state.step)
        self.assertEqual(emblem.object_id, game.state.stack[-1].source_object_id)
        if foreign is not None:
            self.reject(game, "A", {"action_id": "choose", "targets": [foreign.ref]})
        self.target(game, "A", [target.ref])

    def test_tezzeret_complete_oracle_and_closed_emblem_scope(self):
        card = self.db.lookup(TEZZERET, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual(("exact", ()), (ir.status, ir.material_residuals))
        face, = ir.faces
        self.assertEqual({1, 2, 3, 4}, {node.span.line for node in face.nodes})
        report, semantics = register_card(self.db, self.registry, TEZZERET)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        programs = tuple(semantics.programs_for_oracle(card.oracle_id))
        self.assertEqual({-7, -3, 0}, {program.cost_schema["loyalty_delta"] for program in programs
                         if program.event == "activate"})
        child, = (program for program in programs if program.active_zone == "command")
        self.assertEqual("step.begin", child.event)
        self.assertIn(ANIMATION_CAPABILITY, child.capability_dependencies)
        first, result = thaw_value(child.effects)
        self.assertEqual("place_counters", first["op"])
        self.assertEqual(3, first["amount"])
        self.assertEqual("counter_then_animate", result["condition"]["kind"])
        for variant in (replace(child, effects=(result, first)),
                        replace(child, target_schema={**child.target_schema, "controller_relation": "any"}),
                        replace(child, active_zone="battlefield")):
            self.assertFalse(bind_semantic_program_runtime(
                variant, capability_registry=self.registry, profile=PROFILE,
            )["strict"])
        declared = tuple(value for value in child.capability_dependencies if value != ANIMATION_CAPABILITY)
        withdrawn = replace(child, capability_dependencies=declared,
                            capability_closure=self.registry.closure(declared, profile=PROFILE).to_dict())
        binding = bind_semantic_program_runtime(withdrawn, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(binding["strict"])
        self.assertTrue(binding["blockers"])
        with patch("quorune.compiler.emblem_nodes._artifact_animation_emblem_child", return_value=None):
            omitted = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
            self.assertNotEqual("exact", omitted.status)

    def test_tezzeret_post_counter_guard_uses_original_incarnation_and_retaining_types(self):
        from types import SimpleNamespace

        from quorune.continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
        from quorune.object_query import ObjectQueryResult
        from quorune.resolution_characteristic_model import fixed_resolution_characteristic_instruction
        from quorune.rules.conditional_artifact_results import (
            combat_artifact_animation_result, resolve_artifact_target_branch,
        )
        from quorune.semantic_runtime.stack_instruction_preparation import prepare_source_bound_resolution

        effects, target_schema = combat_artifact_animation_result(
            "Put three +1/+1 counters on target artifact you control. "
            "If it's not a creature, it becomes a 0/0 Robot artifact creature."
        )
        self.assertEqual(["artifact"], target_schema["types_any"])
        self.assertEqual("you", target_schema["controller_relation"])
        counter, branch = effects
        self.assertEqual(3, counter["amount"])
        initial = ObjectQueryResult(
            object_id="land", ref="target-ref", printed_name="Artifact Land", owner="A",
            controller="A", zone="battlefield", types=("artifact", "land"),
            subtypes=("forest",), logical_object_id="original-incarnation",
        )
        after_counter = replace(initial, types=("land",), controller="B")
        expected_ref = initial.ref
        card = SimpleNamespace(ref=expected_ref, zone_change_counter=3)
        host = SimpleNamespace(
            state=SimpleNamespace(cards={initial.object_id: card}),
            _semantic_value=lambda value, item: item.targets[0],
        )
        item = SimpleNamespace(targets=[expected_ref], context={"target_snapshots": {
            expected_ref: {"object_id": initial.object_id, "zone_change_counter": 3},
        }})
        self.assertEqual((False, None), prepare_source_bound_resolution(host, item, branch, 1))
        bound_child = {**branch["effects"][0], "card": expected_ref}
        bound = {**branch, "player": "A", "condition_target": expected_ref, "effects": [bound_child]}
        query = SimpleNamespace(object=lambda ref, *, zones: after_counter)
        animation, = resolve_artifact_target_branch(bound, actor="A", stack_controller="A", query=query)
        spec, target = fixed_resolution_characteristic_instruction(animation, resolved=True)
        self.assertEqual(expected_ref, target)
        self.assertEqual(ContinuousEffectDuration.ZONE_OBJECT, spec.duration)
        self.assertEqual((
            (Layer.TYPE, "4", (
                ContinuousOperation("add_types", ("Artifact", "Creature"), field="card_types"),
                ContinuousOperation("add_types", ("Robot",), field="subtypes"),
            )),
            (Layer.POWER_TOUGHNESS, "7b", (
                ContinuousOperation("set_power_toughness", (0, 0)),
            )),
        ), spec.layer_operations())

        after_counter = replace(after_counter, types=("land", "creature"))
        self.assertEqual((), resolve_artifact_target_branch(bound, actor="A", stack_controller="A", query=query))
        card.zone_change_counter = 4
        self.assertEqual((True, None), prepare_source_bound_resolution(host, item, branch, 1))

    def test_tezzeret_zero_untaps_both_legal_types_and_counts_only_artifact_creatures(self):
        for offset, (name, count) in enumerate((
            ("Ornithopter", 1), ("Cultivator's Caravan", 0), ("Grizzly Bears", 0),
        )):
            with self.subTest(target=name):
                game = self.session(77103400 + offset)
                source = self.add(game.engine, TEZZERET)
                target = self.add(game.engine, name, seat="B")
                target.tapped = True
                self.ready(game, source, 5, target)
                self.activate(game, source, 0, [target.ref])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                moved = game.state.cards[target.object_id]
                self.assertFalse(moved.tapped)
                self.assertEqual(count, moved.counters.get("+1/+1", 0))
                self.assertEqual(5, game.state.cards[source.object_id].counters["loyalty"])
                self.replay(game, load=True)

    def test_tezzeret_zero_revalidates_an_announced_artifact_before_both_instructions(self):
        game = self.session(77103409)
        source = self.add(game.engine, TEZZERET)
        target = self.add(game.engine, "Ornithopter", seat="B")
        response = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        target.tapped = True
        game.state.players["B"].mana_pool["U"] = 1
        self.ready(game, source, 5, target, response)
        self.activate(game, source, 0, [target.ref])
        self.cast(game, "B", response, [target.ref])
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        returned = game.state.cards[target.object_id]
        self.assertEqual("hand", returned.zone)
        self.assertEqual({}, returned.counters)
        self.replay(game, load=True)

    def test_tezzeret_combat_emblem_locks_vehicle_form_through_cleanup_and_expires_on_blink(self):
        game = self.session(77103410)
        source = self.add(game.engine, TEZZERET)
        vehicle = self.add(game.engine, "Cultivator's Caravan")
        blink = self.add(game.engine, "Ephemerate", zone="hand")
        spare = next(oid for oid in game.state.players["A"].zones["hand"] if oid != blink.object_id)
        game.engine.move_card(spare, "graveyard", log=False)
        self.ready(game, source, 7, vehicle, blink)
        self.add(game.engine, "Generic Bound Plains")
        foreign = self.add(game.engine, "Ornithopter", seat="B")
        self.checkpoint(game)
        self.begin_emblem_combat(game, source, vehicle, foreign=foreign)
        self.assertEqual([vehicle.ref], list(game.state.stack[-1].targets))
        self.assertNotIn(foreign.ref, game.state.stack[-1].targets)
        self.assertNotIn(blink.ref, json.dumps(game.packet("pilot:B", full=True)))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))

        def assert_form():
            current = game.state.cards[vehicle.object_id]
            types, subtypes, _ = game.engine._effective_type_parts(current)
            self.assertTrue({"artifact", "creature"} <= set(types))
            self.assertTrue({"robot", "vehicle"} <= set(subtypes))
            self.assertEqual((3, 3), tuple(game.engine._numeric_stat(current.object_id, stat)
                                          for stat in ("power", "toughness")))
            self.assertEqual(3, current.counters["+1/+1"])
            self.assertTrue(any(ability.mana_ability for ability in game.engine._activated_abilities(current)))

        assert_form()
        self.until(game, lambda state: state.state.active_player == "B" and
                   state.state.step == "beginning_combat")
        assert_form()
        self.assertFalse(game.state.stack)
        original = game.state.cards[vehicle.object_id].logical_object_id
        self.cast(game, "A", blink, [vehicle.ref])
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[vehicle.object_id]
        self.assertEqual("battlefield", current.zone)
        self.assertNotEqual(original, current.logical_object_id)
        self.assertNotIn("creature", game.engine._effective_type_parts(current)[0])
        self.assertEqual(0, current.counters.get("+1/+1", 0))
        self.replay(game, load=True)

    def test_tezzeret_combat_emblem_preserves_existing_creature_and_animates_after_denied_counters(self):
        for prevent in (False, True):
            with self.subTest(prevent=prevent):
                game = self.session(77103420 + prevent)
                source = self.add(game.engine, TEZZERET)
                if prevent:
                    target = self.add(game.engine, "Cultivator's Caravan")
                    modifier = self.add(game.engine, "Solemnity", seat="B")
                    self.ready(game, source, 7, target, modifier)
                else:
                    target = self.add(game.engine, "Ornithopter")
                    self.ready(game, source, 7, target)
                self.begin_emblem_combat(game, source, target)
                self.assertIsNone(self.resolve(game))
                current = game.state.cards[target.object_id]
                if prevent:
                    self.assertEqual("graveyard", current.zone)
                    self.assertEqual(0, current.counters.get("+1/+1", 0))
                else:
                    self.assertEqual((3, 5), tuple(game.engine._numeric_stat(current.object_id, stat)
                                                  for stat in ("power", "toughness")))
                    self.assertIn("flying", game.engine._combat_keywords(current))
                    self.assertNotIn("robot", game.engine._effective_type_parts(current)[1])
                self.replay(game, load=True)


class CommandStormEmblemNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from scripts.compact_ci_dependencies import read_card_fixture

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        original = ROOT / "tests/fixtures/bound-effect-program-cards.json"
        stock = read_card_fixture(original)
        body = next(row for row in stock["cards"] if row["name"] == "Generic Bound Body")
        spell = {**body, "type_line": "Instant", "mana_cost": "{0}", "cmc": 0, "power": None, "toughness": None}
        cards = [
            {**body, "oracle_id": "3c970f43-17da-4187-a084-efd53b579067", "name": "Ral, Crackling Wit",
             "type_line": "Legendary Planeswalker — Ral", "mana_cost": "{2}{U}{R}", "cmc": 4,
             "loyalty": "4", "power": None, "toughness": None,
             "colors": ["R", "U"], "color_identity": ["R", "U"], "keywords": [],
             "oracle_text": (
                 "Whenever you cast a noncreature spell, put a loyalty counter on Ral.\n"
                 "+1: Create a 1/1 blue and red Otter creature token with prowess.\n"
                 "−3: Draw three cards, then discard two cards.\n"
                 '−10: Draw three cards. You get an emblem with "Instant and sorcery spells you cast have storm." '
                 "(Whenever you cast an instant or sorcery spell, copy it for each spell cast before it this turn.)"
             )},
            {**body, "oracle_id": "00000000-0000-4000-8000-000000012264", "name": "Harbor Cartographer",
             "type_line": "Legendary Planeswalker — Cartographer", "loyalty": "3", "power": None, "toughness": None,
             "oracle_text": '-2: Draw two cards. You get an emblem with "Instant and sorcery spells you cast have storm."'},
            {**spell, "oracle_id": "00000000-0000-4000-8000-000000012265", "name": "Needle Map", "oracle_text": "You gain 1 life."},
            {**spell, "oracle_id": "00000000-0000-4000-8000-000000012266", "name": "Tethered Gale",
             "oracle_text": "Storm\nYou gain 1 life.", "keywords": ["Storm"]},
            {**spell, "oracle_id": "00000000-0000-4000-8000-000000012267", "name": "Wind Plate",
             "type_line": "Artifact", "oracle_text": ""},
        ]
        fixture = folder / "command-storm-original.json"
        fixture.write_text(json.dumps({**stock, "cards": cards, "rulings": []}), encoding="utf-8")
        path = folder / "command-storm.sqlite3"
        build_fixture_database([original, fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Original command Storm", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                  DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def _activate_ral(self, game, ral, ability_id):
        self.priority(game, "A")
        result = game.act("pilot:A", {"action_id": f"activate:{ral.ref}:{ability_id}", "pay": "auto"})
        self.assertTrue(result.ok, result.summary)

    def _order_ral_triggers(self, game):
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        batch, = [group for queue in game.state.pending_trigger_batches for group in queue.groups if group.controller == "A"]
        result = game.act("pilot:A", {"action_id": "order", "triggers": [item.ref for item in batch.items]})
        self.assertTrue(result.ok, result.summary)

    def test_actual_ral_creates_a_prowess_otter_and_draws_before_discarding(self):
        game = self.session(208141)
        ral = self.add(game.engine, "Ral, Crackling Wit")
        ral.counters["loyalty"] = 4
        artifact = self.add(game.engine, "Wind Plate", zone="hand")
        self.prepare(game)
        self.checkpoint(game)
        self._activate_ral(game, ral, "ab2")
        self.assertIsNone(self.resolve(game))
        otter, = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        effective = game.engine._effective_card_data(otter)
        self.assertIn("Otter", effective["type_line"])
        self.assertEqual({"U", "R"}, set(effective["colors"]))
        self.assertEqual((1, 1), tuple(game.engine._numeric_stat(otter.object_id, stat) for stat in ("power", "toughness")))
        self.cast_for(game, "A", artifact)
        self._order_ral_triggers(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(6, game.state.cards[ral.object_id].counters["loyalty"])
        self.assertEqual((2, 2), tuple(game.engine._numeric_stat(otter.object_id, stat) for stat in ("power", "toughness")))
        self.replay(game)

        game = self.session(208142)
        ral = self.add(game.engine, "Ral, Crackling Wit")
        ral.counters["loyalty"] = 4
        self.prepare(game)
        self.checkpoint(game)
        hand = game.state.players["A"].zones["hand"]
        count = len(hand)
        self._activate_ral(game, ral, "ab3")
        self.assertIsNotNone(self.resolve(game))
        self.assertEqual(count + 3, len(hand))
        discarded = list(hand[:2])
        result = game.act("pilot:A", {"action_id": "choose", "cards": [game.state.cards[card].ref for card in discarded]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(count + 1, len(game.state.players["A"].zones["hand"]))
        self.assertTrue(all(game.state.cards[card].zone == "graveyard" for card in discarded))
        self.replay(game)

    def test_actual_ral_ultimate_draws_three_and_grants_working_storm(self):
        game = self.session(208143)
        ral = self.add(game.engine, "Ral, Crackling Wit")
        ral.counters["loyalty"] = 10
        first = self.add(game.engine, "Wind Plate", zone="hand")
        spell = self.add(game.engine, "Needle Map", zone="hand")
        self.assert_closed(game, ral)
        self.prepare(game)
        self.checkpoint(game)
        self.cast_for(game, "A", first)
        self.assertIsNone(self.resolve(game))
        before = len(game.state.players["A"].zones["hand"])
        self._activate_ral(game, ral, "ab4")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before + 3, len(game.state.players["A"].zones["hand"]))
        self.assertEqual([("A", "command")], [(card.controller, card.zone) for card in game.state.cards.values()
                                               if card.object_kind == "emblem"])
        life = game.state.players["A"].life
        self.cast_for(game, "A", spell)
        self._order_ral_triggers(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life + 2, game.state.players["A"].life)
        self.replay(game)

    def _storm_game(self):
        from quorune.storm import STORM_SEMANTIC_KEY

        game = self.session(122641)
        engine = game.engine
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(engine, "Harbor Cartographer")
        source.counters["loyalty"] = 3
        foreign = self.add(engine, "Needle Map", seat="B", zone="hand")
        artifact = self.add(engine, "Wind Plate", zone="hand")
        natural = self.add(engine, "Tethered Gale", zone="hand")
        for card in (source, foreign, artifact, natural):
            self.assert_closed(game, card)
        self.prepare(game)
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")]
        result = game.act("pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        before = len(game.state.events)
        self.assertIsNone(self.resolve(game))
        codes = [event.code for event in game.state.events[before:]]
        self.assertEqual(["card.draw", "card.draw", "emblem.create"], [code for code in codes if code in {"card.draw", "emblem.create"}])
        emblem, = [card for card in game.state.cards.values() if card.object_kind == "emblem"]
        self.assertEqual(("A", "command"), (emblem.controller, emblem.zone))
        self.cast_for(game, "B", foreign)
        self.assertFalse(any(row.semantic_key == STORM_SEMANTIC_KEY for row in game.state.stack))
        self.resolve(game)
        self.cast_for(game, "A", artifact)
        self.assertFalse(any(row.semantic_key == STORM_SEMANTIC_KEY for row in game.state.stack),
                         "A noninstant artifact must not get a command Storm instance")
        self.resolve(game)
        return game, natural

    def test_command_storm_adds_one_instance_to_existing_printed_storm_and_replays(self):
        from quorune.storm import STORM_SEMANTIC_KEY

        game, natural = self._storm_game()
        start = game.state.players["A"].life
        self.cast_for(game, "A", natural)
        decision = game.state.pending_decision
        self.assertEqual(("trigger.order", ["A"]), (decision.kind, list(decision.actors)))
        batch, = [group for queue in game.state.pending_trigger_batches for group in queue.groups if group.controller == "A"]
        items = [item for item in batch.items if item.get("semantic_key") == STORM_SEMANTIC_KEY]
        self.assertEqual(2, len(items))
        self.assertTrue(all(item["context"]["copy_count"] == 2 for item in items))
        self.assertEqual([1, 2], [item["context"]["storm_instance"] for item in items])
        result = game.act("pilot:A", {"action_id": "order", "triggers": [item.ref for item in items]})
        self.assertTrue(result.ok, result.summary)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(start + 5, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_ignoring_the_storm_spell_type_mutation_is_killed(self):
        from quorune.native_rules import native

        self._storm_game()
        with patch.object(native, "qualifies_for_command_storm", return_value=True):
            with self.assertRaisesRegex(AssertionError, "A noninstant artifact must not get"):
                self._storm_game()
