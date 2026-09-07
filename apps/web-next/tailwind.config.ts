import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: ["class"],
  content: ["./app/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        background: "var(--bg)",
        foreground: "var(--fg)",
        surface: "var(--surface)",
        elevated: "var(--elevated)",
        muted: {
          DEFAULT: "var(--muted)",
          foreground: "var(--muted)",
        },
        faint: "var(--faint)",
        primary: {
          DEFAULT: "var(--primary)",
          foreground: "var(--primary-fg)",
        },
        border: "var(--border)",
        danger: "var(--danger)",
        ok: "var(--ok)",
        paper: {
          DEFAULT: "var(--paper)",
          foreground: "var(--paper-ink)",
        },
        ring: "var(--ring)",
        card: {
          DEFAULT: "var(--surface)",
          foreground: "var(--fg)",
        },
        popover: {
          DEFAULT: "var(--elevated)",
          foreground: "var(--fg)",
        },
        accent: {
          DEFAULT: "var(--elevated)",
          foreground: "var(--fg)",
        },
        secondary: {
          DEFAULT: "var(--elevated)",
          foreground: "var(--fg)",
        },
        destructive: {
          DEFAULT: "var(--danger)",
          foreground: "#fff",
        },
        input: "var(--border)",
      },
      borderRadius: {
        lg: "var(--radius)",
        md: "calc(var(--radius) - 2px)",
        sm: "calc(var(--radius) - 4px)",
      },
      fontFamily: {
        sans: ["var(--sans)"],
        display: ["var(--display)"],
        times: ["var(--times)"],
      },
      boxShadow: {
        shell: "var(--shadow-shell)",
        soft: "var(--shadow-soft)",
        lift: "var(--shadow-lift)",
      },
    },
  },
  corePlugins: { preflight: false },
  plugins: [],
};

export default config;
