"""
Copyright © Devin B. Royal. All Rights Reserved.

Tests for J1K-SBS-002 — SaaS Business Starter Kit
"""
import sys
import os
from decimal import Decimal

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src", "core"))

from saas_engine import (
    SaaSEngine,
    SaaSStore,
    SaaSScaffoldGenerator,
    SubscriptionTier,
    BillingInterval,
    TenantStatus,
    TIER_PRICING,
    TIER_LIMITS,
)

import pytest


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def engine():
    return SaaSEngine(store=SaaSStore())


# ---------------------------------------------------------------------------
# Tenant creation
# ---------------------------------------------------------------------------

def test_create_tenant_basic(engine):
    t = engine.create_tenant("Acme Corp", "acme@example.com")
    assert t.tenant_id.startswith("ten_")
    assert t.slug == "acme-corp"
    assert t.owner_email == "acme@example.com"
    assert t.status == TenantStatus.TRIAL
    assert t.trial_ends_at is not None


def test_create_tenant_slug_uniqueness(engine):
    t1 = engine.create_tenant("Alpha Inc", "a@a.com")
    t2 = engine.create_tenant("Alpha Inc", "b@b.com")
    assert t1.slug != t2.slug
    assert t2.slug == "alpha-inc-1"


def test_create_tenant_invalid_email(engine):
    with pytest.raises(ValueError, match="Invalid email"):
        engine.create_tenant("Bad Co", "not-an-email")


def test_create_tenant_missing_name(engine):
    with pytest.raises(ValueError, match="required"):
        engine.create_tenant("", "x@x.com")


def test_create_tenant_invalid_tier(engine):
    with pytest.raises(ValueError, match="Unknown tier"):
        engine.create_tenant("X", "x@x.com", tier="cosmic")


def test_create_tenant_owner_user_provisioned(engine):
    t = engine.create_tenant("Beta LLC", "beta@example.com")
    users = engine.list_users(t.tenant_id)
    assert len(users) == 1
    assert users[0].role == "owner"
    assert users[0].email == "beta@example.com"


# ---------------------------------------------------------------------------
# Subscription lifecycle
# ---------------------------------------------------------------------------

def test_upgrade_tier(engine):
    t = engine.create_tenant("Gamma", "g@g.com")
    upgraded = engine.upgrade_tier(t.tenant_id, SubscriptionTier.PRO)
    assert upgraded.tier == SubscriptionTier.PRO
    assert upgraded.status == TenantStatus.ACTIVE


def test_downgrade_tier(engine):
    t = engine.create_tenant("Delta", "d@d.com")
    engine.upgrade_tier(t.tenant_id, SubscriptionTier.ENTERPRISE)
    downgraded = engine.upgrade_tier(t.tenant_id, SubscriptionTier.STARTER)
    assert downgraded.tier == SubscriptionTier.STARTER


def test_upgrade_nonexistent_tenant(engine):
    with pytest.raises(ValueError, match="Tenant not found"):
        engine.upgrade_tier("ten_bad", SubscriptionTier.PRO)


def test_cancel_subscription(engine):
    t = engine.create_tenant("Echo", "e@e.com")
    cancelled = engine.cancel_subscription(t.tenant_id)
    assert cancelled.status == TenantStatus.CANCELLED


def test_subscription_history_recorded(engine):
    t = engine.create_tenant("Foxtrot", "f@f.com")
    engine.upgrade_tier(t.tenant_id, SubscriptionTier.PRO)
    engine.cancel_subscription(t.tenant_id)
    history = engine.subscription_history(t.tenant_id)
    event_types = [e.event_type for e in history]
    assert "created" in event_types
    assert "upgraded" in event_types
    assert "cancelled" in event_types


# ---------------------------------------------------------------------------
# MRR / ARR financial calculations (Decimal verified)
# ---------------------------------------------------------------------------

def test_mrr_no_tenants(engine):
    assert engine.calculate_mrr() == Decimal("0.00")


def test_mrr_free_tenants(engine):
    engine.create_tenant("Free1", "f1@x.com", tier=SubscriptionTier.FREE)
    engine.create_tenant("Free2", "f2@x.com", tier=SubscriptionTier.FREE)
    assert engine.calculate_mrr() == Decimal("0.00")


def test_mrr_starter_monthly(engine):
    engine.create_tenant("S1", "s1@x.com", tier=SubscriptionTier.STARTER)
    # Starter monthly = 29.00
    assert engine.calculate_mrr() == Decimal("29.00")


def test_mrr_multiple_tiers(engine):
    engine.create_tenant("A", "a@x.com", tier=SubscriptionTier.STARTER)   # 29.00
    t2 = engine.create_tenant("B", "b@x.com", tier=SubscriptionTier.FREE)
    engine.upgrade_tier(t2.tenant_id, SubscriptionTier.PRO)                 # 79.00
    # Total MRR = 29 + 79 = 108.00
    assert engine.calculate_mrr() == Decimal("108.00")


def test_mrr_annual_billing_converted(engine):
    # PRO annual = 790 / 12 = 65.83
    t = engine.create_tenant("AnnualPro", "ap@x.com", tier=SubscriptionTier.PRO, billing_interval=BillingInterval.ANNUAL)
    engine.upgrade_tier(t.tenant_id, SubscriptionTier.PRO)  # keep active
    mrr = engine.calculate_mrr()
    # 790 / 12 = 65.833... -> 65.83
    assert mrr == Decimal("65.83")


def test_arr_equals_mrr_times_12(engine):
    engine.create_tenant("Z", "z@x.com", tier=SubscriptionTier.STARTER)
    mrr = engine.calculate_mrr()
    arr = engine.calculate_arr()
    assert arr == (mrr * 12).quantize(Decimal("0.01"))


def test_mrr_excludes_cancelled(engine):
    t = engine.create_tenant("Cancelled", "c@x.com", tier=SubscriptionTier.PRO)
    engine.upgrade_tier(t.tenant_id, SubscriptionTier.PRO)
    engine.cancel_subscription(t.tenant_id)
    assert engine.calculate_mrr() == Decimal("0.00")


# ---------------------------------------------------------------------------
# User management
# ---------------------------------------------------------------------------

def test_invite_user(engine):
    t = engine.create_tenant("UserCo", "u@u.com", tier=SubscriptionTier.STARTER)
    engine.upgrade_tier(t.tenant_id, SubscriptionTier.STARTER)
    user = engine.invite_user(t.tenant_id, "member@u.com", "admin")
    assert user.role == "admin"
    assert user.tenant_id == t.tenant_id


def test_invite_user_limit_free(engine):
    t = engine.create_tenant("FreeLimited", "fl@x.com", tier=SubscriptionTier.FREE)
    # Free tier already has 1 user (owner), limit=1
    with pytest.raises(ValueError, match="User limit"):
        engine.invite_user(t.tenant_id, "extra@fl.com")


def test_remove_user(engine):
    t = engine.create_tenant("RemoveCo", "r@r.com", tier=SubscriptionTier.STARTER)
    engine.upgrade_tier(t.tenant_id, SubscriptionTier.STARTER)
    user = engine.invite_user(t.tenant_id, "gone@r.com")
    result = engine.remove_user(user.user_id)
    assert result is True
    assert engine.store.get_user(user.user_id).is_active is False


def test_remove_nonexistent_user(engine):
    assert engine.remove_user("usr_ghost") is False


# ---------------------------------------------------------------------------
# API Keys
# ---------------------------------------------------------------------------

def test_create_api_key(engine):
    t = engine.create_tenant("KeyCo", "k@k.com")
    result = engine.create_api_key(t.tenant_id, "my-key")
    assert result["raw_key"].startswith("j1k_")
    assert result["name"] == "my-key"


def test_verify_api_key(engine):
    t = engine.create_tenant("VerifyCo", "v@v.com")
    result = engine.create_api_key(t.tenant_id, "verify-key")
    found = engine.verify_api_key(result["raw_key"])
    assert found is not None
    assert found.tenant_id == t.tenant_id


def test_revoke_api_key(engine):
    t = engine.create_tenant("RevokeCo", "rv@rv.com")
    result = engine.create_api_key(t.tenant_id, "revoke-key")
    engine.revoke_api_key(result["key_id"])
    assert engine.verify_api_key(result["raw_key"]) is None


def test_api_key_nonexistent_tenant(engine):
    with pytest.raises(ValueError, match="Tenant not found"):
        engine.create_api_key("ten_bad", "k")


# ---------------------------------------------------------------------------
# Analytics
# ---------------------------------------------------------------------------

def test_tenant_summary(engine):
    engine.create_tenant("SumA", "sa@x.com", tier=SubscriptionTier.STARTER)
    engine.create_tenant("SumB", "sb@x.com", tier=SubscriptionTier.FREE)
    summary = engine.tenant_summary()
    assert summary["total_tenants"] == 2
    assert summary["by_tier"]["starter"] == 1
    assert Decimal(summary["mrr"]) >= Decimal("29.00")


# ---------------------------------------------------------------------------
# Scaffold Generator
# ---------------------------------------------------------------------------

def test_scaffold_generates_files(tmp_path):
    gen = SaaSScaffoldGenerator("My SaaS App", "A test SaaS")
    files = gen.generate()
    assert "README.md" in files
    assert "app.py" in files
    assert "requirements.txt" in files
    assert "billing.py" in files
    assert "tests/test_app.py" in files


def test_scaffold_writes_to_disk(tmp_path):
    gen = SaaSScaffoldGenerator("Disk SaaS")
    created = gen.write_to_disk(str(tmp_path))
    assert len(created) > 0
    assert (tmp_path / "README.md").exists()
    assert (tmp_path / "app.py").exists()


def test_scaffold_slug(tmp_path):
    gen = SaaSScaffoldGenerator("My Awesome SaaS!")
    assert gen.slug == "my-awesome-saas"


def test_scaffold_billing_offline_disclosure():
    gen = SaaSScaffoldGenerator("BillingTest")
    files = gen.generate()
    assert "BILLING_PROVIDER" in files["billing.py"]
    assert "offline" in files["billing.py"]
    assert "AI DISCLOSURE" in files["billing.py"]


# Copyright © Devin B. Royal. All Rights Reserved.
