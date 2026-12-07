import Ionicons from '@expo/vector-icons/Ionicons';
import { Image } from 'expo-image';
import { useLocalSearchParams } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import { FlatList, Pressable, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import EmptyState from '@/components/empty-state';
import ErrorState, { LoadMoreError } from '@/components/error-state';
import MarkLoader from '@/components/mark-loader';
import { formatDate } from '@/components/order-status';
import PhotoViewer from '@/components/photo-viewer';
import RatingStars from '@/components/rating-stars';
import { SkeletonBlock } from '@/components/skeleton';
import { fetchReviews, type Review, type ReviewSummary } from '@/data/products-api';
import { useSettings } from '@/settings/settings-context';
import { useGlassTop } from '@/utils/glass-header';

const GUTTER = 16;

// A product's reviews ("Open reviews" on its page): the summary at the top, then what each
// customer said, newest first, 20 at a time as the list scrolls.
export default function ReviewsScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { colors, language, t } = useSettings();
  const insets = useSafeAreaInsets();
  const top = useGlassTop();
  const [summary, setSummary] = useState<ReviewSummary | null>(null);
  const [reviews, setReviews] = useState<Review[]>([]);
  const [next, setNext] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [moreFailed, setMoreFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [viewing, setViewing] = useState<string | null>(null);
  // Each load gets a number; an answer that arrives after a newer load started is ignored.
  const requestId = useRef(0);

  useEffect(() => {
    const request = ++requestId.current;
    setLoading(true);
    setFailed(false);
    setMoreFailed(false);
    fetchReviews(id)
      .then((page) => {
        if (request !== requestId.current) return;
        setSummary(page.summary);
        setReviews(page.items);
        setNext(page.next);
      })
      .catch(() => {
        if (request === requestId.current) setFailed(true);
      })
      .finally(() => {
        if (request === requestId.current) setLoading(false);
      });
  }, [id, attempt]);

  function loadMore() {
    if (loading || next === null) return;
    const request = ++requestId.current;
    setLoading(true);
    setMoreFailed(false);
    fetchReviews(id, next)
      .then((page) => {
        if (request !== requestId.current) return;
        setReviews((shown) => [...shown, ...page.items.filter((item) => !shown.some((s) => s.id === item.id))]);
        setNext(page.next);
      })
      .catch(() => {
        if (request === requestId.current) setMoreFailed(true);
      })
      .finally(() => {
        if (request === requestId.current) setLoading(false);
      });
  }

  return (
    <>
      <FlatList
        data={reviews}
        keyExtractor={(item) => item.id}
        style={{ backgroundColor: colors.background }}
        contentContainerStyle={[styles.list, { paddingTop: GUTTER + top, paddingBottom: insets.bottom + 24 }]}
        scrollIndicatorInsets={{ top }}
        onEndReached={loadMore}
        onEndReachedThreshold={0.6}
        ItemSeparatorComponent={() => <View style={[styles.line, { backgroundColor: colors.border }]} />}
        renderItem={({ item }) => (
          <View style={styles.review}>
            <View style={styles.reviewTop}>
              <Text numberOfLines={1} style={[styles.name, { color: colors.text, textAlign: 'left' }]}>
                {item.name ?? t('moodaCustomer')}
              </Text>
              <Text style={[styles.date, { color: colors.muted }]}>{formatDate(item.ratedAt, language)}</Text>
            </View>
            <Stars stars={item.stars} />
            {item.comment !== '' && (
              <Text style={[styles.comment, { color: colors.text, textAlign: 'left' }]}>{item.comment}</Text>
            )}
            {item.photoUrl && (
              <Pressable
                onPress={() => setViewing(item.photoUrl)}
                accessibilityRole="imagebutton"
                accessibilityLabel={t('ratingPhoto')}>
                <Image
                  source={{ uri: item.photoUrl }}
                  style={[styles.photo, { backgroundColor: colors.surface }]}
                  contentFit="cover"
                  transition={150}
                />
              </Pressable>
            )}
          </View>
        )}
        ListHeaderComponent={summary && summary.count > 0 ? <Summary summary={summary} /> : undefined}
        ListEmptyComponent={
          loading ? (
            <View style={styles.skeleton}>
              <SkeletonBlock width="100%" height={110} radius={16} />
              <SkeletonBlock width="100%" height={80} radius={12} />
              <SkeletonBlock width="100%" height={80} radius={12} />
            </View>
          ) : failed ? (
            <ErrorState onRetry={() => setAttempt((n) => n + 1)} />
          ) : (
            <EmptyState icon="star-outline" title={t('noReviews')} hint={t('noReviewsHint')} />
          )
        }
        ListFooterComponent={
          reviews.length > 0 && loading ? (
            <MarkLoader style={styles.spinner} />
          ) : moreFailed ? (
            <LoadMoreError onRetry={loadMore} />
          ) : undefined
        }
      />
      {viewing && <PhotoViewer photos={[viewing]} startIndex={0} onClose={() => setViewing(null)} />}
    </>
  );
}

// One review's stars, without the count RatingStars shows.
function Stars({ stars }: { stars: number }) {
  const { colors } = useSettings();
  return (
    <View style={styles.stars}>
      {[1, 2, 3, 4, 5].map((n) => (
        <Ionicons key={n} name={stars >= n ? 'star' : 'star-outline'} size={14} color={colors.star} />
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
  list: {
    paddingHorizontal: GUTTER,
    flexGrow: 1,
  },
  line: {
    height: StyleSheet.hairlineWidth,
  },
  review: {
    gap: 8,
    paddingVertical: 16,
  },
  reviewTop: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  name: {
    flex: 1,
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
  comment: {
    fontSize: 15,
    lineHeight: 22,
  },
  photo: {
    width: 120,
    height: 120,
    borderRadius: 12,
  },
  summary: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    gap: 18,
    borderRadius: 16,
    borderWidth: StyleSheet.hairlineWidth,
    padding: 16,
    marginBottom: 8,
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
    gap: 14,
  },
  spinner: {
    marginVertical: 16,
  },
});
