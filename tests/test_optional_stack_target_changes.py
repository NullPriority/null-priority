from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.admission import program_has_declared_complete_source_admission
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import thaw_value
from quorune.rules.capabilities import load_default_capability_registry
from quorune.stack_target_change_model import (
    MANDATORY_STACK_TARGET_CHANGE_FIELD, OPTIONAL_STACK_TARGET_CHANGE_FIELD,
    OptionalStackTargetChangeSpec,
)
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


PROFILE = "commander_review"
NAMES = ("Redirect", "Deflecting Swat", "Insidious Will")
FIXTURES = ROOT / "tests" / "fixtures"
ANNOUNCEMENT = "trigger.event.normalized_target_announcement"


class OrderedRetargetCopyCompilerTests(unittest.TestCase):
    text = (
        "You may choose new targets for target instant or sorcery spell. "
        "Then copy that spell. You may choose new targets for that copy."
    )

    def test_compiles_two_ordinary_choices_under_the_single_spell_target(self):
        from quorune.card_programs import bind_card_program_runtime, compile_card_program
        from quorune.stack_spell_copy_model import FixedStackSpellCopySpec, STACK_SPELL_COPY_CAPABILITY
        from test_fixed_query_keyword_grants import _NoRulingsDatabase
        from test_granted_skulk import record

        source = replace(record(self.text, "Instant"), name="Mirror Rehearsal")
        registry = load_default_capability_registry()
        options = {"capability_registry": registry, "capability_profile": PROFILE}
        ir = compile_oracle_card(source, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(FixedStackSpellCopySpec().target_schema, thaw_value(node.target_schema))
        self.assertEqual((*OptionalStackTargetChangeSpec(False).effects, *FixedStackSpellCopySpec().effects),
                         tuple(thaw_value(node.effects)))
        self.assertIn(ANNOUNCEMENT, node.capability_dependencies)
        self.assertIn(STACK_SPELL_COPY_CAPABILITY, node.capability_dependencies)
        program = compile_card_program(_NoRulingsDatabase(), source, trust_level="trusted", **options)
        binding = bind_card_program_runtime(program, capability_registry=registry, profile=PROFILE)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])

    def test_narrow_sequence_rejects_other_spell_and_copy_policies(self):
        from quorune.compiler.fixed_stack_spell_copy import fixed_stack_spell_copy_template
        from quorune.rules.stack_target_change_shapes import single_stack_target_change_capabilities
        from quorune.stack_spell_copy_model import FixedStackSpellCopySpec
        from quorune.stack_target_change_model import COPY_AFTER_RETARGET, stack_retarget_then_copy_effects

        for body in (
            self.text.replace("or sorcery spell", "or sorcery spell you control"),
            self.text.replace("copy that spell", "copy that spell twice"),
            self.text + " Draw a card.",
        ):
            with self.subTest(body=body):
                self.assertIsNone(fixed_stack_spell_copy_template(body))
        first, copy = stack_retarget_then_copy_effects()
        schema = FixedStackSpellCopySpec().target_schema
        altered = (
            ((copy, first), schema),
            (({**first, COPY_AFTER_RETARGET: True}, copy), schema),
            (({**first, OPTIONAL_STACK_TARGET_CHANGE_FIELD: True}, copy), schema),
            ((first, {**copy, "stack": "$source"}), schema),
            ((first, copy), {**schema, "count": True}),
            ((first, copy), {**schema, "types_any": ["creature"]}),
            ((first, copy), {**schema, "source_exclusion": False}),
        )
        for effects, target in altered:
            with self.subTest(effects=effects, target=target):
                self.assertEqual((), single_stack_target_change_capabilities(
                    effects=effects, target_schema=target,
                    mechanic_ids=FixedStackSpellCopySpec().mechanics,
                ))


class OrderedRetargetCopyNativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.oracle_ir import register_generated_programs
        from quorune.semantics import SemanticRegistry

        cls.temporary = TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        folder = Path(cls.temporary.name)
        raw = folder / "synthetic-stack.json"
        rows = (
            ("Mirror Rehearsal", "Instant", OrderedRetargetCopyCompilerTests.text, {}),
            ("Regiment Drill", "Instant", "Target creature you control gets +2/+2 until end of turn.", {}),
            ("Warm Current", "Instant", "You gain 2 life.", {}),
            ("Sedge Runner", "Creature — Scout", "", {"power": "1", "toughness": "1"}),
        )
        raw.write_text(json.dumps({
            "schema_version": 1, "fixture_kind": "public_exact-list_card_data",
            "source": "Original ordered stack target assignments", "rulings": [],
            "cards": [
                dict(oracle_id=f"00000000-aaaa-4000-8000-{342200 + index:012d}",
                     name=name, type_line=kind, oracle_text=text, mana_cost="{0}", cmc=0,
                     layout="normal", released_at="2026-01-01", legalities={"commander": "legal"}, **extra)
                for index, (name, kind, text, extra) in enumerate(rows)
            ],
        }), encoding="utf-8")
        database = folder / "synthetic-stack.sqlite3"
        build_fixture_database(raw, database)
        cls.db = CardDatabase(database)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        cls.semantics = SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(cls.db, cls.semantics, tuple(cls.db.iter_cards()), trust_level="provisional",
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
            capability_registry=cls.registry, capability_profile=PROFILE)

    def _match(self, case, spell_name):
        from quorune.engine import CommanderEngine, TURN_STEPS
        from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
        from quorune.projection import StateProjector
        from quorune.record import checkpoint_envelope
        from quorune.session import CommanderSession
        from quorune.turn_history_model import TurnHistory

        seats = ["A", "B"]
        state = GameState(game_id=f"original-ordered-stack-{case}",
            config=GameConfig(auto_draw=False, auto_pass_empty_priority=False),
            players={seat: PlayerState(seat, seat) for seat in seats},
            cards={}, deck_names={}, commander_oracle_ids={}, turn_order=seats,
            current_turn=TurnEntry("ordinary-turn", "B", False), last_normal_turn_player="B",
            turn_sequence=1, turn_history=TurnHistory(turn_sequence=1), started=True, active_player="B",
            phase="precombat_main", step="main", phase_index=TURN_STEPS.index(("precombat_main", "main")))
        engine = CommanderEngine(self.db, state, self.semantics)

        def add(name, ref, owner, zone):
            row = self.db.lookup(name, fuzzy=False)
            card = CardInstance(object_id=ref + "-physical", ref=ref, oracle_id=row.oracle_id,
                printed_name=row.name, owner=owner, controller=owner, zone=zone,
                zone_timestamp=engine._next_zone_timestamp(), known_to=seats[:] if zone == "battlefield" else [owner])
            state.cards[card.object_id] = card
            state.players[owner].zones[zone].append(card.object_id)
            return card

        original = add(spell_name, "original-spell", "B", "hand")
        add("Mirror Rehearsal", "choice-spell", "A", "hand")
        pieces = (
            add("Sedge Runner", "a-runner", "A", "battlefield"),
            add("Sedge Runner", "b-original", "B", "battlefield"),
            add("Sedge Runner", "b-new", "B", "battlefield"),
        )
        engine._grant_priority("B")
        engine.pump()
        game = CommanderSession(self.db, engine, StateProjector(self.db, state),
                                initial_checkpoint=checkpoint_envelope(state))
        return game, original, pieces

    def _act(self, game, seat, **command):
        result = game.act(f"pilot:{seat}", command)
        self.assertTrue(result.ok, result.summary)
        return result

    def _pass_priority_while(self, game, stop):
        for _ in range(16):
            pending = game.state.pending_decision
            if stop(pending):
                return pending
            self.assertEqual("priority", pending.kind)
            self._act(game, pending.actors[0], action_id="pass")
        self.fail("The ordered choices did not reach their next observable boundary")

    def _replay_exact(self, game, case):
        from quorune.record import replay_record

        save = Path(self.temporary.name) / case
        game.save(save)
        replay = replay_record(save, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(authoritative_state_hash(game.state), replay["final_state_hash"])

    def _cast_pair(self, game, original, target=None):
        self._act(game, "B", action_id="cast:" + original.ref, pay="auto",
                  **({"targets": [target]} if target is not None else {}))
        self._pass_priority_while(game, lambda pending: pending.actors == ["A"])
        ref = game.state.stack[-1].ref
        self._act(game, "A", action_id="cast:choice-spell", targets=[ref], pay="auto")
        return ref

    def _choice_defaults(self, game, ref):
        pending = game.state.pending_decision
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        schema = pending.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
        self.assertEqual([ref], schema["default"])
        self.assertTrue(schema["optional"])

    def _deny_without_mutating(self, game, seat, ref):
        before = authoritative_state_hash(game.state)
        denied = game.act(f"pilot:{seat}", {"action_id": "choose", "targets": [ref]})
        self.assertFalse(denied.ok, denied.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_original_and_copy_use_independent_target_domains(self):
        game, original, (a, initial, other) = self._match("change", "Regiment Drill")
        original_ref = self._cast_pair(game, original, initial.ref)
        self._pass_priority_while(game, lambda pending: pending.kind == "semantic.choice")
        self._choice_defaults(game, initial.ref)
        self._deny_without_mutating(game, "B", other.ref)
        self._deny_without_mutating(game, "A", a.ref)
        self._act(game, "A", action_id="choose", targets=[other.ref])
        surviving = next(row for row in game.state.stack if row.ref == original_ref)
        self.assertEqual(("B", [other.ref]), (surviving.controller, surviving.targets))
        self._choice_defaults(game, other.ref)
        self._deny_without_mutating(game, "A", initial.ref)
        self._replay_exact(game, "pending-second-choice")
        self._act(game, "A", action_id="choose", targets=[a.ref])
        copied = next(row for row in game.state.stack if row.kind == "spell_copy")
        self.assertEqual(("A", [a.ref]), (copied.controller, copied.targets))
        self.assertEqual([other.ref], surviving.targets)
        self._pass_priority_while(game, lambda pending: not game.state.stack)
        self.assertEqual([3, 1, 3], [game.engine._numeric_stat(card.object_id, "power")
                                      for card in (a, initial, other)])
        self._replay_exact(game, "changed-both")

    def test_kept_and_targetless_paths_still_copy_exactly_once(self):
        for scenario, spell_name in (("keep", "Regiment Drill"), ("targetless", "Warm Current")):
            with self.subTest(scenario=scenario):
                game, original, (_, initial, _) = self._match(scenario, spell_name)
                targeted = scenario == "keep"
                original_ref = self._cast_pair(game, original, initial.ref if targeted else None)
                self._pass_priority_while(game, lambda pending: pending.kind == "semantic.choice"
                    or any(row.kind == "spell_copy" for row in game.state.stack))
                if targeted:
                    self._choice_defaults(game, initial.ref)
                    self._act(game, "A", action_id="choose")
                    self._choice_defaults(game, initial.ref)
                    self._act(game, "A", action_id="choose")
                self.assertEqual("priority", game.state.pending_decision.kind)
                copied, = (row for row in game.state.stack if row.kind == "spell_copy")
                retained = [initial.ref] if targeted else []
                self.assertEqual(("A", retained), (copied.controller, copied.targets))
                surviving = next(row for row in game.state.stack if row.ref == original_ref)
                self.assertEqual(("B", retained), (surviving.controller, surviving.targets))
                self._pass_priority_while(game, lambda pending: not game.state.stack)
                if targeted:
                    self.assertEqual(3, game.engine._numeric_stat(initial.object_id, "power"))
                else:
                    self.assertEqual([42, 42], [game.state.players[seat].life for seat in ("A", "B")])
                self._replay_exact(game, scenario)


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
        result = game.act("pilot:" + actor, {
            "action_id": offered["id"], "modes": [mode], "targets": targets, "pay": "auto",
        })
        self.assertTrue(result.ok, result.summary)

    def _choice(self, game, actor):
        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        self.assertEqual(("semantic.choice", [actor]), (decision.kind, decision.actors))
        schema = decision.payload_by_actor[actor]["legal_actions"][0]["choice_schema"]
        self.assertTrue(schema["optional"])
        self.assertTrue(schema["may_retain_each_default"])
        return schema

    def _choose(self, game, actor, fields):
        result = game.act("pilot:" + actor, {"action_id": "choose", **fields})
        self.assertTrue(result.ok, result.summary)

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
                self.prepare(game, mana={"C": 1, "G": 2})
                self.checkpoint(game)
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
        self.prepare(game, mana={"C": 1, "R": 1})
        self.checkpoint(game)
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
        bad = game.act("pilot:C", {"action_id": "choose", "targets": ["C"]})
        self.assertFalse(bad.ok, bad.summary)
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
        self.prepare(game, mana={"C": 1, "W": 1})
        self.checkpoint(game)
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
        self.prepare(game)
        self.checkpoint(game)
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
                self.prepare(game, mana={"R": 1})
                self.checkpoint(game)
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
        self.prepare(game, mana={"R": 1})
        self.checkpoint(game)
        self.cast(game, "A", original, ["D"])
        subject = self._spell(game, original).ref
        self.priority(game, "B")
        action = self.action(game, "B", swat)
        option, = action["cost_options"]
        self.assertEqual("mana", option["kind"])
        command = {"action_id": action["id"], "targets": [subject], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        declined = game.act("pilot:B", {**command, "cost_option": "commander_free"})
        self.assertFalse(declined.ok, declined.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = game.act("pilot:B", {**command, "cost_option": option["id"]})
        self.assertTrue(accepted.ok, accepted.summary)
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
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index, discover_tests

        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        for capability in ("target.revalidate_resolution", ANNOUNCEMENT):
            with self.subTest(capability=capability):
                candidate = deepcopy(raw)
                next(row for row in candidate["capabilities"] if row["id"] == capability).update(
                    status="blocked", blockers=["Optional target change authority withdrawn"])
                registry = CapabilityRegistry(candidate)
                index = build_index(registry_value=candidate, declaration_source=declarations, discovered_test_ids=known)
                registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
                closure = registry.closure((capability,), profile=PROFILE)
                self.assertIn("status:" + capability + ":blocked", closure.blockers)
                self.assertFalse(any("unverified" in blocker for blocker in closure.blockers))
                for name in NAMES:
                    binding, _ = register_card(self.db, registry, name)
                    self.assertFalse(binding["strict_capability_ready"], binding)
                unaffected, _ = register_card(self.db, registry, "Revitalize")
                self.assertTrue(unaffected["strict_capability_ready"], unaffected["blockers"])
