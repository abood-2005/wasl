import ScreenPlaceholder from '@/components/screen-placeholder';

export default function HomeScreen() {
  return (
    <ScreenPlaceholder
      title="Home"
      links={[
        { label: 'Open a product', href: '/product/1' },
        { label: 'Open a store', href: '/store/1' },
        { label: 'Open the cart', href: '/cart' },
        { label: 'Sign in', href: '/sign-in' },
      ]}
    />
  );
}