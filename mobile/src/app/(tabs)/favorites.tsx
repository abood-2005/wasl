import ScreenPlaceholder from '@/components/screen-placeholder';
import { useSettings } from '@/settings/settings-context';

export default function FavoritesScreen() {
  const { t } = useSettings();

  return <ScreenPlaceholder title={t('tabFavorites')} links={[{ label: t('openStore'), href: '/store/s1' }]} />;
}