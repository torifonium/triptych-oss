<script lang="ts">
  // よく行く映画館の登録（設定）。チェーンと会員の種類を選ぶと予約が始まる時が入り、名前・日・時刻は自分で直せる
  import { Plus } from '@lucide/svelte';
  import { tick } from 'svelte';
  import { THEATER_RULES, ruleText } from '../watch/theaters';
  import type { Theater } from '../watch/types';

  let { theaters, onsave }: { theaters: readonly Theater[]; onsave: (next: Theater[]) => Promise<void> } = $props();

  /** null = 閉じている、-1 = 新しく登録、0 以上 = その行を直す */
  let editing = $state<number | null>(null);
  let rule = $state('0'); // THEATER_RULES の番号。'' は自分で決める
  let name = $state('');
  let daysBefore = $state(3);
  let opensAt = $state('18:00');
  let busy = $state(false);
  let error = $state('');
  let nameField = $state<HTMLInputElement>();

  const chains = [...new Set(THEATER_RULES.map((r) => r.chain))];

  function applyRule() {
    const picked = THEATER_RULES[Number(rule)];
    if (rule === '' || !picked) return;
    // 打ち込んだ名前は残し、空かチェーン名のままの時だけ入れ替える
    if (name.trim() === '' || chains.includes(name.trim())) name = picked.chain;
    daysBefore = picked.daysBefore;
    opensAt = picked.opensAt;
  }

  async function open(index: number) {
    error = '';
    editing = index;
    const current = theaters[index];
    if (current) {
      ({ name, daysBefore, opensAt } = current);
      const same = THEATER_RULES.findIndex((r) => name.startsWith(r.chain) && r.daysBefore === daysBefore && r.opensAt === opensAt);
      rule = same < 0 ? '' : String(same);
    } else {
      name = '';
      rule = '0';
      applyRule();
    }
    await tick();
    nameField?.focus();
  }

  async function save(next: Theater[]) {
    if (busy) return;
    busy = true;
    error = '';
    try {
      await onsave(next);
      editing = null;
    } catch {
      error = '保存できませんでした。collector につながっているか確かめて、もう一度押してください';
    } finally {
      busy = false;
    }
  }

  function submit(e: SubmitEvent) {
    e.preventDefault();
    const entry: Theater = { name: name.trim(), daysBefore, opensAt };
    if (entry.name === '') return void (error = '映画館の名前を入れてください');
    if (theaters.some((t, i) => i !== editing && t.name === entry.name)) return void (error = '同じ名前の映画館がもうあります');
    void save(editing === -1 ? [...theaters, entry] : theaters.map((t, i) => (i === editing ? entry : t)));
  }
</script>

<p class="note">
  「絶対見る」の映画の座席を予約できる時を、登録した映画館の決まりで知らせます（始まる 10 分前に Mac の通知）。先行予約の対象外になる作品もあるので、日時は目安です。
</p>

{#if theaters.length > 0}
  <ul>
    {#each theaters as theater, i (theater.name)}
      <li>
        <span class="text">
          <span class="name">{theater.name}</span>
          <span class="note mono">{ruleText(theater)}</span>
        </span>
        <button type="button" class="btn" disabled={busy} aria-label={`${theater.name}を直す`} onclick={() => open(i)}>直す</button>
        <button type="button" class="btn btn-quiet" disabled={busy} aria-label={`${theater.name}を外す`} onclick={() => save(theaters.filter((_, k) => k !== i))}>外す</button>
      </li>
    {/each}
  </ul>
{:else if editing === null}
  <p class="note">登録が無い間は、上映日の2日前 0:00 から（イオンシネマ・TOHOシネマズ・109シネマズの一般の決まり）で知らせます。</p>
{/if}

{#if editing === null}
  <button type="button" class="btn add" onclick={() => open(-1)}><Plus size={14} aria-hidden="true" /><span>映画館を登録</span></button>
{:else}
  <form onsubmit={submit}>
    <label class="item">
      <span class="type-label">チェーンと会員の種類</span>
      <select class="input" bind:value={rule} onchange={applyRule}>
        {#each chains as chain (chain)}
          <optgroup label={chain}>
            {#each THEATER_RULES as r, i (i)}
              {#if r.chain === chain}<option value={String(i)}>{r.chain}・{r.who}</option>{/if}
            {/each}
          </optgroup>
        {/each}
        <option value="">ほかの映画館（自分で決める）</option>
      </select>
    </label>
    <label class="item">
      <span class="type-label">映画館の名前</span>
      <input class="input" type="text" maxlength="40" autocomplete="off" bind:this={nameField} bind:value={name} placeholder="イオンシネマ ◯◯" />
    </label>
    <div class="when">
      <label class="item">
        <span class="type-label">上映日の何日前</span>
        <select class="input" bind:value={daysBefore} onchange={() => (rule = '')}>
          {#each { length: 15 }, n (n)}<option value={n}>{n === 0 ? '当日' : `${n}日前`}</option>{/each}
        </select>
      </label>
      <label class="item">
        <span class="type-label">始まる時刻</span>
        <input class="input" type="time" required bind:value={opensAt} oninput={() => (rule = '')} />
      </label>
    </div>
    <div class="buttons">
      <button type="submit" class="btn" disabled={busy}>{busy ? '保存中…' : editing === -1 ? '登録する' : '直す'}</button>
      <button type="button" class="btn btn-quiet" disabled={busy} onclick={() => ((editing = null), (error = ''))}>やめる</button>
    </div>
  </form>
{/if}
{#if error}<p class="note err" role="alert">{error}</p>{/if}

<style>
  .note {
    margin: 0;
    font-size: 0.6875rem;
    line-height: 1.5;
    color: var(--muted);
  }
  .err {
    color: var(--fg);
    font-weight: 600;
  }
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  li {
    display: flex;
    align-items: center;
    gap: 0.25rem;
    padding: 0.5rem 0;
    border-bottom: 1px solid var(--line);
  }
  /* 登録・開く時の動き（UI Moments のチェックリストの立ち上がりを参考に、やることの行と同じ） */
  li,
  form {
    animation: rise 0.28s cubic-bezier(0.22, 1, 0.36, 1) both;
  }
  .text {
    display: flex;
    flex: 1;
    flex-direction: column;
    min-width: 0;
  }
  .name {
    font-size: 0.875rem;
    font-weight: 500;
    overflow-wrap: anywhere;
  }
  .add {
    align-self: flex-start;
  }
  form {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    padding: 0.75rem;
    border: 1px solid var(--fg);
  }
  .item {
    display: flex;
    flex: 1;
    flex-direction: column;
    gap: 0.35rem;
    min-width: 0;
  }
  .input {
    width: 100%;
    min-width: 0;
    min-height: 46px;
    padding: 0.25rem 0.5rem;
    font-size: 1rem;
    border: 1px solid var(--line);
    border-radius: 0;
    background: var(--bg);
    color: var(--fg);
  }
  .input:focus-visible {
    outline: 2px solid var(--fg);
    outline-offset: 2px;
  }
  .when,
  .buttons {
    display: flex;
    gap: 0.5rem;
  }
  @keyframes rise {
    from {
      opacity: 0;
      transform: translateY(6px);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    li,
    form {
      animation: none;
    }
  }
</style>
