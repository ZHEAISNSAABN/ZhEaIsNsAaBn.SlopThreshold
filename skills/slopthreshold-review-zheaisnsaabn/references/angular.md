# Angular Review Rules (ST-NG-01..13)

Source: Angular team's official AI best-practices file
(https://angular.dev/assets/context/best-practices.md), plus
angular-eslint presets. This pack complements guide section 31
(ST-FE-NG-01..14); cite the ST-NG ID below in every Angular
finding's Ref and name it in OVERRIDE/BYPASS tags.

## ST-NG-01 Version gate
- Read `package.json` for the `@angular/core` version first.
- Do not push v20+/v22+ idioms onto older apps without flagging
  that they need an upgrade; several rules below are version-tagged.
- TypeScript `strict: true`; rely on inference when obvious; no
  `any` - use `unknown` and narrow (guide ST-FE-TS-01/02).

## ST-NG-02 Standalone components
- Standalone components, not NgModules. On v20+, do not write
  `standalone: true` (it is the default).
- Small, single-responsibility components; a component renders and
  binds, data shaping lives in services or pure functions.
- No `CommonModule` import; import only the directives and pipes
  the template uses. Use `NgOptimizedImage` for static images
  (not inline base64).

## ST-NG-03 OnPush change detection
- OnPush on every component: explicit
  `ChangeDetectionStrategy.OnPush` before v22; the default on
  v22+, where it is not set explicitly.
- Zoneless where the version supports it; never call
  `ChangeDetectorRef.detectChanges()` to paper over state that
  should be a signal.

## ST-NG-04 Signals and state
- Signals for local state, `computed()` for derived state,
  `linkedSignal()` for state tied to other sources.
- Pure transformations; `set` / `update`, never `mutate`.
- `effect()` only for side effects that leave Angular, never to
  copy one signal into another.

## ST-NG-05 Inputs, outputs and host
- `input()` / `input.required()` / `output()` functions, not
  `@Input` / `@Output` decorators (v17.1+); `model()` for
  two-way binding.
- `host` property for host bindings/listeners, not
  `@HostBinding` / `@HostListener`.
- `class` / `style` bindings, not `ngClass` / `ngStyle`.

## ST-NG-06 Templates and control flow
- Built-in control flow (`@if`, `@for`, `@switch`, `@defer`), not
  `*ngIf`, `*ngFor` or `*ngSwitch` (v17+).
- `@for` must have a meaningful `track` (an id, not `$index`, for
  lists that change).
- No complex logic in templates: move it to `computed()`. No
  function calls in bindings that run every change-detection pass.
- `async` pipe for observables in templates; do not assume
  browser globals (`window`, `document`) exist (SSR).

## ST-NG-07 Subscriptions and RxJS
- No leaks: `takeUntilDestroyed()`, the `async` pipe, or
  `toSignal()`. Flag manual `subscribe()` with no teardown.
- No nested `subscribe()`: use `switchMap`, `mergeMap`,
  `concatMap` or `exhaustMap`, picked on purpose - `switchMap`
  for search, `exhaustMap` for submit, `concatMap` for ordered
  writes.
- Signals for state, RxJS only for streams; bridge with
  `toSignal()` / `toObservable()`.

## ST-NG-08 Services and dependency injection
- One single responsibility per service; `inject()` in field
  initializers, not constructor injection.
- `providedIn: 'root'` unless the service holds per-feature
  state; v22+ new singletons may use `@Service`.
- Library configuration through one `provide<Thing>()` returning
  `EnvironmentProviders` with a typed `*Settings` and an
  `InjectionToken`.

## ST-NG-09 Forms
- New forms: Signal Forms (v22+). Otherwise reactive forms over
  template-driven ones; existing reactive forms may stay until
  touched.
- Validation messages keyed by the same error codes the backend
  returns; client validation is UX only, the server result is
  final.

## ST-NG-10 Routing and performance
- Lazy-load feature routes; `@defer` for heavy, below-the-fold UI.
- Respect bundle budgets in `angular.json`; a budget breach is a
  finding, not a suggestion.
- Route-level components load data; shared components take inputs
  and emit outputs only.

## ST-NG-11 Security
- Never the DomSanitizer bypass-trust methods on user-controlled
  data. Treat it as BLOCKER. Any bypass needs a review comment
  naming the value's source and why it is safe.
- No `[innerHTML]` with unsanitized server or user data; no
  direct DOM manipulation via `ElementRef.nativeElement`.
- `HttpClient` XSRF support for cookie-auth APIs; secrets stay
  out of `environment.ts` - the bundle is public.

## ST-NG-12 Accessibility
- Pass AXE, meet WCAG AA: focus management, contrast, valid ARIA,
  semantic HTML first.
- angular-eslint `accessibility` preset: alt text, label to
  control, elements have content, `click` paired with key events,
  interactive elements focusable, no positive `tabindex`,
  `button` has `type`.

## ST-NG-13 Enforcement and tests
- `@angular-eslint` recommended + template/recommended +
  template/accessibility; `typescript-eslint` strict/stylistic.
- Tests run zoneless with `await fixture.whenStable()`; no
  `fakeAsync` reliance; CDK component harnesses for shared
  components.
- Do not report nits an analyzer already catches.
