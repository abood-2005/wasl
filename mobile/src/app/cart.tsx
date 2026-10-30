import ScreenPlaceholder from '@/components/screen-placeholder';

export default function CartScreen() {
  return <ScreenPlaceholder title="Cart" links={[{ label: 'Go to checkout', href: '/checkout' }]} />;
}