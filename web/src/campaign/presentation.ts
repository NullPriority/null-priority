/** Presentation receives a frozen public result. Animation never settles an encounter or allocates rewards. */
export type TownRole = "crossroads" | "archive" | "foundry" | "sanctuary";

export type CampaignTown = Readonly<{
  id: string;
  name: string;
  role: TownRole;
  occupied: boolean;
  front?: boolean;
  protected?: boolean;
  liberated?: boolean;
  threatened?: boolean;
  atRisk?: boolean;
  expedition?: boolean;
}>;

export type CampaignCard = Readonly<{
  name: string;
  oracleId?: string;
  artUrl?: string;
  new?: boolean;
  compatible?: boolean;
  converted?: number;
  role?: string;
  signature?: boolean;
  typeLine?: string;
  manaCost?: string;
  rulesText?: string;
  power?: string;
  toughness?: string;
}>;

export type CampaignPack = Readonly<{
  id: string;
  title: string;
  boss?: boolean;
  theme?: TownRole;
  cards: readonly CampaignCard[];
}>;

export type WarTableProps = {
  towns: readonly CampaignTown[];
  selectedId?: string;
  onSelect?: (townId: string) => void;
  onLandmark?: (site: "boss" | "refuge" | "raid") => void;
  commander?: CampaignCard;
  boss?: CampaignCard;
  finale?: boolean;
  raid?: boolean;
  completed?: boolean;
  className?: string;
};

export type PackRevealProps = {
  pack: CampaignPack;
  onContinue: () => void;
  onEditDeck?: () => void;
  busy?: boolean;
  preview?: boolean;
  replay?: boolean;
  className?: string;
};

/** Keep the chart, camera placement and accessible hit areas in register. */
export const townSites = {
  crossroads: { x: .226, y: .294, world: "sakura" },
  archive: { x: .766, y: .273, world: "library" },
  foundry: { x: .772, y: .684, world: "forge" },
  sanctuary: { x: .235, y: .683, world: "grove" },
} as const;
