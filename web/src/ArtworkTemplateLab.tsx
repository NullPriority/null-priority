import { useState } from "react";

const sourceImage = "https://media.wizards.com/images/magic/tcg/products/dka/jum72rexlj_en.jpg";
const illustration = {
  "Cathedral oil": "Paint the character as a fantasy oil portrait with candlelit chiaroscuro, rich shadows, and restrained silver highlights.",
  "Ink and ember": "Draw the character as a hand-inked graphic novel panel with indigo block shadows, vermilion accents and expressive lines.",
  "Stained glass dawn": "Interpret the character in luminous Art Nouveau stained glass with turquoise, warm ivory and ruby leaded panes.",
};
const frames = {
  "Carved antique metal": "Give the complete card an original carved-metal border with Gothic arch details and an opaque ivory rules panel.",
  "Angular inked border": "Use thin angular indigo and vermilion rails, crisp cream labels, and a matte cream rules panel.",
  "Leaded mosaic border": "Frame the card with narrow geometric bronze and glass inlays and a clean ivory rules cartouche.",
};
const samples = [
  { title: "Cathedral oil", frame: "Carved antique metal", image: new URL("./assets/thalia-cathedral-oil.webp", import.meta.url).href },
  { title: "Ink and ember", frame: "Angular inked border", image: new URL("./assets/thalia-ink-and-ember.webp", import.meta.url).href },
  { title: "Stained glass dawn", frame: "Leaded mosaic border", image: new URL("./assets/thalia-stained-glass-dawn.webp", import.meta.url).href },
] satisfies { title: keyof typeof illustration; frame: keyof typeof frames; image: string }[];
const start = "Complete card style:";

function withCardPrompt(brief: string, direction: string) {
  const directions = /^(?:Complete card style|Frame template|Rules treatment):/i;
  const existing = brief.trim().split(/\r?\n/).filter((line) => !directions.test(line)).join("\n").trim();
  return [existing, start + " " + direction].filter(Boolean).join("\n\n");
}

export function ArtworkTemplateLab({ brief, disabled, onApply }: {
  brief: string; disabled: boolean; onApply: (brief: string) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const [art, setArt] = useState<keyof typeof illustration>("Cathedral oil");
  const [frame, setFrame] = useState<keyof typeof frames>("Carved antique metal");
  const [override, setOverride] = useState("");
  const [notice, setNotice] = useState("");
  const direction = [illustration[art], frames[frame], override.trim()].filter(Boolean).join(" ");
  const merged = withCardPrompt(brief, direction);

  return <details className="artwork-template-lab" onToggle={(event) => setExpanded(event.currentTarget.open)}>
    <summary>Complete card prompt templates</summary>
    {expanded && <>
      <p>Each example begins with the same Thalia printing. The image generator creates the illustration, frame, lettering and mana together.
        The card name, cost, type, rules and 2/1 stats stay fixed.</p>
      <div className="artwork-template-samples" aria-label="Thalia source and generated cards">
        <figure>
          <a href={sourceImage} target="_blank" rel="noreferrer">
            <img src={sourceImage} alt="Original Dark Ascension printing of Thalia, Guardian of Thraben" />
          </a>
          <figcaption><strong>Source printing</strong><small>Dark Ascension</small></figcaption>
        </figure>
        {samples.map((sample) => <figure key={sample.title}>
          <a href={sample.image} target="_blank" rel="noreferrer">
            <img src={sample.image} alt={"Complete generated Thalia card in " + sample.title + " style"} />
          </a>
          <figcaption>
            <strong>{sample.title}</strong><small>{sample.frame}</small>
            <button type="button" className="secondary-button" disabled={disabled}
              onClick={() => { setArt(sample.title); setFrame(sample.frame); setNotice(""); }}>Start with {sample.title}</button>
          </figcaption>
        </figure>)}
      </div>
      <fieldset disabled={disabled} className="artwork-prompt-combine">
        <legend>Combine or override the prompt</legend>
        <div className="artwork-template-fields">
          <label>Illustration style<select value={art} onChange={(event) => { setArt(event.target.value as keyof typeof illustration); setNotice(""); }}>
            {Object.keys(illustration).map((name) => <option key={name}>{name}</option>)}
          </select></label>
          <label>Frame direction<select value={frame} onChange={(event) => { setFrame(event.target.value as keyof typeof frames); setNotice(""); }}>
            {Object.keys(frames).map((name) => <option key={name}>{name}</option>)}
          </select></label>
        </div>
        <label>Custom direction<input value={override} maxLength={350}
          onChange={(event) => { setOverride(event.target.value); setNotice(""); }}
          placeholder="For example, use deep sapphire highlights and a thinner edge" /></label>
        <label>Image prompt direction<textarea rows={3} readOnly value={direction} /></label>
        <div className="deck-workspace-tools">
          <button type="button" disabled={merged === brief.trim()} onClick={() => {
            onApply(merged);
            setNotice("Prompt added to the theme. Save the theme, then generate a complete card.");
          }}>Use prompt for complete card</button>
          <button type="button" className="link-button" onClick={() => {
            setArt("Cathedral oil"); setFrame("Carved antique metal"); setOverride(""); setNotice("");
          }}>Reset controls</button>
        </div>
        {notice && <p role="status">{notice}</p>}
      </fieldset>
    </>}
  </details>;
}
