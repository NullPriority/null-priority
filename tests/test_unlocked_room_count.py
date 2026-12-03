from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.shared_type_doors import ROOM_UNLOCKED_COUNT_CAPABILITY
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card
import test_nonmodal_face_mana_value as room_cases


class UnlockedRoomCountTests(InheritedNativeFixture, unittest.TestCase):
    cast_room_half = room_cases.NonmodalFaceManaValueRuntimeTests.cast_room_half
    room_unlock_offer = room_cases.NonmodalFaceManaValueRuntimeTests.room_unlock_offer
    resolve_room_abilities = room_cases.NonmodalFaceManaValueRuntimeTests.resolve_room_abilities
    observer_name = "Gallery Sentinel"
    private_name = "Generic Bound Growth"
    base_power = 2
    boosted_power = 4

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "unlocked-room-count.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database(
            [fixtures / name for name in (
                "bound-effect-program-cards.json",
                "nonmodal-face-mana-value-cards.json",
                "expanded-basic-type-setting-cards.json",
                "attached-occurrence-cards.json",
                "recipient-control-cards.json",
                "unlocked-room-count-cards.json",
            )], path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Public door count", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def power(self, game, observer):
        return game.engine._numeric_stat(observer.object_id, "power")

    def cast_at(self, game, spell, targets):
        self.priority(game, "A")
        offer = self.action(game, "A", game.state.cards[spell.object_id])
        result = game.act("pilot:A", {"action_id": offer["id"], "targets": targets, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))

    def test_live_two_doors_type_loss_control_and_replay(self):
        game = self.session(70952101)
        observer = self.add(game.engine, self.observer_name)
        room = self.add(game.engine, "Bottomless Pool // Locker Room", zone="hand")
        disguise = self.add(game.engine, "Song of the Dryads", zone="hand")
        rescue = self.add(game.engine, "Naturalize", zone="hand")
        donate = self.add(game.engine, "Donate", zone="hand")
        secret = self.add(game.engine, self.private_name, seat="C", zone="hand", ref="private-room-count-unused")
        for card in (observer, room, disguise, rescue, donate):
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 12, "U": 3, "G": 2})
        self.checkpoint(game)
        self.assertEqual(self.base_power, self.power(game, observer))
        self.cast_room_half(game, room, "Locker Room", reserve={"U": 2, "G": 2})
        current = game.state.cards[room.object_id]
        self.assertEqual(("Locker Room",), current.shared_type_doors.unlocked)
        self.assertEqual(self.base_power, self.power(game, observer))

        unlock = self.room_unlock_offer(game, current, "Bottomless Pool")
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": unlock["id"], "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {"action_id": unlock["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve_room_abilities(game, "pilot:A")
        self.assertEqual(("Bottomless Pool", "Locker Room"),
                         game.state.cards[room.object_id].shared_type_doors.unlocked)
        self.assertEqual(self.boosted_power, self.power(game, observer), "two doors qualify on one Room")
        game = self.replay(game, load=True)
        self.assertEqual(self.boosted_power, self.power(game, observer))

        self.cast_at(game, disguise, [room.ref])
        current = game.state.cards[room.object_id]
        effective = game.engine._effective_card_data(current)
        self.assertNotIn("room", game.engine._type_parts(effective["type_line"])[1])
        self.assertEqual(2, len(current.shared_type_doors.unlocked))
        self.assertEqual(self.base_power, self.power(game, observer))
        self.cast_at(game, rescue, [disguise.ref])
        self.assertEqual(self.boosted_power, self.power(game, observer))
        self.cast_at(game, donate, ["B", room.ref])
        self.assertEqual("B", game.state.cards[room.object_id].controller)
        self.assertEqual(self.base_power, self.power(game, observer))
        self.assertNotIn(secret.ref, json.dumps(game.packet("pilot:D", full=True)))
        self.replay(game, load=True)

    def test_room_count_requires_its_typed_runtime_capability(self):
        report, semantics = register_card(self.db, self.registry, self.observer_name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        card = self.db.lookup(self.observer_name, fuzzy=False)
        program, = (p for p in semantics.programs_for_oracle(card.oracle_id)
                    if ROOM_UNLOCKED_COUNT_CAPABILITY in p.capability_dependencies)
        dependencies = tuple(cap for cap in program.capability_dependencies
                             if cap != ROOM_UNLOCKED_COUNT_CAPABILITY)
        closure = self.registry.closure(dependencies, profile="commander_review").to_dict()
        checked = bind_semantic_program_runtime(
            replace(program, coverage=[], capability_dependencies=dependencies, capability_closure=closure),
            capability_registry=self.registry, profile="commander_review",
        )
        self.assertFalse(checked["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + ROOM_UNLOCKED_COUNT_CAPABILITY,
                      checked["blockers"])

    def test_counting_one_per_room_loses_the_live_bonus(self):
        from quorune import card_program_faces

        original = card_program_faces.controlled_unlocked_room_door_count

        def cap_at_one(state, controller, public_object):
            count = original(state, controller, public_object)
            return min(count, 1) if count is not None else None

        witness = type(self)("test_live_two_doors_type_loss_control_and_replay")
        result = unittest.TestResult()
        with patch.object(card_program_faces, "controlled_unlocked_room_door_count", side_effect=cap_at_one):
            witness.run(result)
        self.assertFalse(result.errors)
        self.assertEqual(1, len(result.failures))
        self.assertIn("two doors qualify on one Room", result.failures[0][1])



class SyntheticRoomCountBaseStatsTests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = False
    cast_room_half = room_cases.NonmodalFaceManaValueRuntimeTests.cast_room_half
    room_unlock_offer = room_cases.NonmodalFaceManaValueRuntimeTests.room_unlock_offer
    resolve_room_abilities = room_cases.NonmodalFaceManaValueRuntimeTests.resolve_room_abilities
    sibling_door = "Moonlight Map Table"
    count_door = "Clockwork Observatory"
    room_name = sibling_door + " // " + count_door
    capability = "continuous.characteristics.controlled_count_base_stats"
    handler_id = "continuous.characteristics.controlled-count-base-stats.v1"
    profile = "commander_review"

    @classmethod
    def setUpClass(cls):
        from quorune.rules.capabilities import CapabilityRegistry

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        cards = []
        definitions = (
            ("Moonlight Expedition Head", "Legendary Creature — Advisor", "{1}", 1, "", "2", "3"),
            ("Moonlight Grounds", "Basic Land — Plains", "", 0, "", None, None),
            ("Moonlight Wayfinder", "Creature — Scout", "{1}", 1, "", "5", "4"),
            ("Moonlight Mechanism", "Artifact Creature — Construct", "{1}", 1, "", "2", "3"),
            ("Moonlight Animation", "Instant", "{1}", 1,
             "Target land you control becomes a 2/4 Construct creature until end of turn. It's still a land.", None, None),
            ("Moonlight Recall", "Instant", "{1}", 1, "", None, None),
        )
        for index, (name, kind, cost, value, rules, power, toughness) in enumerate(definitions):
            cards.append({
                "oracle_id": f"cdd98762-73ba-4882-b0fe-fa6d7c16200{index}",
                "name": name, "type_line": kind, "mana_cost": cost, "cmc": value,
                "oracle_text": rules, "layout": "normal", "colors": [], "color_identity": ["W"],
                "legalities": {"commander": "legal"},
                **({"power": power, "toughness": toughness} if power is not None else {}),
            })
        cards.append({
            "oracle_id": "cdd98762-73ba-4882-b0fe-fa6d7c162006",
            "name": cls.room_name, "layout": "split", "cmc": 2, "mana_cost": "{W} // {W}",
            "type_line": "Enchantment — Room // Enchantment — Room", "colors": ["W"],
            "color_identity": ["W"], "legalities": {"commander": "legal"},
            "card_faces": [{
                "name": name, "type_line": "Enchantment — Room", "mana_cost": "{W}",
                "colors": ["W"], "oracle_text": rules,
            } for name, rules in (
                (cls.sibling_door, "Scout creatures you control get +2/+1."),
                (cls.count_door,
                 "Scout creatures you control have base power and toughness each equal to the number of Construct creatures you control."),
            )],
        })
        fixture = folder / "moonlight-room.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
        path = folder / "moonlight-room.sqlite3"
        build_fixture_database(fixture, path)
        cls.db = CardDatabase(path)
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_text(encoding="utf-8"))
        if not any(row["id"] == cls.capability for row in raw["capabilities"]):
            donor = next(row for row in raw["capabilities"]
                         if row["id"] == "continuous.characteristics.fixed_public_setting")
            raw["capabilities"].append({**donor, "id": cls.capability})
        cls.registry = CapabilityRegistry(raw)
        cls.registry.mark_evidence_verified("0" * 64)
        from quorune.semantic_runtime import continuous_registry

        components = continuous_registry.default_continuous_effect_component_registry
        cls.addClassCleanup(components.cache_clear)
        scoped_authority = patch.object(continuous_registry, "load_default_capability_registry", return_value=cls.registry)
        scoped_authority.start()
        cls.addClassCleanup(scoped_authority.stop)
        components.cache_clear()
        cls.deck = DeckDefinition(
            "Synthetic moonlight studies",
            [DeckEntry("Moonlight Expedition Head", 1, "commander"), DeckEntry("Moonlight Grounds", 30)],
            ["Moonlight Expedition Head"],
        )

    def _install_room_and_animation(self, game):
        for name in (self.room_name, "Moonlight Animation"):
            report, semantics = register_card(self.db, self.registry, name)
            self.assertTrue(report["strict_capability_ready"], report["blockers"])
            card = self.db.lookup(name, fuzzy=False)
            abilities = semantics.programs_for_oracle(card.oracle_id)
            for ability in abilities:
                game.engine.semantics.put(ability)
                self.assertTrue(game.engine.semantic_program_is_current_trusted(ability))
            if name == self.room_name:
                room_abilities = abilities
        return room_abilities

    def _stats(self, game, card):
        current = game.state.cards[card.object_id]
        self.assertEqual("battlefield", current.zone)
        return tuple(game.engine._numeric_stat(current.object_id, stat) for stat in ("power", "toughness"))

    def _unlock_count_door(self, game, room):
        self.priority(game, "A")
        current = game.state.cards[room.object_id]
        offer = self.room_unlock_offer(game, current, self.count_door)
        accepted = game.act("pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual((self.sibling_door, self.count_door),
                         game.state.cards[room.object_id].shared_type_doors.unlocked)

    def _cast_sibling(self, game, room):
        self.priority(game, "A")
        current = game.state.cards[room.object_id]
        self.cast_room_half(game, current, self.sibling_door)
        self.assertEqual((self.sibling_door,), game.state.cards[room.object_id].shared_type_doors.unlocked)

    def test_locked_count_half_preserves_sibling_and_sets_zero_before_later_layers(self):
        from quorune.semantics import SemanticProgram

        game = self.session(20752601)
        room = self.add(game.engine, self.room_name, zone="hand")
        scout = self.add(game.engine, "Moonlight Wayfinder")
        rival = self.add(game.engine, "Moonlight Wayfinder", seat="B", ref="moonlight-rival-scout")
        own_construct = self.add(game.engine, "Moonlight Mechanism", zone="hand")
        foreign_construct = self.add(game.engine, "Moonlight Mechanism", seat="B", ref="moonlight-rival-construct")
        land = self.add(game.engine, "Moonlight Grounds")
        animation = self.add(game.engine, "Moonlight Animation", zone="hand")
        recall = self.add(game.engine, "Moonlight Recall", zone="hand")
        scout.counters["+1/+1"] = 1
        programs = self._install_room_and_animation(game)
        setting, = [p for p in programs if self.capability in p.capability_dependencies]
        self.assertEqual(self.handler_id, setting.handlers[0]["handler_id"])
        self.assertTrue(any(self.capability not in p.capability_dependencies for p in programs))
        game.engine.semantics.put(SemanticProgram(
            key=f"{recall.oracle_id}:spell:front", label="Synthetic moonlight recall",
            oracle_id=recall.oracle_id, ability_id="spell:front",
            target_schema={"zones": ["battlefield"], "categories": ["permanent"],
                           "types_any": ["enchantment"], "count": 1},
            effects=[{"op": "bounce", "card": "$target.0"}],
        ))
        self.prepare(game, mana={"W": 5, "C": 5})
        self.checkpoint(game)
        self.assertEqual((6, 5), self._stats(game, scout))
        self._cast_sibling(game, room)
        self.assertEqual((8, 6), self._stats(game, scout))
        self._unlock_count_door(game, room)
        self.assertEqual((3, 2), self._stats(game, scout), "zero replaces both printed base stats before the additions")
        self.assertEqual((5, 4), self._stats(game, rival))
        self.assertEqual((2, 3), self._stats(game, foreign_construct))
        game = self.replay(game, load=True)

        self.cast(game, "A", animation, [land.ref])
        self.resolve_top(game)
        changed_land = game.state.cards[land.object_id]
        card_types, subtypes, _ = game.engine._effective_type_parts(changed_land)
        self.assertEqual({"creature", "land"}, set(card_types))
        self.assertIn("construct", subtypes)
        self.assertEqual((4, 3), self._stats(game, scout))
        self.cast(game, "A", own_construct)
        self.resolve_top(game)
        self.assertEqual((5, 4), self._stats(game, scout))
        self.assertEqual((2, 3), self._stats(game, own_construct))

        old_incarnation = game.state.cards[room.object_id].logical_object_id
        self.cast(game, "A", recall, [room.ref])
        self.resolve_top(game)
        self.assertEqual((6, 5), self._stats(game, scout))
        self._cast_sibling(game, room)
        self.assertNotEqual(old_incarnation, game.state.cards[room.object_id].logical_object_id)
        self.assertEqual((8, 6), self._stats(game, scout))
        self._unlock_count_door(game, room)
        self.assertEqual((5, 4), self._stats(game, scout))
        self.replay(game, load=True)

    def test_hidden_constructs_do_not_count_or_reveal_their_identities(self):
        game = self.session(20752602)
        room = self.add(game.engine, self.room_name, zone="hand")
        scout = self.add(game.engine, "Moonlight Wayfinder")
        hidden_library = self.add(game.engine, "Moonlight Mechanism", zone="library",
                                  ref="moonlight-private-library")
        hidden_library.known_to.clear()
        hidden_library.revealed_to.clear()
        foreign_hand = self.add(game.engine, "Moonlight Mechanism", seat="B", zone="hand",
                                ref="moonlight-private-hand")
        scout.counters["+1/+1"] = 1
        self._install_room_and_animation(game)
        self.prepare(game, mana={"W": 2})
        self._cast_sibling(game, room)
        self._unlock_count_door(game, room)

        self.assertEqual((3, 2), self._stats(game, scout))
        self.assertEqual("library", game.state.cards[hidden_library.object_id].zone)
        self.assertEqual("hand", game.state.cards[foreign_hand.object_id].zone)
        for viewer in "ABCD":
            with self.subTest(viewer=viewer):
                view = game.packet("pilot:" + viewer, full=True)
                public_scout, = (row for row in view["state"]["players"]["A"]["bf"] if row["id"] == scout.ref)
                self.assertEqual((3, 2), (public_scout["p"], public_scout["q"]))
                encoded = json.dumps(view)
                self.assertTrue(hidden_library.ref not in encoded, "unseen library card appears in packet")
                if viewer == "B":
                    self.assertTrue(foreign_hand.ref in encoded, "owner cannot see the card in their own hand")
                else:
                    self.assertTrue(foreign_hand.ref not in encoded, "another seat's hand card appears in packet")
                    self.assertTrue("Moonlight Mechanism" not in encoded, "a hidden card name appears in packet")

    def test_zero_base_setting_mutation_is_detected(self):
        from quorune.characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
        from quorune.continuous_effect_model import ContinuousEffect, ContinuousOperation, Layer
        from quorune.continuous_effects import CharacteristicState, evaluate_continuous_effects
        from quorune.object_predicate import ObjectQuerySpec
        from quorune.semantic_runtime.continuous_components import ContinuousEffectSourceContext
        from quorune.semantic_runtime.controlled_count_base_stats import ControlledCountBaseStatsHandler

        predicate = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), subtypes_all=("scout",))
        counted = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), subtypes_all=("construct",))
        descriptor = {
            "handler_id": self.handler_id, "schema_version": 1, "event": "characteristics.evaluate",
            "predicate": predicate.to_dict(),
            "quantity": CharacteristicQuantitySpec(CharacteristicQuantityScope.CONTROLLER_ZONE, query=counted).to_dict(),
        }
        source = ContinuousEffectSourceContext(
            source_object_id="setting", source_ref="SETTING", source_controller="A", source_timestamp=2,
            component_id="counted-base", source_logical_object_id="setting:1", resolved_quantity=0,
        )
        additive = ContinuousEffect(
            effect_id="bonus:7c", source_id="bonus", layer=Layer.POWER_TOUGHNESS, sublayer="7c",
            timestamp=1, operations=(ContinuousOperation("modify_power_toughness", (2, 1)),),
        )

        def evaluate(settings):
            receiver = CharacteristicState(
                name="Synthetic wayfinder", controller="A", card_types={"Creature"}, subtypes={"Scout"},
                power=5, toughness=4,
            )
            result = evaluate_continuous_effects(
                receiver, (*settings, additive), context={"zone": "battlefield", "controller": "A"},
            ).characteristics
            return result["power"], result["toughness"]

        registered = ControlledCountBaseStatsHandler().lower(descriptor, source)
        self.assertEqual((2, 1), evaluate(registered))
        self.assertEqual((7, 5), evaluate(()), "dropping the zero setting leaves printed base stats")
        self.assertEqual((0, 0), evaluate(tuple(replace(effect, sublayer="7c") for effect in registered)),
                         "placing the setting in 7c lets its later timestamp overwrite the bonus")



class DefaultRoomCountMaterializationTests(unittest.TestCase):
    def test_missing_count_authority_keeps_default_session_and_sibling(self):
        from contextlib import ExitStack
        from dataclasses import replace

        from quorune.compiler.program_generation import _generated_programs_from_ir
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules import capabilities as capability_owner
        from quorune.rules import evidence as evidence_owner
        from quorune.rules.evidence_storage import evidence_document_text, read_evidence_document
        from quorune.semantic_runtime.context import SemanticNodeError
        from quorune.semantic_runtime.continuous_registry import default_continuous_effect_component_registry
        from quorune.semantic_runtime.controlled_count_base_stats import CAPABILITY, HANDLER
        from quorune.session import CommanderSession
        from quorune.model import GameConfig

        profile = "commander_review"
        captain = "Fixture Fern Captain"
        land = "Fixture Fern Grounds"
        sibling = "Fixture Fern Court"
        counted = "Fixture Brass Aviary"
        room = sibling + " // " + counted
        room_id = "639ba6ba-93df-4489-a930-69904c617203"

        def row(oracle_id, name, type_line, cost, **fields):
            return {
                "oracle_id": oracle_id, "name": name, "type_line": type_line, "mana_cost": cost,
                "cmc": int(bool(cost)), "layout": "normal", "oracle_text": "", "colors": [],
                "color_identity": ["W"], "legalities": {"commander": "legal"}, **fields,
            }

        cards = [
            row("639ba6ba-93df-4489-a930-69904c617201", captain, "Legendary Creature — Scout",
                "{1}", power="1", toughness="3"),
            row("639ba6ba-93df-4489-a930-69904c617202", land, "Basic Land — Plains", ""),
            row(room_id, room, "Enchantment — Room // Enchantment — Room", "{W} // {W}",
                layout="split", cmc=2, card_faces=[
                    {"name": name, "type_line": "Enchantment — Room", "mana_cost": "{W}",
                     "colors": ["W"], "oracle_text": oracle}
                    for name, oracle in (
                        (sibling, "Scout creatures you control get +3/+1."),
                        (counted, "Scout creatures you control have base power and toughness each equal to the number of Bird creatures you control."),
                    )
                ]),
        ]
        with TemporaryDirectory() as directory, ExitStack() as stack:
            folder = Path(directory)
            canonical = load_default_capability_registry()
            if canonical.capability(CAPABILITY) is not None:
                # Preserve the withdrawal test after the default registry gains this authority.
                raw = json.loads(capability_owner.DEFAULT_CAPABILITY_REGISTRY.read_text(encoding="utf-8"))
                raw["capabilities"] = [item for item in raw["capabilities"] if item["id"] != CAPABILITY]
                registry_path = folder / "withdrawn-registry.json"
                registry_path.write_text(json.dumps(raw), encoding="utf-8")
                withdrawn = capability_owner.CapabilityRegistry(raw)
                index = read_evidence_document(evidence_owner.DEFAULT_CAPABILITY_EVIDENCE)
                index["declarations"] = [item for item in index["declarations"] if item["capability_id"] != CAPABILITY]
                index["registry_fingerprint"] = withdrawn.fingerprint
                index["fingerprint"] = evidence_owner.capability_evidence_fingerprint(index)
                evidence_path = folder / "withdrawn-evidence.json"
                evidence_path.write_text(evidence_document_text(index), encoding="utf-8")
                stack.enter_context(patch.object(capability_owner, "DEFAULT_CAPABILITY_REGISTRY", registry_path))
                stack.enter_context(patch.object(evidence_owner, "DEFAULT_CAPABILITY_EVIDENCE", evidence_path))
                default_continuous_effect_component_registry.cache_clear()
                stack.callback(default_continuous_effect_component_registry.cache_clear)

            registry = load_default_capability_registry()
            self.assertIsNone(registry.capability(CAPABILITY))
            self.assertIsNone(default_continuous_effect_component_registry().describe(HANDLER))
            fixture = folder / "synthetic-court.json"
            fixture.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
            db_path = folder / "synthetic-court.sqlite3"
            build_fixture_database(fixture, db_path)
            db = CardDatabase(db_path)
            stack.callback(db.close)

            record = db.by_oracle_id(room_id)
            ir = compile_oracle_card(record, capability_registry=registry, capability_profile=profile)
            supported, withheld = ir.faces
            residual, = [item for item in withheld.residuals if item.material]
            self.assertEqual("dependency_contract", residual.kind)
            self.assertEqual(("capability:missing:" + CAPABILITY,), residual.blockers)

            decks = {
                seat: DeckDefinition("Synthetic fern deck",
                                     [DeckEntry(captain, 1, "commander"), DeckEntry(land, 29), DeckEntry(room, 1)],
                                     [captain])
                for seat in "AB"
            }
            prepared = CommanderSession.prepare_rules(db, decks, review_profile=profile)
            game = CommanderSession.create(
                db, decks, first_player="A", seed=20754001, config=GameConfig(review_profile=profile),
            )
            for semantics in (prepared._semantics, game.engine.semantics):
                programs = semantics.programs_for_oracle(room_id)
                self.assertTrue(any(p.handlers and p.provenance.get("face_id") == supported.face_id
                                    for p in programs), [p.key for p in programs])
                self.assertFalse(any(h.get("handler_id") == HANDLER for p in programs for h in p.handlers))
            self.assertEqual(registry.fingerprint, load_default_capability_registry().fingerprint)
            self.assertIsNone(default_continuous_effect_component_registry().describe(HANDLER))

            def materialize(face):
                return _generated_programs_from_ir(
                    db, record, replace(ir, faces=(face,)), trust_level="provisional",
                    capability_registry=registry, capability_profile=profile,
                    has_rules_derived_trust_carrier=False,
                )

            node, = withheld.nodes
            unrelated = {**node.handlers[0], "handler_id": "continuous.characteristics.synthetic-absent.v1"}
            with self.assertRaisesRegex(SemanticNodeError, "Unknown runtime handler ID"):
                materialize(replace(withheld, nodes=(replace(node, handlers=(unrelated,)),)))

            node, = supported.nodes
            malformed = {**node.handlers[0], "schema_version": -1}
            with self.assertRaises((ValueError, SemanticNodeError)):
                materialize(replace(supported, nodes=(replace(node, handlers=(malformed,)),)))


if __name__ == "__main__":
    unittest.main()
