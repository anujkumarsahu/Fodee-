/** Brand tokens from the Fodee SRS section 4. Final colours still need business-owner approval. */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  safelist: ["btn-primary", "btn-secondary", "btn-success", "btn-danger", "btn-outline"], // classes are built dynamically in Button
  theme: {
    extend: {
      colors: {
        brand: { DEFAULT: "#F97316", dark: "#C2410C", strong: "#B8400F", deep: "#8F3009" }, // SRS palette (orange #F97316, navy #172554, green #15803D, warm #FFF7ED); DEFAULT = decoration; strong/deep meet WCAG AA with white text
        navy: "#172554",
        accent: "#FFC857",
        success: { DEFAULT: "#15803D", ink: "#166534" },
        danger: { DEFAULT: "#DC3545", ink: "#B02A37" },
        warning: { DEFAULT: "#E9A23B", ink: "#8A5A00" },
        info: "#2B64A8",
        cream: "#FFF7ED",
        ink: "#1F2937",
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
