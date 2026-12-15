import type { ReactNode } from "react";
import { useInspectionAnchor } from "./InspectionProvider";
import type { InspectionScope } from "./inspectionState";

export function CardMention({ cardRef, scope, children, focusable = true }: {
  cardRef: string;
  scope?: InspectionScope;
  children: ReactNode;
  focusable?: boolean;
}) {
  const { channel, enter, leave } = useInspectionAnchor(cardRef, "mention", scope);
  if (!channel) return <>{children}</>;
  return <span className="table-card-mention" tabIndex={focusable ? 0 : undefined}
    onMouseEnter={event => enter(event.currentTarget, "hover")} onMouseLeave={() => leave("hover")}
    onFocus={event => enter(event.currentTarget, "focus")} onBlur={() => leave("focus")}>{children}</span>;
}
