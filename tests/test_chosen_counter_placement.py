"""Original public counter-kind selection and optional payment at committed placement."""

import json
import unittest
from dataclasses import asdict, replace
from unittest.mock import patch

import scenario_protocol_fixture as scenario
import test_fixed_one_counter_movement as movement_fixture
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.chosen_counter_placement import (
    CHOSEN_COUNTER_PLACEMENT_CAPABILITY,
    chosen_counter_placement_effect,
    chosen_counter_placement_target_schema,
)
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from test_controller_creature_keyword_absence import register_card


PROFILE = "commander_review"


class ChosenCounterPlacementTests(InheritedNativeFixture, unittest.TestCase):
    reject = movement_fixture.FixedOneCounterMovementTests.reject
    ready = movement_fixture.FixedOneCounterMovementTests.ready
    activate = movement_fixture.FixedOneCounterMovementTests.activate
    lands = movement_fixture.FixedOneCounterMovementTests.lands

    setUpClass = native_database_setup(
        filename="chosen-counter-placement.sqlite3",
        sources=(
            "fixed-one-counter-movement-cards.json",
            "attached-counter-prohibition-cards.json",
            "chosen-counter-placement-cards.json",
        ),
        deck_name="Chosen counter placement",
    )

    def test_animation_module_preserves_both_printed_authority_paths(self):
        card = self.db.lookup("Animation Module", fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        report, semantics = register_card(self.db, self.registry, "Animation Module")
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        programs = semantics.programs_for_oracle(card.oracle_id)
        trigger, = (program for program in programs if program.event == "counter.put")
        activate, = (program for program in programs if program.event == "activate")
        self.assertIn("trigger.event.normalized_counter_placement", trigger.capability_dependencies)
        payment, = trigger.effects
        self.assertEqual("offer_optional_mana_payment", payment["op"])
        self.assertEqual(1, payment["cost"]["GENERIC"])
        self.assertEqual("Servo Token", payment["effects"][0]["name"])
        self.assertEqual([chosen_counter_placement_effect()], activate.effects)
        self.assertEqual(chosen_counter_placement_target_schema(), activate.target_schema)
        self.assertIn(CHOSEN_COUNTER_PLACEMENT_CAPABILITY, activate.capability_dependencies)
        deps = tuple(cap for cap in activate.capability_dependencies if cap != CHOSEN_COUNTER_PLACEMENT_CAPABILITY)
        for changed in (
            replace(activate, capability_dependencies=deps,
                    capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict()),
            replace(activate, cost_schema={**activate.cost_schema, "tap_source": False}),
        ):
            self.assertFalse(bind_semantic_program_runtime(
                changed, capability_registry=self.registry, profile=PROFILE,
            )["strict"])
        for printed, unsupported in (
            ("target permanent or player", "target player"),
            ("another counter of that kind", "two counters of that kind"),
            ("{3}, {T}", "{2}, {T}"),
        ):
            with self.subTest(unsupported=unsupported):
                changed = replace(card, oracle_text=card.oracle_text.replace(printed, unsupported))
                self.assertNotEqual("exact", compile_oracle_card(
                    changed, capability_registry=self.registry, capability_profile=PROFILE,
                ).status)

    def offer_kind(self, game):
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        context = game.packet("pilot:A", full=True)["decision"]["ctx"]
        offer, = context["legal_actions"]
        schema = offer["choice_schema"]
        self.assertEqual("counter_kind", schema["field"])
        return schema["legal_values"]

    def choose_kind(self, game, name):
        command = {"action_id": "choose", "counter_kind": name}
        self.reject(game, "B", command)
        self.reject(game, "A", {**command, "counter_kind": "unoffered"})
        result = scenario.accepted_action(self, game.act, "pilot:A", command)

    def test_actual_animation_module_places_the_chosen_player_counter_with_actor_rollback(self):
        game = self.session(76483001)
        source = self.add(game.engine, "Animation Module")
        self.lands(game, "Forest", 3)
        target = game.state.players["B"]
        target.poison = 2
        target.energy = 1
        self.ready(game, source)
        self.activate(game, source, "ab2", ["B"])
        self.assertEqual(["energy", "poison"], self.offer_kind(game))
        game = self.replay(game, load=True)
        self.choose_kind(game, "poison")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(3, game.state.players["B"].poison, "The chosen poison kind must be placed")
        self.assertEqual(1, game.state.players["B"].energy)
        self.assertEqual(0, self.trigger_count(game, source))
        self.replay(game, load=True)

    def test_animation_module_witness_detects_a_substituted_player_counter_kind(self):
        from quorune.semantic_choices import chosen_counter_placement

        original = chosen_counter_placement.PlacePlayerCountersIntent

        def substitute_kind(*args, **kwargs):
            return original(*args, **{**kwargs, "counter_name": "energy"})

        with patch.object(chosen_counter_placement, "PlacePlayerCountersIntent", side_effect=substitute_kind):
            with self.assertRaisesRegex(AssertionError, "chosen poison kind"):
                self.test_actual_animation_module_places_the_chosen_player_counter_with_actor_rollback()

    def test_actual_animation_module_offers_one_servo_payment_after_two_committed_counters(self):
        game = self.session(76483002)
        source = self.add(game.engine, "Animation Module")
        self.lands(game, "Forest", 4)
        scales = self.add(game.engine, "Hardened Scales")
        creature = self.add(game.engine, "Grizzly Bears", ref="animation-countered-creature")
        creature.counters.update({"+1/+1": 1, "charge": 2})
        self.ready(game, source, scales)
        self.activate(game, source, "ab2", [creature.ref])
        self.assertEqual(["+1/+1", "charge"], self.offer_kind(game))
        self.choose_kind(game, "+1/+1")
        self.assertEqual({"+1/+1": 3, "charge": 2}, game.state.cards[creature.object_id].counters)
        self.assertEqual(1, self.trigger_count(game, source))
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        command = {"action_id": "choose", "pay": True}
        self.reject(game, "C", command)
        game = self.replay(game, load=True)
        paid = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertIsNone(self.resolve(game))
        servo, = (card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token)
        self.assertEqual(("Servo Token", "A"), (servo.printed_name, servo.controller))
        self.assertEqual(0, self.trigger_count(game, source))
        self.replay(game, load=True)

    def test_actual_animation_module_does_not_trigger_when_placement_is_prohibited(self):
        game = self.session(76483003)
        source = self.add(game.engine, "Animation Module")
        self.lands(game, "Forest", 3)
        prohibition = self.add(game.engine, "Solemnity", seat="B")
        creature = self.add(game.engine, "Grizzly Bears", ref="animation-guarded-creature")
        creature.counters["+1/+1"] = 1
        self.ready(game, source, prohibition)
        self.activate(game, source, "ab2", [creature.ref])
        self.assertEqual(["+1/+1"], self.offer_kind(game))
        self.choose_kind(game, "+1/+1")
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"+1/+1": 1}, game.state.cards[creature.object_id].counters)
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertFalse(any(card.is_token for card in game.state.cards.values()))
        self.replay(game, load=True)


_ARMAMENT_DRAGON_FIXTURE = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [
        {
            "oracle_id": "23c75386-8011-4ee4-97e2-eaafeb20b788",
            "name": "Armament Dragon",
            "mana_cost": "{3}{W}{B}{G}",
            "type_line": "Creature — Dragon",
            "oracle_text": (
                "Flying\nWhen this creature enters, distribute three +1/+1 counters among one, two, or "
                "three target creatures you control."
            ),
            "power": "3",
            "toughness": "4",
            "loyalty": None,
            "defense": None,
            "layout": "normal",
            "released_at": "2025-04-11",
            "colors": ["B", "G", "W"],
            "color_identity": ["B", "G", "W"],
            "keywords": ["Flying"],
            "produced_mana": [],
            "legalities": {
                "alchemy": "legal", "brawl": "legal", "commander": "legal",
                "competitivebrawl": "legal", "duel": "legal", "future": "legal",
                "gladiator": "legal", "historic": "legal", "legacy": "legal",
                "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "not_legal",
                "pioneer": "legal", "predh": "not_legal", "premodern": "not_legal",
                "standard": "legal", "standardbrawl": "legal", "timeless": "legal",
                "tlr": "not_legal", "vintage": "legal",
            },
            "faces": [],
            "cmc": 6.0,
        },
        {
            "oracle_id": "3765e8bb-e70d-4503-b8dc-1e684e434c18",
            "name": "Verdurous Gearhulk",
            "mana_cost": "{3}{G}{G}",
            "type_line": "Artifact Creature — Construct",
            "oracle_text": (
                "Trample\nWhen this creature enters, distribute four +1/+1 counters among any number of "
                "target creatures you control."
            ),
            "power": "4",
            "toughness": "4",
            "loyalty": None,
            "defense": None,
            "layout": "normal",
            "released_at": "2016-09-30",
            "colors": ["G"],
            "color_identity": ["G"],
            "keywords": ["Trample"],
            "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "legal", "commander": "legal",
                "competitivebrawl": "legal", "duel": "legal", "future": "not_legal",
                "gladiator": "legal", "historic": "legal", "legacy": "legal",
                "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal",
                "pioneer": "legal", "predh": "not_legal", "premodern": "not_legal",
                "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "legal",
                "tlr": "not_legal", "vintage": "legal",
            },
            "faces": [],
            "cmc": 5.0,
        },
        {
            "oracle_id": "c94332ac-982a-4c0f-85d4-43e950ac3069",
            "name": "Wurmskin Forger",
            "mana_cost": "{5}{G}{G}",
            "type_line": "Creature — Elf Warrior",
            "oracle_text": (
                "When this creature enters, distribute three +1/+1 counters among one, two, or three "
                "target creatures."
            ),
            "power": "2",
            "toughness": "2",
            "loyalty": None,
            "defense": None,
            "layout": "normal",
            "released_at": "2003-10-02",
            "colors": ["G"],
            "color_identity": ["G"],
            "keywords": [],
            "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
                "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
                "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal",
                "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "legal", "paupercommander": "legal", "penny": "legal",
                "pioneer": "not_legal", "predh": "legal", "premodern": "not_legal",
                "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "not_legal",
                "tlr": "not_legal", "vintage": "legal",
            },
            "faces": [],
            "cmc": 7.0,
        },
    ],
    "rulings": [
        {
            "oracle_id": "23c75386-8011-4ee4-97e2-eaafeb20b788",
            "published_at": "2025-04-04",
            "source": "wotc",
            "comment": (
                "If some of the creatures are illegal targets as Armament Dragon’s triggered ability "
                "resolves, the original distribution of counters still applies and the counters that "
                "would have been put on the illegal targets are lost."
            ),
        },
        {
            "oracle_id": "23c75386-8011-4ee4-97e2-eaafeb20b788",
            "published_at": "2025-04-04",
            "source": "wotc",
            "comment": (
                "You choose how many targets Armament Dragon’s triggered ability has and how the counters "
                "are distributed as you put the ability onto the stack. Each target must receive at least "
                "one counter."
            ),
        },
        {
            "oracle_id": "3765e8bb-e70d-4503-b8dc-1e684e434c18",
            "published_at": "2016-09-20",
            "source": "wotc",
            "comment": (
                "If one of the target creatures becomes an illegal target in response to Verdurous "
                "Gearhulk's triggered ability, the +1/+1 counters that would have been put on that "
                "creature are lost. They can't be put on another legal target."
            ),
        },
        {
            "oracle_id": "3765e8bb-e70d-4503-b8dc-1e684e434c18",
            "published_at": "2016-09-20",
            "source": "wotc",
            "comment": "Verdurous Gearhulk can be the target of its own triggered ability.",
        },
        {
            "oracle_id": "3765e8bb-e70d-4503-b8dc-1e684e434c18",
            "published_at": "2016-09-20",
            "source": "wotc",
            "comment": (
                "You choose how the counters will be distributed as you put Verdurous Gearhulk's "
                "triggered ability onto the stack. Each target creature must be assigned at least one "
                "counter."
            ),
        },
    ],
}


class ArmamentDragonCounterDistributionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import tempfile
        from pathlib import Path

        from common import ROOT
        from native_database_fixture import finish_native_database
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        root = Path(cls.temporary.name)
        support = json.loads((ROOT / "tests/fixtures/shared-card-records.json").read_bytes())["cards"]
        names = ("Isamaru, Hound of Konda", "Plains", "Swamp", "Forest", "Island",
                 "Grizzly Bears", "Unsummon", "Wind Drake", "Giant Spider")
        cards = [*_ARMAMENT_DRAGON_FIXTURE["cards"], *(support[name] for name in names)]
        fixture_path = root / "armament-dragon-cards.json"
        fixture_path.write_text(json.dumps({**_ARMAMENT_DRAGON_FIXTURE, "cards": cards}), encoding="utf-8")
        db_path = root / "armament-dragon.sqlite3"
        build_fixture_database([fixture_path], db_path)
        finish_native_database(cls, db_path, deck_name="Armament Dragon", land_count=99)

    def test_pinned_records_and_rulings_keep_the_two_other_recipient_scopes_closed(self):
        from scripts.build_test_database import _card_payload

        for expected in _ARMAMENT_DRAGON_FIXTURE["cards"]:
            with self.subTest(name=expected["name"]):
                record = self.db.lookup(expected["name"], fuzzy=False)
                self.assertEqual(expected, {**_card_payload(record), "faces": list(record.faces)})
                self.assertCountEqual(
                    [row for row in _ARMAMENT_DRAGON_FIXTURE["rulings"] if row["oracle_id"] == record.oracle_id],
                    [asdict(row) for row in self.db.rulings(record)],
                )
        for name in ("Verdurous Gearhulk", "Wurmskin Forger"):
            with self.subTest(excluded=name):
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertNotEqual("exact", ir.status)
                residual, = ir.material_residuals
                self.assertEqual(record.oracle_text.splitlines()[-1], residual.text)
                report, _ = register_card(self.db, self.registry, name)
                self.assertFalse(report["strict_capability_ready"], report)

    def test_entry_allocation_cannot_claim_an_unrelated_chapter_or_lose_its_event(self):
        from capability_registry_support import assert_program_authority
        from quorune.announced_counter_allocation import ANNOUNCED_COUNTER_CAPABILITY
        from quorune.rules.counter_target_set_shapes import counter_distribution_program_dependencies

        card = self.db.lookup("Armament Dragon")
        report, programs = register_card(self.db, self.registry, card.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        entry, = (p for p in programs.programs_for_oracle(card.oracle_id) if p.event == "permanent.enter.self")
        denied = assert_program_authority(
            self, self.registry, card, entry, ANNOUNCED_COUNTER_CAPABILITY,
            independent=("counter.producer.saga_lore",),
        )
        self.assertTrue(denied.faces[0].nodes[0].exact)
        self.assertIn("trigger.event.normalized_zone_change", counter_distribution_program_dependencies(entry))
        for event in ("saga.chapter.1", "saga.chapter.invalid", "permanent.enter.other", "activate"):
            with self.subTest(event=event), self.assertRaises(ValueError):
                counter_distribution_program_dependencies(replace(entry, event=event))

    def test_armament_dragon_compiles_exact_and_rejects_adjacent_boundaries(self) -> None:
        from quorune.announced_counter_allocation import ANNOUNCED_COUNTER_CAPABILITY, COUNTER_ALLOCATION_FIELD
        from quorune.compiler.counter_resolution_effect_templates import (
            counter_resolution_effect_template,
        )

        record = self.db.lookup("Armament Dragon", fuzzy=False)
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile=PROFILE,
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        face, = ir.faces
        flying, etb = face.nodes
        self.assertEqual(("Flying", "printed-keyword-list-v1"), (flying.text, flying.template_id))
        self.assertEqual(record.oracle_text.splitlines()[1], etb.text)
        self.assertIn(ANNOUNCED_COUNTER_CAPABILITY, etb.capability_dependencies)
        report, semantics = register_card(self.db, self.registry, record.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual("capability_closed", report["trust_basis"])
        program, = [p for p in semantics.programs_for_oracle(record.oracle_id)
                    if ANNOUNCED_COUNTER_CAPABILITY in p.capability_dependencies]
        self.assertEqual(("permanent.enter.self", "battlefield"), (program.event, program.active_zone))
        self.assertEqual({
            "groups": [{"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
                        "controller_relation": "you", "min": 1, "max": 3}],
            COUNTER_ALLOCATION_FIELD: {"schema_version": 1, "total": 3},
        }, program.target_schema)
        effect, = program.effects
        self.assertEqual(("place_counters_on_targets", "$targets", "+1/+1", 3),
                         (effect["op"], effect["cards"], effect["counter"], effect["maximum_targets"]))
        self.assertEqual({"kind": "announced_three_counter_target_allocation", "schema_version": 1}, effect["amount"])
        dependencies = tuple(dep for dep in program.capability_dependencies if dep != ANNOUNCED_COUNTER_CAPABILITY)
        missing = replace(program, capability_dependencies=dependencies,
                          capability_closure=self.registry.closure(dependencies, profile=PROFILE).to_dict())
        denied = bind_semantic_program_runtime(missing, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(denied["strict"])
        self.assertIn(f"capability:undeclared_runtime_dependency:{ANNOUNCED_COUNTER_CAPABILITY}", denied["blockers"])

        # Negative guards: non-permanent spell text and mismatched distribution grammars.
        exact_body = (
            "Distribute three +1/+1 counters among one, two, or three "
            "target creatures you control."
        )
        self.assertIsNone(
            counter_resolution_effect_template(
                exact_body,
                card_name="Armament Dragon",
                source_is_permanent=False,
                source_attachment_relation=None,
            )
        )
        for bad in (
            "Distribute four +1/+1 counters among any number of target creatures you control.",
            "Distribute three +1/+1 counters among one, two, or three target creatures.",
            "Distribute three +1/+1 counters among up to three target creatures you control.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(
                    counter_resolution_effect_template(
                        bad,
                        card_name="Armament Dragon",
                        source_is_permanent=True,
                        source_attachment_relation=None,
                    )
                )

    def entry_choice(self, seed):
        from quorune.announced_counter_allocation import COUNTER_ALLOCATION_FIELD
        from quorune.choice_forms import delegated_choice_fields

        session = self.session(seed)
        session.state.config.semantic_policy = "trusted_only"
        dragon = self.add(session.engine, "Armament Dragon", seat="A", zone="hand", ref="arm-dragon")
        first = self.add(session.engine, "Grizzly Bears", seat="A", ref="arm-first")
        second = self.add(session.engine, "Grizzly Bears", seat="A", ref="arm-second")
        foreign = self.add(session.engine, "Grizzly Bears", seat="C", ref="arm-foreign")
        bounce = self.add(session.engine, "Unsummon", seat="B", zone="hand", ref="arm-bounce")
        self.add(session.engine, "Island", seat="B")
        for index, land in enumerate(("Forest", "Swamp", "Plains", "Plains", "Plains", "Plains")):
            self.add(session.engine, land, ref=f"dragon-land-{index}")
        scenario.prepare_checkpoint(self, session, dragon, bounce)

        self.cast(session, "A", dragon)
        self.assertEqual("stack", session.state.cards[dragon.object_id].zone)
        self.assertEqual(0, self.trigger_count(session, dragon))
        decision = self.resolve(session)
        self.assertIsNotNone(decision)
        self.assertEqual(("semantic.target", ["A"]), (decision.kind, decision.actors))
        entered = session.state.cards[dragon.object_id]
        self.assertEqual("battlefield", entered.zone)
        self.assertIn("flying", session.engine._combat_keywords(entered))
        self.assertEqual(1, self.trigger_count(session, dragon))
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertIsNone(session.packet(viewer, full=True)["decision"])
        packet = session.packet("pilot:A", full=True)
        self.assertNotIn(bounce.ref, json.dumps(packet))
        offered = next(row for row in packet["decision"]["legal_actions"] if row["id"] == "choose")
        field = next(row for row in offered["form"]["fields"] if row["control"] == "targets")
        self.assertEqual({"schema_version": 1, "total": 3}, field["schema"][COUNTER_ALLOCATION_FIELD])
        group, = field["schema"]["groups"]
        self.assertEqual((1, 3), (group["min"], group["max"]))
        self.assertCountEqual([dragon.ref, first.ref, second.ref], group["legal_refs"])
        self.assertIn(COUNTER_ALLOCATION_FIELD, delegated_choice_fields(
            offered, decision_kind="semantic.target", context=packet["decision"]["ctx"],
        ))
        return session, dragon, first, second, foreign, bounce

    def announce(self, game, dragon, targets, shares):
        from quorune.announced_counter_allocation import ANNOUNCED_COUNTER_CONTEXT, COUNTER_ALLOCATION_FIELD

        refs = [card.ref for card in targets]
        command = {"action_id": "choose", "targets": refs,
                   "choices": {COUNTER_ALLOCATION_FIELD: dict(zip(refs, shares, strict=True))}}
        scenario.accepted_action(self, game.act, "pilot:A", command)
        trigger, = game.state.stack
        self.assertEqual(("triggered_ability", dragon.object_id, "A"),
                         (trigger.kind, trigger.source_object_id, trigger.controller))
        self.assertIs(trigger.context["targets_chosen_at_creation"], True)
        self.assertEqual({"schema_version": 1, "shares": list(shares)}, trigger.context[ANNOUNCED_COUNTER_CONTEXT])
        self.assertEqual("priority", game.state.pending_decision.kind)
        for card in targets:
            self.assertFalse(game.state.cards[card.object_id].counters)
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            public, = game.packet(viewer, full=True)["state"]["stack"]
            self.assertEqual((refs, list(shares)), (public["targets"], public["counter_shares"]))
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)

    def test_armament_dragon_announces_split_loses_illegal_share_and_replays(self) -> None:
        from quorune.announced_counter_allocation import COUNTER_ALLOCATION_FIELD
        from quorune.record import authoritative_state_hash

        session, dragon, first, second, foreign, bounce = self.entry_choice(76483101)
        before = authoritative_state_hash(session.state)
        for principal, targets, shares in (
            ("pilot:A", [], {}),
            ("pilot:B", [first.ref, second.ref], {first.ref: 2, second.ref: 1}),
            ("pilot:A", [first.ref, foreign.ref], {first.ref: 2, foreign.ref: 1}),
            ("pilot:A", ["dragon-land-0"], {"dragon-land-0": 3}),
            ("pilot:A", [first.ref, first.ref], {first.ref: 3}),
            ("pilot:A", [first.ref, second.ref], {first.ref: 3, second.ref: 0}),
            ("pilot:A", [first.ref, second.ref], {first.ref: 1, second.ref: 1}),
            ("pilot:A", [first.ref, second.ref], {first.ref: 2, second.ref: 2}),
            ("pilot:A", [first.ref, second.ref], {first.ref: True, second.ref: 2}),
            ("pilot:A", [first.ref, second.ref], {first.ref: 3}),
            ("pilot:A", [first.ref], {first.ref: 2, second.ref: 1}),
        ):
            result = session.act(principal, {"action_id": "choose", "targets": targets, COUNTER_ALLOCATION_FIELD: shares})
            self.assertFalse(result.ok, result.summary)
            self.assertEqual(before, authoritative_state_hash(session.state))
        assert_rejected_action_preserves_state_hash(self, session, "pilot:A",
                                                   {"action_id": "choose", "targets": [first.ref]})

        for kept in (1, 2):
            with self.subTest(kept=kept):
                resumed = self.replay(session, load=True)
                self.announce(resumed, dragon, (first, second), (kept, 3 - kept))
                self.cast(resumed, "B", bounce, [second.ref])
                self.resolve_top(resumed)
                resumed = self.replay(resumed, load=True)
                self.assertIsNone(self.resolve(resumed))
                self.assertEqual(kept, resumed.state.cards[first.object_id].counters["+1/+1"])
                self.assertEqual("hand", resumed.state.cards[second.object_id].zone)
                self.assertEqual(0, resumed.state.cards[second.object_id].counters.get("+1/+1", 0))
                self.assertFalse(resumed.state.cards[dragon.object_id].counters)
                self.replay(resumed, load=True)

    def test_every_positive_division_is_announced_before_resolution_and_replays(self):
        session, dragon, first, second, foreign, private = self.entry_choice(76483102)
        for targets, shares, expected in (
            ((dragon,), (3,), (3, 0, 0, 0)),
            ((second, first), (1, 2), (0, 2, 1, 0)),
            ((second, first), (2, 1), (0, 1, 2, 0)),
            ((first, dragon, second), (1, 1, 1), (1, 1, 1, 0)),
        ):
            with self.subTest(shares=shares):
                game = self.replay(session, load=True)
                self.announce(game, dragon, targets, shares)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(expected, tuple(game.state.cards[card.object_id].counters.get("+1/+1", 0)
                                                 for card in (dragon, first, second, foreign)))
                self.assertEqual((3 + expected[0], 4 + expected[0]), tuple(
                    game.engine._numeric_stat(dragon.object_id, stat) for stat in ("power", "toughness")))
                self.assertFalse(game.state.stack)
                self.assertEqual(0, self.trigger_count(game, dragon))
                restored = self.replay(game, load=True)
                for viewer in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
                    self.assertNotIn(private.ref, json.dumps(restored.packet(viewer, full=True)))

    def test_removing_the_source_only_loses_shares_announced_for_it(self):
        # CR 113.7a and 608.2b. The trigger survives its source. If the
        # source was the only target, the ability fails to resolve.
        session, dragon, first, second, _, bounce = self.entry_choice(76483103)
        for targets, shares, expected, countered in (
            ((first,), (3,), (3, 0), 0),
            ((first, dragon, second), (1, 1, 1), (1, 1), 0),
            ((dragon,), (3,), (0, 0), 1),
        ):
            with self.subTest(expected=expected):
                game = self.replay(session, load=True)
                self.announce(game, dragon, targets, shares)
                self.cast(game, "B", bounce, [dragon.ref])
                self.resolve_top(game)
                self.assertEqual("hand", game.state.cards[dragon.object_id].zone)
                self.assertEqual(1, self.trigger_count(game, dragon))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(expected, tuple(game.state.cards[card.object_id].counters.get("+1/+1", 0)
                                                 for card in (first, second)))
                self.assertFalse(game.state.cards[dragon.object_id].counters)
                self.assertEqual(countered, sum(
                    event.code == "stack.counter" and event.details.get("reason") == "all targets illegal on resolution"
                    for event in game.state.events))
                self.replay(game, load=True)

    def test_other_creatures_do_not_trigger_the_dragon_and_flying_limits_blocks(self):
        game = self.session(76483104)
        game.state.config.semantic_policy = "trusted_only"
        dragon = self.add(game.engine, "Armament Dragon", ref="attacking-dragon")
        dragon.acquired_control_turn_count = -1
        other = self.add(game.engine, "Grizzly Bears", zone="hand", ref="other-entrant")
        self.add(game.engine, "Plains")
        self.add(game.engine, "Forest")
        ground = self.add(game.engine, "Grizzly Bears", seat="B", ref="ground-blocker")
        flyer = self.add(game.engine, "Wind Drake", seat="B")
        reach = self.add(game.engine, "Giant Spider", seat="B")
        scenario.prepare_checkpoint(self, game, dragon)
        self.cast(game, "A", other)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[other.object_id].zone)
        self.assertFalse(game.state.cards[dragon.object_id].counters)
        self.assertEqual(0, self.trigger_count(game, dragon))
        self.attack(game, [(dragon, "B")])
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        blocks = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
        self.assertNotIn(ground.ref, blocks)
        self.assertEqual([dragon.ref], blocks[flyer.ref])
        self.assertEqual([dragon.ref], blocks[reach.ref])
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:B", {"action_id": "block", "blocks": {ground.ref: dragon.ref}})
        for blocker in (flyer, reach):
            with self.subTest(blocker=blocker.ref):
                resumed = self.replay(game, load=True)
                scenario.accepted_action(self, resumed.act, "pilot:B",
                                         {"action_id": "block", "blocks": {blocker.ref: dragon.ref}})
                self.assertEqual(dragon.object_id, resumed.state.cards[blocker.object_id].blocking)
                self.replay(resumed, load=True)
