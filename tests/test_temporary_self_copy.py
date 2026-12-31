"""Native witnesses for temporary self-copy through ordinary activation."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from test_temporary_copy_subject import RevealedTopCopyFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from quorune.rules.temporary_self_copy import TEMPORARY_SELF_COPY_CAPABILITY
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests


class TemporarySelfCopyTests(InheritedNativeFixture, unittest.TestCase):
    copier = "Trial Copying Lens"
    creature = "Generic Bound Body"
    artifact = "Trial Signal Relic"
    destroy = "Trial Artifact Break"
    restore = "Trial Swift Rebuild"
    basic = "Generic Bound Plains"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "temporary-copy.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/temporary-self-copy-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Temporary copy", [
            DeckEntry("Generic Bound Commander",1,"commander"), DeckEntry(cls.basic,30),
        ],["Generic Bound Commander"])

    def quote(self, game, source):
        self.priority(game, "A")
        packet = game.packet("pilot:A", full=True)
        row, = [a for a in packet["decision"]["ctx"]["legal"]["actions"]
                if a["id"].startswith("activate:"+source.ref+":")]
        return row

    def activate(self, game, source, target, *, reject=(), payment=None):
        quote = self.quote(game, source)
        command = {"action_id":quote["id"],"targets":[target.ref],"pay":"auto"}
        if payment is not None:
            command.update(pay="manual", payment=payment)
        before = authoritative_state_hash(game.state)
        for candidate in reject:
            result = scenario.rejected_action(self, game.act, "pilot:A", {**command, "targets":[candidate.ref]})
            self.assertEqual(before, authoritative_state_hash(game.state))
        sent = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual("activated_ability", game.state.stack[-1].kind)

    def test_two_temporary_copies_change_the_same_source_then_expire(self):
        game = self.session(707_201)
        source = self.add(game.engine, self.copier)
        creature = self.add(game.engine,self.creature,seat="B")
        artifact = self.add(game.engine,self.artifact,seat="C")
        hidden = self.add(game.engine,self.artifact,seat="D",zone="hand",ref="private-copy-hidden")
        decoy = self.add(game.engine,self.creature,seat="C",zone="graveyard",ref="copy-wrong-zone")
        source.counters["+1/+1"] = 1
        creature.counters["+1/+1"] = 3
        artifact.tapped = True
        scenario.prepare_checkpoint(self, game, source, artifact, mana={"C":4})
        quote = self.quote(game,source)
        self.assertNotIn(hidden.ref,json.dumps(quote))
        self.activate(game, source, artifact, reject=(hidden, decoy))
        self.activate(game, source, creature)
        game=self.replay(game,load=True)
        self.resolve_top(game)
        live=game.state.cards[source.object_id]
        self.assertEqual(self.creature, game.engine.display_name(live.object_id))
        self.assertEqual(3, game.engine._numeric_stat(live.object_id,"power"))
        self.assertEqual(1, live.counters["+1/+1"])
        self.assertEqual("A",live.controller)
        self.resolve_top(game)
        live=game.state.cards[source.object_id]
        self.assertEqual(self.artifact, game.engine.display_name(live.object_id))
        self.assertFalse(live.tapped)
        self.assertTrue(any(ability.mana_ability for ability in game.engine._activated_abilities(live)))
        game=self.replay(game,load=True)
        turn=game.state.turn_sequence
        self.until(game,lambda s:s.state.turn_sequence>turn)
        live=game.state.cards[source.object_id]
        self.assertEqual(self.copier,game.engine.display_name(live.object_id))
        self.assertNotIn("copy_overrides",live.annotations)
        self.assertEqual(1,live.counters["+1/+1"])
        self.replay(game,load=True)

    def test_old_copy_ability_resolves_after_its_source_reenters(self):
        game=self.session(707_202)
        source=self.add(game.engine,self.copier)
        artifact=self.add(game.engine,self.artifact,seat="C")
        removal=self.add(game.engine,self.destroy,seat="B",zone="hand")
        restore=self.add(game.engine,self.restore,zone="hand")
        original=source.logical_object_id
        self.assert_closed(game,source)
        self.assert_closed(game,removal)
        self.assert_closed(game,restore)
        game.state.players["B"].mana_pool.update({"W":1,"C":1})
        scenario.prepare_checkpoint(self, game, mana={"W":1,"C":2})
        self.activate(game,source,artifact,payment={"C":2})
        self.cast(game,"B",removal,[source.ref])
        self.resolve_top(game)
        current=game.state.cards[source.object_id]
        self.assertEqual("graveyard",current.zone)
        self.assertEqual(1,game.state.players["A"].mana_pool["W"])
        self.cast(game,"A",restore,[current.ref])
        self.resolve_top(game)
        current=game.state.cards[source.object_id]
        self.assertEqual("battlefield",current.zone)
        self.assertNotEqual(original,current.logical_object_id)
        game=self.replay(game,load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(self.copier,game.engine.display_name(source.object_id))
        self.assertNotIn("copy_overrides",game.state.cards[source.object_id].annotations)
        self.replay(game,load=True)

    def test_copy_target_revalidation_uses_its_current_public_object(self):
        game=self.session(707_203)
        source=self.add(game.engine,self.copier)
        artifact=self.add(game.engine,self.artifact,seat="C")
        removal=self.add(game.engine,self.destroy,seat="B",zone="hand")
        self.assert_closed(game,source)
        self.assert_closed(game,removal)
        game.state.players["B"].mana_pool.update({"W":1,"C":1})
        scenario.prepare_checkpoint(self, game, mana={"C":2})
        self.activate(game,source,artifact)
        self.cast(game,"B",removal,[artifact.ref])
        self.resolve_top(game)
        game=self.replay(game,load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard",game.state.cards[artifact.object_id].zone)
        self.assertEqual(self.copier,game.engine.display_name(source.object_id))
        self.replay(game,load=True)

    def test_temporary_copy_authority_withdrawal_is_local_to_its_exact_shape(self):
        row=self.db.lookup(self.copier)
        def compile(record, registry):
            return compile_oracle_card(record,capability_registry=registry,capability_profile="commander_review")
        actual=compile(row,self.registry)
        self.assertEqual("exact",actual.status,actual.material_residuals)
        self.assertIn(TEMPORARY_SELF_COPY_CAPABILITY,actual.faces[0].nodes[0].capability_dependencies)
        raw=read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        cap=next(r for r in raw["capabilities"] if r["id"]==TEMPORARY_SELF_COPY_CAPABILITY)
        cap.update(status="blocked",blockers=["Temporary copy owner withdrawn."])
        withdrawn=CapabilityRegistry(raw)
        declarations=read_evidence_document(ROOT/"platform/capability-evidence-declarations.json")
        index=build_index(registry_value=raw,declaration_source=declarations,
                          discovered_test_ids=set(discover_tests(ROOT).values()))
        withdrawn.mark_evidence_verified(validate_capability_evidence_index(index,registry=withdrawn))
        self.assertNotEqual("exact",compile(row,withdrawn).status)
        self.assertEqual("exact",compile(self.db.lookup(self.artifact),withdrawn).status)
        unsupported=replace(row,oracle_text=row.oracle_text.replace("until end of turn","for as long as you control it"))
        self.assertNotEqual("exact",compile(unsupported,self.registry).status)
        with patch("quorune.compiler.temporary_self_copy_templates.temporary_self_copy_template",return_value=None):
            self.assertNotEqual("exact",compile(row,self.registry).status)


class VesuvanDrifterCopyTests(RevealedTopCopyFixture, unittest.TestCase):
    oracle_id = "727ef984-1643-4a09-8283-a665508e85dd"
    text = ("Flying\nYou may look at the top card of your library any time.\n"
            "At the beginning of each combat, you may reveal the top card of your library. "
            "If you reveal a creature card this way, this creature becomes a copy of that card until end of turn, "
            "except it has flying.")

    def compile(self, card):
        return compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")

    def test_driftercopy_pinned_face_six_rulings_and_three_bindings(self):
        from test_controller_creature_keyword_absence import register_card
        from quorune.rules.temporary_copy_subject import revealed_top_copy_effect

        card = self.db.by_oracle_id(self.oracle_id)
        self.assertEqual((self.source_name, "{2}{U}", "2", "4", "Creature \u2014 Shapeshifter", self.text),
                         (card.name, card.mana_cost, card.power, card.toughness, card.type_line, card.oracle_text))
        rulings = self.db.rulings(card)
        self.assertEqual(6, len(rulings))
        for number, phrase in enumerate(("X is 0", "don't have priority", "Auras and Equipment",
                                         "doesn't have its own abilities", "except it has flying",
                                         "until you're done paying"), 36218):
            with self.subTest(pinned_ruling=number):
                row, = [r for r in rulings if phrase in r.comment]
                self.assertEqual(("2023-05-12", "wotc"), (row.published_at, row.source))
        ir = self.compile(card)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        face, = ir.faces
        first, second, third = face.nodes
        self.assertEqual(["printed-keyword-list-v1", "look-at-own-library-top-v1",
                          "fixed-typed-effect-step-trigger-v1"], [n.template_id for n in face.nodes])
        self.assertEqual(self.text.splitlines(), [card.oracle_text[n.span.start:n.span.end] for n in face.nodes])
        self.assertEqual((revealed_top_copy_effect(),), third.effects)
        self.assertEqual(("step.begin", None, None), (third.event, third.target_schema, third.cost))
        report, registry = register_card(self.db, self.registry, self.source_name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertCountEqual(["continuous", "action.permission", "step.begin"],
                              [p.event for p in registry.programs_for_oracle(card.oracle_id)])

    def test_driftercopy_exact_sentence_and_negative_neighbors(self):
        card = self.db.by_oracle_id(self.oracle_id)
        for old, new in (("each combat", "your upkeep"), ("you may reveal", "each player may reveal"),
                         ("your library", "their library"), ("you may reveal", "you may look at"),
                         ("a creature card", "an artifact card"), ("has flying", "has reach"),
                         ("until end of turn", "until end of combat"), ("has flying.", "has flying. Unknown."),
                         ("you may reveal", "you may reveal you may reveal")):
            with self.subTest(old=old, new=new):
                prefix, body = self.text.rsplit("\n", 1)
                changed = replace(card, oracle_text=prefix + "\n" + body.replace(old, new))
                self.assertNotEqual("exact", self.compile(changed).status)
        with patch("quorune.compiler.temporary_self_copy_templates.revealed_top_copy_result", return_value=None):
            self.assertNotEqual("exact", self.compile(card).status)

    def test_driftercopy_printed_flying_and_base_characteristics(self):
        game, source, _ = self.scene()
        self.combat(game)
        self.decision(game)
        self.choose(game, "decline")
        self.assertEqual((2, 4), tuple(game.engine._numeric_stat(source.object_id, k) for k in ("power", "toughness")))
        self.assertIn("flying", game.engine._combat_keywords(source))
        self.assertEqual(self.source_name, self.data(game, source)["name"])

    def test_driftercopy_copied_flying_actual_block_legality(self):
        from test_source_attack_alone import SourceAttackAloneNativeTests

        for model, reveal in (("Grizzly Bears", "decline"), ("Grizzly Bears", "reveal"), ("Wind Drake", "reveal")):
            with self.subTest(model=model, choice=reveal):
                game, source, _ = self.scene(model)
                ground = self.add(game.engine, "Grizzly Bears", seat="B")
                reach = self.add(game.engine, "Giant Spider", seat="B")
                self.combat(game)
                self.decision(game)
                self.choose(game, reveal)
                self.assertEqual(1, sum(k.lower() == "flying" for k in self.data(game, source)["keywords"]))
                self.attack(game, [(source, "B")])
                SourceAttackAloneNativeTests._flying_block(self, game, source, ground, reach)

    def _reject(self, game, principal, response):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash
        assert_rejected_action_preserves_state_hash(self, game, principal, response)

    def test_driftercopy_creature_front_transform_and_modal_noncreature_front(self):
        for model, expected in (("Jace, Vryn's Prodigy // Jace, Telepath Unbound", "Jace, Vryn's Prodigy"),
                                ("Kazandu Mammoth // Kazandu Valley", "Kazandu Mammoth"),
                                ("Westvale Abbey // Ormendahl, Profane Prince", self.source_name)):
            with self.subTest(model=model):
                game, source, top = self.scene(model)
                top.active_face = self.db.by_oracle_id(top.oracle_id).faces[1]["name"]
                self.combat(game)
                self.copy(game)
                self.assertEqual(expected, self.data(game, source)["name"])
                self.assertIsNone(source.active_face)
                self.assertEqual(model.split(" // ")[0],
                                 next(e.details["card"] for e in game.state.events if e.code == "library.top.reveal"))

    def test_driftercopy_split_adventure_artifact_and_land_creatures(self):
        for model, expected in (("Fire // Ice", self.source_name), ("Merfolk Secretkeeper // Venture Deeper", "Merfolk Secretkeeper"),
                                ("Ornithopter", "Ornithopter"), ("Dryad Arbor", "Dryad Arbor")):
            with self.subTest(model=model):
                game, source, _ = self.scene(model)
                self.combat(game)
                self.copy(game)
                self.assertEqual(expected, self.data(game, source)["name"])
                self.assertIn("flying", game.engine._combat_keywords(source))
                self.assertEqual(int(expected != self.source_name),
                                 sum(e.code == "permanent.copy" for e in game.state.events))

    def test_driftercopy_printed_mana_cost_x_zero_and_color(self):
        game, source, _ = self.scene("Grenzo, Dungeon Warden")
        self.combat(game)
        self.copy(game)
        data = self.data(game, source)
        self.assertEqual(("{X}{B}{R}", 2, {"B", "R"}), (data["mana_cost"], data["mana_value"], set(data["colors"])))
        self.assertEqual(2, game.engine._numeric_stat(source.object_id, "power"))
        self.assertFalse(source.counters)
        from quorune.rules.legend_rule import current_legend_conflicts

        game, source, _ = self.scene("Grenzo, Dungeon Warden")
        original = self.add(game.engine, "Grenzo, Dungeon Warden")
        self.combat(game)
        self.assertFalse(current_legend_conflicts(game.engine))
        self.copy(game)
        conflict, = current_legend_conflicts(game.engine)
        self.assertEqual({source.object_id, original.object_id}, set(conflict.object_ids))

    def test_driftercopy_single_face_retained_values_after_model_moves(self):
        game, source, model = self.scene("Llanowar Elves")
        model.counters["+1/+1"] = 4
        model.temporary_keywords.append("Haste")
        self.combat(game)
        self.copy(game)
        before = game.engine._copyable_characteristics(source)
        game.engine.move_card(model.object_id, "hand", reason="Move revealed model")
        self.assertEqual(before, game.engine._copyable_characteristics(source))
        printed = self.db.by_oracle_id(model.oracle_id)
        for key in ("name", "type_line", "mana_cost", "power", "toughness", "oracle_text"):
            self.assertEqual(str(getattr(printed, key)), str(before[key]), key)
        self.assertNotIn("haste", game.engine._combat_keywords(source))
        self.assertEqual(1, game.engine._numeric_stat(source.object_id, "power"))

    def test_driftercopy_flying_exception_recopy_and_copiable_abilities(self):
        game, source, _ = self.scene("Llanowar Elves")
        recipient = self.add(game.engine, "Grizzly Bears")
        copy_spell = self.add(game.engine, "Cytoshape", zone="hand")
        for name in ("Forest", "Island", "Mountain"):
            self.add(game.engine, name)
        self.combat(game)
        self.copy(game)
        self.cast(game, "A", copy_spell, [recipient.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "card": source.ref})
        for card in (source, recipient):
            self.assertEqual("Llanowar Elves", self.data(game, card)["name"])
            self.assertIn("flying", game.engine._combat_keywords(card))
            self.assertTrue(any(a.mana_ability for a in game.engine._activated_abilities(card)))
        self.replay(game, load=True)

    def test_driftercopy_no_etb_cast_token_or_zone_change(self):
        game, source, model = self.scene()
        self.combat(game)
        self.decision(game)
        before = {k: (v.logical_object_id, v.zone, v.zone_timestamp) for k, v in game.state.cards.items()}
        start = len(game.state.events)
        self.choose(game)
        self.assertEqual(before, {k: (v.logical_object_id, v.zone, v.zone_timestamp) for k, v in game.state.cards.items()})
        self.assertFalse({"permanent.enter", "spell.cast", "token.create", "zone.change"}.intersection(
            e.code for e in game.state.events[start:]))
        self.assertEqual(model.printed_name, self.data(game, source)["name"])

    def test_driftercopy_equipment_aura_counters_and_noncopy_effects(self):
        from quorune.attachments import attach_objects

        game, source, _ = self.scene("Giant Spider")
        source.marked_damage = 1
        source.tapped = True
        source.counters["+1/+1"] = 2
        gear = []
        for name in ("Short Sword", "Holy Strength"):
            aura = self.add(game.engine, name)
            attach_objects(game.state.cards, aura, source, source_timestamp=aura.zone_timestamp,
                           players=game.state.players)
            gear.append(aura)
        self.combat(game)
        self.copy(game)
        self.assertEqual((6, 9), tuple(game.engine._numeric_stat(source.object_id, k) for k in ("power", "toughness")))
        self.assertEqual(("A", "A", 1, True, 2),
                         (source.owner, source.controller, source.marked_damage, source.tapped, source.counters["+1/+1"]))
        self.assertTrue(all(item.attached_to == source.object_id for item in gear))
        self.assertIn("reach", game.engine._combat_keywords(source))

    def test_driftercopy_copy_timestamp_later_copy_and_ability_order(self):
        from quorune.entry_results import record_temporary_copy
        from quorune.rules.temporary_self_copy import revealed_creature_copy_values

        game, source, _ = self.scene("Giant Spider")
        second = self.top(game, "Grizzly Bears", "second-model")
        self.combat(game)
        self.copy(game)
        self.assertEqual("Grizzly Bears", self.data(game, source)["name"])
        game.engine.move_card(second.object_id, "hand", reason="New top")
        model = game.state.cards[game.state.players["A"].zones["library"][-1]]
        values = revealed_creature_copy_values(game.engine, model)
        record_temporary_copy(source, values, timestamp=game.engine._next_zone_timestamp())
        self.assertEqual("Giant Spider", self.data(game, source)["name"])
        self.assertIn("reach", game.engine._combat_keywords(source))
        blank = self.add(game.engine, "Kasmina's Transmutation")
        from quorune.attachments import attach_objects
        attach_objects(game.state.cards, blank, source, source_timestamp=blank.zone_timestamp, players=game.state.players)
        self.assertNotIn("flying", game.engine._combat_keywords(source))
        self.assertNotIn("reach", game.engine._combat_keywords(source))

    def _next_combat(self, game):
        game.engine.turn_steps.schedule_extra_combat("A", source="prior grant")
        turn = game.state.turn_sequence
        self.until(game, lambda g: g.state.step == "declare_attackers")
        self.until(game, lambda g: g.state.step == "beginning_combat")
        self.assertEqual(turn, game.state.turn_sequence)

    def test_driftercopy_suppressed_look_and_extra_combat_until_cleanup(self):
        from quorune.semantic_runtime.action_permissions import library_top_visibility

        game, source, model = self.scene()
        self.combat(game)
        self.copy(game)
        game.engine.move_card(model.object_id, "graveyard", reason="Expose a new unremembered top")
        self.assertIsNone(library_top_visibility(game.engine, "A", "A"))
        self._next_combat(game)
        self.assertFalse(game.state.stack)
        self.assertEqual([], self.known(game))
        self.until(game, lambda g: g.state.step == "end_step")
        self.assertEqual("Grizzly Bears", self.data(game, source)["name"])
        turn = game.state.turn_sequence
        self.until(game, lambda g: g.state.turn_sequence != turn)
        self.assertEqual(self.source_name, self.data(game, source)["name"])
        self.assertIsNotNone(library_top_visibility(game.engine, "A", "A"))

    def test_driftercopy_same_model_own_abilities_and_new_trigger(self):
        from quorune.semantic_runtime.action_permissions import library_top_visibility

        game, source, top = self.scene(self.source_name)
        self.combat(game)
        self.copy(game)
        self.assertIn("copy_overrides", source.annotations)
        self.assertIsNotNone(library_top_visibility(game.engine, "A", "A"))
        game.engine.move_card(top.object_id, "hand", reason="Change model")
        self._next_combat(game)
        self.assertEqual(1, self.trigger_count(game, source))
        self.decision(game)
        self.choose(game, "decline")

    def test_driftercopy_cleanup_restores_underlying_values_no_blink_carry(self):
        game, source, _ = self.scene()
        original = source.logical_object_id
        self.combat(game)
        self.copy(game)
        game.engine.move_card(source.object_id, "exile", reason="Blink")
        game.engine.move_card(source.object_id, "battlefield", reason="Return")
        self.assertNotEqual(original, source.logical_object_id)
        self.assertEqual(self.source_name, self.data(game, source)["name"])
        self.assertNotIn("copy_overrides", source.annotations)
        self._next_combat(game)
        self.assertEqual(1, self.trigger_count(game, source))

    def test_driftercopy_withdraw_each_dependency_and_registry_none(self):
        from quorune.rules.temporary_copy_subject import REVEALED_TOP_COPY_CAPABILITY

        card = self.db.by_oracle_id(self.oracle_id)
        node = self.compile(card).faces[0].nodes[2]
        self.assertIn(REVEALED_TOP_COPY_CAPABILITY, node.capability_closure)
        for cap in node.capability_closure:
            with self.subTest(withheld=cap):
                self.assert_shared_capability_required(self.oracle_id, cap)
        missing = compile_oracle_card(card, capability_registry=None, capability_profile="commander_review")
        self.assertNotEqual("exact", missing.status)
        self.assertTrue(any("capability:" + REVEALED_TOP_COPY_CAPABILITY in r.blockers
                            for r in missing.material_residuals), missing.material_residuals)

    def test_driftercopy_reject_forged_program_shapes_and_runtime_bypass(self):
        from test_controller_creature_keyword_absence import register_card
        from quorune.rules.temporary_copy_subject import (
            prepare_revealed_top_copy_commit, temporary_copy_subject_runtime_dependencies,
        )

        _, registry = register_card(self.db, self.registry, self.source_name)
        program, = [p for p in registry.programs_for_oracle(self.oracle_id) if p.event == "step.begin"]
        effect, = program.effects
        changes = [{"active_zone": "graveyard"}, {"event_condition": None}, {"effects": [effect, effect]},
                   {"target_schema": {}}, {"cost_schema": {}}, {"coverage": []}]
        changes.extend({"effects": [{**effect, key: value}]} for key, value in (
            ("schema_version", True), ("player", "$opponent"), ("receiver", "$target.0"),
            ("model", "hand"), ("duration", "permanent"), ("add_keyword", "Reach"), ("values", {}),
        ))
        for change in changes:
            with self.subTest(change=change), self.assertRaises(ValueError):
                temporary_copy_subject_runtime_dependencies(replace(program, **change))
        game, _, _ = self.scene()
        self.combat(game)
        before = authoritative_state_hash(game.state)
        with self.assertRaises(ValueError):
            prepare_revealed_top_copy_commit(game.engine, {"op": "copy_until_end_of_turn", "values": {}}, "A")
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_driftercopy_preserve_w46_w54_and_temporary_copy_neighbors(self):
        from quorune.rules.temporary_copy_subject import REVEALED_TOP_COPY_CAPABILITY

        for name, template in (("Soothsaying", "announced-controller-top-order-v1"),
                               ("Ancient Cornucopia", "fixed-optional-cast-spell-color-life-v1"),
                               ("Cytoshape", None), ("Renegade Doppelganger", None)):
            with self.subTest(name=name):
                ir = self.compile(self.db.lookup(name))
                self.assertEqual("exact", ir.status, ir.material_residuals)
                if template:
                    self.assertIn(template, [n.template_id for n in ir.faces[0].nodes])
                self.assertFalse(any(REVEALED_TOP_COPY_CAPABILITY in n.capability_dependencies for n in ir.faces[0].nodes))
