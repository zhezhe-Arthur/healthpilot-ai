import type { Decision } from './healthManagement';

export interface ApiResponse<T> {
  code: number;
  message: string;
  data: T;
}
export interface Tokens {
  accessToken: string;
  refreshToken: string;
  tokenType: string;
  expiresIn: number;
  refreshExpiresIn: number;
}
export interface Credentials {
  email: string;
  password: string;
}
export interface ChatRequest {
  message: string;
  threadId: string | null;
}
export interface ChatResponse {
  status: 'READY' | 'REVIEW' | 'REJECT' | 'WAITING_APPROVAL';
  threadId: string;
  intent: string | null;
  data: unknown;
  messages: string[];
  memoryCandidates: Record<string, unknown>[];
  adjustmentTarget: Record<string, unknown> | null;
  decision?: Decision | null;
}
export type ActivityLevel =
  'SEDENTARY' | 'LIGHT' | 'MODERATE' | 'ACTIVE' | 'VERY_ACTIVE';
export interface ProfileInput {
  birthYear?: number | null;
  heightCm?: number | null;
  activityLevel?: ActivityLevel | null;
  sleepSchedule?: string | null;
  healthNotes?: string | null;
  timezone: string;
}
export interface Profile extends ProfileInput {
  id: number;
  version: number;
  createdAt: string;
  updatedAt: string;
}
export type GoalCategory =
  'BODY' | 'MENTAL' | 'SLEEP' | 'DIET' | 'EXERCISE' | 'OTHER';
export type GoalStatus = 'ACTIVE' | 'PAUSED' | 'COMPLETED' | 'CANCELLED';
export interface GoalInput {
  category: GoalCategory;
  title: string;
  description?: string | null;
  targetValue?: number | null;
  targetUnit?: string | null;
  targetDate?: string | null;
}
export interface Goal extends GoalInput {
  id: number;
  status: GoalStatus;
  version: number;
}
export interface PlanItem {
  id: number;
  category: 'BODY' | 'MENTAL' | 'DIET' | 'SLEEP' | 'GOAL';
  title: string;
  description: string | null;
  scheduledWeekdays: string;
  targetQuantity: number;
  targetUnit: string;
  sortOrder: number;
}
export interface Plan {
  id: number;
  weekStartDate: string;
  weekEndDate: string;
  status: 'DRAFT' | 'CONFIRMED';
  aiSummary: string | null;
  version: number;
  confirmedAt: string | null;
  items: PlanItem[];
}
export interface PlanDraft {
  weekStartDate: string;
  aiSummary?: string | null;
  items: (Omit<PlanItem, 'id' | 'description'> & {
    description?: string | null;
  })[];
}
export interface Feedback {
  execution: 'all' | 'most' | 'few';
  sleep: 'better' | 'same' | 'worse';
  feeling: 'good' | 'normal' | 'bad';
  note?: string | null;
}
export interface Metrics {
  weightKg?: number | null;
  avgSleepMinutes?: number | null;
  sleepQuality?: number | null;
  moodScore?: number | null;
  stressScore?: number | null;
  dietQuality?: number | null;
  activityMinutes?: number | null;
}
export interface Assessment {
  weekStartDate: string;
  weekEndDate: string;
  feedback: Feedback & { id: number; version: number };
  healthSnapshot: Metrics & Profile;
}

export interface ConversationSummary {
  threadId: string;
  title: string;
  lastMessageAt: string | null;
  createdAt: string;
}
export interface ConversationDetail extends ConversationSummary {
  status: 'ACTIVE' | 'DELETED';
  updatedAt: string;
}
export interface ConversationList {
  conversations: ConversationSummary[];
  page: number;
  size: number;
  hasNext: boolean;
}
export interface HistoryMessage {
  id: string;
  role: 'USER' | 'ASSISTANT';
  content: string;
  intent: string | null;
  responseStatus: ChatResponse['status'] | null;
  responsePayload: unknown;
  createdAt: string;
  decisions?: Decision[];
}
export interface MessagePage {
  threadId: string;
  messages: HistoryMessage[];
  hasNext: boolean;
  nextBeforeId: string | null;
}
