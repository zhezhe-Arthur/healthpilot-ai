import type {
  MemoryCategory,
  MemorySource,
  MemoryStatus,
} from '../types/healthManagement';

export const memoryCategories: Record<MemoryCategory, string> = {
  HEALTH_CONSTRAINT: '健康限制',
  PREFERENCE: '健康偏好',
  LIFESTYLE: '生活习惯',
  SCHEDULE: '作息安排',
  OTHER: '其他',
};
export const memorySources: Record<MemorySource, string> = {
  USER_STATEMENT: '本人陈述',
  MEDICAL_DOCUMENT: '医疗资料',
  WEEKLY_FEEDBACK: '每周反馈',
  AI_INFERENCE: 'AI 推测',
};
export const memoryStatuses: Record<MemoryStatus, string> = {
  ACTIVE: '已启用',
  INACTIVE: '已停用',
};
