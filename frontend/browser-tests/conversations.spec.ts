import { expect, test, type Page } from "@playwright/test";

// Synthetic HTTP fixtures exercise the real React UI; no login keys or model calls.
async function fixture(page: Page) {
  const now = "2026-12-29T08:00:00+00:00";
  const summary = (id: string) => ({ conversation_id: id, title: id, revision: 1,
    next_sequence: 2, created_at: now, updated_at: now, last_activity_at: now,
    has_active_turn: false });
  const turn = (id: string) => ({ turn_id: `turn-${id}`, conversation_id: id,
    request_key: id, request_id: id, sequence: 1, mode: "execute", source: "web",
    privacy_policy: "cloud_allowed", user_text: `Question ${id}`, assistant_reply: `Answer ${id}`,
    status: "completed", used_skill: null, operation_ids: [], suggested_tasks: ["Review CV"],
    suggested_reminders: [], approval_id: null, approval_revision: null,
    created_at: now, updated_at: now });
  const state = {
    ids: ["recent", "older"], enabled: true, newCount: 0, savedKeys: new Set<string>(),
    saves: 0, streams: 0, polls: 0, delayOlder: false, delayStream: false,
    releaseOlder: () => {}, releaseStream: () => {}, olderWaiting: false, streamWaiting: false,
  };
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    const method = route.request().method();
    const json = (body: unknown, status = 200) => route.fulfill({ status, json: body });
    if (path === "/api/meta") return json({ model_name: "synthetic", privacy_policy: "local_only", voice_configured: false, speech_configured: false });
    if (path === "/api/models") return json({ active: { model_name: "synthetic", provider_id: "fake" }, providers: [] });
    if (path === "/api/profile") return json({ state: "skipped", confirmed: null });
    if (path === "/api/conversations/settings") {
      if (method === "PUT") state.enabled = route.request().postDataJSON().persistence_enabled;
      return json({ persistence_enabled: state.enabled, retention_days: 10, retained_separately: [] });
    }
    if (path === "/api/conversations") {
      if (method === "POST") {
        const id = `new-${++state.newCount}`;
        state.ids.unshift(id);
        return json(summary(id), 201);
      }
      return json({ conversations: state.ids.map(summary), next_cursor: null, retention_days: 10 });
    }
    if (path.startsWith("/api/conversations/")) {
      const id = path.split("/").at(-1)!;
      if (method === "DELETE") {
        state.ids = state.ids.filter((item) => item !== id);
        return json({ deleted: true, retained_separately: [] });
      }
      if (id === "older" && state.delayOlder) await new Promise<void>((resolve) => { state.olderWaiting = true; state.releaseOlder = resolve; });
      return json({ conversation: summary(id), turns: [turn(id)], next_before_sequence: null });
    }
    if (path === "/api/requests/stream") {
      state.streams++;
      const body = route.request().postDataJSON();
      if (state.delayStream) await new Promise<void>((resolve) => { state.streamWaiting = true; state.releaseStream = resolve; });
      const response = { request_id: "synthetic-reply", turn_id: "reply-turn", conversation_id: body.conversation_id,
        result: { reply: "Late resume reply", status: "completed", proposals: [], receipts: [] },
        suggested_tasks: [], suggested_reminders: [], replayed: false };
      return route.fulfill({ contentType: "text/event-stream", body: `event: done\ndata: ${JSON.stringify({ type: "done", payload_json: JSON.stringify(response) })}\n\n` });
    }
    if (path === "/api/tasks") {
      if (method === "POST") {
        const key = route.request().postDataJSON().request_key;
        const replayed = state.savedKeys.has(key);
        if (!replayed) { state.savedKeys.add(key); state.saves++; }
        return json({ status: "verified", task_id: "saved-task", operation_id: "saved-op", replayed });
      }
      return json({ tasks: [] });
    }
    if (path === "/api/reminders") { state.polls++; return json({ reminders: [] }); }
    if (path === "/api/life-records") return json({ goals: [], routines: [], checkins: [] });
    if (path === "/api/approvals/pending") return json({ pending: [] });
    if (path === "/api/activity") return json({ activity: [] });
    if (path === "/api/skills") return json({ skills: [] });
    if (path === "/api/mcp/connectors") return json({ connectors: [] });
    if (path === "/api/presets") return json({ available: [], active: { preset_id: "calm_planner", tone: "balanced" } });
    return json({});
  });
  await page.goto("/");
  await expect(page.getByLabel("Conversation", { exact: true })).toHaveValue("recent");
  return state;
}

test("save, refresh and return to the same suggestion without duplicating its task", async ({ page }) => {
  const state = await fixture(page);
  await page.getByLabel("Conversation", { exact: true }).selectOption("older");
  await expect(page.getByText("Answer older", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Save: Review CV", exact: true }).click();
  await expect(page.getByLabel("Conversation", { exact: true })).toHaveValue("older");
  await page.reload();
  await page.getByLabel("Conversation", { exact: true }).selectOption("older");
  await page.getByRole("button", { name: "Save: Review CV", exact: true }).click();
  await expect.poll(() => state.saves).toBe(1);
  expect(state.streams).toBe(0);
});

test("a slow conversation load cannot overwrite a later selection", async ({ page }) => {
  const state = await fixture(page);
  state.delayOlder = true;
  await page.getByLabel("Conversation", { exact: true }).selectOption("older");
  await expect.poll(() => state.olderWaiting).toBeTruthy();
  await page.getByLabel("Conversation", { exact: true }).selectOption("recent");
  await expect(page.getByText("Answer recent", { exact: true })).toBeVisible();
  const loaded = page.waitForResponse((res) => new URL(res.url()).pathname === "/api/conversations/older");
  state.releaseOlder();
  await loaded;
  await expect(page.getByText("Answer older", { exact: true })).toHaveCount(0);
});

test("a late reply stays out of a newly opened chat", async ({ page }) => {
  const state = await fixture(page);
  state.delayStream = true;
  await page.locator('input[type="text"]').last().fill("Let's do the resume");
  await page.locator('button[type="submit"]').click();
  await expect.poll(() => state.streamWaiting).toBeTruthy();
  await page.getByRole("button", { name: "New", exact: true }).click();
  const finished = page.waitForResponse("**/api/requests/stream");
  state.releaseStream();
  await finished;
  await expect(page.locator('button[type="submit"]')).toHaveText("Send");
  await expect(page.getByText("Late resume reply", { exact: true })).toHaveCount(0);
  await expect(page.getByLabel("Conversation", { exact: true })).toHaveValue("");
});

test("delete and temporary chat controls keep clear state and notices", async ({ page }) => {
  await fixture(page);
  page.on("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Delete conversation", exact: true }).click();
  await expect(page.getByLabel("Conversation", { exact: true })).toHaveValue("");
  await expect(page.getByText("Answer recent", { exact: true })).toHaveCount(0);
  await page.getByLabel("Save chats", { exact: true }).uncheck();
  await expect(page.getByText("Temporary chat — not saved", { exact: true })).toBeVisible();
  await page.getByLabel("Save chats", { exact: true }).check();
  await expect(page.getByLabel("Conversation", { exact: true })).toHaveValue("");
});

test("hidden Plans polling pauses, then refreshes on becoming visible", async ({ page }) => {
  const state = await fixture(page);
  await page.clock.install();
  const beforePlans = state.polls;
  await page.getByRole("button", { name: "Reminders & Goals", exact: true }).click();
  await expect.poll(() => state.polls).toBeGreaterThan(beforePlans);
  await page.evaluate(() => Object.defineProperty(document, "hidden", { configurable: true, value: true }));
  const hiddenCount = state.polls;
  await page.clock.fastForward(31_000);
  expect(state.polls).toBe(hiddenCount);
  await page.evaluate(() => {
    Object.defineProperty(document, "hidden", { configurable: true, value: false });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await expect.poll(() => state.polls).toBeGreaterThan(hiddenCount);
});
