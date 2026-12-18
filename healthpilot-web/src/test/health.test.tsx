import {
  act,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
} from '@testing-library/react';
import { App } from 'antd';
import { AxiosError } from 'axios';
import { expect, it, vi } from 'vitest';
import { healthApi } from '../api/services';
import { transport } from '../api/client';
import { useResource } from '../hooks/useResource';
import { isMonday, monday } from '../utils/date';
import ProfilePage from '../pages/ProfilePage';
import GoalsPage from '../pages/GoalsPage';
import PlansPage from '../pages/PlansPage';
import AssessmentsPage from '../pages/AssessmentsPage';
import type { Assessment, Plan, Profile } from '../types/api';
import { deferred, fail, login, reply } from './helpers';

const profile: Profile = {
  id: 1,
  timezone: 'Asia/Shanghai',
  version: 7,
  heightCm: 172,
  healthNotes: '虚构测试备注',
  createdAt: '',
  updatedAt: '',
};
const plan: Plan = {
  id: 5,
  weekStartDate: '2026-12-07',
  weekEndDate: '2026-12-13',
  status: 'DRAFT',
  aiSummary: '虚构草稿',
  version: 3,
  confirmedAt: null,
  items: [
    {
      id: 8,
      category: 'BODY',
      title: '散步',
      description: '虚构示例',
      scheduledWeekdays: '1,3,5',
      targetQuantity: 10,
      targetUnit: '分钟',
      sortOrder: 0,
    },
  ],
};

it('a missing profile presents the creation form, not a server error', async () => {
  login();
  transport.defaults.adapter = async (config) => {
    throw fail(config, 404);
  };
  render(
    <App>
      <ProfilePage />
    </App>,
  );
  await screen.findByText('还没有健康画像');
  expect(
    screen.getByRole('button', { name: '保存健康画像' }),
  ).toBeInTheDocument();
});
it('editing a profile sends its version and explicit clearFields', async () => {
  login();
  let body: unknown;
  transport.defaults.adapter = async (config) => {
    if (config.method === 'patch') body = JSON.parse(config.data as string);
    return reply(config, profile);
  };
  render(
    <App>
      <ProfilePage />
    </App>,
  );
  const notes = await screen.findByLabelText(/健康备注/);
  fireEvent.change(notes, { target: { value: '' } });
  fireEvent.click(screen.getByRole('button', { name: '保存健康画像' }));
  await waitFor(() =>
    expect(body).toMatchObject({
      version: 7,
      timezone: 'Asia/Shanghai',
      heightCm: 172,
      clearFields: expect.arrayContaining(['healthNotes']),
    }),
  );
  expect(body).not.toHaveProperty('healthNotes');
  expect(body).not.toHaveProperty('id');
});
it('profile version conflicts are visible and preserve the edit until explicit reload', async () => {
  login();
  transport.defaults.adapter = async (config) => {
    if (config.method === 'patch') throw fail(config, 409);
    return reply(config, profile);
  };
  render(
    <App>
      <ProfilePage />
    </App>,
  );
  await screen.findByLabelText(/健康备注/);
  fireEvent.click(screen.getByRole('button', { name: '保存健康画像' }));
  await screen.findByText('服务端拒绝');
  expect(
    screen.getByRole('button', { name: /重新读取最新资料/ }),
  ).toBeInTheDocument();
  expect(screen.getByLabelText(/健康备注/)).toHaveValue('虚构测试备注');
});
it('goal page distinguishes true empty result from load failure', async () => {
  login();
  transport.defaults.adapter = async (config) => reply(config, []);
  render(
    <App>
      <GoalsPage />
    </App>,
  );
  await screen.findByText('还没有健康目标');
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
});
it('goal load errors do not fabricate an empty successful list', async () => {
  login();
  transport.defaults.adapter = async (config) => {
    throw fail(config, 503);
  };
  render(
    <App>
      <GoalsPage />
    </App>,
  );
  await screen.findByRole('alert');
  expect(screen.queryByText('还没有健康目标')).not.toBeInTheDocument();
});
it('completed goals cannot be edited in the UI', async () => {
  login();
  transport.defaults.adapter = async (config) =>
    reply(config, [
      {
        id: 1,
        category: 'BODY',
        title: '已完成的虚构目标',
        version: 2,
        status: 'COMPLETED',
      },
    ]);
  render(
    <App>
      <GoalsPage />
    </App>,
  );
  await screen.findByText('已完成的虚构目标');
  expect(screen.getByRole('button', { name: '编辑' })).toBeDisabled();
});
it('plan detail renders scheduled weekdays and confirms with the exact version', async () => {
  login();
  let body: unknown;
  transport.defaults.adapter = async (config) => {
    if (config.method === 'post') {
      expect(config.url).toBe('/v1/health-plans/5/confirm');
      body = JSON.parse(config.data as string);
      return reply(config, { ...plan, status: 'CONFIRMED' });
    }
    return reply(config, [plan]);
  };
  render(
    <App>
      <PlansPage />
    </App>,
  );
  await screen.findByText('周一 · 周三 · 周五');
  expect(screen.getByText(/聊天预览不会自动保存到这里/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '确认七天计划' }));
  fireEvent.click(await screen.findByRole('button', { name: '确认计划' }));
  await waitFor(() => expect(body).toEqual({ version: 3 }));
});
it('confirmed plans have no confirmation or overwrite action', async () => {
  login();
  transport.defaults.adapter = async (config) =>
    reply(config, [{ ...plan, status: 'CONFIRMED' }]);
  render(
    <App>
      <PlansPage />
    </App>,
  );
  await screen.findByText('散步');
  expect(
    screen.queryByRole('button', { name: '确认七天计划' }),
  ).not.toBeInTheDocument();
});
it('weekly feedback creation requires actual selections instead of invented feedback defaults', async () => {
  login();
  const methods: string[] = [];
  transport.defaults.adapter = async (config) => {
    methods.push(config.method || '');
    return reply(config, []);
  };
  render(
    <App>
      <AssessmentsPage />
    </App>,
  );
  await screen.findByText('所选日期内还没有评估');
  fireEvent.click(screen.getByRole('button', { name: '填写每周评估' }));
  fireEvent.click(screen.getByRole('button', { name: '保存本周评估' }));
  await screen.findAllByRole('alert');
  expect(methods).toEqual(['get']);
});
it('assessment updates retain separate feedback and snapshot versions', async () => {
  login();
  const existing: Assessment = {
    weekStartDate: '2026-11-30',
    weekEndDate: '2026-12-06',
    feedback: {
      id: 1,
      execution: 'most',
      sleep: 'same',
      feeling: 'normal',
      version: 4,
    },
    healthSnapshot: profile,
  };
  transport.defaults.adapter = async (config) => {
    expect(config.method).toBe('patch');
    expect(config.url).toBe('/v1/health-weekly-assessments/2026-11-30');
    expect(JSON.parse(config.data as string)).toEqual({
      feedback: { execution: 'most', sleep: 'same', feeling: 'normal' },
      healthSnapshot: { activityMinutes: 30 },
      feedbackVersion: 4,
      snapshotVersion: 7,
      clearFields: ['note'],
    });
    return reply(config, existing);
  };
  await healthApi.saveAssessment(
    existing.weekStartDate,
    { execution: 'most', sleep: 'same', feeling: 'normal' },
    { activityMinutes: 30 },
    existing,
    ['note'],
  );
});
it('resource changes hide the old data immediately and ignore its late response', async () => {
  const old = deferred<string>();
  const current = deferred<string>();
  const a = () => old.promise;
  const b = () => current.promise;
  const { result, rerender } = renderHook(({ loader }) => useResource(loader), {
    initialProps: { loader: a },
  });
  rerender({ loader: b });
  await act(async () => old.resolve('old'));
  expect(result.current.data).toBeUndefined();
  expect(result.current.loading).toBe(true);
  await act(async () => current.resolve('new'));
  expect(result.current.data).toBe('new');
});
it('resource reload hides stale data and shows new failures', async () => {
  const loader = vi
    .fn()
    .mockResolvedValueOnce('old')
    .mockRejectedValueOnce(new Error('failed'));
  const { result } = renderHook(() => useResource(loader));
  await waitFor(() => expect(result.current.data).toBe('old'));
  act(() => result.current.reload());
  expect(result.current.data).toBeUndefined();
  await waitFor(() => expect(result.current.error).toBeDefined());
});
it('week dates use local calendar dates without UTC day shifts', () => {
  expect(monday(new Date('2026-12-13T23:30:00'))).toBe('2026-12-07');
  expect(isMonday('2026-12-07')).toBe(true);
  expect(isMonday('2026-12-08')).toBe(false);
  expect(isMonday('not-a-date')).toBe(false);
});

it('assessment week is not blocked by a browser-timezone maximum', async () => {
  vi.useFakeTimers({ toFake: ['Date'] });
  // Sunday in UTC, Monday in Asia/Shanghai: the profile week may already have ended.
  vi.setSystemTime(new Date('2026-12-13T18:00:00Z'));
  login();
  transport.defaults.adapter = async (config) => reply(config, []);
  render(
    <App>
      <AssessmentsPage />
    </App>,
  );
  await screen.findByText('所选日期内还没有评估');
  fireEvent.click(screen.getByRole('button', { name: '填写每周评估' }));
  const input = screen.getByLabelText('评估周的周一');
  fireEvent.change(input, { target: { value: '2026-12-07' } });
  expect(input).toHaveValue('2026-12-07');
  expect(input).not.toHaveAttribute('max');
  expect(
    screen.getByText(/具体以健康画像时区和服务器校验为准/),
  ).toBeInTheDocument();
});

it('editing a zero-valued goal preserves zero and its unit', async () => {
  login();
  let body: Record<string, unknown> | undefined;
  const goal = {
    id: 1,
    category: 'BODY',
    title: '零值目标',
    version: 2,
    status: 'ACTIVE',
    targetValue: 0,
    targetUnit: '次',
  };
  transport.defaults.adapter = async (config) => {
    if (config.method === 'patch') {
      body = JSON.parse(config.data as string);
      return reply(config, goal);
    }
    return reply(config, [goal]);
  };
  render(
    <App>
      <GoalsPage />
    </App>,
  );
  await screen.findByText('零值目标');
  fireEvent.click(screen.getByRole('button', { name: '编辑' }));
  expect(
    screen.getByRole('spinbutton', { name: '目标数值（可选）' }),
  ).toHaveValue('0.00');
  fireEvent.click(screen.getByRole('button', { name: '保存目标' }));
  await waitFor(() =>
    expect(body).toMatchObject({
      version: 2,
      targetValue: 0,
      targetUnit: '次',
    }),
  );
  expect(body?.clearFields).not.toContain('target');
});

it('unpaired target value cannot submit a goal', async () => {
  login();
  const writes = vi.fn();
  transport.defaults.adapter = async (config) => {
    if (config.method !== 'get') writes();
    return reply(config, []);
  };
  render(
    <App>
      <GoalsPage />
    </App>,
  );
  await screen.findByText('还没有健康目标');
  fireEvent.click(screen.getByRole('button', { name: /新建目标/ }));
  fireEvent.change(screen.getByLabelText('目标名称'), {
    target: { value: '虚构目标' },
  });
  fireEvent.change(
    screen.getByRole('spinbutton', { name: '目标数值（可选）' }),
    { target: { value: '0' } },
  );
  fireEvent.click(screen.getByRole('button', { name: '保存目标' }));
  await screen.findByText('数值和单位需同时填写或清空');
  expect(writes).not.toHaveBeenCalled();
});

it('a lost profile write response is not replayed; explicit reload observes committed data', async () => {
  login();
  let stored = profile;
  const writes = vi.fn();
  transport.defaults.adapter = async (config) => {
    if (config.method === 'patch') {
      writes();
      stored = { ...profile, version: 8, healthNotes: '已保存但响应丢失' };
      throw new AxiosError('simulated lost response', 'ECONNABORTED', config);
    }
    return reply(config, stored);
  };
  render(
    <App>
      <ProfilePage />
    </App>,
  );
  fireEvent.change(await screen.findByLabelText(/健康备注/), {
    target: { value: '已保存但响应丢失' },
  });
  fireEvent.click(screen.getByRole('button', { name: '保存健康画像' }));
  await screen.findByText(/服务端可能仍在处理/);
  expect(writes).toHaveBeenCalledTimes(1);
  // Separate read, never resubmit the uncertain write.
  expect(await healthApi.profile()).toMatchObject({
    version: 8,
    healthNotes: '已保存但响应丢失',
  });
  expect(writes).toHaveBeenCalledTimes(1);
});

it('health data containing HTML is rendered as text without active markup', async () => {
  login();
  const payload =
    '<img src="https://invalid.example/pixel" onerror="alert(1)">';
  transport.defaults.adapter = async (config) =>
    reply(config, [
      {
        id: 1,
        category: 'BODY',
        title: payload,
        description: '<script>alert(1)</script>',
        status: 'ACTIVE',
        version: 0,
      },
    ]);
  const { container } = render(
    <App>
      <GoalsPage />
    </App>,
  );
  await screen.findByText(payload);
  expect(container.querySelector('script')).toBeNull();
  expect(
    container.querySelector('img[src="https://invalid.example/pixel"]'),
  ).toBeNull();
});
