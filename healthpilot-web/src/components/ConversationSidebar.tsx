import { useState } from 'react';
import { Button, Input, Modal, Spin } from 'antd';
import {
  DeleteOutlined,
  EditOutlined,
  MenuFoldOutlined,
} from '@ant-design/icons';
import { useChat } from '../stores/chat';
import { ErrorNotice } from './Feedback';

function group(date: string) {
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const day = new Date(date);
  day.setHours(0, 0, 0, 0);
  const distance = Math.round((today.getTime() - day.getTime()) / 86400000);
  return distance <= 0
    ? '今天'
    : distance === 1
      ? '昨天'
      : distance < 7
        ? '近七天'
        : '更早';
}

export function ConversationSidebar({
  close,
  onSelect,
}: {
  close: () => void;
  onSelect: (id: string) => void;
}) {
  const chat = useChat();
  const [editing, setEditing] = useState<{ id: string; title: string } | null>(
    null,
  );
  const [deleting, setDeleting] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function rename() {
    if (!editing || busy || !editing.title.trim()) return;
    setBusy(true);
    await chat.rename(editing.id, editing.title.trim());
    setBusy(false);
    setEditing(null);
  }
  async function remove() {
    if (!deleting || busy) return;
    setBusy(true);
    await chat.remove(deleting);
    setBusy(false);
    setDeleting(null);
  }
  return (
    <aside className="history-sidebar" aria-label="历史会话">
      <header>
        <strong>历史会话</strong>
        <Button
          size="small"
          type="text"
          disabled={chat.listLoading}
          onClick={() => void chat.loadList()}
        >
          刷新
        </Button>
        <Button
          type="text"
          icon={<MenuFoldOutlined />}
          aria-label="收起历史会话"
          onClick={close}
        />
      </header>
      <ErrorNotice error={chat.listError} retry={() => void chat.loadList()} />
      <div className="history-list">
        {['今天', '昨天', '近七天', '更早'].map((label) => {
          const items = chat.conversations.filter(
            (item) => group(item.lastMessageAt ?? item.createdAt) === label,
          );
          if (!items.length) return null;
          return (
            <section key={label}>
              <h3>{label}</h3>
              {items.map((item) => (
                <div
                  className={
                    'history-row' +
                    (chat.threadId === item.threadId ? ' selected' : '')
                  }
                  key={item.threadId}
                >
                  <button
                    className="history-title"
                    title={item.title}
                    aria-current={
                      chat.threadId === item.threadId ? 'true' : undefined
                    }
                    disabled={
                      chat.pending && chat.pendingThread === item.threadId
                    }
                    onClick={() => onSelect(item.threadId)}
                  >
                    {item.title === '新会话' &&
                    chat.threadId === item.threadId &&
                    !chat.beforeId
                      ? chat.messages
                          .find((message) => message.role === 'user')
                          ?.text.slice(0, 32) || item.title
                      : item.title}
                  </button>
                  <Button
                    size="small"
                    type="text"
                    icon={<EditOutlined />}
                    aria-label={'重命名 ' + item.title}
                    onClick={() =>
                      setEditing({ id: item.threadId, title: item.title })
                    }
                  />
                  <Button
                    size="small"
                    type="text"
                    icon={<DeleteOutlined />}
                    aria-label={'删除 ' + item.title}
                    disabled={
                      chat.pending && chat.pendingThread === item.threadId
                    }
                    onClick={() => setDeleting(item.threadId)}
                  />
                </div>
              ))}
            </section>
          );
        })}
        {chat.listLoading && <Spin size="small" aria-label="读取历史会话" />}
        {!chat.listLoading && !chat.listError && !chat.conversations.length && (
          <p className="muted">暂无历史会话</p>
        )}
        {chat.listMore && (
          <Button
            block
            disabled={chat.listLoading}
            onClick={() => void chat.loadList(true)}
          >
            加载更多会话
          </Button>
        )}
      </div>
      <Modal
        title="重命名会话"
        open={!!editing}
        onCancel={() => setEditing(null)}
        onOk={() => void rename()}
        okText="保存标题"
        cancelText="取消"
        confirmLoading={busy}
        okButtonProps={{ disabled: !editing?.title.trim() }}
      >
        <Input
          aria-label="会话标题"
          maxLength={128}
          value={editing?.title ?? ''}
          onChange={(e) =>
            setEditing((item) =>
              item ? { ...item, title: e.target.value } : null,
            )
          }
        />
      </Modal>
      <Modal
        title="删除会话"
        open={!!deleting}
        onCancel={() => setDeleting(null)}
        onOk={() => void remove()}
        okText="删除"
        cancelText="取消"
        confirmLoading={busy}
        okButtonProps={{ danger: true }}
      >
        删除后，该会话将从历史列表移除。确定删除吗？
      </Modal>
    </aside>
  );
}
