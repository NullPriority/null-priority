import { useMemo, useRef, useState } from "react";
import registry from "../../../../platform/ui-interactions.json";
import scalar from "../../../../platform/ui-scalar-families.json";
import objects from "../../../../platform/ui-object-families.json";
import automatic from "../../../../platform/ui-automatic-families.json";
import { fixtures, type Fixture } from "./interactionFixtures";
import styles from "./catalogue.module.css";

type Scenario = typeof registry.scenarios[number];
type Row = {
  id: string; families: string[]; kind: string; note: string; repair?: string;
  scenario?: Scenario; examples?: Fixture[];
};
const controlExamples: Record<keyof typeof registry.controls, Fixture[]> = {
  assignment_map: ["assignments"], boolean: ["confirm"], copy_targets: ["copies", "retarget"],
  damage_assignments: ["combat"], integer: ["number", "storage", "allocation"],
  mana_modes: ["mana", "storage"], mana_pool_payment: ["pool"], object_map: ["objects"],
  ordered_partition: ["scry"], quantity_map: ["quantities"], ref: ["reference"],
  refs: ["references", "order"], select: ["options", "vote"], targets: ["targets", "modes", "allocation"],
  text: ["secret"], turn_pass_scope: [], turn_pass_ignored_activations: [],
};
function scenarioBoundaries({ boundaries }: Scenario) {
  return Array.isArray(boundaries) ? boundaries : Object.entries(boundaries).map(([label, cases]) =>
    label.replaceAll("_", " ") + " · " + cases.join(", "));
}
const families = new Map(registry.families.map(f => [f.id, f]));
const decisionKinds = [...new Set(registry.families.flatMap(f => f.decisions))].sort();
const rows: Row[] = [
  ...decisionKinds.map(id => ({
    id, kind: "Decision", families: registry.families.filter(f => f.decisions.includes(id)).map(f => f.id),
    note: "Issued decision kind. Review each related family separately for its response and evidence.",
  })),
  ...Object.keys(controlExamples).map(key => {
    const id = key as keyof typeof controlExamples;
    return {
      id, kind: "Control", families: registry.families.filter(f => f.controls.includes(id)).map(f => f.id),
      examples: controlExamples[id], note: registry.response_shapes[id] + " · " + registry.controls[id],
    };
  }),
  ...registry.scenarios.map(scenario => ({
    id: scenario.id + " · " + scenario.title, families: scenario.family_ids, kind: "Scenario",
    scenario, note: scenario.scope,
  })),
  ...registry.families.map(f => ({ id: f.id + " · " + f.title, families: [f.id], kind: "Family", note: f.scope })),
  ...Object.entries(registry.contract_reviews).map(([id, item]) => ({
    id, families: [item.family], kind: "Contract review", note: item.gate, repair: item.repair,
  })),
  ...[scalar, objects, automatic].flatMap(file => file.groups.flatMap(group =>
    group.operations.map(id => ({ id, families: group.families, note: group.evidence,
      kind: file === automatic ? "Automatic path" : "Source mapping" })))),
];

for (const row of rows) {
  const ids = registry.families.filter(f => f.operations.includes(row.id)).map(f => f.id);
  const variants = registry.variants.filter(v => v.operation === row.id).map(v => v.family);
  row.families = [...new Set([...row.families, ...ids, ...variants])];
}

const pageSize = 10;
export function InteractionCatalogue({ load }: { load: (fixture: Fixture) => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  const [filter, setFilter] = useState("");
  const matches = useMemo(() => {
    const terms = query.trim().toLowerCase().split(/\s+/);
    return rows.filter(row => {
      if (filter && row.kind !== filter) return false;
      const text = [row.id, row.kind, ...row.families, ...row.families.map(id => families.get(id)?.title)]
        .join(" ").toLowerCase().replaceAll("_", " ");
      return terms.every(term => text.includes(term.replaceAll("_", " ")));
    });
  }, [query, filter]);
  function example(id: Fixture) {
    return <button key={id} type="button" onClick={() => { dialog.current?.close(); load(id); }}>
      Open example · {fixtures[id]}
    </button>;
  }
  const start = page * pageSize;
  return <>
    <button className="secondary-button" type="button" onClick={() => dialog.current?.showModal()}>Catalogue</button>
    <dialog ref={dialog} className={styles.catalogue} aria-label="Interaction catalogue">
      <header>
        <h2>Interaction catalogue</h2>
        <button type="button" onClick={() => dialog.current?.close()}>Close</button>
        <select aria-label="Catalogue section" value={filter}
          onChange={event => { setPage(0); setFilter(event.target.value); }}>
          <option value="">All sections</option>
          {["Family", "Decision", "Control", "Scenario", "Contract review", "Source mapping", "Automatic path"]
            .map(section => <option key={section}>{section}</option>)}
        </select>
        <input type="search" aria-label="Search families and operations" autoFocus placeholder="Decision, control, family, operation or ID"
          value={query} onChange={event => { setPage(0); setQuery(event.target.value); }} />
        <nav aria-label="Catalogue pages">
          <button type="button" aria-disabled={!page} onClick={() => setPage(Math.max(0, page - 1))}>Previous</button>
          <span role="status">{matches.length ? (start + 1) + "–" + Math.min(matches.length, start + pageSize) +
            " of " + matches.length : "No matches"}</span>
          <button type="button" aria-disabled={start + pageSize >= matches.length}
            onClick={() => { if (start + pageSize < matches.length) setPage(page + 1); }}>Next</button>
        </nav>
      </header>
      <p>Source mappings describe intended interactions. Examples demonstrate controls. Use the generated report to check dispatch and admission gaps.</p>
      <div key={filter + ":" + page + ":" + query}>
        {matches.slice(start, start + pageSize).map(row => <details key={row.id}>
          <summary>{row.id} <small>{row.kind}</small></summary>
          <p>{row.note}</p>
          {row.repair && <p>{row.repair}</p>}
          {row.examples && (row.examples.length
            ? <div className={styles.examples}>{row.examples.map(example)}</div>
            : <p>Use the live table’s priority stops and Pass turn controls.</p>)}
          {row.scenario && <>
            <small>{row.scenario.status.replaceAll("_", " ")}</small>
            <h3>Boundary cases</h3>
            <ul>{scenarioBoundaries(row.scenario).map(boundary => <li key={boundary}>{boundary}</li>)}</ul>
            <h3>Expected behavior</h3>
            <ol>{row.scenario.expected_outcomes.map(goal => <li key={goal}>{goal}</li>)}</ol>
          </>}
          {row.families.map(id => {
            const family = families.get(id);
            if (!family) return null;
            const fixture = family.lab;
            const evidence = registry.witnesses.filter(w => w.families.includes(id));
            return <section key={id}>
              <h3>{id} · {family.title}</h3>
              <p>{family.response}</p>
              <code>{family.source || "Producer under review"}</code>
              <code>{family.reader || "Reader under review"}</code>
              {evidence.length > 0 && <details><summary>Family evidence · {evidence.length}</summary>
                {evidence.map(test => <p key={test.file + test.test}><b>{test.status.replaceAll("_", " ")}</b> · {test.scope}
                  <code>{test.file} · {test.test}</code></p>)}</details>}
              {!row.repair && !row.examples && fixture && Object.hasOwn(fixtures, fixture)
                && example(fixture as Fixture)}
            </section>;
          })}
        </details>)}
      </div>
    </dialog>
  </>;
}
