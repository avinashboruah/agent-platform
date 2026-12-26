import { Bell, LogOut, ShieldCheck } from "lucide-react";
import type { HostMeta } from "../types";

interface SettingsViewProps {
  meta: HostMeta | null;
  onLogout: () => Promise<void>;
}

export function SettingsView({ meta, onLogout }: SettingsViewProps) {
  return (
    <div className="p-6 max-w-3xl mx-auto divide-y divide-[#213a5e] border-t border-b border-[#213a5e]">
      <section className="py-5 flex items-center justify-between gap-4">
        <div className="flex items-start gap-3">
          <Bell className="h-4 w-4 text-[#fdd48e] mt-0.5 shrink-0" />
          <div className="space-y-0.5">
            <div className="text-sm font-medium text-[#f3f6fa]">Notifications</div>
            <p className="text-xs text-[#8fa7c7]">
              Reminder push alerts via Apprise.
            </p>
          </div>
        </div>
        <span
          className={`text-xs font-medium shrink-0 ${
            meta?.notifications_configured ? "text-[#fdd48e]" : "text-[#6f89ab]"
          }`}
        >
          {meta?.notifications_configured ? "Connected" : "Not configured"}
        </span>
      </section>

      <section className="py-5 flex items-start gap-3">
        <ShieldCheck className="h-4 w-4 text-[#2f7077] mt-0.5 shrink-0" />
        <div className="space-y-0.5">
          <div className="text-sm font-medium text-[#f3f6fa]">Local security</div>
          <p className="text-xs text-[#8fa7c7] max-w-[58ch] leading-relaxed">
            Runs strictly on loopback with protected session cookies. API keys and OAuth tokens
            stay on your computer and are never sent to the browser.
          </p>
        </div>
      </section>

      <section className="py-5 flex items-center justify-between gap-4">
        <div>
          <div className="text-sm font-medium text-[#f3f6fa]">Session</div>
          <p className="text-xs text-[#8fa7c7]">Sign out and clear your session cookie.</p>
        </div>
        <button
          type="button"
          onClick={onLogout}
          className="inline-flex items-center gap-1.5 rounded-lg border border-[#2f7077]/65 bg-[#2f7077]/25 hover:bg-[#2f7077]/40 px-3.5 py-2 text-xs font-medium text-[#f3f6fa] transition"
        >
          <LogOut className="h-3.5 w-3.5" />
          Sign out
        </button>
      </section>
    </div>
  );
}
