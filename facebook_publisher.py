
import json
import logging
import os
import sys
from datetime import datetime, date, time, timedelta, timezone
from zoneinfo import ZoneInfo

import requests


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

LOG = logging.getLogger("marketpulse.facebook")

GRAPH_API_VERSION = "v27.0"
BASE_URL = "https://graph.facebook.com"
SITE_URL = "https://marketpulsenews.online"

SL_TZ = ZoneInfo("Asia/Colombo")

REQUEST_TIMEOUT = 40

NEWS_START_HOUR = 6
NEWS_START_MINUTE = 15
NEWS_INTERVAL_MINUTES = 30

BLOG_HOUR = 14
BLOG_MINUTE = 0

MAX_IMAGE_AGE_HOURS = 23


# --------------------------------------------------
# LOGGING
# --------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s: %(message)s"
)


# --------------------------------------------------
# FACEBOOK CONFIGURATION
# --------------------------------------------------

def get_facebook_config():

    page_id = os.getenv("FB_PAGE_ID")
    access_token = os.getenv("FB_PAGE_ACCESS_TOKEN")

    if not page_id or not access_token:
        raise RuntimeError(
            "FB_PAGE_ID or FB_PAGE_ACCESS_TOKEN is missing"
        )

    return page_id, access_token


def graph_url(endpoint):

    return (
        f"{BASE_URL}/{GRAPH_API_VERSION}/"
        f"{endpoint.lstrip('/')}"
    )


# --------------------------------------------------
# FACEBOOK API REQUEST
# --------------------------------------------------

def graph_get(endpoint, params=None):

    _, access_token = get_facebook_config()

    request_params = dict(params or {})
    request_params["access_token"] = access_token

    response = requests.get(
        graph_url(endpoint),
        params=request_params,
        timeout=REQUEST_TIMEOUT
    )

    if not response.ok:
        LOG.error(
            "Facebook GET failed: HTTP %s | %s",
            response.status_code,
            response.text[:1500]
        )

    response.raise_for_status()

    result = response.json()

    if "error" in result:
        raise RuntimeError(
            f"Facebook API error: {result['error']}"
        )

    return result


def graph_post(endpoint, data):

    _, access_token = get_facebook_config()

    post_data = dict(data)
    post_data["access_token"] = access_token

    response = requests.post(
        graph_url(endpoint),
        data=post_data,
        timeout=REQUEST_TIMEOUT
    )

    if not response.ok:
        LOG.error(
            "Facebook POST failed: HTTP %s | %s",
            response.status_code,
            response.text[:1500]
        )

    response.raise_for_status()

    result = response.json()

    if "error" in result:
        raise RuntimeError(
            f"Facebook API error: {result['error']}"
        )

    return result


# --------------------------------------------------
# DUPLICATE POST CHECK
# --------------------------------------------------

def get_edge_posts(endpoint, params=None):

    posts = []

    result = graph_get(endpoint, params=params)

    posts.extend(result.get("data", []))

    # Read additional pages if Facebook provides them.
    next_url = result.get("paging", {}).get("next")

    page_count = 0

    while next_url and page_count < 10:

        response = requests.get(
            next_url,
            timeout=REQUEST_TIMEOUT
        )

        response.raise_for_status()

        result = response.json()

        posts.extend(result.get("data", []))

        next_url = result.get("paging", {}).get("next")
        page_count += 1

    return posts


def get_existing_markers():

    page_id, _ = get_facebook_config()

    LOG.info("Checking existing Facebook posts...")

    published_posts = get_edge_posts(
        f"{page_id}/feed",
        params={
            "fields": "id,message",
            "limit": 100
        }
    )

    scheduled_posts = get_edge_posts(
        f"{page_id}/scheduled_posts"
    )

    existing_markers = set()

    all_posts = published_posts + scheduled_posts

    for post in all_posts:

        message = post.get("message", "")

        # Scheduled posts may return only their IDs.
        if not message and post.get("id"):

            try:
                details = graph_get(
                    post["id"],
                    params={"fields": "message"}
                )

                message = details.get("message", "")

            except Exception:

                LOG.warning(
                    "Could not read scheduled post: %s",
                    post.get("id")
                )

                continue

        if message:

            for line in message.splitlines():

                marker = line.strip()

                if marker.startswith("[MarketPulse-"):
                    existing_markers.add(marker)

    LOG.info(
        "Existing published/scheduled markers found: %d",
        len(existing_markers)
    )

    return existing_markers


# --------------------------------------------------
# SCHEDULE TIME
# --------------------------------------------------


def get_target_date():
    """Return today's date in Sri Lanka."""
    return datetime.now(SL_TZ).date()


def get_schedule_datetime(target_date, hour, minute):
    """Create a timezone-aware Sri Lanka schedule datetime."""
    return datetime.combine(
        target_date,
        time(hour, minute),
        tzinfo=SL_TZ
    )


def get_first_news_schedule_datetime(target_date):
    """
    Start at 06:15 Sri Lanka time.
    If workflow starts late, move the queue forward
    in 30-minute steps.
    Never schedule posts for the next day.
    """
    now_sl = datetime.now(SL_TZ)

    candidate = get_schedule_datetime(
        target_date,
        NEWS_START_HOUR,
        NEWS_START_MINUTE
    )

    minimum_time = now_sl + timedelta(minutes=10)

    while candidate < minimum_time:
        candidate += timedelta(
            minutes=NEWS_INTERVAL_MINUTES
        )

    if candidate.date() != target_date:
        return None

    return candidate


def get_schedule_timestamp(schedule_datetime):

    now_utc = datetime.now(timezone.utc)

    schedule_utc = schedule_datetime.astimezone(timezone.utc)

    seconds_until_post = (
        schedule_utc - now_utc
    ).total_seconds()

    if seconds_until_post < 600:
        raise ValueError(
            "Scheduled time must be at least 10 minutes ahead"
        )

    timestamp = int(schedule_utc.timestamp())

    return timestamp, seconds_until_post


# --------------------------------------------------
# PHOTO UPLOAD
# --------------------------------------------------

def upload_temporary_photo(image_url):

    page_id, _ = get_facebook_config()

    result = graph_post(
        f"{page_id}/photos",
        {
            "url": image_url,
            "published": "false",
            "temporary": "true"
        }
    )

    photo_id = result.get("id")

    if not photo_id:
        raise RuntimeError(
            "Facebook photo upload returned no photo ID"
        )

    LOG.info(
        "Facebook temporary photo uploaded: %s",
        photo_id
    )

    return photo_id


# --------------------------------------------------
# SCHEDULE FACEBOOK POST
# --------------------------------------------------

def schedule_facebook_post(
    message,
    schedule_datetime,
    link=None,
    image_url=None
):

    page_id, _ = get_facebook_config()

    timestamp, seconds_until_post = (
        get_schedule_timestamp(schedule_datetime)
    )

    post_data = {
        "message": message,
        "published": "false",
        "scheduled_publish_time": timestamp,
        "unpublished_content_type": "SCHEDULED"
    }

    photo_id = None

    if image_url and image_url.startswith(("https://", "http://")):

        if seconds_until_post <= MAX_IMAGE_AGE_HOURS * 3600:

            try:
                photo_id = upload_temporary_photo(image_url)

            except Exception:
                LOG.exception(
                    "Photo upload failed. "
                    "Trying to schedule this post without an image."
                )

        else:
            LOG.warning(
                "Photo not uploaded because the scheduled time "
                "is more than %d hours away.",
                MAX_IMAGE_AGE_HOURS
            )

    if photo_id:

        post_data["attached_media"] = json.dumps([
            {"media_fbid": photo_id}
        ])

        if link:
            post_data["message"] += f"\n\nRead more: {link}"

    elif link:

        post_data["link"] = link

    result = graph_post(
        f"{page_id}/feed",
        post_data
    )

    post_id = result.get("id")

    if not post_id:
        raise RuntimeError(
            "Facebook did not return a scheduled post ID"
        )

    LOG.info(
        "Facebook post scheduled successfully: %s | %s",
        post_id,
        schedule_datetime.strftime(
            "%Y-%m-%d %I:%M %p %Z"
        )
    )

    return post_id


# --------------------------------------------------
# STORY CONTENT
# --------------------------------------------------

def build_story_message(story, marker, archive_url):

    headline = story.get("headline", "Market Update")
    summary = story.get("summary", "")

    source_name = story.get("source_name", "")

    category = story.get("category", "Markets")

    market_impact = story.get("market_impact", "")

    lines = [
        marker,
        f"🌍 {headline}",
        "",
        summary
    ]

    if market_impact:
        lines.extend([
            "",
            f"📊 Market Impact: {market_impact}"
        ])

    if source_name:
        lines.extend([
            "",
            f"📰 Source: {source_name}"
        ])

    lines.extend([
        "",
        f"📌 Category: {category}",
        "",
        f"Read the latest market briefing:",
        archive_url,
        "",
        "#MarketPulseNews #GlobalMarkets #FinancialNews"
    ])

    return "\n".join(
        line for line in lines if line is not None
    )


# --------------------------------------------------
# BLOG CONTENT
# --------------------------------------------------

def build_blog_message(blog, marker, blog_url):

    title = blog.get("title", "Daily Market Analysis")

    excerpt = blog.get("excerpt", "")

    lines = [
        marker,
        f"📈 {title}",
        "",
        excerpt,
        "",
        "Read today's market analysis:",
        blog_url,
        "",
        "#MarketPulseNews #MarketAnalysis #Investing"
    ]

    return "\n".join(
        line for line in lines if line is not None
    )


# --------------------------------------------------
# PUBLISH ALL DAILY POSTS
# --------------------------------------------------


def publish_daily_posts(data):

    stories = data.get("stories", [])
    blog = data.get("daily_blog")

    if not isinstance(stories, list):
        raise ValueError(
            "Facebook payload stories must be a list"
        )

    if not stories and not blog:
        LOG.warning("No news stories or blog available.")
        return

    page_id, _ = get_facebook_config()

    existing_markers = get_existing_markers()

    target_date = get_target_date()

    current_sl_date = datetime.now(SL_TZ).date()

    archive_date = (
        data.get("date")
        or data.get("date_str")
        or current_sl_date.isoformat()
    )

    archive_url = (
        f"{SITE_URL}/archive/{archive_date}/"
    )

    LOG.info(
        "Target Sri Lanka date: %s",
        target_date.isoformat()
    )

    LOG.info(
        "Stories received: %d",
        len(stories)
    )

    scheduled_count = 0
    skipped_count = 0
    failed_count = 0

    # --------------------------------------------------
    # NEWS POSTS
    # --------------------------------------------------

    first_news_datetime = get_first_news_schedule_datetime(
        target_date
    )

    last_scheduled_news_datetime = None

    if stories and first_news_datetime is None:
        LOG.error(
            "No same-day news schedule slots remain. "
            "News posts will not be moved to tomorrow."
        )
        failed_count += len(stories)

    else:
        pending_stories = []

        for index, story in enumerate(stories):
            if not isinstance(story, dict):
                LOG.warning(
                    "Skipping invalid story at position %d",
                    index + 1
                )
                skipped_count += 1
                continue

            headline = story.get(
                "headline",
                f"Market Update {index + 1}"
            )
            marker = (
                f"[MarketPulse-News-{archive_date}-{index + 1:02d}]"
            )

            if marker in existing_markers:
                LOG.info(
                    "Skipping duplicate news post: %s",
                    headline
                )
                skipped_count += 1
                continue

            pending_stories.append((index, story, marker, headline))

        # Compact the queue after duplicate filtering so there are no
        # artificial gaps between posts.
        for queue_index, (original_index, story, marker, headline) in enumerate(pending_stories):
            schedule_datetime = (
                first_news_datetime
                + timedelta(minutes=queue_index * NEWS_INTERVAL_MINUTES)
            )

            if schedule_datetime.date() != target_date:
                LOG.error(
                    "No same-day schedule slot for story %d. "
                    "Skipping instead of scheduling tomorrow.",
                    original_index + 1
                )
                failed_count += 1
                continue

            message = build_story_message(
                story,
                marker,
                archive_url
            )

            LOG.info(
                "Scheduling news %d/%d: %s at %s",
                queue_index + 1,
                len(pending_stories),
                headline,
                schedule_datetime.strftime("%Y-%m-%d %I:%M %p %Z")
            )

            try:
                schedule_facebook_post(
                    message=message,
                    schedule_datetime=schedule_datetime,
                    link=archive_url,
                    image_url=story.get("image")
                )
                scheduled_count += 1
                existing_markers.add(marker)
                last_scheduled_news_datetime = schedule_datetime

            except Exception:
                LOG.exception(
                    "Failed to schedule news post: %s",
                    headline
                )
                failed_count += 1

    # --------------------------------------------------
    # DAILY BLOG POST
    # --------------------------------------------------

    if isinstance(blog, dict) and blog.get("slug"):

        blog_slug = blog["slug"]

        marker = (
            f"[MarketPulse-Blog-{archive_date}-{blog_slug}]"
        )

        if marker in existing_markers:

            LOG.info(
                "Skipping duplicate blog post: %s",
                blog_slug
            )

            skipped_count += 1

        else:

            blog_url = (
                f"{SITE_URL}/blog/{blog_slug}/"
            )

            # Default blog time: 02:00 PM Sri Lanka time.
            blog_schedule = get_schedule_datetime(
                target_date,
                BLOG_HOUR,
                BLOG_MINUTE
            )

            now_sl = datetime.now(SL_TZ)

            minimum_blog_time = (
                now_sl + timedelta(minutes=10)
            )

            # Keep the blog after the final news post that was
            # actually scheduled, not after skipped/duplicate stories.
            if last_scheduled_news_datetime is not None:
                if last_scheduled_news_datetime >= blog_schedule:
                    blog_schedule = (
                        last_scheduled_news_datetime
                        + timedelta(minutes=NEWS_INTERVAL_MINUTES)
                    )

            # Ensure Facebook's minimum 10-minute lead time.
            while blog_schedule < minimum_blog_time:

                blog_schedule += timedelta(
                    minutes=NEWS_INTERVAL_MINUTES
                )

            if blog_schedule.date() != target_date:

                LOG.error(
                    "No same-day blog schedule slot remains. "
                    "Blog post will not be moved to tomorrow."
                )

                blog_schedule = None

            if blog_schedule is not None:

                message = build_blog_message(
                    blog,
                    marker,
                    blog_url
                )

                image_url = blog.get("featured_image")

                LOG.info(
                    "Scheduling daily blog: %s at %s",
                    blog.get("title", blog_slug),
                    blog_schedule.strftime(
                        "%Y-%m-%d %I:%M %p %Z"
                    )
                )

                try:

                    schedule_facebook_post(
                        message=message,
                        schedule_datetime=blog_schedule,
                        link=blog_url,
                        image_url=image_url
                    )

                    scheduled_count += 1
                    existing_markers.add(marker)

                except Exception:

                    LOG.exception(
                        "Failed to schedule daily blog"
                    )

                    failed_count += 1

    else:

        LOG.info(
            "No daily blog available. Blog scheduling skipped."
        )

    # --------------------------------------------------
    # SUMMARY
    # --------------------------------------------------

    LOG.info("------------------------------------")
    LOG.info("FACEBOOK SCHEDULING SUMMARY")
    LOG.info(
        "Scheduled successfully: %d",
        scheduled_count
    )
    LOG.info("Skipped: %d", skipped_count)
    LOG.info("Failed: %d", failed_count)
    LOG.info("------------------------------------")



# --------------------------------------------------
# MAIN
# --------------------------------------------------

def main():

    if len(sys.argv) < 2:

        print(
            "Usage: python facebook_publisher.py "
            "data/facebook_payload.json"
        )

        sys.exit(1)

    payload_path = sys.argv[1]

    if not os.path.exists(payload_path):

        LOG.error(
            "Facebook payload file not found: %s",
            payload_path
        )

        sys.exit(1)

    try:

        with open(
            payload_path,
            "r",
            encoding="utf-8"
        ) as file:

            data = json.load(file)

        publish_daily_posts(data)

    except Exception:

        LOG.exception(
            "Facebook publishing process failed"
        )

        sys.exit(1)


if __name__ == "__main__":
    main()
