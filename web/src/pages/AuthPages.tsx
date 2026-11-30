import { FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Brand, ErrorText, LegalLinks } from "../components/ui";
import { useAuth } from "../lib/auth";
import { PASSWORD_RULES } from "../lib/password";

export function LoginPage() {
  const auth = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [resetSent, setResetSent] = useState(false);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await auth.signIn(email, password);
      navigate("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not sign in.");
    } finally {
      setBusy(false);
    }
  }

  async function onReset() {
    if (!email.trim()) {
      setError("Enter your email, then ask for a reset link.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await auth.sendReset(email);
      setResetSent(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send the reset email.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-wrap">
      <form className="auth-card stack" onSubmit={onSubmit}>
        <Brand to="/" />
        <div>
          <h1>Sign in</h1>
          <p className="lede">Review calls, receptionists, and billing for your EchoDesk account.</p>
        </div>
        {!auth.configured ? (
          <p className="banner warn">
            Add VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY to sign in. You can still open the{" "}
            <Link to="/demo/dashboard">sample preview</Link>.
          </p>
        ) : null}
        <label className="field">
          <span>Email</span>
          <input
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </label>
        <label className="field">
          <span>Password</span>
          <input
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </label>
        <ErrorText>{error}</ErrorText>
        {resetSent ? <p className="banner ok">Password reset email sent.</p> : null}
        <button className="btn" type="submit" disabled={busy || !auth.configured}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
        <button className="btn quiet" type="button" onClick={onReset} disabled={busy || !auth.configured}>
          Email me a reset link
        </button>
        <p className="lede">
          New to EchoDesk? <Link to="/signup">Create an account</Link>
        </p>
        <LegalLinks />
      </form>
    </div>
  );
}

export function SignupPage() {
  const auth = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const result = await auth.signUp(email, password);
      if (result === "session") navigate("/onboarding");
      else setConfirm(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create the account.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-wrap">
      <form className="auth-card stack" onSubmit={onSubmit}>
        <Brand to="/" />
        <div>
          <h1>Create your account</h1>
          <p className="lede">Use the email you want for billing and call confirmations.</p>
        </div>
        {confirm ? (
          <p className="banner ok">
            Check your inbox to confirm this email, then sign in. The link returns you to this site.
          </p>
        ) : (
          <>
            <label className="field">
              <span>Email</span>
              <input
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(event) => setEmail(event.target.value)}
              />
            </label>
            <label className="field">
              <span>Password</span>
              <input
                type="password"
                autoComplete="new-password"
                required
                value={password}
                onChange={(event) => setPassword(event.target.value)}
              />
            </label>
            <ul className="lede" style={{ paddingLeft: 18 }}>
              {PASSWORD_RULES.map((rule) => (
                <li key={rule.label}>{rule.label}</li>
              ))}
            </ul>
            <ErrorText>{error}</ErrorText>
            <button className="btn" type="submit" disabled={busy || !auth.configured}>
              {busy ? "Creating account…" : "Create account"}
            </button>
          </>
        )}
        <p className="lede">
          Already have an account? <Link to="/login">Sign in</Link>
        </p>
        <LegalLinks />
      </form>
    </div>
  );
}

export function ResetPasswordPage() {
  const auth = useAuth();
  const navigate = useNavigate();
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await auth.updatePassword(password);
      navigate("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update the password.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-wrap">
      <form className="auth-card stack" onSubmit={onSubmit}>
        <Brand to="/login" />
        <div>
          <h1>Choose a new password</h1>
          <p className="lede">Open this page from the reset email so your session is ready.</p>
        </div>
        <label className="field">
          <span>New password</span>
          <input
            type="password"
            autoComplete="new-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </label>
        <ErrorText>{error}</ErrorText>
        <button className="btn" type="submit" disabled={busy}>
          {busy ? "Saving…" : "Update password"}
        </button>
        <LegalLinks />
      </form>
    </div>
  );
}
