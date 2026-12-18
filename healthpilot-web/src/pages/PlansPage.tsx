import { useState } from 'react';
import { Alert, App, Button, Collapse, Popconfirm, Tag } from 'antd';
import { healthApi } from '../api/services';
import { isCanceled, toApiError } from '../api/client';
import type { ApiError } from '../api/client';
import type { Plan } from '../types/api';
import { useResource } from '../hooks/useResource';
import {
  EmptyState,
  ErrorNotice,
  Loading,
  PageHeading,
} from '../components/Feedback';

const categoryLabels = {
  BODY: '身体活动',
  MENTAL: '心理健康',
  DIET: '饮食',
  SLEEP: '睡眠',
  GOAL: '目标',
};
const days: Record<string, string> = {
  '1': '周一',
  '2': '周二',
  '3': '周三',
  '4': '周四',
  '5': '周五',
  '6': '周六',
  '7': '周日',
};
export default function PlansPage() {
  const state = useResource(healthApi.plans);
  const [busy, setBusy] = useState<number>();
  const [error, setError] = useState<ApiError>();
  const { message } = App.useApp();
  async function confirm(plan: Plan) {
    if (busy !== undefined) return;
    setBusy(plan.id);
    setError(undefined);
    try {
      await healthApi.confirmPlan(plan);
      void message.success('七天计划已确认');
      state.reload();
    } catch (problem) {
      if (!isCanceled(problem)) setError(toApiError(problem));
    } finally {
      setBusy(undefined);
    }
  }
  return (
    <div className="page-stack">
      <PageHeading
        eyebrow="A WEEK AT YOUR PACE"
        title="每周健康计划"
        description="查看七天安排，在确认前认真了解每项建议。"
      />
      <Alert
        type="info"
        showIcon
        title="当前展示已保存的计划"
        description="在 AI 健康助手中发送“规划健康计划”可以预览候选计划。聊天预览不会自动保存到这里。本页可查看和确认已有草稿，已确认计划不可覆盖。"
      />
      <ErrorNotice error={error || state.error} retry={state.reload} />
      {state.loading ? (
        <Loading />
      ) : (
        state.data &&
        (state.data.length ? (
          <Collapse
            className="plan-list"
            defaultActiveKey={[String(state.data[0]?.id)]}
            items={state.data.map((plan) => ({
              key: String(plan.id),
              label: (
                <div className="plan-title">
                  <strong>
                    {plan.weekStartDate} — {plan.weekEndDate}
                  </strong>
                  <Tag color={plan.status === 'CONFIRMED' ? 'cyan' : 'gold'}>
                    {plan.status === 'CONFIRMED' ? '已确认' : '草稿'}
                  </Tag>
                </div>
              ),
              children: (
                <>
                  <p className="plan-summary">
                    {plan.aiSummary || '暂无计划摘要。'}
                  </p>
                  <div className="plan-items">
                    {plan.items.map((item) => (
                      <article className="plan-item" key={item.id}>
                        <Tag>{categoryLabels[item.category]}</Tag>
                        <div>
                          <h3>{item.title}</h3>
                          <p>{item.description}</p>
                          <span>
                            {item.scheduledWeekdays
                              .split(',')
                              .map((day) => days[day] || day)
                              .join(' · ')}
                          </span>
                        </div>
                        <strong>
                          {item.targetQuantity}
                          <small> {item.targetUnit}</small>
                        </strong>
                      </article>
                    ))}
                  </div>
                  {plan.status === 'DRAFT' && (
                    <Popconfirm
                      title="确认这份七天计划？"
                      description="确认后无法通过草稿覆盖。请先阅读所有安排。"
                      onConfirm={() => confirm(plan)}
                      okText="确认计划"
                      cancelText="再看看"
                    >
                      <Button
                        type="primary"
                        loading={busy === plan.id}
                        disabled={busy !== undefined}
                      >
                        确认七天计划
                      </Button>
                    </Popconfirm>
                  )}
                </>
              ),
            }))}
          />
        ) : (
          <section className="panel">
            <EmptyState title="还没有已保存的七天计划">
              <p className="muted">
                计划生成工具接入后，正式计划将在这里展示。
              </p>
            </EmptyState>
          </section>
        ))
      )}
    </div>
  );
}
