import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import logoMark from "../assets/logo-mark.png";

export const PRIVACY_URL = "https://echodesk.us/privacy.html";
export const TERMS_URL = "https://echodesk.us/terms.html";

export function LegalLinks() {
  return (
    <div className="legal">
      <a href={PRIVACY_URL} target="_blank" rel="noreferrer">
        Privacy
      </a>
      <a href={TERMS_URL} target="_blank" rel="noreferrer">
        Terms
      </a>
    </div>
  );
}

export function Brand({ to = "/dashboard" }: { to?: string }) {
  return (
    <Link className="brand" to={to}>
      <img className="brand-mark" src={logoMark} alt="" width={28} height={28} />
      EchoDesk
    </Link>
  );
}

export function ErrorText({ children }: { children: ReactNode }) {
  if (!children) return null;
  return (
    <p className="error" role="alert">
      {children}
    </p>
  );
}

export function Banner({
  tone = "info",
  children,
}: {
  tone?: "info" | "warn" | "danger" | "ok";
  children: ReactNode;
}) {
  const cls = tone === "info" ? "banner" : `banner ${tone}`;
  return <div className={cls}>{children}</div>;
}
