import { DarkTheme, DefaultTheme, LocaleProvider, Stack, ThemeProvider, usePathname } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { useEffect } from 'react';
import { StyleSheet, View } from 'react-native';

import { trackScreen } from '@/analytics/analytics';
import { AuthProvider } from '@/auth/auth-context';
import { CartProvider } from '@/cart/cart-context';
import { AddressesProvider } from '@/checkout/addresses-context';
import CartButton from '@/components/cart-button';
import OfflineBanner from '@/components/offline-banner';
import OpeningScreen from '@/components/opening-screen';
import FirstTour from '@/components/first-tour';
import { PeekOverlay, PeekProvider } from '@/components/photo-peek';
import { FavoritesProvider } from '@/favorites/favorites-context';
import PushNotifications from '@/notifications/push-notifications';
import { RecentlyViewedProvider } from '@/history/recently-viewed-context';
import { OrdersProvider } from '@/orders/orders-context';
import { SettingsProvider, useSettings } from '@/settings/settings-context';
import { glassHeader } from '@/utils/glass-header';

export default function RootLayout() {
  return (
    <SettingsProvider>
      <AuthProvider>
        <FavoritesProvider>
          <RecentlyViewedProvider>
            <CartProvider>
              <AddressesProvider>
                <OrdersProvider>
                  <PeekProvider>
                    <AppNavigator />
                  </PeekProvider>
                </OrdersProvider>
              </AddressesProvider>
            </CartProvider>
          </RecentlyViewedProvider>
        </FavoritesProvider>
      </AuthProvider>
    </SettingsProvider>
  );
}

function AppNavigator() {
  const { isDark, isRTL, colors, t } = useSettings();
  // Each page opened, for the analytics (src/analytics/analytics.ts).
  const pathname = usePathname();
  useEffect(() => {
    trackScreen(pathname);
  }, [pathname]);
  const base = isDark ? DarkTheme : DefaultTheme;
  const navigationTheme = {
    ...base,
    colors: {
      ...base.colors,
      primary: colors.tint,
      background: colors.background,
      card: colors.background,
      text: colors.text,
      border: colors.border,
    },
  };
  // With the direction set to right-to-left, React Native flips textAlign 'left' to the right side,
  // so the screens use textAlign 'left' to mean "where the line starts" in both languages.
  const direction = isRTL ? 'rtl' : 'ltr';
  const noCart = { headerRight: () => null };

  return (
    <ThemeProvider value={navigationTheme}>
      <LocaleProvider direction={direction}>
        <View style={[styles.root, { direction }]}>
          <StatusBar style={isDark ? 'light' : 'dark'} />
          <PushNotifications />
          {/* "minimal" shows only the back arrow, without the previous screen's name.
              Every page with a top bar shows the cart button on it. */}
          <Stack
            screenOptions={{
              headerShadowVisible: false,
              headerBackButtonDisplayMode: 'minimal',
              headerRight: () => <CartButton />,
              // iOS 26: glass over the page; each page starts below it (utils/glass-header.ts).
              headerTransparent: glassHeader,
            }}>
            <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
            <Stack.Screen name="sign-in" options={{ title: '', ...noCart }} />
            <Stack.Screen name="product/[id]" options={{ title: '' }} />
            {/* The store page draws its own buttons, the cart included, on top of the store's photo. */}
            <Stack.Screen name="store/[id]" options={{ headerShown: false }} />
            {/* The cart slides up as a sheet: most of the screen first, full height when pulled up.
                Android shows it as a full page instead. */}
            <Stack.Screen
              name="cart"
              options={{
                headerShown: false,
                presentation: 'formSheet',
                sheetAllowedDetents: [0.8, 1],
                sheetGrabberVisible: true,
                sheetCornerRadius: 28,
              }}
            />
            <Stack.Screen name="checkout" options={{ title: t('checkout'), ...noCart }} />
            <Stack.Screen name="orders" options={{ title: t('myOrders') }} />
            <Stack.Screen name="order/[id]" options={{ title: t('orderDetails') }} />
            <Stack.Screen name="exchange/[id]" options={{ title: t('exchangeTitle') }} />
            <Stack.Screen name="recently-viewed" options={{ title: t('recentlyViewed') }} />
            <Stack.Screen name="section/[kind]" options={{ title: '' }} />
            <Stack.Screen name="event/[id]" options={{ title: '' }} />
            <Stack.Screen name="reviews/[id]" options={{ title: t('reviewsTitle') }} />
            <Stack.Screen name="points" options={{ title: t('moodaPoints') }} />
            <Stack.Screen name="invite" options={{ title: t('inviteFriend') }} />
            <Stack.Screen name="addresses" options={{ title: t('savedAddresses') }} />
            <Stack.Screen name="faq" options={{ title: t('helpFaq') }} />
            {/* The assistant draws its own top bar, so the keyboard lifts the message box correctly. */}
            <Stack.Screen name="assistant" options={{ headerShown: false }} />
          </Stack>
          {/* Holding a product card shows its photo here, over every screen. */}
          <PeekOverlay />
          <OfflineBanner />
          {/* The first time the app opens: a short tour of its main parts. */}
          <FirstTour />
          {/* Last, so it covers everything while the app opens. */}
          <OpeningScreen />
        </View>
      </LocaleProvider>
    </ThemeProvider>
  );
}

const styles = StyleSheet.create({
  root: {
    flex: 1,
  },
});