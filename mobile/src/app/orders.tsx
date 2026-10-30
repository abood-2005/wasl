import ScreenPlaceholder from '@/components/screen-placeholder';
import { useSettings } from '@/settings/settings-context';

export default function OrdersScreen() {
  const { t } = useSettings();

  return <ScreenPlaceholder title={t('myOrders')} />;
}