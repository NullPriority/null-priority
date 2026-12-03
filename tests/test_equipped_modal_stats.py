"""Prove the printed charge-counter modes and versioned Equipment attachment in native play."""

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachment_references import ATTACHMENT_INFORMATION_CAPABILITY, ATTACHMENT_INFORMATION_VERSION
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


JITTE = "Umezawa's Jitte"
PROFILE = "commander_review"


class EquippedModalStatsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "equipped-modal-stats.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "equipped-temporary-hexproof-cards.json",
            fixtures / "nonartifact-nonblack-mass-destruction-cards.json",
            fixtures / "equipped-modal-stats-cards.json",
        ], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Equipped modal stats", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_original_program_has_one_charge_payment_and_target_only_in_second_mode(self):
        card = self.db.lookup(JITTE, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        report, semantics = register_card(self.db, self.registry, JITTE)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        programs = semantics.programs_for_oracle(card.oracle_id)
        modal, = (p for p in programs if p.event == "activate" and (p.target_schema or {}).get("modes"))
        trigger, = (p for p in programs if p.event == "damage.dealt")
        self.assertEqual(("charge", 2, "$source.zone_object"), tuple(
            trigger.effects[0][name] for name in ("counter", "amount", "card")
        ))
        self.assertIn("activation.source_counter_removal.fixed", modal.capability_dependencies)
        schema = modal.target_schema
        modes = tuple(schema["modes"].values())
        self.assertEqual((1, 1), (schema["min_modes"], schema["max_modes"]))
        self.assertEqual((0, 1, 0), tuple(len(mode["groups"]) for mode in modes))
        self.assertEqual({"op": "modify_stats_until_end_of_turn", "power": 2, "toughness": 2,
                          "card": {"kind": "source_attachment", "relation": "equipped_object",
                                   "required_card_type": "permanent", "schema_version": 2}}, modes[0]["effects"][0])
        self.assertIn(ATTACHMENT_INFORMATION_CAPABILITY, modal.capability_dependencies)
        weaker = deepcopy(schema)
        weaker["modes"]["mode_1"]["effects"][0]["card"]["schema_version"] = 1
        needed = tuple(value for value in modal.capability_dependencies if value != ATTACHMENT_INFORMATION_CAPABILITY)
        for weakened in (
            replace(modal, target_schema=weaker),
            replace(modal, capability_dependencies=needed,
                    capability_closure=self.registry.closure(needed, profile=PROFILE).to_dict()),
        ):
            self.assertFalse(bind_semantic_program_runtime(
                weakened, capability_registry=self.registry, profile=PROFILE,
            )["strict"])

    def accept(self, game, command, seat="A"):
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, command, seat="A"):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def actions(self, game, source):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return [action for action in actions if action["id"].startswith(f"activate:{source.ref}:")]

    def modal(self, game, equipment):
        return next((action for action in self.actions(game, equipment)
                     if (action.get("target_schema") or {}).get("legal_modes")), None)

    def equip(self, game, equipment, creature):
        offered, = [action for action in self.actions(game, equipment)
                    if not (action.get("target_schema") or {}).get("legal_modes")]
        self.accept(game, {"action_id": offered["id"], "targets": [creature.ref], "pay": "auto"})
        self.resolve_top(game)

    def power_toughness(self, game, card):
        return tuple(game.engine._numeric_stat(card.object_id, field) for field in ("power", "toughness"))

    def test_original_cast_equip_combat_and_each_paid_mode_preserve_authority_and_replay(self):
        game = self.session(98121601)
        gear = self.add(game.engine, JITTE, zone="hand")
        body = self.add(game.engine, "Grizzly Bears", ref="equipped-jitte-combat")
        blocker = self.add(game.engine, "Grizzly Bears", seat="C", ref="jitte-creature-target")
        public_land = self.add(game.engine, "Plains", seat="C", ref="jitte-invalid-target")
        body.acquired_control_turn_count = -1
        self.assert_closed(game, gear)
        self.prepare(game, mana={"C": 4})
        self.checkpoint(game)
        self.cast_for(game, "A", gear)
        self.resolve_top(game)
        self.assertIsNone(self.modal(game, gear))
        self.equip(game, gear, body)
        self.assertEqual(body.object_id, game.state.cards[gear.object_id].attached_to)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))
        self.attack(game, [(body, "B")])
        self.until(game, lambda current: self.trigger_count(current, gear) == 1)
        self.assertEqual(38, game.state.players["B"].life)
        self.resolve_top(game)
        self.assertEqual({"charge": 2}, game.state.cards[gear.object_id].counters)

        offered = self.modal(game, gear)
        self.assertEqual(["mode_1", "mode_2", "mode_3"], offered["target_schema"]["legal_modes"])
        normal = {"action_id": offered["id"], "pay": "auto"}
        shrink = {**normal, "modes": ["mode_2"], "targets": [blocker.ref]}
        for incorrect in (
            {**normal, "modes": [], "targets": []},
            {**normal, "modes": ["mode_1", "mode_3"], "targets": []},
            {**shrink, "targets": [public_land.ref]},
            {**shrink, "targets": []},
            {**normal, "modes": ["mode_3"], "targets": [blocker.ref]},
        ):
            self.reject(game, incorrect)
        self.reject(game, shrink, seat="D")
        self.accept(game, shrink)
        self.assertEqual({"charge": 1}, game.state.cards[gear.object_id].counters)
        self.assertNotIn(ATTACHMENT_INFORMATION_VERSION, game.state.stack[-1].context)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual((1, 1), self.power_toughness(game, blocker))
        self.assertEqual((2, 2), self.power_toughness(game, body))
        life = game.state.players["A"].life
        offered = self.modal(game, gear)
        self.accept(game, {"action_id": offered["id"], "modes": ["mode_3"], "targets": [], "pay": "auto"})
        self.assertEqual(0, game.state.cards[gear.object_id].counters.get("charge", 0))
        self.assertEqual((), tuple(game.state.stack[-1].targets))
        self.assertNotIn(ATTACHMENT_INFORMATION_VERSION, game.state.stack[-1].context)
        self.resolve_top(game)
        self.assertEqual(life + 2, game.state.players["A"].life)
        self.assertIsNone(self.modal(game, gear))
        self.replay(game, load=True)

    def play_pump(self, seed, *, attached=True, destroy=False):
        game = self.session(seed)
        gear = self.add(game.engine, JITTE)
        first = self.add(game.engine, "Grizzly Bears", ref="jitte-announced-attached")
        next_body = self.add(game.engine, "Grizzly Bears", seat="B", ref="jitte-current-attached")
        theft = self.add(game.engine, "Magnetic Theft", seat="B", zone="hand")
        removal = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        for land in ("Mountain", "Plains", "Wastes"):
            self.add(game.engine, land, seat="B")
        for card in (gear, theft, removal):
            self.assert_closed(game, card)
        gear.counters["charge"] = 1
        self.prepare(game, mana={"C": 2})
        self.checkpoint(game)
        if attached:
            self.equip(game, gear, first)
        offered = self.modal(game, gear)
        self.accept(game, {"action_id": offered["id"], "modes": ["mode_1"], "targets": [], "pay": "auto"})
        self.assertEqual(0, game.state.cards[gear.object_id].counters.get("charge", 0))
        item = game.state.stack[-1]
        self.assertEqual([], item.targets)
        self.assertEqual(1, item.context[ATTACHMENT_INFORMATION_VERSION])
        initial = item.context["source_attachment_snapshot"]["attached_object"]
        self.assertEqual(first.object_id if attached else None, initial and initial["object_id"])
        if attached:
            self.priority(game, "B")
            self.accept(game, {"action_id": f"cast:{theft.ref}", "pay": "auto",
                              "targets": {"target_0": [gear.ref], "target_1": [next_body.ref]}}, seat="B")
            self.resolve_top(game)
            self.assertEqual(next_body.object_id, game.state.cards[gear.object_id].attached_to)
            if destroy:
                self.cast_for(game, "B", removal, [gear.ref])
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[gear.object_id].zone)
                retained = game.state.stack[-1].context["source_attachment_snapshot"]["attached_object"]
                self.assertEqual(next_body.object_id, retained["object_id"])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual((2, 2), self.power_toughness(game, first))
        self.assertEqual((4, 4) if attached else (2, 2), self.power_toughness(game, next_body))
        turn = game.state.turn_sequence
        self.until(game, lambda current: current.state.turn_sequence > turn)
        self.assertEqual((2, 2), self.power_toughness(game, next_body))
        self.replay(game, load=True)

    def test_pump_uses_live_attachment_or_final_departure_attachment_and_expires(self):
        for destroy in (False, True):
            with self.subTest(destroy=destroy):
                self.play_pump(98121610 + destroy, destroy=destroy)

    def test_unattached_pump_is_offered_pays_and_resolves_without_a_creature(self):
        self.play_pump(98121613, attached=False)

    def test_missing_selected_mode_capture_is_detected_at_native_activation(self):
        def only_legacy_top_level(program, _proposal):
            return program.effects if program is not None else ()

        with patch("quorune.rules.activation.commit._activation_attachment_effects", side_effect=only_legacy_top_level):
            with self.assertRaises(KeyError):
                self.play_pump(98121614, attached=False)


class EnchantedResolutionStatChoiceTests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = False
    profile = "commander_review"
    captain = "Cinderwick Steward"
    land = "Cinderwick Terrace"
    aura = "Cinderwick Seasoning"
    bearer = "Cinderwick Lamplighter"
    seize = "Cinderwick Custody"
    destroy = "Cinderwick Dismantling"
    recall = "Cinderwick Recall"
    capability = "continuous.resolution.enchanted_stat_choice"
    rules = "Enchant creature\n{2}: Enchanted creature gets +2/-1 or -1/+2 until end of turn."

    @classmethod
    def setUpClass(cls):
        from quorune.rules.capabilities import CapabilityRegistry

        cls.temporary = TemporaryDirectory()
        root = Path(cls.temporary.name)
        definitions = (
            (cls.captain, "Legendary Creature — Advisor", "", "1", "3"),
            (cls.land, "Basic Land — Plains", "", None, None),
            (cls.aura, "Enchantment — Aura", cls.rules, None, None),
            (cls.bearer, "Creature — Citizen", "Flash", "4", "4"),
            (cls.seize, "Instant", "", None, None),
            (cls.destroy, "Instant", "", None, None),
            (cls.recall, "Instant", "", None, None),
        )
        cards = [{
            "oracle_id": f"b0163601-a4b4-4428-ba35-a13ab181ed0{index}",
            "name": name, "type_line": kind, "mana_cost": "" if name == cls.land else "{1}",
            "cmc": 0 if name == cls.land else 1, "oracle_text": text, "layout": "normal",
            "colors": [], "color_identity": ["W"], "legalities": {"commander": "legal"},
            **({"power": power, "toughness": toughness} if power is not None else {}),
            **({"keywords": ["Flash"]} if name == cls.bearer else {}),
            **({"keywords": ["Enchant"]} if name == cls.aura else {}),
        } for index, (name, kind, text, power, toughness) in enumerate(definitions)]
        fixture = root / "cinderwick-stats.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
        path = root / "cinderwick-stats.sqlite3"
        build_fixture_database(fixture, path)
        cls.db = CardDatabase(path)
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_text(encoding="utf-8"))
        if not any(row["id"] == cls.capability for row in raw["capabilities"]):
            donor = next(row for row in raw["capabilities"] if row["id"] == ATTACHMENT_INFORMATION_CAPABILITY)
            raw["capabilities"].append({**donor, "id": cls.capability})
        cls.registry = CapabilityRegistry(raw)
        cls.registry.mark_evidence_verified("0" * 64)
        cls.deck = DeckDefinition("Synthetic Cinderwick", [
            DeckEntry(cls.captain, 1, "commander"), DeckEntry(cls.land, 30),
        ], [cls.captain])

    def _program(self, game=None):
        report, semantics = register_card(self.db, self.registry, self.aura)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        card = self.db.lookup(self.aura, fuzzy=False)
        program, = semantics.programs_for_oracle(card.oracle_id, event="activate")
        self.assertIn(self.capability, program.capability_dependencies)
        if game is not None:
            for ability in semantics.programs_for_oracle(card.oracle_id):
                game.engine.semantics.put(ability)
                self.assertTrue(game.engine.semantic_program_is_current_trusted(ability))
        return program

    def _ordinary_responses(self, game):
        from quorune.semantics import SemanticProgram

        for name, effects in (
            (self.seize, [{"op": "gain_control", "card": "$target.0", "controller": "$controller",
                           "duration": "until_end_of_turn", "source": "$source"}]),
            (self.destroy, [{"op": "destroy", "card": "$target.0"}]),
            (self.recall, [{"op": "bounce", "card": "$target.0"}]),
        ):
            card = self.db.lookup(name, fuzzy=False)
            game.engine.semantics.put(SemanticProgram(
                key=f"{card.oracle_id}:spell:front", label=f"Synthetic {name}",
                oracle_id=card.oracle_id, ability_id="spell:front", effects=effects,
                target_schema={"zones": ["battlefield"], "categories": ["permanent"], "count": 1},
            ))

    def _current(self, game, card):
        return game.state.cards[card.object_id]

    def _stats(self, game, card):
        return tuple(game.engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness"))

    def _scene(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, self.aura, zone="hand")
        body = self.add(game.engine, self.bearer, seat="B", ref="cinderwick-bearer")
        other = self.add(game.engine, self.bearer, ref="cinderwick-neighbor")
        hidden = self.add(game.engine, self.bearer, seat="D", zone="hand", ref="cinderwick-private")
        program = self._program(game)
        self._ordinary_responses(game)
        self.prepare(game, mana={"C": 3})
        game.state.players["B"].mana_pool["C"] = 1
        game.state.players["C"].mana_pool["C"] = 2
        return game, program, source, body, other, hidden

    def _announce(self, game, program, source, body):
        self.cast(game, "A", source, [body.ref])
        self.resolve_top(game)
        self.assertEqual(body.object_id, self._current(game, source).attached_to)
        self.assertEqual(("A", "B"), (self._current(game, source).controller, self._current(game, body).controller))
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (action for action in actions if action["id"].startswith("activate:" + source.ref + ":"))
        schema = offer.get("target_schema") or {}
        self.assertFalse(schema.get("legal_modes"))
        self.assertFalse(schema.get("legal_refs"))
        command = {"action_id": offer["id"], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        item, = game.state.stack
        self.assertEqual((program.key, "A", "activated_ability"), (item.semantic_key, item.controller, item.kind))
        self.assertFalse(item.targets)
        self.assertFalse(item.modes)
        self.assertEqual(1, item.context[ATTACHMENT_INFORMATION_VERSION])
        self.assertEqual(body.logical_object_id,
                         item.context["source_attachment_snapshot"]["attached_object"]["logical_object_id"])
        self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))
        self.assertEqual((4, 4), self._stats(game, body))

    def _activate_and_choose(self, game, choice, hidden, *, mutation_bearer=None):
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        packet = game.packet("pilot:A", full=True)
        choice_menu, = packet["decision"]["legal_actions"]
        schema = choice_menu["choice_schema"]
        self.assertEqual("choice", schema["field"])
        self.assertEqual(["first", "second"], schema["legal_values"])
        self.assertTrue(hidden.ref not in json.dumps(packet), "unrelated hidden hand card appears in chooser packet")
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        answer = {"action_id": "choose", "choice": choice}
        before = authoritative_state_hash(game.state)
        for seat, command in (("B", answer), ("C", answer), ("A", {**answer, "choice": "unoffered"})):
            self.assertFalse(game.act("pilot:" + seat, command).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        normal = self.replay(game, load=True)
        if mutation_bearer is not None:
            from quorune.rules.attached_stat_choice import AttachedStatChoice

            original = AttachedStatChoice.result

            def wrong_branch(subject, selected, card):
                if selected == "first" and isinstance(card, str):
                    selected = "second"
                return original(subject, selected, card)

            with patch.object(AttachedStatChoice, "result", new=wrong_branch):
                changed = game.act("pilot:A", answer)
            self.assertTrue(changed.ok, changed.summary)
            self.assertEqual((3, 6), self._stats(game, mutation_bearer))
        result = normal.act("pilot:A", answer)
        self.assertTrue(result.ok, result.summary)
        return normal

    def test_paid_aura_choice_preserves_the_activating_controller_and_applies_one_branch(self):
        for index, (reply_name, branch, expected) in enumerate((
            (self.seize, "first", (6, 3)), (self.destroy, "second", (3, 6)),
        )):
            with self.subTest(branch=branch):
                game, program, source, body, other, hidden = self._scene(21032601 + index)
                reply = self.add(game.engine, reply_name, seat="C", zone="hand")
                self.checkpoint(game)
                self._announce(game, program, source, body)
                self.cast(game, "C", reply, [source.ref])
                self.resolve_top(game)
                live = self._current(game, source)
                if reply_name == self.seize:
                    self.assertEqual(("battlefield", "C"), (live.zone, live.controller))
                else:
                    self.assertEqual("graveyard", live.zone)
                self.assertEqual((4, 4), self._stats(game, body))
                game = self._activate_and_choose(
                    game, branch, hidden, mutation_bearer=body if branch == "first" else None,
                )
                self.assertEqual(expected, self._stats(game, body))
                self.assertEqual((4, 4), self._stats(game, other))
                turn = game.state.turn_sequence
                self.until(game, lambda current: current.state.turn_sequence > turn)
                self.assertEqual((4, 4), self._stats(game, body))
                self.replay(game, load=True)

    def test_stale_bearer_reentry_creates_no_resolution_choice(self):
        game, program, source, body, other, _hidden = self._scene(21032603)
        destroy = self.add(game.engine, self.destroy, seat="C", zone="hand")
        recall = self.add(game.engine, self.recall, seat="C", zone="hand")
        self.checkpoint(game)
        self._announce(game, program, source, body)
        original_bearer = self._current(game, body).logical_object_id
        self.cast(game, "C", destroy, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", self._current(game, source).zone)
        self.cast(game, "C", recall, [body.ref])
        self.resolve_top(game)
        self.cast(game, "B", body)
        self.resolve_top(game)
        self.assertNotEqual(original_bearer, self._current(game, body).logical_object_id)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((4, 4), self._stats(game, body))
        self.assertEqual((4, 4), self._stats(game, other))
        self.replay(game, load=True)

    def test_resolution_choice_requires_exact_scope_and_pair(self):
        program = self._program()
        self.assertIsNone(program.target_schema)
        effect, = program.effects
        self.assertEqual("choose_option", effect["op"])
        for changed in (
            replace(program, event="permanent.enter", handlers=[]),
            replace(program, target_schema={"zones": ["battlefield"], "categories": ["permanent"], "count": 1}),
            replace(program, effects=[effect, effect]),
            replace(program, effects=[{**dict(effect), "extra": True}]),
            replace(program, effects=[{**dict(effect), "attached_stat_choice": {
                "schema_version": True, "stat_pairs": [[2, -1], [-1, 2]],
            }}]),
            replace(program, effects=[{**dict(effect), "attached_stat_choice": {
                "schema_version": 1, "stat_pairs": [[2, -1], [2, -1]],
            }}]),
        ):
            with self.subTest(event=changed.event, targets=changed.target_schema, count=len(changed.effects)):
                report = bind_semantic_program_runtime(
                    changed, capability_registry=self.registry, profile=self.profile,
                )
                self.assertFalse(report["strict"])
