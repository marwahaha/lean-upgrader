const upgradeSelect = document.querySelector("#upgrade-select");
const results = document.querySelector("#leaderboard-results");
const tierRows = results.querySelector("#tier-table tbody");
const tierDetails = results.querySelectorAll("#tier-details [data-tier]");
const tierSummary = document.querySelector("#tier-summary");
const corpusRuns = results.querySelector("#corpus-runs");
const evalProgress = results.querySelector("#eval-progress");
const publicDevResults = results.querySelector("#public-dev-results");
const publicDevRows = publicDevResults.querySelector("tbody");
const contestRules = document.querySelector("#contest-rules");
const upgradeModel = document.querySelector("#upgrade-model");
const modelLink = upgradeModel.querySelector("#model-link");
const modelStatus = upgradeModel.querySelector("#model-status");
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

const tierLabels = { "1k": "Small", "10k": "Medium", "100k": "Large", full: "Full" };
const count = value => value.toLocaleString("en-US");

function renderCompileCounts(compileCounts) {
  if (!compileCounts) return;
  const rows = Object.entries(compileCounts).flatMap(([tier, versions]) =>
    Object.entries(versions).map(([version, scores]) => {
      const row = element("tr");
      const tierName = tierLabels[tier.replace(/-dev$/, "")] ?? tier;
      row.append(element("td", tierName), element("td", version));
      for (const kind of ["statements", "definitions", "proofs"]) {
        const score = scores[kind];
        row.append(element("td", score ? `${count(score.passed)}/${count(score.total)}` : "—"));
      }
      return row;
    }));
  publicDevRows.replaceChildren(...rows);
  publicDevResults.hidden = !rows.length;
}

function renderProgress(progress) {
  if (!progress) return;
  renderCompileCounts(progress.compile_counts);
  evalProgress.hidden = !progress.tier;
  if (evalProgress.hidden) return;
  const { tier, version, stage, done, total, updated_at } = progress;
  const tierName = tierLabels[tier.replace(/-dev$/, "")] ?? tier;
  const updated = new Date(updated_at).toISOString().slice(0, 16).replace("T", " ");
  evalProgress.textContent = `${tierName} · ${version} · ${stage}: ${count(done)}/${count(total)} modules processed · Updated ${updated} UTC`;
}

async function refreshProgress(source) {
  try {
    const response = await fetch(source, { cache: "no-cache" });
    if (response.ok) renderProgress((await response.json()).progress);
  } catch {
    // Keep the last published snapshot if the progress feed is unavailable.
  }
}

function renderRuleset({ name, description, uses_model, results: { scores, compute, report, llmCost } }) {
  const row = element("tr");
  const heading = element("th");
  heading.scope = "row";
  heading.title = description;
  const modeStart = uses_model ? name.lastIndexOf(" · ") : -1;
  if (modeStart === -1) {
    heading.textContent = name;
  } else {
    heading.append(name.slice(0, modeStart), element("span", name.slice(modeStart), "ruleset-mode"));
  }
  row.append(heading);
  for (const detail of tierDetails) {
    const score = scores[detail.dataset.tier];
    row.append(element("td", percentage(score), score === null ? "muted" : undefined));
  }
  row.append(element("td", compute ?? "TBD", compute === null ? "muted" : undefined));
  const reportCell = element("td");
  if (report?.startsWith("https://")) {
    const link = element("a", "View");
    link.href = report;
    link.setAttribute("aria-label", `View report for ${name}`);
    reportCell.append(link);
  } else {
    reportCell.textContent = "—";
    reportCell.className = "muted";
  }
  row.append(reportCell);
  if (uses_model && llmCost) {
    row.append(element("td", `${llmCost.tokens.toLocaleString("en-US")} tokens · $${llmCost.usd}`));
  } else {
    row.append(element("td", uses_model ? "TBD" : "—", "muted"));
  }
  return row;
}

function renderUpgrade({ id, rules, rulesets, tiers, notes, model }) {
  upgradeSelect.value = id;
  tierRows.replaceChildren(...rulesets.map(renderRuleset));
  for (const detail of tierDetails) {
    const tier = detail.dataset.tier;
    const name = tierLabels[tier];
    const { files, manifest, sample, statementModules } = tiers.entries[tier];
    const shortCount = sample
      ? `${count(sample.statements)} stmts / ${count(sample.definitions)} defs / ${count(sample.proofs)} proofs`
      : files === null ? "TBD" : `${count(files)} files`;
    if (manifest) {
      const link = element("a", `${name} ${shortCount}`);
      link.href = manifest;
      const workload = sample
        ? `${count(sample.statements)} statements · ${count(sample.definitions)} definitions · ${count(sample.proofs)} proofs · ${count(statementModules)} theorem-closure modules in the original export`
        : shortCount;
      link.title = workload;
      link.setAttribute("aria-label", `${name} public dev manifest: ${workload}`);
      detail.replaceChildren(link);
    } else {
      detail.textContent = `${name} ${shortCount}`;
    }
  }
  if (tiers.summary) {
    tierSummary.href = tiers.summary;
    tierSummary.textContent = "pinned manifests";
  } else {
    tierSummary.removeAttribute("href");
    tierSummary.textContent = "tier manifests";
  }
  contestRules.replaceChildren(...rules.map(rule => element("li", rule)));
  const runs = notes.corpusRuns;
  corpusRuns.hidden = !runs.length;
  corpusRuns.textContent = runs.length ? "Unranked corpus runs: " + runs.map(
    ({ shard, percent }) => `shard ${shard} ${percentage(percent)}`,
  ).join(" · ") : "";
  upgradeModel.hidden = !model;
  if (model) {
    modelLink.href = model.url;
    modelLink.textContent = model.name;
    modelStatus.textContent = model.status;
  }
}

function setupUpgrades(upgrades) {
  const byId = new Map(upgrades.map(upgrade => [upgrade.id, upgrade]));
  upgradeSelect.replaceChildren(...upgrades.map(({ id, from, to }) => {
    const option = element("option", `Lean ${from} → ${to}`);
    option.value = id;
    return option;
  }));
  const renderFromUrl = () => {
    const selected = new URL(location.href).searchParams.get("upgrade");
    renderUpgrade(byId.get(selected) ?? upgrades[0]);
  };
  renderFromUrl();
  upgradeSelect.disabled = false;
  upgradeSelect.addEventListener("change", () => {
    const upgrade = byId.get(upgradeSelect.value);
    const url = new URL(location.href);
    url.searchParams.set("upgrade", upgrade.id);
    history.pushState(null, "", url);
    renderUpgrade(upgrade);
  });
  window.addEventListener("popstate", renderFromUrl);
}

async function loadLeaderboard() {
  statusMessage.textContent = "Loading results…";
  try {
    const response = await fetch("leaderboard.json");
    if (!response.ok) throw new Error("Could not load leaderboard");
    const { upgrades, progress, progressSource } = await response.json();
    setupUpgrades(upgrades);
    renderProgress(progress);
    results.hidden = false;
    contestRules.closest("section").hidden = false;
    statusMessage.textContent = "";
    if (progressSource) void refreshProgress(progressSource);
  } catch {
    const data = element("a", "results data");
    data.href = "leaderboard.json";
    statusMessage.replaceChildren("The leaderboard couldn’t load. Try refreshing or open the ", data, ".");
  }
}

loadLeaderboard();
