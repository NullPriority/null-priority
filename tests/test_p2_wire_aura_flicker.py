from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

"""Compiler wiring and Scryfall rulings tests for ``quorune/compiler/p2_wire_aura_flicker.py``."""

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_aura_flicker to p2_wire_specs/sb_1.json.
FLICKERFORM_TEMPLATE_ID = "flickerform-exile-auras-return-v1"
SHIFTING_SHADOW_TEMPLATE_ID = "shifting-shadow-grant-haste-upkeep-v1"
SONGBIRDS_BLESSING_TEMPLATE_ID = "songbirds-blessing-attack-reveal-aura-v1"
RITE_RESTRICTION_TEMPLATE_ID = "rite-raging-storm-attack-restriction-v1"
RITE_UPKEEP_TEMPLATE_ID = "rite-raging-storm-each-upkeep-token-v1"
MIMIC_VAT_IMPRINT_TEMPLATE_ID = "mimic-vat-imprint-death-swap-v1"
MIMIC_VAT_ACTIVATE_TEMPLATE_ID = "mimic-vat-token-copy-delayed-exile-v1"
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry
from quorune.rules.p2_aura_flicker import (
    FLICKERFORM_CAPABILITY,
    FLICKERFORM_NAME,
    FLICKERFORM_ORACLE_ID,
    LIGHTNING_RAGER_TOKEN_NAME,
    MIMIC_VAT_CAPABILITY,
    MIMIC_VAT_NAME,
    MIMIC_VAT_ORACLE_ID,
    P2_AURA_FLICKER_CAPABILITIES,
    P2_AURA_FLICKER_ORACLE_IDS,
    RITE_OF_THE_RAGING_STORM_CAPABILITY,
    RITE_OF_THE_RAGING_STORM_NAME,
    RITE_OF_THE_RAGING_STORM_ORACLE_ID,
    SHIFTING_SHADOW_CAPABILITY,
    SHIFTING_SHADOW_NAME,
    SHIFTING_SHADOW_ORACLE_ID,
    SONGBIRDS_BLESSING_CAPABILITY,
    SONGBIRDS_BLESSING_NAME,
    SONGBIRDS_BLESSING_ORACLE_ID,
    activate_flickerform,
    can_attack_defender_under_rite,
    create_lightning_rager_token,
    resolve_flickerform_delayed_return,
    resolve_mimic_vat_activate,
    resolve_mimic_vat_delayed_exile,
    resolve_mimic_vat_imprint,
    resolve_rite_end_step_sacrifices,
    resolve_shifting_shadow_upkeep,
    resolve_songbirds_blessing_attack,
)
from common import resolve_pinned_card_db

_DB_PATH = resolve_pinned_card_db()
_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_PROFILES = ["traditional", "commander_duel", "commander_review"]
_ALL_CAPS = tuple(sorted(set(P2_AURA_FLICKER_CAPABILITIES.values())))


def _cap_entry(cap_id: str, dependencies: list[str] | None = None) -> dict[str, Any]:
    return {
        "id": cap_id,
        "version": 1,
        "status": "trusted",
        "supported_profiles": list(_PROFILES),
        "official_rules": ["603.2", "603.7", "303.4f"],
        "dependencies": list(dependencies or []),
        "implementation_components": ["quorune.rules.p2_aura_flicker"],
        "applicability": {
            "summary": f"Bounded contract for {cap_id}.",
            "inputs": ["card state"],
            "outputs": ["updated state"],
            "exclusions": ["unsupported variants"],
        },
        "required_evidence": [
            "positive",
            "negative",
            "interaction",
            "multiplayer",
            "privacy",
            "replay",
        ],
        "positive_tests": ["test_p2_wire_aura_flicker_all_cards_compile_exact"],
        "negative_tests": ["test_p2_wire_aura_flicker_fail_closed_missing_capability"],
        "interaction_tests": ["test_p2_wire_aura_flicker_all_cards_compile_exact"],
        "multiplayer_tests": ["test_p2_wire_aura_flicker_rite_rulings_name_and_removal"],
        "privacy_tests": ["test_p2_wire_aura_flicker_all_cards_compile_exact"],
        "replay_tests": ["test_p2_wire_aura_flicker_all_cards_compile_exact"],
        "implementation_mutation_status": "killed",
        "implementation_mutation_rationale": "Fail-closed capability gate verified by negative tests.",
        "dependency_fail_closed_status": "passed",
        "dependency_fail_closed_rationale": "Missing capabilities emit capability:missing blockers.",
        "blockers": [],
    }


def _build_registry(*, include_caps: tuple[str, ...] = _ALL_CAPS) -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    keep = set(include_caps)
    existing = [c for c in raw["capabilities"] if c["id"] not in set(_ALL_CAPS)]
    added = [_cap_entry(cid) for cid in _ALL_CAPS if cid in keep]
    raw["capabilities"] = existing + added
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified("0" * 64)
    return reg


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    return _build_registry(include_caps=tuple(c for c in _ALL_CAPS if c != cap_id))


# ---------------------------------------------------------------------------
# Lightweight state harness for official Scryfall rulings behavioral tests
# ---------------------------------------------------------------------------


@dataclass
class _Card:
    object_id: str
    ref: str
    logical_object_id: str
    owner: str
    controller: str
    zone: str
    name: str
    type_line: str
    mana_cost: str = ""
    oracle_id: str = ""
    oracle_text: str = ""
    power: int | None = None
    toughness: int | None = None
    colors: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    is_token: bool = False
    is_card_object: bool = True
    phased_out: bool = False
    annotations: dict[str, Any] = field(default_factory=dict)


@dataclass
class _Player:
    seat: str
    in_game: bool = True
    zones: dict[str, list[str]] = field(
        default_factory=lambda: {"battlefield": [], "graveyard": [], "exile": [], "hand": [], "library": []}
    )


@dataclass
class _State:
    players: dict[str, _Player]
    cards: dict[str, _Card] = field(default_factory=dict)
    turn_sequence: int = 1
    phase: str = "main1"
    step: str = "main"
    token_sequence: int = 0


class _Host:
    def __init__(self, seats: tuple[str, ...] = ("p1", "p2")) -> None:
        self.state = _State(players={s: _Player(seat=s) for s in seats})

    def add(self, card: _Card) -> _Card:
        self.state.cards[card.object_id] = card
        bucket = card.controller if card.zone == "battlefield" else card.owner
        self.state.players[bucket].zones.setdefault(card.zone, []).append(card.object_id)
        return card


class TestP2WireAuraFlickerCompiler(unittest.TestCase):
    """Compiler discovery, exact compilation, program generation, and fail-closed tests."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = CardDatabase(_DB_PATH)
        cls.reg_with_caps = _build_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.catalog.close()

    def test_p2_wire_aura_flicker_handlers_autodiscovered(self) -> None:
        handlers = discover_p2_face_handlers()
        wired_faces: set[str] = set()
        for handler in handlers:
            if handler.source == "p2_wire_aura_flicker":
                wired_faces.update(handler.face_names)
        self.assertEqual(wired_faces, set(P2_AURA_FLICKER_ORACLE_IDS.keys()))

    def test_p2_wire_aura_flicker_all_cards_compile_exact(self) -> None:
        expected_templates = {
            FLICKERFORM_NAME: {FLICKERFORM_TEMPLATE_ID},
            SHIFTING_SHADOW_NAME: {SHIFTING_SHADOW_TEMPLATE_ID},
            SONGBIRDS_BLESSING_NAME: {SONGBIRDS_BLESSING_TEMPLATE_ID},
            RITE_OF_THE_RAGING_STORM_NAME: {RITE_RESTRICTION_TEMPLATE_ID, RITE_UPKEEP_TEMPLATE_ID},
            MIMIC_VAT_NAME: {MIMIC_VAT_IMPRINT_TEMPLATE_ID, MIMIC_VAT_ACTIVATE_TEMPLATE_ID},
        }
        for name, oid in P2_AURA_FLICKER_ORACLE_IDS.items():
            record = self.catalog.by_oracle_id(oid)
            ir = compile_oracle_card(
                record,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertEqual(ir.status, "exact", msg=f"{name}: {ir.material_residuals}")
            self.assertEqual(ir.material_residuals, (), msg=name)
            templates = {
                node.template_id
                for face in ir.faces
                for node in face.nodes
                if node.template_id in expected_templates[name]
            }
            self.assertEqual(templates, expected_templates[name], msg=name)
            for face in ir.faces:
                self.assertTrue(face.exact, msg=name)
                self.assertEqual(face.residuals, (), msg=name)
                for node in face.nodes:
                    if node.template_id in expected_templates[name]:
                        self.assertFalse(node.lowerable, msg=f"{name}: {node.template_id}")
                        self.assertTrue(node.exact, msg=f"{name}: {node.template_id}")
                        self.assertEqual(
                            node.capability_dependencies,
                            (P2_AURA_FLICKER_CAPABILITIES[name],),
                            msg=name,
                        )
            programs = generated_programs(
                self.catalog,
                record,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertIsInstance(programs, list)

    def test_p2_wire_aura_flicker_fail_closed_none_registry(self) -> None:
        for name, oid in P2_AURA_FLICKER_ORACLE_IDS.items():
            cap_id = P2_AURA_FLICKER_CAPABILITIES[name]
            record = self.catalog.by_oracle_id(oid)
            ir = compile_oracle_card(
                record,
                capability_registry=None,
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir.status, "exact", msg=name)
            blockers = {
                b
                for face in ir.faces
                for res in face.residuals
                for b in res.blockers
            }
            self.assertTrue(
                f"capability:missing:{cap_id}" in blockers or f"capability:{cap_id}" in blockers,
                msg=f"{name}: {blockers}",
            )

    def test_p2_wire_aura_flicker_fail_closed_missing_capability(self) -> None:
        for name, oid in P2_AURA_FLICKER_ORACLE_IDS.items():
            cap_id = P2_AURA_FLICKER_CAPABILITIES[name]
            reg_missing = _registry_without_cap(cap_id)
            record = self.catalog.by_oracle_id(oid)
            ir = compile_oracle_card(
                record,
                capability_registry=reg_missing,
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir.status, "exact", msg=name)
            blockers = {
                b
                for face in ir.faces
                for res in face.residuals
                for b in res.blockers
            }
            self.assertTrue(
                f"capability:missing:{cap_id}" in blockers or f"capability:{cap_id}" in blockers,
                msg=f"{name}: {blockers}",
            )


class TestP2WireAuraFlickerRulings(unittest.TestCase):
    """Official Scryfall rulings behavioral verification for all 5 cards."""

    def test_p2_wire_aura_flicker_flickerform_rulings_token_and_bestow_and_illegal_aura(self) -> None:
        # Ruling 2005-10-01 (token ceases to exist; Auras stay exiled)
        host = _Host()
        tok = host.add(_Card("t1", "t1", "lt1", "p1", "p1", "battlefield", "Soldier", "Creature — Soldier", is_token=True, is_card_object=False))
        ff = host.add(_Card("ff", "ff", "lff", "p1", "p1", "battlefield", FLICKERFORM_NAME, "Enchantment — Aura", "{1}{W}", FLICKERFORM_ORACLE_ID, "Enchant creature", annotations={"attached_to": "t1"}))
        res = activate_flickerform(host, ff)
        assert res is not None
        self.assertEqual(tok.zone, "ceased")
        self.assertEqual(ff.zone, "exile")
        ret = resolve_flickerform_delayed_return(host, res.delayed_return)
        self.assertIsNone(ret.returned_creature_id)
        self.assertEqual(ff.zone, "exile")

        # Rulings 2005-10-01 (illegal Aura stays exiled) & 2014-02-01 (bestow returns unattached)
        host2 = _Host()
        cr = host2.add(_Card("c1", "c1", "lc1", "p1", "p1", "battlefield", "Grizzly Bears", "Creature — Bear"))
        ff2 = host2.add(_Card("ff2", "ff2", "lff2", "p1", "p1", "battlefield", FLICKERFORM_NAME, "Enchantment — Aura", "{1}{W}", FLICKERFORM_ORACLE_ID, "Enchant creature", annotations={"attached_to": "c1"}))
        bad_aura = host2.add(_Card("ba", "ba", "lba", "p1", "p1", "battlefield", "Land Aura", "Enchantment — Aura", "{G}", oracle_text="Enchant land", annotations={"attached_to": "c1"}))
        bestow_aura = host2.add(_Card("be", "be", "lbe", "p1", "p1", "battlefield", "Bestow Aura", "Enchantment Creature — Spirit", "{1}{W}", oracle_text="Enchant creature", keywords=("bestow",), annotations={"attached_to": "c1"}))
        res2 = activate_flickerform(host2, ff2)
        assert res2 is not None
        # Even if enchanted card loses Creature type in exile, it still returns first.
        cr.type_line = "Artifact"
        ret2 = resolve_flickerform_delayed_return(host2, res2.delayed_return)
        self.assertEqual(ret2.returned_creature_id, "c1")
        self.assertEqual(cr.zone, "battlefield")
        self.assertIn("ba", ret2.remained_exiled_aura_ids)
        self.assertIn("be", ret2.returned_unattached_aura_ids)
        self.assertNotIn("attached_to", bestow_aura.annotations)
        self.assertEqual(bad_aura.zone, "exile")

    def test_p2_wire_aura_flicker_shifting_shadow_rulings(self) -> None:
        # Ruling 2017-08-25: indestructible creature still triggers reveal & reattach;
        # protection from red causes pending SBA graveyard; empty library triggers pending SBA graveyard.
        host = _Host()
        ind = host.add(_Card("c1", "c1", "lc1", "p1", "p1", "battlefield", "Darksteel Myr", "Artifact Creature — Myr", keywords=("indestructible",)))
        ss = host.add(_Card("ss", "ss", "lss", "p1", "p1", "battlefield", SHIFTING_SHADOW_NAME, "Enchantment — Aura", "{2}{R}", SHIFTING_SHADOW_ORACLE_ID, "Enchant creature", colors=("R",), annotations={"attached_to": "c1"}))
        prot = host.add(_Card("c2", "c2", "lc2", "p1", "p1", "library", "Red-Proof", "Creature — Knight", keywords=("protection from red",)))
        out = resolve_shifting_shadow_upkeep(host, ss.object_id, ss.logical_object_id, ind.object_id, "p1")
        self.assertIsNone(out.destroyed_creature_id)
        self.assertEqual(out.put_onto_battlefield_id, prot.object_id)
        self.assertFalse(out.attached_shifting_shadow)
        self.assertTrue(out.shifting_shadow_pending_sba_graveyard)

        # Ruling 2017-08-25: aura leaves battlefield before resolution -> still destroys & gets creature, no attach.
        host2 = _Host()
        cr2 = host2.add(_Card("c1", "c1", "lc1", "p1", "p1", "battlefield", "Bear", "Creature — Bear"))
        ss2 = host2.add(_Card("ss2", "ss2", "lss2", "p1", "p1", "graveyard", SHIFTING_SHADOW_NAME, "Enchantment — Aura", "{2}{R}", SHIFTING_SHADOW_ORACLE_ID, "Enchant creature", colors=("R",)))
        new_c = host2.add(_Card("c2", "c2", "lc2", "p1", "p1", "library", "Elf", "Creature — Elf"))
        out2 = resolve_shifting_shadow_upkeep(host2, ss2.object_id, ss2.logical_object_id, cr2.object_id, "p1")
        self.assertEqual(out2.destroyed_creature_id, "c1")
        self.assertEqual(out2.put_onto_battlefield_id, new_c.object_id)
        self.assertFalse(out2.attached_shifting_shadow)
        self.assertFalse(out2.shifting_shadow_pending_sba_graveyard)

    def test_p2_wire_aura_flicker_songbirds_blessing_ruling(self) -> None:
        # Ruling 2023-09-01: does not target (attaches to hexproof), falls back to hand if illegal.
        host = _Host()
        hex_opp = host.add(_Card("op", "op", "lop", "p2", "p2", "battlefield", "Hexproof Target", "Creature — Beast", keywords=("hexproof",)))
        blessing = host.add(_Card("sb", "sb", "lsb", "p1", "p1", "battlefield", SONGBIRDS_BLESSING_NAME, "Enchantment — Aura", "{3}{W}", SONGBIRDS_BLESSING_ORACLE_ID, "Enchant creature"))
        aura_ok = host.add(_Card("a1", "a1", "la1", "p1", "p1", "library", "Pacifism", "Enchantment — Aura", "{1}{W}", oracle_text="Enchant creature"))
        res = resolve_songbirds_blessing_attack(host, blessing, put_on_battlefield=True, attach_target_id=hex_opp.object_id)
        assert res is not None
        self.assertEqual(res.destination, "battlefield")
        self.assertEqual(res.attached_to_id, hex_opp.object_id)
        self.assertEqual(aura_ok.zone, "battlefield")

        # Fallback to hand when revealed Aura can't legally attach to anything.
        host2 = _Host()
        blessing2 = host2.add(_Card("sb2", "sb2", "lsb2", "p1", "p1", "battlefield", SONGBIRDS_BLESSING_NAME, "Enchantment — Aura", "{3}{W}", SONGBIRDS_BLESSING_ORACLE_ID, "Enchant creature"))
        aura_bad = host2.add(_Card("a2", "a2", "la2", "p1", "p1", "library", "Land Aura", "Enchantment — Aura", "{G}", oracle_text="Enchant land"))
        res2 = resolve_songbirds_blessing_attack(host2, blessing2, put_on_battlefield=True)
        assert res2 is not None
        self.assertEqual(res2.destination, "hand")
        self.assertEqual(aura_bad.zone, "hand")

    def test_p2_wire_aura_flicker_rite_rulings_name_and_removal(self) -> None:
        # Ruling 2015-11-04: named Lightning Rager (not Elemental); stops restricting if Rite leaves battlefield.
        host = _Host(("p1", "p2"))
        rite = host.add(_Card("r1", "r1", "lr1", "p1", "p1", "battlefield", RITE_OF_THE_RAGING_STORM_NAME, "Enchantment", "{3}{R}{R}", RITE_OF_THE_RAGING_STORM_ORACLE_ID))
        tok = create_lightning_rager_token(host, "p2", card_cls=_Card)
        assert tok is not None
        self.assertEqual(tok.name, LIGHTNING_RAGER_TOKEN_NAME)
        self.assertNotEqual(tok.name, "Elemental")
        self.assertFalse(can_attack_defender_under_rite(host, tok, "p1"))
        # Rite leaves battlefield -> attack is now legal.
        host.state.players["p1"].zones["battlefield"].remove(rite.object_id)
        rite.zone = "graveyard"
        self.assertTrue(can_attack_defender_under_rite(host, tok, "p1"))
        # End step sacrifice removes token.
        sac = resolve_rite_end_step_sacrifices(host)
        self.assertEqual(sac, (tok.object_id,))

    def test_p2_wire_aura_flicker_mimic_vat_rulings(self) -> None:
        # Rulings 2011-01-01 & 2018-07-13:
        # - optional imprint; declining preserves existing imprint
        # - empty activation does nothing
        # - X treated as 0; noncreature copy still gets haste
        # - countered delayed exile keeps token permanently with haste
        # - manifested instant/sorcery creates no token
        host = _Host(("p1", "p2"))
        vat = host.add(_Card("mv", "mv", "lmv", "p1", "p1", "battlefield", MIMIC_VAT_NAME, "Artifact", "{3}", MIMIC_VAT_ORACLE_ID))
        self.assertIsNone(resolve_mimic_vat_activate(host, vat).token_id)

        opp_cr = host.add(_Card("oc", "oc", "loc", "p2", "p2", "graveyard", "Protean Hydra", "Creature — Hydra", "{X}{G}"))
        imp1 = resolve_mimic_vat_imprint(host, vat, opp_cr, exile_card=True)
        self.assertEqual(imp1.imprinted_card_id, opp_cr.object_id)

        cr2 = host.add(_Card("c2", "c2", "lc2", "p1", "p1", "graveyard", "Runeclaw Bear", "Creature — Bear", "{1}{G}"))
        declined = resolve_mimic_vat_imprint(host, vat, cr2, exile_card=False)
        self.assertIsNone(declined.imprinted_card_id)
        self.assertEqual(opp_cr.zone, "exile")

        act = resolve_mimic_vat_activate(host, vat)
        assert act.token_id is not None and act.delayed_exile is not None
        tok = host.state.cards[act.token_id]
        self.assertIn("haste", tok.keywords)
        self.assertEqual(tok.annotations.get("copy_x_value"), 0)
        # Stifle on delayed trigger keeps token indefinitely.
        self.assertFalse(resolve_mimic_vat_delayed_exile(host, act.delayed_exile, countered=True))
        self.assertEqual(tok.zone, "battlefield")
        # Delayed exile fires even if Mimic Vat leaves battlefield and token changes controller.
        vat.zone = "graveyard"
        tok.controller = "p2"
        self.assertTrue(resolve_mimic_vat_delayed_exile(host, act.delayed_exile))
        self.assertEqual(tok.zone, "exile")

        # Manifested sorcery imprint -> no token created (ruling 2018-07-13).
        sorc = host.add(_Card("s1", "s1", "ls1", "p1", "p1", "graveyard", "Divination", "Sorcery", "{2}{U}"))
        imp2 = resolve_mimic_vat_imprint(host, vat, sorc, exile_card=True)
        self.assertEqual(imp2.returned_to_graveyard_ids, (opp_cr.object_id,))
        self.assertEqual(opp_cr.zone, "graveyard")
        act2 = resolve_mimic_vat_activate(host, vat)
        self.assertIsNone(act2.token_id)


if __name__ == "__main__":
    unittest.main()
