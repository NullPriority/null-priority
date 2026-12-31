import { createContext } from "react";
import type { ReadScope } from "./types.ts";

export const ArtworkContext = createContext<ReadScope | null>(null);
