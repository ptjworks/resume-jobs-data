import assert from "node:assert/strict";
import { test } from "node:test";
import { checkSchedule } from "./check-schedule.mjs";

const checkAt = Date.parse("2026-12-08T04:17:00Z");
const initialRun = {
  event: "schedule",
  status: "completed",
  conclusion: "success",
  created_at: "2026-12-08T03:17:00Z",
};

async function check(runs, total = runs.length) {
  const dispatches = [];
  const message = await checkSchedule(checkAt, "test-token", async (url, options) => {
    const endpoint = new URL(url);
    if (endpoint.pathname.endsWith("/runs")) {
      assert.equal(endpoint.searchParams.get("branch"), "main");
      assert.equal(endpoint.searchParams.get("created"), ">=2026-12-07T16:00:00.000Z");
      return Response.json({ workflow_runs: runs, total_count: total });
    }
    assert.equal(endpoint.pathname.endsWith("/preview.yml/dispatches"), true);
    assert.equal(options.method, "POST");
    dispatches.push(JSON.parse(options.body));
    return new Response(null, { status: 204 });
  });
  return { message, dispatches };
}

test("requests one same-day backup when the morning schedule is missing or failed", async () => {
  for (const runs of [
    [],
    [{ ...initialRun, conclusion: "failure" }],
    [{ ...initialRun, created_at: "2026-12-08T00:00:00Z" }],
  ]) {
    const { dispatches } = await check(runs);
    assert.deepEqual(dispatches, [{ ref: "main", inputs: { retry_day: "2026-12-08" } }]);
  }
});

test("leaves successful, queued, and running previews alone", async () => {
  for (const run of [initialRun, { ...initialRun, status: "queued" }, { ...initialRun, status: "in_progress" }]) {
    const { dispatches } = await check([run]);
    assert.deepEqual(dispatches, []);
  }
});

test("does not request another backup even if the first backup failed", async () => {
  const previousRetry = {
    event: "workflow_dispatch",
    status: "completed",
    conclusion: "failure",
    display_title: "Retry catalog for 2026-12-08",
    created_at: "2026-12-08T01:30:00Z",
  };
  assert.deepEqual((await check([previousRetry])).dispatches, []);
});

test("fails without dispatching when the list is incomplete", async () => {
  await assert.rejects(check([], 1), /incomplete list/);
});

test("does not blindly start a backup when GitHub cannot list runs", async () => {
  let requests = 0;
  await assert.rejects(checkSchedule(checkAt, "test-token", async () => {
    requests++;
    return new Response(null, { status: 503 });
  }), /could not list previews/);
  assert.equal(requests, 1);
});
