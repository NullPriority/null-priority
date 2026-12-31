import type { ArtworkFace } from "../ArtworkCardFace";
import type { ArtworkCrop, ArtworkFrameSpec } from "../artwork-frame";
import type { ArtworkPixels, ArtworkPreviewWidth } from "../artworkPreview";

export type Status = {
  active: boolean; epoch: number; owner_revision?: string; public_version?: string;
  saved_version?: string; approved_seats?: string[];
};
export type Choice = { deck: string; id: string; name: string };
export type OwnChoices = { choices: Choice[]; selected: string | null; default_revision?: string | null; original?: boolean };
export const SAVED_ARTWORK = "saved";
export type Asset = { width: ArtworkPreviewWidth; asset: string; src: string; card: ArtworkFace; frame?: ArtworkFrameSpec };
// null permits the ordinary print. An expired reference or failed read
// makes no such statement about the underlying card.
export type PrintRead = Asset | null | "unconfirmed";
export type CachedAsset = { image: Asset; readOrder: number; face: VisibleFace };
export type VisibleFace = { face: number; seat: string; oracle: string; token?: string; fromPack?: boolean; publicTop?: boolean; ownHand?: boolean; sourceRef?: string; printing?: string; exposure?: number };
export type PreloadFace = { seat: string; oracle: string; face: number; asset: string; path: string; token_key?: string; preview_width?: ArtworkPreviewWidth };
export type Preload = { version: string | null; faces: PreloadFace[]; originals: string[]; sealed?: string[] };
export type PackedArtwork = {
  faces: Map<string, PreloadFace>;
  images: Map<string, Asset>;
  byAsset: Map<string, Asset>;
  pending: Map<string, Promise<void>>;
  prioritize?: (key: string) => void;
};
export type ImagePayload = ArtworkPixels & {
  asset?: string; card?: ArtworkFace; frame?: ArtworkFrameSpec; crop?: ArtworkCrop; missing?: boolean;
};
export type ReadScope = {
  path: string;
  active: boolean;
  epoch: number;
  revision: number;
  viewer: string;
  tabletop: boolean;
  stream: number;
  visibleFaces: ReadonlyMap<string, VisibleFace>;
  previousPrint: (reference: string, width: ArtworkPreviewWidth) => Asset | null | undefined;
  ownerRevision?: string;
  publicVersion?: string;
  savedVersion?: string;
  approvedSeats: readonly string[];
  checkingStatus: boolean;
  manifestReady: boolean;
  packed: (face: VisibleFace) => Asset | undefined;
  loaded: (identity: string, cacheKey: string, width?: ArtworkPreviewWidth) => Asset | undefined;
  load: (reference: string, face: VisibleFace, identity: string, cacheKey: string,
    version: string, width?: ArtworkPreviewWidth) => Promise<PrintRead>;
  update: (status: Status) => void;
};

export type BoardPrint = Pick<Asset, "asset" | "src"> & { pending?: false }
  | { pending: true; withheld?: true; asset?: never; src?: never };

export const NO_ARTWORK: Status = { active: false, epoch: 0 };
export const NO_BOARD_ARTWORK = new Map<string, BoardPrint>();

export function sameArtworkStatus(current: Status, incoming: Status) {
  const before = current.approved_seats ?? [];
  const after = incoming.approved_seats ?? [];
  return current.active === incoming.active && current.epoch === incoming.epoch
    && current.owner_revision === incoming.owner_revision && current.public_version === incoming.public_version
    && current.saved_version === incoming.saved_version
    && before.length === after.length && before.every((seat, index) => seat === after[index]);
}

export function preloadKey(seat: string, oracle: string, face: number, token?: string) {
  return JSON.stringify([seat, token ?? oracle.slice(0, 8), face]);
}

export function previewAsset(image: ImagePayload, asset?: string, width: ArtworkPreviewWidth = 488): Asset | null {
  const src = image.webp ? "data:image/webp;base64," + image.webp : undefined;
  const identity = image.asset ?? asset;
  return src && identity && image.card
    ? { width, asset: identity, src, card: { ...image.card, crop: image.crop }, frame: image.frame } : null;
}

export const keyFor = (face: PreloadFace) => JSON.stringify([face.path, face.asset, face.preview_width ?? 488]);

export function artworkIdentity(scope: ReadScope, reference: string, face: VisibleFace, width: ArtworkPreviewWidth = 488) {
  const cacheKey = JSON.stringify([
    scope.path, scope.viewer, face.seat, face.token ? [face.seat, face.token] : reference, face.face, face.oracle, face.printing, !!face.fromPack, !!face.publicTop, !!face.ownHand, width,
  ]);
  return { cacheKey, identity: scope.active
    ? JSON.stringify([cacheKey, scope.stream, face.exposure, scope.epoch, scope.savedVersion, scope.publicVersion]) : "" };
}

export function canHavePrint(scope: ReadScope, face: VisibleFace) {
  return scope.checkingStatus || (scope.active && (scope.approvedSeats.includes(face.seat)
    || (Boolean(scope.publicVersion) && !face.ownHand && (!face.fromPack || face.publicTop))));
}

export function readyToRead(scope: ReadScope, face: VisibleFace) {
  // Public reveals from a different seat cannot use the viewer's private
  // pack. Start their authorized read even if that manifest is still in flight.
  return scope.manifestReady || (scope.viewer !== "pilot:" + face.seat && (!face.fromPack || face.publicTop));
}
