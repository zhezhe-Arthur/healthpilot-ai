import { create } from 'zustand';
import { chatApi } from '../api/services';
import { isCanceled, toApiError } from '../api/client';
import { useSession } from './session';
import type { ChatResponse } from '../types/api';
import { parsePlanPreview, type PlanPreview } from '../utils/planPreview';
import type { ApiError } from '../api/client';

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  status?: ChatResponse['status'];
  intent?: string | null;
  plan?: PlanPreview;
}
interface ChatState {
  threadId: string | null;
  messages: ChatMessage[];
  pending: boolean;
  error: ApiError | null;
  retryAt: number;
  revision: number;
  send: (text: string) => Promise<void>;
  reset: () => void;
}
let active: AbortController | null = null;
export const useChat = create<ChatState>((set, get) => ({
  threadId: null,
  messages: [],
  pending: false,
  error: null,
  retryAt: 0,
  revision: 0,
  reset: () => {
    active?.abort();
    active = null;
    set((s) => ({
      threadId: null,
      messages: [],
      pending: false,
      error: null,
      retryAt: 0,
      revision: s.revision + 1,
    }));
  },
  send: async (rawText) => {
    const text = rawText.trim();
    if (
      !text ||
      text.length > 12000 ||
      get().pending ||
      Date.now() < get().retryAt ||
      !useSession.getState().tokens
    )
      return;
    const revision = get().revision;
    const generation = useSession.getState().generation;
    const current = () =>
      get().revision === revision &&
      useSession.getState().generation === generation;
    const controller = new AbortController();
    active = controller;
    const threadId = get().threadId;
    set((s) => ({
      pending: true,
      error: null,
      messages: [
        ...s.messages,
        { id: crypto.randomUUID(), role: 'user', text },
      ],
    }));
    try {
      const response = await chatApi(
        { message: text, threadId },
        controller.signal,
      );
      if (!current()) return;
      if (!['READY', 'REVIEW', 'REJECT'].includes(response.status))
        throw new Error('Invalid chat status');
      // Non-READY never renders business data or memory candidates, even if a server misbehaves.
      const generating =
        response.status === 'READY' && response.intent === 'GENERATE_PLAN';
      const plan = generating ? parsePlanPreview(response.data) : undefined;
      const body =
        response.status === 'READY' &&
        !generating &&
        typeof response.data === 'string'
          ? response.data
          : '';
      const hints =
        response.messages?.filter((m) => m && m !== body).join('\n\n') || '';
      const fallback =
        response.status === 'REVIEW'
          ? '本次请求暂未通过安全检查，请稍后再试或调整问题。'
          : response.status === 'REJECT'
            ? '这个请求暂时无法提供帮助。你可以换一个健康管理问题。'
            : '已收到响应。相关业务操作仍需通过对应页面完成。';
      set((s) => ({
        threadId: response.threadId,
        messages: [
          ...s.messages,
          {
            id: crypto.randomUUID(),
            role: 'assistant',
            text: generating
              ? plan
                ? hints
                : '候选计划内容不完整，请重新生成。'
              : [body, hints].filter(Boolean).join('\n\n') || fallback,
            plan,
            status: response.status,
            intent: response.intent,
          },
        ],
      }));
    } catch (error) {
      if (!current() || isCanceled(error)) return;
      const problem = toApiError(error);
      set({
        error: problem,
        retryAt: problem.retryAfter
          ? Date.now() + problem.retryAfter * 1000
          : 0,
      });
    } finally {
      if (current()) set({ pending: false });
      if (active === controller) active = null;
    }
  },
}));
useSession.subscribe((next, prev) => {
  if (next.generation !== prev.generation) useChat.getState().reset();
});
