"""
JST service layer — batched reads, safe fallback when JST is unreachable.

All public functions return sensible defaults (empty dicts / empty lists)
if the JST database is down or a query fails — never raise to the caller.
"""
from __future__ import annotations

import logging
from typing import Sequence
from urllib.parse import quote

from django.conf import settings

logger = logging.getLogger(__name__)

_FALLBACK = {"name": "-", "stock": "-", "cost": "-", "last_order_date": None, "image": ""}


def _build_image_url(path: str | None) -> str:
    """
    JST stores the ImageField path relative to its MEDIA_ROOT (e.g. "products/SP016.jpg"),
    so the public URL is  <JST_BASE_URL><JST_MEDIA_URL><path>  with the path percent-encoded
    (file names often contain Thai characters / spaces).
    """
    if not path:
        return ""
    path = str(path).strip()
    if path.startswith(("http://", "https://")):
        return path
    base = getattr(settings, "JST_BASE_URL", "").rstrip("/")
    if not base:
        return ""
    media = "/" + getattr(settings, "JST_MEDIA_URL", "/media/").strip("/") + "/"
    if media == "//":
        media = "/"
    path = path.lstrip("/")
    if path.startswith(media.lstrip("/")) and media != "/":
        path = path[len(media) - 1:]
    return f"{base}{media}{quote(path, safe='/')}"


def images(codes: Sequence[str]) -> dict[str, str]:
    """Map JST product_code → image URL (one light query). Empty dict on error."""
    codes = [c for c in codes if c]
    if not codes:
        return {}
    try:
        from .jst_models import JstMasterItem

        rows = (
            JstMasterItem.objects.using("jst")
            .filter(product_code__in=codes)
            .values_list("product_code", "image")
        )
        return {code: url for code, img in rows if (url := _build_image_url(img))}
    except Exception as exc:
        logger.warning("JST images failed: %s", exc)
        return {}


def _fallback_map(codes: Sequence[str]) -> dict:
    return {c: dict(_FALLBACK) for c in codes}


def search_products(q: str, limit: int = 20) -> list[dict]:
    """
    Search JST master items by product_code or name prefix/contains.
    Returns a list of {product_code, name} dicts. Empty list on error.
    """
    if not q or not q.strip():
        return []
    q = q.strip()
    try:
        from .jst_models import JstMasterItem
        from django.db.models import Q

        qs = (
            JstMasterItem.objects.using("jst")
            .filter(Q(product_code__icontains=q) | Q(name__icontains=q))
            .values("product_code", "name", "image")[:limit]
        )
        rows = list(qs)
        for r in rows:
            r["image"] = _build_image_url(r.get("image"))
        return rows
    except Exception as exc:
        logger.warning("JST search failed: %s", exc)
        return []


def enrich(codes: Sequence[str]) -> dict[str, dict]:
    """
    Given a list of JST product_codes, return a dict mapping each code to:
        {name, stock, cost, last_order_date}

    Runs 3 batched queries (names+stock subquery, PO items).
    Falls back to '-' / None for any code if JST is unreachable.
    """
    codes = [c for c in codes if c]
    if not codes:
        return {}

    result = _fallback_map(codes)

    try:
        from django.db.models import OuterRef, Subquery
        from .jst_models import JstMasterItem, JstStockSnapshot, JstPOItem

        # ── Query 1: name + latest stock snapshot (via subquery) ──────────────
        latest_qty_subq = (
            JstStockSnapshot.objects.using("jst")
            .filter(sku_id=OuterRef("pk"))
            .order_by("-snapshot_date", "-id")
            .values("quantity")[:1]
        )
        items = (
            JstMasterItem.objects.using("jst")
            .filter(product_code__in=codes)
            .annotate(latest_stock=Subquery(latest_qty_subq))
            .values("product_code", "name", "latest_stock", "image")
        )
        for row in items:
            code = row["product_code"]
            result[code]["name"] = row["name"] or "-"
            stock = row["latest_stock"]
            result[code]["stock"] = stock if stock is not None else "-"
            result[code]["image"] = _build_image_url(row.get("image"))

        # ── Query 2: latest PO item per code (order_date + landed cost) ──────
        # Fetch all PO items for these SKUs, ordered by header date desc.
        # Take the first (latest) per code in Python.
        all_po_items = (
            JstPOItem.objects.using("jst")
            .filter(sku__product_code__in=codes)
            .select_related("header")
            .order_by("-header__order_date", "-id")
            .values(
                "sku__product_code",
                "qty_ordered",
                "price_baht",
                "total_received_cbm",
                "header__order_date",
                "header__shipping_rate_thb_cbm",
            )
        )

        seen: set[str] = set()
        for item in all_po_items:
            code = item["sku__product_code"]
            if code in seen:
                continue
            seen.add(code)

            result[code]["last_order_date"] = item["header__order_date"]

            qty = item["qty_ordered"] or 1
            price_baht = float(item["price_baht"] or 0)
            cbm = float(item["total_received_cbm"] or 0)
            rate = float(item["header__shipping_rate_thb_cbm"] or 0)
            total_thb = price_baht + cbm * rate
            result[code]["cost"] = round(total_thb / qty, 2) if qty > 0 else 0

    except Exception as exc:
        logger.warning("JST enrich failed: %s", exc)
        # Return whatever was set before the error; defaults remain '-' / None

    return result
