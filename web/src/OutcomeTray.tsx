import { useEffect, useMemo, useRef, useState } from "react";
import type { Outcome } from "./outcomes";
import { prefersReducedMotion, reducedMotionQuery } from "./reducedMotion";
import "./outcome-tray.css";

interface Props {
  results: readonly Outcome[];
  decisionPending?: boolean;
  catchUp?: boolean;
  reducedMotion?: boolean;
}

function groups(results: readonly Outcome[]) {
  const history: Outcome[][] = [];
  const seen = new Set<number>();
  for (const result of results) {
    if (seen.has(result.event_id)) continue;
    seen.add(result.event_id);
    const last = history.at(-1);
    if (last && (result.kind === "die" || result.kind === "coin")
        && result.group === last[0].group && result.kind === last[0].kind
        && result.revision === last[0].revision && result.actor === last[0].actor) {
      last.push(result);
    } else {
      history.push([result]);
    }
  }
  return history;
}

function title(result: Outcome) {
  switch (result.kind) {
    case "die": return "Dice";
    case "coin": return "Coin flip";
    case "public_vote": return "Public vote";
    case "secret_vote": return "Secret vote revealed";
    case "secret_numbers": return "Numbers revealed";
  }
}

export function outcomeSummary(result: Outcome) {
  switch (result.kind) {
    case "die": {
      if (result.natural === undefined) return `d${result.sides} · Effective ${result.effective} · Face unavailable`;
      const modifier = result.modifier;
      const adjustment = modifier === undefined || modifier === 0 ? ""
        : modifier > 0 ? ` + ${modifier}` : ` − ${-modifier}`;
      const roll = adjustment ? `d${result.sides} · ${result.natural}${adjustment} = ${result.effective}`
        : result.natural === result.effective ? `d${result.sides} · ${result.natural}`
        : `d${result.sides} · Rolled ${result.natural} · Effective ${result.effective}`;
      return result.payment ? roll + " · Paid " + result.payment.life_paid + " life" : roll;
    }
    case "coin":
      return [
        "Coin flip", result.face,
        result.call && `Called ${result.call}`,
        result.won === undefined ? undefined : result.won ? "Won" : "Lost",
        result.winner && `Seat ${result.winner} won`,
        result.loser && `Seat ${result.loser} lost`,
      ].filter(Boolean).join(" · ");
    case "secret_vote":
      return result.outcome === "draw_all" ? "No votes · Everyone draws" :
        Object.entries(result.tally).map(([label, count]) => label + " × " + count).join(" · ") +
          " · Most votes — " + result.winners.join(", ");
    case "public_vote":
      return [...Object.entries(result.tally).map(([label, count]) => `${label} × ${count}`),
        result.outcome && `Result — ${result.outcome}`].filter(Boolean).join(" · ") || "No ballots";
    case "secret_numbers":
      return result.choices.map(([seat, value]) => `Seat ${seat} — ${value}`).join(" · ") || "No numbers";
  }
}

const pageSize = 12;

function PageControls({ name, count, page, change }: {
  name: string; count: number; page: number; change: (page: number) => void;
}) {
  const pages = Math.ceil(count / pageSize);
  if (pages <= 1) return null;
  return <div className="outcome-nav" role="group" aria-label={name}>
    <button type="button" aria-label={name === "Totals" ? "Previous totals" : undefined}
      aria-disabled={!page} onClick={() => change(Math.max(0, page - 1))}>Previous</button>
    <span role="status">{page + 1} / {pages}</span>
    <button type="button" aria-label={name === "Totals" ? "Next totals" : undefined}
      aria-disabled={page + 1 >= pages} onClick={() => change(Math.min(pages - 1, page + 1))}>Next</button>
  </div>;
}

function Details({ entries }: { entries: Outcome[] }) {
  const [page, setPage] = useState(0);
  const first = entries[0];
  const votes = first.kind === "public_vote" || first.kind === "secret_vote" ? first.ballots : undefined;
  const count = votes?.length ?? entries.length;
  const start = page * pageSize;
  return <details>
    <summary>{votes ? "Ballots by seat" : "Individual results"}</summary>
    <PageControls name="Details" count={count} page={page} change={setPage} />
    <ol start={start + 1}>
      {votes ? votes.slice(start, start + pageSize).map(([seat, vote], index) =>
        <li key={index}>{seat ? "Seat " + seat : "Ballot " + (start + index + 1)} — {vote ?? "Abstained"}</li>)
        : entries.slice(start, start + pageSize).map(entry =>
          <li key={entry.event_id}>{outcomeSummary(entry)}</li>)}
    </ol>
  </details>;
}

function Distribution({ entries }: { entries: Outcome[] }) {
  const [page, setPage] = useState(0);
  const lines = useMemo(() => {
    const distribution = new Map<string, number>();
    for (const entry of entries) {
      const label = outcomeSummary(entry);
      distribution.set(label, (distribution.get(label) ?? 0) + 1);
    }
    return Array.from(distribution, ([label, count]) => count + " × " + label);
  }, [entries]);
  return <>
    <strong role="status">{entries.length} results</strong>
    <PageControls name="Totals" count={lines.length} page={page} change={setPage} />
    <div className="outcome-distribution" role="group" aria-label="Distribution" tabIndex={0} key={page}>
      {lines.slice(page * pageSize, (page + 1) * pageSize).map(line => <div key={line}>{line}</div>)}
    </div>
  </>;
}

type RandomResult = Extract<Outcome, { kind: "die" | "coin" }>;

function ResultMark({ result }: { result: RandomResult }) {
  if (result.kind === "coin") {
    return <span className="coin-mark" aria-hidden="true">{result.face?.[0].toUpperCase() ?? "✦"}</span>;
  }
  return <span className="die-mark" aria-hidden="true">
    <span>{result.natural ?? "d" + result.sides}</span>
  </span>;
}

function RandomResultLine({ result }: { result: RandomResult }) {
  if (result.kind === "coin") {
    const verdict = result.won === undefined ? result.face : result.won ? "Won" : "Lost";
    return <div className="outcome-answer">
      <strong>{verdict}</strong>
      <span>{[result.call && "Called " + result.call,
        result.face && result.won !== undefined && "Landed " + result.face,
        result.winner && "Seat " + result.winner + " won",
        result.loser && "Seat " + result.loser + " lost"].filter(Boolean).join(" · ")}</span>
    </div>;
  }
  const { natural, modifier, effective } = result;
  const changed = natural !== undefined && modifier !== undefined && modifier !== 0;
  return <div className="outcome-answer">
    {changed && <span className="roll-equation">{natural}
      <b data-negative={modifier < 0}>{modifier < 0 ? " − " : " + "}{Math.abs(modifier)}</b>
      {" = "}</span>}
    <strong>{effective}</strong>
    <span className="roll-caption">{natural === undefined ? "Effective result · Face unavailable" :
      result.payment ? "Paid " + result.payment.life_paid + " life for " +
        (result.payment.delta > 0 ? "+" : "") + result.payment.delta :
        changed ? "Final roll" : natural === effective ? "Natural roll" : "Effective result"}</span>
  </div>;
}

function RandomPresentation({ entries, auto, canPlay }: { entries: Outcome[]; auto: boolean; canPlay: boolean }) {
  const first = entries[0] as RandomResult;
  const [playing, setPlaying] = useState(canPlay && auto);
  const root = useRef<HTMLDivElement>(null);
  const count = entries.length;
  const batch = useRef(entries);
  batch.current = entries;
  const sides = first.kind === "die" ? first.sides : undefined;
  useEffect(() => {
    if (!canPlay) { setPlaying(false); return; }
    if (!playing) return;
    let dispose: (() => void) | undefined;
    let active = true;
    const stop = () => { if (active) setPlaying(false); };
    const hide = () => { if (document.hidden) stop(); };
    document.addEventListener("visibilitychange", hide);
    if (document.hidden) stop();
    else void import("./outcomeToss").then(({ toss }) => {
      if (active && root.current) dispose = toss(root.current, batch.current, stop);
    }).catch(stop);
    return () => {
      active = false;
      dispose?.();
      document.removeEventListener("visibilitychange", hide);
    };
  }, [playing, count, sides, canPlay]);

  const moving = canPlay && playing;
  return <div className="random-result" data-moving={moving} data-batch={count > 1}>
    <div className="outcome-art" aria-hidden="true">
      {count === 1 && <ResultMark result={first} />}
      {moving && <div className="outcome-toss" ref={root} />}
    </div>
    <div className="outcome-body">
      <header>{first.actor && "Seat " + first.actor + " · "}{sides ? "d" + sides : "Coin flip"}</header>
      {count === 1 ? <div role="status"><RandomResultLine result={first} /></div> : <Distribution entries={entries} />}
    </div>
    {canPlay && <button type="button" className="outcome-replay" onClick={() => setPlaying(!playing)}
      aria-label={playing ? "Skip animation" : "Replay animation"} title={playing ? "Skip" : "Replay"}>
      <span aria-hidden="true">{playing ? "»" : "↻"}</span>
    </button>}
    {count > 48 && moving && <small>12 of {count} shown in motion</small>}
  </div>;
}

export function OutcomeTray({ results, decisionPending, reducedMotion, catchUp }: Props) {
  const history = useMemo(() => groups(results), [results]);
  const [review, setReview] = useState<number>();
  // Observe deliveries even while a required decision or motion preference
  // suppresses the toss. Finishing a choice must never resume an old toss.
  const newest = history.at(-1)?.at(-1)?.event_id;
  const observed = useRef<number | undefined>(undefined);
  useEffect(() => { observed.current = newest; }, [newest]);
  const [quiet, setQuiet] = useState(() => prefersReducedMotion(window));
  useEffect(() => {
    const query = reducedMotionQuery(window);
    const update = () => setQuiet(query.matches);
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);
  const requested = history.findIndex(entries => entries.some(row => row.event_id === review));
  const index = requested < 0 ? history.length - 1 : requested;
  const entries = history[index];
  if (!entries) return null;
  const first = entries[0];
  const latest = index === history.length - 1;
  const incomplete = first.kind === "die" && first.first_event_id !== undefined &&
    first.event_id !== first.first_event_id;
  const id = entries[entries.length - 1].event_id;
  return <section className="outcome-tray" aria-label="Results"
    onPointerDown={event => event.stopPropagation()} onWheel={event => event.stopPropagation()}
    onClick={event => event.stopPropagation()}>
    {incomplete ? <div role="status">Partial roll · {entries.length} loaded. Earlier rolls are missing.</div>
    : first.kind === "die" || first.kind === "coin"
      ? <RandomPresentation key={id} entries={entries} canPlay={!quiet && !reducedMotion && !decisionPending}
          auto={latest && !catchUp && !document.hidden && observed.current !== newest} />
      : <>
          <header>{title(first)}</header>
          <div role="status" className="outcome-summary" tabIndex={0}>{outcomeSummary(first)}</div>
        </>}
    {(!incomplete && entries.length > 1 || first.kind === "public_vote" || first.kind === "secret_vote") &&
      <Details key={"details-" + id} entries={entries} />}
    {history.length > 1 && <div className="outcome-nav">
      <button type="button" aria-disabled={!index} aria-label="Older results"
        onClick={() => { if (index) setReview(history[index - 1][0].event_id); }}>‹ Older</button>
      <span>{index + 1} / {history.length}</span>
      <button type="button" aria-disabled={latest} aria-label="Newer results"
        onClick={() => { if (!latest) setReview(index + 2 === history.length ? undefined : history[index + 1][0].event_id); }}>Newer ›</button>
    </div>}
  </section>;
}
