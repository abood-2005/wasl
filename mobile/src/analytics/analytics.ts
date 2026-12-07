import PostHog from 'posthog-react-native';

// Usage analytics with PostHog (EU server): which pages are opened and the steps to an order, so
// we can see where people stop. Only the events below are sent, never names, phone numbers,
// addresses or what is typed; a signed-in customer is known by their customer id only.
// Off when EXPO_PUBLIC_POSTHOG_KEY isn't set (builds get it from expo.dev, Expo Go from
// .env.local): the test project's key in test, the production project's in the store builds.
const key = process.env.EXPO_PUBLIC_POSTHOG_KEY;
const host = process.env.EXPO_PUBLIC_POSTHOG_HOST ?? 'https://eu.i.posthog.com';

const client = key
  ? new PostHog(key, {
      host,
      // "Application Opened", "Application Installed" and the others: how often the app is used.
      captureAppLifecycleEvents: true,
      // Feature flags aren't used.
      preloadFeatureFlags: false,
    })
  : null;

// The events and what each one carries (ids, counts and amounts only).
type Events = {
  product_viewed: { product_id: string };
  cart_item_added: { product_id: string; quantity: number; has_size: boolean; has_color: boolean };
  checkout_started: { store_id: string };
  order_placed: {
    store_id: string;
    line_count: number;
    item_quantity: number;
    total: number;
    has_coupon: boolean;
    points_used: number;
  };
  order_failed: { store_id: string; reason: string };
  order_cancelled: { item_quantity: number };
  order_rated: { store_rating: number; rated_product_count: number; with_photo: boolean };
  sign_in_completed: { is_new_customer: boolean; return_to_checkout: boolean };
  favorite_updated: { favorite_type: 'product' | 'store'; action: 'saved' | 'removed'; favorite_id: string };
  photo_search_completed: { product_count: number };
  stock_alert_added: { product_id: string };
  assistant_answered: { request_type: 'text' | 'photo'; product_count: number; order_count: number };
};

export function track<E extends keyof Events>(event: E, properties: Events[E]) {
  client?.capture(event, properties);
}

// The page now on screen, like /product/123 (ids only, nothing the customer typed).
export function trackScreen(path: string) {
  client?.screen(path);
}

// After signing in: the customer's id (never the phone number or name).
export function identifyCustomer(customerId: string) {
  if (customerId) client?.identify(customerId);
}

// On sign-out and account deletion: the next person on this phone starts as someone new.
export function forgetCustomer() {
  client?.reset();
}
