import { apiGet } from '@/data/api-client';

// Invite a friend (backend/invites.py): the customer's one invite code, and where the
// friend's order with it stands.
export type InviteInfo = {
  code: string;
  // 4,000 IQD off the friend's first order of at least 20,000 IQD.
  discountIqd: number;
  minOrderIqd: number;
  // open: no friend has used the code. waiting: a friend's order has it, not delivered
  // yet. delivered: that order was delivered.
  status: 'open' | 'waiting' | 'delivered';
};

export async function fetchInvite(token: string): Promise<InviteInfo> {
  return apiGet<InviteInfo>('/api/customer/invite', {}, token);
}
