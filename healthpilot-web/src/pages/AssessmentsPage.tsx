import { useCallback, useState } from 'react';
import {
  Alert,
  App,
  Button,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Tag,
} from 'antd';
import { PlusOutlined } from '@ant-design/icons';
import { healthApi } from '../api/services';
import { isCanceled, toApiError } from '../api/client';
import type { ApiError } from '../api/client';
import type { Assessment, Feedback, Metrics } from '../types/api';
import { useResource } from '../hooks/useResource';
import {
  EmptyState,
  ErrorNotice,
  Loading,
  PageHeading,
} from '../components/Feedback';
import { isMonday, localDate, monday, weeksAgo } from '../utils/date';
import { options } from '../utils/labels';

const executionLabels = {
  all: '全部完成',
  most: '大部分完成',
  few: '少量完成',
};
const sleepLabels = { better: '比之前好', same: '基本不变', worse: '比之前差' };
const feelingLabels = { good: '不错', normal: '一般', bad: '不太好' };
const metricFields: {
  name: keyof Metrics;
  label: string;
  min: number;
  max: number;
  precision: number;
}[] = [
  {
    name: 'weightKg',
    label: '体重（千克）',
    min: 0.01,
    max: 9999.99,
    precision: 2,
  },
  {
    name: 'avgSleepMinutes',
    label: '平均睡眠（分钟 / 天）',
    min: 0,
    max: 1440,
    precision: 0,
  },
  {
    name: 'activityMinutes',
    label: '活动时长（分钟 / 周）',
    min: 0,
    max: 10080,
    precision: 0,
  },
  {
    name: 'sleepQuality',
    label: '睡眠质量（1–5）',
    min: 1,
    max: 5,
    precision: 0,
  },
  { name: 'moodScore', label: '心情评分（1–5）', min: 1, max: 5, precision: 0 },
  {
    name: 'stressScore',
    label: '压力评分（1–5）',
    min: 1,
    max: 5,
    precision: 0,
  },
  {
    name: 'dietQuality',
    label: '饮食质量（1–5）',
    min: 1,
    max: 5,
    precision: 0,
  },
];
interface Values {
  weekStartDate: string;
  feedback: Feedback;
  healthSnapshot: Metrics;
}
function AssessmentEditor({
  existing,
  close,
  saved,
}: {
  existing: Assessment | null;
  close: () => void;
  saved: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError>();
  async function submit(values: Values) {
    if (busy) return;
    setBusy(true);
    setError(undefined);
    const feedback = { ...values.feedback };
    const metrics = { ...values.healthSnapshot };
    const clear: string[] = [];
    if (!feedback.note?.trim()) {
      delete feedback.note;
      if (existing) clear.push('note');
    }
    for (const field of metricFields) {
      if (metrics[field.name] == null) {
        delete metrics[field.name];
        if (existing) clear.push(field.name);
      }
    }
    try {
      await healthApi.saveAssessment(
        values.weekStartDate,
        feedback,
        metrics,
        existing || undefined,
        clear,
      );
      saved();
    } catch (problem) {
      if (!isCanceled(problem)) setError(toApiError(problem));
    } finally {
      setBusy(false);
    }
  }
  const initial: Partial<Values> = existing
    ? {
        weekStartDate: existing.weekStartDate,
        feedback: {
          execution: existing.feedback.execution,
          sleep: existing.feedback.sleep,
          feeling: existing.feedback.feeling,
          note: existing.feedback.note,
        },
        healthSnapshot: Object.fromEntries(
          metricFields.map((field) => [
            field.name,
            existing.healthSnapshot[field.name],
          ]),
        ),
      }
    : { weekStartDate: weeksAgo(1), healthSnapshot: {} };
  return (
    <Modal
      open
      title={existing ? '编辑每周评估' : '回顾过去的一周'}
      footer={null}
      width={680}
      onCancel={() => {
        if (!busy) close();
      }}
      destroyOnHidden
    >
      <ErrorNotice error={error} />
      <Form<Values>
        layout="vertical"
        initialValues={initial}
        onFinish={(values) => void submit(values)}
      >
        <Form.Item
          name="weekStartDate"
          label="评估周的周一"
          rules={[
            { required: true, message: '请选择周一' },
            {
              validator: (_, value: string) =>
                isMonday(value)
                  ? Promise.resolve()
                  : Promise.reject(new Error('请选择星期一')),
            },
          ]}
          extra="只能新建已经结束的一周；具体以健康画像时区和服务器校验为准。"
        >
          {/* 浏览器与画像时区可能跨周；周是否结束由服务端按画像时区判断。 */}
          <Input type="date" disabled={Boolean(existing)} />
        </Form.Item>
        <div className="form-grid">
          <Form.Item
            name={['feedback', 'execution']}
            label="计划执行情况"
            rules={[{ required: true }]}
          >
            <Select options={options(executionLabels)} />
          </Form.Item>
          <Form.Item
            name={['feedback', 'sleep']}
            label="睡眠变化"
            rules={[{ required: true }]}
          >
            <Select options={options(sleepLabels)} />
          </Form.Item>
          <Form.Item
            name={['feedback', 'feeling']}
            label="整体感受"
            rules={[{ required: true }]}
          >
            <Select options={options(feelingLabels)} />
          </Form.Item>
        </div>
        <Form.Item name={['feedback', 'note']} label="想补充的话">
          <Input.TextArea rows={3} maxLength={1000} />
        </Form.Item>
        <h3>
          健康指标 <span className="muted small">可选，按实际情况填写</span>
        </h3>
        <div className="form-grid">
          {metricFields.map((field) => (
            <Form.Item
              key={field.name}
              name={['healthSnapshot', field.name]}
              label={field.label}
            >
              <InputNumber
                min={field.min}
                max={field.max}
                precision={field.precision}
              />
            </Form.Item>
          ))}
        </div>
        <div className="form-actions">
          <Button onClick={close} disabled={busy}>
            取消
          </Button>
          <Button type="primary" htmlType="submit" loading={busy}>
            保存本周评估
          </Button>
        </div>
        {error?.status === 409 && (
          <p>记录已变化，请关闭窗口并重新加载后编辑。</p>
        )}
      </Form>
    </Modal>
  );
}
export default function AssessmentsPage() {
  const [range, setRange] = useState({ start: weeksAgo(12), end: localDate() });
  const loader = useCallback(
    (signal: AbortSignal) =>
      healthApi.assessments(range.start, range.end, signal),
    [range],
  );
  const state = useResource(loader);
  const [editing, setEditing] = useState<Assessment | null | undefined>();
  const { message } = App.useApp();
  return (
    <div className="page-stack">
      <PageHeading
        eyebrow="REFLECT, THEN RESET"
        title="每周健康评估"
        description="回顾执行、睡眠与感受，为下一周留一点调整的空间。"
        action={
          <Button
            aria-label="填写每周评估"
            type="primary"
            icon={<PlusOutlined />}
            onClick={() => setEditing(null)}
          >
            填写每周评估
          </Button>
        }
      />
      <Alert
        type="info"
        showIcon
        title="每周一次，真实记录"
        description="请先建立健康画像，再记录已经结束的周。评分为主观反馈，不是医疗量表。"
      />
      <Form
        className="range-form"
        layout="inline"
        initialValues={range}
        onFinish={(values: { start: string; end: string }) => setRange(values)}
      >
        <Form.Item name="start" label="开始日期" rules={[{ required: true }]}>
          <Input type="date" />
        </Form.Item>
        <Form.Item
          name="end"
          label="结束日期"
          dependencies={['start']}
          rules={[
            { required: true },
            ({ getFieldValue }) => ({
              validator: (_, value: string) => {
                const diff =
                  Date.parse(value) -
                  Date.parse(String(getFieldValue('start')));
                return diff >= 0 && diff <= 366 * 86400000
                  ? Promise.resolve()
                  : Promise.reject(new Error('请选择有效范围，最多 366 天'));
              },
            }),
          ]}
        >
          <Input type="date" />
        </Form.Item>
        <Button htmlType="submit">查询</Button>
      </Form>
      <ErrorNotice error={state.error} retry={state.reload} />
      {state.loading ? (
        <Loading />
      ) : (
        state.data &&
        (state.data.length ? (
          <div className="assessment-list">
            {state.data.map((item) => (
              <article
                className="panel assessment-card"
                key={item.weekStartDate}
              >
                <div>
                  <span className="eyebrow">WEEKLY REFLECTION</span>
                  <h2>
                    {item.weekStartDate} — {item.weekEndDate}
                  </h2>
                  <div className="feedback-tags">
                    <Tag>执行：{executionLabels[item.feedback.execution]}</Tag>
                    <Tag>睡眠：{sleepLabels[item.feedback.sleep]}</Tag>
                    <Tag>感受：{feelingLabels[item.feedback.feeling]}</Tag>
                  </div>
                  {item.feedback.note && <p>{item.feedback.note}</p>}
                  <div className="metrics-summary">
                    {metricFields
                      .filter(
                        (field) => item.healthSnapshot[field.name] != null,
                      )
                      .map((field) => (
                        <span key={field.name}>
                          {field.label}：
                          <strong>{item.healthSnapshot[field.name]}</strong>
                        </span>
                      ))}
                  </div>
                </div>
                <Button onClick={() => setEditing(item)}>编辑评估</Button>
              </article>
            ))}
          </div>
        ) : (
          <section className="panel">
            <EmptyState title="所选日期内还没有评估">
              <p className="muted">
                从回顾上一个完整周开始。当前周开始于 {monday()}。
              </p>
            </EmptyState>
          </section>
        ))
      )}
      {editing !== undefined && (
        <AssessmentEditor
          existing={editing}
          close={() => setEditing(undefined)}
          saved={() => {
            setEditing(undefined);
            state.reload();
            void message.success('每周评估已保存');
          }}
        />
      )}
    </div>
  );
}
