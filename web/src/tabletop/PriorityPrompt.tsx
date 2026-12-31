import { useLayoutEffect, useRef, useState } from "react";
import type { LegalAction } from "../generated/protocol";
import { ManaText } from "../ManaText";
import { actionTitle, activationText, cardActionCost } from "../tablePresentation";
import type { useTablePriority } from "../useTablePriority";
import styles from "./priorityCluster.module.css";

type Source = { name?: string; actions: LegalAction[] };

// Count issued actions, not every choice of target, payment or mode. Different
// permanents with the same printed name retain their own groups.
function groupResponses(actions: readonly LegalAction[], labelFor: (ref: string) => string) {
  const groups = new Map<string, Source>();
  for (const action of actions) {
    const ref = action.action === "activate" ? action.source : action.card;
    const key = typeof ref === "string" ? "source/" + ref : "action/" + action.id;
    const group = groups.get(key);
    if (group) group.actions.push(action);
    else {
      const name = typeof ref === "string" ? labelFor(ref) : undefined;
      groups.set(key, { name: name === "Unavailable object" ? undefined : name, actions: [action] });
    }
  }
  return Array.from(groups.values());
}

function describe(action: LegalAction, source?: string) {
  const verb = action.action === "activate" ? "Activate" : action.action === "cast" ? "Cast" : undefined;
  const name = verb && source ? verb + " " + source : actionTitle(action);
  const effect = action.action === "activate" && action.label ? activationText(action, source).effect : "";
  return { name, verb, cost: cardActionCost([action]), effect: effect !== name ? effect : "" };
}

function ResponseGroup({ name, actions }: Source) {
  const grouped = actions.length > 1;
  const items = actions.map(action => {
    const item = describe(action, name);
    const label = grouped && item.verb ? item.verb : item.name;
    return <div className={styles.action} key={action.id}>
      <b>{label}</b>
      {item.cost && <> · <ManaText text={item.cost} /></>}
      {item.effect && <span className={styles.effect}><ManaText text={item.effect} /></span>}
    </div>;
  });
  if (!grouped) return items;
  return <details className={styles.source}>
    <summary><b>{name ?? "Card actions"}</b><span>{actions.length} actions</span></summary>
    {items}
  </details>;
}

export function PriorityPrompt({ id, prompt, labelFor, resolving, compact, untilTurn }: {
  id: string;
  prompt: NonNullable<ReturnType<typeof useTablePriority>["priorityPrompt"]>;
  labelFor: (ref: string) => string;
  resolving: boolean;
  compact: boolean;
  untilTurn: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  const panel = useRef<HTMLDivElement>(null);
  const [scrollHint, setScrollHint] = useState("");
  useLayoutEffect(() => {
    const node = panel.current;
    if (!expanded || !node) return;
    const measure = () => {
      const below = node.scrollHeight - node.scrollTop - node.clientHeight > 1;
      setScrollHint(below ? "↓ Scroll for more" : node.scrollTop > 1 ? "↑ More above" : "");
    };
    // Expanding one source can add content without resizing the viewport.
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    if (node.firstElementChild) observer.observe(node.firstElementChild);
    node.addEventListener("scroll", measure);
    measure();
    return () => {
      observer.disconnect();
      node.removeEventListener("scroll", measure);
    };
  }, [expanded]);
  const groups = groupResponses(prompt.responses, labelFor);
  const count = prompt.responses.length;
  const single = count === 1 ? describe(prompt.responses[0], groups[0].name) : undefined;
  const sourceCount = groups.every(group => group.name) ? groups.length : 0;
  const total = count + " actions" + (sourceCount ? " · " + sourceCount + (sourceCount === 1 ? " card" : " cards") : "");
  const instruction = resolving ? "Choose Resolve to pass on the top stack item." : "Choose Pass priority to continue without acting.";
  return <details className={styles.notice} data-testid="priority-prompt"
    onToggle={event => setExpanded(event.currentTarget.open)}
    onKeyDown={event => {
      if (event.key === "Escape" && event.currentTarget.open) {
        event.preventDefault();
        event.stopPropagation();
        event.currentTarget.open = false;
        event.currentTarget.querySelector("summary")?.focus({ preventScroll: true });
      }
    }}>
    <summary>
      <span id={id} role="status" aria-atomic="true" className={styles.summary}>
        <span className={styles.heading}>{prompt.reason ?? "Waiting for you"}</span>
        <span className={styles.offer}>
          {single ? <>
            <span>{single.verb && groups[0].name
              ? <><span className={styles.verb}>{single.verb} </span>{groups[0].name}</>
              : single.name}</span>
            {single.cost && <ManaText text={single.cost.replace(/(?: · )?Tap this card/, "{T}")} />}
          </> : count ? total : prompt.reason ? "Pass to continue" : "Manual priority"}
        </span>
      </span>
    </summary>
    {expanded && <>
      <div ref={panel} className={styles.responses} tabIndex={0} role="region" aria-label="Priority details">
        <div>
          <p>{instruction}</p>
          {groups.length > 0 && <ul aria-label="Available actions">
            {groups.map(group => <li key={group.actions[0].id}><ResponseGroup {...group} /></li>)}
          </ul>}
          <small className={styles.help}>
            {untilTurn && <>Use <b>Pass until my turn</b> to skip optional plays. </>}
            {compact ? <>Find <b>Priority stops</b> in the game menu.</>
              : <>Choose when to pause in <b>Priority stops</b> at the top of the table.</>}
          </small>
        </div>
      </div>
      {scrollHint && <span className={styles.scrollHint} aria-hidden="true">{scrollHint}</span>}
    </>}
  </details>;
}
