import { test, expect } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

function loadDemoPasswords() {
  const envPath = path.resolve(process.cwd(), "..", ".env");
  const out = {};
  if (!fs.existsSync(envPath)) return out;
  for (const line of fs.readFileSync(envPath, "utf8").split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#") || !trimmed.includes("=")) continue;
    const idx = trimmed.indexOf("=");
    out[trimmed.slice(0, idx).trim()] = trimmed.slice(idx + 1).trim();
  }
  return out;
}

const envVars = loadDemoPasswords();

test("home screen works on 360px, checks health, and toggles Tamil", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("API and PostGIS database are ready")).toBeVisible();

  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth
  );
  expect(overflow).toBe(false);

  await page.getByRole("button", { name: "தமிழ்" }).click();
  await expect(page.getByText("சேவையகம் மற்றும் தரவுத்தளம் தயாராக உள்ளன")).toBeVisible();
  await page.getByRole("button", { name: "English" }).click();
});

test("public verify unknown token and public report page work without login", async ({ page }) => {
  await page.goto("/verify/nonexistent-token-e2e");
  await expect(page.getByText("UNKNOWN PERMIT")).toBeVisible();

  await page.goto("/report");
  await expect(page.getByText("Not an Emergency Service")).toBeVisible();
  await expect(page.getByRole("button", { name: "Submit Public Report" })).toBeVisible();
});

test("applicant blank fields give clear messages on 360px", async ({ page }) => {
  test.skip(!envVars.DEMO_APPLICANT_PASSWORD, "DEMO_APPLICANT_PASSWORD not in .env");

  await page.goto("/");
  await page.getByLabel("Mobile Number").fill("9000000001");
  await page.getByLabel("Password").fill(envVars.DEMO_APPLICANT_PASSWORD);
  await page.getByRole("button", { name: "Sign In" }).click();

  await expect(page.getByRole("button", { name: "+ New Application" })).toBeVisible();
  await page.getByRole("button", { name: "+ New Application" }).click();
  await page.getByRole("button", { name: "Next" }).click();

  await expect(page.getByText("Village name is required.")).toBeVisible();
  await expect(page.getByText("Survey number is required.")).toBeVisible();
  await expect(page.getByText("Please place a pin on the map or enter valid coordinates.")).toBeVisible();
});

test("admin can open users and placeholder settings screens", async ({ page }) => {
  test.skip(!envVars.DEMO_ADMIN_PASSWORD, "DEMO_ADMIN_PASSWORD not in .env");

  await page.goto("/");
  await page.getByLabel("Mobile Number").fill("9000000005");
  await page.getByLabel("Password").fill(envVars.DEMO_ADMIN_PASSWORD);
  await page.getByRole("button", { name: "Sign In" }).click();

  await page.getByRole("button", { name: "Admin: Users & Settings" }).click();
  await expect(page.getByText("Administration")).toBeVisible();

  await page.getByRole("button", { name: "Placeholder Settings" }).click();
  await expect(page.getByText("permit_validity_days")).toBeVisible();
});
