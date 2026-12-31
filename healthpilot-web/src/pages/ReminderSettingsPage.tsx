import { useState } from 'react';
import { Alert, Button, Form, Input, Switch } from 'antd';
import { Link } from 'react-router';
import { reminderSettingsApi } from '../api/healthManagement';
import { type ApiError, toApiError } from '../api/client';
import { ErrorNotice, Loading, PageHeading } from '../components/Feedback';
import { useResource } from '../hooks/useResource';
import type {
  ReminderSettings,
  ReminderSettingsInput,
} from '../types/healthManagement';

const times = [
  ['bodyTime', '身体活动'],
  ['mentalTime', '心理健康'],
  ['dietTime', '饮食'],
  ['sleepTime', '睡眠'],
  ['goalTime', '目标'],
] as const;

function SettingsForm({
  settings,
  reload,
}: {
  settings: ReminderSettings;
  reload: () => void;
}) {
  const [error, setError] = useState<ApiError>();
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState<ReminderSettings>();
  const current = saved ?? settings;
  const [form] = Form.useForm<ReminderSettingsInput>();
  const clockInputs = Object.fromEntries(
    times.map(([key]) => [key, current[key]?.slice(0, 5)]),
  );
  async function submit(values: ReminderSettingsInput) {
    if (busy) return;
    setBusy(true);
    setError(undefined);
    try {
      setSaved(
        await reminderSettingsApi.save({
          enabled: values.enabled,
          timezoneId: values.timezoneId?.trim() || null,
          bodyTime: values.bodyTime || null,
          mentalTime: values.mentalTime || null,
          dietTime: values.dietTime || null,
          sleepTime: values.sleepTime || null,
          goalTime: values.goalTime || null,
          version: current.version,
        }),
      );
    } catch (failure) {
      setError(toApiError(failure));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="panel form-panel management-stack">
      <p>
        当前生效时区 {current.effectiveTimezoneId || '尚未确定'}。留空时使用
        <Link to="/profile#location">已保存的所在地</Link>时区。
      </p>
      <ErrorNotice
        error={error}
        retry={error?.status === 409 ? reload : undefined}
      />
      {saved && !error && <Alert type="success" title="提醒设置已保存" />}
      <Form
        form={form}
        layout="vertical"
        initialValues={{ ...current, ...clockInputs }}
        onFinish={submit}
        disabled={busy}
      >
        <Form.Item name="enabled" label="启用健康提醒" valuePropName="checked">
          <Switch />
        </Form.Item>
        <Form.Item
          name="timezoneId"
          label="手动时区"
          rules={[
            { max: 128 },
            {
              validator: async (_, value?: string | null) => {
                if (!value?.trim()) return;
                try {
                  new Intl.DateTimeFormat('zh-CN', { timeZone: value.trim() });
                } catch {
                  throw new Error('请输入有效时区，例如 Asia/Shanghai。');
                }
              },
            },
          ]}
        >
          <Input placeholder="跟随所在地" allowClear />
        </Form.Item>
        <p>某项时间留空时，不安排该分类的提醒。</p>
        <div className="form-grid">
          {times.map(([key, label]) => (
            <Form.Item key={key} name={key} label={label}>
              <Input type="time" />
            </Form.Item>
          ))}
        </div>
        <Button type="primary" htmlType="submit" loading={busy}>
          保存提醒设置
        </Button>
      </Form>
    </section>
  );
}

export default function ReminderSettingsPage() {
  const settings = useResource(reminderSettingsApi.get);
  return (
    <div className="page-stack">
      <PageHeading
        eyebrow="HEALTH REMINDERS"
        title="提醒设置"
        description="选择接收站内健康任务提醒的时间。"
      />
      <ErrorNotice error={settings.error} retry={settings.reload} />
      {settings.loading && <Loading />}
      {settings.data && (
        <SettingsForm settings={settings.data} reload={settings.reload} />
      )}
    </div>
  );
}
