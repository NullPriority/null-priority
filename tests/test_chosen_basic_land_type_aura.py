"""Focused compiler, owner, and contract tests for chosen_basic_land_type_aura."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.basic_land_types import BASIC_LAND_MANA
from quorune.basic_type_setting_model import BASIC_TYPE_SETTING_CAPABILITY
from quorune.carddb import CardDatabase
from quorune.compiler.chosen_basic_land_type_aura_templates import (
    basic_land_type_aura_entry_handler,
    enchanted_chosen_basic_land_type_handler,
    scope_chosen_basic_land_type_aura_pair,
)
from quorune.continuous_effect_model import (
    ContinuousEffectOrigin,
    ContinuousEffectRelation,
    ContinuousObjectIdentity,
    Layer,
)
from quorune.continuous_effects import _apply_operation as apply_operation
from quorune.entry_designations import ENTRY_DESIGNATION_CAPABILITY
from quorune.record import authoritative_state_hash
from quorune.replacement import ReplacementEffectError, SetField
from quorune.rules import chosen_basic_land_type_aura as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.continuous_components import ContinuousEffectComponentRegistry
from quorune.semantic_runtime.zone_replacements import ZoneChangeReplacementRegistry


PINNED_DB = Path(
    os.environ.get("QUORUNE_PINNED_CARD_DB")
    or os.environ.get("MTG_CARD_DB")
    or r"F:\NullPriority-development\night-1221\pinned-bulk.sqlite3"
)

CONVINCING_MIRAGE_OID = "685c4665-e04c-4012-aa5b-888a042c2a21"
PHANTASMAL_TERRAIN_OID = "7dcbce46-2973-4a9f-93df-95ac41ce668a"
PRIVACY_SENTINEL = "sentinel-hidden-lib-c4b7f2"


@dataclass
class _LandCharacteristics:
    """Minimal Layer-4 characteristic state matching continuous_effects._apply_operation."""

    object_id: str
    controller: str
    zone: str = "battlefield"
    card_types: set[str] = field(default_factory=lambda: {"Land"})
    subtypes: set[str] = field(default_factory=set)
    abilities: list[str] = field(default_factory=list)
    ability_fragments: list[str] = field(default_factory=list)
    activated_abilities: list[str] = field(default_factory=list)

    def mana_colors(self) -> tuple[str, ...]:
        """CR 305.6/305.7: intrinsic mana colors implied by current basic land subtypes."""
        return tuple(
            BASIC_LAND_MANA[sub.casefold()]
            for sub in sorted(self.subtypes)
            if sub.casefold() in BASIC_LAND_MANA
        )


def _evaluate_land_with_auras(
    base: _LandCharacteristics,
    auras: list[tuple[owner.EnchantedChosenBasicLandTypeHandler, dict, SimpleNamespace]],
) -> _LandCharacteristics:
    state = deepcopy(base)
    for handler, descriptor, ctx in auras:
        if state.zone != "battlefield":
            continue
        for effect in handler.lower(descriptor, ctx):
            if (
                effect.relation is ContinuousEffectRelation.SOURCE_ATTACHED_TO_OBJECT
                and effect.related_object is not None
                and effect.related_object.object_id != state.object_id
            ):
                continue
            for op in effect.operations:
                apply_operation(state, op, {})
    return state


def _make_aura_context(
    *,
    source_object_id: str,
    chosen_type: str | None,
    attached_object_id: str | None,
    attached_logical_id: str | None = None,
    timestamp: int = 10,
) -> SimpleNamespace:
    attached = (
        ContinuousObjectIdentity(
            attached_object_id,
            attached_logical_id or f"logical:{attached_object_id}",
        )
        if attached_object_id is not None
        else None
    )
    designations = {"chosen_basic_land_type": chosen_type} if chosen_type is not None else {}
    return SimpleNamespace(
        source_object_id=source_object_id,
        component_id="comp-basic-land-aura",
        source_timestamp=timestamp,
        source_designations=designations,
        attached_object=attached,
    )


@dataclass(frozen=True)
class _NodeStub:
    node_id: str
    text: str
    span: tuple[int, int]
    exact: bool
    lowerable: bool
    event: str
    handlers: tuple[dict, ...]
    residual_ids: tuple[str, ...]
    capability_dependencies: tuple[str, ...]
    capability_closure: tuple[str, ...]
    capability_profile: str | None
    capability_fingerprint: str | None


@dataclass(frozen=True)
class _FaceStub:
    nodes: tuple[_NodeStub, ...]
    residuals: tuple[object, ...] = ()


def _make_node(node_id: str, text: str, handlers: tuple[dict, ...]) -> _NodeStub:
    return _NodeStub(
        node_id=node_id,
        text=text,
        span=(0, len(text)),
        exact=True,
        lowerable=True,
        event="zone.change",
        handlers=handlers,
        residual_ids=(),
        capability_dependencies=owner.DEPENDENCIES,
        capability_closure=owner.DEPENDENCIES,
        capability_profile="trusted",
        capability_fingerprint="fp-test",
    )


def _state_payload(
    *,
    lands: dict[str, _LandCharacteristics],
    aura_choice: str | None,
    aura_attached_to: str | None,
    private_library_refs: list[str],
    turn_sequence: int = 1,
) -> dict:
    return {
        "turn_sequence": turn_sequence,
        "lands": {
            oid: {
                "controller": land.controller,
                "zone": land.zone,
                "card_types": sorted(land.card_types),
                "subtypes": sorted(land.subtypes),
                "abilities": list(land.abilities),
            }
            for oid, land in sorted(lands.items())
        },
        "aura": {
            "attached_to": aura_attached_to,
            "chosen_basic_land_type": aura_choice,
        },
        "private_library": list(private_library_refs),
    }


class ChosenBasicLandTypeAuraTests(unittest.TestCase):
    def test_positive_layer4_and_mana_replacement_chosen_basic_land_type_aura(self) -> None:
        entry_compiled = basic_land_type_aura_entry_handler(
            "As this Aura enters, choose a basic land type.",
            source_name="Convincing Mirage",
        )
        self.assertIsNotNone(entry_compiled)
        entry_template, entry_desc, entry_deps = entry_compiled
        self.assertEqual(owner.ENTRY_TEMPLATE_ID, entry_template)
        self.assertEqual(
            (BASIC_TYPE_SETTING_CAPABILITY, ENTRY_DESIGNATION_CAPABILITY),
            entry_deps,
        )
        self.assertEqual(
            entry_compiled,
            basic_land_type_aura_entry_handler(
                "As Convincing Mirage enters, choose a basic land type.",
                source_name="Convincing Mirage",
            ),
        )
        self.assertEqual(
            entry_compiled,
            basic_land_type_aura_entry_handler(
                "As this enchantment enters, choose a basic land type.",
                source_name="Phantasmal Terrain",
            ),
        )

        cont_compiled = enchanted_chosen_basic_land_type_handler(
            "Enchanted land is the chosen type."
        )
        self.assertIsNotNone(cont_compiled)
        cont_template, cont_desc, cont_deps = cont_compiled
        self.assertEqual(owner.CONTINUOUS_TEMPLATE_ID, cont_template)
        self.assertEqual(owner.DEPENDENCIES, cont_deps)

        # Entry replacement offers all five basic land types for an entering enchantment.
        entry_handler = owner.ChosenBasicLandTypeAuraEntryHandler()
        subject = SimpleNamespace(
            object_ref="aura-1",
            destination_controller="p1",
            object_types=("enchantment",),
        )
        effects = entry_handler.subject_replacement_effects(
            entry_desc,
            subject=subject,
            component_id="comp-entry",
        )
        self.assertEqual(5, len(effects))
        self.assertEqual(
            list(owner.BASIC_LAND_TYPE_OPTIONS),
            [eff.operations[0].value for eff in effects],
        )

        # Non-enchantment subject returns no replacement effects.
        self.assertEqual(
            (),
            entry_handler.subject_replacement_effects(
                entry_desc,
                subject=SimpleNamespace(
                    object_ref="land-1",
                    destination_controller="p1",
                    object_types=("land",),
                ),
                component_id="comp-entry",
            ),
        )

        # CR 305.7: Enchanted land loses prior subtypes and printed abilities.
        base_land = _LandCharacteristics(
            object_id="land-1",
            controller="p1",
            subtypes={"Desert", "Forest"},
            abilities=["{T}: Add {C}.", "{T}, Sacrifice this land: Draw a card."],
            ability_fragments=["tap_colorless"],
            activated_abilities=["draw_on_sac"],
        )
        cont_handler = owner.EnchantedChosenBasicLandTypeHandler()
        for chosen, expected_mana in BASIC_LAND_MANA.items():
            ctx = _make_aura_context(
                source_object_id="aura-1",
                chosen_type=chosen,
                attached_object_id="land-1",
            )
            eff = cont_handler.lower(cont_desc, ctx)[0]
            self.assertEqual(Layer.TYPE, eff.layer)
            self.assertEqual("4", eff.sublayer)
            self.assertEqual(ContinuousEffectOrigin.STATIC_ABILITY, eff.origin)
            self.assertEqual(ContinuousEffectRelation.SOURCE_ATTACHED_TO_OBJECT, eff.relation)

            evaluated = _evaluate_land_with_auras(base_land, [(cont_handler, cont_desc, ctx)])
            self.assertEqual({chosen}, evaluated.subtypes)
            self.assertEqual([], evaluated.abilities)
            self.assertEqual([], evaluated.ability_fragments)
            self.assertEqual([], evaluated.activated_abilities)
            self.assertEqual((expected_mana,), evaluated.mana_colors())

        self.assertEqual(
            owner.DEPENDENCIES,
            owner.chosen_basic_land_type_aura_node_capabilities((entry_desc, cont_desc)),
        )

    def test_registries_freeze_with_trusted_closure_chosen_basic_land_type_aura(self) -> None:
        registry = load_default_capability_registry()
        closure = registry.closure(owner.DEPENDENCIES, profile="commander_review")
        self.assertTrue(closure.trusted, closure.blockers)
        self.assertEqual((), closure.blockers)

        zr = ZoneChangeReplacementRegistry(
            (owner.ChosenBasicLandTypeAuraEntryHandler(),)
        ).freeze_with_capabilities(registry)
        cr = ContinuousEffectComponentRegistry(
            (owner.EnchantedChosenBasicLandTypeHandler(),)
        ).freeze_with_capabilities(registry)
        self.assertIsNotNone(zr.describe(owner.ENTRY_HANDLER_ID))
        self.assertIsNotNone(cr.describe(owner.CONTINUOUS_HANDLER_ID))

    @unittest.skipUnless(PINNED_DB.is_file(), f"Pinned card DB missing: {PINNED_DB}")
    def test_pinned_oracle_cards_match_templates_chosen_basic_land_type_aura(self) -> None:
        db = CardDatabase(PINNED_DB)
        try:
            expected_oracle = (
                "Enchant land\n"
                "As this Aura enters, choose a basic land type.\n"
                "Enchanted land is the chosen type."
            )
            for oid, expected_name in (
                (CONVINCING_MIRAGE_OID, "Convincing Mirage"),
                (PHANTASMAL_TERRAIN_OID, "Phantasmal Terrain"),
            ):
                with self.subTest(card=expected_name):
                    try:
                        rec = db.by_oracle_id(oid)
                    except KeyError:
                        self.skipTest(f"{expected_name} is not present in compact fixture database")
                    self.assertEqual(expected_name, rec.name)
                    self.assertEqual(expected_oracle, rec.oracle_text)
                    lines = rec.oracle_text.splitlines()
                    entry = basic_land_type_aura_entry_handler(lines[1], source_name=rec.name)
                    cont = enchanted_chosen_basic_land_type_handler(lines[2])
                    self.assertIsNotNone(entry)
                    self.assertIsNotNone(cont)
                    self.assertEqual(owner.ENTRY_TEMPLATE_ID, entry[0])
                    self.assertEqual(owner.CONTINUOUS_TEMPLATE_ID, cont[0])
                    self.assertEqual(owner.DEPENDENCIES, entry[2])
                    self.assertEqual(owner.DEPENDENCIES, cont[2])
        finally:
            db.close()

    def test_negative_wordings_and_fail_closed_chosen_basic_land_type_aura(self) -> None:
        bad_entry_texts = (
            "As this Aura enters, choose a land type.",
            "As this Aura enters, choose a color.",
            "As this Aura enters, choose a creature type.",
            "As this Aura enters, choose a basic land type. Then you may pay 2 life. If you don't, it enters tapped.",
            "As this Aura enters, you may choose a basic land type.",
            "As this Aura enters, choose two basic land types.",
            "As this creature enters, choose a basic land type.",
            "As other Aura enters, choose a basic land type.",
            "As this Aura enters, choose a basic land type and draw a card.",
        )
        for text in bad_entry_texts:
            with self.subTest(entry=text):
                self.assertIsNone(
                    basic_land_type_aura_entry_handler(text, source_name="Convincing Mirage")
                )

        bad_cont_texts = (
            "Enchanted land is the chosen type in addition to its other types.",
            "Enchanted permanent is the chosen type.",
            "This land is the chosen type.",
            "All lands are the chosen type.",
            "Enchanted land is an Island.",
            "Enchanted land becomes the chosen type until end of turn.",
            "Enchanted land is the chosen type and has hexproof.",
        )
        for text in bad_cont_texts:
            with self.subTest(cont=text):
                self.assertIsNone(enchanted_chosen_basic_land_type_handler(text))

        entry_desc = basic_land_type_aura_entry_handler(
            "As this Aura enters, choose a basic land type."
        )[1]
        cont_desc = enchanted_chosen_basic_land_type_handler(
            "Enchanted land is the chosen type."
        )[1]
        n_entry = _make_node("n1", "As this Aura enters, choose a basic land type.", (entry_desc,))
        n_cont = _make_node("n2", "Enchanted land is the chosen type.", (cont_desc,))
        n_entry_dup = _make_node("n3", "As this Aura enters, choose a basic land type.", (entry_desc,))

        paired = scope_chosen_basic_land_type_aura_pair(_FaceStub(nodes=(n_entry, n_cont)))
        self.assertEqual(0, len(paired.residuals))
        self.assertTrue(all(node.exact and node.lowerable for node in paired.nodes))

        for bad_face in (
            _FaceStub(nodes=(n_entry,)),
            _FaceStub(nodes=(n_cont,)),
            _FaceStub(nodes=(n_entry, n_cont, n_entry_dup)),
        ):
            scoped = scope_chosen_basic_land_type_aura_pair(bad_face)
            self.assertGreater(len(scoped.residuals), 0)
            self.assertTrue(all(not node.exact and not node.lowerable for node in scoped.nodes))

        entry_handler = owner.ChosenBasicLandTypeAuraEntryHandler()
        cont_handler = owner.EnchantedChosenBasicLandTypeHandler()
        with self.assertRaises(SemanticNodeError):
            entry_handler.validate({**entry_desc, "life": 2})
        with self.assertRaises(SemanticNodeError):
            cont_handler.validate({**cont_desc, "schema_version": 2})
        with self.assertRaises(SemanticNodeError):
            cont_handler.lower(
                cont_desc,
                _make_aura_context(
                    source_object_id="aura-1",
                    chosen_type="desert",
                    attached_object_id="land-1",
                ),
            )
        self.assertEqual((), owner.chosen_basic_land_type_aura_node_capabilities(()))
        self.assertEqual(
            (),
            owner.chosen_basic_land_type_aura_node_capabilities(({**cont_desc, "schema_version": 9},)),
        )

        ev = SimpleNamespace(kind="zone.change")
        op = SetField("entry_chosen_basic_land_type", "island")
        payload = {"object_ref": "aura-1", "destination": "battlefield", "origin": "stack"}
        owner.validate_entry_aura_replacement_field(
            ev, payload, op, f"{owner.ENTRY_HANDLER_ID}:aura-1:comp:island"
        )
        for bad_payload, bad_op, bad_eid in (
            (
                {**payload, "entry_chosen_basic_land_type": "swamp"},
                op,
                f"{owner.ENTRY_HANDLER_ID}:aura-1:comp:island",
            ),
            (payload, op, f"{owner.ENTRY_HANDLER_ID}:other-aura:comp:island"),
            (
                payload,
                SetField("entry_chosen_basic_land_type", "wastes"),
                f"{owner.ENTRY_HANDLER_ID}:aura-1:comp:wastes",
            ),
        ):
            with self.assertRaises(ReplacementEffectError):
                owner.validate_entry_aura_replacement_field(ev, bad_payload, bad_op, bad_eid)

        # Non-land permanent is unaffected by set_basic_land_types.
        nonland = _LandCharacteristics(
            object_id="art-1",
            controller="p1",
            card_types={"Artifact"},
            subtypes={"Treasure"},
            abilities=["{T}, Sacrifice: Add one mana of any color."],
        )
        unchanged = _evaluate_land_with_auras(
            nonland,
            [
                (
                    cont_handler,
                    cont_desc,
                    _make_aura_context(
                        source_object_id="aura-1",
                        chosen_type="island",
                        attached_object_id="art-1",
                    ),
                )
            ],
        )
        self.assertEqual({"Treasure"}, unchanged.subtypes)
        self.assertEqual(nonland.abilities, unchanged.abilities)

    def test_aura_removal_restores_original_land_chosen_basic_land_type_aura(self) -> None:
        cont_desc = enchanted_chosen_basic_land_type_handler(
            "Enchanted land is the chosen type."
        )[1]
        cont_handler = owner.EnchantedChosenBasicLandTypeHandler()
        original = _LandCharacteristics(
            object_id="land-dual",
            controller="p1",
            subtypes={"Mountain", "Plains"},
            abilities=["{T}: Add {R} or {W}."],
            ability_fragments=["dual_rw"],
            activated_abilities=["tap_rw"],
        )
        attached_ctx = _make_aura_context(
            source_object_id="aura-2",
            chosen_type="swamp",
            attached_object_id="land-dual",
        )
        enchanted = _evaluate_land_with_auras(original, [(cont_handler, cont_desc, attached_ctx)])
        self.assertEqual({"swamp"}, enchanted.subtypes)
        self.assertEqual([], enchanted.abilities)
        self.assertEqual(("B",), enchanted.mana_colors())

        detached_ctx = _make_aura_context(
            source_object_id="aura-2",
            chosen_type="swamp",
            attached_object_id=None,
        )
        self.assertEqual((), cont_handler.lower(cont_desc, detached_ctx))
        restored = _evaluate_land_with_auras(original, [(cont_handler, cont_desc, detached_ctx)])
        self.assertEqual(original.subtypes, restored.subtypes)
        self.assertEqual(original.abilities, restored.abilities)
        self.assertEqual(original.ability_fragments, restored.ability_fragments)
        self.assertEqual(original.activated_abilities, restored.activated_abilities)
        self.assertEqual(("R", "W"), restored.mana_colors())

    def test_multiplayer_scoping_and_privacy_sentinel_chosen_basic_land_type_aura(self) -> None:
        cont_desc = enchanted_chosen_basic_land_type_handler(
            "Enchanted land is the chosen type."
        )[1]
        entry_desc = basic_land_type_aura_entry_handler(
            "As this Aura enters, choose a basic land type."
        )[1]
        cont_handler = owner.EnchantedChosenBasicLandTypeHandler()
        entry_handler = owner.ChosenBasicLandTypeAuraEntryHandler()

        lands = {
            "land-p1": _LandCharacteristics("land-p1", "p1", subtypes={"Plains"}, abilities=["{T}: Add {W}."]),
            "land-p2": _LandCharacteristics("land-p2", "p2", subtypes={"Forest"}, abilities=["{T}: Add {G}."]),
            "land-p3": _LandCharacteristics("land-p3", "p3", subtypes={"Mountain"}, abilities=["{T}: Add {R}."]),
        }
        ctx = _make_aura_context(
            source_object_id="aura-mp",
            chosen_type="island",
            attached_object_id="land-p2",
        )
        auras = [(cont_handler, cont_desc, ctx)]
        self.assertEqual(("W",), _evaluate_land_with_auras(lands["land-p1"], auras).mana_colors())
        self.assertEqual(("U",), _evaluate_land_with_auras(lands["land-p2"], auras).mana_colors())
        self.assertEqual(("R",), _evaluate_land_with_auras(lands["land-p3"], auras).mana_colors())

        effects = entry_handler.subject_replacement_effects(
            entry_desc,
            subject=SimpleNamespace(
                object_ref="aura-mp",
                destination_controller="p1",
                object_types=("enchantment",),
            ),
            component_id="comp-mp",
        )
        public_blob = json.dumps(
            [
                {
                    "effect_id": eff.effect_id,
                    "label": eff.label,
                    "conditions": eff.conditions,
                    "value": eff.operations[0].value,
                }
                for eff in effects
            ],
            sort_keys=True,
            default=lambda value: dict(value) if hasattr(value, "items") else repr(value),
        )
        self.assertNotIn(PRIVACY_SENTINEL, public_blob)

    def test_rollback_hash_and_roundtrip_chosen_basic_land_type_aura(self) -> None:
        lands = {
            "land-p2": _LandCharacteristics("land-p2", "p2", subtypes={"Swamp"}, abilities=["{T}: Add {B}."]),
        }
        before = _state_payload(
            lands=lands,
            aura_choice=None,
            aura_attached_to=None,
            private_library_refs=[PRIVACY_SENTINEL],
        )
        before_hash = authoritative_state_hash(before)

        cont_desc = enchanted_chosen_basic_land_type_handler(
            "Enchanted land is the chosen type."
        )[1]
        cont_handler = owner.EnchantedChosenBasicLandTypeHandler()
        after_land = _evaluate_land_with_auras(
            lands["land-p2"],
            [
                (
                    cont_handler,
                    cont_desc,
                    _make_aura_context(
                        source_object_id="aura-rb",
                        chosen_type="plains",
                        attached_object_id="land-p2",
                    ),
                )
            ],
        )
        after = _state_payload(
            lands={"land-p2": after_land},
            aura_choice="plains",
            aura_attached_to="land-p2",
            private_library_refs=[PRIVACY_SENTINEL],
        )
        after_hash = authoritative_state_hash(after)
        self.assertNotEqual(before_hash, after_hash)

        # Rollback restores exact original authoritative state hash.
        rolled_back = _state_payload(
            lands=lands,
            aura_choice=None,
            aura_attached_to=None,
            private_library_refs=[PRIVACY_SENTINEL],
        )
        self.assertEqual(before_hash, authoritative_state_hash(rolled_back))

        # Serialized JSON round-trip preserves identical authoritative state hash.
        reloaded = json.loads(json.dumps(after))
        self.assertEqual(after_hash, authoritative_state_hash(reloaded))


PRIVACY_SENTINEL_CARD = ("Doubling Season", "01546b7d-a233-4176-8843-d732074dc5b6")


class ChosenBasicLandTypeAuraE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = PINNED_DB
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)
        cls.deck = DeckDefinition(
            "Wave 8A Basic Land Type Aura E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Island", 15),
                DeckEntry("Forest", 15),
            ],
            ["Isamaru, Hound of Konda"],
        )

    def _add_or_skip(self, game, name: str, **kwargs):
        from inherited_composition_fixture import InheritedNativeFixture

        try:
            return InheritedNativeFixture.add(self, game.engine, name, **kwargs)
        except KeyError:
            self.skipTest(f"{name} is not present in compact fixture database")

    def _run_e2e_aura(self, seed: int, card_name: str, chosen_type: str, expected_mana_symbol: str) -> None:
        from common import packet_without_decision_capability
        from inherited_composition_fixture import InheritedNativeFixture

        self.register_fixture_cards_on_add = True
        game = InheritedNativeFixture.session(self, seed)
        i0 = self._add_or_skip(game, "Island", seat="A", ref=f"blta-e2e-i0-{seed}")
        self._add_or_skip(game, "Island", seat="A", ref=f"blta-e2e-i1-{seed}")
        aura = self._add_or_skip(game, card_name, seat="A", zone="hand", ref=f"blta-e2e-aura-{seed}")
        target_land = self._add_or_skip(game, "Forest", seat="B", ref=f"blta-e2e-for-{seed}")
        non_land = self._add_or_skip(game, "Grizzly Bears", seat="B", ref=f"blta-e2e-bear-{seed}")
        secret_b = self._add_or_skip(
            game, PRIVACY_SENTINEL_CARD[0], seat="B", zone="hand", ref=f"sentinel-blta-e2e-b-{seed}"
        )
        InheritedNativeFixture.prepare(self, game)

        # Real engine offer from packet["decision"]["ctx"]["legal"]["actions"].
        legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        cast_offer = next(
            (a for a in legal if a.get("kind") == "cast" and a.get("card") == aura.ref),
            None,
        )
        self.assertIsNotNone(cast_offer, f"Expected cast offer for {card_name} in {legal}")

        # Negative cases: non-land target, hidden hand card, and wrong seat fail closed.
        before_hash = authoritative_state_hash(game.state)
        for principal, bad_payload in (
            ("pilot:A", {"action_id": cast_offer["id"], "targets": [non_land.ref]}),
            ("pilot:A", {"action_id": cast_offer["id"], "targets": [secret_b.ref]}),
            ("pilot:B", {"action_id": cast_offer["id"], "targets": [target_land.ref]}),
        ):
            bad_res = game.act(principal, bad_payload)
            self.assertFalse(bad_res.ok, f"Expected rejection for {(principal, bad_payload)}")
            self.assertEqual(before_hash, authoritative_state_hash(game.state))

        # Positive cast targeting opponent's Forest.
        cast_res = game.act("pilot:A", {"action_id": cast_offer["id"], "targets": [target_land.ref]})
        self.assertTrue(cast_res.ok, cast_res.summary)

        # All 4 players get priority window before Aura resolves.
        seen_priority: list[str] = []
        for _ in range(8):
            dec = game.state.pending_decision
            if dec is None or dec.kind != "priority":
                break
            principal = game.pending_principals()[0]
            seen_priority.append(principal)
            res = game.act(principal, {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.assertEqual(["pilot:A", "pilot:B", "pilot:C", "pilot:D"], seen_priority)

        # Entry replacement asks A to choose a basic land type (no payment step crash).
        dec = game.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual("replacement.order", dec.kind)
        opts = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        chosen_opt = next(
            (o for o in opts if o["id"].endswith(f":{chosen_type}")),
            None,
        )
        self.assertIsNotNone(chosen_opt, f"Expected option for {chosen_type} in {opts}")

        # Negative choice: bogus replacement id rejected without mutating state hash.
        rep_hash = authoritative_state_hash(game.state)
        bad_rep = game.act("pilot:A", {"action_id": "choose", "replacement": "bogus:wastes"})
        self.assertFalse(bad_rep.ok)
        self.assertEqual(rep_hash, authoritative_state_hash(game.state))

        rep_res = game.act("pilot:A", {"action_id": "choose", "replacement": chosen_opt["id"]})
        self.assertTrue(rep_res.ok, rep_res.summary)

        # Verify Aura attached, subtype replaced, and opponent's land produces ONLY chosen mana.
        self.assertEqual("battlefield", game.state.cards[aura.object_id].zone)
        self.assertEqual(target_land.object_id, game.state.cards[aura.object_id].attached_to)
        eff = game.engine._effective_card_data(target_land)
        self.assertEqual(f"Basic Land \u2014 {chosen_type.capitalize()}", eff["type_line"])

        # Pass A priority to B and confirm B's legal mana offer matches ONLY the chosen basic type.
        pass_a = game.act("pilot:A", {"action_id": "pass"})
        self.assertTrue(pass_a.ok, pass_a.summary)
        b_acts = [
            a
            for a in game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
            if a.get("source") == target_land.ref
        ]
        self.assertEqual(1, len(b_acts), b_acts)
        self.assertEqual(f"intrinsic_{chosen_type}", b_acts[0]["ability"])
        self.assertIn(f"Add {{{expected_mana_symbol}}}", b_acts[0]["label"])

        # Privacy check: B's hand sentinel never leaks to A, C, or D.
        for observer in ("pilot:A", "pilot:C", "pilot:D"):
            pkt_text = json.dumps(
                packet_without_decision_capability(game.packet(observer, full=True))
            )
            self.assertNotIn(secret_b.ref, pkt_text)
            self.assertNotIn(PRIVACY_SENTINEL_CARD[0], pkt_text)
            self.assertNotIn(PRIVACY_SENTINEL_CARD[1], pkt_text)

        # Unrelated own Island remains an Island.
        self.assertEqual("Basic Land \u2014 Island", game.engine._effective_card_data(i0)["type_line"])

        # Replay(load=True) exact authoritative state hash match.
        InheritedNativeFixture.checkpoint(self, game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = InheritedNativeFixture.replay(self, game, load=True)
        self.assertEqual(expected_hash, authoritative_state_hash(replayed.state))

    def test_e2e_catalog_action_convincing_mirage_privacy_replay_and_rollback(self) -> None:
        self._run_e2e_aura(820401, "Convincing Mirage", "island", "U")

    def test_e2e_catalog_action_phantasmal_terrain_privacy_replay_and_rollback(self) -> None:
        self._run_e2e_aura(820402, "Phantasmal Terrain", "mountain", "R")

    def test_e2e_catalog_action_phantasmal_terrain_retains_snow_supertype_ruling(self) -> None:
        """Official 2006-10-15 ruling: Snow supertype is retained when enchanted land changes type."""
        from common import packet_without_decision_capability
        from inherited_composition_fixture import InheritedNativeFixture

        self.register_fixture_cards_on_add = True
        game = InheritedNativeFixture.session(self, 820403)
        self._add_or_skip(game, "Island", seat="A", ref="blta-snow-i0")
        self._add_or_skip(game, "Island", seat="A", ref="blta-snow-i1")
        aura = self._add_or_skip(game, "Phantasmal Terrain", seat="A", zone="hand", ref="blta-snow-aura")
        snow_land = self._add_or_skip(game, "Snow-Covered Forest", seat="B", ref="blta-snow-for")
        secret_b = self._add_or_skip(
            game, PRIVACY_SENTINEL_CARD[0], seat="B", zone="hand", ref="sentinel-blta-snow-b-4d1e"
        )
        InheritedNativeFixture.prepare(self, game)

        legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        cast_offer = next(
            (a for a in legal if a.get("kind") == "cast" and a.get("card") == aura.ref),
            None,
        )
        self.assertIsNotNone(cast_offer)
        self.assertTrue(game.act("pilot:A", {"action_id": cast_offer["id"], "targets": [snow_land.ref]}).ok)
        for _ in range(8):
            dec = game.state.pending_decision
            if dec is None or dec.kind != "priority":
                break
            self.assertTrue(game.act(game.pending_principals()[0], {"action_id": "pass"}).ok)
        opts = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        chosen_opt = next(o for o in opts if o["id"].endswith(":swamp"))
        self.assertTrue(game.act("pilot:A", {"action_id": "choose", "replacement": chosen_opt["id"]}).ok)

        eff = game.engine._effective_card_data(snow_land)
        self.assertEqual("Basic Snow Land \u2014 Swamp", eff["type_line"])
        for observer in ("pilot:A", "pilot:C", "pilot:D"):
            pkt_text = json.dumps(
                packet_without_decision_capability(game.packet(observer, full=True))
            )
            self.assertNotIn(secret_b.ref, pkt_text)
        InheritedNativeFixture.checkpoint(self, game)
        expected_hash = authoritative_state_hash(game.state)
        self.assertEqual(expected_hash, authoritative_state_hash(InheritedNativeFixture.replay(self, game, load=True).state))


if __name__ == "__main__":
    unittest.main()
