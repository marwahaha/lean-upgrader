const results = document.querySelector("#leaderboard-results");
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

function renderGroup({ title, rows }) {
  const table = element("table");
  table.createCaption().textContent = title;
  const headings = table.createTHead().insertRow();
  for (const name of ["Adapter", "Hidden test", "Reference run"]) {
    const heading = element("th", name);
    heading.scope = "col";
    headings.append(heading);
  }

  const body = table.createTBody();
  for (const { entry, method, hiddenTestPercent, reference } of rows) {
    const row = body.insertRow();
    const name = element("th", entry);
    name.scope = "row";
    if (method) name.append(element("small", method));
    row.append(name);

    const hidden = row.insertCell();
    hidden.append(element("span", percentage(hiddenTestPercent), hiddenTestPercent === null ? "pending" : "score"));

    const published = row.insertCell();
    if (reference) {
      published.append(element("strong", percentage(reference.percent), "score"));
      const source = element("a", reference.scope, "reference");
      source.href = reference.source;
      published.append(source);
    } else {
      published.append(element("span", "TBD", "pending"));
    }
  }
  return table;
}

async function loadLeaderboard() {
  statusMessage.textContent = "Loading results…";
  try {
    const response = await fetch("leaderboard.json");
    if (!response.ok) throw new Error("Could not load leaderboard");
    const { groups } = await response.json();
    results.replaceChildren(...groups.map(renderGroup));
    statusMessage.textContent = "";
  } catch {
    const data = element("a", "results data");
    data.href = "leaderboard.json";
    statusMessage.replaceChildren("The leaderboard couldn’t load. Try refreshing or open the ", data, ".");
  }
}

loadLeaderboard();
