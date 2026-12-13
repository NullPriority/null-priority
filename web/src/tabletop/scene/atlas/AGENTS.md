---
title: "Meridian map direction"
status: "current"
authoritative_source: "visual design and rendering constraints for the Meridian tabletop worlds"
verified: "2026-12-13"
audience: "artists and browser contributors"
maintenance: "hand-maintained"
---

# Meridian map direction · The Twilight Sanctuaries

These instructions cover the tabletop worlds in this directory. Follow the [browser instructions](../../../../AGENTS.md) for the client. The material worker in `../environment.worker.ts`, the public catalog in `../worlds.ts` and the lighting in `../useWorldFloor.ts` share this direction.

## One civilization, many places

Every board is a playable stone or timber worktable at an abandoned high-fantasy observatory. Someone still tends the lights. Show the local climate reclaiming the same hand-built instruments. Aim for a cinematic miniature seen from above, with enough wear to feel old at actual card scale.

- Use the same turned, fluted bronze, thin burnished lips, iron-black recesses and restrained verdigris on each family of fittings. A thick foot, a much finer cage and a pearl of light establish scale. Make one worn or broken edge interrupt a perfect repeat.
- Let the geography change the silhouette. Roots bend into suspended lanterns in the Grove. The storm conductors collect charge between their prongs. A moon pearl rocks in its leaf cup at the waterline. The Reach carries an orrery among the rocks. Forge vents throw cinders. Maple and blossom branches follow the wind.
- Light from a low, cool sky with a warm grazing return. Let one local mineral, living organism or fire give each world its accent. Reserve white for pinpoints and warm gilt for worn edges. Keep black levels open enough to read the ground. The brightest large shapes belong to the cards.
- Model raised props, including lanterns, in real scene geometry with thickness, bevels, a visible support and contact shadow. Build one silhouette in three scales of detail. Use the material worker for pigment and grain. Cut seams, banks and decorative inlays into world-space geometry. Reuse this physical stage at victory and retain its lighting in the reduced-motion view. Use lighting, refraction and modeled particles for atmosphere. Avoid pasted silhouettes, cartoon animals, heavy outlines, saturated flat fills and rows of identical badges.
- Frame two uneven banks around a low-contrast centre. Place detail in clusters with breathing room. Check the pitched camera and the orthographic view. Leave room for wells, lanes, captions, avatars and the hand. When space disappears, omit peripheral detail.

## Choreography and review

Use slow environmental motion with a recognizable physical cause. Give each map a characteristic movement, a restrained response to a public gesture and time to settle. Let the edges continue through spells. Avoid camera motion and action-like flashes. A tabletop effect must never imply a hidden card, a target, or a game result.

Reuse the shared demand clock and existing geometry helpers. Instance repeated props. Keep their meshes out of picking, dispose geometry and materials, and avoid extra shadow lights, full-screen passes and independent render loops. Preserve the composed still for motion-off, reduced motion and hidden tabs. Keep the quiet table clear.

Review a headless render of the live scene at normal size and a crop of the edges. Compare the map to two other climates in the same light. Check a crowded four-seat board, a narrow portrait viewport, reduced motion, an active spell and return to rest. Verify there are no game commands, new input targets, hidden data dependencies or idle draws in reduced motion.
