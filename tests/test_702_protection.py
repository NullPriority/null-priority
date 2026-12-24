"""Protection on live sources, bound source facts and actual damage and SBA paths."""

import scenario_protocol_fixture as scenario
from types import SimpleNamespace
import unittest

import test_ability_source_counter_targets as source_controls
import test_opponent_player_protection as opponents
import test_typed_ability_fragments as typed
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import (
    AbilityFragmentError,
    ProtectionQualityKind as Quality,
    ProtectionSpec,
    ability_fragment_from_dict,
    ability_fragment_to_dict,
    canonical_ability_fragments,
    parse_protection_line,
)
from quorune.attachments import attach_objects, attach_to_player
from quorune.aura import SimpleEnchantSpec
from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
from quorune.damage import commit_prepared_damage_batch, damage_proposal, prepare_damage_batch
from quorune.damage_source import DamageError, DamageSourceSnapshot
from quorune.effect_runtime.fractional_life import apply_life_loss
from quorune.effect_runtime.objects_stack_and_tokens import _apply_grant_keyword_until_end_of_turn
from quorune.protection import (
    ProtectionSource,
    ProtectionVerdict as Verdict,
    protection_fragments_to_dicts,
    protection_verdict,
    protection_verdict_for_damage,
    protection_verdict_for_ref,
)
from quorune.record import authoritative_state_hash
from quorune.rules.attachment_actions import equipment_attachment_is_legal
from quorune.rules.damage_snapshots import source_snapshot
from quorune.target_protection import TargetProtectionVerdict as Target
from quorune.target_protection_engine_adapter import target_protection_verdict_for_row
from quorune.target_source import (
    BOUND_TARGETING_SOURCE_VERSION,
    TARGETING_SOURCE_CONTEXT,
    TargetingSourceBinding,
    capture_targeting_source,
    pin_targeting_source_departures,
    stack_targeting_source,
)


def protected(*specs):
    return {"keywords": ["Protection"], "ability_fragments": protection_fragments_to_dicts(specs)}


def from_player(seat):
    return ProtectionSpec(Quality.PLAYER, seat, schema_version=4)


def named(name):
    return ProtectionSpec(Quality.NAME, name, schema_version=6)


class ProtectionSourceTests(unittest.TestCase):
    def test_explicit_name_is_distinct_from_subtype_even_off_field(self):
        spec = named("Goblin")
        wire = ability_fragment_to_dict(spec)
        self.assertEqual(spec, ability_fragment_from_dict(wire))
        for invalid in ("", " Goblin", "Goblin\nChief", None):
            with self.subTest(invalid=invalid), self.assertRaises(AbilityFragmentError):
                named(invalid)
        with self.assertRaises(AbilityFragmentError):
            ProtectionSpec(Quality.NAME, "Goblin")
        by_name = protected(spec)
        by_subtype = protected(*parse_protection_line("Protection from Goblins"))
        by_supertype = protected(*parse_protection_line("Protection from snow"))
        by_type = protected(ProtectionSpec(Quality.CARD_TYPE, "creature"))
        card = SimpleNamespace(ref="source", zone="graveyard", owner="A", controller="B")
        facts = {"name": "Goblin", "type_line": "Snow Creature — Elf"}
        host = SimpleNamespace(
            state=SimpleNamespace(cards={"card": card}, stack=[]),
            _effective_card_data=lambda source: facts,
        )
        def check(protection):
            return protection_verdict_for_ref(host, protection, card.ref)

        self.assertIs(Verdict.BLOCKED, check(by_name))
        self.assertIs(Verdict.ALLOWED, check(by_subtype))
        self.assertIs(Verdict.BLOCKED, check(by_supertype))
        self.assertIs(Verdict.BLOCKED, check(by_type))
        facts.update(name="Other", type_line="Kindred Instant — Goblin")
        self.assertIs(Verdict.ALLOWED, check(by_name))
        self.assertIs(Verdict.BLOCKED, check(by_subtype))
        self.assertIs(Verdict.ALLOWED, check(by_supertype))
        self.assertIs(Verdict.ALLOWED, check(by_type))
        facts.pop("name")
        self.assertIs(Verdict.UNRESOLVED, check(by_name))
        facts["name"] = ""
        self.assertIs(Verdict.ALLOWED, check(by_name))

    def test_unknown_is_distinct_from_absent_and_known_mismatch(self):
        for quality in ("red", "monocolored", "multicolored", "colorless", "Goblins", "snow", "artifacts"):
            with self.subTest(quality=quality):
                grant = protected(*parse_protection_line("Protection from " + quality))
                self.assertIs(Verdict.UNRESOLVED, protection_verdict(
                    grant, ProtectionSource.from_characteristics({})))
        nonspirit = protected(*parse_protection_line("Protection from non-Spirit creatures"))
        for types, expected in ((["creature"], Verdict.UNRESOLVED), (["land"], Verdict.ALLOWED)):
            partial = ProtectionSource.from_characteristics({"card_types": types})
            self.assertIs(expected, protection_verdict(nonspirit, partial))
        partial = ProtectionSource.from_characteristics({"colors": ["R"]})
        legacy = DamageSourceSnapshot("ref", "unrepresented:ref", "unrepresented:ref", "A", "A")
        colorless = protected(*parse_protection_line("Protection from colorless"))
        self.assertIs(Verdict.UNRESOLVED, protection_verdict_for_damage(colorless, legacy))
        known = DamageSourceSnapshot("ref", "id", "logical", "B", "A", zone="graveyard",
                                     types=("Creature",), subtypes=("Goblin",), colors=("r",))
        for quality in ("red", "Goblins", "creatures"):
            grant = protected(*parse_protection_line("Protection from " + quality))
            self.assertIs(Verdict.BLOCKED, protection_verdict_for_damage(grant, known))
        self.assertIs(Verdict.BLOCKED, protection_verdict_for_damage(
            protected(ProtectionSpec(Quality.EVERYTHING)), legacy))
        grants = (named("Unknown"), ProtectionSpec(Quality.COLOR, "R"))
        for order in (grants, grants[::-1]):
            self.assertIs(Verdict.BLOCKED, protection_verdict(protected(*order), partial))

    def test_printed_lists_round_trip_and_lose_one_independent_grant(self):
        pair = parse_protection_line("Protection from red and from blue")
        self.assertEqual(("R", "U"), tuple(s.quality for s in pair))
        colors = parse_protection_line("Protection from each color")
        self.assertEqual(tuple("WUBRG"), tuple(s.quality for s in colors))
        for specs in (pair, colors):
            replayed = tuple(map(ability_fragment_from_dict, protection_fragments_to_dicts(specs)))
            self.assertEqual(specs, replayed)
            self.assertEqual(len(specs), len({s.fingerprint for s in replayed}))
            for omitted in replayed:
                others = protected(*(s for s in replayed if s != omitted))
                for spec in replayed:
                    source = ProtectionSource(colors=frozenset({spec.quality}))
                    self.assertIs(Verdict.BLOCKED, protection_verdict(protected(*specs), source))
                    self.assertIs(Verdict.ALLOWED if spec == omitted else Verdict.BLOCKED,
                                  protection_verdict(others, source))
        self.assertIs(Verdict.ALLOWED, protection_verdict(protected(*colors), ProtectionSource()))
        self.assertIsNone(parse_protection_line("Protection from each color and from something else"))

    def test_player_set_controller_precedes_owner_and_only_uncontrolled_uses_owner(self):
        a, b = map(from_player, "AB")
        card = SimpleNamespace(ref="borrowed", zone="battlefield", owner="A", controller="C")
        host = SimpleNamespace(state=SimpleNamespace(cards={"c": card}, stack=[]),
                               _effective_card_data=lambda source: {"colors": []})
        for zone, controller, owner, expected in (
            ("battlefield", "C", "A", Verdict.ALLOWED),
            ("stack", "B", "C", Verdict.BLOCKED),
            ("battlefield", "A", "C", Verdict.BLOCKED),
            ("graveyard", "C", "A", Verdict.BLOCKED),
            ("exile", "A", "C", Verdict.ALLOWED),
        ):
            with self.subTest(zone=zone, controller=controller, owner=owner):
                card.zone, card.controller, card.owner = zone, controller, owner
                damage = DamageSourceSnapshot("ref", "id", "logical", controller, owner, zone=zone)
                self.assertIs(expected, protection_verdict_for_ref(host, protected(a, b), card.ref))
                self.assertIs(expected, protection_verdict_for_damage(protected(a, b), damage))
        self.assertIs(Verdict.ALLOWED, protection_verdict(protected(a), None, source_player="B"))
        self.assertIs(Verdict.BLOCKED, protection_verdict(protected(a, b), None, source_player="B"))
        self.assertIs(Verdict.UNRESOLVED, protection_verdict(protected(a, b), None))

    def test_departure_pins_last_name_and_controller_before_reentry(self):
        host, card, item, data = source_controls.AbilitySourceCounterModelTests.host(self, version=4)
        data.update(name="Original", colors=["R"])
        binding = capture_targeting_source(host, card, schema_version=BOUND_TARGETING_SOURCE_VERSION)
        item.context[TARGETING_SOURCE_CONTEXT] = binding.to_dict()
        data.update(name="Departure", colors=["U"])
        card.controller = "C"
        pin_targeting_source_departures(host, [card])
        data.update(name="Returned", colors=["G"])
        card.controller = "A"
        card.zone_change_counter += 2
        retained = stack_targeting_source(host, item)
        self.assertEqual("C", retained.source_controller)
        self.assertEqual(frozenset({"U"}), retained.colors)
        self.assertEqual("Departure", retained.protection_source.name)
        for name, expected in (("Original", Verdict.ALLOWED), ("Departure", Verdict.BLOCKED),
                               ("Returned", Verdict.ALLOWED)):
            self.assertIs(expected, protection_verdict(protected(named(name)), retained.protection_source))

    def test_private_and_legacy_sources_do_not_gain_name_fields(self):
        state = SimpleNamespace(ability_source_information_version=4)
        host = SimpleNamespace(state=state)
        card = SimpleNamespace(ref="obj", object_id="id", logical_object_id="old", owner="A",
                               controller="B", zone="battlefield", face_down=False)
        data = {"type_line": "Creature — Goblin", "colors": ["R"], "name": "Hidden Probe"}

        def capture():
            return capture_targeting_source(host, card, characteristics=data,
                                            schema_version=BOUND_TARGETING_SOURCE_VERSION)

        public = capture()
        self.assertNotIn("Hidden Probe", repr(public.facts().protection_source))
        self.assertEqual("Hidden Probe", TargetingSourceBinding.from_dict(public.to_dict()).facts().protection_source.name)
        for version in (None, 1, 2, 3):
            state.ability_source_information_version = version
            self.assertNotIn("name", capture().to_dict())
        state.ability_source_information_version = 4
        card.face_down = True
        self.assertEqual("", capture().name)
        card.face_down = False
        for zone in ("library", "hand"):
            card.zone = zone
            self.assertNotIn("Hidden Probe", repr(capture().to_dict()))
            with self.assertRaises(ValueError):
                TargetingSourceBinding.from_dict({**public.to_dict(), "zone": zone})
            with self.assertRaises(DamageError):
                DamageSourceSnapshot("ref", "id", "logical", "B", "A", zone=zone, name="Hidden Probe")
        legacy = DamageSourceSnapshot("ref", "id", "logical", "B", "A", zone="battlefield")
        self.assertNotIn("name", legacy.to_dict())
        self.assertIs(Verdict.UNRESOLVED, protection_verdict_for_damage(protected(named("Goblin")), legacy))
        with self.assertRaises(DamageError):
            DamageSourceSnapshot.from_dict({**legacy.to_dict(), "name": None})


class ProtectionEngineTests(unittest.TestCase):
    setUpClass = classmethod(typed.TypedProtectionEngineTests.setUpClass.__func__)
    tearDownClass = classmethod(typed.TypedProtectionEngineTests.tearDownClass.__func__)
    session = typed.TypedProtectionEngineTests.session
    creature = staticmethod(typed.TypedProtectionEngineTests.creature)

    def target(self, engine, target, source, *, controller="A", acting_source=None):
        return target_protection_verdict_for_row(
            engine, acting_controller=controller, source_ref=source.ref,
            row={"card": target, "category": "permanent", "zone": "battlefield",
                 "controller": target.controller, "ref": target.ref, "types": ("creature",)},
            acting_source=acting_source,
        )

    def damage(self, engine, source, recipient, *, unpreventable=False):
        proposal = damage_proposal(
            engine, proposal_id=f"protection:{recipient}:{unpreventable}",
            actor=source.controller, source_ref=source.ref, target=recipient,
            amount=1, combat=False, reason="protection", unpreventable=unpreventable,
        )
        result = commit_prepared_damage_batch(engine, prepare_damage_batch(engine, (proposal,)))
        self.assertEqual(1, len(result.events))
        event = result.events[0]
        return event.dealt_amount, event.prevented_amount

    def grant_until_cleanup(self, engine, target, spec):
        _apply_grant_keyword_until_end_of_turn(
            engine,
            {"op": "grant_keyword_until_end_of_turn", "card": target.ref, "keyword": "Protection",
             "ability_fragment": ability_fragment_to_dict(spec)},
            actor="A", operation="grant_keyword_until_end_of_turn", reason="temporary protection",
        )

    def test_own_target_and_blocker_share_quality_with_aura_rejection(self):
        engine = self.session(2415001).engine
        target = self.creature(engine, "A", "Ward", protection="R")
        red = self.creature(engine, "A", "Red", colors=("R",))
        blue = self.creature(engine, "A", "Blue", colors=("U",))
        before = authoritative_state_hash(engine.state)
        self.assertIs(Target.PROTECTION, self.target(engine, target, red))
        self.assertIs(Target.ALLOWED, self.target(engine, target, blue))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        engine.change_control(red.object_id, "B")
        engine.change_control(blue.object_id, "B")
        self.assertEqual((False, "attacker_has_protection"), engine._can_block(target, red))
        self.assertEqual((True, None), engine._can_block(target, blue))
        ids = set(engine.state.cards)
        aura = {"type_line": "Token Enchantment — Aura", "colors": ["R"],
                "oracle_text": "Enchant creature",
                "ability_fragments": [ability_fragment_to_dict(SimpleEnchantSpec("creature"))]}
        self.assertEqual([], engine.create_token("A", name="Red Aura", characteristics=aura,
                                                 aura_target_ref=target.ref))
        self.assertEqual(ids, set(engine.state.cards))
        allowed = engine.create_token("A", name="Blue Aura", characteristics={**aura, "colors": ["U"]},
                                      aura_target_ref=target.ref)
        self.assertEqual(1, len(allowed))
        self.assertEqual(target.object_id, engine._resolve_object("A", allowed[0], zones={"battlefield"}).attached_to)

    def test_bound_ability_checks_actor_and_source_independently_after_departure(self):
        engine = self.session(2415002, players=4).engine
        source = self.creature(engine, "B", "Departed Witness", colors=("G",))
        binding = capture_targeting_source(engine, source, schema_version=BOUND_TARGETING_SOURCE_VERSION)
        self.assertIsInstance(binding.name, str)
        self.assertTrue(binding.name)
        frame = SimpleNamespace(
            kind="activated_ability", source_object_id=source.object_id,
            context={TARGETING_SOURCE_CONTEXT: binding.to_dict(), "source_logical_object_id": binding.logical_object_id},
        )
        gone = SimpleNamespace(state=SimpleNamespace(cards={}))
        acting_source = stack_targeting_source(gone, frame)
        for index, (grant, expected) in enumerate((
            (from_player("A"), Target.PROTECTION),
            (from_player("B"), Target.PROTECTION),
            (from_player("C"), Target.ALLOWED),
            (named(binding.name), Target.PROTECTION),
            (named("Other Source"), Target.ALLOWED),
        )):
            target = self.creature(engine, "D", f"Recipient {index}", protection=grant)
            self.assertIs(expected, self.target(engine, target, source, acting_source=acting_source))
        snapshot = source_snapshot(engine, source.ref, controller="A")
        self.assertEqual(binding.name, snapshot.name)
        old_wire = snapshot.to_dict()
        engine.change_control(source.object_id, "C")
        live = stack_targeting_source(engine, frame)
        self.assertEqual("C", live.source_controller)
        self.assertEqual("B", acting_source.source_controller)
        current = source_snapshot(engine, source.ref, controller="A")
        self.assertIs(Verdict.ALLOWED, protection_verdict_for_damage(protected(from_player("B")), current))
        self.assertEqual(old_wire, snapshot.to_dict())
        self.assertIs(Verdict.BLOCKED, protection_verdict_for_damage(
            protected(named(binding.name)), DamageSourceSnapshot.from_dict(snapshot.to_dict())))
        self.assertIs(Verdict.ALLOWED, protection_verdict_for_damage(protected(from_player("A")), snapshot))
        self.assertIs(Verdict.BLOCKED, protection_verdict_for_damage(protected(from_player("B")), snapshot))

    def test_equipment_and_fortification_detach_without_changing_zone(self):
        engine = self.session(2415003).engine
        for subtype, destination in (("Equipment", "Token Creature — Elf"), ("Fortification", "Token Land")):
            target = self.creature(engine, "A", f"Protected {subtype}", protection="R", type_line=destination)
            attachments = []
            for color in ("R", "U"):
                ref = engine.create_token("A", name=f"{color} {subtype}", characteristics={
                    "type_line": f"Token Artifact — {subtype}", "colors": [color],
                })[0]
                item = engine._resolve_object("A", ref, zones={"battlefield"})
                if subtype == "Equipment":
                    self.assertIs(color == "U", equipment_attachment_is_legal(engine, item, target))
                attach_objects(engine.state.cards, item, target, source_timestamp=engine._next_zone_timestamp())
                self.assertIs(color == "U", engine._attachment_is_legal(item, subtypes={subtype.lower()}))
                attachments.append(item)
            engine._stabilize()
            for item, remaining in zip(attachments, (None, target.object_id)):
                live = engine.state.cards[item.object_id]
                self.assertEqual(("battlefield", remaining), (live.zone, live.attached_to))
            stable = authoritative_state_hash(engine.state)
            engine._stabilize()
            self.assertEqual(stable, authoritative_state_hash(engine.state))

    def test_everything_includes_colorless_and_spares_life_loss_and_unpreventable_damage(self):
        engine = self.session(2415004).engine
        target = self.creature(engine, "A", "Protected", protection=ProtectionSpec(Quality.EVERYTHING))
        source = self.creature(engine, "B", "Colorless")
        player = engine.state.players["A"]
        player.stats["protection_from_everything_until_next_turn"] = True
        self.assertIs(Target.PROTECTION, self.target(engine, target, source, controller="B"))
        self.assertIs(Target.PLAYER_PROTECTION, target_protection_verdict_for_row(
            engine, acting_controller="A", source_ref=source.ref, row={"category": "player", "ref": "A"}))
        self.assertEqual((False, "attacker_has_protection"), engine._can_block(target, source))
        life = player.life
        for recipient in ("A", target.ref):
            self.assertEqual((0, 1), self.damage(engine, source, recipient))
            self.assertEqual((1, 0), self.damage(engine, source, recipient, unpreventable=True))
        self.assertEqual(1, target.marked_damage)
        self.assertEqual(life - 1, player.life)
        apply_life_loss(engine, {"player": "A", "amount": 2}, actor="B", operation="lose_life", reason="life loss")
        self.assertEqual(life - 3, player.life)
        del player.stats["protection_from_everything_until_next_turn"]
        self.assertIs(Target.ALLOWED, target_protection_verdict_for_row(
            engine, acting_controller="B", source_ref=source.ref, row={"category": "player", "ref": "A"}))
        self.assertEqual((1, 0), self.damage(engine, source, "A"))

    def test_protection_gain_removes_only_matching_aura_from_permanent(self):
        engine = self.session(2415007).engine
        target = self.creature(engine, "A", "Recipient")
        auras = []
        for color in ("R", "U"):
            ref = engine.create_token(
                "B", name=f"{color} Aura", aura_target_ref=target.ref,
                characteristics={"type_line": "Token Enchantment — Aura", "colors": [color],
                                 "oracle_text": "Enchant creature",
                                 "ability_fragments": [ability_fragment_to_dict(SimpleEnchantSpec("creature"))]},
            )[0]
            aura = engine._resolve_object("B", ref, zones={"battlefield"})
            self.assertEqual(target.object_id, aura.attached_to)
            auras.append(aura)
        self.grant_until_cleanup(engine, target, ProtectionSpec(Quality.COLOR, "R"))
        self.assertFalse(engine._attachment_is_legal(auras[0], subtypes={"aura"}))
        self.assertTrue(engine._attachment_is_legal(auras[1], subtypes={"aura"}))
        engine._stabilize()
        self.assertNotIn(auras[0].object_id, engine.state.players["B"].zones["battlefield"])
        self.assertEqual(target.object_id, engine.state.cards[auras[1].object_id].attached_to)

    def test_duplicate_grants_survive_one_loss_and_prevent_once(self):
        engine = self.session(2415005).engine
        source = self.creature(engine, "B", "Red", colors=("R",))
        red = ProtectionSpec(Quality.COLOR, "R")
        grants = canonical_ability_fragments((red, red))
        self.assertEqual((red, red), grants)
        permanent = self.creature(engine, "A", "Permanent grant", protection=red)
        temporary = self.creature(engine, "A", "Temporary grant")
        for recipient in (permanent, temporary):
            self.grant_until_cleanup(engine, recipient, red)
            self.assertEqual((0, 1), self.damage(engine, source, recipient.ref))
        self.assertGreaterEqual(expire_end_of_turn_continuous_effects(engine.state), 2)
        self.assertEqual((0, 1), self.damage(engine, source, permanent.ref))
        self.assertEqual((1, 0), self.damage(engine, source, temporary.ref))


class ProtectionReplayTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(opponents.OpponentPlayerProtectionTests.setUpClass.__func__)

    def test_everything_rejects_own_player_aura_and_prevents_only_one_damage_event(self):
        from quorune.target_protection_engine_adapter import player_protection_allows_attachment

        game = self.session(2415008)
        own = self.add(game.engine, "Protection Curse", seat="A", ref="player-aura")
        self.assertTrue(player_protection_allows_attachment(game.engine, "A", aura=own, controller="A"))
        attach_to_player(game.state.cards, game.state.players, own, "A", source_timestamp=own.zone_timestamp)
        game.state.players["A"].stats["protection_from_everything_until_next_turn"] = True
        self.assertFalse(player_protection_allows_attachment(game.engine, "A", aura=own, controller="A"))
        game.engine._stabilize()
        self.assertIn(own.object_id, game.state.players["A"].zones["graveyard"])
        virtue = self.add(game.engine, "Absolute Virtue")
        source = self.add(game.engine, "Opponent Mass Probe", seat="B", zone="hand")
        self.assert_closed(game, virtue)
        self.assert_closed(game, source)
        self.prepare(game, actor="B", active="B", mana={"R": 1})
        game.state.players["A"].stats["protection_from_everything_until_next_turn"] = True
        self.checkpoint(game)
        self.cast(game, "B", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players["A"].life)
        self.assertEqual([38, 38, 38], [game.state.players[seat].life for seat in "BCD"])
        self.replay(game, load=True)

    def test_borrowed_player_aura_goes_to_owner_and_illegal_recast_rolls_back(self):
        game = self.session(2415006)
        source = self.add(game.engine, "Absolute Virtue", zone="hand")
        borrowed = self.add(game.engine, "Protection Curse", seat="C", ref="borrowed-aura")
        other = self.add(game.engine, "Protection Curse", seat="B", zone="hand", ref="other-aura")
        own = self.add(game.engine, "Protection Curse", seat="A", ref="own-aura")
        for aura in (borrowed, own):
            attach_to_player(game.state.cards, game.state.players, aura, "A", source_timestamp=aura.zone_timestamp)
        game.engine.change_control(borrowed.object_id, "B")
        self.assertEqual(("C", "B"), (borrowed.owner, borrowed.controller))
        self.prepare(game, mana={"C": 6, "W": 1, "U": 1})
        game.state.players["B"].mana_pool["B"] = 1
        self.checkpoint(game)
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertIn(borrowed.object_id, game.state.players["C"].zones["graveyard"])
        self.assertNotIn(borrowed.object_id, game.state.players["B"].zones["graveyard"])
        self.assertEqual("battlefield", game.state.cards[own.object_id].zone)
        scenario.prepare_checkpoint(self, game, actor="B", active="B", mana={"B": 1})
        offer = self.action(game, "B", other)
        self.assertNotIn("A", offer["target_schema"]["legal_refs"])
        self.assertIn("C", offer["target_schema"]["legal_refs"])
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": offer["id"], "targets": ["A"], "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        replayed = self.replay(game, load=True)
        self.assertIn(borrowed.object_id, replayed.state.players["C"].zones["graveyard"])
