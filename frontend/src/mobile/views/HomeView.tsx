import { NotebookPen } from "lucide-react";
import type { AvatarMood, AvatarState, AvatarStateDefinition } from "open-bot-avatar";
import { LifeAgentAvatar } from "../../components/LifeAgentAvatar";
import { TEDDY_BEAR_AVATAR } from "../../shared/lifeAgentAvatar";

interface MobileHomeViewProps {
  avatarState: AvatarState | AvatarStateDefinition;
  avatarMood: AvatarMood;
  isSleeping: boolean;
  onWake: () => void;
}

// Symmetric bowl arc offsets hugging above the curved bottom nav bar.
const ARC_OFFSETS = ["mt-0", "mt-4", "mt-7", "mt-4", "mt-0"] as const;

export function MobileHomeView({
  avatarState,
  avatarMood,
  isSleeping,
  onWake,
}: MobileHomeViewProps) {
  return (
    <div
      className="relative min-h-full flex flex-col items-center justify-center px-4 pt-[env(safe-area-inset-top)] pb-[36px]"
      aria-label="Home"
    >
      <div className="relative flex flex-col items-center">
        <button
          type="button"
          onClick={onWake}
          aria-label={isSleeping ? "Wake up Teddy Bear" : "Teddy Bear"}
          className="relative z-30 rounded-full active:scale-95 transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-app-accent"
        >
          <LifeAgentAvatar
            definition={TEDDY_BEAR_AVATAR}
            state={avatarState}
            mood={avatarMood}
            size={272}
            color="#9c6038"
            eyeColor="#1a1620"
          />
        </button>

        {/* Upgraded Cozy Flat layered round stage */}
        <div
          aria-hidden="true"
          className="relative z-10 -mt-[70px] flex flex-col items-center"
        >
          {/* Top face + inner accent ring + contact shadow */}
          <div className="relative z-20 h-[54px] w-[248px] rounded-[100%] border border-app-border bg-app-surface shadow-[inset_0_2px_0_rgba(255,255,255,0.08)] flex items-center justify-center">
            <div className="h-[38px] w-[212px] rounded-[100%] border border-app-accent/30 bg-app-raised/65 flex items-center justify-center">
              <div className="h-[22px] w-[148px] rounded-[100%] bg-app-deep/40" />
            </div>
          </div>

          {/* Clean cylindrical stage wall */}
          <div className="relative z-10 -mt-[27px] h-[44px] w-[248px] rounded-b-[100%] border-x border-b border-app-border bg-app-deep" />
        </div>
      </div>

      {/* Arc of tab circles positioned close above the curved bottom nav bar */}
      <div
        className="fixed bottom-[calc(136px+env(safe-area-inset-bottom))] inset-x-0 z-20 px-4 flex justify-center pointer-events-none"
        aria-label="Home tabs"
      >
        <div className="w-full max-w-[356px] flex items-start justify-between">
          {ARC_OFFSETS.map((offsetClass, index) => {
            const isNotes = index === 2;
            return (
              <div
                key={index}
                aria-label={isNotes ? "Notes (coming soon)" : undefined}
                aria-hidden={isNotes ? undefined : true}
                title={isNotes ? "Notes (coming soon)" : undefined}
                className={`${offsetClass} pointer-events-auto h-14 w-14 rounded-full border bg-app-surface/90 inline-flex items-center justify-center shadow-[0_4px_12px_rgba(0,0,0,0.14)] ${
                  isNotes ? "border-app-accent/55 text-app-accent" : "border-app-border"
                }`}
              >
                {isNotes && <NotebookPen className="h-5.5 w-5.5" />}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
