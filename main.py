import argparse
import json
import logging
import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from dotenv import load_dotenv

# Load local environment before config-dependent modules are imported.
load_dotenv()

from feeds import get_filtered_articles
from summarizer import summarize_articles
from image_fetcher import get_image_for_story
from site_builder import build_site
from blog_generator import generate_daily_blog
from market_data import get_market_data
from trend_engine import build_trend_report
from company_intelligence import enrich_stories

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s: %(message)s")
LOG = logging.getLogger("marketpulse")


def main():
    parser = argparse.ArgumentParser(description="Build the MarketPulse daily global financial news briefing.")
    parser.add_argument("--date", help="Archive date YYYY-MM-DD (Sri Lanka time)")
    parser.add_argument("--dry-run", action="store_true", help="Print generated data without writing the site")
    parser.add_argument("--skip-images", action="store_true", help="Skip Unsplash lookups")
    args = parser.parse_args()
    now_utc = datetime.now(timezone.utc)
    local_now = now_utc.astimezone(ZoneInfo("Asia/Colombo"))
    date_str = args.date or local_now.strftime("%Y-%m-%d")
    LOG.info("Starting MarketPulse pipeline for %s (Sri Lanka)", date_str)

    articles, feed_status = get_filtered_articles()

    if not articles:
        LOG.error("No articles collected from feeds. Aborting build to protect the website.")
        raise SystemExit(1)

    LOG.info("Collected %d articles. Proceeding with summarization.", len(articles))

    data = summarize_articles(articles)
    data["date"] = date_str
    data["trend_report"] = build_trend_report(articles)
    # Attach official SEC company facts only where a clear issuer match exists.
    enrich_stories(data.get("stories", []))
    # Fetch free market data (individual failures will not stop publishing)
    data["market_data"] = get_market_data()
    # Generate daily financial blog safely
    try:
        daily_blog = generate_daily_blog(
            articles,
            date_str,
            story_context=data.get("stories", [])
        )
    except Exception as blog_error:
        LOG.exception(
            "Daily blog generation failed. "
            "Continuing with news publishing: %s",
            blog_error
        )
        daily_blog = None

    data["daily_blog"] = daily_blog

    if daily_blog:
        LOG.info(
            "Daily blog ready: %s",
            daily_blog["title"]
        )
    else:
        LOG.warning(
            "No daily blog generated. News publishing will continue."
        )
    data["generated_at_utc"] = now_utc.isoformat()
    data["generated_at_local"] = local_now.strftime("%Y-%m-%d %H:%M:%S %Z")
    data["article_count_collected"] = len(articles)
    data["feed_status"] = feed_status

    if not args.skip_images:
        used_image_urls = set()

        for story in data.get("stories", []):
            image = get_image_for_story(story, used_image_urls)

            if image:
                story["image"] = image["url"]
                story["image_credit"] = image["credit"]
                story["image_credit_html"] = image["credit_html"]
            else:
                story["image"] = None
                story["image_credit"] = ""
                story["image_credit_html"] = ""
        # Generate daily blog featured image
        if daily_blog:
            blog_image = get_image_for_story(
                {
                    "headline": daily_blog.get("title", ""),
                    "image_keywords": daily_blog.get("topic", "")
                },
                used_image_urls
            )

            if blog_image:
                daily_blog["featured_image"] = blog_image["url"]
                daily_blog["featured_image_credit"] = blog_image["credit"]
                daily_blog["featured_image_credit_html"] = blog_image["credit_html"]
                daily_blog["featured_image_fallback"] = blog_image.get("fallback", False)
            else:
                daily_blog["featured_image"] = None
                daily_blog["featured_image_credit"] = ""
                daily_blog["featured_image_credit_html"] = ""
                daily_blog["featured_image_fallback"] = False
    if args.dry_run:
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return
    build_site(data, date_str)
    LOG.info("MarketPulse website generated successfully.")

    # Save public news/blog data for the Facebook publishing step
    os.makedirs("data", exist_ok=True)
    with open("data/facebook_payload.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    LOG.info("Facebook publishing payload prepared.")

if __name__ == "__main__":
    main()