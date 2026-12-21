import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { transport } from '../api/client';
import { useChat } from '../stores/chat';
import { useSession } from '../stores/session';
import ChatPage from '../pages/ChatPage';
import { deferred, fail, login, reply } from './helpers';
import type { ConversationSummary, HistoryMessage } from '../types/api';

const a = 'a1234567-1234-4123-8123-123456789abc';
const b = 'b1234567-1234-4123-8123-123456789abc';
const path = '/v1/agent/conversations';
const summary = (threadId: string, title: string): ConversationSummary => ({
  threadId,
  title,
  createdAt: '2026-12-17T10:00:00',
  lastMessageAt: '2026-12-17T10:00:00',
});
const message = (
  id: string,
  content: string,
  extra: Partial<HistoryMessage> = {},
): HistoryMessage => ({
  id,
  content,
  role: 'ASSISTANT',
  intent: 'HEALTH_CHAT',
  responseStatus: 'READY',
  responsePayload: null,
  createdAt: '2026-12-17T10:00:00',
  ...extra,
});
const plan = {
  weekStartDate: '2026-12-21',
  items: [
    {
      category: 'BODY',
      title: '散步',
      description: '轻松活动',
      scheduledWeekdays: '1,2,3,4,5,6,7',
      targetQuantity: 10,
      targetUnit: '分钟',
      sortOrder: 0,
    },
  ],
};

it('shows server-derived history titles on entry without loading individual conversations', async () => {
  login();
  const adapter = vi.fn(async (config) => {
    expect(config.url).toBe(path);
    return reply(config, {
      conversations: [summary(a, '改善睡眠习惯'), summary(b, '制定运动计划')],
      page: 0,
      size: 20,
      hasNext: false,
    });
  });
  transport.defaults.adapter = adapter;
  render(<ChatPage />);
  await screen.findByRole('button', { name: '改善睡眠习惯' });
  expect(screen.getByRole('button', { name: '制定运动计划' })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '新会话' })).toBeNull();
  expect(useChat.getState().threadId).toBeNull();
  expect(adapter).toHaveBeenCalledTimes(1);
});

it('loads list and restores stored selection with exact string cursor and read-only plan', async () => {
  login();
  sessionStorage.setItem('healthpilot.chat.thread', a);
  const cursor = '90071992547409931';
  const adapter = vi.fn(async (config) => {
    if (config.url === path)
      return reply(config, {
        conversations: [summary(a, '我的计划')],
        page: 0,
        size: 20,
        hasNext: false,
      });
    if (config.url === path + '/' + a)
      return reply(config, { ...summary(a, '我的计划'), status: 'ACTIVE' });
    if (config.params.beforeId) {
      expect(config.params.beforeId).toBe(cursor);
      return reply(config, {
        threadId: a,
        messages: [
          message('90071992547409930', '更早内容', { role: 'USER' }),
          message(cursor, '重复记录'),
        ],
        hasNext: false,
        nextBeforeId: null,
      });
    }
    return reply(config, {
      threadId: a,
      messages: [
        message(cursor, '**计划已生成**', {
          intent: 'ADJUST_PLAN',
          responsePayload: plan,
        }),
        message('90071992547409932', '需要复核', {
          responseStatus: 'REVIEW',
          responsePayload: plan,
        }),
      ],
      hasNext: true,
      nextBeforeId: cursor,
    });
  });
  transport.defaults.adapter = adapter;
  render(<ChatPage />);
  await screen.findByLabelText('候选健康计划');
  expect(screen.getAllByLabelText('候选健康计划')).toHaveLength(1);
  expect(screen.getByText('轻松活动')).toBeInTheDocument();
  fireEvent.click(screen.getByText('加载更早消息'));
  await screen.findByText('更早内容');
  expect(useChat.getState().messages.map((m) => m.id)).toEqual([
    '90071992547409930',
    cursor,
    '90071992547409932',
  ]);
  expect(screen.queryByText('重复记录')).toBeNull();
  expect(
    adapter.mock.calls.every(([c]) => !c.method || c.method === 'get'),
  ).toBe(true);
});

it('ignores delayed history when switching and clears private state on account change', async () => {
  login();
  const gate = deferred<void>();
  transport.defaults.adapter = async (config) => {
    const id = config.url?.includes(a) ? a : b;
    if (!config.url?.endsWith('/messages'))
      return reply(config, { ...summary(id, id), status: 'ACTIVE' });
    if (id === a) await gate.promise;
    return reply(config, {
      threadId: id,
      messages: [message('1', id)],
      hasNext: false,
      nextBeforeId: null,
    });
  };
  const old = useChat.getState().select(a);
  await useChat.getState().select(b);
  gate.resolve();
  await old;
  expect(useChat.getState().messages[0]?.text).toBe(b);
  login('another@example.invalid');
  expect(useChat.getState().messages).toEqual([]);
  expect(useChat.getState().threadId).toBeNull();
  expect(sessionStorage.getItem('healthpilot.chat.thread')).toBeNull();
});

it('paginates summaries, renames and deletes, clearing selection on deletion', async () => {
  login();
  let titles = [summary(a, '甲'), summary(b, '乙')];
  transport.defaults.adapter = async (config) => {
    if (config.method === 'patch') {
      titles = titles.map((item) =>
        item.threadId === a
          ? { ...item, title: JSON.parse(config.data).title }
          : item,
      );
      return reply(config, { ...titles[0], status: 'ACTIVE' });
    }
    if (config.method === 'delete') {
      titles = titles.filter((item) => item.threadId !== a);
      return reply(config, null);
    }
    if (config.url === path)
      return reply(config, {
        conversations: titles.slice(config.params.page, config.params.page + 1),
        page: config.params.page,
        size: 20,
        hasNext: titles.length > config.params.page + 1,
      });
    if (config.url?.endsWith('/messages'))
      return reply(config, {
        threadId: a,
        messages: [],
        hasNext: false,
        nextBeforeId: null,
      });
    return reply(config, { ...titles[0], status: 'ACTIVE' });
  };
  render(<ChatPage />);
  await screen.findByText('甲');
  fireEvent.click(screen.getByText('加载更多会话'));
  await screen.findByText('乙');
  fireEvent.click(screen.getByText('甲'));
  await waitFor(() => expect(useChat.getState().historyLoading).toBe(false));
  fireEvent.click(screen.getByRole('button', { name: '重命名 甲' }));
  fireEvent.change(await screen.findByLabelText('会话标题'), {
    target: { value: '新标题' },
  });
  fireEvent.click(screen.getByRole('button', { name: '保存标题' }));
  await screen.findByText('新标题');
  fireEvent.click(screen.getByRole('button', { name: '删除 新标题' }));
  expect(await screen.findByText(/确定删除吗/)).toBeInTheDocument();
  fireEvent.click(await screen.findByRole('button', { name: /^删\s*除$/ }));
  await waitFor(() => expect(useChat.getState().threadId).toBeNull());
  expect(screen.queryByText('新标题')).toBeNull();
});

it('rejects deleted or inaccessible selection without displaying history and does not retry chat', async () => {
  login();
  transport.defaults.adapter = async (config) => {
    throw fail(config, 404);
  };
  await useChat.getState().select(a);
  expect(useChat.getState().threadId).toBeNull();
  expect(useChat.getState().messages).toEqual([]);
  expect(useChat.getState().historyError?.status).toBe(404);
});

it('switches while send is pending and refreshes list without appending late answer to other thread', async () => {
  login();
  const gate = deferred<void>();
  transport.defaults.adapter = async (config) => {
    if (config.url === '/v1/agent/chat') {
      await gate.promise;
      return reply(config, {
        threadId: a,
        status: 'READY',
        intent: 'HEALTH_CHAT',
        data: '迟到回复',
        messages: [],
      });
    }
    if (config.url === path)
      return reply(config, {
        conversations: [summary(a, '甲'), summary(b, '乙')],
        page: 0,
        size: 20,
        hasNext: false,
      });
    if (config.url?.endsWith('/messages'))
      return reply(config, {
        threadId: b,
        messages: [message('9', '乙消息')],
        hasNext: false,
        nextBeforeId: null,
      });
    return reply(config, { ...summary(b, '乙'), status: 'ACTIVE' });
  };
  useChat.getState().initialize();
  const sending = useChat.getState().send('甲消息');
  await useChat.getState().select(b);
  gate.resolve();
  await sending;
  expect(useChat.getState().messages.map((m) => m.text)).toEqual(['乙消息']);
  expect(useChat.getState().pending).toBe(false);
  useSession.getState().clear();
  expect(useChat.getState().conversations).toEqual([]);
});

it('keeps learned default titles when switching, refreshing the list and starting a new chat', async () => {
  login();
  let titleA = '新会话';
  transport.defaults.adapter = async (config) => {
    if (config.url === path)
      return reply(config, {
        conversations: [summary(a, titleA), summary(b, '新会话')],
        page: 0,
        size: 20,
        hasNext: false,
      });
    const id = config.url?.includes(a) ? a : b;
    if (config.url?.endsWith('/messages'))
      return reply(config, {
        threadId: id,
        messages: [
          message('1', id === a ? '改善睡眠习惯' : '制定运动计划', {
            role: 'USER',
          }),
        ],
        hasNext: false,
        nextBeforeId: null,
      });
    return reply(config, {
      ...summary(id, id === a ? titleA : '新会话'),
      status: 'ACTIVE',
    });
  };
  render(<ChatPage />);
  const initial = await screen.findAllByRole('button', { name: '新会话' });
  fireEvent.click(initial[0]!);
  await screen.findByRole('button', { name: '改善睡眠习惯' });
  fireEvent.click(screen.getByRole('button', { name: '新会话' }));
  await screen.findByRole('button', { name: '制定运动计划' });
  expect(
    screen.getByRole('button', { name: '改善睡眠习惯' }),
  ).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '刷新' }));
  await waitFor(() => expect(useChat.getState().listLoading).toBe(false));
  expect(
    screen.getByRole('button', { name: '改善睡眠习惯' }),
  ).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '新建对话' }));
  expect(
    screen.getByRole('button', { name: '制定运动计划' }),
  ).toBeInTheDocument();
  titleA = '私人自定义标题';
  fireEvent.click(screen.getByRole('button', { name: '刷新' }));
  await screen.findByRole('button', { name: '私人自定义标题' });
  expect(screen.queryByRole('button', { name: '改善睡眠习惯' })).toBeNull();
  useSession.getState().clear();
  expect(useChat.getState().conversationTitles).toEqual({});
});
