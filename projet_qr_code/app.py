"""
============================================================
 Gestion de Présence des Employés par QR Code
 Application Flask
============================================================

Frameworks / Librairies utilisés :
- Flask              : framework web (routes, templates)
- Flask-SQLAlchemy   : ORM pour la base de données SQLite
- Flask-Login        : authentification de l'administrateur
- qrcode + Pillow    : génération des images QR code
- openpyxl           : export des présences au format Excel
- html5-qrcode (JS)  : scan du QR code via la caméra (côté navigateur)
- Bootstrap 5        : mise en forme du frontend

Lancement :
    pip install -r requirements.txt
    python app.py

Compte admin par défaut : admin / admin123
============================================================
"""

import os
import uuid
from datetime import datetime, date

import qrcode
from flask import (
    Flask, render_template, request, redirect,
    url_for, flash, jsonify, send_file
)
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, UserMixin, login_user,
    logout_user, login_required, current_user
)
from werkzeug.security import generate_password_hash, check_password_hash
import openpyxl
from openpyxl.styles import Font

# ------------------------------------------------------------------
# CONFIGURATION
# ------------------------------------------------------------------

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
QR_FOLDER = os.path.join(BASE_DIR, 'static', 'qrcodes')
os.makedirs(QR_FOLDER, exist_ok=True)

app = Flask(__name__)
app.config['SECRET_KEY'] = 'change-this-secret-key-in-production'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(BASE_DIR, 'attendance.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message = "Veuillez vous connecter pour accéder à cette page."
login_manager.login_message_category = "warning"


# ------------------------------------------------------------------
# MODELES (BASE DE DONNEES)
# ------------------------------------------------------------------

class Admin(UserMixin, db.Model):
    """Compte administrateur (gère les employés et consulte les présences)."""
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Employee(db.Model):
    """Un employé de l'entreprise, possède un QR code unique."""
    id = db.Column(db.Integer, primary_key=True)
    matricule = db.Column(db.String(20), unique=True, nullable=False)
    nom = db.Column(db.String(80), nullable=False)
    prenom = db.Column(db.String(80), nullable=False)
    departement = db.Column(db.String(80))
    email = db.Column(db.String(120))
    qr_token = db.Column(db.String(36), unique=True, nullable=False,
                          default=lambda: str(uuid.uuid4()))
    date_creation = db.Column(db.DateTime, default=datetime.utcnow)
    actif = db.Column(db.Boolean, default=True)

    attendances = db.relationship(
        'Attendance', backref='employee', lazy=True,
        cascade="all, delete-orphan"
    )

    @property
    def nom_complet(self):
        return f"{self.prenom} {self.nom}"

    @property
    def qr_filename(self):
        return f"{self.qr_token}.png"


class Attendance(db.Model):
    """Une ligne de pointage (arrivée / départ) pour un employé et une date."""
    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.Integer, db.ForeignKey('employee.id'), nullable=False)
    date_jour = db.Column(db.Date, default=date.today, nullable=False)
    heure_arrivee = db.Column(db.DateTime)
    heure_depart = db.Column(db.DateTime)

    @property
    def statut(self):
        if self.heure_arrivee and self.heure_depart:
            return "Terminé"
        elif self.heure_arrivee:
            return "Présent"
        return "Absent"


@login_manager.user_loader
def load_user(user_id):
    return Admin.query.get(int(user_id))


# ------------------------------------------------------------------
# GENERATION DES QR CODES
# ------------------------------------------------------------------

def generate_qr_code(employee):
    """Génère et enregistre l'image QR code (PNG) pour un employé.

    Le QR code contient uniquement le token UUID unique de l'employé
    (pas de données sensibles), utilisé ensuite pour identifier
    l'employé lors du scan.
    """
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=10,
        border=4,
    )
    qr.add_data(employee.qr_token)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")

    path = os.path.join(QR_FOLDER, employee.qr_filename)
    img.save(path)
    return path


# ------------------------------------------------------------------
# AUTHENTIFICATION
# ------------------------------------------------------------------

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        admin = Admin.query.filter_by(username=username).first()
        if admin and admin.check_password(password):
            login_user(admin)
            return redirect(url_for('dashboard'))

        flash("Nom d'utilisateur ou mot de passe incorrect.", "danger")

    return render_template('login.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash("Vous avez été déconnecté.", "info")
    return redirect(url_for('login'))


# ------------------------------------------------------------------
# TABLEAU DE BORD
# ------------------------------------------------------------------

@app.route('/')
@login_required
def dashboard():
    today = date.today()

    total_employees = Employee.query.filter_by(actif=True).count()
    today_attendances = Attendance.query.filter_by(date_jour=today).all()

    presents = len([a for a in today_attendances if a.heure_arrivee])
    termines = len([a for a in today_attendances if a.heure_depart])
    absents = max(total_employees - presents, 0)

    recent = (Attendance.query
              .order_by(Attendance.id.desc())
              .limit(10)
              .all())

    return render_template(
        'index.html',
        total_employees=total_employees,
        presents=presents,
        absents=absents,
        termines=termines,
        recent=recent,
        today=today
    )


# ------------------------------------------------------------------
# GESTION DES EMPLOYES
# ------------------------------------------------------------------

@app.route('/employees')
@login_required
def employees():
    emps = Employee.query.order_by(Employee.nom, Employee.prenom).all()
    return render_template('employees.html', employees=emps)


@app.route('/employees/add', methods=['GET', 'POST'])
@login_required
def add_employee():
    if request.method == 'POST':
        matricule = request.form.get('matricule', '').strip()
        nom = request.form.get('nom', '').strip()
        prenom = request.form.get('prenom', '').strip()
        departement = request.form.get('departement', '').strip()
        email = request.form.get('email', '').strip()

        if not matricule or not nom or not prenom:
            flash("Matricule, nom et prénom sont obligatoires.", "danger")
            return render_template('add_employee.html')

        if Employee.query.filter_by(matricule=matricule).first():
            flash("Ce matricule existe déjà.", "danger")
            return render_template('add_employee.html')

        emp = Employee(
            matricule=matricule, nom=nom, prenom=prenom,
            departement=departement, email=email
        )
        db.session.add(emp)
        db.session.commit()

        generate_qr_code(emp)

        flash(f"Employé « {emp.nom_complet} » ajouté avec succès. QR code généré.", "success")
        return redirect(url_for('employees'))

    return render_template('add_employee.html')


@app.route('/employees/<int:emp_id>/toggle', methods=['POST'])
@login_required
def toggle_employee(emp_id):
    emp = Employee.query.get_or_404(emp_id)
    emp.actif = not emp.actif
    db.session.commit()
    etat = "activé" if emp.actif else "désactivé"
    flash(f"Employé {emp.nom_complet} {etat}.", "info")
    return redirect(url_for('employees'))


@app.route('/employees/<int:emp_id>/delete', methods=['POST'])
@login_required
def delete_employee(emp_id):
    emp = Employee.query.get_or_404(emp_id)

    qr_path = os.path.join(QR_FOLDER, emp.qr_filename)
    if os.path.exists(qr_path):
        os.remove(qr_path)

    db.session.delete(emp)
    db.session.commit()
    flash("Employé supprimé.", "info")
    return redirect(url_for('employees'))


@app.route('/employees/<int:emp_id>/qrcode')
@login_required
def view_qrcode(emp_id):
    emp = Employee.query.get_or_404(emp_id)
    qr_path = os.path.join(QR_FOLDER, emp.qr_filename)
    if not os.path.exists(qr_path):
        generate_qr_code(emp)
    return render_template('qrcode.html', employee=emp)


@app.route('/employees/<int:emp_id>/qrcode/download')
@login_required
def download_qrcode(emp_id):
    emp = Employee.query.get_or_404(emp_id)
    qr_path = os.path.join(QR_FOLDER, emp.qr_filename)
    if not os.path.exists(qr_path):
        generate_qr_code(emp)
    return send_file(
        qr_path, as_attachment=True,
        download_name=f"qrcode_{emp.matricule}.png"
    )


# ------------------------------------------------------------------
# SCAN DU QR CODE (POINTAGE)
# ------------------------------------------------------------------

@app.route('/scan')
@login_required
def scan():
    return render_template('scan.html')


@app.route('/api/scan', methods=['POST'])
@login_required
def api_scan():
    """Reçoit le contenu décodé du QR code (token UUID) et enregistre
    l'arrivée ou le départ de l'employé correspondant."""
    data = request.get_json(silent=True) or {}
    token = (data.get('token') or '').strip()

    employee = Employee.query.filter_by(qr_token=token).first()
    if not employee:
        return jsonify({"success": False, "message": "QR Code invalide / employé inconnu."}), 404

    if not employee.actif:
        return jsonify({"success": False, "message": "Cet employé est désactivé."}), 403

    today = date.today()
    now = datetime.now()

    attendance = Attendance.query.filter_by(
        employee_id=employee.id, date_jour=today
    ).first()

    if attendance is None:
        attendance = Attendance(employee_id=employee.id, date_jour=today, heure_arrivee=now)
        db.session.add(attendance)
        db.session.commit()
        return jsonify({
            "success": True,
            "action": "arrivee",
            "message": f"Arrivée enregistrée pour {employee.nom_complet} à {now.strftime('%H:%M:%S')}",
            "employee": employee.nom_complet,
            "heure": now.strftime('%H:%M:%S')
        })

    elif attendance.heure_depart is None:
        attendance.heure_depart = now
        db.session.commit()
        return jsonify({
            "success": True,
            "action": "depart",
            "message": f"Départ enregistré pour {employee.nom_complet} à {now.strftime('%H:%M:%S')}",
            "employee": employee.nom_complet,
            "heure": now.strftime('%H:%M:%S')
        })

    else:
        return jsonify({
            "success": False,
            "message": f"{employee.nom_complet} a déjà pointé (arrivée et départ) aujourd'hui."
        }), 400


# ------------------------------------------------------------------
# HISTORIQUE DES PRESENCES + EXPORT EXCEL
# ------------------------------------------------------------------

@app.route('/attendance')
@login_required
def attendance_list():
    selected_date = request.args.get('date', '')

    query = Attendance.query
    if selected_date:
        try:
            d = datetime.strptime(selected_date, '%Y-%m-%d').date()
            query = query.filter_by(date_jour=d)
        except ValueError:
            pass

    records = query.order_by(Attendance.date_jour.desc(), Attendance.id.desc()).all()
    return render_template('attendance.html', records=records, selected_date=selected_date)


@app.route('/attendance/export')
@login_required
def export_attendance():
    selected_date = request.args.get('date', '')

    query = Attendance.query
    if selected_date:
        try:
            d = datetime.strptime(selected_date, '%Y-%m-%d').date()
            query = query.filter_by(date_jour=d)
        except ValueError:
            pass

    records = query.order_by(Attendance.date_jour.desc()).all()

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Présences"

    headers = ["Matricule", "Nom", "Prénom", "Département",
               "Date", "Heure arrivée", "Heure départ", "Statut"]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)

    for r in records:
        ws.append([
            r.employee.matricule,
            r.employee.nom,
            r.employee.prenom,
            r.employee.departement or '',
            r.date_jour.strftime('%Y-%m-%d'),
            r.heure_arrivee.strftime('%H:%M:%S') if r.heure_arrivee else '',
            r.heure_depart.strftime('%H:%M:%S') if r.heure_depart else '',
            r.statut
        ])

    for col in ws.columns:
        max_len = max((len(str(c.value)) if c.value is not None else 0) for c in col)
        ws.column_dimensions[col[0].column_letter].width = max_len + 2

    filepath = os.path.join(BASE_DIR, 'export_presences.xlsx')
    wb.save(filepath)

    return send_file(filepath, as_attachment=True, download_name='presences.xlsx')


# ------------------------------------------------------------------
# INITIALISATION DE LA BASE DE DONNEES
# ------------------------------------------------------------------

def init_db():
    db.create_all()
    if not Admin.query.filter_by(username='admin').first():
        admin = Admin(username='admin')
        admin.set_password('admin123')
        db.session.add(admin)
        db.session.commit()
        print(">> Compte administrateur créé : admin / admin123")


if __name__ == '__main__':
    with app.app_context():
        init_db()
    app.run(debug=True, host='0.0.0.0', port=5000)
