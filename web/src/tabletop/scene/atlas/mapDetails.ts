import { enrich as clock } from "./detailclock";
import { enrich as crypt } from "./detailcrypt";
import { enrich as dune } from "./detaildune";
import { enrich as eclipse } from "./detaileclipse";
import { enrich as fen } from "./detailfen";
import { enrich as glacier } from "./detailglacier";
import { enrich as grove } from "./detailgrove";
import { enrich as hive } from "./detailhive";
import { enrich as jade } from "./detailjade";
import { enrich as library } from "./detaillibrary";
import { enrich as lido } from "./detaillido";
import { enrich as maple } from "./detailmaple";
import { enrich as orrery } from "./detailorrery";
import { enrich as paper } from "./detailpaper";
import { enrich as reef } from "./detailreef";
import { enrich as rose } from "./detailrose";
import { enrich as sakura } from "./detailsakura";
import { enrich as storm } from "./detailstorm";
import { enrich as tide } from "./detailtide";
import { enrich as transit } from "./detailtransit";
import { enrich as voyage } from "./detailvoyage";
import type { LivingSet } from "./livingTypes";
import type { World } from "../worlds";

// The foundry integrates its mechanism into the main rig.
export const mapDetails: Partial<Record<World, (set: LivingSet) => void>> = {
  clock, crypt, dune, eclipse, fen, glacier, grove, hive, jade, library, lido, maple, orrery, paper, reef, rose, sakura, storm, tide, transit, voyage
};
