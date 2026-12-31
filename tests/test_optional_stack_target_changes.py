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
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.card_programs.admission import program_has_declared_complete_source_admission
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import thaw_value
from quorune.rules.capabilities import load_default_capability_registry
from quorune.stack_target_change_model import (
    GREATEST_REVEAL_OP, MANDATORY_STACK_TARGET_CHANGE_FIELD, OPTIONAL_STACK_TARGET_CHANGE_FIELD, TARGET_CHOICE_EVENT,
    OptionalStackTargetChangeSpec,
)
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


PROFILE = "commander_review"
NAMES = ("Redirect", "Deflecting Swat", "Insidious Will")
FIXTURES = ROOT / "tests" / "fixtures"
ANNOUNCEMENT = "trigger.event.normalized_target_announcement"


class OptionalStackTargetChangeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "ability-label-composition-cards.json": {"Forest", "Island", "Unsummon"},
            "ability-source-counter-cards.json": {"Shock"},
            "activation-public-state-cards.json": {"Giant Growth"},
            "activation-result-views-cards.json": {"Mountain"},
            "additional-conditional-modifier-cards.json": {"Revitalize"},
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "conditional-free-cast-cards.json": {"Deflecting Swat"},
            "crime-cards.json": {"Redirect"},
            "designation-prevention-cards.json": {"Prodigal Sorcerer"},
            "empty-battlefield-condition-cards.json": {"Ashcoat Bear"},
            "fixed-stack-spell-copy-cards.json": {"Insidious Will"},
            "mandatory-single-stack-target-change-cards.json": {"Tolarian Terror", "Twin Bolt"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        pieces = []
        for filename, names in support.items():
            data = json.loads((FIXTURES / filename).read_bytes())
            data["cards"] = [row for row in data["cards"] if row["name"] in names]
            assert {row["name"] for row in data["cards"]} == names
            ids = {row["oracle_id"] for row in data["cards"]}
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            piece = folder / filename
            piece.write_text(json.dumps(data), encoding="utf-8")
            pieces.append(piece)
        database = folder / "optional-stack-target-changes.sqlite3"
        build_fixture_database(pieces, database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Optional stack target choices", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def original_programs(self, name):
        card = self.db.lookup(name, fuzzy=False)
        binding, semantics = register_card(self.db, self.registry, name)
        self.assertTrue(binding["strict_capability_ready"], binding)
        return card, {p.event: p for p in semantics.programs_for_oracle(card.oracle_id)}

    def test_complete_originals_keep_conditional_price_and_all_modal_siblings(self):
        for name in NAMES:
            with self.subTest(name=name):
                card, programs = self.original_programs(name)
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                spell = programs["resolve"]
                self.assertTrue(program_has_declared_complete_source_admission(spell))
                self.assertIn(ANNOUNCEMENT, spell.capability_dependencies)
                if name == "Insidious Will":
                    self.assertEqual(1, spell.target_schema["mode_count"])
                    modes = [row["effects"][0]["op"] for row in spell.target_schema["modes"].values()]
                    self.assertEqual(["counter_stack_target", "retarget_stack_item", "copy_stack_item"], modes)
                else:
                    spec = OptionalStackTargetChangeSpec(name == "Deflecting Swat")
                    self.assertEqual(list(spec.effects), thaw_value(spell.effects))
                    self.assertEqual(spec.target_schema, thaw_value(spell.target_schema))
                if name == "Deflecting Swat":
                    self.assertIsNone(spell.cost_schema)
                    price = programs["cast.cost"].handlers[0]["alternative_cost"]
                    self.assertEqual(("{0}", "controlled_commander"), (price["cost_text"], price["condition"]["kind"]))

    def test_deflecting_swat_reviewed_and_generated_views_share_canonical_rulings(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.alternative_price_overlay import shadowed_reviewed_zero_price_keys
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.compiler.program_generation import generated_programs, register_generated_programs
        from quorune.preflight import card_semantic_status
        from quorune.semantics import BUILTIN_PACK_DIRECTORY, SemanticRegistry

        card = self.db.lookup("Deflecting Swat", fuzzy=False)
        semantics = SemanticRegistry()
        semantics.load_packs([BUILTIN_PACK_DIRECTORY / "zzz-v080-exact-deck-closure.json"])
        reviewed, = semantics.programs_for_oracle(card.oracle_id)
        rulings = tuple(self.db.rulings(card))
        self.assertEqual(3, len(rulings))
        settings = {"capability_registry": self.registry, "capability_profile": PROFILE}

        # Equal-date imports can expose the same three rulings in a different order.
        ordered = tuple(sorted(rulings, key=lambda row: row.comment, reverse=True))
        with patch.object(self.db, "rulings", return_value=ordered):
            generated = generated_programs(self.db, card, trust_level="trusted", **settings)
            self.assertEqual({reviewed.key}, shadowed_reviewed_zero_price_keys(card, generated, (reviewed,)))
            register_generated_programs(
                self.db, semantics, (card,), **settings,
                promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
                promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
            )
            status = card_semantic_status(card, semantics, db=self.db, **settings)
            program = compile_best_available_card_program(self.db, card, semantic_registry=semantics, **settings)

        current = {ability.event: ability for ability in semantics.programs_for_oracle(card.oracle_id)}
        self.assertEqual({"cast.cost", "resolve"}, set(current))
        for ability in current.values():
            self.assertEqual(reviewed.provenance["source_oracle_hash"], ability.provenance["source_oracle_hash"])
            self.assertEqual(reviewed.provenance["source_rulings_hash"], ability.provenance["source_rulings_hash"])
        self.assertTrue(status["source_hash_match"], status)
        binding = bind_card_program_runtime(program, capability_registry=self.registry, profile=PROFILE)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertEqual("capability_closed", binding["trust_basis"])

        with patch.object(self.db, "rulings", return_value=ordered[:-1]):
            changed = generated_programs(self.db, card, trust_level="trusted", **settings)
        self.assertNotEqual(reviewed.provenance["source_rulings_hash"], changed[0].provenance["source_rulings_hash"])
        self.assertEqual(set(), shadowed_reviewed_zero_price_keys(card, changed, (reviewed,)))

    def test_malformed_policy_and_missing_modal_dependency_fail_closed(self):
        _, programs = self.original_programs("Redirect")
        spell = programs["resolve"]
        effect, = thaw_value(spell.effects)
        schema = thaw_value(spell.target_schema)
        for changes in (
            {"effects": [{**effect, OPTIONAL_STACK_TARGET_CHANGE_FIELD: True}]},
            {"effects": [{**effect, MANDATORY_STACK_TARGET_CHANGE_FIELD: 1}]},
            {"effects": [{**effect, "stack": "$source"}]},
            {"target_schema": {**schema, "source_exclusion": False}},
            {"target_schema": {**schema, "count": 2}},
        ):
            with self.subTest(changes=changes):
                runtime = bind_semantic_program_runtime(replace(spell, **changes),
                    capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(runtime["strict"], runtime)
        _, modal = self.original_programs("Insidious Will")
        spell = modal["resolve"]
        stripped = tuple(value for value in spell.capability_dependencies if value != ANNOUNCEMENT)
        closure = self.registry.closure(stripped, profile=PROFILE).to_dict()
        self.assertTrue(closure["trusted"], closure["blockers"])
        altered = replace(spell, capability_dependencies=stripped, capability_closure=closure,
                          provenance={**spell.provenance, "capability_closure_fingerprint": closure["fingerprint"]})
        result = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile=PROFILE)
        self.assertIn("capability:undeclared_runtime_dependency:" + ANNOUNCEMENT, result["blockers"])
        self.assertFalse(result["strict"], result)

    def _lands(self, game, seat, names):
        for index, name in enumerate(names):
            self.add(game.engine, name, seat=seat, ref=f"optional-{seat}-land-{index}")

    def _spell(self, game, card):
        item, = (item for item in game.state.stack if item.card_object_id == card.object_id)
        return item

    def _cast_mode(self, game, actor, spell, mode, targets):
        self.priority(game, actor)
        offered = self.action(game, actor, spell)
        result = scenario.accepted_action(self, game.act, "pilot:" + actor, {
            "action_id": offered["id"], "modes": [mode], "targets": targets, "pay": "auto",
        })

    def _choice(self, game, actor):
        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        self.assertEqual(("semantic.choice", [actor]), (decision.kind, decision.actors))
        schema = decision.payload_by_actor[actor]["legal_actions"][0]["choice_schema"]
        self.assertTrue(schema["optional"])
        self.assertTrue(schema["may_retain_each_default"])
        return schema

    def _choose(self, game, actor, fields):
        result = scenario.accepted_action(self, game.act, "pilot:" + actor, {"action_id": "choose", **fields})

    def test_actual_redirect_keeps_a_lost_incarnation_or_selects_the_returned_object(self):
        for change in (False, True):
            with self.subTest(changing_target=change):
                game = self.session(77157001 + change)
                growth = self.add(game.engine, "Giant Growth", zone="hand")
                bear = self.add(game.engine, "Ashcoat Bear")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                redirect = self.add(game.engine, "Redirect", seat="C", zone="hand")
                private = self.add(game.engine, "Revitalize", seat="D", zone="hand", ref="optional-private-D")
                self._lands(game, "B", ("Island",))
                self._lands(game, "C", ("Island", "Island"))
                for card in (growth, bear, bounce, redirect):
                    self.assert_closed(game, card)
                scenario.prepare_checkpoint(self, game, mana={"C": 1, "G": 2})
                old_id = bear.logical_object_id
                self.cast(game, "A", growth, [bear.ref])
                original = self._spell(game, growth)
                previous = deepcopy(original.context["target_snapshots"][bear.ref])
                self.cast(game, "B", bounce, [bear.ref])
                self.resolve_top(game)
                self.cast(game, "A", game.state.cards[bear.object_id])
                self.resolve_top(game)
                self.assertNotEqual(old_id, game.state.cards[bear.object_id].logical_object_id)
                self.cast(game, "C", redirect, [original.ref])
                schema = self._choice(game, "C")
                self.assertEqual([bear.ref], schema["default"])
                self.assertIn(bear.ref, schema["target_schema"]["legal_refs"])
                self.assertNotIn(private.ref, json.dumps(game.packet("pilot:C", full=True)))
                for observer in "ABD":
                    self.assertIsNone(game.packet("pilot:" + observer, full=True)["decision"])

                game = self.replay(game, load=True)
                self._choose(game, "C", {"targets": [{"ref": bear.ref}]} if change else {})
                retained = self._spell(game, growth)
                self.assertEqual("A", retained.controller)
                self.assertEqual(not change, previous == retained.context["target_snapshots"][bear.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(5 if change else 2, game.engine._numeric_stat(bear.object_id, "power"))
                self.replay(game, load=True)

    def test_actual_insidious_reselection_keeps_one_illegal_slot_and_original_shares(self):
        game = self.session(77157003)
        twin = self.add(game.engine, "Twin Bolt", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        spell = self.add(game.engine, "Insidious Will", seat="C", zone="hand")
        bear = self.add(game.engine, "Ashcoat Bear", seat="D")
        self._lands(game, "B", ("Island",))
        self._lands(game, "C", ("Island", "Island", "Forest", "Forest"))
        for card in (twin, bounce, spell, bear):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 1, "R": 1})
        action = self.action(game, "A", twin)
        response = {"action_id": action["id"], "targets": ["B", bear.ref], "pay": "auto",
                    "damage_allocation": {"B": 1, bear.ref: 1}}
        self.assertTrue(game.act("pilot:A", response).ok)
        original = self._spell(game, twin)
        prior = deepcopy(original.context["target_snapshots"][bear.ref])
        allocated = deepcopy(original.context["announced_damage_allocation"])
        self.cast(game, "B", bounce, [bear.ref])
        self.resolve_top(game)
        self._cast_mode(game, "C", spell, "mode_2", [original.ref])
        schema = self._choice(game, "C")
        self.assertEqual(["B", bear.ref], schema["default"])
        before = authoritative_state_hash(game.state)
        bad = scenario.rejected_action(self, game.act, "pilot:C", {"action_id": "choose", "targets": ["C"]})
        self.assertEqual(before, authoritative_state_hash(game.state))
        self._choose(game, "C", {"targets": ["C", {"retain": 1}]})
        current = self._spell(game, twin)
        self.assertEqual(["C", bear.ref], current.targets)
        self.assertEqual(prior, current.context["target_snapshots"][bear.ref])
        self.assertEqual(allocated, current.context["announced_damage_allocation"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((40, 39), (game.state.players["B"].life, game.state.players["C"].life))
        self.assertEqual("hand", game.state.cards[bear.object_id].zone)
        self.replay(game, load=True)

    def test_actual_redirect_can_target_a_spell_with_no_announced_targets(self):
        game = self.session(77157004)
        original = self.add(game.engine, "Revitalize", zone="hand")
        redirect = self.add(game.engine, "Redirect", seat="B", zone="hand")
        self._lands(game, "B", ("Island", "Island"))
        for card in (original, redirect):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 1, "W": 1})
        self.cast(game, "A", original)
        original_ref = self._spell(game, original).ref
        self.priority(game, "B")
        offered = self.action(game, "B", redirect)
        self.assertIn(original_ref, offered["target_schema"]["legal_refs"])
        self.cast(game, "B", redirect, [original_ref])
        self.resolve_top(game)
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(43, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_actual_swat_uses_commanders_price_and_announces_ward_to_original_controller(self):
        game = self.session(77157005)
        sorcerer = self.add(game.engine, "Prodigal Sorcerer")
        swat = self.add(game.engine, "Deflecting Swat", seat="B", zone="hand")
        terror = self.add(game.engine, "Tolarian Terror", seat="C")
        commander_id, = [object_id for object_id in game.state.players["B"].zones["command"]
                        if game.state.cards[object_id].is_commander]
        game.engine.move_card(commander_id, "battlefield", controller="B", log=False)
        for card in (sorcerer, swat, terror):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game)
        action, = (row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                   if row["id"].startswith("activate:" + sorcerer.ref + ":"))
        accepted = game.act("pilot:A", {"action_id": action["id"], "targets": ["D"], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        ability, = (item for item in game.state.stack if item.kind == "activated_ability")

        self.priority(game, "B")
        offered = self.action(game, "B", swat)
        free, = offered["cost_options"]
        accepted = game.act("pilot:B", {"action_id": offered["id"], "targets": [ability.ref],
                                       "cost_option": free["id"], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(free["id"], self._spell(game, swat).context["cost_option"])
        schema = self._choice(game, "B")
        self.assertEqual(["D"], schema["default"])
        self._choose(game, "B", {"targets": [terror.ref]})
        ward, = (item for item in game.state.stack if item.semantic_key == "builtin:ward")
        self.assertEqual(("C", "A", ability.ref), (ward.controller, ward.context["payer"], ward.context["target_stack"]))
        pending = self.resolve(game)
        self.assertEqual(["A"], pending.actors)
        self._choose(game, "A", {"pay": False})
        self.assertIsNone(self.resolve(game))
        self.assertEqual((0, 40), (game.state.cards[terror.object_id].marked_damage, game.state.players["D"].life))
        self.replay(game, load=True)

    def test_actual_insidious_counter_and_copy_siblings_are_still_executable(self):
        for mode in ("mode_1", "mode_3"):
            with self.subTest(mode=mode):
                game = self.session(77157006 if mode == "mode_1" else 77157007)
                shock = self.add(game.engine, "Shock", zone="hand")
                will = self.add(game.engine, "Insidious Will", seat="C", zone="hand")
                self._lands(game, "C", ("Island", "Island", "Forest", "Forest"))
                for card in (shock, will):
                    self.assert_closed(game, card)
                scenario.prepare_checkpoint(self, game, mana={"R": 1})
                self.cast(game, "A", shock, ["D"])
                self._cast_mode(game, "C", will, mode, [self._spell(game, shock).ref])
                if mode == "mode_3":
                    choice = self._choice(game, "C")
                    self.assertEqual(["D"], choice["default"])
                    self._choose(game, "C", {"targets": ["B"]})
                    copy, = (item for item in game.state.stack if item.kind == "spell_copy")
                    self.assertEqual(("C", ["B"]), (copy.controller, copy.targets))
                self.assertIsNone(self.resolve(game))
                expected = 38 if mode == "mode_3" else 40
                self.assertEqual((expected, expected), (game.state.players["B"].life, game.state.players["D"].life))
                self.replay(game, load=True)

    def test_actual_legacy_price_key_cannot_authorize_an_unoffered_free_cast(self):
        game = self.session(77157008)
        original = self.add(game.engine, "Shock", zone="hand")
        swat = self.add(game.engine, "Deflecting Swat", seat="B", zone="hand")
        self._lands(game, "B", ("Mountain", "Forest", "Forest"))
        for card in (original, swat):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"R": 1})
        self.cast(game, "A", original, ["D"])
        subject = self._spell(game, original).ref
        self.priority(game, "B")
        action = self.action(game, "B", swat)
        option, = action["cost_options"]
        self.assertEqual("mana", option["kind"])
        command = {"action_id": action["id"], "targets": [subject], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        declined = scenario.rejected_action(self, game.act, "pilot:B", {**command, "cost_option": "commander_free"})
        self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = scenario.accepted_action(self, game.act, "pilot:B", {**command, "cost_option": option["id"]})
        self._choice(game, "B")
        self._choose(game, "B", {})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(38, game.state.players["D"].life)
        self.replay(game, load=True)

    def test_missing_optional_lowering_keeps_every_original_unready(self):
        with patch("quorune.compiler.resolution_effect_templates._optional_stack_target_change_template", return_value=None):
            for name in NAMES:
                victim, _ = register_card(self.db, self.registry, name)
                self.assertFalse(victim["strict_capability_ready"], victim)
            control, _ = register_card(self.db, self.registry, "Revitalize")
            self.assertTrue(control["strict_capability_ready"], control["blockers"])

    def test_verified_withdrawals_require_optional_target_and_announcement_owners(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        for capability in ("target.revalidate_resolution", ANNOUNCEMENT):
            with self.subTest(capability=capability):
                candidate = deepcopy(raw)
                next(row for row in candidate["capabilities"] if row["id"] == capability).update(
                    status="blocked", blockers=["Optional target change authority withdrawn"])
                registry = build_verified_capability_registry(candidate, declaration_source=declarations, discovered_test_ids=known)
                closure = registry.closure((capability,), profile=PROFILE)
                self.assertIn("status:" + capability + ":blocked", closure.blockers)
                self.assertFalse(any("unverified" in blocker for blocker in closure.blockers))
                for name in NAMES:
                    binding, _ = register_card(self.db, registry, name)
                    self.assertFalse(binding["strict_capability_ready"], binding)
                unaffected, _ = register_card(self.db, registry, "Revitalize")
                self.assertTrue(unaffected["strict_capability_ready"], unaffected["blockers"])


class OriginalCoinSpellControlTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        specs = [
            ("Pivot on the Toss", "Instant", "Choose target spell, then flip a coin. If you win the flip, "
             "gain control of that spell and you may choose new targets for it. If you lose the flip, counter that spell."),
            ("Send Home the Porter", "Instant", "Return target creature to its owner's hand."),
            ("Night Porter", "Artifact Creature — Golem", ""),
        ]
        data = {"schema_version": 1, "fixture_kind": "public_exact-list_card_data",
                "source": "Original coin control and exact same-target opponents", "rulings": [],
                "cards": [
            {"oracle_id": f"00000000-0000-4000-8000-{124901 + i:012d}", "name": name, "mana_cost": "{0}", "cmc": 0,
             "type_line": type_line, "oracle_text": oracle_text, "colors": [], "color_identity": [],
             "power": "2" if "Creature" in type_line else None, "toughness": "2" if "Creature" in type_line else None,
             "layout": "normal", "keywords": [], "legalities": {"commander": "legal"}}
            for i, (name, type_line, oracle_text) in enumerate(specs)]}
        fixture = folder / "coin-same-spell.json"
        fixture.write_text(json.dumps(data), encoding="utf-8")
        path = folder / "coin-same-spell.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Original targeted spell toss", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def _cast_spell(self, seed):
        from quorune.rules.random_selection import flip_fixed_coin

        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        toss = self.add(game.engine, "Pivot on the Toss", zone="hand")
        bounce = self.add(game.engine, "Send Home the Porter", seat="B", zone="hand")
        first = self.add(game.engine, "Night Porter")
        other = self.add(game.engine, "Night Porter", seat="C", ref="alternate-bounce-target")
        for card in (toss, bounce):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game)
        self.cast_for(game, "B", bounce, [first.ref])
        target = game.state.stack[-1]
        self.cast_for(game, "A", toss, [target.ref])
        source = game.state.stack[-1]
        won = flip_fixed_coin(seed=game.state.config.seed, instruction_key=f"{source.ref}|0", seat="A")
        return game, source, target, first, other, won

    def _verify_result(self, data):
        from quorune.record import authoritative_state_hash

        game, source, target, first, other, won = data
        choice = self.resolve(game)
        if won:
            self.assertIsNotNone(choice)
            self.assertEqual(("semantic.choice", ["A"]), (choice.kind, choice.actors))
            self.assertEqual("A", game.state.stack[0].controller)
            self.assertEqual(target.ref, game.state.stack[0].ref)
            self.assertEqual([first.ref], game.state.stack[0].targets)
            game = self.replay(game, load=True)
            command = {"action_id": "choose", "targets": [{"ref": other.ref}]}
            saved = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:B", command).ok)
            self.assertEqual(saved, authoritative_state_hash(game.state))
            changed = scenario.accepted_action(self, game.act, "pilot:A", command)
            self.assertIsNone(self.resolve(game))
            self.assertEqual("hand", game.state.cards[other.object_id].zone)
        else:
            self.assertIsNone(choice)
            self.assertEqual("graveyard", game.state.cards[target.card_object_id].zone)
            self.assertEqual("battlefield", game.state.cards[other.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[first.object_id].zone)
        flips = [event for event in game.state.events if event.code == "coin.flip"]
        self.assertEqual(1, len(flips))
        self.assertEqual((source.ref, target.ref, won), (flips[0].details["source"], flips[0].details["target"], flips[0].details["won"]))
        self.replay(game, load=True)

    def test_original_win_takes_control_and_can_retarget_while_loss_counters(self):
        outcomes = {}
        for seed in range(124900, 124916):
            prepared = self._cast_spell(seed)
            outcomes.setdefault(prepared[-1], prepared)
            if len(outcomes) == 2:
                break
        self.assertEqual({False, True}, set(outcomes))
        for flip, prepared in outcomes.items():
            with self.subTest(won=flip):
                self._verify_result(prepared)

    def test_switching_coin_result_is_caught_by_the_same_stack_target_witness(self):
        from unittest.mock import patch
        from quorune.rules import coin_stack_control as owner

        self._verify_result(self._cast_spell(124900))
        actual = owner.flip_fixed_coin
        untouched = self._cast_spell(124900)
        with patch.object(owner, "flip_fixed_coin", side_effect=lambda **args: not actual(**args)):
            with self.assertRaises(AssertionError):
                self._verify_result(untouched)

    def test_coin_spell_control_scope_requires_independent_authority(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime

        specifications = [('Pivot on the Toss', 'random.coin.target_spell_control_or_counter')]
        for index, (name, capability) in enumerate(specifications):
            with self.subTest(name=name):
                game = self.session(125890 + index)
                source = self.add(game.engine, name, zone="hand")
                self.assert_closed(game, source)
                program, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                            if capability in p.capability_dependencies]
                retained = tuple(c for c in program.capability_dependencies if c != capability)
                without = replace(program, capability_dependencies=retained,
                    capability_closure=self.registry.closure(retained, profile="commander_review").to_dict())
                self.assertFalse(bind_semantic_program_runtime(
                    without, capability_registry=self.registry, profile="commander_review")["strict"])


class GreatestRevealTargetChangeTests(InheritedNativeFixture, unittest.TestCase):
    name = "Psychic Battle"
    setUpClass = native_database_setup(
        filename="greatest-reveal.sqlite3", deck_name="Choosing targets", land="Generic Bound Plains",
        sources=(
            "bound-effect-program-cards.json", "pinned-ci-backfill-part-01-cards.json",
            "ability-label-composition-cards.json", "ability-source-counter-cards.json",
            "activation-public-state-cards.json", "additional-conditional-modifier-cards.json",
            "crime-cards.json", "designation-prevention-cards.json", "empty-battlefield-condition-cards.json",
            "fixed-stack-spell-copy-cards.json", "mandatory-single-stack-target-change-cards.json",
            "source-attack-alone-cards.json", "fixed-emblem-event-cards.json", "activation-paid-result-slot-cards.json",
            "activation-restriction-material-cards.json", "activated-self-transform-cards.json",
            "revealed-top-card-mana-value-cards.json", "creature-exchange-energy-cards.json",
            "additional-beginning-originals-cards.json", "cast-spell-suspend-cards.json",
            "activation-paid-sacrifice-stat-cards.json", "all-blocker-requirement-cards.json",
            "any-number-target-cards.json",
        ),
    )
    _spell = OptionalStackTargetChangeTests._spell
    _cast_mode = OptionalStackTargetChangeTests._cast_mode
    _choice = OptionalStackTargetChangeTests._choice
    _choose = OptionalStackTargetChangeTests._choose
    _lands = OptionalStackTargetChangeTests._lands

    def _scene(self, tops=None, sources="B", seed=839510):
        game = self.session(seed)
        for index, seat in enumerate(sources):
            card = self.add(game.engine, self.name, seat=seat, ref=f"battle-{index}")
            self.assert_closed(game, card)
        for seat, name in ({"C": "Tolarian Terror"} if tops is None else tops).items():
            self.add(game.engine, name, seat=seat, ref=f"top-{seat}", zone="library")
        return game

    def _announce(self, game, targets=("B",)):
        twin = len(targets) == 2
        spell = self.add(game.engine, "Twin Bolt" if twin else "Shock", zone="hand")
        scenario.prepare_checkpoint(self, game, spell, mana={"R": 1, "C": int(twin)})
        command = {"action_id": self.action(game, "A", spell)["id"], "targets": list(targets), "pay": "auto"}
        if twin:
            command["damage_allocation"] = dict.fromkeys(targets, 1)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        return self._spell(game, spell)

    def _triggers(self, game):
        return [item for item in game.state.stack if item.context.get("event") == TARGET_CHOICE_EVENT]

    def _reveals(self, game):
        return [event.details for event in game.state.events if event.code == "library.top.reveal"]

    def _reject(self, game, actor, command):
        before = authoritative_state_hash(game.state)
        scenario.rejected_action(self, game.act, "pilot:" + actor, command)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_targetchange_pinned_face_and_rulings(self):
        card = self.db.lookup(self.name, fuzzy=False)
        self.assertEqual(("79f0d763-5a71-470a-867f-86fc72e9db6d", "{3}{U}{U}", "Enchantment"),
                         (card.oracle_id, card.mana_cost, card.type_line))
        self.assertEqual({
            "You can't change the number of targets, choose an illegal target, or make something get targeted more than once.",
            "An empty library will have no card to reveal, so a player with an empty library has no card to compare. "
            "The effect looks for the highest cost card of the cards that actually are revealed.",
            "You can change all, some, or none of the targets.",
            "The mana value of a split card is determined by the combined mana cost of its two halves.",
        }, {row.comment for row in self.db.rulings(card)})

    def test_targetchange_generated_binding_and_profiles(self):
        card = self.db.lookup(self.name, fuzzy=False)
        binding, semantics = register_card(self.db, self.registry, self.name)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        program, = semantics.programs_for_oracle(card.oracle_id)
        self.assertTrue(program_has_declared_complete_source_admission(program))
        self.assertEqual((TARGET_CHOICE_EVENT, "battlefield"), (program.event, program.active_zone))
        for profile in ("commander_review", "traditional", "commander_duel"):
            ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            self.assertEqual(GREATEST_REVEAL_OP, ir.faces[0].nodes[0].effects[0]["op"])

    def test_targetchange_one_or_many_slots(self):
        for targets in (("D",), ("B", "D")):
            game = self._scene()
            spell = self._announce(game, targets)
            trigger, = self._triggers(game)
            self.assertEqual(spell.stack_id, trigger.context["stack_id"])
            self.assertEqual(list(targets), self._choice(game, "C")["default"])
            self._choose(game, "C", {"targets": ["A", "C"][:len(targets)]})
            self.assertEqual(["A", "C"][:len(targets)], game.state.stack[0].targets)
            self.assertFalse(self._triggers(game))
            self.assertIsNone(self.resolve(game))
            self.assertEqual(39 if len(targets) == 2 else 38, game.state.players["A"].life)

    def test_targetchange_neutral_compiler_and_wire_migration(self):
        card = self.db.lookup(self.name, fuzzy=False)
        renamed = replace(card, name="Library Jury", oracle_text=card.oracle_text.replace(self.name, "Library Jury"))
        for record in (card, renamed):
            ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
            node, = ir.faces[0].nodes
            self.assertEqual(("front:n1", TARGET_CHOICE_EVENT, True, record.name),
                             (node.node_id, node.event, node.lowerable, node.effects[0]["excluded_name"]))
            self.assertEqual(record.oracle_text, node.text)
        for change in ("greatest mana value", "may change", "two or more", "doesn't trigger"):
            bad = replace(renamed, oracle_text=renamed.oracle_text.replace(change, "instead"))
            self.assertNotEqual("exact", compile_oracle_card(bad, capability_registry=self.registry).status)

    def test_targetchange_withdrawal_and_malformed_contracts(self):
        from quorune.rules.stack_target_change_shapes import GREATEST_REVEAL_DEPENDENCIES
        card = self.db.lookup(self.name)
        _, semantics = register_card(self.db, self.registry, self.name)
        program, = semantics.programs_for_oracle(card.oracle_id)
        for dependency in GREATEST_REVEAL_DEPENDENCIES:
            self.assert_shared_capability_required(card.oracle_id, dependency)
        for change in ({"stack": "$target.0"}, {"excluded_name": ""}, {"greatest_reveal_change": True}):
            changed = replace(program, effects=[{**program.effects[0], **change}])
            self.assertFalse(bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)["strict"])

    def test_targetchange_unique_leader_each_seat(self):
        for seat in "ABCD":
            game = self._scene({seat: "Ashcoat Bear"})
            self._announce(game)
            self.assertEqual(["B"], self._choice(game, seat)["default"])
            self._choose(game, seat, {"targets": ["D"]})
            self.assertIsNone(self.resolve(game))
            self.assertEqual(38, game.state.players["D"].life)

    def test_targetchange_two_way_three_way_ties(self):
        for seats in ("AB", "BCD"):
            game = self._scene(dict.fromkeys(seats, "Ashcoat Bear"))
            self._announce(game)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(4, len(self._reveals(game)))
            self.assertEqual(38, game.state.players["B"].life)
            self.assertFalse(any(e.code == "stack.retarget" for e in game.state.events))

    def test_targetchange_empty_and_zero(self):
        for empty in ("ABD", "ABCD"):
            game = self._scene({})
            for seat in empty:
                for obj in list(game.state.players[seat].zones["library"]):
                    game.engine.move_card(obj, "hand", log=False)
            self._announce(game)
            if empty == "ABD":
                self._choice(game, "C")
                self._choose(game, "C", {"targets": ["A"]})
            self.assertIsNone(self.resolve(game))
            self.assertEqual(4 - len(empty), len(self._reveals(game)))
            self.assertEqual(38, game.state.players["A" if len(empty) == 3 else "B"].life)

    def test_targetchange_current_tops_and_order(self):
        game = self._scene({"A": "Shock", "D": "Ashcoat Bear"})
        self._announce(game)
        top = self.add(game.engine, "Insidious Will", zone="library", seat="B")
        before = {s: list(p.zones["library"]) for s, p in game.state.players.items()}
        self._choice(game, "B")
        self.assertEqual(top.printed_name, self._reveals(game)[1]["card"])
        self.assertEqual(before, {s: p.zones["library"] for s, p in game.state.players.items()})

    def test_targetchange_simultaneous_reveal_notifications(self):
        game = self._scene()
        self._announce(game)
        seen = []
        actual = game.engine.reveal_library_cards_intent

        def observe(intent, **options):
            seen.append((intent.player, intent.refs_top_first, intent.public))
            return actual(intent, **options)

        with patch.object(game.engine, "reveal_library_cards_intent", side_effect=observe):
            self._choice(game, "C")
        self.assertEqual(list("ABCD"), [p for p, _, _ in seen])
        self.assertTrue(all(public and len(refs) == 1 for _, refs, public in seen))
        self.assertEqual(list("ABCD"), [row["player"] for row in self._reveals(game)])

    def test_targetchange_split_and_variable_costs(self):
        game = self._scene({"A": "Blaze", "B": "Revitalize", "D": "Fire // Ice"})
        self._announce(game)
        self._choice(game, "D")
        self.assertEqual("Fire // Ice", self._reveals(game)[-1]["card"])
        self._choose(game, "D", {"targets": ["C"]})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(38, game.state.players["C"].life)

    def test_targetchange_front_face_and_cost_changes(self):
        game = self._scene({"A": "Bala Ged Recovery // Bala Ged Sanctuary", "D": "Ashcoat Bear"})
        self._announce(game)
        self._choice(game, "A")
        self.assertEqual("Bala Ged Recovery", self._reveals(game)[0]["card"])
        self._choose(game, "A", {})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(38, game.state.players["B"].life)

    def test_targetchange_partial_and_complete_edits(self):
        for selection, expected in (([{"retain": 0}, "C"], ["B", "C"]), (["D", "A"], ["D", "A"])):
            game = self._scene()
            original = self._announce(game, ("B", "D"))
            allocation = deepcopy(original.context["announced_damage_allocation"])
            self._choice(game, "C")
            self._choose(game, "C", {"targets": selection})
            self.assertEqual(expected, game.state.stack[0].targets)
            self.assertEqual(allocation, game.state.stack[0].context["announced_damage_allocation"])

    def test_targetchange_duplicate_rejection_and_retention(self):
        game = self._scene()
        self._announce(game, ("B", "D"))
        self._choice(game, "C")
        for targets in (["A", "A"], [{"retain": 0}, "B"], [{"retain": 1}, "B"]):
            self._reject(game, "C", {"action_id": "choose", "targets": targets})
        self._choose(game, "C", {"targets": [{"retain": 0}, {"retain": 1}]})
        self.assertEqual(["B", "D"], game.state.stack[0].targets)
        self.assertFalse(any(e.code == "stack.retarget" for e in game.state.events))

    def test_targetchange_group_counts_and_modes(self):
        game = self._scene()
        self._announce(game, ("B", "D"))
        schema = self._choice(game, "C")
        group, = schema["target_schema"]["groups"]
        self.assertEqual((2, 2), (group["min"], group["max"]))
        for targets in (["A"], ["A", "C", "D"], {"wrong": ["B", "C"]}):
            self._reject(game, "C", {"action_id": "choose", "targets": targets})
        self._choose(game, "C", {"targets": {group["id"]: ["C", "D"]}})
        self.assertEqual(["C", "D"], game.state.stack[0].targets)

    def test_targetchange_actual_chooser_and_control(self):
        game = self._scene()
        original = self._announce(game)
        trigger, = self._triggers(game)
        self.assertEqual(("A", "A", "B"), (trigger.context["chooser"], trigger.context["stack_controller"], trigger.controller))
        self._choice(game, "C")
        self._choose(game, "C", {"targets": ["D"]})
        self.assertEqual(("A", original.ref), (game.state.stack[0].controller, game.state.stack[0].ref))
        self.assertEqual(["C"], [e.actor for e in game.state.events if e.code == "stack.retarget"])

    def test_targetchange_two_sources_apnap(self):
        game = self._scene(sources="DA")
        original = self._announce(game)
        self.assertEqual(["A", "D"], [row.controller for row in self._triggers(game)])
        self.assertEqual([original.ref] * 2, [row.context["stack"] for row in self._triggers(game)])
        self.assertFalse(self._reveals(game))

    def test_targetchange_two_independent_resolutions(self):
        game = self._scene(sources="BD")
        self._announce(game)
        self._choice(game, "C")
        self._choose(game, "C", {"targets": ["D"]})
        game.engine.move_card("fixture:top-C", "hand", log=False)
        self.add(game.engine, "Revitalize", seat="A", zone="library")
        self.assertEqual(["D"], self._choice(game, "A")["default"])
        self.assertEqual(8, len(self._reveals(game)))
        self._choose(game, "A", {"targets": ["C"]})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(38, game.state.players["C"].life)

    def test_targetchange_wrong_responder_and_replay(self):
        game = self._scene()
        self._announce(game)
        self._choice(game, "C")
        command = {"action_id": "choose", "targets": ["D"]}
        self._reject(game, "B", command)
        game = self.replay(game, load=True)
        self._reject(game, "A", command)
        scenario.accepted_action(self, game.act, "pilot:C", command)
        self._reject(game, "C", command)
        self.assertEqual(["D"], game.state.stack[0].targets)

    def test_targetchange_tampered_selection_and_costs(self):
        game = self._scene()
        self._announce(game)
        self._choice(game, "C")
        for fields in ({"pay": "auto"}, {"cost_option": "free"}, {"modes": ["mode_2"]}, {"targets": ["unknown"]}):
            self._reject(game, "C", {"action_id": "choose", "targets": ["D"], **fields})
        self._choose(game, "C", {"targets": ["A"]})
        self.assertEqual(4, len(self._reveals(game)))

    def test_targetchange_concession_and_resume(self):
        game = self._scene()
        self._announce(game)
        self._choice(game, "C")
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:C", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertNotIn("C", game.engine.active_seats)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((4, 38), (len(self._reveals(game)), game.state.players["B"].life))
        self.replay(game)

    def test_targetchange_multiplayer_active_seats(self):
        game = self._scene({"C": "Ashcoat Bear", "D": "Tolarian Terror"})
        self._announce(game)
        self.priority(game, "D")
        scenario.accepted_action(self, game.act, "pilot:D", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self._choice(game, "C")
        self.assertEqual(list("ABC"), [row["player"] for row in self._reveals(game)])

    def test_targetchange_pilot_spectator_packets(self):
        game = self._scene()
        self._announce(game)
        self._choice(game, "C")
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = game.packet(principal, full=True)
            self.assertIn("C revealed Tolarian Terror.", json.dumps(packet))
            self.assertEqual(principal == "pilot:C", bool(packet.get("decision")))
            self.assertNotIn("_prior_assignment", json.dumps(packet))

    def test_targetchange_private_choice_and_hidden_zones(self):
        game = self._scene({})
        self.add(game.engine, "Ashcoat Bear", zone="library", ref="concealed-bottom")
        self.add(game.engine, "Revitalize", zone="library", ref="public-top")
        self.add(game.engine, "Insidious Will", zone="hand", seat="D", ref="concealed-hand")
        self._announce(game)
        self._choice(game, "A")
        for principal in ("pilot:C", "spectator"):
            visible = json.dumps(game.packet(principal, full=True))
            for private in ("concealed-bottom", "concealed-hand", "Ashcoat Bear", "Insidious Will"):
                self.assertNotIn(private, visible)
            self.assertIn("A revealed Revitalize.", visible)

    def test_targetchange_save_load_replay(self):
        game = self._scene()
        self._announce(game, ("B", "D"))
        game = self.replay(game, load=True)
        self._choice(game, "C")
        game = self.replay(game, load=True)
        self._choose(game, "C", {"targets": ["A", {"retain": 1}]})
        self.assertIsNone(self.resolve(game))
        self.assertEqual([39, 40, 40, 39], [game.state.players[s].life for s in "ABCD"])
        self.assertEqual(4, len(self._reveals(game)))
        self.replay(game)

    def _fault(self, game, code, actor, command):
        from quorune.errors import GameRuleError
        actual = game.engine._log
        reached = []

        def interrupt(seat, event, *args, **kwargs):
            result = actual(seat, event, *args, **kwargs)
            if event == code:
                reached.append((len(self._reveals(game)), tuple(game.state.stack[0].targets)))
                raise GameRuleError("Test interrupted after committed notification")
            return result

        with patch.object(game.engine, "_log", side_effect=interrupt):
            self._reject(game, actor, command)
        return reached

    def test_targetchange_rollback_after_reveal(self):
        game = self._scene()
        self._announce(game)
        for _ in range(3):
            scenario.accepted_action(self, game.act, game.pending_principals()[0], {"action_id": "pass"})
        actor = game.state.pending_decision.actors[0]
        self.assertEqual([(1, ("B",))], self._fault(game, "library.top.reveal", actor, {"action_id": "pass"}))
        self.assertFalse(self._reveals(game))
        self._choice(game, "C")
        self.assertEqual(4, len(self._reveals(game)))
        self.replay(game)

    def test_targetchange_rollback_after_retarget(self):
        game = self._scene()
        self._announce(game)
        self._choice(game, "C")
        cmd = {"action_id": "choose", "targets": ["D"]}
        self.assertEqual([(4, ("D",))], self._fault(game, "stack.retarget", "C", cmd))
        self.assertEqual(["B"], game.state.stack[0].targets)
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:C", cmd)
        self.assertEqual(4, len(self._reveals(game)))
        self.assertEqual(1, sum(e.code == "stack.retarget" for e in game.state.events))
        self.replay(game)

    def test_targetchange_same_name_multiple_sources(self):
        game = self._scene(sources="BD")
        self._announce(game)
        for remaining, target in ((1, "D"), (0, "C")):
            self._choice(game, "C")
            self._choose(game, "C", {"targets": [target]})
            self.assertEqual(remaining, len(self._triggers(game)))
        self.assertEqual(["C"], game.state.stack[0].targets)
        self.assertEqual(8, len(self._reveals(game)))

    def test_targetchange_cancelled_and_illegal_announcements(self):
        game = self._scene()
        bolt = self.add(game.engine, "Shock", zone="hand")
        scenario.prepare_checkpoint(self, game, bolt, mana={"R": 1})
        action = self.action(game, "A", bolt)["id"]
        for targets in ([], ["B", "D"], ["battle-0"]):
            self._reject(game, "A", {"action_id": action, "targets": targets, "pay": "auto"})
        self.assertFalse(game.state.stack)
        self.assertFalse(self._reveals(game))
        self.assertEqual(1, game.state.players["A"].mana_pool["R"])

    def test_targetchange_independent_revalidation(self):
        game = self._scene()
        self._announce(game)
        self._choice(game, "C")
        game.state.stack[0].targets = ["A"]
        self._reject(game, "C", {"action_id": "choose", "targets": ["D"]})
        self.assertEqual(["A"], game.state.stack[0].targets)
        self.assertEqual(4, len(self._reveals(game)))

    def test_targetchange_ward_and_other_watchers(self):
        game = self._scene()
        ward = self.add(game.engine, "Tolarian Terror", seat="D", ref="ward")
        spell = self._announce(game)
        self._choice(game, "C")
        self._choose(game, "C", {"targets": [ward.ref]})
        trigger, = (row for row in game.state.stack if row.semantic_key == "builtin:ward")
        self.assertEqual(("D", "A", spell.ref), (trigger.controller, trigger.context["payer"], trigger.context["target_stack"]))
        self.assertFalse(self._triggers(game))
        self.assertEqual(["A"], self.resolve(game).actors)
        self._choose(game, "A", {"pay": False})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, game.state.cards[ward.object_id].marked_damage)

    def test_targetchange_non_targeting_and_zero_choices(self):
        for name, mana in (("Generic Any Tap", {"U": 1}), ("Revitalize", {"C": 1, "W": 1})):
            game = self._scene()
            spell = self.add(game.engine, name, zone="hand")
            scenario.prepare_checkpoint(self, game, spell, mana=mana)
            self.cast(game, "A", spell, [])
            self.assertFalse(self._triggers(game))
            self.assertIsNone(self.resolve(game))
            self.assertFalse(self._reveals(game))

    def _activate(self, game, source, target):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next(a for a in actions if a["id"].startswith(f"activate:{source.ref}:")
                     and target in a.get("target_schema", {}).get("legal_refs", ()))
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": offer["id"], "targets": [target], "pay": "auto"})

    def test_targetchange_spell_and_activation_payment(self):
        game = self._scene()
        source = self.add(game.engine, "Prodigal Sorcerer")
        self.add(game.engine, "Fervor")
        scenario.prepare_checkpoint(self, game, source)
        self._activate(game, source, "D")
        self.assertTrue(game.state.cards[source.object_id].tapped)
        trigger, = self._triggers(game)
        self.assertEqual("activated_ability", trigger.context["stack_kind"])
        self._choice(game, "C")
        self._choose(game, "C", {"targets": ["B"]})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(39, game.state.players["B"].life)
        game = self._scene()
        self._announce(game)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual("spell", self._triggers(game)[0].context["stack_kind"])

    def test_targetchange_ability_copy_and_retarget_sources(self):
        game = self._scene({})
        source = self.add(game.engine, "Prodigal Sorcerer")
        self.add(game.engine, "Fervor")
        copier = self.add(game.engine, "Lithoform Engine")
        scenario.prepare_checkpoint(self, game, copier, source, mana={"C": 2})
        self._activate(game, source, "D")
        self.resolve_top(game)
        original, = game.state.stack
        self._activate(game, copier, original.ref)
        self.resolve_top(game)
        self.assertEqual(["A"], self.resolve(game).actors)
        self._choose(game, "A", {"targets": ["C"]})
        trigger, = self._triggers(game)
        self.assertEqual("activated_ability", trigger.context["stack_kind"])
        self.assertNotEqual(original.ref, trigger.context["stack"])
        self.assertEqual(original.ref, game.state.stack[1].context["copied_from_stack"])
        self.assertEqual(game.state.stack[1].ref, trigger.context["stack"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual([39, 39], [game.state.players[s].life for s in "CD"])
        self.replay(game)

    def test_targetchange_inherited_and_new_copy_targets(self):
        for change in (False, True):
            game = self._scene({})
            will = self.add(game.engine, "Insidious Will", seat="C", zone="hand")
            self._lands(game, "C", ("Island", "Island", "Forest", "Forest"))
            original = self._announce(game)
            self.resolve_top(game)
            self._cast_mode(game, "C", will, "mode_3", [original.ref])
            self.resolve_top(game)
            self._choice(game, "C")
            self._choose(game, "C", {"targets": ["D"]} if change else {})
            copy, = (item for item in game.state.stack if item.kind == "spell_copy")
            self.assertEqual(["D" if change else "B"], copy.targets)
            self.assertEqual([copy.ref] if change else [], [t.context["stack"] for t in self._triggers(game)])
            self.assertIsNone(self.resolve(game))
            self.assertEqual(38 if change else 36, game.state.players["B"].life)
            self.replay(game)

    def test_targetchange_repeated_same_subject(self):
        game = self._scene({})
        second = self.add(game.engine, "Shock", ref="second", zone="hand", seat="D")
        self.add(game.engine, "Mountain", seat="D")
        first = self._announce(game)
        self.cast(game, "D", second, ["B"])
        self.assertEqual([first.ref, self._spell(game, second).ref], [t.context["stack"] for t in self._triggers(game)])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((8, 36), (len(self._reveals(game)), game.state.players["B"].life))

    def test_targetchange_trigger_target_selection(self):
        game = self._scene()
        creature = self.add(game.engine, "Ravenous Chupacabra", zone="hand")
        first = self.add(game.engine, "Ashcoat Bear", seat="B", ref="first")
        second = self.add(game.engine, "Ashcoat Bear", seat="D", ref="second")
        scenario.prepare_checkpoint(self, game, creature, mana={"B": 2, "C": 2})
        self.cast(game, "A", creature)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        self.assertFalse(self._triggers(game))
        self._choose(game, "A", {"targets": [first.ref]})
        trigger, = self._triggers(game)
        self.assertEqual("triggered_ability", trigger.context["stack_kind"])
        self._choice(game, "C")
        self._choose(game, "C", {"targets": [second.ref]})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[second.object_id].zone)
        self.replay(game)

    def test_targetchange_original_controller_legality(self):
        game = self._scene()
        spell = self.add(game.engine, "Cloudshift", zone="hand")
        first = self.add(game.engine, "Ashcoat Bear", ref="first")
        own = self.add(game.engine, "Ashcoat Bear", ref="own")
        other = self.add(game.engine, "Ashcoat Bear", seat="C", ref="other")
        scenario.prepare_checkpoint(self, game, spell, mana={"W": 1})
        self.cast(game, "A", spell, [first.ref])
        legal = self._choice(game, "C")["target_schema"]["legal_refs"]
        self.assertIn(own.ref, legal)
        self.assertNotIn(other.ref, legal)
        self._reject(game, "C", {"action_id": "choose", "targets": [other.ref]})
        self._choose(game, "C", {"targets": [own.ref]})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.cards[own.object_id].zone_change_counter)

    def test_targetchange_decline_and_no_alternatives(self):
        game = self._scene()
        self._announce(game)
        self._choice(game, "C")
        self._choose(game, "C", {})
        self.assertEqual(["B"], game.state.stack[0].targets)
        game = self._scene()
        spell = self.add(game.engine, "Giant Growth", zone="hand")
        only = self.add(game.engine, "Ashcoat Bear")
        scenario.prepare_checkpoint(self, game, spell, mana={"G": 1})
        self.cast(game, "A", spell, [only.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(4, len(self._reveals(game)))
        self.assertEqual(5, game.engine._numeric_stat(only.object_id, "power"))

    def test_targetchange_blink_and_later_edit(self):
        game = self._scene()
        bear = self.add(game.engine, "Ashcoat Bear")
        self._announce(game, (bear.ref,))
        original = game.state.stack[0].context["target_snapshots"][bear.ref]
        game.engine.move_card(bear.object_id, "exile", log=False)
        game.engine.move_card(bear.object_id, "battlefield", controller="A", log=False)
        self._choice(game, "C")
        self._choose(game, "C", {"targets": [{"ref": bear.ref}]})
        self.assertNotEqual(original, game.state.stack[0].context["target_snapshots"][bear.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)

    def test_targetchange_joint_legality_and_snapshots(self):
        game = self._scene()
        bear = self.add(game.engine, "Ashcoat Bear")
        original = self._announce(game, (bear.ref, "B"))
        old = deepcopy(original.context["target_snapshots"][bear.ref])
        game.engine.move_card(bear.object_id, "hand", log=False)
        self._choice(game, "C")
        self._reject(game, "C", {"action_id": "choose", "targets": ["D", {"ref": bear.ref}]})
        self._choose(game, "C", {"targets": [{"retain": 0}, "D"]})
        self.assertEqual(old, game.state.stack[0].context["target_snapshots"][bear.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(39, game.state.players["D"].life)

    def test_targetchange_counter_and_original_gone(self):
        for answer, index in (("Stifle", 1), ("Counterspell", 0)):
            game = self._scene({})
            card = self.add(game.engine, answer, zone="hand", seat="D")
            self._lands(game, "D", ("Island", "Island"))
            self._announce(game)
            self.cast(game, "D", card, [game.state.stack[index].ref])
            self.assertEqual(2, len(self._triggers(game)))
            self.resolve_top(game)
            self.resolve_top(game)
            self.assertEqual(1 - index, len(self._triggers(game)))
            self.assertIsNone(self.resolve(game))
            self.assertEqual(4 if index else 8, len(self._reveals(game)))
            self.assertEqual(38 if index else 40, game.state.players["B"].life)
            self.replay(game)

    def test_targetchange_removed_object_and_similar_spell(self):
        game = self._scene()
        first = self._announce(game)
        # A same-named replacement at the old public ref cannot inherit this grant.
        first.stack_id = first.stack_id[::-1]
        self.resolve_top(game)
        self.assertEqual(4, len(self._reveals(game)))
        self.assertEqual(["B"], game.state.stack[0].targets)
        self.assertFalse(any(e.code == "stack.retarget" for e in game.state.events))

    def test_targetchange_source_departure_and_suppression(self):
        game = self._scene()
        self._announce(game)
        game.engine.move_card("fixture:battle-0", "graveyard", log=False)
        self._choice(game, "C")
        self._choose(game, "C", {"targets": ["D"]})
        self.assertEqual(["D"], game.state.stack[0].targets)
        self.assertFalse(self._triggers(game))
        game = self._scene()
        game.state.cards["fixture:battle-0"].phased_out = True
        self._announce(game)
        self.assertFalse(self._triggers(game))

    def test_targetchange_current_name_and_unrelated_retarget(self):
        game = self._scene()
        self._announce(game)
        self._choice(game, "C")
        actual = game.engine._effective_card_data

        def renamed(card, *args, **kwargs):
            result = actual(card, *args, **kwargs)
            return {**result, "name": "Other Observer"} if getattr(card, "ref", None) == "battle-0" else result

        with patch.object(game.engine, "_effective_card_data", side_effect=renamed):
            self._choose(game, "C", {"targets": ["D"]})
        trigger, = self._triggers(game)
        self.assertEqual(("C", "A"), (trigger.context["chooser"], trigger.context["stack_controller"]))
        game = self._scene({})
        redirect = self.add(game.engine, "Redirect", seat="C", zone="hand")
        self._lands(game, "C", ("Island", "Island"))
        original = self._announce(game)
        self.resolve_top(game)
        self.cast(game, "C", redirect, [original.ref])
        self.resolve_top(game)
        self._choice(game, "C")
        self._choose(game, "C", {"targets": ["A"]})
        trigger, = self._triggers(game)
        self.assertEqual(("C", original.ref), (trigger.context["chooser"], trigger.context["stack"]))

    def test_targetchange_mutation_owner_reached_and_restored(self):
        from quorune.stack_target_change_model import GreatestRevealTargetChange
        original = GreatestRevealTargetChange.committed
        reached = []

        def omit_permission(spec, reveals):
            reached.append(tuple(reveals))
            return original(spec, ())

        def witness():
            game = self._scene()
            self._announce(game)
            self._choice(game, "C")
            self._choose(game, "C", {"targets": ["D"]})
            self.assertIsNone(self.resolve(game))
            self.assertEqual(38, game.state.players["D"].life)

        witness()
        with patch.object(GreatestRevealTargetChange, "committed", omit_permission):
            with self.assertRaises(AssertionError):
                witness()
        self.assertEqual([4], [len(row) for row in reached])
        self.assertIs(original, GreatestRevealTargetChange.committed)
        witness()
