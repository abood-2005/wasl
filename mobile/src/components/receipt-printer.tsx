import Ionicons from '@expo/vector-icons/Ionicons';
import * as Haptics from 'expo-haptics';
import { useEffect, useState, type ReactNode } from 'react';
import { AccessibilityInfo, ActivityIndicator, Animated, Easing, Platform, StyleSheet, Text, View } from 'react-native';
import Svg, { Polygon } from 'react-native-svg';

import MarkLoader from '@/components/mark-loader';
import { useSettings } from '@/settings/settings-context';

// A little receipt printer, after the "receipt printer" checkout animation by dqnamo (a website
// component), redrawn for the app: while the order is sent the screen says so, then the
// receipt feeds out of the slot one line at a time, then the screen shows a tick.
export type PrinterStage = 'processing' | 'printing' | 'complete';

// The paper's position while it feeds (-1 hidden in the slot, 0 all out) and when each step
// is reached (0 to 1 of FEED_TIME): a short move, then a short stop, like a real printer.
const FEED_STEPS = [
  -1, -0.91, -0.91, -0.81, -0.81, -0.7, -0.7, -0.58, -0.58, -0.45, -0.45, -0.32, -0.32, -0.2, -0.2, -0.1, -0.1,
  -0.03, -0.03, 0,
];
const FEED_TIMES = [
  0, 0.075, 0.105, 0.18, 0.21, 0.285, 0.315, 0.39, 0.42, 0.495, 0.525, 0.6, 0.63, 0.705, 0.735, 0.81, 0.84, 0.915,
  0.945, 1,
];
const FEED_TIME = 2000;

// The torn bottom edge of the paper.
const TEETH = 40;
const TOOTH_DEPTH = 5;

const MACHINE = '#1A1512';
const SCREEN = '#0F0C0A';
const PAPER = '#FBF9F4';
const INK = '#2B2420';
const GREEN = '#4CAF7A';

export const RECEIPT_FONT = Platform.select({ ios: 'Menlo', default: 'monospace' });

type Props = {
  stage: PrinterStage;
  // On the printer's small screen, above the status line (the store and the total, say).
  screen?: ReactNode;
  // What is printed on the receipt; null until it is known (the paper is measured once shown).
  paper: ReactNode | null;
  // Called when the receipt is all out; the parent then sets the stage to "complete".
  onPrinted?: () => void;
};

export default function ReceiptPrinter({ stage, screen, paper, onPrinted }: Props) {
  const { t } = useSettings();
  const [feed] = useState(() => new Animated.Value(-1));
  const [paperHeight, setPaperHeight] = useState(0);
  const [reduceMotion, setReduceMotion] = useState(false);

  useEffect(() => {
    AccessibilityInfo.isReduceMotionEnabled()
      .then(setReduceMotion)
      .catch(() => {});
  }, []);

  // Printing starts once the order is placed and the paper's height is known.
  useEffect(() => {
    if (stage !== 'printing' || paperHeight === 0) return;
    if (reduceMotion) {
      feed.setValue(0);
      onPrinted?.();
      return;
    }
    const steps = FEED_STEPS.slice(1).map((to, index) => {
      const duration = (FEED_TIMES[index + 1] - FEED_TIMES[index]) * FEED_TIME;
      return to === FEED_STEPS[index]
        ? Animated.delay(duration)
        : Animated.timing(feed, { toValue: to, duration, easing: Easing.linear, useNativeDriver: true });
    });
    const printing = Animated.sequence(steps);
    printing.start(({ finished }) => {
      if (!finished) return;
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(() => {});
      onPrinted?.();
    });
    return () => printing.stop();
    // onPrinted is the parent's; a new one each render must not restart the printing.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stage, paperHeight, reduceMotion, feed]);

  const translateY = feed.interpolate({ inputRange: [-1, 0], outputRange: [-(paperHeight - 2), 0] });
  const status = { processing: t('placingOrder'), printing: t('printingReceipt'), complete: t('orderPlaced') }[stage];

  return (
    <View style={styles.root} accessibilityLabel={t('receipt')}>
      <View style={styles.machine}>
        <View style={styles.header}>
          <MarkLoader size={22} color={PAPER} running={false} done />
          <View style={styles.lights}>
            <View style={[styles.light, { backgroundColor: stage === 'complete' ? GREEN : '#5A4E45' }]} />
            <View style={[styles.light, { backgroundColor: '#5A4E45' }]} />
          </View>
        </View>
        <View style={styles.screen}>
          {screen}
          <View style={styles.status} accessibilityLiveRegion="polite">
            {stage === 'complete' ? (
              <Ionicons name="checkmark-circle" size={18} color={GREEN} />
            ) : (
              <ActivityIndicator size="small" color="#B9ADA2" />
            )}
            <Text numberOfLines={1} style={styles.statusText}>
              {status}
            </Text>
          </View>
        </View>
        <View style={styles.slot} />
      </View>

      <View style={[styles.output, { height: paperHeight || undefined, opacity: stage === 'processing' ? 0 : 1 }]}>
        {paper ? (
          <Animated.View
            style={{ transform: [{ translateY }] }}
            onLayout={(event) => setPaperHeight(Math.ceil(event.nativeEvent.layout.height))}>
            <View style={styles.paper}>{paper}</View>
            <Svg width="100%" height={TOOTH_DEPTH} viewBox={`0 0 ${TEETH * 2} ${TOOTH_DEPTH}`} preserveAspectRatio="none">
              <Polygon
                fill={PAPER}
                points={[
                  `0,0 ${TEETH * 2},0`,
                  ...Array.from({ length: TEETH * 2 }, (_, index) => {
                    const x = TEETH * 2 - (index + 1);
                    return `${x},${index % 2 === 0 ? TOOTH_DEPTH : 0}`;
                  }),
                ].join(' ')}
              />
            </Svg>
          </Animated.View>
        ) : null}
      </View>
    </View>
  );
}

// One "label ..... value" line of the receipt.
export function ReceiptRow({ label, value, bold }: { label: string; value: string; bold?: boolean }) {
  return (
    <View style={styles.row}>
      <Text style={[styles.paperText, styles.rowLabel, bold && styles.bold]} numberOfLines={2}>
        {label}
      </Text>
      <Text style={[styles.paperText, bold && styles.bold]}>{value}</Text>
    </View>
  );
}

// A dashed line across the receipt.
export function ReceiptRule() {
  return <View style={styles.rule} />;
}

export function ReceiptText({ children, center, bold, muted }: { children: ReactNode; center?: boolean; bold?: boolean; muted?: boolean }) {
  return (
    <Text style={[styles.paperText, center && styles.center, bold && styles.bold, muted && styles.muted]}>{children}</Text>
  );
}

const styles = StyleSheet.create({
  root: {
    width: '100%',
    maxWidth: 380,
    alignSelf: 'center',
    alignItems: 'center',
  },
  machine: {
    width: '100%',
    borderRadius: 24,
    padding: 12,
    paddingBottom: 32,
    backgroundColor: MACHINE,
    borderWidth: 1,
    borderColor: '#000000',
    shadowColor: '#000000',
    shadowOpacity: 0.3,
    shadowRadius: 18,
    shadowOffset: { width: 0, height: 12 },
    elevation: 8,
  },
  header: {
    height: 40,
    flexDirection: 'row',
    alignItems: 'flex-start',
    justifyContent: 'space-between',
    paddingHorizontal: 4,
  },
  lights: {
    flexDirection: 'row',
    gap: 6,
    paddingTop: 6,
  },
  light: {
    width: 8,
    height: 8,
    borderRadius: 4,
  },
  screen: {
    gap: 14,
    borderRadius: 12,
    padding: 16,
    backgroundColor: SCREEN,
    borderWidth: 1,
    borderColor: '#000000',
  },
  status: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
  },
  statusText: {
    flex: 1,
    color: '#B9ADA2',
    fontSize: 12,
    fontWeight: '600',
  },
  slot: {
    position: 'absolute',
    left: 24,
    right: 24,
    bottom: 12,
    height: 8,
    borderRadius: 4,
    backgroundColor: '#000000',
  },
  output: {
    width: '86%',
    marginTop: -20,
    overflow: 'hidden',
    zIndex: 1,
  },
  paper: {
    gap: 6,
    paddingHorizontal: 20,
    paddingTop: 26,
    paddingBottom: 22,
    backgroundColor: PAPER,
  },
  paperText: {
    color: INK,
    fontFamily: RECEIPT_FONT,
    fontSize: 13,
    lineHeight: 19,
  },
  row: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    gap: 12,
  },
  rowLabel: {
    flex: 1,
    textAlign: 'left',
  },
  center: {
    textAlign: 'center',
  },
  bold: {
    fontWeight: '700',
  },
  muted: {
    color: '#7A6E64',
  },
  rule: {
    marginVertical: 6,
    borderTopWidth: 1,
    borderStyle: 'dashed',
    borderColor: '#B9ADA2',
  },
});
