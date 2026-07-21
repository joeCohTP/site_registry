"""Shim so the ecommerce/hospitality data layers (which import
`from helpers.connection import read_the_query`) resolve to the registry's
shared connect module. Keeps the uploaded layers byte-identical."""
from connect import read_the_query, get_connection, get_cached_connection, is_dev, snow_date  # noqa: F401
