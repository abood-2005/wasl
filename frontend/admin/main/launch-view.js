import { apiRequest } from "../api.js";

// The Launch day page (GET /api/admin/launch): the last 24 hours by Baghdad hour, refreshed
// every minute while the page is open.
const REFRESH_MS = 60000;
const FIGURES = "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif";
const COLORS = {
  orders: "#0c1736",
  ordersSoFar: "rgba(12, 23, 54, 0.3)",
  signUps: "#b08d57",
  grid: "#ece8df",
  muted: "#6b5d52"
};
// Codes asked for with few sign-ins after them: codes may not be arriving.
const FEW_SIGN_INS = 0.5;
const MIN_CODES = 5;

const plural = (count, one, many) => `${count.toLocaleString("en-US")} ${count === 1 ? one : many}`;
const hourLabel = (key) => key.slice(11, 16);
const codesNotArriving = (totals) => totals.codes >= MIN_CODES && totals.signIns < totals.codes * FEW_SIGN_INS;

export class LaunchView {
  constructor(panel) {
    this.panel = panel;
    this.message = panel.querySelector("#launch-message");
    this.live = panel.querySelector("#launch-live");
    this.warnings = panel.querySelector("#launch-warnings");
    this.allClear = panel.querySelector("#launch-all-clear");
    this.waitingBody = panel.querySelector("#launch-waiting-body");
    this.waitingNote = panel.querySelector("#launch-waiting-note");
    this.canvas = panel.querySelector("#launch-chart-canvas");
    this.chartNote = panel.querySelector("#launch-chart-unavailable");
    this.chart = null;
    this.timer = null;
    this.requestId = 0;
    panel.querySelector("#launch-refresh").addEventListener("click", () => this.load());
  }

  // Opened: load now, then every minute until the page is left.
  open() {
    this.load();
    clearInterval(this.timer);
    this.timer = setInterval(() => {
      if (this.panel.hidden) {
        clearInterval(this.timer);
        this.timer = null;
        return;
      }
      this.load();
    }, REFRESH_MS);
  }

  field(name) {
    return this.panel.querySelector(`[data-launch="${name}"]`);
  }

  card(name) {
    return this.panel.querySelector(`[data-launch-card="${name}"]`);
  }

  async load() {
    const requestId = ++this.requestId;
    if (!this.loaded) this.message.textContent = "Loading";
    try {
      const result = await apiRequest("/api/admin/launch");
      if (requestId !== this.requestId) return;
      if (!Array.isArray(result?.hours) || !result.totals || !result.waiting || !result.ai || !result.errors) {
        throw new Error("Invalid launch day response");
      }
      this.loaded = true;
      this.render(result);
      const now = new Date().toLocaleTimeString("en-GB", {
        timeZone: "Asia/Baghdad",
        hour: "2-digit",
        minute: "2-digit"
      });
      this.message.textContent = `Updated ${now} · refreshes every minute`;
      this.live.classList.add("is-fresh");
    } catch (error) {
      if (requestId !== this.requestId) return;
      this.live.classList.remove("is-fresh");
      this.message.textContent = this.loaded
        ? `Could not refresh, showing the last numbers: ${error.message || "try Refresh"}`
        : error.message || "Could not load the launch day numbers";
    }
  }

  render(result) {
    const { totals, waiting, ai, errors } = result;
    this.field("orders").textContent = totals.orders.toLocaleString("en-US");
    this.field("orders-note").textContent = `${totals.appOrders.toLocaleString("en-US")} from the app · ${totals.cancelled.toLocaleString("en-US")} cancelled`;
    this.field("value").textContent = Number(totals.valueIqd ?? 0).toLocaleString("en-US");
    this.field("sign-ups").textContent = totals.signUps.toLocaleString("en-US");
    this.field("codes").textContent = totals.codes.toLocaleString("en-US");
    this.field("sign-ins").textContent = totals.signIns.toLocaleString("en-US");
    this.field("waiting").textContent = waiting.count.toLocaleString("en-US");
    this.field("ai").textContent = ai.messages.toLocaleString("en-US");
    this.field("ai-note").textContent =
      `${plural(ai.customers, "customer", "customers")} · ${plural(ai.photos, "photo search", "photo searches")} · ` +
      `${Math.round((ai.inputTokens + ai.outputTokens) / 1000).toLocaleString("en-US")}k tokens`;
    this.field("errors").textContent = errors.lastHour.toLocaleString("en-US");
    const since = new Date(errors.since).toLocaleString("en-GB", {
      timeZone: "Asia/Baghdad",
      day: "numeric",
      month: "short",
      hour: "2-digit",
      minute: "2-digit"
    });
    this.field("errors-note").textContent = `${errors.last24Hours.toLocaleString("en-US")} in 24 hours · counted since ${since}`;

    // The "Needs you" cards turn amber only while there is something to do.
    this.card("waiting").classList.toggle("is-alert", waiting.count > 0);
    this.card("codes").classList.toggle("is-alert", codesNotArriving(totals));
    this.card("errors").classList.toggle("is-alert", errors.lastHour > 0);

    this.renderWarnings(result);
    this.renderWaiting(waiting);
    this.renderChart(result.hours);
  }

  renderWarnings({ totals, waiting, errors }) {
    const found = [];
    if (codesNotArriving(totals)) {
      found.push(
        `Only ${totals.signIns} sign-ins for ${totals.codes} codes asked for: codes may not be arriving. ` +
          "Look for sign_in_code_failed in the API's logs (OTPIQ)"
      );
    }
    if (waiting.count > 0) {
      found.push(
        `${plural(waiting.count, "order is", "orders are")} still New after ${waiting.minutes} minutes: ` +
          "the stores below haven't confirmed them"
      );
    }
    if (errors.lastHour > 0) {
      found.push(
        `${plural(errors.lastHour, "server error", "server errors")} in the last hour: look for level=error in the API's logs`
      );
    }
    this.warnings.replaceChildren(
      ...found.map((text) => {
        const item = document.createElement("li");
        item.textContent = text;
        return item;
      })
    );
    this.warnings.hidden = found.length === 0;
    this.allClear.hidden = found.length > 0;
  }

  renderWaiting(waiting) {
    this.waitingBody.replaceChildren();
    this.waitingNote.textContent =
      waiting.count > waiting.orders.length ? `The ${waiting.orders.length} waiting longest of ${waiting.count}` : "";
    if (!waiting.orders.length) {
      const cell = this.waitingBody.insertRow().insertCell();
      cell.colSpan = 3;
      cell.textContent = `No orders waiting more than ${waiting.minutes} minutes`;
      return;
    }
    for (const order of waiting.orders) {
      const row = this.waitingBody.insertRow();
      const store = row.insertCell();
      store.textContent = order.storeName || "A deleted store";
      store.dir = "auto";
      row.insertCell().textContent = order.reference;
      const wait = row.insertCell();
      wait.className = "launch-number";
      const hours = Math.floor(order.minutes / 60);
      wait.textContent = hours ? `${hours} h ${order.minutes % 60} min` : `${order.minutes} min`;
    }
  }

  renderChart(hours) {
    if (typeof window.Chart !== "function") {
      this.chartNote.hidden = false;
      this.canvas.parentElement.hidden = true;
      return;
    }
    this.chartNote.hidden = true;
    this.canvas.parentElement.hidden = false;
    const labels = hours.map((hour) => hourLabel(hour.hour));
    const orders = hours.map((hour) => hour.orders);
    const signUps = hours.map((hour) => hour.signUps);
    // The last hour is still running, so its bar is drawn lighter.
    const barColors = hours.map((_hour, index) => (index === hours.length - 1 ? COLORS.ordersSoFar : COLORS.orders));
    this.canvas.setAttribute(
      "aria-label",
      `Orders and sign-ups per hour: ${labels.map((label, index) => `${label} ${orders[index]} orders, ${signUps[index]} sign-ups`).join("; ")}`
    );
    if (this.chart) {
      this.chart.data.labels = labels;
      this.chart.data.datasets[0].data = orders;
      this.chart.data.datasets[0].backgroundColor = barColors;
      this.chart.data.datasets[1].data = signUps;
      this.chart.update();
      return;
    }
    const ticks = { color: COLORS.muted, font: { family: FIGURES, size: 11 } };
    this.chart = new window.Chart(this.canvas, {
      type: "bar",
      data: {
        labels,
        datasets: [
          { label: "Orders", data: orders, backgroundColor: barColors, borderRadius: 3, maxBarThickness: 28 },
          {
            label: "Sign-ups",
            data: signUps,
            type: "line",
            borderColor: COLORS.signUps,
            backgroundColor: COLORS.signUps,
            borderWidth: 2,
            pointRadius: 0,
            pointHoverRadius: 4,
            cubicInterpolationMode: "monotone"
          }
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { intersect: false, mode: "index" },
        scales: {
          x: { ticks: { ...ticks, maxRotation: 0, autoSkipPadding: 12 }, grid: { display: false }, border: { display: false } },
          y: {
            beginAtZero: true,
            ticks: { ...ticks, precision: 0 },
            grid: { color: COLORS.grid },
            border: { display: false }
          }
        },
        plugins: {
          legend: {
            position: "top",
            align: "end",
            labels: { usePointStyle: true, boxWidth: 8, boxHeight: 8, color: COLORS.muted, font: { family: FIGURES, size: 12 } }
          },
          tooltip: {
            titleFont: { family: FIGURES },
            bodyFont: { family: FIGURES },
            callbacks: {
              title: (items) =>
                items[0].dataIndex === labels.length - 1 ? `${items[0].label} (so far)` : items[0].label
            }
          }
        }
      }
    });
  }
}
