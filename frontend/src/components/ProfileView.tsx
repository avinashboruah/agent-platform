import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, Check, Plus, UserRound, X } from "lucide-react";
import { api, browserTimezone } from "../shared/api";
import type { ProfileAnswers, ProfileObstacle, ProfileSituation, ProfileSupport, UserProfile } from "../shared/types";

const situationChoices: ReadonlyArray<readonly [ProfileSituation, string]> = [
  ["working", "Working"], ["studying", "Studying"], ["job_search", "Looking for work"],
  ["business", "Running a business"], ["caregiving", "Caring for others"], ["mixed", "A mix"],
];
const obstacleChoices: ReadonlyArray<readonly [ProfileObstacle, string]> = [
  ["choosing", "Choosing what to do"], ["starting", "Getting started"], ["switching", "Stopping or switching"],
  ["remembering", "Remembering"], ["estimating", "Estimating time"], ["changes", "When plans change"],
];
const supportChoices: ReadonlyArray<readonly [ProfileSupport, string]> = [
  ["next_action", "Suggest my next action"], ["day_plan", "Help plan my day"],
  ["small_steps", "Break work into steps"], ["check_ins", "Follow up at agreed times"],
];
const weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const inputClass = "w-full rounded-xl border border-app-border bg-app-deep px-3.5 py-2.5 text-sm text-app-text focus:outline-none focus:ring-2 focus:ring-app-accent/60";
const secondary = "min-h-[40px] rounded-xl border border-app-border bg-app-surface/50 px-3.5 py-2 text-sm text-app-text-soft hover:border-app-brand focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-app-accent disabled:opacity-50 transition";
const primary = "min-h-[40px] rounded-xl bg-app-accent px-4 py-2 text-sm font-semibold text-app-accent-ink hover:bg-app-accent-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white disabled:opacity-50 transition";

export function emptyProfile(): ProfileAnswers {
  const timezone = browserTimezone();
  return {
    preferred_name: "", timezone, situations: [], situation_details: "", goals: [], help_choose_priority: false,
    day_pattern: "unknown", work_windows: [], routines: [], obstacles: [], support: [], check_in: "off", check_in_time: null,
  };
}

function Choices<T extends string>({ options, selected, onChange, max = options.length }: {
  options: ReadonlyArray<readonly [T, string]>; selected: T[]; onChange: (values: T[]) => void; max?: number;
}) {
  return <div className="flex flex-wrap gap-2">{options.map(([value, label]) => {
    const active = selected.includes(value);
    return <button key={value} type="button" aria-pressed={active}
      disabled={!active && selected.length >= max}
      onClick={() => onChange(active ? selected.filter((v) => v !== value) : [...selected, value])}
      className={`${secondary} ${active ? "border-app-brand bg-app-brand/25 text-app-text" : ""}`}>
      {active && <Check className="mr-1 inline h-3.5 w-3.5" />}{label}
    </button>;
  })}</div>;
}

export function ProfileView({ onSaved, onFinish }: {
  onSaved: (profile: UserProfile) => void; onFinish: () => void;
}) {
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [answers, setAnswers] = useState<ProfileAnswers>(emptyProfile);
  const [editing, setEditing] = useState(false);
  const [step, setStep] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const busy = useRef(false);
  const mounted = useRef(true);
  const heading = useRef<HTMLHeadingElement>(null);
  const savedCallback = useRef(onSaved);
  savedCallback.current = onSaved;

  const load = useCallback(async () => {
    try {
      const data = await api.getProfile();
      if (!mounted.current) return;
      setProfile(data);
      setAnswers(structuredClone(data.confirmed ?? emptyProfile()));
      setEditing(data.state === "not_started");
      setStep(0);
      setError(null);
      savedCallback.current(data);
    } catch (err) { if (mounted.current) setError(err instanceof Error ? err.message : "Could not load your profile."); }
  }, []);
  useEffect(() => { mounted.current = true; void load(); return () => { mounted.current = false; }; }, [load]);
  useEffect(() => { if (editing) heading.current?.focus(); }, [editing, step]);

  function change<K extends keyof ProfileAnswers>(key: K, value: ProfileAnswers[K]) {
    setAnswers((previous) => ({ ...previous, [key]: value }));
    setError(null);
  }
  function begin(useDraft: boolean) {
    setAnswers(structuredClone((useDraft ? profile?.draft : profile?.confirmed) ?? emptyProfile()));
    setStep(0); setEditing(true); setError(null); setNotice(null);
  }
  async function save(action: "draft" | "confirm" | "skip") {
    if (!profile || busy.current) return;
    busy.current = true; setSaving(true); setError(null);
    try {
      const data = await api.saveProfile(profile.revision, action, action === "skip" ? undefined : answers);
      if (!mounted.current) return;
      setProfile(data); onSaved(data); setEditing(false);
      if (action === "confirm") setNotice("Profile saved. Life Agent can use your confirmed answers now.");
      else onFinish();
    } catch (err) { setError(err instanceof Error ? err.message : "Could not save. Your answers are still here."); }
    finally { busy.current = false; setSaving(false); }
  }
  async function clear() {
    if (!profile || busy.current || !window.confirm("Clear your profile and setup draft? Saved goals, routines and memories stay in their own sections.")) return;
    busy.current = true; setSaving(true);
    try {
      const data = await api.clearProfile(profile.revision);
      if (!mounted.current) return;
      setProfile(data); onSaved(data); setEditing(false);
      setNotice("Profile cleared. Saved goals, routines and separate memories are unchanged."); setError(null);
    } catch (err) { setError(err instanceof Error ? err.message : "Could not clear profile."); }
    finally { busy.current = false; setSaving(false); }
  }

  const titles = ["A few basics", "What fills most of your day right now?", "What would you like to make progress on?",
    "What does your usual day need to make room for?", "Where do you need the most help?", "What would you like this app to handle?", "Does this look right?"];
  const labels = <T extends string,>(values: T[], choices: ReadonlyArray<readonly [T, string]>) =>
    values.map((v) => choices.find(([key]) => key === v)?.[1] ?? v).join(", ") || "Not provided";

  return <div className="mx-auto max-w-3xl space-y-6 px-4 py-5 md:p-6">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><div className="mb-1.5 flex items-center gap-2 text-app-accent"><UserRound className="h-4.5 w-4.5" /><span className="text-xs font-medium">Your profile</span></div>
        <h1 className="text-xl font-semibold text-app-text tracking-tight">{editing ? "Help Life Agent understand your day" : "The context behind your plans"}</h1>
        <p className="mt-1.5 max-w-[60ch] text-sm leading-relaxed text-app-text-muted">Short answers are enough. Skip anything, and change your answers whenever you want.</p></div>
      <button type="button" onClick={onFinish} disabled={saving} className={secondary}>Back to chat</button>
    </div>
    {error && <div role="alert" className="space-y-2 rounded-lg border border-red-400/30 bg-red-500/10 p-3 text-sm text-red-200">
      <p>{error}</p><button type="button" disabled={saving} onClick={() => void load()} className="underline">Reload saved profile</button>
    </div>}
    {notice && <p role="status" className="border-l-2 border-app-brand pl-3 text-sm text-app-accent">{notice}</p>}
    {!profile && !error && <p className="text-sm text-app-text-muted">Loading your profile…</p>}
    {profile && !editing && <>
      <section className="space-y-4 border-l-2 border-app-accent/70 pl-4">
        <h2 className="text-lg font-medium text-app-text">Your overview</h2>
        <p className="whitespace-pre-line text-sm leading-7 text-app-text-soft">{profile.summary}</p>
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={() => begin(false)} className={primary}>{profile.confirmed ? "Edit profile" : "Start setup"}</button>
          {profile.draft && <button type="button" onClick={() => begin(true)} className={secondary}>Resume saved draft</button>}
          <button type="button" onClick={onFinish} className={secondary}>Go to Life Agent</button>
        </div>
      </section>
      <p className="text-xs leading-6 text-app-text-muted">Only confirmed answers guide the agent. Drafts stay private until you confirm them. Check-in choices are preferences; this setup does not schedule messages. Your personality can be changed in Personality.</p>
      {(profile.confirmed || profile.draft) && <button type="button" disabled={saving} onClick={() => void clear()} className="text-sm text-red-200 underline">Clear profile and setup draft</button>}
    </>}
    {profile && editing && <>
      <div className="flex items-center gap-3 text-xs text-app-text-muted"><span>{step === 0 ? "Basics · optional" : step === 6 ? "Review" : `Question ${step} of 5`}</span>
        <div className="h-1 flex-1 rounded-full bg-app-border" aria-hidden="true"><div className="h-1 rounded-full bg-app-brand transition-[width] motion-reduce:transition-none" style={{ width: `${((step + 1) / 7) * 100}%` }} /></div>
      </div>
      <section className="space-y-5 border-y border-app-border py-6">
        <h2 ref={heading} tabIndex={-1} className="text-xl font-medium text-app-text outline-none">{titles[step]}</h2>
        <fieldset disabled={saving} className="space-y-5 disabled:opacity-60">
          {step === 0 && <>
            <label className="block space-y-2 text-sm text-app-text-soft"><span>What should we call you? (optional)</span><input className={inputClass} autoComplete="nickname" maxLength={80} value={answers.preferred_name} onChange={(e) => change("preferred_name", e.target.value)} /></label>
            <label className="block space-y-2 text-sm text-app-text-soft"><span>Time zone — check the value from your device</span><input className={inputClass} value={answers.timezone} onChange={(e) => change("timezone", e.target.value)} placeholder="Asia/Kolkata" /></label>
          </>}
          {step === 1 && <>
            <p className="text-sm text-app-text-muted">Choose any that fit. You can also describe your situation in your own words.</p>
            <Choices options={situationChoices} selected={answers.situations} onChange={(v) => change("situations", v)} />
            <label className="block space-y-2 text-sm text-app-text-soft"><span>Anything else about your current situation? (optional)</span><textarea className={inputClass} rows={3} maxLength={500} value={answers.situation_details} onChange={(e) => change("situation_details", e.target.value)} /></label>
          </>}
          {step === 2 && <>
            <p className="text-sm text-app-text-muted">Up to three goals for the next few weeks. A deadline is optional. Choose a main goal, or ask for help choosing.</p>
            <select aria-label="Link an existing goal" className={inputClass} value="" disabled={answers.goals.length >= 3} onChange={(e) => {
              const g = profile.available_goals.find((g) => g.goal_id === e.target.value);
              if (g) change("goals", [...answers.goals, { goal_id: g.goal_id, version: g.version, title: g.title, target_date: g.target_date, main: false }]);
            }}><option value="">Choose a goal already in Plans…</option>{profile.available_goals.filter((g) => g.status === "active" && !answers.goals.some((a) => a.goal_id === g.goal_id)).map((g) => <option key={g.goal_id} value={g.goal_id}>{g.title}</option>)}</select>
            {answers.goals.map((goal, index) => <div key={goal.goal_id ?? `new-${index}`} className="space-y-3 border-l border-app-border pl-3">
              <div className="flex gap-2"><input aria-label={`Goal ${index + 1}`} className={inputClass} maxLength={200} placeholder="What would you like to achieve?" value={goal.title} onChange={(e) => change("goals", answers.goals.map((g, i) => i === index ? { ...g, title: e.target.value } : g))} />
                <button type="button" aria-label={`Remove goal ${index + 1} from profile`} onClick={() => change("goals", answers.goals.filter((_, i) => i !== index))} className={secondary}><X className="h-4 w-4" /></button></div>
              <label className="flex flex-wrap items-center gap-2 text-xs text-app-text-muted">Target date (optional)<input type="date" className={inputClass + " max-w-48"} value={goal.target_date ?? ""} onChange={(e) => change("goals", answers.goals.map((g, i) => i === index ? { ...g, target_date: e.target.value || null } : g))} /></label>
              <label className="flex items-center gap-2 text-sm text-app-text-soft"><input type="radio" name="main-goal" checked={goal.main} onChange={() => { change("goals", answers.goals.map((g, i) => ({ ...g, main: i === index }))); change("help_choose_priority", false); }} />This matters most right now</label>
            </div>)}
            <button type="button" className={secondary} disabled={answers.goals.length >= 3} onClick={() => change("goals", [...answers.goals, { goal_id: null, version: null, title: "", target_date: null, main: false }])}><Plus className="mr-1 inline h-4 w-4" />Add a goal</button>
            <label className="flex items-center gap-2 text-sm text-app-text-soft"><input type="checkbox" checked={answers.help_choose_priority} onChange={(e) => { change("help_choose_priority", e.target.checked); if (e.target.checked) change("goals", answers.goals.map((g) => ({ ...g, main: false }))); }} />Help me choose a main priority</label>
            <p className="text-xs text-app-text-muted">Removing a saved goal here only unlinks it from your profile. It stays in Plans.</p>
          </>}
          {step === 3 && <>
            <Choices options={[["regular", "My days follow a pattern"], ["varies", "My days vary"], ["unknown", "Decide later"]] as const} selected={[answers.day_pattern]} onChange={(v) => { const value = v.at(-1) ?? "unknown"; change("day_pattern", value); if (value !== "regular") change("work_windows", []); }} />
            {answers.day_pattern === "regular" && <>
              <p className="text-sm text-app-text-muted">When can you usually work? The agent still needs to check your actual commitments.</p>
              {answers.work_windows.map((window, index) => <div key={index} className="space-y-2 border-l border-app-border pl-3">
                <div className="flex flex-wrap gap-1">{weekdays.map((day, d) => <button key={day} type="button" aria-pressed={window.days.includes(d)} className={`${secondary} ${window.days.includes(d) ? "bg-app-brand/25 border-app-brand" : ""}`} onClick={() => change("work_windows", answers.work_windows.map((w, i) => i === index ? { ...w, days: w.days.includes(d) ? w.days.filter((v) => v !== d) : [...w.days, d].sort() } : w))}>{day}</button>)}</div>
                <div className="flex flex-wrap items-center gap-2"><input type="time" aria-label={`Work window ${index + 1} start`} className={inputClass + " max-w-40"} value={window.start} onChange={(e) => change("work_windows", answers.work_windows.map((w, i) => i === index ? { ...w, start: e.target.value } : w))} /><span className="text-app-text-muted">to</span><input type="time" aria-label={`Work window ${index + 1} end`} className={inputClass + " max-w-40"} value={window.end} onChange={(e) => change("work_windows", answers.work_windows.map((w, i) => i === index ? { ...w, end: e.target.value } : w))} /><button type="button" className={secondary} onClick={() => change("work_windows", answers.work_windows.filter((_, i) => i !== index))}>Remove</button></div>
              </div>)}
              <button type="button" className={secondary} disabled={answers.work_windows.length >= 7} onClick={() => change("work_windows", [...answers.work_windows, { days: [], start: "", end: "" }])}>Add usual work hours</button>
            </>}
            <p className="text-sm text-app-text-muted">Which regular commitments should your plans make room for? Mark each as fixed or a preference.</p>
            <select aria-label="Link an existing routine" className={inputClass} value="" disabled={answers.routines.length >= 8} onChange={(e) => {
              const r = profile.available_routines.find((r) => r.routine_id === e.target.value);
              if (r) change("routines", [...answers.routines, { routine_id: r.routine_id, version: r.version, title: r.title, cadence: r.cadence, protection: "preferred" }]);
            }}><option value="">Choose a routine already in Plans…</option>{profile.available_routines.filter((r) => r.status === "active" && !answers.routines.some((a) => a.routine_id === r.routine_id)).map((r) => <option key={r.routine_id} value={r.routine_id}>{r.title}</option>)}</select>
            {answers.routines.map((routine, index) => <div key={routine.routine_id ?? `new-${index}`} className="space-y-2 border-l border-app-border pl-3">
              <input className={inputClass} aria-label={`Commitment ${index + 1}`} maxLength={200} placeholder="For example, exercise or school pickup" value={routine.title} onChange={(e) => change("routines", answers.routines.map((r, i) => i === index ? { ...r, title: e.target.value } : r))} />
              <input className={inputClass} aria-label={`Commitment ${index + 1} usual time`} maxLength={200} placeholder="Usual time or pattern, if known" value={routine.cadence} onChange={(e) => change("routines", answers.routines.map((r, i) => i === index ? { ...r, cadence: e.target.value } : r))} />
              <div className="flex flex-wrap gap-2"><select aria-label={`Commitment ${index + 1} flexibility`} className={inputClass + " max-w-64"} value={routine.protection} onChange={(e) => change("routines", answers.routines.map((r, i) => i === index ? { ...r, protection: e.target.value === "fixed" ? "fixed" : "preferred" } : r))}><option value="preferred">I usually prefer this</option><option value="fixed">Keep this fixed</option></select><button type="button" className={secondary} onClick={() => change("routines", answers.routines.filter((_, i) => i !== index))}>Remove from profile</button></div>
            </div>)}
            <button type="button" className={secondary} disabled={answers.routines.length >= 8} onClick={() => change("routines", [...answers.routines, { routine_id: null, version: null, title: "", cadence: "", protection: "preferred" }])}>Add a commitment</button>
          </>}
          {step === 4 && <><p className="text-sm text-app-text-muted">Pick up to two. These are areas where you want support, not labels about who you are.</p><Choices options={obstacleChoices} selected={answers.obstacles} onChange={(v) => change("obstacles", v)} max={2} /></>}
          {step === 5 && <>
            <Choices options={supportChoices} selected={answers.support} onChange={(v) => { change("support", v); if (!v.includes("check_ins")) { change("check_in", "off"); change("check_in_time", null); } }} />
            {answers.support.includes("check_ins") && <div className="space-y-3 border-l border-app-brand pl-3">
              <label className="block space-y-2 text-sm text-app-text-soft"><span>When would a check-in help?</span><select className={inputClass} value={answers.check_in} onChange={(e) => { change("check_in", e.target.value as ProfileAnswers["check_in"]); if (e.target.value !== "custom") change("check_in_time", null); }}><option value="off">Only when I ask</option><option value="day_start">Start of my day</option><option value="block_end">End of an agreed work block</option><option value="custom">A time I choose</option><option value="later">Decide later</option></select></label>
              {answers.check_in === "custom" && <input aria-label="Preferred check-in time" type="time" className={inputClass} value={answers.check_in_time ?? ""} onChange={(e) => change("check_in_time", e.target.value || null)} />}
              <p className="text-xs text-app-text-muted">This saves your preference. It does not start background messages or change notification permissions.</p>
            </div>}
          </>}
          {step === 6 && <>
            <p className="text-sm text-app-text-muted">Confirm what you want the agent to use. Linked goals and commitments will also be saved in Plans.</p>
            <dl className="space-y-4 text-sm text-app-text-soft">
              <div><dt className="flex items-center justify-between text-app-text-muted">Basics<button type="button" onClick={() => setStep(0)} className="text-xs underline">Edit</button></dt><dd>{answers.preferred_name || "Name not provided"} · {answers.timezone}</dd></div>
              <div><dt className="flex items-center justify-between text-app-text-muted">Current situation<button type="button" onClick={() => setStep(1)} className="text-xs underline">Edit</button></dt><dd>{labels(answers.situations, situationChoices)}{answers.situation_details && <p className="mt-1 whitespace-pre-wrap">{answers.situation_details}</p>}</dd></div>
              <div><dt className="flex items-center justify-between text-app-text-muted">Goals<button type="button" onClick={() => setStep(2)} className="text-xs underline">Edit</button></dt><dd>{answers.goals.length ? answers.goals.map((g, i) => <p key={i}>{g.main ? "Main: " : ""}{g.title || "Untitled goal — add a name"}{g.target_date ? ` · target ${g.target_date}` : ""}</p>) : "Not provided"}{answers.help_choose_priority && <p>Help choosing a main priority is wanted.</p>}</dd></div>
              <div><dt className="flex items-center justify-between text-app-text-muted">Usual day<button type="button" onClick={() => setStep(3)} className="text-xs underline">Edit</button></dt><dd>{answers.day_pattern === "varies" ? "Days vary" : answers.day_pattern === "regular" ? "Regular pattern" : "Not provided"}{answers.work_windows.map((w, i) => <p key={i}>{w.days.map((d) => weekdays[d]).join(", ") || "Choose days"}: {w.start || "Start not set"}–{w.end || "End not set"}</p>)}{answers.routines.map((r, i) => <p key={i}>{r.protection === "fixed" ? "Keep fixed" : "Usually prefer"}: {r.title || "Untitled commitment"} · {r.cadence || "Time not specified"}</p>)}</dd></div>
              <div><dt className="flex items-center justify-between text-app-text-muted">Support<button type="button" onClick={() => setStep(4)} className="text-xs underline">Edit</button></dt><dd>{labels(answers.obstacles, obstacleChoices)}<p>{labels(answers.support, supportChoices)} <button type="button" onClick={() => setStep(5)} className="text-xs underline">Edit desired support</button></p></dd></div>
              <div><dt className="flex items-center justify-between text-app-text-muted">Check-ins<button type="button" onClick={() => setStep(5)} className="text-xs underline">Edit</button></dt><dd>{answers.support.includes("check_ins") ? answers.check_in.replaceAll("_", " ") : "Only when asked"}{answers.check_in_time ? ` at ${answers.check_in_time}` : ""}. Preference only; no messages scheduled.</dd></div>
            </dl>
          </>}
        </fieldset>
      </section>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <button type="button" disabled={saving || step === 0} onClick={() => setStep((v) => v - 1)} className={secondary}><ArrowLeft className="mr-1 inline h-4 w-4" />Back</button>
        <div className="flex flex-wrap gap-2">{step < 6 && <button type="button" disabled={saving} onClick={() => setStep((v) => v + 1)} className={secondary}>Skip for now</button>}
          {step < 6 ? <button type="button" disabled={saving} onClick={() => setStep((v) => v + 1)} className={primary}>Continue<ArrowRight className="ml-1 inline h-4 w-4" /></button> : <button type="button" disabled={saving} onClick={() => void save("confirm")} className={primary}>{saving ? "Saving…" : "Confirm and save profile"}</button>}
        </div>
      </div>
      <div className="flex flex-wrap gap-4 text-xs text-app-text-muted"><button type="button" disabled={saving} className="underline" onClick={() => void save("draft")}>Save and continue later</button><button type="button" disabled={saving} className="underline" onClick={() => void save("skip")}>Skip setup</button></div>
    </>}
  </div>;
}
