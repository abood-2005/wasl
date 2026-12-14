import { apiSend } from '@/data/api-client';
import type { Language } from '@/i18n/strings';

// Tells the backend where to send this phone's notifications: its language, the stores saved in
// Favorites (for their new products), the products saved there (for low stock) and, with
// `signInToken`, the customer's orders.
export async function savePushDevice(
  token: string,
  language: Language,
  saved: { storeIds: string[]; productIds: string[] },
  signInToken?: string,
): Promise<void> {
  await apiSend('/api/customer/push-device', {
    method: 'PUT',
    body: { token, language, storeIds: saved.storeIds, productIds: saved.productIds },
    token: signInToken,
  });
}

// This phone tapped a Mooda announcement: counted once per phone for the admin's results.
export async function reportAnnouncementTap(announcementId: number, token: string): Promise<void> {
  await apiSend(`/api/customer/announcements/${announcementId}/tap`, {
    method: 'POST',
    body: { token },
  });
}
