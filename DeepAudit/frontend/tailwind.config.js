const bleu = { 50:'#f1f6fa',100:'#dfeaf3',200:'#bfd5e5',300:'#96bbd5',400:'#6699bd',500:'#437ba3',600:'#336388',700:'#28506f',800:'#1f3f58',900:'#172f42' };
const rouge = { 50:'#fdf2f2',100:'#f9dfe0',200:'#f1bcbf',300:'#e79297',400:'#d8626a',500:'#b9303b',600:'#9c212d',700:'#7d1420',800:'#64101a',900:'#4a0c13' };
const jaune = { 50:'#fff9e8',100:'#feefc4',200:'#fce08b',300:'#fad056',400:'#f8b818',500:'#dc9c08',600:'#a97406',700:'#7f5605',800:'#604106',900:'#473107' };
const vert = { 50:'#eff8f3',100:'#d8eee1',200:'#b0dcc3',300:'#7fc39d',400:'#4da676',500:'#2f8a5b',600:'#247049',700:'#1c593a',800:'#17462f',900:'#113423' };
const orange = { 50:'#fef3ef',100:'#fcdfd6',200:'#f8bdab',300:'#f2937a',400:'#e85838',500:'#d64a2b',600:'#bf3a1c',700:'#982e17',800:'#782513',900:'#581c0f' };

export default {
  darkMode: ['class'],
  content: [
    './pages/**/*.{ts,tsx}',
    './components/**/*.{ts,tsx}',
    './app/**/*.{ts,tsx}',
    './src/**/*.{ts,tsx}'
  ],
  safelist: ['border', 'border-border'],
  prefix: '',
  theme: {
    container: {
      center: true,
      padding: '2rem',
      screens: {
        '2xl': '1400px',
      },
    },
    extend: {
      // Sans pour l'interface, chasse fixe uniquement pour le code
      fontFamily: {
        sans: ['"Source Sans 3 Variable"', '"Noto Sans SC"', '"PingFang SC"', '"Microsoft YaHei"', 'system-ui', 'sans-serif'],
        mono: ['"Source Code Pro Variable"', '"Noto Sans SC"', 'Consolas', 'Menlo', 'monospace'],
      },
      fontSize: {
        'xs': ['0.8125rem', { lineHeight: '1.125rem' }],
        'sm': ['0.875rem', { lineHeight: '1.25rem' }],
        'base': ['0.9375rem', { lineHeight: '1.375rem' }],
        'lg': ['1.0625rem', { lineHeight: '1.5rem' }],
        'xl': ['1.25rem', { lineHeight: '1.625rem' }],
        '2xl': ['1.5rem', { lineHeight: '1.875rem' }],
        '3xl': ['1.75rem', { lineHeight: '2.125rem' }],
        '4xl': ['2.125rem', { lineHeight: '2.5rem' }],
      },
      // Extended Color System
      colors: {
        border: 'hsl(var(--border))',
        input: 'hsl(var(--input))',
        ring: 'hsl(var(--ring))',
        background: 'hsl(var(--background))',
        foreground: 'hsl(var(--foreground))',
        primary: {
          DEFAULT: 'hsl(var(--primary))',
          foreground: 'hsl(var(--primary-foreground))',
        },
        secondary: {
          DEFAULT: 'hsl(var(--secondary))',
          foreground: 'hsl(var(--secondary-foreground))',
        },
        success: {
          DEFAULT: 'hsl(var(--success))',
          foreground: 'hsl(var(--success-foreground))',
        },
        destructive: {
          DEFAULT: 'hsl(var(--destructive))',
          foreground: 'hsl(var(--destructive-foreground))',
        },
        muted: {
          DEFAULT: 'hsl(var(--muted))',
          foreground: 'hsl(var(--muted-foreground))',
        },
        accent: {
          DEFAULT: 'hsl(var(--accent))',
          foreground: 'hsl(var(--accent-foreground))',
        },
        popover: {
          DEFAULT: 'hsl(var(--popover))',
          foreground: 'hsl(var(--popover-foreground))',
        },
        card: {
          DEFAULT: 'hsl(var(--card))',
          foreground: 'hsl(var(--card-foreground))',
        },
        // Palette courte : les teintes décoratives pointent vers cinq gammes
        ...Object.fromEntries(['sky', 'cyan', 'blue', 'violet', 'purple', 'indigo'].map(name => [name, bleu])),
        ...Object.fromEntries(['rose', 'red'].map(name => [name, rouge])),
        ...Object.fromEntries(['amber', 'yellow'].map(name => [name, jaune])),
        ...Object.fromEntries(['emerald', 'green', 'teal'].map(name => [name, vert])),
        orange,
      },
      // Simplified Border Radius
      borderRadius: {
        '2xl': 'var(--radius)',
        xl: 'var(--radius)',
        lg: 'var(--radius)',
        md: 'var(--radius)',
        sm: 'var(--radius)',
        none: '0',
      },
      // Refined Shadows - Subtle and clean
      boxShadow: {
        'sm': 'var(--shadow-sm)',
        'md': 'var(--shadow-md)',
        'lg': 'var(--shadow-lg)',
        'xl': 'var(--shadow-lg)',
        '2xl': 'var(--shadow-lg)',
        'focus': 'var(--shadow-focus)',
      },
      // Refined Animations
      keyframes: {
        'accordion-down': {
          from: { height: '0' },
          to: { height: 'var(--radix-accordion-content-height)' },
        },
        'accordion-up': {
          from: { height: 'var(--radix-accordion-content-height)' },
          to: { height: '0' },
        },
      },
      animation: {
        'accordion-down': 'accordion-down 0.2s ease-out',
        'accordion-up': 'accordion-up 0.2s ease-out',
      },
      // Spacing adjustments for pixel-perfect layouts
      spacing: {
        '18': '4.5rem',
        '88': '22rem',
      },
    },
  },
  plugins: [
    require('tailwindcss-animate'),
  ],
};