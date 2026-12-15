import { useEffect, useState } from 'react';
import { Text, type StyleProp, type TextStyle } from 'react-native';

import { useSettings } from '@/settings/settings-context';

export type TimeParts = { days: number; hours: number; minutes: number; seconds: number };

// The time left until a flash sale ends (a sale lasts up to 7 days); null once it is over.
export function timeParts(endsAt: string, now: number): TimeParts | null {
  const total = Math.floor((new Date(endsAt).getTime() - now) / 1000);
  if (!Number.isFinite(total) || total <= 0) return null;
  return {
    days: Math.floor(total / 86400),
    hours: Math.floor((total % 86400) / 3600),
    minutes: Math.floor((total % 3600) / 60),
    seconds: total % 60,
  };
}

export const pad = (value: number) => String(value).padStart(2, '0');

// The day count's word: "day" for 1, "days" for more; Arabic has its own forms
// (يوم واحد, يومان, 3 أيام). `forms` is t('flashDayForms'): "one|two|many", {n} for the number.
export function daysText(days: number, forms: string): string {
  const [one, two, many] = forms.split('|');
  return (days === 1 ? one : days === 2 ? two : many).replace('{n}', String(days));
}

// Under a day left: "02:14:09", its digits always left to right, also in Arabic. A day or
// more left: only the days, "2 days" ("يومان" in Arabic). `dayForms` is t('flashDayForms').
export function timeLeft(endsAt: string, now: number, dayForms: string): string | null {
  const parts = timeParts(endsAt, now);
  if (!parts) return null;
  if (parts.days > 0) return daysText(parts.days, dayForms);
  return `\u2066${pad(parts.hours)}:${pad(parts.minutes)}:${pad(parts.seconds)}\u2069`;
}

type Props = {
  endsAt: string;
  style?: StyleProp<TextStyle>;
};

// "Ends in 02:14:09" (or "Ends in 2 days"), counting down each second; nothing once the time
// is up.
export default function FlashCountdown({ endsAt, style }: Props) {
  const { t } = useSettings();
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const left = timeLeft(endsAt, now, t('flashDayForms'));
  if (!left) return null;
  return <Text style={style}>{t('flashEndsIn').replace('{time}', left)}</Text>;
}
