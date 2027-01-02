import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";

// Another backend than the usual one, for trying things out
declare const process: { env: Record<string, string | undefined> };

export default defineConfig(({ mode }) => ({
  plugins: [
    react(),
    // The Android app has the pages with it and needs no service worker
    mode !== "android" && VitePWA({
      registerType: "autoUpdate",
      includeAssets: [
        "icons/icon-192.png",
        "icons/icon-512.png",
        "icons/apple-touch-icon.png",
        "icons/logo-morning.png",
        "icons/logo-afternoon.png",
        "icons/logo-evening.png",
        "icons/logo-night.png",
      ],
      manifest: {
        name: "Dhwani — Local Music Realm",
        short_name: "Dhwani",
        description: "Personal offline-ready music app for laptop, phone & tablet with AI DJ & dynamic time themes",
        theme_color: "#181312",
        background_color: "#0b0d12",
        display: "standalone",
        orientation: "any",
        start_url: "/",
        icons: [
          { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
          { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any maskable" },
        ],
      },
      workbox: {
        globPatterns: ["**/*.{js,css,html,png,svg,jpg,ico}"],
        navigateFallbackDenylist: [/^\/api\//, /^\/dhwani-ca\.crt$/, /^\/phone$/],
        runtimeCaching: [
          {
            // A RegExp would be tested against the full https://... address and never match.
            urlPattern: ({ url, sameOrigin }) => sameOrigin && url.pathname.startsWith("/api/covers/"),
            handler: "CacheFirst",
            options: {
              cacheName: "dhwani-covers",
              cacheableResponse: { statuses: [200] },
              expiration: { maxEntries: 1000, maxAgeSeconds: 60 * 60 * 24 * 90 },
            },
          },
        ],
      },
    }),
  ],
  server: {
    port: 5173,
    proxy: {
      "/api": process.env.DHWANI_BACKEND || "http://127.0.0.1:8000",
    },
  },
}));
