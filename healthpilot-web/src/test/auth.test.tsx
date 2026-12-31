import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react';
import { App } from 'antd';
import { MemoryRouter } from 'react-router';
import { expect, it, vi } from 'vitest';
import AppRoutes from '../App';
import { transport } from '../api/client';
import { useSession } from '../stores/session';
import { deferred, fail, login, reply, tokens } from './helpers';

function show(path = '/login') {
  return render(
    <App>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
      </MemoryRouter>
    </App>,
  );
}
function fillCredentials() {
  fireEvent.change(screen.getByLabelText('邮箱'), {
    target: { value: 'demo@example.invalid' },
  });
  fireEvent.change(screen.getByLabelText('密码'), {
    target: { value: 'example-password-123' },
  });
}
it('guards every protected route before making business requests', () => {
  show('/profile');
  expect(screen.getByText('欢迎回来')).toBeInTheDocument();
  expect(useSession.getState().tokens).toBeNull();
});
it('login succeeds and enters the authenticated health overview', async () => {
  transport.defaults.adapter = async (config) => {
    if (config.url === '/v1/auth/login') return reply(config, tokens);
    if (config.url === '/v1/health-profile') throw fail(config, 404);
    if (config.url === '/v1/decisions')
      return reply(config, {
        decisions: [],
        page: 0,
        size: 10,
        hasNext: false,
      });
    if (config.url === '/v1/health-notifications/unread-count')
      return reply(config, { unreadCount: 0 });
    if (config.url === '/v1/health-reminder-settings')
      return reply(config, { effectiveTimezoneId: null });
    return reply(config, []);
  };
  show();
  fillCredentials();
  fireEvent.click(screen.getByRole('button', { name: '登录' }));
  await screen.findByText('你好，今天也照顾好自己。');
  expect(useSession.getState().email).toBe('demo@example.invalid');
});
it('incorrect credentials show an error and stay on login', async () => {
  transport.defaults.adapter = async (config) => {
    throw fail(config, 401);
  };
  show();
  fillCredentials();
  fireEvent.click(screen.getByRole('button', { name: '登录' }));
  await screen.findByRole('alert');
  expect(screen.getByText('邮箱或密码不正确，请重试。')).toBeInTheDocument();
  expect(useSession.getState().tokens).toBeNull();
  expect(screen.getByText('欢迎回来')).toBeInTheDocument();
});
it('register submits the actual Java email/password contract and asks user to log in', async () => {
  transport.defaults.adapter = async (config) => {
    expect(config.url).toBe('/v1/auth/register');
    expect(JSON.parse(config.data as string)).toEqual({
      email: 'demo@example.invalid',
      password: 'example-password-123',
    });
    return reply(config, { id: 12, email: 'demo@example.invalid' }, 201);
  };
  show('/register');
  fillCredentials();
  fireEvent.click(screen.getByRole('button', { name: '创建账号' }));
  await screen.findByText('注册成功');
  expect(useSession.getState().tokens).toBeNull();
});
it('register enforces BCrypt UTF-8 byte limit before sending', async () => {
  const adapter = vi.fn();
  transport.defaults.adapter = adapter;
  show('/register');
  fillCredentials();
  fireEvent.change(screen.getByLabelText('密码'), {
    target: { value: '健'.repeat(25) },
  });
  fireEvent.click(screen.getByRole('button', { name: '创建账号' }));
  await screen.findByText('密码 UTF-8 长度不能超过 72 字节');
  expect(adapter).not.toHaveBeenCalled();
});
it('logout unmounts private pages and returns to login', async () => {
  login();
  transport.defaults.adapter = async (config) => reply(config, null);
  show('/chat');
  await screen.findByText('今天，想聊点什么？');
  fireEvent.click(screen.getByRole('button', { name: '退出登录' }));
  await screen.findByText('欢迎回来');
  expect(screen.queryByText('今天，想聊点什么？')).not.toBeInTheDocument();
});
it('losing the session redirects immediately without retaining the private page', async () => {
  login();
  show('/chat');
  await screen.findByText('今天，想聊点什么？');
  act(() => useSession.getState().clear());
  await screen.findByText('欢迎回来');
});

it('leaving the login screen cancels an in-flight login and ignores its late response', async () => {
  const gate = deferred<void>();
  const adapter = vi.fn(async (config) => {
    await gate.promise;
    return reply(config, tokens);
  });
  transport.defaults.adapter = adapter;
  show();
  fillCredentials();
  fireEvent.click(screen.getByRole('button', { name: '登录' }));
  await waitFor(() => expect(adapter).toHaveBeenCalledTimes(1));
  fireEvent.click(screen.getByRole('link', { name: '免费注册' }));
  await screen.findByText('开启健康新旅程');
  await act(async () => gate.resolve());
  expect(useSession.getState().tokens).toBeNull();
  expect(screen.getByText('开启健康新旅程')).toBeInTheDocument();
});
