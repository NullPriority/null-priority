// Only the public projection describes the current room and its exits.
// The rectangles are visual annotations on specific printings, never routes.
export type DungeonVisit = Readonly<{ dungeon: string; room: string; exits: readonly string[] }>;

type Box = readonly [left: number, top: number, right: number, bottom: number];
type Print = {
  cid: string;
  printing: string;
  rooms: Record<string, Box>;
};

// Positions are measured in the 488 × 680 uncropped preview, before scaling.
const maps: Record<string, Print> = {
  "Lost Mine of Phandelver": {
    cid: "5c446a7f", printing: "1a9f4382-38fc-4fc7-b177-dc6e643738c2",
    rooms: {
      "Cave Entrance": [38, 96, 451, 203], "Goblin Lair": [38, 203, 244, 333],
      "Mine Tunnels": [244, 203, 451, 333], Storeroom: [38, 333, 168, 493],
      "Dark Pool": [168, 333, 323, 493], "Fungi Cavern": [323, 333, 451, 493],
      "Temple of Dumathoin": [38, 493, 451, 598],
    },
  },
  "Dungeon of the Mad Mage": {
    cid: "30d0398c", printing: "0202cf00-cbdd-499f-809d-cb0b8c085550",
    rooms: {
      "Yawning Portal": [38, 96, 451, 149], "Dungeon Level": [38, 149, 451, 202],
      "Goblin Bazaar": [38, 202, 244, 307], "Twisted Caverns": [244, 202, 451, 307],
      "Lost Level": [38, 307, 451, 360], "Runestone Caverns": [38, 360, 244, 465],
      "Muiral's Graveyard": [244, 360, 451, 465], "Deep Mines": [38, 465, 451, 517],
      "Mad Wizard's Lair": [38, 517, 451, 598],
    },
  },
  "Tomb of Annihilation": {
    cid: "d2ea2605", printing: "70b284bd-7a8f-4b60-8238-f746bdc5b236",
    rooms: {
      "Trapped Entry": [38, 96, 451, 203], "Veils of Fear": [38, 203, 244, 333],
      "Sandfall Cell": [38, 333, 244, 466], Oubliette: [244, 203, 451, 466],
      "Cradle of the Death God": [38, 466, 451, 598],
    },
  },
  Undercity: {
    cid: "36b61021", printing: "2c65185b-6cf0-451d-985e-56aa45d9a57d",
    rooms: {
      "Secret Entrance": [38, 130, 451, 211], Forge: [38, 211, 246, 286],
      "Lost Well": [246, 211, 451, 286], "Trap!": [38, 286, 195, 392],
      Arena: [195, 286, 297, 392], Stash: [297, 286, 451, 392],
      Archives: [38, 392, 246, 495], Catacombs: [246, 392, 451, 495],
      "Throne of the Dead Three": [38, 495, 451, 625],
    },
  },
};

export function roomPrint({ dungeon, room }: DungeonVisit) {
  const print = Object.hasOwn(maps, dungeon) && maps[dungeon];
  if (!print || !Object.hasOwn(print.rooms, room)) return undefined;
  const [x, y, right, bottom] = print.rooms[room];
  return { cid: print.cid, printing: print.printing, x, y, width: right - x, height: bottom - y };
}

export function dungeonVisit(player: Record<string, unknown>): DungeonVisit | undefined {
  const value = player.dungeon_room_v1;
  if (!value || typeof value !== "object" || Array.isArray(value)) return undefined;
  const { dungeon, room, exits } = value as Record<string, unknown>;
  if (typeof dungeon !== "string" || !dungeon.trim() || typeof room !== "string" || !room.trim()) return undefined;
  return { dungeon, room, exits: Array.isArray(exits) ? exits.filter((s): s is string => typeof s === "string" && !!s.trim()) : [] };
}
