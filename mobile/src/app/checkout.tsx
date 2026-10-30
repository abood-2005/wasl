import ScreenPlaceholder from '@/components/screen-placeholder';
import { useSettings } from '@/settings/settings-context';

export default function CheckoutScreen() {
  const { t } = useSettings();

  return <ScreenPlaceholder title={t('checkout')} links={[{ label: t('seeMyOrders'), href: '/orders' }]} />;
}