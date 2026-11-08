import { useEffect, useMemo, useRef, useState } from 'react';
import { Animated, Easing, View, type StyleProp, type ViewStyle } from 'react-native';
import Svg, { Path } from 'react-native-svg';

import { useSettings } from '@/settings/settings-context';

// The M from the Mooda wordmark (mooda-logo.ts), in its own box.
const VIEW = { width: 1213, height: 996 };
const LENGTH = 6573;
const M = 'M266 298C266 300 265 302 265 303C260 316 260 342 260 355C259 396 259 437 259 477C259 558 258 638 260 718C260 727 260 735 260 744C262 779 259 827 283 855C304 880 340 874 365 889C382 900 393 922 385 943C377 961 362 964 344 964C343 964 339 964 339 964C292 964 244 963 196 963C196 963 187 963 186 963C150 963 114 964 77 964C72 964 67 964 62 963C49 962 38 953 35 940C30 917 40 896 62 886C85 876 113 875 134 857C158 836 159 789 160 761C160 761 160 756 160 755C161 692 161 628 161 565C161 452 162 338 161 225C160 205 161 182 154 163C144 136 125 131 101 122C84 115 72 103 75 84C81 52 113 41 140 38C182 32 231 31 272 41C311 51 339 77 359 112C374 139 389 168 404 196C431 245 457 294 484 343C501 372 517 402 533 432C533 432 536 438 536 438C548 458 559 478 571 498C575 504 579 511 583 516C604 542 614 535 630 510C630 510 633 505 633 505C655 466 678 428 700 390C714 367 727 343 741 321C775 265 807 209 841 153C841 153 845 148 845 148C869 108 891 72 935 51C976 31 1039 30 1082 38C1111 43 1137 62 1133 93C1129 120 1104 119 1085 128C1055 143 1054 184 1054 213C1053 224 1053 235 1053 246C1054 319 1053 392 1054 465C1054 465 1055 471 1055 471C1055 481 1055 492 1056 503C1058 589 1057 674 1059 760C1059 766 1060 771 1060 777C1063 828 1068 866 1123 880C1133 883 1143 884 1152 888C1178 898 1183 927 1168 949C1157 966 1134 964 1116 964C1073 964 1029 964 986 963C904 962 892 923 892 845C892 785 890 727 889 667C888 591 889 515 886 439C886 422 886 369 864 358C836 343 817 380 805 398C772 451 739 506 708 560C694 584 679 607 665 631C652 655 638 678 623 701C609 725 589 747 558 746C529 745 510 726 496 702C488 690 481 678 474 666C474 666 472 662 472 662C465 649 458 636 450 623C435 597 422 571 407 545C384 505 363 464 340 423C321 388 302 353 282 318C277 309 274 305 266 298Z';

// A part of the outline that runs around the M, one lap per RUN_TIME.
const RUN_PART = 0.3;
const RUN_TIME = 1100;
// Once done, the outline closes and the M fills in.
const CLOSE = 450;
const FILL = 250;

const AnimatedPath = Animated.createAnimatedComponent(Path);

type Props = {
  // The M's width on screen.
  size?: number;
  color?: string;
  // The line runs around the M while true; when false only the faint outline shows.
  running?: boolean;
  // Set to true when the wait is over: the outline closes, the M fills in, then onFinished is called.
  done?: boolean;
  onFinished?: () => void;
  style?: StyleProp<ViewStyle>;
};

// A small Mooda M that a line traces while something loads, used in place of a spinning circle.
export default function MarkLoader({ size = 28, color, running = true, done = false, onFinished, style }: Props) {
  const { colors } = useSettings();
  const ink = color ?? colors.tint;
  const [run] = useState(() => new Animated.Value(0));
  const [runOpacity] = useState(() => new Animated.Value(running ? 1 : 0));
  const [close] = useState(() => new Animated.Value(0));
  const [fill] = useState(() => new Animated.Value(0));
  const runOffset = useMemo(() => run.interpolate({ inputRange: [0, 1], outputRange: [0, -LENGTH] }), [run]);
  const closeOffset = useMemo(() => close.interpolate({ inputRange: [0, 1], outputRange: [LENGTH, 0] }), [close]);
  // Keeps the latest onFinished without restarting the animation when the parent draws again.
  const finished = useRef(onFinished);
  useEffect(() => {
    finished.current = onFinished;
  });

  // SVG drawing can't run on the native driver, so these use the JS one.
  useEffect(() => {
    if (!running || done) return;
    runOpacity.setValue(1);
    const lap = Animated.loop(
      Animated.timing(run, { toValue: 1, duration: RUN_TIME, easing: Easing.linear, useNativeDriver: false }),
    );
    lap.start();
    return () => {
      lap.stop();
      runOpacity.setValue(0);
    };
  }, [running, done, run, runOpacity]);

  useEffect(() => {
    if (!done) return;
    const end = Animated.sequence([
      Animated.timing(close, { toValue: 1, duration: CLOSE, easing: Easing.inOut(Easing.cubic), useNativeDriver: false }),
      Animated.timing(fill, { toValue: 1, duration: FILL, easing: Easing.out(Easing.quad), useNativeDriver: false }),
    ]);
    end.start(({ finished: completed }) => {
      if (completed) finished.current?.();
    });
    return () => end.stop();
  }, [done, close, fill]);

  // The line keeps the same thickness on screen, a little thicker on a big M.
  const stroke = (Math.max(1.5, size / 36) * VIEW.width) / size;

  return (
    <View style={[{ alignItems: 'center' }, style]} accessibilityRole="progressbar">
      <Svg width={size} height={(size * VIEW.height) / VIEW.width} viewBox={`0 0 ${VIEW.width} ${VIEW.height}`}>
        <AnimatedPath d={M} fill={ink} fillOpacity={fill} />
        <Path d={M} fill="none" stroke={ink} strokeWidth={stroke} strokeLinejoin="round" opacity={0.25} />
        <AnimatedPath
          d={M}
          fill="none"
          stroke={ink}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeLinejoin="round"
          strokeDasharray={[LENGTH * RUN_PART, LENGTH * (1 - RUN_PART)]}
          strokeDashoffset={runOffset}
          strokeOpacity={runOpacity}
        />
        <AnimatedPath
          d={M}
          fill="none"
          stroke={ink}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeLinejoin="round"
          strokeDasharray={[LENGTH, LENGTH]}
          strokeDashoffset={closeOffset}
        />
      </Svg>
    </View>
  );
}