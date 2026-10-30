// Stands in for the Wasl API until the backend part is built. The real backend sends
// the code by WhatsApp (SMS as the backup) and remembers customers in the database.

export type Channel = 'whatsapp' | 'sms';

export type Customer = {
  phone: string;
  name: string;
};

export type VerifyResult =
  | { ok: false }
  // `customer` is null for a new phone number: the app then asks for the name.
  | { ok: true; token: string; customer: Customer | null };

// Every sample code is this one; the real code comes by WhatsApp or SMS.
export const SAMPLE_CODE = '123456';

// Customers who finished sign-in while the app is open (sample only).
const known = new Map<string, string>();

function wait(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export async function requestCode(phone: string, channel: Channel): Promise<void> {
  void phone;
  void channel;
  await wait(600);
}

export async function verifyCode(phone: string, code: string): Promise<VerifyResult> {
  await wait(500);
  if (code !== SAMPLE_CODE) {
    return { ok: false };
  }
  const name = known.get(phone);
  return { ok: true, token: `sample-${Date.now()}`, customer: name ? { phone, name } : null };
}

export async function saveName(phone: string, name: string): Promise<Customer> {
  await wait(300);
  known.set(phone, name);
  return { phone, name };
}