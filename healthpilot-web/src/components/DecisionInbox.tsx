import { useCallback, useState } from 'react';
import { Button, Space } from 'antd';
import { Link } from 'react-router';
import { decisionApi } from '../api/healthManagement';
import { useResource } from '../hooks/useResource';
import { DecisionCard } from './DecisionCard';
import { isPlanDecision } from '../utils/decisions';
import { EmptyState, ErrorNotice, Loading } from './Feedback';

export function DecisionInbox({
  plansOnly = false,
  onPlanResolved,
}: {
  plansOnly?: boolean;
  onPlanResolved?: () => void;
}) {
  const [page, setPage] = useState(0);
  const load = useCallback(
    (signal: AbortSignal) =>
      decisionApi.list({ status: 'PENDING', page, size: 10 }, signal),
    [page],
  );
  const inbox = useResource(load);
  const decisions = inbox.data?.decisions.filter(
    (decision) => !plansOnly || isPlanDecision(decision),
  );
  return (
    <section className="panel form-panel management-stack">
      <h2>{plansOnly ? '待处理的计划审批' : '待处理的审批'}</h2>
      <ErrorNotice error={inbox.error} retry={inbox.reload} />
      {inbox.loading && <Loading />}
      {decisions?.length === 0 && (
        <EmptyState
          title={plansOnly ? '本页没有待处理的计划审批' : '没有待处理的审批'}
        />
      )}
      {decisions?.map((decision) =>
        isPlanDecision(decision) && plansOnly ? (
          <DecisionCard
            key={decision.id}
            item={decision}
            onResolved={() => {
              inbox.reload();
              onPlanResolved?.();
            }}
          />
        ) : (
          <div className="management-heading management-row" key={decision.id}>
            <strong>{decision.title}</strong>
            <Link to={isPlanDecision(decision) ? '/plans' : '/chat'}>
              {isPlanDecision(decision) ? '查看计划审批' : '前往历史会话处理'}
            </Link>
          </div>
        ),
      )}
      <Space wrap>
        {page > 0 && (
          <Button disabled={inbox.loading} onClick={() => setPage(page - 1)}>
            上一页
          </Button>
        )}
        {inbox.data?.hasNext && (
          <Button onClick={() => setPage(page + 1)}>下一页</Button>
        )}
      </Space>
    </section>
  );
}
