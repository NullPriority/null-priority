import { test } from "node:test";
import assert from "node:assert/strict";
import { attachmentLifts, equipmentPath, reflowId, snapshot } from "../src/tabletop/motion/equipmentPath.ts";
import type { CardPlacement } from "../src/tabletop/scene/boardLayout.ts";

const loose: CardPlacement = { key: "A120", seat: "A", card: { id: "A120", name: "Bonesplitter" },
  x: 10, y: 100, width: 70, height: 100 };
const attached = (host: string, x: number): CardPlacement => ({
  ...loose, key: "related:side:" + host + ":A120", x, width: 42, height: 60,
  relation: { placement: "side", host, hostName: host },
});
const first = attached("A81", 240);
const second = attached("A83", 410);
for (const [from, to] of [[loose, first], [first, second], [second, loose]]) {
  test(from.key + " to " + to.key, () => {
    assert.equal(reflowId(from), reflowId(to));
    const path = (t: number) => equipmentPath(snapshot(from), to, t);
    const geometry = ({ x, y, width, height }: CardPlacement) => ({ x, y, width, height });
    assert.deepEqual(path(0), geometry(from));
    assert.deepEqual(path(1), geometry(to));
    assert.equal(path(.5).x, (from.x + to.x) / 2);
    assert.equal(path(.5).width, (from.width + to.width) / 2);
    assert.ok(path(.5).y < 100);
  });
}
test("same-host movement stays level and zone previews are distinct", () => {
  assert.equal(equipmentPath(snapshot(first), attached("A81", 290), .5).y, 100);
  assert.notEqual(reflowId(first), reflowId({ ...loose, zone: "gy" }));
});

test("the equipment clears other cards, then slides under the lifted creature", () => {
  const at = (t: number) => attachmentLifts([first], new Map([[first.key, snapshot(loose)]]), t);
  assert.ok(at(.4).get("A120")! > 20);
  assert.ok(at(.8).get("A81")! > at(.8).get("A120")!);
  assert.ok(at(.96).get("A81")! > at(.96).get("A120")!);
  assert.equal(at(1).get("A81"), 0);
  assert.equal(at(1).get("A120"), 0);
  const transfer = attachmentLifts([second], new Map([[second.key, snapshot(first)]]), .1);
  assert.ok(transfer.get("A81")! > transfer.get("A120")!);
});
