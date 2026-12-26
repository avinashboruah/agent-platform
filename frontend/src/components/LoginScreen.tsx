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
    <div className="min-h-screen flex items-center justify-center bg-[#0e1e37] px-4">
      <div className="w-full max-w-md rounded-2xl border border-[#213a5e] bg-[#0a1629] p-7 shadow-2xl">
        <div className="flex items-center gap-3 mb-5">
          <div className="h-10 w-10 rounded-xl bg-[#2f7077]/25 border border-[#2f7077]/55 flex items-center justify-center text-[#fdd48e]">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div>
            <h1 className="text-lg font-semibold text-[#f3f6fa]">Agent Platform</h1>
            <p className="text-xs text-[#8fa7c7]">Local workspace · protected</p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="access-token" className="block text-xs font-medium text-[#b9cde6] mb-1.5">
              Access Token
            </label>
            <div className="relative">
              <Lock className="h-4 w-4 text-[#6f89ab] absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                id="access-token"
                type="password"
                value={token}
                onChange={(e) => setToken(e.target.value)}
                placeholder="Paste token from terminal"
                autoComplete="off"
                autoFocus
                className="w-full rounded-lg border border-[#213a5e] bg-[#132642] pl-9 pr-3 py-2.5 text-sm text-[#f3f6fa] placeholder:text-[#6f89ab] focus:outline-none focus:ring-2 focus:ring-[#fdd48e]/60"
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
            className="w-full rounded-lg bg-[#fdd48e] hover:bg-[#ffe0a8] disabled:opacity-50 disabled:cursor-not-allowed py-2.5 text-sm font-semibold text-[#0e1e37] transition"
          >
            {busy ? "Signing in..." : "Sign in"}
          </button>
        </form>

        <p className="mt-5 text-[11px] leading-relaxed text-[#6f89ab]">
          Your token is exchanged for a secure session cookie and cleared immediately. API keys stay on your computer.
        </p>
      </div>
    </div>
  );
}
