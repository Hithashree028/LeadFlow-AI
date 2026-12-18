/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        navy: {
          950: '#070B14',
          900: '#0B1220',
          800: '#111A2E',
          700: '#18243E',
          600: '#243354',
        },
      },
    },
  },
  plugins: [],
}
