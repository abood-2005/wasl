import { useLocalSearchParams } from 'expo-router';

import ScreenPlaceholder from '@/components/screen-placeholder';

export default function ProductScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();

  return (
    <ScreenPlaceholder
      title={`Product ${id}`}
      links={[
        { label: 'Go to the store', href: '/store/1' },
        { label: 'Open the cart', href: '/cart' },
      ]}
    />
  );
}