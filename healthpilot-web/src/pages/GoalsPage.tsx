import { useState } from 'react';
import {
  App,
  Button,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Tag,
} from 'antd';
import { PlusOutlined, FlagOutlined } from '@ant-design/icons';
import { healthApi } from '../api/services';
import { isCanceled, toApiError } from '../api/client';
import type { ApiError } from '../api/client';
import { useResource } from '../hooks/useResource';
import {
  EmptyState,
  ErrorNotice,
  Loading,
  PageHeading,
} from '../components/Feedback';
import { goalLabels, options, statusLabels } from '../utils/labels';
import type { Goal, GoalInput, GoalStatus } from '../types/api';

interface GoalValues extends GoalInput {
  status?: GoalStatus;
}
function GoalEditor({
  goal,
  close,
  saved,
}: {
  goal: Goal | null;
  close: () => void;
  saved: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError>();
  const [form] = Form.useForm<GoalValues>();
  async function submit(values: GoalValues) {
    if (busy) return;
    setBusy(true);
    setError(undefined);
    const data: GoalValues & { version?: number; clearFields?: string[] } = {
      ...values,
    };
    if (goal) {
      data.version = goal.version;
      data.clearFields = [];
      if (!data.description) {
        delete data.description;
        data.clearFields.push('description');
      }
      if (!data.targetDate) {
        delete data.targetDate;
        data.clearFields.push('targetDate');
      }
      if (data.targetValue == null && !data.targetUnit) {
        delete data.targetValue;
        delete data.targetUnit;
        data.clearFields.push('target');
      }
    }
    try {
      await healthApi.saveGoal(data, goal?.id);
      saved();
    } catch (problem) {
      if (!isCanceled(problem)) setError(toApiError(problem));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal
      open
      title={goal ? '编辑健康目标' : '设定一个小目标'}
      onCancel={() => {
        if (!busy) close();
      }}
      footer={null}
      destroyOnHidden
    >
      <ErrorNotice error={error} />
      <Form
        form={form}
        layout="vertical"
        initialValues={goal || { category: 'BODY' }}
        onFinish={(values) => void submit(values)}
      >
        <div className="form-grid">
          <Form.Item
            name="category"
            label="目标类别"
            rules={[{ required: true }]}
          >
            <Select options={options(goalLabels)} />
          </Form.Item>
          {goal && (
            <Form.Item name="status" label="状态">
              <Select options={options(statusLabels)} />
            </Form.Item>
          )}
        </div>
        <Form.Item
          name="title"
          label="目标名称"
          rules={[
            { required: true, whitespace: true, message: '请输入目标名称' },
            { max: 120 },
          ]}
        >
          <Input maxLength={120} placeholder="例如：建立稳定的睡眠节奏" />
        </Form.Item>
        <Form.Item name="description" label="目标说明">
          <Input.TextArea rows={3} maxLength={1000} />
        </Form.Item>
        <div className="form-grid">
          <Form.Item
            name="targetValue"
            label="目标数值（可选）"
            dependencies={['targetUnit']}
            rules={[
              {
                validator: (_, value: number | null) =>
                  (value != null) === Boolean(form.getFieldValue('targetUnit'))
                    ? Promise.resolve()
                    : Promise.reject(new Error('数值和单位需同时填写或清空')),
              },
            ]}
          >
            <InputNumber min={0} max={99999999.99} precision={2} />
          </Form.Item>
          <Form.Item
            name="targetUnit"
            label="单位（可选）"
            rules={[{ max: 20 }]}
          >
            <Input maxLength={20} placeholder="例如：分钟 / 周" />
          </Form.Item>
        </div>
        <Form.Item name="targetDate" label="目标日期（可选）">
          <Input type="date" />
        </Form.Item>
        <div className="form-actions">
          <Button onClick={close} disabled={busy}>
            取消
          </Button>
          <Button type="primary" htmlType="submit" loading={busy}>
            保存目标
          </Button>
        </div>
        {error?.status === 409 && (
          <p className="muted">目标已发生变化，请关闭窗口并重新加载后编辑。</p>
        )}
      </Form>
    </Modal>
  );
}
export default function GoalsPage() {
  const state = useResource(healthApi.goals);
  const [editing, setEditing] = useState<Goal | null | undefined>(undefined);
  const { message } = App.useApp();
  return (
    <div className="page-stack">
      <PageHeading
        eyebrow="SMALL GOALS, REAL CHANGE"
        title="健康目标"
        description="为自己设定可持续的方向，让每一小步都有意义。"
        action={
          <Button
            type="primary"
            icon={<PlusOutlined />}
            onClick={() => setEditing(null)}
          >
            新建目标
          </Button>
        }
      />
      <ErrorNotice error={state.error} retry={state.reload} />
      {state.loading ? (
        <Loading />
      ) : (
        state.data &&
        (state.data.length ? (
          <div className="goal-grid">
            {state.data.map((goal) => (
              <article className="panel goal-card" key={goal.id}>
                <div className="goal-top">
                  <span className="summary-icon">
                    <FlagOutlined />
                  </span>
                  <Tag color={goal.status === 'ACTIVE' ? 'cyan' : 'default'}>
                    {statusLabels[goal.status]}
                  </Tag>
                </div>
                <span className="eyebrow">{goalLabels[goal.category]}</span>
                <h2>{goal.title}</h2>
                <p>{goal.description || '还没有补充目标说明。'}</p>
                {goal.targetValue != null && (
                  <strong className="goal-value">
                    {goal.targetValue} <small>{goal.targetUnit}</small>
                  </strong>
                )}
                <div className="goal-footer">
                  <span>
                    {goal.targetDate
                      ? `目标日期 ${goal.targetDate}`
                      : '按自己的节奏进行'}
                  </span>
                  <Button
                    aria-label="编辑"
                    size="small"
                    disabled={['COMPLETED', 'CANCELLED'].includes(goal.status)}
                    onClick={() => setEditing(goal)}
                  >
                    编辑
                  </Button>
                </div>
              </article>
            ))}
          </div>
        ) : (
          <section className="panel">
            <EmptyState title="还没有健康目标">
              <Button onClick={() => setEditing(null)}>设定第一个目标</Button>
            </EmptyState>
          </section>
        ))
      )}
      {editing !== undefined && (
        <GoalEditor
          goal={editing}
          close={() => setEditing(undefined)}
          saved={() => {
            setEditing(undefined);
            state.reload();
            void message.success('目标已保存');
          }}
        />
      )}
    </div>
  );
}
