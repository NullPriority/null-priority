import { useRef, useState } from "react";
import { copyTextToClipboard } from "./clipboard";
import "./artwork-theme-guide.css";

const chatPrompt = `Turn my ideas into a creative brief for a Commander deck's alternate artwork in Null Priority. Return two fields I can paste into the editor.

Reference: [franchise, visual inspiration, or an original setting]

Theme brief: [200 words or fewer]
- Commander cast: Say which characters play the printed commander and suggest a display title.
- World and palette: Give me a distinct setting, color palette, lighting, and illustration style.
- Composition: Describe a readable commander scene and what to keep clear in a portrait crop.
- Complete card design: Describe the border, title, original-name subtitle, and rules box so the image generator can render them together.
  If artwork extends under the rules, keep the lower part quiet enough for readable type.
- Rest of the deck: Explain how to adapt different card types to that world.

Keep the alternate title separate from the original card identity. The original card supplies the mana cost, type line, rules, and stats.

My printed commander: [name]
My reference: [optional]
My ideas: [a few words or a paragraph]`;

export const zimoneDinaThemeExample = {
  reference: "Adventure Time",
  brief: `Cast Princess Bubblegum and Marceline as Zimone and Dina. In a twilight candy forest, Bubblegum pours a glowing magenta reagent from a glass flask while Marceline gathers it into a bat-shaped ribbon of vampire magic. Center both faces and the flask so they survive a portrait crop. Use raspberry pink, deep plum, teal, and cool moonlight, with rounded silhouettes, confident ink lines, and a candy-glass sheen.

Frame: a dark plum outer edge, thin raspberry and teal inlays, and translucent candy-glass corners. Give Princess Bubblegum and Marceline the large, readable serif title. Place Zimone and Dina in a smaller centered plaque underneath. Set the printed type line and rules in dark ink on warm cream. Keep the ornament outside those text areas.
Render the border, illustration and text as one complete card. Use one tall scene with the faces and flask above a quieter lower third of forest shadows.

Across the deck, make lands quiet locations, artifacts practical lab or stage props, and creatures a varied cast from the same world. Keep compositions uncluttered and expressions mischievous, with a little eerie warmth.`,
};

export function ArtworkThemeGuide({ disabled, onUseExample }: {
  disabled?: boolean;
  onUseExample: (example: { reference: string; brief: string }) => void;
}) {
  const prompt = useRef<HTMLTextAreaElement>(null);
  const [notice, setNotice] = useState("");

  async function copyPrompt() {
    if (await copyTextToClipboard(chatPrompt)) {
      setNotice("ChatGPT prompt copied.");
    } else {
      prompt.current?.focus();
      prompt.current?.select();
      setNotice("Prompt selected for copying.");
    }
  }

  return <details className="artwork-theme-guide">
    <summary>Theme template and example</summary>
    <label>ChatGPT prompt
      <textarea ref={prompt} readOnly rows={6} value={chatPrompt} />
    </label>
    <div className="deck-artwork-actions">
      <button type="button" className="secondary-button" onClick={() => void copyPrompt()}>Copy ChatGPT prompt</button>
    </div>
    <details>
      <summary>Zimone and Dina example</summary>
      <p><strong>Reference</strong> · {zimoneDinaThemeExample.reference}</p>
      <p className="artwork-theme-example">{zimoneDinaThemeExample.brief}</p>
      <button type="button" className="secondary-button" disabled={disabled} onClick={() => {
        onUseExample(zimoneDinaThemeExample);
        setNotice("Example loaded into the theme fields.");
      }}>Use Zimone and Dina example</button>
    </details>
    {notice && <p role="status">{notice}</p>}
  </details>;
}
