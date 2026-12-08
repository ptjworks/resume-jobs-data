const previewWorkflow = "https://api.github.com/repos/ptjworks/resume-jobs-data/actions/workflows/preview.yml";
const beijingOffset = 8 * 60 * 60 * 1000;

export async function checkSchedule(scheduledTime, token, request = fetch) {
  if (!token) throw new Error("Set the GITHUB_JOBS_RETRY_TOKEN Worker secret.");

  // Match backup requests made any time today, including an earlier manual test.
  const day = new Date(scheduledTime + beijingOffset).toISOString().slice(0, 10);
  const retryTitle = `Retry catalog for ${day}`;
  const since = new Date(Date.parse(`${day}T00:00:00Z`) - beijingOffset).toISOString();
  const primarySlot = Date.parse(`${day}T03:17:00Z`);
  const query = new URLSearchParams({ branch: "main", created: `>=${since}`, per_page: "100" });
  const headers = {
    "Accept": "application/vnd.github+json",
    "Authorization": `Bearer ${token}`,
    "User-Agent": "resume-jobs-watchdog",
    "X-GitHub-Api-Version": "2022-11-28",
  };

  const recent = await request(`${previewWorkflow}/runs?${query}`, {
    headers,
    signal: AbortSignal.timeout(15_000),
  });
  if (!recent.ok) throw new Error(`GitHub could not list previews (HTTP ${recent.status}).`);
  const { workflow_runs: runs, total_count: total } = await recent.json();
  if (!Array.isArray(runs) || !Number.isInteger(total) || runs.length < total) {
    throw new Error("GitHub returned an incomplete list of previews.");
  }
  if (runs.some(run => run.event === "workflow_dispatch" && run.display_title === retryTitle)) {
    return "A backup preview was already requested.";
  }
  if (runs.some(run => run.event === "schedule" && Date.parse(run.created_at) >= primarySlot &&
      (run.status !== "completed" || run.conclusion === "success"))) {
    return "A scheduled preview is active or succeeded.";
  }

  const retry = await request(`${previewWorkflow}/dispatches`, {
    method: "POST",
    headers: { ...headers, "Content-Type": "application/json" },
    body: JSON.stringify({ ref: "main", inputs: { retry_day: day } }),
    signal: AbortSignal.timeout(15_000),
  });
  if (!retry.ok) throw new Error(`GitHub rejected the backup preview (HTTP ${retry.status}).`);
  return "Requested one backup preview.";
}

export default {
  async scheduled(controller, env) {
    controller.noRetry();
    console.log(await checkSchedule(controller.scheduledTime, env.GITHUB_JOBS_RETRY_TOKEN));
  },
};
