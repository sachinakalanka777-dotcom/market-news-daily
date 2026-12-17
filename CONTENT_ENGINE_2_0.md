# MarketPulse News — Content Engine 2.0

This upgrade preserves the existing static-site, RSS, image, market-data and Facebook publishing workflow while adding cross-source trend signals and optional SEC-backed company intelligence.

## What changed

- **Trend signals:** similar headlines from different feeds are grouped instead of discarded. The lead story keeps a coverage count and source list. A deterministic trend score combines the existing market relevance score, cross-source coverage and freshness.
- **Trending topics:** the homepage can show frequently covered financial topics. Coverage is an editorial signal, not a prediction of market direction.
- **Company intelligence:** when an article clearly names a US-listed SEC filer, the pipeline can attach the official ticker, exchange, SIC industry description, business headquarters and latest available SEC XBRL facts for revenue, net income, assets, liabilities and long-term debt.
- **Source transparency:** company metrics show their reporting period and SEC filing links. Company facts are also supplied to the blog writer as source context.
- **Blog quality gate:** daily analysis is required to contain 600–900 words, 4–6 analytical sections, 3–5 takeaways and at least two verified news sources. If Gemini declines publication or fails validation, Groq is tried as the fallback.
- **Provider fallback:** if an AI provider returns unusable story IDs, the next configured provider is tried before falling back to publisher snippets.
- **SEO:** individual blog pages now include Article structured data, canonical URL, publication date, Open Graph and X/Twitter metadata, and GA4 tracking.
- **Feed date handling:** RSS dates are converted as UTC without depending on the machine's local timezone; HTML entities in snippets are decoded.
- **Facebook queue:** duplicate stories are removed before schedule slots are assigned, avoiding artificial 30-minute gaps. The blog is scheduled after the final news post that was actually scheduled.
- **Deployment hygiene:** the workflow removes source Python files, templates and workflow files from the generated public deployment directory.

## Required GitHub repository variable

To enable SEC company intelligence, add a **repository variable** (not a secret) in:

`GitHub repository → Settings → Secrets and variables → Actions → Variables → New repository variable`

Name: `SEC_USER_AGENT`

Value: a descriptive application identifier with a real contact email, for example:

`MarketPulse News Content Engine contact@your-domain.example`

Replace the example address with an email address you control. The SEC asks automated clients to identify themselves with a descriptive User-Agent and contact information. The pipeline skips SEC lookups if this variable is missing or has no `@` contact marker. No SEC API key is required.

Official SEC API documentation:
- https://www.sec.gov/search-filings/edgar-application-programming-interfaces
- https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data

## Data coverage limitations

- SEC company facts cover US SEC filers and standardized XBRL facts. They do not provide a universal profile for every international company.
- CEO names and current market capitalization are intentionally not guessed or derived from unrelated fields. They are omitted unless a future trusted source is integrated.
- A missing financial metric means the relevant standardized fact was not found in the selected SEC facts response; it must not be interpreted as zero.
- Company matching is conservative and based on company-name matches in the article headline and summary. It can miss a company mentioned only by ticker or an alias.
- Cross-source trend scores are calculated from the monitored RSS feeds. This is not Google Trends or a complete measure of all global media coverage.

## Existing configuration retained

- Daily build schedule: 06:00 Sri Lanka time.
- Main news categories and static site structure retained.
- Existing Gemini/Groq environment variables retained.
- Existing Unsplash image integration and image credits retained.
- Existing Facebook Page ID/token GitHub secrets and Sri Lanka-time scheduling retained.
- No API keys, Facebook tokens or passwords are stored in source files.
