import type { PlanItem } from '../types/api';
import { isMonday } from './date';

type CandidateItem = Omit<PlanItem, 'id' | 'description'> & {
  description?: string;
};
export interface PlanPreview {
  weekStartDate: string;
  items: CandidateItem[];
}

export const sections = {
  BODY: '运动',
  DIET: '饮食',
  SLEEP: '睡眠',
  MENTAL: '心理健康',
  GOAL: '目标',
} satisfies Record<PlanItem['category'], string>;

function record(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function validItem(value: unknown): value is CandidateItem {
  if (!record(value)) return false;
  const {
    category,
    title,
    scheduledWeekdays,
    targetQuantity,
    targetUnit,
    sortOrder,
  } = value;
  return (
    typeof category === 'string' &&
    Object.hasOwn(sections, category) &&
    typeof title === 'string' &&
    !!title.trim() &&
    title.length <= 150 &&
    typeof scheduledWeekdays === 'string' &&
    /^[1-7](,[1-7]){0,6}$/.test(scheduledWeekdays) &&
    typeof targetQuantity === 'number' &&
    targetQuantity >= 0.01 &&
    targetQuantity <= 999999.99 &&
    Number(targetQuantity.toFixed(2)) === targetQuantity &&
    typeof targetUnit === 'string' &&
    !!targetUnit.trim() &&
    targetUnit.length <= 20 &&
    typeof sortOrder === 'number' &&
    Number.isInteger(sortOrder) &&
    sortOrder >= 0 &&
    sortOrder <= 2147483647
  );
}

// 校验整个候选计划后才允许展示，不保留上游附加字段。
export function parsePlanPreview(data: unknown): PlanPreview | undefined {
  if (
    !record(data) ||
    typeof data.weekStartDate !== 'string' ||
    !isMonday(data.weekStartDate) ||
    !Array.isArray(data.items) ||
    !data.items.length ||
    data.items.length > 40
  )
    return;
  const days = new Set<string>();
  const orders = new Set<number>();
  const items: CandidateItem[] = [];
  for (const value of data.items) {
    if (!validItem(value) || orders.has(value.sortOrder)) return;
    const {
      category,
      title,
      scheduledWeekdays,
      targetQuantity,
      targetUnit,
      sortOrder,
    } = value;
    const schedule = scheduledWeekdays.split(',');
    if (new Set(schedule).size !== schedule.length) return;
    schedule.forEach((day) => days.add(day));
    orders.add(sortOrder);
    items.push({
      category,
      title,
      scheduledWeekdays,
      targetQuantity,
      targetUnit,
      sortOrder,
      ...(typeof value.description === 'string' && value.description.trim()
        ? { description: value.description }
        : {}),
    });
  }
  if (days.size !== 7) return;
  return {
    weekStartDate: data.weekStartDate,
    items: items.sort((a, b) => a.sortOrder - b.sortOrder),
  };
}
