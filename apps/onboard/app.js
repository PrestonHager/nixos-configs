(function () {
  "use strict";

  var state = null;

  function $(id) { return document.getElementById(id); }

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        if (k === "class") node.className = attrs[k];
        else if (k === "text") node.textContent = attrs[k];
        else if (k.indexOf("on") === 0 && typeof attrs[k] === "function") node.addEventListener(k.slice(2), attrs[k]);
        else node.setAttribute(k, attrs[k]);
      });
    }
    (children || []).forEach(function (c) {
      if (typeof c === "string") node.appendChild(document.createTextNode(c));
      else if (c) node.appendChild(c);
    });
    return node;
  }

  function showAlert(msg, kind) {
    var box = $("global-alert");
    box.textContent = msg;
    box.className = "alert " + (kind || "ok");
    box.classList.remove("hidden");
  }

  function clearAlert() {
    $("global-alert").classList.add("hidden");
  }

  async function api(url, opts) {
    opts = opts || {};
    var headers = opts.headers || {};
    if (opts.body && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
    if (opts.method === "POST" && state && state.csrf) headers["X-CSRF-Token"] = state.csrf;
    var res = await fetch(url, {
      method: opts.method || "GET",
      headers: headers,
      body: opts.body ? JSON.stringify(opts.body) : undefined,
      credentials: "same-origin",
    });
    var data = await res.json().catch(function () { return {}; });
    if (res.status === 401 && data.loginUrl) {
      window.location.href = data.loginUrl;
      throw new Error("Redirecting to login");
    }
    if (!res.ok) throw new Error(data.error || ("HTTP " + res.status));
    return data;
  }

  function groupKind(name) {
    if (name === "coolify_admin" || name === "coolify_member") return "coolify";
    if (name.indexOf("srv-") === 0 || name.indexOf("sudo-") === 0) return "server";
    var knownApps = [
      "admin", "dashboard_admin", "grafana_admin", "homebridge_admin",
      "jellyfin_admin", "jellyfin_user", "matrix_admin", "nextcloud_admin",
      "pterodactyl_admin", "pterodactyl_test_admin", "technitium_admin", "wg-admin"
    ];
    if (knownApps.indexOf(name) >= 0) return "app";
    return "other";
  }

  function makeCheck(name, value, checked, labelText) {
    var input = el("input", { type: "checkbox", name: name, value: value });
    input.checked = !!checked;
    return el("label", { class: "check-item" }, [input, labelText || value]);
  }

  function checkedValues(container, selector) {
    return Array.prototype.slice.call(container.querySelectorAll(selector || "input[type=checkbox]:checked"))
      .map(function (i) { return i.value; });
  }

  function coolifyMembershipByEmail(email) {
    var target = (email || "").toLowerCase();
    return (state.coolify.memberships || []).find(function (m) {
      return (m.email || "").toLowerCase() === target && m.team_id === 0;
    }) || null;
  }

  function describeCoolifyAccess(membership) {
    if (!membership) return "None";
    if (membership.role === "owner") return "Owner (all)";
    if (membership.role === "admin") return "Admin (all)";
    var grants = membership.access;
    if (typeof grants === "string") {
      try { grants = JSON.parse(grants); } catch (e) { grants = []; }
    }
    if (!Array.isArray(grants) || grants.length === 0) return "Member (team read)";
    var pmap = {};
    (state.coolify.projects || []).forEach(function (p) { pmap[p.uuid] = p.name; });
    return grants.map(function (g) {
      var label = g.scope === "project" ? (pmap[g.uuid] || g.uuid) : g.scope;
      return label + " [" + (g.levels || []).join(",") + "]";
    }).join(", ");
  }

  function renderTabs() {
    document.querySelectorAll(".tab").forEach(function (btn) {
      btn.addEventListener("click", function () {
        document.querySelectorAll(".tab").forEach(function (b) { b.classList.remove("active"); });
        document.querySelectorAll(".panel").forEach(function (p) { p.classList.add("hidden"); });
        btn.classList.add("active");
        $("tab-" + btn.dataset.tab).classList.remove("hidden");
      });
    });
  }

  function applyPreset(preset) {
    // Clear existing group checkboxes
    document.querySelectorAll("#create-user-form input[name=group]").forEach(function (cb) {
      cb.checked = (preset.groups || []).indexOf(cb.value) >= 0;
    });
    // Coolify mode
    var mode = preset.coolifyMode || "none";
    document.querySelectorAll("input[name=coolifyMode]").forEach(function (r) {
      r.checked = r.value === mode;
    });
    toggleCoolifyBox("coolifyMode", "coolify-member-box");
    $("f-coolify-level").value = preset.coolifyLevel || "root";
    var wantProjects = preset.coolifyProjectNames || [];
    document.querySelectorAll("#coolify-project-checks input[type=checkbox]").forEach(function (cb) {
      cb.checked = wantProjects.indexOf(cb.dataset.name) >= 0;
    });
    showAlert("Applied preset: " + preset.name, "ok");
  }

  function toggleCoolifyBox(radioName, boxId) {
    var sel = document.querySelector("input[name=" + radioName + "]:checked");
    var mode = sel ? sel.value : "none";
    $(boxId).classList.toggle("hidden", mode !== "member");
  }

  function renderCreateForm() {
    // Presets
    var chips = $("preset-chips");
    chips.textContent = "";
    (state.presets || []).forEach(function (p) {
      chips.appendChild(el("button", {
        type: "button",
        class: "chip",
        title: p.description || "",
        text: p.name,
        onclick: function () { applyPreset(p); }
      }));
    });

    // Coolify projects
    var pc = $("coolify-project-checks");
    pc.textContent = "";
    (state.coolify.projects || []).forEach(function (p) {
      var input = el("input", { type: "checkbox", value: p.uuid, "data-name": p.name });
      pc.appendChild(el("label", { class: "check-item" }, [input, p.name]));
    });

    // Groups
    var apps = $("groups-apps");
    var srvs = $("groups-servers");
    var other = $("groups-other");
    apps.textContent = ""; srvs.textContent = ""; other.textContent = "";
    var otherCount = 0;
    (state.groups || []).forEach(function (g) {
      var kind = groupKind(g.name);
      if (kind === "coolify") return;
      var node = makeCheck("group", g.name, false, g.name);
      if (kind === "app") apps.appendChild(node);
      else if (kind === "server") srvs.appendChild(node);
      else { other.appendChild(node); otherCount++; }
    });
    $("groups-other-wrap").classList.toggle("hidden", otherCount === 0);
  }

  function renderUsersTable() {
    var tbody = $("users-tbody");
    tbody.textContent = "";
    (state.users || []).forEach(function (u) {
      var membership = coolifyMembershipByEmail(u.email);
      var groupBadges = (u.groups || []).map(function (g) {
        return el("span", { class: "badge grp", text: g });
      });
      var statusBadge = u.enabled
        ? el("span", { class: "badge ok", text: "enabled" })
        : el("span", { class: "badge off", text: "disabled" });
      var actions = el("div", { class: "actions-cell" }, [
        el("button", {
          type: "button",
          class: "btn btn-sm btn-ghost",
          text: "Edit access",
          onclick: function () { openEditModal(u); }
        }),
        el("button", {
          type: "button",
          class: "btn btn-sm btn-ghost",
          text: "Send VPN",
          onclick: function () { openVpnModal(u); }
        }),
        el("button", {
          type: "button",
          class: "btn btn-sm btn-ghost",
          text: "Resend invite",
          onclick: async function () {
            try {
              await api("/api/users/" + encodeURIComponent(u.id) + "/resend-invite", { method: "POST", body: {} });
              showAlert("Invite email sent to " + u.email, "ok");
            } catch (err) {
              showAlert(err.message, "err");
            }
          }
        }),
        el("button", {
          type: "button",
          class: "btn btn-sm " + (u.enabled ? "btn-danger" : "btn-ghost"),
          text: u.enabled ? "Disable" : "Enable",
          onclick: async function () {
            try {
              await api("/api/users/" + encodeURIComponent(u.id) + "/enabled", {
                method: "POST",
                body: { enabled: !u.enabled }
              });
              showAlert((u.enabled ? "Disabled " : "Enabled ") + u.username, "ok");
              await reload();
            } catch (err) {
              showAlert(err.message, "err");
            }
          }
        }),
      ]);

      tbody.appendChild(el("tr", null, [
        el("td", null, [el("strong", { text: u.username }), el("div", { class: "muted small", text: (u.firstName + " " + u.lastName).trim() })]),
        el("td", null, [u.email || "—", u.emailVerified ? el("div", { class: "muted small", text: "verified" }) : ""]),
        el("td", null, [statusBadge]),
        el("td", { class: "small", text: (u.vpnPeers || 0) > 0 ? (u.vpnPeers + " peer" + (u.vpnPeers === 1 ? "" : "s")) : "none" }),
        el("td", { class: "small", text: describeCoolifyAccess(membership) }),
        el("td", null, groupBadges.length ? groupBadges : [el("span", { class: "muted small", text: "none" })]),
        el("td", null, [actions]),
      ]));
    });
  }

  function renderTeamsTab() {
    var ov = $("coolify-projects-overview");
    ov.textContent = "";
    (state.coolify.projects || []).forEach(function (p) {
      var who = (state.coolify.memberships || []).filter(function (m) {
        if (m.role === "owner" || m.role === "admin") return true;
        var grants = m.access;
        if (typeof grants === "string") {
          try { grants = JSON.parse(grants); } catch (e) { grants = []; }
        }
        return Array.isArray(grants) && grants.some(function (g) { return g.scope === "project" && g.uuid === p.uuid; });
      }).map(function (m) { return m.email + " (" + m.role + ")"; });

      ov.appendChild(el("div", { class: "item-box" }, [
        el("div", { class: "item-head" }, [
          el("strong", { text: p.name }),
          el("code", { class: "muted small", text: p.uuid })
        ]),
        el("div", { class: "muted small", text: who.length ? who.join(", ") : "No members" })
      ]));
    });

    var pl = $("presets-list");
    pl.textContent = "";
    (state.presets || []).forEach(function (p) {
      var meta = [];
      if (p.coolifyMode === "admin") meta.push("Coolify: admin");
      else if (p.coolifyMode === "member") meta.push("Coolify: " + (p.coolifyProjectNames || []).join(", ") + " (" + p.coolifyLevel + ")");
      if ((p.groups || []).length) meta.push("Groups: " + p.groups.join(", "));
      pl.appendChild(el("div", { class: "item-box" }, [
        el("div", { class: "item-head" }, [
          el("strong", { text: p.name }),
          el("div", { class: "actions-cell" }, [
            el("button", {
              type: "button",
              class: "btn btn-sm btn-ghost",
              text: "Edit",
              onclick: function () { startEditPreset(p); }
            }),
            el("button", {
              type: "button",
              class: "btn btn-sm btn-danger",
              text: "Delete",
              onclick: async function () {
                try {
                  await api("/api/presets/" + encodeURIComponent(p.id), { method: "POST", body: { delete: true } });
                  if ($("p-id").value === p.id) resetPresetForm();
                  showAlert("Deleted preset " + p.name, "ok");
                  await reload();
                } catch (err) {
                  showAlert(err.message, "err");
                }
              }
            })
          ])
        ]),
        p.description ? el("div", { class: "small", text: p.description }) : null,
        el("div", { class: "muted small", text: meta.join(" · ") || "Empty preset" }),
      ]));
    });

    var pp = $("p-projects");
    var prevChecked = checkedValues(pp);
    pp.textContent = "";
    (state.coolify.projects || []).forEach(function (p) {
      var input = el("input", { type: "checkbox", value: p.name });
      input.checked = prevChecked.indexOf(p.name) >= 0;
      pp.appendChild(el("label", { class: "check-item" }, [input, p.name]));
    });
    togglePresetCoolifyWrap();
  }

  function togglePresetCoolifyWrap() {
    $("p-member-wrap").classList.toggle("hidden", $("p-cmode").value !== "member");
  }

  function startEditPreset(p) {
    $("p-id").value = p.id;
    $("p-name").value = p.name || "";
    $("p-desc").value = p.description || "";
    $("p-cmode").value = p.coolifyMode || "none";
    $("p-clevel").value = p.coolifyLevel || "root";
    $("p-groups").value = (p.groups || []).join(", ");
    var want = p.coolifyProjectNames || [];
    document.querySelectorAll("#p-projects input[type=checkbox]").forEach(function (cb) {
      cb.checked = want.indexOf(cb.value) >= 0;
    });
    togglePresetCoolifyWrap();
    $("preset-form-title").textContent = "Edit preset: " + p.name;
    $("p-submit-btn").textContent = "Update preset";
    $("p-cancel-btn").classList.remove("hidden");
    $("preset-form").scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function resetPresetForm() {
    $("preset-form").reset();
    $("p-id").value = "";
    document.querySelectorAll("#p-projects input[type=checkbox]").forEach(function (cb) { cb.checked = false; });
    togglePresetCoolifyWrap();
    $("preset-form-title").textContent = "Add preset";
    $("p-submit-btn").textContent = "Save preset";
    $("p-cancel-btn").classList.add("hidden");
  }

  function openEditModal(u) {
    $("e-uid").value = u.id;
    $("edit-title").textContent = "Edit access: " + u.username;
    var m = coolifyMembershipByEmail(u.email);
    var mode = "none";
    var level = "root";
    var uuids = [];
    if (m) {
      if (m.role === "owner" || m.role === "admin") mode = "admin";
      else {
        mode = "member";
        var grants = m.access;
        if (typeof grants === "string") {
          try { grants = JSON.parse(grants); } catch (e) { grants = []; }
        }
        if (Array.isArray(grants)) {
          grants.forEach(function (g) {
            if (g.scope === "project") {
              uuids.push(g.uuid);
              if ((g.levels || []).length) level = g.levels[0];
            }
          });
        }
      }
    }
    document.querySelectorAll("input[name=editCoolifyMode]").forEach(function (r) {
      r.checked = r.value === mode;
    });
    toggleCoolifyBox("editCoolifyMode", "edit-coolify-member-box");
    $("e-coolify-level").value = level;

    var ep = $("e-coolify-projects");
    ep.textContent = "";
    (state.coolify.projects || []).forEach(function (p) {
      ep.appendChild(makeCheck("editCoolifyProject", p.uuid, uuids.indexOf(p.uuid) >= 0, p.name));
    });

    var eg = $("e-groups");
    eg.textContent = "";
    (state.groups || []).forEach(function (g) {
      if (groupKind(g.name) === "coolify") return;
      eg.appendChild(makeCheck("editGroup", g.name, (u.groups || []).indexOf(g.name) >= 0, g.name));
    });

    $("edit-modal").classList.remove("hidden");
  }

  function openVpnModal(u) {
    $("v-uid").value = u.id;
    $("vpn-modal-title").textContent = "Send encrypted VPN config: " + u.username;
    $("v-peer").value = u.username + "-laptop";
    $("v-enc").value = "aes256_zip";
    $("v-pgp").value = "";
    $("v-pgp-wrap").classList.add("hidden");
    $("v-result").classList.add("hidden");
    $("v-copy-pw").classList.add("hidden");
    $("v-result-pw").classList.add("hidden");
    $("vpn-modal").classList.remove("hidden");
  }

  async function reload() {
    state = await api("/api/state");
    $("me-label").textContent = state.me.username;
    $("guide-link").href = state.urls.guide;
    renderCreateForm();
    renderUsersTable();
    renderTeamsTab();
    renderServersTab();
  }

  function wireEvents() {
    renderTabs();
    document.querySelectorAll("input[name=coolifyMode]").forEach(function (r) {
      r.addEventListener("change", function () { toggleCoolifyBox("coolifyMode", "coolify-member-box"); });
    });
    document.querySelectorAll("input[name=editCoolifyMode]").forEach(function (r) {
      r.addEventListener("change", function () { toggleCoolifyBox("editCoolifyMode", "edit-coolify-member-box"); });
    });

    $("logout-btn").addEventListener("click", async function () {
      var res = await fetch("/auth/logout", { method: "POST", credentials: "same-origin" });
      var data = await res.json().catch(function () { return {}; });
      window.location.href = data.logoutUrl || "/";
    });

    $("f-create-vpn").addEventListener("change", function () {
      $("vpn-options-box").classList.toggle("hidden", !$("f-create-vpn").checked);
    });
    $("f-vpn-enc").addEventListener("change", function () {
      $("vpn-pgp-wrap").classList.toggle("hidden", $("f-vpn-enc").value !== "pgp");
    });
    $("v-enc").addEventListener("change", function () {
      $("v-pgp-wrap").classList.toggle("hidden", $("v-enc").value !== "pgp");
    });
    $("vpn-close").addEventListener("click", function () { $("vpn-modal").classList.add("hidden"); });
    $("vpn-cancel").addEventListener("click", function () { $("vpn-modal").classList.add("hidden"); });
    $("v-copy-pw").addEventListener("click", function () {
      navigator.clipboard.writeText($("v-result-pw").textContent);
      showAlert("VPN ZIP passphrase copied.", "ok");
    });
    $("copy-vpn-pw-btn").addEventListener("click", function () {
      navigator.clipboard.writeText($("vpn-pw-val").textContent);
      showAlert("VPN ZIP passphrase copied.", "ok");
    });

    $("vpn-form").addEventListener("submit", async function (e) {
      e.preventDefault();
      var btn = $("v-submit");
      btn.disabled = true;
      try {
        var uid = $("v-uid").value;
        var res = await api("/api/users/" + encodeURIComponent(uid) + "/vpn", {
          method: "POST",
          body: {
            vpnPeerName: $("v-peer").value.trim(),
            vpnEncryption: $("v-enc").value,
            vpnPgpKey: $("v-pgp").value.trim(),
          }
        });
        $("v-result-title").textContent = "Sent " + res.attachment + " to " + res.email;
        $("v-result-detail").textContent = "Peer " + res.peerName + " (" + (res.addresses || []).join(", ") + ").";
        if (res.zipPassphrase) {
          $("v-result-pw").textContent = res.zipPassphrase;
          $("v-result-pw").classList.remove("hidden");
          $("v-copy-pw").classList.remove("hidden");
        } else {
          $("v-result-pw").classList.add("hidden");
          $("v-copy-pw").classList.add("hidden");
        }
        $("v-result").classList.remove("hidden");
        await reload();
      } catch (err) {
        showAlert(err.message, "err");
      } finally {
        btn.disabled = false;
      }
    });

    $("reset-btn").addEventListener("click", function () {
      $("create-user-form").reset();
      $("vpn-options-box").classList.toggle("hidden", !$("f-create-vpn").checked);
      $("vpn-pgp-wrap").classList.add("hidden");
      toggleCoolifyBox("coolifyMode", "coolify-member-box");
      $("result-card").classList.add("hidden");
      clearAlert();
    });

    $("create-user-form").addEventListener("submit", async function (e) {
      e.preventDefault();
      clearAlert();
      var btn = $("submit-btn");
      btn.disabled = true;
      try {
        var coolifyMode = (document.querySelector("input[name=coolifyMode]:checked") || {}).value || "none";
        var body = {
          username: $("f-username").value.trim().toLowerCase(),
          email: $("f-email").value.trim().toLowerCase(),
          firstName: $("f-first").value.trim(),
          lastName: $("f-last").value.trim(),
          sendInvite: $("f-send-invite").checked,
          generateTempPassword: $("f-gen-pw").checked,
          createVpn: $("f-create-vpn").checked,
          vpnPeerName: $("f-vpn-peer").value.trim() || ($("f-username").value.trim().toLowerCase() + "-laptop"),
          vpnEncryption: $("f-vpn-enc").value,
          vpnPgpKey: $("f-vpn-pgp").value.trim(),
          coolifyMode: coolifyMode,
          coolifyLevel: $("f-coolify-level").value,
          coolifyProjectUuids: checkedValues($("coolify-project-checks")),
          groups: checkedValues($("create-user-form"), "input[name=group]:checked"),
        };
        var res = await api("/api/users", { method: "POST", body: body });
        var ul = $("result-steps");
        ul.textContent = "";
        (res.steps || []).forEach(function (s) {
          ul.appendChild(el("li", null, [
            el("span", { class: s.ok ? "step-ok" : "step-fail", text: s.ok ? "✓" : "✗" }),
            el("strong", { text: s.label }),
            el("span", { class: "muted small", text: s.detail || "" }),
          ]));
        });
        if (res.tempPassword) {
          $("temp-pw-val").textContent = res.tempPassword;
          $("temp-pw-box").classList.remove("hidden");
        } else {
          $("temp-pw-box").classList.add("hidden");
        }
        if (res.vpnZipPassphrase) {
          $("vpn-pw-val").textContent = res.vpnZipPassphrase;
          $("vpn-pw-box").classList.remove("hidden");
        } else {
          $("vpn-pw-box").classList.add("hidden");
        }
        $("handoff-text").textContent = res.handoff;
        $("res-wg-peer").textContent = res.suggestedWgPeer;
        $("res-wg-link").href = state.urls.wgPortal;
        $("res-kc-link").href = state.urls.keycloakAdmin;
        $("result-card").classList.remove("hidden");
        $("result-card").scrollIntoView({ behavior: "smooth" });
        showAlert("Created user " + res.username, "ok");
        await reload();
      } catch (err) {
        showAlert(err.message, "err");
      } finally {
        btn.disabled = false;
      }
    });

    $("copy-handoff-btn").addEventListener("click", function () {
      navigator.clipboard.writeText($("handoff-text").textContent);
      showAlert("Handoff message copied.", "ok");
    });
    $("copy-pw-btn").addEventListener("click", function () {
      navigator.clipboard.writeText($("temp-pw-val").textContent);
      showAlert("Temporary password copied.", "ok");
    });

    $("edit-close").addEventListener("click", function () { $("edit-modal").classList.add("hidden"); });
    $("edit-cancel").addEventListener("click", function () { $("edit-modal").classList.add("hidden"); });

    $("edit-form").addEventListener("submit", async function (e) {
      e.preventDefault();
      try {
        var uid = $("e-uid").value;
        var mode = (document.querySelector("input[name=editCoolifyMode]:checked") || {}).value || "none";
        await api("/api/users/" + encodeURIComponent(uid) + "/access", {
          method: "POST",
          body: {
            groups: checkedValues($("e-groups")),
            coolifyMode: mode,
            coolifyLevel: $("e-coolify-level").value,
            coolifyProjectUuids: checkedValues($("e-coolify-projects")),
          }
        });
        $("edit-modal").classList.add("hidden");
        showAlert("Updated user access.", "ok");
        await reload();
      } catch (err) {
        showAlert(err.message, "err");
      }
    });

    $("p-cmode").addEventListener("change", togglePresetCoolifyWrap);
    $("p-cancel-btn").addEventListener("click", resetPresetForm);

    $("preset-form").addEventListener("submit", async function (e) {
      e.preventDefault();
      try {
        var editingId = $("p-id").value.trim();
        await api("/api/presets", {
          method: "POST",
          body: {
            id: editingId || undefined,
            name: $("p-name").value.trim(),
            description: $("p-desc").value.trim(),
            coolifyMode: $("p-cmode").value,
            coolifyLevel: $("p-clevel").value,
            coolifyProjectNames: checkedValues($("p-projects")),
            groups: $("p-groups").value.split(",").map(function (s) { return s.trim(); }).filter(Boolean),
          }
        });
        resetPresetForm();
        showAlert(editingId ? "Team preset updated." : "Team preset saved.", "ok");
        await reload();
      } catch (err) {
        showAlert(err.message, "err");
      }
    });
  }

  var currentSrvBundle = null;
  var currentSrvFile = null;
  var selectedPlannedId = null;

  function wtStorageKey(host) {
    return "onboard_wt_" + (host || "custom");
  }

  function loadWtDone(host) {
    try {
      return JSON.parse(localStorage.getItem(wtStorageKey(host)) || "{}") || {};
    } catch (e) {
      return {};
    }
  }

  function saveWtDone(host, map) {
    try {
      localStorage.setItem(wtStorageKey(host), JSON.stringify(map));
    } catch (e) {}
  }

  function findPlannedServer(idOrHost) {
    var list = (state && state.serverProvisioning && state.serverProvisioning.plannedServers) || [];
    return list.find(function (p) { return p.id === idOrHost || p.hostname === idOrHost; }) || null;
  }

  function selectPlannedServer(planned) {
    if (!planned) return;
    selectedPlannedId = planned.id;
    $("s-hostname").value = planned.hostname || "";
    $("s-ip").value = planned.ip || "";
    $("s-iface").value = planned.lanInterface || "eno1";
    $("s-gateway").value = planned.gateway || "192.168.5.1";
    $("s-idrac").value = planned.idracIp || "";
    $("s-boot").value = planned.bootMode || "uefi";
    $("s-swap").value = planned.swapSize || "8G";
    $("s-desc").value = planned.description || "";
    $("s-lifecycle").value = "active";
    var presets = (state.serverProvisioning && state.serverProvisioning.presets) || [];
    var preset = presets.find(function (p) { return p.id === planned.defaultPreset; });
    if (preset) applyServerPreset(preset);
    if (currentSrvBundle && currentSrvBundle.spec && currentSrvBundle.spec.hostname !== planned.hostname) {
      currentSrvBundle = null;
      currentSrvFile = null;
      $("srv-result-card").classList.add("hidden");
    }
    renderPlannedGrid();
    renderWalkthrough();
    $("srv-walkthrough-card").scrollIntoView({ behavior: "smooth", block: "start" });
    showAlert("Loaded planned server '" + planned.hostname + "' (" + planned.ip + "). Adjust roles below, then generate its bundle.", "ok");
  }

  function renderPlannedGrid() {
    var grid = $("srv-planned-grid");
    if (!grid) return;
    grid.innerHTML = "";
    var list = (state.serverProvisioning && state.serverProvisioning.plannedServers) || [];
    list.forEach(function (p) {
      var badgeClass = p.lifecycle === "planned" ? "planned" : "disconnected";
      var btn = el("button", {
        type: "button",
        class: "planned-card" + (selectedPlannedId === p.id ? " active" : ""),
        onclick: function () { selectPlannedServer(p); }
      }, [
        el("div", { class: "planned-head" }, [
          el("strong", { text: p.hostname }),
          el("span", { class: "badge " + badgeClass, text: p.lifecycle })
        ]),
        el("div", { class: "small" }, [
          el("code", { text: p.ip }),
          p.idracIp ? " · iDRAC " : "",
          p.idracIp ? el("code", { text: p.idracIp }) : ""
        ]),
        el("div", { class: "muted small", text: p.description + (p.hasFlakeConfig ? " · flake exists" : " · new flake config") })
      ]);
      grid.appendChild(btn);
    });
  }

  function renderWalkthrough() {
    var card = $("srv-walkthrough-card");
    if (!card) return;
    var planned = selectedPlannedId ? findPlannedServer(selectedPlannedId) : null;
    var bundle = currentSrvBundle;
    var host = (bundle && bundle.spec && bundle.spec.hostname) || (planned && planned.hostname) || "";
    if (!host) {
      card.classList.add("hidden");
      return;
    }
    card.classList.remove("hidden");
    var ip = (bundle && bundle.spec && bundle.spec.ip) || (planned && planned.ip) || "192.168.5.x";
    var idracIp = (bundle && bundle.spec && bundle.spec.idracIp) || (planned && planned.idracIp) || "";
    var hasWings = bundle ? !!bundle.spec.roles.wings : (planned ? planned.defaultPreset.indexOf("wings") >= 0 : true);
    var hasCoolify = bundle ? !!bundle.spec.roles.coolify : (planned ? planned.defaultPreset.indexOf("coolify") >= 0 : true);

    $("srv-wt-title").textContent = "Setting up " + host + " (" + ip + ")";
    var meta = $("srv-wt-meta");
    meta.innerHTML = "";
    meta.appendChild(document.createTextNode("Status: " + (planned ? planned.lifecycle : "new host") + " · "));
    if (planned && planned.docsUrl) {
      meta.appendChild(el("a", { href: planned.docsUrl, target: "_blank", rel: "noopener", text: "Server docs" }));
    }
    if (planned && planned.idracDocsUrl) {
      meta.appendChild(document.createTextNode(" · "));
      meta.appendChild(el("a", { href: planned.idracDocsUrl, target: "_blank", rel: "noopener", text: "iDRAC docs (" + idracIp + ")" }));
    }

    var notesBox = $("srv-wt-notes");
    if (planned && (planned.hardwareNotes || (planned.alreadyConfigured && planned.alreadyConfigured.length))) {
      notesBox.innerHTML = "";
      if (planned.hardwareNotes) {
        notesBox.appendChild(el("div", { class: "small" }, [el("strong", { text: "Hardware note: " }), planned.hardwareNotes]));
      }
      if (planned.alreadyConfigured && planned.alreadyConfigured.length) {
        var ul = el("ul", { class: "wt-sublist" });
        planned.alreadyConfigured.forEach(function (item) { ul.appendChild(el("li", { text: item })); });
        notesBox.appendChild(el("div", { class: "small mt-8", style: "margin-top:8px;" }, [el("strong", { text: "Already in /etc/nixos:" })]));
        notesBox.appendChild(ul);
      }
      notesBox.classList.remove("hidden");
    } else {
      notesBox.classList.add("hidden");
    }

    var curlCmd = bundle ? bundle.commands.liveIsoDownloadRun : "Click \"Generate config & bootstrap link\" below to get the live-ISO curl command.";
    var anywhereCmd = bundle ? bundle.commands.nixosAnywhere : (
      "nix run github:nix-community/nixos-anywhere -- \\\n" +
      "  --flake /etc/nixos#" + host + " \\\n" +
      "  --generate-hardware-config nixos-generate-config ./hosts/" + host + "/hardware.nix \\\n" +
      "  --target-host root@<LIVE-OR-STAGE0-IP>"
    );
    var ageCmd = bundle ? bundle.commands.sshToAge : ("ssh-keyscan -t ed25519 " + ip + " 2>/dev/null | nix run nixpkgs#ssh-to-age");
    var verifyCmd = bundle ? bundle.commands.verify : (
      "ssh root@" + ip + " 'nixos-version; systemctl is-active docker" + (hasWings ? " wings" : "") + " promtail'\n" +
      "dig @192.168.5.5 " + host + ".internal.prestonhager.com +short"
    );

    var steps = [
      {
        id: "boot",
        title: "1. Boot " + host + " into a NixOS live ISO",
        desc: idracIp
          ? "Connect Ethernet & power, boot NixOS live ISO via USB (or iDRAC " + idracIp + " with copytoram to avoid virtual-media read errors), and confirm it got a DHCP IP on 192.168.5.0/24."
          : "Connect Ethernet & power, boot NixOS live ISO via USB, and confirm it got a DHCP IP on 192.168.5.0/24."
      },
      {
        id: "generate",
        title: "2. Choose roles & generate the bundle below",
        desc: "Pick the exact services for " + host + " (e.g. Wings + Coolify, Wings only, or Coolify only), adjust allowLanPorts if co-hosting game servers with Coolify, then click Generate config & bootstrap link."
      },
      {
        id: "bootstrap",
        title: "3. Run bootstrap.sh on the live ISO",
        desc: "Inspects boot mode (UEFI vs Legacy BIOS), real NIC name, and stable /dev/disk/by-id/ path. Optionally installs minimal stage0 NixOS with SSH root keys.",
        cmd: curlCmd,
        copyable: !!bundle
      },
      {
        id: "repo",
        title: "4. Update /etc/nixos on ace",
        desc: (planned && planned.hasFlakeConfig)
          ? "This host already has a flake target (#" + host + "). Add/update hardware.nix, disko.nix, static IP " + ip + ", and finish the INTEGRATION.md checklist items."
          : "Download the .tar.gz bundle, place hosts/" + host + "/{default,disko,hardware}.nix in /etc/nixos, run `git add -N hosts/" + host + "`, and apply INTEGRATION.md.",
        bullets: (planned && planned.repoTodo) ? planned.repoTodo : []
      },
      {
        id: "anywhere",
        title: "5. Push NixOS with nixos-anywhere from ace",
        desc: "Verify disko.nix's /dev/disk/by-id/ matches step 3 (this wipes the target disk), then run:",
        cmd: anywhereCmd,
        copyable: true
      },
      {
        id: "secrets",
        title: "6. Add host age key to nixos-secrets & register services",
        desc: "Add the age1... recipient to .sops.yaml (users.yaml" + (hasWings ? ", pterodactyl.yaml" : "") + "), run sops updatekeys + `nix flake update nix-secrets` on ace, and redeploy " + host + "." + (hasCoolify ? " Then register " + host + " in Coolify." : "") + (hasWings ? " Then create the node in Pterodactyl Panel." : ""),
        cmd: ageCmd,
        copyable: true
      },
      {
        id: "verify",
        title: "7. Verify & mark active",
        desc: "Confirm services and LAN DNS respond, flip lifecycle = \"active\" in nixos/monitoring/lan-servers.nix, and label switch ports.",
        cmd: verifyCmd,
        copyable: true
      }
    ];

    var doneMap = loadWtDone(host);
    if (bundle) doneMap.generate = true;
    var doneCount = 0;
    var listEl = $("srv-wt-steps");
    listEl.innerHTML = "";
    steps.forEach(function (st) {
      var isDone = !!doneMap[st.id];
      if (isDone) doneCount++;
      var cb = el("input", { type: "checkbox" });
      cb.checked = isDone;
      cb.addEventListener("change", function () {
        var m = loadWtDone(host);
        m[st.id] = cb.checked;
        saveWtDone(host, m);
        renderWalkthrough();
      });
      var bodyKids = [
        el("strong", { text: st.title }),
        el("div", { class: "muted small", text: st.desc })
      ];
      if (st.bullets && st.bullets.length) {
        var bul = el("ul", { class: "wt-sublist" });
        st.bullets.forEach(function (b) { bul.appendChild(el("li", { text: b })); });
        bodyKids.push(bul);
      }
      if (st.cmd) {
        var cmdKids = [el("pre", { class: "pre-box", text: st.cmd })];
        if (st.copyable) {
          cmdKids.push(el("button", {
            type: "button",
            class: "btn btn-sm btn-ghost",
            text: "Copy",
            onclick: function () {
              navigator.clipboard.writeText(st.cmd);
              showAlert("Command copied.", "ok");
            }
          }));
        }
        bodyKids.push(el("div", { class: "wt-cmd-row" }, cmdKids));
      }
      listEl.appendChild(el("li", { class: "wt-step" + (isDone ? " done" : "") }, [
        cb,
        el("div", { class: "wt-body" }, bodyKids)
      ]));
    });
    $("srv-wt-progress").textContent = doneCount + " / " + steps.length + " done";
  }

  function applyServerPreset(preset) {
    var r = preset.roles || {};
    $("sr-wings").checked = !!r.wings;
    $("sr-coolify").checked = !!r.coolify;
    $("sr-docker").checked = !!(r.docker || r.wings || r.coolify);
    $("sr-sso").checked = !!r.sso;
    $("sr-security").checked = !!r.security;
    $("sr-promtail").checked = !!r.promtail;
    $("sr-nodeexp").checked = !!r.nodeExporter;
    $("so-lan-ports").value = preset.allowLanPorts || "";
    syncServerRoleBoxes();
  }

  function syncServerRoleBoxes() {
    var wings = $("sr-wings").checked;
    var coolify = $("sr-coolify").checked;
    if (wings || coolify) {
      $("sr-docker").checked = true;
      $("sr-docker").disabled = true;
    } else {
      $("sr-docker").disabled = false;
    }
    $("srv-coolify-box").classList.toggle("hidden", !coolify);
    $("srv-wings-box").classList.toggle("hidden", !wings);
  }

  function renderServerBundleFiles(bundle) {
    var tabs = $("srv-file-tabs");
    tabs.innerHTML = "";
    var names = Object.keys(bundle.files || {});
    if (!names.length) return;
    if (!currentSrvFile || !bundle.files[currentSrvFile]) {
      currentSrvFile = names.indexOf("INTEGRATION.md") >= 0 ? "INTEGRATION.md" : names[0];
    }
    names.forEach(function (name) {
      var btn = el("button", {
        type: "button",
        class: "chip" + (name === currentSrvFile ? " active" : ""),
        text: name,
        onclick: function () {
          currentSrvFile = name;
          renderServerBundleFiles(bundle);
        }
      });
      tabs.appendChild(btn);
    });
    $("srv-file-preview").textContent = bundle.files[currentSrvFile] || "";
  }

  function renderServersTab() {
    var sp = state.serverProvisioning || { presets: [], knownHosts: {}, plannedServers: [], bundles: [] };
    renderPlannedGrid();
    renderWalkthrough();
    var chips = $("srv-preset-chips");
    chips.innerHTML = "";
    (sp.presets || []).forEach(function (p) {
      chips.appendChild(el("button", {
        type: "button",
        class: "chip",
        title: p.description || "",
        text: p.name,
        onclick: function () {
          applyServerPreset(p);
          showAlert("Applied server preset: " + p.name, "ok");
        }
      }));
    });

    var knownBox = $("srv-known-hosts");
    knownBox.innerHTML = "";
    var kh = sp.knownHosts || {};
    Object.keys(kh).sort().forEach(function (name) {
      var info = kh[name];
      var status = info.status || "active";
      var planned = (sp.plannedServers || []).find(function (p) { return p.hostname === name; });
      var headRight = el("div", { style: "display:flex;align-items:center;gap:6px;" }, [
        el("code", { text: info.ip })
      ]);
      if (planned) {
        headRight.appendChild(el("button", {
          type: "button",
          class: "btn btn-sm btn-ghost",
          text: "Onboard →",
          onclick: function () { selectPlannedServer(planned); }
        }));
      }
      knownBox.appendChild(el("div", { class: "item-box" }, [
        el("div", { class: "item-head" }, [
          el("span", {}, [
            el("strong", { text: name + " " }),
            status !== "active" ? el("span", { class: "badge " + status, text: status }) : ""
          ]),
          headRight
        ]),
        el("div", { class: "muted small", text: info.role || "" })
      ]));
    });

    var bList = $("srv-bundles-list");
    bList.innerHTML = "";
    var bundles = sp.bundles || [];
    if (!bundles.length) {
      bList.textContent = "None active.";
    } else {
      bundles.forEach(function (b) {
        var exp = new Date((b.expiresAt || 0) * 1000).toLocaleString();
        bList.appendChild(el("div", { class: "item-box" }, [
          el("div", { class: "item-head" }, [
            el("span", {}, [el("strong", { text: b.hostname }), " (", el("code", { text: b.ip }), ")"]),
            el("button", {
              type: "button",
              class: "btn btn-sm btn-danger",
              text: "Revoke",
              onclick: async function () {
                try {
                  await api("/api/servers/bundles/" + encodeURIComponent(b.token) + "/revoke", { method: "POST", body: {} });
                  showAlert("Revoked bundle for " + b.hostname, "ok");
                  await reload();
                } catch (err) {
                  showAlert(err.message, "err");
                }
              }
            })
          ]),
          el("div", { class: "muted small", text: (b.description || "") + " · expires " + exp })
        ]));
      });
    }
    syncServerRoleBoxes();
  }

  function wireServerEvents() {
    ["sr-wings", "sr-coolify"].forEach(function (id) {
      $(id).addEventListener("change", syncServerRoleBoxes);
    });
    $("srv-wt-reset").addEventListener("click", function () {
      var planned = selectedPlannedId ? findPlannedServer(selectedPlannedId) : null;
      var host = (currentSrvBundle && currentSrvBundle.spec && currentSrvBundle.spec.hostname) || (planned && planned.hostname) || "";
      if (host) saveWtDone(host, {});
      renderWalkthrough();
    });
    $("srv-form").addEventListener("submit", async function (e) {
      e.preventDefault();
      var btn = $("srv-submit-btn");
      btn.disabled = true;
      try {
        var payload = {
          hostname: $("s-hostname").value.trim().toLowerCase(),
          ip: $("s-ip").value.trim(),
          lanInterface: $("s-iface").value.trim() || "eno1",
          gateway: $("s-gateway").value.trim() || "192.168.5.1",
          nameservers: $("s-ns").value.trim(),
          idracIp: $("s-idrac").value.trim(),
          lifecycle: $("s-lifecycle").value,
          description: $("s-desc").value.trim(),
          bootMode: $("s-boot").value,
          swapSize: $("s-swap").value,
          disk: $("s-disk").value.trim(),
          roles: {
            wings: $("sr-wings").checked,
            coolify: $("sr-coolify").checked,
            docker: $("sr-docker").checked,
            sso: $("sr-sso").checked,
            security: $("sr-security").checked,
            promtail: $("sr-promtail").checked,
            nodeExporter: $("sr-nodeexp").checked,
          },
          options: {
            diskoEnableConfig: $("s-disko-enable").checked,
            sopsHostKeyOnly: $("so-sops-hostonly").checked,
            dockerAutoPrune: $("so-docker-prune").checked,
            wingsDomain: $("so-wdomain").value.trim(),
            wingsMariaDB: $("so-wmariadb").checked,
            wingsNfsCerts: $("so-wnfs").checked,
            wingsCifs: $("so-wcifs").checked,
            coolifyCname: $("so-cname").value.trim() || "ip1.lc1.nm.us.prestonhager.com",
          },
          allowLanPorts: $("so-lan-ports").value,
          extraTcpPorts: $("s-tcp").value.trim(),
          extraUdpPorts: $("s-udp").value.trim(),
          extraSshKeys: $("s-extra-keys").value.trim(),
          bundleTtlHours: parseInt($("s-ttl").value, 10) || 6,
        };
        var res = await api("/api/servers/generate", { method: "POST", body: payload });
        currentSrvBundle = res;
        currentSrvFile = null;
        $("srv-res-host").textContent = res.spec.hostname + " (" + res.spec.ip + ")";
        var warnBox = $("srv-warnings");
        if (res.spec.warnings && res.spec.warnings.length) {
          warnBox.innerHTML = "";
          res.spec.warnings.forEach(function (w) { warnBox.appendChild(el("div", { text: "⚠ " + w })); });
          warnBox.classList.remove("hidden");
        } else {
          warnBox.classList.add("hidden");
        }
        $("srv-cmd-curl").textContent = res.commands.liveIsoDownloadRun;
        $("srv-cmd-anywhere").textContent = res.commands.nixosAnywhere;
        $("srv-dl-tar").href = res.downloads.tarball;
        $("srv-dl-boot").href = res.downloads.bootstrap;
        $("srv-exp-label").textContent = "Expires " + new Date(res.expiresAt * 1000).toLocaleString();
        renderServerBundleFiles(res);
        renderWalkthrough();
        $("srv-result-card").classList.remove("hidden");
        $("srv-result-card").scrollIntoView({ behavior: "smooth" });
        showAlert("Generated server bundle for " + res.spec.hostname, "ok");
        await reload();
      } catch (err) {
        showAlert(err.message, "err");
      } finally {
        btn.disabled = false;
      }
    });
    $("srv-copy-curl").addEventListener("click", function () {
      navigator.clipboard.writeText($("srv-cmd-curl").textContent);
      showAlert("Bootstrap command copied.", "ok");
    });
    $("srv-copy-anywhere").addEventListener("click", function () {
      navigator.clipboard.writeText($("srv-cmd-anywhere").textContent);
      showAlert("nixos-anywhere command copied.", "ok");
    });
    $("srv-copy-file").addEventListener("click", function () {
      navigator.clipboard.writeText($("srv-file-preview").textContent);
      showAlert("Copied " + (currentSrvFile || "file") + ".", "ok");
    });
  }

  wireEvents();
  wireServerEvents();
  reload().catch(function (err) { showAlert(err.message, "err"); });
})();
