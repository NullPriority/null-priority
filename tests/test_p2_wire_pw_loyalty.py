"""Compiler wiring and Scryfall-rulings tests for ``quorune.compiler.p2_wire_pw_loyalty``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Inlined from declarative spec p2_wire_specs/sb_4.json
_WIRED_CARD_NAMES = ('Jace, Architect of Thought', 'Gideon Jura', 'Nahiri, the Harbinger', 'Nissa, Steward of Elements', 'Ral Zarek', 'Ugin, the Ineffable', 'Ajani, Strength of the Pride')
_WIRED_CAPABILITY_IDS = ('trigger.delayed.until_next_turn_opponent_attack_shrink', 'library.select.reveal_top_three_opponent_two_piles', 'library.search.each_player_nonland_exile_free_cast', 'combat.requirement.target_opponent_attack_planeswalker_next_turn', 'permanent.exile.enchantment_or_tapped_artifact_or_creature', 'library.search.artifact_or_creature_entry_haste_delayed_return', 'library.look.top_land_or_loyalty_bounded_creature_entry', 'permanent.animate.up_to_two_lands_untap_5_5_flying_haste_eot', 'permanent.tap_then_untap_distinct_pair', 'turn.extra.uncalled_five_coin_flips', 'zone.exile.face_down_top_linked_spirit_departure_return', 'permanent.exile.life_threshold_self_and_opponent_artifacts_creatures')
from quorune.model import CardInstance, GameConfig, GameState, PlayerState
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules import p2_pw_loyalty as pw
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from common import resolve_pinned_card_db

_DEFAULT_DB_PATH = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = (Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "P2_wire_pw_loyalty_capabilities.json")
_PROFILE = "commander_review"


def _load_db() -> CardDatabase:
    db_path = Path(os.environ.get("QUORUNE_TEST_CARDS_DB", str(_DEFAULT_DB_PATH)))
    if not db_path.exists():
        raise unittest.SkipTest(f"Pinned cards.sqlite3 not available at {db_path}")
    return CardDatabase(db_path)


def _registry_with_fragment_caps_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw.get("capabilities", []))
    by_id = {entry["id"]: idx for idx, entry in enumerate(caps)}

    fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
    for entry in fragment["capabilities"]:
        tests = list(entry.get("tests", []))
        short_tests = [t.rsplit(".", 1)[-1] for t in tests]
        pos_tests = [t for t in short_tests if "all_eight_cards_exact" in t or "rulings" in t] or short_tests[:1]
        neg_tests = [t for t in short_tests if "fail_closed" in t] or short_tests[:1]
        promoted = {
            "applicability": {
                "summary": f"Wired p2-pw-loyalty capability {entry['id']}",
                "inputs": ["Exact planeswalker loyalty activation and canonical game state"],
                "outputs": ["Deterministic state mutation or exact compiler-wired OracleNode"],
                "exclusions": ["Unwired planeswalker abilities outside p2-pw-loyalty"],
            },
            "blockers": [],
            "dependencies": list(entry.get("dependencies", [])),
            "dependency_fail_closed_rationale": "Fails closed via explicit_capabilities_gate when capability is missing or untrusted.",
            "dependency_fail_closed_status": "passed",
            "id": entry["id"],
            "implementation_components": list(entry.get("implementation_components", [])),
            "implementation_mutation_rationale": "Removing the capability or mutating required_capabilities blocks exact compilation.",
            "implementation_mutation_status": "killed",
            "interaction_tests": short_tests,
            "multiplayer_tests": short_tests,
            "negative_tests": neg_tests,
            "official_rules": list(entry.get("official_rules", [])),
            "positive_tests": pos_tests,
            "privacy_tests": short_tests,
            "replay_tests": short_tests,
            "required_evidence": ["positive", "negative", "interaction", "replay", "multiplayer", "privacy"],
            "status": "trusted",
            "supported_profiles": list(entry.get("supported_profiles", ["traditional", "commander_duel", "commander_review"])),
            "version": entry.get("version", 1),
        }
        if entry["id"] in by_id:
            caps[by_id[entry["id"]]] = promoted
        else:
            caps.append(promoted)

    default_reg = load_default_capability_registry()
    raw["capabilities"] = caps
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(default_reg.evidence_fingerprint)
    return reg


def _registry_without_fragment_caps() -> CapabilityRegistry:
    default_reg = load_default_capability_registry()
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    excluded = set(_WIRED_CAPABILITY_IDS)
    raw["capabilities"] = [entry for entry in raw.get("capabilities", []) if entry.get("id") not in excluded]
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(default_reg.evidence_fingerprint)
    return reg


class _MiniHost:
    def __init__(self, state: GameState) -> None:
        self.state = state
        self.card_meta: dict[str, dict[str, object]] = {}
        self._seq = 0

    def add_card(
        self,
        name: str,
        *,
        owner: str = "A",
        controller: str | None = None,
        zone: str = "battlefield",
        type_line: str = "Creature — Human",
        mana_value: int = 2,
        tapped: bool = False,
        loyalty: int | None = None,
        is_token: bool = False,
    ) -> CardInstance:
        self._seq += 1
        oid = f"obj-{self._seq}"
        ctrl = controller if controller is not None else owner
        self.state.timestamp_sequence += 1
        card = CardInstance(
            object_id=oid,
            ref=f"C{self._seq}",
            oracle_id=f"00000000-0000-4000-8000-{self._seq:012d}",
            printed_name=name,
            owner=owner,
            controller=ctrl,
            zone=zone,
            is_token=is_token,
            zone_timestamp=self.state.timestamp_sequence,
            tapped=tapped,
        )
        if loyalty is not None:
            card.counters["loyalty"] = loyalty
        self.state.cards[oid] = card
        dest_seat = ctrl if zone == "battlefield" else owner
        if zone in self.state.players[dest_seat].zones:
            self.state.players[dest_seat].zones[zone].append(oid)
        self.card_meta[oid] = {"type_line": type_line, "mana_value": mana_value}
        return card

    def _effective_card_data(self, card: CardInstance) -> dict[str, object]:
        return dict(self.card_meta.get(card.object_id, {"type_line": "", "mana_value": 0}))

    def _effective_type_parts(self, card: CardInstance) -> tuple[set[str], set[str], set[str]]:
        tl = str(self.card_meta.get(card.object_id, {}).get("type_line", ""))
        parts = tl.split("—", 1) if "—" in tl else tl.split("-", 1)
        left = parts[0].strip().lower().split()
        supertypes = {t for t in left if t in {"legendary", "basic", "snow", "world"}}
        types = {t for t in left if t not in supertypes}
        subtypes = set(parts[1].strip().lower().split()) if len(parts) > 1 else set()
        return (types, subtypes, supertypes)

    def make_spirit_token(self, controller: str, source_card: CardInstance, link_id: str) -> CardInstance:
        _ = (source_card, link_id)
        return self.add_card(
            "Spirit",
            owner=controller,
            controller=controller,
            zone="battlefield",
            type_line="Creature — Spirit",
            mana_value=0,
            is_token=True,
        )


def _new_state(seats: tuple[str, ...] = ("A", "B", "C"), *, starting_life: int = 40) -> GameState:
    players = {
        seat: PlayerState(
            seat=seat,
            name=seat,
            life=starting_life,
            zones={"library": [], "hand": [], "battlefield": [], "graveyard": [], "exile": [], "command": []},
        )
        for seat in seats
    }
    state = GameState(
        game_id="p2-wire-pw-loyalty",
        config=GameConfig(starting_life=starting_life),
        players=players,
        cards={},
        deck_names={},
        commander_oracle_ids={},
        turn_order=list(seats),
        current_turn=None,
        last_normal_turn_player=None,
        active_player=seats[0],
    )
    state.turn_sequence = 1
    state.phase = "main"
    return state


class P2WirePwLoyaltyCompilerTests(unittest.TestCase):
    def test_p2_wire_pw_loyalty_discovery_and_handler_contract(self) -> None:
        handlers = discover_p2_face_handlers()
        discovered_by_face = {
            next(iter(h.face_names)): h
            for h in handlers
            if h.source == "p2_wire_pw_loyalty"
        }
        self.assertEqual(set(discovered_by_face), set(_WIRED_CARD_NAMES))
        self.assertEqual(len(discovered_by_face), 7)
        for card_name, handler in discovered_by_face.items():
            self.assertEqual(handler.face_names, frozenset({card_name}))
            self.assertEqual(handler.required_capabilities, tuple(sorted(set(handler.required_capabilities))))
            self.assertTrue(handler.required_capabilities)

    def test_p2_wire_pw_loyalty_all_eight_cards_exact_with_caps(self) -> None:
        reg_with_caps = _registry_with_fragment_caps_trusted()
        db = _load_db()
        try:
            expected_wired_nodes = {
                "Jace, Architect of Thought": 3,
                "Ajani Unyielding": 0,
                "Gideon Jura": 1,
                "Nahiri, the Harbinger": 2,
                "Nissa, Steward of Elements": 2,
                "Ral Zarek": 2,
                "Ugin, the Ineffable": 1,
                "Ajani, Strength of the Pride": 1,
            }
            for card_name in pw.CARDS_COVERED:
                record = db.lookup(card_name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=reg_with_caps,
                    capability_profile=_PROFILE,
                )
                self.assertEqual(ir.status, "exact", f"{card_name}: {ir.material_residuals}")
                self.assertEqual(ir.material_residuals, ())
                wired_nodes = [
                    node
                    for face in ir.faces
                    for node in face.nodes
                    if (node.template_id or "").startswith("p2-")
                ]
                self.assertEqual(len(wired_nodes), expected_wired_nodes[card_name], card_name)
                for node in wired_nodes:
                    self.assertFalse(node.lowerable)
                    self.assertTrue(node.exact)
                    self.assertEqual(node.residual_ids, ())
                    self.assertEqual(
                        node.capability_dependencies,
                        tuple(sorted(node.capability_dependencies)),
                    )
                    self.assertTrue(node.capability_dependencies)
                    self.assertEqual(node.capability_profile, _PROFILE)
                    self.assertTrue(node.capability_fingerprint)
        finally:
            db.close()

    def test_p2_wire_pw_loyalty_fail_closed_without_caps_and_none_registry(self) -> None:
        reg_without = _registry_without_fragment_caps()
        default_reg = load_default_capability_registry()
        db = _load_db()
        try:
            for card_name in _WIRED_CARD_NAMES:
                record = db.lookup(card_name)
                for label, reg in (("without_caps", reg_without), ("none", None)):
                    ir = compile_oracle_card(
                        record,
                        capability_registry=reg,
                        capability_profile=_PROFILE,
                    )
                    self.assertNotEqual(ir.status, "exact", f"{card_name} ({label}) must fail closed")
                    self.assertTrue(ir.material_residuals, f"{card_name} ({label}) missing residual")
                    dep_blockers = {
                        blocker
                        for res in ir.material_residuals
                        if res.kind == "dependency_contract"
                        for blocker in res.blockers
                    }
                    self.assertTrue(
                        any(b.startswith("capability:") for b in dep_blockers),
                        f"{card_name} ({label}) missing capability blocker: {dep_blockers}",
                    )
            # Ajani Unyielding compiles exact natively under the default registry.
            ajani_unyielding = db.lookup("Ajani Unyielding")
            ir_ajani = compile_oracle_card(
                ajani_unyielding,
                capability_registry=default_reg,
                capability_profile=_PROFILE,
            )
            self.assertEqual(ir_ajani.status, "exact")
            self.assertEqual(ir_ajani.material_residuals, ())
        finally:
            db.close()

    def test_p2_wire_pw_loyalty_generated_programs_contract(self) -> None:
        reg_with_caps = _registry_with_fragment_caps_trusted()
        db = _load_db()
        try:
            expected_program_counts = {
                "Jace, Architect of Thought": 3,
                "Ajani Unyielding": 3,
                "Gideon Jura": 3,
                "Nahiri, the Harbinger": 3,
                "Nissa, Steward of Elements": 3,
                "Ral Zarek": 3,
                "Ugin, the Ineffable": 3,
                "Ajani, Strength of the Pride": 4,
            }
            for card_name in pw.CARDS_COVERED:
                record = db.lookup(card_name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=reg_with_caps,
                    capability_profile=_PROFILE,
                )
                programs = generated_programs(
                    db,
                    record,
                    capability_registry=reg_with_caps,
                    capability_profile=_PROFILE,
                )
                self.assertEqual(
                    len(programs),
                    expected_program_counts[card_name],
                    f"{card_name}: got {len(programs)} programs",
                )
        finally:
            db.close()


class P2WirePwLoyaltyRulingsTests(unittest.TestCase):
    def test_p2_wire_pw_loyalty_jace_rulings_shrink_piles_and_free_cast(self) -> None:
        state = _new_state(("A", "B", "C"))
        host = _MiniHost(state)
        jace = host.add_card("Jace, Architect of Thought", owner="A", type_line="Legendary Planeswalker — Jace", loyalty=8)
        opp_attacker = host.add_card("Grizzly Bears", owner="B", type_line="Creature — Bear")

        # +1 ruling: triggers on opponent attack regardless of target; expires on A's next turn.
        trig = pw.install_jace_attack_shrink(state, jace, "A")
        self.assertTrue(pw.apply_jace_attack_shrink(state, trig, opp_attacker, active_seat="B", current_turn_sequence=2))
        self.assertEqual(pw.jace_attack_shrink_power_delta(opp_attacker, current_turn_sequence=2), -1)
        self.assertEqual(pw.expire_jace_attack_shrink_triggers(state, active_seat="A", current_turn_sequence=4), 1)
        self.assertFalse(pw.is_jace_attack_shrink_active(trig, active_seat="A", current_turn_sequence=4))

        # -2 ruling: empty pile allowed; all players see revealed cards; untargeted opponent.
        c1 = host.add_card("Opt", owner="A", zone="library", type_line="Instant", mana_value=1)
        c2 = host.add_card("Island", owner="A", zone="library", type_line="Basic Land — Island", mana_value=0)
        c3 = host.add_card("Cancel", owner="A", zone="library", type_line="Instant", mana_value=3)
        session = pw.start_jace_pile_split(host, "A", "B")
        self.assertEqual(set(session.revealed_refs), {c1.ref, c2.ref, c3.ref})
        split = pw.separate_into_piles(session, "B", (c1.ref, c2.ref, c3.ref), ())
        proj = pw.project_pile_split(split, viewer_seat="C")
        self.assertEqual(len(proj["revealed_refs"]), 3)
        done = pw.choose_pile_and_commit(host, split, "A", "a")
        self.assertEqual(done.stage, "complete")
        self.assertEqual(c1.zone, "hand")

        # -8 ruling: search all players including self; private search; X=0; no alt cost; uncast stays exiled.
        a_spell = host.add_card("Fireball", owner="A", zone="library", type_line="Sorcery", mana_value=1)
        b_spell = host.add_card("Wrath", owner="B", zone="library", type_line="Sorcery", mana_value=4)
        self.assertFalse(pw.project_jace_ultimate_search_library(host, "B", viewer_seat="C", active_searcher="A")["visible"])
        ult = pw.resolve_jace_ultimate_search(host, "A", {"A": a_spell.ref, "B": b_spell.ref, "C": None})
        self.assertEqual(a_spell.zone, "exile")
        self.assertEqual(b_spell.zone, "exile")
        with self.assertRaises(pw.LoyaltyResolutionError):
            pw.build_jace_free_cast_descriptor(a_spell, "A", session_id=ult.session_id, x_value=2)
        with self.assertRaises(pw.LoyaltyResolutionError):
            pw.build_jace_free_cast_descriptor(a_spell, "A", session_id=ult.session_id, alternative_cost="overload")
        desc = pw.build_jace_free_cast_descriptor(a_spell, "A", session_id=ult.session_id, x_value=0)
        self.assertTrue(desc["without_paying_mana_cost"])
        self.assertEqual(pw.expire_jace_free_cast_permissions(state, ult.session_id), 2)
        self.assertEqual(b_spell.zone, "exile")

    def test_p2_wire_pw_loyalty_gideon_rulings_dynamic_multi_combat_and_lki(self) -> None:
        state = _new_state(("A", "B", "C"))
        host = _MiniHost(state)
        gideon = host.add_card("Gideon Jura", owner="A", type_line="Legendary Planeswalker — Gideon", loyalty=6)
        req = pw.install_gideon_attack_requirement(host, gideon, "A", "C")
        pw.advance_gideon_requirements_on_turn_start(state, active_seat="B", current_turn_sequence=2)
        pw.advance_gideon_requirements_on_turn_start(state, active_seat="C", current_turn_sequence=3)
        late_creature = host.add_card("Runeclaw Bear", owner="C", type_line="Creature — Bear")
        self.assertEqual(
            pw.gideon_required_defender(host, req, active_seat="C", current_turn_sequence=3, attacker_card=late_creature),
            gideon.ref,
        )
        # If Gideon leaves the battlefield, creatures are no longer forced to attack him.
        gideon.zone = "graveyard"
        self.assertIsNone(
            pw.gideon_required_defender(host, req, active_seat="C", current_turn_sequence=3, attacker_card=late_creature)
        )

    def test_p2_wire_pw_loyalty_nahiri_rulings_disjunctive_haste_and_ltb(self) -> None:
        state = _new_state(("A", "B"))
        host = _MiniHost(state)
        nahiri = host.add_card("Nahiri, the Harbinger", owner="A", type_line="Legendary Planeswalker — Nahiri", loyalty=8)
        ench = host.add_card("Pacifism", owner="B", type_line="Enchantment — Aura", tapped=False)
        untapped_art = host.add_card("Sol Ring", owner="B", type_line="Artifact", tapped=False)
        tapped_art = host.add_card("Mind Stone", owner="B", type_line="Artifact", tapped=True)
        self.assertTrue(pw.nahiri_minus_two_target_legal(host, ench))
        self.assertFalse(pw.nahiri_minus_two_target_legal(host, untapped_art))
        self.assertTrue(pw.nahiri_minus_two_target_legal(host, tapped_art))
        pw.resolve_nahiri_exile(host, "A", tapped_art.ref)
        self.assertEqual(tapped_art.zone, "exile")

        # -8 ruling: noncreature artifact still gains haste; no return if it left battlefield.
        tutored = host.add_card("Aetherflux Reservoir", owner="A", zone="library", type_line="Artifact", mana_value=4)
        entered_ref, trig = pw.resolve_nahiri_ultimate(host, "A", nahiri, tutored.ref)
        self.assertEqual(entered_ref, tutored.ref)
        self.assertIn(pw.NAHIRI_HASTE_FIELD, tutored.annotations)
        tutored.zone = "graveyard"
        self.assertFalse(pw.resolve_nahiri_delayed_return(host, trig))
        self.assertEqual(tutored.zone, "graveyard")

    def test_p2_wire_pw_loyalty_nissa_rulings_lki_loyalty_and_base_pt(self) -> None:
        state = _new_state(("A", "B"))
        host = _MiniHost(state)
        nissa = host.add_card("Nissa, Steward of Elements", owner="A", type_line="Legendary Planeswalker — Nissa", loyalty=3)
        top_big = host.add_card("Colossal Dreadmaw", owner="A", zone="library", type_line="Creature — Dinosaur", mana_value=6)
        nissa.zone = "graveyard"
        look = pw.inspect_nissa_top_card(host, "A", nissa, lki_loyalty=0)
        self.assertEqual(look.loyalty_used, 0)
        self.assertFalse(look.eligible)
        self.assertFalse(pw.project_nissa_look(look, viewer_seat="B")["visible"])
        self.assertFalse(pw.resolve_nissa_zero(host, look, "A", put_onto_battlefield=False))
        self.assertEqual(top_big.zone, "library")

        land = host.add_card("Forest", owner="A", type_line="Basic Land — Forest", tapped=True)
        animated = pw.resolve_nissa_ultimate(host, "A", (land.ref,))
        self.assertEqual(animated, (land.ref,))
        self.assertFalse(land.tapped)
        self.assertEqual(land.annotations[pw.NISSA_LAND_ANIMATION_FIELD]["base_power"], 5)
        self.assertEqual(pw.cleanup_nissa_land_animations(state, current_turn_sequence=state.turn_sequence), 1)
        self.assertFalse(land.tapped)

    def test_p2_wire_pw_loyalty_ral_rulings_tap_state_and_uncalled_coins(self) -> None:
        state = _new_state(("A", "B"))
        host = _MiniHost(state)
        p1 = host.add_card("Forest", owner="A", type_line="Basic Land — Forest", tapped=True)
        p2 = host.add_card("Mountain", owner="B", type_line="Basic Land — Mountain", tapped=False)
        pw.validate_ral_plus_one_targets(host, p1.ref, p2.ref)
        res = pw.resolve_ral_plus_one(host, p1.ref, p2.ref)
        self.assertEqual(res["tapped"], p1.ref)
        self.assertEqual(res["untapped"], p2.ref)
        self.assertTrue(p1.tapped)
        self.assertFalse(p2.tapped)

        batch, turns = pw.resolve_ral_ultimate(state, "A", "RAL", seed=42)
        self.assertFalse(batch.called)
        self.assertIsNone(batch.winner)
        self.assertIsNone(batch.loser)
        self.assertEqual(len(batch.results), 5)
        self.assertEqual(len(turns), batch.heads)

    def test_p2_wire_pw_loyalty_ugin_rulings_doubling_and_privacy(self) -> None:
        state = _new_state(("A", "B"))
        host = _MiniHost(state)
        ugin = host.add_card("Ugin, the Ineffable", owner="A", type_line="Legendary Planeswalker — Ugin", loyalty=4)
        secret = host.add_card("Sol Ring", owner="A", zone="library", type_line="Artifact", mana_value=1)
        out = pw.resolve_ugin_plus_one(host, "A", ugin, token_count=2, token_factory=host.make_spirit_token)
        self.assertEqual(out["exiled_ref"], secret.ref)
        self.assertEqual(len(out["token_refs"]), 2)
        self.assertTrue(pw.project_ugin_exiled_card(secret, viewer_seat="A")["visible"])
        self.assertFalse(pw.project_ugin_exiled_card(secret, viewer_seat="B")["visible"])
        # Ugin leaving does not prevent return; first token departure returns once.
        ugin.zone = "graveyard"
        tokens = [c for c in state.cards.values() if c.ref in out["token_refs"]]
        self.assertEqual(pw.handle_ugin_token_departure(host, tokens[0]), secret.ref)
        self.assertEqual(secret.zone, "hand")
        self.assertIsNone(pw.handle_ugin_token_departure(host, tokens[1]))

    def test_p2_wire_pw_loyalty_ajani_rulings_resolution_life_and_2hg(self) -> None:
        state = _new_state(("A", "B"), starting_life=40)
        host = _MiniHost(state)
        ajani = host.add_card("Ajani, Strength of the Pride", owner="A", type_line="Legendary Planeswalker — Ajani", loyalty=5)
        opp_art = host.add_card("Sol Ring", owner="B", type_line="Artifact")
        state.players["A"].life = 54
        self.assertFalse(pw.resolve_ajani_zero(host, "A", ajani)["triggered"])
        self.assertEqual(opp_art.zone, "battlefield")
        # 2HG team life threshold (30 starting + 15 = 45).
        out = pw.resolve_ajani_zero(host, "A", ajani, team_life_override=45, starting_life_override=30)
        self.assertTrue(out["triggered"])
        self.assertEqual(ajani.zone, "exile")
        self.assertEqual(opp_art.zone, "exile")
