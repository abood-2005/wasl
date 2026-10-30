const en = {
  tabHome: 'Home',
  tabSearch: 'Search',
  tabFavorites: 'Favorites',
  tabProfile: 'Profile',
  signIn: 'Sign in',
  product: 'Product',
  store: 'Store',
  cart: 'Cart',
  checkout: 'Checkout',
  myOrders: 'My orders',
  openProduct: 'Open a product',
  openStore: 'Open a store',
  openCart: 'Open the cart',
  goToStore: 'Go to the store',
  goToCheckout: 'Go to checkout',
  seeMyOrders: 'See my orders',
  appearance: 'Appearance',
  themeSystem: 'System',
  themeLight: 'Light',
  themeDark: 'Dark',
  language: 'Language',
};

export type StringKey = keyof typeof en;
export type Language = 'en' | 'ar';

const ar: Record<StringKey, string> = {
  tabHome: 'الرئيسية',
  tabSearch: 'البحث',
  tabFavorites: 'المفضلة',
  tabProfile: 'حسابي',
  signIn: 'تسجيل الدخول',
  product: 'المنتج',
  store: 'المتجر',
  cart: 'السلة',
  checkout: 'إتمام الطلب',
  myOrders: 'طلباتي',
  openProduct: 'افتح منتجاً',
  openStore: 'افتح متجراً',
  openCart: 'افتح السلة',
  goToStore: 'اذهب إلى المتجر',
  goToCheckout: 'انتقل إلى إتمام الطلب',
  seeMyOrders: 'عرض طلباتي',
  appearance: 'المظهر',
  themeSystem: 'حسب الجهاز',
  themeLight: 'فاتح',
  themeDark: 'داكن',
  language: 'اللغة',
};

export const strings: Record<Language, Record<StringKey, string>> = { en, ar };