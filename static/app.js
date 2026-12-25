// Internship Finder Command Center — Step 2 interactive helpers.
(() => {
  "use strict";

  const DEFAULT_STATUSES = ["New", "Saved", "Drafted", "Applied", "Interview", "Rejected"];
  let activeFetchController = null;
  let searchTimer = null;

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function safeUrl(raw) {
    try {
      const parsed = new URL(String(raw || ""), window.location.origin);
      if (parsed.protocol === "http:" || parsed.protocol === "https:") {
        return parsed.href;
      }
    } catch {
      // Ignore malformed URLs
    }
    return "#";
  }

  function showToast(message, type = "info") {
    const container = document.getElementById("toast-container");
    if (!container) return;
    const toast = document.createElement("div");
    toast.className = `toast toast-${type}`;
    toast.textContent = message;
    container.appendChild(toast);
    window.setTimeout(() => {
      toast.remove();
    }, 3400);
  }

  function updateCounters(stats) {
    if (!stats) return;
    const mapping = {
      "stat-total": stats.total_found,
      "stat-high-match": stats.high_match,
      "stat-saved": stats.saved,
      "stat-applied": stats.applied,
      "total-count": stats.total_found,
    };
    Object.entries(mapping).forEach(([id, value]) => {
      const el = document.getElementById(id);
      if (el && value !== undefined) {
        el.textContent = String(value);
      }
    });
    const lastRunEl = document.getElementById("last-scout-time");
    if (lastRunEl && stats.last_scout_run && stats.last_scout_run.finished_at) {
      lastRunEl.textContent = stats.last_scout_run.finished_at;
    }
  }

  function scoreClass(score) {
    const num = Number(score) || 0;
    if (num >= 80) return "score-high";
    if (num >= 65) return "score-mid";
    return "score-low";
  }

  function buildCardHtml(item, statuses) {
    const skillsHtml = (Array.isArray(item.matched_skills) ? item.matched_skills : [])
      .map((skill) => `<span class="tag">${escapeHtml(skill)}</span>`)
      .join("");
    const statusLower = escapeHtml(String(item.status || "New").toLowerCase());
    const optionsHtml = statuses
      .map(
        (st) =>
          `<option value="${escapeHtml(st)}"${st === item.status ? " selected" : ""}>${escapeHtml(st)}</option>`
      )
      .join("");
    const isSaved = item.status === "Saved";
    const postedPart = item.posted_date ? `<span>· ${escapeHtml(item.posted_date)}</span>` : "";
    const applyHref = escapeHtml(safeUrl(item.apply_url));
    const outreachHref = escapeHtml(safeUrl(item.outreach_url || `/outreach/${item.id}`));

    return `
      <article class="card" data-id="${escapeHtml(item.id)}">
        <div class="card-top">
          <div class="card-heading">
            <h3 class="card-title">${escapeHtml(item.title)}</h3>
            <p class="card-company">${escapeHtml(item.company)}</p>
          </div>
          <div class="score-badge ${scoreClass(item.match_score)}">${escapeHtml(item.match_score)}%</div>
        </div>

        <div class="meta-row">
          <span class="meta-chip">${escapeHtml(item.location)}</span>
          <span class="meta-chip">${escapeHtml(item.duration)}</span>
          <span class="meta-chip ${item.is_paid ? "meta-paid" : "meta-unpaid"}">${escapeHtml(item.stipend)}</span>
        </div>

        <p class="card-desc">${escapeHtml(item.description)}</p>

        <div class="tags-row">
          ${skillsHtml}
          <span class="status-pill status-${statusLower}" data-role="status-pill">${escapeHtml(item.status)}</span>
        </div>

        <div class="card-foot">
          <div class="card-source muted">
            <span>${escapeHtml(item.source)}</span>
            ${postedPart}
          </div>
          <div class="card-actions">
            <button
              type="button"
              class="btn btn-save${isSaved ? " is-saved" : ""}"
              data-action="toggle-save"
              data-id="${escapeHtml(item.id)}"
              data-status="${escapeHtml(item.status)}"
              title="Toggle Saved status"
            >${isSaved ? "Saved" : "Save"}</button>
            <select
              class="status-select"
              data-action="change-status"
              data-id="${escapeHtml(item.id)}"
              aria-label="Update status for ${escapeHtml(item.title)}"
            >${optionsHtml}</select>
            <a class="btn btn-primary" href="${outreachHref}">Draft Email</a>
            <a class="btn btn-ghost" href="${applyHref}" target="_blank" rel="noopener noreferrer">Open Link</a>
          </div>
        </div>
      </article>
    `;
  }

  function getStatuses(grid) {
    if (!grid) return DEFAULT_STATUSES;
    try {
      const parsed = JSON.parse(grid.dataset.statuses || "[]");
      return Array.isArray(parsed) && parsed.length ? parsed : DEFAULT_STATUSES;
    } catch {
      return DEFAULT_STATUSES;
    }
  }

  function getFilterParams(form) {
    const params = new URLSearchParams();
    const fields = {
      q: form.querySelector("#filter-q")?.value.trim() || "",
      location: form.querySelector("#filter-location")?.value.trim() || "All",
      duration: form.querySelector("#filter-duration")?.value.trim() || "any",
      paid_only: form.querySelector("#filter-paid-only")?.value.trim() || "",
      keyword: form.querySelector("#filter-keyword")?.value.trim() || "All",
      status: form.querySelector("#filter-status")?.value.trim() || "All",
      min_score: form.querySelector("#filter-min-score")?.value.trim() || "",
    };

    if (fields.q) params.set("q", fields.q);
    if (fields.location && fields.location !== "All") params.set("location", fields.location);
    if (fields.duration && fields.duration !== "any") params.set("duration", fields.duration);
    if (fields.paid_only) params.set("paid_only", fields.paid_only);
    if (fields.keyword && fields.keyword !== "All") params.set("keyword", fields.keyword);
    if (fields.status && fields.status !== "All") params.set("status", fields.status);
    if (fields.min_score) params.set("min_score", fields.min_score);
    return params;
  }

  async function fetchAndRender(form) {
    const grid = document.getElementById("cards-grid");
    const emptyState = document.getElementById("empty-state");
    const visibleCountEl = document.getElementById("visible-count");
    const statusNote = document.getElementById("feed-status-note");
    if (!grid || !form) return;

    const params = getFilterParams(form);
    const queryStr = params.toString();
    const nextUrl = queryStr ? `${window.location.pathname}?${queryStr}` : window.location.pathname;
    window.history.replaceState({}, "", nextUrl);

    if (activeFetchController) {
      activeFetchController.abort();
    }
    activeFetchController = new AbortController();

    grid.classList.add("is-loading");
    if (statusNote) statusNote.textContent = "Filtering SQLite…";

    try {
      const response = await fetch(`/api/internships${queryStr ? `?${queryStr}` : ""}`, {
        signal: activeFetchController.signal,
        headers: { Accept: "application/json" },
      });
      if (!response.ok) {
        throw new Error(`Server returned ${response.status}`);
      }
      const data = await response.json();
      const items = Array.isArray(data.internships) ? data.internships : [];
      const statuses = getStatuses(grid);

      updateCounters(data.stats);
      if (visibleCountEl) visibleCountEl.textContent = String(items.length);

      if (items.length === 0) {
        grid.innerHTML = "";
        if (emptyState) emptyState.hidden = false;
      } else {
        if (emptyState) emptyState.hidden = true;
        grid.innerHTML = items.map((item) => buildCardHtml(item, statuses)).join("");
      }
      if (statusNote) statusNote.textContent = "Sorted by highest match score";
    } catch (error) {
      if (error.name === "AbortError") return;
      showToast("Failed to refresh internships. Please try again.", "error");
      if (statusNote) statusNote.textContent = "Could not load updates";
    } finally {
      grid.classList.remove("is-loading");
    }
  }

  function setChipValue(form, targetName, value) {
    const input = form.querySelector(`[name="${targetName}"]`);
    if (input) input.value = value;
    const group = form.querySelector(`.chip-group[data-target="${targetName}"]`);
    if (group) {
      group.querySelectorAll(".chip").forEach((chip) => {
        chip.classList.toggle("active", (chip.dataset.value ?? "") === value);
      });
    }
  }

  function resetAllFilters(form) {
    const qInput = form.querySelector("#filter-q");
    const statusSel = form.querySelector("#filter-status");
    const scoreSel = form.querySelector("#filter-min-score");
    if (qInput) qInput.value = "";
    if (statusSel) statusSel.value = "All";
    if (scoreSel) scoreSel.value = "";
    setChipValue(form, "location", "All");
    setChipValue(form, "duration", "any");
    setChipValue(form, "paid_only", "");
    setChipValue(form, "keyword", "All");
    fetchAndRender(form);
  }

  async function persistStatus(internshipId, newStatus, sourceEl) {
    const rowOrCard = sourceEl.closest("[data-id]");
    const selectEl = rowOrCard?.querySelector('[data-action="change-status"]');
    const saveBtn = rowOrCard?.querySelector('[data-action="toggle-save"]');
    const pillEl = rowOrCard?.querySelector('[data-role="status-pill"]');
    const prevStatus = saveBtn?.dataset.status || selectEl?.dataset.prev || selectEl?.value || "New";

    if (selectEl) selectEl.disabled = true;
    if (saveBtn) saveBtn.disabled = true;

    try {
      const response = await fetch(`/api/internships/${encodeURIComponent(internshipId)}/status`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ status: newStatus }),
      });
      const data = await response.json();
      if (!response.ok || !data.ok) {
        throw new Error(data.error || "Status update failed");
      }

      if (selectEl) {
        selectEl.value = newStatus;
        selectEl.dataset.prev = newStatus;
      }
      if (saveBtn) {
        saveBtn.dataset.status = newStatus;
        const isSaved = newStatus === "Saved";
        saveBtn.classList.toggle("is-saved", isSaved);
        saveBtn.textContent = isSaved ? "Saved" : "Save";
      }
      if (pillEl) {
        pillEl.textContent = newStatus;
        pillEl.className = `status-pill status-${newStatus.toLowerCase()}`;
      }
      updateCounters(data.stats);
      showToast(`Status updated to "${newStatus}".`, "success");

      // Refresh tracker view pills cleanly when status changes on /tracker
      if (window.location.pathname === "/tracker" && newStatus === "New") {
        window.location.reload();
      } else if (window.location.pathname === "/tracker") {
        // Recompute tracker badge counts from current rows
        const counts = { Saved: 0, Drafted: 0, Applied: 0, Interview: 0, Rejected: 0 };
        document.querySelectorAll('.data-table [data-action="change-status"]').forEach((sel) => {
          if (Object.prototype.hasOwnProperty.call(counts, sel.value)) {
            counts[sel.value] += 1;
          }
        });
        document.querySelectorAll(".tracker-pill").forEach((pill) => {
          const label = pill.querySelector(".status-pill")?.textContent.trim();
          const strong = pill.querySelector("strong");
          if (label && strong && Object.prototype.hasOwnProperty.call(counts, label)) {
            strong.textContent = String(counts[label]);
          }
        });
      }

      // If a status filter is active on Command Center and item no longer matches, refresh feed
      const form = document.getElementById("filters-form");
      const activeStatusFilter = form?.querySelector("#filter-status")?.value;
      if (form && activeStatusFilter && activeStatusFilter !== "All" && activeStatusFilter !== newStatus) {
        fetchAndRender(form);
      }
    } catch (error) {
      if (selectEl) selectEl.value = prevStatus;
      showToast(error.message || "Could not update status.", "error");
    } finally {
      if (selectEl) selectEl.disabled = false;
      if (saveBtn) saveBtn.disabled = false;
    }
  }

  function initFilters() {
    const form = document.getElementById("filters-form");
    if (!form) return;

    form.addEventListener("submit", (event) => {
      event.preventDefault();
      fetchAndRender(form);
    });

    const searchInput = form.querySelector("#filter-q");
    if (searchInput) {
      searchInput.addEventListener("input", () => {
        window.clearTimeout(searchTimer);
        searchTimer = window.setTimeout(() => fetchAndRender(form), 200);
      });
    }

    form.querySelectorAll("#filter-status, #filter-min-score").forEach((select) => {
      select.addEventListener("change", () => fetchAndRender(form));
    });

    form.querySelectorAll(".chip-group").forEach((group) => {
      group.addEventListener("click", (event) => {
        const chip = event.target.closest(".chip");
        if (!chip) return;
        const target = group.dataset.target;
        const value = chip.dataset.value ?? "";
        setChipValue(form, target, value);
        fetchAndRender(form);
      });
    });

    const resetBtn = document.getElementById("reset-filters-btn");
    const emptyResetBtn = document.getElementById("empty-reset-btn");
    [resetBtn, emptyResetBtn].forEach((btn) => {
      if (btn) btn.addEventListener("click", () => resetAllFilters(form));
    });
  }

  function initStatusDelegation() {
    document.querySelectorAll('[data-action="change-status"]').forEach((sel) => {
      sel.dataset.prev = sel.value;
    });

    document.addEventListener("change", (event) => {
      const sel = event.target.closest('[data-action="change-status"]');
      if (!sel) return;
      persistStatus(sel.dataset.id, sel.value, sel);
    });

    document.addEventListener("click", (event) => {
      const saveBtn = event.target.closest('[data-action="toggle-save"]');
      if (!saveBtn) return;
      const current = saveBtn.dataset.status || "New";
      const next = current === "Saved" ? "New" : "Saved";
      persistStatus(saveBtn.dataset.id, next, saveBtn);
    });
  }

  function initScoutButton() {
    const scoutBtn = document.getElementById("run-scout-btn");
    if (!scoutBtn) return;
    const labelEl = scoutBtn.querySelector(".btn-label");
    const defaultText = labelEl ? labelEl.textContent : scoutBtn.textContent;

    scoutBtn.addEventListener("click", async () => {
      scoutBtn.disabled = true;
      scoutBtn.classList.add("is-loading");
      if (labelEl) labelEl.textContent = "Running Scout…";

      try {
        const response = await fetch("/api/scout/run", {
          method: "POST",
          headers: { Accept: "application/json" },
        });
        const data = await response.json();
        updateCounters(data.stats);
        if (data.ok) {
          const toastType = data.status === "partial" ? "warn" : "success";
          showToast(data.message || "Scout agent run completed.", toastType);
          if (window.location.pathname === "/sources") {
            window.setTimeout(() => window.location.reload(), 900);
          } else {
            const form = document.getElementById("filters-form");
            if (form) fetchAndRender(form);
          }
        } else {
          showToast(data.message || "No active sources enabled yet.", "warn");
          if (window.location.pathname === "/sources") {
            window.setTimeout(() => window.location.reload(), 1200);
          }
        }
      } catch {
        showToast("Failed to reach Scout Agent endpoint.", "error");
      } finally {
        scoutBtn.disabled = false;
        scoutBtn.classList.remove("is-loading");
        if (labelEl) labelEl.textContent = defaultText;
      }
    });
  }

  function initLiveScout() {
    if (window.location.pathname !== "/") return;
    const cooldownKey = "internship-finder-last-auto-scout";
    const lastRun = Number(window.localStorage.getItem(cooldownKey) || "0");
    const now = Date.now();
    if (now - lastRun < 30 * 60 * 1000) return;

    window.localStorage.setItem(cooldownKey, String(now));
    const statusNote = document.getElementById("feed-status-note");
    if (statusNote) statusNote.textContent = "Finding live listings…";

    fetch("/api/scout/run", {
      method: "POST",
      headers: { Accept: "application/json" },
    })
      .then(async (response) => {
        const data = await response.json();
        if (!response.ok || !data.ok) {
          throw new Error(data.message || "Live source refresh failed.");
        }
        updateCounters(data.stats);
        const form = document.getElementById("filters-form");
        if (form) await fetchAndRender(form);
        showToast(data.message || "Live listings refreshed.", data.status === "partial" ? "warn" : "success");
      })
      .catch((error) => {
        if (statusNote) statusNote.textContent = "Could not refresh live listings";
        showToast(error.message || "Failed to refresh live listings.", "error");
      });
  }

  function initSourcesPage() {
    const form = document.getElementById("add-source-form");
    if (form) {
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const name = form.querySelector("#source-name")?.value.trim() || "";
        const source_type = form.querySelector("#source-type")?.value || "rss";
        const url = form.querySelector("#source-url")?.value.trim() || "";
        const submitBtn = form.querySelector('button[type="submit"]');
        if (submitBtn) submitBtn.disabled = true;

        try {
          const response = await fetch("/api/sources", {
            method: "POST",
            headers: { "Content-Type": "application/json", Accept: "application/json" },
            body: JSON.stringify({ name, source_type, url, is_active: true }),
          });
          const data = await response.json();
          if (!response.ok || !data.ok) {
            throw new Error(data.error || "Could not add source.");
          }
          showToast(`Added source "${name}".`, "success");
          window.setTimeout(() => window.location.reload(), 450);
        } catch (err) {
          showToast(err.message || "Failed to add source.", "error");
        } finally {
          if (submitBtn) submitBtn.disabled = false;
        }
      });
    }

    const rescoreBtn = document.getElementById("rescore-btn");
    if (rescoreBtn) {
      rescoreBtn.addEventListener("click", async () => {
        rescoreBtn.disabled = true;
        try {
          const response = await fetch("/api/matcher/rescore", {
            method: "POST",
            headers: { Accept: "application/json" },
          });
          const data = await response.json();
          if (!response.ok || !data.ok) {
            throw new Error(data.error || "Re-scoring failed.");
          }
          showToast(data.message || "Re-scored all listings.", "success");
        } catch (err) {
          showToast(err.message || "Failed to re-score listings.", "error");
        } finally {
          rescoreBtn.disabled = false;
        }
      });
    }

    document.addEventListener("click", async (event) => {
      const toggleBtn = event.target.closest('[data-action="toggle-source"]');
      if (toggleBtn) {
        const id = toggleBtn.dataset.id;
        const nextActive = toggleBtn.dataset.active !== "1";
        toggleBtn.disabled = true;
        try {
          const response = await fetch(`/api/sources/${encodeURIComponent(id)}/toggle`, {
            method: "POST",
            headers: { "Content-Type": "application/json", Accept: "application/json" },
            body: JSON.stringify({ is_active: nextActive }),
          });
          const data = await response.json();
          if (!response.ok || !data.ok) {
            throw new Error(data.error || "Failed to update source.");
          }
          toggleBtn.dataset.active = nextActive ? "1" : "0";
          toggleBtn.textContent = nextActive ? "Pause" : "Enable";
          const row = toggleBtn.closest("tr");
          const pill = row?.querySelector('[data-role="source-pill"]');
          if (pill) {
            pill.textContent = nextActive ? "Active" : "Paused";
            pill.className = `status-pill ${nextActive ? "status-applied" : "status-new"}`;
          }
          const activeCountEl = document.getElementById("active-sources-count");
          if (activeCountEl) {
            const count = document.querySelectorAll('[data-action="toggle-source"][data-active="1"]').length;
            activeCountEl.textContent = String(count);
          }
          showToast(`Source ${nextActive ? "enabled" : "paused"}.`, "success");
        } catch (err) {
          showToast(err.message || "Failed to update source.", "error");
        } finally {
          toggleBtn.disabled = false;
        }
        return;
      }

      const deleteBtn = event.target.closest('[data-action="delete-source"]');
      if (deleteBtn) {
        const id = deleteBtn.dataset.id;
        deleteBtn.disabled = true;
        try {
          const response = await fetch(`/api/sources/${encodeURIComponent(id)}`, {
            method: "DELETE",
            headers: { Accept: "application/json" },
          });
          const data = await response.json();
          if (!response.ok || !data.ok) {
            throw new Error(data.error || "Failed to delete source.");
          }
          deleteBtn.closest("tr")?.remove();
          const activeCountEl = document.getElementById("active-sources-count");
          if (activeCountEl) {
            const count = document.querySelectorAll('[data-action="toggle-source"][data-active="1"]').length;
            activeCountEl.textContent = String(count);
          }
          showToast("Source removed.", "info");
        } catch (err) {
          showToast(err.message || "Failed to delete source.", "error");
          deleteBtn.disabled = false;
        }
      }
    });
  }

  function initOutreachStudio() {
    const form = document.getElementById("outreach-form");
    if (!form) return;

    const id = form.dataset.id;
    const recipientEl = document.getElementById("draft-recipient");
    const subjectEl = document.getElementById("draft-subject");
    const bodyEl = document.getElementById("draft-body");
    const attachEl = document.getElementById("attach-resume");
    const confirmEl = document.getElementById("confirm-send-check");
    const saveBtn = document.getElementById("save-draft-btn");
    const sendBtn = document.getElementById("send-email-btn");
    const regenBtn = document.getElementById("regenerate-draft-btn");
    const pillEl = document.getElementById("outreach-status-pill");

    function updateStatusPill(status) {
      if (!pillEl || !status) return;
      pillEl.textContent = status;
      pillEl.className = `status-pill status-${status.toLowerCase()}`;
    }

    if (saveBtn) {
      saveBtn.addEventListener("click", async () => {
        saveBtn.disabled = true;
        try {
          const response = await fetch(`/api/outreach/${encodeURIComponent(id)}/draft`, {
            method: "POST",
            headers: { "Content-Type": "application/json", Accept: "application/json" },
            body: JSON.stringify({
              recipient: recipientEl?.value.trim() || "",
              subject: subjectEl?.value.trim() || "",
              body: bodyEl?.value || "",
            }),
          });
          const data = await response.json();
          if (!response.ok || !data.ok) {
            throw new Error(data.error || "Failed to save draft.");
          }
          updateStatusPill(data.status);
          showToast(data.message || "Draft saved.", "success");
        } catch (err) {
          showToast(err.message || "Could not save draft.", "error");
        } finally {
          saveBtn.disabled = false;
        }
      });
    }

    if (regenBtn) {
      regenBtn.addEventListener("click", async () => {
        regenBtn.disabled = true;
        try {
          const response = await fetch(`/api/outreach/${encodeURIComponent(id)}/regenerate`, {
            method: "POST",
            headers: { Accept: "application/json" },
          });
          const data = await response.json();
          if (!response.ok || !data.ok) {
            throw new Error(data.error || "Could not regenerate draft.");
          }
          if (subjectEl) subjectEl.value = data.draft.subject;
          if (bodyEl) bodyEl.value = data.draft.body;
          if (recipientEl && !recipientEl.value.trim() && data.draft.recipient) {
            recipientEl.value = data.draft.recipient;
          }
          showToast("Tailored draft regenerated.", "info");
        } catch (err) {
          showToast(err.message || "Could not regenerate draft.", "error");
        } finally {
          regenBtn.disabled = false;
        }
      });
    }

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (!confirmEl?.checked) {
        showToast("Please check the confirmation box before sending.", "warn");
        return;
      }

      if (sendBtn) {
        sendBtn.disabled = true;
        sendBtn.textContent = "Sending…";
      }
      try {
        const response = await fetch(`/api/outreach/${encodeURIComponent(id)}/send`, {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          body: JSON.stringify({
            recipient: recipientEl?.value.trim() || "",
            subject: subjectEl?.value.trim() || "",
            body: bodyEl?.value || "",
            attach_resume: Boolean(attachEl?.checked),
            confirmed: true,
          }),
        });
        const data = await response.json();
        if (!response.ok || !data.ok) {
          throw new Error(data.message || data.error || "Failed to send email.");
        }
        updateStatusPill(data.new_status || "Applied");
        if (confirmEl) confirmEl.checked = false;
        showToast(data.message || "Email sent via Gmail!", "success");
      } catch (err) {
        showToast(err.message || "Could not send email.", "error");
      } finally {
        if (sendBtn) {
          sendBtn.disabled = false;
          sendBtn.textContent = "Send via Gmail";
        }
      }
    });
  }

  function initSettingsPage() {
    const form = document.getElementById("settings-form");
    if (form) {
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const submitBtn = form.querySelector('button[type="submit"]');
        if (submitBtn) submitBtn.disabled = true;
        try {
          const response = await fetch("/api/settings", {
            method: "POST",
            headers: { "Content-Type": "application/json", Accept: "application/json" },
            body: JSON.stringify({
              target_keywords: document.getElementById("set-keywords")?.value || "",
              target_locations: document.getElementById("set-locations")?.value || "",
              duration_min_months: document.getElementById("set-min-months")?.value || "1",
              duration_max_months: document.getElementById("set-max-months")?.value || "3",
              sender_name: document.getElementById("set-sender-name")?.value || "",
              resume_path: document.getElementById("set-resume-path")?.value || "",
            }),
          });
          const data = await response.json();
          if (!response.ok || !data.ok) {
            throw new Error(data.error || "Could not save settings.");
          }
          showToast(data.message || "Settings saved.", "success");
        } catch (err) {
          showToast(err.message || "Failed to save settings.", "error");
        } finally {
          if (submitBtn) submitBtn.disabled = false;
        }
      });
    }

    const testBtn = document.getElementById("test-mail-btn");
    const resultEl = document.getElementById("test-mail-result");
    if (testBtn) {
      testBtn.addEventListener("click", async () => {
        testBtn.disabled = true;
        testBtn.textContent = "Testing…";
        if (resultEl) resultEl.textContent = "";
        try {
          const response = await fetch("/api/settings/test-mail", {
            method: "POST",
            headers: { Accept: "application/json" },
          });
          const data = await response.json();
          if (resultEl) resultEl.textContent = data.message || "";
          showToast(data.message || "Connection test complete.", data.ok ? "success" : "warn");
        } catch {
          showToast("Failed to reach Gmail test endpoint.", "error");
        } finally {
          testBtn.disabled = false;
          testBtn.textContent = "Test Gmail Connection";
        }
      });
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    initFilters();
    initStatusDelegation();
    initScoutButton();
    initLiveScout();
    initSourcesPage();
    initOutreachStudio();
    initSettingsPage();
  });
})();
