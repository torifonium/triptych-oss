<script lang="ts">
  // カレンダーの予約・録画の知らせ。絶対見るのまだ済んでいないものは太字、印だけ・済んだものは静かに。種類は言葉で言う
  import { BellRing } from '@lucide/svelte';
  import type { CalendarReminder } from '../calendar/reminders';
  import { displayReleaseTime } from '../dates';
  import StationLine from './StationLine.svelte';

  let { reminder, dated = false }: { reminder: CalendarReminder; dated?: boolean } = $props();

  const time = $derived(
    reminder.time ? displayReleaseTime({ date: reminder.date, time: reminder.time }) : null,
  );
</script>

<a class="reminder-row row-hover" class:muted={reminder.muted} href={reminder.href}>
  <BellRing size={12} strokeWidth={2} aria-hidden="true" />
  {#if dated}<span class="mono at">{Number(reminder.date.slice(5, 7))}/{Number(reminder.date.slice(8, 10))}</span>{/if}
  <span class="tag">{reminder.label}</span>
  <span class="title">{reminder.title}</span>
  {#if time?.time}<span class="mono at">{time.nextDay ? '翌' : ''}{time.time}</span>{/if}
  {#if reminder.first}<StationLine stations={reminder.first.stations} lead={reminder.first} limit={2} />{/if}
</a>

<style>
  .reminder-row {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.125rem 0.5rem;
    min-width: 0;
    padding: 0.375rem 0.25rem;
    border-bottom: 1px solid var(--line);
    font-size: 11px;
    line-height: 1.35;
    color: var(--fg);
    text-decoration: none;
  }
  .reminder-row.muted {
    color: var(--muted);
  }
  /* 絶対見るのまだ済んでいない知らせ：太字と実線の札（印だけ・済んだものは薄く点線のまま） */
  .reminder-row:not(.muted) .title {
    font-weight: 700;
  }
  .reminder-row:not(.muted) .tag {
    border-style: solid;
    font-weight: 700;
  }
  .reminder-row:focus-visible {
    outline: 2px solid var(--fg);
    outline-offset: -2px;
  }
  .tag {
    flex-shrink: 0;
    padding: 0 0.3rem;
    border: 1px dashed currentColor;
    white-space: nowrap;
  }
  .title {
    flex: 1 1 6rem;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .at {
    flex-shrink: 0;
  }
</style>
