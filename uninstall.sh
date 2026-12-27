#!/usr/bin/env bash
# Copyright © Devin B. Royal. All Rights Reserved.
DATA_DIR="${HOME}/.java1kind/sbs"
read -r -p "Remove all Complete SaaS Business Starter Kit data and virtual environment? [y/N] " confirm
if [[ "$confirm" =~ ^[Yy]$ ]]; then
  ./stop.sh 2>/dev/null || true
  rm -rf "$DATA_DIR"
  echo "Complete SaaS Business Starter Kit uninstalled."
fi
# Copyright © Devin B. Royal. All Rights Reserved.
