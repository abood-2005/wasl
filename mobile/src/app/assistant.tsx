import Ionicons from '@expo/vector-icons/Ionicons';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { Image } from 'expo-image';
import { router } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import {
  Alert,
  FlatList,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { track } from '@/analytics/analytics';
import { useAuth } from '@/auth/auth-context';
import MarkLoader from '@/components/mark-loader';
import StatusBadge, { formatOrderDate } from '@/components/order-status';
import ProductCard from '@/components/product-card';
import ReportSheet from '@/components/report-sheet';
import { openLegalPage } from '@/constants/legal';
import { ApiError } from '@/data/api-client';
import { askAssistantStreaming, fetchLeftToday, searchByPhoto } from '@/data/assistant-api';
import { reportAnswer, type AnswerReason } from '@/data/reports-api';
import type { ProductCardItem } from '@/data/types';
import type { StringKey } from '@/i18n/strings';
import { orderKey, type Order } from '@/orders/orders-context';
import { useAiPermission } from '@/settings/ai-permission';
import { useSettings } from '@/settings/settings-context';
import { formatPrice } from '@/utils/format';
import { tapFeedback } from '@/utils/haptics';
import { pickProductPhoto } from '@/utils/product-photo';
import { randomId } from '@/utils/random-id';

// The shopping assistant: the customer describes what they want, asks about their orders, or
// sends a photo of something they like, and Claude answers with products and orders from the API
// (data/assistant-api.ts). The conversation is kept on this phone only, per customer, and only
// the latest messages. Nothing is sent before the customer allowed it (settings/ai-permission.ts),
// and each answer can be reported to Mooda.

type Message = {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  // A photo the customer searched with (the smaller copy on the phone).
  photo?: string;
  // Shown as cards under an answer.
  products?: ProductCardItem[];
  orders?: Order[];
  // An answer the customer reported to Mooda.
  reported?: boolean;
};

const KEPT_MESSAGES = 40;
const LONGEST_MESSAGE = 1000;
const CARD_WIDTH = 150;
const IDEAS: StringKey[] = ['assistantIdea1', 'assistantIdea2', 'assistantIdea3'];
const REASONS: { value: AnswerReason; label: StringKey }[] = [
  { value: 'offensive', label: 'reportOffensive' },
  { value: 'unsafe', label: 'reportUnsafe' },
  { value: 'wrong', label: 'reportWrong' },
  { value: 'other', label: 'reportOther' },
];

function storageKey(phone: string) {
  return `mooda.assistant.${phone}`;
}

// What was saved on the phone, or [] for anything damaged or old.
function readMessages(saved: unknown): Message[] {
  if (!Array.isArray(saved)) return [];
  return saved.filter(
    (item): item is Message =>
      typeof item === 'object' &&
      item !== null &&
      typeof item.id === 'string' &&
      (item.role === 'user' || item.role === 'assistant') &&
      typeof item.text === 'string' &&
      (item.photo === undefined || typeof item.photo === 'string') &&
      (item.products === undefined || Array.isArray(item.products)) &&
      (item.orders === undefined || Array.isArray(item.orders)),
  );
}

export default function AssistantScreen() {
  const { customer } = useAuth();
  const { colors, isRTL, language, t } = useSettings();
  const insets = useSafeAreaInsets();
  const listRef = useRef<FlatList<Message>>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  // Whose saved conversation is shown: saved again only under that phone, so the next person
  // signing in on this phone never gets the last one's.
  const [loadedFor, setLoadedFor] = useState<string | null>(null);
  const [text, setText] = useState('');
  const [sending, setSending] = useState(false);
  // The answer so far, shown while Claude is still writing it.
  const [writing, setWriting] = useState('');
  const [notice, setNotice] = useState<StringKey | null>(null);
  const [left, setLeft] = useState<number | null>(null);
  const [photosLeft, setPhotosLeft] = useState<number | null>(null);
  const phone = customer?.phone;
  const token = customer?.token;
  const { allowed, setAllowed } = useAiPermission(phone);
  const [reporting, setReporting] = useState<Message | null>(null);

  // The customer's saved conversation, and how many messages and photos they have left today.
  useEffect(() => {
    setMessages([]);
    setLoadedFor(null);
    if (!phone || !token) return;
    let current = true;
    AsyncStorage.getItem(storageKey(phone))
      .then((saved) => {
        if (current && saved) setMessages(readMessages(JSON.parse(saved)));
      })
      .catch(() => {})
      .finally(() => {
        if (current) setLoadedFor(phone);
      });
    fetchLeftToday(token)
      .then((counts) => {
        if (!current) return;
        setLeft(counts.messages);
        setPhotosLeft(counts.photos);
      })
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [phone, token]);

  // Saved after every change, once the saved one was read.
  useEffect(() => {
    if (!phone || loadedFor !== phone) return;
    AsyncStorage.setItem(storageKey(phone), JSON.stringify(messages.slice(-KEPT_MESSAGES))).catch(() => {});
  }, [phone, loadedFor, messages]);

  // The newest message in view after each question, answer or notice (once laid out).
  useEffect(() => {
    const timer = setTimeout(() => listRef.current?.scrollToEnd({ animated: true }), 150);
    return () => clearTimeout(timer);
  }, [messages.length, sending, notice]);

  // The words being written stay in view as they come.
  useEffect(() => {
    if (writing) listRef.current?.scrollToEnd({ animated: false });
  }, [writing]);

  async function send(typed: string) {
    const question = typed.trim().slice(0, LONGEST_MESSAGE);
    if (!question || sending || !token || !allowed || left === 0) return;
    tapFeedback();
    const asked: Message = { id: randomId(), role: 'user', text: question };
    const history = [...messages, asked];
    setMessages(history);
    setText('');
    setNotice(null);
    setSending(true);
    try {
      const answer = await askAssistantStreaming(
        token,
        history.map((message) => ({
          role: message.role,
          text: message.text,
          productIds: message.products?.map((product) => product.id),
        })),
        language,
        setWriting,
      );
      setMessages((shown) => [
        ...shown,
        {
          id: randomId(),
          role: 'assistant',
          text: answer.reply,
          products: answer.products.length > 0 ? answer.products : undefined,
          orders: answer.orders.length > 0 ? answer.orders : undefined,
        },
      ]);
      setLeft(answer.messagesLeft);
      track('assistant_answered', {
        request_type: 'text',
        product_count: answer.products.length,
        order_count: answer.orders.length,
      });
    } catch (error) {
      // The question goes back into the box, so the customer can send it again.
      setMessages((shown) => shown.filter((message) => message.id !== asked.id));
      setText(question);
      if (error instanceof ApiError && error.code === 'ai_daily_limit') {
        setNotice('assistantLimit');
        setLeft(0);
      } else {
        setNotice('assistantBusy');
      }
    } finally {
      setSending(false);
      setWriting('');
    }
  }

  // Search by photo: the customer's photo shows in the chat, then Claude's answer with the
  // products most like it. A failed search takes the photo out again.
  async function sendPhoto(source: 'camera' | 'library') {
    if (sending || !token || !allowed || photosLeft === 0) return;
    let photo;
    try {
      photo = await pickProductPhoto(source, t);
    } catch {
      setNotice('assistantBadPhoto');
      return;
    }
    if (!photo) return;
    tapFeedback();
    const asked: Message = { id: randomId(), role: 'user', text: t('assistantPhotoTurn'), photo: photo.uri };
    setMessages((shown) => [...shown, asked]);
    setNotice(null);
    setSending(true);
    try {
      const answer = await searchByPhoto(token, photo.base64, language);
      setMessages((shown) => [
        ...shown,
        {
          id: randomId(),
          role: 'assistant',
          text: answer.reply,
          products: answer.products.length > 0 ? answer.products : undefined,
        },
      ]);
      setPhotosLeft(answer.photosLeft);
      track('assistant_answered', { request_type: 'photo', product_count: answer.products.length, order_count: 0 });
    } catch (error) {
      setMessages((shown) => shown.filter((message) => message.id !== asked.id));
      if (error instanceof ApiError && error.code === 'ai_daily_limit') {
        setNotice('assistantPhotoLimit');
        setPhotosLeft(0);
      } else if (error instanceof ApiError && error.code === 'ai_bad_photo') {
        setNotice('assistantBadPhoto');
      } else {
        setNotice('assistantBusy');
      }
    } finally {
      setSending(false);
    }
  }

  // The camera or the phone's photos. The web has no camera choice: it opens the file picker.
  function askForPhoto() {
    if (Platform.OS === 'web') {
      sendPhoto('library');
      return;
    }
    Alert.alert(t('assistantPhoto'), undefined, [
      { text: t('assistantTakePhoto'), onPress: () => sendPhoto('camera') },
      { text: t('assistantChoosePhoto'), onPress: () => sendPhoto('library') },
      { text: t('cancel'), style: 'cancel' },
    ]);
  }

  // The answer with the question before it, so Mooda can see what went wrong.
  async function sendReport(message: Message, reason: AnswerReason) {
    if (!token) return;
    const before = messages.slice(0, messages.findIndex((item) => item.id === message.id));
    const question = before.reverse().find((item) => item.role === 'user')?.text ?? '';
    await reportAnswer(token, reason, question, message.text);
    setMessages((shown) => shown.map((item) => (item.id === message.id ? { ...item, reported: true } : item)));
  }

  function startOver() {
    tapFeedback();
    setMessages([]);
    setNotice(null);
  }

  const topBar = (
    <View style={[styles.topBar, { paddingTop: insets.top + 6, borderColor: colors.border }]}>
      <Pressable
        // Home when there is nothing to go back to (the assistant opened from a link).
        onPress={() => (router.canGoBack() ? router.back() : router.replace('/'))}
        hitSlop={8}
        accessibilityRole="button"
        accessibilityLabel={t('goBack')}
        style={styles.topButton}>
        <Ionicons name={isRTL ? 'chevron-forward' : 'chevron-back'} size={26} color={colors.text} />
      </Pressable>
      <View style={styles.titleRow}>
        <Ionicons name="sparkles" size={18} color={colors.tint} />
        <Text numberOfLines={1} style={[styles.title, { color: colors.text }]}>
          {t('assistant')}
        </Text>
      </View>
      {messages.length > 0 && !sending ? (
        <Pressable
          onPress={startOver}
          hitSlop={8}
          accessibilityRole="button"
          accessibilityLabel={t('assistantNewChat')}
          style={styles.topButton}>
          <Ionicons name="create-outline" size={24} color={colors.text} />
        </Pressable>
      ) : (
        <View style={styles.topButton} />
      )}
    </View>
  );

  if (!customer) {
    return (
      <View style={[styles.screen, { backgroundColor: colors.background }]}>
        {topBar}
        <View style={styles.center}>
          <View style={[styles.bigIcon, { backgroundColor: colors.tint }]}>
            <Ionicons name="sparkles" size={30} color="#FFFFFF" />
          </View>
          <Text style={[styles.centerText, { color: colors.text }]}>{t('assistantSignIn')}</Text>
          <Pressable
            onPress={() => router.push('/sign-in')}
            style={[styles.wideButton, { backgroundColor: colors.tint }]}>
            <Text style={styles.wideButtonText}>{t('signIn')}</Text>
          </Pressable>
        </View>
      </View>
    );
  }

  // The phone's saved answer is still being read.
  if (allowed === null) {
    return <View style={[styles.screen, { backgroundColor: colors.background }]}>{topBar}</View>;
  }

  if (!allowed) {
    return (
      <View style={[styles.screen, { backgroundColor: colors.background }]}>
        {topBar}
        <ScrollView contentContainerStyle={[styles.permission, { paddingBottom: insets.bottom + 24 }]}>
          <View style={[styles.bigIcon, { backgroundColor: colors.tint }]}>
            <Ionicons name="sparkles" size={30} color="#FFFFFF" />
          </View>
          <Text accessibilityRole="header" style={[styles.permissionTitle, { color: colors.text }]}>
            {t('aiPermissionTitle')}
          </Text>
          {(['aiPermissionChat', 'aiPermissionPhoto', 'aiPermissionNever'] as const).map((line) => (
            <Text key={line} style={[styles.permissionText, { color: colors.text, textAlign: 'left' }]}>
              {t(line)}
            </Text>
          ))}
          <Pressable
            onPress={() => setAllowed(true)}
            accessibilityRole="button"
            style={[styles.wideButton, { backgroundColor: colors.tint }]}>
            <Text style={styles.wideButtonText}>{t('aiPermissionAllow')}</Text>
          </Pressable>
          <Pressable
            onPress={() => (router.canGoBack() ? router.back() : router.replace('/'))}
            accessibilityRole="button"
            style={[styles.wideButton, styles.outlined, { borderColor: colors.border }]}>
            <Text style={[styles.wideButtonText, { color: colors.text }]}>{t('aiPermissionNotNow')}</Text>
          </Pressable>
          <Pressable onPress={() => openLegalPage('privacy', language)} accessibilityRole="link" hitSlop={8}>
            <Text style={[styles.permissionLink, { color: colors.tint }]}>{t('privacyPolicy')}</Text>
          </Pressable>
        </ScrollView>
      </View>
    );
  }

  const canSend = text.trim() !== '' && !sending && left !== 0;

  return (
    <KeyboardAvoidingView
      style={[styles.screen, { backgroundColor: colors.background }]}
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      {topBar}
      <FlatList
        ref={listRef}
        data={messages}
        keyExtractor={(message) => message.id}
        renderItem={({ item }) => <MessageView message={item} onReport={() => setReporting(item)} />}
        contentContainerStyle={styles.list}
        keyboardShouldPersistTaps="handled"
        keyboardDismissMode="interactive"
        ListHeaderComponent={
          <View style={styles.welcome}>
            <Bubble role="assistant" text={t('assistantHello')} />
            {messages.length === 0 && (
              <View style={styles.ideas}>
                {IDEAS.map((idea) => (
                  <Pressable
                    key={idea}
                    onPress={() => send(t(idea))}
                    disabled={sending || left === 0}
                    style={[styles.idea, { backgroundColor: colors.card, borderColor: colors.border }]}>
                    <Text style={[styles.ideaText, { color: colors.text }]}>{t(idea)}</Text>
                  </Pressable>
                ))}
              </View>
            )}
            <Text style={[styles.note, { color: colors.muted, textAlign: 'left' }]}>{t('assistantNote')}</Text>
          </View>
        }
        ListFooterComponent={
          sending && writing ? (
            <View style={styles.message}>
              <Bubble role="assistant" text={writing} />
            </View>
          ) : sending ? (
            <View style={styles.thinking} accessibilityLabel={t('assistantThinking')}>
              <MarkLoader size={24} />
              <Text style={[styles.thinkingText, { color: colors.muted }]}>{t('assistantThinking')}</Text>
            </View>
          ) : notice ? (
            <Text style={[styles.notice, { color: colors.danger, textAlign: 'left' }]}>{t(notice)}</Text>
          ) : undefined
        }
      />

      <View style={[styles.composer, { paddingBottom: insets.bottom + 8, borderColor: colors.border }]}>
        <View style={styles.inputRow}>
          <Pressable
            onPress={askForPhoto}
            disabled={sending || photosLeft === 0}
            accessibilityRole="button"
            accessibilityLabel={t('assistantPhoto')}
            style={[styles.send, { backgroundColor: colors.card, borderColor: colors.border }, styles.photoButton]}>
            <Ionicons
              name="camera-outline"
              size={22}
              color={sending || photosLeft === 0 ? colors.muted : colors.text}
            />
          </Pressable>
          <TextInput
            value={text}
            onChangeText={setText}
            placeholder={t('assistantPlaceholder')}
            placeholderTextColor={colors.muted}
            multiline
            maxLength={LONGEST_MESSAGE}
            editable={left !== 0}
            style={[
              styles.input,
              { color: colors.text, backgroundColor: colors.card, borderColor: colors.border, textAlign: 'left' },
            ]}
          />
          <Pressable
            onPress={() => send(text)}
            disabled={!canSend}
            accessibilityRole="button"
            accessibilityLabel={t('assistantSend')}
            style={[styles.send, { backgroundColor: canSend ? colors.tint : colors.surface }]}>
            <Ionicons name="arrow-up" size={22} color={canSend ? '#FFFFFF' : colors.muted} />
          </Pressable>
        </View>
        {left !== null && (
          <Text style={[styles.left, { color: left === 0 ? colors.danger : colors.muted }]}>
            {left === 0
              ? t('assistantLimit')
              : t('assistantLeft')
                  .replace('{n}', String(left))
                  .replace('{p}', String(photosLeft ?? 0))}
          </Text>
        )}
      </View>
      {reporting && (
        <ReportSheet
          title="reportAnswer"
          hint="reportAnswerHint"
          reasons={REASONS}
          onSend={(reason) => sendReport(reporting, reason)}
          onClose={() => setReporting(null)}
        />
      )}
    </KeyboardAvoidingView>
  );
}

function MessageView({ message, onReport }: { message: Message; onReport: () => void }) {
  const { colors, t } = useSettings();
  return (
    <View style={styles.message}>
      {message.photo ? (
        // The customer's photo instead of the words sent with it.
        <Image
          source={message.photo}
          accessibilityLabel={message.text}
          contentFit="cover"
          style={[styles.photo, { backgroundColor: colors.surface }]}
        />
      ) : (
        <Bubble role={message.role} text={message.text} />
      )}
      {message.products && (
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.cards}>
          {message.products.map((product) => (
            <ProductCard key={product.id} product={product} width={CARD_WIDTH} />
          ))}
        </ScrollView>
      )}
      {message.orders?.map((order) => <OrderRow key={orderKey(order)} order={order} />)}
      {message.role === 'assistant' && message.text !== '' && (
        <Pressable
          onPress={onReport}
          disabled={message.reported}
          hitSlop={8}
          accessibilityRole="button"
          accessibilityLabel={t(message.reported ? 'reported' : 'reportAnswer')}
          style={styles.report}>
          <Ionicons name={message.reported ? 'flag' : 'flag-outline'} size={14} color={colors.muted} />
          <Text style={[styles.reportText, { color: colors.muted }]}>{t(message.reported ? 'reported' : 'report')}</Text>
        </Pressable>
      )}
    </View>
  );
}

// Whether the text reads right to left (Arabic), by its first letter that has a direction.
function readsRightToLeft(text: string) {
  const first = text.match(/[A-Za-z\u00C0-\u024F\u0590-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFF]/);
  return first !== null && /[\u0590-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFF]/.test(first[0]);
}

function Bubble({ role, text }: { role: Message['role']; text: string }) {
  const { colors, isRTL } = useSettings();
  const mine = role === 'user';
  // A message follows its own language, not the app's: an Arabic answer lines up on the right
  // in the English app too. 'left' is the line's start side (the right side in the Arabic app).
  const rightToLeft = readsRightToLeft(text);
  const textAlign = rightToLeft === isRTL ? 'left' : 'right';
  return (
    <View
      style={[
        styles.bubble,
        mine
          ? [styles.mine, { backgroundColor: colors.tint }]
          : [styles.theirs, { backgroundColor: colors.card, borderColor: colors.border }],
      ]}>
      <Text
        selectable
        style={[
          styles.bubbleText,
          { color: mine ? '#FFFFFF' : colors.text, textAlign, writingDirection: rightToLeft ? 'rtl' : 'ltr' },
        ]}>
        {text}
      </Text>
    </View>
  );
}

function OrderRow({ order }: { order: Order }) {
  const { colors, language, t } = useSettings();
  return (
    <Pressable
      onPress={() => router.push({ pathname: '/order/[id]', params: { id: orderKey(order) } })}
      style={[styles.order, { backgroundColor: colors.card, borderColor: colors.border }]}>
      <View style={styles.orderText}>
        <Text numberOfLines={1} style={[styles.orderStore, { color: colors.text, textAlign: 'left' }]}>
          {order.storeName}
        </Text>
        <Text style={[styles.orderMeta, { color: colors.muted, textAlign: 'left' }]}>
          {order.reference} · {formatOrderDate(order, language)} · {formatPrice(order.total, t('currency'))}
        </Text>
      </View>
      <StatusBadge status={order.status} />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
  },
  topBar: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    paddingHorizontal: 8,
    paddingBottom: 10,
    borderBottomWidth: StyleSheet.hairlineWidth,
  },
  topButton: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 40,
    height: 40,
  },
  titleRow: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
  },
  title: {
    fontSize: 17,
    fontWeight: '700',
  },
  center: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 16,
    padding: 32,
  },
  permission: {
    flexGrow: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 16,
    paddingHorizontal: 24,
    paddingTop: 24,
  },
  permissionTitle: {
    fontSize: 21,
    fontWeight: '700',
    textAlign: 'center',
  },
  permissionText: {
    alignSelf: 'stretch',
    fontSize: 16,
    lineHeight: 23,
  },
  permissionLink: {
    fontSize: 15,
    fontWeight: '600',
  },
  outlined: {
    borderWidth: 1,
  },
  report: {
    flexDirection: 'row',
    alignItems: 'center',
    alignSelf: 'flex-start',
    gap: 5,
  },
  reportText: {
    fontSize: 12,
  },
  bigIcon: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 72,
    height: 72,
    borderRadius: 36,
  },
  centerText: {
    fontSize: 16,
    lineHeight: 23,
    textAlign: 'center',
  },
  wideButton: {
    alignSelf: 'stretch',
    alignItems: 'center',
    justifyContent: 'center',
    height: 54,
    borderRadius: 27,
  },
  wideButtonText: {
    color: '#FFFFFF',
    fontSize: 17,
    fontWeight: '700',
  },
  list: {
    gap: 14,
    padding: 16,
  },
  welcome: {
    gap: 12,
    marginBottom: 2,
  },
  ideas: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 8,
  },
  idea: {
    borderRadius: 18,
    borderWidth: StyleSheet.hairlineWidth,
    paddingHorizontal: 14,
    paddingVertical: 9,
  },
  ideaText: {
    fontSize: 14,
    fontWeight: '600',
  },
  note: {
    fontSize: 12,
    lineHeight: 17,
  },
  message: {
    gap: 10,
  },
  bubble: {
    maxWidth: '85%',
    borderRadius: 20,
    paddingHorizontal: 14,
    paddingVertical: 10,
  },
  mine: {
    alignSelf: 'flex-end',
    borderBottomEndRadius: 6,
  },
  theirs: {
    alignSelf: 'flex-start',
    borderWidth: StyleSheet.hairlineWidth,
    borderBottomStartRadius: 6,
  },
  bubbleText: {
    fontSize: 16,
    lineHeight: 23,
  },
  photo: {
    alignSelf: 'flex-end',
    width: 180,
    height: 180,
    borderRadius: 20,
    borderBottomEndRadius: 6,
  },
  photoButton: {
    borderWidth: StyleSheet.hairlineWidth,
  },
  cards: {
    gap: 10,
  },
  order: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    borderRadius: 18,
    borderWidth: StyleSheet.hairlineWidth,
    padding: 14,
  },
  orderText: {
    flex: 1,
    gap: 2,
  },
  orderStore: {
    fontSize: 15,
    fontWeight: '700',
  },
  orderMeta: {
    fontSize: 13,
  },
  thinking: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
  },
  thinkingText: {
    fontSize: 14,
  },
  notice: {
    fontSize: 14,
    fontWeight: '600',
  },
  composer: {
    gap: 6,
    paddingHorizontal: 12,
    paddingTop: 10,
    borderTopWidth: StyleSheet.hairlineWidth,
  },
  inputRow: {
    flexDirection: 'row',
    alignItems: 'flex-end',
    gap: 8,
  },
  input: {
    flex: 1,
    minHeight: 44,
    maxHeight: 120,
    borderRadius: 22,
    borderWidth: StyleSheet.hairlineWidth,
    paddingHorizontal: 16,
    paddingTop: 11,
    paddingBottom: 11,
    fontSize: 16,
  },
  send: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 44,
    height: 44,
    borderRadius: 22,
  },
  left: {
    fontSize: 12,
    textAlign: 'center',
  },
});
