// Exchange requests, on the Orders page: for a few days after an app order is delivered (Mooda
// sets how many for each store), the customer can ask for another size or colour
// (backend/order_exchanges.py). Accepting takes
// the new pieces from stock and puts the returned ones back; the customer pays the courier
// the delivery fee for the trip. Declining can say why (the customer sees it).
import { sellerApi } from "../api.js";
import { formatIqd, showMessage } from "./helpers.js";

// "Black, Large" (like the order's products), "Large", "Black" or "One size".
export function exchangeChoiceText(size, color) {
  const say = window.moodaTranslate ?? ((text) => text);
  return [color, size].filter(Boolean).map(say).join(", ") || say("One size");
}

// One line per piece: "1 × T-shirt: Black, size Medium → Black, size Large".
export function exchangeItemsText(items) {
  return (items ?? []).map(
    (item) =>
      `${item.quantity} × ${item.name}: ${exchangeChoiceText(item.fromSize, item.fromColor)}` +
      ` → ${exchangeChoiceText(item.toSize, item.toColor)}`
  );
}

export const exchangeMethods = {
  async loadExchanges() {
    try {
      const result = await sellerApi.request("/api/store/exchanges", { background: true });
      if (!Array.isArray(result?.items)) throw new Error("Invalid exchanges response.");
      this.exchanges = result.items;
      this.renderExchanges();
    } catch {
      // The next check (every 30 seconds) tries again.
    }
  },

  renderExchanges() {
    const card = document.querySelector("#exchange-requests");
    const body = document.querySelector("#exchange-requests-body");
    const items = this.exchanges ?? [];
    card.hidden = items.length === 0;
    document.querySelector("#exchange-requests-count").textContent =
      items.length === 1 ? "1 request waiting" : `${items.length} requests waiting`;
    body.replaceChildren();
    for (const exchange of items) {
      const row = body.insertRow();
      row.insertCell().textContent = exchange.reference;
      const who = row.insertCell();
      who.append(exchange.customer || "—");
      if (exchange.phone) {
        who.append(document.createElement("br"));
        const link = document.createElement("a");
        link.href = `tel:${exchange.phone}`;
        link.textContent = exchange.phone;
        who.append(link);
      }
      const what = row.insertCell();
      for (const text of exchangeItemsText(exchange.items)) {
        const line = document.createElement("div");
        line.textContent = text;
        what.append(line);
      }
      if (exchange.note) {
        const note = document.createElement("div");
        note.className = "muted";
        note.textContent = `"${exchange.note}"`;
        what.append(note);
      }
      row.insertCell().textContent = formatIqd(exchange.deliveryFeeIqd);
      row.insertCell().append(this.exchangeActions(exchange));
    }
  },

  exchangeActions(exchange) {
    const box = document.createElement("div");
    box.className = "exchange-actions";
    const accept = document.createElement("button");
    accept.type = "button";
    accept.className = "table-action";
    accept.textContent = "Accept";
    const reason = document.createElement("input");
    reason.maxLength = 200;
    reason.placeholder = "Reason (optional)";
    reason.setAttribute("aria-label", `Reason for declining ${exchange.reference}`);
    const decline = document.createElement("button");
    decline.type = "button";
    decline.className = "table-action";
    decline.textContent = "Decline";
    const allowed = this.can("orderWrite");
    for (const control of [accept, reason, decline]) control.disabled = !allowed;
    accept.addEventListener("click", () => this.answerExchange(exchange, "accept", box));
    decline.addEventListener("click", () =>
      this.answerExchange(exchange, "decline", box, reason.value.trim())
    );
    box.append(accept, reason, decline);
    return box;
  },

  async answerExchange(exchange, answer, box, reason = "") {
    for (const control of box.querySelectorAll("button, input")) control.disabled = true;
    try {
      await sellerApi.request(
        `/api/store/exchanges/${encodeURIComponent(exchange.id)}/${answer}`,
        { method: "POST", body: answer === "decline" ? { reason } : {} }
      );
      showMessage(
        "#exchange-requests-message",
        answer === "accept"
          ? `Exchange for ${exchange.reference} accepted. Stock was updated.`
          : `Exchange for ${exchange.reference} declined.`
      );
      await this.loadExchanges();
      await this.loadOrders();
      this.loadOverview?.({ background: true });
    } catch (error) {
      showMessage("#exchange-requests-message", error.message || "Could not answer.", true);
      for (const control of box.querySelectorAll("button, input")) control.disabled = false;
    }
  }
};
