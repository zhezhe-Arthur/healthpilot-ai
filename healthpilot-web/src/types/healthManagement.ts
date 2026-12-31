import type { PlanDraft } from './api';

// Java already serializes these IDs as decimal strings. Never coerce them to numbers.
export type ResourceId = string;

export type GeoRegionLevel = 'COUNTRY' | 'PROVINCE' | 'CITY' | 'DISTRICT';

export interface GeoRegion {
  id: number;
  parentId: number | null;
  regionKey: string;
  level: GeoRegionLevel;
  countryCode: string;
  name: string;
  nameZh: string | null;
  nameEn: string | null;
  displayName: string;
  selectable: boolean;
  hasChildren: boolean;
}

export interface GeoRegionDetail {
  region: GeoRegion;
  latitude: number | null;
  longitude: number | null;
  timezone: string | null;
  path: Pick<GeoRegion, 'id' | 'regionKey' | 'level' | 'displayName'>[];
  fullName: string;
}

export interface UserLocation {
  configured: boolean;
  available: boolean;
  regionId: number | null;
  location: GeoRegionDetail | null;
  confirmedAt: string | null;
  version: number | null;
  createdAt: string | null;
  updatedAt: string | null;
}

export type MemoryCategory =
  'LIFESTYLE' | 'PREFERENCE' | 'HEALTH_CONSTRAINT' | 'SCHEDULE' | 'OTHER';
export type MemorySource =
  'USER_STATEMENT' | 'MEDICAL_DOCUMENT' | 'WEEKLY_FEEDBACK' | 'AI_INFERENCE';
export type MemoryStatus = 'ACTIVE' | 'INACTIVE';

export interface MemoryFields {
  category: MemoryCategory;
  content: string;
  observedDate: string | null;
}

export interface Memory extends MemoryFields {
  id: ResourceId;
  memoryKey: string;
  source: MemorySource;
  status: MemoryStatus;
  version: number;
  confirmedAt: string;
  createdAt: string;
  updatedAt: string;
}

export interface PageQuery {
  page?: number;
  size?: number;
}

interface PageInfo {
  page: number;
  size: number;
  hasNext: boolean;
}

export interface MemoryPage extends PageInfo {
  memories: Memory[];
}

export type DecisionStatus =
  'PENDING' | 'APPROVED' | 'REJECTED' | 'EXPIRED' | 'STALE';

interface DecisionFields {
  id: ResourceId;
  sourceMessageId: ResourceId;
  candidateIndex: number;
  status: DecisionStatus;
  targetId: ResourceId | null;
  targetVersion: number | null;
  title: string;
  reason: string | null;
  expiresAt: string;
  resolvedAt: string | null;
  version: number;
  createdAt: string;
  updatedAt: string;
}

export type Decision = DecisionFields &
  (
    | {
        decisionType: 'PLAN_CREATE' | 'PLAN_UPDATE';
        payload: PlanDraft;
        resultReference: {
          resourceType: 'HEALTH_PLAN';
          planId: ResourceId;
          weekStartDate: string;
          version: number;
          status: 'CONFIRMED';
        } | null;
      }
    | {
        decisionType: 'MEMORY_CHANGE';
        payload: MemoryFields & { memoryKey: string; source: MemorySource };
        resultReference: {
          resourceType: 'USER_MEMORY';
          memoryId: ResourceId;
          status: MemoryStatus;
          version: number;
        } | null;
      }
    | {
        decisionType: 'PROFILE_UPDATE';
        payload: unknown;
        resultReference: unknown;
      }
  );

export interface DecisionPage extends PageInfo {
  decisions: Decision[];
}

export interface ReminderSettingsInput {
  enabled: boolean;
  timezoneId: string | null;
  bodyTime: string | null;
  mentalTime: string | null;
  dietTime: string | null;
  sleepTime: string | null;
  goalTime: string | null;
  version: number | null;
}

export interface ReminderSettings extends ReminderSettingsInput {
  effectiveTimezoneId: string | null;
}

export interface UnreadCount {
  unreadCount: number;
}

export type NotificationType =
  'TASK_REMINDER' | 'ENVIRONMENT_CAUTION' | 'ENVIRONMENT_UNAVAILABLE';

export interface HealthNotification {
  id: ResourceId;
  scheduleId: ResourceId;
  notificationType: NotificationType;
  title: string;
  content: string;
  read: boolean;
  readAt: string | null;
  createdAt: string;
}

export interface NotificationPage extends UnreadCount {
  notifications: HealthNotification[];
  hasNext: boolean;
  nextBeforeId: ResourceId | null;
}
