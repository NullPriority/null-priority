"""A source attack counts committed distinct discarding players."""
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.experience_results import EXPERIENCE_CAPABILITY
from scripts.build_test_database import build_fixture_database


CARD = "Azula, Ruthless Firebender"
FIXTURE = ROOT / "tests/fixtures/discarding-player-experience-cards.json"


class ControllerExperienceCharacteristicTests(InheritedNativeFixture, unittest.TestCase):
    SOURCE = "Signal Scout"
    TEAM = "Cohort Instructor"
    LESSON = "Small Breakthrough"
    BORROW = "Borrowing Study"
    WEAVER = "Sigil Warden"
    HUNTER = "Harbor Marksman"
    PRISM = "Prism Lecturer"
    EQUAL = "Balanced Demonstration"
    ANNOUNCED = "Lengthened Demonstration"
    REMOVE = "Sudden Culling"
    BLINK = "Passage Through Glare"
    CAPTAIN = "Veil Captain"
    SCION = "Tide Envoy"
    SPAWN = "Cliff Envoy"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        directory = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        prototype = base["cards"][0]

        def row(number, name, types, cost, text):
            return {**prototype, "oracle_id": f"00000000-0000-4000-8000-{number:012d}", "name": name,
                    "type_line": types, "mana_cost": cost, "cmc": 1, "oracle_text": text,
                    "power": "2" if types.startswith("Creature") else None,
                    "toughness": "3" if types.startswith("Creature") else None, "keywords": []}

        fixture = directory / "experience-characteristics.json"
        authored = [
            row(98811, cls.SOURCE, "Creature — Scout", "{W}",
                "This creature gets +1/+1 for each experience counter you have."),
            row(98812, cls.TEAM, "Creature — Advisor", "{W}",
                "Creatures you control get +1/+0 for each experience counter you have."),
            row(98813, cls.LESSON, "Instant", "{W}", "You get an experience counter."),
            row(98814, cls.BORROW, "Instant", "{U}", "Gain control of target creature until end of turn."),
            row(98815, cls.WEAVER, "Creature — Advisor", "{W}", 'Vigilance\n'
                '{1}{W}{B}: Create a white and black Shade enchantment creature token. It has '
                '"This creature\'s power and toughness are each equal to the number of experience counters you have."'),
            row(98816, cls.HUNTER, "Creature — Scout", "{W}", "Vigilance\n{T}: This creature deals 1 damage to target creature "
                "you don't control. When that creature dies this turn, you get an experience counter."),
            row(98817, cls.PRISM, "Creature — Wizard", "{U}", "Vigilance\nWhenever you cast an instant or sorcery spell "
                "with mana value greater than the number of experience counters you have, you get an experience counter.\n"
                "Instant and sorcery spells you cast cost {1} less to cast for each experience counter you have."),
            {**row(98818, cls.EQUAL, "Instant", "{1}{U}", "Draw a card."), "cmc": 2},
            row(98819, cls.ANNOUNCED, "Instant", "{X}{U}", "Draw a card."),
            row(98820, cls.REMOVE, "Instant", "{W}", "Destroy target creature."),
            row(98821, cls.BLINK, "Instant", "{W}", "Exile target creature or enchantment, then return it "
                "to the battlefield under its owner's control."),
            row(98822, cls.CAPTAIN, "Creature — Scout", "{W}", "Vigilance\n"
                "{W}{U}{B}{R}{G}: Creatures you control get +X/+X until end of turn, where X is the number of "
                "experience counters you have. Scions and Spawns you control gain indestructible and annihilator 1 "
                "until end of turn."),
            row(98823, cls.SCION, "Creature — Eldrazi Scion", "{W}", ""),
            row(98824, cls.SPAWN, "Creature — Eldrazi Spawn", "{W}", ""),
        ]
        fixture.write_text(json.dumps({**base, "cards": [*base["cards"][:2], *authored], "rulings": []}), encoding="utf-8")
        database = directory / "experience-characteristics.sqlite3"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Original experience characteristics", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_live_experience_uses_current_controller_and_ordinary_layer_order_with_replay(self):
        game = self.session(919110)
        source = self.add(game.engine, self.SOURCE)
        team = self.add(game.engine, self.TEAM, seat="B")
        lesson = self.add(game.engine, self.LESSON, zone="hand")
        borrow = self.add(game.engine, self.BORROW, seat="B", zone="hand")
        game.state.players["A"].counters["experience"] = 2
        game.state.players["B"].counters["experience"] = 4
        game.state.players["B"].mana_pool["U"] = 1
        self.prepare(game, mana={"W": 1})
        for card in (source, team, lesson, borrow):
            self.assert_closed(game, card)
        self.checkpoint(game)

        def stats(card):
            return tuple(game.engine._numeric_stat(card.object_id, name) for name in ("power", "toughness"))

        self.assertEqual((4, 5), stats(source), "source experience must apply only the current controller's amount")
        self.assertEqual((6, 3), stats(team), "the creature team modifier never changes toughness")
        self.cast(game, "A", lesson)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((5, 6), stats(source))
        game = self.replay(game, load=True)
        self.cast(game, "B", borrow, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("B", game.state.cards[source.object_id].controller)
        self.assertEqual((10, 7), stats(source), "both live effects must read the current controller after transfer")
        self.replay(game, load=True)

    def test_experience_stat_shapes_and_capability_withdrawal_preserve_fail_closed_boundary(self):
        from _quorune_rules_native import experience_stat_delta
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.semantic_runtime.experience_characteristics import (
            CAPABILITY, SELF, ExperienceCharacteristicsHandler, experience_static_descriptor,
        )
        from quorune.semantic_runtime.context import SemanticNodeError

        self.assertEqual((3, 0), experience_stat_delta(3, 1, 0))
        self.assertEqual((3, 3), experience_stat_delta(3, 1, 1))
        self.assertIsNone(experience_stat_delta(-1, 1, 1))
        self.assertIsNone(experience_stat_delta(3, 0, 1))
        shape = experience_static_descriptor(SELF)
        handler = ExperienceCharacteristicsHandler()
        for invalid in ({"schema_version": True}, {"scope": "all_permanents"}, {"counter": "poison"}):
            with self.assertRaises(SemanticNodeError):
                handler.validate({**shape, **invalid})

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        row, = [value for value in raw["capabilities"] if value["id"] == CAPABILITY]
        row.update(status="blocked", blockers=["withdrawn scoped experience proof"])
        withdrawn = CapabilityRegistry(raw)
        withdrawn.mark_evidence_verified(self.registry.evidence_fingerprint)
        record = self.db.lookup(self.SOURCE, fuzzy=False)
        exact = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        missing = compile_oracle_card(record, capability_registry=withdrawn, capability_profile="commander_review")
        self.assertEqual("exact", exact.status, exact.material_residuals)
        self.assertNotEqual("exact", missing.status)

    def test_native_experience_modifier_omission_is_killed_by_original_runtime_witness(self):
        import _quorune_rules_native as native

        with patch.object(native, "experience_stat_delta", return_value=(0, 0)):
            with self.assertRaisesRegex(AssertionError, "source experience must apply"):
                self.test_live_experience_uses_current_controller_and_ordinary_layer_order_with_replay()

    def _activate(self, game, source, *, target=None):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (action for action in actions if action["id"].startswith(f"activate:{source.ref}:"))
        payload = {"action_id": offer["id"], "pay": "auto"}
        if target is not None:
            payload["targets"] = [target.ref]
        self._reject_unchanged(game, "D", payload)
        result = game.act("pilot:A", payload)
        self.assertTrue(result.ok, result.summary)

    def _reject_unchanged(self, game, actor, payload):
        before = authoritative_state_hash(game.state)
        result = game.act(f"pilot:{actor}", payload)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def _stats(self, game, card):
        return tuple(game.engine._numeric_stat(card.object_id, name) for name in ("power", "toughness"))

    def test_experience_token_retains_live_definition_after_source_departure_and_controller_change(self):
        game = self.session(919120)
        weaver = self.add(game.engine, self.WEAVER)
        self.add(game.engine, "Generic Bound Plains", ref="removal-mana")
        removal = self.add(game.engine, self.REMOVE, zone="hand")
        borrow = self.add(game.engine, self.BORROW, seat="B", zone="hand")
        game.state.players["A"].counters["experience"] = 2
        game.state.players["B"].counters["experience"] = 4
        game.state.players["B"].mana_pool["U"] = 1
        self.prepare(game, mana={"W": 2, "B": 1, "C": 1})
        self.assert_closed(game, weaver)
        self.checkpoint(game)
        self._activate(game, weaver)
        self.assertIsNone(self.resolve(game))
        token, = (card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield")
        self.assertEqual((2, 2), self._stats(game, token), "the token must keep its intrinsic experience definition")
        self.assertTrue(token.printed_name.startswith("Shade"))
        self.cast(game, "A", removal, [weaver.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[weaver.object_id].zone)
        self.cast(game, "B", borrow, [token.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("B", game.state.cards[token.object_id].controller)
        self.assertEqual((4, 4), self._stats(game, token), "an existing token must read its new controller's experience")
        self.replay(game, load=True)

    def test_paid_damage_watches_only_the_original_creature_after_source_leaves(self):
        for reenter in (False, True):
            self._watched_death_case(reenter)

    def _watched_death_case(self, reenter):
        game = self.session(919130 + reenter)
        hunter = self.add(game.engine, self.HUNTER)
        target = self.add(game.engine, self.SOURCE, seat="B")
        destroy_source = self.add(game.engine, self.REMOVE, zone="hand", ref="remove-watch-source")
        destroy_target = self.add(game.engine, self.REMOVE, zone="hand", ref="remove-watch-target")
        blink = self.add(game.engine, self.BLINK, zone="hand")
        hunter.acquired_control_turn_count = -1
        self.prepare(game, mana={"W": 3})
        self.assert_closed(game, hunter)
        self.checkpoint(game)
        self._activate(game, hunter, target=target)
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        self.cast(game, "A", destroy_source, [hunter.ref])
        self.assertIsNone(self.resolve(game))
        target_incarnation = game.state.cards[target.object_id].logical_object_id
        if reenter:
            self.cast(game, "A", blink, [target.ref])
            self.assertIsNone(self.resolve(game))
            self.assertNotEqual(target_incarnation, game.state.cards[target.object_id].logical_object_id)
        self.cast(game, "A", destroy_target, [target.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[hunter.object_id].zone)
        self.assertEqual(0 if reenter else 1, game.state.players["A"].counters.get("experience", 0),
                         "only the watched incarnation awards its original activator experience")
        self.assertEqual(0, game.state.players["B"].counters.get("experience", 0))
        self.replay(game, load=True)

    def test_committed_cast_experience_uses_announced_x_and_generic_only_price(self):
        game = self.session(919140)
        prism = self.add(game.engine, self.PRISM)
        equal = self.add(game.engine, self.EQUAL, zone="hand")
        larger = self.add(game.engine, self.ANNOUNCED, zone="hand")
        game.state.players["A"].counters["experience"] = 2
        self.prepare(game, mana={"U": 2})
        self.assert_closed(game, prism)
        self.checkpoint(game)
        self.cast(game, "A", equal)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.players["A"].counters["experience"], "equal mana value must not qualify")
        self.assertEqual(1, game.state.players["A"].mana_pool["U"], "the initial generic reduction must preserve one blue")
        self.priority(game, "A")
        quote = {"action_id": f"cast:{larger.ref}", "x": 2, "pay": "auto"}
        self._reject_unchanged(game, "D", quote)
        result = game.act("pilot:A", quote)
        self.assertTrue(result.ok, result.summary)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(3, game.state.players["A"].counters["experience"], "the actual announced X must count")
        self.assertEqual(0, game.state.players["A"].mana_pool["U"])
        self.replay(game, load=True)

    def test_experience_team_grant_binds_ordinary_annihilator_to_the_receivers_defender(self):
        game = self.session(919151)
        captain = self.add(game.engine, self.CAPTAIN)
        scion = self.add(game.engine, self.SCION)
        spawn = self.add(game.engine, self.SPAWN)
        opponent = self.add(game.engine, self.SPAWN, seat="B", ref="foreign-spawn")
        sacrifice = self.add(game.engine, "Generic Bound Plains", seat="B", ref="defender-land")
        scion.acquired_control_turn_count = -1
        game.state.players["A"].counters["experience"] = 2
        self.prepare(game, mana=dict.fromkeys("WUBRG", 1))
        self.assert_closed(game, captain)
        self.checkpoint(game)
        self._activate(game, captain)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        for card in (captain, scion, spawn):
            self.assertEqual((4, 5), self._stats(game, card))
        self.assertEqual((2, 3), self._stats(game, opponent))
        self.assertIn("indestructible", game.engine._combat_keywords(game.state.cards[scion.object_id]),
                      "the same Scion snapshot must receive Indestructible and its attack child")
        self.assertIn("indestructible", game.engine._combat_keywords(game.state.cards[spawn.object_id]))
        self.assertNotIn("indestructible", game.engine._combat_keywords(game.state.cards[opponent.object_id]))
        self.attack(game, [(scion, "B")])
        self.assertEqual(1, self.trigger_count(game, scion), "the receiving attacker must own one Annihilator trigger")
        self.assertEqual(0, self.trigger_count(game, captain))
        self.assertEqual(0, self.trigger_count(game, spawn))
        decision = self.resolve(game)
        self.assertEqual("choice.apnap", decision.kind)
        self.assertEqual(["B"], list(decision.actors))
        choice = decision.payload_by_actor["B"]
        self.assertEqual(1, choice["count"])
        self.assertIn(sacrifice.ref, choice["options"])
        game = self.replay(game, load=True)
        payload = {"action_id": "choose", "cards": [sacrifice.ref]}
        self._reject_unchanged(game, "A", payload)
        accepted = game.act("pilot:B", payload)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual("graveyard", game.state.cards[sacrifice.object_id].zone)
        self.replay(game, load=True)

    def test_original_experience_replays_kill_each_independent_result_omission(self):
        import _quorune_rules_native as native

        with patch("quorune.rules.live_modifier_quantities.defining_experience_quantity", return_value=1):
            with self.assertRaisesRegex(AssertionError, "the token must keep"):
                self.test_experience_token_retains_live_definition_after_source_departure_and_controller_change()
        with patch("quorune.rules.experience_target_death.collect_experience_death", return_value=None):
            with self.assertRaisesRegex(AssertionError, "only the watched incarnation"):
                self._watched_death_case(False)
        with patch.object(native, "experience_spell_qualifies", return_value=False):
            with self.assertRaisesRegex(AssertionError, "the actual announced X"):
                self.test_committed_cast_experience_uses_announced_x_and_generic_only_price()
        with patch("quorune.rules.experience_results.current_experience_counters", return_value=0):
            with self.assertRaisesRegex(AssertionError, "the initial generic reduction"):
                self.test_committed_cast_experience_uses_announced_x_and_generic_only_price()
        with patch("quorune.effect_runtime.temporary_ability_bundle._apply_experience_spawn_grant", return_value=[]):
            with self.assertRaisesRegex(AssertionError, "the same Scion snapshot"):
                self.test_experience_team_grant_binds_ordinary_annihilator_to_the_receivers_defender()

    def test_experience_cohort_owner_withdrawals_keep_independent_siblings(self):
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.experience_casts import CAPABILITY as EXPERIENCE_CAST_THRESHOLD
        from quorune.rules.experience_target_death import CAPABILITY as EXPERIENCE_WATCH
        from quorune.rules.experience_team_attack import CAPABILITY as EXPERIENCE_TEAM
        from quorune.rules.public_value_costs import EXPERIENCE_CAST_COST_CAPABILITY

        path = ROOT / "quorune" / "rules" / "capability-registry.json"
        for name, capability in (
            (self.WEAVER, "quantity_expression.controller_experience"), (self.HUNTER, EXPERIENCE_WATCH),
            (self.PRISM, EXPERIENCE_CAST_THRESHOLD), (self.PRISM, EXPERIENCE_CAST_COST_CAPABILITY),
            (self.CAPTAIN, EXPERIENCE_TEAM),
        ):
            raw = read_capability_registry_document(path)
            row, = [value for value in raw["capabilities"] if value["id"] == capability]
            row.update(status="blocked", blockers=["scoped experience ability withdrawn"])
            withdrawn = CapabilityRegistry(raw)
            withdrawn.mark_evidence_verified(self.registry.evidence_fingerprint)
            original = self.db.lookup(name, fuzzy=False)
            narrowed = compile_oracle_card(original, capability_registry=withdrawn, capability_profile="commander_review")
            self.assertEqual("partial", narrowed.status, narrowed.material_residuals)
            self.assertTrue(any(node.exact and capability not in node.capability_dependencies
                                for node in narrowed.faces[0].nodes))


class DiscardingPlayerExperienceTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        work = Path(cls.temp.name)
        root = ROOT / "tests/fixtures"
        base = root / "bound-effect-program-cards.json"
        main = {row["name"] for row in json.loads(base.read_bytes())["cards"]}
        neighbors = []
        for name, file in (("Mind Rot", "additional-conditional-modifier-cards.json"),
                           ("Swamp", "activation-restriction-material-cards.json"),
                           ("Mountain", "activation-result-views-cards.json")):
            if name not in main:
                card, = (row for row in json.loads((root / file).read_bytes())["cards"] if row["name"] == name)
                neighbors.append(card)
        subset = work / "neighbors.json"
        subset.write_text(json.dumps({"schema_version": 1, "cards": neighbors, "rulings": []}), encoding="utf8")
        db = work / "experience.sqlite3"
        build_fixture_database([base, FIXTURE, subset], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cmd = "Generic Bound Commander"
        cls.deck = DeckDefinition("Discard and experience", [DeckEntry(cmd, 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], [cmd])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temp.cleanup()

    def test_exact_experience_results_require_distinct_discarders_and_original_power_shape(self):
        record = self.db.lookup(CARD, fuzzy=False)

        def compile(card):
            return compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")

        result = compile(record)
        self.assertEqual("exact", result.status, result.material_residuals)
        self.assertEqual(2, sum(EXPERIENCE_CAPABILITY in node.capability_dependencies for node in result.faces[0].nodes))
        for before, after in (("each player who discarded", "each card you discarded"),
                              ("experience counter you have", "experience counter an opponent of your choice has"),
                              ("gains menace", "gains trample")):
            changed = replace(record, oracle_text=record.oracle_text.replace(before, after))
            with self.subTest(after=after):
                self.assertNotEqual("exact", compile(changed).status)

    def choose(self, game, seat, **values):
        response = {"action_id": "choose", **values}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:D", response).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:" + seat, response)
        self.assertTrue(result.ok, result.summary)

    def test_native_attack_counts_each_discarder_once_and_activation_uses_experience(self):
        for accepted, expected in ((True, 2), (False, 1)):
            with self.subTest(accepted=accepted):
                game = self.session(701900100 + int(accepted))
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, CARD)
                rot = self.add(game.engine, "Mind Rot", zone="hand")
                self.add(game.engine, "Swamp")
                self.add(game.engine, "Mountain")
                for card in (source, rot):
                    self.assert_closed(game, card)
                self.prepare(game, mana={"B": 1, "C": 2})
                self.checkpoint(game)
                self.cast_for(game, "A", rot, ["B"])
                pending = self.resolve(game)
                self.assertEqual(("choice.apnap", ["B"]), (pending.kind, pending.actors))
                viewed = game.packet("pilot:B", full=True)["decision"]["ctx"]
                self.choose(game, "B", cards=viewed["options"][:2])
                self.assertIsNone(self.resolve(game))
                self.until(game, lambda s: s.state.pending_decision.kind == "combat.attackers")
                attack = game.act("pilot:A", {"action_id": "attack", "attacks": {source.ref: "B"}})
                self.assertTrue(attack.ok, attack.summary)
                if game.state.pending_decision.kind == "trigger.order":
                    rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
                    ordered = game.act("pilot:A", {"action_id": "order", "triggers": [row["id"] for row in rows]})
                    self.assertTrue(ordered.ok, ordered.summary)
                pending = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                game = self.replay(game, load=True)
                self.choose(game, "A", choice="apply" if accepted else "decline")
                if accepted:
                    pending = self.resolve(game)
                    self.assertEqual(("choice.apnap", ["A"]), (pending.kind, pending.actors))
                    viewed = game.packet("pilot:A", full=True)["decision"]["ctx"]
                    for viewer in ("B", "C", "D"):
                        audience = json.dumps(game.packet("pilot:" + viewer, full=True))
                        self.assertNotIn(viewed["options"][0], audience)
                    self.choose(game, "A", cards=viewed["options"][:1])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(expected, game.state.players["A"].counters.get("experience", 0))
                self.priority(game, "A")
                action = next(row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                              if row["id"].startswith("activate:" + source.ref + ":"))
                activated = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
                self.assertTrue(activated.ok, activated.summary)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertIn("menace", game.engine._combat_keywords(game.state.cards[source.object_id]))
                self.assertEqual((3 + expected, 3 + expected), tuple(
                    game.engine._numeric_stat(source.object_id, key) for key in ("power", "toughness")
                ))
                self.replay(game, load=True)


MEREN = "Meren of Clan Nel Toth"


class ExperienceGraveyardReturnTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        db = Path(cls.temporary.name) / "experience-graveyard-return.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/meren-clan-nel-toth-cards.json"], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Meren Commander", [DeckEntry(MEREN, 1, "commander"), DeckEntry("Swamp", 30)], [MEREN])

    def send(self, game, seat, command, *, valid=True):
        before = authoritative_state_hash(game.state)
        result = game.act(f"pilot:{seat}", command)
        self.assertEqual(valid, result.ok, result.summary)
        if not valid:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def cast_commander(self, game):
        source_id, = game.state.players["A"].zones["command"]
        source = game.state.cards[source_id]
        self.assert_closed(game, source)
        self.prepare(game, active="A", actor="A", mana={"B": 1, "G": 1, "C": 2})
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        self.cast_for(game, "A", source)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source_id]
        self.assertEqual(("battlefield", True), (current.zone, current.is_commander))
        self.assertEqual(1, game.state.players["A"].commander_casts[source.oracle_id])
        return current

    def target_request(self, game):
        self.until(game, lambda current: current.state.pending_decision.kind == "semantic.target")
        decision = game.state.pending_decision
        self.assertEqual(["A"], decision.actors)
        self.assertEqual(("A", "end_step"), (game.state.active_player, game.state.step))
        for seat in "BCD":
            self.assertIsNone(game.packet(f"pilot:{seat}", full=True)["decision"])

    def select(self, game, card, *, seat="A", valid=True):
        self.send(game, seat, {"action_id": "choose", "targets": [card.ref]}, valid=valid)

    def experience(self, game, seat="A"):
        return game.state.players[seat].counters.get("experience", 0)

    def test_actual_commander_uses_resolution_time_experience_from_death_and_proliferate(self):
        game = self.session(1487001)
        target = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        other = self.add(game.engine, "Runeclaw Bear")
        shock = self.add(game.engine, "Shock", seat="B", zone="hand")
        progress = self.add(game.engine, "Steady Progress", zone="hand")
        foreign = self.add(game.engine, "Grizzly Bears", seat="C", zone="graveyard", ref="meren-enemy-yard")
        noncreature = self.add(game.engine, "Swamp", zone="graveyard", ref="meren-land")
        hidden = self.add(game.engine, "Grizzly Bears", seat="D", zone="hand", ref="meren-hidden")
        self.add(game.engine, "Mountain", seat="B")
        for index in range(3):
            self.add(game.engine, "Island", ref=f"meren-island-{index}")
        for card in (shock, progress):
            self.assert_closed(game, card)
        source = self.cast_commander(game)

        self.target_request(game)
        game = self.replay(game, load=True)
        self.select(game, target, seat="C", valid=False)
        self.select(game, foreign, valid=False)
        self.select(game, noncreature, valid=False)
        self.send(game, "A", {"action_id": "choose", "targets": []}, valid=False)
        self.assertEqual(0, self.experience(game))
        self.select(game, target)
        (original,) = game.state.stack
        self.assertEqual((source.object_id, "A", [target.ref]),
                         (original.source_object_id, original.controller, list(original.targets)))

        self.cast_for(game, "B", shock, [other.ref])
        self.resolve_top(game)
        (return_trigger, death_trigger) = game.state.stack
        self.assertEqual(original.ref, return_trigger.ref)
        self.assertEqual("creature.dies", death_trigger.context["event"])
        self.resolve_top(game)
        self.assertEqual(1, self.experience(game))
        self.cast_for(game, "A", progress)
        choice = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (choice.kind, choice.actors))
        game = self.replay(game, load=True)
        self.send(game, "B", {"action_id": "choose", "objects": ["A"]}, valid=False)
        self.send(game, "A", {"action_id": "choose", "objects": ["A"]})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, self.experience(game))
        self.assertEqual([0, 0, 0], [self.experience(game, seat) for seat in "BCD"])
        moved = game.state.cards[target.object_id]
        self.assertEqual(("battlefield", "A", False), (moved.zone, moved.controller, moved.tapped))
        for seat in "ABC":
            self.assertNotIn(hidden.ref, json.dumps(game.packet(f"pilot:{seat}", full=True)))
        self.replay(game, load=True)

    def test_actual_simultaneous_death_keeps_each_other_creature_and_commander_return(self):
        game = self.session(1487002)
        own = self.add(game.engine, "Grizzly Bears")
        borrowed = self.add(game.engine, "Runeclaw Bear", seat="C")
        enemy = self.add(game.engine, "Llanowar Elves", seat="B")
        game.engine.change_control(borrowed.object_id, "A", reason="Controlled death fixture")
        wrath = self.add(game.engine, "Wrath of God", zone="hand")
        for index in range(4):
            self.add(game.engine, "Plains", ref=f"meren-white-{index}")
        self.assert_closed(game, wrath)
        source = self.cast_commander(game)
        self.cast_for(game, "A", wrath)
        choice = self.resolve(game)
        self.assertEqual(("state.commander_zone", ["A"]), (choice.kind, choice.actors))
        self.assertEqual(["graveyard"] * 4, [game.state.cards[card.object_id].zone
                                             for card in (source, own, borrowed, enemy)])
        game = self.replay(game, load=True)
        self.send(game, "B", {"action_id": "command"}, valid=False)
        self.send(game, "A", {"action_id": "command"})
        choice = self.resolve(game)
        self.assertEqual(("trigger.order", ["A"]), (choice.kind, choice.actors))
        group = game.state.pending_trigger_batches[0].groups[0]
        self.assertEqual({own.ref, borrowed.ref}, {part["context"]["card"] for part in group.items})
        order = [part.ref for part in group.items]
        game = self.replay(game, load=True)
        self.send(game, "A", {"action_id": "order", "triggers": order})
        self.assertIsNone(self.resolve(game))
        self.assertEqual([2, 0, 0, 0], [self.experience(game, seat) for seat in "ABCD"])
        self.assertEqual("command", game.state.cards[source.object_id].zone)
        self.assertEqual("C", game.state.cards[borrowed.object_id].owner)
        self.replay(game, load=True)

    def test_actual_graveyard_x_zero_hand_fallback_and_removed_target(self):
        for index, outcome in enumerate(("zero_x", "hand", "removed")):
            with self.subTest(outcome=outcome):
                game = self.session(1487003 + index)
                target = self.add(game.engine, "Endless One" if outcome == "zero_x" else "Grizzly Bears", zone="graveyard")
                remove = self.add(game.engine, "Cremate", seat="C", zone="hand")
                self.add(game.engine, "Swamp", seat="C", ref="meren-exile-mana")
                self.assert_closed(game, remove)
                self.assert_closed(game, target)
                self.cast_commander(game)
                self.target_request(game)
                self.select(game, target)
                game = self.replay(game, load=True)
                if outcome == "removed":
                    self.cast_for(game, "C", remove, [target.ref])
                    self.resolve_top(game)
                self.assertIsNone(self.resolve(game))
                card = game.state.cards[target.object_id]
                if outcome == "zero_x":
                    self.assertEqual("graveyard", card.zone)
                    self.assertTrue(any(event.code == "zone.move" and event.details.get("object") == target.ref
                                        and event.details.get("to") == "battlefield" for event in game.state.events))
                    self.assertEqual(1, self.experience(game))
                else:
                    self.assertEqual("hand" if outcome == "hand" else "exile", card.zone)
                    self.assertEqual(0, self.experience(game))
                self.replay(game, load=True)

    def test_both_original_clauses_are_exact_and_return_scope_fails_closed(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.experience_results import (
            EXPERIENCE_GRAVEYARD_CAPABILITY, experience_graveyard_effect, experience_graveyard_target_schema,
        )
        from test_controller_creature_keyword_absence import register_card

        row = self.db.lookup(MEREN, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        original = compile_oracle_card(row, **options)
        self.assertEqual("exact", original.status, original.material_residuals)
        death, return_node = original.faces[0].nodes
        (counter,) = death.effects
        self.assertEqual(("creature.dies", "experience", 1), (death.event, counter["counter"], counter["amount"]))
        self.assertEqual(("step.begin", (experience_graveyard_effect(),), experience_graveyard_target_schema()),
                         (return_node.event, return_node.effects, return_node.target_schema))
        self.assertIn(EXPERIENCE_GRAVEYARD_CAPABILITY, return_node.capability_dependencies)
        report, semantics = register_card(self.db, self.registry, MEREN)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        (program,) = semantics.programs_for_oracle(row.oracle_id, event="step.begin")
        caps = tuple(cap for cap in program.capability_dependencies if cap != EXPERIENCE_GRAVEYARD_CAPABILITY)
        missing = replace(program, capability_dependencies=caps,
                          capability_closure=self.registry.closure(caps, profile="commander_review").to_dict())
        for changed in (missing, replace(program, target_schema={**program.target_schema, "owner_relation": "any"}),
                        replace(program, effects=({**program.effects[0], "tapped": 0},)),
                        replace(program, event_condition=None)):
            result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(result["strict"], result)
        for before, after in (("your end step", "each end step"), ("your graveyard", "a graveyard"),
                              ("less than or equal to", "greater than"), ("experience counters", "poison counters"),
                              ("put it into your hand", "exile it")):
            changed_row = replace(row, oracle_text=row.oracle_text.replace(before, after))
            self.assertNotEqual("exact", compile_oracle_card(changed_row, **options).status)
        with patch("quorune.compiler.experience_results.experience_graveyard_return_template", return_value=None):
            self.assertEqual(1, len(compile_oracle_card(row, **options).material_residuals))

_EXPERIENCE_RESULT = "{2}, {T}: Draw a card for each experience counter you have, then discard a card. This creature deals 3 damage to each opponent."


class ExperienceCompoundActivationTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / 'tests/fixtures/bound-effect-program-cards.json').read_text(encoding='utf-8'))
        source = {
            'oracle_id': '00000000-0000-4000-8000-000000092301', 'name': 'Harbor Lesson Keeper',
            'type_line': 'Creature — Wizard', 'mana_cost': '{4}{U}', 'cmc': 5, 'oracle_text': _EXPERIENCE_RESULT,
            'power': '2', 'toughness': '5', 'keywords': [], 'colors': ['U'], 'color_identity': ['U'],
            'layout': 'normal', 'released_at': '2026-01-01', 'legalities': {'commander': 'legal'},
        }
        fixture = folder / 'original-compound-experience.json'
        fixture.write_text(json.dumps({**base, 'cards': [*base['cards'][:2], source], 'rulings': []}), encoding='utf-8')
        database = folder / 'original-compound-experience.sqlite3'
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = 'Generic Bound Commander'
        cls.deck = DeckDefinition('Original compound experience', [
            DeckEntry(commander, 1, 'commander'), DeckEntry('Generic Bound Plains', 30),
        ], [commander])

    def test_experience_activation_keeps_mandatory_discard_and_damage_after_zero_or_more_draws(self):
        for amount in (0, 2):
            with self.subTest(amount=amount):
                game = self.session(9230100 + amount)
                source = self.add(game.engine, 'Harbor Lesson Keeper', ref='lesson-keeper')
                source.acquired_control_turn_count = -1
                if amount:
                    game.state.players['A'].counters['experience'] = amount
                self.assert_closed(game, source)
                self.prepare(game, mana={'C': 2})
                self.checkpoint(game)
                hand_before = len(game.state.players['A'].zones['hand'])
                life_before = {seat: game.state.players[seat].life for seat in 'ABCD'}
                action, = [entry for entry in game.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
                           if entry['id'].startswith(f'activate:{source.ref}:')]
                activated = game.act('pilot:A', {'action_id': action['id'], 'pay': 'auto'})
                self.assertTrue(activated.ok, activated.summary)
                pending = self.resolve(game)
                self.assertEqual(('choice.apnap', ['A']), (pending.kind, pending.actors))
                self.assertEqual(hand_before + amount, len(game.state.players['A'].zones['hand']))
                self.assertEqual(life_before, {seat: game.state.players[seat].life for seat in 'ABCD'})
                ctx = game.packet('pilot:A', full=True)['decision']['ctx']
                command = {'action_id': 'choose', 'cards': ctx['options'][:1]}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act('pilot:B', command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                accepted = game.act('pilot:A', command)
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(hand_before + amount - 1, len(game.state.players['A'].zones['hand']))
                self.assertEqual(life_before['A'], game.state.players['A'].life)
                for seat in 'BCD':
                    self.assertEqual(life_before[seat] - 3, game.state.players[seat].life)
                self.replay(game, load=True)

    def test_experience_compound_activation_requires_its_own_grant_and_unchanged_subject(self):
        from quorune.rules import capabilities
        from quorune.rules.experience_results import EXPERIENCE_DRAW_DAMAGE_CAPABILITY

        card = self.db.lookup('Harbor Lesson Keeper')
        compiled = compile_oracle_card(card, capability_registry=self.registry, capability_profile='commander_review')
        self.assertEqual('exact', compiled.status, compiled.material_residuals)
        ability, = compiled.faces[0].nodes
        self.assertIn(EXPERIENCE_DRAW_DAMAGE_CAPABILITY, ability.capability_dependencies)
        raw = read_capability_registry_document(capabilities.DEFAULT_CAPABILITY_REGISTRY)
        row, = [r for r in raw['capabilities'] if r['id'] == EXPERIENCE_DRAW_DAMAGE_CAPABILITY]
        row.update(status='blocked', blockers=['experience compound effect authority withdrawn'])
        registry = capabilities.CapabilityRegistry(raw)
        registry.mark_evidence_verified(self.registry.evidence_fingerprint)
        withdrawn = compile_oracle_card(card, capability_registry=registry, capability_profile='commander_review')
        self.assertNotEqual('exact', withdrawn.status)
        wider_scope = replace(card, oracle_text=_EXPERIENCE_RESULT.replace('each opponent', 'each player'))
        self.assertNotEqual('exact', compile_oracle_card(wider_scope, capability_registry=self.registry,
                                                       capability_profile='commander_review').status)
        compiler_owner = "quorune.compiler.experience_results.experience_draw_damage_template"
        with patch(compiler_owner, return_value=None):
            result = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertTrue(result.material_residuals)

class CombatCastExperienceNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / 'tests/fixtures/bound-effect-program-cards.json').read_text(encoding='utf-8'))
        fixture = folder / 'original-combat-experience.json'
        cards = [*base['cards'][:2], {
            'oracle_id': '00000000-0000-4000-8000-000000092302', 'name': 'Cinder Harbor Veteran',
            'type_line': 'Creature — Shaman', 'mana_cost': '{4}{R}', 'cmc': 5, 'power': '2', 'toughness': '6',
            'oracle_text': ('Vigilance\nFirebending X, where X is the number of experience counters you have.\n'
                            'Whenever you cast a spell during combat, you get an experience counter.'),
            'keywords': ['Vigilance', 'Firebending'], 'colors': ['R'], 'color_identity': ['R'],
            'layout': 'normal', 'released_at': '2026-01-01', 'legalities': {'commander': 'legal'},
        }, {
            'oracle_id': '00000000-0000-4000-8000-000000092303', 'name': 'Cinder Harbor Reprieve',
            'type_line': 'Instant', 'mana_cost': '{0}', 'cmc': 0, 'oracle_text': 'You gain 2 life.',
            'keywords': [], 'colors': [], 'color_identity': [], 'layout': 'normal',
            'released_at': '2026-01-01', 'legalities': {'commander': 'legal'},
        }]
        fixture.write_text(json.dumps({**base, 'cards': cards, 'rulings': []}), encoding='utf-8')
        database = folder / 'original-combat-experience.sqlite3'
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = 'Generic Bound Commander'
        cls.deck = DeckDefinition('Original combat experience', [
            DeckEntry(commander, 1, 'commander'), DeckEntry('Generic Bound Plains', 30),
        ], [commander])

    def test_experience_firebending_uses_new_combat_cast_count_and_replays(self):
        game = self.session(9230201)
        source = self.add(game.engine, 'Cinder Harbor Veteran', ref='harbor-veteran')
        your_main = self.add(game.engine, 'Cinder Harbor Reprieve', zone='hand', ref='own-main-cast')
        your_combat = self.add(game.engine, 'Cinder Harbor Reprieve', zone='hand', ref='own-combat-cast')
        their_combat = self.add(game.engine, 'Cinder Harbor Reprieve', seat='B', zone='hand', ref='their-combat-cast')
        source.acquired_control_turn_count = -1
        game.state.players['A'].counters['experience'] = 1
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        self.cast(game, 'A', your_main)
        self.resolve_top(game)
        self.assertEqual(1, game.state.players['A'].counters['experience'])
        self.attack(game, [(source, 'C')])
        self.assertEqual(1, self.trigger_count(game, source))
        self.cast(game, 'B', their_combat)
        self.resolve_top(game)
        self.assertEqual(1, game.state.players['A'].counters['experience'])
        self.cast(game, 'A', your_combat)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.players['A'].counters['experience'])
        self.assertEqual(2, game.state.players['A'].mana_pool.get('R', 0))
        self.until(game, lambda current: current.state.phase == 'postcombat_main')
        self.assertEqual(0, game.state.players['A'].mana_pool.get('R', 0))
        self.replay(game, load=True)

    def test_combat_cast_and_experience_firebending_print_separate_authorities(self):
        from quorune.rules import capabilities
        from quorune.rules.experience_results import COMBAT_CAST_EXPERIENCE_CAPABILITY
        from quorune.rules.source_power_firebending import EXPERIENCE_FIREBENDING_CAPABILITY

        source = self.db.lookup('Cinder Harbor Veteran')
        compiled = compile_oracle_card(source, capability_registry=self.registry, capability_profile='commander_review')
        self.assertEqual('exact', compiled.status, compiled.material_residuals)
        clauses = {node.span.line: node for node in compiled.faces[0].nodes}
        self.assertIn(EXPERIENCE_FIREBENDING_CAPABILITY, clauses[2].capability_dependencies)
        self.assertIn(COMBAT_CAST_EXPERIENCE_CAPABILITY, clauses[3].capability_dependencies)
        for capability, withdrawn_line in ((EXPERIENCE_FIREBENDING_CAPABILITY, 2), (COMBAT_CAST_EXPERIENCE_CAPABILITY, 3)):
            with self.subTest(capability=capability):
                raw = read_capability_registry_document(capabilities.DEFAULT_CAPABILITY_REGISTRY)
                row, = [entry for entry in raw['capabilities'] if entry['id'] == capability]
                row.update(status='blocked', blockers=['exact experience authority withdrawn'])
                registry = capabilities.CapabilityRegistry(raw)
                registry.mark_evidence_verified(self.registry.evidence_fingerprint)
                result = compile_oracle_card(source, capability_registry=registry, capability_profile='commander_review')
                self.assertEqual([withdrawn_line], [residual.span.line for residual in result.material_residuals])

    def test_firebending_amount_and_combat_cast_phase_mutations_are_detected(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.source_power_firebending import source_power_firebending_effect
        from test_controller_creature_keyword_absence import register_card

        record = self.db.lookup("Cinder Harbor Veteran")
        report, semantics = register_card(self.db, self.registry, record.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        (attack,) = semantics.programs_for_oracle(record.oracle_id, event="creature.attacks")
        (combat_cast,) = semantics.programs_for_oracle(record.oracle_id, event="spell.cast")
        mutations = (
            replace(attack, effects=(source_power_firebending_effect(),)),
            replace(combat_cast, event_condition=combat_cast.event_condition["all"][0]),
        )
        for mutant in mutations:
            with self.subTest(event=mutant.event):
                result = bind_semantic_program_runtime(mutant, capability_registry=self.registry, profile="commander_review")
                self.assertFalse(result["strict"], result)


class ScheduledAndGroupedExperienceNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        fixtures = (
            ("Saltwind Listener", "Creature — Bird", "{W}",
             "When this creature enters, airbend another target creature.\n"
             "Whenever one or more creatures you control leave the battlefield without dying, "
             "you get an experience counter.\n"
             "At the beginning of your upkeep, create a 2/2 green Beast creature token for each experience counter you have."),
            ("Maple Patrol Elder", "Creature — Elf", "{G}",
             "Whenever you attack with one or more Bears and whenever a Bear dies, you get an experience counter.\n"
             "At the beginning of your end step, put a number of +1/+1 counters on target creature "
             "equal to the number of experience counters you have."),
            ("Mossbank Bear", "Creature — Bear", "{G}", ""),
            ("Marsh Fires", "Instant", "{0}", "Destroy all creatures."),
            ("Harbor Evacuation", "Instant", "{0}", "Exile all creatures."),
        )
        cards = list(base["cards"][:2])
        for index, (name, type_line, cost, text) in enumerate(fixtures, start=92310):
            creature = type_line.startswith("Creature ")
            colors = [cost[1]] if cost != "{0}" else []
            cards.append({
                "oracle_id": f"00000000-0000-4000-8000-{index:012d}", "name": name,
                "type_line": type_line, "mana_cost": cost, "cmc": int(bool(colors)), "oracle_text": text,
                **({"power": "3", "toughness": "3"} if creature else {}),
                "keywords": [], "colors": colors, "color_identity": colors,
                "layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
            })
        fixture = folder / "original-grouped-experience.json"
        fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf-8")
        database = folder / "original-grouped-experience.sqlite3"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Grouped experience", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    @staticmethod
    def experience(game):
        return game.state.players["A"].counters.get("experience", 0)

    def test_required_other_airbend_and_source_inclusive_batched_nondeath(self):
        game = self.session(9231001)
        source = self.add(game.engine, "Saltwind Listener", zone="hand", ref="saltwind-listener")
        other = self.add(game.engine, "Mossbank Bear", seat="B", ref="foreign-exile")
        own = self.add(game.engine, "Mossbank Bear", ref="own-departure")
        foreign = self.add(game.engine, "Mossbank Bear", seat="C", ref="foreign-departure")
        sweep = self.add(game.engine, "Harbor Evacuation", zone="hand", ref="evacuation")
        self.assert_closed(game, source)
        self.assert_closed(game, sweep)
        self.prepare(game, mana={"W": 1})
        self.checkpoint(game)
        self.cast(game, "A", source)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        for targets in ([], [source.ref]):
            before = authoritative_state_hash(game.state)
            rejected = game.act("pilot:A", {"action_id": "choose", "targets": targets})
            self.assertFalse(rejected.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.target(game, "A", [other.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[other.object_id].zone)
        from quorune.rules.airbend import current_airbend_cast_permission

        self.assertIsNotNone(current_airbend_cast_permission(game.state.cards[other.object_id], "B"))
        self.assertEqual(0, self.experience(game))
        self.cast(game, "A", sweep)
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertTrue(all(game.state.cards[row.object_id].zone == "exile" for row in (source, own, foreign)))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, self.experience(game))
        self.replay(game, load=True)

    def test_own_upkeep_token_result_has_zero_and_positive_resolution_paths(self):
        for amount in (0, 2):
            with self.subTest(amount=amount):
                game = self.session(9231010 + amount)
                source = self.add(game.engine, "Saltwind Listener", ref="upkeep-listener")
                if amount:
                    game.state.players["A"].counters["experience"] = amount
                self.assert_closed(game, source)
                self.prepare(game)
                from quorune.zone_transitions import ZoneTransitionOwner

                ZoneTransitionOwner(game.engine).move_cards_simultaneously(
                    tuple((game.state.players[seat].zones["hand"][-1], "library") for seat in "BCD"),
                    reason="Opponent hands leave room for the first normal draw",
                )
                self.checkpoint(game)
                for opponent in "BCD":
                    self.until(game, lambda s: s.state.step == "upkeep" and s.state.active_player == opponent)
                    self.assertEqual(0, self.trigger_count(game, source))
                self.until(game, lambda s: s.state.step == "upkeep" and s.state.active_player == "A"
                           and self.trigger_count(s, source) == 1)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                created = [game.state.cards[key] for key in game.state.players["A"].zones["battlefield"]
                           if game.state.cards[key].is_token]
                self.assertEqual(amount, len(created))
                self.assertTrue(all("Beast" in game.engine._effective_card_data(token)["type_line"] for token in created))
                self.replay(game, load=True)

    def test_qualified_attack_coalesces_while_individual_deaths_remain_independent(self):
        game = self.session(9231020)
        source = self.add(game.engine, "Maple Patrol Elder", ref="maple-elder")
        first = self.add(game.engine, "Mossbank Bear", ref="first-attacker")
        second = self.add(game.engine, "Mossbank Bear", ref="second-attacker")
        foreign = self.add(game.engine, "Mossbank Bear", seat="B", ref="foreign-death")
        sweep = self.add(game.engine, "Marsh Fires", seat="C", zone="hand", ref="marsh-fires")
        for entrant in (first, second):
            entrant.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.assert_closed(game, sweep)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(first, "B"), (second, "D")])
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, self.experience(game))
        self.cast(game, "C", sweep)
        pending = self.resolve(game)
        self.assertEqual(("trigger.order", ["A"]), (pending.kind, pending.actors))
        group = game.state.pending_trigger_batches[0].groups[0]
        self.assertEqual({first.ref, second.ref, foreign.ref}, {row["context"]["card"] for row in group.items})
        game = self.replay(game, load=True)
        ordered = game.act("pilot:A", {"action_id": "order", "triggers": [row.ref for row in group.items]})
        self.assertTrue(ordered.ok, ordered.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(4, self.experience(game))
        self.assertEqual([0, 0, 0], [game.state.players[seat].counters.get("experience", 0) for seat in "BCD"])
        self.replay(game, load=True)

    def test_end_step_target_is_required_and_counters_sample_original_controller(self):
        for amount in (0, 3):
            with self.subTest(amount=amount):
                game = self.session(9231030 + amount)
                source = self.add(game.engine, "Maple Patrol Elder", ref="counter-elder")
                foreign = self.add(game.engine, "Mossbank Bear", seat="B", ref="counter-recipient")
                self.assert_closed(game, source)
                self.prepare(game)
                if amount:
                    game.state.players["A"].counters["experience"] = amount
                game.state.players["B"].counters["experience"] = 7
                self.checkpoint(game)
                self.target(game, "A", [foreign.ref])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(amount, game.state.cards[foreign.object_id].counters.get("+1/+1", 0))
                self.replay(game, load=True)

    def test_grouped_experience_and_schedules_reject_changed_carriers_and_missing_owners(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.airbend import OTHER_CREATURE_CAPABILITY, airbend_targeted_creature_schema
        from quorune.rules.event_subscriptions import NONDEATH_EXPERIENCE_CAPABILITY, grouped_nondeath_departure_condition
        from quorune.rules.experience_attack_death import CAPABILITY as ATTACK_DEATH_CAPABILITY
        from quorune.rules.experience_scheduled_results import COUNTER_CAPABILITY, TOKEN_CAPABILITY, experience_step_condition
        from test_controller_creature_keyword_absence import register_card

        for name, behaviors in (
            ("Saltwind Listener", (
                ("permanent.enter.self", OTHER_CREATURE_CAPABILITY, {"target_schema": airbend_targeted_creature_schema()}),
                ("permanent.leave", NONDEATH_EXPERIENCE_CAPABILITY,
                 {"event_condition": grouped_nondeath_departure_condition()}),
                ("step.begin", TOKEN_CAPABILITY, {"event_condition": experience_step_condition("end_step")}),
            )),
            ("Maple Patrol Elder", (
                ("creature.attacks", ATTACK_DEATH_CAPABILITY, {"coverage": ("one_or_more_event_batch",)}),
                ("step.begin", COUNTER_CAPABILITY, {"target_schema": None}),
            )),
        ):
            record = self.db.lookup(name)
            report, semantics = register_card(self.db, self.registry, name)
            self.assertTrue(report["strict_capability_ready"], report["blockers"])
            for event, capability, change in behaviors:
                with self.subTest(event=event, capability=capability):
                    (program,) = semantics.programs_for_oracle(record.oracle_id, event=event)
                    self.assertIn(capability, program.capability_dependencies)
                    dependencies = tuple(dependency for dependency in program.capability_dependencies if dependency != capability)
                    for mutant in (replace(program, **change), replace(
                        program, capability_dependencies=dependencies,
                        capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict(),
                    )):
                        result = bind_semantic_program_runtime(
                            mutant, capability_registry=self.registry, profile="commander_review",
                        )
                        self.assertFalse(result["strict"], result)


class PairedKickerSourceCastNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        alternate_text = (
            "Kicker {R} and/or {2}{U}\n"
            "When you cast this spell, if it was kicked with its {R} kicker, "
            "exile target artifact or enchantment an opponent controls.\n"
            "When you cast this spell, if it was kicked with its {2}{U} kicker, "
            "return target creature an opponent controls to its owner's hand."
        )
        fixtures = (
            ("Harbor Crosswind", "Creature — Wizard", alternate_text, ["Kicker"]),
            ("Brass Receipt", "Artifact", "", []),
            ("Canal Otter", "Creature — Otter", "", []),
        )
        cards = list(base["cards"][:2])
        for index, (name, type_line, text, keywords) in enumerate(fixtures, start=92320):
            cards.append({
                "oracle_id": f"00000000-0000-4000-8000-{index:012d}", "name": name,
                "type_line": type_line, "mana_cost": "{1}", "cmc": 1, "oracle_text": text,
                **({"power": "2", "toughness": "2"} if type_line.startswith("Creature ") else {}),
                "keywords": keywords, "colors": [], "color_identity": ["R", "U"] if keywords else [],
                "layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
            })
        fixture = folder / "original-paired-kicker-cast.json"
        fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf-8")
        database = folder / "original-paired-kicker-cast.sqlite3"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Original paired costs", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_independent_price_combinations_offer_only_their_paid_targets_and_replay(self):
        for mask in (0, 1, 2, 3):
            with self.subTest(mask=mask):
                game = self.session(9232000 + mask)
                source = self.add(game.engine, "Harbor Crosswind", zone="hand", ref="crosswind")
                own_artifact = self.add(game.engine, "Brass Receipt", ref="own-receipt")
                opponent_artifact = self.add(game.engine, "Brass Receipt", seat="B", ref="foreign-receipt")
                own_creature = self.add(game.engine, "Canal Otter", ref="own-otter")
                opponent_creature = self.add(game.engine, "Canal Otter", seat="C", ref="foreign-otter")
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 3, "R": 1, "U": 1})
                self.checkpoint(game)
                cast = self.action(game, "A", source)
                options = {row["id"]: row for row in cast["cost_options"]}
                self.assertEqual({"normal", "paired-kicker:1", "paired-kicker:2", "paired-kicker:3"}, set(options))
                self.assertNotIn("paired_kicker_paid", options["normal"])
                result = game.act("pilot:A", {
                    "action_id": cast["id"], "cost_option": "normal" if mask == 0 else f"paired-kicker:{mask}",
                    "pay": "auto",
                })
                self.assertTrue(result.ok, result.summary)
                choices = []
                for _ in range(mask.bit_count() + int(mask == 3)):
                    if len(choices) == mask.bit_count():
                        break
                    pending = self.resolve(game)
                    self.assertIn(pending.kind, {"trigger.order", "semantic.target"})
                    if pending.kind == "trigger.order":
                        ordered = game.act("pilot:A", {"action_id": "order", "triggers": [
                            item.ref for batch in game.state.pending_trigger_batches for item in batch.items
                        ]})
                        self.assertTrue(ordered.ok, ordered.summary)
                        continue
                    offer, = [row for row in game.packet("pilot:A", full=True)["decision"]["legal_actions"]
                              if row["id"] == "choose"]
                    exile = "artifact" in offer["target_schema"]["types_any"]
                    bit = 1 if exile else 2
                    self.assertTrue(mask & bit)
                    choices.append(bit)
                    own, opponent = (own_artifact, opponent_artifact) if exile else (own_creature, opponent_creature)
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": [own.ref]}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    self.target(game, "A", [opponent.ref])
                self.assertEqual(sorted(choices), [bit for bit in (1, 2) if mask & bit])
                for ability in (item for item in game.state.stack if item.kind == "triggered_ability"):
                    self.assertEqual(mask, ability.context["paired_kicker_paid"]["mask"])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("exile" if mask & 1 else "battlefield", game.state.cards[opponent_artifact.object_id].zone)
                self.assertEqual("hand" if mask & 2 else "battlefield", game.state.cards[opponent_creature.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
                self.replay(game, load=True)

    def test_independent_cast_trigger_requires_its_exact_source_condition_and_target_owner(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.paired_kicker_triggers import CAPABILITY
        from test_controller_creature_keyword_absence import register_card

        source = self.db.lookup("Harbor Crosswind")
        report, semantics = register_card(self.db, self.registry, source.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        programs = semantics.programs_for_oracle(source.oracle_id, event="spell.cast")
        self.assertEqual(2, len(programs))
        for program in programs:
            self.assertIn(CAPABILITY, program.capability_dependencies)
            dependencies = tuple(dependency for dependency in program.capability_dependencies if dependency != CAPABILITY)
            for mutant in (
                replace(program, event_condition={"all": program.event_condition["all"][1:]}),
                replace(program, target_schema={**program.target_schema, "controller_relation": "you"}),
                replace(program, capability_dependencies=dependencies,
                        capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict()),
            ):
                result = bind_semantic_program_runtime(mutant, capability_registry=self.registry, profile="commander_review")
                self.assertFalse(result["strict"], result)
