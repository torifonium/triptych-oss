<script lang="ts">
  import type { Snippet } from 'svelte';

  let {
    active,
    onclick,
    children,
  }: {
    active: boolean;
    onclick: () => void;
    children: Snippet;
  } = $props();
</script>

<!-- 選べる札（app.css の .btn-chip）。選ばれた所は塗り -->
<button type="button" class="btn btn-chip" aria-pressed={active} {onclick}>
  <span>{@render children()}</span>
</button>
