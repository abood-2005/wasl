import { useLocalSearchParams } from 'expo-router';

import ScreenPlaceholder from '@/components/screen-placeholder';
import { useSettings } from '@/settings/settings-context';

export default function StoreScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { t } = useSettings();

  return <ScreenPlaceholder title={`${t('store')} ${id}`} links={[{ label: t('openProduct'), href: '/product/1' }]} />;
}