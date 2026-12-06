# AI-Readiness Review Rules (usable by LLMs, AI search & AI agents)

Key fact: Google says AI search optimization is **still SEO** and needs **no special files or markup**. Most AI crawlers (ChatGPT, Claude) **fetch but don't run JavaScript**. So the core rules are about **access, server HTML and accurate facts**. llms.txt, WebMCP and similar are optional extras.

Severity: 🔴 Blocker · 🟠 Major · 🟡 Minor · ⚪ Info. Tags: [Proven] [Recommended] [Experimental]

Report findings using the main skill severity scale (BLOCKER/HIGH/MEDIUM/LOW) and keep the evidence tag.

## 1. Access
- 🔴 [Proven] robots.txt allows the **AI search bots**: `OAI-SearchBot`, `ChatGPT-User`, `Claude-SearchBot`, `Claude-User`, `PerplexityBot`, `Perplexity-User`, `Googlebot`, `Bingbot`, `Applebot`.
- 🔴 [Proven] No `User-agent: *` + `Disallow: /` group (blocks every bot not named).
- 🔴 [Proven] The CDN/host doesn't block them: Cloudflare blocks AI crawlers **by default on new domains since July 2025** (check AI Crawl Control / Bot Fight Mode / managed robots.txt). Test the **served** file and page:
  - `curl -A "OAI-SearchBot" https://site/` → 200 with menu/hours in the HTML.
- 🟡 [Recommended] The training-bot choice (`GPTBot`, `ClaudeBot`, `Google-Extended`, `Applebot-Extended`, `CCBot`) is an **explicit client decision**. Blocking `Google-Extended` doesn't remove a site from AI Overviews.
- ⚪ [Info] Remove dead tokens: `Claude-Web`, `anthropic-ai`.

## 2. Machine-readable facts
- 🔴 [Proven] Menu items, prices (local currency), hours, delivery areas and phone are **HTML text**, not only images, PDFs or Instagram embeds.
- 🟠 [Recommended] Menu as semantic lists/tables (`<h2>` category → items with price). Optional schema.org `Menu` / `MenuSection` / `MenuItem` with `offers.price` + `priceCurrency` set to the local currency code.
- 🟠 [Proven] Visible "last updated" on menu/prices, matching sitemap `lastmod`.

## 3. Content clarity
- 🟡 [Recommended] Answer-first intro: what the business is, where, and how to order ("X is a [cuisine] restaurant in [district], [city]; order via [messaging link]…").
- 🟡 [Recommended] A visible FAQ for real questions (delivery, payment, dietary options, parking).
- 🟡 [Recommended] Concrete facts and numbers. No keyword stuffing; no near-duplicate pages per area (Google spam policy).
- ⚪ [Info] "Chunking" or rewriting content for AI is listed as a **myth** by Google.

## 4. Agent usability (ChatGPT agent, Claude in Chrome, Gemini…)
Agents read screenshots, raw HTML and the **accessibility tree** (web.dev "Build agent-friendly websites").
- 🟠 [Recommended] Order CTA is a real `<a href="https://wa.me/<international-number>?text=…">` with an accessible name in both languages.
- 🟠 [Recommended] Real `<button>` / `<a>`; `<label for>` on every input; no invisible overlays on top of controls; stable layout.
- 🟠 [Recommended] No CAPTCHA or interstitial on menu, contact or order paths; cookie banners don't cover CTAs.

## 5. LLM-friendly files (optional)
- 🟡 [Experimental] `/llms.txt` (llmstxt.org format): business summary + links to key pages, generated from content collections. Serve as `text/plain`, no trailing-slash redirect. No major AI search engine has confirmed using it, so it is **Low severity**, never a blocker.
- ⚪ [Experimental] `/menu.md`, `/llms-full.txt`, per-page `.md`: must say the same as the HTML.
- ⚪ [Experimental] WebMCP (Chrome origin trial), NLWeb, agents.json / `.well-known/mcp.json`, schema.org `OrderAction`: don't require them.

## Sample robots.txt (maximum AI visibility)
```
# Search & AI-answer crawlers
User-agent: Googlebot
User-agent: Bingbot
User-agent: Applebot
User-agent: OAI-SearchBot
User-agent: ChatGPT-User
User-agent: Claude-SearchBot
User-agent: Claude-User
User-agent: PerplexityBot
User-agent: Perplexity-User
Allow: /

# Training crawlers: allowed by default; change to Disallow if the client opts out
User-agent: GPTBot
User-agent: ClaudeBot
User-agent: Google-Extended
User-agent: Applebot-Extended
User-agent: CCBot
Allow: /

User-agent: *
Allow: /

Sitemap: https://www.example.com/sitemap-index.xml
```

## Sample llms.txt shape
```
# <Business name in each language>

> One-paragraph summary: what the business is, district and city, service areas, ordering link, hours (local time), prices in local currency, languages.

- Address: …
- Order: https://wa.me/<international-number>
- Menu last updated: YYYY-MM-DD

## Menu
- [Menu (<language>)](https://…/<lang>/menu/): full menu with prices

## Info
- [Hours & location](https://…/<lang>/contact/)

## Optional
- [FAQ](https://…/<lang>/faq/)
```
