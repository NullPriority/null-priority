import { createRoot } from "react-dom/client";
import "mana-font/css/mana.min.css";
import "../../styles.css";
import "../../table-layout.css";
import "../../table-card-layout.css";
import "../../table-attachments.css";
import "../../table-art-layout.css";
import "../../table-card-details.css";
import "../../choice-surface.css";
import "../../table-hand-occupancy.css";
import AnimationReview from "./AnimationReview";
document.documentElement.setAttribute("data-local-review","");

createRoot(document.getElementById("root")!).render(<AnimationReview />);
