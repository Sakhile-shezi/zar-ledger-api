# ZAR Ledger

A web app and REST API for tracking spending in any currency. Each transaction is converted
to South African rand at the rate for the day it was spent, and marked if that
day was a South African public holiday.

**Live site:** <https://zar-ledger-api.onrender.com> (the first visit can take up to a minute while the free server wakes up)

![The transactions page, with a form for adding spending and a list with rand totals](docs/screenshot.png)

Built with Django and Django REST Framework.

## Features

- Simple pages to add, edit and delete spending, with monthly totals
- Reads amounts however people type them, such as `1250.50`, `1 250,50` or `R1,250.50`
- Converts to rand using rates from [Frankfurter](https://frankfurter.dev)
- Flags public holidays using [Nager.Date](https://date.nager.at)
- Totals by category, and for public holidays versus ordinary days
- Filters by date range, currency, category and holiday
- Sign-up with a welcome email, and limits on repeated attempts
- A profile page to change your details and password
- Admins can email everyone, or the people they pick
- JWT login for API clients, session login for the browser
- Each user sees only their own transactions
- Interactive API docs

Neither external API needs a key. Lookups are cached, and an outage returns a
clear `503` instead of saving a transaction without its rate or holiday check.

## Getting started

Needs Python 3.12 or newer.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env             # Also works in PowerShell
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Then open:

- <http://127.0.0.1:8000/> to sign up or log in
- <http://127.0.0.1:8000/api/docs/> for the API docs
- <http://127.0.0.1:8000/api/transactions/> to try the API in the browser
- <http://127.0.0.1:8000/admin/> to manage users

## API endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/auth/register/` | Create an account |
| POST | `/api/auth/token/` | Get access and refresh tokens |
| POST | `/api/auth/token/refresh/` | Get a new access token |
| GET, POST | `/api/transactions/` | List or create transactions |
| GET, PUT, PATCH, DELETE | `/api/transactions/{id}/` | Read, change or delete one |
| GET | `/api/analytics/summary/` | Rand totals |

The list and the summary accept the same filters: `currency`, `category`,
`is_public_holiday`, `spent_on`, `spent_on__gte` and `spent_on__lte`. For example:

```
/api/analytics/summary/?spent_on__gte=2026-12-01&spent_on__lte=2026-12-31
```

Lists return 50 transactions per page. Use `?page=2` for the next page.

## Example

Get a token:

```bash
curl -X POST http://127.0.0.1:8000/api/auth/token/ \
  -H "Content-Type: application/json" \
  -d '{"username": "you", "password": "your-password"}'
```

Create a transaction:

```bash
curl -X POST http://127.0.0.1:8000/api/transactions/ \
  -H "Authorization: Bearer <access token>" \
  -H "Content-Type: application/json" \
  -d '{"amount": "25.00", "currency": "USD", "category": "Software", "description": "Cloud hosting", "spent_on": "2026-12-16"}'
```

Response:

```json
{
  "id": 1,
  "amount": "25.00",
  "currency": "USD",
  "exchange_rate": "17.629600",
  "zar_amount": "440.74",
  "category": "Software",
  "description": "Cloud hosting",
  "spent_on": "2026-12-16",
  "is_public_holiday": true,
  "holiday_name": "Day of Reconciliation",
  "created_at": "2026-12-27T15:43:46.409914+02:00"
}
```

## Postman

Import both files from the [postman](postman) folder and select the
**ZAR Ledger Local** environment. Fill in `username` and `password`, then run
**Obtain JWT Token** first. The token is saved for the other requests.

## Tests

```bash
pip install -r requirements-dev.txt
python manage.py test
ruff check .
```

The tests replace both external APIs, so they run offline. GitHub Actions runs
them on every push.

## Deploying to Render

The app runs on [Render](https://render.com), with its database on
[Neon](https://neon.com) and emails sent through
[Brevo](https://www.brevo.com).

1. Create a Neon project and copy its connection string with connection pooling off.
2. In Brevo, verify a sender address and create an API key.
3. Push the project to GitHub.
4. In Render, choose **New > Blueprint**, select the repository and fill in the values it asks for.

Without a Brevo key the app still works, but sends no emails.

## Project layout

```
config/            Settings and top-level URLs
accounts/          Home, sign-up and profile pages, login and emails
templates/         The site menu and shared page parts
static/            Styles, scripts and the font
ledger/
  models.py        The Transaction model
  serializers.py   Input validation and output format
  services.py      Exchange-rate and holiday lookups
  filters.py       Filters shared by the list and the summary
  views.py         API endpoints
  pages.py         The web pages
  forms.py         The spending form and how amounts are read
  tests/           Test suite
```

## Configuration

Settings are read from environment variables or `.env`. See
[.env.example](.env.example). Debug is off by default, and the app won't start
without `DJANGO_SECRET_KEY` unless debug is on.
