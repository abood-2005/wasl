import { useEffect, useRef, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { WebView, type WebViewMessageEvent } from 'react-native-webview';

import { API_URL } from '@/data/api-client';
import { useSettings } from '@/settings/settings-context';

// Cloudflare Turnstile (backend/turnstile.py): checks that a person, not a script, asks for a sign-in code.
// The API's check page runs in this small WebView, usually unseen: Cloudflare shows its box (one tap) only when
// it isn't sure. The page gives a one-time token, sent with the phone number (requestCode in auth-api.ts).
// A token works once: give this a new `key` after every code request, for a new one.
// 'ready' with no token: the check is off on this server, or couldn't load; the API then decides.
export type CheckState = { status: 'waiting' } | { status: 'ready'; token: string | null };

const PAGE = `${API_URL}/api/customer/auth/check`;
// With no token and no box shown by then, the code is asked for without one.
const GIVE_UP_MS = 20000;
const BOX_HEIGHT = 72;

type PageMessage =
  | { type: 'token'; token: string }
  | { type: 'error'; code: string }
  | { type: 'expired' | 'show' | 'hide' };

// What Cloudflare's frame inside the check page loads. Android reports every load as the page's own
// (isTopFrame is never false there), so Cloudflare's address is allowed by name: a load stopped here
// leaves the check without a token.
const CLOUDFLARE = 'https://challenges.cloudflare.com/';

function mayLoad(request: { url: string; isTopFrame?: boolean }) {
  const { url } = request;
  return (
    request.isTopFrame === false || url.startsWith(PAGE) || url.startsWith(CLOUDFLARE) || url.startsWith('about:')
  );
}

function readMessage(data: string): PageMessage | null {
  try {
    const message = JSON.parse(data) as { type?: unknown; token?: unknown; code?: unknown };
    if (message.type === 'token') {
      const { token } = message;
      return typeof token === 'string' && token.length > 0 && token.length <= 2048 ? { type: 'token', token } : null;
    }
    if (message.type === 'error') {
      return { type: 'error', code: typeof message.code === 'string' ? message.code.slice(0, 40) : '' };
    }
    if (message.type === 'expired' || message.type === 'show' || message.type === 'hide') {
      return { type: message.type };
    }
  } catch {
    // Not a message from the check page.
  }
  return null;
}

export function BotCheck({ onChange }: { onChange: (state: CheckState) => void }) {
  const { language } = useSettings();
  const [boxShown, setBoxShown] = useState(false);
  const giveUp = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    const timer = setTimeout(() => onChange({ status: 'ready', token: null }), GIVE_UP_MS);
    giveUp.current = timer;
    return () => clearTimeout(timer);
  }, [onChange]);

  function stopGivingUp() {
    if (giveUp.current) clearTimeout(giveUp.current);
    giveUp.current = null;
  }

  function couldNotLoad() {
    stopGivingUp();
    onChange({ status: 'ready', token: null });
  }

  function onMessage(event: WebViewMessageEvent) {
    if (!event.nativeEvent.url.startsWith(PAGE)) return;
    const message = readMessage(event.nativeEvent.data);
    if (message?.type === 'token') {
      stopGivingUp();
      setBoxShown(false);
      onChange({ status: 'ready', token: message.token });
    } else if (message?.type === 'show') {
      // The customer is asked to tap: no giving up meanwhile.
      stopGivingUp();
      setBoxShown(true);
    } else if (message?.type === 'hide') {
      setBoxShown(false);
    } else if (message?.type === 'expired') {
      // Cloudflare makes a new token by itself.
      onChange({ status: 'waiting' });
    } else if (message?.type === 'error' && __DEV__) {
      // Cloudflare tries again by itself; if it never works, the timer gives up. In development the
      // console shows Cloudflare's error code (Turnstile's "Error codes" page says what it means).
      console.warn(`Turnstile error ${message.code}`);
    }
  }

  return (
    <View style={[styles.box, { height: boxShown ? BOX_HEIGHT : 1 }]}>
      <WebView
        source={{ uri: `${PAGE}?lang=${language}` }}
        // Cloudflare's frame also uses about:blank and about:srcdoc (Cloudflare's WebView guide).
        originWhitelist={['https://*', 'about:blank', 'about:srcdoc']}
        // The check page and Cloudflare's frame only (mayLoad).
        onShouldStartLoadWithRequest={mayLoad}
        setSupportMultipleWindows={false}
        onMessage={onMessage}
        onError={couldNotLoad}
        onHttpError={couldNotLoad}
        scrollEnabled={false}
        style={styles.page}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  box: {
    alignSelf: 'stretch',
    overflow: 'hidden',
  },
  page: {
    backgroundColor: 'transparent',
  },
});
