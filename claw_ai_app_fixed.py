import streamlit as st
import pandas as pd
import requests
import re
from bs4 import BeautifulSoup
from urllib.parse import quote, urlparse
from pathlib import Path

st.set_page_config(page_title="Claw.ai Lead Bot", layout="wide")
st.title("🦾 Claw.ai Fitness Coach Lead Bot")
st.caption("USA + Australia • public business data • manual qualification • no outreach sending")

DEFAULT_WEB_APP_URL = "https://script.google.com/macros/s/AKfycbxWCKn-I_Lw0fnEV4eo4qv3ZeWPe1vowhgSWSvdMPwhg3aO_7GtCyhNX091fh5tq3Drvg/exec"

cols = [
    "Name", "Business", "Country", "Official Website",
    "Personal LinkedIn URL", "Public Business Email",
    "Email Source URL", "LinkedIn Activity Confirmed",
    "Independent Owner Confirmed", "Website Coaching Offer Confirmed",
    "Qualified", "Qualification Notes", "Found Date"
]

dbfile = Path("leads.csv")

with st.sidebar:
    st.header("Google Sheets CRM Sync")
    web_app_url = st.text_input(
        "Apps Script Web App URL",
        value=DEFAULT_WEB_APP_URL
    )
    api_key = st.text_input(
        "API Key",
        type="password",
        help="Enter the API key configured in your Apps Script project."
    )
    st.caption("Only qualified leads are sent to Google Sheets.")

COUNTRIES = ["USA", "Australia"]

CATEGORIES = [
    "online fitness coaching",
    "personal training",
    "strength and conditioning coach",
    "nutrition coaching",
    "weight loss and body recomposition coaching",
    "bodybuilding coach",
    "health and wellness fitness coach",
    "lifestyle and habit fitness coaching",
    "mindset coach for fitness"
]


def load():
    return pd.read_csv(dbfile).fillna("") if dbfile.exists() else pd.DataFrame(columns=cols)


def search(q, n):
    """Search DuckDuckGo HTML/Lite and Bing, with fallback parsing."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    }
    endpoints = [
        ("https://html.duckduckgo.com/html/?q=" + quote(q), "ddg"),
        ("https://lite.duckduckgo.com/lite/?q=" + quote(q), "ddg_lite"),
        ("https://www.bing.com/search?q=" + quote(q), "bing"),
    ]
    last_error = None

    for endpoint, engine in endpoints:
        try:
            response = requests.get(endpoint, headers=headers, timeout=20)
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "html.parser")
            results = []

            if engine == "ddg":
                for a in soup.select("a.result__a"):
                    parent = a.find_parent(class_="result")
                    snippet = parent.select_one(".result__snippet") if parent else None
                    title, href = a.get_text(" ", strip=True), a.get("href", "")
                    summary = snippet.get_text(" ", strip=True) if snippet else ""
                    if title and href:
                        results.append((title, href, summary))

            elif engine == "ddg_lite":
                for row in soup.select("tr"):
                    a = row.select_one("a.result-link")
                    if not a:
                        continue
                    title, href = a.get_text(" ", strip=True), a.get("href", "")
                    next_row = row.find_next_sibling("tr")
                    summary = next_row.get_text(" ", strip=True) if next_row else ""
                    if title and href:
                        results.append((title, href, summary))

            else:
                for item in soup.select("li.b_algo"):
                    a = item.select_one("h2 a")
                    snippet = item.select_one(".b_caption p, p")
                    if a:
                        title, href = a.get_text(" ", strip=True), a.get("href", "")
                        summary = snippet.get_text(" ", strip=True) if snippet else ""
                        if title and href:
                            results.append((title, href, summary))

            unique, seen_urls = [], set()
            for title, href, summary in results:
                if not href.startswith("http"):
                    continue
                host = urlparse(href).netloc.lower()
                if any(domain in host for domain in ("duckduckgo.com", "bing.com")):
                    continue
                normalized = href.split("#")[0].rstrip("/").lower()
                if normalized in seen_urls:
                    continue
                seen_urls.add(normalized)
                unique.append((title, href, summary))
                if len(unique) >= n:
                    break
            if unique:
                return unique

        except Exception as error:
            last_error = error

    if last_error:
        raise RuntimeError(
            "All public search providers failed or blocked the request. "
            f"Last error: {last_error}"
        )
    return []


def inspect(url, title, snippet):
    try:
        response = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=15
        )
        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")
        text = soup.get_text(" ", strip=True)

        emails = sorted(set(
            re.findall(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", response.text)
        ))

        linkedin = [
            a.get("href", "")
            for a in soup.find_all("a", href=True)
            if "linkedin.com/in/" in a.get("href", "").lower()
        ]

        terms = [
            "personal training", "personal trainer",
            "fitness coach", "online coaching",
            "strength coach", "nutrition coaching",
            "fitness coaching", "weight loss coaching",
            "body recomposition", "1:1 coaching"
        ]

        coaching_match = any(
            term in (title + " " + snippet + " " + text).lower()
            for term in terms
        )

        email = next(
            (
                e for e in emails
                if not any(
                    blocked in e.lower()
                    for blocked in ["example.com", "wixpress", "sentry.io"]
                )
            ),
            ""
        )

        personal_linkedin = linkedin[0] if linkedin else ""

        return response.url, coaching_match, email, personal_linkedin

    except Exception:
        return url, False, "", ""


st.subheader("1. Discover candidates")

with st.form("search_candidates"):
    country = st.selectbox("Target country", COUNTRIES, index=0)

    default_query = (
        f"independent fitness coach {country} "
        "online coaching personal trainer business website"
    )

    query = st.text_input("Search phrase", default_query)
    result_count = st.slider("Results", 3, 12, 6)

    search_clicked = st.form_submit_button("Search public web")


if search_clicked:
    with st.spinner("Searching public pages…"):
        found = []

        try:
            for title, url, snippet in search(query, result_count):
                if "linkedin.com" in urlparse(url).netloc.lower():
                    continue

                website, coaching_match, email, linkedin_url = inspect(
                    url, title, snippet
                )

                if coaching_match:
                    row = [
                        title,
                        title,
                        country,
                        website,
                        linkedin_url,
                        email,
                        website,
                        "No",
                        "No",
                        "Yes",
                        "Pending Review",
                        (
                            "Bot detected coaching terms. Manually verify "
                            "independent ownership, personal LinkedIn "
                            "and visible activity."
                        ),
                        pd.Timestamp.now().strftime("%Y-%m-%d")
                    ]

                    found.append(dict(zip(cols, row)))

            st.session_state["candidates"] = pd.DataFrame(found, columns=cols)
            if found:
                st.success(f"Found {len(found)} candidates; qualify them manually.")
            else:
                st.warning(
                    "Search completed, but no pages matched the coaching checks. "
                    "Try a broader phrase such as online personal trainer fitness "
                    "coaching. Search engines may also temporarily limit requests."
                )

        except Exception as error:
            st.error(f"Search error/rate limit: {error}")


candidates = st.session_state.get(
    "candidates",
    pd.DataFrame(columns=cols)
)

st.subheader("2. Verify required criteria")

st.write(
    "Confirm independent business ownership, a working official coaching "
    "website, a direct personal LinkedIn profile, and visible LinkedIn "
    "activity. Mark Qualified only when all checks are confirmed."
)

if not candidates.empty:
    edited = st.data_editor(
        candidates,
        num_rows="dynamic",
        use_container_width=True,
        column_config={
            "LinkedIn Activity Confirmed":
                st.column_config.SelectboxColumn(options=["No", "Yes"]),
            "Independent Owner Confirmed":
                st.column_config.SelectboxColumn(options=["No", "Yes"]),
            "Website Coaching Offer Confirmed":
                st.column_config.SelectboxColumn(options=["No", "Yes"]),
            "Qualified":
                st.column_config.SelectboxColumn(
                    options=["Pending Review", "Qualified", "Rejected"]
                ),
        }
    )

    if st.button(
        "Save qualified non-duplicates and sync to Google Sheets",
        type="primary"
    ):
        old = load()

        seen = set(
            (
                str(link).lower().strip(),
                str(email).lower().strip()
            )
            for link, email in zip(
                old["Personal LinkedIn URL"],
                old["Public Business Email"]
            )
        )

        to_add = []

        for _, row in edited.iterrows():
            linkedin_url = str(
                row["Personal LinkedIn URL"]
            ).lower().strip()

            email = str(
                row["Public Business Email"]
            ).lower().strip()

            key = (linkedin_url, email)

            criteria_pass = (
                row["LinkedIn Activity Confirmed"] == "Yes"
                and row["Independent Owner Confirmed"] == "Yes"
                and row["Website Coaching Offer Confirmed"] == "Yes"
                and row["Qualified"] == "Qualified"
                and bool(linkedin_url)
                and "linkedin.com/in/" in linkedin_url
            )

            if criteria_pass and key not in seen:
                to_add.append(row.to_dict())
                seen.add(key)

        if not to_add:
            st.warning(
                "No leads passed all required checks, or the leads are "
                "duplicates. A direct personal LinkedIn URL is mandatory."
            )

        else:
            new_df = pd.DataFrame(to_add, columns=cols)

            pd.concat(
                [old, new_df],
                ignore_index=True
            ).to_csv(dbfile, index=False)

            st.success(
                f"Saved {len(to_add)} qualified lead(s) to local leads.csv."
            )

            if not web_app_url.strip() or not api_key.strip():
                st.warning(
                    "Local save succeeded, but Google Sheets sync was skipped. "
                    "Enter the Apps Script URL and API key in the sidebar."
                )

            else:
                synced, failed = 0, []

                for lead in to_add:
                    crm_lead = {
                        "Prospect": str(lead.get("Name", "")),
                        "Business": str(lead.get("Business", "")),
                        "Country": str(lead.get("Country", "")),
                        "contact link": str(
                            lead.get("Personal LinkedIn URL", "")
                        ),
                        "Priority": "Potential prospect",
                        "Outreach channel": "LinkedIn",
                        "Status": "Not contacted",
                        "Reply status": "Awaiting",
                        "Submission date": str(
                            lead.get("Found Date", "")
                        ),
                        "Follow up date": "",
                        "Email sent": "",
                    }

                    try:
                        response = requests.post(
                            web_app_url.strip(),
                            json={
                                "key": api_key.strip(),
                                "action": "add",
                                "lead": crm_lead
                            },
                            timeout=25
                        )

                        response.raise_for_status()
                        result = response.json()

                        if result.get("success"):
                            synced += 1
                        else:
                            failed.append(
                                f"{lead.get('Name', 'Lead')}: "
                                f"{result.get('message', 'API returned success=false')}"
                            )

                    except Exception as error:
                        failed.append(
                            f"{lead.get('Name', 'Lead')}: {error}"
                        )

                if synced:
                    st.success(
                        f"Google Sheets sync succeeded for {synced} lead(s). "
                        "Check your CRM tab."
                    )

                if failed:
                    st.error(
                        "Some syncs failed: " + " | ".join(failed)
                    )

else:
    st.info("Search to discover candidates.")


st.subheader("3. Saved leads")

current_df = load()

st.metric("Records", len(current_df))

st.dataframe(
    current_df,
    use_container_width=True,
    hide_index=True
)

st.download_button(
    "Export CSV",
    current_df.to_csv(index=False).encode("utf-8-sig"),
    "claw_ai_leads.csv",
    "text/csv"
)

st.caption(
    "Starter: searches public web pages and extracts publicly displayed "
    "business contact details. It does not scrape LinkedIn behind login "
    "or send outreach. Qualified leads can be synced to the Google Sheets CRM."
)
