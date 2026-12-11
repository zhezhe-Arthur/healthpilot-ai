import axios, { CanceledError } from 'axios';
import type { AxiosRequestConfig } from 'axios';
import { useSession } from '../stores/session';
import type { ApiResponse, Tokens } from '../types/api';

export const transport = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api',
  timeout: 15000,
  headers: { 'Content-Type': 'application/json' },
});

export class ApiError extends Error {
  constructor(
    message: string,
    public status = 0,
    public retryAfter?: number,
  ) {
    super(message);
  }
}
export function retryAfterSeconds(value: unknown): number | undefined {
  if (typeof value !== 'string' && typeof value !== 'number') return;
  const seconds = Number(value);
  if (Number.isFinite(seconds) && seconds >= 0) return Math.ceil(seconds);
  const date = Date.parse(String(value));
  if (Number.isFinite(date))
    return Math.max(0, Math.ceil((date - Date.now()) / 1000));
}
export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error;
  if (axios.isAxiosError<ApiResponse<unknown>>(error)) {
    const status = error.response?.status || 0;
    const retry = retryAfterSeconds(error.response?.headers['retry-after']);
    const labels: Record<number, string> = {
      401: '登录已过期，请重新登录。',
      403: '没有访问权限，或会话已失效。请尝试新建对话。',
      429: '请求较多，请稍后再试。',
      502: 'AI 服务响应异常，请稍后再试。',
      503: '服务暂时不可用，请稍后再试。',
    };
    if (error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT') {
      return new ApiError(
        '等待响应超时。服务端可能仍在处理，请勿立即重复提交。',
      );
    }
    return new ApiError(
      labels[status] ||
        error.response?.data?.message ||
        '网络连接失败，请检查连接后重试。',
      status,
      retry,
    );
  }
  return new ApiError('操作未完成，请稍后重试。');
}
export const isCanceled = (error: unknown) => axios.isCancel(error);

const controllers = new Set<AbortController>();
let refreshing: { generation: number; promise: Promise<void> } | null = null;
useSession.subscribe((next, prev) => {
  if (next.generation === prev.generation) return;
  controllers.forEach((controller) => controller.abort());
  controllers.clear();
  refreshing = null;
});

function unwrap<T>(body: ApiResponse<T>): T {
  if (!body || body.code !== 0)
    throw new ApiError(body?.message || '服务响应格式不正确。', body?.code);
  return body.data;
}
function requireGeneration(generation: number) {
  if (useSession.getState().generation !== generation)
    throw new CanceledError('Session changed');
}
async function refresh(generation: number): Promise<void> {
  requireGeneration(generation);
  if (refreshing?.generation === generation) return refreshing.promise;
  const controller = new AbortController();
  controllers.add(controller);
  const promise = (async () => {
    try {
      const token = useSession.getState().tokens?.refreshToken;
      if (!token) throw new ApiError('请重新登录。', 401);
      const response = await transport.post<ApiResponse<Tokens>>(
        '/v1/auth/refresh',
        { refreshToken: token },
        { signal: controller.signal },
      );
      requireGeneration(generation);
      useSession.getState().rotate(unwrap(response.data), generation);
    } catch (error) {
      if (useSession.getState().generation === generation)
        useSession.getState().clear();
      if (isCanceled(error)) throw error;
      throw new ApiError('登录已过期，请重新登录。', 401);
    } finally {
      controllers.delete(controller);
    }
  })();
  const entry = { generation, promise };
  refreshing = entry;
  try {
    await promise;
  } finally {
    if (refreshing === entry) refreshing = null;
  }
}

export async function request<T>(
  config: AxiosRequestConfig,
  authenticated = true,
): Promise<T> {
  const generation = useSession.getState().generation;
  const controller = new AbortController();
  const originalSignal = config.signal;
  const abort = () => controller.abort();
  if (originalSignal?.aborted) abort();
  originalSignal?.addEventListener?.('abort', abort);
  controllers.add(controller);
  try {
    for (let attempt = 0; attempt < 2; attempt++) {
      requireGeneration(generation);
      const access = useSession.getState().tokens?.accessToken;
      if (authenticated && !access) throw new ApiError('请先登录。', 401);
      try {
        const response = await transport.request<ApiResponse<T>>({
          ...config,
          signal: controller.signal,
          headers: {
            ...config.headers,
            ...(authenticated ? { Authorization: `Bearer ${access}` } : {}),
          },
        });
        requireGeneration(generation);
        return unwrap(response.data);
      } catch (error) {
        requireGeneration(generation);
        if (isCanceled(error)) throw error;
        if (
          !authenticated ||
          !axios.isAxiosError(error) ||
          error.response?.status !== 401
        )
          throw toApiError(error);
        if (attempt === 1) {
          useSession.getState().clear();
          throw new ApiError('登录已过期，请重新登录。', 401);
        }
        // A late 401 for an older token must not rotate the new refresh token again.
        if (useSession.getState().tokens?.accessToken === access)
          await refresh(generation);
      }
    }
    throw new ApiError('请重新登录。', 401);
  } finally {
    controllers.delete(controller);
    originalSignal?.removeEventListener?.('abort', abort);
  }
}

export async function logout(): Promise<boolean> {
  const token = useSession.getState().tokens?.accessToken;
  useSession.getState().clear();
  if (!token) return true;
  try {
    // Revoke the captured session only; never refresh after local logout.
    await transport.post('/v1/auth/logout', null, {
      headers: { Authorization: `Bearer ${token}` },
      timeout: 10000,
    });
    return true;
  } catch {
    return false;
  }
}
