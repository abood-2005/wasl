import { useLocalSearchParams } from 'expo-router';
import { useEffect } from 'react';

import ScreenPlaceholder from '@/components/screen-placeholder';
import { useRecentlyViewed } from '@/history/recently-viewed-context';
import { useSettings } from '@/settings/settings-context';

export default function ProductScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { t } = useSettings();
  const { addViewed } = useRecentlyViewed();

  // Opening a product puts it first in "Recently viewed" on Home.
  useEffect(() => {
    if (id) {
      addViewed(id);
    }
  }, [id, addViewed]);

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