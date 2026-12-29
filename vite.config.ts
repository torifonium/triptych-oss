/// <reference lib="dom" />
import { execSync } from 'node:child_process'
import { defineConfig } from 'vite'
import { svelte } from '@sveltejs/vite-plugin-svelte'
import tailwindcss from '@tailwindcss/vite'
import { VitePWA } from 'vite-plugin-pwa'

// 設定画面の「版」。git が無い・リポジトリでない環境では dev
function gitShortHash(): string {
  try {
    return execSync('git rev-parse --short HEAD', { stdio: ['ignore', 'pipe', 'ignore'] }).toString().trim() || 'dev'
  } catch {
    return 'dev'
  }
}

// https://vite.dev/config/
export default defineConfig({
  define: {
    __APP_VERSION__: JSON.stringify(gitShortHash()),
    __APP_BUILT_AT__: JSON.stringify(new Date().toISOString()),
  },
  plugins: [
    tailwindcss(),
    svelte(),
    VitePWA({
      // 登録は main.ts の virtual:pwa-register。injectRegister は既定（auto）のまま: false にすると skipWaiting が外れ、新しい SW が待ちのまま残る
      registerType: 'autoUpdate',
      workbox: {
        globPatterns: ['**/*.{js,css,html,svg,png,woff2}'],
        // 見た表紙・PV の絵を残し、オフラインでも出す。/api は同じ Mac の collector が答えるので残さない
        runtimeCaching: [
          {
            urlPattern: ({ request, sameOrigin }) => !sameOrigin && request.destination === 'image',
            handler: 'CacheFirst',
            options: {
              cacheName: 'covers', // src/lib/cover-cache.ts と同じ
              // cors: 中身の見えない応答は、ブラウザの容量を1枚で数 MB 使ったことにされる。reload の理由は cover-cache.ts
              fetchOptions: { mode: 'cors', credentials: 'omit', cache: 'reload' },
              matchOptions: { ignoreVary: true },
              expiration: { maxEntries: 2000, purgeOnQuotaError: true },
              plugins: [
                {
                  // 取れない時は、同じ表紙の別の大きさ（AniList の3版）→ 無ければ残さずにそのまま読む（cors で読ませないサイト）
                  handlerDidError: async ({ request }) => {
                    for (const size of ['large', 'medium', 'small']) {
                      const url = request.url.replace(/\/cover\/(small|medium|large)\//, `/cover/${size}/`)
                      const hit = await caches.match(url, { ignoreVary: true })
                      if (hit) return hit
                    }
                    return fetch(request)
                  },
                },
              ],
            },
          },
        ],
      },
      manifest: {
        name: 'triptych',
        short_name: 'triptych',
        description: 'ローカルファーストの原作・漫画・アニメ横断トラッカー',
        display: 'standalone',
        theme_color: '#0a0a0a',
        background_color: '#ffffff',
        icons: [
          {
            src: 'icon-192.png',
            sizes: '192x192',
            type: 'image/png',
          },
          {
            src: 'icon-512.png',
            sizes: '512x512',
            type: 'image/png',
          },
          {
            src: 'icon-512.png',
            sizes: '512x512',
            type: 'image/png',
            purpose: 'maskable',
          },
        ],
      },
    }),
  ],
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:18000',
    },
  },
})
