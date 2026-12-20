"""Original optional numeric searches through their ordinary accepted actions."""
from quorune.rules.capabilities import read_capability_registry_document
import json,tempfile,unittest
from pathlib import Path
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class LibrarySearchDispatchNativeTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'numeric-search-dispatch.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/library-search-dispatch-cards.json',ROOT/'tests/fixtures/external-entry-tapped-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Numeric search dispatch',[DeckEntry('Isamaru, Hound of Konda',1,'commander'),DeckEntry('Generic Bound Plains',14)],['Isamaru, Hound of Konda'])



    def begin_fabled_passage(self, other_lands, *, competing_entries=False):
        session = self.session(305810 + other_lands)
        source = self.add(session.engine, "Fabled Passage", ref="conditional-fetch-source")
        found = self.add(session.engine, "Mountain", zone="library", ref="conditional-fetch-found")
        nonbasic = self.add(session.engine, "Volcanic Island", zone="library", ref="conditional-fetch-rejected")
        for index in range(other_lands):
            self.add(session.engine, "Mountain", ref=f"conditional-fetch-other-{index}")
        for index in range(4):
            self.add(session.engine, "Mountain", seat="B", ref=f"conditional-fetch-opponent-{index}")
        if competing_entries:
            orb = self.add(session.engine, "Orb of Dreams", ref="conditional-fetch-orb")
            archelos = self.add(session.engine, "Archelos, Lagoon Mystic", seat="C", ref="conditional-fetch-archelos")
            self.assert_closed(session, orb)
            self.assert_closed(session, archelos)
        self.assert_closed(session, source)
        self.prepare(session, mana={})
        self.checkpoint(session)
        rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation, = (row for row in rows if row["id"].startswith(f"activate:{source.ref}:"))
        self.reject(session, "B", {"action_id": activation["id"]})
        action = session.act("pilot:A", {"action_id": activation["id"], "pay": "auto"})
        self.assertTrue(action.ok, action.summary)
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.assertEqual("semantic.search", self.resolve(session).kind)
        self.assertEqual("library", session.state.cards[found.object_id].zone)
        return session, found, nonbasic

    def assert_fabled_passage_search_result(self, other_lands, selection):
        from unittest.mock import patch
        from quorune.tap_state import untap_permanent

        session, found, nonbasic = self.begin_fabled_passage(other_lands)
        schema = session.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
        self.assertEqual(0, schema["minimum"])
        self.assertIn(found.ref, schema["legal_refs"])
        self.assertNotIn(nonbasic.ref, schema["legal_refs"])
        self.assertNotIn(found.ref, json.dumps(session.packet("pilot:B", full=True)))
        self.reject(session, "B", {"action_id": "choose", "search_cards": [found.ref]})
        self.reject(session, "A", {"action_id": "choose", "search_cards": [nonbasic.ref]})
        self.reject(session, "A", {"action_id": "choose", "search_cards": [found.ref], "pay_life": True})
        shuffles = session.state.players["A"].stats.get("shuffle_count", 0)
        session = self.replay(session, load=True)
        reached = []

        def observe(host, permanent, **options):
            reached.append((permanent.object_id, permanent.zone, permanent.tapped,
                            host.state.players["A"].stats["shuffle_count"]))
            return untap_permanent(host, permanent, **options)

        with patch("quorune.tap_state.untap_permanent", side_effect=observe):
            action = session.act("pilot:A", {
                "action_id": "choose", "search_cards": [found.ref] if selection else [],
            })
        self.assertTrue(action.ok, action.summary)
        current = session.state.cards[found.object_id]
        self.assertEqual("battlefield" if selection else "library", current.zone)
        self.assertEqual(selection and other_lands < 3, current.tapped, "Reached land threshold")
        self.assertEqual(shuffles + 1, session.state.players["A"].stats["shuffle_count"])
        self.assertEqual([(found.object_id, "battlefield", True, shuffles + 1)]
                         if selection and other_lands >= 3 else [], reached)
        self.assertNotIn(nonbasic.ref, json.dumps(session.packet("pilot:B", full=True)))
        self.replay(session, load=True)

    def test_fabled_passage_resolves_tapped_entry_then_shuffles_before_condition(self):
        for other_lands, selection in ((3, True), (2, True), (4, False)):
            with self.subTest(other_lands=other_lands, selection=selection):
                self.assert_fabled_passage_search_result(other_lands, selection)

    def test_fabled_passage_replays_private_replacement_before_threshold(self):
        session, found, nonbasic = self.begin_fabled_passage(3, competing_entries=True)
        shuffles = session.state.players["A"].stats.get("shuffle_count", 0)
        result = session.act("pilot:A", {"action_id": "choose", "search_cards": [found.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("replacement.order", session.state.pending_decision.kind)
        self.assertEqual(["A"], session.state.pending_decision.actors)
        self.assertEqual("library", session.state.cards[found.object_id].zone)
        self.assertEqual(shuffles, session.state.players["A"].stats.get("shuffle_count", 0))
        packet = session.packet("pilot:B", full=True)
        self.assertNotIn(found.ref, json.dumps(packet))
        self.assertNotIn(nonbasic.ref, json.dumps(packet))
        session = self.replay(session, load=True)
        options = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        option = next(row["id"] for row in options if "conditional-fetch-archelos" in row["id"])
        command = {"action_id": "choose", "replacement": option}
        self.reject(session, "B", command)
        result = session.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        current = session.state.cards[found.object_id]
        self.assertEqual(("A", "battlefield", False), (current.controller, current.zone, current.tapped))
        self.assertEqual(shuffles + 1, session.state.players["A"].stats["shuffle_count"])
        self.replay(session, load=True)

    def test_fabled_passage_witness_kills_omitting_reached_untap(self):
        from unittest.mock import patch

        owner = "quorune.selection.searching.untap_searched_land"
        with patch(owner, return_value=None), self.assertRaisesRegex(AssertionError, "Reached land threshold"):
            self.assert_fabled_passage_search_result(3, True)

    def test_fabled_passage_validates_the_descriptor_and_independent_runtime_authority(self):
        from copy import deepcopy
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.library_search_model import (
            CONDITIONAL_UNTAP_SEARCH_CAPABILITY, CONDITIONAL_UNTAP_SEARCH_FIELD,
            SEARCHED_LAND_UNTAP_CAPABILITY, FixedCountedLibrarySearchTemplate,
            SearchedLandUntapSearch, counted_search_bound_dependencies,
        )
        from quorune.oracle_ir import compile_oracle_card
        from quorune.replacement.immutable import FrozenMap
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from quorune.semantics import SemanticRegistry
        from scripts.update_capability_evidence import build_index, discover_tests

        record = self.db.lookup("Fabled Passage", fuzzy=False)
        profile = "commander_review"
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=profile)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = (node for face in ir.faces for node in face.nodes if node.effects)
        searched = SearchedLandUntapSearch.from_effect(node.effects[0]).effect()
        self.assertIn(SEARCHED_LAND_UNTAP_CAPABILITY, counted_search_bound_dependencies(searched))
        for changed in (
            {key: value for key, value in searched.items() if key != "enters_tapped_override"},
            {**searched, "enters_tapped_override": False},
            {**searched, "shuffle_after": False},
            {**searched, "schema_version": 2},
            {**searched, "selector": {"types": ["land"]}},
        ):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                SearchedLandUntapSearch.from_effect(changed)

        raw = FixedCountedLibrarySearchTemplate(
            count=1,
            optional_count=False,
            selector=FrozenMap({"types": ["land"], "supertypes": ["basic"]}),
            destination="battlefield",
            reveal=False,
            enters_tapped=True,
            post_shuffle_untap_minimum_lands=4,
        ).effect()
        self.assertIn(CONDITIONAL_UNTAP_SEARCH_CAPABILITY, counted_search_bound_dependencies(raw))
        self.assertEqual(4, raw[CONDITIONAL_UNTAP_SEARCH_FIELD])
        for changed in (
            {key: value for key, value in raw.items() if key != CONDITIONAL_UNTAP_SEARCH_FIELD},
            {**raw, CONDITIONAL_UNTAP_SEARCH_FIELD: True},
            {**raw, "enters_tapped_override": False},
            {**raw, "shuffle_after": False},
            {**raw, "schema_version": 2},
            {**raw, "selector": {"types": ["land"]}},
        ):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                counted_search_bound_dependencies(changed)

        program = compile_best_available_card_program(
            self.db, record, capability_registry=self.registry, capability_profile=profile,
            semantic_registry=SemanticRegistry(),
        )
        self.assertTrue(bind_card_program_runtime(
            program, capability_registry=self.registry, profile=profile,
        )["strict_capability_ready"])
        registry_source = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        contracted = deepcopy(registry_source)
        next(row for row in contracted["capabilities"]
             if row["id"] == SEARCHED_LAND_UNTAP_CAPABILITY).update(
                 status="blocked", blockers=["Withdraw the reached search untap owner"],
             )
        withdrawn = CapabilityRegistry(contracted)
        index = build_index(
            registry_value=contracted,
            declaration_source=read_evidence_document(ROOT / "platform/capability-evidence-declarations.json"),
            discovered_test_ids=set(discover_tests(ROOT).values()),
        )
        withdrawn.mark_evidence_verified(validate_capability_evidence_index(index, registry=withdrawn))
        self.assertFalse(bind_card_program_runtime(
            program, capability_registry=withdrawn, profile=profile,
        )["strict_capability_ready"])
        self.assertNotEqual("exact", compile_oracle_card(
            record, capability_registry=withdrawn, capability_profile=profile,
        ).status)

    def test_original_basic_land_type_searches_offer_typed_duals_and_keep_other_cards_private(self):
        for index, name in enumerate(("Nervous Gardener", "Spoils of Victory", "Perilous Forays")):
            with self.subTest(name=name):
                session = self.session(305600 + index)
                permanent = name == "Perilous Forays"
                source = self.add(session.engine, name, zone="battlefield" if permanent else "hand")
                dual = self.add(session.engine, "Volcanic Island", zone="library", ref="basic-type-dual")
                wastes = self.add(session.engine, "Wastes", zone="library", ref="basic-type-wastes")
                other = self.add(session.engine, "Terramorphic Expanse", zone="library", ref="basic-type-untyped")
                mountain = self.add(session.engine, "Mountain", zone="library", ref="basic-type-mountain")
                if permanent:
                    fodder = self.add(session.engine, "Generic Bound Body")
                self.assert_closed(session, source)
                self.prepare(session, mana={"C": 4, "G": 1})
                self.checkpoint(session)
                if name == "Nervous Gardener":
                    rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    cast = next(row for row in rows if row["id"] == f"cast-disguise:{source.ref}")
                    result = session.act("pilot:A", {"action_id": cast["id"], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                    self.assertIsNone(self.resolve(session))
                    self.assertTrue(session.state.cards[source.object_id].face_down)
                    self.priority(session, "A")
                    rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    turn_up = next(row for row in rows if row["id"] == f"turn-face-up:{source.ref}")
                    result = session.act("pilot:A", {"action_id": turn_up["id"], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                elif permanent:
                    rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    activate = next(row for row in rows if row["id"].startswith(f"activate:{source.ref}:"))
                    result = session.act("pilot:A", {"action_id": activate["id"], "cost_cards": [fodder.ref], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                    self.assertEqual("graveyard", session.state.cards[fodder.object_id].zone)
                else:
                    self.cast_for(session, "A", source)
                self.assertEqual("semantic.search", self.resolve(session).kind)
                packet = session.packet("pilot:A", full=True)["decision"]
                schema = packet["legal_actions"][0]["choice_schema"]
                refs = schema["legal_refs"]
                self.assertIn(dual.ref, refs)
                self.assertIn(mountain.ref, refs)
                self.assertNotIn(wastes.ref, refs)
                self.assertNotIn(other.ref, refs)
                self.assertEqual(0, schema["minimum"])
                self.assertTrue(schema["rules_may_fail_to_find"])
                for seat in "BCD":
                    projected = json.dumps(session.packet(f"pilot:{seat}", full=True))
                    self.assertNotIn(dual.ref, projected)
                    self.assertNotIn(wastes.ref, projected)
                self.reject(session, "A", {"action_id": "choose", "search_cards": [wastes.ref]})
                self.reject(session, "A", {"action_id": "choose", "search_cards": [other.ref]})
                self.reject(session, "B", {"action_id": "choose", "search_cards": [dual.ref]})
                before = session.state.players["A"].stats.get("shuffle_count", 0)
                session = self.replay(session, load=True)
                result = session.act("pilot:A", {"action_id": "choose", "search_cards": [dual.ref]})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(session))
                current = session.state.cards[dual.object_id]
                self.assertEqual("hand" if name == "Nervous Gardener" else "battlefield", current.zone)
                self.assertEqual(permanent, current.tapped)
                self.assertEqual(before + 1, session.state.players["A"].stats["shuffle_count"])
                for seat in "BCD":
                    projected = json.dumps(session.packet(f"pilot:{seat}", full=True))
                    self.assertIn(dual.ref, projected)
                    self.assertNotIn(wastes.ref, projected)
                    self.assertNotIn(other.ref, projected)
                self.replay(session)

    def reject(self,s,seat,command):
        before=authoritative_state_hash(s.state);result=s.act('pilot:'+seat,command)
        self.assertFalse(result.ok,result.summary);self.assertEqual(before,authoritative_state_hash(s.state))

    def test_promoted_forest_and_artifact_tutors_keep_their_search_roles(self):
        cases = (
            ("Nature's Lore", {"C": 1, "G": 1}, "Tropical Island", "Volcanic Island", "battlefield"),
            ("Three Visits", {"C": 1, "G": 1}, "Tropical Island", "Volcanic Island", "battlefield"),
            ("Fabricate", {"C": 2, "U": 1}, "Sol Ring", "Generic Bound Body", "hand"),
        )
        for index, (name, mana, eligible, ineligible, destination) in enumerate(cases):
            with self.subTest(card=name):
                session = self.session(701_230_960 + index)
                source = self.add(session.engine, name, zone="hand")
                selected = self.add(session.engine, eligible, zone="library", ref="promoted-tutor-eligible")
                rejected = self.add(session.engine, ineligible, zone="library", ref="promoted-tutor-ineligible")
                self.assert_closed(session, source)
                self.prepare(session, mana=mana)
                self.checkpoint(session)
                shuffle_count = session.state.players["A"].stats.get("shuffle_count", 0)
                self.cast_for(session, "A", source)
                self.assertEqual("semantic.search", self.resolve(session).kind)
                schema = session.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
                self.assertIn(selected.ref, schema["legal_refs"])
                self.assertNotIn(rejected.ref, schema["legal_refs"])
                self.assertTrue(schema["rules_may_fail_to_find"])
                self.reject(session, "A", {"action_id": "choose", "search_cards": [rejected.ref]})
                found = session.act("pilot:A", {"action_id": "choose", "search_cards": [selected.ref]})
                self.assertTrue(found.ok, found.summary)
                self.assertIsNone(self.resolve(session))
                card = session.state.cards[selected.object_id]
                self.assertEqual(destination, card.zone)
                if destination == "battlefield":
                    self.assertFalse(card.tapped)
                self.assertEqual(shuffle_count + 1, session.state.players["A"].stats["shuffle_count"])
                self.replay(session)

    def test_promoted_survival_pays_creature_discard_before_opening_search(self):
        session = self.session(701_230_963)
        source = self.add(session.engine, "Survival of the Fittest")
        fodder = self.add(session.engine, "Generic Bound Body", zone="hand", ref="survival-creature-discard")
        wrong_cost = self.add(session.engine, "Counterspell", zone="hand", ref="survival-ineligible-discard")
        selected = self.add(session.engine, "Generic Bound Body", zone="library", ref="survival-creature-find")
        wrong_find = self.add(session.engine, "Counterspell", zone="library", ref="survival-ineligible-find")
        self.assert_closed(session, source)
        self.prepare(session, mana={"G": 1})
        self.checkpoint(session)
        shuffle_count = session.state.players["A"].stats.get("shuffle_count", 0)
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row["id"].startswith(f"activate:{source.ref}:"))
        activation = {"action_id": offer["id"], "cost_cards": [wrong_cost.ref], "pay": "auto"}
        self.reject(session, "A", activation)
        result = session.act("pilot:A", {**activation, "cost_cards": [fodder.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", session.state.cards[fodder.object_id].zone)
        self.assertEqual("semantic.search", self.resolve(session).kind)
        schema = session.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
        self.assertIn(selected.ref, schema["legal_refs"])
        self.assertNotIn(wrong_find.ref, schema["legal_refs"])
        self.reject(session, "B", {"action_id": "choose", "search_cards": [selected.ref]})
        result = session.act("pilot:A", {"action_id": "choose", "search_cards": [selected.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("hand", session.state.cards[selected.object_id].zone)
        self.assertEqual("hand", session.state.cards[wrong_cost.object_id].zone)
        self.assertEqual(shuffle_count + 1, session.state.players["A"].stats["shuffle_count"])
        self.replay(session)

    def test_promoted_spellseeker_declines_before_viewing_library(self):
        for apply in (False, True):
            with self.subTest(apply=apply):
                session = self.session(701_230_964 + apply)
                source = self.add(session.engine, "Spellseeker", zone="hand")
                selected = self.add(session.engine, "Counterspell", zone="library", ref="spellseeker-legal-find")
                too_expensive = self.add(session.engine, "Murder", zone="library", ref="spellseeker-expensive")
                wrong_type = self.add(session.engine, "Generic Bound Body", zone="library", ref="spellseeker-creature")
                session.engine.shuffle_library("A", reason="Prepare a hidden library")
                self.assert_closed(session, source)
                self.prepare(session, mana={"C": 2, "U": 1})
                self.checkpoint(session)
                library = tuple(session.state.players["A"].zones["library"])
                shuffle_count = session.state.players["A"].stats.get("shuffle_count", 0)
                self.cast_for(session, "A", source)
                decision = self.resolve(session)
                self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                for card in (selected, too_expensive, wrong_type):
                    visible = json.dumps(session.packet("pilot:A", full=True))
                    self.assertNotIn(card.ref, visible)
                choice = {"action_id": "choose", "choice": "apply" if apply else "decline"}
                self.reject(session, "B", choice)
                decision = session.act("pilot:A", choice)
                self.assertTrue(decision.ok, decision.summary)
                if apply:
                    self.assertEqual("semantic.search", session.state.pending_decision.kind)
                    schema = session.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
                    self.assertIn(selected.ref, schema["legal_refs"])
                    self.assertNotIn(too_expensive.ref, schema["legal_refs"])
                    self.assertNotIn(wrong_type.ref, schema["legal_refs"])
                    self.reject(session, "A", {"action_id": "choose", "search_cards": [too_expensive.ref]})
                    session = self.replay(session, load=True)
                    found = session.act("pilot:A", {"action_id": "choose", "search_cards": [selected.ref]})
                    self.assertTrue(found.ok, found.summary)
                    self.assertEqual("hand", session.state.cards[selected.object_id].zone)
                else:
                    self.assertEqual(library, tuple(session.state.players["A"].zones["library"]))
                self.assertIsNone(self.resolve(session))
                self.assertEqual(shuffle_count + int(apply), session.state.players["A"].stats.get("shuffle_count", 0))
                self.replay(session)

    def test_migrated_removal_searches_preserve_decline_and_distinct_land_qualities(self):
        cases = (
            ("Assassin's Trophy", "Sol Ring", "decline"),
            ("Assassin's Trophy", "Darksteel Citadel", "empty"),
            ("Boseiju, Who Endures", "Darksteel Citadel", "select"),
        )
        for index, (name, target_name, outcome) in enumerate(cases):
            with self.subTest(card=name, outcome=outcome):
                session = self.session(701_230_958 + index)
                engine = session.engine
                source = self.add(engine, name, zone="hand")
                target = self.add(engine, target_name, seat="B")
                engine.change_control(target.object_id, "C")
                wastes = self.add(engine, "Wastes", seat="C", zone="library", ref="removal-search-basic")
                dual = self.add(engine, "Volcanic Island", seat="C", zone="library", ref="removal-search-dual")
                channel = name.startswith("Boseiju")
                if channel:
                    basic_target = self.add(engine, "Mountain", seat="C", ref="ineligible-basic-permanent")
                    self.add(engine, "Isamaru, Hound of Konda", ref="channel-legend")
                self.assert_closed(session, source)
                self.prepare(session, mana={"G": 1} if channel else {"B": 1, "G": 1})
                self.checkpoint(session)
                before_order = tuple(session.state.players["C"].zones["library"])
                shuffle_counts = {seat: session.state.players[seat].stats.get("shuffle_count", 0) for seat in "ABCD"}
                if channel:
                    actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    offer, = (row for row in actions if row["id"].startswith(f"activate:{source.ref}:"))
                    activation = {"action_id": offer["id"], "targets": [basic_target.ref], "pay": "auto"}
                    self.reject(session, "A", activation)
                    activated = session.act("pilot:A", {**activation, "targets": [target.ref]})
                    self.assertTrue(activated.ok, activated.summary)
                    self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
                else:
                    self.cast_for(session, "A", source, [target.ref])
                decision = self.resolve(session)
                self.assertEqual(("semantic.choice", ["C"]), (decision.kind, decision.actors))
                self.assertEqual("graveyard" if target_name == "Sol Ring" else "battlefield",
                                 session.state.cards[target.object_id].zone)
                choose = {"action_id": "choose", "choice": "decline" if outcome == "decline" else "apply"}
                self.reject(session, "A", choose)
                self.reject(session, "B", choose)
                accepted = session.act("pilot:C", choose)
                self.assertTrue(accepted.ok, accepted.summary)
                if outcome == "decline":
                    self.assertEqual(before_order, tuple(session.state.players["C"].zones["library"]))
                else:
                    self.assertEqual("semantic.search", session.state.pending_decision.kind)
                    selected, rejected = (dual, wastes) if channel else (wastes, dual)
                    schema = session.packet("pilot:C", full=True)["decision"]["legal_actions"][0]["choice_schema"]
                    self.assertIn(selected.ref, schema["legal_refs"])
                    self.assertNotIn(rejected.ref, schema["legal_refs"])
                    self.assertTrue(schema["rules_may_fail_to_find"])
                    for observer in "ABD":
                        visible = json.dumps(session.packet("pilot:" + observer, full=True))
                        self.assertNotIn(wastes.ref, visible)
                        self.assertNotIn(dual.ref, visible)
                    self.reject(session, "C", {"action_id": "choose", "search_cards": [rejected.ref]})
                    self.reject(session, "A", {"action_id": "choose", "search_cards": [selected.ref]})
                    if outcome == "select":
                        session = self.replay(session, load=True)
                    found = session.act("pilot:C", {
                        "action_id": "choose", "search_cards": [selected.ref] if outcome == "select" else [],
                    })
                    self.assertTrue(found.ok, found.summary)
                    if outcome == "select":
                        land = session.state.cards[selected.object_id]
                        self.assertEqual(("battlefield", "C", False), (land.zone, land.controller, land.tapped))
                self.assertIsNone(self.resolve(session))
                for seat in "ABCD":
                    expected = shuffle_counts[seat] + int(seat == "C" and outcome != "decline")
                    self.assertEqual(expected, session.state.players[seat].stats.get("shuffle_count", 0))
                self.replay(session, load=True)

    def test_original_removal_offers_only_its_affected_controller_the_optional_search(self):
        cases = (
            ("Path to Exile", "Generic Bound Body", "exile", "select"),
            ("Cleansing Wildfire", "Darksteel Citadel", "battlefield", "decline"),
            ("Path to Exile", "Generic Bound Body", "hand", "illegal"),
            ("Cleansing Wildfire", "Darksteel Citadel", "battlefield", "empty"),
        )
        for index, (name, target_name, final_zone, outcome) in enumerate(cases):
            with self.subTest(card=name, outcome=outcome):
                session = self.session(6082300 + index)
                source = self.add(session.engine, name, zone="hand")
                target = self.add(session.engine, target_name, seat="B")
                session.engine.change_control(target.object_id, "C")
                basic = self.add(session.engine, "Wastes", seat="C", zone="library", ref="affected-search-basic")
                untyped = self.add(session.engine, "Terramorphic Expanse", seat="C", zone="library", ref="affected-search-nonbasic")
                wrong = self.add(session.engine, "Mountain", seat="B", zone="library", ref="affected-search-other-library")
                if outcome == "illegal":
                    reply = self.add(session.engine, "Unsummon", seat="C", zone="hand")
                self.assert_closed(session, source)
                self.prepare(session, mana={"W": 1, "R": 1, "C": 1})
                session.state.players["C"].mana_pool["U"] = 1
                self.checkpoint(session)
                library = tuple(session.state.players["C"].zones["library"])
                hand_size = len(session.state.players["A"].zones["hand"])
                shuffle_counts = {seat: session.state.players[seat].stats.get("shuffle_count", 0) for seat in "ABCD"}
                self.cast_for(session, "A", source, [target.ref])
                if outcome == "illegal":
                    self.cast_for(session, "C", reply, [target.ref])
                decision = self.resolve(session)
                self.assertEqual(final_zone, session.state.cards[target.object_id].zone)
                if outcome == "illegal":
                    self.assertIsNone(decision)
                else:
                    self.assertEqual("semantic.choice", decision.kind)
                    self.assertEqual(["pilot:C"], list(session.pending_principals()))
                    self.reject(session, "A", {"action_id": "choose", "choice": "apply"})
                    self.reject(session, "B", {"action_id": "choose", "choice": "decline"})
                    choice = "decline" if outcome == "decline" else "apply"
                    result = session.act("pilot:C", {"action_id": "choose", "choice": choice})
                    self.assertTrue(result.ok, result.summary)
                    if outcome != "decline":
                        self.assertEqual("semantic.search", session.state.pending_decision.kind)
                        schema = session.packet("pilot:C", full=True)["decision"]["legal_actions"][0]["choice_schema"]
                        self.assertIn(basic.ref, schema["legal_refs"])
                        self.assertNotIn(untyped.ref, schema["legal_refs"])
                        self.assertNotIn(wrong.ref, schema["legal_refs"])
                        for seat in "ABD":
                            packet = json.dumps(session.packet(f"pilot:{seat}", full=True))
                            self.assertNotIn(basic.ref, packet)
                            self.assertNotIn(untyped.ref, packet)
                        self.reject(session, "C", {"action_id": "choose", "search_cards": [wrong.ref]})
                        self.reject(session, "A", {"action_id": "choose", "search_cards": [basic.ref]})
                        if outcome == "select":
                            session = self.replay(session, load=True)
                        result = session.act("pilot:C", {"action_id": "choose", "search_cards": [basic.ref] if outcome == "select" else []})
                        self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(hand_size - 1 + int(name == "Cleansing Wildfire"),
                                 len(session.state.players["A"].zones["hand"]))
                for seat in "ABCD":
                    expected = shuffle_counts[seat] + int(seat == "C" and outcome in {"select", "empty"})
                    self.assertEqual(expected, session.state.players[seat].stats.get("shuffle_count", 0))
                if outcome in {"decline", "illegal"}:
                    self.assertEqual(library, tuple(session.state.players["C"].zones["library"]))
                found = session.state.cards[basic.object_id]
                if outcome == "select":
                    self.assertEqual(("battlefield", "C", True), (found.zone, found.controller, found.tapped))
                else:
                    self.assertEqual("library", found.zone)
                self.replay(session)

    def test_original_demolition_field_keeps_two_private_searches_in_printed_order(self):
        session = self.session(6082304)
        source = self.add(session.engine, "Demolition Field")
        target = self.add(session.engine, "Darksteel Citadel", seat="C")
        cards = {
            "A": self.add(session.engine, "Mountain", zone="library", ref="field-search-A"),
            "C": self.add(session.engine, "Wastes", seat="C", zone="library", ref="field-search-C"),
        }
        self.assert_closed(session, source)
        self.prepare(session, mana={"C": 2})
        self.checkpoint(session)
        initial = {seat: session.state.players[seat].stats.get("shuffle_count", 0) for seat in "AC"}
        rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activate = next(
            row for row in rows
            if row["id"].startswith(f"activate:{source.ref}:")
            and target.ref in (row.get("target_schema") or {}).get("legal_refs", ())
        )
        result = session.act("pilot:A", {"action_id": activate["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        for seat, other in (("C", "A"), ("A", "C")):
            self.assertEqual([f"pilot:{seat}"], list(session.pending_principals()))
            self.reject(session, other, {"action_id": "choose", "choice": "apply"})
            result = session.act(f"pilot:{seat}", {"action_id": "choose", "choice": "apply"})
            self.assertTrue(result.ok, result.summary)
            self.assertEqual("semantic.search", session.state.pending_decision.kind)
            schema = session.packet(f"pilot:{seat}", full=True)["decision"]["legal_actions"][0]["choice_schema"]
            self.assertIn(cards[seat].ref, schema["legal_refs"])
            self.assertNotIn(cards[other].ref, schema["legal_refs"])
            self.reject(session, other, {"action_id": "choose", "search_cards": [cards[seat].ref]})
            if seat == "A":
                session = self.replay(session, load=True)
            result = session.act(f"pilot:{seat}", {"action_id": "choose", "search_cards": [cards[seat].ref]})
            self.assertTrue(result.ok, result.summary)
            selected = session.state.cards[cards[seat].object_id]
            self.assertEqual(("battlefield", seat, False), (selected.zone, selected.controller, selected.tapped))
            self.assertEqual(initial[seat] + 1, session.state.players[seat].stats["shuffle_count"])
        self.assertIsNone(self.resolve(session))
        self.assertEqual("battlefield", session.state.cards[target.object_id].zone)
        self.replay(session)

    def begin(self,name,seed):
        s=self.session(seed);mage=self.add(s.engine,name,zone='hand')
        cards={name:self.add(s.engine,name,zone='library',ref='numeric-search-'+str(index))
            for index,name in enumerate(('Sol Ring','Arcane Signet','Stonecoil Serpent','Stone Golem','Counterspell'))}
        private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='numeric-search-other-private')
        self.assert_closed(s,mage);self.prepare(s,mana={'U':1,'C':2});self.checkpoint(s)
        self.cast(s,'A',mage,[]);decision=self.resolve(s)
        self.assertEqual('semantic.choice',decision.kind)
        for viewer in 'BCD':
            packet=json.dumps(s.packet('pilot:'+viewer,full=True))
            for card in cards.values():self.assertNotIn(card.ref,packet)
        for viewer in 'ABD':self.assertNotIn(private.ref,json.dumps(s.packet('pilot:'+viewer,full=True)))
        return s,mage,cards

    def test_original_mages_offer_the_complete_numeric_predicate_and_reveal_only_the_chosen_card(self):
        cases=(('Trinket Mage',{'Sol Ring','Stonecoil Serpent'},'Stonecoil Serpent'),
               ('Tribute Mage',{'Arcane Signet'},'Arcane Signet'))
        for index,(name,eligible,chosen_name) in enumerate(cases):
            with self.subTest(name=name):
                s,mage,cards=self.begin(name,701230810+index)
                self.reject(s,'B',{'action_id':'choose','choice':'apply'})
                s=self.replay(s,load=True)
                result=s.act('pilot:A',{'action_id':'choose','choice':'apply'});self.assertTrue(result.ok,result.summary)
                self.assertEqual('semantic.search',s.state.pending_decision.kind)
                schema=s.packet('pilot:A',full=True)['decision']['legal_actions'][0]['choice_schema']
                self.assertEqual(eligible,{name for name,card in cards.items() if card.ref in schema['legal_refs']})
                self.assertEqual(0,schema['minimum']);self.assertTrue(schema['rules_may_fail_to_find'])
                for viewer in 'BCD':
                    packet=json.dumps(s.packet('pilot:'+viewer,full=True))
                    for card in cards.values():self.assertNotIn(card.ref,packet)
                self.reject(s,'A',{'action_id':'choose','search_cards':[cards['Stone Golem'].ref]})
                self.reject(s,'A',{'action_id':'choose','search_cards':[cards['Counterspell'].ref]})
                chosen=cards[chosen_name];self.reject(s,'D',{'action_id':'choose','search_cards':[chosen.ref]})
                before=s.state.players['A'].stats.get('shuffle_count',0);s=self.replay(s,load=True)
                result=s.act('pilot:A',{'action_id':'choose','search_cards':[chosen.ref]});self.assertTrue(result.ok,result.summary)
                self.assertEqual('hand',s.state.cards[chosen.object_id].zone)
                self.assertEqual(before+1,s.state.players['A'].stats['shuffle_count'])
                for viewer in 'ABCD':
                    packet=json.dumps(s.packet('pilot:'+viewer,full=True));self.assertIn(chosen.ref,packet)
                    for other in cards.values():
                        if other.object_id!=chosen.object_id:self.assertNotIn(other.ref,packet)
                self.replay(s,load=True)

    def test_declining_search_does_not_shuffle_but_searching_and_finding_nothing_does(self):
        for decline in (True,False):
            with self.subTest(decline=decline):
                s,mage,cards=self.begin('Trinket Mage',701230820+int(decline))
                before=s.state.players['A'].stats.get('shuffle_count',0)
                library=tuple(s.state.players['A'].zones['library']);s=self.replay(s,load=True)
                result=s.act('pilot:A',{'action_id':'choose','choice':'decline' if decline else 'apply'});self.assertTrue(result.ok,result.summary)
                if not decline:
                    self.assertEqual('semantic.search',s.state.pending_decision.kind)
                    result=s.act('pilot:A',{'action_id':'choose','search_cards':[]});self.assertTrue(result.ok,result.summary)
                self.assertEqual(before+int(not decline),s.state.players['A'].stats.get('shuffle_count',0))
                if decline:self.assertEqual(library,tuple(s.state.players['A'].zones['library']))
                self.assertTrue(all(s.state.cards[c.object_id].zone=='library' for c in cards.values()))
                self.replay(s,load=True)


DISCOVERY_INSTRUCTION = (
    "Tempting offer — Search your library for a land card and put it onto the battlefield. "
    "Each opponent may search their library for a land card and put it onto the battlefield. "
    "For each opponent who searches a library this way, search your library for a land card and put it onto the battlefield. "
    "Then each player who searched a library this way shuffles."
)


class OpponentLandSearchNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "opponent-land-search.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "library-search-rules-cards.json", "bargain-cards.json",
            "entry-x-result-cards.json", "external-entry-tapped-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Coordinated land searches", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 22),
        ], ["Generic Bound Commander"])

    def prepare_discovery(self, seed, *, objects=(), legacy=False):
        game = self.session(seed)
        if legacy:
            game.state.committed_library_search_version = None
        engine = game.engine
        source = self.add(engine, "Tempt with Discovery", zone="hand", ref="discovery")
        self.assert_closed(game, source)
        chosen = {}
        for seat, name, zone, ref in objects:
            card = self.add(engine, name, seat=seat, zone=zone, ref=ref)
            if zone == "library":
                card.known_to = []
                card.revealed_to = []
            chosen[ref] = card
        self.prepare(game, mana={"C": 3, "G": 1})
        self.checkpoint(game)
        self.cast(game, "A", source)
        return game, chosen

    def choose(self, game, seat, **selection):
        result = game.act("pilot:" + seat, {"action_id": "choose", **selection})
        self.assertTrue(result.ok, result.summary)

    def outcome(self, game, seat, kind):
        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        self.assertEqual(kind, decision.kind)
        self.assertEqual([seat], list(decision.actors))
        return decision

    def context(self, game, seat):
        return game.packet("pilot:" + seat, full=True)["decision"]["ctx"]

    def shuffle_counts(self, game):
        return {seat: game.state.players[seat].stats.get("shuffle_count", 0) for seat in "ABCD"}

    def reject(self, game, seat, **selection):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, {"action_id": "choose", **selection})
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_discovery_committed_searches_and_retained_history(self):
        def waiting_players(game):
            return {
                group.controller: tuple(item.event_facts["player"] for item in group.items
                                        if item.normalized_event_id == "library.searched")
                for batch in game.state.pending_trigger_batches for group in batch.groups
            }

        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                game, objects = self.prepare_discovery(7012339, legacy=legacy, objects=(
                    ("A", "Wan Shi Tong, Librarian", "battlefield", "search-wan-a"),
                    ("D", "Wan Shi Tong, Librarian", "battlefield", "search-wan-d"),
                    ("B", "Generic Bound Plains", "library", "search-private-b"),
                ))
                self.outcome(game, "A", "semantic.search")
                self.choose(game, "A", search_cards=[])
                self.assertEqual({"D": ("A",)}, waiting_players(game))
                for seat, choice in (("B", "search"), ("C", "search"), ("D", "decline")):
                    self.outcome(game, seat, "choice.apnap")
                    self.choose(game, seat, choice=choice)
                self.outcome(game, "B", "semantic.search")
                self.reject(game, "C", search_cards=["search-private-b"])
                self.assertNotIn("search-private-b", json.dumps(game.packet("pilot:D", full=True)))
                self.choose(game, "B", search_cards=["search-private-b"])
                self.outcome(game, "C", "semantic.search")
                self.assertEqual({"D": ("A",)}, waiting_players(game))
                self.assertEqual("library", game.state.cards[objects["search-private-b"].object_id].zone)
                game = self.replay(game, load=True)
                self.choose(game, "C", search_cards=[])
                expected = {"D": ("A",)} if legacy else {"A": ("B", "C"), "D": ("A", "B", "C")}
                self.assertEqual(expected, waiting_players(game))
                self.assertEqual("battlefield", game.state.cards[objects["search-private-b"].object_id].zone)
                for _ in range(2):
                    self.outcome(game, "A", "semantic.search")
                    self.assertFalse(any(item.context.get("event") == "library.searched" for item in game.state.stack))
                    self.choose(game, "A", search_cards=[])
                while (decision := game.state.pending_decision) and decision.kind == "trigger.order":
                    seat, = decision.actors
                    refs = [row["id"] for row in self.context(game, seat)["triggers"]]
                    result = game.act("pilot:" + seat, {"action_id": "order", "triggers": refs})
                    self.assertTrue(result.ok, result.summary)
                triggers = [item.controller for item in game.state.stack if item.context.get("event") == "library.searched"]
                self.assertEqual(["D"] * 3 if legacy else ["A"] * 2 + ["D"] * 3, triggers)
                for _ in triggers:
                    self.resolve_top(game)
                self.assertEqual(0 if legacy else 2, game.state.cards[objects["search-wan-a"].object_id].counters.get("+1/+1", 0))
                self.assertEqual(3, game.state.cards[objects["search-wan-d"].object_id].counters.get("+1/+1", 0))
                self.replay(game, load=True)

    def test_discovery_stages_opponent_finds_and_counts_accepted_failure(self):
        game, objects = self.prepare_discovery(7012301, objects=(
            *[(seat, "Generic Bound Plains", "library", f"discovery-land-{seat}") for seat in "ABCD"],
            ("A", "Generic Bound Plains", "library", "discovery-bonus-A"),
        ))
        counts = self.shuffle_counts(game)
        self.outcome(game, "A", "semantic.search")
        self.reject(game, "B", search_cards=["discovery-land-A"])
        self.choose(game, "A", search_cards=["discovery-land-A"])
        self.outcome(game, "B", "choice.apnap")
        self.assertEqual("battlefield", game.state.cards[objects["discovery-land-A"].object_id].zone)
        for index, seat in enumerate("BCD"):
            self.outcome(game, seat, "choice.apnap")
            history = self.context(game, seat)["prior_search_choices"]
            self.assertEqual([{"player": name, "search": True} for name in "BCD"[:index]], history)
            if seat == "B":
                self.reject(game, "C", choice="search")
                game = self.replay(game, load=True)
            self.choose(game, seat, choice="search")
        self.outcome(game, "B", "semantic.search")
        self.assertIn("discovery-land-B", json.dumps(self.context(game, "B")))
        self.reject(game, "B", search_cards=["discovery-land-C"])
        self.choose(game, "B", search_cards=["discovery-land-B"])
        self.outcome(game, "C", "semantic.search")
        self.assertNotIn("discovery-land-B", json.dumps(game.packet("pilot:C", full=True)))
        self.assertIn("discovery-land-C", json.dumps(self.context(game, "C")))
        self.choose(game, "C", search_cards=[])
        self.outcome(game, "D", "semantic.search")
        self.assertEqual("library", game.state.cards[objects["discovery-land-B"].object_id].zone)
        self.assertEqual(counts, self.shuffle_counts(game))
        game = self.replay(game, load=True)
        self.choose(game, "D", search_cards=["discovery-land-D"])
        for seat in "BD":
            self.assertEqual("battlefield", game.state.cards[objects[f"discovery-land-{seat}"].object_id].zone)
        self.assertEqual("library", game.state.cards[objects["discovery-land-C"].object_id].zone)
        for index in range(3):
            self.outcome(game, "A", "semantic.search")
            self.assertEqual(counts, self.shuffle_counts(game))
            self.choose(game, "A", search_cards=["discovery-bonus-A"] if index == 0 else [])
        self.assertIsNone(self.resolve(game))
        self.assertEqual({seat: count + 1 for seat, count in counts.items()}, self.shuffle_counts(game))
        self.replay(game, load=True)

    def test_discovery_replacement_rolls_back_and_recaptures_search_observers(self):
        game, objects = self.prepare_discovery(7012341, objects=(
            ("A", "Wan Shi Tong, Librarian", "battlefield", "replacement-search-watcher"),
            ("A", "Orb of Dreams", "battlefield", "replacement-search-orb"),
            ("C", "Archelos, Lagoon Mystic", "battlefield", "replacement-search-archelos"),
            ("B", "Generic Bound Plains", "library", "replacement-search-land"),
        ))
        self.outcome(game, "A", "semantic.search")
        self.choose(game, "A", search_cards=[])
        for seat, choice in (("B", "search"), ("C", "decline"), ("D", "decline")):
            self.outcome(game, seat, "choice.apnap")
            self.choose(game, seat, choice=choice)
        self.outcome(game, "B", "semantic.search")
        self.choose(game, "B", search_cards=["replacement-search-land"])
        self.assertEqual("replacement.order", game.state.pending_decision.kind)
        self.assertFalse(game.state.pending_trigger_batches)
        land = objects["replacement-search-land"]
        self.assertEqual("library", game.state.cards[land.object_id].zone)
        self.assertNotIn(land.ref, json.dumps(game.packet("pilot:A", full=True)))
        game = self.replay(game, load=True)
        options = self.context(game, "B")["options"]
        choice = next(row["id"] for row in options if "replacement-search-archelos" in row["id"])
        self.reject(game, "A", replacement=choice)
        self.choose(game, "B", replacement=choice)
        self.outcome(game, "A", "semantic.search")
        self.assertEqual(1, sum(
            item.normalized_event_id == "library.searched"
            for batch in game.state.pending_trigger_batches for group in batch.groups for item in group.items
        ))
        moved = game.state.cards[land.object_id]
        self.assertEqual(("B", "battlefield"), (moved.controller, moved.zone))
        self.choose(game, "A", search_cards=[])
        self.resolve_top(game)
        watcher = game.state.cards[objects["replacement-search-watcher"].object_id]
        self.assertEqual(1, watcher.counters.get("+1/+1", 0))
        self.replay(game, load=True)

    def test_discovery_reuses_the_original_restricted_view_for_bonus_selection(self):
        game, objects = self.prepare_discovery(7012303, objects=(
            ("B", "Aven Mindcensor", "battlefield", "discovery-restrictor"),
            *[("A", "Generic Bound Plains", "library", f"discovery-top-{index}") for index in range(5)],
        ))
        initial = self.shuffle_counts(game)
        self.outcome(game, "A", "semantic.search")
        context = self.context(game, "A")
        self.assertEqual({f"discovery-top-{i}" for i in range(1, 5)}, {row["id"] for row in context["search_window"]})
        self.choose(game, "A", search_cards=["discovery-top-4"])
        for seat, choice in (("B", "search"), ("C", "decline"), ("D", "decline")):
            self.outcome(game, seat, "choice.apnap")
            self.choose(game, seat, choice=choice)
        self.outcome(game, "B", "semantic.search")
        self.choose(game, "B", search_cards=[])
        self.outcome(game, "A", "semantic.search")
        context = self.context(game, "A")
        self.assertEqual({f"discovery-top-{i}" for i in range(1, 4)}, {row["id"] for row in context["search_window"]})
        self.assertEqual(initial, self.shuffle_counts(game))
        self.reject(game, "A", search_cards=["discovery-top-0"])
        self.choose(game, "A", search_cards=["discovery-top-3"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual({seat: count + int(seat in "AB") for seat, count in initial.items()}, self.shuffle_counts(game))
        self.replay(game, load=True)

    def test_discovery_controlled_opponent_find_exiles_and_counts_privately(self):
        game, objects = self.prepare_discovery(7012305, objects=(
            ("C", "Opposition Agent", "battlefield", "discovery-control"),
            ("B", "Generic Bound Plains", "library", "discovery-controlled-find"),
            ("D", "Generic Bound Plains", "library", "discovery-other-controlled-find"),
        ))
        initial = self.shuffle_counts(game)
        self.outcome(game, "A", "semantic.search")
        self.assertEqual(["pilot:C"], game.pending_principals())
        self.choose(game, "C", search_cards=[])
        for seat, choice in (("B", "search"), ("C", "decline"), ("D", "search")):
            self.outcome(game, seat, "choice.apnap")
            self.choose(game, seat, choice=choice)
        self.outcome(game, "B", "semantic.search")
        self.assertEqual(["pilot:C"], game.pending_principals())
        private_ref = "discovery-controlled-find"
        related_ref = "discovery-other-controlled-find"
        parallel = self.context(game, "C")["parallel_search_views"]
        self.assertEqual({"B", "D"}, set(parallel))
        self.assertIn(private_ref, {row["id"] for row in parallel["B"]})
        self.assertIn(related_ref, {row["id"] for row in parallel["D"]})
        for seat in "ABD":
            packet = json.dumps(game.packet("pilot:" + seat, full=True))
            self.assertNotIn(private_ref, packet)
            self.assertNotIn(related_ref, packet)
        self.reject(game, "B", search_cards=[private_ref])
        game = self.replay(game, load=True)
        self.choose(game, "C", search_cards=[private_ref])
        self.outcome(game, "D", "semantic.search")
        self.assertEqual("library", game.state.cards[objects[private_ref].object_id].zone)
        self.choose(game, "C", search_cards=[])
        found = game.state.cards[objects[private_ref].object_id]
        self.assertEqual("exile", found.zone)
        self.assertEqual(("C", found.logical_object_id), tuple(found.annotations["opponent_library_exile_incarnation_play"]))
        for _ in range(2):
            self.outcome(game, "A", "semantic.search")
            self.choose(game, "C", search_cards=[])
        self.assertIsNone(self.resolve(game))
        self.assertEqual({seat: count + int(seat in "ABD") for seat, count in initial.items()}, self.shuffle_counts(game))
        self.replay(game, load=True)

    def test_discovery_search_prohibition_skips_participation_and_shuffle(self):
        game, _ = self.prepare_discovery(7012310, objects=(
            ("B", "Mindlock Orb", "battlefield", "discovery-prohibition"),
            ("D", "Wan Shi Tong, Librarian", "battlefield", "prohibited-search-watcher"),
        ))
        initial = self.shuffle_counts(game)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.stack)
        self.assertFalse(game.state.pending_trigger_batches)
        self.assertEqual(initial, self.shuffle_counts(game))
        self.replay(game, load=True)

    def test_discovery_strict_shape_and_dependency_withdrawal(self):
        from dataclasses import replace
        from unittest.mock import patch

        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.fixed_opponent_land_search import CAPABILITY, opponent_land_search_node_capabilities
        from test_fixed_library_searches import card_record

        record = card_record(DISCOVERY_INSTRUCTION)
        ir = compile_oracle_card(record, capability_registry=self.registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIn(CAPABILITY, node.capability_dependencies)
        self.assertEqual((0, len(DISCOVERY_INSTRUCTION)), (node.span.start, node.span.end))
        original, = node.effects
        for field, value in (("fixed_opponent_land_search", True), ("players", "all"), ("bonus", 1)):
            effect = {**original, field: value}
            self.assertEqual((), opponent_land_search_node_capabilities((effect,), None, None, node.mechanics))
        for text in (
            DISCOVERY_INSTRUCTION.replace("who searches a library", "who finds a land"),
            DISCOVERY_INSTRUCTION.replace("onto the battlefield", "into their hand", 1),
            DISCOVERY_INSTRUCTION.replace("Then each player", "First each player"),
        ):
            self.assertNotEqual("exact", compile_oracle_card(card_record(text), capability_registry=self.registry).status)
        with patch("quorune.compiler.library_search_templates.FixedOpponentLandSearchTemplate", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(record, capability_registry=self.registry).status)
        game = self.session(7012311)
        source = self.add(game.engine, "Tempt with Discovery", zone="hand")
        program, = game.engine.semantics.programs_for_oracle(source.oracle_id)
        self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        deps = tuple(value for value in program.capability_dependencies if value != CAPABILITY)
        mutant = replace(program, capability_dependencies=deps,
                         capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        binding = bind_semantic_program_runtime(mutant, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(binding["strict"])
        self.assertIn(f"capability:undeclared_runtime_dependency:{CAPABILITY}", binding["blockers"])


class ArchivistSearchNativeTests(InheritedNativeFixture, unittest.TestCase):
    """Exact original Archivist observing committed searches in a real game."""

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "archivist-search.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "library-search-rules-cards.json",
            "life-gain-prohibition-cards.json", "archivist-of-oghma-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Archivist search observations", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 22),
        ], ["Generic Bound Commander"])

    prepare_discovery = OpponentLandSearchNativeTests.prepare_discovery
    choose = OpponentLandSearchNativeTests.choose
    outcome = OpponentLandSearchNativeTests.outcome
    reject = OpponentLandSearchNativeTests.reject
    context = OpponentLandSearchNativeTests.context

    def saved_replay(self, game, *, label):
        import os
        from quorune.record import replay_record
        from quorune.session import CommanderSession

        path = Path(os.environ.get("QUORUNE_ARCHIVIST_RECORDS", self.temporary.name)) / label
        expected = authoritative_state_hash(game.state)
        game.save(path)
        replay = replay_record(path, self.db, verify=True)
        self.assertTrue(replay["ok"], {key: value for key, value in replay.items() if key != "events"})
        self.assertEqual(expected, replay["final_state_hash"])
        loaded = CommanderSession.load(self.db, path)
        self.assertEqual(expected, authoritative_state_hash(loaded.state))
        print(f"Archivist replay {label}: {len(game.commands)} commands, {expected}")
        return loaded

    def retained_observations(self, game):
        return tuple(item for batch in game.state.pending_trigger_batches for group in batch.groups
                     for item in group.items if item.normalized_event_id == "library.searched")

    def committed_search_round(self, mode):
        objects = [
            ("A", "Archivist of Oghma", "battlefield", "original-archivist"),
            ("C", "Generic Bound Plains", "library", "search-private-c"),
        ]
        if mode == "prohibition":
            objects.append(("B", "Giant Cindermaw", "battlefield", "prohibit-life-gain"))
        game, _ = self.prepare_discovery(473_023, objects=objects, legacy=mode == "legacy")
        self.outcome(game, "A", "semantic.search")
        self.choose(game, "A", search_cards=[])
        self.assertFalse(self.retained_observations(game))
        for seat, choice in (("B", "decline"), ("C", "search"), ("D", "search")):
            self.outcome(game, seat, "choice.apnap")
            self.choose(game, seat, choice=choice)
        self.outcome(game, "C", "semantic.search")
        self.reject(game, "B", search_cards=["search-private-c"])
        self.assertNotIn("search-private-c", json.dumps(game.packet("pilot:A", full=True)))
        self.choose(game, "C", search_cards=["search-private-c"])
        self.outcome(game, "D", "semantic.search")
        self.assertFalse(self.retained_observations(game))
        game = self.saved_replay(game, label=mode + "-search-pending")
        self.choose(game, "D", search_cards=[])
        expected = () if mode == "legacy" else ("C", "D")
        retained = self.retained_observations(game)
        self.assertEqual(expected, tuple(item.event_facts["player"] for item in retained))
        for _ in range(2):
            self.outcome(game, "A", "semantic.search")
            self.assertFalse(any(item.context.get("event") == "library.searched" for item in game.state.stack))
            self.choose(game, "A", search_cards=[])
        initial_life = game.state.players["A"].life
        initial_hand = len(game.state.players["A"].zones["hand"])
        if mode == "legacy":
            self.assertFalse(any(item.context.get("event") == "library.searched" for item in game.state.stack))
        else:
            decision = game.state.pending_decision
            self.assertEqual(("trigger.order", ["A"]), (decision.kind, decision.actors))
            game = self.saved_replay(game, label=mode + "-order-pending")
            refs = [row["id"] for row in self.context(game, "A")["triggers"]]
            self.assertEqual(2, len(set(refs)))
            result = game.act("pilot:A", {"action_id": "order", "triggers": refs})
            self.assertTrue(result.ok, result.summary)
            triggers = [item for item in game.state.stack if item.context.get("event") == "library.searched"]
            self.assertEqual({"C", "D"}, {item.context["player"] for item in triggers})
            self.assertEqual(2, len(triggers))
            for index in range(2):
                start = len(game.state.events)
                self.resolve_top(game)
                commits = [event.code for event in game.state.events[start:]
                           if event.code in {"effect.life", "card.draw.private"}]
                self.assertEqual(["effect.life", "card.draw.private"], commits)
                self.assertEqual(initial_life + (index + 1 if mode == "gain" else 0), game.state.players["A"].life)
                self.assertEqual(initial_hand + index + 1, len(game.state.players["A"].zones["hand"]))
        self.assertEqual(initial_hand + (0 if mode == "legacy" else 2), len(game.state.players["A"].zones["hand"]))
        self.saved_replay(game, label=mode + "-finished")

    def test_archivist_distinct_opponent_searches_gain_then_draw_after_resolution(self):
        self.committed_search_round("gain")

    def test_archivist_life_prohibition_still_draws_for_each_committed_search(self):
        self.committed_search_round("prohibition")

    def test_archivist_legacy_unmarked_compensation_searches_do_not_emit_new_occurrences(self):
        self.committed_search_round("legacy")

    def test_archivist_exact_binding_and_changed_order_or_capability_fail_closed(self):
        from dataclasses import replace
        from unittest.mock import patch

        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.oracle_ir import compile_oracle_card, register_generated_programs
        from quorune.rules.capabilities import CapabilityRegistry, DEFAULT_CAPABILITY_REGISTRY
        from quorune.rules.opponent_library_search import (
            OPPONENT_SEARCH_LIFE_DRAW_CAPABILITY, opponent_library_search_runtime_dependencies,
        )
        from quorune.semantics import SemanticRegistry

        record = self.db.lookup("Archivist of Oghma", fuzzy=False)
        profile = "commander_review"
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=profile)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        registry = SemanticRegistry()
        register_generated_programs(self.db, registry, (record,), capability_registry=self.registry,
                                    capability_profile=profile, promote_exact_runtime_handlers=True,
                                    promote_exact_trigger_programs=True, promote_exact_effect_programs=True,
                                    promote_exact_capability_declarations=True)
        program = registry.card_program_for_oracle(record.oracle_id)
        binding = bind_card_program_runtime(program, capability_registry=self.registry, profile=profile)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        trigger, = (value for value in registry.programs_for_oracle(record.oracle_id)
                    if OPPONENT_SEARCH_LIFE_DRAW_CAPABILITY in value.capability_dependencies)
        for effects in (tuple(reversed(trigger.effects)), (
            {**trigger.effects[0], "delta": True}, trigger.effects[1],
        )):
            with self.assertRaisesRegex(ValueError, "original own-library event and result"):
                opponent_library_search_runtime_dependencies(replace(trigger, effects=effects))
        raw = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] != OPPONENT_SEARCH_LIFE_DRAW_CAPABILITY]
        withdrawn = CapabilityRegistry(raw)
        withdrawn.mark_evidence_verified(self.registry.evidence_fingerprint)
        blocked = compile_oracle_card(record, capability_registry=withdrawn, capability_profile=profile)
        self.assertTrue(blocked.material_residuals)
        with patch("quorune.compiler.opponent_library_search_templates.opponent_library_search_binding_spec", return_value=None):
            omitted = compile_oracle_card(record, capability_registry=self.registry, capability_profile=profile)
        self.assertTrue(omitted.material_residuals)
