// Mooda coupons: made here for every store or for chosen stores, with who pays their
// discount, and what Mooda owes each store for its part of those discounts.
import { apiRequest } from "../api.js";
import { InvitesView } from "./invites-view.js";
import { PointsView } from "./points-view.js";
import { FreeDeliveryView } from "./free-delivery-view.js";

export const whoPays = {
  100: "The store",
  50: "Half each",
  0: "Mooda"
};

export function iqd(amount) {
  return `${amount.toLocaleString("en-US")} IQD`;
}

export function discountText(coupon) {
  if (coupon.kind === "percent") {
    return coupon.maxDiscountIqd
      ? `${coupon.value}% off (at most ${iqd(coupon.maxDiscountIqd)})`
      : `${coupon.value}% off`;
  }
  return `${iqd(coupon.value)} off`;
}

// "Only Sunny, Moon", or "Only 5 stores: Sunny, Moon, Star…" for many.
function whereText(coupon) {
  if (!coupon.onlyStores) return "";
  const names = coupon.onlyStores.map((store) => store.name);
  if (names.length <= 3) return `Only ${names.join(", ")}`;
  return `Only ${names.length} stores: ${names.slice(0, 3).join(", ")}…`;
}

export function rulesText(coupon) {
  const rules = [];
  if (coupon.onlyStores) rules.push(whereText(coupon));
  if (coupon.minOrderIqd) rules.push(`Products from ${iqd(coupon.minOrderIqd)}`);
  if (coupon.maxUsesPerCustomer) {
    rules.push(
      coupon.maxUsesPerCustomer === 1
        ? "Once per customer"
        : `${coupon.maxUsesPerCustomer} times per customer`
    );
  }
  if (coupon.maxUses) rules.push(`${coupon.maxUses} uses in all`);
  if (coupon.startsOn && coupon.endsOn) rules.push(`${coupon.startsOn} to ${coupon.endsOn}`);
  else if (coupon.startsOn) rules.push(`From ${coupon.startsOn}`);
  else if (coupon.endsOn) rules.push(`Until ${coupon.endsOn}`);
  return rules.join(" · ") || "No limits";
}

// Today in Baghdad, as YYYY-MM-DD, like the coupon's days.
function baghdadToday() {
  return new Date(Date.now() + 3 * 60 * 60 * 1000).toISOString().slice(0, 10);
}

function statusText(coupon) {
  if (coupon.paused) return "Paused";
  if (coupon.expired) return "Ended";
  if (coupon.startsOn && coupon.startsOn > baghdadToday()) return "Not started";
  if (coupon.maxUses && coupon.uses >= coupon.maxUses) return "Used up";
  return "Working";
}

export function usesText(coupon) {
  if (!coupon.uses) return "0 orders";
  const orders = coupon.uses === 1 ? "1 order" : `${coupon.uses} orders`;
  const stores = coupon.storesUsed === 1 ? "1 store" : `${coupon.storesUsed} stores`;
  return `${orders} in ${stores} · ${iqd(coupon.discountGivenIqd)} off · Mooda's part ${iqd(coupon.moodaPaidIqd)}`;
}

// A coupon or invite code, set like a cut-out coupon (the dashed .code-tag).
export function codeTag(code) {
  const tag = document.createElement("span");
  tag.className = "code-tag";
  tag.textContent = code;
  return tag;
}

// "20 Dec", with the year only when it isn't this year.
function dayText(day) {
  const text = new Date(`${day}T00:00:00Z`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    timeZone: "UTC"
  });
  return day.slice(0, 4) === baghdadToday().slice(0, 4) ? text : `${text} ${day.slice(0, 4)}`;
}

// The coupon's rules, one per line in the table.
function ruleLines(coupon) {
  const rules = [];
  if (coupon.onlyStores) rules.push(whereText(coupon));
  if (coupon.minOrderIqd) rules.push(`Products from ${iqd(coupon.minOrderIqd)}`);
  if (coupon.maxUsesPerCustomer) {
    rules.push(
      coupon.maxUsesPerCustomer === 1
        ? "Once per customer"
        : `${coupon.maxUsesPerCustomer} times per customer`
    );
  }
  if (coupon.maxUses) rules.push(`${coupon.maxUses} uses in all`);
  if (coupon.startsOn && coupon.endsOn) {
    rules.push(`${dayText(coupon.startsOn)} – ${dayText(coupon.endsOn)}`);
  } else if (coupon.startsOn) rules.push(`From ${dayText(coupon.startsOn)}`);
  else if (coupon.endsOn) rules.push(`Until ${dayText(coupon.endsOn)}`);
  return rules.length ? rules : ["No limits"];
}

function usedLines(coupon) {
  if (!coupon.uses) return ["Not used yet"];
  const orders = coupon.uses === 1 ? "1 order" : `${coupon.uses} orders`;
  const stores = coupon.storesUsed === 1 ? "1 store" : `${coupon.storesUsed} stores`;
  return [`${orders} · ${stores}`, `${iqd(coupon.discountGivenIqd)} off`, `Mooda's part ${iqd(coupon.moodaPaidIqd)}`];
}

function appendLines(cell, lines) {
  for (const text of lines) {
    const line = document.createElement("div");
    line.textContent = text;
    cell.append(line);
  }
}

// Why Mooda owes a store for one order, such as "Coupon EID10 · 5,000 IQD".
function reasonText(reason) {
  const amount = iqd(reason.moodaPaysIqd);
  if (reason.kind === "coupon") return `Mooda coupon ${reason.code} · ${amount}`;
  if (reason.kind === "invite code") return `Invite code ${reason.code} · ${amount}`;
  if (reason.kind === "invite reward") return `Invite reward ${reason.code} · ${amount}`;
  if (reason.kind === "points") return `Mooda points (${reason.used} used) · ${amount}`;
  return amount;
}

// The orders behind what Mooda owes a store: order, placed, status, why, Mooda's part.
function owedOrdersTable(orders, limited) {
  const box = document.createElement("div");
  if (!orders.length) {
    box.textContent = "No orders.";
    return box;
  }
  const table = document.createElement("table");
  table.className = "data-table owed-orders";
  const head = table.createTHead().insertRow();
  for (const title of ["Order", "Placed", "Status", "Why", "Mooda pays"]) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = title;
    head.append(th);
  }
  const body = table.createTBody();
  for (const order of orders) {
    const row = body.insertRow();
    row.insertCell().textContent = order.reference;
    row.insertCell().textContent = order.placedAt
      ? new Date(order.placedAt).toLocaleString("en-GB", { timeZone: "Asia/Baghdad" })
      : "—";
    row.insertCell().textContent = order.status || "New";
    const why = row.insertCell();
    for (const reason of order.reasons) {
      const line = document.createElement("div");
      line.textContent = reasonText(reason);
      why.append(line);
    }
    row.insertCell().textContent = iqd(order.moodaPaysIqd);
  }
  box.append(table);
  if (limited) {
    const note = document.createElement("p");
    note.textContent = "The newest 200 orders.";
    box.append(note);
  }
  return box;
}

function emptyRow(body, columns, text) {
  const cell = body.insertRow().insertCell();
  cell.colSpan = columns;
  cell.textContent = text;
}

export class CouponsView {
  // `getStores`: the stores a coupon can be made for (not deleted ones). `settlements`: the
  // Settlements page, with What Mooda owes stores and Payments to stores.
  constructor(section, getStores, settlements) {
    this.section = section;
    this.getStores = getStores;
    this.form = section.querySelector("#coupon-form");
    this.showButton = section.querySelector("#show-coupon-form");
    this.body = section.querySelector("#coupon-table-body");
    this.owedBody = settlements.querySelector("#coupon-owed-body");
    this.payoutBody = settlements.querySelector("#coupon-payout-body");
    this.payMessage = settlements.querySelector("#settlement-message");
    this.payouts = [];
    this.message = section.querySelector("#coupon-message");
    this.formMessage = section.querySelector("#coupon-form-message");
    this.coupons = [];
    this.owed = [];
    this.state = "loading";
    this.editingId = null;
    this.points = new PointsView(section);
    this.invites = new InvitesView(section);
    this.freeDelivery = new FreeDeliveryView(section);

    this.showButton.addEventListener("click", () => this.openForm());
    section.querySelector("#cancel-coupon-form").addEventListener("click", () => this.closeForm());
    this.field("kind").addEventListener("change", () => this.renderKind());
    this.field("where").addEventListener("change", () => this.renderWhere());
    section
      .querySelector("#coupon-store-search")
      .addEventListener("input", () => this.filterStoreChoices());
    section
      .querySelector("#coupon-store-list")
      .addEventListener("change", () => this.renderStoreCount());
    this.form.addEventListener("submit", (event) => {
      event.preventDefault();
      this.save();
    });
  }

  field(name) {
    return this.form.elements.namedItem(name);
  }

  showMessage(text, isError = false) {
    this.message.textContent = text;
    this.message.classList.toggle("error", isError);
  }

  // Settlements: what Mooda owes stores and the payments to them.
  showPayMessage(text, isError = false) {
    this.payMessage.textContent = text;
    this.payMessage.classList.toggle("error", isError);
  }

  // `withExtras`: also Mooda points, invites and free delivery (the coupons page only).
  async load(withExtras = true) {
    // Only the first load shows "Loading coupons...". Later ones keep the list on
    // screen and redraw only when a coupon or an amount owed has changed.
    const refreshing = this.state === "ready";
    if (withExtras) {
      this.points.load();
      this.invites.load();
      this.freeDelivery.load();
    }
    if (!refreshing) {
      this.state = "loading";
      this.render();
    }
    try {
      const result = await apiRequest("/api/admin/coupons");
      if (!Array.isArray(result?.items) || !Array.isArray(result?.owed)) {
        throw new Error("Invalid coupons response.");
      }
      const snapshot = JSON.stringify(result);
      if (refreshing && snapshot === this.snapshot) return;
      this.snapshot = snapshot;
      this.coupons = result.items;
      this.owed = result.owed;
      this.payouts = Array.isArray(result.payouts) ? result.payouts : [];
      this.state = "ready";
    } catch (error) {
      this.showMessage(error.message || "Could not load coupons.", true);
      this.showPayMessage(error.message || "Could not load what Mooda owes stores.", true);
      // A failed refresh keeps the list already shown, with the error above it.
      if (refreshing) return;
      this.state = "error";
    }
    this.render();
  }

  render() {
    this.body.replaceChildren();
    this.owedBody.replaceChildren();
    this.payoutBody.replaceChildren();
    if (this.state !== "ready") {
      const failed = this.state === "error";
      emptyRow(this.body, 6, failed ? "Could not load coupons." : "Loading coupons...");
      emptyRow(this.owedBody, 3, failed ? "Could not load." : "Loading...");
      emptyRow(this.payoutBody, 6, failed ? "Could not load." : "Loading...");
      return;
    }

    for (const coupon of this.coupons) {
      const row = this.body.insertRow();
      const codeCell = row.insertCell();
      codeCell.className = "coupon-code-cell";
      const status = statusText(coupon);
      const state = document.createElement("span");
      state.className = status === "Working" ? "coupon-status is-working" : "coupon-status";
      state.textContent = status;
      codeCell.append(codeTag(coupon.code), state);
      if (coupon.storesWithOwnCode) {
        const note = document.createElement("small");
        note.className = "coupon-note";
        note.textContent =
          coupon.storesWithOwnCode === 1
            ? "1 store has its own coupon with this code and uses its own"
            : `${coupon.storesWithOwnCode} stores have their own coupon with this code and use their own`;
        codeCell.append(note);
      }
      const discount = row.insertCell();
      discount.className = "coupon-figures";
      discount.textContent = discountText(coupon);
      appendLines(row.insertCell(), ruleLines(coupon));
      const pays = row.insertCell();
      pays.className = "coupon-nowrap";
      pays.textContent = whoPays[coupon.storeSharePercent] ?? "—";
      const used = row.insertCell();
      used.className = coupon.uses ? "coupon-figures" : "coupon-figures coupon-unused";
      appendLines(used, usedLines(coupon));

      const actions = document.createElement("div");
      actions.className = "coupon-actions";
      row.insertCell().append(actions);
      const addButton = (text, onClick, danger = false) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = danger ? "table-action danger coupon-delete" : "table-action";
        button.textContent = text;
        button.setAttribute("aria-label", `${text} ${coupon.code}`);
        button.addEventListener("click", () => onClick(button));
        actions.append(button);
      };
      addButton("Edit", () => this.openForm(coupon));
      addButton(coupon.paused ? "Resume" : "Pause", (button) =>
        this.setPaused(coupon, !coupon.paused, button)
      );
      addButton("Delete", (button) => this.remove(coupon, button), true);
    }
    if (!this.coupons.length) emptyRow(this.body, 6, "No Mooda coupons yet.");

    for (const store of this.owed) {
      const row = this.owedBody.insertRow();
      const nameCell = row.insertCell();
      nameCell.className = "owed-store";
      nameCell.append(store.storeDeleted ? `${store.storeName} (deleted)` : store.storeName);
      // "Why?": the orders behind the amounts, in a row under this one.
      const why = document.createElement("button");
      why.type = "button";
      why.className = "table-action";
      why.textContent = "Why?";
      why.setAttribute("aria-expanded", "false");
      why.setAttribute("aria-label", `Why Mooda owes ${store.storeName}`);
      why.addEventListener("click", () => this.toggleOwed(store, row, why));
      nameCell.append(" ", why);
      const orders = (count) => (count === 1 ? "1 order" : `${count} orders`);
      const delivered = row.insertCell();
      delivered.className = "owed-store";
      delivered.append(
        store.deliveredOrders ? `${iqd(store.deliveredIqd)} · ${orders(store.deliveredOrders)}` : "—"
      );
      if (store.deliveredOrders && !store.storeDeleted) {
        // "Mark paid": Mooda paid the store for these delivered orders.
        const pay = document.createElement("button");
        pay.type = "button";
        pay.className = "table-action";
        pay.textContent = "Mark paid";
        pay.setAttribute("aria-label", `Mark ${store.storeName} paid`);
        pay.addEventListener("click", () => this.openPayForm(store, row));
        delivered.append(" ", pay);
      }
      row.insertCell().textContent = store.openOrders
        ? `${iqd(store.openIqd)} · ${orders(store.openOrders)}`
        : "—";
    }
    if (!this.owed.length) {
      emptyRow(this.owedBody, 3, "Mooda doesn't owe any store for coupons or points.");
    }

    for (const payout of this.payouts) {
      const row = this.payoutBody.insertRow();
      row.insertCell().textContent = payout.paidOn;
      row.insertCell().textContent = payout.storeName;
      row.insertCell().textContent =
        `${iqd(payout.amountIqd)} · ${payout.orders === 1 ? "1 order" : `${payout.orders} orders`}`;
      const note = row.insertCell();
      note.dir = "auto";
      note.textContent = payout.note || "—";
      row.insertCell().textContent = payout.createdBy || "—";
      const undo = document.createElement("button");
      undo.type = "button";
      undo.className = "table-action danger";
      undo.textContent = "Undo";
      undo.setAttribute("aria-label", `Undo the payment to ${payout.storeName}`);
      undo.addEventListener("click", () => this.undoPayout(payout, undo));
      row.insertCell().append(undo);
    }
    if (!this.payouts.length) emptyRow(this.payoutBody, 6, "No payments to stores yet.");
  }

  // Under the store's row: the day Mooda paid and a note, then Save payment.
  openPayForm(store, row) {
    const next = row.nextElementSibling;
    if (next?.classList.contains("owed-detail")) next.remove();
    const detail = this.owedBody.insertRow(row.sectionRowIndex + 1);
    detail.className = "owed-detail";
    const space = detail.insertCell();
    space.colSpan = 3;
    const form = document.createElement("form");
    form.className = "owed-pay-form";
    const count = store.deliveredOrders === 1 ? "1 delivered order" : `${store.deliveredOrders} delivered orders`;
    const title = document.createElement("strong");
    title.textContent = `Pay ${store.storeName} ${iqd(store.deliveredIqd)} for ${count}`;
    const dayLabel = document.createElement("label");
    dayLabel.textContent = "Paid on ";
    const day = document.createElement("input");
    day.type = "date";
    day.required = true;
    day.value = new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Baghdad" });
    day.max = day.value;
    dayLabel.append(day);
    const noteLabel = document.createElement("label");
    noteLabel.textContent = "Note ";
    const note = document.createElement("input");
    note.type = "text";
    note.maxLength = 200;
    note.placeholder = "For example: ZainCash transfer";
    noteLabel.append(note);
    const save = document.createElement("button");
    save.type = "submit";
    save.className = "table-action";
    save.textContent = "Save payment";
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.className = "table-action";
    cancel.textContent = "Cancel";
    cancel.addEventListener("click", () => detail.remove());
    const message = document.createElement("p");
    message.setAttribute("role", "status");
    form.append(title, dayLabel, noteLabel, save, cancel, message);
    space.append(form);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      save.disabled = true;
      message.textContent = "Saving...";
      try {
        await apiRequest(`/api/admin/coupons/owed/${encodeURIComponent(store.storeId)}/pay`, {
          method: "POST",
          body: { expectedIqd: store.deliveredIqd, paidOn: day.value, note: note.value.trim() }
        });
        this.showPayMessage(`Saved: ${iqd(store.deliveredIqd)} paid to ${store.storeName}.`);
        await this.load(false);
      } catch (error) {
        message.textContent = error.message || "Could not save the payment.";
        save.disabled = false;
      }
    });
    day.focus();
  }

  async undoPayout(payout, button) {
    if (
      !window.confirm(
        `Undo the payment of ${iqd(payout.amountIqd)} to ${payout.storeName} on ${payout.paidOn}? ` +
          "Its orders are owed again."
      )
    ) {
      return;
    }
    button.disabled = true;
    try {
      await apiRequest(`/api/admin/coupons/payouts/${encodeURIComponent(payout.id)}`, {
        method: "DELETE"
      });
      this.showPayMessage(`The payment to ${payout.storeName} was undone.`);
      await this.load(false);
    } catch (error) {
      this.showPayMessage(error.message || "Could not undo the payment.", true);
      button.disabled = false;
    }
  }

  // Opens or closes the orders behind what Mooda owes `store`, under its row.
  async toggleOwed(store, row, button) {
    const open = row.nextElementSibling?.classList.contains("owed-detail");
    if (open) {
      row.nextElementSibling.remove();
      button.setAttribute("aria-expanded", "false");
      return;
    }
    button.setAttribute("aria-expanded", "true");
    const detail = this.owedBody.insertRow(row.sectionRowIndex + 1);
    detail.className = "owed-detail";
    const space = detail.insertCell();
    space.colSpan = 3;
    space.textContent = "Loading the orders...";
    try {
      const result = await apiRequest(
        `/api/admin/coupons/owed/${encodeURIComponent(store.storeId)}`
      );
      if (!Array.isArray(result?.orders)) throw new Error("Invalid orders response.");
      space.replaceChildren(owedOrdersTable(result.orders, result.limited));
    } catch (error) {
      space.textContent = error.message || "Could not load the orders.";
    }
  }

  // A new coupon, or `coupon` to change it (its code stays).
  openForm(coupon = null) {
    this.form.reset();
    this.editingId = coupon?.id ?? null;
    this.section.querySelector("#coupon-form-title").textContent = coupon
      ? `Change ${coupon.code}`
      : "New Mooda coupon";
    this.field("code").disabled = Boolean(coupon);
    if (coupon) {
      this.field("code").value = coupon.code;
      this.field("kind").value = coupon.kind;
      this.field("value").value = coupon.value;
      this.field("maxDiscountIqd").value = coupon.maxDiscountIqd ?? "";
      this.field("minOrderIqd").value = coupon.minOrderIqd || "";
      this.field("startsOn").value = coupon.startsOn ?? "";
      this.field("endsOn").value = coupon.endsOn ?? "";
      this.field("maxUses").value = coupon.maxUses ?? "";
      this.field("maxUsesPerCustomer").value = coupon.maxUsesPerCustomer ?? "";
      this.field("storeSharePercent").value = String(coupon.storeSharePercent);
      this.field("where").value = coupon.onlyStores ? "chosen" : "all";
    }
    this.renderStoreChoices(coupon?.onlyStores?.map((store) => store.id) ?? []);
    this.renderWhere();
    this.renderKind();
    this.formMessage.textContent = "";
    this.form.hidden = false;
    this.showButton.hidden = true;
    this.field(coupon ? "value" : "code").focus();
  }

  closeForm() {
    this.form.hidden = true;
    this.showButton.hidden = false;
    this.editingId = null;
  }

  // One checkbox per store, the coupon's chosen stores ticked.
  renderStoreChoices(chosenIds) {
    const list = this.section.querySelector("#coupon-store-list");
    list.replaceChildren();
    this.section.querySelector("#coupon-store-search").value = "";
    const stores = [...this.getStores()].sort((a, b) => a.name.localeCompare(b.name));
    for (const store of stores) {
      const label = document.createElement("label");
      const box = document.createElement("input");
      box.type = "checkbox";
      box.name = "onlyStoreIds";
      box.value = store.id;
      box.checked = chosenIds.includes(store.id);
      label.append(box, ` ${store.name}`);
      list.append(label);
    }
    if (!stores.length) list.textContent = "No stores yet.";
    this.renderStoreCount();
  }

  filterStoreChoices() {
    const query = this.section.querySelector("#coupon-store-search").value.trim().toLowerCase();
    for (const label of this.section.querySelectorAll("#coupon-store-list label")) {
      label.hidden = !label.textContent.toLowerCase().includes(query);
    }
  }

  chosenStoreIds() {
    return [...this.section.querySelectorAll('#coupon-store-list input[type="checkbox"]')]
      .filter((box) => box.checked)
      .map((box) => box.value);
  }

  renderStoreCount() {
    const count = this.chosenStoreIds().length;
    this.section.querySelector("#coupon-store-count").textContent =
      count === 0
        ? "No store chosen yet."
        : count === 1
          ? "1 store chosen."
          : `${count} stores chosen.`;
  }

  renderWhere() {
    this.section.querySelector("#coupon-store-picker").hidden =
      this.field("where").value !== "chosen";
  }

  // "At most" only means something for a percent coupon.
  renderKind() {
    const percent = this.field("kind").value === "percent";
    this.section.querySelector("#coupon-max-field").hidden = !percent;
    this.field("value").max = percent ? "100" : "";
    this.section.querySelector("#coupon-value-label").textContent = percent
      ? "Percent off (1 to 100)"
      : "IQD off";
  }

  async save() {
    const data = new FormData(this.form);
    const number = (name) => {
      const text = String(data.get(name) ?? "").trim();
      return text === "" ? null : Number(text);
    };
    const day = (name) => String(data.get(name) ?? "") || null;
    const editing = this.coupons.find((coupon) => coupon.id === this.editingId);
    const fields = {
      kind: String(data.get("kind")),
      value: number("value"),
      maxDiscountIqd: data.get("kind") === "percent" ? number("maxDiscountIqd") : null,
      minOrderIqd: number("minOrderIqd") ?? 0,
      startsOn: day("startsOn"),
      endsOn: day("endsOn"),
      maxUses: number("maxUses"),
      maxUsesPerCustomer: number("maxUsesPerCustomer"),
      storeSharePercent: Number(data.get("storeSharePercent")),
      onlyStoreIds: data.get("where") === "chosen" ? this.chosenStoreIds() : null,
      paused: editing?.paused ?? false
    };
    const code = String(data.get("code") ?? "")
      .trim()
      .toUpperCase();

    const wholeOrEmpty = (value, smallest) =>
      value === null || (Number.isInteger(value) && value >= smallest);
    let problem = "";
    if (!editing && !/^[A-Z0-9_-]{3,30}$/.test(code)) {
      problem = "A code is 3 to 30 English letters, digits, - or _, such as EID2026.";
    } else if (!Number.isInteger(fields.value) || fields.value < 1) {
      problem = "Enter how much the coupon takes off.";
    } else if (fields.kind === "percent" && fields.value > 100) {
      problem = "A percent coupon is 1 to 100 percent.";
    } else if (
      !wholeOrEmpty(fields.maxDiscountIqd, 1) ||
      !wholeOrEmpty(fields.minOrderIqd, 0) ||
      !wholeOrEmpty(fields.maxUses, 1) ||
      !wholeOrEmpty(fields.maxUsesPerCustomer, 1)
    ) {
      problem = "Amounts and uses are whole numbers.";
    } else if (fields.startsOn && fields.endsOn && fields.endsOn < fields.startsOn) {
      problem = "The last day can't be before the first day.";
    } else if (![100, 50, 0].includes(fields.storeSharePercent)) {
      problem = "Choose who pays the discount.";
    } else if (fields.onlyStoreIds && !fields.onlyStoreIds.length) {
      problem = "Choose at least one store, or let it work in every store.";
    }
    if (problem) {
      this.formMessage.textContent = problem;
      return;
    }

    const button = this.form.querySelector('button[type="submit"]');
    button.disabled = true;
    try {
      if (editing) {
        await apiRequest(`/api/admin/coupons/${encodeURIComponent(editing.id)}`, {
          method: "PUT",
          body: fields
        });
      } else {
        await apiRequest("/api/admin/coupons", { method: "POST", body: { code, ...fields } });
      }
      this.closeForm();
      await this.load();
      const where = fields.onlyStoreIds ? "the chosen stores" : "every store";
      this.showMessage(
        editing ? `${editing.code} saved.` : `${code} works in ${where} in the Mooda app.`
      );
    } catch (error) {
      this.formMessage.textContent = error.message || "Could not save the coupon.";
    } finally {
      button.disabled = false;
    }
  }

  async setPaused(coupon, paused, button) {
    button.disabled = true;
    try {
      await apiRequest(`/api/admin/coupons/${encodeURIComponent(coupon.id)}`, {
        method: "PUT",
        body: {
          kind: coupon.kind,
          value: coupon.value,
          maxDiscountIqd: coupon.maxDiscountIqd,
          minOrderIqd: coupon.minOrderIqd,
          startsOn: coupon.startsOn,
          endsOn: coupon.endsOn,
          maxUses: coupon.maxUses,
          maxUsesPerCustomer: coupon.maxUsesPerCustomer,
          storeSharePercent: coupon.storeSharePercent,
          onlyStoreIds: coupon.onlyStores?.map((store) => store.id) ?? null,
          paused
        }
      });
      await this.load();
      this.showMessage(paused ? `${coupon.code} is paused.` : `${coupon.code} works again.`);
    } catch (error) {
      button.disabled = false;
      this.showMessage(error.message || "Could not change the coupon.", true);
    }
  }

  async remove(coupon, button) {
    if (
      !window.confirm(
        `Delete ${coupon.code}? It stops working in every store at once. ` +
          "Orders that used it keep their discount, and Mooda still owes its part of them."
      )
    )
      return;
    button.disabled = true;
    try {
      await apiRequest(`/api/admin/coupons/${encodeURIComponent(coupon.id)}`, {
        method: "DELETE"
      });
      if (this.editingId === coupon.id) this.closeForm();
      await this.load();
      this.showMessage(`${coupon.code} was deleted.`);
    } catch (error) {
      button.disabled = false;
      this.showMessage(error.message || "Could not delete the coupon.", true);
    }
  }
}