import { createRoot } from "react-dom/client";
import { GameMenu } from "../../src/GameMenu.tsx";

export function mountGameMenuSurface() {
  const node = document.createElement("div");
  document.body.appendChild(node);
  document.getElementById("root")?.setAttribute("hidden", "");
  createRoot(node).render(<div>
    <button type="button">Outside menu</button>
    <GameMenu system={null} lifecycle={null} move={null} disabled={false} gameId="fixture"
      priority={{ canScheduleConcession: false, scheduledConcession: false,
        scheduleConcession: () => undefined, cancelConcession: () => undefined }}
      settings={<button type="button" onKeyDown={(event) => {
        if (event.key === "Escape") event.preventDefault();
      }}>Fixture setting</button>}>
      <button type="button">Fixture match action</button>
    </GameMenu>
  </div>);
}
