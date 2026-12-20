# Pata Pre-Loved: second-hand marketplace

Flask + SQLite. Accounts, listings with photos, search and filters, favourites, buyer-seller messaging, mark-as-sold, reporting.

## Run
    pip install -r requirements.txt
    python seed.py          # optional demo data (logins: wanjiku@example.com / password123)
    SECRET_KEY=change-me python app.py     # http://localhost:5000

## Production
    pip install gunicorn
    SECRET_KEY=<long random string> gunicorn -w 3 -b 127.0.0.1:8000 app:app
Put Nginx with HTTPS in front. Back up `market.db` and `static/uploads/`.

## Notes
- Prices are whole KES; towns are listed in `app.py` (LOCATIONS), categories in CATEGORIES.
- Phone numbers are revealed only to logged-in users.
- CSRF protection on all POST forms; passwords hashed; uploads checked by extension and file signature.
- Next steps: M-Pesa (Daraja) for promoted listings, email notifications, admin page for the `reports` table.
