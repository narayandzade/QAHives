# QAHives

**Functional QA, automated.**

QAHives is a web platform for running functional QA tests on your websites. Add a project, pick the checks you want, start a run, and watch it live in a browser view. When it finishes, download the report or email it to your team.

Built by SupportHives with FastAPI, Playwright and pytest.

## Features

- **Projects:** add each site with its URL, environment and settings. Each project keeps its own list of checks.
- **Test case catalog:** 51 ready-made checks across five groups, stored in the database and editable from the UI.
- **Auto-discovery:** finds a site's pages, form selectors, captcha and shop flow (product, cart, checkout, payment), so a new site works with little setup.
- **Background runs:** runs are queued and executed by a worker, so you can leave the page and come back.
- **Live view:** see the browser, the current page and each result as the run progresses.
- **Reports:** download a run as PDF, Word or Excel, with key findings, a summary by group and an optional remark.
- **Email reports:** send the report to one or more addresses with the formats you choose.
- **Settings page:** configure SMTP and other options without editing files.

## Test groups

| Group | Pointers | Covers |
|---|---|---|
| Login | LOG-01 to LOG-07 | page load, valid and invalid login, captcha, logout |
| Register | REG-01 to REG-12 | validation, duplicate email, captcha, verification email and link |
| Contact | CON-01 to CON-09 | validation, captcha, submission, notification and acknowledgement emails |
| Cart | CRT-01 to CRT-13 | add, change quantity, remove, coupon, persistence, double clicks |
| Products | PRD-01 to PRD-10 | listing, detail, price, search, sort, pagination, variants, out of stock |

## Tech stack

- **Backend:** FastAPI, SQLAlchemy, Alembic, Jinja2
- **Database:** MySQL (via PyMySQL)
- **Testing:** Playwright and pytest
- **Reports:** ReportLab (PDF), python-docx (Word), openpyxl (Excel)
- **Frontend:** Bootstrap 5, Bootstrap Icons, SweetAlert2

## Getting started

Requires Python 3.12 or newer and a MySQL database.

```bash
python -m venv venv
source venv/bin/activate
pip install -e ".[tests]"
playwright install chromium
```

Create a `.env` file in the project root:

```env
DATABASE_URL=mysql+pymysql://user:password@localhost:3306/qahives
```

Run the database migrations and start the app:

```bash
alembic upgrade head
uvicorn app.main:app --reload
```

Open http://localhost:8000. The test case catalog is seeded on first start, and the background worker starts with the app.

## Using QAHives

1. Open **Projects** and click **New project**. Enter the site URL and choose the checks to run.
2. Click **Run**. The run page shows the live browser, progress and results.
3. When the run finishes, use **Report** to download PDF, Word or Excel, add a remark, or email the report.
4. Add the SMTP host and sender in **Settings** before sending email.

## Project structure

```text
app/
  core/       configuration, database, seed data
  models/     SQLAlchemy models
  schemas/    test pointers and site configuration
  services/   discovery, worker, runner, reports, export, mailer
  web/        routes, templates and static files
alembic/      database migrations
tests/
  suite/      auth, contact and product test suites
  helpers/    forms, mailbox, shop flow and user helpers
  plugins/    pytest reporter used by the live view
```

## Optional test settings

Some tests read environment variables. The common ones:

| Variable | Purpose |
|---|---|
| `QA_USER_EMAIL`, `QA_USER_PASSWORD` | customer login used by the login and cart tests |
| `QA_MAIL_MODE`, `QA_MAILPIT_API_URL` | read test emails through Mailpit |
| `QA_IMAP_HOST`, `QA_IMAP_USER`, `QA_IMAP_PASSWORD` | read test emails through IMAP |
| `QA_HCAPTCHA_TEST_MODE` | use hCaptcha test keys on registration |
| `QA_COUPON_CODE` | coupon used by the cart coupon test |

## License

Add your license here.