"""Provider data from request to page.

raw        the archive of answers exactly as they were sent, with hashes and history
client     downloads: one at a time, inside the provider's limits, with retries that know when to stop
plan       what is missing, in which order to get it, and what it will cost
partition  high-rate answers -> one Parquet file per session, one driver in memory at a time
coverage   what the archive really holds, per season, meeting, session, driver, endpoint and channel
checks     deep checks of every race, with known exceptions named
"""
