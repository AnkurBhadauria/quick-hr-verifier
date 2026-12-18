# Quick — HR Mail Finder, Directory & Cold Mailer

A local web application and Python pipeline built for discovering and verifying HR/recruiting email addresses, browsing company/executive directories, tracking search history, and sending low-bounce outreach.

## Key Features
1. **Company HR Discovery**: Discovers a company's domain suffix and public email patterns via Google search, then finds HR / Recruiting contacts with direct LinkedIn profile links (`linkedin_url`). Optionally pass the company LinkedIn page URL (`company_linkedin_url`) to improve accuracy.
2. **Direct HR LinkedIn Profile Lookup**: Switch to **By HR LinkedIn Profile URL** in the Web UI (or use `--hr-linkedin` in CLI) to resolve a specific HR profile URL, infer company/domain if needed, and test all corporate email combinations.
3. **Local Email Verification & Bounce Guard**: Runs RFC syntax checks, DNS MX/SPF/DMARC inspection, double-probe catch-all detection, greylist retry, and live SMTP `RCPT TO` probing alongside public-web verification for catch-all or port-25-blocked networks.
4. **Merged Directory & Cold Mailer**: Browse indexed companies/executives CSV directories, queue verified contacts straight into the Cold Mailer with resume attachments and suppression protection, and sync or copy search history to Google Sheets.

---

## Setup

### 1. Create virtual environment & install dependencies

```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
```

### 2. Configure a Google Search API key

Copy `.env.example` to `.env` and fill in **one** supported Google Search API provider:

- **Serper.dev** (`SERPER_API_KEY`) — recommended
- **SerpAPI** (`SERPAPI_API_KEY`)
- **Google Custom Search JSON API** (`GOOGLE_CSE_API_KEY` + `GOOGLE_CSE_CX`)

Alternatively, you can click **Search API** in the Web UI and enter a key for your browser session without writing it to disk.

### 3. Run the Web UI

```powershell
.\.venv\Scripts\python.exe run.py
```

Then open `http://127.0.0.1:8000` in your browser.

### Optional CLI mode

```powershell
# Find and verify company HRs
.\.venv\Scripts\python.exe run.py --company "Stripe" --min-hr 10 --csv stripe_hrs.csv

# Look up and test all combinations for a direct HR LinkedIn profile URL
.\.venv\Scripts\python.exe run.py --hr-linkedin "https://www.linkedin.com/in/example" --only-direct-hr
```

---

## Notes on Local SMTP Verification

- **Outbound Port 25**: Direct SMTP `RCPT TO` probing uses TCP port 25. Many residential ISPs and corporate Wi-Fi networks block outbound port 25. If port 25 is blocked, the pipeline detects it during the domain check (`Port 25: Blocked`), falls back to public-web verification + pattern ranking, and avoids hanging.
- **Catch-All Mail Servers**: Some corporate mail servers return `250 OK` for every address, including random nonexistent mailboxes. The verifier probes random nonexistent mailboxes first so catch-all domains are flagged accurately rather than falsely marked `Valid`.

## Running Tests

```powershell
.\.venv\Scripts\pytest.exe -v
```
