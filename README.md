# Free GitHub Multi-Page Auto-SEO Discovery Suite (v4 Fixed)

Enter **one single URL** — the crawler reads `sitemap.xml` (including `robots.txt` sitemap indexes) and internal navigation links across your top 8 pages, extracts site-wide keywords, discovers your top organic competitors using a 3-engine SERP + Common Crawl fallback pipeline, crawls each competitor's top pages for keyword gaps, checks Open PageRank authority, and fetches CrawlGraph backlinks.

## How to Run on Any Single URL
1. Upload all files (including `.github/workflows/seo_cron.yml`) to a public GitHub repository.
2. Add your secrets under **Settings > Secrets and variables > Actions**:
   - `OPR_API_KEY`
   - `CRAWLGRAPH_API_KEY`
3. Go to **Actions > Auto SEO Discovery & Tracker > Run workflow**.
4. Paste **any single website URL** (e.g., `https://yourdomain.com`) into the **Target Website URL** input box and click **Run workflow**.
5. Enable **Settings > Pages > Deploy from branch (`main`)** to view your live report.
