import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Button, Input, Tag } from 'antd';
import {
  ArrowUpOutlined,
  PlusOutlined,
  MessageOutlined,
  MenuUnfoldOutlined,
  MoonOutlined,
  HeartOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons';
import { useChat } from '../stores/chat';
import { useSession } from '../stores/session';
import { ErrorNotice } from '../components/Feedback';
import { SafeMarkdown } from '../components/SafeMarkdown';
import { ConversationSidebar } from '../components/ConversationSidebar';
import { PlanPreviewCard } from '../components/PlanPreviewCard';
import { DecisionCard } from '../components/DecisionCard';
import { isPlanDecision } from '../utils/decisions';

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
export default function ChatPage({
  initialDraft = '',
}: {
  initialDraft?: string;
}) {
  const generation = useSession((state) => state.generation);
  return <ChatWorkspace key={generation} initialDraft={initialDraft} />;
}
function ChatWorkspace({ initialDraft }: { initialDraft: string }) {
  const {
    messages,
    pending,
    error,
    retryAt,
    send,
    reset,
    initialize,
    initialized,
    threadId,
    historyLoading,
    historyError,
    beforeId,
    select,
    older,
  } = useChat();
  const [sidebar, setSidebar] = useState(() => window.innerWidth > 900);
  const [away, setAway] = useState(false);
  const scroll = useRef<HTMLDivElement>(null);
  const anchor = useRef<{
    height: number;
    top: number;
    id: string | null;
  } | null>(null);
  useEffect(() => {
    initialize();
  }, [initialize, initialized]);
  async function loadOlder() {
    if (
      !scroll.current ||
      !beforeId ||
      historyLoading ||
      pending ||
      anchor.current
    )
      return;
    anchor.current = {
      height: scroll.current.scrollHeight,
      top: scroll.current.scrollTop,
      id: threadId,
    };
    await older();
  }
  function choose(id: string) {
    if (id === threadId) return;
    anchor.current = null;
    setDraft('');
    setAway(false);
    if (window.innerWidth <= 900) setSidebar(false);
    void select(id);
  }
  const [draft, setDraft] = useState(initialDraft);
  const [now, setNow] = useState(() => Date.now());
  const bottom = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (anchor.current && anchor.current.id === threadId) {
      if (!historyLoading && scroll.current) {
        scroll.current.scrollTop =
          anchor.current.top +
          scroll.current.scrollHeight -
          anchor.current.height;
        anchor.current = null;
      }
      return;
    }
    if (!away)
      bottom.current?.scrollIntoView({ behavior: 'instant', block: 'end' });
  }, [messages.length, pending, threadId, historyLoading, away]);
  useEffect(() => {
    if (!retryAt) return;
    const timer = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(timer);
  }, [retryAt]);
  const remaining = Math.max(0, Math.ceil((retryAt - now) / 1000));
  function reloadCurrentConversation() {
    const current = useChat.getState();
    if (!threadId || current.threadId !== threadId || current.pending) return;
    void current.select(threadId);
    void current.loadList();
  }
  function submit() {
    if (
      !draft.trim() ||
      pending ||
      historyLoading ||
      (threadId && !messages.length && historyError) ||
      remaining ||
      draft.length > 12000
    )
      return;
    setAway(false);
    void send(draft);
    setDraft('');
  }
  return (
    <div className="chat-workspace">
      {sidebar && (
        <>
          <button
            className="history-backdrop"
            aria-label="关闭历史会话"
            onClick={() => setSidebar(false)}
          />
          <ConversationSidebar
            close={() => setSidebar(false)}
            onSelect={choose}
          />
        </>
      )}
      <section className="chat-page">
        <header className="chat-header">
          {!sidebar && (
            <Button
              icon={<MenuUnfoldOutlined />}
              aria-label="展开历史会话"
              onClick={() => setSidebar(true)}
            />
          )}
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
              anchor.current = null;
              setAway(false);
              reset();
              setDraft('');
            }}
          >
            新建对话
          </Button>
        </header>
        <div
          className="conversation"
          ref={scroll}
          aria-label="对话内容"
          aria-live="polite"
          onScroll={(event) => {
            const el = event.currentTarget;
            setAway(el.scrollHeight - el.scrollTop - el.clientHeight > 100);
            if (el.scrollTop < 60 && el.scrollHeight > el.clientHeight)
              void loadOlder();
          }}
        >
          <ErrorNotice
            error={historyError}
            retry={
              threadId
                ? () => void (messages.length ? loadOlder() : select(threadId))
                : undefined
            }
          />
          {beforeId && (
            <div className="history-earlier">
              <Button
                size="small"
                loading={historyLoading}
                disabled={pending}
                onClick={() => void loadOlder()}
              >
                加载更早消息
              </Button>
            </div>
          )}
          {historyLoading && !messages.length && (
            <p className="history-earlier" role="status">
              正在读取历史消息…
            </p>
          )}
          {messages.length === 0 && !historyLoading && !historyError ? (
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
                <MessageOutlined /> 登录后可从历史会话继续之前的对话。
              </div>
            </div>
          ) : (
            <div className="message-list">
              {messages.map((item) => (
                <article
                  className={`message message-${item.role}`}
                  key={item.id}
                >
                  <div className="message-avatar">
                    {item.role === 'assistant' ? '✦' : '我'}
                  </div>
                  <div
                    className={
                      item.plan || item.decisions?.length
                        ? 'message-body message-plan'
                        : 'message-body'
                    }
                  >
                    <div className="message-author">
                      {item.role === 'assistant' ? 'HealthPilot' : '你'}
                      {item.status && item.status !== 'READY' && (
                        <Tag
                          color={item.status === 'REJECT' ? 'orange' : 'gold'}
                        >
                          {item.status === 'REJECT'
                            ? '暂无法回答'
                            : item.status === 'WAITING_APPROVAL'
                              ? item.decisions?.length &&
                                item.decisions.every(
                                  (decision) => decision.status !== 'PENDING',
                                )
                                ? '审批已处理'
                                : '待人工审批'
                              : '需要复核'}
                        </Tag>
                      )}
                    </div>
                    <div className="message-bubble">
                      {item.plan && !item.decisions?.some(isPlanDecision) && (
                        <PlanPreviewCard plan={item.plan} />
                      )}
                      {item.role === 'assistant' ? (
                        item.text && <SafeMarkdown text={item.text} />
                      ) : (
                        <p>{item.text}</p>
                      )}
                      {item.decisions?.map((decision) => (
                        <DecisionCard
                          key={decision.id}
                          item={decision}
                          disabled={pending}
                          allowResume={item.status === 'WAITING_APPROVAL'}
                          onResolved={(resolved) => {
                            if (resolved.decisionType === 'MEMORY_CHANGE')
                              reloadCurrentConversation();
                          }}
                          onResumed={reloadCurrentConversation}
                        />
                      ))}
                    </div>
                  </div>
                </article>
              ))}
            </div>
          )}
          {pending && useChat.getState().pendingThread === threadId && (
            <div className="thinking" role="status">
              <span className="thinking-dot" />
              {/计划|方案/.test(messages.at(-1)?.text ?? '')
                ? '正在处理计划请求，生成候选计划可能需要一点时间…'
                : '正在认真整理你的问题，请稍候…'}
            </div>
          )}
          <div ref={bottom} />
        </div>
        {away && (
          <Button
            className="latest-message"
            onClick={() => {
              setAway(false);
              bottom.current?.scrollIntoView({ block: 'end' });
            }}
          >
            回到最新消息
          </Button>
        )}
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
                disabled={
                  !draft.trim() ||
                  pending ||
                  historyLoading ||
                  (!!threadId && !messages.length && !!historyError) ||
                  remaining > 0
                }
              />
            </div>
          </form>
          <p className="composer-hint">
            建议仅供健康管理参考。如有持续不适，请及时寻求专业医疗帮助。
          </p>
        </div>
      </section>
    </div>
  );
}
