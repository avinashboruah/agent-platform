import { Suspense, lazy, useRef } from "react";
import { LoginScreen } from "./components/LoginScreen";
import { useAppController } from "./shared/hooks/useAppController";
import { useChatController } from "./shared/hooks/useChatController";
import { useIsMobile } from "./shared/hooks/useIsMobile";
import { useTheme } from "./shared/hooks/useTheme";

const DesktopShell = lazy(() =>
  import("./desktop/DesktopShell").then((m) => ({ default: m.DesktopShell })),
);
const MobileShell = lazy(() =>
  import("./mobile/MobileShell").then((m) => ({ default: m.MobileShell })),
);

export function App() {
  const isMobile = useIsMobile();
  const { theme, setTheme } = useTheme();
  const resetChatRef = useRef<() => void>(() => {});
  const app = useAppController(() => resetChatRef.current());
  const chat = useChatController({
    timezone: app.timezone,
    activeConversationId: app.activeConversationId,
    sending: app.sending,
    onSend: app.handleSend,
    onRefresh: app.refreshAll,
  });
  resetChatRef.current = chat.resetForSessionChange;

  if (app.authState === "checking") {
    return (
      <div className="min-h-screen flex items-center justify-center bg-app-base text-xs text-app-text-muted">
        Connecting to local host...
      </div>
    );
  }

  if (app.authState === "signed_out") {
    return <LoginScreen onLogin={app.handleLogin} error={app.loginError} />;
  }

  return (
    <>
      {/* Kept mounted above the shell switch so active LiveKit calls survive resize/rotation. */}
      <div ref={chat.voiceCall.audioHostRef} className="hidden" aria-hidden="true" />
      <Suspense
        fallback={
          <div className="min-h-screen flex items-center justify-center bg-app-base text-xs text-app-text-muted">
            Loading interface...
          </div>
        }
      >
        {isMobile ? (
          <MobileShell app={app} chat={chat} theme={theme} onSetTheme={setTheme} />
        ) : (
          <DesktopShell app={app} chat={chat} theme={theme} onSetTheme={setTheme} />
        )}
      </Suspense>
    </>
  );
}
