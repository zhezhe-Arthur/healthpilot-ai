import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react';
import { App } from 'antd';
import { MemoryRouter } from 'react-router';
import { expect, it, vi } from 'vitest';
import { transport } from '../api/client';
import { DecisionCard } from '../components/DecisionCard';
import { LocationPanel } from '../components/LocationPanel';
import MemoriesPage from '../pages/MemoriesPage';
import NotificationsPage from '../pages/NotificationsPage';
import ReminderSettingsPage from '../pages/ReminderSettingsPage';
import type {
  Decision,
  GeoRegion,
  HealthNotification,
  Memory,
  ReminderSettings,
} from '../types/healthManagement';
import { fail, login, reply } from './helpers';

const id = '9007199254740993123';
function mount(element: React.ReactNode) {
  login();
  return render(
    <MemoryRouter>
      <App>{element}</App>
    </MemoryRouter>,
  );
}

it('searches server aliases, confirms the complete region path, and reloads the saved location', async () => {
  const region: GeoRegion = {
    id: 4,
    parentId: 3,
    regionKey: 'synthetic',
    level: 'DISTRICT',
    countryCode: 'CN',
    name: 'Synthetic',
    nameZh: '虚构区',
    nameEn: 'Synthetic',
    displayName: '虚构区',
    selectable: true,
    hasChildren: false,
  };
  const location = {
    region,
    path: [],
    fullName: '测试国 / 虚构市 / 虚构区',
    timezone: 'Asia/Shanghai',
  };
  let saved = false;
  transport.defaults.adapter = async (config) => {
    if (config.url === '/v1/user-location') {
      if (config.method === 'put') {
        expect(JSON.parse(config.data)).toEqual({ regionId: 4 });
        saved = true;
      }
      return reply(config, {
        configured: saved,
        available: saved,
        location: saved ? location : null,
      });
    }
    if (config.url === '/v1/geo/countries') return reply(config, []);
    if (config.url === '/v1/geo/regions/search') {
      expect(config.params.keyword).toBe('Synthetic');
      return reply(config, [location]);
    }
    if (config.url === '/v1/geo/regions/4') return reply(config, location);
    throw fail(config, 500);
  };
  mount(<LocationPanel />);
  await screen.findByText('尚未配置所在地。');
  fireEvent.click(screen.getByRole('button', { name: '选择所在地' }));
  fireEvent.click(screen.getByRole('button', { name: '按地名搜索' }));
  fireEvent.change(screen.getByLabelText('搜索地理区域'), {
    target: { value: 'Synthetic' },
  });
  fireEvent.click(screen.getByRole('button', { name: '搜索地区' }));
  fireEvent.click(
    await screen.findByRole('button', { name: location.fullName }),
  );
  fireEvent.click(await screen.findByRole('button', { name: '保存所在地' }));
  expect(saved).toBe(false);
  fireEvent.click(await screen.findByRole('button', { name: '确认保存' }));
  await waitFor(() =>
    expect(
      screen.queryByRole('button', { name: '保存所在地' }),
    ).not.toBeInTheDocument(),
  );
  expect(saved).toBe(true);
  expect(
    await screen.findByText(/测试国 \/ 虚构市 \/ 虚构区 · Asia\/Shanghai/),
  ).toBeInTheDocument();
});

it('creates explicit confirmed memory and sends the current version when disabling it', async () => {
  const memory: Memory = {
    id,
    memoryKey: 'sleep.synthetic',
    category: 'SCHEDULE',
    content: '虚构作息',
    observedDate: null,
    source: 'USER_STATEMENT',
    status: 'ACTIVE',
    version: 6,
    confirmedAt: '',
    createdAt: '',
    updatedAt: '',
  };
  let created = false;
  let active = true;
  transport.defaults.adapter = async (config) => {
    if (config.url === '/v1/memories' && config.method === 'post') {
      expect(JSON.parse(config.data)).toMatchObject({
        memoryKey: memory.memoryKey,
        content: memory.content,
        observedDate: null,
        source: 'USER_STATEMENT',
      });
      created = true;
      return reply(config, memory);
    }
    if (config.url === '/v1/memories')
      return reply(config, {
        memories: created
          ? [{ ...memory, status: active ? 'ACTIVE' : 'INACTIVE' }]
          : [],
        page: 0,
        size: 10,
        hasNext: false,
      });
    if (config.url === `/v1/memories/${id}/deactivate`) {
      expect(JSON.parse(config.data)).toEqual({ version: 6 });
      active = false;
      return reply(config, { ...memory, status: 'INACTIVE' });
    }
    throw fail(config, 500);
  };
  mount(<MemoriesPage />);
  fireEvent.click(screen.getByRole('button', { name: '添加记忆' }));
  fireEvent.change(await screen.findByLabelText('记忆标识'), {
    target: { value: memory.memoryKey },
  });
  fireEvent.change(screen.getByLabelText('记忆内容'), {
    target: { value: memory.content },
  });
  fireEvent.click(screen.getByRole('button', { name: '保存记忆' }));
  expect(await screen.findByRole('article')).toHaveTextContent('虚构作息');
  fireEvent.click(screen.getByRole('button', { name: '停用记忆' }));
  expect(await screen.findByText('已停用')).toBeInTheDocument();
});

const memoryDecision: Decision = {
  id,
  sourceMessageId: '9007199254740993133',
  candidateIndex: 0,
  decisionType: 'MEMORY_CHANGE',
  status: 'PENDING',
  version: 0,
  title: '记忆审批',
  reason: null,
  targetId: null,
  targetVersion: null,
  resolvedAt: null,
  expiresAt: '',
  createdAt: '',
  updatedAt: '',
  resultReference: null,
  payload: {
    category: 'PREFERENCE',
    memoryKey: 'sleep.synthetic',
    content: '虚构偏好',
    observedDate: null,
    source: 'USER_STATEMENT',
  },
};

it('can retry Agent recovery without replaying an already confirmed business decision', async () => {
  const resumed = vi.fn();
  const urls: string[] = [];
  let resumes = 0;
  transport.defaults.adapter = async (config) => {
    urls.push(config.url!);
    if (config.url?.endsWith('/approve')) {
      expect(JSON.parse(config.data)).toEqual({ version: 0 });
      return reply(config, {
        ...memoryDecision,
        status: 'APPROVED',
        version: 1,
      });
    }
    if (config.url?.endsWith('/resume')) {
      if (++resumes === 1) throw fail(config, 503);
      return reply(config, {
        id: '9007199254740993100',
        content: '模拟恢复回复',
      });
    }
    throw fail(config, 500);
  };
  mount(<DecisionCard item={memoryDecision} allowResume onResumed={resumed} />);
  fireEvent.click(screen.getByRole('button', { name: '确认审批' }));
  fireEvent.click(await screen.findByRole('button', { name: '确认执行' }));
  expect(await screen.findByText('已确认')).toBeInTheDocument();
  fireEvent.click(
    await screen.findByRole('button', { name: '检查或重试 Agent 恢复' }),
  );
  expect(
    await screen.findByText('服务暂时不可用，请稍后再试。'),
  ).toBeInTheDocument();
  const retry = screen.getByRole('button', { name: '检查或重试 Agent 恢复' });
  await waitFor(() => expect(retry).toBeEnabled());
  fireEvent.click(retry);
  expect(
    await screen.findByText('已取得 Agent 的恢复回复。'),
  ).toBeInTheDocument();
  expect(resumed).toHaveBeenCalledTimes(1);
  expect(urls).toEqual([
    `/v1/decisions/${id}/approve`,
    `/v1/decisions/${id}/resume`,
    `/v1/decisions/${id}/resume`,
  ]);
});

it('re-reads an ambiguous approval and never retries the write automatically', async () => {
  const methods: string[] = [];
  transport.defaults.adapter = async (config) => {
    methods.push(config.method!);
    if (config.method === 'post') throw fail(config, 409);
    return reply(config, { ...memoryDecision, status: 'REJECTED', version: 1 });
  };
  mount(<DecisionCard item={memoryDecision} />);
  fireEvent.click(screen.getByRole('button', { name: '确认审批' }));
  fireEvent.click(await screen.findByRole('button', { name: '确认执行' }));
  expect(await screen.findByText('服务端拒绝')).toBeInTheDocument();
  expect(
    await screen.findByRole('button', { name: '确认审批' }),
  ).toBeDisabled();
  fireEvent.click(screen.getByRole('button', { name: '重新加载' }));
  expect(await screen.findByText('已拒绝')).toBeInTheDocument();
  expect(methods).toEqual(['post', 'get']);
});

it('uses optimistic versions and nullable minute times when updating reminders', async () => {
  const initial: ReminderSettings = {
    enabled: true,
    timezoneId: null,
    effectiveTimezoneId: 'Asia/Shanghai',
    bodyTime: '08:30:00',
    mentalTime: null,
    dietTime: null,
    sleepTime: null,
    goalTime: null,
    version: 0,
  };
  transport.defaults.adapter = async (config) => {
    if (config.method === 'get') return reply(config, initial);
    expect(JSON.parse(config.data)).toEqual({
      enabled: true,
      timezoneId: 'Asia/Tokyo',
      bodyTime: null,
      mentalTime: '21:10',
      dietTime: null,
      sleepTime: null,
      goalTime: null,
      version: 0,
    });
    return reply(config, {
      ...initial,
      timezoneId: 'Asia/Tokyo',
      effectiveTimezoneId: 'Asia/Tokyo',
      version: 1,
    });
  };
  mount(<ReminderSettingsPage />);
  expect(await screen.findByLabelText('身体活动')).toHaveValue('08:30');
  fireEvent.change(screen.getByLabelText('身体活动'), {
    target: { value: '' },
  });
  fireEvent.change(screen.getByLabelText('心理健康'), {
    target: { value: '21:10' },
  });
  fireEvent.change(screen.getByLabelText('手动时区'), {
    target: { value: 'Asia/Tokyo' },
  });
  fireEvent.click(screen.getByRole('button', { name: '保存提醒设置' }));
  expect(await screen.findByText('提醒设置已保存')).toBeInTheDocument();
  expect(screen.getByText(/当前生效时区 Asia\/Tokyo/)).toBeInTheDocument();
});

it('preserves large notification IDs for cursor pagination and bounded batch updates', async () => {
  const notification: HealthNotification = {
    id,
    scheduleId: id,
    notificationType: 'ENVIRONMENT_CAUTION',
    title: '虚构预警',
    content: '环境查询结果\n建议核实当地预报。',
    read: false,
    readAt: null,
    createdAt: '2026-12-01T00:00:00Z',
  };
  let read = false;
  transport.defaults.adapter = async (config) => {
    if (config.url?.endsWith('/read-all')) {
      expect(config.params).toEqual({ throughId: id });
      read = true;
      return reply(config, { updatedCount: 1, unreadCount: 0 });
    }
    if (config.params.beforeId) {
      expect(config.params.beforeId).toBe(id);
      return reply(config, {
        notifications: [],
        unreadCount: Number(!read),
        hasNext: false,
        nextBeforeId: null,
      });
    }
    return reply(config, {
      notifications: [{ ...notification, read }],
      unreadCount: Number(!read),
      hasNext: true,
      nextBeforeId: id,
    });
  };
  mount(<NotificationsPage />);
  const entry = await screen.findByRole('article');
  expect(within(entry).getByText('环境提示')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '更早的通知' }));
  expect(await screen.findByText('本页没有通知')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '上一页' }));
  fireEvent.click(await screen.findByRole('button', { name: '批量标为已读' }));
  const popup = (
    await screen.findByText('将列表顶部及更早的通知全部标为已读？')
  ).closest('.ant-popconfirm');
  expect(popup).not.toBeNull();
  fireEvent.click(
    within(popup as HTMLElement).getByRole('button', {
      name: '标为已读',
    }),
  );
  expect(await screen.findByText('0 条未读')).toBeInTheDocument();
});

it('compares a matching draft version and approves a plan without invoking Agent recovery', async () => {
  const currentItem = {
    id: 4,
    category: 'BODY',
    title: '虚构散步',
    description: null,
    scheduledWeekdays: '1,2,3,4,5,6,7',
    targetQuantity: 10,
    targetUnit: '分钟',
    sortOrder: 0,
  } as const;
  const review: Decision = {
    ...memoryDecision,
    decisionType: 'PLAN_UPDATE',
    title: '调整虚构七天计划',
    targetId: '12',
    targetVersion: 3,
    resultReference: null,
    payload: {
      weekStartDate: '2026-12-28',
      items: [{ ...currentItem, targetQuantity: 15 }],
    },
  };
  const calls: string[] = [];
  transport.defaults.adapter = async (config) => {
    calls.push(config.url!);
    if (config.url === '/v1/health-plans/2026-12-28')
      return reply(config, {
        id: 12,
        version: 3,
        weekStartDate: '2026-12-28',
        status: 'DRAFT',
        items: [currentItem],
      });
    if (config.url === `/v1/decisions/${id}/approve`) {
      expect(JSON.parse(config.data)).toEqual({ version: 0 });
      return reply(config, { ...review, version: 1, status: 'APPROVED' });
    }
    throw fail(config, 500);
  };
  mount(<DecisionCard item={review} allowResume />);
  expect(await screen.findByText('变更 虚构散步')).toBeInTheDocument();
  expect(
    screen.getByRole('region', { name: '调整前的草稿' }),
  ).toHaveTextContent('10 分钟');
  expect(
    screen.getByRole('region', { name: '候选健康计划' }),
  ).toHaveTextContent('15 分钟');
  fireEvent.click(screen.getByRole('button', { name: '确认审批' }));
  fireEvent.click(await screen.findByRole('button', { name: '确认执行' }));
  await waitFor(() =>
    expect(
      screen.queryByRole('button', { name: '确认审批' }),
    ).not.toBeInTheDocument(),
  );
  expect(
    screen.queryByRole('button', { name: '检查或重试 Agent 恢复' }),
  ).not.toBeInTheDocument();
  expect(calls).toEqual([
    '/v1/health-plans/2026-12-28',
    `/v1/decisions/${id}/approve`,
  ]);
});
