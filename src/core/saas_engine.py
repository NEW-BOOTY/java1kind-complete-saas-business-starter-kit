"""
Copyright © 2026 Devin B. Royal. All Rights Reserved.

J1K-SBS-002 — SaaS Business Starter Kit
Core Engine: Multi-tenant SaaS scaffold generator with auth, billing adapters,
onboarding flow, and subscription management.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from dataclasses import dataclass, field, asdict
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class SubscriptionTier(str, Enum):
    FREE = "free"
    STARTER = "starter"
    PRO = "pro"
    ENTERPRISE = "enterprise"


class BillingInterval(str, Enum):
    MONTHLY = "monthly"
    ANNUAL = "annual"


class TenantStatus(str, Enum):
    TRIAL = "trial"
    ACTIVE = "active"
    SUSPENDED = "suspended"
    CANCELLED = "cancelled"


# ---------------------------------------------------------------------------
# Pricing
# ---------------------------------------------------------------------------

TIER_PRICING: Dict[str, Dict[str, str]] = {
    SubscriptionTier.FREE: {"monthly": "0.00", "annual": "0.00"},
    SubscriptionTier.STARTER: {"monthly": "29.00", "annual": "290.00"},
    SubscriptionTier.PRO: {"monthly": "79.00", "annual": "790.00"},
    SubscriptionTier.ENTERPRISE: {"monthly": "299.00", "annual": "2990.00"},
}

TIER_LIMITS: Dict[str, Dict[str, int]] = {
    SubscriptionTier.FREE: {"users": 1, "projects": 3, "api_calls": 1000},
    SubscriptionTier.STARTER: {"users": 5, "projects": 25, "api_calls": 50000},
    SubscriptionTier.PRO: {"users": 25, "projects": 100, "api_calls": 500000},
    SubscriptionTier.ENTERPRISE: {"users": 999999, "projects": 999999, "api_calls": 999999999},
}


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------

@dataclass
class Tenant:
    tenant_id: str
    name: str
    slug: str
    owner_email: str
    tier: str = SubscriptionTier.FREE
    billing_interval: str = BillingInterval.MONTHLY
    status: str = TenantStatus.TRIAL
    trial_ends_at: Optional[int] = None   # unix timestamp
    created_at: int = field(default_factory=lambda: int(time.time()))
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def monthly_price(self) -> Decimal:
        return Decimal(TIER_PRICING[self.tier][BillingInterval.MONTHLY])

    def limits(self) -> Dict[str, int]:
        return TIER_LIMITS.get(self.tier, TIER_LIMITS[SubscriptionTier.FREE])


@dataclass
class TenantUser:
    user_id: str
    tenant_id: str
    email: str
    role: str = "member"       # owner | admin | member
    created_at: int = field(default_factory=lambda: int(time.time()))
    is_active: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SubscriptionEvent:
    event_id: str
    tenant_id: str
    event_type: str            # created | upgraded | downgraded | cancelled | trial_ended
    old_tier: Optional[str]
    new_tier: str
    occurred_at: int = field(default_factory=lambda: int(time.time()))

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ApiKey:
    key_id: str
    tenant_id: str
    name: str
    key_hash: str              # SHA-256 of raw key — raw key shown once
    created_at: int = field(default_factory=lambda: int(time.time()))
    last_used_at: Optional[int] = None
    is_active: bool = True

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d.pop("key_hash")      # never expose hash
        return d


# ---------------------------------------------------------------------------
# Slug / ID helpers
# ---------------------------------------------------------------------------

def _slug(name: str) -> str:
    s = name.lower().strip()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-")[:48]


def _new_id(prefix: str = "") -> str:
    return f"{prefix}{secrets.token_hex(8)}"


# ---------------------------------------------------------------------------
# In-memory store
# ---------------------------------------------------------------------------

class SaaSStore:
    """Thread-local in-memory store (suitable for tests and single-process dev)."""

    def __init__(self) -> None:
        self._tenants: Dict[str, Tenant] = {}
        self._users: Dict[str, TenantUser] = {}
        self._events: List[SubscriptionEvent] = []
        self._api_keys: Dict[str, ApiKey] = {}

    # Tenants ---------------------------------------------------------------

    def add_tenant(self, tenant: Tenant) -> None:
        self._tenants[tenant.tenant_id] = tenant

    def get_tenant(self, tenant_id: str) -> Optional[Tenant]:
        return self._tenants.get(tenant_id)

    def get_tenant_by_slug(self, slug: str) -> Optional[Tenant]:
        for t in self._tenants.values():
            if t.slug == slug:
                return t
        return None

    def list_tenants(self) -> List[Tenant]:
        return list(self._tenants.values())

    def update_tenant(self, tenant: Tenant) -> None:
        self._tenants[tenant.tenant_id] = tenant

    def delete_tenant(self, tenant_id: str) -> bool:
        return self._tenants.pop(tenant_id, None) is not None

    # Users -----------------------------------------------------------------

    def add_user(self, user: TenantUser) -> None:
        self._users[user.user_id] = user

    def get_user(self, user_id: str) -> Optional[TenantUser]:
        return self._users.get(user_id)

    def users_for_tenant(self, tenant_id: str) -> List[TenantUser]:
        return [u for u in self._users.values() if u.tenant_id == tenant_id]

    def update_user(self, user: TenantUser) -> None:
        self._users[user.user_id] = user

    # Events ----------------------------------------------------------------

    def add_event(self, event: SubscriptionEvent) -> None:
        self._events.append(event)

    def events_for_tenant(self, tenant_id: str) -> List[SubscriptionEvent]:
        return [e for e in self._events if e.tenant_id == tenant_id]

    # API Keys --------------------------------------------------------------

    def add_api_key(self, api_key: ApiKey) -> None:
        self._api_keys[api_key.key_id] = api_key

    def get_api_key(self, key_id: str) -> Optional[ApiKey]:
        return self._api_keys.get(key_id)

    def keys_for_tenant(self, tenant_id: str) -> List[ApiKey]:
        return [k for k in self._api_keys.values() if k.tenant_id == tenant_id]

    def lookup_api_key_by_hash(self, key_hash: str) -> Optional[ApiKey]:
        for k in self._api_keys.values():
            if k.key_hash == key_hash and k.is_active:
                return k
        return None


# ---------------------------------------------------------------------------
# Core SaaS Engine
# ---------------------------------------------------------------------------

class SaaSEngine:
    """
    Core multi-tenant SaaS engine.

    Handles tenant provisioning, user management, subscription lifecycle,
    and API-key issuance.  Billing provider is a pluggable adapter —
    offline mode is always available with no external credentials required.
    """

    TRIAL_DAYS = 14

    def __init__(self, store: Optional[SaaSStore] = None) -> None:
        self.store = store or SaaSStore()

    # Tenant provisioning ---------------------------------------------------

    def create_tenant(
        self,
        name: str,
        owner_email: str,
        tier: str = SubscriptionTier.FREE,
        billing_interval: str = BillingInterval.MONTHLY,
    ) -> Tenant:
        """Provision a new tenant with a trial period."""
        name = name.strip()
        if not name:
            raise ValueError("Tenant name is required")
        email = owner_email.strip().lower()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            raise ValueError(f"Invalid email: {owner_email}")
        if tier not in [t.value for t in SubscriptionTier]:
            raise ValueError(f"Unknown tier: {tier}")

        slug = _slug(name)
        # Ensure slug uniqueness
        base_slug = slug
        counter = 1
        while self.store.get_tenant_by_slug(slug):
            slug = f"{base_slug}-{counter}"
            counter += 1

        trial_ends_at = int(time.time()) + self.TRIAL_DAYS * 86400
        tenant = Tenant(
            tenant_id=_new_id("ten_"),
            name=name,
            slug=slug,
            owner_email=email,
            tier=tier,
            billing_interval=billing_interval,
            status=TenantStatus.TRIAL,
            trial_ends_at=trial_ends_at,
        )
        self.store.add_tenant(tenant)

        # Provision owner user
        owner = TenantUser(
            user_id=_new_id("usr_"),
            tenant_id=tenant.tenant_id,
            email=email,
            role="owner",
        )
        self.store.add_user(owner)

        # Record event
        self.store.add_event(SubscriptionEvent(
            event_id=_new_id("evt_"),
            tenant_id=tenant.tenant_id,
            event_type="created",
            old_tier=None,
            new_tier=tier,
        ))
        return tenant

    def get_tenant(self, tenant_id: str) -> Optional[Tenant]:
        return self.store.get_tenant(tenant_id)

    # Subscription management -----------------------------------------------

    def upgrade_tier(self, tenant_id: str, new_tier: str, billing_interval: str = None) -> Tenant:
        """Upgrade or change subscription tier."""
        tenant = self.store.get_tenant(tenant_id)
        if not tenant:
            raise ValueError(f"Tenant not found: {tenant_id}")
        if new_tier not in [t.value for t in SubscriptionTier]:
            raise ValueError(f"Unknown tier: {new_tier}")

        old_tier = tenant.tier
        event_type = "upgraded" if _tier_rank(new_tier) > _tier_rank(old_tier) else "downgraded"
        tenant.tier = new_tier
        if billing_interval:
            tenant.billing_interval = billing_interval
        if tenant.status == TenantStatus.TRIAL and new_tier != SubscriptionTier.FREE:
            tenant.status = TenantStatus.ACTIVE
        self.store.update_tenant(tenant)

        self.store.add_event(SubscriptionEvent(
            event_id=_new_id("evt_"),
            tenant_id=tenant_id,
            event_type=event_type,
            old_tier=old_tier,
            new_tier=new_tier,
        ))
        return tenant

    def cancel_subscription(self, tenant_id: str) -> Tenant:
        tenant = self.store.get_tenant(tenant_id)
        if not tenant:
            raise ValueError(f"Tenant not found: {tenant_id}")
        old_tier = tenant.tier
        tenant.status = TenantStatus.CANCELLED
        self.store.update_tenant(tenant)
        self.store.add_event(SubscriptionEvent(
            event_id=_new_id("evt_"),
            tenant_id=tenant_id,
            event_type="cancelled",
            old_tier=old_tier,
            new_tier=old_tier,
        ))
        return tenant

    def calculate_mrr(self) -> Decimal:
        """Calculate Monthly Recurring Revenue across all active tenants (Decimal arithmetic)."""
        mrr = Decimal("0.00")
        for tenant in self.store.list_tenants():
            if tenant.status not in (TenantStatus.ACTIVE, TenantStatus.TRIAL):
                continue
            monthly = Decimal(TIER_PRICING[tenant.tier][BillingInterval.MONTHLY])
            if tenant.billing_interval == BillingInterval.ANNUAL:
                # Annual billed monthly equivalent
                annual = Decimal(TIER_PRICING[tenant.tier][BillingInterval.ANNUAL])
                monthly = (annual / 12).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            mrr += monthly
        return mrr.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def calculate_arr(self) -> Decimal:
        return (self.calculate_mrr() * 12).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    # User management -------------------------------------------------------

    def invite_user(self, tenant_id: str, email: str, role: str = "member") -> TenantUser:
        tenant = self.store.get_tenant(tenant_id)
        if not tenant:
            raise ValueError(f"Tenant not found: {tenant_id}")
        email = email.strip().lower()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            raise ValueError(f"Invalid email: {email}")
        limit = tenant.limits()["users"]
        current = len(self.store.users_for_tenant(tenant_id))
        if current >= limit:
            raise ValueError(f"User limit ({limit}) reached for tier {tenant.tier}")
        user = TenantUser(
            user_id=_new_id("usr_"),
            tenant_id=tenant_id,
            email=email,
            role=role,
        )
        self.store.add_user(user)
        return user

    def list_users(self, tenant_id: str) -> List[TenantUser]:
        return self.store.users_for_tenant(tenant_id)

    def remove_user(self, user_id: str) -> bool:
        user = self.store.get_user(user_id)
        if user:
            user.is_active = False
            self.store.update_user(user)
            return True
        return False

    # API key management ----------------------------------------------------

    def create_api_key(self, tenant_id: str, name: str) -> Dict[str, str]:
        """
        Create an API key.  Returns the raw key once — it cannot be retrieved again.
        Only the SHA-256 hash is stored.
        """
        tenant = self.store.get_tenant(tenant_id)
        if not tenant:
            raise ValueError(f"Tenant not found: {tenant_id}")
        raw_key = f"j1k_{secrets.token_hex(32)}"
        key_hash = hashlib.sha256(raw_key.encode()).hexdigest()
        api_key = ApiKey(
            key_id=_new_id("key_"),
            tenant_id=tenant_id,
            name=name.strip() or "default",
            key_hash=key_hash,
        )
        self.store.add_api_key(api_key)
        return {"key_id": api_key.key_id, "raw_key": raw_key, "name": api_key.name}

    def verify_api_key(self, raw_key: str) -> Optional[ApiKey]:
        key_hash = hashlib.sha256(raw_key.encode()).hexdigest()
        return self.store.lookup_api_key_by_hash(key_hash)

    def revoke_api_key(self, key_id: str) -> bool:
        api_key = self.store.get_api_key(key_id)
        if api_key:
            api_key.is_active = False
            return True
        return False

    # Subscription events ---------------------------------------------------

    def subscription_history(self, tenant_id: str) -> List[SubscriptionEvent]:
        return self.store.events_for_tenant(tenant_id)

    # Analytics -------------------------------------------------------------

    def tenant_summary(self) -> Dict[str, Any]:
        tenants = self.store.list_tenants()
        by_tier: Dict[str, int] = {}
        by_status: Dict[str, int] = {}
        for t in tenants:
            by_tier[t.tier] = by_tier.get(t.tier, 0) + 1
            by_status[t.status] = by_status.get(t.status, 0) + 1
        return {
            "total_tenants": len(tenants),
            "by_tier": by_tier,
            "by_status": by_status,
            "mrr": str(self.calculate_mrr()),
            "arr": str(self.calculate_arr()),
        }


# ---------------------------------------------------------------------------
# Scaffold Generator
# ---------------------------------------------------------------------------

class SaaSScaffoldGenerator:
    """
    Generates a ready-to-deploy SaaS project scaffold (file tree as dict).
    Produces Python/Flask multi-tenant starter with auth, billing stub,
    and onboarding flow.
    """

    def __init__(self, app_name: str, description: str = "") -> None:
        self.app_name = app_name.strip()
        self.slug = _slug(app_name)
        self.description = description.strip() or f"{app_name} SaaS Application"

    def generate(self) -> Dict[str, str]:
        """Return {relative_path: file_content} for the entire scaffold."""
        files: Dict[str, str] = {}
        files["README.md"] = self._readme()
        files["requirements.txt"] = self._requirements()
        files[".env.example"] = self._env_example()
        files["app.py"] = self._app_py()
        files["config.py"] = self._config_py()
        files["models.py"] = self._models_py()
        files["auth.py"] = self._auth_py()
        files["billing.py"] = self._billing_py()
        files["onboarding.py"] = self._onboarding_py()
        files["templates/base.html"] = self._base_html()
        files["templates/dashboard.html"] = self._dashboard_html()
        files["templates/onboarding.html"] = self._onboarding_html()
        files["templates/login.html"] = self._login_html()
        files["static/app.css"] = self._app_css()
        files["tests/test_app.py"] = self._test_app_py()
        return files

    def write_to_disk(self, output_dir: str) -> List[str]:
        """Write scaffold to disk, return list of created paths."""
        base = Path(output_dir)
        created: List[str] = []
        for rel, content in self.generate().items():
            dest = base / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")
            created.append(str(dest))
        return created

    # ----- File content generators ----------------------------------------

    def _readme(self) -> str:
        return f"""# {self.app_name}

{self.description}

## Quick Start

```bash
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # edit as needed
python app.py
```

Open http://localhost:5000

## Architecture

- **Multi-tenant**: each organisation is an isolated tenant
- **Auth**: session-based with PBKDF2 passwords
- **Billing**: pluggable adapter (Stripe/Paddle/offline)
- **Onboarding**: guided setup wizard
"""

    def _requirements(self) -> str:
        return "flask>=3.0\nflask-login>=0.6\nflask-sqlalchemy>=3.1\nwerkzeug>=3.0\n"

    def _env_example(self) -> str:
        return (
            "SECRET_KEY=change-me-in-production\n"
            "DATABASE_URL=sqlite:///app.db\n"
            "BILLING_PROVIDER=offline\n"
            "STRIPE_SECRET_KEY=\n"
        )

    def _app_py(self) -> str:
        return f"""\"\"\"{self.app_name} — Generated by J1K-SBS-002
Copyright © Devin B. Royal. All Rights Reserved.
\"\"\"
from flask import Flask
from config import Config
from models import db

app = Flask(__name__)
app.config.from_object(Config)
db.init_app(app)

from auth import auth_bp
from billing import billing_bp
from onboarding import onboarding_bp

app.register_blueprint(auth_bp)
app.register_blueprint(billing_bp)
app.register_blueprint(onboarding_bp)

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(debug=True)
"""

    def _config_py(self) -> str:
        return """\
import os

class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", "sqlite:///app.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    BILLING_PROVIDER = os.getenv("BILLING_PROVIDER", "offline")
"""

    def _models_py(self) -> str:
        return """\
# Copyright © Devin B. Royal. All Rights Reserved.
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

class Tenant(db.Model):
    __tablename__ = "tenants"
    id = db.Column(db.String(32), primary_key=True)
    name = db.Column(db.String(128), nullable=False)
    slug = db.Column(db.String(64), unique=True, nullable=False)
    owner_email = db.Column(db.String(255), nullable=False)
    tier = db.Column(db.String(32), default="free")
    status = db.Column(db.String(32), default="trial")
    created_at = db.Column(db.Integer)

class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.String(32), primary_key=True)
    tenant_id = db.Column(db.String(32), db.ForeignKey("tenants.id"))
    email = db.Column(db.String(255), nullable=False)
    password_hash = db.Column(db.String(255))
    role = db.Column(db.String(32), default="member")
    is_active = db.Column(db.Boolean, default=True)
"""

    def _auth_py(self) -> str:
        return """\
# Copyright © Devin B. Royal. All Rights Reserved.
from flask import Blueprint, request, redirect, url_for, session, render_template
from werkzeug.security import check_password_hash
from models import User
auth_bp = Blueprint("auth", __name__, url_prefix="/auth")

@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        user = User.query.filter_by(email=email).first() if email else None
        if (user is None or not user.is_active or not user.password_hash
                or not check_password_hash(user.password_hash, password)):
            return render_template("login.html", error="Invalid email or password."), 401
        session.clear()
        session["logged_in"] = True
        session["user_id"] = user.id
        session["tenant_id"] = user.tenant_id
        return redirect(url_for("onboarding.index"))
    return render_template("login.html")

@auth_bp.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
"""

    def _billing_py(self) -> str:
        return """\
# Copyright © Devin B. Royal. All Rights Reserved.
# AI DISCLOSURE: Billing features that connect to Stripe or Paddle require
# external API credentials and may incur charges. Offline mode is always
# available and stores billing state locally with no external calls.
import os
from flask import Blueprint
billing_bp = Blueprint("billing", __name__, url_prefix="/billing")

PROVIDER = os.getenv("BILLING_PROVIDER", "offline")

@billing_bp.route("/portal")
def portal():
    if PROVIDER == "offline":
        return "Offline billing mode — no external provider configured."
    return "Billing portal (configure BILLING_PROVIDER)"
"""

    def _onboarding_py(self) -> str:
        return """\
# Copyright © Devin B. Royal. All Rights Reserved.
from flask import Blueprint, render_template
onboarding_bp = Blueprint("onboarding", __name__)

@onboarding_bp.route("/")
def index():
    return render_template("onboarding.html")

@onboarding_bp.route("/dashboard")
def dashboard():
    return render_template("dashboard.html")
"""

    def _base_html(self) -> str:
        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>{self.app_name}</title>
<link rel="stylesheet" href="/static/app.css">
</head>
<body>
{{% block content %}}{{% endblock %}}
<footer><small>Copyright &copy; Devin B. Royal. All Rights Reserved.</small></footer>
</body>
</html>
"""

    def _dashboard_html(self) -> str:
        return f"""{{% extends "base.html" %}}
{{% block content %}}
<h1>{self.app_name} Dashboard</h1>
<p>Welcome to your SaaS dashboard.</p>
{{% endblock %}}
"""

    def _onboarding_html(self) -> str:
        return f"""{{% extends "base.html" %}}
{{% block content %}}
<h1>Welcome to {self.app_name}</h1>
<p>Let&rsquo;s get you set up.</p>
{{% endblock %}}
"""

    def _login_html(self) -> str:
        return f"""{{% extends "base.html" %}}
{{% block content %}}
<h1>{self.app_name} Login</h1>
{{% if error %}}<p role="alert">{{{{ error }}}}</p>{{% endif %}}
<form method="post">
  <label>Email <input type="email" name="email" required></label>
  <label>Password <input type="password" name="password" required></label>
  <button type="submit">Log in</button>
</form>
{{% endblock %}}
"""

    def _app_css(self) -> str:
        return """:root { font-family: system-ui, sans-serif; }
body { margin: 0; padding: 1rem 2rem; background: #f8f9fa; color: #1f2328; }
h1 { color: #3b82d4; }
footer { margin-top: 2rem; font-size: 0.75rem; color: #57606a; }
"""

    def _test_app_py(self) -> str:
        return f"""\
# Copyright © Devin B. Royal. All Rights Reserved.
\"\"\"Basic smoke tests for the generated scaffold.\"\"\"
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))


def test_login_page_and_rejected_credentials():
    from app import app
    from models import db
    app.config["TESTING"] = True
    with app.app_context():
        db.create_all()
    client = app.test_client()
    assert client.get("/auth/login").status_code == 200
    resp = client.post("/auth/login", data={{"email": "nobody@example.com", "password": "wrong"}})
    assert resp.status_code == 401
"""


# ---------------------------------------------------------------------------
# Tier rank helper (for event type determination)
# ---------------------------------------------------------------------------

_RANK = {
    SubscriptionTier.FREE: 0,
    SubscriptionTier.STARTER: 1,
    SubscriptionTier.PRO: 2,
    SubscriptionTier.ENTERPRISE: 3,
}


def _tier_rank(tier: str) -> int:
    return _RANK.get(tier, 0)


# Copyright © 2026 Devin B. Royal. All Rights Reserved.
