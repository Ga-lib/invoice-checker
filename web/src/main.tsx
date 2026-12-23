import { ChartPie, Download, FileCheck2, LogOut, ReceiptText, UserRound, Users } from "lucide-react";
import { Component, type ReactNode, StrictMode, useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Link, NavLink, Route, Routes, useLocation } from "react-router";
import { api, type User } from "./api";
import "./base.css";
import { AccountPage } from "./AccountPage";
import { CheckPage } from "./CheckPage";
import { HomePage } from "./HomePage";
import { install, isInstalled, onInstallChange } from "./install";
import { ListPage } from "./ListPage";
import { LoginPage } from "./LoginPage";
import { Loading, Problem } from "./Parts";
import { UploadPage } from "./UploadPage";
import { UsersPage } from "./UsersPage";
import "./app.css";

type Me = { user: (User & { visitor: boolean }) | null; demo: boolean; paid_ai: boolean };

function App() {
  const [me, setMe] = useState<Me>();
  const [error, setError] = useState("");
  const wantsDemo = useRef(new URLSearchParams(location.search).has("demo"));

  const load = useCallback(async () => {
    setError("");
    try {
      let next = await api<Me>("/me");
      if (wantsDemo.current) {
        wantsDemo.current = false;
        history.replaceState(null, "", "/app");
        if (!next.user && next.demo) {
          await api("/demo", "POST");
          next = await api<Me>("/me");
        }
      }
      setMe(next);
    } catch (problem) {
      setError((problem as Error).message);
    }
  }, []);

  useEffect(() => {
    void load();
    const signedOut = () => setMe((old) => old && { ...old, user: null });
    window.addEventListener("signed-out", signedOut);
    return () => window.removeEventListener("signed-out", signedOut);
  }, [load]);

  const { pathname } = useLocation();
  useEffect(() => {
    // Keep the braces. New browsers return a promise here, and React would call it as a clean-up.
    window.scrollTo(0, 0);
  }, [pathname]);

  if (!me)
    return (
      <main className="page starting">
        {error ? (
          <>
            <Problem>{error}</Problem>
            <button onClick={load}>Try again</button>
          </>
        ) : (
          <>
            <p>Starting. The first visit can take a minute.</p>
            <Loading />
          </>
        )}
      </main>
    );
  if (!me.user) return <LoginPage demo={me.demo} done={load} />;

  const user = me.user;
  const canReview = user.role !== "viewer";
  const signOut = () => api("/logout", "POST").finally(load);
  return (
    <div className="shell">
      <header className="top">
        <Link to="/" className="brand">
          <img src="/icon.svg" alt="" width="36" height="36" />
          <span>Invoice check</span>
        </Link>
        <Install />
        {user.visitor ? (
          <button className="plain" onClick={signOut} aria-label={`Sign out ${user.name}`}>
            <LogOut size={20} aria-hidden />
            <span className="hide-small">Sign out</span>
          </button>
        ) : (
          <Link to="/account" className="button plain" aria-label="My account">
            <UserRound size={20} aria-hidden />
            <span className="hide-small">{user.name}</span>
          </Link>
        )}
      </header>
      <nav className="dock" aria-label="Main">
        <NavLink to="/" end>
          <ChartPie aria-hidden />
          Overview
        </NavLink>
        <NavLink to="/invoices">
          <ReceiptText aria-hidden />
          Bills
        </NavLink>
        {canReview && (
          <NavLink to="/new" className="main">
            <FileCheck2 aria-hidden />
            Check
          </NavLink>
        )}
        {user.role === "admin" && (
          <NavLink to="/people">
            <Users aria-hidden />
            People
          </NavLink>
        )}
      </nav>
      <main className="page">
        <Routes>
          <Route path="/" element={<HomePage canReview={canReview} />} />
          <Route path="/invoices" element={<ListPage canReview={canReview} markSamples={!user.visitor} />} />
          <Route path="/new" element={<UploadPage canReview={canReview} paidAi={me.paid_ai} />} />
          <Route path="/invoices/:id" element={<CheckPage canReview={canReview} isAdmin={user.role === "admin"} />} />
          <Route path="/account" element={<AccountPage me={user} signOut={signOut} />} />
          <Route path="/people" element={<UsersPage me={user} />} />
          <Route
            path="*"
            element={
              <div className="tile">
                <h1>Page not found</h1>
                <Link to="/">Go to the overview</Link>
              </div>
            }
          />
        </Routes>
      </main>
    </div>
  );
}

/** Shows a way out instead of an empty page when something breaks. */
class Safety extends Component<{ children: ReactNode }, { broken: boolean }> {
  state = { broken: false };
  static getDerivedStateFromError = () => ({ broken: true });
  render() {
    if (!this.state.broken) return this.props.children;
    return (
      <main className="page starting">
        <h1>This page stopped working</h1>
        <p>Your bills are safe. Load the page again.</p>
        <button onClick={() => location.assign("/app")}>Load again</button>
      </main>
    );
  }
}

function Install() {
  const [hidden, setHidden] = useState(isInstalled);
  const [help, setHelp] = useState("");
  useEffect(() => onInstallChange(() => setHidden(isInstalled())), []);
  if (hidden) return null;
  return (
    <div className="installer">
      <button
        className="plain"
        aria-label="Install"
        onClick={async () => setHelp(help ? "" : await install())}
      >
        <Download size={20} aria-hidden />
        <span className="hide-tiny">Install</span>
      </button>
      {help && (
        <p className="tip" role="status">
          {help}
        </p>
      )}
    </div>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Safety>
      <BrowserRouter basename="/app">
        <App />
      </BrowserRouter>
    </Safety>
  </StrictMode>,
);
