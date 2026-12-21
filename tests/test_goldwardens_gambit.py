"""Tests for Goldwardens' Gambit (ONC) compiler wire spec, runtime, and rulings."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardRecord
from quorune.entity_models import CardInstance, Event, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.goldwardens_gambit_runtime import (
    GOLDWARDENS_GAMBIT_CAPABILITY,
    GOLDWARDENS_GAMBIT_EVENT,
    GOLDWARDENS_GAMBIT_HANDLER_ID,
    GOLDWARDENS_GAMBIT_NAME,
    GOLDWARDENS_GAMBIT_OP,
    GOLDWARDENS_GAMBIT_STATS_KEY,
    GOLDWARDENS_GAMBIT_TEMPLATE_ID,
    GoldwardensGambitChoiceHandler,
    GoldwardensGambitIntent,
    REBEL_TOKEN_CHARACTERISTICS,
    REBEL_TOKEN_COUNT,
    REBEL_TOKEN_NAME,
    bind_goldwardens_gambit_effect,
    describe_resolution_event,
    eligible_equipment_refs,
    resolve_goldwardens_gambit,
    validate_attachment_choices,
)

GOLDWARDENS_GAMBIT_ORACLE_ID = "cf113674-f809-4b97-9e8d-e22385446ddb"

ROOT = Path(__file__).resolve().parents[1]
FRAGMENT_PATH = ROOT / "tests" / "fixtures" / "cap-fragments" / "goldwardens_gambit.json"
PROFILE = "commander_review"

ORACLE_TEXT = (
    "Affinity for Equipment (This spell costs {1} less to cast for each "
    "Equipment you control.)\n"
    "Create five 2/2 red Rebel creature tokens. They gain haste until end of "
    "turn. For each of those tokens, you may attach an Equipment you control "
    "to it."
)


def _goldwardens_gambit_record() -> CardRecord:
    return CardRecord(
        oracle_id=GOLDWARDENS_GAMBIT_ORACLE_ID,
        name=GOLDWARDENS_GAMBIT_NAME,
        mana_cost="{6}{R}{R}",
        mana_value=8.0,
        type_line="Sorcery",
        oracle_text=ORACLE_TEXT,
        colors=("R",),
        color_identity=("R",),
        keywords=("Affinity",),
        layout="normal",
        power=None,
        toughness=None,
        loyalty=None,
        defense=None,
        produced_mana=(),
        released_at="2023-02-10",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


def _rebel_salvo_record() -> CardRecord:
    return CardRecord(
        oracle_id="a35b7fd3-fdef-4414-b720-978f7ce70bff",
        name="Rebel Salvo",
        mana_cost="{2}{R}",
        mana_value=3.0,
        type_line="Instant",
        oracle_text=(
            "Affinity for Equipment (This spell costs {1} less to cast for each "
            "Equipment you control.)\n"
            "Rebel Salvo deals 5 damage to target creature or planeswalker. "
            "That permanent loses indestructible until end of turn."
        ),
        colors=("R",),
        color_identity=("R",),
        keywords=("Affinity",),
        layout="normal",
        power=None,
        toughness=None,
        loyalty=None,
        defense=None,
        produced_mana=(),
        released_at="2023-02-10",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


def _registry_with_fragment() -> CapabilityRegistry:
    raw_base = read_capability_registry_document(
        ROOT / "quorune" / "rules" / "capability-registry.json"
    )
    raw_frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    existing_ids = {entry["id"] for entry in raw_base["capabilities"]}
    extra = [
        entry for entry in raw_frag["capabilities"] if entry["id"] not in existing_ids
    ]
    raw_base["capabilities"] = [*raw_base["capabilities"], *extra]
    reg = CapabilityRegistry(raw_base)
    reg._evidence_fingerprint = load_default_capability_registry().evidence_fingerprint
    return reg


def _make_card(
    ref: str,
    oid: str,
    *,
    owner: str = "p1",
    controller: str = "p1",
    zone: str = "battlefield",
    type_line: str = "Artifact \u2014 Equipment",
    phased_out: bool = False,
    attached_to: str | None = None,
    attachments: list[str] | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=f"oid-{ref}",
        printed_name=ref,
        owner=owner,
        controller=controller,
        zone=zone,
        phased_out=phased_out,
        attached_to=attached_to,
        attachments=list(attachments or []),
        annotations={"type_line": type_line},
    )
    return card


def _make_host(cards: dict[str, CardInstance]) -> SimpleNamespace:
    events: list[tuple[str, str, str, dict]] = []
    players = {
        "p1": SimpleNamespace(stats={}),
        "p2": SimpleNamespace(stats={}),
    }
    state = SimpleNamespace(
        turn_sequence=3,
        cards=cards,
        players=players,
        event_log=events,
    )
    host = SimpleNamespace(
        state=state,
        events=events,
        log_event=lambda actor, kind, text, details=None: events.append(
            (actor, kind, text, dict(details or {}))
        ),
    )
    return host


def _fake_create_tokens(created_calls: list[dict]):
    def _impl(host, controller, *, name, quantity, characteristics, temporary_keywords, reason):
        created_calls.append(
            {
                "controller": controller,
                "name": name,
                "quantity": quantity,
                "characteristics": dict(characteristics),
                "temporary_keywords": tuple(temporary_keywords),
                "reason": reason,
            }
        )
        refs: list[str] = []
        for idx in range(quantity):
            ref = f"T:rebel-{idx + 1}"
            oid = f"obj-rebel-{idx + 1}"
            token = CardInstance(
                object_id=oid,
                ref=ref,
                oracle_id=f"tok-{idx + 1}",
                printed_name=name,
                owner=controller,
                controller=controller,
                zone="battlefield",
                is_token=True,
                temporary_keywords=set(temporary_keywords),
                annotations={
                    "type_line": characteristics["type_line"],
                    "colors": list(characteristics["colors"]),
                    "power": characteristics["power"],
                    "toughness": characteristics["toughness"],
                    "temporary_keywords": list(temporary_keywords),
                },
            )
            host.state.cards[oid] = token
            refs.append(ref)
        return refs

    return _impl


class DistinctEquipmentCastTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tempfile import TemporaryDirectory
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "distinct-equipment.sqlite3"
        build_fixture_database([ROOT / "tests" / "fixtures" / name for name in (
            "bound-effect-program-cards.json", "controlled-attachment-batch-cards.json",
            "goldwardens-equipment.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Equipment choices", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_production_preflight(self):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight

        deck = DeckDefinition("Equipment choices", [DeckEntry(GOLDWARDENS_GAMBIT_NAME)], [])
        row, = semantic_preflight(self.db, deck)["cards"]
        self.assertEqual("fully_playable", row["status"], row)
        self.assertTrue(row["card_program_strict_capability_ready"])

    def test_affinity_creates_rebels_then_attaches_distinct_equipment_together(self):
        from quorune.attachments import attach_objects
        from quorune.haste import has_effective_haste
        from quorune.record import authoritative_state_hash

        game = self.session(70302001)
        spell = self.add(game.engine, GOLDWARDENS_GAMBIT_NAME, zone="hand")
        former = self.add(game.engine, "Generic Bound Body")
        first, second = [self.add(game.engine, "Bonesplitter", ref=ref) for ref in ("blade-a", "blade-b")]
        foreign = self.add(game.engine, "Bonesplitter", ref="blade-c", seat="B")
        attach_objects(game.state.cards, first, former, source_timestamp=game.engine._next_zone_timestamp(),
                       players=game.state.players)
        self.assert_closed(game, spell)
        self.prepare(game, mana={"C": 4, "R": 2})
        self.checkpoint(game)
        self.cast(game, "A", spell)
        recipients = []
        for index, selected in enumerate((first, None, second)):
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            self.assertEqual(["pilot:A"], list(game.pending_principals()))
            packet = game.packet("pilot:A", full=True)["decision"]
            recipients.append(packet["ctx"]["recipient"])
            choice, = (action for action in packet["legal_actions"] if action["id"] == "choose")
            self.assertEqual({second.ref} if index else {first.ref, second.ref},
                             set(choice["choice_schema"]["legal_refs"]))
            self.assertEqual(former.object_id, game.state.cards[first.object_id].attached_to)
            self.assertIsNone(game.state.cards[second.object_id].attached_to)
            before = authoritative_state_hash(game.state)
            for seat, cards in (("D", []), ("A", [foreign.ref]), ("A", [first.ref, second.ref]),
                                ("A", [first.ref] if index else [former.ref])):
                result = game.act("pilot:" + seat, {"action_id": "choose", "cards": cards})
                self.assertFalse(result.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
            if index == 1:
                game = self.replay(game, load=True)
            result = game.act("pilot:A", {"action_id": "choose", "cards": [selected.ref] if selected else []})
            self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        tokens = {card.ref: card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"}
        self.assertEqual(5, len(tokens))
        self.assertEqual(3, len(set(recipients)))
        self.assertFalse(game.state.cards[former.object_id].attachments)
        for equipment, recipient in ((first, recipients[0]), (second, recipients[2])):
            self.assertEqual(tokens[recipient].object_id, game.state.cards[equipment.object_id].attached_to)
            self.assertEqual([equipment.object_id], tokens[recipient].attachments)
        for card in tokens.values():
            self.assertTrue(has_effective_haste(game.engine, card))
            data = game.engine._effective_card_data(card)
            self.assertIn("Rebel", data["type_line"])
            self.assertEqual(["R"], list(data["colors"]))
            self.assertEqual((4 if card.attachments else 2, 2),
                             tuple(game.engine._numeric_stat(card.object_id, k) for k in ("power", "toughness")))
        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "upkeep")
        self.assertFalse(any(has_effective_haste(game.engine, game.state.cards[c.object_id]) for c in tokens.values()))
        self.replay(game, load=True)


class GoldwardensGambitTests(unittest.TestCase):
    def test_compiler_fail_closed_without_fragment_cap(self) -> None:
        from tests.common import registry_without_capability

        withdrawn = registry_without_capability(GOLDWARDENS_GAMBIT_CAPABILITY)
        reg = withdrawn
        ir = compile_oracle_card(
            _goldwardens_gambit_record(),
            capability_registry=reg,
            capability_profile=PROFILE,
        )
        face = ir.faces[0]
        self.assertFalse(face.exact)
        self.assertEqual(len(face.nodes), 2)
        self.assertTrue(face.nodes[0].exact)
        self.assertEqual(face.nodes[0].template_id, "typed-affinity-effective-query-v2")
        self.assertEqual(face.nodes[0].mechanics, ("affinity",))
        self.assertFalse(face.nodes[1].exact)
        self.assertEqual(face.nodes[1].template_id, GOLDWARDENS_GAMBIT_TEMPLATE_ID)
        self.assertTrue(face.nodes[1].residual_ids)

    def test_compiler_exact_with_fragment_cap(self) -> None:
        reg = _registry_with_fragment()
        ir = compile_oracle_card(
            _goldwardens_gambit_record(),
            capability_registry=reg,
            capability_profile=PROFILE,
        )
        face = ir.faces[0]
        self.assertTrue(face.exact)
        self.assertEqual(face.residuals, ())
        self.assertEqual(len(face.nodes), 2)

        affinity_node, spell_node = face.nodes
        self.assertTrue(affinity_node.exact)
        self.assertEqual(affinity_node.template_id, "typed-affinity-effective-query-v2")
        self.assertEqual(affinity_node.mechanics, ("affinity",))
        self.assertEqual(affinity_node.residual_ids, ())

        self.assertTrue(spell_node.exact)
        self.assertEqual(spell_node.kind, "spell_ability")
        self.assertEqual(spell_node.active_zone, "stack")
        self.assertEqual(spell_node.template_id, GOLDWARDENS_GAMBIT_TEMPLATE_ID)
        self.assertTrue(spell_node.lowerable)
        self.assertFalse(spell_node.handlers)
        self.assertEqual("resolve", spell_node.event)
        self.assertEqual(spell_node.effects[0]["op"], GOLDWARDENS_GAMBIT_OP)
        self.assertEqual(spell_node.effects[0]["token_count"], REBEL_TOKEN_COUNT)
        self.assertTrue(spell_node.effects[0]["haste_until_eot"])
        self.assertTrue(spell_node.effects[0]["attach_distinct_equipment"])

    def test_affinity_for_equipment_sibling_exact(self) -> None:
        reg = _registry_with_fragment()
        gambit_ir = compile_oracle_card(
            _goldwardens_gambit_record(),
            capability_registry=reg,
            capability_profile=PROFILE,
        )
        salvo_ir = compile_oracle_card(
            _rebel_salvo_record(),
            capability_registry=reg,
            capability_profile=PROFILE,
        )
        self.assertEqual(
            gambit_ir.faces[0].nodes[0].template_id,
            salvo_ir.faces[0].nodes[0].template_id,
        )
        self.assertEqual(
            gambit_ir.faces[0].nodes[0].mechanics,
            salvo_ir.faces[0].nodes[0].mechanics,
        )
        self.assertTrue(gambit_ir.faces[0].nodes[0].exact)
        self.assertTrue(salvo_ir.faces[0].nodes[0].exact)

    def test_eligible_equipment_refs_filters_correctly(self) -> None:
        cards = {
            "e1": _make_card("E1", "e1", controller="p1"),
            "e2": _make_card("E2", "e2", controller="p1"),
            "opp": _make_card("OPP", "opp", controller="p2"),
            "art": _make_card("ART", "art", controller="p1", type_line="Artifact"),
            "gy": _make_card("GY", "gy", controller="p1", zone="graveyard"),
            "phased": _make_card("PH", "phased", controller="p1", phased_out=True),
        }
        host = _make_host(cards)
        self.assertEqual(eligible_equipment_refs(host, "p1"), ("E1", "E2"))

    def test_creates_five_rebel_tokens_with_haste_and_optional_attachments(self) -> None:
        eq1 = _make_card("EQ1", "obj-eq1", controller="p1")
        eq2 = _make_card("EQ2", "obj-eq2", controller="p1")
        host = _make_host({"obj-eq1": eq1, "obj-eq2": eq2})
        created_calls: list[dict] = []

        with patch("quorune.token_creation.create_tokens", side_effect=_fake_create_tokens(created_calls)):
            controller, details = resolve_goldwardens_gambit(
                host,
                controller="p1",
                source_ref="S:gambit",
                attachments={0: "EQ1", 2: "EQ2", 3: None},
            )

        self.assertEqual(controller, "p1")
        self.assertEqual(len(created_calls), 1)
        call = created_calls[0]
        self.assertEqual(call["name"], REBEL_TOKEN_NAME)
        self.assertEqual(call["quantity"], 5)
        self.assertEqual(call["characteristics"], REBEL_TOKEN_CHARACTERISTICS)
        self.assertEqual(call["temporary_keywords"], ("haste",))

        self.assertEqual(details["token_count"], 5)
        self.assertEqual(len(details["token_refs"]), 5)
        self.assertTrue(details["haste_until_eot"])
        self.assertEqual(len(details["attached"]), 2)
        self.assertEqual(eq1.attached_to, "obj-rebel-1")
        self.assertEqual(eq2.attached_to, "obj-rebel-3")
        self.assertEqual(host.state.cards["obj-rebel-1"].attachments, ["obj-eq1"])
        self.assertEqual(host.state.cards["obj-rebel-3"].attachments, ["obj-eq2"])
        self.assertEqual(host.state.cards["obj-rebel-2"].attachments, [])

    def test_simultaneous_detach_from_prior_hosts_and_attach(self) -> None:
        host_a = _make_card("HA", "obj-ha", controller="p1", type_line="Creature \u2014 Human", attachments=["obj-eq1", "obj-eq2"])
        eq1 = _make_card("EQ1", "obj-eq1", controller="p1", attached_to="obj-ha")
        eq2 = _make_card("EQ2", "obj-eq2", controller="p1", attached_to="obj-ha")
        host = _make_host({"obj-ha": host_a, "obj-eq1": eq1, "obj-eq2": eq2})
        created_calls: list[dict] = []

        with patch("quorune.token_creation.create_tokens", side_effect=_fake_create_tokens(created_calls)):
            _, details = resolve_goldwardens_gambit(
                host,
                controller="p1",
                source_ref="S:gambit",
                attachments={0: "EQ1", 4: "EQ2"},
            )

        self.assertEqual(host_a.attachments, [])
        self.assertEqual(eq1.attached_to, "obj-rebel-1")
        self.assertEqual(eq2.attached_to, "obj-rebel-5")
        self.assertEqual(
            [row["previous_host_object_id"] for row in details["attached"]],
            ["obj-ha", "obj-ha"],
        )

    def test_rejects_reusing_same_equipment_on_multiple_tokens(self) -> None:
        eq1 = _make_card("EQ1", "obj-eq1", controller="p1")
        host = _make_host({"obj-eq1": eq1})
        created_calls: list[dict] = []

        with patch("quorune.token_creation.create_tokens", side_effect=_fake_create_tokens(created_calls)):
            with self.assertRaises(SemanticNodeError):
                resolve_goldwardens_gambit(
                    host,
                    controller="p1",
                    source_ref="S:gambit",
                    attachments={0: "EQ1", 1: "EQ1"},
                )
        # Atomic: EQ1 must remain unattached.
        self.assertIsNone(eq1.attached_to)

    def test_rejects_opponent_controlled_equipment(self) -> None:
        opp_eq = _make_card("OPPEQ", "obj-opp-eq", controller="p2")
        tok = _make_card("T:rebel-1", "obj-r1", controller="p1", type_line="Creature \u2014 Rebel")
        host = _make_host({"obj-opp-eq": opp_eq, "obj-r1": tok})
        with self.assertRaises(SemanticNodeError):
            validate_attachment_choices(host, "p1", ("T:rebel-1",), {0: "OPPEQ"})

    def test_rejects_non_equipment_and_phased_out_and_bad_token_keys(self) -> None:
        art = _make_card("ART", "obj-art", controller="p1", type_line="Artifact")
        phased = _make_card("PH", "obj-ph", controller="p1", phased_out=True)
        eq1 = _make_card("EQ1", "obj-eq1", controller="p1")
        tok = _make_card("T:rebel-1", "obj-r1", controller="p1", type_line="Creature \u2014 Rebel")
        host = _make_host({"obj-art": art, "obj-ph": phased, "obj-eq1": eq1, "obj-r1": tok})

        with self.assertRaises(SemanticNodeError):
            validate_attachment_choices(host, "p1", ("T:rebel-1",), {0: "ART"})
        with self.assertRaises(SemanticNodeError):
            validate_attachment_choices(host, "p1", ("T:rebel-1",), {0: "PH"})
        with self.assertRaises(SemanticNodeError):
            validate_attachment_choices(host, "p1", ("T:rebel-1",), {5: "EQ1"})
        with self.assertRaises(SemanticNodeError):
            validate_attachment_choices(host, "p1", ("T:rebel-1",), {"T:other": "EQ1"})
        with self.assertRaises(SemanticNodeError):
            validate_attachment_choices(
                host,
                "p1",
                ("T:rebel-1",),
                [(0, "EQ1"), ("T:rebel-1", "EQ1")],
            )

    def test_handler_validate_lower_and_stack_binding(self) -> None:
        handler = GoldwardensGambitChoiceHandler()
        self.assertEqual(handler.handler_id, GOLDWARDENS_GAMBIT_HANDLER_ID)
        validated = handler.validate(
            {"op": GOLDWARDENS_GAMBIT_OP, "attachments": {0: "EQ1", 1: None}}
        )
        self.assertEqual(validated, ((0, "EQ1"),))

        ctx = SimpleNamespace(controller="p1", source_ref="S:gambit")
        intents = handler.lower(
            {"op": GOLDWARDENS_GAMBIT_OP, "attachments": {0: "EQ1"}},
            ctx,
        )
        self.assertEqual(
            intents,
            (
                GoldwardensGambitIntent(
                    controller="p1",
                    source_ref="S:gambit",
                    attachments=((0, "EQ1"),),
                    capability=GOLDWARDENS_GAMBIT_CAPABILITY,
                ),
            ),
        )

        item = StackItem(
            stack_id="stack-gambit",
            ref="S:gambit",
            kind="spell",
            controller="p1",
            label=GOLDWARDENS_GAMBIT_NAME,
            source_object_id="obj-gambit",
            card_object_id="obj-gambit",
        )
        bound = bind_goldwardens_gambit_effect(item, {"attachments": {2: "EQ2"}})
        self.assertEqual(bound.controller, "p1")
        self.assertEqual(bound.attachments, ((2, "EQ2"),))

    def test_handler_validate_rejects_invalid_descriptors(self) -> None:
        handler = GoldwardensGambitChoiceHandler()
        with self.assertRaises(SemanticNodeError):
            handler.validate(["not-a-mapping"])  # type: ignore[arg-type]
        with self.assertRaises(SemanticNodeError):
            handler.validate({"op": "wrong_op"})
        with self.assertRaises(SemanticNodeError):
            handler.validate({"attachments": [(0,)]})

    def test_describe_resolution_event_uses_entity_event(self) -> None:
        ev = describe_resolution_event(
            {"controller": "p1", "token_count": 5, "turn_sequence": 3, "attached": []}
        )
        self.assertIsInstance(ev, Event)
        self.assertEqual(ev.code, GOLDWARDENS_GAMBIT_EVENT)
        self.assertEqual(ev.actor, "p1")

    def test_resolution_records_deterministic_summary(self) -> None:
        host = _make_host({})
        created_calls: list[dict] = []
        with patch("quorune.token_creation.create_tokens", side_effect=_fake_create_tokens(created_calls)):
            resolve_goldwardens_gambit(host, controller="p1", source_ref="S:gambit")
        records = host.state.players["p1"].stats[GOLDWARDENS_GAMBIT_STATS_KEY]
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["token_count"], 5)
        self.assertEqual(records[0]["attached"], [])


if __name__ == "__main__":
    unittest.main()
