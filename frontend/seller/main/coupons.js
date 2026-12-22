// Coupons, on the Discounts page: the store's own (made, changed, paused and deleted here)
// and the Mooda coupons that work in this store (only Wasl changes those).
import { sellerApi } from "../api.js";
import {
  emptyRow,
  formatIqd,
  linesCell,
  shortDate,
  showMessage,
  statusCell
} from "./helpers.js";

export const whoPays = {
  100: "Your store pays all",
  50: "Half your store, half Mooda",
  0: "Mooda pays all"
};

export function couponDiscountText(coupon) {
  if (coupon.kind === "percent") {
    return coupon.maxDiscountIqd
      ? `${coupon.value}% off (at most ${formatIqd(coupon.maxDiscountIqd)})`
      : `${coupon.value}% off`;
  }
  return `${formatIqd(coupon.value)} off`;
}

// Each rule of a coupon, such as "Once per customer"; none for a coupon without limits.
function rulesList(coupon) {
  const rules = [];
  if (coupon.forChosenStores) rules.push("For chosen stores, yours included");
  if (coupon.minOrderIqd) rules.push(`Products from ${formatIqd(coupon.minOrderIqd)}`);
  if (coupon.maxUsesPerCustomer) {
    rules.push(
      coupon.maxUsesPerCustomer === 1
        ? "Once per customer"
        : `${coupon.maxUsesPerCustomer} times per customer`
    );
  }
  if (coupon.maxUses) rules.push(`${coupon.maxUses} uses in all`);
  return rules;
}

export function rulesText(coupon) {
  return rulesList(coupon).join(" · ") || "No limits";
}

function datesText(coupon) {
  if (coupon.startsOn && coupon.endsOn) {
    return `${shortDate(coupon.startsOn)} to ${shortDate(coupon.endsOn)}`;
  }
  if (coupon.startsOn) return `From ${shortDate(coupon.startsOn)}`;
  if (coupon.endsOn) return `Until ${shortDate(coupon.endsOn)}`;
  return "Any time";
}

// Today in Baghdad, as YYYY-MM-DD, like the coupon's days.
function baghdadToday() {
  return new Date(Date.now() + 3 * 60 * 60 * 1000).toISOString().slice(0, 10);
}

function statusText(coupon) {
  if (coupon.paused) return "Paused";
  if (coupon.expired) return "Ended";
  if (coupon.startsOn && coupon.startsOn > baghdadToday()) return "Not started";
  if (!coupon.fromMooda && coupon.maxUses && coupon.uses >= coupon.maxUses) return "Used up";
  return "Working";
}

// The code in a dashed tag, like a coupon slip.
function codeCell(row, code) {
  const tag = document.createElement("span");
  tag.className = "coupon-code";
  tag.setAttribute("translate", "no");
  tag.textContent = code;
  row.insertCell().append(tag);
}

// The rules one per line, and the days under them.
function rulesCell(row, coupon) {
  const rules = rulesList(coupon);
  linesCell(row, [rules[0] ?? "No limits", ...rules.slice(1)], "coupon-rules");
  const days = document.createElement("span");
  days.className = "discount-sub";
  days.textContent = datesText(coupon);
  row.cells[row.cells.length - 1].append(days);
}

const usesLine = (coupon) => (coupon.uses === 1 ? "1 order" : `${coupon.uses} orders`);

export function usesText(coupon) {
  const uses = coupon.uses === 1 ? "1 order" : `${coupon.uses} orders`;
  return coupon.discountGivenIqd ? `${uses} · ${formatIqd(coupon.discountGivenIqd)} off` : uses;
}

// Everything the API needs to save a coupon, from one it sent.
function couponFields(coupon) {
  return {
    kind: coupon.kind,
    value: coupon.value,
    maxDiscountIqd: coupon.maxDiscountIqd,
    minOrderIqd: coupon.minOrderIqd,
    startsOn: coupon.startsOn,
    endsOn: coupon.endsOn,
    maxUses: coupon.maxUses,
    maxUsesPerCustomer: coupon.maxUsesPerCustomer,
    paused: coupon.paused
  };
}

export const couponMethods = {
  // Only the first load shows "Loading coupons...". Later loads keep the tables
  // on screen and redraw only when a coupon was added or changed.
  async loadCoupons() {
    if (!this.can("manageCoupons")) return;
    const refreshing = this.couponsState === "ready";
    if (!refreshing) {
      this.couponsState = "loading";
      this.renderCoupons();
    }
    try {
      const result = await sellerApi.request("/api/store/coupons");
      if (
        !Array.isArray(result?.items) ||
        !Array.isArray(result?.moodaItems) ||
        !Array.isArray(result?.archivedItems) ||
        !Array.isArray(result?.archivedMoodaItems)
      ) {
        throw new Error("Invalid coupons response.");
      }
      const snapshot = JSON.stringify(result);
      if (refreshing && snapshot === this.couponsSnapshot) return;
      this.couponsSnapshot = snapshot;
      this.coupons = result.items;
      this.moodaCoupons = result.moodaItems;
      // Deleted, or their last day passed: not shown here; see Back office.
      this.archivedCoupons = result.archivedItems;
      this.archivedMoodaCoupons = result.archivedMoodaItems;
      this.couponsState = "ready";
    } catch (error) {
      showMessage("#coupon-message", error.message || "Could not load coupons.", true);
      // A failed refresh keeps the tables already shown, with the error above them.
      if (refreshing) return;
      this.couponsState = "error";
    }
    this.renderCoupons();
  },

  renderCoupons() {
    if (!this.can("manageCoupons")) return;
    const body = document.querySelector("#coupons-body");
    const moodaBody = document.querySelector("#mooda-coupons-body");
    body.replaceChildren();
    moodaBody.replaceChildren();
    // "Mooda coupons in your store" shows only when Mooda has at least one coupon.
    document.querySelector("#mooda-coupons").hidden =
      this.couponsState !== "ready" || !this.moodaCoupons.length;
    if (this.couponsState !== "ready") {
      const text = this.couponsState === "error" ? "Could not load coupons." : "Loading coupons...";
      emptyRow(body, 6, text);
      return;
    }

    this.coupons.forEach((coupon) => {
      const row = body.insertRow();
      codeCell(row, coupon.code);
      linesCell(row, [couponDiscountText(coupon)]);
      rulesCell(row, coupon);
      linesCell(row, [
        usesLine(coupon),
        coupon.discountGivenIqd ? `${formatIqd(coupon.discountGivenIqd)} off` : ""
      ]);
      statusCell(row, statusText(coupon), statusText(coupon) === "Working");

      const actions = document.createElement("div");
      actions.className = "account-actions";
      row.insertCell().append(actions);
      const addButton = (text, onClick, extraClass = "") => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = `table-action ${extraClass}`.trim();
        button.textContent = text;
        button.setAttribute("aria-label", `${text} ${coupon.code}`);
        button.addEventListener("click", () => onClick(button));
        actions.append(button);
      };
      addButton("Edit", () => this.openCouponForm(coupon));
      addButton(coupon.paused ? "Resume" : "Pause", (button) =>
        this.setCouponPaused(coupon, !coupon.paused, button)
      );
      addButton("Delete", (button) => this.deleteCoupon(coupon, button), "account-delete");
    });
    if (!this.coupons.length) emptyRow(body, 6, "No coupons yet.");

    this.moodaCoupons.forEach((coupon) => {
      const row = moodaBody.insertRow();
      codeCell(row, coupon.code);
      linesCell(row, [couponDiscountText(coupon)]);
      rulesCell(row, coupon);
      row.insertCell().textContent = whoPays[coupon.storeSharePercent] ?? "—";
      linesCell(row, [
        usesLine(coupon),
        coupon.discountGivenIqd ? `${formatIqd(coupon.discountGivenIqd)} off` : "",
        coupon.storePaidIqd ? `you paid ${formatIqd(coupon.storePaidIqd)}` : ""
      ]);
      statusCell(row, statusText(coupon), statusText(coupon) === "Working");
    });
  },

  // A new coupon, or `coupon` to change it (its code stays).
  openCouponForm(coupon = null) {
    const form = document.querySelector("#coupon-form");
    form.reset();
    this.editingCouponId = coupon?.id ?? null;
    document.querySelector("#coupon-form-title").textContent = coupon
      ? `Change ${coupon.code}`
      : "New coupon";
    const field = (name) => form.elements.namedItem(name);
    field("code").disabled = Boolean(coupon);
    // Only a new coupon can be announced.
    document.querySelector("#coupon-notify-field").hidden = Boolean(coupon);
    if (coupon) {
      field("code").value = coupon.code;
      field("kind").value = coupon.kind;
      field("value").value = coupon.value;
      field("maxDiscountIqd").value = coupon.maxDiscountIqd ?? "";
      field("minOrderIqd").value = coupon.minOrderIqd || "";
      field("startsOn").value = coupon.startsOn ?? "";
      field("endsOn").value = coupon.endsOn ?? "";
      field("maxUses").value = coupon.maxUses ?? "";
      field("maxUsesPerCustomer").value = coupon.maxUsesPerCustomer ?? "";
    }
    this.renderCouponKind();
    showMessage("#coupon-form-message", "");
    form.hidden = false;
    document.querySelector("#show-coupon-form").hidden = true;
    field(coupon ? "value" : "code").focus();
  },

  closeCouponForm() {
    document.querySelector("#coupon-form").hidden = true;
    document.querySelector("#show-coupon-form").hidden = false;
    this.editingCouponId = null;
  },

  // "At most" only means something for a percent coupon.
  renderCouponKind() {
    const form = document.querySelector("#coupon-form");
    const percent = form.elements.namedItem("kind").value === "percent";
    document.querySelector("#coupon-max-field").hidden = !percent;
    const value = form.elements.namedItem("value");
    value.max = percent ? "100" : "";
    document.querySelector("#coupon-value-label").textContent = percent
      ? "Percent off (1 to 100)"
      : "IQD off";
  },

  async saveCoupon(form) {
    if (!this.can("manageCoupons")) return;
    const data = new FormData(form);
    const number = (name) => {
      const text = String(data.get(name) ?? "").trim();
      return text === "" ? null : Number(text);
    };
    const day = (name) => String(data.get(name) ?? "") || null;
    const editing = this.coupons.find((coupon) => coupon.id === this.editingCouponId);
    const fields = {
      kind: String(data.get("kind")),
      value: number("value"),
      maxDiscountIqd: data.get("kind") === "percent" ? number("maxDiscountIqd") : null,
      minOrderIqd: number("minOrderIqd") ?? 0,
      startsOn: day("startsOn"),
      endsOn: day("endsOn"),
      maxUses: number("maxUses"),
      maxUsesPerCustomer: number("maxUsesPerCustomer"),
      paused: editing?.paused ?? false
    };

    const code = String(data.get("code") ?? "")
      .trim()
      .toUpperCase();
    const wholeOrEmpty = (value, smallest) =>
      value === null || (Number.isInteger(value) && value >= smallest);
    let problem = "";
    if (!editing && !/^[A-Z0-9_-]{3,30}$/.test(code)) {
      problem = "A code is 3 to 30 English letters, digits, - or _, such as SUMMER10.";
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
    }
    if (problem) return showMessage("#coupon-form-message", problem, true);

    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    try {
      if (editing) {
        await sellerApi.request(`/api/store/coupons/${encodeURIComponent(editing.id)}`, {
          method: "PUT",
          body: fields
        });
      } else {
        await sellerApi.request("/api/store/coupons", {
          method: "POST",
          body: { code, ...fields, notifySaved: data.get("notifySaved") === "on" }
        });
      }
      this.closeCouponForm();
      await this.loadCoupons();
      showMessage(
        "#coupon-message",
        editing ? `${editing.code} saved.` : `${code} is ready to use in the Mooda app.`
      );
    } catch (error) {
      showMessage("#coupon-form-message", error.message || "Could not save the coupon.", true);
    } finally {
      button.disabled = false;
    }
  },

  async setCouponPaused(coupon, paused, button) {
    if (!this.can("manageCoupons")) return;
    button.disabled = true;
    try {
      await sellerApi.request(`/api/store/coupons/${encodeURIComponent(coupon.id)}`, {
        method: "PUT",
        body: { ...couponFields(coupon), paused }
      });
      await this.loadCoupons();
      showMessage(
        "#coupon-message",
        paused ? `${coupon.code} is paused.` : `${coupon.code} works again.`
      );
    } catch (error) {
      button.disabled = false;
      showMessage("#coupon-message", error.message || "Could not change the coupon.", true);
    }
  },

  async deleteCoupon(coupon, button) {
    if (!this.can("manageCoupons")) return;
    if (
      !window.confirm(
        `Delete ${coupon.code}? It stops working at once. Orders that used it keep their discount.`
      )
    )
      return;
    button.disabled = true;
    try {
      await sellerApi.request(`/api/store/coupons/${encodeURIComponent(coupon.id)}`, {
        method: "DELETE",
        responseType: "none"
      });
      if (this.editingCouponId === coupon.id) this.closeCouponForm();
      await this.loadCoupons();
      showMessage("#coupon-message", `${coupon.code} was deleted.`);
    } catch (error) {
      button.disabled = false;
      showMessage("#coupon-message", error.message || "Could not delete the coupon.", true);
    }
  }
};

export function bindCoupons(portal) {
  document.querySelector("#show-coupon-form").addEventListener("click", () => {
    portal.openCouponForm();
  });
  document.querySelector("#cancel-coupon-form").addEventListener("click", () => {
    portal.closeCouponForm();
  });
  document
    .querySelector("#coupon-form")
    .elements.namedItem("kind")
    .addEventListener("change", () => portal.renderCouponKind());
  document.querySelector("#coupon-form").addEventListener("submit", (event) => {
    event.preventDefault();
    portal.saveCoupon(event.currentTarget);
  });
  // Coupons are on the Discounts page, for Owners and Admins.
  document.querySelector("#coupon-section").hidden = !portal.can("manageCoupons");
  document
    .querySelector('[data-page="discounts"]')
    .addEventListener("click", () => portal.loadCoupons());
}