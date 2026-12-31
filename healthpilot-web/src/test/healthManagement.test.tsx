import { act, renderHook, waitFor } from '@testing-library/react';
import type { InternalAxiosRequestConfig } from 'axios';
import { expect, it, vi } from 'vitest';
import { transport } from '../api/client';
import {
  decisionApi,
  geoApi,
  locationApi,
  memoryApi,
  notificationApi,
  reminderSettingsApi,
} from '../api/healthManagement';
import { chatTimeout, healthApi } from '../api/services';
import { useResource } from '../hooks/useResource';
import { useChat } from '../stores/chat';
import type { Decision } from '../types/healthManagement';
import { deferred, fail, login, reply } from './helpers';

const largeId = '9007199254740993123';
const decision: Decision = {
  id: largeId,
  sourceMessageId: '7',
  candidateIndex: 0,
  decisionType: 'MEMORY_CHANGE',
  status: 'PENDING',
  targetId: null,
  targetVersion: null,
  title: '合成审批',
  reason: null,
  payload: {
    category: 'PREFERENCE',
    memoryKey: 'sleep.preference',
    content: '合成记忆',
    observedDate: null,
    source: 'USER_STATEMENT',
  },
  resultReference: null,
  expiresAt: '2027-01-02T00:00:00Z',
  resolvedAt: null,
  version: 0,
  createdAt: '2027-01-01T00:00:00Z',
  updatedAt: '2027-01-01T00:00:00Z',
};

function captureRequests() {
  const requests: InternalAxiosRequestConfig[] = [];
  transport.defaults.adapter = async (config) => {
    expect(config.baseURL).toBe('/api');
    expect(config.headers.get('Authorization')).toBe('Bearer test-access');
    requests.push(config);
    return reply(config, null);
  };
  return requests;
}

it('uses Java routes for hierarchical geography, search, location and plan drafts', async () => {
  login();
  const calls = captureRequests();
  await geoApi.countries();
  await geoApi.children(12);
  await geoApi.detail(13);
  await geoApi.search('深圳 Shenzhen', 15);
  await locationApi.get();
  await locationApi.save(13);
  await healthApi.planByWeek('2026-12-28');
  const draft = {
    weekStartDate: '2026-12-28',
    items: [
      {
        category: 'BODY' as const,
        title: '合成任务',
        scheduledWeekdays: '1,2,3,4,5,6,7',
        targetQuantity: 15,
        targetUnit: '分钟',
        sortOrder: 0,
      },
    ],
  };
  await healthApi.savePlanDraft(draft);
  expect(calls.map((call) => call.url)).toEqual([
    '/v1/geo/countries',
    '/v1/geo/regions/12/children',
    '/v1/geo/regions/13',
    '/v1/geo/regions/search',
    '/v1/user-location',
    '/v1/user-location',
    '/v1/health-plans/2026-12-28',
    '/v1/health-plans/draft',
  ]);
  expect(calls[3]?.params).toEqual({ keyword: '深圳 Shenzhen', limit: 15 });
  expect(calls[5]).toMatchObject({ method: 'put', data: '{"regionId":13}' });
  expect(JSON.parse(calls[7]?.data as string)).toEqual(draft);
});

it('keeps memory IDs exact and sends the version in the proper place', async () => {
  login();
  const calls = captureRequests();
  const { category, content, observedDate, memoryKey } = decision.payload;
  await memoryApi.list({ category, page: 2, status: 'ACTIVE' });
  await memoryApi.detail(largeId);
  await memoryApi.create({ category, content, observedDate, memoryKey });
  await memoryApi.update(largeId, {
    category,
    content,
    observedDate,
    version: 0,
  });
  await memoryApi.setActive(largeId, 1, false);
  await memoryApi.setActive(largeId, 2, true);
  await memoryApi.remove(largeId, 3);
  expect(calls[0]?.params).toEqual({ category, page: 2, status: 'ACTIVE' });
  expect(JSON.parse(calls[2]?.data as string)).toMatchObject({
    memoryKey,
    source: 'USER_STATEMENT',
  });
  expect(JSON.parse(calls[3]?.data as string)).toEqual({
    category,
    content,
    observedDate: null,
    version: 0,
    source: 'USER_STATEMENT',
  });
  expect(
    calls.slice(4).map((call) => [call.method, call.url, call.params]),
  ).toEqual([
    ['post', `/v1/memories/${largeId}/deactivate`, undefined],
    ['post', `/v1/memories/${largeId}/reactivate`, undefined],
    ['delete', `/v1/memories/${largeId}`, { version: 3 }],
  ]);
});

it('separates decision resolution from resume and lets conflicts reach callers', async () => {
  login();
  const calls = captureRequests();
  await decisionApi.list({ status: 'PENDING', page: 0 });
  await decisionApi.detail(largeId);
  await decisionApi.resolve(largeId, 0, 'approve');
  await decisionApi.resolve(largeId, 0, 'reject');
  await expect(decisionApi.resume(largeId)).resolves.toBeNull();
  expect(calls[2]).toMatchObject({
    method: 'post',
    url: `/v1/decisions/${largeId}/approve`,
    data: '{"version":0}',
    timeout: chatTimeout,
  });
  expect(calls[3]?.url).toBe(`/v1/decisions/${largeId}/reject`);
  expect(calls[4]).toMatchObject({
    method: 'post',
    url: `/v1/decisions/${largeId}/resume`,
  });
  expect(calls[4]?.data).toBeUndefined();
  const adapter = vi.fn(async (config: InternalAxiosRequestConfig) => {
    throw fail(config, 409);
  });
  transport.defaults.adapter = adapter;
  await expect(
    decisionApi.resolve(largeId, 0, 'approve'),
  ).rejects.toMatchObject({ status: 409 });
  expect(adapter).toHaveBeenCalledTimes(1);
});

it('sends nullable reminder settings and string notification cursors', async () => {
  login();
  const calls = captureRequests();
  const settings = {
    enabled: true,
    timezoneId: null,
    bodyTime: '18:00',
    mentalTime: null,
    dietTime: null,
    sleepTime: null,
    goalTime: null,
    version: null,
  };
  await reminderSettingsApi.get();
  await reminderSettingsApi.save(settings);
  await notificationApi.list({
    beforeId: largeId,
    unreadOnly: true,
    limit: 12,
  });
  await notificationApi.unreadCount();
  await notificationApi.markRead(largeId);
  await notificationApi.markAllRead(largeId);
  expect(calls[1]).toMatchObject({
    method: 'put',
    url: '/v1/health-reminder-settings',
  });
  expect(JSON.parse(calls[1]?.data as string)).toEqual(settings);
  expect(calls[2]?.params).toEqual({
    beforeId: largeId,
    unreadOnly: true,
    limit: 12,
  });
  expect(calls[3]?.url).toBe('/v1/health-notifications/unread-count');
  expect(calls[4]).toMatchObject({
    method: 'patch',
    url: `/v1/health-notifications/${largeId}/read`,
  });
  expect(calls[5]).toMatchObject({
    method: 'patch',
    params: { throughId: largeId },
  });
});

it('retains a trusted waiting decision in memory without rendering business response data', async () => {
  login();
  const threadId = '11111111-1111-4111-8111-111111111111';
  transport.defaults.adapter = async (config) =>
    reply(config, {
      status: 'WAITING_APPROVAL',
      threadId,
      intent: 'HEALTH_CHAT',
      messages: ['请确认。'],
      data: '不可展示的普通数据',
      decision,
    });
  await useChat.getState().send('保存合成记忆');
  expect(useChat.getState().threadId).toBe(threadId);
  expect(useChat.getState().messages.at(-1)).toMatchObject({
    status: 'WAITING_APPROVAL',
    text: '请确认。',
    decisions: [decision],
  });
  expect(JSON.stringify(sessionStorage)).not.toContain('合成记忆');
  login('another@example.invalid');
  expect(useChat.getState().messages).toEqual([]);
});

it('clears already-loaded private resource data on an account change', async () => {
  login();
  const next = deferred<string>();
  const loader = vi
    .fn<(signal: AbortSignal) => Promise<string>>()
    .mockResolvedValueOnce('第一个用户的数据')
    .mockReturnValueOnce(next.promise);
  const { result } = renderHook(() => useResource(loader));
  await waitFor(() => expect(result.current.data).toBe('第一个用户的数据'));
  act(() => login('another@example.invalid'));
  expect(result.current.data).toBeUndefined();
  expect(result.current.loading).toBe(true);
  await act(async () => next.resolve('第二个用户的数据'));
  expect(result.current.data).toBe('第二个用户的数据');
});
