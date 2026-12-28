"""Controlled chosen subtypes apply to the live battlefield and prospective entry."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import SelectedCatalogFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.compiler.cross_zone_type_addition_templates import cross_zone_type_addition_handler
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.semantic_runtime.cross_zone_type_additions import (
    CONTROLLED_CHOSEN_CREATURE_SUBTYPE_CAPABILITY as CAPABILITY,
    CONTROLLED_CHOSEN_CREATURE_SUBTYPE_HANDLER as HANDLER,
    CROSS_ZONE_CHOSEN_CREATURE_TYPE_CAPABILITY,
    CROSS_ZONE_CHOSEN_CREATURE_TYPE_HANDLER,
)
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card
from native_database_fixture import finish_bound_native_database


XENO = "Xenograft"
ARCANE = "Arcane Adaptation"
BIOLOGIST = "Rukarumel, Biologist"
FIVE_COLORS = dict.fromkeys("WUBRG", 1)
PARAGON = "Bramblewood Paragon"
PROFILE = "commander_review"
FIXTURES = ROOT / "tests" / "fixtures"


class ControlledChosenSubtypeAdditionTests(SelectedCatalogFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        selected = {
            "bound-effect-program-cards.json": {"Generic Bound Commander", "Generic Bound Plains", "Grizzly Bears"},
            "activation-result-views-cards.json": {"Ornithopter"},
            "creature-subtype-addition-cards.json": {"Boggart Shenanigans"},
            "external-entry-counter-cards.json": {PARAGON},
            "recipient-control-cards.json": {"Donate"},
            "static-land-animation-cards.json": {"Sculpting Steel"},
        }
        paths = [FIXTURES / "controlled-chosen-subtype-addition-cards.json"]
        for name, names in selected.items():
            document = json.loads((FIXTURES / name).read_bytes())
            document["cards"] = [row for row in document["cards"] if row["name"] in names]
            assert {row["name"] for row in document["cards"]} == names
            ids = {row["oracle_id"] for row in document["cards"]}
            document["rulings"] = [row for row in document.get("rulings", []) if row["oracle_id"] in ids]
            path = folder / name
            path.write_text(json.dumps(document), encoding="utf-8")
            paths.append(path)
        path = folder / "controlled-chosen-subtype.sqlite3"
        build_fixture_database(paths, path)
        finish_bound_native_database(cls, path, deck_name="Controlled Chosen Type")

    def test_original_admits_only_the_exact_battlefield_descriptor(self):
        record = self.db.lookup(XENO, fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        report, semantics = register_card(self.db, self.registry, XENO)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual("capability_closed", report["trust_basis"])
        p, = [program for program in semantics.programs_for_oracle(record.oracle_id)
               if CAPABILITY in program.capability_dependencies]
        self.assertEqual("characteristics.evaluate", p.event)
        self.assertEqual(HANDLER, p.handlers[0]["handler_id"])
        unlabelled = replace(p, coverage=[])
        self.assertTrue(bind_semantic_program_runtime(
            unlabelled, capability_registry=self.registry, profile=PROFILE,
        )["strict"])
        deps = tuple(c for c in p.capability_dependencies if c != CAPABILITY)
        changed = replace(unlabelled, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(result["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + CAPABILITY, result["blockers"])
        original = record.oracle_text.splitlines()[-1]
        for text in (original.replace("creature you control", "creature spell you control"),
                     original.replace("creature you control", "creature your opponents control"),
                     original.replace("in addition to its other types", "and loses all other creature types")):
            self.assertIsNone(cross_zone_type_addition_handler(text), text)

    def _start(self, game, mana):
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, mana=mana)

    def _actor_action(self, game, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:D", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", command)

    def _paid(self, game, source, payment, targets=()):
        self.priority(game, "A")
        row = self.action(game, "A", source)
        self._actor_action(game, {"action_id": row["id"], "pay": "manual", "payment": payment, "targets": list(targets)})

    def _designate(self, game, source, payment=None):
        self._paid(game, source, payment or {"C": 4, "U": 1})
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        choices = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        target, = [row["id"] for row in choices if row["id"].endswith(":warrior")]
        if payment is not None:
            for illegal in ("vampire knight", "artifact", "vehicle", "treasure", "jace"):
                altered = target.removesuffix("warrior") + illegal
                self.assertNotIn(altered, [row["id"] for row in choices])
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {"action_id": "choose", "replacement": altered}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
            game = self.replay(game, load=True)
        self._actor_action(game, {"action_id": "choose", "replacement": target})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("warrior", game.state.cards[source.object_id].annotations["chosen_creature_type"])
        return game

    def _types(self, game, card):
        return game.engine._effective_type_parts(game.state.cards[card.object_id])[1]

    def test_restricted_cross_zone_choice_has_three_live_clauses_and_rejects_wider_scopes(self):
        self.use_selected_catalog()
        record = self.db.lookup(BIOLOGIST, fuzzy=False)
        self.assertEqual("84391c32-5bb7-4c36-be50-bbb5f8732156", record.oracle_id)
        self.assertEqual(("{W}{U}{B}{R}{G}", "Legendary Creature — Human Wizard", "3", "3"),
                         (record.mana_cost, record.type_line, record.power, record.toughness))
        self.assertFalse(record.faces)
        self.assertEqual(2, len(list(self.db.rulings(record))))
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        entry, static, activation = ir.faces[0].nodes
        self.assertEqual(record.oracle_text.splitlines(),
                         [record.oracle_text[n.span.start:n.span.end] for n in (entry, static, activation)])
        self.assertTrue(all(n.lowerable and n.exact for n in (entry, static, activation)))
        self.assertIn("zone.entry.public_designation", entry.capability_dependencies)
        self.assertIn(CROSS_ZONE_CHOSEN_CREATURE_TYPE_CAPABILITY, static.capability_dependencies)
        self.assertEqual("activated_ability", activation.kind)
        report, semantics = register_card(self.db, self.registry, BIOLOGIST)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual("capability_closed", report["trust_basis"])
        program, = (p for p in semantics.programs_for_oracle(record.oracle_id)
                    if CROSS_ZONE_CHOSEN_CREATURE_TYPE_CAPABILITY in p.capability_dependencies)
        descriptor, = program.handlers
        self.assertEqual(CROSS_ZONE_CHOSEN_CREATURE_TYPE_HANDLER, descriptor["handler_id"])
        self.assertEqual("sliver", descriptor["subtype_or_nontoken_creature"])
        for invalid in (None, "artifact", "sliver wizard", True):
            changed = replace(program, handlers=[{**descriptor, "subtype_or_nontoken_creature": invalid}])
            self.assertFalse(bind_semantic_program_runtime(
                changed, capability_registry=self.registry, profile=PROFILE,
            )["strict"])
        for old, new in (("Slivers", "Vehicles"), ("nontoken", "token"),
                         ("you own", "you control"), ("creature spells", "spells")):
            changed = static.text.replace(old, new)
            self.assertNotEqual(static.text, changed)
            self.assertIsNone(cross_zone_type_addition_handler(changed))
        for disabled in (CROSS_ZONE_CHOSEN_CREATURE_TYPE_CAPABILITY, "zone.entry.public_designation"):
            self.assert_requires_capability(record.oracle_id, disabled)

    def test_chosen_subtype_follows_control_and_applies_before_entry_only_to_qualified_creatures(self):
        from quorune.rules.cross_zone_characteristics import prospective_cross_zone_spell_type_line

        self.use_selected_catalog()
        game = self.session(61412073)
        source = self.add(game.engine, BIOLOGIST, zone="hand")
        paragon = self.add(game.engine, PARAGON)
        recipient = self.add(game.engine, "Grizzly Bears", zone="hand", ref="entering-bear")
        private = self.add(game.engine, "Grizzly Bears", zone="hand", seat="B", ref="private-bear")
        opponent = self.add(game.engine, "Grizzly Bears", seat="B", ref="other-bear")
        away = [self.add(game.engine, "Grizzly Bears", zone=z, ref="off-board-" + z)
                for z in ("library", "graveyard")]
        soldiers = self.add(game.engine, "Raise the Alarm", zone="hand")
        donate = self.add(game.engine, "Donate", zone="hand")
        for card in (source, paragon, soldiers, donate):
            self.assert_closed(game, card)
        self._start(game, {**FIVE_COLORS, "C": 4, "W": 2, "G": 2, "U": 2})
        self.assertEqual({"bear"}, self._types(game, recipient))
        game = self._designate(game, source, FIVE_COLORS)
        self.assertEqual({"human", "wizard", "warrior"}, self._types(game, source))
        for card in (recipient, *away):
            self.assertEqual({"bear", "warrior"}, self._types(game, card))
        for card in (opponent, private):
            self.assertEqual({"bear"}, self._types(game, card))
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.assertNotIn(recipient.ref, json.dumps(game.packet("pilot:B", full=True)))
        cast_line = prospective_cross_zone_spell_type_line(game.engine, game.state.cards[private.object_id],
                                                          "A", "Creature — Bear")
        self.assertEqual({"bear", "warrior"}, game.engine._type_parts(cast_line)[1])
        self.priority(game, "A")
        current = game.state.cards[source.object_id]
        ability, = game.engine._activated_abilities(current)
        activation = f"activate:{current.ref}:{ability.ability_id}"
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertNotIn(activation, [row["id"] for row in actions])
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": activation, "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self._paid(game, recipient, {"C": 1, "G": 1})
        self.assertEqual("stack", game.state.cards[recipient.object_id].zone)
        self.assertEqual({"bear", "warrior"}, self._types(game, recipient))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[recipient.object_id].counters["+1/+1"])
        self._paid(game, soldiers, {"C": 1, "W": 1})
        self.assertIsNone(self.resolve(game))
        tokens = [card for card in game.state.cards.values() if card.is_token]
        self.assertEqual(2, len(tokens))
        for token in tokens:
            self.assertEqual({"soldier"}, self._types(game, token))
            self.assertNotIn("+1/+1", token.counters)
        self._paid(game, donate, {"C": 2, "U": 1}, ["B", game.state.cards[source.object_id].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("B", game.state.cards[source.object_id].controller)
        for card in (recipient, *away):
            self.assertEqual({"bear"}, self._types(game, card))
        for card in (private, opponent):
            self.assertEqual({"bear", "warrior"}, self._types(game, card))
        self.assertEqual(1, game.state.cards[recipient.object_id].counters["+1/+1"])
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:C", full=True)))
        self.replay(game, load=True)

    def test_tap_produces_one_sliver_and_removal_in_response_ends_only_the_added_subtype(self):
        self.use_selected_catalog()
        for removed in (False, True):
            with self.subTest(removed=removed):
                game = self.session(61412074 + removed)
                source = self.add(game.engine, BIOLOGIST, zone="hand")
                haste = self.add(game.engine, "Fervor")
                bounce = self.add(game.engine, "Unsummon", zone="hand")
                for card in (source, haste, bounce):
                    self.assert_closed(game, card)
                self._start(game, {**FIVE_COLORS, "C": 3, "U": 2})
                game = self._designate(game, source, FIVE_COLORS)
                self.priority(game, "A")
                current = game.state.cards[source.object_id]
                offers = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                action, = (row["id"] for row in offers if row["id"].startswith(f"activate:{current.ref}:"))
                command = {"action_id": action, "pay": "manual", "payment": {"C": 3}}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {**command, "payment": {"C": 2}}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self._actor_action(game, command)
                self.assertTrue(game.state.cards[source.object_id].tapped)
                self.assertEqual({"U": 1}, {k: v for k, v in game.state.players["A"].mana_pool.items() if v})
                self.assertFalse(any(card.is_token for card in game.state.cards.values()))
                if removed:
                    self._paid(game, bounce, {"U": 1}, [current.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[source.object_id].zone)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                token, = (card for card in game.state.cards.values() if card.is_token)
                self.assertEqual(("Sliver Token", "A", "A", "battlefield", False),
                                 (token.printed_name, token.owner, token.controller, token.zone, token.tapped))
                self.assertEqual({"sliver"} if removed else {"sliver", "warrior"}, self._types(game, token))
                self.assertEqual((1, 1), tuple(game.engine._numeric_stat(token.object_id, stat)
                                              for stat in ("power", "toughness")))
                self.assertFalse(game.engine._effective_card_data(token).get("colors"))
                self.replay(game, load=True)

    def _paid_entry(self, seed):
        game = self.session(seed)
        xeno = self.add(game.engine, XENO, zone="hand")
        paragon = self.add(game.engine, PARAGON)
        own = self.add(game.engine, "Grizzly Bears", ref="xeno-own-bear")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="xeno-other-bear")
        entrant = self.add(game.engine, "Grizzly Bears", zone="hand", ref="xeno-entering-bear")
        kindred = self.add(game.engine, "Boggart Shenanigans")
        gift = self.add(game.engine, "Donate", zone="hand")
        for card in (xeno, paragon, entrant, gift):
            self.assert_closed(game, card)
        self._start(game, {"C": 7, "U": 2, "G": 1})
        self._designate(game, xeno)
        self.assertEqual({"bear", "warrior"}, self._types(game, own))
        self.assertEqual({"bear"}, self._types(game, foreign))
        self.assertEqual({"goblin"}, self._types(game, kindred))
        self.assertEqual({"bear"}, self._types(game, entrant))
        self._paid(game, entrant, {"C": 1, "G": 1})
        self.assertEqual("stack", game.state.cards[entrant.object_id].zone)
        self.assertEqual({"bear"}, self._types(game, entrant))
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"bear", "warrior"}, self._types(game, entrant))
        return game, xeno, own, foreign, entrant, gift

    def test_paid_xenograft_changes_actual_entry_and_tracks_its_new_controller(self):
        game, xeno, own, foreign, entrant, gift = self._paid_entry(61412070)
        self.assertEqual(1, game.state.cards[entrant.object_id].counters["+1/+1"])
        self._paid(game, gift, {"C": 2, "U": 1}, ["B", xeno.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("A", "B"), (game.state.cards[xeno.object_id].owner, game.state.cards[xeno.object_id].controller))
        self.assertEqual({"bear"}, self._types(game, own))
        self.assertEqual({"bear"}, self._types(game, entrant))
        self.assertEqual({"bear", "warrior"}, self._types(game, foreign))
        self.assertEqual(1, game.state.cards[entrant.object_id].counters["+1/+1"])
        self.replay(game, load=True)

    def test_actual_artifact_copy_sees_the_controlled_entry_subtype_before_counters(self):
        game = self.session(61412071)
        xeno = self.add(game.engine, XENO, zone="hand")
        paragon = self.add(game.engine, PARAGON)
        steel = self.add(game.engine, "Sculpting Steel", zone="hand")
        thopter = self.add(game.engine, "Ornithopter", seat="B")
        for card in (xeno, paragon, steel, thopter):
            self.assert_closed(game, card)
        self._start(game, {"C": 7, "U": 1})
        self._designate(game, xeno)
        self._paid(game, steel, {"C": 3})
        pending = self.resolve(game)
        self.assertEqual("replacement.order", pending.kind)
        choices = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        selected, = [row["id"] for row in choices if thopter.ref in row["id"] and not row["decline"]]
        game = self.replay(game, load=True)
        self._actor_action(game, {"action_id": "choose", "replacement": selected})
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"thopter", "warrior"}, self._types(game, steel))
        self.assertEqual({"thopter"}, self._types(game, thopter))
        self.assertEqual(1, game.state.cards[steel.object_id].counters["+1/+1"])
        self.replay(game, load=True)

    def test_actual_prospective_omission_loses_the_counter_and_retains_the_live_subtype(self):
        with patch("quorune.rules.cross_zone_characteristics.battlefield_entry_type_addition_effects", return_value=()):
            game, _xeno, _own, _foreign, entrant, _gift = self._paid_entry(61412072)
        self.assertNotIn("+1/+1", game.state.cards[entrant.object_id].counters)
        self.assertEqual({"bear", "warrior"}, self._types(game, entrant))

    def test_genuine_controlled_subtype_withdrawal_keeps_the_distinct_cross_zone_original(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document

        raw = deepcopy(read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json"))
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        next(r for r in raw["capabilities"] if r["id"] == CAPABILITY).update(
            status="blocked", blockers=["Scoped controlled battlefield subtype withdrawal"],
        )
        registry = build_verified_capability_registry(raw, declaration_source=declarations)
        closure = registry.closure((CAPABILITY,), profile=PROFILE)
        self.assertIn("status:" + CAPABILITY + ":blocked", closure.blockers)
        self.assertFalse(any("unverified" in blocker for blocker in closure.blockers))
        rejected, _ = register_card(self.db, registry, XENO)
        self.assertFalse(rejected["strict_capability_ready"])
        for name in (ARCANE, PARAGON):
            retained, _ = register_card(self.db, registry, name)
            self.assertTrue(retained["strict_capability_ready"], (name, retained["blockers"]))


if __name__ == "__main__":
    unittest.main()
