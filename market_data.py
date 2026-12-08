import logging
import requests

LOG = logging.getLogger("marketpulse.market_data")

TIMEOUT = 20

SOURCES = {
    "coingecko": "https://api.coingecko.com/api/v3/simple/price",
    "gold": "https://api.gold-api.com/price/XAU",
    "forex": "https://api.frankfurter.dev/v2/rate/eur/usd",
}


def fetch_bitcoin():
    """Fetch Bitcoin USD price and 24-hour percentage change."""

    try:
        response = requests.get(
            SOURCES["coingecko"],
            params={
                "ids": "bitcoin",
                "vs_currencies": "usd",
                "include_24hr_change": "true",
            },
            timeout=TIMEOUT,
            headers={"User-Agent": "MarketPulseNews/1.0"},
        )
        response.raise_for_status()

        result = response.json()["bitcoin"]

        return {
            "name": "Bitcoin",
            "symbol": "BTC",
            "price": result.get("usd"),
            "change_24h": result.get("usd_24h_change"),
            "currency": "USD",
            "source": "CoinGecko",
            "source_url": "https://www.coingecko.com/",
        }

    except Exception as error:
        LOG.warning("Bitcoin data unavailable: %s", error)
        return None


def fetch_gold():
    """Fetch gold spot price in USD."""

    try:
        response = requests.get(
            SOURCES["gold"],
            timeout=TIMEOUT,
            headers={"User-Agent": "MarketPulseNews/1.0"},
        )
        response.raise_for_status()

        result = response.json()

        return {
            "name": "Gold",
            "symbol": "XAU",
            "price": result.get("price"),
            "currency": result.get("currency", "USD"),
            "updated_at": result.get("updatedAt"),
            "updated_at_readable": result.get("updatedAtReadable"),
            "source": "Gold API",
            "source_url": "https://gold-api.com/",
        }

    except Exception as error:
        LOG.warning("Gold data unavailable: %s", error)
        return None


def fetch_forex():
    """Fetch EUR/USD daily reference exchange rate."""

    try:
        response = requests.get(
            SOURCES["forex"],
            timeout=TIMEOUT,
            headers={"User-Agent": "MarketPulseNews/1.0"},
        )
        response.raise_for_status()

        result = response.json()

        return {
            "name": "Euro / US Dollar",
            "symbol": "EUR/USD",
            "rate": result.get("rate"),
            "date": result.get("date"),
            "source": "Frankfurter",
            "source_url": "https://frankfurter.dev/",
            "data_type": "Daily reference rate",
        }

    except Exception as error:
        LOG.warning("Forex data unavailable: %s", error)
        return None


def get_market_data():
    """Collect available market data without stopping the news pipeline."""

    LOG.info("Fetching market data...")

    data = {
        "bitcoin": fetch_bitcoin(),
        "gold": fetch_gold(),
        "forex": fetch_forex(),
    }

    available = sum(1 for value in data.values() if value is not None)

    LOG.info(
        "Market data collection completed: %d/%d sources available.",
        available,
        len(data),
    )

    return data
