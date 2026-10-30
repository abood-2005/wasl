import { useLocalSearchParams } from 'expo-router';

import ScreenPlaceholder from '@/components/screen-placeholder';
import { useSettings } from '@/settings/settings-context';

export default function ProductScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { t } = useSettings();

  return (
    <ScreenPlaceholder
      title={`${t('product')} ${id}`}
      links={[
        { label: t('goToStore'), href: '/store/1' },
        { label: t('openCart'), href: '/cart' },
      ]}
    />
  );
}