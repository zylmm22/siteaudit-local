import js from '@eslint/js';
import html from 'eslint-plugin-html';
import globals from 'globals';

const sharedRules = {
  ...js.configs.recommended.rules,
  // 既有代码以“功能可用”为先：未使用变量降为 warning，其余高风险错误保持 error。
  'no-unused-vars': ['warn', { args: 'none', varsIgnorePattern: '^_', caughtErrors: 'none' }],
  'no-empty': 'off',
  'no-prototype-builtins': 'off',
  'no-control-regex': 'off',
  'no-useless-escape': 'off',
  'no-cond-assign': ['error', 'except-parens'],
  'no-constant-condition': ['warn', { checkLoops: false }],
  'no-redeclare': 'error',
  'no-dupe-keys': 'error',
  'no-unreachable': 'error',
  'no-fallthrough': 'warn',
};

export default [
  {
    ignores: [
      'node_modules/**',
      '.venv/**',
      'data/**',
      'static/vendor/**',
      'static/libs/**',
      '**/__pycache__/**',
    ],
  },
  {
    files: ['static/js/**/*.js', 'static/mobile/**/*.js'],
    languageOptions: {
      ecmaVersion: 2023,
      sourceType: 'script',
      globals: {
        ...globals.browser,
        Vue: 'readonly',
        JSZip: 'readonly',
        QRCode: 'readonly',
        jsQR: 'readonly',
      },
    },
    rules: sharedRules,
  },
  {
    files: ['templates/*.html'],
    plugins: { html },
    languageOptions: {
      ecmaVersion: 2023,
      sourceType: 'script',
      globals: { ...globals.browser },
    },
    rules: sharedRules,
  },
  {
    files: ['tests/*.mjs', 'scripts/*.mjs', 'eslint.config.mjs'],
    languageOptions: {
      ecmaVersion: 2023,
      sourceType: 'module',
      globals: { ...globals.node },
    },
    rules: sharedRules,
  },
];
