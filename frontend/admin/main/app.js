import { StoreListView } from "./store-list.js";
import { StoreDetailsView } from "./store-details.js";
import { SubscriptionListView } from "./subscription-list.js";
import { ReceiptView } from "./receipt-view.js";
import { ActivityService } from "./activity-services.js";
import { ActivityLogView } from "./activity-log-view.js";
import { OverviewService } from "./overview-service.js";
import { OverviewView } from "./overview-view.js";
import { StoreFormView } from "./store-form-view.js";
import { AdminProfileView } from "./profile-view.js";
import { AdminTwoFactorView } from "./two-factor-view.js";
import { DatabasePreviewView } from "./database-preview-view.js";
import { apiRequest } from "../api.js";
import { CloudStoreService } from "./cloud-store-service.js";
import { CouponsView } from "./coupons-view.js";
import { AnalyticsView } from "./analytics-view.js";
import { MoneyReportView } from "./money-report-view.js";
import { SearchReportView } from "./search-report-view.js";
import { SignupSourcesView } from "./signup-sources-view.js";
import { SecurityView } from "./security-view.js";
import { CustomersView } from "./customers-view.js";
import { StoreHealthView } from "./store-health-view.js";
import { ProductsView } from "./products-view.js";
import { CommentsView } from "./comments-view.js";
import { AnnouncementsView } from "./announcements-view.js";
import { BannersView } from "./banners-view.js";
import { FlashSalesView } from "./flash-sales-view.js";
import { EventsView } from "./events-view.js";
import { OrdersView } from "./orders-view.js";
import { ExchangesView } from "./exchanges-view.js";
import { CategoriesView } from "./categories-view.js";
import { LaunchView } from "./launch-view.js";
import { dateRangePicker } from "../shared/date-picker.js";
class AdminNavigation {
  constructor(buttons, pages) {
    this.buttons = buttons;
    this.pages = pages;
  }

  start() {
    this.buttons.forEach((button) => {
      button.addEventListener("click", () => {
        this.showPage(button.dataset.page);
      });
    });

    this.showPage("overview");
  }

  showPage(pageName) {
    this.buttons.forEach((button) => {
      button.classList.toggle("is-active", button.dataset.page === pageName);
    });

    this.pages.forEach((page) => {
      page.hidden = page.dataset.view !== pageName;
    });
  }
}

const navigation = new AdminNavigation(
  document.querySelectorAll(".nav-button"),
  document.querySelectorAll("[data-view]")
);

navigation.start();

const storeService = new CloudStoreService();
const accountService = storeService;
const activityService = new ActivityService();

const activityLogView = new ActivityLogView(
  document.querySelector("#activity-store-filter"),
  document.querySelector("#activity-table-body"),
  activityService
);

const activityStoreFilter = document.querySelector("#activity-store-filter");
const activityFromInput = document.querySelector("#activity-from");
const activityToInput = document.querySelector("#activity-to");
const activityApplyButton = document.querySelector("#activity-apply");
const activityClearButton = document.querySelector("#activity-clear");
const activityMessage = document.querySelector("#activity-filter-message");
dateRangePicker(activityFromInput, activityToInput, {
  placeholder: "All dates",
  withTime: true
});
const couponForm = document.querySelector("#coupon-form");
dateRangePicker(couponForm.elements.startsOn, couponForm.elements.endsOn, {
  placeholder: "Any time"
});

async function loadActivityLog() {
  const fromAt = activityFromInput.value;
  const toAt = activityToInput.value;

  if (fromAt && toAt && fromAt > toAt) {
    activityMessage.textContent = "From must be before To.";
    return false;
  }

  activityLogView.renderRows();
  activityLogView.renderRows();
  activityLoadMoreButton.hidden = true;
  const controls = [
    activityStoreFilter,
    activityFromInput,
    activityToInput,
    activityApplyButton,
    activityClearButton
  ];
  controls.forEach((control) => {
    control.disabled = true;
  });
  activityMessage.textContent = "Loading activity...";

  try {
    await activityService.load({
      storeId: activityStoreFilter.value,
      fromAt,
      toAt
    });
    activityLogView.render(storeService.listAllStores());

    showActivityCount();
    return true;
  } catch (error) {
    activityMessage.textContent = error.message || "Could not load activity.";
    return false;
  } finally {
    controls.forEach((control) => {
      control.disabled = false;
    });
  }
}

function showActivityCount() {
  const count = activityService.list().length;
  activityLoadMoreButton.hidden = !activityService.hasMore;
  activityMessage.textContent = activityService.hasMore
    ? `Showing the newest ${count} entries.`
    : `${count} matching entries.`;
}

// The next 40 older entries, with the same store and dates as the list on screen.
const activityLoadMoreButton = document.querySelector("#activity-load-more");
activityLoadMoreButton.addEventListener("click", async () => {
  activityLoadMoreButton.disabled = true;
  try {
    await activityService.loadMore();
    activityLogView.renderRows();
    showActivityCount();
  } catch (error) {
    activityMessage.textContent = error.message || "Could not load more activity.";
  } finally {
    activityLoadMoreButton.disabled = false;
  }
});

activityLogView.render(storeService.listStores());

document.querySelector('[data-page="activity"]').addEventListener("click", loadActivityLog);
activityStoreFilter.addEventListener("change", loadActivityLog);
activityApplyButton.addEventListener("click", loadActivityLog);
activityClearButton.addEventListener("click", () => {
  activityFromInput.value = "";
  activityToInput.value = "";
  loadActivityLog();
});

const activityDeleteButton = document.querySelector("#activity-delete-selected");
const activityDeleteDialog = document.querySelector("#activity-delete-dialog");
const activityDeleteForm = document.querySelector("#activity-delete-form");
const activityDeleteCount = document.querySelector("#activity-delete-count");
const activityDeletePassword = document.querySelector("#activity-delete-password");
const activityDeleteError = document.querySelector("#activity-delete-error");
const activityDeleteCancel = document.querySelector("#activity-delete-cancel");
const activityDeleteConfirm = document.querySelector("#activity-delete-confirm");

let activityDeleteIds = [];
let activityDeleting = false;

activityDeleteButton.addEventListener("click", () => {
  activityDeleteIds = activityLogView.selectedIds();
  if (activityDeleteIds.length === 0) return;

  activityDeleteCount.textContent = String(activityDeleteIds.length);
  activityDeleteError.textContent = "";
  activityDeletePassword.value = "";
  activityDeleteDialog.showModal();
  activityDeletePassword.focus();
});

activityDeleteCancel.addEventListener("click", () => {
  activityDeleteDialog.close();
});

activityDeleteDialog.addEventListener("cancel", (event) => {
  if (activityDeleting) event.preventDefault();
});

activityDeleteDialog.addEventListener("close", () => {
  activityDeletePassword.value = "";
  activityDeleteError.textContent = "";
  activityDeleteIds = [];
});

activityDeleteForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (activityDeleting || activityDeleteIds.length === 0) return;

  activityDeleting = true;
  activityDeleteCancel.disabled = true;
  activityDeleteConfirm.disabled = true;

  try {
    const result = await activityService.deleteSelected(
      activityDeleteIds,
      activityDeletePassword.value
    );

    activityDeleteDialog.close();
    activityDeleteButton.disabled = true;

    if (await loadActivityLog()) {
      activityMessage.textContent = `Permanently deleted ${result.deleted} activity log(s).`;
    }
  } catch (error) {
    activityDeleteError.textContent = error.message || "Could not delete the selected logs.";
    activityDeletePassword.value = "";
    activityDeletePassword.focus();
  } finally {
    activityDeleting = false;
    activityDeleteCancel.disabled = false;
    activityDeleteConfirm.disabled = false;
  }
});

const storeDetailsView = new StoreDetailsView(
  document.querySelector("#store-details"),
  accountService,
  async (store) => {
    const confirmed = window.confirm(
      `Delete "${store.name}" from active views? The store and its accounts will remain searchable in Database.`
    );
    if (!confirmed) return;

    try {
      const deleted = await storeService.deleteStore(store.id);
      if (deleted === false) {
        window.alert("Store was not found.");
        return;
      }

      // The API records "Store deleted" in the activity log.
      storeDetailsView.hide();
      receiptView.hide();
      storeListView.render(storeService.listStores());
      subscriptionListView.render(storeService.listStores());
      activityLogView.render(storeService.listStores());
      databasePreviewView.render();
      refreshOverview();
    } catch (error) {
      window.alert(error.message || "Could not delete the store.");
    }
  },
  // Account changes: the API saves them and records them in the activity log.
  () => {
    storeListView.render(storeService.listStores());
    subscriptionListView.render(storeService.listStores());
    activityLogView.render(storeService.listStores());
    databasePreviewView.render();
    refreshOverview();
  },
  // The store's area: the API saves it and records "Store area changed".
  async (store, area) => {
    await storeService.setArea(store.id, area);
    activityLogView.render(storeService.listStores());
    databasePreviewView.render();
    return storeService.listAllStores().find((item) => item.id === store.id);
  }
);

const storeListView = new StoreListView(
  document.querySelector("#store-table-body"),
  document.querySelector("#store-search"),
  (store) => storeDetailsView.show(store)
);

const overviewService = new OverviewService();
const overviewView = new OverviewView(document.querySelector('[data-view="overview"]'));

function refreshOverview() {
  const summary = overviewService.summarize(storeService.listStores());

  overviewView.render(summary);
}


// Opening these pages downloads the store list again, so they show what
// changed since (new stores, payments, accounts, today's orders).
for (const page of ["overview", "stores", "subscriptions"]) {
  document
    .querySelector(`[data-page="${page}"]`)
    .addEventListener("click", () => loadStoresFromCloud());
}

refreshOverview();
const receiptView = new ReceiptView(document.querySelector("#receipt-panel"));

const subscriptionStatusFilter = document.querySelector("#subscription-status-filter");
subscriptionStatusFilter.value = "Not paid";

const subscriptionListView = new SubscriptionListView(
  document.querySelector("#subscription-table-body"),
  async (store) => {
    const markPaid = store.subscriptionStatus.status !== "Paid";

    try {
      await storeService.setSubscriptionPaid(store, markPaid);

      receiptView.hide();
      subscriptionListView.render(storeService.listStores());
      activityLogView.render(storeService.listStores());
      refreshOverview();
    } catch (error) {
      window.alert(error.message || "Could not change the payment status.");
    }
  },
  (store) => {
    receiptView.show({
      storeName: store.name,
      ownerName: store.owner,
      amountIqd: store.subscription.amountIqd,
      paymentDate: store.subscription.paidAt,
      nextPaymentDate: store.subscriptionStatus.dueDate
    });
  },
  subscriptionStatusFilter,
  document.querySelector("#subscription-search")
);

subscriptionListView.render(storeService.listStores());
subscriptionStatusFilter.addEventListener("change", () =>
  subscriptionListView.render(storeService.listStores())
);
document
  .querySelector("#subscription-search")
  .addEventListener("input", () => subscriptionListView.render(storeService.listStores()));

// The API works out "days left" with today's date, so reload now and then
// to keep it current when the page stays open past midnight.
window.setInterval(() => loadStoresFromCloud({ background: true }), 10 * 60_000);
storeListView.render(storeService.listStores());
document
  .querySelector("#store-search")
  .addEventListener("input", () => storeListView.render(storeService.listStores()));

// Wires up the Add store form; nothing else needs to keep it.
new StoreFormView(
  document.querySelector("#store-form"),
  document.querySelector("#show-store-form"),
  document.querySelector("#cancel-store-form"),
  async (data) => {
    const result = await storeService.createStore(data);

    if (result.ok) {
      // The API records "Store created" in the activity log.
      storeListView.render(storeService.listStores());
      subscriptionListView.render(storeService.listStores());
      activityLogView.render(storeService.listStores());
      databasePreviewView.render();
      refreshOverview();
    }

    return result;
  }
);

const adminProfileView = new AdminProfileView(
  document.querySelector('[data-view="profile"]'),
  {
    name: "Mooda Admin",
    email: "Loading...",
    role: "Platform admin",
    initials: "MA"
  },
  document.querySelector("#header-profile")
);

adminProfileView.render();

apiRequest("/api/auth/me")
  .then((admin) => {
    adminProfileView.profile.email = admin.email || "Unavailable";
    adminProfileView.render();
  })
  .catch(() => {
    adminProfileView.profile.email = "Unavailable";
    adminProfileView.render();
  });

const twoFactorView = new AdminTwoFactorView(document.querySelector("#two-factor-card"));
twoFactorView.load();

document.querySelector('[data-page="profile"]').addEventListener("click", () => {
  adminProfileView.renderPasswordTargets();
  twoFactorView.load();
});
let databaseStores = [];
let databaseCoupons = [];

const databasePreviewView = new DatabasePreviewView(
  document.querySelector('[data-view="database"]'),
  () => databaseStores,
  () => databaseCoupons,
  async (store, account) => {
    await storeService.restoreAccount(store, account);
    databaseStores = storeService.listAllStores();
    databasePreviewView.render();
    storeListView.render(storeService.listStores());
    subscriptionListView.render(storeService.listStores());
    refreshOverview();
  },
  async (store) => {
    await storeService.restoreStore(store.id);
    databaseStores = storeService.listAllStores();
    databasePreviewView.render();
    storeListView.render(storeService.listStores());
    subscriptionListView.render(storeService.listStores());
    refreshOverview();
  },
  async (store, confirmName) => {
    const result = await storeService.deleteStoreForever(store.id, confirmName);
    databaseStores = storeService.listAllStores();
    databasePreviewView.render();
    refreshOverview();
    return result;
  },
  async (store, confirmName, what) => {
    const result = await storeService.wipeTestData(store.id, confirmName, what);
    databaseStores = storeService.listAllStores();
    databasePreviewView.render();
    refreshOverview();
    return result;
  },
  async (store, account) => {
    await storeService.deleteAccountForever(store, account);
    databaseStores = storeService.listAllStores();
    databasePreviewView.render();
  }
);

document.querySelector('[data-page="database"]').addEventListener("click", async () => {
  databasePreviewView.storeSection.hidden = true;
  databasePreviewView.accountSection.hidden = true;
  databasePreviewView.couponSection.hidden = true;
  databasePreviewView.message.hidden = false;
  databasePreviewView.message.textContent = "Loading database records...";

  try {
    const [stores, coupons] = await Promise.all([
      apiRequest("/api/admin/stores"),
      apiRequest("/api/admin/coupons")
    ]);
    if (!Array.isArray(stores) || !Array.isArray(coupons?.archivedItems)) {
      throw new Error("Unexpected response");
    }
    databaseStores = stores;
    databaseCoupons = coupons.archivedItems;
    databasePreviewView.render();
  } catch (error) {
    databaseStores = [];
    databaseCoupons = [];
    databasePreviewView.storeSection.hidden = true;
    databasePreviewView.accountSection.hidden = true;
    databasePreviewView.couponSection.hidden = true;
    databasePreviewView.message.hidden = false;
    databasePreviewView.message.textContent =
      error.status === 401
        ? "Session expired. Refresh the page and sign in again."
        : "Could not load database records. Try opening Database again.";
  }
});

databasePreviewView.render();

async function loadStoresFromCloud({ background = false } = {}) {
  try {
    await storeService.load({ background });
    storeListView.render(storeService.listStores());
    subscriptionListView.render(storeService.listStores());
    activityLogView.render(storeService.listAllStores());
    refreshOverview();
  } catch (error) {
    window.alert(error.message || "Could not load stores from Railway.");
  }
}

loadStoresFromCloud();

const couponsView = new CouponsView(
  document.querySelector('[data-view="coupons"]'),
  () => storeService.listStores(),
  document.querySelector('[data-view="settlements"]')
);
document.querySelector('[data-page="coupons"]').addEventListener("click", () => {
  couponsView.load();
});

const analyticsView = new AnalyticsView(document.querySelector('[data-view="analytics"]'));
const searchReportView = new SearchReportView(document.querySelector('[data-view="analytics"]'));
const signupSourcesView = new SignupSourcesView(
  document.querySelector('[data-view="analytics"]')
);
// Fresh numbers each time the page is opened.
document.querySelector('[data-page="analytics"]').addEventListener("click", () => {
  analyticsView.load();
  searchReportView.load();
  signupSourcesView.load();
});

// Settlements: what Mooda owes stores and the payments to them (coupons-view.js), and money
// by month or week (money-report-view.js).
const moneyReportView = new MoneyReportView(document.querySelector('[data-view="settlements"]'));
document.querySelector('[data-page="settlements"]').addEventListener("click", () => {
  couponsView.load(false);
  moneyReportView.load();
});

const securityView = new SecurityView(document.querySelector('[data-view="security"]'));
// Fresh lists each time the page is opened.
document
  .querySelector('[data-page="security"]')
  .addEventListener("click", () => securityView.load());

// App customers: search, their orders, block, delete (customers-view.js).
const customersView = new CustomersView(document.querySelector('[data-view="customers"]'));
document
  .querySelector('[data-page="customers"]')
  .addEventListener("click", () => customersView.load());

// Launch day: loaded when opened, then every minute while it stays open (launch-view.js).
const launchView = new LaunchView(document.querySelector('[data-view="launch"]'));
document.querySelector('[data-page="launch"]').addEventListener("click", () => launchView.open());

// Store health, Products and Comments: loaded when their page is opened.
const storeHealthView = new StoreHealthView(document.querySelector('[data-view="store-health"]'));
document
  .querySelector('[data-page="store-health"]')
  .addEventListener("click", () => storeHealthView.load());
const productsView = new ProductsView(document.querySelector('[data-view="products"]'));
document
  .querySelector('[data-page="products"]')
  .addEventListener("click", () => productsView.open());
const commentsView = new CommentsView(document.querySelector('[data-view="comments"]'));
document
  .querySelector('[data-page="comments"]')
  .addEventListener("click", () => commentsView.open());

// Announcements: a push notification to every phone (announcements-view.js).
const announcementsView = new AnnouncementsView(
  document.querySelector('[data-view="announcements"]'),
  document.querySelector('[data-view="database"]')
);
databasePreviewView.onShowAnnouncements = () => announcementsView.load();
document
  .querySelector('[data-page="announcements"]')
  .addEventListener("click", () => announcementsView.open());

// Home banners: pictures at the top of the app's Home page (banners-view.js).
const bannersView = new BannersView(document.querySelector('[data-view="banners"]'));
document.querySelector('[data-page="banners"]').addEventListener("click", () => bannersView.open());
// The switch for Home's "Flash sale" row, on the same page (flash-sales-view.js).
const flashSalesView = new FlashSalesView(document.querySelector('[data-view="banners"]'));
document
  .querySelector('[data-page="banners"]')
  .addEventListener("click", () => flashSalesView.open());

// Events: products sellers ask to show in an event, approved here (events-view.js).
const eventsView = new EventsView(document.querySelector('[data-view="events"]'));
document.querySelector('[data-page="events"]').addEventListener("click", () => eventsView.open());

// Find an order by reference (orders-view.js) and the product categories (categories-view.js).
new OrdersView(document.querySelector('[data-view="orders"]'));
// Each store's exchange rule, on the Orders page (exchanges-view.js).
const exchangesView = new ExchangesView(document.querySelector('[data-view="orders"]'));
document.querySelector('[data-page="orders"]').addEventListener("click", () => exchangesView.load());
const categoriesView = new CategoriesView(document.querySelector('[data-view="categories"]'));
document
  .querySelector('[data-page="categories"]')
  .addEventListener("click", () => categoriesView.load());
