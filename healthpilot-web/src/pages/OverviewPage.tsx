import { Button } from 'antd';
import {
  ArrowRightOutlined,
  FlagOutlined,
  CalendarOutlined,
  UserOutlined,
  HeartOutlined,
} from '@ant-design/icons';
import { Link } from 'react-router';
import { healthApi } from '../api/services';
import { ApiError } from '../api/client';
import { useResource } from '../hooks/useResource';
import { ErrorNotice, Loading, PageHeading } from '../components/Feedback';
import { monday } from '../utils/date';
import { DecisionInbox } from '../components/DecisionInbox';
import { useNotifications } from '../stores/notifications';
import { reminderSettingsApi } from '../api/healthManagement';

function dateInZone(zone?: string | null) {
  if (zone) {
    try {
      const parts = new Intl.DateTimeFormat('en', {
        timeZone: zone,
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
      }).formatToParts(new Date());
      const field = (key: Intl.DateTimeFormatPartTypes) =>
        parts.find((part) => part.type === key)?.value;
      return new Date(
        `${field('year')}-${field('month')}-${field('day')}T12:00:00`,
      );
    } catch {
      // Use the browser calendar if a saved timezone is no longer recognized.
    }
  }
  return new Date();
}

async function loadProfile(signal: AbortSignal) {
  try {
    return await healthApi.profile(signal);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}
export default function OverviewPage() {
  const profile = useResource(loadProfile);
  const goals = useResource(healthApi.goals);
  const plans = useResource(healthApi.plans);
  const reminders = useResource(reminderSettingsApi.get);
  const unread = useNotifications((value) => value.count);
  const date = dateInZone(
    reminders.data?.effectiveTimezoneId || profile.data?.timezone,
  );
  const currentPlan = plans.data?.find(
    (plan) => plan.weekStartDate === monday(date),
  );
  const activeGoals = goals.data?.filter((goal) => goal.status === 'ACTIVE');
  const today =
    currentPlan?.status === 'CONFIRMED'
      ? currentPlan.items.filter((item) =>
          item.scheduledWeekdays
            .split(',')
            .includes(String(date.getDay() || 7)),
        )
      : [];
  return (
    <div className="page-stack">
      <PageHeading
        eyebrow="YOUR WELLNESS, AT A GLANCE"
        title="你好，今天也照顾好自己。"
        description="不急于改变所有习惯，先找到属于你的健康节奏。"
      />
      <section className="overview-hero">
        <div>
          <span className="eyebrow">YOUR HEALTH COMPANION</span>
          <h2>
            健康这件小事，
            <br />
            我们一起慢慢来。
          </h2>
          <p>把最近的感受说出来，让下一步更清晰。</p>
          <Link to="/chat">
            <Button
              type="primary"
              size="large"
              icon={<ArrowRightOutlined />}
              iconPlacement="end"
            >
              和 AI 健康助手聊聊
            </Button>
          </Link>
        </div>
        <div className="hero-art" aria-hidden="true">
          <div className="orbit orbit-one" />
          <div className="orbit orbit-two" />
          <div className="hero-symbol">
            <HeartOutlined />
          </div>
          <span className="art-dot dot-one" />
          <span className="art-dot dot-two" />
          <span className="art-note">A little better, every week.</span>
        </div>
      </section>
      <ErrorNotice error={profile.error} retry={profile.reload} />
      <ErrorNotice error={goals.error} retry={goals.reload} />
      <ErrorNotice error={plans.error} retry={plans.reload} />
      <div className="summary-grid">
        <Link className="summary-card" to="/profile">
          <span className="summary-icon">
            <UserOutlined />
          </span>
          <span>健康画像</span>
          <strong>
            {profile.loading
              ? '读取中'
              : profile.error
                ? '暂不可用'
                : profile.data
                  ? '已建立'
                  : '待完善'}
          </strong>
          <small>{profile.data && `时区 ${profile.data.timezone}`}</small>
        </Link>
        <Link className="summary-card" to="/goals">
          <span className="summary-icon warm">
            <FlagOutlined />
          </span>
          <span>进行中的目标</span>
          <strong>
            {goals.loading ? (
              '读取中'
            ) : goals.error ? (
              '暂不可用'
            ) : (
              <>
                {activeGoals?.length ?? 0}
                <em>个</em>
              </>
            )}
          </strong>
          <small>
            {activeGoals
              ?.slice(0, 3)
              .map((goal) => goal.title)
              .join('、') || '尚无进行中的目标'}
          </small>
        </Link>
        <Link className="summary-card" to="/plans">
          <span className="summary-icon blue">
            <CalendarOutlined />
          </span>
          <span>本周计划</span>
          <strong>
            {currentPlan
              ? currentPlan.status === 'CONFIRMED'
                ? '已确认'
                : '待确认'
              : plans.loading
                ? '读取中'
                : plans.error
                  ? '暂不可用'
                  : '尚未建立'}
          </strong>
          <small>
            {currentPlan
              ? `${currentPlan.items.length} 项七天安排`
              : '已有计划会在这里展示'}
          </small>
        </Link>
      </div>
      <section className="panel form-panel management-stack">
        <div className="management-heading">
          <h2>今日健康任务</h2>
          <Link to="/plans">查看本周计划</Link>
        </div>
        {plans.loading ? (
          <Loading />
        ) : plans.error ? (
          <p>暂时无法读取今日计划。</p>
        ) : today.length ? (
          <ul>
            {today.map((item) => (
              <li key={item.id}>
                {item.title} · {item.targetQuantity} {item.targetUnit}
              </li>
            ))}
          </ul>
        ) : (
          <p>
            {currentPlan?.status === 'CONFIRMED'
              ? '今天没有安排任务。'
              : '确认七天计划后，这里会显示今日安排。'}
          </p>
        )}
        <Link to="/assessments">填写每周健康评估</Link>
      </section>
      <div className="overview-bottom">
        <section className="panel next-step">
          <span className="eyebrow">ONE STEP AT A TIME</span>
          <h3>你的下一小步</h3>
          {profile.data === null ? (
            <>
              <p>先建立健康画像，记录你的作息、活动习惯和健康备注。</p>
              <Link to="/profile">
                完善健康画像 <ArrowRightOutlined />
              </Link>
            </>
          ) : activeGoals?.length === 0 ? (
            <>
              <p>为自己设定一个具体、可持续的健康目标。</p>
              <Link to="/goals">
                设定第一个目标 <ArrowRightOutlined />
              </Link>
            </>
          ) : (
            <>
              <p>回顾已经结束的一周，记录执行情况、睡眠和感受。</p>
              <Link to="/assessments">
                填写每周评估 <ArrowRightOutlined />
              </Link>
            </>
          )}
        </section>
        <section className="panel gentle-note">
          <span>✦</span>
          <h3>持续，比完美更重要。</h3>
          <p>
            每周一次回顾，给自己一点调整的空间。
            <br />
            这里没有每日打卡，也没有必须追赶的进度。
          </p>
        </section>
      </div>
      <section className="panel form-panel management-heading">
        <h2>站内通知</h2>
        <Link to="/notifications">
          {unread === null ? '查看通知' : `${unread} 条未读通知`}
        </Link>
      </section>
      <DecisionInbox />
    </div>
  );
}
