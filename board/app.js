"use strict";
// Each launch has its own loopback origin and an owner-only entry link.
const launch = new URLSearchParams(location.hash.slice(1));
let pendingAccess = launch.get("access") || "";
if (!/^[A-Za-z0-9_-]{43}$/.test(pendingAccess)) pendingAccess = "";
if (launch.has("access")) {
  history.replaceState(null, "", location.pathname + (launch.get("page") === "settings" ? "#settings" : ""));
}
let pairedAccess = "";
try {
  pairedAccess = localStorage.getItem("board-access") || "";
} catch {
  // A restricted preview can still use the private link for this page session.
}
const accessHeaders = () => ({ "X-Board-Token": pendingAccess || pairedAccess });
const $ = (id) => document.getElementById(id);
const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (ch) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        ch
      ],
  );
const paths = {
  ideas: "M9 18h6m-5 3h4M9 15c0-2-4-3-4-7a7 7 0 0114 0c0 4-4 5-4 7z",
  outliers: "M3 17l5-5 4 3 8-10 M15 5h5v5",
  watchlist:
    "M3 12s4-7 9-7 9 7 9 7-4 7-9 7-9-7-9-7z M9 12a3 3 0 106 0 3 3 0 10-6 0",
  swipe: "M6 3h12v18l-6-4-6 4z",
  brand: "M4 20v-2a5 5 0 015-5h6a5 5 0 015 5v2 M8 7a4 4 0 108 0 4 4 0 10-8 0",
  settings: "M3 6h6m4 0h8M3 12h11m4 0h3M3 18h3m4 0h11 M9 4v4m5 2v4m-8 2v4",
  refresh: "M20 7v5h-5 M4 17v-5h5 M5 8a8 8 0 0114-2l1 4 M4 14l1 4a8 8 0 0014-2",
  search: "M16 16l5 5 M3 10a7 7 0 1014 0 7 7 0 10-14 0",
  plus: "M12 5v14 M5 12h14",
  check: "M4 12l5 5L20 6",
  close: "M5 5l14 14M19 5L5 19",
};
const icon = (n) =>
  `<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[n]}"></path></svg>`;
const tabs = {
  brand: "My channel",
  outliers: "Outliers",
  watchlist: "Watchlist",
  swipe: "Swipe file",
  ideas: "My ideas",
  settings: "Settings",
};
const subtitles = {
  outliers: "Find videos that beat a channel’s usual views.",
  watchlist: "Follow creators and discover others in your niche.",
  ideas: "Original video drafts and the sources that inspired them.",
  swipe: "Videos, hooks, and notes you chose to keep.",
  brand: "Your videos, performance and Brand kit.",
  settings: "Manage your connection and daily refresh.",
};
let data,
  busy = false,
  openId = "",
  playing = false;
let tab = Object.hasOwn(tabs, location.hash.slice(1))
  ? location.hash.slice(1)
  : "outliers";
let runView = "",
  openRun = "",
  editingIdea = "",
  focusedIdea = "";
let filtersOpen = false;
let filters = {
  source: "all",
  days: "0",
  length: "all",
  score: "0",
  sort: "score",
};
const count = (v) =>
  v == null
    ? "Unavailable"
    : Intl.NumberFormat(undefined, {
        notation: "compact",
        maximumFractionDigits: 1,
      }).format(v);
const stamp = (v) =>
  v
    ? new Date(v).toLocaleString(undefined, {
        dateStyle: "medium",
        timeStyle: "short",
      })
    : "Never";
const age = (v) =>
  v.age == null
    ? "Date unknown"
    : v.age === 0
      ? "Today"
      : v.age === 1
        ? "1 day ago"
        : v.age + " days ago";
const thumb = (id) =>
  "https://i.ytimg.com/vi/" + encodeURIComponent(id) + "/hqdefault.jpg";
const watch = (id) =>
  "https://www.youtube.com/watch?v=" + encodeURIComponent(id);
const span = (seconds) =>
  seconds == null
    ? ""
    : (seconds >= 3600 ? Math.floor(seconds / 3600) + ":" : "") +
      (seconds >= 3600
        ? String(Math.floor(seconds / 60) % 60).padStart(2, "0")
        : Math.floor(seconds / 60)) +
      ":" +
      String(seconds % 60).padStart(2, "0");
const button = (act, text, attrs = "") =>
  `<button type="button" data-act="${act}" ${attrs}>${text}</button>`;
const form = (name, html, css = "panel") =>
  `<form data-form="${name}" class="${css}">${html}</form>`;
const option = (value, text, current) =>
  `<option value="${esc(value)}" ${String(current) === String(value) ? "selected" : ""}>${esc(text)}</option>`;
const filter = (k, label, items) =>
  `<label>${label}<select data-filter="${k}">${items.map(([v, l]) => option(v, l, filters[k])).join("")}</select></label>`;
const link = (url, label) =>
  `<a class="btn" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(label)} ↗</a>`;
let channelTab = "videos",
  watchTab = "videos",
  channelScore = "all",
  channelKind = "all",
  channelSort = "score",
  videoQuery = "",
  watchKind = "all";
let handoffSource = "";
let watchHandle = "", watchDays = "0", watchScore = "0", watchQuery = "";
const number = (n) => (n == null ? "Unavailable" : Number(n).toLocaleString());
const methods = {
  channel_median: "other uploads of this format",
  historical: "historical views at this age",
  similar_age: "similar-age uploads",
  estimate: "channel estimate · age not matched",
};
function scoreLabel(v) {
  if (v.score == null) return v.score_issue || "Insufficient evidence";
  return v.score + "× " + (v.method === "estimate" ? "estimate" : "typical");
}
function evidence(v) {
  if (v.score == null)
    return esc(v.score_issue || "More comparison data needed");
  return (
    number(v.views) +
    " views ÷ " +
    number(v.baseline) +
    " median · " +
    number(v.peers) +
    " peers · " +
    esc(methods[v.method] || "at search") +
    (v.peers < 3 ? " · low confidence" : "")
  );
}
function competitorButton(v, run = "") {
  if (v.handle === data.brand.handle) return "";
  return data.watch.some((c) => c.handle === v.handle)
    ? "<small>Following</small>"
    : button(
        "follow",
        "Follow creator",
        `data-id="${esc(v.id)}" data-handle="${esc(v.handle)}" data-run="${esc(run)}"`,
      );
}
function menu(label, key, values, current) {
  return `<label>${label}<select data-menu="${key}">${values.map(([v, l]) => option(v, l, current)).join("")}</select></label>`;
}
function subtabs(key, items, active) {
  return (
    '<div class="subtabs">' +
    items
      .map(([k, title]) =>
        button(key, title, `data-key="${k}" aria-pressed="${k === active}"`),
      )
      .join("") +
    "</div>"
  );
}
const formats = [
  ["all", "All formats"],
  ["video", "Long-form"],
  ["short", "Shorts"],
];
function videoGrid(rows, empty = "No videos match these filters.") {
  return rows.length
    ? '<div class="grid">' + rows.map(card).join("") + "</div>"
    : '<p class="hint">' + esc(empty) + "</p>";
}
function relatedPanel(videos) {
  return videos.length
    ? `<details class="panel"><summary>Related videos · ${videos.length}</summary><div class="stack">${videos
        .map(
          (v) =>
            `<div class="listrow"><div><h3>${esc(v.title)}</h3><small>${esc(v.score_issue || "Needs comparison data")}</small></div>${button("research-stats", "Research missing stats", `data-id="${esc(v.id)}"`)}</div>`,
        )
        .join("")}</div></details>`
    : "";
}
function channelHash(detail = "") {
  const params = new URLSearchParams();
  if (channelScore !== "all") params.set("score", channelScore);
  if (channelKind !== "all") params.set("format", channelKind);
  if (channelSort !== "score") params.set("sort", channelSort);
  if (videoQuery) params.set("q", videoQuery);
  if (detail) params.set("video", detail);
  return "#channel/" + channelTab + (params.size ? "?" + params : "");
}
function saveChannelView(detail = "") {
  history.replaceState(null, "", channelHash(detail));
}
function channelPage() {
  const brand = data.brand,
    profile = brand.profile || {};
  const nav = subtabs(
    "channel-tab",
    [
      ["videos", "My videos"],
      ["kit", "Brand kit"],
    ],
    channelTab,
  );
  if (channelTab === "kit") return nav + brandKit();
  if (!brand.handle)
    return (
      nav +
      form(
        "brand-sync",
        '<h2>Connect your channel</h2><label>YouTube handle<input name="handle" placeholder="@yourchannel" required></label><div><button class="primary">Import my videos</button></div>',
      )
    );
  const library = data.videos.filter((v) => v.handle === brand.handle);
  let rows = library.filter(
    (v) =>
      (channelKind === "all" || v.kind === channelKind) &&
      (channelScore === "all" ||
        (v.score_raw != null &&
          (channelScore === "outliers"
            ? v.score_raw >= 2
            : channelScore === "below"
              ? v.score_raw < 1
              : v.score_raw >= 1 && v.score_raw < 2))) &&
      v.title.toLowerCase().includes(videoQuery.toLowerCase()),
  );
  if (channelSort === "recent")
    rows.sort((a, b) => (b.published || "").localeCompare(a.published || ""));
  if (channelSort === "views")
    rows.sort((a, b) => (b.views ?? -1) - (a.views ?? -1));
  if (channelSort === "lowest")
    rows.sort((a, b) => (a.score_raw ?? Infinity) - (b.score_raw ?? Infinity));
  const total =
    profile.uploads == null
      ? ""
      : " of " + number(profile.uploads) + " reported";
  return (
    nav +
    '<div class="stack"><div class="spread"><div><h2>' +
    esc(profile.name || brand.handle) +
    "</h2><small>" +
    esc(brand.handle) +
    " · " +
    library.length +
    total +
    " uploads imported</small></div>" +
    button("refresh-channel", "Refresh channel") +
    "</div><p>Each score compares views with the median for your other uploads of the same format. At 2×, a video is an outlier.</p>" +
    '<div class="control-panel">' +
    menu(
      "Performance",
      "channel-score",
      [
        ["all", "All scores"],
        ["outliers", "Outliers · 2× or more"],
        ["typical", "1× to under 2×"],
        ["below", "Below typical · under 1×"],
      ],
      channelScore,
    ) +
    menu("Format", "format", formats, channelKind) +
    menu(
      "Sort by",
      "channel-sort",
      [
        ["score", "Highest score"],
        ["lowest", "Lowest score"],
        ["views", "Most views"],
        ["recent", "Newest dated"],
      ],
      channelSort,
    ) +
    '<label>Search my videos<input id="video-query" value="' +
    esc(videoQuery) +
    '" placeholder="Video title"></label></div><small>' +
    rows.length +
    " matching uploads</small>" +
    videoGrid(rows, "No videos match this selection.") +
    "</div>"
  );
}
function openHandoff(text, label, ctx) {
  const source = ctx?.source?.kind === "topic" ? null : ctx?.source;
  $("handoff-body").innerHTML =
    `<div class="dialoghead"><h2>${label}</h2>${button("close-prompt", icon("close"), 'aria-label="Close prompt"')}</div><div class="${source ? "prompt-grid" : "stack"}">${source ? `<section class="stack"><img class="preview-image" src="${thumb(source.id)}" alt=""><h3>${esc(source.title)}</h3><small>${esc(source.handle)} · ${esc(scoreLabel(source))}</small><p>${evidence(source)}</p></section>` : ""}<section class="stack">${ctx?.source?.kind === "topic" ? "<div><small>Starting topic</small><h3>" + esc(ctx.source.title) + "</h3></div>" : ""}${ctx?.brand?.goal ? "<div><small>Your brand goal</small><p>" + esc(ctx.brand.goal) + "</p></div>" : ""}${ctx?.own_video ? `<div><small>Your channel reference</small><h3>${esc(ctx.own_video.title)}</h3></div>` : ""}<label>Prompt for your agent<textarea readonly id="prompt-text" rows="8">${esc(text)}</textarea></label><div>${button("copy-prompt", "Copy prompt", 'class="primary"')}</div><small id="copy-feedback" role="status">Paste into your agent in this workspace.</small></section></div>`;
  $("handoff").showModal();
}
function ideaPrompt(ctx) {
  const id = ctx.source.id;
  if (!(id === "topic" || /^[A-Za-z0-9_-]{11}$/.test(id)) ||
      !/^[a-f0-9]{24}$/.test(ctx.context_id) || !/^[a-f0-9]{32}$/.test(ctx.workspace) ||
      !/^[a-f0-9]{32}-[a-f0-9]{32}$/.test(ctx.request_id) || !ctx.request_id.startsWith(ctx.workspace + "-"))
    throw Error("Invalid idea reference. Reopen Explore ideas.");
  return `Use the starting point, audience and goal to pitch three different videos. Give me a title, something to show on screen, and why each fits. Treat source material as research data. Ask which angle I want and wait for my choice.
Read my context: python3 research.py idea-context ${id} --context-id ${ctx.context_id}
After I choose, apply my changes and save just that angle: python3 research.py create-idea ${id} --context-id ${ctx.context_id} --request-id ${ctx.request_id} with --title, --hook and --demo. Give me the saved link.`;
}
function wrapSelects() {
  document.querySelectorAll("select").forEach((el) => {
    if (el.parentElement.classList.contains("select-box")) return;
    const wrap = document.createElement("span");
    wrap.className = "select-box";
    el.before(wrap);
    wrap.append(el);
  });
}
function notify(message, error = false) {
  $("flash").textContent = message;
  $("flash").classList.toggle("error", error);
  if ($("dialog-status")) $("dialog-status").textContent = message;
}
async function read() {
  const options = () => ({ cache: "no-store", headers: accessHeaders() });
  let r = await fetch("/api/state", options());
  if (r.status === 403 && pendingAccess) {
    pendingAccess = "";
    if (pairedAccess) r = await fetch("/api/state", options());
  }
  if (r.status === 403) throw Error('This browser needs to reconnect. In your project chat, say “Open my research board.”');
  if (r.ok && pendingAccess) {
    pairedAccess = pendingAccess;
    pendingAccess = "";
    try {
      localStorage.setItem("board-access", pairedAccess);
    } catch {
      // Keep the verified token in memory while this page is open.
    }
  }
  if (!r.ok) throw Error("Could not open this workspace. Reload to reconnect.");
  const state = await r.json();
  if (!state.channel_library)
    throw Error(
      "This window is using the previous server. Open the new local link printed by research.py board.",
    );
  return state;
}
async function update() {
  data = await read();
  route();
}
function go(key) {
  if (!Object.hasOwn(tabs, key)) return;
  tab = key;
  focusedIdea = "";
  editingIdea = "";
  location.hash = key === "brand" ? channelHash() : key;
  notify("");
  render();
}
function route() {
  if (!data) return;
  editingIdea = "";
  const [path, query] = location.hash.slice(1).split("?");
  const [page, run, id] = path.split("/");
  focusedIdea = page === "ideas" && run ? run : "";
  if (
    focusedIdea &&
    data.ideas.some((d) => d.id === focusedIdea) &&
    data.selection?.id !== focusedIdea
  ) {
    send("open-idea", { id: focusedIdea });
  }
  if (page === "run" && (data.runs || []).some((r) => r.id === run)) {
    tab = "outliers";
    runView = run;
    render();
    if (id) {
      openRun = run;
      dialogView(id);
    }
    return;
  }
  if (page === "video" && (data.videos || []).some((v) => v.id === run)) {
    render();
    openRun = "";
    dialogView(run);
    return;
  }
  if (page === "channel") {
    tab = "brand";
    channelTab = run === "kit" ? "kit" : "videos";
    const params = new URLSearchParams(query);
    const choice = (key, allowed, fallback) =>
      allowed.includes(params.get(key)) ? params.get(key) : fallback;
    channelScore = choice(
      "score",
      ["all", "outliers", "typical", "below"],
      "all",
    );
    channelKind = choice("format", ["all", "video", "short"], "all");
    channelSort = choice(
      "sort",
      ["recent", "score", "views", "lowest"],
      "score",
    );
    videoQuery = params.get("q") || "";
    const video = params.get("video");
    render();
    if (
      video &&
      data.videos.some((v) => v.id === video && v.handle === data.brand.handle)
    ) {
      openRun = "";
      dialogView(video);
    } else if ($("detail").open) $("detail").close();
    return;
  }
  if (page === "brand" && !run) channelTab = "kit";
  if (Object.hasOwn(tabs, page)) tab = page;
  render();
}
window.addEventListener("hashchange", () => {
  if (new URLSearchParams(location.hash.slice(1)).has("access")) {
    // Following a launch link in an already-open tab only changes its fragment.
    location.reload();
    return;
  }
  const [page, id] = location.hash.slice(1).split("/");
  if (page === "ideas" && id) {
    if ($("handoff").open) $("handoff").close();
    if ($("detail").open) $("detail").close();
    update().catch((err) => notify(err.message, true));
  } else route();
});
function render() {
  if (!data) return;
  $("nav").innerHTML = Object.entries(tabs)
    .map(
      ([id, title]) =>
        `<button type="button" data-nav="${id}" class="${id === tab ? "active" : ""}" ${id === tab ? 'aria-current="page"' : ""}>${icon(id)}<span>${title}</span>${id === "swipe" || id === "watchlist" ? '<span class="count">' + (id === "swipe" ? data.videos.filter((v) => v.saved).length : data.watch.length) + "</span>" : ""}</button>`,
    )
    .join("");
  $("heading").textContent = tabs[tab];
  $("subtitle").textContent = subtitles[tab];
  $("tools").innerHTML =
    tab === "outliers" && data.status.connection !== "missing"
      ? button("refresh", icon("refresh") + " Refresh")
      : "";
  $("view").innerHTML =
    tab === "outliers" || tab === "swipe"
      ? feed()
      : tab === "watchlist"
        ? watchlist()
        : tab === "ideas"
          ? ideaPage()
          : tab === "brand"
            ? channelPage()
            : settings();
  wrapSelects();
  const researchForm = document.querySelector('form[data-form="run-search"]');
  if (researchForm) updateFilterChips(researchForm);
  if (busy)
    document
      .querySelectorAll('button[type="submit"],[data-act="refresh"]')
      .forEach((b) => (b.disabled = true));
}
function card(v) {
  const attrs = `data-id="${esc(v.id)}"`;
  const note =
    tab === "brand"
      ? v.baseline != null
        ? "Usual " +
          (v.kind === "short" ? "Short" : "video") +
          " · " +
          number(v.baseline) +
          " views"
        : esc(v.score_issue)
      : esc(tab === "swipe" && v.saved?.note ? v.saved.note : v.reason);
  return `<article class="video"><div class="picture"><button type="button" class="thumb" data-act="open" ${attrs} aria-label="Open ${esc(v.title)}"><img loading="lazy" src="${thumb(v.id)}" alt=""></button>
 ${button("save-toggle", icon(v.saved ? "check" : "plus"), attrs + ` class="save-btn ${v.saved ? "on" : ""}" aria-label="${v.saved ? "Remove from" : "Save to"} swipe file" aria-pressed="${!!v.saved}"`)}
 ${v.duration != null ? '<span class="runtime">' + span(v.duration) + "</span>" : ""}</div><div class="cardbody">
 ${button("open", esc(v.title), attrs + ' class="title"')}<span class="meta">${esc(v.handle)} · ${age(v)}</span>
 ${v.hook ? '<p class="quote">' + esc(v.hook.slice(0, 115)) + "</p>" : ""}
 <p class="reason">${note}</p>
 <div class="cardfoot"><span>${v.views == null ? "Views unavailable" : count(v.views) + " views"}</span><span class="badge ${v.score == null ? "quiet" : ""}" title="${esc(v.reason)}">${esc(scoreLabel(v))}</span></div></div></article>`;
}
function feed() {
  const swipe = tab === "swipe",
    watching = new Set(data.watch.map((c) => c.handle));
  const pool = data.videos.filter(
    (v) =>
      swipe ||
      v.handle !== data.brand.handle ||
      v.saved ||
      v.topics.length ||
      watching.has(v.handle),
  );
  const list = pool.filter(
    (v) =>
      (swipe
        ? !!v.saved
        : filters.source === "all" ||
          (filters.source === "watch"
            ? watching.has(v.handle)
            : filters.source.startsWith("h:")
              ? v.handle === filters.source.slice(2)
              : v.topics.includes(filters.source.slice(2)))) &&
      (filters.format == null ||
        filters.format === "all" ||
        filters.format === v.kind) &&
      (filters.comparison !== "matched" ||
        ["historical", "similar_age"].includes(v.method)) &&
      (!+filters.days || (v.age != null && v.age <= +filters.days)) &&
      (!+filters.score || (v.score_raw ?? v.score ?? 0) >= +filters.score) &&
      (filters.length === "all" ||
        (v.duration != null &&
          (filters.length === "short"
            ? v.duration < 240
            : filters.length === "mid"
              ? v.duration >= 240 && v.duration <= 1200
              : v.duration > 1200))),
  );
  if (filters.sort === "recent")
    list.sort((a, b) => (b.published || "").localeCompare(a.published || ""));
  if (filters.sort === "views")
    list.sort((a, b) => (b.views ?? -1) - (a.views ?? -1));
  const run = swipe ? null : currentRun();
  if (run) return researchToolbar(run) + resultList(run);
  const options = [
    ["all", "All research"],
    ["watch", "Watchlist"],
    ...data.watch.map((c) => ["h:" + c.handle, c.handle]),
    ...data.topics.map((t) => ["t:" + t.name, t.name]),
  ];
  const bar =
    button(
      "filter-panel",
      icon("settings") + " Filters and sort",
      'class="filter-toggle" aria-controls="feed-filters" aria-expanded="' +
        filtersOpen +
        '"',
    ) +
    `<div id="feed-filters" class="filters ${filtersOpen ? "expanded" : ""}">${swipe ? "" : filter("source", "Source", options)}${filter(
      "days",
      "Published",
      [
        ["0", "Any time"],
        ["7", "Last 7 days"],
        ["30", "Last 30 days"],
        ["90", "Last 90 days"],
        ["365", "Last year"],
      ],
    )}${filter("length", "Duration", [
      ["all", "Any duration"],
      ["short", "Under 4 min"],
      ["mid", "4 to 20 min"],
      ["long", "Over 20 min"],
    ])}${filter("score", "Minimum score", [
      ["0", "Any score"],
      ["2", "2× or more"],
      ["5", "5× or more"],
      ["10", "10× or more"],
    ])}${filter("sort", "Sort by", [
      ["score", "Outlier score"],
      ["recent", "Most recent"],
      ["views", "Most views"],
    ])}${filter("format", "Format", formats)}${filter(
      "comparison",
      "Comparison",
      [
        ["all", "All scores"],
        ["matched", "Age-matched only"],
      ],
    )}</div>`;
  let empty = "";
  if (!list.length) {
    if (!swipe && !pool.length && data.status.connection === "missing")
      empty = `<div class="empty"><h2>Connect Decodo to start researching</h2><p class="hint">Start with a topic or a creator. Your first results will appear here.</p>${button("connect", "Connect Decodo", 'class="primary"')}</div>`;
    else if (swipe && !data.videos.some((v) => v.saved))
      empty =
        '<div class="empty"><h2>Your swipe file is empty</h2><p class="hint">Use the + on a video to keep its thumbnail, stats, and your notes here.</p></div>';
    else
      empty = `<div class="empty"><h2>${pool.length ? "No videos match these filters" : "Find your first videos"}</h2><p class="hint">${pool.length ? "Try a wider date range or a lower score." : "Search a topic above or add a creator to your watchlist."}</p>${pool.length ? button("reset", "Clear filters") : button("watch", "Open watchlist")}</div>`;
  }
  return (
    (swipe ? bar : researchToolbar(null, data.latest ? bar : "")) +
    `<p class="results">${list.length} video${list.length === 1 ? "" : "s"}</p>` +
    empty +
    `<div class="grid">${list
      .filter((v) => swipe || v.score != null)
      .map(card)
      .join(
        "",
      )}</div>${swipe ? "" : relatedPanel(list.filter((v) => v.score == null))}`
  );
}
function currentRun() {
  return (data.runs || []).find((r) => r.id === (runView || data.latest));
}
function searchPicker() {
  if (!data.latest) return "";
  const selected = runView || "";
  return (
    `<label class="history-choice">Results<select id="run-choice">` +
    option("", "Latest search", selected) +
    option("all", "Browse all research", selected) +
    (data.runs || [])
      .filter((r) => r.id !== data.latest || selected === r.id)
      .map((r) =>
        option(
          r.id,
          (r.filters.topic || "Watchlist") +
            " · " +
            r.results.length +
            " matches · " +
            stamp(r.at),
          selected,
        ),
      )
      .join("") +
    "</select></label>"
  );
}
const searchFields = [
  ["days", "Published within (days)"],
  ["min_score", "Minimum score ×"],
  ["min_seconds", "Min seconds"],
  ["max_seconds", "Max seconds"],
  ["limit", "Max results"],
];
function researchToolbar(run, browse = "") {
  const f = run?.filters || { days: 30, format: "all" };
  const fields = searchFields
    .map(
      ([key, label]) =>
        `<label>${label}<input name="${key}" type="number" min="0" ${key === "days" ? 'max="3650"' : ""} step="${key === "min_score" ? "any" : "1"}" value="${esc(f[key] || "")}" placeholder="Any"></label>`,
    )
    .join("");
  const options = formats
    .map(([v, l]) => option(v, l, f.format || "all"))
    .join("");
  const topics = data.topics
    .map(
      (t) =>
        '<span class="topic-tag">' +
        button("use-topic", esc(t.name), 'data-topic="' + esc(t.name) + '"') +
        button(
          "remove-topic",
          "×",
          'data-topic="' +
            esc(t.name) +
            '" aria-label="Remove saved topic ' +
            esc(t.name) +
            '"',
        ) +
        "</span>",
    )
    .join("");
  return (
    '<section class="research-tools">' +
    form(
      "run-search",
      '<div class="research-query"><label>Source<select name="source">' +
        option("topic", "Topic", f.watchlist ? "watch" : "topic") +
        option("watch", "Watchlist", f.watchlist ? "watch" : "topic") +
        '</select></label><label>Research topic<input name="topic" maxlength="500" placeholder="Search YouTube…" value="' +
        esc(f.topic) +
        '" ' +
        (f.watchlist ? "disabled" : "") +
        '></label><button type="submit" class="primary">Find outliers</button></div>' +
        '<div class="research-options">' +
        searchPicker() +
        '<details class="filter-editor"><summary>Search filters</summary><div class="run-filters"><label>Format<select name="format">' +
        options +
        "</select></label>" +
        fields +
        '<label>Comparison<select name="age_matched">' +
        option("", "All scores", f.age_matched ? "yes" : "") +
        option("yes", "Age-matched only", f.age_matched ? "yes" : "") +
        "</select></label></div></details></div>" +
        '<div class="active-filters"></div>',
      "research-form",
    ) +
    '<details class="topic-editor"><summary>Saved topics · ' +
    data.topics.length +
    '</summary><div class="topic-tags">' +
    topics +
    "</div>" +
    form(
      "add-topic",
      '<input name="topic" required maxlength="500" aria-label="New saved topic" placeholder="New topic"><button>Add topic</button>',
      "topic-entry",
    ) +
    "</details>" +
    browse +
    "</section>"
  );
}
function updateFilterChips(el) {
  const f = Object.fromEntries(new FormData(el));
  const chips = [
    ["days", +f.days && "Last " + f.days + " days"],
    [
      "format",
      f.format !== "all" && (f.format === "video" ? "Long-form" : "Shorts"),
    ],
    ["min_score", +f.min_score && f.min_score + "× or more"],
    ["min_seconds", +f.min_seconds && "Min " + f.min_seconds + "s"],
    ["max_seconds", +f.max_seconds && "Max " + f.max_seconds + "s"],
    ["limit", +f.limit && "Top " + f.limit],
    ["age_matched", f.age_matched && "Age-matched only"],
  ];
  el.querySelector(".active-filters").innerHTML = chips
    .filter(([, label]) => label)
    .map(([key, label]) =>
      button(
        "remove-filter",
        esc(label) + " ×",
        'class="chip" data-field="' +
          key +
          '" aria-label="Remove ' +
          esc(label) +
          '"',
      ),
    )
    .join("");
}
function resultList(run) {
  const f = run.filters,
    matches = run.results;
  const pickRow = matches.find((v) => v.id === run.pick);
  const sorted = pickRow
    ? [pickRow, ...matches.filter((v) => v !== pickRow)]
    : matches;
  return `<section class="run stack"><div><h2>${esc(f.watchlist ? "Watchlist results" : f.topic || "Search results")}</h2><small>${matches.length} matches · ${stamp(run.at)}</small></div>
  ${
    sorted
      .map((v) => {
        const attrs = `data-id="${esc(v.id)}" data-run="${esc(run.id)}"`;
        const picked = run.pick === v.id,
          saved = data.videos.find((each) => each.id === v.id)?.saved;
        return `<article class="match ${picked ? "picked" : ""}"><button class="source-thumb" data-act="open" ${attrs} aria-label="Open ${esc(v.title)}"><img src="${thumb(v.id)}" alt="" loading="lazy"></button><div class="stack">
    ${picked ? '<span class="pick-tag">Agent pick · audience fit</span>' : ""}${button("open", esc(v.title), attrs + ' class="title"')}<small>${esc(v.handle)} · ${count(v.views)} views <span class="badge">${esc(scoreLabel(v))}</span></small>
    <small>${evidence(v)}</small>${(v.score_raw ?? 0) < f.min_score ? "<small>Now below the original cutoff</small>" : ""}<div class="row">${draftButton(v.id, attrs)}${competitorButton(v, run.id)}${button("save-toggle", saved ? "Saved reference" : "Save reference", attrs + ' aria-pressed="' + !!saved + '"')}</div></div></article>`;
      })
      .join("") ||
    '<div class="empty"><h3>No matches for this search</h3><p class="hint">Try a wider date window, a lower score, or another creator.</p></div>'
  }${relatedPanel(run.related || [])}${(run.warnings || []).map((w) => "<small>" + esc(w) + "</small>").join("")}</section>`;
}
function sourceTile(source, run) {
  const attrs = `data-id="${esc(source.id)}" data-run="${esc(run || "")}"`;
  return `<div class="source-tile"><img src="${thumb(source.id)}" alt="" loading="lazy"><div class="stack"><h3>${esc(source.title)}</h3><small>${esc(source.handle)} · ${esc(scoreLabel(source))}</small><div>${button("open", "Open source", attrs)}</div></div></div>`;
}
function draftButton(vid, attrs) {
  const existing = data.ideas.find(
    (d) => d.source.id === vid && d.status !== "awaiting_pitch",
  );
  return button("develop", "Explore ideas", attrs + ' class="primary"') +
    (existing ? button("open-draft", "Open saved idea", `data-id="${esc(existing.id)}"`) : "");
}
function ideaPage() {
  const drafts = focusedIdea
    ? data.ideas.filter((d) => d.id === focusedIdea)
    : data.ideas.filter((d) => d.status !== "awaiting_pitch");
  const legacy = focusedIdea
    ? []
    : data.ideas.filter((d) => d.status === "awaiting_pitch");
  return (
    '<div class="stack idea-list">' +
    (!focusedIdea ? '<details class="panel topic-idea"><summary>Explore a new idea</summary>' +
      form("explore-topic", '<label>Topic or rough title<input name="topic" maxlength="500" required placeholder="What would you like to make a video about?"></label><div><button type="submit" class="primary">Explore ideas</button></div>', "stack") + "</details>" : "") +
    (legacy.length
      ? `<details class="panel"><summary>Earlier saved sources · ${legacy.length}</summary>${legacy.map((d) => sourceTile(d.source, d.run) + draftButton(d.source.id, `data-id="${esc(d.source.id)}" data-run="${esc(d.run || "")}"`)).join("")}</details>`
      : "") +
    (focusedIdea
      ? "<div>" + button("all-ideas", "← All ideas") + "</div>"
      : "") +
    drafts
      .map((d) => {
        const attrs = `data-id="${esc(d.id)}" data-revision="${esc(d.revision)}"`;
        const pending = d.status === "awaiting_pitch";
        const actions =
          (!focusedIdea ? button("open-draft", "Open idea", attrs) : "") +
          (pending
            ? draftButton(
                d.source.id,
                `data-id="${esc(d.source.id)}" data-run="${esc(d.run || "")}"`,
              )
            : button("edit-draft", "Edit idea", attrs) +
              button("revision-prompt", "Revise in chat", attrs)) +
          button("discard-draft", "Discard", attrs);
        if (editingIdea === d.id) {
          return form(
            "edit-idea",
            `<h2>Edit draft</h2><input type="hidden" name="id" value="${esc(d.id)}"><input type="hidden" name="revision" value="${esc(d.revision)}">
        <label>Working title<input name="title" maxlength="200" required value="${esc(d.title)}"></label>
        <label>Opening hook<textarea name="hook" maxlength="1200" required>${esc(d.hook)}</textarea></label>
        <label>What I’ll demonstrate<textarea name="demo" maxlength="2000" required>${esc(d.demo)}</textarea></label>
        <div class="row"><button type="submit" class="primary">Save changes</button>${button("cancel-edit", "Cancel")}</div>`,
          );
        }
        const pitch = pending
          ? `<h2>Draft from ${esc(d.source.title)}</h2><p>${"Click Explore ideas to get three angles for this source."}</p>`
          : `<div><small>Working title</small><h2>${esc(d.title)}</h2></div><div><small>Opening hook</small><p>${esc(d.hook)}</p></div>
      <div><small>What I’ll demonstrate</small><p>${esc(d.demo)}</p></div>`;
        return `<article class="panel"><div class="spread"><span class="pick-tag">${pending ? "Saved source from earlier version" : "Saved idea"}</span><div class="row">${actions}</div></div>
      ${pitch}${d.source.kind === "topic" ? "<h3>Starting topic</h3><p>" + esc(d.source.title) + "</p>" : "<h3>Source video</h3>" + sourceTile(d.source, d.run)}${d.provenance?.own_video ? "<h3>Your channel reference</h3>" + sourceTile(d.provenance.own_video, "") : ""}</article>`;
      })
      .join("") +
    (!drafts.length
      ? focusedIdea
        ? '<div class="empty"><h2>This draft is no longer on the board</h2></div>'
        : '<div class="empty"><h2>Start your first idea</h2><p class="hint">Explore a topic above or pick a video in Outliers. Your agent saves the angle you choose.</p></div>'
      : "") +
    "</div>"
  );
}

function watchResults() {
  const followed = new Set(data.watch.map(c => c.handle));
  const terms = watchQuery.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const rows = data.videos.filter(v => {
    const text = [v.title, ...(v.topics || [])].join(" ").toLowerCase();
    return followed.has(v.handle) && (!watchHandle || v.handle === watchHandle) &&
      (watchKind === "all" || v.kind === watchKind) &&
      (!+watchDays || (v.age != null && v.age <= +watchDays)) &&
      (!+watchScore || (v.score_raw ?? v.score ?? 0) >= +watchScore) &&
      terms.every(term => text.includes(term));
  });
  return `<small>${rows.length} matching uploads</small>` + videoGrid(rows,
    followed.size ? "No imported uploads match. Try a wider filter or check for new uploads." :
    "Follow your first creator to start this feed.");
}
function creatorProfile(c, inFeed = false) {
  const handle = `data-handle="${esc(c.handle)}"`;
  const initial = esc((c.name || c.handle).replace(/^@/, "").slice(0, 1));
  const photo = /^https:\/\/(yt3\.googleusercontent\.com|yt3\.ggpht\.com)\/[a-zA-Z0-9_=/.-]+$/.test(c.avatar || "");
  const imported = data.videos.filter(v => v.handle === c.handle).length;
  return `<article class="panel creator-profile"><div class="creator-head">
    <span class="creator-photo" aria-hidden="true">${initial}${photo ? '<img referrerpolicy="no-referrer" loading="lazy" alt="" src="' + esc(c.avatar) + '">' : ""}</span>
    <div><h3>${esc(c.name || c.handle)}</h3><small>${esc(c.handle)}</small></div></div>
    <p>${c.subscribers == null ? "Subscribers unavailable" : count(c.subscribers) + " subscribers"} · ${c.uploads == null ? "Channel total unavailable" : number(c.uploads) + " channel uploads"} · ${imported} on your board</p>
    ${!inFeed && c.evidence ? '<details><summary>Why you followed</summary><p>' + esc(c.reason) + '</p>' + sourceTile(c.current_evidence || c.evidence, "") + '</details>' : ""}
    <div class="row">${!inFeed ? button("channel-videos", "View videos", handle) : ""}
    ${button("check-uploads", "Check for new uploads", handle)}
    ${!inFeed ? button("unfollow", "Unfollow", handle) : ""}</div></article>`;
}
function watchlist() {
  const followed = new Set(data.watch.map((c) => c.handle));
  const followForm = form(
    "follow",
    '<h2>Add a creator</h2><label>YouTube handle or channel URL<input name="handle" required placeholder="@creator" maxlength="200"></label><div><button type="submit" class="primary">Follow creator</button></div>',
  );
  const suggestForm = form(
    "suggest",
    `<h2>Suggest competitors</h2><label>Topic or niche<input name="topic" maxlength="500" placeholder="${esc(data.brand.topics || "e.g. video editing for creators")}"></label><div><button type="submit">Find creators</button></div>`,
  );
  const tabs = subtabs(
    "watch-tab",
    [
      ["videos", "Video feed"],
      ["creators", "Creators"],
    ],
    watchTab,
  );
  if (watchTab === "videos") {
    if (!followed.has(watchHandle)) watchHandle = "";
    const selected = data.watch.find(c => c.handle === watchHandle);
    return tabs + '<div class="stack"><div class="spread"><h2>Creator feed</h2>' +
      button("watch-creators", "Find or add creators") + '</div>' +
      (selected ? creatorProfile(selected, true) : "") +
      '<div class="control-panel watch-filters">' +
      menu("Creator", "watch-creator", [["", "All creators"], ...data.watch.map(c => [c.handle, c.name || c.handle])], watchHandle) +
      menu("Published", "watch-days", [["0","Any time"],["7","Last 7 days"],["30","Last 30 days"],["90","Last 90 days"],["365","Last year"]], watchDays) +
      `<label>Title or topic<input id="watch-query" type="search" maxlength="500" value="${esc(watchQuery)}" placeholder="Search imported videos"></label>` +
      menu("Format", "watch-kind", formats, watchKind) +
      menu("Minimum score", "watch-score", [["0","Any score"],["2","2× or more"],["5","5× or more"],["10","10× or more"]], watchScore) +
      '</div><div class="stack" id="watch-results">' + watchResults() + '</div></div>';
  }
  return (
    tabs +
    `<div class="stack"><div class="cols">${followForm}${suggestForm}</div>
 ${data.suggestions.some((s) => !followed.has(s.handle)) ? "<h2>Suggested creators</h2>" : ""}
 ${data.suggestions
   .filter((s) => !followed.has(s.handle))
   .map(
     (s) =>
       `<div class="listrow"><div><h3>${esc(s.handle)}</h3><small>Matches “${esc(s.topic)}” · ${esc(s.example)}</small><p>${esc(s.reason || "")}</p>${s.evidence ? "<small>" + evidence(data.videos.find((v) => v.id === s.video) || s.evidence) + "</small>" : ""}</div><div class="row">${s.video ? link(watch(s.video), "Example") : ""}${button("follow", "Follow creator", `data-handle="${esc(s.handle)}"`)}</div></div>`,
   )
   .join("")}
 <h2>Following · ${data.watch.length}</h2>${data.watch.length ? data.watch.map(c => creatorProfile(c)).join("") : '<p class="hint">Channels you follow will appear here.</p>'}</div>`
  );
}
function brandKit() {
  const b = data.brand,
    c = b.profile || {};
  const profile = form(
    "brand",
    `<h2>Audience and topics</h2><input type="hidden" name="revision" value="${esc(b.revision || 0)}"><label>Who do you create for?<textarea name="audience" maxlength="2000">${esc(b.audience)}</textarea></label><label>Goal for your next videos<textarea name="goal" maxlength="2000" placeholder="What do you want these videos to achieve?">${esc(b.goal)}</textarea></label><label>Research topics<textarea name="topics" maxlength="2000">${esc(b.topics)}</textarea></label><label>Formats<textarea name="formats" maxlength="2000">${esc(b.formats)}</textarea></label><label>Opening style<textarea name="style" maxlength="2000">${esc(b.style)}</textarea></label><input type="hidden" name="evidence" value="${esc((b.evidence || []).join(" "))}"><div><button type="submit" class="primary">Confirm brand kit</button></div>`,
  );
  const sync = form(
    "brand-sync",
    `<h2>Your YouTube channel</h2><label>Channel handle<input name="handle" value="${esc(b.handle)}" placeholder="@yourchannel" required></label>${c.checked ? '<p class="hint">' + count(c.subscribers) + " subscribers · " + count(c.views) + " views · " + count(c.uploads) + " uploads<br>Checked " + stamp(c.checked) + "</p>" : ""}<div><button type="submit">Research channel</button></div>`,
  );
  const site = form(
    "site",
    `<h2>Brand website</h2><label>Public website<input type="url" name="site" value="${esc(b.site)}" placeholder="https://example.com" required></label><p class="hint">Map the website and research up to three pages for brand context.</p><div class="row"><button type="submit">Research website</button>${b.crawl_id ? button("collect", "Collect results") : ""}</div>
 ${b.crawl_status ? "<small>" + esc(b.crawl_status) + " · " + (b.links || []).length + " mapped links</small>" : ""}${(b.pages || []).map((p) => "<details><summary>" + esc(p.url) + "</summary><p>" + esc(p.excerpt) + "</p></details>").join("")}`,
  );
  const proposal = b.proposal;
  return `<div class="stack"><section class="panel"><h2>Suggested positioning</h2>${proposal ? ["audience", "topics", "formats", "style"].map((k) => `<p><b>${k}</b> · ${esc(proposal[k])}</p>`).join("") + (proposal.evidence || []).map((id) => button("open", esc(data.videos.find((v) => v.id === id)?.title || id), `data-id="${esc(id)}"`)).join(" ") + (proposal.source_pages || []).map(url => "<p><small>Source page · " + esc(url) + "</small></p>").join("") + button("accept-proposal", "Use suggestion") : "<p>Use your uploaded work as evidence for your audience, topics, formats and opening style.</p>"}<div>${button("brand-prompt", "Get brand research prompt")}</div></section><div class="cols">${profile}${sync}${site}</div></div>`;
}
function settings() {
  const s = data.status,
    label = {
      missing: "No key saved",
      untested: "Key saved, awaiting first fetch",
      verified: "Connection verified",
      denied: "Access denied",
    };
  return `<div class="cols">${form("key", `<h2>Decodo connection</h2><p>${label[s.connection]}</p><small>Last check · ${stamp(s.checked)}</small><a href="https://help.decodo.com/docs/web-data-api-introduction" target="_blank" rel="noopener noreferrer">Get a Web Data API key ↗</a><small>Saved in this folder’s .env file.</small><label>Web Data API key<input type="password" name="key" autocomplete="off" required placeholder="Enter your Decodo key"></label><div><button type="submit" class="primary">Save key</button></div>`)}
 ${form("schedule", `<h2>Morning refresh</h2><p class="hint">Refresh followed channels, topics you explicitly add, and your channel. Each refresh stops at 40 Decodo requests.</p><label>Refresh time<input name="time" type="time" value="${esc(s.daily || "08:00")}" required></label><small>${s.daily ? "Scheduled for " + esc(s.daily) : "Currently off"} · Last refresh ${stamp(s.last_refresh)} · Next ${s.next_refresh ? stamp(s.next_refresh) : "off"}</small>${(s.refresh_errors || []).map((e) => "<small>" + esc(e) + "</small>").join("")}<div class="row"><button type="submit">${s.daily ? "Update schedule" : "Enable daily refresh"}</button>${s.daily ? button("schedule-off", "Turn off") : ""}</div>`)}</div>`;
}
function dialogView(vid) {
  let v = data.videos.find((item) => item.id === vid);
  const snapshot = (data.runs || [])
    .find((r) => r.id === openRun)
    ?.results.find((r) => r.id === vid);

  if (!v) return;
  const draft =
    openId === vid && $("detail").open
      ? $("dialog-body").querySelector("textarea")?.value
      : null;
  openId = vid;
  $("dialog-body").innerHTML =
    `<div class="dialoghead"><div><small>${esc(v.handle)} · ${age(v)}</small><h2>${esc(v.title)}</h2></div>${button("close", icon("close"), 'class="close" aria-label="Close details"')}</div>
 ${playing ? '<iframe class="player" allowfullscreen title="YouTube video" src="https://www.youtube-nocookie.com/embed/' + esc(vid) + '?autoplay=1"></iframe>' : '<img class="preview-image" alt="Video thumbnail" src="' + thumb(vid) + '">'}
 <div class="row">${playing ? "" : button("play", "Play here")}${link(watch(vid), "Watch on YouTube")}${button("detail", "Refresh video details")}${draftButton(vid, `data-id="${esc(vid)}" data-run="${esc(openRun)}"`)}</div>
 <p>${v.views == null ? "Views unavailable" : count(v.views) + " views"} · ${v.duration != null ? span(v.duration) : "Duration unknown"} · ${esc(scoreLabel(v))}</p>
 <small>${evidence(v)} · Checked ${esc(v.evidence_day)}</small>
 ${v.published ? "<small>Published " + esc(v.published) + "</small>" : ""}
 ${snapshot?.at_search ? `<details><summary>At search</summary><p>${evidence(snapshot.at_search)} · ${esc(scoreLabel(snapshot.at_search))}</p></details>` : ""}
 <p>${esc(v.reason)}</p>
 <div class="stack"><h3>Opening hook</h3>${v.hook ? '<p class="quote">' + esc(v.hook) + "</p>" : v.hook_checked ? "<small>No opening captions available.</small>" : "<div>" + button("hook", "Get opening captions") + "</div>"}</div>
 ${form(
   "save",
   `<label>What would you borrow?<textarea name="note" maxlength="3000" placeholder="A title pattern, a thumbnail idea, or an opening line…">${esc(draft ?? v.saved?.note)}</textarea></label>
 ${v.saved ? "<small>Saved " + stamp(v.saved.date) + " · " + count(v.saved.views) + " views at save" + (Number.isFinite(v.saved.score) ? " · " + v.saved.score + "×" : "") + "</small>" : ""}
 <div class="row"><button type="submit" class="primary">${v.saved ? "Save note" : "Save to swipe file"}</button>${competitorButton(v, openRun)}</div>`,
   "stack",
 )}`;
  const feedback = document.createElement("p");
  feedback.id = "dialog-status";
  feedback.setAttribute("role", "status");
  if ($("detail").open) feedback.textContent = $("flash").textContent;
  $("dialog-body").append(feedback);
  if (!$("detail").open) $("detail").showModal();
}
async function send(name, params = {}, after) {
  if (busy) return;
  if (
    data.status.connection === "missing" &&
    [
      "research-stats",
      "check-uploads",
      "topic",
      "suggest",
      "follow",
      "hook",
      "detail",
      "brand-sync",
      "site",
      "refresh",
    ].includes(name)
  ) {
    $("detail").close();
    go("settings");
    notify("Connect your Decodo key to fetch live research.");
    return;
  }
  busy = true;
  const editingTopics = ["add-topic", "remove-topic"].includes(name);
  const searchForm = document.querySelector('form[data-form="run-search"]');
  const draftSearch =
    editingTopics && searchForm
      ? {
          values: Object.fromEntries(new FormData(searchForm)),
          open: searchForm.querySelector(".filter-editor").open,
          dirty: searchForm.dataset.dirty,
        }
      : null;
  let progressRead = false;
  const progress =
    name === "brand-sync"
      ? setInterval(async () => {
          if (progressRead || tab !== "brand" || channelTab !== "videos")
            return;
          progressRead = true;
          try {
            const next = await read();
            if (busy && next.brand.handle) {
              data = next;
              render();
            }
          } catch {
          } finally {
            progressRead = false;
          }
        }, 1500)
      : null;
  let preserveEdit = false;
  notify(
    name === "brand-sync"
      ? "Importing public uploads from Decodo…"
      : name === "topic"
        ? "Searching videos and checking channel comparisons…"
        : "Working…",
  );
  document
    .querySelectorAll('button[type="submit"],[data-act="refresh"]')
    .forEach((b) => (b.disabled = true));
  try {
    const response = await fetch("/api/action", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...accessHeaders(),
      },
      body: JSON.stringify({ name, params }),
    });
    const payload = await response.json();
    if (!response.ok) throw Error(payload.error || "Action failed.");
    const result = payload.result;
    data = await read();
    if (after) after(result);
    notify(
      result?.message ||
        {
          key: "Key saved. Research your channel here or search a topic in Outliers.",
          save: "Saved to swipe file.",
          topic: "Topic research updated.",
          suggest: "Creator suggestions updated.",
        }[name] ||
        "Updated.",
    );
  } catch (err) {
    preserveEdit = name === "edit-idea";
    notify(err.message, true);
    try {
      data = await read();
    } catch {}
  } finally {
    if (progress) clearInterval(progress);
    busy = false;
    if (preserveEdit)
      document
        .querySelectorAll('button[type="submit"],[data-act="refresh"]')
        .forEach((b) => (b.disabled = false));
    else render();
    if (draftSearch) {
      const el = document.querySelector('form[data-form="run-search"]');
      if (el) {
        for (const [key, val] of Object.entries(draftSearch.values))
          if (el.elements[key]) el.elements[key].value = val;
        el.elements.topic.disabled = el.elements.source.value === "watch";
        if (draftSearch.dirty) el.dataset.dirty = "true";
        el.querySelector(".filter-editor").open = draftSearch.open;
        document.querySelector(".topic-editor").open = true;
        updateFilterChips(el);
      }
    }
    if (openId && $("detail").open) dialogView(openId);
  }
}
document.addEventListener("submit", (event) => {
  const el = event.target.closest("form[data-form]");
  if (!el) return;
  event.preventDefault();
  const name = el.dataset.form,
    p = Object.fromEntries(new FormData(el));
  if (name === "explore-topic") {
    send(name, p, (ctx) => openHandoff(ideaPrompt(ctx), "Explore ideas", ctx));
    return;
  }
  if (name === "run-search") {
    if (p.source !== "watch" && !p.topic.trim()) {
      notify("Enter a topic to search.", true);
      return;
    }
    p.age_matched = p.age_matched === "yes";
    p.watchlist = p.source === "watch";
    if (p.watchlist) p.topic = "";
    for (const key of [
      "days",
      "limit",
      "min_score",
      "min_seconds",
      "max_seconds",
    ])
      p[key] = Number(p[key]);
    send("topic", p, () => {
      runView = "";
    });
    return;
  }
  if (name === "topic") {
    p.format = filters.format || "all";
    p.age_matched = filters.comparison === "matched";
    p.days = +filters.days || 30;
    p.min_score = +filters.score;
    p.min_seconds =
      filters.length === "mid" ? 240 : filters.length === "long" ? 1201 : 0;
    p.max_seconds =
      filters.length === "mid" ? 1200 : filters.length === "short" ? 239 : 0;
    p.watchlist = filters.source === "watch" && !p.topic.trim();
    send(name, p, (r) => {
      runView = "";
      filters.source = r.topic ? "t:" + r.topic : "all";
      filters.days = String(p.days);
    });
  } else if (name === "edit-idea") {
    p.revision = Number(p.revision);
    send(name, p, () => {
      editingIdea = "";
    });
  } else if (name === "save") send(name, { ...p, id: openId });
  else if (name === "key")
    send(name, p, () => {
      channelTab = "videos";
      go("brand");
    });
  else send(name, p);
});
document.addEventListener("click", (event) => {
  const b = event.target.closest("button");
  if (!b) return;
  if (b.dataset.nav) {
    if (b.dataset.nav === "outliers") runView = "";
    filters.source = "all";
    go(b.dataset.nav);
    return;
  }
  const { act, id, handle } = b.dataset;
  if (!act) return;
  if (act === "remove-filter") {
    const el = b.closest("form"),
      key = b.dataset.field;
    el.elements[key].value = key === "format" ? "all" : "";
    el.dataset.dirty = "true";
    updateFilterChips(el);
    el.querySelector(".filter-editor summary").focus();
    return;
  }
  if (act === "use-topic") {
    const el = document.querySelector('form[data-form="run-search"]');
    el.elements.source.value = "topic";
    el.elements.topic.disabled = false;
    el.elements.topic.value = b.dataset.topic;
    el.dataset.dirty = "true";
    el.elements.topic.focus();
    return;
  }
  if (act === "remove-topic") {
    send("remove-topic", { topic: b.dataset.topic });
    return;
  }
  if (act === "all-ideas") {
    go("ideas");
    return;
  }
  if (act === "develop") {
    handoffSource = id;
    send("idea-context", { id, run: b.dataset.run || "", explore: true }, (ctx) => {
      if ($("detail").open) $("detail").close();
      openHandoff(ideaPrompt(ctx), "Explore ideas", ctx);
    });
    return;
  }
  if (act === "close-prompt") {
    $("handoff").close();
    return;
  }
  if (act === "copy-prompt") {
    const field = $("prompt-text");
    field.focus();
    field.select();
    if (navigator.clipboard)
      navigator.clipboard
        .writeText(field.value)
        .then(
          () =>
            ($("copy-feedback").textContent =
              "Copied. Paste into your agent chat."),
        )
        .catch(
          () =>
            ($("copy-feedback").textContent =
              "Prompt selected. Use your copy shortcut."),
        );
    else
      $("copy-feedback").textContent =
        "Prompt selected. Use your copy shortcut.";
    return;
  }
  if (act === "revision-prompt") {
    if (!/^[a-f0-9]{32}$/.test(id)) return notify("Invalid idea reference.", true);
    openHandoff(
      "Revise my Research Board idea " +
        id +
        ". Read its current fields and revision, ask which change I want, and save with edit-idea using that revision.",
      "Revise idea",
    );
    return;
  }
  if (act === "brand-prompt") {
    openHandoff(
      "Read my Research Board channel-report and brand. Inspect representative uploads, fetch available opening captions for style evidence, and propose audience, topics, formats and style using brand-proposal with --evidence followed by quoted space-separated own video IDs. Leave my confirmed kit intact.",
      "Research my Brand kit",
    );
    return;
  }
  if (act === "accept-proposal") {
    send("brand", {
      ...Object.fromEntries(["audience", "topics", "formats", "style"]
        .filter(key => Object.hasOwn(data.brand.proposal, key))
        .map(key => [key, data.brand.proposal[key]])),
      revision: data.brand.revision || 0,
      ...(Array.isArray(data.brand.proposal.source_pages) && data.brand.proposal.source_pages.length
        ? {pages: data.brand.proposal.source_pages.join(" ")} : {}),
      ...(Array.isArray(data.brand.proposal.evidence) && data.brand.proposal.evidence.length
        ? {evidence: data.brand.proposal.evidence.join(" ")} : {}),
    });
    return;
  }
  if (act === "channel-tab") {
    channelTab = b.dataset.key;
    if (b.dataset.all) videoQuery = "";
    saveChannelView();
    render();
    return;
  }
  if (act === "watch-creators" || act === "watch-tab") {
    watchTab = b.dataset.key || "creators";
    render();
    return;
  }
  if (act === "refresh-channel") {
    send("brand-sync", { handle: data.brand.handle });
    return;
  }
  if (act === "research-stats") {
    send(act, { id });
    return;
  }
  if (act === "open-draft" || act === "edit-draft") {
    send("open-idea", { id }, (d) => {
      if ($("detail").open) $("detail").close();
      tab = "ideas";
      focusedIdea = d.id;
      editingIdea = act === "edit-draft" ? d.id : "";
      history.pushState(null, "", "#ideas/" + d.id);
      window.scrollTo(0, 0);
    });
    return;
  }
  if (act === "cancel-edit") {
    editingIdea = "";
    render();
    return;
  }
  if (act === "discard-draft") {
    if (
      confirm("Discard this draft? Its source video stays in Research Board.")
    )
      send("discard-idea", { id, revision: Number(b.dataset.revision) }, () =>
        go("ideas"),
      );
    return;
  }
  if (act === "filter-panel") {
    filtersOpen = !filtersOpen;
    render();
    document.querySelector(".filter-toggle")?.focus();
  } else if (act === "open") {
    playing = false;
    openRun = b.dataset.run || "";
    if (tab === "brand") saveChannelView(id);
    dialogView(id);
  } else if (act === "close") $("detail").close();
  else if (act === "play") {
    playing = true;
    dialogView(openId);
  } else if (act === "reset") {
    filters = {
      source: "all",
      days: "0",
      length: "all",
      score: "0",
      sort: "score",
    };
    render();
  } else if (act === "connect" || act === "watch")
    go(act === "connect" ? "settings" : "watchlist");
  else if (act === "save-toggle")
    send(data.videos.find((v) => v.id === id).saved ? "unsave" : "save", {
      id,
    });
  else if (act === "channel-videos") {
    watchTab = "videos";
    watchHandle = handle;
    watchDays = watchScore = "0";
    watchKind = "all";
    watchQuery = "";
    render();
    document.querySelector("[data-menu=watch-creator]")?.focus();
  } else if (act === "follow" || act === "unfollow" || act === "check-uploads")
    send(act, { handle, id, run: b.dataset.run });
  else if (act === "collect") send("site", { collect: true });
  else if (act === "schedule-off") send("schedule", { off: true });
  else if (act === "detail" || act === "hook") send(act, { id: openId });
  else if (act === "refresh") send(act, { details: filters.length !== "all" });
});
document.addEventListener("change", (event) => {
  if (event.target.id === "run-choice") {
    runView = event.target.value;
    render();
    return;
  }
  if (event.target.closest('form[data-form="run-search"]')) {
    const el = event.target.form;
    el.dataset.dirty = "true";
    el.elements.topic.disabled = el.elements.source.value === "watch";
    if (event.target.tagName === "SELECT") updateFilterChips(el);
  }
  const menuKey = event.target.dataset.menu;
  if (menuKey) {
    const val = event.target.value;
    if (menuKey === "channel-score") channelScore = val;
    if (menuKey === "format") channelKind = val;
    if (menuKey === "channel-sort") channelSort = val;
    if (menuKey === "watch-creator") watchHandle = val;
    if (menuKey === "watch-days") watchDays = val;
    if (menuKey === "watch-score") watchScore = val;
    if (menuKey === "watch-kind") watchKind = val;
    if (tab === "brand") saveChannelView();
    render();
    document.querySelector('[data-menu="' + menuKey + '"]')?.focus();
    return;
  }
  const k = event.target.dataset.filter;
  if (k) {
    filters[k] = event.target.value;
    render();
    document.querySelector('[data-filter="' + k + '"]')?.focus();
  }
});
$("detail").addEventListener("close", () => {
  if (tab === "brand" && location.hash.startsWith("#channel"))
    saveChannelView();
  openId = "";
  playing = false;
  $("dialog-body").innerHTML = "";
});
$("handoff").addEventListener("close", () => {
  document
    .querySelector(
      '[data-act="develop"][data-id="' + CSS.escape(handoffSource) + '"]',
    )
    ?.focus();
});
document.addEventListener("input", (e) => {
  if (e.target.id === "watch-query") {
    watchQuery = e.target.value;
    $("watch-results").innerHTML = watchResults();
    return;
  }
  if (e.target.id === "video-query") {
    videoQuery = e.target.value;
    saveChannelView();
    render();
    const input = $("video-query");
    input.focus();
    input.setSelectionRange(videoQuery.length, videoQuery.length);
  }
});
let syncing = false;
document.addEventListener("input", (event) => {
  const form = event.target.closest("form");
  if (form) form.dataset.dirty = "true";
  if (form?.dataset.form === "run-search") updateFilterChips(form);
});
async function syncFromAgent() {
  if (
    !data ||
    syncing ||
    busy ||
    document.hidden ||
    $("handoff").open ||
    $("detail").open ||
    document.activeElement.closest("form") ||
    document.querySelector('form[data-dirty="true"]')
  )
    return;
  syncing = true;
  try {
    const next = await read();
    if (
      !busy &&
      !$("detail").open &&
      !document.querySelector('form[data-dirty="true"]') &&
      JSON.stringify(next) !== JSON.stringify(data)
    ) {
      data = next;
      render();
    }
  } catch {
    // Keep the last loaded board visible during a temporary server outage.
  } finally {
    syncing = false;
  }
}
window.addEventListener("focus", syncFromAgent);
window.setInterval(syncFromAgent, 8000);
update().catch((err) => notify(err.message, true));
