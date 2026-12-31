import { request } from './client';
import { chatTimeout } from './services';
import type { HistoryMessage } from '../types/api';
import type {
  Decision,
  DecisionPage,
  DecisionStatus,
  GeoRegion,
  GeoRegionDetail,
  HealthNotification,
  Memory,
  MemoryCategory,
  MemoryFields,
  MemoryPage,
  MemoryStatus,
  NotificationPage,
  PageQuery,
  ReminderSettings,
  ReminderSettingsInput,
  ResourceId,
  UnreadCount,
  UserLocation,
} from '../types/healthManagement';

const regions = '/v1/geo/regions';
const location = '/v1/user-location';
const memories = '/v1/memories';
const decisions = '/v1/decisions';
const settings = '/v1/health-reminder-settings';
const notifications = '/v1/health-notifications';
const memoryPath = (id: ResourceId) => memories + '/' + encodeURIComponent(id);
const decisionPath = (id: ResourceId) =>
  decisions + '/' + encodeURIComponent(id);

export const geoApi = {
  countries: (signal?: AbortSignal) =>
    request<GeoRegion[]>({ url: '/v1/geo/countries', signal }),
  children: (id: number, signal?: AbortSignal) =>
    request<GeoRegion[]>({ url: regions + `/${id}/children`, signal }),
  detail: (id: number, signal?: AbortSignal) =>
    request<GeoRegionDetail>({ url: regions + `/${id}`, signal }),
  search: (keyword: string, limit = 20, signal?: AbortSignal) =>
    request<GeoRegionDetail[]>({
      url: regions + '/search',
      params: { keyword, limit },
      signal,
    }),
};

export const locationApi = {
  get: (signal?: AbortSignal) =>
    request<UserLocation>({ url: location, signal }),
  save: (regionId: number, signal?: AbortSignal) =>
    request<UserLocation>({
      method: 'PUT',
      url: location,
      data: { regionId },
      signal,
    }),
};

export const memoryApi = {
  list: (
    query: PageQuery & {
      category?: MemoryCategory;
      status?: MemoryStatus;
    } = {},
    signal?: AbortSignal,
  ) => request<MemoryPage>({ url: memories, params: query, signal }),
  detail: (id: ResourceId, signal?: AbortSignal) =>
    request<Memory>({ url: memoryPath(id), signal }),
  create: (input: MemoryFields & { memoryKey: string }, signal?: AbortSignal) =>
    request<Memory>({
      method: 'POST',
      url: memories,
      data: { ...input, source: 'USER_STATEMENT' },
      signal,
    }),
  update: (
    id: ResourceId,
    input: MemoryFields & { version: number },
    signal?: AbortSignal,
  ) =>
    request<Memory>({
      method: 'PUT',
      url: memoryPath(id),
      data: { ...input, source: 'USER_STATEMENT' },
      signal,
    }),
  setActive: (
    id: ResourceId,
    version: number,
    active: boolean,
    signal?: AbortSignal,
  ) =>
    request<Memory>({
      method: 'POST',
      url: memoryPath(id) + (active ? '/reactivate' : '/deactivate'),
      data: { version },
      signal,
    }),
  remove: (id: ResourceId, version: number, signal?: AbortSignal) =>
    request<null>({
      method: 'DELETE',
      url: memoryPath(id),
      params: { version },
      signal,
    }),
};

export const decisionApi = {
  list: (
    query: PageQuery & { status?: DecisionStatus } = {},
    signal?: AbortSignal,
  ) => request<DecisionPage>({ url: decisions, params: query, signal }),
  detail: (id: ResourceId, signal?: AbortSignal) =>
    request<Decision>({ url: decisionPath(id), signal }),
  resolve: (
    id: ResourceId,
    version: number,
    action: 'approve' | 'reject',
    signal?: AbortSignal,
  ) =>
    request<Decision>({
      method: 'POST',
      url: decisionPath(id) + '/' + action,
      data: { version },
      timeout: chatTimeout,
      signal,
    }),
  resume: (id: ResourceId, signal?: AbortSignal) =>
    request<HistoryMessage | null>({
      method: 'POST',
      url: decisionPath(id) + '/resume',
      timeout: chatTimeout,
      signal,
    }),
};

export const reminderSettingsApi = {
  get: (signal?: AbortSignal) =>
    request<ReminderSettings>({ url: settings, signal }),
  save: (data: ReminderSettingsInput, signal?: AbortSignal) =>
    request<ReminderSettings>({ method: 'PUT', url: settings, data, signal }),
};

export const notificationApi = {
  list: (
    query: { beforeId?: ResourceId; unreadOnly?: boolean; limit?: number } = {},
    signal?: AbortSignal,
  ) => request<NotificationPage>({ url: notifications, params: query, signal }),
  unreadCount: (signal?: AbortSignal) =>
    request<UnreadCount>({ url: notifications + '/unread-count', signal }),
  markRead: (id: ResourceId, signal?: AbortSignal) =>
    request<HealthNotification>({
      method: 'PATCH',
      url: notifications + '/' + encodeURIComponent(id) + '/read',
      signal,
    }),
  markAllRead: (throughId: ResourceId, signal?: AbortSignal) =>
    request<UnreadCount & { updatedCount: number }>({
      method: 'PATCH',
      url: notifications + '/read-all',
      params: { throughId },
      signal,
    }),
};
