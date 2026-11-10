import { apiRequest } from "../api.js";

const when = (iso) => new Date(iso).toLocaleString("en-IQ", { timeZone: "Asia/Baghdad" });
const plural = (count, one, many) => `${count} ${count === 1 ? one : many}`;

// Sign-in results, in the order and colours the first chart shows them.
const OUTCOMES = [
  { key: "ok", label: "Worked", color: "#2f6f4e" },
  { key: "wrong_password", label: "Wrong password", color: "#b3261e" },
  { key: "wrong_code", label: "Wrong code", color: "#c77c0a" },
  { key: "blocked", label: "Blocked account", color: "#5b3f8c" }
];
const SITES = [
  { key: "Admin", label: "Admin site", color: "#0c1736" },
  { key: "Seller", label: "Seller site", color: "#b08d57" }
];
const ALERT_COLORS = ["#b3261e", "#c77c0a", "#0c1736", "#5b3f8c", "#2f6f4e", "#b08d57"];
const FONT = "Georgia, 'Times New Roman', serif";

// Writes the total in the middle of a doughnut.
const centerTotal = {
  id: "centerTotal",
  afterDraw(chart) {
    const total = chart.data.datasets[0].data.reduce((sum, value) => sum + value, 0);
    const { left, right, top, bottom } = chart.chartArea;
    const x = (left + right) / 2;
    const y = (top + bottom) / 2;
    const { ctx } = chart;
    ctx.save();
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillStyle = "#33261f";
    ctx.font = `700 28px ${FONT}`;
    ctx.fillText(String(total), x, y - 8);
    ctx.fillStyle = "#6b615a";
    ctx.font = `13px ${FONT}`;
    ctx.fillText(chart.data.datasets[0].label, x, y + 16);
    ctx.restore();
  }
};

// The admin Security page (GET /api/admin/security): four cards, each opening its list
// (recent sign-ins, wrong sign-ins, blocked accounts, alerts) only when clicked, and the
// charts. Fresh each time the page is opened.
export class SecurityView {
  constructor(panel) {
    this.panel = panel;
    this.message = panel.querySelector("#security-message");
    this.emailNote = panel.querySelector("#security-email-note");
    this.charts = new Map();
    this.requestId = 0;
    this.selected = null;
    this.cards = [...panel.querySelectorAll(".security-stat[data-list]")];
    panel.querySelector("#security-refresh").addEventListener("click", () => this.load());
    for (const card of this.cards) {
      const list = card.dataset.list;
      card.addEventListener("click", () => this.choose(this.selected === list ? null : list));
    }
    for (const button of panel.querySelectorAll(".security-hide")) {
      button.addEventListener("click", () => this.choose(null));
    }
  }

  // Shows the chosen card's list, or none (null).
  choose(list) {
    this.selected = list;
    for (const card of this.cards) {
      const active = card.dataset.list === list;
      card.classList.toggle("is-selected", active);
      card.setAttribute("aria-pressed", String(active));
      this.field(`${card.dataset.list}-panel`).hidden = !active;
    }
    this.field("hint").hidden = Boolean(list);
    if (list) this.field(`${list}-panel`).scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  field(id) {
    return this.panel.querySelector(`#security-${id}`);
  }

  async load() {
    const requestId = ++this.requestId;
    this.message.textContent = "Loading...";
    try {
      const data = await apiRequest("/api/admin/security");
      const lists = [
        "outcomes",
        "alertCounts",
        "alerts",
        "failedSignIns",
        "blockedAccounts",
        "signIns"
      ];
      if (!lists.every((name) => Array.isArray(data?.[name]))) {
        throw new Error("Unexpected security response.");
      }
      if (requestId !== this.requestId) return;
      this.message.textContent = `Updated ${when(new Date().toISOString())}`;
      this.render(data);
    } catch (error) {
      if (requestId !== this.requestId) return;
      this.message.textContent = error.message || "Could not load the security page.";
    }
  }

  render(data) {
    this.emailNote.hidden = data.emailAlerts;

    const sum = (rows) => rows.reduce((total, row) => total + row.count, 0);
    const byOutcome = (key) => sum(data.outcomes.filter((row) => row.outcome === key));
    const wrong = data.outcomes.filter((row) => row.outcome !== "ok");
    const wrongTotal = sum(wrong);
    const waiting = data.waitingAddresses ?? 0;

    const alertTotal = sum(data.alertCounts);

    this.stat("count-ok", byOutcome("ok"), false);
    this.stat("count-wrong", wrongTotal, wrongTotal > 0 || waiting > 0);
    this.field("count-waiting").textContent = waiting
      ? `${plural(waiting, "address", "addresses")} made to wait now`
      : "No address made to wait";
    this.stat("count-blocked", data.blockedAccounts.length, data.blockedAccounts.length > 0);
    this.stat("count-alerts", alertTotal, alertTotal > 0);

    this.doughnut("results", {
      parts: OUTCOMES.map((item) => ({ ...item, value: byOutcome(item.key) })),
      centerLabel: "sign-ins",
      empty: "No sign-ins in the last 24 hours."
    });
    this.doughnut("sites", {
      parts: SITES.map((site) => ({
        ...site,
        value: sum(wrong.filter((row) => row.site === site.key))
      })),
      centerLabel: "wrong",
      empty: "No wrong sign-ins in the last 24 hours."
    });
    this.doughnut("alert-kinds", {
      parts: data.alertCounts.map((row, index) => ({
        label: row.title,
        value: row.count,
        color: ALERT_COLORS[index % ALERT_COLORS.length]
      })),
      centerLabel: "alerts",
      empty: "No alerts in the last 30 days."
    });

    // Alerts and blocked accounts are red only when there is something to show.
    this.field("alerts-panel").classList.toggle("is-alert", data.alerts.length > 0);
    this.fill("alerts-body", data.alerts, "No alerts in the last 30 days.", (row, alert) => {
      row.insertCell().textContent = when(alert.at);
      const title = row.insertCell();
      title.textContent = alert.title;
      title.className = "security-strong";
      row.insertCell().textContent = alert.details;
      row
        .insertCell()
        .append(
          alert.emailed ? this.badge("Emailed", "ok") : this.badge("Not emailed", "muted")
        );
    });

    this.field("blocked-panel").classList.toggle("is-alert", data.blockedAccounts.length > 0);
    this.fill("blocked-body", data.blockedAccounts, "No blocked accounts.", (row, account) => {
      row.insertCell().textContent = account.storeName;
      row.insertCell().textContent = account.name
        ? `${account.name} (${account.email})`
        : account.email;
      row.insertCell().textContent = account.role;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "table-action";
      button.textContent = "Unblock";
      button.addEventListener("click", () => this.unblock(account, button));
      row.insertCell().append(button);
    });

    this.fill(
      "failed-body",
      data.failedSignIns,
      "No wrong sign-ins in the last 24 hours.",
      (row, item) => {
        row.insertCell().append(this.siteBadge(item.site));
        row.insertCell().textContent = item.email;
        row.insertCell().textContent = item.ip;
        const tries = row.insertCell();
        tries.textContent = String(item.failures);
        tries.className = "security-number";
        row.insertCell().textContent = when(item.lastAt);
        row.insertCell().append(item.waiting ? this.badge("Made to wait", "danger") : "");
      }
    );

    this.fill("sign-ins-body", data.signIns, "No sign-ins yet.", (row, item) => {
      row.insertCell().textContent = when(item.at);
      row.insertCell().append(this.siteBadge(item.site));
      row.insertCell().textContent = item.email;
      row.insertCell().textContent = item.storeName ?? "";
      row.insertCell().textContent = item.ip;
    });
  }

  stat(id, value, warn) {
    const element = this.field(id);
    element.textContent = String(value);
    element.closest(".security-stat").classList.toggle("is-warning", warn);
  }

  badge(text, kind) {
    const badge = document.createElement("span");
    badge.className = `security-badge is-${kind}`;
    badge.textContent = text;
    return badge;
  }

  siteBadge(site) {
    return this.badge(site, site === "Admin" ? "admin" : "seller");
  }

  // One doughnut chart (Chart.js, loaded by index.html as window.Chart). With nothing to
  // count it shows a short line instead of an empty ring.
  doughnut(id, { parts, centerLabel, empty }) {
    const card = this.field(`${id}-chart`);
    const canvas = card.querySelector("canvas");
    const note = card.querySelector(".security-chart-empty");
    const shown = parts.filter((part) => part.value > 0);
    const chartsLoaded = typeof window.Chart === "function";
    const hasData = shown.length > 0 && chartsLoaded;

    canvas.parentElement.hidden = !hasData;
    note.hidden = hasData;
    note.textContent = chartsLoaded ? empty : "The chart could not load.";
    canvas.setAttribute(
      "aria-label",
      shown.map((part) => `${part.label}: ${part.value}`).join(", ") || empty
    );
    if (!hasData) {
      this.charts.get(id)?.destroy();
      this.charts.delete(id);
      return;
    }

    const data = {
      labels: shown.map((part) => part.label),
      datasets: [
        {
          label: centerLabel,
          data: shown.map((part) => part.value),
          backgroundColor: shown.map((part) => part.color),
          borderColor: "#ffffff",
          borderWidth: 2,
          hoverOffset: 6
        }
      ]
    };
    const existing = this.charts.get(id);
    if (existing) {
      existing.data = data;
      existing.update();
      return;
    }
    this.charts.set(
      id,
      new window.Chart(canvas, {
        type: "doughnut",
        data,
        plugins: [centerTotal],
        options: {
          responsive: true,
          maintainAspectRatio: false,
          cutout: "68%",
          plugins: {
            legend: {
              position: "bottom",
              labels: {
                boxWidth: 12,
                boxHeight: 12,
                padding: 14,
                color: "#33261f",
                font: { family: FONT, size: 13 }
              }
            },
            title: { display: false },
            tooltip: {
              bodyFont: { family: FONT },
              callbacks: {
                label: (item) => ` ${item.label}: ${plural(item.raw, "time", "times")}`
              }
            }
          }
        }
      })
    );
  }

  fill(id, items, emptyText, addCells) {
    const body = this.field(id);
    body.replaceChildren();
    if (items.length === 0) {
      if (!emptyText) return;
      const cell = body.insertRow().insertCell();
      cell.colSpan = body.closest("table").tHead.rows[0].cells.length;
      cell.className = "security-empty";
      cell.textContent = emptyText;
      return;
    }
    for (const item of items) addCells(body.insertRow(), item);
  }

  async unblock(account, button) {
    if (!window.confirm(`Unblock ${account.email} in ${account.storeName}?`)) return;
    button.disabled = true;
    try {
      await apiRequest(
        `/api/admin/stores/${encodeURIComponent(account.storeId)}/accounts/${encodeURIComponent(account.email)}`,
        { method: "PATCH", body: { blocked: false } }
      );
      await this.load();
    } catch (error) {
      button.disabled = false;
      window.alert(error.message || "Could not unblock the account.");
    }
  }
}
