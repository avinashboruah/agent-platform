# ADR-007 — Reminder retries and duplicate creation

| Field | Value |
| --- | --- |
| Status | Accepted by the project owner on 2026-12-28 |
| Related work | Reminder workflow; supplements ADR-001 and ADR-003 |

## Problem

Two different requests can create equivalent reminders. Their different reminder
IDs then legitimately produce two notifications. Delivery deduplication cannot
repair duplicate creation.

## Decision

Use both operation idempotency and a database-enforced reminder identity.
Chat, voice and the Plans API use the same host operation/executor path.
The direct API requires a caller-supplied `request_key`; retrying the same action
keeps that key. Reusing it with different arguments returns a conflict.

`source_operation_id` is nullable and unique, recording the operation that first
created a reminder. Later equivalent operations keep their own receipts pointing
to the existing reminder; they do not overwrite its original creator.

The unique reserved identity is owner tenant/user/account, agent, reminder kind,
normalized title and schedule key. Title normalization collapses whitespace and
uses Unicode case folding. One-time keys use the UTC instant. Daily keys use
the normal local clock minute and IANA timezone, not the mutable next date.
Daily schedules use whole minutes. A different requested start date for an
existing identical daily rule reuses that rule and reports its actual stored
next time; it does not create another overlapping daily series.

An identity reserves its slot while active, snoozed or paused. A one-time
reminder retains this protection after accepted, delivered, failed or unknown
delivery. Repeating its request never silently initiates another send. Explicit
cancellation frees the slot for a new operation. Replaying the original operation
still returns its historical receipt and never revives the cancelled reminder.

Within an identity, message, channel, timezone, quiet hours and expiry must match.
Otherwise report a conflict and ask the user to review/cancel the existing record.
Do not silently merge different instructions. Similar wording is not fuzzy-matched.
Different agents/kinds remain separate permission domains.

Daily snooze changes the next occurrence only; it preserves the regular clock
time and stable identity. A conflicting one-time snooze fails without partial edits.

## Concurrency and trust boundaries

SQLite partial uniqueness is the final guard. Targeted `ON CONFLICT` handles only
that identity collision; other database constraints still fail. Short host
registration/execution transactions acquire SQLite's writer slot before reads.
Retry only busy/locked acquisition, at most three attempts, with bounded driver
waits. Never replay a transaction body or an external effect as a lock workaround.
Provider calls remain outside these transactions.

UI controls use a synchronous in-flight guard and retain request keys after
uncertain network failures. A verified duplicate gets an explicit host receipt,
including its existing schedule/status. The model cannot replace that result
with a claim that a new reminder was created.

## Migration and rollback

Upgrade 0009 requires the delivery worker to be stopped. The upgrade runner
backs up an existing database before a version change. The migration fills
identities and creator links from existing verified receipts.

For legacy groups with matching settings, current time and pause state, retain
one record, preferring an already-attempted delivery and otherwise the oldest.
Cancel other records, retain their rows/receipts/delivery evidence, and record
`duplicate_of`. Block unsent duplicate occurrences. Interrupted duplicate-group
sends become unknown. No notification is sent by migration.

Groups with different settings or schedule/pause state require review; validation
fails before DDL rather than choosing user intent. Tests verify schema/data rollback.
Downgrading removes the new constraints/columns but does not revive cancelled copies.

## Verification and review conditions

Tests cover concurrent creation, operation replay, native/API/chat parity, owner
isolation, paused/cancelled records, setting conflicts, daily rollover/snooze,
database constraints, migration cleanup and a running-worker upgrade refusal.
Revisit identity rules before adding new recurrence types, multi-destination
delivery, explicit duplicate overrides or cross-agent commitment sharing.
