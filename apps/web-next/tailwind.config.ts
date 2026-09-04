import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: ["class"],
  content: [
    "./app/**/*.{ts,tsx}",
    "./components/**/*.{ts,tsx}",
    "./lib/**/*.{ts,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        border: "var(--border)",
        background: "var(--bg)",
        foreground: "var(--fg)",
        surface: "var(--surface)",
        elevated: "var(--elevated)",
        muted: {
          DEFAULT: "var(--muted)",
          foreground: "var(--faint)",
        },
        primary: {
          DEFAULT: "var(--primary)",
          foreground: "var(--primary-fg)",
        },
        danger: "var(--danger)",
        ok: "var(--ok)",
        paper: {
          DEFAULT: "var(--paper)",
          foreground: "var(--paper-ink)",
        },
        accent: "var(--accent, #5b7cfa)",
      },
      fontFamily: {
        sans: ["var(--sans)"],
        display: ["var(--display)"],
        serif: ["var(--times)"],
      },
      borderRadius: {
        lg: "var(--radius)",
        md: "calc(var(--radius) - 2px)",
        sm: "calc(var(--radius) - 4px)",
      },
    },
  },
  plugins: [require("tailwindcss-animate")],
};

export default config;
