/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        syne: ['Syne', 'sans-serif'],
        sans: ['DM Sans', 'sans-serif'],
      },
      colors: {
        accent: '#6c63ff',
        teal: '#00d4aa',
      },
      borderRadius: {
        md: "8px",
        xl: "14px",
        "2xl": "20px",
      },
      boxShadow: {
        glow: "0 0 20px rgba(108,99,255,0.4)",
        'glow-teal': "0 0 20px rgba(0,212,170,0.3)",
      },
      animation: {
        'spin-slow': 'spin 0.7s linear infinite',
        'pulse-dot': 'pulse 2s ease infinite',
        'fade-up': 'fadeUp 0.5s ease forwards',
      }
    },
  },
  plugins: [],
}
