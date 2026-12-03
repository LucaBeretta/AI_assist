/* Manual pairing only: reading settings never enables the LAN service. */
"use strict";
window.sharingui = (() => {
  const el = id => document.getElementById(id);
  const t = (key, vars = {}) => window.i18n ? window.i18n.t(key, vars) : key.replace(/\{(\w+)\}/g, (_, name) => String(vars[name] ?? ""));
  let host = null, timer = null, busy = false, refreshRequested = false, refreshFailed = false;
  const source = document.documentElement?.dataset?.computeSource === "window" ? ["compute"] : [];
  const pairedMessage = source.length ? "Device paired securely. Look for Live under Paired computers." :
    "Device paired securely. Open Compute to check live usage.";
  const call = async (name, ...args) => { const value = await window.pywebview.api[name](...args); if (!value || value.ok === false) throw new Error(window.i18n?.gate?.(value?.error) || value?.error || t("Invalid API response")); return value; };
  function countdown() {
    const seconds = host?.pin ? Math.max(0, Math.ceil(host.expires_at - Date.now() / 1000)) : 0;
    el("sharing-pin").textContent = seconds ? host.pin : "";
    const message = !host?.pin ? "Code used or locked. Get a new code." :
      refreshFailed ? "Could not refresh. Get a new code." : "Refreshing pairing code…";
    el("sharing-expiry").textContent = seconds ? t("Refreshes in {v0} s", {v0: seconds}) : t(message);
    return seconds;
  }
  async function tick() {
    if (countdown() || !host?.pin || busy || refreshRequested || document.hidden ||
        el("sharing-details").getClientRects?.().length === 0) return;
    refreshRequested = true;
    try {
      const state = await call("refresh_pairing_pin");
      if (!busy) render(state);
    } catch {
      refreshFailed = true;
      countdown();
    }
  }
  function render(state) {
    el("sharing-enabled").checked = Boolean(state.enabled);
    if (state.enabled) el("sharing-usage").checked = Boolean(state.usage);
    if (state.enabled) el("sharing-ai").checked = Boolean(state.ai);
    renderClients(state.clients || []);
    host = state.host;
    el("sharing-details").hidden = !host;
    el("sharing-new-pin").disabled = busy || !host;
    el("sharing-address").disabled = busy || Boolean(host);
    if (host) el("sharing-address").value = host.address;
    refreshRequested = false;
    refreshFailed = false;
    if (timer !== null) window.clearInterval?.(timer);
    timer = null;
    if (host) {
      el("sharing-endpoint").textContent = `${host.address}:${host.port}`;
      el("sharing-code").textContent = host.verification_code;
      countdown(); timer = window.setInterval?.(tick, 1000) ?? null;
    }
    el("sharing-peers").replaceChildren(...Object.entries(state.peers || {}).map(([id, peer]) => {
      const item = document.createElement("li"); item.textContent = `${peer.name ? `${peer.name} (${id.slice(0, 8)})` : id} · ${peer.address}:${peer.port}`; return item;
    }));
  }
  function renderClients(clients) {
    el("sharing-clients-box").hidden = !clients.length;
    el("sharing-clients").replaceChildren(...clients.map(client => {
      const item = document.createElement("li");
      const label = document.createElement("label");
      label.className = "check-row";
      const box = document.createElement("input");
      box.type = "checkbox";
      box.checked = Boolean(client.ai);
      box.addEventListener("change", async () => {
        box.disabled = true;
        try { renderClients((await call("allow_shared_ai", client.id, box.checked)).clients || []); }
        catch (error) { box.checked = !box.checked; box.disabled = false; el("sharing-status").textContent = error.message; }
      });
      const text = document.createElement("span");
      // The name is chosen by the other device: the ID beside it is what tells two devices apart.
      const shown = client.name ? `${client.name} (${client.id.slice(0, 8)})` : t("Device {v0}", {v0: client.id.slice(0, 8)});
      text.textContent = t("{v0} may use this computer's AI", {v0: shown});
      label.append(box, text);
      item.append(label);
      return item;
    }));
  }
  async function openSettings() {
    try { render(await call("sharing_state")); }
    catch (error) { el("sharing-status").textContent = error.message; }
  }
  async function run(name, ...args) {
    if (busy) return;
    busy = true;
    el("sharing-enabled").disabled = true;
    el("sharing-address").disabled = true;
    el("sharing-usage").disabled = true;
    el("sharing-ai").disabled = true;
    el("sharing-new-pin").disabled = true;
    el("pair-submit").disabled = true;
    el("sharing-status").textContent = t("Working…");
    try { await call(name, ...args, ...source); }
    catch (error) { el("sharing-status").textContent = error.message; await openSettings(); unlock(); }
  }
  function unlock() {
    busy = false;
    el("sharing-enabled").disabled = false;
    el("sharing-address").disabled = Boolean(host);
    el("sharing-new-pin").disabled = !host;
    el("sharing-usage").disabled = false;
    el("sharing-ai").disabled = false;
    el("pair-submit").disabled = false;
  }
  const choices = () => [el("sharing-address").value.trim(), Boolean(el("sharing-usage").checked), Boolean(el("sharing-ai").checked)];
  function onEvent(event) {
    if (event.operation !== "sharing" || !event.type.startsWith("job_")) return false;
    if (event.type !== "job_progress") {
      const message = event.type === "job_stopped" ? "Stopped" :
        event.type === "job_done" && event.result?.peer_id ? pairedMessage : "Done";
      el("sharing-status").textContent = event.error || t(message);
      openSettings().finally(unlock);
    }
    return true;
  }
  el("sharing-enabled").addEventListener("change", () => run("set_sharing", el("sharing-enabled").checked, ...choices()));
  // Changing the usage or AI choice while pairing is on restarts the service with the new choice.
  el("sharing-usage").addEventListener("change", () => { if (el("sharing-enabled").checked) run("set_sharing", true, ...choices()); });
  el("sharing-ai").addEventListener("change", () => { if (el("sharing-enabled").checked) run("set_sharing", true, ...choices()); });
  el("sharing-new-pin").addEventListener("click", () => run("new_pairing_pin"));
  el("pair-form").addEventListener("submit", event => {
    event.preventDefault();
    const endpoint = el("pair-endpoint");
    const parts = /^(\d{1,3}(?:\.\d{1,3}){3}):(\d{1,5})$/.exec(endpoint.value.trim());
    const port = Number(parts?.[2]);
    if (!parts || port < 1 || port > 65535 || parts[1].split(".").some(part => Number(part) > 255)) {
      el("sharing-status").textContent = t("Enter the address and port shown on the other computer.");
      endpoint.focus?.();
      return;
    }
    const pin = el("pair-pin").value.trim(); el("pair-pin").value = "";
    return run("pair_device", parts[1], port, el("pair-code").value.trim(), pin);
  });
  return {openSettings, onEvent};
})();
