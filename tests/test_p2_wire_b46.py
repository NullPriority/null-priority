from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_b46 to p2_wire_specs/sb_3.json.
THIEVING_AMALGAM_CAPABILITY = 'trigger.manifest.thieving_amalgam_upkeep_and_nonowned_drain'
THIEVING_AMALGAM_CAPS = ('keyword_action.manifest.card', 'trigger.event.normalized_public_action', 'trigger.manifest.thieving_amalgam_upkeep_and_nonowned_drain', 'trigger.placement.apnap')
THUNDERCLOUD_SHAMAN_CAPABILITY = 'trigger.etb.giants_count_damage_nongiant_creatures'
THUNDERCLOUD_SHAMAN_CAPS = ('damage.result.replacement_order', 'trigger.etb.giants_count_damage_nongiant_creatures', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
THUNDERMANE_DRAGON_CAPABILITY = 'static.library_top.cast_power4_creature_haste_eot'
THUNDERMANE_DRAGON_CAPS = ('combat.attack.haste', 'library.visibility.top.static', 'static.library_top.cast_power4_creature_haste_eot')
TIMOTHAR_CAPABILITY = 'trigger.dies.vampire_optional_exile_linked_bat_token'
TIMOTHAR_CAPS = ('card.exile.public_graveyard', 'token.creation.fixed_definition', 'trigger.dies.vampire_optional_exile_linked_bat_token', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'zone.change.destination_replacement')
TRENZALORE_CLOCKTOWER_CAPABILITY = 'activation.clocktower.time_counter_mana_and_wheel'
TRENZALORE_CLOCKTOWER_CAPS = ('activation.clocktower.time_counter_mana_and_wheel', 'library.shuffle.fixed_controller', 'mana.activated.fixed_output', 'permanent.exile.effect')
UGINS_MASTERY_CAPABILITY = 'trigger.manifest.colorless_creature_cast_and_power6_turn_face_up'
UGINS_MASTERY_CAPS = ('keyword_action.manifest.card', 'permanent.face_up.effect', 'state_query.permanent.face_down_creature', 'trigger.event.face_down_entry', 'trigger.event.normalized_public_action', 'trigger.event.turn_face_up_actor', 'trigger.manifest.colorless_creature_cast_and_power6_turn_face_up', 'trigger.placement.apnap')
UKKIMA_CAPABILITY = 'trigger.ltb.source_power_damage_and_life_gain'
UKKIMA_CAPS = ('damage.result.replacement_order', 'trigger.event.normalized_public_action', 'trigger.ltb.source_power_damage_and_life_gain', 'trigger.placement.apnap')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_b46 import (
    CAZUR_NAME,
    FAMILY_CARDS,
    ManifestedPermanent,
    TrenzaloreClocktowerState,
    activate_clocktower_mana,
    activate_clocktower_wheel,
    can_cast_from_top_with_thundermane,
    cast_from_top_with_thundermane,
    copy_timothar_bat_token,
    exile_manifested_on_controller_leave,
    manifest_top_card,
    manifested_public_view,
    resolve_thieving_amalgam_death_trigger,
    resolve_thieving_amalgam_upkeep,
    resolve_thundercloud_shaman_etb,
    resolve_timothar_bat_combat_damage,
    resolve_timothar_vampire_dies,
    resolve_ugins_mastery_attack_trigger,
    resolve_ugins_mastery_cast_trigger,
    resolve_ukkima_ltb_trigger,
    resolve_ukkima_partner_with_etb,
    thundermane_top_library_view,
    turn_face_up_manifested,
    ukkima_can_be_blocked,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Thieving Amalgam",
        THIEVING_AMALGAM_CAPABILITY,
        tuple(c for c in THIEVING_AMALGAM_CAPS if c != THIEVING_AMALGAM_CAPABILITY),
    ),
    (
        "Thundercloud Shaman",
        THUNDERCLOUD_SHAMAN_CAPABILITY,
        tuple(c for c in THUNDERCLOUD_SHAMAN_CAPS if c != THUNDERCLOUD_SHAMAN_CAPABILITY),
    ),
    (
        "Thundermane Dragon",
        THUNDERMANE_DRAGON_CAPABILITY,
        tuple(c for c in THUNDERMANE_DRAGON_CAPS if c != THUNDERMANE_DRAGON_CAPABILITY),
    ),
    (
        "Timothar, Baron of Bats",
        TIMOTHAR_CAPABILITY,
        tuple(c for c in TIMOTHAR_CAPS if c != TIMOTHAR_CAPABILITY),
    ),
    (
        "Trenzalore Clocktower",
        TRENZALORE_CLOCKTOWER_CAPABILITY,
        tuple(c for c in TRENZALORE_CLOCKTOWER_CAPS if c != TRENZALORE_CLOCKTOWER_CAPABILITY),
    ),
    (
        "Ugin's Mastery",
        UGINS_MASTERY_CAPABILITY,
        tuple(c for c in UGINS_MASTERY_CAPS if c != UGINS_MASTERY_CAPABILITY),
    ),
    (
        "Ukkima, Stalking Shadow",
        UKKIMA_CAPABILITY,
        tuple(c for c in UKKIMA_CAPS if c != UKKIMA_CAPABILITY),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps in _WIRED_CAP_SPECS:
        if cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": ["603.2", "608.2", "701.34"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_b46",
                    "quorune.rules.p2_b46",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-b46 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-b46 clause"],
                    "outputs": ["exact non-lowerable OracleNode gated on capability closure"],
                    "exclusions": ["non-matching oracle text or untrusted capability"],
                },
                "required_evidence": [
                    "positive",
                    "negative",
                    "interaction",
                    "multiplayer",
                    "privacy",
                    "replay",
                ],
                "positive_tests": ["test_p2_wire_b46_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_b46_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_b46_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_b46_ruling_thieving_amalgam_and_timothar"],
                "privacy_tests": ["test_p2_wire_b46_ruling_manifest_and_top_library_privacy"],
                "replay_tests": ["test_p2_wire_b46_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_b46.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    removed = {cap_id}
    changed = True
    while changed:
        changed = False
        for entry in raw["capabilities"]:
            if entry["id"] not in removed and removed.intersection(entry.get("dependencies", ())):
                removed.add(entry["id"])
                changed = True
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] not in removed]
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireB46CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_b46_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_b46"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS))

    def test_p2_wire_b46_all_cards_exact_with_caps(self) -> None:
        for card_name in FAMILY_CARDS:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertEqual(ir.status, "exact")
                self.assertEqual(ir.material_residuals, ())
                programs = generated_programs(
                    self.db,
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertIsInstance(programs, list)
                for prog in programs:
                    self.assertTrue(prog.key)
                    self.assertTrue(prog.label)
                    self.assertTrue(prog.oracle_id)
                    self.assertTrue(prog.ability_id)
                    self.assertTrue(prog.active_zone)
                    self.assertTrue(prog.event)
                for face in ir.faces:
                    for node in face.nodes:
                        self.assertTrue(node.exact)
                        self.assertEqual(
                            node.capability_dependencies,
                            tuple(sorted(node.capability_dependencies)),
                        )

    def test_p2_wire_b46_preserves_already_exact_nodes(self) -> None:
        dragon_ir = compile_oracle_card(
            self.db.lookup("Thundermane Dragon"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        d0, d1, d2 = dragon_ir.faces[0].nodes
        self.assertEqual(d0.template_id, "printed-keyword-list-v1")
        self.assertTrue(d0.lowerable)
        self.assertEqual(d1.template_id, "look-at-own-library-top-v1")
        self.assertTrue(d1.lowerable)
        self.assertTrue(d2.lowerable)
        self.assertEqual("action.permission", d2.event)
        self.assertEqual("power_four_haste", d2.handlers[0]["qualifier"])
        self.assertIn(THUNDERMANE_DRAGON_CAPABILITY, d2.capability_dependencies)

        timothar_ir = compile_oracle_card(
            self.db.lookup("Timothar, Baron of Bats"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        t0, t1 = timothar_ir.faces[0].nodes
        self.assertEqual(t0.template_id, "printed-keyword-list-v1")
        self.assertTrue(t0.lowerable)
        self.assertFalse(t1.lowerable)
        self.assertIn(TIMOTHAR_CAPABILITY, t1.capability_dependencies)

        ukkima_ir = compile_oracle_card(
            self.db.lookup("Ukkima, Stalking Shadow"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        u0, u1, u2, u3 = ukkima_ir.faces[0].nodes
        self.assertEqual(u0.template_id, "commander-pairing-eligibility-v1")
        self.assertTrue(u0.lowerable)
        self.assertEqual(u1.template_id, "partner-with-entry-search-v1")
        self.assertTrue(u1.lowerable)
        self.assertEqual(u2.template_id, "intrinsic-unblockable-v1")
        self.assertTrue(u2.lowerable)
        self.assertFalse(u3.lowerable)
        self.assertIn(UKKIMA_CAPABILITY, u3.capability_dependencies)

    def test_p2_wire_b46_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _ in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name, mode="missing_cap"):
                reg_missing = _registry_without_cap(cap_id)
                ir = compile_oracle_card(
                    self.db.lookup(card_name),
                    capability_registry=reg_missing,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertIn(f"capability:missing:{cap_id}", blockers)
            with self.subTest(card=card_name, mode="none_registry"):
                ir_none = compile_oracle_card(
                    self.db.lookup(card_name),
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                blockers_none = {b for r in ir_none.material_residuals for b in r.blockers}
                self.assertIn(f"capability:{cap_id}", blockers_none)


from inherited_composition_fixture import InheritedNativeFixture
import test_static_action_permissions as library_controls


class LibraryPowerHasteTests(InheritedNativeFixture, unittest.TestCase):
    add_top = library_controls.QualifiedLibraryTopNativeTests.add_top
    actions = library_controls.QualifiedLibraryTopNativeTests.actions
    offer = library_controls.QualifiedLibraryTopNativeTests.offer
    take = library_controls.QualifiedLibraryTopNativeTests.take
    known_top = library_controls.QualifiedLibraryTopNativeTests.known_top

    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db = CardDatabase(_PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Power threshold", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_current_top_cast_grants_only_the_spell_haste_and_expires(self):
        from quorune.record import authoritative_state_hash

        game = self.session(12214601)
        source = self.add(game.engine, "Thundermane Dragon")
        lower = self.add_top(game, "Hill Giant", "unseen-three")
        top = self.add_top(game, "Rumbling Baloth", "current-four")
        self.assert_closed(game, source)
        self.assert_closed(game, top)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 5, "G": 2, "R": 1})
        self.checkpoint(game)
        self.assertEqual([top.ref], self.known_top(game))
        for seat in "BCD":
            self.assertEqual([], self.known_top(game, seat))
        self.assertNotIn(lower.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.assertNotIn(top.ref, json.dumps(game.packet("spectator", full=True)))
        offer = self.offer(game, top, "cast")
        self.assertIsNotNone(offer)
        before = authoritative_state_hash(game.state)
        for seat, ref in (("C", top.ref), ("A", lower.ref)):
            self.assertFalse(game.act("pilot:" + seat, {"action_id": "cast:" + ref, "pay": "auto"}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.take(game, offer, pay="manual", payment={"G": 2, "C": 2})
        self.assertEqual([lower.ref], self.known_top(game))
        self.assertEqual([], self.known_top(game, "B"))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertIsNone(self.offer(game, lower, "cast"))
        body = game.state.cards[top.object_id]
        self.assertEqual("battlefield", body.zone)
        self.assertIn("haste", game.engine._combat_keywords(body))
        self.assertNotIn("haste", game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.attack(game, [(body, "B")])
        self.assertIn(body.object_id, game.state.combat.attackers)
        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "upkeep")
        self.assertNotIn("haste", game.engine._combat_keywords(game.state.cards[top.object_id]))
        self.replay(game)

    def test_library_grant_obeys_other_turn_flash_and_does_not_follow_hand_cast(self):
        for mode in ("ordinary", "flash", "hand"):
            with self.subTest(mode=mode):
                game = self.session(12214602)
                source = self.add(game.engine, "Thundermane Dragon")
                top = self.add_top(game, "Dawn's Light Archer" if mode == "flash" else "Rumbling Baloth")
                self.assert_closed(game, source)
                self.assert_closed(game, top)
                game.state.players["A"].mana_pool.update({"C": 2, "G": 2})
                if mode == "hand":
                    game.engine.move_card(top.object_id, "hand", reason="Ordinary hand cast control")
                self.prepare(game, active="A" if mode == "hand" else "B")
                self.checkpoint(game)
                if mode != "hand":
                    self.assertEqual([top.ref], self.known_top(game))
                    self.assertEqual([], self.known_top(game, "B"))
                    self.priority(game, "A")
                offer = self.offer(game, top, "cast")
                if mode == "ordinary":
                    self.assertIsNone(offer)
                else:
                    self.take(game, offer, pay="auto")
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(mode == "flash", "haste" in game.engine._combat_keywords(
                        game.state.cards[top.object_id]))
                self.replay(game)

    def test_permission_expires_on_departure_and_next_top_waits_for_payment_boundary(self):
        from quorune.semantic_runtime.action_permissions import hold_library_tops, library_top_visibility

        game = self.session(12214603)
        source = self.add(game.engine, "Thundermane Dragon")
        lower = self.add_top(game, "Colossal Dreadmaw", "later-six")
        top = self.add_top(game, "Rumbling Baloth", "first-four")
        self.prepare(game, mana={"C": 4, "G": 2})
        self.assertIsNotNone(self.offer(game, top, "cast"))
        with hold_library_tops(game.state):
            game.engine.move_card(top.object_id, "hand", reason="Changed top during announcement")
            self.assertIsNone(library_top_visibility(game.engine, "A", "A"))
        self.assertEqual([lower.ref], self.known_top(game))
        game.engine.move_card(source.object_id, "graveyard", reason="Top permission withdrawn")
        self.assertIsNone(library_top_visibility(game.engine, "A", "A"))
        self.assertFalse(any(row.get("card") == lower.ref for row in game.engine._priority_action_hints("A")["actions"]))


class P2WireB46RulingsTests(unittest.TestCase):
    def test_p2_wire_b46_ruling_manifest_and_top_library_privacy(self) -> None:
        perm, rest = manifest_top_card(
            ({"object_ref": "c1", "name": "Bear", "types": ("Creature",), "mana_cost": "{1}{G}"},),
            owner="p2",
            controller="p1",
        )
        assert perm is not None
        self.assertEqual(rest, ())
        opp_view = manifested_public_view(perm, "p2")
        self.assertTrue(opp_view["hidden_identity"])
        self.assertIsNone(opp_view["true_name"])
        ctrl_view = manifested_public_view(perm, "p1")
        self.assertFalse(ctrl_view["hidden_identity"])
        self.assertEqual(ctrl_view["true_name"], "Bear")

        blocked_peek = thundermane_top_library_view(
            controller="p1",
            viewer="p1",
            library=({"name": "Dragon", "types": ("Creature",), "power": 5},),
            in_progress_action=True,
        )
        self.assertFalse(blocked_peek["can_look"])
        self.assertEqual(blocked_peek["reason"], "action_in_progress")

    def test_p2_wire_b46_ruling_thieving_amalgam_and_timothar(self) -> None:
        _, _, upkeep = resolve_thieving_amalgam_upkeep(
            amalgam_controller="p1",
            active_player="p2",
            active_player_library=({"object_ref": "x1", "name": "Elf", "types": ("Creature",)},),
        )
        self.assertTrue(upkeep["manifested"])
        drain = resolve_thieving_amalgam_death_trigger(
            amalgam_controller="p1",
            dying_permanent={"controller": "p1", "owner": "p2", "types": ("Creature",)},
            active_players=("p1",),
        )
        self.assertEqual(drain["owner_life_loss"], 0)
        self.assertEqual(drain["controller_life_gain"], 2)

        m = ManifestedPermanent(
            object_ref="m1",
            card_name="Wolf",
            owner="p2",
            controller="p1",
            front_types=("Creature",),
        )
        kept, exiled = exile_manifested_on_controller_leave((m,), "p1")
        self.assertEqual(kept, ())
        self.assertEqual(exiled, ("m1",))

        tokens, outcome = resolve_timothar_vampire_dies(
            timothar_ref="tim",
            timothar_controller="p1",
            dying_permanent={
                "object_ref": "v1",
                "controller": "p1",
                "owner": "p2",
                "subtypes": ("Vampire",),
            },
            card_still_in_graveyard=True,
            pay_one_mana=True,
            token_refs=("b1", "b2"),
        )
        self.assertTrue(outcome["exiled"])
        self.assertEqual(len(tokens), 2)
        copy_tok = copy_timothar_bat_token(tokens[0], "b-copy")
        self.assertFalse(
            resolve_timothar_bat_combat_damage(
                copy_tok, is_combat_damage=True, damaged_is_player=True, exile_zone=("v1",)
            )["triggered"]
        )
        missing_exile = resolve_timothar_bat_combat_damage(
            tokens[0], is_combat_damage=True, damaged_is_player=True, exile_zone=()
        )
        self.assertEqual(missing_exile["sacrifice_token_ref"], "b1")
        self.assertIsNone(missing_exile["returned_card_ref"])

    def test_p2_wire_b46_ruling_shaman_dragon_clocktower_mastery_ukkima(self) -> None:
        shaman = resolve_thundercloud_shaman_etb(
            source_ref="shaman",
            controller="p1",
            battlefield_at_resolution=(
                {"object_ref": "g1", "controller": "p1", "types": ("Creature",), "subtypes": ("Giant",)},
                {"object_ref": "c1", "controller": "p1", "types": ("Creature",), "subtypes": ("Changeling",), "has_changeling": True},
                {"object_ref": "e1", "controller": "p2", "types": ("Creature",), "subtypes": ("Elf",)},
            ),
        )
        self.assertEqual(shaman["giant_count_at_resolution"], 2)
        self.assertEqual(shaman["damage_events"][0]["amount"], 2)

        ok, _ = can_cast_from_top_with_thundermane(
            {"types": ("Creature",), "power": 4, "has_flash": True},
            is_controller_main_phase=False,
            stack_is_empty=False,
        )
        self.assertTrue(ok)
        spell, _, cast_meta = cast_from_top_with_thundermane(
            ({"name": "Big", "types": ("Creature",), "power": 4},),
            is_controller_main_phase=True,
            stack_is_empty=True,
        )
        self.assertTrue(cast_meta["granted_haste_until_eot"])
        assert spell is not None
        self.assertIn("Haste", spell["granted_keywords_until_eot"])

        st = TrenzaloreClocktowerState(source_ref="clk", controller="p1", time_counters=11)
        st, mana_out = activate_clocktower_mana(st)
        self.assertTrue(mana_out["activated"])
        self.assertEqual(st.time_counters, 12)
        st_untapped = TrenzaloreClocktowerState(source_ref="clk", controller="p1", time_counters=12)
        st_after, wheel = activate_clocktower_wheel(
            st_untapped,
            controls_time_lord=True,
            can_pay_1u=True,
            hand=("h1",),
            graveyard=("g1",),
            library=("l1", "l2", "l3", "l4", "l5", "l6"),
            seed=7,
        )
        self.assertTrue(wheel["activated"])
        self.assertTrue(st_after.exiled)
        self.assertEqual(len(wheel["drawn"]), 7)

        inst = ManifestedPermanent(
            object_ref="i1",
            card_name="Bolt",
            owner="p1",
            controller="p1",
            front_types=("Instant",),
            tapped=True,
        )
        still_down, rev = turn_face_up_manifested(inst, via_special_action=False)
        self.assertTrue(still_down.face_down)
        self.assertTrue(rev["remains_face_down"])
        self.assertFalse(rev["triggered_face_up"])

        cast_m, _, m_out = resolve_ugins_mastery_cast_trigger(
            mastery_controller="p1",
            caster="p1",
            spell={"types": ("Creature",), "colors": ()},
            library=({"object_ref": "top", "name": "Wall", "types": ("Creature",)},),
        )
        self.assertTrue(m_out["manifested"])
        assert cast_m is not None
        _, atk_out = resolve_ugins_mastery_attack_trigger(
            mastery_controller="p1",
            attackers=({"controller": "p1", "power": 6},),
            target_face_down=cast_m,
        )
        self.assertTrue(atk_out["turned_face_up"])

        self.assertFalse(ukkima_can_be_blocked())
        partner = resolve_ukkima_partner_with_etb(
            target_player_valid=True,
            accept_search=True,
            target_library=(CAZUR_NAME, "Swamp"),
            seed=1,
        )
        self.assertEqual(partner["hand_added"], CAZUR_NAME)
        self.assertEqual(
            resolve_ukkima_ltb_trigger(last_known_power=-3, target_player_legal=True)["damage"],
            0,
        )
        self.assertEqual(
            resolve_ukkima_ltb_trigger(last_known_power=5, target_player_legal=False)["life_gain"],
            0,
        )
        self.assertFalse(
            resolve_ukkima_ltb_trigger(
                last_known_power=5, target_player_legal=True, controller_lost_sba=True
            )["went_on_stack"]
        )


if __name__ == "__main__":
    unittest.main()
