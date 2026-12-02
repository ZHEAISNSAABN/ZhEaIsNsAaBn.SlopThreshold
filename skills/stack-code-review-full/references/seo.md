# SEO Review Rules (Astro / Angular SSR / Next.js; multilingual sites)

Based on Google Search Central (incl. the May 2026 AI optimization guide: optimizing for AI search **is still SEO**), web.dev Core Web Vitals, Google's LocalBusiness docs, and Bing guidelines.

Severity: 🔴 Blocker · 🟠 Major · 🟡 Minor · ⚪ Info. Tags: [Proven] [Recommended] [Experimental]

Report findings using the main skill severity scale (BLOCKER/HIGH/MEDIUM/LOW) and keep the evidence tag.

## 1. Indexability & crawl
- 🔴 [Proven] No accidental `noindex`, `nosnippet` or `max-snippet:0` on public pages (also blocks AI Overviews eligibility).
- 🔴 [Proven] robots.txt doesn't block Googlebot/Bingbot or CSS/JS, and lists the `Sitemap:` URL.
- 🟠 [Proven] Every indexable page is in the sitemap; 404 / redirect / noindex pages are not. `lastmod` is real.
- 🟠 [Proven] One **absolute, self-referencing canonical** per page, matching the `trailingSlash` policy, sitemap URLs and hreflang URLs.
- 🟡 [Recommended] No `NOCACHE` / `NOARCHIVE` on pages meant to be cited (limits Bing Copilot).

## 2. Rendering
- 🔴 [Proven] Main content (name, hours, menu, prices, address, phone) is in **server-rendered / prerendered HTML**. Never only in `client:only` islands, `"use client"` fetch-after-mount, or browser-only Angular code.
- 🟠 [Proven] Internal links are real `<a href>`, not JS click handlers.
- 🟡 [Recommended] Each URL renders fully on direct load (view transitions/prefetch don't replace real pages).

## 3. Head & snippets
- 🟠 [Proven] Unique `<title>` and meta description per page **and per language**.
- 🟡 [Recommended] One `<h1>`, logical heading order. Open Graph per locale (`og:locale` matching each language and region).

## 4. Multilingual (including RTL languages)
- 🔴 [Proven] `<html lang dir>` set per language in the server HTML (for example `lang="ar" dir="rtl"`, `lang="en" dir="ltr"`), not set by JS.
- 🔴 [Proven] **Reciprocal hreflang** in `<head>` (one entry per language and region served, plus `x-default`), absolute URLs, each page lists itself.
  - Astro: i18n routing **does not** emit hreflang tags. The layout must add them (`getAbsoluteLocaleUrl()`).
- 🟠 [Proven] `@astrojs/sitemap` `i18n` option matches. No hreflang to untranslated pages.
- 🟡 [Recommended] Language switcher uses links. No auto-redirect by IP or `Accept-Language`.

## 5. Structured data (JSON-LD)
- 🔴 [Proven] JSON-LD parses and **matches visible content** (mismatch = manual-action risk).
- 🟠 [Proven] Most specific type (`Restaurant`, `Bakery`, `CafeOrCoffeeShop`, `Store`…) with: `name`, full `address`, `geo` (≥ 5 decimals), `telephone` (international format, `+<country code>`), `url`, `openingHoursSpecification`, `priceRange` (< 100 chars, in local currency, e.g. `"<CUR> 100-300"`), `servesCuisine`, `menu` + `hasMenu`, `sameAs` (business profile, social profiles, local marketplaces and delivery platforms).
- 🟡 [Recommended] `Organization` / `WebSite`, `BreadcrumbList`, `areaServed` (delivery zones), `acceptsReservations`.
- ⚪ [Info] FAQPage / HowTo no longer give rich results; don't fail a PR for missing them. **Never** self-serving `aggregateRating` / `review` on your own business.

## 6. Local / NAP
- 🔴 [Proven] Name, address, phone identical across footer, contact page, JSON-LD, Google Business Profile, and the wa.me number.
- 🟠 [Recommended] Map / GBP link; Address as text in each site language.

## 7. Core Web Vitals (p75 field data)
- 🟠 [Proven] **LCP ≤ 2.5 s, INP ≤ 200 ms, CLS ≤ 0.1**.
- 🟠 [Proven] Hero image preloaded / `fetchpriority="high"`, not lazy. All images have width/height.
- 🟡 [Recommended] Self-hosted font subsets for the site's languages and scripts, `font-display: swap`. Third-party scripts deferred. Lighthouse ≥ 90.

## 8. Images
- 🟠 [Proven] Descriptive `alt` in the page's language; modern formats (Astro `<Image>`, `next/image`, `NgOptimizedImage`); descriptive filenames.

## 9. Discovery & tooling
- 🟡 [Recommended] Google Search Console + Bing Webmaster Tools verified.
- 🟡 [Recommended] IndexNow through **one** submitter only (an Astro integration *or* Cloudflare Crawler Hints, not both). If the integration uses a change cache, commit it.
- Checks: Lighthouse CI, Unlighthouse (whole site), Rich Results Test, validator.schema.org.

## Framework notes
- **Angular**: `@angular/ssr` with prerendering for marketing pages; `Title` / `Meta` per route; no content behind `isPlatformBrowser` only.
- **Next.js**: `metadata` / `generateMetadata` with `alternates.canonical` + `alternates.languages`; `app/sitemap.ts`, `app/robots.ts`; indexable content in Server Components.
