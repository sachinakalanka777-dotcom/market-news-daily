import logging
import os
import requests
from datetime import datetime, timezone

LOG = logging.getLogger("marketpulse.facebook")

GRAPH_API_VERSION = "v27.0"
BASE_URL = "https://graph.facebook.com"
SITE_URL = "https://marketpulsenews.online"


def get_credentials():
    page_id = os.getenv("FB_PAGE_ID")
    access_token = os.getenv("FB_PAGE_ACCESS_TOKEN")

    if not page_id or not access_token:
        raise RuntimeError("Facebook Page credentials are missing")

    return page_id, access_token


def publish_page_post(message, link=None, image_url=None):
    page_id, access_token = get_credentials()

    if image_url:
        url = f"{BASE_URL}/{GRAPH_API_VERSION}/{page_id}/photos"
        payload = {
            "url": image_url,
            "caption": message,
            "access_token": access_token,
        }
    else:
        url = f"{BASE_URL}/{GRAPH_API_VERSION}/{page_id}/feed"
        payload = {
            "message": message,
            "access_token": access_token,
        }
        if link:
            payload["link"] = link

    response = requests.post(url, data=payload, timeout=30)

    if not response.ok:
        LOG.error(
            "Facebook API error: HTTP %s - %s",
            response.status_code,
            response.text[:1000],
        )

    response.raise_for_status()

    result = response.json()
    post_id = result.get("post_id") or result.get("id")

    if not post_id:
        raise RuntimeError("Facebook did not return a post ID")

    LOG.info("Facebook post published: %s", post_id)
    return post_id


def already_published(marker):
    page_id, access_token = get_credentials()

    url = f"{BASE_URL}/{GRAPH_API_VERSION}/{page_id}/feed"

    response = requests.get(
        url,
        params={
            "fields": "id,message",
            "limit": 50,
            "access_token": access_token,
        },
        timeout=30,
    )
    response.raise_for_status()

    for post in response.json().get("data", []):
        if marker in (post.get("message") or ""):
            LOG.info("Facebook post already exists: %s", marker)
            return True

    return False


def publish_daily_posts(data):
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    stories = data.get("stories", [])
    published = []

    # 1. Daily News post
    if stories:
        marker = f"[MarketPulse-News-{today}]"

        if not already_published(marker):
            lines = [
                "🌍 MARKETPULSE DAILY MARKET BRIEFING",
                f"📅 {today}",
                "",
            ]

            for story in stories[:5]:
                headline = story.get("headline", "").strip()
                summary = story.get("summary", "").strip()

                if headline:
                    lines.append(f"🔹 {headline}")
                    if summary:
                        lines.append(summary)
                    lines.append("")

            lines.extend([
                "Read the latest global financial market news:",
                SITE_URL,
                marker,
            ])

            news_image = next(
                (
                    story.get("image")
                    for story in stories[:5]
                    if story.get("image")
                ),
                None,
            )

            if not news_image:
                LOG.warning(
                    "No news image available. Facebook news post skipped."
                )
            else:
                post_id = publish_page_post(
                    "\n".join(lines),
                    image_url=news_image,
                )
                published.append(post_id)

    # 2. Daily Blog post
    blog = data.get("daily_blog")

    if blog and blog.get("slug") and blog.get("title"):
        blog_url = f"{SITE_URL}/blog/{blog['slug']}/"
        marker = f"[MarketPulse-Blog-{blog['slug']}]"

        if not already_published(marker):
            message = (
                "📊 MARKETPULSE DAILY MARKET ANALYSIS\n\n"
                f"{blog['title']}\n\n"
                f"{blog.get('excerpt', '')}\n\n"
                f"Read the full analysis:\n{blog_url}\n\n"
                f"{marker}"
            )

            blog_image = blog.get("featured_image")

            if not blog_image:
                LOG.warning(
                    "No blog featured image available. Blog post skipped."
                )
            else:
                post_id = publish_page_post(
                    message,
                    link=blog_url,
                    image_url=blog_image,
                )
                published.append(post_id)

    LOG.info(
        "Facebook publishing completed. New posts: %d",
        len(published),
    )
    return published


if __name__ == "__main__":
    import json
    import sys

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s: %(message)s",
    )

    payload_file = (
        sys.argv[1]
        if len(sys.argv) > 1
        else "data/facebook_payload.json"
    )

    try:
        with open(payload_file, "r", encoding="utf-8") as file:
            data = json.load(file)

        publish_daily_posts(data)

    except Exception:
        LOG.exception("Facebook publishing failed.")
        sys.exit(1)
