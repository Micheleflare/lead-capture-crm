"""Lead capture app: a funding application form that validates, scores,
de-duplicates and stores leads, then pushes them to a CRM."""

from __future__ import annotations

import csv
import hmac
import io
import os
from functools import wraps

from flask import (
    Flask, Response, abort, flash, jsonify, redirect, render_template, request, url_for,
)

from . import db
from .crm import CRMClient
from .validation import PRODUCTS, score_lead, validate_lead


def create_app(config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-only-change-me"),
        DATABASE=os.environ.get("DATABASE", os.path.join(app.instance_path, "leads.db")),
        CRM_WEBHOOK_URL=os.environ.get("CRM_WEBHOOK_URL"),
        CRM_API_KEY=os.environ.get("CRM_API_KEY"),
        ADMIN_USER=os.environ.get("ADMIN_USER", "admin"),
        ADMIN_PASSWORD=os.environ.get("ADMIN_PASSWORD"),
        DEDUPE_DAYS=int(os.environ.get("DEDUPE_DAYS", "30")),
        MAX_CONTENT_LENGTH=64 * 1024,
    )
    if config:
        app.config.update(config)
    os.makedirs(app.instance_path, exist_ok=True)

    app.teardown_appcontext(db.close_db)
    with app.app_context():
        db.init_db()

    def crm() -> CRMClient:
        return app.config.get("CRM_CLIENT") or CRMClient(
            app.config["CRM_WEBHOOK_URL"], app.config["CRM_API_KEY"]
        )

    def capture(form: dict):
        """Shared by the HTML form and the JSON API. Returns (status, payload)."""
        result = validate_lead(form)
        if result.is_spam:
            return "spam", {}
        if not result.ok:
            return "invalid", result.errors
        data = result.data
        dup = db.find_duplicate(data["email"], data["phone"], app.config["DEDUPE_DAYS"])
        if dup:
            return "duplicate", {"lead_id": dup["id"]}
        data["score"] = score_lead(data)
        lead_id = db.insert_lead(data)
        sync = crm().push(dict(db.get_lead(lead_id)))
        db.record_sync(lead_id, sync.ok, sync.status, sync.detail, sync.crm_id)
        return "created", {"lead_id": lead_id, "score": data["score"], "crm_status": sync.status}

    def admin_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            password = app.config["ADMIN_PASSWORD"]
            auth = request.authorization
            if (
                not password
                or not auth
                or not hmac.compare_digest(auth.username or "", app.config["ADMIN_USER"])
                or not hmac.compare_digest(auth.password or "", password)
            ):
                return Response(
                    "Admin login required", 401, {"WWW-Authenticate": 'Basic realm="Leads admin"'}
                )
            return view(*args, **kwargs)

        return wrapped

    @app.get("/")
    def form():
        return render_template("form.html", products=PRODUCTS, values={}, errors={})

    @app.post("/apply")
    def apply():
        status, payload = capture(request.form.to_dict())
        if status == "invalid":
            return (
                render_template("form.html", products=PRODUCTS, values=request.form, errors=payload),
                422,
            )
        # Spam and duplicates get the same thank-you page: never tip off a bot,
        # and a returning applicant is already in the pipeline.
        return redirect(url_for("thanks"))

    @app.get("/thanks")
    def thanks():
        return render_template("thanks.html")

    @app.post("/api/leads")
    def api_create():
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify(error="Send a JSON object"), 400
        status, payload = capture(body)
        if status == "invalid":
            return jsonify(error="validation_failed", fields=payload), 422
        if status == "duplicate":
            return jsonify(status="duplicate", **payload), 200
        if status == "spam":
            return jsonify(status="accepted"), 202
        return jsonify(status="created", **payload), 201

    @app.get("/admin")
    @admin_required
    def admin():
        status = request.args.get("status")
        if status and status not in ("pending", "synced", "failed", "skipped"):
            abort(400)
        return render_template(
            "admin.html", leads=db.list_leads(status), stats=db.stats(), products=PRODUCTS, status=status
        )

    @app.post("/admin/leads/<int:lead_id>/retry")
    @admin_required
    def retry(lead_id: int):
        lead = db.get_lead(lead_id)
        if lead is None:
            abort(404)
        sync = crm().push(dict(lead))
        db.record_sync(lead_id, sync.ok, sync.status, sync.detail, sync.crm_id)
        flash(f"Lead #{lead_id}: {sync.status} ({sync.detail})")
        return redirect(url_for("admin"))

    @app.get("/admin/leads.csv")
    @admin_required
    def export_csv():
        rows = db.list_leads(limit=100_000)
        buf = io.StringIO()
        writer = csv.writer(buf)
        cols = rows[0].keys() if rows else list(db.FIELDS)
        writer.writerow(cols)
        for row in rows:
            # Prefix cells that spreadsheet apps would run as formulas.
            writer.writerow(
                ["'" + str(v) if isinstance(v, str) and v[:1] in "=+-@" else v for v in row]
            )
        return Response(
            buf.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=leads.csv"},
        )

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.cli.command("seed-demo")
    def seed_demo():
        """Load a few sample leads so the admin page has something to show."""
        samples = [
            ("Maria", "Lopez", "maria@lopezbakery.com", "7185550142", "Lopez Bakery", "85k", "4", "100k", "sba"),
            ("James", "Okafor", "james@okaforlogistics.com", "3475550199", "Okafor Logistics", "240k", "7", "300k", "equipment"),
            ("Ana", "Rossi", "ana@rossisalon.com", "6465550177", "Rossi Salon", "18k", "1", "40k", "working_capital"),
        ]
        for first, last, email, phone, biz, rev, yrs, amt, product in samples:
            status, _ = capture({
                "first_name": first, "last_name": last, "email": email, "phone": phone,
                "business_name": biz, "monthly_revenue": rev, "years_in_business": yrs,
                "amount_requested": amt, "product_interest": product, "consent": "on",
                "source": "demo",
            })
            print(f"{biz}: {status}")

    return app
