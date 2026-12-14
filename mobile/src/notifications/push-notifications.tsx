import Constants from 'expo-constants';
import * as Device from 'expo-device';
import * as Notifications from 'expo-notifications';
import { router, type Href } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import { Platform } from 'react-native';

import { useAuth } from '@/auth/auth-context';
import { useCart } from '@/cart/cart-context';
import { saveCartForReminders } from '@/data/cart-reminders-api';
import { reportAnnouncementTap, savePushDevice } from '@/data/push-api';
import { rememberAnnouncementTap } from '@/notifications/announcement-visit';
import { rememberPushToken, thisPhonesPushToken } from '@/notifications/push-token';
import { useFavorites } from '@/favorites/favorites-context';
import { useOrders } from '@/orders/orders-context';
import { useSettings } from '@/settings/settings-context';

// Notifications that arrive while the app is open show as a banner too.
Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: true,
    shouldShowList: true,
    shouldPlaySound: true,
    shouldSetBadge: false,
  }),
});

// Asks once for permission, then gets this phone's Expo push token; null when not allowed,
// or where there is none (a simulator, or Expo Go on Android).
async function getPushToken(): Promise<string | null> {
  if (Platform.OS === 'android') {
    await Notifications.setNotificationChannelAsync('default', {
      name: 'Mooda',
      importance: Notifications.AndroidImportance.HIGH,
    });
  }
  if (!Device.isDevice) return null;

  let { status } = await Notifications.getPermissionsAsync();
  if (status !== 'granted') ({ status } = await Notifications.requestPermissionsAsync());
  if (status !== 'granted') return null;

  const projectId = Constants.expoConfig?.extra?.eas?.projectId ?? Constants.easConfig?.projectId;
  if (!projectId) return null;
  return (await Notifications.getExpoPushTokenAsync({ projectId })).data;
}

// The app page a notification opens: its data's `url`, such as "/order/…" or "/product/…".
function pageOf(notification: Notifications.Notification): string | null {
  const url = notification.request.content.data?.url;
  return typeof url === 'string' && url.startsWith('/') ? url : null;
}

// A tapped Mooda announcement (its data has `announcementId`): tells the API, for the admin's
// results. Never stops the page from opening.
function reportTap(notification: Notifications.Notification) {
  const id = notification.request.content.data?.announcementId;
  if (typeof id !== 'number') return;
  // The orders placed in this visit count for it.
  rememberAnnouncementTap(id);
  const send = (token: string | null) => {
    if (token) reportAnnouncementTap(id, token).catch(() => {});
  };
  const known = thisPhonesPushToken();
  if (known) send(known);
  // A tap that opened the app: the token isn't known yet.
  else getPushToken().then(send).catch(() => {});
}

// Shows nothing: registers the phone for push notifications and keeps the backend up to date
// with the language, the saved stores and who is signed in; opens the page of a tapped notification.
export default function PushNotifications() {
  const { customer } = useAuth();
  const { language } = useSettings();
  const { storeIds, productIds } = useFavorites();
  const { reload } = useOrders();
  const { items } = useCart();
  const [pushToken, setPushToken] = useState<string | null>(null);
  // The latest `reload`, for the tap listener below, which is set up only once.
  const reloadRef = useRef(reload);
  useEffect(() => {
    reloadRef.current = reload;
  }, [reload]);

  useEffect(() => {
    let current = true;
    getPushToken()
      .then((token) => {
        rememberPushToken(token);
        if (current) setPushToken(token);
      })
      .catch(() => {});
    return () => {
      current = false;
    };
  }, []);

    // Sent a second after the last change, so saving several stores or products in a row sends it once.
  const signInToken = customer?.token;
  const savedStores = [...storeIds].sort().join(',');
  const savedProducts = [...productIds].sort().join(',');
  useEffect(() => {
    if (!pushToken) return;
    const timer = setTimeout(() => {
      const list = (joined: string) => (joined ? joined.split(',') : []);
      savePushDevice(
        pushToken,
        language,
        { storeIds: list(savedStores), productIds: list(savedProducts) },
        signInToken,
      ).catch(() => {});
    }, 1000);
    return () => clearTimeout(timer);
  }, [pushToken, language, savedStores, savedProducts, signInToken]);

  // The cart for the API's smart reminder, two seconds after the last change (also once it's
  // empty, after an order or sign-out). Sent again after the phone is registered above.
  const cartPieces = JSON.stringify(
    items.map((item) => ({ productId: item.productId, size: item.size, color: item.color })),
  );
  useEffect(() => {
    if (!pushToken) return;
    const timer = setTimeout(() => {
      saveCartForReminders(pushToken, JSON.parse(cartPieces)).catch(() => {});
    }, 2000);
    return () => clearTimeout(timer);
  }, [pushToken, cartPieces]);

  // An order's notification means its status changed: load the orders again.
  useEffect(() => {
    const subscription = Notifications.addNotificationReceivedListener((notification) => {
      if (pageOf(notification)?.startsWith('/order/')) reload();
    });
    return () => subscription.remove();
  }, [reload]);

  // A tapped notification opens its page, also when the tap opened the app.
  useEffect(() => {
    function open(notification: Notifications.Notification) {
      reportTap(notification);
      const page = pageOf(notification);
      if (!page) return;
      if (page.startsWith('/order/')) reloadRef.current();
      router.push(page as Href);
    }
    const last = Notifications.getLastNotificationResponse();
    if (last) {
      open(last.notification);
      // So opening the app again later doesn't open this page again.
      Notifications.clearLastNotificationResponseAsync().catch(() => {});
    }
    const subscription = Notifications.addNotificationResponseReceivedListener((response) =>
      open(response.notification),
    );
    return () => subscription.remove();
  }, []);

  return null;
}