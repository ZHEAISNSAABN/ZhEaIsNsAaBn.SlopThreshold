# Astro + Tailwind Review Rules (static sites)

Context: affordable **static** sites for small local businesses, with **messaging-based ordering** (for example WhatsApp). Priorities: **fast, cheap to host, SEO for local search, accessible, mobile-first**.

## Version gate
- Check `astro` and `tailwindcss` versions in `package.json`.
- Astro AI tools often suggest **outdated APIs** (content collections, actions, sessions, formerly-experimental features). Verify against current docs (Astro Docs MCP: https://mcp.docs.astro.build/mcp).

## Islands & JavaScript
- **Zero JS by default**. Every `client:*` directive needs a reason.
- Pick the **lightest directive**: `client:visible` / `client:idle` over `client:load`; `client:only` only when SSR is impossible.
- Don't hydrate a whole page or layout for one interactive widget.
- Prefer plain `<script>` in `.astro` (bundled by Astro) over a framework island for small interactions.

## Content & data
- Business data (menu, products, hours, branches) lives in **content collections** / data files with a **schema** (zod). No hard-coded copies scattered across pages.
- **One source of truth** for phone/WhatsApp number, address and hours.

## Images & assets
- Use **`astro:assets` `<Image />` / `<Picture />`**, not raw `<img>`, for local images (sizing, modern formats, lazy-loading).
- Every image has **width/height** (prevents CLS) and meaningful **`alt`** (decorative → `alt=""`).
- The above-the-fold hero is **not lazy-loaded**; give it `fetchpriority="high"`.

## Security
- **`set:html` only with trusted content**. User or CMS input without sanitizing → **BLOCKER**. (`eslint-plugin-astro` rule `astro/no-set-html-directive`.)
- **Secrets never reach the client**: use `astro:env` with server-only/secret fields. `PUBLIC_*` env vars are public.
- External links with `target="_blank"` get `rel="noopener noreferrer"`.
- Recommend **security headers** at the host (CSP, `X-Content-Type-Options`, `Referrer-Policy`).

## WhatsApp ordering
- Use **`https://wa.me/<number>`**: full international number (country code plus number), **digits only** (no `+`, spaces or dashes).
- Prefill via `?text=` with **`encodeURIComponent`**: non-ASCII text and newlines must be encoded.
- Build the link in **one helper/component**, not copy-pasted per page.
- The order button works **without JS** (plain link); JS only enhances it (e.g. a cart summary).

## SEO (local business)
- Unique **`<title>` + meta description** per page, plus canonical URL and Open Graph tags.
- **`LocalBusiness` JSON-LD** (or a subtype such as `Restaurant`): name, address, geo, phone, opening hours, URL, matching what's visible on the page.
- `@astrojs/sitemap` + `robots.txt`. Correct **`lang`** and **`dir`** for each language (`dir="rtl"` for RTL languages).

## Accessibility
- Semantic landmarks (`header`, `nav`, `main`, `footer`), one `h1`, logical heading order.
- **WCAG AA contrast**, visible focus styles, tap targets ≥ 44px on mobile.
- Enforce with **`eslint-plugin-astro` + `jsx-a11y-recommended`** config.

## Tailwind
- v4: theme tokens in CSS via **`@theme`** (brand colours, fonts), not repeated arbitrary values like `text-[#1a2b3c]`.
- Repeated class clusters → extract a **component**, not `@apply` everywhere.
- Class order via **prettier-plugin-tailwindcss**. Don't review ordering by hand.
- No dynamically built class names (`bg-${color}-500`): Tailwind can't detect them.

## Performance budget
- Target **Lighthouse ≥ 90** on mobile for Performance / Accessibility / SEO / Best Practices.
- Self-host or preload the main font; use `font-display: swap`; limit font weights.

## Enforcement (recommend in repo)
- `astro check` in CI, `eslint-plugin-astro` recommended + jsx-a11y, Prettier with the astro + tailwind plugins.
