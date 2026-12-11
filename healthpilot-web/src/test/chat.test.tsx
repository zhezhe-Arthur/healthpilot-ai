import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { AxiosError } from 'axios';
import { useChat } from '../stores/chat';
import { transport } from '../api/client';
import ChatPage from '../pages/ChatPage';
import { SafeMarkdown } from '../components/SafeMarkdown';
import { deferred, fail, login, reply } from './helpers';
import type { ChatResponse } from '../types/api';
const thread = 'a1234567-1234-4123-8123-123456789abc';
const answer: ChatResponse = {
  status: 'READY',
  threadId: thread,
  intent: 'HEALTH_CHAT',
  data: '保持适合自己的节奏。',
  messages: [],
  memoryCandidates: [],
  adjustmentTarget: null,
};

describe('chat state and UI', () => {
  it('shows a genuine empty conversation and shortcuts populate the composer', () => {
    render(<ChatPage />);
    expect(screen.getByText('今天，想聊点什么？')).toBeInTheDocument();
    fireEvent.click(screen.getByText('找回好的睡眠节奏'));
    expect(screen.getByLabelText('向健康助手提问')).toHaveValue(
      '我想改善作息，可以从哪些小习惯开始？',
    );
    expect(useChat.getState().messages).toHaveLength(0);
  });
  it('creates a new chat and continues with the exact returned threadId', async () => {
    login();
    const bodies: unknown[] = [];
    transport.defaults.adapter = async (config) => {
      bodies.push(JSON.parse(config.data as string));
      return reply(config, answer);
    };
    await useChat.getState().send('第一轮');
    await useChat.getState().send('继续');
    expect(bodies).toEqual([
      { message: '第一轮', threadId: null },
      { message: '继续', threadId: thread },
    ]);
    expect(useChat.getState().messages).toHaveLength(4);
  });
  it('deduplicates concurrent send attempts and disables the send/new-session UI', async () => {
    login();
    const gate = deferred<void>();
    const adapter = vi.fn(async (config) => {
      await gate.promise;
      return reply(config, answer);
    });
    transport.defaults.adapter = adapter;
    render(<ChatPage />);
    fireEvent.change(screen.getByLabelText('向健康助手提问'), {
      target: { value: '你好' },
    });
    fireEvent.click(screen.getByRole('button', { name: '发送消息' }));
    await useChat.getState().send('重复消息');
    expect(adapter).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('button', { name: '新建对话' })).toBeDisabled();
    expect(screen.getByRole('button', { name: '发送消息' })).toBeDisabled();
    await act(async () => {
      gate.resolve();
    });
    await screen.findByText(answer.data as string);
  });
  it('new session clears old messages and sends null on the next request', async () => {
    login();
    const bodies: unknown[] = [];
    transport.defaults.adapter = async (config) => {
      bodies.push(JSON.parse(config.data as string));
      return reply(config, answer);
    };
    await useChat.getState().send('第一轮');
    useChat.getState().reset();
    expect(useChat.getState().messages).toEqual([]);
    await useChat.getState().send('重新开始');
    expect(bodies[1]).toEqual({ message: '重新开始', threadId: null });
  });
  it.each(['REVIEW', 'REJECT'] as const)(
    '%s never exposes server business data or memory candidates',
    async (status) => {
      login();
      transport.defaults.adapter = async (config) =>
        reply(config, {
          ...answer,
          status,
          data: 'SECRET-BUSINESS',
          memoryCandidates: [{ value: 'SECRET-MEMORY' }],
          messages: ['请调整问题'],
        });
      await useChat.getState().send('问题');
      render(<ChatPage />);
      expect(screen.getByText('请调整问题')).toBeInTheDocument();
      expect(screen.queryByText(/SECRET/)).not.toBeInTheDocument();
      expect(useChat.getState().threadId).toBe(thread);
    },
  );
  it('READY structured output is not automatically persisted or rendered as arbitrary HTML', async () => {
    login();
    const adapter = vi.fn(async (config) =>
      reply(config, { ...answer, data: { html: '<script>bad()</script>' } }),
    );
    transport.defaults.adapter = adapter;
    await useChat.getState().send('问题');
    expect(adapter).toHaveBeenCalledTimes(1);
    expect(useChat.getState().messages[1]?.text).toContain('相关业务操作');
  });
  it('429 displays Retry-After and prevents sends during the cooldown', async () => {
    login();
    const adapter = vi.fn(async (config) => {
      throw fail(config, 429, { 'retry-after': '30' });
    });
    transport.defaults.adapter = adapter;
    await useChat.getState().send('你好');
    await useChat.getState().send('再次');
    render(<ChatPage />);
    expect(adapter).toHaveBeenCalledTimes(1);
    expect(screen.getByText('请在约 30 秒后重试。')).toBeInTheDocument();
    expect(useChat.getState().pending).toBe(false);
  });
  it.each([403, 502, 503])(
    'HTTP %i stays a visible error without fabricating an assistant reply',
    async (status) => {
      login();
      transport.defaults.adapter = async (config) => {
        throw fail(config, status);
      };
      await useChat.getState().send('你好');
      render(<ChatPage />);
      expect(screen.getByRole('alert')).toBeInTheDocument();
      expect(useChat.getState().messages).toHaveLength(1);
      expect(useChat.getState().pending).toBe(false);
    },
  );
  it('network timeout never silently resends', async () => {
    login();
    const adapter = vi.fn(async () => {
      throw new AxiosError('timeout', 'ECONNABORTED');
    });
    transport.defaults.adapter = adapter;
    await useChat.getState().send('问题');
    expect(adapter).toHaveBeenCalledTimes(1);
    expect(useChat.getState().error?.message).toContain('可能仍在处理');
  });
  it('late responses cannot enter a new chat after reset', async () => {
    login();
    const gate = deferred<void>();
    transport.defaults.adapter = async (config) => {
      await gate.promise;
      return reply(config, answer);
    };
    const pending = useChat.getState().send('旧消息');
    useChat.getState().reset();
    gate.resolve();
    await pending;
    expect(useChat.getState().messages).toEqual([]);
    expect(useChat.getState().threadId).toBeNull();
  });
  it('switching account clears every private conversation field', async () => {
    login();
    transport.defaults.adapter = async (config) => reply(config, answer);
    await useChat.getState().send('私人消息');
    login('b@example.invalid');
    expect(useChat.getState()).toMatchObject({
      messages: [],
      threadId: null,
      error: null,
      pending: false,
      retryAt: 0,
    });
  });
  it.each(['', ' '.repeat(5), 'a'.repeat(12001)])(
    'does not send invalid text (%#)',
    async (text) => {
      login();
      const adapter = vi.fn();
      transport.defaults.adapter = adapter;
      await useChat.getState().send(text);
      expect(adapter).not.toHaveBeenCalled();
    },
  );
  it('does not submit on Shift+Enter or IME composition', () => {
    login();
    render(<ChatPage />);
    const input = screen.getByLabelText('向健康助手提问');
    fireEvent.change(input, { target: { value: '中文输入' } });
    fireEvent.keyDown(input, { key: 'Enter', shiftKey: true });
    fireEvent.keyDown(input, { key: 'Enter', isComposing: true });
    expect(useChat.getState().messages).toHaveLength(0);
  });
  it('normal Enter sends and presents the reply', async () => {
    login();
    transport.defaults.adapter = async (config) => reply(config, answer);
    render(<ChatPage />);
    const input = screen.getByLabelText('向健康助手提问');
    fireEvent.change(input, { target: { value: '你好' } });
    fireEvent.keyDown(input, { key: 'Enter' });
    await screen.findByText(answer.data as string);
    expect(input).toHaveValue('');
    await waitFor(() => expect(useChat.getState().pending).toBe(false));
  });
  it('renders Markdown without raw HTML, scripts, unsafe links or remote images', () => {
    const { container } = render(
      <SafeMarkdown
        text={
          '**加粗**\n\n<script>alert(1)</script>\n\n<img src=x onerror=alert(1)>\n\n[危险](javascript:alert%281%29)\n\n![外链](https://tracker.invalid/x)\n\n[正常](https://example.com)'
        }
      />,
    );
    expect(screen.getByText('加粗').tagName).toBe('STRONG');
    expect(container.querySelector('script, img, [onerror]')).toBeNull();
    expect(container.innerHTML).not.toContain('href="javascript:');
    expect(screen.getByText('正常')).toHaveAttribute(
      'rel',
      'noopener noreferrer',
    );
  });
});
