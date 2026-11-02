import { ApiError } from '@/data/api-client';
import type { StringKey } from '@/i18n/strings';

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
    case 'prices_changed':
      return t('pricesChanged');
    case 'product_unavailable':
      return t('productUnavailable');
    case 'store_not_ready':
      return t('storeNotReady');
    case 'name_required':
      return t('nameRequired');
    case 'cannot_cancel':
      return t('cannotCancel');
    case 'cannot_change_address':
      return t('cannotChangeAddress');
    case 'cannot_rate':
      return t('cannotRate');
    default:
      return t('actionFailed');
  }
}