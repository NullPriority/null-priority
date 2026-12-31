"""The Equipment controller owns the private replayable permission."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from fixture_db_support import attach_fixture_db_deck, verified_original_fixture
from scripts.build_test_database import build_fixture_database
from scripts.compact_ci_dependencies import read_card_fixture
import json
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
import test_self_public_zone_casting as self_zone
from quorune.attachments import attach_objects
from quorune.opponent_library_exile_model import DAMAGED_PLAYER_PRIVATE_TOP_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.private_opponent_top_exile import current_private_top_exile_permission


CARD = "Dream-Thief's Bandana"
ORACLE_ID = "3c958b5f-680b-45fc-8c3d-27b23677436e"


class EquippedDamagePrivateExileTests(InheritedNativeFixture, unittest.TestCase):
    prepare = self_zone.SelfPublicZoneRuntimeTests.prepare

    setUpClass = native_database_setup(
        filename="damage-private-exile.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "inherited-rule-composition-cards.json",
            "attachment-damage-cards.json",
            "equipped-damage-player-private-exile-cards.json",
        ),
        deck_name="Equipment exile",
        land="Generic Bound Plains",
        land_count=20,
    )

    def test_original_and_nearby_role_or_payment_sentences(self):
        card = self.db.by_oracle_id(ORACLE_ID)

        def closure(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = closure(card)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "damage.dealt")
        self.assertIn(DAMAGED_PLAYER_PRIVATE_TOP_CAPABILITY, trigger.capability_dependencies)
        self.assertEqual("$context.target", trigger.effects[0]["library_owner"])
        for old, new in (("a player", "an opponent"), ("combat damage", "damage"),
                         ("mana of any type", "mana of any color"), ("face down", "face up")):
            changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertNotEqual("exact", closure(changed).status)
        with patch("quorune.compiler.opponent_library_exile_templates.each_opponent_library_top_exile_result",
                   return_value=None):
            self.assertNotEqual("exact", closure(card).status)

        from capability_evidence_support import build_verified_capability_registry

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in raw["capabilities"] if row["id"] == "attachment.reference.current_or_lki").update(
            status="blocked", blockers=["Withdraw the attached damage identity"],
        )
        registry = build_verified_capability_registry(raw)
        blocked = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
        self.assertNotEqual("exact", blocked.status)

    def damage_fixture(self, *, seed, attacker, damaged, top_name):
        game = self.session(seed)
        host = game.engine
        source = self.add(host, CARD, ref="bandana-private-source")
        body = self.add(host, "Grizzly Bears", seat=attacker, ref="bandana-actual-attacker")
        body.acquired_control_turn_count = -1
        attach_objects(game.state.cards, source, body, source_timestamp=source.zone_timestamp, players=game.state.players)
        self.add(host, "Wastes", ref="bandana-colorless-one")
        self.add(host, "Wastes", ref="bandana-colorless-two")
        top = self.add(host, top_name, seat=damaged, zone="library", ref="bandana-only-known-exile")
        library = game.state.players[damaged].zones["library"]
        self.assertIn(top.object_id, library)
        library.remove(top.object_id)
        library.append(top.object_id)
        removal = self.add(host, "Disenchant", seat="C", zone="hand", ref="bandana-removal")
        self.add(host, "Generic Bound Plains", seat="C", ref="bandana-removal-white")
        self.add(host, "Wastes", seat="C", ref="bandana-removal-generic")
        scenario.prepare_checkpoint(self, game, source, top, actor=attacker, active=attacker)
        self.until(game, lambda s: s.state.pending_decision is not None and s.state.pending_decision.kind == "combat.attackers")
        result = game.act("pilot:" + attacker, {"action_id": "attack", "attackers": {body.ref: damaged}})
        self.assertTrue(result.ok, result.summary)
        self.until(game, lambda s: s.state.cards[top.object_id].zone == "exile")
        return game, source, top, removal

    def assert_hidden_from(self, game, card, seat):
        state = game.packet("pilot:" + seat, full=True)["state"]
        row, = (entry for entry in state["players"][card.owner]["ex"] if entry["id"] == card.ref)
        self.assertEqual("?", row["n"])
        self.assertNotIn("cid", row)
        self.assertNotIn(card.ref, state.get("action_explanations", {}))
        self.assertIsNone(current_private_top_exile_permission(game.state, seat, card))

    def assert_only_equipment_controller_sees(self, game, top):
        card = game.state.cards[top.object_id]
        self.assertTrue(card.face_down)
        self.assertEqual(["A"], card.known_to)
        state = game.packet("pilot:A", full=True)["state"]
        row, = (entry for entry in state["players"][card.owner]["ex"] if entry["id"] == card.ref)
        self.assertEqual(card.printed_name, row["n"])
        for seat in "BCD":
            self.assert_hidden_from(game, card, seat)

    def test_actual_foreign_top_only_viewer_can_pay_any_type_after_equipment_leaves(self):
        game, source, top, removal = self.damage_fixture(
            seed=57624971, attacker="A", damaged="B", top_name="Grizzly Bears",
        )
        self.assert_only_equipment_controller_sees(game, top)
        game = self.replay(game, load=True)
        self.cast(game, "C", removal, [source.ref])
        self.resolve(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assert_only_equipment_controller_sees(game, top)
        self.until(game, lambda s: s.state.phase == "postcombat_main" and s.state.priority_player == "A")
        self.cast(game, "A", top)
        self.assertEqual("A", game.state.stack[-1].controller)
        self.assertTrue(self.resolve(game) is None)
        final = game.state.cards[top.object_id]
        self.assertEqual(("battlefield", "A", "B"), (final.zone, final.controller, final.owner))
        self.replay(game, load=True)

    def test_actual_other_players_attacker_can_damage_equipment_controller(self):
        game, _, top, _ = self.damage_fixture(seed=57624972, attacker="B", damaged="A", top_name="Forest")
        self.assert_only_equipment_controller_sees(game, top)
        retained = current_private_top_exile_permission(game.state, "A", game.state.cards[top.object_id])
        self.assertTrue(retained["allow_land"])
        self.assertTrue(retained["allow_any_mana_type"])
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "land:" + top.ref}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.replay(game, load=True)

    def test_actual_departed_viewer_leaves_foreign_card_hidden(self):
        game, _, top, _ = self.damage_fixture(seed=57624973, attacker="A", damaged="B", top_name="Forest")
        self.assert_only_equipment_controller_sees(game, top)
        self.until(game, lambda s: s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "priority" and s.state.priority_player == "A")
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "concede", "confirm_concede": True})
        current = game.state.cards[top.object_id]
        self.assertEqual("exile", current.zone)
        self.assertTrue(current.face_down)
        for seat in "BCD":
            self.assert_hidden_from(game, current, seat)
        self.assertIsNone(current_private_top_exile_permission(game.state, "A", current))
        self.replay(game, load=True)


class SourceDamagePrivateExileTests(InheritedNativeFixture, unittest.TestCase):
    prepare = self_zone.SelfPublicZoneRuntimeTests.prepare
    name = "Klaw, Master of Sound"
    oracle_id = "8eaa8833-ab9e-4bd8-92de-63e195b8d912"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        selected, _ = verified_original_fixture(
            fixtures / "pinned-ci-backfill-part-01-cards.json", folder, cls.name, cls.oracle_id,
        )
        support = read_card_fixture(fixtures / "combat-damaged-player-metric-cards.json")
        fog, = [card for card in support["cards"] if card["name"] == "Fog"]
        support["cards"] = [fog]
        support["rulings"] = [r for r in support.get("rulings", ()) if r["oracle_id"] == fog["oracle_id"]]
        fog_fixture = folder / "fog.json"
        fog_fixture.write_text(json.dumps(support), encoding="utf-8")
        path = folder / "private-top.sqlite3"
        build_fixture_database([selected, fog_fixture, fixtures / "bound-effect-program-cards.json",
                                fixtures / "inherited-rule-composition-cards.json"], path)
        attach_fixture_db_deck(cls, path, "Private combat exile", commander="Isamaru, Hound of Konda")

    def test_source_damage_original_and_independent_withdrawals(self):
        from capability_evidence_support import build_verified_capability_registry

        card = self.db.by_oracle_id(self.oracle_id)
        self.assertEqual((self.name, "{2}{B}", "3", "3"), (card.name, card.mana_cost, card.power, card.toughness))
        self.assertFalse(self.db.rulings(card))

        def compile_record(record, registry):
            return compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")

        ir = compile_record(card, self.registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        keyword, play, hit = ir.faces[0].nodes
        self.assertEqual(("Deathtouch", "land.played", "damage.dealt.self"), (keyword.text, play.event, hit.event))
        self.assertEqual("$context.target", hit.effects[0]["library_owner"])
        self.assertEqual("$source.zone_object", play.effects[0]["card"])
        self.assertNotIn(DAMAGED_PLAYER_PRIVATE_TOP_CAPABILITY, hit.capability_dependencies)
        for node in (keyword, play, hit):
            self.assertEqual(node.text, card.oracle_text[node.span.start:node.span.end])
            self.assertTrue(node.exact and node.lowerable)
        for index, cap in ((1, "trigger.play_from_exile.self_indestructible_eot"),
                           (1, "trigger.subscription.fixed_multi_event"),
                           (2, "trigger.combat_damage.exile_opponent_top_facedown_play_any_mana"),
                           (2, "mana.spending.as_though")):
            with self.subTest(withdrawn=cap):
                raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
                next(r for r in raw["capabilities"] if r["id"] == cap).update(
                    status="blocked", blockers=["Private play witness withdrawal"])
                denied = compile_record(card, build_verified_capability_registry(raw))
                self.assertFalse(denied.faces[0].nodes[index].exact)
                self.assertTrue(denied.faces[0].nodes[3 - index].exact)
                self.assertTrue(any("status:" + cap + ":blocked" in b
                                    for r in denied.material_residuals for b in r.blockers))
        for old, new in (("any type", "any color"), ("combat damage", "damage"), ("face down", "face up"),
                         ("Klaw gains", "another creature gains"), ("you play", "an opponent plays")):
            with self.subTest(changed=new):
                other = replace(card, oracle_text=card.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_record(other, self.registry).status)

    def test_exile_play_requires_both_physical_guards(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from test_controller_creature_keyword_absence import register_card

        binding, semantics = register_card(self.db, self.registry, self.name)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        trigger, = [p for p in semantics.programs_for_oracle(self.oracle_id) if p.event == "land.played"]
        rows = trigger.event_condition["event_subscriptions"]
        self.assertEqual(["land.played", "spell.cast"], [r["event"] for r in rows])
        for index, row in enumerate(rows):
            for guard in ({"field": "physical_card", "op": "eq", "value": True},
                          {"field": "from", "op": "eq", "value": "exile"}):
                with self.subTest(event=row["event"], guard=guard["field"]):
                    self.assertIn(guard, row["condition"]["all"])
                    weakened = [dict(value) for value in rows]
                    weakened[index]["condition"] = {"all": [c for c in row["condition"]["all"] if c != guard]}
                    bound = bind_semantic_program_runtime(
                        replace(trigger, event_condition={"event_subscriptions": weakened}),
                        capability_registry=self.registry, profile="commander_review",
                    )
                    self.assertFalse(bound["strict"], bound)

    def attack_for_exile(self, seed, *, top_name="Grizzly Bears", prevent=False, pending=False):
        game = self.session(seed)
        source = self.add(game.engine, self.name, ref="exile-attacker")
        source.acquired_control_turn_count = -1
        for index in range(2):
            self.add(game.engine, "Wastes", ref=f"payment-{index}")
        if top_name:
            top = self.add(game.engine, top_name, seat="B", zone="library", ref="private-top")
            top.known_to.clear()
            top.revealed_to.clear()
            library = game.state.players["B"].zones["library"]
            library.remove(top.object_id)
            library.append(top.object_id)
        else:
            top = None
            for oid in tuple(game.state.players["B"].zones["library"]):
                game.engine.move_card(oid, "graveyard", log=False)
        if prevent:
            fog = self.add(game.engine, "Fog", seat="C", zone="hand")
            forest = self.add(game.engine, "Forest", seat="C", ref="fog-mana")
        scenario.prepare_checkpoint(self, game, source)
        self.assertIn("deathtouch", game.engine._combat_keywords(source))
        self.attack(game, [(source, "B")])
        if prevent:
            self.cast_for(game, "C", fog)
            self.assertTrue(game.state.cards[forest.object_id].tapped)
            self.resolve_top(game)
        if pending:
            self.until(game, lambda s: self.trigger_count(s, source) == 1)
            return game, source, top
        self.until(game, lambda s: s.state.phase == "postcombat_main" and s.state.priority_player == "A")
        self.assertEqual(40 if prevent else 37, game.state.players["B"].life)
        self.assertNotIn("indestructible", game.engine._combat_keywords(game.state.cards[source.object_id]))
        return game, source, top

    def test_source_damage_private_paid_cast_and_cleanup(self):
        game, source, top = self.attack_for_exile(57625001)
        game = self.replay(game, load=True)
        card = game.state.cards[top.object_id]
        self.assertTrue(card.face_down)
        self.assertEqual(["A"], card.known_to)
        permission = current_private_top_exile_permission(game.state, "A", card)
        self.assertTrue(permission["allow_any_mana_type"])
        self.assertFalse(permission["without_mana_cost"])
        for principal in ("pilot:B", "pilot:C", "spectator"):
            view = game.packet(principal, full=True)["state"]
            row, = [r for r in view["players"]["B"]["ex"] if r["id"] == card.ref]
            self.assertEqual("?", row["n"])
            self.assertNotIn("cid", row)
        before = authoritative_state_hash(game.state)
        for seat, payment in (("B", "auto"), ("A", "manual")):
            attempt = {"action_id": "cast:" + card.ref, "pay": payment, "targets": []}
            if payment == "manual":
                attempt["payment"] = {}
            self.assertFalse(game.act("pilot:" + seat, attempt).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast(game, "A", card)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual(2, sum(c.tapped for c in game.state.cards.values() if c.ref.startswith("payment-")))
        self.resolve_top(game)
        self.assertIn("indestructible", game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("battlefield", "A", "B"), (
            game.state.cards[top.object_id].zone, game.state.cards[top.object_id].controller,
            game.state.cards[top.object_id].owner))
        self.until(game, lambda s: s.state.active_player == "B")
        self.assertNotIn("indestructible", game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.replay(game, load=True)

    def test_source_damage_land_and_stale_exile(self):
        game, source, top = self.attack_for_exile(57625002, top_name="Forest")
        land = game.state.cards[top.object_id]
        old = land.logical_object_id
        self.assertTrue(current_private_top_exile_permission(game.state, "A", land)["allow_land"])
        command = {"action_id": "play-land:" + land.ref}
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertIn("indestructible", game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.assertEqual("A", game.state.cards[top.object_id].controller)
        game = self.replay(game, load=True)
        game.engine.move_card(top.object_id, "exile", log=False)
        returned = game.state.cards[top.object_id]
        self.assertNotEqual(old, returned.logical_object_id)
        self.assertIsNone(current_private_top_exile_permission(game.state, "A", returned))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_source_damage_empty_library_and_prevention(self):
        for prevent in (False, True):
            with self.subTest(prevent=prevent):
                game, _, top = self.attack_for_exile(57625003 + int(prevent),
                                                    top_name="Forest" if prevent else None, prevent=prevent)
                self.assertFalse(game.state.players["B"].zones["exile"])
                if top:
                    self.assertEqual("library", game.state.cards[top.object_id].zone)
                self.replay(game)

    def test_source_damage_private_commit_rollback(self):
        from quorune.errors import GameRuleError
        from quorune.rules.private_opponent_top_exile import PrivateTopExileBatch
        from quorune.rules.opponent_library_exile_triggers import library_exile_trigger_runtime_dependencies

        game, source, top = self.attack_for_exile(57625006, pending=True)
        trigger = game.state.stack[-1]
        program = game.engine.semantics.get(trigger.semantic_key)
        self.assertEqual("B", trigger.context["target"])
        for change in ({"schema_version": True}, {"library_owner": "$controller"},
                       {"without_mana_cost": True}, {"schema_version": 5}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                library_exile_trigger_runtime_dependencies(replace(
                    program, effects=({**program.effects[0], **change},)))
        actual = PrivateTopExileBatch.grant_committed
        attempts = []

        def interrupt(batch, card):
            actual(batch, card)
            attempts.append((card.object_id, card.zone, card.face_down))
            raise GameRuleError("Interrupted after private arrival")

        with patch.object(PrivateTopExileBatch, "grant_committed", interrupt):
            for _ in range(8):
                prior = authoritative_state_hash(game.state)
                count = len(game.commands)
                principal = game.pending_principals()[0]
                result = game.act(principal, {"action_id": "pass"})
                if not result.ok:
                    break
            else:
                self.fail("A private exile fault failed to interrupt resolution")
        self.assertEqual([(top.object_id, "exile", True)], attempts)
        self.assertEqual(prior, authoritative_state_hash(game.state))
        self.assertEqual(count, len(game.commands))
        restored = game.state.cards[top.object_id]
        self.assertEqual("library", restored.zone)
        self.assertIsNone(current_private_top_exile_permission(game.state, "A", restored))
        scenario.accepted_action(self, game.act, principal, {"action_id": "pass"})
        self.assertEqual("exile", game.state.cards[top.object_id].zone)
        self.assertEqual(0, self.trigger_count(game, source))
        self.replay(game, load=True)

    def test_exile_play_omitted_protection_mutant(self):
        from quorune.rules import permanent_resolution_choices

        actual = permanent_resolution_choices.controlled_creature_protection_result

        def change_keyword(ref):
            return {**actual(ref), "keyword": "Vigilance"}

        game, source, top = self.attack_for_exile(57625007, top_name="Forest")
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "play-land:" + top.ref})
        item = game.state.stack[-1]
        self.assertEqual(source.object_id, item.source_object_id)
        program = game.engine.semantics.get(item.semantic_key)
        from quorune.rules.event_subscriptions import physical_card_play_runtime_dependencies
        self.assertTrue(physical_card_play_runtime_dependencies(program))
        with patch.object(permanent_resolution_choices, "controlled_creature_protection_result", change_keyword):
            with self.assertRaisesRegex(ValueError, "Temporary protection"):
                physical_card_play_runtime_dependencies(program)

        from contextlib import nullcontext
        from quorune.continuous_effects import ContinuousOperation, Layer
        from quorune.effect_runtime import temporary_characteristic_effects as owner

        # Keep the guard check above separate from a real omission after binding.
        self.assertEqual("trigger:front:n2", program.ability_id)
        self.assertEqual("grant_keyword_until_end_of_turn", program.effects[0]["op"])
        target = source.object_id, source.logical_object_id
        commit = owner._commit_temporary_characteristic_effect
        hits = []

        def omit(host, effect, card, *, layer, sublayer, operations):
            if ((card.object_id, card.logical_object_id) == target
                    and layer == Layer.ABILITY and sublayer == "6"
                    and effect.get("keyword") == "Indestructible"
                    and operations == (ContinuousOperation("add_ability", "Indestructible"),)):
                self.assertIsNotNone(host.state.continuous_effects)
                hits.append(target)
                return True
            return commit(host, effect, card, layer=layer, sublayer=sublayer, operations=operations)

        def witness(*, drop=False):
            attempt = self.replay(game, load=True)
            hits.clear()
            with patch.object(owner, "_commit_temporary_characteristic_effect", omit) if drop else nullcontext():
                self.assertIsNone(self.resolve(attempt))
            self.assertIs(commit, owner._commit_temporary_characteristic_effect)
            self.assertEqual([target] if drop else [], hits)
            current = attempt.state.cards[source.object_id]
            self.assertEqual(target, (current.object_id, current.logical_object_id))
            self.assertEqual("battlefield", current.zone)
            self.assertEqual(0, self.trigger_count(attempt, current))
            self.assertEqual("A", attempt.state.cards[top.object_id].controller)
            keywords = attempt.engine._combat_keywords(current)
            self.assertIn("deathtouch", keywords)
            if "indestructible" not in keywords:
                self.fail("Missing resolved indestructible")
            self.replay(attempt, load=True)
            return authoritative_state_hash(attempt.state)

        clean = witness()
        with self.assertRaisesRegex(AssertionError, "^Missing resolved indestructible$"):
            witness(drop=True)
        self.assertEqual(clean, witness())

    def test_source_damage_private_grant_mutation(self):
        def witness():
            game, _, top = self.attack_for_exile(57625005)
            card = game.state.cards[top.object_id]
            self.assertEqual("exile", card.zone)
            self.assertTrue(card.face_down)
            self.assertIsNotNone(current_private_top_exile_permission(game.state, "A", card), "Missing paid play")

        witness()
        with patch("quorune.rules.private_opponent_top_exile.PrivateTopExileBatch.grant_committed",
                   return_value=None) as dropped:
            with self.assertRaisesRegex(AssertionError, "Missing paid play"):
                witness()
            dropped.assert_called()
