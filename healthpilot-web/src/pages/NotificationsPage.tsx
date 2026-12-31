import { useCallback, useState } from 'react';
import { Button, Popconfirm, Segmented, Space, Tag } from 'antd';
import { Link } from 'react-router';
import { notificationApi } from '../api/healthManagement';
import { type ApiError, toApiError } from '../api/client';
import {
  EmptyState,
  ErrorNotice,
  Loading,
  PageHeading,
} from '../components/Feedback';
import { useResource } from '../hooks/useResource';
import { useNotifications } from '../stores/notifications';
import { useSession } from '../stores/session';
import type { NotificationType, ResourceId } from '../types/healthManagement';

const kinds: Record<NotificationType, string> = {
  TASK_REMINDER: '任务提醒',
  ENVIRONMENT_CAUTION: '环境提示',
  ENVIRONMENT_UNAVAILABLE: '环境数据暂不可用',
};

export default function NotificationsPage() {
  const [filter, setFilter] = useState<'all' | 'unread'>('all');
  const [cursors, setCursors] = useState<ResourceId[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError>();
  const beforeId = cursors.at(-1);
  const load = useCallback(
    (signal: AbortSignal) =>
      notificationApi.list(
        { beforeId, unreadOnly: filter === 'unread', limit: 15 },
        signal,
      ),
    [filter, beforeId],
  );
  const list = useResource(load);
  async function read(id: ResourceId, batch: boolean) {
    if (busy) return;
    setBusy(true);
    setError(undefined);
    const generation = useSession.getState().generation;
    try {
      if (batch) await notificationApi.markAllRead(id);
      else await notificationApi.markRead(id);
      if (useSession.getState().generation !== generation) return;
      list.reload();
      useNotifications.getState().refresh();
    } catch (failure) {
      if (useSession.getState().generation === generation)
        setError(toApiError(failure));
    } finally {
      setBusy(false);
    }
  }
  const latest = list.data?.notifications[0];
  const next = list.data?.nextBeforeId;
  return (
    <div className="page-stack">
      <PageHeading
        eyebrow="YOUR INBOX"
        title="通知中心"
        description="查看健康任务提醒及随提醒生成的环境提示。"
        action={<Link to="/reminders">调整提醒设置</Link>}
      />
      <section className="panel form-panel management-stack">
        <div className="management-heading">
          <Segmented<'all' | 'unread'>
            value={filter}
            disabled={busy}
            options={[
              { value: 'all', label: '全部通知' },
              { value: 'unread', label: '未读通知' },
            ]}
            onChange={(value) => {
              setFilter(value);
              setCursors([]);
            }}
          />
          {list.data && <span>{list.data.unreadCount} 条未读</span>}
          {latest && !beforeId && list.data!.unreadCount > 0 && (
            <Popconfirm
              title="将列表顶部及更早的通知全部标为已读？"
              okText="标为已读"
              cancelText="取消"
              onConfirm={() => read(latest.id, true)}
            >
              <Button disabled={busy}>批量标为已读</Button>
            </Popconfirm>
          )}
        </div>
        <ErrorNotice error={list.error} retry={list.reload} />
        <ErrorNotice error={error} />
        {list.loading && <Loading />}
        {list.data?.notifications.length === 0 && (
          <EmptyState
            title={filter === 'unread' ? '本页没有未读通知' : '本页没有通知'}
          />
        )}
        {list.data?.notifications.map((notification) => (
          <article className="management-row" key={notification.id}>
            <div className="management-heading">
              <strong>{notification.title}</strong>
              <Space wrap>
                <Tag>{kinds[notification.notificationType] ?? '健康通知'}</Tag>
                {!notification.read && <Tag color="cyan">未读</Tag>}
              </Space>
            </div>
            <p className="management-content">{notification.content}</p>
            <time dateTime={notification.createdAt}>
              {new Date(notification.createdAt).toLocaleString('zh-CN')}
            </time>
            {!notification.read && (
              <Button
                disabled={busy}
                onClick={() => void read(notification.id, false)}
              >
                标为已读
              </Button>
            )}
          </article>
        ))}
        <Space wrap>
          {!!beforeId && (
            <Button
              disabled={busy || list.loading}
              onClick={() => setCursors(cursors.slice(0, -1))}
            >
              上一页
            </Button>
          )}
          {list.data?.hasNext && next && (
            <Button
              disabled={busy}
              onClick={() => setCursors([...cursors, next])}
            >
              更早的通知
            </Button>
          )}
        </Space>
      </section>
    </div>
  );
}
