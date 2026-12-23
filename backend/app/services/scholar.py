import hashlib
import re

from app.core.config import settings
from app.services import http_client


class ScholarError(RuntimeError):
    pass


def provider_api_key():
    if settings.scholar_provider == 'scrappa':
        return settings.scrappa_api_key
    if settings.scholar_provider == 'serpapi':
        return settings.serpapi_api_key
    return ''


def provider_key_setting():
    return 'SCRAPPA_API_KEY' if settings.scholar_provider == 'scrappa' else 'SERPAPI_API_KEY'


def is_configured():
    return settings.scholar_enabled and bool(provider_api_key())


def _metrics_from(data):
    cited_by = data.get('cited_by') or {}
    metrics = {}

    # Scrappa returns each metric directly; SerpAPI groups metrics into a table.
    for key in ('citations', 'h_index', 'i10_index'):
        value = cited_by.get(key) if isinstance(cited_by, dict) else None
        if isinstance(value, dict):
            value = value.get('all')
        try:
            value = int(value)
        except (TypeError, ValueError):
            value = None
        if value is not None and value >= 0:
            metrics[key] = value

    if not metrics and isinstance(cited_by, dict):
        for item in cited_by.get('table', []):
            if not isinstance(item, dict):
                continue
            for key in ('citations', 'h_index', 'i10_index'):
                values = item.get(key)
                if not isinstance(values, dict) or 'all' not in values:
                    continue
                try:
                    value = int(values['all'])
                except (TypeError, ValueError):
                    continue
                if value >= 0:
                    metrics[key] = value
    return metrics


def fetch(profile_url):
    if not profile_url:
        raise ScholarError('Google Scholar profile URL is not linked.')
    match = re.search(r'[?&]user=([^&]+)', profile_url)
    if not match:
        raise ScholarError('Google Scholar profile URL must contain a user= identifier.')

    author_id = match.group(1)
    provider = settings.scholar_provider
    if provider == 'scrappa':
        api_key = settings.scrappa_api_key
        params = {'user': author_id, 'hl': 'en', 'num': 50}
        headers = {'x-api-key': api_key} if api_key else {}
    elif provider == 'serpapi':
        api_key = settings.serpapi_api_key
        params = {'engine': 'google_scholar_author', 'author_id': author_id, 'api_key': api_key}
        headers = None
    else:
        raise ScholarError(f'Unsupported Google Scholar provider: {provider}.')

    if not api_key:
        variable = 'SCRAPPA_API_KEY' if provider == 'scrappa' else 'SERPAPI_API_KEY'
        raise ScholarError(f'{variable} is not configured for Google Scholar retrieval.')

    try:
        response = http_client.get_json(
            settings.scholar_provider_url,
            params=params,
            headers=headers,
            timeout=30,
            provider=f'google_scholar_{provider}',
        )
    except http_client.CircuitOpen as error:
        raise ScholarError(f'Google Scholar provider temporarily unavailable: {error}') from error
    except http_client.RetryExhausted as error:
        cause = error.cause
        response = getattr(cause, 'response', None)
        if response is None and hasattr(cause, 'status_code'):
            response = cause
        if response is not None:
            raise ScholarError(f'Google Scholar provider returned HTTP {response.status_code}.') from cause
        raise ScholarError(f'Google Scholar provider network error: {cause}') from cause

    if not isinstance(response, dict):
        raise ScholarError('Google Scholar returned an invalid response; existing values were retained.')

    data = response.get('data', response) if provider == 'scrappa' else response
    if not isinstance(data, dict):
        raise ScholarError('Google Scholar returned an invalid response; existing values were retained.')

    author = data.get('author') or {}
    if not isinstance(author, dict):
        author = {}
    metrics = _metrics_from(data)
    if not metrics:
        raise ScholarError('Google Scholar returned no usable citation metrics; existing values were retained.')

    publications = []
    articles = data.get('articles') or []
    if not isinstance(articles, list):
        articles = []
    for article in articles[:50]:
        if not isinstance(article, dict):
            continue
        year = int(article['year']) if str(article.get('year', '')).isdigit() else None
        title = article.get('title', '')
        publication = article.get('publication') or ''
        link = article.get('link')
        citation_id = article.get('citation_id') or article.get('result_id')
        source_id = citation_id or hashlib.sha1(
            '|'.join((title, str(year or ''), publication, link or '')).encode()
        ).hexdigest()
        citations = article.get('cited_by')
        if isinstance(citations, dict):
            citations = citations.get('value')
        try:
            citations = int(citations) if citations is not None else None
        except (TypeError, ValueError):
            citations = None
        publications.append({
            'id': 'scholar:' + str(source_id),
            'title': title,
            'year': year,
            'journal': publication,
            'citations': citations,
            'source': 'google_scholar',
            'url': link,
        })

    return {
        'name': author.get('name', ''),
        'affiliation': author.get('affiliations', ''),
        'metrics': metrics,
        'publications': publications,
        'source_url': profile_url,
    }
