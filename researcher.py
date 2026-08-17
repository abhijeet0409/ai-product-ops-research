import os
import json
import re
import time
from urllib.parse import urlparse, urljoin

import requests
from bs4 import BeautifulSoup

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

try:
    from ddgs import DDGS
except Exception:
    DDGS = None


# =========================================================
# CONFIG
# =========================================================

ROOT = "data"

REQUEST_TIMEOUT = int(os.getenv("REQUEST_TIMEOUT", "8"))
SEARCH_TIMEOUT = int(os.getenv("SEARCH_TIMEOUT", "8"))

# Efficient defaults for a 100-app run.
MAX_SEARCH_RESULTS_PER_QUERY = int(os.getenv("MAX_SEARCH_RESULTS", "5"))
MAX_DISCOVERED_URLS = int(os.getenv("MAX_DISCOVERED_URLS", "12"))
MAX_FETCHED_PAGES = int(os.getenv("MAX_FETCHED_PAGES", "5"))

SLEEP_BETWEEN_SEARCHES = float(os.getenv("SLEEP_BETWEEN_SEARCHES", "0.15"))
SLEEP_BETWEEN_APPS = float(os.getenv("SLEEP_BETWEEN_APPS", "0.15"))

SEARCH_BACKENDS = [
    x.strip()
    for x in os.getenv(
        "SEARCH_BACKENDS",
        "bing,duckduckgo"
    ).split(",")
    if x.strip()
]

# LLM_MODE:
#   uncertain = only call OpenAI when deterministic research is weak
#   all       = call OpenAI for every app
#   none      = disable LLM
LLM_MODE = os.getenv("LLM_MODE", "uncertain").lower()

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 "
        "(KHTML, like Gecko) "
        "Chrome/131.0 Safari/537.36 "
        "ComposioResearchAgent/2.0"
    )
}


# =========================================================
# BASIC HELPERS
# =========================================================

def clean(text, limit=9000):
    text = re.sub(r"\s+", " ", text or "").strip()
    return text[:limit]


def normalize_url(url):
    if not url:
        return ""
    url = url.strip()
    if not url.startswith(("http://", "https://")):
        return ""
    return url.rstrip("/")


def official_host(hint):
    hint = (hint or "").strip()
    if not hint:
        return ""

    if not hint.startswith(("http://", "https://")):
        hint = "https://" + hint

    try:
        return urlparse(hint).netloc.lower().split(":")[0]
    except Exception:
        return ""


def root_domain(host):
    host = (host or "").lower().strip()
    parts = host.split(".")
    if len(parts) >= 2:
        return ".".join(parts[-2:])
    return host


def is_official_url(url, domain):
    if not url or not domain:
        return False

    try:
        host = urlparse(url).netloc.lower()
        root = root_domain(domain)
        return (
            host == domain
            or host.endswith("." + domain)
            or host == root
            or host.endswith("." + root)
        )
    except Exception:
        return False


def safe_json_load(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"

    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    os.replace(tmp, path)


# =========================================================
# WEB SEARCH
# =========================================================

def search_web(query, max_results=5, domain=None):
    """
    Fast DDGS search with explicit backends.

    The old implementation used DDGS() with the default backend.
    That was repeatedly hitting Startpage and causing long timeouts.
    We explicitly try Bing first, then DuckDuckGo.
    """

    if DDGS is None:
        print("  DDGS unavailable.")
        return []

    for backend in SEARCH_BACKENDS:
        try:
            with DDGS(timeout=SEARCH_TIMEOUT) as ddgs:
                raw_results = list(
                    ddgs.text(
                        query,
                        max_results=max_results,
                        backend=backend
                    )
                )

            results = []

            for item in raw_results:
                url = normalize_url(item.get("href", ""))
                if not url:
                    continue

                results.append({
                    "title": item.get("title", ""),
                    "url": url,
                    "snippet": clean(item.get("body", ""), 800),
                    "source": f"ddgs:{backend}"
                })

            if domain:
                results.sort(
                    key=lambda x: (
                        not is_official_url(x["url"], domain),
                        x["url"]
                    )
                )

            if results:
                return results

        except Exception as e:
            print(f"  search {backend} failed: {type(e).__name__}")
            continue

    return []


# =========================================================
# SEARCH QUERIES
# =========================================================

def research_queries(app):
    name = app.get("app", "")
    hint = app.get("hint", "")

    # Only two high-value searches instead of the previous 12.
    return [
        (
            f'"{name}" API documentation authentication '
            f'OAuth API key token REST GraphQL {hint}'
        ),
        (
            f'"{name}" developer API access credentials '
            f'free trial enterprise MCP Model Context Protocol'
        )
    ]


# =========================================================
# OFFICIAL FALLBACK URLS
# =========================================================

def official_candidates(app):
    hint = (app.get("hint") or "").strip()
    if not hint:
        return []

    if not hint.startswith(("http://", "https://")):
        base = "https://" + hint
    else:
        base = hint

    parsed = urlparse(base)
    host = parsed.netloc
    if not host:
        return []

    origin = f"{parsed.scheme}://{host}"
    supplied_path = parsed.path.rstrip("/")

    candidates = [base]

    if supplied_path:
        candidates.append(origin + supplied_path)

    common_paths = [
        "/docs",
        "/developers",
        "/developer",
        "/api",
        "/api/docs",
        "/docs/api",
        "/reference",
        "/api-reference",
        "/documentation",
        "/developers/api",
    ]

    for path in common_paths:
        candidates.append(origin + path)

    root = root_domain(host)

    for subdomain in [
        "developer",
        "developers",
        "docs",
        "api"
    ]:
        h = f"https://{subdomain}.{root}"
        candidates.extend([
            h,
            h + "/docs",
            h + "/api",
            h + "/reference"
        ])

    unique = []
    seen = set()

    for url in candidates:
        normalized = normalize_url(url)
        if normalized and normalized not in seen:
            seen.add(normalized)
            unique.append(normalized)

    return unique


# =========================================================
# FETCH PAGE
# =========================================================

def fetch(url):
    try:
        response = requests.get(
            url,
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT,
            allow_redirects=True
        )

        if response.status_code >= 400:
            return None

        content_type = response.headers.get(
            "content-type", ""
        ).lower()

        if (
            "text/html" not in content_type
            and "application/xhtml" not in content_type
        ):
            return None

        soup = BeautifulSoup(response.text, "html.parser")

        for tag in soup([
            "script",
            "style",
            "noscript",
            "svg",
            "iframe",
            "nav",
            "footer",
            "header"
        ]):
            tag.decompose()

        title = clean(
            soup.title.get_text(" ", strip=True)
            if soup.title else "",
            400
        )

        text = clean(
            soup.get_text(" ", strip=True),
            12000
        )

        if len(text) < 80:
            return None

        links = []

        for a in soup.find_all("a", href=True):
            absolute = normalize_url(
                urljoin(response.url, a.get("href", ""))
            )

            if not absolute:
                continue

            links.append({
                "text": clean(
                    a.get_text(" ", strip=True),
                    160
                ),
                "url": absolute
            })

            if len(links) >= 60:
                break

        return {
            "url": normalize_url(response.url),
            "title": title,
            "text": text,
            "links": links
        }

    except Exception:
        return None


# =========================================================
# PAGE RELEVANCE
# =========================================================

def score_page(page, app, query_type="general"):
    text = (
        page.get("title", "")
        + " "
        + page.get("text", "")
    ).lower()

    score = 0

    for term in [
        "api",
        "developer",
        "documentation",
        "reference",
        "authentication",
        "authorization",
        "oauth",
        "endpoint"
    ]:
        if term in text:
            score += 2

    if query_type == "auth":
        for term in [
            "oauth",
            "authentication",
            "authorization",
            "api key",
            "access token",
            "bearer"
        ]:
            if term in text:
                score += 4

    elif query_type == "api":
        for term in [
            "rest api",
            "graphql",
            "api reference",
            "endpoint",
            "webhook"
        ]:
            if term in text:
                score += 4

    elif query_type == "access":
        for term in [
            "free trial",
            "free plan",
            "developer account",
            "create an app",
            "api credentials",
            "contact sales",
            "enterprise"
        ]:
            if term in text:
                score += 4

    elif query_type == "mcp":
        for term in [
            "model context protocol",
            "mcp server",
            "mcp integration",
            "mcp connector"
        ]:
            if term in text:
                score += 6

    return score


# =========================================================
# EVIDENCE COLLECTION
# =========================================================

def evidence(app):
    domain = official_host(app.get("hint", ""))
    queries = research_queries(app)

    discovered = []
    seen = set()

    for query_index, query in enumerate(queries):
        results = search_web(
            query,
            MAX_SEARCH_RESULTS_PER_QUERY,
            domain
        )

        query_type = "auth" if query_index == 0 else "access"

        for item in results:
            url = normalize_url(item.get("url", ""))
            if not url or url in seen:
                continue

            seen.add(url)

            discovered.append({
                "title": item.get("title", ""),
                "url": url,
                "snippet": item.get("snippet", ""),
                "source": item.get("source", "ddgs"),
                "query_type": query_type,
                "official": is_official_url(url, domain)
            })

        time.sleep(SLEEP_BETWEEN_SEARCHES)

        if len(discovered) >= MAX_DISCOVERED_URLS:
            break

    # Official fallback is important when search engines fail.
    for url in official_candidates(app):
        if len(discovered) >= MAX_DISCOVERED_URLS:
            break

        if url in seen:
            continue

        seen.add(url)

        discovered.append({
            "title": "",
            "url": url,
            "snippet": "",
            "source": "official-fallback",
            "query_type": "general",
            "official": True
        })

    # Official pages first, then relevance.
    for item in discovered:
        item["_score"] = (
            100 if item["official"] else 0
        )

        if item["query_type"] == "auth":
            item["_score"] += 20
        elif item["query_type"] == "access":
            item["_score"] += 15

    discovered.sort(
        key=lambda x: x["_score"],
        reverse=True
    )

    fetched = []
    fetched_urls = set()

    # Fetch only a small number of pages.
    for item in discovered:
        if len(fetched) >= MAX_FETCHED_PAGES:
            break

        url = item["url"]
        if url in fetched_urls:
            continue

        page = fetch(url)

        if not page:
            continue

        fetched_urls.add(url)

        page["source"] = item.get("source", "")
        page["query_type"] = item.get("query_type", "")
        page["snippet"] = item.get("snippet", "")
        page["official"] = is_official_url(
            page["url"],
            domain
        )
        page["relevance_score"] = score_page(
            page,
            app,
            item.get("query_type", "")
        )

        fetched.append(page)

    # If official pages expose direct docs/API links, fetch a few.
    additional = []

    for page in fetched[:2]:
        for link in page.get("links", []):
            text = link.get("text", "").lower()
            url = link.get("url", "")

            if (
                url
                and is_official_url(url, domain)
                and url not in fetched_urls
                and any(
                    k in text
                    for k in [
                        "api",
                        "developer",
                        "documentation",
                        "authentication",
                        "reference",
                        "mcp"
                    ]
                )
            ):
                additional.append(url)

    for url in additional[:2]:
        if len(fetched) >= MAX_FETCHED_PAGES:
            break

        page = fetch(url)
        if not page or page["url"] in fetched_urls:
            continue

        fetched_urls.add(page["url"])

        page["source"] = "official-link-discovery"
        page["query_type"] = "general"
        page["snippet"] = ""
        page["official"] = True
        page["relevance_score"] = score_page(
            page,
            app,
            "general"
        )

        fetched.append(page)

    fetched.sort(
        key=lambda p: (
            p.get("official", False),
            p.get("relevance_score", 0)
        ),
        reverse=True
    )

    return fetched


# =========================================================
# TEXT EVIDENCE
# =========================================================

def contains_any(text, terms):
    text = (text or "").lower()
    return any(
        term.lower() in text
        for term in terms
    )


def extract_excerpt(text, terms, window=500):
    lower = text.lower()
    positions = []

    for term in terms:
        pos = lower.find(term.lower())
        if pos >= 0:
            positions.append(pos)

    if not positions:
        return clean(text, window)

    position = min(positions)
    start = max(0, position - window // 2)
    end = min(len(text), position + window)

    return clean(text[start:end], window)


def evidence_for_terms(pages, terms, limit=3):
    matches = []

    for page in pages:
        combined = (
            page.get("title", "")
            + " "
            + page.get("text", "")
        )

        if contains_any(combined, terms):
            matches.append({
                "url": page.get("url", ""),
                "title": page.get("title", ""),
                "excerpt": extract_excerpt(
                    combined,
                    terms
                ),
                "official": page.get(
                    "official",
                    False
                )
            })

    return matches[:limit]


# =========================================================
# BACKWARDS-COMPATIBLE CLASSIFIER
# verifier.py imports this function.
# =========================================================

def classify(text):
    text = (text or "").lower()

    auth = []

    if re.search(r"\boauth\s*2(?:\.0)?\b|\boauth\b", text):
        auth.append("OAuth2")

    if re.search(r"\bapi[\s_-]?key\b|\bapikey\b", text):
        auth.append("API key")

    if re.search(r"\bbasic\s+auth(?:entication)?\b", text):
        auth.append("Basic")

    if re.search(
        r"\bbearer\s+token\b|\baccess\s+token\b|"
        r"\bpersonal\s+access\s+token\b|\bpat\b",
        text
    ):
        auth.append("token")

    if re.search(
        r"\bjwt\b|\bjson\s+web\s+token\b",
        text
    ):
        auth.append("JWT")

    if not auth:
        auth = ["Unknown"]

    api = []

    if re.search(
        r"\brest(?:ful)?\s+api\b|"
        r"\bhttp\s+api\b|"
        r"\brest\s+endpoints?\b",
        text
    ):
        api.append("REST")

    if re.search(r"\bgraphql\b", text):
        api.append("GraphQL")

    if re.search(r"\bsoap\b", text):
        api.append("SOAP")

    if re.search(r"\bgrpc\b", text):
        api.append("gRPC")

    if not api:
        api = ["Unknown"]

    self_terms = [
        "free trial",
        "free plan",
        "developer account",
        "developer portal",
        "developer console",
        "create an app",
        "create application",
        "api credentials",
        "create api key",
        "generate api key",
        "sign up",
        "register an application",
        "self serve",
        "self-serve",
        "sandbox"
    ]

    gated_terms = [
        "contact sales",
        "contact our sales",
        "enterprise only",
        "enterprise plan required",
        "partner only",
        "partner program",
        "partnership required",
        "request access",
        "approval required",
        "admin approval",
        "invite only",
        "private beta",
        "waitlist",
        "paid plan required"
    ]

    self_score = sum(
        text.count(term)
        for term in self_terms
    )
    gated_score = sum(
        text.count(term)
        for term in gated_terms
    )

    if gated_score > self_score and gated_score:
        access = "Gated"
    elif self_score > gated_score and self_score:
        access = "Self-serve"
    elif self_score and gated_score:
        access = "Mixed / plan-dependent"
    else:
        access = "Unknown"

    mcp = bool(re.search(
        r"\bmodel\s+context\s+protocol\b|"
        r"\bmcp\s+server\b|"
        r"\bmcp\s+integration\b|"
        r"\bmcp\s+connector\b|"
        r"\bmcp\s+tools?\b",
        text
    ))

    return {
        "auth_method": ", ".join(dict.fromkeys(auth)),
        "api_surface": ", ".join(dict.fromkeys(api)),
        "access": access,
        "mcp": mcp
    }


# =========================================================
# FIELD CLASSIFIERS
# =========================================================

def classify_auth(pages):
    auth_terms = {
        "OAuth2": [
            "oauth 2.0",
            "oauth2",
            "oauth",
            "authorization code",
            "client credentials"
        ],
        "API key": [
            "api key",
            "apikey",
            "api-key"
        ],
        "Basic": [
            "basic authentication",
            "basic auth"
        ],
        "token": [
            "bearer token",
            "access token",
            "personal access token",
            "pat"
        ],
        "JWT": [
            "jwt",
            "json web token"
        ]
    }

    scores = {}
    evidence = {}

    for method, terms in auth_terms.items():
        matches = evidence_for_terms(pages, terms)

        score = 0
        for match in matches:
            score += 1
            if match["official"]:
                score += 2

        if score:
            scores[method] = score
            evidence[method] = matches

    if not scores:
        return {
            "value": "Unknown",
            "confidence": 0,
            "evidence": []
        }

    ordered = sorted(
        scores.items(),
        key=lambda x: x[1],
        reverse=True
    )

    selected = [
        method
        for method, score in ordered
        if score >= max(
            1,
            ordered[0][1] - 2
        )
    ]

    total = sum(scores.values())
    confidence = min(
        1.0,
        ordered[0][1] / max(4, total) + 0.25
    )

    flat = []
    for method in selected:
        flat.extend(evidence.get(method, []))

    return {
        "value": ", ".join(selected),
        "confidence": round(confidence, 2),
        "evidence": flat[:5]
    }


def classify_api(pages):
    api_terms = {
        "REST": [
            "rest api",
            "restful api",
            "rest api reference",
            "http api",
            "api endpoint",
            "rest endpoints"
        ],
        "GraphQL": [
            "graphql",
            "graphql api"
        ],
        "SOAP": [
            "soap api",
            "soap web service",
            "soap"
        ],
        "gRPC": [
            "grpc",
            "g rpc"
        ]
    }

    scores = {}
    evidence = {}

    for api_type, terms in api_terms.items():
        matches = evidence_for_terms(pages, terms)

        score = 0
        for match in matches:
            score += 1
            if match["official"]:
                score += 2

        if score:
            scores[api_type] = score
            evidence[api_type] = matches

    if not scores:
        return {
            "value": "Unknown",
            "confidence": 0,
            "evidence": []
        }

    ordered = sorted(
        scores.items(),
        key=lambda x: x[1],
        reverse=True
    )

    selected = [
        api_type
        for api_type, score in ordered
        if score >= max(
            1,
            ordered[0][1] - 2
        )
    ]

    confidence = min(
        1.0,
        ordered[0][1] / 6 + 0.25
    )

    flat = []
    for api_type in selected:
        flat.extend(evidence.get(api_type, []))

    return {
        "value": ", ".join(selected),
        "confidence": round(confidence, 2),
        "evidence": flat[:5]
    }


def classify_access(pages):
    self_terms = [
        "free trial",
        "free plan",
        "developer account",
        "create an app",
        "create application",
        "developer portal",
        "api credentials",
        "api key",
        "sign up",
        "register an application",
        "self serve",
        "self-serve",
        "developer console",
        "sandbox"
    ]

    gated_terms = [
        "contact sales",
        "contact our sales",
        "enterprise only",
        "enterprise plan",
        "partner only",
        "partner program",
        "partnership required",
        "request access",
        "approval required",
        "admin approval",
        "invite only",
        "private beta",
        "waitlist",
        "paid plan required"
    ]

    self_matches = evidence_for_terms(
        pages,
        self_terms
    )
    gated_matches = evidence_for_terms(
        pages,
        gated_terms
    )

    self_score = sum(
        1 + (2 if m["official"] else 0)
        for m in self_matches
    )
    gated_score = sum(
        1 + (2 if m["official"] else 0)
        for m in gated_matches
    )

    if gated_score == 0 and self_score > 0:
        value = "Self-serve"
    elif gated_score > 0 and self_score == 0:
        value = "Gated"
    elif self_score > gated_score and self_score >= 3:
        value = "Self-serve"
    elif gated_score > self_score and gated_score >= 3:
        value = "Gated"
    elif self_score and gated_score:
        value = "Mixed / plan-dependent"
    else:
        value = "Unknown"

    confidence = min(
        1.0,
        max(self_score, gated_score) / 7
    )

    return {
        "value": value,
        "confidence": round(confidence, 2),
        "evidence": (
            self_matches[:3]
            + gated_matches[:3]
        )
    }


def classify_mcp(pages):
    terms = [
        "model context protocol",
        "mcp server",
        "mcp integration",
        "mcp connector",
        "mcp tool",
        "mcp tools"
    ]

    matches = evidence_for_terms(
        pages,
        terms
    )

    if not matches:
        return {
            "value": False,
            "confidence": 0.85,
            "evidence": []
        }

    official = [
        m for m in matches
        if m["official"]
    ]

    return {
        "value": True,
        "confidence": (
            0.95 if official else 0.75
        ),
        "evidence": matches[:5]
    }


# =========================================================
# BUILDABILITY
# =========================================================

def determine_buildability(auth, access, api):
    auth_value = auth["value"]
    access_value = access["value"]
    api_value = api["value"]

    if api_value == "Unknown":
        return (
            "Needs deeper research",
            "Public API surface unclear"
        )

    if access_value == "Gated":
        return (
            "Buildable with access constraint",
            "Developer credentials or plan/access approval may be required"
        )

    if access_value == "Mixed / plan-dependent":
        return (
            "Buildable with access constraint",
            "Access depends on plan, product tier, or account configuration"
        )

    if auth_value == "Unknown":
        return (
            "Buildable with auth uncertainty",
            "API exists but authentication mechanism needs confirmation"
        )

    return (
        "Likely buildable",
        "No major public API blocker detected in the automated pass"
    )


# =========================================================
# CATEGORY DESCRIPTION
# =========================================================

def category_description(app):
    category = app.get("category", "software")
    name = app.get("app", "Unknown")

    descriptions = {
        "CRM and Sales":
            "CRM and sales platform for managing customer relationships, leads, and sales workflows.",
        "Support and Helpdesk":
            "Customer support and helpdesk platform for managing conversations, tickets, and service workflows.",
        "Communications and Messaging":
            "Communication and messaging platform for sending, receiving, or managing messages and calls.",
        "Marketing, Ads, Email and Social":
            "Marketing, advertising, email, or social platform for audience engagement and campaign workflows.",
        "Ecommerce":
            "Ecommerce platform for managing online stores, products, orders, and commerce workflows.",
        "Data, SEO and Scraping":
            "Data, SEO, web research, or scraping platform for collecting and analyzing web or business data.",
        "Developer, Infra and Data platforms":
            "Developer infrastructure or data platform providing APIs, cloud services, databases, or observability.",
        "Productivity and Project Management":
            "Productivity and project-management platform for organizing work, documents, tasks, or collaboration.",
        "Finance and Fintech":
            "Financial or fintech platform for payments, accounting, banking, research, or financial workflows.",
        "AI, Research and Media-native":
            "AI, research, content, meeting, or media-native platform with agent-relevant workflows."
    }

    return descriptions.get(
        category,
        f"{name} is a {str(category).lower()} product/platform."
    )


# =========================================================
# RESULT BUILDER
# =========================================================

def build_result(app, pages):
    auth = classify_auth(pages)
    api = classify_api(pages)
    access = classify_access(pages)
    mcp = classify_mcp(pages)

    buildability, blocker = determine_buildability(
        auth,
        access,
        api
    )

    evidence_urls = []
    for page in pages:
        url = page.get("url", "")
        if url and url not in evidence_urls:
            evidence_urls.append(url)

    confidences = [
        auth["confidence"],
        api["confidence"],
        access["confidence"],
        mcp["confidence"]
    ]

    overall = sum(confidences) / len(confidences)

    review_reasons = []

    if auth["confidence"] < 0.65:
        review_reasons.append("authentication")

    if api["confidence"] < 0.65:
        review_reasons.append("API surface")

    if access["confidence"] < 0.65:
        review_reasons.append("access model")

    if mcp["confidence"] < 0.65:
        review_reasons.append("MCP availability")

    if len(pages) < 2:
        review_reasons.append("limited evidence")

    return {
        "id": app.get("id"),
        "app": app.get("app", "Unknown"),
        "category": app.get("category", "Unknown"),
        "hint": app.get("hint", ""),

        "what_it_does": category_description(app),

        "auth_method": auth["value"],
        "access": access["value"],
        "api_surface": api["value"],
        "mcp": mcp["value"],

        "buildability": buildability,
        "main_blocker": blocker,

        "confidence": {
            "overall": round(overall, 2),
            "authentication": auth["confidence"],
            "access": access["confidence"],
            "api_surface": api["confidence"],
            "mcp": mcp["confidence"]
        },

        "needs_human_review": bool(review_reasons),
        "human_review_reasons": review_reasons,

        "claim_evidence": {
            "auth": auth["evidence"],
            "access": access["evidence"],
            "api_surface": api["evidence"],
            "mcp": mcp["evidence"]
        },

        "evidence_urls": evidence_urls[:10],

        "evidence_excerpt": clean(
            " ".join(
                page.get("text", "")
                for page in pages[:4]
            ),
            3000
        ),

        "evidence_pages": [
            {
                "url": page.get("url", ""),
                "title": page.get("title", ""),
                "source": page.get("source", ""),
                "query_type": page.get("query_type", ""),
                "official": page.get("official", False),
                "relevance_score": page.get(
                    "relevance_score",
                    0
                )
            }
            for page in pages[:10]
        ],

        "evidence_count": len(evidence_urls),
        "research_status": "automated-evidence-first-pass"
    }


# =========================================================
# OPTIONAL OPENAI ENRICHMENT
# =========================================================

def build_llm_prompt(result):
    evidence = []

    for page in result.get("evidence_pages", []):
        evidence.append(
            json.dumps(
                page,
                ensure_ascii=False
            )
        )

    return f"""
You are a conservative Product Operations researcher.

APP: {result["app"]}
CATEGORY: {result["category"]}

Use ONLY the supplied evidence.
Do not invent facts, URLs, pricing, API methods, authentication,
access requirements, or MCP availability.

Important:
- A product free trial does NOT mean its API is free.
- A generic MCP mention does NOT prove an MCP server exists.
- Distinguish product access from developer API access.
- If evidence is insufficient, keep the existing value or use Unknown.
- Prefer official evidence.
- Return JSON only.

CURRENT RESULT:
{json.dumps({
    "what_it_does": result["what_it_does"],
    "auth_method": result["auth_method"],
    "access": result["access"],
    "api_surface": result["api_surface"],
    "mcp": result["mcp"],
    "buildability": result["buildability"],
    "main_blocker": result["main_blocker"],
    "confidence": result["confidence"]
}, indent=2)}

EVIDENCE:
{json.dumps(result.get("claim_evidence", {}), indent=2, ensure_ascii=False)}

Return exactly:
{{
  "what_it_does": "...",
  "auth_method": "...",
  "access": "...",
  "api_surface": "...",
  "mcp": false,
  "buildability": "...",
  "main_blocker": "...",
  "confidence": 0.0,
  "needs_human_review": true,
  "human_review_reasons": []
}}
"""


def llm_enrich(result):
    provider = os.getenv(
        "AI_PROVIDER",
        "none"
    ).lower()

    if provider == "none" or LLM_MODE == "none":
        return None

    # Efficient mode: only spend an API call on weak records.
    if (
        LLM_MODE == "uncertain"
        and result.get("confidence", {}).get(
            "overall",
            0
        ) >= 0.78
    ):
        return None

    key = os.getenv("OPENAI_API_KEY", "")
    model = os.getenv(
        "OPENAI_MODEL",
        "gpt-4o-mini"
    )

    if not key:
        return None

    prompt = build_llm_prompt(result)

    try:
        response = requests.post(
            "https://api.openai.com/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json"
            },
            json={
                "model": model,
                "temperature": 0,
                "response_format": {
                    "type": "json_object"
                },
                "messages": [
                    {
                        "role": "system",
                        "content": "Return strict JSON only."
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ]
            },
            timeout=25
        )

        if response.status_code != 200:
            print(
                f"  OpenAI skipped: HTTP {response.status_code}"
            )
            return None

        content = (
            response.json()
            ["choices"][0]
            ["message"]
            ["content"]
        )

        return json.loads(content)

    except Exception as e:
        print(
            f"  OpenAI enrichment failed: "
            f"{type(e).__name__}"
        )
        return None


def apply_llm_result(result, enriched):
    if not enriched:
        return result

    allowed_fields = [
        "what_it_does",
        "auth_method",
        "access",
        "api_surface",
        "mcp",
        "buildability",
        "main_blocker"
    ]

    for field in allowed_fields:
        if field not in enriched:
            continue

        value = enriched[field]

        if value in (None, "", []):
            continue

        result[field] = value

    if "confidence" in enriched:
        try:
            result["confidence"]["llm"] = float(
                enriched["confidence"]
            )
        except Exception:
            pass

    if "needs_human_review" in enriched:
        result["needs_human_review"] = bool(
            enriched["needs_human_review"]
        )

    if isinstance(
        enriched.get("human_review_reasons"),
        list
    ):
        result["human_review_reasons"] = (
            enriched["human_review_reasons"]
        )

    result["research_status"] = (
        "automated-evidence-first-pass+llm"
    )

    return result


# =========================================================
# FAILED RECORD
# =========================================================

def failed_record(app, index, error="research pipeline error"):
    return {
        "id": app.get("id", index),
        "app": app.get("app", "Unknown"),
        "category": app.get("category", "Unknown"),
        "hint": app.get("hint", ""),
        "what_it_does": category_description(app),

        "auth_method": "Unknown",
        "access": "Unknown",
        "api_surface": "Unknown",
        "mcp": False,

        "buildability": "Needs deeper research",
        "main_blocker": "Automated research failed",

        "confidence": {
            "overall": 0
        },

        "needs_human_review": True,
        "human_review_reasons": [error],

        "claim_evidence": {},
        "evidence_urls": [],
        "evidence_excerpt": "",
        "evidence_pages": [],
        "evidence_count": 0,

        "research_status": "failed"
    }


# =========================================================
# MAIN RESEARCH PIPELINE
# =========================================================

def run_research(limit=100):
    os.makedirs(ROOT, exist_ok=True)

    apps = safe_json_load(
        "apps.json",
        []
    )

    if not apps:
        raise RuntimeError(
            "Could not load apps.json"
        )

    apps = apps[:limit]

    output_path = os.path.join(
        ROOT,
        "research_results.json"
    )

    print()
    print("=" * 70)
    print("AI PRODUCT OPS RESEARCH AGENT")
    print("=" * 70)
    print(f"Apps to research: {len(apps)}")
    print(
        "AI provider:",
        os.getenv("AI_PROVIDER", "none")
    )
    print(
        "LLM mode:",
        LLM_MODE
    )
    print(
        "Search backends:",
        ", ".join(SEARCH_BACKENDS)
    )
    print("=" * 70)

    results = []

    for index, app in enumerate(apps, 1):
        name = app.get("app", "Unknown")

        print()
        print("-" * 70)
        print(
            f"[{index}/{len(apps)}] {name}"
        )
        print(
            f"Official hint: {app.get('hint', '')}"
        )
        print("-" * 70)

        try:
            pages = evidence(app)

            print(
                f"Evidence pages: {len(pages)}"
            )

            result = build_result(
                app,
                pages
            )

            # LLM only when useful.
            enriched = llm_enrich(result)
            result = apply_llm_result(
                result,
                enriched
            )

            print(
                f"Auth: {result['auth_method']}"
            )
            print(
                f"Access: {result['access']}"
            )
            print(
                f"API: {result['api_surface']}"
            )
            print(
                f"MCP: {result['mcp']}"
            )
            print(
                f"Buildability: {result['buildability']}"
            )
            print(
                f"Confidence: "
                f"{result['confidence'].get('overall', 0)}"
            )

            results.append(result)

        except Exception as e:
            print(
                f"ERROR: {type(e).__name__}: {e}"
            )

            results.append(
                failed_record(
                    app,
                    index,
                    "research pipeline error"
                )
            )

        # Save after EVERY app.
        save_json(
            output_path,
            results
        )

        print("Saved.")

        if SLEEP_BETWEEN_APPS > 0:
            time.sleep(SLEEP_BETWEEN_APPS)

    successful = [
        r for r in results
        if r.get("research_status") != "failed"
    ]

    human_review = [
        r for r in results
        if r.get("needs_human_review", False)
    ]

    print()
    print("=" * 70)
    print("RESEARCH COMPLETE")
    print("=" * 70)
    print(
        f"Total apps: {len(results)}"
    )
    print(
        f"Successful: {len(successful)}"
    )
    print(
        f"Needs human review: {len(human_review)}"
    )
    print(
        f"Results saved to: {output_path}"
    )
    print("=" * 70)

    return results


if __name__ == "__main__":
    run_research(limit=100)