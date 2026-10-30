import ScreenPlaceholder from '@/components/screen-placeholder';
import { useSettings } from '@/settings/settings-context';

export default function SignInScreen() {
  const { t } = useSettings();

  return <ScreenPlaceholder title={t('signIn')} />;
}