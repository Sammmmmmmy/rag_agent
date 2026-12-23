import { Link, NavLink, Outlet, useLocation } from 'react-router-dom';

const iconProps = {
  width: 20,
  height: 20,
  viewBox: '0 0 24 24',
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.7,
  strokeLinecap: 'round' as const,
  strokeLinejoin: 'round' as const,
  'aria-hidden': true,
};

function BrandMark() {
  return (
    <svg
      className="brand-mark"
      width="36"
      height="36"
      viewBox="0 0 40 40"
      fill="none"
      aria-hidden="true"
    >
      <path
        d="M20 34V18"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinecap="round"
      />
      <path
        d="M20 20C14.2 20 10.2 16.4 9 9.6c6.1 0 10.1 3.7 11 10.4Z"
        fill="currentColor"
        fillOpacity=".78"
      />
      <path
        d="M20 25c5.8 0 9.8-3.6 11-10.4-6.1 0-10.1 3.7-11 10.4Z"
        fill="currentColor"
        fillOpacity=".4"
      />
    </svg>
  );
}

function ChatIcon() {
  return (
    <svg {...iconProps}>
      <path d="M5 5.5h14v10H9l-4 3v-13Z" />
      <path d="M8 9.5h8M8 12.5h5" />
    </svg>
  );
}

function BookIcon() {
  return (
    <svg {...iconProps}>
      <path d="M5 5.5c2.5-.5 4.6.2 7 2v11c-2.4-1.7-4.5-2.4-7-2v-11Z" />
      <path d="M19 5.5c-2.5-.5-4.6.2-7 2v11c2.4-1.7 4.5-2.4 7-2v-11Z" />
    </svg>
  );
}

function TraceIcon() {
  return (
    <svg {...iconProps}>
      <path d="M6 6.5h8a3 3 0 0 1 0 6H9a3 3 0 0 0 0 6h9" />
      <circle cx="6" cy="6.5" r="1.2" fill="currentColor" stroke="none" />
      <circle cx="18" cy="18.5" r="1.2" fill="currentColor" stroke="none" />
    </svg>
  );
}

const navItems = [
  { to: '/chat', label: '问答', icon: <ChatIcon />, end: true },
  { to: '/kb', label: '知识库', icon: <BookIcon />, end: false },
  { to: '/trace', label: '轨迹', icon: <TraceIcon />, end: false },
];

function currentSection(pathname: string): string {
  if (pathname.startsWith('/kb')) {
    return '知识库';
  }
  if (pathname.startsWith('/trace')) {
    return '轨迹';
  }
  return '问答';
}

export function AppShell() {
  const location = useLocation();
  const section = currentSection(location.pathname);
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <Link className="brand" to="/chat" aria-label="青禾知识台">
          <BrandMark />
          <span className="brand-text">
            <span className="brand-name">青禾</span>
            <span className="brand-sub">知识台</span>
          </span>
        </Link>
        <nav className="nav" aria-label="主导航">
          {navItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
            >
              {item.icon}
              <span>{item.label}</span>
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-foot">
          <p className="sidebar-promise">
            <span className="sidebar-dot" />
            本地知识库
          </p>
          <p className="sidebar-note">文档保存在本机</p>
        </div>
      </aside>
        <div className="workspace">
          <header className="topbar">
            <div className="topbar-crumb">
              <span className="topbar-root">工作台</span>
              <span className="topbar-divider" aria-hidden="true">/</span>
              <span className="topbar-current">{section}</span>
            </div>
            <div className="topbar-actions">
              <span className="topbar-status">
                <span className="topbar-status-dot" aria-hidden="true" />
                仅依据已导入文档
              </span>
              <span className="topbar-badge">本地运行</span>
            </div>
          </header>
          <main className="main">
            <Outlet />
          </main>
        </div>
    </div>
  );
}
