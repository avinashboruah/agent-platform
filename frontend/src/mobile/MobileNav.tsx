import { MessageSquare } from "lucide-react";
import teddyBearIcon from "../assets/teddy-bear.png";
import type { ViewId } from "../shared/types";

interface MobileNavProps {
  activeView: ViewId;
  onSelect: (view: ViewId) => void;
}

const MORE_VIEW_IDS: ReadonlySet<ViewId> = new Set([
  "more",
  "planner",
  "tasks",
  "calendar",
  "plans",
  "approvals",
  "profile",
  "skills",
  "tools",
  "personality",
  "settings",
]);

function MoreGridIcon({ active }: { active: boolean }) {
  const fill = active ? "currentColor" : "none";
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      className="h-5 w-5"
      fill={fill}
      stroke="currentColor"
      strokeWidth="1.9"
    >
      <circle cx="8" cy="8" r="3.2" />
      <circle cx="16" cy="8" r="3.2" />
      <circle cx="8" cy="16" r="3.2" />
      <circle cx="16" cy="16" r="3.2" />
    </svg>
  );
}

export function MobileNav({ activeView, onSelect }: MobileNavProps) {
  const isChat = activeView === "chat";
  const isHome = activeView === "home";
  const isMore = MORE_VIEW_IDS.has(activeView);

  const sideBtnClass = (active: boolean) =>
    `h-10 w-12 rounded-full inline-flex items-center justify-center transition ${
      active
        ? "text-app-accent"
        : "text-app-text-muted active:text-app-text"
    }`;

  return (
    <nav
      aria-label="Primary navigation"
      className="pointer-events-none fixed bottom-0 inset-x-0 z-30 bg-transparent px-3 pt-7 pb-[calc(0.55rem+env(safe-area-inset-bottom))]"
    >
      <div className="pointer-events-auto relative h-[58px] mx-auto max-w-[440px]">
        {/* Unified bar shape: shorter 58px height with a tight curved cradle around Home. */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 flex items-stretch drop-shadow-[0_6px_16px_rgba(0,0,0,0.18)]"
        >
          <div className="flex-1 rounded-l-[28px] bg-app-surface border-y border-l border-app-border" />
          <svg
            viewBox="0 0 164 58"
            className="w-[164px] h-[58px] shrink-0 -mx-px block"
            fill="none"
          >
            <path
              d="M0,0 L12,0 C40,0 40,44 82,44 C124,44 124,0 152,0 L164,0 L164,58 L0,58 Z"
              fill="var(--bg-surface)"
            />
            <path
              d="M0,0.5 L12,0.5 C40,0.5 40,44 82,44 C124,44 124,0.5 152,0.5 L164,0.5"
              stroke="var(--border-soft)"
              strokeWidth="1"
            />
            <line x1="0" y1="57.5" x2="164" y2="57.5" stroke="var(--border-soft)" strokeWidth="1" />
          </svg>
          <div className="flex-1 rounded-r-[28px] bg-app-surface border-y border-r border-app-border" />
        </div>

        {/* Left & right buttons inside the curved bar */}
        <div className="relative z-10 h-full flex items-center justify-between px-3">
          <div className="flex-1 flex items-center justify-center pr-[66px]">
            <button
              type="button"
              onClick={() => onSelect("chat")}
              aria-label="Chat"
              aria-current={isChat ? "page" : undefined}
              className={sideBtnClass(isChat)}
            >
              <MessageSquare className="h-5 w-5" strokeWidth={isChat ? 2.2 : 1.8} />
            </button>
          </div>

          <div className="flex-1 flex items-center justify-center pl-[66px]">
            <button
              type="button"
              onClick={() => onSelect("more")}
              aria-label="More"
              aria-current={isMore ? "page" : undefined}
              className={sideBtnClass(isMore)}
            >
              <MoreGridIcon active={isMore} />
            </button>
          </div>
        </div>

        {/* Floating raised center Home button */}
        <button
          type="button"
          onClick={() => onSelect("home")}
          aria-label="Home"
          aria-current={isHome ? "page" : undefined}
          className={`absolute left-1/2 -top-[24px] -translate-x-1/2 z-20 h-[56px] w-[56px] rounded-full inline-flex items-center justify-center border shadow-[0_6px_18px_rgba(0,0,0,0.28)] active:scale-95 transition ${
            isHome
              ? "bg-app-surface border-app-accent ring-2 ring-app-accent/35"
              : "bg-app-raised border-app-border hover:border-app-brand"
          }`}
        >
          <img
            src={teddyBearIcon}
            alt=""
            className="h-9 w-9 object-contain pointer-events-none select-none"
          />
        </button>
      </div>
    </nav>
  );
}
