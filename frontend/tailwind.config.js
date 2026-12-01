/** Brand tokens from the Fodee SRS section 4. Final colours still need business-owner approval. */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  safelist: ["btn-primary", "btn-secondary", "btn-success", "btn-danger", "btn-outline"], // classes are built dynamically in Button
  theme: {
    extend: {
      colors: {
        brand: { DEFAULT: "#F26A3D", dark: "#D94F28", strong: "#B8400F", deep: "#8F3009" }, // DEFAULT = brand colour for decoration; strong/deep meet WCAG AA with white text
        navy: "#172B4D",
        accent: "#FFC857",
        success: { DEFAULT: "#16865B", ink: "#0F6B47" },
        danger: { DEFAULT: "#DC3545", ink: "#B02A37" },
        warning: { DEFAULT: "#E9A23B", ink: "#8A5A00" },
        info: "#2B64A8",
        cream: "#FFFDF9",
        ink: "#20242C",
        muted: "#566074",
        line: "#E5E7EB",
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
        display: ["Poppins", "Inter", "system-ui", "sans-serif"],
      },
    },
  },
  plugins: [],
};
