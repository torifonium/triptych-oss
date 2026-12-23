<script lang="ts">
  // 1つの期の声優・スタッフ・主題歌・各話。各話の題名は筋が分かるので、もう一段開くまで出さない。
  import { seasonNotes, type Pair } from '../catalog/about';
  import type { CatalogEntry } from '../catalog/types';

  let { entry }: { entry: CatalogEntry } = $props();

  const CAST_LIMIT = 12;

  const notes = $derived(seasonNotes(entry));
  const heading = $derived(
    [
      notes.cast.length > 0 && '声優',
      notes.staff.length > 0 && 'スタッフ',
      notes.songs.length > 0 && '主題歌',
      notes.episodes.length > 0 && '各話',
    ]
      .filter(Boolean)
      .join('・'),
  );
</script>

{#snippet pairs(list: readonly Pair[])}
  <dl class="pairs">
    {#each list as [name, value], i (i)}
      <dt>{name}</dt>
      <dd>{value}</dd>
    {/each}
  </dl>
{/snippet}

{#if heading}
  <details class="fold">
    <summary>{heading}</summary>
    <div class="notes">
      {#if notes.cast.length > 0}
        <section>
          <h3>声優</h3>
          {@render pairs(notes.cast.slice(0, CAST_LIMIT))}
          {#if notes.cast.length > CAST_LIMIT}
            <details class="fold">
              <summary>ほか {notes.cast.length - CAST_LIMIT} 人</summary>
              {@render pairs(notes.cast.slice(CAST_LIMIT))}
            </details>
          {/if}
        </section>
      {/if}
      {#if notes.staff.length > 0}
        <section>
          <h3>スタッフ</h3>
          {@render pairs(notes.staff)}
        </section>
      {/if}
      {#if notes.songs.length > 0}
        <section>
          <h3>主題歌</h3>
          <ul class="songs">
            {#each notes.songs as song, i (i)}
              <li><span class="song-kind">{song.kind}</span><span>「{song.title}」{song.artist}</span></li>
            {/each}
          </ul>
        </section>
      {/if}
      {#if notes.episodes.length > 0}
        <section>
          <details class="fold">
            <summary>各話の題名（{notes.episodes.length} 話）</summary>
            <ol class="episodes">
              {#each notes.episodes as [number, title] (number)}
                <li><span class="mono">{number}</span><span>{title}</span></li>
              {/each}
            </ol>
          </details>
        </section>
      {/if}
    </div>
  </details>
{/if}

<style>
  .notes {
    display: grid;
    gap: 1.25rem;
    padding: 0.25rem 0 1rem;
    font-size: 0.75rem;
  }
  h3 {
    margin: 0 0 0.4rem;
    font-size: 0.75rem;
    font-weight: 700;
  }
  .pairs {
    display: grid;
    grid-template-columns: minmax(6em, 2fr) minmax(0, 3fr);
    gap: 0.3rem 0.75rem;
    margin: 0;
  }
  .pairs dt {
    color: var(--muted);
    overflow-wrap: anywhere;
  }
  .pairs dd {
    margin: 0;
    overflow-wrap: anywhere;
  }
  .songs,
  .episodes {
    display: grid;
    gap: 0.3rem;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .songs li,
  .episodes li {
    display: grid;
    grid-template-columns: 4em minmax(0, 1fr);
    gap: 0.75rem;
    overflow-wrap: anywhere;
  }
  .episodes li {
    grid-template-columns: 2.5em minmax(0, 1fr);
  }
  .song-kind,
  .episodes .mono {
    color: var(--muted);
  }
  @media (min-width: 64rem) {
    .notes {
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 1.25rem 2.5rem;
    }
  }
</style>
