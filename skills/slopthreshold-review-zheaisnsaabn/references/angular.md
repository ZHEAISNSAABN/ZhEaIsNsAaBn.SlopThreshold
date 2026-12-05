# Angular & TypeScript Review Rules

Source: Angular team's official AI best-practices file (https://angular.dev/assets/context/best-practices.md), plus angular-eslint presets. **Check the repo's Angular version first**: several rules depend on the version (tagged below).

## Version gate (check first)
- Read `package.json` → `@angular/core` version.
- **Don't push v20+/v22+ idioms onto older apps** without flagging that they need an upgrade.

## TypeScript
- **Strict** type checking on (`strict: true`).
- Rely on **type inference** when the type is obvious.
- **No `any`**. Use `unknown` and narrow it.

## Components
- **Standalone components**, not NgModules. On v20+, don't write `standalone: true` (it's the default).
- **OnPush**: on v22+ it's the default, so don't set it explicitly. On older versions, **require** `ChangeDetectionStrategy.OnPush`.
- **Small, single-responsibility** components.
- Use **`input()` / `output()`** functions, not `@Input` / `@Output` decorators (v17.1+).
- Use **`model()`** for two-way binding.
- Use **`computed()`** for derived state, and **`linkedSignal()`** for state tied to other sources.
- Use the **`host` property**, not `@HostBinding` / `@HostListener`.
- Use **`class` / `style` bindings**, not `ngClass` / `ngStyle`.
- **No `CommonModule` import**. Import only the directives and pipes the template uses.
- Use **`NgOptimizedImage`** for static images (not for inline base64).

## State
- **Signals** for local state, `computed()` for derived state.
- **Pure** transformations. Use `set` / `update`, never `mutate`.

## Templates
- **Built-in control flow** (`@if`, `@for`, `@switch`), not `*ngIf`, `*ngFor` or `*ngSwitch` (v17+).
- **`@for` must have a meaningful `track`** (an id, not `$index`, for lists that change).
- **No complex logic** in templates: move it to `computed()`.
- **`async` pipe** for observables in templates.
- **Don't assume browser globals** (`window`, `document`, `Date`) exist: matters for SSR.

## Forms
- New forms: **Signal Forms** (v22). Otherwise use **reactive forms** over template-driven ones.

## Services & DI
- One **single responsibility** per service.
- Use **`inject()`**, not constructor injection.
- v22+: new singletons can use **`@Service`** instead of `@Injectable({ providedIn: 'root' })`.

## Routing & performance
- **Lazy-load** feature routes.
- Use **`@defer`** for heavy, below-the-fold UI.
- Respect **bundle budgets** in `angular.json`.

## RxJS (where still used)
- **No leaks**: use `takeUntilDestroyed()`, the `async` pipe, or `toSignal()`. Flag manual `subscribe()` with no teardown.
- **No nested `subscribe()`**: use `switchMap`, `mergeMap`, `concatMap` or `exhaustMap`.
- Pick the flattening operator on purpose: `switchMap` for search, `exhaustMap` for submit, `concatMap` for ordered writes.

## Security
- **Never the DomSanitizer bypass-trust methods** on user-controlled data. Treat it as **BLOCKER**.
- No **`innerHTML`** with unsanitized input; no direct DOM manipulation via `ElementRef.nativeElement`.
- Use `HttpClient` **XSRF** support for cookie-auth APIs. Keep secrets out of `environment.ts`, since the bundle is public.

## Accessibility
- Must pass **AXE** and meet **WCAG AA**: focus management, contrast, valid ARIA.
- Rules mirrored by the **angular-eslint `accessibility` preset**: alt text, label ↔ control, elements have content, `click` paired with key events, interactive elements focusable, no positive `tabindex`, `button` has `type`, valid ARIA.

## Enforcement (recommend in repo)
- `@angular-eslint` **recommended** + **template/recommended** + **template/accessibility**.
- `typescript-eslint` **strict** / stylistic configs.
- Don't report nits an analyzer already catches.
