"""A performed self-entry sacrifice queues an independently interactable search."""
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
from native_database_fixture import bound_native_database_setup, finish_bound_native_database
from test_controller_creature_keyword_absence import register_card
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.source_sacrifice_reflexive_search import CAPABILITY, FIELD, validate_child
from scripts.build_test_database import build_fixture_database


CARD = "Riveteers Overlook"
PROFILE = "commander_review"
PINNED_TRIPLES = {
    "Brokers Hideout": ("forest", "island", "plains"),
    "Cabaretti Courtyard": ("forest", "mountain", "plains"),
    "Maestros Theater": ("island", "mountain", "swamp"),
    "Obscura Storefront": ("island", "plains", "swamp"),
    CARD: ("forest", "mountain", "swamp"),
}


class SourceSacrificeReflexiveSearchTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = bound_native_database_setup(
        filename="source-sacrifice-reflexive-search.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "activation-paid-result-slot-cards.json",
            "activation-target-view-cards.json",
            "committed-apnap-sacrifice-token-count-cards.json",
            "source-sacrifice-reflexive-search-cards.json",
        ),
        deck_name="Source sacrifice search",
    )

    def enter(self, game, source, *, mana=None):
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game)
        game.state.players["B"].mana_pool.update(mana or {})
        self.checkpoint(game)
        command = {"action_id": f"play-land:{source.ref}"}
        outcome = scenario.accepted_action(self, game.act, "pilot:A", command)
        initial, = game.state.stack
        self.assertEqual(("triggered_ability", source.object_id, "A"),
                         (initial.kind, initial.source_object_id, initial.controller))
        return initial

    def assert_child(self, game, original, source):
        child, = game.state.stack
        self.assertNotEqual(original.ref, child.ref)
        self.assertEqual((source.object_id, "A", "trigger.reflexive", original.ref),
                         (child.source_object_id, child.controller, child.context["event"],
                          child.context["reflexive_parent"]))
        self.assertEqual("priority", game.state.pending_decision.kind)
        return child

    @staticmethod
    def later_events(game, sequence, code):
        return [event for event in game.state.events if event.event_id > sequence and event.code == code]

    def test_redirected_sacrifice_search_keeps_basic_choices_private_and_commits_in_order(self):
        game = self.session(60312081)
        source = self.add(game.engine, CARD, zone="hand")
        mountain = self.add(game.engine, "Mountain", zone="library")
        island = self.add(game.engine, "Island", zone="library")
        taiga = self.add(game.engine, "Taiga", zone="library")
        self.add(game.engine, "Rest in Peace", seat="D")
        self.add(game.engine, "Leyline of the Void", seat="D")
        life = game.state.players["A"].life
        original = self.enter(game, source)

        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertEqual([original.ref], [item.ref for item in game.state.stack])
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertGreaterEqual(len(options), 2)
        outcome = game.act("pilot:A", {"action_id": "choose", "replacement": options[0]["id"]})
        self.assertTrue(outcome.ok, outcome.summary)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.assert_child(game, original, source)
        self.assertEqual(life, game.state.players["A"].life)
        self.resolve(game)
        game = self.replay(game, load=True)
        packet = game.packet("pilot:A", full=True)["decision"]
        schema = packet["legal_actions"][0]["choice_schema"]
        self.assertTrue(schema["rules_may_fail_to_find"])
        self.assertEqual([mountain.ref], schema["legal_refs"])
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        self.assertNotIn(mountain.ref, json.dumps(game.packet("pilot:B", full=True)))
        before = authoritative_state_hash(game.state)
        for seat, card in (("B", mountain), ("A", island), ("A", taiga)):
            self.assertFalse(game.act(f"pilot:{seat}", {"action_id": "choose", "search_cards": [card.ref]}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        sequence = game.state.event_sequence
        outcome = game.act("pilot:A", {"action_id": "choose", "search_cards": [mountain.ref]})
        self.assertTrue(outcome.ok, outcome.summary)
        self.assertIsNone(self.resolve(game))
        arrived = game.state.cards[mountain.object_id]
        self.assertEqual(("battlefield", "A", True), (arrived.zone, arrived.controller, arrived.tapped))
        self.assertEqual(life + 1, game.state.players["A"].life)
        shuffle, = self.later_events(game, sequence, "library.shuffle")
        changed_life = next(event for event in game.state.events if event.event_id > sequence
                            and event.actor == "A" and event.code == "effect.life")
        self.assertLess(shuffle.event_id, changed_life.event_id)
        self.replay(game, load=True)

    def test_failed_to_find_still_shuffles_then_gains_one_life(self):
        game = self.session(60312082)
        source = self.add(game.engine, CARD, zone="hand")
        mountain = self.add(game.engine, "Mountain", zone="library")
        original = self.enter(game, source)
        self.resolve_top(game)
        self.assert_child(game, original, source)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.resolve(game)
        before_life = game.state.players["A"].life
        sequence = game.state.event_sequence
        outcome = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "search_cards": []})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("library", game.state.cards[mountain.object_id].zone)
        self.assertEqual(before_life + 1, game.state.players["A"].life)
        self.assertEqual(1, len(self.later_events(game, sequence, "library.shuffle")))
        self.replay(game, load=True)

    def test_removing_the_original_before_sacrifice_creates_no_reflexive_trigger(self):
        game = self.session(60312083)
        source = self.add(game.engine, CARD, zone="hand")
        answer = self.add(game.engine, "Boomerang", seat="B", zone="hand")
        self.assert_closed(game, answer)
        self.enter(game, source, mana={"U": 2})
        self.cast(game, "B", answer, [game.state.cards[source.object_id].ref])
        self.resolve_top(game)
        game = self.replay(game, load=True)
        sequence = game.state.event_sequence
        life = game.state.players["A"].life
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertFalse(game.state.stack)
        self.assertEqual(life, game.state.players["A"].life)
        self.assertEqual([], self.later_events(game, sequence, "library.shuffle"))
        self.replay(game, load=True)

    def test_countering_the_separate_reflexive_trigger_leaves_earlier_sacrifice_committed(self):
        game = self.session(60312084)
        source = self.add(game.engine, CARD, zone="hand")
        answer = self.add(game.engine, "Stifle", seat="B", zone="hand")
        self.assert_closed(game, answer)
        self.add(game.engine, "Mountain", zone="library")
        original = self.enter(game, source, mana={"U": 1})
        self.resolve_top(game)
        child = self.assert_child(game, original, source)
        game = self.replay(game, load=True)
        sequence = game.state.event_sequence
        life = game.state.players["A"].life
        self.cast(game, "B", answer, [child.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(life, game.state.players["A"].life)
        self.assertEqual([], self.later_events(game, sequence, "library.shuffle"))
        self.replay(game, load=True)

    def test_all_five_exact_sources_and_withdrawn_reflexive_authority(self):
        for name, expected in PINNED_TRIPLES.items():
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = self.compile_card(card)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertEqual(("permanent.enter.self", "battlefield"), (node.event, node.active_zone))
                self.assertEqual((0, len(card.oracle_text)), (node.span.start, node.span.end))
                self.assertIn(CAPABILITY, node.capability_dependencies)
                child, _owned = validate_child(node.effects[0][FIELD])
                self.assertEqual(expected, child.effects[0]["selector"]["subtypes_any"])
                report, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(report["strict_capability_ready"], report)
                self.assertEqual("capability_closed", report["trust_basis"])
                program, = semantics.programs_for_oracle(card.oracle_id)
                deps = tuple(cap for cap in program.capability_dependencies if cap != CAPABILITY)
                absent = replace(program, capability_dependencies=deps,
                                 capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
                binding = bind_semantic_program_runtime(absent, capability_registry=self.registry, profile=PROFILE)
                self.assertIn("capability:undeclared_runtime_dependency:" + CAPABILITY, binding["blockers"])
        card = self.db.lookup(CARD, fuzzy=False)
        for old, new in (
            ("Swamp, Mountain, or Forest", "Swamp, Mountain, or Swamp"),
            ("a basic", "a"), ("battlefield tapped", "battlefield"),
            ("gain 1 life", "gain 2 life"), ("When you do", "If you do"),
        ):
            self.assertNotEqual("exact", self.compile_card(replace(card, oracle_text=card.oracle_text.replace(old, new))).status)
        with patch("quorune.compiler.source_sacrifice_reflexive_search.fixed_library_search_effect_template", return_value=None):
            self.assertNotEqual("exact", self.compile_card(card).status)

    def compile_card(self, card):
        return compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)


_LAND_REFLEXIVE_TEXT = (
    "When this creature enters, mill four cards. When you do, "
    "return target land card from your graveyard to the battlefield tapped."
)
_LAND_REFLEXIVE_CAPABILITY = "trigger.reflexive.mill_then_land_return"


class MillLandReturnReflexiveCompilerTests(unittest.TestCase):
    def compile(self, text, registry=None):
        from test_fixed_activated_zone_change_costs import fixture_card

        return compile_oracle_card(fixture_card("Groundwork Wolf", text, type_line="Creature — Wolf"),
                                   capability_registry=registry or load_default_capability_registry(),
                                   capability_profile=PROFILE)

    def test_entry_mill_is_untargeted_and_its_separate_child_targets_one_own_land(self):
        from quorune.rules.mill_land_return_reflexive import land_return_child

        ir = self.compile(_LAND_REFLEXIVE_TEXT)
        self.assertFalse(ir.material_residuals, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIsNone(node.target_schema)
        self.assertEqual((4, land_return_child().to_dict()),
                         (node.effects[0]["count"], node.effects[0]["followup"]["reflexive_program"]))
        self.assertIn(_LAND_REFLEXIVE_CAPABILITY, node.capability_dependencies)

    def test_mill_child_rejects_changed_ownership_and_withdrawn_capability(self):
        from quorune.rules.capabilities import CapabilityRegistry

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        row = next(row for row in raw["capabilities"] if row["id"] == _LAND_REFLEXIVE_CAPABILITY)
        row.update(status="blocked", blockers=["The test has withheld the committed Mill authority"])
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified("0" * 64)
        self.assertTrue(self.compile(_LAND_REFLEXIVE_TEXT, withheld).material_residuals)
        for wrong in (_LAND_REFLEXIVE_TEXT.replace("your graveyard", "a graveyard"),
                      _LAND_REFLEXIVE_TEXT.replace("land card", "permanent card"),
                      _LAND_REFLEXIVE_TEXT + " Change an unrepresented zone."):
            with self.subTest(text=wrong):
                self.assertTrue(self.compile(wrong).material_residuals)
        with patch("quorune.compiler.mill_templates.entry_mill_land_reflexive_template", return_value=None):
            self.assertTrue(self.compile(_LAND_REFLEXIVE_TEXT).material_residuals)


class MillLandReturnReflexiveNativeTests(InheritedNativeFixture, unittest.TestCase):
    source_name = "Groundwork Wolf"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "reflexive-entry-mill.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": [{
            "oracle_id":"fixture:groundwork-wolf", "name":cls.source_name, "mana_cost":"{2}{G}",
            "cmc":3,"type_line":"Creature — Wolf","power":"2","toughness":"2",
            "oracle_text":_LAND_REFLEXIVE_TEXT,"layout":"normal","colors":["G"],
            "color_identity":["G"],"legalities":{"commander":"legal"},
        }], "rulings":[]}), encoding="utf-8")
        path = folder / "reflexive-entry-mill.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/activation-paid-result-slot-cards.json",
            fixture,
        ], path)
        finish_bound_native_database(cls, path, deck_name="Entry Mill witness")

    def test_committed_mill_enables_current_targets_and_empty_library_skips_reflexive(self):
        for count in (4, 1, 0):
            with self.subTest(library_count=count):
                game = self.session(701170 + count)
                source = self.add(game.engine, self.source_name, zone="hand")
                old_land = self.add(game.engine, "Forest", zone="graveyard", ref="earlier-own-land")
                foreign = self.add(game.engine, "Forest", seat="B", zone="graveyard", ref="foreign-land")
                top = self.add(game.engine, "Forest", zone="library", ref="new-top-land") if count else None
                library = game.state.players["A"].zones["library"]
                for object_id in tuple(library[:-count] if count else library):
                    game.engine.move_card(object_id, "exile", reason="Prepare the fixed library fixture")
                private = self.add(game.engine, "Boomerang", seat="D", zone="hand", ref="protected-hand-ref")
                self.assert_closed(game, source)
                game.state.config.semantic_policy = "trusted_only"
                scenario.prepare_checkpoint(self, game, mana={"C": 10, "B": 3, "G": 3})
                self.cast(game, "A", source)
                self.resolve_top(game)
                original, = game.state.stack
                self.assertEqual(("triggered_ability", source.object_id, []),
                                 (original.kind, original.source_object_id, original.targets))
                decision = self.resolve(game)
                self.assertFalse(game.state.players["A"].zones["library"])
                if count == 0:
                    self.assertIsNone(decision)
                    self.assertEqual("graveyard", game.state.cards[old_land.object_id].zone)
                    self.replay(game, load=True)
                    continue
                self.assertEqual("semantic.target", decision.kind)
                game = self.replay(game, load=True)
                before = authoritative_state_hash(game.state)
                result = game.act("pilot:A", {"action_id":"choose","targets":[foreign.ref]})
                self.assertFalse(result.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                land = top if count == 4 else old_land
                result = game.act("pilot:A", {"action_id":"choose","targets":[land.ref]})
                self.assertTrue(result.ok, result.summary)
                child, = game.state.stack
                self.assertEqual(original.ref, child.context["reflexive_parent"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield", game.state.cards[land.object_id].zone)
                self.assertTrue(game.state.cards[land.object_id].tapped)
                self.assertEqual("graveyard", game.state.cards[foreign.object_id].zone)
                self.assertNotIn(private.ref, json.dumps(game.packet("pilot:C", full=True)))
                self.replay(game, load=True)


_DEATH_RETURN_FIXTURE = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [
        {
            "oracle_id": "37042a3e-c377-4282-80f9-068e4955f8a1",
            "name": "Doombot Harbinger",
            "mana_cost": "{2}{B}",
            "type_line": "Artifact Creature — Robot Villain",
            "oracle_text": "Flying\nWhen this creature enters, you may mill four cards. (You may put the top four cards of your library into your graveyard.)\nWhen this creature dies, you may exile this card. When you do, return target creature card from your graveyard to your hand.",
            "power": "2",
            "toughness": "1",
            "loyalty": None,
            "defense": None,
            "layout": "normal",
            "released_at": "2026-06-26",
            "colors": ["B"],
            "color_identity": ["B"],
            "keywords": ["Flying", "Mill"],
            "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal",
                "brawl": "legal",
                "commander": "legal",
                "competitivebrawl": "legal",
                "duel": "legal",
                "future": "not_legal",
                "gladiator": "legal",
                "historic": "legal",
                "legacy": "legal",
                "modern": "not_legal",
                "oathbreaker": "legal",
                "oldschool": "not_legal",
                "pauper": "not_legal",
                "paupercommander": "not_legal",
                "penny": "not_legal",
                "pioneer": "not_legal",
                "predh": "not_legal",
                "premodern": "not_legal",
                "standard": "not_legal",
                "standardbrawl": "not_legal",
                "timeless": "legal",
                "tlr": "legal",
                "vintage": "legal"
            },
            "faces": [],
            "cmc": 3
        },
        {
            "oracle_id": "426fa8e8-b0f9-4b6c-b22b-04ec2073187a",
            "name": "Undead Butler",
            "mana_cost": "{1}{B}",
            "type_line": "Creature — Zombie",
            "oracle_text": "When this creature enters, mill three cards. (Put the top three cards of your library into your graveyard.)\nWhen this creature dies, you may exile it. When you do, return target creature card from your graveyard to your hand.",
            "power": "1",
            "toughness": "2",
            "loyalty": None,
            "defense": None,
            "layout": "normal",
            "released_at": "2022-01-28",
            "colors": ["B"],
            "color_identity": ["B"],
            "keywords": ["Mill"],
            "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal",
                "brawl": "legal",
                "commander": "legal",
                "competitivebrawl": "legal",
                "duel": "legal",
                "future": "not_legal",
                "gladiator": "legal",
                "historic": "legal",
                "legacy": "legal",
                "modern": "legal",
                "oathbreaker": "legal",
                "oldschool": "not_legal",
                "pauper": "not_legal",
                "paupercommander": "not_legal",
                "penny": "not_legal",
                "pioneer": "legal",
                "predh": "not_legal",
                "premodern": "not_legal",
                "standard": "not_legal",
                "standardbrawl": "not_legal",
                "timeless": "legal",
                "tlr": "legal",
                "vintage": "legal"
            },
            "faces": [],
            "cmc": 2
        }
    ],
    "rulings": []
}


class SelfDeathExileReturnTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "death-return.json"
        fixture.write_text(json.dumps(_DEATH_RETURN_FIXTURE), encoding="utf-8")
        path = folder / "death-return.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/attacking-card-entry-cards.json",
            fixture,
        ], path)
        finish_bound_native_database(cls, path, deck_name="Self-exile and return")

    def test_both_originals_bind_the_same_untargeted_death_and_targeted_consequence(self):
        from quorune.rules import self_death_exile_reflexive as owner
        from scripts.build_test_database import _card_payload

        for expected in _DEATH_RETURN_FIXTURE["cards"]:
            name = expected["name"]
            with self.subTest(source=name):
                card = self.db.lookup(name, fuzzy=False)
                self.assertEqual(expected, {**_card_payload(card), "faces": list(card.faces)})
                self.assertFalse(self.db.rulings(card))
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                for node in ir.faces[0].nodes:
                    self.assertEqual(node.text, card.oracle_text[node.span.start:node.span.end])
                self.assertEqual(owner.RETURN_TEMPLATE, ir.faces[0].nodes[-1].template_id)
                report, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(report["strict_capability_ready"], report["blockers"])
                self.assertEqual("capability_closed", report["trust_basis"])
                programs = semantics.programs_for_oracle(card.oracle_id)
                death, = [p for p in programs if p.event == owner.EVENT]
                entry, = [p for p in programs if p.event == "permanent.enter.self"]
                self.assertIsNone(entry.target_schema)
                self.assertIsNone(death.target_schema)
                self.assertEqual([owner.instruction(owner.RETURN_VERSION)], death.effects)
                self.assertEqual(set(owner.RETURN_DEPENDENCIES), set(death.capability_dependencies))
                for dependency in owner.RETURN_DEPENDENCIES:
                    kept = tuple(key for key in death.capability_dependencies if key != dependency)
                    closure = self.registry.closure(kept, profile=PROFILE)
                    self.assertTrue(closure.trusted, closure.blockers)
                    altered = replace(death, capability_dependencies=kept, capability_closure=closure.to_dict())
                    denied = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile=PROFILE)
                    self.assertFalse(denied["strict"])
                    self.assertIn("capability:undeclared_runtime_dependency:" + dependency, denied["blockers"])
                self.assert_shared_capability_required(card.oracle_id, owner.RETURN_CAPABILITY)

    def test_an_arbitrary_graveyard_payment_uses_its_own_reflexive_target(self):
        from quorune.rules import self_death_exile_reflexive as owner
        from quorune.rules.capabilities import CapabilityRegistry

        original = self.db.lookup("Doombot Harbinger", fuzzy=False)
        text = original.oracle_text.replace("exile this card", "exile a card from your graveyard")
        self.assertNotEqual(original.oracle_text, text)
        self.assertFalse(owner.matches_return_clause(text.splitlines()[-1], card_name=original.name))
        changed = replace(original, oracle_text=text)
        ir = compile_oracle_card(changed, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        death, = (n for n in ir.faces[0].nodes if n.event == "creature.dies.self")
        self.assertTrue(death.exact and death.lowerable)
        self.assertNotIn(owner.RETURN_CAPABILITY, death.capability_dependencies)
        price = "cost.exile.owned_graveyard_resolution"
        self.assertIn(price, death.capability_dependencies)
        self.assertIsNone(death.target_schema)
        offer, = death.effects
        self.assertEqual("offer_optional_mana_payment", offer["op"])
        payment = offer["payment"]
        self.assertEqual(("exile", 1), (payment["kind"], payment["amount"]))
        self.assertEqual(["graveyard"], payment["predicate"]["zones"])
        self.assertEqual("$controller", payment["predicate"]["owner"])
        self.assertIsNone(payment["predicate"]["exclude_ref"])
        child = offer["reflexive_program"]
        self.assertEqual(["creature"], child["target_schema"]["types_any"])
        self.assertEqual("you", child["target_schema"]["owner_relation"])
        self.assertEqual([{"op": "return_graveyard_card_to_owner_hand", "card": "$target.0"}], child["effects"])

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(c for c in raw["capabilities"] if c["id"] == price).update(
            status="blocked", blockers=["Withdraw the selected graveyard payment"],
        )
        blocked = CapabilityRegistry(raw)
        blocked.mark_evidence_verified(self.registry.evidence_fingerprint)
        denied = compile_oracle_card(changed, capability_registry=blocked, capability_profile=PROFILE)
        self.assertNotEqual("exact", denied.status)
        self.assertTrue(any(price in b for r in denied.material_residuals for b in r.blockers))
        intact = compile_oracle_card(original, capability_registry=blocked, capability_profile=PROFILE)
        self.assertEqual("exact", intact.status, intact.material_residuals)
        self.assertIn(owner.RETURN_CAPABILITY, intact.faces[0].nodes[-1].capability_dependencies)

    def test_only_the_dying_source_and_exact_creature_return_are_accepted(self):
        from quorune.rules import self_death_exile_reflexive as owner

        card = self.db.lookup("Doombot Harbinger", fuzzy=False)
        for old, new in (
            ("this creature dies", "another creature dies"),
            ("exile this card", "exile another card from your graveyard"),
            ("exile this card", "exile target card"),
            ("When you do", "If you do"),
            ("target creature card", "target artifact card"),
            ("your graveyard", "a graveyard"),
            ("to your hand.", "to your hand. Rewrite history."),
        ):
            with self.subTest(change=new):
                text = card.oracle_text.replace(old, new)
                self.assertFalse(owner.matches_return_clause(text.splitlines()[-1], card_name=card.name))
                ir = compile_oracle_card(replace(card, oracle_text=text), capability_registry=self.registry,
                                         capability_profile=PROFILE)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)
        other = (f"When {card.name} dies, you may exile it. When you do, "
                 "for each opponent, exile up to one target creature that player controls.")
        self.assertTrue(owner.matches_clause(other, card_name=card.name))
        changed = other.replace("exile it", "exile this card")
        self.assertFalse(owner.matches_clause(changed, card_name=card.name))
        self.assertFalse(owner.matches_return_clause(changed, card_name=card.name))

    def _offer(self, game, choice):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(["pilot:A"], game.pending_principals())
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual("offer_optional_effect", ctx["operation"])
        self.assertEqual({"apply", "decline"}, set(ctx["legal_actions"][0]["choice_schema"]["legal_values"]))
        self.assertNotIn("target_schema", ctx)
        command = {"action_id": "choose", "choice": choice}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)

    def _kill(self, game, source, removal):
        current = game.state.cards[source.object_id]
        original = current.logical_object_id
        self.cast_for(game, "A", removal, [current.ref])
        self.resolve_top(game)
        arrived = game.state.cards[source.object_id]
        self.assertEqual("graveyard", arrived.zone)
        self.assertNotEqual(original, arrived.logical_object_id)
        parent, = game.state.stack
        self.assertEqual(("triggered_ability", "creature.dies", "A", source.object_id),
                         (parent.kind, parent.context["event"], parent.controller, parent.source_object_id))
        self.assertEqual(original, parent.context["card_object_identity"])
        self.assertEqual(arrived.zone_change_counter, parent.context["card_zone_change_counter"])
        self.assertFalse(parent.targets)
        return parent.ref

    def _return_target(self, game, source, parent, target):
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        self.assertEqual(["pilot:A"], game.pending_principals())
        self.target(game, "A", [target.ref])
        child, = game.state.stack
        self.assertNotEqual(parent, child.ref)
        self.assertEqual(("trigger.reflexive", parent, "A", source.object_id, [target.ref]),
                         (child.context["event"], child.context["reflexive_parent"], child.controller,
                          child.source_object_id, list(child.targets)))
        self.assertEqual(game.state.cards[source.object_id].logical_object_id, child.context["source_logical_object_id"])
        self.assertEqual("priority", game.state.pending_decision.kind)

    def test_entry_mill_then_self_exile_with_a_separate_target_for_each_original(self):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        for name, count in (("Doombot Harbinger", 4), ("Doombot Harbinger", 0), ("Undead Butler", 3)):
            with self.subTest(source=name, milled=count):
                game = self.session(60312300 + count)
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, name, zone="hand", ref="dying-source")
                removal = self.add(game.engine, "Murder", zone="hand")
                hidden = self.add(game.engine, "Forest", zone="hand", ref="unrevealed-private-forest")
                foreign = self.add(game.engine, "Grizzly Bears", zone="graveyard", seat="B", ref="foreign-bears")
                lands = [self.add(game.engine, "Forest", zone="library", ref=f"library-land-{i}") for i in range(4)]
                target = self.add(game.engine, "Grizzly Bears", zone="library", ref="top-creature")
                library = list(game.state.players["A"].zones["library"])
                optional = name == "Doombot Harbinger"
                scenario.prepare_checkpoint(self, game, source, removal, mana={"C": 3 if optional else 2, "B": 3})
                self.cast_for(game, "A", source, reserve={"C": 1, "B": 2})
                self.resolve_top(game)
                entry, = game.state.stack
                self.assertEqual(("permanent.enter", source.object_id), (entry.context["event"], entry.source_object_id))
                self.assertFalse(entry.targets)
                if optional:
                    self._offer(game, "apply" if count else "decline")
                self.assertIsNone(self.resolve(game))
                zones = game.state.players["A"].zones
                self.assertEqual(library[:len(library) - count], list(zones["library"]))
                self.assertEqual(list(reversed(library[len(library) - count:])), list(zones["graveyard"]))
                self.assertEqual(optional, "flying" in game.engine._combat_keywords(game.state.cards[source.object_id]))
                parent = self._kill(game, source, removal)
                self._offer(game, "apply")
                if count:
                    game = self.replay(game, load=True)
                    for targets in ([], [source.ref], [foreign.ref], [lands[-1].ref], [target.ref, target.ref]):
                        assert_rejected_action_preserves_state_hash(
                            self, game, "pilot:A", {"action_id": "choose", "targets": targets},
                        )
                    self._return_target(game, source, parent, target)
                self.assertIsNone(self.resolve(game))
                game = self.replay(game, load=True)
                self.assertEqual("exile", game.state.cards[source.object_id].zone)
                self.assertEqual("hand" if count else "library", game.state.cards[target.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[foreign.object_id].zone)
                self.assertFalse(game.state.pending_trigger_batches)
                for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    packet = game.packet(principal, full=True)
                    self.assertNotIn(hidden.ref, json.dumps(packet))
                    self.assertNotIn("hand", packet["state"]["players"]["A"])
                    if not count:
                        self.assertNotIn(target.ref, json.dumps(packet))

    def test_declining_or_moving_the_source_or_target_cannot_return_a_new_incarnation(self):
        for index, branch in enumerate(("decline", "source", "target")):
            with self.subTest(branch=branch):
                game = self.session(60312310 + index)
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, "Doombot Harbinger")
                target = self.add(game.engine, "Grizzly Bears", zone="graveyard")
                removal = self.add(game.engine, "Murder", zone="hand")
                exile = self.add(game.engine, "Cremate", zone="hand", seat="B")
                restore = self.add(game.engine, "Pull from Eternity", zone="hand", seat="B")
                game.state.players["B"].mana_pool.update({"B": 1, "W": 1})
                scenario.prepare_checkpoint(self, game, source, removal, exile, restore, mana={"C": 1, "B": 2})
                parent = self._kill(game, source, removal)
                if branch == "decline":
                    self._offer(game, "decline")
                else:
                    if branch == "target":
                        self._offer(game, "apply")
                        self._return_target(game, source, parent, target)
                    moved = target if branch == "target" else source
                    prior = game.state.cards[moved.object_id].logical_object_id
                    self.cast_for(game, "B", exile, [moved.ref])
                    self.resolve_top(game)
                    self.assertEqual("exile", game.state.cards[moved.object_id].zone)
                    self.cast_for(game, "B", restore, [moved.ref])
                    self.resolve_top(game)
                    current = game.state.cards[moved.object_id]
                    self.assertEqual("graveyard", current.zone)
                    self.assertNotEqual(prior, current.logical_object_id)
                self.assertIsNone(self.resolve(game))
                game = self.replay(game, load=True)
                self.assertFalse(game.state.stack)
                self.assertFalse(game.state.pending_trigger_batches)
                self.assertEqual("exile" if branch == "target" else "graveyard", game.state.cards[source.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[target.object_id].zone)

    def test_flying_evades_an_ordinary_ground_blocker(self):
        game = self.session(60312320)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Doombot Harbinger")
        self.add(game.engine, "Grizzly Bears", seat="B")
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(source, "B")])
        self.assertIn("flying", game.engine._combat_keywords(source))
        self.until(game, lambda session: session.state.step == "combat_damage")
        self.assertEqual(38, game.state.players["B"].life)
        self.replay(game, load=True)
