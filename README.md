# Complete SaaS Business Starter Kit

Created by Devin B. Royal

Copyright © 2026 Devin B. Royal. All Rights Reserved.

## Proprietary source snapshot

This repository contains proprietary JAVA1KIND™ source code created by Devin B. Royal. Publication of this source does not grant a licence to use, copy, modify, distribute, or create derivative works, except where a separate licence file in this repository expressly grants those rights.

Repository visibility at publication: **public**.

### Included source components

- `.` — source component `portfolio-completion-20261211/02-SAAS-BUSINESS-STARTER-KIT` (33 files)

Runtime state, credentials, private keys, environment files, dependency directories, databases, logs, backups, and generated build caches were excluded from this snapshot.

---

## Project README

# J1K-SBS-002 — SaaS Business Starter Kit

**JAVA1KIND™ Commercial Software Portfolio**
Copyright © Devin B. Royal. All Rights Reserved.

## Overview

A complete multi-tenant SaaS scaffold generator. Launch your SaaS product in hours, not months.

## Features

- **Multi-tenant architecture** — isolated tenants with slugs, trials, and billing tiers
- **Subscription lifecycle** — upgrade, downgrade, cancel, MRR/ARR calculations (Decimal arithmetic)
- **User management** — per-tier seat limits, role-based access (owner/admin/member)
- **API key management** — SHA-256 hashed keys, revocation, tenant scoping
- **Scaffold generator** — generates a deployable Flask project with auth, billing stub, onboarding
- **Offline-first** — no external services required; billing adapters are pluggable

## Quick Start

```bash
pip install -r requirements.txt
python -m pytest tests/ -v
```

## Pricing Tiers

| Tier | Monthly | Annual | Users | Projects | API Calls |
|------|---------|--------|-------|----------|-----------|
| Free | $0 | $0 | 1 | 3 | 1,000 |
| Starter | $29 | $290 | 5 | 25 | 50,000 |
| Pro | $79 | $790 | 25 | 100 | 500,000 |
| Enterprise | $299 | $2,990 | Unlimited | Unlimited | Unlimited |

## AI Disclosure

Billing features that connect to Stripe or Paddle require external API credentials and may incur charges. Set `BILLING_PROVIDER=offline` to operate without any external service.

## License

Proprietary — Copyright © Devin B. Royal. All Rights Reserved.

---

Created by Devin B. Royal

Copyright © 2026 Devin B. Royal. All Rights Reserved.
