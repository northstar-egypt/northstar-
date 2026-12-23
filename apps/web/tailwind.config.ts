import type { Config } from "tailwindcss";

/**
 * The Egypt kit: black, white and the flag's red, with gold kept for what stands out.
 *
 *   brand    red fills: buttons, selection, the main series in a chart
 *   gold     a standout, such as a top-ten percentile. Never decoration, never a warning
 *   emerald  good, current        amber  needs attention        rose  wrong, failed
 *   slate    the neutral greys (the name is Tailwind's; the values are ours)
 *
 * Red text means something is wrong. A link is white with a red underline (globals.css), so the
 * brand colour and an error are never the same mark.
 */
const brand = {
  50: "#fff1f2",
  100: "#ffe0e2",
  200: "#ffc2c6",
  300: "#ff8e97",
  400: "#ff4252",
  500: "#e0162b",
  600: "#c8102e",
  700: "#a00d25",
  800: "#6d0a1a",
  900: "#470713",
  950: "#26060c",
};

const config: Config = {
  content: [
    "./app/**/*.{ts,tsx}",
    "./components/**/*.{ts,tsx}",
    // lib/roles.ts spells out class names.
    "./lib/**/*.{ts,tsx}",
  ],
  theme: {
    // Square corners. `full` stays for things that are really round: a ball, a dot.
    borderRadius: { none: "0", sm: "0", DEFAULT: "0", md: "0", lg: "0", xl: "0", "2xl": "0", "3xl": "0", full: "9999px" },
    extend: {
      // Small print was 12px everywhere, which is too small to read on a phone at a pitch side.
      fontSize: { xs: ["0.8125rem", "1.2rem"], sm: ["0.9375rem", "1.4rem"] },
      colors: {
        brand,
        // TODO: drop once no open branch uses the old name for the brand colour.
        sky: brand,
        gold: { DEFAULT: "#f0c75e", soft: "#f6dc97", deep: "#8a6a1c" },
        slate: {
          100: "#ffffff",
          200: "#ececef",
          300: "#d2d2d7",
          400: "#b4b4bb",
          500: "#9a9aa2",
          600: "#85858d",
          700: "#3f3f46",
          800: "#29292e",
          900: "#161618",
          950: "#0a0a0b",
        },
      },
      fontFamily: {
        sans: ["Barlow", "Cairo Variable", "system-ui", "sans-serif"],
        display: ["Barlow Condensed", "Cairo Variable", "Impact", "sans-serif"],
      },
    },
  },
  plugins: [],
};

export default config;
