import { useState, type FormEvent } from "react";
import { Lock, ShieldCheck } from "lucide-react";

interface LoginScreenProps {
  onLogin: (token: string) => Promise<void>;
  error: string | null;
}

export function LoginScreen({ onLogin, error }: LoginScreenProps) {
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const cleaned = token.trim();
    if (!cleaned || busy) return;
    setToken("");
    setBusy(true);
    try {
      await onLogin(cleaned);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-app-base px-4">
      <div className="w-full max-w-md rounded-2xl border border-app-border bg-app-deep p-7 shadow-2xl">
        <div className="flex items-center gap-3 mb-5">
          <div className="h-10 w-10 rounded-xl bg-app-brand/25 border border-app-brand/55 flex items-center justify-center text-app-accent">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div>
            <h1 className="text-lg font-semibold text-app-text">Agent Platform</h1>
            <p className="text-xs text-app-text-muted">Local workspace · protected</p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="access-token" className="block text-xs font-medium text-app-text-soft mb-1.5">
              Access Token
            </label>
            <div className="relative">
              <Lock className="h-4 w-4 text-app-text-muted absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                id="access-token"
                type="password"
                value={token}
                onChange={(e) => setToken(e.target.value)}
                placeholder="Paste token from terminal"
                autoComplete="off"
                autoFocus
                className="w-full rounded-xl border border-app-border bg-app-surface pl-9 pr-3 py-2.5 text-sm text-app-text placeholder:text-app-text-muted focus:outline-none focus:ring-2 focus:ring-app-accent/60"
              />
            </div>
          </div>

          {error && (
            <div className="rounded-lg border border-red-400/35 bg-red-500/10 px-3 py-2 text-xs text-red-200">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={busy || !token.trim()}
            className="w-full min-h-[42px] rounded-xl bg-app-accent hover:bg-app-accent-hover disabled:opacity-50 disabled:cursor-not-allowed py-2.5 text-sm font-semibold text-app-accent-ink transition"
          >
            {busy ? "Signing in..." : "Sign in"}
          </button>
        </form>

        <p className="mt-5 text-[11px] leading-relaxed text-app-text-muted">
          Your token is exchanged for a secure session cookie and cleared immediately. API keys stay on your computer.
        </p>
      </div>
    </div>
  );
}
