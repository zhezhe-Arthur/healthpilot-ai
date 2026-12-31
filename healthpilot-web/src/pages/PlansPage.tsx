import { useState } from 'react';
import { Alert, App, Button, Collapse, Popconfirm, Tag } from 'antd';
import { Link, useInRouterContext } from 'react-router';
import { healthApi } from '../api/services';
import { isCanceled, toApiError } from '../api/client';
import type { ApiError } from '../api/client';
import type { Plan } from '../types/api';
import { DecisionInbox } from '../components/DecisionInbox';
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
  const inRouter = useInRouterContext();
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
        title="生成计划与环境信息"
        description="在 AI 助手中申请七天计划，收到待审批方案后可在本页处理。聊天预览不会自动保存到这里。当前接口暂不支持从浏览器发起已有草稿的 AI 调整。计划接口不返回生成时的环境数据，执行时的气象提醒请查看通知。"
      />
      {inRouter && (
        <>
          <div className="management-heading">
            <Link to="/chat?request=plan">申请生成七天计划</Link>
            <Link to="/notifications">查看提醒与环境预警</Link>
          </div>
          <DecisionInbox plansOnly onPlanResolved={state.reload} />
        </>
      )}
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
              <p className="muted">审批确认后的计划会在这里显示。</p>
            </EmptyState>
          </section>
        ))
      )}
    </div>
  );
}
