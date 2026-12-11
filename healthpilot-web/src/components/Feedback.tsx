import { Alert, Button, Empty, Spin } from 'antd';
import type { ReactNode } from 'react';
import type { ApiError } from '../api/client';

export function ErrorNotice({
  error,
  retry,
}: {
  error?: ApiError | null;
  retry?: () => void;
}) {
  if (!error) return null;
  return (
    <Alert
      type="error"
      showIcon
      title={error.message}
      description={
        error.retryAfter !== undefined
          ? `请在约 ${error.retryAfter} 秒后重试。`
          : undefined
      }
      action={
        retry ? (
          <Button size="small" onClick={retry}>
            重新加载
          </Button>
        ) : undefined
      }
    />
  );
}
export function PageHeading({
  eyebrow,
  title,
  description,
  action,
}: {
  eyebrow: string;
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <header className="page-heading">
      <div>
        <span className="eyebrow">{eyebrow}</span>
        <h1>{title}</h1>
        <p>{description}</p>
      </div>
      {action}
    </header>
  );
}
export function Loading() {
  return (
    <div className="state-block" role="status">
      <Spin />
      <p>正在读取你的健康信息…</p>
    </div>
  );
}
export function EmptyState({
  title,
  children,
}: {
  title: string;
  children?: ReactNode;
}) {
  return (
    <div className="state-block">
      <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={title}>
        {children}
      </Empty>
    </div>
  );
}
