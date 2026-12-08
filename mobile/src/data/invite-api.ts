import { apiGet } from '@/data/api-client';

// Invite a friend (backend/invites.py): the customer's one invite code, and the coupon they
// get when a friend's first order with it is delivered.
export type InviteReward = {
  code: string;
  discountIqd: number;
  minOrderIqd: number;
  endsAt: string | null;
  expired: boolean;
  used: boolean;
};

export type InviteInfo = {
  code: string;
  // 4,000 IQD off a first order of at least 20,000 IQD, for the friend and then for the
  // customer; the reward lasts 60 days.
  discountIqd: number;
  minOrderIqd: number;
  rewardDays: number;
  // open: no friend has used the code. waiting: a friend's order has it, not delivered
  // yet. rewarded: delivered, and the reward is ready.
  status: 'open' | 'waiting' | 'rewarded';
  reward: InviteReward | null;
};

export async function fetchInvite(token: string): Promise<InviteInfo> {
  return apiGet<InviteInfo>('/api/customer/invite', {}, token);
}
