(() => {
  "use strict";

  const PAGE_SIZE = 80;
  const LOCAL_CACHE_KEY = "cleargram_cached_snapshot_v1";

  const state = {
    authenticated: false,
    view: "connect",
    bucket: "GROUP_CHANNEL",
    filter: "all",
    sort: "noise",
    search: "",
    visibleLimit: PAGE_SIZE,
    focusedIndex: -1,
    status: null,
    snapshot: null,
    keepGroupIds: new Set(),
    keepFriendIds: new Set(),
    groupRules: [],
    friendRules: [],
    quarantineItems: [],
    selectedQuarantineIds: new Set(),
    pendingTargetIdsOverride: null,
    job: null,
    deferredInstallPrompt: null,
    sse: null,
    lastOpener: null
  };

  const $ = (id) => document.getElementById(id);

  function showToast(message) {
    const region = $("toast-region");
    const el = document.createElement("div");
    el.className = "toast";
    el.textContent = message;
    region.appendChild(el);
    setTimeout(() => el.remove(), 3600);
  }

  async function apiFetch(url, options = {}) {
    const headers = new Headers(options.headers || {});
    if (options.method && options.method !== "GET") {
      headers.set("X-ClearGram-CSRF", "1");
      if (options.body && !headers.has("Content-Type")) {
        headers.set("Content-Type", "application/json");
      }
    }
    const res = await fetch(url, { credentials: "same-origin", ...options, headers });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const msg = data.detail || `Request failed (${res.status})`;
      const err = new Error(msg);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function applyTheme(theme) {
    const resolved = ["system", "light", "dark"].includes(theme) ? theme : "system";
    document.documentElement.setAttribute("data-theme", resolved);
    const btn = $("theme-toggle-btn");
    if (btn) btn.title = `Theme: ${resolved.charAt(0).toUpperCase() + resolved.slice(1)}`;
    const sel = $("setting-theme");
    if (sel) sel.value = resolved;
  }

  function setView(viewName) {
    if (viewName !== "execute") {
      state.pendingTargetIdsOverride = null;
    }
    state.view = viewName;
    document.querySelectorAll(".step-pill").forEach((btn) => {
      const active = btn.dataset.view === viewName;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });
    ["connect", "curate", "execute", "quarantine"].forEach((v) => {
      const sec = $(`view-${v}`);
      if (sec) sec.classList.toggle("hidden", v !== viewName);
    });
    const dock = $("mobile-dock");
    if (dock) {
      dock.classList.toggle("hidden", viewName !== "curate" || !state.snapshot);
    }
    if (viewName === "execute") refreshExecuteSummary();
    if (viewName === "quarantine") loadQuarantine();
  }

  function openModal(modalId) {
    state.lastOpener = document.activeElement;
    const modal = $(modalId);
    if (!modal) return;
    modal.classList.remove("hidden");
    const focusable = modal.querySelector("input, textarea, select, button");
    if (focusable) focusable.focus();
  }

  function closeAllModals() {
    document.querySelectorAll(".modal-backdrop").forEach((m) => m.classList.add("hidden"));
    if (state.lastOpener && typeof state.lastOpener.focus === "function") {
      state.lastOpener.focus();
      state.lastOpener = null;
    }
  }

  // ------------------------------------------------------------------
  // Bootstrap & Auth Status
  // ------------------------------------------------------------------
  async function init() {
    registerEvents();
    registerServiceWorker();
    updateOnlineState();

    try {
      const health = await apiFetch("/api/health");
      state.authenticated = Boolean(health.authenticated);
      if (!state.authenticated) {
        $("pair-view").classList.remove("hidden");
        document.querySelectorAll(".view-section").forEach((s) => s.classList.add("hidden"));
        return;
      }
      $("pair-view").classList.add("hidden");
      await refreshStatus();
      await loadSnapshotFromServerOrCache();
      connectSSE();
    } catch {
      updateOnlineState(true);
      loadCachedOfflineSnapshot();
    }
  }

  async function refreshStatus() {
    const st = await apiFetch("/api/status");
    state.status = st;
    applyTheme(st.settings?.theme || "system");

    const acct = $("account-pill");
    if (st.demo_mode) {
      acct.textContent = "Demo Workspace";
    } else if (st.authorized && st.me_display) {
      acct.textContent = `${st.me_display}${st.me_username ? ` (@${st.me_username})` : ""}`;
    } else if (st.credentials?.phone_masked) {
      acct.textContent = `Saved: ${st.credentials.phone_masked}`;
    } else {
      acct.textContent = "Not connected";
    }

    $("cred-status-val").textContent = st.credentials?.configured
      ? `Saved (${st.credentials.source})`
      : "Not saved";
    $("session-status-val").textContent = st.demo_mode
      ? "Demo Active"
      : st.authorized
        ? "Connected"
        : st.session_exists
          ? "Session ready"
          : "Signed out";

    $("quarantine-badge").textContent = String(st.quarantine_count || 0);

    // Populate profile dropdown
    const profSel = $("profile-select");
    profSel.textContent = "";
    (st.profiles || ["default"]).forEach((p) => {
      const opt = document.createElement("option");
      opt.value = p;
      opt.textContent = `Profile: ${p}`;
      if (p === st.profile) opt.selected = true;
      profSel.appendChild(opt);
    });

    // Settings controls
    $("setting-autosave").checked = Boolean(st.settings?.auto_save_keeps);
    $("setting-mask-snippets").checked = Boolean(st.settings?.mask_snippets);
    $("setting-backup-default").checked = Boolean(st.settings?.backup_before_delete);
    $("setting-notifications").checked = Boolean(st.settings?.desktop_notifications);
    $("backup-before-delete-chk").checked = Boolean(st.settings?.backup_before_delete);

    // Onboarding visibility
    $("onboarding-banner").classList.toggle("hidden", Boolean(st.settings?.onboarding_completed));

    if (st.job) {
      state.job = st.job;
      renderJob(st.job);
    } else {
      state.job = null;
      renderJob({
        status: "idle",
        total: 0,
        done: 0,
        failed: 0,
        skipped: 0,
        current_title: "",
        flood_wait_sec: 0,
        items: []
      });
    }
  }

  async function loadSnapshotFromServerOrCache() {
    const data = await apiFetch("/api/snapshot");
    applySnapshotPayload(data);
    if (state.snapshot && state.view === "connect") {
      setView("curate");
    }
  }

  function applySnapshotPayload(data) {
    if (!data || !data.snapshot) {
      state.snapshot = null;
      state.keepGroupIds = new Set();
      state.keepFriendIds = new Set();
      state.groupRules = data?.group_rules || [];
      state.friendRules = data?.friend_rules || [];
      renderCurate();
      refreshExecuteSummary();
      return;
    }
    state.snapshot = data.snapshot;
    state.keepGroupIds = new Set(data.keep_group_ids || []);
    state.keepFriendIds = new Set(data.keep_friend_ids || []);
    state.groupRules = data.group_rules || [];
    state.friendRules = data.friend_rules || [];
    try {
      localStorage.setItem(LOCAL_CACHE_KEY, JSON.stringify(data));
    } catch {}
    renderCurate();
    refreshExecuteSummary();
  }

  function loadCachedOfflineSnapshot() {
    try {
      const raw = localStorage.getItem(LOCAL_CACHE_KEY);
      if (raw) {
        applySnapshotPayload(JSON.parse(raw));
        setView("curate");
      }
    } catch {}
  }

  function connectSSE() {
    if (state.sse) state.sse.close();
    const sse = new EventSource("/api/events");
    sse.addEventListener("scan_progress", (ev) => {
      const d = JSON.parse(ev.data);
      const fb = $("connect-feedback");
      fb.textContent = `Scanning dialogs: ${d.scanned} checked (${d.groups} groups, ${d.friends} friends)...`;
      fb.classList.remove("hidden");
    });
    sse.addEventListener("scan_done", (ev) => {
      applySnapshotPayload(JSON.parse(ev.data));
      $("chat-list-skeleton").classList.add("hidden");
    });
    sse.addEventListener("settings", (ev) => {
      const s = JSON.parse(ev.data);
      applyTheme(s.theme);
    });
    sse.addEventListener("auth", async (ev) => {
      const d = JSON.parse(ev.data);
      if (d.status === "authorized") {
        showToast("Telegram signed in via QR.");
        await refreshStatus();
      } else if (d.status === "password_required") {
        document.querySelector('[data-auth-tab="otp"]').click();
        $("twofa-form").classList.remove("hidden");
        showToast("2FA password required to finish QR sign-in.");
      }
    });
    sse.addEventListener("job_update", (ev) => {
      const job = JSON.parse(ev.data);
      const prevStatus = state.job?.status;
      state.job = job;
      renderJob(job);
      if (prevStatus === "running" && job.status === "completed") {
        showToast(`Cleanup finished: ${job.done} completed, ${job.failed} failed.`);
        maybeNotifyDesktop(`ClearGram finished: ${job.done} processed (${job.failed} failed).`);
        refreshStatus();
      }
    });
    state.sse = sse;
  }

  function maybeNotifyDesktop(body) {
    if (!state.status?.settings?.desktop_notifications) return;
    if ("Notification" in window && Notification.permission === "granted") {
      new Notification("ClearGram Studio", { body, icon: "/icon.svg" });
    }
  }

  // ------------------------------------------------------------------
  // Curate List Filtering, Sorting & Safe DOM Rendering
  // ------------------------------------------------------------------
  function getActiveList() {
    if (!state.snapshot) return [];
    return state.bucket === "GROUP_CHANNEL" ? state.snapshot.groups : state.snapshot.friends;
  }

  function isTargetKept(target) {
    return target.bucket === "GROUP_CHANNEL"
      ? state.keepGroupIds.has(target.entity_id)
      : state.keepFriendIds.has(target.entity_id);
  }

  function getFilteredItems() {
    const items = getActiveList();
    const q = state.search.trim().toLowerCase();
    const filtered = items.filter((t) => {
      const kept = isTargetKept(t);
      if (state.filter === "keep" && !kept) return false;
      if (state.filter === "remove" && kept) return false;
      if (state.filter === "new" && !t.is_new_since_last) return false;
      if (
        !["all", "keep", "remove", "new"].includes(state.filter) &&
        !(t.categories || []).includes(state.filter)
      ) {
        return false;
      }
      if (q) {
        const hay = `${t.title} @${t.username} ${t.entity_id} ${t.snippet}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    const sorted = [...filtered];
    if (state.sort === "noise") {
      sorted.sort((a, b) => b.noise_score - a.noise_score || a.index - b.index);
    } else if (state.sort === "unread") {
      sorted.sort((a, b) => b.unread_count - a.unread_count || a.index - b.index);
    } else if (state.sort === "inactive") {
      sorted.sort((a, b) => (b.days_inactive ?? -1) - (a.days_inactive ?? -1));
    } else if (state.sort === "title") {
      sorted.sort((a, b) => a.title.localeCompare(b.title));
    } else {
      sorted.sort((a, b) => a.index - b.index);
    }
    return sorted;
  }

  function makeNoiseMeter(score) {
    const level = score >= 65 ? 3 : score >= 40 ? 2 : 1;
    const meter = document.createElement("span");
    meter.className = "noise-meter";
    meter.title = `Clutter score: ${score}/100`;
    meter.setAttribute("aria-label", `Clutter score ${score} of 100`);
    [1, 2, 3].forEach((barNum) => {
      const bar = document.createElement("span");
      const activeClass = barNum <= level ? (level === 3 ? " is-high" : " is-on") : "";
      bar.className = `noise-bar b${barNum}${activeClass}`;
      meter.appendChild(bar);
    });
    return meter;
  }

  function makeAvatar(item) {
    const words = (item.title || "?").trim().split(/\s+/).filter(Boolean);
    const initials = words.length >= 2
      ? `${words[0][0]}${words[1][0]}`.toUpperCase()
      : (item.title || "?").slice(0, 2).toUpperCase();
    const av = document.createElement("span");
    let variant = "";
    if (item.is_deleted_account) variant = " is-deleted";
    else if (item.is_owner) variant = " is-owner";
    else if (isTargetKept(item)) variant = " is-safe";
    av.className = `chat-avatar${variant}`;
    av.setAttribute("aria-hidden", "true");
    av.textContent = initials;
    return av;
  }

  function makeTag(text, variant = "") {
    const span = document.createElement("span");
    span.className = variant ? `tag tag-${variant}` : "tag";
    span.textContent = text;
    return span;
  }

  function renderCurate() {
    if (!state.snapshot) {
      $("chat-list").textContent = "";
      $("chat-list-empty").classList.remove("hidden");
      return;
    }

    $("count-groups").textContent = String(state.snapshot.groups.length);
    $("count-friends").textContent = String(state.snapshot.friends.length);
    $("protected-summary-banner").textContent = `Always protected: ${state.snapshot.protected_summary}`;

    const filtered = getFilteredItems();
    const slice = filtered.slice(0, state.visibleLimit);
    $("visible-summary").textContent = `Showing ${slice.length} of ${filtered.length} matching chats`;

    const listEl = $("chat-list");
    listEl.textContent = "";
    $("chat-list-empty").classList.toggle("hidden", filtered.length > 0);
    $("pagination-bar").classList.toggle("hidden", filtered.length <= state.visibleLimit);

    const frag = document.createDocumentFragment();
    slice.forEach((item, pos) => {
      const kept = isTargetKept(item);
      const li = document.createElement("li");
      li.className = `chat-row${pos === state.focusedIndex ? " is-focused" : ""}`;
      li.dataset.entityId = String(item.entity_id);

      const avatar = makeAvatar(item);

      const main = document.createElement("div");
      main.className = "chat-main";

      const titleLine = document.createElement("div");
      titleLine.className = "chat-title-line";

      const idx = document.createElement("span");
      idx.className = "chat-index";
      idx.textContent = `#${item.index}`;
      titleLine.appendChild(idx);

      const title = document.createElement("span");
      title.className = "chat-title";
      title.textContent = item.title;
      titleLine.appendChild(title);

      titleLine.appendChild(makeTag(item.kind));
      titleLine.appendChild(makeNoiseMeter(item.noise_score || 0));
      if (item.is_owner) titleLine.appendChild(makeTag("OWNER", "owner"));
      if (item.is_deleted_account) titleLine.appendChild(makeTag("DELETED", "danger"));
      if (item.is_contact && !item.is_deleted_account) titleLine.appendChild(makeTag("CONTACT", "safe"));
      if (item.is_archived) titleLine.appendChild(makeTag("ARCHIVED"));
      if (item.unread_count >= 50) titleLine.appendChild(makeTag(`${item.unread_count} unread`, "accent"));
      if (item.is_new_since_last) titleLine.appendChild(makeTag("NEW", "accent"));
      if ((item.categories || []).includes("promo_risk")) titleLine.appendChild(makeTag("PROMO RISK", "owner"));

      const sub = document.createElement("div");
      sub.className = "chat-subline";
      const parts = [];
      if (item.username) parts.push(`@${item.username}`);
      parts.push(`ID: ${item.entity_id}`);
      if (item.days_inactive !== null && item.days_inactive !== undefined) {
        parts.push(`${item.days_inactive}d inactive`);
      }
      if (item.snippet) parts.push(`Last: "${item.snippet}"`);
      sub.textContent = parts.join(" · ");

      main.append(titleLine, sub);

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `toggle-keep-btn ${kept ? "is-kept" : "is-remove"}`;
      btn.setAttribute("aria-pressed", kept ? "true" : "false");
      btn.textContent = kept ? "Keeping" : "Queued Clean";
      btn.addEventListener("click", () => toggleKeep([item.entity_id], !kept));

      li.append(avatar, main, btn);
      frag.appendChild(li);
    });
    listEl.appendChild(frag);

    updateSummaryCounts();
  }

  function updateSummaryCounts() {
    if (!state.snapshot) return;
    const keptCount = state.keepGroupIds.size + state.keepFriendIds.size;
    const remGroups = state.snapshot.groups.filter((g) => !state.keepGroupIds.has(g.entity_id)).length;
    const remFriends = state.snapshot.friends.filter((f) => !state.keepFriendIds.has(f.entity_id)).length;

    $("summary-keep-count").textContent = String(keptCount);
    $("summary-remove-groups").textContent = String(remGroups);
    $("summary-remove-friends").textContent = String(remFriends);
    $("mobile-dock-count").textContent = `${remGroups + remFriends} queued`;

    const total = keptCount + remGroups + remFriends;
    const pct = total ? Math.round((keptCount / total) * 100) : 0;
    const circ = 314.16;
    const arc = $("hygiene-ring-arc");
    if (arc) arc.setAttribute("stroke-dashoffset", String((circ * (1 - pct / 100)).toFixed(2)));
    const pctEl = $("hygiene-keep-pct");
    if (pctEl) pctEl.textContent = `${pct}%`;
    const barKeep = $("ratio-bar-keep");
    const barRem = $("ratio-bar-remove");
    if (barKeep && barRem) {
      barKeep.style.width = `${pct}%`;
      barRem.style.width = `${100 - pct}%`;
    }
  }

  async function toggleKeep(entityIds, keep, bucketOverride = null) {
    const bucket = bucketOverride || state.bucket;
    try {
      const res = await apiFetch("/api/keep/toggle", {
        method: "POST",
        body: JSON.stringify({ bucket, entity_ids: entityIds, keep })
      });
      applySnapshotPayload(res);
    } catch (ex) {
      showToast(ex.message);
    }
  }

  function getAllQueuedIds() {
    if (!state.snapshot) return [];
    const gIds = state.snapshot.groups
      .filter((g) => !state.keepGroupIds.has(g.entity_id))
      .map((g) => g.entity_id);
    const fIds = state.snapshot.friends
      .filter((f) => !state.keepFriendIds.has(f.entity_id))
      .map((f) => f.entity_id);
    return [...gIds, ...fIds];
  }

  function refreshExecuteSummary() {
    if (state.pendingTargetIdsOverride && state.pendingTargetIdsOverride.length) {
      const idsSet = new Set(state.pendingTargetIdsOverride);
      const qMatched = state.quarantineItems.filter((q) => idsSet.has(q.entity_id));
      const gCnt = qMatched.filter((q) => q.bucket === "GROUP_CHANNEL").length;
      const fCnt = qMatched.filter((q) => q.bucket === "FRIEND").length;
      $("exec-groups-count").textContent = String(gCnt);
      $("exec-friends-count").textContent = String(fCnt);
      return;
    }
    if (!state.snapshot) {
      $("exec-groups-count").textContent = "0";
      $("exec-friends-count").textContent = "0";
      $("exec-protected-count").textContent = "0";
      return;
    }
    const remGroups = state.snapshot.groups.filter((g) => !state.keepGroupIds.has(g.entity_id)).length;
    const remFriends = state.snapshot.friends.filter((f) => !state.keepFriendIds.has(f.entity_id)).length;
    const p = state.snapshot.protected || { bots: 0, saved: 0, system: 0 };
    $("exec-groups-count").textContent = String(remGroups);
    $("exec-friends-count").textContent = String(remFriends);
    $("exec-protected-count").textContent = String((p.bots || 0) + (p.saved || 0) + (p.system || 0));
  }

  function renderJob(job) {
    $("job-status-badge").textContent = job.status;
    const processed = (job.done || 0) + (job.failed || 0) + (job.skipped || 0);
    const pct = job.total ? Math.round((processed / job.total) * 100) : 0;
    $("job-progress-fill").style.width = `${pct}%`;
    $("job-progress-bar").setAttribute("aria-valuenow", String(pct));
    $("job-counts-label").textContent = `${processed} / ${job.total}`;
    $("job-current-label").textContent = job.current_title
      ? `Processing: ${job.current_title}`
      : job.status === "completed"
        ? `Done: ${job.done} succeeded, ${job.failed} failed`
        : `Status: ${job.status}`;

    const floodEl = $("flood-wait-note");
    if (job.flood_wait_sec > 0) {
      floodEl.textContent = `Telegram rate limit pause: resuming in ${job.flood_wait_sec}s...`;
      floodEl.classList.remove("hidden");
    } else {
      floodEl.classList.add("hidden");
    }

    $("pause-job-btn").classList.toggle("hidden", job.status !== "running");
    $("resume-job-btn").classList.toggle("hidden", job.status !== "paused");
    $("cancel-job-btn").classList.toggle("hidden", !["running", "paused"].includes(job.status));

    const ul = $("job-items-list");
    ul.textContent = "";
    const frag = document.createDocumentFragment();
    (job.items || []).slice(0, 120).forEach((item) => {
      const li = document.createElement("li");
      li.className = "job-item-row";
      const left = document.createElement("span");
      left.textContent = `[${item.kind}] ${item.title}`;
      const right = makeTag(
        item.status.toUpperCase(),
        item.status === "failed" ? "danger" : item.status === "pending" ? "" : "safe"
      );
      li.append(left, right);
      frag.appendChild(li);
    });
    ul.appendChild(frag);
  }

  async function loadQuarantine() {
    try {
      const res = await apiFetch("/api/quarantine");
      state.quarantineItems = res.items || [];
      $("quarantine-badge").textContent = String(state.quarantineItems.length);
      $("quarantine-empty").classList.toggle("hidden", state.quarantineItems.length > 0);
      const list = $("quarantine-list");
      list.textContent = "";
      state.quarantineItems.forEach((item) => {
        const li = document.createElement("li");
        li.className = "chat-row";
        const label = document.createElement("label");
        label.className = "checkbox-row";
        const cb = document.createElement("input");
        cb.type = "checkbox";
        cb.checked = state.selectedQuarantineIds.has(item.entity_id);
        cb.addEventListener("change", () => {
          if (cb.checked) state.selectedQuarantineIds.add(item.entity_id);
          else state.selectedQuarantineIds.delete(item.entity_id);
        });
        const text = document.createElement("span");
        text.textContent = `[${item.kind}] ${item.title} (ID: ${item.entity_id})`;
        label.append(cb, text);
        li.appendChild(label);
        list.appendChild(li);
      });
    } catch (ex) {
      showToast(ex.message);
    }
  }

  // ------------------------------------------------------------------
  // Event Wiring
  // ------------------------------------------------------------------
  function registerEvents() {
    // Pairing
    $("pair-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const err = $("pair-error");
      err.classList.add("hidden");
      try {
        await apiFetch("/api/pair", {
          method: "POST",
          body: JSON.stringify({ pin: $("pair-pin-input").value.trim() })
        });
        window.location.reload();
      } catch (ex) {
        err.textContent = ex.message;
        err.classList.remove("hidden");
      }
    });

    // Stepper tabs
    document.querySelectorAll(".step-pill").forEach((btn) => {
      btn.addEventListener("click", () => setView(btn.dataset.view));
    });

    // Auth sub-tabs
    document.querySelectorAll("[data-auth-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.dataset.authTab;
        document.querySelectorAll("[data-auth-tab]").forEach((b) => b.classList.toggle("is-active", b === btn));
        document.querySelectorAll("[data-auth-panel]").forEach((p) => {
          p.classList.toggle("hidden", p.dataset.authPanel !== target);
        });
      });
    });

    // Theme cycle
    $("theme-toggle-btn").addEventListener("click", async () => {
      const order = ["system", "light", "dark"];
      const current = document.documentElement.getAttribute("data-theme") || "system";
      const next = order[(order.indexOf(current) + 1) % order.length];
      applyTheme(next);
      try {
        await apiFetch("/api/settings", { method: "PUT", body: JSON.stringify({ theme: next }) });
      } catch {}
    });

    // Modals
    $("settings-btn").addEventListener("click", () => openModal("settings-modal"));
    $("shortcuts-btn").addEventListener("click", () => openModal("shortcuts-modal"));
    $("edit-rules-btn").addEventListener("click", () => {
      const rules = state.bucket === "GROUP_CHANNEL" ? state.groupRules : state.friendRules;
      $("rules-textarea").value = rules.join("\n");
      openModal("rules-modal");
    });
    document.querySelectorAll(".modal-close").forEach((btn) => btn.addEventListener("click", closeAllModals));
    document.querySelectorAll(".modal-backdrop").forEach((m) => {
      m.addEventListener("click", (e) => { if (e.target === m) closeAllModals(); });
    });

    // Onboarding dismiss
    $("dismiss-onboarding-btn").addEventListener("click", async () => {
      $("onboarding-banner").classList.add("hidden");
      await apiFetch("/api/settings", { method: "PUT", body: JSON.stringify({ onboarding_completed: true }) }).catch(() => {});
    });

    // Save / Clear Credentials
    $("creds-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const err = $("creds-error");
      err.classList.add("hidden");
      try {
        const res = await apiFetch("/api/credentials", {
          method: "POST",
          body: JSON.stringify({
            api_id: $("api-id-input").value,
            api_hash: $("api-hash-input").value,
            phone: $("phone-input").value
          })
        });
        showToast(`Credentials saved securely (${res.source}).`);
        await refreshStatus();
      } catch (ex) {
        err.textContent = ex.message;
        err.classList.remove("hidden");
      }
    });

    $("clear-creds-btn").addEventListener("click", async () => {
      try {
        await apiFetch("/api/credentials", {
          method: "DELETE",
          body: JSON.stringify({ remove_session: false, purge_reports: false })
        });
        showToast("Saved API credentials removed.");
        await refreshStatus();
      } catch (ex) {
        showToast(ex.message);
      }
    });

    // QR Login
    $("start-qr-btn").addEventListener("click", async () => {
      const box = $("qr-box");
      box.textContent = "Generating QR code...";
      try {
        const res = await apiFetch("/api/auth/qr/start", { method: "POST" });
        if (res.status === "authorized") {
          box.textContent = "Already signed in.";
          await refreshStatus();
          return;
        }
        const parser = new DOMParser();
        const svgDoc = parser.parseFromString(res.svg, "image/svg+xml");
        box.textContent = "";
        box.appendChild(svgDoc.documentElement);
      } catch (ex) {
        box.textContent = ex.message;
      }
    });

    // Phone OTP Login
    $("otp-start-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      $("otp-error").classList.add("hidden");
      try {
        const res = await apiFetch("/api/auth/phone/start", { method: "POST", body: JSON.stringify({}) });
        showToast(res.status === "authorized" ? "Already authorized." : `Code sent to ${res.phone_masked}`);
      } catch (ex) {
        $("otp-error").textContent = ex.message;
        $("otp-error").classList.remove("hidden");
      }
    });

    $("otp-verify-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      $("otp-error").classList.add("hidden");
      try {
        const res = await apiFetch("/api/auth/phone/verify", {
          method: "POST",
          body: JSON.stringify({ code: $("otp-code-input").value })
        });
        if (res.status === "password_required") {
          $("twofa-form").classList.remove("hidden");
          $("twofa-input").focus();
        } else {
          showToast("Signed in to Telegram.");
          await refreshStatus();
        }
      } catch (ex) {
        $("otp-error").textContent = ex.message;
        $("otp-error").classList.remove("hidden");
      }
    });

    $("twofa-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      $("otp-error").classList.add("hidden");
      try {
        await apiFetch("/api/auth/phone/2fa", {
          method: "POST",
          body: JSON.stringify({ password: $("twofa-input").value })
        });
        showToast("2FA verified. Connected.");
        await refreshStatus();
      } catch (ex) {
        $("otp-error").textContent = ex.message;
        $("otp-error").classList.remove("hidden");
      }
    });

    // Scan Actions
    async function triggerScan(demo) {
      $("chat-list-skeleton").classList.remove("hidden");
      const fb = $("connect-feedback");
      fb.classList.add("hidden");
      try {
        const data = await apiFetch("/api/scan", { method: "POST", body: JSON.stringify({ demo }) });
        applySnapshotPayload(data);
        await refreshStatus();
        setView("curate");
        showToast(demo ? "Loaded Demo Workspace." : "Scan complete.");
      } catch (ex) {
        fb.textContent = ex.message;
        fb.classList.remove("hidden");
      } finally {
        $("chat-list-skeleton").classList.add("hidden");
      }
    }
    $("scan-live-btn").addEventListener("click", () => triggerScan(false));
    $("rescan-btn").addEventListener("click", () => triggerScan(Boolean(state.status?.demo_mode)));
    $("demo-mode-btn").addEventListener("click", () => triggerScan(true));

    // Bucket, Filter, Sort, Search
    document.querySelectorAll("[data-bucket]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.bucket = btn.dataset.bucket;
        state.visibleLimit = PAGE_SIZE;
        state.focusedIndex = -1;
        document.querySelectorAll("[data-bucket]").forEach((b) => {
          const active = b === btn;
          b.classList.toggle("is-active", active);
          b.setAttribute("aria-selected", active ? "true" : "false");
        });
        renderCurate();
      });
    });

    document.querySelectorAll(".chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        state.filter = chip.dataset.filter;
        state.visibleLimit = PAGE_SIZE;
        document.querySelectorAll(".chip").forEach((c) => c.classList.toggle("is-active", c === chip));
        renderCurate();
      });
    });

    $("sort-select").addEventListener("change", (e) => {
      state.sort = e.target.value;
      renderCurate();
    });

    let searchTimer = null;
    $("global-search").addEventListener("input", (e) => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => {
        state.search = e.target.value;
        state.visibleLimit = PAGE_SIZE;
        if (state.snapshot && state.view !== "curate") setView("curate");
        renderCurate();
      }, 90);
    });

    $("reset-filters-btn").addEventListener("click", () => {
      state.filter = "all";
      state.search = "";
      $("global-search").value = "";
      document.querySelectorAll(".chip").forEach((c) => c.classList.toggle("is-active", c.dataset.filter === "all"));
      renderCurate();
    });

    $("load-more-btn").addEventListener("click", () => {
      state.visibleLimit += PAGE_SIZE;
      renderCurate();
    });

    $("keep-visible-btn").addEventListener("click", () => {
      const ids = getFilteredItems().map((t) => t.entity_id);
      if (ids.length) toggleKeep(ids, true);
    });

    $("remove-visible-btn").addEventListener("click", () => {
      const ids = getFilteredItems().map((t) => t.entity_id);
      if (ids.length) toggleKeep(ids, false);
    });

    $("save-rules-btn").addEventListener("click", async () => {
      try {
        const lines = $("rules-textarea").value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
        const res = await apiFetch(`/api/rules/${state.bucket}`, {
          method: "PUT",
          body: JSON.stringify({ rules: lines })
        });
        applySnapshotPayload(res);
        closeAllModals();
        showToast("Keep rules saved and applied.");
      } catch (ex) {
        showToast(ex.message);
      }
    });

    // Execute View
    $("go-execute-btn").addEventListener("click", () => {
      state.pendingTargetIdsOverride = null;
      setView("execute");
    });
    $("mobile-execute-btn").addEventListener("click", () => {
      state.pendingTargetIdsOverride = null;
      setView("execute");
    });
    $("back-curate-btn").addEventListener("click", () => setView("curate"));

    $("quick-dryrun-btn").addEventListener("click", async () => {
      setView("execute");
      document.querySelector('input[name="exec-action"][value="dry_run"]').checked = true;
      $("delete-options-panel").classList.add("hidden");
      $("start-job-btn").click();
    });

    document.querySelectorAll('input[name="exec-action"]').forEach((radio) => {
      radio.addEventListener("change", () => {
        $("delete-options-panel").classList.toggle("hidden", radio.value !== "delete" || !radio.checked);
      });
    });

    $("start-job-btn").addEventListener("click", async () => {
      const err = $("exec-error");
      if (err) err.classList.add("hidden");
      const mode = document.querySelector('input[name="exec-action"]:checked')?.value || "dry_run";
      const ids = state.pendingTargetIdsOverride || getAllQueuedIds();
      try {
        const job = await apiFetch("/api/jobs/start", {
          method: "POST",
          body: JSON.stringify({
            action_mode: mode,
            entity_ids: ids,
            revoke_friends: $("revoke-scope-select").value === "both",
            backup_before_delete: $("backup-before-delete-chk").checked,
            confirm_phrase: $("confirm-phrase-input").value
          })
        });
        state.pendingTargetIdsOverride = null;
        state.job = job;
        renderJob(job);
      } catch (ex) {
        if (err) {
          err.textContent = ex.message;
          err.classList.remove("hidden");
        }
        showToast(ex.message);
      }
    });

    $("pause-job-btn").addEventListener("click", () => apiFetch("/api/jobs/pause", { method: "POST" }).then(renderJob).catch((ex) => showToast(ex.message)));
    $("resume-job-btn").addEventListener("click", () => apiFetch("/api/jobs/resume", { method: "POST" }).then(renderJob).catch((ex) => showToast(ex.message)));
    $("cancel-job-btn").addEventListener("click", () => apiFetch("/api/jobs/cancel", { method: "POST" }).then(renderJob).catch((ex) => showToast(ex.message)));

    // Quarantine
    $("restore-all-q-btn").addEventListener("click", async () => {
      const ids = [...state.selectedQuarantineIds];
      if (!ids.length) return showToast("Select quarantined chats first.");
      try {
        const job = await apiFetch("/api/jobs/start", {
          method: "POST",
          body: JSON.stringify({ action_mode: "restore", entity_ids: ids })
        });
        state.selectedQuarantineIds.clear();
        state.job = job;
        setView("execute");
        renderJob(job);
      } catch (ex) {
        showToast(ex.message);
      }
    });

    $("purge-all-q-btn").addEventListener("click", async () => {
      const ids = [...state.selectedQuarantineIds];
      if (!ids.length) return showToast("Select quarantined chats first.");
      state.pendingTargetIdsOverride = ids;
      setView("execute");
      document.querySelector('input[name="exec-action"][value="delete"]').checked = true;
      $("delete-options-panel").classList.remove("hidden");
      showToast("Type YES DELETE on the Confirm panel to permanently remove selected quarantined chats.");
    });

    // Settings persistence & profiles
    const saveSetting = (patch) =>
      apiFetch("/api/settings", { method: "PUT", body: JSON.stringify(patch) }).catch((ex) => showToast(ex.message));

    $("setting-theme").addEventListener("change", async (e) => {
      applyTheme(e.target.value);
      await saveSetting({ theme: e.target.value });
    });
    $("setting-autosave").addEventListener("change", (e) => saveSetting({ auto_save_keeps: e.target.checked }));
    $("setting-mask-snippets").addEventListener("change", async (e) => {
      await saveSetting({ mask_snippets: e.target.checked });
      await loadSnapshotFromServerOrCache().catch(() => {});
    });
    $("setting-backup-default").addEventListener("change", (e) => saveSetting({ backup_before_delete: e.target.checked }));
    $("setting-notifications").addEventListener("change", async (e) => {
      if (e.target.checked && "Notification" in window && Notification.permission === "default") {
        await Notification.requestPermission();
      }
      await saveSetting({ desktop_notifications: e.target.checked });
    });

    $("profile-select").addEventListener("change", async (e) => {
      try {
        await apiFetch("/api/profile/switch", { method: "POST", body: JSON.stringify({ profile: e.target.value }) });
        state.selectedQuarantineIds.clear();
        state.pendingTargetIdsOverride = null;
        await refreshStatus();
        await loadSnapshotFromServerOrCache();
        if (!state.snapshot) setView("connect");
        showToast(`Switched to profile: ${e.target.value}`);
      } catch (ex) {
        showToast(ex.message);
      }
    });

    $("switch-profile-btn").addEventListener("click", async () => {
      const name = $("new-profile-input").value.trim().toLowerCase();
      if (!name) return;
      try {
        await apiFetch("/api/profile/switch", { method: "POST", body: JSON.stringify({ profile: name }) });
        state.selectedQuarantineIds.clear();
        state.pendingTargetIdsOverride = null;
        await refreshStatus();
        await loadSnapshotFromServerOrCache();
        if (!state.snapshot) setView("connect");
        closeAllModals();
        showToast(`Active profile: ${name}`);
      } catch (ex) {
        showToast(ex.message);
      }
    });

    $("purge-reports-btn").addEventListener("click", async () => {
      try {
        const res = await apiFetch("/api/privacy/purge-reports", { method: "POST" });
        showToast(res.removed.length ? `Deleted: ${res.removed.join(", ")}` : "No plaintext reports found.");
      } catch (ex) {
        showToast(ex.message);
      }
    });

    // Global Keyboard Shortcuts
    document.addEventListener("keydown", (e) => {
      const tag = document.activeElement?.tagName;
      const typing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";

      if (e.key === "Escape") {
        closeAllModals();
        return;
      }
      const openModalEl = document.querySelector(".modal-backdrop:not(.hidden)");
      if (e.key === "Tab" && openModalEl) {
        const focusables = [...openModalEl.querySelectorAll('button, input, textarea, select, [tabindex]:not([tabindex="-1"])')]
          .filter((el) => !el.disabled && el.offsetParent !== null);
        if (focusables.length) {
          const first = focusables[0];
          const last = focusables[focusables.length - 1];
          if (e.shiftKey && document.activeElement === first) {
            e.preventDefault();
            last.focus();
          } else if (!e.shiftKey && document.activeElement === last) {
            e.preventDefault();
            first.focus();
          }
        }
        return;
      }
      if ((e.key === "k" && (e.ctrlKey || e.metaKey)) || (e.key === "/" && !typing)) {
        e.preventDefault();
        $("global-search").focus();
        return;
      }
      if (e.key === "?" && !typing) {
        e.preventDefault();
        openModal("shortcuts-modal");
        return;
      }
      if (state.view === "curate" && !typing) {
        const slice = getFilteredItems().slice(0, state.visibleLimit);
        if (!slice.length) return;
        if (e.key === "j" || e.key === "ArrowDown") {
          e.preventDefault();
          state.focusedIndex = Math.min(slice.length - 1, state.focusedIndex + 1);
          renderCurate();
          $("chat-list").children[state.focusedIndex]?.scrollIntoView({ block: "nearest" });
        } else if (e.key === "k" || e.key === "ArrowUp") {
          e.preventDefault();
          state.focusedIndex = Math.max(0, state.focusedIndex - 1);
          renderCurate();
          $("chat-list").children[state.focusedIndex]?.scrollIntoView({ block: "nearest" });
        } else if (e.key === " " && state.focusedIndex >= 0 && slice[state.focusedIndex]) {
          e.preventDefault();
          const item = slice[state.focusedIndex];
          toggleKeep([item.entity_id], !isTargetKept(item));
        }
      }
    });

    // Online / Offline & PWA Install
    window.addEventListener("online", () => updateOnlineState(false));
    window.addEventListener("offline", () => updateOnlineState(true));
    window.addEventListener("beforeinstallprompt", (e) => {
      e.preventDefault();
      state.deferredInstallPrompt = e;
      $("install-pwa-btn").classList.remove("hidden");
    });
    $("install-pwa-btn").addEventListener("click", async () => {
      if (!state.deferredInstallPrompt) return;
      state.deferredInstallPrompt.prompt();
      await state.deferredInstallPrompt.userChoice;
      state.deferredInstallPrompt = null;
      $("install-pwa-btn").classList.add("hidden");
    });
  }

  function updateOnlineState(forceOffline = false) {
    const offline = forceOffline || !navigator.onLine;
    $("offline-banner").classList.toggle("hidden", !offline);
  }

  function registerServiceWorker() {
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
