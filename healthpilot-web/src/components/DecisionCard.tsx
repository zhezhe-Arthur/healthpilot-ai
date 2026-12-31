import { useCallback, useRef, useState } from 'react';
import { Alert, Button, Popconfirm, Space, Tag } from 'antd';
import { decisionApi, memoryApi } from '../api/healthManagement';
import { healthApi } from '../api/services';
import { type ApiError, toApiError } from '../api/client';
import { useResource } from '../hooks/useResource';
import { useSession } from '../stores/session';
import type { Decision } from '../types/healthManagement';
import { memoryCategories } from '../utils/memoryLabels';
import { parsePlanPreview, type PlanPreview } from '../utils/planPreview';
import { comparePlanItems, isPlanDecision } from '../utils/decisions';
import { ErrorNotice, Loading } from './Feedback';
import { PlanPreviewCard } from './PlanPreviewCard';

const statuses = {
  PENDING: '待审批',
  APPROVED: '已确认',
  REJECTED: '已拒绝',
  EXPIRED: '已过期',
  STALE: '目标已变化',
};

function DecisionTarget({
  decision,
  proposed,
}: {
  decision: Decision;
  proposed?: PlanPreview;
}) {
  const load = useCallback(
    async (signal: AbortSignal) => {
      if (decision.decisionType === 'MEMORY_CHANGE' && decision.targetId) {
        const memory = await memoryApi.detail(decision.targetId, signal);
        return memory.id === decision.targetId &&
          memory.version === decision.targetVersion
          ? { memory }
          : null;
      }
      if (decision.decisionType === 'PLAN_UPDATE') {
        const plan = parsePlanPreview(decision.payload);
        if (!plan) return null;
        const target = await healthApi.planByWeek(plan.weekStartDate, signal);
        return String(target.id) === decision.targetId &&
          target.version === decision.targetVersion &&
          target.status === 'DRAFT'
          ? {
              plan: {
                weekStartDate: target.weekStartDate,
                items: target.items.map((item) => ({
                  ...item,
                  description: item.description ?? undefined,
                })),
              },
            }
          : null;
      }
      return null;
    },
    [decision],
  );
  const target = useResource(load);
  const changes =
    target.data?.plan && proposed
      ? comparePlanItems(target.data.plan, proposed)
      : undefined;
  return (
    <>
      <ErrorNotice error={target.error} retry={target.reload} />
      {target.loading && <Loading />}
      {target.data === null && <p>原版本已不可用，无法对比调整前的内容。</p>}
      {target.data?.memory && (
        <div className="management-row">
          <strong>
            调整前 · {memoryCategories[target.data.memory.category]}
          </strong>
          <p className="management-content">{target.data.memory.content}</p>
          {target.data.memory.observedDate && (
            <small>{target.data.memory.observedDate}</small>
          )}
        </div>
      )}
      {target.data?.plan && (
        <PlanPreviewCard
          plan={target.data.plan}
          label="调整前的草稿"
          preview={false}
        />
      )}
      {changes &&
        (changes.added.length ||
        changes.removed.length ||
        changes.changed.length ? (
          <ul>
            {!!changes.added.length && <li>新增 {changes.added.join('、')}</li>}
            {!!changes.removed.length && (
              <li>移除 {changes.removed.join('、')}</li>
            )}
            {!!changes.changed.length && (
              <li>变更 {changes.changed.join('、')}</li>
            )}
          </ul>
        ) : (
          <p>候选与原草稿的任务内容相同。</p>
        ))}
    </>
  );
}

export function DecisionCard({
  item,
  onResolved,
  onResumed,
  allowResume = false,
  disabled = false,
}: {
  item: Decision;
  onResolved?: (decision: Decision) => void;
  onResumed?: () => void;
  allowResume?: boolean;
  disabled?: boolean;
}) {
  const [updated, setUpdated] = useState<Decision>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError>();
  const [notice, setNotice] = useState('');
  const [needsRefresh, setNeedsRefresh] = useState(false);
  const [resumeChecked, setResumeChecked] = useState(false);
  const lock = useRef(false);
  const decision =
    updated && updated.version >= item.version && updated.id === item.id
      ? updated
      : item;
  const memory =
    decision.decisionType === 'MEMORY_CHANGE' ? decision.payload : null;
  const plan =
    decision.decisionType === 'PLAN_CREATE' ||
    decision.decisionType === 'PLAN_UPDATE'
      ? parsePlanPreview(decision.payload)
      : undefined;
  const pending = decision.status === 'PENDING';
  const expired = decision.status === 'EXPIRED' && !decision.resolvedAt;
  async function run(action: 'approve' | 'reject' | 'resume' | 'refresh') {
    if (lock.current || disabled) return;
    lock.current = true;
    setBusy(true);
    setError(undefined);
    setNotice('');
    const generation = useSession.getState().generation;
    try {
      if (action === 'resume') {
        const message = await decisionApi.resume(decision.id);
        if (useSession.getState().generation !== generation) return;
        setResumeChecked(true);
        setNotice(
          message
            ? '已取得 Agent 的恢复回复。'
            : '服务端没有返回新的恢复回复，请查看会话历史。',
        );
        onResumed?.();
      } else {
        const result =
          action === 'refresh'
            ? await decisionApi.detail(decision.id)
            : await decisionApi.resolve(decision.id, decision.version, action);
        if (useSession.getState().generation !== generation) return;
        setUpdated(result);
        setNeedsRefresh(false);
        if (result.status !== 'PENDING') onResolved?.(result);
      }
    } catch (failure) {
      if (useSession.getState().generation !== generation) return;
      setError(toApiError(failure));
      if (action === 'approve' || action === 'reject') setNeedsRefresh(true);
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  return (
    <section className="decision-card management-stack" aria-label="业务审批">
      <div className="management-heading">
        <strong>{decision.title}</strong>
        <Tag color={pending ? 'gold' : undefined}>
          {statuses[decision.status]}
        </Tag>
      </div>
      {decision.reason && (
        <p className="management-content">{decision.reason}</p>
      )}
      {(pending || expired) && decision.targetId && (
        <DecisionTarget decision={decision} proposed={plan} />
      )}
      {memory && (
        <div className="management-row">
          <strong>
            {decision.targetId ? '拟修改内容' : '拟保存记忆'} ·{' '}
            {memoryCategories[memory.category]}
          </strong>
          <p className="management-content">{memory.content}</p>
          {memory.observedDate && <small>{memory.observedDate}</small>}
        </div>
      )}
      {plan && (
        <PlanPreviewCard
          plan={plan}
          label={pending ? '候选计划 · 待确认' : statuses[decision.status]}
          preview={pending}
        />
      )}
      {isPlanDecision(decision) && !plan && (
        <Alert type="warning" title="无法显示候选计划，请核对审批记录。" />
      )}
      <ErrorNotice
        error={error}
        retry={
          needsRefresh && !busy && !disabled
            ? () => void run('refresh')
            : undefined
        }
      />
      {notice && <p role="status">{notice}</p>}
      <Space wrap>
        {(pending || expired) && (memory || isPlanDecision(decision)) && (
          <>
            {pending && (memory || plan) && (
              <Popconfirm
                title={
                  memory ? '确认保存长期记忆？' : '确认并保存这份正式计划？'
                }
                okText="确认执行"
                cancelText="取消"
                onConfirm={() => run('approve')}
              >
                <Button
                  type="primary"
                  aria-label="确认审批"
                  loading={busy}
                  disabled={disabled || busy || needsRefresh}
                >
                  确认审批
                </Button>
              </Popconfirm>
            )}
            <Popconfirm
              title={expired ? '关闭这项已过期的审批？' : '拒绝本次审批？'}
              okText="确认关闭"
              cancelText="取消"
              onConfirm={() => run('reject')}
            >
              <Button disabled={disabled || busy || needsRefresh}>
                {expired ? '关闭过期审批' : '拒绝审批'}
              </Button>
            </Popconfirm>
          </>
        )}
        {allowResume && memory && !pending && !expired && !resumeChecked && (
          <Button
            aria-label="检查或重试 Agent 恢复"
            loading={busy}
            disabled={disabled || busy}
            onClick={() => void run('resume')}
          >
            检查或重试 Agent 恢复
          </Button>
        )}
      </Space>
    </section>
  );
}
