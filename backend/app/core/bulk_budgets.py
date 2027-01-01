"""Request-local limits for bulk repository work and emitted results."""

from dataclasses import dataclass

from app.core.errors import APIError


def response_limit_exceeded():
    raise APIError(413, "BULK_RESPONSE_LIMIT_EXCEEDED", "Complete bulk results exceed the configured response budget.")


@dataclass
class QueryBudget:
    max_pages: int
    max_items: int
    pages: int = 0
    items: int = 0

    def begin_page(self, requested: int) -> int:
        if self.pages >= self.max_pages or self.items >= self.max_items:
            self.exceeded()
        self.pages += 1
        return min(requested, self.max_items - self.items)

    def record_items(self, count: int):
        if isinstance(count, bool) or not isinstance(count, int) or count < 0 or count > self.max_items - self.items:
            self.exceeded()
        self.items += count

    @staticmethod
    def exceeded():
        raise APIError(422, "BULK_QUERY_LIMIT_EXCEEDED", "Complete verification exceeds the configured query budget.")


@dataclass
class ResultBudget:
    max_rows: int
    max_certification_ids: int
    max_manufacturer_ids: int
    rows: int = 0
    certification_ids: int = 0
    manufacturer_ids: int = 0

    def check_matches(self, count: int):
        if count > self.max_certification_ids - self.certification_ids or count > self.max_manufacturer_ids - self.manufacturer_ids:
            response_limit_exceeded()

    def add_row(self, cert_count: int, manufacturer_count: int):
        if (self.rows >= self.max_rows or cert_count > self.max_certification_ids - self.certification_ids
                or manufacturer_count > self.max_manufacturer_ids - self.manufacturer_ids):
            response_limit_exceeded()
        self.rows += 1
        self.certification_ids += cert_count
        self.manufacturer_ids += manufacturer_count
