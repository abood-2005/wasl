import ScreenPlaceholder from '@/components/screen-placeholder';

export default function ProfileScreen() {
  return (
    <ScreenPlaceholder
      title="Profile"
      links={[
        { label: 'My orders', href: '/orders' },
        { label: 'Sign in', href: '/sign-in' },
      ]}
    />
  );
}