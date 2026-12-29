"""Focused tests for neutral static hand-zone cycling grants."""

from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT, registry_without_capability, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.hand_zone_cycling_grant_templates import (
    compile_hand_zone_cycling_grant_nodes,
    hand_zone_cycling_grant_template,
    parse_hand_zone_cycling_grant,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules import hand_zone_cycling_grant as owner
from quorune.rules.activation import query as activation_query
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune import semantics as semantics_module
from quorune.semantics import SemanticProgram


_ORIG_VALIDATE_HANDLERS = semantics_module.validate_runtime_handler_descriptors


def _validate_with_hand_cycling_handler(handlers):
    handler = owner.HandZoneCyclingGrantHandler()
    others = []
    for descriptor in handlers:
        if isinstance(descriptor, dict) and descriptor.get("handler_id") == owner.HANDLER_ID:
            handler.validate(descriptor)
        else:
            others.append(descriptor)
    if others:
        _ORIG_VALIDATE_HANDLERS(tuple(others))


LAND_GRANT_LINE = "Each land card in your hand has cycling {R}."
CREATURE_GRANT_LINE = (
    "Each creature card in your hand has cycling {1}{U}. "
    "({1}{U}, Discard that card: Draw a card.)"
)
LAND_GRANT_ORACLE_ID = "10da681b-50bd-4a1b-9934-f0c90e0af55c"
CREATURE_GRANT_ORACLE_ID = "e445825a-e70e-4796-99be-4a7c4080b8cc"
COMPOUND_GRANT_ORACLE_ID = "65ea3638-1766-4096-88a8-662a0d6faf0c"


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


def _make_static_grant_program(
    *,
    oracle_id: str,
    card_type: str,
    cost_text: str,
    program_key: str,
    trusted: bool = True,
) -> SemanticProgram:
    descriptor = owner.build_hand_zone_cycling_descriptor(
        card_type=card_type,
        cost_text=cost_text,
    )
    if trusted:
        closure = (
            _registry_with_hand_cycling_capability(load_default_capability_registry())
            .closure(owner.FULL_DEPENDENCIES, profile="commander_review")
            .to_dict()
        )
    else:
        closure = (
            load_default_capability_registry()
            .closure(owner.FULL_DEPENDENCIES, profile="commander_review")
            .to_dict()
        )
    with patch.object(
        semantics_module,
        "validate_runtime_handler_descriptors",
        side_effect=_validate_with_hand_cycling_handler,
    ):
        return SemanticProgram(
            key=program_key,
            label=f"Each {card_type} card in your hand has cycling {cost_text}.",
            oracle_id=oracle_id,
            ability_id="static:front:n1",
            active_zone="battlefield",
            event=owner.EVENT,
            effects=(),
            handlers=(descriptor,),
            coverage=("current_ability_fragment_required",),
            capability_dependencies=owner.FULL_DEPENDENCIES,
            capability_closure=closure,
            trust_level="trusted" if trusted else "provisional",
            requires_arbiter=not trusted,
            provenance=(
                {
                    "authored_by": "test-fixture",
                    "review_status": "reviewed",
                    "source_oracle_hash": "a" * 64,
                    "source_rulings_hash": "b" * 64,
                }
                if trusted
                else {}
            ),
            tests=("test_positive_activation_negative_scopes_privacy_rollback_and_replay",) if trusted else (),
        )


_EXTENDED_REGISTRY_CACHE: CapabilityRegistry | None = None


def _registry_with_hand_cycling_capability(base: CapabilityRegistry) -> CapabilityRegistry:
    global _EXTENDED_REGISTRY_CACHE
    if _EXTENDED_REGISTRY_CACHE is not None:
        return _EXTENDED_REGISTRY_CACHE
    raw = json.loads(
        json.dumps(
            read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        )
    )
    raw_caps = raw["capabilities"]
    if not any(entry["id"] == owner.CAPABILITY_ID for entry in raw_caps):
        template_entry = next(
            entry for entry in raw_caps if entry["id"] == "continuous.ability.hand_ninjutsu_grant"
        )
        new_entry = json.loads(json.dumps(template_entry))
        new_entry["id"] = owner.CAPABILITY_ID
        new_entry["dependencies"] = list(owner.DEPENDENCIES)
        new_entry["blockers"] = []
        new_entry["official_rules"] = list(owner.RULE_REFERENCES)
        new_entry["applicability"] = {
            "summary": "Static hand-zone cycling grants for one card type in controller's hand.",
            "inputs": ["One live battlefield permanent grant and one matching hand card."],
            "outputs": ["One fixed ordinary-mana cycling activation bound to the grantor incarnation."],
            "exclusions": ["Opponents' hands, non-matching card types, non-hand zones, complex costs."],
        }
        new_entry["implementation_components"] = [
            "quorune.rules.hand_zone_cycling_grant.HandZoneCyclingGrantHandler",
            "quorune.rules.hand_zone_cycling_grant.granted_hand_zone_cycling_abilities",
            "quorune.compiler.hand_zone_cycling_grant_templates.compile_hand_zone_cycling_grant_nodes",
        ]
        new_entry["dependency_fail_closed_rationale"] = (
            "Requires activation.cycling.hand, zone.draw.library_to_hand, and fixed_public_state."
        )
        new_entry["implementation_mutation_rationale"] = (
            "Mutating predicate type, zone, or owner removes the grant."
        )
        raw_caps.append(new_entry)
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(base.evidence_fingerprint)
    _EXTENDED_REGISTRY_CACHE = extended
    return _EXTENDED_REGISTRY_CACHE


class HandZoneCyclingGrantUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_template_parsing_generalizes_across_card_types(self) -> None:
        cases = (
            (LAND_GRANT_LINE, "land", "{R}"),
            (CREATURE_GRANT_LINE, "creature", "{1}{U}"),
            ("Each artifact card in your hand has cycling {2}.", "artifact", "{2}"),
            ("Each battle card in your hand has cycling {3}.", "battle", "{3}"),
            ("Each enchantment card in your hand has cycling {1}{g}.", "enchantment", "{1}{G}"),
            ("Each instant card in your hand has cycling {0}.", "instant", "{0}"),
            ("Each planeswalker card in your hand has cycling {w}{u}.", "planeswalker", "{W}{U}"),
            ("Each sorcery card in your hand has cycling {B}.", "sorcery", "{B}"),
        )
        for text, expected_type, expected_cost in cases:
            with self.subTest(text=text):
                self.assertEqual(
                    parse_hand_zone_cycling_grant(text),
                    (expected_type, expected_cost),
                )
                compiled = hand_zone_cycling_grant_template(text, source_is_permanent=True)
                self.assertIsNotNone(compiled)
                template_id, descriptor, deps = compiled
                self.assertEqual(template_id, owner.TEMPLATE_ID)
                self.assertEqual(deps, owner.FULL_DEPENDENCIES)
                predicate, cost_text = owner.validate_hand_zone_cycling_descriptor(descriptor)
                self.assertEqual(predicate.zones, ("hand",))
                self.assertEqual(predicate.types_all, (expected_type,))
                self.assertEqual(cost_text, expected_cost)

    def test_template_and_compiler_fail_closed_on_negative_variants(self) -> None:
        self.assertIsNone(hand_zone_cycling_grant_template(LAND_GRANT_LINE, source_is_permanent=False))
        self.assertIsNone(hand_zone_cycling_grant_template(LAND_GRANT_LINE, source_is_permanent=None))
        negatives = (
            "",
            "Each land card in an opponent's hand has cycling {R}.",
            "Each land card in each player's hand has cycling {R}.",
            "Each land card in your graveyard has cycling {R}.",
            "Each land card in your library has cycling {R}.",
            "Each nonland card in your hand has cycling {R}.",
            "Each basic land card in your hand has cycling {R}.",
            "Each historic card in your hand has cycling {2}{W}.",
            "Each land card in your hand has cycling {X}{R}.",
            "Each land card in your hand has cycling {R/G}.",
            "Each land card in your hand has cycling {R/P}.",
            "Each land card in your hand has cycling\u2014Pay 2 life.",
            "Each land card in your hand has cycling {R} and flash.",
            "Each land card in your hand has basic landcycling {R}.",
            "Each land card in your hand has cycling {R}. ({2}, Discard that card: Draw a card.)",
            "Each land card in your hand has cycling {R}. (Draw two cards.)",
            "Each land card in your hand has cycling {R}. Then draw a card.",
            "Each land card in your hand has cycling {R}",
        )
        for bad in negatives:
            with self.subTest(bad=bad):
                self.assertIsNone(hand_zone_cycling_grant_template(bad, source_is_permanent=True))

        # Without the capability registered in the registry, lowering fails closed.
        residuals: list = []
        span = SourceSpan(start=0, end=len(LAND_GRANT_LINE), line=1)
        self.assertIsNone(
            compile_hand_zone_cycling_grant_nodes(
                node_id="front:n1",
                line=LAND_GRANT_LINE,
                material_line=LAND_GRANT_LINE,
                span=span,
                capability_registry=registry_without_capability(owner.CAPABILITY_ID),
                capability_profile="commander_review",
                residuals=residuals,
            )
        )
        self.assertEqual(residuals, [])

        # With the capability registered, lowering emits an exact static node.
        extended = _registry_with_hand_cycling_capability(self.registry)
        nodes = compile_hand_zone_cycling_grant_nodes(
            node_id="front:n1",
            line=LAND_GRANT_LINE,
            material_line=LAND_GRANT_LINE,
            span=span,
            capability_registry=extended,
            capability_profile="commander_review",
            residuals=residuals,
        )
        self.assertIsNotNone(nodes)
        self.assertEqual(len(nodes), 1)
        node = nodes[0]
        self.assertEqual(node.kind, "static_ability")
        self.assertEqual(node.event, owner.EVENT)
        self.assertEqual(node.template_id, owner.TEMPLATE_ID)
        self.assertTrue(node.exact)
        self.assertTrue(node.lowerable)
        self.assertEqual(residuals, [])

    def test_oracle_db_contracts_match_and_compound_selector_fails_closed(self) -> None:
        try:
            land_rec = self.db.by_oracle_id(LAND_GRANT_ORACLE_ID)
            creature_rec = self.db.by_oracle_id(CREATURE_GRANT_ORACLE_ID)
            compound_rec = self.db.by_oracle_id(COMPOUND_GRANT_ORACLE_ID)
        except KeyError:
            self.skipTest(f"Required pinned oracle IDs absent from {self.db_path.name}")

        land_line = land_rec.oracle_text.splitlines()[0].strip()
        creature_line = creature_rec.oracle_text.splitlines()[1].strip()
        compound_line = compound_rec.oracle_text.splitlines()[0].strip()

        self.assertEqual(parse_hand_zone_cycling_grant(land_line), ("land", "{R}"))
        self.assertEqual(parse_hand_zone_cycling_grant(creature_line), ("creature", "{1}{U}"))
        # Compound batching selector remains fail-closed outside single card-type grammar.
        self.assertIsNone(parse_hand_zone_cycling_grant(compound_line))

    def test_handler_descriptor_and_ability_mutations_are_rejected(self) -> None:
        handler = owner.HandZoneCyclingGrantHandler()
        valid = owner.build_hand_zone_cycling_descriptor(card_type="land", cost_text="{R}")
        self.assertEqual(handler.validate(valid)[1], "{R}")
        self.assertFalse(handler.may_affect_static_components(valid))
        self.assertEqual(handler.lower(valid, None), ())

        bad_descriptors = (
            {**valid, "extra": True},
            {k: v for k, v in valid.items() if k != "cost_text"},
            {**valid, "handler_id": "continuous.ability.other.v1"},
            {**valid, "schema_version": 2},
            {**valid, "schema_version": True},
            {**valid, "event": "continuous"},
            {**valid, "cost_text": "{X}{R}"},
            {**valid, "cost_text": "{R/G}"},
            {**valid, "predicate": {"zones": ["graveyard"], "types_all": ["land"]}},
            {**valid, "predicate": {"zones": ["hand"], "types_all": ["land"], "owner": "A"}},
            {**valid, "predicate": {"zones": ["hand"], "types_all": ["land"], "controller": "A"}},
            {**valid, "predicate": {"zones": ["hand"], "types_all": ["artifact", "land"]}},
            {**valid, "predicate": {"zones": ["hand"], "types_all": ["land"], "subtypes_all": ["mountain"]}},
            {**valid, "predicate": {"zones": ["hand"], "types_all": ["land"], "token": False}},
            {**valid, "predicate": {"zones": ["hand"], "types_all": []}},
        )
        for mutated in bad_descriptors:
            with self.subTest(mutated=mutated):
                with self.assertRaises(ValueError):
                    handler.validate(mutated)

        ability = owner.granted_cycling_activated_ability(
            ability_id=f"{owner.GRANTED_CYCLING_ABILITY_PREFIX}0123456789abcdef0123",
            line_index=owner.GRANTED_CYCLING_LINE_INDEX_BASE,
            cost_text="{R}",
        )
        self.assertTrue(owner.is_granted_hand_zone_cycling_ability(ability))
        for mutated_ability in (
            replace(ability, ability_id="ab1"),
            replace(ability, zones=("battlefield",)),
            replace(ability, discard_source=False),
            replace(ability, effect_text="Draw two cards."),
            replace(ability, builtin_semantic_key="builtin:draw:2"),
            replace(ability, tap_source=True),
            replace(ability, sorcery_speed=True),
            replace(ability, life_payment=1),
            replace(ability, mana_ability=True),
        ):
            with self.subTest(mutated_ability=mutated_ability):
                self.assertFalse(owner.is_granted_hand_zone_cycling_ability(mutated_ability))

        program = _make_static_grant_program(
            oracle_id="fixture:grantor",
            card_type="land",
            cost_text="{R}",
            program_key="fixture:grantor:static:front:n1",
        )
        self.assertEqual(
            owner.hand_zone_cycling_grant_runtime_dependencies(program),
            owner.FULL_DEPENDENCIES,
        )
        base_ns = dict(
            event=program.event,
            active_zone=program.active_zone,
            target_schema=program.target_schema,
            cost_schema=program.cost_schema,
            effects=program.effects,
            handlers=program.handlers,
            capability_dependencies=program.capability_dependencies,
        )
        for mutation in (
            {"event": "continuous"},
            {"active_zone": "hand"},
            {"effects": ({"op": "draw"},)},
            {"target_schema": {"count": 1}},
            {"handlers": ()},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.hand_zone_cycling_grant_runtime_dependencies(
                        SimpleNamespace(**{**base_ns, **mutation})
                    )

    def test_dynamic_query_scoping_and_overlapping_grants(self) -> None:
        prog_r = _make_static_grant_program(
            oracle_id="fixture:g1",
            card_type="land",
            cost_text="{R}",
            program_key="fixture:g1:static:front:n1",
        )
        prog_zero = _make_static_grant_program(
            oracle_id="fixture:g2",
            card_type="land",
            cost_text="{0}",
            program_key="fixture:g2:static:front:n1",
        )
        prog_untrusted = _make_static_grant_program(
            oracle_id="fixture:g3",
            card_type="land",
            cost_text="{1}",
            program_key="fixture:g3:static:front:n1",
            trusted=False,
        )
        programs = {p.key: p for p in (prog_r, prog_zero, prog_untrusted)}
        src_r = SimpleNamespace(controller="A", logical_object_id="logic-g1", phased_out=False, keys=(prog_r.key,))
        src_zero = SimpleNamespace(controller="A", logical_object_id="logic-g2", phased_out=False, keys=(prog_zero.key,))
        src_phased = SimpleNamespace(controller="A", logical_object_id="logic-g1p", phased_out=True, keys=(prog_r.key,))
        src_untrusted = SimpleNamespace(controller="A", logical_object_id="logic-g3", phased_out=False, keys=(prog_untrusted.key,))

        class _StubSemantics:
            def get(self, key: str):
                return programs.get(key)

            def programs_for_event(self, event: str):
                return tuple(p for p in programs.values() if p.event == event)

        class _StubHost:
            semantics = _StubSemantics()

            def __init__(self, sources):
                self._sources = sources

            def _semantic_event_sources(self, *, zones):
                self.assert_zones = zones
                return self._sources

            def _effective_static_component_keys(self, source):
                return source.keys

            def semantic_program_is_current_trusted(self, program):
                return program.trust_level == "trusted"

            def _effective_card_data(self, card):
                return {"type_line": card.type_line}

            def _type_parts(self, type_line: str):
                left = type_line.split("\u2014", 1)[0]
                return ({t.casefold() for t in left.split()}, set(), set())

        land_a = SimpleNamespace(zone="hand", owner="A", object_kind="card", is_token=False, face_down=False, type_line="Basic Land \u2014 Mountain")
        creature_a = SimpleNamespace(zone="hand", owner="A", object_kind="card", is_token=False, face_down=False, type_line="Creature \u2014 Bear")
        land_b = SimpleNamespace(zone="hand", owner="B", object_kind="card", is_token=False, face_down=False, type_line="Basic Land \u2014 Mountain")
        land_gy = SimpleNamespace(zone="graveyard", owner="A", object_kind="card", is_token=False, face_down=False, type_line="Basic Land \u2014 Mountain")
        facedown_a = SimpleNamespace(zone="hand", owner="A", object_kind="card", is_token=False, face_down=True, type_line="Basic Land \u2014 Mountain")

        host = _StubHost((src_r, src_zero, src_phased, src_untrusted))
        granted = owner.granted_hand_zone_cycling_abilities(host, land_a)
        self.assertEqual(len(granted), 2)
        self.assertEqual({ab.cost_text for ab in granted}, {"{0}", "{R}"})
        self.assertEqual(len({ab.ability_id for ab in granted}), 2)

        # Negative scopes
        self.assertEqual(owner.granted_hand_zone_cycling_abilities(host, creature_a), ())
        self.assertEqual(owner.granted_hand_zone_cycling_abilities(host, land_b), ())
        self.assertEqual(owner.granted_hand_zone_cycling_abilities(host, land_gy), ())
        self.assertEqual(owner.granted_hand_zone_cycling_abilities(host, facedown_a), ())

        # Removing active sources expires grants immediately.
        empty_host = _StubHost((src_phased, src_untrusted))
        self.assertEqual(owner.granted_hand_zone_cycling_abilities(empty_host, land_a), ())


class HandZoneCyclingGrantEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Hand cycling grant witness",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Mountain", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _install_grant_hook(self, grantor_card, *, card_type: str = "land", cost_text: str = "{R}"):
        program = _make_static_grant_program(
            oracle_id=grantor_card.oracle_id,
            card_type=card_type,
            cost_text=cost_text,
            program_key=f"{grantor_card.oracle_id}:static:front:n1",
        )
        orig_catalog = activation_query.current_activation_catalog

        def _catalog_with_hand_cycling(host, card, data, *, allow_historical=False):
            base = orig_catalog(host, card, data, allow_historical=allow_historical)
            return (*base, *owner.granted_hand_zone_cycling_abilities(host, card))

        return program, _catalog_with_hand_cycling

    def _cycling_offers(self, game, card, seat: str = "A"):
        return [
            offer
            for offer in game.engine._priority_action_hints(seat)["actions"]
            if offer.get("source") == card.ref
            and str(offer.get("ability", "")).startswith(owner.GRANTED_CYCLING_ABILITY_PREFIX)
        ]

    def test_positive_activation_negative_scopes_privacy_rollback_and_replay(self) -> None:
        game = self.session(82801001)
        grantor = self.add(game.engine, "Grizzly Bears", seat="A", ref="hand-cycle-grantor")
        mana_land = self.add(game.engine, "Mountain", seat="A", ref="hand-cycle-mana-src")
        self.add(game.engine, "Mountain", seat="A", ref="hand-cycle-mana-src-2")
        hand_land = self.add(game.engine, "Mountain", seat="A", zone="hand", ref="hand-cycle-land-sentinel-a")
        hand_nonland = self.add(game.engine, "Grizzly Bears", seat="A", zone="hand", ref="hand-cycle-nonland-a")
        opp_land = self.add(game.engine, "Mountain", seat="B", zone="hand", ref="hand-cycle-land-opp-b")
        top_draw = self.add(game.engine, "Mountain", seat="A", zone="library", ref="hand-cycle-draw-sentinel-top")
        library_a = game.state.players["A"].zones["library"]
        if top_draw.object_id in library_a:
            library_a.remove(top_draw.object_id)
        library_a.append(top_draw.object_id)

        program, catalog_hook = self._install_grant_hook(grantor, card_type="land", cost_text="{R}")

        from quorune.semantics import SemanticRegistry

        engine_cls = type(game.engine)
        orig_keys = engine_cls._effective_static_component_keys
        orig_get = SemanticRegistry.get
        orig_for_event = SemanticRegistry.programs_for_event
        orig_trusted = engine_cls.semantic_program_is_current_trusted

        def _fake_keys(engine_self, source):
            if source.object_id == grantor.object_id and source.zone == "battlefield":
                return (program.key,)
            return orig_keys(engine_self, source)

        def _fake_get(reg_self, key):
            if key == program.key:
                return program
            return orig_get(reg_self, key)

        def _fake_for_event(reg_self, event):
            base = orig_for_event(reg_self, event)
            if event == owner.EVENT:
                return (*base, program)
            return base

        def _fake_trusted(engine_self, p):
            if p is program:
                return True
            return orig_trusted(engine_self, p)

        with (
            patch.object(activation_query, "current_activation_catalog", side_effect=catalog_hook),
            patch.object(engine_cls, "_effective_static_component_keys", _fake_keys),
            patch.object(SemanticRegistry, "get", _fake_get),
            patch.object(SemanticRegistry, "programs_for_event", _fake_for_event),
            patch.object(engine_cls, "semantic_program_is_current_trusted", _fake_trusted),
        ):
            self.prepare(game)
            self.checkpoint(game)

            # Tap the real battlefield land for {R} before activating cycling.
            tap_offer = next(
                offer
                for offer in game.engine._priority_action_hints("A")["actions"]
                if offer.get("source") == mana_land.ref and offer["id"].startswith("activate:")
            )
            tap_res = game.act("pilot:A", {"action_id": tap_offer["id"]})
            self.assertTrue(tap_res.ok, tap_res.summary)

            # Positive: controller's land in hand has cycling {R}.
            land_offers = self._cycling_offers(game, hand_land, "A")
            self.assertEqual(len(land_offers), 1)
            cycle_offer = land_offers[0]

            # Negative: nonland in controller's hand and opponent's land in hand do NOT get cycling.
            self.assertEqual(self._cycling_offers(game, hand_nonland, "A"), [])
            self.assertEqual(self._cycling_offers(game, opp_land, "B"), [])

            # Privacy sentinel: hidden hand card and top library card never leak to opponents.
            for seat in ("B", "C", "D"):
                packet_text = json.dumps(game.packet(f"pilot:{seat}", full=True))
                self.assertNotIn(hand_land.ref, packet_text)
                self.assertNotIn(top_draw.ref, packet_text)

            # Rollback: forged activation by wrong seat preserves authoritative_state_hash.
            before_forged = authoritative_state_hash(game.state)
            forged = game.act("pilot:B", {"action_id": cycle_offer["id"], "pay": "auto"})
            self.assertFalse(forged.ok)
            self.assertEqual(authoritative_state_hash(game.state), before_forged)

            # Activate cycling {R}: discard hand land to graveyard and place draw on stack.
            hand_before = len(game.state.players["A"].zones["hand"])
            gy_before = len(game.state.players["A"].zones["graveyard"])
            res = game.act("pilot:A", {"action_id": cycle_offer["id"], "pay": "auto"})
            self.assertTrue(res.ok, res.summary)
            self.assertEqual(game.state.cards[hand_land.object_id].zone, "graveyard")
            self.assertEqual(len(game.state.players["A"].zones["graveyard"]), gy_before + 1)
            self.assertEqual(len(game.state.players["A"].zones["hand"]), hand_before - 1)
            self.assertEqual(game.state.players["A"].mana_pool.get("R", 0), 0)
            self.assertEqual(len(game.state.stack), 1)

            # Resolve stack item -> draw top sentinel card privately.
            self.resolve_top(game)
            self.assertEqual(game.state.cards[top_draw.object_id].zone, "hand")
            self.assertEqual(len(game.state.players["A"].zones["hand"]), hand_before)
            for seat in ("B", "C", "D"):
                packet_text = json.dumps(game.packet(f"pilot:{seat}", full=True))
                self.assertNotIn(top_draw.ref, packet_text)

            # Replay check reproduces the exact authoritative state hash after full paid cycling + draw.
            expected_hash = authoritative_state_hash(game.state)
            replayed = self.replay(game, load=True)
            self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

            # Remove grantor from battlefield -> remaining land in hand immediately loses cycling.
            another_land = self.add(game.engine, "Mountain", seat="A", zone="hand", ref="hand-cycle-land-after")
            self.assertEqual(len(self._cycling_offers(game, another_land, "A")), 1)
            game.engine.state.players["A"].zones["battlefield"].remove(grantor.object_id)
            grantor.zone = "graveyard"
            game.engine.state.players["A"].zones["graveyard"].append(grantor.object_id)
            self.assertEqual(self._cycling_offers(game, another_land, "A"), [])


if __name__ == "__main__":
    unittest.main()
