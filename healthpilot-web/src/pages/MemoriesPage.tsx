import { useCallback, useState } from 'react';
import {
  Button,
  Form,
  Input,
  Modal,
  Popconfirm,
  Select,
  Space,
  Tag,
} from 'antd';
import { memoryApi } from '../api/healthManagement';
import { type ApiError, toApiError } from '../api/client';
import {
  EmptyState,
  ErrorNotice,
  Loading,
  PageHeading,
} from '../components/Feedback';
import { useResource } from '../hooks/useResource';
import type {
  Memory,
  MemoryCategory,
  MemoryFields,
  MemoryStatus,
  ResourceId,
} from '../types/healthManagement';
import { options } from '../utils/labels';
import {
  memoryCategories,
  memorySources,
  memoryStatuses,
} from '../utils/memoryLabels';

type MemoryForm = MemoryFields & { memoryKey: string };

function MemoryEditor({
  id,
  close,
  saved,
}: {
  id: ResourceId | null;
  close: () => void;
  saved: () => void;
}) {
  const load = useCallback(
    (signal: AbortSignal) =>
      id ? memoryApi.detail(id, signal) : Promise.resolve(null),
    [id],
  );
  const detail = useResource(load);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError>();
  async function submit(values: MemoryForm) {
    if (busy) return;
    const fields = {
      category: values.category,
      content: values.content.trim(),
      observedDate: values.observedDate || null,
    };
    setBusy(true);
    setError(undefined);
    try {
      if (detail.data)
        await memoryApi.update(detail.data.id, {
          ...fields,
          version: detail.data.version,
        });
      else
        await memoryApi.create({
          ...fields,
          memoryKey: values.memoryKey.trim(),
        });
      saved();
    } catch (failure) {
      setError(toApiError(failure));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal
      open
      title={id ? '查看或编辑记忆' : '添加长期记忆'}
      footer={null}
      closable={!busy}
      mask={{ closable: false }}
      keyboard={!busy}
      onCancel={close}
    >
      <ErrorNotice error={detail.error} retry={detail.reload} />
      <ErrorNotice
        error={error}
        retry={
          error?.status === 409 && id
            ? () => {
                setError(undefined);
                detail.reload();
              }
            : undefined
        }
      />
      {detail.loading && <Loading />}
      {detail.data !== undefined && (
        <Form<MemoryForm>
          layout="vertical"
          initialValues={detail.data ?? { category: 'OTHER' }}
          onFinish={submit}
          disabled={busy}
        >
          {detail.data ? (
            <p>
              标识 {detail.data.memoryKey} · {memorySources[detail.data.source]}{' '}
              · {memoryStatuses[detail.data.status]}
            </p>
          ) : (
            <Form.Item
              label="记忆标识"
              name="memoryKey"
              rules={[
                {
                  required: true,
                  max: 128,
                  pattern: /^[a-z0-9]+(?:[._-][a-z0-9]+)*$/,
                  message: '请输入小写字母或数字，可用点、连字符或下划线分隔。',
                },
              ]}
            >
              <Input placeholder="例如 sleep.preference" maxLength={128} />
            </Form.Item>
          )}
          <Form.Item label="分类" name="category" rules={[{ required: true }]}>
            <Select options={options(memoryCategories)} />
          </Form.Item>
          <Form.Item
            label="记忆内容"
            name="content"
            rules={[{ required: true, whitespace: true, max: 1000 }]}
          >
            <Input.TextArea rows={4} maxLength={1000} />
          </Form.Item>
          <Form.Item label="观察日期" name="observedDate">
            <Input type="date" />
          </Form.Item>
          <Button htmlType="submit" type="primary" loading={busy}>
            保存记忆
          </Button>
        </Form>
      )}
    </Modal>
  );
}

export default function MemoriesPage() {
  const [category, setCategory] = useState<MemoryCategory>();
  const [status, setStatus] = useState<MemoryStatus>();
  const [page, setPage] = useState(0);
  const [editor, setEditor] = useState<ResourceId | null>();
  const [busy, setBusy] = useState<ResourceId>();
  const [error, setError] = useState<ApiError>();
  const load = useCallback(
    (signal: AbortSignal) =>
      memoryApi.list({ category, status, page, size: 10 }, signal),
    [category, status, page],
  );
  const list = useResource(load);
  function refresh() {
    setPage(0);
    list.reload();
  }
  async function mutate(memory: Memory, remove: boolean) {
    if (busy) return;
    setBusy(memory.id);
    setError(undefined);
    try {
      if (remove) await memoryApi.remove(memory.id, memory.version);
      else
        await memoryApi.setActive(
          memory.id,
          memory.version,
          memory.status === 'INACTIVE',
        );
      refresh();
    } catch (failure) {
      const problem = toApiError(failure);
      setError(problem);
      if (problem.status === 409) list.reload();
    } finally {
      setBusy(undefined);
    }
  }
  return (
    <div className="page-stack">
      <PageHeading
        eyebrow="LONG-TERM MEMORY"
        title="长期记忆"
        description="管理已保存的健康限制、偏好和生活习惯。待审批的候选记录可在原 AI 会话中处理。"
        action={
          <Button type="primary" onClick={() => setEditor(null)}>
            添加记忆
          </Button>
        }
      />
      <section className="panel form-panel management-stack">
        <Space wrap>
          <Select
            aria-label="筛选记忆分类"
            className="management-filter"
            placeholder="全部分类"
            allowClear
            value={category}
            options={options(memoryCategories)}
            onChange={(value) => {
              setCategory(value);
              setPage(0);
            }}
          />
          <Select
            aria-label="筛选记忆状态"
            className="management-filter"
            placeholder="全部状态"
            allowClear
            value={status}
            options={options(memoryStatuses)}
            onChange={(value) => {
              setStatus(value);
              setPage(0);
            }}
          />
        </Space>
        <ErrorNotice error={list.error} retry={list.reload} />
        <ErrorNotice error={error} />
        {list.loading && <Loading />}
        {list.data?.memories.length === 0 && (
          <EmptyState title="没有符合条件的正式记忆" />
        )}
        {list.data?.memories.map((memory) => (
          <article className="management-row" key={memory.id}>
            <Space wrap>
              <strong>{memoryCategories[memory.category]}</strong>
              <Tag>{memoryStatuses[memory.status]}</Tag>
            </Space>
            <p className="management-content">{memory.content}</p>
            <small>
              {memorySources[memory.source]}
              {memory.observedDate && ` · ${memory.observedDate}`}
            </small>
            <Space wrap>
              <Button onClick={() => setEditor(memory.id)} disabled={!!busy}>
                查看或编辑
              </Button>
              <Button
                onClick={() => void mutate(memory, false)}
                disabled={!!busy}
              >
                {memory.status === 'ACTIVE' ? '停用记忆' : '重新启用'}
              </Button>
              <Popconfirm
                title="删除这条长期记忆？"
                okText="删除"
                cancelText="取消"
                onConfirm={() => mutate(memory, true)}
              >
                <Button danger disabled={!!busy}>
                  删除
                </Button>
              </Popconfirm>
            </Space>
          </article>
        ))}
        <Space wrap>
          {page > 0 && (
            <Button disabled={list.loading} onClick={() => setPage(page - 1)}>
              上一页
            </Button>
          )}
          {list.data?.hasNext && (
            <Button onClick={() => setPage(page + 1)}>下一页</Button>
          )}
        </Space>
      </section>
      {editor !== undefined && (
        <MemoryEditor
          id={editor}
          close={() => setEditor(undefined)}
          saved={() => {
            setEditor(undefined);
            refresh();
          }}
        />
      )}
    </div>
  );
}
