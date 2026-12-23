// Seller portal start-up: builds the portal from the page files and wires them up.
// auth-guard.js has already checked the sign-in and put the profile in window.waslCloudProfile.
import { showWhatsAppContact } from "./contact.js";
import { startNewOrderAlerts } from "./new-order-alert.js";
import { SellerNavigation } from "./navigation.js";
import { SellerPortal } from "./portal.js";
import { overviewMethods, bindOverview } from "./overview.js";
import { orderMethods, bindOrders } from "./orders.js";
import { exchangeMethods } from "./exchanges.js";
import { productMethods, bindProducts } from "./products.js";
import { productSheetMethods, bindProductSheet } from "./product-sheet.js";
import { settlementMethods, bindSettlements } from "./settlements.js";
import { backOfficeMethods, bindBackOffice } from "./back-office.js";
import { accountMethods, bindAccounts } from "./accounts.js";
import { settingsMethods, bindSettings } from "./settings.js";
import { activityMethods, bindActivity } from "./activity.js";
import { changePasswordMethods, bindChangePassword } from "./change-password.js";
import { twoFactorMethods, bindTwoFactor } from "./two-factor.js";
import { couponMethods, bindCoupons } from "./coupons.js";
import { bundleDealMethods, bindBundleDeals } from "./bundle-deals.js";
import { bindOrderDetails } from "./order-details.js";
import { analyticsMethods, bindAnalytics } from "./analytics.js";
import { restockMethods, bindRestock } from "./restock.js";
import { ratingsMethods, bindRatings } from "./ratings.js";
import { customerMethods, bindCustomers } from "./customers.js";
import { eventMethods, bindEvents } from "./events.js";
import { flashSaleMethods, bindFlashSales } from "./flash-sales.js";
import { shareStoreMethods, bindShareStore } from "./share-store.js";
import {
  datePicker,
  dateRangePicker,
  monthPicker,
  monthRangePicker
} from "../shared/date-picker.js";
Object.assign(
  SellerPortal.prototype,
  overviewMethods,
  orderMethods,
  exchangeMethods,
  productMethods,
  productSheetMethods,
  settlementMethods,
  backOfficeMethods,
  accountMethods,
  settingsMethods,
  activityMethods,
  changePasswordMethods,
  twoFactorMethods,
  couponMethods,
  bundleDealMethods,
  analyticsMethods,
  restockMethods,
  ratingsMethods,
  customerMethods,
  eventMethods,
  flashSaleMethods,
  shareStoreMethods
);

const navigation = new SellerNavigation();
const portal = new SellerPortal({ profile: window.waslCloudProfile, navigation });

for (const bind of [
  bindOverview,
  bindOrders,
  bindProducts,
  bindProductSheet,
  bindSettlements,
  bindBackOffice,
  bindAccounts,
  bindSettings,
  bindActivity,
  bindChangePassword,
  bindTwoFactor,
  bindCoupons,
  bindBundleDeals,
  bindOrderDetails,
  bindAnalytics,
  bindRestock,
  bindRatings,
  bindCustomers,
  bindEvents,
  bindFlashSales,
  bindShareStore
]) {
  bind(portal);
}

const couponForm = document.querySelector("#coupon-form");
datePicker(document.querySelector("#settlement-report-date"));
datePicker(document.querySelector("#pause-until"), { placeholder: "Choose the day" });
dateRangePicker(couponForm.elements.startsOn, couponForm.elements.endsOn, {
  placeholder: "Any time"
});
dateRangePicker(
  document.querySelector("#activity-from"),
  document.querySelector("#activity-to"),
  { placeholder: "All dates", withTime: true }
);
monthPicker(document.querySelector("#analytics-month"));
dateRangePicker(
  document.querySelector("#flash-sale-starts"),
  document.querySelector("#flash-sale-ends"),
  { placeholder: "Choose when", withTime: true }
);
monthRangePicker(
  document.querySelector("#analytics-from-month"),
  document.querySelector("#analytics-to-month")
);

navigation.start(portal.permissions.pages);
portal.render();
portal.loadStorePhoto();
portal.loadSettings();
portal.loadDeliveryFees();
portal.loadProducts();
portal.loadCategories();
portal.loadOrders();
portal.loadOverview();
portal.loadAccounts();
portal.loadTwoFactor();
portal.loadCoupons();
portal.loadBundleDeals();
// "Today" on the overview starts again at midnight.
function scheduleMidnightRefresh() {
  const now = new Date();
  const nextMidnight = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
  window.setTimeout(
    () => {
      portal.loadOverview({ background: true });
      scheduleMidnightRefresh();
    },
    nextMidnight.getTime() - now.getTime() + 50
  );
}
scheduleMidnightRefresh();

// Keeps the 24-hour lists current while the page stays open.
window.setInterval(() => portal.render(), 60_000);
// New orders (from the Mooda app too) show without reloading the page.
window.setInterval(() => portal.checkNewOrders(), 30_000);
document.addEventListener("visibilitychange", () => {
  if (document.hidden) return;
  portal.render();
  portal.checkNewOrders();
});
// Opening Orders or Overview checks for new orders straight away.
for (const page of ["orders", "overview"]) {
  document
    .querySelector(`.nav-button[data-page="${page}"]`)
    ?.addEventListener("click", () => portal.checkNewOrders());
}

showWhatsAppContact(window.waslCloudProfile?.storeName);

// A chime, a desktop notification and "(3) Mooda Seller" in the tab when New orders arrive.
startNewOrderAlerts({
  whenArrived: () => {
    portal.checkNewOrders();
    portal.loadOverview({ background: true });
  }
});
