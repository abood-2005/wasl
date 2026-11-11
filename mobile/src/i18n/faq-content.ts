import type { Language } from '@/i18n/strings';

// The Help & FAQ page's questions and answers, in groups, in both languages.
export type FaqGroup = { title: string; items: { question: string; answer: string }[] };

export const SUPPORT_EMAIL = 'support@mooda.company';

export const FAQ: Record<Language, FaqGroup[]> = {
  en: [
    {
      title: 'Ordering',
      items: [
        {
          question: 'How do I place an order?',
          answer: 'Add products to the cart, then tap "Continue to checkout", choose your address, and place the order.',
        },
        {
          question: 'Why is my cart split into several orders?',
          answer:
            'Each store prepares and delivers its own products, so each store becomes a separate order with its own delivery fee.',
        },
        {
          question: 'How do I choose a size or colour?',
          answer: 'On the product page. Only sizes and colours that are in stock can be chosen.',
        },
        {
          question: 'Is there a limit on orders?',
          answer: 'Up to 10 orders a day per customer.',
        },
        {
          question: 'How do coupons work?',
          answer: 'Enter a code at checkout. One coupon per order, and some need a minimum amount.',
        },
      ],
    },
    {
      title: 'Delivery and your orders',
      items: [
        {
          question: 'How much is delivery?',
          answer: 'Each store sets its own fee, shown at checkout before you order.',
        },
        {
          question: 'How do I track my order?',
          answer:
            'In Profile → My orders. The status changes as the store updates it, and you get notifications if you allow them.',
        },
        {
          question: 'Can I cancel an order?',
          answer: 'Yes, while it is still "New", before the store confirms it.',
        },
        {
          question: 'Can I change the delivery address?',
          answer: 'Yes, until the order is with the courier.',
        },
        {
          question: 'How do I rate an order?',
          answer: 'After it is delivered, once per order. You rate the store and the products.',
        },
      ],
    },
    {
      title: 'Shopping assistant and search by photo',
      items: [
        {
          question: 'What is the shopping assistant?',
          answer:
            'A chat that finds products from your description and answers questions about your orders. It is written by AI, so it can be wrong.',
        },
        {
          question: 'How does search by photo work?',
          answer: 'Take or choose a photo, and the app shows products that look like it.',
        },
        {
          question: 'Is there a limit?',
          answer: '50 messages and 20 photo searches a day. They reset every day.',
        },
      ],
    },
    {
      title: 'Account and contact',
      items: [
        {
          question: 'How do I delete my account?',
          answer: 'Profile → Delete account.',
        },
        {
          question: 'How do I contact you?',
          answer: `Email us at ${SUPPORT_EMAIL}.`,
        },
        {
          question: 'I have a store. How do I sell on Mooda?',
          answer: `Email us at ${SUPPORT_EMAIL}.`,
        },
      ],
    },
  ],
  ar: [
    {
      title: 'الطلب',
      items: [
        {
          question: 'كيف أطلب؟',
          answer: 'أضف المنتجات إلى السلة، ثم اضغط "المتابعة لإتمام الطلب"، واختر عنوانك، وأكّد الطلب.',
        },
        {
          question: 'لماذا انقسمت سلتي إلى عدة طلبات؟',
          answer: 'كل متجر يجهّز منتجاته ويوصلها بنفسه، لذلك يصبح كل متجر طلبًا منفصلًا بأجرة توصيل خاصة به.',
        },
        {
          question: 'كيف أختار المقاس أو اللون؟',
          answer: 'من صفحة المنتج. يمكن اختيار المقاسات والألوان المتوفرة فقط.',
        },
        {
          question: 'هل يوجد حد لعدد الطلبات؟',
          answer: 'حتى ١٠ طلبات في اليوم لكل زبون.',
        },
        {
          question: 'كيف تعمل الكوبونات؟',
          answer: 'أدخل الرمز عند إتمام الطلب. كوبون واحد لكل طلب، وبعضها يحتاج حدًا أدنى للمبلغ.',
        },
      ],
    },
    {
      title: 'التوصيل وطلباتك',
      items: [
        {
          question: 'كم أجرة التوصيل؟',
          answer: 'كل متجر يحدد أجرته، وتظهر عند إتمام الطلب قبل أن تطلب.',
        },
        {
          question: 'كيف أتابع طلبي؟',
          answer: 'من حسابي ← طلباتي. تتغير الحالة كلما حدّثها المتجر، وتصلك إشعارات إذا سمحت بها.',
        },
        {
          question: 'هل يمكنني إلغاء الطلب؟',
          answer: 'نعم، ما دام "جديدًا" قبل أن يؤكده المتجر.',
        },
        {
          question: 'هل يمكنني تغيير عنوان التوصيل؟',
          answer: 'نعم، إلى أن يُسلَّم الطلب إلى المندوب.',
        },
        {
          question: 'كيف أقيّم الطلب؟',
          answer: 'بعد توصيله، مرة واحدة لكل طلب. تقيّم المتجر والمنتجات.',
        },
      ],
    },
    {
      title: 'مساعد التسوق والبحث بالصورة',
      items: [
        {
          question: 'ما هو مساعد التسوق؟',
          answer: 'محادثة تجد لك المنتجات من وصفك وتجيب عن أسئلتك حول طلباتك. يكتبها الذكاء الاصطناعي لذلك قد تكون خاطئة.',
        },
        {
          question: 'كيف يعمل البحث بالصورة؟',
          answer: 'التقط صورة أو اخترها، ويعرض لك التطبيق منتجات تشبهها.',
        },
        {
          question: 'هل يوجد حد؟',
          answer: '٥٠ رسالة و٢٠ بحثًا بالصورة في اليوم، وتتجدد كل يوم.',
        },
      ],
    },
    {
      title: 'الحساب والتواصل',
      items: [
        {
          question: 'كيف أحذف حسابي؟',
          answer: 'حسابي ← حذف الحساب.',
        },
        {
          question: 'كيف أتواصل معكم؟',
          answer: `راسلنا على ${SUPPORT_EMAIL}.`,
        },
        {
          question: 'لدي متجر. كيف أبيع على مودة؟',
          answer: `راسلنا على ${SUPPORT_EMAIL}.`,
        },
      ],
    },
  ],
};
