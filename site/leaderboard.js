const upgradeSelect = document.querySelector("#upgrade-select");
const tierSelect = document.querySelector("#tier-select");
const tierOptions = [...tierSelect.querySelectorAll("input")];
const results = document.querySelector("#leaderboard-results");
const tierRows = results.querySelector("#tier-table tbody");
const categoryHeaders = results.querySelectorAll("[data-category]");
const tierLabel = results.querySelector("#tier-label");
const tierManifest = results.querySelector("#tier-manifest");
const tierSummary = document.querySelector("#tier-summary");
const corpusRuns = results.querySelector("#corpus-runs");
const evalProgress = document.querySelector("#eval-progress");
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
const practiceSource = "v4.33.1";
let compileCounts = {};

function renderPracticeRow(scores) {
  const row = element("tr");
  const label = element("th", "Practice files · no edits");
  label.scope = "row";
  row.append(label);
  for (const header of categoryHeaders) {
    const score = scores[header.dataset.category];
    const cell = element("td", "TBD", "muted");
    if (score?.total > 0) {
      const { passed, total } = score;
      cell.className = "";
      cell.textContent = percentage(Math.round(1000 * passed / total) / 10);
      cell.append(element("small", `${count(passed)}/${count(total)}`, "muted"));
    }
    row.append(cell);
  }
  row.append(...Array.from({ length: 3 }, () => element("td", "—", "muted")));
  return row;
}

function renderProgress(progress) {
  if (!progress) return;
  if (progress.compile_counts) compileCounts = progress.compile_counts;
  const { tier, version, stage, done, total, updated_at } = progress;
  evalProgress.hidden = [tier, version, stage, done, total, updated_at].some(value => value == null);
  if (evalProgress.hidden) return;
  const tierName = tierLabels[tier.replace(/-dev$/, "")] ?? tier;
  const updated = new Date(updated_at).toISOString().slice(0, 16).replace("T", " ");
  const progressAmount = total > 0 ? `${Math.round(100 * done / total)}% of modules processed` : "waiting for build";
  evalProgress.textContent = `Benchmark build: ${progressAmount} (${tierName}, Lean ${version}, ${stage}) · Updated ${updated} UTC`;
}

async function refreshProgress(source, renderSelection) {
  try {
    const response = await fetch(source, { cache: "no-cache" });
    if (response.ok) {
      renderProgress((await response.json()).progress);
      renderSelection();
    }
  } catch {
    // Keep the last published snapshot if the progress feed is unavailable.
  }
}

function renderRuleset({ name, description, uses_model, results: { scores, compute, report, llmCost } }, tier) {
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
  for (const header of categoryHeaders) {
    const score = scores[tier][header.dataset.category];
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

function renderUpgrade({ id, from, to, rules, rulesets, tiers, notes, model }, tier) {
  upgradeSelect.value = id;
  const { files, manifest, sample, statementModules, corpusCounts } = tiers.entries[tier];
  const categoryCounts = sample ?? corpusCounts;
  const fileCount = sample ? Object.values(sample).reduce((sum, value) => sum + value, 0) : files;
  tierLabel.textContent = `${tierLabels[tier]} · ${fileCount === null ? "file count TBD" : `${count(fileCount)} files`}`;
  tierManifest.hidden = !manifest;
  if (manifest) {
    tierManifest.href = manifest;
    tierManifest.title = statementModules ? `${count(statementModules)} modules including theorem dependencies` : "";
  } else {
    tierManifest.removeAttribute("href");
    tierManifest.removeAttribute("title");
  }
  for (const header of categoryHeaders) {
    const value = categoryCounts?.[header.dataset.category];
    header.textContent = value == null ? "TBD" : count(value);
  }
  const rows = rulesets.map(row => renderRuleset(row, tier));
  const practiceScores = from === practiceSource ? compileCounts[`${tier}-dev`]?.[to] : undefined;
  if (practiceScores) rows.push(renderPracticeRow(practiceScores));
  tierRows.replaceChildren(...rows);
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
    const params = new URL(location.href).searchParams;
    const upgrade = byId.get(params.get("upgrade")) ?? upgrades[0];
    const option = tierOptions.find(option => option.value === params.get("tier")) ?? tierOptions[0];
    option.checked = true;
    renderUpgrade(upgrade, option.value);
  };
  const select = (key, value) => {
    const url = new URL(location.href);
    url.searchParams.set(key, value);
    history.pushState(null, "", url);
    renderFromUrl();
  };
  renderFromUrl();
  upgradeSelect.disabled = false;
  tierSelect.disabled = false;
  upgradeSelect.addEventListener("change", () => select("upgrade", upgradeSelect.value));
  tierSelect.addEventListener("change", event => select("tier", event.target.value));
  window.addEventListener("popstate", renderFromUrl);
  return renderFromUrl;
}

async function loadLeaderboard() {
  statusMessage.textContent = "Loading results…";
  try {
    const response = await fetch("leaderboard.json");
    if (!response.ok) throw new Error("Could not load leaderboard");
    const { upgrades, progress, progressSource } = await response.json();
    renderProgress(progress);
    const renderSelection = setupUpgrades(upgrades);
    results.hidden = false;
    contestRules.closest("section").hidden = false;
    statusMessage.textContent = "";
    if (progressSource) void refreshProgress(progressSource, renderSelection);
  } catch {
    const data = element("a", "results data");
    data.href = "leaderboard.json";
    statusMessage.replaceChildren("The leaderboard couldn’t load. Try refreshing or open the ", data, ".");
  }
}

loadLeaderboard();
