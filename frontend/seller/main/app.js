import { SellerReceiptView } from "./seller-receipt-view.js";
import { buildSettlementReport, reportPeriod } from "./settlement-report-exporter.js";
const money = new Intl.NumberFormat("en-US");
const statusOptions = ["New", "Confirmed", "With courier", "Delivered", "Cancelled"];
const settlementStatuses = new Set(["Confirmed", "With courier", "Delivered"]);
const storageKey = "wasl-seller-demo-back-office-v1";
const sessionKey = "wasl-seller-demo-session-v1";
const apiBaseUrl = "https://waslapi-production.up.railway.app";
const cloudTokenKey = "wasl-store-api-token-v1";

async function cloudProductRequest(path, { method = "GET", body } = {}) {
  const token = sessionStorage.getItem(cloudTokenKey);
  if (!token) throw new Error("Sign in again.");

  const response = await fetch(`${apiBaseUrl}${path}`, {
    method,
    headers: {
      Authorization: `Bearer ${token}`,
      ...(body === undefined ? {} : { "Content-Type": "application/json" })
    },
    body: body === undefined ? undefined : JSON.stringify(body)
  });

  const result = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(
      typeof result?.detail === "string"
        ? result.detail
        : `Product request failed (${response.status}).`
    );
  }
  return result;
}


async function cloudProductPhotoRequest(productId, { method = "GET", file } = {}) {
  const token = sessionStorage.getItem(cloudTokenKey);
  if (!token) throw new Error("Sign in again.");

  const response = await fetch(
    `${apiBaseUrl}/api/store/products/${encodeURIComponent(productId)}/photo`,
    {
      method,
      headers: {
        Authorization: `Bearer ${token}`,
        ...(file ? { "Content-Type": file.type } : {})
      },
      body: file
    }
  );

  if (!response.ok) {
    const result = await response.json().catch(() => null);
    throw new Error(
      typeof result?.detail === "string"
        ? result.detail
        : `Product photo request failed (${response.status}).`
    );
  }

  return method === "GET" ? response.blob() : null;
}

const accountRoles = ["Owner", "Admin", "Seller", "Accountant"];
const demoOwnerEmail = "owner@demo.test";
const dayInMilliseconds = 24 * 60 * 60 * 1000;
const allPages = ["overview", "orders", "products", "settlements", "back-office", "accounts", "profile", "settings"];
const roleAccess = {
  Owner: { pages: allPages, orderWrite: true, productWrite: true, productDelete: true, settlementWrite: true, accountManage: true, editStore: true, viewSettlements: true },
  Admin: { pages: allPages, orderWrite: true, productWrite: true, productDelete: true, settlementWrite: true, accountManage: false, editStore: true, viewSettlements: true },
  Seller: { pages: ["overview", "orders", "products", "back-office", "profile"], orderWrite: true, productWrite: true, productDelete: false, settlementWrite: false, accountManage: false, editStore: false, viewSettlements: false },
  Accountant: { pages: ["overview", "orders", "products", "settlements", "back-office", "profile"], orderWrite: false, productWrite: false, productDelete: false, settlementWrite: true, accountManage: false, editStore: false, viewSettlements: true }
};
const unknownRoleAccess = { pages: ["profile"] };

async function demoPasswordHash(salt, password) {
  const data = new TextEncoder().encode(`${salt}:${password}`);
  const digest = await crypto.subtle.digest("SHA-256", data);
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

function inLast24Hours(value) {
  const age = Date.now() - new Date(value).getTime();
  return age >= 0 && age < dayInMilliseconds;
}

function formatIqd(value) {
  return `${money.format(value)} IQD`;
}

function paymentMismatchText(order, receivedIqd, receiptCount) {
  const difference = order.productValueIqd - receivedIqd;
  const where = receiptCount > 1 ? ` in ${receiptCount} receipts` : "";
  const gap = difference > 0
    ? `${formatIqd(difference)} still due`
    : `${formatIqd(-difference)} more than the order value`;
  return `${order.reference}: received ${formatIqd(receivedIqd)}${where}, ` +
    `but the order value is ${formatIqd(order.productValueIqd)} (${gap}).`;
}

function localDate(value) {
  const date = new Date(value);
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function showMessage(selector, message, error = false) {
  const element = document.querySelector(selector);
  element.textContent = message;
  element.classList.toggle("error", error);
}

class SellerNavigation {
  constructor() {
    this.buttons = [...document.querySelectorAll(".nav-button")];
    this.pages = [...document.querySelectorAll("[data-view]")];
  }

  start(allowedPages) {
    this.allowedPages = new Set(allowedPages);
    this.buttons.forEach((button) => {
      button.hidden = !this.allowedPages.has(button.dataset.page);
      button.addEventListener("click", () => this.showPage(button.dataset.page));
    });
    this.showPage(this.allowedPages.has("overview") ? "overview" : allowedPages[0]);
  }

  showPage(pageName) {
    if (!this.allowedPages.has(pageName)) return;
    this.buttons.forEach((button) => {
      const active = button.dataset.page === pageName;
      button.classList.toggle("is-active", active);
      if (active) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    });
    this.pages.forEach((page) => {
      page.hidden = page.dataset.view !== pageName;
    });
  }
}

class SellerDemoPortal {
  constructor(navigation) {
    this.navigation = navigation;
    this.store = { name: "Demo Store", deliveryFeeIqd: 5000, photoUrl: null };
    this.account = {
      name: "Demo Owner",
      email: "owner@demo.test",
      role: "Owner",
      createdAt: "2026-10-14",
      blocked: false
    };
    this.accounts = [this.account];
    this.products = [
      { id: "ear-001", name: "Wireless Earbuds", sku: "EAR-001", priceIqd: 35000, stock: 18, description: "Compact wireless earbuds with a charging case.", imageUrl: null },
      { id: "std-002", name: "Phone Stand", sku: "STD-002", priceIqd: 20000, stock: 26, description: "Adjustable desk stand for phones.", imageUrl: null },
      { id: "chg-003", name: "USB-C Charger", sku: "CHG-003", priceIqd: 30000, stock: 14, description: "Fast USB-C wall charger.", imageUrl: null },
      { id: "cas-004", name: "Phone Case", sku: "CAS-004", priceIqd: 15000, stock: 32, description: "Protective phone case.", imageUrl: null },
      { id: "pwb-005", name: "Power Bank", sku: "PWB-005", priceIqd: 45000, stock: 9, description: "Portable power bank for daily use.", imageUrl: null }
    ];
    this.orders = [
      { reference: "W-1001", customer: "Ali", phone: "07700000001", address: "Baghdad", productId: "ear-001", quantity: 2, productValueIqd: 70000, deliveryFeeIqd: 5000, status: "New", createdAt: "2026-10-16T09:30:00+03:00" },
      { reference: "W-1002", customer: "Sara", phone: "07700000002", address: "Baghdad", productId: "std-002", quantity: 1, productValueIqd: 20000, deliveryFeeIqd: 5000, status: "With courier", createdAt: "2026-10-16T10:45:00+03:00" },
      { reference: "W-1003", customer: "Omar", phone: "07700000003", address: "Basra", productId: "chg-003", quantity: 1, productValueIqd: 30000, deliveryFeeIqd: 5000, status: "Delivered", createdAt: "2026-10-15T14:00:00+03:00" },
      { reference: "W-1004", customer: "Huda", phone: "07700000004", address: "Najaf", productId: "cas-004", quantity: 3, productValueIqd: 45000, deliveryFeeIqd: 5000, status: "Confirmed", createdAt: "2026-10-15T11:00:00+03:00" },
      { reference: "W-1005", customer: "Mustafa", phone: "07700000005", address: "Erbil", productId: "pwb-005", quantity: 1, productValueIqd: 45000, deliveryFeeIqd: 5000, status: "Delivered", createdAt: "2026-10-14T16:00:00+03:00" }
    ];
    this.receipts = [];
    this.backOfficeView = null;
    this.editingProductId = null;
this.cloudProfile = window.waslCloudProfile ?? null;
if (this.cloudProfile) {
  this.store = {
    name: this.cloudProfile.storeName,
    deliveryFeeIqd: null,
    photoUrl: null
  };
  this.account = {
    name: this.cloudProfile.accountName,
    email: this.cloudProfile.email,
    role: this.cloudProfile.role,
    createdAt: this.cloudProfile.createdAt ?? "",
    blocked: false
  };
  this.accounts = [this.account];
  this.products = [];
  this.orders = [];
  this.receipts = [];
  this.settlementOrders = [];
  this.nextSettlementOrdersOffset = null;
  this.cloudSettlementOrdersState = "loading";
  this.cloudReceiptsState = "loading";
  this.cloudOverview = null;
  this.cloudOverviewState = "loading";
  this.cloudOverviewError = "";
  this.cloudAccountsState = "loading";
  this.backOfficeOrders = [];
  this.nextBackOfficeOrdersOffset = null;
  this.backOfficeOrdersState = null;
} else {
  this.load();
}  }

  get permissions() {
    if (this.cloudProfile) {
      return {
                pages: [
          "overview",
          "profile",
          "orders",
          "products",
          ...(["Owner", "Admin", "Accountant"].includes(this.account.role) ? ["settlements"] : []),
          "back-office",
          ...(["Owner", "Admin"].includes(this.account.role) ? ["accounts", "settings"] : [])
        ],
        orderWrite: ["Owner", "Admin", "Seller"].includes(this.account.role),
        productWrite: ["Owner", "Admin", "Seller"].includes(this.account.role),
        productDelete: ["Owner", "Admin"].includes(this.account.role),
        editStore: ["Owner", "Admin"].includes(this.account.role),
        settlementWrite: ["Owner", "Admin", "Accountant"].includes(this.account.role),
        viewSettlements: ["Owner", "Admin", "Accountant"].includes(this.account.role),
        passwordReset: ["Owner", "Admin"].includes(this.account.role)
      };
    }

    return roleAccess[this.account.role] ?? unknownRoleAccess;
  }

  can(action) {
    return Boolean(this.permissions[action]);
  }

  load() {
    try {
      const saved = JSON.parse(localStorage.getItem(storageKey));
      if (!saved || !Array.isArray(saved.products) || !Array.isArray(saved.orders) || !Array.isArray(saved.receipts)) return;
      this.products = saved.products.map((product) => ({ ...product, imageUrl: product.imageUrl?.startsWith("blob:") ? null : product.imageUrl }));
      this.orders = saved.orders;
      this.receipts = saved.receipts;
      if (saved.store) this.store = { ...this.store, ...saved.store, photoUrl: null };
      if (Array.isArray(saved.accounts) && saved.accounts.length) this.accounts = saved.accounts;
      const demoOwner = this.accounts.find((account) => account.email === demoOwnerEmail);
      if (demoOwner) {
        demoOwner.role = "Owner";
        demoOwner.blocked = false;
      } else {
        this.accounts.unshift(this.account);
      }
      const signedInEmail = sessionStorage.getItem(sessionKey)?.toLowerCase();
      this.account = this.accounts.find((account) => account.email.toLowerCase() === signedInEmail) ?? this.accounts[0];
      this.receipts.forEach((receipt) => {
        if (!receipt.reference) receipt.reference = this.nextReference("SET", this.receipts);
      });
    } catch {
      // The page still works for this session if browser storage is unavailable.
    }
  }

  save() {
    try {
      localStorage.setItem(storageKey, JSON.stringify({
        store: { ...this.store, photoUrl: null },
        products: this.products.map((product) => ({ ...product, imageUrl: product.imageUrl?.startsWith("blob:") ? null : product.imageUrl })),
        orders: this.orders,
        receipts: this.receipts,
        accounts: this.accounts
      }));
      return true;
    } catch {
      document.querySelector("#back-office-storage-message").textContent = "Browser storage is unavailable. Changes will disappear when this page closes.";
      return false;
    }
  }

  nextReference(prefix, entries) {
    const pattern = new RegExp(`^${prefix}-(\\d+)$`);
    const highest = entries.reduce((max, entry) => {
      const number = Number(pattern.exec(entry.reference)?.[1] ?? 0);
      return Math.max(max, number);
    }, 1000);
    return `${prefix}-${highest + 1}`;
  }

  product(id) {
    return this.products.find((item) => item.id === id);
  }

  order(reference) {
    return this.orders.find((item) => item.reference === reference);
  }

  addImage(container, url, fallback) {
    if (url) {
      const image = document.createElement("img");
      image.src = url;
      image.alt = "";
      container.append(image);
    } else {
      container.textContent = fallback;
    }
  }

  renderHeaderAndProfile() {
    document.querySelector("#header-store-name").textContent = this.store.name;
    document.querySelector("#header-workspace-role").textContent = `${this.account.name} · ${this.account.role}`;
    document.querySelector("#profile-store-name").textContent = this.store.name;
    document.querySelector("#profile-name").textContent = this.account.name;
    document.querySelector("#profile-email").textContent = this.account.email;
    document.querySelector("#profile-role").textContent = this.account.role;
    document.querySelector("#profile-created").textContent = this.account.createdAt;
    document.querySelector("#profile-created").dateTime = this.account.createdAt;
    document.querySelector(".photo-card").hidden = !this.can("editStore");

    const initials = this.store.name.split(/\s+/).slice(0, 2).map((word) => word[0]?.toUpperCase() ?? "").join("");
    document.querySelector(".store-initials").textContent = initials;
    document.querySelector("#profile-photo-initials").textContent = initials;
    for (const selector of ["#header-store-photo", "#profile-store-photo"]) {
      const image = document.querySelector(selector);
      image.hidden = !this.store.photoUrl;
      if (this.store.photoUrl) image.src = this.store.photoUrl;
    }
    document.querySelector(".store-initials").hidden = Boolean(this.store.photoUrl);
    document.querySelector("#profile-photo-initials").hidden = Boolean(this.store.photoUrl);
  }

  async loadCloudPhoto() {
    if (!this.cloudProfile) return;

    try {
      const response = await fetch(`${apiBaseUrl}/api/store/photo`, {
        headers: {
          Authorization: `Bearer ${sessionStorage.getItem(cloudTokenKey)}`
        }
      });

      if (response.status === 404) return;
      if (!response.ok) throw new Error("Could not load store photo.");

      const photo = await response.blob();
      if (this.store.photoUrl?.startsWith("blob:")) {
        URL.revokeObjectURL(this.store.photoUrl);
      }
      this.store.photoUrl = URL.createObjectURL(photo);
      this.renderHeaderAndProfile();
    } catch {
      showMessage("#photo-message", "Could not load the store photo.", true);
    }
  }


    async loadCloudSettings() {
    if (!this.cloudProfile) return;

    try {
      const settings = await cloudProductRequest("/api/store/settings");
      this.store.name = settings.storeName;
      this.store.deliveryFeeIqd = settings.deliveryFeeIqd;

      const form = document.querySelector("#settings-form");
      form.elements.namedItem("storeName").value = settings.storeName;
      form.elements.namedItem("deliveryFeeIqd").value =
        settings.deliveryFeeIqd ?? "";

      this.renderHeaderAndProfile();
      this.renderOrderPricePreview();

      document.querySelector("#settlement-fee").textContent =
        settings.deliveryFeeIqd == null
          ? "Unavailable"
          : formatIqd(settings.deliveryFeeIqd);

    } catch (error) {
      if (this.can("editStore")) {
        showMessage(
          "#settings-message",
          error.message || "Could not load store settings.",
          true
        );
      }
    }
  }

    async loadCloudProducts() {
    if (!this.cloudProfile) return;

    try {
      const products = await cloudProductRequest("/api/store/products");
      if (!Array.isArray(products)) throw new Error("Invalid products response.");

      for (const oldProduct of this.products) {
        if (oldProduct.imageUrl?.startsWith("blob:")) {
          URL.revokeObjectURL(oldProduct.imageUrl);
        }
      }

      this.products = products;
      this.renderProducts();
      this.renderBackOffice();
      this.renderOrderFilterOptions();
      this.renderOrderChoices();
      this.renderOrders();
      this.renderCloudOverview();


      const withPhotos = products.filter(
        (product) => product.hasPhoto && !product.deletedAt
      );
      for (let index = 0; index < withPhotos.length; index += 4) {
        await Promise.all(
          withPhotos.slice(index, index + 4).map(async (product) => {
            try {
              const photo = await cloudProductPhotoRequest(product.id);
              product.imageUrl = URL.createObjectURL(photo);
            } catch {
              // Keep the product initials if its photo cannot be loaded.
            }
          })
        );
        this.renderProducts();
        this.renderCloudOverview();
      }
    } catch (error) {
      document.querySelector("#products-grid").textContent =
        error.message || "Could not load products.";
    }
  }

        async loadCloudOrders({ append = false } = {}) {
    if (!this.cloudProfile) return;

    const offset = append ? this.nextOrdersOffset : 0;
    if (offset == null) return;

    const params = new URLSearchParams({ offset: String(offset), period: "recent" });
    const status = document.querySelector("#orders-status-filter").value;
    const productId = document.querySelector("#orders-product-filter").value;
    if (status) params.set("status", status);
    if (productId) params.set("productId", productId);

    const requestId = (this.ordersRequestId ?? 0) + 1;
    this.ordersRequestId = requestId;
    this.ordersLoading = true;
    this.ordersLoadError = "";

    if (!append) {
      this.orders = [];
      this.nextOrdersOffset = null;
      const body = document.querySelector("#orders-body");
      body.replaceChildren();
      this.emptyRow(body, 6, "Loading orders...");
      document.querySelector("#load-more-orders").hidden = true;
    }

    showMessage(
      "#orders-list-message",
      append ? "Loading next 40 orders..." : "Loading orders..."
    );

    try {
      const page = await cloudProductRequest(`/api/store/orders?${params}`);
      if (requestId !== this.ordersRequestId) return;
      if (
        !Array.isArray(page?.items) ||
        (page.nextOffset !== null && !Number.isInteger(page.nextOffset))
      ) {
        throw new Error("Invalid orders response.");
      }

      this.orders = append
        ? [...this.orders, ...page.items]
        : page.items;
      this.nextOrdersOffset = page.nextOffset;
      this.ordersLoading = false;
      showMessage("#orders-list-message", "");
      this.renderOrderFilterOptions();
      this.renderOrders();
    } catch (error) {
      if (requestId !== this.ordersRequestId) return;
      this.ordersLoading = false;
      this.ordersLoadError = error.message || "Could not load orders.";
      showMessage("#orders-list-message", this.ordersLoadError, true);
      if (!append) {
        const body = document.querySelector("#orders-body");
        body.replaceChildren();
        this.emptyRow(body, 6, this.ordersLoadError);
      }
    }
  }

    async loadCloudSettlementOrders({ append = false } = {}) {
    if (!this.cloudProfile) return;

    const offset = append ? this.nextSettlementOrdersOffset : 0;
    if (offset == null) return;

    if (!append) {
  this.activeSettlementOrderSearch =
    document.querySelector("#settlement-order-search").value.trim();
}
const search = this.activeSettlementOrderSearch ?? "";
    const params = new URLSearchParams({
      offset: String(offset),
      search
    });

    const requestId = (this.settlementOrderRequestId ?? 0) + 1;
    this.settlementOrderRequestId = requestId;
    if (!append) this.cloudSettlementOrdersState = "loading";

    if (!append) {
      this.settlementOrders = [];
      this.nextSettlementOrdersOffset = null;
      this.renderOrderChoices();
      this.renderSettlements();
      document.querySelector("#load-more-settlement-orders").hidden = true;
    }

    showMessage("#settlement-order-message", "Loading eligible orders...");

    try {
      const page = await cloudProductRequest(
        `/api/store/settlement-orders?${params}`
      );
      if (requestId !== this.settlementOrderRequestId) return;

      if (
        !Array.isArray(page?.items) ||
        !(page.nextOffset === null || Number.isInteger(page.nextOffset))
      ) {
        throw new Error("Invalid settlement orders response.");
      }

      this.settlementOrders = append
        ? [...this.settlementOrders, ...page.items]
        : page.items;
      this.nextSettlementOrdersOffset = page.nextOffset;
      this.cloudSettlementOrdersState = "ready";
      this.renderOrderChoices();
      this.renderSettlements();


      document.querySelector("#load-more-settlement-orders").hidden =
        this.nextSettlementOrdersOffset == null;
      showMessage(
        "#settlement-order-message",
        this.settlementOrders.length ? "" : "No eligible orders found."
      );
    } catch (error) {
      if (requestId !== this.settlementOrderRequestId) return;
      if (!append) this.cloudSettlementOrdersState = "error";
      this.renderSettlements();
      showMessage(
        "#settlement-order-message",
        error.message || "Could not load eligible orders.",
        true
      );
    }
  }

    async fetchCloudReceipts(start, end) {
    const receipts = [];
    let offset = 0;

    while (true) {
      const params = new URLSearchParams({
        offset: String(offset),
        start: start.toISOString(),
        end: end.toISOString()
      });
      const page = await cloudProductRequest(`/api/store/receipts?${params}`);

      if (!Array.isArray(page?.items)) {
        throw new Error("Invalid receipts response.");
      }
      receipts.push(...page.items);

      if (page.nextOffset === null) return receipts;
      if (
        !Number.isInteger(page.nextOffset) ||
        page.nextOffset <= offset ||
        page.items.length === 0
      ) {
        throw new Error("Invalid receipts pagination.");
      }
      offset = page.nextOffset;
    }
  }


  async loadCloudRecentReceipts() {
    if (!this.cloudProfile || !this.can("viewSettlements")) return;

    const end = new Date();
    const start = new Date(end.getTime() - dayInMilliseconds);
    const requestId = (this.recentReceiptsRequestId ?? 0) + 1;
    this.recentReceiptsRequestId = requestId;
    this.cloudReceiptsState = "loading";
    this.renderSettlements();

    document.querySelector("#receipt-total").textContent = "Loading...";
    showMessage("#receipt-message", "Loading recent receipts...");

    try {
      const receipts = await this.fetchCloudReceipts(start, end);
      if (requestId !== this.recentReceiptsRequestId) return;

      this.receipts = receipts;
      this.cloudReceiptsState = "ready";
      this.renderSettlements();
      showMessage("#receipt-message", "");
      return true;
    } catch (error) {
      if (requestId !== this.recentReceiptsRequestId) return;

      this.receipts = [];
      this.cloudReceiptsState = "error";
      document.querySelector("#receipt-total").textContent = "Unavailable";
      const body = document.querySelector("#receipts-body");
      body.replaceChildren();
      this.emptyRow(body, 8, "Could not load recent receipts.");
      showMessage(
        "#receipt-message",
        error.message || "Could not load recent receipts.",
        true
      );

      return false;
    }
  }

  async loadCloudAccounts() {
    if (!this.cloudProfile || !this.can("passwordReset")) return;
    this.cloudAccountsState = "loading";
    this.renderAccounts();
    try {
      const page = await cloudProductRequest("/api/store/accounts");
      if (!Array.isArray(page?.items)) throw new Error("Invalid accounts response.");
      this.accounts = page.items;
      this.cloudAccountsState = "ready";
    } catch (error) {
      this.cloudAccountsState = "error";
      showMessage("#account-message", error.message || "Could not load accounts.", true);
    }
    this.renderAccounts();
  }

  canResetPassword(account) {
    return this.can("passwordReset") &&
      account.email !== this.account.email &&
      !account.blocked &&
      (account.role !== "Owner" || this.account.role === "Owner");
  }

  renderCloudAccounts() {
    document.querySelector("#account-form").hidden = true;
    document.querySelector('[data-view="accounts"] .page-description').textContent =
      "Owners and Admins can give an account a temporary password. Only an Owner can reset an Owner's password.";

    const body = document.querySelector("#accounts-body");
    body.replaceChildren();
    if (this.cloudAccountsState !== "ready") {
      this.emptyRow(body, 6, this.cloudAccountsState === "error"
        ? "Could not load accounts."
        : "Loading accounts...");
      return;
    }

    this.accounts.forEach((account) => {
      const row = body.insertRow();
      row.insertCell().textContent = account.name;
      row.insertCell().textContent = account.email;
      row.insertCell().textContent = account.role;
      row.insertCell().textContent = account.blocked
        ? "Blocked"
        : account.passwordResetRequired ? "Must set a new password" : "Active";
      row.insertCell().textContent = account.createdAt
        ? new Date(account.createdAt).toLocaleDateString("en-GB")
        : "—";
      const actions = row.insertCell();
      if (!this.canResetPassword(account)) {
        actions.textContent = "—";
        return;
      }
      const resetButton = document.createElement("button");
      resetButton.type = "button";
      resetButton.className = "table-action";
      resetButton.textContent = "Reset password";
      resetButton.setAttribute("aria-label", `Reset password for ${account.name}`);
      resetButton.addEventListener("click", () => this.resetAccountPassword(account, resetButton));
      actions.append(resetButton);
    });
  }

  async resetAccountPassword(account, button) {
    if (!this.canResetPassword(account)) return;
    if (!window.confirm(`Give ${account.name} a new temporary password? They will be signed out and must choose a new password when they sign in.`)) return;

    button.disabled = true;
    showMessage("#account-message", "Creating a temporary password...");
    try {
      const result = await cloudProductRequest(
        `/api/store/accounts/${encodeURIComponent(account.email)}/temporary-password`,
        { method: "POST" }
      );
      if (typeof result?.temporaryPassword !== "string") {
        throw new Error("Invalid password response.");
      }
      await this.loadCloudAccounts();
      showMessage(
        "#account-message",
        `Temporary password for ${account.email}: ${result.temporaryPassword} — ` +
        `give it to them privately. It works for ${result.expiresInHours} hours, ` +
        "and they must choose a new password when they sign in."
      );
    } catch (error) {
      button.disabled = false;
      showMessage("#account-message", error.message || "Could not reset the password.", true);
    }
  }

  renderAccounts() {
    if (!this.permissions.pages.includes("accounts")) return;
    if (this.cloudProfile) {
      this.renderCloudAccounts();
      return;
    }
    const canManage = this.can("accountManage");
    document.querySelector("#account-form").hidden = !canManage;

    const body = document.querySelector("#accounts-body");
    body.replaceChildren();
    this.accounts.forEach((account) => {
      const row = body.insertRow();
      row.insertCell().textContent = account.name;
      row.insertCell().textContent = account.email;
      const select = document.createElement("select");
      select.setAttribute("aria-label", `Role for ${account.name}`);
      accountRoles.forEach((role) => select.add(new Option(role, role)));
      select.value = account.role;
      select.disabled = !canManage || account.email === this.account.email || account.email === demoOwnerEmail;
      select.addEventListener("change", () => this.changeAccountRole(account, select.value));
      row.insertCell().append(select);
      row.insertCell().textContent = account.blocked ? "Blocked" : "Active";
      row.insertCell().textContent = new Date(account.createdAt).toLocaleDateString("en-GB");
      const actions = row.insertCell();
      if (!canManage || account.email === this.account.email || account.email === demoOwnerEmail) {
        actions.textContent = "—";
        return;
      }
      const blockButton = document.createElement("button");
      blockButton.type = "button";
      blockButton.className = "table-action";
      blockButton.textContent = account.blocked ? "Unblock" : "Block";
      blockButton.addEventListener("click", () => this.setAccountBlocked(account, !account.blocked));
      const deleteButton = document.createElement("button");
      deleteButton.type = "button";
      deleteButton.className = "table-action account-delete";
      deleteButton.textContent = "Delete";
      deleteButton.addEventListener("click", () => this.deleteAccount(account));
      const actionList = document.createElement("div");
      actionList.className = "account-actions";
      actionList.append(blockButton, deleteButton);
      actions.append(actionList);
    });
  }

    async loadCloudOverview() {
    if (!this.cloudProfile) return;

    const requestId = (this.overviewRequestId ?? 0) + 1;
    this.overviewRequestId = requestId;
    this.cloudOverview = null;
    this.cloudOverviewState = "loading";
    this.cloudOverviewError = "";
    this.renderCloudOverview();

    try {
      const overview = await cloudProductRequest("/api/store/overview");
      if (
        !Number.isInteger(overview?.ordersToday) ||
        !Number.isInteger(overview?.activeProducts) ||
        !Array.isArray(overview?.topProducts) ||
        !Array.isArray(overview?.needsReview) ||
        !Array.isArray(overview?.receiptMismatches) ||
        (this.can("viewSettlements") &&
          !Number.isInteger(overview?.receiptsTodayIqd))
      ) {
        throw new Error("Invalid overview response.");
      }

      if (requestId !== this.overviewRequestId) return;
      this.cloudOverview = overview;
      this.cloudOverviewState = "ready";
    } catch (error) {
      if (requestId !== this.overviewRequestId) return;
      this.cloudOverviewState = "error";
      this.cloudOverviewError = error.message || "Could not load overview.";
    }

    this.renderCloudOverview();
  }

    renderCloudOverview() {
    if (!this.cloudProfile) return;

    const status = document.querySelector("#overview-status");
    status.hidden = this.cloudOverviewState === "ready";
    status.textContent = this.cloudOverviewState === "loading"
      ? "Loading overview..."
      : this.cloudOverviewError || "Could not load overview.";
    status.classList.toggle("error", this.cloudOverviewState === "error");

    document.querySelector('[data-view="overview"] .page-description').textContent =
      "Today uses Baghdad time. Store records come from Railway.";

    const showReceipts = this.can("viewSettlements");
    document.querySelector("#overview-receipts-card").hidden = !showReceipts;
    document.querySelector("#overview-metrics").classList.toggle(
      "without-receipts",
      !showReceipts
    );

    const overview = this.cloudOverview;
    document.querySelector("#orders-today").textContent =
      overview?.ordersToday ?? "—";
    document.querySelector("#products-count").textContent =
      overview?.activeProducts ?? "—";

    if (showReceipts) {
      document.querySelector("#receipts-today").textContent =
        overview ? formatIqd(overview.receiptsTodayIqd) : "—";
    }

    const trendList = document.querySelector("#top-products-list");
    trendList.replaceChildren();

    if (!overview?.topProducts.length) {
      const item = document.createElement("li");
      item.textContent = overview
        ? "No products purchased yet."
        : "Overview unavailable.";
      trendList.append(item);
    }

    overview?.topProducts.forEach((entry, index) => {
      const item = document.createElement("li");

      const rank = document.createElement("span");
      rank.className = "trend-rank";
      rank.textContent = String(index + 1);

      const picture = document.createElement("span");
      picture.className = "trend-image";
      const product = this.product(entry.productId);
      this.addImage(
        picture,
        product?.imageUrl,
        (entry.name || "Product")[0].toUpperCase()
      );

      const name = document.createElement("span");
      name.className = "trend-name";
      name.textContent = entry.name || entry.productId || "Product";

      const purchased = document.createElement("span");
      purchased.className = "trend-count";
      purchased.textContent = `${entry.quantitySold} sold`;

      item.append(rank, picture, name, purchased);
      trendList.append(item);
    });

    const reviewList = document.querySelector("#review-list");
    reviewList.replaceChildren();

    if (
      !overview ||
      (!overview.needsReview.length && !overview.receiptMismatches.length)
    ) {
      const item = document.createElement("li");
      item.textContent = overview
        ? "Nothing needs review right now."
        : "Overview unavailable.";
      reviewList.append(item);
    }

    overview?.needsReview.forEach((reference) => {
      const item = document.createElement("li");
      const label = document.createElement("span");
      label.textContent = `${reference}: new order awaiting confirmation.`;

      const button = document.createElement("button");
      button.type = "button";
      button.textContent = "Open";
      button.addEventListener("click", () => {
        document.querySelector("#orders-status-filter").value = "New";
        document.querySelector("#orders-product-filter").value = "";
        this.navigation.showPage("orders");
        this.loadCloudOrders();
      });

      item.append(label, button);
      reviewList.append(item);
    });

        overview?.receiptMismatches.forEach(({ receipt, order, receivedIqd, receiptCount }) => {
      const item = document.createElement("li");
      const label = document.createElement("span");
      label.textContent = paymentMismatchText(
        order, receivedIqd ?? receipt.amountIqd, receiptCount ?? 1
      );

      const button = document.createElement("button");
      button.type = "button";
      button.textContent = (receiptCount ?? 1) > 1 ? "View latest receipt" : "View receipt";
      button.addEventListener("click", () => {
        this.navigation.showPage("settlements");
        receiptView.show(receipt, order);
      });

      item.append(label, button);
      reviewList.append(item);
    });
  }

  renderOverview() {
    const today = localDate(new Date());
    const todaysOrders = this.orders.filter((order) => localDate(order.createdAt) === today);
    const showReceipts = this.can("viewSettlements");
    document.querySelector("#overview-receipts-card").hidden = !showReceipts;
    document.querySelector("#overview-metrics").classList.toggle("without-receipts", !showReceipts);
    document.querySelector("#orders-today").textContent = todaysOrders.length;
    document.querySelector("#products-count").textContent = this.products.filter((product) => !product.deletedAt && product.stock >= 0).length;
    if (showReceipts) {
      const receiptsToday = this.receipts
        .filter((receipt) => localDate(receipt.confirmedAt) === today)
        .reduce((sum, receipt) => sum + receipt.amountIqd, 0);
      document.querySelector("#receipts-today").textContent = formatIqd(receiptsToday);
    }

    const counts = new Map();
    for (const order of this.orders) {
      if (order.status !== "Cancelled") {
        counts.set(order.productId, (counts.get(order.productId) ?? 0) + order.quantity);
      }
    }
    const topFive = [...counts.entries()].sort((a, b) => b[1] - a[1]).slice(0, 5);
    const trendList = document.querySelector("#top-products-list");
    trendList.replaceChildren();
    if (!topFive.length) {
      const item = document.createElement("li");
      item.textContent = "No products purchased yet.";
      trendList.append(item);
    }
    topFive.forEach(([productId, count], index) => {
      const product = this.product(productId);
      if (!product) return;
      const item = document.createElement("li");
      const rank = document.createElement("span");
      rank.className = "trend-rank";
      rank.textContent = String(index + 1);
      const picture = document.createElement("span");
      picture.className = "trend-image";
      this.addImage(picture, product.imageUrl, product.name[0].toUpperCase());
      const name = document.createElement("span");
      name.className = "trend-name";
      name.textContent = product.name;
      const purchased = document.createElement("span");
      purchased.className = "trend-count";
      purchased.textContent = `${count} sold`;
      item.append(rank, picture, name, purchased);
      trendList.append(item);
    });
    this.renderReview();
  }

  renderReview() {
        // Partial payments are allowed, so compare each order's total received.
    const paymentsByOrder = new Map();
    if (this.can("viewSettlements")) {
      this.receipts.forEach((receipt) => {
        const entry = paymentsByOrder.get(receipt.orderRef) ?? { received: 0, count: 0, latest: receipt };
        entry.received += receipt.amountIqd;
        entry.count += 1;
        if (new Date(receipt.confirmedAt) >= new Date(entry.latest.confirmedAt)) entry.latest = receipt;
        paymentsByOrder.set(receipt.orderRef, entry);
      });
    }
    const mismatches = [...paymentsByOrder.entries()]
      .map(([orderRef, entry]) => ({ ...entry, order: this.order(orderRef) }))
      .filter(({ order, received }) => order && received !== order.productValueIqd);

    if (!newOrders.length && !mismatches.length) {
      const item = document.createElement("li");
      item.textContent = "Nothing needs review right now.";
      list.append(item);
      return;
    }

    newOrders.forEach((order) => {
      const item = document.createElement("li");
      const label = document.createElement("span");
      label.textContent =
        `${order.reference}: new order awaiting confirmation.`;

      const button = document.createElement("button");
      button.type = "button";
      button.textContent = "Open";
      button.addEventListener("click", () => this.navigation.showPage("orders"));

      item.append(label, button);
      list.append(item);
    });

        mismatches.forEach(({ order, received, count, latest }) => {
      const item = document.createElement("li");
      const label = document.createElement("span");
      label.textContent = paymentMismatchText(order, received, count);

      const button = document.createElement("button");
      button.type = "button";
      button.textContent = count > 1 ? "View latest receipt" : "View receipt";
      button.addEventListener("click", () => {
        this.navigation.showPage("settlements");
        receiptView.show(latest, order);
      });

      item.append(label, button);
      list.append(item);
    });
  }

  renderOrderFilterOptions() {
  const select = document.querySelector("#orders-product-filter");
  const selectedProduct = select.value;

  select.replaceChildren(new Option("All products", ""));
  this.products.forEach((product) => {
    select.add(new Option(product.name, product.id));
  });

  select.value = this.products.some(
    (product) => product.id === selectedProduct
  ) ? selectedProduct : "";
}

  renderOrders() {
  document.querySelector("#show-order-form").hidden = !this.can("orderWrite");
  if (!this.can("orderWrite")) document.querySelector("#order-form").hidden = true;

   document.querySelector('[data-view="orders"] .page-description').textContent =
    this.cloudProfile
      ? "Orders from the last 24 hours. Older orders are in Back office. Matching orders load 40 at a time."
      : "Orders from the last 24 hours. Older orders remain in Back office.";

  const selectedStatus =
    document.querySelector("#orders-status-filter").value;
  const selectedProduct =
    document.querySelector("#orders-product-filter").value;

    const visibleOrders = this.cloudProfile
    ? this.orders
    : this.orders.filter((order) =>
        inLast24Hours(order.createdAt) &&
        (!selectedStatus || order.status === selectedStatus) &&
        (!selectedProduct || order.productId === selectedProduct)
      );

  const body = document.querySelector("#orders-body");
  body.replaceChildren();

  visibleOrders.forEach((order) => {
    const row = body.insertRow();
    row.insertCell().textContent = order.reference;
    row.insertCell().textContent = order.customer;
    row.insertCell().textContent =
      `${this.product(order.productId)?.name ?? "Unknown product"} x ${order.quantity}`;

    const statusCell = row.insertCell();
    const select = document.createElement("select");
    select.setAttribute("aria-label", `Status for ${order.reference}`);
    statusOptions.forEach((status) => {
      select.add(new Option(status, status));
    });
    select.value = order.status;
    select.disabled = !this.can("orderWrite");
    select.addEventListener("change", () => {
      this.changeOrderStatus(order, select.value);
    });
    statusCell.append(select);

    row.insertCell().textContent = formatIqd(order.productValueIqd);
    row.insertCell().textContent = formatIqd(order.deliveryFeeIqd);
  });

      if (!visibleOrders.length) {
    let emptyMessage =
      "No orders from the last 24 hours match these filters. Older orders are in Back office.";
    if (this.cloudProfile) {
      emptyMessage = this.ordersLoading
        ? "Loading orders..."
        : this.ordersLoadError || "No orders match these filters.";
    }
    this.emptyRow(body, 6, emptyMessage);
  }

  document.querySelector("#load-more-orders").hidden =
    !this.cloudProfile || this.ordersLoading || this.nextOrdersOffset == null;
}
  

 renderProducts() {
  document.querySelector("#show-product-form").hidden = !this.can("productWrite");
  if (!this.can("productWrite")) document.querySelector("#product-form").hidden = true;
  document.querySelector("#products-description").textContent = this.can("productWrite")
    ? "Manage product details, pictures, and stock."
    : "Browse products and stock.";
  const searchText = document.querySelector("#product-search")
    .value.trim().toLocaleLowerCase();

   const visibleProducts = this.products.filter((product) =>
     !product.deletedAt && product.stock >= 0 && (
       product.name.toLocaleLowerCase().includes(searchText) ||
       product.sku.toLocaleLowerCase().includes(searchText)
     )
   );

  const grid = document.querySelector("#products-grid");
  grid.replaceChildren();

  if (!visibleProducts.length) {
    const message = document.createElement("p");
    message.className = "muted";
    message.textContent = searchText
      ? "No products match your search."
      : "No products yet.";
    grid.append(message);
    return;
  }

  visibleProducts.forEach((product) => {
    const card = document.createElement("article");
    card.className = "product-card";

    const picture = document.createElement("div");
    picture.className = "product-image";
    this.addImage(
      picture,
      product.imageUrl,
      product.name[0].toUpperCase()
    );

    const copy = document.createElement("div");
    copy.className = "product-copy";

    const title = document.createElement("h2");
    title.textContent = product.name;

    const sku = document.createElement("small");
    sku.textContent = `SKU: ${product.sku}`;

    const description = document.createElement("p");
    description.textContent = product.description;

    const facts = document.createElement("div");
    facts.className = "product-facts";

    const stock = document.createElement("span");
    stock.textContent = `${product.stock} in stock`;

    const price = document.createElement("strong");
    price.textContent = formatIqd(product.priceIqd);

    facts.append(stock, price);
    copy.append(title, sku, description, facts);
    if (this.can("productWrite")) {
      const editButton = document.createElement("button");
      editButton.type = "button";
      editButton.className = "table-action";
      editButton.textContent = "Edit product";
      editButton.addEventListener("click", () => this.startProductForm(product));
      copy.append(editButton);
    }
    if (this.can("productDelete")) {
      const deleteButton = document.createElement("button");
      deleteButton.type = "button";
      deleteButton.className = "table-action";
      deleteButton.textContent = "Delete product";
      deleteButton.addEventListener("click", () => this.deleteProduct(product));
      copy.append(deleteButton);
    }
    card.append(picture, copy);
    grid.append(card);
  });
}

  renderOrderChoices() {
    const productSelect = document.querySelector("#order-product");
    const previousProduct = productSelect.value;
    productSelect.replaceChildren(new Option("Choose a product", ""));
    this.products.filter((product) => !product.deletedAt && product.stock > 0).forEach((product) => {
      productSelect.add(new Option(`${product.name} (${product.stock} in stock)`, product.id));
    });
    productSelect.value = this.products.some((product) => product.id === previousProduct && !product.deletedAt && product.stock > 0) ? previousProduct : "";
    this.renderOrderPricePreview();
  }

    renderOrderPricePreview() {
    const preview = document.querySelector("#order-price-preview");
    const fee = this.store.deliveryFeeIqd;

    if (this.cloudProfile && (!Number.isInteger(fee) || fee < 0)) {
      preview.textContent =
        "Delivery fee unavailable. Ask an Owner or Admin to check Store Settings.";
      return;
    }

    const product = this.product(document.querySelector("#order-product").value);
    const quantity = Number(document.querySelector("#order-quantity").value);
    preview.textContent = product && quantity > 0
      ? `Product value: ${formatIqd(product.priceIqd * quantity)} · Delivery fee (separate): ${formatIqd(fee)}`
      : `Current delivery fee for a new order: ${formatIqd(fee)} (shown separately).`;
  }

  renderSettlements() {
    document.querySelector("#settlement-fee").textContent =
  this.cloudProfile && this.store.deliveryFeeIqd == null
    ? "Unavailable"
    : formatIqd(this.store.deliveryFeeIqd);
    const recentReceipts = this.receipts.filter((receipt) => inLast24Hours(receipt.confirmedAt));
const receiptsReady = !this.cloudProfile || this.cloudReceiptsState === "ready";
document.querySelector("#receipt-total").textContent = receiptsReady
  ? formatIqd(recentReceipts.reduce((sum, receipt) => sum + receipt.amountIqd, 0))
  : this.cloudReceiptsState === "error"
    ? "Unavailable"
    : "Loading...";

    const search = document.querySelector("#settlement-order-search")
  .value.trim().toLowerCase();

const settlementOrders = this.cloudProfile
  ? this.settlementOrders
  : this.orders.filter(
      (order) =>
        settlementStatuses.has(order.status) &&
        order.reference.toLowerCase().includes(search)
    );
    const ordersBody = document.querySelector("#settlement-orders-body");
    ordersBody.replaceChildren();
    settlementOrders.forEach((order) => {
      const row = ordersBody.insertRow();
      row.insertCell().textContent = order.reference;
      row.insertCell().textContent = order.customer;
      row.insertCell().textContent = `${this.product(order.productId)?.name ?? "Unknown product"} x ${order.quantity}`;
      row.insertCell().textContent = order.status;
      row.insertCell().textContent = formatIqd(order.productValueIqd);
      row.insertCell().textContent = formatIqd(order.deliveryFeeIqd);
      const selectButton = document.createElement("button");
      selectButton.type = "button";
      selectButton.className = "table-action";
      selectButton.textContent = "Select";
      selectButton.setAttribute("aria-label", `Select order ${order.reference}`);
      selectButton.addEventListener("click", () => {
       document.querySelector('#receipt-form [name="orderRef"]').value =
         order.reference;
       document.querySelector('#receipt-form [name="amountIqd"]').focus();
      });
row.insertCell().append(selectButton);
    });
     if (!settlementOrders.length) {
  const message = !this.cloudProfile || this.cloudSettlementOrdersState === "ready"
    ? "No confirmed orders yet."
    : this.cloudSettlementOrdersState === "error"
      ? "Could not load eligible orders."
      : "Loading eligible orders...";
  this.emptyRow(ordersBody, 7, message);
}
    const receiptsBody = document.querySelector("#receipts-body");
    receiptsBody.replaceChildren();

if (!receiptsReady) {
  this.emptyRow(
    receiptsBody,
    8,
    this.cloudReceiptsState === "error"
      ? "Could not load recent receipts."
      : "Loading recent receipts..."
  );
  return;
}

    recentReceipts.forEach((receipt) => {
      const order = receipt.order ?? this.order(receipt.orderRef);
      const row = receiptsBody.insertRow();
      row.insertCell().textContent = receipt.reference;
      row.insertCell().textContent = receipt.orderRef;
      row.insertCell().textContent = receipt.storeName;
      row.insertCell().textContent = formatIqd(order.productValueIqd);
      row.insertCell().textContent = formatIqd(order.deliveryFeeIqd);
      row.insertCell().textContent = formatIqd(receipt.amountIqd);
      row.insertCell().textContent = new Date(receipt.confirmedAt).toLocaleString("en-GB");
      const viewButton = document.createElement("button");
      viewButton.type = "button";
      viewButton.className = "table-action";
      viewButton.textContent = "View receipt";
      viewButton.addEventListener("click", () => receiptView.show(receipt, order));
      row.insertCell().append(viewButton);
    });
      if (!recentReceipts.length) this.emptyRow(receiptsBody, 8, "No confirmed receipts in the last 24 hours.");
  }

  renderBackOffice() {

    if (this.cloudProfile) {
      document.querySelector("#back-office-search").placeholder = "Order reference, product name or SKU";
      document.querySelector('[data-view="back-office"] .page-description').textContent =
        "All orders, including those older than 24 hours, and all products, including deleted ones. " +
        "Search orders by reference. Owners and Admins can restore deleted products.";
    }

    document.querySelector('[data-back-office-view="receipts"]').hidden =
  this.cloudProfile || !this.can("viewSettlements");
const settlementFilter = document.querySelector('#back-office-search-filter option[value="receipts"]');
settlementFilter.hidden = this.cloudProfile || !this.can("viewSettlements");
settlementFilter.disabled = this.cloudProfile || !this.can("viewSettlements");
    const searchFilter = document.querySelector("#back-office-search-filter");
    if (!this.can("viewSettlements") && searchFilter.value === "receipts") searchFilter.value = "all";
    const query = document.querySelector("#back-office-search").value.trim().toLowerCase();
    const searching = query.length > 0;
    const showOrders = searching ? (searchFilter.value === "all" || searchFilter.value === "orders") : this.backOfficeView === "orders";
    const showProducts = searching ? (searchFilter.value === "all" || searchFilter.value === "products") : this.backOfficeView === "products";
    const showReceipts = this.can("viewSettlements") && (searching ? (searchFilter.value === "all" || searchFilter.value === "receipts") : this.backOfficeView === "receipts");
    const matches = (...values) => values.some((value) => String(value ?? "").toLowerCase().includes(query));

    const ordersBody = document.querySelector("#back-office-orders-body");
    ordersBody.replaceChildren();
    const orders = !showOrders ? [] : this.cloudProfile
      ? this.backOfficeOrders
      : this.orders
        .filter((order) => matches(order.reference, this.product(order.productId)?.sku))
        .sort((a, b) => new Date(b.createdAt) - new Date(a.createdAt));
    orders.forEach((order) => {
      const row = ordersBody.insertRow();
      row.insertCell().textContent = order.reference;
      row.insertCell().textContent = new Date(order.createdAt).toLocaleString("en-GB");
      row.insertCell().textContent = order.customer;
      row.insertCell().textContent = this.product(order.productId)?.sku ?? "Unknown product";
      const statusCell = row.insertCell();
      const select = document.createElement("select");
      select.setAttribute("aria-label", `Status for ${order.reference}`);
      statusOptions.forEach((status) => select.add(new Option(status, status)));
      select.value = order.status;
      select.disabled = !this.can("orderWrite");
      select.addEventListener("change", () => this.changeOrderStatus(order, select.value));
      statusCell.append(select);
      row.insertCell().textContent = formatIqd(order.productValueIqd);
      row.insertCell().textContent = formatIqd(order.deliveryFeeIqd);
    });
    if (showOrders && !orders.length) {
      this.emptyRow(ordersBody, 7, this.backOfficeOrdersState === "loading"
        ? "Loading orders..."
        : this.backOfficeOrdersState === "error" ? "Could not load orders." : "No orders found.");
    }
    document.querySelector("#load-more-back-office-orders").hidden =
      !this.cloudProfile || !showOrders || this.nextBackOfficeOrdersOffset == null;

    const productsBody = document.querySelector("#back-office-products-body");
    productsBody.replaceChildren();
    const products = showProducts ? [...this.products].reverse()
      .filter((product) => matches(product.sku, product.id, product.name))
      .sort((a, b) => new Date(b.createdAt ?? 0) - new Date(a.createdAt ?? 0)) : [];
    products.forEach((product) => {
      const row = productsBody.insertRow();
      row.insertCell().textContent = product.sku;
      row.insertCell().textContent = product.name;
      row.insertCell().textContent = product.stock;
      row.insertCell().textContent = product.deletedAt ? "Deleted" : "Active";
      const actionCell = row.insertCell();
      if (product.deletedAt && this.can("productDelete")) {
        const restoreButton = document.createElement("button");
        restoreButton.type = "button";
        restoreButton.className = "table-action";
        restoreButton.textContent = "Restore";
        restoreButton.addEventListener("click", () => this.restoreProduct(product));
        actionCell.append(restoreButton);
      }
    });
    if (showProducts && !products.length) this.emptyRow(productsBody, 5, "No products found.");

    const receiptsBody = document.querySelector("#back-office-receipts-body");
    receiptsBody.replaceChildren();
    const receipts = showReceipts ? this.receipts.filter((receipt) => {
      const order = this.order(receipt.orderRef);
      return matches(receipt.reference, receipt.orderRef, this.product(order?.productId)?.sku);
    }).sort((a, b) => new Date(b.confirmedAt) - new Date(a.confirmedAt)) : [];
    receipts.forEach((receipt) => {
      const order = this.order(receipt.orderRef);
      const row = receiptsBody.insertRow();
      row.insertCell().textContent = receipt.reference;
      row.insertCell().textContent = receipt.orderRef;
      row.insertCell().textContent = formatIqd(receipt.amountIqd);
      row.insertCell().textContent = new Date(receipt.confirmedAt).toLocaleString("en-GB");
      const viewButton = document.createElement("button");
      viewButton.type = "button";
      viewButton.className = "table-action";
      viewButton.textContent = "View receipt";
      viewButton.addEventListener("click", () => {
        this.navigation.showPage("settlements");
        receiptView.show(receipt, order);
      });
      row.insertCell().append(viewButton);
    });
    if (showReceipts && !receipts.length) this.emptyRow(receiptsBody, 5, "No settlements found.");

    document.querySelector("#back-office-orders-card").hidden = !showOrders ||
      (searching && !orders.length && this.backOfficeOrdersState !== "loading");
    document.querySelector("#back-office-products-card").hidden = !showProducts || (searching && !products.length);
    document.querySelector("#back-office-receipts-card").hidden = !showReceipts || (searching && !receipts.length);
    document.querySelector("#back-office-intro").hidden = searching || Boolean(this.backOfficeView);
    document.querySelector("#back-office-no-results").hidden = !searching || Boolean(orders.length + products.length + receipts.length);
    document.querySelectorAll("[data-back-office-view]").forEach((button) => {
      const active = !searching && button.dataset.backOfficeView === this.backOfficeView;
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-pressed", String(active));
    });
  }

  backOfficeShowsOrders() {
    const query = document.querySelector("#back-office-search").value.trim();
    const filter = document.querySelector("#back-office-search-filter").value;
    return query ? filter === "all" || filter === "orders" : this.backOfficeView === "orders";
  }

  async loadCloudBackOfficeOrders({ append = false } = {}) {
    if (!this.cloudProfile || !this.backOfficeShowsOrders()) return;

    const offset = append ? this.nextBackOfficeOrdersOffset : 0;
    if (offset == null) return;
    const params = new URLSearchParams({
      offset: String(offset),
      period: "all",
      search: document.querySelector("#back-office-search").value.trim()
    });

    const requestId = (this.backOfficeOrdersRequestId ?? 0) + 1;
    this.backOfficeOrdersRequestId = requestId;
    this.backOfficeOrdersState = "loading";
    if (!append) {
      this.backOfficeOrders = [];
      this.nextBackOfficeOrdersOffset = null;
    }
    this.renderBackOffice();

    try {
      const page = await cloudProductRequest(`/api/store/orders?${params}`);
      if (requestId !== this.backOfficeOrdersRequestId) return;
      if (!Array.isArray(page?.items)) throw new Error("Invalid orders response.");
      this.backOfficeOrders = append ? [...this.backOfficeOrders, ...page.items] : page.items;
      this.nextBackOfficeOrdersOffset = page.nextOffset;
      this.backOfficeOrdersState = "ready";
    } catch {
      if (requestId !== this.backOfficeOrdersRequestId) return;
      this.backOfficeOrdersState = "error";
    }
    this.renderBackOffice();
  }

  emptyRow(body, columns, message) {
    const cell = body.insertRow().insertCell();
    cell.colSpan = columns;
    cell.textContent = message;
  }

    render() {
    this.renderHeaderAndProfile();

        if (this.cloudProfile) {
      this.renderAccounts();
      this.renderCloudOverview();
      this.renderOrderFilterOptions();
      this.renderOrders();
      this.renderProducts();
      this.renderOrderChoices();
      if (this.can("viewSettlements")) this.renderSettlements();
      this.renderBackOffice();
      return;
    }

    this.renderAccounts();
    if (this.permissions.pages.includes("overview")) this.renderOverview();
    this.renderOrderFilterOptions();
    this.renderOrders();
    this.renderProducts();
    this.renderOrderChoices();
    if (this.can("viewSettlements")) this.renderSettlements();
    this.renderBackOffice();
  }

  async changeOrderStatus(order, nextStatus) {
    if (!this.can("orderWrite") || !statusOptions.includes(nextStatus)) return;

        if (this.cloudProfile) {
      try {
        await cloudProductRequest(
          `/api/store/orders/${encodeURIComponent(order.reference)}/status`,
          {
            method: "PATCH",
            body: { status: nextStatus }
          }
        );

        await this.loadCloudProducts();
        await this.loadCloudOrders();
        await this.loadCloudBackOfficeOrders();
        this.renderOrderChoices();
      } catch (error) {
        window.alert(error.message || "Could not change order status.");
        this.renderOrders();
      }
      return;
    }

    const product = this.product(order.productId);
    if (nextStatus === "Cancelled" && this.receipts.some((entry) => entry.orderRef === order.reference)) {
      window.alert("This order has a confirmed receipt and cannot be cancelled.");
      this.render();
      return;
    }
    if (order.status === "Cancelled" && nextStatus !== "Cancelled") {
      if (product.stock < order.quantity) {
        window.alert(`Only ${product.stock} items are in stock.`);
        this.render();
        return;
      }
      product.stock -= order.quantity;
    } else if (order.status !== "Cancelled" && nextStatus === "Cancelled") {
      product.stock += order.quantity;
    }
    order.status = nextStatus;
    this.save();
    this.render();
  }

  async createOrder(form) {
    if (!this.can("orderWrite")) return;
    const data = new FormData(form);
    const product = this.product(String(data.get("productId")));
    const quantity = Number(data.get("quantity"));
    if (!String(data.get("customer")).trim() || !String(data.get("phone")).trim() || !String(data.get("address")).trim()) {
      return showMessage("#order-message", "Complete every order field.", true);
    }
    if (!product || product.deletedAt || !Number.isInteger(quantity) || quantity < 1 || quantity > product.stock) {
      return showMessage("#order-message", "Choose a product and a quantity within its available stock.", true);
    }
    if (this.cloudProfile) {
      const saveButton = form.querySelector('button[type="submit"]');
      saveButton.disabled = true;

      try {
        await cloudProductRequest("/api/store/orders", {
          method: "POST",
          body: {
            customer: String(data.get("customer")).trim(),
            phone: String(data.get("phone")).trim(),
            address: String(data.get("address")).trim(),
            productId: product.id,
            quantity
          }
        });

        form.reset();
        form.hidden = true;
        showMessage("#order-message", "");
        await this.loadCloudProducts();
        await this.loadCloudOrders();
        this.renderOrderChoices();
      } catch (error) {
        showMessage(
          "#order-message",
          error.message || "Could not save order.",
          true
        );
      } finally {
        saveButton.disabled = false;
      }
      return;
    }

    const reference = this.nextReference("W", this.orders);
    this.orders.unshift({
      reference,
      customer: String(data.get("customer")).trim(),
      phone: String(data.get("phone")).trim(),
      address: String(data.get("address")).trim(),
      productId: product.id,
      quantity,
      productValueIqd: product.priceIqd * quantity,
      deliveryFeeIqd: this.store.deliveryFeeIqd,
      status: "New",
      createdAt: new Date().toISOString()
    });
    product.stock -= quantity;
    this.save();
    form.reset();
    form.hidden = true;
    showMessage("#order-message", "");
    this.render();
  }

  startProductForm(product = null) {
    if (!this.can("productWrite")) return;
    this.closeProductForm();
    const form = document.querySelector("#product-form");
    form.reset();
    this.editingProductId = product?.id ?? null;
    // The stock shown when the form opened, so the API can tell an edited
    // stock number from one that orders have changed in the meantime.
    this.editingProductStock = product?.stock ?? null;
    if (product) {
      for (const field of ["name", "sku", "priceIqd", "stock", "description"]) {
        form.elements.namedItem(field).value = product[field];
      }
    }
    document.querySelector("#product-form-title").textContent = product ? "Edit product" : "New product";
    document.querySelector("#product-form-submit").textContent = product ? "Save changes" : "Save product";
    document.querySelector("#product-image-filename").textContent = product ? "Keep current photo unless you choose another" : "No photo selected";
    showMessage("#product-message", "");
    if (product) {
      const dialog = document.querySelector("#product-edit-dialog");
      dialog.append(form);
      dialog.showModal();
    }
    form.hidden = false;
    form.elements.namedItem("name").focus();
  }

  closeProductForm() {
    const form = document.querySelector("#product-form");
    const dialog = document.querySelector("#product-edit-dialog");
    if (dialog.open) dialog.close();
    document.querySelector("#product-form-home").append(form);
    form.reset();
    form.hidden = true;
    this.editingProductId = null;
    this.editingProductStock = null;
    document.querySelector("#product-image-filename").textContent = "No photo selected";
    showMessage("#product-message", "");
  }

  async saveProduct(form) {
    if (!this.can("productWrite")) return;
    const existing = this.editingProductId ? this.product(this.editingProductId) : null;
    if (this.editingProductId && (!existing || existing.deletedAt)) return;
    const data = new FormData(form);
    const name = String(data.get("name")).trim();
    const sku = String(data.get("sku")).trim();
    const priceIqd = Number(data.get("priceIqd"));
    const stock = Number(data.get("stock"));
    const file = data.get("image");
    if (!name || !sku || !String(data.get("description")).trim()) {
      return showMessage("#product-message", "Complete the product name, SKU, and description.", true);
    }
    if (this.products.some((product) => product !== existing && product.sku.toLowerCase() === sku.toLowerCase())) {
      return showMessage("#product-message", "This SKU already exists.", true);
    }
    if (!Number.isInteger(priceIqd) || priceIqd < 0 || !Number.isInteger(stock) || stock < 0) {
      return showMessage("#product-message", "Enter a valid whole-number price and stock quantity.", true);
    }
    if (file instanceof File && file.size && (!file.type.startsWith("image/") || file.size > 5_000_000)) {
      return showMessage("#product-message", "Choose an image smaller than 5 MB.", true);
    }

        if (this.cloudProfile) {
      const hasNewPhoto = file instanceof File && file.size > 0;
      if (
        hasNewPhoto &&
        (!["image/png", "image/jpeg"].includes(file.type) ||
          file.size > 2 * 1024 * 1024)
      ) {
        return showMessage("#product-message", "Choose a PNG or JPEG photo under 2 MB.", true);
      }

      const button = document.querySelector("#product-form-submit");
      button.disabled = true;

      try {
        const product = await cloudProductRequest(
          existing
            ? `/api/store/products/${encodeURIComponent(existing.id)}`
            : "/api/store/products",
          {
            method: existing ? "PUT" : "POST",
            body: {
              name,
              sku,
              priceIqd,
              stock,
              description: String(data.get("description")).trim(),
              ...(existing ? { expectedStock: this.editingProductStock } : {})
            }
          }
        );

        if (existing) {
  const currentPhotoUrl = existing.imageUrl;
  Object.assign(existing, product);
  existing.imageUrl = currentPhotoUrl;
} else {
  this.products.push(product);
}
        const savedProduct = existing ?? product;

        let photoError = null;
        if (hasNewPhoto) {
          try {
            await cloudProductPhotoRequest(savedProduct.id, { method: "PUT", file });
            if (savedProduct.imageUrl?.startsWith("blob:")) {
              URL.revokeObjectURL(savedProduct.imageUrl);
            }
            savedProduct.imageUrl = URL.createObjectURL(file);
            savedProduct.hasPhoto = true;
          } catch (error) {
            photoError = error.message || "Photo upload failed.";
          }
        }

        this.closeProductForm();
        this.renderProducts();
        if (photoError) {
          window.alert(`Product details were saved, but the photo was not: ${photoError}`);
        }
      } catch (error) {
        showMessage("#product-message", error.message || "Could not save product.", true);
      } finally {
        button.disabled = false;
      }
      return;
    }

    const newImage = file instanceof File && file.size ? URL.createObjectURL(file) : null;
    const previous = existing ? { ...existing } : null;
    if (existing) {
      Object.assign(existing, { name, sku, priceIqd, stock, description: String(data.get("description")).trim(), imageUrl: newImage ?? existing.imageUrl });
    } else {
      this.products.push({
        id: `product-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        name, sku, priceIqd, stock,
        description: String(data.get("description")).trim(),
        imageUrl: newImage,
        createdAt: new Date().toISOString(),
        deletedAt: null
      });
    }
    if (!this.save()) {
      if (existing) Object.assign(existing, previous);
      else this.products.pop();
      if (newImage) URL.revokeObjectURL(newImage);
      return showMessage("#product-message", "Could not save the product.", true);
    }
    if (newImage && previous?.imageUrl?.startsWith("blob:")) URL.revokeObjectURL(previous.imageUrl);
    this.closeProductForm();
    this.render();
  }

  async createAccount(form) {
    if (this.account.role !== "Owner") return;
    const data = new FormData(form);
    const name = String(data.get("name") ?? "").trim();
    const email = String(data.get("email") ?? "").trim().toLowerCase();
    const password = String(data.get("password") ?? "");
    const role = String(data.get("role") ?? "");
    if (!name || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) || password.length < 8 || !accountRoles.includes(role)) {
      return showMessage("#account-message", "Enter a name, valid email, demo password of at least 8 characters, and role.", true);
    }
    if (this.accounts.some((account) => account.email.toLowerCase() === email)) {
      return showMessage("#account-message", "This email already has an account in the store.", true);
    }

    try {
      const salt = [...crypto.getRandomValues(new Uint8Array(16))]
        .map((byte) => byte.toString(16).padStart(2, "0")).join("");
      const passwordHash = await demoPasswordHash(salt, password);
      this.accounts.push({ name, email, role, salt, passwordHash, blocked: false, createdAt: new Date().toISOString().slice(0, 10) });
      if (!this.save()) {
        this.accounts.pop();
        return showMessage("#account-message", "Could not save this account in the browser.", true);
      }
      form.reset();
      this.renderAccounts();
      showMessage("#account-message", `Account created for ${email}.`, false);
    } catch {
      showMessage("#account-message", "Could not create this demo account in this browser.", true);
    }
  }

  changeAccountRole(account, nextRole) {
    if (this.account.role !== "Owner" || account.email === this.account.email || account.email === demoOwnerEmail || !accountRoles.includes(nextRole)) {
      this.renderAccounts();
      return;
    }
    const previousRole = account.role;
    account.role = nextRole;
    if (!this.save()) {
      account.role = previousRole;
      this.renderAccounts();
      return showMessage("#account-message", "Could not save the role change.", true);
    }
    this.renderAccounts();
    showMessage("#account-message", `${account.name} is now ${nextRole}.`);
  }

  setAccountBlocked(account, blocked) {
    if (this.account.role !== "Owner" || account.email === this.account.email || account.email === demoOwnerEmail) return;
    const previous = Boolean(account.blocked);
    account.blocked = blocked;
    if (!this.save()) {
      account.blocked = previous;
      return showMessage("#account-message", "Could not save the account status.", true);
    }
    this.renderAccounts();
    showMessage("#account-message", `${account.name} is now ${blocked ? "blocked" : "active"}.`);
  }

  deleteAccount(account) {
    if (this.account.role !== "Owner" || account.email === this.account.email || account.email === demoOwnerEmail) return;
    if (!window.confirm(`Delete ${account.name}'s account? They will lose access. This cannot be undone.`)) return;
    const index = this.accounts.indexOf(account);
    if (index < 0) return;
    this.accounts.splice(index, 1);
    if (!this.save()) {
      this.accounts.splice(index, 0, account);
      return showMessage("#account-message", "Could not delete the account.", true);
    }
    this.renderAccounts();
    showMessage("#account-message", `${account.name}'s account was deleted.`);
  }

    async deleteProduct(product) {
    if (!this.can("productDelete")) return;
    if (!window.confirm(`Delete ${product.name}? It can be restored later.`)) return;

    if (this.cloudProfile) {
      try {
        await cloudProductRequest(
          `/api/store/products/${encodeURIComponent(product.id)}`,
          { method: "DELETE" }
        );
        product.deletedAt = new Date().toISOString();
        this.renderProducts();
      } catch (error) {
        window.alert(error.message || "Could not delete product.");
      }
      return;
    }

    product.deletedAt = new Date().toISOString();
    this.save();
    this.render();
  }

  async restoreProduct(product) {
    if (!this.can("productDelete") || !product.deletedAt) return;

    if (this.cloudProfile) {
      try {
                const restored = await cloudProductRequest(
          `/api/store/products/${encodeURIComponent(product.id)}/restore`,
          { method: "POST" }
        );
        Object.assign(product, restored);

        if (product.hasPhoto && !product.imageUrl) {
          try {
            const photo = await cloudProductPhotoRequest(product.id);
            product.imageUrl = URL.createObjectURL(photo);
          } catch {
            // The product is restored even if its photo cannot be displayed.
          }
        }

        this.renderProducts();
        this.renderBackOffice();
      } catch (error) {
        window.alert(error.message || "Could not restore product.");
      }
      return;
    }

    product.deletedAt = null;
    this.save();
    this.render();
  }

    async recordReceipt(form) {
    if (!this.can("settlementWrite")) return;

    const data = new FormData(form);
    const orderRef = String(data.get("orderRef"));
    const amountIqd = Number(data.get("amountIqd"));
    const order = this.cloudProfile
      ? this.settlementOrders.find((item) => item.reference === orderRef)
      : this.order(orderRef);

    if (
      !order ||
      !settlementStatuses.has(order.status) ||
      !Number.isInteger(amountIqd) ||
      amountIqd < 1
    ) {
      showMessage("#receipt-message", "Choose an eligible order and a valid amount.", true);
      return;
    }

    if (this.cloudProfile) {
      const button = form.querySelector('button[type="submit"]');
      const key = `${orderRef}:${amountIqd}`;

      if (this.pendingReceipt?.key !== key) {
        this.pendingReceipt = { key, requestId: crypto.randomUUID() };
      }

      button.disabled = true;
      showMessage("#receipt-message", "Saving receipt...");

      try {
        const receipt = await cloudProductRequest("/api/store/receipts", {
          method: "POST",
          body: {
            requestId: this.pendingReceipt.requestId,
            orderRef,
            amountIqd
          }
        });

        this.pendingReceipt = null;
        form.reset();
        const refreshed = await this.loadCloudRecentReceipts();
        this.loadCloudOverview();
        showMessage(
          "#receipt-message",
          refreshed
            ? `Receipt ${receipt.reference} saved.`
            : `Receipt ${receipt.reference} saved, but the list could not refresh.`,
          !refreshed
        );
      } catch (error) {
        showMessage(
          "#receipt-message",
          error.message || "Could not save receipt. You can retry.",
          true
        );
      } finally {
        button.disabled = false;
      }
      return;
    }

    this.receipts.unshift({
      reference: this.nextReference("SET", this.receipts),
      orderRef,
      amountIqd,
      storeName: this.store.name,
      confirmedAt: new Date().toISOString()
    });
    this.save();
    form.reset();
    this.render();
  }

    async saveSettings(form) {
    if (!this.can("editStore")) return;

    const data = new FormData(form);
    const name = String(data.get("storeName")).trim();
    const deliveryFeeIqd = Number(data.get("deliveryFeeIqd"));

    if (!name || !Number.isInteger(deliveryFeeIqd) || deliveryFeeIqd < 0) {
      return showMessage(
        "#settings-message",
        "Enter a store name and a valid delivery fee.",
        true
      );
    }

    if (this.cloudProfile) {
      const saveButton = form.querySelector('button[type="submit"]');
      saveButton.disabled = true;

      try {
        const settings = await cloudProductRequest("/api/store/settings", {
          method: "PUT",
          body: { storeName: name, deliveryFeeIqd }
        });

        this.store.name = settings.storeName;
        this.store.deliveryFeeIqd = settings.deliveryFeeIqd;
        this.renderHeaderAndProfile();
        this.renderOrderPricePreview();

        document.querySelector("#settlement-fee").textContent =
          formatIqd(settings.deliveryFeeIqd);

        showMessage("#settings-message", "Store settings saved.");
      } catch (error) {
        showMessage(
          "#settings-message",
          error.message || "Could not save store settings.",
          true
        );
      } finally {
        saveButton.disabled = false;
      }
      return;
    }

    this.store.name = name;
    this.store.deliveryFeeIqd = deliveryFeeIqd;
    this.save();
    this.render();
    showMessage(
      "#settings-message",
      "Settings updated for new orders. Existing orders keep their recorded fee."
    );
  }

    async setStorePhoto(file) {
    if (!this.can("editStore") || !file) return;

    if (this.cloudProfile) {
      if (!["image/png", "image/jpeg"].includes(file.type) ||
          file.size === 0 || file.size > 2 * 1024 * 1024) {
        showMessage("#photo-message", "Choose a PNG or JPEG photo under 2 MB.", true);
        return;
      }

      const button = document.querySelector("#choose-store-photo");
      button.disabled = true;
      showMessage("#photo-message", "Saving photo...");

      try {
        const response = await fetch(`${apiBaseUrl}/api/store/photo`, {
          method: "PUT",
          headers: {
            Authorization: `Bearer ${sessionStorage.getItem(cloudTokenKey)}`,
            "Content-Type": file.type
          },
          body: file
        });
        if (!response.ok) throw new Error("Photo upload failed.");

        if (this.store.photoUrl?.startsWith("blob:")) {
          URL.revokeObjectURL(this.store.photoUrl);
        }
        this.store.photoUrl = URL.createObjectURL(file);
        document.querySelector("#store-photo-filename").textContent = file.name;
        this.renderHeaderAndProfile();
        showMessage("#photo-message", "Store photo saved.");
      } catch {
        showMessage("#photo-message", "Could not save the store photo.", true);
      } finally {
        button.disabled = false;
      }
      return;
    }

    if (!file.type.startsWith("image/") || file.size > 5_000_000) {
      showMessage("#photo-message", "Choose an image smaller than 5 MB.", true);
      return;
    }
    if (this.store.photoUrl) URL.revokeObjectURL(this.store.photoUrl);
    this.store.photoUrl = URL.createObjectURL(file);
    document.querySelector("#store-photo-filename").textContent = file.name;
    showMessage("#photo-message", "Store photo updated for this demo session.");
    this.renderHeaderAndProfile();
  }
}

const navigation = new SellerNavigation();
const receiptView = new SellerReceiptView(document.querySelector("#seller-receipt-panel"));
const portal = new SellerDemoPortal(navigation);
navigation.start(portal.permissions.pages);
portal.render();
if (portal.cloudProfile) portal.loadCloudPhoto();
if (portal.cloudProfile) portal.loadCloudSettings();
if (portal.cloudProfile) portal.loadCloudProducts();
if (portal.cloudProfile) portal.loadCloudOrders();
if (portal.cloudProfile) portal.loadCloudOverview();
if (portal.cloudProfile) portal.loadCloudAccounts();
document.querySelector('[data-page="accounts"]').addEventListener("click", () => {
  if (portal.cloudProfile) portal.loadCloudAccounts();
});

document.querySelector("#settlement-report-date").value = localDate(new Date());
document.querySelector('[data-page="settlements"]').addEventListener("click", () => {
  if (!portal.cloudProfile || !portal.can("viewSettlements")) return;
  portal.loadCloudSettlementOrders();
  portal.loadCloudRecentReceipts();
});
document.querySelector('[data-page="overview"]').addEventListener("click", () => {
  if (portal.cloudProfile) portal.loadCloudOverview();
});
document.querySelector('[data-page="back-office"]').addEventListener("click", () => {
  portal.backOfficeView = null;
  document.querySelector("#back-office-search").value = "";
  document.querySelector("#back-office-search-filter").value = "all";
  portal.renderBackOffice();
});

document.querySelector("#show-order-form").addEventListener("click", () => {
  document.querySelector("#order-form").hidden = false;
  document.querySelector('#order-form [name="customer"]').focus();
});
document.querySelector("#cancel-order-form").addEventListener("click", () => {
  document.querySelector("#order-form").hidden = true;
});
document.querySelector("#order-form").addEventListener("submit", (event) => {
  event.preventDefault();
  portal.createOrder(event.currentTarget);
});
document.querySelector("#order-product").addEventListener("change", () => portal.renderOrderPricePreview());
document.querySelector("#order-quantity").addEventListener("input", () => portal.renderOrderPricePreview());

for (const selector of ["#orders-status-filter", "#orders-product-filter"]) {
  document.querySelector(selector).addEventListener("change", () => {
    if (portal.cloudProfile) portal.loadCloudOrders();
    else portal.renderOrders();
  });
}

const loadMoreOrdersButton = document.querySelector("#load-more-orders");
loadMoreOrdersButton.addEventListener("click", async () => {
  loadMoreOrdersButton.disabled = true;
  try {
    await portal.loadCloudOrders({ append: true });
  } finally {
    loadMoreOrdersButton.disabled = false;
  }
});

function searchSettlementOrders() {
  document.querySelector('#receipt-form [name="orderRef"]').value = "";

  if (portal.cloudProfile) {
    portal.loadCloudSettlementOrders();
  } else {
    portal.renderSettlements();
  }
}

document.querySelector("#search-settlement-orders")
  .addEventListener("click", searchSettlementOrders);

document.querySelector("#settlement-order-search")
  .addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      searchSettlementOrders();
    }
  });

const loadMoreSettlementOrdersButton =
  document.querySelector("#load-more-settlement-orders");

loadMoreSettlementOrdersButton.addEventListener("click", async () => {
  loadMoreSettlementOrdersButton.disabled = true;
  try {
    await portal.loadCloudSettlementOrders({ append: true });
  } finally {
    loadMoreSettlementOrdersButton.disabled = false;
  }
});

document.querySelector("#show-product-form").addEventListener("click", () => {
  portal.startProductForm();
});
document.querySelector("#cancel-product-form").addEventListener("click", () => {
  portal.closeProductForm();
});
const productEditDialog = document.querySelector("#product-edit-dialog");
productEditDialog.addEventListener("close", () => {
  if (!productEditDialog.open && document.querySelector("#product-form").parentElement === productEditDialog) {
    portal.closeProductForm();
  }
});
document.querySelector("#product-form").addEventListener("submit", (event) => {
  event.preventDefault();
  portal.saveProduct(event.currentTarget);
});
document.querySelector("#product-search").addEventListener(
  "input",
  () => portal.renderProducts()
);
document.querySelector("#account-form").addEventListener("submit", (event) => {
  event.preventDefault();
  portal.createAccount(event.currentTarget);
});
let backOfficeSearchTimer = null;
document.querySelector("#back-office-search").addEventListener("input", (event) => {
  if (event.currentTarget.value.trim()) portal.backOfficeView = null;
  portal.renderBackOffice();
  clearTimeout(backOfficeSearchTimer);
  backOfficeSearchTimer = setTimeout(() => portal.loadCloudBackOfficeOrders(), 300);
});
document.querySelector("#back-office-search-filter").addEventListener("change", () => {
  portal.renderBackOffice();
  portal.loadCloudBackOfficeOrders();
});
document.querySelectorAll("[data-back-office-view]").forEach((button) => {
  button.addEventListener("click", () => {
    portal.backOfficeView = button.dataset.backOfficeView;
    document.querySelector("#back-office-search").value = "";
    document.querySelector("#back-office-search-filter").value = "all";
    portal.renderBackOffice();
    portal.loadCloudBackOfficeOrders();
  });
});
document.querySelector("#load-more-back-office-orders").addEventListener("click", () => {
  portal.loadCloudBackOfficeOrders({ append: true });
});
document.querySelector("#choose-product-image").addEventListener("click", () => {
  document.querySelector("#product-image-input").click();
});
document.querySelector("#product-image-input").addEventListener("change", (event) => {
  document.querySelector("#product-image-filename").textContent = event.currentTarget.files[0]?.name ?? "No photo selected";
});

document.querySelector("#receipt-form").addEventListener("submit", (event) => {
  event.preventDefault();
  portal.recordReceipt(event.currentTarget);
});

const reportButtons = [...document.querySelectorAll("[data-settlement-report]")];

reportButtons.forEach((button) => {
  button.addEventListener("click", async () => {
    if (!portal.can("viewSettlements")) return;

    const kind = button.dataset.settlementReport;
    const dateValue = document.querySelector("#settlement-report-date").value;
    reportButtons.forEach((item) => { item.disabled = true; });

    try {
      let receipts = portal.receipts;
      let products = portal.products;

      if (portal.cloudProfile) {
        const period = reportPeriod(kind, dateValue);
        const now = new Date();
        const queryEnd = new Date(Math.min(period.end.getTime(), now.getTime()));

        showMessage("#settlement-report-message", "Loading report data...");
        receipts = period.start < queryEnd
          ? await portal.fetchCloudReceipts(period.start, queryEnd)
          : [];

        products = await cloudProductRequest("/api/store/products");
        if (!Array.isArray(products)) {
          throw new Error("Could not load products for the report.");
        }
      }

      const report = buildSettlementReport({
        kind,
        dateValue,
        storeName: portal.store.name,
        receipts,
        orders: portal.orders,
        products
      });

      const url = URL.createObjectURL(
        new Blob([report.bytes], { type: report.type })
      );
      const link = document.createElement("a");
      link.href = url;
      link.download = report.filename;
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 30000);

      showMessage(
        "#settlement-report-message",
        `Downloaded ${report.filename} with ${report.count} settlement${report.count === 1 ? "" : "s"}.`
      );
    } catch (error) {
      showMessage(
        "#settlement-report-message",
        error.message || "Could not create the Excel report.",
        true
      );
    } finally {
      reportButtons.forEach((item) => { item.disabled = false; });
    }
  });
});

const settingsForm = document.querySelector("#settings-form");
settingsForm.elements.namedItem("storeName").value = portal.store.name;
settingsForm.elements.namedItem("deliveryFeeIqd").value = portal.store.deliveryFeeIqd;
settingsForm.addEventListener("submit", (event) => {
  event.preventDefault();
  portal.saveSettings(event.currentTarget);
});
document.querySelector("#store-photo-input").addEventListener("change", (event) => {
  portal.setStorePhoto(event.currentTarget.files[0]);
});
document.querySelector("#choose-store-photo").addEventListener("click", () => {
  document.querySelector("#store-photo-input").click();
});

function scheduleMidnightRefresh() {
  const now = new Date();
  const nextMidnight = new Date(
    now.getFullYear(),
    now.getMonth(),
    now.getDate() + 1
  );

  window.setTimeout(() => {
    if (portal.cloudProfile) {
      portal.loadCloudOverview();
    } else if (portal.permissions.pages.includes("overview")) {
      portal.renderOverview();
    }
    scheduleMidnightRefresh();
  }, nextMidnight.getTime() - now.getTime() + 50);
}
scheduleMidnightRefresh();
window.setInterval(() => portal.render(), 60_000);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) portal.render();
});
