// The signed-in seller's state. Each page file (orders.js, products.js, ...)
// adds its own methods to this class; app.js puts them together.

import { shortDate } from "./helpers.js";

const ownerAndAdmin = ["Owner", "Admin"];
const canSell = ["Owner", "Admin", "Seller"];
const canSettle = ["Owner", "Admin", "Accountant"];

export class SellerPortal {
  constructor({ profile, navigation }) {
    this.navigation = navigation;

    this.store = {
      name: profile.storeName,
      photoUrl: null,
      hasPhoto: Boolean(profile.hasPhoto),
      photoVersion: profile.photoVersion ?? null
    };
    this.account = {
      name: profile.accountName,
      email: profile.email,
      role: profile.role,
      createdAt: profile.createdAt ?? ""
    };

    this.products = [];
    // The categories a product can be in (GET /api/store/categories).
    this.categories = [];
    this.orders = [];
    this.nextOrdersOffset = null;
    this.ordersLoading = false;
    this.ordersLoadError = "";

    // The delivery fees and governorates (settlements.js, read only); null until loaded.
    this.deliveryFees = null;

    this.overview = null;
    this.overviewState = "loading";
    this.overviewError = "";

    this.accounts = [];
    this.accountsState = "loading";
    this.twoFactor = { enabled: false, requiredByStore: false };
    // The store's own coupons, and the Mooda coupons that work in it (Settings).
    this.coupons = [];
    this.moodaCoupons = [];
    // Deleted, or their last day passed: shown in Back office, not Settings.
    this.archivedCoupons = [];
    this.archivedMoodaCoupons = [];
    this.couponsState = "loading";
    this.editingCouponId = null;
    this.backOfficeView = null;
    this.backOfficeOrders = [];
    this.nextBackOfficeOrdersOffset = null;
    this.backOfficeOrdersState = null;
    this.editingProductId = null;
    this.editingProductStock = null;
    this.editingProductSizes = null;

    this.analytics = null;
    this.analyticsPrevious = null;
  }

  // What the signed-in role may see and do. The API checks the same rules.
  get permissions() {
    const role = this.account.role;
    return {
      pages: [
        "overview",
        "profile",
        "orders",
        "products",
        ...(canSell.includes(role) ? ["events", "discounts"] : []),
        ...(canSettle.includes(role) ? ["settlements"] : []),
        "back-office",
        "analytics",
        "ratings",
        "customers",
        "share",
        "settings",
        ...(ownerAndAdmin.includes(role) ? ["accounts", "activity"] : [])
      ],
      orderWrite: canSell.includes(role),
      productWrite: canSell.includes(role),
      productDelete: ownerAndAdmin.includes(role),
      editStore: ownerAndAdmin.includes(role),
      viewSettlements: canSettle.includes(role),
      viewSalesAnalytics: canSettle.includes(role),
      passwordReset: ownerAndAdmin.includes(role),
      viewActivity: ownerAndAdmin.includes(role),
      manageCoupons: ownerAndAdmin.includes(role)
    };
  }

  can(action) {
    return Boolean(this.permissions[action]);
  }

  product(id) {
    return this.products.find((item) => item.id === id);
  }

  order(reference) {
    return this.orders.find((item) => item.reference === reference);
  }

  renderHeaderAndProfile() {
    document.querySelector("#header-store-name").textContent = this.store.name;
    document.querySelector("#header-workspace-role").textContent =
      `${this.account.name} · ${this.account.role}`;
    document.querySelector("#profile-store-name").textContent = this.store.name;
    document.querySelector("#profile-name").textContent = this.account.name;
    document.querySelector("#profile-email").textContent = this.account.email;
    document.querySelector("#profile-role").textContent = this.account.role;
    document.querySelector("#profile-created").textContent = shortDate(this.account.createdAt);
    document.querySelector("#profile-created").dateTime = this.account.createdAt;
    document.querySelector(".photo-card").hidden = !this.can("editStore");
    for (const form of ["#settings-form", "#pause-form"]) {
      document.querySelector(form).hidden = !this.can("editStore");
    }

    const initials = this.store.name
      .split(/\s+/)
      .slice(0, 2)
      .map((word) => word[0]?.toUpperCase() ?? "")
      .join("");
    document.querySelector(".store-initials").textContent = initials;
    document.querySelector("#profile-photo-initials").textContent = initials;
    for (const selector of ["#header-store-photo", "#profile-store-photo"]) {
      const image = document.querySelector(selector);
      image.hidden = !this.store.photoUrl;
      if (this.store.photoUrl) image.src = this.store.photoUrl;
    }
    document.querySelector(".store-initials").hidden = Boolean(this.store.photoUrl);
    document.querySelector("#profile-photo-initials").hidden = Boolean(this.store.photoUrl);
    document.querySelector("#choose-store-photo").textContent = this.store.photoUrl
      ? "Change photo"
      : "Choose photo";
  }

  render() {
    this.renderHeaderAndProfile();
    this.renderAccounts();
    this.renderOverview();
    this.renderOrderFilterOptions();
    this.renderOrders();
    this.renderProducts();
    this.renderOrderChoices();
    this.renderBackOffice();
  }
}
