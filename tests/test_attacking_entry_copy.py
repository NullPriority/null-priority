import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import bound_native_database_setup
from quorune.model import CombatState, GameState
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.attacking_entry_copy import CAPABILITY, ENTRY_FACT
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


class AttackingEntryCopyTests(InheritedNativeFixture, unittest.TestCase):
    def test_unsubscribed_ninjutsu_revalidates_recipient_at_entry(self):
        from quorune.combat_entry_activations import NinjutsuEntryIntent, resolve_ninjutsu_entry
        from quorune.record_state_provenance import format_state_versions, validate_state_versions

        for version, target, expected in ((2, "gone", None), (2, "B", "B"),
                                          (1, "gone", "gone"), (None, "gone", "gone")):
            with self.subTest(version=version, target=target):
                game = self.session(5084057)
                engine = game.engine
                card = self.add(engine, "Grizzly Bears", zone="hand")
                state = game.state
                state.active_player = "A"
                state.phase, state.step = "combat", "declare_blockers"
                state.combat = CombatState(attackers_declared=True, blockers_declared=True)
                state.attacking_entry_publication_version = version
                restored = GameState.from_dict(state.to_dict())
                self.assertEqual(version, restored.attacking_entry_publication_version)
                fields = format_state_versions(state)
                validate_state_versions({"format": fields}, restored)
                with self.assertRaises(ValueError):
                    validate_state_versions({"format": {**fields, "attacking_entry_publication_version": 3}}, restored)
                intent = NinjutsuEntryIntent(
                    "A", "S1", card.object_id, card.ref, card.logical_object_id,
                    {"target": target, "kind": "player", "defending_player": target},
                )
                self.assertEqual(card.ref, resolve_ninjutsu_entry(engine, intent))
                entered = state.cards[card.object_id]
                self.assertEqual(("battlefield", True, expected), (entered.zone, entered.tapped, entered.attacking))
                self.assertEqual(expected, state.combat.attackers.get(entered.object_id))
                self.assertEqual(expected is not None, entered.object_id in state.combat.attack_target_context)

    setUpClass = bound_native_database_setup(
        filename="attacking-entry-copy.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "attacking-entry-copy-cards.json",
        ),
        deck_name="Attacking entry copy",
    )

    def setup_combat(self, seed):
        game = self.session(seed)
        shadow = self.add(game.engine, "Thousand-Faced Shadow", zone="hand")
        returned = self.add(game.engine, "Generic Bound Body", ref="returned-attacker")
        model = self.add(game.engine, "Grizzly Bears", ref="copy-attacker")
        nonattacker = self.add(game.engine, "Grizzly Bears", ref="not-an-attacker")
        response = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.assert_closed(game, shadow)
        for card in (returned, model):
            card.attacking = "B"
        model.counters["+1/+1"] = 1
        game.state.players["A"].mana_pool.update({"C": 2, "U": 2})
        game.state.players["B"].mana_pool["U"] = 1
        game.state.active_player = "A"
        game.state.started = True
        game.state.phase = "combat"
        game.state.step = "declare_blockers"
        game.state.combat = CombatState(
            attackers_declared=True, blockers_declared=True, had_attacking_creature=True,
            attackers={card.object_id: "B" for card in (returned, model)},
            attack_target_context={card.object_id: {"target":"B", "kind":"player", "defending_player":"B"}
                                   for card in (returned, model)},
            defending_players=["B"],
        )
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.priority_player = None
        game.engine._grant_priority("A")
        game.engine.pump()
        self.checkpoint(game)
        return game, shadow, returned, model, nonattacker, response

    def trigger_copy(self, game, shadow, returned, model, nonattacker):
        packet = game.packet("pilot:A", full=True)
        action, = (row for row in packet["decision"]["ctx"]["legal"]["actions"]
                   if row["id"].startswith(f"activate:{shadow.ref}:"))
        self.assertIn(returned.ref, action["cost_summary"]["choose_cost"][0]["legal_refs"])
        self.assertNotIn(shadow.ref, json.dumps(game.packet("pilot:B", full=True)))
        accepted = game.act("pilot:A", {"action_id": action["id"], "cost_objects": [returned.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual("hand", game.state.cards[returned.object_id].zone)
        self.resolve_top(game)
        source = game.state.cards[shadow.object_id]
        self.assertEqual(("battlefield", "B", True), (source.zone, source.attacking, source.tapped))
        choice = game.state.pending_decision
        self.assertEqual("semantic.target", choice.kind)
        before = authoritative_state_hash(game.state)
        for wrong in (source, nonattacker):
            result = game.act("pilot:A", {"action_id": "choose", "targets": [wrong.ref]})
            self.assertFalse(result.ok, result.summary)
            self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "targets": [model.ref]})
        self.assertIs(game.state.stack[-1].context[ENTRY_FACT], True)

    def test_actual_ninjutsu_offer_and_other_attacker_copy_enters_tapped_against_chosen_seat_and_replays(self):
        game, shadow, returned, model, nonattacker, _ = self.setup_combat(508425)
        self.trigger_copy(game, shadow, returned, model, nonattacker)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        command = {"action_id": "choose", "attacking": {"attacking:0": "C"}}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
        token, = (card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield")
        self.assertEqual(("C", True, "Grizzly Bears"), (token.attacking, token.tapped, game.engine.display_name(token.object_id)))
        self.assertEqual({}, token.counters)
        self.assertEqual(2, game.engine._numeric_stat(token.object_id, "power"))
        self.replay(game, load=True)

    def test_actual_intervening_condition_and_target_are_rechecked_after_a_response(self):
        for remove_source in (True, False):
            with self.subTest(remove_source=remove_source):
                game, shadow, returned, model, nonattacker, bounce = self.setup_combat(508426 + remove_source)
                self.trigger_copy(game, shadow, returned, model, nonattacker)
                target = shadow if remove_source else model
                self.cast(game, "B", bounce, [target.ref])
                self.resolve_top(game)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual("hand", game.state.cards[target.object_id].zone)
                self.assertFalse(any(card.is_token for card in game.state.cards.values()))
                self.replay(game, load=True)

    def test_printed_contract_and_legacy_publication_shape(self):
        card = self.db.lookup("Thousand-Faced Shadow", fuzzy=False)
        result = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", result.status, result.material_residuals)
        self.assertTrue(any(CAPABILITY in node.capability_dependencies for face in result.faces for node in face.nodes))
        for material in ("from your graveyard", "from your hand"):
            if material == "from your hand":
                changed = replace(card, oracle_text=card.oracle_text.replace("another target attacking creature", "target attacking creature"))
            else:
                changed = replace(card, oracle_text=card.oracle_text.replace("enters from your hand", "enters from your graveyard"))
            self.assertNotEqual("exact", compile_oracle_card(changed, capability_registry=self.registry,
                                                            capability_profile="commander_review").status)
        game = self.session(508427)
        archived = game.state.to_dict()
        archived.pop("attacking_entry_publication_version")
        self.assertEqual(archived, GameState.from_dict(archived).to_dict())

    def test_omitting_the_attacking_copy_binding_is_killed(self):
        with patch("quorune.compiler.attacking_token_results.attacking_entry_copy_binding", return_value=None):
            with self.assertRaises(AssertionError):
                self.test_printed_contract_and_legacy_publication_shape()


class TemporaryAttackingCopyTests(InheritedNativeFixture, unittest.TestCase):
    SOURCE = "Loki, the Deceiver"
    MODEL = "Ghost, Spectral Saboteur"
    ORACLE_ID = "17e45fd8-c924-4b42-87ad-189469a8dd18"

    @classmethod
    def setUpClass(cls):
        import os
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from common import ROOT, resolve_pinned_card_db
        from native_database_fixture import finish_bound_native_database
        from scripts.build_test_database import build_fixture_database, export_fixture
        from scripts.compact_ci_dependencies import read_card_fixture

        cls.temporary = TemporaryDirectory()
        work = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        catalog = read_card_fixture(fixtures / "pinned-ci-backfill-part-01-cards.json")
        record, = [row for row in catalog["cards"] if row["oracle_id"] == cls.ORACLE_ID]
        rulings = [row for row in catalog["rulings"] if row["oracle_id"] == cls.ORACLE_ID]
        selected = work / "source.json"
        if os.environ.get("QUORUNE_PINNED_CARD_DB"):
            export_fixture(resolve_pinned_card_db(), selected, [], [cls.SOURCE])
            exported = read_card_fixture(selected)
            if exported["cards"] != [record] or exported["rulings"] != rulings:
                raise ValueError("Pinned attack source differs from the compact snapshot")
        else:
            selected.write_text(json.dumps({**catalog, "cards": [record], "rulings": rulings}), encoding="utf-8")
        support = []
        for fixture, name in (
            ("ability-label-composition-cards", cls.MODEL),
            ("fixed-basic-land-token-cards", "Parallel Lives"),
            ("darksteel-reactor-cards", "Stifle"),
            ("feline-sovereign-cards", "Fervor"),
            ("event-player-optional-draw-cards", "Notion Thief"),
            ("recipient-control-cards", "Boomerang, Blade Flinger"),
        ):
            data = read_card_fixture(fixtures / (fixture + ".json"))
            card, = [row for row in data["cards"] if row["name"] == name]
            path = work / (fixture + ".json")
            path.write_text(json.dumps({**data, "cards": [card], "rulings": [
                row for row in data["rulings"] if row["oracle_id"] == card["oracle_id"]
            ]}), encoding="utf-8")
            support.append(path)
        db = work / "attacking-copies.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json",
                                fixtures / "attached-cast-restriction-cards.json", selected, *support], db)
        finish_bound_native_database(cls, db, deck_name="Temporary attacking copies")

    def test_temporary_copy_current_destination_owner(self):
        from runtime_assertion_support import assert_current_choice_owner

        assert_current_choice_owner(
            self, self.SOURCE, "trigger:front:n1", "choose_fixed_attacking_token_destinations",
            "choice.token.fixed-attacking-destinations.v1", ("token.creation.fixed_attacking_definition",),
        )
        from quorune.card_programs.runtime_requirements import needs_live_choice_binding
        from quorune.rules.attacking_entry_copy import effect

        self.assertFalse(needs_live_choice_binding(effect()))

    def test_full_source_and_refusal_of_changed_attack_instructions(self):
        from quorune.rules.attacking_entry_copy import TEMPORARY_COPY_CAPABILITY

        card = self.db.lookup(self.SOURCE, fuzzy=False)
        self.assertEqual(self.ORACLE_ID, card.oracle_id)
        self.assertEqual(("{1}{U}{B}{R}", "4", "4", "normal"),
                         (card.mana_cost, card.power, card.toughness, card.layout))
        self.assertEqual([], self.db.rulings(card))
        ir = self.assert_shared_capability_required(
            card.oracle_id, TEMPORARY_COPY_CAPABILITY, withdraw=self.verified_dependency_withdrawal(),
        )
        attack, draw = ir.faces[0].nodes
        self.assertEqual(("creature.attacks", "damage.dealt"), (attack.event, draw.event))
        self.assertTrue(attack.lowerable and draw.lowerable)
        self.assertEqual("fixed-typed-effect-public-damage-trigger-v1", draw.template_id)
        self.assertIn("one_or_more_event_batch", draw.runtime_coverage)
        for node, text in zip((attack, draw), card.oracle_text.splitlines(), strict=True):
            self.assertEqual(text, card.oracle_text[node.span.start:node.span.end])
        for old, new in (("another target", "target"), ("you control,", "an opponent controls,"),
                         ("an Illusion", "a God"), ("next end step", "next upkeep"),
                         ("Sacrifice", "Exile"), ("tapped and attacking", "attacking")):
            with self.subTest(change=new):
                changed = replace(card, oracle_text=card.oracle_text.replace(old, new, 1))
                result = compile_oracle_card(changed, capability_registry=self.registry,
                                             capability_profile="commander_review")
                self.assertNotEqual("exact", result.status)

    def test_temporary_copy_runtime_rejects_corrupt_scope_or_missing_owner(self):
        from copy import deepcopy
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.replacement.immutable import thaw_value
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.rules.attacking_entry_copy import TEMPORARY_COPY_DEPENDENCIES, runtime_dependencies

        game = self.session(508410)
        source = self.add(game.engine, self.SOURCE)
        self.assert_closed(game, source)
        parent, = [row for row in game.engine.semantics.programs_for_oracle(self.ORACLE_ID)
                   if row.event == "creature.attacks"]
        self.assertEqual(TEMPORARY_COPY_DEPENDENCIES, runtime_dependencies(parent))
        for field, change in (
            ("activated", {"ability_id": "activate:front:n1"}),
            ("grant", {"provenance": {**parent.provenance, "granted_only": True}}),
            ("grant coverage", {"coverage": [*parent.coverage, "granted_triggered_ability"]}),
            ("destination", {"destination": "exile"}),
            ("intervening", {"coverage": [*parent.coverage, "intervening_condition"]}),
            ("event batch", {"coverage": [*parent.coverage, "one_or_more_event_batch"]}),
            ("fragment", {"coverage": [c for c in parent.coverage if c != CURRENT_ABILITY_FRAGMENT_COVERAGE]}),
        ):
            with self.subTest(field=field):
                changed = replace(parent, **change)
                with self.assertRaises(ValueError):
                    runtime_dependencies(changed)
                self.assertFalse(bind_semantic_program_runtime(
                    changed, capability_registry=self.registry, profile="commander_review")["strict"])
        raw = deepcopy(thaw_value(parent.effects[0]))
        for change in (
            {"event_condition": None}, {"active_zone": "graveyard"},
            {"target_schema": {**parent.target_schema, "source_exclusion": False}},
            {"effects": [{**raw, "quantity": True}]}, {"effects": [{**raw, "token_entry_version": 4}]},
            {"effects": [{**raw, "token_cleanup": {**raw["token_cleanup"], "action": "exile"}}]},
            {"effects": [{**raw, "copy_exception": {**raw["copy_exception"], "remove_legendary": False}}]},
        ):
            with self.subTest(change=change):
                result = bind_semantic_program_runtime(replace(parent, **change),
                    capability_registry=self.registry, profile="commander_review")
                self.assertFalse(result["strict"])
        profile = "commander_review"
        record = self.db.by_oracle_id(self.ORACLE_ID)
        live = compile_oracle_card(record, capability_registry=self.registry, capability_profile=profile)
        self.assertEqual("exact", live.status, live.material_residuals)
        self.assertCountEqual(parent.capability_dependencies, TEMPORARY_COPY_DEPENDENCIES)
        current = bind_semantic_program_runtime(parent, capability_registry=self.registry, profile=profile)
        self.assertTrue(current["strict"], current["blockers"])
        withdraw = self.verified_dependency_withdrawal()
        for owner in TEMPORARY_COPY_DEPENDENCIES:
            with self.subTest(owner=owner):
                alternate = withdraw(owner)
                self.assertNotEqual(alternate.evidence_fingerprint, self.registry.evidence_fingerprint)
                blocked = compile_oracle_card(record, capability_registry=alternate, capability_profile=profile)
                attack, draw = blocked.faces[0].nodes
                self.assertFalse(attack.exact)
                reasons = {b for r in blocked.material_residuals if r.residual_id in attack.residual_ids
                           for b in r.blockers}
                self.assertIn("capability:status:" + owner + ":blocked", reasons)
                self.assertFalse(any("unverified" in b for b in reasons))
                if owner not in live.faces[0].nodes[1].capability_closure:
                    self.assertTrue(draw.exact, blocked.material_residuals)
                deps = tuple(value for value in parent.capability_dependencies if value != owner)
                closure = self.registry.closure(deps, profile=profile).to_dict()
                self.assertTrue(closure["trusted"], closure)
                denied = replace(
                    parent, capability_dependencies=deps, capability_closure=closure,
                    provenance={**parent.provenance, "capability_closure_fingerprint": closure["fingerprint"]},
                )
                self.assertEqual(closure["fingerprint"], denied.provenance["capability_closure_fingerprint"])
                result = bind_semantic_program_runtime(denied, capability_registry=self.registry, profile=profile)
                self.assertFalse(result["strict"], owner)
                self.assertIn("capability:undeclared_runtime_dependency:" + owner, result["blockers"])
                self.assertNotIn("capability:closure_binding_mismatch", result["blockers"])
                self.assertNotIn("capability:closure_untrusted", result["blockers"])

    def _declare(self, game, *, model_name=None, cast=False):
        model = self.add(game.engine, model_name or self.MODEL, ref="model")
        model.counters["+1/+1"] = 1
        model.marked_damage = 1
        wrong_type = self.add(game.engine, "Grizzly Bears")
        rival = self.add(game.engine, self.MODEL, ref="foreign-model", seat="C")
        secret = self.add(game.engine, "Shock", ref="hidden-opposing-card", seat="D", zone="hand")
        source = self.add(game.engine, self.SOURCE, zone="hand" if cast else "battlefield")
        if cast:
            self.add(game.engine, "Fervor")
        else:
            source.acquired_control_turn_count = -1
        for oid in tuple(game.state.players["A"].zones["hand"][:3]):
            game.engine.move_card(oid, "library", log=False, semantic_events=False)
        scenario.prepare_checkpoint(self, game, source, model, mana={"C": 1, "U": 1, "B": 1, "R": 1} if cast else {})
        if cast:
            self.cast_for(game, "A", source)
            self.resolve_top(game)
        self.attack(game, [(source, "B")])
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        self.assertEqual(1, self.trigger_count(game, source))
        for invalid in (source, wrong_type, rival):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A",
                {"action_id": "choose", "targets": [invalid.ref]})
        for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(secret.ref, json.dumps(game.packet(principal, full=True)))
        self.target(game, "A", [model.ref])
        return source, model

    @staticmethod
    def _tokens(game):
        return [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token]

    def _assign(self, game, seats):
        command = {"action_id": "choose", "attacking": {f"attacking:{i}": seat for i, seat in enumerate(seats)}}
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:C", command)
        for targets in ({}, {"attacking:0": "A"}, {**command["attacking"], "attacking:8": "D"}):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "attacking": targets})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        self.assertEqual(len(seats), len(self._tokens(game)))

    def test_live_attack_copy_destinations_damage_group_and_batch_sacrifice(self):
        for index, seats in enumerate((("B",), ("C",), ("B", "C"))):
            with self.subTest(seats=seats):
                game = self.session(508420 + index)
                if len(seats) == 2:
                    self.add(game.engine, "Parallel Lives")
                source, model = self._declare(game, cast=True)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                game = self.replay(game, load=True)
                self._assign(game, seats)
                tokens = self._tokens(game)
                self.assertCountEqual(seats, [token.attacking for token in tokens])
                for token in tokens:
                    self.assertTrue(token.tapped)
                    self.assertEqual(("A", "A"), (token.owner, token.controller))
                    self.assertFalse(token.counters)
                    self.assertEqual(0, token.marked_damage)
                    self.assertEqual(2, game.engine._numeric_stat(token.object_id, "power"))
                    self.assertEqual(self.MODEL, game.engine.display_name(token.object_id))
                    data = game.engine._effective_card_data(token)
                    self.assertNotIn("Legendary", data["type_line"])
                    original = game.engine._effective_card_data(game.state.cards[model.object_id])
                    _, subtypes, _ = game.engine._type_parts(original["type_line"])
                    self.assertEqual(subtypes | {"illusion"}, game.engine._type_parts(data["type_line"])[1])
                self.assertEqual(1, len(game.state.delayed_triggers))
                hand = len(game.state.players["A"].zones["hand"])
                self.until(game, lambda s: s.state.phase == "postcombat_main")
                self.assertEqual(hand + len(set(("B", *seats))), len(game.state.players["A"].zones["hand"]))
                self.assertEqual(36 - seats.count("B") * 2, game.state.players["B"].life)
                self.assertEqual(40 - seats.count("C") * 2, game.state.players["C"].life)
                self.until(game, lambda s: s.state.step == "end_step" and bool(s.state.stack))
                self.assertEqual(source.object_id, game.state.stack[-1].source_object_id)
                self.assertEqual(len(seats), len(self._tokens(game)))
                self.resolve_top(game)
                self.assertFalse(self._tokens(game))
                self.assertEqual("battlefield", game.state.cards[model.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
                self.replay(game, load=True)

    def test_countered_attack_or_departed_model_cannot_create_a_copy(self):
        for index, outcome in enumerate(("counter", "model", "source")):
            with self.subTest(outcome=outcome):
                game = self.session(508430 + index)
                self.add(game.engine, "Island", seat="B")
                spell = self.add(game.engine, "Stifle" if outcome == "counter" else "Unsummon",
                                 seat="B", zone="hand")
                source, model = self._declare(game)
                ref = game.state.stack[-1].ref if outcome == "counter" else (model if outcome == "model" else source).ref
                self.cast_for(game, "B", spell, [ref])
                self.resolve_top(game)
                if outcome == "source":
                    self.assertEqual("semantic.choice", self.resolve(game).kind)
                    self._assign(game, ("C",))
                    self.assertEqual(1, len(game.state.delayed_triggers))
                else:
                    self.assertIsNone(self.resolve(game))
                    self.assertFalse(self._tokens(game))
                    self.assertFalse(game.state.delayed_triggers)
                self.replay(game, load=True)

    def test_entering_attacking_never_counts_as_declaring_the_copy(self):
        game = self.session(508435)
        self._declare(game, model_name="Boomerang, Blade Flinger")
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self._assign(game, ("C",))
        token, = self._tokens(game)
        self.assertFalse(game.state.stack)
        self.assertFalse(self.trigger_count(game, token))
        self.assertEqual([40] * 4, [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)

    def test_omitting_the_temporary_attack_copy_owner_is_detected(self):
        original = self.db.lookup(self.SOURCE, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        self.assertEqual("exact", compile_oracle_card(original, **options).status)
        with patch("quorune.compiler.attacking_token_results.temporary_attacking_copy_node", return_value=None):
            result = compile_oracle_card(original, **options)
            self.assertNotEqual("exact", result.status)
            draw, = [node for node in result.faces[0].nodes if node.event == "damage.dealt"]
            self.assertTrue(draw.exact)

    def test_failed_cleanup_registration_rolls_back_creation_and_resumes_once(self):
        from quorune.errors import GameRuleError

        game = self.session(508436)
        self._declare(game)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        command = {"action_id": "choose", "attacking": {"attacking:0": "B"}}
        with patch("quorune.token_creation.schedule_created_token_cleanup",
                   side_effect=GameRuleError("Injected post-entry fault")) as fault:
            refused = assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
            self.assertIn("Injected post-entry fault", refused.summary)
            fault.assert_called_once()
        self.assertFalse(self._tokens(game))
        self.assertFalse(game.state.delayed_triggers)
        game = self.replay(game, load=True)
        self._assign(game, ("B",))
        self.assertEqual(1, len(game.state.delayed_triggers))
        self.replay(game, load=True)

    def test_copy_of_copy_keeps_exceptions_but_never_inherits_the_delayed_order(self):
        for stolen in (False, True):
            with self.subTest(stolen=stolen):
                game = self.session(508440 + stolen)
                self._declare(game)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self._assign(game, ("B",))
                original, = self._tokens(game)
                self.until(game, lambda s: s.state.phase == "postcombat_main")
                later_ref, = game.engine.create_token("A", name="", copy_of=original.ref)
                later = game.engine._resolve_object("A", later_ref, zones={"battlefield"})
                data = game.engine._effective_card_data(later)
                self.assertIn("Illusion", data["type_line"])
                self.assertNotIn("Legendary", data["type_line"])
                self.assertFalse(later.tapped)
                self.assertFalse(later.attacking)
                if stolen:
                    game.engine.change_control(original.object_id, "C", reason="control before delayed sacrifice")
                self.checkpoint(game)
                self.until(game, lambda s: s.state.step == "end_step" and bool(s.state.stack))
                self.resolve_top(game)
                self.assertEqual({later_ref, original.ref} if stolen else {later_ref},
                                 {token.ref for token in self._tokens(game)})
                self.replay(game, load=True)

    def test_separate_damaged_players_feed_separate_replaced_draws(self):
        game = self.session(508445)
        self.add(game.engine, "Notion Thief", seat="D")
        self._declare(game)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self._assign(game, ("C",))
        before = {seat: len(game.state.players[seat].zones["hand"]) for seat in "AD"}
        self.until(game, lambda s: s.state.phase == "postcombat_main")
        self.assertEqual(before["A"], len(game.state.players["A"].zones["hand"]))
        self.assertEqual(before["D"] + 2, len(game.state.players["D"].zones["hand"]))
        self.replay(game, load=True)

    def test_changing_control_of_the_model_invalidates_the_only_target(self):
        game = self.session(508446)
        source, model = self._declare(game)
        trigger, = game.state.stack
        self.assertEqual((source.object_id, "A", [model.ref]),
                         (trigger.source_object_id, trigger.controller, trigger.targets))
        incarnation = model.logical_object_id
        # C already controls the other legendary Ghost used to reject foreign targets.
        # Transfer to B so only controller legality changes for the chosen permanent.
        game.engine.change_control(model.object_id, "B", reason="model lost before resolution")
        self.assertEqual("B", game.state.cards[model.object_id].controller)
        self.checkpoint(game)
        self.assertIsNone(self.resolve(game))
        counters = [event.details["reason"] for event in game.state.events
                    if event.code == "stack.counter" and event.details["stack"] == trigger.ref]
        self.assertEqual(["all targets illegal on resolution"], counters)
        current = game.state.cards[model.object_id]
        self.assertEqual(("battlefield", "B", incarnation),
                         (current.zone, current.controller, current.logical_object_id))
        self.assertFalse(self._tokens(game))
        self.assertFalse(game.state.delayed_triggers)
        self.replay(game, load=True)
