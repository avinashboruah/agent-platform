import { Check } from "lucide-react";
import type { PresetsResponse } from "../shared/types";

interface PersonalityViewProps {
  presets: PresetsResponse | null;
  onChangePreset: (presetId: string, tone: string) => Promise<void>;
}

export function PersonalityView({ presets, onChangePreset }: PersonalityViewProps) {
  if (!presets) {
    return (
      <div className="px-4 py-5 md:p-6 max-w-3xl mx-auto text-xs text-app-text-muted">
        Loading personality styles...
      </div>
    );
  }

  const activePreset = presets.available.find((p) => p.preset_id === presets.active.preset_id);

  return (
    <div className="px-4 py-5 md:p-6 max-w-3xl mx-auto space-y-6">
      <div className="space-y-1">
        <h2 className="text-base font-semibold text-app-text tracking-tight">Life Agent style</h2>
        <p className="text-xs text-app-text-muted max-w-[62ch] leading-relaxed">
          Choose how Life Agent communicates with you. Your tasks, permissions, privacy rules, and
          approvals stay identical across every style.
        </p>
      </div>

      <div className="space-y-2.5">
        {presets.available.map((preset) => {
          const selected = preset.preset_id === presets.active.preset_id;
          return (
            <button
              key={preset.preset_id}
              type="button"
              onClick={() => void onChangePreset(preset.preset_id, "default")}
              className={`w-full text-left p-4 rounded-2xl border flex items-start justify-between gap-4 transition ${
                selected
                  ? "bg-app-brand/22 border-app-brand/75"
                  : "bg-app-surface/60 border-app-border hover:bg-app-surface hover:border-app-brand/60"
              }`}
            >
              <div className="space-y-1">
                <div className="text-sm font-medium text-app-text">{preset.label}</div>
                <p className="text-xs text-app-text-soft leading-relaxed max-w-[58ch]">
                  {preset.description}
                </p>
              </div>
              <span
                className={`mt-0.5 h-5 w-5 rounded-full inline-flex items-center justify-center shrink-0 border transition ${
                  selected
                    ? "bg-app-accent border-app-accent text-app-accent-ink"
                    : "border-app-brand text-transparent"
                }`}
              >
                <Check className="h-3 w-3" />
              </span>
            </button>
          );
        })}
      </div>

      {activePreset && activePreset.allowed_tones.length > 0 && (
        <div className="space-y-2.5">
          <div className="text-sm font-medium text-app-text">Tone</div>
          <div className="flex flex-wrap gap-2">
            {activePreset.allowed_tones.map((tone) => {
              const active = presets.active.tone === tone;
              return (
                <button
                  key={tone}
                  type="button"
                  onClick={() => void onChangePreset(activePreset.preset_id, tone)}
                  className={`min-h-[40px] rounded-xl px-4 text-xs font-medium capitalize border transition ${
                    active
                      ? "bg-app-accent border-app-accent text-app-accent-ink"
                      : "bg-app-surface border-app-border text-app-text-soft hover:border-app-brand"
                  }`}
                >
                  {tone}
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
