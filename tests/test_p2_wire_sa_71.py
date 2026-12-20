"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for Stage A ``sa-71``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_71 import (
    CAP_COUNCILS_JUDGMENT,
    CAP_CRACKLING_SPELLSLINGER,
    CAP_DEAD_BEFORE_SUNRISE,
    CAP_DISCREET_RETREAT_MANA,
    CAP_DISCREET_RETREAT_TRIGGER,
    CAP_DUNE_CHANTER_DESERT,
    CAP_DUNE_CHANTER_MILL,
    OUTLAW_CREATURE_TYPES,
    apply_dead_before_sunrise,
    apply_dune_chanter_desert_layer,
    can_spend_discreet_retreat_mana,
    is_outlaw_object,
    resolve_councils_judgment_vote,
    resolve_crackling_spellslinger_etb,
    resolve_crackling_spellslinger_storm,
    resolve_dead_before_sunrise_ping,
    resolve_discreet_retreat_trigger,
    resolve_dune_chanter_mill,
)

PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_71_capabilities.json"
)
PROFILE = "commander_review"


def _load_raw_registry() -> dict:
    return read_capability_registry_document(Path("quorune/rules/capability-registry.json"))


def _registry_with_fragment_caps(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = _load_raw_registry()
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = raw["capabilities"]
    template = next(
        c for c in (caps if isinstance(caps, list) else caps.values()) if c.get("status") == "trusted"
    )
    existing_ids = {entry["id"] for entry in caps} if isinstance(caps, list) else set(caps)
    for entry in frag["capabilities"]:
        promoted = dict(template)
        promoted["id"] = entry["id"]
        promoted["version"] = entry["version"]
        promoted["status"] = "trusted"
        promoted["official_rules"] = list(entry["official_rules"])
        promoted["supported_profiles"] = list(entry["supported_profiles"])
        promoted["dependencies"] = list(entry["dependencies"])
        promoted["implementation_components"] = list(entry["implementation_components"])
        promoted["blockers"] = []
        tests = list(entry["tests"])
        for field in (
            "positive_tests",
            "negative_tests",
            "interaction_tests",
            "multiplayer_tests",
            "privacy_tests",
            "replay_tests",
        ):
            promoted[field] = tests
        if isinstance(caps, list):
            if promoted["id"] in existing_ids:
                caps[:] = [promoted if c["id"] == promoted["id"] else c for c in caps]
            else:
                caps.append(promoted)
                existing_ids.add(promoted["id"])
        else:
            caps[promoted["id"]] = promoted
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


def _registry_without(base: CapabilityRegistry, *cap_ids: str) -> CapabilityRegistry:
    removed = set(cap_ids)
    raw = _load_raw_registry()
    caps = raw["capabilities"]
    if isinstance(caps, dict):
        for cap_id in removed:
            caps.pop(cap_id, None)
        entries = caps.values()
    else:
        raw["capabilities"] = [entry for entry in caps if entry.get("id") not in removed]
        entries = raw["capabilities"]
    for entry in entries:
        entry["dependencies"] = [dep for dep in entry.get("dependencies", ()) if dep not in removed]
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


class P2WireSa71Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.base_reg = load_default_capability_registry()
        cls.promoted_reg = _registry_with_fragment_caps(cls.base_reg)

    def _compile(self, name: str, registry: CapabilityRegistry):
        card = self.db.lookup(name)
        self.assertIsNotNone(card, f"missing card {name}")
        return compile_oracle_card(card, capability_registry=registry, capability_profile=PROFILE)

    def test_p2_wire_sa_71_charred_graverobber_preserved_exact(self) -> None:
        ir = self._compile("Charred Graverobber", self.base_reg)
        face = ir.faces[0]
        self.assertEqual(len(face.nodes), 3)
        self.assertEqual(face.residuals, ())
        self.assertTrue(all(n.exact for n in face.nodes))

    def test_p2_wire_sa_71_councils_judgment_exact_and_fail_closed(self) -> None:
        promoted = self._compile("Council's Judgment", self.promoted_reg)
        face = promoted.faces[0]
        self.assertEqual(face.residuals, ())
        self.assertTrue(face.nodes[0].exact)
        self.assertFalse(face.nodes[0].lowerable)
        self.assertEqual(face.nodes[0].template_id, "p2-sa-71-councils-judgment-v1")
        card = self.db.lookup("Council's Judgment")
        self.assertIsInstance(
            generated_programs(
                self.db,
                card,
                capability_registry=self.promoted_reg,
                capability_profile=PROFILE,
            ),
            list,
        )

        blocked_none = compile_oracle_card(card, capability_registry=None, capability_profile=PROFILE)
        self.assertFalse(blocked_none.faces[0].nodes[0].exact)
        self.assertIn(f"capability:{CAP_COUNCILS_JUDGMENT}", blocked_none.faces[0].residuals[0].blockers)

        missing = _registry_without(self.base_reg, CAP_COUNCILS_JUDGMENT)
        blocked_missing = self._compile("Council's Judgment", missing)
        self.assertIn(
            f"capability:missing:{CAP_COUNCILS_JUDGMENT}",
            blocked_missing.faces[0].residuals[0].blockers,
        )

    def test_p2_wire_sa_71_councils_judgment_rulings(self) -> None:
        perms = [
            {"id": "mine", "controller": "p1", "types": ("creature",)},
            {"id": "land", "controller": "p2", "types": ("land",)},
            {"id": "prot_w", "controller": "p2", "types": ("creature",), "protection": ("white",)},
            {"id": "art", "controller": "p3", "types": ("artifact",)},
        ]
        # Tie exile both; voting starts with controller p1; p1 cannot vote for own permanent or land
        res = resolve_councils_judgment_vote(
            controller="p1",
            turn_order_players=("p3", "p1", "p2"),
            permanents=perms,
            votes_by_player={"p1": "prot_w", "p2": "art", "p3": "prot_w"},
        )
        self.assertEqual(res["voting_order"], ("p1", "p2", "p3"))
        self.assertEqual(res["candidates"], ("prot_w", "art"))
        self.assertFalse(res["targeted"])
        self.assertEqual(res["exiled_ids"], ("prot_w",))

        tied = resolve_councils_judgment_vote(
            controller="p1",
            turn_order_players=("p1", "p2"),
            permanents=perms,
            votes_by_player={"p1": "prot_w", "p2": "art"},
        )
        self.assertEqual(set(tied["exiled_ids"]), {"prot_w", "art"})

        # No candidates -> nothing exiled
        empty = resolve_councils_judgment_vote(
            controller="p1",
            turn_order_players=("p1", "p2"),
            permanents=[perms[0], perms[1]],
            votes_by_player={},
        )
        self.assertEqual(empty["exiled_ids"], ())

        # Cannot abstain when candidates exist
        with self.assertRaises(ValueError):
            resolve_councils_judgment_vote(
                controller="p1",
                turn_order_players=("p1", "p2"),
                permanents=perms,
                votes_by_player={"p1": "prot_w"},
            )

    def test_p2_wire_sa_71_crackling_spellslinger_exact_and_fail_closed(self) -> None:
        promoted = self._compile("Crackling Spellslinger", self.promoted_reg)
        face = promoted.faces[0]
        self.assertEqual(face.residuals, ())
        self.assertEqual(face.nodes[0].template_id, "printed-flash-cast-permission-v1")
        self.assertTrue(face.nodes[0].exact)
        self.assertTrue(face.nodes[1].exact)
        self.assertFalse(face.nodes[1].lowerable)
        self.assertEqual(face.nodes[1].template_id, "p2-sa-71-crackling-spellslinger-etb-v1")

        card = self.db.lookup("Crackling Spellslinger")
        blocked_none = compile_oracle_card(card, capability_registry=None, capability_profile=PROFILE)
        self.assertFalse(blocked_none.faces[0].nodes[1].exact)
        self.assertIn(f"capability:{CAP_CRACKLING_SPELLSLINGER}", blocked_none.faces[0].residuals[-1].blockers)

        missing = _registry_without(self.base_reg, CAP_CRACKLING_SPELLSLINGER)
        blocked_missing = self._compile("Crackling Spellslinger", missing)
        self.assertTrue(blocked_missing.faces[0].nodes[0].exact)
        self.assertIn(
            f"capability:missing:{CAP_CRACKLING_SPELLSLINGER}",
            blocked_missing.faces[0].residuals[0].blockers,
        )

    def test_p2_wire_sa_71_crackling_spellslinger_rulings(self) -> None:
        not_cast = resolve_crackling_spellslinger_etb(was_cast=False)
        self.assertFalse(not_cast["triggered"])
        self.assertFalse(not_cast["grants_storm_to_next_instant_or_sorcery"])

        cast_gy = resolve_crackling_spellslinger_etb(was_cast=True, cast_from_zone="graveyard")
        self.assertTrue(cast_gy["triggered"])
        self.assertTrue(cast_gy["grants_storm_to_next_instant_or_sorcery"])

        # Creature spell does not consume storm grant
        skipped = resolve_crackling_spellslinger_storm(
            storm_pending=True, spell_types=("creature",), spells_cast_before_this_turn=3
        )
        self.assertFalse(skipped["consumed_storm_grant"])
        self.assertTrue(skipped["storm_pending_after"])

        # Next instant/sorcery consumes grant and creates non-cast copies
        fired = resolve_crackling_spellslinger_storm(
            storm_pending=True, spell_types=("instant",), spells_cast_before_this_turn=4
        )
        self.assertTrue(fired["consumed_storm_grant"])
        self.assertEqual(fired["storm_copies_created"], 4)
        self.assertFalse(fired["copies_are_cast"])
        self.assertFalse(fired["storm_pending_after"])

    def test_p2_wire_sa_71_dead_before_sunrise_exact_and_fail_closed(self) -> None:
        promoted = self._compile("Dead Before Sunrise", self.promoted_reg)
        face = promoted.faces[0]
        self.assertEqual(face.residuals, ())
        self.assertTrue(face.nodes[0].exact)
        self.assertFalse(face.nodes[0].lowerable)
        self.assertEqual(face.nodes[0].template_id, "p2-sa-71-dead-before-sunrise-v1")

        card = self.db.lookup("Dead Before Sunrise")
        blocked_none = compile_oracle_card(card, capability_registry=None, capability_profile=PROFILE)
        self.assertFalse(blocked_none.faces[0].nodes[0].exact)
        self.assertIn(f"capability:{CAP_DEAD_BEFORE_SUNRISE}", blocked_none.faces[0].residuals[0].blockers)

        missing = _registry_without(self.base_reg, CAP_DEAD_BEFORE_SUNRISE)
        blocked_missing = self._compile("Dead Before Sunrise", missing)
        self.assertIn(
            f"capability:missing:{CAP_DEAD_BEFORE_SUNRISE}",
            blocked_missing.faces[0].residuals[0].blockers,
        )

    def test_p2_wire_sa_71_dead_before_sunrise_rulings(self) -> None:
        self.assertEqual(
            OUTLAW_CREATURE_TYPES,
            frozenset({"Assassin", "Mercenary", "Pirate", "Rogue", "Warlock"}),
        )
        self.assertTrue(is_outlaw_object({"subtypes": ("Rogue", "Pirate")}))
        self.assertFalse(is_outlaw_object({"subtypes": ("Human", "Wizard")}))

        perms = [
            {"id": "o1", "controller": "p1", "types": ("creature",), "subtypes": ("Mercenary",), "power": 2},
            {"id": "n1", "controller": "p1", "types": ("creature",), "subtypes": ("Elf",), "power": 2},
            {"id": "e1", "controller": "p2", "types": ("creature",), "subtypes": ("Rogue",), "power": 2},
        ]
        res = apply_dead_before_sunrise(controller="p1", permanents=perms)
        self.assertEqual(res["affected_ids"], ("o1",))
        self.assertEqual(res["updated_permanents"]["o1"]["power"], 3)
        self.assertEqual(res["updated_permanents"]["n1"]["power"], 2)
        self.assertEqual(res["updated_permanents"]["e1"]["power"], 2)
        self.assertEqual(res["duration"], "until_end_of_turn")

        # LKI when source left the battlefield before granted tap ability resolves
        ping_lki = resolve_dead_before_sunrise_ping(
            source_on_battlefield=False,
            current_power=0,
            last_known_power=4,
            target_creature_id="e1",
        )
        self.assertEqual(ping_lki["damage"], 4)
        self.assertTrue(ping_lki["used_last_known_information"])

    def test_p2_wire_sa_71_discreet_retreat_exact_and_fail_closed(self) -> None:
        promoted = self._compile("Discreet Retreat", self.promoted_reg)
        face = promoted.faces[0]
        self.assertEqual(face.residuals, ())
        self.assertEqual(face.nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(face.nodes[0].exact)
        self.assertTrue(face.nodes[1].exact)
        self.assertTrue(face.nodes[2].exact)
        self.assertFalse(face.nodes[1].lowerable)
        self.assertFalse(face.nodes[2].lowerable)

        card = self.db.lookup("Discreet Retreat")
        blocked_none = compile_oracle_card(card, capability_registry=None, capability_profile=PROFILE)
        all_blockers = [b for r in blocked_none.faces[0].residuals for b in r.blockers]
        self.assertIn(f"capability:{CAP_DISCREET_RETREAT_MANA}", all_blockers)
        self.assertIn(f"capability:{CAP_DISCREET_RETREAT_TRIGGER}", all_blockers)

        missing = _registry_without(self.base_reg, CAP_DISCREET_RETREAT_MANA, CAP_DISCREET_RETREAT_TRIGGER)
        blocked_missing = self._compile("Discreet Retreat", missing)
        self.assertTrue(blocked_missing.faces[0].nodes[0].exact)
        miss_blockers = [b for r in blocked_missing.faces[0].residuals for b in r.blockers]
        self.assertIn(f"capability:missing:{CAP_DISCREET_RETREAT_MANA}", miss_blockers)
        self.assertIn(f"capability:missing:{CAP_DISCREET_RETREAT_TRIGGER}", miss_blockers)

    def test_p2_wire_sa_71_discreet_retreat_rulings(self) -> None:
        self.assertTrue(
            can_spend_discreet_retreat_mana(
                action_kind="cast_spell", target_object={"subtypes": ("Warlock",)}
            )
        )
        self.assertTrue(
            can_spend_discreet_retreat_mana(
                action_kind="activate_ability", target_object={"subtypes": ("Assassin",)}
            )
        )
        self.assertFalse(
            can_spend_discreet_retreat_mana(
                action_kind="cast_spell", target_object={"subtypes": ("Soldier",)}
            )
        )

        first = resolve_discreet_retreat_trigger(
            is_controller=True,
            spell_obj={"subtypes": ("Pirate",)},
            outlaw_spells_cast_this_turn=1,
        )
        self.assertTrue(first["triggered"])
        self.assertEqual(first["cards_drawn"], 1)
        self.assertEqual(first["life_lost"], 1)

        second = resolve_discreet_retreat_trigger(
            is_controller=True,
            spell_obj={"subtypes": ("Pirate",)},
            outlaw_spells_cast_this_turn=2,
        )
        self.assertFalse(second["triggered"])

    def test_p2_wire_sa_71_dune_chanter_exact_and_fail_closed(self) -> None:
        promoted = self._compile("Dune Chanter", self.promoted_reg)
        face = promoted.faces[0]
        self.assertEqual(face.residuals, ())
        self.assertTrue(face.nodes[0].exact)
        self.assertTrue(face.nodes[1].exact)
        self.assertTrue(face.nodes[2].exact)
        self.assertTrue(face.nodes[3].exact)
        self.assertTrue(face.nodes[4].exact)
        self.assertFalse(face.nodes[1].lowerable)
        self.assertFalse(face.nodes[4].lowerable)

        card = self.db.lookup("Dune Chanter")
        blocked_none = compile_oracle_card(card, capability_registry=None, capability_profile=PROFILE)
        all_blockers = [b for r in blocked_none.faces[0].residuals for b in r.blockers]
        self.assertIn(f"capability:{CAP_DUNE_CHANTER_DESERT}", all_blockers)
        self.assertIn(f"capability:{CAP_DUNE_CHANTER_MILL}", all_blockers)

        missing = _registry_without(self.base_reg, CAP_DUNE_CHANTER_DESERT, CAP_DUNE_CHANTER_MILL)
        blocked_missing = self._compile("Dune Chanter", missing)
        self.assertTrue(blocked_missing.faces[0].nodes[0].exact)
        self.assertTrue(blocked_missing.faces[0].nodes[2].exact)
        self.assertTrue(blocked_missing.faces[0].nodes[3].exact)
        miss_blockers = [b for r in blocked_missing.faces[0].residuals for b in r.blockers]
        self.assertIn(f"capability:missing:{CAP_DUNE_CHANTER_DESERT}", miss_blockers)
        self.assertIn(f"capability:missing:{CAP_DUNE_CHANTER_MILL}", miss_blockers)

    def test_p2_wire_sa_71_dune_chanter_rulings(self) -> None:
        objs = [
            {"id": "l_bf", "zone": "battlefield", "controller": "p1", "owner": "p1", "types": ("land",), "subtypes": ("Forest",)},
            {"id": "l_gy", "zone": "graveyard", "owner": "p1", "types": ("land",), "subtypes": ("Mountain",)},
            {"id": "l_opp", "zone": "battlefield", "controller": "p2", "owner": "p2", "types": ("land",), "subtypes": ("Plains",)},
            {"id": "c_bf", "zone": "battlefield", "controller": "p1", "owner": "p1", "types": ("creature",), "subtypes": ("Bear",)},
        ]
        layer = apply_dune_chanter_desert_layer(controller="p1", objects=objs)
        self.assertEqual(layer["desert_ids"], ("l_bf", "l_gy"))
        self.assertIn("Forest", layer["updated_objects"]["l_bf"]["subtypes"])
        self.assertIn("Desert", layer["updated_objects"]["l_bf"]["subtypes"])
        self.assertIn("Desert", layer["updated_objects"]["l_gy"]["subtypes"])
        self.assertNotIn("Desert", layer["updated_objects"]["l_opp"]["subtypes"])

        milled = resolve_dune_chanter_mill(
            library_top_first=[
                {"id": "c1", "types": ("land",)},
                {"id": "c2", "types": ("creature",)},
                {"id": "c3", "types": ("land",)},
            ]
        )
        self.assertEqual(milled["milled_ids"], ("c1", "c2"))
        self.assertEqual(milled["lands_milled"], 1)
        self.assertEqual(milled["life_gained"], 1)
        self.assertEqual(len(milled["remaining_library"]), 1)


if __name__ == "__main__":
    unittest.main()
