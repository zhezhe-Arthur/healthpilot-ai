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

async function loadOverview(signal: AbortSignal) {
  const [profile, goals, plans] = await Promise.all([
    healthApi.profile(signal).catch((error: unknown) => {
      if (error instanceof ApiError && error.status === 404) return null;
      throw error;
    }),
    healthApi.goals(signal),
    healthApi.plans(signal),
  ]);
  return { profile, goals, plans };
}
export default function OverviewPage() {
  const state = useResource(loadOverview);
  const currentPlan = state.data?.plans.find(
    (plan) => plan.weekStartDate === monday(),
  );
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
      <ErrorNotice error={state.error} retry={state.reload} />
      {state.loading ? (
        <Loading />
      ) : (
        state.data && (
          <>
            <div className="summary-grid">
              <Link className="summary-card" to="/profile">
                <span className="summary-icon">
                  <UserOutlined />
                </span>
                <span>健康画像</span>
                <strong>{state.data.profile ? '已建立' : '待完善'}</strong>
                <small>
                  {state.data.profile
                    ? '查看或更新你的基础信息'
                    : '从了解自己开始'}
                </small>
              </Link>
              <Link className="summary-card" to="/goals">
                <span className="summary-icon warm">
                  <FlagOutlined />
                </span>
                <span>进行中的目标</span>
                <strong>
                  {
                    state.data.goals.filter((goal) => goal.status === 'ACTIVE')
                      .length
                  }
                  <em>个</em>
                </strong>
                <small>每一个小目标，都值得认真对待</small>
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
                    : '尚未建立'}
                </strong>
                <small>
                  {currentPlan
                    ? `${currentPlan.items.length} 项七天安排`
                    : '已有计划会在这里展示'}
                </small>
              </Link>
            </div>
            <div className="overview-bottom">
              <section className="panel next-step">
                <span className="eyebrow">ONE STEP AT A TIME</span>
                <h3>你的下一小步</h3>
                {!state.data.profile ? (
                  <>
                    <p>先建立健康画像，记录你的作息、活动习惯和健康备注。</p>
                    <Link to="/profile">
                      完善健康画像 <ArrowRightOutlined />
                    </Link>
                  </>
                ) : !state.data.goals.length ? (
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
          </>
        )
      )}
    </div>
  );
}
