import { sampleDelay } from '@/data/sample-network';
import type { Language } from '@/i18n/strings';

export type Place = {
  id: string;
  name: Record<Language, string>;
};

export type Governorate = Place & { regions: Place[] };

export type CheckoutInfo = {
  deliveryFee: number;
  governorates: Governorate[];
};

// One delivery fee for all of Iraq (decided on 2026-10-30). The backend will keep the amount,
// and the admin site will change it; 5,000 IQD is only a sample.
const DELIVERY_FEE = 5000;

function place(id: string, en: string, ar: string): Place {
  return { id, name: { en, ar } };
}

const CENTER = place('center', 'City center', 'مركز المدينة');

// Sample lists. The real governorates and regions will come from the backend, so the admin can edit them.
const GOVERNORATES: Governorate[] = [
  {
    ...place('baghdad', 'Baghdad', 'بغداد'),
    regions: [
      place('karrada', 'Karrada', 'الكرادة'),
      place('mansour', 'Mansour', 'المنصور'),
      place('yarmouk', 'Yarmouk', 'اليرموك'),
      place('adhamiya', 'Adhamiya', 'الأعظمية'),
      place('kadhimiya', 'Kadhimiya', 'الكاظمية'),
      place('zayouna', 'Zayouna', 'زيونة'),
      place('harthiya', 'Harthiya', 'الحارثية'),
      place('jadriya', 'Jadriya', 'الجادرية'),
      place('dora', 'Dora', 'الدورة'),
      place('saydiya', 'Saydiya', 'السيدية'),
      place('palestine-street', 'Palestine Street', 'شارع فلسطين'),
      place('new-baghdad', 'New Baghdad', 'بغداد الجديدة'),
    ],
  },
  {
    ...place('basra', 'Basra', 'البصرة'),
    regions: [
      place('ashar', 'Ashar', 'العشار'),
      place('zubair', 'Zubair', 'الزبير'),
      place('qurna', 'Qurna', 'القرنة'),
      place('abu-al-khaseeb', 'Abu Al-Khaseeb', 'أبو الخصيب'),
    ],
  },
  {
    ...place('nineveh', 'Nineveh', 'نينوى'),
    regions: [
      place('left-bank', 'Mosul, Left Bank', 'الموصل، الساحل الأيسر'),
      place('right-bank', 'Mosul, Right Bank', 'الموصل، الساحل الأيمن'),
      place('tal-afar', 'Tal Afar', 'تلعفر'),
    ],
  },
  {
    ...place('erbil', 'Erbil', 'أربيل'),
    regions: [CENTER, place('ankawa', 'Ankawa', 'عنكاوا'), place('shaqlawa', 'Shaqlawa', 'شقلاوة')],
  },
  { ...place('sulaymaniyah', 'Sulaymaniyah', 'السليمانية'), regions: [CENTER, place('ranya', 'Ranya', 'رانية')] },
  { ...place('duhok', 'Duhok', 'دهوك'), regions: [CENTER, place('zakho', 'Zakho', 'زاخو')] },
  { ...place('kirkuk', 'Kirkuk', 'كركوك'), regions: [CENTER, place('hawija', 'Hawija', 'الحويجة')] },
  {
    ...place('anbar', 'Anbar', 'الأنبار'),
    regions: [place('ramadi', 'Ramadi', 'الرمادي'), place('fallujah', 'Fallujah', 'الفلوجة'), place('hit', 'Hit', 'هيت')],
  },
  { ...place('babil', 'Babil', 'بابل'), regions: [place('hillah', 'Hillah', 'الحلة'), place('musayyib', 'Musayyib', 'المسيب')] },
  { ...place('karbala', 'Karbala', 'كربلاء'), regions: [CENTER, place('hindiya', 'Hindiya', 'الهندية')] },
  { ...place('najaf', 'Najaf', 'النجف'), regions: [CENTER, place('kufa', 'Kufa', 'الكوفة')] },
  { ...place('diyala', 'Diyala', 'ديالى'), regions: [place('baqubah', 'Baqubah', 'بعقوبة'), place('khalis', 'Khalis', 'الخالص')] },
  { ...place('wasit', 'Wasit', 'واسط'), regions: [place('kut', 'Kut', 'الكوت'), place('suwaira', 'Suwaira', 'الصويرة')] },
  {
    ...place('saladin', 'Saladin', 'صلاح الدين'),
    regions: [place('tikrit', 'Tikrit', 'تكريت'), place('samarra', 'Samarra', 'سامراء')],
  },
  {
    ...place('dhi-qar', 'Dhi Qar', 'ذي قار'),
    regions: [place('nasiriyah', 'Nasiriyah', 'الناصرية'), place('shatra', 'Shatra', 'الشطرة')],
  },
  { ...place('maysan', 'Maysan', 'ميسان'), regions: [place('amarah', 'Amarah', 'العمارة')] },
  { ...place('muthanna', 'Muthanna', 'المثنى'), regions: [place('samawah', 'Samawah', 'السماوة')] },
  { ...place('qadisiyyah', 'Qadisiyyah', 'القادسية'), regions: [place('diwaniyah', 'Diwaniyah', 'الديوانية')] },
];

// Stands in for the Wasl API until the backend part is built.
export async function fetchCheckoutInfo(): Promise<CheckoutInfo> {
  await sampleDelay(200);
  return { deliveryFee: DELIVERY_FEE, governorates: GOVERNORATES };
}

export type Coupon = {
  code: string;
  // 'percent' takes `value` percent off the products; 'amount' takes `value` IQD off.
  kind: 'percent' | 'amount';
  value: number;
  // The products must cost at least this much (IQD, before delivery).
  minSubtotal: number;
  // The most a percent coupon takes off, if it has a limit.
  maxDiscount?: number;
  // Only for this store's products; without it, the code works in every store.
  storeId?: string;
  // ISO date and time; the code stops working after it.
  expiresAt?: string;
};

export type CouponProblem = 'notFound' | 'expired' | 'otherStore' | 'minimum';

export type CouponCheck = { coupon: Coupon } | { problem: CouponProblem; minSubtotal?: number };

// Sample codes. The real ones will come from the backend, made by the admin (for every store)
// or by a seller (for their own store).
const COUPONS: Coupon[] = [
  { code: 'MOODA10', kind: 'percent', value: 10, minSubtotal: 0, maxDiscount: 15000 },
  { code: 'WELCOME5', kind: 'amount', value: 5000, minSubtotal: 25000 },
  { code: 'MANSOUR20', kind: 'percent', value: 20, minSubtotal: 0, storeId: 's1' },
  { code: 'SUMMER25', kind: 'percent', value: 25, minSubtotal: 0, expiresAt: '2026-09-01T00:00:00Z' },
];

// The smallest Iraqi note; a percent discount is rounded down to it.
const SMALLEST_NOTE = 250;

// What the coupon takes off these products: never more than its limit or the products' price.
export function couponDiscount(coupon: Coupon, subtotal: number): number {
  const off =
    coupon.kind === 'percent'
      ? Math.floor((subtotal * coupon.value) / 100 / SMALLEST_NOTE) * SMALLEST_NOTE
      : coupon.value;
  return Math.min(off, coupon.maxDiscount ?? off, subtotal);
}

// Stands in for the Wasl API until the backend part is built. The backend will check the code
// again when the order is placed, so a changed or expired code can't be used.
export async function checkCoupon(code: string, storeId: string, subtotal: number): Promise<CouponCheck> {
  await sampleDelay(400);
  const coupon = COUPONS.find((c) => c.code === code.trim().toUpperCase());
  if (!coupon) return { problem: 'notFound' };
  if (coupon.expiresAt && Date.parse(coupon.expiresAt) < Date.now()) return { problem: 'expired' };
  if (coupon.storeId && coupon.storeId !== storeId) return { problem: 'otherStore' };
  if (subtotal < coupon.minSubtotal) return { problem: 'minimum', minSubtotal: coupon.minSubtotal };
  return { coupon };
}

// "Baghdad, Karrada" in the app's language, or '' when a saved id is no longer in the lists.
export function placeNames(
  governorates: Governorate[],
  governorateId: string,
  regionId: string,
  language: Language,
): string {
  const governorate = governorates.find((g) => g.id === governorateId);
  const region = governorate?.regions.find((r) => r.id === regionId);
  if (!governorate || !region) return '';
  return language === 'ar'
    ? `${governorate.name.ar}، ${region.name.ar}`
    : `${governorate.name.en}, ${region.name.en}`;
}