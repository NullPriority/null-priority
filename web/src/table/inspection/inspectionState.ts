export type InspectionRole = "hand" | "offer" | "field" | "stack" | "choice" | "zone" | "mention";
export type InspectionScope = "main" | "private-choice" | "public-companion";

export type InspectionTarget<Anchor> = Readonly<{
  ref: string;
  incarnation: string;
  role: InspectionRole;
  scope: InspectionScope;
  session: string;
  anchor: Anchor;
  token: symbol;
}>;

export type InspectionState<Anchor> = Readonly<{
  hover?: InspectionTarget<Anchor>;
  pin?: InspectionTarget<Anchor>;
  held?: boolean;
  lock?: InspectionTarget<Anchor>;
  reading?: InspectionReference;
  companionReading?: InspectionReference;
}>;

export type InspectionReference = Pick<InspectionTarget<unknown>, "ref" | "incarnation" | "scope" | "session">;

export function endInspection<Anchor>(state: InspectionState<Anchor>, token: symbol): InspectionState<Anchor> {
  return state.hover?.token === token ? { ...state, hover: undefined } : state;
}

export function sameInspection<Anchor>(left: InspectionTarget<Anchor>, right: InspectionTarget<Anchor>): boolean {
  return left.ref === right.ref && left.incarnation === right.incarnation
    && left.scope === right.scope && left.session === right.session;
}

export function activeInspection<Anchor>(
  state: InspectionState<Anchor>, allowed: (candidate: InspectionTarget<Anchor>) => boolean,
): InspectionTarget<Anchor> | undefined {
  if (state.held && state.lock) return allowed(state.lock) ? state.lock : undefined;
  if (state.hover && allowed(state.hover)) return state.hover;
  return state.pin && allowed(state.pin) ? state.pin : undefined;
}
