import { apiRequest } from "../api.js";

const when = (iso) =>
  iso
    ? new Date(iso).toLocaleString("en-GB", {
        timeZone: "Asia/Baghdad",
        day: "numeric",
        month: "short",
        hour: "2-digit",
        minute: "2-digit"
      })
    : "—";

function cell(row, text) {
  const element = row.insertCell();
  element.textContent = text;
  return element;
}

// One notification as a phone shows it.
function notificationCard(language, text) {
  const card = document.createElement("div");
  card.className = "announce-card";
  card.dir = language === "ar" ? "rtl" : "ltr";
  card.lang = language;
  const app = document.createElement("small");
  app.textContent = language === "ar" ? "مودة · الآن" : "Mooda · now";
  const title = document.createElement("strong");
  title.textContent = text.title;
  const body = document.createElement("p");
  body.textContent = text.body;
  card.append(app, title, body);
  return card;
}

// The admin Announcements page (backend/admin_announcements.py): write the notification in
// English and Arabic, preview it, then send it to every phone with the app.
// The "A tap opens" choice as the API takes it: nothing for the home page.
function opensBody(value) {
  if (value === "flash-sale") return { flashSale: true };
  if (value.startsWith("event:")) return { eventId: value.slice("event:".length) };
  if (value.startsWith("store:")) return { storeId: value.slice("store:".length) };
  return {};
}

const iqd = (amount) => `${Number(amount).toLocaleString("en-US")} IQD`;

// "14 (12%)": a count and its share of `of`.
function share(count, of) {
  return of ? `${count} (${Math.round((count * 100) / of)}%)` : String(count);
}

export class AnnouncementsView {
  // `historyPanel`: the Database page, with Sent announcements (both texts, who sent each).
  constructor(panel, historyPanel) {
    this.panel = panel;
    this.form = panel.querySelector("#announce-form");
    this.message = panel.querySelector("#announce-message");
    this.preview = panel.querySelector("#announce-preview");
    this.sendButton = panel.querySelector("#announce-send");
    this.status = panel.querySelector("#announce-status");
    this.history = historyPanel.querySelector("#announce-history-body");
    this.results = panel.querySelector("#announce-results-body");
    this.previewed = null;
    this.pagesLoaded = false;

    this.form.addEventListener("submit", (event) => {
      event.preventDefault();
      this.showPreview();
    });
    // Any change needs a new preview before sending.
    this.form.addEventListener("input", () => this.clearPreview());
    this.sendButton.addEventListener("click", () => this.send());
  }

  // "A tap opens": the home page and the Flash sale page, then the events running now and the
  // stores' pages, each in its own group.
  async open() {
    this.load();
    if (this.pagesLoaded) return;
    const [eventGroup, storeGroup] = this.form.elements.opens.querySelectorAll("optgroup");
    const [events, stores] = await Promise.allSettled([
      apiRequest("/api/admin/events"),
      apiRequest("/api/admin/stores")
    ]);
    if (events.status === "fulfilled" && Array.isArray(events.value?.items)) {
      // An event's page opens in the app only while the event runs.
      for (const event of events.value.items.filter((item) => item.state === "running")) {
        eventGroup.append(new Option(`${event.nameEn} event page`, `event:${event.id}`));
      }
      eventGroup.hidden = !eventGroup.children.length;
    }
    if (stores.status === "fulfilled" && Array.isArray(stores.value)) {
      for (const store of stores.value.filter((item) => !item.deletedAt)) {
        storeGroup.append(new Option(`${store.name}'s store page`, `store:${store.id}`));
      }
      storeGroup.hidden = !storeGroup.children.length;
    }
    this.pagesLoaded = events.status === "fulfilled" && stores.status === "fulfilled";
    if (!this.pagesLoaded) {
      // Opened again later, the lists are filled from the start.
      eventGroup.replaceChildren();
      storeGroup.replaceChildren();
    }
  }

  async load() {
    try {
      const result = await apiRequest("/api/admin/announcements");
      if (!Array.isArray(result?.items)) throw new Error("Invalid announcements response.");
      this.showStatus(result.phones);
      this.renderResults(result.items, result.afterHours ?? 24);
      this.history.replaceChildren();
      if (!result.items.length) {
        const empty = this.history.insertRow().insertCell();
        empty.colSpan = 5;
        empty.textContent = "Nothing sent yet.";
      }
      for (const item of result.items) {
        const row = this.history.insertRow();
        cell(row, when(item.sentAt));
        const text = cell(row, `${item.en.title}: ${item.en.body}`);
        const arabic = document.createElement("div");
        arabic.dir = "rtl";
        arabic.textContent = `${item.ar.title}: ${item.ar.body}`;
        text.append(arabic);
        cell(row, item.opens || "A page since deleted");
        cell(row, String(item.phones));
        cell(row, item.sentBy);
      }
    } catch (error) {
      this.status.textContent = error.message || "Could not load the announcements.";
    }
  }

  // Announcement results: reached, tapped, and app orders in the hours after each one.
  renderResults(items, hours) {
    this.results.replaceChildren();
    if (!items.length) {
      const empty = this.results.insertRow().insertCell();
      empty.colSpan = 5;
      empty.textContent = "Nothing sent yet.";
    }
    for (const item of items) {
      const row = this.results.insertRow();
      cell(row, when(item.sentAt));
      const text = cell(row, item.en.title);
      const opens = document.createElement("small");
      opens.textContent = ` · ${item.opens || "A page since deleted"}`;
      text.append(opens);
      // Announcements sent before results were kept show only how many phones were sent it.
      cell(row, item.reached == null ? `${item.phones} sent` : `${item.reached} of ${item.phones}`);
      cell(row, share(item.taps ?? 0, item.reached ?? item.phones));
      const orders = cell(
        row,
        item.ordersAfter ? `${item.ordersAfter} · ${iqd(item.salesAfter)}` : "0"
      );
      const notes = [];
      if (item.tapperOrders) notes.push(`${item.tapperOrders} by customers who tapped`);
      if (item.counting) notes.push(`still counting, the ${hours} hours aren't over`);
      if (notes.length) {
        const detail = document.createElement("small");
        detail.textContent = notes.join("; ");
        orders.append(document.createElement("br"), detail);
      }
    }
  }

  showStatus(phones) {
    this.status.textContent =
      `${phones.total} phones have notifications on ` +
      `(${phones.en} English, ${phones.ar} Arabic).`;
  }

  body() {
    const fields = this.form.elements;
    return {
      titleEn: fields.titleEn.value.trim(),
      bodyEn: fields.bodyEn.value.trim(),
      titleAr: fields.titleAr.value.trim(),
      bodyAr: fields.bodyAr.value.trim(),
      ...opensBody(fields.opens.value)
    };
  }

  clearPreview() {
    this.previewed = null;
    this.preview.hidden = true;
    this.sendButton.hidden = true;
  }

  async showPreview() {
    const body = this.body();
    this.message.textContent = "Preparing the preview...";
    try {
      const result = await apiRequest("/api/admin/announcements/preview", {
        method: "POST",
        body
      });
      const cards = this.preview.querySelector("#announce-cards");
      cards.replaceChildren(notificationCard("en", result.en), notificationCard("ar", result.ar));
      this.preview.querySelector("#announce-opens").textContent = `A tap opens: ${result.opens}.`;
      this.showStatus(result.phones);
      this.preview.hidden = false;
      this.previewed = { body, phones: result.phones.total };
      this.sendButton.hidden = false;
      this.sendButton.disabled = !result.phones.total;
      this.sendButton.textContent = `Send to ${result.phones.total} phones`;
      this.message.textContent = result.phones.total
        ? "Check both texts, then send."
        : "No phone has the app's notifications on yet.";
    } catch (error) {
      this.clearPreview();
      this.message.textContent = error.message || "Could not prepare the preview.";
    }
  }

  async send() {
    if (!this.previewed) return;
    const { body, phones } = this.previewed;
    if (
      !window.confirm(
        `Send "${body.titleEn}" to ${phones} phones now? It can't be taken back.`
      )
    ) {
      return;
    }
    this.sendButton.disabled = true;
    this.message.textContent = "Sending...";
    try {
      const result = await apiRequest("/api/admin/announcements/send", {
        method: "POST",
        body: { ...body, confirm: true }
      });
      this.form.reset();
      this.clearPreview();
      await this.load();
      this.message.textContent = `Sent to ${result.phones} phones.`;
    } catch (error) {
      this.sendButton.disabled = false;
      this.message.textContent = error.message || "Could not send.";
    }
  }
}
