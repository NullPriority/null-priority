"""Thunderstaff's live untapped prevention uses the normal per-event damage owner."""

import scenario_protocol_fixture as scenario
from copy import deepcopy
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.replacement.immutable import thaw_value
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.damage_replacements import (
    FixedDamagePreventionHandler,
    FixedUntappedDamagePreventionHandler,
)
from test_controller_creature_keyword_absence import register_card
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


NAME = "Thunderstaff"
HANDLER = "prevention.damage.fixed.untapped.v3"
CAPABILITY = "damage.prevention.static_fixed"
PROFILE = "commander_review"


class UntappedSourceFixedCombatPreventionTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="untapped-static-prevention.sqlite3",
        sources=("untapped-source-fixed-combat-prevention-cards.json",),
        deck_name="Untapped source prevention",
    )

    def program(self):
        record = self.db.lookup(NAME, fuzzy=False)
        binding, semantics = register_card(self.db, self.registry, NAME)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        programs = semantics.programs_for_oracle(record.oracle_id)
        program, = [entry for entry in programs if entry.event == "damage"]
        self.assertEqual(1, sum(entry.event == "activate" for entry in programs))
        return record, program

    def test_complete_original_retains_its_paid_sibling_and_versioned_live_condition(self):
        record, program = self.program()
        self.assertIn(CAPABILITY, program.capability_dependencies)
        self.assertIn(CURRENT_ABILITY_FRAGMENT_COVERAGE, program.coverage)
        handler, = program.handlers
        self.assertEqual(HANDLER, handler["handler_id"])
        self.assertEqual(3, handler["schema_version"])
        self.assertEqual({"amount": 1}, handler["modification"])
        self.assertEqual({
            "source_controller_relation": "any", "target_controller_relation": "source_controller",
            "target_kinds": ["player"], "source_types_all": ["creature"], "target_types_all": [],
            "combat": True,
        }, thaw_value(handler["condition"]))
        for bad in (
            record.oracle_text.replace("this artifact is untapped", "this artifact is tapped"),
            record.oracle_text.replace("a creature would deal", "a source would deal"),
            record.oracle_text.replace("combat damage to you", "damage to you"),
            record.oracle_text.replace("combat damage to you", "combat damage to an opponent"),
        ):
            ir = compile_oracle_card(replace(record, oracle_text=bad), capability_registry=self.registry)
            self.assertNotEqual("exact", ir.status, bad)
            self.assertTrue(any(node.event == "activate" for face in ir.faces for node in face.nodes))

    def test_raw_untapped_prevention_rejects_envelope_scope_and_missing_owner(self):
        _, program = self.program()
        for field, value in (("combat", False), ("source_types_all", []), ("target_kinds", ["permanent"])):
            raw = deepcopy(program.handlers[0])
            raw["condition"][field] = value
            with self.assertRaisesRegex(SemanticNodeError, "requires creature combat damage"):
                replace(program, handlers=(raw,))
        raw = deepcopy(program.handlers[0])
        raw["schema_version"] = 2
        with self.assertRaises(SemanticNodeError):
            replace(program, handlers=(raw,))
        capabilities = [value for value in program.capability_dependencies if value != CAPABILITY]
        closure = self.registry.closure(capabilities, profile=PROFILE).to_dict() if capabilities else None
        missing = replace(program, capability_dependencies=capabilities, capability_closure=closure)
        binding = bind_semantic_program_runtime(missing, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(binding["strict"], binding)
        self.assertIn("capability:undeclared_runtime_dependency:" + CAPABILITY, binding["blockers"])

    def scene(self, seed):
        game = self.session(seed)
        engine = game.engine
        staff = self.add(engine, NAME)
        key = self.add(engine, "Voltaic Key")
        ace = self.add(engine, "Fencing Ace", seat="B")
        bears = [self.add(engine, "Grizzly Bears", seat="B", ref=f"thunderstaff-attacker-{i}") for i in range(3)]
        for attacker in (ace, *bears):
            attacker.acquired_control_turn_count = -1
        for seat in ("A", "C"):
            self.add(engine, "Grizzly Bears", seat=seat, ref=f"thunderstaff-blocker-{seat}")
        bolt = self.add(engine, "Lightning Bolt", seat="B", zone="hand")
        self.add(engine, "Mountain", seat="B")
        for index in range(3):
            self.add(engine, "Plains", ref=f"thunderstaff-payment-{index}")
        private = self.add(engine, "Counterspell", seat="D", zone="hand", ref="thunderstaff-hidden")
        for card in (staff, key, ace, bolt):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, actor="B", active="B")
        return game, staff, key, (ace, *bears), bolt, private

    def combat(self, game, attackers):
        self.until(game, lambda current: current.state.pending_decision.kind == "combat.attackers")
        command = {"action_id": "attack", "attackers": {
            card.ref: defender for card, defender in zip(attackers, ("A", "A", "A", "C"))
        }}
        result = scenario.accepted_action(self, game.act, "pilot:B", command)
        defenders = []
        for _ in range(2):
            self.until(game, lambda current: current.state.pending_decision.kind == "combat.blockers")
            principal, = game.pending_principals()
            defenders.append(principal)
            result = scenario.accepted_action(self, game.act, principal, {"action_id": "block", "blocks": {}})
        self.assertCountEqual(("pilot:A", "pilot:C"), defenders)

    def activate(self, game, source, targets=()):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")]
        command = {"action_id": offer["id"], "targets": list(targets), "pay": "auto"}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        accepted = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.resolve_top(game)

    def damage_boundary(self, game, step_index):
        self.until(game, lambda current: current.state.step == "combat_damage"
                   and current.state.combat.damage_step_index == step_index
                   and current.state.pending_decision.kind == "priority")

    def test_actual_untapped_source_prevents_each_creature_event_in_both_strike_steps(self):
        game, staff, _key, attackers, bolt, private = self.scene(61510621)
        self.cast_for(game, "B", bolt, ["A"])
        self.resolve_top(game)
        self.assertEqual(37, game.state.players["A"].life)
        self.combat(game, attackers)
        self.damage_boundary(game, 0)
        self.assertEqual(37, game.state.players["A"].life)
        game = self.replay(game, load=True)
        self.damage_boundary(game, 1)
        self.assertFalse(game.state.cards[staff.object_id].tapped)
        self.assertEqual(35, game.state.players["A"].life)
        self.assertEqual(38, game.state.players["C"].life)
        for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(private.ref, json.dumps(game.packet(principal, full=True)))
        self.assertIn(private.ref, json.dumps(game.packet("pilot:D", full=True)))
        self.replay(game, load=True)

    def test_actual_tap_cost_and_untap_change_only_future_damage_batches(self):
        game, staff, key, attackers, _bolt, _private = self.scene(61510622)
        self.combat(game, attackers)
        self.activate(game, staff)
        for body, power in zip(attackers, (2, 3, 3, 3)):
            self.assertEqual(power, game.engine._numeric_stat(body.object_id, "power"))
        self.damage_boundary(game, 0)
        self.assertEqual(38, game.state.players["A"].life, "Tap cost disables first-strike prevention")
        game = self.replay(game, load=True)
        self.activate(game, key, [staff.ref])
        self.assertFalse(game.state.cards[staff.object_id].tapped)
        self.damage_boundary(game, 1)
        self.assertEqual(33, game.state.players["A"].life)
        self.assertEqual(37, game.state.players["C"].life)
        self.replay(game, load=True)

    def test_actual_tapped_combat_witness_kills_ignoring_current_source_state(self):
        def ignore_tapped(owner, descriptor, context):
            return (FixedDamagePreventionHandler.replacement_effect(owner, descriptor, context),)

        with patch.object(FixedUntappedDamagePreventionHandler, "lower", ignore_tapped):
            with self.assertRaisesRegex(AssertionError, "Tap cost disables first-strike prevention"):
                self.test_actual_tap_cost_and_untap_change_only_future_damage_batches()


class FixedRecipientPreventionTests(InheritedNativeFixture, unittest.TestCase):
    """CR 615.6, 615.12 and 616.1f. Recheck the current amount for each recipient event."""

    cards = [
        {"oracle_id": "d669ed30-efe9-4455-813a-c747b123333f", "name": "Shield of the Realm",
         "mana_cost": "{2}", "cmc": 2.0, "type_line": "Artifact — Equipment",
         "oracle_text": "If a source would deal damage to equipped creature, prevent 2 of that damage.\nEquip {1}",
         "power": None, "toughness": None, "loyalty": None, "defense": None,
         "colors": [], "color_identity": [], "keywords": ["Equip"], "produced_mana": [],
         "layout": "normal", "released_at": "2018-04-27", "faces": [],
         "legalities": {
             "alchemy": "not_legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
             "duel": "legal", "future": "not_legal", "gladiator": "legal", "historic": "legal",
             "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
             "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal", "pioneer": "legal",
             "predh": "not_legal", "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
             "timeless": "legal", "tlr": "legal", "vintage": "legal",
         }},
        {"oracle_id": "7a2336ff-c8ed-4daa-b182-403c21bc8133", "name": "Callous Giant",
         "mana_cost": "{4}{R}{R}", "cmc": 6.0, "type_line": "Creature — Giant",
         "oracle_text": "If a source would deal 3 or less damage to this creature, prevent that damage.",
         "power": "4", "toughness": "4", "loyalty": None, "defense": None,
         "colors": ["R"], "color_identity": ["R"], "keywords": [], "produced_mana": [],
         "layout": "normal", "released_at": "2000-10-02", "faces": [],
         "legalities": {
             "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal", "competitivebrawl": "not_legal",
             "duel": "legal", "future": "not_legal", "gladiator": "not_legal", "historic": "not_legal",
             "legacy": "legal", "modern": "not_legal", "oathbreaker": "legal", "oldschool": "not_legal",
             "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal", "pioneer": "not_legal",
             "predh": "legal", "premodern": "legal", "standard": "not_legal", "standardbrawl": "not_legal",
             "timeless": "not_legal", "tlr": "not_legal", "vintage": "legal",
         }},
    ]
    rulings = [
        {"oracle_id": "d669ed30-efe9-4455-813a-c747b123333f", "published_at": "2018-04-27", "source": "wotc",
         "comment": "If a creature is equipped with two Shields of the Realm, 4 damage will be prevented. "
                    "Three Shields of the Realm will prevent 6 damage, and so on."},
        {"oracle_id": "d669ed30-efe9-4455-813a-c747b123333f", "published_at": "2018-04-27", "source": "wotc",
         "comment": "If multiple replacement effects would modify how damage would be dealt, the controller "
                    "of the permanent being dealt damage chooses the order in which to apply those effects."},
        {"oracle_id": "d669ed30-efe9-4455-813a-c747b123333f", "published_at": "2018-04-27", "source": "wotc",
         "comment": "If multiple sources would deal damage to the equipped creature at once (for example, "
                    "several blocking creatures), 2 damage from each of those sources is prevented."},
    ]
    shield, giant = (row["name"] for row in cards)

    @classmethod
    def setUpClass(cls):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from common import ROOT
        from fixture_db_support import write_fixture_card_subset
        from native_database_fixture import finish_bound_native_database
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        source = folder / "fixed-recipients.json"
        source.write_text(json.dumps({
            "schema_version": 1, "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": cls.cards, "rulings": cls.rulings,
        }), encoding="utf-8")
        support = [
            write_fixture_card_subset(fixtures, folder, filename + "-cards.json", names)
            for filename, names in (
                ("activation-target-view", {"Mountain", "Island", "Act of Treason", "Vedalken Orrery"}),
                ("bound-static-declaration", {"Plains", "Kasmina's Transmutation"}),
                ("controller-color-damage-protection", {"Lightning Bolt"}),
                ("fixed-damage-remainder-prevention", {"Flaring Pain"}),
                ("damage-replacement", {"Furnace of Rath"}),
                ("brave-the-elements", {"Shock"}),
                ("state-based-destination", {"Flame Slash"}),
                ("targeted-player-creature-token-protection", {"Centaur Courser"}),
            )
        ]
        database = folder / "fixed-recipients.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", source, *support], database)
        finish_bound_native_database(cls, database, deck_name="Fixed damage recipients")

    def _lands(self, game, seat, count, name="Mountain"):
        for index in range(count):
            self.add(game.engine, name, seat=seat, ref=f"{seat}-{name}-{index}")

    def _reload(self, game):
        from quorune.record import authoritative_state_hash

        resumed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(resumed.state))
        return resumed

    def _cast(self, game, seat, card, target=None):
        self.cast_for(game, seat, card, [target.ref] if target else [])
        self.assertIsNone(self.resolve(game))

    def _equip(self, game, shield, target, *, exclude=None):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row["id"].startswith(f"activate:{shield.ref}:"))
        self.assertEqual({"GENERIC": 1}, offer["cost_summary"]["m"])
        self.assertIn(target.ref, offer["target_schema"]["legal_refs"])
        command = {"action_id": offer["id"], "targets": [target.ref], "pay": "auto"}
        if exclude:
            self.assertNotIn(exclude.ref, offer["target_schema"]["legal_refs"])
            assert_rejected_action_preserves_state_hash(
                self, game, "pilot:A", {**command, "targets": [exclude.ref]},
            )
            assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(target.object_id, game.state.cards[shield.object_id].attached_to)
        self.assertIn(shield.object_id, game.state.cards[target.object_id].attachments)

    def _hit(self, game, target, assigned, dealt, prevented, *, unpreventable=False):
        hit = next(row.details["damage_event"] for row in reversed(game.state.events)
                   if row.code in {"effect.damage", "effect.damage.prevented"})
        self.assertEqual((target.ref, assigned, dealt, prevented, unpreventable),
                         (hit["target"], hit["assigned_amount"], hit["amount"], hit["prevented_amount"],
                          hit["unpreventable"]))
        return hit["applied_effects"]

    def test_complete_originals_have_closed_recipient_scopes_and_current_registered_owners(self):
        from quorune.continuous_effect_values import ContinuousObjectIdentity
        from quorune.replacement_effects import PreventAmount
        from quorune.semantic_runtime.damage_replacements import (
            DamageReplacementSourceContext, EQUIPPED_PREVENTION_HANDLER, SELF_THRESHOLD_PREVENTION_HANDLER,
            default_damage_replacement_registry,
        )

        registry = default_damage_replacement_registry()
        for row, handler, amount in zip(self.cards, (EQUIPPED_PREVENTION_HANDLER, SELF_THRESHOLD_PREVENTION_HANDLER),
                                        (2, 3), strict=True):
            with self.subTest(name=row["name"]):
                record = self.db.lookup(row["name"], fuzzy=False)
                self.assertEqual(row["oracle_id"], record.oracle_id)
                ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                node, = (n for n in ir.faces[0].nodes if n.event == "damage")
                self.assertEqual(record.oracle_text.splitlines()[0], record.oracle_text[node.span.start:node.span.end])
                bound, semantics = register_card(self.db, self.registry, row["name"])
                self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
                self.assertEqual("capability_closed", bound["trust_basis"])
                program, = (p for p in semantics.programs_for_oracle(record.oracle_id) if p.event == "damage")
                self.assertIn(CURRENT_ABILITY_FRAGMENT_COVERAGE, program.coverage)
                wire, = program.handlers
                self.assertEqual((handler, 4, amount), (wire["handler_id"], wire["schema_version"],
                                                        wire["modification"]["amount"]))
                required = {CAPABILITY}
                if handler == EQUIPPED_PREVENTION_HANDLER:
                    required.add("attachment.reference.current_or_lki")
                self.assertEqual(required, set(registry.describe(handler)["capability_dependencies"]))
                self.assertTrue(required <= set(program.capability_dependencies))
                with self.assertRaisesRegex(SemanticNodeError, "recipient incarnation"):
                    registry.lower(wire, DamageReplacementSourceContext("unbound-source", "A"))
                context = DamageReplacementSourceContext(
                    "source", "A", prevention_recipient=ContinuousObjectIdentity("body", "body@1"),
                )
                effect, = registry.lower(wire, context)
                self.assertEqual((PreventAmount(amount=amount),), effect.operations)
                if handler == SELF_THRESHOLD_PREVENTION_HANDLER:
                    self.assertEqual({"gt": 0, "lte": 3}, thaw_value(effect.conditions["amount"]))
                for dependency in required:
                    retained = [cap for cap in program.capability_dependencies if cap != dependency]
                    missing = replace(program, capability_dependencies=retained, capability_closure=(
                        self.registry.closure(retained, profile=PROFILE).to_dict() if retained else None))
                    denied = bind_semantic_program_runtime(missing, capability_registry=self.registry, profile=PROFILE)
                    self.assertFalse(denied["strict"], denied)
                    self.assertIn("capability:undeclared_runtime_dependency:" + dependency, denied["blockers"])
                for field, value in (("schema_version", 4.0), ("schema_version", 3), ("event", "combat.damage"),
                                     ("modification", {"amount": True}), ("modification", {"amount": 0}),
                                     ("modification", {"amount": amount, "once": True}),
                                     ("condition", {**wire["condition"], "target_object_id": "untrusted"}),
                                     ("condition", {**wire["condition"], "target_kinds": ["player"]}),
                                     ("condition", {**wire["condition"], "combat": True}),
                                     ("condition", {**wire["condition"], "target_controller_relation": "opponent"}),
                                     ("condition", {**wire["condition"], "target_types_all": (
                                         [] if handler == EQUIPPED_PREVENTION_HANDLER else ["creature"])})):
                    with self.subTest(field=field, value=value), self.assertRaises(SemanticNodeError):
                        registry.validate({**wire, field: value})
                for invalid in (record.oracle_text.replace("prevent ", "you may prevent "),
                                record.oracle_text.replace("a source", "a source you control"),
                                record.oracle_text.replace(str(amount), "X", 1)):
                    other = compile_oracle_card(replace(record, oracle_text=invalid),
                                                capability_registry=self.registry, capability_profile=PROFILE)
                    self.assertTrue(other.material_residuals, invalid)

    def test_fixed_recipient_prevention_rejects_wrong_source_types_and_untyped_fallback(self):
        from quorune.compiler.damage_templates import static_damage_handler

        for name, mismatches in (
            (self.shield, ("Creature — Giant", "Artifact Creature — Construct", "Enchantment — Equipment",
                           "Artifact Enchantment — Equipment Class")),
            (self.giant, ("Artifact — Equipment", "Enchantment", "Enchantment Creature — Class Giant")),
        ):
            record = self.db.lookup(name, fuzzy=False)
            clause = record.oracle_text.splitlines()[0]
            self.assertIsNone(static_damage_handler(clause, card_name=name))
            for type_line in ("Artifact", "Instant", "Sorcery", "Enchantment — Class", *mismatches):
                with self.subTest(name=name, type_line=type_line):
                    stat = "2" if "Creature" in type_line else None
                    invalid = replace(record, oracle_text=clause, type_line=type_line, keywords=(),
                                      power=stat, toughness=stat)
                    ir = compile_oracle_card(invalid, capability_registry=self.registry, capability_profile=PROFILE)
                    self.assertTrue(ir.material_residuals, ir.to_dict())
                    self.assertFalse(any(node.event == "damage" and node.exact for node in ir.faces[0].nodes))

    def test_giant_prevents_independent_hits_up_to_three_and_takes_all_four(self):
        game = self.session(61511000)
        giant = self.add(game.engine, self.giant, zone="hand")
        other = self.add(game.engine, "Generic Bound Body", ref="ordinary-recipient")
        small = self.add(game.engine, "Shock", seat="B", zone="hand")
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        control = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="other-bolt")
        large = self.add(game.engine, "Flame Slash", zone="hand")
        self._lands(game, "A", 7)
        self._lands(game, "B", 3)
        scenario.prepare_checkpoint(self, game, giant, small, bolt, large)
        self._cast(game, "A", giant)
        self._cast(game, "B", small, giant)
        self._hit(game, giant, 2, 0, 2)
        game = self._reload(game)
        self._cast(game, "B", bolt, giant)
        self._hit(game, giant, 3, 0, 3)
        self.assertEqual(0, game.state.cards[giant.object_id].marked_damage)
        self._cast(game, "B", control, other)
        self._hit(game, other, 3, 3, 0)
        self._cast(game, "A", large, giant)
        self._hit(game, giant, 4, 4, 0)
        self.assertEqual("graveyard", game.state.cards[giant.object_id].zone)
        self._reload(game)

    def test_cast_equip_move_and_removal_rebind_each_new_damage_event(self):
        game = self.session(61511001)
        shield = self.add(game.engine, self.shield, zone="hand")
        first, second = (self.add(game.engine, "Generic Bound Body", ref=ref) for ref in ("first", "second"))
        foreign = self.add(game.engine, "Grizzly Bears", seat="B")
        remove = self.add(game.engine, "Disenchant", seat="C", zone="hand", ref="unrevealed-answer")
        spells = [self.add(game.engine, name, seat="B", zone="hand", ref=f"hit-{i}") for i, name in enumerate(
            ("Shock", "Lightning Bolt", "Shock", "Lightning Bolt", "Lightning Bolt"))]
        self._lands(game, "A", 4, "Plains")
        self._lands(game, "B", 5)
        self._lands(game, "C", 2, "Plains")
        scenario.prepare_checkpoint(self, game, shield, remove, *spells)
        self._cast(game, "A", shield)
        self._cast(game, "B", spells[0], first)
        self._hit(game, first, 2, 2, 0)
        self._equip(game, shield, first, exclude=foreign)
        self._cast(game, "B", spells[1], first)
        self._hit(game, first, 3, 1, 2)
        game = self._reload(game)
        for viewer in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
            self.assertNotIn(remove.ref, json.dumps(game.packet(viewer, full=True)))
        self._equip(game, shield, second)
        self.assertNotIn(shield.object_id, game.state.cards[first.object_id].attachments)
        self._cast(game, "B", spells[2], first)
        self._hit(game, first, 2, 2, 0)
        self._cast(game, "B", spells[3], second)
        self._hit(game, second, 3, 1, 2)
        self._cast(game, "C", remove, shield)
        self._cast(game, "B", spells[4], second)
        self._hit(game, second, 3, 3, 0)
        self.assertEqual((5, 4), tuple(game.state.cards[c.object_id].marked_damage for c in (first, second)))
        self._reload(game)

    def _order(self, game, mode, *, actor="A"):
        pending = game.state.pending_decision
        self.assertEqual(("replacement.order", [actor]), (pending.kind, pending.actors))
        foreign = "pilot:A" if actor == "B" else "pilot:B"
        self.assertIsNone(game.packet(foreign, full=True)["decision"])
        offers = game.packet("pilot:" + actor, full=True)["decision"]["ctx"]["options"]
        chosen = next(row["id"] for row in offers if mode in row["id"])
        command = {"action_id": "choose", "replacement": chosen}
        assert_rejected_action_preserves_state_hash(self, game, foreign, command)
        scenario.accepted_action(self, game.act, "pilot:" + actor, command)

    def test_recipient_orders_doubling_and_prevention_and_rechecks_the_amount_after_each(self):
        for index, name in enumerate((self.shield, self.giant)):
            with self.subTest(name=name):
                game = self.session(61511010 + index)
                source = self.add(game.engine, name)
                target = self.add(game.engine, "Generic Bound Body") if name == self.shield else source
                furnace = self.add(game.engine, "Furnace of Rath", seat="C")
                bolt = self.add(game.engine, "Lightning Bolt", zone="hand", seat="D")
                self._lands(game, "A", 1, "Plains")
                self._lands(game, "D", 1)
                if name == self.shield:
                    steal = self.add(game.engine, "Act of Treason", zone="hand", seat="B")
                    flash = self.add(game.engine, "Vedalken Orrery", seat="B")
                    self._lands(game, "B", 3)
                    self.assert_closed(game, steal)
                    self.assert_closed(game, flash)
                scenario.prepare_checkpoint(self, game, source, furnace, bolt)
                if name == self.shield:
                    self._equip(game, source, target)
                self.cast_for(game, "D", bolt, [target.ref])
                actor = "B" if name == self.shield else "A"
                if name == self.shield:
                    self.cast_for(game, "B", steal, [target.ref])
                    self.resolve_top(game)
                    self.assertEqual("A", game.state.cards[source.object_id].controller)
                    self.assertEqual("B", game.state.cards[target.object_id].controller)
                self.assertEqual("replacement.order", self.resolve(game).kind)
                self.assertEqual(0, game.state.cards[target.object_id].marked_damage)
                reverse = self._reload(game)
                self._order(game, "prevention.damage.fixed", actor=actor)
                self.assertIsNone(self.resolve(game))
                self._order(reverse, "replacement.damage.quantity", actor=actor)
                self.assertIsNone(self.resolve(reverse))
                if name == self.shield:
                    self._hit(game, target, 3, 2, 2)
                    self._hit(reverse, target, 3, 4, 2)
                    self.assertEqual((2, 4), tuple(s.state.cards[target.object_id].marked_damage for s in (game, reverse)))
                else:
                    self._hit(game, target, 3, 0, 3)
                    self._hit(reverse, target, 3, 6, 0)
                    self.assertEqual("battlefield", game.state.cards[target.object_id].zone)
                    self.assertEqual("graveyard", reverse.state.cards[target.object_id].zone)
                self._reload(game)
                self._reload(reverse)

    def test_reducing_four_to_two_makes_the_giant_eligible_during_replacement(self):
        game = self.session(61511020)
        giant = self.add(game.engine, self.giant)
        shield = self.add(game.engine, self.shield)
        slash = self.add(game.engine, "Flame Slash", zone="hand")
        self._lands(game, "A", 2)
        scenario.prepare_checkpoint(self, game, giant, shield, slash)
        self._equip(game, shield, giant)
        self._cast(game, "A", slash, giant)
        effects = self._hit(game, giant, 4, 0, 4)
        self.assertEqual(2, len(effects))
        self.assertIn("fixed.equipped", effects[0])
        self.assertIn("fixed.self_threshold", effects[1])
        self.assertEqual(0, game.state.cards[giant.object_id].marked_damage)
        self._reload(game)

    def test_two_shields_apply_once_each_to_the_same_event(self):
        game = self.session(61511021)
        shields = [self.add(game.engine, self.shield, ref=f"shield-{i}") for i in range(2)]
        body = self.add(game.engine, "Generic Bound Body")
        slash = self.add(game.engine, "Flame Slash", zone="hand")
        self._lands(game, "A", 3)
        scenario.prepare_checkpoint(self, game, *shields, slash)
        for shield in shields:
            self._equip(game, shield, body)
        self.cast_for(game, "A", slash, [body.ref])
        self.assertEqual("replacement.order", self.resolve(game).kind)
        game = self._reload(game)
        self._order(game, "shield-1")
        self.assertIsNone(self.resolve(game))
        effects = self._hit(game, body, 4, 0, 4)
        self.assertEqual(2, len(set(effects)))
        self.assertIn("shield-1", effects[0])
        self.assertIn("shield-0", effects[1])
        self.assertEqual(0, game.state.cards[body.object_id].marked_damage)
        self._reload(game)

    def test_two_simultaneous_blockers_have_separate_prevention_events(self):
        for index, name in enumerate((self.shield, self.giant)):
            with self.subTest(name=name):
                game = self.session(61511030 + index)
                source = self.add(game.engine, name)
                attacker = self.add(game.engine, "Generic Bound Body") if name == self.shield else source
                attacker.acquired_control_turn_count = -1
                blockers = [self.add(game.engine, "Centaur Courser", seat="B", ref=f"blocker-{i}") for i in range(2)]
                self._lands(game, "A", 1, "Plains")
                scenario.prepare_checkpoint(self, game, source)
                if name == self.shield:
                    self._equip(game, source, attacker)
                self.attack(game, [(attacker, "B")])
                self.until(game, lambda current: current.state.pending_decision.kind == "combat.blockers")
                scenario.accepted_action(self, game.act, "pilot:B", {
                    "action_id": "block", "blocks": {blocker.ref: attacker.ref for blocker in blockers},
                })
                self.until(game, lambda current: current.state.pending_decision.kind == "combat.damage")
                game = self._reload(game)
                command = {"action_id": "assign_damage", "assignments": [
                    {"source": attacker.ref, "target": blockers[0].ref, "amount": 2 if name == self.shield else 4},
                ]}
                assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
                scenario.accepted_action(self, game.act, "pilot:A", command)
                journal, = (event.details for event in game.state.events if event.code == "combat.damage")
                incoming = [hit for hit in journal["damage_events"] if hit["target"] == attacker.ref]
                self.assertCountEqual([blocker.ref for blocker in blockers], [hit["source"] for hit in incoming])
                amount = 1 if name == self.shield else 0
                self.assertEqual([(3, amount, 3 - amount)] * 2,
                                 [(hit["assigned_amount"], hit["amount"], hit["prevented_amount"]) for hit in incoming])
                self.assertEqual(2 * amount, game.state.cards[attacker.object_id].marked_damage)
                self.assertEqual("battlefield", game.state.cards[attacker.object_id].zone)
                self._reload(game)

    def test_unpreventable_damage_applies_each_live_rule_without_reducing_damage(self):
        game = self.session(61511040)
        giant = self.add(game.engine, self.giant)
        shield = self.add(game.engine, self.shield)
        body = self.add(game.engine, "Generic Bound Body")
        pain = self.add(game.engine, "Flaring Pain", seat="B", zone="hand")
        bolts = [self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref=f"bolt-{i}") for i in range(2)]
        self._lands(game, "A", 1, "Plains")
        self._lands(game, "B", 4)
        scenario.prepare_checkpoint(self, game, giant, shield, pain, *bolts)
        self._equip(game, shield, body)
        self._cast(game, "B", pain)
        for target, bolt in zip((giant, body), bolts, strict=True):
            self._cast(game, "B", bolt, target)
            applied = self._hit(game, target, 3, 3, 0, unpreventable=True)
            self.assertEqual(1, sum("prevention.damage.fixed" in effect for effect in applied))
            self.assertEqual(3, game.state.cards[target.object_id].marked_damage)
        self._reload(game)

    def test_losing_the_giants_ability_disables_only_current_prevention(self):
        game = self.session(61511041)
        giant = self.add(game.engine, self.giant)
        giant.counters["+1/+1"] = 3
        blank = self.add(game.engine, "Kasmina's Transmutation", zone="hand", seat="B")
        remove = self.add(game.engine, "Disenchant", zone="hand", seat="C")
        bolts = [self.add(game.engine, "Lightning Bolt", seat="D", zone="hand", ref=f"bolt-{i}") for i in range(2)]
        self._lands(game, "B", 2, "Island")
        self._lands(game, "C", 2, "Plains")
        self._lands(game, "D", 2)
        scenario.prepare_checkpoint(self, game, giant, blank, remove, *bolts, actor="B", active="B")
        self._cast(game, "B", blank, giant)
        self._cast(game, "D", bolts[0], giant)
        self._hit(game, giant, 3, 3, 0)
        game = self._reload(game)
        self._cast(game, "C", remove, blank)
        self._cast(game, "D", bolts[1], giant)
        self._hit(game, giant, 3, 0, 3)
        self.assertEqual(3, game.state.cards[giant.object_id].marked_damage)
        self._reload(game)
