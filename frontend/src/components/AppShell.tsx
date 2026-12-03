import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../hooks/useAuth";

type NavItem = { to: string; label: string; icon: string; perm?: string; orgAdmin?: boolean };
type NavGroup = { label: string; items: NavItem[] };
const GROUPS: NavGroup[] = [
  { label: "Workspace", items: [
    { to: "/assistant", label: "AI Assistant", icon: "A" }, { to: "/knowledge", label: "Knowledge Hub", icon: "K" },
    { to: "/connections", label: "Data Connections", icon: "D", orgAdmin: true }, { to: "/analytics", label: "Analytics & Reports", icon: "R", perm: "analytics:report" }, { to: "/weather", label: "Weather & Climate", icon: "W" },
  ] },
  { label: "Administration", items: [{ to: "/agents", label: "Agent Control Center", icon: "M", perm: "agents:manage" }, { to: "/settings", label: "Organization Settings", icon: "S", orgAdmin: true }] },
];

export default function AppShell() {
  const { me, can, logout } = useAuth(); const [open, setOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("ngo.sidebar.collapsed") === "1"); const [accountOpen, setAccountOpen] = useState(false);
  const loc = useLocation(); const nav = useNavigate(); const isOrgAdmin = me?.tenant_role === "owner" || me?.tenant_role === "admin";
  useEffect(() => { localStorage.setItem("ngo.sidebar.collapsed", collapsed ? "1" : "0"); }, [collapsed]);
  function signOut() { logout(); nav("/login", { replace: true }); }
  return <div className={`app${collapsed ? " sidebar-collapsed" : ""}`}>
    {open && <div className="scrim" onClick={() => setOpen(false)} />}
    <aside className={`sidebar${open ? " open" : ""}`} aria-label="Primary navigation">
      <div className="brand"><div className="brand-mark">N</div>{!collapsed && <div><b>Global NGO AI</b><span>Intelligence Platform</span></div>}</div>
      <div className="org-context"><div className="org-avatar">O</div>{!collapsed && <div><span className="eyebrow">Organization</span><b>Current workspace</b></div>}</div>
      <nav className="nav">{GROUPS.map(group => <section className="nav-group" key={group.label}><span className="nav-label">{collapsed ? group.label.slice(0, 1) : group.label}</span>{group.items.filter(item => (!item.perm || can(item.perm)) && (!item.orgAdmin || isOrgAdmin)).map(item => <NavLink key={item.to} to={item.to} title={collapsed ? item.label : undefined}><span aria-hidden>{item.icon}</span>{!collapsed && item.label}</NavLink>)}</section>)}</nav>
      <button className="sidebar-toggle" onClick={() => setCollapsed(v => !v)} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}>{collapsed ? ">" : "<"}</button>
    </aside>
    <div className="main"><header className="topbar"><button className="btn sm mobile-menu" aria-label="Open navigation" onClick={() => setOpen(true)}>Menu</button><button className="top-collapse" onClick={() => setCollapsed(v => !v)} aria-label="Toggle sidebar">{collapsed ? ">" : "<"}</button><div className="breadcrumbs">Global NGO AI <span>/</span> {loc.pathname.startsWith("/assistant") ? "AI Assistant" : loc.pathname.slice(1) || "Overview"}</div><div className="top-actions"><div className="account-wrap"><button className="account-button" aria-expanded={accountOpen} onClick={() => setAccountOpen(v => !v)}><span className="avatar">{(me?.username || "?").slice(0, 1).toUpperCase()}</span><span className="account-name">{me?.username ?? "Account"}</span><span aria-hidden>v</span></button>{accountOpen && <div className="account-menu" role="menu"><div className="account-summary"><b>{me?.username ?? "Account"}</b><span>{me?.tenant_role ?? me?.role ?? "Member"}</span></div><button role="menuitem" onClick={() => { setAccountOpen(false); nav("/profile"); }}>My profile</button><button role="menuitem" onClick={() => { setAccountOpen(false); nav("/settings"); }}>Account settings</button><button role="menuitem" onClick={signOut}>Sign out</button></div>}</div></div></header><main className="content"><Outlet /></main></div>
  </div>;
}
