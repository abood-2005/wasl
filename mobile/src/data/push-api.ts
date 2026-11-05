import { apiSend } from '@/data/api-client';
import type { Language } from '@/i18n/strings';

// Tells the backend where to send this phone's notifications: its language, the stores saved in
// Favorites (for their new products) and, with `signInToken`, the customer's orders.
export async function savePushDevice(
  token: string,
  language: Language,
  storeIds: string[],
  signInToken?: string,
): Promise<void> {
  await apiSend('/api/customer/push-device', {
    method: 'PUT',
    body: { token, language, storeIds },
    token: signInToken,
  });
}