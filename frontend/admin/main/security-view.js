import { apiRequest } from "../api.js";

const when = (iso) => new Date(iso).toLocaleString("en-IQ", { timeZone: "Asia/Baghdad" });
const place = (ip, country) => (country ? `${ip} (${country})` : ip);

// The admin Security page: alerts, blocked seller accounts, wrong sign-ins and recent
// sign-ins (GET /api/admin/security). Fresh each time the page is opened.
export class SecurityView {
  constructor(panel) {
    this.panel = panel;
    this.message = panel.querySelector("#security-message");
    this.emailNote = panel.querySelector("#security-email-note");
    this.requestId = 0;
    panel.querySelector("#security-refresh").addEventListener("click", () => this.load());
  }

  field(id) {
    return this.panel.querySelector(`#security-${id}`);
  }

  async load() {
    const requestId = ++this.requestId;
    this.message.textContent = "Loading...";
    try {
      const data = await apiRequest("/api/admin/security");
      if (
        !Array.isArray(data?.alerts) ||
        !Array.isArray(data?.failedByEmail) ||
        !Array.isArray(data?.failedByAddress) ||
        !Array.isArray(data?.blockedAccounts) ||
        !Array.isArray(data?.signIns)
      ) {
        throw new Error("Unexpected security response.");
      }
      if (requestId !== this.requestId) return;
      this.message.textContent = `Updated ${when(new Date().toISOString())}.`;
      this.render(data);
    } catch (error) {
      if (requestId !== this.requestId) return;
      this.message.textContent = error.message || "Could not load the security page.";
    }
  }

  render(data) {
    this.emailNote.hidden = data.emailAlerts;
    const dayAgo = Date.now() - 86_400_000;
    this.field("count-alerts").textContent = String(
      data.alerts.filter((alert) => new Date(alert.at).getTime() > dayAgo).length
    );
    this.field("count-failures").textContent = String(
      data.failedByEmail.reduce((total, row) => total + row.failures, 0)
    );
    this.field("count-blocked").textContent = String(data.blockedAccounts.length);
    this.field("count-waiting").textContent = String(
      data.failedByAddress.filter((row) => row.waiting).length
    );

    this.fill("alerts-body", data.alerts, 4, "No alerts in the last 30 days.", (row, alert) => {
      row.insertCell().textContent = when(alert.at);
      row.insertCell().textContent = alert.title;
      row.insertCell().textContent = alert.details;
      row.insertCell().textContent = alert.emailed ? "Yes" : "No";
    });

    this.fill("blocked-body", data.blockedAccounts, 4, "No blocked accounts.", (row, account) => {
      row.insertCell().textContent = account.storeName;
      row.insertCell().textContent = account.name ? `${account.name} (${account.email})` : account.email;
      row.insertCell().textContent = account.role;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "table-action";
      button.textContent = "Unblock";
      button.addEventListener("click", () => this.unblock(account, button));
      row.insertCell().append(button);
    });

    this.fill("by-email-body", data.failedByEmail, 5, "No wrong sign-ins today.", (row, item) => {
      row.insertCell().textContent = item.site;
      row.insertCell().textContent = item.email;
      row.insertCell().textContent = String(item.failures);
      row.insertCell().textContent = String(item.addresses);
      row.insertCell().textContent = when(item.lastAt);
    });

    this.fill("by-address-body", data.failedByAddress, 5, "No wrong sign-ins today.", (row, item) => {
      row.insertCell().textContent = place(item.ip, item.country);
      row.insertCell().textContent = String(item.failures);
      row.insertCell().textContent = String(item.emails);
      row.insertCell().textContent = when(item.lastAt);
      const status = row.insertCell();
      status.textContent = item.waiting ? "Made to wait" : "";
      status.classList.toggle("security-waiting", item.waiting);
    });

    this.fill("sign-ins-body", data.signIns, 5, "No sign-ins yet.", (row, item) => {
      row.insertCell().textContent = when(item.at);
      row.insertCell().textContent = item.site;
      row.insertCell().textContent = item.email;
      row.insertCell().textContent = item.storeName ?? "";
      row.insertCell().textContent = place(item.ip, item.country);
    });
  }

  fill(id, items, columns, emptyText, addCells) {
    const body = this.field(id);
    body.replaceChildren();
    if (items.length === 0) {
      const cell = body.insertRow().insertCell();
      cell.colSpan = columns;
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
