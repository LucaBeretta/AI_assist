/* Tk feature adapters. Every long operation is a cancellable API job, never a UI worker. */
"use strict";
window.parityui = (() => {
  const el = id => document.getElementById(id);
  const t = (key, vars = {}) => window.i18n ? window.i18n.t(key, vars) : key.replace(/\{(\w+)\}/g, (_, name) => String(vars[name] ?? ""));
  const node = (tag, text, cls = "") => { const item = document.createElement(tag); item.className = cls; if (text != null) item.textContent = text; return item; };
  const call = async (name, ...args) => { const result = await window.pywebview.api[name](...args); if (!result || result.ok === false) throw new Error(window.i18n?.gate?.(result?.error) || result?.error || t("Invalid API response")); return result; };
  const show = id => { const dialog = el(id); if (dialog.showModal) dialog.showModal(); else dialog.open = true; };
  const close = id => { const dialog = el(id); if (dialog.close) dialog.close(); else dialog.open = false; };
  const jobs = new Map(), terminal = new Set();
  let feedback = null, catalog = [], hybrid = null, qualityDirty = false, colibriState = null;
  const updateOperations = ["updates", "install_update", "rollback_update"];
  function offerInstall(available) {
    el("install-update").hidden = el("hourly-install").hidden = !available;
  }
  function outputFor(operation) { return updateOperations.includes(operation) ? "update-result" : operation === "deploy" ? "deploy-output" : "colibri-output"; }
  let catalogOnline = false;
  const colibriDownloads = [];
  const colibriBusy = () => [...jobs.keys()].some(name => name.startsWith("colibri_"));
  function updateControls() {
    const busy = colibriBusy();
    for (const id of ["colibri-start", "colibri-stop", "colibri-catalog", "colibri-web-catalog", "colibri-apply-context", "colibri-browse"]) el(id).disabled = busy;
    for (const [button, available] of colibriDownloads) button.disabled = busy || !available;
    el("colibri-cancel").disabled = !busy || jobs.has("colibri_catalog") || jobs.has("colibri_web_catalog");
    const updating = updateOperations.some(name => jobs.has(name));
    for (const id of ["check-updates", "install-update", "rollback-update", "restart-update", "hourly-install", "hourly-check-updates"]) el(id).disabled = updating;
    el("cancel-update").hidden = !jobs.has("install_update") || jobs.get("install_update").cancellable === false;
    el("deploy-submit").disabled = jobs.has("deploy"); el("deploy-stop").disabled = !jobs.has("deploy");
  }
  async function start(method, args, operation) {
    if (jobs.has(operation)) return;
    if (operation === "updates") offerInstall(false);
    jobs.set(operation, {id: null, stopping: false}); updateControls();
    el(outputFor(operation)).textContent = t("Working…");
    if (operation === "deploy") el("deploy-result").replaceChildren();
    try {
      const result = await call(method, ...args);
      if (!terminal.has(result.job_id)) {
        const job = jobs.get(operation); if (job) { job.id = result.job_id; if (job.stopping) await call("cancel_job", job.id); }
      }
    } catch (failure) { jobs.delete(operation); el(outputFor(operation)).textContent = failure.message; updateControls(); }
  }
  async function cancel(operation) {
    const job = jobs.get(operation); if (!job) return;
    job.stopping = true; el(outputFor(operation)).textContent = t("Stopping…");
    if (job.id) { try { await call("cancel_job", job.id); } catch (failure) { el(outputFor(operation)).textContent = failure.message; } }
  }
  function safeLink(url, label) {
    try {
      const value = new URL(url);
      if (value.protocol !== "https:" || value.username || value.password) throw new Error("invalid link");
      const link = node("a", label || url); link.href = value.href; link.target = "_blank"; link.rel = "noopener noreferrer"; return link;
    } catch (failure) { return node("span", label || String(url)); }
  }
  function renderCatalog() {
    const list = el("colibri-results");
    const query = el("colibri-filter").value.trim().toLowerCase();
    el("colibri-filter-row").hidden = !catalog?.length;
    colibriDownloads.length = 0;
    const rows = (catalog || []).filter(row => [row.name, row.id, row.family, row.summary, row.publisher]
      .some(value => value?.toLowerCase().includes(query)));
    if (catalog?.length && !rows.length) {
      list.replaceChildren(node("p", t("No Colibri models matched that search."), "setting-hint"));
      return;
    }
    list.replaceChildren(...rows.map(row => {
      const card = node("article", null, "model-card");
      if (catalogOnline) {
        card.append(node("h3", row.name, "model-name"));
        if (row.publisher) card.append(node("p", row.publisher, "setting-hint"));
        return card;
      }
      const head = node("div", null, "model-card-head");
      const chat = row.kind === "text";
      const available = chat && row.fits;
      const fit = !chat ? "Other model type" : !row.fits ? "Unavailable on this computer" :
        row.recommended ? "Recommended for this computer" : "Fits this computer";
      head.append(node("h3", row.name, "model-name"), node("span", t(fit), available ? "pill ok" : "pill warn"));
      card.append(head);
      if (row.summary) card.append(node("p", row.summary, "model-purpose"));
      card.append(node("p", t("{v0} GB download · {v1} GB RAM minimum",
        {v0: row.download_gb ?? "?", v1: row.ram_min_gb ?? "?"}), "setting-hint"));
      if (row.reason) card.append(node("p", row.reason, "setting-hint"));
      if (row.license_note) card.append(node("p", row.license_note, "setting-hint"));
      const actions = node("div", null, "model-card-foot");
      const button = node("button", t("Install and start"), "btn primary");
      button.type = "button";
      button.disabled = colibriBusy() || !available;
      button.setAttribute("aria-label", t("Install and start {v0}", {v0: row.name}));
      button.addEventListener("click", () => {
        if (!available || colibriBusy() || el("colibri-context").reportValidity?.() === false) return;
        return start("install_colibri", [row.id, Number(el("colibri-context").value) || 0], "colibri_install");
      });
      colibriDownloads.push([button, available]);
      actions.append(button);
      card.append(actions);
      return card;
    }));
  }
  function updateColibriFolder(folder) {
    const field = el("colibri-folder");
    if (field.value === folder) return;
    field.value = folder;
    catalog = null;
    el("colibri-filter").value = "";
    renderCatalog();
  }
  function onEvent(event) {
    if (!["job_progress", "job_done", "job_error", "job_stopped"].includes(event.type)) return false;
    const job = jobs.get(event.operation);
    if (!job || (job.id && job.id !== event.job_id)) return true;
    job.id = event.job_id;
    const output = el(outputFor(event.operation));
    if (event.type === "job_progress") {
      if (event.text) output.textContent = event.operation === "deploy" ? (output.textContent + "\n" + event.text).slice(-32000) : event.text;
      if (event.operation === "install_update") {
        const bar = el("update-progress");
        bar.hidden = event.cancellable === false;
        if (bar.hidden) job.cancellable = false;
        el("cancel-update").hidden = bar.hidden;
        if (event.total) { bar.max = event.total; bar.value = event.completed; }
        output.textContent = bar.hidden ? t("Installing update…") : t("Downloaded {v0} KB", {v0: Math.ceil((event.completed || 0) / 1024)});
        return true;
      }
      if (event.total) { el("colibri-progress").hidden = false; el("colibri-progress").max = event.total; el("colibri-progress").value = event.completed || 0; }
      return true;
    }
    if (updateOperations.includes(event.operation)) el("update-progress").hidden = true;
    terminal.add(event.job_id); jobs.delete(event.operation); updateControls();
    if (event.operation.startsWith("colibri_")) el("colibri-progress").hidden = true;
    if (event.type !== "job_done") output.textContent = event.error ? (window.i18n?.gate?.(event.error) || t(event.error)) : t("Operation stopped.");
    else if (event.operation === "updates") {
      const result = event.result;
      offerInstall(result.can_install);
      output.textContent = [result.differences.length ? t("Changed files: {v0}", {v0: result.differences.length}) : t("This copy matches upstream."), result.reason ? t(result.reason) : ""].filter(Boolean).join(" ");
    } else if (event.operation === "install_update" || event.operation === "rollback_update") {
      offerInstall(false);
      el("restart-update").hidden = false;
      el("rollback-update").hidden = !event.result.can_rollback;
      output.textContent = t(event.operation === "install_update" ? "Update installed." : "Previous version restored.");
      if (event.result.command) output.append(node("p", t("Before restarting, run this command:"), "setting-hint"), node("code", event.result.command));
    } else if (event.operation === "colibri_catalog" || event.operation === "colibri_web_catalog") {
      catalogOnline = event.operation === "colibri_web_catalog";
      catalog = event.result.models || [];
      el("colibri-filter").value = "";
      renderCatalog();
      output.textContent = t(catalogOnline ? "Online Colibri catalog. Check compatibility to find in-app downloads." : "Catalog ready.");
    } else if (event.operation.startsWith("colibri_")) {
      output.textContent = t("Operation finished."); el("colibri-progress").hidden = true; window.app?.refreshModels();
    } else if (event.operation === "deploy") output.textContent += "\n" + t("Deployment finished.");
    if (event.result?.url && event.operation === "deploy") {
      const value = event.result;
      el("deploy-result").replaceChildren(safeLink(value.url), node("p", value.domain_error || (value.domain_assigned ? t("Domain assigned.") : "")));
    }
    return true;
  }
  function openFeedback(chatId, index) {
    feedback = {chatId, index}; el("feedback-text").value = ""; el("feedback-criteria").value = ""; el("feedback-error").textContent = ""; show("feedback-dialog");
  }
  el("feedback-form").addEventListener("submit", async event => {
    event.preventDefault();
    try {
      const result = await call("prepare_feedback", feedback.chatId, feedback.index, el("feedback-text").value, el("feedback-criteria").value);
      if (window.app.currentChat()?.id !== feedback.chatId) throw new Error(t("Open the original chat before preparing this follow-up."));
      window.app.setPrompt(result.text); window.app.showView("chat"); close("feedback-dialog");
    } catch (failure) { el("feedback-error").textContent = failure.message; }
  });
  el("feedback-cancel").addEventListener("click", () => close("feedback-dialog"));
  function onState(state) {
    hybrid = state.hybrid || {enabled: false, review_model: "", manage_memory: true};
    if (!qualityDirty) el("dev-quality").checked = hybrid.enabled;
    colibriState = state.colibri || {};
    renderColibriState();
  }
  function renderColibriState() {
    if (!colibriState) return;
    updateColibriFolder(colibriState.folder || "");
    el("colibri-state").textContent = t(colibriState.state || "offline") + (colibriState.context_length ? " · " + t("Context length") + ": " + colibriState.context_length : "");
    renderReviewerChoices();
  }
  // Quality review is optional: offer the models Colibri is serving now and say what to do when there are none.
  function renderReviewerChoices() {
    const models = Array.isArray(colibriState?.models) ? colibriState.models : [];
    el("hybrid-model-options").replaceChildren(...models.map(name => { const option = document.createElement("option"); option.value = name; return option; }));
    el("hybrid-model").placeholder = models.length ? t("Choose a Colibri model") : t("No Colibri model available");
    el("hybrid-model-hint").textContent = models.length
      ? t("Choose one of the models Colibri is serving now.")
      : colibriState?.installed
        ? t("Start Colibri in Models to list its models. Until then, leave quality review off.")
        : t("Optional. Colibri is a second AI engine that you install separately. Without it, leave quality review off and Ollama works as usual.");
  }
  async function openSettings() {
    try {
      const state = await call("update_status");
      el("rollback-update").hidden = !state.can_rollback;
      el("restart-update").hidden = !state.restart_ready;
    } catch (error) { el("update-result").textContent = error.message; }
    // The hint must also show when the engine state never arrived (for example, Ollama offline).
    renderReviewerChoices();
    if (!hybrid) return;
    el("hybrid-enabled").checked = hybrid.enabled; el("hybrid-model").value = hybrid.review_model; el("hybrid-memory").checked = hybrid.manage_memory;
    reviewWanted = hybrid.enabled;
    syncReviewer();
  }
  // Quality review saves as soon as something changes. It can only be on once a reviewer model is chosen:
  // while the model field is empty (for example while picking another model) the box is greyed out,
  // and the person's choice comes back with the next model.
  let reviewWanted = false;
  function syncReviewer() {
    const box = el("hybrid-enabled");
    const chosen = Boolean(el("hybrid-model").value.trim());
    if (!box.disabled) reviewWanted = box.checked;
    box.disabled = !chosen;
    box.checked = chosen && reviewWanted;
  }
  async function saveReviewer() {
    syncReviewer();
    if (!hybrid) return;  // the saved settings have not been read yet: never overwrite them with an empty form
    try {
      const result = await call("set_hybrid_settings", el("hybrid-enabled").checked, el("hybrid-model").value.trim(), el("hybrid-memory").checked);
      hybrid = result.hybrid; qualityDirty = false; el("dev-quality").checked = hybrid.enabled; el("hybrid-status").textContent = t("Saved.");
    } catch (failure) { el("hybrid-status").textContent = failure.message; }
  }
  el("hybrid-form").addEventListener("submit", event => { event.preventDefault(); saveReviewer(); });
  for (const id of ["hybrid-enabled", "hybrid-memory", "hybrid-model"]) el(id).addEventListener("change", saveReviewer);
  el("hybrid-model").addEventListener("input", syncReviewer);
  el("dev-quality").addEventListener("change", () => { qualityDirty = true; });
  el("check-updates").addEventListener("click", () => start("check_updates", [], "updates"));
  el("install-update").addEventListener("click", () => start("install_update", [], "install_update"));
  el("hourly-install").addEventListener("click", async () => {
    close("hourly-dialog");
    if (!el("settings-dialog").open) await window.app.openSettings();
    await start("install_update", [], "install_update");
  });
  el("cancel-update").addEventListener("click", () => cancel("install_update"));
  el("rollback-update").addEventListener("click", () => start("rollback_update", [], "rollback_update"));
  el("restart-update").addEventListener("click", async () => {
    try { await call("restart_app"); } catch (error) { el("update-result").textContent = error.message; }
  });
  el("create-shortcut").addEventListener("click", async () => {
    try { await call("create_shortcut"); el("shortcut-result").textContent = t("Desktop shortcut created."); }
    catch (error) { el("shortcut-result").textContent = error.message; }
  });
  el("colibri-browse").addEventListener("click", async () => {
    try {
      const chosen = await call("choose_folder");
      if (!chosen.cancelled) {
        const result = await call("set_colibri_folder", chosen.path);
        colibriState = {...colibriState, folder: result.folder};
        updateColibriFolder(result.folder);
        el("colibri-output").textContent = "";
      }
    }
    catch (failure) { el("colibri-output").textContent = failure.message; }
  });
  el("colibri-catalog").addEventListener("click", () => start("colibri_catalog", [], "colibri_catalog"));
  el("colibri-web-catalog").addEventListener("click", () => start("colibri_web_catalog", [], "colibri_web_catalog"));
  el("colibri-start").addEventListener("click", () => start("start_colibri", [], "colibri_start"));
  el("colibri-stop").addEventListener("click", () => start("stop_colibri", [], "colibri_stop"));
  el("colibri-filter").addEventListener("input", renderCatalog);
  el("colibri-apply-context").addEventListener("click", () => start("set_colibri_context", [Number(el("colibri-context").value) || 0], "colibri_context"));
  el("colibri-cancel").addEventListener("click", () => { for (const name of jobs.keys()) if (name.startsWith("colibri_")) cancel(name); });
  el("deploy-open").addEventListener("click", () => { el("deploy-folder").value = el("dev-project").value; el("deploy-confirm").checked = false; show("deploy-dialog"); });
  el("deploy-close").addEventListener("click", () => close("deploy-dialog"));
  el("deploy-stop").addEventListener("click", () => cancel("deploy"));
  el("deploy-form").addEventListener("submit", event => {
    event.preventDefault();
    if (!el("deploy-confirm").checked) { el("deploy-output").textContent = t("Confirm the upload before deploying."); return; }
    start("deploy_vercel", [el("deploy-folder").value, el("deploy-project").value, el("deploy-scope").value, el("deploy-domain").value], "deploy");
  });
  window.addEventListener("languagechange", () => { renderCatalog(); renderColibriState(); });
  updateControls();
  return {onEvent, onState, openSettings, openFeedback};
})();
