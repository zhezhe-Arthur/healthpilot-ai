import { useState } from 'react';
import { App, Avatar, Button, Drawer } from 'antd';
import {
  AppstoreOutlined,
  CommentOutlined,
  UserOutlined,
  FlagOutlined,
  CalendarOutlined,
  BarChartOutlined,
  LogoutOutlined,
  MenuOutlined,
  ArrowUpOutlined,
} from '@ant-design/icons';
import { NavLink, Outlet, useLocation } from 'react-router';
import { useSession } from '../stores/session';
import { logout } from '../api/client';

const links = [
  { to: '/', label: '健康总览', icon: <AppstoreOutlined /> },
  { to: '/chat', label: 'AI 健康助手', icon: <CommentOutlined /> },
  { to: '/profile', label: '健康画像', icon: <UserOutlined /> },
  { to: '/goals', label: '健康目标', icon: <FlagOutlined /> },
  { to: '/plans', label: '每周计划', icon: <CalendarOutlined /> },
  { to: '/assessments', label: '每周评估', icon: <BarChartOutlined /> },
];
export default function AppLayout() {
  const [open, setOpen] = useState(false);
  const email = useSession((s) => s.email);
  const generation = useSession((s) => s.generation);
  const { message } = App.useApp();
  const location = useLocation();
  const navigation = (
    <>
      <NavLink className="brand" to="/">
        <span className="brand-mark">
          H<span>+</span>
        </span>
        HealthPilot
      </NavLink>
      <span className="nav-caption">我的健康空间</span>
      <nav aria-label="主导航">
        {links.map((link) => (
          <NavLink
            key={link.to}
            to={link.to}
            end={link.to === '/'}
            onClick={() => setOpen(false)}
          >
            {link.icon}
            <span>{link.label}</span>
            {link.to === '/chat' && <span className="ai-badge">AI</span>}
          </NavLink>
        ))}
      </nav>
      <div className="sidebar-bottom">
        <div className="sidebar-note">
          <span className="small-spark">✦</span>
          <strong>每一小步，都有意义</strong>
          <p>
            不必追求完美。
            <br />
            从本周的一点改变开始。
          </p>
          <NavLink to="/chat" onClick={() => setOpen(false)}>
            和助手聊聊 <ArrowUpOutlined rotate={45} />
          </NavLink>
        </div>
        <div className="account">
          <Avatar icon={<UserOutlined />} />
          <div>
            <strong>我的账号</strong>
            <span title={email}>{email}</span>
          </div>
          <Button
            type="text"
            aria-label="退出登录"
            icon={<LogoutOutlined />}
            onClick={() =>
              void logout().then((revoked) => {
                if (!revoked)
                  void message.warning(
                    '已清除本地登录。服务端会话撤销未确认，请在网络恢复后检查账号会话。',
                  );
              })
            }
          />
        </div>
      </div>
    </>
  );
  return (
    <div className="app-layout">
      <aside className="sidebar">{navigation}</aside>
      <Drawer
        placement="left"
        open={open}
        onClose={() => setOpen(false)}
        size={268}
        styles={{
          body: {
            padding: 24,
            background: '#152e32',
            display: 'flex',
            flexDirection: 'column',
          },
        }}
        className="mobile-drawer"
      >
        {navigation}
      </Drawer>
      <div className="workspace">
        <header className="topbar">
          <div>
            <Button
              className="mobile-menu"
              type="text"
              icon={<MenuOutlined />}
              aria-label="打开导航"
              onClick={() => setOpen(true)}
            />
            <span>个人健康空间</span>
            <span className="topbar-slash">/</span>
            <strong>
              {links.find((link) => link.to === location.pathname)?.label ||
                'HealthPilot'}
            </strong>
          </div>
          <span className="private-label">
            <span />
            仅你可见
          </span>
        </header>
        <main
          className={`main-content ${location.pathname === '/chat' ? 'chat-main' : ''}`}
          key={generation}
        >
          <Outlet />
        </main>
        <footer className="app-footer">
          AI 提供健康管理建议，不替代专业医疗诊断。
        </footer>
      </div>
    </div>
  );
}
