# 06 — Limits, Reviews, Criticisms & Unknowns

Back to [index](README.md).

## Eligibility and hard limits

- **Age:** Must be **18+** (**Documented**).
- **Plans:** Paid tiers only (**Plus, Pro, Business, Enterprise, Edu, Healthcare**). Excluded from Free and Go tiers (**Documented / Reported**).
- **Regions:** Launched US-first in Sep 2026; expanded to **EEA, UK, and Switzerland** by Dec 2026 (**Documented / Reported**). **iMessage / RCS texting** remains a regional beta (US, Canada, Mexico reported).
- **Usage quotas:**
  - **Reported:** Ordinary chat messages with your dot generally do **not** eat into normal ChatGPT message caps, while heavy background execution (cloud VM automation, Codex Cloud jobs, multi-step app actions) draws from tier-based allowances.
  - **Reported:** Temporary expanded launch allowances were offered; exact ongoing quota numbers vary by tier and are subject to change.
- **Local PC dependency:** Any task touching your physical laptop only works while your laptop is awake and the ChatGPT desktop app is open (**Documented**).

## Early reviews & common criticisms

1. **Cost and access barrier (partially eased):** At launch, requiring $100+/mo Pro tiers and blocking EU/UK drew heavy pushback (**Reported**). Expanding to Plus ($20/mo) and EEA/UK/Switzerland in Dec 2026 reduced that barrier.
2. **"Memory black-box":** Critics noted it's harder to audit, edit, or delete one specific background note or learned preference than it is to manage a clean structured profile (**Reported**, `vellum.ai`).
3. **Permission anxiety:** Giving an always-on agent access to mail, calendar, Slack, and a browser feels risky when users aren't completely sure what triggers proactive action vs asking first (**Reported**).
4. **Prompt injection remains an arms race:** External mail and open-web browsing constantly expose persistent agents to untrusted text (**Documented / Reported**).
5. **Hidden cost of "always-on":** Continuous background browsing/research uses substantial cloud compute — which is why free plans don't include it (**Inferred** from plan exclusions and dedicated VM architecture).

## What we could NOT verify (Closed / Unknown)

Because OpenAI Dots is a closed commercial product, public docs and press articles do **not** let us verify:

| Unknown area | Why it matters |
| --- | --- |
| Exact system prompts & tone rules | Cannot copy or assume how OpenAI shapes "natural" replies or avoids repeating itself |
| Exact proactive check cadence & quiet-hours logic | Cannot verify how often Dots poll Gmail/Calendar/Slack or suppress noisy alerts |
| Exact Auto-review implementation | Unknown whether it's a separate smaller model, rubric, or hybrid rule+LLM classifier |
| Exact plugin schema loading / lazy discovery | Unknown how Dots handle 4,000+ apps without blowing up token cost per turn |
| Exact token usage & unit economics | Unknown how much each proactive cycle or background browser run costs OpenAI |
| Exact post-promo Enterprise dot billing rates | Free trial runs through **Jan 13, 2027**; paid billing starts **Jan 14, 2027**, exact contract figures are not public |
| Exact container specs, hibernation & crash recovery | Unknown how long VMs stay warm or how failed mid-step writes are reconciled |

*(Never treat guesses about these closed internals as facts.)*
