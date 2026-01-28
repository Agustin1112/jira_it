from app import app
from extensions import db
from models import Usuario
from werkzeug.security import generate_password_hash

with app.app_context():
    admin = Usuario.query.filter_by(username="admin").first()

    if not admin:
        admin = Usuario(
            username="admin",
            password=generate_password_hash("admin123"),
            rol="admin"
        )
        db.session.add(admin)
        db.session.commit()
        print("✅ Usuario admin creado (admin / admin123)")
    else:
        print("ℹ️ El usuario admin ya existe")
