/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: [
          'Inter',
          'PingFang SC',
          'Microsoft YaHei',
          'Hiragino Sans GB',
          'system-ui',
          'sans-serif',
        ],
      },
    },
  },
  plugins: [],
};
