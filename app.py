import streamlit as st
import pandas as pd
import requests, re, time
from bs4 import BeautifulSoup
from urllib.parse import quote, urlparse, parse_qs
from pathlib import Path

st.set_page_config(page_title="Claw.ai Lead Bot", layout="wide")
st.title("🦾 Claw.ai Fitness Coach Lead Bot")
st.caption("Australia only • public business data • review before qualification • no outreach sending")

cols = ["Name", "Business", "Country", "Official Website", "Personal LinkedIn URL", "Public Business Email", "Email Source URL", "LinkedIn Activity Confirmed", "Independent Owner Confirmed", "Website Coaching Offer Confirmed", "Qualified", "Qualification Notes", "Found Date"]
dbfile = Path("leads.csv")

CATEGORIES = [
    "online fitness coaching", "personal training", "strength and conditioning coach",
    "nutrition coaching", "weight loss and body recomposition coaching",
    "bodybuilding coach", "health and wellness fitness coach",
    "lifestyle and habit fitness coaching", "mindset coach for fitness"
]


def load():
    if dbfile.exists():
        try:
            df = pd.read_csv(dbfile).fillna("")
            # Preserve older CRM columns and records, but ensure the current fields exist.
            for c in cols:
                if c not in df.columns:
                    df[c] = ""
            return df
        except Exception as e:
            st.warning(f"Could not read leads.csv: {e}")
    return pd.DataFrame(columns=cols)


def unwrap_ddg(url):
    parsed = urlparse(url)
    if parsed.hostname and parsed.hostname.endswith("duckduckgo.com"):
        target = parse_qs(parsed.query).get("uddg", [""])[0]
        return target or ""
    return url


def search_one(query, limit):
    """Search public web with DDGS library; use DDG HTML fallback if library is absent."""
    rows = []
    try:
        from ddgs import DDGS
        with DDGS() as client:
            results = client.text(query, max_results=limit, region="au-en")
        for item in results or []:
            title = str(item.get("title", "")).strip()
            url = str(item.get("href") or item.get("url") or "").strip()
            snippet = str(item.get("body") or item.get("snippet") or "").strip()
            url = unwrap_ddg(url)
            if title and url:
                rows.append((title, url, snippet))
        return rows, "DDGS"
    except ImportError:
        # This fallback is deliberately explicit; static HTML selectors can change or be blocked.
        response = requests.get(
            "https://html.duckduckgo.com/html/?q=" + quote(query),
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"},
            timeout=20,
        )
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        for a in soup.select("a.result__a")[:limit]:
            parent = a.find_parent(class_="result")
            snippet_node = parent.select_one(".result__snippet") if parent else None
            url = unwrap_ddg(a.get("href", ""))
            if a.get_text(" ", strip=True) and url:
                rows.append((a.get_text(" ", strip=True), url, snippet_node.get_text(" ", strip=True) if snippet_node else ""))
        if not rows:
            page_text = soup.get_text(" ", strip=True).lower()
            if "captcha" in page_text or "anomaly" in page_text or "challenge" in page_text:
                raise RuntimeError("DuckDuckGo returned a challenge/rate-limit page. Wait and retry, or install ddgs.")
        return rows, "DuckDuckGo HTML fallback"


def search_many(base_query, max_results):
    """Fan out across related Australian category queries, deduplicate by domain."""
    queries = [f"{base_query} Australia independent business owner {category}" for category in CATEGORIES]
    collected, seen = [], set()
    providers, errors = set(), []
    per_query = max(3, min(5, max_results))
    for query in queries:
        if len(collected) >= max_results:
            break
        try:
            results, provider = search_one(query, per_query)
            providers.add(provider)
            for title, url, snippet in results:
                parsed = urlparse(url)
                host = (parsed.hostname or "").lower()
                if not host or "linkedin.com" in host:
                    continue
                host = host.removeprefix("www.")
                if host in seen:
                    continue
                seen.add(host)
                collected.append((title, url, snippet, query))
                if len(collected) >= max_results:
                    break
            time.sleep(0.8)  # modest pacing for free public search
        except Exception as e:
            errors.append(f"{query}: {e}")
    return collected, ", ".join(sorted(providers)), errors


def inspect(url, title, snippet):
    try:
        response = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (compatible; Claw.aiLeadResearch/1.0)"}, timeout=(5, 15), allow_redirects=True)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        page_text = soup.get_text(" ", strip=True)
        all_text = (title + " " + snippet + " " + page_text).lower()
        email_matches = sorted(set(re.findall(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", response.text)))
        emails = [e for e in email_matches if not any(bad in e.lower() for bad in ["example.com", "wixpress", "sentry.io", "wordpress.org"])]
        linkedin = []
        for a in soup.find_all("a", href=True):
            href = a.get("href", "").strip()
            if "linkedin.com/in/" in href.lower():
                linkedin.append(href)
        terms = ["personal training", "personal trainer", "fitness coach", "online coaching", "strength coach", "nutrition coaching", "fitness coaching", "weight loss coaching", "body recomposition", "1:1 coaching", "one-on-one coaching", "bodybuilding coach", "conditioning coach"]
        coaching_match = any(term in all_text for term in terms)
        email = emails[0] if emails else ""
        return response.url, coaching_match, email, linkedin[0] if linkedin else "", ""
    except Exception as e:
        return url, False, "", "", str(e)


st.subheader("1. Discover candidates")
with st.form("query"):
    q = st.text_input("Search phrase", "independent fitness coach Australia online coaching")
    n = st.slider("Maximum unique websites to inspect", 3, 30, 12)
    go = st.form_submit_button("Search public web")

if go:
    found = []
    errors = []
    with st.spinner("Searching multiple Australian fitness-coaching categories and checking public websites…"):
        try:
            hits, provider, search_errors = search_many(q.strip(), n)
            errors.extend(search_errors)
            for title, url, snippet, query_used in hits:
                website, match, email, li, inspect_error = inspect(url, title, snippet)
                if inspect_error:
                    errors.append(f"Website check failed ({url}): {inspect_error}")
                if match:
                    found.append(dict(zip(cols, [title, title, "Australia", website, li, email, website, "No", "No", "Pending Review", "Pending Review", "Coaching wording detected. Manually confirm owner, official offer, direct LinkedIn profile and recent visible activity.", pd.Timestamp.now().strftime("%Y-%m-%d")])))
            st.session_state["candidates"] = pd.DataFrame(found, columns=cols)
            st.success(f"Search provider: {provider or 'not identified'} • Inspected {len(hits)} unique websites • Found {len(found)} coaching-related candidates.")
            if not found:
                st.warning("No candidates matched the website text check. This is not proof that no prospects exist; results may be limited or websites may block access.")
            if errors:
                with st.expander(f"Search/check messages ({len(errors)})"):
                    for msg in errors[:20]:
                        st.write("• " + msg)
        except Exception as e:
            st.error(f"Search failed: {e}")

candidates = st.session_state.get("candidates", pd.DataFrame(columns=cols))
st.subheader("2. Verify required criteria")
st.write("Confirm all three mandatory checks manually: independent owner actively running their own coaching business; working official website clearly offering fitness coaching; direct personal LinkedIn profile with visible posts/activity. A public business email is a contact detail, not a qualification criterion.")
if not candidates.empty:
    edit = st.data_editor(candidates, num_rows="dynamic", use_container_width=True, column_config={
        "LinkedIn Activity Confirmed": st.column_config.SelectboxColumn(options=["No", "Yes"]),
        "Independent Owner Confirmed": st.column_config.SelectboxColumn(options=["No", "Yes"]),
        "Website Coaching Offer Confirmed": st.column_config.SelectboxColumn(options=["Pending Review", "No", "Yes"]),
        "Qualified": st.column_config.SelectboxColumn(options=["Pending Review", "Qualified", "Rejected"]),
    })
    if st.button("Save qualified non-duplicates", type="primary"):
        old = load()
        seen = set()
        for _, row in old.iterrows():
            li_key = str(row.get("Personal LinkedIn URL", "")).lower().strip()
            email_key = str(row.get("Public Business Email", "")).lower().strip()
            website_key = str(row.get("Official Website", "")).lower().strip()
            seen.add((li_key, email_key, website_key))
        add = []
        for _, row in edit.iterrows():
            li_key = str(row.get("Personal LinkedIn URL", "")).lower().strip()
            email_key = str(row.get("Public Business Email", "")).lower().strip()
            website_key = str(row.get("Official Website", "")).lower().strip()
            key = (li_key, email_key, website_key)
            if row["LinkedIn Activity Confirmed"] == "Yes" and row["Independent Owner Confirmed"] == "Yes" and row["Website Coaching Offer Confirmed"] == "Yes" and row["Qualified"] == "Qualified" and (li_key or email_key or website_key) and key not in seen:
                add.append(row.to_dict())
                seen.add(key)
        if add:
            updated = pd.concat([old, pd.DataFrame(add, columns=cols)], ignore_index=True)
            updated.to_csv(dbfile, index=False)
            st.success(f"Saved {len(add)} qualified new lead(s).")
        else:
            st.warning("No new candidates passed all three checks, or they were duplicates.")
else:
    st.info("Run a public-web search to populate candidate rows.")

st.subheader("3. Saved leads")
df = load()
st.metric("Records", len(df))
st.dataframe(df, use_container_width=True, hide_index=True)
st.download_button("Export CSV", df.to_csv(index=False).encode("utf-8-sig"), "claw_ai_leads.csv", "text/csv")
st.caption("Starter version: public web search and publicly displayed business contact extraction. Does not log into LinkedIn, automate outreach, or sync Google Sheets. Export CSV for your CRM.")
