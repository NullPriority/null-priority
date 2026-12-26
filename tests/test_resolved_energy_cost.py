import unittest

from quorune.semantic_runtime.resolved_energy_cost import (
    energy_alternative_cost, positive_energy_choice,
)
from quorune.semantic_runtime.energy_payment import PayEnergyIntent


class EnergyCostTests(unittest.TestCase):
    def test_raptor(self):
        self.assertEqual((), energy_alternative_cost("A", 0, 0, "cast"))
        self.assertEqual((PayEnergyIntent("A", "A", 2, "cast"),),
                         energy_alternative_cost("A", 3, 2, "cast"))
        for amount in (None, -1, True, 4, 2.0):
            with self.assertRaises(ValueError):
                energy_alternative_cost("A", 3, amount, "cast")

    def test_aetherkite(self):
        self.assertEqual(PayEnergyIntent("A", "A", 5, "entry"),
                         positive_energy_choice("A", 5, 5, "entry"))
        for amount in (0, -1, True, 6, 2.0):
            with self.assertRaises(ValueError):
                positive_energy_choice("A", 5, amount, "entry")

    def test_live_payment_stale_balance_and_replay(self):
        from types import SimpleNamespace
        from quorune.energy_payment import execute_energy_payment
        from quorune.errors import GameRuleError

        def run(cost):
            log = []
            payer = SimpleNamespace(energy=3, poison=1, counters={})
            other = SimpleNamespace(energy=4, poison=2, counters={})
            host = SimpleNamespace(state=SimpleNamespace(players={"A": payer, "B": other}),
                                   _log=lambda *a, **k: log.append((a, k)))
            execute_energy_payment(host, cost)
            with self.assertRaises(GameRuleError):
                execute_energy_payment(host, cost)
            self.assertEqual((1, 1, 4, 1), (payer.energy, payer.poison, other.energy, len(log)))
            return log

        for intent in (positive_energy_choice("A", 3, 2, "entry"),
                       *energy_alternative_cost("A", 3, 2, "cast")):
            self.assertEqual(run(intent), run(intent))

    def test_entry_composition_required(self):
        from test_public_query_effect_amounts import query_amount_record
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        prefix = "When this creature enters, you get {E}{E} (two energy counters). Then "
        for i, tail in enumerate((
            "if you cast it from your hand, exile cards from the top of your library until you exile a nonland card. "
            "You may cast that card by paying an amount of {E} equal to its mana value rather than paying its mana cost.",
            "you may pay one or more {E}. When you do, this creature deals that much damage to each other creature.",
        )):
            with self.subTest(tail=tail):
                ir = compile_oracle_card(query_amount_record(prefix + tail, suffix=365203091+i,
                    type_line="Creature — Cat"), capability_registry=load_default_capability_registry(),
                    capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)


from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown


class TargetValueEnergyTests(InheritedNativeFixture, unittest.TestCase):
    COUP = "Confiscation Coup"
    AWAKE = "Jolted Awake"
    IDS = {COUP: "c246cdb4-2fd8-487e-944e-3e52fbd1bbaa", AWAKE: "4306a9e5-6845-4fd4-96ad-8888147612aa"}
    ROOTS = {
        COUP: "spell.energy.gain_four_pay_mv_gain_control",
        AWAKE: "spell.energy.jolted_awake_get_two_pay_mv_reanimate",
    }
    PROFILE = "commander_review"

    @classmethod
    def setUpClass(cls):
        from common import resolve_pinned_card_db
        from fixture_db_support import attach_fixture_db_deck

        attach_fixture_db_deck(
            cls, resolve_pinned_card_db(), "Target mana value",
            commander="Isamaru, Hound of Konda", land="Plains",
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _scene(self, seed, name, subject="Grizzly Bears", *, energy=0, seat=None):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, name, zone="hand")
        self.assertEqual(self.IDS[name], spell.oracle_id)
        self.assert_closed(game, spell)
        target = self.add(game.engine, subject, ref="priced-card",
                          zone="graveyard" if name == self.AWAKE else "battlefield",
                          seat=seat or ("A" if name == self.AWAKE else "B"))
        game.state.players["A"].energy = energy
        return game, spell, target

    def _start(self, game, spell, *, mana=None):
        if mana is None:
            mana = {"W": 1} if spell.printed_name == self.AWAKE else {"C": 3, "U": 2}
        self.prepare(game, mana=mana)
        self.checkpoint(game)
        return self.action(game, "A", spell)

    def _reject(self, game, command, seat="A"):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def _send(self, game, command, seat="A"):
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def _cast(self, game, spell, target):
        before = game.state.players["A"].energy
        self.cast_for(game, "A", spell, [] if target is None else [target.ref])
        self.assertEqual(before, game.state.players["A"].energy)
        self.assertEqual(spell.object_id, game.state.stack[-1].card_object_id)
        self.assertEqual("priority", game.state.pending_decision.kind)

    def _debits(self, game, expected):
        self.assertEqual([("A", n) for n in expected],
                         [(e.details["player"], e.details["amount"]) for e in game.state.events
                          if e.code == "energy.pay"])

    def _offer(self, game, amount, energy):
        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        self.assertEqual("semantic.choice", decision.kind)
        self.assertEqual(["pilot:A"], game.pending_principals())
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual("offer_optional_mana_payment", decision.continuation["effect"]["op"])
        self.assertEqual(amount, ctx["energy_cost"])
        self.assertIs(ctx["payable"], True)
        self.assertEqual(energy, game.state.players["A"].energy)
        self.assertEqual(1, len(game.state.stack))
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertIsNone(game.packet(viewer, full=True)["decision"])
        self._debits(game, [])

    def _answer(self, game, pay):
        command = {"action_id": "choose", "pay": pay}
        self._reject(game, command, "B")
        self._send(game, command)

    def _finish(self, game, spell, expected, debit):
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.stack)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertEqual(expected, game.state.players["A"].energy)
        self._debits(game, [debit] if debit else [])
        self.replay(game)

    def test_control_target_and_resolution_legality(self):
        for i, reply in enumerate(("Cloudshift", "Unsummon")):
            game, spell, target = self._scene(3001201 + i, self.COUP)
            own = self.add(game.engine, "Ornithopter")
            land = self.add(game.engine, "Plains", ref="wrong-zone-or-kind")
            answer = self.add(game.engine, reply, seat="B", zone="hand")
            game.state.players["B"].mana_pool.update({"W": 1, "U": 1})
            offer = self._start(game, spell)
            legal = offer["target_schema"]["legal_refs"]
            self.assertIn(own.ref, legal)
            self.assertIn(target.ref, legal)
            self.assertNotIn(land.ref, legal)
            for refs in ([], [target.ref, own.ref], [land.ref]):
                self._reject(game, {"action_id": offer["id"], "targets": refs, "pay": "auto"})
            initial = target.logical_object_id
            self._cast(game, spell, target)
            self.cast_for(game, "B", answer, [target.ref])
            self._finish(game, spell, 0, 0)
            actual = game.state.cards[target.object_id]
            self.assertNotEqual(initial, actual.logical_object_id)
            self.assertEqual(("battlefield" if i == 0 else "hand", "B"), (actual.zone, actual.owner))

    def test_control_gain_decline_or_insufficient(self):
        for i, (provider, owner, gain) in enumerate((
            (None, "A", 4), ("Vorinclex, Monstrous Raider", "A", 8),
            ("Vorinclex, Monstrous Raider", "C", 2), ("Solemnity", "C", 0),
        )):
            game, spell, target = self._scene(3001210 + i, self.COUP, "Hill Giant")
            if provider:
                self.add(game.engine, provider, seat=owner)
            self._start(game, spell)
            self._cast(game, spell, target)
            if gain >= 4:
                self._offer(game, 4, gain)
                self._answer(game, False)
            self._finish(game, spell, gain, 0)
            self.assertEqual("B", game.state.cards[target.object_id].controller)

    def test_control_live_value_paid_zero_and_copy(self):
        for i, (name, pay) in enumerate((("Ornithopter", False), ("Ornithopter", True),
                                         ("Darksteel Citadel", True), ("Endless One", True))):
            game, spell, target = self._scene(3001220 + i, self.COUP, name)
            if name == "Endless One":
                target.counters["+1/+1"] = 6
            self._start(game, spell)
            self._cast(game, spell, target)
            self._offer(game, 0, 4)
            self._answer(game, pay)
            self._finish(game, spell, 4, 0)
            self.assertEqual("A" if pay else "B", game.state.cards[target.object_id].controller)
        game, spell, model = self._scene(3001225, self.COUP)
        copy = self.add(game.engine, "Cackling Counterpart", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"C": 1, "U": 2})
        self._start(game, spell)
        self.cast_for(game, "B", copy, [model.ref])
        self.assertIsNone(self.resolve(game))
        token, = [c for c in game.state.cards.values() if c.is_token and c.controller == "B"]
        self._cast(game, spell, token)
        self._offer(game, 2, 4)
        self._answer(game, True)
        self._finish(game, spell, 2, 2)
        self.assertEqual("A", game.state.cards[token.object_id].controller)
        self.assertEqual("B", game.state.cards[model.object_id].controller)

    def test_control_indefinite_and_departure(self):
        for i, departing in enumerate(("A", "B")):
            game, spell, target = self._scene(3001230 + i, self.COUP)
            target.tapped = True
            original = target.logical_object_id
            self._start(game, spell)
            self._cast(game, spell, target)
            self._offer(game, 2, 4)
            self._answer(game, True)
            self._finish(game, spell, 2, 2)
            current = game.state.cards[target.object_id]
            self.assertEqual((original, "A", "B", True),
                             (current.logical_object_id, current.controller, current.owner, current.tapped))
            self.assertNotIn("haste", game.engine._combat_keywords(current))
            self.until(game, lambda g: g.state.active_player == "B" and g.state.pending_decision.kind == "priority")
            self.assertEqual("A", game.state.cards[target.object_id].controller)
            self.priority(game, departing)
            self._send(game, {"action_id": "concede", "choices": {"confirm_concede": True}}, departing)
            self.assertFalse(game.state.players[departing].in_game)
            card = game.state.cards[target.object_id]
            if departing == "B":
                self.assertEqual("outside", card.zone)
            else:
                self.assertEqual(("battlefield", "B"), (card.zone, card.controller))
            self.replay(game)

    def test_return_zero_or_invalid_target(self):
        game, spell, target = self._scene(3001240, self.AWAKE)
        other = self.add(game.engine, "Ornithopter", zone="graveyard")
        enemy = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="foreign-body")
        land = self.add(game.engine, "Island", zone="graveyard", ref="not-a-body")
        offer = self._start(game, spell)
        self.assertEqual({target.ref, other.ref}, set(offer["target_schema"]["legal_refs"]))
        for refs in ([enemy.ref], [land.ref], [target.ref, other.ref]):
            self._reject(game, {"action_id": offer["id"], "pay": "auto", "targets": refs})
        self._cast(game, spell, None)
        self._finish(game, spell, 2, 0)
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)

        game, spell, target = self._scene(3001241, self.AWAKE)
        crypt = self.add(game.engine, "Tormod's Crypt", seat="B")
        self._start(game, spell)
        self._cast(game, spell, target)
        self.priority(game, "B")
        offers = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        use, = [row for row in offers if row["id"].startswith("activate:" + crypt.ref + ":")]
        self._send(game, {"action_id": use["id"], "targets": ["A"], "pay": "auto"}, "B")
        self._finish(game, spell, 0, 0)
        self.assertEqual("exile", game.state.cards[target.object_id].zone)

        game, spell, target = self._scene(3001242, self.AWAKE)
        self._start(game, spell)
        self._cast(game, spell, target)
        original = target.logical_object_id
        game.engine.move_card(target.object_id, "exile", log=False)
        game.engine.move_card(target.object_id, "graveyard", log=False)
        self.checkpoint(game)
        self._finish(game, spell, 0, 0)
        self.assertNotEqual(original, game.state.cards[target.object_id].logical_object_id)
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)

    def test_return_gain_and_decline(self):
        for i, (provider, cost, expected) in enumerate((
            (None, 2, 2), (None, 4, 2), ("Vorinclex, Monstrous Raider", 4, 4), ("Solemnity", 2, 0),
        )):
            subject = "Grizzly Bears" if cost == 2 else "Hill Giant"
            game, spell, target = self._scene(3001250 + i, self.AWAKE, subject)
            if provider:
                self.add(game.engine, provider)
            self._start(game, spell)
            self._cast(game, spell, target)
            if expected >= cost:
                self._offer(game, cost, expected)
                self._answer(game, False)
            self._finish(game, spell, expected, 0)
            self.assertEqual("graveyard", game.state.cards[target.object_id].zone)

    def test_return_live_value_and_paid_zero(self):
        for i, (name, cost, pay) in enumerate((
            ("Grizzly Bears", 2, True), ("Hill Giant", 4, True),
            ("Ornithopter", 0, True), ("Ornithopter", 0, False),
            ("Darksteel Citadel", 0, True), ("Endless One", 0, True),
        )):
            initial = 2 if cost == 4 else 0
            game, spell, target = self._scene(3001260 + i, self.AWAKE, name, energy=initial)
            self._start(game, spell)
            original = target.logical_object_id
            self._cast(game, spell, target)
            self._offer(game, cost, initial + 2)
            self._answer(game, pay)
            self._finish(game, spell, initial + 2 - cost, cost)
            current = game.state.cards[target.object_id]
            self.assertEqual(pay, current.logical_object_id != original)
            # An X=0 body really enters and dies to the subsequent state-based check.
            expected = "battlefield" if pay and name != "Endless One" else "graveyard"
            self.assertEqual((expected, "A"), (current.zone, current.owner))

    def test_return_entry_replacement_and_resume(self):
        game, spell, target = self._scene(3001270, self.AWAKE, "Clone", energy=2)
        model = self.add(game.engine, "Ornithopter", seat="C")
        self._start(game, spell)
        self._cast(game, spell, target)
        self._offer(game, 4, 4)
        self._answer(game, True)
        decision = game.state.pending_decision
        self.assertEqual(("replacement.order", ["A"]), (decision.kind, decision.actors))
        self.assertEqual(0, game.state.players["A"].energy)
        self._debits(game, [4])
        self.assertEqual(1, len(game.state.stack))
        self.assertEqual(spell.object_id, game.state.stack[-1].card_object_id)
        game = self.replay(game, load=True)
        self._reject(game, {"action_id": "choose", "pay": True})
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        copy, = [o for o in options if model.ref in o["id"] and not o["id"].startswith("decline:")]
        self._send(game, {"action_id": "choose", "replacement": copy["id"]})
        self._finish(game, spell, 0, 4)
        current = game.state.cards[target.object_id]
        self.assertEqual(("battlefield", "A"), (current.zone, current.controller))
        self.assertEqual(0, game.engine._effective_card_data(current)["mana_value"])
        self.assertIn("Ornithopter", game.engine.display_name(current.object_id))

    def test_return_preserves_cycling(self):
        game, spell, target = self._scene(3001280, self.AWAKE, energy=3)
        self.prepare(game, mana={"C": 2})
        self.checkpoint(game)
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        ability, = [row for row in rows if row["id"].startswith("activate:" + spell.ref + ":")]
        self.assertFalse(ability.get("target_schema"))
        before = len(game.state.players["A"].draw_history)
        self._send(game, {"action_id": ability["id"], "pay": "auto"})
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual(before, len(game.state.players["A"].draw_history))
        self.assertFalse(game.state.stack[-1].targets)
        self._finish(game, spell, 3, 0)
        self.assertEqual(before + 1, len(game.state.players["A"].draw_history))
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)

    def test_spell_energy_closed_shapes(self):
        from copy import deepcopy
        from dataclasses import replace
        from unittest.mock import patch

        from capability_evidence_support import build_verified_capability_registry
        from common import ROOT
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.replacement.immutable import thaw_value
        from quorune.rules.capabilities import read_capability_registry_document
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        from test_controller_creature_keyword_absence import register_card

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        evidence = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        discovered = set(discover_tests(ROOT).values())

        def compile_card(record, registry):
            return compile_oracle_card(record, capability_registry=registry, capability_profile=self.PROFILE)

        def strict(program):
            return bind_semantic_program_runtime(
                program, capability_registry=self.registry, profile=self.PROFILE,
            )["strict"]

        for name, root in self.ROOTS.items():
            coup = name == self.COUP
            record = self.db.by_oracle_id(self.IDS[name])
            self.assertEqual(name, record.name)
            self.assertEqual(15 if coup else 10, len(self.db.rulings(record)))
            ir = compile_card(record, self.registry)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            nodes = ir.faces[0].nodes
            self.assertEqual(record.oracle_text.splitlines(),
                             [record.oracle_text[n.span.start:n.span.end] for n in nodes])
            self.assertTrue(all(n.exact and n.lowerable for n in nodes))
            report, registered = register_card(self.db, self.registry, name)
            self.assertTrue(report["strict_capability_ready"], report["blockers"])
            self.assertEqual("capability_closed", report["trust_basis"])
            programs = registered.programs_for_oracle(record.oracle_id)
            # Cycling registers a catalog entry alongside its executable ability.
            self.assertEqual(1 if coup else 2, len(nodes))
            self.assertEqual(1 if coup else 3, len(programs))
            self.assertCountEqual([] if coup else ["ability:ab2", "ability:catalog:front:ab2"],
                                  [p.ability_id for p in programs if p.event == "activate"])
            program, = [p for p in programs if p.event == "resolve"]
            self.assertTrue(strict(program))
            gain, offer = thaw_value(program.effects)
            self.assertEqual({"op": "place_player_counters", "subjects": "controller", "counter": "energy",
                              "amount": 4 if coup else 2, "source": "$source"}, gain)
            self.assertEqual("gain_control" if coup else "reanimate", offer["target_value_energy"])
            self.assertEqual("$controller", offer["player"])
            schema = thaw_value(program.target_schema)
            self.assertEqual({"artifact", "creature"}, set(schema["types_any"]))
            self.assertEqual(["battlefield"] if coup else ["graveyard"], schema["zones"])
            if not coup:
                self.assertEqual(("you", 0, 1), (schema["owner_relation"], schema["min"], schema["max"]))
            for delta in ({"target_schema": None}, {"active_zone": "graveyard"},
                          {"target_schema": {**schema, "owner_relation": "opponent"}},
                          {"effects": [offer, gain]}, {"effects": [gain, offer, offer]},
                          {"effects": [{**gain, "amount": True}, offer]},
                          {"effects": [{**gain, "amount": 2 if coup else 4}, offer]},
                          {"effects": [gain, {**offer, "player": "B"}]},
                          {"effects": [gain, {**offer, "target_value_energy": "reanimate" if coup else "gain_control"}]},
                          {"effects": [gain, {**offer, "schema_version": True}]},
                          {"effects": [gain, {**offer, "amount": 0}]},
                          {"effects": [gain, {**offer, "effects": [{"op": "draw", "count": 1}]}]}):
                self.assertFalse(strict(replace(program, **delta)), delta)
            for old, replacement in (("If you do", "When you do"), ("you may pay", "pay"),
                                     ("artifact or creature", "artifact or enchantment"),
                                     ("mana value", "power")):
                self.assertIn(old, record.oracle_text)
                changed = replace(record, oracle_text=record.oracle_text.replace(old, replacement))
                self.assertNotEqual("exact", compile_card(changed, self.registry).status)
            with patch("quorune.compiler.fixed_effect_payment_templates.target_value_energy_template",
                       return_value=None) as absent:
                self.assertNotEqual("exact", compile_card(record, self.registry).status)
                self.assertTrue(absent.called)

            required = {root, "counter.producer.fixed_player_effect", "target.revalidate_resolution",
                        "resolution.effect_sequence.fixed_clauses", "cost.energy.fixed_resolution_payment",
                        "effect.choice.optional_fixed_mana_payment"}
            if coup:
                required.update({"continuous.control.fixed_resolution", "target.permanent.characteristic_predicate"})
            else:
                required.add("zone.reanimate.fixed_target")
            self.assertTrue(required <= set(program.capability_dependencies))
            for missing in sorted(required):
                with self.subTest(name=name, supplier=missing):
                    retained = [v for v in program.capability_dependencies if v != missing]
                    incomplete = replace(program, capability_dependencies=retained,
                                         capability_closure=self.registry.closure(retained, profile=self.PROFILE).to_dict())
                    self.assertFalse(strict(incomplete))
                    altered = deepcopy(raw)
                    entry, = [row for row in altered["capabilities"] if row["id"] == missing]
                    self.assertEqual("trusted", entry["status"])
                    entry.update(status="blocked", blockers=["Withdraw one targeted energy supplier"])
                    denied = build_verified_capability_registry(
                        altered, declaration_source=evidence, discovered_test_ids=discovered,
                    )
                    negative = compile_card(record, denied)
                    self.assertFalse(negative.faces[0].nodes[0].exact)
                    blockers = {b for residual in negative.material_residuals for b in residual.blockers}
                    self.assertIn("capability:status:" + missing + ":blocked", blockers)
                    self.assertFalse(any("unverified" in b for b in blockers))
                    if missing == root:
                        sibling = self.AWAKE if coup else self.COUP
                        self.assertEqual("exact", compile_card(self.db.lookup(sibling), denied).status)
                        self.assertTrue(all(n.exact for n in negative.faces[0].nodes[1:]))
            self.assertTrue(strict(program))
            self.assertEqual("exact", compile_card(record, self.registry).status)

    def test_spell_energy_controller_rollback_replay(self):
        from unittest.mock import patch

        from quorune.record import authoritative_state_hash
        from quorune.semantic_choices import target_value_energy
        from quorune.energy_payment import execute_energy_payment
        from quorune.errors import GameRuleError

        for i, name in enumerate((self.COUP, self.AWAKE)):
            game, spell, target = self._scene(3001290 + i, name)
            self._start(game, spell)
            self._cast(game, spell, target)
            gain = 4 if name == self.COUP else 2
            self._offer(game, 2, gain)
            game = self.replay(game, load=True)
            before = authoritative_state_hash(game.state)
            pay = {"action_id": "choose", "pay": True}
            for invalid in ({"pay": 1}, {"pay": "yes"}, {"amount": 0}, {"target": spell.ref},
                            {"target_value_energy": "reanimate" if i == 0 else "gain_control"}):
                self._reject(game, {**pay, **invalid})
            self._reject(game, pay, "C")
            self.assertEqual(before, authoritative_state_hash(game.state))
            stale = self.replay(game, load=True)
            stale.state.players["A"].energy += 1
            self._reject(stale, pay)
            self._debits(stale, [])
            stale = self.replay(game, load=True)
            stale.engine.move_card(target.object_id, "exile", log=False)
            self._reject(stale, pay)
            self._debits(stale, [])

            def fail_after_debit(sink, intent):
                execute_energy_payment(sink, intent)
                raise GameRuleError("Interrupt the paid branch after the real debit")

            with patch("quorune.semantic_runtime.life_execution.execute_energy_payment",
                       side_effect=fail_after_debit) as interrupted:
                self._reject(game, pay)
                interrupted.assert_called_once()
            self.assertEqual(before, authoritative_state_hash(game.state))
            self._debits(game, [])

            def finish(branch):
                self._send(branch, pay)
                self.assertIsNone(self.resolve(branch))
                self.assertEqual(gain - 2, branch.state.players["A"].energy)
                self._debits(branch, [2])
                card = branch.state.cards[target.object_id]
                return card.zone, card.controller

            omitted = self.replay(game, load=True)
            with patch.object(target_value_energy, "paid_effects", return_value=()) as missing:
                observed = finish(omitted)
                missing.assert_called_once()
            self.assertEqual("battlefield" if i == 0 else "graveyard", observed[0])
            if i == 0:
                self.assertEqual("B", observed[1])
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertEqual(("battlefield", "A"), finish(game))
            self._reject(game, pay)
            self._debits(game, [2])
            self.replay(game, load=True)
