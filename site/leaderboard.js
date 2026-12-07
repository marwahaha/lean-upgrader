const results = document.querySelector("#leaderboard-results");
const tierRows = results.querySelector("#tier-table tbody");
const referenceRows = results.querySelector("#reference-table tbody");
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

function renderTierRow({ method, scores, cost }) {
  const row = methodRow(method);
  for (const tier of ["10k", "100k", "full"]) {
    const score = scores[tier];
    row.append(element("td", percentage(score), score === null ? "muted" : undefined));
  }
  row.append(element("td", cost ?? "TBD", cost === null ? "muted" : undefined));
  return row;
}

function renderReferenceRow({ method, passed, total, percent, scope, source }) {
  const row = methodRow(method);
  const score = [];
  if (passed !== undefined) score.push(`${passed}/${total}`);
  if (percent !== undefined) score.push(percentage(percent));

  const provenance = element("td");
  if (source) {
    const link = element("a", scope);
    link.href = source;
    provenance.append(link);
  } else {
    provenance.textContent = scope;
  }
  row.append(element("td", score.join(" = "), "reference-result"), provenance);
  return row;
}

async function loadLeaderboard() {
  statusMessage.textContent = "Loading results…";
  try {
    const response = await fetch("leaderboard.json");
    if (!response.ok) throw new Error("Could not load leaderboard");
    const { methods, referenceRuns } = await response.json();
    tierRows.replaceChildren(...methods.map(renderTierRow));
    referenceRows.replaceChildren(...referenceRuns.map(renderReferenceRow));
    results.hidden = false;
    statusMessage.textContent = "";
  } catch {
    const data = element("a", "results data");
    data.href = "leaderboard.json";
    statusMessage.replaceChildren("The leaderboard couldn’t load. Try refreshing or open the ", data, ".");
  }
}

loadLeaderboard();
