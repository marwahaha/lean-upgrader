const results = document.querySelector("#leaderboard-results");
const rows = results.querySelector("tbody");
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

function renderRow(entry, percent, detail, source = "—") {
  const row = element("tr");
  const name = element("th", entry);
  name.scope = "row";
  if (detail) name.append(" ", element("small", detail, "muted row-detail"));
  const provenance = element("td");
  if (source.startsWith("https://")) {
    const link = element("a", "Report");
    link.href = source;
    link.setAttribute("aria-label", `Report for ${entry}`);
    provenance.append(link);
  } else {
    provenance.textContent = source;
  }
  row.append(
    name,
    element("td", percentage(percent), "numeric score"),
    provenance,
  );
  return row;
}

function renderEntry({ entry, hiddenTestPercent, reference }) {
  const entries = [];
  if (hiddenTestPercent !== null || !reference) {
    entries.push(renderRow(entry, hiddenTestPercent, "hidden test"));
  }
  if (reference) {
    const counts = reference.scope.match(/^(\d+\s*\/\s*\d+)\b/);
    entries.push(renderRow(entry, reference.percent, counts?.[1], reference.source));
  }
  return entries;
}

async function loadLeaderboard() {
  statusMessage.textContent = "Loading results…";
  try {
    const response = await fetch("leaderboard.json");
    if (!response.ok) throw new Error("Could not load leaderboard");
    const { groups } = await response.json();
    rows.replaceChildren(...groups.flatMap(group => group.rows.flatMap(renderEntry)));
    results.hidden = false;
    statusMessage.textContent = "";
  } catch {
    const data = element("a", "results data");
    data.href = "leaderboard.json";
    statusMessage.replaceChildren("The leaderboard couldn’t load. Try refreshing or open the ", data, ".");
  }
}

loadLeaderboard();
