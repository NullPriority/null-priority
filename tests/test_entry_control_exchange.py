"""Native delegated targeting with the original control exchange entrant."""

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
from quorune.entry_control_exchange_model import ENTRY_EXCHANGE_CAPABILITY, ENTRY_EXCHANGE_TARGET_FIELD
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.selection.copy_targets import copy_target_public_schema
from quorune.target_source import stack_copy_targeting_source
from scripts.build_test_database import build_fixture_database


class EntryControlExchangeTests(InheritedNativeFixture, unittest.TestCase):
    source = "Parliament of Copper"
    profile = "commander_review"

    @classmethod
    def use_database(cls, path, land):
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Entry exchange", [
            DeckEntry(commander, 1, "commander"), DeckEntry(land, 30),
        ], [commander])

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "entry-control-exchange.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "activation-result-views-cards.json",
            fixtures / "announced-x-source-sacrifice-cards.json",
            fixtures / "untargeted-untap-cards.json",
            fixtures / "entry-control-exchange-cards.json",
        ], path)
        cls.use_database(path, "Generic Bound Plains")

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def pending_targets(self, session, *, chooser, controller, expected):
        self.until(session, lambda state: state.state.pending_decision is not None
                   and state.state.pending_decision.kind == "semantic.target")
        decision = session.state.pending_decision
        self.assertEqual([chooser], list(decision.actors))
        item = session.state.stack[-1]
        self.assertEqual(controller, item.controller)
        schema = session.packet(f"pilot:{chooser}", full=True)["decision"]["ctx"]["target_schema"]
        self.assertEqual(set(expected), set(schema["legal_refs"]))
        self.assertEqual(1, schema["count"])
        return item

    def choose(self, session, seat, targets):
        return session.act(f"pilot:{seat}", {"action_id": "choose", "targets": list(targets)})

    def test_entrant_controller_chooses_a_land_using_the_trigger_controllers_protection(self):
        session = self.session(701120601)
        source = self.add(session.engine, self.source)
        entrant = self.add(session.engine, "Treasure Vault", seat="B", zone="hand")
        own_land = self.add(session.engine, "Forest", seat="B", ref="same-controller-land")
        legal_hexproof = self.add(session.engine, "Lotus Field", seat="A")
        other_land = self.add(session.engine, "Forest", seat="C", ref="other-controller-land")
        for card in (source, entrant, legal_hexproof, other_land):
            self.assert_closed(session, card)
        self.prepare(session, active="B", actor="B")
        self.checkpoint(session)
        result = session.act("pilot:B", {"action_id": f"play-land:{entrant.ref}"})
        self.assertTrue(result.ok, result.summary)
        self.pending_targets(session, chooser="B", controller="A", expected=[legal_hexproof.ref, other_land.ref])
        before = authoritative_state_hash(session.state)
        self.assertFalse(self.choose(session, "A", [legal_hexproof.ref]).ok)
        self.assertFalse(self.choose(session, "B", []).ok)
        self.assertFalse(self.choose(session, "B", [own_land.ref]).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        result = self.choose(session, "B", [legal_hexproof.ref])
        self.assertTrue(result.ok, result.summary)
        copy_probe = self.replay(session, load=True)
        engine = copy_probe.engine
        item = copy_probe.state.stack[-1]
        current_schema = engine._stack_target_schema(item, engine.semantics.get(item.semantic_key))
        copied = copy_target_public_schema(
            engine, "C", current_schema, item.modes, item.targets, item.context["target_groups"],
            engine._stack_source_ref(item), acting_source=stack_copy_targeting_source(engine, item, controller="C"),
            original_snapshots=item.context["target_snapshots"],
        )
        self.assertEqual([other_land.ref], copied["groups"][0]["legal_refs"])
        self.assertIsNone(self.resolve(session))
        self.assertEqual("A", session.state.cards[entrant.object_id].controller)
        self.assertEqual("B", session.state.cards[legal_hexproof.object_id].controller)
        self.assertEqual("C", session.state.cards[other_land.object_id].controller)
        self.replay(session, load=True)

    def test_original_entrant_departure_preserves_the_ability_and_prevents_a_partial_exchange(self):
        session = self.session(701120602)
        source = self.add(session.engine, self.source)
        entrant = self.add(session.engine, "Ornithopter", seat="B", zone="hand")
        candidate = self.add(session.engine, "Grizzly Bears", seat="C")
        bounce = self.add(session.engine, "Unsummon", zone="hand")
        self.add(session.engine, "Island")
        self.assert_closed(session, source)
        self.prepare(session, active="B", actor="B")
        self.checkpoint(session)
        self.cast(session, "B", entrant)
        self.resolve_top(session)
        item = self.pending_targets(session, chooser="B", controller="A", expected=[candidate.ref])
        result = self.choose(session, "B", [candidate.ref])
        self.assertTrue(result.ok, result.summary)
        self.cast(session, "A", bounce, [entrant.ref])
        self.resolve_top(session)
        self.assertEqual("hand", session.state.cards[entrant.object_id].zone)
        self.assertEqual(item.ref, session.state.stack[-1].ref)
        session = self.replay(session, load=True)
        target = session.state.stack[-1]
        schema = session.engine._stack_target_schema(target, session.engine.semantics.get(target.semantic_key))
        self.assertEqual({"controller": "B", "types": ["artifact", "creature"]},
                         schema[ENTRY_EXCHANGE_TARGET_FIELD])
        self.assertIsNone(self.resolve(session))
        self.assertEqual("C", session.state.cards[candidate.object_id].controller)
        self.assertEqual("B", session.state.cards[entrant.object_id].controller)
        self.replay(session, load=True)

    def test_source_enchantment_can_be_the_original_entrant(self):
        session = self.session(701120603)
        source = self.add(session.engine, self.source, zone="hand")
        other = self.add(session.engine, "Fervor", seat="B")
        self.assert_closed(session, source)
        self.prepare(session, mana={"C": 3, "R": 2})
        self.checkpoint(session)
        self.cast(session, "A", source)
        self.resolve_top(session)
        self.pending_targets(session, chooser="A", controller="A", expected=[other.ref])
        result = self.choose(session, "A", [other.ref])
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(("B", "A"), (session.state.cards[source.object_id].controller,
                                     session.state.cards[other.object_id].controller))
        self.replay(session)

    def test_exchange_scope_and_withdrawal_are_closed(self):
        card = self.db.lookup(self.source, fuzzy=False)
        result = compile_oracle_card(card, capability_registry=self.registry, capability_profile=self.profile)
        self.assertEqual("exact", result.status, result.material_residuals)
        self.assertIn(ENTRY_EXCHANGE_CAPABILITY, result.faces[0].nodes[0].capability_dependencies)
        for body in (
            card.oracle_text.replace("its controller chooses", "you may choose"),
            card.oracle_text.replace("shares a card type", "shares a color"),
            card.oracle_text.replace("or enchantment enters", "or land enters"),
        ):
            self.assertNotEqual("exact", compile_oracle_card(replace(card, oracle_text=body),
                                                            capability_registry=self.registry,
                                                            capability_profile=self.profile).status)
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_text(encoding="utf-8"))
        next(row for row in raw["capabilities"] if row["id"] == ENTRY_EXCHANGE_CAPABILITY).update(
            status="blocked", blockers=["entry exchange authority withdrawn"])
        registry = CapabilityRegistry(raw)
        registry.mark_evidence_verified(self.registry.evidence_fingerprint)
        self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=registry,
                                                       capability_profile=self.profile).status)

    def test_delegated_chooser_omission_is_killed(self):
        with (patch("quorune.rules.entry_control_exchange.entry_exchange_target_chooser", return_value="A"),
              self.assertRaisesRegex(AssertionError, r"'B'.*'A'")):
            self.test_entrant_controller_chooses_a_land_using_the_trigger_controllers_protection()



class EntryCreatureExchangeFallbackTests(InheritedNativeFixture, unittest.TestCase):
    source_name = "Harbor Accord Marshal"
    body = (
        "Exchange control of this creature and up to one target creature an opponent controls. "
        "If the exchange fails, sacrifice this creature. "
        "Resolve this ability even if its target is illegal."
    )

    @classmethod
    def setUpClass(cls):
        def fixture_card(identifier, name, type_line, *, text="", stats=None, mana="{1}", basic=False):
            return {
                "oracle_id": f"c7192100-21e3-4653-a7f7-{identifier:012d}",
                "name": name, "type_line": type_line, "oracle_text": text,
                "mana_cost": mana, "cmc": int(bool(mana)), "colors": [], "color_identity": ["W"] if basic else [],
                "power": stats[0] if stats else None, "toughness": stats[1] if stats else None,
                "produced_mana": ["W"] if basic else [], "keywords": [], "layout": "normal",
                "released_at": "2026-01-01", "legalities": {"commander": "legal"},
            }

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        cards = [
            fixture_card(1, "Canal Foreman", "Legendary Creature — Scout", stats=("1", "9")),
            fixture_card(2, "Shale Terrace", "Basic Land — Plains", mana="", text="({T}: Add {W}.)", basic=True),
            fixture_card(3, cls.source_name, "Artifact Creature — Artificer", stats=("2", "6"),
                         text=f"When {cls.source_name} enters, {cls.body}"),
            fixture_card(4, "Floodwall Tender", "Creature — Scout", stats=("1", "8")),
            fixture_card(5, "Dockside Recall", "Instant", text="Return target creature you control to its owner's hand."),
            fixture_card(6, "Mirror Slip", "Instant",
                         text="Exile target creature you control, then return it to the battlefield under its owner's control."),
            fixture_card(7, "Emergency Lift", "Instant", text="Return target creature to its owner's hand."),
        ]
        fixture = folder / "original-canal-objects.json"
        fixture.write_text(json.dumps({"schema_version": 1, "source": "Original canal test objects",
                                      "fixture_kind": "public_exact-list_card_data", "cards": cards, "rulings": []},
                                     ensure_ascii=False), encoding="utf-8")
        output = folder / "canal.sqlite3"
        build_fixture_database([fixture], output)
        cls.db = CardDatabase(output)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Original canal deck", [DeckEntry("Canal Foreman", 1, "commander"),
                                  DeckEntry("Shale Terrace", 30)], ["Canal Foreman"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def stage(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, self.source_name, zone="hand", ref="new-exchange-source")
        target = self.add(game.engine, "Floodwall Tender", seat="B", ref="original-opponent-target")
        other = self.add(game.engine, "Floodwall Tender", seat="C", ref="other-opponent-target")
        self.add(game.engine, "Floodwall Tender", ref="invalid-friendly-target")
        bounce = self.add(game.engine, "Dockside Recall", seat="B", zone="hand", ref="opponent-recall")
        blink = self.add(game.engine, "Mirror Slip", zone="hand", ref="source-blink")
        ordinary = self.add(game.engine, "Emergency Lift", zone="hand", ref="ordinary-required-target")
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 6})
        game.state.players["B"].mana_pool["C"] = 3
        self.checkpoint(game)
        return game, source, target, other, bounce, blink, ordinary

    def enter(self, game, source):
        self.cast_for(game, "A", source)
        pending = self.resolve(game)
        self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))

    def choose_target(self, game, targets):
        values = [obj.ref for obj in targets]
        choice = {"action_id": "choose", "targets": values}
        state = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:D", choice).ok)
        self.assertEqual(state, authoritative_state_hash(game.state))
        result = game.act("pilot:A", choice)
        self.assertTrue(result.ok, result.summary)

    def test_exchange_fallback_exact_program_withdrawal_and_compiler_exclusions(self):
        from dataclasses import replace
        from quorune.compiler.entry_creature_exchange_fallback import entry_creature_exchange_fallback_template
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.entry_creature_exchange_fallback import CAPABILITY, exchange_target_schema, instruction
        from quorune.card_programs.binding import bind_semantic_program_runtime

        for body in (
            self.body.replace("up to one", "one"),
            self.body.replace("sacrifice this creature", "sacrifice another creature"),
            self.body.removesuffix(" Resolve this ability even if its target is illegal."),
        ):
            self.assertIsNone(entry_creature_exchange_fallback_template(body, card_name=self.source_name))
        ir = compile_oracle_card(self.db.lookup(self.source_name), capability_registry=self.registry,
                                 capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual((instruction(),), node.effects)
        self.assertEqual(exchange_target_schema(), node.target_schema)
        self.assertIn(CAPABILITY, node.capability_dependencies)
        game, source, *_ = self.stage(2215101)
        program, = game.engine.semantics.programs_for_oracle(source.oracle_id)
        self.assertTrue(bind_semantic_program_runtime(program, capability_registry=self.registry,
                                                      profile="commander_review")["strict"])
        remaining = tuple(value for value in program.capability_dependencies if value != CAPABILITY)
        changed = replace(program, capability_dependencies=remaining,
                          capability_closure=self.registry.closure(remaining, profile="commander_review").to_dict())
        self.assertFalse(bind_semantic_program_runtime(changed, capability_registry=self.registry,
                                                       profile="commander_review")["strict"])

    def test_legal_exchange_swaps_current_endpoints_and_replays_without_sacrifice(self):
        game, source, target, other, *_ = self.stage(2215102)
        self.enter(game, source)
        offered = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
        self.assertEqual({target.ref, other.ref}, set(offered["legal_refs"]))
        self.choose_target(game, [target])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("battlefield", "B", "A", "C"),
                         (game.state.cards[source.object_id].zone, game.state.cards[source.object_id].controller,
                          game.state.cards[target.object_id].controller, game.state.cards[other.object_id].controller))
        self.replay(game, load=True)

    def test_zero_and_now_illegal_targets_sacrifice_only_original_source(self):
        for invalidate in (False, True):
            with self.subTest(invalidate=invalidate):
                game, source, target, other, bounce, *_ = self.stage(2215103 + invalidate)
                self.enter(game, source)
                self.choose_target(game, [target] if invalidate else [])
                if invalidate:
                    self.cast_for(game, "B", bounce, [target.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[target.object_id].zone)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                self.assertEqual("C", game.state.cards[other.object_id].controller)
                self.replay(game, load=True)

    def test_unrelated_required_target_does_not_gain_the_resolution_exception(self):
        game, _, target, _, bounce, _, ordinary = self.stage(2215105)
        self.cast_for(game, "A", ordinary, [target.ref])
        spell_ref = game.state.stack[-1].ref
        self.cast_for(game, "B", bounce, [target.ref])
        self.resolve_top(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[target.object_id].zone)
        self.assertTrue(any(event.details.get("stack") == spell_ref
                            and event.details.get("counter_kind") == "rules"
                            for event in game.state.events))
        self.replay(game, load=True)

    def test_reentered_source_is_not_the_old_exchange_endpoint(self):
        game, source, target, other, _, blink, _ = self.stage(2215106)
        self.assert_closed(game, blink)
        self.enter(game, source)
        self.choose_target(game, [target])
        captured = game.state.cards[source.object_id].logical_object_id
        self.cast_for(game, "A", blink, [source.ref])
        pending = self.resolve(game)
        self.assertEqual("semantic.target", pending.kind)
        self.assertNotEqual(captured, game.state.cards[source.object_id].logical_object_id)
        self.choose_target(game, [other])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("C", "B", "A"),
                         tuple(game.state.cards[obj.object_id].controller for obj in (source, target, other)))
        self.replay(game, load=True)

    def test_fallback_replacement_orders_and_replays_without_premature_sacrifice(self):
        from unittest.mock import patch
        from quorune.replacement import ReplacementClass, ReplacementEffect, SetField
        from quorune.semantic_runtime import zone_replacements

        game, source, *_ = self.stage(2215107)
        self.enter(game, source)
        self.choose_target(game, [])
        conditions = {"origin": {"eq": "battlefield"}, "destination": {"eq": "graveyard"},
                      "object_ref": {"eq": source.ref}}
        effects = tuple(
            ReplacementEffect(f"synthetic-fallback-{zone}", f"synthetic-fallback-{zone}", "zone.change",
                              ReplacementClass.OTHER, conditions, (SetField("destination", zone),))
            for zone in ("exile", "hand")
        )
        collect = zone_replacements.collect_zone_change_replacement_effects

        def add_replacements(host, **kwargs):
            return (*collect(host, **kwargs), *effects)

        with patch.object(zone_replacements, "collect_zone_change_replacement_effects", new=add_replacements):
            pending = self.resolve(game)
            self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
            self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
            before = authoritative_state_hash(game.state)
            command = {"action_id": "choose", "replacement": effects[0].effect_id}
            self.assertFalse(game.act("pilot:B", command).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            game = self.replay(game, load=True)
            self.assertEqual(before, authoritative_state_hash(game.state))
            result = game.act("pilot:A", command)
            self.assertTrue(result.ok, result.summary)
            self.assertIsNone(self.resolve(game))
            self.assertEqual("exile", game.state.cards[source.object_id].zone)
            self.replay(game, load=True)

    def test_omitting_only_the_trusted_all_invalid_exception_changes_the_result(self):
        game, source, target, _, bounce, *_ = self.stage(2215108)
        self.enter(game, source)
        self.choose_target(game, [target])
        self.cast_for(game, "B", bounce, [target.ref])
        self.resolve_top(game)
        with patch("quorune.rules.entry_creature_exchange_fallback.accepts_all_illegal_targets", return_value=False):
            self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
