import { expect, test } from "@playwright/test";

test("guided bug report shows exactly the player text and excludes private link contents", async ({ page }, info) => {
  const guest = { guest_id: "a".repeat(32), display_name: "A private player", expires_at: "2099-01-01" };
  const secret = "not-a-real-invite-123456";
  const attempts: {description:string; context: Record<string,unknown>}[] = [];
  await page.route("**/api/v1/**", route => {
    const reply = (json: object) => route.fulfill({json});
    switch (new URL(route.request().url()).pathname) {
      case "/api/v1/me": return reply({guest});
      case "/api/v1/me/presence": return reply({invites:[],available:true});
      case "/api/v1/system": return reply({card_data:{ready:true}});
      case "/api/v1/me/table-preferences": return reply({guest_id:guest.guest_id,preferences:{},colors:null});
      case "/api/v1/bug-reports":
        attempts.push(route.request().postDataJSON());
        return reply({status:"queued"});
      default: return route.fulfill({status:404,json:{}});
    }
  });
  await page.setViewportSize({width:390,height:844});
  await page.goto("/tabletop#/invite/" + secret);
  await page.getByLabel("Account and tools").click();
  await page.getByRole("button", {name:"Report a bug"}).click();
  const form = page.getByRole("dialog", {name:"Report a bug"});
  await form.getByLabel("Title").fill("Invitation does not open");
  await form.getByLabel("What happened").fill("The join button did nothing.");
  await form.getByLabel("Steps to reproduce").fill("Open an invitation and click Join.");
  await form.getByLabel("Expected result").fill("I expected to enter the table.");
  await form.getByLabel("How often?").selectOption("Sometimes");
  const disclosure = form.getByText("Preview public report");
  expect(await disclosure.evaluate(el => el.clientWidth)).toBeGreaterThan(200);
  await disclosure.click();
  const preview = form.locator("details");
  await expect(preview).toContainText("Open an invitation and click Join.");
  await expect(preview).not.toContainText(secret);
  await form.getByRole("button",{name:"Freeform"}).click();
  await expect(preview).toHaveAttribute("open", "");
  await expect(preview).not.toContainText("Open an invitation and click Join.");
  await form.getByRole("button",{name:"Guided"}).click();
  await expect(form.getByLabel("Expected result")).toHaveValue("I expected to enter the table.");
  expect(attempts).toHaveLength(0);
  await expect.poll(()=>form.evaluate(el=>el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0);
  await form.getByText("Preview public report").click();
  await form.evaluate(element => { element.scrollTop = 0; });
  await form.screenshot({path:info.outputPath("guided-report.png")});
  await form.getByRole("button",{name:"Queue report"}).click();
  await expect(form.getByRole("status")).toHaveText("Report queued for publication.");
  expect(attempts).toHaveLength(1);
  expect(attempts[0].description).toContain("Frequency · Sometimes");
  expect(attempts[0].context).toMatchObject({section:"invite",viewport:"phone",display:"tabletop"});
  for (const privateValue of [secret, guest.display_name, guest.guest_id]) expect(JSON.stringify(attempts)).not.toContain(privateValue);
});
