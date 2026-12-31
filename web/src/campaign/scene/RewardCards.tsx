import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, type MutableRefObject } from "react";
import { AdditiveBlending, Group, Mesh, MeshBasicMaterial, PlaneGeometry } from "three";
import { createCardSlab } from "../../tabletop/scene/boardCanvas/geometry";
import type { CampaignPack } from "../presentation";
import { cardPrint, sleeve } from "./packTextures";
import { dealPose, ease } from "./packMotion";
import { printFinish } from "./printFinish";
import { surround } from "./Halo";

export function RewardCards({ pack, progress, packWidth }: {
  pack: CampaignPack;
  progress: MutableRefObject<number>;
  packWidth: number;
}) {
  const { invalidate, size, gl } = useThree();
  const models = useRef<Array<Group | null>>([]);
  const shadows = useRef<Array<Mesh | null>>([]);
  const border = useRef<MeshBasicMaterial>(null);
  const common = useMemo(() => ({
    slab: createCardSlab(["#a69777","#c4b69a","#152232","#152232","#a69777","#b9a377"]),
    body: new MeshBasicMaterial({ vertexColors:true }),
    face: new PlaneGeometry(.995, 88 / 63),
    back: sleeve(),
    shadow: surround(false),
    aureole: surround(true),
  }), []);
  // A parent rendering a fresh DTO for the same receipt need not rebuild the prints.
  const prints = useMemo(() => pack.cards.map(card => ({ ...cardPrint(card), finish: printFinish() })), [pack.id]);
  useEffect(() => () => {
    common.slab.dispose(); common.face.dispose(); common.body.dispose(); common.back.dispose();
    common.shadow.dispose(); common.aureole.dispose();
  }, [common]);
  useEffect(() => {
    // Upload decoded faces while the wrapper is still closed. No full-size uploads at the flip.
    const stops = prints.map(print => print.load(() => {
      if (gl.getContext().isContextLost()) return;
      gl.initTexture(print.map);
      invalidate();
    }));
    return () => {
      stops.forEach(stop => stop());
      prints.forEach(print => print.map.dispose());
    };
  }, [prints, invalidate, gl]);
  const featured = pack.cards.findIndex(card => card.signature);
  const highlight = featured < 0 && pack.boss ? Math.floor(prints.length / 2) : featured;
  const compact = size.width < 620;
  const target = Math.min(size.width * (compact ? .249 : .174), size.height * (compact ? .27 : .527)) / packWidth;

  useFrame(() => {
    const t = progress.current;
    const spotlight = highlight < 0 ? 0 : ease(t,.626,.738)*(1-ease(t,.775,.91));
    for (const [i, model] of models.current.entries()) {
      if (!model) continue;
      const pose = dealPose(t,i,prints.length,highlight,compact);
      model.visible = t > .15 && (i === prints.length - 1 || t > .366);
      if (border.current && i === highlight) border.current.opacity = pose.hero * .94;
      const scale = (.88 + (target - .88) * pose.fan) * pose.scale;
      model.scale.setScalar(scale);
      model.position.set(pose.x * target, -pose.y * target, pose.lift + pose.stack);
      model.rotation.set(pose.tilt, pose.flip, pose.angle, "ZXY");
      const shade = shadows.current[i];
      if (shade) {
        shade.visible = t > .4;
        shade.position.set(model.position.x + .011, model.position.y - .041 - .053*pose.lift,-.12);
        shade.rotation.z = pose.angle;
        shade.scale.set(scale*1.35,scale*1.255,1);
        (shade.material as MeshBasicMaterial).opacity = ease(t,.36,.54) * (.68 - .18*pose.lift);
      }
      const { finish } = prints[i];
      finish.shine.value = (i===highlight ? ease(t,.642,.823) : ease(t,.6,.764)) * 2.24 - .84;
      finish.exposure.value = i === highlight ? 1 : 1 - spotlight*(pack.boss ? .63 : .38);
    }
  });
  return prints.map((print,i) => <group key={i}>
    <mesh geometry={common.face} ref={node => { shadows.current[i] = node; }} renderOrder={-2}>
      <meshBasicMaterial map={common.shadow} transparent depthWrite={false} />
    </mesh>
    <group ref={node => { models.current[i] = node; }}>
      {i === highlight && <mesh geometry={common.face} position-z={-.014} scale={[1.355,1.269,1]}>
        <meshBasicMaterial map={common.aureole} ref={border} transparent opacity={0} depthWrite={false}
          blending={AdditiveBlending} toneMapped={false} />
      </mesh>}
      <mesh geometry={common.slab} material={common.body} scale={[1,.007,88/63]} rotation-x={Math.PI / 2}
        renderOrder={1} dispose={null} />
      <mesh geometry={common.face} position-z={.005}>
        <meshBasicMaterial map={print.map} toneMapped={false} onBeforeCompile={print.finish.compile} />
      </mesh>
      <mesh geometry={common.face} rotation-y={Math.PI} position-z={-.005}>
        <meshBasicMaterial map={common.back} toneMapped={false} />
      </mesh>
    </group>
  </group>);
}
