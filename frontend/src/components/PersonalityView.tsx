import { Check } from "lucide-react";
import type { PresetsResponse } from "../types";

interface PersonalityViewProps {
  presets: PresetsResponse | null;
  onChangePreset: (presetId: string, tone: string) => Promise<void>;
}

export function PersonalityView({ presets, onChangePreset }: PersonalityViewProps) {
  if (!presets) {
    return (
      <div className="p-6 max-w-3xl mx-auto text-xs text-[#8fa7c7]">Loading personality styles...</div>
    );
  }

  const activePreset = presets.available.find((p) => p.preset_id === presets.active.preset_id);

  return (
    <div className="p-6 max-w-3xl mx-auto space-y-6">
      <div className="space-y-1">
        <h2 className="text-base font-semibold text-[#f3f6fa]">Life Agent style</h2>
        <p className="text-xs text-[#8fa7c7] max-w-[62ch] leading-relaxed">
          Choose how Life Agent communicates with you. Your tasks, permissions, privacy rules, and
          approvals stay identical across every style.
        </p>
      </div>

      <div className="divide-y divide-[#213a5e] border-t border-b border-[#213a5e]">
        {presets.available.map((preset) => {
          const selected = preset.preset_id === presets.active.preset_id;
          return (
            <button
              key={preset.preset_id}
              type="button"
              onClick={() => void onChangePreset(preset.preset_id, "default")}
              className={`w-full text-left py-4 px-3 flex items-start justify-between gap-4 transition ${
                selected ? "bg-[#2f7077]/20" : "hover:bg-[#132642]/50"
              }`}
            >
              <div className="space-y-1">
                <div className="text-sm font-medium text-[#f3f6fa]">{preset.label}</div>
                <p className="text-xs text-[#9cb2ce] leading-relaxed max-w-[58ch]">
                  {preset.description}
                </p>
              </div>
              <span
                className={`mt-0.5 h-5 w-5 rounded-full inline-flex items-center justify-center shrink-0 border transition ${
                  selected
                    ? "bg-[#fdd48e] border-[#fdd48e] text-[#0e1e37]"
                    : "border-[#2f7077] text-transparent"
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
          <div className="text-sm font-medium text-[#f3f6fa]">Tone</div>
          <div className="flex flex-wrap gap-2">
            {activePreset.allowed_tones.map((tone) => {
              const active = presets.active.tone === tone;
              return (
                <button
                  key={tone}
                  type="button"
                  onClick={() => void onChangePreset(activePreset.preset_id, tone)}
                  className={`rounded-lg px-3.5 py-2 text-xs font-medium capitalize border transition ${
                    active
                      ? "bg-[#fdd48e] border-[#fdd48e] text-[#0e1e37]"
                      : "bg-[#132642] border-[#213a5e] text-[#d6e2f0] hover:border-[#2f7077]"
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
