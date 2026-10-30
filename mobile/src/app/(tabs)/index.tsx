import ScreenPlaceholder from '@/components/screen-placeholder';
import { useSettings } from '@/settings/settings-context';

export default function HomeScreen() {
  const { t } = useSettings();

  return (
    <ScreenPlaceholder
      title={t('tabHome')}
      links={[
        { label: t('openProduct'), href: '/product/1' },
        { label: t('openStore'), href: '/store/1' },
        { label: t('openCart'), href: '/cart' },
        { label: t('signIn'), href: '/sign-in' },
      ]}
    />
  );
}