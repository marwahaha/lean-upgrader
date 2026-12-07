const results = document.querySelector("#leaderboard-results");
const tierRows = results.querySelector("#tier-table tbody");
const fullDbCount = results.querySelector("#full-db-count");
const corpusRuns = results.querySelector("#corpus-runs");
const statusMessage = document.querySelector("#leaderboard-status");

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function percentage(value) {
  return value === null ? "TBD" : `${value}%`;
}

function methodRow(method) {
  const row = element("tr");
  const name = element("th", method);
  name.scope = "row";
  row.append(name);
  return row;
}

function renderTierRow({ method, scores, compute, report, usesLlm, llmCost }) {
  const row = methodRow(method);
  for (const tier of ["1k", "10k", "100k", "full"]) {
    const score = scores[tier];
    row.append(element("td", percentage(score), score === null ? "muted" : undefined));
  }
  row.append(element("td", compute ?? "TBD", compute === null ? "muted" : undefined));
  const reportCell = element("td");
  if (report?.startsWith("https://")) {
    const link = element("a", "View");
    link.href = report;
    link.setAttribute("aria-label", `View report for ${method}`);
    reportCell.append(link);
  } else {
    reportCell.textContent = "—";
    reportCell.className = "muted";
  }
  row.append(reportCell);
  if (usesLlm && llmCost) {
    row.append(element("td", `${llmCost.tokens.toLocaleString("en-US")} tokens · $${llmCost.usd}`));
  } else {
    row.append(element("td", usesLlm ? "TBD" : "—", "muted"));
  }
  return row;
}

async function loadLeaderboard() {
  statusMessage.textContent = "Loading results…";
  try {
    const response = await fetch("leaderboard.json");
    if (!response.ok) throw new Error("Could not load leaderboard");
    const { fullDbFiles, methods, corpusRuns: runs } = await response.json();
    tierRows.replaceChildren(...methods.map(renderTierRow));
    fullDbCount.textContent = `${fullDbFiles.toLocaleString("en-US")} files`;
    corpusRuns.textContent = "Unranked corpus runs: " + runs.map(
      ({ shard, percent }) => `shard ${shard} ${percentage(percent)}`,
    ).join(" · ");
    results.hidden = false;
    statusMessage.textContent = "";
  } catch {
    const data = element("a", "results data");
    data.href = "leaderboard.json";
    statusMessage.replaceChildren("The leaderboard couldn’t load. Try refreshing or open the ", data, ".");
  }
}

loadLeaderboard();
