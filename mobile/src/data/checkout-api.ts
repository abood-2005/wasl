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