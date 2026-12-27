import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: "class",
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        brand: {
          DEFAULT: "#1B2A38",
          dark: "#14212C",
          secondary: "#263B4D",
          tertiary: "#344B5D",
          soft: "#EAF0F3",
        },
        canvas: {
          DEFAULT: "#F5F7F9",
        },
        surface: {
          DEFAULT: "#FFFFFF",
          elevated: "#FFFFFF",
          muted: "#F5F7F9",
        },
        border: {
          DEFAULT: "#E1E7EC",
          strong: "#CBD5E1",
        },
        ink: {
          DEFAULT: "#1B2A38",
          muted: "#718096",
          subtle: "#94A3B8",
        },
        positive: {
          DEFAULT: "#16A36A",
          soft: "#E8F7F0",
        },
        negative: {
          DEFAULT: "#E05265",
          soft: "#FDECEE",
        },
        pending: {
          DEFAULT: "#E8AD42",
          soft: "#FEF6E7",
        },
        // Mantido apenas para uso semântico de recebimentos/status pagos
        emerald: {
          dark: "#16A36A",
          DEFAULT: "#16A36A",
          light: "#16A36A",
        },
      },
      boxShadow: {
        card: "0 2px 12px rgba(27, 42, 56, 0.05)",
        "card-hover": "0 6px 20px rgba(27, 42, 56, 0.08)",
      },
      fontFamily: {
        sans: ["var(--font-inter)", "system-ui", "sans-serif"],
        mono: ["var(--font-roboto-mono)", "ui-monospace", "monospace"],
      },
      borderRadius: {
        DEFAULT: "10px",
        md: "12px",
        lg: "16px",
        xl: "20px",
      },
    },
  },
  plugins: [],
};

export default config;
