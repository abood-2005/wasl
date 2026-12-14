import { useEffect, useState } from 'react';
import { Text, type StyleProp, type TextStyle } from 'react-native';

import { useSettings } from '@/settings/settings-context';

// "02:14:09" until a flash sale ends (hours can pass 24: a sale lasts up to 7 days).
export function timeLeft(endsAt: string, now: number): string | null {
  const seconds = Math.floor((new Date(endsAt).getTime() - now) / 1000);
  if (!Number.isFinite(seconds) || seconds <= 0) return null;
  const pad = (value: number) => String(value).padStart(2, '0');
  return `${pad(Math.floor(seconds / 3600))}:${pad(Math.floor((seconds % 3600) / 60))}:${pad(seconds % 60)}`;
}

type Props = {
  endsAt: string;
  style?: StyleProp<TextStyle>;
};

// "Ends in 02:14:09", counting down each second; nothing once the time is up.
export default function FlashCountdown({ endsAt, style }: Props) {
  const { t } = useSettings();
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const left = timeLeft(endsAt, now);
  if (!left) return null;
  // The digits always left to right, also in Arabic.
  return <Text style={style}>{t('flashEndsIn').replace('{time}', `⁦${left}⁩`)}</Text>;
}
