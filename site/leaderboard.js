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

function renderRow(entry, split, percent, count = "—", source = "—") {
  const row = element("tr");
  const name = element("th", entry);
  name.scope = "row";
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
    element("td", split),
    element("td", percentage(percent), "numeric score"),
    element("td", count, "numeric"),
    provenance,
  );
  return row;
}

function renderEntry({ entry, hiddenTestPercent, reference }) {
  const entries = [];
  if (hiddenTestPercent !== null || !reference) {
    entries.push(renderRow(entry, "Hidden test", hiddenTestPercent));
  }
  if (reference) {
    const counts = reference.scope.match(/^(\d+)\s*\/\s*(\d+)\s+(.+)$/);
    const split = counts ? counts[3] : reference.scope;
    const count = counts ? `${counts[1]} / ${counts[2]}` : "—";
    entries.push(renderRow(entry, split, reference.percent, count, reference.source));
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
