import { useEffect, useId, useState } from "react";
import { request } from "./api";

type Props = {
  name: string;
  value: string;
  onChange: (value: string) => void;
  scope: "any" | "land" | "nonland";
  maxLength?: number;
};

export function CardNameInput({ name, value, onChange, scope, maxLength }: Props) {
  const id = useId();
  const query = value.trim();
  const [result, setResult] = useState<{ query: string; scope: string; names: string[] }>();
  useEffect(() => {
    if (query.length < 2 || query.length > 200) return;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const { names } = await request<{ names: string[] }>("/api/v1/me/card-names", {
          method: "POST", body: JSON.stringify({ query, scope }), signal: controller.signal,
        });
        if (!controller.signal.aborted) setResult({ query, scope, names });
      } catch {
        // Suggestions are optional. Manual entry always uses the same server-issued command.
      }
    }, 180);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [query, scope]);

  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const matches = result?.query === query && result.scope === scope ? result.names : [];
  const visible = open && matches.length > 0 && !matches.includes(query);
  function pick(card: string) {
    onChange(card);
    setActive(-1);
    setOpen(false);
  }
  return <div className="choice-name-picker">
    <input data-testid={`choice-${name}`} role="combobox" aria-label="Card name" aria-autocomplete="list"
      aria-controls={visible ? id : undefined} aria-expanded={visible}
      aria-activedescendant={visible && active >= 0 ? id + active : undefined}
      maxLength={maxLength} value={value} autoComplete="off" placeholder="Search Commander cards"
      onFocus={() => setOpen(true)} onBlur={() => { setOpen(false); setActive(-1); }}
      onChange={event => { setActive(-1); setOpen(true); onChange(event.target.value); }}
      onKeyDown={event => {
        if (event.nativeEvent.isComposing || !matches.length) return;
        if (event.key === "ArrowDown" || event.key === "ArrowUp") {
          event.preventDefault();
          event.stopPropagation();
          const next = event.key === "ArrowDown" ? (active + 1) % matches.length
            : active <= 0 ? matches.length - 1 : active - 1;
          setOpen(true);
          setActive(next);
          const doc = event.currentTarget.ownerDocument;
          requestAnimationFrame(() => doc.getElementById(id + next)?.scrollIntoView({block:"nearest"}));
        } else if (visible && event.key === "Escape") {
          event.preventDefault(); event.stopPropagation(); setOpen(false); setActive(-1);
        } else if (visible && event.key === "Enter" && matches[active]) {
          event.preventDefault(); event.stopPropagation(); pick(matches[active]);
        }
      }}/>
    {visible && <div role="listbox" aria-label="Matching cards" id={id}>
      {matches.map((card, i) => <div key={card} role="option" id={id + i} aria-selected={active === i}
        onMouseDown={event => event.preventDefault()} onClick={() => pick(card)}>{card}</div>)}
    </div>}
  </div>;
}
