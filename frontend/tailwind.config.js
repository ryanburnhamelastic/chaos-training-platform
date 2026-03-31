/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        // Official Elastic Brand Colors
        'elastic-blue': '#0B64DD',
        'light-teal': '#48EFCF',
        'light-poppy': '#FF957D',
        'pink': '#F04E98',
        'yellow': '#FEC514',
        'midnight': '#153385',
        'developer-blue': '#101C3F',
        'dark-ink': '#1C1E23',
        'ink': '#343741',
        'light-grey': '#F5F7FA',
      },
      fontFamily: {
        sans: ['Inter', 'Arial', 'sans-serif'],
        mono: ['Space Mono', 'monospace'],
      },
    },
  },
  plugins: [],
}
