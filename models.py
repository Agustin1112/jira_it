from datetime import date, datetime
from extensions import db, login_manager
from flask_login import UserMixin


# =========================
# USUARIO
# =========================
class Usuario(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    rol = db.Column(db.String(20), default="user")

    proyectos = db.relationship("Proyecto", backref="usuario", lazy=True)
    tareas = db.relationship("Tarea", backref="usuario", lazy=True)
    comentarios = db.relationship("Comentario", backref="usuario", lazy=True)
    actividades = db.relationship("Actividad", backref="usuario", lazy=True)




# =========================
# PROYECTO
# =========================
class Proyecto(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(150), nullable=False)
    descripcion = db.Column(db.Text)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuario.id"))

    tareas = db.relationship("Tarea", backref="proyecto", lazy=True)
    sprints = db.relationship("Sprint", backref="proyecto", lazy=True)
    alertas = db.relationship("Alerta", backref="proyecto", lazy=True)


# =========================
# TAREA (ISSUE - CORE JIRA)
# =========================
class Tarea(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    titulo = db.Column(db.String(200), nullable=False)
    descripcion = db.Column(db.Text)

    estado = db.Column(db.String(50), default="todo")
    prioridad = db.Column(db.String(20), default="media")
    orden = db.Column(db.Integer, default=0)
    fecha_limite = db.Column(db.Date)
    start_date = db.Column(db.Date)
    story_points = db.Column(db.Integer)
    bloqueada = db.Column(db.Boolean, default=False)

    proyecto_id = db.Column(db.Integer, db.ForeignKey("proyecto.id"))
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuario.id"))
    sprint_id = db.Column(db.Integer, db.ForeignKey("sprint.id"))

    subtareas = db.relationship("Subtarea", backref="tarea", lazy=True, cascade="all, delete-orphan")
    comentarios = db.relationship("Comentario", backref="tarea", lazy=True, cascade="all, delete-orphan")
    actividades = db.relationship("Actividad", backref="tarea", lazy=True, cascade="all, delete-orphan")

    tiempos = db.relationship("TiempoTrabajo", back_populates="tarea", cascade="all, delete-orphan")

    # =========================
    # ⏱ TIEMPO
    # =========================
    def tiempo_total_segundos(self):
        total = 0
        for t in self.tiempos:
            if t.fin:
                total += int((t.fin - t.inicio).total_seconds())
        return total

    def tiempo_total_legible(self):
        total = self.tiempo_total_segundos()
        horas = total // 3600
        minutos = (total % 3600) // 60
        return f"{horas}h {minutos}m"

    def tiene_timer_activo(self, usuario_id):
        return any(t.usuario_id == usuario_id and t.fin is None for t in self.tiempos)

    def tiempo_por_usuario(self):
        resumen = {}
        for t in self.tiempos:
            if not t.fin:
                continue
            segundos = int((t.fin - t.inicio).total_seconds())
            username = t.usuario.username if t.usuario else "Sin usuario"
            resumen[username] = resumen.get(username, 0) + segundos
        return resumen

    # =========================
    # 📊 SUBTAREAS
    # =========================
    def progreso_subtareas(self):
        total = len(self.subtareas)
        hechas = len([s for s in self.subtareas if s.estado == "done"])
        return hechas, total

    # =========================
    # 🔒 BLOQUEOS (JIRA STYLE)
    # =========================
    def esta_bloqueada(self):
        for dep in self.bloqueada_por:
            if dep.tarea_origen.estado != "done":
                return True
        return False

    def tareas_que_me_bloquean(self):
        return [d.tarea_origen for d in self.bloqueada_por if d.tarea_origen.estado != "done"]

    def tareas_que_bloqueo(self):
        return [d.tarea_destino for d in self.bloquea_a]
    
    def recalcular_bloqueos(self):
   
     for dep in self.bloquea_a:  # tareas que esta bloquea
        tarea_destino = dep.tarea_destino

        # Si ya no queda ninguna dependencia sin terminar
        if not tarea_destino.esta_bloqueada():
            tarea_destino.bloqueada = False

            db.session.add(Actividad(
                tipo="desbloqueo",
                descripcion=f"Tarea desbloqueada automáticamente (dependencia resuelta)",
                tarea_id=tarea_destino.id
            ))




# =========================
# SUBTAREAS
# =========================
class Subtarea(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    titulo = db.Column(db.String(200), nullable=False)

    estado = db.Column(db.String(50), default="todo")

    prioridad = db.Column(db.String(20), default="media")

    orden = db.Column(db.Integer, default=0)

    tarea_id = db.Column(db.Integer, db.ForeignKey("tarea.id"))
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuario.id"))

    usuario = db.relationship("Usuario", backref="subtareas")

class Dependencia(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    tarea_origen_id = db.Column(db.Integer, db.ForeignKey("tarea.id"))
    tarea_destino_id = db.Column(db.Integer, db.ForeignKey("tarea.id"))

    tarea_origen = db.relationship(
        "Tarea",
        foreign_keys=[tarea_origen_id],
        backref="bloquea_a"
    )

    tarea_destino = db.relationship(
        "Tarea",
        foreign_keys=[tarea_destino_id],
        backref="bloqueada_por"
    )






# =========================
# COMENTARIOS
# =========================
class Comentario(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    texto = db.Column(db.Text, nullable=False)
    fecha = db.Column(db.DateTime, default=datetime.utcnow)

    tarea_id = db.Column(db.Integer, db.ForeignKey("tarea.id"))
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuario.id"))


# =========================
# HISTORIAL / ACTIVIDAD
# =========================
class Actividad(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    tipo = db.Column(db.String(50))  
    # estado | prioridad | usuario | comentario | subtarea | bloqueo | sprint

    descripcion = db.Column(db.Text)
    fecha = db.Column(db.DateTime, default=datetime.utcnow)

    tarea_id = db.Column(db.Integer, db.ForeignKey("tarea.id"))
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuario.id"))


# =========================
# SPRINT
# =========================
class Sprint(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(100), nullable=False)
    fecha_inicio = db.Column(db.Date, default=date.today)
    fecha_fin = db.Column(db.Date)
    activo = db.Column(db.Boolean, default=True)

    proyecto_id = db.Column(db.Integer, db.ForeignKey("proyecto.id"))
    tareas = db.relationship("Tarea", backref="sprint", lazy=True)


# =========================
# ALERTAS AUTOMÁTICAS
# =========================
class Alerta(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    mensaje = db.Column(db.String(300))
    tipo = db.Column(db.String(50))  # vencida | carga | prioridad | bloqueo
    fecha = db.Column(db.Date, default=date.today)

    proyecto_id = db.Column(db.Integer, db.ForeignKey("proyecto.id"))
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuario.id"), nullable=True)


# =========================
# LOGIN MANAGER
# =========================
@login_manager.user_loader
def load_user(user_id):
    return Usuario.query.get(int(user_id))

# =========================
# TIEMPO TRABAJADO
# =========================
class TiempoTrabajo(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    inicio = db.Column(db.DateTime, nullable=False)
    fin = db.Column(db.DateTime)

    tarea_id = db.Column(db.Integer, db.ForeignKey("tarea.id"))
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuario.id"))

    tarea = db.relationship("Tarea", back_populates="tiempos")
    usuario = db.relationship("Usuario")


