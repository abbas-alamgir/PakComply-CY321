"""Tracker domains (analytics, ad networks, social pixels) matched against requests made before consent."""
from urllib.parse import urlparse

TRACKER_DOMAINS = {
    # analytics
    'google-analytics.com': 'analytics', 'googletagmanager.com': 'analytics', 'analytics.google.com': 'analytics',
    'hotjar.com': 'analytics', 'clarity.ms': 'analytics', 'mixpanel.com': 'analytics', 'segment.io': 'analytics',
    'segment.com': 'analytics', 'amplitude.com': 'analytics', 'heap.io': 'analytics', 'mc.yandex.ru': 'analytics',
    'newrelic.com': 'analytics', 'nr-data.net': 'analytics', 'fullstory.com': 'analytics',
    # advertising
    'doubleclick.net': 'advertising', 'googlesyndication.com': 'advertising', 'googleadservices.com': 'advertising',
    'adservice.google.com': 'advertising', 'criteo.com': 'advertising', 'taboola.com': 'advertising',
    'outbrain.com': 'advertising', 'adnxs.com': 'advertising', 'amazon-adsystem.com': 'advertising',
    'bing.com': 'advertising', 'ads-twitter.com': 'advertising', 'pubmatic.com': 'advertising',
    # social pixels
    'connect.facebook.net': 'social', 'facebook.com': 'social', 'snap.licdn.com': 'social', 'px.ads.linkedin.com':
    'social', 'analytics.tiktok.com': 'social', 'static.ads-twitter.com': 'social', 'ct.pinterest.com': 'social',
    'sc-static.net': 'social',
}


def classify(url: str) -> str | None:
    """The tracker category of a request URL, or None."""
    host = (urlparse(url).hostname or '').lower()
    for domain, category in TRACKER_DOMAINS.items():
        if host == domain or host.endswith('.' + domain):
            return category
    return None
