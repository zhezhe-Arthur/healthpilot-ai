import { useEffect, useRef, useState } from 'react';
import { Alert, Button, Form, Input } from 'antd';
import { ArrowRightOutlined, CheckOutlined } from '@ant-design/icons';
import { Link, Navigate, useNavigate } from 'react-router';
import { authApi } from '../api/services';
import { ApiError, isCanceled, toApiError } from '../api/client';
import { useSession } from '../stores/session';
import type { Credentials } from '../types/api';
import { ErrorNotice } from '../components/Feedback';

export default function AuthPage({ register = false }: { register?: boolean }) {
  const tokens = useSession((s) => s.tokens);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError>();
  const [registered, setRegistered] = useState(false);
  const navigate = useNavigate();
  const activeRequest = useRef<AbortController | null>(null);
  useEffect(() => () => activeRequest.current?.abort(), []);
  if (tokens) return <Navigate to="/" replace />;
  async function submit(values: Credentials) {
    if (activeRequest.current) return;
    const controller = new AbortController();
    activeRequest.current = controller;
    setBusy(true);
    setError(undefined);
    try {
      if (register) {
        await authApi.register(values, controller.signal);
        setRegistered(true);
      } else {
        const result = await authApi.login(values, controller.signal);
        useSession.getState().start(result, values.email);
        navigate('/', { replace: true });
      }
    } catch (problem) {
      if (!isCanceled(problem)) {
        const failure = toApiError(problem);
        setError(
          !register && failure.status === 401
            ? new ApiError('邮箱或密码不正确，请重试。', 401)
            : failure,
        );
      }
    } finally {
      activeRequest.current = null;
      setBusy(false);
    }
  }
  return (
    <main className="auth-layout">
      <section className="auth-story">
        <Link className="brand" to="/login">
          <span className="brand-mark">
            H<span>+</span>
          </span>
          HealthPilot
        </Link>
        <div className="auth-copy">
          <span className="eyebrow">YOUR WEEKLY WELLNESS COMPANION</span>
          <h1>
            把健康，
            <br />
            慢慢放回生活。
          </h1>
          <p>
            从一次真诚的对话开始，
            <br />
            找到适合自己的每周节奏。
          </p>
          <div className="auth-points">
            <span>
              <CheckOutlined /> 理解你的健康目标
            </span>
            <span>
              <CheckOutlined /> 专注每周反馈与七天计划
            </span>
            <span>
              <CheckOutlined /> 安全、清晰的 AI 健康建议
            </span>
          </div>
        </div>
        <p className="auth-disclaimer">
          AI 提供健康管理建议，不替代专业医疗诊断。
        </p>
      </section>
      <section className="auth-form-wrap">
        <div className="auth-form">
          <span className="eyebrow">LET’S BEGIN</span>
          <h2>{register ? '开启健康新旅程' : '欢迎回来'}</h2>
          <p className="muted">
            {register
              ? '创建账号，建立属于你的健康档案。'
              : '登录 HealthPilot，继续照顾好自己。'}
          </p>
          <ErrorNotice error={error} />
          {registered ? (
            <Alert
              type="success"
              showIcon
              title="注册成功"
              description={<Link to="/login">前往登录，开始使用</Link>}
            />
          ) : (
            <Form<Credentials>
              layout="vertical"
              onFinish={(values) => void submit(values)}
              requiredMark={false}
            >
              <Form.Item
                name="email"
                label="邮箱"
                rules={[
                  { required: true, message: '请输入邮箱' },
                  { type: 'email', message: '请输入有效邮箱' },
                  { max: 190 },
                ]}
              >
                <Input
                  autoComplete="email"
                  placeholder="you@example.com"
                  size="large"
                />
              </Form.Item>
              <Form.Item
                name="password"
                label="密码"
                rules={[
                  { required: true, message: '请输入密码' },
                  {
                    min: register ? 8 : 1,
                    max: 64,
                    message: register
                      ? '密码需为 8–64 个字符'
                      : '密码不能超过 64 个字符',
                  },
                  ...(register
                    ? [
                        {
                          validator: (_: unknown, value: string) =>
                            !value ||
                            new TextEncoder().encode(value).length <= 72
                              ? Promise.resolve()
                              : Promise.reject(
                                  new Error('密码 UTF-8 长度不能超过 72 字节'),
                                ),
                        },
                      ]
                    : []),
                ]}
              >
                <Input.Password
                  autoComplete={register ? 'new-password' : 'current-password'}
                  size="large"
                  placeholder={register ? '至少 8 个字符' : '输入你的密码'}
                />
              </Form.Item>
              <Button
                aria-label={register ? '创建账号' : '登录'}
                type="primary"
                htmlType="submit"
                size="large"
                block
                loading={busy}
                icon={<ArrowRightOutlined />}
                iconPlacement="end"
              >
                {register ? '创建账号' : '登录'}
              </Button>
            </Form>
          )}
          <p className="auth-switch">
            {register ? '已经有账号？' : '还没有账号？'}{' '}
            <Link to={register ? '/login' : '/register'}>
              {register ? '去登录' : '免费注册'}
            </Link>
          </p>
          <div className="privacy-note">
            为保护隐私，登录信息仅保存在当前页面内存中。刷新页面后需重新登录。
          </div>
        </div>
      </section>
    </main>
  );
}
