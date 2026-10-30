import ScreenPlaceholder from '@/components/screen-placeholder';
import { useSettings } from '@/settings/settings-context';

export default function CartScreen() {
  const { t } = useSettings();

  return <ScreenPlaceholder title={t('cart')} links={[{ label: t('goToCheckout'), href: '/checkout' }]} />;
}