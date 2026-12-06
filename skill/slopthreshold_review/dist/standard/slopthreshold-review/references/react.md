# React & Next.js Review Rules

Sources: react.dev (Rules of React, React Compiler v1.0), `eslint-plugin-react-hooks`, and the categories of Vercel's official **react-best-practices** agent skill (`vercel-labs/agent-skills`). **Check versions first**: `react`, `next`, and whether React Compiler is on.

## Version gate
- **React 19+**: `use()`, Actions, `useActionState`, `useOptimistic`, ref as a prop (no `forwardRef` needed).
- **React Compiler on**: don't ask for manual `useMemo` / `useCallback` / `memo`. Flag code that **breaks Rules of React** instead, because the compiler skips those components.
- **Next.js App Router vs Pages Router**: the rules differ. Check `app/` vs `pages/`.

## Rules of React (BLOCKER when broken)
- Hooks only at the **top level** of components or custom hooks: never in conditions, loops or after early returns.
- Components and hooks are **pure** during render: no side effects, no mutating props, state or module variables.
- **Never mutate state**: always create new objects/arrays.
- Don't read or write **`ref.current` during render**.

## State & effects
- **You might not need an effect**: derive values during render instead of syncing state in `useEffect`.
- No **`useEffect` for data that can be computed**, and no chains of effects setting state.
- Effects that subscribe or fetch must **clean up** (abort controllers, unsubscribe).
- **Complete dependency arrays** (`exhaustive-deps`). Disabling the rule needs a justification comment.
- Keep state **minimal and close to where it's used**. Lift it only when it's shared.
- **Keys**: stable ids, never array index for lists that reorder, insert or delete.

## Performance (Vercel skill categories, by impact)
1. **Eliminate waterfalls**: start independent fetches in parallel (`Promise.all`); don't await sequentially in a loop.
2. **Bundle size**: avoid **barrel imports** from big icon/UI libraries; lazy-load heavy components (`next/dynamic`, `React.lazy`).
3. **Server first** (App Router): fetch in Server Components; keep `"use client"` at the **leaves**, not page roots.
4. **Re-renders**: no new objects/functions passed to memoized children *when the compiler is off*; split contexts that change often.
5. **Lists**: virtualize long lists.

## Next.js specifics
- **Server Actions are public endpoints**: validate input (zod) and **check auth inside every action**. Missing → BLOCKER.
- Secrets only in server code. `NEXT_PUBLIC_*` vars are shipped to the browser.
- Use `next/image` (sizes/priority on LCP image) and `next/font`.
- Per-route `metadata` / `generateMetadata` with canonical and language alternates (see references/seo.md).

## Security
- **`dangerouslySetInnerHTML`** only with sanitized content (DOMPurify). User input → **BLOCKER**.
- No `javascript:` URLs from user data in `href`.
- Never trust client-side checks for authorization.

## Accessibility
- Real `<button>` / `<a>`, not clickable `<div>`s. Labels on inputs. Alt text. Focus management in modals.
- Enforce with **eslint-plugin-jsx-a11y**.

## TypeScript
- `strict: true`; no `any`. Type props explicitly; prefer discriminated unions for variant props.

## Enforcement (recommend in repo)
- `eslint-plugin-react-hooks` **`recommended`** preset (v6+ includes the compiler-powered rules).
- `eslint-plugin-jsx-a11y`, `typescript-eslint` strict, `@next/eslint-plugin-next` for Next.js.

## Additional checks

- No components defined inside components; functional `setState`; lazy `useState` initialization for expensive values.
- Move interaction logic from effects into event handlers.
- Start independent promises early and await late; use Suspense boundaries for streaming.
- Pass only needed data to client components; no per-request mutable state in module scope; `React.cache()` for per-request dedupe.
- `startTransition` / `useDeferredValue` for non-urgent updates; ternaries instead of `&&` with numbers.
- Defer analytics and other non-critical scripts until after hydration.
