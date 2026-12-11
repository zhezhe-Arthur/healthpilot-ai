import { describe, expect, it, vi } from 'vitest';
import { AxiosError } from 'axios';
import {
  ApiError,
  isCanceled,
  logout,
  request,
  retryAfterSeconds,
  toApiError,
  transport,
} from '../api/client';
import { authApi, chatApi, chatTimeout } from '../api/services';
import { useSession } from '../stores/session';
import { useChat } from '../stores/chat';
import { deferred, fail, login, reply, tokens } from './helpers';

describe('HTTP authentication boundary', () => {
  it('uses only the Java API prefix and trusted bearer credential', async () => {
    login();
    transport.defaults.adapter = async (config) => {
      expect(config.baseURL).toBe('/api');
      expect(config.headers.get('Authorization')).toBe('Bearer test-access');
      expect(config.url).toBe('/v1/agent/chat');
      expect(JSON.parse(config.data as string)).toEqual({
        message: '你好',
        threadId: null,
      });
      expect(config.timeout).toBe(chatTimeout);
      return reply(config, { status: 'READY' });
    };
    await chatApi({ message: '你好', threadId: null });
  });
  it('does not refresh rejected login credentials', async () => {
    const adapter = vi.fn(async (config) => {
      expect(config.headers.get('Authorization')).toBeUndefined();
      throw fail(config, 401);
    });
    transport.defaults.adapter = adapter;
    await expect(
      authApi.login({ email: 'a@example.invalid', password: 'invalid' }),
    ).rejects.toMatchObject({ status: 401 });
    expect(adapter).toHaveBeenCalledTimes(1);
  });
  it('merges simultaneous 401 refreshes and rotates both tokens once', async () => {
    login();
    let refreshes = 0;
    const gate = deferred<void>();
    const fresh = {
      ...tokens,
      accessToken: 'new-access',
      refreshToken: 'new-refresh',
    };
    transport.defaults.adapter = async (config) => {
      if (config.url === '/v1/auth/refresh') {
        refreshes++;
        expect(JSON.parse(config.data as string)).toEqual({
          refreshToken: tokens.refreshToken,
        });
        await gate.promise;
        return reply(config, fresh);
      }
      if (config.headers.get('Authorization') === 'Bearer test-access')
        throw fail(config, 401);
      return reply(config, config.url);
    };
    const requests = [
      request({ url: '/first' }),
      request({ url: '/second' }),
      request({ url: '/third' }),
    ];
    await vi.waitFor(() => expect(refreshes).toBe(1));
    gate.resolve();
    await expect(Promise.all(requests)).resolves.toEqual([
      '/first',
      '/second',
      '/third',
    ]);
    expect(refreshes).toBe(1);
    expect(useSession.getState().tokens).toEqual(fresh);
  });
  it('late 401 for the old token uses the rotated access token without a second refresh', async () => {
    login();
    const late = deferred<void>();
    let refreshes = 0;
    transport.defaults.adapter = async (config) => {
      if (config.url === '/v1/auth/refresh') {
        refreshes++;
        return reply(config, {
          ...tokens,
          accessToken: 'new',
          refreshToken: 'rotated',
        });
      }
      if (config.headers.get('Authorization') === 'Bearer test-access') {
        if (config.url === '/late') await late.promise;
        throw fail(config, 401);
      }
      return reply(config, 'ok');
    };
    const slow = request({ url: '/late' });
    await request({ url: '/fast' });
    late.resolve();
    await slow;
    expect(refreshes).toBe(1);
  });
  it('failed refresh clears auth and private chat state', async () => {
    login();
    useChat.setState({
      threadId: 'private-id',
      messages: [{ id: 'x', role: 'user', text: 'private health' }],
    });
    transport.defaults.adapter = async (config) => {
      throw fail(config, 401);
    };
    await expect(request({ url: '/protected' })).rejects.toBeDefined();
    expect(useSession.getState().tokens).toBeNull();
    expect(useChat.getState().messages).toEqual([]);
  });
  it('retries authorization only once then clears session', async () => {
    login();
    let calls = 0;
    let refreshes = 0;
    transport.defaults.adapter = async (config) => {
      if (config.url === '/v1/auth/refresh') {
        refreshes++;
        return reply(config, { ...tokens, accessToken: 'new' });
      }
      calls++;
      throw fail(config, 401);
    };
    await expect(request({ url: '/protected' })).rejects.toMatchObject({
      status: 401,
    });
    expect(calls).toBe(2);
    expect(refreshes).toBe(1);
    expect(useSession.getState().tokens).toBeNull();
  });
  it('logout during token refresh cannot resurrect the old account', async () => {
    login();
    const gate = deferred<void>();
    let started = false;
    transport.defaults.adapter = async (config) => {
      if (config.url === '/v1/auth/refresh') {
        started = true;
        await gate.promise;
        return reply(config, tokens);
      }
      throw fail(config, 401);
    };
    const pending = request({ url: '/protected' }).catch(
      (error: unknown) => error,
    );
    await vi.waitFor(() => expect(started).toBe(true));
    useSession.getState().clear();
    gate.resolve();
    expect(isCanceled(await pending)).toBe(true);
    expect(useSession.getState().tokens).toBeNull();
  });
  it('switching accounts aborts in-flight requests and discards their late responses', async () => {
    login();
    const gate = deferred<void>();
    let signal: AbortSignal | undefined;
    transport.defaults.adapter = async (config) => {
      signal = config.signal as AbortSignal;
      await gate.promise;
      return reply(config, 'old private data');
    };
    const pending = request({ url: '/protected' }).catch(
      (error: unknown) => error,
    );
    await vi.waitFor(() => expect(signal).toBeDefined());
    login('other@example.invalid');
    expect(signal?.aborted).toBe(true);
    gate.resolve();
    expect(isCanceled(await pending)).toBe(true);
    expect(useSession.getState().email).toBe('other@example.invalid');
  });
  it('local logout clears immediately even if remote revocation fails; no refresh', async () => {
    login();
    const adapter = vi.fn(async (config) => {
      expect(config.url).toBe('/v1/auth/logout');
      throw fail(config, 503);
    });
    transport.defaults.adapter = adapter;
    const pending = logout();
    expect(useSession.getState().tokens).toBeNull();
    expect(await pending).toBe(false);
    expect(adapter).toHaveBeenCalledTimes(1);
  });
  it('never writes tokens to localStorage or sessionStorage', () => {
    const set = vi.spyOn(Storage.prototype, 'setItem');
    login();
    useSession
      .getState()
      .rotate(
        { ...tokens, accessToken: 'changed' },
        useSession.getState().generation,
      );
    useSession.getState().clear();
    expect(set).not.toHaveBeenCalled();
  });
  it('rejects nonzero business codes in HTTP 200', async () => {
    login();
    transport.defaults.adapter = async (config) => ({
      ...reply(config, null),
      data: { code: 409, message: '版本冲突', data: null },
    });
    await expect(request({ url: '/protected' })).rejects.toMatchObject({
      status: 409,
      message: '版本冲突',
    });
  });
  it.each([403, 429, 502, 503])(
    'does not automatically retry HTTP %i',
    async (status) => {
      login();
      const adapter = vi.fn(async (config) => {
        throw fail(config, status, { 'retry-after': '7' });
      });
      transport.defaults.adapter = adapter;
      await expect(
        request({ url: '/v1/agent/chat', method: 'POST' }),
      ).rejects.toMatchObject({ status, retryAfter: 7 });
      expect(adapter).toHaveBeenCalledTimes(1);
    },
  );
  it('makes a timeout explicit without implying the backend was cancelled', () => {
    const result = toApiError(new AxiosError('timeout', 'ECONNABORTED'));
    expect(result.message).toContain('可能仍在处理');
    expect(result).toBeInstanceOf(ApiError);
  });
  it('handles Retry-After seconds and HTTP dates', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-12-11T00:00:00Z'));
    expect(retryAfterSeconds('12')).toBe(12);
    expect(retryAfterSeconds('Fri, 11 Dec 2026 00:00:10 GMT')).toBe(10);
    expect(retryAfterSeconds('bad')).toBeUndefined();
  });
});
