
import base64
import html
import logging
import os
import random
import re
import time

import requests

UTM = "?utm_source=marketpulsenews&utm_medium=referral"

UNSPLASH_URL = "https://api.unsplash.com/search/photos"

# ---------------------------------------------------------
# IMAGE ENGINE SETTINGS
# ---------------------------------------------------------

MAX_QUERIES_PER_STORY = 3
MAX_API_REQUESTS_PER_RUN = 25
REQUEST_TIMEOUT = (5, 15)
MAX_RETRIES = 2

REQUESTS_MADE = 0
API_DISABLED = False

SESSION = requests.Session()

SESSION.headers.update({
    "Accept-Version": "v1",
})

# ---------------------------------------------------------
# CATEGORY IMAGE SEARCH QUERIES
# ---------------------------------------------------------

CATEGORY_CONFIG = {
    "crypto": {
        "label": "BITCOIN & CRYPTO",
        "query": "bitcoin cryptocurrency blockchain digital assets",
        "color": "#F7931A",
        "accent": "#F7C65C",
    },

    "forex": {
        "label": "FOREX",
        "query": "foreign exchange currency trading financial market",
        "color": "#28C99A",
        "accent": "#74E7C4",
    },

    "commodities": {
        "label": "GOLD & COMMODITIES",
        "query": "gold silver crude oil commodities market",
        "color": "#D5A84B",
        "accent": "#F4D789",
    },

    "technology": {
        "label": "TECHNOLOGY",
        "query": "technology innovation semiconductor computers",
        "color": "#63A9FF",
        "accent": "#A7D1FF",
    },

    "markets": {
        "label": "STOCK MARKETS",
        "query": "international stock exchange global financial markets",
        "color": "#5D91FF",
        "accent": "#A8C5FF",
    },

    "economy": {
        "label": "GLOBAL ECONOMY",
        "query": "global economy economic data financial district",
        "color": "#A78BFA",
        "accent": "#D0BFFF",
    },

    "energy": {
        "label": "ENERGY",
        "query": "energy electricity renewable power infrastructure",
        "color": "#49C6D8",
        "accent": "#9AEAF3",
    },

    "business": {
        "label": "GLOBAL BUSINESS",
        "query": "international business corporate office",
        "color": "#4DA7A0",
        "accent": "#A0DED8",
    },

    "finance": {
        "label": "FINANCIAL SERVICES",
        "query": "global banking financial services investment",
        "color": "#7AA5CE",
        "accent": "#BDD8F3",
    },
}

DEFAULT_CONFIG = {
    "label": "GLOBAL FINANCIAL NEWS",
    "query": "international financial markets business",
    "color": "#6C9EFF",
    "accent": "#B8CEFF",
}

# ---------------------------------------------------------
# CATEGORY DETECTION
# ---------------------------------------------------------

def get_category_config(story):
    """
    Detect the relevant image category for a story.
    """

    category = str(
        story.get("category", "")
    ).lower()

    headline = str(
        story.get("headline", "")
    ).lower()

    combined = category + " " + headline

    if any(word in combined for word in [
        "crypto",
        "bitcoin",
        "ethereum",
        "blockchain",
        "digital asset",
    ]):
        return CATEGORY_CONFIG["crypto"]

    if any(word in combined for word in [
        "forex",
        "currency",
        "currencies",
        "exchange rate",
        "dollar",
        "euro",
        "yen",
    ]):
        return CATEGORY_CONFIG["forex"]

    if any(word in combined for word in [
        "commodity",
        "commodities",
        "gold",
        "silver",
        "crude oil",
        "oil price",
        "natural gas",
    ]):
        return CATEGORY_CONFIG["commodities"]

    if any(word in combined for word in [
        "energy",
        "electricity",
        "renewable",
        "solar",
        "power",
    ]):
        return CATEGORY_CONFIG["energy"]

    if any(word in combined for word in [
        "technology",
        "tech",
        "artificial intelligence",
        " ai ",
        "semiconductor",
        "chip",
        "software",
    ]):
        return CATEGORY_CONFIG["technology"]

    if any(word in combined for word in [
        "economy",
        "economic",
        "inflation",
        "interest rate",
        "federal reserve",
        "fed ",
        "gdp",
        "employment",
        "jobs report",
    ]):
        return CATEGORY_CONFIG["economy"]

    if any(word in combined for word in [
        "bank",
        "banking",
        "finance",
        "investment",
        "financial",
    ]):
        return CATEGORY_CONFIG["finance"]

    if any(word in combined for word in [
        "business",
        "company",
        "companies",
        "corporate",
        "merger",
        "acquisition",
    ]):
        return CATEGORY_CONFIG["business"]

    if any(word in combined for word in [
        "stock",
        "stocks",
        "market",
        "markets",
        "equity",
        "nasdaq",
        "nyse",
        "dow",
        "s&p",
    ]):
        return CATEGORY_CONFIG["markets"]

    return DEFAULT_CONFIG


# ---------------------------------------------------------
# KEYWORD NORMALIZATION
# ---------------------------------------------------------

def normalize_keywords(value):
    """
    Normalize strings, lists and tuples into image search keywords.
    """

    if isinstance(value, (list, tuple, set)):
        parts = [
            str(item).strip()
            for item in value
            if item
        ]

        text = " ".join(parts)

    elif isinstance(value, str):
        text = value

    else:
        text = ""

    text = re.sub(
        r"[^a-zA-Z0-9 ]",
        " ",
        text,
    )

    text = re.sub(
        r"\s+",
        " ",
        text,
    ).strip()

    return text[:150]


# ---------------------------------------------------------
# IMAGE FILTERING
# ---------------------------------------------------------

def is_flag_photo(photo):
    """
    Avoid photos mainly featuring flags.
    """

    metadata = " ".join([
        photo.get("alt_description") or "",
        photo.get("description") or "",
        photo.get("slug") or "",
    ]).lower()

    flag_terms = [
        "flag",
        "flags",
        "stars and stripes",
        "national flag",
        "american flag",
        "united states flag",
        "usa flag",
        "flag of america",
    ]

    return any(
        term in metadata
        for term in flag_terms
    )


def is_valid_image_url(url):
    """
    Basic validation for image URLs.
    """

    if not isinstance(url, str):
        return False

    url = url.strip()

    if not url:
        return False

    if url.startswith("https://"):
        return True

    # SVG fallback images are Base64 encoded data URIs.
    if url.startswith("data:image/svg+xml;base64,"):
        return True

    return False


# ---------------------------------------------------------
# SEARCH QUERY GENERATOR
# ---------------------------------------------------------

def build_queries(story):
    """
    Create multiple relevant queries for each news story.
    """

    headline = str(
        story.get("headline", "")
    )

    config = get_category_config(story)

    keywords = normalize_keywords(
        story.get("image_keywords", "")
    )

    clean_headline = re.sub(
        r"[^a-zA-Z0-9 ]",
        " ",
        headline,
    )

    words = [
        word
        for word in clean_headline.split()
        if len(word) > 3
    ]

    headline_query = " ".join(
        words[:6]
    )

    queries = []

    if keywords:
        queries.append(keywords)

    if headline_query:
        queries.append(headline_query)

    queries.append(config["query"])

    cleaned = []
    seen = set()

    for query in queries:

        query = normalize_keywords(query)

        if not query:
            continue

        key = query.lower()

        if key in seen:
            continue

        seen.add(key)
        cleaned.append(query)

    return cleaned[:MAX_QUERIES_PER_STORY]


# ---------------------------------------------------------
# LOCAL SVG FALLBACK IMAGE GENERATOR
# ---------------------------------------------------------

def generate_fallback_image(story):
    """
    Generate a category-themed SVG fallback image.

    No external API or downloaded file is required.
    """

    config = get_category_config(story)

    label = html.escape(
        config["label"]
    )

    color = config["color"]
    accent = config["accent"]

    headline = str(
        story.get("headline", "")
    ).strip()

    headline = re.sub(
        r"\s+",
        " ",
        headline,
    )

    headline = headline[:85]

    headline = html.escape(headline)

    # Break headline into short SVG text lines.
    words = headline.split()

    lines = []
    current = ""

    for word in words:

        candidate = (
            current + " " + word
        ).strip()

        if len(candidate) > 25 and current:
            lines.append(current)
            current = word
        else:
            current = candidate

    if current:
        lines.append(current)

    lines = lines[:3]

    headline_svg = ""

    for index, line in enumerate(lines):

        headline_svg += (
            f'<text x="60" y="{210 + index * 43}" '
            f'font-size="29" font-weight="700" '
            f'fill="#F4F7FC">{line}</text>'
        )

    svg = f"""
    <svg xmlns="http://www.w3.org/2000/svg"
         width="1200"
         height="675"
         viewBox="0 0 1200 675">

      <defs>
        <linearGradient id="bg"
          x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#101A2B"/>
          <stop offset="100%" stop-color="#07111F"/>
        </linearGradient>

        <linearGradient id="accent"
          x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="{color}"/>
          <stop offset="100%" stop-color="{accent}"/>
        </linearGradient>

        <pattern id="grid"
          width="55" height="55"
          patternUnits="userSpaceOnUse">
          <path d="M 55 0 L 0 0 0 55"
            fill="none"
            stroke="#FFFFFF"
            stroke-opacity=".045"
            stroke-width="1"/>
        </pattern>
      </defs>

      <rect width="1200" height="675"
        fill="url(#bg)"/>

      <rect width="1200" height="675"
        fill="url(#grid)"/>

      <circle cx="1000" cy="160" r="260"
        fill="{color}"
        opacity=".08"/>

      <circle cx="1050" cy="120" r="175"
        fill="none"
        stroke="{color}"
        stroke-opacity=".2"
        stroke-width="2"/>

      <circle cx="1050" cy="120" r="125"
        fill="none"
        stroke="{accent}"
        stroke-opacity=".18"
        stroke-width="2"/>

      <path d="M680 510
               L780 430
               L860 465
               L960 340
               L1050 390
               L1160 230"
        fill="none"
        stroke="url(#accent)"
        stroke-width="5"
        stroke-linecap="round"
        stroke-linejoin="round"
        opacity=".75"/>

      <rect x="60" y="60"
        width="9" height="40"
        rx="4"
        fill="url(#accent)"/>

      <text x="88" y="88"
        font-family="Arial, Helvetica, sans-serif"
        font-size="22"
        font-weight="700"
        letter-spacing="3"
        fill="{accent}">
        MARKETPULSE NEWS
      </text>

      <text x="60" y="165"
        font-family="Arial, Helvetica, sans-serif"
        font-size="17"
        font-weight="600"
        letter-spacing="3"
        fill="#8FA6C3">
        {label}
      </text>

      {headline_svg}

      <rect x="60" y="340"
        width="105" height="4"
        rx="2"
        fill="url(#accent)"/>

      <text x="60" y="580"
        font-family="Arial, Helvetica, sans-serif"
        font-size="18"
        letter-spacing="2"
        fill="#8294AC">
        GLOBAL FINANCIAL MARKETS
      </text>

      <text x="1140" y="580"
        text-anchor="end"
        font-family="Arial, Helvetica, sans-serif"
        font-size="17"
        fill="#8294AC">
        MARKETPULSE
      </text>

    </svg>
    """

    encoded = base64.b64encode(
        svg.encode("utf-8")
    ).decode("ascii")

    return (
        "data:image/svg+xml;base64,"
        + encoded
    )


def get_fallback_image(story):
    """
    Return a generated fallback image.
    """

    config = get_category_config(story)

    return {
        "url": generate_fallback_image(story),
        "credit": "MarketPulse News generated category illustration",
        "credit_html": "",
        "fallback": True,
    }


# ---------------------------------------------------------
# UNSPLASH API SEARCH
# ---------------------------------------------------------

def search_unsplash(query, used_urls):
    """
    Search Unsplash for a relevant, unique photo.

    Returns image dictionary or None.
    """

    global REQUESTS_MADE
    global API_DISABLED

    if API_DISABLED:
        return None

    if REQUESTS_MADE >= MAX_API_REQUESTS_PER_RUN:

        logging.warning(
            "Image API request budget reached. "
            "Switching remaining stories to fallback images."
        )

        API_DISABLED = True
        return None

    api_key = os.getenv(
        "UNSPLASH_API_KEY"
    )

    if not api_key:
        logging.warning(
            "UNSPLASH_API_KEY missing. "
            "Using generated fallback images."
        )

        API_DISABLED = True
        return None

    headers = {
        "Authorization": f"Client-ID {api_key}",
        "Accept-Version": "v1",
    }

    for attempt in range(MAX_RETRIES + 1):

        try:

            REQUESTS_MADE += 1

            response = SESSION.get(
                UNSPLASH_URL,
                params={
                    "query": query,
                    "per_page": 30,
                    "orientation": "landscape",
                    "content_filter": "high",
                },
                headers=headers,
                timeout=REQUEST_TIMEOUT,
            )

            # Unauthorized or forbidden API access.
            if response.status_code in (401, 403):

                logging.error(
                    "Unsplash API access denied: HTTP %s. "
                    "Disabling image searches for this run.",
                    response.status_code,
                )

                API_DISABLED = True
                return None

            # Rate limit: don't keep sending requests.
            if response.status_code == 429:

                logging.warning(
                    "Unsplash rate limit reached. "
                    "Using generated fallback images."
                )

                API_DISABLED = True
                return None

            # Retry server-side errors a limited number of times.
            if response.status_code >= 500:

                if attempt < MAX_RETRIES:

                    wait_time = 2 ** attempt

                    logging.warning(
                        "Unsplash server error %s. "
                        "Retrying in %s seconds.",
                        response.status_code,
                        wait_time,
                    )

                    time.sleep(wait_time)
                    continue

                response.raise_for_status()

            response.raise_for_status()

            data = response.json()

            results = data.get(
                "results",
                [],
            )

            available = []

            for photo in results:

                photo_id = photo.get("id")

                image_url = (
                    photo.get("urls", {})
                    .get("regular")
                )

                if not photo_id or not image_url:
                    continue

                if photo_id in used_urls:
                    continue

                if image_url in used_urls:
                    continue

                if is_flag_photo(photo):
                    continue

                available.append(photo)

            if not available:

                logging.info(
                    "No unique suitable images for query: %s",
                    query,
                )

                return None

            photo = random.choice(
                available
            )

            photo_id = photo.get("id")

            user = photo.get(
                "user",
                {},
            )

            image_url = (
                photo.get("urls", {})
                .get("regular")
            )

            if not is_valid_image_url(
                image_url
            ):
                return None

            # Store both ID and URL to avoid duplicates.
            used_urls.add(photo_id)
            used_urls.add(image_url)

            profile_url = (
                user.get("links", {})
                .get(
                    "html",
                    "https://unsplash.com",
                )
            )

            photographer = user.get(
                "name",
                "Photographer",
            )

            profile = (
                profile_url + UTM
            )

            credit_html = (
                f'<a href="{html.escape(profile, quote=True)}" '
                f'target="_blank" rel="noopener noreferrer">'
                f'{html.escape(photographer)}</a> / '
                f'<a href="https://unsplash.com{UTM}" '
                f'target="_blank" rel="noopener noreferrer">'
                'Unsplash</a>'
            )

            return {
                "url": image_url,
                "credit": (
                    f"Photo by {photographer} on Unsplash"
                ),
                "credit_html": credit_html,
                "fallback": False,
                "photo_id": photo_id,
            }

        except requests.exceptions.Timeout:

            logging.warning(
                "Unsplash timeout for query: %s",
                query,
            )

            if attempt < MAX_RETRIES:
                time.sleep(2 ** attempt)
                continue

        except requests.exceptions.RequestException as exc:

            logging.warning(
                "Unsplash request failed for '%s': %s",
                query,
                exc,
            )

            if attempt < MAX_RETRIES:
                time.sleep(2 ** attempt)
                continue

        except (
            ValueError,
            KeyError,
            TypeError,
        ) as exc:

            logging.warning(
                "Invalid Unsplash response for '%s': %s",
                query,
                exc,
            )

            return None

    return None


# ---------------------------------------------------------
# MAIN STORY IMAGE FUNCTION
# ---------------------------------------------------------

def get_image_for_story(story, used_urls=None):
    """
    Main image pipeline.

    1. Generate story-specific queries.
    2. Search Unsplash.
    3. Stop when a suitable unique photo is found.
    4. If searches fail, return a generated category fallback.
    """

    global REQUESTS_MADE
    global API_DISABLED

    if used_urls is None:
        used_urls = set()

    headline = story.get(
        "headline",
        "Unknown story",
    )

    queries = build_queries(
        story
    )

    logging.info(
        "Searching image for story: %s",
        headline,
    )

    for query in queries:

        # Stop if API limit or access issue occurred.
        if API_DISABLED:
            break

        if REQUESTS_MADE >= MAX_API_REQUESTS_PER_RUN:
            API_DISABLED = True
            break

        image = search_unsplash(
            query,
            used_urls,
        )

        if image:

            logging.info(
                "Image found for story: %s",
                headline,
            )

            return image

    # No suitable photo: generated fallback.
    fallback = get_fallback_image(
        story
    )

    logging.info(
        "Using generated category fallback for: %s",
        headline,
    )

    return fallback


# ---------------------------------------------------------
# RESET ENGINE STATE
# ---------------------------------------------------------

def reset_image_engine():
    """
    Reset image request counters.

    Useful if the image engine is reused in a long-running process.
    """

    global REQUESTS_MADE
    global API_DISABLED

    REQUESTS_MADE = 0
    API_DISABLED = False
