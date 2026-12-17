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

type PageMessage = { type: 'token'; token: string } | { type: 'expired' | 'error' | 'show' | 'hide' };

function readMessage(data: string): PageMessage | null {
  try {
    const message = JSON.parse(data) as { type?: unknown; token?: unknown };
    if (message.type === 'token') {
      const { token } = message;
      return typeof token === 'string' && token.length > 0 && token.length <= 2048 ? { type: 'token', token } : null;
    }
    if (message.type === 'expired' || message.type === 'error' || message.type === 'show' || message.type === 'hide') {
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
    }
    // 'error': Cloudflare tries again by itself; if it never works, the timer gives up.
  }

  return (
    <View style={[styles.box, { height: boxShown ? BOX_HEIGHT : 1 }]}>
      <WebView
        source={{ uri: `${PAGE}?lang=${language}` }}
        originWhitelist={['https://*']}
        // The page itself only; Cloudflare's frame inside it may load what it needs.
        onShouldStartLoadWithRequest={(request) => request.isTopFrame === false || request.url.startsWith(PAGE)}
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
