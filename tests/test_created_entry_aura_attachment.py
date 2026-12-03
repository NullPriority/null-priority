"""Native rules evidence for a created token and its entering Aura."""

from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import SimpleEnchantSpec, ability_fragment_to_dict
from quorune.aura.runtime import legal_aura_target_refs
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import rulings_source_hash
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.semantics import SemanticProgram
from scripts.build_test_database import build_fixture_database


class CreatedEntryAuraAttachmentTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "entry-aura-attachment.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixtures / "created-entry-aura-attachment-cards.json",
            fixtures / "controlled-aura-receiver-base-characteristics-cards.json",
            fixtures / "controller-land-set-phase-out-cards.json",
            fixtures / "fixed-basic-land-token-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Created entry Aura attachment", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def birds(self, game):
        return [card for card in game.state.cards.values()
                if card.zone == "battlefield" and card.is_token and card.printed_name == "Bird Token"]

    def begin(self, seed, *, split_control=False, enchant_land=False, remove_aura=False):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Trial Enchantment Watcher")
        aura = self.add(game.engine, "Wild Growth" if enchant_land else "Pacifism", zone="hand")
        target = self.add(game.engine, "Forest" if enchant_land else "Grizzly Bears", seat="C")
        theft = None
        for card in (source, aura, target):
            self.assert_closed(game, card)
        if split_control:
            theft = self.add(game.engine, "Steal Enchantment", seat="B", zone="hand")
            for card in (theft, self.add(game.engine, "Vedalken Orrery", seat="B"),
                         self.add(game.engine, "Parallel Lives")):
                self.assert_closed(game, card)
            game.state.players["B"].mana_pool.update({"U": 3, "C": 3})
        remover = self.add(game.engine, "Disenchant", seat="B", zone="hand") if remove_aura else None
        if remover is not None:
            self.assert_closed(game, remover)
            game.state.players["B"].mana_pool.update({"W": 1, "C": 1})
        self.prepare(game, mana={"C": 3, "W": 1, "G": 1})
        self.checkpoint(game)
        self.cast(game, "A", aura, [target.ref])
        self.resolve_top(game)
        self.assertEqual(target.object_id, game.state.cards[aura.object_id].attached_to)
        trigger, = game.state.stack
        self.assertEqual(source.object_id, trigger.source_object_id)
        self.assertEqual([], self.birds(game))
        self.assertFalse(trigger.targets)
        if theft is not None:
            self.cast(game, "B", theft, [aura.ref])
            self.resolve_top(game)
            self.assertEqual("B", game.state.cards[aura.object_id].controller)
            self.assertEqual(trigger.ref, game.state.stack[-1].ref)
        if remover is not None:
            self.cast(game, "B", remover, [aura.ref])
            self.resolve_top(game)
            self.assertEqual(trigger.ref, game.state.stack[-1].ref)
        return game, aura, target

    def act(self, game, seat, **choice):
        response = game.act("pilot:" + seat, {"action_id": "choose", **choice})
        self.assertTrue(response.ok, response.summary)

    def reject(self, game, seat, **choice):
        before = authoritative_state_hash(game.state)
        response = game.act("pilot:" + seat, {"action_id": "choose", **choice})
        self.assertFalse(response.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_single_result_is_optional_and_replays(self):
        for attach in (False, True):
            with self.subTest(attach=attach):
                game, aura, target = self.begin(176113901 + int(attach))
                pending = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, list(pending.actors)))
                bird, = self.birds(game)
                schema = pending.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
                self.assertEqual([bird.ref], list(schema["legal_refs"]))
                game = self.replay(game, load=True)
                self.reject(game, "A", objects=[target.ref])
                self.reject(game, "B", objects=[bird.ref])
                self.act(game, "A", objects=[bird.ref] if attach else [])
                self.assertIsNone(self.resolve(game))
                expected = bird.object_id if attach else target.object_id
                self.assertEqual(expected, game.state.cards[aura.object_id].attached_to)
                self.assertEqual(1, len(self.birds(game)))
                self.replay(game, load=True)


    def test_two_created_tokens_keep_consent_and_aura_control_distinct(self):
        game, aura, target = self.begin(176113902, split_control=True)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, list(pending.actors)))
        schema = pending.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
        self.assertEqual(["apply", "decline"], list(schema.get("legal_values", ())))
        cats = self.birds(game)
        self.assertEqual(2, len(cats))
        self.assertTrue(all(cat.controller == "A" for cat in cats))
        self.assertEqual(target.object_id, game.state.cards[aura.object_id].attached_to)
        game = self.replay(game, load=True)
        self.reject(game, "B", choice="apply")
        self.act(game, "A", choice="apply")
        pending = game.state.pending_decision
        self.assertEqual(("semantic.choice", ["B"]), (pending.kind, list(pending.actors)))
        schema = pending.payload_by_actor["B"]["legal_actions"][0]["choice_schema"]
        self.assertEqual({cat.ref for cat in cats}, set(schema["legal_refs"]))
        for seat in "ACD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        game = self.replay(game, load=True)
        self.reject(game, "A", objects=[cats[1].ref])
        self.reject(game, "B", objects=[])
        self.reject(game, "B", objects=[target.ref])
        self.act(game, "B", objects=[cats[1].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(cats[1].object_id, game.state.cards[aura.object_id].attached_to)
        self.assertEqual("B", game.state.cards[aura.object_id].controller)
        self.assertEqual(2, len(self.birds(game)))
        self.replay(game, load=True)

    def test_incompatible_land_aura_preserves_creation_without_a_choice(self):
        game, aura, target = self.begin(176113903, enchant_land=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, len(self.birds(game)))
        self.assertEqual(target.object_id, game.state.cards[aura.object_id].attached_to)
        self.replay(game, load=True)


    def test_departed_aura_preserves_creation_without_an_attachment_choice(self):
        game, aura, _ = self.begin(176113904, remove_aura=True)
        self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, len(self.birds(game)))
        self.assertIsNone(game.state.cards[aura.object_id].attached_to)
        self.replay(game, load=True)

    def test_combining_distinct_chooser_roles_fails_the_native_witness(self):
        from quorune.semantic_choices import created_entry_aura_attachment as handler

        with patch.object(handler, "_requires_distinct_chooser", return_value=False), self.assertRaises(AssertionError):
            self.test_two_created_tokens_keep_consent_and_aura_control_distinct()

    def test_entry_attachment_requires_the_exact_untargeted_enchantment_event(self):
        card = self.db.lookup("Trial Enchantment Watcher", fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        original, = (node for face in ir.faces for node in face.nodes if node.event == "permanent.enter")
        self.assertIsNone(original.target_schema)
        for old, new in (
            ("an enchantment you control", "an artifact you control"),
            ("a 1/2 blue Bird creature token with flying", "a Treasure token"),
            ("you may attach", "attach"),
        ):
            with self.subTest(variant=new):
                variant = replace(card, oracle_text=card.oracle_text.replace(old, new), raw={})
                changed = compile_oracle_card(variant, capability_registry=self.registry, capability_profile="commander_review")
                self.assertNotEqual("exact", changed.status)
                self.assertTrue(changed.material_residuals)


class SyntheticOccurrenceAuraAttachmentTests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = False
    arrival_capability = "attachment.aura.optional_committed_creature_arrival"

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        root = Path(cls.temporary.name)
        definitions = (
            ("Fixture Ribbon Captain", "Legendary Creature — Advisor", "{1}", ()),
            ("Fixture Ribbon Ground", "Basic Land — Plains", "", ()),
            ("Fixture Ribbon Anchor", "Creature — Scout", "{1}", ()),
            ("Fixture Ribbon Visitor", "Creature — Scout", "{1}", ("Shroud",)),
            ("Fixture Ribbon", "Enchantment — Aura", "{1}", ()),
            ("Fixture Ribbon Reply", "Instant", "{1}", ()),
        )
        cards = [{
            "oracle_id": f"00000000-0000-4000-9000-26530000000{index}",
            "name": name, "type_line": kind, "mana_cost": mana, "cmc": int(bool(mana)),
            "oracle_text": "", "layout": "normal", "colors": [], "color_identity": ["W"],
            "legalities": {"commander": "legal"}, "keywords": list(keywords),
            **({"power": "1", "toughness": "2"} if "Creature" in kind else {}),
        } for index, (name, kind, mana, keywords) in enumerate(definitions)]
        fixture = root / "synthetic-occurrence-aura.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
        path = root / "synthetic-occurrence-aura.sqlite3"
        build_fixture_database(fixture, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_text(encoding="utf-8"))
        if not any(row["id"] == cls.arrival_capability for row in raw["capabilities"]):
            donor = next(row for row in raw["capabilities"] if row["id"] == "attachment.aura.simple_object")
            raw["capabilities"].append({**donor, "id": cls.arrival_capability})
        cls.arrival_registry = CapabilityRegistry(raw)
        cls.arrival_registry.mark_evidence_verified("0" * 64)
        cls.deck = DeckDefinition(
            "Synthetic ribbon deck",
            [DeckEntry("Fixture Ribbon Captain", 1, "commander"), DeckEntry("Fixture Ribbon Ground", 30)],
            ["Fixture Ribbon Captain"],
        )

    def _source_provenance(self, card):
        record = self.db.by_oracle_id(card.oracle_id)
        return {
            "source_oracle_hash": sha256(record.oracle_text.encode("utf-8")).hexdigest(),
            "source_rulings_hash": rulings_source_hash(self.db, record),
            "authored_by": "test_fixture", "review_status": "reviewed",
        }

    def _prepared_ribbon(self, seed):
        game = self.session(seed)
        engine = game.engine
        aura = self.add(engine, "Fixture Ribbon", zone="hand")
        anchor = self.add(engine, "Fixture Ribbon Anchor")
        entrant = self.add(engine, "Fixture Ribbon Visitor", zone="hand")
        reply = self.add(engine, "Fixture Ribbon Reply", seat="B", zone="hand")
        capabilities = ["attachment.aura.simple_object"]
        enchant = SemanticProgram(
            key=f"{aura.oracle_id}:static:front:n1",
            label="Synthetic Ribbon's typed enchant restriction",
            oracle_id=aura.oracle_id, ability_id="static:front:n1",
            active_zone="battlefield", event="continuous", trust_level="trusted",
            provenance=self._source_provenance(aura),
            tests=["test_synthetic_ribbon_revalidates_exact_entrant_and_locked_chooser"],
            handlers=[{
                "handler_id": "ability.static.enchant.v1", "schema_version": 1, "event": "continuous",
                "fragment": ability_fragment_to_dict(SimpleEnchantSpec("creature")),
            }],
            capability_dependencies=capabilities,
            capability_closure=self.registry.closure(capabilities, profile="commander_review").to_dict(),
        )
        engine.semantics.put(enchant)
        self.assertTrue(engine.semantic_program_is_current_trusted(enchant))
        self.assertEqual(SimpleEnchantSpec("creature"), engine._compiled_enchant_spec(aura))
        game.state.players["B"].mana_pool["C"] = 4
        self.prepare(game, mana={"C": 5})
        return game, aura, anchor, entrant, reply

    def _install_arrival(self, game, aura):
        ability = SemanticProgram(
            key=f"{aura.oracle_id}:trigger:front:n2", label="Synthetic ribbon arrival",
            oracle_id=aura.oracle_id, ability_id="trigger:front:n2",
            active_zone="battlefield", event="creature.enter",
            event_condition={"field": "token", "op": "in", "value": [False, True]},
            effects=[{
                "op": "offer_optional_effect", "player": "$controller",
                "effects": [{
                    "op": "attach", "attachment_kind": "aura",
                    "source": "$source.zone_object", "target": "$event.entry_object",
                    "entry_aura_attachment_version": 1,
                }],
            }],
            coverage=[
                "cr-701-3-attach", "cr-603-handling-triggered-abilities",
                "trigger-event-normalized-zone-change", "current_ability_fragment_required",
            ],
        )
        registry = self.arrival_registry
        profile = "commander_review"
        dependencies = bind_semantic_program_runtime(
            ability, capability_registry=registry, profile=profile,
        )["required_registered_capabilities"]
        self.assertIn(self.arrival_capability, dependencies)
        ability = replace(
            ability, trust_level="trusted", provenance=self._source_provenance(aura),
            tests=["test_synthetic_ribbon_revalidates_exact_entrant_and_locked_chooser"],
            capability_dependencies=dependencies,
            capability_closure=registry.closure(dependencies, profile=profile).to_dict(),
        )
        valid = bind_semantic_program_runtime(ability, capability_registry=registry, profile=profile)
        self.assertTrue(valid["strict"], valid["blockers"])
        for malformed in (replace(ability, event="permanent.enter"), replace(ability, event_condition=None)):
            denied = bind_semantic_program_runtime(malformed, capability_registry=registry, profile=profile)
            self.assertFalse(denied["strict"])
        game.engine.semantics.put(ability)
        self.assertTrue(game.engine.semantic_program_is_current_trusted(ability))
        return ability

    def _reply_program(self, game, reply, *, effect, target_schema=None):
        game.engine.semantics.put(SemanticProgram(
            key=f"{reply.oracle_id}:spell:front", label="Synthetic ribbon reply",
            oracle_id=reply.oracle_id, ability_id="spell:front",
            target_schema=target_schema, effects=[effect],
        ))

    def _actual_arrival(self, game, aura, anchor, entrant, ability):
        self.checkpoint(game)
        self.cast(game, "A", aura, [anchor.ref])
        self.resolve_top(game)
        self.assertEqual(anchor.object_id, game.state.cards[aura.object_id].attached_to)
        self.cast(game, entrant.owner, entrant)
        self.resolve_top(game)
        trigger, = [item for item in game.state.stack if item.semantic_key == ability.key]
        self.assertEqual(("A", "creature.enter"), (trigger.controller, trigger.context["event"]))
        self.assertEqual([], trigger.targets)
        self.assertEqual(game.state.cards[aura.object_id].logical_object_id,
                         trigger.context["source_logical_object_id"])
        self.assertEqual(game.state.cards[entrant.object_id].logical_object_id,
                         trigger.context["card_object_identity"])
        return trigger

    def test_synthetic_ribbon_revalidates_exact_entrant_and_locked_chooser(self):
        for apply in (False, True):
            with self.subTest(apply=apply):
                game, aura, anchor, entrant, reply = self._prepared_ribbon(26530201 + apply)
                ability = self._install_arrival(game, aura)
                self._reply_program(game, reply, effect={
                    "op": "gain_control", "card": "$target.0", "controller": "$controller",
                    "duration": "until_end_of_turn", "source": "$source",
                }, target_schema={"zones": ["battlefield"], "categories": ["permanent"], "count": 1})
                self._actual_arrival(game, aura, anchor, entrant, ability)
                self.cast(game, "B", reply, [aura.ref])
                self.resolve_top(game)
                current = game.state.cards[aura.object_id]
                self.assertEqual("B", current.controller)
                spec = SimpleEnchantSpec("creature")
                self.assertNotIn(entrant.ref, legal_aura_target_refs(game.engine, current, spec, controller="B", as_target=True))
                self.assertIn(entrant.ref, legal_aura_target_refs(game.engine, current, spec, controller="B", as_target=False))

                pending = self.resolve(game)
                self.assertEqual(("semantic.choice", ("A",)), (pending.kind, tuple(pending.actors)))
                self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
                game = self.replay(game, load=True)
                response = {"action_id": "choose", "choice": "apply" if apply else "decline"}
                prior = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", response).ok)
                self.assertEqual(prior, authoritative_state_hash(game.state))
                illegal = game.act("pilot:A", {"action_id": "choose", "choice": "replace_recipient"})
                self.assertFalse(illegal.ok)
                self.assertEqual(prior, authoritative_state_hash(game.state))
                actual = game.act("pilot:A", response)
                self.assertTrue(actual.ok, actual.summary)
                self.assertIsNone(self.resolve(game))
                expected = entrant.object_id if apply else anchor.object_id
                self.assertEqual(expected, game.state.cards[aura.object_id].attached_to)
                self.replay(game, load=True)

    def test_synthetic_ribbon_leaves_stale_source_and_entrant_untouched(self):
        for stale_aura in (False, True):
            with self.subTest(stale_aura=stale_aura):
                game, aura, anchor, entrant, reply = self._prepared_ribbon(26530203 + stale_aura)
                ability = self._install_arrival(game, aura)
                removed = aura if stale_aura else entrant
                self._reply_program(game, reply, effect={"op": "bounce", "card": removed.ref})
                self._actual_arrival(game, aura, anchor, entrant, ability)
                original = game.state.cards[removed.object_id].logical_object_id
                self.cast(game, "B", reply)
                self.resolve_top(game)
                current = game.state.cards[removed.object_id]
                self.assertEqual("hand", current.zone)
                self.assertNotEqual(original, current.logical_object_id)
                game = self.replay(game, load=True)
                if stale_aura:
                    game.engine.move_card(
                        aura.object_id, "battlefield", controller="A", aura_target_ref=anchor.ref,
                        aura_enchant_spec=SimpleEnchantSpec("creature"), reason="Prepared synthetic Aura reentry",
                    )
                    current_aura = game.state.cards[aura.object_id]
                    self.assertEqual("battlefield", current_aura.zone)
                    self.assertEqual(anchor.object_id, current_aura.attached_to)
                    self.assertNotEqual(original, current_aura.logical_object_id)
                    self.prepare(game)
                    self.checkpoint(game)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(anchor.object_id, game.state.cards[aura.object_id].attached_to)
                self.replay(game, load=True)


    def test_synthetic_ribbon_rejects_other_aura_and_hides_foreign_hand(self):
        from quorune.attachments import attach_objects
        from quorune.continuous_effect_state import ResolutionEffectSource
        from quorune.model import CardInstance
        from quorune.rules import entry_aura_attachment as owner

        game, aura, anchor, entrant, _reply = self._prepared_ribbon(26530205)
        hidden = self.add(game.engine, "Fixture Ribbon Reply", seat="C", zone="hand", ref="hidden-ribbon-reply")
        ability = self._install_arrival(game, aura)
        trigger = self._actual_arrival(game, aura, anchor, entrant, ability)
        rows = game.state.cards
        other = CardInstance(
            object_id="fixture:other-ribbon", ref="other-ribbon", oracle_id=aura.oracle_id,
            printed_name=aura.printed_name, owner="B", controller="B", zone="battlefield",
            zone_timestamp=game.engine._next_zone_timestamp(),
            known_to=list(game.engine.seats), revealed_to=list(game.engine.seats),
        )
        rows[other.object_id] = other
        game.state.players["B"].zones["battlefield"].append(other.object_id)
        attach_objects(rows, other, anchor, source_timestamp=other.zone_timestamp, players=game.state.players)
        self.checkpoint(game)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ("A",)), (pending.kind, tuple(pending.actors)))
        visible = game.packet("pilot:A", full=True)
        self.assertNotIn(hidden.ref, json.dumps(visible))
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        self.assertIn(hidden.ref, json.dumps(game.packet("pilot:C", full=True)))

        source_context = ResolutionEffectSource(stack_ref=trigger.ref).to_dict()
        effect = {
            **owner.entry_aura_attachment_effect(),
            "source": aura.ref, "target": entrant.ref, "_runtime_source": source_context,
        }
        before = authoritative_state_hash(game.state)
        self.assertEqual(aura.ref, owner.revalidate_entry_aura_attachment(game.engine, effect, actor="A")["source"])
        substituted = {**effect, "source": other.ref}
        with self.assertRaisesRegex(ValueError, "changed one of its original objects"):
            owner.revalidate_entry_aura_attachment(game.engine, substituted, actor="A")
        self.assertEqual(before, authoritative_state_hash(game.state))

        with patch.object(owner, "_live_pair", return_value=(other.ref, entrant.ref)):
            mutant = owner.revalidate_entry_aura_attachment(game.engine, substituted, actor="A")
        self.assertEqual(other.ref, mutant["source"])
        self.assertEqual(before, authoritative_state_hash(game.state))

        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_text(encoding="utf-8"))
        raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] != self.arrival_capability]
        withdrawn = CapabilityRegistry(raw)
        self.assertIn("missing:" + self.arrival_capability,
                      withdrawn.closure(ability.capability_dependencies, profile="commander_review").blockers)
        self.assertFalse(bind_semantic_program_runtime(
            ability, capability_registry=withdrawn, profile="commander_review",
        )["strict"])

        result = game.act("pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(entrant.object_id, game.state.cards[aura.object_id].attached_to)
        self.assertEqual(anchor.object_id, game.state.cards[other.object_id].attached_to)
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
