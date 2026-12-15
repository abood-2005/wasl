import Ionicons from '@expo/vector-icons/Ionicons';
import { useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { AccessibilityInfo, StyleSheet, Text, View } from 'react-native';

import { daysText, pad, timeParts } from '@/components/flash-countdown';
import { biggestPercent, FLASH_BLACK, FLASH_YELLOW, FlashStrip } from '@/components/home-banners';
import type { ProductCardItem } from '@/data/types';
import { useSettings } from '@/settings/settings-context';

type Props = {
  products: ProductCardItem[];
  // The time now, from the page's one clock, so the header and the cards tick together.
  now: number;
};

// The top of the Flash sale page, in the same yellow and black as Home's flash sale banner:
// the moving "FLASH SALE" strip, the biggest saving, and a big countdown to the soonest end.
export default function FlashSaleHeader({ products, now }: Props) {
  const { language, t, isRTL } = useSettings();
  const [focused, setFocused] = useState(true);
  const [reduceMotion, setReduceMotion] = useState(false);
  useFocusEffect(
    useCallback(() => {
      setFocused(true);
      return () => setFocused(false);
    }, []),
  );
  useEffect(() => {
    let current = true;
    AccessibilityInfo.isReduceMotionEnabled()
      .then((on) => {
        if (current) setReduceMotion(on);
      })
      .catch(() => {});
    const listener = AccessibilityInfo.addEventListener('reduceMotionChanged', setReduceMotion);
    return () => {
      current = false;
      listener.remove();
    };
  }, []);

  const percent = biggestPercent(products);
  // The products come soonest to end first.
  const endsAt = products[0]?.flashSale?.endsAt;
  const left = endsAt ? timeParts(endsAt, now) : null;
  // A day or more left: only the days, one block ("2 DAYS"); under a day: hours, minutes,
  // seconds.
  const blocks: [string, string][] =
    left && left.days > 0
      ? [[String(left.days), daysText(left.days, t('flashDayLabels'))]]
      : [
          [pad(left?.hours ?? 0), t('flashHours')],
          [pad(left?.minutes ?? 0), t('flashMinutes')],
          [pad(left?.seconds ?? 0), t('flashSeconds')],
        ];

  return (
    <View style={styles.box}>
      <FlashStrip moving={focused && !reduceMotion} />
      <View style={[styles.body, { direction: isRTL ? 'rtl' : 'ltr' }]}>
        <View style={styles.words}>
          {percent > 0 && <Text style={styles.upTo}>{t('flashUpToLine')}</Text>}
          <Text numberOfLines={1} adjustsFontSizeToFit style={styles.big}>
            {percent > 0 ? t('flashPercentOff').replace('{percent}', String(percent)) : t('flashSaleTitle')}
          </Text>
          <View style={styles.count}>
            <Ionicons name="flash" size={12} color={FLASH_YELLOW} />
            <Text style={styles.countText}>{t('flashDeals').replace('{n}', String(products.length))}</Text>
          </View>
        </View>

        {left && (
          <View style={styles.clockBox}>
            <Text numberOfLines={1} style={styles.clockLabel}>
              {t('flashNextEnds')}
            </Text>
            {/* Hours, minutes, seconds: always left to right, also in Arabic. */}
            <View style={styles.clock}>
              {blocks.map(([value, label], index) => (
                <View key={label} style={styles.clockPart}>
                  {index > 0 && <Text style={styles.colon}>:</Text>}
                  <View style={styles.block}>
                    <Text style={styles.blockValue}>{value}</Text>
                    <Text style={[styles.blockLabel, language === 'ar' && styles.joined]}>{label}</Text>
                  </View>
                </View>
              ))}
            </View>
          </View>
        )}
      </View>
    </View>
  );
}

// Small: the saving and the deals at the start, the countdown at the end, on one row under the
// strip, so the products show right away.
const styles = StyleSheet.create({
  box: {
    marginBottom: 4,
    borderRadius: 18,
    overflow: 'hidden',
    backgroundColor: FLASH_YELLOW,
  },
  body: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    paddingVertical: 12,
    paddingHorizontal: 14,
  },
  words: {
    flex: 1,
    alignItems: 'flex-start',
  },
  upTo: {
    color: FLASH_BLACK,
    fontSize: 12,
    fontWeight: '500',
    textAlign: 'left',
  },
  big: {
    color: FLASH_BLACK,
    fontSize: 28,
    fontWeight: '800',
    lineHeight: 32,
    textAlign: 'left',
  },
  count: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 3,
    marginTop: 4,
    paddingVertical: 3,
    paddingHorizontal: 8,
    borderRadius: 999,
    backgroundColor: FLASH_BLACK,
  },
  countText: {
    color: FLASH_YELLOW,
    fontSize: 11,
    fontWeight: '800',
  },
  clockBox: {
    alignItems: 'flex-end',
    gap: 4,
  },
  clockLabel: {
    color: FLASH_BLACK,
    fontSize: 11,
    fontWeight: '600',
  },
  clock: {
    flexDirection: 'row',
    direction: 'ltr',
  },
  clockPart: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  colon: {
    marginHorizontal: 3,
    color: FLASH_BLACK,
    fontSize: 16,
    fontWeight: '800',
  },
  block: {
    alignItems: 'center',
    minWidth: 40,
    paddingVertical: 4,
    paddingHorizontal: 6,
    borderRadius: 8,
    backgroundColor: FLASH_BLACK,
  },
  blockValue: {
    color: FLASH_YELLOW,
    fontSize: 18,
    fontWeight: '800',
    fontVariant: ['tabular-nums'],
  },
  // Arabic letters join up: space between them breaks the words apart.
  joined: {
    letterSpacing: 0,
  },
  blockLabel: {
    color: '#FFFFFF',
    fontSize: 8,
    fontWeight: '700',
    letterSpacing: 0.5,
  },
});
