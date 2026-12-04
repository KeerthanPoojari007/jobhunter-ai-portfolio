"""Adapter contract for permitted feeds, APIs, and user-provided URLs."""
from abc import ABC, abstractmethod
from typing import Any


class SourceUnavailable(RuntimeError):
    """Raised when an adapter has no permitted endpoint or credentials configured."""


class JobSourceAdapter(ABC):
    source_name = "Unconfigured source"

    @abstractmethod
    def fetch_jobs(self, query: str = "", location: str = "") -> list[dict[str, Any]]:
        """Return normalized job records from an authorized feed or API."""


class FeedAdapter(JobSourceAdapter):
    """Base for feed/API providers. Implement fetch_jobs with provider-specific terms."""
    feed_url: str | None = None

    def fetch_jobs(self, query: str = "", location: str = "") -> list[dict[str, Any]]:
        if not self.feed_url:
            raise SourceUnavailable(f"{self.source_name} needs a permitted feed/API endpoint before use.")
        raise NotImplementedError("Configure provider-specific feed parsing before enabling this adapter.")


class LinkedInAlertsAdapter(FeedAdapter):
    source_name = "LinkedIn alerts / user-provided links"


class NaukriAdapter(FeedAdapter):
    source_name = "Naukri"


class IndeedAdapter(FeedAdapter):
    source_name = "Indeed"


class CompanyCareersAdapter(FeedAdapter):
    source_name = "Company career pages"
