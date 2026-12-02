// Generalized Style Guide v1.2, Part 2 - ESLint flat config.
// Each rule names the guide rule it enforces. Severity: REQUIRED -> error,
// DEFAULT -> warn (CI treats warnings as failures via --max-warnings=0).
import tseslint from 'typescript-eslint';
import angular from 'angular-eslint';
import importPlugin from 'eslint-plugin-import-x';
import rxjs from 'eslint-plugin-rxjs-x';

export default tseslint.config(
  {
    ignores: ['dist/**', 'coverage/**', '**/*.generated.ts', 'src/environments/**'],
  },
  {
    files: ['**/*.ts'],
    extends: [
      ...tseslint.configs.strictTypeChecked,
      ...tseslint.configs.stylisticTypeChecked,
      ...angular.configs.tsRecommended,
    ],
    plugins: { 'import-x': importPlugin, 'rxjs-x': rxjs },
    languageOptions: {
      parserOptions: { projectService: true, tsconfigRootDir: import.meta.dirname },
    },
    rules: {
      // SG-FE-TS-10 / SG-PAT-11 size thresholds (function 50, file 1000,
      // complexity 10, nesting 3, parameters 7)
      // SG-FMT-13/14 human characters (full check: zh chars)
      'no-irregular-whitespace': 'error',
      'max-lines-per-function': ['error', { max: 50, skipBlankLines: true, skipComments: true }],
      'max-lines': ['error', { max: 1000, skipBlankLines: true, skipComments: true }],
      complexity: ['error', 10],
      'max-depth': ['error', 3],
      'max-params': ['error', 7],
      // SG-FE-TS-02 / SG-FE-FMT-02
      '@typescript-eslint/no-explicit-any': 'error',
      '@typescript-eslint/no-non-null-assertion': 'warn',
      '@typescript-eslint/no-floating-promises': 'error',
      '@typescript-eslint/no-misused-promises': 'error',
      '@typescript-eslint/await-thenable': 'error',
      '@typescript-eslint/explicit-module-boundary-types': 'warn',
      eqeqeq: ['error', 'always', { null: 'ignore' }],
      'no-console': ['warn', { allow: ['warn', 'error'] }],
      // SG-FE-TS-03 naming
      '@typescript-eslint/naming-convention': [
        'warn',
        { selector: 'typeLike', format: ['PascalCase'], custom: { regex: '^I[A-Z]', match: false } },
        { selector: 'variable', format: ['camelCase', 'UPPER_CASE'] },
        { selector: 'parameter', format: ['camelCase'] },
        { selector: 'enumMember', format: ['PascalCase'] },
      ],
      // SG-FE-TS-07
      '@typescript-eslint/prefer-readonly': 'warn',
      // SG-FE-TS-04 (no Dto suffix), SG-FE-TS-06 (no enum), SG-FE-TS-08 (no default exports),
      // SG-FE-API-05 (no web storage for tokens), SG-FE-NG-04 (no @Input/@Output decorators)
      'no-restricted-syntax': [
        'error',
        { selector: 'TSEnumDeclaration', message: 'SG-FE-TS-06: prefer union string literals or as const objects over enum.' },
        { selector: 'ExportDefaultDeclaration', message: 'SG-FE-TS-08: no default exports.' },
        { selector: 'TSTypeAliasDeclaration[id.name=/Dto$/]', message: 'SG-FE-TS-04: name transport models *Request/*Response/*Settings, never *Dto.' },
        { selector: 'TSInterfaceDeclaration[id.name=/Dto$/]', message: 'SG-FE-TS-04: name transport models *Request/*Response/*Settings, never *Dto.' },
        { selector: 'MemberExpression[object.name=/^(localStorage|sessionStorage)$/]', message: 'SG-FE-API-05: auth tokens never live in web storage; use an HttpOnly cookie or BFF.' },
        { selector: 'Decorator[expression.callee.name=/^(Input|Output)$/]', message: 'SG-FE-NG-04: use signal inputs/outputs (input(), output(), model()), not decorators.' },
      ],
      // SG-FE-SEC-03
      'no-eval': 'error',
      'no-new-func': 'error',
      'no-implied-eval': 'error',
      // SG-FE-FMT-02 import ordering
      'import-x/order': ['warn', { groups: ['builtin', 'external', 'internal', 'parent', 'sibling', 'index'], 'newlines-between': 'always' }],
      // SG-FE-NG-07
      'rxjs-x/no-unsafe-takeuntil': 'warn',
      'rxjs-x/no-floating-observables': 'warn',
      // SG-FE-API-07 stream errors are never swallowed
      'rxjs-x/no-ignored-error': 'warn',
      // SG-FE-TS-05 observables end in $
      'rxjs-x/finnish': ['warn', { functions: false, parameters: true, properties: true, variables: true }],
      // SG-FE-NG-01/02/03
      '@angular-eslint/prefer-standalone': 'error',
      '@angular-eslint/prefer-on-push-component-change-detection': 'error',
      '@angular-eslint/component-selector': ['warn', { type: 'element', prefix: 'zh', style: 'kebab-case' }],
      '@angular-eslint/directive-selector': ['warn', { type: 'attribute', prefix: 'zh', style: 'camelCase' }],
      // SG-FE-NG-04/07 signal APIs; SG-FE-NG-08 inject(); SG-FE-NG-06 host metadata
      '@angular-eslint/prefer-signals': 'error',
      '@angular-eslint/no-uncalled-signals': 'error',
      '@angular-eslint/prefer-inject': 'warn',
      '@angular-eslint/prefer-host-metadata-property': 'warn',
      '@angular-eslint/component-class-suffix': 'warn',
      '@angular-eslint/directive-class-suffix': 'warn',
      '@angular-eslint/no-input-rename': 'warn',
      '@angular-eslint/no-output-rename': 'warn',
      '@angular-eslint/use-lifecycle-interface': 'warn',
    },
  },
  {
    files: ['**/*.html'],
    extends: [...angular.configs.templateRecommended, ...angular.configs.templateAccessibility],
    rules: {
      // SG-FE-NG-05 built-in control flow
      '@angular-eslint/template/prefer-control-flow': 'error',
      '@angular-eslint/template/use-track-by-function': 'warn',
      '@angular-eslint/template/eqeqeq': 'error',
      '@angular-eslint/template/no-negated-async': 'warn',
      '@angular-eslint/template/banana-in-box': 'error',
      // SG-FE-I18N-03 hard-coded text (enable per app once i18n is wired)
      '@angular-eslint/template/i18n': 'off',
    },
  },
);
