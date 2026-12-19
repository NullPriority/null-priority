import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import {
  ApiError, api, type PreconDetail as PreconDetailData, type PreconFacets,
  type PreconReadinessStatus, type PreconSummary, type SavedDeck,
} from "./api";
import { cardImageUrl } from "./CardSurface";
import { DeckEditor } from "./DeckEditor";
import { DeckWorkspaceOverview } from "./DeckWorkspaceOverview";
import { preconDetailPath, preconsPath } from "./lobbyRoutes";
import {
  buildPreconQueryParams, COLOR_LABELS, EMPTY_PRECON_FILTERS,
  PRECON_COLORS, preconReadinessDetail, preconReadinessLabel,
  togglePreconColor, type PreconFilterState,
} from "./preconFilters";
import "./deck-discovery.css";
import "./precon-library.css";

function PreconArtImage({ cid, name, size, label }: { cid: string; name: string; size: "art_crop" | "normal"; label: string }) {
  const [failed, setFailed] = useState(false);
  if (failed) {
    return <span className="precon-card-art-placeholder">{label}</span>;
  }
  return <img
    alt={size === "normal" ? name : ""}
    loading={size === "art_crop" ? "lazy" : undefined}
    src={cardImageUrl({ n: name, cid }, size)}
    onError={() => setFailed(true)}
  />;
}

function ColorPips({ colors }: { colors: readonly string[] }) {
  const shown = colors.length ? colors : ["C"];
  return <span className="precon-pips" aria-label={shown.join(", ") + " color identity"}>
    {shown.map((color) => (
      <span key={color} className={"precon-pip precon-pip--" + color} title={color}>
        {color}
      </span>
    ))}
  </span>;
}

function ReadinessBadge({ status }: { status: PreconReadinessStatus }) {
  return <span className={"precon-badge precon-badge--" + status}>
    {preconReadinessLabel(status)}
  </span>;
}

export function PreconBrowser({
  onSelect,
}: {
  onSelect?: (precon: PreconSummary) => void;
}) {
  const [filters, setFilters] = useState<PreconFilterState>(EMPTY_PRECON_FILTERS);
  const [precons, setPrecons] = useState<PreconSummary[]>();
  const [facets, setFacets] = useState<PreconFacets>();
  const [loading, setLoading] = useState(true);
  const [problem, setProblem] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setProblem("");
    const params = buildPreconQueryParams(filters, true);
    void api.precons(params, controller.signal).then((response) => {
      if (controller.signal.aborted) return;
      setPrecons(response.precons);
      if (response.facets) setFacets(response.facets);
      setLoading(false);
    }).catch(() => {
      if (controller.signal.aborted) return;
      setProblem("Couldn’t load Commander precons.");
      setLoading(false);
    });
    return () => controller.abort();
  }, [filters]);

  const hasFilters = Boolean(
    filters.query.trim() || filters.setCode || filters.year || filters.colors.length || filters.readiness,
  );

  return <section className="panel precon-library" aria-labelledby="precon-browser-title">
    <header className="precon-header">
      <div>
        <h2 id="precon-browser-title">Commander Precons</h2>
        <p className="precon-subtitle">
          Canonical read-only preconstructed decklists. Play directly or save a personal copy to edit.
        </p>
      </div>
      <span className="precon-source-note" title="Decklists sourced from MTGJSON; Oracle text, rulings, and art from Scryfall">
        Decklists: MTGJSON · Oracle &amp; Art: Scryfall
      </span>
    </header>

    <div className="precon-filters" role="search" aria-label="Filter Commander precons">
      <label>
        Name, code, or commander
        <input
          type="search"
          maxLength={200}
          value={filters.query}
          placeholder="Search precons"
          onChange={(event) => setFilters((current) => ({ ...current, query: event.target.value }))}
        />
      </label>
      <label>
        Set
        <select
          value={filters.setCode}
          onChange={(event) => setFilters((current) => ({ ...current, setCode: event.target.value }))}
        >
          <option value="">All sets</option>
          {(facets?.sets ?? []).map((code) => (
            <option key={code} value={code}>{code}</option>
          ))}
        </select>
      </label>
      <label>
        Year
        <select
          value={filters.year}
          onChange={(event) => setFilters((current) => ({ ...current, year: event.target.value }))}
        >
          <option value="">All years</option>
          {(facets?.years ?? []).map((year) => (
            <option key={year} value={String(year)}>{year}</option>
          ))}
        </select>
      </label>
      <label>
        Readiness
        <select
          value={filters.readiness}
          onChange={(event) => setFilters((current) => ({
            ...current,
            readiness: event.target.value as PreconFilterState["readiness"],
          }))}
        >
          <option value="">All statuses</option>
          <option value="ready">Ready to play</option>
          <option value="partial">Partial support</option>
          <option value="unsupported">Needs rules support</option>
          <option value="unresolved">Unresolved cards</option>
        </select>
      </label>
    </div>

    <div className="precon-color-row" role="group" aria-label="Filter by color identity">
      <span className="precon-color-row-label">Colors</span>
      {PRECON_COLORS.map((color) => {
        const pressed = filters.colors.includes(color);
        return <button
          key={color}
          type="button"
          className="precon-color-pill"
          aria-pressed={pressed}
          aria-label={COLOR_LABELS[color]}
          title={COLOR_LABELS[color]}
          onClick={() => setFilters((current) => ({
            ...current,
            colors: togglePreconColor(current.colors, color),
          }))}
        >
          {color}
        </button>;
      })}
      {hasFilters && <button
        type="button"
        className="secondary-button"
        onClick={() => setFilters(EMPTY_PRECON_FILTERS)}
      >
        Clear filters
      </button>}
      {precons && !loading && <span className="precon-card-count" role="status">
        {precons.length} {precons.length === 1 ? "precon" : "precons"}
      </span>}
    </div>

    {problem && <p role="alert">{problem}</p>}
    {loading && <p role="status">Loading Commander precons…</p>}
    {!loading && !problem && precons && precons.length === 0 && (
      <p role="status">
        {hasFilters
          ? "No precons match these filters."
          : "No Commander precons are cached locally yet."}
      </p>
    )}

    {!loading && precons && precons.length > 0 && (
      <ul className="precon-grid" aria-label="Commander precons">
        {precons.map((precon) => (
          <li key={precon.id} className="precon-card">
            <a
              className="precon-card-link"
              href={preconDetailPath(precon.id)}
              onClick={() => onSelect?.(precon)}
            >
              <div className="precon-card-art" aria-hidden="true">
                {precon.commander_art && precon.commander_art.length > 0
                  ? precon.commander_art.map(({ cid, name }) => (
                    <PreconArtImage key={cid} cid={cid} name={name} size="art_crop" label={precon.code || name} />
                  ))
                  : <span className="precon-card-art-placeholder">{precon.code || "Precon"}</span>}
              </div>
              <div className="precon-card-body">
                <div className="precon-card-meta">
                  <span>{precon.code || "MTG"}</span>
                  {precon.year && <span>{precon.year}</span>}
                  <ColorPips colors={precon.color_identity} />
                </div>
                <h3 className="precon-card-title">{precon.name}</h3>
                {precon.commanders.length > 0 && (
                  <span className="precon-card-commanders">{precon.commanders.join(" · ")}</span>
                )}
                <div className="precon-badges">
                  <ReadinessBadge status={precon.readiness.status} />
                  <span className="precon-badge">Read-only</span>
                </div>
              </div>
            </a>
          </li>
        ))}
      </ul>
    )}
  </section>;
}

export function PreconDetail({
  preconId,
  onCopy,
  onPlay,
}: {
  preconId: string;
  onCopy: (deck: SavedDeck) => void;
  onPlay: (precon: PreconDetailData) => Promise<void>;
}) {
  const [detail, setDetail] = useState<PreconDetailData>();
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  const [copyName, setCopyName] = useState("");
  const [busy, setBusy] = useState<"copy" | "play">();
  const pending = useRef(false);

  useEffect(() => {
    const controller = new AbortController();
    setDetail(undefined);
    setProblem("");
    setNotice("");
    void api.precon(preconId, controller.signal).then((response) => {
      if (controller.signal.aborted) return;
      setDetail(response);
      setCopyName(response.name);
    }).catch((error) => {
      if (controller.signal.aborted) return;
      setProblem(error instanceof ApiError && error.status === 404
        ? "This Commander precon was not found."
        : "Couldn’t load this Commander precon.");
    });
    return () => controller.abort();
  }, [preconId]);

  const entries = useMemo(
    () => detail?.entries.map((entry) => ({ ...entry, tags: [] })) ?? [],
    [detail],
  );
  const details = detail?.card_details ?? {};

  async function saveCopy(event?: FormEvent) {
    event?.preventDefault();
    if (pending.current || !detail) return;
    pending.current = true;
    setBusy("copy");
    setProblem("");
    setNotice("");
    try {
      const response = await api.copyPrecon(detail.id, copyName.trim() || detail.name);
      setNotice("Saved a personal copy to My Decks.");
      onCopy(response.deck);
    } catch (error) {
      setProblem(error instanceof Error ? error.message : "Couldn’t save a copy.");
    } finally {
      pending.current = false;
      setBusy(undefined);
    }
  }

  async function playPrecon() {
    if (pending.current || !detail) return;
    pending.current = true;
    setBusy("play");
    setProblem("");
    try {
      await onPlay(detail);
    } catch (error) {
      setProblem(error instanceof Error ? error.message : "Couldn’t open a table for this precon.");
    } finally {
      pending.current = false;
      setBusy(undefined);
    }
  }

  if (problem && !detail) {
    return <section className="panel deck-workspace deck-discovery" aria-label="Commander precon">
      <a className="deck-workspace-library-link" href={preconsPath()}>Back to Precons</a>
      <p role="alert">{problem}</p>
    </section>;
  }

  if (!detail) {
    return <section className="panel deck-workspace deck-discovery" aria-label="Commander precon">
      <p role="status">Loading Commander precon…</p>
    </section>;
  }

  return <section className="panel deck-workspace deck-discovery" aria-labelledby="precon-detail-title">
    <header className="deck-workspace-header">
      <div className="deck-workspace-heading">
        <a className="deck-workspace-library-link" href={preconsPath()}>Back to Precons</a>
        <div className="deck-workspace-title-row">
          <h2 id="precon-detail-title">{detail.name}</h2>
          <ReadinessBadge status={detail.readiness.status} />
          <span className="precon-badge">Read-only</span>
        </div>
        <p className="deck-public-meta">
          <span>{detail.code || "MTG"}</span>
          {detail.release_date && <span>Released {detail.release_date}</span>}
          <span>{detail.total_cards} cards</span>
          {detail.token_count > 0 && <span>{detail.token_count} token{detail.token_count === 1 ? "" : "s"}</span>}
          <ColorPips colors={detail.color_identity} />
          <span>Source: MTGJSON</span>
        </p>
      </div>
    </header>

    <div className="precon-detail-hero">
      <div className="precon-detail-art">
        {detail.commander_art && detail.commander_art.length > 0
          ? detail.commander_art.map(({ cid, name }) => (
            <div key={cid} className="precon-detail-art-frame">
              <PreconArtImage cid={cid} name={name} size="normal" label={name} />
            </div>
          ))
          : <div className="precon-detail-art-frame"><span className="precon-card-art-placeholder">No preview art</span></div>}
      </div>
      <div className="precon-detail-copy">
        <p>
          <strong>Commander{detail.commanders.length === 1 ? "" : "s"}:</strong>{" "}
          {detail.commanders.length ? detail.commanders.join(" · ") : "None listed"}
        </p>
        <p className="deck-public-help">
          Canonical precons are immutable. Play this list directly, or save a personal copy to My Decks to customize it.
        </p>
        <div className="precon-action-bar">
          <button
            type="button"
            className="primary-button"
            data-testid="precon-play-button"
            disabled={Boolean(busy) || detail.readiness.catalog_unresolved_count > 0}
            onClick={() => void playPrecon()}
          >
            {busy === "play" ? "Opening table…" : "Play"}
          </button>
          <form className="precon-copy-form" onSubmit={(event) => void saveCopy(event)}>
            <input
              type="text"
              aria-label="Name for your copy"
              data-testid="precon-copy-name"
              maxLength={100}
              value={copyName}
              onChange={(event) => setCopyName(event.target.value)}
              placeholder="Name for your copy"
            />
            <button
              type="submit"
              className="secondary-button"
              data-testid="precon-save-copy-button"
              disabled={Boolean(busy)}
            >
              {busy === "copy" ? "Saving copy…" : "Save to My Decks"}
            </button>
          </form>
        </div>
        {problem && <p role="alert">{problem}</p>}
        {notice && <p role="status">{notice}</p>}

        <div className="precon-readiness-panel" aria-label="Readiness summary">
          <strong>{preconReadinessLabel(detail.readiness.status)}</strong>
          <span>{preconReadinessDetail(detail.readiness)}</span>
          {detail.unresolved_cards.length > 0 && (
            <ul>
              {detail.unresolved_cards.slice(0, 10).map((card) => (
                <li key={card.board + ":" + card.name}>
                  {card.quantity}× {card.name} ({card.board})
                </li>
              ))}
            </ul>
          )}
          {detail.format_issues.length > 0 && (
            <ul>
              {detail.format_issues.map((issue) => <li key={issue}>{issue}</li>)}
            </ul>
          )}
          {!detail.unresolved_cards.length && (detail.preflight.affected_cards?.length ?? 0) > 0 && (
            <ul>
              {(detail.preflight.affected_cards ?? []).slice(0, 8).map((card) => (
                <li key={card.name}>{card.name}: {card.reasons.join("; ")}</li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>

    <DeckWorkspaceOverview entries={entries} details={details} />
    <DeckEditor entries={entries} cardRefs={{}} cardDetails={details} />
  </section>;
}
