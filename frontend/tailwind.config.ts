import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        mesh: {
          bg: "#070b14",
          surface: "#0d1322",
          elevated: "#131b2e",
          border: "#1e293b",
          muted: "#64748b",
          text: "#e2e8f0",
          subtle: "#94a3b8",
          cyan: "#22d3ee",
          cyanMuted: "#0891b2",
        },
      },
      fontFamily: {
        sans: [
          "Inter",
          "system-ui",
          "-apple-system",
          "BlinkMacSystemFont",
          "Segoe UI",
          "Roboto",
          "sans-serif",
        ],
        mono: [
          "JetBrains Mono",
          "ui-monospace",
          "SFMono-Regular",
          "Menlo",
          "Monaco",
          "Consolas",
          "monospace",
        ],
      },
    },
  },
  plugins: [],
};

export default config;
