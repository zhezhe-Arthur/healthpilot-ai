import { request } from './client';
import type {
  Assessment,
  ChatRequest,
  ChatResponse,
  Credentials,
  Feedback,
  Goal,
  GoalInput,
  GoalStatus,
  Metrics,
  Plan,
  Profile,
  ProfileInput,
  Tokens,
} from '../types/api';

const configuredTimeout = Number(
  import.meta.env.VITE_CHAT_TIMEOUT_MS || 200000,
);
export const chatTimeout =
  Number.isFinite(configuredTimeout) && configuredTimeout > 0
    ? configuredTimeout
    : 200000;
export const authApi = {
  login: (body: Credentials, signal?: AbortSignal) =>
    request<Tokens>(
      { method: 'POST', url: '/v1/auth/login', data: body, signal },
      false,
    ),
  register: (body: Credentials, signal?: AbortSignal) =>
    request<{ id: number; email: string }>(
      { method: 'POST', url: '/v1/auth/register', data: body, signal },
      false,
    ),
};
export const chatApi = (body: ChatRequest, signal?: AbortSignal) =>
  request<ChatResponse>({
    method: 'POST',
    url: '/v1/agent/chat',
    data: body,
    timeout: chatTimeout,
    signal,
  });
export const healthApi = {
  profile: (signal?: AbortSignal) =>
    request<Profile>({ url: '/v1/health-profile', signal }),
  saveProfile: (
    data: ProfileInput & { version?: number; clearFields?: string[] },
  ) =>
    request<Profile>({
      method: data.version === undefined ? 'POST' : 'PATCH',
      url: '/v1/health-profile',
      data,
    }),
  goals: (signal?: AbortSignal) =>
    request<Goal[]>({ url: '/v1/health-goals', signal }),
  saveGoal: (
    data: GoalInput & {
      version?: number;
      status?: GoalStatus;
      clearFields?: string[];
    },
    id?: number,
  ) =>
    request<Goal>({
      method: id === undefined ? 'POST' : 'PATCH',
      url: `/v1/health-goals${id === undefined ? '' : `/${id}`}`,
      data,
    }),
  plans: (signal?: AbortSignal) =>
    request<Plan[]>({ url: '/v1/health-plans', signal }),
  confirmPlan: (plan: Plan) =>
    request<Plan>({
      method: 'POST',
      url: `/v1/health-plans/${plan.id}/confirm`,
      data: { version: plan.version },
    }),
  assessments: (startDate: string, endDate: string, signal?: AbortSignal) =>
    request<Assessment[]>({
      url: '/v1/health-weekly-assessments',
      params: { startDate, endDate },
      signal,
    }),
  saveAssessment: (
    weekStartDate: string,
    feedback: Feedback,
    healthSnapshot: Metrics,
    existing?: Assessment,
    clearFields?: string[],
  ) =>
    request<Assessment>({
      method: existing ? 'PATCH' : 'POST',
      url: `/v1/health-weekly-assessments${existing ? `/${weekStartDate}` : ''}`,
      data: existing
        ? {
            feedback,
            healthSnapshot,
            feedbackVersion: existing.feedback.version,
            snapshotVersion: existing.healthSnapshot.version,
            clearFields,
          }
        : { weekStartDate, feedback, healthSnapshot },
    }),
};
