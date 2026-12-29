"""Actual departure and movement of multiple public counter kinds."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.fixed_counter_movement_model import CHOSEN_COUNTER_QUANTITIES_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.departure_counter_transfer import DEPARTURE_COUNTER_TRANSFER_CAPABILITY
from quorune.semantic_runtime.activated_abilities import activated_abilities_from_descriptors
from test_controller_creature_keyword_absence import register_card
import test_fixed_one_counter_movement as movement_fixture


PROFILE = "commander_review"


class ResourcefulDefenseTests(InheritedNativeFixture, unittest.TestCase):
    reject = movement_fixture.FixedOneCounterMovementTests.reject
    activate = movement_fixture.FixedOneCounterMovementTests.activate
    lands = movement_fixture.FixedOneCounterMovementTests.lands

    setUpClass = native_database_setup(
        filename="resourceful-defense.sqlite3",
        sources=(
            "resourceful-defense-cards.json",
            "fixed-one-counter-movement-cards.json",
            "counter-replacement-cards.json",
            "attachment-source-return-cards.json",
            "fixed-direct-phasing-cards.json",
        ),
        deck_name="Resourceful Defense",
    )

    def start(self, game, *cards, actor="A", active="A", mana=None):
        for card in cards:
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, actor=actor, active=active, mana=mana)

    def counters(self, game, card):
        return game.state.cards[card.object_id].counters

    def amount(self, game, expected_kind, upper, count):
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        visible = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertIn(expected_kind, visible["prompt"])
        action, = visible["legal_actions"]
        schema = action["choice_schema"]
        self.assertEqual((0, upper), (schema["minimum"], schema["maximum"]))
        for other in "BCD":
            decision = game.packet("pilot:" + other, full=True)["decision"]
            self.assertIsNone(decision)
        command = {"action_id": "choose", "amount": count}
        self.reject(game, "B", command)
        self.reject(game, "A", {**command, "amount": upper + 1})
        accepted = scenario.accepted_action(self, game.act, "pilot:A", command)

    def test_printed_counter_lines_require_original_cost_event_and_roles(self):
        card = self.db.lookup("Resourceful Defense", fuzzy=False)
        report, semantics = register_card(self.db, self.registry, card.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        programs = semantics.programs_for_oracle(card.oracle_id)
        movement, = (row for row in programs if CHOSEN_COUNTER_QUANTITIES_CAPABILITY in row.capability_dependencies)
        departure, = (row for row in programs if DEPARTURE_COUNTER_TRANSFER_CAPABILITY in row.capability_dependencies)
        ability, = activated_abilities_from_descriptors(movement.handlers)
        self.assertFalse(ability.tap_source)
        self.assertFalse(ability.sorcery_speed)
        self.assertEqual({"GENERIC": 4, "W": 1}, {key: n for key, n in ability.mana.items() if n})
        self.assertEqual("you", departure.target_schema["controller_relation"])
        self.assertTrue(movement.target_schema["globally_distinct"])
        self.assertEqual(["you", "you"], [row["controller_relation"] for row in movement.target_schema["groups"]])
        for program, cap in ((movement, CHOSEN_COUNTER_QUANTITIES_CAPABILITY),
                             (departure, DEPARTURE_COUNTER_TRANSFER_CAPABILITY)):
            deps = tuple(value for value in program.capability_dependencies if value != cap)
            blocked = replace(program, capability_dependencies=deps,
                capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
            self.assertFalse(bind_semantic_program_runtime(blocked, capability_registry=self.registry, profile=PROFILE)["strict"])
        for old, new in (("{4}{W}", "{4}"), ("if it had counters on it,", "if it had a charge counter on it,"),
                         ("onto a second target permanent you control", "onto a second target permanent")):
            with self.subTest(old=old):
                changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
                result = compile_oracle_card(changed, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertNotEqual("exact", result.status)

    def test_paid_movement_uses_distinct_controlled_objects_and_exact_choices(self):
        game = self.session(78545201)
        source = self.add(game.engine, "Resourceful Defense")
        donor = self.add(game.engine, "Grizzly Bears")
        self.counters(game, donor).update({"+1/+1": 3, "charge": 2, "quest": 1})
        recipient = self.add(game.engine, "Forest")
        opponent = self.add(game.engine, "Island", seat="B")
        self.start(game, source, active="B", mana={"C": 4, "W": 1})
        command = {"action_id": f"activate:{source.ref}:ab2", "pay": "auto"}
        self.reject(game, "A", {**command, "targets": [donor.ref, donor.ref]})
        self.reject(game, "A", {**command, "targets": [donor.ref, opponent.ref]})
        self.reject(game, "B", {**command, "targets": [donor.ref, recipient.ref]})
        self.activate(game, source, "ab2", [donor.ref, recipient.ref])
        self.assertEqual({}, {k: n for k, n in game.state.players["A"].mana_pool.items() if n})
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.amount(game, "+1/+1", 3, 2)
        self.assertEqual(({"+1/+1": 3, "charge": 2, "quest": 1}, {}),
                         (self.counters(game, donor), self.counters(game, recipient)))
        game = self.replay(game, load=True)
        self.amount(game, "charge", 2, 0)
        self.amount(game, "quest", 1, 1)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(({"+1/+1": 1, "charge": 2}, {"+1/+1": 2, "quest": 1}),
                         (self.counters(game, donor), self.counters(game, recipient)))
        self.replay(game, load=True)

    def test_movement_waits_for_replacement_and_preserves_the_zeroed_kind(self):
        game = self.session(78545202)
        source = self.add(game.engine, "Resourceful Defense")
        donor = self.add(game.engine, "Grizzly Bears")
        recipient = self.add(game.engine, "Grizzly Bears", ref="resourceful-other-creature")
        self.counters(game, donor).update({"+1/+1": 3, "charge": 1})
        scales = self.add(game.engine, "Hardened Scales")
        vorinclex = self.add(game.engine, "Vorinclex, Monstrous Raider", seat="B")
        self.start(game, source, scales, vorinclex, mana={"C": 4, "W": 1})
        self.activate(game, source, "ab2", [donor.ref, recipient.ref])
        self.amount(game, "+1/+1", 3, 3)
        self.amount(game, "charge", 1, 1)
        pending = game.state.pending_decision
        self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
        self.assertEqual(({"+1/+1": 3, "charge": 1}, {}), (self.counters(game, donor), self.counters(game, recipient)))
        game = self.replay(game, load=True)
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        order, = (row["id"] for row in rows if row["source"] == scales.ref)
        command = {"action_id": "choose", "replacement": order}
        self.reject(game, "B", command)
        self.reject(game, "A", {**command, "replacement": "forged-counter-replacement"})
        accepted = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(({"charge": 1}, {"+1/+1": 2}), (self.counters(game, donor), self.counters(game, recipient)))
        self.replay(game, load=True)

    def test_departure_copies_the_old_incarnation_and_revalidates_the_recipient(self):
        self.witness_blinked_permanent()

    def witness_blinked_permanent(self, *, bounce_recipient=False):
        game = self.session(78545203 + bounce_recipient)
        source = self.add(game.engine, "Resourceful Defense", zone="hand")
        donor = self.add(game.engine, "Grizzly Bears")
        self.counters(game, donor).update({"+1/+1": 2, "charge": 3, "quest": 1, "flying": 1})
        recipient = self.add(game.engine, "Grizzly Bears", ref="retained-departure-recipient")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        private = self.add(game.engine, "Cloudshift", ref="resourceful-private-unrelated-card", seat="C", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand") if bounce_recipient else None
        self.add(game.engine, "Island", seat="B")
        self.lands(game, "Plains", 4)
        self.start(game, source, blink, *((bounce,) if bounce else ()))
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        old_identity = game.state.cards[donor.object_id].logical_object_id
        self.cast(game, "A", blink, [donor.ref])
        target = self.resolve(game)
        self.assertEqual(("semantic.target", ["A"]), (target.kind, target.actors))
        self.assertNotEqual(old_identity, game.state.cards[donor.object_id].logical_object_id)
        self.assertEqual({}, self.counters(game, donor))
        self.target(game, "A", [recipient.ref])
        if bounce:
            self.cast(game, "B", bounce, [recipient.ref])
            self.resolve_top(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({} if bounce else {"+1/+1": 2, "charge": 3, "quest": 1, "flying": 1},
                         self.counters(game, recipient))
        self.assertEqual({}, self.counters(game, donor))
        for seat in "ABD":
            self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.replay(game, load=True)

    def test_returned_or_removed_recipient_gets_no_counters_for_the_original_target(self):
        self.witness_blinked_permanent(bounce_recipient=True)

    def test_simultaneous_departure_uses_the_previous_controller_and_ignores_phasing(self):
        game = self.session(78545205)
        source = self.add(game.engine, "Resourceful Defense")
        controlled = self.add(game.engine, "Grizzly Bears", seat="B", ref="borrowed-counted-creature")
        game.engine.change_control(controlled.object_id, "A")
        self.counters(game, controlled)["charge"] = 2
        opponent = self.add(game.engine, "Grizzly Bears", seat="B", ref="opponent-counted-creature")
        self.counters(game, opponent)["quest"] = 1
        self.add(game.engine, "Grizzly Bears", ref="empty-controlled-creature")
        phased = self.add(game.engine, "Grizzly Bears", ref="phased-counted-creature")
        self.counters(game, phased)["charge"] = 3
        ripple = self.add(game.engine, "Reality Ripple", zone="hand")
        recipient = self.add(game.engine, "Plains")
        wipe = self.add(game.engine, "Planar Cleansing", zone="hand")
        self.lands(game, "Plains", 8)
        self.add(game.engine, "Island", ref="resourceful-ripple-island")
        self.start(game, source, ripple, wipe)
        self.cast(game, "A", ripple, [phased.ref])
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[phased.object_id].phased_out)
        self.cast(game, "A", wipe)
        self.target(game, "A", [recipient.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual("B", game.state.cards[controlled.object_id].controller)
        self.assertEqual({"charge": 2}, self.counters(game, recipient))
        self.assertEqual({"charge": 3}, self.counters(game, phased))
        self.replay(game, load=True)

    def test_counter_quantity_witness_kills_a_fixed_one_amount_mutation(self):
        from quorune.semantic_choices import counter_movement_quantities as owner

        original = owner.MoveCounterSetIntent

        def fixed_amount(**kwargs):
            return original(**{**kwargs, "amounts": {name: 1 for name in kwargs["amounts"]}})

        with patch.object(owner, "MoveCounterSetIntent", side_effect=fixed_amount), self.assertRaisesRegex(AssertionError, "quest"):
            self.test_paid_movement_uses_distinct_controlled_objects_and_exact_choices()

    def test_departure_witness_kills_using_a_different_snapshot_amount(self):
        from quorune.semantic_choices import departure_counter_transfer as owner

        original = owner.departure_counter_snapshot

        def fixed_amount(counters):
            return {kind: 1 for kind in original(counters)}

        with patch.object(owner, "departure_counter_snapshot", side_effect=fixed_amount), self.assertRaisesRegex(AssertionError, "charge"):
            self.witness_blinked_permanent()


class SourceDeathCounterPlacementTests(InheritedNativeFixture, unittest.TestCase):
    """CR 122.8, 603.4, 603.10 and 704.7 use the original pre-death counters."""

    cards = ("Iron Apprentice", "Graft Surgeon")
    lands = ResourcefulDefenseTests.lands
    start = ResourcefulDefenseTests.start
    reject = ResourcefulDefenseTests.reject
    counters = ResourcefulDefenseTests.counters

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
        source = folder / "death-placements.json"
        fixtures = ROOT / "tests" / "fixtures"
        shared = {
            "loyalty": None, "defense": None, "layout": "normal",
            "keywords": [], "produced_mana": [], "faces": [],
        }
        formats = {
            "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
            "duel": "legal", "gladiator": "legal", "historic": "legal",
            "legacy": "legal", "modern": "legal", "oathbreaker": "legal",
            "oldschool": "not_legal", "pauper": "legal", "paupercommander": "legal",
            "pioneer": "legal", "predh": "not_legal", "premodern": "not_legal",
            "timeless": "legal", "tlr": "legal", "vintage": "legal",
        }
        cards = [
            {
                **shared, "oracle_id": "cd0c8db0-67ee-483b-8298-455cce35fef7", "name": "Iron Apprentice",
                "mana_cost": "{1}", "cmc": 1.0, "type_line": "Artifact Creature — Construct",
                "power": "0", "toughness": "0", "released_at": "2022-02-18",
                "colors": [], "color_identity": [],
                "oracle_text": (
                    "This creature enters with a +1/+1 counter on it.\n"
                    "When this creature dies, if it had counters on it, put those counters on target "
                    "creature you control."
                ),
                "legalities": {
                    **formats,
                    "alchemy": "not_legal", "future": "not_legal", "penny": "not_legal",
                    "standard": "not_legal", "standardbrawl": "not_legal",
                },
            },
            {
                **shared, "oracle_id": "fe7938ce-6289-4bf8-a8f5-85ecccbb7f86", "name": "Graft Surgeon",
                "mana_cost": "{2}{W}", "cmc": 3.0, "type_line": "Creature — Human Cleric",
                "power": "2", "toughness": "2", "released_at": "2026-10-02",
                "colors": ["W"], "color_identity": ["W"],
                "oracle_text": (
                    "This creature enters with a +1/+1 counter on it.\n"
                    "When this creature dies, put its counters on up to one target creature you control."
                ),
                "legalities": {
                    **formats,
                    "alchemy": "legal", "future": "legal", "penny": "legal",
                    "standard": "legal", "standardbrawl": "legal",
                },
            },
        ]
        rulings = [
            {"oracle_id": cards[index]["oracle_id"], "source": "wotc", "published_at": date, "comment": comment}
            for index, date, comments in (
                (0, "2022-02-18", (
                    "If Iron Apprentice has -1/-1 counters on it when it dies, the last ability will "
                    "include those as well. This may result in the recipient also dying.",
                    "In some unusual cases, you may end up putting the counters on more than one permanent. "
                    "For example, if you control The Ozolith when Iron Apprentice dies, you will put the "
                    "appropriate number of each kind of counter onto both The Ozolith and the target "
                    "creature.",
                    "Iron Apprentice puts all of its counters onto the target creature, not just its +1/+1 "
                    "counters.",
                    "Iron Apprentice's ability doesn't cause you to move counters from itself to the target "
                    "creature. Rather, you put the same number of each kind of counter Iron Apprentice had "
                    "when it died onto that creature.",
                )),
                (1, "2026-08-21", (
                    "Graft Surgeon's second ability doesn't cause you to move counters from Graft Surgeon "
                    "onto the target creature. Rather, you put the same number of each kind of counter "
                    "Graft Surgeon had when it died onto the target creature.",
                    "Graft Surgeon's second ability puts all counters that were on Graft Surgeon onto the "
                    "target creature, not just its +1/+1 counters.",
                    "If Graft Surgeon has -1/-1 counters on it when it dies, that ability will include "
                    "those as well. This may result in the recipient of the counters dying.",
                    "If enough -1/-1 counters are put on Graft Surgeon at the same time to make its "
                    "toughness 0 or less, its second ability will see all of the +1/+1 counters it had when "
                    "it died as well as the -1/-1 counters it had, and an equal number of each of those "
                    "types of counters (plus any other applicable counters) will be put onto the target "
                    "creature.",
                    "In some unusual cases, you may end up putting the appropriate counters on more than "
                    "one permanent. For example, if you control The Ozolith (a card from the Ikoria: Lair "
                    "of Behemoths set) when Graft Surgeon dies, you'll put the appropriate number of each "
                    "kind of counter onto both The Ozolith and the target creature.",
                )),
            )
            for comment in comments
        ]
        source.write_text(json.dumps({
            "schema_version": 1,
            "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": cards, "rulings": rulings,
        }), encoding="utf-8")
        support = {
            "activation-restriction-material-cards.json": {"Cloudshift", "Swamp", "Plains"},
            "all-kind-counter-cards.json": {"Doubling Season", "Glorious Anthem"},
            "counter-placement-event-cards.json": {"Generic Counter Event Negative"},
            "ozolith-counter-cards.json": {"The Ozolith"},
        }
        path = folder / "death-placements.sqlite3"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", source,
            *(write_fixture_card_subset(fixtures, folder, filename, names)
              for filename, names in support.items()),
        ], path)
        finish_bound_native_database(cls, path, deck_name="Source death counter placement")

    def test_source_spans_and_bound_death_conditions_reject_changed_target_roles(self):
        from quorune.rules.death_counter_shuffle import DEATH_COUNTER_PLACEMENT_CAPABILITY

        for name, limit, condition in (
            ("Iron Apprentice", "count", {"field": "counter_names", "op": "truthy"}),
            ("Graft Surgeon", "up_to", None),
        ):
            with self.subTest(name=name):
                record = self.db.lookup(name, fuzzy=False)
                options = {"capability_registry": self.registry, "capability_profile": PROFILE}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                face, = ir.faces
                self.assertEqual(record.oracle_text.splitlines(),
                                 [record.oracle_text[node.span.start:node.span.end] for node in face.nodes])
                _, death = face.nodes
                self.assertEqual("creature.dies.self", death.event)
                self.assertEqual(condition, death.event_condition)
                self.assertEqual({"categories": ["permanent"], "zones": ["battlefield"],
                                  "types_any": ["creature"], "controller_relation": "you", limit: 1},
                                 death.target_schema)
                self.assertEqual("place_counter_batch", death.effects[0]["op"])
                self.assertIn(DEATH_COUNTER_PLACEMENT_CAPABILITY, death.capability_dependencies)
                report, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(report["strict_capability_ready"], report["blockers"])
                programs = semantics.programs_for_oracle(record.oracle_id)
                trigger, = [p for p in programs if p.event == "creature.dies.self"]
                self.assertEqual(condition is not None, "intervening_condition" in trigger.coverage)
                required = {DEATH_COUNTER_PLACEMENT_CAPABILITY}
                if condition:
                    required.add("trigger.condition.fixed_public_state")
                for capability in sorted(required):
                    self.assertIn(capability, trigger.capability_dependencies)
                    deps = [dep for dep in trigger.capability_dependencies if dep != capability]
                    missing = replace(trigger, capability_dependencies=deps,
                                      capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
                    self.assertFalse(bind_semantic_program_runtime(
                        missing, capability_registry=self.registry, profile=PROFILE,
                    )["strict"])
                altered = dict(trigger.target_schema)
                renamed = "up_to" if limit == "count" else "count"
                altered[renamed] = altered.pop(limit)
                for damaged in (
                    replace(trigger, target_schema=altered),
                    replace(trigger, target_schema={**trigger.target_schema, "controller_relation": "opponent"}),
                    replace(trigger, event_condition={"field": "counter_names", "op": "falsy"}),
                    replace(trigger, effects=({**trigger.effects[0], "card": "$source"},)),
                ):
                    self.assertFalse(bind_semantic_program_runtime(
                        damaged, capability_registry=self.registry, profile=PROFILE,
                    )["strict"])
                for old, new in (("target creature you control", "target creature an opponent controls"),
                                 ("creature dies,", "creature dies or is exiled,"),
                                 ("counters on ", "charge counters on ")):
                    changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
                    self.assertTrue(compile_oracle_card(changed, **options).material_residuals, changed.oracle_text)

    def test_cast_entry_and_death_use_only_the_announced_controlled_creature(self):
        for index, name in enumerate(self.cards):
            with self.subTest(name=name):
                game = self.session(12280801 + index)
                source = self.add(game.engine, name, zone="hand")
                recipient = self.add(game.engine, "Grizzly Bears")
                other = self.add(game.engine, "Generic Bound Body")
                enemy = self.add(game.engine, "Grizzly Bears", seat="B", ref="opposing-bear")
                kill = self.add(game.engine, "Murder", seat="B", zone="hand")
                private = self.add(game.engine, "Unsummon", seat="C", zone="hand", ref="private-bounce")
                self.lands(game, "Plains", 3)
                self.lands(game, "Swamp", 3, seat="B")
                self.start(game, source, kill)
                self.cast(game, "A", source)
                self.assertIsNone(self.resolve(game))
                self.assertEqual({"+1/+1": 1}, self.counters(game, source))
                self.cast(game, "B", kill, [source.ref])
                decision = self.resolve(game)
                self.assertEqual(("semantic.target", ["A"]), (decision.kind, decision.actors))
                selection = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
                self.assertCountEqual([recipient.ref, other.ref], selection["legal_refs"])
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                self.assertEqual({}, self.counters(game, source))
                for actor in "BCD":
                    self.assertIsNone(game.packet("pilot:" + actor, full=True)["decision"])
                for actor in "ABD":
                    self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + actor, full=True)))
                game = self.replay(game, load=True)
                for illegal in ([enemy.ref], [other.ref, recipient.ref], [source.ref]):
                    self.reject(game, "A", {"action_id": "choose", "targets": illegal})
                if name == "Iron Apprentice":
                    self.reject(game, "A", {"action_id": "choose", "targets": []})
                self.target(game, "A", [recipient.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual({"+1/+1": 1}, self.counters(game, recipient))
                self.assertEqual({}, self.counters(game, other))
                self.assertEqual({}, self.counters(game, enemy))
                self.replay(game, load=True)

    def test_empty_snapshot_and_optional_zero_target_have_distinct_trigger_timing(self):
        for index, (name, charge, targets) in enumerate((
            ("Iron Apprentice", 0, None), ("Iron Apprentice", 2, True),
            ("Graft Surgeon", 0, True), ("Graft Surgeon", 2, False),
        )):
            with self.subTest(name=name, charge=charge):
                game = self.session(12280810 + index)
                source = self.add(game.engine, name)
                if charge:
                    source.counters["charge"] = charge
                anthem = self.add(game.engine, "Glorious Anthem")
                recipient = self.add(game.engine, "Grizzly Bears")
                other = self.add(game.engine, "Generic Bound Body")
                kill = self.add(game.engine, "Murder", zone="hand")
                self.lands(game, "Swamp", 3)
                self.start(game, source, anthem, kill)
                self.cast(game, "A", kill, [source.ref])
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                if targets is None:
                    self.assertEqual("priority", game.state.pending_decision.kind)
                    self.assertFalse(game.state.stack)
                else:
                    self.assertEqual("semantic.target", game.state.pending_decision.kind)
                    self.target(game, "A", [recipient.ref] if targets else [])
                    trigger, = game.state.stack
                    self.assertEqual([recipient.ref] if targets else [], trigger.targets)
                    game = self.replay(game, load=True)
                    self.assertIsNone(self.resolve(game))
                expected = {"charge": charge} if targets and charge else {}
                self.assertEqual(expected, self.counters(game, recipient))
                self.assertEqual({}, self.counters(game, other))
                self.replay(game, load=True)

    def test_ozolith_and_last_controller_copy_every_kind_independently(self):
        for index, name in enumerate(self.cards):
            with self.subTest(name=name):
                game = self.session(12280820 + index)
                source = self.add(game.engine, name, seat="C")
                source.counters.update({"+1/+1": 2, "charge": 3, "flying": 1})
                game.engine.change_control(source.object_id, "A", reason="Countered creature changed hands")
                archive = self.add(game.engine, "The Ozolith")
                recipient = self.add(game.engine, "Grizzly Bears")
                self.add(game.engine, "Generic Bound Body")
                kill = self.add(game.engine, "Murder", zone="hand")
                self.lands(game, "Swamp", 3)
                self.start(game, source, archive, kill)
                self.cast(game, "A", kill, [source.ref])
                self.target(game, "A", [recipient.ref])
                self.assertEqual(1, self.trigger_count(game, source))
                self.assertEqual(1, self.trigger_count(game, archive))
                self.assertEqual("C", game.state.cards[source.object_id].owner)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                for card in (recipient, archive):
                    self.assertEqual({"+1/+1": 2, "charge": 3, "flying": 1}, self.counters(game, card))
                self.replay(game, load=True)

    def test_simultaneous_lethal_minus_counters_preserve_both_kinds_before_cancellation(self):
        for index, name in enumerate(self.cards):
            with self.subTest(name=name):
                game = self.session(12280830 + index)
                source = self.add(game.engine, name)
                source.counters.update({"+1/+1": 1, "charge": 2})
                doubler = self.add(game.engine, "Doubling Season")
                recipient = self.add(game.engine, "Grizzly Bears")
                other = self.add(game.engine, "Generic Bound Body")
                negative = self.add(game.engine, "Generic Counter Event Negative", zone="hand")
                self.start(game, source, doubler, negative)
                self.cast(game, "A", negative, [source.ref])
                self.target(game, "A", [recipient.ref])
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                trigger, = game.state.stack
                self.assertEqual({"+1/+1": 1, "-1/-1": 4, "charge": 2}, {
                    row["counter"]: row["amount"] for row in trigger.context["death_counter_placements"]
                })
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[recipient.object_id].zone)
                self.assertEqual({}, self.counters(game, other))
                self.replay(game, load=True)

    def test_blinked_target_is_a_new_object_and_cannot_receive_the_original_batch(self):
        for index, name in enumerate(self.cards):
            with self.subTest(name=name):
                game = self.session(12280840 + index)
                source = self.add(game.engine, name)
                source.counters.update({"+1/+1": 1, "quest": 2})
                recipient = self.add(game.engine, "Grizzly Bears")
                original = recipient.logical_object_id
                self.add(game.engine, "Generic Bound Body")
                kill = self.add(game.engine, "Murder", seat="B", zone="hand")
                blink = self.add(game.engine, "Cloudshift", zone="hand")
                self.lands(game, "Swamp", 3, seat="B")
                self.lands(game, "Plains", 1)
                self.start(game, source, kill, blink)
                self.cast(game, "B", kill, [source.ref])
                self.target(game, "A", [recipient.ref])
                self.cast(game, "A", blink, [recipient.ref])
                self.resolve_top(game)
                self.assertNotEqual(original, game.state.cards[recipient.object_id].logical_object_id)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual({}, self.counters(game, recipient))
                self.replay(game, load=True)
