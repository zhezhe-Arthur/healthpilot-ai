import { useState } from 'react';
import { Alert, App, Button, Form, Input, InputNumber, Select } from 'antd';
import { healthApi } from '../api/services';
import { ApiError, isCanceled, toApiError } from '../api/client';
import { useResource } from '../hooks/useResource';
import { ErrorNotice, Loading, PageHeading } from '../components/Feedback';
import { LocationPanel } from '../components/LocationPanel';
import { activityLabels, options } from '../utils/labels';
import type { Profile, ProfileInput } from '../types/api';

async function loadProfile(signal: AbortSignal) {
  try {
    return await healthApi.profile(signal);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}
function ProfileForm({
  profile,
  saved,
}: {
  profile: Profile | null;
  saved: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError>();
  const { message } = App.useApp();
  async function submit(values: ProfileInput) {
    if (busy) return;
    setBusy(true);
    setError(undefined);
    const data: ProfileInput & { version?: number; clearFields?: string[] } = {
      ...values,
    };
    if (profile) {
      data.version = profile.version;
      data.clearFields = [];
      const keys = [
        'birthYear',
        'heightCm',
        'activityLevel',
        'sleepSchedule',
        'healthNotes',
      ] as const;
      for (const key of keys) {
        if (data[key] == null || data[key] === '') {
          data.clearFields.push(key);
          delete data[key];
        }
      }
    }
    try {
      await healthApi.saveProfile(data);
      void message.success('健康画像已保存');
      saved();
    } catch (problem) {
      if (!isCanceled(problem)) setError(toApiError(problem));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="panel form-panel">
      <h2>基础健康信息</h2>
      <p className="muted">
        只填写你愿意分享的信息。可选项留空后保存会清除原值。
      </p>
      <ErrorNotice error={error} />
      {error?.status === 409 && (
        <Button onClick={saved}>重新读取最新资料（将丢弃未保存修改）</Button>
      )}
      <Form<ProfileInput>
        layout="vertical"
        initialValues={
          profile || {
            timezone:
              Intl.DateTimeFormat().resolvedOptions().timeZone ||
              'Asia/Shanghai',
          }
        }
        onFinish={(values) => void submit(values)}
        requiredMark="optional"
      >
        <div className="form-grid">
          <Form.Item name="birthYear" label="出生年份">
            <InputNumber
              min={1900}
              max={2100}
              precision={0}
              placeholder="例如 1995"
            />
          </Form.Item>
          <Form.Item name="heightCm" label="身高（厘米）">
            <InputNumber min={30} max={300} precision={2} />
          </Form.Item>
          <Form.Item name="activityLevel" label="日常活动水平">
            <Select
              allowClear
              options={options(activityLabels)}
              placeholder="选择符合实际的活动水平"
            />
          </Form.Item>
          <Form.Item
            name="timezone"
            label="时区"
            rules={[
              { required: true, whitespace: true },
              { max: 64 },
              {
                validator: (_, value: string) => {
                  try {
                    new Intl.DateTimeFormat('en', { timeZone: value });
                    return Promise.resolve();
                  } catch {
                    return Promise.reject(
                      new Error('请输入有效时区，例如 Asia/Shanghai'),
                    );
                  }
                },
              },
            ]}
          >
            <Input placeholder="Asia/Shanghai" />
          </Form.Item>
        </div>
        <Form.Item name="sleepSchedule" label="日常作息" rules={[{ max: 100 }]}>
          <Input placeholder="例如：通常 23 点休息，7 点起床" maxLength={100} />
        </Form.Item>
        <Form.Item name="healthNotes" label="健康备注" rules={[{ max: 1000 }]}>
          <Input.TextArea
            rows={4}
            maxLength={1000}
            showCount
            placeholder="可记录需要特别留意的健康情况或生活习惯"
          />
        </Form.Item>
        <Button type="primary" htmlType="submit" loading={busy}>
          保存健康画像
        </Button>
      </Form>
    </section>
  );
}
export default function ProfilePage() {
  const state = useResource(loadProfile);
  return (
    <div className="page-stack">
      <PageHeading
        eyebrow="KNOW YOURSELF"
        title="健康画像"
        description="了解现在的自己，让健康管理更贴近你的生活。"
      />
      <ErrorNotice error={state.error} retry={state.reload} />
      {state.loading ? (
        <Loading />
      ) : (
        state.data !== undefined && (
          <>
            {!state.data && (
              <Alert
                type="info"
                showIcon
                title="还没有健康画像"
                description="先完成基础信息，之后即可提交每周健康评估。"
              />
            )}
            <ProfileForm
              key={state.data?.version ?? 'new'}
              profile={state.data}
              saved={state.reload}
            />
          </>
        )
      )}
      <LocationPanel />
    </div>
  );
}
