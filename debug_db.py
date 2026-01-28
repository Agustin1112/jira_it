from app import app
from extensions import db
from models import Usuario, Proyecto, Tarea
from datetime import date

with app.app_context():

    user = Usuario.query.first()
    print("Usuario:", user.username)

    proyecto = Proyecto.query.first()
    if not proyecto:
        proyecto = Proyecto(nombre="Proyecto demo", usuario_id=user.id)
        db.session.add(proyecto)
        db.session.commit()

    print("Proyecto:", proyecto.nombre)

    t = Tarea(
        titulo="Primera tarea real",
        descripcion="Ahora sí está en la base correcta",
        estado="todo",
        prioridad="media",
        fecha_limite=date.today(),
        proyecto_id=proyecto.id,
        usuario_id=user.id
    )

    db.session.add(t)
    db.session.commit()

    print("Tareas en DB:", Tarea.query.count())

    for t in Tarea.query.all():
        print("-", t.id, t.titulo, t.estado, t.sprint_id)
