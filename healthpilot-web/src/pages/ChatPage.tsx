import { useEffect, useRef, useState } from 'react';
import { Button, Input, Tag } from 'antd';
import {
  ArrowUpOutlined,
  PlusOutlined,
  MessageOutlined,
  MoonOutlined,
  HeartOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons';
import { useChat } from '../stores/chat';
import { ErrorNotice } from '../components/Feedback';
import { SafeMarkdown } from '../components/SafeMarkdown';
import { PlanPreviewCard } from '../components/PlanPreviewCard';

const shortcuts = [
  {
    icon: <MoonOutlined />,
    title: '找回好的睡眠节奏',
    text: '我想改善作息，可以从哪些小习惯开始？',
  },
  {
    icon: <ThunderboltOutlined />,
    title: '让运动轻松开始',
    text: '久坐之后，如何循序渐进地增加日常活动？',
  },
  {
    icon: <HeartOutlined />,
    title: '照顾自己的情绪',
    text: '最近感觉有点压力，有哪些日常放松的方法？',
  },
];
export default function ChatPage() {
  const { messages, pending, error, retryAt, send, reset } = useChat();
  const [draft, setDraft] = useState('');
  const [now, setNow] = useState(() => Date.now());
  const bottom = useRef<HTMLDivElement>(null);
  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [messages.length, pending]);
  useEffect(() => {
    if (!retryAt) return;
    const timer = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(timer);
  }, [retryAt]);
  const remaining = Math.max(0, Math.ceil((retryAt - now) / 1000));
  function submit() {
    if (!draft.trim() || pending || remaining || draft.length > 12000) return;
    void send(draft);
    setDraft('');
  }
  return (
    <section className="chat-page">
      <header className="chat-header">
        <div>
          <span className="eyebrow">A LITTLE CARE, EVERY DAY</span>
          <h1>
            AI 健康助手{' '}
            <Tag color="cyan" variant="filled">
              健康管理伙伴
            </Tag>
          </h1>
        </div>
        <Button
          aria-label="新建对话"
          icon={<PlusOutlined />}
          disabled={pending}
          onClick={() => {
            reset();
            setDraft('');
          }}
        >
          新建对话
        </Button>
      </header>
      <div className="conversation" aria-label="对话内容" aria-live="polite">
        {messages.length === 0 ? (
          <div className="chat-welcome">
            <div className="assistant-emblem">✦</div>
            <span className="eyebrow">HELLO, HOW ARE YOU?</span>
            <h2>今天，想聊点什么？</h2>
            <p>
              作息、运动、饮食，或是最近的心情。
              <br />
              从你在意的小事开始，我们一起理清思路。
            </p>
            <div className="shortcut-grid">
              {shortcuts.map((item) => (
                <button
                  key={item.title}
                  className="shortcut"
                  onClick={() => setDraft(item.text)}
                >
                  <span>{item.icon}</span>
                  <strong>{item.title}</strong>
                  <span className="shortcut-arrow">↗</span>
                </button>
              ))}
            </div>
            <div className="conversation-note">
              <MessageOutlined />{' '}
              对话仅在本次页面会话中保留；刷新后不会展示历史列表。
            </div>
          </div>
        ) : (
          <div className="message-list">
            {messages.map((item) => (
              <article className={`message message-${item.role}`} key={item.id}>
                <div className="message-avatar">
                  {item.role === 'assistant' ? '✦' : '我'}
                </div>
                <div
                  className={
                    item.plan ? 'message-body message-plan' : 'message-body'
                  }
                >
                  <div className="message-author">
                    {item.role === 'assistant' ? 'HealthPilot' : '你'}
                    {item.status && item.status !== 'READY' && (
                      <Tag color={item.status === 'REJECT' ? 'orange' : 'gold'}>
                        {item.status === 'REJECT' ? '暂无法回答' : '需要复核'}
                      </Tag>
                    )}
                  </div>
                  <div className="message-bubble">
                    {item.plan && <PlanPreviewCard plan={item.plan} />}
                    {item.role === 'assistant' ? (
                      item.text && <SafeMarkdown text={item.text} />
                    ) : (
                      <p>{item.text}</p>
                    )}
                  </div>
                </div>
              </article>
            ))}
          </div>
        )}
        {pending && (
          <div className="thinking" role="status">
            <span className="thinking-dot" />
            {/计划|方案/.test(messages.at(-1)?.text ?? '')
              ? '正在处理计划请求，生成候选计划可能需要一点时间…'
              : '正在认真整理你的问题，请稍候…'}
          </div>
        )}
        <div ref={bottom} />
      </div>
      <div className="composer-area">
        <ErrorNotice error={error} />
        <form
          className="composer"
          onSubmit={(event) => {
            event.preventDefault();
            submit();
          }}
        >
          <Input.TextArea
            aria-label="向健康助手提问"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            placeholder="说说你的健康问题或本周感受…"
            autoSize={{ minRows: 2, maxRows: 5 }}
            maxLength={12000}
            onKeyDown={(event) => {
              if (
                event.key === 'Enter' &&
                !event.shiftKey &&
                !event.nativeEvent.isComposing
              ) {
                event.preventDefault();
                submit();
              }
            }}
          />
          <div className="composer-bottom">
            <span>
              {remaining
                ? `请等待 ${remaining} 秒`
                : 'Enter 发送 · Shift + Enter 换行'}
            </span>
            <Button
              type="primary"
              htmlType="submit"
              aria-label="发送消息"
              icon={<ArrowUpOutlined />}
              loading={pending}
              disabled={!draft.trim() || pending || remaining > 0}
            />
          </div>
        </form>
        <p className="composer-hint">
          建议仅供健康管理参考。如有持续不适，请及时寻求专业医疗帮助。
        </p>
      </div>
    </section>
  );
}
