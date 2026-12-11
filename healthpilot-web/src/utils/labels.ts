import type { ActivityLevel, GoalCategory, GoalStatus } from '../types/api';
export const activityLabels: Record<ActivityLevel, string> = {
  SEDENTARY: '久坐为主',
  LIGHT: '轻度活动',
  MODERATE: '中度活动',
  ACTIVE: '经常运动',
  VERY_ACTIVE: '高活动量',
};
export const goalLabels: Record<GoalCategory, string> = {
  BODY: '身体健康',
  MENTAL: '心理健康',
  SLEEP: '睡眠',
  DIET: '饮食',
  EXERCISE: '运动',
  OTHER: '其他',
};
export const statusLabels: Record<GoalStatus, string> = {
  ACTIVE: '进行中',
  PAUSED: '已暂停',
  COMPLETED: '已完成',
  CANCELLED: '已取消',
};
export const options = (labels: Record<string, string>) =>
  Object.entries(labels).map(([value, label]) => ({ value, label }));
