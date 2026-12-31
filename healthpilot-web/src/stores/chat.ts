import { create } from 'zustand';
import { chatApi, conversationApi } from '../api/services';
import { isCanceled, toApiError } from '../api/client';
import { useSession } from './session';
import type {
  ChatResponse,
  ConversationSummary,
  HistoryMessage,
} from '../types/api';
import { parsePlanPreview, type PlanPreview } from '../utils/planPreview';
import type { ApiError } from '../api/client';
import type { Decision } from '../types/healthManagement';

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  status?: ChatResponse['status'];
  intent?: string | null;
  plan?: PlanPreview;
  decisions?: Decision[];
}
interface ChatState {
  threadId: string | null;
  messages: ChatMessage[];
  pending: boolean;
  error: ApiError | null;
  retryAt: number;
  revision: number;
  conversations: ConversationSummary[];
  conversationTitles: Record<string, string>;
  listLoading: boolean;
  listError: ApiError | null;
  listPage: number;
  listMore: boolean;
  initialized: boolean;
  historyLoading: boolean;
  historyError: ApiError | null;
  beforeId: string | null;
  pendingThread: string | null;
  initialize: () => void;
  loadList: (more?: boolean) => Promise<void>;
  select: (id: string) => Promise<void>;
  older: () => Promise<void>;
  rename: (id: string, title: string) => Promise<void>;
  remove: (id: string) => Promise<void>;
  send: (text: string) => Promise<void>;
  reset: () => void;
}
let active: AbortController | null = null;
let listRevision = 0;
const selectionKey = 'healthpilot.chat.thread';
function remember(id: string | null) {
  try {
    if (id) sessionStorage.setItem(selectionKey, id);
    else sessionStorage.removeItem(selectionKey);
  } catch {
    /* Storage may be disabled. */
  }
}
function previousSelection() {
  try {
    return sessionStorage.getItem(selectionKey);
  } catch {
    return null;
  }
}
function merge<T>(items: T[], key: (item: T) => string) {
  return [...new Map(items.map((item) => [key(item), item])).values()];
}
function summarizeTitle(text: string) {
  return Array.from(text.trim().replace(/\s+/g, ' ')).slice(0, 32).join('');
}
function firstMessageTitle(messages: ChatMessage[]) {
  return summarizeTitle(
    messages.find((message) => message.role === 'user')?.text ?? '',
  );
}
function rememberTitle(
  titles: Record<string, string>,
  id: string,
  title: string,
) {
  return title ? { ...titles, [id]: title } : titles;
}
function forgetTitle(titles: Record<string, string>, id: string) {
  const next = { ...titles };
  delete next[id];
  return next;
}
function planIntent(intent: string | null) {
  return intent === 'GENERATE_PLAN' || intent === 'ADJUST_PLAN';
}
function historyMessage(message: HistoryMessage): ChatMessage {
  const assistant = message.role === 'ASSISTANT';
  const plan =
    assistant &&
    message.responseStatus === 'READY' &&
    planIntent(message.intent)
      ? parsePlanPreview(message.responsePayload)
      : undefined;
  return {
    id: message.id,
    role: assistant ? 'assistant' : 'user',
    text: message.content || '暂无消息正文。',
    ...(assistant
      ? {
          status: message.responseStatus ?? undefined,
          intent: message.intent,
          plan,
          decisions:
            message.responseStatus === 'READY'
              ? message.decisions
              : message.responseStatus === 'WAITING_APPROVAL'
                ? message.decisions?.filter(
                    (item) => item.decisionType === 'MEMORY_CHANGE',
                  )
                : undefined,
        }
      : {}),
  };
}
export const useChat = create<ChatState>((set, get) => ({
  threadId: null,
  messages: [],
  pending: false,
  error: null,
  retryAt: 0,
  revision: 0,
  conversations: [],
  conversationTitles: {},
  initialized: false,
  listLoading: false,
  listError: null,
  listPage: 0,
  listMore: false,
  historyLoading: false,
  historyError: null,
  beforeId: null,
  pendingThread: null,
  initialize: () => {
    if (get().initialized || !useSession.getState().tokens) return;
    set({ initialized: true });
    void get().loadList();
    const id = previousSelection();
    if (!get().threadId && id) void get().select(id);
  },
  loadList: async (more = false) => {
    if (
      !useSession.getState().tokens ||
      (more && (get().listLoading || !get().listMore))
    )
      return;
    const generation = useSession.getState().generation;
    const revision = ++listRevision;
    const current = () =>
      generation === useSession.getState().generation &&
      revision === listRevision;
    const page = more ? get().listPage + 1 : 0;
    set({ listLoading: true, listError: null });
    try {
      const result = await conversationApi.list(page);
      if (!current()) return;
      const conversations = merge(
        [...(more ? get().conversations : []), ...result.conversations],
        (item) => item.threadId,
      );
      conversations.sort((a, b) =>
        (b.lastMessageAt ?? b.createdAt).localeCompare(
          a.lastMessageAt ?? a.createdAt,
        ),
      );
      set({ conversations, listPage: result.page, listMore: result.hasNext });
    } catch (error) {
      if (current() && !isCanceled(error))
        set({ listError: toApiError(error) });
    } finally {
      if (current()) set({ listLoading: false });
    }
  },
  select: async (id) => {
    if (get().pending && get().pendingThread === id) return;
    const revision = get().revision + 1;
    const generation = useSession.getState().generation;
    const current = () =>
      get().revision === revision &&
      generation === useSession.getState().generation;
    remember(id);
    set({
      threadId: id,
      messages: [],
      revision,
      historyLoading: true,
      historyError: null,
      error: null,
      beforeId: null,
    });
    try {
      const [detail, result] = await Promise.all([
        conversationApi.detail(id),
        conversationApi.messages(id),
      ]);
      if (!current()) return;
      if (
        detail.threadId !== id ||
        detail.status !== 'ACTIVE' ||
        result.threadId !== id
      )
        throw new Error('Invalid conversation');
      const messages = merge(
        result.messages.map(historyMessage),
        (item) => item.id,
      );
      set((state) => ({
        messages,
        beforeId: result.hasNext ? result.nextBeforeId : null,
        conversationTitles: !result.hasNext
          ? rememberTitle(
              state.conversationTitles,
              id,
              firstMessageTitle(messages),
            )
          : state.conversationTitles,
      }));
    } catch (error) {
      if (!current() || isCanceled(error)) return;
      const problem = toApiError(error);
      if ([403, 404].includes(problem.status)) {
        remember(null);
        set({
          threadId: null,
          conversationTitles: forgetTitle(get().conversationTitles, id),
          conversations: get().conversations.filter(
            (item) => item.threadId !== id,
          ),
        });
      }
      set({ historyError: problem });
    } finally {
      if (current()) set({ historyLoading: false });
    }
  },
  older: async () => {
    const { threadId, beforeId, revision, historyLoading, pending } = get();
    if (!threadId || !beforeId || historyLoading || pending) return;
    const generation = useSession.getState().generation;
    const current = () =>
      revision === get().revision &&
      generation === useSession.getState().generation;
    set({ historyLoading: true, historyError: null });
    try {
      const result = await conversationApi.messages(threadId, beforeId);
      if (!current()) return;
      if (result.threadId !== threadId) throw new Error('Invalid conversation');
      const messages = merge(
        [...result.messages.map(historyMessage), ...get().messages],
        (item) => item.id,
      );
      set((state) => ({
        messages,
        beforeId:
          result.hasNext && result.nextBeforeId !== beforeId
            ? result.nextBeforeId
            : null,
        conversationTitles: !result.hasNext
          ? rememberTitle(
              state.conversationTitles,
              threadId,
              firstMessageTitle(messages),
            )
          : state.conversationTitles,
      }));
    } catch (error) {
      if (current() && !isCanceled(error)) {
        const problem = toApiError(error);
        if ([403, 404].includes(problem.status)) {
          remember(null);
          set({
            threadId: null,
            messages: [],
            beforeId: null,
            conversationTitles: forgetTitle(get().conversationTitles, threadId),
            conversations: get().conversations.filter(
              (item) => item.threadId !== threadId,
            ),
          });
        }
        set({ historyError: problem });
      }
    } finally {
      if (current()) set({ historyLoading: false });
    }
  },
  rename: async (id, title) => {
    const generation = useSession.getState().generation;
    try {
      const detail = await conversationApi.rename(id, title);
      if (generation !== useSession.getState().generation) return;
      set({
        conversations: get().conversations.map((item) =>
          item.threadId === id ? { ...item, title: detail.title } : item,
        ),
      });
      await get().loadList();
    } catch (error) {
      if (generation === useSession.getState().generation && !isCanceled(error))
        set({ listError: toApiError(error) });
    }
  },
  remove: async (id) => {
    const generation = useSession.getState().generation;
    try {
      await conversationApi.remove(id);
      if (generation !== useSession.getState().generation) return;
      if (get().threadId === id) get().reset();
      set({
        conversationTitles: forgetTitle(get().conversationTitles, id),
        conversations: get().conversations.filter(
          (item) => item.threadId !== id,
        ),
      });
      await get().loadList();
    } catch (error) {
      if (generation === useSession.getState().generation && !isCanceled(error))
        set({ listError: toApiError(error) });
    }
  },
  reset: () => {
    remember(null);
    active?.abort();
    active = null;
    set((s) => ({
      threadId: null,
      messages: [],
      pending: false,
      error: null,
      retryAt: 0,
      revision: s.revision + 1,
      pendingThread: null,
      historyLoading: false,
      historyError: null,
      beforeId: null,
    }));
  },
  send: async (rawText) => {
    const text = rawText.trim();
    if (
      !text ||
      text.length > 12000 ||
      get().pending ||
      get().historyLoading ||
      (get().threadId && !get().messages.length && get().historyError) ||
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
      pendingThread: threadId,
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
      if (generation !== useSession.getState().generation) return;
      if (!threadId) {
        set((state) => ({
          conversationTitles: rememberTitle(
            state.conversationTitles,
            response.threadId,
            summarizeTitle(text),
          ),
        }));
      }
      if (get().initialized) void get().loadList();
      if (!current()) return;
      if (
        !['READY', 'REVIEW', 'REJECT', 'WAITING_APPROVAL'].includes(
          response.status,
        )
      )
        throw new Error('Invalid chat status');
      // Non-READY never renders business data or memory candidates, even if a server misbehaves.
      const generating =
        response.status === 'READY' && planIntent(response.intent);
      const plan = generating ? parsePlanPreview(response.data) : undefined;
      const body =
        response.status === 'READY' &&
        !generating &&
        typeof response.data === 'string'
          ? response.data
          : '';
      const hints =
        response.messages?.filter((m) => m && m !== body).join('\n\n') || '';
      const decision =
        response.status === 'READY' ||
        (response.status === 'WAITING_APPROVAL' &&
          response.decision?.decisionType === 'MEMORY_CHANGE')
          ? response.decision
          : null;
      const fallback =
        response.status === 'REVIEW'
          ? '本次请求暂未通过安全检查，请稍后再试或调整问题。'
          : response.status === 'REJECT'
            ? '这个请求暂时无法提供帮助。你可以换一个健康管理问题。'
            : response.status === 'WAITING_APPROVAL'
              ? '此会话正在等待人工审批。'
              : '已收到响应。相关业务操作仍需通过对应页面完成。';
      remember(response.threadId);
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
            ...(decision ? { decisions: [decision] } : {}),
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
      if (active === controller) {
        active = null;
        set({ pending: false, pendingThread: null });
      }
    }
  },
}));
useSession.subscribe((next, prev) => {
  if (next.generation === prev.generation) return;
  const saved = !prev.tokens && next.tokens ? previousSelection() : null;
  ++listRevision;
  useChat.getState().reset();
  useChat.setState({
    conversations: [],
    conversationTitles: {},
    initialized: false,
    listLoading: false,
    listError: null,
    listMore: false,
    listPage: 0,
  });
  if (saved) remember(saved);
});
