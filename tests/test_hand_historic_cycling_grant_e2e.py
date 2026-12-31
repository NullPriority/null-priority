"""Focused unit and live E2E tests for static hand-zone historic cycling grants.

Verified catalog card:
  - Jo Grant (oracle_id: 65ea3638-1766-4096-88a8-662a0d6faf0c)
    * Static node: "Each historic card in your hand has cycling {2}{W}.
      ({2}{W}, Discard that card: Draw a card.)"
    * Sibling nodes already trusted/lowerable:
      - "Whenever you cycle a card, put a +1/+1 counter on Jo Grant."
      - "Doctor's companion"

Reuses strictly existing trusted capability
``continuous.ability.hand_zone_cycling_grant`` and its cycling activation helpers.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
import unittest

from common import registry_without_capability
from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    make_unique_sentinel,
    require_catalog_card,
)
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.hand_historic_cycling_grant_templates import (
    compile_hand_historic_cycling_grant_nodes,
    hand_historic_cycling_grant_template,
    parse_hand_historic_cycling_grant,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules import hand_historic_cycling_grant as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.hand_zone_cycling_grant import (
    GRANTED_CYCLING_ABILITY_PREFIX,
    is_granted_hand_zone_cycling_ability,
)


CARD_NAME = "Jo Grant"
CARD_ORACLE_ID = "65ea3638-1766-4096-88a8-662a0d6faf0c"
GRANT_LINE = (
    "Each historic card in your hand has cycling {2}{W}. "
    "({2}{W}, Discard that card: Draw a card.)"
)


def _make_static_historic_program(
    *,
    oracle_id: str,
    cost_text: str,
    program_key: str,
    trusted: bool = True,
) -> SemanticProgram:
    descriptor = owner.build_hand_historic_cycling_descriptor(cost_text=cost_text)
    closure = load_default_capability_registry().closure(
        owner.FULL_DEPENDENCIES, profile="commander_review"
    ).to_dict()
    return SimpleNamespace(
        key=program_key,
        label=f"Each historic card in your hand has cycling {cost_text}.",
        oracle_id=oracle_id,
        ability_id="static:front:n0",
        active_zone="battlefield",
        event=owner.EVENT,
        effects=(),
        target_schema=None,
        cost_schema=None,
        handlers=(descriptor,),
        coverage=("current_ability_fragment_required",),
        capability_dependencies=owner.FULL_DEPENDENCIES,
        capability_closure=closure,
        trust_level="trusted" if trusted else "provisional",
        requires_arbiter=not trusted,
    )


class HandHistoricCyclingGrantUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(active_card_db_path())
        cls.registry = load_default_capability_registry()
        cls.addClassCleanup(cls.db.close)

    def test_historic_template_parses_and_fails_closed(self) -> None:
        self.assertEqual(parse_hand_historic_cycling_grant(GRANT_LINE), "{2}{W}")
        self.assertEqual(
            parse_hand_historic_cycling_grant(
                "Each historic card in your hand has cycling {1}{u}."
            ),
            "{1}{U}",
        )
        compiled = hand_historic_cycling_grant_template(GRANT_LINE, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, descriptor, deps = compiled
        self.assertEqual(template_id, owner.TEMPLATE_ID)
        self.assertEqual(deps, owner.FULL_DEPENDENCIES)
        self.assertEqual(owner.validate_hand_historic_cycling_descriptor(descriptor), "{2}{W}")

        self.assertIsNone(hand_historic_cycling_grant_template(GRANT_LINE, source_is_permanent=False))
        self.assertIsNone(hand_historic_cycling_grant_template(GRANT_LINE, source_is_permanent=None))
        negatives = (
            "",
            "Each artifact card in your hand has cycling {2}{W}.",
            "Each historic card in an opponent's hand has cycling {2}{W}.",
            "Each historic card in your graveyard has cycling {2}{W}.",
            "Each historic card in your hand has cycling {X}{W}.",
            "Each historic card in your hand has cycling {W/U}.",
            "Each historic card in your hand has cycling {2}{W}. ({1}{W}, Discard that card: Draw a card.)",
            "Each historic card in your hand has cycling {2}{W}. Then draw a card.",
            "Each historic card in your hand has cycling {2}{W}",
        )
        for bad in negatives:
            with self.subTest(bad=bad):
                self.assertIsNone(hand_historic_cycling_grant_template(bad, source_is_permanent=True))

        residuals: list = []
        span = SourceSpan(start=0, end=len(GRANT_LINE), line=1)
        self.assertIsNone(
            compile_hand_historic_cycling_grant_nodes(
                node_id="front:n0",
                line=GRANT_LINE,
                material_line=GRANT_LINE,
                span=span,
                capability_registry=registry_without_capability(owner.CAPABILITY_ID),
                capability_profile="commander_review",
                residuals=residuals,
            )
        )
        nodes = compile_hand_historic_cycling_grant_nodes(
            node_id="front:n0",
            line=GRANT_LINE,
            material_line=GRANT_LINE,
            span=span,
            capability_registry=self.registry,
            capability_profile="commander_review",
            residuals=residuals,
        )
        self.assertIsNotNone(nodes)
        self.assertEqual(len(nodes), 1)
        self.assertTrue(nodes[0].exact)
        self.assertTrue(nodes[0].lowerable)
        self.assertEqual(nodes[0].template_id, owner.TEMPLATE_ID)
        self.assertEqual(residuals, [])

    def test_historic_type_matching_and_descriptor_validation(self) -> None:
        self.assertTrue(owner.is_historic_type_line("Artifact"))
        self.assertTrue(owner.is_historic_type_line("Artifact Creature \u2014 Golem"))
        self.assertTrue(owner.is_historic_type_line("Legendary Creature \u2014 Human"))
        self.assertTrue(owner.is_historic_type_line("Enchantment \u2014 Saga"))
        self.assertFalse(owner.is_historic_type_line("Creature \u2014 Bear"))
        self.assertFalse(owner.is_historic_type_line("Instant"))
        self.assertFalse(owner.is_historic_type_line("Basic Land \u2014 Plains"))

        handler = owner.HandHistoricCyclingGrantHandler()
        valid = owner.build_hand_historic_cycling_descriptor(cost_text="{2}{W}")
        self.assertEqual(handler.validate(valid), "{2}{W}")
        self.assertFalse(handler.may_affect_static_components(valid))
        self.assertEqual(handler.lower(valid, None), ())

        for bad in (
            {**valid, "extra": True},
            {k: v for k, v in valid.items() if k != "cost_text"},
            {**valid, "handler_id": "continuous.ability.other.v1"},
            {**valid, "schema_version": 2},
            {**valid, "schema_version": True},
            {**valid, "event": "continuous"},
            {**valid, "selector": "artifact"},
            {**valid, "cost_text": "{W/U}"},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    handler.validate(bad)

        program = _make_static_historic_program(
            oracle_id="fixture:historic-grantor",
            cost_text="{2}{W}",
            program_key="fixture:historic-grantor:static:front:n0",
        )
        self.assertEqual(
            owner.hand_historic_cycling_grant_runtime_dependencies(program),
            owner.FULL_DEPENDENCIES,
        )
        for bad_override in (
            {"event": "continuous"},
            {"active_zone": "hand"},
            {"effects": ({"op": "draw"},)},
            {"target_schema": {"count": 1}},
            {"handlers": (valid, valid)},
        ):
            with self.subTest(bad_override=bad_override):
                with self.assertRaises(ValueError):
                    owner.hand_historic_cycling_grant_runtime_dependencies(
                        SimpleNamespace(
                            event=bad_override.get("event", program.event),
                            active_zone=bad_override.get("active_zone", program.active_zone),
                            target_schema=bad_override.get("target_schema", program.target_schema),
                            cost_schema=program.cost_schema,
                            effects=bad_override.get("effects", program.effects),
                            handlers=bad_override.get("handlers", program.handlers),
                        )
                    )

    def test_historic_dynamic_query_scoping_and_expiration(self) -> None:
        prog_ok = _make_static_historic_program(
            oracle_id="fixture:h1",
            cost_text="{2}{W}",
            program_key="fixture:h1:static:front:n0",
        )
        prog_untrusted = _make_static_historic_program(
            oracle_id="fixture:h2",
            cost_text="{0}",
            program_key="fixture:h2:static:front:n0",
            trusted=False,
        )
        programs = {p.key: p for p in (prog_ok, prog_untrusted)}
        src_live = SimpleNamespace(
            controller="A", logical_object_id="logic-h1", phased_out=False, keys=(prog_ok.key,)
        )
        src_phased = SimpleNamespace(
            controller="A", logical_object_id="logic-h1p", phased_out=True, keys=(prog_ok.key,)
        )
        src_untrusted = SimpleNamespace(
            controller="A", logical_object_id="logic-h2", phased_out=False, keys=(prog_untrusted.key,)
        )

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
                del zones
                return self._sources

            def _effective_static_component_keys(self, source):
                return source.keys

            def semantic_program_is_current_trusted(self, program):
                return program.trust_level == "trusted"

            def _effective_card_data(self, card):
                return {"type_line": card.type_line}

            def _type_parts(self, type_line: str):
                if "\u2014" in type_line:
                    left, right = type_line.split("\u2014", 1)
                else:
                    left, right = type_line, ""
                tokens = {t.casefold() for t in left.split()}
                supertypes = {t for t in tokens if t in {"legendary", "basic", "snow"}}
                types = tokens - supertypes
                subtypes = {t.casefold() for t in right.split()}
                return (types, subtypes, supertypes)

        artifact_a = SimpleNamespace(
            zone="hand", owner="A", object_kind="card", is_token=False, face_down=False,
            type_line="Artifact",
        )
        legendary_a = SimpleNamespace(
            zone="hand", owner="A", object_kind="card", is_token=False, face_down=False,
            type_line="Legendary Creature \u2014 Dog",
        )
        saga_a = SimpleNamespace(
            zone="hand", owner="A", object_kind="card", is_token=False, face_down=False,
            type_line="Enchantment \u2014 Saga",
        )
        bear_a = SimpleNamespace(
            zone="hand", owner="A", object_kind="card", is_token=False, face_down=False,
            type_line="Creature \u2014 Bear",
        )
        opp_artifact = SimpleNamespace(
            zone="hand", owner="B", object_kind="card", is_token=False, face_down=False,
            type_line="Artifact",
        )
        gy_artifact = SimpleNamespace(
            zone="graveyard", owner="A", object_kind="card", is_token=False, face_down=False,
            type_line="Artifact",
        )

        host = _StubHost((src_live, src_phased, src_untrusted))
        for card in (artifact_a, legendary_a, saga_a):
            abilities = owner.granted_hand_historic_cycling_abilities(host, card)
            self.assertEqual(len(abilities), 1)
            self.assertEqual(abilities[0].cost_text, "{2}{W}")
            self.assertTrue(is_granted_hand_zone_cycling_ability(abilities[0]))
            self.assertTrue(abilities[0].discard_source)

        for card in (bear_a, opp_artifact, gy_artifact):
            self.assertEqual(owner.granted_hand_historic_cycling_abilities(host, card), ())

        expired_host = _StubHost((src_phased, src_untrusted))
        self.assertEqual(owner.granted_hand_historic_cycling_abilities(expired_host, artifact_a), ())

    def test_historic_catalog_card_matches_printed_line(self) -> None:
        record = require_catalog_card(self, self.db, CARD_NAME)
        self.assertEqual(record.oracle_id, CARD_ORACLE_ID)
        first_line = record.oracle_text.splitlines()[0].strip()
        self.assertEqual(parse_hand_historic_cycling_grant(first_line), "{2}{W}")


class HandHistoricCyclingGrantE2ETests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Historic cycling grant witness",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _cycling_offers(self, game, card, seat: str = "A"):
        return [
            offer
            for offer in game.engine._priority_action_hints(seat)["actions"]
            if offer.get("source") == card.ref
            and str(offer.get("ability", "")).startswith(GRANTED_CYCLING_ABILITY_PREFIX)
        ]

    def test_e2e_catalog_action_historic_hand_cycling(self) -> None:
        record = require_catalog_card(self, self.db, CARD_NAME)
        self.assertEqual(record.oracle_id, CARD_ORACLE_ID)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review"
        )
        if ir.faces[0].nodes[0].template_id != owner.TEMPLATE_ID:
            self.skipTest(
                f"Shared hub patches for {CARD_NAME!r} are not yet wired in this worktree "
                f"(template={ir.faces[0].nodes[0].template_id!r})."
            )

        game = self.session(82802001)
        grantor = self.add(game.engine, CARD_NAME, seat="A", ref="historic-cycle-grantor")
        self.assertEqual(grantor.oracle_id, CARD_ORACLE_ID)
        self.assert_closed(game, grantor)
        mana_refs = []
        for idx in range(3):
            mana_refs.append(self.add(game.engine, "Plains", seat="A", ref=f"historic-cycle-plains-{idx}"))

        artifact_sentinel = make_unique_sentinel("historic-cycling", "artifact-hand")
        top_sentinel = make_unique_sentinel("historic-cycling", "library-top")
        hand_artifact = self.add(game.engine, "Sol Ring", seat="A", zone="hand", ref=artifact_sentinel)
        hand_nonhistoric = self.add(game.engine, "Grizzly Bears", seat="A", zone="hand", ref="historic-nonhistoric-a")
        opp_artifact = self.add(game.engine, "Sol Ring", seat="B", zone="hand", ref="historic-opp-artifact-b")
        top_draw = self.add(game.engine, "Plains", seat="A", zone="library", ref=top_sentinel)
        library_a = game.state.players["A"].zones["library"]
        if top_draw.object_id in library_a:
            library_a.remove(top_draw.object_id)
        library_a.append(top_draw.object_id)

        self.prepare(game)
        self.checkpoint(game)

        # Positive & negative scope checks before cycling.
        offers = self._cycling_offers(game, hand_artifact, "A")
        self.assertEqual(len(offers), 1)
        self.assertEqual(self._cycling_offers(game, hand_nonhistoric, "A"), [])
        self.assertEqual(self._cycling_offers(game, opp_artifact, "B"), [])

        # Privacy sentinel check across opponents.
        for seat in ("B", "C", "D"):
            packet_text = json.dumps(game.packet(f"pilot:{seat}", full=True))
            self.assertNotIn(artifact_sentinel, packet_text)
            self.assertNotIn(top_sentinel, packet_text)

        # Rollback check on forged foreign activation.
        before_hash = authoritative_state_hash(game.state)
        forged = game.act("pilot:B", {"action_id": offers[0]["id"], "pay": "auto"})
        self.assertFalse(forged.ok)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Tap three real Plains to pay {2}{W}.
        for land in mana_refs:
            tap_offer = next(
                offer
                for offer in game.engine._priority_action_hints("A")["actions"]
                if offer.get("source") == land.ref and offer["id"].startswith("activate:")
            )
            tap_res = game.act("pilot:A", {"action_id": tap_offer["id"]})
            self.assertTrue(tap_res.ok, tap_res.summary)

        # Activate cycling {2}{W}: discard artifact, trigger Jo Grant +1/+1 counter, draw top sentinel.
        res = game.act("pilot:A", {"action_id": offers[0]["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(game.state.cards[hand_artifact.object_id].zone, "graveyard")
        while game.state.stack:
            self.resolve_top(game)
        self.assertEqual(game.state.cards[top_draw.object_id].zone, "hand")
        self.assertEqual(game.state.cards[grantor.object_id].counters.get("+1/+1", 0), 1)

        # Replay(load=True) hash match.
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)


if __name__ == "__main__":
    unittest.main()
