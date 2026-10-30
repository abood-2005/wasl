import { useLocalSearchParams } from 'expo-router';

import ScreenPlaceholder from '@/components/screen-placeholder';

export default function StoreScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();

  return <ScreenPlaceholder title={`Store ${id}`} links={[{ label: 'Open a product', href: '/product/1' }]} />;
}