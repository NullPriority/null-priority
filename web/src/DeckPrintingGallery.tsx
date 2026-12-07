import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { api, type DeckPrinting, type DeckPrintingPage, type DeckPrintingSet } from "./api";
import { cardImageUrl, printingLabel } from "./CardSurface";
import { useArtworkPreload } from "./cardArtworkPreload";
import { catalogCache } from "./catalogCache";
import "./deck-printing-gallery.css";

const gallerySize = 8;
type PrintingChoice = DeckPrintingPage["printings"][number];
const printingSets = catalogCache<DeckPrintingSet[]>(48);

function samePrinting(current: DeckPrinting | undefined, choice: DeckPrinting) {
  if (!current) return false;
  if (current.set_code && current.collector_number && choice.set_code && choice.collector_number) {
    return current.set_code.toLowerCase() === choice.set_code.toLowerCase()
      && current.collector_number === choice.collector_number
      && (current.language ?? "en").toLowerCase() === (choice.language ?? "en").toLowerCase();
  }
  return Boolean(current.scryfall_id && current.scryfall_id === choice.scryfall_id);
}

function printingWithFinish(current: DeckPrinting | undefined, choice: PrintingChoice): DeckPrinting {
  const finish = current?.finish?.toLowerCase();
  return {
    ...choice.printing,
    finish: finish && choice.finishes.includes(finish) ? finish : choice.finishes[0],
  };
}

function printingArtUrl(name: string, cid: string | undefined, printing: DeckPrinting, face: number) {
  return cid ? cardImageUrl({ n: name, cid, printing }, "normal", face, { allowDefault: false }) : undefined;
}

function PrintingArt({ name, cid, printing, face }: { name: string; cid?: string; printing: DeckPrinting; face: number }) {
  const src = printingArtUrl(name, cid, printing, face);
  const [failed, setFailed] = useState<string>();
  return <span className="deck-gallery-art" aria-hidden="true">
    {src && src !== failed ? <img src={src} alt="" loading="eager" decoding="async" onError={() => setFailed(src)} />
      : <span>Art unavailable</span>}
  </span>;
}

function PrintingSetMenu({ name, tokenOracleId, otherLanguages, selected, choices, onSelect }: {
  name: string; tokenOracleId?: string; otherLanguages: boolean; selected: string;
  choices: PrintingChoice[]; onSelect: (code: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [filter, setFilter] = useState("");
  const [loaded, setLoaded] = useState<{ key: string; sets: DeckPrintingSet[] }>();
  const [problem, setProblem] = useState(false);
  const disclosure = useRef<HTMLDetailsElement>(null);
  const key = JSON.stringify([name, tokenOracleId, otherLanguages]);
  useEffect(() => {
    if (!open || printingSets.get(key)) return;
    let current = true;
    setProblem(false);
    void printingSets.load(key, () => api.deckPrintingSets(name, otherLanguages, undefined, tokenOracleId)
      .then(({ sets }) => sets)).then((sets) => {
      if (current) setLoaded({ key, sets });
    }).catch(() => {
      if (current) setProblem(true);
    });
    return () => { current = false; };
  }, [key, open, name, otherLanguages, tokenOracleId]);
  const cached = printingSets.get(key) ?? (loaded?.key === key ? loaded.sets : undefined);
  const fallback = new Map(choices.flatMap(({ printing, set_name }) =>
    printing.set_code ? [[printing.set_code, set_name] as const] : []));
  const sets = cached ?? [...fallback].map(([code, name]) => ({ code, name }));
  const query = filter.trim().toLowerCase();
  function choose(code: string) {
    onSelect(code);
    if (disclosure.current) disclosure.current.open = false;
  }
  return <details ref={disclosure} className="deck-gallery-set-menu" onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary aria-label="Filter printings by set">{selected ? selected.toUpperCase() + " · " + (sets.find(({ code }) => code === selected)?.name ?? "Selected set") : "All sets"}</summary>
    <div className="deck-gallery-set-options">
      <label>Search sets<input value={filter} onChange={(event) => setFilter(event.target.value)} /></label>
      <button type="button" className="secondary-button" aria-pressed={!selected} onClick={() => choose("")}>All sets</button>
      {sets.filter(({ code, name }) => (code + " " + name).toLowerCase().includes(query)).map(({ code, name }) =>
        <button key={code} type="button" className="secondary-button" aria-pressed={selected === code} onClick={() => choose(code)}>
          <img src={"https://svgs.scryfall.io/sets/" + code + ".svg"} alt="" loading="lazy" />
          <strong>{code.toUpperCase()}</strong><span>{name}</span>
        </button>)}
      {problem && <p role="status">Couldn’t load all sets. Close and reopen to retry.</p>}
      {open && !problem && !cached && <p role="status">Finding all sets…</p>}
    </div>
  </details>;
}

export function DeckPrintingGallery({
  name, cid, current, options, pending, error, page, otherLanguages, setCode, tokenOracleId, onSet, onLanguages, onPage, onRetry, onSelect,
  custom, customName, customActive, alternates = [], onIntent, onManageArtwork, onPreviewArtwork, onUseOriginal,
  face = 0, baseInput = false, onDismiss,
}: {
  name: string;
  cid?: string;
  current?: DeckPrinting;
  options?: DeckPrintingPage;
  pending: boolean;
  error?: string;
  page: number;
  otherLanguages: boolean;
  setCode: string;
  tokenOracleId?: string;
  onSet: (code: string) => void;
  onLanguages: (show: boolean) => void;
  onPage: (page: number) => void;
  onRetry: () => void;
  onSelect: (printing: DeckPrinting | undefined) => void;
  custom?: ReactNode;
  customName?: string;
  customActive?: boolean;
  alternates?: { id: string; name: string; artwork: ReactNode; onChoose: () => Promise<void> }[];
  onIntent?: () => void;
  onManageArtwork?: () => void;
  onPreviewArtwork?: () => void;
  onUseOriginal?: () => Promise<void>;
  face?: number;
  baseInput?: boolean;
  onDismiss?: () => void;
}) {
  const titleId = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const results = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [comparing, setComparing] = useState(false);
  const [comparison, setComparison] = useState<PrintingChoice>();
  const [finish, setFinish] = useState<string>();
  const [customChoice, setCustomChoice] = useState<typeof alternates[number]>();
  const [applying, setApplying] = useState(false);
  const [applyProblem, setApplyProblem] = useState("");
  // A previous catalog page opens at its final group once its size is known.
  const [group, setGroup] = useState(0);
  const printings = options?.printings ?? [];
  const groups = Math.max(1, Math.ceil(printings.length / gallerySize));
  const currentGroup = group < 0 ? groups - 1 : Math.min(group, groups - 1);
  const first = currentGroup * gallerySize;
  const visible = printings.slice(first, first + gallerySize);
  useArtworkPreload(visible.map(({ printing }) => printingArtUrl(name, cid, printing, face)), open ? "intent" : "nearby");
  useArtworkPreload(open ? printings.slice(Math.max(0, first - gallerySize), first + 2 * gallerySize)
    .map(({ printing }) => printingArtUrl(name, cid, printing, face)) : []);
  const currentLabel = printingLabel({ printing: current ?? {} }) || (current ? "Manual printing" : "Default printing");
  const canPrevious = !pending && (currentGroup > 0 || page > 1);
  const canNext = Boolean(options && (currentGroup < groups - 1 || options.has_more));
  const comparedPrinting = comparison ? printingWithFinish(finish ? { ...current, finish } : current, comparison) : undefined;
  const currentArtwork = customActive && custom ? custom : <PrintingArt name={name} cid={cid} printing={current ?? {}} face={face} />;

  function go(direction: -1 | 1) {
    const next = currentGroup + direction;
    if (next >= 0 && next < groups) {
      setGroup(next);
    } else {
      setGroup(direction < 0 ? -1 : 0);
      onPage(page + direction);
    }
    results.current?.scrollTo({ top: 0 });
    heading.current?.focus({ preventScroll: true });
  }

  function galleryKeys(event: KeyboardEvent<HTMLDialogElement>) {
    if (event.altKey || event.metaKey || event.ctrlKey || !(event.target instanceof HTMLElement)
      || event.target.closest("input, select, textarea, summary")) return;
    if (event.key === "PageUp" || event.key === "PageDown") {
      event.preventDefault();
      if (event.key === "PageUp" && canPrevious) go(-1);
      if (event.key === "PageDown" && canNext) go(1);
      return;
    }
    const buttons = Array.from(results.current?.querySelectorAll<HTMLButtonElement>(".deck-gallery-choice") ?? []);
    const focused = event.target.closest<HTMLButtonElement>(".deck-gallery-choice");
    const pos = focused ? buttons.indexOf(focused) : -1;
    const grid = results.current?.querySelector<HTMLElement>(".deck-gallery-tiles");
    const columns = grid ? getComputedStyle(grid).gridTemplateColumns.trim().split(/\s+/).length : 1;
    const offsets: Record<string, number> = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: columns, ArrowUp: -columns };
    const delta = offsets[event.key];
    if (delta === undefined || !buttons.length) return;
    if (!focused && event.target !== heading.current) return;
    event.preventDefault();
    buttons[pos < 0 ? 0 : Math.max(0, Math.min(buttons.length - 1, pos + delta))]?.focus();
  }

  function choose(choice?: PrintingChoice) {
    if (!choice) {
      onSelect(undefined);
    } else {
      onSelect(printingWithFinish(finish ? { ...current, finish } : current, choice));
    }
    dialog.current?.close();
  }

  function openGallery() {
    onIntent?.();
    setGroup(0);
    setComparing(false);
    setComparison(undefined);
    setFinish(undefined);
    setCustomChoice(undefined);
    setApplyProblem("");
    onPage(1);
    setOpen(true);
    dialog.current?.showModal();
    heading.current?.focus({ preventScroll: true });
  }

  useEffect(() => { if (baseInput && !dialog.current?.open) openGallery(); }, [baseInput]);

  async function applyArtwork(operation: () => Promise<void>) {
    setApplying(true);
    setApplyProblem("");
    try { await operation(); dialog.current?.close(); }
    catch (error) { setApplyProblem(error instanceof Error ? error.message : "Could not select artwork."); }
    finally { setApplying(false); }
  }

  let body: ReactNode;
  if (visible.length || (page === 1 && currentGroup === 0 && (custom || alternates.length))) {
    body = <ul className="deck-gallery-tiles" aria-label="Available printings">
      {page === 1 && currentGroup === 0 && <>
        {custom && <li>
          <button type="button" className="deck-gallery-choice" aria-current={customActive || undefined} onClick={() => {
            dialog.current?.close(); onPreviewArtwork?.();
          }}>
            <div className="deck-gallery-art">{custom}</div>
            <span className="deck-gallery-choice-details"><strong>{customName ?? "Custom artwork"}</strong><span>Custom artwork</span></span>
          </button>
        </li>}
        {alternates.map((alternate) => <li key={alternate.id}>
          <button type="button" className="deck-gallery-choice" onClick={() => {
            setCustomChoice(alternate); setComparison(undefined); setComparing(true); setApplyProblem("");
          }}>
            <div className="deck-gallery-art">{alternate.artwork}</div>
            <span className="deck-gallery-choice-details"><strong>{alternate.name}</strong><span>Custom artwork · Preview</span></span>
          </button>
        </li>)}
      </>}
      {visible.map((choice) => {
        const id = choice.printing.scryfall_id || [choice.printing.set_code, choice.printing.collector_number, choice.printing.language].join(":");
        const label = printingLabel({ printing: choice.printing });
        const isCurrent = !customActive && samePrinting(current, choice.printing);
        return <li key={id}>
          <button type="button" className="deck-gallery-choice" aria-current={isCurrent ? "true" : undefined}
            aria-pressed={comparing ? Boolean(comparison && samePrinting(comparison.printing, choice.printing)) : undefined}
            onClick={() => { setFinish(undefined); setCustomChoice(undefined); if (comparing) setComparison(choice); else choose(choice); }}>
            <PrintingArt name={name} cid={cid} printing={choice.printing} face={face} />
            <span className="deck-gallery-choice-details">
              <strong>{choice.set_name}</strong>
              <span>{label}</span>
            </span>
          </button>
        </li>;
      })}
    </ul>;
  } else if (!pending && !error) {
    body = <p className="deck-gallery-status" role="status">No printings are available on this page.</p>;
  }

  return <>
    {!baseInput && <button ref={opener} type="button" className="secondary-button deck-gallery-open" disabled={!name}
      aria-haspopup="dialog" onFocus={onIntent} onPointerEnter={onIntent} onClick={openGallery}>Browse printings</button>}
    {createPortal(<dialog ref={dialog} className="deck-gallery" data-compact={options && page === 1 && printings.length <= 2 && !options.has_more ? "" : undefined}
      data-comparing={comparing ? "" : undefined}
      aria-labelledby={titleId} onKeyDown={galleryKeys} onClose={() => {
      setOpen(false);
      opener.current?.focus();
      onDismiss?.();
    }}>
      <header className="deck-gallery-header">
        <div>
          <h4 id={titleId} ref={heading} tabIndex={-1}>{baseInput ? "Base printing for" : "Printings for"} {name}</h4>
          {baseInput && <p>The printing you choose is used for future renders.</p>}
        </div>
        <button type="button" className="quiet-button" onClick={() => dialog.current?.close()}>Close</button>
      </header>
      <div className="deck-gallery-toolbar">
        <label className="deck-printing-language">
          <input type="checkbox" checked={otherLanguages} onChange={(event) => {
            setGroup(0);
            onLanguages(event.target.checked);
          }} /> Show alternate languages
        </label>
        {open && <PrintingSetMenu name={name} tokenOracleId={tokenOracleId} otherLanguages={otherLanguages}
          selected={setCode} choices={printings}
          onSelect={(code) => { setGroup(0); setComparison(undefined); onSet(code); }} />}
        <button type="button" className="secondary-button" aria-pressed={comparing} onClick={() => {
          setComparing(!comparing);
          setComparison(undefined);
          setCustomChoice(undefined);
          setFinish(undefined);
        }}>Compare printings</button>
        {onManageArtwork && <button type="button" className="link-button" onClick={() => {
          dialog.current?.close(); onManageArtwork();
        }}>Manage custom artwork</button>}
        {(current || baseInput) && !comparing && <button type="button" className="link-button" onClick={() => choose()}>
          {baseInput ? "Use deck’s current artwork" : "Use default printing"}
        </button>}
      </div>
      <div className="deck-gallery-stage">
      {open && <section className="deck-gallery-current" aria-label={comparing ? "Printing comparison" : "Current card artwork"}>
        <div className="deck-gallery-pair">
        <figure aria-label="Current printing">
          <div className="deck-gallery-current-art">{currentArtwork}</div>
          <figcaption><strong>Current artwork</strong><span>{customActive ? customName ?? "Custom artwork" : currentLabel}</span></figcaption>
        </figure>
        {comparing && <figure aria-label="Comparison printing" aria-live="polite">
            {customChoice ? <div className="deck-gallery-art">{customChoice.artwork}</div> : comparedPrinting &&
              <PrintingArt key={comparison?.printing.scryfall_id} name={name} cid={cid} printing={comparedPrinting} face={face} />}
            <figcaption>
              <strong>{customChoice ? customChoice.name : "Comparison printing"}</strong>
              {customChoice ? <span>Custom artwork</span> : comparison && comparedPrinting ? <><span>{comparison.set_name}</span>
                <span>{printingLabel({ printing: comparedPrinting })}</span></> : <span>Choose an alternative to compare.</span>}
            </figcaption>
          </figure>}
        </div>
        {onUseOriginal && !comparing && <button type="button" className="link-button deck-gallery-original" disabled={applying}
          onClick={() => void applyArtwork(onUseOriginal)}>Use original artwork for this card</button>}
        {applyProblem && <p role="alert">{applyProblem}</p>}
        {comparing && <div className="deck-gallery-comparison">
          {comparison && comparison.finishes.length > 1 && <label>Finish<select value={comparedPrinting?.finish ?? ""}
            onChange={(event) => setFinish(event.target.value)}>
            {comparison.finishes.map((value) => <option key={value} value={value}>{value}</option>)}
          </select></label>}
          <button type="button" className="secondary-button" disabled={applying || !(comparison || customChoice)}
            onClick={() => {
              if (!customChoice) { if (comparison) choose(comparison); return; }
              void applyArtwork(customChoice.onChoose);
            }}>{customChoice ? "Use this artwork" : "Use this printing"}</button>
        </div>}
      </section>}
      <div className="deck-gallery-body" ref={results}>{open && <>
        {body}
        {pending && <p className="deck-gallery-status" role="status">Loading printings…</p>}
        {error && <div className="deck-gallery-status"><p role="status">{error}</p>
          <button type="button" className="quiet-button" onClick={onRetry}>Retry</button>
        </div>}
      </>}</div>
      </div>
      <footer className="deck-gallery-footer">
        <button type="button" className="quiet-button" disabled={!canPrevious}
          onClick={() => go(-1)}>Previous</button>
        <span aria-live="polite">
          {options && printings.length > 0
            ? <>{first + 1}–{first + visible.length} of {printings.length}{page > 1 || options.has_more ? " · Page " + page : ""}</>
            : ""}
        </span>
        <button type="button" className="quiet-button" disabled={!canNext}
          onClick={() => go(1)}>Next</button>
      </footer>
    </dialog>, document.body)}
  </>;
}
