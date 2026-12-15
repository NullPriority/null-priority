import assert from "node:assert/strict";
import test from "node:test";
import { chapters, defenders, feedback, lessons, selectAttacker, team, type Attacker } from "../src/tutorials/gameplay/course.ts";
import * as p from "../src/tutorials/gameplay/positions.ts";

test("the practice course takes a full hand through a duel into a free-for-all", () => {
  const steps = lessons();
  assert.deepEqual([...new Set(steps.map(step => step.chapter))], chapters.map((_, i) => i));
  assert.equal(steps[0].board.hand.length, 7);
  for (const step of steps) {
    assert.ok(step.task.length && step.why.length);
    assert.equal(Boolean(step.board.C && step.board.D), step.chapter >= 5);
    if (step.move in p.cards) {
      assert.ok([step.board.A, step.board.B, step.board.C, step.board.D].some(side =>
        side?.creatures?.includes(step.move as p.Card) || side?.support?.includes(step.move as p.Card))
        || step.board.hand.includes(step.move as p.Card) || step.move === "gore", step.title);
    }
  }
  assert.equal(p.duelWon.B.commanderDamage, 21);
  assert.ok(p.duelWon.B.life! > 0);
  assert.equal(steps.at(-1)?.move, "finish");
  assert.deepEqual([p.victory.B.life, p.victory.C?.life, p.victory.D?.life], [0, 0, 0]);
});

test("mana, stack and combat examples show the outcome, preserving earlier positions on retry", () => {
  assert.equal(p.mana.A.spent, 1);
  assert.equal(p.cast.mana, false);
  assert.deepEqual(p.cast.stack, ["elf"]);
  assert.deepEqual(p.resolved.A.creatures, ["elf"]);
  assert.deepEqual(p.response.stack, ["growth", "bolt"]);
  assert.deepEqual(p.boosted.stack, ["bolt"]);
  assert.equal(p.saved.A.damage, 3);
  assert.equal(p.saved.A.stats?.bear, "5/5");
  assert.deepEqual(p.defended.B.grave, ["piker"]);
  assert.equal(p.defended.A.life, p.defend.A.life);
  const block = lessons().find(step => step.board === p.defend)!;
  assert.match(feedback(block, "elf"), /saves you too/);
  assert.deepEqual(p.defend.B.creatures, ["piker"]);
});

test("the same removal spell can wait or be urgent depending on the public board", () => {
  const steps = lessons();
  const hold = steps.find(step => step.board === p.hold)!;
  const spend = steps.find(step => step.board === p.combo && step.move === "answer")!;
  assert.equal(hold.move, "pass");
  assert.ok(hold.hint && spend.hint);
  assert.deepEqual(p.removal.stack, ["answer", "blood"]);
  assert.deepEqual(p.broken.stack, ["blood"]);
  assert.deepEqual(p.broken.C?.grave, ["bond"]);
  assert.deepEqual(p.combo.C?.support, ["bond"]);
});

test("all six attack orders work, mistakes leave the assignment available", () => {
  for (const first of team) for (const second of team.filter(key => key !== first)) {
    let order: Attacker[] = [...team];
    const sequence = [first, second, team.find(key => key !== first && key !== second)!];
    const start = lessons().findIndex(step => step.title === "Split the attack");
    for (const [i, key] of sequence.entries()) {
      const index = start + i * 2;
      const prompt = lessons(order)[index];
      assert.equal(prompt.targets?.length, 3 - i);
      assert.equal(selectAttacker(prompt, "C", order), undefined);
      if (i > 0) assert.equal(selectAttacker(prompt, first, order), undefined);
      order = selectAttacker(prompt, key, order)!;
      const defender = lessons(order)[index + 1];
      assert.equal(defender.move, defenders[key]);
      assert.equal(defender.board[defenders[key]]?.life, Number(p.raised.A.stats?.[key]?.split("/")[0]));
      assert.deepEqual(defender.targets, ["B", "C", "D"]);
      assert.ok(defender.hint);
    }
    const confirm = lessons(order)[start + 6];
    assert.deepEqual(confirm.selected, sequence);
    assert.deepEqual(confirm.assignments, defenders);
  }
});
