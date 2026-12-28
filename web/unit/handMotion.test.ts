import assert from "node:assert/strict";
import test from "node:test";
import { closeSleeves, handReflowTiming, sleeveCount, sleevePose } from "../src/tabletop/motion/fanTravel.ts";
import { HandSnapshot, handDeparture, reflowHand } from "../src/tabletop/motion/handDeparture.ts";

test("one commit captures lifted and rotating departures and holds the surviving print", async t => {
  class Box {
    constructor(left: number, top: number, width: number, height: number) {
      Object.assign(this, { left, top, width, height });
    }
  }
  class Matrix {
    constructor(degrees: number) {
      const rad = degrees * Math.PI / 180;
      Object.assign(this, { a: Math.cos(rad), b: Math.sin(rad) });
    }
  }
  const globals = { DOMRect: Box, DOMMatrixReadOnly: Matrix, getComputedStyle: (node: unknown) => node };
  Object.assign(globalThis, globals);
  t.after(() => { for (const key of Object.keys(globals)) Reflect.deleteProperty(globalThis, key); });

  let tween: { frames: Keyframe[]; timing: KeyframeAnimationOptions } | undefined;
  function print(id: string, x: number, angle = 0, wrapper = 0, scale = 1) {
    const radians = (angle + wrapper) * Math.PI / 180;
    const c = scale * Math.cos(radians), s = scale * Math.abs(Math.sin(radians));
    const width = 100*c + 140*s, height = 140*c + 100*s;
    return {
      dataset: { fanFace: id }, transform: angle, getAnimations: () => [],
      querySelector: () => ({ naturalWidth: id === "selected" ? 100 : 0, currentSrc: "/local-print.png" }),
      getBoundingClientRect: () => new Box(x-width/2, 500-height/2, width, height),
      parentElement: {
        transform: wrapper, getAnimations: () => [], getBoundingClientRect: () => new Box(0, 0, 100, 140),
        animate(frames: Keyframe[], timing: KeyframeAnimationOptions) { tween = { frames, timing }; },
      },
    };
  }
  let faces = [print("left", 100, -14, 4), print("selected", 350, 0, 0, 1.6), print("kept", 600)];
  const field = { current: { querySelectorAll: () => faces } as unknown as HTMLElement };
  const root = { querySelector: () => field.current } as unknown as HTMLElement;
  const previous = { field, entries: faces.map(node => ({ id: node.dataset.fanFace })) };
  const snapshot = new HandSnapshot({ field, entries: [{ id: "kept" }] });
  const change = snapshot.getSnapshotBeforeUpdate(previous);
  faces = [print("kept", 400)];
  snapshot.componentDidUpdate(previous, {}, change);
  const left = handDeparture(root, "left")!;
  assert.ok(Math.abs(left.angle + 10) < .001);
  assert.ok(Math.abs(left.rect.left - 50) < .001);
  assert.ok(Math.abs(left.rect.height - 140) < .001);
  assert.deepEqual(handDeparture(root, "selected")?.rect, new Box(270, 388, 160, 224));
  assert.equal(handDeparture(root, "selected")?.src, "/local-print.png");
  assert.equal(left.src, undefined);
  assert.equal(handDeparture(root, "kept"), undefined);
  assert.deepEqual(reflowHand(field.current), new Set(["kept"]));
  assert.equal(tween?.frames[0].translate, "200px 0px");
  assert.equal(tween?.timing.delay, 275);
  assert.equal(tween?.timing.fill, "backwards");
  assert.equal(reflowHand(field.current), undefined);
  await Promise.resolve();
  assert.equal(handDeparture(root, "left"), undefined);
});

test("anonymous sleeves close from the previous spread and bound the hold on large drops", t => {
  Object.assign(globalThis, { getComputedStyle: () => ({ width: "12px", marginLeft: "-3px" }) });
  t.after(() => { Reflect.deleteProperty(globalThis, "getComputedStyle"); });
  const frames: Keyframe[][] = [];
  const back = { getAnimations: () => [], animate: (steps: Keyframe[]) => frames.push(steps) };
  const bounded = { querySelectorAll: () => Array(sleeveCount(80)).fill(back) } as unknown as HTMLElement;
  assert.equal(sleeveCount(80), 7);
  assert.deepEqual(closeSleeves(bounded, 82, 80), []);
  const one = { querySelectorAll: () => [back] } as unknown as HTMLElement;
  closeSleeves(one, 3, 1);
  assert.deepEqual(frames, [[sleevePose(-1, -6), sleevePose(0)]]);
  assert.equal(handReflowTiming(80).delay, 530);
});
