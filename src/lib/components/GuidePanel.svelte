<script lang="ts">
  // 画面の説明（中身は guide.ts）。画面の上に置くだけで、下の操作は止めない。「すべてスキップ」でほかの画面の分もまとめて飛ばせる。
  import type { Guide } from '../guide';

  let {
    guide,
    canSkip,
    onclose,
    onskip,
  }: {
    guide: Guide;
    /** まだ出していない画面の説明が残っている */
    canSkip: boolean;
    onclose: () => void;
    onskip: () => void;
  } = $props();
</script>

<aside id="screen-guide" class="guide" aria-label="この画面の説明">
  <p class="lead">{guide.lead}</p>
  <dl>
    {#each guide.points as point (point.term)}
      <div>
        <dt>{point.term}</dt>
        <dd>{point.text}</dd>
      </div>
    {/each}
  </dl>
  <div class="actions">
    <button type="button" class="btn btn-primary" onclick={onclose}><span>閉じる</span></button>
    {#if canSkip}
      <button type="button" class="btn" onclick={onskip}><span>すべてスキップ</span></button>
    {/if}
    <span class="later">右上の ? でまた見られます</span>
  </div>
</aside>

<style>
  .guide {
    margin: 1rem 1rem 0;
    padding: 0.875rem 1rem 0.75rem;
    border: 1px solid var(--fg);
    animation: guide-in 0.18s cubic-bezier(0.22, 1, 0.36, 1) both;
  }
  @keyframes guide-in {
    from {
      opacity: 0;
      transform: translateY(-6px);
    }
  }
  .lead {
    margin: 0 0 0.625rem;
    font-size: 0.875rem;
    font-weight: 700;
    line-height: 1.5;
  }
  dl {
    display: grid;
    gap: 0.5rem 2rem;
    margin: 0;
    font-size: 0.75rem;
    line-height: 1.6;
  }
  dt {
    font-weight: 700;
  }
  dd {
    margin: 0;
    color: var(--muted);
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem;
    margin-top: 0.75rem;
  }
  .later {
    font-size: 0.6875rem;
    color: var(--muted);
  }
  @media (min-width: 64rem) {
    /* 下の .page（最大 1200px・左右 3rem）と端をそろえる */
    .guide {
      width: calc(100% - 6rem);
      max-width: calc(1200px - 6rem);
      margin: 2.5rem auto 0;
    }
    dl {
      grid-template-columns: repeat(auto-fit, minmax(11rem, 1fr));
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .guide {
      animation: none;
    }
  }
</style>
