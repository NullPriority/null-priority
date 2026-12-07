import { artworkBriefBase } from "./artworkTemplates";
import { useEffect, useId, useRef, useState } from "react";
import { request } from "./api";
import "./artwork-direction-editor.css";

const fields = {
  palette: ["Palette", 42], motifs: ["Motifs", 42], framing: ["Framing", 42],
  commander: ["Commander", 78], resources: ["Resources", 78],
  creatures: ["Creatures", 78], spells: ["Spells", 78],
} as const;

type Field = keyof typeof fields;
type Guide = Record<Field, string>;
type Reference = { sha256: string; notes: string };
type ThemeDirection = {
  reference: Reference | null;
  guide: Guide | null;
  proposal: { guide: Guide; roles: Partial<Record<Field, { faces: number; examples: string[] }>> };
};
const fieldNames = Object.keys(fields) as Field[];

function themeWords(value: string): number {
  return value.match(/[^\p{White_Space}\u001c-\u001f]+/gu)?.length ?? 0;
}

export function themeWithinLimit(theme: string, reference: string): boolean {
  return themeWords(artworkBriefBase(theme)) <= 200 && Array.from(theme.trim()).length <= 4000 && Array.from(reference.trim()).length <= 120;
}

export function ThemeBriefFields({ theme, reference, revised, disabled, setTheme, setReference }: {
  theme: string; reference: string; revised?: boolean; disabled: boolean;
  setTheme: (value: string) => void; setReference: (value: string) => void;
}) {
  const limitId = useId();
  const words = themeWords(artworkBriefBase(theme));
  const briefTooLong = words > 200 || Array.from(theme.trim()).length > 4000;
  const referenceTooLong = Array.from(reference.trim()).length > 120;
  return <>
    <label>Reference / franchise <span>(optional)</span>
      <input value={reference} disabled={disabled} aria-invalid={referenceTooLong} placeholder="For example, Adventure Time"
        onChange={(event) => setReference(event.target.value)} />
    </label>
    {referenceTooLong && <p role="alert">Keep the reference to 120 characters.</p>}
    <label>{revised ? "Revised theme brief" : "Theme brief"}
      <textarea value={theme} rows={5} disabled={disabled} aria-describedby={limitId} aria-invalid={briefTooLong}
        placeholder="Describe the subjects, mood, palette, composition, border and type treatment."
        onChange={(event) => setTheme(event.target.value)} />
    </label>
    <p id={limitId}>{words} / 200 freeform words. Up to 4,000 characters including templates.</p>
  </>;
}

export function ArtworkDirectionEditor({
  path, revision, disabled, readPng, run, onReference,
}: {
  path: string;
  revision: string;
  disabled: boolean;
  readPng: (file: File) => Promise<string>;
  run: (operation: () => Promise<unknown>) => Promise<void>;
  onReference: (sha256: string | null) => void;
}) {
  const endpoint = path + "/theme/direction";
  const [data, setData] = useState<ThemeDirection>();
  const [guide, setGuide] = useState<Guide>();
  const [notes, setNotes] = useState("");
  const [file, setFile] = useState<File>();
  const [expanded, setExpanded] = useState(false);
  const [image, setImage] = useState<{ sha256: string; png: string }>();
  const [problem, setProblem] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);
  const notesId = useId();
  const reference = data?.reference;

  useEffect(() => {
    const controller = new AbortController();
    void request<ThemeDirection>(endpoint, { signal: controller.signal, cache: "no-store" })
      .then((response) => {
        if (controller.signal.aborted) return;
        setData(response);
        setGuide(response.guide ?? response.proposal.guide);
        setNotes(response.reference?.notes ?? "");
        onReference(response.reference?.sha256 ?? null);
      })
      .catch(() => { if (!controller.signal.aborted) setProblem("Couldn’t load the saved direction."); });
    return () => controller.abort();
  }, [endpoint, revision, onReference]);

  const referenceHash = reference?.sha256;
  useEffect(() => {
    if (!expanded || !referenceHash) return;
    const controller = new AbortController();
    void request<{ png: string }>(endpoint + "/reference", { signal: controller.signal, cache: "no-store" })
      .then(({ png }) => { if (!controller.signal.aborted) setImage({ sha256: referenceHash, png }); })
      .catch(() => { if (!controller.signal.aborted) setProblem("Couldn’t load the reference preview."); });
    return () => controller.abort();
  }, [endpoint, expanded, referenceHash]);

  async function saved(path: string, method: string, body: object) {
    await request(endpoint + path, { method, body: JSON.stringify({ deck_revision: revision, ...body }) });
    const updated = await request<ThemeDirection>(endpoint, { cache: "no-store" });
    setData(updated);
    onReference(updated.reference?.sha256 ?? null);
    return updated;
  }

  function saveReference() {
    void run(async () => {
      const updated = await saved("/reference", "PUT", { ...(file ? { png: await readPng(file) } : {}), notes });
      setNotes(updated.reference?.notes ?? "");
      setFile(undefined);
      if (fileInput.current) fileInput.current.value = "";
    });
  }

  function removeReference() {
    void run(async () => {
      await saved("/reference", "DELETE", {});
      setImage(undefined);
      setNotes("");
      setFile(undefined);
      if (fileInput.current) fileInput.current.value = "";
    });
  }

  function saveGuide(value: Guide | null) {
    void run(async () => {
      const updated = await saved("/guide", "PUT", { guide: value });
      setGuide(updated.guide ?? updated.proposal.guide);
    });
  }

  return <details className="artwork-direction-editor" onToggle={(event) => setExpanded(event.currentTarget.open)}>
    <summary>Deck direction and private reference</summary>
    {problem && <p role="alert">{problem}</p>}
    {!data && !problem && <p role="status">Loading deck direction…</p>}
    {data && guide && <>
      <fieldset disabled={disabled}>
        <legend>Art direction guide</legend>
        <div className="deck-artwork-fields">
          {fieldNames.map((field) => {
            const [label, limit] = fields[field];
            const role = data.proposal.roles[field];
            return <label key={field}>{label}
              {role && role.faces > 0 && <small>{role.faces} {role.faces === 1 ? "face" : "faces"} · {role.examples.join(", ")}</small>}
              <input value={guide[field]} maxLength={limit}
                onChange={(event) => setGuide({ ...guide, [field]: event.target.value })} />
            </label>;
          })}
        </div>
        <div className="deck-artwork-actions">
          <button type="button" className="secondary-button" disabled={fieldNames.some((field) => !guide[field].trim())}
            onClick={() => saveGuide(guide)}>Save direction guide</button>
          {data.guide && <button type="button" className="quiet-button" onClick={() => saveGuide(null)}>Use proposed guide</button>}
        </div>
      </fieldset>
      <fieldset disabled={disabled}>
        <legend>Private reference</legend>
        {image && image.sha256 === referenceHash &&
          <img src={"data:image/png;base64," + image.png} alt="Saved private reference" />}
        <label>{reference ? "Replace reference PNG" : "Reference PNG"}
          <input ref={fileInput} type="file" accept="image/png"
            onChange={(event) => setFile(event.target.files?.[0])} />
        </label>
        <label htmlFor={notesId}>Reference notes</label>
        <textarea id={notesId} value={notes} rows={3} maxLength={500} onChange={(event) => setNotes(event.target.value)} />
        {reference && <p>Generating the commander sample sends this saved PNG and its notes to the configured provider.</p>}
        <div className="deck-artwork-actions">
          <button type="button" className="secondary-button" disabled={!file && (!reference || notes === reference.notes)}
            onClick={saveReference}>Save private reference</button>
          {reference && <button type="button" className="quiet-button" onClick={removeReference}>Remove reference</button>}
        </div>
      </fieldset>
    </>}
  </details>;
}
