import { AxiosError, AxiosHeaders } from 'axios';
import type { InternalAxiosRequestConfig } from 'axios';
import { useSession } from '../stores/session';
import type { Tokens } from '../types/api';
export const tokens: Tokens = {
  accessToken: 'test-access',
  refreshToken: 'test-refresh',
  tokenType: 'Bearer',
  expiresIn: 900,
  refreshExpiresIn: 86400,
};
export function login(email = 'test@example.invalid') {
  useSession.getState().start(tokens, email);
}
export function reply<T>(
  config: InternalAxiosRequestConfig,
  data: T,
  status = 200,
) {
  return {
    config,
    status,
    statusText: 'OK',
    headers: new AxiosHeaders(),
    data: { code: 0, message: 'success', data },
  };
}
export function fail(
  config: InternalAxiosRequestConfig,
  status: number,
  headers: Record<string, string> = {},
) {
  return new AxiosError('HTTP failure', 'ERR_BAD_RESPONSE', config, undefined, {
    config,
    status,
    statusText: 'Error',
    headers: new AxiosHeaders(headers),
    data: { code: status, message: '服务端拒绝', data: null },
  });
}
export function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((yes, no) => {
    resolve = yes;
    reject = no;
  });
  return { promise, resolve, reject };
}
