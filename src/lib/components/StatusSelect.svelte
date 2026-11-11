<script lang="ts">
  import type { MediaType, Status } from '../db/schema';
  import { STATUSES, statusLabel } from './labels';

  let {
    value,
    mediaType,
    onchange,
  }: {
    value: Status;
    /** 分かれば active を媒体の言葉に（アニメは見ている、ほかは読んでいる） */
    mediaType?: MediaType;
    onchange: (next: Status) => void;
  } = $props();
</script>

<select
  aria-label="ステータス"
  class="px-1.5 py-1 text-xs"
  style="border: 1px solid var(--line); background: var(--bg); color: var(--fg); white-space: nowrap;"
  value={value}
  onchange={(e) => onchange((e.currentTarget as HTMLSelectElement).value as Status)}
>
  {#each STATUSES as s (s)}
    <option value={s}>{statusLabel(s, mediaType)}</option>
  {/each}
</select>
