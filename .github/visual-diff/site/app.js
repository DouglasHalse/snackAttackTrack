/* Snack Attack Track visual diff dashboard.
 *
 * Data contract (paths relative to the site root):
 *   prs.json                    index of open pull requests
 *   pr/<number>/data.json       per-PR screen manifest
 *   pr/<number>/<image path>    screenshots referenced by the manifest
 *
 * Routes are hash based so the site works from GitHub Pages project URLs:
 *   #/                          index
 *   #/pr/<number>               pull request view (first screen)
 *   #/pr/<number>/<screen id>   specific screen
 */
(function () {
  "use strict";

  var STATUS_LABELS = {
    changed: "Changed",
    added: "Added",
    removed: "Removed",
    unchanged: "Unchanged",
  };
  var STATUS_ORDER = { changed: 0, added: 1, removed: 2, unchanged: 3 };
  var MODES = [
    ["slider", "Slider"],
    ["side", "Side by side"],
    ["diff", "Diff"],
  ];

  var appEl = document.getElementById("app");
  var indexState = { data: null, promise: null };
  var prCache = new Map();
  var view = null;
  var ui = { mode: "slider" };
  var renderToken = 0;

  /* ---------- DOM helpers ---------- */

  function append(parent, child) {
    if (child === null || child === undefined || child === false) {
      return;
    }
    if (Array.isArray(child)) {
      child.forEach(function (item) {
        append(parent, item);
      });
      return;
    }
    parent.appendChild(
      child instanceof Node ? child : document.createTextNode(String(child))
    );
  }

  function h(tag, attrs) {
    var node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (key) {
        var value = attrs[key];
        if (value === null || value === undefined || value === false) {
          return;
        }
        if (key === "class") {
          node.className = value;
        } else if (key === "dataset") {
          Object.assign(node.dataset, value);
        } else if (key === "style" && typeof value === "object") {
          Object.keys(value).forEach(function (prop) {
            if (prop.indexOf("--") === 0) {
              node.style.setProperty(prop, value[prop]);
            } else {
              node.style[prop] = value[prop];
            }
          });
        } else if (key.slice(0, 2) === "on" && typeof value === "function") {
          node.addEventListener(key.slice(2), value);
        } else {
          node.setAttribute(key, value === true ? "" : String(value));
        }
      });
    }
    for (var i = 2; i < arguments.length; i++) {
      append(node, arguments[i]);
    }
    return node;
  }

  function replaceChildren(node, children) {
    node.textContent = "";
    append(node, children);
  }

  /* ---------- Formatting ---------- */

  function shortSha(sha) {
    return sha ? String(sha).slice(0, 7) : "?";
  }

  function formatInt(value) {
    return Number(value || 0).toLocaleString("en-US");
  }

  function formatPct(value) {
    return Number(value || 0).toFixed(2) + "%";
  }

  function absoluteTime(iso) {
    if (!iso) {
      return "";
    }
    var date = new Date(iso);
    if (isNaN(date.getTime())) {
      return String(iso);
    }
    return date.toLocaleString(undefined, {
      day: "numeric",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function relativeTime(iso) {
    if (!iso) {
      return "";
    }
    var then = new Date(iso).getTime();
    if (isNaN(then)) {
      return String(iso);
    }
    var seconds = Math.round((Date.now() - then) / 1000);
    if (seconds < 45) {
      return "just now";
    }
    var minutes = Math.round(seconds / 60);
    if (minutes < 60) {
      return minutes + (minutes === 1 ? " minute ago" : " minutes ago");
    }
    var hours = Math.round(minutes / 60);
    if (hours < 24) {
      return hours + (hours === 1 ? " hour ago" : " hours ago");
    }
    var days = Math.round(hours / 24);
    if (days < 30) {
      return days + (days === 1 ? " day ago" : " days ago");
    }
    return absoluteTime(iso);
  }

  /* ---------- Data loading ---------- */

  function fetchJson(url) {
    return fetch(url, { cache: "no-cache" }).then(function (response) {
      if (!response.ok) {
        var error = new Error("HTTP " + response.status + " for " + url);
        error.status = response.status;
        throw error;
      }
      return response.json();
    });
  }

  function loadIndex() {
    if (!indexState.promise) {
      indexState.promise = fetchJson("prs.json").then(function (data) {
        indexState.data = data;
        return data;
      });
      indexState.promise.catch(function () {
        indexState.promise = null;
      });
    }
    return indexState.promise;
  }

  function prBase(number, entry) {
    if (entry && entry.state === "merged") {
      return "archive/" + encodeURIComponent(number) + "/";
    }
    return "pr/" + encodeURIComponent(number) + "/";
  }

  function loadPr(number) {
    if (!prCache.has(number)) {
      var promise = loadIndex().then(function (index) {
        var list = index.prs || [];
        var entry = null;
        for (var i = 0; i < list.length; i++) {
          if (String(list[i].number) === String(number)) {
            entry = list[i];
            break;
          }
        }
        var base = prBase(number, entry);
        return fetchJson(base + "data.json").then(function (data) {
          return { data: data, base: base, entry: entry };
        });
      });
      promise.catch(function () {
        prCache.delete(number);
      });
      prCache.set(number, promise);
    }
    return prCache.get(number);
  }

  /* ---------- Routing ---------- */

  function parseRoute() {
    var raw = location.hash.replace(/^#\/?/, "");
    var parts = raw
      .split("/")
      .filter(Boolean)
      .map(function (part) {
        try {
          return decodeURIComponent(part);
        } catch (err) {
          return part;
        }
      });
    if (parts[0] === "pr" && parts[1]) {
      return { view: "pr", number: parts[1], screen: parts[2] || null };
    }
    return { view: "index" };
  }

  function render() {
    var token = ++renderToken;
    var route = parseRoute();
    var work = route.view === "pr" ? renderPr(route) : renderIndex();
    work.catch(function (error) {
      if (token !== renderToken) {
        return;
      }
      renderError(error);
    });
  }

  window.addEventListener("hashchange", render);

  /* ---------- Index view ---------- */

  function renderIndex() {
    view = null;
    return loadIndex().then(function (data) {
      document.title = "Snack Attack Track — Visual diff";
      var prs = (data.prs || []).slice().sort(function (a, b) {
        return Number(b.number) - Number(a.number);
      });
      var open = prs.filter(function (pr) {
        return (pr.state || "open") !== "merged";
      });
      var merged = prs.filter(function (pr) {
        return pr.state === "merged";
      });

      var fragment = document.createDocumentFragment();
      fragment.appendChild(h("h1", null, "Pull requests"));
      fragment.appendChild(
        h(
          "p",
          { class: "lede" },
          "Screens rendered from the base and head commits of each pull request. Open one to compare before and after."
        )
      );
      fragment.appendChild(
        h("h2", { class: "section-title" }, "Open (" + open.length + ")")
      );

      if (!open.length) {
        fragment.appendChild(
          h(
            "div",
            { class: "empty compact" },
            "No open pull requests have visual diff data."
          )
        );
      } else {
        var list = h("div", { class: "pr-list" });
        open.forEach(function (pr) {
          list.appendChild(prCard(pr));
        });
        fragment.appendChild(list);
      }

      if (merged.length) {
        fragment.appendChild(
          h("h2", { class: "section-title" }, "Merged (" + merged.length + ")")
        );
        var mergedList = h("div", { class: "pr-list" });
        merged.forEach(function (pr) {
          mergedList.appendChild(prCard(pr));
        });
        fragment.appendChild(mergedList);
      }

      if (data.generated) {
        fragment.appendChild(
          h(
            "p",
            { class: "lede", style: { marginTop: "22px", marginBottom: "0" } },
            "Dashboard updated " + relativeTime(data.generated) + "."
          )
        );
      }

      replaceChildren(appEl, fragment);
    });
  }

  function prCard(pr) {
    var changed = Number(pr.changed || 0);
    var added = Number(pr.added || 0);
    var removed = Number(pr.removed || 0);
    var total = Number(pr.total || 0);

    var badges = h("div", { class: "pr-card-badges" });
    if (changed) {
      badges.appendChild(h("span", { class: "badge changed" }, changed + " changed"));
    }
    if (added) {
      badges.appendChild(h("span", { class: "badge added" }, added + " added"));
    }
    if (removed) {
      badges.appendChild(h("span", { class: "badge removed" }, removed + " removed"));
    }
    if (!changed && !added && !removed) {
      badges.appendChild(h("span", { class: "badge unchanged" }, "No visual changes"));
    }
    if (total) {
      badges.appendChild(
        h("span", { class: "badge" }, total + (total === 1 ? " screen" : " screens"))
      );
    }
    if (pr.state === "merged") {
      badges.appendChild(h("span", { class: "badge merged" }, "Merged"));
    }

    var metaParts = [];
    if (pr.branch) {
      metaParts.push(pr.branch);
    }
    if (pr.baseSha || pr.headSha) {
      metaParts.push(shortSha(pr.baseSha) + " → " + shortSha(pr.headSha));
    }
    if (pr.state === "merged" && pr.mergedAt) {
      metaParts.push("merged " + relativeTime(pr.mergedAt));
    } else if (pr.updated) {
      metaParts.push("updated " + relativeTime(pr.updated));
    }

    return h(
      "a",
      { class: "pr-card", href: "#/pr/" + encodeURIComponent(pr.number) },
      h("span", { class: "pr-card-num" }, "#" + pr.number),
      h(
        "span",
        { class: "pr-card-body" },
        h("span", { class: "pr-card-title" }, pr.title || "Pull request #" + pr.number),
        h("span", { class: "pr-card-meta" }, metaParts.join(" · "))
      ),
      badges
    );
  }

  /* ---------- PR view ---------- */

  function orderScreens(screens) {
    return screens.slice().sort(function (a, b) {
      var orderA = STATUS_ORDER[a.status] !== undefined ? STATUS_ORDER[a.status] : 9;
      var orderB = STATUS_ORDER[b.status] !== undefined ? STATUS_ORDER[b.status] : 9;
      if (orderA !== orderB) {
        return orderA - orderB;
      }
      if (a.status === "unchanged" || b.status === "unchanged") {
        return 0;
      }
      return Number(b.changedPct || 0) - Number(a.changedPct || 0);
    });
  }

  function countStatuses(screens) {
    var counts = { changed: 0, added: 0, removed: 0, unchanged: 0 };
    screens.forEach(function (screen) {
      if (counts[screen.status] !== undefined) {
        counts[screen.status] += 1;
      }
    });
    return counts;
  }

  function renderPr(route) {
    return loadPr(route.number).then(function (loaded) {
      if (view && view.number === String(loaded.data.number)) {
        selectScreen(route.screen);
        return;
      }
      buildPrView(loaded.data, loaded.base, loaded.entry);
      selectScreen(route.screen);
    });
  }

  function badge(status) {
    var label = STATUS_LABELS[status] || status;
    return h("span", { class: "badge " + status }, label);
  }

  function countsBadges(counts) {
    var wrapper = document.createDocumentFragment();
    if (counts.changed) {
      wrapper.appendChild(h("span", { class: "badge changed" }, counts.changed + " changed"));
    }
    if (counts.added) {
      wrapper.appendChild(h("span", { class: "badge added" }, counts.added + " added"));
    }
    if (counts.removed) {
      wrapper.appendChild(h("span", { class: "badge removed" }, counts.removed + " removed"));
    }
    if (!counts.changed && !counts.added && !counts.removed) {
      wrapper.appendChild(h("span", { class: "badge unchanged" }, "No visual changes"));
    }
    return wrapper;
  }

  function screenDetail(screen) {
    if (screen.status === "changed") {
      return formatPct(screen.changedPct) + " changed";
    }
    if (screen.status === "added") {
      return "New screen";
    }
    if (screen.status === "removed") {
      return "Screen removed";
    }
    return "No changes";
  }

  function buildPrView(data, base, entry) {
    var number = String(data.number);
    var ordered = orderScreens(data.screens || []);
    var counts = countStatuses(ordered);
    var isMerged = Boolean(entry && entry.state === "merged");
    var els = {};

    document.title = "#" + number + " · Snack Attack Track visual diff";

    var meta = h("div", { class: "pr-meta" });
    if (data.branch) {
      meta.appendChild(h("span", null, data.branch));
    }
    if (data.baseSha || data.headSha) {
      meta.appendChild(
        h(
          "span",
          { class: "meta-dot" },
          h("code", null, shortSha(data.baseSha)),
          " → ",
          h("code", null, shortSha(data.headSha))
        )
      );
    }
    if (data.generated) {
      meta.appendChild(
        h(
          "span",
          { class: "meta-dot", title: absoluteTime(data.generated) },
          "generated " + relativeTime(data.generated)
        )
      );
    }
    if (isMerged && entry.mergedAt) {
      meta.appendChild(
        h(
          "span",
          { class: "meta-dot", title: absoluteTime(entry.mergedAt) },
          "merged " + relativeTime(entry.mergedAt)
        )
      );
    }

    var header = h(
      "div",
      { class: "pr-head" },
      h(
        "div",
        null,
        h(
          "div",
          { class: "pr-title-row" },
          h("h1", null, h("span", { class: "pr-title-num" }, "#" + number + " "), data.title || "Pull request")
        ),
        meta
      ),
      h(
        "div",
        { class: "pr-head-badges" },
        isMerged ? h("span", { class: "badge merged" }, "Merged") : null,
        countsBadges(counts),
        data.prUrl
          ? h(
              "a",
              { class: "gh-button", href: data.prUrl, target: "_blank", rel: "noopener" },
              "Open on GitHub ↗"
            )
          : null
      )
    );

    var changedScreens = ordered.filter(function (screen) {
      return screen.status !== "unchanged";
    });
    var unchangedScreens = ordered.filter(function (screen) {
      return screen.status === "unchanged";
    });

    var sidebar = h("aside", { class: "sidebar", "aria-label": "Screens" });
    function addScreenItem(parent, screen) {
      var thumbSrc = screen.after || screen.before;
      parent.appendChild(
        h(
          "button",
          {
            class: "screen-item",
            type: "button",
            title: screen.name || screen.id,
            dataset: { screen: screen.id },
            onclick: function () {
              navigateScreen(screen.id);
            },
          },
          h("span", { class: "thumb" }, thumbSrc ? h("img", { src: base + thumbSrc, alt: "" }) : null),
          h(
            "span",
            { class: "screen-meta" },
            h("span", { class: "screen-name" }, screen.name || screen.id),
            h("span", { class: "screen-detail" }, screenDetail(screen))
          ),
          h("span", { class: "status-dot " + screen.status, "aria-hidden": "true" })
        )
      );
    }

    var unchangedDetails = null;
    if (changedScreens.length) {
      sidebar.appendChild(h("div", { class: "group-label" }, "Changed (" + changedScreens.length + ")"));
      changedScreens.forEach(function (screen) {
        addScreenItem(sidebar, screen);
      });
    }
    if (unchangedScreens.length) {
      unchangedDetails = h("details", {
        class: "unchanged-group",
        open: changedScreens.length === 0 ? true : null,
      });
      unchangedDetails.appendChild(
        h("summary", { class: "group-label" }, "Unchanged (" + unchangedScreens.length + ")")
      );
      unchangedScreens.forEach(function (screen) {
        addScreenItem(unchangedDetails, screen);
      });
      sidebar.appendChild(unchangedDetails);
    }

    els.viewerHead = h("div", { class: "viewer-head" });
    els.stageWrap = h("div", { class: "stage-wrap" });
    els.foot = h("div", { class: "viewer-foot" });
    var viewer = h(
      "section",
      { class: "viewer", "aria-label": "Screen comparison" },
      els.viewerHead,
      els.stageWrap,
      els.foot
    );

    var content = document.createDocumentFragment();
    content.appendChild(h("a", { class: "back-link", href: "#/" }, "← All pull requests"));
    content.appendChild(header);
    if (!changedScreens.length) {
      content.appendChild(
        h("div", { class: "notice" }, "No visual changes detected for this pull request.")
      );
    }
    if (!ordered.length) {
      content.appendChild(
        h("div", { class: "empty" }, "No screens were captured for this pull request.")
      );
    } else {
      content.appendChild(h("div", { class: "workspace" }, sidebar, viewer));
    }
    replaceChildren(appEl, content);

    els.sidebar = sidebar;
    els.unchangedDetails = unchangedDetails;
    view = {
      number: number,
      data: data,
      ordered: ordered,
      els: els,
      screenId: null,
      split: 50,
      base: base,
    };
  }

  function prHash(screenId) {
    var base = "#/pr/" + encodeURIComponent(view.number);
    return screenId ? base + "/" + encodeURIComponent(screenId) : base;
  }

  function navigateScreen(screenId) {
    if (!view) {
      return;
    }
    var target = prHash(screenId);
    if (location.hash === target) {
      selectScreen(screenId);
    } else {
      location.hash = target;
    }
  }

  function findScreen(screenId) {
    if (!view) {
      return null;
    }
    for (var i = 0; i < view.ordered.length; i++) {
      if (view.ordered[i].id === screenId) {
        return view.ordered[i];
      }
    }
    return null;
  }

  function selectScreen(screenId) {
    if (!view) {
      return;
    }
    var screen = findScreen(screenId) || view.ordered[0];
    if (!screen) {
      return;
    }
    if (view.screenId !== screen.id) {
      view.screenId = screen.id;
      view.split = 50;
    }

    var items = view.els.sidebar.querySelectorAll(".screen-item");
    items.forEach(function (item) {
      var active = item.dataset.screen === screen.id;
      item.classList.toggle("active", active);
      if (active) {
        item.setAttribute("aria-current", "true");
        if (view.els.unchangedDetails && item.closest("details")) {
          view.els.unchangedDetails.open = true;
        }
      } else {
        item.removeAttribute("aria-current");
      }
    });

    document.title = (screen.name || screen.id) + " · #" + view.number + " · Snack Attack Track visual diff";
    renderViewer(screen);
  }

  function setMode(mode) {
    ui.mode = mode;
    var screen = view ? findScreen(view.screenId) : null;
    if (screen) {
      renderViewer(screen);
    }
  }

  function screenInfoText(screen) {
    var size = (screen.width || "?") + "×" + (screen.height || "?");
    if (screen.status === "changed") {
      var parts = [
        formatPct(screen.changedPct) + " changed",
        formatInt(screen.changedPixels) + " px",
      ];
      if (Array.isArray(screen.bbox) && screen.bbox.length === 4) {
        parts.push(
          "region " + screen.bbox[2] + "×" + screen.bbox[3] + " at (" + screen.bbox[0] + ", " + screen.bbox[1] + ")"
        );
      }
      parts.push(size);
      return parts.join(" · ");
    }
    if (screen.status === "added") {
      return "New screen · " + size;
    }
    if (screen.status === "removed") {
      return "Screen removed · " + size;
    }
    return "No changes · " + size;
  }

  function gripIcon() {
    var grip = h("span", { class: "grip", "aria-hidden": "true" });
    grip.innerHTML =
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">' +
      '<polyline points="9 6 4 12 9 18"></polyline><polyline points="15 6 20 12 15 18"></polyline></svg>';
    return grip;
  }

  function stageRatio(screen) {
    return (screen.width || 800) + " / " + (screen.height || 480);
  }

  function buildSingleStage(screen, imagePath, tagClass, tagText) {
    var stage = h(
      "div",
      { class: "stage stage-single", style: { aspectRatio: stageRatio(screen) } },
      h("img", {
        class: "layer",
        src: view.base + imagePath,
        alt: (screen.name || screen.id) + (tagText ? " — " + tagText : ""),
        draggable: "false",
      }),
      tagText
        ? h(
            "div",
            { class: "stage-tags" },
            h("span", { class: "tag " + (tagClass || "") }, tagText)
          )
        : null
    );
    return stage;
  }

  function buildSliderStage(screen) {
    var stage = h(
      "div",
      {
        class: "stage stage-slider",
        style: { aspectRatio: stageRatio(screen), "--pos": view.split + "%" },
      },
      h("img", {
        class: "layer layer-before",
        src: view.base + screen.before,
        alt: (screen.name || screen.id) + " — before",
        draggable: "false",
      }),
      h("img", {
        class: "layer layer-after",
        src: view.base + screen.after,
        alt: (screen.name || screen.id) + " — after",
        draggable: "false",
      }),
      h(
        "div",
        { class: "stage-tags" },
        h("span", { class: "tag tag-before" }, "Before"),
        h("span", { class: "tag tag-after" }, "After")
      ),
      h("div", { class: "divider" }, gripIcon())
    );

    var range = h("input", {
      class: "split-range",
      type: "range",
      min: "0",
      max: "100",
      step: "0.5",
      value: String(view.split),
      "aria-label": "Reveal before or after",
    });

    function setSplit(value) {
      var clamped = Math.max(0, Math.min(100, value));
      view.split = clamped;
      stage.style.setProperty("--pos", clamped + "%");
      if (parseFloat(range.value) !== clamped) {
        range.value = String(clamped);
      }
    }

    function updateFromPointer(event) {
      var rect = stage.getBoundingClientRect();
      if (!rect.width) {
        return;
      }
      setSplit(((event.clientX - rect.left) / rect.width) * 100);
    }

    var dragging = false;
    stage.addEventListener("pointerdown", function (event) {
      dragging = true;
      if (stage.setPointerCapture) {
        try {
          stage.setPointerCapture(event.pointerId);
        } catch (err) {
          /* pointer capture is best effort */
        }
      }
      updateFromPointer(event);
      event.preventDefault();
    });
    stage.addEventListener("pointermove", function (event) {
      if (dragging) {
        updateFromPointer(event);
      }
    });
    function endDrag(event) {
      if (!dragging) {
        return;
      }
      dragging = false;
      if (stage.releasePointerCapture && stage.hasPointerCapture && stage.hasPointerCapture(event.pointerId)) {
        stage.releasePointerCapture(event.pointerId);
      }
    }
    stage.addEventListener("pointerup", endDrag);
    stage.addEventListener("pointercancel", endDrag);
    range.addEventListener("input", function () {
      setSplit(parseFloat(range.value));
    });

    return h("div", { class: "slider-wrap" }, stage, range);
  }

  function buildSideStage(screen) {
    function figure(imagePath, tagClass, tagText, alt) {
      return h(
        "figure",
        null,
        h("img", { src: view.base + imagePath, alt: alt, draggable: "false" }),
        h("span", { class: "tag " + tagClass }, tagText)
      );
    }
    return h(
      "div",
      { class: "side-grid" },
      figure(screen.before, "tag-before", "Before", (screen.name || screen.id) + " — before"),
      figure(screen.after, "tag-after", "After", (screen.name || screen.id) + " — after")
    );
  }

  function buildStage(screen) {
    if (screen.status === "changed" && screen.before && screen.after) {
      if (ui.mode === "side") {
        return buildSideStage(screen);
      }
      if (ui.mode === "diff" && screen.diff) {
        return buildSingleStage(screen, screen.diff, "tag-diff", "Changed pixels");
      }
      return buildSliderStage(screen);
    }
    if (screen.status === "added" && screen.after) {
      return buildSingleStage(screen, screen.after, "tag-added", "Added");
    }
    if (screen.status === "removed" && screen.before) {
      return buildSingleStage(screen, screen.before, "tag-removed", "Removed");
    }
    if (screen.after) {
      return buildSingleStage(screen, screen.after, null, screen.status === "unchanged" ? "Unchanged" : null);
    }
    if (screen.before) {
      return buildSingleStage(screen, screen.before, null, null);
    }
    return h("div", { class: "empty" }, "No screenshots are available for this screen.");
  }

  function renderViewer(screen) {
    var els = view.els;
    var heading = h(
      "h2",
      { class: "screen-heading" },
      h("span", null, screen.name || screen.id),
      badge(screen.status)
    );
    var info = h("div", { class: "screen-info" }, screenInfoText(screen));

    var modes = null;
    if (screen.status === "changed" && screen.before && screen.after) {
      modes = h("div", { class: "mode-switch", role: "group", "aria-label": "Comparison mode" });
      MODES.forEach(function (pair) {
        var mode = pair[0];
        modes.appendChild(
          h(
            "button",
            {
              class: "mode-button",
              type: "button",
              "aria-pressed": ui.mode === mode ? "true" : "false",
              onclick: function () {
                setMode(mode);
              },
            },
            pair[1]
          )
        );
      });
    }

    replaceChildren(els.viewerHead, [
      h("div", { class: "viewer-heading" }, heading, info),
      modes,
    ]);

    replaceChildren(els.stageWrap, buildStage(screen));

    var index = view.ordered.indexOf(screen);
    var prev = view.ordered[index - 1];
    var next = view.ordered[index + 1];
    var prevButton = h(
      "button",
      {
        class: "nav-button",
        type: "button",
        disabled: prev ? null : true,
        onclick: function () {
          if (prev) {
            navigateScreen(prev.id);
          }
        },
      },
      "← Previous"
    );
    var nextButton = h(
      "button",
      {
        class: "nav-button",
        type: "button",
        disabled: next ? null : true,
        onclick: function () {
          if (next) {
            navigateScreen(next.id);
          }
        },
      },
      "Next →"
    );
    replaceChildren(els.foot, [
      prevButton,
      h("span", { class: "hint" }, "Drag the image to compare · ← → browse screens"),
      nextButton,
    ]);
  }

  /* ---------- Keyboard navigation ---------- */

  document.addEventListener("keydown", function (event) {
    if (!view || event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey) {
      return;
    }
    var target = event.target;
    if (
      target &&
      (target.tagName === "INPUT" ||
        target.tagName === "TEXTAREA" ||
        target.tagName === "SELECT" ||
        target.isContentEditable)
    ) {
      return;
    }
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") {
      return;
    }
    var index = -1;
    for (var i = 0; i < view.ordered.length; i++) {
      if (view.ordered[i].id === view.screenId) {
        index = i;
        break;
      }
    }
    var nextIndex = event.key === "ArrowLeft" ? index - 1 : index + 1;
    if (nextIndex < 0 || nextIndex >= view.ordered.length) {
      return;
    }
    event.preventDefault();
    navigateScreen(view.ordered[nextIndex].id);
  });

  /* ---------- Errors ---------- */

  function renderError(error) {
    view = null;
    var message;
    if (error && error.status === 404) {
      message =
        "No visual diff data was found for this pull request. It may have been closed, or the workflow has not published results yet.";
    } else {
      message = (error && error.message) || "Could not load visual diff data.";
    }
    document.title = "Error · Snack Attack Track visual diff";
    replaceChildren(
      appEl,
      h(
        "div",
        { class: "error-card" },
        h("h1", null, "Could not load this view"),
        h("p", null, message),
        h("a", { class: "back-link", href: "#/" }, "← All pull requests")
      )
    );
  }

  render();
})();
