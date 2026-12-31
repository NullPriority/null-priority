export const pitch = 27 * Math.PI / 180;
export const fieldOfView = 27;
export const slabHeight = 4;
export const faceHeight = slabHeight + 0.2;
export const guideHeight = .02;
export const narrowLaneWidth = 108;

export type Point = Readonly<{ x: number; y: number }>;
export type Size = Readonly<{ width: number; height: number }>;
export type Rect = Point & Size;

export type Vector = [number, number, number];

export function screenToWorld(point: Point, size: Size, y: number): Vector {
  return [point.x - size.width / 2, y, (point.y - size.height / 2 + y * Math.sin(pitch)) / Math.cos(pitch)];
}

export function worldToScreen([x, y, z]: Vector, size: Size): Point {
  return {
    x: x + size.width / 2,
    y: size.height / 2 + z * Math.cos(pitch) - y * Math.sin(pitch),
  };
}

export function rectCenter(rect: Rect): Point {
  return { x: rect.x + rect.width / 2, y: rect.y + rect.height / 2 };
}

export function perspectiveDistance(height: number) {
  return height / (2 * Math.tan(fieldOfView * Math.PI / 360));
}

export function perspectivePoint(point: Point, size: Size, height: number): Point {
  const distance = perspectiveDistance(size.height);
  const [, y, z] = screenToWorld(point, size, height);
  const scale = distance / (distance - y * Math.cos(pitch) - z * Math.sin(pitch));
  return {
    x: size.width / 2 + (point.x - size.width / 2) * scale,
    y: size.height / 2 + (point.y - size.height / 2) * scale,
  };
}

export function unprojectPoint(point: Point, size: Size, height: number): Point {
  const distance = perspectiveDistance(size.height);
  const dy = point.y - size.height / 2;
  const depth = dy * (distance - height / Math.cos(pitch)) / (distance + dy * Math.tan(pitch));
  const scale = 1 + dy * Math.tan(pitch) / distance;
  return {
    x: size.width / 2 + (point.x - size.width / 2) * (distance - height / Math.cos(pitch)) / (distance * scale),
    y: size.height / 2 + depth,
  };
}

export function perspectiveBounds(rect: Rect, size: Size, height: number): Rect {
  const project = (point: Point) => perspectivePoint(point, size, height);
  const points = [
    project(rect),
    project({ x: rect.x + rect.width, y: rect.y }),
    project({ x: rect.x, y: rect.y + rect.height }),
    project({ x: rect.x + rect.width, y: rect.y + rect.height }),
  ];
  const x = Math.min(...points.map(point => point.x));
  const y = Math.min(...points.map(point => point.y));
  return { x, y, width: Math.max(...points.map(point => point.x)) - x, height: Math.max(...points.map(point => point.y)) - y };
}

export function tableSurface(size: Size, perspective = true): Rect {
  const outer = { x: -12, y: -12, width: size.width + 24, height: size.height + 24 };
  if (!perspective) return outer;
  // The far side needs more world-space width to cover the same screen pixels.
  const far = unprojectPoint(outer, size, 0);
  const near = unprojectPoint({ x: outer.x, y: outer.y + outer.height }, size, 0);
  return { x: far.x, y: far.y, width: size.width - 2 * far.x, height: near.y - far.y };
}

export function laneLabelHeight(own: boolean, width: number) {
  return width < narrowLaneWidth ? 47 : own ? 22 : 24;
}

/** Leave the two raised banks outside the playable rectangle at every zoom. */
export function mapPlayWidth(size: Size, ultrawide: boolean, landscaped: boolean) {
  const width = landscaped && size.width >= 700 ? size.width * .85 : size.width;
  return ultrawide ? Math.min(2100, width) : width;
}
