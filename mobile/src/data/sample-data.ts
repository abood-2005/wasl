import { SIZES, type Category, type Product, type Size, type Store } from '@/data/types';

export const STORES: Store[] = [
  { id: 's1', name: 'Mansour Boutique', photo: storePhoto(1), rating: 4.6, ratingCount: 1240, area: 'karkh' },
  { id: 's2', name: 'Karrada Corner', photo: storePhoto(2), rating: 4.2, ratingCount: 386, area: 'risafa' },
  { id: 's3', name: 'Yarmouk Store', photo: storePhoto(3), rating: 3.9, ratingCount: 97, area: 'karkh' },
  { id: 's4', name: 'Adhamiya Fashion', photo: storePhoto(4), rating: 4.8, ratingCount: 5320, area: 'risafa' },
  { id: 's5', name: 'Harthiya Gifts', photo: storePhoto(5), rating: 4.4, ratingCount: 712, area: 'karkh' },
  { id: 's6', name: 'Zayouna Market', photo: storePhoto(6), rating: 4.1, ratingCount: 2055, area: 'risafa' },
];

export const CATEGORIES: Category[] = [
  { id: 'tshirts', name: { en: 'T-shirts', ar: 'تيشيرتات' }, icon: 'shirt' },
  { id: 'shirts', name: { en: 'Shirts', ar: 'قمصان' }, icon: 'shirt-outline' },
  { id: 'hoodies', name: { en: 'Hoodies', ar: 'هوديات' }, icon: 'snow' },
  { id: 'jackets', name: { en: 'Jackets', ar: 'جاكيتات' }, icon: 'cloudy' },
  { id: 'trousers', name: { en: 'Trousers', ar: 'بناطيل' }, icon: 'walk' },
  { id: 'abayas', name: { en: 'Abayas', ar: 'عبايات' }, icon: 'woman' },
  { id: 'sunglasses', name: { en: 'Sunglasses', ar: 'نظارات شمسية' }, icon: 'glasses' },
  { id: 'watches', name: { en: 'Watches', ar: 'ساعات' }, icon: 'watch' },
  { id: 'perfumes', name: { en: 'Perfumes', ar: 'عطور' }, icon: 'flask' },
  { id: 'bags', name: { en: 'Bags', ar: 'حقائب' }, icon: 'bag-handle' },
  { id: 'wallets', name: { en: 'Wallets', ar: 'محافظ' }, icon: 'wallet' },
  { id: 'phone-cases', name: { en: 'Phone cases', ar: 'كفرات موبايل' }, icon: 'phone-portrait' },
];

const ITEMS = [
  { name: 'Cotton T-shirt', price: 15000, sizes: true, category: 'tshirts' },
  { name: 'Denim jacket', price: 45000, sizes: true, category: 'jackets' },
  { name: 'Linen shirt', price: 30000, sizes: true, category: 'shirts' },
  { name: 'Hoodie', price: 35000, sizes: true, category: 'hoodies' },
  { name: 'Abaya', price: 60000, sizes: true, category: 'abayas' },
  { name: 'Track pants', price: 25000, sizes: true, category: 'trousers' },
  { name: 'Leather wallet', price: 20000, sizes: false, category: 'wallets' },
  { name: 'Sports watch', price: 55000, sizes: false, category: 'watches' },
  { name: 'Perfume 100ml', price: 40000, sizes: false, category: 'perfumes' },
  { name: 'Sunglasses', price: 18000, sizes: false, category: 'sunglasses' },
  { name: 'Backpack', price: 32000, sizes: false, category: 'bags' },
  { name: 'Phone case', price: 8000, sizes: false, category: 'phone-cases' },
];

const PER_STORE = 12;
// Each store sells 4 kinds of items, 3 of each in different colors, so its category rows have a few products.
const KINDS_PER_STORE = 4;
const COLORS = ['Black', 'White', 'Beige'];

// 12 products for each store, 72 in all: enough to test loading more pages.
export const PRODUCTS: Product[] = Array.from({ length: STORES.length * PER_STORE }, (_, i) => {
  const storeIndex = Math.floor(i / PER_STORE);
  const slot = i % PER_STORE;
  const item = ITEMS[(storeIndex * 2 + (slot % KINDS_PER_STORE)) % ITEMS.length];
  const variant = Math.floor(slot / KINDS_PER_STORE);
  const soldOut = i % 9 === 4;
  const sizeStock = item.sizes ? sampleSizes(i, soldOut) : null;
  // 1 to 4 photos, so some products show the sideways photo row and some don't.
  const photos = Array.from({ length: 1 + (i % 4) }, (_, n) => productPhoto(i + 1, n));

  return {
    id: `p${i + 1}`,
    storeId: STORES[storeIndex].id,
    categoryId: item.category,
    name: `${item.name}, ${COLORS[variant]}`,
    price: item.price + storeIndex * 1000 + variant * 2000,
    photo: photos[0],
    photos,
    stock: sizeStock ? SIZES.reduce((sum, size) => sum + sizeStock[size], 0) : soldOut ? 0 : 3 + (i % 5),
    sizeStock,
    rating: 3.5 + ((i * 7) % 15) / 10,
    ratingCount: (i * 137) % 2400,
    sold: (i * 53) % 400,
    soldLast30Days: (i * 31) % 90,
    addedAt: daysAgo((i * 5) % 30),
  };
});

function sampleSizes(i: number, soldOut: boolean): Record<Size, number> {
  if (soldOut) {
    return { Small: 0, Medium: 0, Large: 0, XLarge: 0 };
  }
  return { Small: i % 3, Medium: 1 + (i % 4), Large: (i + 2) % 3, XLarge: i % 2 };
}

function productPhoto(product: number, n: number) {
  const seed = n === 0 ? `wasl-product-${product}` : `wasl-product-${product}-${n}`;
  return `https://picsum.photos/seed/${seed}/600/600`;
}

// Sample dates: 0, 5, 10 … 25 days ago, so about a third of the products are from the last 7 days.
function daysAgo(days: number) {
  return new Date(Date.now() - days * 24 * 60 * 60 * 1000).toISOString();
}


function storePhoto(n: number) {
  return `https://picsum.photos/seed/wasl-store-${n}/800/800`;
}