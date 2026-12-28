from __future__ import annotations

from dataclasses import replace
import json
import unittest
from unittest.mock import patch

import scenario_protocol_fixture as scenario
from inherited_composition_fixture import SelectedCatalogFixture
from quorune.record import authoritative_state_hash
from common import (
    add_fixture_permanent,
    make_rules_fixture_session,
    prepare_fixture_main_phase,
    resolve_pinned_card_db,
)
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.continuous_effect_state import commit_continuous_effect
from quorune.deck import DeckDefinition, DeckEntry
from quorune.declaration_rule_effects import continuous_journal_effect_from_dict
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.rules.combat_damage_counters_mill import (
    COMBAT_DAMAGE_COUNTERS_MILL_CAPABILITY,
    COMBAT_DAMAGE_COUNTERS_MILL_HANDLER,
    CombatDamageCountersMillHandler,
    CombatDamageCountersMillPlan,
    combat_damage_counters_mill_descriptor,
    plan_combat_damage_counters_mill,
)
from quorune.rules.entry_basic_land_sacrifice import (
    ENTRY_LAND_SACRIFICE_CAPABILITY,
    ENTRY_LAND_SACRIFICE_HANDLER,
    EntryBasicLandSacrificeChoice,
    EntryBasicLandSacrificeHandler,
    entry_basic_land_sacrifice_descriptor,
    entry_basic_land_sacrifice_options,
)
from quorune.rules.turn_controlled_graveyard_exile_return import (
    COSMIC_INTERVENTION_RETURN_FIELD,
    ResolvedTurnControlledGraveyardExileReturn,
    collect_turn_controlled_graveyard_exile_return_effects,
    turn_controlled_graveyard_exile_return_effect,
)
from quorune.semantic_runtime import zone_replacements as sr_zone_replacements
from quorune.semantic_runtime.zone_replacement_model import ZoneChangeSubjectSnapshot
from quorune.semantics import SemanticRegistry
from quorune.zone_trigger_events import ZoneTransitionKind
from native_database_fixture import native_database_teardown
from capability_registry_support import (
    build_cap_entry,
    build_registry_from_entries,
    registry_excluding_caps,
)
from tests.engine_card_fixture_support import place_zone_card


PINNED_DB = resolve_pinned_card_db()
UNTAPPED_LANDS = (
    ("Soldevi Excavations", "5baa7abe-5bdf-40ce-9a83-a93b7cae71a3", "Island", "U"),
    ("Balduvian Trading Post", "7647940e-c99c-401c-ad1d-9ec730f66b6f", "Mountain", "R"),
)


def _registry_without(*cap_ids: str) -> CapabilityRegistry:
    return registry_excluding_caps(*cap_ids)


def _extended_registry_with(cap_id: str, *, official_rules: list[str], dependencies: list[str]) -> CapabilityRegistry:
    entry = build_cap_entry(
        cap_id=cap_id,
        official_rules=official_rules,
        dependencies=dependencies,
        required_evidence=["positive", "negative", "privacy", "replay"],
        summary="Proposed capability for isolated Wave 5 verification.",
        inputs=["typed replacement inputs"],
        outputs=["typed replacement output"],
        exclusions=["unrepresented variants"],
        implementation_components=["quorune.rules"],
        dependency_fail_closed_rationale="Fails closed when unregistered or downgraded.",
        implementation_mutation_rationale="Mutation of subtype/origin/combat guards fails closed.",
        positive_tests=["test_repl5_entry_basic_land_sacrifice_cluster"],
        negative_tests=["test_repl5_entry_basic_land_sacrifice_cluster"],
        interaction_tests=["test_repl5_entry_basic_land_sacrifice_cluster"],
        multiplayer_tests=["test_repl5_entry_basic_land_sacrifice_cluster"],
        privacy_tests=["test_repl5_entry_basic_land_sacrifice_cluster"],
        replay_tests=["test_repl5_entry_basic_land_sacrifice_cluster"],
    )
    return build_registry_from_entries([entry], replace_existing=False, evidence_fingerprint="0" * 64)


class ReplacementFamilyWave5Tests(SelectedCatalogFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.deck = DeckDefinition(
            "Replacement Family Wave 5 Deck",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 39),
            ],
            ["Isamaru, Hound of Konda"],
        )
        cls.default_caps = load_default_capability_registry()
        cls.registry = cls.default_caps
        cls.prepared = {}

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _session(self, seed: int):
        return make_rules_fixture_session(
            self.db, self.deck, self.deck, seed=seed, players=2,
            prepared_rules_by_players=self.prepared,
        )

    def _deny(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def _activation(self, game, seat, source, *, mana=False):
        self.priority(game, seat)
        actions = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")
                  and bool(row.get("mana_ability")) == mana]
        return offer

    def test_untapped_subtype_entry_requires_exact_original_and_closed_selection(self):
        from quorune.semantic_runtime.context import SemanticNodeError
        from test_controller_creature_keyword_absence import register_card

        self.use_selected_catalog()
        for name, oid, subtype, color in UNTAPPED_LANDS:
            with self.subTest(name=name):
                record = self.db.lookup(name, fuzzy=False)
                self.assertEqual((oid, "Land"), (record.oracle_id, record.type_line))
                self.assertFalse(record.faces)
                self.assertEqual(1 if color == "U" else 2, len(list(self.db.rulings(record))))
                ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                entry, mana, activation = ir.faces[0].nodes
                self.assertEqual(record.oracle_text.splitlines(),
                                 [record.oracle_text[n.span.start:n.span.end] for n in (entry, mana, activation)])
                self.assertTrue(all(n.lowerable and n.exact for n in (entry, mana, activation)))
                self.assertEqual(("replacement_effect", "mana_ability", "activated_ability"),
                                 (entry.kind, mana.kind, activation.kind))
                descriptor, = entry.handlers
                self.assertEqual(subtype.casefold(), descriptor["subtype"])
                self.assertIs(descriptor["requires_untapped"], True)
                bound, _ = register_card(self.db, self.registry, name)
                self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
                self.assertEqual("capability_closed", bound["trust_basis"])
                self.assert_requires_capability(oid, ENTRY_LAND_SACRIFICE_CAPABILITY)
                for unsupported in ("a tapped " + subtype, "an untapped Desert", "two untapped lands"):
                    changed = replace(record, oracle_text=record.oracle_text.replace("an untapped " + subtype, unsupported))
                    self.assertNotEqual("exact", compile_oracle_card(
                        changed, capability_registry=self.registry, capability_profile="commander_review").status)
                for invalid in (1, False, "true", None):
                    with self.assertRaises(SemanticNodeError):
                        EntryBasicLandSacrificeHandler().validate({**descriptor, "requires_untapped": invalid})
                    with self.assertRaises(ValueError):
                        EntryBasicLandSacrificeChoice.from_dict(dict(
                            object_id="land", ref="land", incarnation="land-1", actor="A",
                            subtype=subtype.casefold(), requires_untapped=invalid))

    def test_land_play_sacrifices_only_the_untapped_matching_land_or_redirects_entry(self):
        self.use_selected_catalog()
        for name, _, subtype, color in UNTAPPED_LANDS:
            for mode in ("forced", "choose", "absent"):
                with self.subTest(name=name, mode=mode):
                    game = self.session(6141219)
                    game.state.config.semantic_policy = "trusted_only"
                    land = self.add(game.engine, name, zone="hand", ref="incoming-land")
                    paid = self.add(game.engine, "Volcanic Island", ref="eligible-dual")
                    paid.tapped = mode == "absent"
                    alternate = self.add(game.engine, subtype, ref="eligible-basic") if mode == "choose" else None
                    tapped = self.add(game.engine, subtype, ref="tapped-basic")
                    tapped.tapped = True
                    wrong = self.add(game.engine, "Mountain" if color == "U" else "Island", ref="wrong-basic")
                    other = self.add(game.engine, subtype, seat="B", ref="other-seat")
                    phased = self.add(game.engine, subtype, ref="phased-land")
                    phased.phased_out = True
                    scenario.prepare_checkpoint(self, game, land)
                    play = {"action_id": f"play-land:{land.ref}"}
                    self._deny(game, "B", play)
                    scenario.accepted_action(self, game.act, "pilot:A", play)
                    if alternate is not None:
                        self.assertEqual("replacement.order", game.state.pending_decision.kind)
                        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                        self.assertEqual(2, len(options))
                        sacrifice, = [row for row in options if paid.ref in row["label"]]
                        self.assertTrue(any(alternate.ref in row["label"] for row in options))
                        self.assertFalse(any(row.get("decline") or "Decline" in row["label"] for row in options))
                        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
                        self.assertEqual("hand", game.state.cards[land.object_id].zone)
                        self.assertEqual("battlefield", game.state.cards[paid.object_id].zone)
                        command = {"action_id": "choose", "replacement": sacrifice["id"]}
                        self._deny(game, "B", command)
                        self._deny(game, "A", {**command, "replacement": sacrifice["id"].rsplit(":", 2)[0] + ":decline"})
                        self._deny(game, "A", {**command, "replacement": "decline:" + sacrifice["id"]})
                        self._deny(game, "A", {**command, "replacement": "stale-selection"})
                        game = self.replay(game, load=True)
                        scenario.accepted_action(self, game.act, "pilot:A", command)
                        self.assertEqual("battlefield", game.state.cards[alternate.object_id].zone)
                    self.assertEqual("graveyard" if mode == "absent" else "battlefield", game.state.cards[land.object_id].zone)
                    self.assertEqual("battlefield" if mode == "absent" else "graveyard", game.state.cards[paid.object_id].zone)
                    for untouched in (wrong, other, tapped, phased):
                        self.assertEqual("battlefield", game.state.cards[untouched.object_id].zone)
                    if mode != "absent":
                        entered = game.state.cards[land.object_id]
                        self.assertFalse(entered.tapped)
                        action = self._activation(game, "A", entered, mana=True)
                        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action["id"]})
                        self.assertTrue(game.state.cards[land.object_id].tapped)
                        self.assertEqual({"C": 1, color: 1}, {k: v for k, v in game.state.players["A"].mana_pool.items() if v})
                    self.replay(game, load=True)

    def test_atlas_putting_a_land_into_play_still_needs_the_sacrifice(self):
        self.use_selected_catalog()
        for name, _, subtype, _ in UNTAPPED_LANDS:
            with self.subTest(name=name):
                game = self.session(6141224)
                atlas = self.add(game.engine, "Walking Atlas")
                atlas.acquired_control_turn_count = -1
                land = self.add(game.engine, name, zone="hand", ref="private-entrant")
                paid = self.add(game.engine, subtype, ref="atlas-payment")
                alternate = self.add(game.engine, subtype, ref="atlas-alternate")
                scenario.prepare_checkpoint(self, game, land, atlas)
                offer = self._activation(game, "A", atlas)
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": offer["id"], "pay": "auto"})
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.assertNotIn(land.ref, json.dumps(game.packet("pilot:B", full=True)))
                choose_land = {"action_id": "choose", "card": land.ref}
                self._deny(game, "B", choose_land)
                scenario.accepted_action(self, game.act, "pilot:A", choose_land)
                self.assertEqual("replacement.order", self.resolve(game).kind)
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                self.assertEqual(2, len(options))
                self.assertFalse(any(row.get("decline") or "Decline" in row["label"] for row in options))
                pay, = [row for row in options if paid.ref in row["label"]]
                self.assertEqual("battlefield", game.state.cards[paid.object_id].zone)
                self.assertEqual("hand", game.state.cards[land.object_id].zone)
                game = self.replay(game, load=True)
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "replacement": pay["id"]})
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[paid.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[alternate.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[land.object_id].zone)
                self.assertFalse(any(event.code == "land.play" for event in game.state.events))
                self.replay(game, load=True)

    def test_entry_prepares_a_creature_land_before_arrival_and_rechecks_tap_and_incarnation(self):
        from quorune.errors import GameRuleError
        from quorune.rules.entry_basic_land_sacrifice import paid_sacrifice_selection
        from quorune.semantic_runtime.entry_cost_preparation import expand_entry_land_sacrifices

        self.use_selected_catalog()
        for name, _, subtype, _ in UNTAPPED_LANDS:
            with self.subTest(name=name):
                game = self.session(6141220)
                host = game.engine
                land = self.add(host, name, zone="graveyard")
                omen = self.add(host, "Prismatic Omen")
                arbor = self.add(host, "Dryad Arbor")
                scenario.prepare_checkpoint(self, game, land, omen)
                changes = ((land.object_id, "battlefield"),)
                snapshot = sr_zone_replacements.capture_zone_change_replacement_snapshot(host, changes)
                effect, = [e for e in snapshot.effects if arbor.ref in (e.label or "")]
                prepared = sr_zone_replacements._prepare_zone_change_snapshot(snapshot, host=host)
                self.assertEqual(effect.effect_id, prepared[land.object_id].journal[0].effect_id)
                choice = paid_sacrifice_selection(prepared[land.object_id].event)
                self.assertEqual((arbor.object_id, subtype.casefold(), True),
                                 (choice.object_id, choice.subtype, choice.requires_untapped))
                self.assertEqual(choice, EntryBasicLandSacrificeChoice.from_dict(choice.to_dict()))
                legacy = replace(choice, requires_untapped=False)
                self.assertNotIn("requires_untapped", legacy.to_dict())

                def expand():
                    return expand_entry_land_sacrifices(
                        host, changes, prepared, {land.object_id: ZoneTransitionKind.ORDINARY}, error_type=GameRuleError)

                ordered, _, kinds = expand()
                self.assertEqual(((arbor.object_id, "graveyard"), *changes), ordered)
                self.assertIs(ZoneTransitionKind.SACRIFICE, kinds[arbor.object_id])
                arbor.tapped = True
                self.assertIs(arbor, legacy.current_card(host))
                with self.assertRaises(GameRuleError):
                    expand()
                arbor.tapped = False
                host.move_card(arbor.object_id, "graveyard", reason="leave before payment")
                host.move_card(arbor.object_id, "battlefield", reason="new incarnation")
                with self.assertRaises(GameRuleError):
                    expand()
                self.assertEqual("graveyard", game.state.cards[land.object_id].zone)

    def test_simultaneous_entrants_reserve_a_shared_dual_once_and_redirect_the_unpaid_land(self):
        from quorune.replacement import ReplacementChoiceRequired

        self.use_selected_catalog()
        for first in (0, 1):
            with self.subTest(first=first):
                game = self.session(6141228 + first)
                lands = [self.add(game.engine, row[0], zone="graveyard", ref=f"enter-{i}")
                         for i, row in enumerate(UNTAPPED_LANDS)]
                dual = self.add(game.engine, "Volcanic Island", ref="shared-dual")
                scenario.prepare_checkpoint(self, game, *lands)
                changes = tuple((land.object_id, "battlefield") for land in lands)
                snapshot = sr_zone_replacements.capture_zone_change_replacement_snapshot(game.engine, changes)
                with self.assertRaises(ReplacementChoiceRequired) as needed:
                    sr_zone_replacements._prepare_zone_change_snapshot(snapshot, host=game.engine)
                pending = needed.exception.pending
                self.assertEqual(2, len(pending.event_order_options))
                choices = {choice.event.payload["object_ref"]: (event_id, choice)
                           for event_id, choice in pending.event_choices}
                winner, other = lands[first], lands[1 - first]
                event_id, choice = choices[winner.ref]
                payment, = choice.options
                self.assertIn(dual.ref, payment)
                self.assertFalse(choice.optional_options)
                unavailable, = [effect.effect_id for effect in snapshot.effects
                                if effect.source_id == winner.ref and effect.effect_id.endswith(":unavailable")]
                with self.assertRaisesRegex(ValueError, "stale or unavailable"):
                    sr_zone_replacements._prepare_zone_change_snapshot(
                        snapshot, host=game.engine, selections=({"event_id": event_id, "effect_id": unavailable},),
                    )
                prepared = sr_zone_replacements._prepare_zone_change_snapshot(
                    snapshot, host=game.engine, selections=({"event_id": event_id, "effect_id": payment},),
                )
                self.assertEqual("battlefield", prepared[winner.object_id].event.payload["destination"])
                self.assertEqual(dual.object_id, prepared[winner.object_id].entry_basic_land_sacrifice.object_id)
                self.assertEqual("graveyard", prepared[other.object_id].event.payload["destination"])
                self.assertIsNone(prepared[other.object_id].entry_basic_land_sacrifice)
                self.assertEqual("battlefield", game.state.cards[dual.object_id].zone)

                # A land already leaving in the original batch cannot be used as a payment.
                leaving = ((winner.object_id, "battlefield"), (dual.object_id, "hand"))
                snapshot = sr_zone_replacements.capture_zone_change_replacement_snapshot(game.engine, leaving)
                prepared = sr_zone_replacements._prepare_zone_change_snapshot(snapshot, host=game.engine)
                self.assertEqual("graveyard", prepared[winner.object_id].event.payload["destination"])
                self.assertIsNone(prepared[winner.object_id].entry_basic_land_sacrifice)
                self.assertEqual("hand", prepared[dual.object_id].event.payload["destination"])

                # If another payment remains, the second entry must use it instead of redirecting.
                basic = self.add(game.engine, UNTAPPED_LANDS[1 - first][2], ref="remaining-payment")
                snapshot = sr_zone_replacements.capture_zone_change_replacement_snapshot(game.engine, changes)
                prepared = sr_zone_replacements._prepare_zone_change_snapshot(
                    snapshot, host=game.engine, selections=({"event_id": event_id, "effect_id": payment},),
                )
                self.assertEqual(dual.object_id, prepared[winner.object_id].entry_basic_land_sacrifice.object_id)
                self.assertEqual(basic.object_id, prepared[other.object_id].entry_basic_land_sacrifice.object_id)

    def test_same_type_bonus_offers_both_outputs_of_the_mana_ability(self):
        from quorune.choice_forms import build_action_form
        from quorune.fixed_mana_abilities import FixedManaMode
        from quorune.triggered_mana_model import TRIGGERED_MANA_OPTION_FIELD, TriggeredManaOption

        self.use_selected_catalog()
        for name, _, _, color in UNTAPPED_LANDS:
            with self.subTest(name=name):
                game = self.session(6141221)
                land = self.add(game.engine, name)
                flare = self.add(game.engine, "Mana Flare", seat="B")
                scenario.prepare_checkpoint(self, game, land, flare)
                offer = self._activation(game, "A", land, mana=True)
                field, = [field for field in build_action_form(offer, decision_kind="priority", context={})["fields"]
                          if field["name"] == TRIGGERED_MANA_OPTION_FIELD]
                base = FixedManaMode.from_bundle({"C": 1, color: 1})
                choices = {k: TriggeredManaOption(base, (FixedManaMode.from_bundle({k: 1}),)).encode()
                           for k in ("C", color)}
                self.assertEqual(set(choices.values()), {row["value"] for row in field["options"]})
                command = {"action_id": offer["id"], TRIGGERED_MANA_OPTION_FIELD: choices[color]}
                self._deny(game, "B", command)
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual({"C": 1, color: 2}, {k: v for k, v in game.state.players["A"].mana_pool.items() if v})
                self.replay(game, load=True)

    def test_paid_scry_keeps_private_top_or_moves_it_to_bottom(self):
        self.use_selected_catalog()
        for bottom in (False, True):
            with self.subTest(bottom=bottom):
                game = self.session(6141222)
                land = self.add(game.engine, "Soldevi Excavations")
                scenario.prepare_checkpoint(self, game, land, mana={"C": 1})
                offer = self._activation(game, "A", land)
                command = {"action_id": offer["id"], "pay": "manual", "payment": {"C": 1}}
                self._deny(game, "A", {**command, "payment": {}})
                before = list(game.state.players["A"].zones["library"])
                ref = game.state.cards[before[-1]].ref
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertTrue(game.state.cards[land.object_id].tapped)
                self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))
                decision = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                choose, = [row for row in decision.payload_by_actor["A"]["legal_actions"] if row["id"] == "choose"]
                self.assertEqual([ref], choose["choice_schema"]["legal_refs"])
                self.assertNotIn(ref, json.dumps(game.packet("pilot:B", full=True)))
                answer = {"action_id": "choose", "cards": {"top": [] if bottom else [ref],
                                                            "bottom": [ref] if bottom else []}}
                self._deny(game, "B", answer)
                game = self.replay(game, load=True)
                scenario.accepted_action(self, game.act, "pilot:A", answer)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before[-1:] + before[:-1] if bottom else before, game.state.players["A"].zones["library"])
                self.replay(game, load=True)

    def test_post_pays_one_and_taps_for_damage_only_to_a_still_attacking_target(self):
        self.use_selected_catalog()
        for removed in (False, True):
            with self.subTest(removed=removed):
                game = self.session(6141223)
                post = self.add(game.engine, "Balduvian Trading Post", seat="B")
                price = self.add(game.engine, "Plains", seat="B")
                self.add(game.engine, "Island", seat="A")
                bear = self.add(game.engine, "Grizzly Bears", ref="attacking-bear")
                bear.acquired_control_turn_count = -1
                idle = self.add(game.engine, "Grizzly Bears", ref="idle-bear")
                bounce = self.add(game.engine, "Unsummon", zone="hand")
                scenario.prepare_checkpoint(self, game, post, bounce)
                self.attack(game, [(bear, "B")])
                offer = self._activation(game, "B", post)
                command = {"action_id": offer["id"], "targets": [bear.ref], "pay": "auto"}
                self._deny(game, "B", {**command, "targets": [idle.ref]})
                self._deny(game, "A", command)
                scenario.accepted_action(self, game.act, "pilot:B", command)
                self.assertTrue(game.state.cards[post.object_id].tapped)
                self.assertTrue(game.state.cards[price.object_id].tapped)
                self.assertEqual(0, game.state.cards[bear.object_id].marked_damage)
                if removed:
                    self.cast_for(game, "A", bounce, [bear.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[bear.object_id].zone)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(0 if removed else 1, game.state.cards[bear.object_id].marked_damage)
                self.assertEqual(0, game.state.cards[idle.object_id].marked_damage)
                self.replay(game, load=True)

    def _add_card(self, session, name: str, *, seat: str, zone: str, ref: str) -> CardInstance:
        engine = session.engine
        record = self.db.lookup(name)
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        return place_zone_card(engine.state, card, seat=seat, strict=True)

    # ------------------------------------------------------------------
    # 1. Kjeldoran Outpost / Heart of Yavimaya / Lake of the Dead
    # ------------------------------------------------------------------
    def test_repl5_entry_basic_land_sacrifice_cluster(self) -> None:
        ext_caps = _extended_registry_with(
            ENTRY_LAND_SACRIFICE_CAPABILITY,
            official_rules=["118.11", "614.1c", "614.12", "616.1", "701.17a"],
            dependencies=["zone.change.destination_replacement"],
        )
        # Registered default registry includes handler & compiles all 3 exact; stripped fails closed.
        default_reg = sr_zone_replacements.default_zone_change_replacement_registry()
        self.assertTrue(
            any(row["handler_id"] == ENTRY_LAND_SACRIFICE_HANDLER for row in default_reg.inventory())
        )
        stripped_caps = _registry_without(ENTRY_LAND_SACRIFICE_CAPABILITY)
        with patch.object(sr_zone_replacements, "load_default_capability_registry", return_value=stripped_caps):
            sr_zone_replacements.default_zone_change_replacement_registry.cache_clear()
            try:
                stripped_reg = sr_zone_replacements.default_zone_change_replacement_registry()
                self.assertFalse(
                    any(row["handler_id"] == ENTRY_LAND_SACRIFICE_HANDLER for row in stripped_reg.inventory())
                )
            finally:
                sr_zone_replacements.default_zone_change_replacement_registry.cache_clear()
        for name in ("Kjeldoran Outpost", "Heart of Yavimaya", "Lake of the Dead"):
            rec = self.db.lookup(name)
            self.assertEqual(
                "exact",
                compile_oracle_card(rec, capability_registry=self.default_caps, capability_profile="commander_review").status,
                name,
            )
            self.assertNotEqual(
                "exact",
                compile_oracle_card(rec, capability_registry=stripped_caps, capability_profile="commander_review").status,
                name,
            )

        # Extended registry compiles ALL 3 exact & binds strictly.
        with patch.object(sr_zone_replacements, "load_default_capability_registry", return_value=ext_caps):
            sr_zone_replacements.default_zone_change_replacement_registry.cache_clear()
            try:
                ext_reg = sr_zone_replacements.default_zone_change_replacement_registry()
                self.assertTrue(
                    any(row["handler_id"] == ENTRY_LAND_SACRIFICE_HANDLER for row in ext_reg.inventory())
                )
                for name in ("Kjeldoran Outpost", "Heart of Yavimaya", "Lake of the Dead"):
                    rec = self.db.lookup(name)
                    ir = compile_oracle_card(rec, capability_registry=ext_caps, capability_profile="commander_review")
                    self.assertEqual("exact", ir.status, (name, ir.material_residuals))
                    prog = compile_best_available_card_program(
                        self.db, rec,
                        semantic_registry=SemanticRegistry(),
                        capability_registry=ext_caps,
                        capability_profile="commander_review",
                    )
                    bound = bind_card_program_runtime(prog, capability_registry=ext_caps, profile="commander_review")
                    self.assertTrue(bound["strict_capability_ready"], (name, bound.get("blockers")))
            finally:
                sr_zone_replacements.default_zone_change_replacement_registry.cache_clear()

        # Live option filtering check for Kjeldoran Outpost (Plains only, exclude phased-out & opponent).
        session = self._session(85101)
        engine = session.engine
        outpost = self._add_card(session, "Kjeldoran Outpost", seat="A", zone="hand", ref="ko_src")
        plains_ok = add_fixture_permanent(engine, self.db, seat="A", name="Plains", ref="ko_p_ok")
        plains_phased = add_fixture_permanent(engine, self.db, seat="A", name="Plains", ref="ko_p_ph")
        plains_phased.phased_out = True
        add_fixture_permanent(engine, self.db, seat="A", name="Forest", ref="ko_f_no")
        add_fixture_permanent(engine, self.db, seat="B", name="Plains", ref="ko_p_opp")
        subject = ZoneChangeSubjectSnapshot(
            object_id=outpost.object_id, object_ref=outpost.ref, logical_object_id=outpost.logical_object_id,
            owner="A", controller="A", origin="hand", destination="battlefield",
            destination_controller="A", entry_face_id="front", object_types=("land",),
            is_card_object=True, transition_kind=ZoneTransitionKind.ORDINARY,
        )
        opts = entry_basic_land_sacrifice_options(engine, subject, subtype="plains", component_id="c1")
        self.assertEqual(1, len(opts))
        self.assertIn(plains_ok.ref, opts[0].label)
        self.assertFalse(opts[0].optional)
        plains_ok.phased_out = True
        impossible, = entry_basic_land_sacrifice_options(engine, subject, subtype="plains", component_id="c1")
        plains_ok.phased_out = False
        self.assertFalse(impossible.optional)
        self.assertTrue(any(
            getattr(op, "field", None) == "destination" and getattr(op, "value", None) == "graveyard"
            for op in impossible.operations
        ))

        # Validation & closed fields.
        with self.assertRaises(ValueError):
            entry_basic_land_sacrifice_descriptor("waste")
        choice = EntryBasicLandSacrificeChoice(plains_ok.object_id, plains_ok.ref, plains_ok.logical_object_id, "A", "plains")
        self.assertEqual(choice, EntryBasicLandSacrificeChoice.from_dict(choice.to_dict()))
        with self.assertRaises(ValueError):
            EntryBasicLandSacrificeChoice.from_dict({**choice.to_dict(), "subtype": "desert"})
        handler = EntryBasicLandSacrificeHandler()
        good = entry_basic_land_sacrifice_descriptor("swamp")
        self.assertEqual("swamp", handler.validate(good))
        for bad in ({**good, "subtype": "cave"}, {**good, "extra": True}, {**good, "schema_version": True}):
            with self.assertRaises(Exception):
                handler.validate(bad)

        altered = replace(
            self.db.lookup("Kjeldoran Outpost"),
            oracle_id="00000000-0000-4000-8000-000000850101",
            name="Altered Outpost",
            oracle_text=(
                "If this land would enter, sacrifice a Desert instead. "
                "If you do, put this land onto the battlefield. If you don't, put it into its owner's graveyard.\n"
                "{T}: Add {W}."
            ),
        )
        self.assertNotEqual(
            "exact",
            compile_oracle_card(altered, capability_registry=ext_caps, capability_profile="commander_review").status,
        )

    # ------------------------------------------------------------------
    # 2. Cosmic Intervention (P1)
    # ------------------------------------------------------------------
    def test_repl5_cosmic_intervention_shield_round_trip_and_live_exile(self) -> None:
        shield = ResolvedTurnControlledGraveyardExileReturn("CI1", "ci_spell", "A", 3)
        self.assertEqual(shield, continuous_journal_effect_from_dict(shield.to_dict()))
        with self.assertRaises(Exception):
            ResolvedTurnControlledGraveyardExileReturn.from_dict({**shield.to_dict(), "extra": True})

        def _subj(*, origin: str, dest: str, controller: str, owner: str, ref: str):
            return ZoneChangeSubjectSnapshot(
                object_id=f"fixture:{ref}", object_ref=ref, logical_object_id=f"fixture:{ref}@0",
                owner=owner, controller=controller, origin=origin, destination=dest,
                destination_controller=owner, entry_face_id="front", object_types=("creature",),
                is_card_object=True, transition_kind=ZoneTransitionKind.ORDINARY,
            )

        # Controlled permanent stolen from B -> exiled with owner=B captured for delayed return!
        hit = turn_controlled_graveyard_exile_return_effect(
            shield, _subj(origin="battlefield", dest="graveyard", controller="A", owner="B", ref="s1"),
        )
        self.assertIsNotNone(hit)
        meta_op = next(op for op in hit.operations if getattr(op, "field", None) == COSMIC_INTERVENTION_RETURN_FIELD)
        self.assertEqual("B", meta_op.value["owner"])
        self.assertEqual("A", meta_op.value["controller"])

        # Opponent's permanent or discard from hand -> NOT replaced!
        self.assertIsNone(turn_controlled_graveyard_exile_return_effect(
            shield, _subj(origin="battlefield", dest="graveyard", controller="B", owner="B", ref="s2"),
        ))
        self.assertIsNone(turn_controlled_graveyard_exile_return_effect(
            shield, _subj(origin="hand", dest="graveyard", controller="A", owner="A", ref="s3"),
        ))

        # Live zone replacement integration under Cosmic Intervention shield.
        session = self._session(85102)
        engine = session.engine
        commit_continuous_effect(engine.state, ResolvedTurnControlledGraveyardExileReturn("CI2", "ci_spell", "A", 1))
        ally = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="ci_ally")
        opp = add_fixture_permanent(engine, self.db, seat="B", name="Grizzly Bears", ref="ci_opp")
        hand_card = self._add_card(session, "Grizzly Bears", seat="A", zone="hand", ref="ci_hand")
        prepare_fixture_main_phase(session, "A")

        self.assertEqual(1, len(collect_turn_controlled_graveyard_exile_return_effects(
            engine, (_subj(origin="battlefield", dest="graveyard", controller="A", owner="A", ref="chk"),),
        )))
        self.assertEqual("exile", engine.move_card(ally.object_id, "graveyard", reason="die", semantic_events=True).zone)
        self.assertEqual("graveyard", engine.move_card(opp.object_id, "graveyard", reason="opp die", semantic_events=True).zone)
        self.assertEqual("graveyard", engine.move_card(hand_card.object_id, "graveyard", reason="discard", semantic_events=True).zone)

    # ------------------------------------------------------------------
    # 3. Szadek, Lord of Secrets (P1)
    # ------------------------------------------------------------------
    def test_repl5_szadek_combat_damage_counters_mill_fail_closed_and_plan(self) -> None:
        ext_caps = _extended_registry_with(
            COMBAT_DAMAGE_COUNTERS_MILL_CAPABILITY,
            official_rules=["120.1", "122.1a", "614.1a", "614.6", "616.1", "701.13"],
            dependencies=["damage.replacement.order"],
        )
        record = self.db.lookup("Szadek, Lord of Secrets")
        self.assertEqual(
            "exact",
            compile_oracle_card(record, capability_registry=self.default_caps, capability_profile="commander_review").status,
        )
        stripped_caps = _registry_without(COMBAT_DAMAGE_COUNTERS_MILL_CAPABILITY)
        self.assertNotEqual(
            "exact",
            compile_oracle_card(record, capability_registry=stripped_caps, capability_profile="commander_review").status,
        )
        ir_ext = compile_oracle_card(record, capability_registry=ext_caps, capability_profile="commander_review")
        self.assertEqual("exact", ir_ext.status, ir_ext.material_residuals)

        plan = plan_combat_damage_counters_mill(
            source_ref="sz", damaged_player="B", damage_amount=5, is_combat=True, target_kind="player",
        )
        self.assertEqual(CombatDamageCountersMillPlan("sz", "B", 5, 5, 5), plan)
        self.assertIsNone(plan_combat_damage_counters_mill(
            source_ref="sz", damaged_player="B", damage_amount=5, is_combat=False, target_kind="player",
        ))
        self.assertIsNone(plan_combat_damage_counters_mill(
            source_ref="sz", damaged_player="B", damage_amount=5, is_combat=True, target_kind="permanent",
        ))
        self.assertIsNone(plan_combat_damage_counters_mill(
            source_ref="sz", damaged_player="B", damage_amount=0, is_combat=True, target_kind="player",
        ))
        with self.assertRaises(ValueError):
            CombatDamageCountersMillPlan("sz", "B", 5, 4, 5)

        handler = CombatDamageCountersMillHandler()
        good = combat_damage_counters_mill_descriptor()
        handler.validate(good)
        for bad in ({**good, "extra": 1}, {**good, "handler_id": COMBAT_DAMAGE_COUNTERS_MILL_HANDLER + ".bad"}):
            with self.assertRaises(Exception):
                handler.validate(bad)


if __name__ == "__main__":
    unittest.main()
