import type { CSSProperties, ReactNode } from "react";
import { faceHeight, type CardPlacement, type OpponentZoneDock, type Rect } from "./scene/boardLayout";
import styles from "./meridianFrame.module.css";

type Props = Readonly<{
  dock: OpponentZoneDock;
  seat: string;
  origin: Rect;
  project: (rect: Rect, height?: number) => Rect;
  renderCard: (row: CardPlacement, style: CSSProperties) => ReactNode;
}>;

export function OpponentZones({ dock, seat, origin, project, renderCard }: Props) {
  const anchor = project(dock, faceHeight);
  return <div className={styles.zoneDock} role="group" aria-label={"Seat " + seat + " zones"} style={{
    left: anchor.x - origin.x, top: anchor.y - origin.y, width: anchor.width, height: anchor.height,
  }}>
    {dock.compact.map(row => {
      const box = project(row, faceHeight + Math.max(0, Math.min(2, (row.count ?? 1) - 1)));
      return renderCard(row, { left: box.x - anchor.x, top: box.y - anchor.y, width: box.width, height: box.height });
    })}
  </div>;
}
