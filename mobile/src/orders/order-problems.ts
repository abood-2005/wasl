import { ApiError } from '@/data/api-client';
import type { StringKey } from '@/i18n/strings';
import { formatPrice } from '@/utils/format';

// What to tell the customer when the API refused an order or a change to one.
// `nameOf` gives a product's name from its id, for "Only 2 left of T-shirt".
export function orderProblem(
  error: unknown,
  t: (key: StringKey) => string,
  nameOf: (productId: string) => string = () => '',
): string {
  if (!(error instanceof ApiError) || !error.code) return t('actionFailed');
  switch (error.code) {
    case 'not_enough_stock':
      return t('notEnoughStock')
        .replace('{n}', String(error.details.available ?? 0))
        .replace('{name}', nameOf(String(error.details.productId ?? '')));
    case 'choose_color':
    case 'choose_size':
      return t('chooseAgain').replace('{name}', nameOf(String(error.details.productId ?? '')));
    case 'prices_changed':
      return t('pricesChanged');
    case 'delivery_fee_changed':
      return t('deliveryFeeChanged');
    case 'bundle_changed':
      return t('bundleChanged');
    case 'flash_sale_limit':
      return t('flashSaleLimit')
        .replace('{n}', String(error.details.available ?? 0))
        .replace('{name}', nameOf(String(error.details.productId ?? '')));
    case 'product_unavailable':
      return t('productUnavailable');
    case 'store_not_ready':
      return t('storeNotReady');
    case 'store_paused':
      return t('storePaused');
    case 'name_required':
      return t('nameRequired');
    case 'cannot_cancel':
      return t('cannotCancel');
    case 'cannot_change_address':
      return t('cannotChangeAddress');
    case 'cannot_rate':
      return t('cannotRate');
    case 'bad_photo':
      return t('ratingBadPhoto');
    case 'bad_photo_product':
      return t('photoWhichProduct');
    case 'too_many_orders':
      return t('tooManyOrders').replace('{n}', String(error.details.limit ?? 10));
    case 'coupon_not_found':
      return t('couponNotFound');
    case 'coupon_expired':
      return t('couponExpired');
    case 'coupon_not_started':
      return t('couponNotStarted');
    case 'coupon_paused':
      return t('couponPaused');
    case 'coupon_used_up':
      return t('couponUsedUp');
    case 'coupon_already_used':
      return t('couponAlreadyUsed');
    case 'coupon_own_invite':
      return t('couponOwnInvite');
    case 'coupon_first_order_only':
      return t('couponFirstOrderOnly');
    case 'exchange_closed':
      return t('exchangeClosed');
    case 'exchange_exists':
    case 'exchange_answered':
      return t('exchangeAlreadyAnswered');
    case 'coupon_min_order':
      return t('couponMinimum').replace(
        '{amount}',
        formatPrice(Number(error.details.minOrderIqd ?? 0), t('currency')),
      );
    default:
      return t('actionFailed');
  }
}