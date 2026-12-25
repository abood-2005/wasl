import * as WebBrowser from 'expo-web-browser';

import type { Language } from '@/i18n/strings';

// The privacy policy and the terms, on the seller site (frontend/seller/legal).
const LEGAL_SITE = 'https://seller.mooda.company/legal';

export function openLegalPage(page: 'privacy' | 'terms', language: Language) {
  return WebBrowser.openBrowserAsync(`${LEGAL_SITE}/${page}${language === 'ar' ? '-ar' : ''}.html`);
}
