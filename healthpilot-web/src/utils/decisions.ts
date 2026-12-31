import type { Decision } from '../types/healthManagement';
import type { PlanPreview } from './planPreview';

export function isPlanDecision(
  decision: Decision,
): decision is Extract<
  Decision,
  { decisionType: 'PLAN_CREATE' | 'PLAN_UPDATE' }
> {
  return (
    decision.decisionType === 'PLAN_CREATE' ||
    decision.decisionType === 'PLAN_UPDATE'
  );
}

export function comparePlanItems(previous: PlanPreview, proposed: PlanPreview) {
  const byOrder = new Map(previous.items.map((item) => [item.sortOrder, item]));
  const added: string[] = [];
  const changed: string[] = [];
  for (const item of proposed.items) {
    const before = byOrder.get(item.sortOrder);
    if (!before) added.push(item.title);
    else if (
      before.title !== item.title ||
      before.category !== item.category ||
      (before.description ?? '') !== (item.description ?? '') ||
      before.scheduledWeekdays.split(',').sort().join(',') !==
        item.scheduledWeekdays.split(',').sort().join(',') ||
      before.targetQuantity !== item.targetQuantity ||
      before.targetUnit !== item.targetUnit
    ) {
      changed.push(
        before.title === item.title
          ? item.title
          : `${before.title} → ${item.title}`,
      );
    }
    byOrder.delete(item.sortOrder);
  }
  return {
    added,
    changed,
    removed: [...byOrder.values()].map((item) => item.title),
  };
}
