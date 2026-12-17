import { fetch as streamingFetch } from 'expo/fetch';
import { useEffect, useState } from 'react';

import { API_URL, ApiError, apiGet, apiSend } from '@/data/api-client';
import { toOrder, type ApiOrder } from '@/data/orders-api';
import { toDetails, type ApiDetails } from '@/data/products-api';
import type { ProductCardItem } from '@/data/types';
import type { Language } from '@/i18n/strings';
import type { Order } from '@/orders/orders-context';

// The shopping assistant on the Mooda API (backend/ai.py and ai_chat.py): Claude finds products
// from the customer's own words and answers about their orders. It only reads; each message
// uses one of the customer's AI messages for the day.

// One turn of the conversation as the API wants it. `productIds` are the cards shown under an
// answer, so "the second one" can be found again.
export type ChatTurn = { role: 'user' | 'assistant'; text: string; productIds?: string[] };

export type AssistantAnswer = {
  reply: string;
  products: ProductCardItem[];
  orders: Order[];
  // The customer's AI messages left today.
  messagesLeft: number;
};

// The photo search's answer: what Claude saw, and the products most like it.
export type PhotoAnswer = {
  reply: string;
  products: ProductCardItem[];
  // The customer's photo searches left today.
  photosLeft: number;
};

// What is left of the customer's AI allowance today; null when the API can't say.
export type LeftToday = { messages: number | null; photos: number | null };

type ApiStatus = { available: boolean; messagesLeft: number | null; photosLeft: number | null };
type ApiAnswer = { reply: string; products: ApiDetails[]; orders: ApiOrder[]; messagesLeft: number };
type ApiPhotoAnswer = { reply: string; products: ApiDetails[]; photosLeft: number };

// An answer can take several searches; the API itself gives up after about a minute.
const ANSWER_TIMEOUT = 90000;
// The API reads at most this many recent turns; older ones are not sent.
const TURNS_SENT = 20;
// The API's longest message.
const LONGEST_TEXT = 2000;

// Whether the assistant is switched on, asked once while the app is open. A failed answer is
// asked again next time, so a moment offline doesn't hide the button until the app restarts.
let switchedOn: Promise<boolean> | null = null;

export function isAssistantOn(): Promise<boolean> {
  switchedOn ??= apiGet<ApiStatus>('/api/customer/ai')
    .then((status) => status.available === true)
    .catch(() => {
      switchedOn = null;
      return false;
    });
  return switchedOn;
}

// For the button on Home and Search: false until the API says the assistant is on.
export function useAssistantOn(): boolean {
  const [on, setOn] = useState(false);
  useEffect(() => {
    let current = true;
    isAssistantOn().then((value) => {
      if (current) setOn(value);
    });
    return () => {
      current = false;
    };
  }, []);
  return on;
}

// The signed-in customer's AI messages and photo searches left today.
export async function fetchLeftToday(token: string): Promise<LeftToday> {
  const status = await apiGet<ApiStatus>('/api/customer/ai', {}, token);
  return status.available
    ? { messages: status.messagesLeft, photos: status.photosLeft }
    : { messages: null, photos: null };
}

function toCard(details: ApiDetails): ProductCardItem {
  const { store, ...product } = toDetails(details);
  return { ...product, storeName: store.name };
}

// Products like the one in the photo (a JPEG in base64). Throws ApiError: code 'ai_daily_limit'
// when today's photos are used up, 'ai_bad_photo' for a file the API can't read,
// 'ai_unavailable' when the assistant is off or busy.
export async function searchByPhoto(token: string, image: string, language: Language): Promise<PhotoAnswer> {
  const answer = (await apiSend<ApiPhotoAnswer>('/api/customer/ai/photo', {
    method: 'POST',
    body: { image, language },
    token,
    timeout: ANSWER_TIMEOUT,
  })) as ApiPhotoAnswer;
  return { reply: answer.reply, products: answer.products.map(toCard), photosLeft: answer.photosLeft };
}

// The assistant's answer to the last turn (the customer's). Throws ApiError: code
// 'ai_daily_limit' when today's messages are used up, 'ai_unavailable' when it is off or busy.
export async function askAssistant(token: string, turns: ChatTurn[], language: Language): Promise<AssistantAnswer> {
  const messages = turns.slice(-TURNS_SENT).map((turn) => ({
    role: turn.role,
    text: turn.text.slice(0, LONGEST_TEXT),
    productIds: (turn.productIds ?? []).slice(0, 6),
  }));
  const answer = (await apiSend<ApiAnswer>('/api/customer/ai/chat', {
    method: 'POST',
    body: { messages, language },
    token,
    timeout: ANSWER_TIMEOUT,
  })) as ApiAnswer;
  return {
    reply: answer.reply,
    products: answer.products.map(toCard),
    orders: answer.orders.map(toOrder),
    messagesLeft: answer.messagesLeft,
  };
}

type StreamEvent =
  | { type: 'delta'; text: string }
  | { type: 'reset' }
  | ({ type: 'done' } & ApiAnswer)
  | { type: 'error'; code?: string; message?: string };

// Like askAssistant, but the answer comes while Claude writes it: `onText` gets the reply so
// far each time more arrives ('' to start again), then the whole answer is returned
// (backend/ai_chat.py /chat/stream). On an API without it, askAssistant is used instead.
export async function askAssistantStreaming(
  token: string,
  turns: ChatTurn[],
  language: Language,
  onText: (text: string) => void,
): Promise<AssistantAnswer> {
  const messages = turns.slice(-TURNS_SENT).map((turn) => ({
    role: turn.role,
    text: turn.text.slice(0, LONGEST_TEXT),
    productIds: (turn.productIds ?? []).slice(0, 6),
  }));
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), ANSWER_TIMEOUT);
  try {
    let response;
    try {
      // expo/fetch, because React Native's own fetch can't read an answer while it arrives.
      response = await streamingFetch(`${API_URL}/api/customer/ai/chat/stream`, {
        method: 'POST',
        headers: {
          Accept: 'text/event-stream',
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ messages, language }),
        signal: controller.signal,
      });
    } catch {
      throw new ApiError(0, 'No answer from the server.');
    }
    // An API from before streaming gets the whole answer at once, as before; a sign-in that
    // ended is handled there too (the app signs out).
    if (response.status === 404 || response.status === 405 || response.status === 401) {
      return askAssistant(token, turns, language);
    }
    if (!response.ok) {
      const body = await response.json().catch(() => null);
      const detail = body?.detail;
      if (detail && typeof detail === 'object' && typeof detail.code === 'string') {
        throw new ApiError(response.status, String(detail.message ?? detail.code), detail.code, detail);
      }
      throw new ApiError(response.status, typeof detail === 'string' ? detail : `Request failed (${response.status}).`);
    }

    let shown = '';
    const result: { answer: AssistantAnswer | null } = { answer: null };
    let waiting = '';
    // Each event is a "data: {json}" line and an empty line.
    const take = (text: string) => {
      waiting += text;
      let end = waiting.indexOf('\n\n');
      while (end !== -1) {
        const data = waiting
          .slice(0, end)
          .split('\n')
          .filter((line) => line.startsWith('data: '))
          .map((line) => line.slice(6))
          .join('\n');
        waiting = waiting.slice(end + 2);
        end = waiting.indexOf('\n\n');
        if (!data) continue;
        const event = JSON.parse(data) as StreamEvent;
        if (event.type === 'delta') {
          shown += event.text;
          onText(shown);
        } else if (event.type === 'reset') {
          shown = '';
          onText('');
        } else if (event.type === 'done') {
          result.answer = {
            reply: event.reply,
            products: event.products.map(toCard),
            orders: event.orders.map(toOrder),
            messagesLeft: event.messagesLeft,
          };
        } else if (event.type === 'error') {
          throw new ApiError(503, event.message ?? 'The assistant is busy.', event.code ?? 'ai_unavailable');
        }
      }
    };

    try {
      const reader = response.body?.getReader();
      if (reader) {
        const decoder = new TextDecoder();
        for (;;) {
          const { done, value } = await reader.read();
          if (done) break;
          take(decoder.decode(value, { stream: true }));
        }
        take(decoder.decode());
      } else {
        take(await response.text());
      }
    } catch (error) {
      if (error instanceof ApiError) throw error;
      throw new ApiError(0, 'The answer stopped coming.');
    }
    if (!result.answer) throw new ApiError(0, 'The answer stopped coming.');
    return result.answer;
  } finally {
    clearTimeout(timer);
  }
}
