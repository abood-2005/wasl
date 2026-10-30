import ScreenPlaceholder from '@/components/screen-placeholder';
import { useSettings } from '@/settings/settings-context';

export default function SearchScreen() {
  const { t } = useSettings();

  return <ScreenPlaceholder title={t('tabSearch')} links={[{ label: t('openStore'), href: '/store/s1' }]} />;
}