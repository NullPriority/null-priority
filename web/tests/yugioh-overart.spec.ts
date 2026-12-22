import { readFile, writeFile } from "node:fs/promises";
import { expect, test, type Page } from "@playwright/test";
import { chooseManaOutline } from "../src/overartFinish";

test("adapts the shared mana outline to light, dark, and mixed artwork", () => {
  const light = chooseManaOutline([[242, 224, 186], [212, 196, 170], [230, 215, 187]]);
  const dark = chooseManaOutline([[26, 11, 53], [56, 26, 71], [36, 16, 65]]);
  const mixed = chooseManaOutline([[20, 15, 28], [29, 16, 37], [228, 219, 205], [252, 243, 221]]);
  expect(Math.max(...light)).toBeLessThan(50);
  expect(Math.min(...dark)).toBeGreaterThan(205);
  expect(mixed).toEqual(chooseManaOutline([[252, 243, 221], [29, 16, 37], [20, 15, 28], [228, 219, 205]]));
  expect(Math.max(...mixed) - Math.min(...mixed)).toBeLessThan(15);
});

test("@browser-lifecycle clips the underprint and applies one uniform paper layer", async ({ page }) => {
  await page.goto("/");
  const result = await page.evaluate(async () => {
    const letteringPath = "/src/cardLettering.ts";
    const geometryPath = "/src/overartGeometry.ts";
    const { composeTransparentCard } = await import(letteringPath);
    const { defaultOverartLettering } = await import(geometryPath);
    const makePlate = async (color: string) => {
      const canvas = document.createElement("canvas");
      canvas.width = 300;
      canvas.height = 420;
      const ctx = canvas.getContext("2d")!;
      ctx.fillStyle = color;
      ctx.fillRect(0, 0, 300, 420);
      const png = await new Promise<Blob>(resolve => canvas.toBlob(blob => resolve(blob!)));
      return new File([png], "plate.png", { type: "image/png" });
    };
    const face = { name: "Layer proof", mana_cost: "", type_line: "Artifact", oracle_text: "" };
    const layers = await composeTransparentCard(
      await makePlate("#ddd"), undefined, face, face.name, 12, undefined, defaultOverartLettering,
      0, undefined, await makePlate("#008"),
    );
    const alphaAt = async (label: string, x: number, y: number) => {
      const image = new Image();
      image.src = layers.layers.find((layer: { label: string }) => layer.label === label).png;
      await image.decode();
      const canvas = document.createElement("canvas");
      canvas.width = 300;
      canvas.height = 420;
      const ctx = canvas.getContext("2d")!;
      ctx.drawImage(image, 0, 0);
      return ctx.getImageData(x, y, 1, 1).data[3];
    };
    return {
      outside: await alphaAt("Rules underprint", 150, 180),
      subject: await alphaAt("Rules underprint", 150, 350),
      paper: [await alphaAt("Rules paper", 120, 350), await alphaAt("Rules paper", 190, 370)],
    };
  });
  expect(result).toEqual({ outside: 0, subject: 255, paper: [214, 214] });
});

async function readOwned(page: Page, url: string) {
  return page.evaluate(async path => {
    const response = await fetch(path, {
      headers: { "X-Commander-Tab": sessionStorage.getItem("commander-browser-tab") ?? "" },
    });
    if (!response.ok) throw new Error("Artwork request failed: " + response.status);
    return response.json();
  }, url);
}

test("extends the selected Yu-Gi-Oh! source and applies the pinned MTG face", async ({ page }, info) => {
  const canonical = process.env.QUORUNE_OVERART_MTG_FACE ?? "Metallic Mimic";
  const title = process.env.QUORUNE_OVERART_DISPLAY_NAME ?? "Cyber Dragon";
  const sourceFormat = process.env.QUORUNE_OVERART_SOURCE_FORMAT ?? "printing";
  const assetName = title + " as " + canonical;
  const deckName = "Yu-Gi-Oh! overart proof";
  const sourceFile = process.env.QUORUNE_OVERART_PROOF_SOURCE;
  const blankFile = process.env.QUORUNE_OVERART_PROOF_BLANK;
  const extendedFile = process.env.QUORUNE_OVERART_PROOF_EXTENDED;
  await page.route("**/api/v1/cards/*/image?*", route => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Overart reviewer");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByLabel("Deck name", { exact: true }).fill(deckName);
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
  const leader = sourceFile ? "The First Sliver" : "Yargle and Multani";
  await workspace.getByLabel("Deck text or Null Priority JSON").fill(
    "Commander:\n1 " + leader + "\nMainboard:\n1 " + canonical + "\n98 Swamp",
  );
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  await page.getByRole("button", { name: "Save as public", exact: true }).click();
  const openArtwork = workspace.getByRole("button", { name: "Artwork for " + canonical, exact: true });
  await expect(openArtwork).toBeVisible();
  const saved = (await readOwned(page, "/api/v1/me/decks")).decks.find((deck: { name: string }) => deck.name === deckName);
  const base = "/api/v1/me/decks/" + saved.id + "/artwork";
  const initial = await readOwned(page, base);
  const oracle = initial.cards.find((row: { name: string }) => row.name === canonical).oracle;
  const { card } = await readOwned(page, base + "/faces/" + oracle + "/0");
  const fixture = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 480;
    canvas.height = 672;
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = "#b8653d";
    ctx.fillRect(0, 0, 480, 672);
    ctx.fillStyle = "#f1b281";
    ctx.fillRect(35, 50, 410, 4);
    ctx.fillStyle = "#cf894f";
    ctx.fillRect(35, 54, 410, 44);
    ctx.fillStyle = "#69351d";
    ctx.fillRect(35, 98, 410, 5);
    ctx.fillStyle = "#222b3b";
    ctx.fillRect(45, 124, 390, 370);
    ctx.fillStyle = "#faf0d7";
    ctx.fillRect(35, 502, 410, 120);
    ctx.fillStyle = "#392514";
    ctx.fillRect(47, 574, 386, 2);
    return canvas.toDataURL().split(",")[1];
  });
  const blankPng = blankFile ? (await readFile(blankFile)).toString("base64") : fixture;
  const extendedPng = extendedFile ? (await readFile(extendedFile)).toString("base64") : fixture;
  const blank = "3".repeat(32);
  const extended = "4".repeat(32);
  const reviewed = "5".repeat(32);
  const hash = "b".repeat(64);
  const direction = "Bring the coils in front of the copper frame.";
  let imported: { id: string; hash: string } | undefined;
  let generated: { id: string; expanded: boolean }[] = [];
  let lettering: { png: string; lettering_rows: { title_top: number; title_left: number; title_right: number;
    subtitle_left: number; rules_top: number } } | undefined;
  await page.route(url => url.pathname.startsWith(base), async route => {
    const request = route.request();
    const suffix = new URL(request.url()).pathname.slice(base.length);
    if (!suffix) {
      const response = await route.fetch();
      const body = await response.json();
      return route.fulfill({ response, json: {
        ...body, overart_editing_available: true, full_card_verification_available: true, generation_provider: "codex",
        candidates: [...generated.map(({ id, expanded }) => ({ id, oracle, face: 0, origin: "feedback", status: "ready",
          kind: "illustration", overart_blank: true, overart_bleed: expanded, display_name: title, attempt: 1, approved: false })),
          ...(lettering ? [{ id: reviewed, oracle, face: 0, origin: "import", status: "ready",
            kind: "full_card", display_name: title, attempt: 1, approved: false }] : []), ...body.candidates],
      } });
    }
    if (suffix === "/candidates/import" && request.method() === "POST") {
      const upload = request.postDataJSON();
      if (upload.kind === "full_card") {
        expect(upload).toMatchObject({ oracle, face: 0, display_name: title, lettered_from: extended,
          lettering_rows: { title_top: expect.any(Number), title_left: expect.any(Number), title_right: expect.any(Number),
            subtitle_left: expect.any(Number), subtitle_center: expect.any(Number), type_top: expect.any(Number), rules_top: expect.any(Number) } });
        lettering = upload;
        if (extendedFile) await writeFile(info.outputPath("lettering-proof.json"), JSON.stringify(upload.lettering_rows));
        return route.fulfill({ status: 201, json: { candidate: reviewed } });
      }
      expect(upload).toMatchObject({ oracle, face: 0, kind: "illustration", display_name: title, overart_source: sourceFormat });
      const response = await route.fetch();
      const result = await response.json();
      expect(response.status()).toBe(201);
      imported = { id: result.candidate, hash: "" };
      return route.fulfill({ response, json: result });
    }
    if (imported && suffix === "/candidates/" + imported.id + "/image") {
      const response = await route.fetch();
      const result = await response.json();
      imported.hash = result.image_sha256;
      return route.fulfill({ response, json: result });
    }
    if (suffix === "/candidates/feedback") {
      const body = request.postDataJSON();
      expect(body).toMatchObject(body.overart_bleed ? {
        deck_revision: initial.deck_revision, oracle, face: 0, candidate: blank, image_sha256: hash,
        kind: "illustration", layout: "yugioh_overart_blank", overart_source: "blank", overart_bleed: true,
      } : {
        deck_revision: initial.deck_revision, oracle, face: 0, candidate: imported?.id, image_sha256: imported?.hash,
        kind: "illustration", layout: "yugioh_overart_blank", overart_source: sourceFormat, display_name: title, feedback: direction,
      });
      const candidate = body.overart_bleed ? extended : blank;
      generated = [{ id: candidate, expanded: Boolean(body.overart_bleed) }, ...generated];
      return route.fulfill({ status: 202, json: { candidate, status: "pending" } });
    }
    if (suffix === "/candidates/" + blank + "/status") return route.fulfill({ json: { status: "ready" } });
    if (suffix === "/candidates/" + blank + "/image") {
      return route.fulfill({ json: { png: blankPng, image_sha256: hash, card: { ...card, display_name: title } } });
    }
    if (suffix === "/candidates/" + extended + "/status") return route.fulfill({ json: { status: "ready" } });
    if (suffix === "/candidates/" + extended + "/image") {
      return route.fulfill({ json: { png: extendedPng, image_sha256: "c".repeat(64), card: { ...card, display_name: title } } });
    }
    if (lettering && suffix === "/candidates/" + reviewed + "/image") {
      return route.fulfill({ json: { png: lettering.png, image_sha256: "d".repeat(64),
        card: { ...card, display_name: title, artwork_kind: "full_card" } } });
    }
    return route.continue();
  });

  await openArtwork.click();
  const panel = page.getByTestId("deck-artwork");
  await panel.getByRole("button", { name: "Edit & publish", exact: true }).click();
  await panel.getByLabel("Alternate display name (optional)", { exact: true }).fill(title);
  await panel.getByLabel("Image format", { exact: true }).selectOption("yugioh_overart");
  await expect(panel.getByLabel("Yu-Gi-Oh! source format", { exact: true })).toHaveValue("cropped");
  const artworkInput = panel.getByLabel("YGOPRODeck artwork ID or crop URL (optional)", { exact: true });
  await artworkInput.fill("https://images.ygoprodeck.com/images/cards_cropped/43586926.jpg");
  await expect(panel.getByRole("link", { name: "Open cropped artwork", exact: true })).toHaveAttribute(
    "href", "https://images.ygoprodeck.com/images/cards_cropped/43586926.jpg");
  await panel.getByLabel("Yu-Gi-Oh! source format", { exact: true }).selectOption(sourceFormat);
  await panel.getByLabel("Yu-Gi-Oh! source image", { exact: true }).setInputFiles(sourceFile ?? {
    name: "source.png", mimeType: "image/png", buffer: Buffer.from(fixture, "base64"),
  });
  await panel.getByRole("button", { name: "Import Yu-Gi-Oh! source", exact: true }).click();
  await expect(panel.getByRole("img", { name: "Selected Yu-Gi-Oh! source image" })).toBeVisible();
  await panel.getByText("Print, lettering and restoration tools", { exact: true }).click();
  await panel.getByLabel("What should extend beyond the art window? (optional)", { exact: true }).fill(direction);
  await panel.getByRole("button", { name: "Extend artwork into a blank with Codex", exact: true }).click();
  const blankPreview = panel.getByRole("img", { name: "Text-free overart blank", exact: true });
  await expect(blankPreview).toBeVisible();
  await expect(panel.getByRole("link", { name: "Download text-free blank PNG", exact: true })).toBeVisible();
  await expect(panel.getByRole("button", { name: "Approve for face", exact: true })).toHaveCount(0);
  await panel.getByText("Refine the overart blank", { exact: true }).click();
  await panel.getByRole("button", { name: "Extend artwork 10% beyond trim", exact: true }).click();
  await expect(panel.getByText(/Extended overart blank · Ready for review/)).toBeVisible();
  if (extendedFile) {
    const fit = panel.getByText("Fit lettering to the blank", { exact: true });
    await fit.click();
    if (process.env.QUORUNE_OVERART_TITLE_CENTER) await panel.getByLabel("Title center (% from top)", { exact: true }).fill(process.env.QUORUNE_OVERART_TITLE_CENTER);
    if (process.env.QUORUNE_OVERART_MANA_RIGHT) await panel.getByLabel("Mana right (% from left)", { exact: true }).fill(process.env.QUORUNE_OVERART_MANA_RIGHT);
    if (process.env.QUORUNE_OVERART_MANA_ROW) await panel.getByLabel("Mana center (% from top)", { exact: true }).fill(process.env.QUORUNE_OVERART_MANA_ROW);
    if (process.env.QUORUNE_OVERART_SUBTITLE_ROW) await panel.getByLabel("MTG subtitle row (% from top)", { exact: true }).fill(process.env.QUORUNE_OVERART_SUBTITLE_ROW);
    if (process.env.QUORUNE_OVERART_SUBTITLE_LEFT) await panel.getByLabel("MTG subtitle left (% from left)", { exact: true }).fill(process.env.QUORUNE_OVERART_SUBTITLE_LEFT);
    if (process.env.QUORUNE_OVERART_RULES_LEFT) await panel.getByLabel("Rules left (% from left)", { exact: true }).fill(process.env.QUORUNE_OVERART_RULES_LEFT);
    if (process.env.QUORUNE_OVERART_TYPE_TOP) await panel.getByLabel("Type line top (% from top)", { exact: true }).fill(process.env.QUORUNE_OVERART_TYPE_TOP);
    console.log("Lettering fit", await panel.getByLabel("MTG subtitle row (% from top)", { exact: true }).inputValue(),
      ...await Promise.all(["Title center (% from top)", "Type line top (% from top)", "Rules left (% from left)", "Stats divider (% from top)"]
        .map(label => panel.getByLabel(label, { exact: true }).inputValue())));
  } else {
    const sourcePicture = await page.evaluate(() => {
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = 260;
      const ctx = canvas.getContext("2d")!;
      ctx.fillStyle = "#7464a7";
      ctx.fillRect(0, 0, 260, 260);
      return canvas.toDataURL().split(",")[1];
    });
    await panel.getByText("Preserve the original picture", { exact: true }).click();
    await panel.getByLabel("Original cropped illustration", { exact: true }).setInputFiles({
      name: "source-picture.png", mimeType: "image/png", buffer: Buffer.from(sourcePicture, "base64"),
    });
  }
  await panel.getByRole("button", { name: "Apply " + canonical, exact: true }).click();
  const composite = panel.getByRole("img", { name: "Card assembled from separate artwork and lettering layers", exact: true });
  await expect(composite).toBeVisible();
  const expanded = panel.getByRole("img", { name: "Overart extending outside the print trim", exact: true });
  await expect(expanded).toBeVisible();
  if (!extendedFile) await expect(panel.getByRole("link", { name: "Original picture PNG", exact: true })).toBeVisible();
  const trimmedPng = Buffer.from((await composite.getAttribute("src"))!.split(",")[1], "base64");
  const outpainted = Buffer.from((await expanded.getAttribute("src"))!.split(",")[1], "base64");
  expect(trimmedPng.readUInt32BE(16) * 88).toBe(trimmedPng.readUInt32BE(20) * 63);
  const extentScale = Math.sqrt(outpainted.readUInt32BE(16) * outpainted.readUInt32BE(20)
    / (trimmedPng.readUInt32BE(16) * trimmedPng.readUInt32BE(20)));
  expect(extentScale).toBeCloseTo(1.10, 2);
  for (const label of ["Artwork backing", "Title", "Subtitle", "Mana cost", "Type", "Rules", "Printed stats"]) {
    const link = panel.getByRole("link", { name: label + " PNG", exact: true });
    await expect(link).toHaveAttribute("href", /^data:image\/png;base64,/);
    if (blankFile) await writeFile(info.outputPath(label + ".png"), Buffer.from((await link.getAttribute("href"))!.split(",")[1], "base64"));
  }
  if (blankFile) {
    await writeFile(info.outputPath(assetName + ".png"), trimmedPng);
    await writeFile(info.outputPath(assetName + " - expanded.png"), outpainted);
    const [print] = await Promise.all([page.waitForEvent("download"),
      panel.getByRole("button", { name: "Download 609.6 ppi print proof", exact: true }).click()]);
    await print.saveAs(info.outputPath(assetName + " - 609.6ppi.png"));
  }
  const links = await Promise.all(["Title", "Subtitle", "Mana cost", "Type", "Rules", "Printed stats"].map(label =>
    panel.getByRole("link", { name: label + " PNG", exact: true }).getAttribute("href")));
  const pipCount = (String(card.mana_cost).match(/\{[^{}]+\}/g) ?? []).length;
  const marks = await page.evaluate(async ({ urls, count }) => Promise.all(urls.map(async (url, index) => {
    const image = new Image();
    image.src = url!;
    await image.decode();
    const canvas = document.createElement("canvas");
    canvas.width = image.width; canvas.height = image.height;
    const ctx = canvas.getContext("2d")!;
    ctx.drawImage(image, 0, 0);
    const { data } = ctx.getImageData(0, 0, canvas.width, canvas.height);
    let left = canvas.width, right = 0, top = canvas.height, bottom = 0, dark = 0;
    for (let i = 0; i < data.length; i += 4) {
      if (data[i + 3] < 128) continue;
      const x = i / 4 % canvas.width, y = Math.floor(i / 4 / canvas.width);
      left = Math.min(left, x); right = Math.max(right, x); top = Math.min(top, y); bottom = Math.max(bottom, y);
      if (data[i] < 38 && data[i + 1] < 30 && data[i + 2] < 23) dark++;
    }
    const rimColors: string[] = [];
    if (index === 2 && count) {
      const step = Math.min(.048, .27 / count) * canvas.width;
      const size = step * .78;
      const centerY = (top + bottom) / 2;
      const lastCenter = right + .5 - .565 * size;
      for (let pip = 0; pip < count; pip++) {
        const x = lastCenter - (count - 1 - pip) * step;
        const color = new Map<string, number>();
        for (let sy = Math.floor(centerY - size * .6); sy < centerY; sy++) {
          for (let sx = Math.floor(x - size * .5); sx <= Math.ceil(x + size * .5); sx++) {
            const radius = Math.hypot(sx - x, sy - centerY) / size;
            const p = (sy * canvas.width + sx) * 4;
            if (radius < .51 || radius > .555 || data[p + 3] < 245) continue;
            const key = data.slice(p, p + 3).join(",");
            color.set(key, (color.get(key) ?? 0) + 1);
          }
        }
        rimColors.push([...color.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] ?? "");
      }
    }
    return { left: left / canvas.width, centerY: (top + bottom + 1) / (2 * canvas.height),
      top: top / canvas.height, bottom: (bottom + 1) / canvas.height, right: (right + 1) / canvas.width, dark, rimColors };
  })), { urls: links, count: pipCount });
  expect(marks[0].left).toBeCloseTo(.07, 2);
  if (!process.env.QUORUNE_OVERART_SUBTITLE_LEFT) expect(marks[1].left).toBeCloseTo(marks[0].left, 2);
  if (!extendedFile) {
    expect(marks[0].centerY).toBeCloseTo(.074, 2);
    expect(marks[1].top).toBeGreaterThan(.115);
    expect(marks[1].bottom).toBeLessThan(.152);
    expect(marks[5].top).toBeGreaterThan(.925);
  }
  if (!process.env.QUORUNE_OVERART_MANA_RIGHT) expect(marks[2].right).toBeCloseTo(.93, 2);
  expect(marks[2].dark).toBeGreaterThan(pipCount);
  expect(marks[2].rimColors).toHaveLength(pipCount);
  expect(marks[2].rimColors[0]).not.toBe("");
  expect(new Set(marks[2].rimColors).size).toBe(1);
  expect(marks[3].left).toBeCloseTo(marks[4].left, 2);
  expect(marks[4].top - marks[3].bottom).toBeGreaterThan(0);
  expect(marks[4].top - marks[3].bottom).toBeLessThan(.012);
  await panel.getByRole("button", { name: "Import for MTG text verification", exact: true }).click();
  await expect(panel.getByRole("img", { name: "Complete card for " + title + " (" + canonical + ")" })).toBeVisible();
  if (!process.env.QUORUNE_OVERART_SUBTITLE_LEFT) expect(lettering!.lettering_rows.subtitle_left).toBeCloseTo(7, 1);
});
