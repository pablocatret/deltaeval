import { NavLink, useLocation } from "react-router-dom";
import { useEffect, useMemo, useState } from "react";
import type { PropsWithChildren } from "react";
import { getClientConfig } from "../lib/api";
import deltaEvalLogo from "../assets/deltaeval-logo.svg";
import { GuidedTour } from "./GuidedTour";

const NAV_ITEMS = [
  { to: "/runs", label: "Runs", code: "01" },
  { to: "/run-jobs", label: "Run Jobs", code: "02" },
  { to: "/comparisons", label: "Comparisons", code: "03" },
  { to: "/datasets", label: "Datasets", code: "04" },
  { to: "/failures", label: "Failures", code: "05" },
  { to: "/release-control", label: "Release Control", code: "06" },
  { to: "/settings", label: "Settings", code: "07" }
];

export function AppShell({ children }: PropsWithChildren) {
  const location = useLocation();
  const [clientConfig, setClientConfig] = useState(() => getClientConfig());
  const activeItem = useMemo(
    () =>
      [...NAV_ITEMS]
        .sort((left, right) => right.to.length - left.to.length)
        .find((item) => location.pathname === item.to || location.pathname.startsWith(`${item.to}/`)),
    [location.pathname]
  );

  useEffect(() => {
    const listener = () => setClientConfig(getClientConfig());
    window.addEventListener("deltaeval:client-config", listener);
    return () => window.removeEventListener("deltaeval:client-config", listener);
  }, []);

  return (
    <div className="shell">
      <aside className="shell__sidebar">
        <div className="shell__brand" data-tour="brand">
          <div className="shell__brandLockup">
            <img className="shell__logo" src={deltaEvalLogo} alt="DeltaEval logo" width="168" height="48" />
          </div>
          <span className="shell__eyebrow">Evaluation Console</span>
          <p>Self-hosted review of runs, trace evidence, regressions, failures, and release decisions.</p>
        </div>
        <nav className="shell__nav" aria-label="Main" data-tour="nav">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              aria-label={item.label}
              className={({ isActive }) => `shell__navItem${isActive ? " shell__navItem--active" : ""}`}
            >
              <span>{item.code}</span>
              <strong>{item.label}</strong>
            </NavLink>
          ))}
        </nav>
        <div className="shell__status" aria-label="System context">
          <span>MODE self-hosted</span>
          <span>API {shortUrl(clientConfig.apiBaseUrl)}</span>
          <span>AUTH {clientConfig.apiKey ? "api key set" : "open/local"}</span>
        </div>
      </aside>
      <main className="shell__main">
        <div className="shell__topline">
          <span>DeltaEval / {activeItem?.label ?? "Evaluation Console"}</span>
          <span>{location.pathname}</span>
        </div>
        {children}
      </main>
      <GuidedTour />
    </div>
  );
}

function shortUrl(value: string) {
  return value.replace(/^https?:\/\//, "").replace(/\/+$/, "");
}
