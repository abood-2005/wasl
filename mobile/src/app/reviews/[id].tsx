import Ionicons from '@expo/vector-icons/Ionicons';
import { Image } from 'expo-image';
import { useLocalSearchParams } from 'expo-router';
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import {
  AccessibilityInfo,
  Alert,
  Animated,
  PanResponder,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  useWindowDimensions,
  View,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useAuth } from '@/auth/auth-context';
import EmptyState from '@/components/empty-state';
import ErrorState from '@/components/error-state';
import MarkLoader from '@/components/mark-loader';
import { formatDate } from '@/components/order-status';
import PhotoViewer from '@/components/photo-viewer';
import RatingStars from '@/components/rating-stars';
import ReportSheet from '@/components/report-sheet';
import { SkeletonBlock } from '@/components/skeleton';
import { SOFT_SHADOW } from '@/constants/colors';
import { fetchReviews, type Review, type ReviewSummary } from '@/data/products-api';
import {
  readHiddenReviews,
  rememberHiddenReview,
  reportReview,
  reviewKey,
  showHiddenPeople,
  type ReviewReason,
} from '@/data/reports-api';
import type { StringKey } from '@/i18n/strings';
import { useSettings } from '@/settings/settings-context';
import { useGlassTop } from '@/utils/glass-header';

const GUTTER = 16;
// How many cards are drawn: the one on top and two peeking out under it.
const STACK = 3;
// Each card under the top one is this much smaller and lower.
const BEHIND_SCALE = 0.06;
const BEHIND_DROP = 14;
// A swipe this far (part of the screen's width), or this fast, moves to the next card.
const SWIPE_DISTANCE = 0.28;
const SWIPE_SPEED = 0.6;
// Loads the next 20 when this few cards are left.
const LOAD_AHEAD = 4;
const REASONS: { value: ReviewReason; label: StringKey }[] = [
  { value: 'offensive', label: 'reportOffensive' },
  { value: 'photo', label: 'reportPhoto' },
  { value: 'private', label: 'reportPrivate' },
  { value: 'spam', label: 'reportSpam' },
  { value: 'other', label: 'reportOther' },
];

// A product's reviews ("Open reviews" on its page): the summary at the top, then the reviews
// as a stack of cards, newest on top. Swipe the top card away for the next one, or the other
// way to bring the last one back; the arrows under the stack do the same. The flag on a card
// reports it to Mooda, then asks whether to hide it on this phone.
export default function ReviewsScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { customer } = useAuth();
  const token = customer?.token;
  const { colors, isRTL, t } = useSettings();
  const insets = useSafeAreaInsets();
  const top = useGlassTop();
  const { width, height } = useWindowDimensions();
  const cardWidth = width - GUTTER * 2;
  const cardHeight = Math.min(460, Math.max(320, height * 0.5));
  const [summary, setSummary] = useState<ReviewSummary | null>(null);
  const [reviews, setReviews] = useState<Review[]>([]);
  const [next, setNext] = useState<string | null>(null);
  const [shown, setShown] = useState(0);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [moreFailed, setMoreFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [viewing, setViewing] = useState<string | null>(null);
  const [reporting, setReporting] = useState<Review | null>(null);
  const [hiddenPeople, setHiddenPeople] = useState(0);
  // Whether the report being sent also hid the person: the list is then loaded again.
  const personHidden = useRef(false);
  const [reduceMotion, setReduceMotion] = useState(false);
  // Each load gets a number; an answer that arrives after a newer load started is ignored.
  const requestId = useRef(0);
  // Where the top card is, sideways (follows the finger).
  const [drag] = useState(() => new Animated.Value(0));
  // While a card flies away or comes back, other swipes wait.
  const moving = useRef(false);
  // Where the new top card starts after a move (0, or off screen when one comes back).
  const enterFrom = useRef(0);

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

  useEffect(() => {
    const request = ++requestId.current;
    setLoading(true);
    setFailed(false);
    setMoreFailed(false);
    Promise.all([fetchReviews(id, undefined, token), readHiddenReviews()])
      .then(([page, hidden]) => {
        if (request !== requestId.current) return;
        setSummary(page.summary);
        setHiddenPeople(page.hiddenPeople ?? 0);
        setReviews(page.items.filter((item) => !hidden.includes(reviewKey(id, item.id))));
        setNext(page.next);
        setShown(0);
      })
      .catch(() => {
        if (request === requestId.current) setFailed(true);
      })
      .finally(() => {
        if (request === requestId.current) setLoading(false);
      });
  }, [id, attempt, token]);

  function loadMore() {
    if (loading || next === null) return;
    const request = ++requestId.current;
    setLoading(true);
    setMoreFailed(false);
    Promise.all([fetchReviews(id, next, token), readHiddenReviews()])
      .then(([page, hidden]) => {
        if (request !== requestId.current) return;
        const items = page.items.filter((item) => !hidden.includes(reviewKey(id, item.id)));
        setReviews((had) => [...had, ...items.filter((item) => !had.some((s) => s.id === item.id))]);
        setNext(page.next);
      })
      .catch(() => {
        if (request === requestId.current) setMoreFailed(true);
      })
      .finally(() => {
        if (request === requestId.current) setLoading(false);
      });
  }

  // The next 20 come in before the last cards are reached, also when every review so far was
  // hidden on this phone. After a failure, "Try again" loads them.
  useEffect(() => {
    if (!moreFailed && shown >= reviews.length - LOAD_AHEAD) loadMore();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shown, reviews.length, next, loading]);

  async function sendReport(review: Review, reason: ReviewReason, hidePerson: boolean) {
    personHidden.current = false;
    const answer = await reportReview(id, review.id, reason, hidePerson, token);
    personHidden.current = answer.personHidden;
    // Hiding the person hides this review too, so there is nothing left to ask.
    return !answer.personHidden;
  }

  function closeReport(review: Review, sent: boolean, hide: boolean) {
    setReporting(null);
    if (!sent) return;
    if (personHidden.current) {
      setAttempt((n) => n + 1);
      return;
    }
    if (!hide) return;
    rememberHiddenReview(reviewKey(id, review.id));
    const left = reviews.filter((item) => item.id !== review.id);
    setReviews(left);
    setShown((n) => Math.max(0, Math.min(n, left.length - 1)));
  }

  function showPeopleAgain() {
    if (!token) return;
    showHiddenPeople(token)
      .then(() => setAttempt((n) => n + 1))
      .catch(() => Alert.alert(t('errorTitle'), t('reportFailed')));
  }

  const hiddenNote = hiddenPeople > 0 && token !== undefined && (
    <Pressable onPress={showPeopleAgain} accessibilityRole="button" hitSlop={8}>
      <Text style={[styles.hiddenNote, { color: colors.tint }]}>
        {t('hiddenPeople').replace('{n}', String(hiddenPeople))}
      </Text>
    </Pressable>
  );

  // Before the new top card is drawn: put it where it starts, then bring it in.
  useLayoutEffect(() => {
    drag.setValue(enterFrom.current);
    if (enterFrom.current !== 0) {
      enterFrom.current = 0;
      Animated.spring(drag, { toValue: 0, useNativeDriver: false, bounciness: 4, speed: 14 }).start(() => {
        moving.current = false;
      });
    } else {
      moving.current = false;
    }
  }, [shown, drag]);

  // `forward`: to the next card (it leaves towards the start side). In Arabic, the sides swap.
  const away = (forward: boolean) => (forward ? -1 : 1) * (isRTL ? -1 : 1) * width * 1.3;
  const canGo = (forward: boolean) => (forward ? shown < reviews.length - 1 : shown > 0);

  function go(forward: boolean) {
    if (moving.current || !canGo(forward)) return;
    moving.current = true;
    if (forward) {
      // The top card flies off; the one under it is already in place.
      Animated.timing(drag, { toValue: away(true), duration: reduceMotion ? 0 : 220, useNativeDriver: false }).start(
        () => setShown((n) => n + 1),
      );
    } else {
      // The last card comes back from the side it left on, onto the top of the stack.
      enterFrom.current = reduceMotion ? 0 : away(true);
      setShown((n) => n - 1);
    }
  }

  function settle() {
    Animated.spring(drag, { toValue: 0, useNativeDriver: false, bounciness: 8, speed: 16 }).start();
  }

  // What a swipe does, read when it happens (the swipe itself is made once, below).
  const swipe = useRef({
    move: (_dx: number) => {},
    release: (_dx: number, _vx: number) => {},
  });
  swipe.current = {
    move: (dx) => {
      const forward = dx * (isRTL ? -1 : 1) < 0;
      // Past the first or the last card, it moves only a little, like a rubber band.
      drag.setValue(canGo(forward) ? dx : dx * 0.25);
    },
    release: (dx, vx) => {
      const along = dx * (isRTL ? -1 : 1);
      const speed = vx * (isRTL ? -1 : 1);
      if ((along < -width * SWIPE_DISTANCE || speed < -SWIPE_SPEED) && canGo(true)) {
        go(true);
      } else if ((along > width * SWIPE_DISTANCE || speed > SWIPE_SPEED) && canGo(false)) {
        // The top card goes back to its place; the last one comes back over it.
        drag.setValue(0);
        go(false);
      } else {
        settle();
      }
    },
  };
  const [pan] = useState(() =>
    PanResponder.create({
      // Only sideways moves: up and down still scroll the page or a long comment.
      onMoveShouldSetPanResponder: (_event, move) =>
        !moving.current && Math.abs(move.dx) > 8 && Math.abs(move.dx) > Math.abs(move.dy) * 1.5,
      onPanResponderTerminationRequest: () => false,
      onPanResponderMove: (_event, move) => swipe.current.move(move.dx),
      onPanResponderRelease: (_event, move) => swipe.current.release(move.dx, move.vx),
      onPanResponderTerminate: () => swipe.current.release(0, 0),
    }),
  );

  const total = next === null ? reviews.length : Math.max(summary?.count ?? 0, reviews.length);

  if (reviews.length === 0) {
    return (
      <View style={[styles.screen, { backgroundColor: colors.background, paddingTop: GUTTER + top }]}>
        {loading || (next !== null && !moreFailed && !failed) ? (
          <View style={styles.skeleton}>
            <SkeletonBlock width="100%" height={110} radius={16} />
            <SkeletonBlock width="100%" height={cardHeight} radius={22} />
          </View>
        ) : failed || moreFailed ? (
          <ErrorState onRetry={() => setAttempt((n) => n + 1)} />
        ) : (
          <>
            <EmptyState icon="star-outline" title={t('noReviews')} hint={t('noReviewsHint')} />
            {hiddenNote}
          </>
        )}
      </View>
    );
  }

  const cards = reviews.slice(shown, shown + STACK);
  return (
    <ScrollView
      style={{ backgroundColor: colors.background }}
      contentContainerStyle={[styles.content, { paddingTop: GUTTER + top, paddingBottom: insets.bottom + 24 }]}
      scrollIndicatorInsets={{ top }}>
      {summary && summary.count > 0 && <Summary summary={summary} />}

      <View style={{ height: cardHeight + BEHIND_DROP * (STACK - 1) }}>
        {/* Drawn from the back, so the top card is last (in front). */}
        {cards
          .map((review, depth) => {
            const isTop = depth === 0;
            // The cards under the top one move up and grow as the top one is swiped away.
            const lift = drag.interpolate({
              inputRange: [-width, 0, width],
              outputRange: [1, 0, 1],
              extrapolate: 'clamp',
            });
            const place = Animated.subtract(depth, lift);
            const style = isTop
              ? {
                  transform: [
                    { translateX: drag },
                    {
                      rotate: drag.interpolate({
                        inputRange: [-width, 0, width],
                        outputRange: reduceMotion ? ['0deg', '0deg', '0deg'] : ['-10deg', '0deg', '10deg'],
                      }),
                    },
                  ],
                }
              : {
                  transform: [
                    { translateY: Animated.multiply(place, BEHIND_DROP) },
                    { scale: Animated.subtract(1, Animated.multiply(place, BEHIND_SCALE)) },
                  ],
                };
            return (
              <Animated.View
                key={review.id}
                {...(isTop ? pan.panHandlers : {})}
                pointerEvents={isTop ? 'auto' : 'none'}
                importantForAccessibility={isTop ? 'auto' : 'no-hide-descendants'}
                accessibilityElementsHidden={!isTop}
                style={[styles.cardBox, { width: cardWidth, height: cardHeight }, style]}>
                <ReviewCard
                  review={review}
                  onPhoto={() => review.photoUrl && setViewing(review.photoUrl)}
                  onReport={() => setReporting(review)}
                />
              </Animated.View>
            );
          })
          .reverse()}
      </View>

      <View style={[styles.controls, { flexDirection: isRTL ? 'row-reverse' : 'row' }]}>
        <RoundButton icon="chevron-back" label={t('previousReview')} disabled={!canGo(false)} onPress={() => go(false)} />
        <View style={styles.counter}>
          {loading && shown >= reviews.length - 1 ? (
            <MarkLoader />
          ) : moreFailed ? (
            <Pressable onPress={loadMore} accessibilityRole="button" hitSlop={8}>
              <Text style={[styles.retry, { color: colors.tint }]}>{t('tryAgain')}</Text>
            </Pressable>
          ) : (
            <Text style={[styles.counterText, { color: colors.muted }]}>{`\u2066${shown + 1} / ${total}\u2069`}</Text>
          )}
        </View>
        <RoundButton icon="chevron-forward" label={t('nextReview')} disabled={!canGo(true)} onPress={() => go(true)} />
      </View>
      <Text style={[styles.swipeHint, { color: colors.muted }]}>{t('swipeReviews')}</Text>
      {hiddenNote}

      {viewing && <PhotoViewer photos={[viewing]} startIndex={0} onClose={() => setViewing(null)} />}
      {reporting && (
        <ReportSheet
          title="reportReview"
          hint="reportReviewHint"
          reasons={REASONS}
          canHidePerson={customer !== null && reporting.name !== null}
          onSend={(reason, hidePerson) => sendReport(reporting, reason, hidePerson)}
          onClose={(sent, hide) => closeReport(reporting, sent, hide)}
        />
      )}
    </ScrollView>
  );
}

// One review on its card: who, when, the stars, what they said, and their photo.
function ReviewCard({
  review,
  onPhoto,
  onReport,
}: {
  review: Review;
  onPhoto: () => void;
  onReport: () => void;
}) {
  const { colors, language, t } = useSettings();
  const name = review.name ?? t('moodaCustomer');
  return (
    <View style={[styles.card, { backgroundColor: colors.card, borderColor: colors.border }]}>
      <View style={styles.cardTop}>
        <View style={[styles.initial, { backgroundColor: colors.surface }]}>
          <Text style={[styles.initialText, { color: colors.text }]}>{name.charAt(0).toUpperCase()}</Text>
        </View>
        <View style={styles.who}>
          <Text numberOfLines={1} style={[styles.name, { color: colors.text, textAlign: 'left' }]}>
            {name}
          </Text>
          <Text style={[styles.date, { color: colors.muted, textAlign: 'left' }]}>
            {formatDate(review.ratedAt, language)}
          </Text>
        </View>
        <Stars stars={review.stars} />
        <Pressable onPress={onReport} hitSlop={12} accessibilityRole="button" accessibilityLabel={t('reportReview')}>
          <Ionicons name="flag-outline" size={18} color={colors.muted} />
        </Pressable>
      </View>
      {review.comment !== '' && (
        <ScrollView style={styles.commentBox} nestedScrollEnabled showsVerticalScrollIndicator={false}>
          <Text style={[styles.comment, { color: colors.text, textAlign: 'left' }]}>{review.comment}</Text>
        </ScrollView>
      )}
      {review.photoUrl ? (
        <Pressable
          onPress={onPhoto}
          accessibilityRole="imagebutton"
          accessibilityLabel={t('ratingPhoto')}
          style={[styles.photoBox, review.comment === '' && styles.photoOnly]}>
          <Image
            source={{ uri: review.photoUrl }}
            style={[styles.photo, { backgroundColor: colors.surface }]}
            contentFit="cover"
            transition={150}
          />
        </Pressable>
      ) : (
        review.comment === '' && (
          <View style={styles.starsOnly}>
            <Ionicons name="star" size={48} color={colors.star} />
            <Text style={[styles.starsOnlyText, { color: colors.muted }]}>{t('starsOnlyReview')}</Text>
          </View>
        )
      )}
    </View>
  );
}

function RoundButton({
  icon,
  label,
  disabled,
  onPress,
}: {
  icon: 'chevron-back' | 'chevron-forward';
  label: string;
  disabled: boolean;
  onPress: () => void;
}) {
  const { colors, isRTL } = useSettings();
  // The arrows point the way the cards go, so they flip in Arabic.
  const name = isRTL ? (icon === 'chevron-back' ? 'chevron-forward' : 'chevron-back') : icon;
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled }}
      style={({ pressed }) => [
        styles.round,
        { backgroundColor: colors.card, borderColor: colors.border },
        disabled && styles.roundOff,
        pressed && styles.roundPressed,
      ]}>
      <Ionicons name={name} size={22} color={colors.text} />
    </Pressable>
  );
}

// One review's stars, without the count RatingStars shows.
function Stars({ stars }: { stars: number }) {
  const { colors } = useSettings();
  return (
    <View style={styles.stars}>
      {[1, 2, 3, 4, 5].map((n) => (
        <Ionicons key={n} name={stars >= n ? 'star' : 'star-outline'} size={15} color={colors.star} />
      ))}
    </View>
  );
}

// The average, how many reviewed, and a bar for each number of stars.
function Summary({ summary }: { summary: ReviewSummary }) {
  const { colors, t } = useSettings();
  const most = Math.max(...Object.values(summary.stars), 1);
  return (
    <View style={[styles.summary, { backgroundColor: colors.card, borderColor: colors.border }]}>
      <View style={styles.average}>
        <Text style={[styles.averageNumber, { color: colors.text }]}>{(summary.average ?? 0).toFixed(1)}</Text>
        <RatingStars rating={summary.average ?? 0} count={summary.count} size={13} />
      </View>
      <View style={styles.bars}>
        {(['5', '4', '3', '2', '1'] as const).map((stars) => (
          <View key={stars} style={styles.barRow}>
            <Text style={[styles.barLabel, { color: colors.muted }]}>{stars}</Text>
            <Ionicons name="star" size={11} color={colors.star} />
            <View style={[styles.barTrack, { backgroundColor: colors.surface }]}>
              <View
                style={[
                  styles.barFill,
                  { backgroundColor: colors.star, width: `${(summary.stars[stars] / most) * 100}%` },
                ]}
              />
            </View>
          </View>
        ))}
      </View>
      <Text style={[styles.summaryNote, { color: colors.muted, textAlign: 'left' }]}>{t('reviewsNote')}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
    paddingHorizontal: GUTTER,
  },
  content: {
    paddingHorizontal: GUTTER,
    gap: 18,
  },
  cardBox: {
    position: 'absolute',
    top: 0,
    left: 0,
  },
  card: {
    flex: 1,
    gap: 14,
    borderRadius: 22,
    borderWidth: StyleSheet.hairlineWidth,
    padding: 18,
    boxShadow: SOFT_SHADOW,
  },
  cardTop: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  initial: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 42,
    height: 42,
    borderRadius: 21,
  },
  initialText: {
    fontSize: 18,
    fontWeight: '700',
  },
  who: {
    flex: 1,
    gap: 2,
  },
  name: {
    fontSize: 16,
    fontWeight: '700',
  },
  date: {
    fontSize: 13,
  },
  stars: {
    flexDirection: 'row',
    gap: 1,
  },
  commentBox: {
    flexGrow: 0,
    flexShrink: 1,
  },
  comment: {
    fontSize: 16,
    lineHeight: 24,
  },
  photoBox: {
    flex: 1,
    minHeight: 120,
  },
  photoOnly: {
    flex: 1,
  },
  photo: {
    width: '100%',
    height: '100%',
    borderRadius: 16,
  },
  starsOnly: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
  },
  starsOnlyText: {
    fontSize: 14,
  },
  controls: {
    alignItems: 'center',
    justifyContent: 'center',
    gap: 24,
  },
  round: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 48,
    height: 48,
    borderRadius: 24,
    borderWidth: StyleSheet.hairlineWidth,
  },
  roundOff: {
    opacity: 0.35,
  },
  roundPressed: {
    transform: [{ scale: 0.94 }],
  },
  counter: {
    alignItems: 'center',
    minWidth: 72,
  },
  counterText: {
    fontSize: 15,
    fontWeight: '600',
  },
  retry: {
    fontSize: 15,
    fontWeight: '600',
  },
  swipeHint: {
    fontSize: 13,
    textAlign: 'center',
    marginTop: -8,
  },
  hiddenNote: {
    fontSize: 13,
    fontWeight: '600',
    textAlign: 'center',
  },
  summary: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    gap: 18,
    borderRadius: 16,
    borderWidth: StyleSheet.hairlineWidth,
    padding: 16,
  },
  average: {
    alignItems: 'center',
    gap: 6,
  },
  averageNumber: {
    fontSize: 40,
    fontWeight: '800',
  },
  bars: {
    flex: 1,
    gap: 4,
  },
  barRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
  },
  barLabel: {
    width: 12,
    fontSize: 12,
    textAlign: 'center',
  },
  barTrack: {
    flex: 1,
    height: 6,
    borderRadius: 3,
    overflow: 'hidden',
  },
  barFill: {
    height: 6,
    borderRadius: 3,
  },
  summaryNote: {
    width: '100%',
    fontSize: 12,
  },
  skeleton: {
    gap: 18,
  },
});
