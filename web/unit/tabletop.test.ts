import { dungeonVisit, roomPrint } from "../src/dungeonVisit.ts";
import { pigment } from "../src/tabletop/scene/baseGrain.ts";
import { boardPixelRatio } from "../src/tabletop/scene/cardTextures.ts";
import {castingAge,crucibleCharge} from "../src/tabletop/scene/atlas/foundryCycle.ts";
import { canVisit, resolvedScenery } from "../src/tabletop/motion/livingCues.ts";
import { timedFocus, nextPause } from "../src/tutorials/guideClock.ts";
import { placeInspectionPreview } from "../src/table/inspection/previewPlacement.ts";
import { choiceArtworkHeight, compactChoiceCardHeight } from "../src/tabletop/choiceCardCapacity.ts";
import { rendererForPath, tableRendererMode } from "../src/tabletop/tabletopRoute.ts";
import { relatedCardDetails } from "../src/table/inspection/relatedCards.ts";
import { visibleCardRules } from "../src/table/inspection/visibleCardRules.ts";
import { sceneryAt } from "../src/tabletop/scene/atlas/sceneryHit.ts";
import { crossedBambooStop,crossedStop } from "../src/tabletop/scene/atlas/bambooClock.ts";
import { bankPoint, livingPlacement } from "../src/tabletop/scene/atlas/livingPlacement.ts";
import { obstructions } from "../src/tabletop/scene/atlas/visitPath.ts";
import { mapPlayWidth, faceHeight, guideHeight, layoutBoard, layoutPlayerBoard, layoutWatchBoard, perspectiveBounds, perspectivePoint, placementFace, screenToWorld, tableSurface, worldToScreen, type SceneCard, type SceneSeat } from "../src/tabletop/scene/boardLayout.ts";
import assert from "node:assert/strict";
import type { JsonValue } from "../src/generated/protocol.ts";
import { combatCueEntities, planCombatCues, type BoardMotion } from "../src/tabletop/motion/planCues.ts";
import { changedBattlefieldTaps, sampleTapPose, tapDuration } from "../src/tabletop/motion/planTapMotion.ts";
import { planStackCues } from "../src/tabletop/motion/planStackMotion.ts";
import { planZoneCues } from "../src/tabletop/motion/planZoneMotion.ts";
import {landingFor, landingWeight} from "../src/tabletop/motion/landingWeight.ts";
import { continuesHandCast, localCastOrigin, spellLanding, spellPrintDestination, tableauSpace, tableauSpells } from "../src/tabletop/motion/cardTravel.ts";
import { flightFrames } from "../src/tabletop/motion/flightFrames.ts";
import { resolutionPlan } from "../src/tabletop/motion/resolutionPlan.ts";
import { styleFor, readEffects } from "../src/tabletop/motion/effectLibrary.ts";
import { impactRows } from "../src/tabletop/impactRows.ts";
import { projectedActivityEvents } from "../src/activityPresentation.ts";
import { departureSet } from "../src/tabletop/motion/publicDepartures.ts";
import { departureNotice, planOutcomeCues } from "../src/tabletop/motion/planOutcomeMotion.ts";
import { directPermanentDrops, planPermanentArrivals, sampleArrivalPose } from "../src/tabletop/motion/planPermanentArrivals.ts";
import { acceptedSeatDepartures, outSeats } from "../src/tabletop/seatDeparture.ts";
import { cardContactEdge, contactArrival, contactLength, contactRecoil, sampleContactPose, contactPress, strikeTransform, strikeTiming,windupLength } from "../src/tabletop/motion/contactPose.ts";
import { avatarCueProgress, planSeatAvatar, type SeatAvatarVisit } from "../src/tabletop/motion/seatAvatarMotion.ts";
import { test } from "node:test";
import { FiberTimer } from "../src/tabletop/scene/fiberTimer.ts";
import { groupBattlefieldLands, layoutBattlefieldLane } from "../src/tabletop/battlefieldLayout.ts";
import { liveBattlefieldGroup, selectBattlefieldGroup } from "../src/tabletop/battlefieldGroup.ts";
import { nextPhase, nextPreviewVisit, openingVisit, togglePreviewStop } from "../src/tabletop/dev/previewPriority.ts";
import { fanOpening, layoutFan, pickFanSlot, spreadFan, sweepFan } from "../src/tabletop/fanLayout.ts";

import { handZoneOffers, tabletopHandZones } from "../src/handZoneOffers.ts";
import type { ProjectedView } from "../src/protocol.ts";

test("the cold table keeps its seeded grain across the full surface", () => {
  const pixels = new Uint8Array(pigment("grove", 96));
  assert.equal(pixels.length, 96 * 60 * 4);
  assert.deepEqual([...pixels.filter((_, i) => i % 4096 < 4)], [
    37, 60, 48, 255, 46, 70, 50, 255, 35, 58, 47, 255,
    44, 68, 50, 255, 47, 71, 52, 255, 39, 62, 47, 255,
  ]);
});

test("the default application uses Meridian and retains Classic for explicit verification", () => {
  const packaged = tableRendererMode();
  assert.equal(rendererForPath("/", packaged), "tabletop");
  assert.equal(rendererForPath("/tabletop", packaged), "tabletop");
  assert.equal(rendererForPath("/", tableRendererMode("1")), "tabletop");
  const dual = tableRendererMode("1", "1");
  assert.equal(rendererForPath("/", dual), "classic");
  assert.equal(rendererForPath("/tabletop", dual), "tabletop");
  assert.equal(rendererForPath("/tabletop", tableRendererMode("0", "1")), "classic");
});
import { selectTableSnapshot } from "../src/table/session/selectTableSnapshot.ts";
import { sameTableEpoch, tableEpoch } from "../src/table/session/tablePort.ts";
import { inspectableCards, readerCards } from "../src/table/inspection/inspectableCards.ts";
import { activeInspection, endInspection, type InspectionTarget } from "../src/table/inspection/inspectionState.ts";
import { BufferGeometry, Float32BufferAttribute, Vector3 } from "three";
import { windTrain } from "../src/tabletop/scene/atlas/windTrain.ts";
import { compassTravel, compassPose, compassNeedle } from "../src/tabletop/scene/atlas/harborCompass.ts";
import { contacts, stoneHeight, speed, skipHeading } from "../src/tabletop/scene/atlas/moonSkip.ts";
import { jet } from "../src/tabletop/scene/atlas/spillJets.ts";
import { choiceOpponent, seatHasChoice, type ChoiceNavigation } from "../src/tabletop/scene/choiceNavigation.ts";
import { windborne } from "../src/tabletop/scene/atlas/windborne.ts";
import { dais } from "../src/tabletop/scene/atlas/dais.ts";
import { worldFor, worldIds, worldSetting } from "../src/tabletop/scene/worlds.ts";
import { isCompactPayment } from "../src/tabletop/compactPayment.ts";
import { releaseLabel } from "../src/tabletop/handDrop.ts";
import { selectHandFan } from "../src/tabletop/selectHandFan.ts";
import { tableKeyboardActivation } from "../src/table/keyboardActivation.ts";
import { nearestBoardFocus } from "../src/tabletop/useBattlefieldKeyboard.ts";

test("@T24 requires fresh activation and leaves IME handling to editable controls", () => {
  const enter = { key: "Enter", code: "Enter", repeat: false, isComposing: false };
  assert.equal(tableKeyboardActivation(enter, false), "allow");
  assert.equal(tableKeyboardActivation({ ...enter, repeat: true }, false), "block");
  assert.equal(tableKeyboardActivation({ ...enter, repeat: true }, true), "editing");
  assert.equal(tableKeyboardActivation({ ...enter, key: "Process", isComposing: true }, true), "editing");
  assert.equal(tableKeyboardActivation({ ...enter, key: " ", repeat: true }, false), "block");
  assert.equal(tableKeyboardActivation({ ...enter, key: "ArrowLeft", code: "ArrowLeft", repeat: true }, false), undefined);
});

test("@T24 chooses a visually aligned board target before a closer diagonal", () => {
  const origin = { x: 200, y: 100 };
  const neighbors = [
    { id: "same position", x: 200, y: 100 },
    { id: "left", x: 140, y: 100 },
    { id: "next in row", x: 250, y: 102 },
    { id: "diagonal", x: 225, y: 129 },
    { id: "next in column", x: 207, y: 151 },
  ];
  assert.equal(nearestBoardFocus(origin, neighbors, "ArrowRight"), "next in row");
  assert.equal(nearestBoardFocus(origin, neighbors, "ArrowLeft"), "left");
  assert.equal(nearestBoardFocus(origin, neighbors, "ArrowDown"), "next in column");
  assert.equal(nearestBoardFocus(origin, neighbors, "ArrowUp"), undefined);
});

const laptop = { width: 1102, height: 720, referenceHeight: 768 };
const desktop = { width: 1555, height: 1020, referenceHeight: 1080 };

test("@T01 starts the hand only after measurement and bounds the stagger to the visible cards", () => {
  for (const count of [1, 7, 80, 500]) {
    const empty = layoutFan({ width: 0, height: 0, referenceHeight: 0 }, count, 0, 0);
    assert.equal(empty.capacity, 0);
    assert.deepEqual(empty.slots, []);
    const base = layoutFan(laptop, count, 0, 0);
    const fan = count > base.capacity ? sweepFan(base, 177, laptop.width, count, count-1, false) : base;
    const initial = fan.slots.map(slot => fanOpening(fan, slot));
    assert.equal(initial[0].delay, 0);
    assert.ok(initial.at(-1)!.delay < 100);
    assert.ok(initial[0].fanOut >= 0 && initial.at(-1)!.fanOut <= 0);
    for (const [i, pose] of initial.entries()) {
      assert.ok(fan.slots[i].top + pose.rise > fan.bottom);
      if (i > 0) assert.ok(initial[i-1].delay < pose.delay);
    }
  }
});

test("@T01 follows the desktop arc and fits the last portrait inside the action boundary", () => {
  for (const [bounds, expectedCapacity] of [[laptop, 13], [desktop, 18]] as const) {
    const layout = layoutFan(bounds, 32, 31, 0);
    assert.equal(layout.capacity, expectedCapacity);
    assert.equal(layout.first, 32 - expectedCapacity);
    assert.equal(layout.slots.at(-1)?.index, 31);
    assert.ok(layout.slots[0].angle < 0);
    assert.ok(layout.slots.at(-1)!.angle > 0);
    assert.ok(layout.slots.every(slot => (layout.bottom - slot.top) / layout.height <= 0.28));
    assert.ok(layout.engagedRise > 0);
    assert.ok(layout.slots[0].top > layout.slots[Math.floor(expectedCapacity / 2)].top);
    for (const slot of layout.slots) {
      const half = layout.width * slot.liftScale / 2;
      assert.ok(slot.liftX - half >= 11.99);
      assert.ok(slot.liftX + half <= bounds.width - 11.99);
      assert.ok(slot.liftTop >= 0);
      assert.equal(Math.round(slot.liftTop + layout.height * slot.liftScale), bounds.height - 24);
    }
  }
});

test("@T01 keeps midpoint ownership on reversal and holds the raised corridor above the band", () => {
  const layout = layoutFan(laptop, 9, 0, 0);
  const [first, second] = layout.slots;
  const edge = first.hitRight;
  assert.equal(edge, second.hitLeft);
  const y = layout.bottom - 44;
  assert.equal(pickFanSlot(layout, { x: edge + 2, y }, first.index), first.index);
  assert.equal(pickFanSlot(layout, { x: edge + 6, y }, first.index), second.index);
  assert.equal(pickFanSlot(layout, { x: edge - 2, y }, second.index), second.index);
  assert.equal(pickFanSlot(layout, { x: edge - 6, y }, second.index), first.index);
  const raised = { x: first.liftX, y: first.liftTop + 24 };
  assert.equal(pickFanSlot(layout, raised, first.index), first.index);
  assert.equal(pickFanSlot(layout, raised, undefined), undefined);
  assert.equal(pickFanSlot(layout, { x: 4, y: raised.y - 160 }, first.index), undefined);
});

test("@T01 supports blank, single-card and narrow windows without covering the footer", () => {
  const narrow = { width: 390, height: 520, referenceHeight: 680, bottomInset: 56 };
  const empty = layoutFan(narrow, 0, 0, 0);
  assert.equal(empty.slots.length, 0);
  const one = layoutFan(narrow, 1, 0, 0);
  assert.equal(one.slots[0].angle, 0);
  assert.equal(one.slots[0].x, 195);
  assert.equal(Math.round(one.slots[0].hitRight - one.slots[0].hitLeft), Math.round(one.width));
  const crowded = layoutFan(narrow, 32, 25, 25);
  assert.ok(crowded.capacity >= 3 && crowded.capacity <= 7);
  assert.equal(crowded.slots[0].index, 25);
  assert.equal(crowded.bottom, 464);
  assert.equal(pickFanSlot(crowded, { x: 195, y: 480 }, undefined), undefined);
});

test("@T01 wraps and shrinks other permanents before paging and overlaps smaller lands", () => {
  const items = Array.from({ length: 42 }, (_, index) => ({ id: "permanent-" + index }));
  const support = layoutBattlefieldLane(items, "support", 270, 156, true, 80);
  assert.ok(support.length > 1);
  assert.equal(new Set(support[0].map(card => card.y)).size, 3);
  assert.deepEqual(support.flatMap(page => page.map(card => card.index)), items.map((_, index) => index));
  for (const card of support.flat()) {
    assert.ok(card.x + card.width <= 270);
    assert.ok(card.y + card.height <= 156);
  }

  const pair=layoutBattlefieldLane(items.slice(0,2),"lands",580,76,true,110)[0];
  assert.ok(pair[1].x>=pair[0].x+pair[0].width+6);
  const packed=layoutBattlefieldLane(items,"lands",272,76,true,110);
  const order=packed.flat().map(slot=>slot.index);
  assert.deepEqual(order,items.map((_,i)=>i));
  for(const page of packed)for(const [i,slot] of page.entries()){
    assert.ok(slot.x+slot.width<=272);
    if(i)assert.ok(slot.x>page[i-1].x+page[i-1].width/2);
  }
  const lands = layoutBattlefieldLane(items.slice(0, 7), "lands", 580, 76, true, 110);
  assert.equal(lands.length, 1);
  assert.ok(lands[0].every(card => card.y === 0 && card.height < 80));
  assert.ok(lands[0][1].x < lands[0][0].width);
  const single = layoutBattlefieldLane(items.slice(0, 1), "creatures", 270, 156, true, 80);
  assert.equal(single[0][0].height, 80);
});

test("lands keep their own slots while the lane has space, even when both tap", () => {
  const lands = Array.from({length:10},(_,i)=>({
    id:"f"+i,landProfile:{mana:["G"],equivalence:"Forest"},tapped:false,
  }));
  const open=groupBattlefieldLands(lands,550);
  assert.equal(open.length,10);
  lands[0].tapped=true;
  lands[1].tapped=true;
  assert.deepEqual(groupBattlefieldLands(lands,550).map(g=>g[0].id),lands.map(c=>c.id));
  assert.deepEqual(groupBattlefieldLands(lands,170).map(g=>g.length),[2,8]);
});

test("@T01 keeps lands with different abilities or tapped state separately reachable", () => {
  const common = { mana: ["G"], equivalence: "Forest" };
  const groups = groupBattlefieldLands([
    { id: "first", landProfile: common },
    { id: "utility", landProfile: { mana: ["G"], equivalence: "other ability" } },
    { id: "second", landProfile: common },
    { id: "tapped", landProfile: common, tapped: true },
    { id: "unknown" },
  ]);
  assert.deepEqual(groups.map(group => group.map(item => item.id)), [
    ["first", "second"], ["utility"], ["tapped"], ["unknown"],
  ]);
});

test("@T01 stages scoped preview stops and releases each held visit on the next advance", () => {
  const stops = togglePreviewStop(togglePreviewStop({}, "attackers", "B"), "damage", "Every");
  const combat = nextPreviewVisit(openingVisit, stops, "attackers");
  assert.equal(combat.step, "attackers");
  assert.equal(combat.held, false);
  const held = nextPreviewVisit(combat, stops, "main2");
  assert.equal(held.step, "damage");
  assert.ok(held.held);
  assert.deepEqual(nextPhase(held.step), { label: "Second main", target: "main2" });
  assert.equal(nextPreviewVisit(held, stops, "main2").step, "main2");
  assert.deepEqual(nextPreviewVisit(openingVisit, {}), { turn: 9, seat: "B", step: "upkeep", held: false });
});

function view() {
  return {
    principal: "pilot:A",
    state: {
      turn: { n: 8, phase: "main", active: "A", priority: "A" },
      players: {
        A: {
          life: 35, hand_n: 1, hand: [{ id: "hand-a", n: "Basic land" }],
          ex: [{ id: "exile-a", n: "Exile land" }, { id: "hidden-a", n: "Private face", fd: true }],
          known_top: [{ id: "known-a", n: "Known land" }],
        },
        B: { life: 40, hand_n: 5, hand: [{ id: "private-b", n: "Opposing hidden input" }] },
      },
      stack: [],
    },
    viewHash: "fixture", viewRevision: 4, packetNumber: 4, timeline: "fixture",
    decision: {
      actor: "A", id: "decision", kind: "priority", cap: "private-capability",
      ctx: { preview_cards: [{ id: "candidate", n: "Choice-only face" }] },
      legal_actions: [
        { id: "exile-play", action: "play_land", card: "exile-a" },
        { id: "exile-alternate", action: "activate", source: "exile-a" },
        { id: "known-play", action: "play_land", card: "known-a" },
      ],
    },
    definitions: {}, events: [],
  } as unknown as ProjectedView;
}

test("@T02 exposes only a presentation snapshot and rejects a substituted stream, revision or decision", () => {
  const current = view();
  const state = selectTableSnapshot("game", current, 2);
  const json = JSON.stringify(state);
  assert.equal(state.seats[0].life, 35);
  assert.equal(state.seats[1].hand, 5);
  assert.doesNotMatch(json, /hand-a|exile-a|candidate|private-capability|Opposing hidden input/);
  assert.ok(sameTableEpoch(state.epoch, tableEpoch("game", current, 2)));
  assert.ok(!sameTableEpoch(state.epoch, tableEpoch("game", current, 3)));
  assert.ok(!sameTableEpoch(state.epoch, { ...state.epoch, decision: "other" }));
  assert.ok(!sameTableEpoch(state.epoch, { ...state.epoch, revision: 5 }));
});

test("@T35 the reader tracks a selected source through payment without keeping an obsolete face", () => {
  const spell = { id: "S1", n: "Counterspell" };
  const ability = { id: "A1", n: "Vermin Gorger" };
  const other = { id: "A2", n: "Elvish Mystic" };
  const state = { inspection: { locked: false }, visibleCards: new Map([[ability.id, ability]]),
    stack: [spell], tabletop: true, abilityRef: ability.id, inspected: null };
  assert.equal(readerCards(state).inspectionTarget, ability);
  assert.equal(readerCards({ ...state, inspection: { locked: false, card: other } }).inspectionTarget, other);
  assert.equal(readerCards({ ...state, choice: other }).inspectionTarget, other);
  const removed = { ...state, pinnedRef: ability.id, visibleCards: new Map(), inspected: ability };
  assert.equal(readerCards(removed).inspectionTarget, spell);
  assert.equal(readerCards(removed).pinnedCard, null);
  assert.equal(readerCards({ ...removed, inspection: { locked: true } }).inspectionTarget, null);
  assert.equal(readerCards({ ...state, tabletop: false, fallback: other }).inspectionTarget, other);
});

test("resolved spell fallback follows only the current public destination", () => {
  const card = { id: "A40", n: "Public spell", cid: "00112233" };
  const event = { id: 99, c: "stack.resolve", pub: true, source: { kind: "spell" },
    motion: { v: 1, kind: "stack", ref: "S1", arrival: { seat: "A", zone: "gy", ref: card.id } } };
  const snapshot = { ...view(), principal: "spectator", events: [event], state: { players: { A: { gy: [card] } } } };
  assert.equal(inspectableCards(snapshot).resolved, card);
  for (const changed of [{ ...event, pub: false }, { ...event, source: { kind: "ability" } },
    { ...event, motion: { ...event.motion, v: 2 } }, { ...event, motion: { ...event.motion,
      arrival: { ...event.motion.arrival, seat: "B" } } }]) {
    assert.equal(inspectableCards({ ...snapshot, events: [changed] }).resolved, undefined);
  }
  for (const face of [{ ...card, fd: 1 }, { ...card, n: "?" }, { ...card, phased_out: 1 }]) {
    assert.equal(inspectableCards({ ...snapshot, state: { players: { A: { gy: [face] } } } }).resolved, undefined);
  }
  for (const zone of ["ex", "known_top", "known_hand", "hand"]) {
    const state = { players: { A: { [zone]: [card] } } };
    assert.equal(inspectableCards({ ...snapshot, state, principal: "pilot:A" }).resolved, undefined);
  }
  assert.equal(inspectableCards({ ...snapshot, events: [event, { ...event, id: 100, motion: {} }] }).resolved, undefined);
});

test("@T14 the harbor spindle takes the short route and can redirect during the swing", () => {
  for (const angle of [-3.11, -1.7, .32, 1.09, 3.1]) {
    for (const target of [-3.13, -2.18, -.1, .89, 2.72, 3.12]) {
      const travel = compassTravel(angle, 155*Math.sin(target), -155*Math.cos(target), 1);
      assert.ok(Math.abs(travel) <= Math.PI);
      assert.equal(compassPose(angle, travel, 0), angle);
      const midway = compassPose(angle, travel, .23);
      assert.equal(compassPose(midway, compassTravel(midway, 46, 22, 1), 0), midway);
      const end = compassPose(angle, travel, .78);
      assert.ok(Math.abs(Math.cos(end - target) - 1) < 1e-8);
      assert.equal(end, compassPose(angle, travel, 1));
    }
  }
  assert.ok(compassTravel(.2, 0, 0, 1) > 0);
  const full = compassNeedle(false), compact = compassNeedle(true);
  try {
    assert.ok(compact.getAttribute("position").count < full.getAttribute("position").count);
    for (const body of [full, compact]) {
      const points = body.getAttribute("position");
      assert.equal(points.count % 3, 0);
      for (const attr of Object.values(body.attributes)) assert.ok(attr.array.every(Number.isFinite));
      body.computeBoundingBox();
      assert.ok(body.boundingBox!.max.z > 120 && body.boundingBox!.min.z < -180);
    }
  } finally { full.dispose(); compact.dispose(); }
});

test("@T14 the skipping stone lands at each wave and loses height on every bounce", () => {
  let prior = Infinity;
  for (let i=0; i<contacts.length; i++) {
    const t = contacts[i];
    assert.equal(stoneHeight(t), 0);
    if (!i) continue;
    assert.ok(speed * (t - contacts[i-1]) > 20);
    const peak = stoneHeight((t + contacts[i-1]) / 2);
    assert.ok(peak > 0 && peak < prior);
    prior = peak;
  }
  for (const x of [-150,150]) for (const z of [-50,50]) {
    const heading=skipHeading(x,z,3);
    assert.ok(Math.cos(heading)*x+Math.sin(heading)*z < 0);
  }
  assert.equal(stoneHeight(.99), 0);
});

test("@T14 fountain streams break at the nozzle and clear the field when the water lands", () => {
  const spray = windborne("lido")!;
  try {
    for (const serial of [1, 2, 3]) {
      const {geometry}=spray;
      spray.pose(0, serial);
      assert.equal(geometry.drawRange.count, 0);
      spray.pose(.4, serial);
      const points=geometry.getAttribute("position");
      const n=serial===3?7:5;
      const stride=points.count/7;
      assert.equal(geometry.drawRange.count, geometry.index!.count*n/7);
      for(let i=0;i<n;i++){
        const a=jet(i,serial);
        const head=new Vector3().fromBufferAttribute(points,(i+1)*stride-1);
        const u=Math.min(1,(.4-a.start)/a.flight);
        assert.ok(Math.abs(head.x-(a.sourceX+u*a.dx))<.001);
        assert.ok(Math.abs(head.z-(a.sourceZ+u*a.dz))<.001);
        assert.ok(Math.abs(head.y-(1+4*a.height*u*(1-u)))<.001);
        assert.ok(a.start+a.flight+.30<=1);
      }
      for (const t of [.1,.26,.42,.57,.7,.84,.99,1]) {
        spray.pose(t,serial);
        assert.ok(points.array.every(Number.isFinite));
        assert.ok(geometry.getAttribute("normal").array.every(Number.isFinite));
      }
      assert.equal(geometry.drawRange.count, 0);
    }
  } finally { spray.dispose(); }
});

test("@T14 lifted scenery shares its vertex buffers and the wax walls meet as they rise", () => {
  for (const world of ["paper", "tide", "hive"] as const) {
    const lift = windborne(world)!;
    try {
      const geom = lift.geometry;
      const points = geom.getAttribute("position");
      for (const serial of [1,2,3]) for (const time of [.03,.14,.22,.36,.6,.85,1]) {
        lift.pose(time,serial);
        assert.equal(geom.getAttribute("position"), points);
        assert.ok(points.array.every(Number.isFinite));
        assert.ok(geom.getAttribute("normal").array.every(Number.isFinite));
        assert.ok(geom.drawRange.count <= geom.index!.count);
        if (world === "tide" && time>=.81) assert.equal(geom.drawRange.count,0);
        if (world !== "hive") continue;
        const count = serial === 3 ? 10 : 7;
        const wall = points.count / 10;
        let seams = 0;
        // Opposite base vertices determine the physical center of each cell.
        const center = (i: number) => new Vector3().fromBufferAttribute(points, i)
          .add(new Vector3().fromBufferAttribute(points, i+3)).multiplyScalar(.5);
        for (let a=0; a<count*wall; a+=wall) for (let b=0; b<a; b+=wall) {
          const distance = center(a).distanceTo(center(b));
          assert.ok(distance >= 16*Math.sqrt(3)-.001, "overlapping cells");
          if (distance > 16*Math.sqrt(3)+.001) continue;
          let shared = 0;
          for (let i=a; i<a+6; i++) for (let j=b; j<b+6; j++) {
            if (Math.hypot(points.getX(i)-points.getX(j),points.getZ(i)-points.getZ(j))>.001) continue;
            assert.ok(Math.abs(points.getY(i+14)-points.getY(j+14)) < .002);
            shared++;
          }
          assert.equal(shared, 2, "each shared wall has two meeting corners");
          seams++;
        }
        assert.equal(seams, count===7 ? 12 : 18);
      }
    } finally { lift.dispose(); }
  }
});

test("@T14 mechanical and living banks keep their pivots, share buffers and return to rest", () => {
  for (const motion of [{}, {continuous:true}, {surge:.37}]) {
    const mesh = new BufferGeometry();
    const points = new Float32BufferAttribute([4,-5,7, 7,-2,11, 8,-3,7],3);
    const normals = new Float32BufferAttribute([0,1,0, 1,0,0, 0,0,1],3);
    mesh.setAttribute("position",points);
    mesh.setAttribute("normal",normals);
    const light = {uRimPhase:{value:0},uWorldEnergy:{value:0},uWake:{value:new Vector3()}};
    const animate = windTrain(mesh,[{first:0,end:2,x:4,z:7,ratio:.43,...motion}],light);
    const before = [...points.array], initial = [...normals.array];
    for(let i=1;i<=100;i++){
      light.uRimPhase.value=i/10;
      light.uWorldEnergy.value=Math.sin(i*Math.PI/100);
      animate();
      assert.equal(points.getX(0),4);
      assert.equal(points.getZ(0),7);
      assert.equal(points.getY(1),-2);
      assert.ok(Math.abs(Math.hypot(points.getX(1)-4,points.getZ(1)-7)-5)<1e-5);
      assert.ok(Math.abs(Math.hypot(normals.getX(1),normals.getZ(1))-1)<1e-6);
      assert.equal(points.updateRanges.length,1);
      assert.equal(normals.updateRanges.length,1);
      assert.deepEqual([...points.array.slice(6)],before.slice(6));
      const version = points.version;
      animate();
      assert.equal(points.version,version);
    }
    assert.notDeepEqual([...points.array],before);
    light.uRimPhase.value=light.uWorldEnergy.value=0;
    animate();
    assert.deepEqual([...points.array],before);
    assert.deepEqual([...normals.array],initial);
    mesh.dispose();
  }
});

test("@T14 modeled floors stay beneath the card plane in both camera modes", () => {
  for (const world of worldIds) for (const perspective of [false, true]) {
    const width = perspective ? 2450 : 790, depth = perspective ? 1500 : 900;
    const floor = dais(width, depth, world, perspective);
    try {
      const points = floor.getAttribute("position");
      assert.ok(points.count > 1000 && floor.index && floor.index.count % 3 === 0, world);
      for (const attribute of Object.values(floor.attributes)) {
        assert.equal(attribute.count, points.count, world);
        assert.ok(attribute.array.every(Number.isFinite), world);
      }
      assert.ok(floor.index.array.every(index => index < points.count));
      floor.computeBoundingBox();
      const { min, max } = floor.boundingBox!;
      assert.ok(max.z <= 0 && max.z > min.z + 1, world + " must have relief without clipping through cards");
      assert.ok(max.x >= width / 2 && min.x <= -width / 2);
      assert.ok(max.y >= depth / 2 && min.y <= -depth / 2);
    } finally {
      floor.dispose();
    }
  }
});

test("meridian environments are shared by public match id and leave device overrides local", () => {
  const tables = Array.from({length:96},(_,n)=>n.toString(16).padStart(32,"0"));
  const observed=new Set(tables.map(id=>worldFor(id,"random")));
  assert.deepEqual([...observed].sort(),[...worldIds].sort());
  for (const game of tables) {
    const selected=worldFor(game,"random");
    for(const theme of worldIds) assert.equal(worldFor(game,theme),theme);
    assert.equal(worldFor(game,"quiet"),undefined);
    assert.equal(worldFor(game,worldSetting("invalid")),selected);
  }
});

test("@T03 price-only offers fit the action rail unless any option needs more information", () => {
  const action = {
    id: "cast:A2", card: "A2", action: "cast",
    cost_options: [{ id: "hybrid-1", requirements: { B: 1 } }, { id: "hybrid-2", requirements: { G: 1 } }],
    form: { v: 1, fields: [], submit_label: "Cast",
      variants: { field: "cost_option", options: [{ value: "hybrid-1" }, { value: "hybrid-2" }] } },
  };
  assert.equal(isCompactPayment(action, {}), true);
  assert.equal(isCompactPayment({ ...action, action: "activate" }, {}), false);
  assert.equal(isCompactPayment({ ...action, cost_options: [] }, {}), false);
  const options = [{ value: "hybrid-1" }, { value: "hybrid-2", fields: [{ name: "x", control: "integer" }] }];
  assert.equal(isCompactPayment({ ...action, form: { ...action.form, variants: { options } } }, { cost_option: "hybrid-1" }), false);
});

test("@T03 release text follows only legal drop actions, including alternatives", () => {
  const cast = { id: "spell", action: "cast", card: "a" } as const;
  const channel = { id: "channel", action: "activate", from: "hand", source: "a" } as const;
  assert.equal(releaseLabel([]), undefined);
  assert.equal(releaseLabel([{ ...channel, from: "battlefield" }]), undefined);
  assert.equal(releaseLabel([channel]), "Release to activate");
  assert.equal(releaseLabel([cast]), "Release to cast");
  assert.equal(releaseLabel([{ ...cast, action: "play_land" }]), "Release to play");
  assert.equal(releaseLabel([cast, channel]), "Release to choose");
});

test("@T03 previews a graveyard discount even when the colored mana is missing", () => {
  const spell = { id: "a", n: "The Cauldron of Eternity", m: "{10}{B}{B}",
    o: "This spell costs {2} less to cast for each creature card in your graveyard.\nAnother ability." };
  const golem = { t: "Artifact Creature — Golem" };
  const preview = (count: number, actions: import("../src/generated/protocol").LegalAction[] = []) => selectHandFan([spell], new Map(), [], "A",
    () => actions, {}, [...Array(count).fill(golem), {t:"Artifact"}, {t:"Creature", tok:1}, {t:"Creature", fd:1}]).cards[0];
  assert.equal(preview(4).manaCost, "{2}{B}{B}");
  assert.equal(preview(5).manaCost, "{B}{B}");
  assert.equal(preview(6).manaCost, "{B}{B}");
  assert.equal(preview(6).castable, false);
  assert.equal(preview(6, [{id:"cast:a", action:"cast", card:"a",
    cost_options:[{id:"normal", requirements:{GENERIC:1,B:2}}]}]).manaCost, "{1}{B}{B}");
});

test("@T03 combines only issued offers, preserves the physical hand and expires exact refs", () => {
  const current = view();
  const hand = [{ id: "hand-a", n: "Basic land" }];
  const offers = handZoneOffers(current);
  assert.deepEqual(Array.from(offers).map(([ref, offer]) => [ref, offer.actions.length]), [["exile-a", 2], ["known-a", 1]]);
  const layout = selectHandFan(hand, offers, ["known-a"], "A", () => []);
  assert.deepEqual(layout.cards.map(card => [card.id, card.offered]), [
    ["hand-a", false], ["known-a", true], ["exile-a", true],
  ]);
  const revoked = handZoneOffers({ ...current, principal: "pilot:B" });
  assert.deepEqual(selectHandFan(hand, revoked, layout.extras, "A", () => []).cards.map(card => card.id), ["hand-a"]);
  assert.equal(hand.length, 1);
});

test("@T03 keeps external cards visible only while their current projection allows it", () => {
  const current = view();
  const state = {
    players: {
      A: { hand: [], cmd: [{id:"a", n:"First", cmd:1}, {id:"b", n:"Partner", cmd:true}, {id:"d", n:"Dungeon"}],
        ex: [{id:"x", n:"Journey"}, {id:"y", n:"Unrelated"}, {id:"z", n:"?", fd:1}],
        gy: [{id:"g", n:"Recall"}, {id:"h", n:"Expired"}] },
      B: { cmd: [{id:"c", n:"Their commander", cmd:1}], ex: [{id:"r", n:"Allowed"}] },
    },
    action_explanations: { x:{hand_area:"adventure"}, z:{hand_area:"exile"},
      g:{hand_area:"graveyard"}, r:{hand_area:"exile"}, h:{reason:"unsupported_face_or_zone_permission"} },
  };
  const projected: ProjectedView = { ...current, state, decision: null };
  const rail = (packet: ProjectedView) => tabletopHandZones(packet, handZoneOffers(packet));
  const initial = rail(projected);
  assert.deepEqual([...initial.keys()], ["g", "x", "a", "b", "r"]);
  const cards = selectHandFan([], initial, [], "A", () => []).cards;
  assert.equal(cards.find(c => c.id === "x")?.area, "Adventure");
  assert.equal(cards.find(c => c.id === "a")?.area, "Commander");
  assert.ok(cards.every(c => !c.playable && !c.castable && !c.offeredCost && !c.dropHint));
  const offered = rail({...projected, decision: {...current.decision!, legal_actions:[
    {id:"cast:a", action:"cast", card:"a"}, {id:"activate:b", action:"activate", source:"b"},
    {id:"cast:g", action:"cast", card:"g"},
  ]}});
  assert.equal(offered.get("a")?.actions.length, 1);
  assert.equal(offered.get("b")?.actions.length, 0);
  assert.equal(offered.get("g")?.actions.length, 1);
  assert.equal(rail(projected).get("g")?.actions.length, 0);
  assert.deepEqual([...rail({...projected, state:{players:state.players}}).keys()], ["a","b"]);
  assert.equal(rail({...projected, principal:"spectator"}).size, 0);
  assert.deepEqual([...rail({...projected, principal:"pilot:B", state:{players:state.players}}).keys()], ["c"]);
});

test("@T05 quotes authorized costs with an empty hand and does not substitute printed mana", () => {
  const current = view();
  const players = current.state.players as Record<string, Record<string, unknown>>;
  const exile = { id: "exile-a", n: "Alternate cast", m: "{R}" };
  const cost = { id: "alternate", requirements: { GENERIC: 2, R: 1 } };
  const action = { id: "cast:exile-a", action: "cast", card: exile.id, cost_options: [cost] };
  const packet = {
    ...current,
    state: { ...current.state, players: { ...players, A: { ...players.A, hand: [], ex: [exile], known_top: [] } } },
    decision: { ...current.decision!, legal_actions: [action] },
  } as ProjectedView;
  const entry = (projected: ProjectedView) => selectHandFan([], handZoneOffers(projected), [], "A", () => []).cards[0];
  assert.equal(entry(packet).offeredCost, "{2}{R}");
  assert.equal(entry(packet).manaCost, undefined);
  assert.equal(entry({ ...packet, decision: null }), undefined);
  assert.equal(entry({ ...packet, principal: "pilot:B" }), undefined);
  assert.equal(entry({
    ...packet, decision: { ...packet.decision!, legal_actions: [{ ...action,
      cost_options: [cost, { id: "second", requirements: { GENERIC: 1, R: 2 } }],
    }] },
  }).offeredCost, "Choose a cost");
  assert.equal(entry({
    ...packet, decision: { ...packet.decision!, legal_actions: [{ ...action,
      cost_options: [{ ...cost, target_costs: { prices: [] } }],
    }] },
  }).offeredCost, "Cost depends on targets");
});

test("@T35 keeps a full print beside its source and clear of dock controls", () => {
  const field = { left: 12, top: 48, right: 1126, bottom: 756 };
  const card = { left: 476, top: 106, right: 550, bottom: 196 };
  const tray = { left: 838, top: 598, right: 1126, bottom: 748 };
  const height = 450;
  const preview = placeInspectionPreview(field, card, [tray], 740, height);
  assert.ok(preview);
  assert.ok(preview.left >= card.right + 10);
  assert.ok(preview.left + preview.width <= field.right);
  assert.ok(preview.top + Math.min(height, preview.maxHeight) <= tray.top - 10);
  assert.ok(preview.width >= 300);
  assert.equal(placeInspectionPreview(
    { left: 12, top: 15, right: 250, bottom: 250 },
    { left: 40, top: 45, right: 220, bottom: 210 }, [], 740, 470,
  ), undefined);
});

test("@T35 retains the pin on a later hover and rejects stale or private presentations", () => {
  const mark = (ref: string): InspectionTarget<null> => ({
    ref, incarnation: ref, role: "hand", scope: "main", session: "A", anchor: null, token: Symbol(ref),
  });
  const pin = mark("pinned");
  const old = mark("old");
  const hover = mark("new");
  const state = { hover, pin };
  assert.equal(activeInspection(endInspection(state, old.token), () => true), hover);
  assert.equal(activeInspection(endInspection(state, hover.token), () => true), pin);
  assert.equal(activeInspection(state, mark => mark.ref === "pinned"), pin);
  assert.equal(activeInspection(state, () => false), undefined);
  const cards = inspectableCards(view());
  assert.ok(cards.main.has("hand-a"));
  assert.ok(cards.companion.has("exile-a"));
  assert.ok(!cards.main.has("private-b"));
  assert.ok(!cards.companion.has("hidden-a"));
  assert.ok(cards.choices.has("candidate"));
  assert.ok(!cards.main.has("candidate"));
  assert.ok(!cards.companion.has("candidate"));
});

test("@T06 projects CSS anchors through a pitched orthographic plane without DPR drift", () => {
  for (const [width, height] of [[1102, 720], [1555, 1020], [2556, 1877]]) {
    const size = { width, height };
    for (const [x, y] of [[16, 21], [width - 20, height - 24], [width / 2, height / 2]]) {
      const roundTrip = worldToScreen(screenToWorld({ x, y }, size, faceHeight), size);
      assert.ok(Math.abs(roundTrip.x - x) < 0.01);
      assert.ok(Math.abs(roundTrip.y - y) < 0.01);
    }
  }
});


test("the last opposing elimination leaves the pilot and their cards at the same screen coordinates", () => {
  const empty = { count: 0 };
  const seat: SceneSeat = { id: "A", name: "Seat A", life: 38, hand: 4, accent: "#82e5d0",
    zones: { ex: empty, cmd: empty, lib: empty, gy: empty },
    lanes: { creatures: [{id: "A42", name: "Llanowar Elves"}], lands: [], support: [], planeswalkers: [] } };
  for (const size of [{width: 1126, height: 716}, {width: 3110, height: 2040}]) {
    const duel = layoutBoard(size, [seat, {...seat, id: "B"}], "A", {});
    const win = layoutBoard(size, [seat], "A", {});
    assert.deepEqual(win.seats[0].avatar, duel.seats.find(s => s.seat.id === "A")?.avatar);
    assert.deepEqual(win.cards, duel.cards.filter(c => c.seat === "A"));
  }
});

test("@T22 a crowded near board borrows land space for a third row without moving the hand", () => {
  const empty = { count: 0 };
  const make = (count: number, prefix: string) => Array.from({length: count}, (_, i) =>
    ({id: prefix + i, name: prefix + i, tapped: true}));
  function layout(count: number) {
    const seat: SceneSeat = { id:"A", name:"A", life:40, hand:3, accent:"#fff",
      zones:{ex:empty, cmd:empty, lib:empty, gy:empty},
      lanes:{creatures:make(count,"c"),support:make(3,"s"),lands:make(9,"l"),planeswalkers:[]} };
    return layoutBoard({width:1320,height:880},[seat],"A",{},false);
  }
  const sparse = layout(2).lanes.find(lane => lane.label.includes("lands"))!;
  const board = layout(18);
  const lands = board.lanes.find(lane => lane.label.includes("lands"))!;
  const cards = board.cards.filter(card => card.lane === "creatures");
  assert.equal(cards.length, 18);
  assert.equal(new Set(cards.map(card => card.y)).size, 3);
  assert.ok(lands.y > sparse.y);
  assert.ok(cards.every(card => card.y + card.height <= lands.y));
  assert.ok(Math.abs(lands.y + lands.height - sparse.y - sparse.height) < .01);
});

test("Dungeon visits reserve their own card only while a public room is active", () => {
  const visit = dungeonVisit({ dungeon_room_v1: { dungeon: "Undercity", room: "Secret Entrance", exits: ["Forge", "Lost Well"] } });
  assert.ok(visit);
  assert.equal(roomPrint(visit)?.printing, "2c65185b-6cf0-451d-985e-56aa45d9a57d");
  assert.notDeepEqual(roomPrint(visit), roomPrint({ ...visit, room: "Lost Well" }));
  assert.equal(roomPrint({ ...visit, room: "__proto__" }), undefined);
  assert.equal(dungeonVisit({ dungeon_journey: { completed: 2 } }), undefined);
  assert.equal(dungeonVisit({ dungeon_room_v1: { room: "Secret Entrance" } }), undefined);
  const empty = { count: 0 };
  const players = [..."ABCD"].map((id): SceneSeat => ({
    id, name: "Seat " + id, life: 40, hand: 7, accent: "#82e5d0", dungeon: id === "A" ? visit : undefined,
    zones: { ex: empty, cmd: empty, lib: empty, gy: empty },
    lanes: {
      creatures: Array.from({ length: 14 }, (_, i) => ({ id: id + i, name: "Creature" })),
      lands: [{ id: id + "land", name: "Land" }], support: [], planeswalkers: [],
    },
  }));
  for (const [width, height] of [[1126, 717], [2480, 1560]]) for (const perspective of [true, false]) {
    const board = layoutBoard({ width, height }, players, "A", {}, perspective);
    const map = board.seats.find(row => row.seat.id === "A")!.dungeonCard;
    assert.ok(map);
    for (const seat of board.seats) if (seat.seat.id !== "A") assert.equal(seat.dungeonCard, undefined);
    for (const lane of board.lanes.filter(row => row.seat === "A")) {
      assert.ok(lane.x >= map.x + map.width || lane.y >= map.y + map.height);
    }
    assert.equal(board.cards.some(row => row.card?.name === "Undercity"), false);
    const completed = layoutBoard({ width, height }, players.map(row => ({ ...row, dungeon: undefined })), "A", {}, perspective);
    assert.equal(completed.seats.some(row => row.dungeonCard), false);
  }
});

test("@T22 resolves the original group through representative loss and uniform updates", () => {
  const empty = { count: 0 };
  const copies = Array.from({ length: 36 }, (_, index): SceneCard =>
    ({ id: `copy-${index + 1}`, name: "Construct", stackKey: "original" }));
  const seat: SceneSeat = { id: "A", name: "Seat A", life: 40, hand: 7, accent: "#82e5d0",
    zones: { ex: empty, cmd: empty, lib: empty, gy: empty },
    lanes: { creatures: copies, lands: [], support: [], planeswalkers: [] } };
  const layout = layoutBoard({ width: 1126, height: 717 }, [seat], "A", {}, false);
  const row = layout.cards.find(card => card.lane === "creatures")!;
  const selection = selectBattlefieldGroup(row)!;
  assert.equal(selection.memberRefs.size, 36);

  const withCopies = (creatures: SceneCard[]) => [{ ...seat, lanes: { ...seat.lanes, creatures } }];
  const survivors = copies.slice(1);
  const split = [{ ...copies[0], tapped: true, stackKey: "tapped" }, ...survivors];
  assert.deepEqual(liveBattlefieldGroup(withCopies(split), selection), survivors);
  assert.deepEqual(liveBattlefieldGroup(withCopies(survivors), selection), survivors);

  const uniformlyChanged = survivors.map(card => ({ ...card, stackKey: "changed" }));
  assert.deepEqual(liveBattlefieldGroup(withCopies(uniformlyChanged), selection), uniformlyChanged);
  const ambiguous = [{ ...uniformlyChanged[0], stackKey: "other" }, ...uniformlyChanged.slice(1)];
  assert.deepEqual(liveBattlefieldGroup(withCopies(ambiguous), selection), []);
  assert.deepEqual(liveBattlefieldGroup(withCopies([{ id: "new", name: "Construct", stackKey: "original" }]), selection), []);
});

test("@T22 paginates distinct permanents at capacity boundaries without losing references", () => {
  const empty = { count: 0 };
  const cards = Array.from({ length: 36 }, (_, index): SceneCard => ({ id: `test-${index + 1}`, name: "Permanent" }));
  const seat: SceneSeat = { id: "A", name: "Seat A", life: 40, hand: 7, accent: "#82e5d0",
    zones: { ex: empty, cmd: empty, lib: empty, gy: empty },
    lanes: { creatures: [], lands: [], support: [], planeswalkers: [] } };
  const packed = (count: number, page = 0) => layoutBoard({ width: 470, height: 520 },
    [{ ...seat, lanes: { ...seat.lanes, support: cards.slice(0, count) } }], "A", { "A:support": page }, false);
  const numPages = (result: ReturnType<typeof packed>) => result.lanes.find(lane => lane.key === "A:support")!.pages;
  const firstOverflow = Array.from({ length: 34 }, (_, index) => index + 3).find(count => numPages(packed(count)) > 1)!;
  assert.ok(firstOverflow > 3);
  assert.equal(numPages(packed(firstOverflow - 2)), 1);
  assert.equal(numPages(packed(firstOverflow - 1)), 1);
  for (const count of [firstOverflow, 36]) {
    const visible = Array.from({ length: numPages(packed(count)) }, (_, page) =>
      packed(count, page).cards.filter(card => card.lane === "support").map(card => card.card!.id)).flat();
    assert.deepEqual(visible, cards.slice(0, count).map(card => card.id));
  }
});

test("@T06 retains the four fixed wells, only occupied lanes and physical hit bounds", () => {
  const empty = { count: 0 };
  const fixture: SceneSeat = {
    id: "A", name: "Seat A", life: 40, hand: 7, accent: "#82e5d0",
    zones: { ex: empty, cmd: empty, lib: empty, gy: empty },
    lanes: { creatures: [{ id: "creature", name: "Creature", stats: "3/3" }], lands: [], support: [], planeswalkers: [] },
  };
  const bounds = { width: 1102, height: 720 };
  const layout = layoutBoard(bounds, [fixture, { ...fixture, id: "B", lanes: { ...fixture.lanes, creatures: [] } }], "A", {}, false);
  const localZones = layout.cards.filter(row => row.seat === "A" && row.zone);
  assert.deepEqual(localZones.map(row => row.zone), ["ex", "cmd", "lib", "gy"]);
  assert.equal(localZones[0].x, localZones[2].x);
  assert.equal(localZones[1].x, localZones[3].x);
  assert.equal(localZones[0].y, localZones[1].y);
  assert.equal(localZones[2].y, localZones[3].y);
  assert.deepEqual(layout.lanes.map(lane => lane.key), ["B:lands", "A:creatures", "A:lands"]);
  assert.ok(layout.lanes[2].x > localZones[3].x + localZones[3].width);
  const laneGuide = layout.guides.find(guide => guide.from.x === guide.to.x && guide.from.y < guide.to.y);
  assert.ok(laneGuide);
  const near = perspectivePoint(laneGuide.to, bounds, guideHeight);
  const far = perspectivePoint(laneGuide.from, bounds, guideHeight);
  assert.ok(Math.abs(near.x - far.x) > 0.1);
  assert.equal(worldToScreen(screenToWorld(laneGuide.from, bounds, guideHeight), bounds).x, laneGuide.from.x);
  for (const row of layout.cards) {
    assert.ok(row.x >= 0 && row.y >= 0);
    assert.ok(row.x + row.width <= bounds.width && row.y + row.height <= bounds.height);
  }
});

test("@T08 choice navigation follows the eligible seat and preserves a deliberate seat override", () => {
  const seat = (id: string): SceneSeat => ({
    id, name:id, life:40, hand:7, accent:"#589",
    zones:{cmd:{count:1},gy:{count:0},lib:{count:82},ex:{count:0}},
    lanes:{creatures:[{id:id+"1",name:"Host",related:[
      {placement:"side",card:{id:id+"2",name:"Equipment"}},
    ]}], support:[],planeswalkers:[],lands:[]},
  });
  const [a,b,c,d] = ["A","B","C","D"].map(seat);
  const choice = (refs:string[],selected:string[]=[]):ChoiceNavigation => ({
    eligible:new Set(refs),selected:new Set(selected),payment:false,
  });
  assert.equal(choiceOpponent([b,c,d],b,choice(["C2"])),c);
  assert.equal(choiceOpponent([b,c,d],b,choice(["C"])),c);
  assert.equal(choiceOpponent([b,c,d],b,choice(["C2","B1"])),b);
  assert.equal(choiceOpponent([b,c,d],b,choice(["C2"]),"D"),d);
  assert.equal(choiceOpponent([b,c,d],b,choice(["A1"],["C1"])),c);
  assert.equal(choiceOpponent([b,c,d],b,choice(["A1","stack","in-hand"])),b);
  assert.equal(choiceOpponent([b,c,d],b),b);
  assert.ok(!seatHasChoice({...a,retiring:true},new Set(["A1"])));
});

test("@T08 a paged payment keeps every group reachable and does not mutate the normal layout", () => {
  const many = (id:string,n:number):SceneCard[] => Array.from({length:n},(_,i)=>({id:id+i,name:"Card "+i}));
  const seat=(id:string):SceneSeat=>({
    id, name:id, life:40, hand:8, accent:"#678",
    zones:{cmd:{count:1},gy:{count:1},lib:{count:39},ex:{count:0}},
    lanes:{creatures:many(id+"c",33),support:many(id+"s",8),planeswalkers:many(id+"w",2),lands:many(id+"l",7)},
  });
  const players=[seat("A"),seat("C")];
  const normal=Object.freeze({"A:creatures":0,"C:creatures":1});
  for(const perspective of [false,true]) for(const [width,height,clearance] of [[568,229,94],[844,299,94],[390,580,112],[1120,715,0],[3174,2035,0]]) {
    const layout=(active?:ChoiceNavigation)=>clearance
      ? layoutPlayerBoard({width,height},players,"A",normal,perspective,clearance,width>height,active)
      : layoutBoard({width,height},players,"A",normal,perspective,width,0,0,active);
    const idle=layout();
    const choice:ChoiceNavigation={source:"Ac0",eligible:new Set(["Ac32"]),selected:new Set(["Cc32"]),payment:true};
    const paying=layout(choice);
    const seen = new Set<string>();
    for (const ref of ["Ac0","Ac32","Cc32"]) assert.equal(paying.cards.filter(c=>c.card?.id===ref).length,1,ref+" at "+width);
    const lane=paying.lanes.find(l=>l.key==="A:creatures")!;
    assert.equal(lane.choices?.[lane.current].eligible,1);
    for(let page=0;page<lane.pages;page++){
      const manual=layout({...choice,pages:{[lane.key]:page}});
      assert.equal(manual.lanes.find(l=>l.key===lane.key)?.current,page);
      const cards=manual.cards.filter(c=>c.laneKey===lane.key);
      assert.equal(new Set(cards.map(c=>c.key)).size,cards.length);
      for(const card of cards) {
        seen.add(card.card!.id);
        assert.ok(card.x+card.width<=lane.x+lane.width+.01 && card.y+card.height<=lane.y+lane.height+.01);
      }
    }
    assert.equal(seen.size,33);
    assert.deepEqual(layout(),idle);
  }
});

test("@T08 a choice can reveal a stacked attachment or tapped land on another page", () => {
  const many = (id:string,n:number):SceneCard[] => Array.from({length:n},(_,i)=>({id:id+i,name:"Card "+i}));
  const make=(id:string):SceneSeat=>({
    id,name:id,life:40,hand:4,accent:"#ccc",
    zones:{cmd:{count:0},lib:{count:36},ex:{count:0},gy:{count:3}},
    lanes:{creatures:[...many(id+"c",26),{id:id+"h",name:"Host",related:[
      {placement:"side",card:{id:id+"a",name:"Aura"}},
      {placement:"side",card:{id:id+"e",name:"Equipment"}},
    ]}],lands:[...many(id+"u",13),...many(id+"t",15).map(c=>({...c,tapped:true}))],support:[],planeswalkers:[]},
  });
  const states=[make("A"),make("B"),make("C"),make("D")];
  const output=layoutBoard({width:1126,height:716},states,"A",{},true,1126,0,0,
    {eligible:new Set(["Ce","Ct14"]),selected:new Set(),payment:false});
  const byRef=(id:string)=>output.cards.find(c=>c.card?.id===id);
  assert.equal(byRef("Ce")?.relation?.host,"Ch");
  assert.equal(byRef("Ce")?.stack?.length,2);
  assert.ok(byRef("Ch"));
  assert.equal(byRef("Ct14")?.laneKey,"C:lands:tapped");
  assert.ok(output.lanes.find(l=>l.key==="C:lands:tapped")!.current>0);
  assert.equal(output.lanes.find(l=>l.key==="C:lands:untapped")!.current,0);
});

test("@T18 compact players retain the same local drop zone and usable lands on rotation", () => {
  const player=(id:string):SceneSeat=>({
    id, name:"Seat "+id, life:40, hand:7, accent:"#81e0cd",
    zones:{cmd:{count:1},ex:{count:0},lib:{count:91},gy:{count:1}},
    lanes:{creatures:[{id:id+"1",name:"Creature"}],support:[],planeswalkers:[],
      lands:[{id:id+"2",name:"Forest",tapped:true}]},
  });
  for (const [width,height,clearance] of [[320,359,112],[390,639,112],[568,229,94],[844,299,94],[960,408,110]]) {
    const size={width,height}, pair=width>height;
    for (const perspective of [true,false]) {
      const field=layoutPlayerBoard(size,[player("C"),player("A")],"A",{},perspective,clearance,pair);
      assert.deepEqual(field.seats.filter(s=>s.local).map(s=>s.seat.id),["A"]);
      assert.equal(field.cards.filter(c=>c.zone).length,8);
      assert.equal(field.cards.filter(c=>c.lane==="lands").length,2);
      assert.equal(field.cards.filter(c=>c.lane==="creatures").length,2);
      const a=field.seats.find(s=>s.local)!, c=field.seats.find(s=>!s.local)!;
      if(pair)assert.ok(a.x+a.width<=c.x);
      else assert.ok(a.y>=c.y+c.height);
      for(const item of field.cards) {
        const b=perspective ? perspectiveBounds(item,size,placementFace(item)) : item;
        const context=JSON.stringify({size,perspective,item:item.key,b});
        assert.ok(b.x>=-1 && b.y>=-1 && b.x+b.width<=width+1 && b.y+b.height<=height-clearance+1,context);
        assert.ok(b.width>=16 && b.height>=18,context);
      }
    }
  }
});

test("@T03 paired landscape fits the opening hand beside the commander and keeps the fourth card after drawing", () => {
  // 568px viewport less 182px for actions and 97px for the command rail.
  const bounds = {width:289, height:229, referenceHeight:320, maximumSlots:7, pageWidth:104, preferredCenter:187};
  const opening = layoutFan(bounds, 7, 0, 0);
  assert.equal(opening.capacity, 7);
  assert.ok(opening.slots.every(slot => slot.hitRight - slot.hitLeft >= 28));
  const paged = layoutFan({...bounds, leftInset:bounds.pageWidth}, 8, 0, 0);
  assert.equal(paged.slots[3].index, 3);
  assert.ok(paged.slots.every(slot => slot.hitLeft >= bounds.pageWidth && slot.hitRight - slot.hitLeft >= 28));
  const last = layoutFan({...bounds, leftInset:bounds.pageWidth}, 8, 7, paged.capacity);
  assert.equal(last.slots.at(-1)?.index, 7);
});

test("@T03 the raised touch card and neighboring hit areas clear the paging controls", () => {
  const gutter=104;
  const landscape=layoutFan({width:386,height:229,referenceHeight:320,maximumSlots:7,
    pageWidth:gutter,leftInset:gutter,preferredCenter:284},8,0,0);
  for (const {index} of landscape.slots) {
    const spread=spreadFan(landscape,386,index,gutter);
    const selected=spread.slots.find(slot=>slot.index===index)!;
    assert.ok(selected.liftX-spread.width*selected.liftScale/2>=gutter);
    assert.ok(selected.liftX+spread.width*selected.liftScale/2<=386);
    assert.ok(spread.slots.every(slot=>slot.hitLeft>=gutter && slot.hitRight>slot.hitLeft));
  }
  const portrait=layoutFan({width:320,height:359,referenceHeight:568,maximumSlots:7,liftInset:122},8,1,0);
  for(const slot of portrait.slots) {
    assert.ok(slot.liftTop>=31 && slot.liftTop+portrait.height*slot.liftScale<=359-122+1);
  }
});

test("@T18 every spectator station keeps its public cards, hand and four zones on one surface", () => {
  const seats = [..."ABCD"].map((id): SceneSeat => ({
    id, name: "Seat " + id, hand: 7, life: 40, accent: "#87dcba",
    lanes: {
      creatures: Array.from({ length: 9 }, (_, i) => ({ id: id + i, name: "Creature " + i })),
      support: [], planeswalkers: [], lands: [{ id: id + "land", name: "Forest", tapped: id === "C" }],
    },
    zones: { ex: { count: 0 }, lib: { count: 91 }, cmd: { count: 1 }, gy: { count: 2 } },
  }));
  for (const size of [{width:320,height:425},{width:390,height:705},{width:568,height:181},
    {width:844,height:244},{width:768,height:888},{width:1199,height:680}]) {
    for (const perspective of [false, true]) for (const count of [2,3,4]) {
      const layout = layoutWatchBoard(size, seats.slice(0,count), {}, perspective, 0);
      assert.equal(layout.seats.length, count);
      const seatsByID = new Set(layout.seats.map(s => s.seat.id));
      assert.equal(seatsByID.size, count);
      for (const {seat} of layout.seats) {
        const cards = layout.cards.filter(row => row.seat === seat.id);
        assert.equal(cards.filter(row => row.zone).length, 4);
        assert.ok(cards.some(row => row.lane === "creatures" && row.height >= 20));
        assert.ok(cards.some(row => row.lane === "lands" && row.width >= 14));
        for (const card of cards) {
          const rect = perspective ? perspectiveBounds(card, size, placementFace(card)) : card;
          assert.ok(rect.x >= -1 && rect.y >= -1 && rect.x+rect.width <= size.width+1 && rect.y+rect.height <= size.height+1,
            JSON.stringify({ size, count, perspective, card: card.key, rect }));
        }
      }
    }
  }
});

test("@T15 compact spells fit an open slot inside the caster's board or stay in the stack", () => {
  const caster = { x: 282, y: 0, width: 117, height: 176 };
  const obstacle = { ...caster, height: 30 };
  const lands = { ...caster, y: 95, height: 75 };
  const slot = tableauSpace(568, 176, [obstacle, lands], 0, caster);
  assert.ok(slot && slot.x >= caster.x && slot.x + slot.width <= caster.x + caster.width);
  assert.ok(slot.width >= 44 && slot.y > obstacle.height && slot.y + slot.height < lands.y);
  assert.equal(tableauSpace(568, 176, [caster], 0, caster), undefined);
});

test("@T06 keeps the zone wells fixed while making room for sparse and dense battlefields", () => {
  const empty = { count: 0 };
  const items = (prefix: string, amount: number) => Array.from({ length: amount }, (_, index) => ({
    id: prefix + "-" + index, name: prefix, tapped: index % 5 === 4,
  }));
  function seat(id: string, dense: boolean): SceneSeat {
    return {
      id, name: "Seat " + id, life: 40, hand: 7, accent: "#82e5d0",
      zones: { ex: empty, cmd: empty, lib: empty, gy: empty },
      lanes: {
        creatures: items(id + "-creature", dense ? 23 : 4), support: items(id + "-support", dense ? 20 : 3),
        planeswalkers: items(id + "-walker", dense ? 10 : 1), lands: items(id + "-land", 5),
      },
    };
  }
  for (const [width, height] of [[1126, 715], [1126, 719], [1550, 1010], [2070, 1350], [3040, 1860], [3130, 2050]]) {
    const pilot = seat("A", true);
    const lanes = { ...pilot.lanes, creatures: items("c", 14), support: items("s", 14), planeswalkers: [] };
    const table = layoutBoard({width, height}, [{...pilot, lanes}, seat("B", false)], "A", {});
    for (const kind of ["creatures","support"] as const) {
      const visible = table.cards.filter(row => row.seat === "A" && row.lane === kind);
      assert.equal(visible.length, 14, kind + " capacity " + width);
      assert.equal(new Set(visible.filter(row => !row.card?.tapped).map(row => row.y)).size, 2);
      assert.ok(visible.every(row => row.y + row.height <= table.lanes.find(lane => lane.key.startsWith("A:lands"))!.y));
    }
  }
  for (const [width, height] of [[1102, 720], [1555, 1032], [2057, 1381], [2560, 1927]]) {
    const size = { width, height };
    const [own, ...opponents] = [seat("A", false), seat("B", true), seat("C", true), seat("D", true)];
    const layout = layoutBoard(size, [own, ...opponents], "A", {});
    const sparseSeats = [own, ...opponents].map(player => ({ ...player,
      lanes: { ...player.lanes, creatures: items(player.id + "-sparse", 2), support: [], planeswalkers: [] },
    }));
    const sparse = layoutBoard(size, sparseSeats, "A", {});
    for (const player of sparseSeats) {
      const well = layout.cards.find(card => card.seat === player.id && card.zone === "cmd")!;
      const cards = sparse.cards.filter(card => card.seat === player.id && card.lane === "creatures");
      assert.equal(cards.length, 2);
      assert.ok(cards.every(card => card.height > well.height));
      assert.deepEqual(sparse.cards.find(card => card.key === well.key), well);
    }
    const plane = tableSurface(size);
    for (const y of [plane.y, plane.y + plane.height]) {
      assert.ok(perspectivePoint({ x: plane.x, y }, size, 0).x < 0);
      assert.ok(perspectivePoint({ x: plane.x + plane.width, y }, size, 0).x > width);
    }
    assert.ok(perspectivePoint(plane, size, 0).y < 0);
    assert.ok(perspectivePoint({ x: plane.x, y: plane.y + plane.height }, size, 0).y > height);
    const ownWells = layout.cards.filter(card => card.seat === "A" && card.zone);
    const ownLands = layout.cards.filter(card => card.seat === "A" && card.lane === "lands");
    const bottom = (card: typeof ownWells[number]) => perspectivePoint({ x: card.x, y: card.y + card.height }, size, faceHeight + 2).y;
    assert.ok(ownLands.length > 1);
    for (const card of ownWells.slice(2)) {
      assert.ok(Math.abs(height - bottom(card) - 9) < 0.1);
    }
    assert.ok(ownLands.every(card => height - bottom(card) > 50));
    const ownTapped = ownLands.filter(card => card.card?.tapped);
    assert.ok(ownTapped.every(card => ownLands.filter(land => !land.card?.tapped)
      .every(land => card.x >= land.x + land.width)));
    for (const { seat: opponent, zoneDock } of layout.seats.filter(placement => !placement.local)) {
      const visible = layout.cards.filter(card => card.seat === opponent.id);
      const permanents = visible.filter(card => card.lane && card.lane !== "lands");
      assert.ok(permanents.length >= 12, "visible nonlands at " + width + ": " + permanents.length);
      const [command, exile, library, grave] = visible.filter(card => card.zone);
      assert.deepEqual([command, exile, library, grave].map(card => card.zone), ["cmd", "ex", "lib", "gy"]);
      assert.ok(command.y < exile.y && exile.y < library.y);
      assert.equal(command.x, exile.x);
      assert.equal(library.x, exile.x);
      assert.equal(library.y, grave.y);
      assert.ok(grave.x > library.x + library.width);
      assert.ok(layout.lanes.find(lane => lane.key.startsWith(opponent.id + ":lands"))!.x > grave.x + grave.width);
      assert.deepEqual(zoneDock?.compact.map(card => card.zone), ["cmd", "ex", "lib", "gy"]);
      assert.ok(permanents.every(card => card.x > zoneDock!.x + zoneDock!.width));
      for (const row of visible) {
        const projected = perspectiveBounds(row, size, faceHeight + 2);
        assert.ok(projected.x >= 0 && projected.x + projected.width <= width);
        assert.ok(projected.y >= 0 && projected.y + projected.height <= height);
      }
    }
  }
});

test("@T08 packs attached cards beside a host and linked exile underneath within one reserved footprint", () => {
  const empty = { count: 0 };
  const host: SceneCard = {
    id: "host", name: "Creature", related: [
      { placement: "side", card: { id: "equipment", name: "Equipment" } },
      { placement: "under", card: { id: "exiled", name: "Linked card" } },
    ],
  };
  const other: SceneCard = { id: "neighbor", name: "Neighbor" };
  const seat: SceneSeat = {
    id: "A", name: "Seat A", life: 40, hand: 7, accent: "#82e5d0",
    zones: { ex: empty, cmd: empty, lib: empty, gy: empty },
    lanes: { creatures: [host, other], support: [], planeswalkers: [], lands: [] },
  };
  const layout = layoutBoard({ width: 1102, height: 720 }, [seat], "A", {});
  const [exile, base, equipped, neighbor] = layout.cards.filter(card => card.lane === "creatures");
  assert.equal(base.key, host.id);
  assert.equal(equipped.relation?.host, host.id);
  assert.equal(exile.relation?.placement, "under");
  assert.ok(equipped.x > base.x + base.width / 2);
  assert.ok(equipped.height >= 32 && exile.height >= 32 && base.height >= 66);
  assert.ok(equipped.x + equipped.width < neighbor.x);
  assert.ok(exile.y + exile.height > base.y + base.height);
  assert.ok(placementFace(exile) < placementFace(base));
  assert.equal(exile.zone, undefined);
});

test("@T35 card details reveal an identity only when the face-down projection supplies it", () => {
  const view = { definitions: { oracle: { n: "Private identity", t: "Instant", o: "Printed Oracle text" } } };
  const hidden = relatedCardDetails({ cid: "oracle", id: "B1", n: "?", fd: 1, t: "Creature", p: 2, q: 2, o: "Secret" }, view);
  assert.equal(hidden.name, "Face-down card");
  assert.equal(hidden.type, "Creature");
  assert.equal(hidden.stats, "2/2");
  assert.equal(hidden.knownName, undefined);
  assert.equal(hidden.oracle, "");
  const seen = relatedCardDetails({ cid: "oracle", id: "A1", n: "Private identity", fd: 1, t: "Creature" }, view);
  assert.equal(seen.knownName, "Private identity");
  assert.equal(seen.oracle, "Printed Oracle text");
  assert.equal(seen.type, "Creature");
});

test("@T09 fits the largest choice cards that show every option before falling back to continuous scroll", () => {
  const capacity = (size: number) => Math.floor(545 / (size * 63 / 88 + 17)) * Math.floor(440 / (size + 32));
  const height = choiceArtworkHeight(16, 540, 435, 5, 5);
  assert.ok(capacity(height) >= 16);
  assert.ok(capacity(height + 1) < 16);
  assert.equal(choiceArtworkHeight(300, 540, 435, 5, 5), compactChoiceCardHeight);
  assert.ok(choiceArtworkHeight(2, 540, 435, 5, 5) > height);
});

test("@T30 respects the visible active face and distinguishes copied text from the printed face", () => {
  const printing = { o: "Whole printing", faces: [{ o: "Front rule" }, { o: "Back rule", o_full: "Complete back rule" }] };
  const copied = { id: "copy", cid: "oracle", n: "Copied creature", face: 1, o: "Copied rules text" };
  const view = { definitions: { oracle: printing } };
  assert.equal(visibleCardRules(copied, printing).printed, "Complete back rule");
  assert.equal(visibleCardRules(copied, printing).oracle, "Copied rules text");
  assert.equal(relatedCardDetails(copied, view).oracle, "Copied rules text");
  assert.equal(visibleCardRules(copied, printing, 0).oracle, "Front rule");
  assert.equal(visibleCardRules({ ...copied, o: "Back rule" }, printing).oracle, "Complete back rule");
  assert.equal(visibleCardRules({ ...copied, n: "?", fd: 1 }, printing).printed, "");
  assert.equal(visibleCardRules({ ...copied, fd: 1, o: "" }, printing).oracle, "This card is face down.");
});


function confirmedMotion(id: number, options: { step?: number; code?: string; turn?: number; source?: string; target?: string; version?: number } = {}): Record<string, JsonValue> {
  const step = options.step ?? 1;
  return { id, c: options.code ?? "combat.damage", pub: true, motion: {
    v: options.version ?? 1, kind: "hits", turn: options.turn ?? 5, step, firstStrike: step === 1,
    hits: [{ source: { kind: "card", ref: options.source ?? "A17" },
      recipient: options.target ? { kind: "card", ref: options.target } : { kind: "seat", ref: "B" }, amount: 3 }],
  } };
}

test("Meridian cues use committed damage steps even if the viewport is already in the second main phase", () => {
  const state = { turn: { seq: 5, phase: "postcombat_main" }, players: {
    A: { bf: [{ id: "A17", n: "Attacker" }] }, B: { bf: [] },
  } };
  const entities = combatCueEntities({ state });
  const events = [confirmedMotion(7, { code: "combat.attack" }), confirmedMotion(8), confirmedMotion(9, { step: 2 })];
  const landed = planCombatCues(6, { state, events }, entities);
  assert.deepEqual(landed.cues.map(cue => [cue.key, cue.step, cue.firstStrike]), [["8/0", 1, true], ["9/0", 2, false]]);
  assert.deepEqual(landed.cues[1].source, { kind: "card", ref: "A17" });
  assert.deepEqual(landed.cues[1].recipient, { kind: "seat", ref: "B" });
  assert.deepEqual(planCombatCues(landed.seen, { state, events }, entities).cues, []);
  assert.deepEqual(planCombatCues(undefined, { state, events }, entities).cues, []);
  assert.deepEqual(planCombatCues(6, { state, events, fullSnapshot: true }, entities).cues, []);
});

test("Meridian rejects hidden recipients, malformed and noncombat cues and events from earlier turns", () => {
  const state = { turn: { seq: 5, phase: "combat" }, players: {
    A: { bf: [{ id: "A17", n: "?" }] }, B: { bf: [{ id: "B21", n: "?", fd: 1 }] },
  } };
  const entities = combatCueEntities({ state });
  const events = [confirmedMotion(8, { target: "B21" }), confirmedMotion(9, { code: "effect.damage" }),
    confirmedMotion(10, { turn: 4 }), confirmedMotion(11, { version: 2 }), confirmedMotion(12, { source: "a<private" }), confirmedMotion(13)];
  const result = planCombatCues(7, { state, events }, entities);
  assert.deepEqual(result.cues.map(cue => cue.key), ["13/0"]);
  assert.equal(result.cues[0].source, undefined);
  assert.equal(result.cues[0].amount, 3);
  assert.equal(result.seen, 13);
});


test("three-dimensional contact has a windup, exact contact and an immediate visual recovery", () => {
  const from = [12, 4, 20] as const;
  const to = [-25, 23, 110] as const;
  assert.deepEqual(sampleContactPose(from, to, 70, 0).point, [...from]);
  const windup = sampleContactPose(from, to, 70, windupLength);
  assert.ok(windup.point[1] > from[1]);
  assert.ok(windup.point[2] < from[2]);
  assert.equal(contactRecoil(contactArrival - 1), 0);
  assert.deepEqual(sampleContactPose(from, to, 70, contactArrival).point, [...to]);
  assert.equal(contactRecoil(contactArrival + contactPress), 1);
  assert.ok(sampleContactPose(from, to, 70, contactArrival + 32).compression < 1);
  const settled = sampleContactPose(from, to, 70, contactLength);
  assert.deepEqual(settled.point.map(value => Math.round(value)), [...from]);
  assert.equal(settled.opacity, 0);
  assert.equal(contactRecoil(contactLength), 0);
});


test("a rotated card touches the face with its printed top edge throughout compression",()=>{
  const from=[0,4,0] as const;
  for(const tapped of [true,false])for(const dx of [-188,0,190])for(const dz of [-81,133]){
    const target=[dx,33,dz] as const;
    for(const age of [contactArrival,contactArrival+contactPress]){
      const {point,yaw,compression}=strikeTransform(from,target,70,104,tapped,age);
      const angle=yaw+(tapped?Math.PI/2:0);
      const half=52*compression;
      assert.ok(Math.abs(point[0]-Math.sin(angle)*half-target[0])<.00001);
      assert.equal(point[1],target[1]);
      assert.ok(Math.abs(point[2]-Math.cos(angle)*half-target[2])<.00001);
    }
  }
});
test("a six-attacker burst accelerates with no more than three overlapping flights",()=>{
  const plan=Array.from({length:6},(_,i)=>strikeTiming(i,6));
  const end=plan.map(({speed,stagger})=>stagger+contactLength/speed);
  for(let i=3;i<6;i++)assert.ok(plan[i].stagger>=end[i-3]);
  assert.ok(end[5]<1450);
  assert.equal(strikeTiming(0,1).speed,1);
});

test("combat contact meets the near edge of the live defender, including when its card is sideways", () => {
  const from = [100, 5, 200] as const;
  const defender = [0, 6, 0] as const;
  assert.deepEqual(cardContactEdge(from, defender, 30, 45), [22.5, 6, 45]);
  assert.deepEqual(cardContactEdge(from, defender, 45, 30), [15, 6, 30]);
});


test("an Out marker follows the authorized seat and an animation needs a new public elimination", () => {
  const view = (revision: number, players: JsonValue, eliminated: string | undefined, principal = "pilot:A",
    fullSnapshot = false, timeline = "normal"): BoardMotion => ({
    scope: principal + timeline, view: { principal, timeline, state: { game: { id: "same" }, players },
      viewHash: String(revision), viewRevision: revision, packetNumber: revision,
      fullSnapshot, events: eliminated ? [{ id: revision, c: "player.eliminated", pub: true, a: eliminated }] : [],
      decision: null, definitions: {} },
  });
  const live = view(10, { A: { in: 1, name: "Player A" }, B: { in: 1, life: 0 } }, undefined, "pilot:A", true);
  const gone = view(11, { A: { in: 1 }, B: { in: 0 } }, "B");
  assert.deepEqual(outSeats(live.view), []);
  assert.deepEqual(outSeats(gone.view), [{ id: "B", name: "Seat B" }]);
  assert.deepEqual([...acceptedSeatDepartures(live, gone)], ["B"]);
  assert.deepEqual([...acceptedSeatDepartures(gone, gone)], []);
  assert.deepEqual([...acceptedSeatDepartures(live, { ...gone, view: { ...gone.view, fullSnapshot: true } })], []);
  const watched = view(1, { A: { in: 0, name: "Player A" }, B: { in: 1 } }, "A", "spectator", true);
  watched.view.events[0].id = 11;
  assert.deepEqual([...acceptedSeatDepartures(live, watched)], ["A"]);
  const rewind = view(2, { A: { in: 1 }, B: { in: 1 } }, undefined, "pilot:A", true, "restored");
  assert.deepEqual([...acceptedSeatDepartures(watched, rewind)], []);
  assert.deepEqual(outSeats(rewind.view), []);
});

test("@T15 public moves preserve 36 confirmed faces beyond the 24-row live tail", () => {
  const source = {v:1, kind:"spell", label:"Valley Shatter"};
  const spell = {id:"S7", n:source.label, kind:"spell", ctl:"A", cid:"spell-id"};
  const cards = Array.from({length:36}, (_,i)=>({id:"B"+i, n:"Boulder "+i, cid:"print-"+i}));
  const moves = cards.map(c=>({ref:c.id, seat:"B", to:"gy"}));
  const batch = {id:38, c:"effect.permanent.destroy_set", pub:true, a:"A", source, departure_cues:{v:1, cards:moves}};
  const end = {id:39, c:"stack.resolve", a:"A", pub:true, source, motion:{v:1, kind:"stack", ref:"S7",
    arrival:{ref:"A01",seat:"A",zone:"gy"}}};
  const events:ProjectedView["events"] = [...cards.slice(-22).map((card,j)=>({
    id:16+j, pub:true, c:"permanent.destroyed", cards:[card], source,
    motion:{kind:"depart",v:1,to:"gy",seat:"B",ref:card.id},
  })),batch,end];
  const frame = (rev:number, players:JsonValue, stack:JsonValue[], rows:ProjectedView["events"]):BoardMotion => ({
    scope:"match",view:{principal:"spectator",timeline:"live",state:{players,stack},
      viewHash:String(rev),viewRevision:rev,packetNumber:rev,events:rows,decision:null,definitions:{}},
  });
  const players = {A:{gy:[{id:"A01",cid:spell.cid,n:spell.n}]},B:{bf:[],gy:cards}};
  const before=frame(7,{A:{gy:[]},B:{bf:cards}},[spell],[]);
  const current=frame(8,players,[],events);
  const batched = frame(11,players,[],events);
  const linked = {...batched,view:{...batched.view,baseViewHash:before.view.viewHash}};
  assert.equal(resolutionPlan(before,linked)[0].total,36);
  assert.equal(departureNotice(planOutcomeCues(before,linked)),"36 permanents destroyed.");
  assert.deepEqual(resolutionPlan(before,batched),[]);
  assert.deepEqual(planOutcomeCues(before,batched),[]);
  const [act]=resolutionPlan(before,current,new Set(cards.map(c=>c.id)));
  assert.equal(act.family,"sweep");
  assert.equal(act.total,36);
  assert.equal(act.targets.length,36);
  assert.equal(resolutionPlan(before,current)[0].targets.length,24);
  const [page]=resolutionPlan(before,current,new Set(["B34","B35"]));
  assert.equal(page.total,36);
  assert.deepEqual(page.targets.map(t=>t.ref),["B34","B35"]);
  assert.equal(departureNotice(planOutcomeCues(before,current)),"36 permanents destroyed.");
  const feed=projectedActivityEvents(current.view);
  const compact=impactRows(feed,events,players);
  assert.equal(compact.length,1);
  assert.equal(compact[0].move?.moved.length,36);
  assert.deepEqual(compact[0].move?.bySeat,[["B",36]]);
  assert.equal(impactRows(feed,events).length,24);
  assert.deepEqual(resolutionPlan(before,{...current,scope:"reconnected"}),[]);
  assert.deepEqual(departureSet({...batch,pub:false},players),[]);
  assert.deepEqual(departureSet({...batch,departure_cues:{v:1,cards:[moves[0],moves[0]]}},players),[]);
  assert.deepEqual(departureSet(batch,{...players,B:{gy:cards.slice(1)}}),[]);
  assert.deepEqual(departureSet(batch,{...players,B:{gy:[{...cards[0],fd:1},...cards.slice(1)]}}),[]);
  assert.deepEqual(departureSet(batch,{...players,B:{gy:cards,bf:[cards[0]]}}),[]);
});

test("@T15 duplicate counter entries collapse only with a linked public placement", () => {
  const rows = [{id:1, c:"counter.add", pub:true}, {id:2, c:"replacement.apply", pub:true,counter_event:1}];
  const feed = rows.map(e => ({id:e.id, code:e.c, actor:null, summary:"Counter", importance:1}));
  assert.equal(impactRows(feed,rows).length,1);
  assert.equal(impactRows(feed,[rows[0],{...rows[1],counter_event:0}]).length,2);
  assert.equal(impactRows(feed,[{...rows[0],pub:false},rows[1]]).length,2);
  assert.equal(impactRows(feed.slice(1),rows).length,1);
});

test("@T15 an exile receipt preserves a survivor and unrelated token creation", () => {
  const a={id:"A01",n:"Visitor",cid:"1"},b={id:"A02",n:"Summoner",cid:"2"};
  const survivor = {id:"A03",n:"Unmoved",cid:"3"};
  const members=[a,b].map(card=>({ref:card.id,seat:"A",to:"ex"}));
  const batch={id:4,c:"effect.public_zone_move_set",a:"A",pub:true,departure_cues:{v:1,cards:members}};
  const players={A:{ex:[a,b],bf:[survivor]}};
  const frame=(seq:number,seats:JsonValue,events:ProjectedView["events"]):BoardMotion=>({scope:"same",view:{
    principal:"pilot:A",timeline:"live",viewHash:String(seq),viewRevision:seq,packetNumber:seq,
    state:{players:seats,stack:[]},decision:null,events,definitions:{},
  }});
  const now=frame(2,players,[batch,{id:5,c:"token.create",a:"A",pub:true,s:"Created one token."}]);
  const before=frame(1,{A:{bf:[a,b,survivor]}},[]);
  assert.equal(departureNotice(planOutcomeCues(before,now)),"2 permanents exiled.");
  const [act]=resolutionPlan(before,now);
  assert.equal(act.family,"banish");
  assert.equal(act.sourceRef,"");
  assert.deepEqual(act.targets.map(row=>row.ref),[a.id,b.id]);
  const feed=impactRows(projectedActivityEvents(now.view),now.view.events,players);
  assert.equal(feed.length,2);
  assert.equal(feed[0].move?.destination,"ex");
  assert.equal(feed[1].code,"token.create");
  assert.deepEqual(departureSet({...batch,c:"zone.move"},players),[]);
  assert.deepEqual(departureSet({...batch,departure_cues:{v:1,cards:[{...members[0],to:"gy"}]}},players),[]);
});

test("@T34 an attributed mass hit uses only the confirmed public cards, including a survivor", () => {
  const source = { v: 1, kind: "spell", label: "Test spell" };
  const spell = { id: "S7", kind: "spell", ctl: "A", n: source.label, cid: "sample" };
  const victims = [{ id: "B1", n: "Test one" }, { id: "B2", n: "Test two" }];
  const survivor = { id: "C1", n: "Test three", q: 3 };
  const hits = [...victims, survivor].map(card => ({ amount: 2, recipient: { kind: "card", ref: card.id } }));
  const events: ProjectedView["events"] = [
    { id: 31, c: "effect.damage.fixed_set", a: "A", pub: true, source, motion: { v: 1, kind: "effect_damage", hits } },
    { id: 32, c: "stack.resolve", a: "A", pub: true, source, motion: { v: 1, kind: "stack", ref: spell.id,
      arrival: { seat: "A", zone: "gy", ref: "A3" } } },
    ...victims.map((card, index) => ({ id: 33 + index, c: "permanent.destroyed", pub: true,
      cards: [card], motion: { v: 1, kind: "depart", to: "gy", seat: "B", ref: card.id } })),
    { id: 35, c: "state.creatures_died", pub: true, cards: victims },
  ];
  const frame = (rev: number, players: JsonValue, stack: JsonValue, rows: ProjectedView["events"]): BoardMotion => ({
    scope: "same", view: { principal: "pilot:A", timeline: "current", state: { players, stack },
      viewHash: String(rev), viewRevision: rev, packetNumber: rev, events: rows, decision: null, definitions: {} },
  });
  const a = { A: { gy: [] }, B: { bf: victims }, C: { bf: [survivor] } };
  const b = { A: { gy: [{ id: "A3", n: spell.n, cid: spell.cid }] }, B: { gy: victims }, C: { bf: [{...survivor,dmg:2}] } };
  const before = frame(1, a, [spell], []), after = frame(2, b, [], events);
  const [wipe] = resolutionPlan(before,after);
  assert.equal(wipe.family,"blast");
  assert.equal(wipe.total,3);
  assert.deepEqual(wipe.targets.map(row => [row.ref,row.effect,row.amount,row.to?.zone]),
    [["B1","destroy",2,"gy"],["B2","destroy",2,"gy"],["C1","damage",2,undefined]]);
  assert.equal(styleFor(wipe.family, {}), "flame");
  assert.equal(styleFor(wipe.family, readEffects({damage:"ice"})), "ice");
  assert.equal(styleFor(wipe.family, readEffects({damage:"unexpected"})), "flame");
  const feed=projectedActivityEvents(after.view);
  const compact=impactRows(feed,events);
  assert.equal(compact.length,1);
  assert.equal(compact[0].impact?.affected,3);
  assert.equal(compact[0].impact?.destroyed.length,2);
  assert.equal(impactRows(feed,[]).length,5);
  assert.equal(impactRows(feed.filter(row=>row.id!==32),events).length,4);
  assert.equal(impactRows(feed.map(row=>({...row,private:true})),events).length,5);
  assert.deepEqual(resolutionPlan(before,{...after,scope:"other"}),[]);
  assert.deepEqual(resolutionPlan(before,{...after,view:{...after.view,fullSnapshot:true}}),[]);
  assert.deepEqual(resolutionPlan(before,frame(3,b,[],events)),[]);
  assert.deepEqual(resolutionPlan(before,frame(2,b,[],events.map(e=>({...e,pub:false})))),[]);
  const obscured = frame(2,{...b,B:{gy:[{...victims[0],n:"?",fd:1}]}},[],events);
  assert.deepEqual(resolutionPlan(before,obscured)[0].targets.map(t=>t.ref), ["C1"]);
  const uncredited=frame(2,b,[],events.map(row=>({...row,source:null})));
  assert.equal(resolutionPlan(before,uncredited)[0].targets.length,0);
  const ambiguous = frame(1,a,[spell,{...spell,id:"S8"}],[]);
  assert.equal(resolutionPlan(ambiguous,after)[0].targets.length,0);
  const noSpell = frame(2,{...b,A:{gy:[]}},[],events);
  assert.ok(resolutionPlan(before,noSpell).every(cue=>!cue.source));
});

test("Grenzo animates a public bottom move once and follows only a confirmed return", () => {
  const frame = (revision: number, A: JsonValue, events: ProjectedView["events"] = []): BoardMotion => ({
    scope: "same", view: { principal: "pilot:B", timeline: "current", state: { players: { A } }, viewHash: String(revision),
      viewRevision: revision, packetNumber: revision, events, decision: null, definitions: {} },
  });
  const old = frame(1, {lib_n: 50, bf: [], gy: []});
  const card = {id:"A26", n:"Ravenous Chupacabra"};
  const move = {id:1, pub:true, c:"zone.move", s:"A26 Ravenous Chupacabra: library → graveyard."};
  const rise = {id:2, pub:true, c:"zone.move", s:"A26 Ravenous Chupacabra: graveyard → battlefield."};
  const resolve = {id:3, pub:true, c:"stack.resolve", a:"A", s:"Resolved S23 Grenzo, Dungeon Warden — Put the bottom card of your library into your graveyard."};
  const now = frame(2, {lib_n:49, bf:[card], gy:[]}, [move, rise, resolve]);
  const cue = {kind:"bottom",seat:"A",ref:"A26"};
  assert.deepEqual(planOutcomeCues(old, now), [{...cue,destination:"bf"}]);
  assert.deepEqual(planOutcomeCues(old, frame(2, {lib_n:49, gy:[card]}, [move, resolve])), [{...cue,destination:"gy"}]);
  assert.deepEqual(planOutcomeCues(old, frame(2, {lib_n:49, gy:[{...card,fd:1}]}, [move, resolve])), []);
  assert.deepEqual(planOutcomeCues(old, frame(2, {lib_n:49, bf:[card]}, [move, resolve])), []);
  assert.deepEqual(planOutcomeCues(old, frame(2, {lib_n:49, bf:[card]}, [{...move,pub:false}, rise, resolve])), []);
  assert.deepEqual(planOutcomeCues(old, frame(3, {lib_n:49, bf:[card]}, [move, rise, resolve])), []);
});

test("outcomes separate net value changes, public movement, and confirmed destruction", () => {
  const frame = (rev: number, players: JsonValue, events: ProjectedView["events"] = []): BoardMotion => ({
    scope: "same", view: { principal: "pilot:A", timeline: "current", state: { players }, viewHash: String(rev),
      viewRevision: rev, packetNumber: rev, events, decision: null, definitions: {} },
  });
  const walker = { id: "walker", cid: "walker", ctr: { loyalty: 4 }, p: 2, q: 3 };
  const old = frame(10, { A: { life: 40, counters: { experience: 1 }, poison: 0, lib_n: 91,
    bf: [walker, { id: "relic" }, { id: "token" }, { id: "sacrifice" }, { id: "blink", ctr: { charge: 2 } }, { id: "hidden", fd: 1 }],
    cmd_dmg: [{ cid: "partner-1", amount: 2 }], gy: [] }, B: { life: 40 } });
  const departure = (id: number, c: string, ref: string, to?: string) => ({
    id, c, pub: true, motion: { v: 1, kind: "depart", ref, to, seat: "A" },
  });
  const current = frame(11, { A: { life: 35, poison: 2, counters: { experience: 3 }, lib_n: 89,
    bf: [{ ...walker, ctr: { loyalty: 2, "+1/+1": 1 }, p: 3, q: 4 }, { id: "blink" }],
    cmd_dmg: [{ cid: "partner-1", amount: 3 }, { cid: "partner-2", amount: 2 }],
    gy: [{ id: "sacrifice" }, { id: "mill1" }, { id: "mill2" }], ex: [{ id: "relic", fd: 1 }] },
    B: { life: 40 } }, [
    departure(1, "permanent.destroyed", "relic", "ex"),
    departure(2, "permanent.destroyed", "token"),
    departure(3, "zone.move", "sacrifice", "gy"),
    departure(4, "permanent.destroyed", "blink"),
    departure(5, "permanent.destroyed", "hidden"),
    { id: 6, c: "card.mill", pub: true, motion: { v: 1, kind: "mill", seat: "A", count: 2 } },
  ]);
  assert.deepEqual(planOutcomeCues(old, current), [
    { kind: "values", seat: "A", changes: [{ name: "life", delta: -5 }, { name: "poison", delta: 2 },
      { name: "experience", delta: 2 }] },
    { kind: "values", seat: "A", commander: "partner-1", changes: [{ name: "commander damage", delta: 1 }] },
    { kind: "values", seat: "A", commander: "partner-2", changes: [{ name: "commander damage", delta: 2 }] },
    { kind: "values", seat: "A", ref: "walker", changes: [{ name: "loyalty", delta: -2 },
      { name: "+1/+1", delta: 1 }, { name: "power", delta: 1 }, { name: "toughness", delta: 1 }] },
    { kind: "destroy", ref: "relic" },
    { kind: "destroy", ref: "token" },
    { kind: "leave", ref: "sacrifice", seat: "A", pile: "gy" },
    { kind: "mill", seat: "A" },
  ]);
  assert.deepEqual(planOutcomeCues(current, current), []);
  assert.deepEqual(planOutcomeCues(old, { ...current, view: { ...current.view, fullSnapshot: true } }), []);
});

test("public transfers match the exact two visible zones and reject ambiguous travel", () => {
  const frame = (rev: number, players: JsonValue, events: ProjectedView["events"] = []): BoardMotion => ({
    scope: "same", view: { principal: "pilot:A", timeline: "current", state: { players }, viewHash: String(rev),
      viewRevision: rev, packetNumber: rev, events, decision: null, definitions: {} },
  });
  const move = (id: number, ref: string, from: JsonValue, to: JsonValue, c = "zone.move") => ({
    id, c, a: "A", pub: true, motion: { v: 1, kind: "transfer", ref, from, to },
  });
  const exile = { seat: "A", zone: "ex" }, grave = { seat: "A", zone: "gy" };
  const command = { seat: "A", zone: "cmd" }, field = { seat: "B", zone: "bf" };
  const exact = { id: "exact", n: "Memnite" }, decoy = { ...exact, id: "decoy" };
  const chief = { id: "chief", n: "Commander" }, cover = { id: "cover", n: "?", fd: 1 };
  const previous = frame(10, { A: { gy: [exact, chief], ex: [cover] }, B: {} });
  const players = { A: { cmd: [chief] }, B: { bf: [exact, decoy, { ...cover, n: "Revealed", fd: 0 }] } };
  const admitted = [move(1, exact.id, grave, field), move(2, chief.id, grave, command, "state.commander_zone")];
  const ballista = { id: "A79", n: "Walking Ballista", cid: "4b515bb0" };
  const journal = { id: 44, c: "zone.move", pub: true, cards: [ballista] };
  for (const [source, destination] of [[grave, field], [exile, field], [grave, exile]] as const) {
    const start = frame(10, { A: { [source.zone]: [ballista] }, B: {} });
    const end = { [destination.seat]: { [destination.zone]: [ballista] } };
    assert.deepEqual(planOutcomeCues(start, frame(11, end, [journal])), [
      { kind: "transfer", ref: ballista.id, from: source, to: destination },
    ]);
    for (const invalid of [{ ...journal, pub: false }, { ...journal, motion: { v: 2 } },
      { ...journal, cards: [{ ...ballista, cid: "other" }] }, { ...journal, cards: [ballista, chief] }]) {
      assert.deepEqual(planOutcomeCues(start, frame(11, end, [invalid])), []);
    }
    assert.deepEqual(planOutcomeCues(start, frame(11, end, [journal, {...journal, id: 45}])), []);
    assert.deepEqual(planOutcomeCues(start, frame(11, { B: { bf: [{...ballista, fd: 1}] } }, [journal])), []);
  }
  const refused = [move(3, cover.id, exile, field), move(4, decoy.id, grave, field),
    move(5, chief.id, grave, { seat: "A", zone: "hand" }), move(6, "unknown", exile, grave)];
  const next = frame(11, players, [...admitted, ...refused.filter(row => row.motion.ref !== chief.id)]);
  assert.deepEqual(planOutcomeCues(previous, next), [
    { kind: "transfer", ref: "exact", from: grave, to: field },
    { kind: "transfer", ref: "chief", from: grave, to: command },
  ]);
  assert.deepEqual(planOutcomeCues(previous, frame(11, players, refused)), []);
  assert.deepEqual(planOutcomeCues(previous, frame(11, players, [admitted[0], { ...admitted[0], id: 20 }])), []);
  assert.deepEqual(planOutcomeCues(previous, { ...next, view: { ...next.view, fullSnapshot: true } }), []);
  assert.deepEqual(planOutcomeCues(previous, { ...next, scope: "new authority" }), []);
});

test("effect damage reconciles separately from net values and never plans a combat hit", () => {
  const frame = (rev: number, players: JsonValue, events: ProjectedView["events"] = []): BoardMotion => ({
    scope: "same", view: { principal: "pilot:A", timeline: "current", state: { players }, viewHash: String(rev),
      viewRevision: rev, packetNumber: rev, events, decision: null, definitions: {} },
  });
  const event = (id: number, kind: string, ref: string, amount: number, code = "effect.damage") => ({
    id, c: code, pub: true, motion: { v: 1, kind: "effect_damage", hits: [{ recipient: { kind, ref }, amount }] },
  });
  const walker = { id: "walker", cid: "walk", n: "Walker", ctr: { loyalty: 5 } };
  const players = { A: { life: 40, bf: [walker, { id: "hidden", n: "?", fd: 1 }] }, B: { life: 40 } };
  const before = frame(10, players);
  const after = frame(11, { ...players, A: { ...players.A, bf: [{ ...walker, ctr: { loyalty: 3 } }] } }, [
    event(1, "seat", "B", 3), event(1, "seat", "B", 3), event(2, "card", "walker", 2),
    event(3, "card", "hidden", 2), event(4, "seat", "B", 5, "effect.damage.prevented"),
    event(5, "seat", "B", 4, "combat.damage"),
  ]);
  assert.deepEqual(planOutcomeCues(before, after), [
    { kind: "values", seat: "B", changes: [], damage: 3 },
    { kind: "values", seat: "A", ref: "walker", changes: [{ name: "loyalty", delta: -2 }], damage: 2 },
  ]);
  assert.deepEqual(planCombatCues(0, after.view, new Set(["seat:B", "card:walker"])).cues, []);
  assert.deepEqual(planOutcomeCues(after, after), []);
  assert.deepEqual(planOutcomeCues(before, { ...after, view: { ...after.view, fullSnapshot: true } }), []);
});

test("zone motion matches authorized draw receipts, physical land origins and actual counts", () => {
  const frame = (rev: number, players: JsonValue, events: ProjectedView["events"] = []): BoardMotion => ({
    scope: "same", view: { principal: "pilot:A", timeline: "current", state: { players }, viewHash: String(rev),
      viewRevision: rev, packetNumber: rev, events, decision: null, definitions: {} },
  });
  const draw = (id: number, seat: string, ref: string) => ({
    id, a: seat, c: "card.draw", pub: true, motion: { v: 1, kind: "draw", count: 1, ref },
  });
  const open = frame(1, { A: { hand_n: 1, lib_n: 91, hand: [{ id: "old" }], ex: [{ id: "exile" }] },
    B: { hand_n: 3, lib_n: 90 } });
  const afterDraw = frame(2, { A: { hand_n: 3, lib_n: 89, hand: [{ id: "old" }, { id: "first" }, { id: "next" }],
    ex: [{ id: "exile" }] }, B: { hand_n: 4, lib_n: 89 } },
    [draw(1, "A", "first"), draw(2, "A", "next"), draw(3, "B", "leaked")]);
  assert.deepEqual(planZoneCues(open, afterDraw, "A"), [
    { kind: "draw", seat: "A", count: 2, refs: ["first", "next"] },
    { kind: "draw", seat: "B", count: 1, refs: [] },
  ]);
  const mixed = frame(2, { A: { hand_n: 1, lib_n: 90, hand: [{ id: "different" }] } }, [draw(1, "A", "different")]);
  assert.deepEqual(planZoneCues(open, mixed, "A"), []);
  const wrongRef = frame(2, { A: { hand_n: 2, lib_n: 90, hand: [{ id: "old" }, { id: "actual" }] } }, [draw(1, "A", "different")]);
  assert.deepEqual(planZoneCues(open, wrongRef, "A"), [{ kind: "draw", seat: "A", count: 1, refs: [] }]);
  const landEvent = { id: 4, a: "A", c: "land.play", pub: true, motion: { v: 1, kind: "land", ref: "exile" } };
  const landed = frame(3, { A: { hand_n: 3, lib_n: 89, hand: [{ id: "old" }, { id: "first" }, { id: "next" }],
    bf: [{ id: "exile", tap: 1 }] } }, [landEvent]);
  assert.deepEqual(planZoneCues(afterDraw, landed, "A"), [{ kind: "land", seat: "A", ref: "exile", origin: "ex" }]);
  const privateZone = frame(2, { A: { hand_n: 3, bf: [] } }, []);
  assert.deepEqual(planZoneCues(privateZone, landed, "B"),
    [{ kind: "land", seat: "A", ref: "exile", origin: "arrival" }]);
  const concealed = frame(3, { A: { bf: [{ id:"exile", fd:1, n:"?" }] } }, [landEvent]);
  assert.deepEqual(planZoneCues(privateZone, concealed, "B"), []);
  assert.deepEqual(planZoneCues(afterDraw, { ...landed, view: { ...landed.view, events: [{ ...landEvent, c: "mana.ability" }] } }, "A"), []);
  assert.deepEqual(planZoneCues(afterDraw, { ...landed, view: { ...landed.view, events: [landEvent, { ...landEvent, id: 5 }] } }, "A"), []);
  assert.deepEqual(planZoneCues(afterDraw, { ...landed, view: { ...landed.view, fullSnapshot: true } }, "A"), []);
});

test("permanent arrivals keep the four beats and coalesce real token counts", () => {
  assert.deepEqual([0, 90, 180, 420].map(age => {
    const pose = sampleArrivalPose(age);
    return [pose.lift, pose.reveal, pose.glow];
  }), [[.12, .17, 0], [0, .17, 1], [0, 1, 1], [0, 1, 0]]);
  assert.ok(sampleArrivalPose(180).arc > sampleArrivalPose(90).arc);
  const frame = (rev: number, cards: JsonValue, events: ProjectedView["events"] = []): BoardMotion => ({
    scope: "same", view: { principal: "pilot:A", timeline: "current", state: { players: { A: { bf: cards } } },
      viewHash: String(rev), viewRevision: rev, packetNumber: rev, events, decision: null, definitions: {} },
  });
  const tokens = Array.from({ length: 36 }, (_, index) => ({ id: "T" + index, n: "Token", tok: 1 }));
  const relic = { id: "A21", n: "Arrival", t: "Artifact" };
  const more = { id: "A22", n: "Another arrival", t: "Artifact" };
  const stale = { id: "A23", n: "Phased", t: "Artifact" };
  const masked = { id: "A24", n: "?", fd: 1 };
  const before = frame(5, [{ ...stale, phased_out: 1 }, masked]);
  const events = [
    { id: 4, c: "token.create", pub: true, entry_cues: { v: 1, cards: tokens.map(card => ({ ref: card.id, seat: "A" })) } },
    { id: 5, c: "stack.resolve", pub: true, motion: { v: 1, kind: "stack", ref: "S4", arrival: { ref: relic.id, seat: "A", zone: "bf" } },
      entry_cues: { v: 1, cards: [relic, more, stale, masked].map(card => ({ ref: card.id, seat: "A" })) } },
  ];
  const after = frame(6, [...tokens, relic, more, stale, { ...masked, n: "Revealed", fd: 0 }], events);
  const seat: SceneSeat = {
    id: "A", life: 40, hand: 7, name: "Seat A", accent: "#8ea", zones: { ex: { count: 0 }, cmd: { count: 0 },
      lib: { count: 90 }, gy: { count: 0 } },
    lanes: { creatures: tokens.map(card => ({ ...card, name: card.n, stackKey: "tokens" })),
      support: [relic, more, stale].map(card => ({ ...card, name: card.n })), lands: [], planeswalkers: [] },
  };
  const layout = layoutBoard(laptop, [seat], "A", {});
  assert.deepEqual(planPermanentArrivals(before, after, layout).map(({ count, delay, ref }) => [count, delay, ref]),
    [[36, 0, "T0"], [1, 504, relic.id], [1, 0, more.id]]);
  assert.deepEqual(planPermanentArrivals(after, after, layout), []);
  assert.deepEqual(planPermanentArrivals(before, { ...after, view: { ...after.view, viewRevision: 7 } }, layout), []);
  assert.deepEqual(planPermanentArrivals(before, { ...after, view: { ...after.view, fullSnapshot: true } }, layout), []);
  assert.deepEqual(planPermanentArrivals(before, { ...after, scope: "restored" }, layout), []);
});

test("fast public permanent resolution gets a single physical landing even if there was no stack frame", () => {
  const body = { id: "A08", cid: "00000081", n: "Carrion Feeder", t: "Creature", m: "{B}" };
  const event = { id: 92, c: "stack.resolve", a: "A", pub: true, motion: { v: 1, kind: "stack", ref: "S2" },
    entry_cues: { v: 1, cards: [{ ref: body.id, seat: "A" }] } };
  const frame = (n: number, moving: boolean, principal = "pilot:A"): BoardMotion => ({
    scope: "game", view: { principal, timeline: "1", viewRevision: n, packetNumber: n, decision: null,
      viewHash: String(n), definitions: {}, state: { stack: [], players: { A: {
        bf: moving ? [body] : [], hand: moving || principal !== "pilot:A" ? [] : [body] } } },
      events: moving ? [{ id: 91, c: "stack.cast", a: "A", pub: true }, event] : [] },
  });
  const before = frame(6, false), after = frame(7, true);
  assert.deepEqual(planStackCues(before, after), []);
  assert.deepEqual(directPermanentDrops(before, after), [
    { ref: body.id, stack: "S2", seat: "A", card: body, fromHand: true },
  ]);
  assert.equal(directPermanentDrops(frame(6, false, "spectator"), frame(7, true, "spectator"))[0].fromHand, false);
  assert.deepEqual(directPermanentDrops(before, { ...after, view: { ...after.view, fullSnapshot: true } }), []);
  assert.deepEqual(directPermanentDrops(frame(6, true), after), []);
  for (const change of [{ pub: false }, { c: "stack.counter" }, { motion: {} },
    { entry_cues: { v: 1, cards: [{ ref: body.id, seat: "D" }] } }]) {
    assert.deepEqual(directPermanentDrops(before, { ...after, view: { ...after.view, events: [{ ...event, ...change }] } }), []);
  }
  assert.deepEqual(directPermanentDrops({ ...before, view: { ...before.view, state: {
    ...before.view.state, stack: [{ id: "S2", ctl: "A" }] } } }, after), []);
});

test("stack arrivals use the exact committed destination and distinguish illegal targets", () => {
  const frame = (rev: number, stack: JsonValue, players: JsonValue, events: ProjectedView["events"] = []): BoardMotion => ({
    scope: "same", view: { principal: "pilot:A", timeline: "current", state: { stack, players }, viewHash: String(rev),
      viewRevision: rev, packetNumber: rev, events, decision: null, definitions: {} },
  });
  const spell = (id: string) => ({ id, n: "Same print", kind: "spell", ctl: "A" });
  const card = (id: string) => ({ id, n: "Same print" });
  const settle = (id: number, ref: string, c: string, arrival: JsonValue, didNotResolve = false) => ({
    id, c, pub: true, motion: { v: 1, kind: "stack", ref, arrival, did_not_resolve: didNotResolve },
  });
  const before = frame(10, [spell("S1"), spell("S2"), spell("S3"), spell("S4"),
    { ...spell("S5"), kind: "spell_copy" }, { ...spell("S6"), n: "?", fd: 1 }], { A: { gy: [card("already-there")] } });
  const after = frame(11, [], { A: { bf: [card("A15")], gy: [card("A16"), card("already-there")],
    ex: [{ ...card("A17"), fd: 1 }, card("A18"), card("A19")] } }, [
    settle(1, "S1", "stack.resolve", { ref: "A15", seat: "A", zone: "bf" }),
    settle(2, "S2", "stack.counter", { ref: "A16", seat: "A", zone: "gy" }, true),
    settle(3, "S3", "stack.counter", { ref: "already-there", seat: "A", zone: "gy" }),
    settle(4, "S4", "stack.resolve", { ref: "A17", seat: "A", zone: "ex" }),
    settle(5, "S5", "stack.resolve", { ref: "A18", seat: "A", zone: "ex" }),
    settle(6, "S6", "stack.resolve", { ref: "A19", seat: "A", zone: "ex" }),
    settle(7, "S7", "stack.resolve", { ref: "A19", seat: "A", zone: "ex" }),
  ]);
  assert.deepEqual(planStackCues(before, after), [
    { ref: "S1", kind: "resolve", arrival: { ref: "A15", seat: "A", zone: "bf" } },
    { ref: "S2", kind: "did-not-resolve", arrival: { ref: "A16", seat: "A", zone: "gy" } },
    { ref: "S3", kind: "counter" },
    { ref: "S4", kind: "resolve" },
    { ref: "S5", kind: "resolve" },
  ]);
  assert.deepEqual(planStackCues(after, after), []);
  assert.deepEqual(planStackCues(before, { ...after, view: { ...after.view, fullSnapshot: true } }), []);
});

test("stack motion needs both an accepted public event and an exact entering or departing ref", () => {
  const row = (id: string, kind = "spell") => ({ id, kind, ctl: "A", n: "Same print" });
  const event = (id: number, c: string, ref: string, pub = true, a = "A") =>
    ({ id, c, a, pub, motion: { v: 1, kind: "stack", ref } });
  const frame = (rev: number, stack: JsonValue, events: ProjectedView["events"]): BoardMotion => ({
    scope: "same", view: { principal: "pilot:A", timeline: "current", state: { stack }, viewHash: String(rev),
      viewRevision: rev, packetNumber: rev, events, decision: null, definitions: {} },
  });
  const retained = event(8, "stack.cast", "S2");
  const before = frame(10, [row("S2"), row("S3"), row("S4"), { ...row("S5"), fd: 1 }], [retained]);
  const current = frame(11, [
    row("S4"), row("S6"), { ...row("S7", "triggered_ability"), trace: { source: { ref: "A11" } } },
    { ...row("S8"), ctl: "B" }, row("S9"), row("S10"), row("S11", "spell_copy"),
  ], [
    retained, event(9, "stack.resolve", "S2"), event(10, "stack.counter", "S3", true, "B"),
    event(11, "stack.retarget", "S4"), event(12, "stack.counter", "S5"), event(13, "stack.cast", "S6"),
    event(14, "stack.trigger", "S7"), event(15, "stack.cast", "S8"), event(16, "stack.cast", "S9", false),
    event(17, "stack.cast", "S12"), event(18, "stack.resolve", "S12"),
    event(19, "stack.copy", "S11"), event(20, "stack.cast", "S10"), event(21, "stack.cast", "S10"),
  ]);
  assert.deepEqual(planStackCues(before, current), [
    { ref: "S2", kind: "resolve" }, { ref: "S3", kind: "counter" },
    { ref: "S6", kind: "enter" }, { ref: "S7", kind: "enter", source: "A11" }, { ref: "S11", kind: "enter" },
  ]);
  assert.deepEqual(planStackCues(current, current), []);
  assert.deepEqual(planStackCues(before, { ...current, scope: "rewound" }), []);
  assert.deepEqual(planStackCues(before, { ...current, view: { ...current.view, fullSnapshot: true } }), []);
});

test("tap motion uses continuous battlefield incarnations and ignores replacement layouts", () => {
  const frame = (revision: number, players: JsonValue, fullSnapshot = false): BoardMotion => ({
    scope: "game:timeline:stream", view: {
      principal: "pilot:A", state: { players }, viewHash: String(revision), viewRevision: revision,
      packetNumber: revision, fullSnapshot, decision: null, definitions: {}, events: [],
    },
  });
  const previous = frame(13, { A: { in: 1, bf: [
    { id: "tap", cid: "one" }, { id: "untap", tap: 1 }, { id: "back", fd: 1 },
    { id: "flip", cid: "split", face: 0 }, { id: "clear", phased_out: 1 },
    { id: "old", cid: "clone" }, { id: "departed" },
  ] }, B: { in: 1, bf: [{ id: "take" }] } }, true);
  const next = frame(14, { A: { in: 1, bf: [
    { id: "tap", cid: "one", tap: 1 }, { id: "untap" }, { id: "back", fd: 1, tap: 1 },
    { id: "flip", cid: "split", face: 1, tap: 1 }, { id: "clear", tap: 1 },
    { id: "new", cid: "clone", tap: 1 }, { id: "take", tap: 1 },
  ] }, B: { in: 0, bf: [{ id: "take", tap: 1 }] } });
  assert.deepEqual([...changedBattlefieldTaps(previous, next)], [["tap", true], ["untap", false], ["back", true]]);
  assert.equal(changedBattlefieldTaps(next, next).size, 0);
  const batch = { ...next, view: { ...next.view, packetNumber: 16, viewRevision: 18, baseViewHash: previous.view.viewHash } };
  assert.deepEqual(changedBattlefieldTaps(previous, batch), changedBattlefieldTaps(previous, next));
  assert.equal(changedBattlefieldTaps(previous, { ...batch, view: { ...batch.view, baseViewHash: "other" } }).size, 0);
  assert.equal(changedBattlefieldTaps(previous, { ...batch, view: { ...batch.view, fullSnapshot: true } }).size, 0);
  const interrupted = { ...next, view: { ...next.view, events: [{
    id: 1, c: "zone.move", pub: true, motion: { v: 1, kind: "depart", ref: "tap" },
  }] } };
  assert.deepEqual([...changedBattlefieldTaps(previous, interrupted)], [["untap", false], ["back", true]]);
  assert.equal(changedBattlefieldTaps(previous, { ...next, scope: "reconnect" }).size, 0);
  assert.equal(changedBattlefieldTaps(previous, { ...next, view: { ...next.view, fullSnapshot: true } }).size, 0);
  assert.equal(changedBattlefieldTaps(previous, { ...next, view: { ...next.view, packetNumber: 15 } }).size, 0);
  assert.equal(changedBattlefieldTaps(previous, { ...next, view: { ...next.view, viewRevision: 15 } }).size, 0);
});

test("landing impulse grows with mana value but stays bounded and never amplifies a land", () => {
  const low=landingWeight(1,false),medium=landingWeight(4,false),high=landingWeight(11,false);
  assert.ok(landingWeight(0,true)<low && low<medium && medium<high);
  assert.equal(landingWeight(99999,false),high);
  assert.equal(landingWeight(11,true),landingWeight(0,true));
  assert.equal(landingWeight(Infinity,false),landingWeight(0,false));
  const view={definitions:{c1:{mv:4,m:"{3}{G}"}}} as unknown as BoardMotion["view"];
  assert.equal(landingFor(view,{cid:"c1"},false).value,4);
  assert.equal(landingFor(view,{cid:"c1",mv:5},false).value,5);
  assert.equal(landingFor(view,{cid:"c1"},true).value,0);
});

test("public copies leave from their suspended print and take only their own projected hits", () => {
  const row={id:"S1",n:"Lightning Bolt",cid:"4457ed35",ctl:"A",kind:"spell",targets:["D"]};
  const copy={...row,id:"S21",kind:"spell_copy",targets:["B"],trace:{copied:true,source:{ref:"S1"}}};
  const hit={id:108,c:"effect.damage",pub:true,a:"A",motion:{v:1,kind:"effect_damage",
    hits:[{recipient:{kind:"seat",ref:"B"},amount:3}]}};
  const ended={id:109,c:"stack.resolve",pub:true,a:"A",motion:{v:1,kind:"stack",ref:"S21",damage_events:[108]}};
  const frame=(n:number,stack:JsonValue[],events:BoardMotion["view"]["events"]):BoardMotion=>({
    scope:"pilot",view:{principal:"pilot:A",state:{players:{A:{life:40,in:1},B:{in:1,life:40}},stack},
      viewHash:String(n),packetNumber:n,viewRevision:n,decision:null,definitions:{},events}
  });
  const before=frame(5,[copy,row],[]);
  assert.equal(tableauSpells(before).length,2);
  const after=frame(6,[row],[hit,ended]);
  const [plan]=resolutionPlan(before,after);
  assert.equal(plan.copy,true);
  assert.equal(plan.sourceRef,"S21");
  assert.equal(plan.to,undefined);
  assert.equal(plan.targets[0].ref,"B");
  assert.equal(plan.targets[0].amount,3);
  for(const changed of [
      {...ended,motion:{...ended.motion,damage_events:[]}},
      {...ended,motion:{...ended.motion,damage_events:[107]}},
      {...ended,motion:{...ended.motion,damage_events:[108,108]}},
      {...ended,a:"C"}]){
    assert.ok(resolutionPlan(before,frame(6,[row],[hit,changed])).every(act=>!act.copy));
  }
  assert.equal(tableauSpells(frame(5,[{...copy,fd:1}],[])).length,0);
  assert.equal(tableauSpells(frame(5,[{...copy,trace:{}}],[])).length,0);
  assert.deepEqual(resolutionPlan(before,{...after,scope:"changed"}),[]);
  assert.deepEqual(resolutionPlan(before,{...after,view:{...after.view,fullSnapshot:true}}),[]);
});

test("a hand cast remains in the tableau until an exact public permanent arrival", () => {
  const card = { id: "A58", n: "Goblin Welder", cid: "9fc28e1f" };
  const spell = { ...card, id: "S1", kind: "spell", ctl: "A", trace: { origin: "hand" } };
  const frame = (revision: number, stack: JsonValue[], hand: JsonValue[] = [], bf: JsonValue[] = []): BoardMotion => ({
    scope: "current", view: { principal: "pilot:A", state: { players: { A: { hand, bf } }, stack },
      viewHash: String(revision), viewRevision: revision, packetNumber: revision, decision: null, definitions: {}, events: [] },
  });
  const before = frame(0, [], [card]);
  const held = frame(1, [spell]);
  const [shown] = tableauSpells(held);
  assert.equal(localCastOrigin(before, held, shown), "A58");
  assert.ok(continuesHandCast(shown, { ...shown, depth: 1 }));
  for (const other of [{ ...shown, ref: "S2" }, { ...shown, seat: "B" },
    { ...shown, card: { ...spell, face: 1 } }, { ...shown, card: { ...spell, trace: { origin: "ex" } } }]) {
    assert.equal(continuesHandCast(shown, other), false);
  }
  assert.equal(localCastOrigin(frame(0, [], [card, { ...card, id: "A51" }]), held, shown), undefined);
  assert.equal(localCastOrigin(before, { ...held, view: { ...held.view, principal: "spectator" } }, shown), undefined);
  for (let pass = 2; pass < 6; pass++) assert.deepEqual(tableauSpells(frame(pass, [spell])), [shown]);
  assert.deepEqual(tableauSpells(frame(6, [{ ...spell, fd: true }, { ...spell, kind: "activated_ability" },
    { ...spell, n: "?" }])), []);
  const arrival = { ref: card.id, zone: "bf" as const, seat: "A" };
  const accepted = { kind: "resolve" as const, ref: "S1", arrival };
  const after = frame(6, [], [], [card]);
  assert.deepEqual(spellLanding(shown, after, accepted), arrival);
  assert.equal(spellLanding(shown, after, { ...accepted, kind: "counter" }), undefined);
  assert.equal(spellLanding(shown, after, { ...accepted, ref: "S2" }), undefined);
  assert.equal(spellLanding(shown, after, { ...accepted, arrival: { ...arrival, zone: "gy" } }), undefined);
  for (const changes of [{ fd: 1 }, { n: "?" }, { cid: "other" }, { phased_out: true }, { face: 1 }]) {
    assert.equal(spellLanding(shown, frame(6, [], [], [{ ...card, ...changes }]), accepted), undefined);
  }
});

test("a resolved or countered print follows only its matching visible public destination", () => {
  const card = { id: "D56", cid: "4457ed35", n: "Lightning Bolt" };
  const source = { id: "S4", cid: card.cid, n: card.n, kind: "spell", ctl: "D" };
  const motion: BoardMotion = { scope: "match", view: {
    principal: "pilot:D", state: { stack: [source] }, viewRevision: 1, viewHash: "1",
    packetNumber: 1, decision: null, definitions: {}, events: [],
  } };
  const [held] = tableauSpells(motion);
  for (const zone of ["gy", "ex"] as const) {
    const arrival = { seat: "D", ref: card.id, zone };
    const next = (face: JsonValue) => ({ ...motion, view: { ...motion.view,
      state: { stack: [], players: { D: { [zone]: [face] } } }, viewRevision: 2, packetNumber: 2 } });
    for (const kind of ["resolve", "counter", "did-not-resolve"] as const) {
      const cue = { kind, ref: source.id, arrival };
      assert.deepEqual(spellPrintDestination(held, next(card), cue), arrival);
      assert.equal(spellLanding(held, next(card), cue), undefined);
      for (const diff of [{fd: true}, {phased_out: true}, {cid:"wrong"}, {id:"D57"}, {n:"?"}, {face:1}]) {
        assert.equal(spellPrintDestination(held, next({...card, ...diff}), cue), undefined);
      }
      assert.equal(spellPrintDestination(held, next(card), {...cue,ref:"S5"}), undefined);
    }
  }
});

test("the stack tableau prefers clear space and yields to a crowded battlefield", () => {
  for (const [w,h] of [[3840,2160], [1060,700], [390,740]]) {
    const early = tableauSpace(w,h,[],0);
    assert.ok(early);
    const later = tableauSpace(w,h,[early],1);
    assert.ok(later && (later.x + later.width < early.x || later.x > early.x + early.width
      || later.y + later.height < early.y || later.y > early.y + early.height));
    assert.equal(tableauSpace(w,h,[{x:0,y:0,width:w,height:h}],0), undefined);
  }
});

test("a joining print rotates in both directions without moving the other copies", () => {
  const upright = { left: 8, top: 160, width: 64, height: 90 } as DOMRect;
  const sideways = { left: 310, top: 186, width: 90, height: 64 } as DOMRect;
  const turn = flightFrames(upright, sideways, true, "turn");
  const reset = flightFrames(sideways, upright, false, "turn");
  assert.match(String(turn[0].transform), /rotateZ\(0deg\)/);
  assert.match(String(turn[1].transform), /rotateZ\(-45deg\)/);
  assert.match(String(reset[0].transform), /rotateZ\(-90deg\)/);
  assert.equal(turn.at(-1)?.transform, flightFrames(upright, sideways, true, "land").at(-1)?.transform);
  assert.equal(reset.at(-1)?.transform, flightFrames(sideways, upright, false, "resolve").at(-1)?.transform);
});

test("tap poses turn one quarter and reverse from the current visual pose", () => {
  const from = { x: 100, z: 48, yaw: 0 };
  const to = { x: 320, z: 52, yaw: Math.PI / 2 };
  assert.deepEqual(sampleTapPose(from, to, 0), from);
  const reversed = sampleTapPose(from, to, tapDuration / 2);
  assert.deepEqual(reversed, { x: 210, z: 50, yaw: Math.PI / 4 });
  assert.deepEqual(sampleTapPose(reversed, from, 0), reversed);
  assert.deepEqual(sampleTapPose(reversed, from, tapDuration), from);
  assert.deepEqual(sampleTapPose(from, to, tapDuration + 150), to);
});

test("seat motion follows an accepted turn, priority or emote and resets on reconnect", () => {
  const first: SeatAvatarVisit = { id: "A", active: true, priority: false, online: true, scope: "one",
    turn: 2, revision: 40, full: false, receivedAt: 1010 };
  assert.equal(planSeatAvatar(undefined, first, 1020).reset, true);
  assert.equal(planSeatAvatar(first, { ...first, turn: 2, revision: 41 }, 1020).nod, false);
  assert.equal(planSeatAvatar(first, { ...first, turn: 3, revision: 41 }, 1020).nod, true);
  assert.equal(planSeatAvatar(first, { ...first, turn: 3, revision: 41 }, 1600).nod, false);
  assert.equal(planSeatAvatar(first, { ...first, priority: true, revision: 41 }, 1020).glint, true);
  assert.equal(planSeatAvatar(first, { ...first, priority: true, revision: 41, full: true }, 1020).reset, true);
  assert.equal(planSeatAvatar(first, { ...first, scope: "rewound" }, 1020).reset, true);
  assert.equal(planSeatAvatar(first, { ...first, online: false }, 1020).reset, true);
  const emote = { id: "new-event", seat: "A" };
  const reacted = { ...first, emote };
  assert.equal(planSeatAvatar(first, reacted, 1020).emote, true);
  assert.equal(planSeatAvatar(reacted, reacted, 1030).emote, false);
  assert.equal(avatarCueProgress(0, undefined, 220), 0);
  assert.equal(avatarCueProgress(210, 100, 220), 1);
  assert.equal(avatarCueProgress(320, 100, 220), 0);
});

test("guided attention follows aligned words and waits at a real sentence boundary",()=>{
  const timing={duration:4,words:[{text:"Forest.",start:.2,end:1},
    {text:"Select",start:1.2,end:1.6},{text:"Llanowar",start:2,end:2.3},{text:"Elves.",start:2.4,end:3}]};
  const cues=[{word:"forest",selector:"land"},{word:"Llanowar Elves",selector:"creature"}];
  assert.equal(timedFocus(timing,1.87,cues),"land");
  assert.equal(timedFocus(timing,1.89,cues),"creature");
  assert.equal(timedFocus(undefined,1.89,cues),undefined);
  assert.equal(timedFocus(timing,Infinity,cues),undefined);
  assert.equal(nextPause(timing,.8),1);
  assert.equal(nextPause(timing,1.4),3);
});

test("Fiber frame time starts at zero, pauses without accumulating and resets on restart", t => {
  let now = 500;
  t.mock.method(performance, "now", () => now);
  const timer = new FiberTimer();
  now += 300;
  assert.equal(timer.getDelta(), 0);
  now += 125;
  assert.equal(timer.getDelta(), .125);
  now += 250;
  timer.stop();
  now += 5000;
  assert.equal(timer.getDelta(), 0);
  assert.equal(timer.getElapsedTime(), .375);
  timer.start();
  assert.equal(timer.elapsedTime, 0);
  now += 500;
  assert.equal(timer.getElapsedTime(), .5);
});

test("living scenery follows public resolutions, never a hidden, countered or replayed spell", () => {
  const frame=(rev:number, events:ProjectedView["events"]=[], bf:JsonValue[]=[]):BoardMotion=>({
    scope:"match",view:{principal:"pilot:A",timeline:"live",state:{players:{A:{bf}},turn:{active:"B",priority:"B"},stack:[]},
      viewHash:String(rev),viewRevision:rev,packetNumber:rev,events,decision:null,definitions:{}},
  });
  const before=frame(1);
  const wipe={pub:true,id:2,c:"stack.resolve",source:{kind:"spell",label:"Wrath of God"}};
  const burn={...wipe,source:{kind:"spell",label:"Blasphemous Act"}};
  assert.equal(resolvedScenery(before,frame(2,[wipe])),"wrath");
  assert.equal(resolvedScenery(before,frame(2,[burn])),"burn");
  for(const e of [{...burn,pub:false},{...burn,c:"stack.counter"},{...burn,c:"stack.cast"}]){
    assert.equal(resolvedScenery(before,frame(2,[e])),undefined);
  }
  assert.equal(resolvedScenery(before,frame(5,[burn])),undefined);
  assert.equal(resolvedScenery(frame(1,[burn]),frame(2,[burn])),undefined);
  const etb={pub:true,id:3,c:"stack.resolve",entry_cues:{v:1,cards:[{seat:"A",ref:"A7"}]}};
  const beast={id:"A7",t:"Creature — Beast"};
  assert.equal(resolvedScenery(before,frame(2,[etb],[beast])),"arrival");
  assert.equal(resolvedScenery(before,frame(2,[etb],[{...beast,fd:true}])),undefined);
  assert.equal(resolvedScenery(before,frame(2,[etb],[{...beast,t:"Land"}])),undefined);
  assert.equal(canVisit(before),true);
  for(const turn of [{active:"A",priority:"B"},{active:"B",priority:"A"}]){
    assert.equal(canVisit({...before,view:{...before.view,state:{turn}}}),false);
  }
});

test("Jade's river reserves the same gap for card meshes and picking in both camera modes",()=>{
  const seats:SceneSeat[]=["A","B","C","D"].map(id=>({
    id, name:id, life:40, hand:7, accent:"#939",
    zones:{cmd:{count:1},gy:{count:0},lib:{count:82},ex:{count:0}},
    lanes:{creatures:Array.from({length:6},(_,i)=>({id:id+i,name:"Bear"})), support:[],
      planeswalkers:[],lands:[{id:id+"L",name:"Forest"}]},
  }));
  for(const perspective of [true,false])for(const size of [{width:1300,height:805},{width:2640,height:1680}]) {
    const board=layoutBoard(size,seats,"A",{},perspective,size.width,0,0,undefined,true);
    const river=board.guides.find(g=>g.river);
    assert.ok(river?.river);
    for(const card of board.cards){
      assert.ok(card.y+card.height<=river.from.y-river.river/2 || card.y>=river.from.y+river.river/2,card.key);
    }
    assert.equal(layoutBoard(size,seats,"A",{},perspective).guides.some(g=>g.river),false);
  }
  const phone={width:390,height:844};
  assert.equal(layoutBoard(phone,seats,"A",{},true,390,0,0,undefined,true).guides.some(g=>g.river),false);
});

test("animated banks stay outside wells, empty slots and full permanent lanes",()=>{
  const seats:SceneSeat[]=["A","B","C","D"].map(id=>({
    id,name:id,life:40,hand:7,accent:"#939",
    zones:{cmd:{count:1},gy:{count:0},lib:{count:82},ex:{count:0}},
    lanes:{creatures:Array.from({length:14},(_,i)=>({id:id+i,name:"Bear"+i,tapped:i%2===1})),
      support:[{id:id+"S",name:"Artifact"}],planeswalkers:[],lands:[{id:id+"L",name:"Forest"}]},
  }));
  for(const perspective of [true,false])for(const river of [true,false]){
    for(const size of [{width:920,height:600},{width:1322,height:848},{width:2640,height:1680}]){
      const width=mapPlayWidth(size,false,true);
      const board=layoutBoard(size,seats,"A",{},perspective,width,0,0,undefined,river);
      const bank=livingPlacement(board,size,perspective);
      assert.ok(bank);
      for(const box of obstructions(board,size,perspective)){
        assert.ok(Math.abs(box.x+box.width/2-bank.x)>=box.width/2+51*bank.unit ||
          Math.abs(box.y+box.height/2-bank.y)>=box.height/2+bank.extent);
      }
      assert.equal(mapPlayWidth(size,false,false),size.width);
    }
  }
  assert.equal(mapPlayWidth({width:390,height:844},false,true),390);
});

test("bamboo rings only at a fresh strike, including the next cycle",()=>{
  for(const t of [2.42,8.42,14.42]){
    assert.ok(crossedBambooStop(t-.014,t+.015));
    assert.ok(!crossedBambooStop(t+.015,t+.045));
    assert.ok(!crossedBambooStop(t-1,t+.01));
  }
});
test("crossings stay level and meet both pitched banks",()=>{
  for(const yaw of [-.165,0])for(const f of [0,.2,.5,.8,1]){
    const [x,y,z]=bankPoint(1500,yaw,f,12);
    assert.ok(Math.abs(x*Math.cos(yaw)+z*Math.sin(yaw)+1500*(1-f))<1e-8);
    assert.equal(y,12);
    assert.ok(Math.abs(z*Math.cos(yaw)-x*Math.sin(yaw))<1e-8);
  }
});

test("paired side scenery reacts on both sides without taking clicks from the middle",()=>{
  const canvas={dataset:{livingBox:"[1225,400,43,230]",westBank:"[55,400,43,230]"}} as HTMLCanvasElement;
  assert.equal(sceneryAt(canvas,1225,400),"relic");
  assert.equal(sceneryAt(canvas,55,400),"relic");
  assert.equal(sceneryAt(canvas,640,400),undefined);
  assert.equal(sceneryAt(canvas,116,400),undefined);
});

test("environment accents are sparse and never catch up after suspension",()=>{
  for(const [impact,period] of [[14.96,48],[1.62,13.8],[2.6,17]]){
    let count=0;
    for(let i=0;i<period*30*3;i++)if(crossedStop(i/30,(i+1)/30,impact,period))count++;
    assert.equal(count,3);
    assert.equal(crossedStop(0,impact+.5,impact,period),false);
    assert.equal(crossedStop(period+impact,0,impact,period),false);
  }
});

test("each cart fills a three-pour crucible, with the belt still running on its return",()=>{
  for(const t of [0,48,96]){
    assert.equal(crucibleCharge(t),0);
    assert.equal(crucibleCharge(t+7.9),1);
    for(let i=0;i<3;i++){
      const pour=t+8+16*i;
      assert.equal(castingAge(pour),0);
      assert.ok(Math.abs(crucibleCharge(pour+2.5)-(2-i)/3)<1e-8);
    }
    assert.equal(crucibleCharge(t+47.99),0);
  }
});

test("hardware keeps 4K native and software preserves the scene pixel budget", () => {
  assert.equal(boardPixelRatio(3840, 2160, false), 1);
  assert.equal(boardPixelRatio(3840, 2160, true), .625);
  assert.equal(boardPixelRatio(1280, 720, false), 2);
  assert.equal(boardPixelRatio(1600, 900, false), Math.sqrt(4_000_000 / (1600 * 900)));
  assert.equal(boardPixelRatio(2000, 2000, false), 1);
  assert.equal(boardPixelRatio(1280, 720, true), Math.sqrt(640_000 / (1280 * 720)));
  assert.equal(boardPixelRatio(360, 560, true), 1.5);
});

test("pending Myriad copies share creature pages with permanents without becoming a stack", () => {
  const copies = Array.from({ length: 65 }, (_, index): SceneCard => ({
    id: "pending-attack-" + index, name: "Grizzly Bears", stats: "2/2",
    pendingAttack: { number: index + 1, active: index === 64, enabled: true },
  }));
  const seat = (id: string, creatures: SceneCard[]): SceneSeat => ({
    id, name: id, life: 40, hand: 7, accent: "#678",
    zones: { cmd: { count: 1 }, gy: { count: 0 }, lib: { count: 40 }, ex: { count: 0 } },
    lanes: { creatures, support: [], planeswalkers: [], lands: [] },
  });
  for (const original of [[], [{ id: "A92", name: "Grizzly Bears", tapped: true }]]) {
    const seats = [seat("A", [...original, ...copies]), seat("C", [])];
    const active = copies.at(-1)!.id;
    const aim: ChoiceNavigation = { combat: "attack", eligible: new Set([active, "C"]),
      selected: new Set(), focus: new Set([active, "C"]), payment: false };
    for (const perspective of [false, true]) {
      const pack = (choice: ChoiceNavigation) =>
        layoutPlayerBoard({ width: 390, height: 580 }, seats, "A", {}, perspective, 112, false, choice);
      const layout = pack(aim);
      const lane = layout.lanes.find(row => row.key === "A:creatures")!;
      assert.ok(lane.pages > 1);
      assert.ok(layout.cards.some(row => row.key === active && row.laneKey === lane.key));
      const seen = new Set<string>();
      for (let page = 0; page < lane.pages; page++) {
        for (const row of pack({ ...aim, pages: { [lane.key]: page } }).cards) {
          if (row.laneKey !== lane.key) continue;
          assert.equal(row.stack?.length, 1);
          assert.equal(seen.has(row.key), false);
          seen.add(row.key);
        }
      }
      assert.equal(seen.size, original.length + copies.length);
    }
  }
});
