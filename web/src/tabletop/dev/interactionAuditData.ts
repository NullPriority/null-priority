import registry from "../../../../platform/ui-interactions.json";
import automatic from "../../../../platform/ui-automatic-families.json";
import objects from "../../../../platform/ui-object-families.json";
import scalar from "../../../../platform/ui-scalar-families.json";
import { fixtures, projectFixture, type Fixture } from "./interactionFixtures";
import { auditExamples, type ProjectSample } from "./auditExamples";

type Shape = { control: string; name: string; model: string; values?: string[]; zone?: string;
  min?: number; max?: number; optional?: boolean; site: string };
declare const __AUDIT_SHAPES__: Record<string, Shape[]>;
export const shapes = typeof __AUDIT_SHAPES__ === "undefined" ? {} : __AUDIT_SHAPES__;
export type Entry = {
  id: string; title: string; families: string[]; note: string;
  kind: "Mock" | "Representative" | "Automatic" | "Unavailable" | "Contract review" | "Dedicated" | "Test scene" | "Synthetic focus";
  sample?: Fixture; project?: ProjectSample;
};
const controls: Record<string, Fixture> = {
  assignment_map: "assignments", boolean: "confirm", copy_targets: "copies", damage_assignments: "combat",
  integer: "number", mana_modes: "mana", mana_pool_payment: "pool", object_map: "objects",
  ordered_partition: "scry", quantity_map: "quantities", ref: "reference", refs: "references",
  select: "options", targets: "targets", text: "secret",
};
const examples: Record<Fixture, string> = {
  scry: "F18 F09", targets: "F01", references: "F02", reference: "F02", modes: "F03", number: "F04",
  options: "F05", confirm: "F07", order: "F08", allocation: "F10", assignments: "F11", objects: "F11",
  mana: "F12", pool: "F12", storage: "F12", copies: "F20", retarget: "F20", secret: "F24", combat: "F30",
  quantities: "F35", dice: "F45", coin: "F46", vote: "F47",
};
export const familyNames = new Map(registry.families.map(f => [f.id, f.title]));
export const human = (id: string) => id.replace(/^p2_b\d+_\d+_/, "").replaceAll("_", " ").replace(/^./, a => a.toUpperCase());
function fallback(ids: string[]) {
  for (const id of ids) {
    const f = registry.families.find(row => row.id === id);
    if (f?.lab && Object.hasOwn(fixtures, f.lab)) return f.lab as Fixture;
    const control = f?.controls.find(k => Object.hasOwn(controls, k));
    if (control) return controls[control];
  }
}
function sampleFor(shape?: Shape): Fixture | undefined {
  if (shape?.model === "OrderingChoice") return "order";
  return shape && controls[shape.control];
}
const curated = Object.entries(examples).map(([key, ids]): Entry => {
  const sample = key as Fixture;
  const families = ids.split(" ");
  return { id: "sample/" + sample, title: fixtures[sample], sample, families, kind: "Mock",
    note: registry.families.find(f => f.id === families[0])!.scope };
});
const operations: Entry[] = [objects, scalar, automatic].flatMap(file => file.groups.flatMap(group =>
  group.operations.map((id): Entry => {
    const families = new Set(group.families);
    for (const f of registry.families) if (f.operations.includes(id)) families.add(f.id);
    for (const variant of registry.variants) if (variant.operation === id) families.add(variant.family);
    const row = { id, families: [...families], note: group.evidence, title: human(id) };
    if (file === automatic || id === "enter_counted_creature_prefix" || id === "grant_saga_creature_cohort") return { ...row, kind: "Automatic" };
    const sample = sampleFor(shapes[id]?.[0]) ?? fallback(row.families);
    return { ...row, kind: sample ? "Representative" : "Unavailable", sample };
  })));
for (const [id, item] of Object.entries(registry.contract_reviews)) {
  operations.push({ id, title: human(id), families: [item.family], note: item.gate, kind: "Contract review" });
}
declare const __AUDIT_DESCRIPTIONS__: Record<string,string>;
const descriptions = typeof __AUDIT_DESCRIPTIONS__ === "undefined" ? {} : __AUDIT_DESCRIPTIONS__;
// These test cases exercise actual decisions, but the focal card or
// object is synthetic. Keep them searchable outside the default queue.
const synthetic = new Set(["scene/faces", "scene/grave-pair", "scene/nomination", "scene/permission",
  "scene/transform", "scene/public-piles", "scene/companion", "scene/resolution", "scene/search-election"]);
const native = Object.entries(auditExamples).map(([id, item]): Entry => ({
  id, ...item, kind: !descriptions[id] ? "Dedicated" : synthetic.has(id) ? "Synthetic focus" : "Test scene",
  note: descriptions[id] ?? "Dedicated synthetic game snapshot.",
}));
export const entries = [...native, ...curated, ...operations.filter(r => !Object.hasOwn(auditExamples, r.id))
  .sort((a,b) => a.title.localeCompare(b.title))];
export const operationCount = operations.length;

// Only carry source-discovered field facets into representative controls. Dynamic
// values stay local examples. No inferred choice is submitted to a game.
export function projection(row: Entry, variant: number) {
  const shape = shapes[row.id]?.[variant];
  const sample = row.project ? undefined : sampleFor(shape) ?? row.sample;
  const project: typeof projectFixture = (phaseId, phase, spectator, size) => {
    if (row.project) return row.project(phase, spectator, size ?? 65);
    const result = projectFixture(phaseId, phase, spectator, size);
    const decision = result.view.decision;
    if (!shape || !decision || row.kind !== "Representative") return result;
    const field = decision.legal_actions[0].form?.fields[0];
    if (!field || field.control !== shape.control) return result;
    const label = human(shape.name);
    if (shape.control === "select" && shape.values?.length) {
      field.options = shape.values.map(value => ({ value, label: human(value) }));
    } else if (shape.control === "select") {
      const values = shape.model === "CastOrDeclineChoice" ? ["Cast Sun Herald", "Decline"]
        : /opponent|player|recipient|seat/.test(shape.name) ? ["Seat B", "Seat C", "Seat D"]
        : /color|protection/.test(shape.name) ? ["White", "Blue", "Black", "Red", "Green"]
        : ["Sun Herald", "Tidecaller", "Mist Vale"];
      field.options = values.map(value => ({ value, label: value }));
    }
    if (["select", "ref", "refs", "boolean", "text", "integer"].includes(shape.control) && sample !== "order") {
      decision.ctx = { operation: row.id, prompt: row.title, title: row.title };
      field.label = shape.zone ? label + " · " + human(shape.zone) : label;
      if (shape.optional !== undefined) field.required = !shape.optional;
      if (shape.control === "refs" && Array.isArray(field.options)) {
        field.maximum = Math.min(shape.max ?? 2, field.options.length);
        field.minimum = Math.min(shape.min ?? 0, Number(field.maximum));
      }
    }
    return result;
  };
  return { sample, project, shape };
}
