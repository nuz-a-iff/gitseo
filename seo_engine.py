import os
import re
import json
import time
import xml.etree.ElementTree as ET
from collections import Counter
from urllib.parse import urlparse, urljoin, parse_qs, unquote
from datetime import datetime, timezone

import requests
from bs4 import BeautifulSoup

# ==============================================================================
# SINGLE-URL CONFIGURATION
# ==============================================================================
DEFAULT_TARGET_URL = "https://coinplayhub.bet"
MAX_SITE_PAGES = 8

OPR_API_KEY = os.environ.get("OPR_API_KEY", "")
CRAWLGRAPH_API_KEY = os.environ.get("CRAWLGRAPH_API_KEY", "")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
}

STOP_WORDS = {
    "the", "and", "for", "that", "this", "with", "you", "your", "are", "from",
    "have", "has", "was", "were", "will", "can", "all", "not", "but", "what",
    "when", "where", "who", "which", "how", "why", "our", "out", "use", "using",
    "get", "new", "more", "best", "top", "free", "online", "site", "website",
    "page", "home", "welcome", "about", "contact", "privacy", "policy", "terms",
    "login", "sign", "menu", "search", "read", "click", "here", "into", "over",
    "also", "than", "then", "them", "they", "their", "there", "been", "being",
    "just", "like", "make", "made", "most", "many", "some", "such", "only", "other",
    "com", "www", "http", "https", "html", "php", "org", "net", "edu", "gov"
}

NOISE_DOMAINS = {
    "google.com", "youtube.com", "facebook.com", "instagram.com", "twitter.com",
    "x.com", "linkedin.com", "pinterest.com", "reddit.com", "wikipedia.org",
    "wikimedia.org", "amazon.com", "apple.com", "microsoft.com", "github.com",
    "medium.com", "quora.com", "tiktok.com", "vimeo.com", "wordpress.org",
    "w3.org", "cloudflare.com", "schema.org", "duckduckgo.com", "bing.com",
    "yahoo.com", "brave.com", "youtu.be", "bit.ly", "t.co", "archive.org"
}

SKIP_EXTENSIONS = (
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".ico",
    ".pdf", ".zip", ".rar", ".mp4", ".mp3", ".css", ".js", ".xml", ".json"
)


def normalize_url(raw_url):
    raw_url = (raw_url or "").strip()
    if not raw_url:
        raw_url = DEFAULT_TARGET_URL
    if not raw_url.startswith(("http://", "https://")):
        raw_url = "https://" + raw_url
    parsed = urlparse(raw_url)
    domain = parsed.netloc.lower()
    if domain.startswith("www."):
        domain = domain[4:]
    base_url = f"{parsed.scheme}://{parsed.netloc}"
    return raw_url, base_url, domain


def extract_domain(url):
    try:
        if "duckduckgo.com/l/?" in url:
            qs = parse_qs(urlparse(url).query)
            if "uddg" in qs:
                url = unquote(qs["uddg"][0])
        netloc = urlparse(url).netloc.lower()
        if netloc.startswith("www."):
            netloc = netloc[4:]
        return netloc
    except Exception:
        return ""


def is_valid_html_page(url, target_domain):
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return False
    if extract_domain(url) != target_domain:
        return False
    path_lower = parsed.path.lower()
    if any(path_lower.endswith(ext) for ext in SKIP_EXTENSIONS):
        return False
    if any(skip in path_lower for skip in ("/wp-admin", "/wp-login", "/cart", "/checkout", "/tag/", "/author/")):
        return False
    return True


def fetch_page_soup(url):
    try:
        res = requests.get(url, headers=HEADERS, timeout=12)
        return res, BeautifulSoup(res.text, "html.parser")
    except Exception as e:
        return None, str(e)


def discover_site_pages(start_url, base_url, target_domain, max_pages=8):
    discovered = []
    seen = set()

    def add_url(u):
        clean = u.split("#")[0].rstrip("/")
        if clean and clean not in seen and is_valid_html_page(clean, target_domain):
            seen.add(clean)
            discovered.append(clean)

    add_url(start_url)
    add_url(base_url)

    sitemap_candidates = [
        f"{base_url}/sitemap.xml",
        f"{base_url}/sitemap_index.xml",
        f"{base_url}/wp-sitemap.xml",
    ]
    try:
        robots_res = requests.get(f"{base_url}/robots.txt", headers=HEADERS, timeout=8)
        if robots_res.status_code == 200:
            for line in robots_res.text.splitlines():
                if line.lower().startswith("sitemap:"):
                    sm_url = line.split(":", 1)[1].strip()
                    if sm_url not in sitemap_candidates:
                        sitemap_candidates.insert(0, sm_url)
    except Exception:
        pass

    checked_sitemaps = set()
    queue = list(sitemap_candidates)
    while queue and len(discovered) < max_pages * 2:
        sm_url = queue.pop(0)
        if sm_url in checked_sitemaps:
            continue
        checked_sitemaps.add(sm_url)
        try:
            sm_res = requests.get(sm_url, headers=HEADERS, timeout=10)
            if sm_res.status_code != 200 or "<" not in sm_res.text:
                continue
            root = ET.fromstring(sm_res.content)
            for elem in root.iter():
                tag = elem.tag.split("}")[-1].lower()
                if tag == "loc" and elem.text:
                    loc = elem.text.strip()
                    if loc.endswith(".xml") and loc not in checked_sitemaps and len(queue) < 6:
                        queue.append(loc)
                    else:
                        add_url(loc)
                if len(discovered) >= max_pages * 2:
                    break
        except Exception:
            continue

    start_res, start_soup = fetch_page_soup(start_url)
    if start_res and not isinstance(start_soup, str):
        for a in start_soup.find_all("a", href=True):
            add_url(urljoin(start_url, a["href"]))
            if len(discovered) >= max_pages * 2:
                break

    prioritized = [discovered[0]] + sorted(
        discovered[1:],
        key=lambda u: (len(urlparse(u).path.strip("/").split("/")), len(u))
    )
    return prioritized[:max_pages], start_res, start_soup


def score_phrases_from_soup(soup, target_domain):
    brand_tokens = set(re.split(r"[^a-z0-9]+", target_domain.split(".")[0].lower()))
    weighted_phrases = Counter()

    title_text = soup.title.string.strip() if (soup.title and soup.title.string) else ""
    meta_desc_tag = soup.find("meta", attrs={"name": "description"})
    meta_desc = meta_desc_tag["content"].strip() if (meta_desc_tag and meta_desc_tag.get("content")) else ""
    meta_kw_tag = soup.find("meta", attrs={"name": "keywords"})
    meta_kw = meta_kw_tag["content"].strip() if (meta_kw_tag and meta_kw_tag.get("content")) else ""

    h1_texts = [h.get_text(" ", strip=True) for h in soup.find_all("h1")]
    h2_texts = [h.get_text(" ", strip=True) for h in soup.find_all("h2")[:12]]
    body_text = " ".join(p.get_text(" ", strip=True) for p in soup.find_all("p")[:30])

    if meta_kw:
        for item in meta_kw.split(","):
            clean = re.sub(r"[^a-z0-9\s-]", "", item.lower()).strip()
            if 2 <= len(clean) <= 45 and clean not in brand_tokens:
                weighted_phrases[clean] += 10

    zones = [
        (title_text, 6),
        (" ".join(h1_texts), 5),
        (meta_desc, 4),
        (" ".join(h2_texts), 3),
        (body_text, 1),
    ]

    for text, weight in zones:
        if not text:
            continue
        chunks = re.split(r"[|•·–—:\-,.!?/()\[\]{}]+", text.lower())
        for chunk in chunks:
            tokens = [
                t for t in re.findall(r"[a-z0-9]{2,}", chunk)
                if t not in STOP_WORDS and t not in brand_tokens and not t.isdigit()
            ]
            for n in (2, 3):
                for i in range(len(tokens) - n + 1):
                    phrase = " ".join(tokens[i:i + n])
                    weighted_phrases[phrase] += weight
            for t in tokens:
                if len(t) >= 4:
                    weighted_phrases[t] += max(1, weight // 2)

    return weighted_phrases


def select_top_keywords(weighted_phrases, target_domain, max_keywords=10):
    sorted_items = sorted(
        weighted_phrases.items(),
        key=lambda x: (len(x[0].split()) > 1, x[1]),
        reverse=True
    )
    selected = []
    for phrase, _ in sorted_items:
        if not any(phrase in existing or existing in phrase for existing in selected):
            selected.append(phrase)
        if len(selected) >= max_keywords:
            break
    return selected or [target_domain.split(".")[0]]


def crawl_multipage_site(urls, target_domain, preloaded_first=None):
    aggregate_scores = Counter()
    page_audits = []
    crawled_pages = []

    for idx, url in enumerate(urls):
        if idx == 0 and preloaded_first and preloaded_first[0] is not None:
            res, soup = preloaded_first
        else:
            res, soup = fetch_page_soup(url)
            time.sleep(0.4)

        audit = audit_page(url, res, soup, target_domain)
        page_audits.append(audit)

        if res and not isinstance(soup, str) and res.status_code == 200:
            page_scores = score_phrases_from_soup(soup, target_domain)
            aggregate_scores.update(page_scores)
            top_page_kws = select_top_keywords(page_scores, target_domain, max_keywords=4)
            crawled_pages.append({
                "url": url,
                "title": audit.get("title", url),
                "top_keywords": top_page_kws
            })

    site_keywords = select_top_keywords(aggregate_scores, target_domain, max_keywords=10)
    return site_keywords, crawled_pages, page_audits


# ==============================================================================
# MULTI-ENGINE SERP + COMMON CRAWL COMPETITOR DISCOVERY (ANTI-BLOCK FALLBACKS)
# ==============================================================================
def search_serp_multi_engine(query, max_results=15):
    """Tries DuckDuckGo HTML, then DuckDuckGo Lite, then Brave Search HTML."""
    # Engine 1: DuckDuckGo HTML
    try:
        url = f"https://html.duckduckgo.com/html/?q={requests.utils.quote(query)}"
        res = requests.get(url, headers=HEADERS, timeout=12)
        if res.status_code == 200 and "anomaly-modal" not in res.text:
            soup = BeautifulSoup(res.text, "html.parser")
            results = []
            for idx, link_el in enumerate(soup.select("a.result__a"), start=1):
                href = link_el.get("href", "")
                dom = extract_domain(href)
                if dom:
                    results.append({"position": idx, "domain": dom, "url": href})
                if len(results) >= max_results:
                    break
            if results:
                return results
    except Exception:
        pass

    # Engine 2: DuckDuckGo Lite
    try:
        url = "https://lite.duckduckgo.com/lite/"
        res = requests.post(url, data={"q": query}, headers=HEADERS, timeout=12)
        if res.status_code == 200:
            soup = BeautifulSoup(res.text, "html.parser")
            results = []
            for idx, link_el in enumerate(soup.select("a.result-link"), start=1):
                href = link_el.get("href", "")
                dom = extract_domain(href)
                if dom:
                    results.append({"position": idx, "domain": dom, "url": href})
                if len(results) >= max_results:
                    break
            if results:
                return results
    except Exception:
        pass

    # Engine 3: Brave Search Web HTML
    try:
        url = f"https://search.brave.com/search?q={requests.utils.quote(query)}&source=web"
        res = requests.get(url, headers=HEADERS, timeout=12)
        if res.status_code == 200:
            soup = BeautifulSoup(res.text, "html.parser")
            results = []
            pos = 1
            for a in soup.find_all("a", href=True):
                href = a["href"]
                if href.startswith("http"):
                    dom = extract_domain(href)
                    if dom and not any(dom.endswith(nd) for nd in NOISE_DOMAINS):
                        if not any(r["domain"] == dom for r in results):
                            results.append({"position": pos, "domain": dom, "url": href})
                            pos += 1
                if len(results) >= max_results:
                    break
            if results:
                return results
    except Exception:
        pass

    return []


def discover_competitors_via_common_crawl(keywords, target_domain, max_domains=6):
    """Fallback: queries Common Crawl's open CDX API for domains whose URL paths match your top keywords."""
    found = Counter()
    try:
        coll_res = requests.get("https://index.commoncrawl.org/collinfo.json", timeout=10).json()
        cdx_api = coll_res[0]["cdx-api"]
        for kw in keywords[:3]:
            slug = "-".join(re.findall(r"[a-z0-9]+", kw.lower())[:3])
            if len(slug) < 5:
                continue
            q_url = f"{cdx_api}?url=*{slug}*&output=json&limit=30"
            res = requests.get(q_url, timeout=15)
            for line in res.text.strip().splitlines():
                if not line:
                    continue
                rec = json.loads(line)
                dom = extract_domain(rec.get("url", ""))
                if (
                    dom
                    and dom != target_domain
                    and not dom.endswith("." + target_domain)
                    and not any(dom == nd or dom.endswith("." + nd) for nd in NOISE_DOMAINS)
                ):
                    found[dom] += 5
    except Exception as e:
        print(f"[WARN] Common Crawl fallback error: {e}")
    return found


def discover_competitors_and_keywords(target_domain, own_keywords, max_competitors=4):
    competitor_hits = Counter()
    serp_cache = {}

    print(f"[INFO] Searching SERPs for extracted keywords: {own_keywords[:5]}")
    for kw in own_keywords[:5]:
        serp = search_serp_multi_engine(kw, max_results=15)
        print(f"[INFO] SERP results for '{kw}': {len(serp)} domains found")
        serp_cache[kw] = serp
        for item in serp:
            dom = item["domain"]
            if not dom or dom == target_domain or dom.endswith("." + target_domain):
                continue
            if any(dom == nd or dom.endswith("." + nd) for nd in NOISE_DOMAINS):
                continue
            competitor_hits[dom] += (16 - min(item["position"], 15))
        time.sleep(1.0)

    if not competitor_hits:
        print("[INFO] SERP engines returned 0 results (likely IP rate limit). Running Common Crawl fallback...")
        competitor_hits = discover_competitors_via_common_crawl(own_keywords, target_domain)

    top_competitors = [dom for dom, _ in competitor_hits.most_common(max_competitors)]
    print(f"[INFO] Discovered competitors: {top_competitors}")

    own_lower = {k.lower() for k in own_keywords}
    competitor_profiles = []

    for comp_dom in top_competitors:
        comp_base = f"https://{comp_dom}"
        comp_urls, c_res, c_soup = discover_site_pages(comp_base, comp_base, comp_dom, max_pages=4)
        comp_kws, comp_pages, _ = crawl_multipage_site(
            comp_urls, comp_dom, preloaded_first=(c_res, c_soup)
        )
        comp_title = (
            c_soup.title.string.strip()
            if (c_res and not isinstance(c_soup, str) and c_soup.title and c_soup.title.string)
            else comp_dom
        )
        gap_keywords = [k for k in comp_kws if k.lower() not in own_lower]

        competitor_profiles.append({
            "domain": comp_dom,
            "title": comp_title,
            "pages_crawled": len(comp_pages),
            "overlap_score": competitor_hits[comp_dom],
            "extracted_keywords": comp_kws[:8],
            "keyword_gaps": gap_keywords[:6]
        })

    return top_competitors, competitor_profiles, serp_cache


def get_domain_authority(domains):
    if not OPR_API_KEY:
        return [{"domain": d, "score": "Missing OPR_API_KEY", "global_rank": "N/A"} for d in domains]

    url = "https://openpagerank.com/api/v1.0/getPageRank"
    headers = {"API-OPR": OPR_API_KEY}
    params = {f"domains[{i}]": d for i, d in enumerate(domains)}

    try:
        res = requests.get(url, headers=headers, params=params, timeout=15)
        data = res.json().get("response", [])
        return [
            {
                "domain": item.get("domain"),
                "score": item.get("page_rank_decimal", 0),
                "global_rank": item.get("rank", "N/A")
            }
            for item in data
        ]
    except Exception as e:
        return [{"domain": d, "error": str(e)} for d in domains]


def get_crawlgraph_backlinks(domain, limit=10):
    if not CRAWLGRAPH_API_KEY:
        return [{"error": "Missing CRAWLGRAPH_API_KEY in GitHub Secrets"}]

    url = "https://crawlgraph.com/api/v1/backlinks"
    headers = {
        "Authorization": f"Bearer {CRAWLGRAPH_API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {"domain": domain, "limit": limit}

    try:
        res = requests.post(url, headers=headers, json=payload, timeout=20)
        res.raise_for_status()
        data = res.json()
        if isinstance(data, list):
            return data
        return data.get("backlinks") or data.get("data") or data.get("results") or [data]
    except Exception as e:
        return [{"error": f"CrawlGraph API error: {str(e)}"}]


def get_keyword_ideas(seed):
    url = f"https://suggestqueries.google.com/complete/search?client=firefox&q={requests.utils.quote(seed)}"
    try:
        res = requests.get(url, timeout=10)
        return res.json()[1] if res.status_code == 200 else []
    except Exception:
        return []


def audit_page(url, res, soup, domain):
    if not res or isinstance(soup, str):
        return {"url": url, "error": str(soup)}

    title = soup.title.string.strip() if (soup.title and soup.title.string) else "Missing Title"
    meta_desc = soup.find("meta", attrs={"name": "description"})
    desc_content = meta_desc["content"].strip() if (meta_desc and meta_desc.get("content")) else "Missing Meta Description"
    h1_tags = [h1.get_text(" ", strip=True) for h1 in soup.find_all("h1")]
    images_missing_alt = len([img for img in soup.find_all("img") if not img.get("alt")])
    internal_links = set()

    for a in soup.find_all("a", href=True):
        full = urljoin(url, a["href"])
        if extract_domain(full) == domain and full.startswith("http"):
            internal_links.add(full.split("#")[0])

    return {
        "url": url,
        "status": res.status_code,
        "title": title,
        "title_length": len(title),
        "meta_description": desc_content,
        "h1_count": len(h1_tags),
        "images_without_alt": images_missing_alt,
        "internal_links_found": len(internal_links)
    }


def main():
    raw_input = os.environ.get("INPUT_TARGET_URL", "").strip()
    target_url, base_url, target_domain = normalize_url(raw_input)
    print(f"[INFO] Starting Auto-SEO Discovery for: {target_url}")

    site_urls, first_res, first_soup = discover_site_pages(
        target_url, base_url, target_domain, max_pages=MAX_SITE_PAGES
    )
    print(f"[INFO] Discovered {len(site_urls)} site pages: {site_urls}")

    own_keywords, crawled_pages, page_audits = crawl_multipage_site(
        site_urls, target_domain, preloaded_first=(first_res, first_soup)
    )
    print(f"[INFO] Extracted site keywords: {own_keywords}")

    competitor_domains, competitor_profiles, serp_cache = discover_competitors_and_keywords(
        target_domain, own_keywords, max_competitors=4
    )
    all_domains = [target_domain] + competitor_domains

    keyword_reports = []
    for kw in own_keywords:
        serp = serp_cache.get(kw)
        if serp is None:
            serp = search_serp_multi_engine(kw, max_results=15)
            time.sleep(0.8)

        rank = "Not in Top 15"
        for item in serp:
            if target_domain in item["domain"]:
                rank = item["position"]
                break

        keyword_reports.append({
            "keyword": kw,
            "rank": rank,
            "related_ideas": get_keyword_ideas(kw)[:5]
        })

    authority_data = get_domain_authority(all_domains)
    backlinks_map = {d: get_crawlgraph_backlinks(d, limit=10) for d in all_domains}

    report = {
        "last_updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "target_url": target_url,
        "domain": target_domain,
        "crawled_pages": crawled_pages,
        "discovered_competitors": competitor_domains,
        "competitor_profiles": competitor_profiles,
        "authority": authority_data,
        "backlinks_by_domain": backlinks_map,
        "keywords": keyword_reports,
        "audits": page_audits
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print("[INFO] Successfully wrote data.json")


if __name__ == "__main__":
    main()
