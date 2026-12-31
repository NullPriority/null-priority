"""Artifact and token abilities at committed battlefield departures."""

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from fixture_db_support import write_fixture_card_subset
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import bound_native_database_setup, finish_bound_native_database
from quorune.oracle_ir import compile_oracle_card
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
import scenario_protocol_fixture as scenario
from scripts.build_test_database import build_fixture_database


class NamedArtifactTokenDepartureTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = bound_native_database_setup(
        filename="named-artifact-token-departure.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "named-artifact-token-departure-cards.json",
        ),
        deck_name="Named artifact token",
    )

    def test_weapons_manufacturing_creates_one_munition_and_its_departure_deals_two_after_replay(self):
        game = self.session(60363231)
        source = self.add(game.engine, "Weapons Manufacturing")
        artifact = self.add(game.engine, "Sol Ring", zone="hand")
        destroy = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        for card in (source, artifact, destroy):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 1})
        game.state.players["B"].mana_pool.update({"C": 1, "W": 1})
        self.checkpoint(game)

        self.cast_for(game, "A", artifact)
        self.assertIsNone(self.resolve(game))
        token, = (card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield")
        view = game.engine._effective_card_data(token)
        self.assertEqual(("Munitions", "A"), (token.printed_name, token.controller))
        self.assertEqual({"artifact"}, game.engine._type_parts(view["type_line"])[0])

        self.cast_for(game, "B", destroy, [token.ref])
        pending = self.resolve(game)
        self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
        self.assertFalse(any(card.object_id == token.object_id and card.zone == "battlefield"
                             for card in game.state.cards.values()))
        command = {"action_id": "choose", "targets": ["C"]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        game = self.replay(game, load=True)
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40, 40, 38, 40], [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)


class ControlledDepartureTokenTests(InheritedNativeFixture, unittest.TestCase):
    refinery = "Slagstone Refinery"
    rescuer = "Suki, Courageous Rescuer"

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        refinery_id = "a23c4378-9242-46a0-9f62-ca91f0baa428"
        common = {"layout": "normal", "loyalty": None, "defense": None, "faces": [], "keywords": []}
        legalities = {
            "brawl": "legal", "commander": "legal", "competitivebrawl": "legal", "duel": "legal",
            "gladiator": "legal", "historic": "legal", "legacy": "legal", "modern": "legal",
            "oathbreaker": "legal", "oldschool": "not_legal", "pauper": "not_legal",
            "paupercommander": "not_legal", "pioneer": "legal", "predh": "not_legal",
            "premodern": "not_legal", "timeless": "legal", "vintage": "legal",
        }
        cards = [
            {
                **common, "oracle_id": refinery_id, "name": cls.refinery, "type_line": "Artifact",
                "mana_cost": "{4}", "cmc": 4.0, "colors": [], "color_identity": [], "produced_mana": ["C"],
                "power": None, "toughness": None, "released_at": "2022-11-18",
                "legalities": {
                    **legalities, "alchemy": "not_legal", "future": "not_legal", "penny": "not_legal",
                    "standard": "not_legal", "standardbrawl": "not_legal", "tlr": "not_legal",
                },
                "oracle_text": (
                    "Whenever this artifact or another nontoken artifact you control is put into a graveyard from "
                    "the battlefield or is put into exile from the battlefield, create a tapped Powerstone token. "
                    "(It's an artifact with \"{T}: Add {C}. This mana can't be spent to cast a nonartifact spell.\")"
                ),
            },
            {
                **common, "oracle_id": "70ea1a9d-ec52-4c11-8c4d-0d957e5491ad", "name": cls.rescuer,
                "type_line": "Legendary Creature — Human Warrior Ally", "mana_cost": "{1}{W}{W}", "cmc": 3.0,
                "power": "2", "toughness": "4", "released_at": "2025-11-21",
                "colors": ["W"], "color_identity": ["W"], "produced_mana": [],
                "legalities": {
                    **legalities, "alchemy": "legal", "future": "legal", "penny": "legal",
                    "standard": "legal", "standardbrawl": "legal", "tlr": "legal",
                },
                "oracle_text": (
                    "Other creatures you control get +1/+0.\nWhenever another permanent you control leaves the "
                    "battlefield during your turn, create a 1/1 white Ally creature token. This ability triggers "
                    "only once each turn."
                ),
            },
        ]
        ruling = {"oracle_id": refinery_id, "published_at": "2022-10-14", "source": "wotc"}
        rulings = [
            {
                **ruling, "comment": (
                    "Although all the cards in The Brothers' War that create Powerstone tokens create a tapped "
                    "Powerstone token, entering the battlefield tapped isn't part of the token's definition. "
                    "Notably, if you create a token that is a copy of a Powerstone token, the token copy won't "
                    "enter the battlefield tapped."
                ),
            },
            {
                **ruling, "comment": (
                    "If Slagstone Refinery is put into a graveyard from the battlefield or exiled from the "
                    "battlefield at the same time that one or more other nontoken artifacts controlled by the "
                    "same player are put into a graveyard from the battlefield and/or exiled from the "
                    "battlefield, its triggered ability will trigger once for each of them plus once for itself."
                ),
            },
            {
                **ruling, "comment": (
                    "Powerstone tokens are a kind of predefined token. Each one has the artifact subtype "
                    "\"Powerstone\" and the ability \"{T}: Add {C}. This mana can't be spent to cast a nonartifact "
                    "spell.\""
                ),
            },
            {
                **ruling, "comment": (
                    "You can use the {C} added by a Powerstone token on anything that isn't a nonartifact spell. "
                    "This includes paying costs to activate abilities of both artifact and nonartifact "
                    "permanents, paying ward costs, and so on."
                ),
            },
        ]
        payload = {
            "schema_version": 1, "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": cards, "rulings": rulings,
        }
        file = folder / "controlled-departures.json"
        file.write_text(json.dumps(payload), encoding="utf-8")
        support = {
            "activation-restriction-material": {"Boomerang", "Cloudshift", "Memnite"},
            "graveyard-exile-replacement": {"Act of Treason", "Akroma's Vengeance", "Island", "Mountain",
                                            "Plains", "Rest in Peace", "Sol Ring"},
            "type-replacement-grant": {"One with the Stars", "Short Sword", "Twiddle"},
            "static-land-animation": {"Karn's Touch"},
            "commander-cast-quantity": {"Echo Storm", "Mind Stone"},
            "additional-conditional-modifier": {"Azure Mage"},
            "coppercoat-vanguard": {"Coppercoat Vanguard"},
        }
        sources = [write_fixture_card_subset(fixtures, folder, stem + "-cards.json", names)
                   for stem, names in support.items()]
        database = folder / "controlled-departures.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", file, *sources], database)
        finish_bound_native_database(cls, database, deck_name="Controlled departure tokens")

    def scene(self, seed, *, plains=0, islands=0, mountains=0):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        self.add(game.engine, "Grizzly Bears", zone="hand", ref="departure-private")
        for land, count in (("Plains", plains), ("Island", islands), ("Mountain", mountains)):
            for i in range(count):
                self.add(game.engine, land, ref=f"departure-{land}-{i}")
        return game

    def checked_load(self, game):
        game = self.replay(game, load=True)
        self.assertIn("departure-private", json.dumps(game.packet("pilot:A", full=True)))
        for observer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn("departure-private", json.dumps(game.packet(observer, full=True)))
        return game

    def tokens(self, game):
        return [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token]

    def stats(self, game, card):
        return tuple(game.engine._numeric_stat(card.object_id, key) for key in ("power", "toughness"))

    def abilities(self, game, source):
        self.priority(game, "A")
        return [row["id"] for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                if row["id"].startswith(f"activate:{source.ref}:")]

    def test_restricted_token_requires_both_definition_and_mana_authorities(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.token_creation_capability_shapes import token_definition_payload_dependencies
        from test_controller_creature_keyword_absence import register_card

        report, registry = register_card(self.db, self.registry, self.refinery)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = (p for p in registry.programs_for_oracle(report["oracle_id"]) if p.event == "permanent.leave")
        options = dict(capability_registry=self.registry, profile="commander_review")
        bound = bind_semantic_program_runtime(program, **options)
        self.assertTrue(bound["strict"], bound["blockers"])
        for removed in ("token.creation.fixed_definition", "mana.activated.restricted_fixed_output"):
            with self.subTest(removed=removed):
                self.assertIn(removed, bound["required_registered_capabilities"])
                self.assertIn(removed, program.capability_dependencies)
                remaining = tuple(c for c in program.capability_dependencies if c != removed)
                closure = self.registry.closure(remaining, profile="commander_review")
                self.assertTrue(closure.trusted, closure.blockers)
                changed = replace(program, capability_dependencies=remaining, capability_closure=closure.to_dict())
                rejected = bind_semantic_program_runtime(changed, **options)
                self.assertFalse(rejected["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + removed, rejected["blockers"])
        effect, = program.effects
        for field, replacement in (("activated_ability_profile", None), ("type_line", "Token Artifact")):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "Unrepresented predefined token"):
                characteristics = {**effect["characteristics"], field: replacement}
                token_definition_payload_dependencies({**effect, "characteristics": characteristics})

    def test_printed_departures_bind_fixed_tokens_and_reject_adjacent_clauses(self):
        cases = (
            (self.refinery, "trigger.event.normalized_zone_change", "Powerstone Token", (
                ("nontoken artifact you control", "nontoken artifact you own"),
                ("exile from the battlefield", "exile from your graveyard"),
                ("Powerstone token.", "Powerstone token. Rewrite history."),
            )),
            (self.rescuer, "trigger.usage.departure_incarnation", "Ally Token", (
                ("permanent you control", "permanent you own"),
                ("during your turn", "during your second combat"),
                ("only once each turn", "only twice each turn"),
            )),
        )
        for name, dependency, token, mutations in cases:
            with self.subTest(source=name):
                card = self.db.lookup(name)
                ir = self.assert_shared_capability_required(card.oracle_id, dependency)
                self.assertEqual((), ir.material_residuals)
                trigger, = (node for node in ir.faces[0].nodes if node.event == "permanent.leave")
                self.assertEqual("battlefield", trigger.active_zone)
                self.assertIn("current_ability_fragment_required", trigger.runtime_coverage)
                self.assertNotIn("one_or_more_event_batch", trigger.runtime_coverage)
                self.assertIsNone(trigger.target_schema)
                self.assertLessEqual({"trigger.event.normalized_zone_change", "trigger.placement.apnap",
                                      "token.creation.fixed_definition"}, set(trigger.capability_closure))
                effect, = trigger.effects
                self.assertEqual(("create_token", "$controller", token, 1, name == self.refinery),
                                 (effect["op"], effect["controller"], effect["name"], effect["quantity"],
                                  effect.get("tapped", False)))
                if name == self.refinery:
                    self.assertIsNone(trigger.trigger_limit)
                    self.assertEqual("tap_colorless_restricted_v1", effect["characteristics"]["activated_ability_profile"])
                    self.assertEqual(4, len(self.db.rulings(card)))
                else:
                    self.assertEqual({"schema_version": 2, "kind": "once_per_turn", "source_scope": "event_incarnation"},
                                     trigger.trigger_limit)
                    self.assertIn("trigger.event.qualified_zone_change", trigger.capability_dependencies)
                    self.assertIn("trigger.usage.once_per_turn", trigger.capability_dependencies)
                for before, after in mutations:
                    self.assertIn(before, card.oracle_text)
                    changed = replace(card, oracle_text=card.oracle_text.replace(before, after))
                    denied = compile_oracle_card(changed, capability_registry=self.registry,
                                                 capability_profile="commander_review")
                    self.assertTrue(denied.material_residuals, after)

    def test_simultaneous_departures_distinguish_each_source_from_other_artifact_tokens(self):
        game = self.scene(60371001, plains=9, islands=2)
        source = self.add(game.engine, self.refinery)
        rescuer = self.add(game.engine, self.rescuer, ref="rescuer")
        artifact = self.add(game.engine, "Memnite")
        body = self.add(game.engine, "Grizzly Bears")
        foreign = self.add(game.engine, "Sol Ring", seat="B")
        copy = self.add(game.engine, "Echo Storm", zone="hand")
        wipe = self.add(game.engine, "Akroma's Vengeance", zone="hand")
        scenario.prepare_checkpoint(self, game, source, rescuer, copy)
        self.cast(game, "A", copy, [source.ref])
        self.assertIsNone(self.resolve(game))
        duplicate, = self.tokens(game)
        self.assertEqual(self.refinery, game.engine._effective_card_data(duplicate)["name"])
        identities = {c.ref: c.logical_object_id for c in (source, duplicate, artifact, body, rescuer)}
        self.cast(game, "A", wipe)
        decision = self.resolve(game)
        self.assertEqual(("trigger.order", ["A"]), (decision.kind, decision.actors))
        refs = [row["id"] for row in decision.payload_by_actor["A"]["triggers"]]
        self.assertEqual(6, len(refs))
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:A", {"action_id": "order", "triggers": [refs[0]] * len(refs)},
        )
        game = self.checked_load(game)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "triggers": refs[::-1]})
        self.assertEqual(refs[::-1], [item.ref for item in game.state.stack])
        for item in game.state.stack:
            context = item.context
            self.assertEqual(("permanent.leave", "A", "A", "graveyard", identities[context["card"]]),
                             (context["event"], item.controller, context["previous_controller"], context["to"],
                              context["card_object_identity"]))
        self.assertCountEqual(
            [(source.object_id, source.ref), (source.object_id, artifact.ref),
             (duplicate.object_id, duplicate.ref), (duplicate.object_id, source.ref), (duplicate.object_id, artifact.ref)],
            [(item.source_object_id, item.context["card"]) for item in game.state.stack
             if item.source_object_id != rescuer.object_id],
        )
        ally, = (item for item in game.state.stack if item.source_object_id == rescuer.object_id)
        self.assertNotEqual(rescuer.ref, ally.context["card"])
        self.assertEqual(identities[rescuer.ref], ally.context["event_source_trigger_usage"]["logical_object_id"])
        self.assertTrue(all(game.state.cards[c.object_id].zone == "graveyard"
                            for c in (source, rescuer, body, artifact, foreign)))
        self.assertFalse(self.tokens(game))
        self.assertIsNone(self.resolve(game))
        game = self.checked_load(game)
        self.assertCountEqual([("Powerstone Token", True, "A")] * 5 + [("Ally Token", False, "A")],
                              [(c.printed_name, c.tapped, c.controller) for c in self.tokens(game)])
        ally, = (card for card in self.tokens(game) if card.printed_name == "Ally Token")
        self.assertEqual((1, 1), self.stats(game, ally))

    def test_actual_destination_previous_type_and_control_govern_artifact_departure(self):
        cases = (
            ("borrowed", "B", ("Act of Treason",), "Disenchant", "graveyard", True),
            ("foreign", "B", (), "Disenchant", "graveyard", False),
            ("replaced", "A", (), "Disenchant", "exile", True),
            ("blink", "A", (), "Cloudshift", "exile", True),
            ("bounce", "A", (), "Unsummon", "hand", False),
            ("lost-other", "A", ("One with the Stars",), "Disenchant", "graveyard", False),
            ("lost-source", "A", ("Karn's Touch", "One with the Stars"), "Disenchant", "graveyard", True),
        )
        for i, (case, owner, setup, spell, destination, qualifies) in enumerate(cases):
            with self.subTest(case=case):
                game = self.scene(60371010 + i, islands=3, plains=6, mountains=1)
                source = self.add(game.engine, self.refinery)
                subject = source if case == "lost-source" else self.add(game.engine, "Memnite", seat=owner)
                original = subject.logical_object_id
                spells = [self.add(game.engine, name, zone="hand") for name in setup]
                removal = self.add(game.engine, spell, zone="hand")
                if case == "replaced":
                    self.assert_closed(game, self.add(game.engine, "Rest in Peace"))
                scenario.prepare_checkpoint(self, game, source, removal)
                for action in spells:
                    self.cast(game, "A", action, [subject.ref])
                    self.assertIsNone(self.resolve(game))
                live = game.state.cards[subject.object_id]
                self.assertEqual("B" if case == "foreign" else "A", live.controller)
                self.assertEqual(not case.startswith("lost-"), "artifact" in game.engine._effective_type_parts(live)[0])
                self.cast(game, "A", removal, [live.ref])
                self.resolve_top(game)
                self.assertEqual(int(qualifies), self.trigger_count(game, source))
                current = game.state.cards[subject.object_id]
                self.assertEqual("battlefield" if case == "blink" else destination, current.zone)
                self.assertNotEqual(original, current.logical_object_id)
                if qualifies:
                    trigger, = game.state.stack
                    self.assertEqual(("battlefield", destination, "A", original),
                                     tuple(trigger.context[k] for k in ("from", "to", "previous_controller",
                                                                       "card_object_identity")))
                self.assertIsNone(self.resolve(game))
                self.assertEqual([("A", "Powerstone Token", True)] * int(qualifies),
                                 [(c.controller, c.printed_name, c.tapped) for c in self.tokens(game)])
                self.checked_load(game)

    def test_powerstone_enters_tapped_but_its_copy_does_not_and_mana_keeps_its_restriction(self):
        for i, (purpose, remaining) in enumerate((("spell", 1), ("ward", 1), ("equip", 0), ("draw", 3))):
            with self.subTest(purpose=purpose):
                # Disenchant uses W and one Island. Echo Storm costs five and Twiddle costs one.
                copying = purpose in {"spell", "ward"}
                game = self.scene(60371020 + i, plains=1, islands=(6 if copying else 2) + remaining)
                source = self.add(game.engine, self.refinery)
                destroy = self.add(game.engine, "Disenchant", zone="hand")
                change = self.add(game.engine, "Echo Storm" if copying else "Twiddle", zone="hand")
                if purpose == "spell":
                    permitted = self.add(game.engine, "Mind Stone", zone="hand")
                    forbidden = self.add(game.engine, "Azure Mage", zone="hand")
                elif purpose == "ward":
                    self.add(game.engine, "Coppercoat Vanguard", seat="B")
                    warded = self.add(game.engine, self.rescuer, seat="B", ref="warded-rescuer")
                    bounce = self.add(game.engine, "Unsummon", zone="hand")
                elif purpose == "equip":
                    equipment = self.add(game.engine, "Short Sword")
                    target = self.add(game.engine, "Grizzly Bears")
                else:
                    mage = self.add(game.engine, "Azure Mage")
                scenario.prepare_checkpoint(self, game, source, destroy, change)
                self.cast(game, "A", destroy, [source.ref])
                self.assertIsNone(self.resolve(game))
                original, = self.tokens(game)
                self.assertTrue(original.tapped)
                self.assertFalse(self.abilities(game, original))
                self.assertEqual("Token Artifact — Powerstone", game.engine._copyable_characteristics(original)["type_line"])
                self.assertEqual(({"artifact"}, {"powerstone"}),
                                 tuple(map(set, game.engine._effective_type_parts(original)[:2])))
                assert_rejected_action_preserves_state_hash(
                    self, game, "pilot:A", {"action_id": f"activate:{original.ref}:ab1", "pay": "auto"},
                )
                self.cast(game, "A", change, [original.ref])
                if copying:
                    self.assertIsNone(self.resolve(game))
                    stone, = (c for c in self.tokens(game) if c.object_id != original.object_id)
                    self.assertTrue(game.state.cards[original.object_id].tapped)
                    self.assertEqual("Powerstone Token", game.engine._effective_card_data(stone)["name"])
                else:
                    self.assertEqual("semantic.choice", self.resolve(game).kind)
                    scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "untap"})
                    self.assertIsNone(self.resolve(game))
                    stone = game.state.cards[original.object_id]
                self.assertFalse(stone.tapped)
                activate, = self.abilities(game, stone)
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": activate, "pay": "auto"})
                self.assertTrue(game.state.cards[stone.object_id].tapped)
                self.assertEqual(1, game.state.players["A"].mana_pool["C"])
                restricted = game.state.players["A"].stats["restricted_mana"]
                self.assertEqual(1, restricted["nonartifact_spell_prohibited"]["C"])
                game = self.checked_load(game)
                if purpose == "spell":
                    self.priority(game, "A")
                    legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    self.assertNotIn("cast:" + forbidden.ref, {row["id"] for row in legal})
                    assert_rejected_action_preserves_state_hash(
                        self, game, "pilot:A", {"action_id": "cast:" + forbidden.ref, "pay": "auto"},
                    )
                    self.cast(game, "A", permitted)
                    item, = game.state.stack
                    self.assertEqual(1, item.mana_spent_counts.count_for(game.state.cards[permitted.object_id], "C"))
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("battlefield", game.state.cards[permitted.object_id].zone)
                elif purpose == "ward":
                    self.cast(game, "A", bounce, [warded.ref])
                    choice = self.resolve(game)
                    self.assertEqual(("semantic.choice", ["A"]), (choice.kind, choice.actors))
                    self.assertTrue(choice.payload_by_actor["A"]["payable"])
                    scenario.accepted_action(self, game.act, "pilot:A",
                                             {"action_id": "choose", "pay": True, "plan": "auto"})
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("hand", game.state.cards[warded.object_id].zone)
                elif purpose == "equip":
                    action, = self.abilities(game, equipment)
                    scenario.accepted_action(self, game.act, "pilot:A",
                                             {"action_id": action, "targets": [target.ref], "pay": "auto"})
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(target.object_id, game.state.cards[equipment.object_id].attached_to)
                else:
                    action, = self.abilities(game, mage)
                    hand = set(game.state.players["A"].zones["hand"])
                    scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action, "pay": "auto"})
                    self.assertIsNone(self.resolve(game))
                    drawn, = set(game.state.players["A"].zones["hand"]) - hand
                    for observer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                        self.assertNotIn(game.state.cards[drawn].ref, json.dumps(game.packet(observer, full=True)))
                self.assertEqual(0, game.state.players["A"].mana_pool["C"])
                self.checked_load(game)

    def test_departing_permanent_and_observer_use_control_before_the_move_on_the_active_turn(self):
        cases = (
            ("A", "B", None, False),  # foreign permanent
            ("B", "B", None, False),  # the controller's opponent is active
            ("A", "B", "subject", True),
            ("B", "A", "source", True),
        )
        for i, (observer, owner, borrow, expected) in enumerate(cases):
            with self.subTest(observer=observer, owner=owner, borrowed=borrow):
                game = self.scene(60371030 + i, islands=4, mountains=1)
                source = self.add(game.engine, self.rescuer, seat=observer, ref="rescuer")
                subject = self.add(game.engine, "Memnite", seat=owner)
                take = self.add(game.engine, "Act of Treason", zone="hand") if borrow else None
                bounce = self.add(game.engine, "Boomerang", zone="hand")
                scenario.prepare_checkpoint(self, game, source, bounce)
                if take:
                    self.cast(game, "A", take, [source.ref if borrow == "source" else subject.ref])
                    self.assertIsNone(self.resolve(game))
                self.assertEqual((2, 4), self.stats(game, source))
                self.assertEqual((2 if borrow or owner == observer else 1, 1), self.stats(game, subject))
                self.cast(game, "A", bounce, [subject.ref])
                self.resolve_top(game)
                self.assertIn(subject.object_id, game.state.players[owner].zones["hand"])
                self.assertEqual(int(expected), self.trigger_count(game, source))
                if expected:
                    trigger, = game.state.stack
                    self.assertEqual(("A", "A", "hand"),
                                     (trigger.controller, trigger.context["previous_controller"], trigger.context["to"]))
                self.assertIsNone(self.resolve(game))
                self.assertEqual([("Ally Token", "A", (2, 1))] * int(expected),
                                 [(c.printed_name, c.controller, self.stats(game, c)) for c in self.tokens(game)])
                self.checked_load(game)

    def test_usage_claims_at_trigger_time_and_refreshes_on_reentry_and_next_turn(self):
        from optional_result_followup_fixture import OptionalResultFollowupFixture

        game = self.scene(60371040, islands=4, plains=3)
        source = self.add(game.engine, self.rescuer, ref="rescuer")
        own = self.add(game.engine, "Grizzly Bears", ref="own")
        foreign = self.add(game.engine, "Grizzly Bears", ref="foreign", seat="B")
        stone = self.add(game.engine, "Mind Stone")
        land = self.add(game.engine, "Forest", ref="departing-land")
        bounce = self.add(game.engine, "Boomerang", zone="hand")
        blink = [self.add(game.engine, "Cloudshift", zone="hand", ref=f"blink-{i}") for i in range(2)]
        return_body, return_token = [self.add(game.engine, "Unsummon", zone="hand", ref=f"return-{i}") for i in range(2)]
        scenario.prepare_checkpoint(self, game, source, bounce, blink[0], return_body)
        self.assertEqual(((2, 4), (3, 2), (2, 2)), tuple(self.stats(game, c) for c in (source, own, foreign)))
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:A", {"action_id": "cast:" + blink[0].ref, "targets": [foreign.ref], "pay": "auto"},
        )
        # The source's own departure is excluded even with an unused quota.
        self.cast(game, "A", blink[0], [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertFalse(self.tokens(game))
        current = game.state.cards[source.object_id]
        first_identity = current.logical_object_id
        self.cast(game, "A", bounce, [land.ref])
        self.resolve_top(game)
        pending, = game.state.stack
        self.assertEqual((land.ref, first_identity),
                         (pending.context["card"], pending.context["event_source_trigger_usage"]["logical_object_id"]))
        game = self.checked_load(game)
        self.cast(game, "A", return_body, [own.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[own.object_id].zone)
        self.assertEqual([pending.ref], [item.ref for item in game.state.stack])
        self.cast(game, "A", blink[1], [game.state.cards[source.object_id].ref])
        self.resolve_top(game)
        second_identity = game.state.cards[source.object_id].logical_object_id
        self.assertNotEqual(first_identity, second_identity)
        self.assertEqual([pending.ref], [item.ref for item in game.state.stack])
        self.assertIsNone(self.resolve(game))
        ally, = self.tokens(game)
        self.assertEqual(("Ally Token", "A", False, (2, 1)),
                         (ally.printed_name, ally.controller, ally.tapped, self.stats(game, ally)))
        data = game.engine._copyable_characteristics(ally)
        self.assertEqual(("Token Creature — Ally", ["W"], "1", "1"),
                         (data["type_line"], list(data["colors"]), str(data["power"]), str(data["toughness"])))
        self.assertEqual(({"creature"}, {"ally"}), tuple(map(set, game.engine._effective_type_parts(ally)[:2])))
        self.cast(game, "A", return_token, [ally.ref])
        self.resolve_top(game)
        second, = game.state.stack
        self.assertEqual((True, ally.ref, second_identity),
                         (second.context["token"], second.context["card"],
                          second.context["event_source_trigger_usage"]["logical_object_id"]))
        self.assertFalse(self.tokens(game))
        game = self.checked_load(game)
        self.assertIsNone(self.resolve(game))
        replacement, = self.tokens(game)
        self.assertNotEqual(ally.object_id, replacement.object_id)
        for _ in range(4):
            OptionalResultFollowupFixture.finish_turn(self, game)
        self.assertEqual("A", game.state.active_player)
        self.assertEqual(second_identity, game.state.cards[source.object_id].logical_object_id)
        sacrifice = f"activate:{stone.ref}:ab2"
        self.assertIn(sacrifice, self.abilities(game, stone))
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": sacrifice, "pay": "auto"})
        self.assertEqual("graveyard", game.state.cards[stone.object_id].zone)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertEqual([("Ally Token", (2, 1))] * 2,
                         [(c.printed_name, self.stats(game, c)) for c in self.tokens(game)])
        self.replay(game, load=True)
