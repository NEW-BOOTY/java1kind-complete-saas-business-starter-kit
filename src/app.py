# Copyright © Devin B. Royal. All Rights Reserved.
"""JAVA1KIND™ Complete SaaS Business Starter Kit — J1K-SBS-002"""
import os, sys, secrets, shutil
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from flask import (Flask, Blueprint, render_template, request,
                   redirect, url_for, flash, jsonify)
from flask_login import (LoginManager, UserMixin, login_required,
                         login_user, logout_user, current_user)
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect, generate_csrf
from werkzeug.security import generate_password_hash, check_password_hash

try:
    from core.saas_engine import SaaSEngine, SaaSScaffoldGenerator, SaaSStore
    _store = SaaSStore()
    _engine = SaaSEngine(_store)
    _HAS_ENGINE = True
except Exception:
    _HAS_ENGINE = False; _engine = None; _store = None

DATA_DIR = os.environ.get("DATA_DIR", str(Path.home() / ".java1kind" / "sbs"))
Path(DATA_DIR).mkdir(parents=True, exist_ok=True)
SCAFFOLD_DIR = str(Path(DATA_DIR) / "scaffolds")
Path(SCAFFOLD_DIR).mkdir(parents=True, exist_ok=True)

app = Flask(__name__, template_folder="templates")
app.config.update(SECRET_KEY=os.environ.get("SECRET_KEY", secrets.token_hex(32)),
    SQLALCHEMY_DATABASE_URI=f"sqlite:///{DATA_DIR}/app.db",
    SQLALCHEMY_TRACK_MODIFICATIONS=False, WTF_CSRF_TIME_LIMIT=None)
db = SQLAlchemy(app); csrf = CSRFProtect(app)
login_manager = LoginManager(app); login_manager.login_view = "auth.login"

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    email = db.Column(db.String(200), unique=True, nullable=False)
    password_hash = db.Column(db.String(500), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    def set_password(self, p): self.password_hash = generate_password_hash(p)
    def check_password(self, p): return check_password_hash(self.password_hash, p)

class SaaSProject(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    app_name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, default="")
    tier = db.Column(db.String(50), default="starter")
    billing = db.Column(db.String(50), default="monthly")
    status = db.Column(db.String(50), default="configured")
    output_dir = db.Column(db.String(500), default="")
    file_count = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Tenant(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("saa_s_project.id"), nullable=True)
    engine_id = db.Column(db.String(100), default="")
    name = db.Column(db.String(200), nullable=False)
    email = db.Column(db.String(200), default="")
    plan = db.Column(db.String(50), default="starter")
    status = db.Column(db.String(50), default="active")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

@login_manager.user_loader
def load_user(uid): return db.session.get(User, int(uid))

auth = Blueprint("auth", __name__)

@auth.route("/setup", methods=["GET","POST"])
def setup():
    if User.query.first(): return redirect(url_for("auth.login"))
    if request.method == "POST":
        u = User(name=request.form["name"], email=request.form["email"])
        u.set_password(request.form["password"])
        db.session.add(u); db.session.commit(); login_user(u)
        flash("Account created!", "success"); return redirect(url_for("main.dashboard"))
    return render_template("setup.html")

@auth.route("/login", methods=["GET","POST"])
def login():
    if current_user.is_authenticated: return redirect(url_for("main.dashboard"))
    if not User.query.first(): return redirect(url_for("auth.setup"))
    if request.method == "POST":
        u = User.query.filter_by(email=request.form["email"]).first()
        if u and u.check_password(request.form["password"]):
            login_user(u); return redirect(request.args.get("next") or url_for("main.dashboard"))
        flash("Invalid credentials.", "error")
    return render_template("login.html")

@auth.route("/logout")
@login_required
def logout(): logout_user(); return redirect(url_for("auth.login"))

main = Blueprint("main", __name__)

@main.route("/")
@login_required
def dashboard():
    projects = SaaSProject.query.count()
    generated = SaaSProject.query.filter_by(status="generated").count()
    tenants = Tenant.query.count()
    recent = SaaSProject.query.order_by(SaaSProject.created_at.desc()).limit(5).all()
    mrr = "0.00"
    if _HAS_ENGINE:
        try: mrr = str(_engine.calculate_mrr())
        except: pass
    return render_template("dashboard.html", projects=projects, generated=generated,
                           tenants=tenants, recent=recent, mrr=mrr)

@main.route("/projects", methods=["GET","POST"])
@login_required
def projects():
    if request.method == "POST":
        name = request.form.get("app_name","").strip()
        p = SaaSProject(app_name=name, description=request.form.get("description",""),
                        tier=request.form.get("tier","starter"),
                        billing=request.form.get("billing","monthly"))
        db.session.add(p); db.session.commit()
        flash(f"SaaS project '{name}' created.", "success")
        return redirect(url_for("main.project_detail", pid=p.id))
    return render_template("projects.html",
        projects=SaaSProject.query.order_by(SaaSProject.created_at.desc()).all())

@main.route("/projects/<int:pid>")
@login_required
def project_detail(pid):
    p = SaaSProject.query.get_or_404(pid)
    files = []
    if p.output_dir and Path(p.output_dir).exists():
        for f in sorted(Path(p.output_dir).rglob("*")):
            if f.is_file():
                files.append({"path": str(f.relative_to(p.output_dir)), "size": f.stat().st_size})
    tenants = Tenant.query.filter_by(project_id=pid).all()
    return render_template("project_detail.html", project=p, files=files, tenants=tenants)

@main.route("/projects/<int:pid>/generate", methods=["POST"])
@login_required
def generate_scaffold(pid):
    p = SaaSProject.query.get_or_404(pid)
    if not _HAS_ENGINE:
        return jsonify({"ok": False, "error": "Engine not available"}), 500
    try:
        gen = SaaSScaffoldGenerator(p.app_name, p.description)
        out_dir = str(Path(SCAFFOLD_DIR) / f"scaffold-{p.id}")
        files = gen.write_to_disk(out_dir)
        # Verify files actually exist on disk
        existing = [f for f in files if Path(f).exists()]
        if not existing:
            raise RuntimeError("No files were written to disk")
        p.output_dir = out_dir
        p.file_count = len(existing)
        p.status = "generated"
        db.session.commit()
        return jsonify({"ok": True, "files": len(existing),
                        "file_list": [str(Path(f).relative_to(out_dir)) for f in existing],
                        "output_dir": out_dir})
    except Exception as ex:
        p.status = "error"; db.session.commit()
        return jsonify({"ok": False, "error": str(ex)}), 500

@main.route("/projects/<int:pid>/tenants", methods=["POST"])
@login_required
def add_tenant(pid):
    p = SaaSProject.query.get_or_404(pid)
    name = request.form.get("name","").strip()
    email = request.form.get("email","").strip()
    plan = request.form.get("plan","starter")
    engine_id = ""
    if _HAS_ENGINE:
        try:
            from core.saas_engine import Tenant as ETenant
            t = _engine.provision_tenant(name, email, plan)
            engine_id = t.tenant_id
        except Exception as ex:
            flash(f"Engine error: {ex}", "error")
            return redirect(url_for("main.project_detail", pid=pid))
    t = Tenant(project_id=pid, engine_id=engine_id, name=name, email=email, plan=plan)
    db.session.add(t); db.session.commit()
    flash(f"Tenant '{name}' provisioned.", "success")
    return redirect(url_for("main.project_detail", pid=pid))

@main.route("/tenants")
@login_required
def tenants():
    all_tenants = Tenant.query.order_by(Tenant.created_at.desc()).all()
    summary = {}
    if _HAS_ENGINE:
        try: summary = _engine.tenant_summary()
        except: pass
    return render_template("tenants.html", tenants=all_tenants, summary=summary)

@main.route("/api/stats")
@login_required
def api_stats():
    return jsonify({"projects": SaaSProject.query.count(),
                    "generated": SaaSProject.query.filter_by(status="generated").count(),
                    "tenants": Tenant.query.count(), "engine_active": _HAS_ENGINE})

app.register_blueprint(auth); app.register_blueprint(main)

@app.after_request
def inject_csrf_cookie(response):
    try: response.set_cookie("csrf_token", generate_csrf(), httponly=False, samesite="Lax")
    except: pass
    return response

@app.before_request
def first_run_check():
    from flask import request as req
    allowed = ["auth.setup","auth.login","static"]
    if req.endpoint and not any(req.endpoint.startswith(e) for e in allowed):
        if not User.query.first(): return redirect(url_for("auth.setup"))

with app.app_context(): db.create_all()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", os.environ.get("FLASK_PORT", 5002)))
    print(f"JAVA1KIND™ SaaS Starter Kit — http://127.0.0.1:{port}")
    app.run(host="127.0.0.1", port=port)
# Copyright © Devin B. Royal. All Rights Reserved.
