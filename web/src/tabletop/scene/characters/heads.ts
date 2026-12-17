import { orrery } from "./orrery";
import { elf, goblin, golem } from "./wanderers";
import { keeperHead } from "../KeeperGeometry";
import type { Figure } from "../../motion/figureCatalog";
import type { Sculpt } from "./sculpt";
import { moth, drake, ram } from "./constellation";
import { fox, lynx, owl, sprout } from "./woodland";
import { hart, rook } from "./court";

export const heads:Record<Figure,(face:Sculpt,chest:Sculpt)=>void> = {
  orrery, keeper:keeperHead, rook, hart, elf, goblin, golem,
  moth, drake, ram, owl, lynx, fox, sprout,
};
