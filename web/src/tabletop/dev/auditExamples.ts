import { projectedLabels } from "../../CardChoiceGrid";
import type { Decision, JsonValue } from "../../generated/protocol";
import type { ProjectedView } from "../../protocol";
import { projectFixture, type Phase, type sizes } from "./interactionFixtures";

type Snapshot = Pick<ProjectedView, "principal" | "state" | "decision"> & {
  definitions: Record<string, JsonValue>[] | Record<string, Record<string, JsonValue>>;
};
export type ProjectSample = (phase: Phase, spectator: boolean, size: typeof sizes[number]) => ReturnType<typeof projectFixture>;
type Example = { title: string; families: string[]; project: ProjectSample };
type ExampleSet = Record<string, { viewer: Snapshot; spectator: Snapshot; title: string; families: string[] }>;

// The local exporter uses the same isolated games as the browser suite. Its
// records contain public and pilot projections separately, never engine state.
declare const __AUDIT_NATIVE__: ExampleSet;
const captures: ExampleSet = typeof __AUDIT_NATIVE__ === "undefined" ? {} : __AUDIT_NATIVE__;

function fromSnapshot(snapshot: Snapshot, phase: Phase): ReturnType<typeof projectFixture> {
  const { principal, state, decision, definitions } = snapshot;
  const view: ProjectedView = {
    principal, state, decision: ["Empty", "Waiting", "Completed"].includes(phase) ? null : decision,
    definitions: Object.fromEntries(Object.values(definitions).filter(d => d.cid).map(d => [String(d.cid), d])),
    events: [], viewHash: "local", viewRevision: 1, packetNumber: 1,
  };
  const names = projectedLabels(view);
  return { view, results: [], labelFor: ref => names.get(ref) ?? ref };
}

const dungeon: Example = {
  title: "Choose the next room in Undercity", families: ["F37"],
  project(phase, spectator, size) {
    const result = projectFixture("options", phase, spectator, size);
    const prompt = "Choose a room to venture into.";
    const options = [
      { value: "undercity:1", label: "Undercity · Forge" },
      { value: "undercity:2", label: "Undercity · Lost Well" },
    ];
    const decision: Decision | null = result.view.decision && {
      ...result.view.decision, ctx: { operation: "choose_option", prompt, options },
      legal_actions: [{ id: "choose", action: "choose", form: { v: 1, submit_label: "Choose",
        fields: [{ name: "choice", control: "select", label: "Choice", required: true, options }] } }],
    };
    return { ...result, view: { ...result.view, decision, state: {
      game: { initiative: "A" }, turn: { number: 3, active: "A", step: "main" },
      players: { A: { life: 38, dungeon_journey: { active: { room: { dungeon: "undercity", index: 0 } } },
        dungeon_room_v1: { dungeon: "Undercity", room: "Secret Entrance", exits: ["Forge", "Lost Well"] } },
        B: { life: 40 }, C: { life: 36 }, D: { life: 40 } },
    } } };
  },
};

export const auditExamples: Record<string, Example> = {
  "scene/dungeon": dungeon,
  ...Object.fromEntries(Object.entries(captures).map(([slug, scene]) => ["scene/" + slug, {
    title: scene.title, families: scene.families,
    project: (phase: Phase, spectator: boolean) => fromSnapshot(spectator ? scene.spectator : scene.viewer, phase),
  }])),
};
