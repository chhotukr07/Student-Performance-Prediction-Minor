/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: { extend: { colors: { ink: "#172554", paper: "#faf9f6", amber: "#e98237" }, fontFamily: { sans: ["DM Sans", "sans-serif"], serif: ["DM Serif Display", "serif"] } } },
  plugins: []
};
