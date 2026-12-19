import test_closure273_consent as consent
from quorune.record import authoritative_state_hash


class MixedTests(consent.LocalConsentTests):
    test_private_ordered_shortening = None
    test_refusal_stale_ticket_and_unanimity = None

    async def send(self, seat, op, **kwargs):
        return await self.actor.loop_shortcut("pilot:" + seat, {"pass_review": op, **kwargs})

    async def _propose(self):
        game = self.game
        card = self.fixture.add(game.engine, "Llanowar Elves", seat="B")
        card.acquired_control_turn_count = -1
        self.fixture.prepare(game)
        self.fixture.checkpoint(game)
        mode = next(a for a in game.engine._activated_abilities(card) if a.mana_ability)
        tap = dict(seat="B", source=card.ref, ability=mode.ability_id, color="G", amount=1)
        rev = game.state.revision
        before = authoritative_state_hash(game.state)
        for invalid in (dict(tap, amount=2), dict(tap, source="unknown"), dict(tap, amount=True)):
            with self.assertRaises(ValueError):
                await self.send("A", "offer", revision=rev, parts=["A", invalid])
        parts = ["A", tap]
        await self.send("A", "offer", revision=rev, parts=[dict(count=1, body=parts)])
        prompt = await self.send("B", "poll")
        self.assertEqual(parts, prompt["prefix"])
        self.assertEqual(before, authoritative_state_hash(game.state))
        return prompt["review"], parts, card.object_id

    async def test_final_vote(self):
        key, parts, oid = await self._propose()
        for seat in "BCD":
            self.assertFalse(self.game.state.cards[oid].tapped)
            await self.send(seat, "vote", review=key, prefix=parts)
        self.assertTrue(self.game.state.cards[oid].tapped)
        self.writer.save.assert_called_once()

    async def test_replace(self):
        key, parts, oid = await self._propose()
        await self.send("B", "vote", review=key, prefix=parts, stop=1)
        for seat in "CD":
            await self.send(seat, "vote", review=key, prefix=["A"])
        tap = parts[1]
        same = {"action_id": "activate:{source}:{ability}".format(**tap), "mana_output": {"G": 1}}
        with self.assertRaises(ValueError):
            await self.send("B", "replace", review=key, response=same)
        self.writer.save.assert_not_called()
        await self.send("B", "replace", review=key, response={"action_id": "pass"})
        self.assertFalse(self.game.state.cards[oid].tapped)
        self.writer.save.assert_called_once()
