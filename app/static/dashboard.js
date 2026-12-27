const state = {
  overview: null,
  shipments: [],
  conversations: [],
  conversationSummaries: new Map(),
  selectedConversationId: null,
  page: 1,
  pageSize: 10,
  toastTimer: null,
  csrfToken: null,
};

const iconPaths = {
  shipment: '<path d="M4 7.5 12 3l8 4.5v9L12 21l-8-4.5z"/><path d="m4 8 8 4.5L20 8M12 12.5V21"/>',
  pending: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  chat: '<path d="M20 11.5a7.5 7.5 0 0 1-8 7.5 9 9 0 0 1-4-.9L4 20l1.5-3.3A7 7 0 0 1 4 11.5 7.5 7.5 0 0 1 12 4a7.5 7.5 0 0 1 8 7.5Z"/><path d="M8 11h8m-8 3h5"/>',
  retry: '<path d="M20 7v5h-5M4 17v-5h5"/><path d="M6.1 9A7 7 0 0 1 18 6l2 6M4 12l2 6a7 7 0 0 0 11.9-3"/>',
  address: '<path d="M20 10c0 5-8 11-8 11S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.5"/>',
  prepaid: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 10h18m-14 5h4"/>',
  rto: '<path d="M5 7h14M7 7l1 13h8l1-13M10 7V4h4v3m-3 4v5m3-5v5"/>',
  human: '<circle cx="12" cy="8" r="3"/><path d="M5 20a7 7 0 0 1 14 0m-7-7v5m-2-2h4"/>',
  rate: '<path d="M4 18 9 13l3 3 8-9"/><path d="M15 7h5v5"/>',
  estimate: '<path d="M12 2v20m5-15c0-2-2-3-5-3s-5 1-5 3 2 3 5 3 5 1 5 3-2 3-5 3-5-1-5-3"/>',
};

const numberFormat = new Intl.NumberFormat("en-IN");
const currencyFormat = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[character]);
}

function displayValue(value, formatter = numberFormat.format) {
  if (value === null || value === undefined || value === "") return "Unavailable";
  return formatter(value);
}

async function api(path, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (["POST", "PUT", "PATCH", "DELETE"].includes(method) && state.csrfToken) {
    headers["X-CSRF-Token"] = state.csrfToken;
  }
  const response = await fetch(path, { ...options, method, headers, credentials: "same-origin" });
  if (response.status === 401) {
    const next = `${location.pathname}${location.search}${location.hash}`;
    location.replace(`/login?next=${encodeURIComponent(next)}`);
    throw new Error("Your session has expired. Sign in again.");
  }
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      if (body.detail) detail = body.detail;
    } catch {
      detail = `Request failed (${response.status})`;
    }
    throw new Error(detail);
  }
  if (response.status === 204) return null;
  return response.json();
}

function showToast(message, isError = false) {
  const toast = document.getElementById("toast");
  toast.textContent = message;
  toast.classList.toggle("error", isError);
  toast.classList.add("visible");
  window.clearTimeout(state.toastTimer);
  state.toastTimer = window.setTimeout(() => toast.classList.remove("visible"), 3200);
}

function setError(message) {
  const banner = document.getElementById("errorBanner");
  banner.textContent = message;
  banner.hidden = !message;
}

function dateLabel(value) {
  if (!value) return "Unavailable";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime())
    ? String(value)
    : new Intl.DateTimeFormat("en-IN", { day: "2-digit", month: "short", year: "numeric" }).format(parsed);
}

function timeLabel(value) {
  if (!value) return "";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime())
    ? String(value)
    : new Intl.DateTimeFormat("en-IN", { hour: "numeric", minute: "2-digit" }).format(parsed);
}

function relativeLabel(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const hours = Math.max(0, Math.floor((Date.now() - date.getTime()) / 3600000));
  if (hours < 1) return "Just now";
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  return `${days}d ago`;
}

function setGreeting() {
  const now = new Date();
  const hour = now.getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  document.getElementById("greeting").textContent = greeting;
  document.getElementById("todayLabel").textContent = new Intl.DateTimeFormat("en-IN", {
    weekday: "short", day: "numeric", month: "short",
  }).format(now);
}

function statusFor(shipment) {
  const conversation = state.conversations.find((item) => item.ndr_id === shipment.ndr_id);
  if (!conversation) return "New NDR";
  if (conversation.outcome === "rto") return "RTO Initiated";
  if (conversation.outcome === "rescheduled") return "Reattempt Scheduled";
  if (conversation.outcome === "address_corrected") return "Address Verification";
  if (conversation.outcome === "converted_prepaid") return "Recovery in Progress";
  if (conversation.human_takeover) return "Recovery in Progress";
  if (conversation.status === "open") return "Awaiting Customer";
  return "New NDR";
}

function statusClass(status) {
  if (status === "Successfully Rescued") return "rescued";
  if (status === "RTO Initiated") return "rto";
  if (status === "Address Verification") return "address";
  if (status === "Recovery in Progress" || status === "Reattempt Scheduled") return "active";
  return "";
}

function metricsMarkup(data) {
  const pending = state.shipments.filter((event) => !["Successfully Rescued", "RTO Initiated"].includes(statusFor(event))).length;
  const cards = [
    { key: "total_ndr_events", label: "Total NDR Shipments", icon: "shipment", subtitle: "Indexed delivery exceptions" },
    { value: pending, label: "Pending Recovery", icon: "pending", subtitle: "Shipments without a terminal outcome", tone: "pending" },
    { key: "open_conversations", label: "Active Customer Conversations", icon: "chat", subtitle: "Open conversations" },
    { key: "successful_reattempts", label: "Successful Reattempts", icon: "retry", subtitle: "TMS-confirmed reattempt actions" },
    { key: "address_corrections", label: "Address Corrections", icon: "address", subtitle: "TMS-confirmed address updates", tone: "blue" },
    { key: "prepaid_conversions", label: "COD-to-Prepaid Conversions", icon: "prepaid", subtitle: "TMS-confirmed payment changes", tone: "blue" },
    { key: "rto_refusal_cases", label: "RTO Initiated", icon: "rto", subtitle: "TMS-confirmed refusal actions", tone: "failed" },
    { key: "human_takeover_count", label: "Human Takeovers", icon: "human", subtitle: "Conversations currently assigned" },
    { key: "resolution_rate_percent", label: "Recovery Rate", icon: "rate", subtitle: "Closed / total conversations (API metric)", tone: "blue", formatter: (value) => `${numberFormat.format(value)}%`, title: "Uses resolution_rate_percent returned by /api/overview." },
    { key: "estimated_rto_cost_saved_inr", label: "Estimated RTO Cost Avoided", icon: "estimate", subtitle: "Estimate only · INR 150–200 per rescued shipment", tone: "estimate", formatter: currencyFormat.format, title: data.estimated_savings_note },
  ];
  return cards.map((card) => {
    const value = card.key ? data[card.key] : card.value;
    const formatted = displayValue(value, card.formatter);
    return `<article class="kpi-card ${card.tone || ""}" ${card.title ? `title="${escapeHtml(card.title)}"` : ""}>
      <div class="kpi-top"><span class="kpi-icon"><svg viewBox="0 0 24 24" aria-hidden="true">${iconPaths[card.icon]}</svg></span></div>
      <div class="kpi-value">${escapeHtml(formatted)}</div>
      <div class="kpi-label">${escapeHtml(card.label)}</div>
      <div class="kpi-subtitle">${escapeHtml(card.subtitle)}</div>
    </article>`;
  }).join("");
}

function renderJourney() {
  const uniqueAwbs = new Set(state.shipments.map((event) => event.awb).filter(Boolean)).size;
  const failedAttempts = uniqueAwbs;
  const rto = state.overview?.rto_refusal_cases;
  const rescued = state.overview?.successful_reattempts;
  const recovery = state.overview?.open_conversations;
  const steps = [
    { title: "Order created", value: null, kind: "" },
    { title: "In transit", value: null, kind: "" },
    { title: "Out for delivery", value: null, kind: "" },
    { title: "Delivery attempt failed", value: failedAttempts, kind: "failed" },
    { title: "NDR raised", value: state.overview?.total_ndr_events, kind: "failed" },
    { title: "Recovery in progress", value: recovery, kind: "active" },
    { title: "Reattempt / RTO actions", value: rescued === null || rescued === undefined || rto === null || rto === undefined ? null : `${numberFormat.format(rescued)} / ${numberFormat.format(rto)}`, kind: rescued ? "success" : rto ? "rto" : "" },
  ];
  const marks = ["○", "↗", "⌁", "!", "◇", "↻", "✓"];
  document.getElementById("journey").innerHTML = steps.map((step, index) => `
    <div class="journey-step ${step.kind}">
      <span class="journey-node" aria-hidden="true">${marks[index]}</span>
      <span class="journey-title">${escapeHtml(step.title)}</span>
      <span class="journey-count ${step.value === null || step.value === undefined ? "unavailable" : ""}">${escapeHtml(step.value === null || step.value === undefined ? "Unavailable" : typeof step.value === "number" ? numberFormat.format(step.value) : step.value)}</span>
    </div>`).join("");
}

function renderReasonChart() {
  const counts = new Map();
  for (const shipment of state.shipments) {
    const reason = shipment.reason_code || "Unspecified";
    counts.set(reason, (counts.get(reason) || 0) + 1);
  }
  const sorted = [...counts.entries()].sort((a, b) => b[1] - a[1]).slice(0, 5);
  const host = document.getElementById("reasonChart");
  if (!sorted.length) {
    host.innerHTML = emptyMarkup("No NDR reasons yet", "Reason analysis will appear when shipment data is available.", "empty-parcel.svg");
    return;
  }
  const max = Math.max(...sorted.map(([, count]) => count), 1);
  host.innerHTML = sorted.map(([reason, count]) => `
    <div class="bar-row" title="${escapeHtml(reason)}: ${numberFormat.format(count)} shipments">
      <span class="bar-name">${escapeHtml(reason.replaceAll("_", " "))}</span>
      <span class="bar-track"><span class="bar-fill" style="width:${Math.round((count / max) * 100)}%"></span></span>
      <span class="bar-value">${numberFormat.format(count)}</span>
    </div>`).join("");
}

function renderPaymentChart() {
  const cod = state.shipments.filter((event) => String(event.payment_mode || "").toLowerCase() === "cod").length;
  const prepaid = state.shipments.filter((event) => String(event.payment_mode || "").toLowerCase() === "prepaid").length;
  const unavailable = state.shipments.length - cod - prepaid;
  const totalKnown = cod + prepaid;
  const host = document.getElementById("paymentChart");
  if (!state.shipments.length) {
    host.innerHTML = emptyMarkup("No payment mix to show", "Payment distribution will appear with NDR shipment data.", "empty-parcel.svg");
    return;
  }
  const codDegrees = totalKnown ? Math.round(cod / totalKnown * 360) : 0;
  const gradient = totalKnown
    ? `conic-gradient(#57a78b 0 ${codDegrees}deg,#98beca ${codDegrees}deg 360deg)`
    : "#edf1ed";
  host.innerHTML = `<div class="donut" role="img" aria-label="COD ${cod}; prepaid ${prepaid}; unavailable ${unavailable}" style="border-radius:50%;background:${gradient};position:relative">
      <div style="position:absolute;inset:17px;display:grid;place-items:center;border-radius:50%;background:white;color:#405d60;font:700 14px Manrope,Segoe UI,sans-serif">${numberFormat.format(totalKnown)}<small style="display:block;font:8px 'DM Sans',sans-serif;color:#94a19e;text-align:center">known</small></div>
    </div>
    <div class="donut-legend">
      <div class="legend-line"><i class="legend-dot"></i><span>COD<strong>${numberFormat.format(cod)}</strong></span></div>
      <div class="legend-line"><i class="legend-dot prepaid"></i><span>Prepaid<strong>${numberFormat.format(prepaid)}</strong></span></div>
      <div class="chart-caption">${numberFormat.format(unavailable)} unavailable</div>
    </div>`;
}

function renderOutcomes() {
  const overview = state.overview || {};
  const outcomes = [
    ["↻", "Reattempts", overview.successful_reattempts],
    ["⌖", "Address updates", overview.address_corrections],
    ["₹", "Prepaid conversions", overview.prepaid_conversions],
    ["↩", "RTO initiated", overview.rto_refusal_cases],
  ];
  document.getElementById("outcomeChart").innerHTML = outcomes.map(([icon, label, count]) => `
    <div class="outcome-item" title="Value from /api/overview">
      <span class="outcome-symbol">${icon}</span><span class="outcome-copy"><small>${escapeHtml(label)}</small><strong>${escapeHtml(displayValue(count))}</strong></span>
    </div>`).join("");
}

function emptyMarkup(title, description, illustration = "empty-search.svg") {
  return `<div class="empty-state"><img src="/static/${illustration}" alt=""><h3>${escapeHtml(title)}</h3><p>${escapeHtml(description)}</p></div>`;
}

function renderAnalytics() {
  renderReasonChart();
  renderPaymentChart();
  renderOutcomes();
}

function fillFilter(selectId, values, firstLabel) {
  const select = document.getElementById(selectId);
  const selected = select.value;
  select.innerHTML = `<option value="">${escapeHtml(firstLabel)}</option>` +
    [...new Set(values.filter(Boolean))].sort((a, b) => String(a).localeCompare(String(b)))
      .map((value) => `<option value="${escapeHtml(value)}">${escapeHtml(String(value).replaceAll("_", " "))}</option>`).join("");
  if ([...select.options].some((option) => option.value === selected)) select.value = selected;
}

function filteredShipments() {
  const query = document.getElementById("searchAwb").value.trim().toLowerCase();
  const brand = document.getElementById("brandFilter").value;
  const reason = document.getElementById("reasonFilter").value;
  const payment = document.getElementById("paymentFilter").value;
  const status = document.getElementById("statusFilter").value;
  return state.shipments.filter((event) =>
    (!query || String(event.awb || "").toLowerCase().includes(query)) &&
    (!brand || event.brand === brand) &&
    (!reason || event.reason_code === reason) &&
    (!payment || event.payment_mode === payment) &&
    (!status || statusFor(event) === status)
  );
}

function setFilters() {
  fillFilter("brandFilter", state.shipments.map((item) => item.brand), "All brands");
  fillFilter("reasonFilter", state.shipments.map((item) => item.reason_code), "All reasons");
  fillFilter("paymentFilter", state.shipments.map((item) => item.payment_mode), "All payment modes");
  fillFilter("statusFilter", state.shipments.map(statusFor), "All statuses");
}

function renderShipments() {
  const shipments = filteredShipments();
  const pages = Math.max(1, Math.ceil(shipments.length / state.pageSize));
  state.page = Math.min(state.page, pages);
  const start = (state.page - 1) * state.pageSize;
  const visible = shipments.slice(start, start + state.pageSize);
  document.getElementById("shipmentCount").textContent = numberFormat.format(shipments.length);
  document.getElementById("tableSummary").textContent = shipments.length
    ? `Showing ${numberFormat.format(start + 1)}–${numberFormat.format(Math.min(start + visible.length, shipments.length))} of ${numberFormat.format(shipments.length)} shipments`
    : "No shipments match these filters";
  document.getElementById("pageLabel").textContent = `${state.page} / ${pages}`;
  document.getElementById("prevPage").disabled = state.page <= 1;
  document.getElementById("nextPage").disabled = state.page >= pages;
  const rows = visible.map((event) => {
    const status = statusFor(event);
    return `<tr>
      <td><span class="awb-cell">${escapeHtml(event.awb || "Unavailable")}<button class="copy-button" data-action="copy-awb" data-awb="${escapeHtml(event.awb || "")}" title="Copy AWB" aria-label="Copy AWB">▢</button></span></td>
      <td class="merchant-cell">${escapeHtml(event.brand || "Unavailable")}</td>
      <td>${escapeHtml(event.courier_partner || "Unavailable")}</td>
      <td class="reason-cell" title="${escapeHtml(event.reason_code || "")}">${escapeHtml(event.reason_code || "Unavailable")}</td>
      <td>${displayValue(event.attempt_no)}</td>
      <td><span class="mode-badge ${String(event.payment_mode).toLowerCase() === "cod" ? "cod" : ""}">${escapeHtml(event.payment_mode || "Unavailable")}</span></td>
      <td>${displayValue(event.cod_amount, currencyFormat.format)}</td>
      <td>${escapeHtml(event.address?.pincode || "Unavailable")}</td>
      <td>${escapeHtml(dateLabel(event.attempted_at))}</td>
      <td><span class="status-badge ${statusClass(status)}">${escapeHtml(status)}</span></td>
      <td><button class="row-action" data-action="details" data-ndr="${escapeHtml(event.ndr_id)}" title="View shipment details" aria-label="View shipment details">↗</button></td>
    </tr>`;
  }).join("");
  const host = document.getElementById("shipmentRows");
  if (rows) host.innerHTML = rows;
  else host.innerHTML = `<tr><td colspan="11">${emptyMarkup("No matching shipments", "Try adjusting your search or filters to find the delivery you need.")}</td></tr>`;
}

function initials(name, fallback = "ND") {
  if (!name) return fallback;
  return String(name).trim().split(/\s+/).slice(0, 2).map((part) => part[0] || "").join("").toUpperCase() || fallback;
}

function shipmentForConversation(conversation) {
  return state.shipments.find((item) => item.ndr_id === conversation.ndr_id);
}

async function loadConversationSummaries() {
  const pending = [...state.conversations];
  let cursor = 0;
  const workers = Array.from({ length: Math.min(8, pending.length) }, async () => {
    while (cursor < pending.length) {
      const item = pending[cursor++];
      try {
        const detail = await api(`/conversations/${encodeURIComponent(item.conversation_id)}`);
        const messages = detail.messages || [];
        state.conversationSummaries.set(item.conversation_id, messages[messages.length - 1] || null);
      } catch {
        state.conversationSummaries.set(item.conversation_id, null);
      }
    }
  });
  await Promise.all(workers);
}

function renderConversationList() {
  const list = document.getElementById("conversationList");
  document.getElementById("conversationCount").textContent = numberFormat.format(state.conversations.length);
  document.getElementById("navConversationCount").textContent = numberFormat.format(state.conversations.length);
  const openCount = state.conversations.filter((item) => item.status === "open").length;
  document.getElementById("inboxSummary").textContent = `${numberFormat.format(openCount)} open · ${numberFormat.format(state.conversations.length)} total`;
  if (!state.conversations.length) {
    list.innerHTML = `<div class="empty-state"><img src="/static/empty-support.svg" alt=""><h3>All quiet for now</h3><p>New customer conversations will appear here when a delivery needs a little help.</p></div>`;
    return;
  }
  list.innerHTML = state.conversations.map((conversation) => {
    const shipment = shipmentForConversation(conversation);
    const last = state.conversationSummaries.get(conversation.conversation_id);
    const title = shipment?.customer_name || shipment?.awb || conversation.ndr_id || "Customer";
    const preview = last?.message_text || conversation.detected_intent?.replaceAll("_", " ") || "Conversation started";
    return `<button class="conversation-item ${conversation.conversation_id === state.selectedConversationId ? "selected" : ""}" data-action="open-conversation" data-id="${escapeHtml(conversation.conversation_id)}">
      <span class="conversation-avatar">${escapeHtml(initials(title))}</span>
      <span class="conversation-item-main">
        <span class="conversation-item-top"><strong>${escapeHtml(title)}</strong><time>${escapeHtml(relativeLabel(last?.created_at))}</time></span>
        <span class="conversation-preview">${escapeHtml(preview)}</span>
        <span class="conversation-meta"><span class="mini-chip">${escapeHtml(shipment?.awb || conversation.ndr_id)}</span><span class="mini-chip">${escapeHtml(conversation.language || "—")}</span>${conversation.human_takeover ? '<span class="mini-chip takeover">Human</span>' : ""}</span>
      </span>
    </button>`;
  }).join("");
}

function renderConversationDetail(detail) {
  const conversation = state.conversations.find((item) => item.conversation_id === detail.conversation_id) || detail;
  const shipment = shipmentForConversation(conversation);
  const title = shipment?.customer_name || conversation.customer_name || shipment?.awb || conversation.awb || detail.ndr_id || "Customer";
  const status = statusFor(shipment || { ndr_id: detail.ndr_id });
  const messages = detail.messages || [];
  const messagesHtml = messages.length ? messages.map((message) => {
    const sender = message.sender === "agent" ? "agent" : message.sender === "system" ? "system" : "customer";
    return `<div class="message-row ${sender}">
      <span class="message-avatar">${sender === "agent" ? "D" : sender === "system" ? "•" : escapeHtml(initials(title))}</span>
      <div class="message-content"><div class="message-bubble">${escapeHtml(message.message_text)}</div><div class="message-meta"><span>${sender === "agent" ? "Dellivery assistant" : sender === "system" ? "System" : escapeHtml(title)}</span><time>${escapeHtml(dateLabel(message.created_at))} ${escapeHtml(timeLabel(message.created_at))}</time></div></div>
    </div>`;
  }).join("") : '<div class="conversation-empty">No messages have been recorded for this conversation.</div>';
  const controls = detail.status === "closed"
    ? '<button class="button-small" disabled title="Closed conversations cannot be resumed">Conversation closed</button>'
    : detail.human_takeover
      ? `<button class="button-small primary" data-action="resume" data-id="${escapeHtml(detail.conversation_id)}">Resume automation</button><button class="button-small danger" data-action="close" data-id="${escapeHtml(detail.conversation_id)}">Close conversation</button>`
      : `<button class="button-small primary" data-action="takeover" data-id="${escapeHtml(detail.conversation_id)}">Take over conversation</button><button class="button-small danger" data-action="close" data-id="${escapeHtml(detail.conversation_id)}">Close conversation</button>`;
  document.getElementById("conversationDetail").innerHTML = `
    <div class="detail-header">
      <div class="detail-person"><span class="conversation-avatar">${escapeHtml(initials(title))}</span><span><strong>${escapeHtml(title)}</strong><small>${escapeHtml(shipment?.awb || detail.ndr_id)} · ${escapeHtml(detail.language || "—")} · ${escapeHtml(detail.detected_intent || conversation.detected_intent || "Intent unavailable")}</small></span></div>
      <div class="detail-actions">${controls}</div>
    </div>
    <div class="messages" id="messages">${messagesHtml}</div>
    <div class="shipment-context">
      <span class="context-chip">Brand <b>${escapeHtml(shipment?.brand || "Unavailable")}</b></span>
      <span class="context-chip">NDR reason <b>${escapeHtml(shipment?.reason_code || "Unavailable")}</b></span>
      <span class="context-chip">Attempt <b>${escapeHtml(displayValue(shipment?.attempt_no))}</b></span>
      <span class="context-chip">Payment <b>${escapeHtml(shipment?.payment_mode || "Unavailable")}</b></span>
      <span class="context-chip">PIN <b>${escapeHtml(shipment?.address?.pincode || "Unavailable")}</b></span>
      <span class="context-chip">Recovery <b>${escapeHtml(status)}</b></span>
    </div>`;
  const messagePane = document.getElementById("messages");
  messagePane.scrollTop = messagePane.scrollHeight;
}

async function openConversation(conversationId) {
  state.selectedConversationId = conversationId;
  renderConversationList();
  const host = document.getElementById("conversationDetail");
  host.innerHTML = '<div class="table-loading"><span class="spinner"></span> Loading conversation…</div>';
  try {
    const detail = await api(`/conversations/${encodeURIComponent(conversationId)}`);
    renderConversationDetail(detail);
  } catch (error) {
    host.innerHTML = emptyMarkup("Conversation unavailable", error.message);
    showToast(`Could not load conversation: ${error.message}`, true);
  }
}

async function performConversationAction(action, conversationId) {
  const labels = {
    takeover: { prompt: "take over this conversation", success: "Conversation assigned to you." },
    resume: { prompt: "resume automated responses", success: "Automation resumed." },
    close: { prompt: "close this conversation", success: "Conversation closed." },
  };
  if (action === "close" && !window.confirm("Close this conversation?")) return;
  const button = document.querySelector(`[data-action="${action}"][data-id="${CSS.escape(conversationId)}"]`);
  if (button) {
    button.disabled = true;
    button.textContent = "Saving…";
  }
  try {
    await api(`/api/conversations/${encodeURIComponent(conversationId)}/${action}`, { method: "POST" });
    showToast(labels[action].success);
    await loadData({ quiet: true });
    setError("");
    if (state.selectedConversationId) await openConversation(state.selectedConversationId);
  } catch (error) {
    showToast(`Could not ${labels[action].prompt}: ${error.message}`, true);
    if (button) button.disabled = false;
  }
}

function renderAll() {
  document.getElementById("kpiGrid").innerHTML = metricsMarkup(state.overview);
  document.getElementById("estimateNote").textContent = state.overview.estimated_savings_note ||
    "Estimated RTO cost avoided is an estimate, not an actual cost report.";
  document.getElementById("navNdrCount").textContent = numberFormat.format(state.shipments.length);
  renderJourney();
  renderAnalytics();
  setFilters();
  renderShipments();
  renderConversationList();
  document.getElementById("sectionName").textContent =
    location.hash === "#shipments" ? "NDR shipments" :
      location.hash === "#conversations" ? "Conversations" : "Overview";
}

async function loadData({ quiet = false } = {}) {
  if (!quiet) setError("");
  try {
    const [overview, ndrResponse, conversationResponse] = await Promise.all([
      api("/api/overview"),
      api("/api/ndr"),
      api("/api/conversations"),
    ]);
    state.overview = overview;
    state.shipments = Array.isArray(ndrResponse.events) ? ndrResponse.events : [];
    state.conversations = Array.isArray(conversationResponse.conversations) ? conversationResponse.conversations : [];
    state.conversationSummaries.clear();
    await loadConversationSummaries();
    renderAll();
    setError("");
    if (state.selectedConversationId) {
      await openConversation(state.selectedConversationId);
    }
  } catch (error) {
    setError(`Dashboard data could not be loaded: ${error.message}. Check the API connection and refresh.`);
    if (!quiet) showToast(`Dashboard data unavailable: ${error.message}`, true);
    throw error;
  }
}

function renderShipmentDialog(ndrId) {
  const event = state.shipments.find((item) => item.ndr_id === ndrId);
  if (!event) return;
  const dialog = document.getElementById("shipmentDialog");
  const data = [
    ["AWB Number", event.awb],
    ["Brand / Merchant", event.brand],
    ["NDR Reason", event.reason_code],
    ["Courier remark", event.courier_remark],
    ["Attempt number", event.attempt_no],
    ["Last attempted", event.attempted_at],
    ["Payment mode", event.payment_mode],
    ["COD amount", event.cod_amount === null || event.cod_amount === undefined ? null : currencyFormat.format(event.cod_amount)],
    ["Delivery address", event.address?.line1],
    ["City", event.address?.city],
    ["Pincode", event.address?.pincode],
    ["Customer", event.customer_name],
    ["Customer phone", event.customer_phone_masked],
  ];
  document.getElementById("shipmentDetail").innerHTML = `
    <h2 class="dialog-title">${escapeHtml(event.awb || "Shipment details")}</h2>
    <p class="dialog-subtitle">Shipment data available from the current NDR record.</p>
    <div class="detail-grid">${data.map(([label, value]) => `<div class="detail-field"><small>${escapeHtml(label)}</small><strong>${escapeHtml(displayValue(value, String))}</strong></div>`).join("")}</div>`;
  dialog.showModal();
}

document.addEventListener("click", async (event) => {
  const target = event.target.closest("[data-action]");
  if (!target) return;
  const action = target.dataset.action;
  if (action === "details") renderShipmentDialog(target.dataset.ndr);
  if (action === "copy-awb") {
    try {
      await navigator.clipboard.writeText(target.dataset.awb);
      showToast("AWB number copied.");
    } catch {
      showToast("Clipboard access is unavailable in this browser.", true);
    }
  }
  if (action === "open-conversation") await openConversation(target.dataset.id);
  if (["takeover", "resume", "close"].includes(action)) await performConversationAction(action, target.dataset.id);
});

for (const id of ["searchAwb", "brandFilter", "reasonFilter", "paymentFilter", "statusFilter"]) {
  document.getElementById(id).addEventListener(id === "searchAwb" ? "input" : "change", () => {
    state.page = 1;
    renderShipments();
  });
}
document.getElementById("prevPage").addEventListener("click", () => { state.page -= 1; renderShipments(); });
document.getElementById("nextPage").addEventListener("click", () => { state.page += 1; renderShipments(); });
document.getElementById("refreshButton").addEventListener("click", async () => {
  try {
    await loadData();
    showToast("Dashboard refreshed.");
  } catch {
    return;
  }
});
document.getElementById("logoutButton").addEventListener("click", async () => {
  try {
    await api("/auth/logout", { method: "POST" });
    location.replace("/login");
  } catch (error) {
    showToast(`Could not log out: ${error.message}`, true);
  }
});
document.getElementById("menuButton").addEventListener("click", () => document.getElementById("sidebar").classList.toggle("open"));
document.querySelectorAll("[data-nav]").forEach((link) => link.addEventListener("click", () => {
  document.querySelectorAll("[data-nav]").forEach((item) => item.classList.toggle("active", item === link));
  document.getElementById("sidebar").classList.remove("open");
  document.getElementById("sectionName").textContent = link.textContent.trim().replace(/\s+\d+$/, "");
}));
window.addEventListener("hashchange", () => {
  document.getElementById("sectionName").textContent =
    location.hash === "#shipments" ? "NDR shipments" :
      location.hash === "#conversations" ? "Conversations" : "Overview";
});

setGreeting();
async function initializeDashboard() {
  const response = await fetch("/auth/session", { credentials: "same-origin" });
  if (response.status === 401) {
    const next = `${location.pathname}${location.search}${location.hash}`;
    location.replace(`/login?next=${encodeURIComponent(next)}`);
    return;
  }
  if (!response.ok) {
    throw new Error(`Authentication check failed (${response.status})`);
  }
  const session = await response.json();
  state.csrfToken = session.csrf_token;
  await loadData();
}

initializeDashboard().catch((error) => {
  setError(`Dashboard could not be initialized: ${error.message}. Refresh or sign in again.`);
});
