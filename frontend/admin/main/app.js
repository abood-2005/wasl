import { StoreListView } from "./store-list.js";
import { StoreDetailsView } from "./store-details.js";
import { DemoAccountService } from "./demo-account-service.js";
import { DemoStoreService } from "./demo-store-service.js";
import { SubscriptionService } from "./subscribtion-service.js";
import { SubscriptionListView } from "./subscribtion-list.js";
import { ReceiptView } from "./receipt-view.js";
import { ActivityService } from "./activity-services.js";
import { ActivityLogView } from "./activity-log-view.js";
import { OverviewService } from "./overview-service.js";
import { OverviewView } from "./overview-view.js";
import { StoreFormView } from "./store-form-view.js";
import { AdminProfileView } from "./profile-view.js";
import { DatabasePreviewView } from "./database-preview-view.js";
import { ApiOrderPreviewView } from "./api-order-preview-view.js";
import { apiRequest } from "../api.js";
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
      button.classList.toggle(
        "is-active",
        button.dataset.page === pageName
      );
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

const demoStores = [
  {
    id: "demo-store-1",
    name: "Demo Store",
    owner: "Demo Owner",
    createdAt: "2026-10-14",
    subscription: {
      startedAt: "2026-10-14",
      paidCycleIndex: 0,
      paidAt: "2026-10-14",
      amountIqd: 25000
    },
    accounts: [
      {
        name: "Demo Owner",
        email: "owner@demo.test",
        role: "Owner",
        blocked: false
      },
      {
        name: "Demo Seller",
        email: "seller@demo.test",
        role: "Seller",
        blocked: false
      },
      {
        name: "Demo Accountant",
        email: "accountant@demo.test",
        role: "Accountant",
        blocked: false
      }
    ]
  }
];

const accountService = new DemoAccountService();
const storeService = new DemoStoreService(demoStores);
const activityService = new ActivityService();

activityService.record(
  demoStores[0],
  "System",
  "Demo started",
  "Activity logging is ready for this store."
);

const activityLogView = new ActivityLogView(
  document.querySelector("#activity-store-filter"),
  document.querySelector("#activity-table-body"),
  activityService
);

activityLogView.render(storeService.listStores());
const storeDetailsView = new StoreDetailsView(
  document.querySelector("#store-details"),
  accountService,
  (store) => {
    const confirmed = window.confirm(
      `Delete "${store.name}" from active views? The store and its accounts will remain searchable in Database.`
    );

    if (!confirmed) return;

    const deleted = storeService.deleteStore(store.id);
    if (!deleted) {
      window.alert("Store was not found.");
      return;
    }

    activityService.record(
      store,
      "Admin",
      "Store deleted",
      "The store was removed from active views and kept in Database."
    );

    storeDetailsView.hide();
    receiptView.hide();
    storeListView.render(storeService.listStores());
    subscriptionListView.render(storeService.listStores());
    activityLogView.render(storeService.listStores());
    databasePreviewView.render();
    refreshOverview();
  },
  (store, action, details) => {
    storeService.save();
    storeListView.render(storeService.listStores());
    activityService.record(store, "Admin", action, details);
    activityLogView.render(storeService.listStores());
    databasePreviewView.render();
  }
);

const storeListView = new StoreListView(
  document.querySelector("#store-table-body"),
  document.querySelector("#store-search"),
  (store) => storeDetailsView.show(store)

  
);

const subscriptionService = new SubscriptionService();
const overviewService = new OverviewService();
const overviewView = new OverviewView(
  document.querySelector('[data-view="overview"]')
);

function refreshOverview() {
  const summary = overviewService.summarize(
    storeService.listStores(),
    subscriptionService
  );

  overviewView.render(summary);
}

document.querySelector('[data-page="overview"]').addEventListener(
  "click",
  refreshOverview
);

refreshOverview();
const receiptView = new ReceiptView(
  document.querySelector("#receipt-panel")
);

const subscriptionStatusFilter = document.querySelector("#subscription-status-filter");
subscriptionStatusFilter.value = "Not paid";

const subscriptionListView = new SubscriptionListView(
  document.querySelector("#subscription-table-body"),
  subscriptionService,
  (store) => {
    const summary = subscriptionService.getSummary(store.subscription);
    const markPaid = summary.status !== "Paid";

    subscriptionService.setPaid(store.subscription, markPaid);
    storeService.save();

    activityService.record(
      store,
      "Admin",
      "Subscription status changed",
      markPaid ? "Marked paid." : "Marked not paid."
    );

    receiptView.hide();
    subscriptionListView.render(storeService.listStores());
    activityLogView.render(storeService.listStores());
  },
  (store) => {
    const summary = subscriptionService.getSummary(store.subscription);

    receiptView.show({
      storeName: store.name,
      ownerName: store.owner,
      amountIqd: store.subscription.amountIqd,
      paymentDate: store.subscription.paidAt,
      nextPaymentDate: summary.dueDate
    });
  },
  subscriptionStatusFilter,
  document.querySelector("#subscription-search")
);

subscriptionListView.render(storeService.listStores());
subscriptionStatusFilter.addEventListener("change", () => subscriptionListView.render(storeService.listStores()));
document.querySelector("#subscription-search").addEventListener("input", () => subscriptionListView.render(storeService.listStores()));

window.setInterval(() => {
  subscriptionListView.render(storeService.listStores());
  refreshOverview();
}, 60_000);
storeListView.render(storeService.listStores());
document.querySelector("#store-search").addEventListener("input", () =>
  storeListView.render(storeService.listStores())
);

const storeFormView = new StoreFormView(
  document.querySelector("#store-form"),
  document.querySelector("#show-store-form"),
  document.querySelector("#cancel-store-form"),
  (data) => {
    const result = storeService.createStore(data);

    if (result.ok) {
      activityService.record(
        result.store,
        "Admin",
        "Store created",
        `Owner account: ${result.store.accounts[0].email}`
      );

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
    name: "Wasl Admin",
    email: "admin@wasl.local",
    role: "Platform admin",
    initials: "WA"
  },
  document.querySelector("#header-profile")
);

adminProfileView.render();
document.querySelector('[data-page="profile"]').addEventListener("click", () => adminProfileView.renderPasswordTargets());
let databaseStores = [];

const databasePreviewView = new DatabasePreviewView(
  document.querySelector('[data-view="database"]'),
  () => databaseStores
);

document.querySelector('[data-page="database"]').addEventListener(
  "click",
  async () => {
    databasePreviewView.storeSection.hidden = true;
    databasePreviewView.accountSection.hidden = true;
    databasePreviewView.message.hidden = false;
    databasePreviewView.message.textContent = "Loading database records...";

    try {
      const stores = await apiRequest("/api/admin/stores");
      if (!Array.isArray(stores)) throw new Error("Unexpected response");
      databaseStores = stores;
      databasePreviewView.render();
    } catch (error) {
      databaseStores = [];
      databasePreviewView.storeSection.hidden = true;
      databasePreviewView.accountSection.hidden = true;
      databasePreviewView.message.hidden = false;
      databasePreviewView.message.textContent =
        error.status === 401
          ? "Session expired. Refresh the page and sign in again."
          : "Could not load database records. Try opening Database again.";
    }
  }
);

databasePreviewView.render();

databasePreviewView.render();
const apiOrderPreviewView = new ApiOrderPreviewView(
  document.querySelector("#api-order-form"),
  document.querySelector("#api-request-preview"),
  document.querySelector("#copy-api-request")
);
