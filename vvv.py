# stock_news_app.py
"""
Streamlit app: Fetch Google News RSS for stock/news queries and show items from the last 7 days.
Requirements (install via pip):
 pip install streamlit feedparser pandas python-dateutil requests

Run:
 streamlit run stock_news_app.py
"""

import streamlit as st
import feedparser
import pandas as pd
from datetime import datetime, timedelta, timezone
from dateutil import parser as dateparser
import urllib.parse
import requests
import io

# --- Helpers ---
def build_google_news_rss_url(query: str, language: str="en-US", region: str="US"):
    """
    Build a Google News RSS search URL.
    Example: https://news.google.com/rss/search?q=apple+stock
    """
    base = "https://news.google.com/rss/search"
    params = {"q": query}
    # Constructed as: base + "?q=" + urlencode(query)
    return f"{base}?{urllib.parse.urlencode(params)}"

def fetch_rss_entries(rss_url: str, timeout=10):
    # feedparser can take a URL, but we'll request first to avoid some redirections issues
    try:
        resp = requests.get(rss_url, headers={"User-Agent":"Mozilla/5.0"}, timeout=timeout)
        resp.raise_for_status()
        feed = feedparser.parse(resp.content)
        return feed.entries
    except Exception as e:
        st.error(f"Error fetching feed: {e}")
        return []

def parse_entry_to_row(entry):
    # entry.title often contains "Headline - Source"
    title = entry.get("title", "")
    link = entry.get("link", "")
    # published / published_parsed may or may not exist; use dateutil to parse when needed
    published = entry.get("published") or entry.get("pubDate") or entry.get("updated") or ""
    try:
        published_dt = dateparser.parse(published) if published else None
    except Exception:
        published_dt = None
    # sometimes source is in entry.source or within title suffix
    source = entry.get("source", {}).get("title") if isinstance(entry.get("source"), dict) else None
    if not source and " - " in title:
        # heuristically split the trailing " - Source" that Google uses
        parts = title.rsplit(" - ", 1)
        if len(parts) == 2:
            title, source = parts[0].strip(), parts[1].strip()

    # summary/description
    summary = entry.get("summary", "") or entry.get("description", "")
    return {
        "title": title,
        "source": source or "",
        "published": published_dt,
        "link": link,
        "summary": summary
    }

def filter_last_n_days(df: pd.DataFrame, n=7):
    cutoff = datetime.now(timezone.utc) - timedelta(days=n)
    if "published" not in df.columns:
        return df
    return df[df["published"].notnull() & (df["published"] >= cutoff)].copy()

# --- Streamlit UI ---
st.set_page_config(page_title="Stock News (Google News RSS) — Last Week", layout="wide")
st.title("Stock / Market News — Google News (last week)")
st.markdown(
    "Fetch Google News search RSS results and show articles from the last 7 days. "
    "Choose `All news` (top market news) or enter tickers/keywords (e.g. `AAPL`, `Tata Motors`, `nifty 50`)."
)

col1, col2 = st.columns([2,1])

with col1:
    mode = st.radio("Mode", ["All (market headlines)", "Search (tickers / keywords)"], index=1)
    query_input = st.text_input("Search terms or comma-separated tickers (if using Search mode)", value="AAPL, TSLA")
    custom_days = st.number_input("Show articles from last N days", min_value=1, max_value=30, value=7)
    max_results = st.slider("Max articles per query (approx)", min_value=5, max_value=200, value=50, step=5)

with col2:
    st.markdown("**Options**")
    show_summaries = st.checkbox("Show summaries / descriptions", value=True)
    show_sources = st.checkbox("Show source column", value=True)
    download_csv = st.checkbox("Show CSV download button", value=True)

# Build list of queries
queries = []
if mode == "All (market headlines)":
    # default "stock market" query (general)
    queries = ["stock market", "stock market news", "markets", "stocks"]
else:
    # parse user input as comma separated terms
    raw = query_input.strip()
    if not raw:
        st.warning("Enter at least one ticker or keyword for Search mode. Example: AAPL, Nifty 50")
    else:
        parts = [p.strip() for p in raw.split(",") if p.strip()]
        # for tickers like AAPL we might also search "AAPL stock" to bias results to finance
        queries = []
        for p in parts:
            if len(p) <= 6 and p.isalnum():
                queries.append(f"{p} stock")
            else:
                queries.append(p)

# run button
if st.button("Fetch news now"):
    all_rows = []
    progress_text = st.empty()
    for i, q in enumerate(queries, start=1):
        progress_text.info(f"Fetching ({i}/{len(queries)}): {q}")
        rss_url = build_google_news_rss_url(q)
        entries = fetch_rss_entries(rss_url)
        for e in entries[:max_results]:
            row = parse_entry_to_row(e)
            row["query"] = q
            all_rows.append(row)

    if not all_rows:
        st.info("No articles found. Try different keywords or increase max articles.")
    else:
        df = pd.DataFrame(all_rows)
        # normalize published to timezone-aware datetimes where possible
        # feedparser sometimes sets published_parsed; we handled parsing above
        df["published"] = pd.to_datetime(df["published"], utc=True)
        df = filter_last_n_days(df, n=custom_days)
        df = df.sort_values(by="published", ascending=False).reset_index(drop=True)

        st.markdown(f"### Results — {len(df)} articles (last {custom_days} days)")
        # show columns
        display_df = df.copy()
        # shorten summaries for table
        if not show_summaries:
            display_df = display_df.drop(columns=["summary"], errors="ignore")
        # optionally hide source column
        if not show_sources:
            display_df = display_df.drop(columns=["source"], errors="ignore")

        # present as a table with clickable links
        def make_clickable(row):
            link = row["link"]
            title = row["title"]
            return f'<a href="{link}" target="_blank">{st.components.v1.html("") or title}</a>'

        # Use st.markdown rows with links because DataFrame clickable links require html setting
        for idx, r in df.iterrows():
            pub = r["published"].strftime("%Y-%m-%d %H:%M %Z") if pd.notnull(r["published"]) else ""
            st.markdown(f'**[{r["title"]}]({r["link"]})**  ')
            meta = []
            if r.get("source"):
                meta.append(f"Source: {r['source']}")
            meta.append(f"Published: {pub}")
            meta.append(f"Query: {r.get('query','')}")
            st.caption(" · ".join(meta))
            if show_summaries and r.get("summary"):
                st.write(r["summary"])
            st.write("---")

        if download_csv:
            csv_buffer = io.StringIO()
            df.to_csv(csv_buffer, index=False)
            csv_bytes = csv_buffer.getvalue().encode("utf-8")
            st.download_button(
                label="Download results as CSV",
                data=csv_bytes,
                file_name="stock_news_last_week.csv",
                mime="text/csv"
            )

    progress_text.empty()

# Extra: show example RSS URL and instruction
st.sidebar.header("How it works")
st.sidebar.markdown(
    "This app constructs a Google News RSS URL per query (e.g. `https://news.google.com/rss/search?q=apple+stock`), "
    "fetches the feed, parses items, and filters by published date (last N days)."
)
st.sidebar.markdown("References: Google News RSS usage & examples.")
